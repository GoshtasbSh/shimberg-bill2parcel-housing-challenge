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

import dataclasses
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
from b2p.hazard import (
    CLASSES,
    Adu,
    Atoms,
    RDevTerms,
    group_atoms,
    group_atoms_keep,
)
from b2p.histograms import NFIN, TODAY, FinanceTerms, GeoCell, geo_cells
from b2p.options import BPS_CLASSES, R_DEV_CLASSES, cost_group_index, spec
from b2p.pipeline import RUN_OPTIONS, read_parcels
from b2p.proforma import VALUATIONS
from b2p.store import COUNTY_FIPS, connect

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
# V23 (B9, FI-13): the split cost terms of each side, stored in the atom table so a
# slider can move one term exactly; evaluate reads their sum ("other") only.
_SPLIT = {
    "today": ("cost_fees_today", "cost_parking_today", "cost_review_today"),
    "bill": ("cost_fees", "cost_parking", "cost_review"),
}
SPLIT_TERMS: tuple[str, ...] = ("fees", "parking", "review")

# V23 (B12 atom field, prep answer 2): the transit class of a lot as one bitmask of
# the V22 walking-network columns (session-V22 COLUMN CONTRACT; every comparison
# inclusive). Thresholds are exact statute-mile fractions: 1 mi = 1,609.344 m
# (international mile, NIST SP 811 B.8), so 1/4 mi = 402.336 m, 1/2 mi = 804.672 m.
TRANSIT_QUARTER_MI = 1  # walk to the nearest NTAD stop <= 1/4 mi
TRANSIT_HUB_HALF_MI = 2  # statutory hub <= 1/2 mi
TRANSIT_HUB_LISTED_HALF_MI = 4  # hub or listed bus transfer station <= 1/2 mi
TRANSIT_TOD_HALF_MI = 8  # benchmark 3 TOD major stop <= 1/2 mi
TRANSIT_WITHIN_1MI = 16  # any NTAD stop <= 1 mi (walk_dist_m, on its basis)
# walk_dist_basis is not "network". V22 COLUMN CONTRACT: the basis is "network /
# straight-line: no roads-tiger data / no transit-ntad data / no parcel point", and
# transit_stop_quarter_mi is walk_dist_m <= 402.336 on any basis, so the distance
# bits above stay set on a straight-line distance and this bit labels it; with no
# data or no point the distances are NULL and only this bit is set
TRANSIT_NO_DATA = 32
_MI = 1609.344
NTAD = "transit-ntad"  # the layer the TRANSIT_COLUMNS come from (V25b)
TRANSIT_COLUMNS: tuple[str, ...] = (
    "walk_dist_basis", "walk_dist_m", "hub_dist_m", "hub_listed_dist_m",
    "tod_major_dist_m",
)  # fmt: skip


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
    transit: int = 0  # V23: the TRANSIT_* bitmask of the row's lots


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
    # V23 (B9, FI-13): per atom and redevelopment slot the split cost terms
    # (SPLIT_TERMS, USD; 0 in an empty slot), and the ADU's (atoms, 3); they are
    # extra grouping keys, so every lot of an atom has these exact values. None
    # where the run files lack the columns or after fold_patterns.
    split: Array | None = None
    adu_split: Array | None = None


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
            # replace keeps every other key part (V20-complete: transit, V23, too)
            k = dataclasses.replace(k, pattern=PATTERN_OTHER)
        remap[i] = new_of.setdefault(k, len(new_of))
    row = remap[np.asarray(a.row, dtype=np.int64)]
    order = np.argsort(row, kind="stable")
    d = a.adu
    # V20-complete: every per-atom field moves with its atom, the developer parking
    # terms (rdev, V21 WP2) too, so no option slot loses a cost term in the fold.
    moved = dataclasses.replace(
        a,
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
        adu=None
        if d is None
        else Adu(*(np.asarray(x)[order] for x in (d.fin, d.carry, d.cap, d.valid))),
        rdev=None if a.rdev is None else a.rdev.take(order),
    )
    split, adu_split = found.split, found.adu_split
    if split is None or adu_split is None:  # no split terms: nothing else to keep
        return AtomSet(group_atoms(moved), list(new_of), found.lots, found.missing)
    # V20-complete: the split cost terms (V23, B9) are extra grouping keys, as in
    # keyed_atoms_split, so atoms whose terms differ never merge and each merged
    # atom keeps its terms exactly.
    s0 = np.asarray(split, np.float64)[order]
    s1 = np.asarray(adu_split, np.float64)[order]
    wide = np.concatenate([s0.reshape(len(s0), -1), s1], axis=1)
    grouped, first = group_atoms_keep(moved, wide)
    return AtomSet(
        grouped, list(new_of), found.lots, found.missing,
        split=s0[first], adu_split=s1[first],
    )  # fmt: skip


