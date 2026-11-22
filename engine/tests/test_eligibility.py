# These tests check the scope step and the eligibility step: which parcels a rules file
# reaches, and for each option whether a parcel is in the base, excluded, not allowed,
# missing inputs, without an estimate or eligible. Session 04 made them.
from dataclasses import replace
from pathlib import Path
from typing import Any

import numpy as np
import pyarrow as pa
import pytest
from b2p.assumptions import load_assumptions
from b2p.eligibility import (
    OPTIONS,
    STATUSES,
    EligibilitySettings,
    apply_scope,
    default_settings,
    eligibility,
    existing_living_area,
    in_scope,
    settings_for,
)
from b2p.rules import Rule, RulesFile, Scope, load_rules
from b2p.scenario import BaselineTable, pro_forma_params, resolve
from class_baseline import class_baseline

ROOT = Path(__file__).resolve().parents[2]
BASELINE = ROOT / "assumptions" / "baseline-zoning.yaml"
DEFAULT_SET = ROOT / "assumptions" / "fl-2026q3.yaml"

# One single-family parcel with a house, every input present (synthetic, illustrative).
DEFAULT_ROW: dict[str, Any] = {
    "parcel_id": "P",
    "co_no": 11,
    "county_fips": "12001",
    "place_geoid": "1225175",
    "use_code": "001",
    "zoning_class": "single_family",
    "zoning_source": "verified",
    "lot_sqft": 9600.0,
    "just_value": 268400,
    "living_area": 1480,
    "year_built": 1962,
    "homestead": True,
    "flood_zone": "X",
    "sfha": False,
    "transit_dist_m": 480.0,
    "in_acsc": False,
    "acsc_name": None,
    "rent_0br": 1000,
    "rent_1br": 1100,
    "rent_2br": 1300,
    "rent_3br": 1700,
    "rent_4br": 2000,
    "total_millage": 21.4,
    "rent_premium_new_build": 0.1,
}
TYPES = {
    "co_no": pa.int16(),
    "lot_sqft": pa.float64(),
    "just_value": pa.int64(),
    "living_area": pa.int64(),
    "year_built": pa.int64(),
    "homestead": pa.bool_(),
    "sfha": pa.bool_(),
    "transit_dist_m": pa.float64(),
    "in_acsc": pa.bool_(),
    "total_millage": pa.float64(),
    **{f"rent_{b}br": pa.int32() for b in range(5)},
    "rent_premium_new_build": pa.float64(),
}


def parcels(*rows: dict[str, Any]) -> pa.Table:
    """A synthetic parcels table; each row overrides some default values."""
    full = [DEFAULT_ROW | {"parcel_id": f"P{i}"} | row for i, row in enumerate(rows)]
    return pa.table(
        {
            name: pa.array([r[name] for r in full], type=TYPES.get(name, pa.string()))
            for name in DEFAULT_ROW
        }
    )


def baseline() -> BaselineTable:
    """Per-class fixture values (V12: the real table is per jurisdiction)."""
    return class_baseline()


def missing_middle() -> RulesFile:
    return load_rules(ROOT / "rules" / "missing-middle-benchmark.yaml")


def scoped(rf: RulesFile, applies_to: str, codes: list[str]) -> RulesFile:
    scope = Scope(applies_to=applies_to, jurisdictions=codes)  # type: ignore[arg-type]
    return rf.model_copy(update={"scope": scope})


def with_rule(
    rf: RulesFile, field: str, status: str = "approved", rule_id: str = "x1"
) -> RulesFile:
    rule = Rule.model_validate(
        rf.rules[0].model_dump()
        | {
            "id": rule_id,
            "kind": "exemption",
            "field": field,
            "value": True,
            "unit": "none",
            "narrowing": None,
            "status": status,
        }
    )
    return rf.model_copy(update={"rules": [*rf.rules, rule]})


def with_flood_list(rf: RulesFile, zones: str) -> RulesFile:
    scope = rf.scope.model_copy(update={"thresholds": {"flood_zones": zones}})
    return rf.model_copy(update={"scope": scope})


def settings() -> EligibilitySettings:
    return settings_for(None, pro_forma_params(load_assumptions(DEFAULT_SET)))


def bill_status(
    rf: RulesFile, table: pa.Table, option: str = "duplex"
) -> tuple[list[str], list[str]]:
    resolved = apply_scope(resolve(rf, baseline(), table), in_scope(rf, table))
    result = eligibility(resolved, table, "bill", settings_for(rf, None))[option]
    return list(result.status), list(result.reason)


