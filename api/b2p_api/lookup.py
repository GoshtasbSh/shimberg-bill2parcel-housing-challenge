"""This file holds the parcel lookup's address type-ahead (GET .../parcels/suggest: the
run counties' site addresses and parcel ids, then any US address from the geocoder)
and its point lookup (GET .../parcels/at: the parcel at a WGS84 point).

The lead made it on 2026-11-25 at the team lead's request; the address index is built
once per store generation, RapidFuzz ranks its candidates, and a geocoder failure or
timeout leaves the local suggestions, never an error.
"""

from __future__ import annotations

import bisect
import logging
import math
import re
import threading
import time
from collections import OrderedDict
from collections.abc import Sequence
from concurrent.futures import Future, ThreadPoolExecutor
from dataclasses import dataclass
from typing import TYPE_CHECKING, Annotated, Any, Literal

import numpy as np
import pyproj
import shapely  # type: ignore[import-untyped]
from b2p.public import COUNTY_FIPS, STORE, metric_crs
from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel

from b2p_api import geocode, store
from b2p_api.app import ApiError, Refusal, Settings, exposed, settings_of
from b2p_api.parcels import NEIGHBOR_M, CountyTree, ParcelHit, county_tree
from b2p_api.runs import project_run

if TYPE_CHECKING:
    import duckdb

router = APIRouter(
    responses={
        400: {"model": ApiError},
        404: {"model": ApiError},
        409: {"model": ApiError},
        422: {"model": ApiError},
    }
)
SettingsDep = Annotated[Settings, Depends(settings_of)]
log = logging.getLogger(__name__)

Q_MIN, Q_MAX = 2, 200
LIMIT_DEFAULT, LIMIT_MAX = 8, 20
BAD_QUERY = "The search text must be 2 to 200 characters."
NO_PARCEL_AT = "No parcel of this run contains this point or lies within 30 m of it."
NEAR_M = NEIGHBOR_M  # 30 m, the parcel sketch's neighbour distance
GEO_MIN_CHARS = 3  # estimate: two letters name too many places to ask the geocoder
GEO_RESERVE = 3  # estimate: slots kept for outside places when parcels fill the list
GEO_WAIT_S = geocode.TIMEOUT_S + 0.5  # the longest a suggestion waits for the geocoder
CAP = 400  # estimate: candidates RapidFuzz scores once the cheap keys have ranked them
TYPO_MIN = 80  # estimate: RapidFuzz ratio a typed word needs to an address word
TYPO_WORDS = 8  # near address words taken per mistyped word
TYPO_LEN = 4  # shorter words are never treated as typos (too many near words)
RELAX_MIN = 4  # with this many words or more, one word may be left unmatched
# Words true of every parcel in the store, so they never narrow a match.
STOP_WORDS = frozenset({"FL", "FLORIDA", "USA"})
INDEX_MAX = 2  # address indexes kept (one per data folder and county set)
_WORD = re.compile(r"[0-9A-Z]+")
_ID_LIKE = re.compile(r"^\S*\d\S*$")  # a digit and no space: tried as a parcel id
_AFTER = "~"  # sorts after every character of a folded word or text


class AddressSuggestion(BaseModel):
    """One suggestion while an address is typed: a store parcel ("parcel") or a US
    place from the geocoder ("geocoder"); a field is null when it is not known."""

    label: str
    source: Literal["parcel", "geocoder"]
    parcel_id: str | None
    co_no: int | None
    county_fips: str | None
    lat: float | None
    lon: float | None


def words(text: str) -> list[str]:
    """The upper-case letter and digit runs of text (spaces and punctuation fold)."""
    return _WORD.findall(text.upper())


def _prefix_range(items: Sequence[str], prefix: str, lo: int = 0) -> tuple[int, int]:
    first = bisect.bisect_left(items, prefix, lo)
    return first, bisect.bisect_left(items, prefix + _AFTER, first)


