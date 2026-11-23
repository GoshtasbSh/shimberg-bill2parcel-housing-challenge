"""A1-2 key audit (lead, 2026-11-23): a user's model key planted in the key header and
in what the upstream host sends back never reaches a response, a log record, the
workspace (job records, compile logs, drafts, run folders) or a recording.

Session V20-keyrule made these tests. The key "sk-test-not-real" is a fake value with
the minimum length (16, MIN_KEY_CHARS); the upstream is a stub on 127.0.0.1.
"""

import http.client
import json
import logging
import threading
import time
import urllib.request
from collections.abc import Iterator
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from typing import Any

import pytest
from b2p_api import projects
from b2p_api.app import KEY_HEADER, RECORDINGS, Settings
from fastapi.testclient import TestClient

KEY = "sk-test-not-real"
OPENAI = {"provider": {"base_url": "https://api.openai.com/v1", "model": "m"}}
ANTHROPIC = {"provider": {"base_url": "https://api.anthropic.com/v1", "model": "m"}}

BILLS = Path(__file__).resolve().parents[2] / "engine/tests/fixtures/compiler/bills"
# The synthetic ADU bill with a changed title (as test_key_handling): its sha matches
# no fixture, so the chosen provider (the stub) is really called.
OTHER = (
    (BILLS / "synthetic-adu.txt")
    .read_bytes()
    .replace(b"SYNTHETIC TEST BILL", b"SYNTHETIC KEY RULE BILL", 1)
)


class Loopback(urllib.request.HTTPSHandler):
    """Send the provider's https call to a plain http stub on 127.0.0.1 (tests)."""

    def __init__(self, port: int) -> None:
        super().__init__()
        self.port = port

    def https_open(self, req: urllib.request.Request) -> http.client.HTTPResponse:
        def connect(host: str, **options: Any) -> http.client.HTTPConnection:
            return http.client.HTTPConnection(
                "127.0.0.1", self.port, timeout=options.get("timeout")
            )

        return self.do_open(connect, req)  # type: ignore[arg-type]


def new_project(client: TestClient, bill: bytes) -> str:
    pid = str(client.post("/api/projects", json={"title": "Key"}).json()["id"])
    files = {"file": ("bill.txt", bill, "text/plain")}
    assert client.post(f"/api/projects/{pid}/bill", files=files).status_code == 201
    return pid


def wait(client: TestClient, job_id: str, timeout_s: float = 60.0) -> dict[str, Any]:
    end = time.monotonic() + timeout_s
    while time.monotonic() < end:
        job: dict[str, Any] = client.get(f"/api/jobs/{job_id}").json()
        if job["state"] in ("done", "failed", "cancelled"):
            return job
        time.sleep(0.02)
    raise AssertionError(f"job {job_id} did not finish")


def hits(root: Path, needle: str) -> list[Path]:
    """Every file under root whose bytes hold needle (or its hex form)."""
    raw = needle.encode()
    return [
        path
        for path in root.rglob("*")
        if path.is_file()
        and not path.is_symlink()
        and (raw in (data := path.read_bytes()) or raw.hex().encode() in data)
    ]


@pytest.fixture
def settings(settings: Settings) -> Settings:
    import dataclasses

    return dataclasses.replace(settings, recordings_dir=RECORDINGS)


def _upstream(mode: str, seen: list[str]) -> Iterator[int]:
    """A provider stub that echoes the key: in a 401 body, in a 400 body naming
    response_format (the retry path reads it), or inside a 200 answer."""

    class Handler(BaseHTTPRequestHandler):
        def do_POST(self) -> None:
            self.rfile.read(int(self.headers["Content-Length"]))
            seen.append(self.headers.get("Authorization", ""))
            status, reply = 200, {}
            if mode == "401":
                status = 401
                reply = {"error": {"message": f"Incorrect API key provided: {KEY}"}}
            elif mode == "400-format":
                status = 400
                reply = {"error": {"message": f"response_format bad for key {KEY}"}}
            elif self.path.endswith("/messages"):
                text = json.dumps({"rules": [], "note": KEY})
                reply = {
                    "type": "message",
                    "content": [{"type": "text", "text": text}],
                    "stop_reason": "end_turn",
                }
            else:
                text = json.dumps({"rules": [], "note": KEY})
                reply = {"choices": [{"message": {"content": text}}]}
            payload = json.dumps(reply).encode()
            self.send_response(status)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(payload)))
            self.end_headers()
            self.wfile.write(payload)

        def log_message(self, format: str, *args: object) -> None:
            return

    server = HTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        yield server.server_port
    finally:
        server.shutdown()
        server.server_close()


def _no_key_anywhere(
    s: Settings, bodies: list[str], caplog: pytest.LogCaptureFixture
) -> None:
    assert [b for b in bodies if KEY in b] == []
    assert KEY not in caplog.text
    assert [r for r in caplog.records if KEY in r.getMessage()] == []
    assert hits(s.workspace, KEY) == []  # job records, compile logs, drafts, runs
    assert hits(RECORDINGS, KEY) == []