def fold_once(found: AtomSet, cap: int | None = None) -> AtomSet:
    """Fold found to at most cap (PATTERN_CAP, read at call time) rule patterns per
    scenario, once: atoms that already hold PATTERN_OTHER rows (a run's own atom
    tables, read again by a reproduce or a sweep) are returned as they are when
    every scenario names at most cap patterns, and refused otherwise (a rule really
    named PATTERN_OTHER, or tables folded with another cap). V20-complete, D-1.32."""
    cap = PATTERN_CAP if cap is None else cap
    if not any(k.pattern == PATTERN_OTHER for k in found.rows):
        return fold_patterns(found, cap)
    named: dict[str, set[str]] = {}
    for k in found.rows:
        if k.pattern and k.pattern != PATTERN_OTHER:
            named.setdefault(k.scenario, set()).add(k.pattern)
    over = sorted(sc for sc, p in named.items() if len(p) > cap)
    if over:
        raise ValueError(
            f"refused: atoms with an {PATTERN_OTHER!r} row name more than {cap} rule "
            f"patterns in {', '.join(over)}"
        )
    return found


def atom_order(row: Array) -> Array:
    """The lot order of the atoms keyed_atoms builds: lots sorted by row, stable."""
    return np.argsort(row, kind="stable")


def distinct_rows(key: Array) -> tuple[Array, Array]:
    """Return the sorted distinct rows of an (n, c) int64 key and each row's index
    into them: np.unique(key, axis=0, return_inverse=True) by one lexsort (V21 WP1
    FIX, performance; same rows and indices)."""
    key = np.ascontiguousarray(key, dtype=np.int64)
    n = key.shape[0]
    order = np.lexsort(key.T[::-1])
    srt = key[order]
    new = np.empty(n, dtype=bool)
    new[0] = True
    np.any(srt[1:] != srt[:-1], axis=1, out=new[1:])
    inverse = np.empty(n, dtype=np.intp)
    inverse[order] = np.cumsum(new) - 1
    return srt[new], inverse


def pattern_codes(text: Array, patterns: dict[str, int]) -> Array:
    """Return each lot's rule-pattern code, adding new patterns to patterns in the
    order of first appearance (V21 WP1 FIX2: one np.unique instead of a dict lookup
    per lot; the same codes)."""
    text = np.asarray(text, dtype=object)
    if text.size == 0:
        return np.zeros(0, dtype=np.int64)
    uniq, first, inverse = np.unique(text, return_index=True, return_inverse=True)
    code_of = np.empty(uniq.size, dtype=np.int64)
    for j in np.argsort(first, kind="stable"):
        code_of[j] = patterns.setdefault(str(uniq[j]), len(patterns))
    return code_of[inverse.reshape(-1)]


def longest_text(rules: Array) -> Array:
    """Return per column of rules (slots x lots) the longest text, the first slot
    on a tie (as max(..., key=len)); V21 WP1 FIX2: lengths of the distinct texts,
    one argmax."""
    rules = np.asarray(rules, dtype=object)
    k, n = rules.shape
    if n == 0:
        return np.zeros(0, dtype=object)
    uniq, inverse = np.unique(rules.ravel(), return_inverse=True)
    size = np.fromiter((len(x) for x in uniq), dtype=np.int64, count=uniq.size)
    pick = np.argmax(size[inverse.reshape(k, n)], axis=0)
    return rules[pick, np.arange(n)]


