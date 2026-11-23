"""This module defines the Figure, the one schema of every number Bill2Parcel shows
(ARCH-17, 06-DESIGN D-3.5), and the answers file that holds a run's Figures.

Session V09 made it. A Figure is a state or county Figure (the `level` key), carries
the vocabulary-typed status fields of b2p.vocab, the gate fields the app checks before
it renders (pooled_gate_passed, backtest_pass, coverage_tier) and cannot_say, which is
never empty. `b2p schemas export` writes figure.v1.json from these models; the app's
figure.ts and the API's Figure component are generated from that one file. Session
V21 puts a 2.x state row's demand-limited label in labels, the flag in
ceiling_binding and its uncapped supply band in cannot_say (no schema change).
"""

import json
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Annotated, Any, Literal

import numpy as np
import numpy.typing as npt
from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    RootModel,
    StrictInt,
    StringConstraints,
    TypeAdapter,
    field_validator,
    model_validator,
)
from pydantic.json_schema import models_json_schema

from b2p import rqmc
from b2p.manifests import (
    AduBaseline,
    CountyFips,
    CountyResult,
    RecordedRule,
    RunManifest,
    ScenarioRules,
    SeResult,
    StateResult,
)
from b2p.outcome_draws import STATE, OutcomeDraws, read_outcome_draws
from b2p.rules import Hex64, read_yaml
from b2p.vocab import (
    Badge,
    BandBasis,
    BillDirection,
    CoverageTier,
    OosStatus,
    SourceStatus,
    Stamp,
    StampScope,
)

# The schema version every Figure and answers file carries; readers refuse another
# major (D-3.5). Bump the minor for an added optional field, the major otherwise.
SCHEMA_VERSION = "1.1.0"  # V30: threshold_share and threshold_min_homes (minor)
SchemaVersion = Annotated[
    str, StringConstraints(pattern=r"^1\.(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)$")
]
SCHEMA_FILE = "figure.v1.json"
SE_PENDING: Literal["SE pending"] = "SE pending"
_STRICT = ConfigDict(extra="forbid", allow_inf_nan=False, frozen=True)
Share = Annotated[float, Field(ge=0, le=1)]
_BACKTEST_STAMPS = frozenset({"backtest_passed", "backtest_not_passed"})


def units_basis(horizon: int, difference: bool) -> str:
    """Return the plain sentence of what a Figure counts (D-3.5, D-1.1, A1-1)."""
    text = (
        f"homes permitted in the {_YEARS.get(horizon, str(horizon))} years after the "
        "bill takes effect (Census permit counts)"
    )
    if difference:
        text += (
            "; the bill minus today, so it can be negative; the model never removes "
            "existing homes, so a tighter rule lowers future permits only"
        )
    return text


_YEARS = {5: "five", 10: "ten"}
UNITS_BASIS = units_basis(5, difference=False)


class ThresholdRule(BaseModel):
    """The meaningful-effect rule behind a Figure's threshold (D-3.16, protocol.yaml):
    T is share x today per draw, at least min_homes for a county (None on a state)."""

    model_config = _STRICT

    share: float
    min_homes: float | None = None


class FlipInput(BaseModel):
    """The one input whose change flips a ranking (D-3.5, sensitivity job B14)."""

    model_config = _STRICT

    key: str = Field(min_length=1)
    flip_value: float
    inside_cited_range: bool


class _Figure(BaseModel):
    """The fields every Figure has; StateFigure and CountyFigure add their own."""

    model_config = _STRICT

    schema_version: SchemaVersion
    scenario: str = Field(min_length=1)
    stamp_scope: StampScope
    side: Literal["today", "bill"] | None = Field(
        description="level Figures only: which side's homes; None on a difference"
    )
    median: float | None = Field(
        description="on a difference Figure the signed change in homes (A1-1)"
    )
    p10: float | None
    p90: float | None
    mean: float | None = None
    se: float | Literal["SE pending"] = SE_PENDING
    n_draws: StrictInt = Field(gt=0, description="number of simulated futures")
    units_basis: str = Field(min_length=1)
    band_basis: BandBasis
    stamp: Stamp | None = Field(description="the face stamp; None: none applies yet")
    p_gt0: Share | None = None
    p_meaningful: Share | None = None
    # V23 (lead pick B 2026-11-23, D-3.9, D-4.7, FI-26): the chances' own RQMC standard
    # errors, copied from the run's replicate rows (se.json); None with se_p_note why.
    se_p_gt0: float | None = Field(default=None, ge=0)
    se_p_meaningful: float | None = Field(default=None, ge=0)
    se_p_note: str | None = None
    threshold: float | None = None
    # V30 (checker 2026-11-16): the meaningful-effect rule behind threshold, read from
    # protocol.yaml at run time, so the caption's words follow the one editable value.
    # One shared definition keeps the generated validator small (ARCH-18 bytes).
    threshold_rule: "ThresholdRule | None" = None
    floor_share: Share | None = None
    new_plat: float | None = None
    flip_input: FlipInput | None = None
    oos_status: OosStatus | None = None
    beta_source: str | None = None
    ceiling_binding: bool | None = None
    bill_direction: BillDirection | None = Field(
        default=None, description="None until rules carry a direction (A1-1, V13)"
    )
    clause_ids: list[str] = Field(default_factory=list)
    labels: list[str] = Field(default_factory=list)
    badges: list[Badge] = Field(default_factory=list)
    source_status: SourceStatus
    baseline_status: Stamp | None = None
    proxy_variance_share: Share | None = None
    no_value_reason: str | None = None
    cannot_say: list[Annotated[str, Field(min_length=1)]] = Field(min_length=1)
    run_hash: Hex64
    methods_ref: Hex64
    defaults_ref: Hex64 | None = None
    district_ids: list[str] = Field(default_factory=list)

    @model_validator(mode="after")
    def _consistent(self) -> "_Figure":
        if self.se_p_gt0 is not None and self.p_gt0 is None:
            raise ValueError("se_p_gt0 needs p_gt0")
        if self.se_p_meaningful is not None and self.p_meaningful is None:
            raise ValueError("se_p_meaningful needs p_meaningful")
        numbers = (self.median, self.p10, self.p90)
        if self.no_value_reason is not None:
            if any(n is not None for n in numbers):
                raise ValueError("with no_value_reason, median, p10, p90 are None")
        elif self.median is None or self.p10 is None or self.p90 is None:
            raise ValueError("without no_value_reason, median, p10, p90 are set")
        elif not self.p10 <= self.median <= self.p90:
            raise ValueError("need p10 <= median <= p90")
        if self.stamp_scope == "level":
            if self.side is None:
                raise ValueError("a level Figure names its side, today or bill")
            if any(v is not None for v in (self.p_gt0, self.p_meaningful)):
                raise ValueError("p_gt0 and p_meaningful belong to difference Figures")
        else:
            if self.side is not None:
                raise ValueError("a difference Figure has no side")
            if self.stamp in _BACKTEST_STAMPS:
                raise ValueError("a difference Figure carries no backtest stamp")
            if self.new_plat is not None:
                raise ValueError("new_plat belongs to level Figures")
        if (
            self.stamp == "backtest_passed"
            and self.band_basis == "parameter_uncertainty_only"
        ):
            raise ValueError("passed never sits on a parameter uncertainty only band")
        if self.baseline_status is not None and (
            self.baseline_status not in _BACKTEST_STAMPS
        ):
            raise ValueError("baseline_status is a backtest stamp or None")
        if self.p_meaningful is not None and self.threshold is None:
            raise ValueError("p_meaningful needs its threshold")
        return self


