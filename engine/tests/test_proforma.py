# These tests check the pro forma step: value from capitalized net rent, cost lines
# (hard and soft, fees, parking, review), residual, threshold, feasibility and the two
# break-even multipliers. Session 04 made them. Session V12 made the new-build premium a
# per-parcel county value (rents-acs B25111) instead of one assumption scalar.
from dataclasses import replace
from pathlib import Path
from typing import Any

import numpy as np
import pyarrow as pa
import pytest
from b2p.assumptions import load_assumptions
from b2p.eligibility import apply_scope, in_scope
from b2p.proforma import (
    CLIP_FLAGS,
    DEMOLITION_NOTE,
    INSURANCE_SOURCE,
    PRO_FORMA_OPTIONS,
    ProForma,
    default_settings,
    proforma,
    residual_at,
)
from b2p.rules import load_rules
from b2p.scenario import load_baseline, pro_forma_params, resolve

ROOT = Path(__file__).resolve().parents[2]
BASELINE = ROOT / "assumptions" / "baseline-zoning.yaml"
DEFAULT_SET = ROOT / "assumptions" / "fl-2026q3.yaml"
RULES = ROOT / "rules"
TEARDOWN = ("duplex", "triplex_fourplex", "small_apartments", "transit_multifamily")


def default_params() -> dict[str, float]:
    return pro_forma_params(load_assumptions(DEFAULT_SET))


# Design fixture (illustrative, from the Session 04 design example; it is a regression
# test for the formulas, never a calibration of fl-2026q3): Gainesville single family
# lot 9,600 sqft, just value 268,400, living area 1,480, built 1962, homestead, single
# family verified, flood X, stop 0.3 miles, millage 21.4, ADU impact fee 4,120. The
# design example gives no rent; the fixture uses 1,560 (1 bedroom) and 1,850
# (2 bedrooms), a Gainesville ZIP rent row seen in the old Alachua sample with
# millage 21.3996 (fixture values, not rents-acs data). The premium 0.10 is a
# fixture. Today: the ADU needs 1 parking space and a discretionary review
# (the design example; baseline-zoning.yaml says otherwise for Gainesville).
DESIGN_PARCEL: dict[str, Any] = {
    "use_code": "001",
    "zoning_class": "single_family",
    "lot_sqft": 9600.0,
    "just_value": 268_400.0,
    "living_area": 1480,
    "year_built": 1962,
    "homestead": True,
    "flood_zone": "X",
    "transit_dist_m": 0.3 * 1609.344,
    "total_millage": 21.4,
    "rent_1br": 1560.0,
    "rent_2br": 1850.0,
    "rent_premium_new_build": 0.10,
}
DESIGN_ADU_FEE = 4120.0


def table(n: int = 1, **over: list[Any]) -> pa.Table:
    """Design fixture parcels; a keyword replaces one column (a list of n values)."""
    columns: dict[str, Any] = {}
    for name, value in DESIGN_PARCEL.items():
        columns[name] = over.get(name, [value] * n)
    for b in (0, 3, 4):
        columns[f"rent_{b}br"] = over.get(f"rent_{b}br", [1000.0] * n)
    return pa.table(
        {k: pa.array(v, TYPES.get(k, pa.float64())) for k, v in columns.items()}
    )


TYPES = {
    "use_code": pa.string(),
    "zoning_class": pa.string(),
    "flood_zone": pa.string(),
    "living_area": pa.int64(),
    "year_built": pa.int64(),
    "homestead": pa.bool_(),
}


def fields(n: int = 1, **over: float | bool) -> dict[str, Any]:
    """Pro forma fields of one side; numbers NaN unless given, flags False."""
    numbers = {
        "adu_parking_spaces": np.nan,
        "parking_min_per_unit": np.nan,
        "fee_per_unit_usd": np.nan,
        "fee_multiplier": np.nan,
    }
    flags = {"adu_allowed_by_right": False, "approval_by_right": False}
    out: dict[str, Any] = {}
    for k, v in (numbers | {k: v for k, v in over.items() if k in numbers}).items():
        out[k] = np.full(n, v, dtype=np.float64)
    for k, v in (flags | {k: v for k, v in over.items() if k in flags}).items():
        out[k] = np.full(n, bool(v))
    return out


def design_today() -> dict[str, Any]:
    return fields(adu_parking_spaces=1.0, fee_per_unit_usd=DESIGN_ADU_FEE)


def design_bill() -> dict[str, Any]:
    return fields(
        adu_parking_spaces=0.0,
        fee_per_unit_usd=DESIGN_ADU_FEE,
        adu_allowed_by_right=True,
    )


