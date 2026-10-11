"""This module runs the draws over the break-even histograms, never over parcels.

Per draw it reads feasible units and parcels per stratum from cumulative sums of the
histograms, then gives permits, completions and stock per county, scenario and side
over the horizon. Session 05 made it.
"""

from dataclasses import dataclass
from typing import Any, NamedTuple

import numpy as np
import numpy.typing as npt

from b2p.assumptions import AssumptionSet
from b2p.draws import LAG_KEYS, DrawFrame, lag, lag_months, take_up
from b2p.histograms import Histograms, Side

Array = npt.NDArray[Any]

# The building options a stratum may hold, in the order of their lag keys.
OPTIONS: tuple[str, ...] = tuple(LAG_KEYS)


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


def _terms(bc: Array, c: Any, r: Any) -> tuple[Array, Array]:
    """Return (alpha, beta) of the feasibility rule alpha - beta x br >= 0."""
    side = np.where(bc >= 1.0, 1.0, -1.0)
    alpha = side * (r * (bc - 1.0) - (c - 1.0))
    beta = side * (bc - c)
    return np.asarray(alpha), np.asarray(beta)


def brute_force_feasible(
    bc: Array, br: Array, cost_mult: float, rent_mult: float
) -> Array:
    """Return per parcel whether it is feasible with cost and rent scaled.

    bc and br are the Session 04 break-even cost and rent multipliers. The residual
    rule rent x value - (cost x hard and soft + other) x (1 + margin) >= threshold
    holds exactly when the point (cost, rent) lies on or above the parcel's break-even
    line through (bc, 1) and (1, br); written without division that is
    alpha - beta x br >= 0 with s = 1 where bc >= 1 else -1,
    alpha = s (rent (bc - 1) - (cost - 1)) and beta = s (bc - cost).
    A NaN multiplier is never feasible. This is the test oracle of feasible_units.
    """
    b_c = np.asarray(bc, dtype=np.float64)
    b_r = np.asarray(br, dtype=np.float64)
    alpha, beta = _terms(b_c, float(cost_mult), float(rent_mult))
    return np.asarray(alpha - beta * b_r >= 0.0)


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


def _rent_ranges(alpha: Array, beta: Array, centers: Array) -> tuple[Array, Array]:
    """Return per (draw, cost bin) the feasible rent bins as [lo, hi).

    The rule is linear in br, so the feasible rent bins are a prefix (beta > 0), a
    suffix (beta < 0) or all or none (beta = 0). The cut comes from alpha / beta and is
    then moved bin by bin until the rule itself agrees at both sides of it, so the
    result equals the rule at every bin center, rounding included.
    """
    b = centers.size
    pos, neg = beta > 0.0, beta < 0.0
    with np.errstate(divide="ignore", invalid="ignore"):
        cut = np.where(beta != 0.0, alpha / beta, 0.0)
    k = np.where(
        neg,
        np.searchsorted(centers, cut, side="left"),
        np.searchsorted(centers, cut, side="right"),
    ).astype(np.int64)

    def rule(j: Array) -> Array:
        return np.asarray(alpha - beta * centers[np.clip(j, 0, b - 1)] >= 0.0)

    # The rule is monotone in the rent bin, so this ends within b + 1 steps.
    for _ in range(b + 2):
        # prefix: bin k-1 must pass and bin k must fail; suffix: the other way round.
        down = (k > 0) & np.where(pos, ~rule(k - 1), rule(k - 1)) & (pos | neg)
        up = (k < b) & np.where(pos, rule(k), ~rule(k)) & (pos | neg) & ~down
        if not (down.any() or up.any()):
            break
        k = k - down + up
    else:
        raise ValueError(
            "the feasible rent bins did not settle; a multiplier is not finite"
        )
    flat = ~(pos | neg)
    every = flat & (alpha >= 0.0)
    lo = np.where(neg, k, 0)
    hi = np.where(pos, k, np.where(neg, b, np.where(every, b, 0)))
    return lo.astype(np.int64), hi.astype(np.int64)


def feasible_units(
    h: Histograms, cost_mult: Array, rent_mult: Array
) -> tuple[Array, Array]:
    """Return feasible units and parcels per stratum and draw, each shape (S, n).

    A histogram cell counts as feasible at a draw when brute_force_feasible holds at
    its bin centers. Rent bins are summed once into cumulative sums per stratum and
    cost bin; each draw then reads one difference of two sums per cost bin. Units are
    whole numbers, so the cumulative sums are exact.
    """
    c, r = _draws(cost_mult, rent_mult)
    n, s = c.size, len(h.strata)
    if s == 0:
        return np.zeros((0, n)), np.zeros((0, n), dtype=np.int64)
    centers = bin_centers(h.edges)
    b = centers.size
    if h.units.shape != (s, b, b) or h.parcels.shape != (s, b, b):
        raise ValueError(
            f"histograms must have shape ({s}, {b}, {b}): {h.units.shape}, "
            f"{h.parcels.shape}"
        )
    active = np.flatnonzero(np.asarray(h.parcels).any(axis=(0, 2)))
    out = np.zeros((n, 2 * s))
    if active.size:
        both = np.concatenate(
            [np.asarray(h.units, np.float64), np.asarray(h.parcels, np.float64)]
        )[:, active, :]
        cum = np.zeros((2 * s, active.size, b + 1))
        np.cumsum(both, axis=2, out=cum[:, :, 1:])
        cum = np.ascontiguousarray(cum.transpose(1, 2, 0))  # (cost bin, b + 1, 2s)
        alpha, beta = _terms(centers[active][None, :], c[:, None], r[:, None])
        lo, hi = _rent_ranges(alpha, beta, centers)
        for a in range(active.size):
            sums = cum[a]
            out += sums[hi[:, a]]
            out -= sums[lo[:, a]]
    units = np.ascontiguousarray(out[:, :s].T)
    parcels = np.rint(out[:, s:].T).astype(np.int64)
    return units, parcels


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
) -> Simulated:
    """Return permits, completions and stock per group and draw over horizon years.

    Per group, feasible units of every option add up; permits follow take_up (rate,
    take_up_ramp, expected veto and, when demand_ceiling_enabled is true, the county's
    ceiling in ceilings, keyed by county FIPS). Each option's share of feasible units
    takes the same share of permits and completes after that option's lag. Raise
    ValueError when the ceiling is on and a county has none.
    """
    if isinstance(horizon, bool) or not isinstance(horizon, int) or horizon < 1:
        raise ValueError(f"horizon must be a whole number of at least 1: {horizon!r}")
    ramp, enabled = _settings(s)
    units, parcels = feasible_units(h, frame.cost_mult, frame.rent_mult)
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

    permits = np.zeros((g_n, n, horizon))
    for i, group in enumerate(groups):
        ceiling = float(ceilings[group.county_fips]) if enabled else None
        permits[i] = take_up(
            total[i], frame.take_up, ramp, frame.veto, ceiling, horizon
        )
    share = np.zeros_like(by_option)
    np.divide(by_option, total[:, None, :], out=share, where=total[:, None, :] > 0.0)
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
