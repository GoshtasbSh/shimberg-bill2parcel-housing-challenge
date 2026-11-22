# These tests check the engine field registry and what each rule field means.
# Session 01 made them; each test checks one behavior of b2p.fields.
from b2p.fields import REGISTRY, field_spec, is_known_field

MASTER_PLAN_FIELDS = [
    "adu_allowed_by_right",
    "adu_min_size_sqft",
    "adu_parking_spaces",
    "mm_max_units",
    "mm_max_stories",
    "min_lot_per_unit_sqft",
    "transit_distance_m",
    "transit_density_du_per_acre",
    "transit_max_units",
    "transit_max_stories",
    "parking_min_per_unit",
    "fee_per_unit_usd",
    "fee_multiplier",
    "affordability_share",
    "income_cap_ami_pct",
    "affordability_term_years",
    "max_density_du_per_acre",
    "lot_coverage_max",
    "height_max_stories",
    "exempt_critical_state_concern",
    "exempt_historic",
    "exempt_flood_zone",
    "approval_by_right",
    "effective_date",
    "sunset_date",
]


# Session V19 (D-1.27): the Live Local parking-cut fields, after the plan's list.
V19_FIELDS = [
    "parking_reduction_share",
    "parking_cut_transit_m",
    "parking_reduction_available_parking_distance_ft",
    "parking_eliminated_tod_mixed_use",
    "tod_requires_mixed_use",
]


def test_registry_holds_every_field_named_in_master_plan_section_4() -> None:
    assert list(REGISTRY) == MASTER_PLAN_FIELDS + V19_FIELDS


def test_every_field_has_type_unit_and_consumer_step() -> None:
    for name, spec in REGISTRY.items():
        assert spec.name == name
        assert spec.value_type in {"bool", "int", "number", "date", "text"}
        assert spec.unit
        assert spec.step in {"scope", "eligibility", "envelope", "pro_forma", "take_up"}
        assert spec.description


def test_known_field_is_reported_known() -> None:
    assert is_known_field("adu_min_size_sqft")


def test_unknown_field_is_reported_unknown() -> None:
    for name in ("garage_color", "", "ADU_MIN_SIZE_SQFT"):
        assert not is_known_field(name)


def test_field_spec_returns_none_for_unknown_field() -> None:
    assert field_spec("garage_color") is None
