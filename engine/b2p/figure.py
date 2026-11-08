"""This module defines the Figure, the one schema of every number Bill2Parcel shows
(ARCH-17, 06-DESIGN D-3.5), and the answers file that holds a run's Figures.

Session V09 made it. A Figure is a state or county Figure (the `level` key), carries
the vocabulary-typed status fields of b2p.vocab, the gate fields the app checks before
it renders (pooled_gate_passed, backtest_pass, coverage_tier) and cannot_say, which is
never empty. `b2p schemas export` writes figure.v1.json from these models; the app's
figure.ts and the API's Figure component are generated from that one file.
"""

import json
from collections.abc import Sequence
from pathlib import Path
from typing import Annotated, Any, Literal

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

from b2p.manifests import (
    CountyFips,
    CountyResult,
    RecordedRule,
    RunManifest,
    StateResult,
)
from b2p.rules import Hex64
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
SCHEMA_VERSION = "1.0.0"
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
    threshold: float | None = None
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

    @field_validator("pooled_gate_passed", mode="before")
    @classmethod
    def _gate_is_a_bool(cls, value: object) -> object:
        # Literal[False] alone takes 0 (0 == False); the schema and ajv take only false.
        if not isinstance(value, bool):
            raise ValueError("pooled_gate_passed is a JSON boolean")
        return value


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
    approved: Sequence[str], not_simulated: Sequence[RecordedRule]
) -> str | None:
    """Return "k of n approved rules change the simulation; m are recorded but not
    simulated: <rule id, field, clause>; ...", or None when every rule is simulated.

    The wording says only that the model does not simulate those clauses, never that
    they have no effect.
    """
    if not not_simulated:
        return None
    n, m = len(approved), len(not_simulated)
    verb = "is" if m == 1 else "are"
    names = "; ".join(f"{r.id}, {r.field}, {r.clause}" for r in not_simulated)
    return (
        f"{n - m} of {n} approved rules change the simulation; {m} {verb} recorded "
        f"but not simulated: {names}"
    )


BAND_LINE = (
    "the 80% band shows parameter uncertainty only; the year-to-year noise of permit "
    "counts is not in it"
)
NOT_BACKTESTED_LINE = "this county's baseline is not yet checked against past permits"
NO_POOLED_GATE_LINE = (
    "the statewide check against past permits (the pooled backtest gate) has not run"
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
        line = not_simulated_line(rules.approved, rules.not_simulated)
        if line is not None:
            lines.append(line)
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


def county_figure(row: CountyResult, m: RunManifest) -> CountyFigure:
    """Return the difference Figure of one county result row of run m."""
    fields, lines = _common(m, row.scenario)
    if row.backtest_pass is None:
        lines.append(NOT_BACKTESTED_LINE)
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
        badges=["proxy_zoning"] if row.proxy_zoning else [],
        cannot_say=lines,
    )


def state_figure(
    row: StateResult, counties: Sequence[CountyResult], m: RunManifest
) -> StateFigure:
    """Return the difference Figure of one state result row, given its county rows."""
    fields, lines = _common(m, row.scenario)
    if not row.pooled_gate_passed:
        lines.append(NO_POOLED_GATE_LINE)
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
    return StateFigure(
        **fields,
        level="state",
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


def answers(
    m: RunManifest, state: Sequence[StateResult], counties: Sequence[CountyResult]
) -> AnswersFile:
    """Return the answers file of run m: a state Figure per scenario, then its
    county Figures, in scenario and county order."""
    if m.methods is None or m.methods_ref is None or m.run_hash is None:
        raise ValueError(f"refused: run {m.run_id} has no methods map or methods_ref")
    figures: list[Figure] = []
    for row in state:
        own = [c for c in counties if c.scenario == row.scenario]
        figures.append(Figure(state_figure(row, own, m)))
        figures.extend(Figure(county_figure(c, m)) for c in own)
    return AnswersFile(
        schema_version=SCHEMA_VERSION,
        run_hash=m.run_hash,
        methods=m.methods,
        methods_ref=m.methods_ref,
        figures=figures,
    )


def answers_from_run(run_dir: Path) -> AnswersFile:
    """Return the answers of a simulation run folder (manifest, state and counties)."""

    def read(name: str) -> Any:
        return json.loads((run_dir / name).read_text(encoding="utf-8"))

    m = RunManifest.model_validate(read("manifest.json"))
    state = [StateResult.model_validate(r) for r in read("state.json")]
    counties = [CountyResult.model_validate(r) for r in read("counties.json")]
    return answers(m, state, counties)
