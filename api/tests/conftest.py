"""Shared fixtures for the API tests: a temp workspace with its own settings, a client.

Session 08 made it. The settings never point at the repo .env, the model variables are
removed, and the engine folder variables are set through monkeypatch, so they are
restored after each test.
"""

import json
import shutil
from collections.abc import Iterator
from pathlib import Path

import pytest
from b2p_api.app import REPO, SAMPLE_LABEL, Settings, create_app
from fastapi.testclient import TestClient

LLM_VARS = ("B2P_LLM_BASE_URL", "B2P_LLM_API_KEY", "B2P_LLM_MODEL")
# Three repo layers copied by layers_copy: connected, partial and proposed ones.
REPO_LAYERS = ("counties-census", "zoning-verified", "property-insurance")
FAKE_LAYER = "fake-points"
FAKE_MANIFEST = """\
# A fake layer for the API tests; its fetch.py writes three rows locally.
id: fake-points
name: Fake points for tests
source_url: null
license: public domain (synthetic test data)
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
