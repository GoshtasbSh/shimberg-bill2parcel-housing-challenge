"""Tests for A1-2 key handling: a user's own model key sent per request is used in
that request only and is never written or logged anywhere.

Session V05c made them. The CANARY test sends a unique fake key through a full compile
and a run via the API, then greps logs, the workspace, run folders, recordings, the job
queue, child environments and responses; every count must be 0. Session V05d added the
minimum key length and the redaction of loggers and handlers made after startup.
"""

import dataclasses
import http.client
import io
import json
import logging
import os
import sys
import threading
import urllib.request
import uuid
from collections.abc import Callable, Iterator
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from typing import Any

import pytest
from b2p.public import MIN_KEY_CHARS
from b2p_api import app as app_module
from b2p_api import projects, supervisor
from b2p_api.app import (
    KEY_HEADER,
    RECORDINGS,
    KeyRedactionFilter,
    Settings,
    add_redaction,
    attach_redaction,
    create_app,
    register_secret,
    request_secret,
)
from fastapi.testclient import TestClient

BILLS = Path(__file__).resolve().parents[2] / "engine/tests/fixtures/compiler/bills"
ADU = (BILLS / "synthetic-adu.txt").read_bytes()
# The synthetic ADU bill with its title line changed: it splits into the same clauses
# but its sha matches no fixture, so the chosen provider (the stub) is really called.
OTHER = ADU.replace(b"SYNTHETIC TEST BILL", b"SYNTHETIC KEY TEST BILL", 1)
assert OTHER != ADU
# A rule the synthetic ADU bill's text supports (the verifier keeps it).
RULE = {
    "kind": "parameter",
    "field": "adu_allowed_by_right",
    "value": True,
    "unit": "none",
    "threshold": False,
    "narrowing": None,
    "lookup_table": None,
    "evidence_quote": "shall allow one accessory dwelling unit by right",
    "confidence": 0.9,
    "note": None,
}


@pytest.fixture
def settings(settings: Settings) -> Settings:
    return dataclasses.replace(settings, recordings_dir=RECORDINGS)


@pytest.fixture
def canary() -> str:
    """A unique fake key, so any hit can only come from this test."""
    return "sk-canary-" + uuid.uuid4().hex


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


@pytest.fixture
def stub() -> Iterator[tuple[int, list[dict[str, Any]]]]:
    """A fake OpenAI-compatible and Anthropic server: one verifiable ADU rule for a
    clause holding its quote, no rules for any other clause."""
    seen: list[dict[str, Any]] = []

    class Handler(BaseHTTPRequestHandler):
        def do_POST(self) -> None:
            raw = self.rfile.read(int(self.headers["Content-Length"]))
            seen.append({"path": self.path, "headers": dict(self.headers), "raw": raw})
            text = " ".join(raw.decode().replace("\\n", " ").split())
            rules = [RULE] if RULE["evidence_quote"] in text else []
            content = json.dumps({"rules": rules})
            if self.path.endswith("/messages"):
                reply: dict[str, Any] = {
                    "type": "message",
                    "content": [{"type": "text", "text": content}],
                    "stop_reason": "end_turn",
                }
            else:
                reply = {"choices": [{"message": {"content": content}}]}
            payload = json.dumps(reply).encode()
            self.send_response(200)
            self.send_header("Content-Length", str(len(payload)))
            self.end_headers()
            self.wfile.write(payload)

        def log_message(self, format: str, *args: object) -> None:
            return

    server = HTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield server.server_port, seen
    server.shutdown()
    server.server_close()


@pytest.fixture
def routed(
    monkeypatch: pytest.MonkeyPatch, stub: tuple[int, list[dict[str, Any]]]
) -> list[dict[str, Any]]:
    monkeypatch.setattr(projects, "PROVIDER_HANDLERS", (Loopback(stub[0]),))
    return stub[1]


