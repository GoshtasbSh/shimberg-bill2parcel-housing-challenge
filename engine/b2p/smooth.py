"""This module is the smooth best-hazard option rule (protocol option_class_rule 2.0.0,
team lead decision 2026-11-19): a parcel's log-odds is the log-sum-exp of alpha + beta g
over its valid options, class units follow the softmax shares, and the class alphas are
solved per draw to the class targets by Newton with the exact Jacobian. Session V20 made
it (V20-fit).
"""

from __future__ import annotations

import math
from typing import Any, NamedTuple

import numpy as np
from scipy.special import expit  # type: ignore[import-untyped]

from b2p import fit, hazard, methods

Array = Any
C = len(hazard.CLASSES)
TOL = 1e-11  # relative class-target error of a converged draw
MAXIT = 400  # the plateau steps of a saturated class need more than 100
STEP_MAX = 3.0  # a Newton step moves an alpha by at most this (log-odds)
HALVINGS = 12
# a plateau step doubles while the class stays flat, up to STEP_MAX x 2**PUSH_MAX
PUSH_MAX = 10


class Prepared(NamedTuple):
    """g (n, A, K), 0 where the option is not valid; ok (n, A, K) valid with a finite
    margin; cls (A, K) the hazard class index; units (A, K); parcels (A,)."""

    g: Array
    ok: Array
    cls: Array
    units: Array
    parcels: Array


def prepare(atoms: hazard.Atoms, u: hazard.Draws, overrides: Any = None) -> Prepared:
    """The draws' margins of every option (b2p.hazard.margins), once per draw set."""
    valid = np.asarray(atoms.valid, dtype=bool)
    if valid.shape[1] == 0:
        g = np.zeros((u.n, atoms.size, 0))
    else:
        g = np.asarray(hazard.margins(atoms, u, overrides), dtype=np.float64)
    ok = valid[None] & np.isfinite(g)
    return Prepared(
        np.where(ok, g, 0.0), ok, np.asarray(atoms.cls, dtype=np.int64),
        np.asarray(atoms.units, dtype=np.float64),
        np.asarray(atoms.parcels, dtype=np.float64),
    )  # fmt: skip


def held(base: Prepared, plus: hazard.Atoms) -> Prepared:
    """The capacity-bound channel: base margins, validity and classes (so the base z
    and shares) with the +10% units where the option is valid at +10%, else 0 (as
    b2p.fit.picked_at holds the base pick)."""
    pv = np.asarray(plus.valid, dtype=bool)
    return base._replace(units=np.where(pv, np.asarray(plus.units, np.float64), 0.0))


def _weights(p: Prepared, alpha: Array, beta: float) -> tuple[Array, Array]:
    n = p.g.shape[0]
    al = np.asarray(alpha, dtype=np.float64)[np.arange(n)[:, None, None], p.cls[None]]
    al = np.where(np.isnan(al), -np.inf, al)  # an unfit class adds nothing
    with np.errstate(invalid="ignore"):
        lg = al + float(beta) * p.g
    # one rule (lead decision 2026-11-19): the engine's lse and softmax shares
    return methods.lse_shares(lg, p.ok)


def log_odds(p: Prepared, alpha: Array, beta: float) -> Array:
    """z (n, A): log sum over valid options of exp(alpha_c + beta g); -inf with none."""
    return _weights(p, alpha, beta)[0]


def class_units(
    p: Prepared, alpha: Array, beta: float, sd: float, *, five: bool = False,
    jac: bool = False, nodes: int = fit.SHOCK_NODES,
) -> tuple[Array, Array | None]:  # fmt: skip
    """Expected annual (or five-year) units per draw and class (n, C): sum over atoms
    of parcels x E_shock[P(z + shock)] x sum over options of share x units; with jac
    also dU_c / dalpha_e (n, C, C)."""
    z, sh = _weights(p, alpha, beta)
    x, wt = fit.shock_nodes(sd, nodes)
    ev = np.zeros_like(z)
    dv = np.zeros_like(z)
    for xk, wk in zip(x, wt, strict=True):
        q = expit(z + xk)
        if five:
            ev += wk * (1.0 - (1.0 - q) ** 5)
            dv += wk * 5.0 * q * (1.0 - q) ** 5
        else:
            ev += wk * q
            dv += wk * q * (1.0 - q)
    n, a = z.shape
    s = np.zeros((n, a, C))
    mu = np.zeros((n, a, C))
    for c in range(C):
        mc = p.cls == c
        if mc.any():
            s[..., c] = (sh * mc[None]).sum(axis=2)
            mu[..., c] = (sh * (p.units * mc)[None]).sum(axis=2)
    pw = p.parcels[None, :, None]
    units = (pw * ev[..., None] * mu).sum(axis=1)
    if not jac:
        return units, None
    # dU_c/dalpha_e = sum_a parcels [E' S_e M_c + E (1[c=e] M_c - M_c S_e)]
    j = np.einsum("nac,nae->nce", pw * mu * (dv - ev)[..., None], s)
    j += units[:, :, None] * np.eye(C)[None]
    return units, j


