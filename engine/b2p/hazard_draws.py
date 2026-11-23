"""This module builds the hazard draws (b2p.hazard.Draws) from the assumption set in
the registered dims layout (V20 WP3c, lead GO 2026-11-15; STATUS "V21 prep answers"),
so the fit (alpha per draw, D-1.3) and V21's simulation read the same draws. Session
V20 made it; V21 reuses it.

Layout (validation/protocol.yaml dims, d_max 64, read from the registered file):
- R = 16 independent scrambled Sobol replicates of m = 64 points, 1,024 draws (D-4.7,
  TL4); m is a parameter, 2^k with k >= 2 (STATUS "V21 prep answers": 16 x 2^k), and a
  replicate's first points are the same at any larger m; replicate r's scramble is
  seeded by SeedSequence(seed).spawn(16)[r], and every replicate draws all 64 columns,
  so a column's values never depend on how many columns are used.
- columns 0 to 14: the drawn assumption keys (dims.columns); each key reads its own
  column through its distribution (b2p.draws.values, then b2p.draws.frame_of).
- column 15: e, the study elasticity, through the e prior's quantile function
  (e_ppf); beta = the e -> beta map, linear between the pairs (b2p.fit_inputs roots),
  0 below the first pair (D-1.4 (c): below the floor e0, beta 0); an e above the last
  pair is refused, never extrapolated.
- column 16: the state shock z; columns 17 to 26: one z per RPC (D-1.23), in the
  sorted order of the active state pack's regions; county z from a stream keyed by
  the simulation seed and the county FIPS (D-1.23: never by chunk or list order).
  shock = shock_sd x (sqrt(s_state) z_state + sqrt(s_rpc) z_rpc + sqrt(s_county)
  z_county), the shares s summing to 1 (variance shares, D-1.23; inputs here, fitted
  by ANOVA later).
- column 27: adu_rate_u, the ADU rate's uniform (protocol adu_rate.u_column), read by
  V21.
- columns 28 to 47: free; a stochastic key added later takes the next one
  (append-only, A2-M3), so no existing column moves.
- columns 48 to 63 stay reserved for method parameters.
- alpha starts at 0 (with_alpha sets the per-draw fit); alpha_adu is -inf (the ADU
  hazard off) until its own fit (D-1.41).
"""

from __future__ import annotations

import dataclasses
import math
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from typing import Any

import numpy as np
from scipy.special import ndtri  # type: ignore[import-untyped]
from scipy.stats import qmc  # type: ignore[import-untyped]

from b2p import protocol, states
from b2p.assumptions import AssumptionSet, stochastic_keys
from b2p.draws import frame_of, values
from b2p.hazard import CLASSES, Draws
from b2p.rules import parse_yaml

REPLICATES, POINTS = 16, 64  # R x m = 1,024 draws (D-4.7, TL4); m = 2^k, k >= 2
D_MAX = 64  # protocol dims d_max
E_COLUMN = 15  # the study elasticity e (STATUS "V21 prep answers")
SHOCK_COLUMN = 16  # the state shock; the RPC shocks follow
R_DEV_COLUMN = 14  # r_dev_u, benchmark 4's one comonotone uniform (D-1.43) (17 to 26)
# The ADU rate uniform (adu_rate_u, protocol adu_rate.u_column): V21 draws the per-lot
# ADU rate per draw from this column (lead, STATUS "V21 ADU and new-plat answers").
ADU_RATE_COLUMN = 27
# V21 WP2 (A2-M3, append-only): a stochastic key added later takes the next free
# column of 28 to 47 (48 to 63 stay reserved), so no existing column moves.
FIRST_FREE_COLUMN = ADU_RATE_COLUMN + 1
RESERVED_COLUMN = 48
_EDGE = 1e-15  # uniforms are kept inside (0, 1) for the normal quantile


@dataclass(frozen=True)
class ShockParts:
    """The realised shock matrix (D-1.23): z (n, parts) in the order of names
    ("state", "rpc:<id>"..., "county:<fips>"...), and the part weights (state, rpc,
    county) = shock_sd x sqrt(share)."""

    names: list[str]
    z: Any
    weights: tuple[float, float, float]


@dataclass(frozen=True)
class HazardDraws:
    """The hazard draws u, the uniforms (n, D_MAX) they came from, each draw's
    replicate, its e, the dims columns used, the counties (u's county axis) and the
    shock parts."""

    u: Draws
    uniforms: Any
    replicate: Any
    e: Any
    columns: dict[str, int]
    counties: list[str]
    shock_parts: ShockParts


def registered_columns() -> dict[str, int]:
    """The dims columns of the registered validation/protocol.yaml (refused when it
    was edited since registration)."""
    protocol.check()
    data: Any = parse_yaml(protocol.PROTOCOL.read_text(encoding="utf-8"), "protocol")
    dims = data["dims"]
    if int(dims["d_max"]) != D_MAX:
        raise ValueError(f"protocol dims d_max is {dims['d_max']}, not {D_MAX}")
    return {str(k): int(v) for k, v in dict(dims["columns"]).items()}


def _regions() -> list[str]:
    return sorted(set(states.active().county_region.values()))


