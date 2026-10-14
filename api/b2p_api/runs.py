"""This file holds the run routes: create a run job, list runs, read results, diff two
runs, the full input check, publish and archive, and the parcel search and inspector.

Session 08 made it. A run is refused up front with every blocking reason at once and
checked again when the job starts; run folders are written by the engine and never
changed afterwards, so publish and archive live in project.json only. The inspector
shows engine results, an SVG sketch built from numbers only, and a model-written
summary that is dropped when it states a number the engine did not produce.
"""

from __future__ import annotations

import datetime as dt
import functools
import hashlib
import html
import json
import logging
import math
import os
import queue
import re
import stat
import threading
import unicodedata
import urllib.request
from collections import OrderedDict
from collections.abc import Callable, Mapping, Sequence
from concurrent.futures import Future
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Annotated, Any, Literal, cast

import duckdb
import numpy as np
import shapely  # type: ignore[import-untyped]
from b2p.assumptions import AssumptionSet, assumptions_hash, load_assumptions
from b2p.compiler.provider import (
    AnswerError,
    Ask,
    ChatRequest,
    ProviderError,
    load_config,
    navigator_provider,
)
from b2p.draws import DrawFrame, draw_frame, draws_max
from b2p.manifests import (
    CountyResult,
    FunnelStage,
    LayerManifest,
    ParcelResult,
    RunManifest,
    StateResult,
    footer_line,
    is_active,
    load_layer,
)
from b2p.pipeline import RUN_OPTIONS
from b2p.rules import load_rules, rules_hash, runnable_problems
from b2p.runnames import DEFAULT_SCENARIOS, Metric
from b2p.runs import DETERMINISTIC, RESULT_FILES, check_inputs, run_simulation
from b2p.simulate import p_profit
from b2p.store import COUNTY_FIPS, STORE
from fastapi import APIRouter, Depends, Query
from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    TypeAdapter,
    ValidationError,
    field_validator,
)

from b2p_api import store
from b2p_api.app import ApiError, Refusal, Settings, register_secret, settings_of
from b2p_api.jobs import LOGGERS, Job, JobContext, RunnerDep, log_capture
from b2p_api.layers import layer_blockers
from b2p_api.review import SEMVER_RE, committed_path
from b2p_api.store import Project, RulesVersion

RUN_ID_RE = re.compile(r"^\d{8}T\d{12}Z-[0-9a-f]{8}$")
BLOCKED = "This run cannot start yet."
NOT_ALLOWED = "Only the sample counties can be run."
MAX_SEED = 2**32 - 1
CACHE_MAX = 512
__all__ = ["run_simulation"]  # tests patch it here

router = APIRouter(
    responses={
        400: {"model": ApiError},
        404: {"model": ApiError},
        409: {"model": ApiError},
        422: {"model": ApiError},
    }
)
SettingsDep = Annotated[Settings, Depends(settings_of)]
Status = Literal["unpublished", "published", "archived"]


class RunRequest(BaseModel):
    """The body of POST /runs; None fields take the settings or assumption defaults."""

    model_config = ConfigDict(extra="forbid")

    rules_version: str | None = Field(default=None, pattern=SEMVER_RE.pattern)
    benchmarks: list[str] = Field(default=[], max_length=len(DEFAULT_SCENARIOS))
    counties: list[int] | None = Field(default=None, min_length=1, max_length=67)
    draws: int | None = Field(default=None, ge=1)
    seed: int | None = Field(default=None, ge=0, le=MAX_SEED)
    metric: Metric = "permits_authorized"

    @field_validator("benchmarks")
    @classmethod
    def _benchmarks(cls, value: list[str]) -> list[str]:
        unknown = [v for v in value if v not in DEFAULT_SCENARIOS]
        if unknown or len(set(value)) != len(value):
            raise ValueError(
                f"each benchmark once, from: {', '.join(DEFAULT_SCENARIOS)}"
            )
        return value


class RunSummary(BaseModel):
    """One run in the run list."""

    run_id: str
    started_at: dt.datetime
    duration_s: float
    scenarios: list[str]
    counties: list[int]
    status: Status
    stale: bool
    stale_reasons: list[str]
    footer: str


class RunDetail(BaseModel):
    """One run: its frozen manifest, status, cheap staleness and state results."""

    manifest: RunManifest
    status: Status
    stale: bool
    stale_reasons: list[str]
    state: list[StateResult]
    label: str


class InputCheck(BaseModel):
    """The full input check: every input hashed again and compared."""

    stale: bool
    reasons: list[str]


class ScenarioDelta(BaseModel):
    """This run minus the other run for one scenario (None when a side has none)."""

    scenario: str
    median: float | None
    p10: float | None
    p90: float | None


class CountyDelta(BaseModel):
    """This run minus the other for one county; None with the reason in note."""

    scenario: str
    county_fips: str
    median: float | None
    p10: float | None
    p90: float | None
    parcels_affected: int | None
    newly_feasible: int | None
    note: str | None


class RunDiff(BaseModel):
    """What changed between two runs of one project."""

    run_id: str
    against: str
    manifest_changes: list[str]
    scenarios: list[ScenarioDelta]
    counties: list[CountyDelta]
    only_in_run: list[str]
    only_in_against: list[str]


_STATE = TypeAdapter(list[StateResult])
_COUNTIES = TypeAdapter(list[CountyResult])
_FUNNELS = TypeAdapter(dict[str, list[FunnelStage]])
# Small caches keyed by (path, mtime_ns, size): run files never change after the run,
# and layer manifests and the assumption set are read again only when they change.
_CACHE: dict[tuple[str, str], tuple[tuple[int, int], object]] = {}


def _cached[T](kind: str, path: Path, load: Callable[[Path], T]) -> T:
    st = path.stat()
    stamp = (st.st_mtime_ns, st.st_size)
    key = (kind, str(path))
    hit = _CACHE.get(key)
    if hit is not None and hit[0] == stamp:
        return hit[1]  # type: ignore[return-value]
    value = load(path)
    if len(_CACHE) >= CACHE_MAX:
        _CACHE.clear()
    _CACHE[key] = (stamp, value)
    return value


def _sentence(text: str) -> str:
    text = " ".join(str(text).splitlines()[0].split()) if str(text).strip() else ""
    text = text[:1].upper() + text[1:]
    return text if text.endswith(".") else text + "."


@dataclass(frozen=True)
class AssumptionFacts:
    """The assumption set's hash and draw limit, or why it cannot be read."""

    hash: str | None
    draws_max: int | None
    problem: str | None


def _read_facts(path: Path) -> AssumptionFacts:
    try:
        aset = load_assumptions(path)
    except (OSError, ValueError) as exc:
        return AssumptionFacts(None, None, _sentence(str(exc)))
    try:
        most: int | None = draws_max(aset)
    except ValueError:
        most = None  # the engine refuses the run and names the missing key
    return AssumptionFacts(assumptions_hash(aset), most, None)


