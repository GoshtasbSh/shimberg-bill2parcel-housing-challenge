"""This file holds the parcel search and the parcel inspector: per option results, an
SVG sketch built from numbers only, and a checked model-written summary.

Session 08 made it (moved out of runs.py in the final review, with no behavior change).
The summary is dropped when it states a number the engine did not produce. Session
V28b (WP3, A1-7, A2-8) added the 2.x parcel card: the lot's chance on the run's own
draws (b2p.lot), its priced options and What changed here and why, workbench only.
"""

from __future__ import annotations

import contextlib
import dataclasses
import hashlib
import html
import json
import logging
import math
import os
import queue
import re
import stat
import threading
import unicodedata
import urllib.request
from collections import OrderedDict
from collections.abc import Mapping, Sequence
from concurrent.futures import Future
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation
from fractions import Fraction
from pathlib import Path
from typing import Annotated, Any, Literal, cast

import duckdb
import numpy as np
import pyarrow as pa  # type: ignore[import-untyped]
import pyproj
import shapely  # type: ignore[import-untyped]
from b2p.public import (
    A17_LINE,
    COUNTY_FIPS,
    DETERMINISTIC,
    RUN_OPTIONS,
    STORE,
    UNCAPPED_LABEL,
    AnswerError,
    Ask,
    AssumptionSet,
    BoxIndex,
    ChatRequest,
    DrawFrame,
    FinanceTerms,
    Level,
    ParcelResult,
    ProviderConfig,
    ProviderError,
    RunManifest,
    assumptions_hash,
    chat_provider,
    check_base_url,
    draw_frame,
    inspect_lot,
    load_assumptions,
    load_config,
    lot_changes,
    lot_facts,
    lot_outlook,
    lot_place,
    lot_run,
    metric_crs,
    navigator_provider,
)
from fastapi import APIRouter, Depends, Query, Request
from pydantic import (
    BaseModel,
    SecretStr,
    ValidationError,
)

from b2p_api import store
from b2p_api.app import (
    ApiError,
    Refusal,
    Settings,
    register_secret,
    request_secret,
    settings_of,
)
from b2p_api.projects import NO_KEY, request_key
from b2p_api.runs import cached, is_2x, project_run, read_state, scenario_of

# The card's state.json reader, kept under the name test_v28b_parcel_card plants
# (V20-implint: it was the private runs._results; runs.read_state is the public one).
_results = read_state

router = APIRouter(
    responses={
        400: {"model": ApiError},
        404: {"model": ApiError},
        409: {"model": ApiError},
        422: {"model": ApiError},
    }
)
SettingsDep = Annotated[Settings, Depends(settings_of)]

Q_MIN, Q_MAX, LIMIT_MAX = 2, 100, 50
BAD_QUERY = "The search text must be 2 to 100 characters."
NEIGHBOR_M = 30.0
NEIGHBORS_MAX = 60
VERTICES_MAX = 500
SVG_MAX = 200_000
TREES_MAX = 2
TITLE_MAX = 200
SUMMARY_PROMPT_VERSION = "summary-v1"
RECORDING_MAX = 64 * 1024
SUMMARY_TEXT_MAX = 4000
NOT_AVAILABLE = "summary not available: "
NO_MODEL_SUMMARY = NOT_AVAILABLE + "no model configured"
# V28b (lead low 2026-11-22): what a failed summary call tells the client, never the
# exception's text (an upstream message, a path, a value or a key); the detail goes to
# the server log.
CALL_FAILED = "the model call failed ({})"
ANSWER_UNREADABLE = "the model answer could not be read ({})"
TIMED_OUT = "the model did not answer in time (timed out)"
MODEL_CONFIG_REFUSED = (
    "This provider cannot be used: its address is not allowed or its settings are "
    "not valid."
)
DROPPED = (
    "The model-written summary was removed because it stated a number that is not "
    "in the engine output."
)
NOT_COMPUTED = "not computed"
OUT_OF_RANGE = "engine values out of range"
ASSUMPTIONS_CHANGED = (
    "the run's assumption set changed or cannot be read, so its draws cannot be rebuilt"
)
# V17 WP3 check: a computed row whose margin has no value (hazard.lot_atoms: a number
# not finite, millage below 0, a redevelopment option with no acquisition above 0, an
# ADU with no cost above 0); g = RLV / acquisition - 1 (AMENDMENT-A1 A1-5a row 2, team
# lead 2026-11-11) is undefined at acquisition <= 0, so no share is given.
NO_ROW_MARGIN = (
    "the model cannot read this option's margin (g = RLV / acquisition - 1 needs an "
    "acquisition above 0 and finite numbers)"
)
# V17 WP3 (ARCH-11): the inspector reads the financed margin g of the hazard path;
# a run written before V14b has no financing terms or financed columns to read it.
NO_MARGIN = (
    "the run was written before financed margins (V14b), so the inspector cannot "
    "read its margin; re-run it"
)
# Test-only urllib handlers for the summary call (a loopback stub); empty in use.
SUMMARY_HANDLERS: tuple[urllib.request.BaseHandler, ...] = ()
SUMMARY_SYSTEM = (
    "You write a short plain-language summary of one parcel's results from a housing "
    "policy engine, for a reader who is not an analyst. Use only the JSON you are "
    "given. Write every number with digits, exactly as it appears in the JSON: never "
    "round, convert to a percent, add up, or write a number as a word, and state no "
    "other number. Answer with one JSON object of the form "
    '{"summary": "<at most four sentences>"}.'
)
SUMMARY_FORMAT: dict[str, object] = {
    "type": "json_schema",
    "json_schema": {
        "name": "bill2parcel_parcel_summary",
        "schema": {
            "type": "object",
            "properties": {"summary": {"type": "string"}},
            "required": ["summary"],
            "additionalProperties": False,
        },
    },
}
_ID_LIKE = re.compile(r"^\S*\d\S*$")
log = logging.getLogger(__name__)


class ParcelHit(BaseModel):
    """One parcel found by a search."""

    parcel_id: str
    co_no: int
    county_fips: str
    address: str | None
    city: str | None
    zip: str | None


class NotComputed(BaseModel):
    """An option the engine did not compute for the parcel, with its reason."""

    option: str
    reason: str


class Summary(BaseModel):
    """The model-written summary, or why there is none."""

    text: str | None
    model_written: bool = True
    status: Literal["ok", "off", "not_available", "dropped"]
    reason: str | None
    # V28b (Q2): "host · model" of a summary written by the user's chosen provider.
    written_by: str | None = None


class LotOptionOut(BaseModel):
    """One option slot on one side: units, whether valid, share of draws g >= 0."""

    option: str
    units: float
    valid: bool
    g_positive_share: float


class LotSideOut(BaseModel):
    """One side of the lot: yearly chance, five-year homes and ADU homes, each
    before the county demand ceiling, the best option and every option slot."""

    scenario: str
    side: str
    yearly_chance: Level
    homes_5y: Level
    adu_5y: Level
    best: str | None
    options: list[LotOptionOut]
    # The run's demand-limited label of this bill scenario when the run covers only
    # the lot's county (its state row is that county's; county rows carry no demand
    # fields): the county ceiling binds in enough draws that the lot's uncapped
    # numbers overstate what the county would build. None otherwise.
    demand_limited_label: str | None = None


class OptionFactsOut(BaseModel):
    """One priced option of the lot on one side (USD; None: no number)."""

    scenario: str
    side: str
    option: str
    allowed: bool | None
    units: float | None
    value: float | None
    cost_hard_soft: float | None
    cost_fees: float | None
    cost_parking: float | None
    cost_review: float | None
    cost_total: float | None
    residual: float | None
    proxy: bool
    missing: str | None


class RuleCiteOut(BaseModel):
    rule_id: str
    clause: str
    quote: str | None


