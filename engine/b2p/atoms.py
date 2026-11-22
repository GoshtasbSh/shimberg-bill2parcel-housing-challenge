"""This module builds the hazard atoms of a deterministic run on the full ARCH-10 key
and measures them once (B7a-1): the atom count and the Arrow IPC file bytes the
256 MB cap of D-4.4 (amended 2026-11-10) is counted on.

Session V17 made it (WP2). An atom is every lot of one output row with the same
numbers in every option slot. The key is the side and scenario, the county, the geo
cell (D-4.4), the rule pattern code (D-1.32: the ids of the rules that changed one
of the lot's field values, the run's causing_rules), the fee_stack_id (the lot's
fee area, the county and place whose impact-fee rows stack, D-1.20) and, per option
slot, the valuation path (D-1.44) with the slot's USD values. Lots that differ in
any part never share an atom. Session V18 (WP3) added fold_patterns: at most two rule
patterns per scenario keep their own rows, the rest fold into "other" (D-1.32).
"""

import io
import json
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import numpy as np
import numpy.typing as npt
import pyarrow as pa  # type: ignore[import-untyped]
import pyarrow.compute as pc  # type: ignore[import-untyped]
import pyarrow.parquet as pq  # type: ignore[import-untyped]

from b2p.fees import fee_context
from b2p.hazard import CLASSES, Adu, Atoms, group_atoms
from b2p.histograms import NFIN, TODAY, FinanceTerms, GeoCell, geo_cells
from b2p.options import BPS_CLASSES, R_DEV_CLASSES, cost_group_index, spec
from b2p.pipeline import RUN_OPTIONS, read_parcels
from b2p.proforma import VALUATIONS
from b2p.store import COUNTY_FIPS

Array = npt.NDArray[Any]

# D-4.4 as amended by the team lead on 2026-11-10 (STATUS Decisions "D-4.4
# amendment"): 256 MB counted on Arrow IPC file bytes, MB = 10^6 bytes as in the
# D-4.4 size table (658k atoms x 15 x 8 B = 79 MB). Design choice, not a source.
CAP_BYTES = 256_000_000
ADU = "adu"
# The redevelopment option slots, in run order (the fixed tie order of D-1.1).
SLOTS: tuple[str, ...] = tuple(o for o in RUN_OPTIONS if o != ADU)

_SIDE = {
    "today": {
        "allowed": "allowed_today",
        "units": "units_today",
        "computed": "computed_today",
        "value": "value_today",
        "hard": "cost_hard_soft_today",
        "total": "cost_total_today",
        "floor": "threshold_today",
        "flood": "insurance_value_flood_today",
        "wind": "insurance_value_wind_today",
        "valuation": "valuation_today",
        "status": "status_today",
    },
    "bill": {
        "allowed": "allowed_under_bill",
        "units": "units_bill",
        "computed": "computed",
        "value": "value",
        "hard": "cost_hard_soft",
        "total": "cost_total",
        "floor": "threshold",
        "flood": "insurance_value_flood",
        "wind": "insurance_value_wind",
        "valuation": "valuation",
        "status": "status_bill",
    },
}


@dataclass(frozen=True)
class RowKey:
    """One output row of the atoms: a side of a scenario (today once per run, or a
    scenario's own today), a county, a geo cell, a rule pattern and a fee area."""

    scenario: str
    side: str
    county_fips: str
    cell: GeoCell
    pattern: str
    fee_area: tuple[str, str | None]


@dataclass(frozen=True, eq=False)
class AtomSet:
    """The run's atoms (b2p.hazard.Atoms, grouped), their row keys, the lots read
    per side and the slots set aside: missing[(scenario, side)] counts the option
    slots set aside as missing_inputs, eligibility's status missing_inputs plus
    allowed slots with units whose numbers are not computed or not finite or whose
    acquisition is not above 0 (never an atom value)."""

    atoms: Atoms
    rows: list[RowKey]
    lots: dict[tuple[str, str], int]
    missing: dict[tuple[str, str], int]
    # V20 WP2: with group False, the lot of each atom (its index in the run's lots,
    # side after side in the order lots lists them), so two runs pair lot by lot;
    # None for grouped atoms.
    lot: Array | None = None


