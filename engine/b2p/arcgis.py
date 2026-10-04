"""This module reads features from one ArcGIS REST layer, page by page, into memory.

It counts the matching features, pages them as GeoJSON ordered by object id, and refuses
error bodies, short, long or repeated reads and plain http. Session 03 made it.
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


def _check_layer_url(layer_url: str, allow_local_http: bool) -> str:
    """Refuse a layer URL with a query, fragment or plain http; drop a trailing /."""
    parts = urlsplit(layer_url)
    if parts.query or parts.fragment:
        raise ValueError(f"refusing {layer_url!r}: give the layer URL without a query")
    if parts.scheme.lower() != "https" and not allow_local_http:
        raise ValueError(f"refusing {layer_url!r}: an ArcGIS layer must use https")
    return layer_url.rstrip("/")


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
    except (ValueError, RecursionError) as exc:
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
    """Return name, maxRecordCount, fields, wkid, objectIdField, lastEditDate (UTC)."""
    layer_url = _check_layer_url(layer_url, allow_local_http)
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
    layer_url = _check_layer_url(layer_url, allow_local_http)
    params = {"where": where, "returnCountOnly": "true", "f": "json"}
    body = _get_json(layer_url + "/query", params, root, allow_local_http)
    value = body.get("count")
    if not isinstance(value, int) or isinstance(value, bool) or value < 0:
        raise ValueError(f"{layer_url} gave no usable count: {value!r}{KEPT}")
    return value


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
    ValueError on an error body, a non-JSON answer, over max_features, or unless the
    pages hold exactly count distinct object ids (a server ignoring resultOffset
    repeats ids). A count of 0 returns []; the caller must refuse an empty layer.
    """
    if not out_fields or not all(_FIELD.fullmatch(name) for name in out_fields):
        raise ValueError(f"refusing field names {out_fields!r}: plain only")
    layer_url = _check_layer_url(layer_url, allow_local_http)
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
            "outFields": ",".join(dict.fromkeys([*out_fields, oid])),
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
    _check_complete(layer_url, features, body, oid, total)
    return features


def _check_complete(
    url: str, features: list[dict[str, Any]], body: dict[str, Any], oid: str, total: int
) -> None:
    """Raise unless the pages hold total features with total distinct object ids."""
    if len(features) != total:
        raise ValueError(f"{url}: pages held {len(features):,} of {total:,}{KEPT}")
    nested = (body.get("properties") or {}).get("exceededTransferLimit")
    if total and (body.get("exceededTransferLimit") or nested):
        raise ValueError(f"{url}: exceededTransferLimit after {total:,}{KEPT}")
    ids = [(f.get("properties") or {}).get(oid) for f in features]
    if any(not isinstance(i, int) or isinstance(i, bool) for i in ids):
        raise ValueError(f"{url}: a feature has no integer {oid}{KEPT}")
    if len(set(ids)) != total:
        raise ValueError(f"{url}: {len(set(ids)):,} distinct {oid} of {total:,}{KEPT}")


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
    geoms = [f.get("geometry") for f in features]
    wkb = [
        None if g is None else shapely.to_wkb(shapely.geometry.shape(g)) for g in geoms
    ]
    data["geometry"] = pa.array(wkb, pa.binary())
    return pa.table(data)
