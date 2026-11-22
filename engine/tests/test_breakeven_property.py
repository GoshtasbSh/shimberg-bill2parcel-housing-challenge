# These property tests check the break-even multipliers of the pro forma step: at the
# stored cost or rent multiplier the residual equals the threshold within rounding, and
# a clipped multiplier lies on the side its flag names. Session 04 made them; V14b
# draws the construction financing too (piecewise loan).
from typing import Any

import numpy as np
import pyarrow as pa
from b2p.proforma import CLIP_FLAGS, PRO_FORMA_OPTIONS, ProForma, residual_at
from hypothesis import given, settings
from hypothesis import strategies as st
from legacy_cost import proforma

RENT_BEDROOMS = 2

money = st.floats(min_value=0.0, max_value=5e6, allow_nan=False)
share = st.floats(min_value=0.0, max_value=0.9, allow_nan=False)


@st.composite
def cases(draw: st.DrawFn) -> tuple[str, ProForma]:
    option = draw(st.sampled_from(PRO_FORMA_OPTIONS))
    units = draw(st.integers(min_value=1, max_value=40))
    lo = draw(st.floats(min_value=0.01, max_value=1.0))
    params = {
        "hard_cost_per_sqft": draw(st.floats(min_value=0.0, max_value=800.0)),
        "hard_cost_scale_1_to_4_units": draw(st.floats(min_value=0.0, max_value=2.0)),
        "hard_cost_scale_5_plus_units": draw(st.floats(min_value=0.0, max_value=2.0)),
        "soft_cost_share": draw(share),
        "builder_margin": draw(st.floats(min_value=0.0, max_value=0.5)),
        # V11e WP2d: the for-sale stack (options valued for sale take these).
        "soft_cost_share_for_sale": draw(share),
        "builder_margin_for_sale": draw(st.floats(min_value=0.0, max_value=0.5)),
        "cap_rate": draw(st.floats(min_value=0.01, max_value=0.15)),
        "rent_premium_new_build": draw(st.floats(min_value=-0.5, max_value=1.0)),
        "operating_expense_share": draw(share),
        "vacancy_rate": draw(share),
        "demolition_cost_per_sqft": draw(st.floats(min_value=0.0, max_value=50.0)),
        "parking_cost_surface_per_space": draw(st.floats(0.0, 2e4)),
        "parking_cost_structured_per_space": draw(st.floats(0.0, 1e5)),
        "review_cost_discretionary_usd": draw(st.floats(0.0, 5e4)),
        "unit_sqft_adu": draw(st.floats(min_value=200.0, max_value=1200.0)),
        "unit_sqft_multi": draw(st.floats(min_value=400.0, max_value=2000.0)),
        "bedrooms_adu": float(RENT_BEDROOMS),
        "bedrooms_multi": float(RENT_BEDROOMS),
        "breakeven_multiplier_min": lo,
        "breakeven_multiplier_max": lo
        * draw(st.floats(min_value=1.5, max_value=100.0)),
        # V14b: construction financing, both loan regimes reachable.
        "interest_rate": draw(st.floats(min_value=0.0, max_value=0.2)),
        "loan_to_cost": draw(st.floats(min_value=0.0, max_value=1.0)),
        "loan_to_value_cap_1_to_4_units": draw(st.floats(0.0, 1.0)),
        "loan_to_value_cap_5_plus_units": draw(st.floats(0.0, 1.0)),
        "construction_months_1_unit": draw(st.floats(0.0, 36.0)),
        "construction_months_2_to_4_units": draw(st.floats(0.0, 36.0)),
        "construction_months_5_plus_units": draw(st.floats(0.0, 36.0)),
    }
    living = draw(st.one_of(st.none(), st.integers(min_value=1, max_value=6000)))
    parcels = pa.table(
        {
            "use_code": pa.array(["001" if living else "000"], pa.string()),
            "just_value": pa.array([draw(money)], pa.float64()),
            "living_area": pa.array([living], pa.int64()),
            "total_millage": pa.array([draw(st.floats(0.0, 40.0))], pa.float64()),
            f"rent_{RENT_BEDROOMS}br": pa.array([draw(st.floats(0.0, 2e4))]),
            # V12: the new-build premium is a per-parcel county value (rents-acs).
            "rent_premium_new_build": pa.array(
                [draw(st.floats(min_value=-0.5, max_value=1.0))], pa.float64()
            ),
        }
    )
    fields: dict[str, Any] = {
        "adu_parking_spaces": np.array([draw(st.floats(0.0, 3.0))]),
        "parking_min_per_unit": np.array([draw(st.floats(0.0, 3.0))]),
        "fee_per_unit_usd": np.array([draw(st.one_of(st.just(np.nan), money))]),
        "fee_multiplier": np.array([draw(st.floats(0.0, 2.0))]),
        "adu_allowed_by_right": np.array([draw(st.booleans())]),
        "approval_by_right": np.array([draw(st.booleans())]),
    }
    side = draw(st.sampled_from(("today", "bill")))
    pf = proforma(option, np.array([units]), fields, parcels, params, side)
    return option, pf


def _tolerance(pf: ProForma) -> float:
    # A multiplier up to the range top scales value or hard cost before rounding.
    k = 1.0 + pf.margin
    top = pf.max_multiplier * max(abs(pf.value[0]), pf.cost_total[0] * k)
    return max(top, abs(pf.threshold[0]), 1.0) * 1e-9


@settings(max_examples=400, deadline=None)
@given(cases())
def test_evaluating_at_the_stored_cost_multiplier_returns_the_threshold(
    case: tuple[str, ProForma],
) -> None:
    _, pf = case
    assert pf.computed[0]
    m = float(pf.breakeven_cost_multiplier[0])
    flag = CLIP_FLAGS[pf.clip_flag_cost[0]]
    got, want, tol = residual_at(m, 1.0, pf, 0), float(pf.threshold[0]), _tolerance(pf)
    assert np.isfinite(m)
    if flag == "none":
        assert abs(got - want) <= tol
    elif flag == "clipped_high":
        # The true multiplier is above the range: still feasible at the top.
        assert m == pf.max_multiplier and got >= want - tol
    else:
        assert flag == "clipped_low"
        assert m == pf.min_multiplier and got <= want + tol


@settings(max_examples=400, deadline=None)
@given(cases())
def test_evaluating_at_the_stored_rent_multiplier_returns_the_threshold(
    case: tuple[str, ProForma],
) -> None:
    _, pf = case
    assert pf.computed[0]
    m = float(pf.breakeven_rent_multiplier[0])
    flag = CLIP_FLAGS[pf.clip_flag_rent[0]]
    got, want, tol = residual_at(1.0, m, pf, 0), float(pf.threshold[0]), _tolerance(pf)
    assert np.isfinite(m)
    if flag == "none":
        assert abs(got - want) <= tol
    elif flag == "clipped_high":
        # The true multiplier is above the range: still short of the threshold.
        assert m == pf.max_multiplier and got <= want + tol
    else:
        assert flag == "clipped_low"
        assert m == pf.min_multiplier and got >= want - tol
