"""This module reads features from one ArcGIS REST layer, page by page, into memory,
as plain properties and WKB geometry ordered by object id. It refuses error bodies,
short, long or repeated pages and anything past its byte, token, shape and time caps,
and repairs invalid shapes in a child process under a time and memory cap. Session 03
made it for the flood, zoning and ACSC layers; Session V22 added the spatial filters
of the NTAD stops envelope query.
"""

import datetime as dt
import json
import math
import multiprocessing
import re
import time
import uuid
from multiprocessing.connection import Connection
from pathlib import Path
from typing import Any
from urllib.parse import urlencode, urlsplit

import numpy
import psutil  # type: ignore[import-untyped]
import pyarrow as pa  # type: ignore[import-untyped]
import shapely  # type: ignore[import-untyped]
import shapely.errors  # type: ignore[import-untyped]
import shapely.geometry  # type: ignore[import-untyped]

from b2p.download import (
    DeadlinePassed,
    DownloadError,
    TooLarge,
    download,
    safe_child,
)

MAX_PAGE_BYTES = 100_000_000  # the data rule: no single download over 100 MB
# Chosen caps, measured 2026-10-09: the 3,391 Alachua NFHL zones as GeoJSON are
# 77,926,171 bytes; the largest layer description (ZoningCountyWide) 184,479 bytes.
MAX_TOTAL_BYTES = 250_000_000  # all pages of one query together
MAX_INFO_BYTES = 2_000_000  # one layer description or count answer
# Parsed JSON costs up to about 24 times its bytes, so an answer's {, [, " and , bytes
# are counted before json.loads. Measured 2026-10-09: 500 NFHL zones hold at most
# 5,177,302; 10,000,000 empty values took at most 564 MB to parse.
MAX_JSON_TOKENS = 10_000_000
# Chosen caps, from the stored Alachua layers measured 2026-10-09: at most 760 rings and
# 187,070 points in one shape (flood-nfhl), and 31,380,739 WKB bytes in one layer.
MAX_RINGS = 10_000  # rings or lines (lists of points) in one geometry
MAX_POINTS = 2_000_000  # points in one geometry
MAX_WKB_BYTES = 100_000_000  # the kept WKB of all pages of one query
MAX_SECONDS = 600.0  # one query, all pages (a builder limit, not a measured time)
# Chosen repair caps, measured 2026-10-09: repairing every invalid shape of the real
# Alachua layers took at most 1.08 s a layer and the child peaked at 227,082,240 bytes
# (all 3,391 flood-nfhl shapes), while one 1,001-vertex star ran past 9 min and 2.5 GB.
# Memory is polled every REPAIR_POLL seconds, so a child may pass it by that much.
REPAIR_SECONDS = 30.0
MAX_REPAIR_BYTES = 1_000_000_000
REPAIR_POLL = 0.05
# shrink_pages (query_features): retries of a page that can still be halved, good pages
# before a halved page doubles again, and pages allowed past one feature a page
SHRINK_RETRIES = 1
SHRINK_HOLD = 4
SHRINK_SPARE_PAGES = 64
_PLAIN = (str, int, float, bool)
_FIELD = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")
KEPT = "; the old data is kept"
_UNBUILT = (ValueError, TypeError, KeyError, AttributeError, IndexError,
            shapely.errors.ShapelyError)  # fmt: skip


def _check_layer_url(layer_url: str, allow_local_http: bool) -> str:
    """Refuse a layer URL with a query, fragment or plain http; drop a trailing /."""
    parts = urlsplit(layer_url)
    if parts.query or parts.fragment:
        raise ValueError(f"refusing {layer_url!r}: give the layer URL without a query")
    if parts.scheme.lower() != "https" and not allow_local_http:
        raise ValueError(f"refusing {layer_url!r}: an ArcGIS layer must use https")
    return layer_url.rstrip("/")


