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
    response = client.post(f"/api/projects/{pid}/compile", json={})
    assert response.status_code == 202, response.text
    job = wait(client, response.json()["id"], timeout_s=120)
    assert job["state"] == "done", job
    return pid


def test_real_model_on_an_html_bill_compiles_in_pieces_mode(
    client: TestClient, settings: Settings, pieces_model: list[str]
) -> None:
    pid = _compiled(client)
    assert len(pieces_model) == 88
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
