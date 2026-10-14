"""Shared fixtures for the API tests: a temp workspace with its own settings, a client.

Session 08 made it. The settings never point at the repo .env, the model variables are
removed, and the engine folder variables are set through monkeypatch, so they are
restored after each test.
"""

from collections.abc import Iterator
from pathlib import Path

import pytest
from b2p_api.app import SAMPLE_LABEL, Settings, create_app
from fastapi.testclient import TestClient

LLM_VARS = ("B2P_LLM_BASE_URL", "B2P_LLM_API_KEY", "B2P_LLM_MODEL")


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
