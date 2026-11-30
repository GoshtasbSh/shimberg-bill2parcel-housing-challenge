"""Tests for the job runner: one worker, FIFO order, steps, positions and restarts.

Session 08 made it. Fake jobs wait on events so each test controls when work ends, and
the engine timing lines are logged by hand on the engine logger names.
"""

from __future__ import annotations

import dataclasses
import datetime as dt
import json
import logging
import threading
import time
from collections.abc import Callable, Iterator
from pathlib import Path
from typing import Annotated

import pytest
from b2p_api.app import Refusal, Settings, create_app
from b2p_api.jobs import LOGGERS, Job, JobContext, JobRunner, get_runner, log_capture
from fastapi import Depends
from fastapi.testclient import TestClient

Work = Callable[[JobContext], dict[str, str]]


@pytest.fixture
def runner(settings: Settings) -> Iterator[JobRunner]:
    """Yield a started runner on the temp workspace, stopped after the test."""
    r = JobRunner(settings)
    r.start()
    yield r
    r.stop()


def wait_state(r: JobRunner, job_id: str, *states: str, timeout: float = 5.0) -> Job:
    """Poll a job until it is in one of states."""
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        job = r.get(job_id)
        if job.state in states:
            return job
        time.sleep(0.005)
    raise AssertionError(f"job {job_id} stayed {r.get(job_id).state}")


def blocked(event: threading.Event, result: dict[str, str] | None = None) -> Work:
    """Return work that waits on event, then answers result."""

    def work(_: JobContext) -> dict[str, str]:
        assert event.wait(5)
        return result or {}

    return work


def done_work(_: JobContext) -> dict[str, str]:
    return {}


def test_a_submitted_job_runs_and_ends_done_with_its_steps(runner: JobRunner) -> None:
    def work(ctx: JobContext) -> dict[str, str]:
        with ctx.step("read bill"):
            pass
        with ctx.step("split clauses", count=3):
            pass
        return {"run_id": "r1"}

    job = runner.submit("compile", "p-abc123", work)
    final = wait_state(runner, job.id, "done", "failed")
    assert final.state == "done"
    assert [s.name for s in final.steps] == ["read bill", "split clauses"]
    assert all(s.state == "done" for s in final.steps)
    assert final.result == {"run_id": "r1"}
    assert final.started_at is not None and final.finished_at is not None


def test_each_step_records_a_count_and_elapsed_seconds(runner: JobRunner) -> None:
    def work(ctx: JobContext) -> dict[str, str]:
        with ctx.step("score parcels", count=42, detail="Alachua"):
            time.sleep(0.02)
        return {}

    final = wait_state(runner, runner.submit("run", None, work).id, "done")
    step = final.steps[0]
    assert step.count == 42 and step.detail == "Alachua"
    assert step.elapsed_s >= 0.02


def test_the_second_job_submitted_while_one_runs_is_queued_at_position_2(
    runner: JobRunner,
) -> None:
    gate = threading.Event()
    first = runner.submit("run", None, blocked(gate))
    wait_state(runner, first.id, "running")
    second = runner.submit("run", None, done_work)
    assert second.state == "queued" and second.position == 2
    assert runner.get(second.id).position == 2
    assert runner.get(first.id).position is None
    gate.set()
    wait_state(runner, second.id, "done")


def test_queued_jobs_run_in_the_order_they_were_submitted(runner: JobRunner) -> None:
    gate = threading.Event()
    order: list[int] = []
    first = runner.submit("run", None, blocked(gate))

    def record(n: int) -> Work:
        def work(_: JobContext) -> dict[str, str]:
            order.append(n)
            return {}

        return work

    ids = [runner.submit("run", None, record(n)).id for n in range(10)]
    gate.set()
    wait_state(runner, first.id, "done")
    for job_id in ids:
        wait_state(runner, job_id, "done")
    assert order == list(range(10))


