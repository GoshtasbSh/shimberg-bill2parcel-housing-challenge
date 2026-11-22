"""This module draws assumption values and turns them into permits and completions.

It maps scrambled Sobol points to the stochastic assumptions in file order, then to
cost and rent multipliers, and applies the take-up ramp, local veto, county demand
ceiling and completion lags. Session 05 made it. Session 06 gave each option group
(adu, missing middle, multifamily) its own take-up rate, drawn from lognormal_bounds.
Session V13 (D-1.36) split the rent side into the pure rent premium ratio and a cap
factor (cap0 + m) / (cap + m) per millage m = total_millage / 1000 (cap_factor).
Session V14b (D-1.17, D-1.19) takes the builder margin out of the cost multiplier (it
now multiplies the whole cost total) and draws it, the interest rate and the
loan-to-cost as the finance draws the simulation consumes (FinanceDraws), and (WP2,
D-1.18) the wind insurance multiplier, the fourth finance draw.
"""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, replace
from typing import Any, NamedTuple

import numpy as np
import numpy.typing as npt
from scipy.special import ndtri  # type: ignore[import-untyped]
from scipy.stats import qmc  # type: ignore[import-untyped]

from b2p.assumptions import (
    Assumption,
    AssumptionSet,
    LognormalBounds,
    LognormalPct,
    NormalAbs,
    Uniform,
    major,
    stochastic_keys,
)
from b2p.options import COST_GROUP_KEYS, COST_GROUPS, REGISTRY

Array = npt.NDArray[Any]

# The completion lag key (in years) of each building option.
# V13: derived from the registry's lag group (b2p.options).
LAG_KEYS: dict[str, str] = {
    o.name: f"completion_lag_years_{o.lag_group}" for o in REGISTRY
}
# The option groups with their own take-up rate, in DrawFrame.take_up column order;
# an option's group is the one its lag key names (the same grouping as LAG_KEYS).
TAKE_UP_GROUPS: tuple[str, ...] = ("adu", "missing_middle", "multifamily")
TAKE_UP_KEYS: tuple[str, ...] = tuple(f"take_up_rate_{g}" for g in TAKE_UP_GROUPS)
_LAG_PREFIX = "completion_lag_years_"
# The assumptions a draw is mapped from; each is drawn when stochastic, else fixed.
FRAME_KEYS: tuple[str, ...] = (
    "hard_cost_per_sqft",
    "hard_cost_scale_1_to_4_units",
    "hard_cost_scale_5_plus_units",
    "soft_cost_share",
    "builder_margin",
    "cap_rate",
    "interest_rate",
    "loan_to_cost",
    "wind_insurance_multiplier",
    "rent_premium_new_build",
    *TAKE_UP_KEYS,
    "local_veto_probability",
)
# Drawn values of these keys are shares or probabilities, so they are clipped to [0, 1].
PROBABILITY_KEYS: tuple[str, ...] = (*TAKE_UP_KEYS, "local_veto_probability")
# A Sobol point can be exactly 0, where the normal quantile is infinite; points are
# kept this far inside (0, 1). This is a numeric guard, not an assumption.
_EDGE = 2.0**-53
# The standard normal 90th percentile; lognormal_bounds puts p10 and p90 there.
_Z90 = float(ndtri(0.9))
# A normal_abs draw is floored at the smallest positive float, so it stays above 0.
_TINY = float(np.finfo(np.float64).tiny)


class FinanceDraws(NamedTuple):
    """The finance inputs per draw (V14b, D-1.17, D-1.19), each shape (n,): k = 1 +
    the drawn builder margin (it multiplies the whole cost total), the drawn loan
    interest rate and the drawn loan-to-cost. Absolute values, not ratios. wind
    (V14b WP2, D-1.18) is the drawn wind_insurance_multiplier (None: the run's
    deterministic value at every draw)."""

    k: Array
    rate: Array
    ltc: Array
    wind: Array | None = None


