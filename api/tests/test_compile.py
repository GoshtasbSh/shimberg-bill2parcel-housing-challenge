"""Tests for the compile job: provider choice, the draft rename, progress and the key.

Session 08 made them. Fixture bills compile offline with the fake provider replaying
the engine recordings; the real provider is reached only through a loopback stub, and
the model key must never show in logs, responses or files.
"""

import dataclasses
import http.client
import io
import json
import logging
import socket
import threading
import time
import urllib.request
from collections.abc import Callable, Iterator
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from typing import Any

import pytest
from b2p.compiler import ingest
from b2p.compiler.assemble import CompileLog
from b2p.compiler.ingest import IngestError
from b2p.compiler.provider import Ask, ChatRequest
from b2p_api import projects, store
from b2p_api.app import RECORDINGS, Refusal, Settings, create_app
from fastapi.testclient import TestClient

BILLS = Path(__file__).resolve().parents[2] / "engine/tests/fixtures/compiler/bills"
ADU = (BILLS / "synthetic-adu.txt").read_bytes()
NAVIGATOR_URL = "https://api.ai.it.ufl.edu/v1"
SENTINEL = "sk-test-SENTINEL-api-0000"
# Two bill marks (a title and a numbered section) pass the bill check (Step 2 E).
OTHER = b"An act relating to something new.\nSection 1. Nothing.\n"


@pytest.fixture
def settings(settings: Settings) -> Settings:
    """The conftest settings, pointed at the engine's committed recordings."""
    return dataclasses.replace(settings, recordings_dir=RECORDINGS)


class Loopback(urllib.request.HTTPSHandler):
    """Send the NaviGator https call to a plain http stub on 127.0.0.1 (tests only)."""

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
    """A chat stub answering every clause with no rules; keeps each request."""
    seen: list[dict[str, Any]] = []

    class Handler(BaseHTTPRequestHandler):
        def do_POST(self) -> None:
            body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            seen.append({"auth": self.headers.get("Authorization"), "body": body})
            content = json.dumps({"rules": []})
            payload = json.dumps({"choices": [{"message": {"content": content}}]})
            self.send_response(200)
            self.send_header("Content-Length", str(len(payload)))
            self.end_headers()
            self.wfile.write(payload.encode())

        def log_message(self, format: str, *args: object) -> None:
            return

    server = HTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield server.server_port, seen
    server.shutdown()
    server.server_close()


@pytest.fixture
def real_model(
    monkeypatch: pytest.MonkeyPatch, stub: tuple[int, list[dict[str, Any]]]
) -> list[dict[str, Any]]:
    """Set the three model variables and route the provider to the stub."""
    monkeypatch.setenv("B2P_LLM_BASE_URL", NAVIGATOR_URL)
    monkeypatch.setenv("B2P_LLM_API_KEY", SENTINEL)
    monkeypatch.setenv("B2P_LLM_MODEL", "stub-model")
    monkeypatch.setattr(projects, "PROVIDER_HANDLERS", (Loopback(stub[0]),))
    return stub[1]


def new_project(client: TestClient, bill: bytes | None = ADU) -> str:
    pid = str(client.post("/api/projects", json={"title": "Compile"}).json()["id"])
    if bill is not None:
        files = {"file": ("bill.txt", bill, "text/plain")}
        assert client.post(f"/api/projects/{pid}/bill", files=files).status_code == 201
    return pid


def wait(client: TestClient, job_id: str, timeout_s: float = 30.0) -> dict[str, Any]:
    end = time.monotonic() + timeout_s
    while time.monotonic() < end:
        job: dict[str, Any] = client.get(f"/api/jobs/{job_id}").json()
        if job["state"] in ("done", "failed"):
            return job
        time.sleep(0.02)
    raise AssertionError(f"job {job_id} did not finish")


def compile_and_wait(
    client: TestClient, pid: str, body: dict[str, Any] | None = None
) -> dict[str, Any]:
    response = client.post(f"/api/projects/{pid}/compile", json=body or {})
    assert response.status_code == 202, response.text
    return wait(client, response.json()["id"])


def drafts(settings: Settings, pid: str) -> Path:
    return settings.workspace / "projects" / pid / "drafts"


