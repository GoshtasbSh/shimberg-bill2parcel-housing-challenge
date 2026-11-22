"""Tests for what a stopped server leaves behind: run children and scratch folders.

Session V08 made it (ARCH-16 WP2). A JobRunner in a separate posix_spawned Python is
SIGKILLed mid-run; a new runner on the same workspace must kill the old process group
(by leader start time or argv token, never a reused pid), fail the job and sweep only
scratch folders no live job owns, matching exact paths, never prefixes.
"""

from __future__ import annotations

import json
import os
import signal
import sys
import threading
import time
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
from b2p.retention import process_start, write_draft
from b2p_api import supervisor
from b2p_api.app import Settings
from b2p_api.jobs import Job, JobContext, JobProcess, JobRunner

HASH = "b" * 64
# A run-like child: makes out/.tmp-<HASH>-<job id> with a draft naming it, says
# ready, sleeps. No finally block, so only the supervisor removes the scratch.
CHILD = (
    "import sys, time\n"
    "from pathlib import Path\n"
    "from b2p.retention import write_draft\n"
    "job = sys.argv[-1].split('=', 1)[1]\n"
    f"scratch = Path(sys.argv[1]) / ('.tmp-{HASH}-' + job)\n"
    "scratch.mkdir(parents=True)\n"
    f"write_draft(scratch, None, run_id={HASH!r})\n"
    "print('ready', flush=True)\n"
    "time.sleep(120)\n"
)
# The API stand-in: a JobRunner on the given workspace runs one job whose child is
# CHILD, prints the job id and waits to be killed.
API = f"""\
import json, sys, threading, types
from pathlib import Path
from b2p_api import supervisor
from b2p_api.jobs import JobRunner
CHILD = {CHILD!r}
workspace, out = Path(sys.argv[1]), sys.argv[2]
settings = types.SimpleNamespace(
    workspace=workspace, job_records_max=500, jobs_per_user=1
)
runner = JobRunner(settings)
runner.start()
def work(ctx):
    child = supervisor.spawn(["-I", "-c", supervisor.child_code(CHILD), out],
        env=supervisor.child_env(), stdin=True, job=ctx.job_id)
    ctx.attach(child, Path(out))
    supervisor.communicate(child, b"", on_line=lambda line: ctx.note_scratch())
    return {{}}
job = runner.submit("run", "p-abc123", work)
print(job.id, flush=True)
threading.Event().wait()
"""


@pytest.fixture
def out(settings: Settings) -> Path:
    """A project's runs folder in the temp workspace."""
    folder = settings.workspace / "projects" / "p-abc123" / "runs"
    folder.mkdir(parents=True)
    return folder


@pytest.fixture
def runner(settings: Settings) -> Iterator[JobRunner]:
    r = JobRunner(settings)
    r.start()
    yield r
    r.stop()


def wait_for(check: Any, timeout_s: float = 30.0) -> Any:
    end = time.monotonic() + timeout_s
    while not (value := check()):
        assert time.monotonic() < end, "timed out"
        time.sleep(0.005)
    return value


def child_work(out: Path) -> Any:
    def work(ctx: JobContext) -> dict[str, str]:
        child = supervisor.spawn(
            ["-I", "-c", supervisor.child_code(CHILD), str(out)],
            env=supervisor.child_env(),
            stdin=True,
            job=ctx.job_id,
        )
        ctx.attach(child, out)
        done = supervisor.communicate(child, b"", on_line=lambda _: ctx.note_scratch())
        if ctx.cancelled:
            from b2p_api.jobs import JobCancelled

            raise JobCancelled
        if done.returncode != 0:  # as runs.simulate: killed without a result line
            raise RuntimeError(f"the child ended {done.returncode} without a result")
        return {}

    return work


def saved(settings: Settings, job_id: str) -> Job | None:
    path = settings.workspace / "jobs" / f"{job_id}.json"
    try:
        return Job.model_validate_json(path.read_bytes())
    except (OSError, ValueError):
        return None


def token_members(pgid: int, token: str) -> list[int]:
    return [
        p
        for p in supervisor.group_pids(pgid)
        if token in (supervisor.process_argv(p) or [])
    ]


