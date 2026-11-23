# These tests check the beta-0 fast path for r_dev atoms (v3/V21-hazfast, lead GO
# 2026-11-22, P1r): under smooth_max at beta 0 an atom whose parking depends on r_dev
# is no longer priced per draw once its g bounds over the draws' r_dev range are
# certified finite, and the units, uncapped and ADU arrays stay byte-equal to the
# full pass. Session V26-sobol made them (tests first); every number is random.
import dataclasses
from typing import Any

import numpy as np
import pytest
from b2p import hazard, methods
from b2p.draws import cap_factor
from b2p.histograms import NFIN
from test_hazard import _draws, _parcels
from test_v21_fastpath import _same
from test_v21_rdev import R, _r_draws, _terms, _with

N = 64
SMOOTH = methods.resolve(
    {
        **methods.default_methods(),
        "option_rule": methods.ref("option_rule", "smooth_max"),
        "demand_ceiling": methods.ref("demand_ceiling", "none"),
    }
)


def _case(seed: int, beta: float = 0.0) -> tuple[Any, Any, Any]:
    base = _parcels(seed, 1500, 3, 4, 2)
    terms = _terms(base, seed, 0.5)
    atoms = _with(base, terms)
    u = _r_draws(dataclasses.replace(_draws(seed, N, 2), beta=np.full(N, beta)), seed)
    return atoms, u, terms


@pytest.mark.parametrize("seed", [7, 8, 9])
def test_r_dev_atoms_at_beta_0_are_free_and_the_bytes_stay(seed: int) -> None:
    atoms, u, terms = _case(seed)
    dep = terms.dependent()
    nv = np.asarray(atoms.valid).sum(axis=1)
    assert (dep & (nv >= 1)).any()
    free = hazard.g_free(atoms, u, None, SMOOTH.option_rule)
    assert free is not None
    assert free[dep & (nv >= 1)].any()  # P1r: certified r_dev atoms skip g
    fast = hazard.evaluate(atoms, u, methods=SMOOTH)
    _same(fast, hazard.evaluate(atoms, u, methods=SMOOTH, fast=False))


@pytest.mark.parametrize("seed", range(10, 30))
@pytest.mark.parametrize("cps_scale", [1.0, 30.0])
def test_the_r_dev_bounds_hold_every_draws_g(seed: int, cps_scale: float) -> None:
    atoms, u, terms = _case(seed)
    # a wide parking cost range (cps up to 30 x the planted one) moves the signs
    terms = terms._replace(cps=np.asarray(terms.cps) * cps_scale)
    atoms = _with(atoms, terms)
    ov = hazard._checked(None)
    bd = hazard._bounds_at(atoms, u, ov, slice(None), rdev_box=True)
    block = hazard._Block(atoms, slice(None), ov)
    g = block.g(u, slice(0, N), ov, hazard._rent(u, slice(0, N), block.millage, ov))
    ok = bd.sure & np.isfinite(bd.g_lo) & np.isfinite(bd.g_hi)
    main = (np.asarray(terms.dep, bool) & np.asarray(atoms.valid, bool)).any(axis=1)
    assert ok[main].any() or cps_scale > 1.0
    lo = np.broadcast_to(bd.g_lo, g.shape)
    hi = np.broadcast_to(bd.g_hi, g.shape)
    tol = 1e-9 * np.maximum(1.0, np.abs(g))
    cert = np.broadcast_to(ok, g.shape)
    assert (g[cert] >= lo[cert] - tol[cert]).all()
    assert (g[cert] <= hi[cert] + tol[cert]).all()


def test_a_falling_parking_cost_is_not_certified() -> None:
    atoms, u, terms = _case(11)
    bad = terms._replace(cps=-np.abs(np.asarray(terms.cps)))  # cost falls in r
    atoms = _with(atoms, bad)
    free = hazard.g_free(atoms, u, None, SMOOTH.option_rule)
    # a main slot that depends on r (an ADU-only dependence never enters g)
    main = (np.asarray(bad.dep, bool) & np.asarray(atoms.valid, bool)).any(axis=1)
    assert main.any()
    assert free is None or not free[main].any()
    fast = hazard.evaluate(atoms, u, methods=SMOOTH)
    _same(fast, hazard.evaluate(atoms, u, methods=SMOOTH, fast=False))


def test_above_beta_0_r_dev_atoms_are_priced() -> None:
    atoms, u, terms = _case(12, beta=0.3)
    free = hazard.g_free(atoms, u, None, SMOOTH.option_rule)
    nv = np.asarray(atoms.valid).sum(axis=1)
    assert free is None or not free[nv >= 1].any()


def test_a_non_finite_parking_cost_is_refused_as_before_at_beta_0() -> None:
    atoms, u, terms = _case(13)
    dep = np.asarray(terms.dep, bool) & np.asarray(atoms.valid, bool)
    i, j = np.argwhere(dep)[0]
    fees = np.array(terms.fees, dtype=np.float64)
    fees[i, j] = np.inf  # a valid dependent slot: g is -inf or NaN on both paths
    atoms = _with(atoms, terms._replace(fees=fees))
    free = hazard.g_free(atoms, u, None, SMOOTH.option_rule)
    assert free is None or not free[i]
    with pytest.raises(ValueError) as full:
        hazard.evaluate(atoms, u, methods=SMOOTH, fast=False)
    with pytest.raises(ValueError) as fast:
        hazard.evaluate(atoms, u, methods=SMOOTH)
    assert str(fast.value) == str(full.value)


