"""This module writes the real fitted-parameter file of Alachua (lead GO V20-fit,
2026-11-16; schema agreed with V21): alpha per draw at the registered beta point and
refitted per draw at every beta of the registered sweep (protocol beta_rule, evenly on
[0, beta_cap]), the pooled shock sd (D-1.23), the new-plat line (D-1.42), NB k, units
per building and rho_y (WP3), bound to the registered protocol. Session V20 made it;
`b2p fit write-fitted` runs it.

Inputs are the fit-year pairs 2016 to 2019 (b2p.fit_year; base and +10% runs) with the
data folder of each, read from a json {year: [base_run, plus_run, data]}. The draws are
b2p.hazard_draws at the assumption set's simulation_seed, 16 x 64.
"""

from __future__ import annotations

import argparse
import dataclasses
import json
import math
import time
from collections.abc import Sequence
from pathlib import Path
from typing import Any

import numpy as np
import pyarrow.compute as pc  # type: ignore[import-untyped]
import pyarrow.parquet as pq  # type: ignore[import-untyped]

from b2p import e0_area as ea
from b2p import fit, fitted, hazard, protocol, smooth, states
from b2p import fit_inputs as fi
from b2p import fit_year as fy
from b2p import hazard_draws as hd
from b2p import io as b2p_io
from b2p.assumptions import load_assumptions
from b2p.atoms import run_atoms
from b2p.datalock import current_lock_sha, layer_dir, lock_path
from b2p.download import REPO, data_dir
from b2p.draws import simulation_settings
from b2p.pipeline import ASSUMPTIONS, RUN_OPTIONS

FIPS = "12001"  # the default county (A3); any county via county=
YEARS = (2016, 2017, 2018, 2019)
# The first year a fit may use: 2015 has no {2014}F PIN roll (V11b: over the 100 MB
# cap, never fetched), so its vintage atoms do not exist. LAST_FIT_YEAR is the last
# year a fit can use: 2025, the last full BPS year, read from the 2024F PIN roll. A
# rolling origin t still fits years up to t-1 only (b2p.rolling refuses a fit that saw
# the origin year, D-1.8); the forward run for 2026 fits the last five full years,
# 2021-2025, the same years as the observed-permit floor of the demand ceiling (D-1.14;
# team lead 2026-12-06, option A).
FIRST_FIT_YEAR, LAST_FIT_YEAR = 2016, 2025


def county_of(fips: str) -> tuple[int, str]:
    """The DOR county number and short name (the state pack's name without
    " County") of a county FIPS; ValueError for a county not in the pack."""
    for c in states.active().counties:
        if c.fips == fips:
            return c.co_no, c.name.removesuffix(" County")
    raise ValueError(f"county {fips} is not in the state pack")


def fit_label(years: Any, county: str = FIPS) -> str:
    """The fitted file's first label, naming the county and its fit years
    (b2p.rolling reads it to refuse a fit that saw the origin year, D-1.8)."""
    ys = [int(y) for y in years]
    return f"real {county_of(county)[1]} fit, fit years {ys[0]}-{ys[-1]} (V20-fit)"


def parse_years(text: str) -> tuple[int, ...]:
    """Return the fit years of "first-last" (V20-rolling): consecutive, from
    FIRST_FIT_YEAR to LAST_FIT_YEAR, at least 2 years (the pooled shock sd and the NB
    dispersion are moments over the fit years, D-1.23); anything else is refused."""
    parts = str(text).split("-")
    if len(parts) != 2 or not all(p.strip().isdigit() for p in parts):
        raise ValueError(f"fit years must read first-last, got {text!r}")
    lo, hi = int(parts[0]), int(parts[1])
    if not FIRST_FIT_YEAR <= lo < hi <= LAST_FIT_YEAR:
        raise ValueError(
            f"fit years {lo}-{hi} must lie in {FIRST_FIT_YEAR}-{LAST_FIT_YEAR}, at "
            "least 2 years, first < last"
        )
    return tuple(range(lo, hi + 1))


METHOD_LABEL = (
    "fit-year zoning NOT FOUND, today's rules used; e0 denominator e0_treated_area; "
    "beta = 0 with a labelled sweep (beta_rule)"
)


def sweep_betas(rule: protocol.BetaRule, beta_cap: float) -> list[float]:
    """The registered sweep: sweep_points betas evenly on [0, beta_cap]."""
    return [float(b) for b in ea.beta_sweep(rule, beta_cap)]