def assumption_facts(s: Settings) -> AssumptionFacts:
    """Read the settings' assumption set once per change of the file."""
    try:
        return _cached("assumptions", s.assumptions, _read_facts)
    except OSError:
        return AssumptionFacts(None, None, "The assumption set file is missing.")


def _layer(path: Path) -> LayerManifest | None:
    try:
        return load_layer(path)
    except (OSError, ValueError):
        return None


def current_snapshots(s: Settings) -> dict[str, tuple[str, str]]:
    """Return (date, sha256) of every active layer with a snapshot, as runs record."""
    out: dict[str, tuple[str, str]] = {}
    for path in sorted(s.layers_dir.glob("*/manifest.yaml")):
        try:
            m = _cached("layer", path, _layer)
        except OSError:
            continue
        if m is not None and m.snapshot is not None and is_active(m):
            out[m.id] = (m.snapshot.date.isoformat(), m.snapshot.sha256)
    return out


def stale_reasons(
    m: RunManifest, snapshots: dict[str, tuple[str, str]], facts: AssumptionFacts
) -> list[str]:
    """The cheap check: layer snapshot ids, dates and hashes, and the assumptions."""
    reasons: list[str] = []
    seen = set()
    for ref in m.layer_snapshots:
        seen.add(ref.id)
        now = snapshots.get(ref.id)
        if now is None:
            reasons.append(f"layer {ref.id} is gone (the run used {ref.date})")
        elif now != (ref.date.isoformat(), ref.sha256):
            reasons.append(f"layer {ref.id} snapshot changed: {ref.date} to {now[0]}")
    for layer_id in sorted(set(snapshots) - seen):
        reasons.append(f"layer {layer_id} was added ({snapshots[layer_id][0]})")
    if facts.hash is None:
        reasons.append(f"assumptions cannot be read: {facts.problem}")
    elif facts.hash != m.assumptions.hash:
        reasons.append(f"assumptions changed since the run ({m.assumptions.id})")
    return reasons


def _no_run(run_id: str) -> Refusal:
    shown = run_id if RUN_ID_RE.match(run_id) else "with that id"
    return Refusal(404, "no_run", f"There is no run {shown}.")


def run_dir(s: Settings, project: Project, run_id: str) -> Path:
    """Return a run folder of the project; 404 no_run for a bad or absent id.

    The id pattern is checked before any path is built.
    """
    if not RUN_ID_RE.match(run_id):
        raise _no_run(run_id)
    root = (store.project_dir(s, project.id) / "runs").resolve()
    path = root / run_id
    if path.is_symlink() or not path.is_dir() or path.resolve().parent != root:
        raise _no_run(run_id)
    return path


def read_manifest(folder: Path) -> RunManifest:
    """Read a run's frozen manifest.json; 409 run_unreadable when it is damaged."""
    try:
        return _cached(
            "manifest",
            folder / "manifest.json",
            lambda p: RunManifest.model_validate_json(p.read_bytes()),
        )
    except (OSError, ValueError):
        raise Refusal(
            409, "run_unreadable", "This run folder is incomplete or damaged."
        ) from None


def _results[T](folder: Path, name: str, adapter: TypeAdapter[T]) -> T:
    try:
        return _cached(
            name, folder / name, lambda p: adapter.validate_json(p.read_bytes())
        )
    except (OSError, ValueError):
        raise Refusal(
            409, "run_unreadable", f"The run's {name} is missing or damaged."
        ) from None


def scenario_of(m: RunManifest, value: str) -> str:
    """Return value when it is one of the run's scenarios (exact); 400 no_scenario."""
    if value not in m.scenarios:
        raise Refusal(400, "no_scenario", "This run has no such scenario.", m.scenarios)
    return value


def run_status(project: Project, run_id: str) -> Status:
    """Return the run's status from project.json (the manifest file is frozen)."""
    if run_id in project.archived_run_ids:
        return "archived"
    return "published" if project.published_run_id == run_id else "unpublished"


def _summary(
    project: Project,
    m: RunManifest,
    snapshots: dict[str, tuple[str, str]],
    facts: AssumptionFacts,
) -> RunSummary:
    reasons = stale_reasons(m, snapshots, facts)
    return RunSummary(
        run_id=m.run_id,
        started_at=m.started_at,
        duration_s=m.duration_s,
        scenarios=list(m.scenarios),
        counties=list(m.counties),
        status=run_status(project, m.run_id),
        stale=bool(reasons),
        stale_reasons=reasons,
        footer=footer_line(m),
    )


def _version_record(project: Project, version: str | None) -> RulesVersion | None:
    if version is None:
        return max(
            project.rules_versions,
            key=lambda v: tuple(int(p) for p in v.version.split(".")),
            default=None,
        )
    return next((v for v in project.rules_versions if v.version == version), None)


def _rules_reasons(s: Settings, project: Project, record: RulesVersion) -> list[str]:
    try:
        rf = load_rules(committed_path(s, project, record.version))
    except Refusal as refusal:
        return [f"rules_unreadable: {refusal.error.reason}"]
    except (OSError, ValueError):
        return [
            f"rules_unreadable: The file of version {record.version} cannot be read."
        ]
    if rules_hash(rf) != record.hash:
        return [f"rules_changed: Version {record.version} changed after its commit."]
    pending = " is pending review"
    return [
        f"{'rules_pending' if p.endswith(pending) else 'rules_not_runnable'}: {p}"
        for p in runnable_problems(rf)
    ]


def _store_reasons(s: Settings, counties: Sequence[int]) -> list[str]:
    if not (s.data_dir / STORE).is_file():
        return ["no_store: The parcel store is not built yet; refresh a layer first."]
    try:
        cur = store.store_cursor(s)
        try:
            counts = [
                cur.execute(
                    "SELECT count(*) FROM parcels WHERE co_no = ?", [county]
                ).fetchone()
                for county in counties
            ]
        finally:
            cur.close()
    except (OSError, duckdb.Error):
        return ["no_store: The parcel store cannot be read; rebuild it."]
    return [
        f"no_parcels: county {county} has no parcels in the store"
        for county, row in zip(counties, counts, strict=True)
        if not row or not row[0]
    ]


def blocking_reasons(s: Settings, project: Project, req: RunRequest) -> list[str]:
    """Return every reason the run cannot start, each led by its own code."""
    reasons: list[str] = []
    record = _version_record(project, req.rules_version)
    if record is None:
        what = (
            f"version {req.rules_version}" if req.rules_version else "committed rules"
        )
        reasons.append(f"no_version: This project has no {what}; commit one first.")
    else:
        reasons += _rules_reasons(s, project, record)
    if (problem := assumption_facts(s).problem) is not None:
        reasons.append(f"no_assumptions: {problem}")
    reasons += [f"layer_blocked: {line}" for line in layer_blockers(s)]
    reasons += _store_reasons(s, req.counties or s.counties)
    return reasons


