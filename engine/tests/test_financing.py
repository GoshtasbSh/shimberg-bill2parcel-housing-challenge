# These tests check construction financing in the pro forma: the loan (the lower of
# loan-to-cost and the per-class loan-to-value cap), the carry, the loan closing taxes,
# the margin on the whole cost total with carry and taxes outside it, and the break-even
# multipliers of the piecewise loan. Session V14b made them; every number is synthetic.
from typing import Any

import numpy as np
import pytest
from b2p.options import REGISTRY
from b2p.proforma import Financing, finance_terms, financed, residual_at
from legacy_cost import proforma
from test_proforma import default_params, design_fees, fields, table

from oracle.model import pro_forma as oracle_pro_forma

ALPHA = 0.5 * (7.8 + 2.0) / 12.0
FIN = Financing(ltc=0.7, cap=0.85, alpha=ALPHA, rate=0.08, tau=0.0055)


def _one(v: float, h: float, o: float, f: float, k: float, fin: Financing) -> Any:
    return financed(np.array([v]), np.array([h]), np.array([o]), np.array([f]), k, fin)


def test_ltc_binding_loan_carry_taxes_and_residual_by_hand() -> None:
    # T = 600,000; LTC 0.7 T = 420,000 < 0.85 x 1,000,000; carry = 420,000 x 0.08 x
    # 0.5 x 9.8 / 12 = 13,720; taxes = 0.0055 x 420,000 = 2,310.
    out = _one(1_000_000.0, 500_000.0, 100_000.0, 200_000.0, 1.15, FIN)
    assert out.loan[0] == pytest.approx(420_000.0, rel=1e-15)
    assert not out.binding[0]
    assert out.carry[0] == pytest.approx(13_720.0, rel=1e-12)
    assert out.taxes[0] == pytest.approx(2_310.0, rel=1e-12)
    assert out.residual[0] == pytest.approx(1_000_000 - 690_000 - 13_720 - 2_310)


def test_cap_binding_loan_by_hand() -> None:
    # value 400,000: cap 0.85 x 400,000 = 340,000 < 420,000.
    out = _one(400_000.0, 500_000.0, 100_000.0, 200_000.0, 1.15, FIN)
    assert out.loan[0] == pytest.approx(340_000.0, rel=1e-15)
    assert out.binding[0]
    carry = 340_000.0 * 0.08 * ALPHA
    assert out.carry[0] == pytest.approx(carry, rel=1e-12)
    assert out.residual[0] == pytest.approx(400_000 - 690_000 - carry - 1_870.0)


def test_zero_rate_gives_zero_carry_and_taxes_stay() -> None:
    fin = Financing(ltc=0.7, cap=0.85, alpha=ALPHA, rate=0.0, tau=0.0055)
    out = _one(1_000_000.0, 500_000.0, 100_000.0, 0.0, 1.15, fin)
    assert out.carry[0] == 0.0
    assert out.taxes[0] == pytest.approx(0.0055 * out.loan[0], rel=1e-15)


def test_taxes_are_0_0055_of_the_loan_in_the_florida_pack() -> None:
    p = default_params()
    pf = proforma("adu", np.array([1.0]), fields(), table(), p, "bill",
                  fee_ctx=design_fees())  # fmt: skip
    assert pf.financing.tau == pytest.approx(0.0055, rel=1e-15)
    assert pf.loan_taxes[0] == pytest.approx(0.0055 * pf.loan[0], rel=1e-15)
    assert pf.loan[0] > 0


def test_loan_cap_per_class_from_the_registry() -> None:
    p = default_params()
    for o in REGISTRY:
        want = 0.80 if o.bps_class == "5+ units" else 0.85
        assert finance_terms(o.name, p, 0.0055).cap == want, o.name


def test_construction_months_per_class() -> None:
    p = default_params()
    months = {None: 6.6, "1-unit": 6.6, "2-units": 7.8, "3-4 units": 7.8,
              "5+ units": 14.7}  # fmt: skip
    for o in REGISTRY:
        alpha = finance_terms(o.name, p, 0.0055).alpha
        assert alpha == pytest.approx(0.5 * (months[o.bps_class] + 2.0) / 12.0)