class StateFigure(_Figure):
    """A state Figure: the pooled gate and the counties left out (D-3.14)."""

    level: Literal["state"]
    # No pooled gate rule exists until V26, so the only honest value is false; V26
    # widens this to a strict bool when it defines the rule (project-lead gate).
    pooled_gate_passed: Literal[False] = Field(
        description="false until V26 defines the pooled backtest gate"
    )
    coverage_tier: CoverageTier
    estimated_counties: list[CountyFips]
    excluded_counties: list[CountyFips]
    excluded_parcel_share: Share | None = None
    tier_counts: dict[CoverageTier, int] = Field(default_factory=dict)
    # V21 WP3 part 2 (D-2.6): a partial state Figure (StateResult.partial) carries
    # source_status "partial", so no reader shows it as an unstamped headline.
    partial: bool = False

    @field_validator("pooled_gate_passed", mode="before")
    @classmethod
    def _gate_is_a_bool(cls, value: object) -> object:
        # Literal[False] alone takes 0 (0 == False); the schema and ajv take only false.
        if not isinstance(value, bool):
            raise ValueError("pooled_gate_passed is a JSON boolean")
        return value

    @model_validator(mode="after")
    def _partial_is_stamped(self) -> "StateFigure":
        if self.partial and self.source_status != "partial":
            raise ValueError('a partial state Figure has source_status "partial"')
        return self


class CountyFigure(_Figure):
    """A county Figure: its backtest pass (None: not yet backtested) and tier."""

    level: Literal["county"]
    county_fips: CountyFips
    # No backtest pass rule exists until V26, so the key is required and null (not yet
    # backtested); V26 widens it to a strict bool or null (project-lead gate).
    backtest_pass: None = Field(
        description="null (not yet backtested) until V26 defines the pass rule"
    )
    backtest_by_class: dict[str, bool | None] | None = None
    coverage_tier: CoverageTier
    residential_parcels: StrictInt | None = Field(default=None, ge=0)
    proxy_zoning: bool | None = None

    @model_validator(mode="after")
    def _excluded_has_reason(self) -> "CountyFigure":
        if self.coverage_tier == "excluded" and self.no_value_reason is None:
            raise ValueError("an excluded county Figure needs its no_value_reason")
        return self


def _no_backtest_yet(value: bool | None) -> None:
    """Refuse a result row whose backtest_pass is set: a Figure carries None until
    V26 defines the pass rule, so a claimed pass or fail is never shown."""
    if value is not None:
        raise ValueError(f"backtest_pass {value} before V26 defines the pass rule")


def _not_passed(value: bool) -> Literal[False]:
    """A result row's pooled_gate_passed as a Figure carries it: False until V26."""
    if value is not False:
        raise ValueError("pooled_gate_passed true before V26 defines the gate")
    return False


AnyFigure = Annotated[StateFigure | CountyFigure, Field(discriminator="level")]


class Figure(RootModel[AnyFigure]):
    """One Figure, state or county by its level key."""

    model_config = ConfigDict(frozen=True)


FIGURE: TypeAdapter[StateFigure | CountyFigure] = TypeAdapter(AnyFigure)


