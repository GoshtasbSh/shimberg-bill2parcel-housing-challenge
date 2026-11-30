"""Tests for the app's compile in pieces mode, and for conflicts on the review screen.

A real model on an HTML or PDF bill compiles in pieces mode: the bill's markup is read
in the child process, every piece is asked every cited question, and the log carries
coverage. Rules of one section giving one field different values form a conflict the
draft view lists; it is never approved by default, so it blocks the commit until a
person keeps one value or both. Written first by the lead for step 4 of the
extraction proof plan (2026-11-23).
"""

import json
import threading
from collections.abc import Iterator
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from typing import Any

import pytest
from b2p.compiler import answer, questions
from b2p_api import projects
from b2p_api.app import Settings
from fastapi.testclient import TestClient
from tests.test_compile import NAVIGATOR_URL, SENTINEL, Loopback, wait

BILL = (
    Path(__file__).resolve().parents[2]
    / "engine/tests/fixtures/compiler/bills/sb1730-2025-er.html"
)
D1 = "Section 1, 125.01055(7)(d)1."
B = "Section 1, 125.01055(7)(b)"  # (d)3. "may restrict" is a local option
IDS = [q.id for q in questions.load().questions] + [answer.CATCH_ALL]


def _height(quote: str, value: int) -> dict[str, Any]:
    return {
        "kind": "parameter",
        "field": "height_max_stories",
        "op": "at_least",
        "value": value,
        "unit": "stories",
        "reference": None,
        "threshold": False,
        "narrowing": None,
        "evidence_quote": quote,
        "confidence": 0.9,
        "note": None,
    }


ANSWERS = {
    D1: _height("3 stories, whichever is higher", 3),
    B: _height("below the highest currently allowed", 10),
}


@pytest.fixture
def pieces_model(monkeypatch: pytest.MonkeyPatch) -> Iterator[list[str]]:
    """A NaviGator stub answering every piece: no rule, except a height rule in two
    pieces with different values. Keeps the piece ids asked."""
    seen: list[str] = []

    class Handler(BaseHTTPRequestHandler):
        def do_POST(self) -> None:
            body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            user = body["messages"][-1]["content"]
            pid = user.split("\n", 1)[0].removeprefix("Piece id: ")
            seen.append(pid)
            out = [{"question": q, "found": False, "rules": []} for q in IDS]
            if pid in ANSWERS:
                for item in out:
                    if item["question"] == "height":
                        item["found"], item["rules"] = True, [ANSWERS[pid]]
            content = json.dumps({"answers": out})
            payload = json.dumps({"choices": [{"message": {"content": content}}]})
            self.send_response(200)
            self.send_header("Content-Length", str(len(payload)))
            self.end_headers()
            self.wfile.write(payload.encode())

        def log_message(self, format: str, *args: object) -> None:
            return

    server = HTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    monkeypatch.setenv("B2P_LLM_BASE_URL", NAVIGATOR_URL)
    monkeypatch.setenv("B2P_LLM_API_KEY", SENTINEL)
    monkeypatch.setenv("B2P_LLM_MODEL", "stub-model")
    monkeypatch.setattr(projects, "PROVIDER_HANDLERS", (Loopback(server.server_port),))
    yield seen
    server.shutdown()
    server.server_close()


def _compiled(client: TestClient) -> str:
    pid = str(client.post("/api/projects", json={"title": "SB 1730"}).json()["id"])
    files = {"file": ("sb1730.html", BILL.read_bytes(), "text/html")}
    assert client.post(f"/api/projects/{pid}/bill", files=files).status_code == 201
    response = client.post(f"/api/projects/{pid}/compile", json={"one_reader": True})
    assert response.status_code == 202, response.text
    job = wait(client, response.json()["id"], timeout_s=120)
    assert job["state"] == "done", job
    return pid


