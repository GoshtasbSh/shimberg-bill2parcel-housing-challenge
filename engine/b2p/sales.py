"""This module turns DOR sales data file (SDF) rows into the sale numbers the pro forma
reads: the qualified sale / just value ratio per county x use (D-1.16), the for-sale
price per sq ft and the unit size of recent 1-unit builds (D-1.44), each shrunk on the
log scale to its regional planning council, then the state (A1-5a row 12a). Session
V14a made it; a value with no data is NOT FOUND (NaN), never a made-up number.
"""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from typing import Any

import numpy as np
import numpy.typing as npt

Array = npt.NDArray[Any]

# Florida DOR 2026 NAL, SDF, NAP Users Guide, Section 1 field 55 (QUAL_CD1), Sale
# Qualification Codes table, printed pp.17-18 (also referenced by SDF field 16 QUAL_CD),
# https://floridarevenue.com/property/dataportal/Documents/PTO%20Data%20Portal/User%20Guides/2026%20Users%20guide%20and%20quick%20reference/2026_NAL_SDF_NAP_Users_Guide.pdf
# (opened 2026-11-09): "Real property transfers qualified and included in sales ratio
# analysis": 01 (arm's length by examination of the deed) and 02 (arm's length by
# documented evidence). Code 03 (qualified but characteristics changed after the sale,
# e.g. new construction) is excluded: the NAL roll then no longer describes the sold
# property.
QUALIFIED_CODES: tuple[str, ...] = ("01", "02")
QUALIFIED_SOURCE = (
    "Florida DOR 2026 NAL, SDF, NAP Users Guide, field 55 QUAL_CD1, Sale "
    "Qualification Codes table, printed pp.17-18, https://floridarevenue.com/property/"
    "dataportal/Documents/PTO%20Data%20Portal/User%20Guides/2026%20Users%20guide%20"
    "and%20quick%20reference/2026_NAL_SDF_NAP_Users_Guide.pdf, accessed 2026-11-09"
)
# D-1.44: recent builds are sales of parcels whose ACT_YR_BLT lies within 2 years
# before the sale year: 0 <= sale_yr - act_yr_blt <= 2.
RECENT_YEARS = 2
# DOR use code 001 is single family (2026 users guide, DOR land use codes): the 1-unit
# detached type. The townhouse mapping is NOT VERIFIED (D-1.44), so the townhouse
# option reads the 1-unit cell, labelled estimate.
ONE_UNIT_CODES: tuple[str, ...] = ("001",)
TOWNHOUSE_NOTE = (
    "estimate: DOR use-code mapping for townhouses NOT VERIFIED (D-1.44); the "
    "townhouse reads the 1-unit (DOR use code 001) recent-build cell"
)
# D-1.44 cost of sale: no official source opened; NOT FOUND, so 0 is deducted (the
# for-sale value is overstated by the cost of sale). Flagged in run.json.
COST_OF_SALE_NOTE = "cost of sale NOT FOUND, not deducted (D-1.44)"
# D-1.16: the DOR Level-of-Assessment check flags a ratio off by more than 10%.
LOA_TOLERANCE = 0.10
# Ratio window (review round 1): the sale / just ratios keep only sales whose year is
# before the assessment year of the NAL roll row they are joined to (sale_yr <
# ASMNT_YR). Florida DOR 2026 NAL, SDF, NAP Users Guide (URL as QUALIFIED_SOURCE,
# opened 2026-11-09): NAL field 4 ASMNT_YR, printed p.3: "The roll is based on
# the property appraiser's assessment as of January 1 of the assessment year";
# Section 2 SDF note, printed p.32: the SDF holds the sales "during the year
# immediately preceding the January 1 assessment date" plus sales after that date up
# to the submission date; Sale Qualification Codes 03 and 04, printed pp.17-18, tie
# ratio-study use to the property as of the January 1 assessment date. A sale after
# the date (a lot built on or split since) is not a sale of the property the just
# value describes. The year test is the data's own granularity (SALE_YR); the
# exclusion of post-date sales from ratio analysis is read from those notes, so the
# rule is labelled estimate until a DOR ratio-study page (s. 195.096 F.S., Rule
# 12D-8) is opened.
RATIO_WINDOW_RULE = (
    "sale_yr < ASMNT_YR of the joined NAL roll row (sales before the January 1 "
    "assessment date of the just value). estimate: read from the Florida DOR 2026 "
    "NAL, SDF, NAP Users Guide, NAL field 4 ASMNT_YR printed p.3, SDF Section 2 "
    "note printed p.32 and Sale Qualification Codes 03/04 printed pp.17-18, accessed "
    "2026-11-09; no DOR ratio-study rule page (s. 195.096 F.S., Rule 12D-8) opened"
)
RECENT_WINDOW_NOTE = (
    "recent-build price per sq ft and unit_sqft_sf: unchanged by the ratio window, "
    "every qualified sale year is kept (0 <= sale year - ACT_YR_BLT <= "
    f"{RECENT_YEARS}); whether post-assessment-date sales belong there is an open "
    "design question"
)
FOR_SALE_DRAW_NOTE = (
    "estimate: the for-sale price per sq ft has no Monte Carlo draw; the for-sale "
    "value's uncertainty comes from the cost side only"
)
LEVELS: tuple[str, ...] = ("county", "rpc", "state", "not_found")
# Sampling variance of a log median: (pi / 2) s^2 / n, the large-sample variance of
# the median of a normal sample (estimate: the log ratios are taken as near normal;
# citation BIB-ONLY until V34 opens a textbook page).
MEDIAN_VARIANCE_FACTOR = float(np.pi / 2.0)
SHRINK_SOURCE = (
    "Census SAIPE county methodology: weight on the model = sampling variance / "
    "(sampling variance + model error variance), on logs (A1-5a row 12a)"
)


