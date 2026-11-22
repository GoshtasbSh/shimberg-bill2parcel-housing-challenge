"""This module writes the run's atom tables (B9, D-4.4 item 1, D-4.9, ARCH-15): one
table per county with each atom's decoded row key (scenario, side, county, House
and Senate district, place, rule pattern, fee area, transit class), its parcel count
and millage, and per option slot and for the ADU the USD values, the split cost
terms, units, class, valuation path and validity. No parcel id, address or owner.

Session V23 made it. The release store is Parquet (deterministic bytes); the live
store reads the same table as an Arrow IPC file (WP2), and both decode to the same
table (decoded_sha). The 256 MB cap (STATUS "D-4.4 amendment") is counted on the
Arrow IPC bytes of the atom tables plus the place table (b2p.places). WP3 (B15b,
D-4.9): the tables also carry each atom's carry, cap, cost group, r_dev terms and
place in the run, and the replay file holds the row keys and the run's counts, so
`b2p reproduce --from-atoms` rebuilds the atom set exactly (rebuild) with no parcel.
"""

from __future__ import annotations

import hashlib
import io
import json
from collections.abc import Mapping
from typing import Any

import numpy as np
import pyarrow as pa  # type: ignore[import-untyped]
import pyarrow.parquet as pq  # type: ignore[import-untyped]

from b2p.atoms import ADU, SLOTS, SPLIT_TERMS, AtomSet, over_cap
from b2p.hazard import CLASSES

Array = Any

# v23.2 (WP3): plus carry, cap, cost group, r_dev terms and the atom column
SCHEMA_VERSION = "v23.2"
ATOM_DIR = "atoms"  # run folder: atoms/<county fips>.parquet
# WP3 (B15b): what reproduce --from-atoms needs besides the atom tables
REPLAY_FILE = f"{ATOM_DIR}/replay.json"
KEY_COLUMNS: tuple[str, ...] = (
    "scenario", "side", "county_fips", "sldl", "sldu", "place", "pattern",
    "fee_area_kind", "fee_area_id", "transit",
)  # fmt: skip
_FIN = ("value", "hard", "other", "floor", "ins_flood", "ins_wind")
_RDEV = ("base", "fees", "review", "dep")  # per atom and slot (hazard.RDevTerms)
_PARQUET: dict[str, Any] = {"compression": "zstd", "write_statistics": False}


def _meta() -> dict[bytes, bytes]:
    return {
        b"b2p.atom_table": json.dumps(
            {
                "schema_version": SCHEMA_VERSION,
                "classes": list(CLASSES),
                "slots": list(SLOTS),
                "split_terms": list(SPLIT_TERMS),
                "transit_bits": "1 quarter-mi stop, 2 hub half-mi, 4 listed hub "
                "half-mi, 8 TOD major half-mi, 16 within 1 mi, 32 no network data",
            },
            sort_keys=True,
        ).encode()
    }


