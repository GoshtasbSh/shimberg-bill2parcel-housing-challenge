"""Tests of the sensitivity job routes (V26 WP3, B14, D-1.25): POST queues the job
kind "sensitivity" for a 2.x run (refused for a 1.x run), the supervised child
reports the engine's refusal, and GET returns the job's record once it exists.
Session V26-sobol made them (test first); every number is planted, never real."""

import dataclasses
import functools
import json
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest
from b2p.manifests import load_run_manifest
from b2p.runnames import DEFAULT_SCENARIOS
from b2p_api import store
from b2p_api.app import RECORDINGS, Settings
from fastapi.testclient import TestClient
from synth_store import write_illustrative_assumptions

RUN = {"benchmarks": list(DEFAULT_SCENARIOS), "draws": 16, "seed": 3}
Waiter = Callable[..., dict[str, Any]]
wait_job: Waiter


@pytest.fixture
def settings(
    settings: Settings, sample_store: Path, tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> Settings:  # fmt: skip
    """The conftest settings on the sample store, with a test-owned assumptions file
    (as api/tests/test_runs.py)."""
    folder = tmp_path / "assumptions"
    folder.mkdir()
    assumptions = write_illustrative_assumptions(folder / "illustrative.yaml")
    monkeypatch.setenv("B2P_DATA_DIR", str(sample_store))
    return dataclasses.replace(
        settings, data_dir=sample_store, assumptions=assumptions,
        recordings_dir=RECORDINGS,
    )  # fmt: skip


@pytest.fixture(autouse=True)
def _helpers(layers_copy: Path, job_waiter: Waiter) -> None:
    global wait_job
    wait_job = job_waiter


def run_done(client: TestClient, pid: str, **body: Any) -> str:
    got = client.post(f"/api/projects/{pid}/runs", json={**RUN, **body})
    assert got.status_code == 202, got.text
    job = wait_job(client, got.json()["id"])
    assert job["state"] == "done", job
    return str(job["result"]["run_id"])


def run_folder(s: Settings, pid: str, run_id: str) -> Path:
    return store.project_dir(s, pid) / "runs" / run_id


def _as_2x(s: Settings, pid: str, run_id: str) -> Path:
    """Hand-mark a run as a 2.x run (its manifest's assumption version), as the
    routes read it; the sample runs are 1.x."""
    folder = run_folder(s, pid, run_id)
    path = folder / "manifest.json"
    m = json.loads(path.read_text(encoding="utf-8"))
    m["assumptions"]["version"] = "2.0.0"
    path.write_text(json.dumps(m), encoding="utf-8")
    return folder


def _wait(client: TestClient, job_id: str) -> dict[str, Any]:
    return wait_job(client, job_id)


def test_a_1x_run_is_refused_not_a_2x_run(client: TestClient, run_project: str) -> None:
    pid = run_project
    a = run_done(client, pid, seed=21)
    for got in (
        client.post(f"/api/projects/{pid}/runs/{a}/sensitivity"),
        client.get(f"/api/projects/{pid}/runs/{a}/sensitivity"),
    ):
        assert got.status_code == 409, got.text
        assert got.json()["code"] == "not_a_2x_run"


def test_a_2x_run_queues_the_job_and_get_reads_its_record(
    client: TestClient, settings: Settings, run_project: str,
    monkeypatch: pytest.MonkeyPatch,
) -> None:  # fmt: skip
    from b2p import sensitivity
    from b2p_api import runs as api_runs

    pid = run_project
    a = run_done(client, pid, seed=22)
    folder = _as_2x(settings, pid, a)
    none = client.get(f"/api/projects/{pid}/runs/{a}/sensitivity")
    assert none.status_code == 404 and none.json()["code"] == "no_sensitivity"
    seen: list[str] = []

    def fake(ctx: Any, s: Any, run: Path) -> str:
        seen.append(run.name)
        m = load_run_manifest(run / "manifest.json")
        rec = _record(run.name, str(m.run_hash))
        path = sensitivity.record_path(run)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(rec), encoding="utf-8")
        return path.name

    monkeypatch.setattr(api_runs, "sensitivity_child", fake)
    job = client.post(f"/api/projects/{pid}/runs/{a}/sensitivity")
    assert job.status_code == 202, job.text
    assert job.json()["kind"] == "sensitivity"
    done = _wait(client, job.json()["id"])
    assert done["state"] == "done" and done["result"] == {"run_id": a}, done
    assert seen == [folder.name]
    got = client.get(f"/api/projects/{pid}/runs/{a}/sensitivity")
    assert got.status_code == 200, got.text
    assert got.json()["schema_version"] == "sensitivity.v1"
    assert got.json()["run_id"] == a
    listed = [r["run_id"] for r in client.get(f"/api/projects/{pid}/runs").json()]
    assert "analyses" not in listed  # the record folder is never a run