def transit_bits(table: pa.Table) -> Array:
    """Return each row's TRANSIT_* bitmask (uint8) from the V22 columns of table;
    a NULL distance sets no bit, and a table without the columns is no data."""
    n = table.num_rows
    names = set(table.column_names)
    if "walk_dist_basis" not in names:
        return np.full(n, TRANSIT_NO_DATA, dtype=np.uint8)

    def within(name: str, limit: float) -> Array:
        if name not in names:
            return np.zeros(n, dtype=bool)
        col = pc.cast(table.column(name), pa.float64())
        hit = pc.fill_null(pc.less_equal(col, limit), False)
        return np.asarray(hit.to_numpy(zero_copy_only=False), dtype=bool)

    basis = pc.fill_null(pc.cast(table.column("walk_dist_basis"), pa.string()), "")
    off = ~np.asarray(
        pc.equal(basis, "network").to_numpy(zero_copy_only=False), dtype=bool
    )
    bits = (
        within("walk_dist_m", _MI / 4) * TRANSIT_QUARTER_MI
        + within("hub_dist_m", _MI / 2) * TRANSIT_HUB_HALF_MI
        + within("hub_listed_dist_m", _MI / 2) * TRANSIT_HUB_LISTED_HALF_MI
        + within("tod_major_dist_m", _MI / 2) * TRANSIT_TOD_HALF_MI
        + within("walk_dist_m", _MI) * TRANSIT_WITHIN_1MI
        + off * TRANSIT_NO_DATA
    )
    return np.asarray(bits, dtype=np.uint8)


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
    rdev: RDevTerms | None = None,
) -> tuple[Atoms, Array]:
    """Return the grouped atoms of n lots and the distinct row keys they use
    (keyed_atoms_split without split cost terms)."""
    atoms, rows, _ = keyed_atoms_split(
        key, millage, county, slot_fin, slot_units, slot_sale, slot_valid, adu,
        finance, group, rdev,
    )  # fmt: skip
    return atoms, rows


def keyed_atoms_split(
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
    rdev: RDevTerms | None = None,
    split: tuple[Array, Array] | None = None,
) -> tuple[Atoms, Array, tuple[Array, Array] | None]:
    """Return the grouped atoms of n lots and the distinct row keys they use.

    key (n, c) int64 holds each lot's row key parts (any c columns: side, county,
    geo cell, pattern, fee area); rows are the sorted distinct keys. slot_* are
    (n, len(SLOTS)) per redevelopment slot (slot_fin (n, len(SLOTS), NFIN));
    adu is the ADU option per lot. Lots with equal keys and equal numbers merge;
    group False keeps one atom per lot (the upper bound of the count). split (V23),
    the lots' split cost terms (n, len(SLOTS), 3) and the ADU's (n, 3), are extra
    grouping keys (0 in an empty slot); the third result is them per atom.
    """
    key = np.ascontiguousarray(key, dtype=np.int64)
    n = key.shape[0]
    if key.ndim != 2 or n == 0:
        rows = np.zeros((0, key.shape[1] if key.ndim == 2 else 0), dtype=np.int64)
        row = np.zeros(0, dtype=np.int64)
    else:
        rows, row = distinct_rows(key)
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
    if rdev is not None:  # V21 WP2 (D-1.43): the lots' r_dev terms, in atom order
        atoms = dataclasses.replace(atoms, rdev=rdev.take(order))
    if split is None:
        return (group_atoms(atoms) if group else atoms), rows, None
    s0 = np.asarray(split[0], np.float64)
    s1 = np.asarray(split[1], np.float64)
    v_lot = np.asarray(slot_valid, dtype=bool)
    a_lot = np.asarray(adu.valid, dtype=bool)

    def per(lots: Array) -> tuple[Array, Array]:
        """The split terms of the given lots, 0 in an empty slot or ADU."""
        return (
            np.where(v_lot[lots][:, :, None], s0[lots], 0.0),
            np.where(a_lot[lots][:, None], s1[lots], 0.0),
        )

    if not group:
        return atoms, rows, per(order)

    def wide(index: Array, inverse: Array) -> Array | None:
        # V23 WP2 (performance): each lot against its group's first lot, in lot
        # order (one gather, no copy of the split terms into atom order); valid is
        # in the evaluate key, so masking by the lot's own flags is exact
        pos = np.empty(n, dtype=np.int64)
        pos[order] = np.arange(n)
        rep = order[index[inverse[pos]]]
        bad = np.any((s0 != s0[rep]) & v_lot[:, :, None]) or np.any(
            (s1 != s1[rep]) & a_lot[:, None]
        )
        if not bad:
            return None
        s_slot, s_adu = per(order)
        return np.concatenate([s_slot.reshape(n, -1), s_adu], axis=1)

    grouped, keep = group_atoms_keep(atoms, wide)
    return grouped, rows, per(order[keep])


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


def side_columns(side: str, schema: Sequence[str]) -> list[str]:
    """The columns _side_lots reads from a side file with these column names."""
    want = ["co_no", "parcel_id", "option", *_SIDE[side].values(), "effective_millage"]
    want += list(_SPLIT[side])
    if side == "bill":
        want.append("causing_rules")
    return [c for c in want if c in schema]