def take_up_group(option: str) -> int:
    """Return the TAKE_UP_GROUPS column of option (its lag key's group)."""
    if option not in LAG_KEYS:
        raise ValueError(f"no take-up group for option {option!r}")
    return TAKE_UP_GROUPS.index(LAG_KEYS[option].removeprefix(_LAG_PREFIX))


@dataclass(frozen=True, eq=False)
class DrawFrame:
    """One value per draw of everything the simulation reads, each shape (n,) except
    cost_mult, shape (n, len(COST_GROUPS)), and take_up, shape (n, 3).

    cost_mult scales hard and soft cost per hard-cost group (b2p.options.COST_GROUPS,
    V13 D-1.11: the ADU by hard_cost_per_sqft, classes 1 to 4 by
    hard_cost_scale_1_to_4_units, the 5+ class by s, hard_cost_scale_5_plus_units),
    rent_mult scales value at millage 0, premium_mult x cap0 / cap (both
    relative to default assumptions); cap_rate and interest_rate are the drawn values;
    take_up holds per option group
    (TAKE_UP_GROUPS order) the annual share of feasible units permitted; veto is the
    local veto probability. keys are the stochastic keys in file order.

    V13 (D-1.36): value = net rent / (cap + m), m = total_millage / 1000, so a parcel's
    value moves with the drawn cap by cap_factor(cap0, cap, m), not cap0 / cap (the
    old rent_mult, exact only at m = 0). premium_mult is the pure rent premium ratio
    and cap_base the default cap cap0; rent_at(m) and rent_split() give the exact
    value multiplier per millage. A frame made without them (premium_mult None, tests
    and frames written by hand) reads rent_mult at every millage.

    V14b (D-1.17, D-1.19): cost_mult is hard x (1 + soft) over its set value only;
    margin_k (1 + the drawn builder margin), interest_rate and loan_to_cost are the
    finance draws (finance()), consumed per draw by financed atoms. A frame without
    margin_k (tests, frames by hand) has no finance draws: financed atoms then read
    the run's deterministic terms.
    """

    cost_mult: Array
    rent_mult: Array
    cap_rate: Array
    interest_rate: Array
    take_up: Array
    veto: Array
    keys: list[str]
    premium_mult: Array | None = None
    cap_base: float | None = None
    # V14a (D-1.43): the one comonotone r_dev uniform per draw (benchmark 4); None
    # reads r_dev at its deterministic quantile.
    r_dev_u: Array | None = None
    # V14b: 1 + builder margin and loan-to-cost per draw (None: not drawn here).
    margin_k: Array | None = None
    loan_to_cost: Array | None = None
    # V14b WP2 (D-1.18): the wind insurance multiplier per draw (None: not drawn).
    wind_mult: Array | None = None
    # V21 WP2 (lead decision "For-sale stack in simulation"): with the fixed keys
    # FOR_SALE_KEYS in the set, a for-sale option's cost multiplier (n, groups),
    # hard x (1 + fixed soft) over its set value, and its 1 + fixed margin; None
    # without them (every option then reads cost_mult and margin_k).
    cost_mult_for_sale: Array | None = None
    margin_k_for_sale: float | None = None

    def finance(self) -> FinanceDraws | None:
        """Return the finance draws, or None when the frame has none."""
        if self.margin_k is None or self.loan_to_cost is None:
            return None
        return FinanceDraws(
            np.asarray(self.margin_k, dtype=np.float64),
            np.asarray(self.interest_rate, dtype=np.float64),
            np.asarray(self.loan_to_cost, dtype=np.float64),
            None
            if self.wind_mult is None
            else np.asarray(self.wind_mult, dtype=np.float64),
        )

    def rent_split(self) -> "RentSplit | Array":
        """Return the RentSplit of this frame, or rent_mult when it has none."""
        if self.premium_mult is None or self.cap_base is None:
            return np.asarray(self.rent_mult, dtype=np.float64)
        return RentSplit(
            np.asarray(self.premium_mult, dtype=np.float64),
            np.asarray(self.cap_rate, dtype=np.float64),
            float(self.cap_base),
        )

    def rent_at(self, millage: Any) -> Array:
        """Return the value multiplier per draw for total_millage (mills): shape (n,)
        for one millage, (n, k) for k of them."""
        split = self.rent_split()
        if isinstance(split, RentSplit):
            return split.at(millage)
        m = np.asarray(millage, dtype=np.float64)
        return split if m.ndim == 0 else np.repeat(split[:, None], m.size, axis=1)


