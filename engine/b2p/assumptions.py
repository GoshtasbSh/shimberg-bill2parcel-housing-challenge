"""This module defines the assumption set model, its loader, its hash and its core keys.

An assumption set holds the cost, finance and take-up inputs with their uncertainty.
Session 01 made it so the pro forma and simulation steps read one checked contract.
Session 02 added keys_citing, which names the keys whose source is a given layer.
Session 05 added SIMULATION_KEYS, the simulation settings the set must hold.
Session 06 split the take-up rate in three keys (one per option group) whose
distribution, lognormal_bounds, is set by its 10th and 90th percentiles. WP3 added
CALIBRATION_KEYS, the backtest window a reviewer may change. Session V21 added the
major version rule (D-4.10, TL7): a 2.x set is the fitted-hazard set, and the keys of
RETIRED_IN_2 (take-up, ramp, veto and the two method switches, A2-M1) are refused in it.
"""

import hashlib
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

# V21 (D-4.10, TL7; A2-M1): keys a 2.x set never carries. The fitted hazard holds the
# take-up and the local veto (alpha is fitted on observed permits, D-1.1), so these
# keys would count them twice; the two booleans became b2p.methods slots, whose 2.x
# value is the pre-registered default map. A 1.x set keeps them, so old runs
# reproduce by their version.
RETIRED_IN_2: tuple[str, ...] = (
    "take_up_rate_adu",
    "take_up_rate_missing_middle",
    "take_up_rate_multifamily",
    "take_up_ramp",
    "local_veto_probability",
    "veto_expected_value",
    "option_choice_max_surplus",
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
    # V21: the 1.x set a 2.x set was derived from, "<id> <version> sha256 <hex>"
    # (derive_v2); None in a 1.x set, where it is left out of assumptions_hash.
    derived_from: str | None = None

    @model_validator(mode="after")
    def _keys_unique(self) -> "AssumptionSet":
        seen: set[str] = set()
        for item in self.assumptions:
            if item.key in seen:
                raise ValueError(f"duplicate assumption key: {item.key}")
            seen.add(item.key)
        return self

    @model_validator(mode="after")
    def _no_retired_key_in_2(self) -> "AssumptionSet":
        if int(self.version.split(".")[0]) >= 2:
            kept = [a.key for a in self.assumptions if a.key in RETIRED_IN_2]
            if kept:
                raise ValueError(
                    f"refused: assumption set {self.id} {self.version} carries "
                    f"{', '.join(kept)}, retired in major version 2 (D-4.10: the "
                    "fitted hazard holds take-up and veto; the method switches are "
                    "b2p.methods slots)"
                )
        return self


def major(s: AssumptionSet) -> int:
    """Return the major version of the set: 1 is the break-even and take-up path, 2
    the fitted hazard (D-4.10)."""
    return int(s.version.split(".")[0])


V2_VERSION = "2.0.0"
V2_HEADER = (
    "# Florida assumption set 2.0.0 (the fitted hazard, Session V21) for the pro forma "
    "and hazard steps, third quarter 2026."
)
V2_CHANGELOG = (
    "# 2.0.0 (Session V21 WP1, 2026-11-15, D-4.10, D-4.7,"
    " TL4 and TL7 approved 2026-11-15) is the",
    "# fitted-hazard set: the run path is P = logistic(alpha"
    " + shock + beta x g) per atom (D-1.1), with",
    "# alpha and beta read from the fitted-parameter file"
    " validation/fitted/<fips>-<sha>.json. It retires",
    "# take_up_rate_adu, take_up_rate_missing_middle,"
    " take_up_rate_multifamily, take_up_ramp,",
    "# local_veto_probability and veto_expected_value"
    " (alpha fitted on observed permits already holds",
    "# take-up and veto) and the switches option_choice_max_surplus"
    " and demand_ceiling_enabled (now",
    "# b2p.methods slots at their pre-registered defaults,"
    " A2-M1); simulation_draws becomes 1024 (16 x 64).",
    "# The 1.x file fl-2026q3.yaml stays as it is, so"
    " every old run reproduces by its version; this",
    "# file is derived from the latest 1.x by b2p.assumptions.derive_v2"
    " (a test keeps them equal).",
)
V2_DRAWS_NOTE = (
    '    note: "design choice (D-4.7, TL4 approved 2026-11-15): 16 independent '
    "scrambled Sobol replicates of 64 points, 1,024 draws, so every replicate keeps "
    "Sobol balance and the standard errors come from the replicate spread; a 2.x run "
    "takes only "
    '16 x 2^k draws (k >= 2)"'
)


def derive_v2(v1_text: str) -> str:
    """Return the 2.x assumption file derived from the latest 1.x file text (V21):
    the retired keys dropped, version 2.0.0, derived_from naming the 1.x id, version
    and sha256 of the text, simulation_draws 1024 with its note, the header and the
    2.0.0 changelog lines; every other line kept as it is."""
    head, body = v1_text.split("\nassumptions:\n", 1)
    entries = body.split("\n  - key: ")
    if not entries[0].startswith("  - key: "):
        raise ValueError("the 1.x file must start its list with '  - key: '")
    entries[0] = entries[0][len("  - key: ") :]
    kept: list[str] = []
    for entry in entries:
        key = entry.split("\n", 1)[0].strip()
        if key in RETIRED_IN_2:
            continue
        if key == "simulation_draws":
            lines = entry.split("\n")
            for i, line in enumerate(lines):
                if line.startswith("    value: "):
                    lines[i] = "    value: 1024"
                elif line.startswith("    note: "):
                    lines[i] = V2_DRAWS_NOTE
            entry = "\n".join(lines)
        kept.append(entry)
    lines = head.split("\n")
    lines[0] = V2_HEADER
    at = next(i for i, line in enumerate(lines) if line.startswith("id: "))
    lines[at:at] = list(V2_CHANGELOG)
    v1_id = next(x for x in lines if x.startswith("id: "))[len("id: ") :].strip()
    v1_version = next(x for x in lines if x.startswith("version: "))
    v1_version = v1_version[len("version: ") :].strip()
    sha = hashlib.sha256(v1_text.encode("utf-8")).hexdigest()
    out: list[str] = []
    for line in lines:
        if line.startswith("version: "):
            out += [
                f"version: {V2_VERSION}",
                f'derived_from: "{v1_id} {v1_version} sha256 {sha}"',
            ]
        else:
            out.append(line)
    lines = out
    return "\n".join(lines) + "\nassumptions:\n  - key: " + "\n  - key: ".join(kept)


def load_assumptions(path: Path) -> AssumptionSet:
    """Read and validate one assumption set; raise YamlError or ValidationError."""
    return AssumptionSet.model_validate(read_yaml(path))


def assumptions_hash(s: AssumptionSet) -> str:
    """Return the hash of the validated set, ignoring key order and comments."""
    exclude = {"derived_from"} if s.derived_from is None else None
    return content_hash(s.model_dump(mode="json", exclude=exclude))


def stochastic_keys(s: AssumptionSet) -> list[str]:
    """Return keys with a non-fixed distribution in file order, the simulation order."""
    return [a.key for a in s.assumptions if a.distribution.kind != "fixed"]


def missing_core_keys(s: AssumptionSet) -> list[str]:
    """Return the core keys the set lacks, in CORE_KEYS order (a 2.x set needs none of
    RETIRED_IN_2)."""
    present = {a.key for a in s.assumptions}
    skip = set(RETIRED_IN_2) if major(s) >= 2 else set()
    return [key for key in CORE_KEYS if key not in present and key not in skip]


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