def _side_lots(
    path: Path,
    side: str,
    n: int,
    finance: FinanceTerms | None,
    ids: pa.Array,
    table: pa.Table | None = None,
) -> tuple[Array, Array, Array, Array, Array, Adu, Array, int, Any]:
    """Return one file side's lots: slot fin, units, for-sale and valid flags (each
    per lot and redevelopment slot), the ADU option, the effective millage, the rule
    pattern text code per lot, the count of missing_inputs slots and (V23) the
    split cost terms per lot and slot (n, slots, 3) with the ADU's (n, 3), or None
    when the file lacks the columns. table (V28b, b2p.lot): the file's rows of the n
    lots already read (one lot's k rows, option after option); None reads path."""
    names = _SIDE[side]
    schema = pq.read_schema(path).names
    if table is None:
        table = pq.read_table(path, columns=side_columns(side, schema))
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
        pattern_text = longest_text(rules)
    else:
        pattern_text = np.full(n, "", dtype=object)
    adu = Adu(fin[j], np.zeros(n), np.ones(n), adu_ok)
    split = None
    if all(c in schema for c in _SPLIT[side]):
        terms = np.stack(
            [np.nan_to_num(_col(table, c, np.float64, k, n)) for c in _SPLIT[side]],
            axis=2,
        )  # (k, n, 3)
        split = (terms[keep].transpose(1, 0, 2), terms[j])
    return (
        fin[keep].transpose(1, 0, 2),
        units[keep].T,
        sale[keep].T,
        slot_ok[keep].T,
        np.where(np.isfinite(eff) & (eff >= 0.0), eff, 0.0),
        adu,
        pattern_text,
        missing,
        split,
    )


def _side_rdev(
    folder: Path,
    path: Path,
    side: str,
    n: int,
    valid: Array,
    adu: Adu,
    rows: Array | None = None,
) -> RDevTerms | None:
    """Return one side's r_dev terms (V21 WP2, D-1.43) when its scenario folder has
    rdev.json (benchmark 4), else None. A slot depends on r_dev when it is valid and
    its local spaces per unit (rdev.parquet) are below its class's high, the test of
    b2p.histograms; fees and review are the options file's cost_fees and
    cost_review (the _today twins on a today side). rows (V28b, b2p.lot): the file
    rows of the n lots (one lot's k rows); None reads every row."""
    meta_path = folder / "rdev.json"
    if side == "today" and folder.name == TODAY:
        return None
    if not meta_path.is_file():
        return None
    meta = json.loads(meta_path.read_text(encoding="utf-8"))
    if list(meta["options"]) != list(RUN_OPTIONS):
        raise ValueError(f"{meta_path}: options differ from the run's")
    k = len(RUN_OPTIONS)
    sfx = "" if side == "bill" else "_today"
    base = pq.read_table(
        folder / "rdev.parquet", columns=[f"parking_min_per_unit{sfx}"]
    )
    cost = pq.read_table(path, columns=[f"cost_fees{sfx}", f"cost_review{sfx}"])
    unit_t = pq.read_table(path, columns=[_SIDE[side]["units"]])
    if rows is not None:
        base, cost, unit_t = base.take(rows), cost.take(rows), unit_t.take(rows)
    base_k = _col(base, f"parking_min_per_unit{sfx}", np.float64, k, n)
    fees = _col(cost, f"cost_fees{sfx}", np.float64, k, n)
    review = _col(cost, f"cost_review{sfx}", np.float64, k, n)
    units = _col(unit_t, _SIDE[side]["units"], np.float64, k, n)
    rcls = np.array(
        [R_DEV_CLASSES.index(spec(o).r_dev_class) for o in RUN_OPTIONS], np.int64
    )
    high = np.asarray(meta["high"], dtype=np.float64)[rcls][:, None]
    cps = np.asarray(meta["cost_per_space"], dtype=np.float64)
    j = RUN_OPTIONS.index(ADU)
    keep = [i for i, o in enumerate(RUN_OPTIONS) if o != ADU]
    below = np.where(np.isfinite(base_k), base_k, np.inf) < high
    dep = below[keep].T & np.asarray(valid, dtype=bool)
    adu_dep = below[j] & np.asarray(adu.valid, dtype=bool)
    clean = np.where(np.isfinite(base_k), base_k, 0.0)
    return RDevTerms(
        base=clean[keep].T, fees=np.nan_to_num(fees[keep].T),
        review=np.nan_to_num(review[keep].T), dep=dep, cps=cps[keep], rcls=rcls[keep],
        adu_base=clean[j], adu_fees=np.nan_to_num(fees[j]),
        adu_review=np.nan_to_num(review[j]), adu_dep=adu_dep, adu_cps=float(cps[j]),
        adu_rcls=int(rcls[j]), adu_units=np.nan_to_num(units[j]),
    )  # fmt: skip