def test_interest_rate_is_prime_plus_spread() -> None:
    p = default_params()
    assert p["interest_rate"] == pytest.approx(0.07 + 0.01)


def test_carry_and_taxes_lie_outside_the_margin() -> None:
    # Residual moves by exactly delta_k x cost_total when only the margin moves.
    p = default_params()
    a = proforma("duplex", np.array([2.0]), fields(), table(), p, "bill",
                 fee_ctx=design_fees())  # fmt: skip
    b = proforma("duplex", np.array([2.0]), fields(), table(),
                 p | {"builder_margin": p["builder_margin"] + 0.05}, "bill",
                 fee_ctx=design_fees())  # fmt: skip
    assert a.loan[0] == b.loan[0] and a.carry[0] == b.carry[0]
    delta = a.residual[0] - b.residual[0]
    assert delta == pytest.approx(0.05 * a.cost_total[0], rel=1e-9)


@pytest.mark.parametrize("rent", [2000.0, 3000.0, 9000.0])
def test_break_even_reproduces_the_floor_in_both_regimes(rent: float) -> None:
    p = default_params() | {"breakeven_multiplier_min": 1e-6,
                            "breakeven_multiplier_max": 1e6}  # fmt: skip
    t = table(1, rent_2br=[rent])
    pf = proforma("duplex", np.array([2.0]), fields(), t, p, "bill",
                  fee_ctx=design_fees())  # fmt: skip
    assert pf.computed[0] and pf.clip_flag_cost[0] == 0 == pf.clip_flag_rent[0]
    bc, br = pf.breakeven_cost_multiplier[0], pf.breakeven_rent_multiplier[0]
    scale = abs(pf.value[0]) + abs(pf.cost_total[0]) + abs(pf.threshold[0])
    assert residual_at(bc, 1.0, pf, 0) == pytest.approx(pf.threshold[0],
                                                        abs=1e-9 * scale)  # fmt: skip
    assert residual_at(1.0, br, pf, 0) == pytest.approx(pf.threshold[0],
                                                        abs=1e-9 * scale)  # fmt: skip


def test_break_even_regime_switch_with_hand_coefficients() -> None:
    # The Florida terms put every break-even point on the LTC line (cap / ltc exceeds
    # 1 / k); a synthetic high-LTC, low-cap loan puts it on the cap line. In both the
    # residual at the break-even multiplier is the floor, and the regime there is the
    # one named.
    cap_line = Financing(ltc=0.95, cap=0.5, alpha=ALPHA, rate=0.08, tau=0.0055)
    seen = set()
    for fin in (FIN, cap_line):
        for v, h, o, f in [(1e6, 5e5, 1e5, 2e5), (4e5, 5e5, 1e5, 0.0),
                           (9e5, 1e5, 0.0, 6e5)]:  # fmt: skip
            scale = 1e-9 * (v + h + o + f)
            out = _one(v, h, o, f, 1.15, fin)
            m = out.num_cost[0] / h
            at = _one(v, m * h, o, f, 1.15, fin)
            assert at.residual[0] == pytest.approx(f, abs=scale)
            seen.add(bool(at.binding[0]))
            r = out.num_rent[0] / v
            at = _one(r * v, h, o, f, 1.15, fin)
            assert at.residual[0] == pytest.approx(f, abs=scale)
            seen.add(bool(at.binding[0]))
    assert seen == {True, False}


def test_oracle_agrees_with_the_residual() -> None:
    p = default_params()
    pf = proforma("triplex_fourplex", np.array([4.0]), fields(), table(), p, "bill",
                  fee_ctx=design_fees())  # fmt: skip
    want = oracle_pro_forma(
        float(pf.value[0]),
        hard_cost=float(pf.cost_hard_soft[0]),
        soft_share=0.0,
        cost_multiplier=1.0,
        fees=float(pf.cost_fees[0]),
        parking=float(pf.cost_parking[0]),
        review=float(pf.cost_review[0]),
        carry=float(pf.carry[0]),
        loan_closing_taxes=float(pf.loan_taxes[0]),
        builder_margin=p["builder_margin"],
        acquisition=float(pf.threshold[0]),
    )
    assert want["residual_land_value"] == pytest.approx(pf.residual[0], rel=1e-12)