class ChangeOut(BaseModel):
    """One field the bill changes on the lot (A2-8)."""

    field: str
    today: str
    today_kind: str | None
    today_source: str | None
    bill: str
    rules: list[RuleCiteOut]
    direction: str | None


class FitLimitOut(BaseModel):
    option: str
    today: str | None
    bill: str | None


class LotChangesOut(BaseModel):
    scenario: str
    in_scope: bool
    changes: list[ChangeOut]
    fit_limits: list[FitLimitOut]


class LotPlaceOut(BaseModel):
    """The lot's store facts: zoning class and source, zoning code, acres, DOR use
    code; never an owner field."""

    county_fips: str
    zoning_class: str | None
    zoning_source: str | None
    zoning_code: str | None
    acres: float | None
    use_code: str | None


class LotCard(BaseModel):
    """The A1-7 card of a 2.x run (V28b WP3): the A1-7 line, the uncapped label,
    every side's chance, the priced options and What changed here and why."""

    line: str
    label: str
    place: LotPlaceOut | None
    sides: list[LotSideOut]
    facts: list[OptionFactsOut]
    changes: list[LotChangesOut]


class ParcelPayload(BaseModel):
    """What the parcel inspector shows: engine results, a sketch and a summary."""

    parcel_id: str
    co_no: int
    county_fips: str
    address: str | None
    scenario: str
    results: list[ParcelResult]
    not_computed: list[NotComputed]
    svg: str
    # Lead walk 2026-11-23: lon/lat (west, south, east, north) of the sketch's
    # viewBox, which is drawn in Web Mercator, so tiles go under it; None: no shape.
    map_box: list[float] | None = None
    summary: Summary | None
    label: str
    # V28b WP3: the A1-7 card of a 2.x run; None for a 1.x run.
    card: LotCard | None = None
    # Why a 2.x run's card is absent (the engine refused it, e.g. a rules file
    # changed since the run); the option results above still show.
    card_note: str | None = None


def _parcel_cursor(s: Settings) -> duckdb.DuckDBPyConnection:
    try:
        return store.store_cursor(s)
    except (OSError, duckdb.Error):
        raise Refusal(
            409, "no_store", "The parcel store is not built yet; refresh a layer first."
        ) from None


def _has_view(con: duckdb.DuckDBPyConnection, name: str) -> bool:
    sql = "SELECT 1 FROM duckdb_views() WHERE view_name = ? AND NOT internal"
    return con.execute(sql, [name]).fetchone() is not None


def _like(text: str) -> str:
    """Escape LIKE wildcards so %, _ and the escape character match literally."""
    return text.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


def _hit(row: tuple[object, ...]) -> ParcelHit:
    parcel_id, co_no, address, city, zip_code = row
    county = int(cast(int, co_no))
    return ParcelHit(
        parcel_id=str(parcel_id),
        co_no=county,
        county_fips=COUNTY_FIPS.get(county, ""),
        address=None if address is None else str(address),
        city=None if city is None else str(city),
        zip=None if zip_code is None else str(zip_code),
    )


# Team lead 2026-11-25 (an address typed in the lookup found nothing): the county file
# pads some addresses with two spaces, people type words in another order or with the
# city, and make small typos. Words are matched one by one, spaces folded, against the
# address or the city; with no match, a near spelling of the whole address is accepted.
_ADDR = "regexp_replace(upper(a.phy_addr1), '\\s+', ' ', 'g')"
_FUZZY_MIN = 0.9  # Jaro-Winkler similarity of the folded address to the folded query
_PLAIN = re.compile(r"^[A-Z0-9]+$")


def _address_rows(
    con: duckdb.DuckDBPyConnection, q: str, numbers: list[int], limit: int
) -> list[tuple[object, ...]]:
    """Address search: every word (split at spaces and commas, punctuation kept so
    LIKE wildcards and quotes match only literally) in the folded address or equal to
    the city; with no hit and plain words only, the nearest spellings."""
    words = [w for w in re.split(r"[\s,]+", q.upper()) if w]
    if not words:
        return []
    folded = " ".join(words)
    marks = ", ".join(["?"] * len(numbers))
    one = f"({_ADDR} LIKE ? ESCAPE '\\' OR upper(a.phy_city) = ?)"
    # Only "?" marks and fixed text are joined into the SQL; every value is bound.
    base = (
        "SELECT a.parcel_id, a.co_no, a.phy_addr1, a.phy_city, a.phy_zipcd "  # noqa: S608
        "FROM parcel_attributes AS a WHERE a.co_no IN (" + marks + ") "
        "AND EXISTS (SELECT 1 FROM parcel_polygons AS p "
        "WHERE p.co_no = a.co_no AND p.parcel_id = a.parcel_id) "
    )
    sql = (
        base
        + "AND "
        + " AND ".join([one] * len(words))
        + " ORDER BY NOT starts_with("
        + _ADDR
        + ", ?), "
        + _ADDR
        + ", a.parcel_id LIMIT ?"
    )
    args: list[object] = [*numbers]
    for w in words:
        args += [f"%{_like(w)}%", w]
    rows = con.execute(sql, [*args, folded, limit]).fetchall()
    if rows or not all(_PLAIN.match(w) for w in words) or folded.isdigit():
        return rows
    near = (
        base
        + "AND a.phy_addr1 IS NOT NULL AND jaro_winkler_similarity("
        + _ADDR
        + ", ?) >= ? ORDER BY jaro_winkler_similarity("
        + _ADDR
        + ", ?) DESC, a.parcel_id LIMIT ?"
    )
    return con.execute(near, [*numbers, folded, _FUZZY_MIN, folded, limit]).fetchall()


def search_parcels(
    con: duckdb.DuckDBPyConnection, q: str, counties: Sequence[int], limit: int
) -> list[ParcelHit]:
    """Find parcels of the counties by id (exact, then prefix) or by address.

    Every value is a bound parameter; LIKE wildcards in q are escaped. Text with a
    digit and no space is tried as a parcel id first, then as an address.
    """
    numbers = [int(c) for c in counties]
    if not numbers:
        return []
    marks = ", ".join(["?"] * len(numbers))
    attributes = _has_view(con, "parcel_attributes")
    rows: list[tuple[object, ...]] = []
    if _ID_LIKE.match(q):
        join = (
            "LEFT JOIN parcel_attributes AS a "
            "ON a.co_no = p.co_no AND a.parcel_id = p.parcel_id"
            if attributes
            else ""
        )
        fields = (
            "a.phy_addr1, a.phy_city, a.phy_zipcd" if attributes else "NULL, NULL, NULL"
        )
        sql = (
            f"SELECT p.parcel_id, p.co_no, {fields} FROM ("  # noqa: S608 (fixed text)
            f"SELECT parcel_id, co_no FROM parcel_polygons WHERE co_no IN ({marks}) "
            "AND parcel_id LIKE ? ESCAPE '\\' "
            "ORDER BY parcel_id <> ?, length(parcel_id), parcel_id, co_no LIMIT ?"
            f") AS p {join} "
            "ORDER BY p.parcel_id <> ?, length(p.parcel_id), p.parcel_id, p.co_no"
        )
        rows = con.execute(sql, [*numbers, _like(q) + "%", q, limit, q]).fetchall()
    if not rows and attributes:
        rows = _address_rows(con, q, numbers, limit)
    seen: set[tuple[object, object]] = set()
    hits = []
    for row in rows:
        if (row[0], row[1]) not in seen:
            seen.add((row[0], row[1]))
            hits.append(_hit(row))
    return hits


@router.get("/projects/{project_id}/runs/{run_id}/parcels")
def find_parcels(
    project_id: str,
    run_id: str,
    q: str,
    s: SettingsDep,
    limit: Annotated[int, Query(ge=1, le=LIMIT_MAX)] = 20,
) -> list[ParcelHit]:
    """Search the run's counties by parcel id or address (2 to 100 characters)."""
    _, _, m = project_run(s, project_id, run_id)
    text = q.strip()
    if not Q_MIN <= len(text) <= Q_MAX:
        raise Refusal(400, "bad_request", BAD_QUERY)
    cur = _parcel_cursor(s)
    try:
        return search_parcels(cur, text, m.counties, limit)
    finally:
        cur.close()


