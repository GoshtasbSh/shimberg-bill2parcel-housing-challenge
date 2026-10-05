"""This module turns ArcGIS GeoJSON features into an Arrow table with WKB geometry.

It refuses a geometry shapely cannot build, an empty one, or one with a NaN or
infinite coordinate, naming the feature by its object id. Session 03 made it.
"""

from typing import Any

import numpy
import pyarrow as pa  # type: ignore[import-untyped]
import shapely  # type: ignore[import-untyped]
import shapely.errors  # type: ignore[import-untyped]
import shapely.geometry  # type: ignore[import-untyped]

KEPT = "; the old data is kept"


def features_to_table(features: list[dict[str, Any]], columns: list[str]) -> pa.Table:
    """Return the property columns plus geometry as WKB; anything missing is NULL.

    Coordinates are kept as given (query_features asks for EPSG:4326 lon/lat).
    """
    if "geometry" in columns:
        raise ValueError("geometry is added by features_to_table; do not list it")
    props = [f.get("properties") or {} for f in features]
    data = {}
    for name in columns:
        try:
            data[name] = pa.array([p.get(name) for p in props])
        except (pa.ArrowInvalid, pa.ArrowTypeError) as exc:
            raise ValueError(f"column {name} mixes value types: {exc}") from exc
    wkb = [_wkb(f.get("geometry"), p) for f, p in zip(features, props, strict=True)]
    data["geometry"] = pa.array(wkb, pa.binary())
    return pa.table(data)


def _wkb(geometry: Any, props: dict[str, Any]) -> bytes | None:
    """Return a GeoJSON geometry as WKB, None for none; ValueError when unusable.

    A geometry shapely cannot build, an empty one, or one with a NaN or infinite
    coordinate is refused, naming the feature by its object id.
    """
    if geometry is None:
        return None
    oid = next((props[k] for k in ("objectid", "OBJECTID") if k in props), None)
    try:
        shape = shapely.geometry.shape(geometry)
        bad = shape.is_empty or not bool(
            numpy.isfinite(shapely.get_coordinates(shape)).all()
        )
        if not bad:
            return bytes(shapely.to_wkb(shape))
    except (
        ValueError,
        TypeError,
        KeyError,
        AttributeError,
        IndexError,
        shapely.errors.ShapelyError,
    ) as exc:
        raise ValueError(f"objectid {oid}: unusable geometry ({exc}){KEPT}") from exc
    raise ValueError(f"objectid {oid}: empty or non-finite geometry{KEPT}")
