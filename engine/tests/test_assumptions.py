# These tests check the assumption set model, its loader, its hash and the default set.
# Session 01 made them; each test checks one behavior of b2p.assumptions.
# Session 03 added the HUD rent and Florida Housing limit citations of the default set.
# Session 04 added the pro forma keys (version 1.1.0) and their two handbook citations.
# Session 05 added the simulation keys (version 1.4.0; 1.5.0 renames one and adds one).
# Session 06 split the take-up rate in three keys with lognormal_bounds (version 1.6.0).
# Session 06 WP3 added the two backtest window keys (CALIBRATION_KEYS, still 1.6.0).
# Session V12 replaced the HUD rent edition key with the ACS vintage key and re-based
# the new-build premium on the Alachua rents-acs value (version 1.7.0).
import copy
from pathlib import Path
from typing import Any

import pytest
import yaml
from b2p import aggregate
from b2p.assumptions import (
    CALIBRATION_KEYS,
    CORE_KEYS,
    SIMULATION_KEYS,
    AssumptionSet,
    assumptions_hash,
    load_assumptions,
    missing_core_keys,
    stochastic_keys,
)
from b2p.scenario import PRO_FORMA_KEYS, SETTING_KEYS
from pydantic import ValidationError

DEFAULT = Path(__file__).parents[2] / "assumptions" / "fl-2026q3.yaml"
CITED = {
    "market_rent_acs_vintage",
    "income_rent_limits_year",
    "unit_sqft_adu",
    # V14b (D-1.17): the H.15 prime rate, the 12 CFR 365 caps, the Census SOC months.
    "prime_rate_h15",
    "loan_to_value_cap_1_to_4_units",
    "loan_to_value_cap_5_plus_units",
    "construction_months_1_unit",
    "construction_months_2_to_4_units",
    "construction_months_5_plus_units",
    # V11e WP2d: derived from quoted NAHB 2024 shares (citation, verified false).
    "soft_cost_share_for_sale",
    "builder_margin_for_sale",
    # V29 AR9: the FDOR Residential use codes, the per-1,000 map denominator.
    "residential_use_codes",
}
# V14b: keys the default set holds outside the engine's key lists (the rate's parts).
RATE_PARTS = {"prime_rate_h15", "interest_rate_spread"}
ACS_BASE = (
    "https://www2.census.gov/programs-surveys/acs/summary_file/2024/table-based-SF/"
    "data/5YRData/"
)
ACS_B25031 = ACS_BASE + "acsdt5y2024-b25031.dat"
ACS_B25111 = ACS_BASE + "acsdt5y2024-b25111.dat"
FHFC_PDF = (
    "https://www.floridahousing.org/docs/default-source/developers-and-property-"
    "managers/compliance/limits/florida-housing-rental-programs---2026-income-and-"
    "rent-limits-(eff-5-1-2026).pdf?sfvrsn=21bc8923_1"
)


def default_data() -> dict[str, Any]:
    data = yaml.safe_load(DEFAULT.read_text(encoding="utf-8"))
    assert isinstance(data, dict)
    return copy.deepcopy(data)


def entry(data: dict[str, Any], key: str) -> dict[str, Any]:
    found: dict[str, Any] = next(a for a in data["assumptions"] if a["key"] == key)
    return found


def write_yaml(tmp_path: Path, data: object) -> Path:
    path = tmp_path / "assumptions.yaml"
    path.write_text(yaml.safe_dump(data, sort_keys=False), encoding="utf-8")
    return path


def with_distribution(key: str, value: object, dist: dict[str, Any]) -> dict[str, Any]:
    data = default_data()
    item = entry(data, key)
    item["value"] = value
    item["distribution"] = dist
    return data


def test_default_set_loads_with_every_core_key() -> None:
    s = load_assumptions(DEFAULT)
    assert s.id == "fl-2026q3"
    assert s.version == "1.13.1"  # V11e-fix: for-sale margin 0.1569 (1.13.0 V29 AR9)
    assert missing_core_keys(s) == []
    keys = set(CORE_KEYS) | CITED | set(PRO_FORMA_KEYS) | set(SETTING_KEYS)
    keys |= set(SIMULATION_KEYS) | set(CALIBRATION_KEYS) | RATE_PARTS
    # V30 config: the two aggregation shares the engine planted are keys now
    # (optional, b2p.aggregate reads them; still 1.13.1).
    keys |= {aggregate.PARTIAL_SHARE_KEY, aggregate.DEMAND_LIMITED_KEY}
    assert {a.key for a in s.assumptions} == keys