def _run_work(
    ctx: JobContext, s: Settings, project_id: str, req: RunRequest, record: RulesVersion
) -> dict[str, str]:
    """Check the blocking reasons again, then run the engine into the project's runs."""
    project = store.read_project(s, project_id)
    reasons = blocking_reasons(s, project, req)
    if reasons:
        ctx.fail("run_blocked", BLOCKED, reasons)
    rules = committed_path(s, project, record.version)
    out = store.project_dir(s, project_id) / "runs"
    with log_capture(ctx, LOGGERS):
        try:
            folder = run_simulation(
                list(req.counties or s.counties),
                [str(rules), *req.benchmarks],
                out,
                draws=req.draws,
                seed=req.seed,
                metric=req.metric,
                data=s.data_dir,
                assumptions=s.assumptions,
            )
        except (OSError, ValueError) as exc:
            ctx.fail("run_failed", _sentence(str(exc)))
    return {
        "run_id": folder.name,
        "rules_version": record.version,
        "rules_hash": record.hash,
    }


@router.post("/projects/{project_id}/runs", status_code=202)
def create_run(
    project_id: str, body: RunRequest, s: SettingsDep, runner: RunnerDep
) -> Job:
    """Queue a run of a committed rules version and benchmarks; refuse with reasons."""
    project = store.read_project(s, project_id)
    counties = sorted(set(body.counties or s.counties))
    if not set(counties) <= set(s.counties):
        raise Refusal(
            400, "county_not_allowed", NOT_ALLOWED, [str(c) for c in s.counties]
        )
    most = assumption_facts(s).draws_max
    if body.draws is not None and most is not None and body.draws > most:
        raise Refusal(
            400, "too_many_draws", f"A run may ask for at most {most:,} draws."
        )
    record = _version_record(project, body.rules_version)
    fixed = body.model_copy(
        update={
            "counties": counties,
            "rules_version": record.version if record else body.rules_version,
        }
    )
    reasons = blocking_reasons(s, project, fixed)
    if reasons or record is None:
        raise Refusal(409, "run_blocked", BLOCKED, reasons)
    work = functools.partial(
        _run_work, s=s, project_id=project_id, req=fixed, record=record
    )
    return runner.submit("run", project_id, work)


def _run_folders(s: Settings, project_id: str) -> list[Path]:
    root = store.project_dir(s, project_id) / "runs"
    try:
        entries = list(os.scandir(root))
    except (FileNotFoundError, NotADirectoryError):
        return []
    return [
        root / e.name
        for e in entries
        if RUN_ID_RE.match(e.name) and e.is_dir(follow_symlinks=False)
    ]


@router.get("/projects/{project_id}/runs")
def list_runs(project_id: str, s: SettingsDep) -> list[RunSummary]:
    """List the project's readable run folders, newest first."""
    project = store.read_project(s, project_id)
    snapshots, facts = current_snapshots(s), assumption_facts(s)
    out = []
    for folder in _run_folders(s, project_id):
        try:
            m = read_manifest(folder)
        except Refusal:
            continue  # a failed or damaged folder; GET on it says why
        out.append(_summary(project, m, snapshots, facts))
    return sorted(out, key=lambda r: (r.started_at, r.run_id), reverse=True)


def _project_run(
    s: Settings, project_id: str, run_id: str
) -> tuple[Project, Path, RunManifest]:
    project = store.read_project(s, project_id)
    folder = run_dir(s, project, run_id)
    return project, folder, read_manifest(folder)


@router.get("/projects/{project_id}/runs/{run_id}")
def get_run(project_id: str, run_id: str, s: SettingsDep) -> RunDetail:
    """Return one run's manifest, status, staleness and state results."""
    _, folder, m = _project_run(s, project_id, run_id)
    project = store.read_project(s, project_id)
    reasons = stale_reasons(m, current_snapshots(s), assumption_facts(s))
    return RunDetail(
        manifest=m,
        status=run_status(project, run_id),
        stale=bool(reasons),
        stale_reasons=reasons,
        state=_results(folder, "state.json", _STATE),
        label=s.label,
    )


@router.get("/projects/{project_id}/runs/{run_id}/counties")
def get_counties(
    project_id: str, run_id: str, scenario: str, s: SettingsDep
) -> list[CountyResult]:
    """Return the county results of one of the run's scenarios."""
    _, folder, m = _project_run(s, project_id, run_id)
    name = scenario_of(m, scenario)
    return [
        r for r in _results(folder, "counties.json", _COUNTIES) if r.scenario == name
    ]


@router.get("/projects/{project_id}/runs/{run_id}/funnel")
def get_funnel(
    project_id: str, run_id: str, scenario: str, s: SettingsDep
) -> list[FunnelStage]:
    """Return the eligibility funnel of one of the run's scenarios."""
    _, folder, m = _project_run(s, project_id, run_id)
    return _results(folder, "funnel.json", _FUNNELS).get(scenario_of(m, scenario), [])


@router.get("/projects/{project_id}/runs/{run_id}/check")
def check_run(project_id: str, run_id: str, s: SettingsDep) -> InputCheck:
    """Hash every input of the run again (slow) and list what changed."""
    _, _, m = _project_run(s, project_id, run_id)
    try:
        reasons = check_inputs(m, s.data_dir)
    except (OSError, ValueError) as exc:
        reasons = [f"the inputs cannot be checked: {_sentence(str(exc))}"]
    return InputCheck(stale=bool(reasons), reasons=reasons)


def _minus(a: float | None, b: float | None) -> float | None:
    return None if a is None or b is None else a - b


def manifest_changes(m: RunManifest, o: RunManifest) -> list[str]:
    """One line per manifest setting that differs (this run's value last)."""
    lines: list[str] = []
    for name, a, b in (
        ("rules", m.rules, o.rules),
        ("assumptions", m.assumptions, o.assumptions),
    ):
        if a.hash != b.hash:
            lines.append(
                f"{name}: {b.id} {b.version} ({b.hash[:7]}) -> "
                f"{a.id} {a.version} ({a.hash[:7]})"
            )
    mine = {r.id: (r.date, r.sha256) for r in m.layer_snapshots}
    theirs = {r.id: (r.date, r.sha256) for r in o.layer_snapshots}
    for layer_id in sorted(set(mine) | set(theirs)):
        if mine.get(layer_id) != theirs.get(layer_id):
            was = theirs[layer_id][0].isoformat() if layer_id in theirs else "none"
            now = mine[layer_id][0].isoformat() if layer_id in mine else "none"
            lines.append(f"layer {layer_id}: {was} -> {now}")
    for name, x, y in (
        ("seed", o.seed, m.seed),
        ("draws", o.draws, m.draws),
        ("counties", o.counties, m.counties),
        ("metric", o.outcome_metric, m.outcome_metric),
    ):
        if x != y:
            lines.append(f"{name}: {x} -> {y}")
    return lines


