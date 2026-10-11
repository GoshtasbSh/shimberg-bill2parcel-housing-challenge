"""This module draws assumption values and turns them into permits and completions.

It maps scrambled Sobol points to the stochastic assumptions in file order, then to
cost and rent multipliers, and applies the take-up ramp, local veto, county demand
ceiling and completion lags. Session 05 made it. Session 06 gave each option group
(adu, missing middle, multifamily) its own take-up rate, drawn from lognormal_bounds.
"""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Any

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
    stochastic_keys,
)

Array = npt.NDArray[Any]

# The completion lag key (in years) of each building option.
LAG_KEYS: dict[str, str] = {
    "adu": "completion_lag_years_adu",
    "duplex": "completion_lag_years_missing_middle",
    "triplex_fourplex": "completion_lag_years_missing_middle",
    "small_apartments": "completion_lag_years_multifamily",
    "transit_multifamily": "completion_lag_years_multifamily",
}
# The option groups with their own take-up rate, in DrawFrame.take_up column order;
# an option's group is the one its lag key names (the same grouping as LAG_KEYS).
TAKE_UP_GROUPS: tuple[str, ...] = ("adu", "missing_middle", "multifamily")
TAKE_UP_KEYS: tuple[str, ...] = tuple(f"take_up_rate_{g}" for g in TAKE_UP_GROUPS)
_LAG_PREFIX = "completion_lag_years_"
# The assumptions a draw is mapped from; each is drawn when stochastic, else fixed.
FRAME_KEYS: tuple[str, ...] = (
    "hard_cost_per_sqft",
    "soft_cost_share",
    "builder_margin",
    "cap_rate",
    "interest_rate",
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


def take_up_group(option: str) -> int:
    """Return the TAKE_UP_GROUPS column of option (its lag key's group)."""
    if option not in LAG_KEYS:
        raise ValueError(f"no take-up group for option {option!r}")
    return TAKE_UP_GROUPS.index(LAG_KEYS[option].removeprefix(_LAG_PREFIX))


@dataclass(frozen=True, eq=False)
class DrawFrame:
    """One value per draw of everything the simulation reads, each shape (n,) except
    take_up, shape (n, 3).

    cost_mult scales hard and soft cost, rent_mult scales gross rent (both relative to
    default assumptions); cap_rate and interest_rate are the drawn values (interest is
    recorded, not consumed); take_up holds per option group (TAKE_UP_GROUPS order) the
    annual share of feasible units permitted; veto is the local veto probability. keys
    are the stochastic keys in file order.
    """

    cost_mult: Array
    rent_mult: Array
    cap_rate: Array
    interest_rate: Array
    take_up: Array
    veto: Array
    keys: list[str]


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


def check_draws(s: AssumptionSet, draws: int) -> int:
    """Return draws; raise ValueError when it exceeds simulation_draws_max."""
    most = draws_max(s)
    if draws > most:
        raise ValueError(
            f"refused: {draws:,} draws exceed simulation_draws_max ({most:,}) of "
            f"assumption set {s.id} {s.version}"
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


def _check_frame_keys(s: AssumptionSet) -> dict[str, Assumption]:
    by_key = {a.key: a for a in s.assumptions}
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
    base = {key: _scalar(by_key[key]) for key in FRAME_KEYS}
    cost_parts = ("hard_cost_per_sqft", "cap_rate")
    if not all(base[key] > 0.0 for key in cost_parts):
        raise ValueError("hard_cost_per_sqft and cap_rate defaults must be above 0")
    if not base["rent_premium_new_build"] > -1.0:
        raise ValueError("rent_premium_new_build default must be above -1")
    x = {
        key: np.asarray(v[key], dtype=np.float64) if key in v else np.full(n, base[key])
        for key in FRAME_KEYS
    }

    if not (x["cap_rate"] > 0.0).all():
        raise ValueError("a drawn or overridden cap_rate must be above 0")

    def build(hard: Any, soft: Any, margin: Any) -> Any:
        return hard * (1.0 + soft) * (1.0 + margin)

    cost0 = build(
        base["hard_cost_per_sqft"], base["soft_cost_share"], base["builder_margin"]
    )
    cost = build(x["hard_cost_per_sqft"], x["soft_cost_share"], x["builder_margin"])
    premium = (1.0 + x["rent_premium_new_build"]) / (
        1.0 + base["rent_premium_new_build"]
    )
    rent = premium * (base["cap_rate"] / x["cap_rate"])
    return DrawFrame(
        cost_mult=np.asarray(cost / cost0, dtype=np.float64),
        rent_mult=np.asarray(rent, dtype=np.float64),
        cap_rate=x["cap_rate"],
        interest_rate=x["interest_rate"],
        take_up=np.clip(np.stack([x[k] for k in TAKE_UP_KEYS], axis=1), 0.0, 1.0),
        veto=np.clip(x["local_veto_probability"], 0.0, 1.0),
        keys=stochastic_keys(s),
    )


def draw_frame(s: AssumptionSet, n: int, seed: int) -> DrawFrame:
    """Return n draws of the set's stochastic keys, Sobol seeded by seed, as a frame."""
    by_key = _check_frame_keys(s)
    keys = stochastic_keys(s)
    u = sobol_uniforms(n, len(keys), seed)
    return _frame(s, by_key, values(s, u), u.shape[0])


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