def county_tables(found: AtomSet) -> dict[str, pa.Table]:
    """Return the atom table of each county of found, counties sorted, atoms in
    their order in found. Split cost columns are NaN when found has none."""
    a = found.atoms
    row = np.asarray(a.row, dtype=np.int64)
    keys = found.rows
    fips = np.array([keys[int(r)].county_fips for r in row], dtype=object)
    k = len(SLOTS)
    split = (
        np.full((a.size, k, len(SPLIT_TERMS)), np.nan)
        if found.split is None
        else np.asarray(found.split, np.float64)
    )
    a_split = (
        np.full((a.size, len(SPLIT_TERMS)), np.nan)
        if found.adu_split is None
        else np.asarray(found.adu_split, np.float64)
    )
    fin = np.asarray(a.fin, dtype=np.float64)
    out: dict[str, pa.Table] = {}
    for f in sorted(set(fips.tolist())):
        at = np.flatnonzero(fips == f)
        rk = [keys[int(r)] for r in row[at]]
        cols: dict[str, Any] = {
            "scenario": pa.array([x.scenario for x in rk], pa.string()),
            "side": pa.array([x.side for x in rk], pa.string()),
            "county_fips": pa.array([x.county_fips for x in rk], pa.string()),
            "sldl": pa.array([x.cell.sldl for x in rk], pa.string()),
            "sldu": pa.array([x.cell.sldu for x in rk], pa.string()),
            "place": pa.array([x.cell.place for x in rk], pa.string()),
            "pattern": pa.array([x.pattern for x in rk], pa.string()),
            "fee_area_kind": pa.array([x.fee_area[0] for x in rk], pa.string()),
            "fee_area_id": pa.array([x.fee_area[1] for x in rk], pa.string()),
            "transit": pa.array(np.array([x.transit for x in rk], np.uint8)),
            "parcels": pa.array(np.asarray(a.parcels, np.float64)[at]),
            "millage": pa.array(np.asarray(a.millage, np.float64)[at]),
        }
        for s, opt in enumerate(SLOTS):
            for c, name in enumerate(_FIN):
                cols[f"{opt}.{name}"] = pa.array(fin[at, s, c])
            for c, name in enumerate(SPLIT_TERMS):
                cols[f"{opt}.{name}"] = pa.array(split[at, s, c])
            cols[f"{opt}.units"] = pa.array(np.asarray(a.units, np.float64)[at, s])
            cols[f"{opt}.class"] = pa.array(np.asarray(a.cls)[at, s].astype(np.int8))
            cols[f"{opt}.for_sale"] = pa.array(np.asarray(a.for_sale, bool)[at, s])
            cols[f"{opt}.valid"] = pa.array(np.asarray(a.valid, bool)[at, s])
            # WP3 (B15b): the rest of the atom's evaluate inputs, so the run is
            # re-simulated from these tables alone (D-4.9)
            cols[f"{opt}.carry"] = pa.array(np.asarray(a.carry, np.float64)[at, s])
            cols[f"{opt}.cap"] = pa.array(np.asarray(a.cap, np.float64)[at, s])
            cols[f"{opt}.cost_group"] = pa.array(np.asarray(a.group, np.int64)[at, s])
            if a.rdev is not None:
                for name in _RDEV:
                    x = np.asarray(getattr(a.rdev, name))[at, s]
                    cols[f"{opt}.r_{name}"] = pa.array(x)
        if a.adu is not None:
            a_fin = np.asarray(a.adu.fin, dtype=np.float64)
            for c, name in enumerate(_FIN):
                cols[f"{ADU}.{name}"] = pa.array(a_fin[at, c])
            for c, name in enumerate(SPLIT_TERMS):
                cols[f"{ADU}.{name}"] = pa.array(a_split[at, c])
            cols[f"{ADU}.valid"] = pa.array(np.asarray(a.adu.valid, bool)[at])
            cols[f"{ADU}.carry"] = pa.array(np.asarray(a.adu.carry, np.float64)[at])
            cols[f"{ADU}.cap"] = pa.array(np.asarray(a.adu.cap, np.float64)[at])
        if a.rdev is not None:
            for name in _RDEV:
                x = np.asarray(getattr(a.rdev, f"adu_{name}"))[at]
                cols[f"{ADU}.r_{name}"] = pa.array(x)
            if a.rdev.adu_units is not None:
                cols[f"{ADU}.r_units"] = pa.array(
                    np.asarray(a.rdev.adu_units, np.float64)[at]
                )
        cols["atom"] = pa.array(at.astype(np.int64))  # the atom's place in the run
        out[f] = pa.table(cols).replace_schema_metadata(_meta())
    return out


def _arr(x: Array) -> dict[str, Any]:
    a = np.asarray(x)
    return {"dtype": a.dtype.str, "shape": list(a.shape), "values": a.ravel().tolist()}


def _unarr(d: Mapping[str, Any]) -> Array:
    return np.asarray(d["values"], dtype=np.dtype(d["dtype"])).reshape(d["shape"])


