"""This module gives the hard construction cost per unit of each county and BPS class.

The cost is the Census BPS permit value per unit of the county and structure class
in year t-1 (D-1.11); an empty cell (0 units) is filled by the county pooled over
t-1..t-5, then its regional planning council, then the state, earlier years carried
to t-1 by the state x class value-per-unit ratio, each fill labelled estimate with its
level. Session V13 made it; the table is built once per run, a few hundred cells.
"""

from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any

import numpy as np
import numpy.typing as npt

from b2p.options import BPS_CLASSES, spec

Array = npt.NDArray[Any]

# Fallback levels per cell, in ladder order; not_found means no BPS units at any level.
LEVELS: tuple[str, ...] = ("own", "pooled_county", "rpc", "state", "not_found")
# Years pooled by the fallback levels: t-1 back to t-5 (D-1.11).
WINDOW_YEARS = 5
_LABEL = {"own": "bps", "not_found": "NOT FOUND"}  # every other level: estimate
VIEW = "construction_cost"  # the store view of the construction-cost-bps layer


@dataclass(frozen=True, eq=False)
class HardCostTable:
    """Hard cost per unit per county (rows, sorted FIPS) and BPS class (columns).

    value is USD per unit at year t-1 (NaN where not_found); level indexes LEVELS;
    label is "bps" (own cell), "estimate" (a fallback) or "NOT FOUND". year_rule
    says how year was picked.
    """

    year: int
    year_rule: str
    counties: tuple[str, ...]
    value: Array
    level: Array
    label: Array

    def cells(self) -> list[dict[str, Any]]:
        """Return every cell as a JSON-ready row (run.json)."""
        out = []
        for i, county in enumerate(self.counties):
            for k, cls in enumerate(BPS_CLASSES):
                v = float(self.value[i, k])
                out.append(
                    {
                        "county_fips": county,
                        "structure": cls,
                        "value_per_unit_usd": None if np.isnan(v) else v,
                        "level": LEVELS[int(self.level[i, k])],
                        "label": str(self.label[i, k]),
                    }
                )
        return out


def _ratio(value: Array, units: Array) -> Array:
    out = np.full(np.shape(value), np.nan)
    np.divide(value, units, out=out, where=units > 0)
    return out


def build_hard_cost(
    year: Array,
    county_fips: Array,
    structure: Array,
    units: Array,
    value_usd: Array,
    regions: Mapping[str, str],
    bps_year: int | None = None,
) -> HardCostTable:
    """Return the county x class hard cost table from BPS rows (one per year, county
    and structure; all counties present are read, as the pooled levels need them).

    bps_year is t-1 (the run origin's year minus one); None takes the latest BPS
    year present. Own: value / units of t-1. Pooled county, RPC and state: over the
    years t-1..t-5 with units, sum(value x r_y) / sum(units), r_y = state value per
    unit of the class in t-1 over that in year y (a year whose ratio is unknown, no
    state units in t-1 or y, is left out). regions maps county FIPS to its regional
    planning council (s.186.512 F.S. in the state pack); counties it lacks have no
    RPC level.
    """
    yr = np.asarray(year, dtype=np.int64)
    if yr.size == 0:
        raise ValueError("no BPS rows: the construction-cost-bps layer is empty")
    rule = "origin year - 1 (given)"
    if bps_year is None:
        bps_year, rule = int(yr.max()), "latest BPS year present (no origin year set)"
    years = np.arange(bps_year - WINDOW_YEARS + 1, bps_year + 1)  # t-5 .. t-1
    fips = np.asarray(county_fips, dtype=object).astype(str)
    counties = tuple(sorted(set(fips.tolist()) | set(regions)))
    cls = {c: k for k, c in enumerate(BPS_CLASSES)}
    st = np.array([cls.get(s, -1) for s in np.asarray(structure, dtype=object)])
    keep = (yr >= years[0]) & (yr <= years[-1]) & (st >= 0)
    ci = np.searchsorted(np.array(counties), fips[keep])
    yi, ki = yr[keep] - years[0], st[keep]
    shape = (years.size, len(counties), len(BPS_CLASSES))
    u = np.zeros(shape)
    v = np.zeros(shape)
    np.add.at(u, (yi, ci, ki), np.nan_to_num(np.asarray(units, float)[keep]))
    np.add.at(v, (yi, ci, ki), np.nan_to_num(np.asarray(value_usd, float)[keep]))

    state = _ratio(v.sum(axis=1), u.sum(axis=1))  # (years, classes)
    carry = state[-1][None, :] / state  # r_y; NaN where unknown
    usable = np.isfinite(carry)[:, None, :] & (u > 0)
    vc = np.where(usable, v * np.where(np.isfinite(carry), carry, 0.0)[:, None, :], 0.0)
    uc = np.where(usable, u, 0.0)
    pooled_v, pooled_u = vc.sum(axis=0), uc.sum(axis=0)  # (counties, classes)

    region_ids = sorted(set(regions.values()))
    rid = np.array(
        [region_ids.index(regions[c]) if c in regions else -1 for c in counties]
    )
    rv = np.zeros((len(region_ids), len(BPS_CLASSES)))
    ru = np.zeros_like(rv)
    has = rid >= 0
    np.add.at(rv, rid[has], pooled_v[has])
    np.add.at(ru, rid[has], pooled_u[has])
    region_value = np.full(pooled_v.shape, np.nan)
    region_value[has] = _ratio(rv, ru)[rid[has]]

    ladder = (
        _ratio(v[-1], u[-1]),
        _ratio(pooled_v, pooled_u),
        region_value,
        np.broadcast_to(
            _ratio(pooled_v.sum(axis=0), pooled_u.sum(axis=0)), v[-1].shape
        ),
    )
    value = np.full(v[-1].shape, np.nan)
    level = np.full(v[-1].shape, LEVELS.index("not_found"), dtype=np.int8)
    for i, candidate in enumerate(ladder):
        take = np.isnan(value) & np.isfinite(candidate)
        value[take] = candidate[take]
        level[take] = i
    label = np.array([_LABEL.get(name, "estimate") for name in LEVELS], dtype=object)
    return HardCostTable(
        year=int(bps_year),
        year_rule=rule,
        counties=counties,
        value=value,
        level=level,
        label=label[level],
    )


