"""This script reads Florida parcel polygons from the FGIO statewide File Geodatabase.

It finds every requested county's rows in one pass over CO_NO, then reads each county
by feature id (PARCEL_ID and the shape), drops Z and M, merges rows that share a parcel
id into one parcel, computes the lot area in the file's projection and a lon, lat point
inside each parcel, and writes co_no=NN/part.parquet. Session 02 made it; the Session
03 performance pass split the read in two and keeps each county's feature ids, used
again only while the geodatabase's content hash is unchanged. Session V06 (D-2.1, G83)
groups a county's rows with one DuckDB GROUP BY PARCEL_ID before any chunking, then
reads and merges the shapes in chunks of whole parcels, so a parcel is never split. b2p
data fetch parcels-fgio runs it. Session V25 (row 18, A1-4: the fetch is fully
automatic): without B2P_FGIO_GDB the parcels come from the parcels-fgio-rest layer (the
same FGIO layer paged over REST, fetched first for any county it lacks), turned into
one row per parcel id by the same merge.
"""

import datetime as dt
import hashlib
import json
import os
import sys
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any

import numpy as np
import pyarrow as pa  # type: ignore[import-untyped]
import pyarrow.compute as pc  # type: ignore[import-untyped]
import pyarrow.parquet as pq  # type: ignore[import-untyped]
import pyogrio  # type: ignore[import-untyped]
import pyogrio.raw  # type: ignore[import-untyped]
import pyproj
import shapely  # type: ignore[import-untyped]
from b2p import io as b2p_io
from b2p import store, transient
from b2p.download import ManualStepsNeeded, data_dir, safe_child, snapshot_of
from b2p.fingerprint import FingerprintApart, file_stats, folder_files
from b2p.manifests import Snapshot

DEFAULT_LAYER = "CADASTRAL_DOR"
SOURCE_URL = (
    "https://geodata.floridagio.gov/datasets/FGIO::florida-statewide-parcels/about"
)
LONLAT = "EPSG:4269"
ALL_COUNTIES = range(11, 78)  # DOR county numbers
SOURCE_COLUMNS = ["CO_NO", "PARCEL_ID"]
NUMBER_TYPES = {"OFTInteger", "OFTInteger64", "OFTReal"}
GEOMETRY_TYPES = {3: "Polygon", 6: "MultiPolygon", 7: "GeometryCollection"}
# Shapely releases the GIL inside GEOS, so the shape work of one county is split into
# this many slices run on threads; each result is the one a single call gives.
THREADS = min(8, os.cpu_count() or 1)
# The CO_NO pass reads every row of the 11 GB table (14.7 s for Alachua, 2026-10-09).
# Its feature ids are kept in data/tmp under this name and used again only when a
# SHA-256 of every file of the geodatabase (3.5 s, run in a process of its own beside
# the reads) equals the one they were found under; bump CACHE_VERSION when the kept
# ids would mean something else.
CACHE_NAME = "parcels-fgio-fids.npz"
CACHE_VERSION = 3  # 2: the file holds a SHA-256 of its own content; 3: and co_0
# CO_NO 0 rows carry no county (blank PARCEL_ID, D-2.1): the CO_NO pass counts them so
# every county file records how many statewide rows were excluded; none is written.
NO_COUNTY = 0
COUNTS_KEY = b"b2p_counts"
STEPS = f"""parcel polygons come from a File Geodatabase that you download by hand.
  1. Open {SOURCE_URL}
     and download the statewide parcels as a File Geodatabase.
  2. Unzip it into the repo's gitignored data folder as data/Parcels.gdb.
  3. Set B2P_FGIO_GDB to that .gdb folder, and B2P_FGIO_LAYER to the layer name
     if it is not {DEFAULT_LAYER}.
  4. Run b2p data fetch parcels-fgio again."""


def _source() -> tuple[Path, str]:
    """Return the geodatabase path and layer name from the environment."""
    raw = os.environ.get("B2P_FGIO_GDB", "").strip()
    if not raw:
        raise ManualStepsNeeded("B2P_FGIO_GDB is not set; " + STEPS)
    path = Path(raw).expanduser()
    if not path.exists():
        raise ManualStepsNeeded(
            f"B2P_FGIO_GDB is {path}, which does not exist; {STEPS}"
        )
    layer = os.environ.get("B2P_FGIO_LAYER", "").strip() or DEFAULT_LAYER
    found = [str(row[0]) for row in pyogrio.list_layers(path)]
    if layer not in found:
        held = ", ".join(found) or "no layers"
        raise ValueError(f"no layer {layer} in {path}; it holds {held}")
    return path, layer