def test_two_jobs_never_run_at_the_same_time(runner: JobRunner) -> None:
    lock = threading.Lock()
    active = {"now": 0, "max": 0}
    gates = [threading.Event() for _ in range(4)]

    def make(gate: threading.Event) -> Work:
        def work(_: JobContext) -> dict[str, str]:
            with lock:
                active["now"] += 1
                active["max"] = max(active["max"], active["now"])
            gate.wait(0.05)
            with lock:
                active["now"] -= 1
            return {}

        return work

    ids = [runner.submit("run", None, make(g)).id for g in gates]
    for job_id in ids:
        wait_state(runner, job_id, "done")
    assert active["max"] == 1


def test_a_job_that_raises_a_refusal_ends_failed_with_that_code_and_reason(
    runner: JobRunner,
) -> None:
    def work(ctx: JobContext) -> dict[str, str]:
        with ctx.step("check rules"):
            ctx.fail("rules_pending", "2 rules are still pending review.", ["r1", "r2"])

    final = wait_state(runner, runner.submit("run", None, work).id, "failed")
    assert final.error is not None
    assert final.error.code == "rules_pending"
    assert final.error.reason == "2 rules are still pending review."
    assert final.error.items == ["r1", "r2"]
    assert final.steps[0].state == "failed"


def test_a_job_that_crashes_ends_failed_with_code_internal_and_no_exception_text(
    runner: JobRunner, settings: Settings
) -> None:
    def work(_: JobContext) -> dict[str, str]:
        raise RuntimeError("secret-detail-xyz")

    final = wait_state(runner, runner.submit("run", None, work).id, "failed")
    assert final.error is not None and final.error.code == "internal"
    assert "secret-detail-xyz" not in final.model_dump_json()
    saved = (settings.workspace / "jobs" / f"{final.id}.json").read_text()
    assert "secret-detail-xyz" not in saved


def test_job_records_are_saved_atomically_under_workspace_jobs(
    runner: JobRunner, settings: Settings, monkeypatch: pytest.MonkeyPatch
) -> None:
    import b2p_api.store as store

    replaced: list[tuple[str, str]] = []
    real_replace = store.os.replace

    def spy(src: str, dst: str) -> None:
        replaced.append((str(src), str(dst)))
        real_replace(src, dst)

    monkeypatch.setattr(store.os, "replace", spy)
    job = runner.submit("refresh", None, done_work)
    wait_state(runner, job.id, "done")
    path = settings.workspace / "jobs" / f"{job.id}.json"
    assert any(dst == str(path) for _, dst in replaced)
    assert all(Path(src).parent == path.parent for src, _ in replaced)
    assert Job.model_validate_json(path.read_bytes()).state == "done"
    assert not [p for p in path.parent.iterdir() if p.name.startswith(".tmp-")]


def test_a_job_left_running_by_a_stopped_server_shows_failed_on_restart(
    settings: Settings,
) -> None:
    first = JobRunner(settings)
    first.start()
    gate = threading.Event()
    running = first.submit("run", "p-abc123", blocked(gate))
    wait_state(first, running.id, "running")
    queued = first.submit("run", "p-abc123", done_work)
    path = settings.workspace / "jobs" / f"{running.id}.json"
    saved_running = path.read_bytes()
    gate.set()
    first.stop()
    # A killed server leaves the record as it was while the job ran.
    path.write_bytes(saved_running)
    restarted = JobRunner(settings)
    restarted.start()
    try:
        job = restarted.get(running.id)
        assert job.state == "failed" and job.error is not None
        assert job.error.reason == "The server stopped while this job was running."
        assert job.finished_at is not None
        assert restarted.get(queued.id).state in ("failed", "done")
        assert all(j.state in ("failed", "done") for j in restarted.list())
        on_disk = Job.model_validate_json(path.read_bytes())
        assert on_disk.state == "failed"
    finally:
        restarted.stop()