def _has_view(con: duckdb.DuckDBPyConnection, name: str) -> bool:
    sql = "SELECT 1 FROM duckdb_views() WHERE view_name = ? AND NOT internal"
    return con.execute(sql, [name]).fetchone() is not None


def _cursor(s: Settings) -> duckdb.DuckDBPyConnection:
    import duckdb

    try:
        return store.store_cursor(s)
    except (OSError, duckdb.Error):
        raise Refusal(
            409, "no_store", "The parcel store is not built yet; refresh a layer first."
        ) from None


# The address index: one folded text ("ADDRESS CITY ZIP") per distinct site address,
# the parcels of each, and a word index (each word's texts, in word order, so the
# texts of every word with a prefix are one slice). Parcel ids fold to letters and
# digits for a prefix search.


@dataclass(frozen=True, eq=False)
class AddressIndex:
    """The run counties' parcels, their site addresses and the word index."""

    texts: list[str]  # sorted, distinct
    labels: list[str]  # per text
    group_offs: Any  # int64, len(texts) + 1: each text's slice of group_rows
    group_rows: Any  # int32 parcel rows, in (co_no, parcel_id) order per text
    parcel_ids: list[str]  # per row
    co_nos: Any  # int16 per row
    text_of: Any  # int32 per row: its text, or -1 without a site address
    vocab: list[str]  # sorted distinct words of the texts
    tok_offs: Any  # int64, len(vocab) + 1: each word's slice of tok_post
    tok_post: Any  # int32 text numbers
    typo_words: list[str]  # the vocab words of TYPO_LEN letters or more
    ids: list[str]  # folded parcel ids, sorted
    id_rows: Any  # int32 rows in ids order


def _label(address: str, city: str, zip_code: str) -> str:
    tail = " ".join(t for t in (city, zip_code) if t)
    return f"{address}, {tail}" if tail else address


def build_index(
    con: duckdb.DuckDBPyConnection, counties: Sequence[int]
) -> AddressIndex:
    """Read every parcel of the counties that has a polygon row, with its site address
    when parcel_attributes holds one, and build the AddressIndex."""
    numbers = [int(c) for c in counties]
    marks = ", ".join(["?"] * len(numbers))
    attrs = _has_view(con, "parcel_attributes")
    fields = "a.phy_addr1, a.phy_city, a.phy_zipcd" if attrs else "NULL, NULL, NULL"
    join = (
        "LEFT JOIN parcel_attributes AS a "
        "ON a.co_no = p.co_no AND a.parcel_id = p.parcel_id"
        if attrs
        else ""
    )
    # Only "?" marks and fixed text are joined into the SQL; every value is bound.
    sql = (
        f"SELECT p.parcel_id, p.co_no, {fields} FROM ("  # noqa: S608
        "SELECT DISTINCT co_no, parcel_id FROM parcel_polygons "
        f"WHERE co_no IN ({marks})) AS p {join} ORDER BY p.co_no, p.parcel_id"
    )
    rows = con.execute(sql, numbers).fetchall() if numbers else []
    parcel_ids: list[str] = []
    co_nos: list[int] = []
    groups: dict[str, list[int]] = {}
    labels: dict[str, str] = {}
    seen: set[tuple[int, str]] = set()
    for pid, co, addr, city, zip_code in rows:
        key = (int(co), str(pid))
        if key in seen:
            continue  # a second attribute row of one parcel
        seen.add(key)
        row = len(parcel_ids)
        parcel_ids.append(key[1])
        co_nos.append(key[0])
        address = " ".join(str(addr).split()) if addr is not None else ""
        if not address:
            continue
        place = " ".join(str(city).split()) if city is not None else ""
        code = " ".join(str(zip_code).split()) if zip_code is not None else ""
        text = " ".join(words(f"{address} {place} {code}"))
        if text:
            groups.setdefault(text, []).append(row)
            labels.setdefault(text, _label(address, place, code))
    texts = sorted(groups)
    sizes = np.array([len(groups[t]) for t in texts], np.int64)
    group_offs = np.zeros(len(texts) + 1, np.int64)
    group_offs[1:] = np.cumsum(sizes)
    group_rows = np.fromiter(
        (r for t in texts for r in groups[t]), np.int32, int(sizes.sum())
    )
    text_of = np.full(len(parcel_ids), -1, np.int32)
    text_of[group_rows] = np.repeat(np.arange(len(texts), dtype=np.int32), sizes)
    postings: dict[str, list[int]] = {}
    for i, text in enumerate(texts):
        for word in set(text.split()):
            postings.setdefault(word, []).append(i)
    vocab = sorted(postings)
    counts = np.array([len(postings[w]) for w in vocab], np.int64)
    tok_offs = np.zeros(len(vocab) + 1, np.int64)
    tok_offs[1:] = np.cumsum(counts)
    tok_post = np.fromiter(
        (i for w in vocab for i in postings[w]), np.int32, int(counts.sum())
    )
    folded = ["".join(words(p)) for p in parcel_ids]
    order = sorted(range(len(folded)), key=folded.__getitem__)
    return AddressIndex(
        texts=texts,
        labels=[labels[t] for t in texts],
        group_offs=group_offs,
        group_rows=group_rows,
        parcel_ids=parcel_ids,
        co_nos=np.array(co_nos, np.int16),
        text_of=text_of,
        vocab=vocab,
        tok_offs=tok_offs,
        tok_post=tok_post,
        typo_words=[w for w in vocab if w.isalpha() and len(w) >= TYPO_LEN],
        ids=[folded[r] for r in order],
        id_rows=np.array(order, np.int32),
    )