class SmoothFit(NamedTuple):
    """alpha (n, C): -inf where the target is 0, NaN where the draw's class target is
    not reached (unfit); iterations: the Newton iterations run."""

    alpha: Array
    iterations: int


def _err(units: Array, t: Array, li: Array) -> Array:
    with np.errstate(divide="ignore", invalid="ignore"):
        e = np.abs(units[:, li] / t[li][None] - 1.0)
    return np.where(np.isfinite(e), e, np.inf)


def _resid(units: Array, t: Array, li: Array) -> Array:
    with np.errstate(divide="ignore", invalid="ignore"):
        return np.log(units[:, li]) - np.log(t[li])[None]


def _solve(m: Array, v: Array) -> Array:
    """Batched m x = v; a singular system falls back to least squares per draw."""
    try:
        out: Array = np.linalg.solve(m, v[..., None])[..., 0]
        return out
    except np.linalg.LinAlgError:
        return np.stack([np.linalg.lstsq(a, b, rcond=None)[0]
                         for a, b in zip(m, v, strict=True)])  # fmt: skip


def _draws(p: Prepared, act: Array) -> Prepared:
    """The prepared margins of some draws only (the draws still being solved)."""
    return p._replace(g=p.g[act], ok=p.ok[act])


def _sq(r: Array) -> Array:
    out: Array = (np.where(np.isfinite(r), r, 1e300) ** 2).sum(axis=1)
    return out


