"""This module defines the assumption set model, its loader, its hash and its core keys.

An assumption set holds the cost, finance and take-up inputs with their uncertainty.
Session 01 made it so the pro forma and simulation steps read one checked contract.
Session 02 added keys_citing, which names the keys whose source is a given layer.
Session 05 added SIMULATION_KEYS, the simulation settings the set must hold.
Session 06 split the take-up rate in three keys (one per option group) whose
distribution, lognormal_bounds, is set by its 10th and 90th percentiles. WP3 added
CALIBRATION_KEYS, the backtest window a reviewer may change.
"""

from pathlib import Path
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, model_validator

from b2p.fields import Step
from b2p.rules import Semver, Slug, content_hash, read_yaml

_STRICT = ConfigDict(extra="forbid", allow_inf_nan=False, frozen=True)

CORE_KEYS: tuple[str, ...] = (
    "hard_cost_per_sqft",
    "soft_cost_share",
    "builder_margin",
    "cap_rate",
    "interest_rate",
    "rent_premium_new_build",
    "take_up_rate_adu",
    "take_up_rate_missing_middle",
    "take_up_rate_multifamily",
    "take_up_ramp",
    "completion_lag_years_adu",
    "completion_lag_years_missing_middle",
    "completion_lag_years_multifamily",
    "local_veto_probability",
    "demand_ceiling_enabled",
)

# Simulation settings (Session 05); their values live only in the assumption set.
SIMULATION_KEYS: tuple[str, ...] = (
    "histogram_bins",
    "option_choice_max_surplus",
    "simulation_draws",
    "simulation_draws_max",
    "simulation_seed",
    "veto_expected_value",
    "no_estimate_county_share",
    "simulation_horizon_years",
    "simulation_counties_per_chunk",
    "parcels_per_chunk",  # Session V06 (D-2.5): parcels per memory chunk
)

# Calibration settings (Session 06 WP3): the years of the Census permits backtest.
CALIBRATION_KEYS: tuple[str, ...] = (
    "backtest_first_year",
    "backtest_last_year",
)

Key = Annotated[str, StringConstraints(pattern=r"^[a-z][a-z0-9_]*$")]


class Fixed(BaseModel):
    model_config = _STRICT

    kind: Literal["fixed"] = "fixed"


class LognormalPct(BaseModel):
    """Log-space standard deviation, times 100."""

    model_config = _STRICT

    kind: Literal["lognormal_pct"]
    spread_pct: float = Field(gt=0)


class NormalAbs(BaseModel):
    """Absolute standard deviation, in the value's own unit."""

    model_config = _STRICT

    kind: Literal["normal_abs"]
    spread: float = Field(gt=0)


class Uniform(BaseModel):
    model_config = _STRICT

    kind: Literal["uniform"]
    low: float
    high: float

    @model_validator(mode="after")
    def _low_below_high(self) -> "Uniform":
        if not self.low < self.high:
            raise ValueError("uniform low must be below high")
        return self


class LognormalBounds(BaseModel):
    """A lognormal set by its 10th (p10) and 90th (p90) percentiles.

    The bounds are checked by Assumption, so a refusal names the key: both above 0,
    p10 below p90, and the value (the deterministic figure) inside [p10, p90].
    """

    model_config = _STRICT

    kind: Literal["lognormal_bounds"]
    p10: float
    p90: float


Distribution = Annotated[
    Fixed | LognormalPct | NormalAbs | Uniform | LognormalBounds,
    Field(discriminator="kind"),
]


class AssumptionSource(BaseModel):
    model_config = _STRICT

    kind: Literal["layer", "citation", "estimate"]
    ref: str | None = None
    verified: bool = False

    @model_validator(mode="after")
    def _source_is_honest(self) -> "AssumptionSource":
        if self.kind == "estimate" and self.verified:
            raise ValueError("an estimate source must have verified false")
        if self.kind in ("layer", "citation") and not (self.ref or "").strip():
            raise ValueError(f"a {self.kind} source needs a non-blank ref")
        return self


class Assumption(BaseModel):
    model_config = _STRICT

    key: Key
    value: bool | float | list[float]
    unit: str
    step: Step
    source: AssumptionSource
    distribution: Distribution = Fixed()
    note: str | None = None

    @model_validator(mode="after")
    def _value_fits_distribution(self) -> "Assumption":
        dist = self.distribution
        if dist.kind == "fixed":
            return self
        value = self.value
        if isinstance(value, bool) or not isinstance(value, float | int):
            raise ValueError(
                f"{self.key}: a {dist.kind} distribution needs a scalar number value"
            )
        if isinstance(dist, LognormalPct) and value <= 0:
            raise ValueError(f"{self.key}: a lognormal_pct value must be above 0")
        if isinstance(dist, LognormalBounds):
            if not (dist.p10 > 0 and dist.p90 > 0):
                raise ValueError(
                    f"{self.key}: lognormal_bounds p10 and p90 must be above 0, got "
                    f"{dist.p10} and {dist.p90}"
                )
            if not dist.p10 < dist.p90:
                raise ValueError(
                    f"{self.key}: lognormal_bounds p10 ({dist.p10}) must be below p90 "
                    f"({dist.p90})"
                )
            if not dist.p10 <= value <= dist.p90:
                raise ValueError(
                    f"{self.key}: value {value} must lie inside the lognormal_bounds "
                    f"[{dist.p10}, {dist.p90}]"
                )
        if isinstance(dist, Uniform) and not dist.low <= value <= dist.high:
            raise ValueError(
                f"{self.key}: value {value} must lie inside the uniform bounds "
                f"[{dist.low}, {dist.high}]"
            )
        return self


class AssumptionSet(BaseModel):
    model_config = _STRICT

    id: Slug
    version: Semver
    title: str
    assumptions: list[Assumption] = Field(min_length=1)

    @model_validator(mode="after")
    def _keys_unique(self) -> "AssumptionSet":
        seen: set[str] = set()
        for item in self.assumptions:
            if item.key in seen:
                raise ValueError(f"duplicate assumption key: {item.key}")
            seen.add(item.key)
        return self


def load_assumptions(path: Path) -> AssumptionSet:
    """Read and validate one assumption set; raise YamlError or ValidationError."""
    return AssumptionSet.model_validate(read_yaml(path))


def assumptions_hash(s: AssumptionSet) -> str:
    """Return the hash of the validated set, ignoring key order and comments."""
    return content_hash(s.model_dump(mode="json"))


def stochastic_keys(s: AssumptionSet) -> list[str]:
    """Return keys with a non-fixed distribution in file order, the simulation order."""
    return [a.key for a in s.assumptions if a.distribution.kind != "fixed"]


def missing_core_keys(s: AssumptionSet) -> list[str]:
    """Return the core keys the set lacks, in CORE_KEYS order."""
    present = {a.key for a in s.assumptions}
    return [key for key in CORE_KEYS if key not in present]


def keys_citing(layer_id: str, folder: Path) -> list[str]:
    """Return the keys in folder/*.yaml whose source is this layer, in file order.

    It reads the raw YAML so a set that fails validation still names its citations.
    """
    keys: list[str] = []
    for path in sorted(folder.glob("*.yaml")):
        items = read_yaml(path).get("assumptions")
        for item in items if isinstance(items, list) else []:
            source = item.get("source") if isinstance(item, dict) else None
            if (
                isinstance(source, dict)
                and source.get("kind") == "layer"
                and source.get("ref") == layer_id
                and item.get("key") not in keys
            ):
                keys.append(str(item.get("key")))
    return keys
