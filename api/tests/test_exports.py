"""Tests for the export placeholder, the evidence routes and the calibrate job.

Session 08 made them. Runs use the session's synthetic parcel store with the
illustrative assumptions inside its data folder (calibration refuses an assumption set
outside the repo and data roots); a few tests hand-edit a run folder to reach the
engine's refusals.
"""

import dataclasses
import json
import os
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest
from b2p.assumptions import load_assumptions
from b2p.compiler.evaluation import ARTIFACT
from b2p.evidence import EVIDENCE, load_evidence, priors_payload
from b2p.runnames import DEFAULT_SCENARIOS
from b2p_api import exports, store
from b2p_api.app import RECORDINGS, SAMPLE_LABEL, Settings
from fastapi.testclient import TestClient

Waiter = Callable[..., dict[str, Any]]
RUN = {"benchmarks": list(DEFAULT_SCENARIOS), "draws": 16, "seed": 3}
KINDS = ("docx", "pdf", "csv", "zip")


@pytest.fixture
def settings(
    settings: Settings, sample_store: Path, monkeypatch: pytest.MonkeyPatch
) -> Settings:
    """The conftest settings on the sample store and its illustrative assumptions."""
    monkeypatch.setenv("B2P_DATA_DIR", str(sample_store))
    return dataclasses.replace(
        settings,
        data_dir=sample_store,
        assumptions=sample_store / "test-inputs" / "illustrative.yaml",
        recordings_dir=RECORDINGS,
    )


@pytest.fixture(autouse=True)
def _helpers(
    layers_copy: Path,
    project_maker: Callable[[TestClient], str],
    job_waiter: Waiter,
) -> None:
    """Fill the temp layers folder and bind the conftest helpers for this module."""
    global make_run_project, wait_job
    make_run_project, wait_job = project_maker, job_waiter


make_run_project: Callable[[TestClient], str]
wait_job: Waiter


def run_done(client: TestClient, pid: str) -> str:
    response = client.post(f"/api/projects/{pid}/runs", json=RUN)
    assert response.status_code == 202, response.text
    job = wait_job(client, response.json()["id"])
    assert job["state"] == "done", job
    return str(job["result"]["run_id"])


def run_folder(s: Settings, pid: str, run_id: str) -> Path:
    return store.project_dir(s, pid) / "runs" / run_id


def refused(response: Any, status: int, code: str) -> dict[str, Any]:
    assert response.status_code == status, response.text
    body: dict[str, Any] = response.json()
    assert body["code"] == code, body
    return body


def calibrate(client: TestClient, pid: str, run_id: str) -> dict[str, Any]:
    response = client.post(f"/api/projects/{pid}/runs/{run_id}/calibrate")
    assert response.status_code == 202, response.text
    job: dict[str, Any] = response.json()
    assert (job["kind"], job["project_id"]) == ("calibrate", pid)
    return wait_job(client, job["id"])


def test_every_export_kind_answers_not_available_until_session_12(
    client: TestClient, run_project: str
) -> None:
    run_id = run_done(client, run_project)
    for kind in KINDS:
        response = client.get(
            f"/api/projects/{run_project}/runs/{run_id}/exports/{kind}"
        )
        body = refused(response, 501, "not_available")
        assert body["reason"] == exports.NOT_AVAILABLE
        assert "b2p publish" in body["reason"]
        assert not response.headers["content-type"].startswith(
            "application/octet-stream"
        )


def test_an_unknown_export_kind_gives_bad_request(
    client: TestClient, run_project: str
) -> None:
    run_id = run_done(client, run_project)
    base = f"/api/projects/{run_project}/runs/{run_id}/exports"
    refused(client.get(f"{base}/xlsx"), 422, "bad_request")
    for hostile in ("..%2F..%2Fetc%2Fpasswd", "../../etc/passwd"):
        response = client.get(f"{base}/{hostile}")
        assert response.status_code in (404, 422), response.text
        assert response.json()["code"] in ("not_found", "bad_request")
        assert "root:" not in response.text


def test_evidence_returns_the_library_and_the_priors(
    client: TestClient, settings: Settings
) -> None:
    response = client.get("/api/evidence")
    assert response.status_code == 200, response.text
    body = response.json()
    lib = load_evidence(EVIDENCE)
    assert body["library"] == lib.model_dump(mode="json")
    priors = priors_payload(lib, load_assumptions(settings.assumptions))
    assert body["priors"] == json.loads(json.dumps(priors))


