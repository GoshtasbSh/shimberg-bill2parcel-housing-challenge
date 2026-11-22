"""Tests of the statewide amendment-job route (B10b, ARCH-16, ARCH-24 (f), A3).
Session V25 WP3 wrote them before the code: on a machine that holds fewer than every
county of the state the route refuses with the missing counties and queues nothing;
on the statewide server it queues one run of the project's committed rules over every
county; on an exposed bind it answers 403 (test_exposure.py).
"""

import dataclasses
import time
from pathlib import Path
from typing import Any

import pytest
from b2p.public import COUNTY_FIPS
from b2p.runnames import DEFAULT_SCENARIOS
from b2p_api import runs
from b2p_api.app import RECORDINGS, Settings, create_app
from fastapi.testclient import TestClient
from synth_store import write_illustrative_assumptions

ROUTE = "/api/projects/{}/amendments/statewide"
BODY = {"benchmarks": list(DEFAULT_SCENARIOS), "draws": 16, "seed": 3}


@pytest.fixture
def settings(
    settings: Settings,
    sample_store: Path,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> Settings:
    """The conftest settings on the sample store, as in test_runs.py."""
    folder = tmp_path / "assumptions"
    folder.mkdir()
    assumptions = write_illustrative_assumptions(folder / "illustrative.yaml")
    monkeypatch.setenv("B2P_DATA_DIR", str(sample_store))
    return dataclasses.replace(
        settings,
        data_dir=sample_store,
        assumptions=assumptions,
        recordings_dir=RECORDINGS,
    )


@pytest.fixture(autouse=True)
def _layers(layers_copy: Path) -> None:
    """Fill the temp layers folder (a run checks its layer snapshots)."""


def _jobs(client: TestClient) -> list[dict[str, Any]]:
    jobs: list[dict[str, Any]] = client.get("/api/jobs").json()
    return jobs


def test_a_statewide_job_is_refused_on_an_alachua_only_machine(
    client: TestClient, run_project: str
) -> None:
    before = len(_jobs(client))
    r = client.post(ROUTE.format(run_project), json=BODY)
    assert r.status_code == 409, r.text
    body = r.json()
    assert body["code"] == "statewide_not_here"
    missing = {int(c) for c in body["items"]}
    assert missing == set(COUNTY_FIPS) - {11}
    assert len(_jobs(client)) == before, "nothing is queued"


def test_a_statewide_job_names_no_counties(
    client: TestClient, run_project: str
) -> None:
    r = client.post(ROUTE.format(run_project), json={**BODY, "counties": [11]})
    assert r.status_code == 422, r.text


def test_a_statewide_job_on_the_statewide_server_runs_every_county(
    settings: Settings,
    project_maker: Any,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    seen: dict[str, Any] = {}

    def work(
        ctx: Any, s: Settings, project_id: str, req: Any, record: Any
    ) -> dict[str, str]:
        seen["counties"] = req.counties
        return {"run_id": "planted", "rules_version": record.version, "rules_hash": ""}

    monkeypatch.setattr(runs, "_run_work", work)
    monkeypatch.setattr(runs, "blocking_reasons", lambda *a: [])
    every = tuple(sorted(COUNTY_FIPS))
    wide = dataclasses.replace(settings, counties=every)
    with TestClient(
        create_app(wide), base_url="http://127.0.0.1", headers={"X-B2P-Client": "app"}
    ) as c:
        r = c.post(ROUTE.format(project_maker(c)), json=BODY)
        assert r.status_code == 202, r.text
        job = r.json()
        assert job["kind"] == "run"
        for _ in range(200):
            state = c.get(f"/api/jobs/{job['id']}").json()["state"]
            if state in ("done", "failed"):
                break
            time.sleep(0.05)
        assert state == "done"
    assert seen["counties"] == list(every)
