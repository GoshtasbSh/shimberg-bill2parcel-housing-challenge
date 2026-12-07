"""This module runs the Alachua 2.x rolling-origin backtest as a DIAGNOSTIC (lead
decision 2026-11-22; 06-DESIGN D-1.8, D-4.8 (0), D-1.38): per origin t it forecasts the
year-t BPS buildings per class from the origin's atoms and its fit on years <= t-1,
and scores coverage, randomized PIT and CRPS against the 5-year persistence ensemble
with the registered b2p.passrule statistics. It is never the sealed read and never sets
a stamp: the sealed read stays for Phase S, statewide. Session V20-rolling made it.
"""

from __future__ import annotations

from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import numpy as np
from scipy import stats  # type: ignore[import-untyped]

from b2p import analyses, hazard, passrule, smooth

Array = np.ndarray
C = len(hazard.CLASSES)
TWO, THREE_FOUR = 1, 2

# Every output carries this label (lead decision 2026-11-22). Origins other than 2024
# have no prior-year NAL roll (only NAL 2023F was fetched, V15), so their attributes are
# the current roll rolled back (estimate); each origin also carries its own
# vintage_build-style sample label.
DIAGNOSTIC_LABEL = (
    "diagnostic, not sealed; origins before 2024 pseudo-out-of-sample "
    "(prior-year NAL NOT FOUND)"
)
# The 2.x fitted file f3349e13 fits alpha on BPS 2016-2019 (D-1.3), so any window that
# overlaps those years only checks the fit against its own targets.
FIT_YEARS_2X = (2016, 2019)
IN_SAMPLE_2X = "in-sample for 2.x: the fit years are 2016-2019, not a backtest"
BLOCKS = {"2020-21": (2020, 2021), "2022-25": (2022, 2023, 2024, 2025)}
PERSISTENCE_YEARS = 5  # protocol pass_rule.persistence.years_before_origin
# The NegBin size used for a Poisson class (nb_k <= 0): the variance excess k mu^2 is
# below 1e-6 mu^2 there (as b2p.passrule_sim.POISSON_K).
POISSON_SIZE = 1e6
# The cdf must reach 1 within this tail mass; a predictive wider than MAX_UPTO counts
# is refused rather than truncated.
TAIL = 1e-9
MAX_UPTO = 2_000_000


def nb_size(nb_k: float) -> float:
    """Return the NegBin size of passrule.nb_mixture_cdf from the fitted nb_k.
    fit_inputs.nb_dispersion stores k = 1 / r with r the NegBin size (NB_NOTE): the
    moment estimate sum((y - mu)^2 - y) / sum(mu^2), so the variance is mu + k mu^2
    and the size is 1 / k. k <= 0 or not finite is Poisson (POISSON_SIZE)."""
    k = float(nb_k)
    return 1.0 / k if np.isfinite(k) and k > 0 else POISSON_SIZE


def class_forecast(
    atoms: hazard.Atoms, u: hazard.Draws, alpha: Array, sd: float, new_plat: Array,
) -> Array:  # fmt: skip
    """Return the expected annual units per draw and class (n, C) at beta 0: the
    smooth rule's five-year class units on the origin's atoms over 5 (the quantity the
    fit calibrates, calibration fix 2026-12-07) plus the new-plat line.

    The fit pools the 2-unit and 3-4 unit options (fit_write.pool_2_4; alpha column 2
    holds the pooled intercept, column 3 is -inf). Giving the 3-4 options the pooled
    intercept on the unpooled atoms leaves every log-sum-exp and softmax share as the
    fit has them, so the two classes add to the pooled units, split by option class.
    """
    a = np.array(alpha, dtype=np.float64, copy=True)
    a[:, THREE_FOUR] = a[:, TWO]
    units, _ = smooth.class_units(smooth.prepare(atoms, u), a, 0.0, sd, five=True)
    return np.asarray(units) / 5.0 + np.asarray(new_plat, dtype=np.float64)[None, :]