def _cat_rdev(parts: list[RDevTerms | None], valid: list[Array]) -> RDevTerms | None:
    """The sides' r_dev terms appended in side order; a side without r_dev gets no
    dependent slot. None when no side has r_dev."""
    have = [p for p in parts if p is not None]
    if not have:
        return None
    first = have[0]
    filled = []
    for p, v in zip(parts, valid, strict=True):
        if p is not None:
            filled.append(p)
            continue
        n, k = np.asarray(v).shape
        z2, z1 = np.zeros((n, k)), np.zeros(n)
        filled.append(first._replace(
            base=z2, fees=z2, review=z2, dep=np.zeros((n, k), bool), adu_base=z1,
            adu_fees=z1, adu_review=z1, adu_dep=np.zeros(n, bool), adu_units=np.ones(n),
        ))  # fmt: skip

    def cat(name: str) -> Array:
        return np.concatenate([np.asarray(getattr(r, name)) for r in filled])

    return first._replace(
        base=cat("base"), fees=cat("fees"), review=cat("review"), dep=cat("dep"),
        adu_base=cat("adu_base"), adu_fees=cat("adu_fees"),
        adu_review=cat("adu_review"), adu_dep=cat("adu_dep"),
        adu_units=cat("adu_units"),
    )  # fmt: skip


def run_atoms(
    run_folder: Path,
    data: Path | None = None,
    place_key: bool = False,
    group: bool = True,
    table: pa.Table | None = None,
    layers_off: Sequence[str] = (),
) -> AtomSet:
    """Return the atoms of a deterministic run folder: today once, then every
    scenario's bill side and its own today when it has one (b2p.histograms.build
    reads the same files). data is the store the run read (default: run.json's);
    group False keeps one atom per lot and side (the upper bound of the count). table
    is the parcels table the run already read (V21: a simulation chunk passes it, so
    the parcels are read once); None reads it from the store. layers_off is the run's
    layer set (V25b, A1-4): with transit-ntad off every lot has no stop class
    (TRANSIT_NO_DATA), as the build without that layer writes."""
    run = json.loads((run_folder / "run.json").read_text(encoding="utf-8"))
    store = data if data is not None else Path(run["parcels"]["store"]).parent
    counties = [int(c) for c in run["counties"]]
    if table is None:
        table = read_parcels(store, counties)
    n = table.num_rows
    ids = pc.cast(table.column("parcel_id"), pa.string()).combine_chunks()
    co_no = np.asarray(table.column("co_no").to_numpy(), dtype=np.int64)
    fips = [COUNTY_FIPS[c] for c in sorted(set(counties))]
    county = np.searchsorted(np.array(sorted(set(counties))), co_no)
    cells, cell = geo_cells(table, place_key)
    fees = fee_context(table, None)
    transit = (
        np.full(n, TRANSIT_NO_DATA, dtype=np.uint8)
        if NTAD in layers_off
        else _transit_of(table, store, counties)
    )
    block = run.get("financing")
    finance = None if block is None else FinanceTerms.from_report(block)
    sides = run_sides(run_folder, run)
    ctx = _SideContext(run_folder, sides, n, finance, ids, county, cell, fees, transit)
    made = _atoms_side_by_side(ctx) if group else None
    if made is None:
        made = _atoms_all_sides(ctx, group)
    atoms, rows, lots, missing, patterns, per_atom, lot = made
    text_of = {v: t for t, v in patterns.items()}
    keys = [
        RowKey(
            scenario=sides[int(r[0])][0],
            side=sides[int(r[0])][1],
            county_fips=fips[int(r[1])],
            cell=cells[int(r[2])],
            pattern=text_of[int(r[3])],
            fee_area=fees.areas[int(r[4])],
            transit=int(r[5]),
        )
        for r in rows
    ]
    return AtomSet(
        atoms, keys, lots, missing, lot,
        split=None if per_atom is None else per_atom[0],
        adu_split=None if per_atom is None else per_atom[1],
    )  # fmt: skip


@dataclass(frozen=True)
class _SideContext:
    """What run_atoms knows before it reads a side file."""

    run_folder: Path
    sides: list[tuple[str, str, Path]]
    n: int
    finance: FinanceTerms | None
    ids: pa.Array
    county: Array
    cell: Array
    fees: Any
    transit: Array


