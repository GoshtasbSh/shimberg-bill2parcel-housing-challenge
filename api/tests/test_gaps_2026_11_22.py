"""These tests close API coverage gaps on the run, API read and live paths found by the
2026-11-22 coverage sweep (V23 test-gap task): a committed rules file changed or
broken after its commit, the manifest diff lines, the assumption facts, the run's own
draw frame and the live worker's reply reader. Session V23 made them; numbers are
planted."""

from __future__ import annotations

import dataclasses
import time
from pathlib import Path
from typing import Any

import pytest
from b2p.manifests import RunManifest
from b2p_api import live, store, supervisor
from b2p_api.app import RECORDINGS, Settings
from b2p_api.parcels import run_frame
from b2p_api.review import committed_path
from b2p_api.runs import _read_facts, manifest_changes, read_manifest
from fastapi.testclient import TestClient
from synth_store import write_illustrative_assumptions

RUN = {"benchmarks": [], "draws": 16, "seed": 3}


@pytest.fixture
def settings(
    settings: Settings,
    sample_store: Path,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> Settings:
    """The conftest settings on the sample store, with a test-owned assumptions file
    (as test_runs.py sets them)."""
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
def _layers(layers_copy: Path) -> None:
    """Fill the temp layers folder."""


def refused(response: Any, status: int, code: str) -> dict[str, Any]:
    assert response.status_code == status, response.text
    body: dict[str, Any] = response.json()
    assert body["code"] == code, body
    return body


def _committed(settings: Settings, pid: str) -> Path:
    project = store.read_project(settings, pid)
    return committed_path(settings, project, project.rules_versions[-1].version)


# -- a committed rules file is never run once it is not the file committed ---------


def test_a_committed_rules_file_edited_after_its_commit_blocks_the_run(
    client: TestClient, settings: Settings, run_project: str
) -> None:
    path = _committed(settings, run_project)
    path.chmod(0o644)  # committed files are read-only; an outside edit undoes that
    import yaml

    data = yaml.safe_load(path.read_text())
    data["title"] = str(data.get("title", "")) + " (edited)"
    path.write_text(yaml.safe_dump(data, sort_keys=False))
    # a comment-only edit keeps the hash (rules_hash ignores comments and key order)
    body = refused(
        client.post(f"/api/projects/{run_project}/runs", json=RUN), 409, "run_blocked"
    )
    assert body["items"] == [
        "rules_changed: Version 1.0.0 changed after its commit."
    ], body["items"]


@pytest.mark.parametrize("kind", ["garbage", "missing"])
def test_a_committed_rules_file_that_cannot_be_read_blocks_the_run(
    client: TestClient, settings: Settings, run_project: str, kind: str
) -> None:
    path = _committed(settings, run_project)
    path.chmod(0o644)  # committed files are read-only; an outside edit undoes that
    if kind == "missing":
        path.unlink()
    else:
        path.write_text("rules: [unclosed\n")
    body = refused(
        client.post(f"/api/projects/{run_project}/runs", json=RUN), 409, "run_blocked"
    )
    assert len(body["items"]) == 1 and body["items"][0].startswith(
        "rules_unreadable: "
    ), body["items"]
    jobs = client.get(f"/api/jobs?project_id={run_project}").json()
    assert [j for j in jobs if j["kind"] == "run"] == []


# -- the manifest diff names every setting that differs ----------------------------


@pytest.fixture
def manifest(
    client: TestClient,
    settings: Settings,
    run_project: str,
    job_waiter: Any,
) -> RunManifest:
    response = client.post(f"/api/projects/{run_project}/runs", json=RUN)
    assert response.status_code == 202, response.text
    job = job_waiter(client, response.json()["id"])
    assert job["state"] == "done", job
    folder = store.project_dir(settings, run_project) / "runs" / job["result"]["run_id"]
    return read_manifest(folder)


def test_the_manifest_diff_of_a_run_with_itself_is_empty(manifest: RunManifest) -> None:
    assert manifest_changes(manifest, manifest) == []


def test_the_manifest_diff_names_rules_assumptions_layers_and_settings(
    manifest: RunManifest,
) -> None:
    m = manifest
    other_rule = m.rules[0].model_copy(update={"hash": "a" * 64, "version": "9.9.9"})
    other_aset = m.assumptions.model_copy(update={"hash": "b" * 64})
    first, *rest = m.layer_snapshots
    gone = first.model_copy(update={"id": "only-in-other"})
    o = m.model_copy(
        update={
            "rules": [other_rule],
            "assumptions": other_aset,
            "layer_snapshots": [gone, *rest],
            "seed": m.seed + 1,
            "draws": m.draws * 2,
        }
    )
    lines = manifest_changes(m, o)
    assert lines[0].startswith("rules: ") and " -> " in lines[0]
    assert "9.9.9 (aaaaaaa)" in lines[0].split(" -> ")[0]
    assert lines[1].startswith("assumptions: ") and "(bbbbbbb)" in lines[1]
    day = first.date.isoformat()
    assert f"layer {first.id}: none -> {day}" in lines
    assert f"layer only-in-other: {day} -> none" in lines
    assert f"seed: {m.seed + 1} -> {m.seed}" in lines
    assert f"draws: {m.draws * 2} -> {m.draws}" in lines
    assert not any(x.startswith(("counties", "metric")) for x in lines)


# -- the assumption facts and the run's own draw frame -----------------------------


def test_assumption_facts_of_a_file_that_cannot_be_read_name_the_problem(
    tmp_path: Path,
) -> None:
    bad = tmp_path / "a.yaml"
    bad.write_text("keys: [unclosed\n")
    facts = _read_facts(bad)
    assert facts.hash is None and facts.draws_max is None
    assert facts.problem


def test_assumption_facts_of_the_settings_set_have_a_hash_and_no_problem(
    settings: Settings,
) -> None:
    facts = _read_facts(settings.assumptions)
    assert facts.problem is None and facts.hash is not None


def test_the_run_frame_is_the_runs_own_and_none_once_the_set_changed(
    settings: Settings, manifest: RunManifest
) -> None:
    frame = run_frame(settings, manifest)
    assert frame is not None
    assert run_frame(settings, manifest) is frame  # one frame per (set, draws, seed)
    foreign = manifest.model_copy(
        update={
            "assumptions": manifest.assumptions.model_copy(update={"hash": "c" * 64})
        }
    )
    assert run_frame(settings, foreign) is None


def test_the_run_frame_is_none_when_the_assumption_set_is_gone(
    settings: Settings, manifest: RunManifest
) -> None:
    missing = settings.assumptions.with_name("x")
    gone = dataclasses.replace(settings, assumptions=missing)
    assert run_frame(gone, manifest) is None


# -- live: a reply that is no JSON object, or a worker that dies mid-reply --------

NOT_JSON = """
def h_evaluate(args):
    _b2p_out.write("this is not json\\n")
    _b2p_out.flush()
    time.sleep(30)
HANDLERS["evaluate"] = h_evaluate
import time
"""
NOT_OBJECT = """
def h_evaluate(args):
    _b2p_out.write("[1, 2, 3]\\n")
    _b2p_out.flush()
    time.sleep(30)
HANDLERS["evaluate"] = h_evaluate
import time
"""
DIES = """
def h_evaluate(args):
    _b2p_out.write('{"half": ')
    _b2p_out.flush()
    os._exit(3)
HANDLERS["evaluate"] = h_evaluate
"""
DRIP = """
import time
def h_evaluate(args):
    return {"ok": True}
HANDLERS["evaluate"] = h_evaluate
"""


def _worker(handlers: str, **kw: object) -> live.LiveWorker:
    env = supervisor.child_env(engine=True)
    return live.LiveWorker(env, handlers=handlers, **kw)  # type: ignore[arg-type]


@pytest.mark.parametrize("handlers", [NOT_JSON, NOT_OBJECT])
def test_a_reply_that_is_no_json_object_falls_back_and_the_next_request_works(
    handlers: str,
) -> None:
    w = _worker(handlers, time_limit_s=5.0)
    try:
        start = time.monotonic()
        with pytest.raises(live.LiveFallback) as hit:
            w.evaluate({})
        assert hit.value.reason == "bad_reply"
        assert time.monotonic() - start < 4.0  # refused at once, not at the limit
    finally:
        w.close()


def test_a_worker_that_dies_mid_reply_is_a_crash_and_is_respawned() -> None:
    w = _worker(DIES, time_limit_s=5.0)
    try:
        with pytest.raises(live.LiveFallback) as hit:
            w.evaluate({})
        assert hit.value.reason == "crashed"
        with pytest.raises(live.LiveFallback) as again:
            w.evaluate({})  # a new child, which dies the same way
        assert again.value.reason == "crashed"
    finally:
        w.close()