def alpha_by_beta(atoms: hazard.Atoms, u: hazard.Draws, target: Any, sd: float,
                  betas: list[float]) -> dict[str, Any]:  # fmt: skip
    """alpha (n, counties, C) refitted per draw at each beta so the today hazard
    reproduces the target in every draw (D-1.3); keyed by repr(beta)."""
    p = fit.picked(atoms, u)
    out = {}
    init = None
    for b in betas:
        res = fit.fit_alpha(p, np.full(u.n, float(b)), target, sd, init=init)
        if res.unconverged.any():
            raise ValueError(f"alpha did not converge at beta {b}")
        out[repr(float(b))] = res.alpha
        init = np.where(np.isfinite(res.alpha), res.alpha, 0.0)
    return out


# The pooled 2-4 unit hazard class (protocol option_class_rule): 3-4 unit options join
# the 2-unit cell, so one alpha per draw serves both classes.
TWO = hazard.CLASSES.index("2-units")
# The smooth rule's method id (protocol methods_default option_rule, A2-M6).
SMOOTH_METHOD = "smooth_max@2.0.0"
THREE_FOUR = hazard.CLASSES.index("3-4 units")


def pool_2_4(atoms: hazard.Atoms) -> hazard.Atoms:
    """The atoms with every 3-4 unit option moved into the 2-unit class cell."""
    cls = np.asarray(atoms.cls).copy()
    cls[cls == THREE_FOUR] = TWO
    return dataclasses.replace(atoms, cls=cls)


def pool_target(target: Any) -> Any:
    """The pooled cell's target: 2-units plus 3-4 units in the 2-unit column, every
    other column 0 (those cells are not refitted here; a zero target is -inf)."""
    t = np.asarray(target, dtype=np.float64)
    out = np.zeros_like(t)
    out[..., TWO] = t[..., TWO] + t[..., THREE_FOUR]
    return out


def pooled_by_beta(atoms: hazard.Atoms, u: hazard.Draws, target: Any, sd: float,
                   betas: list[float]) -> dict[str, Any]:  # fmt: skip
    """The pooled 2-4 unit alpha (n, counties) per draw at each beta, fitted on the
    pooled atoms so their today hazard reproduces the summed target (D-1.3). A cell
    depends on its own atoms and target only, so the other classes are left at 0
    target (not refitted, which saves their Newton work)."""
    by = alpha_by_beta(pool_2_4(atoms), u, pool_target(target), sd, betas)
    return {k: np.asarray(v)[:, :, TWO] for k, v in by.items()}


def smooth_target(target: Any) -> Any:
    """The smooth fit's class targets: 2-units plus 3-4 units in the 2-unit (pooled)
    column, 3-4 units 0, the other classes kept."""
    t = np.array(target, dtype=np.float64, copy=True)
    t[..., TWO] += t[..., THREE_FOUR]
    t[..., THREE_FOUR] = 0.0
    return t


def smooth_by_beta(atoms: hazard.Atoms, u: hazard.Draws, target: Any, sd: float,
                   betas: list[float], chunk: int = 64) -> dict[str, Any]:  # fmt: skip
    """alpha (n, 1, C) under the smooth best-hazard rule (option_class_rule 2.0.0) per
    draw at each beta, on the pooled atoms, so the five-year class units equal 5 x the
    annual target (the quantity the forecast reports, calibration fix 2026-12-07); draws in chunks (each draw is solved on
    its own, so chunks give the same alpha), warm-started from the previous beta."""
    t = np.asarray(target, dtype=np.float64)
    if t.ndim != 2 or t.shape[0] != 1:
        raise ValueError("the smooth fit takes one county's target (1, classes)")
    tt = smooth_target(t)[0]
    pooled = pool_2_4(atoms)
    keys = [repr(float(b)) for b in betas]
    out = {k: np.full((u.n, 1, len(hazard.CLASSES)), np.nan) for k in keys}
    for lo in range(0, u.n, chunk):
        idx = np.arange(lo, min(lo + chunk, u.n))
        p = smooth.prepare(pooled, draws_subset(u, idx))
        init = None
        for k, b in zip(keys, betas, strict=True):
            r = smooth.fit_alpha(p, float(b), tt, sd, init=init, five=True)
            out[k][idx, 0, :] = r.alpha
            init = r.alpha
    return out


