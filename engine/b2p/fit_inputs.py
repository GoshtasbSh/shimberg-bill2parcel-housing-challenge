"""This module builds the inputs of the fitted hazard beyond alpha and e0 (06-DESIGN
D-1.3, D-1.4, D-1.42, D-4.8 (0), FI-7): the new-plat share s_exist and the fit target,
the beta root per prior draw with the numerator match and its H0 / F5 check path, units
per building shrunk county to RPC to state, the negative binomial dispersion, rho_y,
the method-of-moments shock sd and the alpha and e0 rows keyed by method id.

Session V20 made it (WP3, B7b). Alpha reproduces the MEAN annual fit-year target; each
year's deviation from that mean is the residual read by the dispersion, rho_y and the
shock sd (STATUS "V20 WP3 decisions"). Every choice without a published source is
named where it is made and labelled `estimate`.
"""

import math
from collections.abc import Callable, Mapping, Sequence
from typing import Any, NamedTuple

import numpy as np
import numpy.typing as npt

from b2p import fit, hazard
from b2p.hazard import Atoms, Draws

Array = npt.NDArray[Any]
C = len(hazard.CLASSES)
LAGS = (
    1,
    2,
    3,
)  # D-1.42: default L = 1, sensitivity L = 2 and 3 (protocol s_exist_lag)
UPB_LEVELS = ("county", "rpc", "state", "not_found")
STRUCTURE_CLASS = {"1-unit": 0, "2-units": 1, "3-4 units": 2, "5+ units": 3}

SHOCK_NOTE = (
    "shock sd: the sample sd (ddof 1) over fit years and counties of the per-year "
    "logit "
    "offset that reproduces each year's target given the pooled alpha, per class, "
    "fitted at shock sd 0 (method of moments; estimate, STATUS V20 WP3 decisions "
    "Q-W3-4). Year cells whose target is 0 (zero_years) or above the units at "
    "stake (unfit_years, alpha NaN) are left out of the sd, not imputed, and "
    "counted beside it"
)
SHOCK_POOLED_NOTE = (
    "shock sd pooled: one sd shared by every class (D-1.23: one shock per draw x "
    '[state + RPC + county], no class axis; STATUS "Shock sd pooled"). Per draw, the '
    "square root of the class variances of the per-year logit offsets (SHOCK_NOTE), "
    "each weighted by the class's mean target units, over classes with at least 2 "
    "offsets; averaged over draws (method of moments; estimate). The per-class sds "
    "are a diagnostic only"
)
NB_NOTE = (
    "NB dispersion k = 1/r per class: the moment estimate sum((y - mu)^2 - y) / "
    "sum(mu^2) "
    "over fit-year county cells with mu > 0, buildings on existing parcels (BPS "
    "bldgs x "
    "s_exist) against mean target / upb; k <= 0 is Poisson (estimate)"
)
RHO_NOTE = (
    "rho_y: sum_t r_t r_(t-1) / sum_t r_t^2 over fit-year residuals r = target_y - "
    "mean "
    "target, pooled over counties and classes (FI-7; estimate)"
)
MATCH_NOTE = (
    "match rate: the share of the {y-L}F Map Data distinct PARCELNO ids (NAL spelling) "
    "found in the NAL roll the built years are read from (estimate: condo splits and "
    "id "
    "changes lower it, D-1.3)"
)
NO_BUILT_NOTE = (
    "a cell with BPS units but no NAL parcel built that year takes s_exist 0 (all its "
    "units go to the new-plat line; estimate)"
)
# D2 (team lead 2026-12-03): before NO_BUILT_NOTE applies, such a cell takes its
# county and class share pooled over the found years (permits and completions often
# fall in different years); only a class with no NAL unit built in any found year
# keeps NO_BUILT_NOTE. Alachua has no such cell in its fit years (unchanged).
GAP_SHARE_NOTE = (
    "estimate (team lead 2026-12-03, D2): s_exist of the fit-year cells {cells} "
    "(year and class; BPS units but no NAL parcel of the class built that year) is the "
    "county's own share of the class pooled over the found years (units built on "
    "existing parcels over all units built); a class with none built in any found "
    "year takes 0 ({no_built})"
)


