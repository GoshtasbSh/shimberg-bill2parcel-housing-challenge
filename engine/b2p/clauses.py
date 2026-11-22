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
"""

from __future__ import annotations

import math
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from pathlib import Path

import pyarrow.parquet as pq  # type: ignore[import-untyped]

from b2p.places import PLACE_FILE
from b2p.rules import RulesFile, read_yaml, value_problems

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
    level is clamped to the field's bounds (lead Q1, 2026-11-22)."""
    mults = tuple(load_multipliers() if multipliers is None else multipliers)
    table = load_bounds() if bounds is None else bounds
    out: list[ClauseLever] = []
    for rule in rf.rules:
        if rule.kind != "parameter" or rule.status not in ("approved", "edited"):
            continue
        value0 = rule.value
        if not isinstance(value0, int | float) or isinstance(value0, bool):
            continue
        base = float(value0)
        levels: set[float] = set()
        lo, hi = table.of(rule.field)
        if (lo is not None and base < lo) or (hi is not None and base > hi):
            continue  # the bill's own value is already outside the bounds
        for m in mults:
            # 12 decimals: 0.8 x 0.75 is 0.6, not 0.6000000000000001
            raw = _clamp(round(base * m, 12), lo, hi)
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
    if float(level) not in lever.levels:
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
            rule = rule.model_copy(
                update={"value": value, "status": "edited", "reviewer": REVIEWER}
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