def test_municipality_scoped_file_touches_only_parcels_with_matching_place_code() -> (
    None
):
    rf = scoped(missing_middle(), "municipality", ["1225175"])
    table = parcels({"place_geoid": "1225175"}, {"place_geoid": "1200375"})
    resolved = apply_scope(resolve(rf, baseline(), table), in_scope(rf, table))
    assert list(in_scope(rf, table)) == [True, False]
    assert list(resolved.bill["mm_max_units"]) == [6.0, 1.0]


def test_parcels_outside_scope_keep_baseline_values() -> None:
    rf = scoped(missing_middle(), "municipality", ["1225175"])
    table = parcels({"place_geoid": "1200375"}, {"place_geoid": ""})
    resolved = apply_scope(resolve(rf, baseline(), table), in_scope(rf, table))
    for name, today in resolved.today.items():
        assert np.array_equal(resolved.bill[name], today, equal_nan=True), name
    for name, flags in resolved.today_not_found.items():
        assert np.array_equal(resolved.bill_not_found[name], flags), name
    today = eligibility(resolved, table, "today")
    bill = eligibility(resolved, table, "bill")
    for option in OPTIONS:
        assert list(bill[option].status) == list(today[option].status)


def test_county_scoped_file_matches_county_fips() -> None:
    rf = scoped(missing_middle(), "county", ["12001"])
    table = parcels({}, {"county_fips": "12003"}, {"county_fips": None})
    assert list(in_scope(rf, table)) == [True, False, False]


def test_state_scoped_file_and_no_rules_file_reach_every_florida_parcel() -> None:
    table = parcels({}, {"county_fips": "12003", "place_geoid": ""})
    assert list(in_scope(missing_middle(), table)) == [True, True]
    assert list(in_scope(None, table)) == [True, True]


def test_acsc_parcel_gets_no_estimate_reason_when_the_exemption_rule_is_approved() -> (
    None
):
    rf = with_rule(missing_middle(), "exempt_critical_state_concern", rule_id="r067")
    table = parcels({"in_acsc": True, "acsc_name": "Green Swamp"})
    status, reason = bill_status(rf, table)
    assert status == ["no_estimate"]
    assert "critical state concern" in reason[0]
    assert "Green Swamp" in reason[0] and "r067" in reason[0]


def test_acsc_parcel_is_estimated_when_the_exemption_rule_is_pending() -> None:
    rf = with_rule(missing_middle(), "exempt_critical_state_concern", "pending")
    status, _ = bill_status(rf, parcels({"in_acsc": True, "acsc_name": "Green Swamp"}))
    assert status == ["eligible"]


def test_no_estimate_is_never_reported_as_zero_units() -> None:
    rf = with_rule(missing_middle(), "exempt_critical_state_concern")
    table = parcels({"in_acsc": True, "acsc_name": "Green Swamp"})
    resolved = resolve(rf, baseline(), table)
    for option in OPTIONS[1:]:
        if option == "single_family_detached":  # V11e WP2b: vacant land (000) only
            continue
        result = eligibility(resolved, table, "bill")[option]
        assert result.status[0] == "no_estimate"
        assert result.base[0] and not result.eligible[0]
        assert result.reason[0]


def test_acsc_exemption_with_unknown_acsc_membership_is_missing_inputs() -> None:
    rf = with_rule(missing_middle(), "exempt_critical_state_concern")
    table = parcels({"in_acsc": None})
    result = eligibility(resolve(rf, baseline(), table), table, "bill")["duplex"]
    assert result.status[0] == "missing_inputs"
    assert "in_acsc" in result.missing[0]


def test_flood_zone_listed_in_the_rules_is_excluded() -> None:
    rf = with_flood_list(with_rule(missing_middle(), "exempt_flood_zone"), "AE, VE")
    status, reason = bill_status(rf, parcels({"flood_zone": "AE", "sfha": True}))
    assert status == ["excluded"]
    assert "AE" in reason[0] and "x1" in reason[0]


def test_flood_zone_not_listed_is_not_excluded() -> None:
    rf = with_flood_list(with_rule(missing_middle(), "exempt_flood_zone"), "AE")
    status, _ = bill_status(rf, parcels({"flood_zone": "A", "sfha": True}))
    assert status == ["eligible"]


def test_flood_exemption_without_a_zone_list_excludes_special_flood_hazard_areas() -> (
    None
):
    rf = with_rule(missing_middle(), "exempt_flood_zone")
    table = parcels({"flood_zone": "A", "sfha": True}, {"flood_zone": "X"})
    status, _ = bill_status(rf, table)
    assert status == ["excluded", "eligible"]