_INDEXES: OrderedDict[tuple[Any, ...], AddressIndex] = OrderedDict()
_INDEX_LOCK = threading.Lock()


def _store_key(s: Settings) -> tuple[int, str, int]:
    data = s.data_dir.resolve()
    return (store.store_generation, str(data), (data / STORE).stat().st_mtime_ns)


def address_index(
    s: Settings, con: duckdb.DuckDBPyConnection, counties: Sequence[int]
) -> AddressIndex:
    """Return the cached AddressIndex of the counties, built once per store generation
    (the store's generation, folder and file time, as the parcel sketch's tree)."""
    key = (*_store_key(s), tuple(sorted({int(c) for c in counties})))
    with _INDEX_LOCK:
        hit = _INDEXES.get(key)
        if hit is not None:
            _INDEXES.move_to_end(key)
            return hit
        for old in [k for k in _INDEXES if k[1] == key[1] and k[:3] != key[:3]]:
            del _INDEXES[old]  # an older store of this data folder
        built = build_index(con, key[3])
        _INDEXES[key] = built
        while len(_INDEXES) > INDEX_MAX:
            _INDEXES.popitem(last=False)
        return built


def rank_texts(index: AddressIndex, q: str, limit: int) -> list[int]:
    """Return the texts matching q, best first, at most limit.

    Every typed word must start a word of the text, in any order (a word with no such
    prefix may match a near spelling, RapidFuzz ratio TYPO_MIN or more); with RELAX_MIN
    words or more one may be left over. Ties break on words matched whole, then the
    text starting with the typed words, then RapidFuzz WRatio, then text order.
    """
    from rapidfuzz import fuzz, process

    typed: list[str] = []
    for word in words(q):
        if word not in STOP_WORDS and word not in typed:
            typed.append(word)
    n = len(index.texts)
    if not typed or n == 0:
        return []
    counts = np.zeros(n, np.int16)
    whole = np.zeros(n, np.int16)
    mask = np.zeros(n, np.bool_)
    offs, post = index.tok_offs, index.tok_post
    for word in typed:
        mask[:] = False
        lo, hi = _prefix_range(index.vocab, word)
        if hi > lo:
            mask[post[offs[lo] : offs[hi]]] = True
            if index.vocab[lo] == word:
                whole[post[offs[lo] : offs[lo + 1]]] += 1
        elif word.isalpha() and len(word) >= TYPO_LEN and index.typo_words:
            near = process.extract(
                word,
                index.typo_words,
                scorer=fuzz.ratio,
                score_cutoff=TYPO_MIN,
                limit=TYPO_WORDS,
            )
            for found, _, _ in near:
                j = bisect.bisect_left(index.vocab, found)
                mask[post[offs[j] : offs[j + 1]]] = True
        counts += mask
    cand = np.flatnonzero(counts == len(typed))
    if cand.size == 0 and len(typed) >= RELAX_MIN:
        cand = np.flatnonzero(counts == len(typed) - 1)
    if cand.size == 0:
        return []
    folded = " ".join(typed)
    lo, hi = _prefix_range(index.texts, folded)
    key = whole[cand].astype(np.int64) * 2 + ((cand >= lo) & (cand < hi))
    if cand.size > CAP:
        composite = (int(key.max()) - key) * n + cand
        keep = np.argpartition(composite, CAP - 1)[:CAP]
        cand, key = cand[keep], key[keep]
    scores = process.cdist(
        [folded], [index.texts[i] for i in cand], scorer=fuzz.WRatio, dtype=np.uint8
    )[0].astype(np.int64)
    order = np.lexsort((cand, -scores, -key))
    return [int(c) for c in cand[order][:limit]]