def replay_bytes(found: AtomSet, fips: list[str], run: Mapping[str, Any]) -> bytes:
    """Return the replay file (WP3, B15b, D-4.9): what reproduce --from-atoms needs
    besides the atom tables. The atom set's row keys (in order), lot and missing
    counts, loan tax tau, the dtypes of the per-atom arrays and the per-slot r_dev
    cost per space and class; and run, the run's own context (county flags, the
    feasible and affected counts per group, funnels, r_dev ranges, ceilings). No
    parcel id, address or owner. Floats are written exactly (repr), keys sorted."""
    a = found.atoms
    rd = a.rdev
    atoms: dict[str, Any] = {
        "fips": list(fips),
        "size": int(a.size),
        "n_rows": int(a.n_rows),
        "tau": float(a.tau),
        "rows": [
            [
                r.scenario,
                r.side,
                r.county_fips,
                list(r.cell),
                r.pattern,
                list(r.fee_area),
                int(r.transit),
            ]
            for r in found.rows
        ],  # fmt: skip
        "lots": [[k[0], k[1], int(v)] for k, v in found.lots.items()],
        "missing": [[k[0], k[1], int(v)] for k, v in found.missing.items()],
        "split": found.split is not None,
        "adu": a.adu is not None,
        "dtypes": {
            "row": np.asarray(a.row).dtype.str,
            "county": np.asarray(a.county).dtype.str,
            "cls": np.asarray(a.cls).dtype.str,
            "group": np.asarray(a.group).dtype.str,
        },
        "rdev": None,
    }
    if rd is not None:
        atoms["rdev"] = {
            "cps": _arr(rd.cps),
            "rcls": _arr(rd.rcls),
            "adu_cps": float(rd.adu_cps),
            "adu_rcls": int(rd.adu_rcls),
            "adu_units": rd.adu_units is not None,
            "dtypes": {
                n: np.asarray(getattr(rd, n)).dtype.str
                for n in (*_RDEV, *(f"adu_{x}" for x in _RDEV))
            },
        }
    body = {"schema_version": SCHEMA_VERSION, "atoms": atoms, "run": dict(run)}
    return json.dumps(body, sort_keys=True, separators=(",", ":")).encode()


def rebuild(tables: Mapping[str, pa.Table], replay: Mapping[str, Any]) -> AtomSet:
    """Return the run's atom set from its atom tables and replay file, array for
    array as the run held it (each atom put back at its place, dtypes restored)."""
    from b2p.atoms import RowKey
    from b2p.hazard import Adu, Atoms, RDevTerms
    from b2p.histograms import GeoCell

    meta = replay["atoms"]
    if replay.get("schema_version") != SCHEMA_VERSION:
        raise ValueError(
            f"replay schema {replay.get('schema_version')} is not {SCHEMA_VERSION}"
        )
    n = int(meta["size"])
    t = pa.concat_tables([tables[f] for f in sorted(tables)]) if tables else None
    have = 0 if t is None else t.num_rows
    where = (
        np.zeros(0, np.int64) if t is None
        else np.asarray(t.column("atom").to_numpy(), dtype=np.int64)
    )  # fmt: skip
    if have != n or not np.array_equal(np.sort(where), np.arange(n)):
        raise ValueError("the atom tables do not hold each atom of the run once")
    order = np.argsort(where, kind="stable")

    def col(name: str, dtype: Any) -> Array:
        if t is None:  # a run with no atom writes no table (zero lots kept)
            return np.zeros(0, dtype=dtype)
        x = t.column(name).to_numpy(zero_copy_only=False)
        return np.asarray(x, dtype=dtype)[order]

    def slots(name: str, dtype: Any) -> Array:
        return np.stack([col(f"{o}.{name}", dtype) for o in SLOTS], axis=1)

    dt = meta["dtypes"]
    rows = [
        RowKey(r[0], r[1], r[2], GeoCell(*r[3]), r[4], (r[5][0], r[5][1]), int(r[6]))
        for r in meta["rows"]
    ]
    index = {k: i for i, k in enumerate(rows)}
    fips = list(meta["fips"])
    key = [
        RowKey(
            x[0], x[1], x[2], GeoCell(x[3], x[4], x[5]), x[6], (x[7], x[8]), int(x[9])
        )  # fmt: skip
        for x in zip(
            *((t.column(c).to_pylist() if t is not None else []) for c in KEY_COLUMNS),
            strict=True,
        )
    ]
    row = np.asarray([index[k] for k in key], dtype=np.dtype(dt["row"]))[order]
    county = np.asarray(
        [fips.index(k.county_fips) for k in key], dtype=np.dtype(dt["county"])
    )[order]
    fin = np.stack([slots(c, np.float64) for c in _FIN], axis=2)
    adu = None
    if meta["adu"]:
        adu = Adu(
            np.stack([col(f"{ADU}.{c}", np.float64) for c in _FIN], axis=1),
            col(f"{ADU}.carry", np.float64),
            col(f"{ADU}.cap", np.float64),
            col(f"{ADU}.valid", bool),
        )
    rdev = None
    rm = meta["rdev"]
    if rm is not None:
        rt = rm["dtypes"]
        per = {x: slots(f"r_{x}", np.dtype(rt[x])) for x in _RDEV}
        adu_per = {x: col(f"{ADU}.r_{x}", np.dtype(rt[f"adu_{x}"])) for x in _RDEV}
        rdev = RDevTerms(
            base=per["base"], fees=per["fees"], review=per["review"], dep=per["dep"],
            cps=_unarr(rm["cps"]), rcls=_unarr(rm["rcls"]),
            adu_base=adu_per["base"], adu_fees=adu_per["fees"],
            adu_review=adu_per["review"], adu_dep=adu_per["dep"],
            adu_cps=float(rm["adu_cps"]), adu_rcls=int(rm["adu_rcls"]),
            adu_units=col(f"{ADU}.r_units", np.float64) if rm["adu_units"] else None,
        )  # fmt: skip
    atoms = Atoms(
        row=row,
        n_rows=int(meta["n_rows"]),
        county=county,
        parcels=col("parcels", np.float64),
        millage=col("millage", np.float64),
        fin=fin,
        carry=slots("carry", np.float64),
        cap=slots("cap", np.float64),
        units=slots("units", np.float64),
        cls=slots("class", np.dtype(dt["cls"])),
        group=slots("cost_group", np.dtype(dt["group"])),
        for_sale=slots("for_sale", bool),
        valid=slots("valid", bool),
        tau=float(meta["tau"]),
        adu=adu,
        rdev=rdev,
    )
    split = adu_split = None
    if meta["split"]:
        split = np.stack(
            [np.stack([col(f"{o}.{c}", np.float64) for c in SPLIT_TERMS], axis=1)
             for o in SLOTS], axis=1,
        )  # fmt: skip
        if meta["adu"]:
            adu_split = np.stack(
                [col(f"{ADU}.{c}", np.float64) for c in SPLIT_TERMS], axis=1
            )
    return AtomSet(
        atoms=atoms,
        rows=rows,
        lots={(x[0], x[1]): int(x[2]) for x in meta["lots"]},
        missing={(x[0], x[1]): int(x[2]) for x in meta["missing"]},
        split=split,
        adu_split=adu_split,
    )


