# These tests check the immutable data generations (ARCH-3): a fetch writes a new
# object, appends data.lock rows, makes data/gen/<lock_sha> and swaps data/current;
# a reader that resolved its paths before the swap keeps reading the old bytes; with
# no pointer, readers fall back to the legacy data/<layer> folder; b2p data adopt moves
# legacy folders into objects by hard links. All data is synthetic. Session V03 made
# them.
import datetime as dt
import hashlib
import os
import shutil
from pathlib import Path

import pyarrow as pa
import pyarrow.parquet as pq
import pytest
from b2p import cli
from b2p.datalock import (
    DataLock,
    LockRow,
    _make_gen,
    _publish_object,
    _swap_current,
    adopt,
    canonical_bytes,
    gen_entries,
    layer_dir,
    lock_path,
    pinned,
    read_lock,
    verify_lock,
)
from b2p.download import snapshot_of
from b2p.registry import fetch_layer
from synth import add_layer_folder, layer_manifest

SCRIPT = """
import datetime as dt
import os
from pathlib import Path

import pyarrow as pa
import pyarrow.parquet as pq
from b2p.download import snapshot_of


def fetch(out_dir, counties=None):
    value = int(Path({value!r}).read_text())
    for county in counties or [11, 12]:
        part = out_dir / f"co_no={{county}}" / "part.parquet"
        part.parent.mkdir(parents=True)
        ids = [f"{{county}}-{{i}}" for i in range(3)] + [f"{{county}}-0"]
        rows = {{"parcel_id": ids, "co_no": [county] * 4, "value": [value] * 4}}
        pq.write_table(pa.table(rows), part)
    return snapshot_of(out_dir, dt.date(2026, 10, 1))
"""

STATEWIDE = """
import datetime as dt

import pyarrow as pa
import pyarrow.parquet as pq
from b2p.download import snapshot_of


def fetch(out_dir, counties=None):
    rows = {{"county_fips": ["12001", "12003"], "value": [{value}, 2]}}
    pq.write_table(pa.table(rows), out_dir / "{layer}.parquet")
    return snapshot_of(out_dir, dt.date(2026, 9, 1))
"""