def test_real_model_on_an_html_bill_compiles_in_pieces_mode(
    client: TestClient, settings: Settings, pieces_model: list[str]
) -> None:
    pid = _compiled(client)
    # Every piece once but the front matter (fix round 1, BUG-18: the title summary
    # is not law, so it is not asked); B's 10 is not in its quote, so B is asked
    # again (step 5). The log still counts all 88 pieces.
    assert len(set(pieces_model)) == 87
    assert "front matter" not in pieces_model
    assert len(pieces_model) == 87 + answer.REPAIR_TRIES
    assert pieces_model.count(B) == 1 + answer.REPAIR_TRIES
    log = client.get(f"/api/projects/{pid}/compile/log").json()
    assert log["prompt_version"] == answer.PROMPT_VERSION
    assert log["pieces"] == 88
    assert log["coverage"]["not answered"] == 0
    assert log["not_answered"] == []


def test_draft_view_lists_conflicts_and_commit_waits_for_a_person(
    client: TestClient, settings: Settings, pieces_model: list[str]
) -> None:
    pid = _compiled(client)
    draft = client.get(f"/api/projects/{pid}/draft").json()
    (c,) = draft["conflicts"]
    assert (c["field"], c["resolved"]) == ("height_max_stories", False)
    assert len(c["rule_ids"]) == 2
    body = {
        "version": "1.0.0",
        "note": "test",
        "reviewer": "lead",
        "base_hash": draft["hash"],
        "approve_pending": True,
    }
    refused = client.post(f"/api/projects/{pid}/rules/commit", json=body)
    assert refused.status_code == 409
    assert refused.json()["code"] == "rules_conflict"
    # A person keeps both values: each conflicting rule approved by hand.
    view = draft
    for rid in c["rule_ids"]:
        patch = {"action": "approve", "reviewer": "lead", "base_hash": view["hash"]}
        response = client.patch(f"/api/projects/{pid}/draft/rules/{rid}", json=patch)
        assert response.status_code == 200, response.text
        view = response.json()
    assert [x["resolved"] for x in view["conflicts"]] == [True]
    body["base_hash"] = view["hash"]
    done = client.post(f"/api/projects/{pid}/rules/commit", json=body)
    assert done.status_code == 201, done.text


# Step 6 (2026-11-24): AI roles. The second reader and tie-breaker on the env file's
# host use the env key; the stub answers by the model each request names.


@pytest.fixture
def role_model(monkeypatch: pytest.MonkeyPatch) -> Iterator[list[str]]:
    """Every model gives the D1 height floor of 3; gpt-oss alone also gives a cap of
    10 on (7)(b), so that rule is disputed without a tie-breaker."""
    seen: list[str] = []

    class Handler(BaseHTTPRequestHandler):
        def do_POST(self) -> None:
            body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            user = body["messages"][-1]["content"]
            pid = user.split("\n", 1)[0].removeprefix("Piece id: ")
            seen.append(body["model"])
            out = [{"question": q, "found": False, "rules": []} for q in IDS]
            rules = []
            if pid == D1:
                rules = [ANSWERS[D1]]
            if pid == B and body["model"] == "gpt-oss-120b":
                rules = [{**ANSWERS[B], "op": "at_most"}]
            for item in out:
                if item["question"] == "height" and rules:
                    item["found"], item["rules"] = True, rules
            content = json.dumps({"answers": out})
            payload = json.dumps({"choices": [{"message": {"content": content}}]})
            self.send_response(200)
            self.send_header("Content-Length", str(len(payload)))
            self.end_headers()
            self.wfile.write(payload.encode())

        def log_message(self, format: str, *args: object) -> None:
            return

    server = HTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    monkeypatch.setenv("B2P_LLM_BASE_URL", NAVIGATOR_URL)
    monkeypatch.setenv("B2P_LLM_API_KEY", SENTINEL)
    monkeypatch.setenv("B2P_LLM_MODEL", "gemma-4-31b-it")
    monkeypatch.setattr(projects, "PROVIDER_HANDLERS", (Loopback(server.server_port),))
    yield seen
    server.shutdown()
    server.server_close()