def rpc_index(region: str) -> int:
    """The index of an RPC among the active pack's regions (sorted)."""
    known = _regions()
    if region not in known:
        raise ValueError(
            f"unknown RPC region {region!r}; the active state pack has {known}"
        )
    return known.index(region)


def _log2_points(points: object) -> int:
    """Return k for points = 2^k with k >= 2; refuse anything else."""
    if (
        not isinstance(points, int) or isinstance(points, bool) or points < 4
        or points & (points - 1)
    ):  # fmt: skip
        raise ValueError(
            f"points per replicate must be 2^k with k >= 2, got {points!r}"
        )
    return points.bit_length() - 1


def _uniforms(seed: int, points: int = POINTS) -> Any:
    k = _log2_points(points)
    blocks = []
    for child in np.random.SeedSequence(seed).spawn(REPLICATES):
        rng = np.random.default_rng(child)
        sampler = qmc.Sobol(d=D_MAX, scramble=True, rng=rng)
        blocks.append(sampler.random_base2(m=k))
    return np.ascontiguousarray(np.concatenate(blocks), dtype=np.float64)


def _z(u: Any) -> Any:
    return ndtri(np.clip(u, _EDGE, 1.0 - _EDGE))


def _check_columns(s: AssumptionSet, columns: Mapping[str, int]) -> None:
    missing = [k for k in stochastic_keys(s) if k not in columns]
    if missing:
        raise ValueError(f"drawn keys without a dims column: {', '.join(missing)}")
    used = [int(c) for c in columns.values()]
    bad = {
        k: c
        for k, c in columns.items()
        if not (0 <= int(c) < E_COLUMN or FIRST_FREE_COLUMN <= int(c) < RESERVED_COLUMN)
    }
    if bad:
        raise ValueError(
            f"dims column out of 0..{E_COLUMN - 1} and {FIRST_FREE_COLUMN}.."
            f"{RESERVED_COLUMN - 1} (15 is e, 16 to 26 the shocks, 27 the ADU rate, "
            f"48 to 63 reserved): {bad}"
        )
    if len(set(used)) != len(used):
        raise ValueError(f"two keys share a dims column: {dict(columns)}")


def _beta(e: Any, e_to_beta: Sequence[tuple[float, float]]) -> Any:
    es = np.array([p[0] for p in e_to_beta], dtype=np.float64)
    bs = np.array([p[1] for p in e_to_beta], dtype=np.float64)
    if es.size == 0 or (np.diff(es) <= 0).any() or (bs < 0).any():
        raise ValueError("e_to_beta: (e, beta >= 0) pairs with e strictly rising")
    if (e > es[-1]).any():
        raise ValueError(
            f"refused: {int((e > es[-1]).sum())} drawn e above the map's last e "
            f"{es[-1]}; beta is never extrapolated"
        )
    return np.interp(e, es, bs, left=0.0)


def _shocks(
    uniforms: Any, counties: Sequence[str], regions: Mapping[str, str], seed: int,
    sd: float, shares: tuple[float, float, float], county_z: Any = None,
) -> tuple[Any, ShockParts]:  # fmt: skip
    if not (np.isfinite(sd) and sd >= 0):
        raise ValueError(f"shock_sd must be finite and >= 0: {sd}")
    sh = np.asarray(shares, dtype=np.float64)
    if sh.shape != (3,) or (sh < 0).any() or abs(sh.sum() - 1.0) > 1e-12:
        raise ValueError(f"shock shares (state, rpc, county) must sum to 1: {shares}")
    names, cols = ["state"], [_z(uniforms[:, SHOCK_COLUMN])]
    rpcs = sorted({regions[c] for c in counties})
    for region in rpcs:
        col = SHOCK_COLUMN + 1 + rpc_index(region)
        names.append(f"rpc:{region}")
        cols.append(_z(uniforms[:, col]))
    n = uniforms.shape[0]
    for j, fips in enumerate(counties):
        names.append(f"county:{fips}")
        if county_z is not None:  # given (V26-sobol: a Saltelli design column)
            cols.append(np.asarray(county_z[:, j], dtype=np.float64))
            continue
        rng = np.random.default_rng(np.random.SeedSequence([seed, int(fips)]))
        cols.append(rng.standard_normal(n))
    z = np.stack(cols, axis=1)
    w = tuple(float(x) for x in sd * np.sqrt(sh))
    shock = np.empty((n, len(counties)))
    for j, fips in enumerate(counties):
        r = names.index(f"rpc:{regions[fips]}")
        c = names.index(f"county:{fips}")
        shock[:, j] = w[0] * z[:, 0] + w[1] * z[:, r] + w[2] * z[:, c]
    return shock, ShockParts(names, z, w)  # type: ignore[arg-type]


