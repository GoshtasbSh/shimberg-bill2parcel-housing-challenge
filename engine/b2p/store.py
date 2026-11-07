"""This module builds the DuckDB store: one view per fetched layer and the parcels view,
which starts from the parcel polygons so no parcel is dropped by a join. Session 02 made
it (b2p data build-store, and b2p data fetch after a fetch). Session 03 added twelve
layer views and moved the parcels view SQL to parcels_view.py. Session V03 made the
store read each layer through datalock.layer_dir (its immutable object when data/current
has one) and record the lock sha it was built from in the b2p_lock table.
"""

from __future__ import annotations

import os
import re
import shutil
import tempfile
from collections.abc import Callable, Mapping
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import TYPE_CHECKING

from b2p import states
from b2p.datalock import Pin, gen_lock, layer_dir, pinned
from b2p.download import data_dir, safe_child
from b2p.io import move_file, swap_dir

# duckdb, numpy, pyarrow and shapely load in the functions that use them, so the
# commands that never build the store (b2p data status, validate) start without them.
if TYPE_CHECKING:
    import duckdb
    import numpy as np
    import pyarrow as pa  # type: ignore[import-untyped]


STORE = "b2p.duckdb"
LOCK_TABLE = "b2p_lock"  # one row: the data.lock sha the store was built from
LOOKUP = "store/parcel_place"
SQFT_PER_M2 = 1 / 0.3048**2  # the international foot is exactly 0.3048 m
# County number -> five digit FIPS code of the active state pack (states/<id>.yaml,
# b2p.states; Session V06 WP2 moved the Florida rule, DOR numbers 11 to 77 with
# Miami-Dade 086, into states/fl.yaml as an explicit cited list).
COUNTY_FIPS: dict[int, str] = states.active().county_fips
# View name -> layer id; each view reads that layer's folder in the data dir.
LAYER_VIEWS = {
    "counties": "counties-census",
    "places": "places-census",
    "parcel_polygons": "parcels-fgio",
    "parcel_attributes": "nal-dor",
    "rents": "rents-hud",
    "income_limits": "income-limits-fhfc",
    "construction_cost": "construction-cost-bps",
    "permits": "permits-bps",
    "flood_zones": "flood-nfhl",
    "transit_stops": "transit-gtfs",
    "millage": "millage-dor",
    "impact_fees": "impact-fees",
    "zoning_verified": "zoning-verified",
    "zoning_proxy": "zoning-proxy",
    "bebr_projections": "bebr-projections",
    "acsc_areas": "acsc-boundaries",
}
_PARTITION = re.compile(r"co_no=(\d{2})")
_GLOB = re.compile(r"[*?\[\]{}]")

# Session V05b WP2 (06-DESIGN B2 and D-2.5, ARCH-7 config part): every DuckDB connection
# of the engine opens with a memory_limit and a thread count read from these variables.
# DuckDB's own defaults are 80% of RAM and one thread per CPU core (DuckDB configuration
# overview, https://duckdb.org/docs/stable/configuration/overview, accessed 2026-11-07).
MEMORY_ENV = "B2P_DUCKDB_MEMORY_LIMIT"
THREADS_ENV = "B2P_DUCKDB_THREADS"
# estimate: 1 GiB. D-2.5 caps peak RSS at 8 GB summed over the run child, the API
# process and a live worker, each of which may open DuckDB; DuckDB's 80% default
# (12.7 GiB on the 16 GB machine) could alone pass that cap. The Alachua parcel read
# took the same time under 512 MiB as under the default (V05b WP2 measurement), so
# 1 GiB is twice the measured need; three such caps (3.2 GiB) leave room for the run
# child's Arrow arrays. The statewide server sets B2P_DUCKDB_MEMORY_LIMIT higher.
DEFAULT_MEMORY_LIMIT_BYTES = 1024**3
# estimate: refuse limits under 256 MiB, half the smallest limit measured to work.
MIN_MEMORY_LIMIT_BYTES = 256 * 1024**2
# estimate: refuse more threads than 4 per core; past that only contention grows.
MAX_THREADS_PER_CORE = 4
_MEMORY = re.compile(r"(\d+(?:\.\d+)?)\s*([kmgt]i?b|b)?", re.ASCII | re.IGNORECASE)
_UNITS = {
    "b": 1,
    **{u + "b": 1000**i for i, u in enumerate("kmgt", 1)},
    **{u + "ib": 1024**i for i, u in enumerate("kmgt", 1)},
}


def _physical_memory() -> int | None:
    """Return the machine's physical memory in bytes, or None where it is unknown."""
    try:
        return os.sysconf("SC_PAGE_SIZE") * os.sysconf("SC_PHYS_PAGES")
    except (AttributeError, ValueError, OSError):
        return None


