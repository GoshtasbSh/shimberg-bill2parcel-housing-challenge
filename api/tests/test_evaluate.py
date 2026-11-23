"""Tests of the live evaluate route (B10, D-4.2, D-4.5, D-4.6; V25 WP1). Session V25
wrote them before the code. A slider request is answered by the live worker child,
never the API process; one past the live time limit becomes a job that runs the same
handler code and saves the same bytes; the next request for that point is read from
the saved point; the live lane answers while a run holds the job runner; a killed
worker is respawned; an unknown lever, an unregistered level or an unknown run is
refused before any child is asked; a synthetic store's point is stamped. The handler
is planted (a 1.x sample run has no atoms); engine/tests/test_levers.py checks the
real point bytes, release tables against live tables.
"""

import dataclasses
import json
import os
import signal
import threading
import time
from pathlib import Path
from typing import Any

import pytest
from b2p.levers import LEVERS_FILE, POINT_SCHEMA
from b2p.runnames import DEFAULT_SCENARIOS
from b2p_api import evaluate, runs
from b2p_api.app import RECORDINGS, Settings, create_app
from fastapi.testclient import TestClient
from synth_store import write_illustrative_assumptions

RUN = {"benchmarks": list(DEFAULT_SCENARIOS), "draws": 16, "seed": 3}
# A planted evaluate: the point is the request echoed with the worker's pid; SLOW
# makes it sleep first. It never imports the engine, so it answers in milliseconds.
# Each body carries the key a saved point is checked on (checker A1: the run_hash,
# lock_sha, levers file sha and synthetic stamp) and the point schema, as the engine's
# points do.
PLANTED = """
import hashlib as _h
import time as _t
def _key(args):
    with open(os.path.join(args["run"], "manifest.json")) as f:
        m = json.load(f)
    with open(@LEVERS@, "rb") as f:
        sha = _h.sha256(f.read()).hexdigest()
    return {"run_hash": m.get("run_hash"), "lock_sha": m.get("lock_sha"),
            "levers_sha": sha, "synthetic": bool(args["synthetic"]),
            "schema": @SCHEMA@}
def h_evaluate(args):
    if os.environ.get("B2P_TEST_SLOW") or args["level"] == 2.0:
        _t.sleep(1.5)
    return json.dumps({"pid": os.getpid(), "lever": args["lever"],
                       "level": args["level"], "run": os.path.basename(args["run"]),
                       **_key(args)}, sort_keys=True)
def h_bake(args):
    folder = os.path.join(args["run"], "levers", "points", "cost_scale")
    os.makedirs(folder, exist_ok=True)
    with open(os.path.join(folder, "1.2.json"), "w") as f:
        f.write(json.dumps({"baked_by": os.getpid(), **_key(args)}))
    return {"made": 1, "kept": 0, "refused": {"r_dev": "refused: planted"},
            "wall_s": 0.0}
HANDLERS["evaluate"] = h_evaluate
HANDLERS["bake"] = h_bake
""".replace("@LEVERS@", repr(str(LEVERS_FILE))).replace("@SCHEMA@", repr(POINT_SCHEMA))