def class_of_units(units: Array) -> Array:
    """The BPS class of a built parcel from its residential units (1, 2, 3-4, 5+);
    -1 where units are missing or below 1."""
    u = np.asarray(units, dtype=np.float64)
    cls = np.select([u < 1, u < 2, u < 3, u < 5], [-1, 0, 1, 2], 3)
    return np.where(np.isfinite(u), cls, -1)


# --- s_exist (D-1.42) --------------------------------------------------------------


class SExist(NamedTuple):
    """s_exist at one lag. share (Y, K, C): units built in y on parcels that existed in
    the {y-L}F file and lie in y's vintage atom set, over all units built in y; NaN
    where nothing was built or the prior vintage is NOT FOUND (found False)."""

    lag: int
    years: tuple[int, ...]
    share: Array
    numerator: Array
    denominator: Array
    found: Array
    in_numerator: Array


def s_exist(
    year_built: Array, county: Array, units: Array,
    existed: Mapping[int, Array | None], in_atoms: Mapping[int, Array | None],
    *, years: Sequence[int], counties: int, lag: int,
) -> SExist:  # fmt: skip
    """Return s_exist per county x class x year (D-1.42). existed[y] marks the parcels
    whose id is in the {y-L}F Map Data file (None: that file is NOT FOUND); in_atoms[y]
    marks the parcels of y's vintage atom set, so the numerator parcels are inside it
    (G261)."""
    yb = np.asarray(year_built, dtype=np.int64)
    cty = np.asarray(county, dtype=np.int64)
    u = np.asarray(units, dtype=np.float64)
    cls = class_of_units(u)
    ys = tuple(int(y) for y in years)
    num = np.zeros((len(ys), counties, C))
    den = np.zeros_like(num)
    found = np.zeros(len(ys), bool)
    in_num = np.zeros(yb.size, bool)
    for i, y in enumerate(ys):
        rows = (yb == y) & (cls >= 0)
        np.add.at(den[i], (cty[rows], cls[rows]), u[rows])
        ex = existed.get(y)
        roll = in_atoms.get(y)
        if ex is None or roll is None:  # the {y-L}F file or y's atom roll NOT FOUND
            continue
        found[i] = True
        hit = rows & np.asarray(ex, bool) & np.asarray(roll, bool)
        in_num |= hit
        np.add.at(num[i], (cty[hit], cls[hit]), u[hit])
    share = np.full(num.shape, np.nan)
    ok = (den > 0) & found[:, None, None]
    np.divide(num, den, out=share, where=ok)
    return SExist(lag, ys, share, num, den, found, in_num)


def s_exist_lags(
    year_built: Array, county: Array, units: Array,
    existed_at: Callable[[int, int], Array | None],
    in_atoms: Mapping[int, Array | None],
    *, years: Sequence[int], counties: int, lags: Sequence[int] = LAGS,
) -> list[SExist]:  # fmt: skip
    """s_exist at every lag (D-1.42: L = 1, 2, 3 logged); existed_at(y, L) is the
    {y-L}F mask or None."""
    return [
        s_exist(
            year_built,
            county,
            units,
            {int(y): existed_at(int(y), lag) for y in years},
            in_atoms,
            years=years,
            counties=counties,
            lag=lag,
        )  # fmt: skip
        for lag in lags
    ]


def match_rate(
    prior_ids: Sequence[str | None], roll_ids: Sequence[str | None]
) -> float:
    """The share of the prior file's distinct ids found in the roll (MATCH_NOTE); NaN
    for an empty prior file."""
    prior = {x for x in prior_ids if x is not None}
    if not prior:
        return math.nan
    roll = {x for x in roll_ids if x is not None}
    return len(prior & roll) / len(prior)


# --- the fit target and the new-plat line (D-1.42, Q-W3-1) ----------------------------


class Target(NamedTuple):
    """mean (K, C): the mean annual fit target BPS x s_exist over the used years;
    new_plat (K, C): mean BPS x (1 - s_exist); per_year and new_plat_year (Y_used,
    K, C); skipped: years whose s_exist is NOT FOUND; no_built: (county, class) cells
    with BPS units but no built parcel in some used year (share 0, NO_BUILT_NOTE)."""

    mean: Array
    new_plat: Array
    per_year: Array
    new_plat_year: Array
    years: tuple[int, ...]
    skipped: tuple[int, ...]
    no_built: list[tuple[int, str]]
    # D2: the (year, county, class) cells gap_filled gave a pooled share (or 0).
    filled: tuple[tuple[int, int, str], ...] = ()