def one(option: str, units: float, f: dict[str, Any], **kw: Any) -> ProForma:
    params = kw.pop("params", None) or default_params()
    parcels = kw.pop("parcels", None) or table()
    side = kw.pop("side", "bill")
    return proforma(option, np.array([units]), f, parcels, params, side, **kw)


def test_design_fixture_gainesville_adu_is_feasible_under_the_bill() -> None:
    pf = one("adu", 1, design_bill())
    assert pf.feasible[0]
    assert pf.residual[0] >= pf.threshold[0] == 0.0
    assert pf.cost_parking[0] == 0.0 and pf.cost_review[0] == 0.0
    assert pf.cost_fees[0] == DESIGN_ADU_FEE


def test_design_fixture_gainesville_adu_is_not_feasible_today_because_of_parking_and_review_cost() -> (  # noqa: E501
    None
):
    params = default_params()
    pf = one("adu", 1, design_today(), side="today")
    assert not pf.feasible[0]
    assert pf.cost_parking[0] == params["parking_cost_surface_per_space"]
    assert pf.cost_review[0] == params["review_cost_discretionary_usd"]
    k = 1.0 + params["builder_margin"]
    without = pf.residual[0] + (pf.cost_parking[0] + pf.cost_review[0]) * k
    assert without >= pf.threshold[0]


def test_design_fixture_gainesville_teardown_options_are_not_feasible() -> None:
    # Most units the missing middle and transit benchmarks would allow (illustrative).
    for option, units in zip(TEARDOWN, (2, 4, 6, 6), strict=True):
        pf = one(option, units, design_bill())
        assert pf.teardown[0]
        assert pf.threshold[0] == DESIGN_PARCEL["just_value"]
        assert not pf.feasible[0], option


def test_design_fixture_gainesville_adu_value_matches_the_hand_calculation() -> None:
    # V = 1,560 x 12 x 1.10 x 0.95 x 0.70 / (0.055 + 0.0214) = 179,236.02
    # C = 600 x 200 x 1.25 + 4,120 = 154,120; residual = V - 1.15 C = 1,998.02
    pf = one("adu", 1, design_bill())
    assert pf.value[0] == pytest.approx(1560 * 12 * 1.1 * 0.95 * 0.7 / 0.0764)
    assert pf.cost_hard_soft[0] == pytest.approx(150_000.0)
    assert pf.cost_total[0] == pytest.approx(154_120.0)
    assert pf.residual[0] == pytest.approx(pf.value[0] - 1.15 * 154_120.0)


def test_break_even_is_clipped_and_flagged_outside_the_range() -> None:
    params = default_params()
    lo, hi = params["breakeven_multiplier_min"], params["breakeven_multiplier_max"]
    rich = table(rent_1br=[1_000_000.0])
    pf = one("adu", 1, design_bill(), parcels=rich)
    assert pf.breakeven_cost_multiplier[0] == hi
    assert CLIP_FLAGS[pf.clip_flag_cost[0]] == "clipped_high"
    assert pf.breakeven_rent_multiplier[0] == lo
    assert CLIP_FLAGS[pf.clip_flag_rent[0]] == "clipped_low"
    poor = table(rent_1br=[1.0])
    pf = one("adu", 1, design_bill(), parcels=poor)
    assert pf.breakeven_cost_multiplier[0] == lo
    assert CLIP_FLAGS[pf.clip_flag_cost[0]] == "clipped_low"
    assert pf.breakeven_rent_multiplier[0] == hi
    assert CLIP_FLAGS[pf.clip_flag_rent[0]] == "clipped_high"


def test_break_even_inside_the_range_is_not_flagged() -> None:
    pf = one("adu", 1, design_bill())
    assert CLIP_FLAGS[pf.clip_flag_cost[0]] == "none"
    assert CLIP_FLAGS[pf.clip_flag_rent[0]] == "none"
    assert 1.0 < pf.breakeven_cost_multiplier[0] < 1.1
    assert 0.9 < pf.breakeven_rent_multiplier[0] < 1.0


def _finite(pf: ProForma) -> None:
    for name in (
        "cost_hard_soft",
        "cost_fees",
        "cost_parking",
        "cost_review",
        "insurance",
        "cost_total",
        "value",
        "residual",
        "threshold",
        "breakeven_cost_multiplier",
        "breakeven_rent_multiplier",
    ):
        assert np.isfinite(getattr(pf, name)).all(), name