def _memory_bytes(value: str) -> int:
    """Return a memory limit such as 4GB, 512 MiB or 2147483648 (bytes) in bytes."""
    found = _MEMORY.fullmatch(value)
    unit = (found[2] or "b").lower() if found else ""
    if found is None or (unit == "b" and "." in found[1]):
        raise ValueError(
            f"{MEMORY_ENV}={value!r} is not a memory size: write a number with "
            "B, KB, MB, GB, TB (1000^i) or KiB, MiB, GiB, TiB (1024^i), e.g. 4GiB"
        )
    size = int(float(found[1]) * _UNITS[unit])
    ram = _physical_memory()
    if size < MIN_MEMORY_LIMIT_BYTES or (ram is not None and size > ram):
        top = f" and at most the physical memory ({ram} bytes)" if ram else ""
        raise ValueError(
            f"{MEMORY_ENV}={value!r} is {size} bytes; it must be at least "
            f"{MIN_MEMORY_LIMIT_BYTES} bytes (256 MiB){top}"
        )
    return size


def _threads(value: str) -> int:
    """Return a DuckDB thread count from 1 to MAX_THREADS_PER_CORE per core."""
    top = MAX_THREADS_PER_CORE * (os.cpu_count() or 1)
    if not value.isascii() or not value.isdigit() or not 1 <= int(value) <= top:
        raise ValueError(
            f"{THREADS_ENV}={value!r} must be a whole number from 1 to {top}"
        )
    return int(value)


def duckdb_config(
    env: Mapping[str, str] | None = None,
) -> dict[str, str | bool | int | float | list[str]]:
    """Return the DuckDB connect config from env (default the process environment).

    Blank or unset variables take the defaults; a bad value raises ValueError naming its
    variable. Only the parsed numbers reach DuckDB, never the text as given.
    """
    env = os.environ if env is None else env
    memory = env.get(MEMORY_ENV, "").strip()
    threads = env.get(THREADS_ENV, "").strip()
    size = _memory_bytes(memory) if memory else DEFAULT_MEMORY_LIMIT_BYTES
    return {
        "memory_limit": f"{size}B",
        "threads": _threads(threads) if threads else (os.cpu_count() or 1),
    }


# D-4.1: parcels are cut into blocks of 4096 by global index and a chunk is whole
# blocks, so a chunk size is the parcels per chunk (D-2.5) rounded down to whole blocks.
# Team lead L-2 (2026-11-07): the chunk size never changes outputs (byte-identical at
# every chunk size, Session V06 WP3), so it is a memory setting here, read from
# B2P_PARCELS_PER_CHUNK, and not in the assumption set, its hash or the run inputs.
CHUNK_BLOCK = 4096
CHUNK_ENV = "B2P_PARCELS_PER_CHUNK"
# Team lead L-1 (2026-11-07), estimate: D-2.5 caps peak resident memory at 8 GB
# (10^9 bytes) summed over the run child, the API process and a live worker. Measured
# by Session V06 WP3 on the 16 GB Mac (b2p run simulate, default scenarios, 1,024
# draws, SCENARIO_THREADS 4, real Alachua subsets of 25,000, 50,000 and 100,000
# parcels, getrusage maxrss, least squares): run child fixed memory 0.418 and 0.456 GB,
# slope 15,821 and 16,349 bytes per parcel; Alachua API process about 0.44 GB. The
# default takes the higher fixed memory and slope, so the cap holds at both ends.
# The live worker (B10) is not measured yet; the real 250,000+ parcel test is Phase S.
MEMORY_CAP_BYTES = 8 * 10**9
RUN_FIXED_BYTES = 456_000_000
API_BYTES = 440_000_000
BYTES_PER_PARCEL = 16_349
DEFAULT_PARCELS_PER_CHUNK = (
    MEMORY_CAP_BYTES - RUN_FIXED_BYTES - API_BYTES
    # 434,521 (434,176 in whole blocks); about 436,000 (team lead L-1)
) // BYTES_PER_PARCEL