def shrink_weight(sampling_var: Any, tau2: Any) -> Array:
    """Return the weight on the prior (A1-5a row 12a, SAIPE): sampling variance /
    (sampling variance + between-cell variance tau2). An infinite sampling variance
    (no data) gives 1; zero sampling variance gives 0; tau2 0 with finite data gives
    1 (no between-cell spread: the prior is the cell); tau2 NaN (not estimable)
    gives 0 with data and 1 without."""
    v = np.asarray(sampling_var, dtype=np.float64)
    t = np.asarray(tau2, dtype=np.float64)
    with np.errstate(invalid="ignore", divide="ignore"):
        w = v / (v + t)
    w = np.where(np.isinf(v), 1.0, w)
    w = np.where((v == 0.0) & (t > 0.0), 0.0, w)
    w = np.where((v == 0.0) & (t == 0.0), 0.0, w)
    # tau2 not estimable (fewer than two cells with data): no shrink is possible,
    # so a cell with data keeps its own value and a cell without takes the prior.
    w = np.where(np.isnan(t), np.where(np.isinf(v), 1.0, 0.0), w)
    return np.asarray(w, dtype=np.float64)


def shrink(
    direct: Any, sampling_var: Any, prior: Any, tau2: Any
) -> tuple[Array, Array]:
    """Return (estimate, weight): w x prior + (1 - w) x direct on the log scale, w =
    shrink_weight. A cell with no data (NaN direct, infinite variance) takes the
    prior; a NaN prior with data keeps the direct value."""
    d = np.asarray(direct, dtype=np.float64)
    p = np.asarray(prior, dtype=np.float64)
    w = shrink_weight(sampling_var, tau2)
    est = w * np.where(np.isnan(p), 0.0, p) + (1.0 - w) * np.where(np.isnan(d), 0.0, d)
    est = np.where(np.isnan(p), d, est)
    est = np.where(np.isnan(d), p, est)
    w = np.where(np.isnan(p), 0.0, np.where(np.isnan(d), 1.0, w))
    return np.asarray(est), np.asarray(w)


