"""Tests of the V13 cap-rate draw fix (D-1.36) and the acquisition floor (D-1.16).

The drawn cap rate moves value by (cap0 + m) / (cap + m), m = millage / 1000, read
per atom at its exact millage; the floor adds the deed stamp tax. Session V13 made it.
"""

from pathlib import Path
from typing import Any

import numpy as np
import pytest
from b2p import states
from b2p.assumptions import load_assumptions
from b2p.draws import RentSplit, cap_factor, draw_frame, frame_at, percentile_value
from b2p.histograms import Stratum, feasible_rule, from_points, rule_sign
from b2p.proforma import SALE_RATIO_NOT_FOUND, deed_stamp_rates
from b2p.simulate import _extremes, feasible_by_cell, feasible_units, p_profit
from legacy_cost import proforma
from test_proforma import default_params, fields
from test_proforma import table as design_table
from test_simulate import edges

ROOT = Path(__file__).resolve().parents[2]
DEFAULT = ROOT / "assumptions" / "fl-2026q3.yaml"
ALACHUA = "12001"


def aset() -> Any:
    return load_assumptions(DEFAULT)


def at_cap(cap: float) -> Any:
    """One draw at this cap rate, the rent premium at its set value (ratio 1)."""
    by_key = {a.key: a for a in aset().assumptions}
    premium = float(by_key["rent_premium_new_build"].value)
    return frame_at(aset(), {"cap_rate": cap, "rent_premium_new_build": premium})


def cap_quantiles() -> list[float]:
    by_key = {a.key: a for a in aset().assumptions}
    return [percentile_value(by_key["cap_rate"], q) for q in (0.1, 0.5, 0.9)]


# --- (a) the D-1.36 worked example and the exact factor ---


def test_d136_worked_example_twenty_mills() -> None:
    # 06-DESIGN D-1.36: 20 mills, draw 0.050 vs default 0.055: 0.075 / 0.070, not 1.1.
    f = float(cap_factor(0.055, 0.050, 20.0))
    assert f == pytest.approx(0.075 / 0.070, rel=1e-15)
    assert f == pytest.approx(1.0714285714285714, rel=1e-15)
    assert pytest.approx(1.1) == 0.055 / 0.050
    assert float(cap_factor(0.055, 0.050, 0.0)) == 0.055 / 0.050  # m = 0: old method


def test_frame_rent_mult_is_the_millage_zero_factor_bit_for_bit() -> None:
    frame = draw_frame(aset(), 64, 5)
    split = frame.rent_split()
    assert isinstance(split, RentSplit)
    old = frame.premium_mult * (frame.cap_base / frame.cap_rate)
    assert np.array_equal(frame.rent_mult, old)
    assert np.array_equal(split.at(0.0), frame.rent_mult)
    at = split.at(np.array([0.0, 20.0, 25.5196]))
    assert at.shape == (64, 3)
    assert np.array_equal(at[:, 1], split.at(20.0))


@pytest.mark.parametrize("millage", [0.0, 20.0, 25.5196])
def test_brute_pro_forma_value_at_drawn_cap_matches_the_atom_factor(
    millage: float,
) -> None:
    params = default_params()
    n = 50
    rng = np.random.default_rng(3)
    parcels = design_table(
        n,
        total_millage=[millage] * n,
        rent_2br=list(rng.uniform(600, 6_000, n)),
        just_value=list(rng.uniform(5_000, 900_000, n)),
    )
    base = proforma("duplex", np.full(n, 2.0), fields(n), parcels, params, "bill")
    for cap in cap_quantiles():
        frame = at_cap(cap)
        assert frame.premium_mult[0] == 1.0  # the premium at its set value
        brute = proforma(
            "duplex", np.full(n, 2.0), fields(n), parcels,
            params | {"cap_rate": cap}, "bill",
        )  # fmt: skip
        atom = base.value * frame.rent_at(millage)[0]
        rel = np.abs(atom - brute.value) / np.abs(brute.value)
        assert rel.max() <= 1e-12, (cap, millage)