def test_get_job_for_an_unknown_id_gives_404_with_code_no_job(
    client: TestClient,
) -> None:
    for job_id in ("0" * 32, "not-a-job", "..%2F..%2Fproject"):
        response = client.get(f"/api/jobs/{job_id}")
        assert response.status_code == 404
        assert response.json()["code"] in ("no_job", "not_found")
    assert client.get(f"/api/jobs/{'0' * 32}").json()["code"] == "no_job"


def test_a_job_id_with_dot_dot_is_refused_before_any_path_is_joined(
    runner: JobRunner,
) -> None:
    for job_id in ("../jobs/x", "..", "a" * 31 + "/"):
        with pytest.raises(Refusal) as info:
            runner.get(job_id)
        assert info.value.error.code == "no_job"


def test_engine_timing_log_lines_become_job_steps(runner: JobRunner) -> None:
    for name in LOGGERS:
        logging.getLogger(name).setLevel(logging.NOTSET)
    assert logging.getLogger().level == logging.WARNING

    def work(ctx: JobContext) -> dict[str, str]:
        with log_capture(ctx, LOGGERS):
            logging.getLogger("b2p.runs").info(
                "%s: %.3f s", "draws and simulation", 1.5
            )
            logging.getLogger("b2p.pipeline").info("%s: %.3f s", "read parcels", 0.25)
            logging.getLogger("b2p.runs").info("not a timing line")
        return {}

    final = wait_state(runner, runner.submit("run", None, work).id, "done")
    assert [(s.name, s.elapsed_s, s.state) for s in final.steps] == [
        ("draws and simulation", 1.5, "done"),
        ("read parcels", 0.25, "done"),
    ]


def test_log_capture_restores_the_logger_levels_after_the_job(
    runner: JobRunner,
) -> None:
    runs, pipeline = (logging.getLogger(n) for n in LOGGERS)
    runs.setLevel(logging.ERROR)
    pipeline.setLevel(logging.NOTSET)
    handlers_before = (list(runs.handlers), list(pipeline.handlers))
    seen: list[int] = []

    def work(ctx: JobContext) -> dict[str, str]:
        with log_capture(ctx, LOGGERS):
            seen.extend([runs.level, pipeline.level])
        return {}

    wait_state(runner, runner.submit("run", None, work).id, "done")
    try:
        assert seen == [logging.INFO, logging.INFO]
        assert runs.level == logging.ERROR and pipeline.level == logging.NOTSET
        assert (list(runs.handlers), list(pipeline.handlers)) == handlers_before
    finally:
        runs.setLevel(logging.NOTSET)


def test_log_lines_from_another_thread_during_a_job_are_not_captured(
    runner: JobRunner,
) -> None:
    def other() -> None:
        logging.getLogger("b2p.runs").info("%s: %.3f s", "request thread", 9.0)

    def work(ctx: JobContext) -> dict[str, str]:
        with log_capture(ctx, LOGGERS):
            t = threading.Thread(target=other)
            t.start()
            t.join()
            logging.getLogger("b2p.runs").info("%s: %.3f s", "worker", 1.0)
        return {}

    final = wait_state(runner, runner.submit("run", None, work).id, "done")
    assert [s.name for s in final.steps] == ["worker"]


def test_a_queued_job_position_falls_from_3_to_2_to_1_as_jobs_ahead_finish(
    runner: JobRunner,
) -> None:
    gates = [threading.Event() for _ in range(3)]
    ids = [runner.submit("run", None, blocked(g)).id for g in gates]
    last = runner.submit("run", None, done_work).id
    wait_state(runner, ids[0], "running")
    assert runner.get(last).position == 4
    seen = []
    for n, gate in enumerate(gates):
        gate.set()
        wait_state(runner, ids[n], "done")
        if n + 1 < len(ids):
            wait_state(runner, ids[n + 1], "running")
            seen.append(runner.get(last).position)
    assert seen == [3, 2]
    final = wait_state(runner, last, "done")
    assert final.position is None


