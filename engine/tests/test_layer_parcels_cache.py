# These tests check the kept feature ids of the FGIO parcels fetch: an unchanged
# geodatabase skips the CO_NO pass and writes the same bytes, and a changed file, a
# damaged or tampered id file, or a county not kept runs the pass again. Session 03
# made them after a review; every geodatabase is synthetic, written into tmp_path.
import importlib.util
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
    assert calls == [[11]]
    assert second == first and list(first) == ["co_no=11"]


def test_a_changed_geodatabase_runs_the_pass_again(
    gdb: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    script = _script()
    calls = counting(script, monkeypatch)
    before = run(script, tmp_path / "a", [11])
    parcels_gdb(gdb, ROWS[5:])  # same file names, other rows
    got = run(script, tmp_path / "b", [11])
    assert calls == [[11], [11]] and got != before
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
    assert calls == [[11, 12], [11, 12]]


def test_a_damaged_kept_file_is_passed_over(
    gdb: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    script = _script()
    honest = run(script, tmp_path / "a", [11])
    (tmp_path / "data" / "tmp" / script.CACHE_NAME).write_bytes(b"not a zip")
    calls = counting(script, monkeypatch)
    assert run(script, tmp_path / "b", [11]) == honest
    assert calls == [[11]]


def test_a_county_not_kept_runs_the_pass_and_is_kept_beside_the_others(
    gdb: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    script = _script()
    calls = counting(script, monkeypatch)
    run(script, tmp_path / "a", [11])
    both = run(script, tmp_path / "b", [11, 12])
    assert run(script, tmp_path / "c", [12]) == {"co_no=12": both["co_no=12"]}
    assert calls == [[11], [11, 12]]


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