class AnswersFile(BaseModel):
    """answers.json: the run's methods map once, then every Figure (A2-M2)."""

    model_config = _STRICT

    schema_version: SchemaVersion
    run_hash: Hex64
    methods: dict[str, str] = Field(min_length=1)
    methods_ref: Hex64
    figures: list[Figure]

    @model_validator(mode="after")
    def _refs(self) -> "AnswersFile":
        from b2p.runhash import methods_ref

        if methods_ref(self.methods) != self.methods_ref:
            raise ValueError("methods_ref must be the sha of the methods map")
        for f in self.figures:
            if f.root.methods_ref != self.methods_ref:
                raise ValueError("every Figure's methods_ref equals the file's")
            if f.root.run_hash != self.run_hash:
                raise ValueError("every Figure's run_hash equals the file's")
        return self


def figure_schema() -> dict[str, Any]:
    """Return figure.v1.json: the answers file at the root, every model in $defs."""
    _, top = models_json_schema(
        [(AnswersFile, "validation"), (Figure, "validation")],
        title="Bill2Parcel Figure schema v1",
    )
    return {
        "$schema": "https://json-schema.org/draft/2020-12/schema",
        "$id": SCHEMA_FILE,
        "title": top["title"],
        "description": (
            "Generated by `b2p schemas export` from b2p.figure (session V09); do not "
            "edit. The root is answers.json; $defs.Figure is one state or county "
            f"Figure. schema_version {SCHEMA_VERSION}; readers refuse another major."
        ),
        "$ref": "#/$defs/AnswersFile",
        "$defs": {name: _untitled(body) for name, body in top["$defs"].items()},
    }


def _untitled(model: dict[str, Any]) -> dict[str, Any]:
    """Drop pydantic's per-property titles, so generated TypeScript names no alias
    per field; the model titles stay."""
    props = model.get("properties")
    if not isinstance(props, dict):
        return model
    clean = {k: {a: b for a, b in v.items() if a != "title"} for k, v in props.items()}
    return {**model, "properties": clean}


# A2-2: approved rules the engine records but does not simulate.


def not_simulated_line(
    approved: Sequence[str],
    not_simulated: Sequence[RecordedRule],
    blocked: Sequence[str] = (),
) -> str | None:
    """Return "k of n approved rules change the simulation; m are recorded but not
    simulated: <rule id, field, clause>; ...; b are blocked by missing data (see
    below)", or None when every rule is simulated. A rule blocked by a missing parcel
    column (lead 2026-11-23, D-1.27) is not in k; its own line names it.

    The wording says only that the model does not simulate those clauses, never that
    they have no effect.
    """
    recorded = {r.id for r in not_simulated}
    stopped = sorted(set(blocked) - recorded)
    if not not_simulated and not stopped:
        return None
    n, m, b = len(approved), len(not_simulated), len(stopped)
    parts = [f"{n - m - b} of {n} approved rules change the simulation"]
    if m:
        verb = "is" if m == 1 else "are"
        names = "; ".join(f"{r.id}, {r.field}, {r.clause}" for r in not_simulated)
        parts.append(f"{m} {verb} recorded but not simulated: {names}")
    if b:
        verb = "is" if b == 1 else "are"
        parts.append(f"{b} {verb} blocked by missing data (see below)")
    return "; ".join(parts)


def _and_list(ids: Sequence[str]) -> str:
    if len(ids) == 1:
        return ids[0]
    return f"{', '.join(ids[:-1])} and {ids[-1]}"


def missing_column_lines(rules: ScenarioRules) -> list[str]:
    """V26-sobol (lead decision B 2026-11-23, worklist row 1, D-1.27): one cannot_say
    line per parcel column the data lacks, naming every approved rule it blocks and
    why the column is NOT FOUND; [] when none, so other Figures keep their bytes."""
    from b2p.scenario import MISSING_COLUMN_REASONS

    by: dict[str, list[str]] = {}
    for rid, col in sorted(rules.missing_columns.items()):
        by.setdefault(col, []).append(rid)
    out = []
    for col in sorted(by):
        ids = by[col]
        word = "Rule" if len(ids) == 1 else "Rules"
        verb = "is" if len(ids) == 1 else "are"
        reason = MISSING_COLUMN_REASONS.get(col, "no layer builds it")
        out.append(
            f"{word} {_and_list(ids)} {verb} not simulated: the parcel column {col} "
            f"is NOT FOUND ({reason})."
        )
    return out


BAND_LINE = (
    "the 80% band shows parameter uncertainty only; the year-to-year noise of permit "
    "counts is not in it"
)
NOT_BACKTESTED_LINE = "this county's baseline is not yet checked against past permits"
# V30 (A2 block, AMENDMENT-A2): the approval-time line, in the amendment's words.
BY_RIGHT_LINE = (
    "Time saved by by-right approval is not modelled; only the discretionary review "
    "fee is."
)


# V25 (lead FAR decision 2026-11-22): the Live Local FAR floor (s.166.04151(7)(c) and
# s.125.01055(7)(c), F.S. 2026) is not wired. Researched words per county; the V25
# report's FAR research table holds the sources (Gainesville LDC Sec. 30-4.20 Table
# V-8 and Sec. 30-4.13 Table V-2, 2017 adopted text; Alachua County ULDC Sec. 403.12
# Table 403.12.1; smaller cities from the V11a hand table), accessed 2026-11-22.
FAR_LINES: dict[str, str] = {
    "12001": (
        "The Live Local floor-area-ratio floor is not modelled. In the zoning text "
        "that could be opened (Gainesville 2017, the unincorporated Alachua County "
        "commercial table 2016) no district sets a floor-area ratio; intensity there "
        "is by density and height, both modelled. The current Gainesville text and "
        "the County's industrial and mixed-use tables are NOT FOUND, and the "
        "floor-area ratios a few smaller cities set are not in the model."
    ),
}
FAR_LINE = (
    "The Live Local floor-area-ratio floor is not modelled. Local floor-area ratios "
    "are not in the model, so the bill's effect may be understated where one binds."
)
FAR_FIELD = "floor_area_ratio"