def between_variance(direct: Any, sampling_var: Any) -> float:
    """Return tau2 by moments: max(0, variance of the cells' log values - mean
    sampling variance) over cells with data; NaN (not estimable) with fewer than
    two cells."""
    d = np.asarray(direct, dtype=np.float64)
    v = np.asarray(sampling_var, dtype=np.float64)
    has = np.isfinite(d) & np.isfinite(v)
    if np.count_nonzero(has) < 2:
        return float("nan")
    return float(max(0.0, np.var(d[has], ddof=1) - np.mean(v[has])))


def log_median_cell(logs: Array) -> tuple[float, float, int]:
    """Return (log median, its sampling variance, n) of one cell's log values;
    (NaN, inf, n) with fewer than two values' spread (n < 2)."""
    x = np.asarray(logs, dtype=np.float64)
    x = x[np.isfinite(x)]
    n = int(x.size)
    if n == 0:
        return float("nan"), float("inf"), 0
    med = float(np.median(x))
    if n < 2:
        return med, float("inf"), n
    return med, MEDIAN_VARIANCE_FACTOR * float(np.var(x, ddof=1)) / n, n


@dataclass(frozen=True)
class CellTable:
    """Shrunk values per (county FIPS, key): value (exp of the shrunk log; NaN when
    NOT FOUND), n, weight on the prior, level (LEVELS) that carries the most weight
    (the cell's own level when its weight on the prior is below one half, else the
    prior's level, recursively) and data_level, the deepest level with data."""

    keys: tuple[tuple[str, str], ...]
    value: Array
    n: Array
    weight: Array
    level: tuple[str, ...]
    data_level: tuple[str, ...] = ()

    def lookup(self, county: Sequence[str], key: Sequence[str]) -> Array:
        """Return the value per (county, key) pair; NaN where no cell."""
        index = {k: i for i, k in enumerate(self.keys)}
        out = np.full(len(county), np.nan)
        for j, pair in enumerate(zip(county, key, strict=True)):
            i = index.get((str(pair[0]), str(pair[1])))
            if i is not None:
                out[j] = self.value[i]
        return out

    def rows(self) -> list[dict[str, Any]]:
        return [
            {
                "county_fips": c,
                "key": k,
                "value": None if not np.isfinite(v) else float(v),
                "n": int(n),
                "prior_weight": float(w),
                "level": lv,
                "data_level": dl,
            }
            for (c, k), v, n, w, lv, dl in zip(
                self.keys,
                self.value,
                self.n,
                self.weight,
                self.level,
                self.data_level or self.level,
                strict=True,
            )
        ]