def test_a_job_queued_behind_nothing_shows_position_1_until_it_starts(
    settings: Settings,
) -> None:
    r = JobRunner(settings)
    job = r.submit("run", None, done_work)
    assert job.position == 1
    r.start()
    try:
        assert wait_state(r, job.id, "done").position is None
    finally:
        r.stop()


def test_saved_job_records_never_hold_a_position(
    runner: JobRunner, settings: Settings
) -> None:
    gate = threading.Event()
    first = runner.submit("run", None, blocked(gate))
    wait_state(runner, first.id, "running")
    second = runner.submit("run", None, done_work)
    assert runner.get(second.id).position == 2
    for path in (settings.workspace / "jobs").glob("*.json"):
        assert json.loads(path.read_text())["position"] is None
    gate.set()
    wait_state(runner, second.id, "done")


def test_job_context_update_changes_the_running_step_count(
    runner: JobRunner, settings: Settings
) -> None:
    halfway = threading.Event()
    gate = threading.Event()

    def work(ctx: JobContext) -> dict[str, str]:
        with ctx.step("score parcels", count=0):
            ctx.update(count=500, detail="half")
            halfway.set()
            assert gate.wait(5)
        return {}

    job = runner.submit("run", None, work)
    assert halfway.wait(5)
    step = runner.get(job.id).steps[0]
    assert (step.count, step.detail, step.state) == (500, "half", "running")
    saved = Job.model_validate_json(
        (settings.workspace / "jobs" / f"{job.id}.json").read_bytes()
    )
    assert saved.steps[0].count == 500
    gate.set()
    assert wait_state(runner, job.id, "done").steps[0].count == 500


def test_submitting_a_job_does_not_block_the_request(settings: Settings) -> None:
    gate = threading.Event()
    app = create_app(settings)

    @app.post("/api/test-submit")
    def submit(r: Annotated[JobRunner, Depends(get_runner)]) -> Job:
        return r.submit("run", None, blocked(gate))

    with TestClient(
        app, base_url="http://127.0.0.1", headers={"X-B2P-Client": "app"}
    ) as client:
        start = time.perf_counter()
        response = client.post("/api/test-submit")
        took = time.perf_counter() - start
        assert response.status_code == 200 and took < 1.0
        job_id = response.json()["id"]
        assert client.get(f"/api/jobs/{job_id}").json()["state"] in (
            "queued",
            "running",
        )
        listed = client.get("/api/jobs").json()
        assert [j["id"] for j in listed] == [job_id]
        gate.set()


def test_two_hundred_jobs_submitted_at_once_get_positions_1_to_200(
    settings: Settings,
) -> None:
    r = JobRunner(settings)
    threads = [
        threading.Thread(target=r.submit, args=("run", None, done_work))
        for _ in range(200)
    ]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    positions = sorted(j.position or 0 for j in r.list())
    assert positions == list(range(1, 201))
    r.start()
    r.stop()


def test_listing_jobs_filters_by_project(runner: JobRunner) -> None:
    a = runner.submit("compile", "p-aaaaaa", done_work)
    b = runner.submit("compile", "p-bbbbbb", done_work)
    wait_state(runner, b.id, "done")
    assert [j.id for j in runner.list("p-aaaaaa")] == [a.id]
    assert [j.id for j in runner.list()] == [a.id, b.id]


def test_a_corrupt_job_record_on_restart_is_set_aside_and_the_server_starts(
    settings: Settings, caplog: pytest.LogCaptureFixture
) -> None:
    jobs = settings.workspace / "jobs"
    jobs.mkdir(parents=True)
    bad_id = "f" * 32
    (jobs / f"{bad_id}.json").write_text("{not json")
    r = JobRunner(settings)
    with caplog.at_level(logging.WARNING):
        r.start()
    try:
        assert "job record unreadable" in caplog.text
        assert (jobs / f"{bad_id}.unreadable").is_file()
        assert r.list() == []
        with pytest.raises(Refusal):
            r.get(bad_id)
        job = r.submit("run", None, done_work)
        assert wait_state(r, job.id, "done").state == "done"
    finally:
        r.stop()


