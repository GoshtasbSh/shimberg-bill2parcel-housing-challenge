"""This module runs the draws over the break-even histograms, never over parcels.

Per draw it reads feasible units and parcels per stratum exactly from the histograms'
break-even atoms, then gives permits, completions and stock per county, scenario and
side over the horizon. Session 05 made it; Session 06 applies each option group's
own take-up rate.
"""

from dataclasses import dataclass
from typing import Any, NamedTuple

import numpy as np
import numpy.typing as npt

from b2p.assumptions import AssumptionSet
from b2p.draws import (
    LAG_KEYS,
    TAKE_UP_GROUPS,
    DrawFrame,
    lag,
    lag_months,
    take_up,
    take_up_group,
)
from b2p.histograms import Histograms, Side, feasible_rule, rule_sign
from b2p.numprint import Ties

Array = npt.NDArray[Any]

# The building options a stratum may hold, in the order of their lag keys.
OPTIONS: tuple[str, ...] = tuple(LAG_KEYS)
# Numeric guards of the exact feasibility read, not assumptions: the margin (relative
# to the size of the terms of g) past which an atom's verdict is the same at every
# draw of the box, far above rounding (about 1e-15); and the atoms evaluated at once.
_SETTLE_MARGIN = 1e-12
_ATOM_CHUNK = 4096
# Draws per tile of nearby draws (see feasible_units); a speed setting only.
_TILE_DRAWS = 64


class Group(NamedTuple):
    """One simulated series: a county, a scenario (or today) and a side."""

    county_fips: str
    scenario: str
    side: Side


@dataclass(frozen=True, eq=False)
class Simulated:
    """Per group (county, scenario, side) and draw, the simulated series.

    permits, completions and stock have shape (groups, draws, horizon); stock is the
    running sum of completions (new units only). feasible_units and feasible_parcels
    have shape (groups, draws). groups are sorted; index finds one.
    """

    groups: list[Group]
    permits: Array
    completions: Array
    stock: Array
    feasible_units: Array
    feasible_parcels: Array

    def index(self, county_fips: str, scenario: str, side: str) -> int:
        """Return the position of a group; raise ValueError when it is not there."""
        try:
            return self.groups.index(Group(county_fips, scenario, side))  # type: ignore[arg-type]
        except ValueError:
            raise ValueError(
                f"no simulated group {county_fips} {scenario} {side}"
            ) from None


def bin_centers(edges: Array) -> Array:
    """Return each bin's center in log terms, the square root of its two edges."""
    e = np.asarray(edges, dtype=np.float64)
    return np.asarray(np.sqrt(e[:-1] * e[1:]), dtype=np.float64)


def brute_force_feasible(
    bc: Array, br: Array, cost_mult: float, rent_mult: float
) -> Array:
    """Return per parcel whether it is feasible with cost and rent scaled.

    bc and br are the Session 04 break-even cost and rent multipliers; the rule is
    histograms.feasible_rule (the break-even line through (bc, 1) and (1, br)). A NaN
    multiplier is never feasible. This is the test oracle of feasible_units.
    """
    return feasible_rule(bc, br, float(cost_mult), float(rent_mult))


def _draws(cost_mult: Array, rent_mult: Array) -> tuple[Array, Array]:
    c = np.asarray(cost_mult, dtype=np.float64)
    r = np.asarray(rent_mult, dtype=np.float64)
    if c.ndim != 1 or c.shape != r.shape:
        raise ValueError(
            f"cost and rent multipliers must be one value per draw: {c.shape}, "
            f"{r.shape}"
        )
    if not (np.isfinite(c).all() and np.isfinite(r).all()):
        raise ValueError("cost and rent multipliers must be finite numbers")
    return c, r