def far_line(counties: Sequence[str]) -> str:
    """The FAR floor line of a Figure over counties: the researched words when the
    Figure covers one researched county only, else the plain line."""
    if len(counties) == 1 and counties[0] in FAR_LINES:
        return FAR_LINES[counties[0]]
    return FAR_LINE


def _far_recorded(m: RunManifest, scenario: str) -> bool:
    rules = (m.rules_simulated or {}).get(scenario)
    return rules is not None and any(r.field == FAR_FIELD for r in rules.not_simulated)


# D-3.10 (V25 row 9, 2026-11-23): the two who-benefits lines of every Live Local
# Figure (a bill whose rules carry the set-aside term). Sources: s.196.1978(3), Fla.
# Stat. (2026), http://www.leg.state.fl.us/statutes/index.cfm?App_mode=Display_Statute
# &URL=0100-0199/0196/Sections/0196.1978.html, accessed 2026-11-23 (the exemption
# for set-aside units of households up to 120 percent of median income); the set-aside
# "affordable" of s.166.04151(7)(a)1. and s.125.01055(7)(a)1. (06-DESIGN D-3.10).
EXEMPTION_LINE = (
    "the Live Local property-tax exemption (s.196.1978(3)) is not modelled, so the "
    "bill's effect is understated"
)
AMI_LINE = "up to 120% of area median income; this is not low-income housing"


# A1-6 (V25 row 8): every Figure of a county or city bill (AMENDMENT-A1 A1-6, items
# 3 and 4). The jurisdiction is named by its code (county FIPS, place GEOID): the
# engine holds no name table, so a name is never written here.
NEIGHBOURS_LINE = (
    "Effects on neighbouring cities or counties (people or builders moving across "
    "the border, price changes) are not modelled."
)
_AREA = {"whole_county": "the whole county", "unincorporated": "unincorporated area"}


def scope_line(scope: Mapping[str, Any]) -> str:
    """The A1-6 line of a scoped bill: "This bill applies only to <jurisdiction>.
    Parcels outside it are unchanged by construction." scope holds applies_to,
    jurisdictions and, for a county, county_area."""
    codes = [str(x) for x in scope["jurisdictions"]]
    kind = "county" if scope["applies_to"] == "county" else "place"
    names = codes[0] if len(codes) == 1 else ", ".join(codes[:-1]) + f" and {codes[-1]}"
    where = f"{kind}{'' if len(codes) == 1 else 's'} {names}"
    area = scope.get("county_area")
    if area is not None:
        where += f" ({_AREA[area]})"
    them = "it" if len(codes) == 1 else "them"
    return (
        f"This bill applies only to {where}. Parcels outside {them} are unchanged "
        "by construction."
    )


ADU_STATEMENT = (
    "Florida ADUs are a local option (s.163.31771(3)); today = the local ordinance "
    "where found, else unknown, shown both ways; "
)
ADU_BENCHMARK = "adu-benchmark"  # benchmark 1 (D-1.40)


def adu_statement(rows: Sequence[AduBaseline]) -> str:
    """The D-1.40 statement of benchmark 1 (V25 row 10) over rows, one per county of
    the Figure: n jurisdictions where ADUs are not allowed covering x% of eligible
    lots, unknown in m covering y%. A jurisdiction counts when any of its eligible
    lots has that status (the status is per jurisdiction and zoning class); NOT
    FOUND without eligible lots or without the count (a run before it)."""
    blank = (
        "ADUs not allowed in n jurisdictions covering x% of eligible lots, unknown in "
        "m covering y%: NOT FOUND"
    )
    if not rows:
        return f"{ADU_STATEMENT}{blank} (the run predates the count; re-run it)"
    eligible = sum(r.eligible_lots for r in rows)
    if eligible == 0:
        return f"{ADU_STATEMENT}{blank} (no eligible lots in the run)"
    codes = sorted({c for r in rows for c in r.use_codes})

    def part(key: str) -> tuple[int, float]:
        names = {j for r in rows for j in getattr(r, key).jurisdictions}
        lots = sum(getattr(r, key).lots for r in rows)
        return len(names), 100.0 * lots / eligible

    n, x = part("not_allowed")
    k, y = part("unknown")
    word = "jurisdiction" if n == 1 else "jurisdictions"
    return (
        f"{ADU_STATEMENT}ADUs not allowed in {n} {word} covering {x:.1f}% of eligible "
        f"lots, unknown in {k} covering {y:.1f}% (eligible lots: DOR use codes "
        f"{', '.join(codes)}; a jurisdiction counts when any of its eligible lots "
        "has that status)"
    )


def term_line(years: float) -> str:
    """V25 (lead decision 2026-11-22): the affordability term no number reads."""
    return (
        f"The {years:g}-year affordability term is not valued; the set-aside is "
        "treated as permanent."
    )


NOT_MEASURED_RENT_LINE = (
    "This run was recorded before the cap rent and market rent were checked per "
    "parcel, so whether the 120% AMI cap rent lowers rent here is not measured."
)
NOT_MEASURED_STATE_RENT_LINE = (
    "This run was recorded before the cap rent and market rent were checked per "
    "parcel, so whether the 120% AMI cap rent lowers rent is not measured."
)