def test_a_runner_started_again_after_a_stop_that_timed_out_still_runs_jobs(
    settings: Settings,
) -> None:
    r = JobRunner(settings)
    r.start()
    gate = threading.Event()
    first = r.submit("run", None, blocked(gate))
    wait_state(r, first.id, "running")
    second = r.submit("run", None, done_work)
    r.stop(timeout_s=0.01)
    assert r.get(second.id).state == "failed"
    gate.set()
    wait_state(r, first.id, "done")
    assert r._thread is not None
    r._thread.join(5)
    r.start()
    try:
        third = r.submit("run", None, done_work)
        assert wait_state(r, third.id, "done").state == "done"
    finally:
        r.stop()


def test_a_slow_save_from_another_thread_never_overwrites_a_newer_record(
    runner: JobRunner, settings: Settings, monkeypatch: pytest.MonkeyPatch
) -> None:
    import b2p_api.jobs as jobs

    real_write = jobs.write_json
    in_slow_write = threading.Event()

    def slow_write(path: Path, job: Job) -> None:
        if job.steps and job.steps[-1].count == 1:
            in_slow_write.set()
            time.sleep(0.2)
        real_write(path, job)

    monkeypatch.setattr(jobs, "write_json", slow_write)
    seen: list[int | None] = []

    def work(ctx: JobContext) -> dict[str, str]:
        with ctx.step("score parcels", count=0):
            other = threading.Thread(target=ctx.update, kwargs={"count": 1})
            other.start()
            assert in_slow_write.wait(5)
            ctx.update(count=2)
            other.join()
            path = settings.workspace / "jobs" / f"{ctx.job_id}.json"
            seen.append(Job.model_validate_json(path.read_bytes()).steps[0].count)
        return {}

    wait_state(runner, runner.submit("run", None, work).id, "done")
    assert seen == [2]


def test_starting_a_runner_whose_old_worker_still_runs_is_refused(
    settings: Settings,
) -> None:
    r = JobRunner(settings)
    r.start()
    gate = threading.Event()
    first = r.submit("run", None, blocked(gate))
    wait_state(r, first.id, "running")
    r.stop(timeout_s=0.01)
    try:
        with pytest.raises(RuntimeError, match="still finishing"):
            r.start()
    finally:
        gate.set()
        wait_state(r, first.id, "done")


def fail_saves_once(
    monkeypatch: pytest.MonkeyPatch, when: Callable[[Job], bool]
) -> list[str]:
    """Make the first job save that matches when raise a disk-full OSError."""
    import errno

    import b2p_api.jobs as jobs

    real_write = jobs.write_json
    failed: list[str] = []

    def write(path: Path, job: Job) -> None:
        if not failed and when(job):
            failed.append(job.id)
            raise OSError(errno.ENOSPC, "No space left on device")
        real_write(path, job)

    monkeypatch.setattr(jobs, "write_json", write)
    return failed


def saved_state(settings: Settings, job_id: str) -> str:
    path = settings.workspace / "jobs" / f"{job_id}.json"
    return Job.model_validate_json(path.read_bytes()).state


def test_a_failed_save_of_a_finished_job_keeps_the_worker_running_later_jobs(
    runner: JobRunner, settings: Settings, monkeypatch: pytest.MonkeyPatch
) -> None:
    failed = fail_saves_once(monkeypatch, lambda j: j.state == "done")
    first = runner.submit("run", None, done_work)
    assert wait_state(runner, first.id, "done").state == "done"
    assert failed == [first.id]
    second = runner.submit("run", None, done_work)
    assert wait_state(runner, second.id, "done").state == "done"
    assert saved_state(settings, first.id) == "done"  # saved again once the disk allows


