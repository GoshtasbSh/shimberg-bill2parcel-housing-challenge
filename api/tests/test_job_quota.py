"""Tests for the per-user job quota (ARCH-24 (e), ARCH-16): with login on, a user
holds at most jobs_per_user queued or running jobs, and the next one is refused 429
job_quota. Session V27 (WP2b) made them; the quota is an `estimate` declared before
launch."""

from __future__ import annotations

import json
import os
import threading
import time
from collections.abc import Iterator
from dataclasses import replace
from pathlib import Path

import pytest
from argon2 import PasswordHasher
from b2p_api import exposure
from b2p_api.app import JOBS_PER_USER, Refusal, Settings, create_app, load_settings
from b2p_api.jobs import Job, JobContext, JobRunner, RunnerDep, Work
from fastapi.testclient import TestClient

FIXTURE_USER = "fixture-user"
FIXTURE_PASSWORD = "fixture-password-not-real"  # noqa: S105 (test fixture)


@pytest.fixture
def creds(tmp_path: Path) -> Path:
    path = tmp_path / "creds" / "users.json"
    path.parent.mkdir()
    hasher = PasswordHasher(time_cost=2, memory_cost=19456, parallelism=1)
    users = {FIXTURE_USER: hasher.hash(FIXTURE_PASSWORD)}
    path.write_text(json.dumps({"users": users}), encoding="utf-8")
    os.chmod(path, 0o600)
    return path


def wait_state(r: JobRunner, job_id: str, *states: str, timeout: float = 5.0) -> Job:
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        job = r.get(job_id)
        if job.state in states:
            return job
        time.sleep(0.005)
    raise AssertionError(f"job {job_id} stayed {r.get(job_id).state}")


def blocked(event: threading.Event) -> Work:
    def work(_: JobContext) -> dict[str, str]:
        assert event.wait(5)
        return {}

    return work


def done_work(_: JobContext) -> dict[str, str]:
    return {}


@pytest.fixture
def runner(settings: Settings) -> Iterator[JobRunner]:
    r = JobRunner(settings)
    r.start()
    yield r
    r.stop()


def _submit_as(r: JobRunner, user: str | None, work: Work) -> str:
    with exposure.acting_user(user):
        return r.submit("refresh", None, work).id


def test_default_quota_is_one_job_per_user() -> None:
    assert JOBS_PER_USER == 1
    assert load_settings({}).jobs_per_user == 1


def test_quota_is_read_from_config_and_refuses_zero() -> None:
    assert load_settings({"B2P_API_JOBS_PER_USER": "3"}).jobs_per_user == 3
    with pytest.raises(ValueError, match="B2P_API_JOBS_PER_USER"):
        load_settings({"B2P_API_JOBS_PER_USER": "0"})


def test_the_second_job_of_a_user_is_refused_and_another_user_still_queues(
    runner: JobRunner,
) -> None:
    gate = threading.Event()
    first = _submit_as(runner, "ana", blocked(gate))
    wait_state(runner, first, "running")
    with pytest.raises(Refusal) as refused:
        _submit_as(runner, "ana", done_work)
    assert refused.value.status == 429
    assert refused.value.error.code == "job_quota"
    other = _submit_as(runner, "ben", done_work)  # queued behind ana's job
    assert runner.get(other).state == "queued"
    gate.set()
    wait_state(runner, first, "done")
    wait_state(runner, other, "done")
    again = _submit_as(runner, "ana", done_work)  # the ended job frees the slot
    wait_state(runner, again, "done")


def test_a_queued_job_counts_and_cancelling_it_frees_the_slot(
    runner: JobRunner,
) -> None:
    gate = threading.Event()
    head = _submit_as(runner, "ben", blocked(gate))
    wait_state(runner, head, "running")
    queued = _submit_as(runner, "ana", done_work)
    with pytest.raises(Refusal):
        _submit_as(runner, "ana", done_work)
    runner.cancel(queued)
    later = _submit_as(runner, "ana", done_work)
    gate.set()
    wait_state(runner, later, "done")


def test_a_refused_job_is_not_queued_or_saved(runner: JobRunner) -> None:
    gate = threading.Event()
    first = _submit_as(runner, "ana", blocked(gate))
    wait_state(runner, first, "running")

    def records() -> list[str]:  # finished record names, not in-flight temp files
        return sorted(p.name for p in runner.dir.glob("*.json"))

    saved = records()
    with pytest.raises(Refusal):
        _submit_as(runner, "ana", done_work)
    assert records() == saved == [f"{first}.json"]
    assert [j.id for j in runner.list()] == [first]
    gate.set()
    wait_state(runner, first, "done")


