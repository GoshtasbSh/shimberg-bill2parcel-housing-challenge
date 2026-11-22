"""Tests of the interval settle of the hazard evaluator (ARCH-12 FA11', D-1.2).

They check the per-atom corner bounds against the 2^d corner oracle (every corner
of the draw box, evaluated by b2p.hazard.margins), the z* boundary, the same-option
float guard, the centre-versus-edge sign case (TALLY-R2 A08, A13) and that a
settled evaluate equals the dense one. Every input is synthetic. Session V18 made it.
"""

import itertools
import math
import os
from pathlib import Path
from typing import Any

import numpy as np
import pytest
from b2p import hazard, methods
from b2p.hazard import Adu, Atoms, Draws, Overrides
from b2p.histograms import NFIN
from test_hazard import pin_max_g  # noqa: F401 (the fixture)

pytestmark = pytest.mark.usefixtures("pin_max_g")

C = len(hazard.CLASSES)
NF = NFIN


def synthetic(
    atoms: int = 512, slots: int = 4, seed: int = 31, adu: bool = False
) -> Atoms:
    """Bench-like atoms (fixed seed, every number an estimate): rent and for-sale
    slots, three cost groups, insurance terms, two counties, four rows."""
    rng = np.random.default_rng(seed)
    fin = np.zeros((atoms, slots, NF))
    fin[:, :, 0] = rng.uniform(2e5, 3e6, (atoms, slots))
    fin[:, :, 1] = rng.uniform(1e5, 1.5e6, (atoms, slots))
    fin[:, :, 2] = rng.uniform(1e3, 2e5, (atoms, slots))
    fin[:, :, 3] = rng.uniform(5e4, 9e5, (atoms, slots))
    fin[:, :, 4:] = rng.uniform(0, 4e4, (atoms, slots, 2))
    units = rng.choice([1.0, 2.0, 4.0, 6.0, 48.0], (atoms, slots))
    cls = np.select([units == 1, units == 2, units <= 4], [0, 1, 2], 3)
    extra = None
    if adu:
        afin = np.zeros((atoms, NF))
        afin[:, 0] = rng.uniform(8e4, 3e5, atoms)
        afin[:, 1] = rng.uniform(5e4, 2e5, atoms)
        afin[:, 2] = rng.uniform(0, 2e4, atoms)
        extra = Adu(
            afin,
            rng.uniform(0.5, 0.7, atoms),
            np.full(atoms, 0.85),
            rng.random(atoms) < 0.5,
        )
    return Atoms(
        row=np.sort(rng.integers(0, 4, atoms)),
        n_rows=4,
        county=rng.integers(0, 2, atoms),
        parcels=rng.integers(1, 40, atoms).astype(np.float64),
        millage=rng.choice([0.0, 17.5, 21.25], atoms),
        fin=fin,
        carry=rng.uniform(0.5, 0.9, (atoms, slots)),
        cap=rng.choice([0.8, 0.85], (atoms, slots)),
        units=units,
        cls=cls,
        group=rng.integers(0, 3, (atoms, slots)),
        for_sale=rng.random((atoms, slots)) < 0.3,
        valid=rng.random((atoms, slots)) < 0.8,
        tau=0.0055,
        adu=extra,
    )


def draws(n: int = 256, seed: int = 32, alpha: Any = None, counties: int = 2) -> Draws:
    """Draws over a box like the bench's; alpha planted (default: far from 0 per
    county so that atoms settle on both sides)."""
    rng = np.random.default_rng(seed)
    if alpha is None:
        a = np.empty((n, counties, C))
        a[:, 0, :] = rng.normal(80.0, 1.0, (n, C))
        a[:, 1:, :] = rng.normal(-80.0, 1.0, (n, counties - 1, C))
    else:
        a = np.broadcast_to(np.asarray(alpha, np.float64), (n, counties, C)).copy()
    return Draws(
        cost=rng.uniform(0.9, 1.2, (n, 3)),
        premium=rng.uniform(0.9, 1.2, n),
        cap_rate=rng.uniform(0.05, 0.06, n),
        cap0=0.055,
        k=rng.uniform(1.1, 1.2, n),
        rate=rng.uniform(0.07, 0.09, n),
        ltc=rng.uniform(0.6, 0.8, n),
        wind=rng.uniform(0.5, 1.5, n),
        alpha=a,
        shock=rng.normal(0.0, 0.3, (n, counties)),
        beta=rng.uniform(0.5, 2.0, n),
        alpha_adu=np.full((n, counties), -np.inf),
    )