def match_rows(index: AddressIndex, q: str, limit: int) -> list[tuple[int, bool]]:
    """Return (parcel row, found by its id) pairs for q, best first, at most limit:
    parcel-id prefix hits first for id-like text, then the address hits (one parcel
    per address first, then the further parcels of those addresses)."""
    found: list[tuple[int, bool]] = []
    taken: set[int] = set()
    if _ID_LIKE.match(q) and (fid := "".join(words(q))):
        lo, hi = _prefix_range(index.ids, fid)
        for r in index.id_rows[lo : min(hi, lo + limit)]:
            found.append((int(r), True))
            taken.add(int(r))
    if len(found) >= limit:
        return found[:limit]
    groups = [
        index.group_rows[index.group_offs[t] : index.group_offs[t + 1]]
        for t in rank_texts(index, q, limit)
    ]
    for pass_rows in ([g[:1] for g in groups], [g[1:] for g in groups]):
        for rows in pass_rows:
            for r in rows:
                if int(r) not in taken:
                    found.append((int(r), False))
                    taken.add(int(r))
                if len(found) == limit:
                    return found
    return found


def _row_label(index: AddressIndex, row: int, by_id: bool) -> str:
    pid = index.parcel_ids[row]
    t = int(index.text_of[row])
    if t < 0:
        return f"Parcel {pid}"
    size = int(index.group_offs[t + 1] - index.group_offs[t])
    label = index.labels[t]
    return f"{label} (parcel {pid})" if by_id or size > 1 else label


# Points: WGS84 to the store's metric CRS and back (pyproj transformers are not thread
# safe, so each use holds the lock), and each county tree's row to parcel id.

_PROJ_LOCK = threading.Lock()
_PROJ: dict[str, tuple[pyproj.Transformer, pyproj.Transformer]] = {}


def _projections() -> tuple[pyproj.Transformer, pyproj.Transformer]:
    crs = metric_crs()
    if crs not in _PROJ:
        _PROJ[crs] = (
            pyproj.Transformer.from_crs("EPSG:4326", crs, always_xy=True),
            pyproj.Transformer.from_crs(crs, "EPSG:4326", always_xy=True),
        )
    return _PROJ[crs]


def _to_metric(lat: float, lon: float) -> tuple[float, float]:
    with _PROJ_LOCK:
        x, y = _projections()[0].transform(lon, lat)
    return float(x), float(y)


