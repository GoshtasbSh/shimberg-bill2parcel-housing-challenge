"""This script reads Florida parcel polygons from the FGIO statewide File Geodatabase.

It finds every requested county's rows in one pass over CO_NO, then reads each county
by feature id (PARCEL_ID and the shape), drops Z and M, merges rows that share a parcel
id into one parcel, computes the lot area in the file's projection and a lon, lat point
inside each parcel, and writes co_no=NN/part.parquet. Session 02 made it; the Session
03 performance pass split the read in two and keeps each county's feature ids, used
again only while the geodatabase's content hash is unchanged. b2p data fetch
parcels-fgio runs it.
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
from b2p import transient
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
CACHE_VERSION = 2  # 2: the file holds a SHA-256 of its own content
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


def _geo_metadata(crs: pyproj.CRS, shapes: np.ndarray) -> bytes:
    """Return GeoParquet 1.1 metadata naming the native CRS of the geometry column."""
    present = np.unique(shapely.get_type_id(shapes[~shapely.is_missing(shapes)]))
    column = {
        "encoding": "WKB",
        "geometry_types": [GEOMETRY_TYPES.get(int(i), "Unknown") for i in present],
        "crs": crs.to_json_dict(),
    }
    geo = {
        "version": "1.1.0",
        "primary_column": "geometry",
        "columns": {"geometry": column},
    }
    return json.dumps(geo).encode("utf-8")


def _groups(ids: pa.ChunkedArray) -> tuple[np.ndarray, np.ndarray]:
    """Return the source rows ordered parcel by parcel, and each parcel's row count.

    Parcels come in order of first appearance; a row without a parcel id stays alone.
    """
    rows = np.arange(len(ids))
    if ids.null_count:
        alone = pa.array([f"\0{i}" for i in rows])  # cannot equal a real id
        ids = pc.coalesce(ids, alone)
    table = pa.table({"parcel_id": ids, "i": rows})
    lists = table.group_by("parcel_id", use_threads=False).aggregate([("i", "list")])
    members = lists["i_list"].combine_chunks()
    return members.flatten().to_numpy(), pc.list_value_length(members).to_numpy()


def _merge(
    shapes: np.ndarray, fixed: np.ndarray, order: np.ndarray, counts: np.ndarray
) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Return each parcel's first source row, stored shape and repaired shape.

    A one-row parcel keeps its source shape. A parcel of several rows gets the union
    of its repaired pieces for both, so a stacked copy adds no area.
    """
    starts = np.concatenate(([0], np.cumsum(counts)[:-1])).astype(np.int64)
    first = order[starts]
    stored, repaired = shapes[first], fixed[first]
    groups = np.flatnonzero(counts > 1)

    def unions(part: np.ndarray) -> list[Any]:
        out = []
        for g in part:
            union = shapely.union_all(fixed[order[starts[g] : starts[g] + counts[g]]])
            if shapely.get_type_id(union) == 3:  # keep polygons as MultiPolygon
                union = shapely.multipolygons([union])
            out.append(union)
        return out

    merged = _threaded(lambda part: np.array(unions(part), dtype=object), groups)
    stored[groups] = repaired[groups] = merged
    return first, stored, repaired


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


def _read(path: Path, layer: str, fids: np.ndarray, co_no: int) -> pa.Table:
    """Return PARCEL_ID and WKB geometry of the given features, in the given order;
    raise NotTheCounty when one of them is not a row of county co_no.

    Reading by id jumps to each row (0.6 s for Alachua's 117,543); the WKB spelling
    may differ from a filtered read's, the shapes it decodes to do not.
    """
    meta, _, geometry, fields = pyogrio.raw.read(
        path, layer=layer, columns=SOURCE_COLUMNS, fids=fids
    )
    names = list(meta["fields"])
    if len(geometry) != len(fids) or np.any(fields[names.index("CO_NO")] != co_no):
        raise NotTheCounty(f"feature ids for CO_NO {co_no} read other rows")
    ids = fields[names.index("PARCEL_ID")]
    return pa.table(
        {
            "PARCEL_ID": pa.array(ids, pa.string()),
            "geometry": pa.array(geometry, pa.binary()),
        }
    )