# D-1.32: at most this many rule patterns per scenario keep their own output rows;
# the rest fold into PATTERN_OTHER (06-DESIGN D-1.32, "<= 2 rule patterns per
# scenario"). '' (no rule changed the lot) is not a rule pattern and keeps its row.
PATTERN_CAP = 2
PATTERN_OTHER = "other"


def fold_patterns(found: AtomSet, cap: int = PATTERN_CAP) -> AtomSet:
    """Return the atoms with at most cap rule patterns per scenario (D-1.32).

    Per scenario the cap patterns with the most lots (atom parcels over every side
    and county; ties by pattern text) keep their rows; every other non-empty
    pattern becomes PATTERN_OTHER, so rows that differ only in a folded pattern
    merge. Atoms keep their numbers: each county total is unchanged (the sum of its
    rows, within rounding), and "other" is the sum of the rows it replaces. The
    merged rows take the place of their first row; atoms are re-sorted by row
    (stable) and identical atoms merge (hazard.group_atoms). found itself is
    returned when no scenario has more than cap patterns. Raise ValueError when a
    real pattern is named PATTERN_OTHER."""
    rows = found.rows
    if any(k.pattern == PATTERN_OTHER for k in rows):
        raise ValueError(
            f"refused: a rule pattern is named {PATTERN_OTHER!r}, the fold row's name"
        )
    a = found.atoms
    lots = np.bincount(
        np.asarray(a.row, dtype=np.int64),
        weights=np.asarray(a.parcels, dtype=np.float64),
        minlength=len(rows),
    )
    per: dict[str, dict[str, float]] = {}
    for k, n in zip(rows, lots, strict=True):
        if k.pattern:
            by = per.setdefault(k.scenario, {})
            by[k.pattern] = by.get(k.pattern, 0.0) + float(n)
    keep = {
        sc: {p for p, _ in sorted(by.items(), key=lambda x: (-x[1], x[0]))[:cap]}
        for sc, by in per.items()
    }
    if all(len(by) <= cap for by in per.values()):
        return found
    new_of: dict[RowKey, int] = {}
    remap = np.empty(len(rows), dtype=np.int64)
    for i, k in enumerate(rows):
        if k.pattern and k.pattern not in keep[k.scenario]:
            k = RowKey(k.scenario, k.side, k.county_fips, k.cell, PATTERN_OTHER,
                       k.fee_area)  # fmt: skip
        remap[i] = new_of.setdefault(k, len(new_of))
    row = remap[np.asarray(a.row, dtype=np.int64)]
    order = np.argsort(row, kind="stable")
    d = a.adu
    moved = Atoms(
        row=row[order],
        n_rows=len(new_of),
        county=np.asarray(a.county)[order],
        parcels=np.asarray(a.parcels)[order],
        millage=np.asarray(a.millage)[order],
        fin=np.asarray(a.fin)[order],
        carry=np.asarray(a.carry)[order],
        cap=np.asarray(a.cap)[order],
        units=np.asarray(a.units)[order],
        cls=np.asarray(a.cls)[order],
        group=np.asarray(a.group)[order],
        for_sale=np.asarray(a.for_sale)[order],
        valid=np.asarray(a.valid)[order],
        tau=a.tau,
        adu=None
        if d is None
        else Adu(*(np.asarray(x)[order] for x in (d.fin, d.carry, d.cap, d.valid))),
    )
    return AtomSet(group_atoms(moved), list(new_of), found.lots, found.missing)


def atom_order(row: Array) -> Array:
    """The lot order of the atoms keyed_atoms builds: lots sorted by row, stable."""
    return np.argsort(row, kind="stable")