def test_default_set_sources_are_estimates_except_the_five_citations() -> None:
    s = load_assumptions(DEFAULT)
    rest = [a for a in s.assumptions if a.key not in CITED]
    assert all(a.source.kind == "estimate" for a in rest)
    assert not any(a.source.verified for a in rest)


def test_assumption_set_cites_acs_and_fhfc_with_dates() -> None:
    s = load_assumptions(DEFAULT)
    by_key = {a.key: a for a in s.assumptions}
    rent, limits = (
        by_key["market_rent_acs_vintage"],
        by_key["income_rent_limits_year"],
    )
    assert (rent.value, limits.value) == (2024, 2026)
    for item, urls, day in (
        (rent, [ACS_B25031, ACS_B25111], "2026-11-07"),
        (limits, [FHFC_PDF], "2026-10-04"),
    ):
        assert item.source.kind == "citation" and item.source.verified
        ref = item.source.ref or ""
        assert all(url in ref for url in urls), item.key
        assert f"opened {day}" in ref, item.key
    assert "2020-2024" in rent.unit and "B25031" in (rent.source.ref or "")
    assert "B25111" in (rent.source.ref or "")


def test_the_new_build_premium_is_an_estimate_around_the_alachua_rents_acs_value() -> (
    None
):
    s = load_assumptions(DEFAULT)
    item = next(a for a in s.assumptions if a.key == "rent_premium_new_build")
    assert item.source.kind == "estimate" and not item.source.verified
    ref = item.source.ref or ""
    assert "rents-acs" in ref and "Alachua sample" in ref and "B25111" in ref
    assert item.distribution.kind == "uniform"
    assert -1.0 < item.distribution.low < item.distribution.high  # type: ignore[union-attr]


def test_stochastic_order_equals_file_order() -> None:
    s = load_assumptions(DEFAULT)
    assert stochastic_keys(s) == [
        "hard_cost_per_sqft",
        "hard_cost_scale_1_to_4_units",
        "hard_cost_scale_5_plus_units",
        "soft_cost_share",
        "builder_margin",
        "cap_rate",
        "interest_rate",
        "loan_to_cost",
        "rent_premium_new_build",
        "take_up_rate_adu",
        "take_up_rate_missing_middle",
        "take_up_rate_multifamily",
        "local_veto_probability",
        "wind_insurance_multiplier",
    ]


def test_fixed_assumptions_are_not_stochastic() -> None:
    s = load_assumptions(DEFAULT)
    fixed = {a.key for a in s.assumptions if a.distribution.kind == "fixed"}
    assert "take_up_ramp" in fixed
    assert not fixed & set(stochastic_keys(s))


def test_uniform_with_low_above_high_is_refused(tmp_path: Path) -> None:
    data = with_distribution(
        "soft_cost_share", 0.25, {"kind": "uniform", "low": 0.3, "high": 0.2}
    )
    with pytest.raises(ValidationError, match="low"):
        load_assumptions(write_yaml(tmp_path, data))


def test_uniform_with_equal_bounds_is_refused(tmp_path: Path) -> None:
    data = with_distribution(
        "soft_cost_share", 0.25, {"kind": "uniform", "low": 0.25, "high": 0.25}
    )
    with pytest.raises(ValidationError, match="low"):
        load_assumptions(write_yaml(tmp_path, data))


def test_uniform_value_outside_bounds_is_refused(tmp_path: Path) -> None:
    data = with_distribution(
        "soft_cost_share", 0.35, {"kind": "uniform", "low": 0.2, "high": 0.3}
    )
    with pytest.raises(ValidationError, match="inside"):
        load_assumptions(write_yaml(tmp_path, data))


def test_lognormal_with_zero_spread_is_refused(tmp_path: Path) -> None:
    data = with_distribution(
        "cap_rate", 0.055, {"kind": "lognormal_pct", "spread_pct": 0}
    )
    with pytest.raises(ValidationError, match="spread_pct"):
        load_assumptions(write_yaml(tmp_path, data))


def test_normal_with_negative_spread_is_refused(tmp_path: Path) -> None:
    data = with_distribution(
        "hard_cost_per_sqft", 200, {"kind": "normal_abs", "spread": -1}
    )
    with pytest.raises(ValidationError, match="spread"):
        load_assumptions(write_yaml(tmp_path, data))


def test_infinite_spread_is_refused(tmp_path: Path) -> None:
    data = with_distribution(
        "hard_cost_per_sqft", 200, {"kind": "normal_abs", "spread": float("inf")}
    )
    with pytest.raises(ValidationError, match="spread"):
        load_assumptions(write_yaml(tmp_path, data))


