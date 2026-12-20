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
import os
import shutil
import signal
import tempfile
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
                coverage_tier="excluded",  # V09: a no-estimate county is excluded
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
    # V30 (drift S01): every rules file of the run; the bill comes first.
    assert detail["manifest"]["rules"][0]["version"] == "1.0.0"
    assert len(detail["manifest"]["rules"]) > 1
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
    real = runs.simulate

    def timed(*args: Any, **kwargs: Any) -> str:
        start = time.monotonic()
        try:
            return real(*args, **kwargs)
        finally:
            spans.append((start, time.monotonic()))

    monkeypatch.setattr(runs, "simulate", timed)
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


def test_diff_gives_paired_per_draw_deltas_between_two_runs(
    client: TestClient, settings: Settings, run_project: str
) -> None:
    # V30 (WP1, D-3.1): each delta band is the band of this run minus the other per
    # draw, read from both runs' per-draw outcomes, never a difference of percentiles.
    # Checker 2026-11-16 (2): identical sides hid an API-side sort, so run B's per-draw
    # file is planted with A's draws reversed plus an offset (same frame): the pairs
    # are not comonotone, so the paired band differs from percentile subtraction.
    import numpy as np
    from b2p.outcome_draws import paired_band, read_outcome_draws, write_outcome_draws

    pid = run_project
    a = run_done(client, pid)
    b = run_done(client, pid, benchmarks=list(DEFAULT_SCENARIOS[:4]))
    da = read_outcome_draws(run_folder(settings, pid, a))
    db = read_outcome_draws(run_folder(settings, pid, b))
    assert da is not None and db is not None
    for key in db.diff:
        db.diff[key] = da.diff[key][::-1] + np.linspace(0.0, 1.0, len(da.diff[key]))
    write_outcome_draws(run_folder(settings, pid, b), db)
    response = client.get(f"/api/projects/{pid}/runs/{a}/diff", params={"against": b})
    assert response.status_code == 200, response.text
    diff = response.json()
    assert (diff["run_id"], diff["against"]) == (a, b)
    assert diff["only_in_run"] == ["transit-benchmark"]
    assert [d["scenario"] for d in diff["scenarios"]] == [pid, *DEFAULT_SCENARIOS[:4]]
    differs = False
    for d in diff["scenarios"]:
        key = (d["scenario"], "")
        got = (d["median"], d["p10"], d["p90"])
        assert got == paired_band(da.diff[key], db.diff[key])
        qa = np.percentile(da.diff[key], [50, 10, 90])
        qb = np.percentile(db.diff[key], [50, 10, 90])
        differs |= not np.allclose(got, qa - qb)
    assert differs
    counties_b = {
        r["scenario"]: r
        for r in json.loads(
            (run_folder(settings, pid, b) / "counties.json").read_text()
        )
    }
    for d in diff["counties"]:
        key = (d["scenario"], d["county_fips"])
        assert (d["median"], d["p10"], d["p90"]) == paired_band(
            da.diff[key], db.diff[key]
        )
        assert d["parcels_affected"] is not None and counties_b[d["scenario"]]
        assert d["note"] is None
    same = client.get(f"/api/projects/{pid}/runs/{a}/diff", params={"against": a})
    assert all(
        (d["median"], d["p10"], d["p90"]) == (0, 0, 0) for d in same.json()["scenarios"]
    )
    assert same.json()["manifest_changes"] == []


def test_diff_refuses_runs_of_another_metric_or_horizon(
    client: TestClient, settings: Settings, run_project: str
) -> None:
    # Checker 2026-11-16 (1): the same simulated futures but another outcome or
    # horizon would pair permits with stock, or five years with ten.
    pid = run_project
    a = run_done(client, pid)
    b = run_done(client, pid, metric="completions")
    body = refused(
        client.get(f"/api/projects/{pid}/runs/{a}/diff", params={"against": b}),
        409,
        "metric_differs",
    )
    assert "metric: completions -> permits_authorized" in body["items"]
    c = run_done(client, pid, benchmarks=list(DEFAULT_SCENARIOS[:4]))
    path = run_folder(settings, pid, c) / "manifest.json"
    m = json.loads(path.read_text(encoding="utf-8"))
    m["horizon_years"] = 10
    path.write_text(json.dumps(m), encoding="utf-8")
    refused(
        client.get(f"/api/projects/{pid}/runs/{a}/diff", params={"against": c}),
        409,
        "horizon_differs",
    )


def test_diff_refuses_runs_with_different_simulated_futures(
    client: TestClient, run_project: str
) -> None:
    # D-3.1: a cross-run diff needs the same seed and draw frame, else no per-draw pair.
    pid = run_project
    a = run_done(client, pid)
    b = run_done(client, pid, seed=4)
    body = refused(
        client.get(f"/api/projects/{pid}/runs/{a}/diff", params={"against": b}),
        409,
        "draws_differ",
    )
    assert "seed: 4 -> 3" in body["items"]


def test_diff_refuses_a_run_without_per_draw_outcomes(
    client: TestClient, settings: Settings, run_project: str
) -> None:
    from b2p.outcome_draws import OUTCOME_DRAWS_FILE

    pid = run_project
    a = run_done(client, pid)
    b = run_done(client, pid, benchmarks=list(DEFAULT_SCENARIOS[:4]))
    (run_folder(settings, pid, b) / OUTCOME_DRAWS_FILE).unlink()
    refused(
        client.get(f"/api/projects/{pid}/runs/{a}/diff", params={"against": b}),
        409,
        "no_draws",
    )


def test_a_run_written_before_v30_is_no_draws_not_draws_differ(
    client: TestClient, settings: Settings, run_project: str
) -> None:
    # Checker 2026-11-16 (3): a pre-V30 run has no frame_hash and no per-draw file.
    from b2p.outcome_draws import OUTCOME_DRAWS_FILE

    pid = run_project
    a = run_done(client, pid)
    b = run_done(client, pid, benchmarks=list(DEFAULT_SCENARIOS[:4]))
    folder = run_folder(settings, pid, b)
    (folder / OUTCOME_DRAWS_FILE).unlink()
    m = json.loads((folder / "manifest.json").read_text(encoding="utf-8"))
    m.pop("frame_hash")
    (folder / "manifest.json").write_text(json.dumps(m), encoding="utf-8")
    refused(
        client.get(f"/api/projects/{pid}/runs/{a}/diff", params={"against": b}),
        409,
        "no_draws",
    )


def test_a_per_draw_file_of_another_frame_is_refused(
    client: TestClient, settings: Settings, run_project: str
) -> None:
    # Checker 2026-11-16 (6): the file's frame_hash must equal its manifest's.
    from b2p.outcome_draws import read_outcome_draws, write_outcome_draws

    pid = run_project
    a = run_done(client, pid)
    b = run_done(client, pid, benchmarks=list(DEFAULT_SCENARIOS[:4]))
    folder = run_folder(settings, pid, b)
    d = read_outcome_draws(folder)
    assert d is not None
    write_outcome_draws(folder, dataclasses.replace(d, frame_hash="0" * 64))
    refused(
        client.get(f"/api/projects/{pid}/runs/{a}/diff", params={"against": b}),
        409,
        "draws_mismatch",
    )


