"""This script fetches the Florida Areas of Critical State Concern from FDEP Map Direct.

It reads every area polygon (5 when checked on 2026-10-04) from one ArcGIS layer,
repairs invalid rings, writes one statewide Parquet file and keeps no raw download.
Session 03 made it; b2p data fetch acsc-boundaries runs it.
"""

import datetime as dt
import os
from pathlib import Path
from typing import Any

import pyarrow as pa  # type: ignore[import-untyped]
import pyarrow.parquet as pq  # type: ignore[import-untyped]
import shapely  # type: ignore[import-untyped]
import shapely.geometry  # type: ignore[import-untyped]
from b2p.arcgis import query_features
from b2p.download import snapshot_of
from b2p.manifests import Snapshot
from b2p.registry import data_dir

DEFAULT_BASE = "https://ca.dep.state.fl.us"
LAYER_PATH = "/arcgis/rest/services/Map_Direct/Program_Support/MapServer/5"
OUT_FIELDS = ["NAME", "CNTYS", "FGDLAQDATE"]
MAX_AREAS = 100  # the layer held 5 areas on 2026-10-04; far more means a wrong layer
KEPT = "; the old data is kept"


def _polygon(feature: dict[str, Any], name: str) -> bytes:
    """Return the area's polygon as WKB, repaired when invalid; refuse anything else."""
    geometry = feature.get("geometry")
    shape = shapely.geometry.shape(geometry) if geometry else None
    if shape is not None and not shape.is_valid:
        shape = shapely.make_valid(shape, method="structure", keep_collapsed=False)
    kinds = ("Polygon", "MultiPolygon")
    if shape is None or shape.is_empty or shape.geom_type not in kinds:
        kind = shape.geom_type if shape is not None else "no geometry"
        raise ValueError(f"area {name!r} is not a polygon ({kind}){KEPT}")
    return bytes(shapely.to_wkb(shape))


def _acquired(props: list[dict[str, Any]]) -> dt.date:
    """Return the latest FGDLAQDATE (epoch milliseconds, UTC), else today's date."""
    stamps = [p.get("FGDLAQDATE") for p in props]
    ms = [s for s in stamps if isinstance(s, int) and not isinstance(s, bool)]
    if not ms:
        return dt.date.today()
    return dt.datetime.fromtimestamp(max(ms) / 1000, dt.UTC).date()


def fetch(out_dir: Path, counties: list[int] | None = None) -> Snapshot:
    """Write out_dir/acsc-boundaries.parquet; counties is ignored (always statewide)."""
    base = os.environ.get("B2P_ACSC_BASE_URL", "").strip() or DEFAULT_BASE
    features = query_features(
        base.rstrip("/") + LAYER_PATH,
        "1=1",
        OUT_FIELDS,
        root=data_dir(),
        max_features=MAX_AREAS,
        allow_local_http=base != DEFAULT_BASE,
    )
    if not features:
        raise ValueError(f"the FDEP layer answered no areas{KEPT}")
    rows = []
    for feature in features:
        props = feature.get("properties") or {}
        name = str(props.get("NAME") or "").strip()
        if not name:
            raise ValueError(f"an area has a blank name: {props!r:.200}{KEPT}")
        parts = str(props.get("CNTYS") or "").split(",")
        counties_text = ", ".join(p.strip() for p in parts if p.strip()) or None
        rows.append((name, counties_text, _polygon(feature, name)))
    rows.sort(key=lambda row: row[0])
    table = pa.table(
        {
            "name": pa.array([r[0] for r in rows], pa.string()),
            "counties": pa.array([r[1] for r in rows], pa.string()),
            "geometry": pa.array([r[2] for r in rows], pa.binary()),
        }
    )
    pq.write_table(table, out_dir / "acsc-boundaries.parquet")
    props = [f.get("properties") or {} for f in features]
    return snapshot_of(out_dir, _acquired(props))
