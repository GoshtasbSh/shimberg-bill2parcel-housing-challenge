"""End-to-end walk of every lever through the API on the synthetic sample store, with
the real evaluate handler (no planted worker). Session V25 wrote it before the fixes
(lead, 2026-11-23: completeness and correctness first).

One 2.x run is made through POST /runs; its levers job bakes the registered points.
Then each of the 5 levers is asked at every registered level, an off-grid level inside
a lever's range becomes a job that saves an exact point, that job can be cancelled, a
lever the bake refused answers 409, a stale point is made again, and bad requests are
refused. Every point is checked for its Figures, the no-feedback cannot_say line, the
run's run_hash and lock_sha, the levers sha and the synthetic stamp.
"""

import dataclasses
import json
import os
import time
from collections.abc import Callable, Iterator
from pathlib import Path
from typing import Any

import pytest
import yaml
from b2p import vocab
from b2p.figure import answers_from_run
from b2p.levers import LEVERS_FILE, POINT_SCHEMA, evaluate_point, load_levers
from b2p.levers import _sha as levers_sha
from b2p_api import evaluate, store
from b2p_api.app import RECORDINGS, Settings, create_app
from b2p_api.runs import run_dir
from fastapi.testclient import TestClient
from synth_store import ILLUSTRATIVE_CHANGES

ROOT = Path(__file__).resolve().parents[2]
V2 = ROOT / "assumptions" / "fl-2026q3-v2.yaml"
DRAWS, SEED = 1024, 42  # the registered Alachua file's draw frame (test_v28b)
LINE = vocab.label("terms", "no_feedback")
TABLE = load_levers()
# off-grid levels inside each continuous lever's registered range (between two
# levels); beta_quantile is a position on the discrete fitted sweep (each beta with
# its own alpha), so it has no off-grid point
OFF_GRID = {
    "cost_scale": 1.15,
    "fee_multiplier": 0.75,
    "rent_scale": 1.025,
    "r_dev": 0.6,
}


HOLD = """
_real_evaluate = HANDLERS["evaluate"]
def _held(args):
    import time as _t
    _t.sleep(60)
    return _real_evaluate(args)
HANDLERS["evaluate"] = _held
"""


def illustrative_v2(folder: Path) -> Path:
    """The 2.x set with the illustrative values (as test_v28b_run_fitted)."""
    content = yaml.safe_load(V2.read_text(encoding="utf-8"))
    for item in content["assumptions"]:
        change = ILLUSTRATIVE_CHANGES.get(item["key"])
        if isinstance(change, dict):
            item.update(change)
        elif change is not None:
            item["value"] = change
    path = folder / "illustrative-v2.yaml"
    path.write_text(yaml.safe_dump(content, sort_keys=False), encoding="utf-8")
    return path


@pytest.fixture(autouse=True)
def _layers(layers_copy: Path) -> None:
    """Fill the temp layers folder (a run checks its layer snapshots)."""


@pytest.fixture
def walk(
    settings: Settings,
    sample_store: Path,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    project_maker: Callable[[TestClient], str],
    job_waiter: Callable[..., dict[str, Any]],
) -> Iterator[dict[str, Any]]:
    """A finished 2.x run on the sample store with its levers job done."""
    monkeypatch.setenv("B2P_DATA_DIR", str(sample_store))
    s = dataclasses.replace(
        settings,
        data_dir=sample_store,
        assumptions=illustrative_v2(tmp_path),
        recordings_dir=RECORDINGS,
    )
    with TestClient(
        create_app(s), base_url="http://127.0.0.1", headers={"X-B2P-Client": "app"}
    ) as client:
        pid = project_maker(client)
        ask = {"draws": DRAWS, "seed": SEED}
        r = client.post(f"/api/projects/{pid}/runs", json=ask)
        assert r.status_code == 202, r.text
        job = job_waiter(client, r.json()["id"], timeout_s=300)
        assert job["state"] == "done", job
        rid = str(job["result"]["run_id"])
        levers_job = next(j for j in client.get("/api/jobs").json()
                          if j["kind"] == "levers")  # fmt: skip
        baked = job_waiter(client, levers_job["id"], timeout_s=600)
        assert baked["state"] == "done", baked.get("error")
        folder = run_dir(s, store.read_project(s, pid), rid)
        manifest = json.loads((folder / "manifest.json").read_text(encoding="utf-8"))
        yield {
            "client": client, "s": s, "pid": pid, "rid": rid, "folder": folder,
            "manifest": manifest, "baked": baked["result"],
            "refused": {x for x in baked["result"]["refused"].split(", ") if x},
        }  # fmt: skip