def _county_delta(
    key: tuple[str, str], a: CountyResult | None, b: CountyResult | None
) -> CountyDelta:
    """This minus the other; None deltas with a note when a side is missing or has a
    no-estimate reason (a missing estimate is never a zero change)."""
    if a is None or b is None:
        note: str | None = "only in this run" if b is None else "only in the other run"
    elif a.no_estimate_reason or b.no_estimate_reason:
        sides = (("this run", a), ("other run", b))
        note = "no estimate; " + "; ".join(
            f"{side}: {r.no_estimate_reason}"
            for side, r in sides
            if r.no_estimate_reason
        )
    else:
        return CountyDelta(
            scenario=key[0],
            county_fips=key[1],
            median=_minus(a.median, b.median),
            p10=_minus(a.p10, b.p10),
            p90=_minus(a.p90, b.p90),
            parcels_affected=a.parcels_affected - b.parcels_affected,
            newly_feasible=a.newly_feasible - b.newly_feasible,
            note=None,
        )
    return CountyDelta(
        scenario=key[0],
        county_fips=key[1],
        median=None,
        p10=None,
        p90=None,
        parcels_affected=None,
        newly_feasible=None,
        note=note,
    )


@router.get("/projects/{project_id}/runs/{run_id}/diff")
def diff_runs(project_id: str, run_id: str, against: str, s: SettingsDep) -> RunDiff:
    """Compare this run with another run of the same project (this minus against)."""
    project, folder, m = _project_run(s, project_id, run_id)
    other_folder = run_dir(s, project, against)
    o = read_manifest(other_folder)
    both = [sc for sc in m.scenarios if sc in o.scenarios]
    mine = {r.scenario: r for r in _results(folder, "state.json", _STATE)}
    theirs = {r.scenario: r for r in _results(other_folder, "state.json", _STATE)}
    none = ScenarioDelta(scenario="", median=None, p10=None, p90=None)
    scenarios = [
        ScenarioDelta(
            scenario=sc,
            median=_minus(mine[sc].median, theirs[sc].median),
            p10=_minus(mine[sc].p10, theirs[sc].p10),
            p90=_minus(mine[sc].p90, theirs[sc].p90),
        )
        if sc in mine and sc in theirs
        else none.model_copy(update={"scenario": sc})
        for sc in both
    ]
    wanted = set(both)
    a_rows = {
        (r.scenario, r.county_fips): r
        for r in _results(folder, "counties.json", _COUNTIES)
        if r.scenario in wanted
    }
    b_rows = {
        (r.scenario, r.county_fips): r
        for r in _results(other_folder, "counties.json", _COUNTIES)
        if r.scenario in wanted
    }
    order = {sc: i for i, sc in enumerate(both)}
    keys = sorted(set(a_rows) | set(b_rows), key=lambda k: (order[k[0]], k[1]))
    return RunDiff(
        run_id=run_id,
        against=against,
        manifest_changes=manifest_changes(m, o),
        scenarios=scenarios,
        counties=[_county_delta(k, a_rows.get(k), b_rows.get(k)) for k in keys],
        only_in_run=[sc for sc in m.scenarios if sc not in o.scenarios],
        only_in_against=[sc for sc in o.scenarios if sc not in m.scenarios],
    )


def _set_status(
    s: Settings, project_id: str, run_id: str, change: Callable[[Project, Path], None]
) -> RunSummary:
    store.project_dir(s, project_id)
    with store.project_lock(project_id):
        project = store.read_project(s, project_id)
        folder = run_dir(s, project, run_id)
        m = read_manifest(folder)
        change(project, folder)
        store.save_project(s, project)
    return _summary(project, m, current_snapshots(s), assumption_facts(s))


@router.post("/projects/{project_id}/runs/{run_id}/publish")
def publish_run(project_id: str, run_id: str, s: SettingsDep) -> RunSummary:
    """Publish a complete run; the project's previous published run is unpublished."""

    def publish(project: Project, folder: Path) -> None:
        if run_id in project.archived_run_ids:
            raise Refusal(409, "run_archived", "An archived run cannot be published.")
        missing = [n for n in RESULT_FILES if not (folder / n).is_file()]
        if missing:
            raise Refusal(
                409, "run_incomplete", "This run is missing result files.", missing
            )
        project.published_run_id = run_id

    return _set_status(s, project_id, run_id, publish)


@router.post("/projects/{project_id}/runs/{run_id}/archive")
def archive_run(project_id: str, run_id: str, s: SettingsDep) -> RunSummary:
    """Archive a run; archiving the published run clears the published run."""

    def archive(project: Project, _: Path) -> None:
        if run_id not in project.archived_run_ids:
            project.archived_run_ids.append(run_id)
        if project.published_run_id == run_id:
            project.published_run_id = None

    return _set_status(s, project_id, run_id, archive)


# Parcel search and the parcel inspector (WP6).

Q_MIN, Q_MAX, LIMIT_MAX = 2, 100, 50
BAD_QUERY = "The search text must be 2 to 100 characters."
NEIGHBOR_M = 30.0
NEIGHBORS_MAX = 60
VERTICES_MAX = 500
SVG_MAX = 200_000
TREES_MAX = 2
TITLE_MAX = 200
SUMMARY_PROMPT_VERSION = "summary-v1"
RECORDING_MAX = 64 * 1024
SUMMARY_TEXT_MAX = 4000
NOT_AVAILABLE = "summary not available: "
NO_MODEL_SUMMARY = NOT_AVAILABLE + "no model configured"
DROPPED = (
    "The model-written summary was removed because it stated a number that is not "
    "in the engine output."
)
NOT_COMPUTED = "not computed"
OUT_OF_RANGE = "engine values out of range"
ASSUMPTIONS_CHANGED = (
    "the run's assumption set changed or cannot be read, so its draws cannot be rebuilt"
)
# Test-only urllib handlers for the summary call (a loopback stub); empty in use.
SUMMARY_HANDLERS: tuple[urllib.request.BaseHandler, ...] = ()
SUMMARY_SYSTEM = (
    "You write a short plain-language summary of one parcel's results from a housing "
    "policy engine, for a reader who is not an analyst. Use only the JSON you are "
    "given. Write every number with digits, exactly as it appears in the JSON: never "
    "round, convert to a percent, add up, or write a number as a word, and state no "
    "other number. Answer with one JSON object of the form "
    '{"summary": "<at most four sentences>"}.'
)
SUMMARY_FORMAT: dict[str, object] = {
    "type": "json_schema",
    "json_schema": {
        "name": "bill2parcel_parcel_summary",
        "schema": {
            "type": "object",
            "properties": {"summary": {"type": "string"}},
            "required": ["summary"],
            "additionalProperties": False,
        },
    },
}
_ID_LIKE = re.compile(r"^\S*\d\S*$")
log = logging.getLogger(__name__)


class ParcelHit(BaseModel):
    """One parcel found by a search."""

    parcel_id: str
    co_no: int
    county_fips: str
    address: str | None
    city: str | None
    zip: str | None


class NotComputed(BaseModel):
    """An option the engine did not compute for the parcel, with its reason."""

    option: str
    reason: str


class Summary(BaseModel):
    """The model-written summary, or why there is none."""

    text: str | None
    model_written: bool = True
    status: Literal["ok", "off", "not_available", "dropped"]
    reason: str | None


