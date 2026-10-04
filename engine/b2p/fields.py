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
]

REGISTRY: dict[str, FieldSpec] = {spec.name: spec for spec in _SPECS}


def is_known_field(name: str) -> bool:
    """Return True when the name is an exact registry key."""
    return name in REGISTRY


def field_spec(name: str) -> FieldSpec | None:
    """Return the spec for a known field, or None when the name is not registered."""
    return REGISTRY.get(name)
