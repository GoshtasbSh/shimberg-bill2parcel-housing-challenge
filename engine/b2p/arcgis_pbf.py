"""This module fetches one ArcGIS feature layer query into one Parquet file, page by
page keyed on OBJECTID (never resultOffset), as f=pbf or quantized f=json, on one or
more parallel streams, with per-page byte, time and retry caps, shared rate-limit
holds and a checkpoint that lets a killed fetch resume. Session V11b made it
(06-DESIGN D-2.2).

The plan is fixed before any page: the matching OBJECTIDs (returnIdsOnly, checked
against returnCountOnly) are cut into pages of page_size, and page i asks for
`(where) AND OID > last id of page i-1 AND OID <= last id of page i` ordered by OID.
Each finished page is decoded and spooled as an Arrow stream named by its SHA-256 in
the checkpoint folder (written atomically); a spooled page is reused only while the
layer's ids and the query are unchanged and its bytes match its name. The pages are
then written in order, each as one Parquet row group, and the checkpoint is deleted.
Geometry is kept on the server's quantization grid (pbf always is), so f=pbf and
quantized f=json decode to the same integers and the same WKB.
"""

from __future__ import annotations

import datetime as dt
import hashlib
import json
import math
import random
import re
import shutil
import struct
import threading
import time
import urllib.error
import zlib
from collections.abc import Callable, Mapping, Sequence
from concurrent.futures import FIRST_EXCEPTION, ThreadPoolExecutor, wait
from dataclasses import dataclass, field
from email.utils import parsedate_to_datetime
from http.client import HTTPException
from pathlib import Path
from typing import Any, Literal
from urllib.parse import urlencode, urlsplit

import numpy as np
import pyarrow as pa  # type: ignore[import-untyped]
import pyarrow.parquet as pq  # type: ignore[import-untyped]
import pyproj
import shapely  # type: ignore[import-untyped]
import shapely.errors  # type: ignore[import-untyped]
from google.protobuf.message import DecodeError

from b2p import io as b2p_io
from b2p import transient
from b2p.arcgis import MAX_JSON_TOKENS, MAX_POINTS, MAX_RINGS
from b2p.esri_pbf import FeatureCollection_pb2 as _pb
from b2p.transport import (
    DeadlinePassed,
    DownloadError,
    Guard,
    TooLarge,
    check_url,
    open_url,
    redirect_policy,
    wire_budget,
)

Format = Literal["pbf", "json"]
FC: Any = _pb.FeatureCollectionPBuffer
# Chosen grid: 0.0001 m is the grid the FGIO CADASTRAL_DOR layer answers in EPSG:6439
# (its pbf transform scale with no quantizationParameters, read 2026-11-08), so asking
# for it loses nothing: pbf against unquantized JSON differed by 4.2e-9 m at most.
TOLERANCE = 0.0001
MAX_PAGE_BYTES = 100_000_000  # D-2.2 and the data rule: no page over 100 MB
PAGE_SECONDS = 120.0  # D-2.2: one page request
PAGE_RETRIES = 5  # D-2.2: retries after the first try of a page
# Chosen waits: backoff starts at 1 s and doubles to 60 s, with jitter of up to half;
# a Retry-After over 300 s is waited for 300 s (estimate of a sane AGOL hold).
BACKOFF_S = 1.0
MAX_BACKOFF_S = 60.0
MAX_RETRY_AFTER_S = 300.0
# Chosen disk need per planned row for the spool plus the Parquet file: 4 KiB, about
# 7.5 times the 545 bytes a row of the Alachua pbf spool (118,535 rows, 64,618,848
# bytes, measured 2026-11-08); the rest is room for the Parquet file (`estimate`).
DISK_BYTES_PER_ROW = 4096
DISK_FLOOR = 1_000_000_000  # bytes always left free (a chosen margin)
CHECKPOINT_VERSION = 1
_RETRY_CODES = frozenset({408, 429, 500, 502, 503, 504})
_RATE_CODES = frozenset({429, 503})
_FIELD = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")
_HEADERS = {"User-Agent": "bill2parcel-b2p", "Accept-Encoding": "gzip"}
_SPOOL = re.compile(r"^(\d{6})-([0-9a-f]{64})\.arrow$")
_CHUNK = 1 << 16


class FetchFailed(ValueError):
    """The fetch stopped; nothing was written to the output path."""


class _Retry(Exception):
    """A page answer worth asking for again; retry_after is the server's hold."""

    def __init__(
        self, why: str, retry_after: float | None = None, rate: bool = False
    ) -> None:
        super().__init__(why)
        self.retry_after, self.rate = retry_after, rate


@dataclass(frozen=True)
class PageCaps:
    """The per-page limits of D-2.2; tests shrink them."""

    max_bytes: int = MAX_PAGE_BYTES
    seconds: float = PAGE_SECONDS
    retries: int = PAGE_RETRIES
    backoff_s: float = BACKOFF_S
    max_backoff_s: float = MAX_BACKOFF_S
    max_retry_after_s: float = MAX_RETRY_AFTER_S