_ROW_IDS: OrderedDict[int, tuple[CountyTree, list[str | None]]] = OrderedDict()
_ROW_IDS_LOCK = threading.Lock()


def _row_ids(t: CountyTree) -> list[str | None]:
    """The parcel id of each row of a county tree (a repeated id's later rows None)."""
    with _ROW_IDS_LOCK:
        hit = _ROW_IDS.get(id(t))
        if hit is not None and hit[0] is t:
            return hit[1]
        ids: list[str | None] = [None] * len(t.wkb)
        for pid, i in t.index.items():
            ids[i] = pid
        _ROW_IDS[id(t)] = (t, ids)
        while len(_ROW_IDS) > 4:
            _ROW_IDS.popitem(last=False)
        return ids


def _parcel_near(
    s: Settings,
    con: duckdb.DuckDBPyConnection,
    counties: Sequence[int],
    x: float,
    y: float,
) -> tuple[int, str] | None:
    """The (county, parcel id) holding the metric point x, y (the smallest such shape,
    then store order), else the nearest within NEAR_M, else None."""
    best: tuple[int, str] | None = None
    best_d = math.inf
    for county in counties:
        t = county_tree(s, con, int(county))
        rows = t.boxes.query(x - NEAR_M, y - NEAR_M, x + NEAR_M, y + NEAR_M)
        if rows.size == 0:
            continue
        shapes = t.shapes(rows)
        ids = _row_ids(t)
        inside = np.flatnonzero(shapely.intersects_xy(shapes, x, y))
        if inside.size:
            areas = shapely.area(shapes[inside])
            for k in np.lexsort((rows[inside], areas)):
                pid = ids[int(rows[inside[k]])]
                if pid is not None:
                    return int(county), pid
        far = np.nan_to_num(
            shapely.distance(shapes, shapely.points(x, y)), nan=math.inf
        )
        j = int(np.argmin(far))
        pid = ids[int(rows[j])]
        if far[j] <= NEAR_M and far[j] < best_d and pid is not None:
            best, best_d = (int(county), pid), float(far[j])
    return best


def _points(
    s: Settings, con: duckdb.DuckDBPyConnection, hits: Sequence[tuple[int, str]]
) -> list[tuple[float, float] | None]:
    """(lat, lon) of a point on each parcel's shape (None without a shape)."""
    out: list[tuple[float, float] | None] = [None] * len(hits)
    for county in sorted({c for c, _ in hits}):
        t = county_tree(s, con, county)
        spots = [
            (k, t.index.get(pid)) for k, (c, pid) in enumerate(hits) if c == county
        ]
        spots = [(k, i) for k, i in spots if i is not None]
        if not spots:
            continue
        marks = shapely.point_on_surface(t.shapes([i for _, i in spots]))
        # get_x and get_y give NaN for a missing or empty shape, left as None below.
        with _PROJ_LOCK:
            lon, lat = _projections()[1].transform(
                shapely.get_x(marks), shapely.get_y(marks)
            )
        for (k, _), a, b in zip(spots, lat, lon, strict=True):
            if math.isfinite(a) and math.isfinite(b):
                out[k] = (round(float(a), 7), round(float(b), 7))
    return out


# The loaded county shapes (the store's counties view, lon/lat degrees): which county
# a point lies in, the names a refusal gives and the geocoder's location bias.


@dataclass(frozen=True, eq=False)
class CountyShapes:
    """The counties view: FIPS codes, names and prepared shapes, in one order."""

    fips: list[str]
    names: list[str]
    shapes: Any


_SHAPES: OrderedDict[tuple[int, str, int], CountyShapes] = OrderedDict()
_SHAPES_LOCK = threading.Lock()