# The SVG sketch: per county (at most TREES_MAX, keyed by the store) the parcel shapes
# kept as WKB and a bbox index in Hilbert order (ARCH-7, Session V06), never a
# whole-county STRtree of decoded shapes; a sketch decodes only its candidates.
_DECODE_ROWS = 8192  # shapes decoded at once while the bounding boxes are measured


@dataclass(frozen=True)
class CountyTree:
    """A county's parcel shapes (WKB, store order), their ids and the box index."""

    wkb: Any
    boxes: Any
    index: dict[str, int]

    def shapes(self, rows: Any) -> Any:
        """Return the decoded shapes of these rows (None for an unreadable one)."""
        taken = self.wkb.take(pa.array(rows, pa.int64()))
        return shapely.from_wkb(
            taken.to_numpy(zero_copy_only=False), on_invalid="ignore"
        )


_TREES: OrderedDict[tuple[int, str, int, int], CountyTree] = OrderedDict()
_TREE_LOCK = threading.Lock()


def _county_tree(
    s: Settings, con: duckdb.DuckDBPyConnection, county: int
) -> CountyTree:
    data = s.data_dir.resolve()
    key = (store.store_generation, str(data), (data / STORE).stat().st_mtime_ns, county)
    with _TREE_LOCK:
        hit = _TREES.get(key)
        if hit is not None:
            _TREES.move_to_end(key)
            return hit
        for old in [k for k in _TREES if k[1] == key[1] and k[:3] != key[:3]]:
            del _TREES[old]  # an older store of this data folder
        table = con.execute(
            "SELECT parcel_id, geometry FROM parcel_polygons "
            "WHERE co_no = ? AND geometry IS NOT NULL",
            [county],
        ).to_arrow_table()
        wkb = table["geometry"].combine_chunks()
        bounds = np.full((len(wkb), 4), np.nan)
        for a in range(0, len(wkb), _DECODE_ROWS):
            part = wkb.slice(a, _DECODE_ROWS).to_numpy(zero_copy_only=False)
            bounds[a : a + len(part)] = shapely.bounds(
                shapely.from_wkb(part, on_invalid="ignore")
            )
        index: dict[str, int] = {}
        for i, parcel_id in enumerate(table["parcel_id"].to_pylist()):
            index.setdefault(str(parcel_id), i)
        found = CountyTree(wkb=wkb, boxes=BoxIndex(bounds), index=index)
        _TREES[key] = found
        while len(_TREES) > TREES_MAX:
            _TREES.popitem(last=False)
        return found


# The lead, 2026-11-25: the parcel lookup (b2p_api.lookup) reads the same cached tree.
county_tree = _county_tree


def _simplified(geom: Any) -> Any:
    """Return geom with at most VERTICES_MAX vertices (else its envelope)."""
    if shapely.get_num_coordinates(geom) <= VERTICES_MAX:
        return geom
    x0, y0, x1, y1 = geom.bounds
    tolerance = max(x1 - x0, y1 - y0, 1e-9) / 1000
    for _ in range(30):
        small = shapely.simplify(geom, tolerance, preserve_topology=False)
        if not small.is_empty and shapely.get_num_coordinates(small) <= VERTICES_MAX:
            return small
        tolerance *= 2
    return shapely.envelope(geom)


def _path_d(geom: Any, x0: float, y1: float) -> str:
    """Rings as "M x y L x y ... Z", translated to the bounds with y flipped.

    Coordinates are formatted with a fixed number format; a ring with a non-finite
    coordinate is left out, so only digits, dots and minus signs are written.
    """
    parts = []
    for ring in shapely.get_rings(shapely.get_parts(geom)):
        xy = shapely.get_coordinates(ring)
        if len(xy) < 2 or not np.isfinite(xy).all():
            continue
        points = [f"{x - x0:.2f} {y1 - y:.2f}" for x, y in xy.tolist()]
        parts.append("M " + " L ".join(points) + " Z")
    return " ".join(parts)


_XML_BAD = re.compile(r"[^\t\n\r\x20-\ud7ff\ue000-\ufffd\U00010000-\U0010ffff]")


def _title(parcel_id: str) -> str:
    return html.escape(
        _XML_BAD.sub("\N{REPLACEMENT CHARACTER}", parcel_id[:TITLE_MAX]), quote=True
    )


def _frame(bounds: tuple[float, ...]) -> tuple[float, float, float, float]:
    """The sketch's viewBox in projected metres: the shapes' bounds plus 5%."""
    x0, y0, x1, y1 = bounds
    pad = max(x1 - x0, y1 - y0, 1.0) * 0.05
    return x0 - pad, y0 - pad, x1 + pad, y1 + pad


# Lead walk 2026-11-23 (basemap): the sketch is drawn in Web Mercator, the projection
# of map tiles, from the store's metric CRS; the transformers are not thread safe.
_MERC_LOCK = threading.Lock()
_MERC: dict[str, tuple[pyproj.Transformer, pyproj.Transformer]] = {}


def _mercator() -> tuple[pyproj.Transformer, pyproj.Transformer]:
    src = metric_crs()
    if src not in _MERC:
        _MERC[src] = (
            pyproj.Transformer.from_crs(src, "EPSG:3857", always_xy=True),
            pyproj.Transformer.from_crs("EPSG:3857", "EPSG:4326", always_xy=True),
        )
    return _MERC[src]


def _to_mercator(shapes: list[tuple[str, Any]]) -> list[tuple[str, Any]]:
    fwd, _ = _mercator()

    def move(xy: np.ndarray) -> np.ndarray:
        x, y = fwd.transform(xy[:, 0], xy[:, 1])
        return np.column_stack([x, y])

    return [(kind, shapely.transform(g, move)) for kind, g in shapes]


def _lon_lat_box(frame: tuple[float, ...]) -> list[float]:
    _, back = _mercator()
    lon, lat = back.transform([frame[0], frame[2]], [frame[1], frame[3]])
    return [float(lon[0]), float(lat[0]), float(lon[1]), float(lat[1])]


def _svg(
    parcel_id: str, shapes: list[tuple[str, Any]], bounds: tuple[float, ...]
) -> str:
    x0, y0, x1, y1 = _frame(bounds)
    stroke = f"{max(x1 - x0, y1 - y0) / 250:.3f}"
    head = (
        '<svg xmlns="http://www.w3.org/2000/svg" '
        f'viewBox="0 0 {x1 - x0:.2f} {y1 - y0:.2f}" '
        'preserveAspectRatio="xMidYMid meet" role="img">'
        f"<title>{_title(parcel_id)}</title>"
    )
    # Colours fixed (the sketch is an image over a basemap, not page text): the lot in
    # teal at 35% over the map, neighbours as dark outlines.
    style = {
        "neighbor": f'fill="none" stroke="#1f2937" stroke-width="{stroke}"',
        "parcel": (
            f'fill="#0f766e" fill-opacity="0.35" stroke="#0f766e" '
            f'stroke-width="{float(stroke) * 2:.3f}" fill-rule="evenodd"'
        ),
    }
    # shapes[0] is the parcel, drawn last (on top) and always kept; neighbors are
    # nearest first and kept while the whole document stays within SVG_MAX bytes.
    paths = []
    size = len(head) + len("</svg>")
    for kind, geom in shapes:
        d = _path_d(geom, x0, y1)
        element = f'<path class="{kind}" d="{d}" {style[kind]}/>'
        if d and size + len(element) <= SVG_MAX:
            paths.append(element)
            size += len(element)
    return head + "".join(paths[1:] + paths[:1]) + "</svg>"