def _get_json(
    url: str,
    params: dict[str, str],
    root: Path,
    allow_local_http: bool,
    max_bytes: int = MAX_INFO_BYTES,
    deadline: float | None = None,
    retries: int | None = None,
) -> tuple[dict[str, Any], int]:
    """Return url?params as JSON and its byte count, downloaded into root/tmp and
    deleted (part file too on failure); refuse errors and MAX_JSON_TOKENS tokens."""
    dest = safe_child(root, f"tmp/arcgis-{uuid.uuid4().hex}.json")
    try:
        got = download(f"{url}?{urlencode(params)}", dest, root=root,
                       max_bytes=max_bytes, allow_local_http=allow_local_http,
                       accept="application/json", deadline=deadline,
                       retries=retries)  # fmt: skip
    except BaseException:
        dest.unlink(missing_ok=True)
        dest.with_suffix(dest.suffix + ".part").unlink(missing_ok=True)
        raise
    try:
        data = got.path.read_bytes()
    finally:
        got.path.unlink(missing_ok=True)
    tokens = sum(data.count(c) for c in (b"{", b"[", b'"', b","))
    if tokens > MAX_JSON_TOKENS:
        raise ValueError(
            f"{url} answered {tokens:,} JSON tokens, over the {MAX_JSON_TOKENS:,} "
            f"cap{KEPT}"
        )
    try:
        body = json.loads(data)
    except (ValueError, RecursionError) as exc:
        raise ValueError(f"{url} did not answer JSON (an HTML page?){KEPT}") from exc
    if not isinstance(body, dict) or "error" in body:
        raise ValueError(f"{url} answered an ArcGIS error {body!r:.300}{KEPT}")
    return body, got.bytes


def _part(body: dict[str, Any], key: str, kind: type) -> Any:
    """Return body[key], or an empty kind when it is missing or null; refuse a value
    of another JSON type."""
    value = body.get(key)
    if value is None:
        return kind()
    if not isinstance(value, kind):
        raise ValueError(f"layer description: {key} is not a {kind.__name__}{KEPT}")
    return value


def _wkid(info: dict[str, Any]) -> int | None:
    ref = _part(info, "sourceSpatialReference", dict) or _part(
        _part(info, "extent", dict), "spatialReference", dict
    )
    wkid = ref.get("latestWkid") or ref.get("wkid")
    return wkid if isinstance(wkid, int) else None


def _edit_date(edit: Any) -> dt.date | None:
    """Return an ArcGIS lastEditDate (ms since 1970, UTC) as a date, else None."""
    if not isinstance(edit, int | float) or isinstance(edit, bool):
        return None
    try:
        return dt.datetime.fromtimestamp(edit / 1000, dt.UTC).date()
    except (OverflowError, OSError, ValueError):  # a year past 9999 or before 1
        return None


def layer_info(
    layer_url: str,
    *,
    root: Path,
    allow_local_http: bool = False,
    deadline: float | None = None,
) -> dict[str, Any]:
    """Return name, maxRecordCount, fields, wkid, objectIdField, lastEditDate (UTC),
    supportsPagination and domains (field name to its domain, for fields with one)."""
    layer_url = _check_layer_url(layer_url, allow_local_http)
    body = _get_json(
        layer_url, {"f": "json"}, root, allow_local_http, deadline=deadline
    )[0]
    fields = [f for f in _part(body, "fields", list) if isinstance(f, dict)]
    oid = body.get("objectIdField") or next(
        (f["name"] for f in fields if f.get("type") == "esriFieldTypeOID"), None
    )
    edit = _part(body, "editingInfo", dict).get("lastEditDate")
    paging = _part(body, "advancedQueryCapabilities", dict).get("supportsPagination")
    return {
        "name": body.get("name"),
        "maxRecordCount": body.get("maxRecordCount"),
        "fields": [f.get("name") for f in fields],
        "spatialReference": _wkid(body),
        "lastEditDate": _edit_date(edit),
        "objectIdField": oid,
        "supportsPagination": paging,
        "domains": {
            f["name"]: f["domain"]
            for f in fields
            if isinstance(f.get("name"), str) and isinstance(f.get("domain"), dict)
        },
    }


# Session V22: the spatial filter keys a query may add; any other key is refused, so a
# filter cannot replace where, paging, outSR or the answer format.
_FILTER_KEYS = frozenset({"geometry", "geometryType", "inSR", "spatialRel"})


def _filters(filters: dict[str, str] | None) -> dict[str, str]:
    """Return filters checked against _FILTER_KEYS (plain strings only)."""
    found = dict(filters or {})
    bad = sorted(set(found) - _FILTER_KEYS)
    if bad or not all(isinstance(v, str) for v in found.values()):
        raise ValueError(f"refusing query filters {bad or found!r}: spatial keys only")
    return found