def county_shapes(s: Settings, con: duckdb.DuckDBPyConnection) -> CountyShapes:
    """Return the store's county shapes, read once per store generation."""
    key = _store_key(s)
    with _SHAPES_LOCK:
        hit = _SHAPES.get(key)
        if hit is not None:
            return hit
        rows = (
            con.execute(
                "SELECT county_fips, name, geometry FROM counties "
                "WHERE geometry IS NOT NULL ORDER BY county_fips"
            ).fetchall()
            if _has_view(con, "counties")
            else []
        )
        shapes = shapely.from_wkb([r[2] for r in rows], on_invalid="ignore")
        shapely.prepare(shapes)
        found = CountyShapes(
            fips=[str(r[0]) for r in rows],
            names=[str(r[1]) for r in rows],
            shapes=shapes,
        )
        for old in [k for k in _SHAPES if k[1] == key[1]]:
            del _SHAPES[old]
        _SHAPES[key] = found
        while len(_SHAPES) > INDEX_MAX:
            _SHAPES.popitem(last=False)
        return found


def _county_of(shapes: CountyShapes, lat: float, lon: float) -> int | None:
    """The position in shapes of the county holding lat, lon, else None."""
    if not shapes.fips:
        return None
    hit = np.flatnonzero(shapely.intersects_xy(shapes.shapes, lon, lat))
    return int(hit[0]) if hit.size else None


def _co_no(fips: str) -> int | None:
    return next((co for co, f in COUNTY_FIPS.items() if f == fips), None)


def _covers(shapes: CountyShapes, counties: Sequence[int]) -> str:
    names = []
    for county in sorted(counties):
        fips = COUNTY_FIPS.get(int(county))
        name = shapes.names[shapes.fips.index(fips)] if fips in shapes.fips else None
        names.append(name or f"county {county}")
    if len(names) <= 1:
        return "".join(names)
    return ", ".join(names[:-1]) + " and " + names[-1]


def _bias(shapes: CountyShapes, counties: Sequence[int]) -> tuple[float, float] | None:
    """The (lat, lon) centre of the run counties' bounds, rounded to 4 places."""
    wanted = {COUNTY_FIPS.get(int(c)) for c in counties}
    picked = [g for f, g in zip(shapes.fips, shapes.shapes, strict=True) if f in wanted]
    if not picked:
        return None
    x0, y0, x1, y1 = shapely.total_bounds(picked).tolist()
    if not all(math.isfinite(v) for v in (x0, y0, x1, y1)):
        return None
    return round((y0 + y1) / 2, 4), round((x0 + x1) / 2, 4)


def _parcel_hit(con: duckdb.DuckDBPyConnection, county: int, pid: str) -> ParcelHit:
    row = (
        con.execute(
            "SELECT phy_addr1, phy_city, phy_zipcd FROM parcel_attributes "
            "WHERE co_no = ? AND parcel_id = ? LIMIT 1",
            [county, pid],
        ).fetchone()
        if _has_view(con, "parcel_attributes")
        else None
    )
    address, city, zip_code = row if row is not None else (None, None, None)
    return ParcelHit(
        parcel_id=pid,
        co_no=county,
        county_fips=COUNTY_FIPS.get(county, ""),
        address=None if address is None else str(address),
        city=None if city is None else str(city),
        zip=None if zip_code is None else str(zip_code),
    )


def parcel_at(
    s: Settings,
    con: duckdb.DuckDBPyConnection,
    counties: Sequence[int],
    lat: float,
    lon: float,
) -> ParcelHit:
    """Return the parcel of the counties holding the WGS84 point (the smallest one),
    else the nearest within 30 m; raise 404 outside_run naming the loaded county the
    point lies in (or none), or 404 no_parcel inside a run county."""
    numbers = sorted({int(c) for c in counties})
    x, y = _to_metric(lat, lon)
    found = (
        _parcel_near(s, con, numbers, x, y)
        if math.isfinite(x) and math.isfinite(y)
        else None
    )
    if found is not None:
        return _parcel_hit(con, *found)
    shapes = county_shapes(s, con)
    here = _county_of(shapes, lat, lon)
    if not shapes.fips or (here is not None and _co_no(shapes.fips[here]) in numbers):
        raise Refusal(404, "no_parcel", NO_PARCEL_AT)
    covers = _covers(shapes, numbers)
    if here is not None:
        reason = f"This address is in {shapes.names[here]} County; this run covers"
    else:
        reason = "This address is outside the Florida counties loaded here; this run "
        reason += "covers"
    raise Refusal(404, "outside_run", f"{reason} {covers}.")