def keyed_atoms(
    key: Array,
    millage: Array,
    county: Array,
    slot_fin: Array,
    slot_units: Array,
    slot_sale: Array,
    slot_valid: Array,
    adu: Adu,
    finance: FinanceTerms | None,
    group: bool = True,
) -> tuple[Atoms, Array]:
    """Return the grouped atoms of n lots and the distinct row keys they use.

    key (n, c) int64 holds each lot's row key parts (any c columns: side, county,
    geo cell, pattern, fee area); rows are the sorted distinct keys. slot_* are
    (n, len(SLOTS)) per redevelopment slot (slot_fin (n, len(SLOTS), NFIN));
    adu is the ADU option per lot. Lots with equal keys and equal numbers merge;
    group False keeps one atom per lot (the upper bound of the count).
    """
    key = np.ascontiguousarray(key, dtype=np.int64)
    n = key.shape[0]
    if key.ndim != 2 or n == 0:
        rows = np.zeros((0, key.shape[1] if key.ndim == 2 else 0), dtype=np.int64)
        row = np.zeros(0, dtype=np.int64)
    else:
        rows, row = np.unique(key, axis=0, return_inverse=True)
        row = row.reshape(-1)
    order = atom_order(row)
    k = len(SLOTS)
    carry = (
        np.zeros(k) if finance is None else np.array([finance.alpha[o] for o in SLOTS])
    )
    cap = np.ones(k) if finance is None else np.array([finance.cap[o] for o in SLOTS])
    tau = 0.0 if finance is None or not np.isfinite(finance.tau) else finance.tau
    cls = np.array([CLASSES.index(str(spec(o).bps_class)) for o in SLOTS])
    cost_group = np.array([cost_group_index(o) for o in SLOTS])
    a_carry = 0.0 if finance is None else finance.alpha[ADU]
    a_cap = 1.0 if finance is None else finance.cap[ADU]
    valid = np.asarray(slot_valid, dtype=bool)[order]
    atoms = Atoms(
        row=row[order],
        n_rows=int(rows.shape[0]),
        county=np.asarray(county, dtype=np.int64)[order],
        parcels=np.ones(n),
        millage=np.asarray(millage, dtype=np.float64)[order],
        fin=np.where(valid[:, :, None], np.asarray(slot_fin, np.float64)[order], 0.0),
        carry=np.broadcast_to(carry, (n, k)).copy(),
        cap=np.broadcast_to(cap, (n, k)).copy(),
        units=np.where(valid, np.asarray(slot_units, np.float64)[order], 0.0),
        cls=np.broadcast_to(cls, (n, k)).copy(),
        group=np.broadcast_to(cost_group, (n, k)).copy(),
        for_sale=np.asarray(slot_sale, dtype=bool)[order] & valid,
        valid=valid,
        tau=float(tau),
        adu=Adu(
            np.where(adu.valid[:, None], adu.fin, 0.0)[order],
            np.full(n, a_carry),
            np.full(n, a_cap),
            np.asarray(adu.valid, dtype=bool)[order],
        ),
    )
    return (group_atoms(atoms) if group else atoms), rows


def _col(table: pa.Table, name: str, dtype: Any, k: int, n: int) -> Array:
    """Return column name as a (k, n) array (the Session 04 option-block layout)."""
    column = table.column(name)
    if dtype is np.float64:
        column = pc.fill_null(pc.cast(column, pa.float64()), np.nan)
    elif dtype is bool:
        column = pc.fill_null(column, False)
    else:
        column = pc.fill_null(pc.cast(column, pa.int64()), 0)
    return np.asarray(column.to_numpy(zero_copy_only=False), dtype=dtype).reshape(k, n)