def count(
    layer_url: str,
    where: str,
    *,
    root: Path,
    allow_local_http: bool = False,
    deadline: float | None = None,
    filters: dict[str, str] | None = None,
) -> int:
    """Return how many features match where (and filters, the spatial filter
    parameters query_features takes), from a returnCountOnly query."""
    layer_url = _check_layer_url(layer_url, allow_local_http)
    params = {**_filters(filters), "where": where}
    params |= {"returnCountOnly": "true", "f": "json"}
    url = layer_url + "/query"
    body = _get_json(url, params, root, allow_local_http, deadline=deadline)[0]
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
    max_seconds: float = MAX_SECONDS,
    max_total_bytes: int = MAX_TOTAL_BYTES,
    repair_method: str = "linework",
    geometry: bool = True,
    filters: dict[str, str] | None = None,
    max_wkb_bytes: int | None = None,
    repair_seconds: float | None = None,
    max_repair_bytes: int | None = None,
    shrink_pages: bool = False,
) -> list[dict[str, Any]]:
    """Return every feature matching where as dicts of properties and WKB geometry
    (None for none), ordered by object id, in pages of page_size (default the layer
    maxRecordCount). A count of 0 returns []; the caller must refuse an empty layer.
    geometry=False asks for none (returnGeometry=false), for a caller that reads only
    properties; a geometry sent anyway is checked and repaired as usual.

    ValueError is raised on an error or non-JSON answer, over max_features, unless the
    pages hold exactly count distinct ids, on a property not asked for or not plain,
    past max_seconds or max_total_bytes, after ceil(count / page size) + 2 pages, on a
    page too long or short (without exceededTransferLimit), and past the shape caps.
    Invalid shapes come back repaired by make_valid with repair_method (_repair).
    filters adds spatial filter parameters (geometry, geometryType, inSR, spatialRel;
    Session V22, the NTAD stops envelope) to the count and every page.
    max_wkb_bytes, repair_seconds and max_repair_bytes are the module caps when None; a
    layer raises them only on the statewide server (2026-12-19, zoning-proxy).
    shrink_pages (the same date and layer): a page that fails or is refused is asked
    again with half as many features, down to 1, and the page grows back after
    SHRINK_HOLD good pages. Measured: 62 Orange County land-use polygons are about
    240 MB of GeoJSON and the host answers HTTP 500 for that page, 200 for its halves.
    """
    if not out_fields or not all(_FIELD.fullmatch(name) for name in out_fields):
        raise ValueError(f"refusing field names {out_fields!r}: plain only")
    layer_url = _check_layer_url(layer_url, allow_local_http)
    deadline, local = time.monotonic() + max_seconds, allow_local_http
    try:
        info = layer_info(
            layer_url, root=root, allow_local_http=local, deadline=deadline
        )
        oid, size = info["objectIdField"], page_size or info["maxRecordCount"]
        if not isinstance(oid, str) or not _FIELD.fullmatch(oid):
            raise ValueError(f"{layer_url} states no usable object id field: {oid!r}")
        if not isinstance(size, int) or isinstance(size, bool) or size <= 0:
            raise ValueError(f"{layer_url} states no usable page size: {size!r}")
        if info["supportsPagination"] is False:
            raise ValueError(f"{layer_url} does not support paging with resultOffset")
        total = count(
            layer_url,
            where,
            root=root,
            allow_local_http=local,
            deadline=deadline,
            filters=filters,
        )
        if total > max_features:
            raise ValueError(
                f"{total:,} features match, over max_features {max_features}"
            )
        limits = _Limits(
            layer_url, total, size, deadline, max_total_bytes, max_wkb_bytes
        )
        if shrink_pages:
            limits.max_pages = total + SHRINK_SPARE_PAGES
        ask, good = size, 0
        keep = [*dict.fromkeys([*out_fields, oid])]
        features: list[dict[str, Any]] = []
        body: dict[str, Any] = {}
        while len(features) < total:
            params = {
                **_filters(filters),
                "where": where,
                "outFields": ",".join(keep),
                "orderByFields": f"{oid} ASC",
                "resultOffset": str(len(features)),
                "resultRecordCount": str(ask),
                "outSR": str(out_sr),
                "returnGeometry": "true" if geometry else "false",
                "f": "geojson",
            }
            try:
                body = limits.page(
                    layer_url + "/query",
                    params,
                    root,
                    local,
                    SHRINK_RETRIES if shrink_pages and ask > 1 else None,
                )
            except DeadlinePassed:
                raise
            except (DownloadError, ValueError):
                if not shrink_pages or ask == 1:
                    raise
                ask, good = ask // 2, 0
                continue
            page = body.get("features")
            if not isinstance(page, list) or not all(isinstance(f, dict) for f in page):
                raise ValueError(f"{layer_url} answered a page without a features list")
            if not page:
                break
            limits.check_short(
                len(page), len(features) + len(page), _exceeded(body), ask
            )
            features.extend(limits.kept(_compact(layer_url, page, set(keep), oid)))
            good += 1
            if ask < size and good >= SHRINK_HOLD:
                ask, good = min(size, ask * 2), 0
    except DeadlinePassed as exc:
        raise ValueError(f"{layer_url}: over max_seconds {max_seconds}{KEPT}") from exc
    _check_complete(layer_url, features, body, oid, total)
    if repair_seconds is None:
        repair_seconds = REPAIR_SECONDS
    seconds = min(repair_seconds, deadline - time.monotonic())
    _repair(layer_url, features, repair_method, seconds, max_repair_bytes)
    return features