def _projection(path: Path, layer: str) -> pyproj.CRS:
    """Check the layer's fields and geometry and return its projected CRS."""
    meta, _ = pyogrio.read_arrow(
        path, layer=layer, columns=SOURCE_COLUMNS, max_features=1
    )
    types = dict(zip(meta["fields"], meta["ogr_types"], strict=True))
    if types.get("PARCEL_ID") != "OFTString":
        raise ValueError(
            f"PARCEL_ID in {layer} is {types.get('PARCEL_ID', 'missing')}, not text; "
            "a numeric parcel id loses its leading zeros"
        )
    if types.get("CO_NO") not in NUMBER_TYPES:
        raise ValueError(f"CO_NO in {layer} is {types.get('CO_NO', 'missing')}")
    if "Polygon" not in str(meta["geometry_type"]):
        raise ValueError(f"{layer} holds {meta['geometry_type']}, not polygons")
    if meta["crs"] is None:
        raise ValueError(f"{layer} has no coordinate reference system")
    crs = pyproj.CRS.from_user_input(meta["crs"])
    if not crs.is_projected:
        raise ValueError(
            f"{layer} uses the geographic or unprojected CRS {crs.name}; "
            "lot areas need a projected CRS"
        )
    return crs


def _counties(counties: list[int] | None) -> list[int]:
    numbers = list(ALL_COUNTIES) if counties is None else sorted(set(counties))
    for n in numbers:
        if type(n) is not int or n not in ALL_COUNTIES:
            raise ValueError(f"DOR county numbers run from 11 to 77, not {n!r}")
    return numbers


def _type_ids(shapes: np.ndarray) -> set[int]:
    return {
        int(i)
        for i in np.unique(shapely.get_type_id(shapes[~shapely.is_missing(shapes)]))
    }


def _geo_metadata(crs: pyproj.CRS, present: set[int]) -> bytes:
    """Return GeoParquet 1.1 metadata naming the native CRS of the geometry column."""
    column = {
        "encoding": "WKB",
        "geometry_types": [GEOMETRY_TYPES.get(i, "Unknown") for i in sorted(present)],
        "crs": crs.to_json_dict(),
    }
    geo = {
        "version": "1.1.0",
        "primary_column": "geometry",
        "columns": {"geometry": column},
    }
    return json.dumps(geo).encode("utf-8")


def _groups(ids: pa.Array | pa.ChunkedArray) -> tuple[np.ndarray, np.ndarray]:
    """Return the source rows ordered parcel by parcel, and each parcel's row count.

    One DuckDB GROUP BY PARCEL_ID over the whole county (ids only, no shapes), before
    any chunking (D-2.1, G83). Parcels come in order of first appearance and rows in
    file order within a parcel; a row without a parcel id stays alone.
    """
    rows = pa.table(
        {"parcel_id": ids, "i": pa.array(np.arange(len(ids), dtype=np.int64))}
    )
    con = store.open_duckdb()
    try:
        con.register("source_rows", rows)
        grouped = con.sql(
            "SELECT list(i ORDER BY i) AS members FROM source_rows "
            "GROUP BY parcel_id, CASE WHEN parcel_id IS NULL THEN i END "
            "ORDER BY min(i)"
        ).to_arrow_table()
    finally:
        con.close()
    members = grouped["members"].combine_chunks()
    order = members.flatten().to_numpy(zero_copy_only=False).astype(np.int64)
    return order, pc.list_value_length(members).to_numpy().astype(np.int64)


def _merge(
    shapes: np.ndarray, fixed: np.ndarray, counts: np.ndarray
) -> tuple[np.ndarray, np.ndarray]:
    """Return each parcel's stored and repaired shape; rows come parcel by parcel.

    A one-row parcel keeps its source shape. A parcel of several rows gets the union
    of its repaired pieces for both, so a stacked copy adds no area.
    """
    starts = np.concatenate(([0], np.cumsum(counts)[:-1])).astype(np.int64)
    stored, repaired = shapes[starts], fixed[starts]
    groups = np.flatnonzero(counts > 1)

    def unions(part: np.ndarray) -> list[Any]:
        out = []
        for g in part:
            union = shapely.union_all(fixed[starts[g] : starts[g] + counts[g]])
            if shapely.get_type_id(union) == 3:  # keep polygons as MultiPolygon
                union = shapely.multipolygons([union])
            out.append(union)
        return out

    merged = _threaded(lambda part: np.array(unions(part), dtype=object), groups)
    stored[groups] = repaired[groups] = merged
    return stored, repaired


