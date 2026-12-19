"""This module is the live evaluate route: a slider point of a finished run
(B10, D-4.2, D-4.5, D-4.6, ARCH-16). Session V25 WP1 made it.

POST /projects/{id}/runs/{run}/evaluate takes one lever and one registered level.
A point already saved under the run (levers/points/) is read back. Otherwise the
live worker child (b2p_api.live, never the API process, never behind the job
runner) evaluates it over the live store's mapped tables within LIVE_TIME_S; a
point past that limit, or a worker that is busy, crashed or over its cap, becomes
a job that runs the same handler code in a one-shot supervised worker and saves
the point, so a slider and a job give the same bytes (D-4.5). GET .../points/
{lever}/{level} reads a saved point. Only lever ids from assumptions/levers.yaml and
levels inside a lever's registered range are accepted (beta_quantile: its registered
levels only; b2p level_ok), checked before any child is asked.

After each 2.x run the run job queues one "levers" job (lead decision 2026-11-22, like
the beta sweep: queued from the worker thread, so it holds no user quota slot). It
bakes every registered point of the run in one supervised worker from one atoms load
(b2p.public.bake), so a slider read is a saved-point read; a point not baked yet keeps
the live and job path.
"""

from __future__ import annotations

import functools
import logging
import math
import os
import threading
from pathlib import Path
from typing import Annotated, Any, Literal

from b2p.public import (
    GRID_ONLY,
    LEVER_IDS,
    atomic_write,
    level_ok,
    load_levers,
    point_file,
    saved_point,
    saved_refusal,
)
from fastapi import APIRouter, Depends, Request
from fastapi.responses import Response
from pydantic import BaseModel, ConfigDict, Field

from b2p_api import live, store, supervisor
from b2p_api.app import SAMPLE_LABEL, ApiError, Refusal, Settings, settings_of
from b2p_api.jobs import Job, JobCancelled, JobContext, RunnerDep
from b2p_api.runs import is_2x, read_manifest, run_dir

log = logging.getLogger("b2p_api.evaluate")
router = APIRouter(
    responses={
        400: {"model": ApiError},
        404: {"model": ApiError},
        409: {"model": ApiError},
        422: {"model": ApiError},
    }
)
SettingsDep = Annotated[Settings, Depends(settings_of)]

# estimate (D-4.2 sets a per-request limit, D-4.6 a 150 ms p95 target): the live
# limit a slider waits before its point becomes a job. Measured p95 decides TL6.
LIVE_TIME_S = live.LIVE_TIME_LIMIT_S
# estimate: a job's one point; the planted Alachua from-atoms reproduce took about
# 5 s on this Mac (V23 WP3 bench), so 600 s covers a loaded machine.
JOB_TIME_S = 600.0
# estimate: the whole pre-bake of one run (25 points from one atoms load). The
# declared wall target for Alachua is under 3 min (lead, 2026-11-22, before any
# measure); the limit is 10x that so a loaded machine still finishes.
LEVERS_TIME_S = 1800.0
# The statewide run bakes every county's points from one atoms load, so its tool
# sets a longer limit here (tools/statewide_run.py, 2026-12-19); the limit only stops
# a stuck worker, it never changes a number.
LEVERS_TIME_ENV = "B2P_LEVERS_TIME_S"


def levers_time_s() -> float:
    """The wall limit of one "levers" job: LEVERS_TIME_ENV when it is a number of
    seconds of at least LEVERS_TIME_S, else LEVERS_TIME_S."""
    try:
        asked = float(os.environ.get(LEVERS_TIME_ENV, ""))
    except ValueError:
        return LEVERS_TIME_S
    return asked if math.isfinite(asked) and asked >= LEVERS_TIME_S else LEVERS_TIME_S


# The evaluate handler both lanes run (tests plant another). The engine is imported
# before the worker says it is ready, so the first request does not pay for it.
LIVE_HANDLER = """
from pathlib import Path as _P
import b2p.levers as _levers
import b2p.livestore as _livestore
import b2p.runs as _runs
_store = None
def h_evaluate(args):
    global _store
    if _store is None:
        _store = _livestore.LiveStore()
    run = _P(args["run"])
    tables = _store.open(run).tables if args.get("mapped", True) else None
    return _levers.evaluate_point(
        run, args["lever"], float(args["level"]), data=_P(args["data"]),
        tables=tables, synthetic=bool(args["synthetic"]),
        roots=[_P(r) for r in args["roots"]],
    ).decode("utf-8")
def h_bake(args):
    return _levers.bake(
        _P(args["run"]), data=_P(args["data"]), synthetic=bool(args["synthetic"]),
        roots=[_P(r) for r in args["roots"]],
    )
HANDLERS["evaluate"] = h_evaluate
HANDLERS["bake"] = h_bake
"""
_live_lock = threading.Lock()


class EvaluateRequest(BaseModel):
    """One slider point: a lever id and a level (b2p level_ok)."""

    model_config = ConfigDict(extra="forbid")

    lever: str = Field(max_length=40)
    level: float = Field(allow_inf_nan=False)