class ParcelPayload(BaseModel):
    """What the parcel inspector shows: engine results, a sketch and a summary."""

    parcel_id: str
    co_no: int
    county_fips: str
    address: str | None
    scenario: str
    results: list[ParcelResult]
    not_computed: list[NotComputed]
    svg: str
    summary: Summary | None
    label: str


def _parcel_cursor(s: Settings) -> duckdb.DuckDBPyConnection:
    try:
        return store.store_cursor(s)
    except (OSError, duckdb.Error):
        raise Refusal(
            409, "no_store", "The parcel store is not built yet; refresh a layer first."
        ) from None


def _has_view(con: duckdb.DuckDBPyConnection, name: str) -> bool:
    sql = "SELECT 1 FROM duckdb_views() WHERE view_name = ? AND NOT internal"
    return con.execute(sql, [name]).fetchone() is not None


def _like(text: str) -> str:
    """Escape LIKE wildcards so %, _ and the escape character match literally."""
    return text.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


def _hit(row: tuple[object, ...]) -> ParcelHit:
    parcel_id, co_no, address, city, zip_code = row
    county = int(cast(int, co_no))
    return ParcelHit(
        parcel_id=str(parcel_id),
        co_no=county,
        county_fips=COUNTY_FIPS.get(county, ""),
        address=None if address is None else str(address),
        city=None if city is None else str(city),
        zip=None if zip_code is None else str(zip_code),
    )


def search_parcels(
    con: duckdb.DuckDBPyConnection, q: str, counties: Sequence[int], limit: int
) -> list[ParcelHit]:
    """Find parcels of the counties by id (exact, then prefix) or by address.

    Every value is a bound parameter; LIKE wildcards in q are escaped. Text with a
    digit and no space is tried as a parcel id first, then as an address.
    """
    numbers = [int(c) for c in counties]
    if not numbers:
        return []
    marks = ", ".join(["?"] * len(numbers))
    attributes = _has_view(con, "parcel_attributes")
    rows: list[tuple[object, ...]] = []
    if _ID_LIKE.match(q):
        join = (
            "LEFT JOIN parcel_attributes AS a "
            "ON a.co_no = p.co_no AND a.parcel_id = p.parcel_id"
            if attributes
            else ""
        )
        fields = (
            "a.phy_addr1, a.phy_city, a.phy_zipcd" if attributes else "NULL, NULL, NULL"
        )
        sql = (
            f"SELECT p.parcel_id, p.co_no, {fields} FROM ("  # noqa: S608 (fixed text)
            f"SELECT parcel_id, co_no FROM parcel_polygons WHERE co_no IN ({marks}) "
            "AND parcel_id LIKE ? ESCAPE '\\' "
            "ORDER BY parcel_id <> ?, length(parcel_id), parcel_id, co_no LIMIT ?"
            f") AS p {join} "
            "ORDER BY p.parcel_id <> ?, length(p.parcel_id), p.parcel_id, p.co_no"
        )
        rows = con.execute(sql, [*numbers, _like(q) + "%", q, limit, q]).fetchall()
    if not rows and attributes:
        # Only "?" marks and fixed names are joined into the text; values are bound.
        sql = (
            "SELECT a.parcel_id, a.co_no, a.phy_addr1, a.phy_city, a.phy_zipcd "  # noqa: S608
            f"FROM parcel_attributes AS a WHERE a.co_no IN ({marks}) "
            "AND a.phy_addr1 ILIKE ? ESCAPE '\\' AND EXISTS (SELECT 1 FROM "
            "parcel_polygons AS p "
            "WHERE p.co_no = a.co_no AND p.parcel_id = a.parcel_id) "
            "ORDER BY NOT starts_with(lower(a.phy_addr1), lower(?)), a.phy_addr1, "
            "a.parcel_id LIMIT ?"
        )
        rows = con.execute(sql, [*numbers, f"%{_like(q)}%", q, limit]).fetchall()
    seen: set[tuple[object, object]] = set()
    hits = []
    for row in rows:
        if (row[0], row[1]) not in seen:
            seen.add((row[0], row[1]))
            hits.append(_hit(row))
    return hits


@router.get("/projects/{project_id}/runs/{run_id}/parcels")
def find_parcels(
    project_id: str,
    run_id: str,
    q: str,
    s: SettingsDep,
    limit: Annotated[int, Query(ge=1, le=LIMIT_MAX)] = 20,
) -> list[ParcelHit]:
    """Search the run's counties by parcel id or address (2 to 100 characters)."""
    _, _, m = _project_run(s, project_id, run_id)
    text = q.strip()
    if not Q_MIN <= len(text) <= Q_MAX:
        raise Refusal(400, "bad_request", BAD_QUERY)
    cur = _parcel_cursor(s)
    try:
        return search_parcels(cur, text, m.counties, limit)
    finally:
        cur.close()


# The SVG sketch: one STRtree per county, at most TREES_MAX, keyed by the store.


@dataclass(frozen=True)
class CountyTree:
    """A county's parcel shapes, their ids and the STRtree over them."""

    tree: Any
    geoms: Any
    index: dict[str, int]


_TREES: OrderedDict[tuple[int, str, int, int], CountyTree] = OrderedDict()
_TREE_LOCK = threading.Lock()


def _county_tree(
    s: Settings, con: duckdb.DuckDBPyConnection, county: int
) -> CountyTree:
    data = s.data_dir.resolve()
    key = (store.store_generation, str(data), (data / STORE).stat().st_mtime_ns, county)
    with _TREE_LOCK:
        hit = _TREES.get(key)
        if hit is not None:
            _TREES.move_to_end(key)
            return hit
        for old in [k for k in _TREES if k[1] == key[1] and k[:3] != key[:3]]:
            del _TREES[old]  # an older store of this data folder
        table = con.execute(
            "SELECT parcel_id, geometry FROM parcel_polygons "
            "WHERE co_no = ? AND geometry IS NOT NULL",
            [county],
        ).to_arrow_table()
        geoms = shapely.from_wkb(
            table["geometry"].to_numpy(zero_copy_only=False), on_invalid="ignore"
        )
        index: dict[str, int] = {}
        for i, parcel_id in enumerate(table["parcel_id"].to_pylist()):
            index.setdefault(str(parcel_id), i)
        found = CountyTree(tree=shapely.STRtree(geoms), geoms=geoms, index=index)
        _TREES[key] = found
        while len(_TREES) > TREES_MAX:
            _TREES.popitem(last=False)
        return found


def _simplified(geom: Any) -> Any:
    """Return geom with at most VERTICES_MAX vertices (else its envelope)."""
    if shapely.get_num_coordinates(geom) <= VERTICES_MAX:
        return geom
    x0, y0, x1, y1 = geom.bounds
    tolerance = max(x1 - x0, y1 - y0, 1e-9) / 1000
    for _ in range(30):
        small = shapely.simplify(geom, tolerance, preserve_topology=False)
        if not small.is_empty and shapely.get_num_coordinates(small) <= VERTICES_MAX:
            return small
        tolerance *= 2
    return shapely.envelope(geom)