def _threaded(func: Callable[..., Any], *arrays: np.ndarray) -> np.ndarray:
    """Return func(*arrays) for an elementwise func, run on THREADS slices at once."""
    n = len(arrays[0])
    if n < 2 * THREADS:
        return np.asarray(func(*arrays))
    cuts = np.linspace(0, n, THREADS + 1).astype(np.int64)
    parts = [[a[i:j] for a in arrays] for i, j in zip(cuts[:-1], cuts[1:], strict=True)]
    with ThreadPoolExecutor(max_workers=THREADS) as pool:
        return np.concatenate(list(pool.map(lambda p: np.asarray(func(*p)), parts)))


def _county_rows(path: Path, layer: str, numbers: list[int]) -> dict[int, np.ndarray]:
    """Return the feature ids of each county's rows, in file order, from one pass.

    The layer has no CO_NO index, so any CO_NO filter reads every row. This pass reads
    CO_NO alone (no geometry) under the same OGR filter, which took 23 s instead of
    38 s for the whole 10,834,415-row file (2026-10-09), and serves every county.
    """
    where = f"CO_NO IN ({', '.join(str(n) for n in numbers)})"
    _, fids, _, fields = pyogrio.raw.read(
        path,
        layer=layer,
        columns=["CO_NO"],
        read_geometry=False,
        where=where,
        return_fids=True,
    )
    return {n: fids[fields[0] == n] for n in numbers}


class NotTheCounty(ValueError):
    """Feature ids read rows of another county: kept ids that no longer fit the file."""


def _read_ids(path: Path, layer: str, fids: np.ndarray, co_no: int) -> pa.Array:
    """Return PARCEL_ID of the given features (no shapes), in the given order; raise
    NotTheCounty when one of them is not a row of county co_no."""
    meta, _, _, fields = pyogrio.raw.read(
        path, layer=layer, columns=SOURCE_COLUMNS, fids=fids, read_geometry=False
    )
    names = list(meta["fields"])
    found = fields[names.index("CO_NO")]
    if len(found) != len(fids) or np.any(found != co_no):
        raise NotTheCounty(f"feature ids for CO_NO {co_no} read other rows")
    return pa.array(fields[names.index("PARCEL_ID")], pa.string())


def _read_shapes(path: Path, layer: str, fids: np.ndarray, co_no: int) -> np.ndarray:
    """Return the WKB shapes of the given features, in the given order (one chunk).

    Reading by id jumps to each row (0.6 s for Alachua's 117,543); the WKB spelling
    may differ from a filtered read's, the shapes it decodes to do not.
    """
    if len(fids) == 0:
        return np.empty(0, dtype=object)
    _, _, geometry, fields = pyogrio.raw.read(
        path, layer=layer, columns=["CO_NO"], fids=fids
    )
    if len(geometry) != len(fids) or np.any(fields[0] != co_no):
        raise NotTheCounty(f"feature ids for CO_NO {co_no} read other rows")
    return np.asarray(geometry, dtype=object)


def _read(path: Path, layer: str, fids: np.ndarray, co_no: int) -> pa.Table:
    """Return PARCEL_ID and WKB geometry of the given features, in the given order."""
    return pa.table(
        {
            "PARCEL_ID": _read_ids(path, layer, fids, co_no),
            "geometry": pa.array(_read_shapes(path, layer, fids, co_no), pa.binary()),
        }
    )


def _read_wkb(wkb: np.ndarray) -> np.ndarray:
    """The shapes of wkb. 2026-12-21: a statewide parcel map (Holmes) held a ring that
    is not closed, which GEOS refuses to read; such a part is read with GEOS's own
    structural fix (the ring closed), then repaired with make_valid like any other
    invalid shape. A part read without error is read exactly as before."""
    try:
        return np.asarray(shapely.from_wkb(wkb))
    except shapely.errors.GEOSException:
        return np.asarray(shapely.from_wkb(wkb, on_invalid="fix"))