def gap_filled(row: SExist, bps: Array) -> tuple[Array, list[tuple[int, int, str]]]:
    """Return row.share with D2 applied and the filled (year, county, class) cells: in
    a found year, a cell with BPS units (bps > 0) and no NAL unit of its class built
    (NaN share) takes its county and class share pooled over the found years
    (numerator over denominator summed), or 0 when nothing of the class was built in
    any found year (NO_BUILT_NOTE). Other cells are unchanged, so a county with no
    such cell gets the same array back."""
    share = np.asarray(row.share, dtype=np.float64)
    b = np.asarray(bps, dtype=np.float64)
    if b.shape != share.shape:
        raise ValueError("bps and share must have the same shape")
    found = np.asarray(row.found, bool)
    gap = found[:, None, None] & (b > 0) & ~np.isfinite(share)
    if not gap.any():
        return share, []
    num = np.asarray(row.numerator, dtype=np.float64)[found].sum(axis=0)
    den = np.asarray(row.denominator, dtype=np.float64)[found].sum(axis=0)
    pooled = np.zeros_like(num)
    np.divide(num, den, out=pooled, where=den > 0)
    out = np.where(gap, pooled[None], share)
    cells = [
        (int(row.years[y]), int(k), hazard.CLASSES[c])
        for y, k, c in zip(*np.nonzero(gap), strict=True)
    ]
    return out, cells


def fit_target(
    bps: Array, share: Array, *, years: Sequence[int], found: Array | None = None
) -> Target:
    """Return the fit target and the new-plat line. A year is used when its prior
    vintage was found (found, default: some finite share that year)."""
    b = np.asarray(bps, dtype=np.float64)
    s = np.asarray(share, dtype=np.float64)
    if b.shape != s.shape or b.ndim != 3 or b.shape[-1] != C:
        raise ValueError(f"bps and share must both be (years, counties, {C})")
    if not np.isfinite(b).all() or (b < 0).any():
        raise ValueError("BPS units must be finite and >= 0")
    ys = tuple(int(y) for y in years)
    use = (np.isfinite(s).any(axis=(1, 2)) if found is None
           else np.asarray(found, bool))  # fmt: skip
    if not use.any():
        raise ValueError(
            "refused: no fit year has s_exist (every prior vintage NOT FOUND)"
        )
    b, s = b[use], s[use]
    gap = ~np.isfinite(s) & (b > 0)
    s = np.where(np.isfinite(s), s, 0.0)
    per = b * s
    newp = b - per
    cells = zip(*np.nonzero(gap.any(axis=0)), strict=True)
    no_built = [(int(c), hazard.CLASSES[k]) for c, k in cells]
    used = tuple(y for y, k in zip(ys, use, strict=True) if k)
    skipped = tuple(y for y, k in zip(ys, use, strict=True) if not k)
    return Target(per.mean(axis=0), newp.mean(axis=0), per, newp, used, skipped,
                  no_built)  # fmt: skip


# --- the beta root per prior draw (D-1.4 case c) -----------------------------


class Roots(NamedTuple):
    """beta per prior draw of the study elasticity, its label (floor, ceiling or
    None) and the floor and ceiling shares."""

    beta: Array
    labels: list[str | None]
    floor_share: float
    ceiling_share: float


def beta_of_draws(b: fit.Bounds, e_draws: Sequence[float]) -> Roots:
    """Map each prior draw e_d to beta_d (D-1.4: one root per draw on [0, beta_max],
    never negative; D-1.39 floor and ceiling labels)."""
    s = fit.sweep(b, list(e_draws))
    return Roots(np.array([p.beta for p in s.picks]), [p.label for p in s.picks],
                 s.floor_share, s.ceiling_share)  # fmt: skip


def flow_from_stock(e_stock: float, h0: float, f5: float) -> float:
    """The D-1.4 check path: e_flow = e_stock x H0 / F5."""
    if not (math.isfinite(h0) and h0 > 0 and math.isfinite(f5) and f5 > 0):
        raise ValueError(f"h0 and f5 must be finite and > 0: {h0}, {f5}")
    return e_stock * h0 / f5