def test_a_failed_save_of_a_starting_job_still_runs_it_and_frees_the_worker(
    runner: JobRunner, monkeypatch: pytest.MonkeyPatch
) -> None:
    fail_saves_once(monkeypatch, lambda j: j.state == "running")
    first = runner.submit("run", None, lambda _: {"run_id": "r1"})
    final = wait_state(runner, first.id, "done", "failed")
    assert (final.state, final.result) == ("done", {"run_id": "r1"})
    second = runner.submit("run", None, done_work)
    assert wait_state(runner, second.id, "done").state == "done"


def test_a_failed_save_when_a_step_ends_keeps_the_work_refusal(
    runner: JobRunner, monkeypatch: pytest.MonkeyPatch
) -> None:
    fail_saves_once(
        monkeypatch, lambda j: bool(j.steps) and j.steps[-1].state == "failed"
    )

    def work(ctx: JobContext) -> dict[str, str]:
        with ctx.step("check rules"):
            ctx.fail("rules_pending", "1 rule is still pending review.")

    final = wait_state(runner, runner.submit("run", None, work).id, "failed")
    assert final.error is not None and final.error.code == "rules_pending"


def test_the_seed_wait_for_a_job_that_never_starts_gives_up_at_its_deadline(
    settings: Settings,
) -> None:
    from b2p_api import app

    r = JobRunner(settings)  # never started, so the job stays queued
    job = r.submit("run", None, done_work)
    start = time.monotonic()
    with pytest.raises(ValueError, match="did not finish within"):
        app._wait(r, job, timeout_s=0.2)
    assert time.monotonic() - start < 2


# Session V08 (ARCH-16, D-4.2(c)): a job can be cancelled while queued (it never runs)
# or, for a run, while running; a job that ended, or a running job of another kind,
# answers 409.
def test_a_queued_job_cancelled_never_runs_and_is_saved_cancelled(
    runner: JobRunner, settings: Settings
) -> None:
    gate = threading.Event()
    first = runner.submit("calibrate", None, blocked(gate))
    ran: list[str] = []
    second = runner.submit("calibrate", None, lambda _: ran.append("x") or {})
    wait_state(runner, first.id, "running")
    assert runner.cancel(second.id).state == "cancelled"
    gate.set()
    wait_state(runner, first.id, "done")
    third = runner.submit("calibrate", None, done_work)
    wait_state(runner, third.id, "done")
    assert ran == []
    saved = Job.model_validate_json(
        (settings.workspace / "jobs" / f"{second.id}.json").read_bytes()
    )
    assert saved.state == "cancelled" and saved.finished_at is not None


def test_cancel_refuses_an_ended_job_and_a_running_job_that_is_not_a_run(
    runner: JobRunner,
) -> None:
    done = runner.submit("calibrate", None, done_work)
    wait_state(runner, done.id, "done")
    with pytest.raises(Refusal) as ended:
        runner.cancel(done.id)
    assert (ended.value.status, ended.value.error.code) == (409, "job_ended")
    gate = threading.Event()
    # BUG-14 (2026-11-30): a running compile can be stopped now; calibrate cannot.
    busy = runner.submit("calibrate", None, blocked(gate))
    wait_state(runner, busy.id, "running")
    with pytest.raises(Refusal) as running:
        runner.cancel(busy.id)
    assert (running.value.status, running.value.error.code) == (409, "not_cancellable")
    gate.set()
    wait_state(runner, busy.id, "done")


def test_the_cancel_route_answers_404_for_an_unknown_job(client: TestClient) -> None:
    response = client.post(f"/api/jobs/{'0' * 32}/cancel")
    assert response.status_code == 404
    assert response.json()["code"] == "no_job"


# Session V08 WP3: the job records are bounded (B2P_JOB_RECORDS_MAX, estimate 500).
def until(check: Callable[[], bool], timeout_s: float = 5.0) -> None:
    end = time.monotonic() + timeout_s
    while not check():
        assert time.monotonic() < end, "timed out"
        time.sleep(0.005)


