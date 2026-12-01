"""Tests for the review routes: the draft view, rule patches, bulk approve and commits.

Session 08 made them. Each test starts from a project whose synthetic ADU bill was
compiled offline by the fake provider; a few save a changed draft through save_draft to
reach states the routes cannot make on their own.
"""

import dataclasses
import threading
import time
from pathlib import Path
from typing import Any

import pytest
from b2p.compiler.assemble import _QUOTE_REASONS
from b2p.rules import RulesFile, load_rules
from b2p_api import review, store
from b2p_api.app import RECORDINGS, Settings
from fastapi.testclient import TestClient

BILLS = Path(__file__).resolve().parents[2] / "engine/tests/fixtures/compiler/bills"
ADU = (BILLS / "synthetic-adu.txt").read_bytes()
WHO = "Reviewer One"


@pytest.fixture
def settings(settings: Settings) -> Settings:
    """The conftest settings, pointed at the engine's committed recordings."""
    return dataclasses.replace(settings, recordings_dir=RECORDINGS)


@pytest.fixture
def pid(client: TestClient) -> str:
    """A project whose synthetic ADU bill is compiled into a draft."""
    project_id = str(
        client.post("/api/projects", json={"title": "Review"}).json()["id"]
    )
    files = {"file": ("adu.txt", ADU, "text/plain")}
    assert client.post(f"/api/projects/{project_id}/bill", files=files).status_code
    job = client.post(f"/api/projects/{project_id}/compile", json={}).json()
    end = time.monotonic() + 30
    while client.get(f"/api/jobs/{job['id']}").json()["state"] not in (
        "done",
        "failed",
    ):
        assert time.monotonic() < end
        time.sleep(0.02)
    assert client.get(f"/api/projects/{project_id}").json()["draft"] is not None
    return project_id


def draft(client: TestClient, pid: str) -> dict[str, Any]:
    response = client.get(f"/api/projects/{pid}/draft")
    assert response.status_code == 200, response.text
    body: dict[str, Any] = response.json()
    return body


def rule_of(view: dict[str, Any], rule_id: str) -> dict[str, Any]:
    found: dict[str, Any] = next(
        r for r in view["rules_file"]["rules"] if r["id"] == rule_id
    )
    return found


def patch(client: TestClient, pid: str, rule_id: str, **body: Any) -> Any:
    body.setdefault("base_hash", draft(client, pid)["hash"])
    body.setdefault("reviewer", WHO)
    return client.patch(f"/api/projects/{pid}/draft/rules/{rule_id}", json=body)


def change_draft(settings: Settings, pid: str, **rules: dict[str, Any]) -> None:
    """Save the draft with fields of named rules (file fields under _file) changed."""
    with store.project_lock(pid):
        project = store.read_project(settings, pid)
        data = review.load_draft(settings, project).model_dump(mode="json")
        data.update(rules.pop("_file", {}))
        for rule in data["rules"]:
            rule.update(rules.get(rule["id"], {}))
        review.save_draft(settings, project, RulesFile.model_validate(data))


def review_all(client: TestClient, pid: str) -> None:
    for rule in draft(client, pid)["rules_file"]["rules"]:
        assert patch(client, pid, rule["id"], action="approve").status_code == 200


def commit(client: TestClient, pid: str, version: str, **body: Any) -> Any:
    body.setdefault("base_hash", draft(client, pid)["hash"])
    body = {"version": version, "note": "first review", "reviewer": WHO, **body}
    return client.post(f"/api/projects/{pid}/rules/commit", json=body)


def test_the_draft_view_lists_rules_with_counts_and_runnable_false(
    client: TestClient, pid: str
) -> None:
    view = draft(client, pid)
    assert [r["id"] for r in view["rules_file"]["rules"]] == [
        "r001",
        "r002",
        "r003",
        "r004",
        "r005",
        "r006",
    ]
    assert view["counts"] == {"pending": 6, "approved": 0, "edited": 0, "rejected": 0}
    assert view["runnable"] is False
    assert "rule r001 is pending review" in view["problems"]
    project = client.get(f"/api/projects/{pid}").json()
    assert view["hash"] == project["draft"]["hash"]