def cap(units: Array, ceiling: float | None) -> Array:
    """Scale each draw's classes down in proportion where their sum is above the
    origin's annual demand ceiling (D-1.14, runs.origin_ceiling_bases); a draw at or
    below it, or no ceiling (None), is unchanged. The proportional split is an
    estimate: the engine caps the total only (methods.bebr_identity)."""
    if ceiling is None:
        return units
    total = units.sum(axis=1, keepdims=True)
    with np.errstate(divide="ignore", invalid="ignore"):
        f = np.where(total > ceiling, ceiling / total, 1.0)
    return np.asarray(units * f)


@dataclass(frozen=True)
class CellScore:
    pit: float
    covered: bool
    crps_model: float
    crps_persistence: float
    upto: int
    # Step 2 session D (protocol validation_rule): the predictive median buildings
    # and its MASE-scaled absolute error (None when the naive scale is 0)
    median: int = 0
    scaled_error: float | None = None


# MASE (Hyndman and Koehler 2006, section 3; analysis mase_vs_naive): the point
# forecast is the predictive median (the absolute-error point), the naive in-sample
# scale the mean absolute one-year change of the 5 BPS years before the origin (the
# persistence window). Step 2 session D, protocol validation_rule.
MASE_NOTE = (
    "MASE vs the naive forecast (Hyndman and Koehler 2006, section 3): predictive "
    "median buildings, scaled by the mean absolute one-year change of the 5 BPS years "
    "before the origin; a cell whose 5 years are constant has no scale and is not "
    "counted; diagnostic only, never the gate"
)


def predictive_median(f: Array) -> int:
    """Return the smallest count whose cdf is at least 0.5 (f the cdf at 0..upto,
    which reaches 1 within TAIL)."""
    hit = np.flatnonzero(np.asarray(f) >= 0.5)
    if hit.size == 0:
        raise ValueError("the predictive cdf never reaches 0.5 within upto")
    return int(hit[0])


def scaled_error(y: int, point: int, members: Sequence[int]) -> float | None:
    """Return |y - point| over the naive scale of members (analyses.mase on one
    cell), None when members are constant (scale 0)."""
    try:
        return analyses.mase(np.array([y]), np.array([point]), np.asarray(members))
    except ValueError:
        return None


def _upto(means: Array, size: float, y: int, members: Sequence[int]) -> int:
    top = float(np.max(means)) if np.size(means) else 0.0
    tail = 0
    if top > 0:
        tail = int(stats.nbinom.ppf(1.0 - TAIL, size, size / (size + top))) + 1
    upto = max(tail, int(y), int(max(members)), 1)
    if upto > MAX_UPTO:
        raise ValueError(f"predictive needs {upto} counts, above MAX_UPTO {MAX_UPTO}")
    return upto


def score_cell(
    units_draws: Array, *, nb_k: float, upb: float, y: int, members: Sequence[int],
    rng: np.random.Generator,
) -> CellScore:  # fmt: skip
    """Score one origin x class cell (D-4.8 (0)): buildings ~ the equal-weight mixture
    over draws of NegBin(units_d / upb, size 1 / nb_k); y the observed year-t buildings,
    members the persistence ensemble (observed buildings of the 5 years before t, no
    NegBin noise). CRPS is in units (buildings x upb), as passrule.crps_units."""
    means = np.asarray(units_draws, dtype=np.float64) / float(upb)
    size = nb_size(nb_k)
    upto = _upto(means, size, y, members)
    f = passrule.nb_mixture_cdf(means, size, upto)
    u = float(passrule.randomized_pit(f, np.array([int(y)]), rng)[0])
    fp = passrule.empirical_cdf(np.asarray(members, dtype=int), upto)
    med = predictive_median(f)
    return CellScore(
        pit=u,
        covered=bool(passrule.covered80(np.array([u]))[0]),
        crps_model=passrule.crps_units(f, int(y), float(upb)),
        crps_persistence=passrule.crps_units(fp, int(y), float(upb)),
        upto=upto,
        median=med,
        scaled_error=scaled_error(int(y), med, members),
    )


