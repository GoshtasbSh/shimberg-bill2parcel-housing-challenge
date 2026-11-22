# These tests check the V23 live store (ARCH-15, WP2): a run's release Parquet tables
# (atom tables and the place table) opened as Arrow IPC files memory-mapped per
# run_hash, with an LRU evicting by mapped bytes, the release and live tables
# hash-equal, the county band from either store equal to the run's own figures, and
# no partial or foreign file ever read. Session V23 made them; numbers are planted.
import json
from pathlib import Path

import numpy as np
import pyarrow as pa
import pytest
from b2p import atomstore, livestore, places
from test_v21_run_v2 import (  # noqa: F401 (pytest fixtures)
    _class_baseline,
    _fitted_paths,
    assumptions,
    data,
    reg,
    run,
    sha,
)


def test_opening_a_run_maps_its_tables_zero_copy(run: Path) -> None:  # noqa: F811
    store = livestore.LiveStore(budget_bytes=10**9)
    before = pa.total_allocated_bytes()
    got = store.open(run)
    assert pa.total_allocated_bytes() - before < 1_000_000  # mapped, not copied
    assert places.PLACE_FILE in got.tables
    assert f"{atomstore.ATOM_DIR}/12001.parquet" in got.tables
    assert got.mapped_bytes > 0
    assert store.open(run) is got  # one map per run_hash


def test_release_and_live_tables_are_hash_equal(run: Path) -> None:  # noqa: F811
    got = livestore.LiveStore(budget_bytes=10**9).open(run)
    for name, live in got.tables.items():
        release = livestore.release_table(run, name)
        assert atomstore.decoded_sha(live) == atomstore.decoded_sha(release), name


def test_the_band_is_the_runs_own_on_both_stores(run: Path) -> None:  # noqa: F811
    counties = json.loads((run / "counties.json").read_text(encoding="utf-8"))
    want = {r["scenario"]: r for r in counties if r["county_fips"] == "12001"}
    live = livestore.LiveStore(budget_bytes=10**9).open(run).tables[places.PLACE_FILE]
    release = livestore.release_table(run, places.PLACE_FILE)
    for table in (live, release):
        for scenario, row in want.items():
            got = livestore.county_band(table, "12001", scenario)
            band = row.get("permits", row)
            for q in ("p10", "median", "p90"):
                if q in band and band[q] is not None:
                    assert got[q] == pytest.approx(band[q], rel=1e-9, abs=1e-6), (
                        scenario,
                        q,
                    )


def test_the_lru_evicts_the_oldest_run_by_mapped_bytes(
    run: Path,  # noqa: F811
    tmp_path: Path,
) -> None:
    import shutil

    twin = tmp_path / "twin" / run.name
    shutil.copytree(run, twin)
    one = livestore.LiveStore(budget_bytes=10**9).open(run).mapped_bytes
    store = livestore.LiveStore(budget_bytes=int(one * 1.5))
    a = store.open(run)
    store.open(twin)
    assert a.closed and list(store.runs()) == [str(twin)]
    assert store.mapped_bytes() <= int(one * 1.5)


def test_a_release_table_with_another_sha_is_refused(
    run: Path,  # noqa: F811
    tmp_path: Path,
) -> None:
    import shutil

    bad = tmp_path / "bad" / run.name
    shutil.copytree(run, bad)
    path = bad / places.PLACE_FILE
    path.write_bytes(path.read_bytes() + b"x")
    with pytest.raises(ValueError, match="sha"):
        livestore.LiveStore(budget_bytes=10**9).open(bad)


def test_a_partial_or_foreign_live_file_is_rebuilt_never_read(
    run: Path,  # noqa: F811
    tmp_path: Path,
) -> None:
    import shutil

    cp = tmp_path / "cp" / run.name
    shutil.copytree(run, cp)
    livestore.LiveStore(budget_bytes=10**9).open(cp)
    live = livestore.live_path(cp, places.PLACE_FILE)
    live.write_bytes(live.read_bytes()[:100])  # cut mid-file
    got = livestore.LiveStore(budget_bytes=10**9).open(cp)
    t = got.tables[places.PLACE_FILE]
    assert atomstore.decoded_sha(t) == atomstore.decoded_sha(
        livestore.release_table(cp, places.PLACE_FILE)
    )
    meta = livestore.live_path(cp, livestore.LIVE_META)
    rec = json.loads(meta.read_text(encoding="utf-8"))
    rec["run_hash"] = "f" * 64  # another run's record
    meta.write_text(json.dumps(rec), encoding="utf-8")
    again = livestore.LiveStore(budget_bytes=10**9).open(cp)
    assert np.array_equal(
        again.tables[places.PLACE_FILE]
        .column("units")
        .combine_chunks()
        .flatten()
        .to_numpy(),
        t.column("units").combine_chunks().flatten().to_numpy(),
    )


