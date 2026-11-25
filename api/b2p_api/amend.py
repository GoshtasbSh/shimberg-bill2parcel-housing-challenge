"""This module is the affected-county amendment job of a finished run (06-DESIGN
D-3.1, B10b): one clause of the run's bill at one registered level re-runs only the
counties the bill's scope reaches, as a job. Session V25 WP3 made it.

GET .../runs/{run}/clauses lists the bill's clause levers (b2p.public.clause_levers)
with their levels, the run counties the bill's scope reaches (affected) and the ones
an amendment re-runs (counties): every run county when an affected one took a pooled
ADU alpha in the base run (b2p.public.amendment_counties, lead WP3 Q3).
POST .../runs/{run}/amendments takes a rule id and a level. A saved amendment is
read back (200). Otherwise a run job (the run lane, the user's quota) writes the
edited bill file (that one rule at the level, tagged edited) and runs it alone over
the re-run counties with the base run's seed,
draws and metric (common random numbers), into <run>/amendments/<rule>/<level>/,
with amendment.json recording what it is and figure.json its amended Figure (today,
bill and amended columns, amended tagged edited; b2p.public.amended_figure). GET
.../amendments lists the saved ones, GET .../amendments/figure reads one Figure.
After each 2.x run a "clauses" job (worker thread, no quota) pre-bakes every
non-default level of every clause lever the same way.
"""

from __future__ import annotations

import functools
import math
import threading
from pathlib import Path
from typing import Annotated

from b2p.public import (
    COUNTY_FIPS,
    AmendedFigure,
    RulesFile,
    RunManifest,
    affected_counties,
    amended_figure,
    amendment_counties,
    atomic_write,
    clause_levers,
    edited_rules,
    load_rules,
    place_counties_of,
    pooled_adu_counties,
    read_outcome_draws,
    resolve_input,
    rules_hash,
    serialize_draft,
)
from fastapi import APIRouter, Depends, Query
from fastapi.responses import Response
from pydantic import BaseModel, ConfigDict, Field

from b2p_api import store
from b2p_api.app import SAMPLE_LABEL, ApiError, Refusal, Settings, settings_of
from b2p_api.jobs import Job, JobCancelled, JobContext, RunnerDep
from b2p_api.review import committed_path
from b2p_api.runs import read_manifest, run_dir, simulate, submit_pins

router = APIRouter(
    responses={
        400: {"model": ApiError},
        404: {"model": ApiError},
        409: {"model": ApiError},
        422: {"model": ApiError},
    }
)
SettingsDep = Annotated[Settings, Depends(settings_of)]

AMEND_DIR = "amendments"
RECORD = "amendment.json"
FIGURE = "figure.json"
RULES_NAME = "rules.yaml"
SCHEMA = "b2p.amendment/1"
_FIPS_TO_NO = {fips: no for no, fips in COUNTY_FIPS.items()}
# Checker re-check (2026-11-22): the job making each amendment folder, so a second
# POST of a level whose job is queued or running answers that job (one writer).
_making: dict[Path, str] = {}
_making_lock = threading.Lock()


class ClauseLeverOut(BaseModel):
    """One clause lever of a run's bill: the rule, its own value and its levels."""

    rule_id: str
    field: str
    unit: str
    default: float
    levels: list[float]
    counties: list[int]  # re-run by an amendment
    affected: list[int]  # reached by the bill's scope


class AmendRequest(BaseModel):
    """One amendment: a clause lever's rule id and one of its levels."""

    model_config = ConfigDict(extra="forbid")

    rule_id: str = Field(max_length=64)
    level: float = Field(allow_inf_nan=False)


class Amendment(BaseModel):
    """A saved amendment of a run (amendment.json)."""

    schema_: str = Field(alias="schema")
    base_run_id: str
    base_run_hash: str
    rule_id: str
    level: float
    rules_hash: str
    counties: list[int]
    affected: list[int]
    run_id: str
    # RUNBOOK V25 (TL5, lead 2026-10-18): the data.lock the base run and the amendment
    # read, and the synthetic-store stamp, as every grid and cache entry carries them
    lock_sha: str | None
    synthetic: bool


def level_of(level: float) -> float:
    """The level as a float with -0.0 made 0.0 (checker B4): one folder per level."""
    return float(level) + 0.0