def parcel_svg(
    s: Settings, con: duckdb.DuckDBPyConnection, county: int, parcel_id: str
) -> str:
    """Return the SVG of parcel_sketch."""
    return parcel_sketch(s, con, county, parcel_id)[0]


def parcel_sketch(
    s: Settings, con: duckdb.DuckDBPyConnection, county: int, parcel_id: str
) -> tuple[str, list[float] | None]:
    """Return an SVG sketch of the parcel and its neighbors within 30 m (at most 60),
    built from numbers only (the parcel id is the only text, XML-escaped in <title>),
    in Web Mercator, and the lon/lat box (west, south, east, north) of its viewBox
    for the basemap; None when there is no shape to place."""
    t = _county_tree(s, con, county)
    i = t.index.get(parcel_id)
    target = None if i is None else t.shapes([i])[0]
    if target is None or target.is_empty:
        return _svg(parcel_id, [], (0.0, 0.0, 1.0, 1.0)), None
    # Candidates: boxes within NEIGHBOR_M of the parcel's box, in store order; the
    # exact test is the distance. Nearest first; equal distances keep store order.
    x0, y0, x1, y1 = target.bounds
    pad = NEIGHBOR_M
    near = t.boxes.query(x0 - pad, y0 - pad, x1 + pad, y1 + pad)
    near = near[near != i]
    found = t.shapes(near)
    keep = shapely.dwithin(found, target, NEIGHBOR_M)
    found = found[keep]
    if found.size:
        order = np.argsort(shapely.distance(found, target), kind="stable")
        found = found[order][:NEIGHBORS_MAX]
    shapes = [("parcel", _simplified(target))]
    shapes += [("neighbor", _simplified(g)) for g in found if g is not None]
    with _MERC_LOCK:
        shapes = _to_mercator(shapes)
        bounds = tuple(shapely.total_bounds([g for _, g in shapes]).tolist())
        if not all(math.isfinite(b) for b in bounds):
            return _svg(parcel_id, [], (0.0, 0.0, 1.0, 1.0)), None
        box = _lon_lat_box(_frame(bounds))
    return _svg(parcel_id, shapes, bounds), box


# Results: options.parquet rows of the parcel and, per option, the share of the run's
# own draws with margin g >= 0, read by the hazard inspector (ARCH-11, V17 WP3).

_OPTION_COLUMNS = (
    "option",
    "computed",
    "reason",
    "allowed_today",
    "allowed_under_bill",
    "feasible_today",
    "feasible_under_bill",
    "breakeven_cost_multiplier",
    "breakeven_rent_multiplier",
    "causing_rules",
)


def _det_counties(path: Path) -> tuple[int, ...]:
    return tuple(int(c) for c in json.loads(path.read_bytes())["counties"])


def options_path(folder: Path, scenario: str, county: int) -> Path | None:
    """Find <run>/deterministic/<det run>/<scenario>/options.parquet for a county by
    reading each deterministic run.json (never from the manifest output keys)."""
    for run_json in sorted((folder / DETERMINISTIC).glob("*/run.json")):
        try:
            counties = cached("det", run_json, _det_counties)
        except (OSError, ValueError, KeyError, TypeError):
            continue
        if county in counties:
            path = run_json.parent / scenario / "options.parquet"
            if path.resolve().parent.parent == run_json.parent.resolve():
                return path
    return None


# V13 D-1.36: the parcel's total_millage, so the inspector reads its own cap factor;
# a run written before V13 WP3 has no such column and reads millage 0 (its simulation
# did).
_MILLAGE = "total_millage"
# V14a (A1-5a row 5, D-1.44): the effective millage (x just / market) the draws read
# and the valuation path; a run written before V14a has neither (millage, rent cap).
_EFFECTIVE = "effective_millage"
_VALUATION = "valuation"
# V14b (D-1.17): the financed residual's terms per row (bill side) and the run's loan
# terms (run.json financing), so the inspector reads each row as the atoms do.
_FIN = ("value", "cost_hard_soft", "cost_total", "threshold")
_FINANCING = "_financing"
# V14b WP2 (D-1.18): the annual insurance and the capitalised flood and wind parts the
# value is net of (runs before WP2 have none), and run.json's per option PROXY flags.
_INS = ("insurance", "insurance_value_flood", "insurance_value_wind")
_PROXY = "_insurance_proxy"


def _option_rows(
    con: duckdb.DuckDBPyConnection, path: Path, county: int, parcel_id: str
) -> list[dict[str, Any]]:
    try:
        names = {
            str(r[0])
            for r in con.execute(
                "SELECT name FROM parquet_schema(?)", [str(path)]
            ).fetchall()
        }
        extra = (_MILLAGE, _EFFECTIVE, _VALUATION, *_FIN, *_INS)
        columns = (*_OPTION_COLUMNS, *(c for c in extra if c in names))
        sql = (
            f"SELECT {', '.join(columns)} FROM read_parquet(?) "  # noqa: S608
            "WHERE co_no = ? AND parcel_id = ?"
        )
        rows = con.execute(sql, [str(path), county, parcel_id]).fetchall()
    except duckdb.Error:
        raise Refusal(
            409, "run_unreadable", "The run's options file is missing or damaged."
        ) from None
    order = {o: i for i, o in enumerate(RUN_OPTIONS)}
    out = [dict(zip(columns, row, strict=True)) for row in rows]
    report = _run_report(path.parent.parent / "run.json")
    block = report.get("financing")
    if isinstance(block, dict) and all(c in names for c in _FIN):
        for r in out:
            r[_FINANCING] = block
    ins = report.get("insurance")
    proxy = ins.get("proxy", {}) if isinstance(ins, dict) else {}
    for r in out:
        r[_PROXY] = bool(proxy.get(str(r["option"]), False))
    return sorted(out, key=lambda r: order.get(str(r["option"]), len(order)))


def _run_report(run_json: Path) -> dict[str, Any]:
    """Return the deterministic run.json ({} when unreadable): its financing (V14b)
    and insurance (V14b WP2) blocks are read from it."""
    try:
        got = json.loads(run_json.read_bytes())
    except (OSError, ValueError):
        return {}
    return got if isinstance(got, dict) else {}


def _rule_list(value: object) -> list[str]:
    return [r for r in str(value or "").split(", ") if r]


def split_rows(
    rows: Sequence[Mapping[str, Any]], shares: Sequence[float]
) -> tuple[list[ParcelResult], list[NotComputed]]:
    """Computed rows become ParcelResult; rows not computed, or whose values the
    model refuses, go to not_computed with their reason."""
    results: list[ParcelResult] = []
    missing: list[NotComputed] = []
    for row, share in zip(rows, shares, strict=True):
        option = str(row["option"])
        if not row["computed"]:
            reason = str(row["reason"] or "").strip() or NOT_COMPUTED
            missing.append(NotComputed(option=option, reason=reason))
            continue
        if math.isnan(share):
            missing.append(NotComputed(option=option, reason=NO_ROW_MARGIN))
            continue
        try:
            results.append(
                ParcelResult(
                    parcel_id=str(row["parcel_id"]),
                    option=cast(Any, option),
                    allowed_today=row["allowed_today"],
                    allowed_under_bill=row["allowed_under_bill"],
                    feasible_today=row["feasible_today"],
                    feasible_under_bill=row["feasible_under_bill"],
                    p_profit=float(share),
                    breakeven_rent_multiplier=row["breakeven_rent_multiplier"],
                    breakeven_cost_multiplier=row["breakeven_cost_multiplier"],
                    causing_rules=_rule_list(row["causing_rules"]),
                    insurance_annual_usd=(
                        None
                        if row.get("insurance") is None
                        else float(row["insurance"])
                    ),
                    insurance_proxy=bool(row.get(_PROXY, False)),
                )
            )
        except ValidationError:
            log.warning(
                "parcel %r option %s: %s", row["parcel_id"], option, OUT_OF_RANGE
            )
            missing.append(NotComputed(option=option, reason=OUT_OF_RANGE))
    return results, missing