def _side_lots(
    path: Path, side: str, n: int, finance: FinanceTerms | None, ids: pa.Array
) -> tuple[Array, Array, Array, Array, Array, Adu, Array, int]:
    """Return one file side's lots: slot fin, units, for-sale and valid flags (each
    per lot and redevelopment slot), the ADU option, the effective millage, the rule
    pattern text code per lot and the count of missing_inputs slots."""
    names = _SIDE[side]
    schema = pq.read_schema(path).names
    want = ["co_no", "parcel_id", "option", *names.values(), "effective_millage"]
    if side == "bill":
        want.append("causing_rules")
    table = pq.read_table(path, columns=[c for c in want if c in schema])
    k = len(RUN_OPTIONS)
    if table.num_rows != k * n:
        raise ValueError(f"{path}: {table.num_rows} rows, need {k} options x {n} lots")
    opts = table.column("option").combine_chunks()
    first = pc.cast(table.column("parcel_id"), pa.string()).combine_chunks()
    if not (
        pc.all(pc.equal(opts.slice(0, n), RUN_OPTIONS[0])).as_py()
        and first.slice(0, n).equals(ids)
    ):
        raise ValueError(f"{path}: its lots differ from the store's lots of the run")
    allowed = _col(table, names["allowed"], bool, k, n)
    units = _col(table, names["units"], np.float64, k, n)
    computed = _col(table, names["computed"], bool, k, n)
    value = _col(table, names["value"], np.float64, k, n)
    hard = _col(table, names["hard"], np.float64, k, n)
    total = _col(table, names["total"], np.float64, k, n)
    floor = _col(table, names["floor"], np.float64, k, n)
    has_ins = names["flood"] in schema and names["wind"] in schema
    flood = _col(table, names["flood"], np.float64, k, n) if has_ins else 0.0 * value
    wind = _col(table, names["wind"], np.float64, k, n) if has_ins else 0.0 * value
    w0 = 1.0 if finance is None else finance.w0
    gross = value + (flood + w0 * wind)  # the value before insurance (as histograms)
    other = np.maximum(total - hard, 0.0)
    fin = np.stack([gross, hard, other, floor, flood, wind], axis=2)  # (k, n, NFIN)
    if names["valuation"] in schema:
        raw = pc.cast(table.column(names["valuation"]), pa.string())
        sale = np.asarray(
            pc.fill_null(pc.equal(raw, VALUATIONS[1]), False).to_numpy(
                zero_copy_only=False
            ),
            dtype=bool,
        ).reshape(k, n)
    else:
        sale = np.zeros((k, n), dtype=bool)
    finite = np.isfinite(fin).all(axis=2)
    want_slot = allowed & (units > 0)
    j = RUN_OPTIONS.index(ADU)
    slot_ok = want_slot & computed & finite & (floor > 0.0)
    adu_ok = want_slot[j] & computed[j] & finite[j] & (hard[j] + other[j] > 0.0)
    adu_ok &= (hard[j] >= 0.0) & (other[j] >= 0.0)
    slot_ok[j] = adu_ok
    missing = int((want_slot & ~slot_ok).sum())
    if names["status"] in schema:  # eligibility's own missing_inputs verdicts
        status = pc.fill_null(pc.cast(table.column(names["status"]), pa.string()), "")
        missing += int(pc.sum(pc.equal(status, "missing_inputs")).as_py() or 0)
    keep = [i for i, o in enumerate(RUN_OPTIONS) if o != ADU]
    eff = (
        _col(table, "effective_millage", np.float64, k, n)[0]
        if "effective_millage" in schema
        else np.zeros(n)
    )
    if side == "bill" and "causing_rules" in schema:
        text = pc.fill_null(pc.cast(table.column("causing_rules"), pa.string()), "")
        rules = np.asarray(text.to_numpy(zero_copy_only=False), dtype=object)
        rules = rules.reshape(k, n)
        pattern_text = np.array(
            [max(rules[:, i], key=len) for i in range(n)], dtype=object
        )
    else:
        pattern_text = np.full(n, "", dtype=object)
    adu = Adu(fin[j], np.zeros(n), np.ones(n), adu_ok)
    return (
        fin[keep].transpose(1, 0, 2),
        units[keep].T,
        sale[keep].T,
        slot_ok[keep].T,
        np.where(np.isfinite(eff) & (eff >= 0.0), eff, 0.0),
        adu,
        pattern_text,
        missing,
    )


