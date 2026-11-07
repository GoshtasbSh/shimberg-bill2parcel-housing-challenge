"""Tests for the run routes: create with blocking reasons, list, detail, results, diff,
the full input check, publish and archive.

Session 08 made them. Runs use the session's synthetic parcel store, a test-owned copy
of the illustrative assumptions and a temp layers folder; a few tests hand-edit a
committed rules file or a run's counties.json to reach states the routes cannot make.
"""

import contextlib
import dataclasses
import datetime as dt
import hashlib
import json
import shutil
import threading
import time
from collections.abc import Callable, Iterator
from pathlib import Path
from typing import Any

import pytest
import yaml
from b2p.assumptions import load_assumptions
from b2p.compiler.assemble import serialize_draft
from b2p.draws import draws_max
from b2p.manifests import RunManifest, footer_line, load_layer
from b2p.rules import RulesFile, load_rules, rules_hash
from b2p.runnames import DEFAULT_SCENARIOS
from b2p_api import review, runs, store
from b2p_api.app import RECORDINGS, SAMPLE_LABEL, Refusal, Settings, create_app
from b2p_api.store import RulesVersion
from fastapi.testclient import TestClient
from synth_store import write_illustrative_assumptions

Waiter = Callable[..., dict[str, Any]]
RUN = {"benchmarks": list(DEFAULT_SCENARIOS), "draws": 16, "seed": 3}
FAKE_DATE = "2001-02-03"


