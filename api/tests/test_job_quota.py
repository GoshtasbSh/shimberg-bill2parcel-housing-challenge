"""Tests for the per-user job quota (ARCH-24 (e), ARCH-16): with login on, a user holds
at most jobs_per_user queued or running jobs, and the next one is refused 429 job_quota.
Session V27 (WP2b) made them; the quota value is an `estimate` declared before launch."""

from __future__ import annotations

import threading
from collections.abc import Iterator
from pathlib import Path

import pytest
from b2p_api import exposure
from b2p_api.app import JOBS_PER_USER, Refusal, Settings, create_app, load_settings
from b2p_api.jobs import JobContext, JobRunner, RunnerDep, Work
from fastapi.testclient import TestClient
from test_exposure import FIXTURE_PASSWORD, FIXTURE_USER, creds  # noqa: F401
from test_jobs import blocked, done_work, wait_state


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
    assert Settings().jobs_per_user == 1


def test_quota_is_read_from_the_environment_and_refuses_zero(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("B2P_API_JOBS_PER_USER", "3")
    assert load_settings().jobs_per_user == 3
    monkeypatch.setenv("B2P_API_JOBS_PER_USER", "0")
    with pytest.raises(Exception, match="B2P_API_JOBS_PER_USER"):
        load_settings()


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
    saved = sorted(p.name for p in runner.dir.iterdir())
    with pytest.raises(Refusal):
        _submit_as(runner, "ana", done_work)
    assert sorted(p.name for p in runner.dir.iterdir()) == saved
    assert [j.id for j in runner.list()] == [first]
    gate.set()
    wait_state(runner, first, "done")


def test_quota_is_per_user_count(settings: Settings) -> None:
    r = JobRunner(settings.model_copy(update={"jobs_per_user": 2}))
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
    creds: Path,  # noqa: F811
) -> None:
    gate = threading.Event()
    app = create_app(settings.model_copy(update={"credentials": creds}))

    @app.post("/api/quota-probe")
    def probe(runner: RunnerDep) -> dict[str, str]:
        def work(_: JobContext) -> dict[str, str]:
            assert gate.wait(5)
            return {}

        return {"id": runner.submit("refresh", None, work).id}

    with TestClient(
        app, base_url="https://127.0.0.1", headers={"X-B2P-Client": "app"}
    ) as c:
        r = c.post(
            "/api/login", json={"user": FIXTURE_USER, "password": FIXTURE_PASSWORD}
        )
        assert r.status_code == 204
        assert c.post("/api/quota-probe").status_code == 200
        second = c.post("/api/quota-probe")
        assert second.status_code == 429
        assert second.json()["code"] == "job_quota"
        gate.set()
    assert exposure.CURRENT_USER.get() is None  # nothing leaks out of the request
