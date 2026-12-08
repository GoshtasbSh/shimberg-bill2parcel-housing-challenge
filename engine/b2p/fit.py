"""This module fits the hazard intercept alpha and measures the beta floor (06-DESIGN
D-1.3, D-1.4, D-1.39; ARCH-13; FI-25): the exact per-draw alpha root, the mechanical
elasticity e0 at beta = 0 with its two channels, beta_cap, the 33-point grid, beta_max
and the root find from a study elasticity to beta, with the floor and ceiling labels.

Session V20 made it (WP1, B7f). The exact fit here is the dense oracle that the
moment-histogram fit of WP2 is checked against. Every input is a pair of atom sets,
the fit-year atoms and the same atoms with a uniform +10% capacity change; the
elasticity is d ln(today units) / d ln(allowed capacity) as a finite difference over
that change. Design choices (no published source, `estimate`) are named where made.
"""

import dataclasses
import math
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from typing import Any, Literal, NamedTuple

import numpy as np
import numpy.typing as npt
from scipy.optimize import brentq  # type: ignore[import-untyped]
from scipy.special import expit, logit  # type: ignore[import-untyped]

from b2p import hazard
from b2p import methods as registry
from b2p.hazard import Atoms, Draws, Overrides
from b2p.methods import five_year

Array = npt.NDArray[Any]
Numerator = Literal["flow", "stock"]

# The fitted option rule (A2-M6: alpha and e0 are stored per method id). This module
# fits max_g@1.0.0 (the default until 2026-11-19, its e0 registered and never
# changed); smooth_max@2.0.0, the registry default since then, is fitted by
# b2p.smooth (V20-fit). option_rule=mnl is not registered (A2-e n/a, STATUS TL13
# 2026-11-15), so the fit refuses it. V21: pinned here, no longer read from the
# registry default (which is smooth_max).
DEFAULT_RULE = registry.ref("option_rule", "max_g")
# Shock quadrature nodes (ARCH-13: 16, tested vs 64 in WP2). Gauss-Hermite on the
# normal shock; a speed and accuracy setting, not a model value.
SHOCK_NODES = 16
# The uniform capacity change of D-1.4 (+10%).
CHANGE = 0.10
# D-1.39 (c), FI-25: e(beta) on a 33-point grid; beta_cap = 10 / sd(g) (a one-sd
# margin change moves the log-odds by 10); beta_max = the first grid beta whose e
# reaches 2 x the top of the sweep; floor-share caveat above PHI. All design choices,
# `estimate`, registered in validation/protocol.yaml (STATUS TL13, 2026-11-15).
GRID_POINTS = 33
BETA_CAP_LOGODDS = 10.0
BETA_MAX_FACTOR = 2.0
PHI = 0.5
# The exact alpha root stops at this relative error of the fitted units.
FIT_RTOL = 1e-14
_MAX_ITER = 200
# sd(g) at or below this share of max(1, |g|) is rounding of a constant g: refused.
SD_ROUNDING = 1e-12

BETA_MAX_AT_E0 = (
    "beta_max at the first positive grid point: e0 already reaches 2 x the top of "
    "the sweep, so every sweep value is at or below the floor (design choice, "
    "estimate: a zero-width grid is never used)"
)
FLOOR_CAVEAT = (
    "In most simulated futures builders are assumed not to respond to profit; this "
    "difference is mainly the mechanical capacity change"
)
FLOOR_CANNOT_SAY = (
    "At the low end of the evidence builders are assumed not to respond to profit; "
    "homes still change because the bill raises allowed units where the limit binds."
)


def floor_label(e: float, e0: float) -> str:
    """The D-1.39 (d) label of a study value below the mechanical floor."""
    return (
        f"builder response at floor: the study value ({e:.4g}) is below the model's "
        f"mechanical response ({e0:.4g})"
    )


def ceiling_label(e: float, e_max: float) -> str:
    """The D-1.39 (b) label of a study value above the model's maximum response."""
    return (
        f"builder response at ceiling: the study value ({e:.4g}) is above the "
        f"model's maximum response ({e_max:.4g})"
    )


def headline_caveat(floor_share: float) -> str | None:
    """The headline caveat of a difference Figure whose floor share exceeds PHI."""
    return FLOOR_CAVEAT if floor_share > PHI else None


def shock_nodes(sd: float, nodes: int = SHOCK_NODES) -> tuple[Array, Array]:
    """Return (x, w): Gauss-Hermite nodes and weights (sum 1) of a normal shock with
    standard deviation sd; sd = 0 is the single node 0."""
    if not (math.isfinite(sd) and sd >= 0.0) or nodes < 1:
        raise ValueError(f"shock sd must be finite and >= 0, nodes >= 1: {sd}, {nodes}")
    if sd == 0.0:
        return np.zeros(1), np.ones(1)
    x, w = np.polynomial.hermite_e.hermegauss(nodes)
    return x * sd, w / w.sum()


class Picked(NamedTuple):
    """The max-g option of every atom and draw (D-1.1; pick independent of alpha and
    beta). g, cls, slot and w (units x parcels of the pick, 0 for a lot with no
    valid option) are (n, A); county, parcels and has (a valid option) are (A,)."""

    g: Array
    cls: Array
    slot: Array
    w: Array
    county: Array
    parcels: Array
    has: Array


def _pick(atoms: Atoms, g: Array, slot: Array) -> Picked:
    a = atoms.size
    lot = np.arange(a)[None, :]
    valid = np.asarray(atoms.valid, dtype=bool)
    parcels = np.asarray(atoms.parcels, dtype=np.float64)
    if valid.shape[1] == 0:
        n = g.shape[0]
        zero = np.zeros((n, a))
        return Picked(zero, zero.astype(np.int64), zero.astype(np.int64), zero,
                      np.asarray(atoms.county, np.int64), parcels,
                      np.zeros(a, bool))  # fmt: skip
    ok = valid[lot, slot]
    gp = np.take_along_axis(g, slot[:, :, None], axis=2)[:, :, 0]
    units = np.asarray(atoms.units, dtype=np.float64)[lot, slot]
    cls = np.asarray(atoms.cls, dtype=np.int64)[lot, slot]
    return Picked(
        g=np.where(ok, gp, 0.0),
        cls=np.where(ok, cls, 0),
        slot=slot,
        w=np.where(ok, units * parcels[None, :], 0.0),
        county=np.asarray(atoms.county, dtype=np.int64),
        parcels=parcels,
        has=valid.any(axis=1),
    )


def _margins(atoms: Atoms, u: Draws, overrides: Overrides | None) -> Array:
    g = hazard.margins(atoms, u, overrides)
    return np.where(np.isnan(g), -np.inf, g)


def _rule(method: str) -> None:
    if method != DEFAULT_RULE:
        raise ValueError(
            f"refused: option_rule {method} is not fitted; only the registered "
            f"default {DEFAULT_RULE} has alpha and e0 (A2-M6; A2-e n/a)"
        )


def picked(
    atoms: Atoms, u: Draws, overrides: Overrides | None = None,
    method: str = DEFAULT_RULE,
) -> Picked:  # fmt: skip
    """Return the max-g pick per atom and draw (ties: the first slot, as
    b2p.methods.max_g)."""
    _rule(method)
    k = np.asarray(atoms.valid).shape[1]
    g = _margins(atoms, u, overrides) if k else np.zeros((u.n, atoms.size, 0))
    slot = g.argmax(axis=2) if k else np.zeros((u.n, atoms.size), np.int64)
    return _pick(atoms, g, slot)


def picked_at(
    atoms: Atoms, u: Draws, slot: Array, overrides: Overrides | None = None
) -> Picked:
    """Return the pick of a fixed slot per atom and draw (the capacity-bound channel:
    the base pick held, its units read from these atoms)."""
    k = np.asarray(atoms.valid).shape[1]
    g = _margins(atoms, u, overrides) if k else np.zeros((u.n, atoms.size, 0))
    return _pick(atoms, g, np.asarray(slot, dtype=np.int64))