def new_project(client: TestClient, bill: bytes) -> str:
    pid = str(client.post("/api/projects", json={"title": "Key"}).json()["id"])
    files = {"file": ("bill.txt", bill, "text/plain")}
    assert client.post(f"/api/projects/{pid}/bill", files=files).status_code == 201
    return pid


def wait(client: TestClient, job_id: str, timeout_s: float = 60.0) -> dict[str, Any]:
    import time

    end = time.monotonic() + timeout_s
    while time.monotonic() < end:
        job: dict[str, Any] = client.get(f"/api/jobs/{job_id}").json()
        if job["state"] in ("done", "failed", "cancelled"):
            return job
        time.sleep(0.02)
    raise AssertionError(f"job {job_id} did not finish")


def hits(root: Path, needle: str) -> list[Path]:
    """Every file under root whose bytes hold needle (or its JSON-escaped form)."""
    raw = needle.encode()
    found = []
    for path in root.rglob("*"):
        if path.is_file() and not path.is_symlink():
            data = path.read_bytes()
            if raw in data or raw.hex().encode() in data:
                found.append(path)
    return found


# --- the per-request key on the compile route ------------------------------------


def test_a_compile_uses_the_header_key_for_the_chosen_host_in_that_request_only(
    client: TestClient, routed: list[dict[str, Any]], canary: str
) -> None:
    pid = new_project(client, OTHER)
    body = {"provider": {"base_url": "https://api.openai.com/v1", "model": "gpt-x"}}
    response = client.post(
        f"/api/projects/{pid}/compile", json=body, headers={KEY_HEADER: canary}
    )
    assert response.status_code == 202, response.text
    job = wait(client, response.json()["id"])
    assert job["state"] == "done", (
        job,
        client.get(f"/api/projects/{pid}/compile/log").text,
    )
    assert routed and all(r["path"] == "/v1/chat/completions" for r in routed)
    assert all(r["headers"]["Authorization"] == f"Bearer {canary}" for r in routed)
    log = client.get(f"/api/projects/{pid}/compile/log").json()
    assert (log["host"], log["model_id"]) == ("api.openai.com", "gpt-x")
    # The next request without the header has no key: nothing kept it.
    again = client.post(f"/api/projects/{pid}/compile", json=body)
    assert again.status_code == 409, again.text
    assert again.json()["code"] == "no_key"


def test_the_anthropic_provider_gets_the_header_key_as_a_bearer_token(
    client: TestClient, routed: list[dict[str, Any]], canary: str
) -> None:
    pid = new_project(client, OTHER)
    body = {"provider": {"base_url": "https://api.anthropic.com/v1", "model": "c"}}
    response = client.post(
        f"/api/projects/{pid}/compile", json=body, headers={KEY_HEADER: canary}
    )
    job = wait(client, response.json()["id"])
    assert job["state"] == "done", (
        job,
        client.get(f"/api/projects/{pid}/compile/log").text,
    )
    assert routed and all(r["path"] == "/v1/messages" for r in routed)
    assert all(r["headers"]["Authorization"] == f"Bearer {canary}" for r in routed)
    log = client.get(f"/api/projects/{pid}/compile/log").json()
    assert (log["host"], log["model_id"]) == ("api.anthropic.com", "c")


@pytest.mark.parametrize(
    "base_url",
    [
        "https://api.example.com/v1",
        "http://api.openai.com/v1",
        "https://api.openai.com:8443/v1",
        "https://10.0.0.1/v1",
        "http://127.0.0.1:8080/v1",
    ],
)
def test_a_provider_host_off_the_allowlist_is_refused_before_queueing(
    client: TestClient, routed: list[dict[str, Any]], canary: str, base_url: str
) -> None:
    pid = new_project(client, OTHER)
    response = client.post(
        f"/api/projects/{pid}/compile",
        json={"provider": {"base_url": base_url, "model": "m"}},
        headers={KEY_HEADER: canary},
    )
    assert response.status_code == 409, response.text
    assert response.json()["code"] == "model_config"
    assert canary not in response.text
    assert routed == []
    assert client.get("/api/jobs").json() == [] or all(
        j["kind"] != "compile" for j in client.get("/api/jobs").json()
    )