def set_aside_rent_line(parcels: int, below: int, measured: int | None) -> str:
    """V25 (lead decision 2026-11-22, D-3.10; re-check 915b61d): whether the 120% AMI
    cap rent lowers rent in this county, from the run's per-county count (never
    asserted). Only parcels with both a cap rent and a market rent are measured; the
    rest are NOT FOUND and never said to be at or above market. measured None (a run
    recorded before the count) is not measured."""
    if measured is None:
        return NOT_MEASURED_RENT_LINE
    if measured == 0:
        return (
            "The 120% AMI cap rent or market rent is NOT FOUND for this county, so "
            "whether the set-aside lowers rent here is not measured."
        )
    rest = parcels - measured
    if rest:
        return (
            f"The 120% AMI cap rent is below market rent on {below} of {measured} "
            f"measured parcels with a set-aside share here; on the other {rest} the "
            "cap rent or market rent is NOT FOUND, so whether the set-aside lowers "
            "their rent is not measured."
        )
    if below == 0:
        return (
            "The 120% AMI cap rent is at or above this county's market rent on every "
            "parcel with a set-aside share, so the set-aside does not lower rent here."
        )
    if below == parcels:
        return (
            "The 120% AMI cap rent is below market rent on every parcel with a "
            "set-aside share here, so the set-aside lowers their rent."
        )
    return (
        f"The 120% AMI cap rent is below market rent on {below} of {parcels} parcels "
        "with a set-aside share here; on the rest it does not lower rent."
    )


def state_set_aside_rent_line(rows: Mapping[str, Any]) -> str:
    """The state Figure's summary of set_aside_rent_line over the run's counties;
    only counties with a measured parcel are counted, the rest named NOT FOUND; a run
    recorded before the measured count says nothing is measured."""
    if any(r.measured is None for r in rows.values()):
        return NOT_MEASURED_STATE_RENT_LINE
    measured = [r for r in rows.values() if r.measured]
    if not measured:
        return (
            "The 120% AMI cap rent or market rent is NOT FOUND in every county with a "
            "set-aside share, so whether the set-aside lowers rent is not measured."
        )
    none = sum(1 for r in measured if r.cap_below_market == 0)
    line = (
        "The 120% AMI cap rent is at or above market rent on every measured parcel "
        f"in {none} of {len(measured)} measured counties with a set-aside share, so "
        "the set-aside does not lower rent there."
    )
    k = len(rows) - len(measured)
    if k:
        line += (
            f" In {k} more {'county' if k == 1 else 'counties'} the cap rent or "
            "market rent is NOT FOUND, so it is not measured."
        )
    return line


BASELINE_NOT_BACKTESTED_LINE = (
    "today's baseline is not yet checked against past permits; the six-origin "
    "backtest has not run, so no backtest stamp is shown"
)
# The scenario name of the shared baseline Figure (b2p.histograms.TODAY).
BASELINE = "today"
NO_POOLED_GATE_LINE = (
    "the statewide check against past permits (the pooled backtest gate) has not run"
)


# V30 (WP1, B16): P(effect > T) per draw (D-3.16) with T read from protocol.yaml at
# run time, never a copy (lead decision 2026-11-16, Q2).
PROTOCOL = Path(__file__).resolve().parents[2] / "validation" / "protocol.yaml"


@dataclass(frozen=True)
class MeaningfulEffect:
    """protocol.yaml thresholds.meaningful_effect: per draw, T is share x that draw's
    today total, and at least min_homes for a county or district (D-3.16;
    `estimate`)."""

    share: float
    min_homes: float


def meaningful_effect(path: Path = PROTOCOL) -> MeaningfulEffect | None:
    """Return the meaningful-effect rule of protocol.yaml, or None when the file or
    the key is absent (then no Figure carries p_meaningful)."""
    if not path.is_file():
        return None
    # The one guarded YAML reader of the engine (b2p.rules: size, alias and depth
    # guards, libyaml scan); no module loads YAML on its own.
    thresholds = read_yaml(path).get("thresholds")
    rule = thresholds.get("meaningful_effect") if isinstance(thresholds, dict) else None
    if not isinstance(rule, dict) or not isinstance(rule.get("value"), dict):
        return None
    v = rule["value"]
    return MeaningfulEffect(
        share=float(v["share_of_today_5yr_total_per_draw"]),
        min_homes=float(v["min_homes_county_or_district"]),
    )


@dataclass(frozen=True)
class DiffStats:
    """The per-draw statistics of one difference Figure."""

    mean: float
    p_gt0: float
    p_meaningful: float | None
    threshold: float | None


def difference_stats(
    diff: npt.NDArray[np.float64],
    today: npt.NDArray[np.float64],
    effect: MeaningfulEffect | None,
    county: bool,
) -> DiffStats:
    """Return the mean, P(> 0) and P(effect > T) of a per-draw difference.

    Per draw T = share x today; a county or district also takes at least min_homes,
    the state does not (D-3.16, FI-16). threshold is the median per-draw T, the number
    a caption shows. The effect must be strictly more than T, and above 0 or T means
    past rqmc.sign_tol(today) (lead bug fix 2026-11-23: rounding noise is not a
    chance; the one rule of rqmc.summary and aggregate._snap, so se.json agrees)."""
    d = np.asarray(diff, dtype=np.float64)
    tol = rqmc.sign_tol(np.asarray(today, dtype=np.float64))
    p_meaningful: float | None = None
    threshold: float | None = None
    if effect is not None:
        t = effect.share * np.asarray(today, dtype=np.float64)
        if county:
            t = np.maximum(t, effect.min_homes)
        p_meaningful = float(np.mean(d - t > tol))
        threshold = float(np.median(t))
    return DiffStats(
        mean=float(np.mean(d)),
        p_gt0=float(np.mean(d > tol)),
        p_meaningful=p_meaningful,
        threshold=threshold,
    )