@pytest.fixture
def settings(
    settings: Settings,
    sample_store: Path,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> Settings:
    """The conftest settings on the sample store, with a test-owned assumptions file."""
    folder = tmp_path / "assumptions"
    folder.mkdir()
    assumptions = write_illustrative_assumptions(folder / "illustrative.yaml")
    monkeypatch.setenv("B2P_DATA_DIR", str(sample_store))
    return dataclasses.replace(
        settings,
        data_dir=sample_store,
        assumptions=assumptions,
        recordings_dir=RECORDINGS,
    )


@pytest.fixture(autouse=True)
def _helpers(
    layers_copy: Path,
    project_maker: Callable[[TestClient], str],
    job_waiter: Waiter,
) -> None:
    """Fill the temp layers folder and bind the conftest helpers for this module."""
    global make_run_project, wait_job
    make_run_project, wait_job = project_maker, job_waiter


make_run_project: Callable[[TestClient], str]
wait_job: Waiter


@contextlib.contextmanager
def app_client(s: Settings, monkeypatch: pytest.MonkeyPatch) -> Iterator[TestClient]:
    """A client for other settings (the engine folder variables follow them)."""
    monkeypatch.setenv("B2P_DATA_DIR", str(s.data_dir))
    with TestClient(
        create_app(s), base_url="http://127.0.0.1", headers={"X-B2P-Client": "app"}
    ) as client:
        yield client


def start_run(client: TestClient, pid: str, **body: Any) -> dict[str, Any]:
    response = client.post(f"/api/projects/{pid}/runs", json={**RUN, **body})
    assert response.status_code == 202, response.text
    job: dict[str, Any] = response.json()
    return job


def run_done(client: TestClient, pid: str, **body: Any) -> str:
    job = wait_job(client, start_run(client, pid, **body)["id"])
    assert job["state"] == "done", job
    return str(job["result"]["run_id"])


def run_folder(s: Settings, pid: str, run_id: str) -> Path:
    return store.project_dir(s, pid) / "runs" / run_id


@pytest.fixture
def hold_worker(client: TestClient) -> Iterator[Callable[[], threading.Event]]:
    """Return a function that queues a job keeping the one worker busy until its
    event is set; every event is set at teardown, before the client stops."""
    events: list[threading.Event] = []

    def hold() -> threading.Event:
        release = threading.Event()
        events.append(release)

        def wait(_: object) -> dict[str, str]:
            release.wait(30)
            return {}

        client.app.state.runner.submit("calibrate", None, wait)  # type: ignore[attr-defined]
        return release

    yield hold
    for event in events:
        event.set()


def hand_commit(
    s: Settings, pid: str, version: str, change: Callable[[dict[str, Any]], None]
) -> None:
    """Write a committed version by hand from 1.0.0 with change applied (a workspace
    edited outside the API, the only way to get a file the commit route refuses)."""
    with store.project_lock(pid):
        project = store.read_project(s, pid)
        data = load_rules(review.committed_path(s, project, "1.0.0")).model_dump(
            mode="json"
        )
        change(data)
        data["version"] = version
        rf = RulesFile.model_validate(data)
        name = f"{pid}-{version}.yaml"
        store.write_text(
            store.project_dir(s, pid) / "rules" / name, serialize_draft(rf)
        )
        project.rules_versions.append(
            RulesVersion(
                version=version,
                hash=rules_hash(rf),
                file=f"rules/{name}",
                note="edited by hand",
                committed_at=dt.datetime.now(dt.UTC),
                reviewer=None,
            )
        )
        store.save_project(s, project)


def all_pending(data: dict[str, Any]) -> None:
    for rule in data["rules"]:
        rule["status"] = "pending"


def refused(response: Any, status: int, code: str) -> dict[str, Any]:
    assert response.status_code == status, response.text
    body: dict[str, Any] = response.json()
    assert body["code"] == code, body
    return body


def no_estimate(s: Settings, pid: str, run_id: str, scenario: str) -> str:
    """Hand-edit one county row of a run to carry a no-estimate reason."""
    path = run_folder(s, pid, run_id) / "counties.json"
    rows = json.loads(path.read_text(encoding="utf-8"))
    reason = "3 of 3 in-scope parcels have no estimate: test exemption"
    for row in rows:
        if row["scenario"] == scenario:
            row.update(
                median=None,
                p10=None,
                p90=None,
                bill=None,
                today=None,
                no_estimate_reason=reason,
            )
    path.write_text(json.dumps(rows), encoding="utf-8")
    return reason


def test_a_run_is_queued_then_done_and_its_results_can_be_read(
    client: TestClient, run_project: str
) -> None:
    pid = run_project
    job = start_run(client, pid)
    assert (job["kind"], job["state"], job["position"]) == ("run", "queued", 1)
    done = wait_job(client, job["id"])
    assert done["state"] == "done", done
    assert done["result"]["rules_version"] == "1.0.0"
    assert done["steps"], "the engine timing lines become steps"
    run_id = done["result"]["run_id"]
    detail = client.get(f"/api/projects/{pid}/runs/{run_id}").json()
    assert detail["manifest"]["run_id"] == run_id
    assert detail["manifest"]["scenarios"] == [pid, *DEFAULT_SCENARIOS]
    assert (detail["status"], detail["stale"], detail["label"]) == (
        "unpublished",
        False,
        SAMPLE_LABEL,
    )
    assert sorted(r["scenario"] for r in detail["state"]) == sorted(
        [pid, *DEFAULT_SCENARIOS]
    )
    counties = client.get(f"/api/projects/{pid}/runs/{run_id}/counties?scenario={pid}")
    assert [c["county_fips"] for c in counties.json()] == ["12001"]
    funnel = client.get(
        f"/api/projects/{pid}/runs/{run_id}/funnel?scenario=adu-benchmark"
    )
    assert funnel.status_code == 200 and funnel.json()[0]["count"] > 0


def test_a_run_manifest_records_the_layer_snapshots_of_settings_layers_dir(
    client: TestClient, settings: Settings, run_project: str
) -> None:
    path = settings.layers_dir / "fake-points" / "manifest.yaml"
    manifest = yaml.safe_load(path.read_text(encoding="utf-8"))
    manifest["status"] = "connected"
    manifest["snapshot"] = {"date": FAKE_DATE, "sha256": "a" * 64, "rows": 3}
    path.write_text(yaml.safe_dump(manifest), encoding="utf-8")
    repo_dates = {
        str(m.snapshot.date)
        for p in (Path(runs.__file__).parents[2] / "layers").glob("*/manifest.yaml")
        if (m := load_layer(p)).snapshot
    }
    assert FAKE_DATE not in repo_dates
    run_id = run_done(client, run_project)
    snaps = client.get(f"/api/projects/{run_project}/runs/{run_id}").json()["manifest"][
        "layer_snapshots"
    ]
    expected = sorted(
        (m.id, str(m.snapshot.date))
        for p in settings.layers_dir.glob("*/manifest.yaml")
        if (m := load_layer(p)).snapshot and m.status != "proposed"
    )
    assert sorted((s["id"], s["date"]) for s in snaps) == expected
    assert ("fake-points", FAKE_DATE) in expected


def test_a_run_without_a_rules_version_runs_the_version_that_was_latest_at_submit(
    client: TestClient,
    run_project: str,
    hold_worker: Callable[[], threading.Event],
) -> None:
    pid = run_project
    release = hold_worker()
    job = start_run(client, pid)
    base = client.get(f"/api/projects/{pid}/draft").json()["hash"]
    body = {"version": "1.0.1", "note": "later", "reviewer": "R", "base_hash": base}
    assert (
        client.post(f"/api/projects/{pid}/rules/commit", json=body).status_code == 201
    )
    release.set()
    done = wait_job(client, job["id"])
    assert done["state"] == "done", done
    assert done["result"]["rules_version"] == "1.0.0"
    run_id = done["result"]["run_id"]
    detail = client.get(f"/api/projects/{pid}/runs/{run_id}").json()
    assert detail["manifest"]["rules"]["version"] == "1.0.0"
    listed = client.get(f"/api/projects/{pid}/runs").json()
    assert f"rules {pid} 1.0.0" in listed[0]["footer"]


def test_draws_above_simulation_draws_max_are_refused_before_queueing(
    client: TestClient, settings: Settings, run_project: str
) -> None:
    most = draws_max(load_assumptions(settings.assumptions))
    url = f"/api/projects/{run_project}/runs"
    body = refused(
        client.post(url, json={**RUN, "draws": most + 1}), 400, "too_many_draws"
    )
    assert f"{most:,}" in body["reason"]
    refused(client.post(url, json={**RUN, "draws": 0}), 422, "bad_request")
    refused(client.post(url, json={**RUN, "seed": -1}), 422, "bad_request")
    refused(client.post(url, json={**RUN, "benchmarks": ["nope"]}), 422, "bad_request")
    jobs = client.get(f"/api/jobs?project_id={run_project}").json()
    assert [j["kind"] for j in jobs] == ["compile"]


def test_a_scenario_that_is_not_in_the_run_manifest_is_refused_with_no_scenario(
    client: TestClient, run_project: str
) -> None:
    pid = run_project
    only_bill = run_done(client, pid, benchmarks=[])
    run_done(client, pid, benchmarks=["adu-benchmark"])
    for value in ("../x", "adu-benchmark/../..", "adu-benchmark"):
        for route in ("counties", "funnel"):
            response = client.get(
                f"/api/projects/{pid}/runs/{only_bill}/{route}",
                params={"scenario": value},
            )
            body = refused(response, 400, "no_scenario")
            assert body["items"] == [pid]


def test_a_run_with_pending_rules_is_refused_with_run_blocked_and_the_pending_list(
    client: TestClient, settings: Settings, run_project: str
) -> None:
    hand_commit(settings, run_project, "1.0.1", all_pending)
    response = client.post(f"/api/projects/{run_project}/runs", json=RUN)
    body = refused(response, 409, "run_blocked")
    assert body["reason"] == "This run cannot start yet."
    assert "rules_pending: rule r001 is pending review" in body["items"]
    assert sum(i.startswith("rules_pending: ") for i in body["items"]) == 6


def test_a_run_without_a_committed_version_is_refused(client: TestClient) -> None:
    pid = client.post("/api/projects", json={"title": "Empty"}).json()["id"]
    body = refused(
        client.post(f"/api/projects/{pid}/runs", json=RUN), 409, "run_blocked"
    )
    assert [i for i in body["items"] if i.startswith("no_version: ")]
    assert client.get(f"/api/jobs?project_id={pid}").json() == []


def test_a_hypothetical_mandate_without_a_translation_table_blocks_the_run(
    client: TestClient, settings: Settings, run_project: str
) -> None:
    def mandate(data: dict[str, Any]) -> None:
        data["scenario_type"] = "hypothetical_mandate"
        data["translation_table"] = None

    hand_commit(settings, run_project, "2.0.0", mandate)
    response = client.post(f"/api/projects/{run_project}/runs", json=RUN)
    body = refused(response, 409, "run_blocked")
    assert body["items"] == [
        "rules_not_runnable: hypothetical_mandate needs a non-empty translation_table"
    ]


def test_a_run_after_a_layer_folder_is_deleted_is_refused_with_the_dependents_list(
    client: TestClient, settings: Settings, run_project: str
) -> None:
    shutil.rmtree(settings.layers_dir / "counties-census")
    response = client.post(f"/api/projects/{run_project}/runs", json=RUN)
    body = refused(response, 409, "run_blocked")
    (line,) = body["items"]
    assert line.startswith("layer_blocked: layer counties-census is missing; ")
    assert "steps that used it: " in line and "assumption keys that cite it" in line


def test_a_layer_removed_through_the_api_marks_existing_runs_stale(
    client: TestClient, run_project: str
) -> None:
    pid = run_project
    run_id = run_done(client, pid)
    assert client.get(f"/api/projects/{pid}/runs").json()[0]["stale"] is False
    assert client.delete("/api/layers/counties-census").status_code == 200
    listed = client.get(f"/api/projects/{pid}/runs").json()[0]
    assert listed["stale"] is True
    assert any("counties-census" in r for r in listed["stale_reasons"])
    detail = client.get(f"/api/projects/{pid}/runs/{run_id}").json()
    assert (
        detail["stale"] is True and detail["stale_reasons"] == listed["stale_reasons"]
    )
    body = refused(
        client.post(f"/api/projects/{pid}/runs", json=RUN), 409, "run_blocked"
    )
    assert body["items"][0].startswith(
        "layer_blocked: layer counties-census was removed"
    )


def test_all_blocking_reasons_are_listed_together(
    settings: Settings, monkeypatch: pytest.MonkeyPatch
) -> None:
    s = dataclasses.replace(settings, counties=(11, 13))
    with app_client(s, monkeypatch) as client:
        pid = make_run_project(client)
        hand_commit(s, pid, "1.0.1", all_pending)
        shutil.rmtree(s.layers_dir / "counties-census")
        response = client.post(
            f"/api/projects/{pid}/runs", json={**RUN, "counties": [11, 13]}
        )
        body = refused(response, 409, "run_blocked")
    codes = [item.split(":", 1)[0] for item in body["items"]]
    assert codes == ["rules_pending"] * 6 + ["layer_blocked", "no_parcels"]
    assert body["items"][-1] == "no_parcels: county 13 has no parcels in the store"


def test_a_run_before_the_store_is_built_is_refused_with_no_store(
    settings: Settings, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    empty = tmp_path / "empty-data"
    empty.mkdir()
    s = dataclasses.replace(settings, data_dir=empty)
    with app_client(s, monkeypatch) as client:
        pid = make_run_project(client)
        body = refused(
            client.post(f"/api/projects/{pid}/runs", json=RUN), 409, "run_blocked"
        )
        jobs = client.get(f"/api/jobs?project_id={pid}").json()
    assert [i.split(":", 1)[0] for i in body["items"]] == ["no_store"]
    assert [j["kind"] for j in jobs] == ["compile"]
    assert not (store.project_dir(s, pid) / "runs").exists()


def test_a_run_for_a_county_missing_from_the_store_is_refused_before_queueing(
    settings: Settings, monkeypatch: pytest.MonkeyPatch
) -> None:
    s = dataclasses.replace(settings, counties=(11, 13))
    with app_client(s, monkeypatch) as client:
        pid = make_run_project(client)
        response = client.post(
            f"/api/projects/{pid}/runs", json={**RUN, "counties": [13]}
        )
        body = refused(response, 409, "run_blocked")
        jobs = client.get(f"/api/jobs?project_id={pid}").json()
    assert body["items"] == ["no_parcels: county 13 has no parcels in the store"]
    assert [j["kind"] for j in jobs] == ["compile"]
    assert not (store.project_dir(s, pid) / "runs").exists()


def test_a_county_outside_the_sample_counties_is_refused(
    client: TestClient, run_project: str
) -> None:
    for counties in ([12], [11, 77], [99]):
        response = client.post(
            f"/api/projects/{run_project}/runs", json={**RUN, "counties": counties}
        )
        refused(response, 400, "county_not_allowed")
    refused(
        client.post(f"/api/projects/{run_project}/runs", json={**RUN, "counties": []}),
        422,
        "bad_request",
    )


def test_two_runs_back_to_back_show_position_2_and_never_overlap(
    client: TestClient, run_project: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    spans: list[tuple[float, float]] = []
    real = runs.run_simulation

    def timed(*args: Any, **kwargs: Any) -> Path:
        start = time.monotonic()
        try:
            return real(*args, **kwargs)
        finally:
            spans.append((start, time.monotonic()))

    monkeypatch.setattr(runs, "run_simulation", timed)
    first = start_run(client, run_project)
    second = start_run(client, run_project, seed=4)
    assert second["position"] == 2
    for job in (first, second):
        assert wait_job(client, job["id"])["state"] == "done"
    (a_start, a_end), (b_start, b_end) = sorted(spans)
    assert a_end <= b_start


def test_a_layer_removed_while_a_run_is_queued_fails_that_run_with_the_blockers(
    client: TestClient,
    settings: Settings,
    run_project: str,
    hold_worker: Callable[[], threading.Event],
) -> None:
    release = hold_worker()
    job = start_run(client, run_project)
    assert client.delete("/api/layers/counties-census").status_code == 200
    release.set()
    failed = wait_job(client, job["id"])
    assert failed["state"] == "failed"
    assert failed["error"]["code"] == "run_blocked"
    assert failed["error"]["items"][0].startswith(
        "layer_blocked: layer counties-census was removed"
    )
    assert not (store.project_dir(settings, run_project) / "runs").exists()


def test_runs_are_listed_newest_first_with_the_manifest_footer(
    client: TestClient, settings: Settings, run_project: str
) -> None:
    pid = run_project
    first = run_done(client, pid)
    second = run_done(client, pid, seed=4)
    listed = client.get(f"/api/projects/{pid}/runs").json()
    assert [r["run_id"] for r in listed] == [second, first]
    path = run_folder(settings, pid, second) / "manifest.json"
    manifest = RunManifest.model_validate_json(path.read_bytes())
    assert listed[0]["footer"] == footer_line(manifest)
    assert listed[0]["scenarios"] == [pid, *DEFAULT_SCENARIOS]
    assert (listed[0]["counties"], listed[0]["status"]) == ([11], "unpublished")


def test_counties_returns_county_results_and_no_estimate_counties_keep_their_reason(
    client: TestClient, settings: Settings, run_project: str
) -> None:
    pid = run_project
    run_id = run_done(client, pid)
    reason = no_estimate(settings, pid, run_id, "adu-benchmark")
    url = f"/api/projects/{pid}/runs/{run_id}/counties"
    (row,) = client.get(url, params={"scenario": "adu-benchmark"}).json()
    assert (row["median"], row["no_estimate_reason"]) == (None, reason)
    (bill,) = client.get(url, params={"scenario": pid}).json()
    assert bill["scenario"] == pid and bill["median"] is not None


def test_diff_gives_per_scenario_and_per_county_deltas_between_two_runs(
    client: TestClient, settings: Settings, run_project: str
) -> None:
    pid = run_project
    a = run_done(client, pid)
    b = run_done(client, pid, seed=4, benchmarks=list(DEFAULT_SCENARIOS[:4]))
    response = client.get(f"/api/projects/{pid}/runs/{a}/diff", params={"against": b})
    assert response.status_code == 200, response.text
    diff = response.json()
    assert (diff["run_id"], diff["against"]) == (a, b)
    # Lines read from the other run's value to this run's, like the deltas.
    assert "seed: 4 -> 3" in diff["manifest_changes"]
    assert diff["only_in_run"] == ["transit-benchmark"]
    assert diff["only_in_against"] == []

    def read(run_id: str, name: str) -> Any:
        return json.loads((run_folder(settings, pid, run_id) / name).read_text())

    state_a = {r["scenario"]: r for r in read(a, "state.json")}
    state_b = {r["scenario"]: r for r in read(b, "state.json")}
    assert [d["scenario"] for d in diff["scenarios"]] == [pid, *DEFAULT_SCENARIOS[:4]]
    for d in diff["scenarios"]:
        for key in ("median", "p10", "p90"):
            assert d[key] == state_a[d["scenario"]][key] - state_b[d["scenario"]][key]
    counties_b = {r["scenario"]: r for r in read(b, "counties.json")}
    for d in diff["counties"]:
        other = counties_b[d["scenario"]]
        mine = next(
            r for r in read(a, "counties.json") if r["scenario"] == d["scenario"]
        )
        assert d["median"] == mine["median"] - other["median"]
        assert (
            d["parcels_affected"]
            == mine["parcels_affected"] - other["parcels_affected"]
        )
        assert d["note"] is None
    same = client.get(f"/api/projects/{pid}/runs/{a}/diff", params={"against": a})
    assert all(d["median"] == 0 for d in same.json()["scenarios"])
    assert same.json()["manifest_changes"] == []


def test_diff_with_a_no_estimate_county_gives_null_deltas_not_zero(
    client: TestClient, settings: Settings, run_project: str
) -> None:
    pid = run_project
    a = run_done(client, pid)
    b = run_done(client, pid, seed=4)
    reason = no_estimate(settings, pid, b, "adu-benchmark")
    diff = client.get(
        f"/api/projects/{pid}/runs/{a}/diff", params={"against": b}
    ).json()
    (row,) = [d for d in diff["counties"] if d["scenario"] == "adu-benchmark"]
    for key in ("median", "p10", "p90", "parcels_affected", "newly_feasible"):
        assert row[key] is None
    assert reason in row["note"]


def test_publishing_a_run_unpublishes_the_previous_one(
    client: TestClient, run_project: str
) -> None:
    pid = run_project
    a = run_done(client, pid)
    b = run_done(client, pid, seed=4)
    first = client.post(f"/api/projects/{pid}/runs/{a}/publish")
    assert first.status_code == 200 and first.json()["status"] == "published"
    assert client.post(f"/api/projects/{pid}/runs/{b}/publish").json()["status"] == (
        "published"
    )
    status = {
        r["run_id"]: r["status"] for r in client.get(f"/api/projects/{pid}/runs").json()
    }
    assert status == {a: "unpublished", b: "published"}
    assert client.get(f"/api/projects/{pid}").json()["published_run_id"] == b


def test_archiving_the_published_run_clears_the_published_id(
    client: TestClient, run_project: str
) -> None:
    pid = run_project
    a = run_done(client, pid)
    client.post(f"/api/projects/{pid}/runs/{a}/publish")
    archived = client.post(f"/api/projects/{pid}/runs/{a}/archive")
    assert archived.status_code == 200 and archived.json()["status"] == "archived"
    project = client.get(f"/api/projects/{pid}").json()
    assert (project["published_run_id"], project["archived_run_ids"]) == (None, [a])


def test_publishing_an_archived_run_is_refused(
    client: TestClient, run_project: str
) -> None:
    pid = run_project
    a = run_done(client, pid)
    client.post(f"/api/projects/{pid}/runs/{a}/archive")
    refused(client.post(f"/api/projects/{pid}/runs/{a}/publish"), 409, "run_archived")
    assert client.get(f"/api/projects/{pid}").json()["published_run_id"] is None


def test_publishing_a_run_folder_missing_a_result_file_is_refused(
    client: TestClient, settings: Settings, run_project: str
) -> None:
    pid = run_project
    a = run_done(client, pid)
    (run_folder(settings, pid, a) / "state.json").unlink()
    refused(client.post(f"/api/projects/{pid}/runs/{a}/publish"), 409, "run_incomplete")


def test_publish_does_not_change_the_frozen_manifest_file(
    client: TestClient, settings: Settings, run_project: str
) -> None:
    pid = run_project
    a = run_done(client, pid)
    path = run_folder(settings, pid, a) / "manifest.json"
    before = hashlib.sha256(path.read_bytes()).hexdigest()
    assert client.post(f"/api/projects/{pid}/runs/{a}/publish").status_code == 200
    assert client.post(f"/api/projects/{pid}/runs/{a}/archive").status_code == 200
    assert hashlib.sha256(path.read_bytes()).hexdigest() == before
    assert json.loads(path.read_text())["status"] == "unpublished"


def test_a_run_id_with_traversal_characters_gives_404_without_touching_the_disk(
    client: TestClient,
    settings: Settings,
    run_project: str,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def no_disk(*args: object, **kwargs: object) -> None:
        raise AssertionError("the disk was read")

    monkeypatch.setattr(runs, "read_manifest", no_disk)
    project = store.read_project(settings, run_project)
    for bad in ("../x", "../../project.json", "a" * 63 + "g", ""):
        with pytest.raises(Refusal) as caught:
            runs.run_dir(settings, project, bad)
        assert caught.value.error.code == "no_run"
    for bad in ("...", "a..b", "A" * 64):
        for tail in ("", "/counties?scenario=x", "/check", "/diff?against=x"):
            response = client.get(f"/api/projects/{run_project}/runs/{bad}{tail}")
            refused(response, 404, "no_run")
        refused(
            client.post(f"/api/projects/{run_project}/runs/{bad}/publish"),
            404,
            "no_run",
        )


def test_run_ids_other_than_64_lowercase_hex_give_404_before_any_path_is_built(
    client: TestClient,
    settings: Settings,
    run_project: str,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Session V04 (ARCH-4): a run id is the run hash, 64 lowercase hex characters."""
    project = store.read_project(settings, run_project)
    built: list[object] = []
    real_dir = store.project_dir

    def watch(*args: object, **kwargs: object) -> Path:
        built.append(args)
        return real_dir(*args, **kwargs)  # type: ignore[arg-type]

    monkeypatch.setattr(store, "project_dir", watch)
    bad_ids = ("../x", "a" * 63, "a" * 65, "A" * 64, "a" * 64 + "\n", "a" * 63 + "-")
    for bad in bad_ids:
        with pytest.raises(Refusal) as caught:
            runs.run_dir(settings, project, bad)
        assert caught.value.error.code == "no_run"
        assert "with that id" in caught.value.error.reason
    assert built == []  # refused before the runs folder path was built


def test_a_symlinked_run_folder_gives_404(
    client: TestClient, settings: Settings, run_project: str
) -> None:
    pid = run_project
    real = run_done(client, pid)
    root = store.project_dir(settings, pid) / "runs"
    fake = "f" * 64
    (root / fake).symlink_to(root / real, target_is_directory=True)
    refused(client.get(f"/api/projects/{pid}/runs/{fake}"), 404, "no_run")
    listed = [r["run_id"] for r in client.get(f"/api/projects/{pid}/runs").json()]
    assert fake not in listed and real in listed


def test_a_run_folder_deleted_by_hand_is_left_out_of_the_list_and_gives_404(
    client: TestClient, settings: Settings, run_project: str
) -> None:
    pid = run_project
    a = run_done(client, pid)
    b = run_done(client, pid, seed=4)
    shutil.rmtree(run_folder(settings, pid, a))
    assert [r["run_id"] for r in client.get(f"/api/projects/{pid}/runs").json()] == [b]
    refused(client.get(f"/api/projects/{pid}/runs/{a}"), 404, "no_run")
    refused(
        client.get(f"/api/projects/{pid}/runs/{b}/diff", params={"against": a}),
        404,
        "no_run",
    )


def test_a_diff_against_a_run_of_another_project_gives_404(
    client: TestClient, run_project: str
) -> None:
    other = make_run_project(client)
    theirs = run_done(client, other)
    mine = run_done(client, run_project)
    response = client.get(
        f"/api/projects/{run_project}/runs/{mine}/diff", params={"against": theirs}
    )
    refused(response, 404, "no_run")


def test_the_full_check_reports_a_changed_input(
    client: TestClient, settings: Settings, run_project: str
) -> None:
    pid = run_project
    a = run_done(client, pid)
    url = f"/api/projects/{pid}/runs/{a}/check"
    assert client.get(url).json() == {"stale": False, "reasons": []}
    write_illustrative_assumptions(settings.assumptions, {"hard_cost_per_sqft": 120})
    check = client.get(url).json()
    assert check["stale"] is True
    assert any(r.startswith("changed assumptions: ") for r in check["reasons"])
    listed = client.get(f"/api/projects/{pid}/runs").json()[0]
    assert listed["stale"] is True
    assert any("assumptions" in r for r in listed["stale_reasons"])


# Session V04 (ARCH-4 FA2', WP1 checker M2): the same inputs are the same run, so a
# second identical run job completes with the first run's id instead of failing
# "already exists"; each job builds in a scratch folder named by its job id.
def test_a_second_identical_run_reuses_the_first_run_folder(
    client: TestClient,
    settings: Settings,
    run_project: str,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    nonces: list[str | None] = []
    real = runs.run_simulation

    def watched(*args: Any, **kwargs: Any) -> Path:
        nonces.append(kwargs.get("nonce"))
        return real(*args, **kwargs)

    monkeypatch.setattr(runs, "run_simulation", watched)
    first = start_run(client, run_project)
    first_done = wait_job(client, first["id"])
    second = start_run(client, run_project)
    second_done = wait_job(client, second["id"])
    assert first_done["state"] == second_done["state"] == "done", second_done
    assert first_done["result"]["run_id"] == second_done["result"]["run_id"]
    assert nonces == [first["id"], second["id"]]
    folder = store.project_dir(settings, run_project) / "runs"
    assert [p.name for p in folder.iterdir()] == [first_done["result"]["run_id"]]
