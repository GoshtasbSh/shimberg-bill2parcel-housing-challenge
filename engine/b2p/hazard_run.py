"""This module is the 2.x run path (D-4.10, D-1.1): the run's atoms regrouped to one row
per county, scenario and side, the expected five-year permitted units from the hazard
evaluator with the demand ceiling on the five-year sum, and the fitted parameters of
each county read per draw (D-1.3) into the hazard draws.

Session V21 made it (WP1, B7c). A 1.x set keeps the break-even and take-up path of
b2p.simulate, so old runs reproduce by their version. Under the hazard the outcome is
the five-year total of BPS permitted units (D-1.1); completions and stock have no
lag model under the hazard and are refused (STATUS "V21 W1 answers"), so their arrays
are NaN and never read. The five-year ceiling is 5 x the county's ceiling units per
year (D-1.14 applies the ceiling to the five-year sum), an `estimate` reading.
"""

from __future__ import annotations

import dataclasses
import math
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from typing import Any

import numpy as np
from scipy.special import ndtri  # type: ignore[import-untyped]

from b2p import hazard, hazard_draws
from b2p import methods as registry
from b2p.assumptions import AssumptionSet
from b2p.atoms import AtomSet, county_fips
from b2p.hazard import CLASSES, Atoms, Draws
from b2p.methods import Resolved
from b2p.simulate import Group, Simulated

PERIOD_YEARS = 5  # D-1.1: the outcome is the five-year total
NOT_DEFINED = "not defined under the hazard (D-1.1); 1.x path only"
JENSEN = "alpha at one beta (Jensen gap, D-1.3)"
_EDGE = 1e-15  # uniforms kept inside (0, 1) for the quantile functions
_Z90 = 1.2815515655446004  # the standard normal 90th percentile

Array = Any


def _take(a: Atoms, idx: Array) -> Atoms:
    """The atoms at idx (rows and n_rows kept)."""
    adu = a.adu
    if adu is not None:
        adu = hazard.Adu(*(np.asarray(x)[idx] for x in adu))
    return dataclasses.replace(
        a, row=a.row[idx], county=a.county[idx], parcels=a.parcels[idx],
        millage=a.millage[idx], fin=a.fin[idx], carry=a.carry[idx], cap=a.cap[idx],
        units=a.units[idx], cls=a.cls[idx], group=a.group[idx],
        for_sale=a.for_sale[idx], valid=a.valid[idx], adu=adu,
    )  # fmt: skip


def regroup(found: AtomSet) -> tuple[Atoms, list[Group]]:
    """Return the atoms with one row per (county, scenario, side) group, groups
    sorted, atoms stably sorted by group, and the groups."""
    keys = [(r.county_fips, r.scenario, r.side) for r in found.rows]
    order_keys = sorted(set(keys))
    index = {k: i for i, k in enumerate(order_keys)}
    of_row = np.array([index[k] for k in keys], dtype=np.int64)
    row = np.asarray(found.atoms.row, dtype=np.int64)
    g = of_row[row] if row.size else np.zeros(0, np.int64)
    order = np.argsort(g, kind="stable")
    a = dataclasses.replace(
        _take(found.atoms, order), row=g[order], n_rows=len(order_keys)
    )
    return a, [Group(c, s, side) for c, s, side in order_keys]  # type: ignore[arg-type]