def shrunk_cells(
    county: Sequence[str],
    key: Sequence[str],
    logs: Array,
    regions: Mapping[str, str],
    counties: Sequence[str] = (),
) -> CellTable:
    """Return the county x key cells of logs, each shrunk to its RPC x key cell, the
    RPC cell shrunk to the state x key cell (A1-5a row 12a). counties adds cells with
    no data (they take the prior, or NOT FOUND when no level has data)."""
    county_a = np.asarray([str(c) for c in county], dtype=object)
    key_a = np.asarray([str(k) for k in key], dtype=object)
    x = np.asarray(logs, dtype=np.float64)
    keys = sorted({str(k) for k in key_a})
    all_counties = sorted({*map(str, county_a), *map(str, counties)})
    out_keys: list[tuple[str, str]] = []
    value, n_out, weight, level, data_level = [], [], [], [], []
    for k in keys:
        in_k = key_a == k
        state = log_median_cell(x[in_k])
        rpc_ids = sorted({regions.get(c, "") for c in all_counties})
        rpc_cells = {
            r: log_median_cell(
                x[
                    in_k
                    & np.isin(
                        county_a, [c for c in all_counties if regions.get(c, "") == r]
                    )
                ]
            )
            for r in rpc_ids
        }
        tau_rpc = between_variance(
            [v[0] for v in rpc_cells.values()], [v[1] for v in rpc_cells.values()]
        )
        state_level = "state" if state[2] else "not_found"
        rpc_est, rpc_level = {}, {}
        for r, (d, v, n_r) in rpc_cells.items():
            e, w_r = shrink(d, v, state[0], tau_rpc)
            rpc_est[r] = float(e)
            # The level that carries the weight: the RPC's own data when its weight
            # on the state prior is below one half (A1-5a row 12a).
            rpc_level[r] = "rpc" if n_r and float(w_r) < 0.5 else state_level
        cells = {c: log_median_cell(x[in_k & (county_a == c)]) for c in all_counties}
        tau_c = between_variance(
            [v[0] for v in cells.values()], [v[1] for v in cells.values()]
        )
        for c in all_counties:
            d, v, n = cells[c]
            r = regions.get(c, "")
            e, w = shrink(d, v, rpc_est[r], tau_c)
            out_keys.append((c, k))
            value.append(float(np.exp(e)) if np.isfinite(e) else float("nan"))
            n_out.append(n)
            weight.append(float(w))
            level.append("county" if n and float(w) < 0.5 else rpc_level[r])
            data_level.append(
                "county"
                if n
                else "rpc"
                if rpc_cells[r][2]
                else "state"
                if state[2]
                else "not_found"
            )
    return CellTable(
        keys=tuple(out_keys),
        value=np.asarray(value, dtype=np.float64),
        n=np.asarray(n_out, dtype=np.int64),
        weight=np.asarray(weight, dtype=np.float64),
        level=tuple(level),
        data_level=tuple(data_level),
    )


def qualified(qual_cd: Array, multi: Array, price: Array) -> Array:
    """Return the rows that are qualified sales (QUALIFIED_CODES), not part of a
    multi-parcel sale (one price for several parcels) and with a positive price."""
    q = np.isin(np.asarray(qual_cd, dtype=object), QUALIFIED_CODES)
    single = np.array([m is None or str(m).strip() == "" for m in multi], dtype=bool)
    p = np.asarray(price, dtype=np.float64)
    return np.asarray(q & single & np.isfinite(p) & (p > 0), dtype=bool)


@dataclass(frozen=True)
class SalesStats:
    """The SDF-derived numbers of a run (D-1.16, D-1.44, A1-5a rows 5 and 12a).

    ratio: sale / just value per county x DOR use code. county_ratio: the same over
    every use of a county (key "all"; the effective tax rate reads just / market =
    1 / it). price_sqft and sqft_sf: per county x type ("1-unit") of recent builds.
    """

    ratio: CellTable
    county_ratio: CellTable
    price_sqft: CellTable
    sqft_sf: CellTable
    sale_years: tuple[int, ...]
    ratio_window: Mapping[str, Any] | None = None
    # V11e WP2c: {(county FIPS, year built): (mean living area, homes)}, NEW_BUILD_RULE.
    new_build_sqft: Mapping[tuple[str, int], tuple[float, int]] = field(
        default_factory=dict
    )

    def report(self) -> dict[str, Any]:
        return {
            "qualified_codes": list(QUALIFIED_CODES),
            "qualified_source": QUALIFIED_SOURCE,
            "shrink": SHRINK_SOURCE,
            "recent_build_rule": (
                f"0 <= sale year - ACT_YR_BLT <= {RECENT_YEARS} (D-1.44)"
            ),
            "sale_years": list(self.sale_years),
            "ratio_window": dict(self.ratio_window or {"rule": RATIO_WINDOW_RULE}),
            "recent_build_window": RECENT_WINDOW_NOTE,
            "for_sale_price_draw": FOR_SALE_DRAW_NOTE,
            "townhouse": TOWNHOUSE_NOTE,
            "cost_of_sale": COST_OF_SALE_NOTE,
            "sale_just_ratio": self.ratio.rows(),
            "county_sale_just_ratio": self.county_ratio.rows(),
            "for_sale_price_per_sqft": self.price_sqft.rows(),
            "price_basis": PRICE_BASIS,
            "unit_sqft_sf": self.sqft_sf.rows(),
            # V11e WP2c: the FI-15 reference sq ft per county and year built.
            "new_build_sqft": {
                "rule": NEW_BUILD_RULE,
                "rows": [
                    {"county_fips": f, "year": y, "mean_sqft": m, "homes": n}
                    for (f, y), (m, n) in sorted(self.new_build_sqft.items())
                ],
            },
        }