def cap_factor(cap0: Any, cap: Any, millage: Any) -> Array:
    """Return (cap0 + m) / (cap + m), m = millage / 1000 (V13 D-1.36): the exact ratio
    of value at cap to value at cap0 when value = net rent / (cap + millage / 1000)
    (FL DOR Real Property Appraisal Guidelines s.15.11 p.56: the effective tax rate
    is loaded onto the overall cap rate). Broadcasts its arguments."""
    m = np.asarray(millage, dtype=np.float64) / 1000.0
    return np.asarray((cap0 + m) / (np.asarray(cap, dtype=np.float64) + m))


class RentSplit(NamedTuple):
    """The rent side of n draws split as D-1.36 says: premium (n,) the pure rent
    premium ratio, cap (n,) the drawn cap rate, cap0 the default cap rate."""

    premium: Array
    cap: Array
    cap0: float

    def at(self, millage: Any) -> Array:
        """Return premium x cap_factor per draw: (n,) for one millage (mills), (n, k)
        for k of them."""
        m = np.asarray(millage, dtype=np.float64)
        if m.ndim == 0:
            return np.asarray(self.premium * cap_factor(self.cap0, self.cap, m))
        f = cap_factor(self.cap0, self.cap[:, None], m.reshape(1, -1))
        return np.asarray(self.premium[:, None] * f)


def _whole(value: object, name: str, least: int) -> int:
    if (
        isinstance(value, bool)
        or not isinstance(value, int | float)
        or not float(value).is_integer()
        or value < least
    ):
        raise ValueError(
            f"{name} must be a whole number of at least {least}: {value!r}"
        )
    return int(value)


def sobol_uniforms(n: int, d: int, seed: int) -> Array:
    """Return n scrambled Sobol points in [0, 1)^d, shape (n, d), seeded by seed.

    It draws the next power of two at or above n and keeps the first n, so scipy
    never warns about balance; the first n points are the same for any larger n.
    """
    n = _whole(n, "draw count", 1)
    d = _whole(d, "dimension", 0)
    seed = _whole(seed, "seed", 0)
    if d == 0:
        return np.empty((n, 0), dtype=np.float64)
    m = (n - 1).bit_length()
    sampler = qmc.Sobol(d=d, scramble=True, rng=seed)
    points: Array = sampler.random_base2(m=m)
    return np.ascontiguousarray(points[:n], dtype=np.float64)


def _scalar(a: Assumption) -> float:
    if isinstance(a.value, bool) or not isinstance(a.value, int | float):
        raise ValueError(f"{a.key} needs a scalar number value: {a.value!r}")
    return float(a.value)


def _ppf(a: Assumption, u: Array) -> Array:
    """Return the value of a at quantiles u (any shape); fixed gives its value."""
    value = _scalar(a)
    dist = a.distribution
    q = np.clip(np.asarray(u, dtype=np.float64), _EDGE, 1.0 - _EDGE)
    if isinstance(dist, LognormalPct):
        out = value * np.exp(dist.spread_pct / 100.0 * ndtri(q))
    elif isinstance(dist, LognormalBounds):
        lo, hi = np.log(dist.p10), np.log(dist.p90)
        out = np.exp((lo + hi) / 2.0 + (hi - lo) / (2.0 * _Z90) * ndtri(q))
    elif isinstance(dist, NormalAbs):
        out = np.maximum(value + dist.spread * ndtri(q), _TINY)
    elif isinstance(dist, Uniform):
        out = dist.low + q * (dist.high - dist.low)
    else:
        out = np.full(q.shape, value)
    if a.key in PROBABILITY_KEYS:
        out = np.clip(out, 0.0, 1.0)
    return np.asarray(out, dtype=np.float64)