def test_the_sensitivity_child_reports_the_engines_refusal(
    client: TestClient, settings: Settings, run_project: str
) -> None:
    """The real supervised child: a 1.x run ends failed sensitivity_failed with the
    engine's own reason (the route never queues one; this calls it directly)."""
    from b2p_api import runs as api_runs

    pid = run_project
    a = run_done(client, pid, seed=23)
    folder = run_folder(settings, pid, a)
    runner = client.app.state.runner  # type: ignore[attr-defined]
    job = runner.submit(
        "sensitivity", pid,
        functools.partial(api_runs._sensitivity_work, s=settings, folder=folder),
    )  # fmt: skip
    done = _wait(client, job.id)
    assert done["state"] == "failed", done
    assert done["error"]["code"] == "sensitivity_failed"
    assert "2.x" in done["error"]["reason"]


def _record(run_id: str, run_hash: str) -> dict[str, Any]:
    from b2p import sensitivity

    a, sha = sensitivity.load_addendum(sensitivity.ADDENDUM)
    return sensitivity.SensitivityRecord.model_validate({
        "schema_version": "sensitivity.v1", "analysis": "sobol_saltelli_jansen@1.0.0",
        "run_id": run_id, "run_hash": run_hash, "addendum_sha256": sha, "beta": 0.0,
        "seed": a.seed, "replicates": 8, "points": 512, "model_runs": 512 * 8 * 9,
        "groups": [g.model_dump() for g in a.groups],
        "left_out": [x.model_dump() for x in a.left_out],
        "labels": [sensitivity.BETA0_LABEL], "outputs": [], "code_id": "c" * 64,
        "wall_s": 0.0,
    }).model_dump(mode="json")  # fmt: skip


def test_the_child_imports_the_engine_of_the_apis_own_tree(
    client: TestClient, settings: Settings, run_project: str, tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:  # fmt: skip
    """The child runs python -I (PYTHONPATH ignored), so in a worktree or a checker
    copy it could import another tree's b2p; the API passes its own engine folder.
    A planted engine in that folder proves the child imports it."""
    from b2p_api import runs as api_runs

    fake = tmp_path / "engine" / "b2p"
    fake.mkdir(parents=True)
    (fake / "__init__.py").write_text("", encoding="utf-8")
    (fake / "public.py").write_text(
        "def run_sensitivity(run, data):\n"
        "    raise ValueError('planted engine of the API tree')\n",
        encoding="utf-8",
    )
    monkeypatch.setattr(api_runs, "engine_root", lambda: tmp_path / "engine")
    pid = run_project
    a = run_done(client, pid, seed=24)
    folder = _as_2x(settings, pid, a)
    runner = client.app.state.runner  # type: ignore[attr-defined]
    job = runner.submit(
        "sensitivity", pid,
        functools.partial(api_runs._sensitivity_work, s=settings, folder=folder),
    )  # fmt: skip
    done = _wait(client, job.id)
    assert done["state"] == "failed", done
    assert "planted engine of the api tree" in done["error"]["reason"].lower()


def test_a_published_runs_job_says_to_publish_again(
    client: TestClient, settings: Settings, run_project: str,
    monkeypatch: pytest.MonkeyPatch,
) -> None:  # fmt: skip
    """Lead condition (2026-11-22, F7 analyses): the job lists its analysis in the
    run's manifest; when the run is the project's published run, its result says the
    site does not show the new analysis until the run is published again."""
    from b2p import sensitivity
    from b2p_api import runs as api_runs

    pid = run_project
    a = run_done(client, pid, seed=25)
    _as_2x(settings, pid, a)
    pub = client.post(f"/api/projects/{pid}/runs/{a}/publish")
    assert pub.status_code == 200, pub.text

    def fake(ctx: Any, s: Any, run: Path) -> str:
        m = load_run_manifest(run / "manifest.json")
        path = sensitivity.record_path(run)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(_record(run.name, str(m.run_hash))), "utf-8")
        return path.name

    monkeypatch.setattr(api_runs, "sensitivity_child", fake)
    job = client.post(f"/api/projects/{pid}/runs/{a}/sensitivity")
    assert job.status_code == 202, job.text
    done = _wait(client, job.json()["id"])
    assert done["state"] == "done", done
    assert done["result"] == {"run_id": a, "notice": api_runs.REPUBLISH}, done