def parquet_bytes(table: pa.Table) -> bytes:
    """Return table as Parquet bytes, the release store: one row group, no
    statistics, zstd; the same table always gives the same bytes."""
    sink = io.BytesIO()
    pq.write_table(table, sink, row_group_size=max(table.num_rows, 1), **_PARQUET)
    return sink.getvalue()


def ipc_file(table: pa.Table) -> bytes:
    """Return table as one uncompressed Arrow IPC file, the live store's format and
    the basis of the 256 MB cap."""
    sink = io.BytesIO()
    with pa.ipc.new_file(sink, table.schema) as writer:
        writer.write_table(table.combine_chunks())
    return sink.getvalue()


def decoded_sha(table: pa.Table) -> str:
    """Return the sha256 of a decoded table (its canonical IPC file bytes): the
    release and live stores must give the same value (ARCH-15)."""
    return hashlib.sha256(ipc_file(table)).hexdigest()


def layout(bytes_by_county: Mapping[str, int], shared: int) -> tuple[bool, str]:
    """Return (over, layout) of a run store: the atom tables' IPC bytes per county
    plus shared bytes (the place table, kept whole) against the 256 MB cap; one file
    at or below it, else per-county shards, a shard over the cap alone going to the
    job lane (b2p.atoms.over_cap, D-4.4)."""
    return over_cap(dict(bytes_by_county), sum(bytes_by_county.values()) + shared)


__all__ = [
    "ATOM_DIR",
    "KEY_COLUMNS",
    "REPLAY_FILE",
    "SCHEMA_VERSION",
    "county_tables",
    "decoded_sha",
    "ipc_file",
    "layout",
    "parquet_bytes",
    "rebuild",
    "replay_bytes",
]
