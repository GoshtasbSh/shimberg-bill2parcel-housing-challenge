"""Tests of the beta floor (B7f; 06-DESIGN D-1.3, D-1.4, D-1.39; ARCH-13; FI-25).

They check the exact alpha fit (today reproduces the fit target per draw, county and
class), the five-year units against the hazard evaluator, the mechanical floor e0
with its two channels (capacity-bound and option switch), beta_cap = 10 / sd(g), the
33-point grid, beta_max, the root find and the floor and ceiling labels. Every atom
here is synthetic. Session V20 made this file (WP1).
"""

import math
from typing import Any

import numpy as np
import pytest
from b2p import fit, hazard, methods
from b2p.hazard import Atoms, Draws
from b2p.histograms import NFIN

C = len(hazard.CLASSES)
LN = math.log(1.1)


def cls_of(units: Any) -> Any:
    u = np.asarray(units)
    return np.select([u <= 1, u <= 2, u <= 4], [0, 1, 2], 3)


def atoms(g: Any, units: Any, valid: Any = None, county: Any = None) -> Atoms:
    """Atoms whose margins are exactly g at neutral draws (acquisition 1, no cost,
    value 1 + g), one row; county per atom (default 0)."""
    g = np.asarray(g, dtype=np.float64)
    a, k = g.shape
    fin = np.zeros((a, k, NFIN))
    fin[:, :, 0] = 1.0 + g
    fin[:, :, 3] = 1.0
    u = np.broadcast_to(np.asarray(units, dtype=np.float64), (a, k)).copy()
    ok = np.ones((a, k), bool) if valid is None else np.asarray(valid, bool)
    cty = np.zeros(a, np.int64) if county is None else np.asarray(county, np.int64)
    return Atoms(
        row=np.zeros(a, np.int64),
        n_rows=1,
        county=cty,
        parcels=np.ones(a),
        millage=np.zeros(a),
        fin=fin,
        carry=np.zeros((a, k)),
        cap=np.ones((a, k)),
        units=u,
        cls=cls_of(u),
        group=np.ones((a, k), np.int64),
        for_sale=np.zeros((a, k), bool),
        valid=ok,
        tau=0.0,
    )


def neutral(n: int, counties: int = 1, beta: Any = 0.0) -> Draws:
    one = np.ones(n)
    return Draws(
        cost=np.ones((n, 3)),
        premium=one,
        cap_rate=np.full(n, 0.05),
        cap0=0.05,
        k=one,
        rate=np.zeros(n),
        ltc=np.zeros(n),
        wind=one,
        alpha=np.zeros((n, counties, C)),
        shock=np.zeros((n, counties)),
        beta=np.broadcast_to(np.asarray(beta, np.float64), (n,)).copy(),
        alpha_adu=np.full((n, counties), -np.inf),
    )


def pair(seed: int = 3, lots: int = 60) -> tuple[Atoms, Atoms]:
    """Base atoms and the same atoms at +10% capacity. Slot 0 is a 3-unit option;
    slot 1 a 6-unit option whose units rise to 7 at +10% on the capacity-bound
    half (same class) and whose g rises on a quarter, so the max-g pick switches
    from slot 0 to slot 1 there; slot 0 of the higher-g lots gains a unit."""
    rng = np.random.default_rng(seed)
    g = np.stack([rng.uniform(-0.5, 0.5, lots), rng.uniform(-0.8, 0.2, lots)], 1)
    units = np.stack([np.full(lots, 3.0), np.full(lots, 6.0)], 1)
    g2, u2 = g.copy(), units.copy()
    bound = np.arange(lots) % 2 == 0
    u2[bound, 1] = 7.0
    switch = np.arange(lots) % 4 == 1
    g2[switch, 1] = g[switch, 0] + 0.3  # slot 1 now beats slot 0
    # higher-g lots gain more, so the elasticity rises with beta
    rich = g[:, 0] > 0.2
    u2[rich, 0] = 4.0
    return atoms(g, units), atoms(g2, u2)


