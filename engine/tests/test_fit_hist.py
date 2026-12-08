"""Tests of the moment-histogram alpha fit (ARCH-13; 06-DESIGN D-1.3, D-1.39): the bin
moments, the second-order fit and its per-cell error bound, the exact fallback per
cell, the exact Newton check on the first 64 draws, shock nodes 16 vs 64, and the
fast bounds and root against the dense exact path of b2p.fit. Synthetic atoms only.
Session V20 made this file (WP2).
"""

import math
from typing import Any

import numpy as np
import pytest
from b2p import fit, hazard
from test_fit_floor import atoms, neutral, pair, target_of


def spread_pair(seed: int = 11, lots: int = 400) -> tuple[Any, Any]:
    """Many distinct g values per class, so bins hold several atoms."""
    rng = np.random.default_rng(seed)
    g = np.stack([rng.normal(0.0, 0.4, lots), rng.normal(-0.2, 0.5, lots)], 1)
    units = np.stack([np.full(lots, 3.0), np.full(lots, 6.0)], 1)
    g2, u2 = g.copy(), units.copy()
    u2[::2, 1] = 7.0
    g2[1::4, 1] = g[1::4, 0] + 0.2
    u2[g[:, 0] > 0.3, 0] = 4.0
    return atoms(g, units), atoms(g2, u2)


def test_moments_are_the_bin_sums_of_the_atoms() -> None:
    base, _ = spread_pair()
    u = neutral(3)
    p = fit.picked(base, u)
    m = fit.moments(p, 1, bins=16)
    key = fit.bin_of(p, 1, bins=16)  # (n, A) flat key of each atom's bin, -1: none
    assert m.key.size == np.unique(m.key).size
    for k in range(m.w.size):
        sel = key == m.key[k]
        w, g = p.w[sel], p.g[sel]
        assert abs(m.w[k] - w.sum()) <= 1e-12 * w.sum()
        mean = (w * g).sum() / w.sum()
        assert abs(m.mean[k] - mean) <= 1e-12
        assert abs(m.d2[k] - (w * (g - mean) ** 2).sum()) <= 1e-12 * max(1.0, m.w[k])
        assert abs(m.a3[k] - (w * np.abs(g - mean) ** 3).sum()) <= 1e-12 * max(
            1.0, m.w[k]
        )
        assert np.all((g >= m.lo[k]) & (g <= m.hi[k]))
    assert abs(m.w.sum() - p.w.sum()) <= 1e-12 * p.w.sum()


def test_at_beta_zero_the_histogram_fit_is_exact() -> None:
    base, _ = spread_pair()
    u = neutral(4)
    p = fit.picked(base, u)
    t = target_of(base)
    m = fit.moments(p, 1)
    h = fit.fit_alpha_hist(m, u.beta, t, 0.5)
    assert (h.bound == 0).all()
    exact = fit.annual_units(p, h.alpha, u.beta, 0.5)
    ok = t > 0
    assert np.all(np.abs(exact[:, ok] - t[ok]) <= 1e-13 * t[ok])


@pytest.mark.parametrize("beta", [0.5, 3.0, 12.0])
def test_the_bound_covers_the_exact_error_of_the_histogram_fit(beta: float) -> None:
    base, _ = spread_pair()
    u = neutral(4, beta=beta)
    p = fit.picked(base, u)
    t = target_of(base)
    m = fit.moments(p, 1)
    h = fit.fit_alpha_hist(m, u.beta, t, 0.3)
    exact = fit.annual_units(p, h.alpha, u.beta, 0.3)
    ok = t > 0
    err = np.abs(exact - np.broadcast_to(t, exact.shape))
    assert np.all(err[:, ok] <= h.bound[:, ok] * (1 + 1e-9) + 1e-13 * t[ok])


def test_planted_alpha_is_recovered_by_the_histogram_fit_within_1e_6() -> None:
    base, _ = spread_pair()
    u = neutral(4, beta=1.5)
    p = fit.picked(base, u)
    planted = np.full((4, 1, len(hazard.CLASSES)), -2.5)
    t = fit.annual_units(p, planted, u.beta, 0.3)
    m = fit.moments(p, 1)
    h = fit.fit_alpha_hist(m, u.beta, t, 0.3)
    ok = t > 0
    assert np.all(np.abs(h.alpha[ok] - planted[ok]) <= 1e-6)