def smooth_e0(pair: fit.CapacityPair, mask: Any, u: hazard.Draws, by: dict[str, Any],
              sd: float, h0_sqft: float, sqft: float,
              chunk: int = 64) -> dict[str, Any]:  # fmt: skip
    """The e0 diagnostic under the smooth rule at each beta (not registered, D-1.39):
    e, capacity bound and option switch on the treated atoms, draws in chunks."""
    sub = ea.subset(pair, mask)
    base, plus = pool_2_4(sub.base), pool_2_4(sub.plus)
    out = {}
    for k, alpha in by.items():
        b = float(k)
        tot = np.zeros(3)
        for lo in range(0, u.n, chunk):
            idx = np.arange(lo, min(lo + chunk, u.n))
            uc = draws_subset(u, idx)
            a = np.asarray(alpha)[idx, 0, :]
            pb = smooth.prepare(base, uc)
            tot += [
                smooth.five_year_total(pb, a, b, sd).sum(),
                smooth.five_year_total(smooth.prepare(plus, uc), a, b, sd).sum(),
                smooth.five_year_total(smooth.held(pb, plus), a, b, sd).sum(),
            ]
        t0, t1, th = (tot / u.n).tolist()
        if min(h0_sqft + sqft * t for t in (t0, t1, th)) <= 0:
            # Step 2 E: no treated floor-area stock and no units, so e is undefined
            out[k] = {"e": None, "capacity_bound": None, "option_switch": None,
                      "u0_five_year": t0, "u1_five_year": t1,
                      "reason": "no treated floor-area stock (h0 0) and no five-year "
                                "units, so e is undefined"}  # fmt: skip
            continue
        r = smooth.e_of(t0, t1, th, h0_sqft, sqft)
        out[k] = {"e": r.e, "capacity_bound": r.capacity_bound,
                  "option_switch": r.e - r.capacity_bound,
                  "u0_five_year": r.u0, "u1_five_year": r.u1}  # fmt: skip
    return out


def _rows(alpha: Any) -> list[list[float]]:
    rows: list[list[float]] = np.asarray(alpha, dtype=np.float64)[:, 0, :].tolist()
    return rows


HELD_OUT_LABEL = (
    "held out of the pool (validation fold, protocol validation_rule): shock sd, "
    "shares and beta cap from the training counties"
)


def assemble(*, county: str, by_beta: dict[str, Any], pooled: dict[str, Any],
             smooth_by: dict[str, Any],
             seed: int, points: int,
             shock_sd: float, shock_sd_by_class: list[float],
             target_new_plat: list[float], nb_k: list[float], upb: list[float],
             rho_y: dict[str, Any], e_prior_high: float, data_lock_sha: str,
             code_sha: str, years: Any = YEARS,
             pool: Any = None, own_shock_sd: float | None = None,
             held_out: bool = False, extra_labels: Sequence[str] = (),
             extra_notes: dict[str, str] | None = None,
             ) -> fitted.Fitted:  # fmt: skip
    """The real Fitted record (planted False): alpha_draws = the beta 0 rows. pool
    (b2p.fit_pool.Pool, stage 2) sets the shared shock sd label, the shares and the
    fit counties; None is the one-county file, unchanged."""
    from b2p import fit_pool

    # held_out (Step 2 E, a validation fold): the county is refitted under a pool of
    # its fold's training counties, which it is not one of; its file lists them with
    # it and says so (fit_counties must hold the file's own county).
    pooled_run = pool is not None and (len(pool.counties) > 1 or held_out)
    counties = sorted({*pool.counties, county}) if pooled_run else [county]
    zero = by_beta[repr(0.0)]
    c = hazard.CLASSES
    mean0 = np.nanmean(np.where(np.isfinite(zero), zero, np.nan), axis=0)[0]
    return fitted.Fitted(
        county_fips=county,
        alpha={county: {k: float(mean0[i]) for i, k in enumerate(c)}},
        e_to_beta=[(0.0, 0.0), (float(e_prior_high), 0.0)],
        shock_sd=float(shock_sd),
        nb_k=dict(zip(c, [float(x) for x in nb_k], strict=True)),
        upb=dict(zip(c, [float(x) for x in upb], strict=True)),
        rho_y={
            "pooled": float(rho_y["pooled"]),
            "by_class": dict(
                zip(c, [float(x) for x in rho_y["by_class"]], strict=True)
            ),
        },  # fmt: skip
        methods={fit.DEFAULT_RULE: METHOD_LABEL, SMOOTH_METHOD: fitted.SMOOTH_LABEL},
        labels=[
            fit_label(years, county),
            "e_to_beta is flat: the registered beta rule is point 0",
            *(
                [
                    f"pooled fit of {len(pool.counties)} counties (pool_rule "
                    f"{pool.pool_rule})"
                ]
                if pooled_run
                else []
            ),
            *([f"{HELD_OUT_LABEL} {', '.join(pool.counties)}"] if held_out else []),
            *extra_labels,
        ],  # fmt: skip
        data_lock_sha=data_lock_sha,
        code_sha=code_sha,
        alpha_draws={county: _rows(zero)},
        draws_seed=int(seed),
        draws_points=int(points),
        shock_shares=[float(x) for x in pool.shares] if pooled_run else [0.0, 0.0, 1.0],
        shock_shares_label=(
            fit_pool.SHARES_LABEL if pooled_run else fitted.SHARES_ONE_COUNTY
        ),
        fit_counties=counties,
        new_plat_units_per_year=[float(x) for x in target_new_plat],
        new_plat_label=fitted.NEW_PLAT_LABEL,
        shock_sd_label=(
            fit_pool.SD_LABEL
            if pooled_run
            else "estimate: pooled method of moments over the fit years (D-1.23)"
        ),
        notes=(
            {"own_shock_sd": repr(float(own_shock_sd)), "beta_cap": fit_pool.CAP_LABEL}
            if pooled_run and own_shock_sd is not None
            else {"beta_cap": fit_pool.CAP_LABEL}  # D4: no own sd to note
            if pooled_run
            else {}
        )
        | ({"held_out_of_pool": json.dumps(list(pool.counties))} if held_out else {})
        | dict(extra_notes or {}),
        shock_sd_by_class=[float(x) for x in shock_sd_by_class],
        shock_sd_by_class_label=fitted.SHOCK_BY_CLASS_LABEL,
        planted=False,
        alpha_draws_by_beta={k: {county: _rows(v)} for k, v in by_beta.items()},
        beta_sweep_label=fitted.SWEEP_LABEL,
        alpha_pooled_2_4_by_beta={
            k: {county: np.asarray(v, dtype=np.float64)[:, 0].tolist()}
            for k, v in pooled.items()
        },  # fmt: skip
        pooled_2_4_label=fitted.POOLED_LABEL,
        alpha_smooth_by_beta={k: {county: _rows(v)} for k, v in smooth_by.items()},
        smooth_label=fitted.SMOOTH_LABEL,
    )


