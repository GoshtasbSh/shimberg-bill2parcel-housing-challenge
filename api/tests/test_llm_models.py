"""Tests for the live model list the Settings AI roles pick from (step 6 of the
extraction proof plan, 2026-11-24).

GET /llm/models?host=<id> asks the allowlisted host's /v1/models: NaviGator with the
env file's key, any other host only with the request's X-B2P-LLM-Key header. Models
with a measured reader score come first, best first; the key never appears in the
response. Written first by the lead.
"""

import json
import threading
from collections.abc import Iterator
from http.server import BaseHTTPRequestHandler, HTTPServer
from typing import Any

import pytest
from b2p_api import projects
from fastapi.testclient import TestClient
from tests.test_compile import NAVIGATOR_URL, SENTINEL, Loopback

IDS = ["gemma-4-31b-it", "gpt-oss-120b", "llama-3.3-70b-instruct", "whisper-large-v3"]


@pytest.fixture
def models_host(monkeypatch: pytest.MonkeyPatch) -> Iterator[list[dict[str, Any]]]:
    seen: list[dict[str, Any]] = []

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self) -> None:
            seen.append({"path": self.path, "auth": self.headers.get("Authorization")})
            payload = json.dumps({"data": [{"id": i} for i in IDS]})
            self.send_response(200)
            self.send_header("Content-Length", str(len(payload)))
            self.end_headers()
            self.wfile.write(payload.encode())

        def log_message(self, format: str, *args: object) -> None:
            return

    server = HTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    monkeypatch.setattr(projects, "PROVIDER_HANDLERS", (Loopback(server.server_port),))
    yield seen
    server.shutdown()
    server.server_close()


@pytest.fixture
def env_model(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("B2P_LLM_BASE_URL", NAVIGATOR_URL)
    monkeypatch.setenv("B2P_LLM_API_KEY", SENTINEL)
    monkeypatch.setenv("B2P_LLM_MODEL", "gemma-4-31b-it")


def test_navigator_models_use_the_env_key_and_rank_measured_first(
    client: TestClient, models_host: list[dict[str, Any]], env_model: None
) -> None:
    response = client.get("/api/llm/models", params={"host": "navigator"})
    assert response.status_code == 200, response.text
    body = response.json()
    assert models_host[0]["path"] == "/v1/models"
    assert models_host[0]["auth"] == f"Bearer {SENTINEL}"
    assert SENTINEL not in response.text
    ids = [m["id"] for m in body["models"]]
    assert sorted(ids) == sorted(IDS)
    measured = [m for m in body["models"] if m["score"] is not None]
    assert ids[: len(measured)] == [m["id"] for m in measured]


def test_another_host_needs_the_request_key(
    client: TestClient, models_host: list[dict[str, Any]], env_model: None
) -> None:
    refused = client.get("/api/llm/models", params={"host": "anthropic"})
    assert refused.status_code == 409
    assert refused.json()["code"] == "no_key"
    key = "sk-test-user-key-0000000000"
    ok = client.get(
        "/api/llm/models",
        params={"host": "anthropic"},
        headers={"X-B2P-LLM-Key": key},
    )
    assert ok.status_code == 200, ok.text
    assert models_host[-1]["auth"] == f"Bearer {key}"
    assert key not in ok.text


def test_an_unknown_host_is_refused(client: TestClient) -> None:
    response = client.get("/api/llm/models", params={"host": "example"})
    assert response.status_code == 404