def _chunk(wkb: np.ndarray, counts: np.ndarray, crs: pyproj.CRS) -> dict[str, Any]:
    """Merge one chunk of whole parcels (rows parcel by parcel) into its columns.

    Invalid shapes are repaired with make_valid for the area, the point and any union;
    a one-row parcel stores its source shape without Z and M. The point is the
    centroid of the merged (unioned) shape when it lies inside, else that shape's
    point on surface, never a point of one part (D-2.1). D-2.1 clarification (team
    lead 2026-11-07): this rule is kept; the design text's plain point on surface
    would move every parcel point.
    """
    shapes = _threaded(lambda w: shapely.force_2d(_read_wkb(w)), wkb)
    shapes[shapely.is_missing(shapes) | shapely.is_empty(shapes)] = None
    fixed = shapes.copy()
    bad = ~shapely.is_missing(shapes) & ~_threaded(shapely.is_valid, shapes)
    fixed[bad] = _threaded(shapely.make_valid, shapes[bad])
    shapes, fixed = _merge(shapes, fixed, counts)
    none = shapely.is_missing(shapes) | shapely.is_empty(shapes)
    shapes[none], fixed[none] = None, None
    metre = crs.axis_info[0].unit_conversion_factor
    area = _threaded(shapely.area, fixed) * metre**2
    points = _threaded(shapely.centroid, fixed)
    outside = ~none & ~_threaded(shapely.within, points, fixed)
    points[outside] = _threaded(shapely.point_on_surface, fixed[outside])
    lost = none | shapely.is_empty(points)  # a shape that repairs to nothing
    lon, lat = np.full(len(shapes), np.nan), np.full(len(shapes), np.nan)
    to_lonlat = pyproj.Transformer.from_crs(crs, LONLAT, always_xy=True)
    x, y = shapely.get_x(points[~lost]), shapely.get_y(points[~lost])
    lon[~lost], lat[~lost] = to_lonlat.transform(x, y, errcheck=True)
    return {
        "area": np.asarray(area, np.float64),
        "lon": lon,
        "lat": lat,
        "none": none,
        "lost": lost,
        "wkb": np.asarray(_threaded(shapely.to_wkb, shapes), dtype=object),
        "types": _type_ids(shapes),
    }


def _convert(
    co_no: int,
    ids: pa.Array,
    shapes_of: Callable[[np.ndarray], np.ndarray],
    crs: pyproj.CRS,
    chunk: int | None = None,
    excluded: int = 0,
) -> pa.Table:
    """Return the output table of one county, one row per parcel id.

    ids holds every source row's PARCEL_ID; shapes_of(rows) returns the WKB of those
    source rows. The rows are grouped once (DuckDB GROUP BY PARCEL_ID) before any
    chunking, then shapes are read and merged chunk parcels at a time, so every row of
    a parcel lands in one chunk. The table is the same at every chunk size.
    """
    order, counts = _groups(ids)
    n = len(counts)
    step = n if chunk is None else int(chunk)
    if step < 1:
        raise ValueError(f"chunk must be at least 1 parcel, not {chunk!r}")
    starts = np.concatenate(([0], np.cumsum(counts))).astype(np.int64)
    pieces = []
    for a in range(0, n, step):
        b = min(a + step, n)
        rows = order[starts[a] : starts[b]]
        pieces.append(_chunk(shapes_of(rows), counts[a:b], crs))

    def joined(key: str, dtype: Any) -> np.ndarray:
        if not pieces:
            return np.empty(0, dtype=dtype)
        return np.concatenate([p[key] for p in pieces]).astype(dtype, copy=False)

    none, lost = joined("none", bool), joined("lost", bool)
    types = set().union(*(p["types"] for p in pieces))
    table = pa.table(
        {
            "co_no": pa.array(np.full(n, co_no, np.int16)),
            "parcel_id": ids.take(pa.array(order[starts[:-1]], pa.int64())),
            "lot_area_m2": pa.array(
                joined("area", np.float64), pa.float64(), mask=none
            ),
            "lon": pa.array(joined("lon", np.float64), pa.float64(), mask=lost),
            "lat": pa.array(joined("lat", np.float64), pa.float64(), mask=lost),
            "polygon_rows": pa.array(counts, pa.int32()),
            "geometry": pa.array(joined("wkb", object), pa.binary()),
        }
    )
    counted = {
        "source_rows": len(ids),
        "distinct_parcel_ids": n,
        "multipart_parcels": int((counts > 1).sum()),
        "no_geometry": int(none.sum()),
        "co_no_0_rows_excluded": int(excluded),
    }
    return table.replace_schema_metadata(
        {
            b"geo": _geo_metadata(crs, types),
            COUNTS_KEY: json.dumps(counted, sort_keys=True).encode("utf-8"),
        }
    )