class CheckPath(NamedTuple):
    """The simulate path (flow and stock elasticities at one beta) and the H0 / F5
    conversion; gap = |converted - e_flow| / |e_flow|; bound = the first-order size of
    that gap (the log curvature over the change plus F5 / H0 and the F5 vs simulated
    units ratio), logged beside it."""

    e_flow: float
    e_stock: float
    converted: float
    gap: float
    bound: float
    h0: float
    f5: float
    u0: float
    u1: float


def check_path(
    base: Atoms, plus: Atoms, u: Draws, target: Array, sd: float, beta: float, *,
    h0: float, f5: float | None = None, change: float = fit.CHANGE, **kw: Any,
) -> CheckPath:  # fmt: skip
    """Compare e_flow simulated with e_stock x H0 / F5 (D-1.4 numerator match). F5 is
    the fit-year five-year BPS units of the same counties (default: the simulated
    five-year units today, which the fit reproduces)."""
    pr = fit._pair(base, plus, u, target, sd, numerator="stock", h0=h0,  # noqa: SLF001
                   change=change, dense=True, **kw)  # fmt: skip
    u0a, u1a, _, _ = pr.units(beta, same=False)
    u0 = float(u0a.sum(axis=(1, 2)).mean())
    u1 = float(u1a.sum(axis=(1, 2)).mean())
    if not (u0 > 0 and u1 > 0):
        raise ValueError(
            f"refused: today or +{change:.0%} capacity has no units "
            f"(u0 {u0}, u1 {u1}), "
            "so no flow elasticity and no check path exist"
        )
    ln = math.log1p(change)
    e_flow = math.log(u1 / u0) / ln
    e_stock = math.log((h0 + u1) / (h0 + u0)) / ln
    f = u0 if f5 is None else float(f5)
    conv = flow_from_stock(e_stock, h0, f)
    x = (u1 - u0) / u0
    curv = abs(math.log1p(x) - x) / abs(math.log1p(x)) if x != 0 else 0.0
    bound = curv + u1 / h0 + abs(f - u0) / f
    gap = abs(conv - e_flow) / abs(e_flow) if e_flow != 0 else math.inf
    return CheckPath(e_flow, e_stock, conv, gap, bound, h0, f, u0, u1)


# --- units per building (D-4.8 (0)) ------------------------------------------------


class Upb(NamedTuple):
    """Units per building per county x class (value), the level each came from
    (UPB_LEVELS) and the county FIPS order."""

    value: Array
    level: Array
    counties: tuple[str, ...]
    last_year: int


def units_per_building(
    year: Array, fips: Array, structure: Array, bldgs: Array, units: Array,
    regions: Mapping[str, str], last_year: int, first_year: int | None = None,
) -> Upb:  # fmt: skip
    """Return units per building from BPS bldgs and units of years <= t-1 (last_year):
    the county's own sum units / sum buildings, else its RPC region's, else the
    state's (every county row read), else NOT FOUND (D-4.8 (0)). Imputed BPS totals,
    as the permits view gives them."""
    yr = np.asarray(year, dtype=np.int64)
    f = np.asarray(fips, dtype=object).astype(str)
    st = np.array(
        [STRUCTURE_CLASS.get(str(s), -1) for s in np.asarray(structure, object)]
    )
    bl = np.nan_to_num(np.asarray(bldgs, dtype=np.float64))
    un = np.nan_to_num(np.asarray(units, dtype=np.float64))
    keep = (yr <= last_year) & (st >= 0)
    if first_year is not None:
        keep &= yr >= first_year
    counties = tuple(sorted(set(f.tolist()) | set(regions)))
    ci = np.searchsorted(np.array(counties), f[keep])
    b = np.zeros((len(counties), C))
    n = np.zeros_like(b)
    np.add.at(b, (ci, st[keep]), bl[keep])
    np.add.at(n, (ci, st[keep]), un[keep])
    rids = sorted(set(regions.values()))
    rid = np.array([rids.index(regions[c]) if c in regions else -1 for c in counties])
    rb = np.zeros((len(rids), C))
    rn = np.zeros_like(rb)
    has = rid >= 0
    np.add.at(rb, rid[has], b[has])
    np.add.at(rn, rid[has], n[has])
    reg_b = np.zeros_like(b)
    reg_n = np.zeros_like(n)
    reg_b[has], reg_n[has] = rb[rid[has]], rn[rid[has]]
    state_b = np.broadcast_to(b.sum(axis=0), b.shape)
    state_n = np.broadcast_to(n.sum(axis=0), b.shape)
    ladder = ((b, n), (reg_b, reg_n), (state_b, state_n))
    value = np.full(b.shape, np.nan)
    level = np.full(b.shape, UPB_LEVELS[-1], dtype=object)
    for name, (bb, nn) in zip(UPB_LEVELS, ladder, strict=False):
        take = np.isnan(value) & (bb > 0)
        value[take] = nn[take] / bb[take]
        level[take] = name
    return Upb(value, level, counties, int(last_year))