def test_old_method_overstates_the_cap_effect_where_millage_is_positive() -> None:
    frame = at_cap(0.050)
    old, new = frame.rent_mult[0], frame.rent_at(20.0)[0]
    assert old == pytest.approx(1.1)
    assert new == pytest.approx(0.075 / 0.070)
    assert old / new - 1.0 == pytest.approx(0.0266666666, rel=1e-6)  # +2.7%


def _varied(n: int, seed: int, mills: np.ndarray) -> tuple[Any, np.ndarray]:
    rng = np.random.default_rng(seed)
    m = mills[rng.integers(0, mills.size, n)]
    parcels = design_table(
        n,
        total_millage=list(m),
        rent_2br=list(rng.uniform(600, 6_000, n)),
        just_value=list(rng.uniform(5_000, 900_000, n)),
    )
    return parcels, m


def test_atom_path_feasibility_equals_brute_pro_forma_at_cap_p10_median_p90() -> None:
    params = default_params()
    n = 400
    parcels, m = _varied(n, 8, np.array([0.0, 20.0, 25.5196]))
    units = np.full(n, 2.0)
    base = proforma("duplex", units, fields(n), parcels, params, "bill")
    plain = (base.clip_flag_cost == 0) & (base.clip_flag_rent == 0) & base.computed
    rows = np.flatnonzero(plain)
    assert rows.size > 200
    bc, br = base.breakeven_cost_multiplier[rows], base.breakeven_rent_multiplier[rows]
    strata = [Stratum(ALACHUA, "s1", "bill", "duplex", "vacant")]
    h = from_points(
        strata, np.zeros(rows.size, np.int64), bc, br, units[rows], edges(),
        millage=m[rows],
    )  # fmt: skip
    for cap in cap_quantiles():
        frame = at_cap(cap)
        brute = proforma(
            "duplex", units, fields(n), parcels, params | {"cap_rate": cap}, "bill"
        )
        gap = brute.residual[rows] - brute.threshold[rows]
        clear = np.abs(gap) > 1e-6 * (1.0 + np.abs(brute.value[rows]))
        rent = frame.premium_mult[0] * cap_factor(frame.cap_base, cap, m[rows])
        rule = feasible_rule(bc, br, 1.0, rent)
        assert np.array_equal(rule[clear], gap[clear] >= 0.0), cap
        got, _ = feasible_units(h, np.ones(1), frame.rent_split())
        assert got[0, 0] == float(units[rows][rule].sum()), cap


# --- (b) the exact millage atom key ---


def test_millage_is_an_exact_atom_key() -> None:
    strata = [Stratum(ALACHUA, "s1", "bill", "duplex", "vacant")]
    h = from_points(
        strata, np.zeros(2, np.int64), np.array([1.2, 1.2]), np.array([0.9, 0.9]),
        np.array([2.0, 2.0]), edges(), millage=np.array([20.0, 20.000001]),
    )  # fmt: skip
    assert h.atom_stratum.size == 2
    assert h.atom_millage.tolist() == [20.0, 20.000001]
    same = from_points(
        strata, np.zeros(2, np.int64), np.array([1.2, 1.2]), np.array([0.9, 0.9]),
        np.array([2.0, 2.0]), edges(), millage=np.array([20.0, 20.0]),
    )  # fmt: skip
    assert same.atom_stratum.size == 1 and same.atom_units.tolist() == [4.0]


def test_a_negative_or_nan_millage_is_refused() -> None:
    strata = [Stratum(ALACHUA, "s1", "bill", "duplex", "vacant")]
    for bad in (-1.0, np.nan):
        with pytest.raises(ValueError, match="millage"):
            from_points(
                strata, np.zeros(1, np.int64), np.array([1.2]), np.array([0.9]),
                np.array([2.0]), edges(), millage=np.array([bad]),
            )  # fmt: skip


# --- (c) settle with the new factor against brute draws and a 2^d corner oracle ---


