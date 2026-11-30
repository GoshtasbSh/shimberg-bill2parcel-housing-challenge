"""This file holds the run routes: create a run job, list runs, read results, diff two
runs, the full input check, publish and archive.

Session 08 made it. A run is refused up front with every blocking reason at once and
checked again when the job starts; run folders are written by the engine and never
changed afterwards, so publish and archive live in project.json only. The parcel search
and inspector live in parcels.py. Session V08 (ARCH-16) moved the engine run of a run
job into a supervised child process that can be cancelled. Session V21 adds the
demand-limited labels of a 2.x run's state rows to the run detail (team lead decision
2026-11-22). Session V25b (WP2, A1-4, A2-M5) adds the variant job route and the delta
Figure route of a variant against its parent.
"""

from __future__ import annotations

import datetime as dt
import functools
import json
import logging
import os
import re
import stat
import threading
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Annotated, Any, Literal

import duckdb
import numpy as np
from b2p.public import (
    BETA_SWEEP_FILE,
    COUNTY_FIPS,
    DEFAULT_SCENARIOS,
    DETERMINISTIC,
    OUTCOME_DRAWS_FILE,
    PLACE_UNIT_FILE,
    RESULT_FILES,
    STORE,
    AduResult,
    BetaSweepRow,
    CountyResult,
    FunnelStage,
    LayerManifest,
    Level,
    Metric,
    RunManifest,
    SensitivityRecord,
    StateResult,
    VariantDelta,
    assumptions_hash,
    check_inputs,
    draws_max,
    footer_line,
    is_active,
    load_assumptions,
    load_layer,
    load_rules,
    paired_band,
    read_outcome_draws,
    read_record,
    resolve_fitted,
    rules_hash,
    runnable_problems,
    sweep_of,
    variant_delta,
)
from fastapi import APIRouter, Depends
from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    TypeAdapter,
    field_validator,
    model_validator,
)

from b2p_api import store, supervisor
from b2p_api.app import (
    ApiError,
    Refusal,
    Settings,
    exposed,
    refuse_other_counties,
    refuse_statewide,
    settings_of,
)
from b2p_api.jobs import TIMING, Job, JobCancelled, JobContext, JobRunner, RunnerDep
from b2p_api.layers import layer_blockers
from b2p_api.review import SEMVER_RE, committed_path
from b2p_api.store import Project, RulesVersion

# Session V04 (ARCH-4): a run id is its run hash, 64 lowercase hex characters, checked
# with fullmatch (no trailing newline) before any path is built.
RUN_ID_RE = re.compile(r"[0-9a-f]{64}")
BLOCKED = "This run cannot start yet."
NOT_ALLOWED = "Only the sample counties can be run."
# V25 WP3 (B10b, A3 2026-11-06): a statewide amendment job needs every county of the
# state on this machine, which only the statewide server holds (B2P_STATEWIDE=1).
STATEWIDE_HERE = (
    "A statewide amendment job runs only on the statewide server, which holds every "
    "county; this workbench lacks the counties listed."
)
MAX_SEED = 2**32 - 1
CACHE_MAX = 512
OVER_MEMORY = (
    "The run used more than its {cap:,} MB memory cap and was stopped; run fewer "
    "draws or counties, or raise B2P_CHILD_MEM_MB."
)
RUN_STDERR_TAIL = 1 << 16  # bytes of a run child's log kept for a crash report
log = logging.getLogger("b2p_api.runs")
# Session V08 (ARCH-16): the -c code of a run child, behind the supervisor's SIGTERM
# prelude. It reads the run arguments as JSON on stdin, runs the engine and writes
# JSON lines on its stdout: {"step", "elapsed_s"} for each engine timing line logged
# on its main thread on b2p.runs or b2p.pipeline (as log_capture did in process),
# then {"result": run folder name} or {"error": text} for an OSError or ValueError.
# Anything else the engine prints goes to stderr. Tests swap it for a planted child.
# Session V25 BN-2 (V08 CARRYOVER, STATUS "V08 run-job wall"): one pre-imported
# standby run child. It is spawned ahead of a run (at submit and after each finished
# run), imports the engine while it waits, and then reads that run's arguments; a run
# takes it instead of paying the engine import (about 0.6 s, V08). It is single use, is
# used only while its code, memory cap and environment equal the run's (else stopped),
# and only for a child marked STANDBY_SAFE (it does no work before reading its stdin,
# so a waiting standby never acts). An idle standby whose API is gone reads EOF and
# exits. Its argv has no job token: at restore the leader's start time proves it, so a
# standby is kept only when its start time is known.
STANDBY_SAFE = "# b2p: standby-safe (reads its arguments before any work)\n"
RUN_CHILD = (
    STANDBY_SAFE
    + f"""\
import json, logging, os, sys, threading
from pathlib import Path
from b2p.public import run_simulation
events = os.fdopen(os.dup(1), "w", encoding="utf-8")
os.dup2(2, 1)
def send(event):
    events.write(json.dumps(event) + "\\n")
    events.flush()
main = threading.get_ident()
class Steps(logging.Handler):
    def emit(self, record):
        args = record.args
        if record.thread != main or record.msg != {TIMING!r}:
            return
        if isinstance(args, tuple) and len(args) == 2:
            send({{"step": str(args[0]), "elapsed_s": round(float(args[1]), 6)}})
steps = Steps(logging.INFO)
for name in ("b2p.runs", "b2p.pipeline"):
    logger = logging.getLogger(name)
    logger.addHandler(steps)
    logger.setLevel(logging.INFO)
args = json.loads(sys.stdin.buffer.read())
send({{"took": True}})
try:
    folder = run_simulation(
        args["counties"],
        args["scenarios"],
        Path(args["out"]),
        draws=args["draws"],
        seed=args["seed"],
        metric=args["metric"],
        data=Path(args["data"]),
        assumptions=Path(args["assumptions"]),
        nonce=args["nonce"],
        fitted=args.get("fitted"),
    )
except (OSError, ValueError) as exc:
    send({{"error": str(exc)}})
    sys.exit(3)
send({{"result": folder.name}})
"""
)
_standby_lock = threading.Lock()
_standby: tuple[tuple[str, int, tuple[tuple[str, str], ...]], supervisor.Child] | None
_standby = None


def _child_spec(s: Settings) -> tuple[str, dict[str, str]]:
    code = supervisor.child_code(RUN_CHILD, s.run_mem_mb)
    return code, supervisor.child_env(s.data_dir, s.layers_dir, engine=True)


def _standby_key(
    code: str, env: dict[str, str], cap: int
) -> tuple[str, int, tuple[tuple[str, str], ...]]:
    return code, cap, tuple(sorted(env.items()))


def _discard(child: supervisor.Child) -> None:
    supervisor.stop_child(child, grace_s=0.0)
    child.close()


def prepare_standby(s: Settings) -> None:
    """Have one standby run child waiting for the next run (no-op when a matching
    live one already waits, or when RUN_CHILD is not marked STANDBY_SAFE)."""
    global _standby
    if not RUN_CHILD.startswith(STANDBY_SAFE):
        return
    code, env = _child_spec(s)
    key = _standby_key(code, env, s.run_mem_mb)
    with _standby_lock:
        old = _standby
        if old is not None and old[0] == key and old[1].returncode is None:
            return
        _standby = None
    if old is not None:
        _discard(old[1])
    try:
        child = supervisor.spawn(
            ["-I", "-c", code], env=env, stdin=True, mem_cap_mb=s.run_mem_mb
        )
    except Exception as exc:
        # BN FIX 1 and lead item A: a standby is only a speed-up. A failed spawn
        # (EAGAIN, ENOMEM, too many open files, a thread that cannot start: spawn
        # has already killed that child and closed its fds) never fails a submit or
        # a published run; the next run spawns its own child. Standby path only.
        log.warning("no standby run child: %r", exc)
        return
    if child.start is None:  # no start-time proof for restore: never keep it
        _discard(child)
        return
    with _standby_lock:
        if _standby is None:
            _standby = (key, child)
            return
    _discard(child)  # another thread prepared one first