def corners(u: Draws) -> Draws:
    """The 2^10 corners of the box of u on every g field (three cost groups,
    premium, cap rate, k, rate, loan-to-cost, wind): the test oracle of ARCH-12."""
    lo = [u.cost.min(0)[g] for g in range(3)]
    hi = [u.cost.max(0)[g] for g in range(3)]
    fields = [
        (lo[0], hi[0]), (lo[1], hi[1]), (lo[2], hi[2]),
        (u.premium.min(), u.premium.max()), (u.cap_rate.min(), u.cap_rate.max()),
        (u.k.min(), u.k.max()), (u.rate.min(), u.rate.max()),
        (u.ltc.min(), u.ltc.max()), (u.wind.min(), u.wind.max()),
    ]  # fmt: skip
    pts = np.array(list(itertools.product(*fields)))
    n = pts.shape[0]
    counties = u.alpha.shape[1]
    return Draws(
        cost=pts[:, 0:3].copy(),
        premium=pts[:, 3].copy(),
        cap_rate=pts[:, 4].copy(),
        cap0=u.cap0,
        k=pts[:, 5].copy(),
        rate=pts[:, 6].copy(),
        ltc=pts[:, 7].copy(),
        wind=pts[:, 8].copy(),
        alpha=np.zeros((n, counties, C)),
        shock=np.zeros((n, counties)),
        beta=np.ones(n),
        alpha_adu=np.zeros((n, counties)),
    )


def oracle_check(atoms: Atoms, u: Draws, ov: Overrides | None = None) -> int:
    """Assert the interval bounds equal the 2^d corner extremes at 1e-12 on every
    slot the settle certifies monotone, and that every realised draw lies inside
    them. Return the number of certified slots."""
    b = hazard.bounds(atoms, u, ov)
    g_corner = hazard.margins(atoms, corners(u), ov)
    g_draws = hazard.margins(atoms, u, ov)
    ok = b.sure & np.asarray(atoms.valid, bool)
    tol = 1e-12 * b.scale[:, None] + 1e-300
    with np.errstate(invalid="ignore"):
        cmin, cmax = g_corner.min(0), g_corner.max(0)
        dmin, dmax = g_draws.min(0), g_draws.max(0)
    assert (np.abs(b.g_lo - cmin)[ok] <= np.broadcast_to(tol, ok.shape)[ok]).all()
    assert (np.abs(b.g_hi - cmax)[ok] <= np.broadcast_to(tol, ok.shape)[ok]).all()
    assert (dmin[ok] >= (b.g_lo - tol)[ok]).all()
    assert (dmax[ok] <= (b.g_hi + tol)[ok]).all()
    return int(ok.sum())


def test_interval_bounds_equal_the_corner_oracle() -> None:
    a, u = synthetic(), draws()
    assert oracle_check(a, u) > 0.9 * np.asarray(a.valid).sum()


def test_interval_bounds_equal_the_corner_oracle_with_overrides() -> None:
    a, u = synthetic(seed=41), draws(seed=42)
    ov = Overrides(cost_scale=1.3, rent_scale=0.7, fee_per_unit=4e3, fee_multiplier=2)
    assert oracle_check(a, u, ov) > 0


def test_z_star_is_max_of_37_and_the_county_unit_bound() -> None:
    a = synthetic()
    zs = hazard.z_star(a, 3)
    units = np.where(a.valid, a.units, 0.0).max(axis=1) * a.parcels
    for c in range(3):
        u_c = float(units[a.county == c].sum())
        want = 37.0 if u_c <= 0 else max(37.0, math.log(5.0 * u_c / 1e-13))
        assert zs[c] == pytest.approx(want, rel=0, abs=0)
    assert zs[2] == 37.0  # no atom in county 2
    big = Atoms(**{**a.__dict__, "parcels": a.parcels * 1e6})
    assert hazard.z_star(big, 2)[0] > 37.0


