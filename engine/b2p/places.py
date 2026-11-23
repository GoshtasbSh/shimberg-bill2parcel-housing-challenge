"""This module is the Municipality rollup engine (A2-10; STATUS "A2-10 rollup owner"):
per place and draw, the expected five-year permitted units and ADUs of every county,
scenario and side, read from the run's place-keyed atoms (route a, Session V07), with
the county's demand-ceiling share applied per draw and an exactness gate: places plus
unincorporated plus the county's new-plat line equal the county per draw.

Session V23 made it. A place is a Census place GEOID (places-census); '' is
unincorporated land. New plats (D-1.42) are a county line with no parcel, so they are
never spread over places. The V30 UI reads the place table; names come from the place
layer there.
"""

from __future__ import annotations

import io
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any, NamedTuple

import numpy as np
import pyarrow as pa  # type: ignore[import-untyped]
import pyarrow.parquet as pq  # type: ignore[import-untyped]

from b2p import hazard_run
from b2p.atoms import AtomSet
from b2p.methods import Resolved
from b2p.rqmc import sign_tol
from b2p.simulate import Group, Simulated

Array = Any

UNINCORPORATED = ""
# The gate's relative tolerance per draw, on max(|county|, 1) units. Places sum their
# atoms in another order than the county row, so the totals differ by float rounding
# only (measured on every run and printed in run.log); 1e-9 is far above that and far
# below one unit at any county size (design choice, `estimate`).
GATE_REL = 1e-9
PLACE_FILE = "places.parquet"
# V30 (checker 2026-11-22): the place rollup unit the app reads, written by every 2.x
# run next to PLACE_FILE (place_unit).
PLACE_UNIT_FILE = "places_unit.json"
PLACE_LAYER = "places-census"
TABLE_COLUMNS: tuple[str, ...] = (
    "county_fips", "scenario", "side", "place", "units", "adu", "new_plat",
)  # fmt: skip
# Parquet options for a deterministic file (no statistics, one row group).
_PARQUET: dict[str, Any] = {"compression": "zstd", "write_statistics": False}


class PlaceRow(NamedTuple):
    """One rollup row: a county, a scenario (or today), a side and a place."""

    county_fips: str
    scenario: str
    side: str
    place: str


@dataclass(frozen=True, eq=False)
class PlaceRollup:
    """The per-place outcomes of a run. units and adu (rows, draws) are the expected
    five-year permitted units from parcels (after the county's ceiling share) and the
    expected five-year ADUs; group (rows,) indexes groups (the simulation's (county,
    scenario, side) groups); new_plat (groups,) is each group's five-year new-plat
    units, the county line that no place holds."""

    rows: list[PlaceRow]
    group: Array
    groups: list[Group]
    units: Array
    adu: Array
    new_plat: Array

    def by_group(self) -> Array:
        """Return (groups, draws): each group's places summed in row order plus its
        new-plat line, the county figure the gate compares."""
        out = np.zeros((len(self.groups), self.units.shape[1]))
        if self.units.shape[0]:
            starts = np.flatnonzero(np.r_[True, np.diff(self.group) != 0])
            out[self.group[starts]] = np.add.reduceat(self.units, starts, axis=0)
        return out + self.new_plat[:, None]


def place_rows(found: AtomSet) -> tuple[list[PlaceRow], Array]:
    """Return the sorted rollup rows (county, scenario, side, place) of the atom
    set's geo cells (hazard_run.cell_keys) and, per cell, the index of its place
    row."""
    cells, _ = hazard_run.cell_keys(found)
    keys = [PlaceRow(r.county_fips, r.scenario, r.side, r.cell.place) for r in cells]
    rows = sorted(set(keys))
    index = {k: i for i, k in enumerate(rows)}
    return rows, np.array([index[k] for k in keys], dtype=np.int64)


