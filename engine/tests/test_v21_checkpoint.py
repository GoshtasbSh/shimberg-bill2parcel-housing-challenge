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
import subprocess
import sys
import time
from pathlib import Path
from typing import Any

import numpy as np
import pytest
from b2p import checkpoint, histograms, runs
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
        mp.setattr(runs, "read_ceilings", _raise)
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
    child = subprocess.run(
        [sys.executable, "-c", script], capture_output=True, timeout=600,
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
    assert t0 == t1 and all(x.tobytes() == y.tobytes() for x, y in zip(a0, a1))