# --- NB dispersion, rho_y and the shock sd -------------------------------------------


class Dispersion(NamedTuple):
    """k = 1/r per class (NaN where no cell has mu > 0), poisson (k clipped at 0),
    cells used per class."""

    k: Array
    poisson: Array
    cells: Array
    note: str


def nb_dispersion(observed: Array, mean: Array) -> Dispersion:
    """The NB dispersion per class on fit-year counts (NB_NOTE): observed and mean
    are (Y, K, C) buildings (mean may be (K, C), the mean annual expected count)."""
    y = np.asarray(observed, dtype=np.float64)
    mu = np.broadcast_to(np.asarray(mean, dtype=np.float64), y.shape)
    ok = np.isfinite(y) & np.isfinite(mu) & (mu > 0)
    top = np.where(ok, (y - mu) ** 2 - y, 0.0).sum(axis=(0, 1))
    bot = np.where(ok, mu**2, 0.0).sum(axis=(0, 1))
    cells = ok.sum(axis=(0, 1))
    k = np.full(C, np.nan)
    np.divide(top, bot, out=k, where=cells > 0)
    poisson = (cells > 0) & (k <= 0)
    k = np.where(poisson, 0.0, k)
    return Dispersion(k, poisson, cells, NB_NOTE)


class Rho(NamedTuple):
    pooled: float
    by_class: Array
    note: str


def rho_y(residuals: Array) -> Rho:
    """The lag-1 correlation of annual residuals (Y, K, C) (RHO_NOTE)."""
    r = np.asarray(residuals, dtype=np.float64)
    r = np.where(np.isfinite(r), r, 0.0)
    lag = (r[1:] * r[:-1]).sum(axis=(0, 1))
    var = (r * r).sum(axis=(0, 1))
    by = np.full(C, np.nan)
    np.divide(lag, var, out=by, where=var > 0)
    tot = float(var.sum())
    return Rho(float(lag.sum()) / tot if tot > 0 else math.nan, by, RHO_NOTE)


class ShockSd(NamedTuple):
    """by_class (C,): the method-of-moments shock sd (SHOCK_NOTE), NaN with fewer than
    2 offsets; offsets (Y, n, K, C): alpha_y - pooled alpha (NaN where year y's
    target is 0 or the cell is unfit); zero_years and unfit_years (C,): (year,
    county) cells left out for a target of 0 or above the units at stake."""

    by_class: Array
    offsets: Array
    zero_years: Array
    unfit_years: Array
    label: str
    note: str
    # V20 WP3c FIX3: the pooled sd (SHOCK_POOLED_NOTE), NaN when no class has 2
    # offsets, and the class weights (mean target units, (C,)).
    pooled: float = float("nan")
    weights: Array | None = None