def _extremes(
    bc: Array, br: Array, sign: Array, c: Array, r: Array
) -> tuple[Array, Array, Array]:
    """Return per atom the lowest and highest signed g over the four corners of the
    box spanned by the draws, and the bound M of the size of g's terms there.

    For one atom, g of feasible_rule is affine in (cost, rent) (bc - 1 is rounded
    once per atom, the rest is exact), so over the box its extremes lie at the four
    corners. Rounding moves a computed g by at most about 6 x 2^-53 x M, M = |rent
    (bc - 1)| + |cost - 1| + |bc - cost| |br| bounded over the box.
    """
    lo_c, hi_c, lo_r, hi_r = c.min(), c.max(), r.min(), r.max()
    bm1 = bc - 1.0
    bound = (
        max(abs(lo_r), abs(hi_r)) * np.abs(bm1)
        + max(abs(lo_c - 1.0), abs(hi_c - 1.0))
        + (np.abs(bc) + max(abs(lo_c), abs(hi_c))) * np.abs(br)
    )
    low = np.full(bc.size, np.inf)
    high = np.full(bc.size, -np.inf)
    for cc in (lo_c, hi_c):
        for rr in (lo_r, hi_r):
            g = ((rr * bm1 - (cc - 1.0)) - (bc - cc) * br) * sign
            np.minimum(low, g, out=low)
            np.maximum(high, g, out=high)
    return low, high, bound


def _settled(
    bc: Array, br: Array, sign: Array, c: Array, r: Array
) -> tuple[Array, Array]:
    """Return per atom (always, never): feasible at every draw, or at none.

    An atom whose signed g clears _SETTLE_MARGIN x M at all four corners of the box
    (see _extremes) has the same verdict, as computed, at every draw. Others are
    evaluated draw by draw.
    """
    low, high, bound = _extremes(bc, br, sign, c, r)
    margin = _SETTLE_MARGIN * bound
    return low > margin, high < -margin


def feasible_units(
    h: Histograms, cost_mult: Array, rent_mult: Array, ties: Ties | None = None
) -> tuple[Array, Array]:
    """Return feasible units and parcels per stratum and draw, each shape (S, n).

    Feasibility is read exactly from the stratum's break-even atoms (each distinct
    break-even point with its summed parcels and units) by feasible_rule, so the
    counts equal brute_force_feasible over the parcels. Atoms feasible at every draw
    or at none (judged over the box spanned by the draws, see _settled) add once; the
    rest are evaluated as draws x atoms in chunks of _ATOM_CHUNK. Units are whole
    numbers, so the float sums are exact.

    ties (a b2p.numprint.Ties, V04 ARCH-5) collects the near ties met on the way: an
    atom whose |g| at some draw is within the window of 0 relative to M (step
    "verdict"), and one whose corner extremes over the whole draw box lie within the
    window of +/- the settle margin (step "settle"). The counts never depend on it.
    """
    c, r = _draws(cost_mult, rent_mult)
    n, s = c.size, len(h.strata)
    if s == 0:
        return np.zeros((0, n)), np.zeros((0, n), dtype=np.int64)
    st = np.asarray(h.atom_stratum, dtype=np.int64)
    bc = np.asarray(h.atom_cost, dtype=np.float64)
    br = np.asarray(h.atom_rent, dtype=np.float64)
    wu = np.asarray(h.atom_units, dtype=np.float64)
    wp = np.asarray(h.atom_parcels, dtype=np.float64)
    if not (st.ndim == 1 and st.shape == bc.shape == br.shape == wu.shape == wp.shape):
        raise ValueError("the histogram atoms must be one value per atom")
    if st.size and (st.min() < 0 or st.max() >= s or (np.diff(st) < 0).any()):
        raise ValueError(f"atom strata must be sorted and lie within the {s} strata")
    if not (np.isfinite(bc).all() and np.isfinite(br).all()):
        raise ValueError("histogram atoms must hold finite break-even multipliers")
    return _feasible_sums(st, s, bc, br, wu, wp, c, r, h, ties)