def _take_standby(code: str, env: dict[str, str], cap: int) -> supervisor.Child | None:
    global _standby
    with _standby_lock:
        entry, _standby = _standby, None
    if entry is None:
        return None
    if entry[0] == _standby_key(code, env, cap) and entry[1].returncode is None:
        return entry[1]
    _discard(entry[1])
    return None


def standby_child() -> supervisor.Child | None:
    """The waiting standby child, if any (tests and the API shutdown read it)."""
    with _standby_lock:
        return None if _standby is None else _standby[1]


def standby_pid() -> int | None:
    """The waiting standby's pid while it is alive, else None."""
    child = standby_child()
    return None if child is None or child.returncode is not None else child.pid


def close_standby() -> None:
    """Stop the waiting standby (API shutdown)."""
    global _standby
    with _standby_lock:
        entry, _standby = _standby, None
    if entry is not None:
        _discard(entry[1])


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


FipsKey = Annotated[str, Field(pattern=r"^12\d{3}$")]
FittedSha = Annotated[str, Field(pattern=r"^[0-9a-f]{64}$")]


class RunRequest(BaseModel):
    """The body of POST /runs; None fields take the settings or assumption defaults."""

    model_config = ConfigDict(extra="forbid")

    rules_version: str | None = Field(default=None, pattern=SEMVER_RE.pattern)
    benchmarks: list[str] = Field(default=[], max_length=len(DEFAULT_SCENARIOS))
    counties: list[int] | None = Field(default=None, min_length=1, max_length=67)
    draws: int | None = Field(default=None, ge=1)
    seed: int | None = Field(default=None, ge=0, le=MAX_SEED)
    metric: Metric = "permits_authorized"
    # V28b (lead F7-7): a 2.x run takes each county's registered fitted-parameter
    # file (validation/fitted) by default; fitted names one of that registered set.
    fitted: dict[FipsKey, FittedSha] | None = Field(default=None, max_length=67)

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


class NotModeled(BaseModel):
    """A scenario no approved clause reaches (BUG-31): its count of approved clauses
    and every one of them, none simulated, so its 0 is not a tested effect."""

    scenario: str
    approved: int
    # each the manifest's rules_simulated not_simulated row: id, field and clause
    # (the bill section), the engine's RecordedRule
    clauses: list[dict[str, str]]


class MissingInput(BaseModel):
    """Parcels of a scenario's "missing inputs" funnel row that lack one field."""

    scenario: str
    field: str
    parcels: int


class BpsAnchor(BaseModel):
    """The observed Census BPS permits a run's demand ceiling read for one county
    (b2p.ceiling, D-1.14): the years, the total units, units per year, the ceiling
    used and which side bound it, and the Census source files."""

    county_fips: str
    first_year: int
    last_year: int
    units: int
    per_year: float
    ceiling_per_year: float
    ceiling_binding: str
    source_urls: list[str]


class LevelMeans(BaseModel):
    """The mean of one scenario's state level draws, today and bill, at the horizon
    end (live test 2026-11-30 fix round F2, J-SIM heavy-tail note): read from the
    run's outcome_draws.parquet, the draws the median and 80% band come from."""

    today: float
    bill: float


class CountyRow(CountyResult):
    """One county result with its Census county name (counties-census layer) beside
    the FIPS (BUG-32 (8)); None when the store has no name for it."""

    county_name: str | None = None


class RunDetail(BaseModel):
    """One run: its frozen manifest, status, cheap staleness and state results.
    V21 3b: a 2.x run's beta sensitivity sweep (its own job, queued after the run):
    "computing" until it exists, then "ready" with its rows; a 1.x run has none."""

    manifest: RunManifest
    status: Status
    stale: bool
    stale_reasons: list[str]
    state: list[StateResult]
    label: str
    beta_sweep_status: Literal["not_applicable", "computing", "ready"]
    beta_sweep: list[BetaSweepRow] | None = None
    # V21 (lead): what the run warns about without refusing (manifest.warnings),
    # such as a fitted file fitted on another data.lock
    warnings: list[str] = Field(default_factory=list)
    # V21 (lead, V20-fit): classes that add 0 units in some draws (manifest.fit_notes)
    fit_notes: list[str] = Field(default_factory=list)
    # V21 (team lead decision 2026-11-22): "<scenario>: <label>" per demand-limited
    # state row; the rows in state carry the share and the uncapped supply bands
    demand_limited_labels: list[str] = Field(default_factory=list)
    # Lead walk 2026-11-23: the run's ADU line (adu.json, 2.x, D-1.41). ADUs are never
    # part of the permits headline, so an ADU bill reads 0 there; [] when absent.
    adu: list[AduResult] = Field(default_factory=list)
    # Live test 2026-11-30 (fix round 1, job J3). BUG-30: the stamp of a run on a 1.x
    # assumption set (LEGACY_MODEL), also the first warning; None on a 2.x run.
    legacy_model: str | None = None
    # BUG-31: the scenarios whose every approved clause is recorded but not simulated
    # (no clause reaches the model), with those clauses; [] when every scenario is
    # modeled.
    not_modeled: list[NotModeled] = Field(default_factory=list)
    # BUG-32 (2): per scenario, the parcels counted under "missing inputs" by each
    # NOT FOUND field; a parcel missing several fields counts under each.
    missing_inputs: list[MissingInput] = Field(default_factory=list)
    # BUG-32 (3): the median five-year bill permits per scenario, the engine's last
    # funnel row (LAST_STAGE), which the funnel no longer lists as a stage.
    bill_permits_median: dict[str, int] = Field(default_factory=dict)
    # BUG-32 (4): the observed Census BPS permits the run's demand ceiling read
    # (its own run.log line), with the source files; [] when the run read none.
    bps_anchors: list[BpsAnchor] = Field(default_factory=list)
    # Fix round F2 (J-SIM heavy-tail note): per scenario, the mean of the state's
    # today and bill level draws beside the medians; {} when the run kept no draws.
    level_means: dict[str, LevelMeans] = Field(default_factory=dict)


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
    # V21 WP3 part 2 (D-2.6): True when either run's state result is stamped
    # partial, so the delta is never shown as an unstamped headline number.
    partial: bool = False
    # V30 (checker 2026-11-16): set when the two runs leave out different counties,
    # so the state totals sum other counties.
    note: str | None = None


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
_ADU = TypeAdapter(list[AduResult])
_COUNTIES = TypeAdapter(list[CountyResult])
_FUNNELS = TypeAdapter(dict[str, list[FunnelStage]])
# Small caches keyed by (path, mtime_ns, size): run files never change after the run,
# and layer manifests and the assumption set are read again only when they change.
_CACHE: dict[tuple[str, str], tuple[tuple[int, int], object]] = {}


def cached[T](kind: str, path: Path, load: Callable[[Path], T]) -> T:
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


def sentence(text: str) -> str:
    text = " ".join(str(text).splitlines()[0].split()) if str(text).strip() else ""
    text = text[:1].upper() + text[1:]
    return text if text.endswith(".") else text + "."


@dataclass(frozen=True)
class AssumptionFacts:
    """The assumption set's hash and draw limit, or why it cannot be read."""

    hash: str | None
    draws_max: int | None
    problem: str | None
    major: int | None = None  # V28b: the set's major version (2: the fitted hazard)


def _read_facts(path: Path) -> AssumptionFacts:
    try:
        aset = load_assumptions(path)
    except (OSError, ValueError) as exc:
        return AssumptionFacts(None, None, sentence(str(exc)))
    try:
        most: int | None = draws_max(aset)
    except ValueError:
        most = None  # the engine refuses the run and names the missing key
    major = int(str(aset.version).split(".")[0])
    return AssumptionFacts(assumptions_hash(aset), most, None, major)