# --- the draws read financed atoms exactly (V14b, D-1.2 settle box extension) ---
from b2p.draws import FinanceDraws  # noqa: E402
from b2p.histograms import FinanceTerms, Stratum, bin_edges, from_points  # noqa: E402
from b2p.simulate import _fin_box, brute_force_financed, feasible_units  # noqa: E402

OPTS = ("adu", "duplex", "small_apartments")
TERMS = FinanceTerms(
    k0=1.15, rate0=0.08, ltc0=0.7, tau=0.0055,
    alpha={"adu": 0.5 * 8.6 / 12, "duplex": 0.5 * 9.8 / 12,
           "small_apartments": 0.5 * 16.7 / 12},
    cap={"adu": 0.85, "duplex": 0.85, "small_apartments": 0.80},
)  # fmt: skip


def _atoms_case(seed: int, n: int = 400) -> tuple[Any, Any]:
    rng = np.random.default_rng(seed)
    strata = [Stratum("12001", "s", "bill", o, "vacant") for o in OPTS]
    st = np.sort(rng.integers(0, len(OPTS), n))
    h_ = rng.uniform(1e5, 6e5, n)
    o_ = rng.uniform(0.0, 1e5, n)
    f_ = rng.uniform(0.0, 3e5, n)
    # value near break-even: (k + phi ltc) T + F times a factor around 1
    v_ = (1.2 * (h_ + o_) + f_) * rng.uniform(0.8, 1.25, n)
    fin = np.stack([v_, h_, o_, f_], axis=1)
    units = rng.integers(1, 5, n).astype(float)
    h = from_points(strata, st, np.ones(n), np.ones(n), units,
                    bin_edges(0.25, 4.0, 8), fin=fin, finance=TERMS)  # fmt: skip
    return h, (st, fin, units)


def _draws(seed: int, n: int = 257) -> tuple[Any, Any, FinanceDraws]:
    rng = np.random.default_rng(seed)
    c = rng.uniform(0.85, 1.2, (n, 3))
    r = rng.uniform(0.85, 1.15, n)
    f = FinanceDraws(1.0 + rng.uniform(0.10, 0.20, n),
                     np.maximum(0.08 + 0.01 * rng.standard_normal(n), 1e-9),
                     rng.uniform(0.6, 0.8, n))  # fmt: skip
    return c, r, f


def _brute(st: Any, fin: Any, units: Any, c: Any, r: Any, f: FinanceDraws) -> Any:
    group = {"adu": 0, "duplex": 1, "small_apartments": 2}
    out = np.zeros((len(OPTS), r.size))
    for i in range(st.size):
        o = OPTS[st[i]]
        ok = brute_force_financed(
            fin[i], TERMS.alpha[o], TERMS.cap[o], TERMS.tau,
            c[:, group[o]], r, f.k, f.rate, f.ltc,
        )  # fmt: skip
        out[st[i]] += units[i] * ok
    return out


@pytest.mark.parametrize("seed", [1, 2, 3])
def test_financed_atoms_match_brute_force_per_draw(seed: int) -> None:
    h, (st, fin, units) = _atoms_case(seed)
    c, r, f = _draws(seed + 10)
    got, _ = feasible_units(h, c, r, finance=f)
    want = _brute(st, fin, units, c, r, f)
    assert np.abs(got - want).max() <= 1e-12 * max(1.0, np.abs(want).max())
    assert 0 < want.sum() < units.sum() * r.size  # neither all nor none feasible