def _repair_all(wkbs: list[bytes | None], method: str) -> list[tuple[int, bytes]]:
    """Return (index, make_valid repair) per invalid WKB shape (in the child)."""
    extra = {"keep_collapsed": False} if method == "structure" else {}
    fixed = []
    for i, wkb in enumerate(wkbs):
        shape = None if wkb is None else shapely.from_wkb(wkb)
        if shape is not None and not shape.is_valid:
            repaired = shapely.make_valid(shape, method=method, **extra)
            fixed.append((i, bytes(shapely.to_wkb(repaired))))
    return fixed


def _repair_child(send: Connection, wkbs: list[bytes | None], method: str) -> None:
    """Send back ("ok", repairs) or ("error", the GEOS message) (the child process)."""
    try:
        send.send(("ok", _repair_all(wkbs, method)))
    except shapely.errors.ShapelyError as exc:
        send.send(("error", str(exc)))


def _over_limit(
    child: psutil.Process, end: float, seconds: float, max_bytes: int | None = None
) -> str | None:
    """Say how the repair child passed its memory cap or its time, else None."""
    try:
        used = int(child.memory_info().rss)
    except psutil.Error:  # it has just ended; its answer is in the pipe
        used = 0
    if max_bytes is None:
        max_bytes = MAX_REPAIR_BYTES
    if used > max_bytes:
        return f"used {used:,} bytes, over the {max_bytes:,} byte memory cap"
    if time.monotonic() >= end:
        return f"took over {max(seconds, 0):.0f} s"
    return None


def _repair(
    url: str,
    features: list[dict[str, Any]],
    method: str,
    seconds: float,
    max_bytes: int | None = None,
) -> None:
    """Replace each invalid geometry with its make_valid repair, tested and repaired in
    a child process killed after seconds or past MAX_REPAIR_BYTES; refuse the layer
    then, or when GEOS fails."""
    wkbs = [f["geometry"] for f in features]
    n = sum(wkb is not None for wkb in wkbs)
    if not n:
        return
    ctx = multiprocessing.get_context("spawn")
    recv, send = ctx.Pipe(duplex=False)
    child = ctx.Process(target=_repair_child, args=(send, wkbs, method), daemon=True)
    end = time.monotonic() + seconds
    child.start()
    send.close()  # so a child that dies leaves recv at end of file
    try:
        watched = psutil.Process(child.pid)
        while not recv.poll(max(min(REPAIR_POLL, end - time.monotonic()), 0)):
            if over := _over_limit(watched, end, seconds, max_bytes):
                raise ValueError(
                    f"{url}: checking and repairing {n:,} geometries {over}{KEPT}"
                )
        kind, value = recv.recv()
    except (EOFError, psutil.Error) as exc:
        raise ValueError(f"{url}: the repair process stopped{KEPT}") from exc
    finally:
        child.kill()
        child.join()
        recv.close()
    if kind == "error":
        raise ValueError(f"{url}: repairing a geometry failed ({value}){KEPT}")
    for i, wkb in value:
        features[i]["geometry"] = wkb