@dataclass
class Stats:
    """What one fetch did on the wire; bytes are counted as read from the socket."""

    pages: int = 0  # pages in the plan
    resumed_pages: int = 0  # taken from the checkpoint
    requests: int = 0
    wire_bytes: int = 0
    body_bytes: int = 0  # after gzip
    retried: int = 0  # page attempts that failed and were tried again
    rate_limited: int = 0  # answers that asked every stream to wait
    failed_pages: int = 0  # pages that failed past their retries
    seconds: float = 0.0
    lock: threading.Lock = field(default_factory=threading.Lock, repr=False)

    def add(self, **counts: int) -> None:
        with self.lock:
            for name, value in counts.items():
                setattr(self, name, getattr(self, name) + value)


@dataclass(frozen=True)
class Fetched:
    """The result of fetch_to_parquet."""

    rows: int
    count: int
    last_edit_date: dt.date | None
    wkid: int
    stats: Stats


class _Gate:
    """A hold shared by every stream: a rate-limit answer stops all of them."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._until = 0.0

    def hold(self, seconds: float) -> None:
        with self._lock:
            self._until = max(self._until, time.monotonic() + seconds)

    def wait(self, stop: threading.Event) -> None:
        while True:
            with self._lock:
                left = self._until - time.monotonic()
            if left <= 0:
                return
            if stop.wait(left):
                raise FetchFailed("the fetch was stopped")


@dataclass
class _Ctx:
    url: str
    local: bool
    caps: PageCaps
    stats: Stats
    gate: _Gate = field(default_factory=_Gate)
    stop: threading.Event = field(default_factory=threading.Event)
    rng: random.Random = field(default_factory=random.Random)


def _retry_after(value: str | None) -> float | None:
    """Return a Retry-After header (seconds or an HTTP date) as seconds, else None."""
    text = (value or "").strip()
    if not text:
        return None
    if text.isdigit():
        return float(text)
    try:
        when = parsedate_to_datetime(text)
    except (TypeError, ValueError):
        return None
    if when.tzinfo is None:
        when = when.replace(tzinfo=dt.UTC)
    return max(0.0, (when - dt.datetime.now(dt.UTC)).total_seconds())


def _read_body(resp: Any, guard: Guard, caps: PageCaps, url: str) -> bytes:
    """Read a whole answer, ungzipped, refusing past caps.max_bytes either way."""
    gz = (resp.headers.get("Content-Encoding") or "").strip().lower() == "gzip"
    length = resp.headers.get("Content-Length")
    inflate = zlib.decompressobj(16 + zlib.MAX_WBITS) if gz else None
    parts, raw, size = [], 0, 0
    while chunk := resp.read1(_CHUNK):
        raw += len(chunk)
        if raw > caps.max_bytes:
            raise TooLarge(f"{url} sent over {caps.max_bytes:,} bytes")
        if inflate is not None:
            chunk = inflate.decompress(chunk, caps.max_bytes + 1 - size)
            if inflate.unconsumed_tail:
                raise TooLarge(f"{url} inflates past {caps.max_bytes:,} bytes")
        size += len(chunk)
        if size > caps.max_bytes:
            raise TooLarge(f"{url} sent over {caps.max_bytes:,} bytes")
        parts.append(chunk)
        guard.time_left(caps.seconds)
    if length is not None and length.strip().isdigit() and int(length) != raw:
        raise ConnectionError(f"connection closed at {raw:,} of {length} bytes")
    if inflate is not None:
        if not inflate.eof:
            raise ConnectionError(f"{url} sent a cut gzip body")
        parts.append(inflate.flush())
    return b"".join(parts)


def _once(full: str, ctx: _Ctx) -> bytes:
    """One GET under a Guard with the page deadline; count its bytes."""
    guard = Guard(
        full, time.monotonic() + ctx.caps.seconds, wire_budget(ctx.caps.max_bytes),
        ctx.local,
    )  # fmt: skip
    body = b""
    try:
        policy = redirect_policy(ctx.url)  # V32 F4: redirects stay on the service host
        resp = open_url(
            full, _HEADERS, ctx.local, ctx.caps.seconds, guard, policy=policy
        )
        with resp:
            body = _read_body(resp, guard, ctx.caps, full)
    except (OSError, HTTPException) as err:
        if guard.fired and not isinstance(err, urllib.error.HTTPError):
            late = f"{full} did not finish in {ctx.caps.seconds} s"
            raise DeadlinePassed(late) from err
        raise
    finally:
        guard.close()
        ctx.stats.add(requests=1, wire_bytes=guard.read, body_bytes=len(body))
    if guard.fired:
        raise DeadlinePassed(f"{full} did not finish in {ctx.caps.seconds} s")
    return body


def _arcgis_error(body: bytes) -> dict[str, Any] | None:
    """Return the error object of an ArcGIS JSON error body, else None."""
    head = body[:64].lstrip()
    if not head.startswith(b"{") or b'"error"' not in body[:4096]:
        return None
    try:
        parsed = json.loads(body)
    except (ValueError, RecursionError):
        return None
    err = parsed.get("error") if isinstance(parsed, dict) else None
    return err if isinstance(err, dict) else None


def _ask[T](
    ctx: _Ctx, params: Mapping[str, str], what: str, parse: Callable[[bytes], T]
) -> T:
    """Ask for one answer and parse it, retrying caps.retries times on transient
    failures (5xx, 408, 429, ArcGIS error bodies with those codes, cut or slow
    answers, a page short of its plan) with backoff and jitter; a rate-limit answer
    holds every stream. Raise FetchFailed on anything else or past the retries."""
    full = f"{ctx.url}?{urlencode(params)}"
    caps, last = ctx.caps, ""
    for attempt in range(caps.retries + 1):
        if ctx.stop.is_set():
            raise FetchFailed("the fetch was stopped")
        ctx.gate.wait(ctx.stop)
        try:
            try:
                body = _once(full, ctx)
            except urllib.error.HTTPError as err:
                hold = _retry_after(
                    err.headers.get("Retry-After") if err.headers else None
                )
                err.close()
                if err.code not in _RETRY_CODES:
                    raise FetchFailed(f"{what}: HTTP {err.code}") from None
                raise _Retry(
                    f"HTTP {err.code}", hold, err.code in _RATE_CODES
                ) from None
            error = _arcgis_error(body)
            if error is not None:
                code = error.get("code")
                text = f"ArcGIS error {code} {str(error.get('message'))[:200]!r}"
                if code in _RETRY_CODES:
                    raise _Retry(text, None, code in _RATE_CODES)
                raise FetchFailed(f"{what}: {text}")
            return parse(body)
        except TooLarge as exc:
            raise FetchFailed(f"{what}: over the {caps.max_bytes:,} byte cap") from exc
        except transient.Stopping:
            raise
        except _Retry as exc:
            last = str(exc)
            wait_s = _backoff(ctx, attempt)
            if exc.retry_after is not None:
                wait_s = max(wait_s, min(exc.retry_after, caps.max_retry_after_s))
            if exc.rate:
                ctx.stats.add(rate_limited=1)
                ctx.gate.hold(wait_s)
                wait_s = 0.0
        except (DeadlinePassed, OSError, HTTPException, DecodeError) as exc:
            last = f"{type(exc).__name__}: {str(exc)[:200]}"
            wait_s = _backoff(ctx, attempt)
        except DownloadError as exc:  # a refused redirect or too many of them
            raise FetchFailed(f"{what}: {exc}") from exc
        if attempt == caps.retries:
            break
        ctx.stats.add(retried=1)
        if wait_s > 0 and ctx.stop.wait(wait_s):
            raise FetchFailed("the fetch was stopped")
    raise FetchFailed(f"{what}: failed after {caps.retries + 1} attempts; last: {last}")


def _backoff(ctx: _Ctx, attempt: int) -> float:
    """Return exponential backoff with jitter: half the step plus up to half again."""
    step = min(ctx.caps.max_backoff_s, ctx.caps.backoff_s * 2**attempt)
    return float(step / 2 + ctx.rng.uniform(0, step / 2))


def _json(body: bytes, what: str) -> dict[str, Any]:
    tokens = sum(body.count(c) for c in (b"{", b"[", b'"', b","))
    if tokens > MAX_JSON_TOKENS:
        raise FetchFailed(f"{what}: {tokens:,} JSON tokens, over {MAX_JSON_TOKENS:,}")
    try:
        parsed = json.loads(body)
    except (ValueError, RecursionError) as exc:
        raise _Retry(f"{what} is not JSON") from exc
    if not isinstance(parsed, dict):
        raise FetchFailed(f"{what} is not a JSON object")
    return parsed


# ---------------------------------------------------------------- layer, count, ids


@dataclass(frozen=True)
class _Info:
    oid: str
    size: int
    fields: frozenset[str]
    pbf: bool
    last_edit: dt.date | None
    last_edit_ms: float | None  # editingInfo.lastEditDate as answered, None if absent


def _info(ctx: _Ctx) -> _Info:
    body = _ask(ctx, {"f": "json"}, "layer description", lambda b: _json(b, "layer"))
    names = {f.get("name") for f in body.get("fields") or [] if isinstance(f, dict)}
    oid = body.get("objectIdField")
    size = body.get("maxRecordCount")
    if not isinstance(oid, str) or not _FIELD.fullmatch(oid):
        raise FetchFailed(f"{ctx.url} states no usable object id field: {oid!r}")
    if not isinstance(size, int) or isinstance(size, bool) or size <= 0:
        raise FetchFailed(f"{ctx.url} states no usable page size: {size!r}")
    formats = str(body.get("supportedQueryFormats") or "").lower()
    edit = (body.get("editingInfo") or {}).get("lastEditDate")
    last = None
    if not isinstance(edit, int | float) or isinstance(edit, bool):
        edit = None
    if edit is not None and not math.isfinite(edit):
        edit = None
    if edit is not None:
        try:
            last = dt.datetime.fromtimestamp(edit / 1000, dt.UTC).date()
        except (OverflowError, OSError, ValueError):
            last = None
    return _Info(oid, size, frozenset(n for n in names if isinstance(n, str)),
                 "pbf" in formats, last, edit)  # fmt: skip


def _count(ctx: _Ctx, where: str) -> int:
    params = {"where": where, "returnCountOnly": "true", "f": "json"}
    value = _ask(ctx, params, "count", lambda b: _json(b, "count")).get("count")
    if not isinstance(value, int) or isinstance(value, bool) or value < 0:
        raise FetchFailed(f"{ctx.url} gave no usable count: {value!r}")
    return value


def _ids(ctx: _Ctx, where: str, fmt: Format, count: int) -> np.ndarray:
    """Return the matching OBJECTIDs sorted; refuse repeats or a list unlike count."""

    def parse(body: bytes) -> list[Any]:
        if fmt == "pbf":
            msg = FC.FromString(body)
            if msg.queryResult.WhichOneof("Results") != "idsResult":
                raise FetchFailed("the ids answer holds no ids result")
            return list(msg.queryResult.idsResult.objectIds)
        found = _json(body, "ids").get("objectIds") or []
        if not isinstance(found, list):
            raise FetchFailed("the ids answer holds no objectIds list")
        return found

    params = {"where": where, "returnIdsOnly": "true", "f": fmt}
    raw = _ask(ctx, params, "object ids", parse)
    if not all(isinstance(i, int) and not isinstance(i, bool) and i > 0 for i in raw):
        raise FetchFailed("an object id is not a positive integer")
    ids = np.array(sorted(raw), dtype=np.int64)
    if len(ids) and (np.diff(ids) == 0).any():
        raise FetchFailed("the ids answer repeats an object id")
    if len(ids) != count:
        raise FetchFailed(f"{len(ids):,} object ids for a count of {count:,}")
    return ids


# ---------------------------------------------------------------- page decoding


@dataclass
class _Page:
    oids: np.ndarray
    columns: dict[str, list[Any]]
    ring_counts: np.ndarray  # rings per feature
    ring_lengths: np.ndarray  # points per ring
    xy: np.ndarray  # float64 (points, 2), world coordinates
    exceeded: bool


def _dequantize(
    coords: np.ndarray, lengths: np.ndarray, transform: tuple[float, ...]
) -> np.ndarray:
    """Return delta coded grid integers (each ring's first point absolute) as world
    coordinates: x = tx + qx * sx, y = ty - qy * sy (upperLeft origin)."""
    sx, sy, tx, ty = transform
    if not len(coords):
        return np.zeros((0, 2))
    starts = np.concatenate([[0], np.cumsum(lengths)[:-1]])
    absolute = np.cumsum(coords, axis=0)  # int64 wraps alike, so the rebase is exact
    nonzero = starts > 0
    base_rows = np.zeros((len(lengths), 2), dtype=np.int64)
    base_rows[nonzero] = absolute[starts[nonzero] - 1]
    base = np.repeat(base_rows, lengths, axis=0)
    q = absolute - base
    xy = np.empty(q.shape, dtype=np.float64)
    xy[:, 0] = tx + q[:, 0] * sx
    xy[:, 1] = ty - q[:, 1] * sy
    return xy


def _check_rings(lengths: Sequence[int], oid: int) -> None:
    if len(lengths) > MAX_RINGS:
        raise FetchFailed(f"objectid {oid}: {len(lengths):,} rings, over {MAX_RINGS:,}")
    if sum(lengths) > MAX_POINTS:
        raise FetchFailed(f"objectid {oid}: over {MAX_POINTS:,} points")


def _check_fields(got: Sequence[str], want: Sequence[str]) -> None:
    extra = sorted(set(got) - set(want))
    if extra:
        raise FetchFailed(f"the answer holds fields it did not ask for: {extra[:5]}")
    missing = sorted(set(want) - set(got))
    if missing or len(got) != len(set(got)):
        raise FetchFailed(f"the answer misses or repeats fields: {missing or got}")


def _check_transform(transform: tuple[float, ...], origin: str) -> None:
    sx, sy = transform[:2]
    if origin != "upperLeft" or not (sx == sy == TOLERANCE):
        raise FetchFailed(
            f"the answer is quantized {origin} at {sx}, {sy}, not upperLeft at "
            f"{TOLERANCE}"
        )


def _decode_pbf(body: bytes, oid: str, names: list[str]) -> _Page:
    msg = FC.FromString(body)  # DecodeError on a cut body: retried
    if msg.queryResult.WhichOneof("Results") != "featureResult":
        raise FetchFailed("the pbf answer holds no feature result")
    fr = msg.queryResult.featureResult
    fields = [f.name for f in fr.fields]
    _check_fields(fields, [oid, *names])
    t = fr.transform
    transform = (t.scale.xScale, t.scale.yScale, t.translate.xTranslate,
                 t.translate.yTranslate)  # fmt: skip
    origin = "upperLeft" if t.quantizeOriginPostion == FC.upperLeft else "lowerLeft"
    _check_transform(transform, origin)
    where = {name: fields.index(name) for name in [oid, *names]}
    n = len(fr.features)
    columns: dict[str, list[Any]] = {name: [None] * n for name in where}
    counts = np.zeros(n, dtype=np.int64)
    lengths: list[int] = []
    coords: list[int] = []
    for i, feature in enumerate(fr.features):
        values = feature.attributes
        if len(values) != len(fields):
            raise FetchFailed("a pbf feature has another number of values than fields")
        for name, k in where.items():
            v = values[k]
            kind = v.WhichOneof("value_type")
            columns[name][i] = (
                None if kind in (None, "null_value") else getattr(v, kind)
            )
        kind = feature.WhichOneof("compressed_geometry")
        if kind is None:
            continue
        if kind != "geometry":
            raise FetchFailed(
                f"a pbf feature carries a {kind}, which was not asked for"
            )
        g = feature.geometry
        ring = list(g.lengths)
        if not ring and len(g.coords):
            ring = [len(g.coords) // 2]
        _check_rings(ring, columns[oid][i])
        if 2 * sum(ring) != len(g.coords):
            raise FetchFailed(
                f"objectid {columns[oid][i]}: lengths and coordinates differ"
            )
        counts[i] = len(ring)
        lengths.extend(ring)
        coords.extend(g.coords)
    ring_lengths = np.array(lengths, dtype=np.int64)
    q = np.array(coords, dtype=np.int64).reshape(-1, 2)
    return _Page(
        _oids(columns.pop(oid)), columns, counts, ring_lengths,
        _dequantize(q, ring_lengths, transform), bool(fr.exceededTransferLimit),
    )  # fmt: skip


def _oids(values: list[Any]) -> np.ndarray:
    if not all(isinstance(v, int) and not isinstance(v, bool) for v in values):
        raise FetchFailed("a feature has no integer object id")
    return np.array(values, dtype=np.int64)


def _decode_json(body: bytes, oid: str, names: list[str], quantized: bool) -> _Page:
    parsed = _json(body, "page")
    features = parsed.get("features")
    if not isinstance(features, list) or not all(isinstance(f, dict) for f in features):
        raise FetchFailed("the JSON answer holds no features list")
    fields = [
        str(f.get("name")) for f in parsed.get("fields") or [] if isinstance(f, dict)
    ]
    _check_fields(fields, [oid, *names])
    transform = (1.0, 1.0, 0.0, 0.0)
    if quantized:
        t = parsed.get("transform") or {}
        scale, translate = t.get("scale") or [0, 0], t.get("translate") or [0, 0]
        transform = (float(scale[0]), float(scale[1]), float(translate[0]),
                     float(translate[1]))  # fmt: skip
        _check_transform(transform, str(t.get("originPosition")))
    n = len(features)
    columns: dict[str, list[Any]] = {name: [None] * n for name in [oid, *names]}
    counts = np.zeros(n, dtype=np.int64)
    lengths: list[int] = []
    points: list[Any] = []
    for i, feature in enumerate(features):
        attrs = feature.get("attributes")
        if not isinstance(attrs, dict):
            raise FetchFailed("a JSON feature has no attributes object")
        _check_fields(list(attrs), [oid, *names])
        for name in columns:
            columns[name][i] = attrs[name]
        rings = (feature.get("geometry") or {}).get("rings") or []
        if not isinstance(rings, list) or not all(isinstance(r, list) for r in rings):
            raise FetchFailed(f"objectid {attrs[oid]}: rings are not lists")
        ring = [len(r) for r in rings]
        _check_rings(ring, attrs[oid])
        counts[i] = len(ring)
        lengths.extend(ring)
        for r in rings:
            points.extend(r)
    ring_lengths = np.array(lengths, dtype=np.int64)
    try:
        array = np.array(points) if points else np.zeros((0, 2), dtype=np.int64)
    except ValueError as exc:
        raise FetchFailed("a ring holds ragged points") from exc
    if array.ndim != 2 or array.shape[1] != 2:
        raise FetchFailed(
            "a ring point is not an x, y pair (z and m are not asked for)"
        )
    if quantized:
        if array.dtype != np.int64:
            raise FetchFailed(
                "a quantized answer holds coordinates that are not integers"
            )
        xy = _dequantize(array, ring_lengths, transform)
    else:
        if array.dtype.kind not in "if":
            raise FetchFailed("a coordinate is not a number")
        xy = array.astype(np.float64)
        if not np.isfinite(xy).all():
            raise FetchFailed("a coordinate is not finite")
    exceeded = bool(parsed.get("exceededTransferLimit"))
    return _Page(_oids(columns.pop(oid)), columns, counts, ring_lengths, xy, exceeded)


# ---------------------------------------------------------------- WKB


def _signed_areas(xy: np.ndarray, lengths: np.ndarray) -> np.ndarray:
    """Return twice each ring's signed area (shoelace, counterclockwise positive),
    each ring taken relative to its first point."""
    out = np.zeros(len(lengths))
    if not len(xy):
        return out
    starts = np.concatenate([[0], np.cumsum(lengths)[:-1]])
    origin = np.repeat(xy[starts[lengths > 0]], lengths[lengths > 0], axis=0)
    rel = xy - origin
    terms = np.zeros(len(xy))
    terms[:-1] = rel[:-1, 0] * rel[1:, 1] - rel[1:, 0] * rel[:-1, 1]
    ends = starts + lengths
    terms[ends[lengths > 0] - 1] = 0.0  # no term joins one ring to the next
    full = lengths > 0
    out[full] = np.add.reduceat(terms, starts[full])
    return out


def _group(
    first: int, last: int, outer: np.ndarray, xy: np.ndarray, starts: np.ndarray,
    lengths: np.ndarray,
) -> list[list[int]]:  # fmt: skip
    """Return the rings of one feature grouped into polygons, outer ring first.

    Esri outer rings run clockwise. With one outer ring first, every ring is its; with
    no hole (or no clockwise ring at all) each ring is a polygon; else each hole goes
    to the smallest outer ring that covers the whole hole ring (a first point alone
    can sit on an edge two outer rings share), else the outer ring before it, else
    the first one."""
    rings = range(first, last)
    kinds = outer[first:last]
    if kinds.all() or not kinds.any():
        return [[r] for r in rings]
    if kinds[0] and kinds.sum() == 1:
        return [list(rings)]
    outers = [r for r in rings if outer[r]]
    shapes: dict[int, Any] = {}
    for r in outers:
        try:
            shapes[r] = shapely.Polygon(xy[starts[r] : starts[r] + lengths[r]])
        except (ValueError, shapely.errors.ShapelyError):
            shapes[r] = None
    groups: dict[int, list[int]] = {r: [r] for r in outers}
    for r in rings:
        if outer[r]:
            continue
        ring = xy[starts[r] : starts[r] + lengths[r]]
        part = (
            shapely.LineString(ring) if len(ring) > 1
            else shapely.Point(ring[0]) if len(ring) else None
        )  # fmt: skip
        covering = [o for o in outers if _covers(shapes[o], part)]
        if covering:
            owner = min(covering, key=lambda o: shapes[o].area)
        else:
            before = [o for o in outers if o < r]
            owner = before[-1] if before else outers[0]
        groups[owner].append(r)
    return [groups[o] for o in outers]


def _covers(shape: Any, part: Any) -> bool:
    """Return whether shape covers part; False when either is missing or GEOS
    refuses the pair (a self-crossing ring)."""
    if shape is None or part is None:
        return False
    try:
        return bool(shape.covers(part))
    except shapely.errors.ShapelyError:
        return False


def _wkb(page: _Page) -> list[bytes | None]:
    """Return each feature's shape as little-endian MultiPolygon WKB, None for none.

    Rings are written exactly as answered (no repair, no reorientation), so the same
    grid integers give the same bytes whatever format carried them."""
    lengths = page.ring_lengths
    starts = np.concatenate([[0], np.cumsum(lengths)[:-1]]).astype(np.int64)
    outer = _signed_areas(page.xy, lengths) <= 0  # clockwise (or flat) is outer
    buf = np.ascontiguousarray(page.xy, dtype="<f8").tobytes()
    first_ring = np.concatenate([[0], np.cumsum(page.ring_counts)]).astype(np.int64)
    out: list[bytes | None] = []
    head, ring_head = struct.Struct("<BII"), struct.Struct("<I")
    for f in range(len(page.ring_counts)):
        r0, r1 = int(first_ring[f]), int(first_ring[f + 1])
        if r0 == r1:
            out.append(None)
            continue
        polys = _group(r0, r1, outer, page.xy, starts, lengths)
        parts = [head.pack(1, 6, len(polys))]
        for poly in polys:
            parts.append(head.pack(1, 3, len(poly)))
            for r in poly:
                s, n = int(starts[r]), int(lengths[r])
                parts.append(ring_head.pack(n))
                parts.append(buf[16 * s : 16 * (s + n)])
        out.append(b"".join(parts))
    return out


# ---------------------------------------------------------------- tables


def _typed(name: str, values: list[Any], kind: pa.DataType) -> pa.Array:
    """Return one attribute column in its declared type; refuse a value that does not
    fit (an integer field must hold whole numbers, a text field text)."""
    if pa.types.is_integer(kind):
        fixed: list[Any] = []
        for v in values:
            if isinstance(v, float) and v.is_integer():
                v = int(v)
            if v is not None and (not isinstance(v, int) or isinstance(v, bool)):
                raise FetchFailed(f"{name} holds {v!r}, not a whole number")
            fixed.append(v)
        values = fixed
    elif pa.types.is_string(kind):
        if not all(v is None or isinstance(v, str) for v in values):
            raise FetchFailed(f"{name} holds a value that is not text")
    try:
        return pa.array(values, type=kind)
    except (pa.ArrowInvalid, pa.ArrowTypeError, OverflowError) as exc:
        raise FetchFailed(f"{name} holds a value outside {kind}: {exc}") from exc


def _schema(fields: Mapping[str, pa.DataType], wkid: int) -> pa.Schema:
    columns = [pa.field("objectid", pa.int64(), nullable=False)]
    columns += [pa.field(name.lower(), kind) for name, kind in fields.items()]
    columns.append(pa.field("geometry", pa.binary()))
    crs = pyproj.CRS.from_epsg(wkid).to_json_dict()
    geo = {
        "version": "1.1.0",
        "primary_column": "geometry",
        "columns": {
            "geometry": {
                "encoding": "WKB",
                "geometry_types": ["MultiPolygon"],
                "crs": crs,
            }
        },
    }
    meta = {b"geo": json.dumps(geo, sort_keys=True).encode()}
    return pa.schema(columns, metadata=meta)


def _table(
    page: _Page, fields: Mapping[str, pa.DataType], schema: pa.Schema
) -> pa.Table:
    arrays = [pa.array(page.oids, type=pa.int64())]
    arrays += [_typed(n, page.columns[n], k) for n, k in fields.items()]
    arrays.append(pa.array(_wkb(page), type=pa.binary()))
    return pa.Table.from_arrays(arrays, schema=schema)


def _check_ids(page: _Page, plan: np.ndarray) -> None:
    """Refuse a page whose object ids are not the planned ones in order; a page that
    stops early on planned ids is retried (a cut transfer)."""
    got = page.oids
    if len(got) > 1 and (np.diff(got) <= 0).any():
        raise FetchFailed("a page holds repeated or out of order object ids")
    if len(got) > len(plan) or not np.array_equal(got, plan[: len(got)]):
        raise FetchFailed("a page holds object ids that are not the planned ones")
    if len(got) < len(plan):
        if page.exceeded:
            raise FetchFailed(
                f"a page stopped at {len(got)} of {len(plan)} rows at the server's "
                "transfer limit; use a smaller page size"
            )
        raise _Retry(f"a page held {len(got)} of {len(plan)} planned rows")


# ---------------------------------------------------------------- checkpoint


def _ipc(table: pa.Table) -> bytes:
    sink = pa.BufferOutputStream()
    with pa.ipc.new_stream(sink, table.schema) as writer:
        writer.write_table(table)
    return bytes(sink.getvalue().to_pybytes())


def _spooled(folder: Path, pages: int) -> dict[int, Path]:
    """Return the checkpoint pages whose bytes match the SHA-256 in their name; any
    other file there (a planted or damaged page) is deleted, never used."""
    good: dict[int, Path] = {}
    for path in sorted(folder.glob("*.arrow")):
        m = _SPOOL.match(path.name)
        ok = m is not None and int(m[1]) < pages
        if ok and m is not None:
            ok = hashlib.sha256(path.read_bytes()).hexdigest() == m[2]
        if ok and m is not None and int(m[1]) not in good:
            good[int(m[1])] = path
        else:
            path.unlink(missing_ok=True)
    return good


def _checkpoint(
    root: Path, key: dict[str, Any], ids: np.ndarray, reuse: bool = True
) -> Path:
    """Return the checkpoint folder of this query; start it afresh when the query,
    the layer's edit date or its ids differ from the ones it was made for, or when
    reuse is False."""
    body = json.dumps(key, sort_keys=True).encode()
    folder = root / hashlib.sha256(body).hexdigest()[:24]
    meta = key | {"ids_sha256": hashlib.sha256(ids.tobytes()).hexdigest()}
    text = json.dumps(meta, sort_keys=True, indent=1) + "\n"
    try:
        same = reuse and (folder / "meta.json").read_text(encoding="utf-8") == text
    except OSError:
        same = False
    if not same:
        shutil.rmtree(folder, ignore_errors=True)
        folder.mkdir(parents=True)
        b2p_io.atomic_write(folder / "meta.json", text)
    return folder


# ---------------------------------------------------------------- the fetch


def _check_disk(paths: Sequence[Path], rows: int, per_row: int) -> None:
    need = rows * per_row + DISK_FLOOR
    for path in paths:
        probe = path
        while not probe.exists():
            probe = probe.parent
        free = shutil.disk_usage(probe).free
        if free < need:
            raise FetchFailed(
                f"{free:,} bytes free at {probe}; {rows:,} rows need {need:,} "
                f"({per_row} a row plus {DISK_FLOOR:,}, an estimate)"
            )


def fetch_to_parquet(
    layer_url: str,
    where: str,
    fields: Mapping[str, pa.DataType],
    out: Path,
    *,
    checkpoint: Path,
    fmt: Format = "pbf",
    streams: int = 1,
    page_size: int | None = None,
    quantized: bool = True,
    out_wkid: int = 6439,
    allow_local_http: bool = False,
    caps: PageCaps = PageCaps(),  # noqa: B008 (frozen)
    disk_bytes_per_row: int = DISK_BYTES_PER_ROW,
) -> Fetched:
    """Fetch every feature matching where into out (one Parquet file, one row group a
    page, ordered by object id) with the columns objectid, the fields lowercased in
    their given types, and geometry (MultiPolygon WKB in out_wkid).

    fields is the outFields allowlist (source name to Arrow type); the answer must
    hold exactly those and the object id. checkpoint is the folder that keeps finished
    pages so a stopped fetch resumes while the layer states the same lastEditDate (a
    layer stating none never resumes); it is removed when out is written. FetchFailed
    leaves out untouched. quantized=False (JSON only) keeps the server's own floats,
    for the quantization check; pbf is always quantized.
    """
    if fmt not in ("pbf", "json") or (fmt == "pbf" and not quantized):
        raise ValueError("fmt is pbf (quantized) or json")
    if not fields or not all(_FIELD.fullmatch(n) for n in fields):
        raise ValueError(f"refusing field names {list(fields)!r}: plain only")
    if streams < 1 or (page_size is not None and page_size < 1):
        raise ValueError("streams and page_size must be positive")
    parts = urlsplit(layer_url)
    if parts.query or parts.fragment:
        raise ValueError(f"refusing {layer_url!r}: give the layer URL without a query")
    check_url(layer_url, allow_local_http)
    started = time.monotonic()
    stats = Stats()
    url = layer_url.rstrip("/")
    ctx = _Ctx(url, allow_local_http, caps, stats)
    info = _info(ctx)
    oid = info.oid
    names = [n for n in fields if n != oid]
    missing = sorted(set(names) - info.fields)
    if missing:
        raise FetchFailed(f"{url} has no field {missing}")
    if fmt == "pbf" and not info.pbf:
        raise FetchFailed(f"{url} does not answer f=pbf")
    query = _Ctx(url + "/query", allow_local_http, caps, stats, ctx.gate, ctx.stop)
    count = _count(query, where)
    ids = _ids(query, where, fmt, count)
    size = page_size or info.size
    pages = math.ceil(len(ids) / size)
    stats.pages = pages
    _check_disk([out.parent, checkpoint], len(ids), disk_bytes_per_row)
    typed = {n: fields[n] for n in names}
    schema = _schema(typed, out_wkid)
    key = {
        "version": CHECKPOINT_VERSION, "url": url, "where": where, "fmt": fmt,
        "quantized": quantized, "tolerance": TOLERANCE, "wkid": out_wkid,
        "size": size, "fields": {n: str(k) for n, k in typed.items()},
        "last_edit_ms": info.last_edit_ms,
    }  # fmt: skip
    # Pages of an earlier run are reused only when the layer states the same edit
    # date; a layer stating none could have been edited unseen, so it never resumes.
    folder = _checkpoint(checkpoint, key, ids, reuse=info.last_edit_ms is not None)
    done = _spooled(folder, pages)
    stats.resumed_pages = len(done)
    base = {
        "outFields": ",".join([oid, *names]),
        "orderByFields": f"{oid} ASC",
        "resultRecordCount": str(size),
        "outSR": str(out_wkid),
        "returnGeometry": "true",
        "f": fmt,
    }
    if quantized:
        base["quantizationParameters"] = json.dumps(
            {"mode": "edit", "originPosition": "upperLeft", "tolerance": TOLERANCE},
            separators=(",", ":"),
        )

    def one(i: int) -> None:
        plan = ids[i * size : (i + 1) * size]
        lo = int(ids[i * size - 1]) if i else 0
        params = base | {"where": f"({where}) AND {oid} > {lo} AND {oid} <= {plan[-1]}"}

        def parse(body: bytes) -> pa.Table:
            page = (
                _decode_pbf(body, oid, names) if fmt == "pbf"
                else _decode_json(body, oid, names, quantized)
            )  # fmt: skip
            _check_ids(page, plan)
            return _table(page, typed, schema)

        table = _ask(query, params, f"page {i + 1} of {pages}", parse)
        data = _ipc(table)
        name = f"{i:06d}-{hashlib.sha256(data).hexdigest()}.arrow"
        b2p_io.atomic_write(folder / name, data)
        done[i] = folder / name

    todo = [i for i in range(pages) if i not in done]
    try:
        if streams == 1:
            for i in todo:
                one(i)
        else:
            with ThreadPoolExecutor(streams) as pool:
                futures = [pool.submit(one, i) for i in todo]
                finished, _ = wait(futures, return_when=FIRST_EXCEPTION)
                first = next((e for f in finished if (e := f.exception())), None)
                if first is not None:  # the error that stopped the others
                    ctx.stop.set()
                    for f in futures:
                        f.cancel()
                    raise first
    except FetchFailed:
        ctx.stop.set()
        stats.add(failed_pages=1)
        raise
    rows = _assemble(out, folder, pages, schema, ids)
    after = _info(ctx)
    if after.last_edit_ms != info.last_edit_ms:
        out.unlink(missing_ok=True)
        shutil.rmtree(folder, ignore_errors=True)  # its pages mix two versions
        raise FetchFailed(f"{url} was edited during the fetch; fetch it again")
    shutil.rmtree(folder, ignore_errors=True)
    stats.seconds = time.monotonic() - started
    return Fetched(rows, count, info.last_edit, out_wkid, stats)


def _assemble(
    out: Path, folder: Path, pages: int, schema: pa.Schema, ids: np.ndarray
) -> int:
    """Write the spooled pages in order, each as one row group, into out (atomic);
    refuse unless they hold exactly the planned ids."""
    found = _spooled(folder, pages)
    if sorted(found) != list(range(pages)):
        raise FetchFailed("the checkpoint lost a page; fetch again")
    rows = 0
    with b2p_io.atomic_path(out) as temp:
        with pq.ParquetWriter(temp, schema, compression="zstd") as writer:
            for i in range(pages):
                table = pa.ipc.open_stream(found[i].read_bytes()).read_all()
                if not table.schema.equals(schema, check_metadata=True):
                    raise FetchFailed(f"checkpoint page {i} has another schema")
                got = table["objectid"].to_numpy()
                if not np.array_equal(got, ids[rows : rows + len(got)]):
                    raise FetchFailed(f"checkpoint page {i} holds other object ids")
                writer.write_table(table, row_group_size=max(1, table.num_rows))
                rows += table.num_rows
        if rows != len(ids):
            raise FetchFailed(f"the pages hold {rows:,} of {len(ids):,} rows")
    return rows


def max_coordinate_difference(a: Path, b: Path) -> float:
    """Return the largest x or y difference, in CRS units, between the shapes of two
    fetches of the same rows (same ids, same ring structure); for the D-2.2 pbf
    against unquantized JSON check."""
    ta, tb = pq.read_table(a), pq.read_table(b)
    if ta["objectid"].to_pylist() != tb["objectid"].to_pylist():
        raise ValueError("the two files hold other object ids")
    ga = shapely.from_wkb(ta["geometry"].to_numpy(zero_copy_only=False))
    gb = shapely.from_wkb(tb["geometry"].to_numpy(zero_copy_only=False))
    ca, ia = shapely.get_coordinates(ga, return_index=True)
    cb, ib = shapely.get_coordinates(gb, return_index=True)
    if ca.shape != cb.shape or not np.array_equal(ia, ib):
        raise ValueError("the two files hold other ring structures")
    return float(np.abs(ca - cb).max()) if len(ca) else 0.0