def amend_dir(folder: Path, rule_id: str, level: float) -> Path:
    return folder / AMEND_DIR / rule_id / f"{level_of(level)!r}"


def _lever_of(
    levers: list[ClauseLeverOut], rule_id: str, level: float
) -> tuple[ClauseLeverOut, float]:
    """The registered lever of rule_id and the normalised level; refuse 400
    no_clause_lever or not_a_level before anything reads an amendment folder."""
    lever = next((lv for lv in levers if lv.rule_id == rule_id), None)
    if lever is None:
        raise Refusal(
            400, "no_clause_lever", "The run's bill has no such clause lever.",
            [lv.rule_id for lv in levers],
        )  # fmt: skip
    if not math.isfinite(level) or float(level) not in lever.levels:
        raise Refusal(
            400, "not_a_level", "Only the registered levels of a clause can be run.",
            [repr(x) for x in lever.levels],
        )  # fmt: skip
    return lever, level_of(level)


def _bill(s: Settings, project: store.Project, folder: Path) -> RulesFile:
    """The run's bill file: the project's committed version whose hash the run's
    manifest records; 409 when the run used no committed bill of this project."""
    m = read_manifest(folder)
    hashes = {ref.hash for ref in m.rules}
    for record in project.rules_versions:
        if record.hash in hashes:
            return load_rules(committed_path(s, project, record.version))
    raise Refusal(409, "no_bill", "This run used no committed bill of the project.")


def _counties(
    rf: RulesFile, folder: Path, run_counties: list[int]
) -> tuple[list[int], list[int]]:
    """(re-run, affected): the run counties the bill's scope reaches, and the ones an
    amendment re-runs (every run county when an affected one pooled its ADU alpha).
    A municipality scope reads the run's place table (lead Q2, 2026-11-22), which
    only a 2.x run has (409 else)."""
    fips = [COUNTY_FIPS[c] for c in run_counties]
    try:
        places = (
            place_counties_of(folder) if rf.scope.applies_to == "municipality" else None
        )
        reached = affected_counties(rf, fips, places)
    except ValueError as exc:
        raise Refusal(409, "clause_scope_not_here", str(exc)) from None
    reran = amendment_counties(reached, fips, pooled_adu_counties(folder))
    return [_FIPS_TO_NO[f] for f in reran], [_FIPS_TO_NO[f] for f in reached]


def _levers(
    s: Settings, project_id: str, run_id: str
) -> tuple[Path, RulesFile, list[ClauseLeverOut]]:
    project = store.read_project(s, project_id)
    folder = run_dir(s, project, run_id)
    try:
        m = read_manifest(folder)
    except Exception:  # noqa: BLE001 (any unreadable manifest is one refusal)
        raise Refusal(
            409, "run_not_finished", "This run has no finished results to amend."
        ) from None
    rf = _bill(s, project, folder)
    counties, affected = _counties(rf, folder, list(m.counties))
    out = [
        ClauseLeverOut(
            rule_id=lv.rule_id, field=lv.field, unit=lv.unit, default=lv.default,
            levels=list(lv.levels), counties=counties, affected=affected,
        )
        for lv in clause_levers(rf)
    ]  # fmt: skip
    return folder, rf, out


def _saved(folder: Path, rule_id: str, level: float) -> Amendment | None:
    path = amend_dir(folder, rule_id, level) / RECORD
    try:
        return Amendment.model_validate_json(path.read_bytes())
    except (OSError, ValueError):
        return None


def _figure(folder: Path, rf: RulesFile, lever: ClauseLeverOut, a: Amendment) -> bytes:
    """The amended Figure of a saved amendment (b2p.public.amended_figure)."""
    m = read_manifest(folder)
    base = read_outcome_draws(folder)
    amended = read_outcome_draws(amend_dir(folder, a.rule_id, a.level) / a.run_id)
    if base is None or amended is None:
        raise Refusal(409, "no_draws", "The run has no per-draw outcomes to amend.")
    try:
        fig = amended_figure(
            base, amended, scenario=rf.id, rule_id=a.rule_id, field=lever.field,
            level=a.level, default=lever.default, rules_hash=a.rules_hash,
            affected=[COUNTY_FIPS[c] for c in a.affected],
            reran=[COUNTY_FIPS[c] for c in a.counties], base_run_id=folder.name,
            base_run_hash=a.base_run_hash, horizon_years=m.horizon_years,
            lock_sha=a.lock_sha, synthetic=a.synthetic,
        )  # fmt: skip
    except ValueError as exc:
        raise Refusal(409, "amendment_unpaired", str(exc)) from None
    return fig.model_dump_json(by_alias=True).encode("utf-8")