def values(s: AssumptionSet, u: Array) -> dict[str, Array]:
    """Return each stochastic key's drawn values from u, column j to key j (file order).

    lognormal_pct: value x exp(sigma z) with sigma = spread_pct / 100;
    lognormal_bounds: exp(m + s z) with m = (ln p10 + ln p90) / 2 and
    s = (ln p90 - ln p10) / (2 z90), z90 the normal 90th percentile; normal_abs:
    value + spread z, floored above 0; uniform: low + u (high - low); z is the standard
    normal quantile of u. Probabilities are clipped to [0, 1].
    """
    keys = stochastic_keys(s)
    u = np.asarray(u, dtype=np.float64)
    if u.ndim != 2 or u.shape[1] != len(keys):
        raise ValueError(f"u has shape {u.shape}; need (n, {len(keys)}), one per key")
    by_key = {a.key: a for a in s.assumptions}
    return {key: _ppf(by_key[key], u[:, j]) for j, key in enumerate(keys)}


def percentile_value(a: Assumption, q: float) -> float:
    """Return the value of a at quantile q (0 < q < 1); a fixed key gives its value."""
    if not 0.0 < q < 1.0:
        raise ValueError(f"quantile must lie strictly between 0 and 1: {q}")
    return float(_ppf(a, np.array([q]))[0])


def draws_max(s: AssumptionSet) -> int:
    """Return simulation_draws_max of the set, the most draws a run may ask for."""
    item = next((a for a in s.assumptions if a.key == "simulation_draws_max"), None)
    if item is None:
        raise ValueError(
            f"assumption set {s.id} {s.version} lacks simulation_draws_max"
        )
    return _whole(item.value, "simulation_draws_max", 1)


# V21 (D-4.7, TL4): a 2.x run draws R = 16 scrambled Sobol replicates of m = 2^k points
# (k >= 2), so each replicate keeps Sobol balance (b2p.hazard_draws).
RQMC_REPLICATES = 16


def check_draws(s: AssumptionSet, draws: int) -> int:
    """Return draws; raise ValueError when it exceeds simulation_draws_max, or, in a
    2.x set, when it is not 16 x 2^k with k >= 2 (D-4.7, TL4)."""
    most = draws_max(s)
    if draws > most:
        raise ValueError(
            f"refused: {draws:,} draws exceed simulation_draws_max ({most:,}) of "
            f"assumption set {s.id} {s.version}"
        )
    if major(s) >= 2:
        m, rest = divmod(draws, RQMC_REPLICATES)
        if rest or m < 4 or m & (m - 1):
            raise ValueError(
                f"refused: {draws:,} draws; assumption set {s.id} {s.version} takes "
                "16 x 2^k draws with k >= 2 (16 scrambled Sobol replicates, D-4.7)"
            )
    return draws


def simulation_settings(s: AssumptionSet) -> tuple[int, int]:
    """Return (simulation_draws, simulation_seed) of the set; CLI flags override."""
    by_key = {a.key: a.value for a in s.assumptions}
    missing = [k for k in ("simulation_draws", "simulation_seed") if k not in by_key]
    if missing:
        raise ValueError(
            f"assumption set {s.id} {s.version} lacks simulation keys: "
            f"{', '.join(missing)}"
        )
    draws = _whole(by_key["simulation_draws"], "simulation_draws", 1)
    seed = _whole(by_key["simulation_seed"], "simulation_seed", 0)
    return draws, seed


# V21 (TL7, D-4.10): a 2.x set retires the take-up and veto keys, so its frame maps
# only these; take_up and veto are NaN and never read (the hazard holds them).
# V21 WP2 (lead decision "For-sale stack in simulation", 2026-11-16): the fixed
# for-sale soft cost share and builder margin (V11e, fl-2026q3 1.12.x). For-sale
# options use them in every draw; rental options keep the drawn soft and margin.
FOR_SALE_KEYS: tuple[str, str] = ("soft_cost_share_for_sale", "builder_margin_for_sale")

HAZARD_FRAME_KEYS: tuple[str, ...] = tuple(
    k for k in FRAME_KEYS if k not in PROBABILITY_KEYS
)


