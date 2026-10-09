# These tests check that the impact-fees housing types are defined once, in fetch.py and
# the manifest, and that real rows whose source class does not fit a type are NULL.
# Session 03 made them after a review found mf_low, mf_mid and mf_high never defined.
from typing import Any, get_args

from b2p.manifests import load_layer
from synth import REAL_LAYERS
from test_layer_impact_fees import LAYER, fetch_module

FEES = fetch_module()


def amounts(jurisdiction: str, category: str) -> dict[str, Any]:
    """Return the real table's amounts by housing type for one jurisdiction and fee."""
    found: dict[str, Any] = {}
    for g in FEES.read_table()[1]:
        if g.jurisdiction == jurisdiction and g.category == category:
            found |= g.amounts
    assert found, f"no {jurisdiction} {category} group"
    return found


def test_every_housing_type_has_one_definition() -> None:
    assert set(FEES.HOUSING_TYPES) == set(get_args(FEES.HousingType))
    assert all(len(text) > 40 for text in FEES.HOUSING_TYPES.values())


def test_the_manifest_states_every_housing_type_definition() -> None:
    limits = " ".join(load_layer(REAL_LAYERS / LAYER / "manifest.yaml").known_limits)
    for kind, text in FEES.HOUSING_TYPES.items():
        assert f"{kind}: {text}" in limits


def test_rise_classes_without_a_floor_definition_give_no_multifamily_amount() -> None:
    for jurisdiction, category in (
        ("Miami-Dade County", "mobility"),
        ("City of Tampa", "transportation"),
        ("Broward County", "school"),
    ):
        found = amounts(jurisdiction, category)
        assert [found[k] for k in ("mf_low", "mf_mid", "mf_high")] == [None] * 3


def test_city_of_miami_splits_by_units_so_only_ten_unit_types_get_high_rise() -> None:
    found = amounts("City of Miami", "parks")
    assert (found["mf_low"], found["mf_mid"], found["mf_high"]) == (None, 3959, 3959)


def test_orange_school_high_rise_needs_seven_stories_so_mid_and_high_are_null() -> None:
    found = amounts("Orange County", "school")
    assert (found["mf_low"], found["mf_mid"], found["mf_high"]) == (6751, None, None)


def test_floor_splits_that_fit_the_types_keep_their_amounts() -> None:
    assert amounts("City of Newberry", "transportation") == {
        "sf": 5068,
        "mf_low": 3434,
        "mf_mid": 2302,
        "mf_high": 2302,
    }
    orange = amounts("Orange County", "transportation")
    assert (orange["mf_low"], orange["mf_mid"], orange["mf_high"]) == (
        6786.56,
        5023.9,
        4092.28,
    )


def test_hillsborough_utility_rates_depend_on_metering_so_multifamily_is_null() -> None:
    for category in ("water", "sewer"):
        found = amounts("Hillsborough County", category)
        assert [found[k] for k in ("mf_low", "mf_mid", "mf_high")] == [None] * 3
        assert found["sf"] is not None