def read_hard_cost(
    con: Any, regions: Mapping[str, str], bps_year: int | None = None
) -> HardCostTable | None:
    """Return build_hard_cost over the store's construction_cost view (every county
    row, a few thousand), or None when the store has no such view."""
    names = {
        str(r[0])
        for r in con.sql(
            "SELECT view_name FROM duckdb_views() WHERE NOT internal"
        ).fetchall()
    }
    if VIEW not in names:
        return None
    t = con.sql(
        f"SELECT year, county_fips, structure, units, value_usd FROM {VIEW}"  # noqa: S608
    ).fetchnumpy()
    return build_hard_cost(
        t["year"], t["county_fips"], t["structure"], t["units"], t["value_usd"],
        regions, bps_year,
    )  # fmt: skip


def per_parcel(table: HardCostTable | None, parcel_fips: Array) -> tuple[Array, Array]:
    """Return per parcel and BPS class the hard cost per unit and its level, shapes
    (n, classes); a county outside the table (or no table) is NaN, not_found."""
    fips = np.asarray(parcel_fips, dtype=object)
    n, k = fips.size, len(BPS_CLASSES)
    if table is None or n == 0:
        return np.full((n, k), np.nan), np.full(
            (n, k), LEVELS.index("not_found"), np.int8
        )
    known = np.array(table.counties)
    present, inverse = np.unique(fips.astype(str), return_inverse=True)
    pos = np.searchsorted(known, present)
    pos = np.minimum(pos, known.size - 1)
    hit = known[pos] == present
    value = np.full((present.size, k), np.nan)
    level = np.full((present.size, k), LEVELS.index("not_found"), np.int8)
    value[hit] = table.value[pos[hit]]
    level[hit] = table.level[pos[hit]]
    inverse = inverse.reshape(-1)
    return value[inverse], level[inverse]