def _base_assumptions(s: Settings, m: RunManifest) -> Path:
    """The assumption set file the base run read (its one "assumptions" input),
    else the server's set for a manifest that names none."""
    named = [i for i in m.inputs if i.role == "assumptions"]
    if len(named) != 1:
        return s.assumptions
    return resolve_input(named[0].path, s.data_dir)


def run_amendment(
    ctx: JobContext,
    s: Settings,
    folder: Path,
    rf: RulesFile,
    lever: ClauseLeverOut,
    level: float,
) -> Amendment:
    """Write the edited bill and run it alone over the lever's re-run counties with
    the base run's seed, draws and metric; save the amendment record, then its
    amended Figure; return the record."""
    rule_id, counties = lever.rule_id, lever.counties
    done = _saved(folder, rule_id, level)
    if done is not None:
        if not (amend_dir(folder, rule_id, level) / FIGURE).is_file():
            path = amend_dir(folder, rule_id, level) / FIGURE
            atomic_write(path, _figure(folder, rf, lever, done))
        return done
    m = read_manifest(folder)
    edited = edited_rules(rf, rule_id, level)
    dest = amend_dir(folder, rule_id, level)
    dest.mkdir(parents=True, exist_ok=True)
    atomic_write(dest / RULES_NAME, serialize_draft(edited).encode("utf-8"))
    amended_id = simulate(
        ctx,
        s,
        {
            "counties": counties,
            "scenarios": [str(dest / RULES_NAME)],
            "out": str(dest),
            "draws": m.draws,
            "seed": m.seed,
            "metric": m.outcome_metric,
            "data": str(s.data_dir),
            # Lead walk 2026-11-25: the base run's own assumption set file, not the
            # server's (a 2.x run re-run on 1.x shares no draws with its base run).
            "assumptions": str(_base_assumptions(s, m)),
            "nonce": ctx.job_id,
            # Lead walk 2026-11-25: the base run's own fitted files ({fips: sha}, None
            # for a 1.x run), else every 2.x amendment is refused for a missing file.
            "fitted": {str(i.key): i.sha256 for i in m.inputs if i.role == "fitted"}
            or None,
        },
    )
    lock = read_manifest(dest / amended_id).lock_sha
    if lock != m.lock_sha:
        raise Refusal(
            409, "amendment_lock_differs",
            "The amendment read another data.lock than the base run, so the two do "
            "not pair draw by draw.", [str(m.lock_sha), str(lock)],
        )  # fmt: skip
    record = Amendment.model_validate(
        {
            "schema": SCHEMA,
            "base_run_id": folder.name,
            "base_run_hash": m.run_hash,
            "rule_id": rule_id,
            "level": level_of(level),
            "rules_hash": rules_hash(edited),
            "counties": counties,
            "affected": lever.affected,
            "run_id": amended_id,
            "lock_sha": m.lock_sha,
            "synthetic": s.label == SAMPLE_LABEL,
        }
    )
    # the Figure first: a saved record means a whole amendment (a crash between the
    # two leaves no record, so the level is made again)
    atomic_write(dest / FIGURE, _figure(folder, rf, lever, record))
    atomic_write(dest / RECORD, record.model_dump_json(by_alias=True).encode("utf-8"))
    return record


def _amend_work(
    ctx: JobContext,
    s: Settings,
    folder: Path,
    rf: RulesFile,
    lever: ClauseLeverOut,
    level: float,
) -> dict[str, str]:
    record = run_amendment(ctx, s, folder, rf, lever, level)
    return {
        "run_id": folder.name,
        "rule_id": lever.rule_id,
        "level": repr(float(level)),
        "amendment_run_id": record.run_id,
        "counties": ",".join(str(c) for c in record.counties),
    }


