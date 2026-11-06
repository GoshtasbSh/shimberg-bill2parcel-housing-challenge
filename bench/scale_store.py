"""This module builds synthetic replica stores for the scale bench: Alachua's per-county
layers copied into N fake counties (DOR numbers 11 to 10 + N, each with its FIPS code).

Session V02b made it. It reads the real store read-only, writes the copies into a cache
folder keyed by the size, the source files and the builder version, and skips the
rebuild when that key is already there.
"""

import hashlib
import json
import os
import shutil
import time
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import b2p
import pyarrow as pa  # type: ignore[import-untyped]
import pyarrow.compute as pc  # type: ignore[import-untyped]
import pyarrow.parquet as pq  # type: ignore[import-untyped]
from b2p import store

REPO = Path(__file__).resolve().parents[1]
# Change this number whenever the builder would write a different replica, so cached
# replicas of the old builder are never reused.
BUILDER_VERSION = 1
SOURCE_CO_NO = 11  # Alachua: the county that is copied
MAX_COUNTIES = 67
CACHE_ENV = "B2P_SCALE_CACHE"
# Per-county layers (folder under the data dir): every county's copy is the Alachua
# partition with co_no (and county_fips when present) relabelled. The engine's parcels
# view reads exactly these. Flood, transit and zoning layers are not copied: the
# simulation never reads them directly (the parcel joins already hold their result) and
# they would add about 40 MB per county.
PER_COUNTY = (
    "parcels-fgio",
    "nal-dor",
    "impact-fees",
    "store/parcel_place",
    "store/parcel_joins",
)
# Statewide layers keyed by county (key columns, first one present decides): a fake
# county keeps its own rows; one with none gets Alachua's rows relabelled.
STATEWIDE_KEYED = {
    "rents-hud": ("county_fips",),
    "income-limits-fhfc": ("county_fips",),
    "millage-dor": ("co_no",),
    "bebr-projections": ("county_fips", "co_no"),
    "construction-cost-bps": ("county_fips",),
    "permits-bps": ("county_fips",),
}
STATEWIDE_COPIED = ("counties-census", "places-census", "acsc-boundaries")
META = "meta.json"


@dataclass
class Replica:
    """One built (or cached) replica store: where it is and what it holds."""

    path: Path
    key: str
    n: int
    counties: list[int]
    parcel_rows: int
    disk_bytes: int
    build_s: float
    cache_hit: bool


def replica_counties(n: int) -> list[int]:
    """Return the DOR numbers of an N county replica: 11 (Alachua) up to 10 + N."""
    if not 1 <= n <= MAX_COUNTIES:
        raise ValueError(f"counties must be 1 to {MAX_COUNTIES}, got {n}")
    return list(range(SOURCE_CO_NO, SOURCE_CO_NO + n))


def cache_root() -> Path:
    """Return the cache folder: $B2P_SCALE_CACHE, else worktrees/.scale-cache.

    The default sits next to the worktrees, which Dropbox ignores; it is never inside
    the repo, so git never sees it.
    """
    env = os.environ.get(CACHE_ENV)
    return Path(env) if env else REPO.parent / ".scale-cache"


def _county_file(src: Path, layer: str) -> Path:
    return src / layer / f"co_no={SOURCE_CO_NO}" / "part.parquet"


def _statewide_file(src: Path, layer: str) -> Path:
    return src / layer / f"{layer}.parquet"


def _source_files(src: Path) -> list[Path]:
    """Return the source files the builder reads (and the store file) that exist."""
    files = [_county_file(src, layer) for layer in PER_COUNTY]
    files += [_statewide_file(src, layer) for layer in STATEWIDE_KEYED]
    files += [_statewide_file(src, layer) for layer in STATEWIDE_COPIED]
    files.append(src / store.STORE)
    return [f for f in files if f.is_file()]


ENGINE_VIEW_FILES = ("parcels_view.sql", "parcels_view.py", "store.py")