def feasible_by_cell(
    h: Histograms, cost_mult: Array, rent_mult: Array
) -> tuple[Array, Array, Array]:
    """Return (keys, units, parcels): keys has one (stratum, cell) row per pair that
    holds atoms, sorted; units and parcels have shape (pairs, draws) (Session V07,
    D-4.4). Read exactly like feasible_units, so summing the pairs of a stratum
    gives its feasible_units row exactly, and any rollup (county, House, Senate,
    place) is an exact per-draw sum of cells."""
    c, r = _draws(cost_mult, rent_mult)
    st = np.asarray(h.atom_stratum, dtype=np.int64)
    cell = np.asarray(h.atom_cell, dtype=np.int64)
    if cell.shape != st.shape:
        raise ValueError("the histogram atoms must hold one cell per atom")
    width = max(len(h.cells), 1)
    pair = st * width + cell
    present, group = np.unique(pair, return_inverse=True)
    if (np.diff(group.reshape(-1)) < 0).any():
        raise ValueError("atoms must be sorted by stratum and cell")
    keys = np.stack([present // width, present % width], axis=1)
    units, parcels = _feasible_sums(
        group.reshape(-1).astype(np.int64),
        present.size,
        np.asarray(h.atom_cost, dtype=np.float64),
        np.asarray(h.atom_rent, dtype=np.float64),
        np.asarray(h.atom_units, dtype=np.float64),
        np.asarray(h.atom_parcels, dtype=np.float64),
        c,
        r,
    )
    return keys.astype(np.int64), units, parcels


def _feasible_sums(
    st: Array,
    s: int,
    bc: Array,
    br: Array,
    wu: Array,
    wp: Array,
    c: Array,
    r: Array,
    h: Histograms | None = None,
    ties: Ties | None = None,
) -> tuple[Array, Array]:
    """Return feasible units and parcels per group st (sorted, 0..s-1) and draw;
    with ties and h (feasible_units), near ties are collected as V04 ARCH-5 says."""
    n = c.size
    units = np.zeros((s, n))
    parcels = np.zeros((s, n))
    if st.size == 0 or n == 0:
        return units, parcels.astype(np.int64)
    sign = rule_sign(bc)
    low, high, bound = _extremes(bc, br, sign, c, r)
    margin = _SETTLE_MARGIN * bound
    always, never = low > margin, high < -margin
    near = None if ties is None or h is None else _Near(h, ties, bound)
    if near is not None:
        near.settle(low, high)
        # A settled atom closer to the line than the window at a corner: its draws
        # are checked one by one (rare); the farther ones cannot be near at any draw.
        w = near.ties.window * bound
        close = np.flatnonzero((always & (low <= w)) | (never & (high >= -w)))
        near.draws(close, bc, br, c, r)
    units += np.bincount(st[always], weights=wu[always], minlength=s)[:, None]
    parcels += np.bincount(st[always], weights=wp[always], minlength=s)[:, None]
    open_ = np.flatnonzero(~(always | never))
    if open_.size == 0:
        if near is not None:
            near.done()
        return units, np.rint(parcels).astype(np.int64)
    # The draws in tiles of nearby (cost, rent): within a tile's smaller box most open
    # atoms settle too, so far fewer are evaluated draw by draw.
    order = _tile_order(c, r)
    cs, rs = c[order], r[order]
    tile_units = np.zeros((s, n))
    tile_parcels = np.zeros((s, n))
    for lo, hi in _tiles(n):
        tl, th, tb = _extremes(bc[open_], br[open_], sign[open_], cs[lo:hi], rs[lo:hi])
        a, nv = tl > _SETTLE_MARGIN * tb, th < -_SETTLE_MARGIN * tb
        some = open_[a]
        tile_units[:, lo:hi] += np.bincount(st[some], wu[some], minlength=s)[:, None]
        tile_parcels[:, lo:hi] += np.bincount(st[some], wp[some], minlength=s)[:, None]
        rest = open_[~(a | nv)]
        if near is not None:
            w = near.ties.window * bound[open_]
            close = open_[(a & (tl <= w)) | (nv & (th >= -w))]
            near.draws(close, bc, br, cs[lo:hi], rs[lo:hi])
        if rest.size:
            _accumulate(
                tile_units[:, lo:hi],
                tile_parcels[:, lo:hi],
                rest,
                (st, bc, br, sign, wu, wp),
                cs[lo:hi],
                rs[lo:hi],
                None if near is None else near.best,
                None if near is None else near.inv,
            )
    units[:, order] += tile_units
    parcels[:, order] += tile_parcels
    if near is not None:
        near.done()
    return units, np.rint(parcels).astype(np.int64)


class _Near:
    """Near-tie bookkeeping of one feasible_units call (ARCH-5): per atom the smallest
    |g| over the draws relative to M over the whole draw box (verdict step), and the
    corner margins against the settle threshold (settle step)."""

    def __init__(self, h: Histograms, ties: Ties, bound: Array) -> None:
        self.h = h
        self.ties = ties
        self.inv = 1.0 / bound
        self.best = np.full(bound.size, np.inf)

    def ids(self, atoms: Array) -> tuple[list[str], list[str], list[str]]:
        st = np.asarray(self.h.atom_stratum, dtype=np.int64)
        first = np.searchsorted(st, st[atoms])
        names, scen, county = [], [], []
        for i, f in zip(atoms.tolist(), first.tolist(), strict=True):
            t = self.h.strata[int(st[i])]
            names.append(
                f"{t.county_fips}/{t.scenario}/{t.side}/{t.option}/{t.use_class}"
                f"#{i - f}"
            )
            scen.append(t.scenario)
            county.append(t.county_fips)
        return names, scen, county

    def settle(self, low: Array, high: Array) -> None:
        z = _SETTLE_MARGIN
        m = np.minimum(np.abs(low * self.inv - z), np.abs(high * self.inv + z))
        hit = np.flatnonzero(m <= self.ties.window)
        if hit.size:
            self.ties.add("settle", *self._with(hit, m[hit]))

    def _with(self, hit: Array, m: Array) -> tuple[Any, ...]:
        names, scen, county = self.ids(hit)
        return names, m, scen, county

    def draws(self, atoms: Array, bc: Array, br: Array, c: Array, r: Array) -> None:
        """Lower best by the smallest |g| x inv of these atoms over these draws."""
        if not atoms.size:
            return
        cm1 = (c - 1.0)[:, None]
        for lo in range(0, atoms.size, _ATOM_CHUNK):
            a = atoms[lo : lo + _ATOM_CHUNK]
            g = (r[:, None] * (bc[a] - 1.0) - cm1) - (bc[a] - c[:, None]) * br[a]
            self.best[a] = np.minimum(self.best[a], np.abs(g).min(axis=0) * self.inv[a])

    def done(self) -> None:
        hit = np.flatnonzero(self.best <= self.ties.window)
        if hit.size:
            self.ties.add("verdict", *self._with(hit, self.best[hit]))


def _tiles(n: int) -> list[tuple[int, int]]:
    """Return the (start, stop) of each tile of the _tile_order draws."""
    k = _tile_grid(n)
    out: list[tuple[int, int]] = []
    for part in np.array_split(np.arange(n), k):
        for tile in np.array_split(part, k):
            if tile.size:
                out.append((int(tile[0]), int(tile[-1]) + 1))
    return out


def _tile_grid(n: int) -> int:
    """Return the tiles per axis: about _TILE_DRAWS draws per tile, at least one."""
    return max(1, round(float(np.sqrt(n / _TILE_DRAWS))))


def _tile_order(c: Array, r: Array) -> Array:
    """Return the draws ordered by cost slice, then by rent within each slice, so
    each tile of _tiles is a run of draws close in both multipliers."""
    k = _tile_grid(c.size)
    by_cost = np.argsort(c, kind="stable")
    parts = [
        part[np.argsort(r[part], kind="stable")] for part in np.array_split(by_cost, k)
    ]
    return np.concatenate(parts)


def _accumulate(
    units: Array,
    parcels: Array,
    atoms: Array,
    arrays: tuple[Array, Array, Array, Array, Array, Array],
    c: Array,
    r: Array,
    best: Array | None = None,
    inv: Array | None = None,
) -> None:
    """Add the feasible units and parcels of these atoms per stratum and draw.

    g is computed in the order feasible_rule computes it, so each verdict is the
    one brute_force_feasible gives that parcel. Chunks bound the memory to a few
    (draws x _ATOM_CHUNK) float arrays. best and inv, when given, track each atom's
    smallest |g| x inv over these draws (near ties, see _Near).
    """
    st, bc, br, sign, wu, wp = arrays
    n = c.size
    cm1 = (c - 1.0)[:, None]
    cc = c[:, None]
    rr = r[:, None]
    width = min(_ATOM_CHUNK, atoms.size)
    g = np.empty((n, width))
    t = np.empty((n, width))
    ok = np.empty((n, width), dtype=bool)
    for lo in range(0, atoms.size, _ATOM_CHUNK):
        a = atoms[lo : lo + _ATOM_CHUNK]
        m = a.size
        gv, tv, okv = g[:, :m], t[:, :m], ok[:, :m]
        np.multiply(rr, bc[a] - 1.0, out=gv)
        np.subtract(gv, cm1, out=gv)
        np.subtract(bc[a], cc, out=tv)
        np.multiply(tv, br[a], out=tv)
        np.subtract(gv, tv, out=gv)
        np.multiply(gv, sign[a], out=gv)
        if best is not None and inv is not None:  # near ties: smallest |g| / M
            best[a] = np.minimum(best[a], np.abs(gv).min(axis=0) * inv[a])
        np.greater_equal(gv, 0.0, out=okv)
        strata = st[a]
        first = np.flatnonzero(np.r_[True, strata[1:] != strata[:-1]])
        rows = strata[first]
        weights = np.zeros((m, 2 * rows.size))
        block = np.repeat(np.arange(rows.size), np.diff(np.r_[first, m]))
        weights[np.arange(m), 2 * block] = wu[a]
        weights[np.arange(m), 2 * block + 1] = wp[a]
        sums = np.matmul(okv, weights, dtype=np.float64)
        units[rows] += sums[:, 0::2].T
        parcels[rows] += sums[:, 1::2].T


def _settings(s: AssumptionSet) -> tuple[list[float], bool]:
    """Return (take_up_ramp, demand_ceiling_enabled) of the set."""
    values = {a.key: a.value for a in s.assumptions}
    missing = [k for k in ("take_up_ramp", "demand_ceiling_enabled") if k not in values]
    if missing:
        raise ValueError(
            f"assumption set {s.id} {s.version} lacks take-up keys: "
            f"{', '.join(missing)}"
        )
    ramp, enabled = values["take_up_ramp"], values["demand_ceiling_enabled"]
    if not isinstance(ramp, list) or not all(
        isinstance(v, int | float) and not isinstance(v, bool) for v in ramp
    ):
        raise ValueError(f"take_up_ramp must list numbers: {ramp!r}")
    if not isinstance(enabled, bool):
        raise ValueError(f"demand_ceiling_enabled must be true or false: {enabled!r}")
    return [float(v) for v in ramp], enabled


def simulate(
    h: Histograms,
    frame: DrawFrame,
    s: AssumptionSet,
    ceilings: dict[str, float],
    horizon: int,
    ties: Ties | None = None,
) -> Simulated:
    """Return permits, completions and stock per group and draw over horizon years.

    ties (b2p.numprint.Ties) collects the near ties of feasible_units (V04 ARCH-5).

    Per group and draw, effective units are the sum over options of feasible units x
    the take-up rate of the option's group (frame.take_up); permits follow take_up
    (effective units, take_up_ramp, expected veto and, when demand_ceiling_enabled is
    true, the county's ceiling in ceilings, keyed by county FIPS, on that sum). Each
    option's share of effective units takes the same share of permits and completes
    after that option's lag. Raise ValueError when the ceiling is on and a county has
    none, or when frame.take_up is not one rate per draw and option group.
    """
    if isinstance(horizon, bool) or not isinstance(horizon, int) or horizon < 1:
        raise ValueError(f"horizon must be a whole number of at least 1: {horizon!r}")
    ramp, enabled = _settings(s)
    units, parcels = feasible_units(h, frame.cost_mult, frame.rent_mult, ties)
    n = units.shape[1]
    groups = sorted({Group(t.county_fips, t.scenario, t.side) for t in h.strata})
    where = {g: i for i, g in enumerate(groups)}
    unknown = sorted({t.option for t in h.strata} - set(OPTIONS))
    if unknown:
        raise ValueError(f"no completion lag for option {', '.join(unknown)}")
    if enabled:
        lacking = sorted({g.county_fips for g in groups} - set(ceilings))
        if lacking:
            raise ValueError(
                "demand_ceiling_enabled is true but these counties have no "
                f"ceiling_units_per_year: {', '.join(lacking)}"
            )
    g_of = np.array(
        [where[Group(t.county_fips, t.scenario, t.side)] for t in h.strata],
        dtype=np.int64,
    )
    o_of = np.array([OPTIONS.index(t.option) for t in h.strata], dtype=np.int64)
    g_n, o_n = len(groups), len(OPTIONS)
    by_option = np.zeros((g_n, o_n, n))
    np.add.at(by_option, (g_of, o_of), units)
    feasible_parcels = np.zeros((g_n, n), dtype=np.int64)
    np.add.at(feasible_parcels, g_of, parcels)
    total = by_option.sum(axis=1)
    rates = np.asarray(frame.take_up, dtype=np.float64)
    if rates.shape != (n, len(TAKE_UP_GROUPS)):
        raise ValueError(
            f"take_up has shape {rates.shape}; need ({n}, {len(TAKE_UP_GROUPS)}), "
            "one rate per draw and option group"
        )
    if not np.isfinite(rates).all():
        raise ValueError("take_up needs finite rate; got a NaN or infinity")
    # (options, draws): each option's rate is its group's column.
    option_rates = rates.T[[take_up_group(o) for o in OPTIONS]]
    effective_by_option = by_option * option_rates[None, :, :]
    effective = effective_by_option.sum(axis=1)

    one = np.ones(n)
    permits = np.zeros((g_n, n, horizon))
    for i, group in enumerate(groups):
        ceiling = float(ceilings[group.county_fips]) if enabled else None
        permits[i] = take_up(effective[i], one, ramp, frame.veto, ceiling, horizon)
    share = np.zeros_like(by_option)
    np.divide(
        effective_by_option,
        effective[:, None, :],
        out=share,
        where=effective[:, None, :] > 0.0,
    )
    completions = np.zeros_like(permits)
    for o, option in enumerate(OPTIONS):
        if not share[:, o].any():
            continue
        part = (permits * share[:, o, :, None]).reshape(g_n * n, horizon)
        completions += lag(part, lag_months(s, option)).reshape(g_n, n, horizon)
    return Simulated(
        groups=groups,
        permits=permits,
        completions=completions,
        stock=np.cumsum(completions, axis=2),
        feasible_units=total,
        feasible_parcels=feasible_parcels,
    )


def p_profit(bc: Array, br: Array, frame: DrawFrame) -> Array:
    """Return per parcel the share of draws in which it is feasible.

    For a selected county's parcels (the parcel inspector); the draw loop never calls
    it. A parcel with a NaN multiplier gets NaN. Loops over draws, vector work over
    parcels.
    """
    b_c = np.asarray(bc, dtype=np.float64)
    b_r = np.asarray(br, dtype=np.float64)
    if b_c.shape != b_r.shape:
        raise ValueError(f"bc and br differ in shape: {b_c.shape}, {b_r.shape}")
    c, r = _draws(frame.cost_mult, frame.rent_mult)
    if c.size == 0:
        raise ValueError("p_profit needs at least one draw")
    count = np.zeros(b_c.shape)
    for cost, rent in zip(c, r, strict=True):
        count += brute_force_feasible(b_c, b_r, float(cost), float(rent))
    share = count / c.size
    share[~(np.isfinite(b_c) & np.isfinite(b_r))] = np.nan
    return share