def _assumption_set(path: Path) -> tuple[AssumptionSet, str]:
    aset = load_assumptions(path)
    return aset, assumptions_hash(aset)


_FRAMES: OrderedDict[tuple[str, int, int], DrawFrame] = OrderedDict()
_FRAME_LOCK = threading.Lock()


def run_frame(s: Settings, m: RunManifest) -> DrawFrame | None:
    """The run's own draws (its assumption set, draws and seed), or None when the
    settings' assumption set is no longer the one the run used."""
    try:
        aset, digest = cached("aset", s.assumptions, _assumption_set)
    except (OSError, ValueError):
        return None
    if digest != m.assumptions.hash:
        return None
    key = (digest, m.draws, m.seed)
    with _FRAME_LOCK:
        frame = _FRAMES.get(key)
        if frame is None:
            try:
                frame = draw_frame(aset, m.draws, m.seed)
            except ValueError:
                return None
            _FRAMES[key] = frame
            while len(_FRAMES) > 8:
                _FRAMES.popitem(last=False)
        return frame


def parcel_results(
    s: Settings, m: RunManifest, rows: list[dict[str, Any]], parcel_id: str
) -> tuple[list[ParcelResult], list[NotComputed]]:
    """Results and not-computed options of one parcel's options rows."""
    for row in rows:
        row["parcel_id"] = parcel_id
    frame = run_frame(s, m)
    computed = [r for r in rows if r["computed"]]
    if computed and (frame is None or computed[0].get(_FINANCING) is None):
        why = ASSUMPTIONS_CHANGED if frame is None else NO_MARGIN
        missing = [NotComputed(option=str(r["option"]), reason=why) for r in computed]
        rest = [r for r in rows if not r["computed"]]
        _, others = split_rows(rest, [math.nan] * len(rest))
        return [], missing + others
    shares = [math.nan] * len(rows)
    if computed and frame is not None:
        terms = FinanceTerms.from_report(computed[0][_FINANCING])
        w0 = terms.w0
        names = [str(r["option"]) for r in computed]
        mills = np.asarray(
            [float(r.get(_EFFECTIVE, r.get(_MILLAGE)) or 0.0) for r in computed]
        )
        sale = np.asarray([r.get(_VALUATION) == "for_sale" for r in computed])

        def ins(r: Mapping[str, Any], k: str) -> float:
            return float(r.get(f"insurance_value_{k}") or 0.0)

        # The gross value and the flood and wind parts, as b2p.atoms reads a run.
        fin = np.asarray(
            [
                [
                    float(r["value"]) + (ins(r, "flood") + w0 * ins(r, "wind")),
                    float(r["cost_hard_soft"]),
                    max(float(r["cost_total"]) - float(r["cost_hard_soft"]), 0.0),
                    float(r["threshold"]),
                    ins(r, "flood"),
                    ins(r, "wind"),
                ]
                for r in computed
            ],
            dtype=np.float64,
        ).reshape(len(computed), 6)
        found = iter(inspect_lot(frame, terms, names, fin, mills, sale).tolist())
        shares = [next(found) if r["computed"] else math.nan for r in rows]
    return split_rows(rows, shares)


# The summary: engine fields only, a deadline, a number check and a cache.

_ONES = (
    "zero", "one", "two", "three", "four", "five", "six", "seven", "eight", "nine",
    "ten", "eleven", "twelve", "thirteen", "fourteen", "fifteen", "sixteen",
    "seventeen", "eighteen", "nineteen", "twenty",
)  # fmt: skip
_TENS = ("thirty", "forty", "fifty", "sixty", "seventy", "eighty", "ninety")
_SMALL: dict[str, int] = {w: n for n, w in enumerate(_ONES)}
_SMALL |= {w: 10 * n for n, w in enumerate(_TENS, 3)} | {"dozen": 12}
_SCALES = {"hundred": 100, "thousand": 10**3, "million": 10**6, "billion": 10**9}
_SCALES |= {"trillion": 10**12}
_ORDINALS = (
    "zeroth", "first", "second", "third", "fourth", "fifth", "sixth", "seventh",
    "eighth", "ninth", "tenth", "eleventh", "twelfth", "thirteenth", "fourteenth",
    "fifteenth", "sixteenth", "seventeenth", "eighteenth", "nineteenth", "twentieth",
)  # fmt: skip
_TENTHS = (
    "thirtieth", "fortieth", "fiftieth", "sixtieth", "seventieth", "eightieth",
    "ninetieth",
)  # fmt: skip
_ORDINAL: dict[str, int] = {w: n for n, w in enumerate(_ORDINALS)}
_ORDINAL |= {w: 10 * n for n, w in enumerate(_TENTHS, 3)}
_ORDINAL |= {"hundredth": 100, "thousandth": 10**3, "millionth": 10**6}
_ORDINAL |= {"billionth": 10**9}
# Fraction denominators: half, quarter and every ordinal from third, with plurals.
_DENOMINATOR: dict[str, int] = {"half": 2, "halves": 2, "quarter": 4, "quarters": 4}
_DENOMINATOR |= {w: n for w, n in _ORDINAL.items() if n >= 3}
_DENOMINATOR |= {w + "s": n for w, n in _ORDINAL.items() if n >= 3}
_MULTIPLIER = {"double": 2, "doubles": 2, "doubled": 2, "doubling": 2, "twice": 2}
_MULTIPLIER |= {"triple": 3, "triples": 3, "tripled": 3, "tripling": 3, "thrice": 3}
_MULTIPLIER |= {"treble": 3, "trebled": 3, "quadruple": 4, "quadrupled": 4}
_MULTIPLIER |= {"quintuple": 5, "quintupled": 5}
_SIGN_WORDS = ("minus", "negative")
_PERCENT_WORDS = ("percent", "pct", "percentage")
# A number (a minus sign only where no letter, digit or dot comes before it, so an id
# such as SYN-11010 keeps 11010), a European decimal such as 1,5 kept whole, a word,
# or a percent sign. Text is lowercased and its digits made ASCII first.
_TOKEN = re.compile(
    r"(?P<num>(?:(?<![\w.])[-−])?"
    r"(?:\d+,\d{1,2}(?!\d)|\d+(?:,\d{3})*(?:\.\d+)?(?:e[-+]?\d+)?))"
    r"|(?P<word>[a-z]+)|(?P<pct>%)"
)
_SPLIT_TOKEN = re.compile(
    r"(?P<num>(?:(?<![\w.])[-−])?\d+(?:\.\d+)?(?:e[-+]?\d+)?)"
    r"|(?P<word>[a-z]+)|(?P<pct>%)"
)
_JOIN_GAP = re.compile(r"[\s\-‐-―]*")
_EURO = re.compile(r"[-\u2212]?\d+,\d{1,2}")


def _ascii_digits(text: str) -> str:
    text = unicodedata.normalize("NFKC", text)
    return "".join(
        str(unicodedata.decimal(c)) if not c.isascii() and c.isdecimal() else c
        for c in text
    )


def _normal(token: str) -> str:
    try:
        number = Decimal(token.replace(",", "").replace("−", "-"))
    except InvalidOperation:
        return token
    if not number.is_finite() or abs(number.adjusted()) > 40:
        return token
    return format(number.normalize(), "f")


def _fraction(value: Fraction) -> str:
    """A terminating fraction as a normalized decimal, any other as n/d."""
    den = value.denominator
    for p in (2, 5):
        while den % p == 0:
            den //= p
    if den != 1:
        return f"{value.numerator}/{value.denominator}"
    return _normal(str(Decimal(value.numerator) / Decimal(value.denominator)))