def _cells(p: Picked, counties: int) -> Array:
    n = p.g.shape[0]
    c = len(hazard.CLASSES)
    idx = p.county[None, :] * c + p.cls
    return idx + (np.arange(n) * counties * c)[:, None]


def _sum(p: Picked, counties: int, values: Array) -> Array:
    n, c = p.g.shape[0], len(hazard.CLASSES)
    out = np.bincount(_cells(p, counties).ravel(), weights=values.ravel(),
                      minlength=n * counties * c)  # fmt: skip
    return out.reshape(n, counties, c)


def _alpha_at(p: Picked, alpha: Array) -> Array:
    n = p.g.shape[0]
    a = np.asarray(alpha, dtype=np.float64)[np.arange(n)[:, None], p.county[None, :],
                                            p.cls]  # fmt: skip
    return np.where(np.isnan(a), -np.inf, a)  # an unfit cell adds nothing


def _z(p: Picked, alpha: Array, beta: Array) -> Array:
    z = _alpha_at(p, alpha)
    z = z + np.asarray(beta, dtype=np.float64)[:, None] * p.g
    return z


def annual_units(
    p: Picked, alpha: Array, beta: Array, sd: float, nodes: int = SHOCK_NODES
) -> Array:
    """Return the expected annual units per draw, county and class, (n, counties,
    C): sum over atoms of w x E_shock[logistic(alpha + shock + beta g)] (D-1.3)."""
    x, wt = shock_nodes(sd, nodes)
    z = _z(p, alpha, beta)
    pm = np.zeros_like(z)
    for xk, wk in zip(x, wt, strict=True):  # the dense oracle: expit, as in WP1
        pm += wk * expit(z + xk)
    return _sum(p, np.asarray(alpha).shape[1], p.w * pm)


def five_year_units(
    p: Picked, alpha: Array, beta: Array, sd: float, nodes: int = SHOCK_NODES
) -> Array:
    """Return the expected five-year units per draw, county and class (D-1.1: units
    x (1 - (1 - P)^5), the shock held over the five years, FI-8)."""
    x, wt = shock_nodes(sd, nodes)
    z = _z(p, alpha, beta)
    pm = np.zeros_like(z)
    for xk, wk in zip(x, wt, strict=True):  # the dense oracle: expit, as in WP1
        pm += wk * five_year(expit(z + xk))[0]
    return _sum(p, np.asarray(alpha).shape[1], p.w * pm)


class AlphaFit(NamedTuple):
    """alpha (n, counties, C): -inf where the target is 0, NaN where it cannot be
    reproduced; unfit (counties, C): True where some draw has a target above 0 and
    at or above the units at stake (no computable option, or P would be 1);
    unconverged (counties, C): True where some draw's root did not meet FIT_RTOL
    nor collapse its bracket within _MAX_ITER iterations (its alpha is the last
    iterate and must not be used)."""

    alpha: Array
    unfit: Array
    iterations: int
    unconverged: Array


def _target(t: Any, n: int, counties_of: Array) -> tuple[Array, int]:
    t = np.asarray(t, dtype=np.float64)
    if t.ndim not in (2, 3) or t.shape[-1] != len(hazard.CLASSES):
        raise ValueError(
            f"target must be (counties, {len(hazard.CLASSES)}) or per draw"
        )
    counties = t.shape[-2]
    if counties_of.size and counties_of.max() >= counties:
        raise ValueError(f"atom counties must index the {counties} target counties")
    t = np.broadcast_to(t, (n, counties, len(hazard.CLASSES)))
    if not np.isfinite(t).all() or (t < 0).any():
        raise ValueError("the fit target must be finite and >= 0")
    return t, counties


def _newton(
    evaluate: Callable[[Array], tuple[Array, Array]],
    t: Array, live: Array, lo: Array, hi: Array, a: Array,
) -> tuple[Array, Array, int]:  # fmt: skip
    """The safeguarded Newton root of evaluate(a) = t on [lo, hi] per live cell;
    return (a, done, iterations). evaluate returns (f, df) per cell."""
    done = ~live
    it = 0
    while it < _MAX_ITER:
        it += 1
        fs, ds = evaluate(a)
        r = fs - t
        done |= live & (np.abs(r) <= FIT_RTOL * t)
        if done.all():
            break
        lo = np.where(live & (r < 0), a, lo)
        hi = np.where(live & (r > 0), a, hi)
        with np.errstate(divide="ignore", invalid="ignore"):
            step = a - r / ds
        inside = (step > lo) & (step < hi) & np.isfinite(step)
        nxt = np.where(inside, step, 0.5 * (lo + hi))
        flat = (hi - lo) <= 4.0 * np.finfo(float).eps * np.maximum(1.0, np.abs(a))
        done |= live & flat
        a = np.where(done, a, nxt)
    # Guarded tail (2026-12-08, Leon stage 2): on a staircase of large, widely spaced
    # atoms the Newton step can land just inside the bracket on alternate sides of the
    # root, so the bracket shrinks a little each step and the loop above ends
    # unconverged. Only the cells still open here continue, and a Newton step is taken
    # only when it is at most half the cell's previous step, else the bracket is
    # bisected (the rtsafe rule), which converges. A cell done above is never touched,
    # so every root found above, and every fitted file, stays bit-identical.
    dx_prev = hi - lo
    tail = 0
    while not done.all() and tail < _MAX_ITER:
        tail += 1
        it += 1
        fs, ds = evaluate(a)
        r = fs - t
        done |= live & (np.abs(r) <= FIT_RTOL * t)
        if done.all():
            break
        lo = np.where(live & (r < 0), a, lo)
        hi = np.where(live & (r > 0), a, hi)
        with np.errstate(divide="ignore", invalid="ignore"):
            dx = r / ds
        step = a - dx
        newton = ((step > lo) & (step < hi) & np.isfinite(step)
                  & (np.abs(dx) <= 0.5 * np.abs(dx_prev)))  # fmt: skip
        nxt = np.where(newton, step, 0.5 * (lo + hi))
        dx_prev = np.where(done, dx_prev, a - nxt)
        flat = (hi - lo) <= 4.0 * np.finfo(float).eps * np.maximum(1.0, np.abs(a))
        done |= live & flat
        a = np.where(done, a, nxt)
    return a, done, it


# The public name of the alpha root method: the ADU alpha of the 2.x run (V21 WP2,
# D-1.41, lead decision "ADU alpha": "the same root method as alpha") calls it.
newton_root = _newton


def _start(
    t: Array, w_at: Array, live: Array, m: Array, init: Array | None
) -> tuple[Array, Array, Array]:
    with np.errstate(divide="ignore"):
        mid = logit(np.where(live, t / np.where(live, w_at, 1.0), 0.5))
    lo = np.where(live, mid - m[:, None, None], 0.0)
    hi = np.where(live, mid + m[:, None, None], 0.0)
    a = np.where(live, mid, 0.0)
    if init is not None:  # a warm start inside the exact bracket
        i = np.asarray(init, dtype=np.float64)
        ok = live & np.isfinite(i) & (i > lo) & (i < hi)
        a = np.where(ok, i, a)
    return lo, hi, a