def shock_sd(p: fit.Picked, beta: Array, yearly: Array) -> ShockSd:
    """Fit the pooled alpha to the mean of the yearly targets (Y, K, C), then each
    year's alpha_y at shock sd 0; the offsets alpha_y - alpha give the sd per class."""
    t = np.asarray(yearly, dtype=np.float64)
    pooled = fit.fit_alpha(p, beta, t.mean(axis=0), 0.0)
    offs = []
    unfit_alpha: list[Array] = []
    for y in range(t.shape[0]):
        f = fit.fit_alpha(p, beta, t[y], 0.0)
        unfit_alpha.append(f.alpha)
        with np.errstate(invalid="ignore"):  # -inf - -inf: a zero cell, masked
            o = f.alpha - pooled.alpha
        bad = ~np.isfinite(f.alpha) | ~np.isfinite(pooled.alpha)
        offs.append(np.where(bad, np.nan, o))
    off = np.stack(offs)  # (Y, n, K, C)
    zero = ((t == 0) & (t.mean(axis=0)[None] > 0)).sum(axis=(0, 1))
    unfit = np.stack([np.isnan(a).any(axis=0) for a in unfit_alpha]).sum(axis=(0, 1))
    n = off.shape[1]
    var = np.full((n, C), np.nan)  # per draw and class, ddof 1
    for k in range(C):
        v = off[..., k]  # (Y, n, K)
        for d in range(n):
            x = v[:, d, :]
            x = x[np.isfinite(x)]
            if x.size >= 2:
                var[d, k] = float(np.var(x, ddof=1))
    by = np.full(C, np.nan)
    for k in range(C):
        live = np.isfinite(var[:, k])
        if live.any():
            by[k] = float(np.mean(np.sqrt(var[live, k])))
    w = t.mean(axis=0).sum(axis=0)  # mean target units per class (C,)
    pooled_d = []
    for d in range(n):
        ok = np.isfinite(var[d]) & (w > 0)
        if ok.any():
            pooled_d.append(math.sqrt(float((w[ok] * var[d, ok]).sum() / w[ok].sum())))
    pooled_sd = float(np.mean(pooled_d)) if pooled_d else math.nan
    return ShockSd(by, off, zero, unfit, "estimate", SHOCK_NOTE, pooled_sd, w)


# --- A2: rows keyed by method id (A2-M6) ----------------------------------------------


def method_rows(
    *, e0: float | None, alpha_mean: Array, method: str = fit.DEFAULT_RULE, **extra: Any
) -> dict[str, dict[str, Any]]:
    """The alpha and e0 rows of one fitted method, keyed by its id (A2-M6); only the
    registered default is fitted (A2-e n/a)."""
    if method != fit.DEFAULT_RULE:
        raise ValueError(
            f"refused: option_rule {method} is not fitted (A2-M6; A2-e n/a)"
        )
    a = np.asarray(alpha_mean, dtype=np.float64)
    return {method: {"e0": e0, "alpha_mean": a.tolist(), **extra}}


# --- the store readers (V20 WP3: real Alachua inputs) -------------------------

_ID_SQL = (
    "CASE WHEN parcel_id IS NULL OR lower(trim(parcel_id)) IN ('', '0', '1', '<null>', "
    "'null') THEN NULL WHEN regexp_full_match(trim(parcel_id), "
    "'[0-9]{5} [0-9]{3} [0-9]{3}') THEN replace(trim(parcel_id), ' ', '-') "
    "ELSE trim(parcel_id) END"
)  # the NAL spelling of a Map Data PARCELNO (b2p.vintage_build.parcel_id)
ATOMS_NOTE = (
    "year y's vintage atom set is read as the parcels whose id is in the {y-1}F Map "
    "Data file (D-1.38 roll at y-1); a parcel's class is its NAL no_res_unts, so a "
    "condominium unit split into its own parcel counts as 1-unit (estimate)"
)


class StoreSExist(NamedTuple):
    rows: list[SExist]
    match: dict[tuple[int, int], float]
    vintages: tuple[str, ...]
    built_parcels: int
    note: str