def one_atom(alpha_shift: float, beta: float = 1.0, n: int = 64) -> tuple[Atoms, Draws]:
    """One rent atom with one valid slot and fixed draws but for alpha: z = alpha
    + beta g, with g fixed (every multiplier fixed at one value)."""
    fin = np.zeros((1, 1, NF))
    fin[0, 0, :4] = (3.0, 1.0, 0.0, 1.0)  # value 3, hard 1, acquisition 1
    a = Atoms(
        row=np.zeros(1, np.int64), n_rows=1, county=np.zeros(1, np.int64),
        parcels=np.ones(1), millage=np.zeros(1), fin=fin, carry=np.zeros((1, 1)),
        cap=np.ones((1, 1)), units=np.full((1, 1), 2.0), cls=np.ones((1, 1), np.int64),
        group=np.ones((1, 1), np.int64), for_sale=np.zeros((1, 1), bool),
        valid=np.ones((1, 1), bool), tau=0.0,
    )  # fmt: skip
    one = np.ones(n)
    u = Draws(
        cost=np.ones((n, 3)), premium=one, cap_rate=np.full(n, 0.05), cap0=0.05,
        k=one, rate=np.zeros(n), ltc=np.zeros(n), wind=one,
        alpha=np.full((n, 1, C), alpha_shift), shock=np.zeros((n, 1)),
        beta=np.full(n, beta), alpha_adu=np.full((n, 1), -np.inf),
    )  # fmt: skip
    return a, u


def test_z_star_boundary_settles_outside_and_evaluates_inside() -> None:
    zs = float(hazard.z_star(one_atom(0.0)[0], 1)[0])
    assert zs == 37.0
    g = 1.0  # value 3 - cost 1 over acquisition 1, minus 1
    eps = 1e-9
    cases = [
        (zs + eps - g, "p1"),
        (-zs - eps - g, "p0"),
        (zs - eps - g, "dense"),
        (-zs + eps - g, "dense"),
        (0.0, "dense"),
    ]
    for shift, want in cases:
        a, u = one_atom(shift)
        s = hazard.settle(a, u)
        got = "p1" if s.p1[0] else "p0" if s.p0[0] else "dense"
        assert got == want, (shift, got)
        dense = hazard.evaluate(a, u, methods=NO_CAP, settle=False)
        fast = hazard.evaluate(a, u, methods=NO_CAP)
        assert np.abs(fast.units - dense.units).max() <= 1e-13
    a, u = one_atom(zs + 1.0 - g)
    assert (hazard.evaluate(a, u, methods=NO_CAP).units[0, 1] == 2.0).all()


def at_g(g: float, alpha: Any, beta: Any, shock: Any = 0.0) -> tuple[Atoms, Draws]:
    """one_atom with margin g (value 2 + g) and alpha, beta, shock per draw."""
    a, u = one_atom(0.0)
    fin = a.fin.copy()
    fin[0, 0, 0] = 2.0 + g  # A = B = value - hard 1 - acquisition 1 = g
    n = u.n
    al = np.broadcast_to(np.asarray(alpha, np.float64), (n,))
    return Atoms(**{**a.__dict__, "fin": fin}), Draws(
        **{
            **u.__dict__,
            "alpha": np.repeat(al[:, None, None], C, axis=2).copy(),
            "beta": np.broadcast_to(np.asarray(beta, np.float64), (n,)).copy(),
            "shock": np.broadcast_to(
                np.asarray(shock, np.float64).reshape(-1, 1), (n, 1)
            ).copy(),
        }
    )


def assert_dense(a: Atoms, u: Draws) -> None:
    """The atom must not settle, and evaluate with settle equals it without."""
    s = hazard.settle(a, u)
    assert not s.p1[0] and not s.p0[0]
    fast = hazard.evaluate(a, u, methods=NO_CAP)
    dense = hazard.evaluate(a, u, methods=NO_CAP, settle=False)
    assert fast.units.tobytes() == dense.units.tobytes()