# Suggestions: the local part runs while the geocoder call is in flight on a small
# pool; the geocoder's places come after the parcels, less any that falls on one.

_POOL = ThreadPoolExecutor(max_workers=2, thread_name_prefix="b2p-geocode")


def geocoder_on(s: Settings) -> bool:
    """The geocoder runs only when B2P_GEOCODER is photon and the bind is loopback (an
    exposed workbench would send every visitor's typing to photon.komoot.io)."""
    return s.geocoder == "photon" and not exposed(s)


def _wait(future: Future[list[geocode.Place]], started: float) -> list[geocode.Place]:
    try:
        return future.result(timeout=max(0.0, started + GEO_WAIT_S - time.monotonic()))
    except TimeoutError:
        future.cancel()
        log.info("address geocoder: no answer in time; parcel suggestions only")
    except Exception as exc:  # the local part is still answered
        log.warning(
            "address geocoder unavailable (%s); parcel suggestions only",
            type(exc).__name__,
        )
    return []


def _outside(
    s: Settings,
    con: duckdb.DuckDBPyConnection,
    counties: Sequence[int],
    places: Sequence[geocode.Place],
    shapes: CountyShapes,
) -> list[tuple[AddressSuggestion, tuple[int, str] | None]]:
    """Each place as a suggestion with the run parcel it falls on (or near), else the
    loaded county it lies in."""
    out = []
    for p in places:
        x, y = _to_metric(p.lat, p.lon)
        found = _parcel_near(s, con, counties, x, y) if math.isfinite(x) else None
        if found is not None:
            co: int | None = found[0]
            fips: str | None = COUNTY_FIPS.get(found[0])
        else:
            here = _county_of(shapes, p.lat, p.lon)
            fips = None if here is None else shapes.fips[here]
            co = None if fips is None else _co_no(fips)
        hit = AddressSuggestion(
            label=p.label,
            source="geocoder",
            parcel_id=None if found is None else found[1],
            co_no=co,
            county_fips=fips,
            lat=p.lat,
            lon=p.lon,
        )
        out.append((hit, found))
    return out


def suggest(
    s: Settings,
    con: duckdb.DuckDBPyConnection,
    counties: Sequence[int],
    q: str,
    limit: int,
) -> list[AddressSuggestion]:
    """Suggest up to limit matches for the typed text q: the counties' parcels first
    (address or parcel-id prefix), then the geocoder's US places that fall on none of
    them, GEO_RESERVE slots kept for those when the parcels would fill the list."""
    numbers = sorted({int(c) for c in counties})
    text = q.strip()
    future: Future[list[geocode.Place]] | None = None
    started = time.monotonic()
    shapes: CountyShapes | None = None
    if geocoder_on(s) and len(text) >= GEO_MIN_CHARS and not _ID_LIKE.match(text):
        shapes = county_shapes(s, con)
        future = _POOL.submit(geocode.cached_search, text, _bias(shapes, numbers))
    index = address_index(s, con, numbers)
    rows = match_rows(index, text, limit)
    keys = [(int(index.co_nos[r]), index.parcel_ids[r]) for r, _ in rows]
    local = [
        AddressSuggestion(
            label=_row_label(index, r, by_id),
            source="parcel",
            parcel_id=pid,
            co_no=co,
            county_fips=COUNTY_FIPS.get(co),
            lat=None if spot is None else spot[0],
            lon=None if spot is None else spot[1],
        )
        for (r, by_id), (co, pid), spot in zip(
            rows, keys, _points(s, con, keys), strict=True
        )
    ]
    if future is None or shapes is None:
        return local
    places = _wait(future, started)
    if not places:
        return local
    try:
        outside = _outside(s, con, numbers, places, shapes)
    except Exception as exc:  # a place that cannot be placed never fails the call
        log.warning("address geocoder places skipped (%s)", type(exc).__name__)
        return local

    def fresh(kept: list[AddressSuggestion]) -> list[AddressSuggestion]:
        """The places on no kept parcel, one per run parcel (the first named)."""
        held = {(h.co_no, h.parcel_id) for h in kept}
        out = []
        for h, found in outside:
            if found is None or found not in held:
                out.append(h)
                if found is not None:
                    held.add(found)
        return out

    if local:
        # Live check 2026-11-25: with a run parcel already matching, a place outside
        # every loaded county ("2256 museu" -> museums in Iowa) is noise; drop it.
        outside = [(h, found) for h, found in outside if h.county_fips is not None]
    kept = local[: max(0, limit - min(len(fresh(local)), GEO_RESERVE))]
    return kept + fresh(kept)[: limit - len(kept)]


