"""This module computes e0 with the denominator the team lead chose (STATUS "e0
denominator and beta", 2026-11-16): the study quantity of Buchler and Lutz (WP Table 3
p.31, Table 1 p.18), living space on the treated land relative to that land's own
living space. Session V20 made it.

- Treated atoms: today atoms whose units change between the base and the +10%
  capacity run in some valid slot (treated).
- Treated area: the whole 100 m cells (validation/protocol.yaml e0_treated_area) that
  hold a treated parcel; a parcel belongs to the cell holding its parcels-fgio point.
- H0: NAL TOT_LVG_AREA of the residential parcels (DOR use 000-009 with units) in those
  cells; new floor area = five-year units on the atoms in those cells x
  unit_sqft_multi (estimate).
- e = ln((H0 + sqft U1) / (H0 + sqft U0)) / ln(1.1), alpha fitted per draw on every
  atom (D-1.3) and the units summed over the atoms in the treated cells.
- beta: the registered point 0 with a labelled sweep over [0, beta_cap]
  (protocol.beta_rule); the D-1.39 two-point floor/ceiling mapping is not used.
"""

from __future__ import annotations

import dataclasses
import math
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import numpy as np
import pyproj

from b2p import fit, hazard, protocol
from b2p.rules import parse_yaml

NO_CELL = np.iinfo(np.int64).min
SQFT_PER_SQM = 10.763910416709722  # 1 / 0.3048^2 (international foot)
CHANGE = fit.CHANGE


@dataclass(frozen=True)
class CellRule:
    cell_m: float
    crs: str
    origin: str
    point: str
    residential_codes: tuple[str, str]
    min_units: int
    unit_sqft_key: str


def cell_rule(
    path: Path = protocol.PROTOCOL, sha_path: Path = protocol.SHA_FILE
) -> CellRule:
    """The registered e0_treated_area rule; refuse an edited file or a missing rule."""
    protocol.check(path, sha_path)
    data: Any = parse_yaml(path.read_text(encoding="utf-8"), path.name)
    r = data.get("e0_treated_area")
    if not isinstance(r, dict):
        raise ValueError(f"refused: e0_treated_area is NOT FOUND in {path.name}")
    lo, hi = r["residential_use_codes"]
    rule = CellRule(float(r["cell_m"]), str(r["crs"]), str(r["origin"]),
                    str(r["point"]), (str(lo), str(hi)), int(r["min_units"]),
                    str(r["unit_sqft_key"]))  # fmt: skip
    if not rule.cell_m > 0:
        raise ValueError(f"e0_treated_area cell_m must be > 0, got {rule.cell_m}")
    return rule


def cells(lon: Any, lat: Any, rule: CellRule) -> tuple[Any, Any]:
    """The (i, j) cell of each point: floor(x / cell_m), floor(y / cell_m) in the rule's
    CRS (aligned to its origin); NO_CELL where the point is missing."""
    tr = pyproj.Transformer.from_crs("EPSG:4269", rule.crs, always_xy=True)
    lon = np.asarray(lon, dtype=np.float64)
    lat = np.asarray(lat, dtype=np.float64)
    ok = np.isfinite(lon) & np.isfinite(lat)
    i = np.full(lon.shape, NO_CELL, np.int64)
    j = np.full(lon.shape, NO_CELL, np.int64)
    if ok.any():
        x, y = tr.transform(lon[ok], lat[ok])
        i[ok] = np.floor(np.asarray(x) / rule.cell_m).astype(np.int64)
        j[ok] = np.floor(np.asarray(y) / rule.cell_m).astype(np.int64)
    return i, j


def treated(base: hazard.Atoms, plus: hazard.Atoms) -> Any:
    """Atoms whose units differ between the base and the +capacity run in some slot
    that is valid on either side."""
    valid = np.asarray(base.valid) | np.asarray(plus.valid)
    return (valid & (np.asarray(plus.units) != np.asarray(base.units))).any(axis=1)


@dataclass(frozen=True)
class YearArea:
    in_cell: Any  # (atoms,) True for an atom whose parcel lies in a treated cell
    h0_sqft: float
    cells: int
    cell_parcels: int
    mean_cell_sqm: float