def _path_d(geom: Any, x0: float, y1: float) -> str:
    """Rings as "M x y L x y ... Z", translated to the bounds with y flipped.

    Coordinates are formatted with a fixed number format; a ring with a non-finite
    coordinate is left out, so only digits, dots and minus signs are written.
    """
    parts = []
    for ring in shapely.get_rings(shapely.get_parts(geom)):
        xy = shapely.get_coordinates(ring)
        if len(xy) < 2 or not np.isfinite(xy).all():
            continue
        points = [f"{x - x0:.2f} {y1 - y:.2f}" for x, y in xy.tolist()]
        parts.append("M " + " L ".join(points) + " Z")
    return " ".join(parts)


_XML_BAD = re.compile(r"[^\t\n\r\x20-\ud7ff\ue000-\ufffd\U00010000-\U0010ffff]")


def _title(parcel_id: str) -> str:
    return html.escape(
        _XML_BAD.sub("\N{REPLACEMENT CHARACTER}", parcel_id[:TITLE_MAX]), quote=True
    )


def _svg(
    parcel_id: str, shapes: list[tuple[str, Any]], bounds: tuple[float, ...]
) -> str:
    x0, y0, x1, y1 = bounds
    pad = max(x1 - x0, y1 - y0, 1.0) * 0.05
    x0, y0, x1, y1 = x0 - pad, y0 - pad, x1 + pad, y1 + pad
    stroke = f"{max(x1 - x0, y1 - y0) / 250:.3f}"
    head = (
        '<svg xmlns="http://www.w3.org/2000/svg" '
        f'viewBox="0 0 {x1 - x0:.2f} {y1 - y0:.2f}" '
        'preserveAspectRatio="xMidYMid meet" role="img">'
        f"<title>{_title(parcel_id)}</title>"
    )
    style = {
        "neighbor": f'fill="none" stroke="currentColor" stroke-width="{stroke}"',
        "parcel": (
            f'fill="currentColor" stroke="currentColor" stroke-width="{stroke}" '
            'fill-rule="evenodd"'
        ),
    }
    # shapes[0] is the parcel, drawn last (on top) and always kept; neighbors are
    # nearest first and kept while the whole document stays within SVG_MAX bytes.
    paths = []
    size = len(head) + len("</svg>")
    for kind, geom in shapes:
        d = _path_d(geom, x0, y1)
        element = f'<path class="{kind}" d="{d}" {style[kind]}/>'
        if d and size + len(element) <= SVG_MAX:
            paths.append(element)
            size += len(element)
    return head + "".join(paths[1:] + paths[:1]) + "</svg>"


def parcel_svg(
    s: Settings, con: duckdb.DuckDBPyConnection, county: int, parcel_id: str
) -> str:
    """Return an SVG sketch of the parcel and its neighbors within 30 m (at most 60),
    built from numbers only; the parcel id is the only text, XML-escaped in <title>."""
    t = _county_tree(s, con, county)
    i = t.index.get(parcel_id)
    if i is None or t.geoms[i] is None or t.geoms[i].is_empty:
        return _svg(parcel_id, [], (0.0, 0.0, 1.0, 1.0))
    target = t.geoms[i]
    near = t.tree.query(target, predicate="dwithin", distance=NEIGHBOR_M)
    near = near[near != i]
    if near.size:
        order = np.argsort(shapely.distance(t.geoms[near], target), kind="stable")
        near = near[order][:NEIGHBORS_MAX]
    shapes = [("parcel", _simplified(target))]
    shapes += [("neighbor", _simplified(g)) for g in t.geoms[near] if g is not None]
    bounds = tuple(shapely.total_bounds([g for _, g in shapes]).tolist())
    if not all(math.isfinite(b) for b in bounds):
        return _svg(parcel_id, [], (0.0, 0.0, 1.0, 1.0))
    return _svg(parcel_id, shapes, bounds)


# Results: options.parquet rows of the parcel and p_profit from the run's own draws.

_OPTION_COLUMNS = (
    "option",
    "computed",
    "reason",
    "allowed_today",
    "allowed_under_bill",
    "feasible_today",
    "feasible_under_bill",
    "breakeven_cost_multiplier",
    "breakeven_rent_multiplier",
    "causing_rules",
)


def _det_counties(path: Path) -> tuple[int, ...]:
    return tuple(int(c) for c in json.loads(path.read_bytes())["counties"])


def options_path(folder: Path, scenario: str, county: int) -> Path | None:
    """Find <run>/deterministic/<det run>/<scenario>/options.parquet for a county by
    reading each deterministic run.json (never from the manifest output keys)."""
    for run_json in sorted((folder / DETERMINISTIC).glob("*/run.json")):
        try:
            counties = _cached("det", run_json, _det_counties)
        except (OSError, ValueError, KeyError, TypeError):
            continue
        if county in counties:
            path = run_json.parent / scenario / "options.parquet"
            if path.resolve().parent.parent == run_json.parent.resolve():
                return path
    return None


def _option_rows(
    con: duckdb.DuckDBPyConnection, path: Path, county: int, parcel_id: str
) -> list[dict[str, Any]]:
    sql = (
        f"SELECT {', '.join(_OPTION_COLUMNS)} FROM read_parquet(?) "  # noqa: S608
        "WHERE co_no = ? AND parcel_id = ?"
    )
    try:
        rows = con.execute(sql, [str(path), county, parcel_id]).fetchall()
    except duckdb.Error:
        raise Refusal(
            409, "run_unreadable", "The run's options file is missing or damaged."
        ) from None
    order = {o: i for i, o in enumerate(RUN_OPTIONS)}
    out = [dict(zip(_OPTION_COLUMNS, row, strict=True)) for row in rows]
    return sorted(out, key=lambda r: order.get(str(r["option"]), len(order)))


def _rule_list(value: object) -> list[str]:
    return [r for r in str(value or "").split(", ") if r]


def split_rows(
    rows: Sequence[Mapping[str, Any]], shares: Sequence[float]
) -> tuple[list[ParcelResult], list[NotComputed]]:
    """Computed rows become ParcelResult; rows not computed, or whose values the
    model refuses, go to not_computed with their reason."""
    results: list[ParcelResult] = []
    missing: list[NotComputed] = []
    for row, share in zip(rows, shares, strict=True):
        option = str(row["option"])
        if not row["computed"]:
            reason = str(row["reason"] or "").strip() or NOT_COMPUTED
            missing.append(NotComputed(option=option, reason=reason))
            continue
        try:
            results.append(
                ParcelResult(
                    parcel_id=str(row["parcel_id"]),
                    option=cast(Any, option),
                    allowed_today=row["allowed_today"],
                    allowed_under_bill=row["allowed_under_bill"],
                    feasible_today=row["feasible_today"],
                    feasible_under_bill=row["feasible_under_bill"],
                    p_profit=float(share),
                    breakeven_rent_multiplier=row["breakeven_rent_multiplier"],
                    breakeven_cost_multiplier=row["breakeven_cost_multiplier"],
                    causing_rules=_rule_list(row["causing_rules"]),
                )
            )
        except ValidationError:
            log.warning(
                "parcel %r option %s: %s", row["parcel_id"], option, OUT_OF_RANGE
            )
            missing.append(NotComputed(option=option, reason=OUT_OF_RANGE))
    return results, missing