def test_restart_after_the_api_is_sigkilled_kills_the_old_group_and_fails_the_job(
    settings: Settings, out: Path
) -> None:
    pid = os.posix_spawn(
        sys.executable,
        [sys.executable, "-I", "-c", API, str(settings.workspace), str(out)],
        dict(os.environ),
        file_actions=[(os.POSIX_SPAWN_OPEN, 1, os.devnull, os.O_WRONLY, 0)],
    )
    try:
        # The job id is the one record file; wait until its child recorded scratch.
        jobs = settings.workspace / "jobs"
        record = wait_for(
            lambda: next(
                (
                    j
                    for p in (jobs.glob("*.json") if jobs.is_dir() else [])
                    if (j := saved(settings, p.stem))
                    and j.process is not None
                    and j.process.scratch is not None
                ),
                None,
            ),
            timeout_s=60,
        )
    finally:
        os.kill(pid, signal.SIGKILL)  # the API dies mid-run; its child lives on
        os.waitpid(pid, 0)
    proc = record.process
    assert proc is not None and proc.scratch is not None
    assert token_members(proc.pgid, proc.token) == [proc.pid]  # an orphan now
    scratch = Path(proc.scratch)
    assert scratch.is_dir()
    restarted = JobRunner(settings)
    restarted.start()
    try:
        assert supervisor.group_pids(proc.pgid) == []  # zero members of the old group
        job = restarted.get(record.id)
        assert job.state == "failed" and job.error is not None
        assert job.error.code == "server_stopped"
        assert not scratch.exists()
        assert not [p for p in out.iterdir() if p.name.startswith(".tmp-")]
        # Resubmitted: one child for the new job, none left for the old one.
        again = restarted.submit("run", "p-abc123", child_work(out))
        new = wait_for(
            lambda: (j := restarted.get(again.id)).process and j.process.scratch and j
        )
        assert new.process is not None
        assert token_members(new.process.pgid, new.process.token) == [new.process.pid]
        assert supervisor.group_pids(proc.pgid) == []
        assert restarted.cancel(again.id, grace_s=1).state == "cancelled"
        assert supervisor.group_pids(new.process.pgid) == []
        assert not Path(new.process.scratch or "").exists()
    finally:
        restarted.stop()


def _forge_running(settings: Settings, job_id: str, process: JobProcess) -> None:
    job = Job(
        id=job_id,
        kind="run",
        project_id="p-abc123",
        state="running",
        submitted_at=time.time(),  # type: ignore[arg-type]
        process=process,
    )
    (settings.workspace / "jobs").mkdir(parents=True, exist_ok=True)
    (settings.workspace / "jobs" / f"{job_id}.json").write_text(job.model_dump_json())


def test_a_record_whose_pid_was_reused_never_signals_that_process(
    settings: Settings, out: Path
) -> None:
    innocent = supervisor.spawn(
        ["-I", "-c", "print('ready', flush=True); import time; time.sleep(60)"],
        env=supervisor.child_env(),
    )
    try:
        assert innocent.stdout is not None
        assert os.read(innocent.stdout, 16).startswith(b"ready")
        job_id = "d" * 32
        wrong = "darwin:1.000000" if sys.platform == "darwin" else "linux:1"
        assert innocent.start != wrong
        _forge_running(
            settings,
            job_id,
            JobProcess(
                pid=innocent.pid,
                pgid=innocent.pgid,
                start=wrong,
                token=f"{supervisor.JOB_FLAG}{job_id}",
                out=str(out),
            ),
        )
        r = JobRunner(settings)
        r.start()
        try:
            assert r.get(job_id).state == "failed"
            assert innocent.wait(0.5) is None  # still running: never signalled
        finally:
            r.stop()
    finally:
        supervisor.kill_group(innocent.pgid, grace_s=1)
        innocent.close()


def test_restore_kills_a_left_child_that_ignores_sigterm_and_removes_its_scratch(
    settings: Settings, out: Path
) -> None:
    job_id = "e" * 32
    code = "import signal\nsignal.signal(signal.SIGTERM, signal.SIG_IGN)\n" + CHILD
    child = supervisor.spawn(
        ["-I", "-c", supervisor.child_code(code), str(out)],
        env=supervisor.child_env(),
        job=job_id,
    )
    try:
        assert child.stdout is not None
        assert os.read(child.stdout, 16).startswith(b"ready")
        scratch = out / f".tmp-{HASH}-{job_id}"
        _forge_running(
            settings,
            job_id,
            JobProcess(
                pid=child.pid,
                pgid=child.pgid,
                start=child.start,
                token=child.token or "",
                out=str(out),
                scratch=str(scratch),
            ),
        )
        r = JobRunner(settings)
        old = supervisor.KILL_GRACE_S
        supervisor.KILL_GRACE_S = 0.3
        try:
            r.start()
        finally:
            supervisor.KILL_GRACE_S = old
        try:
            assert child.wait(5) == -signal.SIGKILL
            assert supervisor.group_pids(child.pgid) == []
            assert not scratch.exists()
            assert r.get(job_id).state == "failed"
        finally:
            r.stop()
    finally:
        child.close()