def assumption_facts(s: Settings) -> AssumptionFacts:
    """Read the settings' assumption set once per change of the file."""
    try:
        return cached("assumptions", s.assumptions, _read_facts)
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
            m = cached("layer", path, _layer)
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
    shown = run_id if RUN_ID_RE.fullmatch(run_id) else "with that id"
    return Refusal(404, "no_run", f"There is no run {shown}.")


def run_dir(s: Settings, project: Project, run_id: str) -> Path:
    """Return a run folder of the project; 404 no_run for a bad or absent id.

    The id pattern is checked before any path is built.
    """
    if not RUN_ID_RE.fullmatch(run_id):
        raise _no_run(run_id)
    root = (store.project_dir(s, project.id) / "runs").resolve()
    path = root / run_id
    if path.is_symlink() or not path.is_dir() or path.resolve().parent != root:
        raise _no_run(run_id)
    return path


def read_manifest(folder: Path) -> RunManifest:
    """Read a run's frozen manifest.json; 409 run_unreadable when it is damaged."""
    try:
        return cached(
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
        return cached(
            name, folder / name, lambda p: adapter.validate_json(p.read_bytes())
        )
    except (OSError, ValueError):
        raise Refusal(
            409, "run_unreadable", f"The run's {name} is missing or damaged."
        ) from None


def read_state(folder: Path) -> list[StateResult]:
    """The run's state.json rows (cached); 409 run_unreadable when missing or damaged.
    V20-implint: the public reader the parcel card uses (it imported _results)."""
    return _results(folder, "state.json", _STATE)


# --- live test 2026-11-30, fix round 1 (job J3): run payload labels ------------------
# BUG-30: the stamp of a run on a 1.x assumption set. Its homes come from the retired
# provisional take-up rates (06-DESIGN D-1.1 replaced them by the fitted hazard), so
# the run read 8.87 homes in 5 years for Alachua against 11,648 Census BPS units
# permitted 2021-2025 (live test BUG-30).
LEGACY_MODEL = (
    "Legacy provisional take-up, not fitted, baseline far below BPS: this run used "
    "assumption set {id} {version} (1.x), whose take-up rates are estimates retired "
    "by the design; its homes count is not a forecast. Rerun on the fitted 2.x set."
)
# F2 round 2 (guard finding): sample mode (Settings.sample, the synthetic fixture
# workspace) always runs the illustrative 1.x set, so a demo user cannot rerun on 2.x;
# its run gets this label in place of LEGACY_MODEL.
SAMPLE_MODEL = (
    "Sample data, illustrative 1.x model, not a forecast: this run used synthetic "
    "parcels and assumption set {id} {version}, whose take-up rates are estimates."
)
# The engine's last funnel row (b2p.aggregate.LAST_STAGE): the median five-year bill
# permits, a level, not a parcel stage; the funnel routes leave it out (BUG-32 (3)).
LAST_STAGE = "permits_authorized_median"
OPTIONS_FILE = "options.parquet"
NOT_RECORDED = "not recorded"
# One NOT FOUND field per comma item of the options column missing, such as
# "baseline lot_coverage_max NOT FOUND (other)"; a bare item ("living_area") is the
# field itself; a missing_inputs row with no text counts under NOT_RECORDED. The
# store groups the parcels by missing text (about 55 texts on real Alachua) and the
# texts are parsed here: about 45 ms against about 500 ms for a per-row regex.
_MISSING_SQL = """
SELECT missing, list(DISTINCT co_no::VARCHAR || '/' || parcel_id)
FROM read_parquet(?)
WHERE in_scope AND status_bill = 'missing_inputs'
GROUP BY missing
"""
_NOT_FOUND = re.compile(r"([a-z][a-z0-9_]*) NOT FOUND")
# b2p.ceiling.CeilingBasis.line: the run.log line of a ceiling that read observed BPS
_CEILING_LINE = re.compile(
    r"^demand ceiling (\d{5}): ([\d,.]+) units per year \(binding: (\w+); "
    r"BEBR identity [^;]*; observed BPS (\d{4})-(\d{4}) ([\d,]+) over L = \d+",
    re.M,
)
# The Census BPS annual county files the permits-bps layer reads (layers/permits-bps)
BPS_URL = "https://www2.census.gov/econ/bps/County/co{year}a.txt"


def legacy_model_of(m: RunManifest, *, sample: bool = False) -> str | None:
    """LEGACY_MODEL for a run on a 1.x assumption set (SAMPLE_MODEL in sample mode),
    else None."""
    version = str(m.assumptions.version)
    if int(version.split(".")[0]) >= 2:
        return None
    text = SAMPLE_MODEL if sample else LEGACY_MODEL
    return text.format(id=m.assumptions.id, version=version)


def not_modeled_of(rules: Any) -> list[NotModeled]:
    """The scenarios of rules ({scenario: ScenarioRules or its JSON}) whose every
    approved rule is recorded but not simulated, or that record an empty approved
    list (approved 0, no clauses: F2 round 2), in scenario order."""
    out: list[NotModeled] = []
    for scenario, r in sorted((rules or {}).items()):
        row = r if isinstance(r, dict) else r.model_dump(mode="json")
        approved = list(row.get("approved") or [])
        clauses = [{k: str(c[k]) for k in ("id", "field", "clause")}
                   for c in row.get("not_simulated") or []]  # fmt: skip
        if not approved and "approved" in row:  # nothing approved reaches the model
            out.append(NotModeled(scenario=scenario, approved=0, clauses=[]))
        elif approved and set(approved) <= {c["id"] for c in clauses}:
            out.append(NotModeled(scenario=scenario, approved=len(approved),
                                  clauses=clauses))  # fmt: skip
    return out


def missing_reasons_of(paths: Sequence[Path]) -> list[tuple[str, int]]:
    """(field, parcels) per NOT FOUND field over the options files of one scenario
    (one per chunk): in-scope parcels with a missing_inputs option under the bill."""
    if not paths:
        return []
    con = duckdb.connect()
    try:
        rows = con.execute(_MISSING_SQL, [[str(p) for p in paths]]).fetchall()
    finally:
        con.close()
    parcels: dict[str, set[str]] = {}
    for text, ids in rows:
        for item in str(text).split(", ") if text else [None]:
            found = _NOT_FOUND.search(item) if item else None
            name = found.group(1) if found else (item or "").strip() or NOT_RECORDED
            parcels.setdefault(name, set()).update(ids)
    return sorted((f, len(ids)) for f, ids in parcels.items())


def _missing_inputs(folder: Path, scenarios: Sequence[str]) -> list[MissingInput]:
    out: list[MissingInput] = []
    for sc in scenarios:
        paths = sorted((folder / DETERMINISTIC).glob(f"*/{sc}/{OPTIONS_FILE}"))
        if not paths:
            continue
        found = tuple(paths)

        def load(_: Path, ps: tuple[Path, ...] = found) -> list[tuple[str, int]]:
            return missing_reasons_of(ps)

        try:
            rows = cached("missing", paths[0], load)
        except (OSError, duckdb.Error):
            continue  # an unreadable or older options file: no reasons, no refusal
        out += [MissingInput(scenario=sc, field=f, parcels=n) for f, n in rows]
    return out


def _level_means(path: Path) -> dict[str, LevelMeans]:
    try:
        draws = read_outcome_draws(path.parent)
    except (OSError, ValueError):  # a damaged file (ArrowInvalid is a ValueError)
        return {}  # no means, never a refusal of the whole run
    if draws is None:
        return {}
    out: dict[str, LevelMeans] = {}
    for (scenario, county), diff in draws.diff.items():
        today = draws.today.get((scenario, county))
        if county != "" or today is None:  # "" is the state row (b2p.outcome_draws)
            continue
        # bill per draw = today + (bill minus today), as b2p.aggregate stores it
        out[scenario] = LevelMeans(
            today=float(today.mean()), bill=float((today + diff).mean())
        )
    return out


def level_means_of(folder: Path) -> dict[str, LevelMeans]:
    """Each scenario's state level means (LevelMeans), read once per draws file
    (cached by its stamp); {} for a run with no outcome_draws.parquet (before V30).
    No run file is written."""
    path = folder / OUTCOME_DRAWS_FILE
    if not path.is_file():
        return {}
    return cached("level_means", path, _level_means)


def bps_anchors_of(log: Path) -> list[BpsAnchor]:
    """The observed BPS anchors of a run from its run.log ceiling lines; [] when the
    ceiling read no observed permits or the log is missing."""
    try:
        text = log.read_text(encoding="utf-8")
    except OSError:
        return []
    out: list[BpsAnchor] = []
    for fips, annual, binding, first, last, units in _CEILING_LINE.findall(text):
        a, b = int(first), int(last)
        total = int(units.replace(",", ""))
        out.append(BpsAnchor(
            county_fips=fips, first_year=a, last_year=b, units=total,
            per_year=round(total / (b - a + 1), 1),
            ceiling_per_year=float(annual.replace(",", "")),
            ceiling_binding=binding,
            source_urls=[BPS_URL.format(year=y) for y in range(a, b + 1)],
        ))  # fmt: skip
    return out


def _county_names(s: Settings) -> dict[str, str]:
    """{fips: Census county name} from the store's counties view; {} when absent."""
    try:
        cur = store.store_cursor(s)
        try:
            rows = cur.execute("SELECT county_fips, name FROM counties").fetchall()
        finally:
            cur.close()
    except (OSError, duckdb.Error):
        return {}
    return {str(f): str(n) for f, n in rows if f is not None and n is not None}


def _without_last_stage(stages: Sequence[FunnelStage]) -> list[FunnelStage]:
    return [f for f in stages if f.name != LAST_STAGE]


def scenario_of(m: RunManifest, value: str) -> str:
    """Return value when it is one of the run's scenarios (exact); 400 no_scenario."""
    if value not in m.scenarios:
        raise Refusal(400, "no_scenario", "This run has no such scenario.", m.scenarios)
    return value


def run_status(project: Project, run_id: str) -> Status:
    """Return the run's status from project.json (the manifest file is frozen
    except its analyses list, b2p.runs.add_analysis)."""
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


def _checked_run_id(out: Path, run_id: str) -> str:
    """Return run_id when it is a run folder name (64 lowercase hex) naming a real
    folder (not a symbolic link) directly under out; else raise RuntimeError (the
    job ends failed internal): the child's word alone is not trusted."""
    if not RUN_ID_RE.fullmatch(run_id):
        raise RuntimeError("the run child sent a result that is not a run id")
    try:
        st = os.lstat(out / run_id)
    except OSError:
        raise RuntimeError("the run child sent a run id with no run folder") from None
    if not stat.S_ISDIR(st.st_mode):
        raise RuntimeError("the run child sent a run id that is not a real folder")
    return run_id


def simulate(ctx: JobContext, s: Settings, args: dict[str, Any]) -> str:
    """Run the engine with args in a supervised child and return the run folder name.

    The child (RUN_CHILD) starts with posix_spawn in its own process group, with the
    base environment only and the job id token on its argv; it is recorded on the job
    so cancel can kill its group. Its timing lines become finished job steps as they
    arrive. A result line wins (the run is published, the job ends done even when
    cancelled after it); its run id must name a real folder directly under out. An
    engine OSError or ValueError fails the job run_failed with its first line; a
    cancelled job raises JobCancelled; any other end is a crash (logged). A child
    that ends without a result has its scratch removed once its group is empty.
    """
    if ctx.cancelled:
        raise JobCancelled
    code, env = _child_spec(s)
    # V25 BN-2: the waiting standby (engine already imported) when it matches.
    standby = _take_standby(code, env, s.run_mem_mb)
    if standby is not None:
        try:
            return _simulate_in(ctx, args, standby, standby=True)
        except _StandbyLost:
            # BN FIX 5: it died (an idle watchdog kill, an external signal) before
            # it said it took the arguments, so no run began: retry once, fresh.
            log.warning("standby run child %d ended before its run", standby.pid)
        if ctx.cancelled:
            raise JobCancelled
    child = supervisor.spawn(
        ["-I", "-c", code],
        env=env,
        stdin=True,
        job=ctx.job_id,
        mem_cap_mb=s.run_mem_mb,
    )
    return _simulate_in(ctx, args, child, standby=False)


class _StandbyLost(Exception):
    """A standby run child ended before it took its run's arguments."""


def _simulate_in(
    ctx: JobContext, args: dict[str, Any], child: supervisor.Child, *, standby: bool
) -> str:
    """simulate's body for one child. Raise _StandbyLost for a standby that ended
    before its took line: only then is a retry safe (no run work began)."""
    result: str | None = None
    error: str | None = None
    took = False

    def on_line(line: bytes) -> None:
        nonlocal result, error, took
        try:
            event = json.loads(line)
        except ValueError:
            log.warning("run child %d: not an event line", child.pid)
            return
        if not isinstance(event, dict):
            return
        if "took" in event:
            took = True
        elif "step" in event:
            # Scratch first: a client that sees the step must find the scratch named.
            ctx.note_scratch()
            ctx.add_step(str(event["step"]), round(float(event["elapsed_s"]), 6))
        elif "result" in event:
            result = str(event["result"])
        elif "error" in event:
            error = str(event["error"])

    out = Path(args["out"])
    try:
        ctx.attach(child, out)
        done = supervisor.communicate(
            child,
            json.dumps(args).encode("utf-8"),
            on_line=on_line,
            stderr_tail=RUN_STDERR_TAIL,
        )
    except supervisor.ChildOverMemory as over:
        # D-2.5: the group is already killed; once it is empty the scratch goes.
        if supervisor.stop_child(child):
            ctx.drop_scratch()
        if result is not None:  # published before the kill: the result wins
            return _checked_run_id(out, result)
        if ctx.cancelled:
            raise JobCancelled from None
        if standby and not took:
            raise _StandbyLost from None
        ctx.fail("memory_cap", OVER_MEMORY.format(cap=over.cap_mb))
    except BaseException:
        if supervisor.stop_child(child):
            ctx.drop_scratch()
        child.close()
        raise
    if result is not None:
        # The result line comes only after the engine published the run folder: the
        # job ends done with it even when a cancel came later (WP1 checker bug B).
        return _checked_run_id(out, result)
    # No result: the child stopped early (cancel, crash, SIGKILL). Once its group is
    # empty the supervisor removes the scratch, since SIGKILL skips its finally.
    if supervisor.stop_child(child):
        ctx.drop_scratch()
    if ctx.cancelled:
        raise JobCancelled
    if standby and not took and error is None:
        raise _StandbyLost
    if error is not None:
        ctx.fail("run_failed", sentence(error))
    if done.returncode != 0 or result is None:
        tail = done.stderr.decode("utf-8", "replace").strip().splitlines()[-5:]
        log.error(
            "run child %d ended with status %d: %s",
            child.pid,
            done.returncode,
            " | ".join(tail),
        )
        raise RuntimeError(f"the run child ended with status {done.returncode}")
    return result


# V21 3b (lead decision (c)): the beta sweep child, supervised like the run child.
SWEEP_CHILD = """\
import json, os, sys
events = os.fdopen(os.dup(1), "w", encoding="utf-8")
os.dup2(2, 1)
def send(event):
    events.write(json.dumps(event) + "\\n")
    events.flush()
args = json.loads(sys.stdin.buffer.read())
from pathlib import Path
from b2p.public import run_sweep
try:
    folder = run_sweep(Path(args["run"]), Path(args["data"]))
except (OSError, ValueError) as exc:
    send({"error": str(exc)})
    sys.exit(3)
send({"result": folder.name})
"""
_SWEEP = TypeAdapter(list[BetaSweepRow])


def is_2x(folder: Path) -> bool:
    """True when the run folder's manifest names a 2.x assumption set (V28b: the
    parcel card reads it)."""
    return _is_2x(folder)


def _is_2x(folder: Path) -> bool:
    """True when the run folder's manifest names a 2.x assumption set (the fitted
    hazard, which has a beta sweep)."""
    try:
        m = json.loads((folder / "manifest.json").read_text(encoding="utf-8"))
        return int(str(m["assumptions"]["version"]).split(".")[0]) >= 2
    except (OSError, ValueError, KeyError, TypeError):
        return False


def beta_sweep_of(
    folder: Path,
) -> tuple[Literal["not_applicable", "computing", "ready"], list[BetaSweepRow] | None]:
    """The run's beta sweep status and rows (V21 3b): a 1.x run has none; a 2.x run
    is "computing" until its whole sweep folder exists (b2p.public.sweep_of)."""
    if not _is_2x(folder):
        return "not_applicable", None
    found = sweep_of(folder)
    if found is None:
        return "computing", None
    return "ready", _SWEEP.validate_json((found / BETA_SWEEP_FILE).read_bytes())


def sweep_child(ctx: JobContext, s: Settings, folder: Path) -> str:
    """Run b2p.public.run_sweep on folder in a supervised child and return the
    sweep folder name; an engine OSError or ValueError fails the job sweep_failed."""
    return _engine_child(
        ctx,
        s,
        SWEEP_CHILD,
        {"run": str(folder), "data": str(s.data_dir)},
        "sweep_failed",
    )


def _engine_child(
    ctx: JobContext,
    s: Settings,
    code: str,
    payload: dict[str, Any],
    failed: str,
    out: Path | None = None,
) -> str:
    """Run one engine call (code) in a supervised child with payload on its stdin and
    return its result line; an engine OSError or ValueError fails the job failed with
    its first line (V25b: shared by the sweep and the variant child). With out (a run
    written there with the job id as its scratch nonce), the child is attached to the
    job so cancel kills its group, and a child that ends without a result has that
    scratch removed once its group is empty."""
    child = supervisor.spawn(
        ["-I", "-c", supervisor.child_code(code, s.run_mem_mb)],
        env=supervisor.child_env(s.data_dir, s.layers_dir, engine=True),
        stdin=True,
        job=ctx.job_id,
        mem_cap_mb=s.run_mem_mb,
    )
    result: str | None = None
    error: str | None = None

    def on_line(line: bytes) -> None:
        nonlocal result, error
        try:
            event = json.loads(line)
        except ValueError:
            return
        if isinstance(event, dict) and "result" in event:
            result = str(event["result"])
        elif isinstance(event, dict) and "error" in event:
            error = str(event["error"])

    def stop() -> None:
        if supervisor.stop_child(child) and out is not None and result is None:
            ctx.drop_scratch()

    try:
        if out is not None:
            ctx.attach(child, out)
        done = supervisor.communicate(
            child,
            json.dumps(payload).encode("utf-8"),
            on_line=on_line,
            stderr_tail=RUN_STDERR_TAIL,
        )
    except supervisor.ChildOverMemory as over:
        stop()
        if result is not None:  # published before the kill: the result wins
            return result
        if ctx.cancelled:
            raise JobCancelled from None
        ctx.fail("memory_cap", OVER_MEMORY.format(cap=over.cap_mb))
    except BaseException:
        stop()
        child.close()
        raise
    stop()
    if result is not None:
        return result
    if out is not None and ctx.cancelled:
        raise JobCancelled
    if error is not None:
        ctx.fail(failed, sentence(error))
    raise RuntimeError(f"the engine child ended with status {done.returncode}")


# V25b WP2 (A1-4, A2-M5): the variant child, supervised like the sweep child. A
# variant is a full run on one axis, so it runs in the job lane only (ARCH-16).
VARIANT_CHILD = """\
import json, os, sys
events = os.fdopen(os.dup(1), "w", encoding="utf-8")
os.dup2(2, 1)
def send(event):
    events.write(json.dumps(event) + "\\n")
    events.flush()
args = json.loads(sys.stdin.buffer.read())
from pathlib import Path
from b2p.public import run_variant
try:
    folder = run_variant(
        Path(args["run"]), args["layers"], Path(args["data"]), method=args["method"],
        nonce=args["nonce"], roots=[Path(r) for r in args["roots"]],
    )
except (OSError, ValueError) as exc:
    send({"error": str(exc)})
    sys.exit(3)
send({"result": folder.name})
"""


class VariantRequest(BaseModel):
    """The body of POST /runs/{run_id}/variants: exactly one axis (A1-4, A2-M5)."""

    model_config = ConfigDict(extra="forbid")

    # comma separated -<layer id> (off) or +<layer id> (back on), as b2p run variant
    layers: str | None = Field(
        default=None, max_length=2000, pattern=r"^[+-][a-z0-9-]+(,[+-][a-z0-9-]+)*$"
    )
    # <slot>=<method id>[@<version>], one slot of the parent's methods map
    method: str | None = Field(
        default=None,
        max_length=200,
        pattern=r"^[a-z_]+=[a-z0-9_]+(@[0-9]+\.[0-9]+\.[0-9]+)?$",
    )

    @model_validator(mode="after")
    def _one_axis(self) -> VariantRequest:
        if (self.layers is None) == (self.method is None):
            raise ValueError("a variant changes exactly one axis: layers or method")
        return self


def _variant_work(
    ctx: JobContext, s: Settings, folder: Path, req: VariantRequest
) -> dict[str, str]:
    """Run the variant of folder in the supervised child; it lands next to its parent.
    A 2.x variant queues its own beta sweep, as a run does (V21 3b)."""
    payload = {
        "run": str(folder),
        "data": str(s.data_dir),
        "layers": req.layers,
        "method": req.method,
        # the scratch is .tmp-<run_hash>-<job id>, as a run job's (V04)
        "nonce": ctx.job_id,
        # an API run reads its rules from the project folder and the settings'
        # assumption set, so the engine's input check allows those two folders
        "roots": [str(folder.parent.parent), str(s.assumptions.resolve().parent)],
    }
    out = folder.parent
    run_id = _checked_run_id(
        out, _engine_child(ctx, s, VARIANT_CHILD, payload, "variant_refused", out)
    )
    if run_id != folder.name and _is_2x(out / run_id):
        ctx.queue("sweep", functools.partial(_sweep_work, s=s, folder=out / run_id))
    return {
        "run_id": run_id,
        "parent_run_id": folder.name,
        "variant_kind": "layers" if req.layers is not None else "methods",
    }


def _sweep_work(ctx: JobContext, s: Settings, folder: Path) -> dict[str, str]:
    """The beta sweep job of a 2.x run folder."""
    sweep_child(ctx, s, folder)
    return {"run_id": folder.name}


# V26-sobol (B14, D-1.25): the Sobol sensitivity child, supervised like the sweep
# child (one job per 2.x run, queued by POST .../sensitivity, never inside a run).
SENSITIVITY_CHILD = """\
import json, os, sys
events = os.fdopen(os.dup(1), "w", encoding="utf-8")
os.dup2(2, 1)
def send(event):
    events.write(json.dumps(event) + "\\n")
    events.flush()
args = json.loads(sys.stdin.buffer.read())
# -I ignores PYTHONPATH: import the engine of the API's own tree (worktree-safe)
sys.path.insert(0, args["engine"])
from pathlib import Path
from b2p.public import run_sensitivity
try:
    path = run_sensitivity(Path(args["run"]), Path(args["data"]))
except (OSError, ValueError) as exc:
    send({"error": str(exc)})
    sys.exit(3)
send({"result": path.name})
"""


def engine_root() -> Path:
    """The folder that holds the API's own b2p package, so a child (python -I,
    PYTHONPATH ignored) imports the same engine in a worktree or checker copy."""
    import b2p.public

    return Path(b2p.public.__file__).resolve().parents[1]


NOT_2X = "The sensitivity job reads a 2.x run's fitted hazard; this run is 1.x."
NO_SENSITIVITY = "The sensitivity job has not written a record for this run yet."


def sensitivity_child(ctx: JobContext, s: Settings, folder: Path) -> str:
    """Run b2p.public.run_sensitivity on folder in a supervised child and return
    the record's file name; an engine OSError or ValueError fails the job
    sensitivity_failed (the sweep child's pattern)."""
    child = supervisor.spawn(
        ["-I", "-c", supervisor.child_code(SENSITIVITY_CHILD, s.run_mem_mb)],
        env=supervisor.child_env(s.data_dir, s.layers_dir, engine=True),
        stdin=True,
        job=ctx.job_id,
        mem_cap_mb=s.run_mem_mb,
    )
    result: str | None = None
    error: str | None = None

    def on_line(line: bytes) -> None:
        nonlocal result, error
        try:
            event = json.loads(line)
        except ValueError:
            return
        if isinstance(event, dict) and "result" in event:
            result = str(event["result"])
        elif isinstance(event, dict) and "error" in event:
            error = str(event["error"])

    try:
        done = supervisor.communicate(
            child,
            json.dumps(
                {"run": str(folder), "data": str(s.data_dir),
                 "engine": str(engine_root())}
            ).encode("utf-8"),
            on_line=on_line,
            stderr_tail=RUN_STDERR_TAIL,
        )  # fmt: skip
    except supervisor.ChildOverMemory as over:
        supervisor.stop_child(child)
        ctx.fail("memory_cap", OVER_MEMORY.format(cap=over.cap_mb))
    except BaseException:
        supervisor.stop_child(child)
        child.close()
        raise
    supervisor.stop_child(child)
    if result is not None:
        return result
    if error is not None:
        ctx.fail("sensitivity_failed", sentence(error))
    raise RuntimeError(f"the sensitivity child ended with status {done.returncode}")


REPUBLISH = (
    "This run is published. The site does not show the new analysis until you "
    "publish the run again."
)


def _sensitivity_work(
    ctx: JobContext, s: Settings, folder: Path, project_id: str | None = None
) -> dict[str, str]:
    """The Sobol sensitivity job of a 2.x run folder. The engine lists the analysis
    in the run's manifest (b2p.runs.add_analysis); when the run is its project's
    published run, the result says to publish it again (lead condition 2026-11-22)."""
    sensitivity_child(ctx, s, folder)
    out = {"run_id": folder.name}
    published = project_id and store.read_project(s, project_id).published_run_id
    if published == folder.name:
        out["notice"] = REPUBLISH
    return out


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
    run_id = simulate(
        ctx,
        s,
        {
            "counties": list(req.counties or s.counties),
            "scenarios": [str(rules), *req.benchmarks],
            "out": str(out),
            "draws": req.draws,
            "seed": req.seed,
            "metric": req.metric,
            "data": str(s.data_dir),
            "assumptions": str(s.assumptions),
            # V04: the scratch folder is .tmp-<run_hash>-<job id>, so an identical
            # job (or a killed one's leftover) never collides with this one.
            "nonce": ctx.job_id,
            # V28b (lead F7-7): {fips: sha}, resolved at submit; None for a 1.x run.
            "fitted": req.fitted,
        },
    )
    if _is_2x(out / run_id):  # V21 3b (lead decision (c)): the sweep follows
        ctx.queue("sweep", functools.partial(_sweep_work, s=s, folder=out / run_id))
        # V25 (lead decision 2026-11-22): then every lever point is baked, then
        # every clause level (D-3.1) is pre-run over its affected counties
        from b2p_api import amend, evaluate  # both import this module

        ctx.queue(
            "levers",
            functools.partial(evaluate.levers_work, s=s, folder=out / run_id),
        )
        ctx.queue(
            "clauses",
            functools.partial(
                amend.clauses_work, s=s, project_id=project_id, folder=out / run_id
            ),
        )
    prepare_standby(s)  # V25 BN-2: the next run's child imports while none runs
    return {
        "run_id": run_id,
        "rules_version": record.version,
        "rules_hash": record.hash,
    }


@router.post("/projects/{project_id}/runs", status_code=202)
def create_run(
    project_id: str, body: RunRequest, s: SettingsDep, runner: RunnerDep
) -> Job:
    """Queue a run of a committed rules version and benchmarks; refuse with reasons."""
    return _queue_run(project_id, body, s, runner)


class StatewideRequest(RunRequest):
    """The body of POST /amendments/statewide: a run request whose counties are every
    county of the state, so it names none."""

    @field_validator("counties")
    @classmethod
    def _no_counties(cls, value: list[int] | None) -> list[int] | None:
        if value is not None:
            raise ValueError("a statewide job runs every county; name none")
        return value


@router.post("/projects/{project_id}/amendments/statewide", status_code=202)
def statewide_amendment(
    project_id: str, body: StatewideRequest, s: SettingsDep, runner: RunnerDep
) -> Job:
    """Queue one supervised run of the project's committed rules over every county of
    the state (B10b); refuse 409 with the missing counties on a machine without them.
    An exposed server answers 403 before this (exposure.EXPOSED_403)."""
    every = sorted(COUNTY_FIPS)
    missing = sorted(set(every) - set(s.counties))
    if missing:
        raise Refusal(
            409, "statewide_not_here", STATEWIDE_HERE, [str(c) for c in missing]
        )
    return _queue_run(
        project_id, RunRequest(**{**body.model_dump(), "counties": every}), s, runner
    )


def _queue_run(
    project_id: str, body: RunRequest, s: Settings, runner: JobRunner
) -> Job:
    """Check a run request and queue it on the run lane; refuse with reasons."""
    refuse_statewide(s, body.counties or s.counties)  # ARCH-24 (f), first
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
            "fitted": run_fitted(s, counties, body.fitted),
        }
    )
    reasons = blocking_reasons(s, project, fixed)
    if reasons or record is None:
        raise Refusal(409, "run_blocked", BLOCKED, reasons)
    work = functools.partial(
        _run_work, s=s, project_id=project_id, req=fixed, record=record
    )
    prepare_standby(s)  # V25 BN-2: it imports the engine while the job waits
    return runner.submit("run", project_id, work, pins=submit_pins(s))