def _engine_dir() -> Path:
    """Return the folder of the imported b2p package (it may be another worktree's)."""
    return Path(b2p.__file__).resolve().parent


def engine_fingerprint() -> str:
    """Return a SHA-256 over the content of the engine files that make the view SQL.

    The replica's b2p.duckdb embeds that SQL, so an engine change must be a cache miss.
    """
    h = hashlib.sha256()
    folder = _engine_dir()
    for name in ENGINE_VIEW_FILES:
        h.update(f"{name}|".encode())
        h.update((folder / name).read_bytes())
        h.update(b"\n")
    return h.hexdigest()


def source_fingerprint(src: Path) -> str:
    """Return a SHA-256 over every source file (path, size, mtime) and engine views."""
    h = hashlib.sha256()
    h.update(f"engine|{engine_fingerprint()}\n".encode())
    for f in _source_files(src):
        st = f.stat()
        h.update(f"{f.relative_to(src)}|{st.st_size}|{st.st_mtime_ns}\n".encode())
    return h.hexdigest()


def cache_key(n: int, fingerprint: str) -> str:
    return f"x{n}-{fingerprint[:16]}-b{BUILDER_VERSION}"


def _write_options(path: Path) -> dict[str, Any]:
    """Return the Parquet write options that copy the source file's layout."""
    meta = pq.ParquetFile(path).metadata
    col = meta.row_group(0).column(0) if meta.num_row_groups else None
    group = max(
        (meta.row_group(i).num_rows for i in range(meta.num_row_groups)), default=1
    )
    return {
        "compression": col.compression.lower() if col is not None else "zstd",
        "row_group_size": max(group, 1),
        "write_statistics": bool(col.is_stats_set) if col is not None else False,
    }


def _relabel(table: pa.Table, co_no: int) -> pa.Table:
    """Return table with co_no and county_fips (when present) set to the county's."""
    rows = table.num_rows
    for name, value in (("co_no", co_no), ("county_fips", store.COUNTY_FIPS[co_no])):
        if name in table.column_names:
            i = table.column_names.index(name)
            kind = table.schema.field(i).type
            table = table.set_column(i, name, pa.repeat(pa.scalar(value, kind), rows))
    return table


def _fill_statewide(
    table: pa.Table, keys: tuple[str, ...], counties: list[int]
) -> pa.Table:
    """Return table plus Alachua's rows relabelled for each county with no rows."""
    key = next((k for k in keys if k in table.column_names), None)
    if key is None:
        return table
    want = (lambda c: store.COUNTY_FIPS[c]) if key == "county_fips" else (lambda c: c)
    have = set(pc.unique(table.column(key)).to_pylist())
    mine = table.filter(
        pc.equal(
            table.column(key),
            pa.scalar(want(SOURCE_CO_NO), table.schema.field(key).type),
        )
    )
    extra = [
        _relabel(mine, c) for c in counties if want(c) not in have and mine.num_rows
    ]
    return pa.concat_tables([table, *extra]) if extra else table


def _views(root: Path) -> dict[str, list[Path]]:
    """Return view name to files for the layers present in a replica folder."""
    views = {
        v: f for v, i in store.LAYER_VIEWS.items() if (f := store._layer_files(root, i))
    }
    for view, folder in (
        ("parcel_place", store.LOOKUP),
        ("parcel_joins", "store/parcel_joins"),
    ):
        if files := store.partitions(root / folder):
            views[view] = files
    return views


def _du(root: Path) -> int:
    return sum(f.stat().st_size for f in root.rglob("*") if f.is_file())