def build(
    s: AssumptionSet,
    *,
    counties: Sequence[str],
    regions: Mapping[str, str] | None = None,
    seed: int,
    e_ppf: Callable[[Any], Any],
    e_to_beta: Sequence[tuple[float, float]] | None = None,
    beta: float | None = None,
    shock_sd: float,
    shares: tuple[float, float, float],
    columns: Mapping[str, int] | None = None,
    points: int = POINTS,
    r_dev: tuple[Sequence[float], Sequence[float]] | None = None,
    uniforms: Any = None,
    county_z: Any = None,
) -> HazardDraws:
    """Return the 16 x points (default 1,024) hazard draws of the counties (u's
    county axis, in the given order) in the dims layout (module docstring).

    V26-sobol (B14): uniforms (n, D_MAX) and county_z (n, counties) given together
    replace the seeded Sobol replicates and county streams, so the same draws are
    built from any design matrix (the sensitivity job); replicate is then all 0.
    The run path never passes them, so run outputs do not change."""
    cols = dict(registered_columns() if columns is None else columns)
    _check_columns(s, cols)
    reg = dict(states.active().county_region if regions is None else regions)
    unknown = [c for c in counties if c not in reg]
    if not counties or unknown:
        raise ValueError(f"counties without an RPC (or none given): {unknown}")
    if (uniforms is None) != (county_z is None):
        raise ValueError("give uniforms and county_z together, or neither")
    if uniforms is None:
        uniforms = _uniforms(seed, points)
    else:
        uniforms = np.ascontiguousarray(uniforms, dtype=np.float64)
        county_z = np.asarray(county_z, dtype=np.float64)
        if uniforms.ndim != 2 or uniforms.shape[1] != D_MAX:
            raise ValueError(f"the uniform matrix needs {D_MAX} columns")
        if county_z.shape != (uniforms.shape[0], len(counties)):
            raise ValueError("county z needs one column per county and row")
    n = uniforms.shape[0]
    keys = stochastic_keys(s)
    frame = frame_of(s, values(s, uniforms[:, [cols[k] for k in keys]]), n)
    e = np.asarray(e_ppf(uniforms[:, E_COLUMN]), dtype=np.float64)
    if e.shape != (n,) or not np.isfinite(e).all():
        raise ValueError("e_ppf must give one finite e per draw")
    if (beta is None) == (e_to_beta is None):
        raise ValueError("give one of beta (the registered point) and e_to_beta")
    if beta is not None:  # the registered beta rule: one point (protocol.beta_rule)
        beta_d = np.full(n, float(beta))
        if not (math.isfinite(beta) and beta >= 0):
            raise ValueError(f"beta must be finite and >= 0: {beta}")
    else:
        beta_d = _beta(e, e_to_beta or [])
    shock, parts = _shocks(uniforms, counties, reg, seed, shock_sd, shares, county_z)
    k = len(counties)
    if frame.margin_k is None or frame.loan_to_cost is None or frame.wind_mult is None:
        raise ValueError("the frame has no finance draws")  # frame_of always sets them
    if frame.premium_mult is None or frame.cap_base is None:
        raise ValueError("the frame has no rent split")
    u = Draws(
        cost=frame.cost_mult, premium=frame.premium_mult, cap_rate=frame.cap_rate,
        cap0=float(frame.cap_base), k=frame.margin_k, rate=frame.interest_rate,
        ltc=frame.loan_to_cost, wind=frame.wind_mult,
        alpha=np.zeros((n, k, len(CLASSES))), shock=shock, beta=beta_d,
        alpha_adu=np.full((n, k), -np.inf),
        r_dev=_r_dev(uniforms, cols, r_dev),
        cost_fs=frame.cost_mult_for_sale, k_fs=frame.margin_k_for_sale,
    )  # fmt: skip
    replicate = (
        np.repeat(np.arange(REPLICATES), points)
        if county_z is None
        else np.zeros(n, dtype=np.int64)
    )
    return HazardDraws(u, uniforms, replicate, e, cols, list(counties), parts)


def _r_dev(
    uniforms: Any, cols: Mapping[str, int],
    ranges: tuple[Sequence[float], Sequence[float]] | None,
) -> Any:  # fmt: skip
    """r_dev per draw and class (V21 WP2, D-1.43): low + u x (high - low) for every
    class with the one comonotone uniform u of the dims column r_dev_u (14), the
    b2p.rdev.RDev.at expression; None without ranges (a run with no benchmark 4)."""
    if ranges is None:
        return None
    lo = np.asarray(ranges[0], dtype=np.float64)
    hi = np.asarray(ranges[1], dtype=np.float64)
    if lo.shape != hi.shape or lo.ndim != 1 or (hi < lo).any():
        raise ValueError(f"r_dev ranges need low <= high per class: {ranges}")
    uu = uniforms[:, int(cols.get("r_dev_u", R_DEV_COLUMN))].reshape(-1, 1)
    return np.asarray(lo + uu * (hi - lo), dtype=np.float64)


def with_alpha(u: Draws, alpha: Any) -> Draws:
    """Return u with the fitted alpha (n, counties, classes); an unfit cell (NaN)
    becomes -inf, so it adds no units (as b2p.fit reads it)."""
    a = np.asarray(alpha, dtype=np.float64)
    if a.shape != np.asarray(u.alpha).shape:
        raise ValueError(f"alpha shape {a.shape}, the draws need {u.alpha.shape}")
    return dataclasses.replace(u, alpha=np.where(np.isnan(a), -np.inf, a))