def fit_alpha(
    p: Picked, beta: Array, target: Array, sd: float, nodes: int = SHOCK_NODES,
    *, init: Array | None = None, solve: Array | None = None,
) -> AlphaFit:  # fmt: skip
    """Solve, per draw, county and class, mean over the shock of sum P x units =
    target for alpha (D-1.3), exactly: a bracketed safeguarded Newton root. The
    bracket is exact: every atom's z lies within M of alpha (M = max |beta g| +
    max |shock node|), so f(logit(T/W) - M) <= T <= f(logit(T/W) + M). init is a
    warm start (used where it lies inside the bracket); solve (n, counties, C)
    limits the root to those cells, the others keep init (WP2: the exact fallback
    per cell of the moment-histogram fit)."""
    n = p.g.shape[0]
    t, counties = _target(target, n, p.county)
    beta = np.asarray(beta, dtype=np.float64)
    w_at = _sum(p, counties, p.w)
    fit_ok = (t > 0) & (t < w_at)
    bad = (t > 0) & ~fit_ok
    live = fit_ok if solve is None else fit_ok & np.asarray(solve, dtype=bool)
    alpha = np.where(t > 0, np.nan, -np.inf)
    if init is not None:
        alpha = np.where(fit_ok, np.asarray(init, dtype=np.float64), alpha)
    x, wt = shock_nodes(sd, nodes)
    if not live.any():
        return AlphaFit(alpha, bad.any(axis=0), 0, np.zeros(bad.shape[1:], bool))
    reach = np.where(p.w > 0, np.abs(beta[:, None] * p.g), 0.0).max(axis=1)
    m = reach + np.abs(x).max() + 1.0
    lo, hi, a = _start(t, w_at, live, m, init)

    # Only the atoms of the cells being solved are read (V20 WP2: the exact
    # fallback of a few cells costs their atoms, not the whole set).
    flat = live.reshape(n, -1)[np.arange(n)[:, None], p.county[None, :] * len(
        hazard.CLASSES) + p.cls] & (p.w > 0)  # fmt: skip
    d_i, a_i = np.nonzero(flat)
    key = (d_i * counties * len(hazard.CLASSES) + p.county[a_i] * len(hazard.CLASSES)
           + p.cls[d_i, a_i])  # fmt: skip
    w_s, g_s = p.w[d_i, a_i], p.g[d_i, a_i]
    bg = beta[d_i] * g_s
    size = n * counties * len(hazard.CLASSES)

    def evaluate(a: Array) -> tuple[Array, Array]:
        z = a.reshape(-1)[key] + bg
        f = np.zeros_like(z)
        df = np.zeros_like(z)
        for xk, wk in zip(x, wt, strict=True):  # the dense oracle: as in WP1
            pk = expit(z + xk)
            f += wk * pk
            df += wk * pk * (1.0 - pk)
        fs = np.bincount(key, weights=w_s * f, minlength=size)
        ds = np.bincount(key, weights=w_s * df, minlength=size)
        return fs.reshape(t.shape), ds.reshape(t.shape)

    a, done, it = _newton(evaluate, t, live, lo, hi, a)
    alpha = np.where(live, a, alpha)
    return AlphaFit(alpha, bad.any(axis=0), it, (live & ~done).any(axis=0))


# --- ARCH-13: the moment-histogram fit (Session V20 WP2) ---------------------------
# Per draw, county and class the picked g values are binned on a uniform grid of
# HIST_BINS bins over the draw's g range; each bin keeps sum w, the weighted mean of g,
# d2 = sum w (g - mean)^2 and a3 = sum w |g - mean|^3 and its g range. Around the bin
# mean the first-order term vanishes, so f = sum over bins of W s(x) + 1/2 beta^2 d2
# s''(x), x = alpha + beta mean + shock node, with the exact remainder bound beta^3 a3
# / 6 x max |s'''| on the bin's range; |s'''| <= s' for the logistic (|1 - 6s + 6s^2| <=
# 1), and |F'''| <= K3 s' for the five-year transform F = 1 - (1 - s)^5. At beta = 0 the
# fit is exact. A cell whose bound exceeds HIST_RTOL x its target is fitted on its
# exact atoms; every fit is checked exactly on its first CHECK_DRAWS draws, and a bound
# that fails there sends the whole fit to the exact path. Bin count, HIST_RTOL and
# CHECK_DRAWS are speed and accuracy settings (ARCH-13 values, no published source).
HIST_BINS = 128
HIST_RTOL = 1e-6
CHECK_DRAWS = 64
# A cell over HIST_RTOL is refitted on finer bins before its exact atoms (V20 WP2
# speed setting): bin counts tried in order.
HIST_LEVELS = (128, 1024, 8192)
# Grid points of the beta_max search and the monotonicity grid are checked exactly on
# their first GRID_CHECK_DRAWS draws (speed setting, V20 WP2; every reported fit, the
# polished fits at e0 and at each root, is exact on every draw).
GRID_CHECK_DRAWS = 8
# The grid points of the beta_max search and the monotonicity grid keep a cell on the
# histogram up to this relative bound (V20 WP2 speed setting): a grid point is a
# search value, its error bound travels with it (Bounds.e_bound), and every point
# whose bound could change a decision is recomputed exactly; e0 and every root are
# exact.
GRID_RTOL = 1e-4
# Rounding allowance of the exact check: the bin sums and the atom sums add the same
# numbers in a different order (measured 2.8e-13 relative at beta 0 on 20,000 atoms).
SUM_RTOL = 1e-12
# 16 Gauss-Hermite shock nodes agree with 64 within this relative error of the
# five-year units at shock sd <= 1 (test_16_shock_nodes_match_64_nodes; V20 WP2
# measured 4.7e-16 at sd 0.2, 2.9e-15 at 0.5, 1.3e-8 at 1.0).
NODES_RTOL = 1e-7


def _k3() -> float:
    """max over s in [0, 1] of |d/ds [5 s (1 - s)^5 (1 - 6 s)]|: |F'''| <= K3 s'."""
    s = np.polynomial.Polynomial([0.0, 1.0])
    h = 5 * s * (1 - s) ** 5 * (1 - 6 * s)
    dh = h.deriv()
    roots = [complex(r) for r in dh.deriv().roots()]
    pts = [0.0, 1.0] + [
        r.real for r in roots if abs(r.imag) < 1e-12 and 0.0 <= r.real <= 1.0
    ]
    return float(max(abs(dh(v)) for v in pts)) * (1.0 + 1e-9)


K3 = _k3()


class Moments(NamedTuple):
    """The nonzero bins of a pick: key (flat draw x cell x bin), draw, cell (county
    x C + class), w, mean, d2, a3, lo and hi (the g range of the bin's atoms)."""

    key: Array
    draw: Array
    cell: Array
    w: Array
    mean: Array
    d2: Array
    a3: Array
    lo: Array
    hi: Array
    n: int
    counties: int


def subset(m: Moments, cells: Array) -> Moments:
    """The bins of m whose (draw, county, class) cell is True in cells (n,
    counties, C): a finer level is evaluated only where a coarser one failed."""
    keep = np.asarray(cells, dtype=bool).reshape(m.n, -1)[m.draw, m.cell]
    return Moments(m.key[keep], m.draw[keep], m.cell[keep], m.w[keep], m.mean[keep],
                   m.d2[keep], m.a3[keep], m.lo[keep], m.hi[keep], m.n,
                   m.counties)  # fmt: skip


def bin_of(p: Picked, counties: int, bins: int = HIST_BINS) -> Array:
    """The flat bin key of every atom and draw (n, A); -1 where w = 0."""
    n = p.g.shape[0]
    c = len(hazard.CLASSES)
    use = p.w > 0
    gm = np.where(use, p.g, np.inf).min(axis=1)
    gx = np.where(use, p.g, -np.inf).max(axis=1)
    gm = np.where(np.isfinite(gm), gm, 0.0)
    width = np.where(gx > gm, (gx - gm) / bins, 1.0)
    b = np.floor((p.g - gm[:, None]) / width[:, None])
    b = np.clip(np.where(use, b, 0), 0, bins - 1).astype(np.int64)
    cell = p.county[None, :] * c + p.cls
    key = (np.arange(n)[:, None] * (counties * c) + cell) * bins + b
    return np.where(use, key, -1)