FITTED_REFUSED = "A 1.x assumption set takes no fitted-parameter file."


def run_fitted(
    s: Settings, counties: list[int], given: dict[str, str] | None
) -> dict[str, str] | None:
    """The fitted files a run of these counties takes (V28b, lead F7-7): None for a
    1.x assumption set (an override is refused), else resolve_fitted's registered
    default or the checked override; a refusal is a 409 fitted_refused. Planted
    (test) files are never accepted here. b2p.fitted.registered memoises each
    file's check on its stats, so a repeat submit does not reload the files."""
    if assumption_facts(s).major != 2:
        if given:
            raise Refusal(409, "fitted_refused", FITTED_REFUSED)
        return None
    try:
        return resolve_fitted(counties, given)
    except ValueError as exc:
        raise Refusal(409, "fitted_refused", sentence(str(exc))) from None


def submit_pins(s: Settings) -> list[str]:
    """Return the generation data/current names now, as the pin of a queued run
    (gc keeps it until the job ends); [] for legacy data or an unreadable link."""
    from b2p.public import LockError, pinned

    try:
        sha = pinned(s.data_dir).lock_sha
    except (LockError, OSError):
        return []
    return [] if sha is None else [sha]


def _run_folders(s: Settings, project_id: str) -> list[Path]:
    root = store.project_dir(s, project_id) / "runs"
    try:
        entries = list(os.scandir(root))
    except (FileNotFoundError, NotADirectoryError):
        return []
    return [
        root / e.name
        for e in entries
        if RUN_ID_RE.fullmatch(e.name) and e.is_dir(follow_symlinks=False)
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


def project_run(
    s: Settings, project_id: str, run_id: str
) -> tuple[Project, Path, RunManifest]:
    project = store.read_project(s, project_id)
    folder = run_dir(s, project, run_id)
    return project, folder, read_manifest(folder)


@router.get("/projects/{project_id}/runs/{run_id}")
def get_run(project_id: str, run_id: str, s: SettingsDep) -> RunDetail:
    """Return one run's manifest, status, staleness and state results."""
    _, folder, m = project_run(s, project_id, run_id)
    project = store.read_project(s, project_id)
    reasons = stale_reasons(m, current_snapshots(s), assumption_facts(s))
    sweep_status, sweep = beta_sweep_of(folder)
    saved = _results(folder, "state.json", _STATE)
    adu = _results(folder, "adu.json", _ADU) if (folder / "adu.json").exists() else []
    # J3 BUG-32 (3): the funnel lists parcel stages only; the median permits row is
    # kept in bill_permits_median (copies: the cached rows are shared)
    state = [r.model_copy(update={"funnel": _without_last_stage(r.funnel)})
             for r in saved]  # fmt: skip
    medians = {r.scenario: f.count for r in saved for f in r.funnel
               if f.name == LAST_STAGE}  # fmt: skip
    legacy = legacy_model_of(m, sample=s.sample)
    return RunDetail(
        manifest=m,
        status=run_status(project, run_id),
        stale=bool(reasons),
        stale_reasons=reasons,
        state=state,
        label=s.label,
        beta_sweep_status=sweep_status,
        beta_sweep=sweep,
        warnings=([legacy] if legacy else []) + list(m.warnings),
        fit_notes=list(m.fit_notes),
        demand_limited_labels=[
            f"{r.scenario}: {r.demand_limited_label}"
            for r in state
            if r.demand_limited_label is not None
        ],
        adu=adu,
        legacy_model=legacy,
        not_modeled=not_modeled_of(m.rules_simulated),
        missing_inputs=_missing_inputs(folder, list(m.scenarios)),
        bill_permits_median=medians,
        bps_anchors=bps_anchors_of(folder / "run.log"),
        level_means=level_means_of(folder),
    )


@router.get("/projects/{project_id}/runs/{run_id}/counties")
def get_counties(
    project_id: str, run_id: str, scenario: str, s: SettingsDep
) -> list[CountyRow]:
    """Return the county results of one of the run's scenarios, each with its
    Census county name (J3 BUG-32 (8))."""
    _, folder, m = project_run(s, project_id, run_id)
    name = scenario_of(m, scenario)
    rows = [
        r for r in _results(folder, "counties.json", _COUNTIES) if r.scenario == name
    ]
    names = _county_names(s) if rows else {}
    return [CountyRow(**dict(r), county_name=names.get(r.county_fips)) for r in rows]


class PlaceUnitRow(Level):
    """One place of the unit: its GEOID, its Census name (or None) and its band."""

    place: str = Field(min_length=1)
    name: str | None


class PlaceUnitCounty(BaseModel):
    model_config = ConfigDict(extra="forbid")

    county_fips: str = Field(pattern=r"^\d{5}$")
    scenario: str = Field(min_length=1)
    places: list[PlaceUnitRow]
    unincorporated: Level
    new_plat: Level
    county: Level
    matches_county: bool | None

    @field_validator("places")
    @classmethod
    def _unique(cls, value: list[PlaceUnitRow]) -> list[PlaceUnitRow]:
        ids = [p.place for p in value]
        if len(ids) != len(set(ids)):
            raise ValueError("place ids repeat")
        return value


class PlacesUnit(BaseModel):
    """The place rollup unit a 2.x run writes (b2p.places.place_unit, A2-10 UI)."""

    model_config = ConfigDict(extra="forbid")

    run_hash: str
    unit: Literal["places"]
    counties: list[PlaceUnitCounty]


@router.get("/projects/{project_id}/runs/{run_id}/places")
def get_places(project_id: str, run_id: str, s: SettingsDep) -> PlacesUnit:
    """Return the run's place rollup unit (V30, A2-10 UI): 404 no_places for a run
    that wrote none (1.x, or before V30), 409 bad_places for a file that is not the
    run's well formed unit."""
    _, folder, m = project_run(s, project_id, run_id)
    path = folder / PLACE_UNIT_FILE
    if not path.is_file():
        raise Refusal(404, "no_places", "This run has no place rollup.")
    try:
        unit = PlacesUnit.model_validate_json(path.read_bytes())
    except ValueError as exc:
        raise Refusal(
            409, "bad_places", "This run's place rollup is not readable."
        ) from exc
    if unit.run_hash != m.run_hash:
        raise Refusal(409, "bad_places", "This place rollup belongs to another run.")
    return unit


@router.get("/projects/{project_id}/runs/{run_id}/funnel")
def get_funnel(
    project_id: str, run_id: str, scenario: str, s: SettingsDep
) -> list[FunnelStage]:
    """Return the eligibility funnel of one of the run's scenarios."""
    _, folder, m = project_run(s, project_id, run_id)
    stages = _results(folder, "funnel.json", _FUNNELS).get(scenario_of(m, scenario), [])
    return _without_last_stage(stages)  # J3 BUG-32 (3): parcel stages only


@router.get("/projects/{project_id}/runs/{run_id}/check")
def check_run(project_id: str, run_id: str, s: SettingsDep) -> InputCheck:
    """Hash every input of the run again (slow) and list what changed."""
    _, _, m = project_run(s, project_id, run_id)
    try:
        reasons = check_inputs(m, s.data_dir)
    except (OSError, ValueError) as exc:
        reasons = [f"the inputs cannot be checked: {sentence(str(exc))}"]
    return InputCheck(stale=bool(reasons), reasons=reasons)


def manifest_changes(m: RunManifest, o: RunManifest) -> list[str]:
    """One line per manifest setting that differs (this run's value last)."""
    lines: list[str] = []

    def refs(rs: Sequence[Any]) -> str:
        return " + ".join(f"{r.id} {r.version} ({r.hash[:7]})" for r in rs)

    # V30 (drift S01): a run holds every rules file it read, in order.
    if [r.hash for r in m.rules] != [r.hash for r in o.rules]:
        lines.append(f"rules: {refs(o.rules)} -> {refs(m.rules)}")
    a, b = m.assumptions, o.assumptions
    if a.hash != b.hash:
        lines.append(f"assumptions: {refs([b])} -> {refs([a])}")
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
    key: tuple[str, str],
    a: CountyResult | None,
    b: CountyResult | None,
    band: tuple[float, float, float] | None,
) -> CountyDelta:
    """This minus the other; the band is of the per-draw difference (D-3.1). None
    deltas with a note when a side is missing or has a no-estimate reason (a missing
    estimate is never a zero change)."""
    if a is None or b is None:
        note: str | None = "only in this run" if b is None else "only in the other run"
    elif a.no_estimate_reason or b.no_estimate_reason or band is None:
        sides = (("this run", a), ("other run", b))
        note = "no estimate; " + "; ".join(
            f"{side}: {r.no_estimate_reason}"
            for side, r in sides
            if r.no_estimate_reason
        )
    else:
        median, p10, p90 = band
        return CountyDelta(
            scenario=key[0],
            county_fips=key[1],
            median=median,
            p10=p10,
            p90=p90,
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


def _paired(m: RunManifest, o: RunManifest, folder: Path, other: Path) -> Any:
    """Both runs' per-draw outcomes (V30, D-3.1). Refused, in this order: a run
    written before per-draw outcomes (no_draws), another outcome or horizon (the
    draws would pair permits with stock or five years with ten), other simulated
    futures (draws_differ), and a per-draw file whose frame hash is not its run's
    (draws_mismatch)."""
    mine, theirs = read_outcome_draws(folder), read_outcome_draws(other)
    if m.frame_hash is None or o.frame_hash is None or mine is None or theirs is None:
        raise Refusal(
            409,
            "no_draws",
            "One of these runs was written before per-draw outcomes were kept, so "
            "it cannot be compared draw by draw. Re-run it.",
            [OUTCOME_DRAWS_FILE],
        )
    changes = manifest_changes(m, o)
    if m.outcome_metric != o.outcome_metric:
        raise Refusal(
            409,
            "metric_differs",
            "These runs count different outcomes, so their draws do not pair.",
            changes,
        )
    if m.horizon_years != o.horizon_years:
        raise Refusal(
            409,
            "horizon_differs",
            "These runs use different horizons, so their draws do not pair.",
            [*changes, f"horizon: {o.horizon_years} -> {m.horizon_years} years"],
        )
    if m.seed != o.seed or m.draws != o.draws or m.frame_hash != o.frame_hash:
        raise Refusal(
            409,
            "draws_differ",
            "These runs used different simulated futures (seed, draw count or draw "
            "frame), so they cannot be compared draw by draw. Re-run one with the "
            "other's seed and draws.",
            changes,
        )
    if mine.frame_hash != m.frame_hash or theirs.frame_hash != o.frame_hash:
        raise Refusal(
            409,
            "draws_mismatch",
            "A per-draw outcome file does not belong to its run (its frame hash "
            "differs from the run manifest's).",
            [OUTCOME_DRAWS_FILE],
        )
    return mine, theirs


@router.get("/projects/{project_id}/runs/{run_id}/diff")
def diff_runs(project_id: str, run_id: str, against: str, s: SettingsDep) -> RunDiff:
    """Compare this run with another run of the same project (this minus against)."""
    project, folder, m = project_run(s, project_id, run_id)
    other_folder = run_dir(s, project, against)
    o = read_manifest(other_folder)
    da, db = _paired(m, o, folder, other_folder)

    def band(key: tuple[str, str]) -> tuple[float, float, float] | None:
        if key not in da.diff or key not in db.diff:
            return None
        # V21: rounding noise is not a number (the run's own rule, rqmc.sign_tol)
        today = [x[key] for x in (da.today, db.today) if key in x]
        return paired_band(
            da.diff[key], db.diff[key],
            today=np.concatenate(today) if today else None,
        )  # fmt: skip

    both = [sc for sc in m.scenarios if sc in o.scenarios]
    left_a = {
        r.scenario: set(r.excluded_counties)
        for r in _results(folder, "state.json", _STATE)
    }
    left_b = {
        r.scenario: set(r.excluded_counties)
        for r in _results(other_folder, "state.json", _STATE)
    }
    partial_a = {r.scenario: r.partial for r in _results(folder, "state.json", _STATE)}
    partial_b = {
        r.scenario: r.partial for r in _results(other_folder, "state.json", _STATE)
    }

    def note(sc: str) -> str | None:
        a, b = left_a.get(sc, set()), left_b.get(sc, set())
        if a == b:
            return None
        return (
            "the runs leave out different counties, so the state totals sum other "
            f"counties: only this run leaves out {', '.join(sorted(a - b)) or 'none'}; "
            f"only the other run leaves out {', '.join(sorted(b - a)) or 'none'}"
        )

    none = ScenarioDelta(scenario="", median=None, p10=None, p90=None)
    scenarios: list[ScenarioDelta] = []
    for sc in both:
        q = band((sc, ""))
        stamped = partial_a.get(sc, False) or partial_b.get(sc, False)
        scenarios.append(
            none.model_copy(
                update={"scenario": sc, "note": note(sc), "partial": stamped}
            )
            if q is None
            else ScenarioDelta(
                scenario=sc,
                median=q[0],
                p10=q[1],
                p90=q[2],
                note=note(sc),
                partial=stamped,
            )  # fmt: skip
        )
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
        counties=[
            _county_delta(k, a_rows.get(k), b_rows.get(k), band(k)) for k in keys
        ],
        only_in_run=[sc for sc in m.scenarios if sc not in o.scenarios],
        only_in_against=[sc for sc in o.scenarios if sc not in m.scenarios],
    )