def _parcels(
    co_no: int,
    raw: pa.Table,
    name: str,
    crs: pyproj.CRS,
    chunk: int | None = None,
    excluded: int = 0,
) -> pa.Table:
    """Turn one county's source rows (PARCEL_ID and WKB column name) into the output
    table, one row per parcel id; a parcel without any shape keeps its row with null
    area, point and geometry."""
    wkb = raw[name].to_numpy(zero_copy_only=False)
    ids = raw["PARCEL_ID"].cast(pa.string()).combine_chunks()
    return _convert(co_no, ids, lambda rows: wkb[rows], crs, chunk, excluded)


# Session V20 WP3b: b2p.fit_year turns the Map Data {y-1}F PIN polygons into the
# fit-year parcels-fgio table with this same rule (one row per id, area, point).
parcels_table = _parcels

Kept = tuple[str, list[Any], dict[int, np.ndarray]]


def _cache_file() -> Path:
    return safe_child(data_dir(), "tmp") / CACHE_NAME


def _digest(key: bytes, stats: bytes, arrays: dict[str, np.ndarray]) -> bytes:
    """SHA-256 over everything the kept file holds, in one fixed order."""
    sha = hashlib.sha256()
    for part in (key, stats, *(n.encode("ascii") for n in sorted(arrays))):
        sha.update(len(part).to_bytes(8, "little") + part)
    for name in sorted(arrays):
        data = np.ascontiguousarray(arrays[name], "<i8").tobytes()
        sha.update(len(data).to_bytes(8, "little") + data)
    return sha.digest()


def _load(cache: Path) -> Kept | None:
    """Return the kept content hash, file stats and ids by county, or None.

    The file is only a shortcut, so any file that cannot be read in full, or whose
    own SHA-256 does not match what it holds, gives None and the ids are found again.
    The digest matters: a zip member's CRC is only checked when it is read to its
    end, so a damaged .npy header that shrinks an array would otherwise load a
    shorter id list without an error.
    """
    try:
        with np.load(cache, allow_pickle=False) as kept:
            key = bytes(kept["key"])
            stats = bytes(kept["stats"])
            arrays = {n: kept[n] for n in kept.files if n.startswith("co_")}
            stored = bytes(kept["digest"])
        if stored != _digest(key, stats, arrays):
            return None
        rows = {}
        for name, fids in arrays.items():
            if fids.dtype != np.int64 or fids.ndim != 1:
                return None
            rows[int(name.removeprefix("co_"))] = fids
        return key.decode("ascii"), json.loads(stats.decode("utf-8")), rows
    except Exception:  # missing, empty, cut, damaged or not an .npz at all
        # np.load and zipfile raise many types here (EOFError on an empty file,
        # zlib.error, NotImplementedError, RuntimeError, TypeError, tokenize errors
        # on a damaged header), and none of them should stop the fetch
        return None


def _save(cache: Path, key: str, stats: list[Any], rows: dict[int, np.ndarray]) -> None:
    """Keep the ids under the content hash, replacing the kept file in one rename.

    The data is flushed to disk before the rename, so a crash leaves the old file
    or the new one, not an empty one.
    """
    cache.parent.mkdir(parents=True, exist_ok=True)
    part = cache.with_name(f"{cache.name}.{os.getpid()}.part")
    arrays = {f"co_{n}": np.asarray(f, np.int64) for n, f in sorted(rows.items())}
    key_bytes = key.encode("ascii")
    stats_bytes = json.dumps(stats).encode("utf-8")
    digest = _digest(key_bytes, stats_bytes, arrays)
    try:
        with transient.open_new(part, "wb") as file:
            np.savez(
                file,
                key=np.frombuffer(key_bytes, np.uint8),
                stats=np.frombuffer(stats_bytes, np.uint8),
                digest=np.frombuffer(digest, np.uint8),
                **arrays,
            )
        b2p_io.move_file(part, cache)
    finally:
        part.unlink(missing_ok=True)