def level_name(level: float) -> str:
    """The level as it appears in a point's path and a job result (repr of float)."""
    return repr(float(level) + 0.0)


def _checked(lever: str, level: float) -> float:
    """Return level when it is an exact point of lever (b2p level_ok: inside the
    registered range, or a registered level of a grid-only lever); refuse 400
    otherwise, listing the registered levels."""
    table = load_levers()
    if lever not in table:
        raise Refusal(400, "unknown_lever", "No such lever.", list(LEVER_IDS))
    if not level_ok(table[lever], level):
        levels = table[lever].levels
        reason = (
            "This lever takes only its registered levels."
            if lever in GRID_ONLY
            else f"A level of this lever lies from {levels[0]} to {levels[-1]}."
        )
        raise Refusal(400, "not_a_level", reason, [level_name(x) for x in levels])
    return float(level) + 0.0  # -0.0 is the 0.0 level: one point, one file (D-4.5)


def _run_folder(s: Settings, project_id: str, run_id: str) -> Path:
    """Return the finished run's folder; 404 for an unknown project or run, 409 for
    a run folder without a readable manifest (not finished, or broken)."""
    project = store.read_project(s, project_id)
    folder = run_dir(s, project, run_id)
    try:
        read_manifest(folder)
    except Exception:  # noqa: BLE001 (any unreadable manifest is one refusal)
        raise Refusal(
            409, "run_not_finished", "This run has no finished results to evaluate."
        ) from None
    return folder


def point_path(folder: Path, lever: str, level: float) -> Path:
    return point_file(folder, lever, level)


def _fresh(s: Settings, folder: Path, lever: str, level: float) -> bytes | None:
    """The saved point when it was made from this run, data.lock, levers file and
    stamp (checker A1); a stale one is made again, never served."""
    return saved_point(folder, lever, level, synthetic=s.label == SAMPLE_LABEL)


def _roots(s: Settings, folder: Path) -> list[str]:
    """The input roots an API run's atoms load may read besides the repo and data
    (V25 walk): its project folder (the committed rules) and the assumption set
    folder, as the variant job passes them (V25b). Without them every point of a run
    whose workspace or assumption set lies outside the repo is refused."""
    return [str(folder.parent.parent), str(s.assumptions.resolve().parent)]


def _args(s: Settings, folder: Path, lever: str, level: float) -> dict[str, Any]:
    return {
        "run": str(folder),
        "lever": lever,
        "level": level,
        "data": str(s.data_dir),
        "synthetic": s.label == SAMPLE_LABEL,
        "roots": _roots(s, folder),
    }


def _worker(
    s: Settings, *, time_limit_s: float, lane: Literal["live", "job"]
) -> live.LiveWorker:
    """A supervised worker running LIVE_HANDLER. D-2.5 (V25 WP2): the live worker
    gets the live cap (b2p.budget.LIVE_BYTES); a job-lane worker (a point job, the
    levers job) runs in place of a run child, one job at a time, so it gets the run
    cap."""
    return live.LiveWorker(
        supervisor.child_env(s.data_dir, s.layers_dir, engine=True),
        handlers=LIVE_HANDLER,
        time_limit_s=time_limit_s,
        mem_cap_mb=live.LIVE_MEM_MB if lane == "live" else s.run_mem_mb,
    )


def live_worker(request: Request) -> live.LiveWorker:
    """The app's one live worker, made on first use (spawned on first request)."""
    with _live_lock:
        worker = getattr(request.app.state, "live", None)
        if worker is None:
            worker = _worker(
                request.app.state.settings, time_limit_s=LIVE_TIME_S, lane="live"
            )
            request.app.state.live = worker
        return worker


def close_live(app: Any) -> None:
    """Stop the app's live worker (lifespan end); nothing outlives the API."""
    with _live_lock:
        worker = getattr(app.state, "live", None)
        app.state.live = None
    if worker is not None:
        worker.close()


