"""This module is the affected-county amendment job of a finished run (06-DESIGN
D-3.1, B10b): one clause of the run's bill at one registered level re-runs only the
counties the bill's scope reaches, as a job. Session V25 WP3 made it.

GET .../runs/{run}/clauses lists the bill's clause levers (b2p.public.clause_levers)
with their levels and affected run counties. POST .../runs/{run}/amendments takes a
rule id and a level. A saved amendment is read back (200). Otherwise a run job (the
run lane, the user's quota) writes the edited bill file (that one rule at the level,
tagged edited) and runs it alone over the affected counties with the base run's seed,
draws and metric (common random numbers), into <run>/amendments/<rule>/<level>/,
with amendment.json recording what it is. GET .../amendments lists the saved ones.
After each 2.x run a "clauses" job (worker thread, no quota) pre-bakes every
non-default level of every clause lever the same way.
"""

from __future__ import annotations

import functools
import math
from pathlib import Path
from typing import Annotated

from b2p.public import (
    COUNTY_FIPS,
    RulesFile,
    affected_counties,
    atomic_write,
    clause_levers,
    edited_rules,
    load_rules,
    place_counties_of,
    rules_hash,
    serialize_draft,
)
from fastapi import APIRouter, Depends
from fastapi.responses import Response
from pydantic import BaseModel, ConfigDict, Field

from b2p_api import store
from b2p_api.app import ApiError, Refusal, Settings, settings_of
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
RULES_NAME = "rules.yaml"
SCHEMA = "b2p.amendment/1"
_FIPS_TO_NO = {fips: no for no, fips in COUNTY_FIPS.items()}


class ClauseLeverOut(BaseModel):
    """One clause lever of a run's bill: the rule, its own value and its levels."""

    rule_id: str
    field: str
    unit: str
    default: float
    levels: list[float]
    counties: list[int]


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
    run_id: str


def amend_dir(folder: Path, rule_id: str, level: float) -> Path:
    return folder / AMEND_DIR / rule_id / f"{float(level)!r}"


def _bill(s: Settings, project: store.Project, folder: Path) -> RulesFile:
    """The run's bill file: the project's committed version whose hash the run's
    manifest records; 409 when the run used no committed bill of this project."""
    m = read_manifest(folder)
    hashes = {ref.hash for ref in m.rules}
    for record in project.rules_versions:
        if record.hash in hashes:
            return load_rules(committed_path(s, project, record.version))
    raise Refusal(409, "no_bill", "This run used no committed bill of the project.")


def _counties(rf: RulesFile, folder: Path, run_counties: list[int]) -> list[int]:
    """The run counties the bill's scope reaches; a municipality scope reads the
    run's place table (lead Q2, 2026-11-22), which only a 2.x run has (409 else)."""
    fips = [COUNTY_FIPS[c] for c in run_counties]
    try:
        places = (
            place_counties_of(folder) if rf.scope.applies_to == "municipality" else None
        )
        reached = affected_counties(rf, fips, places)
    except ValueError as exc:
        raise Refusal(409, "clause_scope_not_here", str(exc)) from None
    return [_FIPS_TO_NO[f] for f in reached]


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
    counties = _counties(rf, folder, list(m.counties))
    out = [
        ClauseLeverOut(
            rule_id=lv.rule_id, field=lv.field, unit=lv.unit, default=lv.default,
            levels=list(lv.levels), counties=counties,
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


def run_amendment(
    ctx: JobContext,
    s: Settings,
    folder: Path,
    rf: RulesFile,
    rule_id: str,
    level: float,
    counties: list[int],
) -> Amendment:
    """Write the edited bill and run it alone over counties with the base run's
    seed, draws and metric; save and return the amendment record."""
    done = _saved(folder, rule_id, level)
    if done is not None:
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
            "assumptions": str(s.assumptions),
            "nonce": ctx.job_id,
        },
    )
    record = Amendment.model_validate(
        {
            "schema": SCHEMA,
            "base_run_id": folder.name,
            "base_run_hash": m.run_hash,
            "rule_id": rule_id,
            "level": float(level),
            "rules_hash": rules_hash(edited),
            "counties": counties,
            "run_id": amended_id,
        }
    )
    atomic_write(dest / RECORD, record.model_dump_json(by_alias=True).encode("utf-8"))
    return record


def _amend_work(
    ctx: JobContext,
    s: Settings,
    folder: Path,
    rf: RulesFile,
    rule_id: str,
    level: float,
    counties: list[int],
) -> dict[str, str]:
    record = run_amendment(ctx, s, folder, rf, rule_id, level, counties)
    return {
        "run_id": folder.name,
        "rule_id": rule_id,
        "level": repr(float(level)),
        "amendment_run_id": record.run_id,
        "counties": ",".join(str(c) for c in counties),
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
            run_amendment(ctx, s, folder, rf, lever.rule_id, level, lever.counties)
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
    lever = next((lv for lv in levers if lv.rule_id == body.rule_id), None)
    if lever is None:
        raise Refusal(
            400, "no_clause_lever", "The run's bill has no such clause lever.",
            [lv.rule_id for lv in levers],
        )  # fmt: skip
    if not math.isfinite(body.level) or float(body.level) not in lever.levels:
        raise Refusal(
            400, "not_a_level", "Only the registered levels of a clause can be run.",
            [repr(x) for x in lever.levels],
        )  # fmt: skip
    saved = _saved(folder, body.rule_id, body.level)
    if saved is not None:
        return Response(
            content=saved.model_dump_json(by_alias=True), media_type="application/json"
        )
    work = functools.partial(
        _amend_work, s=s, folder=folder, rf=rf, rule_id=body.rule_id,
        level=float(body.level), counties=lever.counties,
    )  # fmt: skip
    job = runner.submit("run", project_id, work, pins=submit_pins(s))
    return Response(
        content=job.model_dump_json(), status_code=202, media_type="application/json"
    )