def target_of(base: Atoms, share: float = 0.05, counties: int = 1) -> Any:
    """A fit target per county and class: share of each class's units at stake."""
    p = fit.picked(base, neutral(1, counties))
    t = np.zeros((counties, C))
    np.add.at(t, (p.county, p.cls[0]), p.w[0])
    return t * share


# --- shock nodes ---------------------------------------------------------------


def test_shock_nodes_are_a_normal_quadrature() -> None:
    x, w = fit.shock_nodes(0.4, 16)
    assert x.shape == w.shape == (16,)
    assert abs(w.sum() - 1.0) < 1e-14
    assert abs((w * x).sum()) < 1e-14
    assert abs((w * x * x).sum() - 0.16) < 1e-14
    # E[expit(s)] against a fine trapezoid on the normal density
    s = np.linspace(-8 * 0.4, 8 * 0.4, 200001)
    dens = np.exp(-0.5 * (s / 0.4) ** 2) / (0.4 * math.sqrt(2 * math.pi))
    ref = np.trapezoid(dens / (1 + np.exp(-(s - 2.0))), s)
    got = (w / (1 + np.exp(-(x - 2.0)))).sum()
    assert abs(got - ref) < 1e-10


def test_zero_shock_is_one_node() -> None:
    x, w = fit.shock_nodes(0.0)
    assert x.tolist() == [0.0] and w.tolist() == [1.0]


# --- the exact alpha fit (D-1.3) ----------------------------------------------


@pytest.mark.parametrize("beta", [0.0, 1.7])
@pytest.mark.parametrize("sd", [0.0, 0.5])
def test_alpha_fit_reproduces_the_target_per_draw_county_and_class(
    beta: float, sd: float
) -> None:
    rng = np.random.default_rng(9)
    g = rng.uniform(-1, 1, (80, 3))
    units = rng.choice([1.0, 2.0, 3.0, 8.0], (80, 3))
    a = atoms(g, units, county=np.arange(80) % 2)
    u = neutral(4, counties=2, beta=beta)
    p = fit.picked(a, u)
    t = np.zeros((2, C))
    np.add.at(t, (a.county, p.cls[0]), 0.04 * p.w[0])
    res = fit.fit_alpha(p, u.beta, t, sd)
    got = fit.annual_units(p, res.alpha, u.beta, sd)
    ok = t > 0
    assert np.all(np.abs(got[:, ok] - t[ok]) <= 1e-12 * t[ok])
    assert not res.unfit[ok].any()
    assert np.isneginf(res.alpha[:, ~ok]).all()  # zero target: alpha = -inf


def test_a_cell_with_a_target_but_no_computable_option_is_unfit_not_fitted() -> None:
    """missing_inputs rows (no valid option) are never fitted (V20 GO note)."""
    a = atoms([[0.1], [0.2]], [[1.0], [1.0]], valid=[[True], [False]])
    u = neutral(2)
    p = fit.picked(a, u)
    t = np.zeros((1, C))
    t[0, 0] = 0.1
    t[0, 3] = 5.0  # a 5+ target with no 5+ option
    res = fit.fit_alpha(p, u.beta, t, 0.0)
    assert res.unfit[0, 3] and not res.unfit[0, 0]
    assert np.isnan(res.alpha[:, 0, 3]).all()


def test_a_target_at_or_above_the_units_at_stake_is_unfit() -> None:
    a = atoms([[0.1]], [[1.0]])
    u = neutral(1)
    p = fit.picked(a, u)
    t = np.zeros((1, C))
    t[0, 0] = 1.0  # P would have to be 1
    assert fit.fit_alpha(p, u.beta, t, 0.0).unfit[0, 0]