def test_second_reader_votes_and_the_disputed_rule_needs_a_person(
    client: TestClient, settings: Settings, role_model: list[str]
) -> None:
    pid = str(client.post("/api/projects", json={"title": "roles"}).json()["id"])
    files = {"file": ("sb1730.html", BILL.read_bytes(), "text/html")}
    assert client.post(f"/api/projects/{pid}/bill", files=files).status_code == 201
    second = {"base_url": NAVIGATOR_URL, "model": "gpt-oss-120b"}
    response = client.post(f"/api/projects/{pid}/compile", json={"second": second})
    assert response.status_code == 202, response.text
    job = wait(client, response.json()["id"], timeout_s=120)
    assert job["state"] == "done", job
    assert set(role_model) == {"gemma-4-31b-it", "gpt-oss-120b"}
    log = client.get(f"/api/projects/{pid}/compile/log").json()
    assert log["readers"] == {"agreed": 1, "tie-broken": 0, "disputed": 1}
    draft = client.get(f"/api/projects/{pid}/draft").json()
    (c,) = [c for c in draft["conflicts"] if c["kind"] == "readers"]
    assert c["rule_ids"] == log["disputed"]
    assert c["resolved"] is False


def test_roles_need_pieces_mode(
    client: TestClient, settings: Settings, role_model: list[str]
) -> None:
    pid = str(client.post("/api/projects", json={"title": "roles"}).json()["id"])
    files = {"file": ("sb1730.html", BILL.read_bytes(), "text/html")}
    assert client.post(f"/api/projects/{pid}/bill", files=files).status_code == 201
    second = {"base_url": NAVIGATOR_URL, "model": "gpt-oss-120b"}
    body = {"second": second, "pieces": False}
    response = client.post(f"/api/projects/{pid}/compile", json=body)
    assert response.status_code == 409
    assert response.json()["code"] == "roles_need_pieces"


def test_default_roles_are_two_navigator_readers_and_a_tie_breaker(
    client: TestClient, settings: Settings, role_model: list[str]
) -> None:
    """With no roles in the body, a pieces compile on the server's NaviGator reads
    with gemma and gpt-oss-120b; llama-3.3-70b reads only the disputed pieces."""
    pid = str(client.post("/api/projects", json={"title": "roles"}).json()["id"])
    files = {"file": ("sb1730.html", BILL.read_bytes(), "text/html")}
    assert client.post(f"/api/projects/{pid}/bill", files=files).status_code == 201
    response = client.post(f"/api/projects/{pid}/compile", json={})
    assert response.status_code == 202, response.text
    job = wait(client, response.json()["id"], timeout_s=120)
    assert job["state"] == "done", job
    assert role_model.count("llama-3.3-70b-instruct") == 1
    assert {"gemma-4-31b-it", "gpt-oss-120b"} <= set(role_model)
    log = client.get(f"/api/projects/{pid}/compile/log").json()
    assert log["readers"] == {"agreed": 1, "tie-broken": 0, "disputed": 1}


# Team lead 2026-11-29: the three readers may sit on different hosts (NaviGator,
# OpenAI, Claude, ...), so each reader has its own key header; reader 1 on the
# server's NaviGator host may pick any model and uses the server key.
SECOND_KEY = "fake-canary-reader2-1111"
TIE_KEY = "fake-canary-reader3-2222"
OPENAI_URL = "https://api.openai.com/v1"