def wp3_checked(
    share: Any, k: Any, rho_by_class: Any
) -> tuple[list[float], list[float]]:
    """Return nb_k and rho_y by class for the fitted file, refusing (ValueError) any
    value the fit could not compute instead of storing 0 unstamped (V20-overlap): a
    non-finite s_exist share in a used fit year, an NB dispersion with no cells, or
    a lag-1 correlation with no residual variance. k <= 0 stays the documented
    Poisson 0 (fit_inputs.NB_NOTE)."""
    share, k, rho = (np.asarray(x, dtype=np.float64) for x in (share, k, rho_by_class))
    if not np.isfinite(share).all():
        raise ValueError(
            "refused: an s_exist share is NOT FOUND in a used fit year; nb_k would "
            "count its buildings as 0"
        )
    for name, values in (("nb_k", k), ("rho_y", rho)):
        bad = [hazard.CLASSES[i] for i in np.flatnonzero(~np.isfinite(values))]
        if bad:
            raise ValueError(
                f"refused: {name} is NOT FOUND for class {', '.join(bad)} (no fit-year "
                "cells or no residual variance); it would be stored as 0"
            )
    return [max(float(x), 0.0) for x in k], [float(x) for x in rho]


# D3 (team lead 2026-12-03, pool_rule 1.1.0): a class with no fit-year cells (no
# BPS building of it in any fit year) has no NB dispersion or lag-1 correlation of
# its own. Stage 1 stores NaN (NOT FOUND); the pool measures the class value from
# the counties that have it and stage 2 takes it; with no such county, Poisson 0
# and rho 0, labelled.
CLASS_POOLED_LABEL = (
    "estimate (team lead 2026-12-03, D3, pool_rule 1.1.0): {name} of class {cls} "
    "NOT FOUND for this county (no fit-year cells); the pool's value from the fit "
    "counties that have the class (weighted by their fit-year BPS buildings)"
)
CLASS_ZERO_LABEL = (
    "estimate (team lead 2026-12-03, D3, pool_rule 1.1.0): {name} of class {cls} "
    "NOT FOUND for this county and every fit county; 0 (Poisson, no correlation)"
)
STAGE1_PENDING_LABEL = (
    "{name} of class {cls} NOT FOUND for this county (no fit-year cells); stored NaN "
    "at stage 1, the pool fills it at stage 2 (team lead 2026-12-03, D3)"
)
# D4 (team lead 2026-12-03, pool_rule 1.1.0): a county whose own shock sd cannot be
# measured (a fit year with a zero target in every class) runs stage 1 at sd 0; the
# pool leaves it out of the shared sd (fit_pool.pool), and stage 2 refits it at the
# shared sd like every county.
OWN_SD_NOT_FOUND = "own_shock_sd_not_found"
OWN_SD_LABEL = (
    "estimate (team lead 2026-12-03, D4, pool_rule 1.1.0): this county's own shock "
    "sd is NOT FOUND (no draw has a fitted alpha in two or more fit years of a class "
    "with a target); stage 1 ran at sd 0 and the pool leaves it out of the shared sd"
)