def test_five_year_units_match_the_hazard_evaluator() -> None:
    base, _ = pair()
    u = neutral(3, beta=[0.0, 0.8, 2.5])
    p = fit.picked(base, u)
    res = fit.fit_alpha(p, u.beta, target_of(base), 0.0)
    alpha = np.where(np.isfinite(res.alpha), res.alpha, -np.inf)
    run = Draws(**{**u.__dict__, "alpha": alpha})
    no_cap = methods.resolve(
        {**methods.default_methods(), "option_rule": fit.DEFAULT_RULE,
         "demand_ceiling": methods.ref("demand_ceiling", "none")}
    )  # fmt: skip
    want = hazard.evaluate(base, run, methods=no_cap, settle=False).units[0]
    got = fit.five_year_units(p, alpha, u.beta, 0.0)[:, 0, :]
    assert np.allclose(got, want.T, rtol=1e-13, atol=0.0)


def test_only_the_registered_option_rule_is_fitted() -> None:
    """A2-M6 / A2-e n/a: alpha and e0 are stored per method id; mnl is not
    registered, so the fit refuses it."""
    base, _ = pair()
    u = neutral(1)
    with pytest.raises(ValueError, match="option_rule"):
        fit.picked(base, u, method="mnl@1.0.0")
    # b2p.fit fits max_g@1.0.0; the registry default is smooth_max@2.0.0 (V21)
    assert fit.DEFAULT_RULE == "max_g@1.0.0"
    assert methods.default_methods()["option_rule"] == "smooth_max@2.0.0"


# --- the floor e0 and its channels (D-1.39 a) -------------------------------------


def test_e0_is_the_flow_elasticity_at_beta_zero_with_alpha_refitted() -> None:
    base, plus = pair()
    u = neutral(2)
    t = target_of(base)
    f = fit.floor(base, plus, u, t, 0.0)
    pb, pp = fit.picked(base, u), fit.picked(plus, u)
    res = fit.fit_alpha(pb, u.beta, t, 0.0)
    a = np.where(np.isfinite(res.alpha), res.alpha, -np.inf)
    u0 = fit.five_year_units(pb, a, u.beta, 0.0).sum()
    u1 = fit.five_year_units(pp, a, u.beta, 0.0).sum()
    assert abs(f.e0 - math.log(u1 / u0) / LN) < 1e-12
    assert f.e0 > 0.0
    assert f.method == fit.DEFAULT_RULE and f.numerator == "flow"


def test_e0_splits_into_capacity_bound_and_option_switch_channels() -> None:
    base, plus = pair()
    f = fit.floor(base, plus, neutral(2), target_of(base), 0.0)
    assert f.capacity_bound > 0.0 and f.option_switch > 0.0
    assert abs(f.capacity_bound + f.option_switch - f.e0) < 1e-12
    assert set(f.by_class) == set(hazard.CLASSES)


def test_no_capacity_change_gives_e0_zero() -> None:
    base, _ = pair()
    f = fit.floor(base, base, neutral(2), target_of(base), 0.0)
    assert f.e0 == 0.0 and f.capacity_bound == 0.0 and f.option_switch == 0.0


def test_stock_numerator_uses_the_housing_stock() -> None:
    base, plus = pair()
    u = neutral(2)
    t = target_of(base)
    flow = fit.floor(base, plus, u, t, 0.0)
    stock = fit.floor(base, plus, u, t, 0.0, numerator="stock", h0=1e4)
    u0 = flow.u0
    u1 = u0 * math.exp(flow.e0 * LN)
    assert abs(stock.e0 - math.log((1e4 + u1) / (1e4 + u0)) / LN) < 1e-12
    with pytest.raises(ValueError, match="h0"):
        fit.floor(base, plus, u, t, 0.0, numerator="stock")


def test_paired_atoms_must_be_the_same_lots() -> None:
    base, plus = pair()
    other = atoms(np.zeros((3, 2)), np.ones((3, 2)))
    with pytest.raises(ValueError, match="same atoms"):
        fit.floor(base, other, neutral(1), target_of(base), 0.0)


def test_no_computable_option_anywhere_is_refused() -> None:
    a = atoms([[0.1], [0.2]], [[1.0], [1.0]], valid=[[False], [False]])
    t = np.zeros((1, C))
    t[0, 0] = 1.0
    with pytest.raises(ValueError, match="no atom has a computable option"):
        fit.floor(a, a, neutral(1), t, 0.0)