def test_a_state_delta_notes_a_different_set_of_counties(
    client: TestClient, settings: Settings, run_project: str
) -> None:
    # Checker 2026-11-16 (4): when the two runs leave out different counties, the
    # state delta says so.
    pid = run_project
    a = run_done(client, pid)
    b = run_done(client, pid, benchmarks=list(DEFAULT_SCENARIOS[:4]))
    path = run_folder(settings, pid, b) / "state.json"
    rows = json.loads(path.read_text(encoding="utf-8"))
    for row in rows:
        if row["scenario"] == "adu-benchmark":
            row["excluded_counties"] = ["12001"]
    path.write_text(json.dumps(rows), encoding="utf-8")
    diff = client.get(
        f"/api/projects/{pid}/runs/{a}/diff", params={"against": b}
    ).json()
    notes = {d["scenario"]: d["note"] for d in diff["scenarios"]}
    assert "12001" in (notes["adu-benchmark"] or "")
    assert notes[pid] is None


def test_diff_with_a_no_estimate_county_gives_null_deltas_not_zero(
    client: TestClient, settings: Settings, run_project: str
) -> None:
    pid = run_project
    a = run_done(client, pid)
    b = run_done(client, pid, benchmarks=list(DEFAULT_SCENARIOS[:4]))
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
    real = runs.simulate

    # V08: the engine runs in a child process; simulate hands it these arguments.
    def watched(ctx: Any, s: Settings, args: dict[str, Any]) -> str:
        nonces.append(args["nonce"])
        return real(ctx, s, args)

    monkeypatch.setattr(runs, "simulate", watched)
    first = start_run(client, run_project)
    first_done = wait_job(client, first["id"])
    second = start_run(client, run_project)
    second_done = wait_job(client, second["id"])
    assert first_done["state"] == second_done["state"] == "done", second_done
    assert first_done["result"]["run_id"] == second_done["result"]["run_id"]
    assert nonces == [first["id"], second["id"]]
    folder = store.project_dir(settings, run_project) / "runs"
    assert [p.name for p in folder.iterdir()] == [first_done["result"]["run_id"]]


# Session V08 (ARCH-16): the run lane runs the engine in a supervised child process
# (posix_spawn, own process group, env allowlist) and can be cancelled.
PLANTED_ENV = (
    "import json, os, sys\n"
    "keys = sorted(k for k in os.environ if k != '__CF_USER_TEXT_ENCODING')\n"
    "sys.stdout.write(json.dumps({'step': ','.join(keys), 'elapsed_s': 0}) + '\\n')\n"
    "sys.stdout.write(json.dumps({'error': 'planted'}) + '\\n')\n"
)
PLANTED_SLEEPER = (
    "import json, os, sys, time\n"
    "kid = os.posix_spawn(sys.executable, [sys.executable, '-I', '-c',\n"
    "    'import time; time.sleep(60)'], {})\n"
    "step = {'step': str(kid), 'elapsed_s': 0.0}\n"
    "sys.stdout.write(json.dumps(step) + '\\n'); sys.stdout.flush()\n"
    "time.sleep(60)\n"
)


def _timing_steps(s: Settings, pid: str, out: Path) -> tuple[str, list[str]]:
    """Run the engine in this process the way the API did before V08 and return the
    run id and the timing step names logged on this thread."""
    import logging

    names: list[str] = []
    me = threading.get_ident()

    class Grab(logging.Handler):
        def emit(self, record: logging.LogRecord) -> None:
            if record.thread == me and record.msg == "%s: %.3f s":
                names.append(str(record.args[0]))  # type: ignore[index]

    project = store.read_project(s, pid)
    rules = runs.committed_path(s, project, "1.0.0")
    grab = Grab(logging.INFO)
    loggers = [logging.getLogger(n) for n in ("b2p.runs", "b2p.pipeline")]
    levels = [lg.level for lg in loggers]
    for lg in loggers:
        lg.addHandler(grab)
        lg.setLevel(logging.INFO)
    try:
        from b2p.runs import run_simulation

        folder = run_simulation(
            [11],
            [str(rules), *RUN["benchmarks"]],
            out,
            draws=RUN["draws"],
            seed=RUN["seed"],
            metric="permits_authorized",
            data=s.data_dir,
            assumptions=s.assumptions,
            nonce="0" * 32,
        )
    finally:
        for lg, level in zip(loggers, levels, strict=True):
            lg.removeHandler(grab)
            lg.setLevel(level)
    return folder.name, names


def test_a_run_job_in_a_child_process_gives_the_same_run_and_steps_as_in_process(
    client: TestClient, settings: Settings, run_project: str, tmp_path: Path
) -> None:
    job = start_run(client, run_project)
    done = wait_job(client, job["id"])
    assert done["state"] == "done", done
    run_id, names = _timing_steps(settings, run_project, tmp_path / "inproc")
    assert done["result"]["run_id"] == run_id
    assert [s["name"] for s in done["steps"]] == names
    assert all(s["state"] == "done" for s in done["steps"])
    proc = done["process"]
    assert proc["pid"] == proc["pgid"] > 0
    # V25 BN-2: the job ran in the standby prepared at submit (no argv token; its
    # leader start time proves the group at restore) or in a fresh tokened child.
    assert proc["token"] in ("", f"--b2p-job={job['id']}")
    assert proc["start"]
    out = store.project_dir(settings, run_project) / "runs"
    assert proc["out"] == str(out)
    assert proc["scratch"] == str(out / f".tmp-{run_id}-{job['id']}")