def chunk_parcels(env: Mapping[str, str] | None = None) -> int:
    """Return the parcels per memory chunk, rounded down to whole CHUNK_BLOCK blocks.

    B2P_PARCELS_PER_CHUNK in env (default the process environment) overrides
    DEFAULT_PARCELS_PER_CHUNK; blank or unset takes the default. A value that is not a
    whole number of at least CHUNK_BLOCK raises ValueError naming the variable. It
    works beside DuckDB's own memory_limit (duckdb_config), which the slope includes.
    """
    env = os.environ if env is None else env
    text = env.get(CHUNK_ENV, "").strip()
    if not text:
        value = DEFAULT_PARCELS_PER_CHUNK
    elif text.isascii() and text.isdigit() and int(text) >= CHUNK_BLOCK:
        value = int(text)
    else:
        raise ValueError(
            f"{CHUNK_ENV}={text!r} must be a whole number of at least {CHUNK_BLOCK}"
        )
    return value // CHUNK_BLOCK * CHUNK_BLOCK


def open_duckdb(
    path: str = ":memory:", *, read_only: bool = False
) -> duckdb.DuckDBPyConnection:
    """Open a DuckDB connection with the configured memory_limit and threads."""
    import duckdb

    return duckdb.connect(path, read_only=read_only, config=duckdb_config())


def partitions(folder: Path) -> list[Path]:
    """Return folder/co_no=NN/part.parquet for the pack's county numbers, in order."""
    found = folder.glob("co_no=*/part.parquet") if folder.is_dir() else []
    matches = ((p, _PARTITION.fullmatch(p.parent.name)) for p in found)
    return sorted(p for p, m in matches if m and int(m[1]) in COUNTY_FIPS)


def _layer_files(root: Path, layer_id: str, pin: Pin | None = None) -> list[Path]:
    """Return the layer's statewide Parquet file, else its county partitions, from
    the folder datalock.layer_dir names (pin: a generation already read)."""
    folder = layer_dir(layer_id, root, pin)
    statewide = folder / f"{layer_id}.parquet"
    return [statewide] if statewide.is_file() else partitions(folder)


def scratch_folder(data: Path, prefix: str) -> Path:
    """Return a new empty folder under data/tmp for work that is swapped in later."""
    scratch = safe_child(data, "tmp")
    scratch.mkdir(parents=True, exist_ok=True)
    return Path(tempfile.mkdtemp(prefix=prefix, dir=scratch))


def swap_in(new: Path, final: Path, merge: bool = False) -> None:
    """Put folder new in final's place by renames; merge keeps final's partitions."""
    for part in final.glob("co_no=*") if merge else []:
        if not (new / part.name).exists():
            shutil.copytree(part, new / part.name, copy_function=os.link)
    swap_dir(new, final)


def _place_shapes(path: Path) -> tuple[np.ndarray, np.ndarray]:
    """Return the place shapes by place_geoid, invalid ones repaired, and geoids."""
    import numpy as np
    import pyarrow.compute as pc  # type: ignore[import-untyped]
    import pyarrow.parquet as pq  # type: ignore[import-untyped]
    import shapely  # type: ignore[import-untyped]

    table = pq.read_table(path, columns=["place_geoid", "geometry"])
    table = table.filter(pc.is_valid(table["place_geoid"])).sort_by("place_geoid")
    shapes = shapely.from_wkb(table["geometry"].to_numpy(zero_copy_only=False))
    bad = ~shapely.is_missing(shapes) & ~shapely.is_valid(shapes)
    shapes[bad] = shapely.make_valid(shapes[bad])
    geoids = np.array(table["place_geoid"].to_pylist(), dtype=object)
    return shapes, geoids


def _first_rows(ids: pa.ChunkedArray) -> np.ndarray:
    """Return the row numbers of the first row of each parcel id, nulls left out."""
    import numpy as np
    import pyarrow as pa
    import pyarrow.compute as pc

    rows = pa.table({"parcel_id": ids, "i": np.arange(len(ids))})
    first = rows.group_by("parcel_id", use_threads=False).aggregate([("i", "min")])
    first = first.filter(pc.is_valid(first["parcel_id"]))
    return np.sort(first["i_min"].to_numpy())


def _lookup(table: pa.Table, places: np.ndarray, geoids: np.ndarray) -> pa.Table:
    """Return co_no, parcel_id, place_geoid for one county, one row per parcel id.

    A point on a boundary counts as inside (covered_by); among overlapping places the
    lowest place_geoid wins. A parcel without a point or outside every place gets null.
    """
    import numpy as np
    import pyarrow as pa
    import shapely

    keep = _first_rows(table["parcel_id"])
    lon = table["lon"].to_numpy(zero_copy_only=False)[keep].astype(float)
    lat = table["lat"].to_numpy(zero_copy_only=False)[keep].astype(float)
    has = np.isfinite(lon) & np.isfinite(lat)
    points = np.full(len(keep), None, dtype=object)
    points[has] = shapely.points(lon[has], lat[has])
    # Each place is queried once against a tree of the points (covers), which gives
    # the pairs a point query with covered_by gives without walking a place per point.
    place_no, point_no = shapely.STRtree(points).query(places, predicate="covers")
    best = np.full(len(keep), len(geoids))
    np.minimum.at(best, point_no, place_no)
    found = best < len(geoids)
    place = np.full(len(keep), None, dtype=object)
    place[found] = geoids[best[found]]
    return pa.table(
        {
            "co_no": table["co_no"].take(keep).cast(pa.int16()),
            "parcel_id": table["parcel_id"].take(keep).cast(pa.string()),
            "place_geoid": pa.array(place, pa.string()),
        }
    )