def read_counts(path: Path, fips: str, years: Iterable[int]) -> dict[int, Array]:
    """Return per year the county's BPS buildings per class (C ints, CLASSES order); a
    class or year without a row counts 0 (as passrule_sim.fit_cells)."""
    import duckdb

    from b2p.fit_inputs import STRUCTURE_CLASS

    yrs = sorted(int(y) for y in years)
    if not yrs:
        raise ValueError("read_counts: no years asked for")
    out = {y: np.zeros(C, dtype=np.int64) for y in yrs}
    con = duckdb.connect()
    try:
        got = con.execute(
            "SELECT year, structure, sum(bldgs) FROM read_parquet(?) "
            "WHERE county_fips = ? AND year BETWEEN ? AND ? GROUP BY ALL",
            [str(path), str(fips), yrs[0], yrs[-1]],
        ).fetchall()
    finally:
        con.close()
    for year, structure, n in got:
        c = STRUCTURE_CLASS.get(str(structure))
        if c is not None and int(year) in out:
            out[int(year)][c] = int(round(float(n)))
    return out


def persistence(counts: Mapping[int, Array], origin: int) -> Array:
    """Return the persistence ensemble of origin t: the observed buildings of years
    t-5 to t-1, (5, C); a missing year is refused, never filled."""
    years = list(range(origin - PERSISTENCE_YEARS, origin))
    missing = [y for y in years if y not in counts]
    if missing:
        raise ValueError(f"persistence of origin {origin} needs BPS years {missing}")
    return np.stack([counts[y] for y in years])


@dataclass(frozen=True)
class Forecast:
    """One origin's forecast: units (n, C) expected annual units per draw and class
    (new plats and the origin ceiling included), nb_k and upb per class from the
    origin's fit on years <= t-1, and the origin's sample label (D-1.38)."""

    units: Array
    nb_k: Array
    upb: Array
    sample_label: str


def score_origin(
    origin: int, fc: Forecast, counts: Mapping[int, Array], rng: np.random.Generator
) -> dict[str, Any]:
    """Score every class cell of one origin, in CLASSES order (the PIT draws follow
    that order). A cell with no finite units per building is NOT FOUND and skipped."""
    if origin not in counts:
        raise ValueError(f"no BPS row for origin year {origin}")
    members = persistence(counts, origin)
    cells: list[dict[str, Any]] = []
    model, pers, cov = [], [], []
    for c, name in enumerate(hazard.CLASSES):
        upb = float(fc.upb[c])
        if not np.isfinite(upb) or upb <= 0:
            cells.append({"class": name, "scored": False,
                          "reason": "units per building NOT FOUND (no buildings in "
                                    "the fit years)"})  # fmt: skip
            continue
        s = score_cell(fc.units[:, c], nb_k=float(fc.nb_k[c]), upb=upb,
                       y=int(counts[origin][c]), members=members[:, c].tolist(),
                       rng=rng)  # fmt: skip
        cells.append({"class": name, "scored": True, "observed": int(counts[origin][c]),
                      "pit": s.pit, "covered": s.covered,
                      "crps_model": s.crps_model,
                      "crps_persistence": s.crps_persistence,
                      "median_units": float(np.median(fc.units[:, c])),
                      "median_buildings": s.median,
                      "scaled_error": s.scaled_error})  # fmt: skip
        model.append(s.crps_model)
        pers.append(s.crps_persistence)
        cov.append(s.covered)
    skill = passrule.skill(np.array(model), np.array(pers)) if sum(pers) > 0 else None
    return {
        "origin": origin,
        "run": True,
        "sample_label": fc.sample_label,
        "cells": cells,
        "cells_scored": len(cov),
        "coverage": float(np.mean(cov)) if cov else None,
        "skill": skill,
    }


def window_label(first: int, last: int) -> str:
    """Return IN_SAMPLE_2X when the window overlaps the 2.x fit years, else that it
    lies outside them."""
    lo, hi = FIT_YEARS_2X
    return IN_SAMPLE_2X if first <= hi and last >= lo else "out of the 2.x fit years"