@pytest.mark.parametrize("beta", [0.0, 1.5, 12.0])
def test_the_fast_fit_equals_the_dense_fit_at_1e_12(beta: float) -> None:
    base, _ = spread_pair()
    u = neutral(4, beta=beta)
    p = fit.picked(base, u)
    t = target_of(base)
    dense = fit.fit_alpha(p, u.beta, t, 0.3)
    fast = fit.fit_alpha_fast(p, fit.moments(p, 1), u.beta, t, 0.3)
    ok = t > 0
    assert not fast.fit.unconverged.any() and not fast.check_failed
    exact = fit.annual_units(p, fast.fit.alpha, u.beta, 0.3)
    assert np.all(np.abs(exact[:, ok] - t[ok]) <= 1e-12 * t[ok])
    assert np.all(np.abs(fast.fit.alpha[:, ok] - dense.alpha[:, ok]) <= 1e-9)


def test_cells_over_the_tolerance_fall_back_to_exact_atoms() -> None:
    base, _ = spread_pair()
    u = neutral(4, beta=12.0)
    p = fit.picked(base, u)
    t = target_of(base)
    fast = fit.fit_alpha_fast(p, fit.moments(p, 1, bins=4), u.beta, t, 0.3,
                              polish=False)  # fmt: skip
    assert fast.exact_cells > 0 and not fast.check_failed
    exact = fit.annual_units(p, fast.fit.alpha, u.beta, 0.3)
    ok = t > 0
    assert np.all(np.abs(exact[:, ok] - t[ok]) <= 1e-12 * t[ok])


def test_a_failed_64_draw_check_runs_the_full_exact_fit(monkeypatch: Any) -> None:
    """A bound that lies (planted: every bound 0) is caught by the exact check of
    the first 64 draws, and the fit is redone exactly for every draw."""
    base, _ = spread_pair()
    u = neutral(70, beta=3.0)
    p = fit.picked(base, u)
    t = target_of(base)
    real = fit.fit_alpha_hist

    def lying(*a: Any, **k: Any) -> Any:
        h = real(*a, **k)
        return h._replace(bound=np.zeros_like(h.bound))

    monkeypatch.setattr(fit, "fit_alpha_hist", lying)
    m = fit.moments(p, 1, bins=4)
    fast = fit.fit_alpha_fast(p, m, u.beta, t, 0.3, polish=False)
    assert fast.check_failed and fast.checked_draws == fit.CHECK_DRAWS == 64
    exact = fit.annual_units(p, fast.fit.alpha, u.beta, 0.3)
    ok = t > 0
    assert np.all(np.abs(exact[:, ok] - t[ok]) <= 1e-12 * t[ok])


def test_16_shock_nodes_match_64_nodes() -> None:
    base, _ = spread_pair()
    u = neutral(4, beta=2.0)
    p = fit.picked(base, u)
    t = target_of(base)
    for sd in (0.2, 0.5, 1.0):
        a16 = fit.fit_alpha(p, u.beta, t, sd, nodes=16).alpha
        u64 = fit.five_year_units(p, a16, u.beta, sd, nodes=64)
        u16 = fit.five_year_units(p, a16, u.beta, sd, nodes=16)
        assert np.all(np.abs(u16 - u64) <= fit.NODES_RTOL * np.abs(u64) + 1e-300)


def test_histogram_units_are_within_their_bound() -> None:
    base, _ = spread_pair()
    u = neutral(4, beta=3.0)
    p = fit.picked(base, u)
    t = target_of(base)
    a = fit.fit_alpha(p, u.beta, t, 0.3).alpha
    m = fit.moments(p, 1)
    got, bound = fit.five_year_units_hist(m, a, u.beta, 0.3)
    exact = fit.five_year_units(p, a, u.beta, 0.3)
    assert np.all(np.abs(got - exact) <= bound * (1 + 1e-9) + 1e-12 * np.abs(exact))