def test_beta_spread_across_z_star_goes_dense_for_positive_and_negative_g() -> None:
    # beta over [0.5, 2.0] (mean 1.25); z* lies inside [alpha + b_lo g, alpha +
    # b_hi g] or [alpha + b_hi g, alpha + b_lo g]: one end of beta settles, the
    # other does not, so the atom is evaluated. Kills the beta-ends swap and a
    # mean beta in z_lo / z_hi (V18 WP1 checker M4, M8).
    zs = float(hazard.z_star(at_g(1.0, 0.0, 1.0)[0], 1)[0])
    beta = np.linspace(0.5, 2.0, 64)
    for g, alpha in (
        (1.0, zs - 1.0),  # z in [zs - 0.5, zs + 1]: P = 1 side, g > 0
        (1.0, -zs - 1.0),  # z in [-zs - 0.5, -zs + 1]: P = 0 side, g > 0
        (-1.0, zs + 1.0),  # z in [zs - 1, zs + 0.5]: P = 1 side, g < 0
        (-1.0, -zs + 1.0),  # z in [-zs - 1, -zs + 0.5]: P = 0 side, g < 0
    ):
        a, u = at_g(g, alpha, beta)
        assert_dense(a, u)
    a, u = at_g(1.0, zs - 0.4, beta)  # every beta clears z*: settles at P = 1
    assert hazard.settle(a, u).p1[0]
    a, u = at_g(-1.0, -zs + 0.4, beta)  # every beta stays below -z*: P = 0
    assert hazard.settle(a, u).p0[0]


def test_one_draw_of_alpha_or_shock_across_z_star_goes_dense() -> None:
    # alpha + shock is bounded by its realised min and max per county and class,
    # never by a mean or without the shock (V18 WP1 checker M6, M7).
    zs = float(hazard.z_star(at_g(1.0, 0.0, 1.0)[0], 1)[0])
    n = 64
    dip = np.zeros(n)
    dip[7] = -6.0
    rise = np.zeros(n)
    rise[7] = 6.0
    high = np.full(n, zs + 5.0 - 1.0)
    low = np.full(n, -zs - 5.0 - 1.0)
    assert_dense(*at_g(1.0, high + dip, 1.0))  # one alpha below z*
    assert_dense(*at_g(1.0, high, 1.0, shock=dip))  # one shock below z*
    assert_dense(*at_g(1.0, low + rise, 1.0))  # one alpha above -z*
    assert_dense(*at_g(1.0, low, 1.0, shock=rise))  # one shock above -z*
    assert hazard.settle(*at_g(1.0, high, 1.0)).p1[0]
    assert hazard.settle(*at_g(1.0, low, 1.0)).p0[0]


def test_settle_refuses_atom_counties_outside_the_draws() -> None:
    a, u = one_atom(0.0)
    far = Atoms(**{**a.__dict__, "county": np.array([3])})
    with pytest.raises(ValueError, match="counties"):
        hazard.settle(far, u)


