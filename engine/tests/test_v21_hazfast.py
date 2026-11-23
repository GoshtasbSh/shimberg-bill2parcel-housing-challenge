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
from test_hazard import _draws, _parcels
from test_v21_fastpath import _same
from test_v21_rdev import _r_draws, _terms, _with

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
