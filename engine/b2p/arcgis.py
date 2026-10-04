"""This module reads features from one ArcGIS REST layer, page by page, into memory.

It reads the layer page size and object id field, counts the matching features, pages
with resultOffset and resultRecordCount as GeoJSON, and refuses error bodies, short or
long reads and plain http. Session 03 made it for the map layer fetchers.
"""

import datetime as dt
import json
import re
import uuid
from pathlib import Path
from typing import Any
from urllib.parse import urlencode, urlsplit

import pyarrow as pa  # type: ignore[import-untyped]
import shapely.geometry  # type: ignore[import-untyped]

from b2p.download import download, safe_child

MAX_PAGE_BYTES = 100_000_000  # the data rule: no single download over 100 MB
_FIELD = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")
KEPT = "; the old data is kept"


def _check_layer_url(layer_url: str, allow_local_http: bool) -> None:
    """Refuse a layer URL with its own query or fragment, or http without the flag."""
    parts = urlsplit(layer_url)
    if parts.query or parts.fragment:
        raise ValueError(f"refusing {layer_url!r}: give the layer URL without a query")
    if parts.scheme.lower() != "https" and not allow_local_http:
        raise ValueError(f"refusing {layer_url!r}: an ArcGIS layer must use https")


def _get_json(
    url: str, params: dict[str, str], root: Path, allow_local_http: bool
) -> dict[str, Any]:
    """Download url?params into root/tmp, read it as JSON, delete it; refuse errors."""
    dest = safe_child(root, f"tmp/arcgis-{uuid.uuid4().hex}.json")
    got = download(
        f"{url}?{urlencode(params)}",
        dest,
        root=root,
        max_bytes=MAX_PAGE_BYTES,
        allow_local_http=allow_local_http,
        accept="application/json",
    )
    try:
        body = json.loads(got.path.read_bytes())
    except ValueError as exc:
        raise ValueError(f"{url} did not answer JSON (an HTML page?){KEPT}") from exc
    finally:
        got.path.unlink(missing_ok=True)
    if not isinstance(body, dict) or "error" in body:
        raise ValueError(f"{url} answered an ArcGIS error {body!r:.300}{KEPT}")
    return body


def _wkid(info: dict[str, Any]) -> int | None:
    extent = info.get("extent") or {}
    ref = info.get("sourceSpatialReference") or extent.get("spatialReference") or {}
    wkid = ref.get("latestWkid") or ref.get("wkid")
    return wkid if isinstance(wkid, int) else None


def layer_info(
    layer_url: str, *, root: Path, allow_local_http: bool = False
) -> dict[str, Any]:
    """Return name, maxRecordCount, fields, spatialReference, lastEditDate and more.

    lastEditDate is editingInfo.lastEditDate (epoch milliseconds) as a UTC date, or
    None when the layer does not state one. objectIdField falls back to the OID field.
    """
    _check_layer_url(layer_url, allow_local_http)
    body = _get_json(layer_url, {"f": "json"}, root, allow_local_http)
    fields = [f for f in body.get("fields") or [] if isinstance(f, dict)]
    oid = body.get("objectIdField") or next(
        (f["name"] for f in fields if f.get("type") == "esriFieldTypeOID"), None
    )
    edit = (body.get("editingInfo") or {}).get("lastEditDate")
    paging = (body.get("advancedQueryCapabilities") or {}).get("supportsPagination")
    return {
        "name": body.get("name"),
        "maxRecordCount": body.get("maxRecordCount"),
        "fields": [f.get("name") for f in fields],
        "spatialReference": _wkid(body),
        "lastEditDate": (
            dt.datetime.fromtimestamp(edit / 1000, dt.UTC).date()
            if isinstance(edit, int | float) and not isinstance(edit, bool)
            else None
        ),
        "objectIdField": oid,
        "supportsPagination": paging,
    }