def _assumption_set(path: Path) -> tuple[AssumptionSet, str]:
    aset = load_assumptions(path)
    return aset, assumptions_hash(aset)


_FRAMES: OrderedDict[tuple[str, int, int], DrawFrame] = OrderedDict()
_FRAME_LOCK = threading.Lock()


def run_frame(s: Settings, m: RunManifest) -> DrawFrame | None:
    """The run's own draws (its assumption set, draws and seed), or None when the
    settings' assumption set is no longer the one the run used."""
    try:
        aset, digest = _cached("aset", s.assumptions, _assumption_set)
    except (OSError, ValueError):
        return None
    if digest != m.assumptions.hash:
        return None
    key = (digest, m.draws, m.seed)
    with _FRAME_LOCK:
        frame = _FRAMES.get(key)
        if frame is None:
            try:
                frame = draw_frame(aset, m.draws, m.seed)
            except ValueError:
                return None
            _FRAMES[key] = frame
            while len(_FRAMES) > 8:
                _FRAMES.popitem(last=False)
        return frame


def parcel_results(
    s: Settings, m: RunManifest, rows: list[dict[str, Any]], parcel_id: str
) -> tuple[list[ParcelResult], list[NotComputed]]:
    """Results and not-computed options of one parcel's options rows."""
    for row in rows:
        row["parcel_id"] = parcel_id
    frame = run_frame(s, m)
    computed = [r for r in rows if r["computed"]]
    if frame is None and computed:
        missing = [
            NotComputed(option=str(r["option"]), reason=ASSUMPTIONS_CHANGED)
            for r in computed
        ]
        rest = [r for r in rows if not r["computed"]]
        _, others = split_rows(rest, [math.nan] * len(rest))
        return [], missing + others
    shares = [math.nan] * len(rows)
    if computed and frame is not None:
        bc = [float(r["breakeven_cost_multiplier"] or math.nan) for r in computed]
        br = [float(r["breakeven_rent_multiplier"] or math.nan) for r in computed]
        found = iter(p_profit(np.asarray(bc), np.asarray(br), frame).tolist())
        shares = [next(found) if r["computed"] else math.nan for r in rows]
    return split_rows(rows, shares)


# The summary: engine fields only, a deadline, a number check and a cache.

_ONES = (
    "zero", "one", "two", "three", "four", "five", "six", "seven", "eight", "nine",
    "ten", "eleven", "twelve", "thirteen", "fourteen", "fifteen", "sixteen",
    "seventeen", "eighteen", "nineteen", "twenty",
)  # fmt: skip
_TENS = ("thirty", "forty", "fifty", "sixty", "seventy", "eighty", "ninety")
_WORDS: dict[str, str] = {w: str(n) for n, w in enumerate(_ONES)}
_WORDS |= {w: str(10 * n) for n, w in enumerate(_TENS, 3)}
_WORDS |= {
    "hundred": "100",
    "thousand": "1000",
    "million": "1000000",
    "billion": "1000000000",
    "dozen": "12",
    "half": "0.5",
    "quarter": "0.25",
}
_NUMBER = re.compile(r"\d+(?:,\d{3})*(?:\.\d+)?(?:[eE][-+]?\d+)?")
_WORD = re.compile(r"[a-z]+")


def _ascii_digits(text: str) -> str:
    text = unicodedata.normalize("NFKC", text)
    return "".join(
        str(unicodedata.decimal(c)) if not c.isascii() and c.isdecimal() else c
        for c in text
    )


def _normal(token: str) -> str:
    try:
        number = Decimal(token.replace(",", ""))
    except InvalidOperation:
        return token
    if not number.is_finite() or abs(number.adjusted()) > 40:
        return token
    return format(number.normalize(), "f")


def numbers_in(text: str) -> set[str]:
    """Every number in text, normalized: any script's digits read as ASCII, thousands
    separators dropped, trailing zeros removed, and number words read as numbers."""
    plain = _ascii_digits(text)
    found = {_normal(t) for t in _NUMBER.findall(plain)}
    found |= {_WORDS[w] for w in _WORD.findall(plain.lower()) if w in _WORDS}
    return found


def engine_fields(payload: ParcelPayload) -> dict[str, Any]:
    """The payload fields the engine computed: no svg, label, address or summary."""
    return {
        "parcel_id": payload.parcel_id,
        "co_no": payload.co_no,
        "county_fips": payload.county_fips,
        "scenario": payload.scenario,
        "results": [r.model_dump(mode="json") for r in payload.results],
        "not_computed": [n.model_dump(mode="json") for n in payload.not_computed],
    }


def summary_request(payload: ParcelPayload) -> ChatRequest:
    """The summary question: the system prompt and the engine fields as JSON."""
    user = json.dumps(
        engine_fields(payload),
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=False,
    )
    key = hashlib.sha256(f"{SUMMARY_PROMPT_VERSION}\n{user}".encode()).hexdigest()
    return ChatRequest(
        key=key,
        prompt_version=SUMMARY_PROMPT_VERSION,
        system=SUMMARY_SYSTEM,
        user=user,
        clause_id="summary",
        clause_sha256=key,
        response_format=SUMMARY_FORMAT,
    )


class NoRecording(ProviderError):
    """No summary recording exists for this parcel and scenario."""


def recording_name(co_no: int, parcel_id: str, scenario: str) -> str:
    """The file name of a summary recording: sha256 of "co_no/parcel_id/scenario"."""
    key = f"{co_no}/{parcel_id}/{scenario}".encode()
    return hashlib.sha256(key).hexdigest() + ".json"


def _read_small(path: Path, limit: int) -> bytes:
    """Read a regular file of at most limit bytes without following a symlink."""
    fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW)
    with os.fdopen(fd, "rb") as handle:
        if not stat.S_ISREG(os.fstat(handle.fileno()).st_mode):
            raise OSError("not a regular file")
        data = handle.read(limit + 1)
    if len(data) > limit:
        raise OSError("file too large")
    return data


def replay_summaries(folder: Path) -> Ask:
    """Replay hand-made summary recordings, found by co_no, parcel id and scenario."""

    def ask(request: ChatRequest) -> dict[str, object]:
        try:
            sent = json.loads(request.user)
            key = (int(sent["co_no"]), str(sent["parcel_id"]), str(sent["scenario"]))
        except (ValueError, KeyError, TypeError):
            raise ProviderError("the summary request cannot be read") from None
        path = folder / recording_name(*key)
        if path.is_symlink():
            raise ProviderError("the summary recording is a symlink")
        if not path.exists():
            raise NoRecording("no summary recording")
        try:
            record = json.loads(_read_small(path, RECORDING_MAX))
        except (OSError, ValueError):
            raise ProviderError("the summary recording cannot be read") from None
        stored = (
            (record.get("co_no"), record.get("parcel_id"), record.get("scenario"))
            if isinstance(record, dict)
            else None
        )
        answer = record.get("answer") if isinstance(record, dict) else None
        if (
            stored != key
            or not isinstance(answer, dict)
            or not record.get("produced_by")
        ):
            raise ProviderError("the summary recording does not match this parcel")
        return dict(answer)

    return ask