def test_stochastic_distribution_on_list_value_is_refused(tmp_path: Path) -> None:
    data = with_distribution(
        "take_up_ramp", [0.2, 0.5, 1.0], {"kind": "normal_abs", "spread": 0.1}
    )
    with pytest.raises(ValidationError, match="scalar number"):
        load_assumptions(write_yaml(tmp_path, data))


def test_estimate_marked_verified_is_refused(tmp_path: Path) -> None:
    data = default_data()
    entry(data, "cap_rate")["source"]["verified"] = True
    with pytest.raises(ValidationError, match="verified"):
        load_assumptions(write_yaml(tmp_path, data))


def test_citation_without_ref_is_refused(tmp_path: Path) -> None:
    data = default_data()
    entry(data, "cap_rate")["source"] = {"kind": "citation", "ref": "  "}
    with pytest.raises(ValidationError, match="ref"):
        load_assumptions(write_yaml(tmp_path, data))


def test_duplicate_assumption_keys_are_refused(tmp_path: Path) -> None:
    data = default_data()
    data["assumptions"].append(copy.deepcopy(entry(data, "cap_rate")))
    with pytest.raises(ValidationError, match="duplicate assumption key: cap_rate"):
        load_assumptions(write_yaml(tmp_path, data))


def test_assumption_hash_is_stable_across_loads_and_changes_with_a_value(
    tmp_path: Path,
) -> None:
    first = assumptions_hash(load_assumptions(DEFAULT))
    assert assumptions_hash(load_assumptions(DEFAULT)) == first
    data = default_data()
    entry(data, "cap_rate")["value"] = 0.06
    assert assumptions_hash(load_assumptions(write_yaml(tmp_path, data))) != first


def test_missing_core_key_is_listed() -> None:
    data = default_data()
    data["assumptions"] = [a for a in data["assumptions"] if a["key"] != "cap_rate"]
    assert missing_core_keys(AssumptionSet.model_validate(data)) == ["cap_rate"]


def test_assumption_with_calibration_as_its_step_is_refused(tmp_path: Path) -> None:
    data = default_data()
    data["assumptions"][0]["step"] = "calibration"
    with pytest.raises(ValidationError, match="step"):
        load_assumptions(write_yaml(tmp_path, data))


# --- Session 06: lognormal_bounds and the three take-up keys ---

TAKE_UP = (
    "take_up_rate_adu",
    "take_up_rate_missing_middle",
    "take_up_rate_multifamily",
)


def bounds(p10: float, p90: float) -> dict[str, Any]:
    return {"kind": "lognormal_bounds", "p10": p10, "p90": p90}


def test_lognormal_bounds_refuses_p10_not_below_p90(tmp_path: Path) -> None:
    for p10, p90 in ((0.007, 0.0048), (0.005, 0.005)):
        data = with_distribution("take_up_rate_adu", 0.005, bounds(p10, p90))
        with pytest.raises(ValidationError, match="take_up_rate_adu.*p10"):
            load_assumptions(write_yaml(tmp_path, data))


def test_lognormal_bounds_refuses_a_value_outside_the_bounds(tmp_path: Path) -> None:
    for value in (0.004, 0.008):
        data = with_distribution("take_up_rate_adu", value, bounds(0.0048, 0.007))
        with pytest.raises(ValidationError, match="take_up_rate_adu.*inside"):
            load_assumptions(write_yaml(tmp_path, data))


def test_lognormal_bounds_refuses_a_non_positive_bound(tmp_path: Path) -> None:
    for p10, p90 in ((0.0, 0.007), (-0.001, 0.007), (-0.002, -0.001)):
        data = with_distribution("take_up_rate_adu", 0.005, bounds(p10, p90))
        with pytest.raises(ValidationError, match="take_up_rate_adu.*above 0"):
            load_assumptions(write_yaml(tmp_path, data))


def test_old_key_annual_take_up_rate_is_reported_missing_core_key() -> None:
    data = default_data()
    old = copy.deepcopy(entry(data, "take_up_rate_adu"))
    old.update(key="annual_take_up_rate", value=0.004)
    old["distribution"] = {"kind": "lognormal_pct", "spread_pct": 60}
    data["assumptions"] = [
        a for a in data["assumptions"] if a["key"] not in TAKE_UP
    ] + [old]
    s = AssumptionSet.model_validate(data)
    assert missing_core_keys(s) == list(TAKE_UP)
    assert "annual_take_up_rate" not in CORE_KEYS