@pytest.fixture
def env(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> tuple[Path, Path]:
    data, layers = tmp_path / "data", tmp_path / "layers"
    data.mkdir()
    layers.mkdir()
    monkeypatch.setenv("B2P_DATA_DIR", str(data))
    monkeypatch.setenv("B2P_LAYERS_DIR", str(layers))
    return data, layers


def add_parts(layers: Path, layer: str, value_file: Path, **changes: object) -> None:
    add_layer_folder(layers, layer_manifest(layer, **changes))
    text = SCRIPT.format(value=str(value_file))
    (layers / layer / "fetch.py").write_text(text, encoding="utf-8")


def add_statewide(layers: Path, layer: str, value: int) -> None:
    add_layer_folder(layers, layer_manifest(layer, join_key="county_fips"))
    text = STATEWIDE.format(layer=layer, value=value)
    (layers / layer / "fetch.py").write_text(text, encoding="utf-8")


def value_file(tmp_path: Path, value: int) -> Path:
    path = tmp_path / "value.txt"
    path.write_text(str(value))
    return path


def lock_sha() -> str:
    return hashlib.sha256(lock_path().read_bytes()).hexdigest()


def values(folder: Path, co_no: int) -> list[int]:
    path = folder / f"co_no={co_no}" / "part.parquet"
    return pq.read_table(path)["value"].to_pylist()


def test_with_no_pointer_readers_use_the_legacy_folder(env: tuple[Path, Path]) -> None:
    data, _ = env
    (data / "syn-old").mkdir()
    assert pinned(data).lock_sha is None
    assert layer_dir("syn-old", data) == data / "syn-old"


def test_a_fetch_writes_an_object_lock_rows_a_gen_and_swaps_the_pointer(
    tmp_path: Path, env: tuple[Path, Path]
) -> None:
    data, layers = env
    add_parts(layers, "syn-parts", value_file(tmp_path, 1))
    state = fetch_layer("syn-parts")
    assert state.status == "partial"
    pin = pinned(data)
    assert pin.lock_sha == lock_sha()
    assert os.readlink(data / "current") == f"gen/{pin.lock_sha}"
    folder = layer_dir("syn-parts", data)
    assert folder.parent == data / "objects" / "syn-parts"
    assert state.manifest is not None and state.manifest.snapshot is not None
    assert folder.name == state.manifest.snapshot.sha256
    link = os.readlink(data / "gen" / str(pin.lock_sha) / "syn-parts")
    assert link == f"../../objects/syn-parts/{folder.name}"
    assert values(folder, 11) == [1, 1, 1, 1]
    assert not (data / "syn-parts").exists()  # no legacy folder is written
    rows = read_lock(lock_path()).entries
    assert [(r.source, r.county_fips) for r in rows] == [
        ("syn-parts", "12001"),
        ("syn-parts", "12003"),
    ]
    first = rows[0]
    assert (first.rows, first.distinct_ids) == (4, 3)
    assert first.url == "https://example.org/synthetic"
    assert first.last_edit_date == dt.date(2026, 10, 1)
    assert first.licence_text == "public domain"
    assert first.licence_class == "permissive"
    assert first.fetched_at.tzinfo is not None


def test_a_reader_holding_old_paths_keeps_reading_old_bytes_after_a_fetch(
    tmp_path: Path, env: tuple[Path, Path]
) -> None:
    data, layers = env
    knob = value_file(tmp_path, 1)
    add_parts(layers, "syn-parts", knob)
    fetch_layer("syn-parts")
    old = layer_dir("syn-parts", data)
    held = old / "co_no=11" / "part.parquet"
    old_bytes = held.read_bytes()
    old_sha = pinned(data).lock_sha
    knob.write_text("2")
    fetch_layer("syn-parts")
    new = layer_dir("syn-parts", data)
    assert new != old
    assert pinned(data).lock_sha != old_sha
    assert held.read_bytes() == old_bytes  # the old object is untouched
    assert values(old, 11) == [1, 1, 1, 1]
    assert values(new, 11) == [2, 2, 2, 2]
    assert (data / "gen" / str(old_sha)).is_dir()  # the old gen stays (GC is later)
    assert len(read_lock(lock_path()).entries) == 4


def test_a_counties_subset_fetch_hard_links_the_other_counties(
    tmp_path: Path, env: tuple[Path, Path]
) -> None:
    data, layers = env
    knob = value_file(tmp_path, 1)
    add_parts(layers, "syn-parts", knob)
    fetch_layer("syn-parts", [11, 12])
    old = layer_dir("syn-parts", data)
    knob.write_text("5")
    fetch_layer("syn-parts", [11])
    new = layer_dir("syn-parts", data)
    assert values(new, 11) == [5, 5, 5, 5]
    kept_old = (old / "co_no=12" / "part.parquet").stat()
    kept_new = (new / "co_no=12" / "part.parquet").stat()
    assert kept_new.st_ino == kept_old.st_ino  # hard link, never a copy
    rows = read_lock(lock_path()).entries
    assert [r.county_fips for r in rows] == ["12001", "12003", "12001"]


def test_other_layers_keep_their_objects_in_the_new_gen(
    tmp_path: Path, env: tuple[Path, Path]
) -> None:
    data, layers = env
    add_parts(layers, "syn-parts", value_file(tmp_path, 1))
    add_statewide(layers, "syn-state", 1)
    fetch_layer("syn-parts")
    parts = layer_dir("syn-parts", data)
    fetch_layer("syn-state")
    assert layer_dir("syn-parts", data) == parts
    state = layer_dir("syn-state", data)
    assert (state / "syn-state.parquet").is_file()
    rows = read_lock(lock_path()).entries
    assert rows[-1].source == "syn-state"
    assert rows[-1].county_fips is None  # a statewide file has one row
    assert rows[-1].distinct_ids == 2


def test_a_layer_without_an_object_still_reads_its_legacy_folder(
    tmp_path: Path, env: tuple[Path, Path]
) -> None:
    data, layers = env
    (data / "syn-legacy").mkdir()
    add_parts(layers, "syn-parts", value_file(tmp_path, 1))
    fetch_layer("syn-parts")
    assert layer_dir("syn-legacy", data) == data / "syn-legacy"


def test_a_refused_licence_fails_the_fetch_closed(
    tmp_path: Path, env: tuple[Path, Path]
) -> None:
    data, layers = env
    licence = "Creative Commons Attribution-NonCommercial 4.0 International"
    add_parts(layers, "syn-nc", value_file(tmp_path, 1), license=licence)
    with pytest.raises(ValueError, match="refused"):
        fetch_layer("syn-nc")
    assert not (data / "current").exists()
    assert not (data / "objects").exists()
    assert not lock_path().exists()


def test_an_unclassified_licence_fails_the_fetch_closed(
    tmp_path: Path, env: tuple[Path, Path]
) -> None:
    _, layers = env
    licence = "no license stated by publisher"
    add_parts(layers, "syn-unknown", value_file(tmp_path, 1), license=licence)
    with pytest.raises(ValueError, match="unclassified"):
        fetch_layer("syn-unknown")


def test_a_layer_without_a_source_url_fails_the_fetch_closed(
    tmp_path: Path, env: tuple[Path, Path]
) -> None:
    _, layers = env
    add_parts(layers, "syn-nourl", value_file(tmp_path, 1), source_url=None)
    with pytest.raises(ValueError, match="source_url"):
        fetch_layer("syn-nourl")


def test_a_pointer_that_leaves_the_gen_folder_is_refused(
    env: tuple[Path, Path],
) -> None:
    data, _ = env
    (data / "current").symlink_to("../elsewhere")
    with pytest.raises(ValueError, match="current"):
        pinned(data)


def test_adopt_moves_legacy_folders_into_objects_by_hard_links(
    env: tuple[Path, Path],
) -> None:
    data, layers = env
    for layer in ("syn-a", "syn-b"):
        add_layer_folder(layers, layer_manifest(layer))
        part = data / layer / "co_no=11" / "part.parquet"
        part.parent.mkdir(parents=True)
        pq.write_table(pa.table({"parcel_id": ["x"], "layer": [layer]}), part)
    (data / "syn-empty").mkdir()  # no Parquet file: not adopted
    before = lock_path().read_bytes() if lock_path().exists() else None
    adopted = adopt(data, layers)
    assert sorted(adopted) == ["syn-a", "syn-b"]
    pin = pinned(data)
    assert (
        pin.lock_sha
        == hashlib.sha256(
            canonical_bytes(DataLock(schema_version=1, entries=[]))
        ).hexdigest()
    )
    for layer in ("syn-a", "syn-b"):
        folder = layer_dir(layer, data)
        assert folder.parent == data / "objects" / layer
        legacy = (data / layer / "co_no=11" / "part.parquet").stat()
        assert (folder / "co_no=11" / "part.parquet").stat().st_ino == legacy.st_ino
    assert layer_dir("syn-empty", data) == data / "syn-empty"
    assert (lock_path().read_bytes() if lock_path().exists() else None) == before
    assert adopt(data, layers) == []  # a second adopt changes nothing


def test_cli_data_adopt_prints_each_adopted_layer(
    env: tuple[Path, Path], capsys: pytest.CaptureFixture[str]
) -> None:
    data, layers = env
    add_layer_folder(layers, layer_manifest("syn-a"))
    (data / "syn-a").mkdir()
    pq.write_table(pa.table({"parcel_id": ["x"]}), data / "syn-a" / "syn-a.parquet")
    assert cli.main(["data", "adopt"]) == 0
    out = capsys.readouterr().out
    assert "adopted syn-a" in out
    assert pinned(data).lock_sha is not None


# V11a-fix (2026-11-07): main data was adopted after data.lock already held a newer
# row for a layer, so adopt made gen/<lock_sha> holding the stale legacy object, and
# the re-fetch computed the same unchanged lock sha and was refused ("a generation
# never changes"). Adopt now skips a layer whose legacy data disagrees with its
# current lock rows, and a fetch whose rows are unchanged but whose object differs
# from the one gen/<lock_sha> maps (or lacks) appends its rows again, so the lock
# sha and the generation are new.


def _stale_legacy(tmp_path: Path, data: Path, layers: Path) -> Path:
    """Fetch syn-parts (value 1) so data.lock holds its rows, then return a second
    data folder whose legacy syn-parts folder holds other bytes (value 2)."""
    knob = value_file(tmp_path, 1)
    add_parts(layers, "syn-parts", knob)
    fetch_layer("syn-parts")
    other = tmp_path / "other-data"
    for county in (11, 12):
        part = other / "syn-parts" / f"co_no={county}" / "part.parquet"
        part.parent.mkdir(parents=True)
        ids = [f"{county}-{i}" for i in range(3)] + [f"{county}-0"]
        rows = {"parcel_id": ids, "co_no": [county] * 4, "value": [2] * 4}
        pq.write_table(pa.table(rows), part)
    return other


def test_adopt_skips_a_legacy_layer_that_disagrees_with_its_lock_rows(
    tmp_path: Path, env: tuple[Path, Path], monkeypatch: pytest.MonkeyPatch
) -> None:
    data, layers = env
    other = _stale_legacy(tmp_path, data, layers)
    monkeypatch.setenv("B2P_DATA_DIR", str(other))
    skipped: list[str] = []
    assert adopt(other, layers, skipped=skipped) == []
    assert len(skipped) == 1 and skipped[0].startswith("syn-parts: ")
    assert "data.lock says" in skipped[0]
    assert layer_dir("syn-parts", other) == other / "syn-parts"  # still legacy
    assert verify_lock(data=other) != []  # stale data is still reported


def test_adopt_still_adopts_a_legacy_layer_that_matches_its_lock_rows(
    tmp_path: Path, env: tuple[Path, Path], monkeypatch: pytest.MonkeyPatch
) -> None:
    data, layers = env
    add_parts(layers, "syn-parts", value_file(tmp_path, 1))
    fetch_layer("syn-parts")
    other = tmp_path / "other-data"
    shutil.copytree(layer_dir("syn-parts", data), other / "syn-parts")
    monkeypatch.setenv("B2P_DATA_DIR", str(other))
    skipped: list[str] = []
    assert adopt(other, layers, skipped=skipped) == ["syn-parts"]
    assert skipped == []
    assert verify_lock(data=other) == []


def test_a_fetch_replaces_a_gen_that_holds_a_stale_object_with_a_new_gen(
    tmp_path: Path, env: tuple[Path, Path], monkeypatch: pytest.MonkeyPatch
) -> None:
    """The state main data was left in: gen/<lock_sha> maps the stale object."""
    data, layers = env
    other = _stale_legacy(tmp_path, data, layers)
    monkeypatch.setenv("B2P_DATA_DIR", str(other))
    stale_sha = snapshot_of(other / "syn-parts", dt.date.today()).sha256
    stale = _publish_object(other, "syn-parts", other / "syn-parts", stale_sha)
    old_lock = lock_sha()
    _make_gen(other, old_lock, {"syn-parts": stale_sha})
    _swap_current(other, old_lock)
    assert verify_lock(data=other) != []
    before = len(read_lock(lock_path()).entries)
    fetch_layer("syn-parts")
    pin = pinned(other)
    assert pin.lock_sha == lock_sha() != old_lock
    assert values(layer_dir("syn-parts", other), 11) == [1, 1, 1, 1]
    assert len(read_lock(lock_path()).entries) == before + 2  # re-fetch recorded
    assert verify_lock(data=other) == []
    old_gen = other / "gen" / old_lock
    assert os.readlink(old_gen / "syn-parts").endswith(stale_sha)  # never changed
    assert values(stale, 11) == [2, 2, 2, 2]


def test_a_fetch_into_a_gen_that_lacks_the_layer_makes_a_new_gen(
    tmp_path: Path, env: tuple[Path, Path], monkeypatch: pytest.MonkeyPatch
) -> None:
    """A gen named for the lock sha but without the layer read the legacy folder;
    adding the new object to it would change what a pinned reader sees."""
    data, layers = env
    other = _stale_legacy(tmp_path, data, layers)
    monkeypatch.setenv("B2P_DATA_DIR", str(other))
    old_lock = lock_sha()
    _make_gen(other, old_lock, {})
    _swap_current(other, old_lock)
    fetch_layer("syn-parts")
    assert pinned(other).lock_sha == lock_sha() != old_lock
    assert gen_entries(other / "gen" / old_lock) == {}  # never changed
    assert verify_lock(data=other) == []


def test_an_unchanged_refetch_into_its_own_gen_adds_no_row(
    tmp_path: Path, env: tuple[Path, Path]
) -> None:
    data, layers = env
    add_parts(layers, "syn-parts", value_file(tmp_path, 1))
    fetch_layer("syn-parts")
    sha, count = lock_sha(), len(read_lock(lock_path()).entries)
    fetch_layer("syn-parts")
    assert (lock_sha(), len(read_lock(lock_path()).entries)) == (sha, count)


def test_cli_data_adopt_prints_a_skipped_stale_layer(
    tmp_path: Path,
    env: tuple[Path, Path],
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    data, layers = env
    other = _stale_legacy(tmp_path, data, layers)
    monkeypatch.setenv("B2P_DATA_DIR", str(other))
    capsys.readouterr()
    assert cli.main(["data", "adopt"]) == 0
    out = capsys.readouterr().out
    assert "skipped syn-parts: " in out and "b2p data fetch syn-parts" in out
    assert "nothing to adopt" not in out


def _lock_only_row(source: str) -> LockRow:
    """A lock-only row like the geo rows (D-2.3): no layer object behind it."""
    return LockRow(
        source=source,
        county_fips=None,
        url="https://example.org/planted.zip",
        last_edit_date=dt.date(2025, 9, 22),
        rows=1,
        distinct_ids=1,
        sha256="a" * 64,
        licence_text="public domain (US government work)",
        licence_class="permissive",
        fetched_at=dt.datetime(2026, 11, 7, tzinfo=dt.UTC),
    )


def test_adopt_repoints_current_after_lock_only_rows_moved_the_lock(
    env: tuple[Path, Path], capsys: pytest.CaptureFixture[str]
) -> None:
    """V07b: rows appended to data.lock outside a generation (the V06/V07 geo rows
    before the fix) leave data/current on the old lock sha; adopt then makes the
    generation of the current lock with the same objects and swaps current to it."""
    from b2p.datalock import append_rows

    data, layers = env
    add_layer_folder(layers, layer_manifest("syn-a"))
    (data / "syn-a").mkdir()
    pq.write_table(pa.table({"parcel_id": ["x"]}), data / "syn-a" / "syn-a.parquet")
    assert adopt(data, layers) == ["syn-a"]
    entries = gen_entries(pinned(data).gen)
    append_rows(lock_path(), [_lock_only_row("geo-planted")])
    assert any("fetch or adopt again" in p for p in verify_lock(lock_path(), data))
    assert cli.main(["data", "adopt"]) == 0
    out = capsys.readouterr().out
    assert f"data/current: gen/{lock_sha()}" in out
    pin = pinned(data)
    assert pin.lock_sha == lock_sha()
    assert gen_entries(pin.gen) == entries
    assert verify_lock(lock_path(), data) == []
    assert adopt(data, layers) == []  # a second adopt changes nothing
    assert pinned(data).lock_sha == lock_sha()


def test_append_lock_only_repoints_a_stale_current_when_its_rows_are_present(
    env: tuple[Path, Path],
) -> None:
    """V07b: re-running a lock-only append whose rows are already in data.lock still
    makes the generation of the current lock when data/current is stale."""
    from b2p.datalock import append_lock_only, append_rows

    data, layers = env
    add_layer_folder(layers, layer_manifest("syn-a"))
    (data / "syn-a").mkdir()
    pq.write_table(pa.table({"parcel_id": ["x"]}), data / "syn-a" / "syn-a.parquet")
    adopt(data, layers)
    row = _lock_only_row("geo-planted")
    append_rows(lock_path(), [row])
    assert pinned(data).lock_sha != lock_sha()
    assert append_lock_only([row], data) == lock_sha()
    assert pinned(data).lock_sha == lock_sha()
    assert verify_lock(lock_path(), data) == []
