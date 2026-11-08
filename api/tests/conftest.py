"""Shared fixtures for the API tests: a temp workspace with its own settings, a client.

Session 08 made it. The settings never point at the repo .env, the model variables are
removed, and the engine folder variables are set through monkeypatch, so they are
restored after each test. The synthetic parcel store is built once per session and is
only read; run_project gives a project with a committed rules version 1.0.0. Session
V03 gave the fake layer a source URL, which every data.lock row needs. Session V08
made every API test refuse fork (ARCH-16): children start only with posix_spawn.
"""

import _posixsubprocess
import json
import os
import shutil
import subprocess
import time
from collections.abc import Callable, Iterator
from pathlib import Path
from typing import Any

import pytest
from b2p_api.app import REPO, SAMPLE_LABEL, Settings, create_app
from class_baseline import write_class_baseline
from fastapi.testclient import TestClient
from synth_store import build_sample, write_illustrative_assumptions

LLM_VARS = ("B2P_LLM_BASE_URL", "B2P_LLM_API_KEY", "B2P_LLM_MODEL")
# Three repo layers copied by layers_copy: connected, partial and proposed ones.
REPO_LAYERS = ("counties-census", "zoning-verified", "property-insurance")
FAKE_LAYER = "fake-points"
FAKE_MANIFEST = """\
# A fake layer for the API tests; its fetch.py writes three rows locally.
id: fake-points
name: Fake points for tests
source_url: https://example.org/fake-points
license: Public Domain
fetch_command: b2p data fetch fake-points
join_key: parcel_id
fields: [parcel_id, value]
consumer_steps: [map, eligibility]
refresh_cadence: never
status: stale
coverage: none
snapshot: null
known_limits: [Synthetic rows made by the API tests.]
"""
FAKE_FETCH = """\
# The fetch of the fake test layer: three rows per county, written locally.
import datetime as dt

import pyarrow as pa
import pyarrow.parquet as pq
from b2p.download import snapshot_of


def fetch(out_dir, counties=None):
    for county in counties or [11]:
        part = out_dir / f"co_no={county}" / "part.parquet"
        part.parent.mkdir(parents=True)
        rows = {"parcel_id": ["a", "b", "c"], "co_no": [county] * 3, "value": [1, 2, 3]}
        pq.write_table(pa.table(rows), part)
    return snapshot_of(out_dir, dt.date(2026, 10, 1))
"""


def _no_fork(*args: object, **kwargs: object) -> None:
    raise AssertionError("a child process was started with fork (ARCH-16)")


@pytest.fixture(autouse=True)
def no_fork(monkeypatch: pytest.MonkeyPatch) -> None:
    """Session V08 (ARCH-16): fork after DuckDB or pyarrow threads start can crash the
    child on macOS, so every API test fails if anything forks (os.fork, or the fork
    path of subprocess); posix_spawn, also subprocess's own, stays allowed."""
    monkeypatch.setattr(os, "fork", _no_fork)
    monkeypatch.setattr(_posixsubprocess, "fork_exec", _no_fork)
    monkeypatch.setattr(subprocess, "_fork_exec", _no_fork)