def test_mixed_signs_of_z_over_the_box_are_evaluated() -> None:
    a, u = one_atom(0.0)
    alpha = u.alpha.copy()
    alpha[: u.n // 2] = 50.0
    alpha[u.n // 2 :] = -50.0
    u = Draws(**{**u.__dict__, "alpha": alpha})
    s = hazard.settle(a, u)
    assert not s.p1[0] and not s.p0[0]


def test_planted_option_near_tie_is_evaluated_never_settled() -> None:
    a, u = one_atom(60.0)
    fin = np.repeat(a.fin, 2, axis=1)
    fin[0, 1, 0] = fin[0, 0, 0] * (1.0 + 1e-14)  # gap far below 1e-12 x M
    two = Atoms(
        **{
            **a.__dict__,
            "fin": fin,
            "carry": np.zeros((1, 2)),
            "cap": np.ones((1, 2)),
            "units": np.array([[2.0, 6.0]]),
            "cls": np.array([[1, 3]]),
            "group": np.ones((1, 2), np.int64),
            "for_sale": np.zeros((1, 2), bool),
            "valid": np.ones((1, 2), bool),
        }
    )
    s = hazard.settle(two, u)
    assert not s.p1[0] and not s.p0[0]
    fin[0, 1, 0] = fin[0, 0, 0] * 2.0  # a clear winner settles
    clear = Atoms(**{**two.__dict__, "fin": fin})
    s = hazard.settle(clear, u)
    assert s.p1[0] and s.best[0] == 1


def test_a_sign_varying_partial_goes_dense_centre_differs_from_edge() -> None:
    # dg/d(cap rate) has the sign of -(premium V - I_flood - w I_wind) = -(1 - w)
    # with V = 1 and I_wind = 1: over w in [0.6, 1.5] it is positive at the centre
    # (w = 1.05) and at w = 1.5, negative at w = 0.6. A centre sample would call
    # the axis monotone; the interval bound must not.
    a, u = one_atom(60.0)
    fin = a.fin.copy()
    fin[0, 0, :] = (1.0, 0.0, 0.0, 1.0, 0.0, 1.0)
    edge = Atoms(**{**a.__dict__, "fin": fin})
    n = u.n
    u = Draws(
        **{
            **u.__dict__,
            "cap_rate": np.linspace(0.04, 0.06, n),
            "wind": np.linspace(0.6, 1.5, n),
        }
    )
    b = hazard.bounds(edge, u)
    assert not b.sure[0, 0]
    s = hazard.settle(edge, u)
    assert not s.p1[0] and not s.p0[0]


def test_settled_evaluate_equals_dense_and_settles_on_both_sides() -> None:
    a, u = synthetic(), draws()
    s = hazard.settle(a, u)
    assert s.p1.any() and s.p0.any()
    dense = hazard.evaluate(a, u, methods=NO_CAP, settle=False)
    fast = hazard.evaluate(a, u, methods=NO_CAP)
    assert (
        np.abs(fast.units - dense.units).max()
        <= 1e-13 + 1e-12 * np.abs(dense.units).max()
    )
    assert np.abs(fast.adu - dense.adu).max() <= 1e-13


def test_settle_false_and_the_unsettled_rule_give_the_dense_bytes() -> None:
    a, u = synthetic(adu=True), draws()
    dense = hazard.evaluate(a, u, methods=NO_CAP, settle=False)
    mnl = methods.Resolved(methods.mnl, methods.none, {})
    s = hazard.settle(a, u, methods=mnl)
    assert not (s.p1 | s.p0).any()
    one = hazard.evaluate(a, u, methods=mnl)
    two = hazard.evaluate(a, u, methods=mnl, settle=False)
    assert one.units.tobytes() == two.units.tobytes()
    assert dense.units.shape == one.units.shape


def test_adu_atoms_are_never_settled_and_empty_atoms_are_skipped() -> None:
    a, u = synthetic(adu=True), draws()
    s = hazard.settle(a, u)
    assert a.adu is not None
    v = np.asarray(a.adu.valid)
    assert not (s.p1 | s.p0)[v].any()
    empty = Atoms(**{**a.__dict__, "valid": np.zeros_like(a.valid), "adu": None})
    e = hazard.settle(empty, u)
    assert e.skip.all()
    out = hazard.evaluate(empty, u, methods=NO_CAP)
    assert not out.units.any() and not out.adu.any()


def test_settle_is_gated_per_county_shard_and_slow_sliders_go_to_the_job_lane() -> None:
    a, u = synthetic(), draws()
    s = hazard.settle(a, u)
    assert set(s.wall_s) == {0, 1}
    assert all(w >= 0.0 for w in s.wall_s.values())
    assert hazard.lane([0.01, 0.02]) == "live"
    assert hazard.lane([0.1, 0.06]) == "job"
    assert hazard.LIVE_BUDGET_S == 0.150


NO_CAP = methods.Resolved(methods.max_g, methods.none, {})


@pytest.mark.skipif(
    not os.environ.get("B2P_SETTLE_RUN"),
    reason="B2P_SETTLE_RUN unset: the oracle on every real Alachua atom runs on a "
    "local run folder only (no data in CI)",
)
def test_oracle_on_every_alachua_atom_of_a_run() -> None:
    from b2p.atoms import run_atoms

    found = run_atoms(Path(os.environ["B2P_SETTLE_RUN"]))
    a = found.atoms
    u = draws(counties=int(np.asarray(a.county).max()) + 1 if a.size else 1)
    oracle_check(a, u)
    s = hazard.settle(a, u)
    dense = hazard.evaluate(a, u, methods=NO_CAP, settle=False)
    fast = hazard.evaluate(a, u, methods=NO_CAP)
    assert (
        np.abs(fast.units - dense.units).max()
        <= 1e-13 + 1e-12 * np.abs(dense.units).max()
    )
    print(
        f"alachua atoms {a.size} valid_slots {int(np.asarray(a.valid).sum())} "
        f"p1 {int(s.p1.sum())} p0 {int(s.p0.sum())} skip {int(s.skip.sum())}"
    )


def counting(monkeypatch: pytest.MonkeyPatch) -> list[int]:
    """Count the atoms the expensive interval bounds are computed for."""
    seen: list[int] = []
    real = hazard._bounds_at

    def spy(atoms: Atoms, u: Draws, ov: Overrides, at: Any) -> hazard.Bounds:
        seen.append(int(np.asarray(at).size) if not isinstance(at, slice) else -1)
        return real(atoms, u, ov, at)

    monkeypatch.setattr(hazard, "_bounds_at", spy)
    return seen


def test_a_run_where_no_atom_can_settle_skips_the_interval_bounds(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # alpha 0, beta in [0.5, 2], g of a few units: |z| stays far below z*, which
    # the cheap one-draw gate proves, so the interval bounds never run and the
    # evaluate is the dense one byte for byte.
    a, u = synthetic(adu=True), draws(alpha=0.0)
    seen = counting(monkeypatch)
    s = hazard.settle(a, u)
    assert not (s.p1 | s.p0).any() and seen == []
    given: list[object] = []
    real_block = hazard._block_sum

    def block_spy(*args: Any) -> hazard.BlockSum:
        given.append(args[5])  # the settle each block receives (bounds is last, V21)
        return real_block(*args)

    monkeypatch.setattr(hazard, "_block_sum", block_spy)
    fast = hazard.evaluate(a, u, methods=NO_CAP)
    assert given and all(st is None for st in given)  # the exact dense block code
    dense = hazard.evaluate(a, u, methods=NO_CAP, settle=False)
    assert seen == []
    assert fast.units.tobytes() == dense.units.tobytes()
    assert fast.adu.tobytes() == dense.adu.tobytes()


def test_the_gate_bounds_only_atoms_that_can_settle_and_keeps_every_verdict(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    a, u = synthetic(), draws()  # county 0 near +80, county 1 near -80
    full = hazard.settle(a, u, gate=False)
    seen = counting(monkeypatch)
    s = hazard.settle(a, u)
    for x, y in zip(s[:4], full[:4], strict=True):
        assert np.asarray(x).tobytes() == np.asarray(y).tobytes()
    assert sum(seen) <= a.size and s.p1.any() and s.p0.any()
    # a run with alpha near 0 in county 1 only: its atoms are never bounded
    alpha = np.asarray(u.alpha).copy()
    alpha[:, 1, :] = 0.0
    half = Draws(**{**u.__dict__, "alpha": alpha})
    seen.clear()
    s = hazard.settle(a, half)
    in_one = int(((np.asarray(a.county) == 1) & np.asarray(a.valid).any(1)).sum())
    assert sum(seen) <= a.size - in_one
    ref = hazard.settle(a, half, gate=False)
    assert s.p1.tobytes() == ref.p1.tobytes() and s.p0.tobytes() == ref.p0.tobytes()


def test_the_one_draw_gate_never_drops_an_atom_that_would_settle() -> None:
    # Over many planted alpha levels around +/- z*, the gated settle equals the
    # full one atom for atom.
    a = synthetic(atoms=256, seed=93)
    for level in (-90.0, -46.0, -44.0, -40.0, 0.0, 40.0, 44.0, 46.0, 90.0):
        u = draws(n=32, seed=94, alpha=level)
        g, f = hazard.settle(a, u), hazard.settle(a, u, gate=False)
        assert g.p1.tobytes() == f.p1.tobytes(), level
        assert g.p0.tobytes() == f.p0.tobytes(), level
        assert g.best[g.p1].tobytes() == f.best[f.p1].tobytes(), level