@pytest.fixture
def settings(
    settings: Settings,
    sample_store: Path,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> Settings:
    """The conftest settings on the sample store, as in test_runs.py."""
    folder = tmp_path / "assumptions"
    folder.mkdir()
    assumptions = write_illustrative_assumptions(folder / "illustrative.yaml")
    monkeypatch.setenv("B2P_DATA_DIR", str(sample_store))
    monkeypatch.setattr(evaluate, "LIVE_HANDLER", PLANTED)
    monkeypatch.setattr(evaluate, "LIVE_TIME_S", 0.8)
    return dataclasses.replace(
        settings, data_dir=sample_store, assumptions=assumptions,
        recordings_dir=RECORDINGS,
    )  # fmt: skip


@pytest.fixture(autouse=True)
def _layers(layers_copy: Path) -> None:
    """Fill the temp layers folder (a run checks its layer snapshots)."""


@pytest.fixture
def done_run(
    client: TestClient, project_maker: Any, job_waiter: Any
) -> tuple[str, str]:
    pid = project_maker(client)
    r = client.post(f"/api/projects/{pid}/runs", json=RUN)
    assert r.status_code == 202, r.text
    job = job_waiter(client, r.json()["id"])
    assert job["state"] == "done", job
    return pid, str(job["result"]["run_id"])


def _url(pid: str, rid: str) -> str:
    return f"/api/projects/{pid}/runs/{rid}/evaluate"


def test_a_slider_is_answered_by_the_live_child_not_the_api(
    client: TestClient, done_run: tuple[str, str]
) -> None:
    pid, rid = done_run
    r = client.post(_url(pid, rid), json={"lever": "cost_scale", "level": 1.2})
    assert r.status_code == 200, r.text
    point = r.json()
    assert point["pid"] != os.getpid()
    assert (point["lever"], point["level"], point["run"]) == ("cost_scale", 1.2, rid)
    assert point["synthetic"] is True, "the sample store is synthetic"


def test_a_slow_point_becomes_a_job_with_the_same_bytes_then_is_read_back(
    client: TestClient, done_run: tuple[str, str], job_waiter: Any
) -> None:
    pid, rid = done_run
    r = client.post(_url(pid, rid), json={"lever": "fee_multiplier", "level": 2.0})
    assert r.status_code == 202, r.text
    job = job_waiter(client, r.json()["id"])
    assert job["state"] == "done", job
    assert (job["result"]["lever"], job["result"]["level"]) == ("fee_multiplier", "2.0")
    saved = client.get(f"/api/projects/{pid}/runs/{rid}/points/fee_multiplier/2.0")
    assert saved.status_code == 200
    again = client.post(_url(pid, rid), json={"lever": "fee_multiplier", "level": 2.0})
    assert again.status_code == 200, "a saved point is read, not evaluated again"
    assert again.content == saved.content
    body = json.loads(saved.content)
    assert (body["lever"], body["level"], body["run"]) == ("fee_multiplier", 2.0, rid)


def test_live_never_queues_behind_a_run(
    client: TestClient,
    done_run: tuple[str, str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    pid, rid = done_run
    gate = threading.Event()
    real = runs.simulate

    def held(*a: Any, **k: Any) -> str:
        gate.wait(30)
        return real(*a, **k)

    monkeypatch.setattr(runs, "simulate", held)
    queued = client.post(f"/api/projects/{pid}/runs", json={**RUN, "seed": 4})
    assert queued.status_code == 202
    try:
        t0 = time.monotonic()
        r = client.post(_url(pid, rid), json={"lever": "rent_scale", "level": 1.1})
        assert r.status_code == 200, r.text
        assert time.monotonic() - t0 < 10
    finally:
        gate.set()


def test_a_killed_worker_is_respawned_on_the_next_request(
    client: TestClient, done_run: tuple[str, str]
) -> None:
    pid, rid = done_run
    first = client.post(_url(pid, rid), json={"lever": "cost_scale", "level": 0.8})
    os.kill(first.json()["pid"], signal.SIGKILL)
    time.sleep(0.2)
    second = client.post(_url(pid, rid), json={"lever": "cost_scale", "level": 0.9})
    assert second.status_code == 200, second.text
    assert second.json()["pid"] != first.json()["pid"]


@pytest.mark.parametrize(
    ("body", "status", "code"),
    [
        ({"lever": "height", "level": 1.0}, 400, "unknown_lever"),
        ({"lever": "cost_scale", "level": 1.3}, 400, "not_a_level"),
        ({"lever": "beta_quantile", "level": 0.1}, 400, "not_a_level"),
        ({"lever": "cost_scale", "level": "nan"}, 422, None),
    ],
)
def test_a_bad_lever_or_level_is_refused_before_any_child(
    client: TestClient,
    done_run: tuple[str, str],
    body: dict[str, Any],
    status: int,
    code: str | None,
) -> None:
    pid, rid = done_run
    r = client.post(_url(pid, rid), json=body)
    assert r.status_code == status, r.text
    if code:
        assert r.json()["code"] == code


def test_an_unknown_or_unfinished_run_is_refused(
    client: TestClient, done_run: tuple[str, str], settings: Settings
) -> None:
    pid, rid = done_run
    body = {"lever": "cost_scale", "level": 1.2}
    assert client.post(_url(pid, "r-nope"), json=body).status_code == 404
    folder = runs.store.project_dir(settings, pid) / "runs" / rid
    (folder / "manifest.json").rename(folder / "manifest.moved")
    r = client.post(_url(pid, rid), json=body)
    assert r.status_code in (404, 409), r.text


def test_the_api_closes_the_live_worker_when_it_stops(
    settings: Settings, project_maker: Any, job_waiter: Any
) -> None:
    with TestClient(
        create_app(settings), base_url="http://127.0.0.1",
        headers={"X-B2P-Client": "app"},
    ) as c:  # fmt: skip
        pid = project_maker(c)
        job = job_waiter(c, c.post(f"/api/projects/{pid}/runs", json=RUN).json()["id"])
        rid = job["result"]["run_id"]
        child = c.post(_url(pid, rid), json={"lever": "cost_scale", "level": 1.2})
        live_pid = child.json()["pid"]
    deadline = time.monotonic() + 5
    while time.monotonic() < deadline:
        try:
            os.kill(live_pid, 0)
        except ProcessLookupError:
            return
        time.sleep(0.05)
    pytest.fail("the live worker outlived the API")


def test_a_levers_job_bakes_points_a_slider_then_reads_back(
    client: TestClient, done_run: tuple[str, str], settings: Settings, job_waiter: Any
) -> None:
    """The pre-bake (lead decision 2026-11-22): the levers job runs the bake in its
    own supervised worker; a slider on a baked point reads the saved bytes and asks
    no child at all."""
    import functools

    pid, rid = done_run
    folder = runs.store.project_dir(settings, pid) / "runs" / rid
    runner = client.app.state.runner  # type: ignore[attr-defined]
    work = functools.partial(evaluate.levers_work, s=settings, folder=folder)
    job = runner.submit("levers", pid, work)
    done = job_waiter(client, job.id)
    assert done["state"] == "done", done
    assert done["result"]["made"] == "1" and done["result"]["refused"] == "r_dev"
    r = client.post(_url(pid, rid), json={"lever": "cost_scale", "level": 1.2})
    assert r.status_code == 200, r.text
    assert "baked_by" in r.json(), "a baked point is read, not evaluated"
    state = client.app.state  # type: ignore[attr-defined]
    assert getattr(state, "live", None) is None, "no live worker was made"


def test_a_finished_2x_run_queues_its_levers_job_after_its_sweep(
    client: TestClient,
    project_maker: Any,
    job_waiter: Any,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(runs, "_is_2x", lambda folder: True)
    monkeypatch.setattr(runs, "sweep_child", lambda ctx, s, folder: folder.name)
    pid = project_maker(client)
    r = client.post(f"/api/projects/{pid}/runs", json=RUN)
    run_job = job_waiter(client, r.json()["id"])
    assert run_job["state"] == "done", run_job
    jobs = client.get("/api/jobs").json()
    kinds = [j["kind"] for j in jobs if j["kind"] in ("sweep", "levers")]
    assert kinds == ["sweep", "levers"] or kinds == ["levers", "sweep"], jobs
    lever_job = next(j for j in jobs if j["kind"] == "levers")
    done = job_waiter(client, lever_job["id"])
    assert done["state"] == "done", done
    assert done["result"]["run_id"] == run_job["result"]["run_id"]


def test_job_lane_workers_take_the_run_cap_and_the_live_worker_the_live_cap(
    settings: Settings, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """D-2.5 (V25 WP2): a point job or a levers job runs in the job lane in place of
    a run child, so its worker gets the run cap; the live worker gets the live cap
    the run share leaves room for."""
    from b2p_api import live

    caps: list[int] = []

    class Seen(live.LiveWorker):
        def __init__(self, *a: Any, **k: Any) -> None:
            caps.append(int(k["mem_cap_mb"]))
            super().__init__(*a, **k)

    monkeypatch.setattr(live, "LiveWorker", Seen)
    evaluate._worker(settings, time_limit_s=1.0, lane="job").close()
    evaluate._worker(settings, time_limit_s=1.0, lane="live").close()
    assert caps == [settings.run_mem_mb, live.LIVE_MEM_MB]


def test_a_stale_saved_point_is_never_served(
    client: TestClient, done_run: tuple[str, str], settings: Settings
) -> None:
    """Checker A1 (2026-11-22): a saved point made from another levers file (or run,
    lock or stamp) is not read back; the slider makes the point again."""
    import json

    from b2p.public import point_file

    pid, rid = done_run
    folder = runs.store.project_dir(settings, pid) / "runs" / rid
    path = point_file(folder, "cost_scale", 1.2)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({"stale": True, "levers_sha": "0" * 64}))
    url = f"/api/projects/{pid}/runs/{rid}/points/cost_scale/1.2"
    assert client.get(url).status_code == 404, "a stale point reads as not made"
    r = client.post(_url(pid, rid), json={"lever": "cost_scale", "level": 1.2})
    assert r.status_code == 200 and "stale" not in r.json(), r.text
    assert client.get(url).json() == r.json(), "the new point is saved and read"


def test_checked_folds_minus_zero_itself() -> None:
    """Re-check 915b61d (low): _checked returns +0.0 for -0.0, not only the later
    file and body folds."""
    import math

    got = evaluate._checked("fee_multiplier", -0.0)
    assert got == 0.0 and math.copysign(1.0, got) == 1.0


def test_minus_zero_is_the_zero_level_on_both_routes(
    client: TestClient, done_run: tuple[str, str], settings: Settings
) -> None:
    """Checker re-check (2026-11-22): -0.0 is the 0.0 level (D-4.5: one point, one
    file, the same bytes), on POST /evaluate and GET /points."""
    pid, rid = done_run
    first = client.post(_url(pid, rid), json={"lever": "fee_multiplier", "level": 0.0})
    assert first.status_code == 200, first.text
    again = client.post(_url(pid, rid), json={"lever": "fee_multiplier", "level": -0.0})
    assert again.status_code == 200 and again.json() == first.json(), "the saved point"
    url = f"/api/projects/{pid}/runs/{rid}/points/fee_multiplier/"
    assert client.get(url + "-0.0").json() == first.json()
    folder = runs.store.project_dir(settings, pid) / "runs" / rid
    names = sorted(p.name for p in (folder / "levers/points/fee_multiplier").iterdir())
    assert names == ["0.0.json"], names


def test_a_2x_run_lists_every_lever_with_its_levels_and_a_1x_run_none(
    client: TestClient, done_run: tuple[str, str]
) -> None:
    # F6 (W6 sliders): the page reads the levers it may slide and their exact levels
    from b2p.levers import LEVER_IDS, load_levers

    pid, rid = done_run
    # a 1.x run has no atoms to move, so it lists no lever (no slider is drawn)
    r = client.get(f"/api/projects/{pid}/runs/{rid}/levers")
    assert r.status_code == 200 and r.json() == [], r.text
    # the same run named as a 2.x run (assumption set 2.x): every lever
    folder = next(
        Path(client.app.state.settings.workspace).glob(f"projects/{pid}/runs/{rid}")
    )
    m = json.loads((folder / "manifest.json").read_text(encoding="utf-8"))
    m["assumptions"]["version"] = "2.1.0"
    (folder / "manifest.json").write_text(json.dumps(m), encoding="utf-8")
    r = client.get(f"/api/projects/{pid}/runs/{rid}/levers")
    assert r.status_code == 200, r.text
    body = r.json()
    table = load_levers()
    assert [x["id"] for x in body] == [x for x in LEVER_IDS if x in table]
    for x in body:
        lever = table[x["id"]]
        assert x["levels"] == list(lever.levels)
        assert x["default"] == lever.default and x["default"] in x["levels"]
        assert (x["label"], x["unit"]) == (lever.label, lever.unit)


def test_the_levers_of_an_unknown_run_are_refused(
    client: TestClient, done_run: tuple[str, str]
) -> None:
    pid, _ = done_run
    r = client.get(f"/api/projects/{pid}/runs/nope/levers")
    assert r.status_code == 404 and r.json()["code"] != "not_found", (
        r.text
    )  # the API's own refusal, not a missing route


def _no_live(monkeypatch: pytest.MonkeyPatch) -> None:
    def refuse(request: Any) -> Any:
        raise AssertionError("the live worker was asked")

    monkeypatch.setattr(evaluate, "live_worker", refuse)


def test_every_baked_registered_level_is_read_never_live_evaluated(
    client: TestClient,
    done_run: tuple[str, str],
    settings: Settings,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Lead (2026-11-22, after the V25 quiet bench: a live evaluate on real Alachua is
    1,165 ms p95, over 150 ms): once the levers job has baked a run, a slider at any
    registered level of any lever reads the saved bytes and the live worker is never
    asked, so the default slider points never wait. Only an off-grid point (not a
    registered level, refused 400) or an unbaked one reaches the live path."""
    from b2p import levers
    from b2p_api.app import SAMPLE_LABEL

    pid, rid = done_run
    folder = runs.store.project_dir(settings, pid) / "runs" / rid
    key = levers._key(folder, LEVERS_FILE, settings.label == SAMPLE_LABEL)
    table = levers.load_levers()
    for lever in table.values():
        for level in lever.levels:
            path = levers.point_file(folder, lever.id, level)
            path.parent.mkdir(parents=True, exist_ok=True)
            body = {"saved": [lever.id, level], **key, "schema": POINT_SCHEMA}
            path.write_text(json.dumps(body))
    _no_live(monkeypatch)
    for lever in table.values():
        for level in lever.levels:
            r = client.post(_url(pid, rid), json={"lever": lever.id, "level": level})
            assert r.status_code == 200, (lever.id, level, r.text)
            assert r.json()["saved"] == [lever.id, level]
    state = client.app.state  # type: ignore[attr-defined]
    assert getattr(state, "live", None) is None, "no live worker was made"


def test_a_lever_the_bake_refused_is_refused_without_the_live_worker(
    client: TestClient,
    done_run: tuple[str, str],
    settings: Settings,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A lever the bake recorded as refused for this run (r_dev on a run with no
    developer parking terms, levers/points/refused.json) answers 409 with the recorded
    reason, as the live path would, without asking the live worker; a stale record
    (another run key) is not trusted."""
    from b2p import levers
    from b2p_api.app import SAMPLE_LABEL

    pid, rid = done_run
    folder = runs.store.project_dir(settings, pid) / "runs" / rid
    key = levers._key(folder, LEVERS_FILE, settings.label == SAMPLE_LABEL)
    reason = "refused: lever r_dev: the run has no developer parking terms"
    path = folder / levers.POINTS_DIR / levers.REFUSED_FILE
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({**key, "refused": {"r_dev": reason}}))
    _no_live(monkeypatch)
    level = levers.load_levers()["r_dev"].default
    r = client.post(_url(pid, rid), json={"lever": "r_dev", "level": level})
    assert r.status_code == 409, r.text
    assert r.json()["code"] == "evaluate_refused" and r.json()["reason"] == reason
    path.write_text(
        json.dumps({**key, "run_hash": "0" * 64, "refused": {"r_dev": reason}})
    )
    with pytest.raises(AssertionError, match="live worker was asked"):
        client.post(_url(pid, rid), json={"lever": "r_dev", "level": level})
