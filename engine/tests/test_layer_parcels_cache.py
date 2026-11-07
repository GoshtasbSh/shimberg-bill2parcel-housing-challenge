# These tests check the kept feature ids of the FGIO parcels fetch: an unchanged
# geodatabase skips the CO_NO pass and writes the same bytes, and a changed file, a
# damaged or tampered id file, or a county not kept runs the pass again. Session 03
# made them after a review; every geodatabase is synthetic, written into tmp_path.
# Session V06 added CO_NO 0 to the pass: its rows are counted, never written.
import importlib.util
import io
from pathlib import Path
from types import ModuleType
from typing import Any

import numpy as np
import pytest
import shapely
from b2p import fingerprint as fp
from synth import REAL_LAYERS, SYN_PARCELS, parcels_gdb

ROWS = [
    *SYN_PARCELS,
    (12, "SYN-TWELVE", shapely.box(570_000, 640_000, 570_040, 640_030)),
]


def _script() -> ModuleType:
    path = REAL_LAYERS / "parcels-fgio" / "fetch.py"
    spec = importlib.util.spec_from_file_location("b2p_test_fgio_cache", path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.fixture
def gdb(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    monkeypatch.setenv("B2P_DATA_DIR", str(tmp_path / "data"))
    monkeypatch.delenv("B2P_FGIO_LAYER", raising=False)
    path = parcels_gdb(tmp_path / "Parcels.gdb", ROWS)
    monkeypatch.setenv("B2P_FGIO_GDB", str(path))
    return path


def run(script: ModuleType, out: Path, counties: list[int]) -> dict[str, bytes]:
    out.mkdir()
    script.fetch(out, counties)
    return {p.parent.name: p.read_bytes() for p in sorted(out.glob("*/part.parquet"))}


def counting(script: ModuleType, monkeypatch: pytest.MonkeyPatch) -> list[list[int]]:
    """Record each CO_NO pass the script runs."""
    calls: list[list[int]] = []
    real = script._county_rows

    def wrapped(path: Path, layer: str, numbers: list[int]) -> Any:
        calls.append(list(numbers))
        return real(path, layer, numbers)

    monkeypatch.setattr(script, "_county_rows", wrapped)
    return calls


def test_an_unchanged_geodatabase_skips_the_pass_and_writes_the_same_bytes(
    gdb: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    script = _script()
    calls = counting(script, monkeypatch)
    first = run(script, tmp_path / "a", [11])
    second = run(script, tmp_path / "b", [11])
    assert calls == [[0, 11]]
    assert second == first and list(first) == ["co_no=11"]


def test_a_changed_geodatabase_runs_the_pass_again(
    gdb: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    script = _script()
    calls = counting(script, monkeypatch)
    before = run(script, tmp_path / "a", [11])
    parcels_gdb(gdb, ROWS[5:])  # same file names, other rows
    got = run(script, tmp_path / "b", [11])
    assert calls == [[0, 11], [0, 11]] and got != before
    fresh = _script()  # a script that has never kept anything sees the same
    (tmp_path / "data" / "tmp" / script.CACHE_NAME).unlink()
    assert run(fresh, tmp_path / "c", [11]) == got


def test_tampered_kept_ids_are_caught_and_the_pass_runs_again(
    gdb: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    script = _script()
    calls = counting(script, monkeypatch)
    honest = run(script, tmp_path / "a", [11, 12])
    cache = tmp_path / "data" / "tmp" / script.CACHE_NAME
    with np.load(cache) as kept:
        arrays = {name: kept[name] for name in kept.files}
    arrays["co_11"] = arrays["co_12"].copy()  # ids of county 12 filed under 11
    with cache.open("wb") as file:
        np.savez(file, **arrays)
    assert run(script, tmp_path / "b", [11, 12]) == honest
    assert calls == [[0, 11, 12], [0, 11, 12]]


def _npy() -> bytes:
    buffer = io.BytesIO()
    np.save(buffer, np.arange(3))
    return buffer.getvalue()


DAMAGE = {
    "empty": lambda data: b"",
    "not a zip": lambda data: b"not a zip",
    "cut in half": lambda data: data[: len(data) // 2],
    "cut before the end": lambda data: data[:-100],
    "an .npy, not an .npz": lambda data: _npy(),
}


@pytest.mark.parametrize("damage", list(DAMAGE), ids=list(DAMAGE))
def test_a_damaged_kept_file_is_passed_over(
    damage: str, gdb: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    script = _script()
    honest = run(script, tmp_path / "a", [11])
    cache = tmp_path / "data" / "tmp" / script.CACHE_NAME
    cache.write_bytes(DAMAGE[damage](cache.read_bytes()))
    assert script._load(cache) is None
    calls = counting(script, monkeypatch)
    assert run(script, tmp_path / "b", [11]) == honest
    assert calls == [[0, 11]]
    calls.clear()  # the damaged file was replaced by a good one
    assert run(script, tmp_path / "c", [11]) == honest
    assert calls == []


def test_a_shrunk_id_count_in_a_large_kept_array_is_caught(tmp_path: Path) -> None:
    # A zip member's CRC is only checked when it is read to its end, and zipfile
    # reads at least 4096 bytes at a time, so a header that claims fewer ids than an
    # array of more than 4 KB holds would load a shorter list with no error at all.
    # The file's own digest catches it.
    script = _script()
    cache = tmp_path / "kept.npz"
    script._save(cache, "ab" * 32, [], {11: np.arange(10_000, dtype=np.int64)})
    assert script._load(cache) is not None
    data = cache.read_bytes()
    shrunk = data.replace(b"'shape': (10000,)", b"'shape': (  100,)", 1)
    assert shrunk != data
    cache.write_bytes(shrunk)
    with np.load(cache) as kept:  # numpy alone takes it
        assert len(kept["co_11"]) == 100
    assert script._load(cache) is None


def test_the_kept_file_digest_covers_every_id_and_every_county(
    gdb: Path, tmp_path: Path
) -> None:
    script = _script()
    run(script, tmp_path / "a", [11, 12])
    cache = tmp_path / "data" / "tmp" / script.CACHE_NAME
    with np.load(cache) as kept:
        good = {n: kept[n] for n in kept.files}
    assert script._load(cache) is not None
    for name in [n for n in good if n.startswith("co_")]:
        # a well-formed file, but under the old digest: one id less (when it holds
        # any; co_0 of this file holds none), then no county
        fewer = [good | {name: good[name][:-1]}] if len(good[name]) else []
        for changed in [*fewer, {**good, name: None}]:
            np.savez(cache, **{n: a for n, a in changed.items() if a is not None})
            assert script._load(cache) is None


def test_a_county_not_kept_runs_the_pass_and_is_kept_beside_the_others(
    gdb: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    script = _script()
    calls = counting(script, monkeypatch)
    run(script, tmp_path / "a", [11])
    both = run(script, tmp_path / "b", [11, 12])
    assert run(script, tmp_path / "c", [12]) == {"co_no=12": both["co_no=12"]}
    assert calls == [[0, 11], [0, 11, 12]]


def test_a_geodatabase_that_changes_during_the_fetch_is_refused_and_not_kept(
    gdb: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    script = _script()
    real = script._county_rows

    def edit_meanwhile(path: Path, layer: str, numbers: list[int]) -> Any:
        rows = real(path, layer, numbers)
        with (path / "timestamps").open("ab") as file:
            file.write(b"\0")
        return rows

    monkeypatch.setattr(script, "_county_rows", edit_meanwhile)
    (tmp_path / "a").mkdir()
    with pytest.raises(ValueError, match="changed while it was read"):
        script.fetch(tmp_path / "a", [11])
    assert not (tmp_path / "data" / "tmp" / script.CACHE_NAME).exists()


def test_the_fingerprint_follows_every_byte_name_and_piece(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(fp, "PIECE", 7)  # many pieces, one cut mid-file
    monkeypatch.setattr(fp, "BUFFER", 3)
    folder = tmp_path / "f"
    folder.mkdir()
    (folder / "a").write_bytes(bytes(range(50)))
    (folder / "b").write_bytes(b"")
    base = fp.fingerprint(fp.folder_files(folder), "salt")
    assert fp.fingerprint(fp.folder_files(folder), "salt", threads=1) == base
    assert fp.fingerprint(fp.folder_files(folder), "other salt") != base
    (folder / "a").write_bytes(bytes(range(49)) + b"\xff")
    assert fp.fingerprint(fp.folder_files(folder), "salt") != base
    (folder / "a").write_bytes(bytes(range(50)))
    (folder / "b").rename(folder / "c")
    assert fp.fingerprint(fp.folder_files(folder), "salt") != base
