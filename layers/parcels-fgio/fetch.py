"""This script reads Florida parcel polygons from the FGIO statewide File Geodatabase.

It reads one county at a time (CO_NO and PARCEL_ID only), drops Z and M, computes the
lot area in the file's projection and a lon, lat point inside each parcel, and writes
co_no=NN/part.parquet. Session 02 made it; b2p data fetch parcels-fgio runs it.
"""

import datetime as dt
import json
import os
import sys
from pathlib import Path

import numpy as np
import pyarrow as pa  # type: ignore[import-untyped]
import pyarrow.parquet as pq  # type: ignore[import-untyped]
import pyogrio  # type: ignore[import-untyped]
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


def _parcels(co_no: int, raw: pa.Table, name: str, crs: pyproj.CRS) -> pa.Table:
    """Turn one county's source rows into the output table.

    Invalid shapes are repaired with make_valid only for the area and the point; the
    stored geometry is the source shape without Z and M. A missing or empty shape
    keeps its row with null area, point and geometry.
    """
    shapes = shapely.force_2d(
        shapely.from_wkb(raw[name].to_numpy(zero_copy_only=False))
    )
    none = shapely.is_missing(shapes) | shapely.is_empty(shapes)
    shapes[none] = None
    fixed = shapes.copy()
    bad = ~none & ~shapely.is_valid(shapes)
    fixed[bad] = shapely.make_valid(shapes[bad])
    metre = crs.axis_info[0].unit_conversion_factor
    area = shapely.area(fixed) * metre**2
    points = shapely.centroid(fixed)
    outside = ~none & ~shapely.within(points, fixed)
    points[outside] = shapely.point_on_surface(fixed[outside])
    lost = none | shapely.is_empty(points)  # a shape that repairs to nothing
    lon, lat = np.full(len(shapes), np.nan), np.full(len(shapes), np.nan)
    to_lonlat = pyproj.Transformer.from_crs(crs, LONLAT, always_xy=True)
    x, y = shapely.get_x(points[~lost]), shapely.get_y(points[~lost])
    lon[~lost], lat[~lost] = to_lonlat.transform(x, y, errcheck=True)
    table = pa.table(
        {
            "co_no": pa.array(np.full(len(shapes), co_no, np.int16)),
            "parcel_id": raw["PARCEL_ID"].cast(pa.string()),
            "lot_area_m2": pa.array(area, pa.float64(), mask=none),
            "lon": pa.array(lon, pa.float64(), mask=lost),
            "lat": pa.array(lat, pa.float64(), mask=lost),
            "geometry": pa.array(shapely.to_wkb(shapes), pa.binary()),
        }
    )
    return table.replace_schema_metadata({b"geo": _geo_metadata(crs, shapes)})


def fetch(out_dir: Path, counties: list[int] | None = None) -> Snapshot:
    """Write out_dir/co_no=NN/part.parquet for each county; None means all 67."""
    path, layer = _source()
    crs = _projection(path, layer)
    empty, wrote = [], 0
    for co_no in _counties(counties):
        meta, raw = pyogrio.read_arrow(
            path, layer=layer, columns=SOURCE_COLUMNS, where=f"CO_NO = {co_no:d}"
        )
        if raw.num_rows == 0:
            empty.append(str(co_no))
            continue
        table = _parcels(co_no, raw, meta["geometry_name"] or "wkb_geometry", crs)
        part = out_dir / f"co_no={co_no:02d}" / "part.parquet"
        part.parent.mkdir()
        pq.write_table(table, part, compression="zstd")
        wrote += 1
        print(
            f"parcels-fgio: CO_NO {co_no}, {table.num_rows:,} parcels", file=sys.stderr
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