# --- beta_cap, beta_max, the grid (D-1.39 b, c; FI-25) ---------------------------


def test_beta_cap_is_ten_over_the_sd_of_g() -> None:
    base, _ = pair()
    u = neutral(2)
    p = fit.picked(base, u)
    ok = p.w > 0
    lots = np.broadcast_to(p.parcels, ok.shape)[ok]
    want = 10.0 / np.sqrt(np.cov(p.g[ok], aweights=lots, ddof=0))
    assert abs(fit.beta_cap(base, u) - want) < 1e-12 * want


def test_grid_has_33_points_from_zero() -> None:
    gr = fit.grid(4.0)
    assert gr.size == fit.GRID_POINTS == 33 and gr[0] == 0.0 and gr[-1] == 4.0


def test_beta_max_is_the_first_grid_beta_reaching_twice_the_sweep_top() -> None:
    base, plus = pair()
    u = neutral(2)
    t = target_of(base)
    b = fit.bounds(base, plus, u, t, 0.0, sweep_top=None)
    top = 0.5 * float(np.interp(0.5, [0, 1], [b.e_grid[0], b.e_grid[-1]]))
    b2 = fit.bounds(base, plus, u, t, 0.0, sweep_top=top)
    i = int(np.argmax(b2.search_e >= 2 * top))
    assert b2.reached and b2.beta_max == b2.search_grid[i]
    assert b2.beta_max <= b2.beta_cap
    assert b2.grid.size == 33 and b2.grid[-1] == b2.beta_max


def test_a_saturating_elasticity_stops_at_beta_cap_with_the_ceiling() -> None:
    base, plus = pair()
    u = neutral(2)
    t = target_of(base)
    b = fit.bounds(base, plus, u, t, 0.0, sweep_top=1e6)
    assert not b.reached and b.beta_max == b.beta_cap
    assert math.isfinite(b.e_max) and np.isfinite(b.e_grid).all()
    pick = fit.solve(b, [b.e_max * 1.5])[0]
    assert pick.beta == b.beta_cap
    assert pick.label == fit.ceiling_label(b.e_max * 1.5, b.e_max)


# --- root find, floor and ceiling labels (D-1.4, D-1.39 d) -----------------------


def test_planted_beta_is_recovered_within_1e_6() -> None:
    base, plus = pair()
    u = neutral(2)
    t = target_of(base)
    planted = 0.7
    e_star = fit.elasticity(base, plus, u, t, 0.0, planted)
    b = fit.bounds(base, plus, u, t, 0.0, sweep_top=e_star)
    assert b.monotone
    got = fit.solve(b, [e_star])[0]
    assert got.label is None
    assert abs(got.beta - planted) < 1e-6


def test_a_planted_value_below_e0_gives_beta_zero_and_the_floor_label() -> None:
    base, plus = pair()
    u = neutral(2)
    t = target_of(base)
    b = fit.bounds(base, plus, u, t, 0.0, sweep_top=0.1)
    picks = fit.solve(b, [0.0, b.e0 / 2])
    for p in picks:
        assert p.beta == 0.0
        assert p.label == fit.floor_label(p.e, b.e0)
        assert "builder response at floor" in p.label


def test_beta_is_never_negative() -> None:
    base, plus = pair()
    u = neutral(2)
    b = fit.bounds(base, plus, u, target_of(base), 0.0, sweep_top=0.1)
    picks = fit.solve(b, [-1.0, 0.0, b.e0, b.e0 * 1.01])
    assert all(p.beta >= 0.0 for p in picks)


def test_floor_share_caveat_above_phi_only() -> None:
    assert fit.PHI == 0.5
    assert fit.headline_caveat(0.51) == fit.FLOOR_CAVEAT
    assert fit.headline_caveat(0.5) is None
    assert fit.headline_caveat(0.2) is None
    base, plus = pair()
    u = neutral(2)
    b = fit.bounds(base, plus, u, target_of(base), 0.0, sweep_top=0.1)
    s = fit.sweep(b, [0.0, b.e0 / 2, b.e0 * 1.01])
    assert abs(s.floor_share - 2 / 3) < 1e-15 and s.ceiling_share == 0.0
    assert s.caveat == fit.FLOOR_CAVEAT and s.cannot_say == fit.FLOOR_CANNOT_SAY


