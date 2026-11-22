"""Tests of the V14a for-sale valuation (D-1.44, FI-15) and the effective tax rate
(A1-5a row 5) in the pro forma and the envelope. Session V14a made them; every price,
size and cost here is a synthetic fixture, never real data."""

from typing import Any

import numpy as np
import pytest
from b2p.envelope import fit
from b2p.proforma import ForSale, proforma
from test_proforma import default_params, fields, table

N = 6
HARD = 300_000.0  # synthetic BPS 1-unit value per unit


def sale(price: float = 180.0, sqft: float = 1_900.0) -> ForSale:
    return ForSale(np.full(N, price), np.full(N, sqft), np.full(N, sqft))


def run(option: str, params: Any = None, **kw: Any) -> Any:
    p = params or default_params()
    parcels = kw.pop("parcels", None) or table(N, just_value=[50_000.0] * N)
    return proforma(
        option, np.full(N, 2.0), fields(N), parcels, p, "bill",
        hard_unit=np.full(N, HARD), **kw,
    )  # fmt: skip


def test_for_sale_value_is_units_x_sqft_x_price() -> None:
    pf = run("townhouse", for_sale=sale())
    assert pf.computed.all() and (pf.valuation == 1).all()
    assert pf.value == pytest.approx(np.full(N, 2.0 * 1_900.0 * 180.0), rel=0)


def test_for_sale_path_never_uses_cap_or_millage() -> None:
    p = default_params()
    a = run("townhouse", p, for_sale=sale())
    b = run(
        "townhouse", p | {"cap_rate": 0.2},
        parcels=table(N, just_value=[50_000.0] * N, total_millage=[90.0] * N),
        for_sale=sale(), just_over_market=np.full(N, 0.5),
    )  # fmt: skip
    assert np.array_equal(a.value, b.value)


def test_hard_cost_per_sqft_times_median_sqft_is_the_bps_value_per_unit() -> None:
    p = default_params()
    pf = run("townhouse", p, for_sale=sale())
    # V11e WP2d: a for-sale option takes the for-sale soft share (selling costs only).
    scale = p["hard_cost_scale_1_to_4_units"] * (1.0 + p["soft_cost_share_for_sale"])
    assert pf.cost_hard_soft == pytest.approx(np.full(N, 2.0 * HARD * scale), rel=1e-15)
    # A unit twice the reference size costs twice (linear in sq ft, FI-15).
    big = ForSale(np.full(N, 180.0), np.full(N, 3_800.0), np.full(N, 1_900.0))
    pf2 = run("townhouse", p, for_sale=big)
    assert pf2.cost_hard_soft == pytest.approx(2 * pf.cost_hard_soft, rel=1e-15)


def test_for_sale_option_never_reads_unit_sqft_multi() -> None:
    p = default_params()
    a = run("townhouse", p, for_sale=sale())
    b = run("townhouse", p | {"unit_sqft_multi": 4_321.0}, for_sale=sale())
    for name in ("value", "cost_hard_soft", "cost_fees", "cost_total", "residual"):
        assert np.array_equal(getattr(a, name), getattr(b, name)), name
    parcels = table(N, lot_sqft=[20_000.0] * N)
    f = {
        k: np.full(N, np.nan)
        for k in ("max_units", "max_density_du_per_acre", "min_lot_per_unit_sqft")
    }
    env_fields = fields(N) | f | _envelope_fields()
    one = fit("townhouse", env_fields, parcels, p, unit_sqft=np.full(N, 1_900.0))
    two = fit(
        "townhouse", env_fields, parcels, p | {"unit_sqft_multi": 4_321.0},
        unit_sqft=np.full(N, 1_900.0),
    )  # fmt: skip
    assert np.array_equal(one.units, two.units)


def _envelope_fields() -> dict[str, Any]:
    from b2p.envelope import STORY_FIELDS, UNIT_CAP_FIELDS

    out: dict[str, Any] = {}
    for name in (*UNIT_CAP_FIELDS["townhouse"], *STORY_FIELDS["townhouse"]):
        out[name] = np.full(N, np.nan)
    for name in (
        "lot_coverage_max",
        "transit_distance_m",
        "transit_density_du_per_acre",
    ):
        out[name] = np.full(N, np.nan)
    return out


def test_no_sdf_cell_keeps_rent_cap_and_rent_options_ignore_for_sale() -> None:
    p = default_params()
    old = run("townhouse", p)
    nan = run("townhouse", p, for_sale=sale(price=float("nan")))
    assert (nan.valuation == 0).all()
    assert np.array_equal(old.value, nan.value)
    d0 = run("duplex", p)
    d1 = run("duplex", p, for_sale=sale())
    for name in ("value", "cost_hard_soft", "cost_fees", "residual", "feasible"):
        assert np.array_equal(getattr(d0, name), getattr(d1, name)), name
    assert (d1.valuation == 0).all()


def test_etr_with_just_over_market_one_reproduces_the_old_denominator() -> None:
    p = default_params()
    old = run("duplex", p)
    one = run("duplex", p, just_over_market=np.ones(N))
    for name in ("value", "residual", "breakeven_rent_multiplier", "feasible"):
        assert np.array_equal(getattr(old, name), getattr(one, name)), name


def test_etr_scales_the_millage_term_only() -> None:
    p = default_params()
    jm = 1.0 / 1.19
    pf = run("duplex", p, just_over_market=np.full(N, jm))
    base = run("duplex", p)
    m = float(table(1).column("total_millage")[0].as_py())
    want = base.value * (p["cap_rate"] + m / 1000.0) / (p["cap_rate"] + m / 1000.0 * jm)
    assert pf.value == pytest.approx(want, rel=1e-14)