def test_compiling_the_synthetic_adu_bill_with_the_fake_provider_ends_done_with_a_draft(
    client: TestClient, settings: Settings
) -> None:
    from b2p.rules import RulesFile, read_yaml, rules_hash

    pid = new_project(client)
    job = compile_and_wait(client, pid)
    assert job["state"] == "done", job
    project = client.get(f"/api/projects/{pid}").json()
    draft = project["draft"]
    assert draft["file"] == f"drafts/{pid}.yaml"
    assert draft["log_file"] == f"drafts/{pid}.log.json"
    rules = RulesFile.model_validate(read_yaml(drafts(settings, pid) / f"{pid}.yaml"))
    assert rules.rules
    assert {r.status for r in rules.rules} <= {"pending", "rejected"}
    assert draft["hash"] == rules_hash(rules)
    assert job["result"]["rules_id"] == pid
    log = client.get(f"/api/projects/{pid}/compile/log").json()
    assert (log["status"], log["provider"]) == ("ok", "fake")


def test_compile_job_steps_carry_the_compile_log_counts(
    client: TestClient, settings: Settings
) -> None:
    pid = new_project(client)
    job = compile_and_wait(client, pid)
    log = CompileLog.model_validate_json(
        (drafts(settings, pid) / f"{pid}.log.json").read_bytes()
    )
    steps = [(s["name"], s["count"], s["detail"], s["elapsed_s"]) for s in job["steps"]]
    assert steps == [(s.step, s.count, s.detail, s.seconds) for s in log.steps]
    assert [s["name"] for s in job["steps"]][:3] == [
        "split",
        "resolve_statute",
        "extract",
    ]


def test_compiling_a_non_fixture_bill_without_a_model_is_refused_before_queueing(
    client: TestClient,
) -> None:
    pid = new_project(client, OTHER)
    response = client.post(f"/api/projects/{pid}/compile", json={})
    assert response.status_code == 409
    assert response.json()["code"] == "no_model"
    assert client.get("/api/jobs").json() == []


def test_compiling_without_a_bill_is_refused_with_code_no_bill(
    client: TestClient,
) -> None:
    pid = new_project(client, None)
    response = client.post(f"/api/projects/{pid}/compile", json={})
    assert response.status_code == 409
    assert response.json()["code"] == "no_bill"
    assert client.get("/api/jobs").json() == []


def failing_compile(error: str) -> Callable[..., CompileLog]:
    def fake(*args: Any, log: Path | None = None, **kwargs: Any) -> CompileLog:
        result = CompileLog(provider="fake", model="m", error=error)
        if log is not None:
            log.write_text(result.model_dump_json(), encoding="utf-8")
        return result

    return fake


def test_a_failed_compile_log_ends_the_job_failed_and_records_no_draft(
    client: TestClient, settings: Settings, monkeypatch: pytest.MonkeyPatch
) -> None:
    pid = new_project(client)
    monkeypatch.setattr(projects, "compile_bill", failing_compile("no_rules: none"))
    job = compile_and_wait(client, pid)
    assert job["state"] == "failed"
    assert client.get(f"/api/projects/{pid}").json()["draft"] is None
    assert not (drafts(settings, pid) / f"{pid}.yaml").exists()
    assert [p.name for p in drafts(settings, pid).glob(".compile-*")] == []


def test_the_no_model_reason_starts_with_no_model_configured_add_env(
    client: TestClient,
) -> None:
    pid = new_project(client, OTHER)
    reason = client.post(f"/api/projects/{pid}/compile", json={}).json()["reason"]
    assert reason.startswith("no model configured; add .env")
    assert reason == (
        "no model configured; add .env with B2P_LLM_BASE_URL, B2P_LLM_API_KEY and "
        "B2P_LLM_MODEL. Only the fixture bills can be compiled without one."
    )