def test_evidence_is_read_again_when_the_studies_file_changes(
    client: TestClient, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    copy = tmp_path / "studies.yaml"
    text = EVIDENCE.read_text(encoding="utf-8")
    copy.write_text(text, encoding="utf-8")
    monkeypatch.setattr(exports, "EVIDENCE", copy)
    first = client.get("/api/evidence").json()["library"]["version"]
    changed = text.replace(f"version: {first}", "version: 99.0.0", 1)
    assert changed != text
    copy.write_text(changed, encoding="utf-8")
    os.utime(copy, ns=(1, copy.stat().st_mtime_ns + 10**9))
    assert client.get("/api/evidence").json()["library"]["version"] == "99.0.0"


def test_evidence_without_the_assumption_set_is_refused_with_a_plain_reason(
    client: TestClient, settings: Settings, tmp_path: Path
) -> None:
    client.app.state.settings = dataclasses.replace(  # type: ignore[attr-defined]
        settings, assumptions=tmp_path / "missing.yaml"
    )
    body = refused(client.get("/api/evidence"), 409, "no_assumptions")
    assert body["reason"] == "The assumption set file is missing."


def test_compiler_accuracy_is_served_from_the_evidence_file(
    client: TestClient,
) -> None:
    response = client.get("/api/evidence/compiler-accuracy")
    assert response.status_code == 200, response.text
    assert response.json() == json.loads(ARTIFACT.read_text(encoding="utf-8"))


def test_a_stale_compiler_accuracy_file_is_refused_and_shows_no_numbers(
    client: TestClient, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    body = json.loads(ARTIFACT.read_text(encoding="utf-8"))
    body["prompt_version"] = "extract-v0"
    stale = tmp_path / "compiler-accuracy.json"
    stale.write_text(json.dumps(body), encoding="utf-8")
    monkeypatch.setattr(exports, "COMPILER_ACCURACY", stale)
    refusal = refused(
        client.get("/api/evidence/compiler-accuracy"), 409, "compiler_accuracy_stale"
    )
    assert "stale" in refusal["reason"]
    assert "totals" not in refusal["reason"]


def test_calibrating_a_sample_run_ends_done_and_the_calibration_can_be_read(
    client: TestClient, run_project: str, settings: Settings
) -> None:
    run_id = run_done(client, run_project)
    job = calibrate(client, run_project, run_id)
    assert job["state"] == "done", job
    assert job["result"]["run_id"] == run_id
    assert job["result"]["label"] == SAMPLE_LABEL
    response = client.get(f"/api/projects/{run_project}/runs/{run_id}/calibration")
    assert response.status_code == 200, response.text
    body = response.json()
    on_disk = json.loads(
        (run_folder(settings, run_project, run_id) / "calibration.json").read_text(
            encoding="utf-8"
        )
    )
    assert body["run_id"] == run_id
    assert body["priors"] == on_disk["priors"]
    assert body["label"] == SAMPLE_LABEL, "synthetic results never read Alachua"
    assert body["backtest"]["label"] == SAMPLE_LABEL
    assert body["proxy_accuracy"]["label"] == SAMPLE_LABEL
    assert on_disk["label"] == "Alachua sample", "the engine file is not changed"


def test_calibration_of_an_uncalibrated_run_gives_not_calibrated(
    client: TestClient, run_project: str
) -> None:
    run_id = run_done(client, run_project)
    response = client.get(f"/api/projects/{run_project}/runs/{run_id}/calibration")
    body = refused(response, 404, "not_calibrated")
    assert body["reason"] == "This run has not been calibrated yet."


def test_a_calibrate_refusal_ends_the_job_failed_with_the_engine_reason(
    client: TestClient, run_project: str, settings: Settings
) -> None:
    run_id = run_done(client, run_project)
    counties = run_folder(settings, run_project, run_id) / "counties.json"
    counties.write_text("[]\n", encoding="utf-8")
    job = calibrate(client, run_project, run_id)
    assert job["state"] == "failed", job
    assert job["error"]["code"] == "calibrate_refused"
    assert f"changed since run {run_id}" in job["error"]["reason"]
    assert not (counties.parent / "calibration.json").exists()


def test_a_symlinked_calibration_file_is_refused(
    client: TestClient, run_project: str, settings: Settings, tmp_path: Path
) -> None:
    run_id = run_done(client, run_project)
    outside = tmp_path / "outside.json"
    outside.write_text(json.dumps({"run_id": run_id, "secret": 1}), encoding="utf-8")
    link = run_folder(settings, run_project, run_id) / "calibration.json"
    link.symlink_to(outside)
    response = client.get(f"/api/projects/{run_project}/runs/{run_id}/calibration")
    body = refused(response, 409, "calibration_unreadable")
    assert "secret" not in response.text
    assert body["reason"]


def test_calibrating_a_run_that_does_not_exist_is_refused_before_queueing(
    client: TestClient, run_project: str
) -> None:
    run_id = "20260101T000000000000Z-0123abcd"
    response = client.post(f"/api/projects/{run_project}/runs/{run_id}/calibrate")
    refused(response, 404, "no_run")
    jobs = client.get("/api/jobs", params={"project_id": run_project}).json()
    assert all(j["kind"] != "calibrate" for j in jobs)


def test_calibrating_a_folder_without_simulation_results_is_refused_plainly(
    client: TestClient, run_project: str, settings: Settings
) -> None:
    run_id = run_done(client, run_project)
    (run_folder(settings, run_project, run_id) / "counties.json").unlink()
    job = calibrate(client, run_project, run_id)
    assert job["state"] == "failed", job
    assert job["error"]["code"] == "calibrate_refused"
    assert "has no counties.json" in job["error"]["reason"]


def test_the_methods_route_lists_the_equations_and_every_registered_method(
    client: Any,
) -> None:
    """Team lead live check 2026-11-23: the Methods tab was empty; GET /api/methods
    serves the engine's catalogue (equations and the method registry with sources)."""
    from b2p.public import method_catalog

    body = client.get("/api/methods").json()
    assert body == method_catalog()
    # live test 2026-11-30 BUG-28: the plain fields reach the page
    assert all(e["source_lines"] and "refs" in e for e in body["equations"])
    assert all("notes" in m and "refs" in m for m in body["methods"])
    assert any(m["default"] and m["slot"] == "option_rule" for m in body["methods"])