def _compact(
    url: str, page: list[dict[str, Any]], keep: set[str], oid: str
) -> list[dict[str, Any]]:
    """Return a page's features as plain properties and WKB, so the page can be freed;
    refuse a property not asked for or not a plain value."""
    out = []
    for feature in page:
        props = feature.get("properties") or {}
        if not isinstance(props, dict):
            raise ValueError(f"{url}: a feature's properties are not an object{KEPT}")
        extra = sorted(set(props) - keep)
        if extra:
            raise ValueError(f"{url}: properties it did not ask for: {extra[:5]}{KEPT}")
        bad = [
            k for k, v in props.items() if v is not None and not isinstance(v, _PLAIN)
        ]
        if bad:
            raise ValueError(f"{url}: property {bad[0]} is not a plain value{KEPT}")
        wkb = _wkb(feature.get("geometry"), props.get(oid))
        out.append({"type": "Feature", "properties": props, "geometry": wkb})
    return out


def _exceeded(body: dict[str, Any]) -> bool:
    """Return whether a page says exceededTransferLimit, at the top or in properties."""
    nested = (body.get("properties") or {}).get("exceededTransferLimit")
    return bool(body.get("exceededTransferLimit") or nested)


class _Limits:
    """The page count, time and byte limits of one query_features call."""

    def __init__(
        self,
        url: str,
        total: int,
        size: int,
        deadline: float,
        max_bytes: int,
        max_wkb: int | None = None,
    ) -> None:
        self.url, self.total, self.size = url, total, size
        self.max_wkb = MAX_WKB_BYTES if max_wkb is None else max_wkb
        self.max_pages, self.pages = math.ceil(total / size) + 2, 0
        self.deadline, self.max_bytes, self.used = deadline, max_bytes, 0
        self.wkb_bytes = 0

    def page(
        self,
        url: str,
        params: dict[str, str],
        root: Path,
        local: bool,
        retries: int | None = None,
    ) -> dict[str, Any]:
        """Return one page's JSON within the pages, bytes and time still left."""
        if self.pages >= self.max_pages:
            raise ValueError(
                f"{self.url}: {self.pages} pages read for {self.total:,} features at "
                f"{self.size} a page; refusing more{KEPT}"
            )
        if time.monotonic() >= self.deadline:
            raise DeadlinePassed(f"{self.url} did not finish before its deadline")
        self.pages += 1
        left = self.max_bytes - self.used
        over = f"{self.url}: pages pass the {self.max_bytes:,} byte budget{KEPT}"
        if left <= 0:
            raise ValueError(over)
        try:
            body, size = _get_json(
                url,
                params,
                root,
                local,
                min(MAX_PAGE_BYTES, left),
                self.deadline,
                retries,
            )
        except TooLarge as exc:
            if left >= MAX_PAGE_BYTES:
                raise
            raise ValueError(over) from exc
        self.used += size
        return body

    def kept(self, features: list[dict[str, Any]]) -> list[dict[str, Any]]:
        """Return features once their WKB is added to the total; refuse past the cap."""
        self.wkb_bytes += sum(len(f["geometry"] or b"") for f in features)
        if self.wkb_bytes > self.max_wkb:
            raise ValueError(
                f"{self.url}: shapes pass the {self.max_wkb:,} byte WKB budget{KEPT}"
            )
        return features

    def check_short(
        self, got: int, read: int, exceeded: bool, asked: int | None = None
    ) -> None:
        """Raise on a page longer than asked for or than the features left, or short
        before the end without exceededTransferLimit."""
        size = self.size if asked is None else asked
        if got > size or read > self.total:
            raise ValueError(
                f"{self.url}: a page held {got} features, more than the {size} "
                f"asked for or the {self.total:,} that match{KEPT}"
            )
        if got < size and read < self.total and not exceeded:
            raise ValueError(
                f"{self.url}: a page held {got} features, fewer than {size}, "
                f"at {read:,} of {self.total:,} without exceededTransferLimit{KEPT}"
            )


def _check_complete(
    url: str, features: list[dict[str, Any]], body: dict[str, Any], oid: str, total: int
) -> None:
    """Raise unless the pages hold total features with total distinct object ids."""
    if len(features) != total:
        raise ValueError(f"{url}: pages held {len(features):,} of {total:,}{KEPT}")
    if total and _exceeded(body):
        raise ValueError(f"{url}: exceededTransferLimit after {total:,}{KEPT}")
    ids = [(f.get("properties") or {}).get(oid) for f in features]
    if any(not isinstance(i, int) or isinstance(i, bool) for i in ids):
        raise ValueError(f"{url}: a feature has no integer {oid}{KEPT}")
    if len(set(ids)) != total:
        raise ValueError(f"{url}: {len(set(ids)):,} distinct {oid} of {total:,}{KEPT}")


