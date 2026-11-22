"""V20-check fix 2 (lead decision 2026-11-22, option (a) and reading (1)): an ADU size
cap is a maximum; the benchmark's "ADUs of at least 600 square feet are allowed" is a
floor on the cap, never a forced build size.

The ADU is priced at the best allowed size: min(unit_sqft_adu, the side's cap,
today's cap) while value is not size-scaled (adu_size_cap_today_sqft, never lifted),
and envelope.adu_fits tests that priced size. So relaxing any ADU limit never lowers a
parcel's ADU eligibility or residual (property test below).
"""

from __future__ import annotations

from typing import Any

import numpy as np
from b2p.envelope import adu_fits, adu_size
from hypothesis import given, settings
from hypothesis import strategies as st
from test_envelope import PARAMS, parcels
from test_envelope import fields as env_fields
from test_proforma import design_bill, design_today, one, table

CAPS = st.one_of(st.just(float("nan")), st.floats(150.0, 1200.0))


def test_a_cap_floor_does_not_force_the_footprint() -> None:
    # 4,160 sqft lot leaves 600 sqft: a 700 sqft cap floor allows, never requires, 700
    lot = parcels([4160.0])
    assert adu_fits(env_fields(1, adu_min_size_sqft=700.0), lot, PARAMS)[0]


def test_a_lifted_cap_keeps_today_s_size() -> None:
    f = {
        "adu_max_size_sqft": np.array([np.nan]),
        "adu_size_cap_today_sqft": np.array([400.0]),
    }
    assert np.asarray(adu_size(f, PARAMS)).tolist() == [400.0]


def test_a_tighter_bill_cap_is_priced() -> None:
    f = {
        "adu_max_size_sqft": np.array([300.0]),
        "adu_size_cap_today_sqft": np.array([500.0]),
    }
    assert np.asarray(adu_size(f, PARAMS)).tolist() == [300.0]


Side = dict[str, Any]


def _sides(cap: float, floor: float, lifted: bool) -> tuple[Side, Side]:
    today = design_today() | {
        "adu_max_size_sqft": np.array([cap]),
        "adu_size_cap_today_sqft": np.array([cap]),
    }
    bill_cap = np.nan if lifted else (cap if np.isnan(cap) else max(cap, floor))
    bill = design_bill() | {
        "adu_max_size_sqft": np.array([bill_cap]),
        "adu_size_cap_today_sqft": np.array([cap]),
        "adu_min_size_sqft": np.array([floor]),
    }
    return today, bill


@settings(max_examples=60, deadline=None)
@given(
    cap=CAPS,
    floor=st.sampled_from([float("nan"), 600.0, 700.0]),
    lifted=st.booleans(),
    lot=st.floats(2500.0, 12000.0),
)
def test_relaxing_any_adu_limit_never_lowers_eligibility_or_residual(
    cap: float, floor: float, lifted: bool, lot: float
) -> None:
    today, bill = _sides(cap, floor, lifted)
    env_t = env_fields(1) | {"adu_min_size_sqft": np.array([np.nan])}
    env_t |= {k: today[k] for k in ("adu_max_size_sqft", "adu_size_cap_today_sqft")}
    env_b = env_fields(1) | {
        k: bill[k]
        for k in ("adu_max_size_sqft", "adu_size_cap_today_sqft", "adu_min_size_sqft")
    }
    lots = parcels([lot])
    assert adu_fits(env_b, lots, PARAMS)[0] >= adu_fits(env_t, lots, PARAMS)[0]
    rich = table(rent_1br=[2500.0])
    r_t = one("adu", 1, today, side="today", parcels=rich).residual[0]
    r_b = one("adu", 1, bill, parcels=rich).residual[0]
    assert r_b >= r_t - 1e-6 * max(1.0, abs(r_t))


def test_the_bill_cap_rises_to_the_cap_floor_and_no_cap_stays_no_cap() -> None:
    from b2p import scenario

    bill = {
        "adu_min_size_sqft": np.array([600.0, 600.0, np.nan, 600.0]),
        "adu_max_size_sqft": np.array([400.0, 900.0, 400.0, np.nan]),
    }
    scenario._cap_floor(bill)  # noqa: SLF001
    got = bill["adu_max_size_sqft"].tolist()
    assert got[:3] == [600.0, 900.0, 400.0] and np.isnan(got[3])


# V20-vac (checker of V20-check, LOW): a cap of 0 sq ft. No source sets one (the
# baseline's caps are 800 to 1,700 sq ft, or a share of the living area); a share of
# a 0 sq ft living area computes to 0. A priced size <= 0 is no ADU, explicitly: it
# never fits. Today's cap <= 0 builds nothing, so it is not carried onto the bill.


def test_a_zero_cap_is_no_adu_even_on_a_large_lot() -> None:
    f = env_fields(1) | {"adu_max_size_sqft": np.array([0.0])}
    assert np.asarray(adu_size(f, PARAMS)).tolist() == [0.0]
    assert not adu_fits(f, parcels([30000.0]), PARAMS)[0]


def test_a_lifted_zero_cap_prices_the_modeled_size() -> None:
    f = env_fields(1) | {
        "adu_max_size_sqft": np.array([np.nan]),
        "adu_size_cap_today_sqft": np.array([0.0]),
    }
    assert np.asarray(adu_size(f, PARAMS)).tolist() == [600.0]
    assert adu_fits(f, parcels([30000.0]), PARAMS)[0]