def run_atoms(
    run_folder: Path,
    data: Path | None = None,
    place_key: bool = False,
    group: bool = True,
) -> AtomSet:
    """Return the atoms of a deterministic run folder: today once, then every
    scenario's bill side and its own today when it has one (b2p.histograms.build
    reads the same files). data is the store the run read (default: run.json's);
    group False keeps one atom per lot and side (the upper bound of the count)."""
    run = json.loads((run_folder / "run.json").read_text(encoding="utf-8"))
    store = data if data is not None else Path(run["parcels"]["store"]).parent
    counties = [int(c) for c in run["counties"]]
    table = read_parcels(store, counties)
    n = table.num_rows
    ids = pc.cast(table.column("parcel_id"), pa.string()).combine_chunks()
    co_no = np.asarray(table.column("co_no").to_numpy(), dtype=np.int64)
    fips = [COUNTY_FIPS[c] for c in sorted(set(counties))]
    county = np.searchsorted(np.array(sorted(set(counties))), co_no)
    cells, cell = geo_cells(table, place_key)
    fees = fee_context(table, None)
    block = run.get("financing")
    finance = None if block is None else FinanceTerms.from_report(block)
    sides = [(TODAY, "today", run_folder / "today.parquet")]
    for item in run["scenarios"]:
        name = str(item["id"])
        sides.append((name, "bill", run_folder / name / "options.parquet"))
        own = run_folder / name / "today.parquet"
        if own.is_file():
            sides.append((name, "today", own))
    parts: list[tuple[Any, ...]] = []
    patterns: dict[str, int] = {"": 0}
    lots: dict[tuple[str, str], int] = {}
    missing: dict[tuple[str, str], int] = {}
    for s_i, (scenario, side, path) in enumerate(sides):
        fin, units, sale, valid, eff, adu, text, miss = _side_lots(
            path, side, n, finance, ids
        )
        code = np.array([patterns.setdefault(t, len(patterns)) for t in text])
        key = np.stack([np.full(n, s_i), county, cell, code, fees.area], axis=1).astype(
            np.int64
        )
        parts.append((key, eff, county, fin, units, sale, valid, adu))
        lots[(scenario, side)] = n
        missing[(scenario, side)] = miss
    cat = [np.concatenate([p[i] for p in parts]) for i in range(7)]
    adu = Adu(*(np.concatenate([p[7][i] for p in parts]) for i in range(4)))
    atoms, rows = keyed_atoms(
        cat[0], cat[1], cat[2], cat[3], cat[4], cat[5], cat[6], adu, finance, group
    )
    text_of = {v: t for t, v in patterns.items()}
    keys = [
        RowKey(
            scenario=sides[int(r[0])][0],
            side=sides[int(r[0])][1],
            county_fips=fips[int(r[1])],
            cell=cells[int(r[2])],
            pattern=text_of[int(r[3])],
            fee_area=fees.areas[int(r[4])],
        )
        for r in rows
    ]
    lot = None
    if not group:
        _, inverse = np.unique(cat[0], axis=0, return_inverse=True)
        lot = atom_order(inverse.reshape(-1))
    return AtomSet(atoms, keys, lots, missing, lot)