def _url(w: dict[str, Any]) -> str:
    return f"/api/projects/{w['pid']}/runs/{w['rid']}/evaluate"


def _check_point(w: dict[str, Any], body: bytes, lever: str, level: float) -> None:
    point = json.loads(body)
    assert point["schema"] == POINT_SCHEMA
    assert point["run_hash"] == w["manifest"]["run_hash"] == w["rid"]
    assert point["lock_sha"] == w["manifest"]["lock_sha"]
    assert point["levers_sha"] == levers_sha(LEVERS_FILE)
    assert point["synthetic"] is True, "the sample store is synthetic"
    assert (point["lever"], point["level"]) == (lever, level)
    figures = point["answers"]["figures"]
    assert figures, "a point holds the run's Figures"
    for fig in figures:
        assert fig["cannot_say"].count(LINE) == 1, fig["id"]


def _medians(body: bytes) -> list[float]:
    return [f["median"] for f in json.loads(body)["answers"]["figures"]]


def _job_point(
    w: dict[str, Any], waiter: Callable[..., dict[str, Any]], lever: str, level: float
) -> dict[str, Any]:
    """Ask for a point with the live lane forced to fall back, so it becomes a job."""
    evaluate.close_live(w["client"].app)
    r = w["client"].post(_url(w), json={"lever": lever, "level": level})
    assert r.status_code == 202, r.text
    return r.json()