def test_zero_denominators_give_no_inf_or_nan() -> None:
    params = default_params()
    # cap_rate + millage = 0: no value, not computed.
    zero_cap = params | {"cap_rate": 0.0}
    parcels = table(total_millage=[0.0])
    with np.errstate(all="raise"):
        pf = one("adu", 1, design_bill(), parcels=parcels, params=zero_cap)
    _finite(pf)
    assert not pf.computed[0] and not pf.feasible[0]
    assert CLIP_FLAGS[pf.clip_flag_cost[0]] == "not_computed"
    # K = 0 (hard cost 0) and V = 0 (rent 0): computed, multipliers clipped.
    free = params | {"hard_cost_per_sqft": 0.0}
    with np.errstate(all="raise"):
        pf = one("adu", 1, design_bill(), params=free)
    _finite(pf)
    assert CLIP_FLAGS[pf.clip_flag_cost[0]] == "clipped_high"
    with np.errstate(all="raise"):
        pf = one("adu", 1, design_bill(), parcels=table(rent_1br=[0.0]))
    _finite(pf)
    assert pf.value[0] == 0.0
    assert CLIP_FLAGS[pf.clip_flag_rent[0]] == "clipped_high"
    assert CLIP_FLAGS[pf.clip_flag_cost[0]] == "clipped_low"
    # V = 0 and C = 0 with threshold 0: any rent breaks even.
    with np.errstate(all="raise"):
        pf = one(
            "adu",
            1,
            fields(
                adu_parking_spaces=0.0, fee_per_unit_usd=0.0, adu_allowed_by_right=True
            ),
            parcels=table(rent_1br=[0.0]),
            params=free,
        )
    _finite(pf)
    assert pf.feasible[0]
    assert CLIP_FLAGS[pf.clip_flag_rent[0]] == "clipped_low"
    assert CLIP_FLAGS[pf.clip_flag_cost[0]] == "clipped_high"


def test_missing_inputs_are_not_computed_and_never_feasible() -> None:
    parcels = table(
        4,
        rent_2br=[None, 1850.0, 1850.0, 1850.0],
        total_millage=[21.4, None, 21.4, 21.4],
        just_value=[268_400.0, 268_400.0, None, 268_400.0],
        living_area=[1480, 1480, 1480, None],
    )
    rich = default_params() | {"hard_cost_per_sqft": 1.0, "fee_per_unit_default_usd": 0}
    pf = proforma("duplex", np.full(4, 2), fields(4), parcels, rich, "bill")
    assert not pf.computed.any() and not pf.feasible.any()
    _finite(pf)
    assert {CLIP_FLAGS[i] for i in pf.clip_flag_rent} == {"not_computed"}


def test_zero_units_are_not_computed_and_never_feasible() -> None:
    pf = one("adu", 0, design_bill(), parcels=table(rent_1br=[1e6]))
    assert not pf.computed[0] and not pf.feasible[0]
    assert pf.cost_total[0] == 0.0 and pf.value[0] == 0.0


def test_insurance_is_zero_with_source_none() -> None:
    pf = one("duplex", 2, design_bill())
    assert INSURANCE_SOURCE == "none" == pf.insurance_source
    assert (pf.insurance == 0.0).all()
    lines = pf.cost_hard_soft + pf.cost_fees + pf.cost_parking + pf.cost_review
    assert pf.cost_total[0] == pytest.approx(lines[0])


def _side(path: Path, parcels: pa.Table, baseline: Any) -> tuple[dict[str, Any], ...]:
    rf = load_rules(path)
    resolved = apply_scope(resolve(rf, baseline, parcels), in_scope(rf, parcels))
    return resolved.today, resolved.bill


def _county_parcels(n: int) -> pa.Table:
    return table(n).append_column("county_fips", pa.array(["12001"] * n))


def test_parking_benchmark_changes_only_the_parking_cost_line() -> None:
    # Gainesville single family has no parking minimum; 2 spaces is illustrative.
    baseline = load_baseline(BASELINE).with_overrides(
        {"single_family": {"parking_min_per_unit": 2.0}}
    )
    parcels = _county_parcels(1)
    today, bill = _side(RULES / "parking-benchmark.yaml", parcels, baseline)
    params = default_params()
    for option, units in (("adu", 1), ("duplex", 2), ("small_apartments", 6)):
        a = proforma(option, np.array([units]), today, parcels, params, "today")
        b = proforma(option, np.array([units]), bill, parcels, params, "bill")
        assert a.cost_parking[0] > 0.0 == b.cost_parking[0], option
        for name in (
            "cost_hard_soft",
            "cost_fees",
            "cost_review",
            "value",
            "threshold",
        ):
            assert getattr(a, name)[0] == getattr(b, name)[0], (option, name)
        assert a.cost_total[0] - b.cost_total[0] == pytest.approx(a.cost_parking[0])