def merge(parts: Sequence[AtomSet], fips_order: Sequence[str]) -> AtomSet:
    """Return the chunk atom sets as one, rows appended in chunk order and each
    atom's county index read against fips_order (the draws' county axis)."""
    if not parts:
        raise ValueError("no atom set to merge")
    where = {f: i for i, f in enumerate(fips_order)}
    taus = {float(p.atoms.tau) for p in parts}
    if len(taus) != 1:
        raise ValueError(f"chunks with different loan taxes tau: {sorted(taus)}")
    if len({p.atoms.adu is None for p in parts}) != 1:
        raise ValueError("chunks disagree on the ADU option")
    rows: list[Any] = []
    pieces: list[Atoms] = []
    lots: dict[tuple[str, str], int] = {}
    missing: dict[tuple[str, str], int] = {}
    for p in parts:
        local = county_fips(p)
        unknown = sorted(set(local.values()) - set(where))
        if unknown:
            raise ValueError(f"atoms of counties outside the run: {unknown}")
        lut = np.zeros(max(local, default=-1) + 1, dtype=np.int64)
        for i, f in local.items():
            lut[i] = where[f]
        county = np.asarray(p.atoms.county, dtype=np.int64)
        pieces.append(
            dataclasses.replace(
                p.atoms, row=np.asarray(p.atoms.row, np.int64) + len(rows),
                n_rows=len(rows) + p.atoms.n_rows,
                county=lut[county] if county.size else county,
            )
        )  # fmt: skip
        rows += list(p.rows)
        for k, v in p.lots.items():
            lots[k] = lots.get(k, 0) + v
        for k, v in p.missing.items():
            missing[k] = missing.get(k, 0) + v

    def cat(name: str) -> Array:
        return np.concatenate([np.asarray(getattr(a, name)) for a in pieces])

    adu = None
    if pieces[0].adu is not None:
        adu = hazard.Adu(
            *(np.concatenate([np.asarray(a.adu[j]) for a in pieces])  # type: ignore[index]
              for j in range(len(pieces[0].adu)))
        )  # fmt: skip
    atoms = Atoms(
        row=cat("row"), n_rows=len(rows), county=cat("county"),
        parcels=cat("parcels"), millage=cat("millage"), fin=cat("fin"),
        carry=cat("carry"), cap=cat("cap"), units=cat("units"), cls=cat("cls"),
        group=cat("group"), for_sale=cat("for_sale"), valid=cat("valid"),
        tau=pieces[0].tau, adu=adu,
    )  # fmt: skip
    return AtomSet(atoms=atoms, rows=rows, lots=lots, missing=missing)


def simulate(
    found: AtomSet, u: Draws, annual: Mapping[str, float], run: Resolved
) -> Simulated:
    """Return the expected five-year permitted units per group and draw, shape
    (groups, draws, 1) with period_years 5. annual is each county's ceiling units per
    year; the ceiling method caps the five-year sum at 5 x that (D-1.14). Raise
    ValueError when the ceiling method runs and a county has no ceiling."""
    atoms, groups = regroup(found)
    limit = None
    if run.demand_ceiling is not registry.none:
        lacking = sorted({g.county_fips for g in groups} - set(annual))
        if lacking:
            raise ValueError(
                "the demand ceiling method needs ceiling_units_per_year for: "
                f"{', '.join(lacking)}"
            )
        limit = np.array(
            [PERIOD_YEARS * float(annual[g.county_fips]) for g in groups],
            dtype=np.float64,
        )
    ev = hazard.evaluate(atoms, u, ceiling=limit, methods=run)
    total = np.ascontiguousarray(ev.units.sum(axis=1))
    n = total.shape[1]
    nan = np.full((len(groups), n, 1), np.nan)
    return Simulated(
        groups=groups,
        permits=total[:, :, None],
        completions=nan,
        stock=nan.copy(),
        feasible_units=np.full((len(groups), n), np.nan),
        feasible_parcels=np.full((len(groups), n), np.nan),
        period_years=PERIOD_YEARS,
    )


# --- fitted parameters --------------------------------------------------------


@dataclass(frozen=True)
class Params:
    """One county's hazard inputs: alpha (n, C) per draw, the e prior's quantile
    function, the e to beta map, the pooled shock sd, the shock variance shares
    (state, rpc, county) and the labels the run must print."""

    alpha: Array
    e_prior: dict[str, Any]
    e_to_beta: list[tuple[float, float]]
    shock_sd: float
    shares: tuple[float, float, float]
    labels: list[str]
    planted: bool


def e_ppf_of(prior: Mapping[str, Any]) -> Callable[[Array], Array]:
    """Return the quantile function of the e prior: uniform (low, high), normal
    (mean, sd) or lognormal_bounds (p10, p90)."""
    kind = prior.get("kind")
    if kind == "uniform":
        lo, hi = float(prior["low"]), float(prior["high"])
        return lambda u: lo + np.clip(np.asarray(u, np.float64), 0.0, 1.0) * (hi - lo)
    if kind == "normal":
        mu, sd = float(prior["mean"]), float(prior["sd"])
        return lambda u: mu + sd * ndtri(np.clip(np.asarray(u), _EDGE, 1 - _EDGE))
    if kind == "lognormal_bounds":
        a, b = np.log(float(prior["p10"])), np.log(float(prior["p90"]))
        mu, sigma = (a + b) / 2.0, (b - a) / (2.0 * _Z90)
        return lambda u: np.exp(
            mu + sigma * ndtri(np.clip(np.asarray(u), _EDGE, 1 - _EDGE))
        )
    raise ValueError(
        f"e_prior kind must be uniform, normal or lognormal_bounds, got {kind!r}"
    )


