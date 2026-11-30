"""Tests for the question routes of the Draft rules page: the cited list grouped into
topics, and a project's skipped topics and own questions, which a pieces compile uses.

The lead wrote them first on 2026-11-25 for the question setup the team lead approved
(Figma W2a, W2c). Team lead 2026-11-25: every topic is asked by default and a user
may switch topics off; the catch-all is always asked.
"""

import json
from typing import Any

import pytest
from b2p.compiler import answer, questions
from b2p_api.app import Settings
from fastapi.testclient import TestClient
from tests.test_compile import wait
from tests.test_compile_pieces import BILL, D1, _height, pieces_model  # noqa: F401

ROUTE = "/api/projects/{}/questions"
WRITE = {"X-B2P-Client": "app"}


def _project(client: TestClient) -> str:
    return str(client.post("/api/projects", json={"title": "Q"}).json()["id"])


def test_the_cited_list_comes_in_topics_holding_every_question_once(
    client: TestClient,
) -> None:
    body = client.get("/api/questions").json()
    ids = [q["id"] for t in body["topics"] for q in t["questions"]]
    assert sorted(ids) == sorted(q.id for q in questions.load().questions)
    assert len(ids) == len(set(ids)) == 36
    assert len(body["topics"]) == 9
    parking = next(
        q for t in body["topics"] for q in t["questions"] if q["id"] == "parking"
    )
    assert "adu_parking_spaces" in parking["fields"]
    assert parking["cites"][0]["url"].startswith("https://")
    assert body["catch_all"].startswith("Does this piece")
    assert body["custom_max"] == questions.CUSTOM_MAX


def test_a_new_project_asks_every_question_and_has_no_own_questions(
    client: TestClient,
) -> None:
    pid = _project(client)
    assert client.get(ROUTE.format(pid)).json() == {"skipped": [], "custom": []}


def test_skipped_and_own_questions_are_saved_with_the_project(
    client: TestClient, settings: Settings
) -> None:
    pid = _project(client)
    body = {
        "skipped": ["parking", "accessory_dwellings"],
        "custom": [
            {"id": "custom_owner", "ask": "Owner occupancy?", "answer": "yes_no"},
            {
                "id": "custom_park",
                "ask": "ADU parking?",
                "answer": "number",
                "field": "adu_parking_spaces",
            },
        ],
    }
    r = client.put(ROUTE.format(pid), json=body, headers=WRITE)
    assert r.status_code == 200, r.text
    got = client.get(ROUTE.format(pid)).json()
    assert got["skipped"] == ["accessory_dwellings", "parking"]
    assert [c["id"] for c in got["custom"]] == ["custom_owner", "custom_park"]
    saved = settings.workspace / "projects" / pid / "questions.json"
    assert json.loads(saved.read_text())["custom"][1]["field"] == "adu_parking_spaces"


@pytest.mark.parametrize(
    "body",
    [
        {"skipped": ["not_a_question"], "custom": []},
        {"skipped": [], "custom": [{"id": "custom_x", "ask": "x?", "answer": "maybe"}]},
        {
            "skipped": [],
            "custom": [
                {"id": "custom_x", "ask": "a?", "answer": "text"},
                {"id": "custom_x", "ask": "b?", "answer": "text"},
            ],
        },
        {
            "skipped": [],
            "custom": [
                {"id": f"custom_q{n}", "ask": "a?", "answer": "text"}
                for n in range(questions.CUSTOM_MAX + 1)
            ],
        },
        {"skipped": ["custom_owner"], "custom": []},
        {"skipped": [q.id for q in questions.load().questions], "custom": []},
    ],
)
def test_a_bad_question_setup_is_refused_and_nothing_is_saved(
    client: TestClient, body: dict[str, Any]
) -> None:
    pid = _project(client)
    r = client.put(ROUTE.format(pid), json=body, headers=WRITE)
    assert r.status_code in (400, 422), r.text
    assert client.get(ROUTE.format(pid)).json() == {"skipped": [], "custom": []}


def test_a_pieces_compile_asks_own_questions_and_leaves_out_skipped_ones(
    client: TestClient,
    settings: Settings,
    pieces_model: list[str],  # noqa: F811
) -> None:
    pid = _project(client)
    files = {"file": ("sb1730.html", BILL.read_bytes(), "text/html")}
    assert client.post(f"/api/projects/{pid}/bill", files=files).status_code == 201
    body = {
        "skipped": ["parking"],
        "custom": [
            {"id": "custom_owner", "ask": "Owner occupancy?", "answer": "yes_no"}
        ],
    }
    assert client.put(ROUTE.format(pid), json=body, headers=WRITE).status_code == 200
    r = client.post(f"/api/projects/{pid}/compile", json={"one_reader": True})
    assert r.status_code == 202, r.text
    job = wait(client, r.json()["id"], timeout_s=120)
    assert job["state"] == "done", job
    log = client.get(f"/api/projects/{pid}/compile/log").json()
    assert {
        "id": "custom_owner",
        "dimension": "Your question: Owner occupancy?",
    } in log["questions"]
    assert "custom_owner" in log["coverage_table"][D1]
    assert "parking" not in log["coverage_table"][D1]
    assert answer.CATCH_ALL in log["coverage_table"][D1]


@pytest.mark.parametrize("pid", ["nosuchproject", "%2E%2E", "a..b", "x" * 300])
def test_an_unknown_or_bad_project_id_is_404_and_writes_nothing(
    client: Any, pid: str
) -> None:
    # Security review 2026-11-25: the routes resolve the project folder through
    # store.project_dir (id pattern, inside the projects root, project.json exists).
    assert client.get(f"/api/projects/{pid}/questions").status_code in (404, 422)
    r = client.put(f"/api/projects/{pid}/questions", json={"skipped": [], "custom": []})
    assert r.status_code in (404, 422)


def test_each_question_lists_its_side_conditions_for_the_review_by_question(
    client: TestClient,
) -> None:
    """Team lead 2026-11-29: the review groups rules by question, so a question also
    names the side conditions it fills (name, unit, meaning), not only model fields."""
    body = client.get("/api/questions").json()
    height = next(
        q for t in body["topics"] for q in t["questions"] if q["id"] == "height"
    )
    names = {c["name"]: c for c in height["conditions"]}
    assert "height_lookup_radius_mi" in names
    assert names["height_lookup_radius_mi"]["unit"] == "mi"
    assert names["height_lookup_radius_mi"]["meaning"]