def _write(
    out_dir: Path,
    path: Path,
    layer: str,
    crs: pyproj.CRS,
    rows: dict[int, np.ndarray],
    chunk: int | None = None,
) -> tuple[list[str], list[str]]:
    """Write each county's part; return the progress lines and the empty counties.

    rows may hold NO_COUNTY: those rows are only counted, never written.
    """
    lines, empty = [], []
    excluded = len(rows.get(NO_COUNTY, ()))
    for co_no, fids in rows.items():
        if co_no == NO_COUNTY:
            continue
        if len(fids) == 0:
            empty.append(str(co_no))
            continue
        ids = _read_ids(path, layer, fids, co_no)
        table = _convert(
            co_no,
            ids,
            lambda r, f=fids, c=co_no: _read_shapes(path, layer, f[r], c),
            crs,
            chunk,
            excluded,
        )
        part = out_dir / f"co_no={co_no:02d}" / "part.parquet"
        part.parent.mkdir()
        pq.write_table(table, part, compression="zstd")
        lines.append(
            f"parcels-fgio: CO_NO {co_no}, {table.num_rows:,} distinct parcel ids "
            f"from {len(fids):,} polygon rows"
        )
    lines.append(
        f"parcels-fgio: {excluded:,} CO_NO 0 rows (no county) excluded and counted"
    )
    return lines, empty


def _stats(files: list[Path]) -> list[list[Any]]:
    return [list(s) for s in file_stats(files)]


def _clear(out_dir: Path) -> None:
    for part in out_dir.glob("co_no=*/part.parquet"):
        part.unlink()
        part.parent.rmdir()


REST_LAYER = "parcels-fgio-rest"
REST_WKID = 6439  # the REST layer's outSR, the geodatabase's own projection


def _rest_part(co_no: int) -> Path | None:
    from b2p.datalock import layer_dir

    try:
        part = layer_dir(REST_LAYER, data_dir()) / f"co_no={co_no:02d}" / "part.parquet"
    except (OSError, ValueError, KeyError):
        return None
    return part if part.is_file() else None


def _rest_date(numbers: list[int]) -> dt.date:
    """The REST layer's lastEditDate for these counties, from its data.lock rows."""
    from b2p.datalock import lock_path, read_lock
    from b2p.store import COUNTY_FIPS

    want = {COUNTY_FIPS[n] for n in numbers}
    dates = [
        r.last_edit_date
        for r in read_lock(lock_path()).entries
        if r.source == REST_LAYER and r.county_fips in want and r.last_edit_date
    ]
    if not dates:
        raise ValueError(f"no {REST_LAYER} lock row for CO_NO {numbers}")
    return max(dates)


def _from_rest(out_dir: Path, numbers: list[int], chunk: int) -> Snapshot:
    """Write each county's part from the parcels-fgio-rest layer (A1-4, V25 row 18):
    its one row per FeatureServer polygon, in EPSG:6439, merged into one row per
    parcel id by _parcels, as the geodatabase path merges its rows. A county the
    REST layer lacks is fetched there first (b2p.registry.fetch_layer, its own
    data.lock row), so no step is manual."""
    missing = [n for n in numbers if _rest_part(n) is None]
    if missing:
        from b2p.registry import fetch_layer

        print(
            f"parcels-fgio: fetching {REST_LAYER} for CO_NO {missing}", file=sys.stderr
        )
        fetch_layer(REST_LAYER, missing)
    crs = pyproj.CRS.from_epsg(REST_WKID)
    empty = []
    for co_no in numbers:
        part = _rest_part(co_no)
        raw = (
            None
            if part is None
            else pq.read_table(part, columns=["parcel_id", "geometry"])
        )
        if raw is None or raw.num_rows == 0:
            empty.append(str(co_no))
            continue
        raw = raw.rename_columns(["PARCEL_ID", "geometry"])
        table = _parcels(co_no, raw, "geometry", crs, chunk)
        out = out_dir / f"co_no={co_no:02d}" / "part.parquet"
        out.parent.mkdir()
        pq.write_table(table, out, compression="zstd")
        print(
            f"parcels-fgio: CO_NO {co_no}, {table.num_rows:,} distinct parcel ids from "
            f"{raw.num_rows:,} {REST_LAYER} polygon rows",
            file=sys.stderr,
        )
    if len(empty) == len(numbers):
        raise ValueError(f"no parcels for any requested county in {REST_LAYER}")
    return snapshot_of(out_dir, _rest_date([n for n in numbers if str(n) not in empty]))