def _plant_finished(settings: Settings, n: int) -> list[str]:
    jobs = settings.workspace / "jobs"
    jobs.mkdir(parents=True, exist_ok=True)
    base = dt.datetime(2026, 1, 1, tzinfo=dt.UTC)
    ids = []
    for i in range(n):
        job_id = f"{i:032x}"
        at = base + dt.timedelta(minutes=i)
        job = Job(
            id=job_id,
            kind="compile",
            project_id=None,
            state="done",
            submitted_at=at,
            finished_at=at,
        )
        (jobs / f"{job_id}.json").write_text(job.model_dump_json())
        ids.append(job_id)
    return ids


def test_restore_keeps_only_the_newest_finished_records_on_disk_and_in_memory(
    settings: Settings,
) -> None:
    ids = _plant_finished(settings, 30)
    r = JobRunner(dataclasses.replace(settings, job_records_max=10))
    r.start()
    try:
        kept = {j.id for j in r.list()}
        assert kept == set(ids[-10:])
        on_disk = {p.stem for p in (settings.workspace / "jobs").glob("*.json")}
        assert on_disk == set(ids[-10:])
    finally:
        r.stop()


def test_pruning_never_drops_a_queued_or_running_job(settings: Settings) -> None:
    r = JobRunner(dataclasses.replace(settings, job_records_max=1))
    r.start()
    try:
        done = [r.submit("compile", None, lambda ctx: {}) for _ in range(3)]
        wait_state(r, done[-1].id, "done")
        until(lambda: [j.id for j in r.list()] == [done[-1].id])  # the newest
        gate = threading.Event()

        def block(ctx: JobContext) -> dict[str, str]:
            gate.wait(10)
            return {}

        running = r.submit("compile", None, block)
        wait_state(r, running.id, "running")
        queued = r.submit("compile", None, lambda ctx: {})
        r._prune()
        ids = {j.id for j in r.list()}
        assert {running.id, queued.id, done[-1].id} <= ids
        gate.set()
        wait_state(r, queued.id, "done")
        until(lambda: {j.id for j in r.list()} == {queued.id})
        assert not (settings.workspace / "jobs" / f"{done[-1].id}.json").exists()
    finally:
        r.stop()


# V08 review round 1 (LOW-2): a job pruned between cancel's lookup and its change, or
# while cancel waits, answers 404 no_job, never a KeyError (a 500).
def test_cancel_of_a_job_pruned_after_its_lookup_answers_404(
    runner: JobRunner, monkeypatch: pytest.MonkeyPatch
) -> None:
    done = runner.submit("calibrate", None, done_work)
    wait_state(runner, done.id, "done")
    real_get = runner.get

    def get_then_prune(job_id: str) -> Job:
        job = real_get(job_id)
        with runner._lock:
            del runner._jobs[job_id]  # what _prune does between the two steps
        return job

    monkeypatch.setattr(runner, "get", get_then_prune)
    with pytest.raises(Refusal) as refused:
        runner.cancel(done.id)
    assert (refused.value.status, refused.value.error.code) == (404, "no_job")