@router.post("/projects/{project_id}/runs/{run_id}/variants", status_code=202)
def create_variant(
    project_id: str,
    run_id: str,
    body: VariantRequest,
    s: SettingsDep,
    runner: RunnerDep,
) -> Job:
    """Queue a layer- or method-variant run of a run (a new run, the parent is never
    edited); the engine's refusal fails the job variant_refused with its reason."""
    _, folder, _ = project_run(s, project_id, run_id)
    parent = read_manifest(folder).counties  # a variant reruns the parent's counties
    if exposed(s):  # ARCH-24 (f)
        refuse_statewide(s, parent)
    refuse_other_counties(s, parent)  # V20-alachua (A3), local servers too
    work = functools.partial(_variant_work, s=s, folder=folder, req=body)
    return runner.submit("variant", project_id, work, pins=submit_pins(s))


@router.get("/projects/{project_id}/runs/{run_id}/delta")
def get_variant_delta(project_id: str, run_id: str, s: SettingsDep) -> VariantDelta:
    """The delta Figure of a variant run against its parent: median and p10-p90 of
    the per-draw paired difference (D-3.1), labelled data or method sensitivity."""
    project, folder, m = project_run(s, project_id, run_id)
    rec = m.layer_variant or m.method_variant
    if rec is None or rec.parent is None:
        raise Refusal(409, "not_a_variant", "This run is not a variant of another run.")
    parent = run_dir(s, project, rec.parent)
    try:
        return variant_delta(folder, parent)
    except ValueError as exc:
        raise Refusal(409, "delta_refused", sentence(str(exc))) from None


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