def _dead_scratch(out: Path, nonce: str) -> Path:
    """A scratch whose draft names itself and whose owner process is gone."""
    folder = out / f".tmp-{HASH}-{nonce}"
    folder.mkdir()
    write_draft(folder, None, run_id=HASH)
    body = json.loads((folder / "run.json").read_text())
    dead = os.posix_spawn(sys.executable, [sys.executable, "-I", "-c", "pass"], {})
    os.waitpid(dead, 0)
    body["pid"], body["pid_start"] = dead, None
    (folder / "run.json").write_text(json.dumps(body))
    return folder


def test_the_startup_sweep_removes_unowned_scratch_and_keeps_owned_and_live(
    settings: Settings, out: Path
) -> None:
    unowned = _dead_scratch(out, "1" * 32)
    live = out / f".tmp-{HASH}-{'2' * 32}"
    live.mkdir()
    write_draft(live, None, run_id=HASH)  # owner: this test process, alive
    published = out / HASH
    published.mkdir()
    r = JobRunner(settings)
    r.start()
    try:
        assert not unowned.exists()
        assert live.is_dir() and published.is_dir()
        # A live job owns a scratch whose draft owner is gone: kept, exact path.
        gate = threading.Event()
        owned = _dead_scratch(out, "3" * 32)
        other = _dead_scratch(out, "4" * 32)
        job = r.submit("run", "p-abc123", lambda _: gate.wait(10) and {} or {})
        wait_for(lambda: r.get(job.id).state == "running")
        r._change(
            job.id,
            lambda j: setattr(
                j,
                "process",
                JobProcess(
                    pid=os.getpid(),
                    pgid=os.getpgid(0),
                    start=process_start(os.getpid()),
                    token=f"{supervisor.JOB_FLAG}{job.id}",
                    out=str(out),
                    scratch=str(owned),
                ),
            ),
        )
        assert r.sweep_scratch() == [other.name]
        assert owned.is_dir() and not other.exists()
        gate.set()
        wait_for(lambda: r.get(job.id).state == "done")
    finally:
        r.stop()


def test_dropping_a_jobs_scratch_never_touches_prefix_like_names(
    runner: JobRunner, out: Path
) -> None:
    gate = threading.Event()
    job = runner.submit("run", "p-abc123", lambda _: gate.wait(10) and {} or {})
    wait_for(lambda: runner.get(job.id).state == "running")
    mine = out / f".tmp-{HASH}-{job.id}"
    mine.mkdir()
    write_draft(mine, None, run_id=HASH)
    near = job.id[:-1] + ("0" if job.id[-1] != "0" else "1")  # another job id
    neighbours = [
        out / f".tmp-{HASH}-{near}",
        out / f".tmp-{HASH}-{job.id}0",
        out / f".tmp-{HASH}-{job.id[:-1]}",
        out / f".tmp-{'c' * 64}-{job.id}x",
    ]
    for folder in neighbours:
        folder.mkdir()
    runner._change(
        job.id,
        lambda j: setattr(
            j,
            "process",
            JobProcess(pid=1 << 22, pgid=1 << 22, start=None, token="", out=str(out)),
        ),
    )
    runner.note_scratch(job.id)
    assert runner.get(job.id).process.scratch == str(mine)  # type: ignore[union-attr]
    runner.drop_scratch(job.id)
    assert not mine.exists()
    assert all(f.is_dir() for f in neighbours)
    gate.set()


# Session V08 WP3: the WP2 checker's BUG-1 (restore trusted the record's token) and
# its L2 (a graceful stop left a running run's group alive).
@pytest.mark.parametrize("start", ["wrong", None])
def test_a_record_carrying_another_jobs_token_never_signals_that_group(
    settings: Settings, out: Path, start: str | None
) -> None:
    other = "a" * 32
    innocent = supervisor.spawn(
        ["-I", "-c", "print('ready', flush=True); import time; time.sleep(60)"],
        env=supervisor.child_env(),
        job=other,  # an innocent child that carries job a...a's token
    )
    try:
        assert innocent.stdout is not None
        assert os.read(innocent.stdout, 16).startswith(b"ready")
        forged = "d" * 32
        wrong = "darwin:1.000000" if sys.platform == "darwin" else "linux:1"
        _forge_running(
            settings,
            forged,
            JobProcess(
                pid=innocent.pid,
                pgid=innocent.pgid,
                start=wrong if start else None,
                token=f"{supervisor.JOB_FLAG}{other}",
                out=str(out),
            ),
        )
        r = JobRunner(settings)
        r.start()
        try:
            assert r.get(forged).state == "failed"
            assert innocent.wait(0.5) is None  # still running: never signalled
        finally:
            r.stop()
    finally:
        supervisor.kill_group(innocent.pgid, grace_s=1)
        innocent.close()