def _plant_wrong_twin(cp: Path) -> None:
    """Replace the place table's live twin by a valid IPC file of another table."""
    live = livestore.live_path(cp, places.PLACE_FILE)
    other = livestore.release_table(cp, places.PLACE_FILE).slice(0, 1)
    live.write_bytes(atomstore.ipc_file(other))


@pytest.mark.parametrize("break_meta", [False, True])
def test_a_valid_but_wrong_twin_is_never_read(
    run: Path,  # noqa: F811
    tmp_path: Path,
    break_meta: bool,
) -> None:
    import shutil

    cp = tmp_path / f"w{int(break_meta)}" / run.name
    shutil.copytree(run, cp)
    livestore.LiveStore(budget_bytes=10**9).open(cp)
    _plant_wrong_twin(cp)
    if break_meta:  # the recorded release sha is another file's
        meta = livestore.live_path(cp, livestore.LIVE_META)
        rec = json.loads(meta.read_text(encoding="utf-8"))
        rec["files"][places.PLACE_FILE]["release_sha"] = "0" * 64
        rec["files"][places.PLACE_FILE]["ipc_sha"] = (
            __import__("hashlib")
            .sha256(livestore.live_path(cp, places.PLACE_FILE).read_bytes())
            .hexdigest()
        )
        meta.write_text(json.dumps(rec), encoding="utf-8")
    t = livestore.LiveStore(budget_bytes=10**9).open(cp).tables[places.PLACE_FILE]
    want = livestore.release_table(cp, places.PLACE_FILE)
    assert atomstore.decoded_sha(t) == atomstore.decoded_sha(want)


def test_the_band_snaps_rounding_noise_to_zero() -> None:
    n = 4

    def lst(v):
        return pa.FixedSizeListArray.from_arrays(pa.array(v, pa.float64()), n)

    t = pa.table({
        "county_fips": ["12001", "12001"], "scenario": ["s", "s"],
        "side": ["bill", "today"], "place": ["", ""],
        "units": lst([100.0 + 1e-13] * n + [100.0] * n),
        "adu": lst([0.0] * 2 * n), "new_plat": [0.0, 0.0],
    })  # fmt: skip
    assert livestore.county_band(t, "12001", "s") == {
        "p10": 0.0,
        "median": 0.0,
        "p90": 0.0,
    }


def test_a_run_refused_midway_closes_the_maps_it_opened(
    run: Path,  # noqa: F811
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The atom table maps first; a place table with another sha is then refused,
    and the map already opened is closed, never leaked (V23 WP3 lead edge)."""
    import shutil

    cp = tmp_path / "mid" / run.name
    shutil.copytree(run, cp)
    path = cp / places.PLACE_FILE
    path.write_bytes(path.read_bytes() + b"x")
    opened: list = []
    real = pa.memory_map

    def spy(*a: object, **k: object) -> object:
        m = real(*a, **k)
        opened.append(m)
        return m

    monkeypatch.setattr(livestore.pa, "memory_map", spy)
    with pytest.raises(ValueError, match="sha"):
        livestore.LiveStore(budget_bytes=10**9).open(cp)
    assert opened and all(m.closed for m in opened)


def test_a_map_is_closed_on_any_error_while_its_table_is_read(
    run: Path,  # noqa: F811
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """An error other than OSError or ArrowInvalid while the IPC table is read (here
    a planted RuntimeError) still closes the map just opened, then propagates."""
    opened: list = []
    real = pa.memory_map

    def spy(*a: object, **k: object) -> object:
        m = real(*a, **k)
        opened.append(m)
        return m

    def broken(*_a: object, **_k: object) -> object:
        raise RuntimeError("planted read failure")

    monkeypatch.setattr(livestore.pa, "memory_map", spy)
    monkeypatch.setattr(livestore.pa.ipc, "open_file", broken)
    with pytest.raises(RuntimeError, match="planted"):
        livestore.LiveStore(budget_bytes=10**9).open(run)
    assert opened and all(m.closed for m in opened)