def year_area(
    *, atom_parcels: Sequence[str], treated: Any, parcel_ids: Sequence[str],
    lon: Any, lat: Any, nal_ids: Sequence[str], nal_units: Sequence[Any],
    nal_area: Sequence[Any], nal_use: Sequence[Any], rule: CellRule,
) -> YearArea:  # fmt: skip
    """One fit year's treated cells and their residential living area (H0)."""
    i, j = cells(lon, lat, rule)
    cell = {p: (a, b) for p, a, b in zip(parcel_ids, i, j, strict=True) if a != NO_CELL}
    tcells = {cell[p] for p, t in zip(atom_parcels, treated, strict=True)
              if t and p in cell}  # fmt: skip
    in_cell = np.array([cell.get(p) in tcells for p in atom_parcels], dtype=bool)
    lo, hi = rule.residential_codes
    h0 = 0.0
    n = 0
    for pid, units, area, use in zip(nal_ids, nal_units, nal_area, nal_use,
                                     strict=True):  # fmt: skip
        if cell.get(pid) not in tcells:
            continue
        n += 1
        code = str(use or "")
        if (units or 0) >= rule.min_units and lo <= code <= hi and len(code) == 3:
            h0 += float(area or 0)
    k = len(tcells)
    return YearArea(in_cell, h0, k, n, h0 / k / SQFT_PER_SQM if k else math.nan)


def subset(pair: fit.CapacityPair, mask: Any) -> fit.CapacityPair:
    idx = np.flatnonzero(np.asarray(mask, bool))

    def take(a: hazard.Atoms) -> hazard.Atoms:
        adu = (
            None if a.adu is None else hazard.Adu(*(np.asarray(x)[idx] for x in a.adu))
        )
        return dataclasses.replace(
            a, row=np.asarray(a.row)[idx], county=np.asarray(a.county)[idx],
            parcels=np.asarray(a.parcels)[idx], millage=np.asarray(a.millage)[idx],
            fin=np.asarray(a.fin)[idx], carry=np.asarray(a.carry)[idx],
            cap=np.asarray(a.cap)[idx], units=np.asarray(a.units)[idx],
            cls=np.asarray(a.cls)[idx], group=np.asarray(a.group)[idx],
            for_sale=np.asarray(a.for_sale)[idx], valid=np.asarray(a.valid)[idx],
            adu=adu,
        )  # fmt: skip

    return fit.CapacityPair(take(pair.base), take(pair.plus), pair.scale, pair.rows)


@dataclass(frozen=True)
class EArea:
    e: float
    capacity_bound: float
    u0: float
    u1: float


def e_at(full: fit.CapacityPair, mask: Any, u: hazard.Draws, target: Any, sd: float,
         h0_sqft: float, sqft: float, beta: float) -> EArea:  # fmt: skip
    """e at one beta: alpha fitted per draw on every atom (D-1.3), five-year units on
    the atoms in the treated cells, base and +10% (and the base pick held, for the
    capacity-bound channel), as floor area over the cells' living area."""
    bv = np.full(u.n, float(beta))
    alpha = fit.fit_alpha(fit.picked(full.base, u), bv, target, sd).alpha
    sub = subset(full, mask)
    pb, pp = fit.picked(sub.base, u), fit.picked(sub.plus, u)
    ps = fit.picked_at(sub.plus, u, pb.slot)

    def total(p: fit.Picked) -> float:
        return float(fit.five_year_units(p, alpha, bv, sd).sum(axis=(1, 2)).mean())

    t0, t1, ts = total(pb), total(pp), total(ps)
    lg = math.log1p(CHANGE)
    e = math.log((h0_sqft + sqft * t1) / (h0_sqft + sqft * t0)) / lg
    cap = math.log((h0_sqft + sqft * ts) / (h0_sqft + sqft * t0)) / lg
    return EArea(e, cap, t0, t1)


def floor(full: fit.CapacityPair, mask: Any, u: hazard.Draws, target: Any, sd: float,
          h0_sqft: float, sqft: float) -> fit.Floor:  # fmt: skip
    """e0 (D-1.39 a) on the chosen denominator, as a fit.Floor for register_e0; the
    per-class elasticities are not defined for a shared floor-area stock (NaN)."""
    r = e_at(full, mask, u, target, sd, h0_sqft, sqft, 0.0)
    nan = dict.fromkeys(hazard.CLASSES, math.nan)
    return fit.Floor(
        r.e, r.capacity_bound, r.e - r.capacity_bound, nan, r.u0, r.u1,
        fit.DEFAULT_RULE, "stock_floor_area", CHANGE, sd, [], [],
    )  # fmt: skip


def beta_sweep(rule: protocol.BetaRule, beta_cap: float) -> Any:
    """The labelled sensitivity grid: sweep_points evenly on [0, beta_cap]."""
    return np.linspace(0.0, float(beta_cap), rule.sweep_points)


def beta_label(rule: protocol.BetaRule, beta: float) -> str:
    if beta == rule.point:
        return f"beta = {rule.point:g} (registered point; {rule.note})"
    return f"sensitivity: beta = {beta:g} ({rule.note})"
