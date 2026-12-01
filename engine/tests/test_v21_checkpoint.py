# These tests check the county checkpoints of a simulation run (V21 WP3, ARCH-14,
# lead decision "WP3 checkpoint design" 2026-11-16): one checkpoint per county chunk
# in out/.ckpt-<run_id>/, keyed by the run hash and the chunk's county fips, written
# whole; a resumed run gives the same bytes as a fresh one, also after a kill in the
# middle of a checkpoint write; a foreign, corrupt or other-code checkpoint is never
# read. Session V21 made them; every number is synthetic (the sample store).
import json
import os
import re
import signal
import sys
import time
from pathlib import Path
from typing import Any

import numpy as np
import pytest
from b2p import checkpoint, histograms, runs
from b2p.io import spawn
from b2p.runs import run_simulation
from synth_store import build_sample, write_illustrative_assumptions

ROOT = Path(__file__).resolve().parents[2]
SCENARIOS = ["adu-benchmark", "fees-benchmark"]
DRAWS = 64
VOLATILE = {
    "started_utc", "finished_utc", "timings_s", "timings", "elapsed_s", "started_at",
    "duration_s",
}  # fmt: skip


@pytest.fixture(scope="module", autouse=True)
def _class_baseline(class_baseline_module: Path) -> Path:
    return class_baseline_module


@pytest.fixture(scope="module")
def data(tmp_path_factory: pytest.TempPathFactory) -> Path:
    return build_sample(tmp_path_factory.mktemp("sample") / "data")


@pytest.fixture(scope="module")
def assumptions(data: Path) -> Path:
    return write_illustrative_assumptions(data / "illustrative.yaml")


def go(out: Path, data: Path, assumptions: Path, chunk: int = 1, **kw: Any) -> Path:
    return run_simulation(
        [11, 12], SCENARIOS, out, draws=DRAWS, seed=7, data=data, chunk=chunk,
        assumptions=assumptions, **kw,
    )  # fmt: skip


def _masked(value: Any) -> Any:
    if isinstance(value, dict):
        return {k: _masked(v) for k, v in value.items() if k not in VOLATILE}
    if isinstance(value, list):
        return [_masked(v) for v in value]
    return value


_TIMING = re.compile(r": \d+\.\d{3} s$")


def same_run(a: Path, b: Path) -> None:
    """Every published file of a and b is the same bytes; run.json, manifest.json
    and run.log only up to their timings and start times."""
    files_a = sorted(p.relative_to(a) for p in a.rglob("*") if p.is_file())
    files_b = sorted(p.relative_to(b) for p in b.rglob("*") if p.is_file())
    assert files_a == files_b
    for rel in files_a:
        x, y = (a / rel).read_bytes(), (b / rel).read_bytes()
        if rel.suffix == ".json" and rel.name in ("run.json", "manifest.json"):
            assert _masked(json.loads(x)) == _masked(json.loads(y)), rel
        elif rel.name == "run.log":
            lx = [_TIMING.sub("", s) for s in x.decode().splitlines()]
            ly = [_TIMING.sub("", s) for s in y.decode().splitlines()]
            assert lx == ly, rel
        else:
            assert x == y, rel


class Stop(Exception):
    """Raised by a test to stop a run after its chunk stage."""


def _interrupted(monkeypatch: pytest.MonkeyPatch, out: Path, *args: Any,
                 **kw: Any) -> Path:  # fmt: skip
    """Run until every chunk is checkpointed, stop it, return the checkpoint folder."""
    with monkeypatch.context() as mp:
        mp.setattr(runs, "ceiling_bases", _raise)
        with pytest.raises(Stop):
            go(out, *args, **kw)
    folders = list(out.glob(f"{checkpoint.PREFIX}*"))
    assert len(folders) == 1
    return folders[0]


def _raise(*_: Any, **__: Any) -> Any:
    raise Stop


def _count_builds(monkeypatch: pytest.MonkeyPatch) -> list[int]:
    calls: list[int] = []
    real = runs.build

    def spy(*a: Any, **k: Any) -> Any:
        calls.append(1)
        return real(*a, **k)

    monkeypatch.setattr(runs, "build", spy)
    return calls


# --- resume == fresh ----------------------------------------------------------------