def _save(path: Path, body: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    atomic_write(path, body)


def _point_job(
    ctx: JobContext, s: Settings, folder: Path, lever: str, level: float
) -> dict[str, str]:
    """Evaluate one point in a fresh supervised worker (the live handler code, the
    release tables) and save it under the run."""
    path = point_path(folder, lever, level)
    if _fresh(s, folder, lever, level) is None:
        worker = _worker(s, time_limit_s=JOB_TIME_S, lane="job")
        try:
            # the job owns its worker child, so a cancel kills it (V25 walk: before,
            # a cancel waited 30 s and the point job ran on to done)
            ctx.attach(worker.child(), folder)
            args = {**_args(s, folder, lever, level), "mapped": False}
            body = str(worker.evaluate(args, time_limit_s=JOB_TIME_S))
        except live.LiveError as exc:
            if ctx.cancelled:
                raise JobCancelled from None
            ctx.fail("evaluate_refused", str(exc), [])
        except live.LiveFallback as exc:
            if ctx.cancelled:
                raise JobCancelled from None
            ctx.fail("evaluate_failed", f"the point did not finish: {exc}", [])
        finally:
            worker.close()
        if ctx.cancelled:  # a cancel that came as the answer did: nothing saved
            raise JobCancelled
        _save(path, body.encode("utf-8"))
    return {"run_id": folder.name, "lever": lever, "level": level_name(level)}


def levers_work(ctx: JobContext, s: Settings, folder: Path) -> dict[str, str]:
    """The "levers" job of a 2.x run: bake every registered point in a fresh
    supervised worker (the live handler code, the release tables, one atoms load).
    A lever the run lacks is named in the result, not a failure."""
    limit = levers_time_s()
    worker = _worker(s, time_limit_s=limit, lane="job")
    args = {
        "run": str(folder),
        "data": str(s.data_dir),
        "synthetic": s.label == SAMPLE_LABEL,
        "roots": _roots(s, folder),
    }
    try:
        report = worker.request("bake", args, time_limit_s=limit)
    except live.LiveError as exc:
        ctx.fail("levers_failed", str(exc), [])
    except live.LiveFallback as exc:
        ctx.fail("levers_failed", f"the lever points did not finish: {exc}", [])
    finally:
        worker.close()
    refused = report.get("refused") or {}
    return {
        "run_id": folder.name,
        "made": str(report.get("made", 0)),
        "kept": str(report.get("kept", 0)),
        "refused": ", ".join(sorted(refused)),
        "wall_s": str(report.get("wall_s", "")),
    }


def _json(body: bytes) -> Response:
    return Response(content=body, media_type="application/json")


@router.post(
    "/projects/{project_id}/runs/{run_id}/evaluate",
    responses={202: {"model": Job}},
)
def evaluate_point(
    project_id: str,
    run_id: str,
    body: EvaluateRequest,
    request: Request,
    s: SettingsDep,
    runner: RunnerDep,
) -> Response:
    """Answer one slider point of a finished run: a saved point, else the live
    worker within LIVE_TIME_S, else 202 with the job that makes it."""
    level = _checked(body.lever, body.level)
    folder = _run_folder(s, project_id, run_id)
    path = point_path(folder, body.lever, level)
    saved = _fresh(s, folder, body.lever, level)
    if saved is not None:
        return _json(saved)
    # a lever the bake refused for this run answers its recorded reason, as the live
    # path would, without a live evaluate (V25: 1,165 ms p95 on real Alachua)
    refused = saved_refusal(folder, body.lever, synthetic=s.label == SAMPLE_LABEL)
    if refused is not None:
        raise Refusal(409, "evaluate_refused", refused)
    try:
        answer = live_worker(request).evaluate(_args(s, folder, body.lever, level))
    except live.LiveError as exc:
        raise Refusal(409, "evaluate_refused", str(exc)) from None
    except live.LiveFallback as exc:
        log.info("evaluate %s %s became a job (%s)", body.lever, level, exc.reason)
        job = runner.submit(
            "run",
            project_id,
            functools.partial(
                _point_job, s=s, folder=folder, lever=body.lever, level=level
            ),
        )
        return Response(
            content=job.model_dump_json(), status_code=202,
            media_type="application/json",
        )  # fmt: skip
    data = str(answer).encode("utf-8")
    _save(path, data)
    return _json(data)


class LeverOut(BaseModel):
    """One lever a W6 slider may move: its exact levels (rising) and its default."""

    id: str
    label: str
    unit: str
    levels: list[float]
    default: float
    source: str


@router.get("/projects/{project_id}/runs/{run_id}/levers")
def list_levers(project_id: str, run_id: str, s: SettingsDep) -> list[LeverOut]:
    """The levers of a finished run's sliders (assumptions/levers.yaml, F6 W6), in
    the registered order; 404 for an unknown run, 409 for an unfinished one. A 1.x
    run has no atoms to move, so it lists none and W6 draws no slider."""
    if not is_2x(_run_folder(s, project_id, run_id)):
        return []
    table = load_levers()
    return [
        LeverOut(
            id=lid,
            label=table[lid].label,
            unit=table[lid].unit,
            levels=list(table[lid].levels),
            default=table[lid].default,
            source=table[lid].source,
        )
        for lid in LEVER_IDS
        if lid in table
    ]


@router.get("/projects/{project_id}/runs/{run_id}/points/{lever}/{level}")
def read_point(
    project_id: str, run_id: str, lever: str, level: str, s: SettingsDep
) -> Response:
    """Return a saved point of a finished run; 404 when it was not made yet."""
    try:
        value = float(level)
    except ValueError:
        raise Refusal(400, "not_a_level", "The level is not a number.") from None
    if not math.isfinite(value):
        raise Refusal(400, "not_a_level", "The level is not a number.")
    checked = _checked(lever, value)
    saved = _fresh(s, _run_folder(s, project_id, run_id), lever, checked)
    if saved is None:
        raise Refusal(404, "no_point", "This point has not been evaluated yet.")
    return _json(saved)