def _tail(
    plain: str,
    tokens: list[tuple[str, str, int, int]],
    j: int,
    value: Decimal,
    shown: str,
) -> tuple[str | None, int]:
    """What follows a number at tokens[j]: a fraction, a percent or a -fold."""
    if (
        j >= len(tokens)
        or _JOIN_GAP.fullmatch(plain, tokens[j - 1][3], tokens[j][2]) is None
    ):
        return None, j
    kind, word = tokens[j][0], tokens[j][1]
    if word in _DENOMINATOR:
        return _fraction(Fraction(value) / _DENOMINATOR[word]), j + 1
    if kind == "pct" or word in _PERCENT_WORDS:
        return shown + "%", j + 1
    if word == "per" and j + 1 < len(tokens) and tokens[j + 1][1] == "cent":
        return shown + "%", j + 2
    if word == "fold":
        return "x" + shown, j + 1
    return None, j


def numbers_in(text: str, *, split_commas: bool = False) -> set[str]:
    """Every number in text, normalized, failing closed on words that state a number.

    Any script's digits read as ASCII, thousands separators are dropped (split_commas
    reads 1,200 as 1 and 200 instead), trailing zeros are removed and a minus sign is
    kept. Number words joined by spaces or hyphens read as one number (seventy-five is
    75, two thousand three hundred is 2300); a fraction (a third, three quarters) reads
    as its value, a multiplier (double, twice, twofold) as x2, a percent as 75%, and
    first and second as 1st and 2nd, so none of them passes for a payload number.
    """
    plain = _ascii_digits(text).lower()
    pattern = _SPLIT_TOKEN if split_commas else _TOKEN
    tokens = [
        (m.lastgroup or "", m.group(), m.start(), m.end())
        for m in pattern.finditer(plain)
    ]
    n = len(tokens)

    def joined(a: int, b: int) -> bool:
        return _JOIN_GAP.fullmatch(plain, tokens[a][3], tokens[b][2]) is not None

    found: set[str] = set()
    i = 0
    while i < n:
        kind, word = tokens[i][0], tokens[i][1]
        sign = 1
        if word in _SIGN_WORDS and i + 1 < n and joined(i, i + 1):
            nxt_kind, nxt = tokens[i + 1][0], tokens[i + 1][1]
            if nxt_kind == "num" or nxt in _SMALL or nxt in _SCALES:
                sign, i = -1, i + 1
                kind, word = nxt_kind, nxt
        if kind == "num" and _EURO.fullmatch(word):
            found.add(word.replace("\u2212", "-"))  # a European decimal, kept whole
            i += 1
            continue
        if word in _MULTIPLIER:
            found.add(f"x{_MULTIPLIER[word]}")
        elif word.endswith("fold") and word[:-4] in _SMALL:
            found.add(f"x{_SMALL[word[:-4]]}")
        elif word in ("first", "second"):
            found.add("1st" if word == "first" else "2nd")
        elif word in _DENOMINATOR:
            found.add(_fraction(Fraction(sign, _DENOMINATOR[word])))
        if kind != "num" and word not in _SMALL and word not in _SCALES:
            i += 1
            continue
        # A number: one digit token or number words, with the words joined to it.
        total, current, last = Decimal(0), Decimal(0), ""
        single: str | None = None
        if kind == "num":
            single = _normal(word)
            try:
                current = Decimal(word.replace(",", "").replace("\u2212", "-"))
            except InvalidOperation:
                found.add(single)
                i += 1
                continue
            last = "num"
            j = i + 1
        else:
            j = i
        while j < n and (j == i or joined(j - 1, j)):
            w = tokens[j][1] if tokens[j][0] == "word" else ""
            if w == "and" and last == "scale" and j + 1 < n and joined(j, j + 1):
                if tokens[j + 1][1] in _SMALL:
                    j += 1
                    continue
                break
            if w in _SCALES:
                if _SCALES[w] == 100:
                    current = (current or Decimal(1)) * 100
                else:
                    total, current = (
                        total + (current or Decimal(1)) * _SCALES[w],
                        Decimal(0),
                    )
                last = "scale"
            elif w in _SMALL and last in ("", "scale", "tens"):
                v = _SMALL[w]
                if last == "tens" and not 1 <= v <= 9:
                    break
                current += v
                last = "tens" if last != "tens" and v >= 20 and v % 10 == 0 else "small"
            else:
                break
            if j > i:
                single = None
            j += 1
        value = (total + current) * sign
        shown = single if single is not None and sign == 1 else _normal(str(value))
        tail, j = _tail(plain, tokens, j, value, shown)
        found.add(tail if tail is not None else shown)
        i = max(j, i + 1)
    return found


def payload_numbers(text: str) -> set[str]:
    """The numbers a summary may state: those in text read both with and without
    thousands separators, since JSON lists such as [1,200] hold two numbers."""
    return numbers_in(text) | numbers_in(text, split_commas=True)


def engine_fields(payload: ParcelPayload) -> dict[str, Any]:
    """The payload fields the engine computed: no svg, label, address or summary."""
    return {
        "parcel_id": payload.parcel_id,
        "co_no": payload.co_no,
        "county_fips": payload.county_fips,
        "scenario": payload.scenario,
        "results": [r.model_dump(mode="json") for r in payload.results],
        "not_computed": [n.model_dump(mode="json") for n in payload.not_computed],
    }


def summary_request(payload: ParcelPayload) -> ChatRequest:
    """The summary question: the system prompt and the engine fields as JSON."""
    user = json.dumps(
        engine_fields(payload),
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=False,
    )
    key = hashlib.sha256(f"{SUMMARY_PROMPT_VERSION}\n{user}".encode()).hexdigest()
    return ChatRequest(
        key=key,
        prompt_version=SUMMARY_PROMPT_VERSION,
        system=SUMMARY_SYSTEM,
        user=user,
        clause_id="summary",
        clause_sha256=key,
        response_format=SUMMARY_FORMAT,
    )


class NoRecording(ProviderError):
    """No summary recording exists for this parcel and scenario."""


def recording_name(co_no: int, parcel_id: str, scenario: str) -> str:
    """The file name of a summary recording: sha256 of "co_no/parcel_id/scenario"."""
    key = f"{co_no}/{parcel_id}/{scenario}".encode()
    return hashlib.sha256(key).hexdigest() + ".json"


def read_small(path: Path, limit: int) -> bytes:
    """Read a regular file of at most limit bytes without following a symlink."""
    fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW)
    with os.fdopen(fd, "rb") as handle:
        if not stat.S_ISREG(os.fstat(handle.fileno()).st_mode):
            raise OSError("not a regular file")
        data = handle.read(limit + 1)
    if len(data) > limit:
        raise OSError("file too large")
    return data


def replay_summaries(folder: Path) -> Ask:
    """Replay hand-made summary recordings, found by co_no, parcel id and scenario."""

    def ask(request: ChatRequest) -> dict[str, object]:
        try:
            sent = json.loads(request.user)
            key = (int(sent["co_no"]), str(sent["parcel_id"]), str(sent["scenario"]))
        except (ValueError, KeyError, TypeError):
            raise ProviderError("the summary request cannot be read") from None
        path = folder / recording_name(*key)
        if path.is_symlink():
            raise ProviderError("the summary recording is a symlink")
        if not path.exists():
            raise NoRecording("no summary recording")
        try:
            record = json.loads(read_small(path, RECORDING_MAX))
        except (OSError, ValueError):
            raise ProviderError("the summary recording cannot be read") from None
        stored = (
            (record.get("co_no"), record.get("parcel_id"), record.get("scenario"))
            if isinstance(record, dict)
            else None
        )
        answer = record.get("answer") if isinstance(record, dict) else None
        if (
            stored != key
            or not isinstance(answer, dict)
            or not record.get("produced_by")
        ):
            raise ProviderError("the summary recording does not match this parcel")
        return dict(answer)

    return ask