def fetch(
    out_dir: Path, counties: list[int] | None = None, chunk: int | None = None
) -> Snapshot:
    """Write out_dir/co_no=NN/part.parquet for each county; None means all 67.

    chunk is the number of parcels whose shapes are read and merged at once (default
    store.chunk_parcels(), D-2.5); the files are the same at every chunk size.

    While the geodatabase is hashed in a spawned process, kept ids are read (when the
    file stats match the kept ones) or the CO_NO pass runs; kept ids are used only
    when the hash matches, else the pass runs and its ids are kept. A hash process
    that dies (killed, out of memory, crashed, failed to start) counts as no hash:
    nothing is kept or reused, and the fetch goes on without it.
    Without B2P_FGIO_GDB the parcels come from the REST layer (_from_rest).
    """
    if not os.environ.get("B2P_FGIO_GDB", "").strip():
        step = store.chunk_parcels() if chunk is None else chunk
        return _from_rest(out_dir, _counties(counties), step)
    path, layer = _source()
    crs = _projection(path, layer)
    numbers = _counties(counties)
    wanted = [NO_COUNTY, *numbers]  # CO_NO 0 rows are counted in the same pass
    step = store.chunk_parcels() if chunk is None else chunk
    files = folder_files(path)
    stats = _stats(files)
    salt = (
        f"parcels-fgio fids {CACHE_VERSION}\0{layer}\0"
        f"GDAL {pyogrio.__gdal_version_string__}\0pyogrio {pyogrio.__version__}"
    )
    cache = _cache_file()
    kept = _load(cache)
    hoped = kept is not None and kept[1] == stats and set(wanted) <= kept[2].keys()
    rows: dict[int, np.ndarray] | None = None  # set when the CO_NO pass ran
    written: tuple[list[str], list[str]] | None = None
    # alone beside the reads the hash takes every thread; beside the CO_NO pass over
    # the same file one thread slows the pass least (fingerprint.py)
    with FingerprintApart(files, salt, THREADS if hoped else 1) as hashing:
        if kept is not None and hoped:
            try:
                written = _write(
                    out_dir, path, layer, crs, {n: kept[2][n] for n in wanted}, step
                )
            except NotTheCounty:
                _clear(out_dir)
        else:  # the pass and the writes both run while the hash does
            rows = _county_rows(path, layer, wanted)
            written = _write(out_dir, path, layer, crs, rows, step)
        try:
            key = hashing.result()
        except (OSError, ValueError):
            key = None  # the file changed while hashed; nothing is kept or reused
        if key is None:
            print(
                "parcels-fgio: no geodatabase hash, so no county rows are kept "
                "or reused",
                file=sys.stderr,
            )
    if rows is None:
        if kept is not None and written is not None and key == kept[0]:
            print(
                "parcels-fgio: geodatabase unchanged, county rows kept", file=sys.stderr
            )
        else:  # the kept ids did not fit the file after all
            _clear(out_dir)
            rows = _county_rows(path, layer, wanted)
            written = _write(out_dir, path, layer, crs, rows, step)
    if rows is not None and key is not None and _stats(files) == stats:
        same = kept is not None and kept[0] == key
        _save(cache, key, stats, (kept[2] if kept and same else {}) | rows)
    if folder_files(path) != files or _stats(files) != stats:
        raise ValueError(f"{path} changed while it was read; fetch it again")
    lines, empty = written
    for line in lines:
        print(line, file=sys.stderr)
    if empty:
        print(
            f"parcels-fgio: no parcels for CO_NO {', '.join(empty)} in layer {layer}; "
            "those counties stay missing",
            file=sys.stderr,
        )
    if len(empty) == len(numbers):
        raise ValueError(f"no parcels for any requested county in layer {layer}")
    modified = dt.date.fromtimestamp(path.stat().st_mtime)
    return snapshot_of(out_dir, modified)