def wp3_values(
    share: Any, k: Any, rho_by_class: Any, pool: Any = None
) -> tuple[list[float], list[float], list[str]]:
    """Return nb_k and rho_y by class and their labels (D3). A non-finite s_exist
    share in a used fit year is still refused (D2 fills every gap before). A NaN
    class value (no fit-year cells) is NaN at stage 1 (pool None, labelled pending),
    the pool's class value at stage 2 when it has one, else 0, labelled; k <= 0
    stays the documented Poisson 0 (fit_inputs.NB_NOTE). A county with every class
    measured gets wp3_checked's values and no label."""
    share, k, rho = (np.asarray(x, dtype=np.float64) for x in (share, k, rho_by_class))
    if not np.isfinite(share).all():
        raise ValueError(
            "refused: an s_exist share is NOT FOUND in a used fit year; nb_k would "
            "count its buildings as 0"
        )
    labels: list[str] = []
    out: dict[str, list[float]] = {}
    pooled = {
        "nb_k": dict(getattr(pool, "nb_k_by_class", {}) or {}),
        "rho_y": dict(getattr(pool, "rho_y_by_class", {}) or {}),
    }
    for name, values in (("nb_k", k), ("rho_y", rho)):
        row = []
        for i, cls in enumerate(hazard.CLASSES):
            x = float(values[i])
            if math.isfinite(x):
                row.append(max(x, 0.0) if name == "nb_k" else x)
            elif pool is None:
                row.append(math.nan)
                labels.append(STAGE1_PENDING_LABEL.format(name=name, cls=cls))
            elif cls in pooled[name]:
                row.append(float(pooled[name][cls]))
                labels.append(CLASS_POOLED_LABEL.format(name=name, cls=cls))
            else:
                row.append(0.0)
                labels.append(CLASS_ZERO_LABEL.format(name=name, cls=cls))
        out[name] = row
    return out["nb_k"], out["rho_y"], labels


def _wp3_inputs(
    cur: Path, tg: fi.Target, fit_years: Any = YEARS, county: str = FIPS,
    pool: Any = None,
) -> dict[str, Any]:  # fmt: skip
    """NB k, units per building and rho_y as WP3 measured them
    (tools/v20_fit_inputs); D3 fills a class with no fit-year cells (wp3_values)."""
    # the fit years only (calibration fix 2026-12-07): the lag-1 share of year y reads
    # the {y-1}F roll whether or not y-1 is a fit year, so no earlier year is read
    years = tuple(int(y) for y in fit_years)
    co = county_of(county)[0]
    se = fi.read_s_exist(cur / f"nal-dor/co_no={co}/part.parquet",
                         cur / f"parcels-mapdata-dor/co_no={co}/part.parquet",
                         years=years)  # fmt: skip
    bps = fi.read_bps(cur / "permits-bps/permits-bps.parquet", county, years=years)
    al = bps.all_rows
    cols = (al["year"], al["county_fips"], al["structure"], al["bldgs"], al["units"])
    up = fi.units_per_building(*cols, states.active().county_region,
                               last_year=int(fit_years[-1]))  # fmt: skip
    i = up.counties.index(county)
    use = [years.index(y) for y in tg.years]
    bldgs = bps.bldgs[use]
    lag1 = next(x for x in se.rows if x.lag == 1)
    share1 = fi.gap_filled(lag1, bps.units)[0][use]  # D2, as the target reads it
    # Step 2 E: a class with no BPS buildings in a year has no share to read (0 / 0)
    # and nothing to count: 0, exact. A NaN share where BPS counts buildings is
    # filled by D2 above (gap_filled); wp3_checked still refuses any NaN left.
    # Alachua's shares are all finite (unchanged).
    share1 = np.where((bldgs == 0) & ~np.isfinite(share1), 0.0, share1)
    obs = bldgs * share1
    with np.errstate(divide="ignore", invalid="ignore"):
        mean_b = np.where(up.value[i] > 0, tg.mean / up.value[i], np.nan)
    nb = fi.nb_dispersion(obs, mean_b)
    rho = fi.rho_y(tg.per_year - tg.mean[None])
    nb_k, by_class, labels = wp3_values(share1, nb.k, rho.by_class, pool)
    return {"nb_k": nb_k, "upb": [float(x) for x in up.value[i]],
            "rho_y": {"pooled": rho.pooled, "by_class": by_class},
            "labels": labels}  # fmt: skip


def _code_sha() -> str:
    # V21: through b2p.io.spawn (posix_spawn, make lint's spawn rules); git -C, as
    # spawn takes no cwd.
    out = b2p_io.spawn(["git", "-C", str(REPO), "rev-parse", "HEAD"], timeout=60,
                       check=True)  # fmt: skip
    return out.stdout.decode().strip()