def test_fast_bounds_and_root_equal_the_dense_path() -> None:
    base, plus = pair()
    u = neutral(2)
    t = target_of(base)
    e_star = fit.elasticity(base, plus, u, t, 0.0, 0.7)
    dense = fit.bounds(base, plus, u, t, 0.0, sweep_top=e_star, fast=False)
    fast = fit.bounds(base, plus, u, t, 0.0, sweep_top=e_star)
    assert fast.e0 == dense.e0
    assert fast.beta_cap == dense.beta_cap and fast.beta_max == dense.beta_max
    assert fast.reached == dense.reached and fast.monotone == dense.monotone
    assert np.all(np.abs(fast.e_grid - dense.e_grid) <= fast.e_bound + 1e-12)
    rd = fit.solve(dense, [e_star])[0].beta
    rf = fit.solve(fast, [e_star])[0].beta
    assert abs(rf - 0.7) < 1e-6 and abs(rf - rd) <= 1e-10


def test_the_fast_root_polishes_on_the_exact_elasticity() -> None:
    base, plus = spread_pair()
    u = neutral(3)
    t = target_of(base)
    e_star = fit.elasticity(base, plus, u, t, 0.3, 2.0)
    b = fit.bounds(base, plus, u, t, 0.3, sweep_top=e_star)
    got = fit.solve(b, [e_star])[0].beta
    assert abs(fit.elasticity(base, plus, u, t, 0.3, got) - e_star) <= 1e-12 * max(
        1.0, abs(e_star)
    )
    assert math.isfinite(b.e_bound)


# --- V20 WP2 part 1 fix 1 (lead check 1140d08) ----------------------------------


def one_bin_tail() -> tuple[Any, Any]:
    """One bin: 1,000 lots at g = 0 and 1 lot at g = 1, deep in the logistic tail
    (alpha -14, beta 0.1), where the third-order term dominates the error of the
    second-order expansion, so the bound is nearly attained."""
    g = np.r_[np.zeros(1000), 1.0][:, None]
    a = atoms(g, np.full((1001, 1), 3.0))
    u = neutral(1, beta=0.1)
    return fit.picked(a, u), u


def test_the_fit_bound_is_tight_on_a_planted_tail_bin() -> None:
    p, u = one_bin_tail()
    m = fit.moments(p, 1, bins=1)
    alpha = np.full((1, 1, len(hazard.CLASSES)), -14.0)
    got, bound = fit.annual_units_hist(m, alpha, u.beta, 0.0)
    exact = fit.annual_units(p, alpha, u.beta, 0.0)
    err = abs(got[0, 0, 2] - exact[0, 0, 2])
    assert err > 0
    assert 1.0 <= bound[0, 0, 2] / err <= 1.5


def test_the_bound_the_fit_uses_is_tight_on_a_planted_tail_bin() -> None:
    """fit_alpha_hist's own bound at its root: the exact annual units there miss
    the target by the true error of the expansion."""
    p, u = one_bin_tail()
    m = fit.moments(p, 1, bins=1)
    planted = np.full((1, 1, len(hazard.CLASSES)), -14.0)
    t = fit.annual_units(p, planted, u.beta, 0.0)[0]
    h = fit.fit_alpha_hist(m, u.beta, t, 0.0)
    err = abs(fit.annual_units(p, h.alpha, u.beta, 0.0)[0, 0, 2] - t[0, 2])
    assert err > 0
    assert 1.0 <= h.bound[0, 0, 2] / err <= 1.5


def test_the_five_year_bound_is_tight_on_a_planted_tail_bin() -> None:
    p, u = one_bin_tail()
    m = fit.moments(p, 1, bins=1)
    alpha = np.full((1, 1, len(hazard.CLASSES)), -14.0)
    got, bound = fit.five_year_units_hist(m, alpha, u.beta, 0.0)
    exact = fit.five_year_units(p, alpha, u.beta, 0.0)
    err = abs(got[0, 0, 2] - exact[0, 0, 2])
    assert err > 0
    assert 1.0 <= bound[0, 0, 2] / err <= 1.5


def test_k3_is_the_max_of_the_five_year_third_derivative_factor() -> None:
    v = np.polynomial.Polynomial([0.0, 1.0])
    dh = (5 * v * (1 - v) ** 5 * (1 - 6 * v)).deriv()
    top = float(np.abs(dh(np.linspace(0.0, 1.0, 2_000_001))).max())
    assert top == 5.0  # at s = 0
    assert top <= fit.K3 <= top * (1 + 1e-6)