def _parcels(co_no: int, raw: pa.Table, name: str, crs: pyproj.CRS) -> pa.Table:
    """Turn one county's source rows into the output table, one row per parcel id.

    Invalid shapes are repaired with make_valid for the area, the point and any union;
    a one-row parcel stores its source shape without Z and M. A parcel without any
    shape keeps its row with null area, point and geometry.
    """
    wkb = raw[name].to_numpy(zero_copy_only=False)
    shapes = _threaded(lambda w: shapely.force_2d(shapely.from_wkb(w)), wkb)
    shapes[shapely.is_missing(shapes) | shapely.is_empty(shapes)] = None
    fixed = shapes.copy()
    bad = ~shapely.is_missing(shapes) & ~_threaded(shapely.is_valid, shapes)
    fixed[bad] = _threaded(shapely.make_valid, shapes[bad])
    ids = raw["PARCEL_ID"].cast(pa.string())
    order, counts = _groups(ids)
    first, shapes, fixed = _merge(shapes, fixed, order, counts)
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
    table = pa.table(
        {
            "co_no": pa.array(np.full(len(shapes), co_no, np.int16)),
            "parcel_id": ids.take(first),
            "lot_area_m2": pa.array(area, pa.float64(), mask=none),
            "lon": pa.array(lon, pa.float64(), mask=lost),
            "lat": pa.array(lat, pa.float64(), mask=lost),
            "polygon_rows": pa.array(counts, pa.int32()),
            "geometry": pa.array(_threaded(shapely.to_wkb, shapes), pa.binary()),
        }
    )
    return table.replace_schema_metadata({b"geo": _geo_metadata(crs, shapes)})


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
            file.flush()
            os.fsync(file.fileno())
        os.replace(part, cache)
    finally:
        part.unlink(missing_ok=True)


def _write(
    out_dir: Path, path: Path, layer: str, crs: pyproj.CRS, rows: dict[int, np.ndarray]
) -> tuple[list[str], list[str]]:
    """Write each county's part; return the progress lines and the empty counties."""
    lines, empty = [], []
    for co_no, fids in rows.items():
        if len(fids) == 0:
            empty.append(str(co_no))
            continue
        raw = _read(path, layer, fids, co_no)
        table = _parcels(co_no, raw, "geometry", crs)
        part = out_dir / f"co_no={co_no:02d}" / "part.parquet"
        part.parent.mkdir()
        pq.write_table(table, part, compression="zstd")
        lines.append(
            f"parcels-fgio: CO_NO {co_no}, {table.num_rows:,} parcels "
            f"from {raw.num_rows:,} polygon rows"
        )
    return lines, empty


def _stats(files: list[Path]) -> list[list[Any]]:
    return [list(s) for s in file_stats(files)]


def _clear(out_dir: Path) -> None:
    for part in out_dir.glob("co_no=*/part.parquet"):
        part.unlink()
        part.parent.rmdir()


def fetch(out_dir: Path, counties: list[int] | None = None) -> Snapshot:
    """Write out_dir/co_no=NN/part.parquet for each county; None means all 67.

    While the geodatabase is hashed in a spawned process, kept ids are read (when the
    file stats match the kept ones) or the CO_NO pass runs; kept ids are used only
    when the hash matches, else the pass runs and its ids are kept. A hash process
    that dies (killed, out of memory, crashed, failed to start) counts as no hash:
    nothing is kept or reused, and the fetch goes on without it.
    """
    path, layer = _source()
    crs = _projection(path, layer)
    numbers = _counties(counties)
    files = folder_files(path)
    stats = _stats(files)
    salt = (
        f"parcels-fgio fids {CACHE_VERSION}\0{layer}\0"
        f"GDAL {pyogrio.__gdal_version_string__}\0pyogrio {pyogrio.__version__}"
    )
    cache = _cache_file()
    kept = _load(cache)
    hoped = kept is not None and kept[1] == stats and set(numbers) <= kept[2].keys()
    rows: dict[int, np.ndarray] | None = None  # set when the CO_NO pass ran
    written: tuple[list[str], list[str]] | None = None
    # alone beside the reads the hash takes every thread; beside the CO_NO pass over
    # the same file one thread slows the pass least (fingerprint.py)
    with FingerprintApart(files, salt, THREADS if hoped else 1) as hashing:
        if kept is not None and hoped:
            try:
                written = _write(
                    out_dir, path, layer, crs, {n: kept[2][n] for n in numbers}
                )
            except NotTheCounty:
                _clear(out_dir)
        else:  # the pass and the writes both run while the hash does
            rows = _county_rows(path, layer, numbers)
            written = _write(out_dir, path, layer, crs, rows)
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
            rows = _county_rows(path, layer, numbers)
            written = _write(out_dir, path, layer, crs, rows)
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
    if len(lines) == 0:
        raise ValueError(f"no parcels for any requested county in layer {layer}")
    modified = dt.date.fromtimestamp(path.stat().st_mtime)
    return snapshot_of(out_dir, modified)