def test_flood_zones_are_not_excluded_today() -> None:
    rf = with_flood_list(with_rule(missing_middle(), "exempt_flood_zone"), "AE")
    table = parcels({"zoning_class": "two_family", "flood_zone": "AE"})
    result = eligibility(resolve(rf, baseline(), table), table, "today")
    assert result["duplex"].status[0] == "eligible"


def test_proxy_zoned_parcel_carries_the_proxy_flag() -> None:
    table = parcels({"zoning_source": "proxy"}, {"zoning_source": "verified"})
    result = eligibility(resolve(None, baseline(), table), table, "today")
    for option in OPTIONS:
        assert list(result[option].proxy_flag) == [True, False]


def test_parcel_with_empty_lot_size_is_missing_inputs_not_ineligible() -> None:
    table = parcels({"lot_sqft": None})
    result = eligibility(resolve(None, baseline(), table), table, "today")["adu"]
    assert result.status[0] == "missing_inputs"
    assert not result.eligible[0]
    assert result.missing[0] == ("lot_sqft",)
    assert "lot_sqft" in result.reason[0]


def test_parcel_with_empty_rent_is_missing_inputs() -> None:
    table = parcels({"zoning_class": "two_family", "rent_2br": None})
    resolved = resolve(None, baseline(), table)
    result = eligibility(resolved, table, "today", settings())
    assert result["duplex"].status[0] == "missing_inputs"
    assert result["duplex"].missing[0] == ("rent_2br",)
    assert result["adu"].status[0] == "eligible"


def test_parcel_with_a_null_new_build_premium_is_missing_inputs() -> None:
    # V12: a county whose B25111 E002 is suppressed has no premium; every option with a
    # pro forma then names it as a missing input instead of using a made-up number.
    table = parcels({"zoning_class": "two_family", "rent_premium_new_build": None})
    resolved = resolve(None, baseline(), table)
    result = eligibility(resolved, table, "today", settings())
    for option in ("adu", "duplex"):
        assert result[option].status[0] == "missing_inputs"
        assert result[option].missing[0] == ("rent_premium_new_build",)
    assert result["keep"].status[0] == "eligible"


def test_without_bedroom_settings_every_rent_column_is_needed() -> None:
    table = parcels({"rent_4br": None})
    result = eligibility(resolve(None, baseline(), table), table, "today")["adu"]
    assert result.missing[0] == ("rent_4br",)


def test_every_missing_column_is_named() -> None:
    table = parcels(
        {
            "zoning_class": "two_family",
            "lot_sqft": None,
            "just_value": None,
            "total_millage": None,
            "rent_2br": None,
        }
    )
    resolved = resolve(None, baseline(), table)
    result = eligibility(resolved, table, "today", settings())["duplex"]
    assert result.missing[0] == ("lot_sqft", "just_value", "total_millage", "rent_2br")


def test_parcel_without_a_zoning_class_is_missing_inputs() -> None:
    table = parcels({"zoning_class": None})
    result = eligibility(resolve(None, baseline(), table), table, "today")["adu"]
    assert result.status[0] == "missing_inputs"
    assert result.missing[0] == ("zoning_class",)


def test_transit_option_needs_the_stop_distance() -> None:
    table = parcels({"zoning_class": "multifamily", "transit_dist_m": None})
    result = eligibility(resolve(None, baseline(), table), table, "today")
    assert result["transit_multifamily"].status[0] == "missing_inputs"
    assert result["small_apartments"].status[0] == "eligible"


def test_adu_needs_an_existing_dwelling() -> None:
    table = parcels({"living_area": 0}, {"living_area": 1480})
    result = eligibility(resolve(None, baseline(), table), table, "today")["adu"]
    assert list(result.status) == ["not_allowed", "eligible"]
    assert list(result.base) == [False, True]
    assert "existing dwelling" in result.reason[0]


def test_adu_with_unknown_living_area_is_missing_inputs() -> None:
    table = parcels({"living_area": None})
    result = eligibility(resolve(None, baseline(), table), table, "today")["adu"]
    assert result.status[0] == "missing_inputs"
    assert result.missing[0] == ("living_area",)


def test_use_code_outside_the_option_base_is_not_allowed() -> None:
    table = parcels({"use_code": "010"}, {"use_code": None})
    result = eligibility(resolve(None, baseline(), table), table, "today")["duplex"]
    assert list(result.status) == ["not_allowed", "missing_inputs"]
    assert list(result.base) == [False, False]
    assert "use code" in result.reason[0]
    assert result.missing[1] == ("use_code",)