# ---- a hand-made atom where the binding loan line switches inside the cost range ---
# (lead 2026-11-22: kill the surviving mutant "stored cost in the t interval"). One
# rental slot, parking cost fees + r x cps over r in [0, 1]; the stored cost is the
# r = 0 end. At low r the loan-to-cost line binds (D = A - B > 0), at high r the
# loan-to-value line (D < 0), and phi x cap crosses 1 in the box, so B's premium and
# rate partials change sign: a t interval read at the stored cost sees line A only
# and certifies a wrong corner. Every number is planted (carry 15), never real.
def _switching_atom() -> tuple[Any, Any]:
    fin = np.array([[[1_332_745.0, 377_918.0, 5_985.0, 127_140.0, 17_410.0, 14_935.0]]])
    a = hazard.Atoms(
        row=np.array([0]), n_rows=1, county=np.array([0]), parcels=np.ones(1),
        millage=np.array([0.0]), fin=fin, carry=np.array([[15.0]]),
        cap=np.array([[0.85]]), units=np.array([[1.0]]), cls=np.array([[0]]),
        group=np.array([[1]]), for_sale=np.array([[False]]),
        valid=np.array([[True]]), tau=0.0055,
        adu=hazard.Adu(
            np.zeros((1, NFIN)), np.array([0.6]), np.array([0.85]),
            np.array([False]),
        ),
    )  # fmt: skip
    terms = hazard.RDevTerms(
        base=np.zeros((1, 1)), fees=np.array([[5_985.0]]), review=np.zeros((1, 1)),
        dep=np.array([[True]]), cps=np.array([2_826_918.0]), rcls=np.array([0]),
        adu_base=np.zeros(1), adu_fees=np.zeros(1), adu_review=np.zeros(1),
        adu_dep=np.array([False]), adu_cps=0.0, adu_rcls=0,
    )  # fmt: skip
    u0 = _draws(5, N, 1)
    r = np.linspace(0.0, 1.0, N)[:, None] * np.ones((1, R))
    u = dataclasses.replace(u0, beta=np.zeros(N), r_dev=r)
    return dataclasses.replace(a, rdev=terms), u


def test_a_loan_line_switch_inside_the_cost_range_keeps_the_bounds() -> None:
    atoms, u = _switching_atom()
    f = np.asarray(atoms.fin)[0, 0]
    phi = 15.0 * np.asarray(u.rate) + 0.0055
    # B's premium and rate partials carry 1 - phi cap: it changes sign in the box
    assert (phi * 0.85 > 1.0).any() and (phi * 0.85 < 1.0).any()
    q = cap_factor(u.cap0, np.asarray(u.cap_rate), 0.0)
    wind = np.asarray(u.wind)
    value = np.asarray(u.premium) * q * f[0] - (q * f[4] + q * wind * f[5])
    parking = 5_985.0 + np.asarray(u.r_dev)[:, 0] * 2_826_918.0
    total = np.asarray(u.cost)[:, 1] * f[1] + parking
    d = 0.85 * value - np.asarray(u.ltc) * total  # the sign of D = A - B
    assert (d > 0).any() and (d < 0).any()  # the binding line switches in the range
    ov = hazard._checked(None)
    bd = hazard._bounds_at(atoms, u, ov, slice(None), rdev_box=True)
    block = hazard._Block(atoms, slice(None), ov)
    g = block.g(u, slice(0, N), ov, hazard._rent(u, slice(0, N), block.millage, ov))
    g = g[:, 0, 0]
    if bd.sure[0, 0]:
        tol = 1e-9 * np.maximum(1.0, np.abs(g))
        assert (g >= bd.g_lo[0, 0] - tol).all()
        assert (g <= bd.g_hi[0, 0] + tol).all()
    fast = hazard.evaluate(atoms, u, methods=SMOOTH)
    _same(fast, hazard.evaluate(atoms, u, methods=SMOOTH, fast=False))


# ---- draws with no r_dev (checker of 3eeab94, lead 2026-11-22) --------------------
@pytest.mark.parametrize("seed", [1, 2, 3, 31, 32, 33])
@pytest.mark.parametrize("dep_share", [0.5, 1.0])
def test_atoms_with_r_dev_terms_on_draws_without_r_dev_are_refused_on_both_paths(
    seed: int, dep_share: float
) -> None:
    """A dependent slot's g cannot be priced without the draw's r_dev, so the fast
    path must not certify it from the stored cost: the refusal stays."""
    base = _parcels(seed, 400, 3, 4, 2)
    terms = _terms(base, seed, dep_share)
    terms = terms._replace(adu_dep=np.zeros_like(np.asarray(terms.adu_dep)))
    atoms = _with(base, terms)
    u = dataclasses.replace(_draws(seed, 16, 2), beta=np.zeros(16))
    assert u.r_dev is None
    main = (np.asarray(terms.dep, bool) & np.asarray(atoms.valid, bool)).any(axis=1)
    assert main.any()
    free = hazard.g_free(atoms, u, None, SMOOTH.option_rule)
    assert free is None or not free[main].any()
    with pytest.raises(ValueError) as full:
        hazard.evaluate(atoms, u, methods=SMOOTH, fast=False)
    with pytest.raises(ValueError) as fast:
        hazard.evaluate(atoms, u, methods=SMOOTH)
    assert str(fast.value) == str(full.value)
    assert "have no r_dev" in str(fast.value)
