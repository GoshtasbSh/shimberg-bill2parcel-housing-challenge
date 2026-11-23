"""This module lists every rule field the engine knows.

Each field carries its value type, unit and the engine step that reads it.
Session 01 made it so rules, assumptions and manifests share one field registry.
"""

from typing import Literal

from pydantic import BaseModel, ConfigDict

Step = Literal["scope", "eligibility", "envelope", "pro_forma", "take_up"]
ValueType = Literal["bool", "int", "number", "date", "text"]


class FieldSpec(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False, frozen=True)

    name: str
    value_type: ValueType
    unit: str
    step: Step
    description: str
    # Session V19: False for fields added after the compiler prompt extract-v2, so
    # that prompt (and its committed NaviGator recordings) stays byte-identical; the
    # compiler proposes these fields only after a prompt version bump.
    in_prompt: bool = True


def _spec(
    name: str, value_type: ValueType, unit: str, step: Step, description: str
) -> FieldSpec:
    return FieldSpec(
        name=name, value_type=value_type, unit=unit, step=step, description=description
    )


_SPECS = [
    _spec(
        "adu_allowed_by_right",
        "bool",
        "none",
        "eligibility",
        "An accessory dwelling unit is allowed without a discretionary hearing.",
    ),
    _spec(
        "adu_min_size_sqft",
        "number",
        "sqft",
        "envelope",
        "Allowed accessory dwelling unit size may not be capped below this floor area.",
    ),
    _spec(
        "adu_parking_spaces",
        "number",
        "spaces per ADU",
        "pro_forma",
        "Parking spaces required for each accessory dwelling unit.",
    ),
    _spec(
        "mm_max_units",
        "int",
        "units per lot",
        "envelope",
        "Most dwelling units allowed on one lot under the missing middle rule.",
    ),
    _spec(
        "mm_max_stories",
        "int",
        "stories",
        "envelope",
        "Most stories allowed for missing middle housing.",
    ),
    _spec(
        "min_lot_per_unit_sqft",
        "number",
        "sqft per unit",
        "envelope",
        "Smallest lot area that may be required for each dwelling unit.",
    ),
    _spec(
        "transit_distance_m",
        "number",
        "m",
        "envelope",
        "Distance from a qualifying transit stop within which the rule applies.",
    ),
    _spec(
        "transit_density_du_per_acre",
        "number",
        "du per acre",
        "envelope",
        "Residential density allowed near qualifying transit.",
    ),
    _spec(
        "transit_max_units",
        "int",
        "units per lot",
        "envelope",
        "Most dwelling units allowed on one lot near qualifying transit.",
    ),
    _spec(
        "transit_max_stories",
        "int",
        "stories",
        "envelope",
        "Most stories allowed near qualifying transit.",
    ),
    _spec(
        "parking_min_per_unit",
        "number",
        "spaces per unit",
        "pro_forma",
        "Fewest parking spaces that may be required for each dwelling unit.",
    ),
    _spec(
        "fee_per_unit_usd",
        "number",
        "USD per unit",
        "pro_forma",
        "Impact or permit fee charged for each dwelling unit.",
    ),
    _spec(
        "fee_multiplier",
        "number",
        "ratio",
        "pro_forma",
        "Factor applied to the baseline per-unit fee.",
    ),
    _spec(
        "affordability_share",
        "number",
        "ratio",
        "eligibility",
        "Share of units that must be income restricted to qualify.",
    ),
    _spec(
        "income_cap_ami_pct",
        "number",
        "percent of AMI",
        "eligibility",
        "Income cap for restricted units, as a percent of area median income.",
    ),
    _spec(
        "affordability_term_years",
        "int",
        "years",
        "eligibility",
        "Years the income restriction must stay in place.",
    ),
    _spec(
        "max_density_du_per_acre",
        "number",
        "du per acre",
        "envelope",
        "Highest residential density allowed.",
    ),
    _spec(
        "lot_coverage_max",
        "number",
        "ratio",
        "envelope",
        "Largest share of the lot that buildings may cover.",
    ),
    _spec(
        "height_max_stories",
        "int",
        "stories",
        "envelope",
        "Most stories allowed.",
    ),
    _spec(
        "exempt_critical_state_concern",
        "bool",
        "none",
        "scope",
        "Parcels in an area of critical state concern are outside the rule.",
    ),
    _spec(
        "exempt_historic",
        "bool",
        "none",
        "eligibility",
        "Historic parcels or districts are excluded from the rule.",
    ),
    _spec(
        "exempt_flood_zone",
        "bool",
        "none",
        "eligibility",
        "Parcels in a flood zone are excluded from the rule.",
    ),
    _spec(
        "approval_by_right",
        "bool",
        "none",
        "take_up",
        "Qualifying projects are approved administratively without a public hearing.",
    ),
    _spec(
        "effective_date",
        "date",
        "none",
        "scope",
        "Date the rule takes effect.",
    ),
    _spec(
        "sunset_date",
        "date",
        "none",
        "scope",
        "Date the rule stops applying.",
    ),
    # D-1.27 (Session V19): the Live Local parking cut. resolve folds these into
    # parking_min_per_unit; the pro forma never reads them. Not in the extract-v2
    # prompt (FieldSpec.in_prompt).
    _spec(
        "parking_reduction_share",
        "number",
        "ratio",
        "pro_forma",
        "Share cut from the parking minimum on request where a cut condition holds.",
    ),
    _spec(
        "parking_cut_transit_m",
        "number",
        "m",
        "pro_forma",
        "Walking distance to a transit stop or hub within which the parking cut holds.",
    ),
    _spec(
        "parking_reduction_available_parking_distance_ft",
        "number",
        "ft",
        "pro_forma",
        "Distance to available parking within which the parking cut holds.",
    ),
    _spec(
        "parking_eliminated_tod_mixed_use",
        "bool",
        "none",
        "pro_forma",
        "Parking minimums are eliminated for mixed-use residential in a TOD area.",
    ),
    _spec(
        "tod_requires_mixed_use",
        "bool",
        "none",
        "pro_forma",
        "A development in a transit-oriented area must be mixed-use residential.",
    ),
]

_ENGINE_ONLY = frozenset(
    {
        "parking_reduction_share",
        "parking_cut_transit_m",
        "parking_reduction_available_parking_distance_ft",
        "parking_eliminated_tod_mixed_use",
        "tod_requires_mixed_use",
    }
)
_SPECS = [
    s.model_copy(update={"in_prompt": False}) if s.name in _ENGINE_ONLY else s
    for s in _SPECS
]
REGISTRY: dict[str, FieldSpec] = {spec.name: spec for spec in _SPECS}

# Registered fields the run path never reads, with the reason (V25 sb1730 trace, lead
# decision 2026-11-22): a rule on one is recorded but not simulated (A2-2) and is no
# clause lever.
NOT_READ: dict[str, str] = {
    "affordability_term_years": (
        "the set-aside is valued as a perpetual rent mix in a cap-rate residual "
        "(D-1.21, b2p.setaside.blended_rent); the restriction term enters no number"
    ),
}


def is_known_field(name: str) -> bool:
    """Return True when the name is an exact registry key."""
    return name in REGISTRY


def field_spec(name: str) -> FieldSpec | None:
    """Return the spec for a known field, or None when the name is not registered."""
    return REGISTRY.get(name)