@pytest.mark.parametrize("bad", ["a\nb", "a\rb", "ü-key", "a b", "x" * 5000])
def test_a_key_header_a_header_cannot_carry_or_too_long_is_refused_without_echo(
    client: TestClient, routed: list[dict[str, Any]], bad: str
) -> None:
    pid = new_project(client, OTHER)
    body = {"provider": {"base_url": "https://api.openai.com/v1", "model": "m"}}
    headers = {KEY_HEADER: bad.encode("utf-8").decode("latin-1")}
    try:
        response = client.post(
            f"/api/projects/{pid}/compile", json=body, headers=headers
        )
    except Exception:  # the client itself refuses a newline in a header: also fine
        assert routed == []
        return
    assert response.status_code in (400, 409, 422), response.text
    assert bad not in response.text
    assert routed == []


def test_the_key_header_is_allowed_by_cors_for_the_app_origin(
    client: TestClient,
) -> None:
    response = client.options(
        "/api/projects",
        headers={
            "Origin": "http://localhost:5173",
            "Access-Control-Request-Method": "POST",
            "Access-Control-Request-Headers": KEY_HEADER,
        },
    )
    assert response.status_code == 200, response.text
    allowed = response.headers["access-control-allow-headers"].lower()
    assert KEY_HEADER.lower() in allowed


