# These tests check the V04 WP3 parts of the reuse check: the numeric fingerprint must
# be present and match the output files, the store is checked first by the store
# fingerprint the run recorded, and tampered chunk county lists are refused cleanly.
# Session V04 made them; every store is synthetic.
import errno
import json
import os
import shutil
from pathlib import Path
from typing import Any

import pytest
from b2p import io, numprint, reuse
from b2p.pipeline import run_deterministic
from b2p.runs import DETERMINISTIC, run_simulation
from synth_store import build_sample, write_illustrative_assumptions

SCENARIOS = ["fees-benchmark"]


@pytest.fixture(scope="module")
def data(tmp_path_factory: pytest.TempPathFactory) -> Path:
    root = build_sample(tmp_path_factory.mktemp("reuse-fp-sample") / "data")
    write_illustrative_assumptions(root / "illustrative.yaml")
    return root


@pytest.fixture(scope="module")
def det(data: Path, tmp_path_factory: pytest.TempPathFactory) -> Path:
    return run_deterministic([11], SCENARIOS, tmp_path_factory.mktemp("det"), data)


@pytest.fixture(scope="module")
def sim(data: Path, tmp_path_factory: pytest.TempPathFactory) -> Path:
    return run_simulation(
        [11],
        SCENARIOS,
        tmp_path_factory.mktemp("sim"),
        draws=32,
        seed=3,
        data=data,
        assumptions=data / "illustrative.yaml",
    )


def copy(folder: Path, out: Path) -> Path:
    out.mkdir(parents=True, exist_ok=True)
    return Path(shutil.copytree(folder, out / folder.name))


def edit(path: Path, change: Any) -> None:
    value = json.loads(path.read_text(encoding="utf-8"))
    change(value)
    path.write_text(json.dumps(value), encoding="utf-8")


def test_good_folders_verify(det: Path, sim: Path, data: Path) -> None:
    reuse.verify_run_folder(det, det.name, data)
    reuse.verify_run_folder(sim, sim.name, data)


def test_missing_fingerprint_is_refused(det: Path, data: Path, tmp_path: Path) -> None:
    final = copy(det, tmp_path)
    edit(final / "run.json", lambda r: r.pop("fingerprint"))
    with pytest.raises(reuse.ReuseError, match="numeric fingerprint"):
        reuse.verify_run_folder(final, final.name, data)


def test_tampered_fingerprint_is_refused(det: Path, data: Path, tmp_path: Path) -> None:
    final = copy(det, tmp_path)

    def change(r: dict[str, Any]) -> None:
        r["fingerprint"]["outputs"]["today.parquet"]["rows"] += 1

    edit(final / "run.json", change)
    with pytest.raises(reuse.ReuseError, match="digest"):
        reuse.verify_run_folder(final, final.name, data)


def test_fingerprint_that_does_not_match_the_files_is_refused(
    det: Path, data: Path, tmp_path: Path
) -> None:
    for rel, key in (
        ("today.parquet", "rows"),
        ("fees-benchmark/funnel.json", "numbers"),
    ):
        final = copy(det, tmp_path / key)

        def change(r: dict[str, Any], rel: str = rel, key: str = key) -> None:
            outs = r["fingerprint"]["outputs"]
            outs[rel][key] += 1
            r["fingerprint"]["sha256"] = numprint.digest(outs)

        edit(final / "run.json", change)
        with pytest.raises(reuse.ReuseError, match="does not match"):
            reuse.verify_run_folder(final, final.name, data)


def test_chunk_fingerprint_is_checked(sim: Path, data: Path, tmp_path: Path) -> None:
    final = copy(sim, tmp_path)
    (chunk,) = list((final / DETERMINISTIC).iterdir())
    edit(chunk / "run.json", lambda r: r.pop("fingerprint"))
    with pytest.raises(reuse.ReuseError, match="numeric fingerprint"):
        reuse.verify_run_folder(final, final.name, data)