@pytest.mark.parametrize("mode", ["401", "400-format", "answer"])
@pytest.mark.parametrize("body", [OPENAI, ANTHROPIC], ids=["openai", "anthropic"])
def test_a_key_the_upstream_echoes_reaches_no_response_log_or_file(
    settings: Settings,
    client: TestClient,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
    mode: str,
    body: dict[str, Any],
) -> None:
    caplog.set_level(logging.DEBUG)
    seen: list[str] = []
    port = next(gen := _upstream(mode, seen))
    monkeypatch.setattr(projects, "PROVIDER_HANDLERS", (Loopback(port),))
    try:
        pid = new_project(client, OTHER)
        r = client.post(
            f"/api/projects/{pid}/compile", json=body, headers={KEY_HEADER: KEY}
        )
        assert r.status_code == 202, r.text
        bodies = [r.text, json.dumps(wait(client, r.json()["id"]))]
        for path in (
            "/api/jobs",
            f"/api/projects/{pid}",
            f"/api/projects/{pid}/compile/log",
            f"/api/projects/{pid}/draft",
        ):
            bodies.append(client.get(path).text)
    finally:
        gen.close()
    assert seen and set(seen) == {f"Bearer {KEY}"}  # the stub got the key
    _no_key_anywhere(settings, bodies, caplog)


@pytest.mark.parametrize(
    "provider",
    [
        {"base_url": "https://api.openai.com/v1", "model": f"gpt-{KEY}"},
        {"base_url": f"https://api.openai.com/v1/{KEY}", "model": "m"},
    ],
    ids=["model", "base_url"],
)
def test_a_key_pasted_into_the_model_or_url_field_is_refused_without_echo(
    settings: Settings,
    client: TestClient,
    caplog: pytest.LogCaptureFixture,
    provider: dict[str, str],
) -> None:
    """The CLI refuses a model name or base url holding the key (user_provider); the
    compile route must too, before the name reaches a job record or a compile log."""
    caplog.set_level(logging.DEBUG)
    pid = new_project(client, OTHER)
    r = client.post(
        f"/api/projects/{pid}/compile",
        json={"provider": provider},
        headers={KEY_HEADER: KEY},
    )
    assert r.status_code in (400, 409, 422), r.text
    bodies = [r.text, client.get("/api/jobs").text]
    _no_key_anywhere(settings, bodies, caplog)


def test_a_malformed_body_holding_the_key_gets_a_422_without_echo(
    settings: Settings, client: TestClient, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logging.DEBUG)
    pid = new_project(client, OTHER)
    for body in (
        {"provider": {"base_url": KEY, "model": ["x"]}},
        {"provider": {"base_url": "https://api.openai.com/v1", "model": KEY * 40}},
        {"provider": KEY},
        {"subsection": {"k": KEY}},
    ):
        r = client.post(
            f"/api/projects/{pid}/compile", json=body, headers={KEY_HEADER: KEY}
        )
        assert r.status_code in (409, 422), r.text
        assert KEY not in r.text
    _no_key_anywhere(settings, [], caplog)


def test_a_route_crash_whose_text_holds_the_key_answers_500_without_it(
    settings: Settings,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    from b2p_api.app import create_app

    caplog.set_level(logging.DEBUG)

    def crash(*args: Any, **kwargs: Any) -> Any:
        raise RuntimeError(f"upstream said: bad key {KEY}")

    monkeypatch.setattr(projects, "chosen_provider", crash)
    with TestClient(
        create_app(settings),
        base_url="http://127.0.0.1",
        headers={"X-B2P-Client": "app"},
        raise_server_exceptions=False,
    ) as c:
        pid = new_project(c, OTHER)
        r = c.post(
            f"/api/projects/{pid}/compile", json=OPENAI, headers={KEY_HEADER: KEY}
        )
        assert r.status_code == 500
        _no_key_anywhere(settings, [r.text, c.get("/api/jobs").text], caplog)


def test_the_audit_key_is_a_registrable_length() -> None:
    from b2p.public import MIN_KEY_CHARS

    assert len(KEY) == MIN_KEY_CHARS
    assert Path(__file__).name == "test_v20_key_rule.py"


@pytest.mark.parametrize("field", ["B2P_LLM_MODEL", "B2P_LLM_BASE_URL"])
def test_an_env_model_or_url_holding_the_env_key_is_refused_without_echo(
    settings: Settings,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
    field: str,
) -> None:
    """The CLI refuses B2P_LLM_MODEL or B2P_LLM_BASE_URL holding the key (cli._ask);
    the API compile route must too, or the model name carries the key into the job
    record and the compile log. The env file here is a test file with fake values."""
    import dataclasses

    from b2p_api.app import create_app

    caplog.set_level(logging.DEBUG)
    values = {
        "B2P_LLM_BASE_URL": "https://api.openai.com/v1",
        "B2P_LLM_API_KEY": KEY,
        "B2P_LLM_MODEL": "m",
    }
    values[field] += ("/" if field == "B2P_LLM_BASE_URL" else "-") + KEY
    env = tmp_path / "fake.env"
    env.write_text("".join(f"{k}={v}\n" for k, v in values.items()), encoding="utf-8")
    for name in values:
        monkeypatch.delenv(name, raising=False)
    s = dataclasses.replace(settings, env_file=env)
    with TestClient(
        create_app(s), base_url="http://127.0.0.1", headers={"X-B2P-Client": "app"}
    ) as c:
        pid = new_project(c, OTHER)
        r = c.post(f"/api/projects/{pid}/compile")
        assert r.status_code == 409, r.text
        assert r.json()["code"] == "model_config"
        _no_key_anywhere(s, [r.text, c.get("/api/jobs").text], caplog)