def test_a_run_child_sees_the_base_env_and_the_engine_settings(
    client: TestClient, run_project: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    for name in ("HTTPS_PROXY", "NO_PROXY", "SSL_CERT_FILE", "B2P_LLM_API_KEY"):
        monkeypatch.setenv(name, "planted")
    monkeypatch.setenv("B2P_STATEWIDE", "1")  # CLI-only A3 gate, never passed on
    # CI runners have no TMPDIR or LANG; child_env passes only names present.
    monkeypatch.setenv("TMPDIR", tempfile.gettempdir())
    monkeypatch.setenv("HOME", os.environ.get("HOME") or tempfile.gettempdir())
    engine = {
        "B2P_STATE": "fl",
        "B2P_DATA_LOCK": "/planted/data.lock",
        "B2P_DUCKDB_MEMORY_LIMIT": "1GB",
        "B2P_DUCKDB_THREADS": "2",
        "B2P_PARCELS_PER_CHUNK": "50000",
        "B2P_COUNTIES_PER_CHUNK": "1",
    }
    for name, value in engine.items():
        monkeypatch.setenv(name, value)
    monkeypatch.setenv("LANG", "en_US.UTF-8")
    monkeypatch.setattr(runs, "RUN_CHILD", PLANTED_ENV)
    done = wait_job(client, start_run(client, run_project)["id"])
    assert done["state"] == "failed", done
    keys = set(done["steps"][0]["name"].split(","))
    base = {"PATH", "HOME", "LANG", "TMPDIR", "B2P_DATA_DIR", "B2P_LAYERS_DIR"}
    # B2P_WORKSPACE reaches the child only when the API process has it set.
    assert keys - {"B2P_WORKSPACE"} == base | set(engine)


def test_a_run_child_error_line_fails_the_job_as_run_failed(
    client: TestClient, run_project: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    event = json.dumps({"error": "no such county 99\nmore"})
    code = f"import sys\nsys.stdout.write({event!r} + '\\n')\nsys.exit(3)\n"
    monkeypatch.setattr(runs, "RUN_CHILD", code)
    done = wait_job(client, start_run(client, run_project)["id"])
    assert done["state"] == "failed"
    assert done["error"]["code"] == "run_failed"
    assert done["error"]["reason"] == "No such county 99."


def test_a_run_child_that_crashes_fails_the_job_as_internal(
    client: TestClient, run_project: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(runs, "RUN_CHILD", "raise RuntimeError('boom')\n")
    done = wait_job(client, start_run(client, run_project)["id"])
    assert done["state"] == "failed"
    assert done["error"]["code"] == "internal"


def test_cancelling_a_running_run_kills_its_whole_group_and_ends_it_cancelled(
    client: TestClient,
    settings: Settings,
    run_project: str,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(runs, "RUN_CHILD", PLANTED_SLEEPER)
    job = start_run(client, run_project)
    end = time.monotonic() + 30
    while not (rec := client.get(f"/api/jobs/{job['id']}").json())["steps"]:
        assert time.monotonic() < end, rec
        time.sleep(0.01)
    grandchild = int(rec["steps"][0]["name"])
    pgid = rec["process"]["pgid"]
    response = client.post(f"/api/jobs/{job['id']}/cancel")
    assert response.status_code == 200, response.text
    assert response.json()["state"] == "cancelled"
    with pytest.raises(ProcessLookupError):
        os.killpg(pgid, 0)
    end = time.monotonic() + 5
    while True:
        try:
            os.kill(grandchild, 0)
        except ProcessLookupError:
            break
        assert time.monotonic() < end, "the grandchild outlived the cancel"
        time.sleep(0.01)
    saved = json.loads((settings.workspace / "jobs" / f"{job['id']}.json").read_text())
    assert saved["state"] == "cancelled"
    assert saved["process"]["pgid"] == pgid
    assert client.post(f"/api/jobs/{job['id']}/cancel").status_code == 409


def test_cancelling_a_queued_run_ends_it_cancelled_and_it_never_runs(
    client: TestClient,
    settings: Settings,
    run_project: str,
    hold_worker: Callable[[], threading.Event],
) -> None:
    release = hold_worker()
    job = start_run(client, run_project)
    response = client.post(f"/api/jobs/{job['id']}/cancel")
    assert response.status_code == 200, response.text
    assert response.json()["state"] == "cancelled"
    assert response.json()["process"] is None
    release.set()
    after = start_run(client, run_project, seed=9)
    assert wait_job(client, after["id"])["state"] == "done"
    again = client.get(f"/api/jobs/{job['id']}").json()
    assert again["state"] == "cancelled" and again["started_at"] is None
    runs_dir = store.project_dir(settings, run_project) / "runs"
    assert len([p for p in runs_dir.iterdir() if not p.name.startswith(".")]) == 1


# Session V08 WP2 (ARCH-16): orphans, scratch removal and the WP1 checker's bugs A-C.
FAKE_HASH = "a" * 64


def planted_scratch(ignore_term: bool = False) -> str:
    """A run child that makes its scratch .tmp-<hash>-<job id> with a draft naming
    it (as the engine does), says a 'ready' step and sleeps without a finally block,
    so only the supervisor can remove the scratch; it may ignore SIGTERM."""
    ignore = "signal.signal(signal.SIGTERM, signal.SIG_IGN)\n" if ignore_term else ""
    return (
        "import json, signal, sys, time\n"
        "from pathlib import Path\n"
        "from b2p.retention import write_draft\n"
        "args = json.loads(sys.stdin.buffer.read())\n"
        f"{ignore}"
        f"scratch = Path(args['out']) / ('.tmp-{FAKE_HASH}-' + args['nonce'])\n"
        "scratch.mkdir(parents=True)\n"
        f"write_draft(scratch, None, run_id={FAKE_HASH!r})\n"
        "sys.stdout.write(json.dumps({'step': 'ready', 'elapsed_s': 0}) + '\\n')\n"
        "sys.stdout.flush()\n"
        "time.sleep(60)\n"
    )


def wait_step(client: TestClient, job_id: str, name: str) -> dict[str, Any]:
    end = time.monotonic() + 30
    while True:
        rec: dict[str, Any] = client.get(f"/api/jobs/{job_id}").json()
        if any(s["name"] == name for s in rec["steps"]):
            return rec
        assert rec["state"] == "running" or rec["state"] == "queued", rec
        assert time.monotonic() < end, rec
        time.sleep(0.005)


def gone(pgid: int) -> bool:
    try:
        os.killpg(pgid, 0)
    except ProcessLookupError:
        return True
    except PermissionError:
        return False
    return False


def test_concurrent_cancels_of_a_running_run_answer_200_or_409_never_500(
    client: TestClient, run_project: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(runs, "RUN_CHILD", planted_scratch())
    for _ in range(3):
        job = start_run(client, run_project)
        rec = wait_step(client, job["id"], "ready")
        statuses: list[int] = []

        def cancel(job_id: str, statuses: list[int]) -> None:
            response = client.post(f"/api/jobs/{job_id}/cancel")
            statuses.append(response.status_code)

        threads = [
            threading.Thread(target=cancel, args=(job["id"], statuses))
            for _ in range(4)
        ]
        for th in threads:
            th.start()
        for th in threads:
            th.join(60)
        assert set(statuses) <= {200, 409} and 200 in statuses, statuses
        assert len(statuses) == 4
        assert gone(rec["process"]["pgid"])
        assert client.get(f"/api/jobs/{job['id']}").json()["state"] == "cancelled"


def test_a_cancel_after_the_result_line_keeps_the_published_run_done(
    client: TestClient,
    settings: Settings,
    run_project: str,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    out = store.project_dir(settings, run_project) / "runs"
    code = (
        "import json, sys, time\n"
        "from pathlib import Path\n"
        "args = json.loads(sys.stdin.buffer.read())\n"
        f"(Path(args['out']) / {FAKE_HASH!r}).mkdir(parents=True)\n"
        f"sys.stdout.write(json.dumps({{'result': {FAKE_HASH!r}}}) + '\\n')\n"
        "sys.stdout.write(json.dumps({'step': 'after', 'elapsed_s': 0}) + '\\n')\n"
        "sys.stdout.flush()\n"
        "time.sleep(60)\n"
    )
    monkeypatch.setattr(runs, "RUN_CHILD", code)
    job = start_run(client, run_project)
    wait_step(client, job["id"], "after")  # the result line came first
    response = client.post(f"/api/jobs/{job['id']}/cancel")
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["state"] == "done", body
    assert body["result"]["run_id"] == FAKE_HASH
    assert (out / FAKE_HASH).is_dir()
    again = client.post(f"/api/jobs/{job['id']}/cancel")
    assert again.status_code == 409 and again.json()["code"] == "job_ended"


@pytest.mark.parametrize(
    "result",
    ["../escape", "A" * 64, FAKE_HASH],  # traversal, not lowercase hex, no folder
)
def test_a_result_line_that_names_no_run_folder_under_out_fails_as_internal(
    client: TestClient,
    run_project: str,
    monkeypatch: pytest.MonkeyPatch,
    result: str,
) -> None:
    code = (
        "import json, sys\n"
        f"sys.stdout.write(json.dumps({{'result': {result!r}}}) + '\\n')\n"
    )
    monkeypatch.setattr(runs, "RUN_CHILD", code)
    done = wait_job(client, start_run(client, run_project)["id"])
    assert done["state"] == "failed", done
    assert done["error"]["code"] == "internal"


def test_a_result_naming_a_symlinked_folder_fails_as_internal(
    client: TestClient,
    settings: Settings,
    run_project: str,
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    out = store.project_dir(settings, run_project) / "runs"
    out.mkdir(exist_ok=True)
    (tmp_path / "elsewhere").mkdir()
    os.symlink(tmp_path / "elsewhere", out / FAKE_HASH)
    code = f"import json, sys\nprint(json.dumps({{'result': {FAKE_HASH!r}}}))\n"
    monkeypatch.setattr(runs, "RUN_CHILD", code)
    done = wait_job(client, start_run(client, run_project)["id"])
    assert done["state"] == "failed" and done["error"]["code"] == "internal", done


def test_a_run_child_ignoring_sigterm_is_sigkilled_and_its_scratch_removed(
    client: TestClient,
    settings: Settings,
    run_project: str,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(runs, "RUN_CHILD", planted_scratch(ignore_term=True))
    monkeypatch.setattr(runs.supervisor, "KILL_GRACE_S", 0.3)
    job = start_run(client, run_project)
    rec = wait_step(client, job["id"], "ready")
    out = store.project_dir(settings, run_project) / "runs"
    scratch = out / f".tmp-{FAKE_HASH}-{job['id']}"
    assert rec["process"]["scratch"] == str(scratch)
    assert scratch.is_dir()
    response = client.post(f"/api/jobs/{job['id']}/cancel")
    assert response.status_code == 200 and response.json()["state"] == "cancelled"
    assert gone(rec["process"]["pgid"])
    assert not scratch.exists()
    assert not [p for p in out.iterdir() if p.name.startswith(".tmp-")]


def test_the_job_record_names_the_child_before_the_child_reads_its_arguments(
    client: TestClient, run_project: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    code = (
        "import json, os, sys\n"
        "from pathlib import Path\n"
        "args = json.loads(sys.stdin.buffer.read())\n"
        "jobs = Path(args['out']).parents[2] / 'jobs'\n"
        "rec = json.loads((jobs / (args['nonce'] + '.json')).read_text())\n"
        "seen = rec['process']['pid'] == os.getpid() and rec['state'] == 'running'\n"
        "print(json.dumps({'step': f'saved={seen}', 'elapsed_s': 0}))\n"
        "print(json.dumps({'error': 'planted'}))\n"
    )
    monkeypatch.setattr(runs, "RUN_CHILD", code)
    done = wait_job(client, start_run(client, run_project)["id"])
    assert [s["name"] for s in done["steps"]] == ["saved=True"], done


def test_sigterm_mid_real_run_runs_its_finally_and_the_scratch_is_gone(
    client: TestClient,
    settings: Settings,
    run_project: str,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # The supervisor's own removal is switched off: the run child's finally alone
    # must remove the scratch (FA2', the SIGTERM handler of child_code).
    monkeypatch.setattr(runs.JobContext, "drop_scratch", lambda self: None)
    out = store.project_dir(settings, run_project) / "runs"
    job = start_run(client, run_project, draws=4000, seed=11)
    end = time.monotonic() + 60
    scratch = None
    while scratch is None:
        assert time.monotonic() < end, "no scratch seen"
        with contextlib.suppress(FileNotFoundError):
            for entry in os.scandir(out):
                name = entry.name
                ours = name.startswith(".tmp-") and name.endswith(job["id"])
                if ours and os.path.exists(os.path.join(entry.path, "run.json")):
                    scratch = Path(entry.path)
        time.sleep(0.001)
    pgid = client.get(f"/api/jobs/{job['id']}").json()["process"]["pgid"]
    os.killpg(pgid, signal.SIGTERM)
    done = wait_job(client, job["id"])
    assert gone(pgid)
    assert done["state"] in ("failed", "done"), done
    if done["state"] == "failed":  # stopped mid-run: its finally removed the scratch
        assert not scratch.exists()
        assert not [p for p in out.iterdir() if p.name.startswith(".tmp-")]
    else:  # the run won the race: published, scratch moved into place
        assert not scratch.exists()
        pytest.skip("the run published before SIGTERM arrived; raise draws")


def test_cancelling_one_of_two_identical_concurrent_runs_leaves_the_other_to_publish(
    client: TestClient,
    settings: Settings,
    run_project: str,
    tmp_path: Path,
) -> None:
    project = store.read_project(settings, run_project)
    out = store.project_dir(settings, run_project) / "runs"
    args = {
        "counties": [11],
        "scenarios": [str(runs.committed_path(settings, project, "1.0.0"))]
        + list(RUN["benchmarks"]),
        "out": str(out),
        "draws": 4000,
        "seed": 5,
        "metric": "permits_authorized",
        "data": str(settings.data_dir),
        "assumptions": str(settings.assumptions),
    }
    from b2p_api.jobs import JobRunner

    other = JobRunner(dataclasses.replace(settings, workspace=tmp_path / "ws2"))
    other.start()
    main = client.app.state.runner  # type: ignore[attr-defined]
    try:

        def work(ctx: Any) -> dict[str, str]:
            return {
                "run_id": runs.simulate(ctx, settings, {**args, "nonce": ctx.job_id})
            }

        a = main.submit("run", run_project, work)
        b = other.submit("run", run_project, work)

        def scratch_on_disk(job_id: str) -> str | None:
            # A run's scratch is made when it starts: .tmp-<run hash>-<job id> (V04).
            here = (
                [p for p in out.glob(f".tmp-*-{job_id}") if p.is_dir()]
                if (out.is_dir())
                else []
            )
            return str(here[0]) if here else None

        # Lead (2026-11-22, V27a and V30 under load): the two runs only overlapped by
        # chance (4,000 draws). Under load A could publish before B's child started,
        # and B then reused A's folder (correct, but nothing left to test). So the
        # first run to make its scratch is held (its process group stopped) until the
        # other has made its own; then it goes on, and A is cancelled.
        held: tuple[Any, str] | None = None
        end = time.monotonic() + 60
        while not (scratch_on_disk(a.id) and scratch_on_disk(b.id)):
            assert time.monotonic() < end
            for r, job_id in ((main, a.id), (other, b.id)):
                proc = r.get(job_id).process
                if held is None and proc is not None and scratch_on_disk(job_id):
                    os.killpg(proc.pgid, signal.SIGSTOP)
                    held = (proc.pgid, job_id)
            time.sleep(0.001)
        if held is not None:
            os.killpg(held[0], signal.SIGCONT)
        # Both identical runs are building, each in its own scratch.
        a_scratch, b_scratch = scratch_on_disk(a.id), scratch_on_disk(b.id)
        assert a_scratch and b_scratch and a_scratch != b_scratch
        # B's run folder once it publishes: .tmp-<run_hash>-<nonce> becomes <run_hash>.
        b_final = out / Path(b_scratch).name[len(".tmp-") :].rsplit("-", 1)[0]
        cancelled = main.cancel(a.id)
        # B keeps its scratch until it publishes (renamed into place). The rename
        # comes before B's state turns done (V08c: CI caught that window), so the
        # real condition is "still building or already published", never "done".
        assert os.path.isdir(b_scratch) or b_final.is_dir()
        assert cancelled.state == "cancelled", cancelled
        assert not os.path.exists(a_scratch)
        end = time.monotonic() + 120
        while (
            b_done := other.get(b.id)
        ).state == "running" or b_done.state == "queued":
            assert time.monotonic() < end
            time.sleep(0.01)
        assert b_done.state == "done", b_done
        run_id = b_done.result["run_id"] if b_done.result else ""
        assert (out / run_id).is_dir()
        # V04 reuse: the same inputs again give the same run folder.
        c = main.submit("run", run_project, work)
        end = time.monotonic() + 120
        while (c_done := main.get(c.id)).state in ("queued", "running"):
            assert time.monotonic() < end
            time.sleep(0.01)
        assert c_done.state == "done" and c_done.result == {"run_id": run_id}
        assert [p.name for p in out.iterdir()] == [run_id]
    finally:
        other.stop()


# Session V08 WP3 (ARCH-16, D-2.5): a run child over its memory cap.
def planted_hog() -> str:
    """planted_scratch's child, then it writes 600 MB and sleeps (no finally)."""
    return (
        planted_scratch().replace("time.sleep(60)\n", "")
        + "hog = b'x' * (600 << 20)\n"
        + "time.sleep(60)\n"
    )


def test_a_run_over_its_memory_cap_ends_failed_memory_cap_without_its_scratch(
    settings: Settings, monkeypatch: pytest.MonkeyPatch
) -> None:
    capped = dataclasses.replace(settings, run_mem_mb=256)
    monkeypatch.setattr(runs, "RUN_CHILD", planted_hog())
    with app_client(capped, monkeypatch) as client:
        pid = make_run_project(client)
        job = start_run(client, pid)
        done = wait_job(client, job["id"])
    assert done["state"] == "failed", done
    assert done["error"]["code"] == "memory_cap"
    assert "256 MB" in done["error"]["reason"]
    assert gone(done["process"]["pgid"])
    out = store.project_dir(capped, pid) / "runs"
    assert not [p for p in out.iterdir() if p.name.startswith(".tmp-")]


def test_a_queued_run_records_the_generation_it_will_read_as_a_pin(
    client: TestClient,
    settings: Settings,
    run_project: str,
    hold_worker: Callable[[], threading.Event],
) -> None:
    from b2p.datalock import pinned

    release = hold_worker()
    job = start_run(client, run_project)
    want = pinned(settings.data_dir).lock_sha
    assert job["pins"] == ([] if want is None else [want])
    release.set()
    assert wait_job(client, job["id"])["state"] == "done"


# V08 review round 1 (BUG-1): once the result line arrived the run folder is
# published, so the job ends done with it even when the server stops (or the
# watchdog kills the child) before the child exits.
def published_then_sleeps(tail: str = "time.sleep(60)\n") -> str:
    """A run child that publishes out/<FAKE_HASH>, sends its result line, then runs
    tail (by default it sleeps, so only a kill ends it)."""
    return (
        "import json, sys, time\n"
        "from pathlib import Path\n"
        "args = json.loads(sys.stdin.buffer.read())\n"
        f"(Path(args['out']) / {FAKE_HASH!r}).mkdir(parents=True)\n"
        f"sys.stdout.write(json.dumps({{'result': {FAKE_HASH!r}}}) + '\\n')\n"
        "sys.stdout.write(json.dumps({'step': 'after', 'elapsed_s': 0}) + '\\n')\n"
        "sys.stdout.flush()\n" + tail
    )


def test_a_server_stop_after_the_result_line_keeps_the_published_run_done(
    settings: Settings, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from b2p_api.jobs import Job, JobContext, JobRunner

    monkeypatch.setattr(runs, "RUN_CHILD", published_then_sleeps())
    out = tmp_path / "runs"
    out.mkdir()
    r = JobRunner(settings)
    r.start()

    def work(ctx: JobContext) -> dict[str, str]:
        return {"run_id": runs.simulate(ctx, settings, {"out": str(out)})}

    job = r.submit("run", "p-abc123", work)
    end = time.monotonic() + 30
    while not [s for s in r.get(job.id).steps if s.name == "after"]:
        assert time.monotonic() < end
        time.sleep(0.01)
    pgid = r.get(job.id).process.pgid  # type: ignore[union-attr]
    r.stop(timeout_s=0.2, grace_s=0.5)
    assert gone(pgid)
    assert (out / FAKE_HASH).is_dir()
    after = r.get(job.id)
    assert after.state == "done", after
    assert after.result == {"run_id": FAKE_HASH}
    on_disk = Job.model_validate_json(
        (settings.workspace / "jobs" / f"{job.id}.json").read_bytes()
    )
    assert on_disk.state == "done" and on_disk.result == {"run_id": FAKE_HASH}


def test_a_watchdog_kill_after_the_result_line_keeps_the_published_run_done(
    settings: Settings, monkeypatch: pytest.MonkeyPatch
) -> None:
    capped = dataclasses.replace(settings, run_mem_mb=256)
    hog = "hog = b'x' * (600 << 20)\ntime.sleep(60)\n"
    monkeypatch.setattr(runs, "RUN_CHILD", published_then_sleeps(hog))
    with app_client(capped, monkeypatch) as client:
        pid = make_run_project(client)
        job = start_run(client, pid)
        done = wait_job(client, job["id"])
    assert done["state"] == "done", done
    assert done["result"]["run_id"] == FAKE_HASH
    assert gone(done["process"]["pgid"])


def test_a_diff_with_a_partial_side_is_stamped_partial(
    client: TestClient, settings: Settings, run_project: str
) -> None:
    """V21 WP3 part 2 (D-2.6): a delta of a stamped (partial) state result is never
    an unstamped number; the scenario delta says partial."""
    pid = run_project
    a = run_done(client, pid)
    b = run_done(
        client, pid, benchmarks=list(DEFAULT_SCENARIOS[:4])
    )  # same futures (V30)
    path = run_folder(settings, pid, b) / "state.json"
    rows = json.loads(path.read_text(encoding="utf-8"))
    rows[0].update(partial=True, partial_label="partial: test")
    path.write_text(json.dumps(rows), encoding="utf-8")
    diff = client.get(
        f"/api/projects/{pid}/runs/{a}/diff", params={"against": b}
    ).json()
    flags = {d["scenario"]: d["partial"] for d in diff["scenarios"]}
    assert flags[rows[0]["scenario"]] is True
    assert sum(flags.values()) == 1


# --- V21 3b: the beta sweep job (lead decision (c): queued after each 2.x run) -------


def _as_2x(s: Settings, pid: str, run_id: str) -> Path:
    """Hand-mark a run as a 2.x run (its manifest's assumption version), as the
    sweep status reads it; the sample runs are 1.x."""
    folder = run_folder(s, pid, run_id)
    path = folder / "manifest.json"
    m = json.loads(path.read_text(encoding="utf-8"))
    m["assumptions"]["version"] = "2.0.0"
    path.write_text(json.dumps(m), encoding="utf-8")
    return folder


def test_a_1x_run_has_no_beta_sweep_and_queues_none(
    client: TestClient, run_project: str
) -> None:
    pid = run_project
    a = run_done(client, pid)
    detail = client.get(f"/api/projects/{pid}/runs/{a}").json()
    assert detail["beta_sweep_status"] == "not_applicable"
    assert detail["beta_sweep"] is None
    kinds = [j["kind"] for j in client.get("/api/jobs").json()]
    assert "sweep" not in kinds


def test_a_2x_run_says_computing_until_its_sweep_exists_then_ready(
    client: TestClient, settings: Settings, run_project: str
) -> None:
    pid = run_project
    a = run_done(client, pid, seed=11)
    folder = _as_2x(settings, pid, a)
    detail = client.get(f"/api/projects/{pid}/runs/{a}").json()
    assert detail["beta_sweep_status"] == "computing" and detail["beta_sweep"] is None
    sweep = folder.parent / f"{a}-sweep"
    sweep.mkdir()
    rows = [{"scenario": pid, "level": "state", "county_fips": None, "beta": 0.0,
             "median": 1.0, "p10": 0.0, "p90": 2.0,
             "note": "beta not identified by the study elasticity; sensitivity shown",
             "label": "planted, never real", "no_estimate_reason": None}]  # fmt: skip
    body = json.dumps(rows).encode("utf-8")
    (sweep / "beta_sweep.json").write_bytes(body)
    meta = {"run_id": a, "beta_sweep_sha256": hashlib.sha256(body).hexdigest()}
    (sweep / "sweep.json").write_text(json.dumps(meta))
    detail = client.get(f"/api/projects/{pid}/runs/{a}").json()
    assert detail["beta_sweep_status"] == "ready"
    assert detail["beta_sweep"][0]["median"] == 1.0
    listed = [r["run_id"] for r in client.get(f"/api/projects/{pid}/runs").json()]
    assert f"{a}-sweep" not in listed  # the sweep folder is never a run


def test_a_finished_2x_run_queues_its_sweep_job(
    client: TestClient, settings: Settings, run_project: str,
    monkeypatch: pytest.MonkeyPatch,
) -> None:  # fmt: skip
    from b2p_api import runs as api_runs

    seen: list[str] = []
    monkeypatch.setattr(api_runs, "_is_2x", lambda folder: True)

    def fake(ctx: Any, s: Any, folder: Path) -> str:
        seen.append(folder.name)
        return folder.name

    monkeypatch.setattr(api_runs, "sweep_child", fake)
    pid = run_project
    a = run_done(client, pid, seed=12)
    jobs = client.get("/api/jobs").json()
    sweeps = [j for j in jobs if j["kind"] == "sweep"]
    assert sweeps, jobs
    done = wait_job(client, sweeps[-1]["id"])
    assert done["state"] == "done" and done["result"] == {"run_id": a}
    assert seen == [a]


def test_the_sweep_child_reports_the_engines_refusal(
    client: TestClient, settings: Settings, run_project: str
) -> None:
    """The real supervised child: a sweep of a 1.x run ends failed sweep_failed with
    the engine's own reason (the API never queues one; this calls it directly)."""
    import functools

    from b2p_api import runs as api_runs

    pid = run_project
    a = run_done(client, pid, seed=13)
    folder = run_folder(settings, pid, a)
    runner = client.app.state.runner  # type: ignore[attr-defined]
    job = runner.submit(
        "sweep", pid, functools.partial(api_runs._sweep_work, s=settings, folder=folder)
    )
    done = wait_job(client, job.id)
    assert done["state"] == "failed", done
    assert done["error"]["code"] == "sweep_failed"
    assert "1.x" in done["error"]["reason"]


def test_an_export_of_a_2x_run_without_its_sweep_is_refused(
    client: TestClient, settings: Settings, run_project: str
) -> None:
    """Lead condition 2: export, publish and report refuse a 2.x run with no sweep,
    naming the command that makes it."""
    pid = run_project
    a = run_done(client, pid, seed=14)
    one = client.get(f"/api/projects/{pid}/runs/{a}/exports/zip")
    assert one.status_code == 501  # a 1.x run: no sweep needed
    _as_2x(settings, pid, a)
    two = client.get(f"/api/projects/{pid}/runs/{a}/exports/zip")
    assert two.status_code == 409, two.text
    assert two.json()["code"] == "sweep_missing"
    assert "b2p run sweep" in two.json()["reason"]


def test_run_detail_shows_the_runs_warnings(
    client: TestClient, settings: Settings, run_project: str
) -> None:
    """Lead: a fitted file of another data.lock is a warning the run detail shows."""
    pid = run_project
    a = run_done(client, pid, seed=15)
    # J3 BUG-30: a 1.x run's legacy stamp leads its warnings
    first = client.get(f"/api/projects/{pid}/runs/{a}").json()
    stamp = first["legacy_model"]
    assert stamp and first["warnings"] == [stamp]
    path = run_folder(settings, pid, a) / "manifest.json"
    m = json.loads(path.read_text(encoding="utf-8"))
    w = f"12001: fitted on data lock {'c' * 64}, run on {'b' * 64}"
    m["warnings"] = [w]
    path.write_text(json.dumps(m), encoding="utf-8")
    assert client.get(f"/api/projects/{pid}/runs/{a}").json()["warnings"] == [stamp, w]


def test_run_detail_shows_the_runs_fit_notes(
    client: TestClient, settings: Settings, run_project: str
) -> None:
    """Lead (V20-fit): an unfit class's note reaches the run detail."""
    pid = run_project
    a = run_done(client, pid, seed=16)
    assert client.get(f"/api/projects/{pid}/runs/{a}").json()["fit_notes"] == []
    path = run_folder(settings, pid, a) / "manifest.json"
    m = json.loads(path.read_text(encoding="utf-8"))
    note = "12001 3-4 units: no fit-year starts, adds 0 units in 1,023 of 1,024 draws"
    m["fit_notes"] = [note]
    path.write_text(json.dumps(m), encoding="utf-8")
    assert client.get(f"/api/projects/{pid}/runs/{a}").json()["fit_notes"] == [note]


def test_run_detail_shows_the_runs_adu_line(
    client: TestClient, settings: Settings, run_project: str
) -> None:
    """Lead walk 2026-11-23: an ADU bill's permits change is 0 by design (ADUs are
    their own line, D-1.41), so the run detail carries adu.json for the results page."""
    pid = run_project
    a = run_done(client, pid, seed=17)
    folder = run_folder(settings, pid, a)
    (folder / "adu.json").unlink(missing_ok=True)
    assert client.get(f"/api/projects/{pid}/runs/{a}").json()["adu"] == []
    row = {
        "scenario": "adu-benchmark", "county_fips": "12001",
        "median": 5.1, "p10": 3.7, "p90": 6.6,
        "bill": {"median": 158.6, "p10": 115.0, "p90": 202.7},
        "today": {"median": 153.4, "p10": 111.3, "p90": 196.2},
        "units_basis": "ADUs built (most are not counted in Census permits)",
        "label": "ADU response: estimate, not backtested",
        "badge": "adu_response_estimate", "no_estimate_reason": None,
    }  # fmt: skip
    (folder / "adu.json").write_text(json.dumps([row]), encoding="utf-8")
    got = client.get(f"/api/projects/{pid}/runs/{a}").json()["adu"]
    assert [(r["scenario"], r["median"], r["p10"], r["p90"]) for r in got] == [
        ("adu-benchmark", 5.1, 3.7, 6.6)
    ]


# -- Session V25 BN-2: the pre-imported standby run child (V08 CARRYOVER) ------------

# A standby-safe planted child: it reads its arguments before any work, then reports
# its own pid as a step and fails, so a test sees which child ran the job.
PLANTED_STANDBY = (
    runs.STANDBY_SAFE
    + "import json, os, sys\n"
    + "args = json.loads(sys.stdin.buffer.read())\n"
    + "step = {'step': str(os.getpid()), 'elapsed_s': 0}\n"
    + "sys.stdout.write(json.dumps(step) + '\\n')\n"
    + "sys.stdout.write(json.dumps({'error': 'planted'}) + '\\n')\n"
)


def _gone(pgid: int, timeout_s: float = 10.0) -> bool:
    end = time.monotonic() + timeout_s
    while time.monotonic() < end:
        try:
            os.killpg(pgid, 0)
        except ProcessLookupError:
            return True
        except PermissionError:
            return False
        time.sleep(0.02)
    return False


def _ran_in(done: dict[str, Any]) -> int:
    return int(done["steps"][0]["name"])


def test_a_run_takes_the_standby_child_prepared_before_it(
    client: TestClient,
    settings: Settings,
    run_project: str,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(runs, "RUN_CHILD", PLANTED_STANDBY)
    runs.prepare_standby(settings)
    ready = runs.standby_pid()
    assert ready is not None
    done = wait_job(client, start_run(client, run_project)["id"])
    assert done["error"]["reason"] == "Planted."
    assert _ran_in(done) == ready
    # A standby has no job token on its argv; its leader start time proves it.
    assert done["process"]["pid"] == ready
    assert done["process"]["token"] == ""
    assert done["process"]["start"]


def test_the_standby_is_single_use_and_a_new_one_waits_for_the_next_run(
    client: TestClient,
    settings: Settings,
    run_project: str,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(runs, "RUN_CHILD", PLANTED_STANDBY)
    first = wait_job(client, start_run(client, run_project)["id"])
    second = wait_job(client, start_run(client, run_project, seed=8)["id"])
    assert _ran_in(first) != _ran_in(second)
    assert _gone(_ran_in(first))


def test_a_stale_standby_is_stopped_and_never_runs_a_job(
    client: TestClient,
    settings: Settings,
    run_project: str,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(runs, "RUN_CHILD", PLANTED_STANDBY)
    runs.prepare_standby(settings)
    stale = runs.standby_pid()
    assert stale is not None
    monkeypatch.setattr(runs, "RUN_CHILD", PLANTED_STANDBY + "# another child\n")
    done = wait_job(client, start_run(client, run_project)["id"])
    assert _ran_in(done) != stale
    assert _gone(stale)


def test_a_dead_standby_is_replaced_by_a_fresh_child(
    client: TestClient,
    settings: Settings,
    run_project: str,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(runs, "RUN_CHILD", PLANTED_STANDBY)
    runs.prepare_standby(settings)
    dead = runs.standby_pid()
    assert dead is not None
    os.killpg(dead, signal.SIGKILL)
    assert _gone(dead)
    end = time.monotonic() + 5
    while (child := runs.standby_child()) is not None and child.returncode is None:
        assert time.monotonic() < end  # the reaper sees the exit
        time.sleep(0.01)
    done = wait_job(client, start_run(client, run_project)["id"])
    assert done["error"]["reason"] == "Planted."
    assert _ran_in(done) != dead


def test_a_child_not_marked_standby_safe_never_waits_as_a_standby(
    client: TestClient,
    settings: Settings,
    run_project: str,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(runs, "RUN_CHILD", PLANTED_ENV)
    runs.prepare_standby(settings)
    assert runs.standby_pid() is None
    job = start_run(client, run_project)
    done = wait_job(client, job["id"])
    assert done["process"]["token"] == f"--b2p-job={job['id']}"
    assert runs.standby_pid() is None


def test_the_default_run_child_is_standby_safe_and_imports_before_it_reads() -> None:
    code = runs.RUN_CHILD
    assert code.startswith(runs.STANDBY_SAFE)
    assert code.index("from b2p.public import run_simulation") < code.index(
        "sys.stdin.buffer.read()"
    )


def test_an_idle_standby_exits_when_the_api_goes_away(settings: Settings) -> None:
    runs.prepare_standby(settings)
    child = runs.standby_child()
    assert child is not None and child.stdin is not None
    try:
        os.close(child.stdin)  # what a dead API leaves: stdin at EOF
        child.stdin = None
        assert child.wait(30) is not None
        assert _gone(child.pgid)
    finally:
        runs.close_standby()


def test_close_standby_empties_its_group(settings: Settings) -> None:
    runs.prepare_standby(settings)
    pid = runs.standby_pid()
    assert pid is not None
    runs.close_standby()
    assert runs.standby_pid() is None
    assert _gone(pid)


def test_taking_a_standby_checks_its_code_env_and_cap_itself(
    settings: Settings, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(runs, "RUN_CHILD", PLANTED_STANDBY)
    runs.prepare_standby(settings)
    stale = runs.standby_pid()
    assert stale is not None
    monkeypatch.setattr(runs, "RUN_CHILD", PLANTED_STANDBY + "# another child\n")
    code, env = runs._child_spec(settings)
    try:
        assert runs._take_standby(code, env, settings.run_mem_mb) is None
        assert _gone(stale)
        monkeypatch.setattr(runs, "RUN_CHILD", PLANTED_STANDBY)
        runs.prepare_standby(settings)
        code, env = runs._child_spec(settings)
        assert runs._take_standby(code, env, settings.run_mem_mb + 1) is None
        runs.prepare_standby(settings)
        taken = runs._take_standby(code, env, settings.run_mem_mb)
        assert taken is not None and taken.pid == taken.pgid
        assert runs.standby_pid() is None  # single use
        runs._discard(taken)
    finally:
        runs.close_standby()


# -- V25 BN FIX 1 and 5 --------------------------------------------------------------


def _spawn_fails_for_standby(monkeypatch: pytest.MonkeyPatch) -> None:
    real = runs.supervisor.spawn

    def spawn(*args: Any, **kw: Any) -> Any:
        if kw.get("job") is None:
            raise OSError(35, "Resource temporarily unavailable")
        return real(*args, **kw)

    monkeypatch.setattr(runs.supervisor, "spawn", spawn)


def test_a_standby_that_cannot_spawn_never_fails_the_submit_or_the_run(
    client: TestClient,
    settings: Settings,
    run_project: str,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(runs, "RUN_CHILD", PLANTED_STANDBY)
    _spawn_fails_for_standby(monkeypatch)
    runs.prepare_standby(settings)  # logged, never raised
    assert runs.standby_pid() is None
    job = start_run(client, run_project)  # 202, not a 500
    done = wait_job(client, job["id"])
    assert done["error"]["reason"] == "Planted."  # ran in a fresh tokened child
    assert done["process"]["token"] == f"--b2p-job={job['id']}"


def test_a_published_run_stays_done_when_the_next_standby_cannot_spawn(
    client: TestClient,
    settings: Settings,
    run_project: str,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    calls = {"n": 0}
    real = runs.prepare_standby

    def flaky(s: Settings) -> None:
        calls["n"] += 1
        if calls["n"] > 1:  # the one after the run is published
            _spawn_fails_for_standby(monkeypatch)
        real(s)

    monkeypatch.setattr(runs, "prepare_standby", flaky)
    job = wait_job(client, start_run(client, run_project)["id"])
    assert job["state"] == "done", job
    assert calls["n"] == 2


def test_a_standby_killed_before_it_took_the_args_retries_on_a_fresh_child(
    client: TestClient,
    settings: Settings,
    run_project: str,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(runs, "RUN_CHILD", PLANTED_STANDBY)
    real = runs._take_standby
    killed: list[int] = []

    def take(code: str, env: dict[str, str], cap: int) -> Any:
        child = real(code, env, cap)
        if child is not None:  # what the idle watchdog does over the cap
            child.mem_over = (cap + 1) << 20
            os.killpg(child.pgid, signal.SIGKILL)
            assert child.wait(10) is not None
            killed.append(child.pid)
        return child

    monkeypatch.setattr(runs, "_take_standby", take)
    runs.prepare_standby(settings)
    done = wait_job(client, start_run(client, run_project)["id"])
    assert killed
    assert done["error"]["reason"] == "Planted.", done
    assert _ran_in(done) not in killed


def test_a_standby_that_dies_after_it_took_the_args_is_not_retried(
    client: TestClient,
    settings: Settings,
    run_project: str,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    dies = (
        runs.STANDBY_SAFE
        + "import json, os, signal, sys\n"
        + "args = json.loads(sys.stdin.buffer.read())\n"
        + "sys.stdout.write(json.dumps({'took': True}) + '\\n'); sys.stdout.flush()\n"
        + "os.kill(os.getpid(), signal.SIGKILL)\n"
    )
    monkeypatch.setattr(runs, "RUN_CHILD", dies)
    spawned: list[Any] = []
    real = runs.supervisor.spawn

    def spawn(*args: Any, **kw: Any) -> Any:
        child = real(*args, **kw)
        spawned.append(kw.get("job"))
        return child

    monkeypatch.setattr(runs.supervisor, "spawn", spawn)
    runs.prepare_standby(settings)
    done = wait_job(client, start_run(client, run_project)["id"])
    assert done["state"] == "failed"
    assert done["error"]["code"] == "internal"
    assert all(job is None for job in spawned)  # never a fresh retry child


def test_a_standby_whose_spawn_setup_fails_never_fails_the_submit(
    client: TestClient,
    settings: Settings,
    run_project: str,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # V25 lead item A: a RuntimeError from spawn's setup after posix_spawn (a thread
    # that cannot start) on the standby path is logged, never raised; the run then
    # uses a fresh tokened child. spawn's own cleanup is tested in test_supervisor.
    monkeypatch.setattr(runs, "RUN_CHILD", PLANTED_STANDBY)
    real_spawn = runs.supervisor.spawn
    _failing_reaper = {"on": True}

    def spawn(*args: Any, **kw: Any) -> Any:
        if kw.get("job") is None and _failing_reaper["on"]:
            raise RuntimeError("can't start new thread")
        return real_spawn(*args, **kw)

    monkeypatch.setattr(runs.supervisor, "spawn", spawn)
    runs.prepare_standby(settings)  # logged, never raised
    assert runs.standby_pid() is None
    job = start_run(client, run_project)  # 202, not a 500
    done = wait_job(client, job["id"])
    assert done["error"]["reason"] == "Planted."
    assert done["process"]["token"] == f"--b2p-job={job['id']}"


def test_a_published_run_stays_done_when_the_next_standby_setup_fails(
    client: TestClient,
    settings: Settings,
    run_project: str,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    real_spawn = runs.supervisor.spawn
    calls = {"n": 0}

    def spawn(*args: Any, **kw: Any) -> Any:
        if kw.get("job") is None:
            calls["n"] += 1
            if calls["n"] > 1:  # the standby prepared after the run is published
                raise RuntimeError("can't start new thread")
        return real_spawn(*args, **kw)

    monkeypatch.setattr(runs.supervisor, "spawn", spawn)
    job = wait_job(client, start_run(client, run_project)["id"])
    assert job["state"] == "done", job
    assert calls["n"] == 2


def test_run_detail_shows_a_demand_limited_headline(
    client: TestClient, settings: Settings, run_project: str
) -> None:
    """Team lead decision 2026-11-22: a 2.x state row's demand fields and the
    manifest's summary reach the run detail; a 1.x run has none (planted numbers)."""
    pid = run_project
    a = run_done(client, pid, seed=17)
    detail = client.get(f"/api/projects/{pid}/runs/{a}").json()
    assert detail["demand_limited_labels"] == []
    assert detail["manifest"]["demand_limited"] is None
    assert all(r["demand_limited"] is None for r in detail["state"])
    folder = run_folder(settings, pid, a)
    label = (
        "demand-limited: the demand ceiling (the higher of the BEBR household "
        "projection and the permits of the last five years) binds in "
        "97% of draws; the "
        "headline is the ceiling minus today, not the parcels' supply"
    )
    band = {"median": 5.0, "p10": 1.0, "p90": 9.0}
    path = folder / "state.json"
    rows = json.loads(path.read_text(encoding="utf-8"))
    rows[0].update(
        ceiling_binds_share=0.97, demand_limited=True, demand_limited_label=label,
        uncapped_today=band, uncapped_bill=band, uncapped_delta=band,
    )  # fmt: skip
    path.write_text(json.dumps(rows), encoding="utf-8")
    mpath = folder / "manifest.json"
    m = json.loads(mpath.read_text(encoding="utf-8"))
    m["demand_limited"] = {rows[0]["scenario"]: {
        "ceiling_binds_share": 0.97, "demand_limited": True,
        "demand_limited_label": label, "threshold": 0.5,
        "threshold_label": "planted, never real",
    }}  # fmt: skip
    mpath.write_text(json.dumps(m), encoding="utf-8")
    detail = client.get(f"/api/projects/{pid}/runs/{a}").json()
    assert detail["demand_limited_labels"] == [f"{rows[0]['scenario']}: {label}"]
    got = detail["state"][0]
    assert got["demand_limited"] is True and got["uncapped_delta"] == band
    assert detail["manifest"]["demand_limited"][rows[0]["scenario"]]["threshold"] == 0.5


def _unit(run_hash: str) -> dict[str, Any]:
    band = {"median": 4.0, "p10": 1.0, "p90": 9.0}
    return {
        "run_hash": run_hash,
        "unit": "places",
        "counties": [
            {
                "county_fips": "12001",
                "scenario": "adu-benchmark",
                "places": [{"place": "1200001", "name": "Synthetic City A", **band}],
                "unincorporated": band,
                "new_plat": {"median": 0.0, "p10": 0.0, "p90": 0.0},
                "county": band,
                "matches_county": True,
            }
        ],
    }


def test_the_places_route_serves_the_run_s_place_unit(
    client: TestClient, settings: Settings, run_project: str
) -> None:
    # V30 (A2-10 UI, checker 2026-11-22): the county page reads the unit the 2.x run
    # writer wrote (places_unit.json); a run without one is 404 no_places.
    pid = run_project
    rid = run_done(client, pid)
    path = run_folder(settings, pid, rid) / "places_unit.json"
    path.unlink(missing_ok=True)
    refused(client.get(f"/api/projects/{pid}/runs/{rid}/places"), 404, "no_places")
    unit = _unit(rid)
    path.write_text(json.dumps(unit), encoding="utf-8")
    got = client.get(f"/api/projects/{pid}/runs/{rid}/places")
    assert got.status_code == 200, got.text
    assert got.json() == unit


def test_a_malformed_or_foreign_place_unit_is_refused(
    client: TestClient, settings: Settings, run_project: str
) -> None:
    pid = run_project
    rid = run_done(client, pid)
    path = run_folder(settings, pid, rid) / "places_unit.json"
    for bad in (
        {**_unit(rid), "run_hash": "0" * 64},
        {**_unit(rid), "unit": "ledger"},
        {**_unit(rid), "counties": [{"county_fips": "12001"}]},
    ):
        path.write_text(json.dumps(bad), encoding="utf-8")
        refused(client.get(f"/api/projects/{pid}/runs/{rid}/places"), 409, "bad_places")