def test_cancel_of_a_run_pruned_while_cancel_waits_answers_404(
    runner: JobRunner, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    from b2p_api import supervisor

    gate = threading.Event()

    def work(ctx: JobContext) -> dict[str, str]:
        child = supervisor.spawn(
            ["-I", "-c", supervisor.child_code("import time; time.sleep(60)\n")],
            env=supervisor.child_env(),
            job=ctx.job_id,
        )
        ctx.attach(child, tmp_path)
        gate.set()
        supervisor.communicate(child, None)
        return {}

    job = runner.submit("run", None, work)
    assert gate.wait(10)
    real_kill = supervisor.kill_group

    def kill_then_prune(pgid: int, grace_s: float = 5.0, gone_s: float = 10.0) -> bool:
        ok = real_kill(pgid, 0.5, gone_s)
        with runner._lock:
            runner._jobs.pop(job.id, None)  # pruned before cancel reads it again
        return ok

    monkeypatch.setattr(supervisor, "kill_group", kill_then_prune)
    with pytest.raises(Refusal) as refused:
        runner.cancel(job.id, grace_s=0.5)
    assert (refused.value.status, refused.value.error.code) == (404, "no_job")


# Live test 2026-11-30 BUG-14: a long draft showed 0.0 s and no count until it ended.
# A running step's elapsed seconds tick on every read, the job carries live progress
# (kept in memory, never a disk write per request) and a running compile can be
# stopped: the record says "stopping" and what stays until the work ends.
def test_a_running_step_shows_its_elapsed_seconds_before_it_ends(
    runner: JobRunner,
) -> None:
    inside = threading.Event()
    gate = threading.Event()

    def work(ctx: JobContext) -> dict[str, str]:
        with ctx.step("extract"):
            inside.set()
            assert gate.wait(5)
        return {}

    job = runner.submit("compile", None, work)
    assert inside.wait(5)
    time.sleep(0.05)
    first = runner.get(job.id).steps[0]
    time.sleep(0.05)
    second = runner.list()[0].steps[0]
    assert first.state == "running" and first.elapsed_s >= 0.05
    assert second.elapsed_s > first.elapsed_s
    gate.set()
    assert wait_state(runner, job.id, "done").steps[0].elapsed_s >= 0.1


def test_job_progress_is_live_in_memory_and_not_saved_per_update(
    runner: JobRunner, settings: Settings
) -> None:
    inside = threading.Event()
    gate = threading.Event()

    def work(ctx: JobContext) -> dict[str, str]:
        with ctx.step("extract"):
            ctx.progress(stage="reading", unit="pieces", done=0, total=4)
            ctx.progress(stage="reading", unit="pieces", done=3, total=4)
            ctx.count_request()
            ctx.count_request()
            inside.set()
            assert gate.wait(5)
        return {}

    job = runner.submit("compile", None, work)
    assert inside.wait(5)
    got = runner.get(job.id).progress
    assert got is not None
    assert (got.stage, got.unit, got.done, got.total, got.requests) == (
        "reading",
        "pieces",
        3,
        4,
        2,
    )
    saved = Job.model_validate_json(
        (settings.workspace / "jobs" / f"{job.id}.json").read_bytes()
    )
    assert saved.progress is None or saved.progress.done < 3
    gate.set()
    assert wait_state(runner, job.id, "done").progress is not None


def test_a_running_compile_can_be_stopped_and_says_stopping_until_it_ends(
    runner: JobRunner,
) -> None:
    from b2p_api.jobs import JobCancelled

    inside = threading.Event()
    seen_stop = threading.Event()
    leave = threading.Event()

    def work(ctx: JobContext) -> dict[str, str]:
        with ctx.step("extract"):
            ctx.progress(
                stage="reading",
                unit="pieces",
                done=1,
                total=9,
                on_stop="nothing of this draft is kept",
            )
            inside.set()
            while not ctx.cancelled:
                time.sleep(0.005)
            seen_stop.set()
            assert leave.wait(5)
            raise JobCancelled()

    job = runner.submit("compile", None, work)
    assert inside.wait(5)
    ended: list[Job] = []
    stopper = threading.Thread(target=lambda: ended.append(runner.cancel(job.id)))
    stopper.start()
    assert seen_stop.wait(5)
    mid = runner.get(job.id)
    assert (mid.state, mid.stopping) == ("running", True)
    assert mid.progress is not None
    assert mid.progress.on_stop == "nothing of this draft is kept"
    leave.set()
    stopper.join(10)
    assert ended and (ended[0].state, ended[0].stopping) == ("cancelled", False)