def targets(
    years: Any = YEARS, county: str = FIPS, cur: Path | None = None
) -> tuple[fi.Target, fi.H0]:
    """The county's fit target and H0 from the current data (cur, default
    data_dir()/current)."""
    cur = cur or data_dir() / "current"
    co = county_of(county)[0]
    # the fit years only (calibration fix 2026-12-07): the target, the new-plat line and
    # the D2 pooled share read the same years as the fit and the ceiling (2021-2025 for
    # the forward run); the lag-1 share of year y still reads the {y-1}F roll
    ys = tuple(int(y) for y in years)
    nal = cur / f"nal-dor/co_no={co}/part.parquet"
    pins = cur / f"parcels-mapdata-dor/co_no={co}/part.parquet"
    se = fi.read_s_exist(nal, pins, years=ys)
    bps = fi.read_bps(cur / "permits-bps/permits-bps.parquet", county, years=ys)
    r = next(x for x in se.rows if x.lag == 1)
    share, filled = fi.gap_filled(r, bps.units)  # D2 (team lead 2026-12-03)
    tg = fi.fit_target(bps.units, share, years=ys, found=r.found)
    tg = tg._replace(filled=tuple(filled))
    h = fi.read_h0(cur / f"housing-units-pep/co_no={co}/part.parquet", years=tg.years)
    return tg, h


def year_pair(spec: list[str], rule: ea.CellRule, co_no: int = 11) -> dict[str, Any]:
    """The year's today pair and its treated-cell area (ea.year_area) of county
    co_no (default 11, Alachua)."""
    base_run, plus_run, data = Path(spec[0]), Path(spec[1]), Path(spec[2])
    whole = fit.capacity_pair(base_run, plus_run, data)
    aset = run_atoms(base_run, data, group=False)
    if aset.lot is None:
        raise ValueError("the pair needs ungrouped atoms")
    rows = whole.rows or []
    today = np.array([(r.scenario, r.side) == ("today", "today") for r in rows])
    keep = today[np.asarray(whole.base.row)]
    ids = pq.read_table(base_run / "today.parquet", columns=["parcel_id"])
    n = ids.num_rows // len(RUN_OPTIONS)
    pid = pc.cast(ids.column("parcel_id"), "string").combine_chunks().slice(0, n)
    atom_pid = pid.take(np.asarray(aset.lot)[keep]).to_pylist()
    pair = fy.today_only(whole)
    tr = ea.treated(pair.base, pair.plus)
    part = f"co_no={co_no}"
    pts = pq.read_table(layer_dir("parcels-fgio", data) / part / "part.parquet",
                        columns=["parcel_id", "lon", "lat"])  # fmt: skip
    cols = ["parcel_id", "no_res_unts", "tot_lvg_area", "dor_uc"]
    nal = pq.read_table(layer_dir("nal-dor", data) / part / "part.parquet",
                        columns=cols)  # fmt: skip
    lon = pts.column("lon").to_numpy(zero_copy_only=False).astype(float)
    lat = pts.column("lat").to_numpy(zero_copy_only=False).astype(float)
    area = ea.year_area(
        atom_parcels=atom_pid, treated=tr,
        parcel_ids=pts.column("parcel_id").to_pylist(), lon=lon, lat=lat,
        nal_ids=nal.column("parcel_id").to_pylist(),
        nal_units=nal.column("no_res_unts").to_pylist(),
        nal_area=nal.column("tot_lvg_area").to_pylist(),
        nal_use=nal.column("dor_uc").to_pylist(), rule=rule,
    )  # fmt: skip
    return {"pair": pair, "area": area, "treated": int(tr.sum())}


def keep_live(pair: fit.CapacityPair) -> tuple[fit.CapacityPair, Any]:
    live = np.asarray(pair.base.valid).any(axis=1) | np.asarray(pair.plus.valid).any(1)
    return ea.subset(pair, live), live


def draws_subset(u: hazard.Draws, idx: Any) -> hazard.Draws:
    names = ("cost", "premium", "cap_rate", "k", "rate", "ltc", "wind", "alpha",
             "shock", "beta", "alpha_adu")  # fmt: skip
    out = {n: np.asarray(getattr(u, n))[idx] for n in names}
    # V21 merge: the for-sale cost stack and r_dev (V21 WP2) are per draw too
    for n in ("cost_fs", "r_dev"):
        if getattr(u, n) is not None:
            out[n] = np.asarray(getattr(u, n))[idx]
    return dataclasses.replace(u, **out)