_Made = tuple[
    Atoms, Array, dict[tuple[str, str], int], dict[tuple[str, str], int],
    dict[str, int], tuple[Array, Array] | None, Array | None,
]  # fmt: skip


def _one_side(
    ctx: _SideContext, s_i: int, patterns: dict[str, int]
) -> tuple[tuple[Any, ...], RDevTerms | None, Any, int]:
    """Read side s_i: its keyed_atoms_split inputs (key, millage, county, slot fin,
    units, for-sale, valid, ADU), its r_dev terms, its split terms and its count of
    missing_inputs slots. New rule patterns are added to patterns."""
    scenario, side, path = ctx.sides[s_i]
    n = ctx.n
    fin, units, sale, valid, eff, adu, text, miss, split = _side_lots(
        path, side, n, ctx.finance, ctx.ids
    )
    rdev = _side_rdev(ctx.run_folder / scenario, path, side, n, valid, adu)
    code = pattern_codes(text, patterns)
    key = np.stack(
        [np.full(n, s_i), ctx.county, ctx.cell, code, ctx.fees.area, ctx.transit],
        axis=1,
    ).astype(np.int64)
    return (key, eff, ctx.county, fin, units, sale, valid, adu), rdev, split, miss


def _atoms_all_sides(ctx: _SideContext, group: bool) -> _Made:
    """The atoms of every side, grouped (or kept one per lot) in one pass over all
    the sides' lots at once: the way run_atoms always worked, kept for group False
    and for a run whose sides do not all carry split cost terms."""
    parts: list[tuple[Any, ...]] = []
    patterns: dict[str, int] = {"": 0}
    lots: dict[tuple[str, str], int] = {}
    missing: dict[tuple[str, str], int] = {}
    rdev_parts: list[RDevTerms | None] = []
    splits: list[Any] = []
    for s_i, (scenario, side, _) in enumerate(ctx.sides):
        part, rdev, split, miss = _one_side(ctx, s_i, patterns)
        rdev_parts.append(rdev)
        splits.append(split)
        parts.append(part)
        lots[(scenario, side)] = ctx.n
        missing[(scenario, side)] = miss
    cat = [np.concatenate([p[i] for p in parts]) for i in range(7)]
    adu = Adu(*(np.concatenate([p[7][i] for p in parts]) for i in range(4)))
    split = None
    if all(x is not None for x in splits):
        split = (
            np.concatenate([x[0] for x in splits]),
            np.concatenate([x[1] for x in splits]),
        )
    atoms, rows, per_atom = keyed_atoms_split(
        cat[0], cat[1], cat[2], cat[3], cat[4], cat[5], cat[6], adu, ctx.finance,
        group, _cat_rdev(rdev_parts, [p[6] for p in parts]), split,
    )  # fmt: skip
    lot = None
    if not group:
        _, inverse = np.unique(cat[0], axis=0, return_inverse=True)
        lot = atom_order(inverse.reshape(-1))
    return atoms, rows, lots, missing, patterns, per_atom, lot


def _atoms_side_by_side(ctx: _SideContext) -> _Made | None:
    """The grouped atoms of _atoms_all_sides(ctx, True), made one side at a time, so
    only one side's lots are in memory beside the grouped atoms (2026-12-19: with
    the five benchmarks a run has about ten sides, and all of them at once took
    about 45 KB per parcel, over the statewide server's memory for a large county).

    The same atoms, value for value: a row key starts with the side, so the sorted
    row keys are the sides' sorted keys one after the other and no atom holds lots
    of two sides; merged atoms keep the order of first appearance; the split terms
    only ever divide a group; and the r_dev terms of a side without them are the
    zeros _cat_rdev writes. None when some side, but not every side, lacks split
    terms (then no atom is split by them, which only the one pass can do)."""
    patterns: dict[str, int] = {"": 0}
    lots: dict[tuple[str, str], int] = {}
    missing: dict[tuple[str, str], int] = {}
    made: list[tuple[Atoms, Array, tuple[Array, Array] | None]] = []
    has_split: bool | None = None
    for s_i, (scenario, side, _) in enumerate(ctx.sides):
        part, rdev, split, miss = _one_side(ctx, s_i, patterns)
        if has_split is None:
            has_split = split is not None
        elif has_split != (split is not None):
            return None
        key, eff, county, fin, units, sale, valid, adu = part
        made.append(
            keyed_atoms_split(
                key, eff, county, fin, units, sale, valid, adu, ctx.finance, True,
                rdev, split,
            )
        )  # fmt: skip
        del part, key, eff, fin, units, sale, valid, adu, rdev, split
        lots[(scenario, side)] = ctx.n
        missing[(scenario, side)] = miss
    atoms, rows = _join_sides([(a, r) for a, r, _ in made])
    per_atom = None
    if has_split:
        per_atom = (
            np.concatenate([p[0] for _, _, p in made if p is not None]),
            np.concatenate([p[1] for _, _, p in made if p is not None]),
        )
    return atoms, rows, lots, missing, patterns, per_atom, None


