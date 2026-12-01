"""This module is the clause levers of a bill file (06-DESIGN D-3.1, B10b): the
amended column re-runs only the affected counties with one clause at one level, and
3 to 5 levels per clause are pre-baked per run. Session V25 WP3 made it.

A clause lever is an approved or edited rule of kind "parameter" with a number value
(not a bool). Its levels are the value times the registered multipliers
(assumptions/clause_levers.yaml, each an `estimate`), clamped to the field's bounds
(the same file): an int rule is rounded, repeats are dropped and a level the rule's
own value check refuses is dropped; a rule left with fewer than 3 levels is no lever.
edited_rules gives the bill file with that one rule at one level, tagged edited; its
bytes depend only on the file and the level.
affected_counties gives the run counties the file's scope reaches.
amendment_counties widens them to every run county when one of them took a pooled
(region or state) ADU alpha in the base run (D-1.3 zero-history rule; lead WP3 Q3,
2026-11-22): that pool is fitted over the run's other counties' lots, so re-running
the county alone would change it. assemble_draws puts the re-run counties' draws
over the base run's others; test_clause_assembly.py proves it equals a full re-run.
amended_figure gives the amended Figure of one clause at one level: per row (the
state, each affected county) the base run's today and bill columns and the amended
column, tagged edited (D-3.1: never auto-approved), its change paired per draw.
"""

from __future__ import annotations

import datetime as dt
import json
import math
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Literal

import numpy as np
import pyarrow.parquet as pq  # type: ignore[import-untyped]
from pydantic import BaseModel, ConfigDict, Field

from b2p import rqmc
from b2p.fields import NOT_READ
from b2p.figure import units_basis
from b2p.hazard_run import ADU_FROM_REGION, ADU_FROM_STATE
from b2p.outcome_draws import STATE, OutcomeDraws, paired_band
from b2p.places import PLACE_FILE
from b2p.rules import RulesFile, read_yaml, unconsumed_fields, value_problems

CLAUSES_FILE = (
    Path(__file__).resolve().parents[2] / "assumptions" / "clause_levers.yaml"
)
# The reviewer an edited clause carries (D-3.1: an amended rule is tagged edited,
# never auto-approved; the lever names itself so the edit is never read as a person's).
REVIEWER = "clause-lever"


@dataclass(frozen=True)
class Bound:
    """One bound of the bounds table: where it applies, its limits and its source."""

    key: str
    lo: float | None
    hi: float | None
    source: str


@dataclass(frozen=True)
class Bounds:
    """The bounds of clause values: per field, else per name suffix, else default."""

    default: Bound
    suffixes: tuple[Bound, ...]
    fields: tuple[Bound, ...]

    @property
    def entries(self) -> tuple[Bound, ...]:
        return (self.default, *self.suffixes, *self.fields)

    def of(self, field: str) -> tuple[float | None, float | None]:
        """Return (lo, hi) for field (None: no limit on that side)."""
        for b in self.fields:
            if b.key == field:
                return b.lo, b.hi
        for b in self.suffixes:
            if field.endswith(b.key):
                return b.lo, b.hi
        return self.default.lo, self.default.hi


def _bound(key: str, raw: object) -> Bound:
    if not isinstance(raw, dict) or not str(raw.get("source", "")).strip():
        raise ValueError(f"bound {key}: a mapping with a source")
    lo, hi = raw.get("lo"), raw.get("hi")
    out = Bound(
        key=key,
        lo=None if lo is None else float(lo),
        hi=None if hi is None else float(hi),
        source=str(raw["source"]),
    )
    if out.lo is not None and out.hi is not None and out.lo > out.hi:
        raise ValueError(f"bound {key}: lo above hi")
    return out