def test_non_monotone_grid_uses_the_smallest_root_and_publishes_the_grid() -> None:
    gr = np.linspace(0, 1, 33)
    e = 0.1 + np.sin(gr * 3 * math.pi) * 0.05 + gr * 0.01
    b = fit.Bounds.planted(gr, e, e0=0.1, beta_cap=1.0, e_max=float(e.max()))
    assert not b.monotone
    target = 0.12
    got = fit.solve(b, [target])[0]
    first = int(np.argmax(e >= target))
    assert gr[first - 1] <= got.beta <= gr[first]


# --- V20 WP1 fix 1 (lead check aae6d3e) -----------------------------------------


def emptying_pair(lots: int = 40) -> tuple[Atoms, Atoms]:
    """Half the lots pick the 3-unit slot (class 3-4) today; at +10% the 6-unit
    slot (5+) beats it on every lot, so class 3-4 empties."""
    g = np.zeros((lots, 2))
    g[:, 0] = np.where(np.arange(lots) % 2 == 0, 0.3, -0.3)
    units = np.stack([np.full(lots, 3.0), np.full(lots, 6.0)], 1)
    g2 = g.copy()
    g2[:, 1] = 0.5
    return atoms(g, units), atoms(g2, units)


def test_a_class_that_empties_at_plus_10_percent_is_named_not_a_crash() -> None:
    base, plus = emptying_pair()
    u = neutral(2)
    t = target_of(base)
    assert t[0, 2] > 0 and t[0, 3] > 0  # both classes have a target today
    f = fit.floor(base, plus, u, t, 0.0)
    assert f.by_class["3-4 units"] == -math.inf
    assert f.emptied == ["3-4 units"]
    assert math.isfinite(f.e0) and math.isfinite(f.by_class["5+ units"])
    assert math.isnan(f.by_class["1-unit"])  # no units today: NaN, not emptied


def test_every_unit_vanishing_at_plus_10_percent_is_refused_by_name() -> None:
    base, _ = emptying_pair()
    gone = atoms(np.zeros((base.size, 2)), base.units, valid=np.zeros_like(base.valid))
    with pytest.raises(ValueError, match="every unit vanishes"):
        fit.floor(base, gone, neutral(1), target_of(base), 0.0)


def test_sd_of_g_zero_is_refused() -> None:
    flat = atoms(np.full((5, 2), 0.2), np.stack([np.ones(5), np.full(5, 6.0)], 1))
    with pytest.raises(ValueError, match=r"sd\(g\) is 0"):
        fit.beta_cap(flat, neutral(3))


def test_alpha_fit_flags_cells_that_did_not_converge(monkeypatch: Any) -> None:
    base, plus = pair()
    u = neutral(2)
    t = target_of(base)
    p = fit.picked(base, u)
    ok = fit.fit_alpha(p, u.beta, t, 0.4)
    assert not ok.unconverged.any()
    monkeypatch.setattr(fit, "_MAX_ITER", 1)
    bad = fit.fit_alpha(p, u.beta, t, 0.4)
    assert bad.unconverged[t > 0].all() and not bad.unconverged[t == 0].any()
    with pytest.raises(ValueError, match="did not converge"):
        fit.floor(base, plus, u, t, 0.4)


def test_beta_max_at_the_first_grid_point_when_e0_reaches_the_target_is_labelled() -> (
    None
):
    base, plus = pair()
    u = neutral(2)
    t = target_of(base)
    b = fit.bounds(base, plus, u, t, 0.0, sweep_top=1e-9)
    assert b.reached and b.beta_max == b.search_grid[1]
    assert b.note == fit.BETA_MAX_AT_E0
    assert fit.bounds(base, plus, u, t, 0.0, sweep_top=1e6).note is None