def test_a_record_whose_group_is_not_its_pid_never_signals(
    settings: Settings, out: Path
) -> None:
    innocent = supervisor.spawn(
        ["-I", "-c", "print('ready', flush=True); import time; time.sleep(60)"],
        env=supervisor.child_env(),
        job="e" * 32,
    )
    try:
        assert innocent.stdout is not None
        assert os.read(innocent.stdout, 16).startswith(b"ready")
        _forge_running(
            settings,
            "e" * 32,
            JobProcess(
                pid=os.getpid(),  # its start time is right, its group is not
                pgid=innocent.pgid,
                start=process_start(os.getpid()),
                token=f"{supervisor.JOB_FLAG}{'e' * 32}",
                out=str(out),
            ),
        )
        r = JobRunner(settings)
        r.start()
        try:
            assert r.get("e" * 32).state == "failed"
            assert innocent.wait(0.5) is None
        finally:
            r.stop()
    finally:
        supervisor.kill_group(innocent.pgid, grace_s=1)
        innocent.close()


def test_stop_kills_a_running_runs_group_after_its_wait_and_fails_it(
    settings: Settings, out: Path
) -> None:
    r = JobRunner(settings)
    r.start()
    job = r.submit("run", "p-abc123", child_work(out))

    def scratch_known() -> Job | None:
        rec = r.get(job.id)
        return rec if rec.process is not None and rec.process.scratch else None

    rec = wait_for(scratch_known)
    assert rec.process is not None and rec.process.scratch is not None
    r.stop(timeout_s=0.2, grace_s=0.5)
    assert not supervisor.group_alive(rec.process.pgid)
    assert not Path(rec.process.scratch).exists()
    on_disk = saved(settings, job.id)
    assert on_disk is not None and on_disk.state == "failed"
    assert on_disk.error is not None and on_disk.error.code == "server_stopped"
    wait_for(lambda: r._thread is not None and not r._thread.is_alive(), 10)
    after = r.get(job.id)
    assert after.state == "failed" and after.error is not None
    assert after.error.code == "server_stopped"  # the worker kept stop's end


def test_restore_of_a_standby_run_kills_it_by_start_time_without_a_forged_warning(
    settings: Settings, out: Path, caplog: pytest.LogCaptureFixture
) -> None:
    # V25 BN FIX 4: a run that took the pre-imported standby has no argv token; its
    # record holds token "" and the leader start time, a quiet and valid path.
    left = supervisor.spawn(
        ["-I", "-c", "print('ready', flush=True); import time; time.sleep(60)"],
        env=supervisor.child_env(),
    )
    try:
        assert left.stdout is not None
        assert os.read(left.stdout, 16).startswith(b"ready")
        job_id = "e" * 32
        _forge_running(
            settings,
            job_id,
            JobProcess(
                pid=left.pid, pgid=left.pgid, start=left.start, token="", out=str(out)
            ),
        )
        r = JobRunner(settings)
        with caplog.at_level("WARNING", logger="b2p_api.jobs"):
            r.start()
        try:
            assert r.get(job_id).state == "failed"
            assert left.wait(10) is not None  # killed by its start time
            assert not [m for m in caplog.messages if "only the start time" in m]
        finally:
            r.stop()
    finally:
        supervisor.kill_group(left.pgid, grace_s=1)
        left.close()


def test_a_tokenless_record_without_a_start_time_never_signals(
    settings: Settings, out: Path
) -> None:
    innocent = supervisor.spawn(
        ["-I", "-c", "print('ready', flush=True); import time; time.sleep(60)"],
        env=supervisor.child_env(),
    )
    try:
        assert innocent.stdout is not None
        assert os.read(innocent.stdout, 16).startswith(b"ready")
        job_id = "f" * 32
        _forge_running(
            settings,
            job_id,
            JobProcess(
                pid=innocent.pid, pgid=innocent.pgid, start=None, token="", out=str(out)
            ),
        )
        r = JobRunner(settings)
        r.start()
        try:
            assert r.get(job_id).state == "failed"
            assert innocent.wait(0.5) is None  # no proof: never signalled
        finally:
            r.stop()
    finally:
        supervisor.kill_group(innocent.pgid, grace_s=1)
        innocent.close()
