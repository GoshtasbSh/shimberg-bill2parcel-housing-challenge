# These tests check the committed impact-fees table and manifest: every check passes,
# each housing type is defined once, and real rows whose source class does not fit a
# type are NULL. Session 03 made them (the types after a review found mf_low undefined).
from typing import Any, get_args

import yaml
from b2p.manifests import load_layer
from synth import REAL_LAYERS
from test_layer_impact_fees import ALACHUA_CALCULATOR, LAYER, fetch_module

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


def test_the_committed_table_passes_every_check() -> None:
    groups = fetch_module().read_table(REAL_LAYERS / LAYER / "fees.yaml")[1]
    assert len(groups) > 0


def test_the_committed_table_keeps_the_alachua_county_fire_rate() -> None:
    table = fetch_module().fee_rows(REAL_LAYERS / LAYER / "fees.yaml").to_pylist()
    fire = [r for r in table if r["county_fips"] == "12001" and r["category"] == "fire"]
    assert {r["amount"] for r in fire} == {0.1045}


def test_the_committed_table_keeps_zero_only_where_a_source_says_none_is_levied() -> (
    None
):
    groups = fetch_module().read_table(REAL_LAYERS / LAYER / "fees.yaml")[1]
    zeros = {g.jurisdiction for g in groups if g.status == "none_levied"}
    # V11e WP2c (lead decision "Alachua fees decided"): the school row, from the
    # county's official list of its impact fees.
    school = "School Board of Alachua County (Alachua County Public Schools)"
    assert zeros == {
        "City of Gainesville",
        "City of St. Petersburg",
        "Leon County",
        school,
    }


def test_the_committed_table_holds_no_amount_on_a_not_found_row() -> None:
    table = fetch_module().fee_rows(REAL_LAYERS / LAYER / "fees.yaml").to_pylist()
    assert all(r["amount"] is None for r in table if r["status"] == "not_found")


def test_the_committed_table_has_an_amount_in_every_found_group() -> None:
    table = fetch_module().fee_rows(REAL_LAYERS / LAYER / "fees.yaml").to_pylist()
    found = {
        r["jurisdiction"] + " " + r["category"] for r in table if r["status"] == "found"
    }
    priced = {
        r["jurisdiction"] + " " + r["category"]
        for r in table
        if r["status"] == "found" and r["amount"] is not None
    }
    assert found - priced == set()


def test_manifest_source_url_is_the_alachua_county_impact_fee_page_in_the_table() -> (
    None
):
    manifest = load_layer(REAL_LAYERS / LAYER / "manifest.yaml")
    table = yaml.safe_load((REAL_LAYERS / LAYER / "fees.yaml").read_text("utf-8"))
    alachua = {g["source_url"] for g in table["groups"] if g["county_fips"] == "12001"}
    assert manifest.source_url == ALACHUA_CALCULATOR
    assert ALACHUA_CALCULATOR in alachua


def test_manifest_says_each_fee_row_carries_its_own_source_url() -> None:
    manifest = load_layer(REAL_LAYERS / LAYER / "manifest.yaml")
    assert any("own source_url" in limit for limit in manifest.known_limits)
