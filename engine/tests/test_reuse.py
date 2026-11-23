# These tests check run reuse (ARCH-4 FA2'): the same inputs give the same run, so a
# second identical run returns the first run folder after verifying it, concurrent
# identical runs end with one folder, and a folder that fails the check is a hard
# error that leaves it untouched. Session V04 made them; every store is synthetic.
import json
import logging
import os
import shutil
import subprocess
import sys
import threading
import time
import uuid
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pyarrow.parquet as pq
import pytest
from b2p import retention, reuse
from b2p.pipeline import run_deterministic, run_deterministic_with_parcels
from b2p.runs import DETERMINISTIC, run_simulation
from b2p.store import build_store
from synth_store import build_sample, write_illustrative_assumptions

SCENARIOS = ["fees-benchmark"]
DRAWS = 64


@pytest.fixture(scope="module")
def data(tmp_path_factory: pytest.TempPathFactory) -> Path:
    root = build_sample(tmp_path_factory.mktemp("reuse-sample") / "data")
    write_illustrative_assumptions(root / "illustrative.yaml")
    return root


def simulate(out: Path, data: Path, **kw: Any) -> Path:
    return run_simulation(
        [11],
        list(SCENARIOS),
        out,
        draws=DRAWS,
        seed=7,
        data=data,
        assumptions=data / "illustrative.yaml",
        **kw,
    )


@pytest.fixture(scope="module")
def ref(data: Path, tmp_path_factory: pytest.TempPathFactory) -> Path:
    """One finished run; tests copy it (the run hash is path free)."""
    return simulate(tmp_path_factory.mktemp("reuse-ref"), data)


def copy_ref(ref: Path, out: Path) -> Path:
    out.mkdir(parents=True, exist_ok=True)
    final = out / ref.name
    shutil.copytree(ref, final)
    return final


def tmp_left(out: Path) -> list[str]:
    return sorted(p.name for p in out.iterdir() if p.name.startswith(".tmp-"))


def snapshot(folder: Path) -> dict[str, bytes]:
    return {
        p.relative_to(folder).as_posix(): p.read_bytes()
        for p in sorted(folder.rglob("*"))
        if p.is_file()
    }


# -- second identical run -----------------------------------------------------------


def test_second_identical_simulation_returns_the_first_folder(
    ref: Path, data: Path, tmp_path: Path
) -> None:
    out = tmp_path / "runs"
    first = simulate(out, data)
    before = snapshot(first)
    again = simulate(out, data)
    assert again == first
    assert snapshot(first) == before  # reuse never writes
    assert [p.name for p in out.iterdir()] == [first.name]


def test_second_identical_cli_run_prints_the_same_folder(
    data: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: Any
) -> None:
    from b2p.cli import main

    monkeypatch.setenv("B2P_DATA_DIR", str(data))
    args = [
        "run",
        "simulate",
        "--counties",
        "11",
        "--scenarios",
        "fees-benchmark",
        "--draws",
        "16",
        "--seed",
        "3",
        "--out",
        str(tmp_path / "runs"),
        "--assumptions",
        str(data / "illustrative.yaml"),
    ]
    assert main(args) == 0
    first = capsys.readouterr().out
    assert main(args) == 0
    second = capsys.readouterr().out
    folder = [ln for ln in first.splitlines() if ln.strip()][0]
    assert folder in second
    assert len(list((tmp_path / "runs").iterdir())) == 1


def test_second_identical_deterministic_run_returns_the_first_folder(
    data: Path, tmp_path: Path
) -> None:
    out = tmp_path / "det"
    first, parcels = run_deterministic_with_parcels([11], SCENARIOS, out, data)
    before = snapshot(first)
    again, parcels_again = run_deterministic_with_parcels([11], SCENARIOS, out, data)
    assert again == first
    assert parcels_again.equals(parcels)
    assert snapshot(first) == before
    assert [p.name for p in out.iterdir()] == [first.name]


# -- concurrency --------------------------------------------------------------------


