"""This script fetches transit stops from the BTS NTAD National Transit Map Stops layer.

It asks the ArcGIS layer for every stop in the box of each requested county plus 805 m
(an envelope query in EPSG:4326, paged with resultOffset), keeps the stop fields and the
point lon/lat and writes co_no=NN/part.parquet. Session V22 made it; b2p data fetch
transit-ntad runs it.
"""

import datetime as dt
import os
import sys
from pathlib import Path
from typing import Any

import pyarrow as pa  # type: ignore[import-untyped]
import pyarrow.parquet as pq  # type: ignore[import-untyped]
import shapely  # type: ignore[import-untyped]
from b2p.arcgis import KEPT, layer_info, query_features
from b2p.download import data_dir, is_loopback_url, snapshot_of
from b2p.fetch_scope import fetch_counties, statewide
from b2p.manifests import Snapshot
from b2p.walknet import county_reach

DEFAULT_LAYER = (
    "https://services.arcgis.com/xOi1kZaI0eWDREZv/arcgis/rest/services/"
    "NTAD_National_Transit_Map_Stops/FeatureServer/0"
)
BASE_ENV = "B2P_NTAD_BASE_URL"
# The layer fields read on 2026-11-08 (team lead Decisions row "V22 NTAD stops").
TEXT = [
    "ntd_id",
    "feed_id",
    "stop_id",
    "stop_name",
    "location_type",
    "parent_station",
    "stop_type",
    "stop_type_text",
]
FIELDS = [*TEXT, "stop_lat", "stop_lon", "download_date"]
# A chosen cap far above the 979 stops measured in the Alachua box on 2026-11-08.
MAX_STOPS = 50_000


class NoStops(ValueError):
    """The layer holds no stop in a county's box."""


SCHEMA = pa.schema(
    [
        ("objectid", pa.int64()),
        *[(name, pa.string()) for name in TEXT],
        ("stop_lat", pa.float64()),
        ("stop_lon", pa.float64()),
        ("download_date", pa.date32()),
        ("lon", pa.float64()),
        ("lat", pa.float64()),
        ("geometry", pa.binary()),
    ]
)


def _text(value: Any) -> str | None:
    return None if value is None else str(value)


def _number(value: Any) -> float | None:
    if isinstance(value, bool) or not isinstance(value, int | float | str):
        return None
    try:
        return float(value)
    except ValueError:
        return None


def _date(value: Any) -> dt.date | None:
    """Return an ArcGIS date (ms since 1970, UTC) or an ISO date text as a date."""
    if isinstance(value, int | float) and not isinstance(value, bool):
        return dt.datetime.fromtimestamp(value / 1000, dt.UTC).date()
    if isinstance(value, str) and value.strip():
        try:
            return dt.date.fromisoformat(value.strip()[:10])
        except ValueError:
            return None
    return None


def county_stops(layer: str, co_no: int, local: bool) -> pa.Table:
    """Return the stops in county co_no's box plus BUFFER_M, by object id."""
    box = county_reach(co_no, data_dir()).box_wgs84
    filters = {
        "geometry": ",".join(f"{v:.6f}" for v in box),
        "geometryType": "esriGeometryEnvelope",
        "inSR": "4326",
        "spatialRel": "esriSpatialRelIntersects",
    }
    feats = query_features(
        layer,
        "1=1",
        ["OBJECTID", *FIELDS],
        root=data_dir(),
        allow_local_http=local,
        max_features=MAX_STOPS,
        filters=filters,
    )
    if not feats:
        raise NoStops(f"no NTAD stops in the county {co_no} box {box}{KEPT}")
    rows: list[dict[str, Any]] = []
    for f in feats:
        props = f.get("properties") or {}
        point = shapely.from_wkb(f["geometry"]) if f.get("geometry") else None
        if point is None or point.geom_type != "Point":
            raise ValueError(f"NTAD stop {props.get('OBJECTID')} has no point{KEPT}")
        rows.append(
            {"objectid": int(props["OBJECTID"])}
            | {name: _text(props.get(name)) for name in TEXT}
            | {
                "stop_lat": _number(props.get("stop_lat")),
                "stop_lon": _number(props.get("stop_lon")),
                "download_date": _date(props.get("download_date")),
                "lon": float(point.x),
                "lat": float(point.y),
                "geometry": f["geometry"],
            }
        )
    return pa.Table.from_pylist(rows, schema=SCHEMA).sort_by("objectid")


def fetch(out_dir: Path, counties: list[int] | None = None) -> Snapshot:
    """Write out_dir/co_no=NN/part.parquet per requested county (Alachua when None;
    every county of the state pack when None on the statewide server, 2026-12-19).

    On the statewide server a county with no stop in its box gets no file and a note,
    so one rural county does not stop the layer (a file with no rows is refused by the
    registry); its lots then read "no transit-ntad data", which there means that no
    stop was found. Off the server a county without stops is refused, as before.

    The snapshot date is the layer's last edit date, else the latest stop
    download_date (the day BTS read the agency feed); with neither the fetch is
    refused."""
    layer = os.environ.get(BASE_ENV, "").strip() or DEFAULT_LAYER
    local = is_loopback_url(layer)
    info = layer_info(layer, root=data_dir(), allow_local_http=local)
    dates = []
    server = statewide()
    wanted = fetch_counties("transit-ntad", counties) if server else counties or [11]
    for co_no in sorted(set(wanted)):
        try:
            table = county_stops(layer, co_no, local)
        except NoStops as exc:
            if not server:
                raise
            print(f"transit-ntad county {co_no}: no file written ({exc})",
                  file=sys.stderr)  # fmt: skip
            continue
        part = out_dir / f"co_no={co_no:02d}" / "part.parquet"
        part.parent.mkdir(parents=True, exist_ok=True)
        pq.write_table(table, part)
        found = [d for d in table["download_date"].to_pylist() if d is not None]
        dates += found
    if not list(out_dir.rglob("part.parquet")):
        raise NoStops(f"no NTAD stops in any of the {len(set(wanted))} counties{KEPT}")
    date = info["lastEditDate"] or (max(dates) if dates else None)
    if date is None:
        raise ValueError(f"{layer} states no last edit date and no download_date{KEPT}")
    return snapshot_of(out_dir, date)