def fallback_shares(
    table: HardCostTable,
    atom_county: Array,
    atom_class: Array,
    counties: tuple[str, ...] | None = None,
) -> dict[str, dict[str, dict[str, float]]]:
    """Return per BPS class the share of counties (the given ones, else the table's)
    and of atoms (one county and class index per atom) at each fallback level."""
    pick = table.counties if counties is None else counties
    rows = np.array([table.counties.index(c) for c in pick], dtype=np.int64)
    a_county = np.asarray(atom_county, dtype=object).astype(str)
    a_class = np.asarray(atom_class, dtype=np.int64)
    a_row = np.searchsorted(np.array(table.counties), a_county)
    out: dict[str, dict[str, dict[str, float]]] = {}
    for k, cls in enumerate(BPS_CLASSES):
        lv = table.level[rows, k]
        mine = a_class == k
        al = table.level[a_row[mine], k]
        out[cls] = {
            "counties": {
                name: float(np.mean(lv == i)) if lv.size else 0.0
                for i, name in enumerate(LEVELS)
            },
            "atoms": {
                name: float(np.mean(al == i)) if al.size else 0.0
                for i, name in enumerate(LEVELS)
            },
        }
    return out


SOURCE = (
    "Census Building Permits Survey county annual files (construction-cost-bps "
    "layer), value_usd / units, https://www2.census.gov/econ/bps/County/. "
    # V11e WP2c (lead decision "For-sale cost fix"): what BPS valuation measures.
    "BPS valuation is the cost of constructing the structure (materials and labor; "
    "no land, not a sales value): Census BPS definitions "
    "https://www.census.gov/construction/bps/definitions.html and the BPS reference "
    "https://www2.census.gov/about/partners/sdc/resources/bpref.pdf. For-sale 1-unit "
    "options price it per sq ft as value per unit / the mean living area of the same "
    "year's new 1-unit builds (FI-15, b2p.sales.NEW_BUILD_RULE)"
)


def hard_cost_report(
    table: HardCostTable | None, counties: list[str]
) -> dict[str, Any]:
    """Return the run.json block of the hard cost: year, rule, cells of the run's
    counties and the fallback share per class over them (D-1.11)."""
    if table is None:
        return {
            "year": None,
            "note": "construction-cost-bps is not in the store: every unit option's "
            "hard cost is NOT FOUND (not computed)",
        }
    pick = tuple(c for c in counties if c in table.counties)
    shares = fallback_shares(table, np.array([], dtype=object), np.array([]), pick)
    return {
        "year": table.year,
        "year_rule": table.year_rule,
        "source": SOURCE,
        "label": "estimate (BPS valuation is a proxy for hard cost; the 5+ class "
        "carries the scale s, classes 1 to 4 their own sweep, D-1.11)",
        "levels": list(LEVELS),
        "cells": [r for r in table.cells() if r["county_fips"] in pick],
        "fallback_share_counties": {c: s["counties"] for c, s in shares.items()},
    }


def run_fallback_shares(
    cells: list[dict[str, Any]],
    strata: list[tuple[str, str]],
    atom_stratum: Array,
) -> dict[str, dict[str, dict[str, float]]]:
    """Return per BPS class the share of the run's counties and of its histogram
    atoms at each fallback level (D-1.11 run report). cells are the run.json
    hard_cost cells of every chunk; strata are (county FIPS, option) per stratum;
    an ADU stratum has no class and is left out."""
    level = {
        (c["county_fips"], c["structure"]): LEVELS.index(c["level"]) for c in cells
    }
    counties = sorted({c["county_fips"] for c in cells})
    st = np.asarray(atom_stratum, dtype=np.int64)
    classes = [spec(o).bps_class for _, o in strata]
    per_stratum = np.array(
        [
            -1 if c is None else level.get((f, c), -2)
            for (f, _), c in zip(strata, classes, strict=True)
        ],
        dtype=np.int64,
    )
    cls_of = np.array(
        [-1 if c is None else BPS_CLASSES.index(c) for c in classes], dtype=np.int64
    )
    a_level = per_stratum[st] if st.size else np.zeros(0, np.int64)
    a_class = cls_of[st] if st.size else np.zeros(0, np.int64)
    out: dict[str, dict[str, dict[str, float]]] = {}
    for k, cls in enumerate(BPS_CLASSES):
        lv = np.array([level.get((c, cls), -2) for c in counties], dtype=np.int64)
        al = a_level[a_class == k]
        out[cls] = {
            "counties": {
                n: float(np.mean(lv == i)) if lv.size else 0.0
                for i, n in enumerate(LEVELS)
            },
            "atoms": {
                n: float(np.mean(al == i)) if al.size else 0.0
                for i, n in enumerate(LEVELS)
            },
        }
    return out