def planted(seed: int, n: int = 3000) -> tuple[Any, np.ndarray]:
    """Atoms over three strata and options, millage 0, 20 mills and a large 200
    mills (synthetic), break-even points near the line so many atoms are open."""
    rng = np.random.default_rng(seed)
    strata = [
        Stratum(ALACHUA, "s1", "bill", o, "vacant")
        for o in ("adu", "duplex", "small_apartments")
    ]
    st = np.sort(rng.integers(0, len(strata), n))
    bc = np.exp(rng.normal(0.0, 0.25, n))
    br = np.exp(rng.normal(0.0, 0.05, n)) / bc
    m = np.array([0.0, 20.0, 200.0])[rng.integers(0, 3, n)]
    h = from_points(
        strata, st, bc, br, rng.integers(1, 6, n).astype(float), edges(), millage=m
    )
    return h, m


def brute_units(h: Any, frame: Any) -> np.ndarray:
    """Per stratum and draw: each atom read at its own rent, draw by draw."""
    c = np.asarray(frame.cost_mult)
    from b2p.simulate import _atom_groups

    group = _atom_groups(h, h.atom_stratum)
    rent = frame.rent_at(h.atom_millage)  # (n, atoms)
    out = np.zeros((len(h.strata), c.shape[0]))
    for d in range(c.shape[0]):
        ok = feasible_rule(h.atom_cost, h.atom_rent, c[d, group], rent[d])
        out[:, d] = np.bincount(
            h.atom_stratum[ok], h.atom_units[ok], minlength=len(h.strata)
        )
    return out


def test_feasible_units_with_millage_equals_brute_draw_by_draw() -> None:
    h, _ = planted(4)
    frame = draw_frame(aset(), 512, 9)
    units, parcels = feasible_units(h, frame.cost_mult, frame.rent_split())
    assert np.array_equal(units, brute_units(h, frame))
    keys, cell_units, _ = feasible_by_cell(h, frame.cost_mult, frame.rent_split())
    assert np.array_equal(cell_units.sum(axis=0), units.sum(axis=0))
    # The old method (cap0 / cap at every atom) differs where millage > 0.
    old, _ = feasible_units(h, frame.cost_mult, frame.rent_mult)
    assert not np.array_equal(old, units)


def test_millage_zero_atoms_read_exactly_as_before() -> None:
    h, m = planted(5)
    zero = from_points(
        h.strata, h.atom_stratum, h.atom_cost, h.atom_rent, h.atom_units, edges()
    )
    frame = draw_frame(aset(), 256, 2)
    new, _ = feasible_units(zero, frame.cost_mult, frame.rent_split())
    old, _ = feasible_units(zero, frame.cost_mult, frame.rent_mult)
    assert np.array_equal(new, old)


def test_settle_box_per_millage_is_inside_the_corner_oracle() -> None:
    # For one atom g is affine in cost and in rent = premium x F(cap, m); F > 0 is
    # monotone in cap and premium > 0, so g's extremes over the (cost, premium, cap)
    # box lie at its 2^3 corners. The runtime box (realised (cost, rent) of the
    # millage's draws) is inside: an atom the oracle settles is settled at runtime.
    h, m = planted(6, 600)
    frame = draw_frame(aset(), 256, 4)
    split = frame.rent_split()
    from b2p.simulate import _SETTLE_MARGIN, _atom_groups

    group = _atom_groups(h, h.atom_stratum)
    bc, br = h.atom_cost, h.atom_rent
    sign = rule_sign(bc)
    c3 = np.asarray(frame.cost_mult)
    for mill in np.unique(m):
        for g in range(c3.shape[1]):
            a = np.flatnonzero((h.atom_millage == mill) & (group == g))
            if not a.size:
                continue
            c = c3[:, g]
            low, high, bound = _extremes(bc[a], br[a], sign[a], c, split.at(mill))
            o_low = np.full(a.size, np.inf)
            o_high = np.full(a.size, -np.inf)
            for cc in (c.min(), c.max()):
                for pp in (split.premium.min(), split.premium.max()):
                    for kk in (split.cap.min(), split.cap.max()):
                        r = pp * cap_factor(split.cap0, kk, mill)
                        gg = (r * (bc[a] - 1.0) - (cc - 1.0)) - (bc[a] - cc) * br[a]
                        o_low = np.minimum(o_low, gg * sign[a])
                        o_high = np.maximum(o_high, gg * sign[a])
            tol = 1e-12 * bound
            assert (low >= o_low - tol).all() and (high <= o_high + tol).all()
            margin = _SETTLE_MARGIN * bound
            assert ((o_low > margin) <= (low > margin)).all()
            assert ((o_high < -margin) <= (high < -margin)).all()