def test_approving_a_rule_sets_status_reviewer_and_time(
    client: TestClient, pid: str
) -> None:
    response = patch(client, pid, "r002", action="approve")
    assert response.status_code == 200, response.text
    rule = rule_of(response.json(), "r002")
    assert rule["status"] == "approved"
    assert rule["reviewer"] == WHO
    assert rule["reviewed_at"] is not None
    assert response.json()["counts"]["approved"] == 1
    assert rule_of(draft(client, pid), "r002")["status"] == "approved"


def test_editing_a_rule_with_the_right_type_sets_status_edited(
    client: TestClient, pid: str
) -> None:
    response = patch(client, pid, "r002", action="edit", value=750.5)
    assert response.status_code == 200, response.text
    rule = rule_of(response.json(), "r002")
    assert (rule["status"], rule["value"], rule["unit"]) == ("edited", 750.5, "sqft")
    assert rule["reviewer"] == WHO and rule["reviewed_at"] is not None


def test_editing_an_int_field_with_a_float_is_refused_with_wrong_type(
    client: TestClient, pid: str
) -> None:
    before = draft(client, pid)
    response = patch(client, pid, "r004", action="edit", value=2.5)
    assert response.status_code == 422
    body = response.json()
    assert body["code"] == "wrong_type"
    assert body["items"] == ["rule r004 value 2.5 is not a int for mm_max_units"]
    assert draft(client, pid)["hash"] == before["hash"]


def test_editing_a_number_field_with_the_string_3_is_refused_with_wrong_type(
    client: TestClient, pid: str
) -> None:
    response = patch(client, pid, "r002", action="edit", value="3")
    assert response.status_code == 422
    assert response.json()["code"] == "wrong_type"
    assert rule_of(draft(client, pid), "r002")["value"] == 600


def test_editing_with_the_wrong_unit_is_refused_with_the_registry_unit_in_the_reason(
    client: TestClient, pid: str
) -> None:
    response = patch(client, pid, "r002", action="edit", value=700, unit="sqm")
    assert response.status_code == 422
    body = response.json()
    assert body["code"] == "wrong_type"
    assert "'sqft'" in body["reason"]
    assert any("unit 'sqm'" in line for line in body["items"])


def test_a_rule_on_an_unknown_field_is_reported_as_not_consumed_by_engine(
    client: TestClient, pid: str
) -> None:
    assert draft(client, pid)["not_consumed"] == ["land_use"]
    response = patch(client, pid, "r001", action="edit", value="any building")
    assert response.status_code == 200, response.text
    assert response.json()["not_consumed"] == ["land_use"]
    assert rule_of(response.json(), "r001")["status"] == "edited"


def test_rejecting_a_rule_requires_a_reason_and_stores_it_in_the_note(
    client: TestClient, pid: str
) -> None:
    missing = patch(client, pid, "r003", action="reject")
    assert missing.status_code == 422
    assert missing.json()["code"] == "bad_request"
    too_long = patch(client, pid, "r003", action="reject", reason="x" * 10_000)
    assert too_long.status_code == 422
    response = patch(client, pid, "r003", action="reject", reason="not in the bill")
    assert response.status_code == 200, response.text
    rule = rule_of(response.json(), "r003")
    assert rule["status"] == "rejected"
    assert rule["note"] == "reviewer rejected: not in the bill"
    assert rule["reviewer"] == WHO and rule["reviewed_at"] is not None


def test_a_reviewer_reject_reason_is_added_to_the_existing_note_not_written_over_it(
    client: TestClient, pid: str
) -> None:
    response = patch(client, pid, "r002", action="reject", reason="wrong size")
    assert response.status_code == 200, response.text
    assert rule_of(response.json(), "r002")["note"] == (
        "REVIEW FIRST: threshold; reviewer rejected: wrong size"
    )