def moments(p: Picked, counties: int, bins: int = HIST_BINS) -> Moments:
    """The bin moments of a pick (computed once; they do not depend on alpha or
    beta)."""
    c = len(hazard.CLASSES)
    key = bin_of(p, counties, bins)
    use = key >= 0
    k, w, g = key[use], p.w[use], p.g[use]
    uk, inv = np.unique(k, return_inverse=True)
    sw = np.bincount(inv, weights=w)
    mean = np.bincount(inv, weights=w * g) / sw
    dev = g - mean[inv]
    d2 = np.bincount(inv, weights=w * dev * dev)
    a3 = np.bincount(inv, weights=w * np.abs(dev) ** 3)
    lo = np.full(uk.size, np.inf)
    hi = np.full(uk.size, -np.inf)
    np.minimum.at(lo, inv, g)
    np.maximum.at(hi, inv, g)
    cells = counties * c
    draw = uk // (cells * bins)
    cell = (uk // bins) % cells
    return Moments(uk, draw, cell, sw, mean, d2, a3, lo, hi, p.g.shape[0], counties)


def _msum(m: Moments, values: Array) -> Array:
    c = len(hazard.CLASSES)
    idx = m.draw * (m.counties * c) + m.cell
    out = np.bincount(idx, weights=values, minlength=m.n * m.counties * c)
    return out.reshape(m.n, m.counties, c)


def _malpha(m: Moments, alpha: Array) -> Array:
    a = np.asarray(alpha, dtype=np.float64).reshape(m.n, -1)[m.draw, m.cell]
    return np.where(np.isnan(a), -np.inf, a)


def _logistic_nodes(base: Array, x: Array) -> Any:
    """Yield logistic(base + x_k) per node with one exp per element: 1 / (1 + e^-base
    x e^-x_k) (V20 WP2 speed; the same function as expit, to rounding)."""
    with np.errstate(over="ignore"):
        e = np.exp(-base)
    for xk in x:
        with np.errstate(over="ignore"):
            yield 1.0 / (1.0 + e * math.exp(-float(xk)))


def _peak(xlo: Array, xhi: Array) -> Array:
    """max of s' = s (1 - s) on [xlo, xhi]: at the point nearest 0."""
    s: Array = expit(np.clip(0.0, xlo, xhi))
    return s * (1.0 - s)


class HistFit(NamedTuple):
    """alpha as AlphaFit; bound (n, counties, C) the exact remainder bound of the
    fitted annual units; unconverged as AlphaFit."""

    alpha: Array
    bound: Array
    unfit: Array
    iterations: int
    unconverged: Array


def fit_alpha_hist(
    m: Moments, beta: Array, target: Array, sd: float, nodes: int = SHOCK_NODES,
    *, init: Array | None = None,
) -> HistFit:  # fmt: skip
    """The ARCH-13 alpha fit on bin moments (second order) with its error bound."""
    n = m.n
    t, counties = _target(target, n, np.zeros(0, np.int64))
    if counties != m.counties:
        raise ValueError("the target and the moments name different counties")
    beta = np.asarray(beta, dtype=np.float64)
    if (beta < 0).any() or not np.isfinite(beta).all():
        raise ValueError("refused: beta must be finite and >= 0 (D-1.39)")
    bb = beta[m.draw]
    w_at = _msum(m, m.w)
    fit_ok = (t > 0) & (t < w_at)
    bad = (t > 0) & ~fit_ok
    alpha = np.where(t > 0, np.nan, -np.inf)
    zero = np.zeros_like(t)
    x, wt = shock_nodes(sd, nodes)
    if not fit_ok.any():
        return HistFit(alpha, zero, bad.any(axis=0), 0, np.zeros(bad.shape[1:], bool))
    span = np.maximum(np.abs(m.lo), np.abs(m.hi)) * bb
    reach = np.zeros(n)
    np.maximum.at(reach, m.draw, span)
    lo, hi, a = _start(t, w_at, fit_ok, reach + np.abs(x).max() + 1.0, init)
    half = 0.5 * bb * bb * m.d2
    mean = bb * m.mean

    def evaluate(a: Array) -> tuple[Array, Array]:
        base = _malpha(m, a) + mean
        f = np.zeros_like(base)
        df = np.zeros_like(base)
        for s, wk in zip(_logistic_nodes(base, x), wt, strict=True):
            s1 = s * (1.0 - s)
            s2 = s1 * (1.0 - 2.0 * s)
            s3 = s1 * (1.0 - 6.0 * s * (1.0 - s))
            f += wk * (m.w * s + half * s2)
            df += wk * (m.w * s1 + half * s3)
        return _msum(m, f), _msum(m, df)

    a, done, it = _newton(evaluate, t, fit_ok, lo, hi, a)
    alpha = np.where(fit_ok, a, alpha)
    return HistFit(alpha, _hist_bound(m, alpha, beta, x, wt, 1.0), bad.any(axis=0),
                   it, (fit_ok & ~done).any(axis=0))  # fmt: skip


def _hist_bound(m: Moments, alpha: Array, beta: Array, x: Array, wt: Array,
                k: float) -> Array:  # fmt: skip
    bb = beta[m.draw]
    am = _malpha(m, alpha)
    rem = bb**3 * m.a3 / 6.0 * k
    # one peak over the union of the node intervals: an upper bound of the node
    # mean of the peaks (weights sum to 1), 16 times cheaper (V20 WP2)
    out = _peak(am + bb * m.lo + x.min(), am + bb * m.hi + x.max())
    with np.errstate(invalid="ignore"):
        b = np.where(rem > 0, rem * out, 0.0)
    return _msum(m, b)


def annual_units_hist(
    m: Moments, alpha: Array, beta: Array, sd: float, nodes: int = SHOCK_NODES
) -> tuple[Array, Array]:
    """Annual units (the fit sum) per draw, county and class on bin moments, and
    their exact remainder bound."""
    x, wt = shock_nodes(sd, nodes)
    beta = np.asarray(beta, dtype=np.float64)
    bb = beta[m.draw]
    base = _malpha(m, alpha) + bb * m.mean
    half = 0.5 * bb * bb * m.d2
    f = np.zeros_like(base)
    for s, wk in zip(_logistic_nodes(base, x), wt, strict=True):
        f += wk * (m.w * s + half * (s * (1.0 - s)) * (1.0 - 2.0 * s))
    return _msum(m, f), _hist_bound(m, alpha, beta, x, wt, 1.0)


def five_year_units_hist(
    m: Moments, alpha: Array, beta: Array, sd: float, nodes: int = SHOCK_NODES
) -> tuple[Array, Array]:
    """Five-year units per draw, county and class on bin moments, and their exact
    remainder bound (K3 s' on the bin range)."""
    x, wt = shock_nodes(sd, nodes)
    beta = np.asarray(beta, dtype=np.float64)
    bb = beta[m.draw]
    base = _malpha(m, alpha) + bb * m.mean
    half = 0.5 * bb * bb * m.d2
    f = np.zeros_like(base)
    for s, wk in zip(_logistic_nodes(base, x), wt, strict=True):
        five, q5 = five_year(s)
        f += wk * (m.w * five + half * 5.0 * s * q5 * (1.0 - 6.0 * s))
    return _msum(m, f), _hist_bound(m, alpha, beta, x, wt, K3)


class FastFit(NamedTuple):
    """The ARCH-13 fit: fit as AlphaFit; bound (n, counties, C) of each cell kept on
    the histogram (0 where exact); exact_cells the cells fitted on exact atoms;
    check_failed True when the exact check of the first checked_draws draws found
    a bound that did not hold (then every cell is exact)."""

    fit: AlphaFit
    bound: Array
    exact_cells: int
    check_failed: bool
    checked_draws: int


def _rows(p: Picked, k: int) -> Picked:
    return Picked(p.g[:k], p.cls[:k], p.slot[:k], p.w[:k], p.county, p.parcels, p.has)


def fit_alpha_fast(
    p: Picked, m: "Moments | Sequence[Moments]", beta: Array, target: Array,
    sd: float, nodes: int = SHOCK_NODES, *, polish: bool = True,
    tol: float = HIST_RTOL, init: Array | None = None,
    check_draws: int = CHECK_DRAWS,
) -> FastFit:  # fmt: skip
    """The ARCH-13 fit. The histogram root first; polish True then solves every cell
    exactly from it (a warm start: the same root as fit_alpha, at FIT_RTOL, in a few
    exact passes). polish False keeps the histogram where the bound is within tol x
    target, refits the other cells on the next (finer) moments of m, then on exact
    atoms, and checks the first check_draws draws exactly; a failed check refits
    every cell exactly."""
    n = p.g.shape[0]
    beta = np.asarray(beta, dtype=np.float64)
    t, _ = _target(target, n, p.county)
    levels: Sequence[Moments] = [m] if isinstance(m, Moments) else m
    h = fit_alpha_hist(levels[0], beta, t, sd, nodes, init=init)
    live = (t > 0) & np.isfinite(h.alpha)
    alpha, bound = h.alpha, h.bound
    over = live & ((bound > tol * t) | h.unconverged[None])
    for i in range(1, len(levels)):
        if not over.any():
            break
        g = fit_alpha_hist(subset(levels[i], over), beta, np.where(over, t, 0.0), sd,
                           nodes, init=alpha)  # fmt: skip
        alpha = np.where(over, g.alpha, alpha)
        bound = np.where(over, g.bound, bound)
        over = over & ((g.bound > tol * t) | g.unconverged[None])
    if polish:
        f = fit_alpha(p, beta, t, sd, nodes, init=alpha)
        return FastFit(f, np.zeros_like(t), int(live.sum()), False, 0)
    unconv = np.zeros(t.shape[1:], bool)
    if over.any():
        ex = fit_alpha(p, beta, t, sd, nodes, init=alpha, solve=over)
        alpha, unconv = ex.alpha, ex.unconverged
    k = min(n, check_draws)
    got = annual_units(_rows(p, k), alpha[:k], beta[:k], sd, nodes)
    tk = t[:k]
    allowed = np.where(over[:k], 0.0, bound[:k] * (1 + 1e-9)) + SUM_RTOL * tk
    failed = bool((live[:k] & (np.abs(got - tk) > allowed)).any())
    bound = np.where(over, 0.0, bound)
    if failed:
        ex = fit_alpha(p, beta, t, sd, nodes, init=alpha)
        alpha, unconv, bound = ex.alpha, ex.unconverged, np.zeros_like(t)
        over = live
    fit = AlphaFit(alpha, h.unfit, h.iterations, unconv)
    return FastFit(fit, bound, int(over.sum()), failed, k)


def _check_pair(base: Atoms, plus: Atoms) -> None:
    same = (
        base.size == plus.size
        and np.array_equal(np.asarray(base.county), np.asarray(plus.county))
        and np.array_equal(np.asarray(base.parcels), np.asarray(plus.parcels))
        and np.asarray(base.valid).shape == np.asarray(plus.valid).shape
    )
    if not same:
        raise ValueError(
            "the base and +10% capacity atoms must be the same atoms (same order, "
            "county, parcels and option slots)"
        )


def _ratio(u1: float, u0: float, numerator: Numerator, h0: float | None,
           change: float) -> float:  # fmt: skip
    if not u1 > 0 and numerator == "flow":
        raise ValueError(
            "refused: every unit vanishes at +10% capacity (five-year units 0), so "
            "the flow elasticity ln(units) has no value"
        )
    if numerator == "stock" and h0 is not None:
        return math.log((h0 + u1) / (h0 + u0)) / math.log1p(change)
    return math.log(u1 / u0) / math.log1p(change)


def _numerator(numerator: str, h0: float | None) -> None:
    if numerator not in ("flow", "stock"):
        raise ValueError(f"numerator must be flow or stock: {numerator}")
    if numerator == "stock" and (h0 is None or not (math.isfinite(h0) and h0 > 0)):
        raise ValueError("a stock numerator needs h0, the fit-year housing stock > 0")


@dataclass(frozen=True)
class _Pair:
    """The picks of the base and +10% atoms and their bin moments, computed once
    (they do not depend on alpha or beta), the fit inputs and a warm-start cache of
    fitted alphas by beta (WP2)."""

    base: Picked
    plus: Picked
    same: Picked
    target: Array
    sd: float
    nodes: int
    numerator: Numerator
    h0: float | None
    change: float
    counties: int
    mom_base: Moments
    mom_plus: Moments
    cache: dict[float, Array] = field(default_factory=dict)
    levels: dict[tuple[str, int], Moments] = field(default_factory=dict)
    # True: every exact fit is the plain WP1 dense fit_alpha (no warm start), the
    # oracle the fast path is checked against (elasticity, floor, bounds(fast=False))
    dense: bool = False

    def finer(self, which: str = "base") -> "_Levels":
        """The moments of the base or +10% pick at every HIST_LEVELS bin count,
        each built on first use and kept."""
        return _Levels(self, which)

    def units_hist(
        self, which: str, a: Array, b: Array, tol: float = HIST_RTOL
    ) -> tuple[Array, Array]:
        """Five-year units on moments, each cell on the coarsest level whose bound
        is within HIST_RTOL of its units (else the finest level's value)."""
        levels = self.finer(which)
        u, err = five_year_units_hist(levels[0], a, b, self.sd, self.nodes)
        for i in range(1, len(levels)):
            over = err > tol * np.abs(u)
            if not over.any():
                break
            u2, e2 = five_year_units_hist(subset(levels[i], over), a, b, self.sd,
                                          self.nodes)  # fmt: skip
            u, err = np.where(over, u2, u), np.where(over, e2, err)
        return u, err

    def _init(self, beta: float) -> Array | None:
        """No warm start across calls (WP2 fix 2): every fit starts from its own
        histogram root, so the same beta gives the same bytes whatever was computed
        before (A2-M7 check 5); the cache only records fitted alphas."""
        return None

    def _b(self, beta: float) -> Array:
        if not (math.isfinite(beta) and beta >= 0.0):
            raise ValueError(f"beta must be finite and >= 0 (D-1.39): {beta}")
        return np.full(self.base.g.shape[0], float(beta))

    def fitted(self, beta: float) -> AlphaFit:
        """The exact alpha at beta (histogram warm start, exact polish)."""
        b = self._b(beta)
        if self.dense:
            f = fit_alpha(self.base, b, self.target, self.sd, self.nodes)
        else:
            f = fit_alpha_fast(self.base, self.finer(), b, self.target, self.sd,
                               self.nodes, init=self._init(beta)).fit  # fmt: skip
        if f.unconverged.any():
            cells = _cells_named(f.unconverged)
            raise ValueError(
                f"refused: the alpha fit did not converge at beta {beta} in cells "
                f"{cells} (county, class); no elasticity is computed from it"
            )
        self.cache[float(beta)] = f.alpha
        return f

    def units(
        self, beta: float, same: bool = True
    ) -> tuple[Array, Array, Array | None, AlphaFit]:
        b = self._b(beta)
        f = self.fitted(beta)
        u0 = five_year_units(self.base, f.alpha, b, self.sd, self.nodes)
        u1 = five_year_units(self.plus, f.alpha, b, self.sd, self.nodes)
        us = (
            five_year_units(self.same, f.alpha, b, self.sd, self.nodes)
            if same
            else None
        )
        return u0, u1, us, f

    def _e(self, u1: float, u0: float) -> float:
        return _ratio(u1, u0, self.numerator, self.h0, self.change)

    def e(self, beta: float) -> float:
        """The exact e(beta)."""
        u0, u1, _, _ = self.units(beta, same=False)
        return self._e(float(u1.sum(axis=(1, 2)).mean()),
                       float(u0.sum(axis=(1, 2)).mean()))  # fmt: skip

    def e_hist(
        self, beta: float, tol: float = GRID_RTOL, init: Array | None = None
    ) -> tuple[float, float]:
        """e(beta) on the bin moments and a first-order bound of its error: the
        relative unit bounds of today and +10% plus twice the largest relative fit
        bound, over ln(1 + change) (design choice, `estimate`). init is an explicit
        warm start (bounds passes the previous grid point's alpha, in grid order,
        so the same inputs give the same bytes)."""
        b = self._b(beta)
        ff = fit_alpha_fast(self.base, self.finer(), b, self.target, self.sd,
                            self.nodes, polish=False,
                            init=self._init(beta) if init is None else init,
                            check_draws=GRID_CHECK_DRAWS, tol=tol)  # fmt: skip
        if ff.fit.unconverged.any():
            return self.e(beta), 0.0
        a = ff.fit.alpha
        self.cache[float(beta)] = a
        u0, b0 = self.units_hist("base", a, b, tol)
        u1, b1 = self.units_hist("plus", a, b, tol)
        t0 = float(u0.sum(axis=(1, 2)).mean())
        t1 = float(u1.sum(axis=(1, 2)).mean())
        t = np.broadcast_to(self.target, ff.bound.shape)
        with np.errstate(divide="ignore", invalid="ignore"):
            rel = np.where(t > 0, ff.bound / t, 0.0)
        unit_rel = float(b0.sum(axis=(1, 2)).mean()) / t0
        unit_rel += float(b1.sum(axis=(1, 2)).mean()) / t1
        err = (unit_rel + 2.0 * float(rel.max(initial=0.0))) / math.log1p(self.change)
        return self._e(t1, t0), err


class _Levels(Sequence[Moments]):
    """A lazy list of the moments of one pick at the HIST_LEVELS bin counts."""

    def __init__(self, pair: _Pair, which: str) -> None:
        self.pair, self.which = pair, which

    def __len__(self) -> int:
        return len(HIST_LEVELS)

    def __getitem__(self, i: Any) -> Any:
        if not isinstance(i, int):
            raise TypeError("levels are read one at a time")
        pr = self.pair
        if i == 0:
            return pr.mom_base if self.which == "base" else pr.mom_plus
        bins = HIST_LEVELS[i]
        key = (self.which, bins)
        if key not in pr.levels:
            pick = pr.base if self.which == "base" else pr.plus
            pr.levels[key] = moments(pick, pr.counties, bins)
        return pr.levels[key]


def _pair(
    base: Atoms, plus: Atoms, u: Draws, target: Array, sd: float, *,
    numerator: str = "flow", h0: float | None = None, change: float = CHANGE,
    nodes: int = SHOCK_NODES, overrides: Overrides | None = None,
    method: str = DEFAULT_RULE, dense: bool = False,
) -> _Pair:  # fmt: skip
    _rule(method)
    _check_pair(base, plus)
    _numerator(numerator, h0)
    if not (math.isfinite(change) and change > 0):
        raise ValueError(f"the capacity change must be > 0: {change}")
    pb = picked(base, u, overrides)
    if not pb.has.any():
        raise ValueError(
            "refused: no atom has a computable option (every slot is missing_inputs), "
            "so alpha cannot be fitted and e0 cannot be measured"
        )
    pp = picked(plus, u, overrides)
    same = picked_at(plus, u, pb.slot, overrides)
    t = np.asarray(target, dtype=np.float64)
    k = t.shape[-2]
    return _Pair(pb, pp, same, t, sd, nodes, numerator,  # type: ignore[arg-type]
                 h0, change, k, moments(pb, k), moments(pp, k),
                 dense=dense)  # fmt: skip


def elasticity(
    base: Atoms, plus: Atoms, u: Draws, target: Array, sd: float, beta: float,
    **kw: Any,
) -> float:  # fmt: skip
    """Return the simulated elasticity e(beta) (D-1.4): alpha refitted at beta on the
    base atoms so today reproduces the target in every draw, then d ln(five-year
    units) / d ln(capacity) over the +10% change, units summed over counties and
    classes and averaged over draws (design choice, `estimate`). A stock numerator
    reads ln(h0 + units)."""
    return _pair(base, plus, u, target, sd, dense=True, **kw).e(beta)


@dataclass(frozen=True)
class Floor:
    """e0 (D-1.39 a): the elasticity at beta = 0 with alpha refitted at 0, split
    into the capacity-bound channel (the base pick held, its units at +10%) and the
    option-switch channel (the rest; the order of the split is a design choice,
    `estimate`). by_class is the flow elasticity per BPS class (NaN where a class
    has no units today, -inf where a class with units today has none at +10%:
    CLASS_EMPTIED, its name listed in emptied; the total e0 is unaffected, since it
    sums all classes); u0 and u1 the draw-mean five-year units; unfit the (county,
    class) cells the fit cannot reproduce."""

    e0: float
    capacity_bound: float
    option_switch: float
    by_class: dict[str, float]
    u0: float
    u1: float
    method: str
    numerator: str
    change: float
    shock_sd: float
    unfit: list[tuple[int, str]]
    emptied: list[str]


def _cells_named(mask: Array) -> list[tuple[int, str]]:
    return [(int(c), hazard.CLASSES[k]) for c, k in zip(*np.nonzero(mask), strict=True)]


def _floor_of(pr: _Pair) -> Floor:
    u0, u1, us, f = pr.units(0.0)
    t0 = float(u0.sum(axis=(1, 2)).mean())
    t1 = float(u1.sum(axis=(1, 2)).mean())
    ts = float(us.sum(axis=(1, 2)).mean()) if us is not None else math.nan
    if not t0 > 0:
        raise ValueError("refused: today has no units, so no elasticity exists")
    e0 = _ratio(t1, t0, pr.numerator, pr.h0, pr.change)
    cap = _ratio(ts, t0, pr.numerator, pr.h0, pr.change)
    c0 = u0.sum(axis=1).mean(axis=0)
    c1 = u1.sum(axis=1).mean(axis=0)
    by: dict[str, float] = {}
    emptied: list[str] = []
    for i, name in enumerate(hazard.CLASSES):
        if not c0[i] > 0:
            by[name] = math.nan  # no units today: no class elasticity
        elif not c1[i] > 0:
            by[name] = -math.inf  # the class empties at +10% (CLASS_EMPTIED)
            emptied.append(name)
        else:
            by[name] = math.log(c1[i] / c0[i]) / math.log1p(pr.change)
    return Floor(e0, cap, e0 - cap, by, t0, t1, DEFAULT_RULE, pr.numerator,
                 pr.change, pr.sd, _cells_named(f.unfit), emptied)  # fmt: skip


def floor(
    base: Atoms, plus: Atoms, u: Draws, target: Array, sd: float, **kw: Any
) -> Floor:
    """Return the mechanical floor e0 and its channels (D-1.39 a)."""
    return _floor_of(_pair(base, plus, u, target, sd, dense=True, **kw))


def beta_cap(atoms: Atoms, u: Draws, overrides: Overrides | None = None) -> float:
    """Return beta_cap = 10 / sd(g) (D-1.39 b): the parcel-weighted standard deviation
    of the picked g over atoms with a valid option, draws pooled (design choice,
    `estimate`)."""
    return _cap_of(picked(atoms, u, overrides))


def _cap_of(p: Picked) -> float:
    ok = p.w > 0
    if not ok.any():
        raise ValueError("refused: no atom has a computable option for sd(g)")
    w = np.broadcast_to(p.parcels, ok.shape)[ok]
    g = p.g[ok]
    mean = np.average(g, weights=w)
    sd = math.sqrt(float(np.average((g - mean) ** 2, weights=w)))
    # an sd at the rounding of g (a constant g read through floating point) is 0
    if not sd > SD_ROUNDING * max(1.0, float(np.abs(g).max())):
        raise ValueError("refused: sd(g) is 0, so beta_cap = 10 / sd(g) is undefined")
    return BETA_CAP_LOGODDS / sd


def grid(beta_hi: float, points: int = GRID_POINTS) -> Array:
    """The 33-point grid on [0, beta_hi] (D-1.39 c, FI-25)."""
    return np.linspace(0.0, float(beta_hi), points)


@dataclass(frozen=True)
class Bounds:
    """beta's search result (D-1.39 b, c). search_grid / search_e: the 33-point grid
    on [0, beta_cap] and e there; grid / e_grid: the 33-point grid on [0, beta_max]
    (published when e is not monotone); reached: some search beta reached 2 x the
    sweep top; e_max: the largest e seen; e_of: the exact e(beta) (None for a
    planted grid, then the root is read by linear interpolation)."""

    search_grid: Array
    search_e: Array
    grid: Array
    e_grid: Array
    e0: float
    beta_cap: float
    beta_max: float
    e_max: float
    reached: bool
    monotone: bool
    e_of: Callable[[float], float] | None = None
    note: str | None = None
    e_bound: float = 0.0
    e_fast: Callable[[float], float] | None = None
    search_bound: Array | None = None
    grid_bound: Array | None = None
    # WP2 fix 2: e_of is the dense oracle e (every decision reads it); e_polish the
    # faster exact e (histogram-started exact fit) the fast root polish iterates on,
    # within about 1e-14 of e_of; e0_bound the tie band of the fast e0.
    e_polish: Callable[[float], float] | None = None
    e0_bound: float = 0.0

    @classmethod
    def planted(cls, gr: Array, e: Array, *, e0: float, beta_cap: float,
                e_max: float) -> "Bounds":  # fmt: skip
        """A grid with given e values, for tests of the root rule."""
        e = np.asarray(e, dtype=np.float64)
        return cls(gr, e, gr, e, e0, beta_cap, float(gr[-1]), e_max, False,
                   bool((np.diff(e) >= 0).all()))  # fmt: skip


def bounds(
    base: Atoms, plus: Atoms, u: Draws, target: Array, sd: float,
    sweep_top: float | None, *, fast: bool = True, **kw: Any,
) -> Bounds:  # fmt: skip
    """Return beta_cap, beta_max and the grids (D-1.39 b, c). sweep_top None skips
    the beta_max search (beta_max = beta_cap). fast (WP2, ARCH-13) reads the grids on
    the bin moments with their error bound e_bound, and recomputes exactly every grid
    point whose bound could change a decision (the beta_max hit, a monotonicity
    step); e0 is always exact. fast False evaluates every point exactly."""
    pr = _pair(base, plus, u, target, sd, dense=not fast, **kw)
    oracle = pr if not fast else dataclasses.replace(pr, dense=True, cache={})
    cap = _cap_of(pr.base)
    # at beta = 0 the moments carry no approximation (every atom of a cell has the
    # same z), so the fast e0 equals the exact one up to summation order
    e0 = pr.e_hist(0.0)[0] if fast else pr.e(0.0)

    def at(points: Array) -> tuple[Array, Array]:
        if not fast:
            return np.array([pr.e(float(b)) for b in points]), np.zeros(points.size)
        vals, errs = [], []
        prev: Array | None = None
        for b in points:
            v, w = pr.e_hist(float(b), init=prev)
            prev = pr.cache.get(float(b))
            vals.append(v)
            errs.append(w)
        return np.array(vals), np.array(errs)

    def exact(points: Array, e: Array, err: Array, sel: Array) -> None:
        for i in np.flatnonzero(sel & (err > 0)):
            e[i], err[i] = oracle.e(float(points[i])), 0.0

    sg = grid(cap)
    se, sb = at(sg)
    reached = False
    beta_max = cap
    note = None
    if sweep_top is not None:
        if not math.isfinite(sweep_top):
            raise ValueError(f"the sweep top must be finite: {sweep_top}")
        target_e = BETA_MAX_FACTOR * sweep_top
        exact(sg, se, sb, np.abs(se - target_e) <= sb)
        hit = np.flatnonzero(se >= target_e)
        if hit.size:
            reached = True
            beta_max = float(sg[max(int(hit[0]), 1)])  # never a zero-width grid
            if hit[0] == 0:
                note = BETA_MAX_AT_E0
    if beta_max == cap:
        gr, eg, gb = sg, se, sb
    else:
        gr = grid(beta_max)
        eg, gb = at(gr)
    step = np.diff(eg)
    unsure = np.zeros(eg.size, bool)
    near = np.abs(step) <= gb[:-1] + gb[1:]
    unsure[:-1] |= near
    unsure[1:] |= near
    exact(gr, eg, gb, unsure)
    e_max = float(max(se.max(), eg.max()))
    err = float(max(sb.max(initial=0.0), gb.max(initial=0.0)))
    return Bounds(sg, se, gr, eg, e0, cap, beta_max, e_max, reached,
                  bool((np.diff(eg) >= 0).all()), oracle.e, note, err,
                  (lambda b: pr.e_hist(b, HIST_RTOL)[0]) if fast else None,
                  sb if fast else None, gb if fast else None,
                  pr.e if fast else None,
                  SUM_RTOL * max(1.0, abs(e0)) if fast else 0.0)  # fmt: skip


class Pick(NamedTuple):
    """One sweep value e mapped to beta, with the floor or ceiling label or None."""

    e: float
    beta: float
    label: str | None


def _make_exact(b: Bounds, j: int) -> None:
    """Replace grid point j's histogram e by the exact e (cached in place)."""
    if b.grid_bound is not None and b.grid_bound[j] > 0 and b.e_of is not None:
        b.e_grid[j] = b.e_of(float(b.grid[j]))
        b.grid_bound[j] = 0.0


def _crossing(b: Bounds, e: float) -> int | None:
    """The first grid index whose exact e is at or above e (the dense rule, D-1.39
    c), or None. With histogram values (WP2) a point is skipped only when it is
    certainly below (e_hist + bound < e) and computed exactly when uncertain, so the
    index equals the dense one."""
    gb = b.grid_bound
    for j in range(b.grid.size):
        if gb is None or gb[j] == 0:
            if b.e_grid[j] >= e:
                return j
            continue
        if b.e_grid[j] + gb[j] < e:
            continue
        if b.e_grid[j] - gb[j] < e:  # uncertain: the exact e decides
            _make_exact(b, j)
            if b.e_grid[j] < e:
                continue
        return j
    return None


def _exact_max(b: Bounds) -> float:
    """e_max as the dense path has it: the exact max over both grids. With
    histogram values only the points that could be the max are computed exactly."""
    if b.e_fast is None or b.e_of is None:
        return b.e_max
    e_of = b.e_of
    vals = []
    for grid_, e_, bd in ((b.search_grid, b.search_e, b.search_bound),
                          (b.grid, b.e_grid, b.grid_bound)):  # fmt: skip
        bd = np.zeros(e_.size) if bd is None else bd
        floor_ = float((e_ - bd).max())
        for j in np.flatnonzero(e_ + bd >= floor_):
            if bd[j] > 0:
                e_[j], bd[j] = e_of(float(grid_[j])), 0.0
            vals.append(float(e_[j]))
    return max(vals)


def _root(b: Bounds, e: float, i: int) -> float:
    """The root on [grid[i - 1], grid[i]], i the first crossing (exact e there is
    at or above e, exact e at i - 1 below it)."""
    if i == 0:
        return 0.0
    lo, hi = float(b.grid[i - 1]), float(b.grid[i])
    elo, ehi = float(b.e_grid[i - 1]), float(b.e_grid[i])
    exact_hi = b.grid_bound is None or b.grid_bound[i] == 0
    if ehi == e and exact_hi:
        return hi
    if b.e_of is None:
        return lo + (hi - lo) * (e - elo) / (ehi - elo)
    e_of = b.e_of
    tol = dict(xtol=1e-15, rtol=4 * np.finfo(float).eps, maxiter=200)
    if b.e_fast is None:
        return float(brentq(lambda x: e_of(x) - e, lo, hi, **tol))
    # WP2 fix 1: a safeguarded Newton on the exact e from the histogram root, with
    # the histogram slope; the bracket [lo, hi] is kept by the sign of the exact
    # residual, and the steps stop on beta (|step| <= 4 eps max(1, |beta|)), the
    # precision of the dense brentq.
    e_fast = b.e_fast
    flo, fhi = e_fast(lo) - e, e_fast(hi) - e
    x = (float(brentq(lambda v: e_fast(v) - e, lo, hi, **tol)) if flo * fhi < 0
         else lo + (hi - lo) * (e - elo) / (ehi - elo))  # fmt: skip
    x = min(max(x, lo), hi)
    h = max(1e-6 * (hi - lo), 1e-9)
    eps = 4 * np.finfo(float).eps
    floor_e = 4.0 * float(np.spacing(abs(e)))  # the noise floor of the exact e
    e_iter = b.e_polish if b.e_polish is not None else e_of
    for _ in range(100):
        r = e_iter(x) - e
        if abs(r) <= floor_e:
            return x
        if r < 0:
            lo = x
        else:
            hi = x
        a, c = max(float(b.grid[i - 1]), x - h), min(float(b.grid[i]), x + h)
        slope = (e_fast(c) - e_fast(a)) / (c - a)
        nxt = x - r / slope if slope > 0 else math.nan
        if not (lo < nxt < hi):
            nxt = 0.5 * (lo + hi)
        if abs(nxt - x) <= eps * max(1.0, abs(x)) or hi - lo <= eps * max(1.0, hi):
            return nxt
        x = nxt
    return x


def solve(b: Bounds, values: Sequence[float]) -> list[Pick]:
    """Map each study elasticity to beta (D-1.4 root find, D-1.39 b, d): below e0
    beta = 0 with the floor label; above the largest e on the grid beta = beta_max
    (beta_cap when the target was not reached) with the ceiling label; else the
    smallest root on [0, beta_max]. beta is never negative. Every decision reads
    the exact e (WP2 fix 1: histogram values only where they cannot change it).
    b is not changed (refine returns the Bounds with the exact values found)."""
    return refine(b, values)[0]


def refine(b: Bounds, values: Sequence[float]) -> tuple[list[Pick], Bounds]:
    """solve, and a new Bounds whose grid points computed exactly on the way carry
    their exact e (bound 0); the input Bounds is left as it was."""

    def cp(a: Array | None) -> Array | None:
        return None if a is None else np.array(a, copy=True)

    b = dataclasses.replace(
        b, search_e=np.array(b.search_e, copy=True),
        e_grid=np.array(b.e_grid, copy=True),
        search_bound=cp(b.search_bound), grid_bound=cp(b.grid_bound),
    )  # fmt: skip
    out = []
    for raw in values:
        e = float(raw)
        if not math.isfinite(e):
            raise ValueError(f"a sweep value must be finite: {e}")
        if b.e0_bound > 0 and abs(e - b.e0) <= b.e0_bound and b.e_of is not None:
            b = dataclasses.replace(b, e0=b.e_of(0.0), e0_bound=0.0)  # a tie: dense
        if e < b.e0:
            out.append(Pick(e, 0.0, floor_label(e, b.e0)))
            continue
        i = _crossing(b, e)
        if i is None:
            out.append(Pick(e, b.beta_max, ceiling_label(e, _exact_max(b))))
        else:
            out.append(Pick(e, max(_root(b, e, i), 0.0), None))
    return out, b


class Sweep(NamedTuple):
    """A mapped sweep: picks, the share at the floor and at the ceiling (printed in
    every difference Figure), the headline caveat and cannot_say line (or None)."""

    picks: list[Pick]
    floor_share: float
    ceiling_share: float
    caveat: str | None
    cannot_say: str | None


def sweep(b: Bounds, values: Sequence[float]) -> Sweep:
    """Map a sweep and count its floor and ceiling shares (D-1.39 b, d)."""
    picks = solve(b, values)
    k = len(picks)
    if k == 0:
        raise ValueError("an empty sweep has no shares")
    fl = sum(p.label is not None and p.beta == 0.0 for p in picks) / k
    ce = sum(p.label is not None and p.beta > 0.0 for p in picks) / k
    cav = headline_caveat(fl)
    return Sweep(picks, fl, ce, cav, FLOOR_CANNOT_SAY if cav else None)


# --- the fit-year +10% capacity pair (V20 WP2 part 2) ---------------------------
# STATUS "V20 WP2 design (a)": the base run and a run with the envelope
# capacity_scale above 1 (cap, density, volume x scale before the floor) on the same
# inputs, read with run_atoms(group=False) and paired lot by lot. Both sides keep
# every lot, so the floor reads base and plus atoms in the same order.

# run.json blocks that must agree between the two runs (outputs and ids differ).
PAIR_KEYS = ("counties", "assumptions", "scenarios", "baseline", "parcels")


@dataclass(frozen=True)
class CapacityPair:
    """The base atoms and the +capacity atoms of the same lots, in the same order;
    scale is the plus run's capacity_scale."""

    base: Atoms
    plus: Atoms
    scale: float
    # V20 WP3b: the row keys (b2p.atoms.RowKey) of the atoms' rows, None when made
    # by hand; b2p.fit_year keeps the shared today rows for the fit.
    rows: list[Any] | None = None


def lot_alignment(base_lot: Array, plus_lot: Array) -> Array:
    """The index that puts the plus atoms in base order: plus_lot[idx] == base_lot.
    Raise ValueError unless both are the same set of distinct lots."""
    b = np.asarray(base_lot, dtype=np.int64)
    p = np.asarray(plus_lot, dtype=np.int64)
    n = b.size
    ok = p.size == n and np.array_equal(np.sort(b), np.arange(n))
    if not ok or not np.array_equal(np.sort(p), np.arange(n)):
        raise ValueError("the two runs do not hold the same distinct lots")
    where = np.empty(n, dtype=np.int64)
    where[p] = np.arange(n)
    return where[b]


def _take(a: Atoms, idx: Array) -> Atoms:
    adu = a.adu
    if adu is not None:
        adu = hazard.Adu(*(np.asarray(x)[idx] for x in adu))
    return dataclasses.replace(
        a, row=a.row[idx], county=a.county[idx], parcels=a.parcels[idx],
        millage=a.millage[idx], fin=a.fin[idx], carry=a.carry[idx], cap=a.cap[idx],
        units=a.units[idx], cls=a.cls[idx], group=a.group[idx],
        for_sale=a.for_sale[idx], valid=a.valid[idx], adu=adu,
    )  # fmt: skip


def _scale_of(run: dict[str, Any]) -> float:
    return float(run["settings"]["envelope"].get("capacity_scale", 1.0))


def capacity_pair(base_run: Any, plus_run: Any, data: Any = None) -> CapacityPair:
    """Return the lot-by-lot pair of a base run (capacity_scale 1) and a plus run
    (capacity_scale above 1) of the same inputs. Raise ValueError when the scales
    are not 1 and above 1, when any input or other setting differs, or when the
    lots or row keys do not pair."""
    import json
    from pathlib import Path

    from b2p.atoms import run_atoms

    runs = []
    for folder in (base_run, plus_run):
        text = (Path(folder) / "run.json").read_text(encoding="utf-8")
        runs.append(json.loads(text))
    base_j, plus_j = runs
    s0, s1 = _scale_of(base_j), _scale_of(plus_j)
    if s0 != 1.0 or not s1 > 1.0:
        raise ValueError(
            f"the pair needs capacity_scale 1 then above 1, got {s0} and {s1}"
        )
    for key in PAIR_KEYS:
        if base_j.get(key) != plus_j.get(key):
            raise ValueError(f"the two runs' inputs differ: {key}")
    rest = [json.loads(json.dumps(r["settings"])) for r in runs]
    rest[1]["envelope"].pop("capacity_scale")
    if rest[0] != rest[1]:
        raise ValueError("the two runs' settings differ beyond capacity_scale")
    base = run_atoms(Path(base_run), data, group=False)
    plus = run_atoms(Path(plus_run), data, group=False)
    if base.lots != plus.lots or base.rows != plus.rows:
        raise ValueError("the two runs' lots or row keys differ")
    if base.lot is None or plus.lot is None:
        raise ValueError("the pair needs ungrouped atoms (run_atoms group=False)")
    idx = lot_alignment(base.lot, plus.lot)
    moved = _take(plus.atoms, idx)
    if not np.array_equal(base.atoms.row, moved.row):
        raise ValueError("the two runs' row keys differ lot by lot")
    return CapacityPair(base.atoms, moved, s1, base.rows)