def test_an_atom_on_the_line_at_a_draw_with_large_millage_counts_as_brute() -> None:
    # Put an atom with 200 mills exactly on its break-even line at one draw: g = 0 there
    # (feasible, >= 0), the boundary case of the settle; counts must equal brute.
    frame = draw_frame(aset(), 64, 1)
    split = frame.rent_split()
    d = 7
    rent = float(split.at(200.0)[d])
    cost = float(np.asarray(frame.cost_mult)[d, 1])
    bc = 1.7
    br = (rent * (bc - 1.0) - (cost - 1.0)) / (bc - cost)
    strata = [Stratum(ALACHUA, "s1", "bill", "duplex", "vacant")]
    h = from_points(
        strata, np.zeros(2, np.int64), np.array([bc, bc]), np.array([br, br]),
        np.array([2.0, 3.0]), edges(), millage=np.array([200.0, 0.0]),
    )  # fmt: skip
    units, _ = feasible_units(h, frame.cost_mult, split)
    assert np.array_equal(units, brute_units(h, frame))


def test_p_profit_reads_each_row_at_its_millage() -> None:
    rng = np.random.default_rng(12)
    n = 200
    bc = np.exp(rng.normal(0.0, 0.3, n))
    br = np.exp(rng.normal(0.0, 0.02, n)) / bc
    m = np.array([0.0, 20.0, 200.0])[rng.integers(0, 3, n)]
    frame = draw_frame(aset(), 128, 3)
    got = p_profit(bc, br, frame, ["duplex"] * n, m)
    c = np.asarray(frame.cost_mult)[:, 1]
    rent = frame.rent_at(m)
    want = np.mean(
        [feasible_rule(bc, br, float(c[d]), rent[d]) for d in range(c.size)], axis=0
    )
    assert np.array_equal(got, want)
    zero = p_profit(bc, br, frame, ["duplex"] * n)
    assert np.array_equal(zero, p_profit(bc, br, frame, ["duplex"] * n, np.zeros(n)))


# --- (e) frame_at and the tornado keep the split ---


def test_frame_at_cap_override_and_tornado_stack_keep_the_split() -> None:
    from b2p.aggregate import _stack

    s = aset()
    a = frame_at(s, {"cap_rate": 0.05})
    assert a.rent_at(20.0)[0] == pytest.approx(0.075 / 0.070 * a.premium_mult[0])
    both = _stack([frame_at(s, {}), a], ["cap_rate"])
    assert isinstance(both.rent_split(), RentSplit)
    assert both.rent_at(20.0)[1] == a.rent_at(20.0)[0]


# --- (d) the acquisition floor ---


def test_floor_adds_the_deed_stamp_tax_on_acquisition() -> None:
    params = default_params() | {"demolition_cost_per_sqft": 10.5}
    parcels = design_table(
        2, use_code=["001", "000"], living_area=[1480, None],
        just_value=[268_400.0, 90_000.0],
    )  # fmt: skip
    pf = proforma("duplex", np.array([2, 2]), fields(2), parcels, params, "bill")
    rate = 0.70 / 100.0  # s.201.02(1)(a): 70 cents per $100
    assert pf.threshold[0] == (268_400.0 + 268_400.0 * rate) + 10.5 * 1480
    assert pf.threshold[1] == 90_000.0 + 90_000.0 * rate
    assert pf.teardown.tolist() == [True, False]
    assert not pf.demolition_not_included.any()
    adu = proforma("adu", np.array([1, 1]), fields(2), parcels, params, "bill")
    assert (adu.threshold == 0.0).all()