def _blocks(rows: list[dict[str, Any]]) -> dict[str, Any]:
    out = {}
    for name, years in BLOCKS.items():
        cov = [
            c["covered"] for r in rows if r["run"] and r["origin"] in years
            for c in r["cells"] if c["scored"]
        ]  # fmt: skip
        out[name] = {"cells": len(cov),
                     "coverage": float(np.mean(cov)) if cov else None}  # fmt: skip
    return out


def mase_block(rows: list[dict[str, Any]]) -> dict[str, Any]:
    """MASE per class and pooled: the mean scaled error of the scored cells with a
    naive scale (Hyndman and Koehler 2006, section 3), with the cells counted and
    those left out (constant 5 years); MASE below 1 beats the naive forecast."""
    per: dict[str, Any] = {}
    every: list[float] = []
    for name in hazard.CLASSES:
        cells = [c for r in rows if r["run"] for c in r["cells"]
                 if c["class"] == name and c["scored"]]  # fmt: skip
        errs = [c["scaled_error"] for c in cells if c.get("scaled_error") is not None]
        every += errs
        per[name] = {"cells": len(errs), "no_scale": len(cells) - len(errs),
                     "mase": float(np.mean(errs)) if errs else None}  # fmt: skip
    return {
        "analysis": analyses.ref("mase_vs_naive"),
        "note": MASE_NOTE,
        "classes": per,
        "pooled": {"cells": len(every),
                   "mase": float(np.mean(every)) if every else None},
    }  # fmt: skip


def _pooled(rows: list[dict[str, Any]]) -> dict[str, Any]:
    use = [r for r in rows if r["run"] and r["coverage"] is not None
           and r["skill"] is not None]  # fmt: skip
    out: dict[str, Any] = {"origins": len(use)}
    if len(use) < 2:
        out["note"] = "fewer than 2 scored origins: no t interval"
        return out
    g = passrule.pooled_gate(
        np.array([r["coverage"] for r in use]), np.array([r["skill"] for r in use]),
        (passrule.POOLED_MARGIN[0], passrule.POOLED_MARGIN[1]), passrule.LEVEL,
    )  # fmt: skip
    would = g.pop("passed")
    return (
        out
        | g
        | {
            "would_pass_registered_rule": would,
            "note": "diagnostic: the registered pooled rule applied to these origins "
            "of one county; not the sealed read and not a pass",
        }
    )


def run(
    origins: Sequence[int],
    forecast: Callable[[int], Forecast | str],
    counts: Mapping[int, Array],
    *,
    seed: int = passrule.PIT_SEED,
) -> dict[str, Any]:
    """Run the diagnostic over origins in the given order. forecast(t) returns the
    origin's Forecast, or a reason text when the origin cannot run yet (for example a
    refit not run). One generator seeded with the registered PIT seed feeds every
    cell's PIT, origin by origin. The result is never sealed and has no stamp."""
    if not origins:
        raise ValueError("run: no origins given")
    rng = np.random.default_rng(seed)
    rows: list[dict[str, Any]] = []
    for t in origins:
        fc = forecast(int(t))
        if isinstance(fc, str):
            rows.append({"origin": int(t), "run": False, "reason": fc})
            continue
        rows.append(score_origin(int(t), fc, counts, rng))
    return {
        "label": DIAGNOSTIC_LABEL,
        "sealed": False,
        "stamp": None,
        "method": "06-DESIGN D-1.8 rolling origin, D-4.8 (0) count predictive, "
        "randomized PIT (Czado, Gneiting and Held 2009), CRPS vs 5-year persistence",
        "pit_seed": int(seed),
        "origins": rows,
        "blocks": _blocks(rows),
        "pooled": _pooled(rows),
        "mase": mase_block(rows),
    }


# --- the real origin hook (any county, default Alachua; runs where the lead schedules)

FIPS = "12001"  # the default county (A3)
SCENARIOS = ("adu-benchmark",)  # today atoms do not depend on the scenario (V20)
_FIT_YEARS = r"fit years (\d{4})-(\d{4})"


def fit_years_of(f: Any) -> tuple[int, int] | None:
    """Return (first, last) fit year named in a fitted file's labels, None when no
    label names them."""
    import re

    for label in getattr(f, "labels", []) or []:
        m = re.search(_FIT_YEARS, str(label))
        if m:
            return int(m.group(1)), int(m.group(2))
    return None


