# These tests check the assumption set model, its loader, its hash and the default set.
# Session 01 made them; each test checks one behavior of b2p.assumptions.
# Session 03 added the HUD rent and Florida Housing limit citations of the default set.
# Session 04 added the pro forma keys (version 1.1.0) and their two handbook citations.
# Session 05 added the simulation keys (version 1.4.0; 1.5.0 renames one and adds one).
import copy
from pathlib import Path
from typing import Any

import pytest
import yaml
from b2p.assumptions import (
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
    "market_rent_fmr_fiscal_year",
    "income_rent_limits_year",
    "unit_sqft_adu",
    "fee_per_unit_default_usd",
    "adu_fee_per_unit_usd",
}
HUD_FMR = "https://www.huduser.gov/portal/datasets/fmr/fmr2027/FY27_FMRs.xlsx"
HUD_SAFMR = "https://www.huduser.gov/portal/datasets/fmr/fmr2027/FY27_safmrs.xlsx"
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
    assert s.version == "1.5.0"
    assert missing_core_keys(s) == []
    keys = set(CORE_KEYS) | CITED | set(PRO_FORMA_KEYS) | set(SETTING_KEYS)
    keys |= set(SIMULATION_KEYS)
    assert {a.key for a in s.assumptions} == keys


def test_default_set_sources_are_estimates_except_the_five_citations() -> None:
    s = load_assumptions(DEFAULT)
    rest = [a for a in s.assumptions if a.key not in CITED]
    assert all(a.source.kind == "estimate" for a in rest)
    assert not any(a.source.verified for a in rest)


def test_assumption_set_cites_hud_and_fhfc_with_dates() -> None:
    s = load_assumptions(DEFAULT)
    by_key = {a.key: a for a in s.assumptions}
    rent, limits = (
        by_key["market_rent_fmr_fiscal_year"],
        by_key["income_rent_limits_year"],
    )
    assert (rent.value, limits.value) == (2027, 2026)
    for item, urls in ((rent, [HUD_FMR, HUD_SAFMR]), (limits, [FHFC_PDF])):
        assert item.source.kind == "citation" and item.source.verified
        ref = item.source.ref or ""
        assert all(url in ref for url in urls), item.key
        assert "opened 2026-10-04" in ref, item.key


def test_stochastic_order_equals_file_order() -> None:
    s = load_assumptions(DEFAULT)
    assert stochastic_keys(s) == [
        "hard_cost_per_sqft",
        "soft_cost_share",
        "builder_margin",
        "cap_rate",
        "interest_rate",
        "rent_premium_new_build",
        "annual_take_up_rate",
        "local_veto_probability",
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
        "annual_take_up_rate", 0.004, {"kind": "lognormal_pct", "spread_pct": 0}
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