def _sum_by(values: Array, key: Array, n_out: int) -> Array:
    """Return (n_out, draws): the rows of values summed per key, each key's rows
    added in their order (a stable sort, then np.add.reduceat), so the result is
    the same bytes on every run."""
    out = np.zeros((n_out, values.shape[1]))
    if values.shape[0]:
        order = np.argsort(key, kind="stable")
        k = key[order]
        starts = np.flatnonzero(np.r_[True, k[1:] != k[:-1]])
        out[k[starts]] = np.add.reduceat(values[order], starts, axis=0)
    return out


def rollup(
    found: AtomSet,
    annual: Mapping[str, float],
    run: Resolved,
    sim: Simulated,
) -> PlaceRollup:
    """Return the per-place outcomes of the run whose atoms are found and whose
    simulation sim (hazard_run.simulate with cells=True) holds each geo cell's units
    and ADUs before the ceiling. A place sums its cells; each place's units are then
    multiplied per draw by its group's ceiling share, the group's capped parcel
    units over the sum of its places' units, with the cap rule and limit of
    hazard_run.simulate, so the places of a group sum to the group within rounding
    (check). ADUs are never capped (D-1.41). No evaluate pass of its own."""
    if sim.cell_units is None or sim.cell_adu is None:
        raise ValueError("the place rollup needs simulate(..., cells=True)")
    rows, of_cell = place_rows(found)
    if sim.cell_units.shape[0] != of_cell.size:
        raise ValueError("the simulation's cells are not the rows of these atoms")
    where: dict[tuple[str, str, str], int] = {
        (g.county_fips, g.scenario, g.side): i for i, g in enumerate(sim.groups)
    }
    missing = sorted({(r.county_fips, r.scenario, r.side) for r in rows} - set(where))
    if missing:
        raise ValueError(f"place rows of groups the simulation lacks: {missing}")
    group = np.array(
        [where[(r.county_fips, r.scenario, r.side)] for r in rows], dtype=np.int64
    )
    units = _sum_by(np.asarray(sim.cell_units, np.float64), of_cell, len(rows))
    adu = _sum_by(np.asarray(sim.cell_adu, np.float64), of_cell, len(rows))
    n_groups = len(sim.groups)
    plat_g = (
        np.zeros(n_groups)
        if sim.new_plat is None
        else np.asarray(sim.new_plat, dtype=np.float64).sum(axis=1)
    )
    limit = hazard_run.five_year_limit(sim.groups, annual, run, plat_g)
    if limit is not None and units.shape[0]:
        total = _sum_by(units, group, n_groups)
        capped = run.demand_ceiling(total, limit)
        share = np.ones_like(total)
        np.divide(capped, total, out=share, where=total > 0.0)
        units *= share[group]
    return PlaceRollup(
        rows=rows, group=group, groups=list(sim.groups), units=units, adu=adu,
        new_plat=plat_g,
    )  # fmt: skip


def check(r: PlaceRollup, sim: Simulated) -> float:
    """Return the largest relative gap per draw between places plus unincorporated
    plus new plats and the county (permits, and ADUs), on max(|county|, 1); raise
    ValueError (the exactness gate) above GATE_REL or when the groups differ."""
    if list(r.groups) != list(sim.groups):
        raise ValueError("the place rollup and the simulation have different groups")
    want = np.asarray(sim.permits, dtype=np.float64)[:, :, 0]
    got = r.by_group()
    worst = float((np.abs(got - want) / np.maximum(np.abs(want), 1.0)).max(initial=0))
    if sim.adu is not None:
        adu = np.zeros_like(sim.adu, dtype=np.float64)
        if r.adu.shape[0]:
            np.add.at(adu, r.group, r.adu)
        gap = np.abs(adu - sim.adu) / np.maximum(np.abs(sim.adu), 1.0)
        worst = max(worst, float(gap.max(initial=0)))
    if not worst <= GATE_REL:
        raise ValueError(
            f"place rollup exactness gate: places + unincorporated + new plats miss "
            f"the county by {worst:.3e} (relative, > {GATE_REL:g})"
        )
    return worst