@router.post("/projects/{project_id}/runs/{run_id}/sensitivity", status_code=202)
def create_sensitivity(
    project_id: str, run_id: str, s: SettingsDep, runner: RunnerDep
) -> Job:
    """Queue the Sobol sensitivity job of a 2.x run (V26-sobol, B14, D-1.25); a
    1.x run is refused not_a_2x_run."""
    _, folder, _ = project_run(s, project_id, run_id)
    own = read_manifest(folder).counties  # the run's own counties
    if exposed(s):  # ARCH-24 (f)
        refuse_statewide(s, own)
    refuse_other_counties(s, own)  # V20-alachua (A3), local servers too
    if not _is_2x(folder):
        raise Refusal(409, "not_a_2x_run", NOT_2X)
    work = functools.partial(
        _sensitivity_work, s=s, folder=folder, project_id=project_id
    )
    return runner.submit("sensitivity", project_id, work, pins=submit_pins(s))


@router.get("/projects/{project_id}/runs/{run_id}/sensitivity")
def get_sensitivity(project_id: str, run_id: str, s: SettingsDep) -> SensitivityRecord:
    """Return the run's Sobol record (schema sensitivity.v1): 409 not_a_2x_run for
    a 1.x run, 404 no_sensitivity until the job has written it."""
    _, folder, _ = project_run(s, project_id, run_id)
    if not _is_2x(folder):
        raise Refusal(409, "not_a_2x_run", NOT_2X)
    try:
        rec = read_record(folder)
    except (OSError, ValueError) as exc:
        raise Refusal(409, "sensitivity_unreadable", sentence(str(exc))) from exc
    if rec is None:
        raise Refusal(404, "no_sensitivity", NO_SENSITIVITY)
    return rec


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