def _refusing(reason: str) -> Ask:
    def ask(request: ChatRequest) -> dict[str, object]:
        raise ProviderError(reason)

    return ask


def summary_ask(s: Settings) -> Ask | None:
    """NaviGator when the model is configured, else the summary recordings, or None."""
    try:
        config = load_config(env_file=s.env_file)
    except ProviderError as exc:
        if not str(exc).startswith("provider not configured"):
            return _refusing("the NaviGator model settings cannot be used")
        folder = s.summary_recordings_dir
        return replay_summaries(folder) if folder.is_dir() else None
    register_secret(config.api_key.get_secret_value())
    return navigator_provider(
        config, timeout_s=s.summary_timeout_s, handlers=SUMMARY_HANDLERS
    )


_CALLS: queue.SimpleQueue[tuple[Future[dict[str, object]], Ask, ChatRequest]] = (
    queue.SimpleQueue()
)
_POOL_LOCK = threading.Lock()
_POOL: list[threading.Thread] = []


def _call_worker() -> None:
    while True:
        future, ask, request = _CALLS.get()
        if not future.set_running_or_notify_cancel():
            continue
        try:
            future.set_result(ask(request))
        except BaseException as exc:  # handed to the waiting request
            future.set_exception(exc)


def ask_with_deadline(
    ask: Ask, request: ChatRequest, timeout_s: float
) -> dict[str, object]:
    """Ask on one of two daemon threads and wait at most timeout_s in total.

    The provider's own timeout bounds each socket step, not the whole call; past
    the deadline the call is left to finish on its thread and its answer is dropped.
    """
    with _POOL_LOCK:
        while len(_POOL) < 2:
            thread = threading.Thread(
                target=_call_worker, name="b2p-summary", daemon=True
            )
            thread.start()
            _POOL.append(thread)
    future: Future[dict[str, object]] = Future()
    _CALLS.put((future, ask, request))
    try:
        return future.result(timeout=timeout_s)
    except TimeoutError:
        future.cancel()
        raise SummaryTimeout("summary timed out") from None


class SummaryTimeout(ProviderError):
    """The summary call did not answer within the project's time limit."""


# b2p.compiler.provider's own fixed wording of a call that timed out (only matched to
# pick the fixed TIMED_OUT sentence; the message itself never reaches the client).
_PROVIDER_TIMEOUT = re.compile(r"provider at \S+ timed out")


def _not_available(reason: str) -> Summary:
    return Summary(text=None, status="not_available", reason=reason)


def _summarize(request: ChatRequest, ask: Ask, timeout_s: float) -> Summary:
    try:
        answer = ask_with_deadline(ask, request, timeout_s)
    except NoRecording:
        return _not_available(NO_MODEL_SUMMARY)
    except (ProviderError, AnswerError) as exc:
        if isinstance(exc, SummaryTimeout) or _PROVIDER_TIMEOUT.match(str(exc)):
            return _not_available(NOT_AVAILABLE + TIMED_OUT)
        # A1-2: the type only, never the text (an upstream error may hold a key or
        # a path).
        log.warning("summary call failed (%s)", type(exc).__name__)
        kind = ANSWER_UNREADABLE if isinstance(exc, AnswerError) else CALL_FAILED
        return _not_available(NOT_AVAILABLE + kind.format(type(exc).__name__))
    except Exception as exc:  # any other failure of the call is not a failed request
        log.warning("summary call failed (%s)", type(exc).__name__)
        return _not_available(NOT_AVAILABLE + "the model call failed")
    text = answer.get("summary")
    if not isinstance(text, str) or not text.strip():
        return _not_available(NOT_AVAILABLE + "the model answer held no summary")
    text = " ".join(text.split())
    if len(text) > SUMMARY_TEXT_MAX:
        return _not_available(NOT_AVAILABLE + "the model answer was too long")
    if numbers_in(text) - payload_numbers(request.user):
        return Summary(text=None, status="dropped", reason=DROPPED)
    return Summary(text=text, status="ok", reason=None)


def summarize(payload: ParcelPayload, ask: Ask, timeout_s: float) -> Summary:
    """Ask for the summary within timeout_s and drop it when it states a number that
    is not in engine_fields(payload); any failure is not_available with its reason."""
    return _summarize(summary_request(payload), ask, timeout_s)


def cached_summary(
    s: Settings,
    project_id: str,
    run_id: str,
    payload: ParcelPayload,
    ask: Ask | None,
    written_by: str | None = None,
) -> Summary:
    """The summary from the project's summaries/ cache, else asked and cached.

    The cache file name is the sha256 of run id, parcel id, scenario and request key,
    so no request text is ever part of a path. Only ok and dropped answers are kept.
    V28b (Q2): written_by ("host · model" of the user's chosen provider) joins the
    key, so one provider's summary is never served as another's; the key is never
    part of it."""
    request = summary_request(payload)
    parts: list[str] = [run_id, payload.parcel_id, payload.scenario, request.key]
    if written_by is not None:
        parts.append(written_by)
    key = json.dumps(parts)
    folder = store.project_dir(s, project_id) / "summaries"
    path = folder / (hashlib.sha256(key.encode()).hexdigest() + ".json")
    try:
        return Summary.model_validate_json(read_small(path, RECORDING_MAX))
    except (OSError, ValueError):
        pass
    if ask is None:
        return _not_available(NO_MODEL_SUMMARY)
    summary = _summarize(request, ask, s.summary_timeout_s)
    if written_by is not None:
        summary = summary.model_copy(update={"written_by": written_by})
    if summary.status in ("ok", "dropped"):
        try:
            folder.mkdir(exist_ok=True)
            store.write_json(path, summary)
        except OSError as exc:
            log.warning("summary cache not written (%s)", type(exc).__name__)
    return summary


def _no_parcel() -> Refusal:
    return Refusal(404, "no_parcel", "There is no such parcel in this run.")


def _address(con: duckdb.DuckDBPyConnection, county: int, parcel_id: str) -> str | None:
    if not _has_view(con, "parcel_attributes"):
        return None
    row = con.execute(
        "SELECT phy_addr1 FROM parcel_attributes WHERE co_no = ? AND parcel_id = ? "
        "LIMIT 1",
        [county, parcel_id],
    ).fetchone()
    return None if row is None or row[0] is None else str(row[0])


_LOT_RUNS: OrderedDict[tuple[str, tuple[int, int, int], str], Any] = OrderedDict()
_LOT_LOCK = threading.Lock()


def _lot_ctx(s: Settings, folder: Path) -> Any:
    """The run's draws for lot_outlook, built once per run folder and manifest
    state (about 0.4 s on real Alachua), at most 2 kept."""
    st = (folder / "manifest.json").stat()
    key = (str(folder), (st.st_mtime_ns, st.st_ctime_ns, st.st_ino), str(s.data_dir))
    with _LOT_LOCK:
        hit = _LOT_RUNS.get(key)
        if hit is not None:
            _LOT_RUNS.move_to_end(key)
            return hit
    ctx = lot_run(folder, s.data_dir)
    with _LOT_LOCK:
        _LOT_RUNS[key] = ctx
        while len(_LOT_RUNS) > 2:
            _LOT_RUNS.popitem(last=False)
    return ctx


def _band(b: Any) -> Level:
    """A band as the engine's Level (median, p10, p90; one model, ARCH-17)."""
    return Level(median=b.median, p10=b.p10, p90=b.p90)


CARD_REFUSALS: tuple[type[BaseException], ...] = (
    OSError,
    ValueError,
    LookupError,  # KeyError and pyarrow's ArrowKeyError
    TypeError,
    pa.ArrowException,
    duckdb.Error,
)