def _common(m: RunManifest, scenario: str) -> tuple[dict[str, Any], list[str]]:
    if m.run_hash is None or m.methods_ref is None:
        raise ValueError(
            f"refused: run {m.run_id} has no run_hash or methods_ref (written before "
            "V09); re-run it"
        )
    lines: list[str] = []
    rules = (m.rules_simulated or {}).get(scenario)
    if rules is not None:
        line = not_simulated_line(
            rules.approved, rules.not_simulated, sorted(rules.missing_columns)
        )
        if line is not None:
            lines.append(line)
        if rules.by_right:
            lines.append(BY_RIGHT_LINE)
        if rules.term_years is not None:
            lines.append(term_line(rules.term_years))
            lines.extend((EXEMPTION_LINE, AMI_LINE))
        if rules.scope is not None:
            lines.append(scope_line(rules.scope.model_dump()))
            lines.append(NEIGHBOURS_LINE)
        lines.extend(missing_column_lines(rules))
    lines.append(BAND_LINE)
    fields: dict[str, Any] = {
        "schema_version": SCHEMA_VERSION,
        "scenario": scenario,
        "stamp_scope": "difference",
        "side": None,
        "n_draws": m.draws,
        "units_basis": units_basis(m.horizon_years, difference=True),
        # The count predictive band (D-4.8(0)) is not fitted yet (D-3.17).
        "band_basis": "parameter_uncertainty_only",
        "stamp": "builder_response_not_backtested",
        "source_status": "simulated",
        "run_hash": m.run_hash,
        "methods_ref": m.methods_ref,
    }
    return fields, lines


P_MEANINGFUL_SCOPE_LINE = (
    "the chance it adds more than T is defined on five-year permits only (T is 1% of "
    "today's five-year permit total), so it is not shown for this outcome or horizon"
)


def _in_scope(m: RunManifest) -> bool:
    """D-3.16 defines T on today's five-year permit total (checker 2026-11-16)."""
    return m.outcome_metric == "permits_authorized" and m.horizon_years == 5


# V23 (lead pick B 2026-11-23, FI-26): why a difference Figure's chance SEs are None.
SE_NO_REPLICATES = (
    "SE pending: this run has no RQMC replicate rows (se.json), so the chances have "
    "no standard error"
)
SE_MISMATCH = (
    "SE pending: the run's replicate rows give another chance above T than this "
    "Figure, so that standard error is not shown"
)
SE_GT0_MISMATCH = (
    "SE pending: the run's replicate rows count another chance above zero than this "
    "Figure (they leave out rounding noise), so that standard error is not shown"
)
SE_NO_MEANINGFUL = (
    "SE pending: the run's replicate rows have no chance above T, so that chance has "
    "no standard error"
)
SeRows = Mapping[tuple[str, str | None], SeResult]


def _same(a: float | None, b: float | None) -> bool:
    return (a is None and b is None) or (
        a is not None and b is not None and abs(a - b) <= 1e-12
    )


def _chance_se(
    row: SeResult | None, p_gt0: float, p_meaningful: float | None
) -> dict[str, Any]:
    """The chance SEs of one difference Figure from its replicate row (D-4.7): each SE
    is copied only when the row's chance equals this Figure's, else it is None and
    se_p_note says why (the first reason when both are missing)."""
    if row is None:
        return {"se_p_note": SE_NO_REPLICATES}
    if row.no_estimate_reason is not None:
        return {"se_p_note": f"SE pending: {row.no_estimate_reason}"}
    out: dict[str, Any] = {}
    notes: list[str] = []
    if _same(row.p_gt0, p_gt0):
        out["se_p_gt0"] = row.se_p_gt0
    else:
        notes.append(SE_GT0_MISMATCH)
    if p_meaningful is not None:
        if row.p_meaningful is None:
            notes.append(SE_NO_MEANINGFUL)
        elif _same(row.p_meaningful, p_meaningful):
            out["se_p_meaningful"] = row.se_p_meaningful
        else:
            notes.append(SE_MISMATCH)
    if notes:
        out["se_p_note"] = notes[0]
    return out


def _stats(
    draws: OutcomeDraws | None,
    key: tuple[str, str],
    effect: MeaningfulEffect | None,
    county: bool,
    m: RunManifest,
    lines: list[str],
    se: SeRows | None = None,
) -> dict[str, Any]:
    """The per-draw fields of a difference Figure (V30 WP1), empty without draws.
    Outside five-year permits P(effect > T) is left unset and cannot_say says why.
    se: the run's replicate rows by (scenario, county or None), for the chance SEs."""
    if draws is None or key not in draws.diff:
        return {}
    if effect is not None and not _in_scope(m):
        effect = None
        lines.append(P_MEANINGFUL_SCOPE_LINE)
    st = difference_stats(draws.diff[key], draws.today[key], effect, county)
    row = None if se is None else se.get((key[0], key[1] if county else None))
    return {
        "mean": st.mean,
        "p_gt0": st.p_gt0,
        "p_meaningful": st.p_meaningful,
        **_chance_se(row, st.p_gt0, st.p_meaningful),
        "threshold": st.threshold,
        "threshold_rule": (
            None
            if effect is None
            else ThresholdRule(
                share=effect.share, min_homes=effect.min_homes if county else None
            )
        ),
    }