def test_base_use_codes_can_be_changed_in_settings() -> None:
    table = parcels({"use_code": "010", "zoning_class": "two_family"})
    codes = default_settings().base_use_codes
    custom = replace(default_settings(), base_use_codes={**codes, "duplex": ("010",)})
    result = eligibility(resolve(None, baseline(), table), table, "today", custom)
    assert result["duplex"].status[0] == "eligible"


def test_missing_middle_turns_a_single_family_duplex_from_not_allowed_to_eligible() -> (
    None
):
    table = parcels({})
    resolved = resolve(missing_middle(), baseline(), table)
    today = eligibility(resolved, table, "today")["duplex"]
    bill = eligibility(resolved, table, "bill")["duplex"]
    assert today.status[0] == "not_allowed"
    assert "at most 1 unit" in today.reason[0]
    assert bill.status[0] == "eligible"


def test_class_with_no_per_lot_cap_allows_every_unit_option() -> None:
    table = parcels({"zoning_class": "multifamily"})
    result = eligibility(resolve(None, baseline(), table), table, "today")
    for option in OPTIONS:
        if option == "single_family_detached":  # V11e WP2b: vacant land (000) only
            continue
        assert result[option].status[0] == "eligible", option


def test_with_the_switch_off_a_not_found_allowance_is_not_allowed_with_its_reason() -> (
    None
):
    table = parcels({"zoning_class": "other"}, {"zoning_class": "industrial"})
    off = replace(default_settings(), not_found_as_missing_input=False)
    result = eligibility(resolve(None, baseline(), table), table, "today", off)
    assert list(result["duplex"].status) == ["not_allowed", "not_allowed"]
    assert "NOT FOUND" in result["duplex"].reason[0]
    # V12 (D-1.40): ADUs of class other have no ordinance row: the "not allowed" arm.
    assert "ADUs are not allowed" in result["adu"].reason[0]
    assert "industrial" in result["adu"].reason[1]


def test_unknown_zoning_class_is_not_allowed_with_its_name() -> None:
    table = parcels({"zoning_class": "planet"})
    result = eligibility(resolve(None, baseline(), table), table, "today")["duplex"]
    assert result.status[0] == "not_allowed"
    assert "planet" in result.reason[0]


def test_keep_is_eligible_for_every_parcel() -> None:
    table = parcels({"zoning_class": None, "lot_sqft": None}, {"use_code": "080"})
    result = eligibility(resolve(None, baseline(), table), table, "today")["keep"]
    assert list(result.status) == ["eligible", "eligible"]
    assert result.eligible.all() and result.base.all()


def test_every_status_is_one_of_the_five_and_eligible_matches_status() -> None:
    table = parcels(
        {},
        {"zoning_class": None},
        {"use_code": "010"},
        {"zoning_class": "industrial"},
        {"living_area": 0},
    )
    for side in ("today", "bill"):
        result = eligibility(resolve(missing_middle(), baseline(), table), table, side)
        for option in OPTIONS:
            item = result[option]
            assert set(item.status) <= set(STATUSES)
            assert np.array_equal(item.eligible, item.status == "eligible")
            assert len(item.reason) == table.num_rows


def test_unknown_side_is_refused() -> None:
    table = parcels({})
    with pytest.raises(ValueError, match="side"):
        eligibility(resolve(None, baseline(), table), table, "tomorrow")  # type: ignore[arg-type]


def test_flood_zone_list_that_is_not_text_is_refused() -> None:
    rf = missing_middle()
    scope = rf.scope.model_copy(update={"thresholds": {"flood_zones": 3}})
    with pytest.raises(ValueError, match="flood_zones"):
        settings_for(rf.model_copy(update={"scope": scope}), None)


def test_bedroom_count_outside_the_rent_columns_is_refused() -> None:
    params = pro_forma_params(load_assumptions(DEFAULT_SET)) | {"bedrooms_multi": 7.0}
    with pytest.raises(ValueError, match="bedrooms_multi"):
        settings_for(None, params)


def test_vacant_parcel_without_living_area_is_outside_the_adu_base_not_missing() -> (
    None
):
    table = parcels({"use_code": "000", "living_area": None})
    result = eligibility(resolve(None, baseline(), table), table, "today")["adu"]
    assert result.status[0] == "not_allowed"
    assert result.missing[0] == ()