def place_table(r: PlaceRollup) -> pa.Table:
    """Return the rollup as one table: per row its codes, units and adu as
    fixed-size lists of the draws, and its group's new-plat line (no parcel id,
    address or owner)."""
    n = int(r.units.shape[1]) if r.units.ndim == 2 else 0

    def draws(x: Array) -> pa.Array:
        flat = pa.array(np.ascontiguousarray(x, dtype=np.float64).reshape(-1))
        return pa.FixedSizeListArray.from_arrays(flat, n)

    return pa.table(
        {
            "county_fips": pa.array([x.county_fips for x in r.rows], pa.string()),
            "scenario": pa.array([x.scenario for x in r.rows], pa.string()),
            "side": pa.array([x.side for x in r.rows], pa.string()),
            "place": pa.array([x.place for x in r.rows], pa.string()),
            "units": draws(r.units),
            "adu": draws(r.adu),
            # the row's group five-year new-plat units, repeated on each place row
            # of the group and counted once per group (the county line)
            "new_plat": pa.array(
                np.asarray(r.new_plat, np.float64)[np.asarray(r.group, np.int64)]
                if r.units.shape[0]
                else np.zeros(0)
            ),
        }
    )


def table_bytes(r: PlaceRollup) -> bytes:
    """Return the place table as Parquet bytes (deterministic: one row group, no
    statistics), the run's PLACE_FILE."""
    sink = io.BytesIO()
    t = place_table(r)
    pq.write_table(t, sink, row_group_size=max(t.num_rows, 1), **_PARQUET)
    return sink.getvalue()


def ipc_bytes(r: PlaceRollup) -> int:
    """Return the Arrow IPC file bytes of the place table (counted in the D-4.4 cap)."""
    sink = io.BytesIO()
    t = place_table(r)
    with pa.ipc.new_file(sink, t.schema) as writer:
        writer.write_table(t)
    return len(sink.getvalue())


TODAY_SIDE = "today"


def _band(x: Array, tol: float = 0.0) -> dict[str, float]:
    """The median and 80% interval of draws, with a running maximum so p10 <= median
    <= p90 exactly (as b2p.aggregate bands them); a value within tol (rqmc.sign_tol
    of the county's largest |today|) is exactly 0, as the state and county results
    (audit of run c120eab3, lead 2026-11-23: rounding noise is not a number)."""
    q = np.maximum.accumulate(np.percentile(np.asarray(x, np.float64), [10, 50, 90]))
    q = np.where(np.abs(q) <= tol, 0.0, q)
    return {
        "median": float(q[1]) + 0.0,
        "p10": float(q[0]) + 0.0,
        "p90": float(q[2]) + 0.0,
    }