def test_hist_rtol_keeps_only_cells_within_1e_6() -> None:
    assert fit.HIST_RTOL == 1e-6
    base, _ = spread_pair()
    u = neutral(4, beta=6.0)
    p = fit.picked(base, u)
    t = target_of(base)
    m = fit.moments(p, 1, bins=128)
    h = fit.fit_alpha_hist(m, u.beta, t, 0.3)
    tt = np.broadcast_to(t, h.bound.shape)
    rel = np.where(tt > 0, h.bound / np.where(tt > 0, tt, 1.0), 0.0)
    assert ((rel > 1e-6) & (rel < 1e-2)).any()  # the planted precondition
    fast = fit.fit_alpha_fast(p, m, u.beta, t, 0.3, polish=False)
    assert fast.exact_cells == int((rel > 1e-6).sum())
    assert np.all(fast.bound <= fit.HIST_RTOL * tt)


def test_negative_beta_is_refused_by_the_histogram_fit() -> None:
    base, _ = spread_pair()
    u = neutral(2)
    p = fit.picked(base, u)
    with pytest.raises(ValueError, match="beta must be finite and >= 0"):
        fit.fit_alpha_hist(fit.moments(p, 1), np.array([0.5, -0.1]),
                           target_of(base), 0.0)  # fmt: skip


def _fast_and_dense(sd: float = 0.3) -> tuple[Any, Any]:
    base, plus = spread_pair()
    u = neutral(3)
    t = target_of(base)
    e_top = fit.elasticity(base, plus, u, t, sd, 2.0)
    dense = fit.bounds(base, plus, u, t, sd, sweep_top=e_top, fast=False)
    fast = fit.bounds(base, plus, u, t, sd, sweep_top=e_top)
    return fast, dense


def same_pick(f: Any, d: Any, e: float, dense: Any, fast: Any = None) -> None:
    """The fast pick equals the dense one: same label and beta, beta to the
    root's conditioning. Each root solves its own exact e to its noise floor (4
    ulp); the fast exact e (histogram-started polish) and the dense oracle differ
    by the gap measured at the root (about 1e-14), so |beta_f - beta_d| <= (gap +
    8 floor) / slope + 2e-14 beta."""
    assert f.label == d.label
    if d.label is not None:
        assert f.beta == d.beta
        return
    floor_e = 4.0 * float(np.spacing(abs(e)))
    own = dense.e_of if fast is None else fast.e_polish
    gap = 0.0 if fast is None else abs(fast.e_polish(d.beta) - dense.e_of(d.beta))
    assert gap <= 1e-13 * max(1.0, abs(e))
    # the bracket comes from the dense e, so at a bracket end the polished e can
    # sit up to the gap away from e
    assert abs(own(f.beta) - e) <= 4 * floor_e + gap
    j = max(int(np.searchsorted(dense.grid, d.beta)), 1)
    rise = dense.e_grid[j] - dense.e_grid[j - 1]
    slope = rise / (dense.grid[j] - dense.grid[j - 1])
    tol = (gap + 8 * floor_e) / slope + 2e-14 * max(1.0, d.beta)
    assert abs(f.beta - d.beta) <= tol


def test_a_value_between_histogram_and_exact_e_gives_the_dense_root() -> None:
    fast, dense = _fast_and_dense()
    hist = fast.e_grid.copy()
    gaps = [j for j in range(1, hist.size) if hist[j] != dense.e_grid[j]]
    assert gaps  # the planted precondition: histogram and exact e differ
    for j in gaps:
        e = 0.5 * (hist[j] + dense.e_grid[j])
        same_pick(fit.solve(fast, [e])[0], fit.solve(dense, [e])[0], e, dense, fast)


# Fixtures whose top grid point stays histogram-only (bound > 0) and differs from
# the exact e: seed 13 sd 0.3 (histogram 9.8e-7 below), seed 15 sd 0 (3.6e-5 above).
HIST_TOPS = [(13, 0.3), (15, 0.0)]