def _county_badges(proxy_zoning: bool | None, at_floor: bool) -> list[Badge]:
    """A county Figure's badges: proxy zoning, then the builder floor (lead F1)."""
    out: list[Badge] = ["proxy_zoning"] if proxy_zoning else []
    if at_floor:
        out.append(FLOOR_BADGE)
    return out


def county_figure(
    row: CountyResult,
    m: RunManifest,
    draws: OutcomeDraws | None = None,
    effect: MeaningfulEffect | None = None,
    se: SeRows | None = None,
) -> CountyFigure:
    """Return the difference Figure of one county result row of run m; with the run's
    per-draw outcomes it also carries mean, P(> 0) and P(effect > T), and with the
    run's builder floor (lead F1) its badge and label."""
    fields, lines = _common(m, row.scenario)
    if row.no_estimate_reason is None:
        fields.update(
            _stats(draws, (row.scenario, row.county_fips), effect, True, m, lines, se)
        )
    if row.backtest_pass is None:
        lines.append(NOT_BACKTESTED_LINE)
    if _far_recorded(m, row.scenario):
        lines.append(far_line([row.county_fips]))
    if row.scenario == ADU_BENCHMARK:
        mine = (m.adu_baseline or {}).get(row.county_fips)
        lines.append(adu_statement([] if mine is None else [mine]))
    rent = (m.set_aside_rent or {}).get(row.scenario, {}).get(row.county_fips)
    if rent is not None:
        lines.append(
            set_aside_rent_line(rent.parcels, rent.cap_below_market, rent.measured)
        )
    _no_backtest_yet(row.backtest_pass)
    return CountyFigure(
        **fields,
        level="county",
        county_fips=row.county_fips,
        median=row.median,
        p10=row.p10,
        p90=row.p90,
        no_value_reason=row.no_estimate_reason,
        backtest_pass=None,
        coverage_tier=row.coverage_tier,
        residential_parcels=row.residential_parcels,
        proxy_zoning=row.proxy_zoning,
        badges=_county_badges(row.proxy_zoning, m.builder_floor is not None),
        labels=[] if m.builder_floor is None else [m.builder_floor.label],
        cannot_say=lines,
    )


# The badge every 2.x difference Figure carries when its run sits at the builder-
# response floor (lead F1, 2026-11-22, D-1.39 (d); vocab badge group).
FLOOR_BADGE: Badge = "builder_response_at_floor"


# V28b (lead 2026-11-22, low): what one unit of a run's outcome metric counts.
METRIC_UNIT = {
    "permits_authorized": "homes permitted",
    "completions": "homes completed",
    "stock": "homes in the stock",
}


def metric_unit(metric: str, horizon: int) -> str:
    """The unit of a run's metric over its horizon ("homes permitted in five
    years"); an unknown metric is named as it is."""
    years = _YEARS.get(horizon, str(horizon))
    return f"{METRIC_UNIT.get(metric, metric)} in {years} years"


def uncapped_line(delta: Any, bill: Any, today: Any, unit: str) -> str:
    """The cannot_say line of a 2.x state Figure's uncapped supply potential (team
    lead decision 2026-11-22): bill minus today before the demand ceiling, paired by
    draw, and each side's level, in the run's unit (metric_unit; V28b, never a fixed
    "five-year homes"). Each band is a Level or its dict."""

    def band(x: Any) -> str:
        v = x if isinstance(x, dict) else x.model_dump()
        return f"{v['median']:,.0f} (80% interval {v['p10']:,.0f} to {v['p90']:,.0f})"

    return (
        "uncapped supply potential (before the demand ceiling): bill minus today "
        f"{band(delta)} {unit}; bill {band(bill)}, today {band(today)}"
    )


def state_figure(
    row: StateResult,
    counties: Sequence[CountyResult],
    m: RunManifest,
    draws: OutcomeDraws | None = None,
    effect: MeaningfulEffect | None = None,
    se: SeRows | None = None,
) -> StateFigure:
    """Return the difference Figure of one state result row, given its county rows."""
    fields, lines = _common(m, row.scenario)
    fields.update(_stats(draws, (row.scenario, STATE), effect, False, m, lines, se))
    if not row.pooled_gate_passed:
        lines.append(NO_POOLED_GATE_LINE)
    if _far_recorded(m, row.scenario):
        lines.append(far_line([c.county_fips for c in counties]))
    if row.scenario == ADU_BENCHMARK:
        lines.append(adu_statement(list((m.adu_baseline or {}).values())))
    rents = (m.set_aside_rent or {}).get(row.scenario)
    if rents:
        lines.append(state_set_aside_rent_line(rents))
    if row.excluded_counties:
        lines.append(
            f"{len(row.excluded_counties)} counties have no estimate and are left out "
            f"of this total: {', '.join(row.excluded_counties)}"
        )
    left_out = set(row.excluded_counties)
    estimated = [c for c in counties if c.county_fips not in left_out]
    tiers: dict[CoverageTier, int] = {}
    for c in counties:
        tiers[c.coverage_tier] = tiers.get(c.coverage_tier, 0) + 1
    shared = {c.coverage_tier for c in estimated}
    # A state has no tier of its own: it takes its estimated counties' tier when they
    # all share one, else not_computed; tier_counts gives the whole spread (D-3.18).
    tier: CoverageTier = shared.pop() if len(shared) == 1 else "not_computed"
    labels: list[str] = []
    if row.demand_limited_label is not None:
        labels.append(row.demand_limited_label)
    if m.builder_floor is not None:  # lead F1 (2026-11-22, D-1.39 (d))
        labels.append(m.builder_floor.label)
    if (
        row.uncapped_delta is not None
        and row.uncapped_bill is not None
        and (row.uncapped_today is not None)
    ):
        lines.append(
            uncapped_line(
                row.uncapped_delta,
                row.uncapped_bill,
                row.uncapped_today,
                metric_unit(m.outcome_metric, m.horizon_years),
            )  # fmt: skip
        )
    return StateFigure(
        **fields,
        level="state",
        labels=labels,
        badges=[] if m.builder_floor is None else [FLOOR_BADGE],
        ceiling_binding=row.demand_limited,
        median=row.median,
        p10=row.p10,
        p90=row.p90,
        pooled_gate_passed=_not_passed(row.pooled_gate_passed),
        coverage_tier=tier,
        tier_counts=dict(sorted(tiers.items())),
        estimated_counties=[c.county_fips for c in estimated],
        excluded_counties=list(row.excluded_counties),
        excluded_parcel_share=row.excluded_parcel_share,
        cannot_say=lines,
    )