def features_to_table(features: list[dict[str, Any]], columns: list[str]) -> pa.Table:
    """Return the property columns plus the WKB geometry query_features gives (EPSG:4326
    lon/lat); anything missing is NULL."""
    if "geometry" in columns:
        raise ValueError("geometry is added by features_to_table; do not list it")
    props = [f.get("properties") or {} for f in features]
    data = {}
    for name in columns:
        try:
            data[name] = pa.array([p.get(name) for p in props])
        except (pa.ArrowInvalid, pa.ArrowTypeError) as exc:
            raise ValueError(f"column {name} mixes value types: {exc}") from exc
    data["geometry"] = pa.array([f.get("geometry") for f in features], pa.binary())
    return pa.table(data)


def _wkb(geometry: Any, oid: Any) -> bytes | None:
    """Return a GeoJSON geometry as WKB, None for none; refuse one shapely cannot
    build, an empty one or one with a NaN or infinite coordinate."""
    if geometry is None:
        return None
    _check_size(geometry, oid)
    try:
        shape = shapely.geometry.shape(_ring_arrays(geometry))
        bad = shape.is_empty or not bool(
            numpy.isfinite(shapely.get_coordinates(shape)).all()
        )
        if not bad:
            return bytes(shapely.to_wkb(shape))
    except _UNBUILT as exc:
        raise ValueError(f"objectid {oid}: unusable geometry ({exc}){KEPT}") from exc
    raise ValueError(f"objectid {oid}: empty or non-finite geometry{KEPT}")


def _ring_arrays(geometry: dict[str, Any]) -> Any:
    """Return a Polygon or MultiPolygon with each ring of plain numbers as a float
    array, which shapely builds without its loop over every point (one NFHL zone holds
    187,070); any other geometry or ring is given back as it is, to the same checks."""
    kind, coords = geometry.get("type"), geometry.get("coordinates")
    if not isinstance(coords, list) or kind not in ("Polygon", "MultiPolygon"):
        return geometry
    if kind == "Polygon":
        return {"type": kind, "coordinates": [_ring_array(r) for r in coords]}
    polygons = [
        [_ring_array(r) for r in p] if isinstance(p, list) else p for p in coords
    ]
    return {"type": kind, "coordinates": polygons}


def _ring_array(ring: Any) -> Any:
    """Return a ring of 2 or 3 numbers a point as a float64 array, the values float()
    gives each number, else the ring unchanged (shapely then reads it point by point).
    """
    if not isinstance(ring, list) or not ring:
        return ring
    try:
        array = numpy.array(ring)
    except (ValueError, TypeError, OverflowError):  # ragged or odd: the slow path
        return ring
    if array.ndim != 2 or array.shape[1] not in (2, 3):
        return ring
    if array.dtype == numpy.float64:
        return array
    return array.astype(numpy.float64) if array.dtype == numpy.int64 else ring


def _check_size(geometry: Any, oid: Any) -> None:
    """Refuse a GeoJSON geometry of over MAX_RINGS rings or lines (lists of points) or
    MAX_POINTS points, counted without building it; shapely judges the rest."""
    rings = points = 0
    stack = [geometry]
    while stack:
        item = stack.pop()
        if isinstance(item, dict):
            stack.extend(item.get(k) for k in ("coordinates", "geometries"))
        elif isinstance(item, list) and item and not isinstance(item[0], list | dict):
            points += 1  # a point: a list of numbers
        elif isinstance(item, list):
            first = item[0] if item else None
            if isinstance(first, list) and first and not isinstance(first[0], list):
                rings += 1  # a list of points
            for child in item:  # a point is counted here, not pushed and popped
                if (
                    isinstance(child, list)
                    and child
                    and not isinstance(child[0], list | dict)
                ):
                    points += 1
                else:
                    stack.append(child)
    if rings > MAX_RINGS:
        raise ValueError(
            f"objectid {oid}: {rings:,} rings or lines, over the {MAX_RINGS:,}{KEPT}"
        )
    if points > MAX_POINTS:
        raise ValueError(
            f"objectid {oid}: {points:,} points, over the {MAX_POINTS:,}{KEPT}"
        )