# V11e WP2c (lead decision "For-sale cost fix"): the FI-15 reference sq ft of the BPS
# 1-unit value per unit. BPS valuation is the structure's construction cost (Census
# BPS definitions, https://www.census.gov/construction/bps/definitions.html; BPS
# reference https://www2.census.gov/about/partners/sdc/resources/bpref.pdf), a mean
# over the year's permits, so the per sq ft cost is that mean over the mean living
# area of the same year's new 1-unit builds in the county's roll (a ratio of means).
NEW_BUILD_RULE = (
    "mean NAL TOT_LVG_AREA of DOR use 001 parcels with ACT_YR_BLT = the BPS year and "
    "living area > 0, per county (V11e WP2c)"
)


def new_build_mean_sqft(
    nal: Mapping[str, Array], fips_of: Mapping[int, str]
) -> dict[tuple[str, int], tuple[float, int]]:
    """Return {(county FIPS, year built): (mean living area, homes)} of the roll's
    1-unit parcels (ONE_UNIT_CODES) with a living area above 0 (NEW_BUILD_RULE)."""
    co = np.asarray(nal["co_no"], dtype=np.int64)
    use = np.asarray(nal["dor_uc"], dtype=object)
    built = np.asarray(nal["act_yr_blt"], dtype=np.float64)
    area = np.asarray(nal["tot_lvg_area"], dtype=np.float64)
    one = np.isin(use, ONE_UNIT_CODES) & np.isfinite(built) & (area > 0)
    sums: dict[tuple[str, int], list[float]] = {}
    for c, y, a in zip(co[one], built[one], area[one], strict=True):
        key = (fips_of[int(c)], int(y))
        cell = sums.setdefault(key, [0.0, 0.0])
        cell[0] += float(a)
        cell[1] += 1.0
    return {k: (v[0] / v[1], int(v[1])) for k, v in sums.items()}


def ref_sqft_for(
    table: Mapping[tuple[str, int], tuple[float, int]],
    fips: Sequence[str],
    year: int,
    fallback: Array,
) -> Array:
    """Return each parcel's FI-15 reference sq ft: its county's mean new-build living
    area in the BPS year; where there is none, its own unit sq ft (factor 1)."""
    out = np.asarray(fallback, dtype=np.float64).copy()
    for i, f in enumerate(fips):
        cell = table.get((str(f), int(year)))
        if cell is not None and cell[0] > 0:
            out[i] = cell[0]
    return out