@router.get("/projects/{project_id}/runs/{run_id}/parcels/suggest")
def suggest_parcels(
    project_id: str,
    run_id: str,
    q: str,
    s: SettingsDep,
    limit: Annotated[int, Query(ge=1, le=LIMIT_MAX)] = LIMIT_DEFAULT,
) -> list[AddressSuggestion]:
    """Suggest parcels of the run's counties and US places while an address is typed
    (2 to 200 characters); a place from the geocoder carries the run parcel it falls
    on when there is one."""
    _, _, m = project_run(s, project_id, run_id)
    text = q.strip()
    if not Q_MIN <= len(text) <= Q_MAX:
        raise Refusal(400, "bad_request", BAD_QUERY)
    cur = _cursor(s)
    try:
        return suggest(s, cur, m.counties, text, limit)
    finally:
        cur.close()


@router.get("/projects/{project_id}/runs/{run_id}/parcels/at")
def parcel_at_point(
    project_id: str,
    run_id: str,
    s: SettingsDep,
    lat: Annotated[float, Query(ge=-90, le=90, allow_inf_nan=False)],
    lon: Annotated[float, Query(ge=-180, le=180, allow_inf_nan=False)],
) -> ParcelHit:
    """Return the run's parcel at a WGS84 point (or the nearest within 30 m); 404
    outside_run names the county a point outside the run lies in."""
    _, _, m = project_run(s, project_id, run_id)
    cur = _cursor(s)
    try:
        return parcel_at(s, cur, m.counties, lat, lon)
    finally:
        cur.close()


# The access log line of a lookup request would show the typed text (or the point):
# its query string is replaced before any handler sees the record.
_LOOKUP_QUERY = re.compile(r"(/runs/[^/?]+/parcels(?:/suggest|/at)?)\?.*$", re.DOTALL)
HIDDEN = "?(query hidden)"


class HideLookupText(logging.Filter):
    """Drops the query string of a parcel lookup path from a uvicorn access record."""

    def filter(self, record: logging.LogRecord) -> bool:
        args = record.args
        if isinstance(args, tuple) and len(args) >= 3 and isinstance(args[2], str):
            path = _LOOKUP_QUERY.sub(lambda m: m.group(1) + HIDDEN, args[2])
            if path != args[2]:
                record.args = (*args[:2], path, *args[3:])
        return True


def hide_lookup_text() -> None:
    """Put HideLookupText on the uvicorn access logger once (uvicorn's logging setup
    replaces handlers, never a logger's filters)."""
    access = logging.getLogger("uvicorn.access")
    if not any(isinstance(f, HideLookupText) for f in access.filters):
        access.addFilter(HideLookupText())