def test_the_fake_provider_compile_makes_no_network_request(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    opened: list[object] = []

    def refuse(*args: object, **kwargs: object) -> None:
        opened.append(args)
        raise AssertionError("the fake compile tried to open a socket")

    monkeypatch.setattr(socket.socket, "connect", refuse)
    monkeypatch.setattr(socket, "create_connection", refuse)
    pid = new_project(client)
    job = compile_and_wait(client, pid)
    assert job["state"] == "done"
    with pytest.raises(IngestError) as info:
        ingest.fetch_url(
            "https://www.flsenate.gov/Laws/Statutes/2026/163.3180",
            handlers=projects.offline_handlers(),
        )
    assert info.value.code == "fetch_failed"
    assert opened == []


def test_the_real_provider_is_chosen_when_all_three_b2p_llm_variables_are_set(
    client: TestClient, settings: Settings, real_model: list[dict[str, Any]]
) -> None:
    _, name, model, subsection = projects.provider_for(settings, "0" * 64)
    assert (name, model, subsection) == ("navigator", "stub-model", None)
    pid = new_project(client, ADU)
    job = compile_and_wait(client, pid)
    assert real_model, "the stub got no request"
    assert real_model[0]["body"]["model"] == "stub-model"
    log = client.get(f"/api/projects/{pid}/compile/log").json()
    assert log["provider"] == "navigator"
    assert job["error"]["code"] == "no_rules"


def test_the_fixture_index_holds_only_single_input_gold_sets(
    settings: Settings,
) -> None:
    index = projects.fixture_index(settings.recordings_dir.parent)
    gold_ids = {gold_id for gold_id, _ in index.values()}
    assert "livelocal" not in gold_ids
    assert "synthetic-adu" in gold_ids
    assert len(gold_ids) == 7


def test_the_fake_provider_uses_the_gold_subsection_and_ignores_the_requested_one(
    client: TestClient, settings: Settings, monkeypatch: pytest.MonkeyPatch
) -> None:
    seen: dict[str, Any] = {}
    real = projects.compile_bill

    def spy(*args: Any, **kwargs: Any) -> CompileLog:
        seen.update(kwargs)
        return real(*args, **kwargs)

    monkeypatch.setattr(projects, "compile_bill", spy)
    import hashlib

    _, name, _, sub = projects.provider_for(settings, hashlib.sha256(ADU).hexdigest())
    assert (name, sub) == ("fake", None)
    pid = new_project(client)
    job = compile_and_wait(client, pid, {"subsection": "9"})
    assert job["state"] == "done"
    assert seen["subsection"] is None
    assert seen["provider"] == "fake"


def test_a_failed_compile_log_error_is_split_into_code_and_reason_on_the_first_colon(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    pid = new_project(client)
    monkeypatch.setattr(
        projects, "compile_bill", failing_compile("provider_error: a: b: c")
    )
    job = compile_and_wait(client, pid)
    assert (job["error"]["code"], job["error"]["reason"]) == (
        "provider_error",
        "a: b: c",
    )
    monkeypatch.setattr(projects, "compile_bill", failing_compile("odd failure"))
    job = compile_and_wait(client, pid)
    assert (job["error"]["code"], job["error"]["reason"]) == (
        "compile_failed",
        "odd failure",
    )


def blocking_fake(
    monkeypatch: pytest.MonkeyPatch, block_on: int
) -> tuple[threading.Event, threading.Event]:
    """Wrap the fake provider so call number block_on waits for release."""
    reached, release = threading.Event(), threading.Event()
    real = projects.fake_provider

    def wrapped(recordings: Path) -> Ask:
        ask = real(recordings)
        calls = 0

        def blocking(request: ChatRequest) -> dict[str, object]:
            nonlocal calls
            calls += 1
            if calls == block_on:
                reached.set()
                assert release.wait(20)
            return ask(request)

        return blocking

    monkeypatch.setattr(projects, "fake_provider", wrapped)
    return reached, release


def test_replacing_the_bill_while_a_compile_runs_fails_it_with_bill_changed_and_records_no_draft(  # noqa: E501
    client: TestClient, settings: Settings, monkeypatch: pytest.MonkeyPatch
) -> None:
    reached, release = blocking_fake(monkeypatch, 1)
    pid = new_project(client)
    job_id = client.post(f"/api/projects/{pid}/compile", json={}).json()["id"]
    assert reached.wait(20)
    pdf = (BILLS / "sb962-2026-filed.pdf").read_bytes()
    files = {"file": ("new.pdf", pdf, "application/pdf")}
    assert client.post(f"/api/projects/{pid}/bill", files=files).status_code == 201
    release.set()
    job = wait(client, job_id)
    assert job["state"] == "failed"
    assert job["error"]["code"] == "bill_changed"
    assert job["error"]["reason"] == (
        "The bill was replaced while this compile ran; compile again."
    )
    assert not (drafts(settings, pid) / f"{pid}.yaml").exists()
    assert [p.name for p in drafts(settings, pid).glob(".compile-*")] == []
    assert client.get(f"/api/projects/{pid}").json()["draft"] is None


def test_a_compile_writes_its_draft_only_through_a_temp_file_renamed_under_the_project_lock(  # noqa: E501
    client: TestClient, settings: Settings, monkeypatch: pytest.MonkeyPatch
) -> None:
    pid = new_project(client)
    renames: list[tuple[str, str, bool]] = []
    real_replace = projects.os.replace
    lock = store.project_lock(pid)
    seen_out: list[Path] = []
    real_compile = projects.compile_bill

    def spy_compile(*args: Any, out: Path, **kwargs: Any) -> CompileLog:
        seen_out.append(out)
        return real_compile(*args, out=out, **kwargs)

    def spy_replace(src: Any, dst: Any) -> None:
        renames.append((Path(src).name, Path(dst).name, lock.locked()))
        real_replace(src, dst)

    monkeypatch.setattr(projects, "compile_bill", spy_compile)
    monkeypatch.setattr(projects.os, "replace", spy_replace)
    job = compile_and_wait(client, pid)
    assert job["state"] == "done"
    assert seen_out[0].name == f".compile-{job['id']}.yaml"
    assert seen_out[0].parent == drafts(settings, pid)
    draft_renames = [r for r in renames if r[1] == f"{pid}.yaml"]
    assert draft_renames == [(f".compile-{job['id']}.yaml", f"{pid}.yaml", True)]


def test_compile_progress_shows_a_running_extract_step_with_a_clause_count_before_the_job_ends(  # noqa: E501
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    reached, release = blocking_fake(monkeypatch, 5)
    pid = new_project(client)
    job_id = client.post(f"/api/projects/{pid}/compile", json={}).json()["id"]
    try:
        assert reached.wait(20)
        job = client.get(f"/api/jobs/{job_id}").json()
        assert job["state"] == "running"
        running = [s for s in job["steps"] if s["state"] == "running"]
        assert [(s["name"], s["count"], s["detail"]) for s in running] == [
            ("extract", 5, "5 clauses asked")
        ]
    finally:
        release.set()
    assert wait(client, job_id)["state"] == "done"


def test_the_model_key_never_appears_in_logs_responses_or_job_files(
    client: TestClient,
    settings: Settings,
    real_model: list[dict[str, Any]],
    caplog: pytest.LogCaptureFixture,
) -> None:
    caplog.set_level(logging.DEBUG)
    bodies: list[str] = []
    pid = new_project(client, ADU)
    response = client.post(f"/api/projects/{pid}/compile", json={})
    bodies.append(response.text)
    job_id = response.json()["id"]
    wait(client, job_id)
    for path in (
        f"/api/jobs/{job_id}",
        "/api/jobs",
        f"/api/projects/{pid}",
        f"/api/projects/{pid}/compile/log",
    ):
        bodies.append(client.get(path).text)
    pid2 = new_project(client, OTHER)
    second = client.post(f"/api/projects/{pid2}/compile", json={})
    bodies.append(second.text)
    # Wait for the second job too: its .tmp-* files are renamed away while it runs,
    # so the rglob below would race it (V05b flaky-test fix).
    assert second.status_code == 202, second.text
    bodies.append(json.dumps(wait(client, second.json()["id"])))
    assert real_model and real_model[0]["auth"] == f"Bearer {SENTINEL}"
    assert all(SENTINEL not in body for body in bodies)
    assert SENTINEL not in caplog.text
    assert all(SENTINEL not in r.getMessage() for r in caplog.records)
    for path in settings.workspace.rglob("*"):
        if path.is_file():
            assert SENTINEL.encode() not in path.read_bytes(), path


def test_a_traceback_holding_the_key_logged_on_b2p_compiler_is_redacted_by_every_handler(  # noqa: E501
    settings: Settings, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("B2P_LLM_BASE_URL", NAVIGATOR_URL)
    monkeypatch.setenv("B2P_LLM_API_KEY", SENTINEL)
    monkeypatch.setenv("B2P_LLM_MODEL", "stub-model")
    root_stream, uvicorn_stream = io.StringIO(), io.StringIO()
    root_handler = logging.StreamHandler(root_stream)
    uvicorn_handler = logging.StreamHandler(uvicorn_stream)
    logging.getLogger().addHandler(root_handler)
    uvicorn_error = logging.getLogger("uvicorn.error")
    uvicorn_error.addHandler(uvicorn_handler)
    try:
        app = create_app(settings)
        with TestClient(app, base_url="http://127.0.0.1"):
            try:
                raise RuntimeError(f"call failed with key {SENTINEL}")
            except RuntimeError:
                logging.getLogger("b2p.compiler").error(
                    "compile %s", SENTINEL, exc_info=True
                )
                uvicorn_error.error("uvicorn saw %s", SENTINEL, exc_info=True)
    finally:
        logging.getLogger().removeHandler(root_handler)
        uvicorn_error.removeHandler(uvicorn_handler)
    root_text, uvicorn_text = root_stream.getvalue(), uvicorn_stream.getvalue()
    assert "RuntimeError" in root_text
    assert "[redacted]" in root_text
    assert "[redacted]" in uvicorn_text
    assert SENTINEL not in root_text
    assert SENTINEL not in uvicorn_text


def test_compiling_a_bill_twice_runs_both_and_the_second_draft_replaces_the_first(
    client: TestClient,
) -> None:
    pid = new_project(client)
    first = client.post(f"/api/projects/{pid}/compile", json={}).json()["id"]
    second = client.post(f"/api/projects/{pid}/compile", json={}).json()["id"]
    assert wait(client, first)["state"] == "done"
    assert wait(client, second)["state"] == "done"
    draft = client.get(f"/api/projects/{pid}").json()["draft"]
    finished = client.get(f"/api/jobs/{second}").json()["finished_at"]
    assert draft["compiled_at"] <= finished


def test_the_compile_log_of_a_project_never_compiled_is_refused(
    client: TestClient,
) -> None:
    pid = new_project(client)
    response = client.get(f"/api/projects/{pid}/compile/log")
    assert response.status_code == 404
    assert response.json()["code"] == "no_compile_log"


def test_a_refusal_from_provider_for_names_no_model_for_an_unknown_bill(
    settings: Settings,
) -> None:
    with pytest.raises(Refusal) as info:
        projects.provider_for(settings, "f" * 64)
    assert info.value.error.code == "no_model"


def test_an_invalid_model_base_url_is_refused_with_its_reason_and_no_key(
    settings: Settings, monkeypatch: pytest.MonkeyPatch
) -> None:
    # V05c (A1-2): api.openai.com is allowlisted now; a host off llm_hosts.yaml is not.
    monkeypatch.setenv("B2P_LLM_BASE_URL", "https://api.example.com/v1")
    monkeypatch.setenv("B2P_LLM_API_KEY", SENTINEL)
    monkeypatch.setenv("B2P_LLM_MODEL", "m")
    with pytest.raises(Refusal) as info:
        projects.provider_for(settings, "f" * 64)
    assert info.value.error.code == "model_config"
    assert "llm_hosts.yaml" in info.value.error.reason
    assert SENTINEL not in info.value.error.model_dump_json()


def test_a_compile_that_reads_its_bill_in_a_child_process_writes_the_same_draft(
    client: TestClient, settings: Settings, monkeypatch: pytest.MonkeyPatch
) -> None:
    import subprocess

    inline = new_project(client)
    assert compile_and_wait(client, inline)["state"] == "done"
    expected = (drafts(settings, inline) / f"{inline}.yaml").read_text("utf-8")

    def refuse(*args: object, **kwargs: object) -> None:
        raise AssertionError("the bill was read in the server process")

    def no_fork(*args: object, **kwargs: object) -> None:
        raise AssertionError("a child process was started with fork")

    monkeypatch.setattr(projects, "INLINE_INGEST_MAX", 0)
    monkeypatch.setattr(ingest, "ingest_bytes", refuse)
    monkeypatch.setattr(subprocess, "_fork_exec", no_fork)
    child = new_project(client)
    assert compile_and_wait(client, child)["state"] == "done"
    got = (drafts(settings, child) / f"{child}.yaml").read_text("utf-8")
    assert got.replace(child, inline) == expected


def test_the_bill_lines_route_serves_every_numbered_line_for_the_review_reader(
    client: TestClient,
) -> None:
    """Lead walk 2026-11-23: the review page shows the whole bill and highlights the
    focused rule's lines, so the API serves each line with the number citations use."""
    assert (
        client.get(f"/api/projects/{new_project(client, None)}/bill/lines").json()[
            "code"
        ]
        == "no_bill"
    )
    pid = new_project(client, (BILLS / "sb1730-2025-er.pdf").read_bytes())
    body = client.get(f"/api/projects/{pid}/bill/lines").json()
    by_number = {row["number"]: row["text"] for row in body["lines"]}
    assert by_number[99] == "(7)(a) A county must authorize multifamily and mixed-use"
    assert len(body["lines"]) > 700
    assert body["sha256"].startswith("4d05df896d574c47")