def place_unit(
    table: pa.Table,
    names: Mapping[str, str],
    run_hash: str,
    county_diff: Mapping[tuple[str, str], Array] | None = None,
) -> dict[str, Any]:
    """Return the place rollup unit the app reads (A2-10 UI, Session V30): per county
    and bill scenario, each named place's bill minus today five-year permitted units
    paired by draw, unincorporated land, the county's new-plat line and the county
    total (their per-draw sum), each as median and 80% interval. A scenario pairs
    with its own today rows when it has them, else with the shared today; a place
    missing on one side counts 0. With county_diff (the run's per-draw county
    outcomes, b2p.outcome_draws) matches_county says whether the total equals the
    run's county outcome in every draw (GATE_REL); without it the check is None.
    names maps a place GEOID to its name (None when the layer has none)."""
    missing = [c for c in TABLE_COLUMNS if c not in table.column_names]
    if missing:
        raise ValueError(f"the place table lacks the columns {missing}")
    rows = table.to_pydict()
    n = len(rows["county_fips"])
    units: dict[tuple[str, str, str, str], Array] = {}
    plat: dict[tuple[str, str, str], float] = {}
    for i in range(n):
        key = (
            rows["county_fips"][i],
            rows["scenario"][i],
            rows["side"][i],
            rows["place"][i],
        )
        units[key] = np.asarray(rows["units"][i], np.float64)
        plat[key[:3]] = float(rows["new_plat"][i])
    sizes = sorted({len(v) for v in units.values()})
    if len(sizes) > 1:
        raise ValueError(
            f"every place row needs the same number of draws; the table has {sizes}"
        )
    draws = sizes[0] if sizes else 0
    zero = np.zeros(draws)
    groups = sorted({(c, s) for (c, s, side, _) in units if side == "bill"})
    out = []
    for c, s in groups:
        today_s = s if any(k[:3] == (c, s, TODAY_SIDE) for k in units) else TODAY_SIDE
        names_here = sorted({k[3] for k in units if k[0] == c and k[1] in (s, today_s)})
        diff = {
            p: units.get((c, s, "bill", p), zero)
            - units.get((c, today_s, TODAY_SIDE, p), zero)
            for p in names_here
        }
        plat_d = plat.get((c, s, "bill"), 0.0) - plat.get((c, today_s, TODAY_SIDE), 0.0)
        total = sum(diff.values(), zero) + plat_d
        today_total = sum(
            (units.get((c, today_s, TODAY_SIDE, p), zero) for p in names_here), zero
        ) + plat.get((c, today_s, TODAY_SIDE), 0.0)
        tol = float(sign_tol(float(np.abs(today_total).max(initial=0.0))))
        named = sorted(
            (p for p in diff if p != UNINCORPORATED),
            key=lambda p: (-float(np.median(diff[p])), p),
        )
        matches: bool | None = None
        if county_diff is not None and (s, c) in county_diff:
            run = np.asarray(county_diff[(s, c)], np.float64)
            if run.shape != total.shape:
                raise ValueError(
                    f"the county outcome of {c} {s} has {run.size} draws; the place "
                    f"table has {total.size}"
                )
            gap = np.abs(total - run) / np.maximum(np.abs(run), 1.0)
            matches = bool(
                run.shape == total.shape and float(gap.max(initial=0)) <= GATE_REL
            )
        out.append(
            {
                "county_fips": c,
                "scenario": s,
                "places": [
                    {"place": p, "name": names.get(p), **_band(diff[p], tol)}
                    for p in named
                ],
                "unincorporated": _band(diff.get(UNINCORPORATED, zero), tol),
                "new_plat": _band(np.full(draws, plat_d), tol),
                "county": _band(total, tol),
                "matches_county": matches,
            }
        )
    return {"run_hash": run_hash, "unit": "places", "counties": out}


def place_names(data: Path | None) -> dict[str, str]:
    """Return place GEOID -> Census name from the places-census layer under data
    (the run's data folder), or {} when there is no such layer (the unit then names
    a place by its code); the names come from the layer, never written here."""
    if data is None:
        return {}
    from b2p.datalock import layer_dir

    try:
        folder = layer_dir(PLACE_LAYER, data)
    except (OSError, ValueError, KeyError):
        return {}
    out: dict[str, str] = {}
    for f in sorted(folder.rglob("*.parquet")) if folder.is_dir() else []:
        t = pq.read_table(f, columns=["place_geoid", "name"])
        for g, n in zip(
            t["place_geoid"].to_pylist(), t["name"].to_pylist(), strict=True
        ):
            if isinstance(g, str) and isinstance(n, str):
                out[g] = n
    return out


__all__ = [
    "PLACE_UNIT_FILE",
    "place_names",
    "place_unit",
    "GATE_REL",
    "PLACE_FILE",
    "TABLE_COLUMNS",
    "UNINCORPORATED",
    "PlaceRollup",
    "PlaceRow",
    "check",
    "ipc_bytes",
    "place_rows",
    "place_table",
    "rollup",
    "table_bytes",
]