def count(
    layer_url: str, where: str, *, root: Path, allow_local_http: bool = False
) -> int:
    """Return how many features match where, from a returnCountOnly query."""
    _check_layer_url(layer_url, allow_local_http)
    params = {"where": where, "returnCountOnly": "true", "f": "json"}
    body = _get_json(layer_url + "/query", params, root, allow_local_http)
    value = body.get("count")
    if not isinstance(value, int) or isinstance(value, bool) or value < 0:
        raise ValueError(f"{layer_url} gave no usable count: {value!r}; old data kept")
    return value


def _exceeded(body: dict[str, Any]) -> bool:
    nested = (body.get("properties") or {}).get("exceededTransferLimit")
    return bool(body.get("exceededTransferLimit") or nested)


def query_features(
    layer_url: str,
    where: str,
    out_fields: list[str],
    *,
    root: Path,
    out_sr: int = 4326,
    page_size: int | None = None,
    max_features: int = 200_000,
    allow_local_http: bool = False,
) -> list[dict[str, Any]]:
    """Return every feature matching where as GeoJSON-like dicts, ordered by object id.

    Pages hold page_size features (default: the layer maxRecordCount). It raises
    ValueError on an error body, a non-JSON answer, more than max_features, or when
    the pages hold a different number of features than the count query reported.
    """
    bad = [name for name in out_fields if not _FIELD.fullmatch(name)]
    if bad or not out_fields:
        raise ValueError(f"refusing field names {bad or out_fields!r}: plain only")
    info = layer_info(layer_url, root=root, allow_local_http=allow_local_http)
    oid, size = info["objectIdField"], page_size or info["maxRecordCount"]
    if not isinstance(oid, str) or not _FIELD.fullmatch(oid):
        raise ValueError(f"{layer_url} states no usable object id field: {oid!r}")
    if not isinstance(size, int) or isinstance(size, bool) or size <= 0:
        raise ValueError(f"{layer_url} states no usable page size: {size!r}")
    if info["supportsPagination"] is False:
        raise ValueError(f"{layer_url} does not support paging with resultOffset")
    total = count(layer_url, where, root=root, allow_local_http=allow_local_http)
    if total > max_features:
        raise ValueError(f"{total:,} features match, over max_features {max_features}")
    features: list[dict[str, Any]] = []
    body: dict[str, Any] = {}
    while len(features) < total:
        params = {
            "where": where,
            "outFields": ",".join(out_fields),
            "orderByFields": f"{oid} ASC",
            "resultOffset": str(len(features)),
            "resultRecordCount": str(size),
            "outSR": str(out_sr),
            "returnGeometry": "true",
            "f": "geojson",
        }
        body = _get_json(layer_url + "/query", params, root, allow_local_http)
        page = body.get("features")
        if not isinstance(page, list) or not all(isinstance(f, dict) for f in page):
            raise ValueError(f"{layer_url} answered a page without a features list")
        if not page:
            break
        features.extend(page)
    if len(features) != total:
        raise ValueError(
            f"{layer_url}: pages held {len(features):,} of {total:,}{KEPT}"
        )
    if total and _exceeded(body):
        raise ValueError(f"{layer_url}: exceededTransferLimit after {total:,}{KEPT}")
    return features


def features_to_table(features: list[dict[str, Any]], columns: list[str]) -> pa.Table:
    """Return a table of the given property columns plus geometry as WKB.

    A missing property is NULL; a feature without geometry gets a NULL geometry.
    Coordinates are kept as given (query_features asks for EPSG:4326 lon/lat).
    """
    if "geometry" in columns:
        raise ValueError("geometry is added by features_to_table; do not list it")
    props = [f.get("properties") or {} for f in features]
    data = {name: pa.array([p.get(name) for p in props]) for name in columns}
    shapes = [
        None if f.get("geometry") is None else shapely.geometry.shape(f["geometry"])
        for f in features
    ]
    wkb = [None if s is None else shapely.to_wkb(s) for s in shapes]
    data["geometry"] = pa.array(wkb, pa.binary())
    return pa.table(data)