def pooled_shock(pairs: list[fit.CapacityPair], full: fit.CapacityPair, u: hazard.Draws,
           tg: fi.Target) -> tuple[float, list[float]]:  # fmt: skip
    """D-1.23 pooled shock sd at beta 0 and sd 0 (fit_inputs.SHOCK_POOLED_NOTE): each
    year's alpha on its own atoms against its own target, minus the pooled alpha."""
    beta0 = np.zeros(u.n)
    pooled = fit.fit_alpha(fit.picked(full.base, u), beta0, tg.mean, 0.0).alpha
    offs = []
    for y, p in enumerate(pairs):
        a = fit.fit_alpha(fit.picked(p.base, u), beta0, tg.per_year[y], 0.0).alpha
        with np.errstate(invalid="ignore"):
            offs.append(
                np.where(np.isfinite(a) & np.isfinite(pooled), a - pooled, np.nan)
            )
    off = np.stack(offs)
    c = len(hazard.CLASSES)
    var = np.full((u.n, c), np.nan)
    for k in range(c):
        for d in range(u.n):
            x = off[:, d, :, k]
            x = x[np.isfinite(x)]
            if x.size >= 2:
                var[d, k] = float(np.var(x, ddof=1))
    w = tg.mean.sum(axis=0)
    by = [float(np.mean(np.sqrt(var[np.isfinite(var[:, k]), k])))
          if np.isfinite(var[:, k]).any() else math.nan for k in range(c)]  # fmt: skip
    per = []
    for d in range(u.n):
        ok = np.isfinite(var[d]) & (w > 0)
        if ok.any():
            per.append(math.sqrt(float((w[ok] * var[d, ok]).sum() / w[ok].sum())))
    if not per:
        return math.nan, by  # build refuses it at stage 1 (Step 2 E)
    return float(np.mean(per)), by


def _sqft(s: Any) -> float:
    raw = next(a.value for a in s.assumptions if a.key == "unit_sqft_multi")
    if not isinstance(raw, int | float) or isinstance(raw, bool):
        raise ValueError("unit_sqft_multi must be a number")
    return float(raw)


def _smooth_info(by: dict[str, Any], t: Any) -> dict[str, Any]:
    """Per beta and live class: mean and sd of alpha over the fitted draws, the
    fitted and unfit draw counts."""
    out: dict[str, Any] = {}
    for k, v in by.items():
        a = np.asarray(v, dtype=np.float64)[:, 0, :]
        row = {}
        for c, name in enumerate(hazard.CLASSES):
            if t[c] <= 0:
                continue
            ok = np.isfinite(a[:, c])
            row[name] = {"mean": float(a[ok, c].mean()) if ok.any() else math.nan,
                         "sd": (float(a[ok, c].std(ddof=1)) if ok.sum() > 1
                                else math.nan),
                         "fitted_draws": int(ok.sum()),
                         "unfit_draws": int((~ok).sum())}  # fmt: skip
        out[k] = row
    return out


def _pooled_info(pooled: dict[str, Any]) -> dict[str, Any]:
    """Mean pooled alpha over the fitted draws and the fitted draw count per beta."""
    out = {}
    for k, v in pooled.items():
        a = np.asarray(v, dtype=np.float64)[:, 0]
        ok = np.isfinite(a)
        out[k] = {"mean": float(a[ok].mean()) if ok.any() else math.nan,
                  "fitted_draws": int(ok.sum()), "draws": int(a.size)}  # fmt: skip
    return out