def _frame_keys(s: AssumptionSet) -> tuple[str, ...]:
    return HAZARD_FRAME_KEYS if major(s) >= 2 else FRAME_KEYS


def _check_frame_keys(s: AssumptionSet) -> dict[str, Assumption]:
    by_key = {a.key: a for a in s.assumptions}
    if major(s) >= 2:
        missing = [k for k in HAZARD_FRAME_KEYS if k not in by_key]
        if missing:
            raise ValueError(
                f"assumption set {s.id} {s.version} lacks draw keys: "
                f"{', '.join(missing)}"
            )
        for key in HAZARD_FRAME_KEYS:
            _scalar(by_key[key])
        return by_key
    missing = [k for k in (*FRAME_KEYS, "veto_expected_value") if k not in by_key]
    if missing:
        raise ValueError(
            f"assumption set {s.id} {s.version} lacks draw keys: {', '.join(missing)}"
        )
    switch = by_key["veto_expected_value"].value
    if switch is not True:
        raise ValueError(
            f"veto_expected_value is {switch!r}: only true (expected reduction, "
            "permits x (1 - p)) is built; the per-county yes or no veto draw is not "
            "built yet"
        )
    for key in FRAME_KEYS:
        _scalar(by_key[key])
    return by_key


def _frame(
    s: AssumptionSet, by_key: dict[str, Assumption], v: Mapping[str, Array], n: int
) -> DrawFrame:
    """Map drawn values (default for a key not in v) to one DrawFrame of n draws."""
    keys = _frame_keys(s)
    base = {key: _scalar(by_key[key]) for key in keys}
    cost_parts = (*COST_GROUP_KEYS.values(), "cap_rate")
    if not all(base[key] > 0.0 for key in cost_parts):
        raise ValueError(f"{', '.join(cost_parts)} defaults must be above 0")
    if not base["rent_premium_new_build"] > -1.0:
        raise ValueError("rent_premium_new_build default must be above -1")
    x = {
        key: np.asarray(v[key], dtype=np.float64) if key in v else np.full(n, base[key])
        for key in keys
    }

    if not (x["cap_rate"] > 0.0).all():
        raise ValueError("a drawn or overridden cap_rate must be above 0")

    def build(hard: Any, soft: Any) -> Any:
        return hard * (1.0 + soft)

    # Per group: the drawn hard-cost key over its set value (1.0 at the set value).
    # V14b (D-1.19): the margin is not in it; it multiplies the whole cost total.
    cost = np.stack(
        [
            build(x[k], x["soft_cost_share"]) / build(base[k], base["soft_cost_share"])
            for k in (COST_GROUP_KEYS[g] for g in COST_GROUPS)
        ],
        axis=1,
    )
    sale = _for_sale_terms(s, by_key)
    cost_fs = None
    if sale is not None:  # V21 WP2: the for-sale soft share is fixed in every draw
        cost_fs = np.stack(
            [
                build(x[k], sale[0]) / build(base[k], sale[0])
                for k in (COST_GROUP_KEYS[g] for g in COST_GROUPS)
            ],
            axis=1,
        )
    if not ((x["loan_to_cost"] >= 0.0) & (x["loan_to_cost"] <= 1.0)).all():
        raise ValueError("a drawn or overridden loan_to_cost must be from 0 to 1")
    if not (x["wind_insurance_multiplier"] >= 0.0).all():
        raise ValueError("a drawn or overridden wind_insurance_multiplier must be >= 0")
    premium = (1.0 + x["rent_premium_new_build"]) / (
        1.0 + base["rent_premium_new_build"]
    )
    # rent_mult is the value multiplier at millage 0; D-1.36 reads cap_factor per
    # atom millage from premium_mult and cap_base (RentSplit).
    rent = premium * cap_factor(base["cap_rate"], x["cap_rate"], 0.0)
    return DrawFrame(
        cost_mult=np.asarray(cost, dtype=np.float64),
        rent_mult=np.asarray(rent, dtype=np.float64),
        cap_rate=x["cap_rate"],
        interest_rate=x["interest_rate"],
        take_up=(
            np.clip(np.stack([x[k] for k in TAKE_UP_KEYS], axis=1), 0.0, 1.0)
            if keys is FRAME_KEYS
            else np.full((n, len(TAKE_UP_KEYS)), np.nan)
        ),
        veto=(
            np.clip(x["local_veto_probability"], 0.0, 1.0)
            if keys is FRAME_KEYS
            else np.full(n, np.nan)
        ),
        keys=stochastic_keys(s),
        premium_mult=np.asarray(premium, dtype=np.float64),
        cap_base=float(base["cap_rate"]),
        margin_k=np.asarray(1.0 + x["builder_margin"], dtype=np.float64),
        loan_to_cost=np.asarray(x["loan_to_cost"], dtype=np.float64),
        wind_mult=np.asarray(x["wind_insurance_multiplier"], dtype=np.float64),
        cost_mult_for_sale=(
            None if cost_fs is None else np.asarray(cost_fs, dtype=np.float64)
        ),
        margin_k_for_sale=None if sale is None else 1.0 + sale[1],
    )