def _hold_after_start(
    monkeypatch: pytest.MonkeyPatch, wait: Callable[[Path], None]
) -> None:
    """Make every top-level run wait after making its scratch folder, so concurrent
    identical runs all pass the first existence check before any publishes."""
    real = retention.start_run

    def held(scratch: Path, data: Path | None, draft: bool = True, **kw: Any) -> Any:
        got = real(scratch, data, draft, **kw)
        if draft:
            wait(scratch)
        return got

    monkeypatch.setattr(retention, "start_run", held)


def test_two_concurrent_identical_runs_in_threads_end_with_one_folder(
    data: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    out = tmp_path / "runs"
    barrier = threading.Barrier(2, timeout=60)
    scratches: list[Path] = []

    def wait(scratch: Path) -> None:
        scratches.append(scratch)
        barrier.wait()

    _hold_after_start(monkeypatch, wait)
    got: list[Path] = []
    errors: list[BaseException] = []

    def one() -> None:
        try:
            got.append(simulate(out, data))
        except BaseException as exc:
            errors.append(exc)

    threads = [threading.Thread(target=one) for _ in range(2)]
    for t in threads:
        t.start()
    for t in threads:
        t.join(120)
    assert errors == []
    assert len(got) == 2 and got[0] == got[1]
    assert len({s.name for s in scratches}) == 2  # each its own scratch (nonce)
    assert [p.name for p in out.iterdir()] == [got[0].name]
    assert tmp_left(out) == []


_CHILD = """
import sys, time
from pathlib import Path
from b2p import retention
from b2p.runs import run_simulation
out, data, me, n = Path(sys.argv[1]), Path(sys.argv[2]), sys.argv[3], int(sys.argv[4])
real = retention.start_run
def held(scratch, d, draft=True, **kw):
    got = real(scratch, d, draft, **kw)
    if draft:
        (out.parent / f"ready-{me}").touch()
        end = time.monotonic() + 60
        while len(list(out.parent.glob("ready-*"))) < n:
            if time.monotonic() > end:
                raise SystemExit("barrier timeout")
            time.sleep(0.01)
    return got
retention.start_run = held
final = run_simulation([11], ["fees-benchmark"], out, draws=64, seed=7, data=data,
                       assumptions=data / "illustrative.yaml")
print(final, flush=True)
"""


def test_two_concurrent_identical_runs_in_processes_end_with_one_folder(
    data: Path, tmp_path: Path
) -> None:
    out = tmp_path / "base" / "runs"
    out.parent.mkdir()
    children = [
        subprocess.Popen(  # noqa: S603 (fixed argument list)
            [sys.executable, "-c", _CHILD, str(out), str(data), str(i), "2"],
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            env=dict(os.environ),
            close_fds=False,  # posix_spawn: no fork of this test process
        )
        for i in range(2)
    ]
    outs = [c.communicate(timeout=180) for c in children]
    for child, (_, err) in zip(children, outs, strict=True):
        assert child.returncode == 0, err
    paths = {o.strip() for o, _ in outs}
    assert len(paths) == 1
    (only,) = paths
    assert [p.name for p in out.iterdir()] == [Path(only).name]
    assert tmp_left(out) == []


def test_two_concurrent_identical_cli_runs_do_not_collide(
    data: Path, tmp_path: Path
) -> None:
    out = tmp_path / "runs"
    env = dict(os.environ, B2P_DATA_DIR=str(data))
    cmd = [
        sys.executable,
        "-m",
        "b2p.cli",
        "run",
        "simulate",
        "--counties",
        "11",
        "--scenarios",
        "fees-benchmark",
        "--draws",
        "16",
        "--seed",
        "3",
        "--out",
        str(out),
        "--assumptions",
        str(data / "illustrative.yaml"),
    ]
    children = [
        subprocess.Popen(  # noqa: S603 (fixed argument list)
            cmd,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            env=env,
            close_fds=False,
        )
        for _ in range(2)
    ]
    outs = [c.communicate(timeout=180) for c in children]
    for child, (_, err) in zip(children, outs, strict=True):
        assert child.returncode == 0, err
    assert len(list(out.iterdir())) == 1
    (folder,) = list(out.iterdir())
    for o, _ in outs:
        assert str(folder) in o
    assert tmp_left(out) == []


def test_one_of_two_concurrent_identical_runs_cancelled_the_other_completes(
    data: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # The job runner has no cancel yet (V08): a run cancelled mid-way stands in as a
    # run that raises inside its draws, after both runs made their scratch folders.
    import b2p.runs

    out = tmp_path / "runs"
    barrier = threading.Barrier(2, timeout=60)
    cancelled = threading.local()
    _hold_after_start(monkeypatch, lambda scratch: barrier.wait())
    real_simulate = b2p.runs.simulate

    def draws(*a: Any, **kw: Any) -> Any:
        if getattr(cancelled, "yes", False):
            raise KeyboardInterrupt("cancelled")
        return real_simulate(*a, **kw)

    monkeypatch.setattr(b2p.runs, "simulate", draws)
    got: list[Path] = []
    errors: list[BaseException] = []

    def one(cancel: bool) -> None:
        cancelled.yes = cancel
        try:
            got.append(simulate(out, data))
        except BaseException as exc:
            errors.append(exc)

    threads = [threading.Thread(target=one, args=(c,)) for c in (True, False)]
    for t in threads:
        t.start()
    for t in threads:
        t.join(120)
    assert len(errors) == 1 and isinstance(errors[0], KeyboardInterrupt)
    assert len(got) == 1
    assert [p.name for p in out.iterdir()] == [got[0].name]
    assert tmp_left(out) == []


# -- verification: mismatch is a hard error, the folder untouched -------------------


def _refused_untouched(final: Path, data: Path, out: Path) -> None:
    before = snapshot(final)
    names = sorted(p.name for p in final.iterdir())
    with pytest.raises(ValueError, match="refused"):
        simulate(out, data)
    assert snapshot(final) == before
    assert sorted(p.name for p in final.iterdir()) == names
    assert tmp_left(out) == []


def test_tampered_result_file_is_refused(ref: Path, data: Path, tmp_path: Path) -> None:
    final = copy_ref(ref, tmp_path / "runs")
    (final / "state.json").write_bytes(b"[]\n")
    _refused_untouched(final, data, tmp_path / "runs")


def test_tampered_deterministic_output_is_refused(
    ref: Path, data: Path, tmp_path: Path
) -> None:
    final = copy_ref(ref, tmp_path / "runs")
    (det,) = list((final / DETERMINISTIC).iterdir())
    target = det / "fees-benchmark" / "options.parquet"
    target.write_bytes(target.read_bytes() + b"x")
    _refused_untouched(final, data, tmp_path / "runs")


def test_missing_output_file_is_refused(ref: Path, data: Path, tmp_path: Path) -> None:
    final = copy_ref(ref, tmp_path / "runs")
    (final / "counties.json").unlink()
    _refused_untouched(final, data, tmp_path / "runs")


def test_tampered_manifest_run_hash_is_refused(
    ref: Path, data: Path, tmp_path: Path
) -> None:
    final = copy_ref(ref, tmp_path / "runs")
    m = json.loads((final / "manifest.json").read_text(encoding="utf-8"))
    m["run_hash"] = "0" * 64
    (final / "manifest.json").write_text(json.dumps(m), encoding="utf-8")
    _refused_untouched(final, data, tmp_path / "runs")


def test_unreadable_manifest_is_refused(ref: Path, data: Path, tmp_path: Path) -> None:
    final = copy_ref(ref, tmp_path / "runs")
    (final / "manifest.json").write_text("{", encoding="utf-8")
    _refused_untouched(final, data, tmp_path / "runs")


def test_empty_final_folder_planted_before_the_run_is_refused(
    ref: Path, data: Path, tmp_path: Path
) -> None:
    out = tmp_path / "runs"
    (out / ref.name).mkdir(parents=True)
    _refused_untouched(out / ref.name, data, out)
    assert list((out / ref.name).iterdir()) == []


def test_empty_final_folder_planted_during_the_run_is_refused(
    ref: Path, data: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # rename onto an empty folder succeeds on POSIX; publish must not take it.
    out = tmp_path / "runs"

    def plant(scratch: Path) -> None:
        (out / ref.name).mkdir()

    _hold_after_start(monkeypatch, plant)
    with pytest.raises(ValueError, match="refused"):
        simulate(out, data)
    assert list((out / ref.name).iterdir()) == []
    assert tmp_left(out) == []


def test_symlinked_final_folder_is_refused(
    ref: Path, data: Path, tmp_path: Path
) -> None:
    out = tmp_path / "runs"
    out.mkdir()
    os.symlink(ref, out / ref.name)
    with pytest.raises(ValueError, match="refused"):
        simulate(out, data)
    assert (out / ref.name).is_symlink()


def _changed_store(data: Path, base: Path) -> Path:
    """A copy of data whose county 11 NAL values differ; same lock sha, so the same
    run hash (run_hash pins data.lock's sha, not the store bytes)."""
    other = base / "changed-data"
    shutil.copytree(data, other, symlinks=True)
    (part,) = list((other / "nal-dor" / "co_no=11").glob("*.parquet"))
    table = pq.read_table(part)
    jv = table.column("jv").to_pylist()
    jv[0] = jv[0] + 12345
    import pyarrow as pa

    table = table.set_column(
        table.column_names.index("jv"), "jv", pa.array(jv, pa.int64())
    )
    pq.write_table(table, part)
    (other / "b2p.duckdb").unlink()
    build_store(other)
    return other


def test_store_content_changed_is_refused(
    ref: Path, data: Path, tmp_path: Path
) -> None:
    other = _changed_store(data, tmp_path)
    out = tmp_path / "runs"
    final = copy_ref(ref, out)
    before = snapshot(final)
    with pytest.raises(ValueError, match="refused.*store"):
        simulate(out, other)
    assert snapshot(final) == before
    assert tmp_left(out) == []


def test_deterministic_store_change_and_tamper_are_refused(
    data: Path, tmp_path: Path
) -> None:
    out = tmp_path / "det"
    first = run_deterministic([11], SCENARIOS, out, data)
    other = _changed_store(data, tmp_path)
    before = snapshot(first)
    with pytest.raises(ValueError, match="refused.*store"):
        run_deterministic([11], SCENARIOS, out, other)
    target = first / "today.parquet"
    target.write_bytes(target.read_bytes() + b"x")
    before = snapshot(first)
    with pytest.raises(ValueError, match="refused"):
        run_deterministic([11], SCENARIOS, out, data)
    assert snapshot(first) == before


def test_verify_run_folder_accepts_a_good_folder_and_names_the_problem(
    ref: Path, data: Path, tmp_path: Path
) -> None:
    reuse.verify_run_folder(ref, ref.name, data)
    with pytest.raises(reuse.ReuseError, match="run_hash"):
        reuse.verify_run_folder(ref, "1" * 64, data)


# -- scratch names, drafts, killed runs, sweep ---------------------------------------


@pytest.mark.parametrize(
    "bad", ["", "..", "../x", "a/b", "ABCDEF12", "x" * 8, "0" * 65, "1234567", "ab\n"]
)
def test_bad_nonces_are_refused_before_anything_is_made(
    bad: str, data: Path, tmp_path: Path
) -> None:
    out = tmp_path / "runs"
    with pytest.raises(ValueError, match="nonce"):
        simulate(out, data, nonce=bad)
    assert not out.exists() or list(out.iterdir()) == []


def test_good_nonce_names_the_scratch_and_the_draft_holds_its_exact_path(
    data: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    out = tmp_path / "runs"
    seen: list[tuple[Path, retention.Draft | None]] = []

    def look(scratch: Path) -> None:
        seen.append((scratch, retention.read_draft(scratch)))

    _hold_after_start(monkeypatch, look)
    nonce = uuid.uuid4().hex
    final = simulate(out, data, nonce=nonce)
    ((scratch, draft),) = seen
    assert scratch.name == f".tmp-{final.name}-{nonce}"
    assert draft is not None
    assert draft.scratch == os.path.abspath(scratch)
    assert draft.run_id == final.name


def test_default_nonce_is_fresh_per_run(
    data: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    names: list[str] = []
    _hold_after_start(monkeypatch, lambda s: names.append(s.name))
    a = simulate(tmp_path / "a", data)
    simulate(tmp_path / "b", data)
    assert len(set(names)) == 2
    for name in names:
        rest = name.removeprefix(f".tmp-{a.name}-")
        assert reuse.NONCE_RE.fullmatch(rest)


_DIE = """
import sys
from pathlib import Path
from b2p import retention
scratch, data, run_id = Path(sys.argv[1]), Path(sys.argv[2]), sys.argv[3]
retention.start_run(scratch, data, run_id=run_id)
(scratch / "half").write_text("x")
"""


def test_killed_run_leftover_does_not_block_and_is_swept_by_its_stored_path(
    ref: Path, data: Path, tmp_path: Path
) -> None:
    import datetime as dt

    out = tmp_path / "runs"
    out.mkdir()
    old = out / f".tmp-{ref.name}"  # the WP1 scratch name of a killed run
    old.mkdir()
    dead = out / f".tmp-{ref.name}-{'d' * 32}"
    subprocess.run(  # noqa: S603 (fixed argument list)
        [sys.executable, "-c", _DIE, str(dead), str(data), ref.name],
        check=True,
        env=dict(os.environ),
        close_fds=False,
    )
    final = simulate(out, data)
    assert final == out / ref.name
    draft = retention.read_draft(dead)
    assert draft is not None and draft.scratch == os.path.abspath(dead)
    later = dt.datetime.now(dt.UTC) + retention.SWEEP_TTL * 2
    rep = retention.sweep(out, now=later)
    assert sorted(rep.removed) == sorted([old.name, dead.name])
    assert tmp_left(out) == []
    assert final.is_dir()


def test_sweep_refuses_a_draft_whose_stored_path_is_another_folder(
    data: Path, tmp_path: Path
) -> None:
    import datetime as dt

    out = tmp_path / "runs"
    out.mkdir()
    real = out / f".tmp-{'a' * 64}-{'e' * 32}"
    retention.start_run(real, data, run_id="a" * 64)
    moved = out / f".tmp-{'a' * 64}-{'f' * 32}"
    shutil.copytree(real, moved)
    shutil.rmtree(real)
    later = dt.datetime.now(dt.UTC) + retention.SWEEP_TTL * 2
    # The stored path is checked before liveness, so even an expired draft whose
    # stored path names another folder is left alone.
    rep = retention.sweep(out, now=later, ttl=dt.timedelta(0))
    assert rep.refused == [moved.name] and rep.removed == []
    assert moved.is_dir()


def _count_opens(monkeypatch: pytest.MonkeyPatch) -> list[str]:
    """Count every DuckDB store open (b2p.store.open_duckdb) from now on."""
    import b2p.store as store

    opened: list[str] = []
    real = store.open_duckdb

    def counted(*args: Any, **kwargs: Any) -> Any:
        opened.append(str(args[0]) if args else "")
        return real(*args, **kwargs)

    monkeypatch.setattr(store, "open_duckdb", counted)
    return opened


def test_simulation_opens_the_store_once(
    data: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A one-chunk simulation reads the lock sha, parcels, ceilings and the store
    file list on one connection (merge-gate bench fix: each extra open cost about
    6 ms of the sample_simulate total)."""
    opened = _count_opens(monkeypatch)
    simulate(tmp_path / "runs", data)
    assert len(opened) == 1, opened


def test_deterministic_opens_the_store_once(
    data: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    opened = _count_opens(monkeypatch)
    run_deterministic([11], SCENARIOS, tmp_path / "runs", data)
    assert len(opened) == 1, opened


def test_reuse_skips_dot_files_in_deterministic(
    data: Path, ref: Path, tmp_path: Path
) -> None:
    """A Finder .DS_Store (or any dot file) inside <run>/deterministic/ is not a
    chunk folder; reuse ignores it as numprint._load does (merge-gate MEDIUM)."""
    final = copy_ref(ref, tmp_path / "runs")
    (final / DETERMINISTIC / ".DS_Store").write_bytes(b"\x00\x00\x00\x01Bud1")
    assert simulate(tmp_path / "runs", data) == final


def test_a_bad_input_closes_the_side_thread_store_open(
    data: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The store opens on a side thread while the inputs load (merge-gate bench fix);
    an input error still raises as before and the opened connection is closed."""
    import b2p.store as store

    closed: list[bool] = []
    real = store.open_duckdb

    class Tracked:
        def __init__(self, con: Any) -> None:
            self.con = con

        def __getattr__(self, name: str) -> Any:
            return getattr(self.con, name)

        def close(self) -> None:
            closed.append(True)
            self.con.close()

    monkeypatch.setattr(store, "open_duckdb", lambda *a, **k: Tracked(real(*a, **k)))
    with pytest.raises(FileNotFoundError):
        run_simulation(
            [11],
            list(SCENARIOS),
            tmp_path / "runs",
            data=data,
            assumptions=tmp_path / "no-such.yaml",
        )
    assert closed == [True]
    assert not (tmp_path / "runs").exists()


def test_a_missing_store_still_fails_the_run(tmp_path: Path, data: Path) -> None:
    with pytest.raises(FileNotFoundError, match="no store"):
        run_simulation(
            [11],
            list(SCENARIOS),
            tmp_path / "runs",
            data=tmp_path,
            assumptions=data / "illustrative.yaml",
        )


def test_a_run_freezes_old_objects_out_of_gc_and_gives_them_back(
    data: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """During a simulation the objects alive at its start are frozen out of the cyclic
    collector (a full collection then scans only the run's objects: merge-gate bench
    fix on real Alachua); after it, also after an error, nothing stays frozen."""
    import gc

    import b2p.runs as runs

    seen: list[int] = []
    real = runs.draw_frame

    def spy(*args: Any, **kwargs: Any) -> Any:
        seen.append(gc.get_freeze_count())
        return real(*args, **kwargs)

    monkeypatch.setattr(runs, "draw_frame", spy)
    base = runs._GC_BASE  # the interpreter may start with some objects frozen
    assert gc.get_freeze_count() <= base
    simulate(tmp_path / "runs", data)
    assert seen and seen[0] > base
    assert gc.get_freeze_count() <= base
    with pytest.raises(FileNotFoundError):
        run_simulation(
            [11], list(SCENARIOS), tmp_path / "x", data=tmp_path, assumptions=None
        )
    assert gc.get_freeze_count() <= base


def _rebuild_after_first_chunk(
    root: Path, monkeypatch: pytest.MonkeyPatch, swap_store: bool = True
) -> None:
    """After chunk 0 of a run, emulate a store rebuild: a new b2p.duckdb (other lock
    sha) renamed over the store and county 12's parcel_joins file replaced in place."""
    import b2p.runs as runs
    import duckdb
    import pyarrow.compute as pc
    from b2p.store import STORE

    real = runs.run_deterministic_with_parcels
    calls: list[object] = []

    def swap() -> None:
        if swap_store:
            tmp = root / "new.duckdb"
            shutil.copy(root / STORE, tmp)
            con = duckdb.connect(str(tmp))
            con.execute("UPDATE b2p_lock SET lock_sha = repeat('f', 64)")
            con.close()
            os.replace(tmp, root / STORE)
        part = root / "store/parcel_joins/co_no=12/part.parquet"
        table = pq.read_table(part)
        i = table.column_names.index("transit_dist_m")
        moved = pc.add(pc.fill_null(table.column(i), 0.0), 5000.0)
        pq.write_table(table.set_column(i, "transit_dist_m", moved), f"{part}.new")
        os.replace(f"{part}.new", part)

    def wrapped(*args: Any, **kwargs: Any) -> Any:
        got = real(*args, **kwargs)
        calls.append(args[0])
        if len(calls) == 1:
            swap()
        return got

    monkeypatch.setattr(runs, "run_deterministic_with_parcels", wrapped)


@pytest.mark.parametrize("swap_store", [True, False])
def test_a_store_rebuilt_between_chunks_is_refused(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, swap_store: bool
) -> None:
    """Merge-gate checker BLOCK: one connection serves every chunk, and its views read
    Parquet by path at query time, so a rebuild between chunks would give chunk 12 new
    data under the old lock sha. The store files' stamp taken at open is re-checked
    before each chunk read, after the ceilings and before publish."""
    root = build_sample(tmp_path / "data")
    write_illustrative_assumptions(root / "illustrative.yaml")
    _rebuild_after_first_chunk(root, monkeypatch, swap_store)
    out = tmp_path / "runs"
    with pytest.raises(ValueError, match="rebuilt"):
        run_simulation(
            [11, 12],
            list(SCENARIOS),
            out,
            draws=DRAWS,
            seed=7,
            data=root,
            assumptions=root / "illustrative.yaml",
            chunk=1,
        )
    assert not [p for p in out.iterdir() if not p.name.startswith(".")]
    assert not list(out.glob(".tmp-*"))


def test_a_metadata_only_touch_between_chunks_is_not_a_rebuild(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Merge-gate e2e finding: Dropbox and macOS write extended attributes
    (com.dropbox.attrs, com.apple.provenance) onto a freshly built store, which moves
    every file's changed time and nothing else. That is no new data generation, so
    the run must finish; a chmod to the same mode makes the same ctime-only change."""
    import b2p.runs as runs

    root = build_sample(tmp_path / "data")
    write_illustrative_assumptions(root / "illustrative.yaml")
    real = runs.run_deterministic_with_parcels
    touched: list[Path] = []

    def wrapped(*args: Any, **kwargs: Any) -> Any:
        got = real(*args, **kwargs)
        if not touched:
            for f in [root / "b2p.duckdb", *sorted(root.glob("store/**/*.parquet"))]:
                before = f.stat()
                time.sleep(0.002)
                os.chmod(f, before.st_mode)
                assert f.stat().st_ctime_ns != before.st_ctime_ns
                touched.append(f)
        return got

    monkeypatch.setattr(runs, "run_deterministic_with_parcels", wrapped)
    final = run_simulation(
        [11, 12],
        list(SCENARIOS),
        tmp_path / "runs",
        draws=DRAWS,
        seed=7,
        data=root,
        assumptions=root / "illustrative.yaml",
        chunk=1,
    )
    assert touched and final.is_dir()


def test_a_refused_store_check_logs_which_file_changed(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    """When the store check refuses a run it logs each changed file and field, so a
    false refusal can be traced (merge-gate e2e finding)."""
    root = build_sample(tmp_path / "data")
    write_illustrative_assumptions(root / "illustrative.yaml")
    _rebuild_after_first_chunk(root, monkeypatch, swap_store=False)
    with (
        caplog.at_level(logging.WARNING, logger="b2p.runs"),
        pytest.raises(ValueError, match="rebuilt"),
    ):
        run_simulation(
            [11, 12],
            list(SCENARIOS),
            tmp_path / "runs",
            draws=DRAWS,
            seed=7,
            data=root,
            assumptions=root / "illustrative.yaml",
            chunk=1,
        )
    text = caplog.text
    assert "parcel_joins/co_no=12/part.parquet" in text and "inode" in text


def test_a_store_without_a_stamp_reads_on_fresh_connections(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """When the store files cannot be listed there is no stamp: each read opens its
    own connection and each chunk compares its own lock sha, as before V04, so a
    rebuild with a new lock sha between chunks is still refused."""
    root = build_sample(tmp_path / "data")
    write_illustrative_assumptions(root / "illustrative.yaml")
    monkeypatch.setattr(reuse, "store_files", lambda con, data: None)
    kw: dict[str, Any] = {
        "draws": DRAWS,
        "seed": 7,
        "data": root,
        "assumptions": root / "illustrative.yaml",
        "chunk": 1,
    }
    opened = _count_opens(monkeypatch)
    final = run_simulation([11, 12], list(SCENARIOS), tmp_path / "ok", **kw)
    assert (final / "manifest.json").is_file()
    # the first open, one per chunk, the ceilings and the parcel universe log
    # (D-2.1, V20-complete: one more read, on its own connection without a stamp)
    assert len(opened) == 5
    _rebuild_after_first_chunk(root, monkeypatch)
    with pytest.raises(ValueError, match="rebuilt"):
        run_simulation([11, 12], list(SCENARIOS), tmp_path / "bad", **kw)


def test_a_run_keeps_a_callers_gc_freeze(data: Path, tmp_path: Path) -> None:
    """Checker L2: a caller that froze before the run keeps its freeze after it."""
    import gc

    import b2p.runs as runs

    gc.freeze()
    try:
        frozen = gc.get_freeze_count()
        simulate(tmp_path / "runs", data)
        # Frozen objects that die are freed and leave the count; an unfreeze by the
        # run would drop it to the interpreter's start baseline.
        assert gc.get_freeze_count() > max(runs._GC_BASE, frozen // 2)
    finally:
        gc.unfreeze()