def _refusing(reason: str) -> Ask:
    def ask(request: ChatRequest) -> dict[str, object]:
        raise ProviderError(reason)

    return ask


def summary_ask(s: Settings) -> Ask | None:
    """NaviGator when the model is configured, else the summary recordings, or None."""
    try:
        config = load_config(env_file=s.env_file)
    except ProviderError as exc:
        if not str(exc).startswith("provider not configured"):
            return _refusing("the NaviGator model settings cannot be used")
        folder = s.summary_recordings_dir
        return replay_summaries(folder) if folder.is_dir() else None
    register_secret(config.api_key.get_secret_value())
    return navigator_provider(
        config, timeout_s=s.summary_timeout_s, handlers=SUMMARY_HANDLERS
    )


_CALLS: queue.SimpleQueue[tuple[Future[dict[str, object]], Ask, ChatRequest]] = (
    queue.SimpleQueue()
)
_POOL_LOCK = threading.Lock()
_POOL: list[threading.Thread] = []


def _call_worker() -> None:
    while True:
        future, ask, request = _CALLS.get()
        if not future.set_running_or_notify_cancel():
            continue
        try:
            future.set_result(ask(request))
        except BaseException as exc:  # handed to the waiting request
            future.set_exception(exc)


def ask_with_deadline(
    ask: Ask, request: ChatRequest, timeout_s: float
) -> dict[str, object]:
    """Ask on one of two daemon threads and wait at most timeout_s in total.

    The provider's own timeout bounds each socket step, not the whole call; past
    the deadline the call is left to finish on its thread and its answer is dropped.
    """
    with _POOL_LOCK:
        while len(_POOL) < 2:
            thread = threading.Thread(
                target=_call_worker, name="b2p-summary", daemon=True
            )
            thread.start()
            _POOL.append(thread)
    future: Future[dict[str, object]] = Future()
    _CALLS.put((future, ask, request))
    try:
        return future.result(timeout=timeout_s)
    except TimeoutError:
        future.cancel()
        raise ProviderError("summary timed out") from None


def _not_available(reason: str) -> Summary:
    return Summary(text=None, status="not_available", reason=reason)


def _summarize(request: ChatRequest, ask: Ask, timeout_s: float) -> Summary:
    try:
        answer = ask_with_deadline(ask, request, timeout_s)
    except NoRecording:
        return _not_available(NO_MODEL_SUMMARY)
    except (ProviderError, AnswerError) as exc:
        return _not_available(NOT_AVAILABLE + str(exc))
    except Exception as exc:  # any other failure of the call is not a failed request
        log.warning("summary call failed (%s)", type(exc).__name__)
        return _not_available(NOT_AVAILABLE + "the model call failed")
    text = answer.get("summary")
    if not isinstance(text, str) or not text.strip():
        return _not_available(NOT_AVAILABLE + "the model answer held no summary")
    text = " ".join(text.split())
    if len(text) > SUMMARY_TEXT_MAX:
        return _not_available(NOT_AVAILABLE + "the model answer was too long")
    if numbers_in(text) - numbers_in(request.user):
        return Summary(text=None, status="dropped", reason=DROPPED)
    return Summary(text=text, status="ok", reason=None)


def summarize(payload: ParcelPayload, ask: Ask, timeout_s: float) -> Summary:
    """Ask for the summary within timeout_s and drop it when it states a number that
    is not in engine_fields(payload); any failure is not_available with its reason."""
    return _summarize(summary_request(payload), ask, timeout_s)


def cached_summary(
    s: Settings,
    project_id: str,
    run_id: str,
    payload: ParcelPayload,
    ask: Ask | None,
) -> Summary:
    """The summary from the project's summaries/ cache, else asked and cached.

    The cache file name is the sha256 of run id, parcel id, scenario and request key,
    so no request text is ever part of a path. Only ok and dropped answers are kept.
    """
    request = summary_request(payload)
    key = json.dumps([run_id, payload.parcel_id, payload.scenario, request.key])
    folder = store.project_dir(s, project_id) / "summaries"
    path = folder / (hashlib.sha256(key.encode()).hexdigest() + ".json")
    try:
        return Summary.model_validate_json(_read_small(path, RECORDING_MAX))
    except (OSError, ValueError):
        pass
    if ask is None:
        return _not_available(NO_MODEL_SUMMARY)
    summary = _summarize(request, ask, s.summary_timeout_s)
    if summary.status in ("ok", "dropped"):
        try:
            folder.mkdir(exist_ok=True)
            store.write_json(path, summary)
        except OSError as exc:
            log.warning("summary cache not written (%s)", type(exc).__name__)
    return summary


def _no_parcel() -> Refusal:
    return Refusal(404, "no_parcel", "There is no such parcel in this run.")


def _address(con: duckdb.DuckDBPyConnection, county: int, parcel_id: str) -> str | None:
    if not _has_view(con, "parcel_attributes"):
        return None
    row = con.execute(
        "SELECT phy_addr1 FROM parcel_attributes WHERE co_no = ? AND parcel_id = ? "
        "LIMIT 1",
        [county, parcel_id],
    ).fetchone()
    return None if row is None or row[0] is None else str(row[0])


@router.get("/projects/{project_id}/runs/{run_id}/parcels/{co_no}/{parcel_id:path}")
def inspect_parcel(
    project_id: str,
    run_id: str,
    co_no: int,
    parcel_id: str,
    scenario: str,
    s: SettingsDep,
    summary: bool = True,
) -> ParcelPayload:
    """One parcel of the run: per option results, a sketch and a checked summary."""
    project, folder, m = _project_run(s, project_id, run_id)
    name = scenario_of(m, scenario)
    path = options_path(folder, name, co_no) if co_no in m.counties else None
    if path is None:
        raise _no_parcel()
    cur = _parcel_cursor(s)
    try:
        rows = _option_rows(cur, path, co_no, parcel_id)
        if not rows:
            raise _no_parcel()
        results, missing = parcel_results(s, m, rows, parcel_id)
        address = _address(cur, co_no, parcel_id)
        svg = parcel_svg(s, cur, co_no, parcel_id)
    finally:
        cur.close()
    payload = ParcelPayload(
        parcel_id=parcel_id,
        co_no=co_no,
        county_fips=COUNTY_FIPS.get(co_no, ""),
        address=address,
        scenario=name,
        results=results,
        not_computed=missing,
        svg=svg,
        summary=None,
        label=s.label,
    )
    if not summary or not project.settings.summary_enabled:
        found = Summary(text=None, status="off", reason=None)
    else:
        found = cached_summary(s, project_id, run_id, payload, summary_ask(s))
    return payload.model_copy(update={"summary": found})