def _join_sides(made: list[tuple[Atoms, Array]]) -> tuple[Atoms, Array]:
    """One Atoms and its row keys from the sides' grouped atoms, in side order: each
    side's rows follow the rows of the sides before it."""
    starts = np.cumsum([0, *(a.n_rows for a, _ in made)])
    parts = [a for a, _ in made]

    def cat(name: str) -> Array:
        return np.concatenate([np.asarray(getattr(a, name)) for a in parts])

    adus = [a.adu for a in parts]
    adu = None
    if all(x is not None for x in adus):
        adu = Adu(*(np.concatenate([x[i] for x in adus if x is not None])
                    for i in range(4)))  # fmt: skip
    rdev = _cat_rdev([a.rdev for a in parts], [np.asarray(a.valid) for a in parts])
    atoms = Atoms(
        row=np.concatenate(
            [np.asarray(a.row) + int(start)
             for a, start in zip(parts, starts, strict=False)]
        ),  # fmt: skip
        n_rows=int(starts[-1]),
        county=cat("county"), parcels=cat("parcels"), millage=cat("millage"),
        fin=cat("fin"), carry=cat("carry"), cap=cat("cap"), units=cat("units"),
        cls=cat("cls"), group=cat("group"), for_sale=cat("for_sale"),
        valid=cat("valid"), tau=parts[0].tau, adu=adu, rdev=rdev,
    )  # fmt: skip
    return atoms, np.concatenate([r for _, r in made])


def run_sides(run_folder: Path, run: Mapping[str, Any]) -> list[tuple[str, str, Path]]:
    """The (scenario, side, file) of a deterministic run folder in run_atoms' order:
    today once, then each scenario's bill side and its own today when it has one."""
    sides = [(TODAY, "today", run_folder / "today.parquet")]
    for item in run["scenarios"]:
        name = str(item["id"])
        sides.append((name, "bill", run_folder / name / "options.parquet"))
        own = run_folder / name / "today.parquet"
        if own.is_file():
            sides.append((name, "today", own))
    return sides


def lot_rows(run_folder: Path, co_no: int, parcel_id: str) -> Array | None:
    """Return the lot's k row positions in every side file of a deterministic run
    folder (option after option: o x n + its place), or None when the lot is not in
    the run (b2p.lot, V28b)."""
    index = _lot_index(run_folder)
    if index is None:
        return None
    places, n = index
    place = places.get((int(co_no), str(parcel_id)))
    if place is None:
        return None
    out: Array = np.arange(len(RUN_OPTIONS), dtype=np.int64) * n + place
    return out


# lot_rows: one (county, parcel id) -> place map per deterministic folder and its
# today.parquet state, built once (Alachua: 108,938 lots); at most 4 folders kept.
_LOT_INDEX: dict[tuple[str, int, int], tuple[dict[tuple[int, str], int], int]] = {}


def _lot_index(run_folder: Path) -> tuple[dict[tuple[int, str], int], int] | None:
    path = run_folder / "today.parquet"
    try:
        st = path.stat()
    except OSError:
        return None
    key = (str(path), st.st_size, st.st_mtime_ns)
    hit = _LOT_INDEX.get(key)
    if hit is not None:
        return hit
    ids = pq.read_table(path, columns=["co_no", "parcel_id"])
    n = ids.num_rows // len(RUN_OPTIONS)
    first = ids.slice(0, n)
    co = first.column("co_no").to_pylist()
    pid = pc.cast(first.column("parcel_id"), pa.string()).to_pylist()
    places = {(int(c), str(p)): i for i, (c, p) in enumerate(zip(co, pid, strict=True))}
    if len(_LOT_INDEX) >= 4:
        _LOT_INDEX.clear()
    _LOT_INDEX[key] = (places, n)
    return places, n