def sales_stats(
    sales: Mapping[str, Array],
    nal: Mapping[str, Array],
    regions: Mapping[str, str],
    fips_of: Mapping[int, str],
) -> SalesStats:
    """Return SalesStats from SDF rows (co_no, parcel_id, qual_cd, sale_yr,
    sale_prc, multi_par_sal) joined on (co_no, parcel_id) to NAL rows (co_no,
    parcel_id, dor_uc, jv, act_yr_blt, tot_lvg_area, asmnt_yr). The use code is
    the NAL's (the roll the just value comes from). The ratio tables keep only sales
    before the joined roll row's assessment year (RATIO_WINDOW_RULE); the recent-build
    tables keep every qualified sale (RECENT_WINDOW_NOTE)."""
    s_co = np.asarray(sales["co_no"], dtype=np.int64)
    s_id = np.asarray(sales["parcel_id"], dtype=object)
    ok = qualified(sales["qual_cd"], sales["multi_par_sal"], sales["sale_prc"])
    n_co = np.asarray(nal["co_no"], dtype=np.int64)
    n_id = np.asarray(nal["parcel_id"], dtype=object)
    index = {
        (int(c), str(p)): i for i, (c, p) in enumerate(zip(n_co, n_id, strict=True))
    }
    pos = np.array(
        [index.get((int(c), str(p)), -1) for c, p in zip(s_co, s_id, strict=True)],
        dtype=np.int64,
    )
    ok &= pos >= 0
    rows = np.flatnonzero(ok)
    at = pos[rows]
    price = np.asarray(sales["sale_prc"], dtype=np.float64)[rows]
    year = np.asarray(sales["sale_yr"], dtype=np.float64)[rows]
    jv = np.asarray(nal["jv"], dtype=np.float64)[at]
    use = np.asarray(nal["dor_uc"], dtype=object)[at]
    built = np.asarray(nal["act_yr_blt"], dtype=np.float64)[at]
    area = np.asarray(nal["tot_lvg_area"], dtype=np.float64)[at]
    fips = [fips_of[int(c)] for c in s_co[rows]]
    counties = sorted({fips_of[int(c)] for c in np.unique(n_co)})
    asmnt = np.asarray(nal["asmnt_yr"], dtype=np.float64)[at]
    no_year = ~np.isfinite(asmnt) | ~np.isfinite(year)
    before = ~no_year & (year < asmnt)
    with np.errstate(invalid="ignore", divide="ignore"):
        log_ratio = np.where((jv > 0) & before, np.log(price / jv), np.nan)
    has = np.isfinite(log_ratio)
    window = {
        "rule": RATIO_WINDOW_RULE,
        "assessment_years": sorted({int(y) for y in asmnt if np.isfinite(y)}),
        "joined": int(rows.size),
        "kept": int(np.count_nonzero(before)),
        "dropped_on_or_after_assessment": int(np.count_nonzero(~no_year & ~before)),
        "dropped_no_assessment_year": int(np.count_nonzero(no_year)),
        "kept_with_positive_just_value": int(np.count_nonzero(has)),
    }
    ratio = shrunk_cells(
        [f for f, h in zip(fips, has, strict=True) if h],
        [str(u) for u, h in zip(use, has, strict=True) if h],
        log_ratio[has],
        regions,
        counties,
    )
    county_ratio = shrunk_cells(
        [f for f, h in zip(fips, has, strict=True) if h],
        ["all"] * int(np.count_nonzero(has)),
        log_ratio[has],
        regions,
        counties,
    )
    age = year - built
    recent = (
        np.isin(use, ONE_UNIT_CODES)
        & np.isfinite(age)
        & (age >= 0)
        & (age <= RECENT_YEARS)
        & np.isfinite(area)
        & (area > 0)
    )
    pick = np.flatnonzero(recent)
    key = ["1-unit"] * pick.size
    rfips = [fips[i] for i in pick]
    price_sqft = shrunk_cells(
        rfips, key, np.log(price[pick] / area[pick]), regions, counties
    )
    sqft_sf = shrunk_cells(rfips, key, np.log(area[pick]), regions, counties)
    return SalesStats(
        ratio=ratio,
        county_ratio=county_ratio,
        price_sqft=price_sqft,
        sqft_sf=sqft_sf,
        sale_years=tuple(sorted({int(y) for y in year if np.isfinite(y)})),
        ratio_window=window,
        new_build_sqft=new_build_mean_sqft(nal, fips_of),
    )


def loa_flag(ratio: Any, loa_ratio: Any) -> Array:
    """Return True where the sale / just ratio differs from the DOR Level-of-
    Assessment ratio by more than LOA_TOLERANCE (D-1.16; a check only, never used
    as a value). NaN on either side is not flagged."""
    r = np.asarray(ratio, dtype=np.float64)
    a = np.asarray(loa_ratio, dtype=np.float64)
    with np.errstate(invalid="ignore", divide="ignore"):
        off = np.abs(r / a - 1.0) > LOA_TOLERANCE
    return np.asarray(off & np.isfinite(r) & np.isfinite(a), dtype=bool)