@pytest.fixture
def keyed_model(monkeypatch: pytest.MonkeyPatch) -> Iterator[dict[str, set[str]]]:
    """The role stub that also keeps the Authorization header each model was sent."""
    auths: dict[str, set[str]] = {}

    class Handler(BaseHTTPRequestHandler):
        def do_POST(self) -> None:
            body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            auths.setdefault(body["model"], set()).add(self.headers["Authorization"])
            user = body["messages"][-1]["content"]
            pid = user.split("\n", 1)[0].removeprefix("Piece id: ")
            out = [{"question": q, "found": False, "rules": []} for q in IDS]
            rules = []
            if pid == D1:
                rules = [ANSWERS[D1]]
            if pid == B and body["model"] == "gpt-second":
                rules = [{**ANSWERS[B], "op": "at_most"}]
            for item in out:
                if item["question"] == "height" and rules:
                    item["found"], item["rules"] = True, rules
            content = json.dumps({"answers": out})
            payload = json.dumps({"choices": [{"message": {"content": content}}]})
            self.send_response(200)
            self.send_header("Content-Length", str(len(payload)))
            self.end_headers()
            self.wfile.write(payload.encode())

        def log_message(self, format: str, *args: object) -> None:
            return

    server = HTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    monkeypatch.setenv("B2P_LLM_BASE_URL", NAVIGATOR_URL)
    monkeypatch.setenv("B2P_LLM_API_KEY", SENTINEL)
    monkeypatch.setenv("B2P_LLM_MODEL", "gemma-4-31b-it")
    monkeypatch.setattr(projects, "PROVIDER_HANDLERS", (Loopback(server.server_port),))
    yield auths
    server.shutdown()
    server.server_close()


def test_each_reader_uses_its_own_key_and_reader_one_may_pick_a_navigator_model(
    client: TestClient, settings: Settings, keyed_model: dict[str, set[str]]
) -> None:
    pid = str(client.post("/api/projects", json={"title": "keys"}).json()["id"])
    files = {"file": ("sb1730.html", BILL.read_bytes(), "text/html")}
    assert client.post(f"/api/projects/{pid}/bill", files=files).status_code == 201
    body = {
        "provider": {"base_url": NAVIGATOR_URL, "model": "llama-first"},
        "second": {"base_url": OPENAI_URL, "model": "gpt-second"},
        "tiebreak": {"base_url": OPENAI_URL, "model": "gpt-tie"},
    }
    headers = {
        "X-B2P-Client": "app",
        "X-B2P-LLM-Key-Second": SECOND_KEY,
        "X-B2P-LLM-Key-Tiebreak": TIE_KEY,
    }
    response = client.post(f"/api/projects/{pid}/compile", json=body, headers=headers)
    assert response.status_code == 202, response.text
    job = wait(client, response.json()["id"], timeout_s=120)
    assert job["state"] == "done", job
    assert keyed_model["llama-first"] == {f"Bearer {SENTINEL}"}
    assert keyed_model["gpt-second"] == {f"Bearer {SECOND_KEY}"}
    assert keyed_model["gpt-tie"] == {f"Bearer {TIE_KEY}"}
    assert SECOND_KEY not in json.dumps(job) and TIE_KEY not in json.dumps(job)


def test_a_reader_on_another_host_without_its_key_is_refused_by_name(
    client: TestClient, settings: Settings, keyed_model: dict[str, set[str]]
) -> None:
    pid = str(client.post("/api/projects", json={"title": "keys"}).json()["id"])
    files = {"file": ("sb1730.html", BILL.read_bytes(), "text/html")}
    assert client.post(f"/api/projects/{pid}/bill", files=files).status_code == 201
    body = {"second": {"base_url": OPENAI_URL, "model": "gpt-second"}}
    response = client.post(f"/api/projects/{pid}/compile", json=body)
    assert response.status_code == 409
    assert response.json()["code"] == "no_key"
    assert keyed_model == {}


def test_no_tiebreak_keeps_the_default_second_reader_and_drops_the_tie_breaker(
    client: TestClient, settings: Settings, role_model: list[str]
) -> None:
    pid = str(client.post("/api/projects", json={"title": "roles"}).json()["id"])
    files = {"file": ("sb1730.html", BILL.read_bytes(), "text/html")}
    assert client.post(f"/api/projects/{pid}/bill", files=files).status_code == 201
    response = client.post(f"/api/projects/{pid}/compile", json={"no_tiebreak": True})
    assert response.status_code == 202, response.text
    job = wait(client, response.json()["id"], timeout_s=120)
    assert job["state"] == "done", job
    assert "llama-3.3-70b-instruct" not in role_model
    assert {"gemma-4-31b-it", "gpt-oss-120b"} <= set(role_model)