def test_quota_is_per_user_count(settings: Settings) -> None:
    r = JobRunner(replace(settings, jobs_per_user=2))
    r.start()
    try:
        gate = threading.Event()
        a = _submit_as(r, "ana", blocked(gate))
        b = _submit_as(r, "ana", done_work)
        with pytest.raises(Refusal):
            _submit_as(r, "ana", done_work)
        gate.set()
        wait_state(r, a, "done")
        wait_state(r, b, "done")
    finally:
        r.stop()


def test_without_login_no_user_is_set_and_no_quota_applies(
    runner: JobRunner,
) -> None:
    gate = threading.Event()
    ids = [_submit_as(runner, None, blocked(gate)) for _ in range(3)]
    gate.set()
    for job_id in ids:
        wait_state(runner, job_id, "done")


def test_a_logged_in_request_carries_its_user_to_the_quota(
    settings: Settings,
    creds: Path,
) -> None:
    gate = threading.Event()
    app = create_app(replace(settings, credentials=creds))

    @app.post("/api/quota-probe")
    def probe(runner: RunnerDep) -> dict[str, str]:
        def work(_: JobContext) -> dict[str, str]:
            assert gate.wait(5)
            return {}

        return {"id": runner.submit("refresh", None, work).id}

    with TestClient(
        app, base_url="https://127.0.0.1", headers={"X-B2P-Client": "app"}
    ) as c:
        body = {"user": FIXTURE_USER, "password": FIXTURE_PASSWORD}
        r = c.post("/api/login", json=body)
        assert r.status_code == 204
        assert c.post("/api/quota-probe").status_code == 200
        second = c.post("/api/quota-probe")
        assert second.status_code == 429
        assert second.json()["code"] == "job_quota"
        gate.set()
    assert exposure.CURRENT_USER.get() is None  # nothing leaks out of the request


def test_a_pruned_record_never_locks_its_user_out(settings: Settings) -> None:
    # Lead checker 2026-11-19: with few records kept, an ended job pruned from memory
    # before the user's next submit must free the user's slot too.
    r = JobRunner(replace(settings, job_records_max=1))
    r.start()
    try:
        gate = threading.Event()
        a = _submit_as(r, "ana", blocked(gate))
        wait_state(r, a, "running")
        b = _submit_as(r, "ben", done_work)  # queued behind ana's job
        gate.set()  # ana's job ends, then ben's: no submit between, so the prune
        wait_state(r, b, "done")  # (only 1 record kept) drops ana's record
        end = time.monotonic() + 5
        while a in {j.id for j in r.list()} and time.monotonic() < end:
            time.sleep(0.005)
        assert a not in {j.id for j in r.list()}
        again = _submit_as(r, "ana", done_work)
        wait_state(r, again, "done")
    finally:
        r.stop()


def test_a_failed_save_gives_the_slot_back(
    runner: JobRunner, monkeypatch: pytest.MonkeyPatch
) -> None:
    # Lead checker 2026-11-22: a submit whose record cannot be saved (a full disk)
    # must not keep the user's slot.
    real_save = runner._save

    def full_disk(_: Job) -> None:
        raise OSError(28, "No space left on device")

    monkeypatch.setattr(runner, "_save", full_disk)
    with pytest.raises(OSError):
        _submit_as(runner, "ana", done_work)
    monkeypatch.setattr(runner, "_save", real_save)
    again = _submit_as(runner, "ana", done_work)  # not 429 job_quota
    wait_state(runner, again, "done")


def test_a_sweep_queued_by_a_users_run_is_exempt_from_the_quota(
    runner: JobRunner,
) -> None:
    """V21 3b (lead, 2026-11-22): a 2.x run queues its beta sweep from the worker
    thread (JobContext.queue). That thread carries no CURRENT_USER, so the sweep
    holds no quota slot: a user at the quota still gets the sweep of their own run,
    and the slot frees when the run ends."""
    gate = threading.Event()
    queued: dict[str, str] = {}

    def run_work(ctx: JobContext) -> dict[str, str]:
        assert exposure.CURRENT_USER.get() is None  # the worker has no acting user
        queued["sweep"] = ctx.queue("sweep", blocked(gate)).id
        return {}

    run = _submit_as(runner, "ana", run_work)
    wait_state(runner, run, "done")
    sweep = queued["sweep"]
    assert sweep not in runner._owner  # no slot held
    wait_state(runner, sweep, "running", "queued")
    _submit_as(runner, "ana", done_work)  # ana's own slot is free again
    gate.set()
    wait_state(runner, sweep, "done")