def _build(
    src: Path, n: int, final: Path, key: str, fingerprint: str
) -> dict[str, Any]:
    """Write the replica into a scratch folder, move it to final, add the store file."""
    import duckdb

    start = time.perf_counter()
    counties = replica_counties(n)
    scratch = final.with_name(f".build-{key}-{os.getpid()}")
    shutil.rmtree(scratch, ignore_errors=True)
    scratch.mkdir(parents=True)
    try:
        for layer in STATEWIDE_COPIED:
            if (f := _statewide_file(src, layer)).is_file():
                (scratch / layer).mkdir(parents=True, exist_ok=True)
                shutil.copy2(f, scratch / layer / f.name)
        for layer, keys in STATEWIDE_KEYED.items():
            if not (f := _statewide_file(src, layer)).is_file():
                continue
            (scratch / layer).mkdir(parents=True, exist_ok=True)
            filled = _fill_statewide(pq.read_table(f), keys, counties)
            pq.write_table(filled, scratch / layer / f.name, **_write_options(f))
        jobs: list[tuple[pa.Table, int, Path, dict[str, Any]]] = []
        for layer in PER_COUNTY:
            if not (f := _county_file(src, layer)).is_file():
                continue
            table, opts = pq.read_table(f), _write_options(f)
            for c in counties:
                dst = scratch / layer / f"co_no={c}" / "part.parquet"
                dst.parent.mkdir(parents=True, exist_ok=True)
                if c == SOURCE_CO_NO:
                    shutil.copy2(f, dst)
                else:
                    jobs.append((table, c, dst, opts))
        with ThreadPoolExecutor(max_workers=min(8, os.cpu_count() or 1)) as pool:
            done = pool.map(
                lambda j: pq.write_table(_relabel(j[0], j[1]), j[2], **j[3]), jobs
            )
            list(done)  # raises the first write error
        shutil.rmtree(final, ignore_errors=True)
        os.replace(scratch, final)
    finally:
        shutil.rmtree(scratch, ignore_errors=True)
    # The store file names absolute paths, so it is made after the folder is in place.
    con = duckdb.connect(str(final / store.STORE))
    try:
        store._create_views(con, _views(final))
    finally:
        con.close()
    rows = n * pq.ParquetFile(_county_file(src, "parcels-fgio")).metadata.num_rows
    meta = {
        "complete": True,
        "key": key,
        "n": n,
        "builder_version": BUILDER_VERSION,
        "fingerprint": fingerprint,
        "counties": counties,
        "parcel_rows": rows,
        "disk_bytes": _du(final),
        "build_s": time.perf_counter() - start,
    }
    # Last and atomic: a folder without a finished meta.json is never reused.
    tmp = final / f"{META}.tmp"
    tmp.write_text(json.dumps(meta, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    os.replace(tmp, final / META)
    return meta


def _hit(final: Path, key: str) -> dict[str, Any] | None:
    """Return a complete cache entry's meta, else None (missing, partial or stale)."""
    try:
        meta = json.loads((final / META).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    ok = (
        isinstance(meta, dict)
        and meta.get("key") == key
        and meta.get("complete") is True
        and (final / store.STORE).is_file()
    )
    return meta if ok else None


def ensure_replica(src: Path, n: int, cache: Path | None = None) -> Replica:
    """Return the N county replica of the source store, building it when not cached.

    src is a data folder (read only); raises FileNotFoundError without Alachua parcels.
    Older cached replicas of the same size are removed after a new one is built.
    """
    replica_counties(n)
    if not _county_file(src, "parcels-fgio").is_file():
        raise FileNotFoundError(
            f"no parcels-fgio county {SOURCE_CO_NO} partition under {src}"
        )
    root = cache if cache is not None else cache_root()
    fingerprint = source_fingerprint(src)
    key = cache_key(n, fingerprint)
    final = root / key
    meta = _hit(final, key)
    hit = meta is not None
    if meta is None:
        root.mkdir(parents=True, exist_ok=True)
        meta = _build(src, n, final, key, fingerprint)
        for old in root.glob(f"x{n}-*-b*"):
            if old.name != key and old.is_dir():
                shutil.rmtree(old, ignore_errors=True)
    return Replica(
        path=final,
        key=key,
        n=n,
        counties=[int(c) for c in meta["counties"]],
        parcel_rows=int(meta["parcel_rows"]),
        disk_bytes=int(meta["disk_bytes"]),
        build_s=float(meta["build_s"]),
        cache_hit=hit,
    )