@pytest.mark.parametrize(("seed", "sd"), HIST_TOPS)
def test_ceiling_is_decided_on_the_exact_e(seed: int, sd: float) -> None:
    """A target between the histogram top and the exact top: the pre-fix rule (e >
    histogram max) gave the ceiling or no exact bracket; the fix follows dense."""
    base, plus = spread_pair(seed=seed)
    u = neutral(3)
    t = target_of(base)
    fast = fit.bounds(base, plus, u, t, sd, sweep_top=None)
    dense = fit.bounds(base, plus, u, t, sd, sweep_top=None, fast=False)
    j = int(np.argmax(fast.e_grid))
    assert fast.grid_bound is not None and fast.grid_bound[j] > 0
    assert fast.e_grid[j] != dense.e_grid[j]  # the planted precondition
    e = 0.5 * (fast.e_grid[j] + dense.e_grid[j])
    same_pick(fit.solve(fast, [e])[0], fit.solve(dense, [e])[0], e, dense, fast)


def test_solve_leaves_its_bounds_unchanged_and_refine_returns_the_exact_values() -> (
    None
):
    base, plus = spread_pair(seed=13)
    u = neutral(3)
    t = target_of(base)
    fast = fit.bounds(base, plus, u, t, 0.3, sweep_top=None)
    assert fast.grid_bound is not None
    before = [x.copy() for x in (fast.e_grid, fast.grid_bound, fast.search_e)]
    j = int(np.argmax(fast.e_grid))
    e = float(fast.e_grid[j]) - 0.5 * float(fast.grid_bound[j])
    picks = fit.solve(fast, [e])
    after = (fast.e_grid, fast.grid_bound, fast.search_e)
    assert all(np.array_equal(x, y) for x, y in zip(before, after, strict=True))
    again, refined = fit.refine(fast, [e])
    assert again == picks and refined is not fast
    assert refined.grid_bound is not None and refined.grid_bound[j] == 0.0


def test_root_precision_is_on_beta_where_e_is_flat() -> None:
    """On the flattest grid interval the fast root solves its exact e to the noise
    floor (4 ulp), as the dense brentq does, and the roots differ only by the
    conditioning (same_pick)."""
    fast, dense = _fast_and_dense()
    slopes = np.diff(dense.e_grid) / np.diff(dense.grid)
    j = int(np.argmin(np.where(slopes > 0, slopes, np.inf)))
    e = 0.5 * (dense.e_grid[j] + dense.e_grid[j + 1])
    same_pick(fit.solve(fast, [e])[0], fit.solve(dense, [e])[0], e, dense, fast)


def test_the_same_beta_gives_the_same_bytes_whatever_ran_before() -> None:
    """A2-M7 check 5: no warm start leaks between calls (polish and oracle e)."""
    fast, _ = _fast_and_dense()
    for fn in (fast.e_of, fast.e_polish):
        assert fn is not None
        x = float(fast.grid[5]) * 0.77
        first = fn(x)
        for other in (fast.grid[2], fast.grid[9], x * 1.01):
            fn(float(other))
        assert fn(x) == first


def test_newton_breaks_a_slow_two_cycle_and_keeps_converged_cells() -> None:
    """Leon stage 2 (2026-12-08): on a staircase of large, widely spaced atoms the
    safeguarded Newton step lands just inside the bracket on alternate sides of the
    root, the bracket shrinks a little each time and 200 iterations end unconverged.
    g(a) = sign(a) |a|^0.501 makes the same slow 2-cycle (x -> -0.996 x). The guarded
    tail finds the root; a cell that converges in the main loop keeps its exact
    iterate (byte-identical fitted files)."""
    p = 0.501

    def evaluate(a: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
        s = np.abs(a)
        f = 1.0 + np.sign(a) * s**p
        with np.errstate(divide="ignore"):
            df = np.where(s > 0, p * s ** (p - 1.0), np.inf)
        return f, df

    t = np.ones((2, 1, 1))
    live = np.ones((2, 1, 1), bool)
    lo, hi = np.full((2, 1, 1), -10.0), np.full((2, 1, 1), 10.0)
    a0 = np.array([0.5, 0.0]).reshape(2, 1, 1)  # cycling cell, cell already at root
    a, done, _ = fit._newton(evaluate, t, live, lo, hi, a0)
    assert done.all()
    # the root is 0; g is infinitely steep there, so the bracket collapses on it
    assert abs(a[0, 0, 0]) <= 1e-12
    assert a[1, 0, 0] == 0.0