def build_place_lookup(data: Path) -> int:
    """Write store/parcel_place/co_no=NN/part.parquet from parcel points and places.

    The whole lookup is written to a temp folder first, then swapped in; returns rows.
    """
    import pyarrow.parquet as pq

    polygons = partitions(layer_dir(LAYER_VIEWS["parcel_polygons"], data))
    places = _layer_files(data, LAYER_VIEWS["places"])
    if not polygons or not places:
        raise ValueError("the place lookup needs parcels-fgio and places-census data")
    shapes, geoids = _place_shapes(places[0])
    new = scratch_folder(data, "parcel-place-")
    rows = 0
    try:
        for path in polygons:
            columns = ["co_no", "parcel_id", "lon", "lat"]
            out = _lookup(pq.read_table(path, columns=columns), shapes, geoids)
            part = new / path.parent.name / "part.parquet"
            part.parent.mkdir()
            pq.write_table(out, part, compression="zstd")
            rows += out.num_rows
        swap_in(new, safe_child(data, LOOKUP))
    finally:
        shutil.rmtree(new, ignore_errors=True)
    return rows


def _sql_text(text: str) -> str:
    return "'" + text.replace("'", "''") + "'"


def _source(files: list[Path]) -> str:
    """Return a read_parquet call over absolute file paths; refuse glob characters."""
    for path in files:
        if _GLOB.search(str(path)):
            raise ValueError(f"the data path {path} holds a glob character; move it")
    names = ", ".join(_sql_text(str(path)) for path in files)
    return f"read_parquet([{names}], hive_partitioning = false)"


def _create_views(
    con: duckdb.DuckDBPyConnection, sources: dict[str, list[Path]]
) -> None:
    """Create one view per layer with data, then the parcels view over the polygons."""
    from b2p.parcels_view import parcels_sql  # parcels_view.py imports this module

    for view, files in sources.items():
        source = _source(files)  # quoted absolute paths; view is a fixed name
        con.execute(f"CREATE VIEW {view} AS SELECT * FROM {source}")  # noqa: S608
    if "parcel_polygons" in sources:
        con.execute(parcels_sql(set(sources)))


def _add_joins(
    root: Path, polygons: bool, ready: Callable[[], object]
) -> list[Path] | None:
    """Build the Session 03 parcel joins when polygons and a spatial layer are there and
    return their partitions; ready() runs before anything is swapped in or removed."""
    from b2p.parcels import SPATIAL, build_parcel_joins
    from b2p.parcels_view import JOINS

    spatial = any(_layer_files(root, i) for i in (*SPATIAL, "acsc-boundaries"))
    if polygons and spatial:
        build_parcel_joins(root, ready)
        return partitions(safe_child(root, JOINS))
    ready()
    shutil.rmtree(safe_child(root, JOINS), ignore_errors=True)
    return None


def build_store(data: Path | None = None) -> Path:
    """(Re)create data/b2p.duckdb with a view per present layer and the parcels view.

    Views name absolute Parquet paths (DuckDB reads relative ones from the working
    folder), so rebuild after moving the data folder. The new file replaces the old
    one only when it is complete. The place lookup and the parcel joins are built at
    once; the joins are swapped in only after the lookup succeeded, and a lookup
    failure is the one raised, as when they ran one after the other. Layers are read
    from the generation data/current names at the start; if a fetch swaps it while
    the store is built (or gc frees the old generation, so a read fails), the build
    runs again, so a store never mixes generations. The last check and the store
    swap hold the generation lock shared, so gc cannot free the generation the new
    store names before the store pins it; the long source build holds no lock, so
    fetches are not held up by it (review round 4, F5).
    """
    root = (data or data_dir()).resolve()
    root.mkdir(parents=True, exist_ok=True)
    final = root / STORE
    while True:
        pin = pinned(root)
        try:
            sources = _build_sources(root, pin)
        except Exception:
            if pinned(root) != pin:
                continue  # the generation moved on mid-build: build again
            raise
        with gen_lock(root, shared=True):
            if pinned(root) != pin:
                continue
            folder = scratch_folder(root, "store-")
            try:
                new = folder / STORE
                _write_store(new, sources, pin)
                final.with_name(STORE + ".wal").unlink(missing_ok=True)
                move_file(new, final)
            finally:
                shutil.rmtree(folder, ignore_errors=True)
            return final