def fit_alpha(
    p: Prepared, beta: float, target: Array, sd: float, *, init: Array | None = None,
    tol: float = TOL, maxit: int = MAXIT, five: bool = False,
) -> SmoothFit:  # fmt: skip
    """Solve, per draw, the class alphas so the class units equal target (C,) (D-1.3
    under the smooth rule); with five, the five-year class units (the shock held over
    the five years, FI-8, the quantity the forecast reports) equal 5 x target, the
    target read as annual units (calibration fix 2026-12-07). Newton on log units with the exact Jacobian, steps capped
    at STEP_MAX and halved until the squared log residual falls. Where Newton cannot
    improve (a class whose P is exactly 1 in float has a zero Jacobian column), the
    worst class moves toward its target (a class's units never fall as its own alpha
    rises), STEP_MAX doubled on each flat step in a row, kept if the residual does
    not grow; a draw still flat after PUSH_MAX doublings stops (unfit). Only the
    draws not yet solved are evaluated."""
    n = p.g.shape[0]
    t = np.asarray(target, dtype=np.float64) * (5.0 if five else 1.0)
    present = np.array([bool((p.ok & (p.cls == c)[None]).any()) for c in range(C)])
    alpha = np.tile(np.where(t > 0, np.nan, -np.inf), (n, 1))
    li = np.flatnonzero((t > 0) & present)
    if li.size == 0:
        return SmoothFit(alpha, 0)
    start = np.full((n, li.size), -3.0)
    if init is not None:
        i0 = np.asarray(init, dtype=np.float64)[:, li]
        start = np.where(np.isfinite(i0), i0, start)
    alpha[:, li] = start
    units, j = class_units(p, alpha, beta, sd, five=five, jac=True)
    if j is None:  # class_units(jac=True) always returns it
        raise RuntimeError("the Jacobian is missing")
    push = np.zeros(n, dtype=np.int64)
    frozen = np.zeros(n, dtype=bool)
    it = 0
    for it in range(1, maxit + 1):  # noqa: B007
        open_ = (_err(units, t, li).max(axis=1) >= tol) & ~frozen
        if not open_.any():
            break
        act = np.flatnonzero(open_)
        pa = p if act.size == n else _draws(p, act)
        aa, ua, ja = alpha[act], units[act], j[act]
        m = act.size
        r = _resid(ua, t, li)
        base = _sq(r)
        with np.errstate(divide="ignore", invalid="ignore"):
            jl = ja[:, li][:, :, li] / ua[:, li][:, :, None]
        step = np.zeros((m, li.size))
        good = np.isfinite(jl).all(axis=(1, 2)) & np.isfinite(r).all(axis=1)
        if good.any():
            step[good] = -_solve(jl[good], r[good])
        step = np.clip(np.where(np.isfinite(step), step, 0.0), -STEP_MAX, STEP_MAX)
        lam = np.where(good & (np.abs(step).max(axis=1) > 0), 1.0, 0.0)
        trial, tu, tj = aa, ua, ja
        for _ in range(HALVINGS):
            trial = aa.copy()
            trial[:, li] += lam[:, None] * step
            tu, tj = class_units(pa, trial, beta, sd, five=five, jac=True)
            bad = (lam > 0) & ~(_sq(_resid(tu, t, li)) < base)
            if not bad.any():
                break
            lam = np.where(bad, lam / 2.0, lam)
        else:
            lam = np.where(bad, 0.0, lam)
        moved = lam > 0
        if tj is None:
            raise RuntimeError("the Jacobian is missing")
        new_a = np.where(moved[:, None], trial, aa)
        new_u = np.where(moved[:, None], tu, ua)
        new_j = np.where(moved[:, None, None], tj, ja)
        stuck = np.flatnonzero(~moved)
        if stuck.size:
            rs = np.where(np.isfinite(r[stuck]), r[stuck], -1e300)
            worst = np.abs(rs).argmax(axis=1)
            sign = np.sign(rs[np.arange(stuck.size), worst])
            gi = act[stuck]
            ps = _draws(pa, stuck)
            pend = sign != 0
            k = push[gi].copy()
            for _ in range(PUSH_MAX + 2):  # sizes STEP_MAX x 2**k, k falling to 0
                if not pend.any():
                    break
                co = aa[stuck].copy()
                rows_ = np.arange(stuck.size)
                co[rows_, li[worst]] -= np.where(pend, sign * STEP_MAX * 2.0**k, 0.0)
                cu, cj = class_units(ps, co, beta, sd, five=five, jac=True)
                if cj is None:
                    raise RuntimeError("the Jacobian is missing")
                after = _sq(_resid(cu, t, li))
                ok = pend & (after <= base[stuck])
                rows = stuck[ok]
                new_a[rows], new_u[rows], new_j[rows] = co[ok], cu[ok], cj[ok]
                moved[rows] = True
                flat = ok & ~(after < base[stuck])
                push[gi] = np.where(ok, np.where(flat, k + 1, 0), push[gi])
                done_k = ok | (pend & (k == 0))  # accepted, or no smaller size left
                frozen[gi] |= pend & ~ok & (k == 0)
                pend &= ~done_k
                k = np.maximum(k - 1, 0)
            frozen[gi] |= push[gi] > PUSH_MAX
        push[act[moved & ~np.isin(np.arange(m), stuck)]] = 0
        if not moved.any():
            break  # no draw can still improve: the rest are unfit
        alpha[act], units[act], j[act] = new_a, new_u, new_j
    bad_cell = _err(units, t, li) >= tol
    sub = alpha[:, li]
    sub[bad_cell] = np.nan
    alpha[:, li] = sub
    return SmoothFit(alpha, it)


def five_year_total(p: Prepared, alpha: Array, beta: float, sd: float) -> Array:
    """Five-year units per draw, all classes (n,)."""
    units, _ = class_units(p, alpha, beta, sd, five=True)
    total: Array = units.sum(axis=1)
    return total


class EArea(NamedTuple):
    e: float
    capacity_bound: float
    u0: float
    u1: float


def e_of(t0: float, t1: float, th: float, h0_sqft: float, sqft: float) -> EArea:
    """e and its capacity-bound channel on the floor-area stock (as b2p.e0_area.e_at)
    from the mean five-year units at base, +10% and +10% with the base shares held."""
    lg = math.log1p(fit.CHANGE)
    e = math.log((h0_sqft + sqft * t1) / (h0_sqft + sqft * t0)) / lg
    cap = math.log((h0_sqft + sqft * th) / (h0_sqft + sqft * t0)) / lg
    return EArea(e, cap, t0, t1)


def e_at(
    base: hazard.Atoms, plus: hazard.Atoms, u: hazard.Draws, alpha: Array, beta: float,
    sd: float, h0_sqft: float, sqft: float,
) -> EArea:  # fmt: skip
    """e at one beta for given alpha (n, C) on the treated atoms, base and +10%."""
    pb = prepare(base, u)
    t0 = float(five_year_total(pb, alpha, beta, sd).mean())
    t1 = float(five_year_total(prepare(plus, u), alpha, beta, sd).mean())
    th = float(five_year_total(held(pb, plus), alpha, beta, sd).mean())
    return e_of(t0, t1, th, h0_sqft, sqft)