def test_fee_benchmark_halves_the_fee_line() -> None:
    parcels = _county_parcels(1)
    today, bill = _side(RULES / "fees-benchmark.yaml", parcels, load_baseline(BASELINE))
    params = default_params()
    a = proforma("duplex", np.array([2]), today, parcels, params, "today")
    b = proforma("duplex", np.array([2]), bill, parcels, params, "bill")
    assert a.cost_fees[0] == 2 * params["fee_per_unit_default_usd"]
    assert b.cost_fees[0] == pytest.approx(a.cost_fees[0] / 2)
    for name in ("cost_hard_soft", "cost_parking", "cost_review", "value"):
        assert getattr(a, name)[0] == getattr(b, name)[0], name


def test_a_rule_fee_per_unit_replaces_the_default() -> None:
    pf = one("duplex", 2, fields(fee_per_unit_usd=12_000.0, fee_multiplier=0.25))
    assert pf.cost_fees[0] == 2 * 12_000.0 * 0.25


def test_an_adu_fee_setting_replaces_the_default_for_adus_only() -> None:
    params = default_params()
    cfg = replace(default_settings(), adu_fee_per_unit_usd=DESIGN_ADU_FEE)
    assert one("adu", 1, fields()).cost_fees[0] == params["fee_per_unit_default_usd"]
    assert one("adu", 1, fields(), settings=cfg).cost_fees[0] == DESIGN_ADU_FEE
    duplex = one("duplex", 2, fields(), settings=cfg)
    assert duplex.cost_fees[0] == 2 * params["fee_per_unit_default_usd"]
    ruled = one("adu", 1, fields(fee_per_unit_usd=9000.0), settings=cfg)
    assert ruled.cost_fees[0] == 9000.0


def test_teardown_threshold_is_just_value_plus_demolition() -> None:
    params = default_params() | {"demolition_cost_per_sqft": 10.5}
    parcels = table(
        2,
        use_code=["001", "000"],
        living_area=[1480, None],
        just_value=[268_400.0, 90_000.0],
    )
    pf = proforma("duplex", np.array([2, 2]), fields(2), parcels, params, "bill")
    assert pf.threshold[0] == 268_400.0 + 10.5 * 1480
    assert pf.threshold[1] == 90_000.0
    assert pf.teardown.tolist() == [True, False]
    assert not pf.demolition_not_included.any()
    adu = proforma("adu", np.array([1, 1]), fields(2), parcels, params, "bill")
    assert (adu.threshold == 0.0).all() and not adu.teardown.any()


def test_teardown_rows_are_flagged_when_demolition_cost_is_zero() -> None:
    params = default_params() | {"demolition_cost_per_sqft": 0.0}
    parcels = table(2, use_code=["001", "000"], living_area=[1480, None])
    pf = proforma("duplex", np.array([2, 2]), fields(2), parcels, params, "bill")
    assert pf.demolition_not_included.tolist() == [True, False]
    assert DEMOLITION_NOTE == "demolition cost not included"


def test_review_cost_applies_only_when_the_path_is_not_by_right() -> None:
    params = default_params()
    review = params["review_cost_discretionary_usd"]
    assert one("duplex", 2, fields()).cost_review[0] == review
    assert one("duplex", 2, fields(approval_by_right=True)).cost_review[0] == 0.0
    assert one("adu", 1, fields(approval_by_right=True)).cost_review[0] == review
    assert one("adu", 1, fields(adu_allowed_by_right=True)).cost_review[0] == 0.0


def test_parking_uses_surface_or_structured_cost_by_option() -> None:
    params = default_params()
    f = fields(parking_min_per_unit=1.5)
    duplex = one("duplex", 2, f)
    assert duplex.cost_parking[0] == 3 * params["parking_cost_surface_per_space"]
    apartments = one("small_apartments", 6, f)
    assert apartments.cost_parking[0] == 9 * params["parking_cost_structured_per_space"]
    cfg = replace(
        default_settings(),
        structured_parking={**default_settings().structured_parking, "duplex": True},
    )
    duplex = one("duplex", 2, f, settings=cfg)
    assert duplex.cost_parking[0] == 3 * params["parking_cost_structured_per_space"]


def test_adu_parking_is_the_lower_of_the_adu_and_per_unit_minimums() -> None:
    params = default_params()
    space = params["parking_cost_surface_per_space"]
    assert one("adu", 1, fields(adu_parking_spaces=1.0)).cost_parking[0] == space
    f = fields(adu_parking_spaces=1.0, parking_min_per_unit=0.0)
    assert one("adu", 1, f).cost_parking[0] == 0.0
    assert one("adu", 1, fields()).cost_parking[0] == 0.0
    cfg = replace(default_settings(), parking_not_found=1.0)
    assert one("adu", 1, fields(), settings=cfg).cost_parking[0] == space