def atom_table(atoms: Atoms) -> pa.Table:
    """Return the atom table the run store keeps (D-4.4 item 1): one row per atom
    with its row index, county, parcels, millage and, per option slot, the six USD
    values, units, valid and for-sale flags, then the ADU's values and flag. The
    option's class, cost group, carry factor and loan cap follow from the slot and
    the run's terms, so they are not stored per atom."""
    cols: dict[str, Any] = {
        "row": pa.array(np.asarray(atoms.row, dtype=np.int32)),
        "county": pa.array(np.asarray(atoms.county, dtype=np.int16)),
        "parcels": pa.array(np.asarray(atoms.parcels, dtype=np.float64)),
        "millage": pa.array(np.asarray(atoms.millage, dtype=np.float64)),
    }
    fin = np.asarray(atoms.fin, dtype=np.float64)
    names = ("value", "hard", "other", "floor", "ins_flood", "ins_wind")
    for s, opt in enumerate(SLOTS):
        for c, name in enumerate(names):
            cols[f"{opt}.{name}"] = pa.array(fin[:, s, c])
        cols[f"{opt}.units"] = pa.array(np.asarray(atoms.units)[:, s], pa.float64())
        cols[f"{opt}.valid"] = pa.array(np.asarray(atoms.valid)[:, s])
        cols[f"{opt}.for_sale"] = pa.array(np.asarray(atoms.for_sale)[:, s])
    if atoms.adu is not None:
        a_fin = np.asarray(atoms.adu.fin, dtype=np.float64)
        for c, name in enumerate(names):
            cols[f"adu.{name}"] = pa.array(a_fin[:, c])
        cols["adu.valid"] = pa.array(np.asarray(atoms.adu.valid, dtype=bool))
    return pa.table(cols)


def ipc_bytes(table: pa.Table) -> int:
    """Return the size in bytes of table written as one Arrow IPC file (no
    compression), the basis of CAP_BYTES."""
    sink = io.BytesIO()
    with pa.ipc.new_file(sink, table.schema) as writer:
        writer.write_table(table)
    return len(sink.getvalue())


def over_cap(
    bytes_by_county: dict[str, int], whole: int | None = None
) -> tuple[bool, str]:
    """Return (over, layout): the whole run as one Arrow IPC file while it is at or
    below CAP_BYTES, else per-county shards, the cap then counted per shard
    (ARCH-10). A county shard above the cap alone is refused for the live lane
    (D-4.4: its sliders become jobs). whole is the one-file size when measured;
    None reads the sum of the shards (each shard repeats the schema, so the sum is
    a little above the one-file size)."""
    total = sum(bytes_by_county.values()) if whole is None else whole
    if total <= CAP_BYTES:
        return False, "one file"
    worst = max(bytes_by_county.values())
    if worst > CAP_BYTES:
        return True, "per-county shards; a shard over the cap goes to the job lane"
    return True, "per-county shards"


def county_fips(found: AtomSet) -> dict[int, str]:
    """Return the county fips of each county index the atoms of found use, read
    from the row key of the first atom of that county."""
    county = np.asarray(found.atoms.county, dtype=np.int64)
    present, first = np.unique(county, return_index=True)
    row = np.asarray(found.atoms.row, dtype=np.int64)
    return {
        int(c): found.rows[int(row[j])].county_fips
        for c, j in zip(present, first, strict=True)
    }


def cap_decision(
    atoms: Atoms,
    fips: Sequence[str] | Mapping[int, str],
    table: pa.Table | None = None,
) -> tuple[dict[str, int], bool, str]:
    """Return the Arrow IPC bytes per county, over and layout (over_cap) of atoms
    whose county index i is the county fips[i] (county_fips gives it for a run).
    One county reads the whole file; more than one splits the table by county, so
    each shard is judged on its own (WP2 check L1: never an empty county map)."""
    table = atom_table(atoms) if table is None else table
    whole = ipc_bytes(table)
    county = np.asarray(atoms.county, dtype=np.int64)
    present = np.unique(county)
    if present.size <= 1:
        by = {} if present.size == 0 else {fips[int(present[0])]: whole}
    else:
        by = {
            fips[int(i)]: ipc_bytes(table.filter(pa.array(county == i)))
            for i in present
        }
    over, layout = over_cap(by, whole)
    return by, over, layout


__all__ = [
    "ADU",
    "BPS_CLASSES",
    "CAP_BYTES",
    "NFIN",
    "SLOTS",
    "AtomSet",
    "RowKey",
    "atom_table",
    "cap_decision",
    "county_fips",
    "ipc_bytes",
    "keyed_atoms",
    "over_cap",
    "run_atoms",
]