@pytest.fixture(scope="module")
def fresh(data: Path, assumptions: Path,
          tmp_path_factory: pytest.TempPathFactory) -> Path:  # fmt: skip
    return go(tmp_path_factory.mktemp("fresh"), data, assumptions)


def test_a_fresh_run_leaves_no_checkpoint_folder(fresh: Path) -> None:
    assert not list(fresh.parent.glob(f"{checkpoint.PREFIX}*"))


def test_a_resumed_run_reads_its_checkpoints_and_equals_a_fresh_run(
    data: Path, assumptions: Path, fresh: Path, tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:  # fmt: skip
    ck = _interrupted(monkeypatch, tmp_path, data, assumptions)
    names = sorted(p.name for p in ck.glob("chunk-*.ckpt"))
    assert names == ["chunk-12001.ckpt", "chunk-12003.ckpt"]
    calls = _count_builds(monkeypatch)
    resumed = go(tmp_path, data, assumptions)
    assert calls == []  # no chunk was built again
    assert resumed.name == fresh.name
    same_run(fresh, resumed)
    assert not ck.exists()  # removed once the run is published


def test_the_checkpoint_key_is_the_run_hash_and_the_fips(
    data: Path, assumptions: Path, fresh: Path, tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:  # fmt: skip
    """Chunk size 1 (lead (d)): the key is exactly (run_hash, fips)."""
    ck = _interrupted(monkeypatch, tmp_path, data, assumptions)
    assert ck.name == f"{checkpoint.PREFIX}{fresh.name}"
    for fips in ("12001", "12003"):
        head = checkpoint.header(ck / f"chunk-{fips}.ckpt")
        assert head["run_hash"] == fresh.name and head["fips"] == [fips]
        assert head["format"] == checkpoint.FORMAT
        assert head["code_id"] == checkpoint.code_id()


def test_chunk_size_one_and_four_give_the_same_results(
    data: Path, assumptions: Path, fresh: Path, tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:  # fmt: skip
    ck = _interrupted(monkeypatch, tmp_path / "four", data, assumptions, chunk=4)
    assert [p.name for p in ck.glob("chunk-*.ckpt")] == ["chunk-12001,12003.ckpt"]
    four = go(tmp_path / "four", data, assumptions, chunk=4)
    for name in ("state.json", "counties.json", "funnel.json"):
        assert (four / name).read_bytes() == (fresh / name).read_bytes(), name


def test_only_the_missing_chunk_is_built_again(
    data: Path, assumptions: Path, fresh: Path, tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:  # fmt: skip
    ck = _interrupted(monkeypatch, tmp_path, data, assumptions)
    (ck / "chunk-12003.ckpt").unlink()
    calls = _count_builds(monkeypatch)
    resumed = go(tmp_path, data, assumptions)
    assert len(calls) == 1
    same_run(fresh, resumed)


# --- never read: foreign, corrupt, partial, other code -----------------------------


@pytest.mark.parametrize("damage", ["truncate", "flip", "garbage", "empty"])
def test_a_corrupt_checkpoint_is_ignored(
    data: Path, assumptions: Path, fresh: Path, tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch, damage: str,
) -> None:  # fmt: skip
    ck = _interrupted(monkeypatch, tmp_path, data, assumptions)
    path = ck / "chunk-12001.ckpt"
    body = path.read_bytes()
    if damage == "truncate":
        path.write_bytes(body[: len(body) // 2])
    elif damage == "flip":
        path.write_bytes(body[:-10] + bytes([body[-10] ^ 0xFF]) + body[-9:])
    elif damage == "garbage":
        path.write_bytes(os.urandom(len(body)))
    else:
        path.write_bytes(b"")
    assert checkpoint.read(ck, fresh.name, ["12001"]) is None
    calls = _count_builds(monkeypatch)
    resumed = go(tmp_path, data, assumptions)
    assert len(calls) == 1
    same_run(fresh, resumed)


def test_a_checkpoint_of_another_run_hash_is_ignored(
    data: Path, assumptions: Path, fresh: Path, tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:  # fmt: skip
    ck = _interrupted(monkeypatch, tmp_path, data, assumptions)
    other = "0" * 64
    payload = checkpoint.read(ck, fresh.name, ["12001"])
    assert payload is not None
    checkpoint.write(ck, other, ["12001"], payload)  # a foreign file, same name
    assert checkpoint.read(ck, fresh.name, ["12001"]) is None
    calls = _count_builds(monkeypatch)
    same_run(fresh, go(tmp_path, data, assumptions))
    assert len(calls) == 1


def test_a_checkpoint_under_the_wrong_fips_is_ignored(
    data: Path, assumptions: Path, fresh: Path, tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:  # fmt: skip
    ck = _interrupted(monkeypatch, tmp_path, data, assumptions)
    (ck / "chunk-12003.ckpt").write_bytes((ck / "chunk-12001.ckpt").read_bytes())
    assert checkpoint.read(ck, fresh.name, ["12003"]) is None
    same_run(fresh, go(tmp_path, data, assumptions))


def test_a_checkpoint_of_other_engine_code_is_ignored(
    data: Path, assumptions: Path, fresh: Path, tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:  # fmt: skip
    """Lead (a): same run hash, another code id: recompute, never reuse."""
    ck = _interrupted(monkeypatch, tmp_path, data, assumptions)
    assert checkpoint.read(ck, fresh.name, ["12001"]) is not None
    monkeypatch.setattr(checkpoint, "code_id", lambda: "f" * 64)
    assert checkpoint.read(ck, fresh.name, ["12001"]) is None
    calls = _count_builds(monkeypatch)
    resumed = go(tmp_path, data, assumptions)
    assert len(calls) == 2
    same_run(fresh, resumed)


_KILL = """
import os, signal, sys
from pathlib import Path
sys.path[:0] = [{tests!r}, {engine!r}]
from b2p import checkpoint, pipeline, runs
from class_baseline import FIXTURE
pipeline.BASELINE = FIXTURE
real = checkpoint.atomic_write
seen = []
def dying(path, data, **kw):
    seen.append(path.name)
    if len(seen) == {nth}:
        # write half the body to the temp name, then die before the rename
        temp = path.with_name(".tmp-" + path.name + ".dying.tmp")
        temp.write_bytes(bytes(data)[: len(data) // 2])
        os.kill(os.getpid(), signal.SIGKILL)
    return real(path, data, **kw)
checkpoint.atomic_write = dying
runs.run_simulation([11, 12], {scenarios!r}, Path({out!r}), draws={draws}, seed=7,
                    data=Path({data!r}), chunk=1, assumptions=Path({assumptions!r}))
"""


@pytest.mark.parametrize("nth", [1, 2])
def test_a_kill_in_the_middle_of_a_checkpoint_write_then_resume_equals_fresh(
    data: Path, assumptions: Path, fresh: Path, tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch, nth: int,
) -> None:  # fmt: skip
    from class_baseline import FIXTURE  # noqa: F401  (the child imports it)

    script = _KILL.format(
        tests=str(ROOT / "engine" / "tests"), engine=str(ROOT / "engine"),
        scenarios=SCENARIOS, out=str(tmp_path), draws=DRAWS, data=str(data),
        assumptions=str(assumptions), nth=nth,
    )  # fmt: skip
    # close_fds=False lets CPython use posix_spawn (no fork): a fork of this
    # multithreaded test process can crash on macOS before the exec (SIGSEGV seen).
    child = spawn(  # V21: posix_spawn via b2p.io.spawn
        [sys.executable, "-c", script], timeout=600,
        env={**os.environ, "PYTHONPATH": "", "PYTHONFAULTHANDLER": "1"},
    )  # fmt: skip
    assert child.returncode == -signal.SIGKILL, child.stderr.decode()[-2000:]
    ck = next(tmp_path.glob(f"{checkpoint.PREFIX}*"))
    whole = sorted(p.name for p in ck.glob("chunk-*.ckpt"))
    assert len(whole) == nth - 1  # the dying write never reached its name
    assert list(ck.glob(".tmp-*"))  # the partial temp file is there, never read
    calls = _count_builds(monkeypatch)
    resumed = go(tmp_path, data, assumptions)
    assert len(calls) == 2 - (nth - 1)
    same_run(fresh, resumed)


# --- the codec: no pickle, exact round trip, an allowlist ---------------------------


def test_the_codec_round_trips_a_histogram_piece_exactly(
    data: Path, assumptions: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:  # fmt: skip
    pieces: list[Any] = []
    real = runs.build

    def keep(*a: Any, **k: Any) -> Any:
        h = real(*a, **k)
        pieces.append(h)
        return h

    monkeypatch.setattr(runs, "build", keep)
    _interrupted(monkeypatch, tmp_path, data, assumptions)
    h = pieces[0]
    back = checkpoint.decode(*checkpoint.encode(h))
    assert isinstance(back, histograms.Histograms)
    tree, arrays = checkpoint.encode(back)
    tree0, arrays0 = checkpoint.encode(h)
    assert tree == tree0 and len(arrays) == len(arrays0)
    assert all(
        a.dtype == b.dtype and a.shape == b.shape and a.tobytes() == b.tobytes()
        for a, b in zip(arrays, arrays0, strict=True)
    )


def test_the_codec_keeps_floats_keys_and_scalar_types_exactly() -> None:
    value = {
        ("a", 1): [float("nan"), -0.0, float("inf"), 1e-310, 0.1],
        "s": (np.float64(2.5), np.int64(7), True, None, "x"),
        3: np.arange(5, dtype=np.int8),
    }
    back = checkpoint.decode(*checkpoint.encode(value))
    assert list(back) == [("a", 1), "s", 3]
    f = back[("a", 1)]
    assert np.isnan(f[0]) and str(f[1]) == "-0.0" and f[2] == float("inf")
    assert f[3] == 1e-310 and f[4] == 0.1
    assert type(back["s"][0]) is np.float64 and type(back["s"][1]) is np.int64
    assert back["s"][2:] == (True, None, "x")
    assert back[3].dtype == np.int8 and back[3].tolist() == [0, 1, 2, 3, 4]


def test_the_codec_refuses_an_unknown_class_and_object_arrays() -> None:
    class Odd:
        pass

    with pytest.raises(TypeError, match="checkpoint"):
        checkpoint.encode(Odd())
    with pytest.raises(TypeError, match="object"):
        checkpoint.encode(np.array([object()], dtype=object))
    tree, arrays = checkpoint.encode({"x": 1})
    bad = json.dumps({"$c": "os.system", "f": {}}).encode()
    with pytest.raises(ValueError, match="allow"):
        checkpoint.decode(bad, arrays)


def test_a_checkpoint_file_never_holds_a_pickle(tmp_path: Path) -> None:
    checkpoint.write(tmp_path, "1" * 64, ["12001"], {"a": np.arange(3)})
    body = (tmp_path / "chunk-12001.ckpt").read_bytes()
    assert b"pickle" not in body
    assert checkpoint.read(tmp_path, "1" * 64, ["12001"])["a"].tolist() == [0, 1, 2]


# --- the sweep (lead (b)) -----------------------------------------------------------


def test_the_sweep_age_is_a_setting_with_a_default_of_seven_days() -> None:
    assert checkpoint.DEFAULT_SWEEP_DAYS == 7
    assert checkpoint.sweep_days({}) == 7.0
    assert checkpoint.sweep_days({checkpoint.SWEEP_ENV: "2.5"}) == 2.5
    for bad in ("-1", "x", "nan", "0"):
        with pytest.raises(ValueError, match=checkpoint.SWEEP_ENV):
            checkpoint.sweep_days({checkpoint.SWEEP_ENV: bad})


def test_the_sweep_removes_only_old_checkpoint_folders(tmp_path: Path) -> None:
    old = tmp_path / f"{checkpoint.PREFIX}{'a' * 64}"
    new = tmp_path / f"{checkpoint.PREFIX}{'b' * 64}"
    keep = tmp_path / ("c" * 64)  # a published run folder is never touched
    for d in (old, new, keep):
        d.mkdir()
        (d / "x").write_bytes(b"1")
    ten_days = time.time() - 10 * 86400
    for d in (old, keep):
        os.utime(d / "x", (ten_days, ten_days))
        os.utime(d, (ten_days, ten_days))
    removed = checkpoint.sweep(tmp_path, env={})
    assert removed == [old.name]
    assert not old.exists() and new.exists() and keep.exists()


def _flaky_rmtree(
    monkeypatch: pytest.MonkeyPatch, fails: int
) -> list[tuple[Path, bool]]:
    """Make checkpoint's rmtree fail its first `fails` calls the way a sync client
    (Dropbox) makes it fail: a file appears in the folder while it is removed. With
    ignore_errors the failure is silent (the folder stays); without, it raises."""
    import errno
    import shutil

    real = shutil.rmtree
    calls: list[tuple[Path, bool]] = []

    def rmtree(path: Any, ignore_errors: bool = False, **kw: Any) -> None:
        calls.append((Path(path), ignore_errors))
        if len(calls) <= fails:
            if ignore_errors:
                return
            raise OSError(errno.ENOTEMPTY, "Directory not empty", str(path))
        real(path, ignore_errors=ignore_errors, **kw)

    monkeypatch.setattr(checkpoint.shutil, "rmtree", rmtree)
    return calls


def test_release_retries_a_failed_removal_of_a_finished_run_folder(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """BUG-32 item 6 (live test 2026-11-30): runs/.ckpt-<id> was left after a finished
    run; rmtree(ignore_errors=True) hid the failure. The first rmtree fails: release
    tries again and the folder is gone."""
    ck = checkpoint.folder(tmp_path, "d" * 64)
    fd = checkpoint.hold(ck)
    (ck / "chunk-12001.ckpt").write_bytes(b"x" * 10)
    calls = _flaky_rmtree(monkeypatch, fails=1)
    checkpoint.release(ck, fd, remove=True)
    assert not ck.exists()
    assert len(calls) >= 2


def test_release_warns_naming_the_folder_it_cannot_remove(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    ck = checkpoint.folder(tmp_path, "e" * 64)
    fd = checkpoint.hold(ck)
    _flaky_rmtree(monkeypatch, fails=1000)
    with caplog.at_level("WARNING", logger=checkpoint.log.name):
        checkpoint.release(ck, fd, remove=True)
    assert ck.exists()
    assert any(str(ck) in r.getMessage() for r in caplog.records)


def test_the_sweep_removes_a_fresh_folder_of_a_finished_run(tmp_path: Path) -> None:
    """A checkpoint folder whose run folder exists (the run finished) is swept at the
    next run start whatever its age; a fresh one without a run folder is kept."""
    done, live = "f" * 64, "0" * 64
    (tmp_path / done).mkdir()  # the published run
    for rid in (done, live):
        ck = checkpoint.folder(tmp_path, rid)
        ck.mkdir()
        (ck / "x").write_bytes(b"1")
    removed = checkpoint.sweep(tmp_path, env={})
    assert removed == [f"{checkpoint.PREFIX}{done}"]
    assert (tmp_path / done).exists()
    assert checkpoint.folder(tmp_path, live).exists()


def test_the_sweep_never_removes_a_held_folder_of_a_finished_run(
    tmp_path: Path,
) -> None:
    rid = "1" * 64
    (tmp_path / rid).mkdir()
    ck = checkpoint.folder(tmp_path, rid)
    fd = checkpoint.hold(ck)  # an identical run still works in it
    try:
        assert checkpoint.sweep(tmp_path, env={}) == []
        assert ck.exists()
    finally:
        os.close(fd)


# --- the 2.x path ------------------------------------------------------------------


def test_the_checkpoint_keeps_the_2x_atoms(tmp_path: Path) -> None:
    from b2p.atoms import AtomSet, RowKey
    from b2p.histograms import NO_CELL
    from test_hazard import _parcels

    a = _parcels(3, 40, 3, 1, 1)
    s = AtomSet(a, [RowKey("today", "today", "12001", NO_CELL, "", ("", None))],
                {("x", "bill"): 3}, {("x", "bill"): 1})  # fmt: skip
    checkpoint.write(tmp_path, "2" * 64, ["12001"], {"atoms": s})
    back = checkpoint.read(tmp_path, "2" * 64, ["12001"])["atoms"]
    assert back.rows == s.rows and back.lots == s.lots and back.missing == s.missing
    t0, a0 = checkpoint.encode(s.atoms)
    t1, a1 = checkpoint.encode(back.atoms)
    assert t0 == t1 and all(
        x.tobytes() == y.tobytes() for x, y in zip(a0, a1, strict=True)
    )


def test_a_mostly_zero_array_is_stored_sparse_and_comes_back_bit_exact() -> None:
    """Speed (lead (c)): the histogram bins are mostly 0; they are stored by their
    nonzero bit patterns (so -0.0 and NaN payloads come back exactly)."""
    x = np.zeros((41, 200, 200))
    x[3, 5, 7], x[40, 199, 0], x[0, 0, 1] = 2.5, -0.0, np.nan
    y = np.zeros((41, 200, 200), dtype=np.int64)
    y[1, 2, 3] = 9
    tree, arrays = checkpoint.encode({"x": x, "y": y, "small": np.zeros(5)})
    assert sum(a.nbytes for a in arrays) < 1000  # not 26 MB
    back = checkpoint.decode(tree, arrays)
    for k, v in (("x", x), ("y", y)):
        assert back[k].dtype == v.dtype and back[k].shape == v.shape
        assert back[k].tobytes() == v.tobytes(), k
    assert back["small"].tobytes() == np.zeros(5).tobytes()


def test_a_failed_runs_folder_is_swept_at_a_later_run_start(
    data: Path, assumptions: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:  # fmt: skip
    """Lead note: a failed run keeps its folder (to resume); an old one is removed
    at the next run start in the same runs folder."""
    ck = _interrupted(monkeypatch, tmp_path, data, assumptions)
    old = time.time() - 8 * 86400
    for p in [ck, *ck.rglob("*")]:
        os.utime(p, (old, old), follow_symlinks=False)
    monkeypatch.setenv(checkpoint.SWEEP_ENV, "7")
    go(tmp_path, data, assumptions, chunk=4)  # another run in the same folder
    assert not ck.exists()


def test_an_identical_run_still_working_keeps_the_shared_checkpoint_folder(
    data: Path, assumptions: Path, fresh: Path, tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:  # fmt: skip
    """Two identical runs share .ckpt-<run_id>: the one that publishes first never
    removes it while the other still works in it (found by the concurrent-run
    tests); the last one out removes it."""
    import threading

    started, release = threading.Event(), threading.Event()
    real = runs.build

    def slow(*a: Any, **k: Any) -> Any:
        if threading.current_thread().name == "late":
            started.set()
            assert release.wait(120)
        return real(*a, **k)

    monkeypatch.setattr(runs, "build", slow)
    out: dict[str, Any] = {}

    def late() -> None:
        try:
            out["late"] = go(tmp_path, data, assumptions)
        except BaseException as e:  # noqa: BLE001 (reported below)
            out["error"] = e

    t = threading.Thread(target=late, name="late")
    t.start()
    assert started.wait(120)
    early = go(tmp_path, data, assumptions)  # publishes while "late" is in a chunk
    assert early.name == fresh.name
    assert list(tmp_path.glob(f"{checkpoint.PREFIX}*"))  # kept for "late"
    release.set()
    t.join(300)
    assert "error" not in out, out.get("error")
    assert out["late"] == early
    same_run(fresh, early)
    assert not list(tmp_path.glob(f"{checkpoint.PREFIX}*"))  # last one out


def test_a_failing_twin_removes_the_folder_once_the_run_is_published(
    data: Path, assumptions: Path, fresh: Path, tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:  # fmt: skip
    """Found by the concurrent-cancel test: the identical run that published could not
    remove the folder while its twin held it; the twin then fails (or is cancelled).
    It sees the run published and removes the folder, so none is left behind."""
    import threading

    started, release = threading.Event(), threading.Event()
    real = runs.ceiling_bases

    def late(*a: Any, **k: Any) -> Any:
        if threading.current_thread().name == "late":
            started.set()
            assert release.wait(120)
            raise Stop  # the twin fails after the other published
        return real(*a, **k)

    monkeypatch.setattr(runs, "ceiling_bases", late)
    out: dict[str, Any] = {}

    def twin() -> None:
        try:
            go(tmp_path, data, assumptions)
        except Stop:
            out["stopped"] = True

    t = threading.Thread(target=twin, name="late")
    t.start()
    assert started.wait(120)
    early = go(tmp_path, data, assumptions)
    assert early.name == fresh.name
    assert list(tmp_path.glob(f"{checkpoint.PREFIX}*"))  # the twin still holds it
    release.set()
    t.join(300)
    assert out.get("stopped") is True
    assert not list(tmp_path.glob(f"{checkpoint.PREFIX}*"))