def read_s_exist(
    nal: Any, mapdata: Any, *, years: Sequence[int], lags: Sequence[int] = LAGS
) -> StoreSExist:
    """s_exist at every lag from a NAL roll (parcel_id, act_yr_blt, no_res_unts) and
    the Map Data PIN file (vintage, parcel_id), one county (D-1.42; ATOMS_NOTE)."""
    import duckdb

    con = duckdb.connect()
    ys = tuple(int(y) for y in years)
    built = con.execute(
        "SELECT parcel_id, act_yr_blt, no_res_unts FROM read_parquet(?) "
        "WHERE act_yr_blt BETWEEN ? AND ? ORDER BY parcel_id",
        [str(nal), min(ys), max(ys)],
    ).fetchnumpy()
    roll = {str(x) for x in con.execute(
        "SELECT DISTINCT parcel_id FROM read_parquet(?) WHERE parcel_id IS NOT NULL",
        [str(nal)]).fetchnumpy()["parcel_id"]}  # fmt: skip
    from b2p.vintage_build import spelled_cte

    # the ids in the NAL's spelling (vintage_build.KEY_SQL, 2026-12-03)
    pins = con.execute(
        f"WITH p0 AS (SELECT DISTINCT vintage, {_ID_SQL} AS pid0 "  # noqa: S608
        "FROM read_parquet($map)), "
        + spelled_cte("p", "p0", "SELECT parcel_id FROM read_parquet($nal)")
        + " SELECT DISTINCT vintage, pid AS id FROM p",
        {"map": str(mapdata), "nal": str(nal)},
    ).fetchall()
    by_v: dict[int, set[str]] = {}
    for v, i in pins:
        by_v.setdefault(int(str(v)[:4]), set())
        if i is not None:
            by_v[int(str(v)[:4])].add(str(i))
    ids = np.asarray(built["parcel_id"], dtype=object)

    def mask(v: int) -> Array | None:
        if v not in by_v:
            return None
        s = by_v[v]
        return np.fromiter((x in s for x in ids), bool, ids.size)

    cache: dict[int, Array | None] = {}

    def at(y: int, lag: int) -> Array | None:
        v = y - lag
        if v not in cache:
            cache[v] = mask(v)
        return cache[v]

    in_atoms = {y: at(y, 1) for y in ys}  # None: y's atom roll {y-1}F NOT FOUND
    rows = s_exist_lags(np.asarray(built["act_yr_blt"]), np.zeros(ids.size, np.int64),
                        np.asarray(built["no_res_unts"], dtype=np.float64), at,
                        in_atoms, years=ys, counties=1, lags=lags)  # fmt: skip
    match = {(y, lag): (match_rate(sorted(by_v[y - lag]), sorted(roll))
                        if y - lag in by_v else math.nan)
             for y in ys for lag in lags}  # fmt: skip
    vint = tuple(f"{v}F" for v in sorted(by_v))
    return StoreSExist(rows, match, vint, int(ids.size), ATOMS_NOTE + "; " + MATCH_NOTE)


class Bps(NamedTuple):
    """One county's BPS units and buildings (Y, 1, C) for the asked years (imputed
    totals) and every county row (for the RPC and state levels of units per
    building)."""

    years: tuple[int, ...]
    units: Array
    bldgs: Array
    all_rows: dict[str, Array]


def read_bps(path: Any, fips: str, *, years: Sequence[int]) -> Bps:
    """Read the permits-bps parquet (year, county_fips, structure, bldgs, units)."""
    import duckdb

    t = (
        duckdb.connect()
        .execute(
            "SELECT year, county_fips, structure, bldgs, units FROM read_parquet(?) "
            "ORDER BY year, county_fips, structure",
            [str(path)],
        )
        .fetchnumpy()
    )
    ys = tuple(int(y) for y in years)
    units = np.zeros((len(ys), 1, C))
    bldgs = np.zeros_like(units)
    yr = np.asarray(t["year"], dtype=np.int64)
    for i in range(yr.size):
        if str(t["county_fips"][i]) != fips or int(yr[i]) not in ys:
            continue
        k = STRUCTURE_CLASS.get(str(t["structure"][i]), -1)
        if k < 0:
            continue
        j = ys.index(int(yr[i]))
        units[j, 0, k] += float(np.nan_to_num(t["units"][i]))
        bldgs[j, 0, k] += float(np.nan_to_num(t["bldgs"][i]))
    return Bps(ys, units, bldgs, {k: np.asarray(v) for k, v in t.items()})


H0_NOTE = (
    "H0: the mean of the Census PEP July 1 housing-unit estimates over the used fit "
    "years (housing-units-pep; the mean matches the mean annual target, estimate)"
)


class H0(NamedTuple):
    h0: float
    by_year: dict[int, float]
    note: str


def read_h0(path: Any, *, years: Sequence[int]) -> H0:
    """Read H0 from the housing-units-pep parquet (vintage, year, measure, value);
    refuse a fit year with no estimate."""
    import duckdb

    rows = (
        duckdb.connect()
        .execute(
            "SELECT year, value FROM read_parquet(?) WHERE measure = "
            "'housing_units_july_1' ORDER BY year",
            [str(path)],
        )
        .fetchall()
    )
    have: dict[int, float] = {}
    for y, v in rows:
        if int(y) in have:
            raise ValueError(f"refused: year {y} is in two PEP vintages")
        have[int(y)] = float(v)
    lost = [y for y in years if int(y) not in have]
    if lost:
        raise ValueError(f"refused: no PEP housing-unit estimate for {lost}")
    by = {int(y): have[int(y)] for y in years}
    return H0(float(np.mean(list(by.values()))), by, H0_NOTE)