def test_a_crashing_compile_whose_error_holds_the_key_logs_no_key(
    client: TestClient,
    routed: list[dict[str, Any]],
    canary: str,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """jobs._run logs a crash after the work returns, outside the request scope, so
    the job scrubs the key from the error before it leaves the scope."""
    stream = io.StringIO()
    handler = logging.StreamHandler(stream)
    add_redaction(handler)
    logging.getLogger().addHandler(handler)

    def crash(*args: Any, **kwargs: Any) -> Any:
        raise RuntimeError(f"upstream said: bad key {canary}")

    monkeypatch.setattr(projects, "compile_bill", crash)
    try:
        pid = new_project(client, OTHER)
        body = {"provider": {"base_url": "https://api.openai.com/v1", "model": "m"}}
        r = client.post(
            f"/api/projects/{pid}/compile", json=body, headers={KEY_HEADER: canary}
        )
        job = wait(client, r.json()["id"])
    finally:
        logging.getLogger().removeHandler(handler)
    assert job["state"] == "failed"
    text = stream.getvalue()
    assert "RuntimeError" in text
    assert canary not in text
    assert canary not in json.dumps(job)


# --- child environments --------------------------------------------------------


def test_no_child_environment_carries_a_model_key_or_any_secret_name(
    monkeypatch: pytest.MonkeyPatch, canary: str
) -> None:
    for name in (
        "B2P_LLM_API_KEY",
        "B2P_LLM_BASE_URL",
        "B2P_LLM_MODEL",
        "ANTHROPIC_API_KEY",
        "OPENAI_API_KEY",
        "B2P_STATE_TOKEN",
        "B2P_WORKSPACE_SECRET",
        "B2P_DUCKDB_PASSWORD",
    ):
        monkeypatch.setenv(name, canary)
    monkeypatch.setattr(
        supervisor,
        "ENGINE_ENV",
        (*supervisor.ENGINE_ENV, "B2P_LLM_API_KEY", "B2P_STATE_TOKEN"),
    )
    for engine in (False, True):
        env = supervisor.child_env(Path("/d"), Path("/l"), engine=engine)
        assert canary not in json.dumps(env)
        assert not any(k.startswith("B2P_LLM_") for k in env)


def test_a_key_in_a_request_scope_reaches_no_child_environment(
    monkeypatch: pytest.MonkeyPatch, canary: str
) -> None:
    with request_secret(canary):
        for engine in (False, True):
            env = supervisor.child_env(engine=engine)
            assert canary not in json.dumps(env)
        assert canary not in json.dumps(dict(os.environ))


# --- log redaction -------------------------------------------------------------


def test_a_request_key_is_redacted_from_any_logger_while_its_request_runs(
    canary: str,
) -> None:
    stream = io.StringIO()
    handler = logging.StreamHandler(stream)
    add_redaction(handler)
    names = ("", "uvicorn.access", "uvicorn.error", "b2p.compiler", "b2p_api.jobs")
    for name in names:
        logging.getLogger(name).addHandler(handler)
    try:
        with request_secret(canary):
            for name in names:
                logging.getLogger(name).error("saw %s in %s", canary, name)
                try:
                    raise RuntimeError(f"boom {canary}")
                except RuntimeError:
                    logging.getLogger(name).exception("failed")
    finally:
        for name in names:
            logging.getLogger(name).removeHandler(handler)
    text = stream.getvalue()
    assert "RuntimeError" in text and "[redacted]" in text
    assert canary not in text


def test_a_request_key_is_forgotten_after_its_scope_ends(canary: str) -> None:
    with request_secret(canary):
        assert canary in app_module._SECRETS
    assert canary not in app_module._SECRETS


def test_two_overlapping_scopes_of_one_key_keep_it_until_the_last_ends(
    canary: str,
) -> None:
    with request_secret(canary):
        with request_secret(canary):
            pass
        assert canary in app_module._SECRETS
    assert canary not in app_module._SECRETS


def test_the_redaction_filter_covers_a_key_in_a_uvicorn_access_line(
    canary: str,
) -> None:
    record = logging.LogRecord(
        "uvicorn.access",
        logging.INFO,
        __file__,
        1,
        '%s - "%s %s HTTP/%s" %d',
        ("127.0.0.1:5", "GET", f"/api/x?k={canary}", "1.1", 200),
        None,
    )
    with request_secret(canary):
        KeyRedactionFilter().filter(record)
    assert canary not in record.getMessage()


def test_the_api_attaches_redaction_to_every_logger_with_handlers(
    settings: Settings,
) -> None:
    extra = logging.StreamHandler(io.StringIO())
    logging.getLogger("b2p_api.custom").addHandler(extra)
    try:
        with TestClient(create_app(settings), base_url="http://127.0.0.1"):
            loggers = [
                lg
                for lg in logging.Logger.manager.loggerDict.values()
                if isinstance(lg, logging.Logger)
            ]
            for logger in [logging.getLogger(), *loggers]:
                for handler in logger.handlers:
                    kinds = [type(f) for f in handler.filters]
                    assert KeyRedactionFilter in kinds, (logger.name, handler)
    finally:
        logging.getLogger("b2p_api.custom").removeHandler(extra)


# --- the CANARY test -----------------------------------------------------------


def test_canary_a_unique_key_through_a_full_compile_and_run_leaves_zero_hits(
    settings: Settings,
    sample_store: Path,
    layers_copy: Path,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    stub: tuple[int, list[dict[str, Any]]],
    canary: str,
    capfd: pytest.CaptureFixture[str],
    project_maker: Callable[[TestClient], str],
    job_waiter: Callable[..., dict[str, Any]],
) -> None:
    from synth_store import write_illustrative_assumptions

    folder = tmp_path / "assumptions"
    folder.mkdir()
    s = dataclasses.replace(
        settings,
        data_dir=sample_store,
        assumptions=write_illustrative_assumptions(folder / "illustrative.yaml"),
    )
    monkeypatch.setenv("B2P_DATA_DIR", str(sample_store))
    monkeypatch.setattr(projects, "PROVIDER_HANDLERS", (Loopback(stub[0]),))
    log_file = tmp_path / "api.log"
    file_handler = logging.FileHandler(log_file)
    root = logging.getLogger()
    root.addHandler(file_handler)
    old_level = root.level
    root.setLevel(logging.DEBUG)
    bodies: list[str] = []
    envs: list[dict[str, str]] = []
    real_spawn = os.posix_spawn

    def spy_spawn(path: Any, argv: Any, env: Any, **kw: Any) -> int:
        envs.append(dict(env))
        return real_spawn(path, argv, env, **kw)

    monkeypatch.setattr(os, "posix_spawn", spy_spawn)
    key = {KEY_HEADER: canary}
    openai = {"provider": {"base_url": "https://api.openai.com/v1", "model": "m"}}
    evil = {"provider": {"base_url": "https://evil.example/v1", "model": "m"}}
    try:
        with TestClient(
            create_app(s), base_url="http://127.0.0.1", headers={"X-B2P-Client": "app"}
        ) as client:
            add_redaction(file_handler)
            # 1. a compile of a new bill with the user's own key, per request
            pid = new_project(client, OTHER)
            r = client.post(f"/api/projects/{pid}/compile", json=openai, headers=key)
            bodies.append(r.text)
            assert r.status_code == 202, r.text
            bodies.append(json.dumps(wait(client, r.json()["id"])))
            # 2. a refused compile (host off the list) with the key
            r = client.post(f"/api/projects/{pid}/compile", json=evil, headers=key)
            bodies.append(r.text)
            # 3. a fixture compile, review, commit and a run sent with the key header
            run_pid = project_maker(client)
            run = client.post(
                f"/api/projects/{run_pid}/runs",
                json={"benchmarks": ["adu-benchmark"], "draws": 16, "seed": 3},
                headers=key,
            )
            bodies.append(run.text)
            assert run.status_code == 202, run.text
            run_job = job_waiter(client, run.json()["id"])
            assert run_job["state"] == "done", run_job
            bodies.append(json.dumps(run_job))
            for path in (
                "/api/jobs",
                f"/api/projects/{pid}",
                f"/api/projects/{pid}/compile/log",
                f"/api/projects/{pid}/draft",
                f"/api/projects/{run_pid}",
            ):
                bodies.append(client.get(path).text)
    finally:
        root.removeHandler(file_handler)
        root.setLevel(old_level)
        file_handler.close()
    out, err = capfd.readouterr()
    assert stub[1], "the provider was never called"
    assert all(r["headers"]["Authorization"] == f"Bearer {canary}" for r in stub[1])
    assert [b for b in bodies if canary in b] == []
    assert canary not in out and canary not in err
    assert canary not in log_file.read_text(encoding="utf-8")
    assert [e for e in envs if canary in json.dumps(e)] == []
    assert hits(s.workspace, canary) == []  # projects, drafts, runs, jobs, logs
    assert hits(RECORDINGS, canary) == []
    assert hits(s.data_dir, canary) == []
    assert canary not in json.dumps(dict(os.environ))
    assert canary not in app_module._SECRETS
    run_files = list(s.workspace.rglob("run.json"))
    assert run_files, "the run wrote no run.json"
    for path in run_files:
        provider = json.loads(path.read_text()).get("provider")
        if isinstance(provider, dict):
            assert set(provider) <= {"authoring", "host", "model"}


def key_of(length: int) -> str:
    return ("k" + uuid.uuid4().hex * 2)[:length]


# --- V05d gate notes (2026-11-14): (c) minimum key length -----------------------------


@pytest.mark.parametrize("length", [1, 3, 15])
def test_a_key_header_shorter_than_the_minimum_is_refused_without_echo(
    client: TestClient, routed: list[dict[str, Any]], length: int
) -> None:
    key = key_of(length)
    pid = new_project(client, OTHER)
    body = {"provider": {"base_url": "https://api.openai.com/v1", "model": "m"}}
    response = client.post(
        f"/api/projects/{pid}/compile", json=body, headers={KEY_HEADER: key}
    )
    assert response.status_code == 400, response.text
    payload = response.json()
    assert payload["code"] == "bad_key"
    assert f"{MIN_KEY_CHARS} characters" in payload["reason"]
    if length > 1:  # a one-character key is any letter of the rule text
        assert key not in response.text
    assert routed == []


def test_a_key_header_of_16_characters_is_used_and_redacted_in_logs(
    client: TestClient, routed: list[dict[str, Any]]
) -> None:
    key = key_of(16)
    stream = io.StringIO()
    handler = logging.StreamHandler(stream)
    logging.getLogger().addHandler(handler)
    try:
        pid = new_project(client, OTHER)
        body = {"provider": {"base_url": "https://api.openai.com/v1", "model": "m"}}
        response = client.post(
            f"/api/projects/{pid}/compile", json=body, headers={KEY_HEADER: key}
        )
        assert response.status_code == 202, response.text
        job = wait(client, response.json()["id"])
        with request_secret(key):
            logging.getLogger("b2p_api.v05d").error("key %s", key)
    finally:
        logging.getLogger().removeHandler(handler)
    assert job["state"] == "done", job
    assert routed and all(
        r["headers"]["Authorization"] == f"Bearer {key}" for r in routed
    )
    assert "[redacted]" in stream.getvalue()
    assert key not in stream.getvalue()


def test_secrets_shorter_than_the_minimum_are_not_registered() -> None:
    short = key_of(MIN_KEY_CHARS - 1)
    register_secret(short)
    with request_secret(short):
        assert short not in app_module._SECRETS
    assert short not in app_module._SECRETS


# --- V05d gate notes: (d) loggers and handlers made after startup ---------------------


def _log_all_ways(logger: logging.Logger, canary: str) -> None:
    logger.error(f"in msg {canary}")
    logger.error("in args %s", canary)
    logger.error("in a mapping %(k)s", {"k": canary})
    try:
        raise RuntimeError(f"boom {canary}")
    except RuntimeError:
        logger.exception("failed")
    logger.error("with stack", stack_info=True)


def test_a_logger_and_handler_made_after_startup_log_no_registered_key(
    settings: Settings,
) -> None:
    canary = "sk-canary-" + uuid.uuid4().hex
    with TestClient(create_app(settings), base_url="http://127.0.0.1"):
        stream = io.StringIO()
        late = logging.getLogger("late.v05d")
        late.propagate = False
        handler = logging.StreamHandler(stream)
        handler.setFormatter(logging.Formatter("%(message)s"))
        late.addHandler(handler)
        try:
            with request_secret(canary):
                _log_all_ways(late, canary)
        finally:
            late.removeHandler(handler)
    text = stream.getvalue()
    assert "RuntimeError" in text and "[redacted]" in text
    assert text.count(canary) == 0


def test_a_handler_added_later_to_an_existing_logger_logs_no_key() -> None:
    canary = "sk-canary-" + uuid.uuid4().hex
    existing = logging.getLogger("b2p_api.jobs")
    attach_redaction()
    stream = io.StringIO()
    handler = logging.StreamHandler(stream)
    existing.addHandler(handler)
    try:
        with request_secret(canary):
            _log_all_ways(existing, canary)
    finally:
        existing.removeHandler(handler)
    text = stream.getvalue()
    assert "RuntimeError" in text
    assert canary not in text


def test_with_no_secret_registered_a_record_is_left_unchanged(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    attach_redaction()
    monkeypatch.setattr(app_module, "_SECRETS", set())
    try:
        raise ValueError("plain")
    except ValueError:
        record = logging.getLogger("late.v05d").makeRecord(
            "late.v05d", logging.ERROR, __file__, 1, "m %s", ("a",), sys.exc_info()
        )
    assert record.exc_info is not None and record.args == ("a",)