def load_bounds(path: Path = CLAUSES_FILE) -> Bounds:
    """Return the bounds table of path (see the file's text)."""
    raw = read_yaml(path).get("bounds")
    if not isinstance(raw, dict):
        raise ValueError(f"{path} must hold bounds")
    suffixes = raw.get("suffixes") or {}
    fields = raw.get("fields") or {}
    if not isinstance(suffixes, dict) or not isinstance(fields, dict):
        raise ValueError(f"{path}: bounds suffixes and fields are mappings")
    return Bounds(
        default=_bound("default", raw.get("default")),
        suffixes=tuple(_bound(str(k), v) for k, v in suffixes.items()),
        fields=tuple(_bound(str(k), v) for k, v in fields.items()),
    )


def _clamp(value: float, lo: float | None, hi: float | None) -> float:
    if lo is not None:
        value = max(value, lo)
    if hi is not None:
        value = min(value, hi)
    return value


@dataclass(frozen=True)
class ClauseLever:
    """One clause lever: the rule, its own value (the default) and its levels."""

    rule_id: str
    field: str
    unit: str
    default: float
    levels: tuple[float, ...]


def load_multipliers(path: Path = CLAUSES_FILE) -> tuple[float, ...]:
    """Return the registered multipliers; refuse fewer than 3 or more than 5, ones
    that do not rise, a non-finite or non-positive one, or a list without 1.0."""
    raw = read_yaml(path).get("multipliers")
    if not isinstance(raw, list):
        raise ValueError(f"{path} must list multipliers")
    out = tuple(float(x) for x in raw)
    if not 3 <= len(out) <= 5:
        raise ValueError(f"{path}: 3 to 5 multipliers, not {len(out)}")
    if not all(math.isfinite(x) and x > 0 for x in out) or list(out) != sorted(
        set(out)
    ):
        raise ValueError(f"{path}: multipliers must be positive, finite and rising")
    if 1.0 not in out:
        raise ValueError(f"{path}: 1.0 (the run itself) must be a multiplier")
    return out


def _is_number(value: object) -> bool:
    return isinstance(value, int | float) and not isinstance(value, bool)


def clause_levers(
    rf: RulesFile,
    multipliers: Iterable[float] | None = None,
    bounds: Bounds | None = None,
) -> list[ClauseLever]:
    """Return the clause levers of rf in rule order (see the module text); every
    level is clamped to the field's bounds (lead Q1, 2026-11-22). A rule on a field
    the engine does not read (NOT_READ, rules.unconsumed_fields) is no lever."""
    mults = tuple(load_multipliers() if multipliers is None else multipliers)
    table = load_bounds() if bounds is None else bounds
    unread = set(unconsumed_fields(rf)) | set(NOT_READ)
    out: list[ClauseLever] = []
    for rule in rf.rules:
        if rule.kind != "parameter" or rule.status not in ("approved", "edited"):
            continue
        if rule.field in unread:
            continue  # the engine reads no such field: a slider would move nothing
        value0 = rule.value
        if not isinstance(value0, int | float) or isinstance(value0, bool):
            continue
        base = float(value0)
        levels: set[float] = set()
        lo, hi = table.of(rule.field)
        if (lo is not None and base < lo) or (hi is not None and base > hi):
            continue  # the bill's own value is already outside the bounds
        for m in mults:
            # 12 decimals: 0.8 x 0.75 is 0.6, not 0.6000000000000001; the 1.0 level
            # is the bill's exact value (checker A2: a value with more decimals)
            raw = base if m == 1.0 else _clamp(round(base * m, 12), lo, hi)
            value: int | float = int(round(raw)) if isinstance(value0, int) else raw
            if value_problems(rule.model_copy(update={"value": value})):
                continue
            levels.add(float(value))
        if len(levels) < 3 or base not in levels:
            continue
        out.append(
            ClauseLever(
                rule_id=rule.id,
                field=rule.field,
                unit=rule.unit,
                default=base,
                levels=tuple(sorted(levels))[:5],
            )
        )
    return out