def refit_needed(origin: int) -> str:
    """The reason text of an origin whose fit on years <= t-1 is not there yet."""
    return (
        f"refit for fit years 2016-{origin - 1} not run yet (the lead schedules the "
        "refits in a quiet window)"
    )


def forecast_from(
    origin: int, atoms: hazard.Atoms, f: Any, u: hazard.Draws,
    ceiling: float | None, sample_label: str,
) -> Forecast | str:  # fmt: skip
    """Return origin t's Forecast from its today atoms, its fitted file f (beta 0
    alpha of alpha_smooth_by_beta, shock_sd, new-plat line, nb_k and upb) and the
    run's draws u; a reason text when f's fit years do not end before t (a fit that
    saw year t would leak it, D-1.8)."""
    years = fit_years_of(f)
    if years is None:
        return (
            f"the fitted file names no fit years, so origin {origin} cannot check them"
        )
    if years[1] >= origin:
        return (
            f"the fitted file fits years {years[0]}-{years[1]}, not before origin "
            f"{origin} (D-1.8)"
        )
    county = getattr(f, "county_fips", FIPS)  # the file's own county
    alpha = np.asarray(f.alpha_smooth_by_beta["0.0"][county], dtype=np.float64)
    plat = np.asarray(f.new_plat_units_per_year, dtype=np.float64)
    units = cap(class_forecast(atoms, u, alpha, float(f.shock_sd), plat), ceiling)
    nb_k = np.array([float(f.nb_k[c]) for c in hazard.CLASSES])
    upb = np.array([float(f.upb[c]) for c in hazard.CLASSES])
    return Forecast(units=units, nb_k=nb_k, upb=upb, sample_label=sample_label)


def origin_forecaster(
    *, src: Path, src_lock: Path, work: Path, fitted_sha: Mapping[int, str],
    ceilings: Mapping[int, float], assumptions: Path, n_draws: int = 1024,
    seed: int = 42, county: str = FIPS,
) -> Callable[[int], Forecast | str]:  # fmt: skip
    """Return forecast(t) for run(): build origin t's store from the {t-1}F PIN roll
    (b2p.fit_year.build, the D-1.38 parcel set), run its today atoms, load the fitted
    file fitted_sha[t] (fit on years <= t-1; missing: the refit reason) and draw as a
    2.x run does (hazard_run.params_of, e_prior_of, beta_of, draws_for). src and
    src_lock are only read; everything is written under work. county is the FIPS
    (default Alachua)."""

    def forecast(t: int) -> Forecast | str:
        sha = fitted_sha.get(t)
        if sha is None:
            return refit_needed(t)
        from b2p import fit_year, fitted, hazard_run, runs
        from b2p.assumptions import load_assumptions
        from b2p.draws import RQMC_REPLICATES
        from b2p.fit_write import county_of

        f = fitted.load(county, sha)
        store = fit_year.build(t, src, src_lock, work / f"origin-{t}",
                               co_no=county_of(county)[0])  # fmt: skip
        atoms = fit_year.run_pair(store, list(SCENARIOS), work / "runs").pair.base
        points = n_draws // RQMC_REPLICATES
        params = {county: hazard_run.params_of(f, n=n_draws, seed=seed, points=points)}
        first = params[county]
        e_range = (first.e_to_beta[0][0], first.e_to_beta[-1][0])
        prior, _ = hazard_run.e_prior_of(*runs.FITTED_PROTOCOL, planted=False,
                                         e_range=e_range)  # fmt: skip
        beta, _ = hazard_run.beta_of(*runs.FITTED_PROTOCOL, planted=False)
        hd = hazard_run.draws_for(load_assumptions(assumptions), [county], params,
                                  prior, seed=seed, points=points,
                                  beta=beta)  # fmt: skip
        label = str(store.protocol.get("label") or DIAGNOSTIC_LABEL)
        return forecast_from(t, atoms, f, hd.u, ceilings.get(t), label)

    return forecast
