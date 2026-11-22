"""This module writes the run's atom tables (B9, D-4.4 item 1, D-4.9, ARCH-15): one
table per county with each atom's decoded row key (scenario, side, county, House
and Senate district, place, rule pattern, fee area, transit class), its parcel count
and millage, and per option slot and for the ADU the USD values, the split cost
terms, units, class, valuation path and validity. No parcel id, address or owner.

Session V23 made it. The release store is Parquet (deterministic bytes); the live
store reads the same table as an Arrow IPC file (WP2), and both decode to the same
table (decoded_sha). The 256 MB cap (STATUS "D-4.4 amendment") is counted on the
Arrow IPC bytes of the atom tables plus the place table (b2p.places).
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

SCHEMA_VERSION = "v23.1"
ATOM_DIR = "atoms"  # run folder: atoms/<county fips>.parquet
KEY_COLUMNS: tuple[str, ...] = (
    "scenario", "side", "county_fips", "sldl", "sldu", "place", "pattern",
    "fee_area_kind", "fee_area_id", "transit",
)  # fmt: skip
_FIN = ("value", "hard", "other", "floor", "ins_flood", "ins_wind")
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
        if a.adu is not None:
            a_fin = np.asarray(a.adu.fin, dtype=np.float64)
            for c, name in enumerate(_FIN):
                cols[f"{ADU}.{name}"] = pa.array(a_fin[at, c])
            for c, name in enumerate(SPLIT_TERMS):
                cols[f"{ADU}.{name}"] = pa.array(a_split[at, c])
            cols[f"{ADU}.valid"] = pa.array(np.asarray(a.adu.valid, bool)[at])
        out[f] = pa.table(cols).replace_schema_metadata(_meta())
    return out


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
    "SCHEMA_VERSION",
    "county_tables",
    "decoded_sha",
    "ipc_file",
    "layout",
    "parquet_bytes",
]