def edited_rules(
    rf: RulesFile,
    rule_id: str,
    level: float,
    multipliers: Iterable[float] | None = None,
) -> RulesFile:
    """Return rf with rule rule_id at level, tagged edited by REVIEWER (its review time
    kept, so the same level gives the same file and hash). Raise ValueError for a rule
    that is no clause lever or a level that is not one of its levels."""
    lever = next(
        (lv for lv in clause_levers(rf, multipliers) if lv.rule_id == rule_id), None
    )
    if lever is None:
        raise ValueError(f"rule {rule_id} is no clause lever of this file")
    level = float(level) + 0.0  # -0.0 is the 0.0 level: one file, one hash
    if level not in lever.levels:
        raise ValueError(
            f"{level} is not a level of clause {rule_id} "
            f"({', '.join(str(x) for x in lever.levels)})"
        )
    rules = []
    for rule in rf.rules:
        if rule.id == rule_id:
            value: int | float = (
                int(level) if isinstance(rule.value, int) else float(level)
            )
            # J10 final round (2026-11-30): the lever's edit replaces a default
            # approval (approval None). A rule with no review time takes the date of
            # the file's last changelog entry, so the same level gives the same hash
            # and the edited rule is signed (runnable_problems); a file with no
            # changelog takes 1970-01-01 (no date known, never a real review date).
            day = rf.changelog[-1].date if rf.changelog else dt.date(1970, 1, 1)
            reviewed = rule.reviewed_at or dt.datetime.combine(
                day, dt.time(0), tzinfo=dt.UTC
            )
            rule = rule.model_copy(
                update={
                    "value": value,
                    "status": "edited",
                    "reviewer": REVIEWER,
                    "reviewed_at": reviewed,
                    "approval": None,
                }
            )
        rules.append(rule)
    return RulesFile.model_validate(
        {**rf.model_dump(mode="python"), "rules": [r.model_dump() for r in rules]}
    )


def affected_counties(
    rf: RulesFile,
    run_counties: Iterable[str],
    place_counties: Mapping[str, Iterable[str]] | None = None,
) -> list[str]:
    """Return the run counties (county FIPS) the file's scope reaches, sorted: every
    one for a state scope, those it names for a county scope, and for a municipality
    scope those holding a parcel in a named place (place_counties: place_geoid to its
    county FIPS codes, from the store; required for a municipality scope)."""
    counties = sorted(set(run_counties))
    scope = rf.scope
    if scope.applies_to == "state":
        return counties
    if scope.applies_to == "county":
        return [c for c in counties if c in set(scope.jurisdictions)]
    if place_counties is None:
        raise ValueError("a municipality scope needs the place to county map")
    reached = {c for p in scope.jurisdictions for c in place_counties.get(p, ())}
    return [c for c in counties if c in reached]


def place_counties_of(run: Path) -> dict[str, set[str]]:
    """Return place_geoid -> the run counties (FIPS) holding it, from a 2.x run's
    places.parquet (V23 place table; the unincorporated '' is left out). Raise
    ValueError when the run has no place table (a 1.x run)."""
    path = Path(run) / PLACE_FILE
    if not path.is_file():
        raise ValueError(f"{run} has no {PLACE_FILE} (places come with a 2.x run)")
    t = pq.read_table(path, columns=["county_fips", "place"])
    out: dict[str, set[str]] = {}
    for county, place in zip(
        t["county_fips"].to_pylist(), t["place"].to_pylist(), strict=True
    ):
        if place:
            out.setdefault(str(place), set()).add(str(county))
    return out


RUN_LOG = "run.log"
_POOLED = (ADU_FROM_REGION, ADU_FROM_STATE)