def params_of(f: Any, *, n: int, seed: int, points: int) -> Params:
    """Return the hazard inputs of a fitted file (b2p.fitted.Fitted) for a run of n
    draws, seed and points per replicate. A real file must hold alpha per draw
    (alpha_draws, fitted on the same seed and points), the e prior and the shock
    shares; a planted file may lack them and the stand-ins are labelled."""
    fips = str(f.county_fips)
    planted = bool(getattr(f, "planted", False))
    labels = list(getattr(f, "labels", []))
    sds = {float(v) for v in f.shock_sd.values() if not np.isnan(float(v))}
    if len(sds) > 1:
        raise ValueError(
            f"refused: {fips} has a per-class shock sd {dict(f.shock_sd)}; the "
            "per-class shock sd is not built (one pooled value)"
        )
    if not sds and not planted:
        raise ValueError(f"refused: {fips} has no shock sd")
    shock_sd = sds.pop() if sds else 0.0
    rows = getattr(f, "alpha_draws", None)
    if rows is None:
        if not planted:
            raise ValueError(
                f"refused: {fips} lacks alpha_draws (alpha per draw, D-1.3)"
            )
        one = [float(f.alpha[fips][c]) for c in CLASSES]
        alpha = np.tile(np.array(one, np.float64), (n, 1))
        labels.append(JENSEN)
    else:
        if int(getattr(f, "draws_seed", -1)) != seed:
            raise ValueError(
                f"refused: {fips} alpha_draws fitted at seed "
                f"{getattr(f, 'draws_seed', None)}, the run's seed is {seed}"
            )
        if int(getattr(f, "draws_points", -1)) != points:
            raise ValueError(
                f"refused: {fips} alpha_draws fitted at "
                f"{getattr(f, 'draws_points', None)} points per replicate, the run "
                f"draws {points}"
            )
        alpha = np.asarray(rows[fips], dtype=np.float64)
        if alpha.shape != (n, len(CLASSES)):
            raise ValueError(
                f"refused: {fips} alpha_draws has shape {alpha.shape}, the run needs "
                f"{n} draws x {len(CLASSES)} classes"
            )
    prior = getattr(f, "e_prior", None)
    if prior is None:
        if not planted:
            raise ValueError(f"refused: {fips} lacks e_prior (D-1.4)")
        lo, hi = float(f.e_to_beta[0][0]), float(f.e_to_beta[-1][0])
        prior = {"kind": "uniform", "low": lo, "high": hi}
        labels.append("planted e prior: uniform over the map's e range")
    shares = getattr(f, "shock_shares", None)
    if shares is None:
        if not planted:
            raise ValueError(f"refused: {fips} lacks shock_shares (D-1.23)")
        shares = (1.0, 0.0, 0.0)
        labels.append("planted shock shares: all state")
    e_ppf_of(prior)  # refuse an unknown kind here, not at the run
    return Params(
        alpha=alpha,
        e_prior=dict(prior),
        e_to_beta=[(float(e), float(b)) for e, b in f.e_to_beta],
        shock_sd=float(shock_sd),
        shares=tuple(float(x) for x in shares),  # type: ignore[arg-type]
        labels=labels,
        planted=planted,
    )


def draws_for(
    s: AssumptionSet,
    counties: Sequence[str],
    params: Mapping[str, Params],
    *,
    seed: int,
    points: int,
) -> hazard_draws.HazardDraws:
    """Return the hazard draws of the run's counties (the atoms' county axis) with
    each county's alpha per draw. The e prior, the e to beta map, the shock sd and
    the shares are one per run (beta is one per draw, D-1.4): differing files are
    refused."""
    first = params[counties[0]]
    for c in counties:
        p = params[c]
        if (p.e_prior, p.e_to_beta, p.shock_sd, p.shares) != (
            first.e_prior, first.e_to_beta, first.shock_sd, first.shares,
        ):  # fmt: skip
            raise ValueError(
                f"refused: {c} and {counties[0]} disagree on the e prior, the e to "
                "beta map, the shock sd or the shares (one per run)"
            )
    hd = hazard_draws.build(
        s, counties=list(counties), seed=seed, e_ppf=e_ppf_of(first.e_prior),
        e_to_beta=first.e_to_beta, shock_sd=first.shock_sd, shares=first.shares,
        points=points,
    )  # fmt: skip
    alpha = np.stack([params[c].alpha for c in counties], axis=1)
    return dataclasses.replace(hd, u=hazard_draws.with_alpha(hd.u, alpha))