def test_a_rule_rejected_for_a_missing_quote_cannot_be_approved(
    client: TestClient, settings: Settings, pid: str
) -> None:
    change_draft(
        settings,
        pid,
        r006={
            "status": "rejected",
            "note": "rejected: value_not_in_quote, quote_not_found",
        },
    )
    for body in ({"action": "approve"}, {"action": "edit", "value": 1}):
        response = patch(client, pid, "r006", **body)
        assert response.status_code == 409
        assert response.json()["code"] == "quote_missing"
    assert rule_of(draft(client, pid), "r006")["status"] == "rejected"


def test_a_rule_rejected_for_another_reason_can_still_be_approved(
    client: TestClient, settings: Settings, pid: str
) -> None:
    change_draft(
        settings,
        pid,
        r006={
            "status": "rejected",
            "note": "rejected: value_not_in_quote; reviewer rejected: quote_not_found",
        },
    )
    response = patch(client, pid, "r006", action="approve")
    assert response.status_code == 200, response.text
    assert rule_of(response.json(), "r006")["status"] == "approved"


def test_the_api_quote_reason_codes_equal_the_engine_set() -> None:
    assert review.QUOTE_REASONS == _QUOTE_REASONS


def test_reading_a_rules_version_that_is_not_semver_or_not_committed_is_refused_without_touching_the_disk(  # noqa: E501
    client: TestClient, pid: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    def no_disk(*args: object, **kwargs: object) -> None:
        raise AssertionError("the disk was read")

    monkeypatch.setattr(review, "read_yaml", no_disk)
    for version, status, code in (
        ("1.0", 400, "bad_request"),
        ("1.0.0-rc1", 400, "bad_request"),
        ("9.9.9", 404, "no_version"),
    ):
        response = client.get(f"/api/projects/{pid}/rules/{version}")
        assert (response.status_code, response.json()["code"]) == (status, code)
    response = client.get(f"/api/projects/{pid}/rules/../x")
    assert response.status_code == 404
    response = client.get(f"/api/projects/{pid}/rules/..%2Fx")
    assert response.status_code in (400, 404)


def test_commit_is_refused_with_the_pending_count_and_the_list_of_pending_rules(
    client: TestClient, pid: str
) -> None:
    assert patch(client, pid, "r001", action="approve").status_code == 200
    response = commit(client, pid, "1.0.0")
    assert response.status_code == 409
    body = response.json()
    assert body["code"] == "rules_pending"
    assert body["reason"] == "5 rules are still pending review."
    assert body["items"] == [f"rule r00{n} is pending review" for n in range(2, 7)]
    assert not (store.project_dir(client.app.state.settings, pid) / "rules").exists()  # type: ignore[attr-defined]


def test_approve_pending_approves_each_untouched_rule_by_default_and_says_so(
    client: TestClient, settings: Settings, pid: str
) -> None:
    """Team lead 2026-11-23: rules the reviewer neither rejects nor edits are approved
    by default at commit, each marked as such, and the changelog gives the counts."""
    assert patch(client, pid, "r001", action="approve").status_code == 200
    rejected = patch(client, pid, "r002", action="reject", reason="wrong")
    assert rejected.status_code == 200
    response = commit(client, pid, "1.0.0", approve_pending=True)
    assert response.status_code == 201, response.text
    rf = load_rules(store.project_dir(settings, pid) / response.json()["file"])
    by_id = {r.id: r for r in rf.rules}
    assert by_id["r001"].status == "approved"
    assert "approved by default" not in (by_id["r001"].note or "")
    assert by_id["r002"].status == "rejected"
    for n in range(3, 7):
        rule = by_id[f"r00{n}"]
        # BUG-26 (2026-11-30): marked default, no reviewer named for it.
        assert (rule.status, rule.approval, rule.reviewer) == (
            "approved",
            "default",
            None,
        )
        assert (rule.note or "").endswith(
            "approved by default at commit (no reviewer action)"
        )
    assert rf.changelog[-1].note == (
        "first review (approved by the reviewer 1, approved by default 4, "
        "edited 0, rejected 1)"
    )


def test_a_number_not_in_its_quote_is_never_approved_by_default(
    client: TestClient, settings: Settings, pid: str
) -> None:
    """Plan step 5 (audit 2026-11-24): a number the code could not find in its quote
    goes to the person; one the code converted from the stated unit does not."""
    change_draft(
        settings,
        pid,
        r003={"note": "flags: value_not_in_quote"},
        r004={
            "note": "stated 0.5 mi; converted by code to 804.672 m; "
            "flags: value_not_in_quote"
        },
    )
    response = commit(client, pid, "1.0.0", approve_pending=True)
    assert (response.status_code, response.json()["code"]) == (409, "rules_pending")
    assert response.json()["items"] == ["rule r003 is pending review"]
    assert patch(client, pid, "r003", action="approve").status_code == 200
    response = commit(client, pid, "1.0.0", approve_pending=True)
    assert response.status_code == 201, response.text


def test_commit_after_all_rules_are_reviewed_writes_an_immutable_version_file(
    client: TestClient, settings: Settings, pid: str
) -> None:
    review_all(client, pid)
    response = commit(client, pid, "1.0.0")
    assert response.status_code == 201, response.text
    version = response.json()
    assert version["file"] == f"rules/{pid}-1.0.0.yaml"
    assert version["version"] == "1.0.0" and version["reviewer"] == WHO
    path = store.project_dir(settings, pid) / version["file"]
    assert path.is_file()
    assert client.get(f"/api/projects/{pid}/rules").json() == [version]
    assert client.get(f"/api/projects/{pid}/rules/1.0.0").json()["version"] == "1.0.0"
    assert review.committed_path(settings, store.read_project(settings, pid)) == path


def test_the_version_record_holds_the_sha256_of_the_file_bytes(
    client: TestClient, settings: Settings, pid: str
) -> None:
    import hashlib

    review_all(client, pid)
    version = commit(client, pid, "1.0.0").json()
    path = store.project_dir(settings, pid) / version["file"]
    assert version["file_sha256"] == hashlib.sha256(path.read_bytes()).hexdigest()
    assert (
        store.read_project(settings, pid).rules_versions[0].file_sha256
        == (version["file_sha256"])
    )


def test_a_version_record_saved_without_file_sha256_loads_as_none() -> None:
    old = {
        "version": "1.0.0",
        "hash": "a",
        "file": "rules/x-1.0.0.yaml",
        "note": "n",
        "committed_at": "2026-11-01T00:00:00Z",
        "reviewer": None,
    }
    assert store.RulesVersion.model_validate(old).file_sha256 is None


def test_the_committed_file_has_the_new_version_and_a_changelog_entry_and_loads_with_load_rules(  # noqa: E501
    client: TestClient, settings: Settings, pid: str
) -> None:
    from b2p.rules import rules_hash

    review_all(client, pid)
    version = commit(client, pid, "1.2.0", note="all six reviewed").json()
    rf = load_rules(store.project_dir(settings, pid) / version["file"])
    assert rf.version == "1.2.0"
    assert rf.changelog[-1].version == "1.2.0"
    assert rf.changelog[-1].note == "all six reviewed"
    assert len(rf.changelog) == 2
    assert rules_hash(rf) == version["hash"]


def test_committing_an_existing_or_lower_version_is_refused_and_the_file_is_untouched(
    client: TestClient, settings: Settings, pid: str
) -> None:
    review_all(client, pid)
    first = commit(client, pid, "1.1.0").json()
    path = store.project_dir(settings, pid) / first["file"]
    before = (path.read_bytes(), path.stat().st_mtime_ns)
    assert patch(client, pid, "r002", action="edit", value=650).status_code == 200
    for version, code in (
        ("1.1.0", "version_exists"),
        ("1.0.9", "version_not_higher"),
        ("0.2.0", "version_not_higher"),
    ):
        response = commit(client, pid, version)
        assert (response.status_code, response.json()["code"]) == (409, code)
    for bad in ("01.1.0", "1.2.0-rc1", "1.2"):
        assert commit(client, pid, bad).status_code == 422
    assert (path.read_bytes(), path.stat().st_mtime_ns) == before
    assert [v["version"] for v in client.get(f"/api/projects/{pid}/rules").json()] == [
        "1.1.0"
    ]
    assert commit(client, pid, "1.2.0").status_code == 201


def test_two_concurrent_commits_of_the_same_version_let_exactly_one_win(
    client: TestClient, pid: str
) -> None:
    review_all(client, pid)
    base = draft(client, pid)["hash"]
    codes: list[int] = []

    def go() -> None:
        codes.append(commit(client, pid, "2.0.0", base_hash=base).status_code)

    threads = [threading.Thread(target=go) for _ in range(4)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    assert sorted(codes) == [201, 409, 409, 409]


def test_a_patch_based_on_an_old_draft_hash_is_refused_and_the_newer_edit_is_kept(
    client: TestClient, pid: str
) -> None:
    old = draft(client, pid)["hash"]
    first = patch(client, pid, "r002", action="edit", value=800, base_hash=old)
    assert first.status_code == 200, first.text
    second = patch(client, pid, "r003", action="approve", base_hash=old)
    assert second.status_code == 409
    assert second.json() == {
        "code": "draft_changed",
        "reason": review.DRAFT_CHANGED,
        "items": [],
    }
    view = draft(client, pid)
    assert rule_of(view, "r002")["value"] == 800
    assert rule_of(view, "r003")["status"] == "pending"
    assert view["hash"] == first.json()["hash"]


def test_a_hypothetical_mandate_without_a_translation_table_cannot_be_committed(
    client: TestClient, settings: Settings, pid: str
) -> None:
    review_all(client, pid)
    change_draft(settings, pid, _file={"scenario_type": "hypothetical_mandate"})
    response = commit(client, pid, "1.0.0")
    assert response.status_code == 409
    body = response.json()
    assert body["code"] == "rules_pending"
    assert body["reason"] == "The rules cannot run yet; see the list."
    assert body["items"] == ["hypothetical_mandate needs a non-empty translation_table"]


def test_patching_an_unknown_rule_id_gives_404_with_code_no_rule(
    client: TestClient, pid: str
) -> None:
    response = patch(client, pid, "r999", action="approve")
    assert (response.status_code, response.json()["code"]) == (404, "no_rule")
    slashed = patch(client, pid, "r001%2Fx", action="approve")
    assert slashed.status_code == 404


def test_an_edit_value_of_nan_or_infinity_is_refused(
    client: TestClient, pid: str
) -> None:
    base = draft(client, pid)["hash"]
    for raw in ("NaN", "1e400"):
        content = (
            f'{{"action":"edit","value":{raw},"base_hash":"{base}","reviewer":"{WHO}"}}'
        )
        response = client.patch(
            f"/api/projects/{pid}/draft/rules/r002",
            content=content,
            headers={"Content-Type": "application/json"},
        )
        assert response.status_code == 422, raw
    assert draft(client, pid)["hash"] == base


def test_a_date_field_edited_with_a_non_iso_string_is_refused_with_wrong_type(
    client: TestClient, settings: Settings, pid: str
) -> None:
    change_draft(settings, pid, r003={"field": "effective_date", "value": "2026-07-01"})
    response = patch(client, pid, "r003", action="edit", value="July 1, 2026")
    assert (response.status_code, response.json()["code"]) == (422, "wrong_type")


def test_the_draft_of_a_project_never_compiled_is_refused_with_no_draft(
    client: TestClient,
) -> None:
    project_id = client.post("/api/projects", json={"title": "Empty"}).json()["id"]
    response = client.get(f"/api/projects/{project_id}/draft")
    assert (response.status_code, response.json()["code"]) == (404, "no_draft")


# Step 7 of the extraction proof plan (2026-11-24): editing what a rule means (field,
# op, zoning limit, distance column) besides its value and unit. The reference table
# comes from the field, never typed; a zoning class must be one the engine knows.

Q = "a quote"


def _first(client: TestClient, pid: str) -> str:
    rid: str = draft(client, pid)["rules_file"]["rules"][0]["id"]
    return rid


def test_options_list_fields_ops_tables_zoning_and_distances(
    client: TestClient,
) -> None:
    response = client.get("/api/rules/options")
    assert response.status_code == 200, response.text
    body: dict[str, Any] = response.json()
    fields = {f["name"]: f for f in body["fields"]}
    # Team lead 2026-11-29: the review says which model step reads each field.
    assert fields["height_max_stories"]["step"] == "envelope"
    assert fields["height_max_stories"]["ops"] == [
        "set",
        "at_least",
        "at_most",
        "reference",
        "scale_of_reference",
    ]
    assert fields["height_max_stories"]["reference"] == "livelocal-max-height"
    assert fields["parking_cut_transit_m"]["ops"] == ["set"]
    assert "commercial" in body["zoning_classes"]
    assert "residential" in body["zoning_classes"]
    assert {d["column"] for d in body["distance_columns"]} >= {
        "walk_dist_m",
        "hub_dist_m",
    }


def test_editing_field_op_and_zoning_limit(
    client: TestClient, pid: str, settings: Any
) -> None:
    rid = _first(client, pid)
    change_draft(
        settings,
        pid,
        **{
            rid: {
                "field": "max_density_du_per_acre",
                "unit": "du per acre",
                "value": 10,
                "evidence_quote": Q,
            }
        },
    )
    response = patch(
        client,
        pid,
        rid,
        action="edit",
        field="height_max_stories",
        op="reference",
        value=None,
        zoning_classes=["commercial", "industrial", "mixed"],
    )
    assert response.status_code == 200, response.text
    rule = rule_of(response.json(), rid)
    assert (rule["field"], rule["unit"], rule["op"], rule["reference"]) == (
        "height_max_stories",
        "stories",
        "reference",
        "livelocal-max-height",
    )
    assert rule["narrowing"]["zoning_classes"] == ["commercial", "industrial", "mixed"]
    assert rule["status"] == "edited"


def test_an_unknown_zoning_class_is_refused(client: TestClient, pid: str) -> None:
    rid = _first(client, pid)
    response = patch(client, pid, rid, action="edit", zoning_classes=["downtown"])
    assert response.status_code == 422
    assert "downtown" in response.text


def test_a_reference_op_on_a_field_without_a_table_is_refused(
    client: TestClient, pid: str, settings: Any
) -> None:
    rid = _first(client, pid)
    change_draft(
        settings,
        pid,
        **{
            rid: {
                "field": "lot_coverage_max",
                "unit": "ratio",
                "value": 0.5,
                "evidence_quote": Q,
            }
        },
    )
    response = patch(client, pid, rid, action="edit", op="reference", value=None)
    assert response.status_code == 422
    assert "no local reference table" in response.text


def test_the_parking_cut_takes_its_distance_column(
    client: TestClient, pid: str, settings: Any
) -> None:
    rid = _first(client, pid)
    change_draft(
        settings,
        pid,
        **{
            rid: {
                "field": "transit_distance_m",
                "unit": "m",
                "value": 402.336,
                "evidence_quote": Q,
            }
        },
    )
    response = patch(
        client,
        pid,
        rid,
        action="edit",
        field="parking_cut_transit_m",
        distance_column="walk_dist_m",
    )
    assert response.status_code == 200, response.text
    rule = rule_of(response.json(), rid)
    assert (rule["field"], rule["distance_column"], rule["value"]) == (
        "parking_cut_transit_m",
        "walk_dist_m",
        402.336,
    )


# Live test 2026-11-30 BUG-25 item 5: an edit (or approval) may carry a reason; it is
# kept on the rule with the reviewer and time, and the committed changelog names it.
def test_an_edit_reason_is_stored_on_the_rule_and_in_the_committed_changelog(
    client: TestClient, settings: Settings, pid: str
) -> None:
    response = patch(
        client, pid, "r002", action="edit", value=650, reason="the bill says 650"
    )
    assert response.status_code == 200, response.text
    rule = rule_of(response.json(), "r002")
    assert rule["note"].endswith("reviewer edited: the bill says 650")
    assert rule["reviewer"] == WHO and rule["reviewed_at"] is not None
    same = rule_of(draft(client, pid), "r003")["value"]
    plain = patch(client, pid, "r003", action="edit", value=same)
    assert plain.status_code == 200, plain.text
    assert "reviewer edited" not in (rule_of(plain.json(), "r003")["note"] or "")
    response = commit(client, pid, "1.0.0", approve_pending=True)
    assert response.status_code == 201, response.text
    rf = load_rules(store.project_dir(settings, pid) / response.json()["file"])
    assert rf.changelog[-1].note.endswith(
        f"; reasons: r002 edited by {WHO}: the bill says 650"
    )


# Live test 2026-11-30 BUG-26: default approval is marked as such with no reviewer;
# the committed versions carry one changelog lineage; a version file a crashed commit
# left behind (never recorded) is replaced on retry, not refused; a commit held by
# rules flagged for review says what to do.
def test_a_rule_approved_by_default_names_no_reviewer_and_no_review_time(
    client: TestClient, settings: Settings, pid: str
) -> None:
    assert patch(client, pid, "r001", action="approve").status_code == 200
    response = commit(client, pid, "1.0.0", approve_pending=True)
    assert response.status_code == 201, response.text
    rf = load_rules(store.project_dir(settings, pid) / response.json()["file"])
    by_id = {r.id: r for r in rf.rules}
    assert (by_id["r001"].approval, by_id["r001"].reviewer) == (None, WHO)
    for n in range(2, 7):
        rule = by_id[f"r00{n}"]
        assert (rule.status, rule.approval) == ("approved", "default")
        assert (rule.reviewer, rule.reviewed_at) == (None, None)
    assert response.json()["reviewer"] == WHO  # the commit names who committed


def test_a_later_version_carries_the_changelog_of_the_versions_before_it(
    client: TestClient, settings: Settings, pid: str
) -> None:
    review_all(client, pid)
    assert commit(client, pid, "1.0.0", note="first").status_code == 201
    assert patch(client, pid, "r002", action="edit", value=650).status_code == 200
    second = commit(client, pid, "1.1.0", note="second")
    assert second.status_code == 201, second.text
    rf = load_rules(store.project_dir(settings, pid) / second.json()["file"])
    assert [e.version for e in rf.changelog][-2:] == ["1.0.0", "1.1.0"]
    assert [e.note for e in rf.changelog][-2:] == ["first", "second"]
    assert len({(e.version, e.note) for e in rf.changelog}) == len(rf.changelog)


def test_a_version_file_left_by_a_crashed_commit_is_replaced_on_retry(
    client: TestClient, settings: Settings, pid: str
) -> None:
    review_all(client, pid)
    rules = store.project_dir(settings, pid) / "rules"
    rules.mkdir()
    orphan = rules / f"{pid}-1.0.0.yaml"
    orphan.write_text("half a file", encoding="utf-8")
    orphan.chmod(0o444)
    response = commit(client, pid, "1.0.0")
    assert response.status_code == 201, response.text
    assert load_rules(orphan).version == "1.0.0"
    assert [v["version"] for v in client.get(f"/api/projects/{pid}/rules").json()] == [
        "1.0.0"
    ]


def test_a_commit_held_by_rules_flagged_for_review_says_approve_edit_or_reject(
    client: TestClient, settings: Settings, pid: str
) -> None:
    from b2p.compiler.answer import NEEDS_REVIEW

    view = draft(client, pid)
    log = view["rules_file"]["changelog"]
    log[0]["note"] = log[0]["note"] + f" {review.PIECES_NOTE}v7"
    change_draft(
        settings, pid, _file={"changelog": log}, r003={"note": f"{NEEDS_REVIEW}: a ban"}
    )
    response = commit(client, pid, "1.0.0", approve_pending=True)
    assert response.status_code == 409
    body = response.json()
    assert body["code"] == "rules_conflict"
    assert "approve, edit or reject each flagged rule" in body["reason"]


# J10 round 2 (2026-11-30): any person action clears a default approval; an edit
# reason keeps its own ";"; a later version lists only the reasons given since the
# version before it.
def test_a_person_acting_on_a_default_approved_rule_clears_the_default_mark(
    client: TestClient, pid: str
) -> None:
    assert commit(client, pid, "1.0.0", approve_pending=True).status_code == 201
    assert rule_of(draft(client, pid), "r003")["approval"] == "default"
    rejected = patch(client, pid, "r003", action="reject", reason="wrong")
    assert rejected.status_code == 200, rejected.text
    rule = rule_of(rejected.json(), "r003")
    assert (rule["status"], rule.get("approval")) == ("rejected", None)
    approved = patch(client, pid, "r004", action="approve")
    assert approved.status_code == 200, approved.text
    rule = rule_of(approved.json(), "r004")
    assert (rule["status"], rule.get("approval"), rule["reviewer"]) == (
        "approved",
        None,
        WHO,
    )


def test_an_edit_reason_with_a_semicolon_reaches_the_changelog_whole(
    client: TestClient, settings: Settings, pid: str
) -> None:
    why = "the bill says 650; see s.4"
    assert (
        patch(client, pid, "r002", action="edit", value=650, reason=why).status_code
        == 200
    )
    response = commit(client, pid, "1.0.0", approve_pending=True)
    assert response.status_code == 201, response.text
    rf = load_rules(store.project_dir(settings, pid) / response.json()["file"])
    assert rf.changelog[-1].note.endswith(f"r002 edited by {WHO}: {why}")


def test_a_later_version_lists_only_the_edit_reasons_given_since_the_last(
    client: TestClient, settings: Settings, pid: str
) -> None:
    assert (
        patch(client, pid, "r002", action="edit", value=650, reason="old").status_code
        == 200
    )
    assert commit(client, pid, "1.0.0", approve_pending=True).status_code == 201
    assert (
        patch(client, pid, "r004", action="edit", value=3, reason="new").status_code
        == 200
    )
    second = commit(client, pid, "1.1.0", approve_pending=True)
    assert second.status_code == 201, second.text
    rf = load_rules(store.project_dir(settings, pid) / second.json()["file"])
    last = rf.changelog[-1].note
    assert f"r004 edited by {WHO}: new" in last
    assert "r002" not in last


# J10 final round (2026-11-30): only an edit that carried a reason lists one; a later
# edit with no reason never repeats an older reason or a reject reason.
def test_an_edit_without_a_reason_lists_no_older_reason(
    client: TestClient, settings: Settings, pid: str
) -> None:
    assert (
        patch(client, pid, "r002", action="edit", value=650, reason="A").status_code
        == 200
    )
    assert patch(client, pid, "r002", action="reject", reason="B").status_code == 200
    assert patch(client, pid, "r002", action="edit", value=700).status_code == 200
    response = commit(client, pid, "1.0.0", approve_pending=True)
    assert response.status_code == 201, response.text
    rf = load_rules(store.project_dir(settings, pid) / response.json()["file"])
    assert "r002 edited" not in rf.changelog[-1].note
    assert "reasons:" not in rf.changelog[-1].note