def lot_atoms(
    run_folder: Path,
    co_no: int,
    parcel_id: str,
    taken: Mapping[Path, pa.Table] | None = None,
) -> tuple[Atoms, list[tuple[str, str]]] | None:
    """Return one lot's atoms of a deterministic run folder, one atom and output row
    per side in run_sides order (county index 0: the caller slices the draws to the
    lot's county), and those sides; None when the lot is not in the run. Only the
    lot's k rows of each file are used (b2p.lot, the A1-7 parcel card, V28b WP3):
    the same numbers run_atoms gives that lot with group False. taken: each side
    file's k rows of the lot already read (every column), else read here."""
    run = json.loads((run_folder / "run.json").read_text(encoding="utf-8"))
    rows = lot_rows(run_folder, co_no, parcel_id)
    if rows is None:
        return None
    block = run.get("financing")
    finance = None if block is None else FinanceTerms.from_report(block)
    one = pa.array([str(parcel_id)], pa.string())
    parts: list[tuple[Any, ...]] = []
    rdevs: list[RDevTerms | None] = []
    splits: list[Any] = []
    sides = run_sides(run_folder, run)
    for s_i, (scenario, side, path) in enumerate(sides):
        got = None if taken is None else taken.get(path)
        if got is None:
            cols = side_columns(side, pq.read_schema(path).names)
            got = pq.read_table(path, columns=cols).take(rows)
        fin, units, sale, valid, eff, adu, _, _, split = _side_lots(
            path, side, 1, finance, one, table=got
        )
        rdevs.append(
            _side_rdev(run_folder / scenario, path, side, 1, valid, adu, rows=rows)
        )
        splits.append(split)
        key = np.array([[s_i, 0, 0, 0, 0, 0]], dtype=np.int64)
        parts.append((key, eff, np.zeros(1, np.int64), fin, units, sale, valid, adu))
    cat = [np.concatenate([p[i] for p in parts]) for i in range(7)]
    adu_all = Adu(*(np.concatenate([p[7][i] for p in parts]) for i in range(4)))
    split_all = None
    if all(x is not None for x in splits):
        split_all = (
            np.concatenate([x[0] for x in splits]),
            np.concatenate([x[1] for x in splits]),
        )
    atoms, keys, _ = keyed_atoms_split(
        cat[0], cat[1], cat[2], cat[3], cat[4], cat[5], cat[6], adu_all, finance,
        False, _cat_rdev(rdevs, [p[6] for p in parts]), split_all,
    )  # fmt: skip
    return atoms, [(sides[int(r[0])][0], sides[int(r[0])][1]) for r in keys]


def _transit_of(table: pa.Table, store: Path, counties: Sequence[int]) -> Array:
    """Return each lot's TRANSIT_* bitmask (V23): from table when it holds the V22
    columns, else from the store's parcel_joins rows of the same lots (matched on
    county and parcel id). A store without those columns gives no data."""
    if all(c in table.column_names for c in TRANSIT_COLUMNS):
        return transit_bits(table)
    numbers = ", ".join(str(int(c)) for c in sorted(set(counties)))
    try:
        con = connect(store)
    except FileNotFoundError:
        return transit_bits(pa.table({"co_no": table.column("co_no")}))
    try:
        cols = {str(r[0]) for r in con.sql("DESCRIBE parcel_joins").fetchall()}
        if not set(TRANSIT_COLUMNS) <= cols:
            return transit_bits(pa.table({"co_no": table.column("co_no")}))
        # Column names are constants and county numbers validated integers.
        joins = con.sql(
            f"SELECT co_no, parcel_id, {', '.join(TRANSIT_COLUMNS)} "  # noqa: S608
            f"FROM parcel_joins WHERE co_no IN ({numbers})"
        ).to_arrow_table()
    finally:
        con.close()

    def lot_key(t: pa.Table) -> pa.Array:
        return pc.binary_join_element_wise(
            pc.cast(t.column("co_no"), pa.string()),
            pc.cast(t.column("parcel_id"), pa.string()),
            "\x1f",
        )

    at = pc.index_in(lot_key(table), value_set=lot_key(joins))
    if at.null_count:
        raise ValueError(
            f"refused: {at.null_count} lots of the run have no parcel_joins row"
        )
    return transit_bits(joins.take(at))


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
    "SPLIT_TERMS",
    "TRANSIT_COLUMNS",
    "TRANSIT_HUB_HALF_MI",
    "TRANSIT_HUB_LISTED_HALF_MI",
    "TRANSIT_NO_DATA",
    "TRANSIT_QUARTER_MI",
    "TRANSIT_TOD_HALF_MI",
    "TRANSIT_WITHIN_1MI",
    "keyed_atoms_split",
    "transit_bits",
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
