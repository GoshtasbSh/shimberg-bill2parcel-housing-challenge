"""These tests check that every id a route takes (project, job, layer, run, rules
version, rule) is matched whole: a trailing newline, which Python's "$" accepts with
re.match, is refused as a bad id and never echoed back. Session V32 made them (F5)."""

from __future__ import annotations

from typing import Any

import pytest
from b2p_api import jobs, layers, projects, review, store
from fastapi.testclient import TestClient

NL = "%0A"


def _no_newline(response: Any) -> dict[str, Any]:
    body: dict[str, Any] = response.json()

    def texts(x: Any) -> list[str]:
        if isinstance(x, str):
            return [x]
        if isinstance(x, dict):
            return [t for v in x.values() for t in texts(v)]
        if isinstance(x, list):
            return [t for v in x for t in texts(v)]
        return []

    assert not any("\n" in t for t in texts(body)), body
    return body


def test_a_project_id_with_a_trailing_newline_is_a_bad_id(client: TestClient) -> None:
    response = client.get(f"/api/projects/abc{NL}")
    assert response.status_code == 404, response.text
    body = _no_newline(response)
    assert body["code"] == "no_project" and "that id" in body["reason"]


def test_a_job_id_with_a_trailing_newline_is_a_bad_id(client: TestClient) -> None:
    response = client.get(f"/api/jobs/{'a' * 32}{NL}")
    assert response.status_code == 404, response.text
    body = _no_newline(response)
    assert body["code"] == "no_job" and "that id" in body["reason"]


def test_a_layer_id_with_a_trailing_newline_is_a_bad_id(client: TestClient) -> None:
    response = client.delete(f"/api/layers/counties-census{NL}")
    assert response.status_code == 404, response.text
    body = _no_newline(response)
    assert "that id" in body["reason"]


def test_a_rules_version_with_a_trailing_newline_is_refused(
    client: TestClient,
) -> None:
    pid = client.post("/api/projects", json={"title": "Ids"}).json()["id"]
    response = client.get(f"/api/projects/{pid}/rules/1.0.0{NL}")
    assert response.status_code == 400, response.text
    _no_newline(response)


def test_a_rule_id_with_a_trailing_newline_is_never_echoed(
    client: TestClient,
) -> None:
    pid = client.post("/api/projects", json={"title": "Ids"}).json()["id"]
    response = client.patch(
        f"/api/projects/{pid}/draft/rules/r001{NL}",
        json={"action": "approve", "base_hash": "0" * 64, "reviewer": "x"},
    )
    assert response.status_code in (404, 409), response.text
    _no_newline(response)


@pytest.mark.parametrize(
    ("pattern", "good"),
    [
        (store.ID_RE, "runs-1a2b"),
        (jobs.JOB_ID_RE, "a" * 32),
        (layers.LAYER_ID_RE, "counties-census"),
        (projects.STORED_RE, "bill-0123456789abcdef.pdf"),
        (projects.CODE_RE, "too_large"),
        (review.RULE_ID_RE, "r001"),
        (review.SEMVER_RE, "1.0.0"),
    ],
)
def test_every_id_pattern_takes_the_id_and_refuses_it_with_a_newline(
    pattern: Any, good: str
) -> None:
    """The routes call fullmatch; the pattern itself must refuse a trailing newline
    under fullmatch too (a lone "$" would not under match)."""
    assert pattern.fullmatch(good)
    assert not pattern.fullmatch(good + "\n")