def test_rent_bedrooms_come_from_the_assumptions_or_the_settings() -> None:
    pf = one("duplex", 2, fields())
    assert pf.rent_column == "rent_2br"
    assert one("adu", 1, fields()).rent_column == "rent_1br"
    cfg = replace(default_settings(), rent_bedrooms={"duplex": 3})
    assert one("duplex", 2, fields(), settings=cfg).rent_column == "rent_3br"


def test_value_is_capitalized_net_rent_with_millage_in_the_cap_rate() -> None:
    p = default_params()
    pf = one("triplex_fourplex", 4, fields())
    net = 4 * 1850 * 12 * (1 + DESIGN_PARCEL["rent_premium_new_build"])
    net *= (1 - p["vacancy_rate"]) * (1 - p["operating_expense_share"])
    assert pf.value[0] == pytest.approx(net / (p["cap_rate"] + 21.4 / 1000))
    assert pf.cost_hard_soft[0] == pytest.approx(
        4 * p["unit_sqft_multi"] * p["hard_cost_per_sqft"] * (1 + p["soft_cost_share"])
    )


def test_residual_at_one_and_one_is_the_stored_residual() -> None:
    pf = one("duplex", 2, design_bill())
    assert residual_at(1.0, 1.0, pf, 0) == pytest.approx(pf.residual[0])


def test_every_option_but_keep_has_a_pro_forma() -> None:
    assert ("adu", *TEARDOWN) == PRO_FORMA_OPTIONS
    with pytest.raises(ValueError, match="keep"):
        one("keep", 1, fields())
    with pytest.raises(ValueError, match="side"):
        one("adu", 1, fields(), side="tomorrow")


def test_units_must_match_the_parcels() -> None:
    with pytest.raises(ValueError, match="units"):
        proforma("adu", np.array([1, 1]), fields(), table(), default_params(), "bill")


@pytest.mark.parametrize(
    ("key", "value"),
    [
        ("vacancy_rate", 1.0),
        ("operating_expense_share", -0.1),
        ("builder_margin", -1.0),
        ("hard_cost_per_sqft", -1.0),
        ("breakeven_multiplier_min", 0.0),
        ("breakeven_multiplier_max", 0.05),
        ("unit_sqft_multi", 0.0),
        ("rent_premium_new_build", -1.0),
        ("bedrooms_multi", 5.0),
        ("bedrooms_adu", 1.5),
    ],
)
def test_out_of_range_parameters_are_refused(key: str, value: float) -> None:
    with pytest.raises(ValueError, match=key):
        one("duplex", 2, fields(), params=default_params() | {key: value})


def test_settings_refuse_negative_parking_and_bad_bedrooms() -> None:
    with pytest.raises(ValueError, match="parking_not_found"):
        replace(default_settings(), parking_not_found=-1.0)
    with pytest.raises(ValueError, match="bedrooms"):
        replace(default_settings(), rent_bedrooms={"adu": 5})
    with pytest.raises(ValueError, match="adu_fee_per_unit_usd"):
        replace(default_settings(), adu_fee_per_unit_usd=-1.0)


def test_a_precomputed_living_area_is_used() -> None:
    parcels = table()
    pf = one("duplex", 2, fields(), parcels=parcels, living=np.array([0.0]))
    assert not pf.teardown[0]


def test_the_new_build_premium_is_each_parcels_county_value() -> None:
    parcels = table(2, rent_premium_new_build=[0.0, 0.25])
    pf = proforma(
        "duplex", np.array([2, 2]), fields(2), parcels, default_params(), "bill"
    )
    assert pf.computed.all()
    assert pf.value[1] / pf.value[0] == pytest.approx(1.25)


def test_a_parcel_with_a_null_premium_is_not_computed_and_gets_no_value() -> None:
    parcels = table(2, rent_premium_new_build=[0.1, None])
    pf = proforma(
        "duplex", np.array([2, 2]), fields(2), parcels, default_params(), "bill"
    )
    assert list(pf.computed) == [True, False]
    assert pf.value[1] == 0.0 and not pf.feasible[1]


def test_the_premium_assumption_moves_no_parcel_value_the_draws_sweep_it() -> None:
    p = default_params()
    base = one("duplex", 2, fields())
    moved = one("duplex", 2, fields(), params=p | {"rent_premium_new_build": 0.5})
    assert moved.value[0] == pytest.approx(base.value[0])