# Live test 2026-11-30 BUG-13: reader 2 left at the server default and reader 3 set
# by the user; the compile must read with the user's reader 3, never the default.
def test_a_chosen_tie_breaker_is_kept_when_the_second_reader_is_the_default(
    client: TestClient, settings: Settings, role_model: list[str]
) -> None:
    pid = str(client.post("/api/projects", json={"title": "roles"}).json()["id"])
    files = {"file": ("sb1730.html", BILL.read_bytes(), "text/html")}
    assert client.post(f"/api/projects/{pid}/bill", files=files).status_code == 201
    body = {"tiebreak": {"base_url": NAVIGATOR_URL, "model": "chosen-tie"}}
    response = client.post(f"/api/projects/{pid}/compile", json=body)
    assert response.status_code == 202, response.text
    job = wait(client, response.json()["id"], timeout_s=120)
    assert job["state"] == "done", job
    assert "llama-3.3-70b-instruct" not in role_model
    assert role_model.count("chosen-tie") == 1
    assert {"gemma-4-31b-it", "gpt-oss-120b"} <= set(role_model)


def test_a_chosen_tie_breaker_without_its_key_is_refused_before_the_run(
    client: TestClient, settings: Settings, keyed_model: dict[str, set[str]]
) -> None:
    pid = str(client.post("/api/projects", json={"title": "keys"}).json()["id"])
    files = {"file": ("sb1730.html", BILL.read_bytes(), "text/html")}
    assert client.post(f"/api/projects/{pid}/bill", files=files).status_code == 201
    body = {"tiebreak": {"base_url": "https://api.anthropic.com/v1", "model": "c"}}
    response = client.post(f"/api/projects/{pid}/compile", json=body)
    assert response.status_code == 409
    assert response.json()["code"] == "no_key"
    assert "tie-breaker" in response.json()["reason"]
    assert keyed_model == {}


# Live test 2026-11-30 BUG-4: a reader never gets the key of reader 1's host.
FIRST_KEY = "fake-canary-reader1-0000"


def test_a_reader_on_another_host_never_gets_reader_one_key(
    client: TestClient, settings: Settings, keyed_model: dict[str, set[str]]
) -> None:
    pid = str(client.post("/api/projects", json={"title": "keys"}).json()["id"])
    files = {"file": ("sb1730.html", BILL.read_bytes(), "text/html")}
    assert client.post(f"/api/projects/{pid}/bill", files=files).status_code == 201
    body = {
        "provider": {"base_url": "https://api.anthropic.com/v1", "model": "claude"},
        "second": {"base_url": OPENAI_URL, "model": "gpt-second"},
    }
    headers = {"X-B2P-LLM-Key": FIRST_KEY}
    response = client.post(f"/api/projects/{pid}/compile", json=body, headers=headers)
    assert response.status_code == 409
    assert response.json()["code"] == "no_key"
    assert "second reader" in response.json()["reason"]
    assert FIRST_KEY not in response.text
    assert keyed_model == {}


def test_a_reader_on_reader_one_host_shares_its_key(
    client: TestClient, settings: Settings, keyed_model: dict[str, set[str]]
) -> None:
    pid = str(client.post("/api/projects", json={"title": "keys"}).json()["id"])
    files = {"file": ("sb1730.html", BILL.read_bytes(), "text/html")}
    assert client.post(f"/api/projects/{pid}/bill", files=files).status_code == 201
    body = {
        "provider": {"base_url": OPENAI_URL, "model": "gpt-first"},
        "second": {"base_url": OPENAI_URL, "model": "gpt-second"},
    }
    headers = {"X-B2P-LLM-Key": FIRST_KEY}
    response = client.post(f"/api/projects/{pid}/compile", json=body, headers=headers)
    assert response.status_code == 202, response.text
    job = wait(client, response.json()["id"], timeout_s=120)
    assert job["state"] == "done", job
    assert keyed_model["gpt-second"] == {f"Bearer {FIRST_KEY}"}