def test_state_pack_deed_stamp_rate_and_the_miami_dade_rate_and_surtax() -> None:
    # 2026-12-21: Miami-Dade 60 cents per $100 plus a 45-cent surtax, not due on a
    # single-family residence (Florida DOR doc stamp page; s.201.02(1)(a), s.201.031)
    pack = states.active()
    stamp = pack.deed_stamp_tax
    assert stamp is not None
    assert stamp.rate_per_100_usd == 0.70
    assert "201.02" in stamp.source
    rows = {r.fips: r for r in stamp.county_rows}
    assert rows["12086"].status == "found"
    assert pack.deed_stamp_rate("12001") == pytest.approx(0.007, rel=1e-15)
    assert pack.deed_stamp_rate("12086") == pytest.approx(0.006, rel=1e-15)
    assert pack.deed_stamp_surtax("12086") == (
        pytest.approx(0.0045),
        frozenset({"001", "004", "005"}),
    )
    assert pack.deed_stamp_surtax("12001") == (0.0, frozenset())
    import pyarrow as pa

    got = deed_stamp_rates(
        pa.table({
            "county_fips": pa.array(
                ["12001", "12001", "12086", "12086", "12086", "12086", None]
            ),
            "use_code": pa.array(["001", "000", "001", "004", "000", None, "001"]),
        })
    )  # fmt: skip
    assert got[:6] == pytest.approx([0.007, 0.007, 0.006, 0.006, 0.0105, 0.0105])
    assert np.isnan(got[6])
    old = deed_stamp_rates(  # a table without use codes: the surtax is due
        pa.table({"county_fips": pa.array(["12086", "12001"], pa.string())})
    )
    assert old == pytest.approx([0.0105, 0.007])


def test_a_not_found_stamp_row_still_refuses_and_a_surtax_needs_a_found_row() -> None:
    from b2p.states import DeedStampRow

    row = DeedStampRow(fips="12086", name="X", status="not_found")
    assert row.rate_per_100_usd is None
    with pytest.raises(ValueError, match="surtax needs a found row"):
        DeedStampRow(fips="12086", name="X", status="not_found", surtax_per_100_usd=1)


def test_sale_ratio_not_found_text() -> None:
    assert SALE_RATIO_NOT_FOUND == "sale/just ratio NOT FOUND, floor uses just value"


def test_cap_fix_log_records_old_and_new_numbers() -> None:
    # D-1.36: the simulation manifest's cap_fix block logs, per group, the median
    # feasible units under the new per-atom factor and the old cap0 / cap. Atoms at
    # millage 0 give equal numbers; atoms with millage give the brute-force numbers.
    from types import SimpleNamespace

    from b2p.runs import CAP_FIX_OLD_MAX, cap_fix_report

    frame = draw_frame(aset(), 256, 3)
    group = SimpleNamespace(county_fips=ALACHUA, scenario="s1", side="bill")
    name = f"{ALACHUA}/s1/bill"
    h, _ = planted(7, 1500)
    for hist, same in (
        (h, False),
        (
            from_points(
                h.strata,
                h.atom_stratum,
                h.atom_cost,
                h.atom_rent,
                h.atom_units,
                edges(),
            ),
            True,
        ),
    ):
        new, _ = feasible_units(hist, frame.cost_mult, frame.rent_split())
        sim = SimpleNamespace(groups=[group], feasible_units=new.sum(axis=0)[None])
        out = cap_fix_report(hist, frame, sim)  # type: ignore[arg-type]
        old, _ = feasible_units(hist, frame.cost_mult, frame.rent_mult)
        assert out["new_median_feasible_units"] == {
            name: float(np.median(new.sum(axis=0)))
        }
        assert out["old_median_feasible_units"] == {
            name: float(np.median(old.sum(axis=0)))
        }
        assert out["atoms"] == hist.atom_stratum.size
        assert (
            out["old_median_feasible_units"] == out["new_median_feasible_units"]
        ) is same
    assert out["distinct_atom_millages"] == 1
    assert CAP_FIX_OLD_MAX > 0


def test_run_json_cap_fix_logs_old_and_new_at_the_default_cap() -> None:
    from b2p.pipeline import CAP_FIX, cap_fix_det

    block = cap_fix_det()
    assert block["deterministic_factor_old"] == float(cap_factor(0.055, 0.055, 0.0))
    assert block["deterministic_factor_new"] == float(cap_factor(0.055, 0.055, 20.0))
    assert block["deterministic_numbers_changed"] is False
    assert {k: block[k] for k in CAP_FIX} == CAP_FIX