@pytest.fixture
def settings(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Settings:
    """Build Settings for an empty temp workspace whose data is synthetic."""
    workspace = tmp_path / "workspace"
    data = tmp_path / "data"
    layers = tmp_path / "layers"
    for folder in (workspace, data / "test-inputs", layers):
        folder.mkdir(parents=True)
    for name in LLM_VARS:
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("B2P_DATA_DIR", str(data))
    monkeypatch.setenv("B2P_LAYERS_DIR", str(layers))
    # V12 (team lead 2026-11-07): the run child reads a zoning-rules layer table from
    # B2P_LAYERS_DIR, so the synthetic sample gets the fixture class values (never
    # real) instead of the Alachua jurisdiction table it lies outside of.
    zoning = layers / "zoning-rules"
    zoning.mkdir()
    for name in ("manifest.yaml", "fetch.py"):
        shutil.copy2(REPO / "layers" / "zoning-rules" / name, zoning / name)
    write_class_baseline(zoning / "baseline-zoning.yaml")
    return Settings(
        workspace=workspace,
        sample=True,
        data_dir=data,
        layers_dir=layers,
        assumptions=data / "test-inputs" / "illustrative.yaml",
        origins=("http://localhost:5173",),
        env_file=tmp_path / "no-such.env",
        counties=(11,),
        label=SAMPLE_LABEL,
        statute_cache=data / "statutes",
        recordings_dir=tmp_path / "recordings",
        summary_recordings_dir=tmp_path / "summaries",
    )


@pytest.fixture
def client(settings: Settings) -> Iterator[TestClient]:
    """Yield a client whose app ran its lifespan, sending the app client header."""
    app = create_app(settings)
    with TestClient(
        app, base_url="http://127.0.0.1", headers={"X-B2P-Client": "app"}
    ) as test_client:
        yield test_client


@pytest.fixture
def layers_copy(settings: Settings) -> Path:
    """Fill settings.layers_dir with three repo manifests and the fake-points layer.

    Only manifest.yaml files are copied from the repo (no fetch.py, so nothing real can
    be fetched); the index lists the four layers in that order.
    """
    layers = settings.layers_dir
    lines = ["# Test layer index.", "layers:"]
    for layer_id in REPO_LAYERS:
        (layers / layer_id).mkdir()
        shutil.copyfile(
            REPO / "layers" / layer_id / "manifest.yaml",
            layers / layer_id / "manifest.yaml",
        )
    fake = layers / FAKE_LAYER
    fake.mkdir()
    (fake / "manifest.yaml").write_text(FAKE_MANIFEST, encoding="utf-8")
    (fake / "fetch.py").write_text(FAKE_FETCH, encoding="utf-8")
    from b2p.manifests import load_layer

    for layer_id in (*REPO_LAYERS, FAKE_LAYER):
        m = load_layer(layers / layer_id / "manifest.yaml")
        steps = ", ".join(m.consumer_steps)
        lines += [
            f"  - id: {m.id}",
            f"    name: {json.dumps(m.name)}",
            f"    consumer_steps: [{steps}]",
        ]
    (layers / "index.yaml").write_text("\n".join(lines) + "\n", encoding="utf-8")
    return layers


ADU_BILL = REPO / "engine/tests/fixtures/compiler/bills/synthetic-adu.txt"
REVIEWER = "Reviewer One"


@pytest.fixture(scope="session")
def sample_store(tmp_path_factory: pytest.TempPathFactory) -> Path:
    """Build the synthetic parcel store once (counties 11 and 12); tests only read it.

    The illustrative assumption set is written to data/test-inputs/illustrative.yaml.
    """
    data = tmp_path_factory.mktemp("sample") / "data"
    build_sample(data)
    (data / "test-inputs").mkdir()
    write_illustrative_assumptions(data / "test-inputs" / "illustrative.yaml")
    return data


def wait_job(client: TestClient, job_id: str, timeout_s: float = 60) -> dict[str, Any]:
    """Poll a job until it is done or failed and return its record."""
    end = time.monotonic() + timeout_s
    while True:
        job: dict[str, Any] = client.get(f"/api/jobs/{job_id}").json()
        if job["state"] in ("done", "failed", "cancelled"):
            return job
        assert time.monotonic() < end, f"job {job_id} did not end: {job}"
        time.sleep(0.01)


def make_run_project(client: TestClient) -> str:
    """Create a project, compile the synthetic ADU bill with the fake provider, approve
    every rule but the last, reject the last with a reason and commit 1.0.0."""
    pid = str(client.post("/api/projects", json={"title": "Runs"}).json()["id"])
    files = {"file": ("adu.txt", ADU_BILL.read_bytes(), "text/plain")}
    assert client.post(f"/api/projects/{pid}/bill", files=files).status_code == 201
    job = client.post(f"/api/projects/{pid}/compile", json={}).json()
    assert wait_job(client, job["id"])["state"] == "done"
    rules = client.get(f"/api/projects/{pid}/draft").json()["rules_file"]["rules"]
    for n, rule in enumerate(rules):
        base = client.get(f"/api/projects/{pid}/draft").json()["hash"]
        last = n == len(rules) - 1
        body = {"action": "reject" if last else "approve", "base_hash": base}
        body |= {"reviewer": REVIEWER} | ({"reason": "not in scope"} if last else {})
        response = client.patch(
            f"/api/projects/{pid}/draft/rules/{rule['id']}", json=body
        )
        assert response.status_code == 200, response.text
    base = client.get(f"/api/projects/{pid}/draft").json()["hash"]
    body = {
        "version": "1.0.0",
        "note": "first",
        "reviewer": REVIEWER,
        "base_hash": base,
    }
    response = client.post(f"/api/projects/{pid}/rules/commit", json=body)
    assert response.status_code == 201, response.text
    return pid


@pytest.fixture
def project_maker() -> Callable[[TestClient], str]:
    """make_run_project, for tests that build their own client (test modules cannot
    import this conftest by name, since the engine's conftest shares it)."""
    return make_run_project


@pytest.fixture
def job_waiter() -> Callable[..., dict[str, Any]]:
    """wait_job, for test modules."""
    return wait_job


@pytest.fixture
def run_project(client: TestClient) -> str:
    """A project whose synthetic ADU rules are reviewed and committed as 1.0.0."""
    return make_run_project(client)