def _for_sale_terms(
    s: AssumptionSet, by_key: Mapping[str, Assumption]
) -> tuple[float, float] | None:
    """The fixed for-sale soft share and margin (FOR_SALE_KEYS), or None when the set
    has neither. One without the other, or a drawn one, is refused."""
    have = [k in by_key for k in FOR_SALE_KEYS]
    if not any(have):
        return None
    if not all(have):
        missing = [k for k, h in zip(FOR_SALE_KEYS, have, strict=True) if not h]
        raise ValueError(
            f"assumption set {s.id} {s.version} has one for-sale key without the "
            f"other; missing: {', '.join(missing)}"
        )
    drawn = [k for k in FOR_SALE_KEYS if k in stochastic_keys(s)]
    if drawn:
        raise ValueError(
            f"{', '.join(drawn)}: the for-sale soft share and margin are fixed, not "
            "drawn (lead decision 'For-sale stack in simulation')"
        )
    soft, margin = (_scalar(by_key[k]) for k in FOR_SALE_KEYS)
    if not (soft >= 0.0 and margin > -1.0):
        raise ValueError(
            "soft_cost_share_for_sale >= 0 and builder_margin_for_sale > -1"
        )
    return float(soft), float(margin)


def frame_of(s: AssumptionSet, v: Mapping[str, Array], n: int) -> DrawFrame:
    """Return the DrawFrame of n drawn values v (key -> (n,) values; a key not in v
    takes its default). Session V20 WP3c made it public for b2p.hazard_draws, which
    draws the values from the registered dims columns."""
    return _frame(s, _check_frame_keys(s), v, n)


def draw_frame(s: AssumptionSet, n: int, seed: int, r_dev: bool = False) -> DrawFrame:
    """Return n draws of the set's stochastic keys, Sobol seeded by seed, as a frame.

    r_dev (V14a, D-1.43: a run with benchmark 4's developer parking) adds r_dev_u, the
    last column of the (keys + 1)-dimensional Sobol points of the same seed; every
    other key keeps the keys-dimensional draws, so the draws of a run without
    benchmark 4 are unchanged and so are its other keys' draws with it."""
    by_key = _check_frame_keys(s)
    keys = stochastic_keys(s)
    u = sobol_uniforms(n, len(keys), seed)
    frame = _frame(s, by_key, values(s, u), u.shape[0])
    if not r_dev:
        return frame
    extra = sobol_uniforms(n, len(keys) + 1, seed)[:, -1]
    return replace(frame, r_dev_u=np.ascontiguousarray(extra, dtype=np.float64))