def _build_sources(root: Path, pin: Pin) -> dict[str, list[Path]]:
    """Build the place lookup and parcel joins and return the files of every view."""
    sources = {
        v: f for v, i in LAYER_VIEWS.items() if (f := _layer_files(root, i, pin))
    }
    from b2p import districts

    place = "parcel_polygons" in sources and "places" in sources
    district = "parcel_polygons" in sources and districts.ready(root)
    with ThreadPoolExecutor(max_workers=3) as pool:
        lookup = pool.submit(build_place_lookup, root) if place else None
        # Session V07 (B13): the House and Senate district lookup, beside the place
        # lookup; it reads only parcel points and the data/geo point join files.
        joined_districts = (
            pool.submit(districts.build_district_lookup, root) if district else None
        )

        def ready() -> object:
            return lookup.result() if lookup is not None else None

        joins = pool.submit(_add_joins, root, "parcel_polygons" in sources, ready)
        ready()
        if place:
            sources["parcel_place"] = partitions(safe_child(root, LOOKUP))
        else:
            shutil.rmtree(safe_child(root, LOOKUP), ignore_errors=True)
        if (joined := joins.result()) is not None:
            sources["parcel_joins"] = joined
        if joined_districts is not None:
            joined_districts.result()
            sources["parcel_districts"] = partitions(safe_child(root, districts.LOOKUP))
        else:
            shutil.rmtree(safe_child(root, districts.LOOKUP), ignore_errors=True)
    return sources


def _write_store(new: Path, sources: dict[str, list[Path]], pin: Pin) -> None:
    """Write the views and the b2p_lock row into a new store file."""
    con = open_duckdb(str(new))
    try:
        _create_views(con, sources)
        con.execute(
            f"CREATE TABLE {LOCK_TABLE} AS SELECT CAST(? AS VARCHAR) AS lock_sha",  # noqa: S608
            [pin.lock_sha],
        )
    finally:
        con.close()


def connect(data: Path | None = None) -> duckdb.DuckDBPyConnection:
    """Open the store read-only; raise FileNotFoundError when it was never built."""

    path = (data or data_dir()) / STORE
    if not path.is_file():
        raise FileNotFoundError(f"no store at {path}; run b2p data build-store")
    return open_duckdb(str(path), read_only=True)


def view_names(data: Path | None = None) -> list[str]:
    """Return the names of the views in the store, sorted."""
    con = connect(data)
    try:
        sql = "SELECT view_name FROM duckdb_views() WHERE NOT internal ORDER BY 1"
        return [str(row[0]) for row in con.sql(sql).fetchall()]
    finally:
        con.close()


def _count(con: duckdb.DuckDBPyConnection, sql: str) -> int:
    row = con.sql(sql).fetchone()
    return int(row[0]) if row else 0


def _match(con: duckdb.DuckDBPyConnection, left: str, kind: str, right: str) -> int:
    """Count rows of the left view with (SEMI) or without (ANTI) a key in the right."""
    # left, kind and right are fixed names in this file, never user input.
    join = f"{left} {kind} JOIN {right} USING (co_no, parcel_id)"
    return _count(con, f"SELECT count(*) FROM {join}")  # noqa: S608


def join_report(data: Path | None = None) -> dict[str, int]:
    """Return the counts behind the parcels view; raise ValueError without polygons."""
    views = view_names(data)
    if "parcels" not in views:
        raise ValueError("the store has no parcels view; fetch parcels-fgio first")
    con = connect(data)
    try:
        polygons = _count(con, "SELECT count(*) FROM parcel_polygons")
        report = {"polygons": polygons, "attributes": 0, "joined": 0}
        report |= {"polygons_without_attributes": polygons}
        report |= {"attributes_without_polygon": 0}
        if "parcel_attributes" in views:
            poly, attr = "parcel_polygons", "parcel_attributes"
            report["attributes"] = _count(con, "SELECT count(*) FROM parcel_attributes")
            report["joined"] = _match(con, poly, "SEMI", attr)
            report["polygons_without_attributes"] = _match(con, poly, "ANTI", attr)
            report["attributes_without_polygon"] = _match(con, attr, "ANTI", poly)
        outside = "SELECT count(*) FROM parcels WHERE place_geoid = ''"
        report["outside_any_place"] = _count(con, outside)
        return report
    finally:
        con.close()