@dataclass(frozen=True)
class ParcelSales:
    """Per parcel arrays the pro forma reads (NaN: NOT FOUND for that parcel)."""

    sale_ratio: Array  # sale / just of the parcel's county x use (acquisition)
    just_over_market: Array  # 1 / the county's all-use ratio (effective tax rate)
    price_sqft: Array  # county 1-unit recent-build price per sq ft (for-sale value)
    sqft_sf: Array  # county 1-unit recent-build median living area (unit_sqft_sf)


def per_parcel(
    stats: SalesStats | None, county_fips: Sequence[str], use_code: Sequence[Any]
) -> ParcelSales | None:
    """Return ParcelSales for the parcels, or None without SDF data (the pro forma
    then keeps the behaviour before V14a, labelled NOT FOUND)."""
    if stats is None:
        return None
    fips = [str(f) for f in county_fips]
    use = ["" if u is None else str(u) for u in use_code]
    present, inverse = np.unique(np.asarray(fips, dtype=object), return_inverse=True)
    inverse = inverse.reshape(-1)

    def by_county(table: CellTable, key: str) -> Array:
        return table.lookup(list(present), [key] * len(present))[inverse]

    pairs = sorted(set(zip(fips, use, strict=True)))
    vals = stats.ratio.lookup([p[0] for p in pairs], [p[1] for p in pairs])
    look = dict(zip(pairs, vals, strict=True))
    ratio = np.array([look[(f, u)] for f, u in zip(fips, use, strict=True)])
    with np.errstate(divide="ignore", invalid="ignore"):
        jm = 1.0 / by_county(stats.county_ratio, "all")
    return ParcelSales(
        sale_ratio=ratio,
        just_over_market=jm,
        price_sqft=by_county(stats.price_sqft, "1-unit"),
        sqft_sf=by_county(stats.sqft_sf, "1-unit"),
    )


VIEW = "sales"
# V14b WP2 (V14a follow-up 2): SDF sale prices (sale years 2025 and 2026) are used as
# recorded; no deflator is applied, so every price and ratio is nominal.
PRICE_BASIS = "nominal USD, not deflated (SDF sale prices as recorded, no CPI deflator)"


def read_sales_stats(
    con: Any, regions: Mapping[str, str], fips_of: Mapping[int, str]
) -> SalesStats | None:
    """Return sales_stats over the store's sales and parcel_attributes views (the
    run's counties are every county in the sales view), or None without a sales
    view (no SDF in the store: NOT FOUND, the pre-V14a behaviour)."""
    names = {
        str(r[0])
        for r in con.sql(
            "SELECT view_name FROM duckdb_views() WHERE NOT internal"
        ).fetchall()
    }
    if VIEW not in names or "parcel_attributes" not in names:
        return None
    s = con.sql(
        "SELECT co_no, parcel_id, qual_cd, sale_yr, sale_prc, multi_par_sal FROM sales"
    ).fetchnumpy()
    a = con.sql(
        "SELECT co_no, parcel_id, dor_uc, jv, act_yr_blt, tot_lvg_area, asmnt_yr FROM "
        "parcel_attributes WHERE co_no IN (SELECT DISTINCT co_no FROM sales)"
    ).fetchnumpy()
    return sales_stats(
        {k: _plain(v) for k, v in s.items()},
        {k: _plain(v) for k, v in a.items()},
        regions,
        fips_of,
    )


def _plain(values: Any) -> Array:
    """Return a fetchnumpy column with masked values as None (text) or NaN (numbers)."""
    if isinstance(values, np.ma.MaskedArray):
        mask = np.ma.getmaskarray(values)
        if values.dtype.kind in "iuf":
            out = np.asarray(values.data, dtype=np.float64).copy()
            out[mask] = np.nan
            return out
        text = np.asarray(values.data, dtype=object).copy()
        text[mask] = None
        return text
    return np.asarray(values)