def build(
    spec: dict[str, list[str]],
    years: Any = YEARS,
    county: str = FIPS,
    pool: Any = None,
    held_out: bool = False,
) -> tuple[fitted.Fitted, dict[str, Any]]:
    """Measure everything the real file of county (FIPS, default Alachua) holds from
    its fit-year pairs: the draws at the registered beta point, the pooled shock sd,
    beta_cap, alpha per draw at each sweep beta (stacked fit-year atoms 1/Y), the
    new-plat line and the WP3 inputs. pool (b2p.fit_pool.Pool, stage 2) fixes the
    shock sd, the shares and the beta cap shared by the pooled counties (protocol
    pool_rule); the county's own sd is still measured and kept in notes. held_out
    (Step 2 E, a leave-county-out or leave-region-out fold): the county is refitted
    under the pool of its fold's training counties, which must not hold it."""
    missing = [y for y in years if str(y) not in spec]
    if missing:
        raise ValueError(f"the pairs file has no fit-year pair for {missing}")
    t0 = time.perf_counter()
    s = load_assumptions(ASSUMPTIONS)
    seed = simulation_settings(s)[1]
    rule = ea.cell_rule()
    brule = protocol.beta_rule()
    prior = protocol.e_prior()
    co_no = county_of(county)[0]
    if pool is not None:
        if (county in pool.counties) == held_out or list(years) != list(pool.years):
            raise ValueError(
                f"the pool is of {pool.counties} on fit years "
                f"{pool.years}, not {county} on {list(years)}"
            )
        if (seed, hd.POINTS) != (pool.draws_seed, pool.draws_points):
            raise ValueError("the pool's draws differ from the assumption set's")
    tg, _ = targets(years, county)
    ys = [year_pair(spec[str(y)], rule, co_no) for y in years]
    full_k, live = keep_live(fy.stack([y["pair"] for y in ys]))
    if full_k.base.size == 0:
        raise ValueError(
            f"refused: county {county} has no live atom in fit years {list(years)} "
            "(no parcel option passes eligibility in any year), so it cannot be "
            "fitted; read the fit-year stores' eligibility reasons"
        )
    kw: dict[str, Any] = {"counties": [county], "seed": seed,
                          "e_ppf": protocol.e_ppf(prior), "beta": brule.point,
                          "shares": (0.0, 0.0, 1.0)}  # fmt: skip
    u0 = hd.build(s, shock_sd=0.0, **kw).u
    own, sd_by = pooled_shock([keep_live(y["pair"])[0] for y in ys], full_k, u0, tg)
    # D4 (team lead 2026-12-03): no own sd -> stage 1 at sd 0, left out of the pool
    own_nf = not math.isfinite(own)
    sd = (0.0 if own_nf else own) if pool is None else float(pool.shock_sd)
    if pool is not None:
        kw["shares"] = tuple(float(x) for x in pool.shares)
    u = hd.build(s, shock_sd=sd, **kw).u
    bcap = fit.beta_cap(full_k.base, u) if pool is None else float(pool.beta_cap)
    betas = sweep_betas(brule, bcap)
    t1 = time.perf_counter()
    by = alpha_by_beta(full_k.base, u, tg.mean, sd, betas)
    t2 = time.perf_counter()
    pooled = pooled_by_beta(full_k.base, u, tg.mean, sd, betas)
    t3 = time.perf_counter()
    protocol.option_rule()  # the registered smooth rule, before its fit
    sm = smooth_by_beta(full_k.base, u, tg.mean, sd, betas)
    t4 = time.perf_counter()
    in_cell = np.concatenate([y["area"].in_cell for y in ys])
    h0 = float(np.mean([y["area"].h0_sqft for y in ys]))
    e0s = smooth_e0(full_k, in_cell[live], u, sm, sd, h0, _sqft(s))
    t5 = time.perf_counter()
    wp3 = _wp3_inputs(data_dir() / "current", tg, years, county, pool)
    f = assemble(county=county, by_beta=by, pooled=pooled, smooth_by=sm, seed=seed,
                 points=hd.POINTS, shock_sd=sd,
                 shock_sd_by_class=sd_by, target_new_plat=tg.new_plat[0].tolist(),
                 nb_k=wp3["nb_k"], upb=wp3["upb"], rho_y=wp3["rho_y"],
                 e_prior_high=prior.params["high"],
                 data_lock_sha=current_lock_sha(lock_path()),
                 code_sha=_code_sha(), years=years,
                 pool=pool, own_shock_sd=None if own_nf else own,
                 held_out=held_out,
                 extra_labels=[*_gap_labels(tg), *wp3["labels"],
                               *([OWN_SD_LABEL] if own_nf else [])],
                 extra_notes={OWN_SD_NOT_FOUND: OWN_SD_LABEL} if own_nf else {},
                 )  # fmt: skip
    info = {"beta_cap": bcap, "betas": betas, "shock_sd": sd, "draws": int(u.n),
            "atoms_kept": int(full_k.base.size), "unfit_cells_at_0": int(
                np.isnan(by[repr(0.0)]).any(axis=0).sum()),
            "pooled_2_4": _pooled_info(pooled),
            "smooth": _smooth_info(sm, smooth_target(tg.mean)[0]),
            "smooth_e0_diagnostic": e0s,
            "seconds": {"prepare": round(t1 - t0, 1),
                        "alpha_sweep": round(t2 - t1, 1),
                        "pooled_sweep": round(t3 - t2, 1),
                        "smooth_sweep": round(t4 - t3, 1),
                        "smooth_e0": round(t5 - t4, 1)}}  # fmt: skip
    return f, info


def _gap_labels(tg: fi.Target) -> list[str]:
    """The D2 label of a county whose s_exist had gap cells (none for Alachua)."""
    if not tg.filled:
        return []
    cells = ", ".join(f"{y} {c}" for y, _, c in tg.filled)
    return [fi.GAP_SHARE_NOTE.format(cells=cells, no_built=fi.NO_BUILT_NOTE)]


def cli(args: argparse.Namespace) -> int:
    t0 = time.perf_counter()
    spec = json.loads(Path(args.pairs).read_text(encoding="utf-8"))
    from b2p import fit_pool

    pool_path = getattr(args, "pool", None)
    pool = fit_pool.read_pool(pool_path) if pool_path else None
    f, info = build(spec, tuple(getattr(args, "years", None) or YEARS),
                    getattr(args, "county", None) or FIPS, pool)  # fmt: skip
    out = fitted.write(f, args.out or fitted.FITTED)
    info["file"] = str(out)
    info["wall_s"] = round(time.perf_counter() - t0, 1)
    print(json.dumps(info, indent=1, default=str))
    return 0