def pooled_adu_counties(run: Path) -> frozenset[str] | None:
    """The FIPS whose ADU alpha the run pooled over other counties: the manifest's
    adu_pooled field (checker A4), else, for a run written before it, its run.log
    labels "<fips>: ADU alpha from region|state" (b2p.hazard_run.fit_alpha_adu).
    None when neither can be read (unknown, so an amendment re-runs every county);
    never an error."""
    try:
        manifest = json.loads((run / "manifest.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    pooled = manifest.get("adu_pooled") if isinstance(manifest, dict) else None
    if isinstance(pooled, dict):
        return frozenset(str(k) for k in pooled)
    try:
        text = (run / RUN_LOG).read_text(encoding="utf-8")
    except (OSError, ValueError):
        return None
    out: set[str] = set()
    for line in text.splitlines():
        if not line.startswith("label: "):
            continue
        fips, _, label = line[len("label: ") :].partition(": ")
        if label in _POOLED:
            out.add(fips)
    return frozenset(out)


def amendment_counties(
    affected: Sequence[str], run_counties: Sequence[str], pooled: frozenset[str] | None
) -> list[str]:
    """The counties an amendment re-runs: the affected ones, or every run county
    when the base run's pooling is unknown or an affected county took a pooled
    alpha (its pool spans the run's other counties)."""
    if pooled is None or not pooled.isdisjoint(affected):
        return list(run_counties)
    return list(affected)


Draws = Mapping[tuple[str, str], np.ndarray]
STATE_ROW = STATE  # the county_fips of the state row of outcome_draws.parquet


def assemble_draws(base: Draws, amended: Draws, reran: Iterable[str]) -> dict[
    tuple[str, str], np.ndarray
]:  # fmt: skip
    """(kind, county) -> draws: the amendment's for the re-run counties, the base
    run's for the others, and the state row (county "") as the base run's plus each
    re-run county's change, draw by draw. Raise ValueError when the amendment does
    not hold exactly the base run's rows of the re-run counties: a county the
    amendment estimates and the base run does not, or the other way (the state row
    sums the estimated counties, checker A6), a missing row of a re-run county
    (checker A5), or a draw count that differs."""
    again = set(reran)
    have = {c for _, c in amended if c != STATE_ROW}
    if not have <= again:
        raise ValueError(
            f"the amendment holds counties {sorted(have - again)} it did not re-run"
        )
    want = {k for k in base if k[1] in again}
    got = {k for k in amended if k[1] in again}
    if want != got:
        gained = sorted({c for _, c in got - want})
        lost = sorted({c for _, c in want - got})
        if {c for _, c in want} != {c for _, c in got}:
            raise ValueError(
                "the amendment changes which counties are estimated: "
                f"estimated now {gained}, no longer {lost}"
            )
        raise ValueError(
            f"the amendment lacks rows of a re-run county: {sorted(want - got)} "
            "(today or diff); it would be dropped from the state row"
        )
    out = {k: v for k, v in base.items() if k[1] not in again}
    for k in sorted(got):
        v = amended[k]
        if v.shape != base[k].shape:
            raise ValueError(f"{k}: {v.shape} draws, the base run has {base[k].shape}")
        out[k] = v
        state = (k[0], STATE_ROW)
        if state in out:
            out[state] = out[state] + (v - base[k])
    return out


FIGURE_SCHEMA: Literal["b2p.amended_figure/1"] = "b2p.amended_figure/1"
EDITED_LABEL = (
    "amended: {rule} ({field}) at {level!r}, the bill's own {default!r}; edited by the "
    "clause lever, never approved by a reviewer (D-3.1)"
)
LEVEL_LABEL = (
    "estimate: a clause level is the bill's value times a registered multiplier "
    "(assumptions/clause_levers.yaml), not a value any bill states"
)


class Band(BaseModel):
    """The median, p10, p90 and mean of draws; p_gt0 on a change only."""

    model_config = ConfigDict(extra="forbid")

    median: float
    p10: float
    p90: float
    mean: float
    p_gt0: float | None = None


class AmendedRow(BaseModel):
    """One row of the amended Figure: the state (county_fips "") or a county."""

    model_config = ConfigDict(extra="forbid")

    county_fips: str
    today: Band
    bill: Band
    amended: Band
    bill_change: Band
    amended_change: Band
    amended_vs_bill: Band


class AmendedFigure(BaseModel):
    """The amended Figure of a base run's bill with one clause at one level."""

    model_config = ConfigDict(extra="forbid", populate_by_name=True)

    schema_: Literal["b2p.amended_figure/1"] = Field(FIGURE_SCHEMA, alias="schema")
    base_run_id: str
    base_run_hash: str
    scenario: str
    rule_id: str
    field: str
    level: float
    default: float
    rules_hash: str
    status: Literal["edited"] = "edited"
    reviewer: str = REVIEWER
    affected: list[str]
    reran: list[str]
    n_draws: int
    units_basis: str  # the today, bill and amended columns (levels)
    change_basis: str  # the three change columns
    labels: list[str]
    rows: list[AmendedRow]
    # RUNBOOK V25 (TL5, lead 2026-10-18): the data.lock of the base run and the
    # amendment, and the synthetic-store stamp, as every cache entry carries them
    lock_sha: str | None
    synthetic: bool


def _band(x: np.ndarray, today: np.ndarray | None = None, sign: bool = False) -> Band:
    median, p10, p90 = paired_band(x, np.zeros_like(x), today)
    return Band(
        median=median, p10=p10, p90=p90, mean=float(np.mean(x)) + 0.0,
        # V23 (lead bug fix 2026-11-23): above 0 means past rqmc.sign_tol(today)
        p_gt0=float(np.mean(x > rqmc.sign_tol(0.0 if today is None else today)))
        if sign
        else None,
    )  # fmt: skip


def _keyed(d: OutcomeDraws, scenario: str) -> dict[tuple[str, str], np.ndarray]:
    out = {("diff", c): v for (s, c), v in d.diff.items() if s == scenario}
    out.update({("today", c): v for (s, c), v in d.today.items() if s == scenario})
    return out


def amended_figure(
    base: OutcomeDraws, amended: OutcomeDraws, *, scenario: str, rule_id: str,
    field: str, level: float, default: float, rules_hash: str,
    affected: Sequence[str], reran: Sequence[str], base_run_id: str,
    base_run_hash: str, horizon_years: int, lock_sha: str | None, synthetic: bool,
) -> AmendedFigure:  # fmt: skip
    """Return the amended Figure of scenario: the base run's per-draw outcomes with
    the re-run counties' replaced by the amendment's (assemble_draws). Raise
    ValueError when the two runs do not share their draws (frame hash), or when a
    re-run county's today differs (the edit reaches the bill side only)."""
    level, default = float(level) + 0.0, float(default) + 0.0  # -0.0 is 0.0
    if base.frame_hash != amended.frame_hash:
        raise ValueError(
            "the amendment does not share the base run's draws (common random numbers)"
        )
    b = _keyed(base, scenario)
    a = _keyed(amended, scenario)
    if ("diff", STATE) not in b:
        raise ValueError(f"the base run has no per-draw state row of {scenario}")
    for c in reran:
        key = ("today", c)
        if key in a and not np.allclose(a[key], b[key], rtol=0, atol=1e-9):
            raise ValueError(f"{c}: the amendment changed today's outcome")
    got = assemble_draws(b, a, reran)
    rows = []
    for c in [STATE, *sorted(affected)]:
        today, bill, amend = b[("today", c)], b[("diff", c)], got[("diff", c)]
        rows.append(
            AmendedRow(
                county_fips=c,
                today=_band(today),
                bill=_band(today + bill),
                amended=_band(today + amend),
                bill_change=_band(bill, today, sign=True),
                amended_change=_band(amend, today, sign=True),
                amended_vs_bill=_band(amend - bill, today, sign=True),
            )
        )
    label = EDITED_LABEL.format(rule=rule_id, field=field, level=level, default=default)
    return AmendedFigure(
        schema=FIGURE_SCHEMA, base_run_id=base_run_id,
        base_run_hash=base_run_hash, scenario=scenario,
        rule_id=rule_id, field=field, level=float(level), default=float(default),
        rules_hash=rules_hash, affected=list(affected), reran=list(reran),
        n_draws=int(b[("diff", STATE)].size),
        units_basis=units_basis(horizon_years, difference=False),
        change_basis=units_basis(horizon_years, difference=True),
        labels=[label, LEVEL_LABEL], rows=rows, lock_sha=lock_sha,
        synthetic=bool(synthetic),
    )  # fmt: skip
