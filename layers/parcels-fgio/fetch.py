"""This script reads Florida parcel polygons from the FGIO statewide File Geodatabase.

It finds every requested county's rows in one pass over CO_NO, then reads each county
by feature id (PARCEL_ID and the shape), drops Z and M, merges rows that share a parcel
id into one parcel, computes the lot area in the file's projection and a lon, lat point
inside each parcel, and writes co_no=NN/part.parquet. Session 02 made it; the Session
03 performance pass split the read in two. b2p data fetch parcels-fgio runs it.
"""

import datetime as dt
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
from b2p.download import ManualStepsNeeded, snapshot_of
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
STEPS = f"""parcel polygons come from a File Geodatabase that you download by hand.
  1. Open {SOURCE_URL}
     and download the statewide parcels as a File Geodatabase.
  2. Unzip it outside the repo, for example to ~/Desktop/Parcels.gdb.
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


def _read(path: Path, layer: str, fids: np.ndarray) -> pa.Table:
    """Return PARCEL_ID and WKB geometry of the given features, in the given order.

    Reading by id jumps to each row (0.6 s for Alachua's 117,543); the WKB spelling
    may differ from a filtered read's, the shapes it decodes to do not.
    """
    meta, _, geometry, fields = pyogrio.raw.read(
        path, layer=layer, columns=SOURCE_COLUMNS, fids=fids
    )
    ids = fields[list(meta["fields"]).index("PARCEL_ID")]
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


def fetch(out_dir: Path, counties: list[int] | None = None) -> Snapshot:
    """Write out_dir/co_no=NN/part.parquet for each county; None means all 67."""
    path, layer = _source()
    crs = _projection(path, layer)
    empty, wrote = [], 0
    numbers = _counties(counties)
    for co_no, fids in _county_rows(path, layer, numbers).items():
        if len(fids) == 0:
            empty.append(str(co_no))
            continue
        raw = _read(path, layer, fids)
        table = _parcels(co_no, raw, "geometry", crs)
        part = out_dir / f"co_no={co_no:02d}" / "part.parquet"
        part.parent.mkdir()
        pq.write_table(table, part, compression="zstd")
        wrote += 1
        print(
            f"parcels-fgio: CO_NO {co_no}, {table.num_rows:,} parcels "
            f"from {raw.num_rows:,} polygon rows",
            file=sys.stderr,
        )
    if empty:
        print(
            f"parcels-fgio: no parcels for CO_NO {', '.join(empty)} in layer {layer}; "
            "those counties stay missing",
            file=sys.stderr,
        )
    if wrote == 0:
        raise ValueError(f"no parcels for any requested county in layer {layer}")
    modified = dt.date.fromtimestamp(path.stat().st_mtime)
    return snapshot_of(out_dir, modified)