def test_missing_list_is_empty_unless_the_status_is_missing_inputs() -> None:
    table = parcels(
        {"lot_sqft": None}, {"lot_sqft": None, "zoning_class": "industrial"}
    )
    result = eligibility(resolve(None, baseline(), table), table, "today")["duplex"]
    assert list(result.status) == ["not_allowed", "not_allowed"]
    assert list(result.missing) == [(), ()]


def test_acsc_area_without_a_name_still_gets_a_reason() -> None:
    rf = with_rule(missing_middle(), "exempt_critical_state_concern")
    status, reason = bill_status(rf, parcels({"in_acsc": True, "acsc_name": None}))
    assert status == ["no_estimate"]
    assert "no name given" in reason[0]


def test_no_stop_within_one_mile_is_not_a_missing_transit_distance() -> None:
    table = parcels(
        {"zoning_class": "multifamily", "transit_dist_m": None},
        {"zoning_class": "multifamily", "transit_dist_m": None},
    ).append_column("transit_within_1mi", pa.array([False, None], pa.bool_()))
    result = eligibility(resolve(None, baseline(), table), table, "today")
    status = result["transit_multifamily"].status
    assert list(status) == ["eligible", "missing_inputs"]


def test_vacant_coded_parcel_without_living_area_is_a_vacant_lot_not_missing() -> None:
    table = parcels(
        {"zoning_class": "two_family", "use_code": "000", "living_area": None},
        {"zoning_class": "two_family", "use_code": "001", "living_area": None},
    )
    result = eligibility(resolve(None, baseline(), table), table, "today")["duplex"]
    assert list(result.status) == ["eligible", "missing_inputs"]
    assert list(existing_living_area(table)[:1]) == [0.0]
    assert np.isnan(existing_living_area(table)[1])


# ---------------------------------------------------------------- A1-6 (Session V07)


def ordinance(area: str | None, codes: tuple[str, ...] = ("12001",)) -> RulesFile:
    """The missing middle file as a county ordinance with scope.county_area area."""
    rf = missing_middle()
    source = rf.source.model_copy(update={"kind": "ordinance", "status": "enacted"})
    scope = Scope(applies_to="county", jurisdictions=list(codes), county_area=area)  # type: ignore[arg-type]
    return rf.model_copy(update={"source": source, "scope": scope})


def test_a_county_ordinance_defaults_to_unincorporated_parcels_only() -> None:
    table = parcels(
        {"place_geoid": ""},  # unincorporated
        {"place_geoid": "1207300"},  # inside a city of the county
        {"place_geoid": None},  # no place: counts as unincorporated
        {"county_fips": "12003", "place_geoid": ""},  # another county
    )
    assert list(in_scope(ordinance(None), table)) == [True, False, True, False]
    assert list(in_scope(ordinance("unincorporated"), table)) == [
        True,
        False,
        True,
        False,
    ]


def test_a_county_ordinance_with_whole_county_reaches_city_parcels() -> None:
    table = parcels({"place_geoid": ""}, {"place_geoid": "1207300"})
    assert list(in_scope(ordinance("whole_county"), table)) == [True, True]


def test_a_county_ordinance_leaves_incorporated_parcels_at_today() -> None:
    rf = ordinance(None)
    table = parcels({"place_geoid": "1207300"}, {"place_geoid": ""})
    resolved = apply_scope(resolve(rf, baseline(), table), in_scope(rf, table))
    for name, today in resolved.today.items():
        assert np.array_equal(resolved.bill[name][:1], today[:1], equal_nan=True), name
    assert list(resolved.bill["mm_max_units"]) == [1.0, 6.0]


def test_a_bill_naming_counties_uses_the_whole_county() -> None:
    rf = scoped(missing_middle(), "county", ["12001"])  # synthetic kind, like a bill
    bill = rf.model_copy(
        update={"source": rf.source.model_copy(update={"kind": "bill"})}
    )
    table = parcels({"place_geoid": "1207300"}, {"place_geoid": ""})
    assert list(in_scope(bill, table)) == [True, True]


def test_a_city_scope_bill_changes_no_parcel_outside_the_city() -> None:
    rf = scoped(missing_middle(), "municipality", ["1207300"])
    table = parcels(
        {"place_geoid": "1207300"}, {"place_geoid": ""}, {"place_geoid": None}
    )
    resolved = apply_scope(resolve(rf, baseline(), table), in_scope(rf, table))
    assert list(in_scope(rf, table)) == [True, False, False]
    for name, today in resolved.today.items():
        assert np.array_equal(resolved.bill[name][1:], today[1:], equal_nan=True), name