def test_a_keyless_local_reader_gets_no_key(
    client: TestClient,
    settings: Settings,
    keyed_model: dict[str, set[str]],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("B2P_LOCAL_MODE", "1")
    port = projects.PROVIDER_HANDLERS[0].port  # type: ignore[attr-defined]
    pid = str(client.post("/api/projects", json={"title": "keys"}).json()["id"])
    files = {"file": ("sb1730.html", BILL.read_bytes(), "text/html")}
    assert client.post(f"/api/projects/{pid}/bill", files=files).status_code == 201
    body = {
        "provider": {"base_url": OPENAI_URL, "model": "gpt-first"},
        "second": {"base_url": f"http://127.0.0.1:{port}/v1", "model": "local-two"},
    }
    headers = {"X-B2P-LLM-Key": FIRST_KEY}
    response = client.post(f"/api/projects/{pid}/compile", json=body, headers=headers)
    assert response.status_code == 202, response.text
    job = wait(client, response.json()["id"], timeout_s=120)
    assert job["state"] == "done", job
    assert keyed_model["gpt-first"] == {f"Bearer {FIRST_KEY}"}
    assert keyed_model["local-two"] == {None}


# Live test 2026-11-30 BUG-14, BUG-15, BUG-26 item 6: the job shows piece progress and
# the model requests sent; the log names every reader; the draft log is private (0600)
# like the last-compile copy; a running draft can be stopped and keeps nothing.
def test_a_pieces_draft_job_reports_progress_and_the_log_names_its_readers(
    client: TestClient, settings: Settings, pieces_model: list[str]
) -> None:
    pid = str(client.post("/api/projects", json={"title": "SB 1730"}).json()["id"])
    files = {"file": ("sb1730.html", BILL.read_bytes(), "text/html")}
    assert client.post(f"/api/projects/{pid}/bill", files=files).status_code == 201
    response = client.post(f"/api/projects/{pid}/compile", json={"one_reader": True})
    job = wait(client, response.json()["id"], timeout_s=120)
    assert job["state"] == "done", job
    progress = job["progress"]
    assert (progress["stage"], progress["unit"]) == ("reading", "pieces")
    assert (progress["done"], progress["total"]) == (87, 87)
    assert progress["requests"] == len(pieces_model)
    assert "nothing read in this draft is kept" in progress["on_stop"]
    assert job["stopping"] is False
    log = client.get(f"/api/projects/{pid}/compile/log").json()
    (one,) = log["roles"]
    assert (one["role"], one["model"], one["calls"]) == (
        "reader 1",
        "stub-model",
        len(pieces_model),
    )
    drafts = settings.workspace / "projects" / pid / "drafts"
    for name in (f"{pid}.log.json", "last-compile.log.json"):
        assert (drafts / name).stat().st_mode & 0o777 == 0o600, name


@pytest.fixture
def gated_model(
    monkeypatch: pytest.MonkeyPatch,
) -> Iterator[tuple[threading.Event, threading.Event]]:
    """A NaviGator stub that holds its first answer until released."""
    reached, release = threading.Event(), threading.Event()

    class Handler(BaseHTTPRequestHandler):
        def do_POST(self) -> None:
            self.rfile.read(int(self.headers["Content-Length"]))
            reached.set()
            release.wait(30)
            out = [{"question": q, "found": False, "rules": []} for q in IDS]
            content = json.dumps({"answers": out})
            payload = json.dumps({"choices": [{"message": {"content": content}}]})
            self.send_response(200)
            self.send_header("Content-Length", str(len(payload)))
            self.end_headers()
            self.wfile.write(payload.encode())

        def log_message(self, format: str, *args: object) -> None:
            return

    server = HTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    monkeypatch.setenv("B2P_LLM_BASE_URL", NAVIGATOR_URL)
    monkeypatch.setenv("B2P_LLM_API_KEY", SENTINEL)
    monkeypatch.setenv("B2P_LLM_MODEL", "stub-model")
    monkeypatch.setattr(projects, "PROVIDER_HANDLERS", (Loopback(server.server_port),))
    yield reached, release
    release.set()
    server.shutdown()
    server.server_close()


def test_stopping_a_running_draft_says_stopping_then_ends_cancelled_keeping_nothing(
    client: TestClient,
    settings: Settings,
    gated_model: tuple[threading.Event, threading.Event],
) -> None:
    reached, release = gated_model
    pid = str(client.post("/api/projects", json={"title": "SB 1730"}).json()["id"])
    files = {"file": ("sb1730.html", BILL.read_bytes(), "text/html")}
    assert client.post(f"/api/projects/{pid}/bill", files=files).status_code == 201
    response = client.post(f"/api/projects/{pid}/compile", json={"one_reader": True})
    job_id = response.json()["id"]
    assert reached.wait(30)
    running = client.get(f"/api/jobs/{job_id}").json()
    assert running["state"] == "running"
    assert running["progress"]["total"] == 87
    stopped: list[Any] = []
    stopper = threading.Thread(
        target=lambda: stopped.append(client.post(f"/api/jobs/{job_id}/cancel"))
    )
    stopper.start()
    deadline = 100
    while deadline and not client.get(f"/api/jobs/{job_id}").json()["stopping"]:
        threading.Event().wait(0.05)
        deadline -= 1
    mid = client.get(f"/api/jobs/{job_id}").json()
    assert (mid["state"], mid["stopping"]) == ("running", True)
    release.set()
    stopper.join(60)
    assert stopped and stopped[0].status_code == 200, stopped
    end = stopped[0].json()
    assert (end["state"], end["stopping"]) == ("cancelled", False)
    drafts = settings.workspace / "projects" / pid / "drafts"
    assert sorted(p.name for p in drafts.iterdir()) == []
    assert client.get(f"/api/projects/{pid}").json()["draft"] is None


# J10 round 2 (2026-11-30, BUG-4): reader 1's key goes only to the same scheme, host
# and port (a scheme's default port counts as given).
def test_reader_one_key_is_shared_only_with_the_same_host_and_port() -> None:
    def choice(url: str) -> projects.ProviderChoice:
        return projects.ProviderChoice(base_url=url, model="m")

    own = projects._own_key
    local = "http://127.0.0.1:11434/v1"
    assert own(choice("http://127.0.0.1:1234/v1"), None, "k", local) is None
    assert own(choice("http://127.0.0.1:11434/v1"), None, "k", local) == "k"
    https = "https://api.ai.it.ufl.edu/v1"
    assert own(choice("https://api.ai.it.ufl.edu:443/v1"), None, "k", https) == "k"
    assert own(choice("http://api.ai.it.ufl.edu/v1"), None, "k", https) is None


# J10 round 3 (live test 2026-11-30 BUG-3): a reader model whose name marks it as no
# chat model is refused 409 model_not_chat before any job is queued.
@pytest.mark.parametrize(
    "body",
    [
        {"provider": {"base_url": NAVIGATOR_URL, "model": "text-embedding-3-small"}},
        {"second": {"base_url": NAVIGATOR_URL, "model": "whisper-1"}},
        {"tiebreak": {"base_url": NAVIGATOR_URL, "model": "flux-1-schnell"}},
    ],
)
def test_a_non_chat_reader_model_is_refused_before_the_job_is_queued(
    client: TestClient, pieces_model: list[str], body: dict[str, Any]
) -> None:
    pid = str(client.post("/api/projects", json={"title": "SB 1730"}).json()["id"])
    files = {"file": ("sb1730.html", BILL.read_bytes(), "text/html")}
    assert client.post(f"/api/projects/{pid}/bill", files=files).status_code == 201
    response = client.post(f"/api/projects/{pid}/compile", json=body)
    assert response.status_code == 409, response.text
    assert response.json()["code"] == "model_not_chat"
    assert "not a chat model" in response.json()["reason"]
    assert client.get("/api/jobs", params={"project_id": pid}).json() == []
    assert pieces_model == []