def test_recorded_store_fingerprint_skips_the_store_read(
    det: Path, sim: Path, data: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    import b2p.pipeline
    import b2p.runs

    def boom(*a: Any, **k: Any) -> Any:
        raise AssertionError("the store was read")

    monkeypatch.setattr(b2p.pipeline, "read_parcels", boom)
    monkeypatch.setattr(b2p.runs, "current_store_hashes", boom)
    reuse.verify_run_folder(det, det.name, data)
    reuse.verify_run_folder(sim, sim.name, data)


def test_without_a_store_fingerprint_the_store_is_read(
    det: Path, sim: Path, data: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    import b2p.pipeline
    import b2p.runs

    calls: list[str] = []
    real_read, real_hashes = b2p.pipeline.read_parcels, b2p.runs.current_store_hashes

    def read(*a: Any, **k: Any) -> Any:
        calls.append("parcels")
        return real_read(*a, **k)

    def hashes(*a: Any, **k: Any) -> Any:
        calls.append("store")
        return real_hashes(*a, **k)

    monkeypatch.setattr(b2p.pipeline, "read_parcels", read)
    monkeypatch.setattr(b2p.runs, "current_store_hashes", hashes)
    d = copy(det, tmp_path / "d")
    edit(d / "run.json", lambda r: r.update(store_fingerprint=None))
    reuse.verify_run_folder(d, d.name, data)
    s = copy(sim, tmp_path / "s")
    edit(s / "manifest.json", lambda m: m.update(store_fingerprint=None))
    reuse.verify_run_folder(s, s.name, data)
    assert calls == ["parcels", "store"]


def test_store_fingerprint_changes_with_any_view_file(
    data: Path, tmp_path: Path
) -> None:
    other = tmp_path / "data"
    shutil.copytree(data, other, symlinks=True)
    before = reuse.store_fingerprint(data)
    assert before is not None and before == reuse.store_fingerprint(data)
    # Same size, same modified time, one byte changed: a stat check would miss it.
    from b2p.store import build_store

    (other / "b2p.duckdb").unlink()
    build_store(other)
    base = reuse.store_fingerprint(other)
    (part,) = list((other / "nal-dor" / "co_no=11").glob("*.parquet"))
    st = os.stat(part)
    body = bytearray(part.read_bytes())
    body[len(body) // 2] ^= 1
    part.write_bytes(bytes(body))
    os.utime(part, ns=(st.st_atime_ns, st.st_mtime_ns))
    assert reuse.store_fingerprint(other) != base


@pytest.mark.parametrize("bad", [[[11]], 11, None, ["11"], [True]])
def test_tampered_chunk_counties_are_refused_not_crashed(
    bad: Any, sim: Path, data: Path, tmp_path: Path
) -> None:
    final = copy(sim, tmp_path)
    (chunk,) = list((final / DETERMINISTIC).iterdir())
    edit(chunk / "run.json", lambda r: r.update(counties=bad))
    with pytest.raises(reuse.ReuseError, match="county"):
        reuse.verify_run_folder(final, final.name, data)


@pytest.mark.parametrize("code", [errno.ENOTEMPTY, errno.EEXIST])
def test_move_dir_new_fallback_loser_sees_file_exists(
    code: int, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # No exclusive rename here; another publisher fills dst between the check and
    # os.replace, which then fails with ENOTEMPTY or EEXIST: the loser must get
    # FileExistsError (and reuse the winner), never a bare OSError.
    src, dst = tmp_path / "src", tmp_path / "dst"
    src.mkdir()
    monkeypatch.setattr(io, "_rename_no_replace", lambda a, b: False)

    def replace(a: Any, b: Any) -> None:
        raise OSError(code, os.strerror(code), str(a), None, str(b))

    monkeypatch.setattr(io.os, "replace", replace)
    with pytest.raises(FileExistsError):
        io.move_dir_new(src, dst)
    assert src.is_dir()
