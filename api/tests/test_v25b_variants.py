"""Tests of the variant job route and the delta Figure route (AMENDMENT-A1 A1-4,
AMENDMENT-A2 A2-M5, session V25b WP2). A variant runs as a job in the supervised run
child next to its parent, on one axis (layers or methods); the delta route returns
the engine's delta Figure of a variant against its parent. Session V25b made them
(test first) on the synthetic sample store and a temp copy of the layer manifests;
every number is synthetic, never real."""

import dataclasses
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest
from b2p.runnames import DEFAULT_SCENARIOS
from b2p_api import store
from b2p_api.app import RECORDINGS, Settings
from fastapi.testclient import TestClient
from synth_store import write_illustrative_assumptions

RUN = {"benchmarks": list(DEFAULT_SCENARIOS), "draws": 16, "seed": 3}
Waiter = Callable[..., dict[str, Any]]


@pytest.fixture
def settings(
    settings: Settings, sample_store: Path, tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch, layers_copy: Path,
) -> Settings:  # fmt: skip
    """The conftest settings on the sample store; layers_copy fills the temp layers
    folder with copies of three repo manifests (never the repo's own layers/)."""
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


@pytest.fixture
def parent(
    client: TestClient, project_maker: Callable[[TestClient], str], job_waiter: Waiter
) -> tuple[str, str]:
    pid = project_maker(client)
    job = client.post(f"/api/projects/{pid}/runs", json=RUN).json()
    done = job_waiter(client, job["id"])
    assert done["state"] == "done", done
    return pid, str(done["result"]["run_id"])


def _variant(
    client: TestClient, waiter: Waiter, pid: str, run_id: str, body: dict[str, str]
) -> dict[str, Any]:
    response = client.post(f"/api/projects/{pid}/runs/{run_id}/variants", json=body)
    assert response.status_code == 202, response.text
    return waiter(client, response.json()["id"], timeout_s=120)


def test_a_layer_variant_job_runs_next_to_its_parent_and_is_listed(
    client: TestClient, settings: Settings, parent: tuple[str, str],
    job_waiter: Waiter,
) -> None:  # fmt: skip
    pid, run_id = parent
    done = _variant(client, job_waiter, pid, run_id, {"layers": "-zoning-verified"})
    assert done["state"] == "done", done
    got = done["result"]
    assert got["parent_run_id"] == run_id and got["variant_kind"] == "layers"
    vid = got["run_id"]
    assert vid != run_id
    assert (store.project_dir(settings, pid) / "runs" / vid / "manifest.json").is_file()
    listed = {r["run_id"] for r in client.get(f"/api/projects/{pid}/runs").json()}
    assert {run_id, vid} <= listed


def test_the_delta_route_returns_the_engine_delta_figure(
    client: TestClient, settings: Settings, parent: tuple[str, str],
    job_waiter: Waiter,
) -> None:  # fmt: skip
    from b2p.public import variant_delta

    pid, run_id = parent
    done = _variant(client, job_waiter, pid, run_id, {"layers": "-zoning-verified"})
    vid = done["result"]["run_id"]
    response = client.get(f"/api/projects/{pid}/runs/{vid}/delta")
    assert response.status_code == 200, response.text
    fig = response.json()
    folder = store.project_dir(settings, pid) / "runs" / vid
    assert fig == variant_delta(folder).model_dump(mode="json")
    assert fig["variant_kind"] == "layers" and fig["parent"] == run_id
    assert fig["label"] == "data sensitivity of the bill's change, not a policy " \
        "effect; fit held at the parent's data"  # fmt: skip
    assert fig["rows"]


def test_the_delta_of_a_run_that_is_not_a_variant_is_refused(
    client: TestClient, parent: tuple[str, str]
) -> None:
    pid, run_id = parent
    response = client.get(f"/api/projects/{pid}/runs/{run_id}/delta")
    assert response.status_code == 409, response.text
    assert response.json()["code"] == "not_a_variant"


@pytest.mark.parametrize(
    "body",
    [{}, {"layers": "-zoning-verified", "method": "demand_ceiling=none"}],
)
def test_a_variant_needs_exactly_one_axis(
    client: TestClient, parent: tuple[str, str], body: dict[str, str]
) -> None:
    pid, run_id = parent
    response = client.post(f"/api/projects/{pid}/runs/{run_id}/variants", json=body)
    assert response.status_code == 422, response.text


@pytest.mark.parametrize(
    ("body", "words"),
    [
        ({"layers": "-counties-census"}, "no fallback"),
        ({"method": "demand_ceiling=none"}, "2.x"),
    ],
)
def test_an_engine_refusal_fails_the_job_with_its_reason(
    client: TestClient, settings: Settings, parent: tuple[str, str],
    job_waiter: Waiter, body: dict[str, str], words: str,
) -> None:  # fmt: skip
    pid, run_id = parent
    runs_dir = store.project_dir(settings, pid) / "runs"
    before = sorted(p.name for p in runs_dir.iterdir())
    done = _variant(client, job_waiter, pid, run_id, body)
    assert done["state"] == "failed", done
    assert done["error"]["code"] == "variant_refused"
    assert words in done["error"]["reason"]
    after = sorted(p.name for p in runs_dir.iterdir())
    assert [n for n in after if len(n) == 64] == [n for n in before if len(n) == 64]


def test_a_variant_of_an_unknown_run_is_404(
    client: TestClient, parent: tuple[str, str]
) -> None:
    pid, _ = parent
    response = client.post(
        f"/api/projects/{pid}/runs/{'0' * 64}/variants",
        json={"layers": "-zoning-verified"},
    )
    assert response.status_code == 404, response.text