def clauses_work(
    ctx: JobContext, s: Settings, project_id: str, folder: Path
) -> dict[str, str]:
    """The "clauses" pre-bake job of a run: every non-default level of every clause
    lever, one amendment run after another; a saved one is kept. A cancel stops it
    before the next level (and kills a running level's child, whose folder holds no
    amendment.json, so a later job makes that level again)."""
    _, rf, levers = _levers(s, project_id, folder.name)
    made = kept = 0
    for lever in levers:
        for level in lever.levels:
            if level == lever.default:
                continue
            if _saved(folder, lever.rule_id, level) is not None:
                kept += 1
                continue
            if ctx.cancelled:
                raise JobCancelled
            run_amendment(ctx, s, folder, rf, lever, level)
            made += 1
    return {"run_id": folder.name, "made": str(made), "kept": str(kept)}


@router.get("/projects/{project_id}/runs/{run_id}/clauses")
def list_clauses(project_id: str, run_id: str, s: SettingsDep) -> list[ClauseLeverOut]:
    """The clause levers of a finished run's bill, with levels and affected counties."""
    return _levers(s, project_id, run_id)[2]


@router.get("/projects/{project_id}/runs/{run_id}/amendments")
def list_amendments(project_id: str, run_id: str, s: SettingsDep) -> list[Amendment]:
    """The saved amendments of a finished run, by rule id then level."""
    folder = run_dir(s, store.read_project(s, project_id), run_id)
    out = []
    for path in sorted((folder / AMEND_DIR).glob(f"*/*/{RECORD}")):
        try:
            out.append(Amendment.model_validate_json(path.read_bytes()))
        except (OSError, ValueError):
            continue  # an unfinished or damaged amendment folder
    return sorted(out, key=lambda a: (a.rule_id, a.level))


@router.get("/projects/{project_id}/runs/{run_id}/amendments/figure")
def amendment_figure(
    project_id: str,
    run_id: str,
    s: SettingsDep,
    rule_id: Annotated[str, Query(max_length=64)],
    level: Annotated[float, Query(allow_inf_nan=False)],
) -> AmendedFigure:
    """The amended Figure of a saved amendment: 400 for an unknown clause or level
    (checked before any folder is read), 404 no_amendment when none is saved."""
    folder, rf, levers = _levers(s, project_id, run_id)
    lever, level = _lever_of(levers, rule_id, level)
    saved = _saved(folder, rule_id, level)
    if saved is None:
        raise Refusal(404, "no_amendment", "No saved amendment of this clause level.")
    path = amend_dir(folder, rule_id, level) / FIGURE
    try:
        body = path.read_bytes()
    except OSError:
        body = _figure(folder, rf, lever, saved)
        atomic_write(path, body)
    return AmendedFigure.model_validate_json(body)


@router.post(
    "/projects/{project_id}/runs/{run_id}/amendments",
    responses={202: {"model": Job}},
)
def amend(
    project_id: str, run_id: str, body: AmendRequest, s: SettingsDep, runner: RunnerDep
) -> Response:
    """Answer one amendment: a saved one (200), else 202 with the run job making it.
    An unknown clause or level is refused 400 before any job is queued."""
    folder, rf, levers = _levers(s, project_id, run_id)
    lever, level = _lever_of(levers, body.rule_id, body.level)
    saved = _saved(folder, body.rule_id, level)
    if saved is not None:
        return Response(
            content=saved.model_dump_json(by_alias=True), media_type="application/json"
        )
    work = functools.partial(
        _amend_work, s=s, folder=folder, rf=rf, lever=lever, level=level
    )
    dest = amend_dir(folder, body.rule_id, level)
    with _making_lock:
        known = _making.get(dest)
        if known is not None:
            try:
                running = runner.get(known)
            except Refusal:  # pruned: no such job any more
                running = None
            if running is not None and running.state in ("queued", "running"):
                return Response(
                    content=running.model_dump_json(), status_code=202,
                    media_type="application/json",
                )  # fmt: skip
        job = runner.submit("run", project_id, work, pins=submit_pins(s))
        _making[dest] = job.id
    return Response(
        content=job.model_dump_json(), status_code=202, media_type="application/json"
    )