def test_settle_box_bounds_every_draw_on_margin_rate_and_ltc_axes() -> None:
    h, (st, fin, units) = _atoms_case(5)
    c, r, f = _draws(6)
    alpha = np.array([TERMS.alpha[OPTS[s]] for s in st])
    cap = np.array([TERMS.cap[OPTS[s]] for s in st])
    low, high, bound = _fin_box(
        fin, alpha, cap, TERMS.tau, c[:, 1], (r, np.ones(r.size)), f
    )
    from b2p.histograms import financed_g

    col = (c[:, 1, None], r[:, None], f.k[:, None], f.rate[:, None], f.ltc[:, None])
    g = financed_g(fin[None], alpha[None], cap[None], TERMS.tau, *col)
    slack = 1e-12 * bound
    assert (g >= low - slack).all() and (g <= high + slack).all()
    # A box with one draw per axis value collapses to that draw.
    one = FinanceDraws(f.k[:1], f.rate[:1], f.ltc[:1])
    lo1, hi1, _ = _fin_box(
        fin, alpha, cap, TERMS.tau, c[:1, 1], (r[:1], np.ones(1)), one
    )
    assert np.allclose(lo1, g[0], rtol=0, atol=1e-9 * bound.max())
    assert np.allclose(hi1, g[0], rtol=0, atol=1e-9 * bound.max())


@pytest.mark.parametrize("axis", ["k", "rate", "ltc"])
def test_more_margin_rate_or_ltc_never_adds_feasible_units(axis: str) -> None:
    h, _ = _atoms_case(7)
    c, r, f = _draws(8)
    base, _ = feasible_units(h, c, r, finance=f)
    up = f._replace(**{axis: getattr(f, axis) * 1.05})
    if axis == "ltc":
        up = up._replace(ltc=np.minimum(up.ltc, 1.0))
    more, _ = feasible_units(h, c, r, finance=up)
    assert (more <= base).all() and more.sum() < base.sum()


def test_finance_none_reads_the_deterministic_terms() -> None:
    h, _ = _atoms_case(9)
    c, r, _ = _draws(10, 5)
    n = r.size
    det = FinanceDraws(np.full(n, 1.15), np.full(n, 0.08), np.full(n, 0.7))
    a, _ = feasible_units(h, c, r)
    b, _ = feasible_units(h, c, r, finance=det)
    assert np.array_equal(a, b)


def test_fin_box_refuses_cap_times_phi_of_one_or_more() -> None:
    # Gate round 1 LOW (2026-11-09): the cap line's bounds need 1 - cap x phi > 0
    # (fin_bounds' fixed-sign coefficients); a hostile assumption set is refused.
    h, (st, fin, units) = _atoms_case(5)
    c, r, f = _draws(6)
    alpha = np.array([TERMS.alpha[OPTS[s]] for s in st])
    cap = np.ones(alpha.size)
    huge = FinanceDraws(f.k, np.full(f.rate.size, 1.0 / float(alpha.min())), f.ltc)
    with pytest.raises(ValueError, match=r"cap x phi"):
        _fin_box(fin, alpha, cap, TERMS.tau, c[:, 1], (r, np.ones(r.size)), huge)


def test_scalar_terms_path_is_bit_for_bit_the_general_path() -> None:
    """Review round 2 of V14b (speed): scalar loan terms take reused buffers; every
    result equals the general (per-element terms) path bit for bit, both regimes."""
    rng = np.random.default_rng(7)
    n = 4000
    value, hard = rng.uniform(0, 1e6, n), rng.uniform(0, 8e5, n)
    other, floor = rng.uniform(0, 1e5, n), rng.uniform(0, 3e5, n)
    for cap in (0.85, 0.2, 40.0):  # LTC, cap binding, and 1 - phi cap <= 0
        f = Financing(0.75, cap, 0.5 * 14 / 12, 0.075, 0.0055)
        wide = Financing(*(np.full(n, x) for x in f))
        fast = financed(value, hard, other, floor, 1.15, f, hard + other)
        slow = financed(value, hard, other, floor, 1.15, wide)
        for a, b in zip(fast, slow, strict=True):
            assert np.array_equal(a, b, equal_nan=True)