def frame_at(s: AssumptionSet, overrides: Mapping[str, float]) -> DrawFrame:
    """Return a one-draw frame: overridden keys at the given values, the rest at median.

    The median of a key is its distribution's median (percentile_value at 0.5); a
    fixed key keeps its value. The tornado moves one key at a time with this.
    """
    by_key = _check_frame_keys(s)
    unknown = sorted(set(overrides) - set(FRAME_KEYS))
    if unknown:
        raise ValueError(f"frame_at cannot override: {', '.join(unknown)}")
    v = {
        key: np.array(
            [
                float(overrides[key])
                if key in overrides
                else percentile_value(by_key[key], 0.5)
            ]
        )
        for key in FRAME_KEYS
    }
    for key in PROBABILITY_KEYS:
        v[key] = np.clip(v[key], 0.0, 1.0)
    return _frame(s, by_key, v, 1)


def _vector(x: Array, n: int, name: str) -> Array:
    out = np.asarray(x, dtype=np.float64)
    if out.shape != (n,):
        raise ValueError(f"{name} has shape {out.shape}; need ({n},)")
    return out


def take_up(
    feasible_units: Array,
    rate: Array,
    ramp: Sequence[float],
    veto: Array,
    ceiling: float | None,
    horizon: int,
) -> Array:
    """Return permits per draw and year, shape (n, horizon); refuse (ValueError) a NaN
    or infinite feasible unit count, rate or veto.

    permits[d, y] = feasible_units[d] x rate[d] x ramp[y] x (1 - veto[d]), then at most
    ceiling in each year when ceiling is not None. Years past the ramp keep its last
    value (the plateau).
    """
    units = np.asarray(feasible_units, dtype=np.float64)
    if units.ndim != 1:
        raise ValueError(f"feasible_units must be one value per draw: {units.shape}")
    n = units.shape[0]
    r = _vector(rate, n, "rate")
    p = _vector(veto, n, "veto")
    for values, name in ((units, "feasible units"), (r, "rate"), (p, "veto")):
        if not np.isfinite(values).all():
            raise ValueError(f"take_up needs finite {name}; got a NaN or infinity")
    horizon = _whole(horizon, "horizon", 1)
    steps = np.asarray(list(ramp), dtype=np.float64)
    if steps.size == 0 or not np.isfinite(steps).all() or (steps < 0).any():
        raise ValueError(f"take_up_ramp must list shares of at least 0: {list(ramp)}")
    if steps.size < horizon:
        steps = np.concatenate([steps, np.full(horizon - steps.size, steps[-1])])
    plateau = units * r * (1.0 - p)
    permits: Array = plateau[:, None] * steps[None, :horizon]
    if ceiling is not None:
        if not ceiling >= 0.0:
            raise ValueError(
                f"demand ceiling must be a number of at least 0: {ceiling}"
            )
        np.minimum(permits, ceiling, out=permits)
    return permits


def lag(permits: Array, lag_months: float) -> Array:
    """Return completions per draw and year: permits shifted by lag_months.

    A lag of k whole years plus a fraction f moves (1 - f) of a year's permits k years
    on and f of them k + 1 years on; completions after the horizon are dropped.
    """
    p = np.asarray(permits, dtype=np.float64)
    if p.ndim != 2:
        raise ValueError(f"permits must be (draws, years): {p.shape}")
    if not (np.isfinite(lag_months) and lag_months >= 0.0):
        raise ValueError(f"lag must be a number of months of at least 0: {lag_months}")
    years = lag_months / 12.0
    k = int(np.floor(years))
    f = years - k
    horizon = p.shape[1]
    out = np.zeros_like(p)
    if k < horizon:
        out[:, k:] += (1.0 - f) * p[:, : horizon - k]
    if f > 0.0 and k + 1 < horizon:
        out[:, k + 1 :] += f * p[:, : horizon - k - 1]
    return out


def lag_months(s: AssumptionSet, option: str) -> float:
    """Return the completion lag of option in months (its YAML lag in years x 12)."""
    if option not in LAG_KEYS:
        raise ValueError(f"no completion lag for option {option!r}")
    key = LAG_KEYS[option]
    item = next((a for a in s.assumptions if a.key == key), None)
    if item is None:
        raise ValueError(f"assumption set {s.id} {s.version} lacks {key}")
    years = _scalar(item)
    if not years >= 0.0:
        raise ValueError(f"{key} must not be negative: {years}")
    return years * 12.0