def baseline_figure(
    m: RunManifest, counties: Sequence[CountyResult], draws: OutcomeDraws
) -> StateFigure:
    """Return the state level Figure of today's shared baseline (D-3.9: always
    reported, whatever the gate): today's homes over the counties estimated in every
    scenario. It carries no backtest stamp until the six-origin backtest runs (V26)."""
    fields, lines = _common(m, BASELINE)
    today = draws.today[(BASELINE, STATE)]
    median, p10, p90 = _band(today)
    kept = {c for (s, c) in draws.today if s == BASELINE and c != STATE}
    rows = {c.county_fips: c for c in counties}
    excluded = sorted(set(rows) - kept)
    parcels = sum(r.residential_parcels for r in rows.values())
    tiers: dict[CoverageTier, int] = {}
    for c in sorted(rows):
        tiers[rows[c].coverage_tier] = tiers.get(rows[c].coverage_tier, 0) + 1
    shared = {rows[c].coverage_tier for c in kept if c in rows}
    tier: CoverageTier = shared.pop() if len(shared) == 1 else "not_computed"
    fields.update(
        stamp_scope="level",
        side="today",
        units_basis=units_basis(m.horizon_years, difference=False),
        stamp=None,
        mean=float(np.mean(today)),
    )
    return StateFigure(
        **fields,
        level="state",
        median=median,
        p10=p10,
        p90=p90,
        pooled_gate_passed=False,
        coverage_tier=tier,
        tier_counts=dict(sorted(tiers.items())),
        estimated_counties=sorted(kept),
        excluded_counties=excluded,
        excluded_parcel_share=(
            sum(rows[c].residential_parcels for c in excluded) / parcels
            if parcels
            else None
        ),
        cannot_say=[*lines, BASELINE_NOT_BACKTESTED_LINE, NO_POOLED_GATE_LINE],
    )


def _band(x: npt.NDArray[np.float64]) -> tuple[float, float, float]:
    """The median, p10 and p90 of draws, as b2p.aggregate bands them."""
    q = np.maximum.accumulate(np.percentile(x, [10.0, 50.0, 90.0])) + 0.0
    return float(q[1]), float(q[0]), float(q[2])


def answers(
    m: RunManifest,
    state: Sequence[StateResult],
    counties: Sequence[CountyResult],
    draws: OutcomeDraws | None = None,
    effect: MeaningfulEffect | None = None,
    se: Sequence[SeResult] | None = None,
) -> AnswersFile:
    """Return the answers file of run m: with per-draw outcomes, first the stamped
    state baseline Figure, then per scenario its state Figure and county Figures, in
    scenario and county order. se: the run's RQMC replicate rows (se.json), for the
    chance SEs of the difference Figures (V23, FI-26); None: they say SE pending."""
    rows = None if se is None else {(r.scenario, r.county_fips): r for r in se}
    if m.methods is None or m.methods_ref is None or m.run_hash is None:
        raise ValueError(f"refused: run {m.run_id} has no methods map or methods_ref")
    figures: list[Figure] = []
    if draws is not None and (BASELINE, STATE) in draws.today:
        one = {c.county_fips: c for c in counties}
        figures.append(Figure(baseline_figure(m, list(one.values()), draws)))
    for row in state:
        own = [c for c in counties if c.scenario == row.scenario]
        figures.append(Figure(state_figure(row, own, m, draws, effect, rows)))
        figures.extend(Figure(county_figure(c, m, draws, effect, rows)) for c in own)
    return AnswersFile(
        schema_version=SCHEMA_VERSION,
        run_hash=m.run_hash,
        methods=m.methods,
        methods_ref=m.methods_ref,
        figures=figures,
    )


def answers_from_run(run_dir: Path, protocol: Path = PROTOCOL) -> AnswersFile:
    """Return the answers of a simulation run folder (manifest, state, counties and,
    from V30, its per-draw outcomes), with T read from protocol at call time."""

    def read(name: str) -> Any:
        return json.loads((run_dir / name).read_text(encoding="utf-8"))

    m = RunManifest.model_validate(read("manifest.json"))
    state = [StateResult.model_validate(r) for r in read("state.json")]
    counties = [CountyResult.model_validate(r) for r in read("counties.json")]
    # V23: the replicate rows of a 2.x run; a run without se.json gets SE pending.
    se = (
        [SeResult.model_validate(r) for r in read("se.json")]
        if (run_dir / "se.json").is_file()
        else None
    )
    return answers(
        m, state, counties, read_outcome_draws(run_dir), meaningful_effect(protocol), se
    )