def test_every_lever_at_every_level_and_off_grid_end_to_end(
    walk: dict[str, Any],
    job_waiter: Callable[..., dict[str, Any]],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    w, client = walk, walk["client"]
    # the sample run has no developer parking terms: r_dev is refused, its default
    # (the run itself) saved, so 4 x 5 + 1 points
    assert w["refused"] == {"r_dev"} and w["baked"]["made"] == "21", w["baked"]
    answers = json.loads(answers_from_run(w["folder"]).model_dump_json())
    for lever_id, lever in TABLE.items():
        for level in lever.levels:
            r = client.post(_url(w), json={"lever": lever_id, "level": level})
            if lever_id in w["refused"] and level != lever.default:
                # the default level of a refused lever is the run itself (saved)
                assert r.status_code == 409, (lever_id, level, r.text)
                assert r.json()["code"] == "evaluate_refused"
                continue
            assert r.status_code == 200, (lever_id, level, r.text)
            _check_point(w, r.content, lever_id, level)
            got = client.get(
                f"/api/projects/{w['pid']}/runs/{w['rid']}/points/{lever_id}/{level!r}"
            )
            assert got.status_code == 200 and got.content == r.content
            if level == lever.default:
                # the default point is the run itself: its Figures plus the line
                figs = json.loads(r.content)["answers"]["figures"]
                for fig in figs:
                    fig["cannot_say"].remove(LINE)
                assert figs == answers["figures"], lever_id
    # an off-grid level inside the range becomes a job that saves an exact point
    monkeypatch.setattr(evaluate, "LIVE_TIME_S", 1e-4)
    for lever_id, level in OFF_GRID.items():
        if lever_id in w["refused"]:
            r = client.post(_url(w), json={"lever": lever_id, "level": level})
            assert r.status_code == 409, (lever_id, r.text)
            continue
        job = job_waiter(client, _job_point(w, job_waiter, lever_id, level)["id"],
                         timeout_s=300)  # fmt: skip
        assert job["state"] == "done", job
        assert job["result"]["level"] == repr(level)
        again = client.post(_url(w), json={"lever": lever_id, "level": level})
        assert again.status_code == 200, "the job's point is read back"
        _check_point(w, again.content, lever_id, level)
        engine = evaluate_point(
            w["folder"], lever_id, level, data=w["s"].data_dir, synthetic=True,
            roots=[Path(r) for r in evaluate._roots(w["s"], w["folder"])],
        )  # fmt: skip
        assert again.content == engine, "the job's bytes are the engine point (D-4.5)"
        # an exact point between two registered levels lies between their Figures
        lo = max(x for x in TABLE[lever_id].levels if x < level)
        hi = min(x for x in TABLE[lever_id].levels if x > level)
        ends = [_medians(evaluate.point_path(w["folder"], lever_id, x).read_bytes())
                for x in (lo, hi)]  # fmt: skip
        for i, mid in enumerate(_medians(again.content)):
            a, b = ends[0][i], ends[1][i]
            assert min(a, b) - 1e-9 <= mid <= max(a, b) + 1e-9, (lever_id, i)


def test_a_running_point_job_is_cancelled(
    walk: dict[str, Any],
    job_waiter: Callable[..., dict[str, Any]],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    w, client = walk, walk["client"]
    lever_id = next(x for x in OFF_GRID if x not in w["refused"])
    monkeypatch.setattr(evaluate, "LIVE_TIME_S", 1e-4)
    # the real handler, held 60 s first, so the job is surely running at the cancel
    monkeypatch.setattr(evaluate, "LIVE_HANDLER", evaluate.LIVE_HANDLER + HOLD)
    job = _job_point(w, job_waiter, lever_id, OFF_GRID[lever_id])
    deadline = time.monotonic() + 60
    while (state := client.get(f"/api/jobs/{job['id']}").json())["process"] is None:
        assert state["state"] in ("queued", "running"), state
        assert time.monotonic() < deadline
        time.sleep(0.02)
    pid = state["process"]["pid"]
    t0 = time.monotonic()
    r = client.post(f"/api/jobs/{job['id']}/cancel")
    assert r.status_code == 200, r.text
    assert r.json()["state"] == "cancelled", r.json()
    assert time.monotonic() - t0 < 10, "a cancel ends the point job promptly"
    path = evaluate.point_path(w["folder"], lever_id, OFF_GRID[lever_id])
    time.sleep(0.5)
    assert not path.exists(), "a cancelled point job saves no point"
    with pytest.raises(ProcessLookupError):
        os.kill(pid, 0)  # the worker child is gone
    assert client.get(f"/api/jobs/{job['id']}").json()["state"] == "cancelled"


def test_a_stale_point_is_made_again_and_bad_asks_are_refused(
    walk: dict[str, Any], job_waiter: Callable[..., dict[str, Any]]
) -> None:
    w, client = walk, walk["client"]
    lever_id = next(x for x in TABLE if x not in w["refused"])
    level = TABLE[lever_id].levels[-1]
    path = evaluate.point_path(w["folder"], lever_id, level)
    good = path.read_bytes()
    stale = json.loads(good)
    stale["run_hash"] = "0" * 64
    path.write_text(json.dumps(stale), encoding="utf-8")
    points = f"/api/projects/{w['pid']}/runs/{w['rid']}/points"
    assert client.get(f"{points}/{lever_id}/{level!r}").status_code == 404
    r = client.post(_url(w), json={"lever": lever_id, "level": level})
    if r.status_code == 202:
        assert job_waiter(client, r.json()["id"], timeout_s=300)["state"] == "done"
        r = client.post(_url(w), json={"lever": lever_id, "level": level})
    assert r.status_code == 200, r.text
    assert r.content == good, "a stale point is made again, never served"
    bad = [
        ({"lever": "nope", "level": 1.0}, 400, "unknown_lever"),
        ({"lever": "cost_scale", "level": 5.0}, 400, "not_a_level"),
        ({"lever": "cost_scale", "level": 0.79}, 400, "not_a_level"),
        ({"lever": "r_dev", "level": -0.1}, 400, "not_a_level"),
        ({"lever": "beta_quantile", "level": 0.1}, 400, "not_a_level"),
    ]
    for ask, status, code in bad:
        r = client.post(_url(w), json=ask)
        assert (r.status_code, r.json().get("code")) == (status, code), (ask, r.text)
    r = client.post(_url(w), content=b'{"lever": "cost_scale", "level": NaN}',
                    headers={"Content-Type": "application/json"})  # fmt: skip
    assert r.status_code == 422, r.text
    r = client.post(f"/api/projects/{w['pid']}/runs/{'f' * 64}/evaluate",
                    json={"lever": "cost_scale", "level": 1.0})  # fmt: skip
    assert r.status_code == 404, r.text