def lot_card(s: Settings, folder: Path, co_no: int, parcel_id: str) -> LotCard | None:
    """The A1-7 card of one lot of a 2.x run folder, or None when it is not a 2.x
    run or the lot is not in it; every engine refusal (a changed input, a missing or
    malformed run file: OSError, ValueError, LookupError, TypeError, an Arrow or
    DuckDB error) is a 409 card_refused, never a 500."""
    if not is_2x(folder):
        return None
    try:
        ctx = _lot_ctx(s, folder)
        outlook = lot_outlook(ctx, co_no, parcel_id)
        if outlook is None:
            return None
        facts = lot_facts(ctx, co_no, parcel_id) or []
        changes = lot_changes(ctx, co_no, parcel_id, s.data_dir) or []
        place = lot_place(ctx, co_no, parcel_id, s.data_dir)
    except CARD_REFUSALS as exc:
        log.warning("parcel card refused: %s", type(exc).__name__)
        raise Refusal(409, "card_refused", _sentence_of(exc)) from None
    except Exception as exc:  # noqa: BLE001
        # The card is optional: a bug in it must not hide the option results. The log
        # names the type and the failing frame (file, line), never the exception's
        # text (A1-2); the client gets the type name only.
        tb = exc.__traceback__
        while tb is not None and tb.tb_next is not None:
            tb = tb.tb_next
        at = (
            f"{Path(tb.tb_frame.f_code.co_filename).name}:{tb.tb_lineno}" if tb else "?"
        )
        log.warning("parcel card failed (%s at %s)", type(exc).__name__, at)
        raise Refusal(409, "card_refused", _sentence_of(exc)) from None
    limited = _demand_labels(folder, ctx.manifest, co_no)
    sides = [
        LotSideOut(
            scenario=x.scenario,
            side=x.side,
            yearly_chance=_band(x.p_band),
            homes_5y=_band(x.units_band),
            adu_5y=_band(x.adu_band),
            best=x.best,
            options=[LotOptionOut(**dataclasses.asdict(o)) for o in x.options],
            demand_limited_label=limited.get(x.scenario) if x.side == "bill" else None,
        )  # fmt: skip
        for x in outlook.sides.values()
    ]
    return LotCard(
        line=A17_LINE,
        label=UNCAPPED_LABEL,
        place=None if place is None else LotPlaceOut(**dataclasses.asdict(place)),
        sides=sides,
        facts=[OptionFactsOut(**dataclasses.asdict(f)) for f in facts],
        changes=[LotChangesOut.model_validate(dataclasses.asdict(c)) for c in changes],
    )


CARD_UNREADABLE = (
    "The run's files for this lot could not be read ({}), so it has no card."
)
CARD_CHANGED = (
    "The run's rules or baseline changed since the run, so this lot has no card."
)
CHANGED_MARK = "rules or baseline changed"  # b2p.lot's changed-input refusal


def _demand_labels(folder: Path, m: Any, co_no: int) -> dict[str, str]:
    """{scenario: demand-limited label} of a run whose only county is the lot's (its
    state rows are that county's); {} for a run of several counties or when the
    run's state.json cannot be read (the card then shows no label, never a wrong
    one)."""
    if [int(c) for c in m.counties] != [int(co_no)]:
        return {}
    try:
        state = _results(folder)
    except Refusal:
        return {}
    return {
        r.scenario: r.demand_limited_label
        for r in state
        if r.demand_limited_label is not None
    }


def _sentence_of(exc: BaseException) -> str:
    """An engine refusal as one sentence for the client: never the exception's text,
    which can hold a server path or a value (hosted mode, lead checker 2026-11-22).
    The engine's changed-input refusal is CARD_CHANGED; any other names only the
    error type."""
    if isinstance(exc, ValueError) and CHANGED_MARK in str(exc):
        return CARD_CHANGED
    return CARD_UNREADABLE.format(type(exc).__name__)


def chosen_summary_ask(
    s: Settings, base_url: str, model: str, key: str | None
) -> tuple[Ask, str]:
    """The summary ask of a provider the user chose (A1-2, V28b Q2) and its
    "host · model": the base url must pass check_base_url (llm_hosts.yaml, or a
    loopback model in local mode); a hosted provider needs the request's key, which
    lives only in the ask's config (a SecretStr) for this request."""
    try:
        endpoint = check_base_url(base_url)
        if not endpoint.local and not key:
            raise Refusal(409, "no_key", NO_KEY)
        config = ProviderConfig(
            base_url=base_url, model=model, api_key=SecretStr(key or "")
        )
        ask = chat_provider(
            config, timeout_s=s.summary_timeout_s, handlers=SUMMARY_HANDLERS
        )
    except ProviderError as exc:
        log.warning("summary provider refused (%s)", type(exc).__name__)  # A1-2
        raise Refusal(409, "model_config", MODEL_CONFIG_REFUSED) from None
    return ask, f"{endpoint.host} · {model}"


ProviderModel = Annotated[
    str | None,
    Query(min_length=1, max_length=200, pattern=r"^[A-Za-z0-9._:/@-]+$"),
]
ProviderUrl = Annotated[str | None, Query(max_length=200)]


@router.get("/projects/{project_id}/runs/{run_id}/parcels/{co_no}/{parcel_id:path}")
def inspect_parcel(
    project_id: str,
    run_id: str,
    co_no: int,
    parcel_id: str,
    scenario: str,
    s: SettingsDep,
    request: Request,
    summary: bool = True,
    base_url: ProviderUrl = None,
    model: ProviderModel = None,
) -> ParcelPayload:
    """One parcel of the run: per option results, a sketch and a checked summary.
    V28b (Q2): with base_url and model the summary is written by that provider with
    the key of this request's X-B2P-LLM-Key header, redacted from every log line
    while the request runs and never stored."""
    if (base_url is None) != (model is None):
        raise Refusal(400, "bad_request", BOTH_OR_NEITHER)
    key = request_key(request)
    with contextlib.ExitStack() as scope:
        if key is not None:
            scope.enter_context(request_secret(key))
        return _inspect(
            project_id, run_id, co_no, parcel_id, scenario, s, summary,
            None if base_url is None or model is None else (base_url, model, key),
        )  # fmt: skip


BOTH_OR_NEITHER = "Name both the provider base_url and the model, or neither."


def _inspect(
    project_id: str,
    run_id: str,
    co_no: int,
    parcel_id: str,
    scenario: str,
    s: Settings,
    summary: bool,
    chosen: tuple[str, str, str | None] | None,
) -> ParcelPayload:
    project, folder, m = project_run(s, project_id, run_id)
    name = scenario_of(m, scenario)
    path = options_path(folder, name, co_no) if co_no in m.counties else None
    if path is None:
        raise _no_parcel()
    cur = _parcel_cursor(s)
    try:
        rows = _option_rows(cur, path, co_no, parcel_id)
        if not rows:
            raise _no_parcel()
        results, missing = parcel_results(s, m, rows, parcel_id)
        address = _address(cur, co_no, parcel_id)
        svg, map_box = parcel_sketch(s, cur, co_no, parcel_id)
    finally:
        cur.close()
    card, card_note = None, None
    try:
        card = lot_card(s, folder, co_no, parcel_id)
    except Refusal as exc:
        if exc.error.code != "card_refused":
            raise
        card_note = exc.error.reason
    payload = ParcelPayload(
        parcel_id=parcel_id,
        co_no=co_no,
        county_fips=COUNTY_FIPS.get(co_no, ""),
        address=address,
        scenario=name,
        results=results,
        not_computed=missing,
        svg=svg,
        map_box=map_box,
        summary=None,
        label=s.label,
        card=card,
        card_note=card_note,
    )
    if not summary or not project.settings.summary_enabled:
        found = Summary(text=None, status="off", reason=None)
    elif chosen is not None:
        ask, who = chosen_summary_ask(s, *chosen)
        found = cached_summary(s, project_id, run_id, payload, ask, who)
    else:
        found = cached_summary(s, project_id, run_id, payload, summary_ask(s))
    return payload.model_copy(update={"summary": found})
