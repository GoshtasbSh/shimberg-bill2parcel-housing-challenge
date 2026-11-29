"""This module joins the Session 03 spatial layers to parcels.

build_parcel_joins writes one row per parcel with its flood zone, nearest stop, zoning
class (verified, else proxy) and ACSC area; parcels_view.py builds the parcels view
over them. Session 03 made it from store.py's view. Session V03 made it read every
layer through datalock.layer_dir. Session V06 (ARCH-7, D-2.5) replaced the whole-county
point tree with chunks of chunk_parcels points in Hilbert order, one small tree each.
Session V22 (D-1.29) added the walking-network distance to transit-ntad stops over
roads-tiger (b2p.walknet) as walk_dist_m with a basis column, and in WP2 the statutory
hub and TOD major-stop classes (b2p.transit_classes) with a per-county class summary,
store/parcel_joins/co_no=NN/transit_classes.parquet. The V22 fix round kept
transit_dist_m and transit_within_1mi on the pre-V22 rule (straight-line nearest
transit-gtfs stop), so no non-Live-Local scenario output changes, and added the
D-1.29 boundary sensitivity: per class and threshold, the count of parcels whose
within flag switches when measured from the nearest point of the parcel boundary.
"""

import importlib.util
import json
import logging
import os
import shutil
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import numpy as np
import pyarrow as pa  # type: ignore[import-untyped]
import pyarrow.compute as pc  # type: ignore[import-untyped]
import pyarrow.parquet as pq  # type: ignore[import-untyped]
import shapely  # type: ignore[import-untyped]
from pyproj import CRS, Transformer

from b2p import states, store, transit_classes, walknet
from b2p.datalock import layer_dir
from b2p.download import safe_child
from b2p.neighbours import hilbert_order
from b2p.parcels_view import ATTRIBUTES, JOINS
from b2p.rules import read_yaml

ONE_MILE_M = transit_classes.ONE_MILE_M  # 5,280 international feet of 0.3048 m
log = logging.getLogger("b2p.parcels")
# The Session 03 plan rule, not a FEMA ranking: SFHA first, then this zone order.
FLOOD_ORDER = ("V", "VE", "A", "AE", "AH", "AO", "AR", "A99", "X", "D")
SPATIAL = (
    "flood-nfhl",
    "transit-gtfs",
    "transit-ntad",
    "roads-tiger",
    "zoning-verified",
    "zoning-proxy",
)
# WGS84 to the state pack metric CRS (Florida: EPSG:6439, NAD83(2011) FL GDL Albers).
_METERS = Transformer.from_crs(4326, states.metric_crs(), always_xy=True)
_NO_POINT = "no parcel point"
_NO_ZONING = "no verified class at the point and no zoning-proxy data"
_JUDGED = "proxy: confidence is a lookup judgment, not measured; basis "
# walk_dist_basis values (V22): how walk_dist_m was measured, or why it is NULL.
NETWORK = "network"
STRAIGHT = "straight-line: no roads-tiger data"  # PROXY: the old nearest stop rule
_NO_STOPS = "no transit-ntad data"
_NO_PROXY = "no use code in lookup.yaml and no classed FLU polygon at the point"
_TYPES = {"co_no": pa.int16(), "sfha": pa.bool_(), "in_acsc": pa.bool_()}
_TYPES |= {"transit_dist_m": pa.float64(), "transit_within_1mi": pa.bool_()}
_TYPES |= {"zoning_confidence": pa.float64()}
# V11e: the sides of each parcel's minimum rotated rectangle, in metres (setbacks).
_TYPES |= {"lot_width_m": pa.float64(), "lot_depth_m": pa.float64()}
# V22 WP2 (D-1.29, D-1.37): the walk and stop class columns, a stable contract for
# V23 and V27a. transit_dist_m and transit_within_1mi keep the pre-V22 rule.
_CLASS_COLUMNS = {
    "walk_dist_m": pa.float64(),
    "walk_within_1mi": pa.bool_(),
    "transit_stop_quarter_mi": pa.bool_(),
    "hub_dist_m": pa.float64(),
    "hub_listed_dist_m": pa.float64(),
    "hub_half_mi": pa.bool_(),
    "hub_listed_half_mi": pa.bool_(),
    "tod_major_dist_m": pa.float64(),
    "tod_major_half_mi": pa.bool_(),
}
_TYPES |= _CLASS_COLUMNS
_LISTED = (
    "bus transfer stations of layers/transit-ntad/hubs.yaml (statewide list NOT FOUND)"
)
# The statute's quarter mile stop is "a transit stop, as defined in the municipality's
# land development code" (s.166.04151(7)(f)1.a.); those definitions were not read, so
# the any class (every NTAD stop) is a proxy and says so (D-1.29 {any stop, none}).
_ANY = "proxy: every NTAD stop; municipal land development code definitions not read"
_HUB = "rail, tram or light rail and subway stops only (bus hubs: none sensitivity)"
SUMMARY = "transit_classes.parquet"  # beside each parcel_joins part.parquet
_SUMMARY = pa.schema(
    [
        ("co_no", pa.int16()),
        ("class", pa.string()),
        ("stop_count", pa.int64()),
        ("label", pa.string()),
        ("threshold_m", pa.float64()),
        ("switch_count", pa.int64()),
    ]
)
# The D-1.29 G86 boundary pass is opt-in (team lead, 2026-11-08, "Opt-in pass +
# optimize"): a default store build skips it and stays inside the V22 budget; set
# B2P_TRANSIT_BOUNDARY=1 to read the parcel polygons and write the switch counts. It
# is a store build setting, never a run input, and it changes no parcel column.
BOUNDARY_ENV = "B2P_TRANSIT_BOUNDARY"


def boundary_requested() -> bool:
    """True when the opt-in D-1.29 boundary sensitivity pass is asked for."""
    return os.environ.get(BOUNDARY_ENV, "").strip() == "1"


# Longest boundary piece between measured points of the D-1.29 boundary pass, metres
# (estimate: no official source sets it). The boundary distance is taken at points
# along every ring edge, not at the polygon vertices only, so a long edge that passes
# a road node is measured near that node: the error against the exact nearest
# boundary point is at most half a piece (12.5 m), well inside the 402 m to 1,609 m
# thresholds, while the number of points to snap stays a small multiple of the
# vertex count.
BOUNDARY_STEP_M = 25.0


# D-1.29 G86 point sensitivity: the (class, threshold) pairs whose within flag is
# compared between the representative point and the nearest point of the boundary.
SENSITIVITY = (
    ("any", transit_classes.QUARTER_MILE_M),
    ("any", ONE_MILE_M),
    ("hub", transit_classes.HALF_MILE_M),
    ("hub_listed", transit_classes.HALF_MILE_M),
    ("tod_major", transit_classes.HALF_MILE_M),
)
Columns = dict[str, Any]  # a list per column, or a typed pyarrow array
Pairs = tuple[np.ndarray, np.ndarray]


def _part(data: Path, layer_id: str, co_no: int) -> pa.Table | None:
    path = layer_dir(layer_id, data) / f"co_no={co_no:02d}" / "part.parquet"
    return pq.read_table(path) if path.is_file() else None


def _shapes(table: pa.Table, layer_id: str) -> np.ndarray:
    """Return the table's WKB shapes; refuse invalid ones, which the fetch repairs."""
    shapes = shapely.from_wkb(table["geometry"].to_numpy(zero_copy_only=False))
    bad = int((~shapely.is_missing(shapes) & ~shapely.is_valid(shapes)).sum())
    if bad:
        raise ValueError(f"{layer_id} holds {bad} invalid shape(s); fetch it again")
    return np.asarray(shapes)


def _pick(values: list[Any], rows: np.ndarray) -> list[Any]:
    """Return values[row] per row, None where row is -1."""
    return list(np.array([*values, None], dtype=object)[rows])


class PointIndex:
    """The parcel points of one county in Hilbert order, cut into chunks of whole
    D-4.1 blocks, with one small STRtree per chunk (ARCH-7, D-2.5).

    Points sort by the Hilbert key of their position in the pack metric CRS; a chunk
    is chunk points in that order. A shape is queried only against the chunks whose
    point box its box meets; every point is in exactly one chunk, so the pairs are
    the ones one tree of all points gives, at any chunk size.
    """

    def __init__(self, points: np.ndarray, chunk: int | None = None) -> None:
        self.points = points
        has = ~shapely.is_missing(points)
        x = np.full(len(points), np.nan)
        y = np.full(len(points), np.nan)
        if has.any():
            x[has], y[has] = _METERS.transform(
                shapely.get_x(points[has]), shapely.get_y(points[has])
            )
        order = hilbert_order(x, y)
        step = max(1, store.chunk_parcels() if chunk is None else int(chunk))
        self.chunks: list[tuple[np.ndarray, shapely.STRtree, np.ndarray]] = []
        for a in range(0, len(order), step):
            rows = np.sort(order[a : a + step])
            mine = points[rows]
            box = np.asarray(shapely.total_bounds(mine), np.float64)
            self.chunks.append((rows, shapely.STRtree(mine), box))

    def covering(self, shapes: np.ndarray) -> Pairs:
        """Return (point_no, shape_no) for every shape that covers a point, sorted by
        point, then shape. A point on an edge is inside (covers).

        Each shape is queried once per chunk it may touch and prepared, so a shape of
        many vertices (one NFHL zone holds 187,070) is indexed once per chunk instead
        of walked once per point; the pairs are the ones a point query with
        covered_by gives.
        """
        bounds = shapely.bounds(shapes) if len(shapes) else np.empty((0, 4))
        point_parts, shape_parts = [], []
        for rows, tree, box in self.chunks:
            near = np.flatnonzero(
                (bounds[:, 0] <= box[2])
                & (bounds[:, 2] >= box[0])
                & (bounds[:, 1] <= box[3])
                & (bounds[:, 3] >= box[1])
            )
            if near.size == 0:
                continue
            shape_no, point_no = tree.query(shapes[near], predicate="covers")
            point_parts.append(rows[point_no])
            shape_parts.append(near[shape_no])
        if not point_parts:
            return np.empty(0, np.int64), np.empty(0, np.int64)
        point_no = np.concatenate(point_parts).astype(np.int64)
        shape_no = np.concatenate(shape_parts).astype(np.int64)
        order = np.lexsort((shape_no, point_no))
        return point_no[order], shape_no[order]


def _covering(tree: "PointIndex | shapely.STRtree", shapes: np.ndarray) -> Pairs:
    """Return (point_no, shape_no) pairs of covering shapes, sorted by point, then
    shape; tree is a PointIndex or one STRtree of all the points."""
    if isinstance(tree, PointIndex):
        return tree.covering(shapes)
    shape_no, point_no = tree.query(shapes, predicate="covers")
    order = np.lexsort((shape_no, point_no))
    return point_no[order], shape_no[order]


def _best(n_points: int, pairs: Pairs, n: int, keys: list[Any]) -> np.ndarray:
    """Return per point the covering shape that sorts first by keys, else -1.

    keys go least significant first (np.lexsort); the row number breaks the last tie.
    """
    if n == 0:
        return np.full(n_points, -1)
    order = np.lexsort([np.arange(n), *keys])
    rank = np.empty(n, dtype=int)
    rank[order] = np.arange(n)
    point_no, shape_no = pairs
    best = np.full(n_points, n)
    np.minimum.at(best, point_no, rank[shape_no])
    return np.where(best < n, order[np.minimum(best, n - 1)], -1)


def _flood(points: np.ndarray, tree: PointIndex, table: pa.Table | None) -> Columns:
    """Flood zone by point; NULL with a reason when no point, no data or no polygon."""
    has, none = ~shapely.is_missing(points), [None] * len(points)
    if table is None:
        why = ["no flood-nfhl data for this county" if h else _NO_POINT for h in has]
        return {"flood_zone": none, "sfha": none, "flood_reason": why}
    zone = table["fld_zone"].to_pylist()
    sfha = [v == "T" for v in table["sfha_tf"].to_pylist()]
    order = [FLOOD_ORDER.index(z) if z in FLOOD_ORDER else 99 for z in zone]
    shapes = _shapes(table, "flood-nfhl")
    pairs = _covering(tree, shapes)
    best = _best(len(points), pairs, len(shapes), [order, np.logical_not(sfha)])
    outside = np.where(has, "outside every flood zone polygon", _NO_POINT)
    reason = _pick(list(outside), np.where(best >= 0, -1, np.arange(len(has))))
    return {"flood_zone": _pick(zone, best), "sfha": _pick(sfha, best)} | {
        "flood_reason": reason
    }


def _nearest_stop(lon: np.ndarray, lat: np.ndarray, stops: pa.Table | None) -> Columns:
    """Nearest stop distance in metric CRS meters; NULL beyond one mile. The pre-V22
    rule on transit-gtfs stops, kept line for line (main 09f7a02) so every
    non-Live-Local scenario output is unchanged (D-1.29 acceptance)."""
    has, none = np.isfinite(lon) & np.isfinite(lat), [None] * len(lon)
    if stops is None:
        return {"transit_dist_m": none, "transit_within_1mi": none}
    sx, sy = _METERS.transform(stops["lon"].to_numpy(), stops["lat"].to_numpy())
    px, py = _METERS.transform(lon[has], lat[has])
    (point_no, _), dist = shapely.STRtree(shapely.points(sx, sy)).query_nearest(
        shapely.points(px, py), max_distance=ONE_MILE_M, return_distance=True
    )
    near = np.full(len(lon), np.inf)
    np.minimum.at(near, np.flatnonzero(has)[point_no], dist)
    within = [
        bool(d <= ONE_MILE_M) if h else None for d, h in zip(near, has, strict=True)
    ]
    dist_m = [float(d) if w else None for d, w in zip(near, within, strict=True)]
    return {"transit_dist_m": dist_m, "transit_within_1mi": within}


@dataclass(frozen=True)
class Boundaries:
    """The boundary points of one county's parcels in the pack metric CRS, for the
    D-1.29 boundary sensitivity: xy holds the distinct polygon vertices (the first
    n_vertex rows) and then the points cut along each distinct ring edge longer than
    BOUNDARY_STEP_M (_edge_points); vertex is the distinct vertex of every parcel
    vertex and row its parcel row (sorted); edge is the distinct long edge of every
    parcel long edge and edge_row its parcel row (sorted); edge_first is where each
    distinct long edge's points start after n_vertex; has marks the parcel rows that
    have a polygon.

    Neighbouring parcels share most vertices and edges (real Alachua: 3.5 million
    polygon vertices, 0.61 million distinct), so each distinct vertex and each
    distinct edge's points are snapped once; an Arrow hash of the 16 coordinate bytes
    finds the distinct vertices in about 0.08 s."""

    xy: np.ndarray
    vertex: np.ndarray
    row: np.ndarray
    has: np.ndarray
    n_vertex: int = 0
    edge: np.ndarray = field(default_factory=lambda: np.zeros(0, np.int64))
    edge_row: np.ndarray = field(default_factory=lambda: np.zeros(0, np.int64))
    edge_first: np.ndarray = field(default_factory=lambda: np.zeros(0, np.int64))

    def per_row(self, per_point: np.ndarray) -> np.ndarray:
        """Return per parcel row the smallest value of its boundary points (inf:
        none), from one value per xy row; rows are sorted, so reduceat does it."""
        out = np.full(self.has.size, np.inf)
        if self.row.size:
            got = per_point[self.vertex]
            first = np.flatnonzero(np.r_[True, self.row[1:] != self.row[:-1]])
            out[self.row[first]] = np.minimum.reduceat(got, first)
        if self.edge.size:
            cut = np.minimum.reduceat(per_point[self.n_vertex :], self.edge_first)
            got = cut[self.edge]
            first = np.flatnonzero(np.r_[True, self.edge_row[1:] != self.edge_row[:-1]])
            at = self.edge_row[first]
            out[at] = np.minimum(out[at], np.minimum.reduceat(got, first))
        return out


def _to_metric(path: Path) -> Transformer | None:
    """The transformer from a parcels-fgio part's GeoParquet CRS to the pack metric
    CRS; None when they agree or the part has no CRS metadata (the fetch writes the
    metric CRS)."""
    meta = (pq.read_schema(path).metadata or {}).get(b"geo")
    crs = json.loads(meta)["columns"]["geometry"].get("crs") if meta else None
    if crs is None:
        return None
    source = CRS.from_user_input(crs)
    if source == CRS.from_user_input(states.metric_crs()):
        return None
    return Transformer.from_crs(source, states.metric_crs(), always_xy=True)


def _u32(data: np.ndarray, pos: np.ndarray) -> np.ndarray:
    """Little-endian uint32 at each byte position of data (uint8)."""
    p = pos.astype(np.int64)
    return (
        data[p].astype(np.int64)
        | (data[p + 1].astype(np.int64) << 8)
        | (data[p + 2].astype(np.int64) << 16)
        | (data[p + 3].astype(np.int64) << 24)
    )


def _wkb_vertices(
    wkb: pa.Array,
) -> tuple[np.ndarray, np.ndarray, np.ndarray] | None:
    """Return the x, y (n by 2) of every vertex of little-endian 2D WKB Polygon and
    MultiPolygon values, the array row of each and whether it starts a ring, in
    shapely.get_coordinates order,
    without building geometries (real Alachua: 0.08 s for 3.5 million vertices,
    against 0.25 s through shapely, which holds the GIL); None for any other value or
    a malformed one, and the caller falls back to shapely."""
    wkb = wkb.cast(pa.large_binary()) if pa.types.is_binary(wkb.type) else wkb
    n = len(wkb)
    none = np.zeros((0, 2)), np.zeros(0, np.int64), np.zeros(0, bool)
    if n == 0:
        return none
    valid, offs, buf = wkb.buffers()
    off = np.frombuffer(offs, np.int64, n + 1, wkb.offset * 8)
    data = np.frombuffer(buf, np.uint8) if buf is not None else np.zeros(0, np.uint8)
    rows = np.arange(n)
    if valid is not None:
        rows = rows[np.asarray(wkb.is_valid())]
    start, end = off[rows], off[rows + 1]
    rows, start, end = rows[end > start], start[end > start], end[end > start]
    if not rows.size:
        return none
    if np.any(end - start < 9) or np.any(data[start] != 1):
        return None
    kind = _u32(data, start + 1)
    if not np.all((kind == 3) | (kind == 6)):
        return None
    count = _u32(data, start + 5)
    polys = np.where(kind == 6, count, 0)
    rings = np.where(kind == 3, count, 0)
    cur = start + 9
    ring_row, ring_at, ring_n = [], [], []
    live = np.flatnonzero((polys > 0) | (rings > 0))
    while live.size:
        head = live[(rings[live] == 0) & (polys[live] > 0)]
        if head.size:
            c = cur[head]
            if np.any(c + 9 > end[head]) or np.any(data[c] != 1):
                return None
            if np.any(_u32(data, c + 1) != 3):
                return None
            rings[head] = _u32(data, c + 5)
            cur[head] = c + 9
            polys[head] -= 1
        ring = live[rings[live] > 0]
        if ring.size:
            c = cur[ring]
            if np.any(c + 4 > end[ring]):
                return None
            k = _u32(data, c)
            ring_row.append(ring)
            ring_at.append(c + 4)
            ring_n.append(k)
            cur[ring] = c + 4 + 16 * k
            if np.any(cur[ring] > end[ring]):
                return None
            rings[ring] -= 1
        live = live[(polys[live] > 0) | (rings[live] > 0)]
    if np.any(cur != end):
        return None
    if not ring_row:
        return none
    rr = np.concatenate(ring_row)
    at = np.concatenate(ring_at)
    k = np.concatenate(ring_n)
    order = np.argsort(at, kind="stable")  # rows ascending, rings in byte order
    rr, at, k = rr[order], at[order], k[order]
    total = int(k.sum())
    first = np.repeat(np.cumsum(k) - k, k)
    pos = np.repeat(at, k) + 16 * (np.arange(total) - first)
    # 16-byte windows of the buffer, one per byte; picking a window copies a vertex.
    window = np.lib.stride_tricks.as_strided(data, (len(data) - 15, 16), (1, 1))
    xy = np.ascontiguousarray(window[pos]).view("<f8")
    start = np.zeros(total, bool)
    start[np.cumsum(k) - k] = True
    return xy, rows[np.repeat(rr, k)], start


def _shapely_vertices(wkb: pa.Array) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """_wkb_vertices for any geometry encoding, through shapely: polygon parts give
    their rings, other parts their own vertices, ordered by array row."""
    shapes = shapely.from_wkb(wkb.to_numpy(zero_copy_only=False))
    parts, part_row = shapely.get_parts(shapes, return_index=True)
    poly = shapely.get_type_id(parts) == 3
    rings, ring_part = shapely.get_rings(parts[poly], return_index=True)
    pieces = np.concatenate([rings, parts[~poly]])
    piece_row = np.concatenate([part_row[poly][ring_part], part_row[~poly]])
    order = np.argsort(piece_row, kind="stable")
    xy, piece = shapely.get_coordinates(pieces[order], return_index=True)
    return xy, piece_row[order][piece], np.r_[True, piece[1:] != piece[:-1]][: len(xy)]


def _edge_points(
    words: np.ndarray, a: np.ndarray, b: np.ndarray, step: float
) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Cut the ring edges between distinct vertices a and b (indices into words, each
    edge longer than step) into equal pieces of at most step metres
    (shapely.segmentize on the vertex arrays, no geometry built). Each distinct edge
    is cut once, from its lower vertex index, so the two parcels that share an edge
    share its points. Return the cut points (inner piece ends only: the vertices are
    already in words), the distinct edge of each input edge and each distinct edge's
    first point."""
    none = np.zeros(0, np.int64)
    if not a.size:
        return np.zeros((0, 2)), none, none
    lo = np.minimum(a, b).astype(np.int64)
    key = lo * len(words) + np.maximum(a, b)
    del lo
    uniq, edge = np.unique(key, return_inverse=True)
    lo_u, hi_u = uniq // len(words), uniq % len(words)
    du = words[hi_u] - words[lo_u]
    pieces = np.ceil(np.hypot(du[:, 0], du[:, 1]) / step).astype(np.int64)
    inner = np.maximum(pieces, 2) - 1  # at least one cut point per edge
    first = np.cumsum(inner) - inner
    at = np.repeat(np.arange(uniq.size), inner)
    k = np.arange(at.size) - first[at] + 1
    t = (k / (inner[at] + 1))[:, None]
    return words[lo_u[at]] + t * du[at], edge.ravel(), first


# Parcel polygons are read in batches through a 1 MB read buffer: real Alachua peak
# RSS +102 MB for its 57 MB WKB column, against +182 MB for one whole-column read.
_BOUNDARY_BATCH = 16_384


def _boundaries(path: Path, keep: np.ndarray) -> Boundaries:
    """Read the boundary points of the kept parcel rows (keep: sorted file rows) of
    one parcels-fgio part batch by batch, parsed from the WKB (_wkb_vertices; shapely
    for any other geometry encoding): every vertex plus points along each ring edge
    at most BOUNDARY_STEP_M apart in the metric CRS (_edge_points)."""
    parcel_of = np.full(pq.ParquetFile(path).metadata.num_rows, -1, np.int64)
    parcel_of[keep] = np.arange(keep.size)
    source = pq.ParquetFile(path, buffer_size=1 << 20, pre_buffer=False)
    coords: list[np.ndarray] = []
    rows: list[np.ndarray] = []
    starts: list[np.ndarray] = []
    offset = 0
    for batch in source.iter_batches(
        _BOUNDARY_BATCH, columns=["geometry"], use_threads=False
    ):
        wkb = batch.column(0)
        found = _wkb_vertices(wkb)
        if found is None:
            found = _shapely_vertices(wkb)
        xy, file_row, start = found
        row = parcel_of[file_row + offset]
        offset += batch.num_rows
        kept = row >= 0
        coords.append(xy[kept])
        rows.append(row[kept])
        starts.append(start[kept])  # rings are kept or dropped whole
    xy = np.concatenate(coords) if coords else np.zeros((0, 2))
    row = np.concatenate(rows) if rows else np.zeros(0, np.int64)
    # Each batch starts a ring, so concatenation keeps ring edges inside a batch.
    start = np.concatenate(starts) if starts else np.zeros(0, bool)
    del coords, rows, starts
    to = _to_metric(path)
    if to is not None:
        xy = np.column_stack(to.transform(xy[:, 0], xy[:, 1]))
    xy = np.ascontiguousarray(xy, np.float64)
    ok = np.isfinite(xy).all(axis=1)
    # A ring edge joins consecutive finite vertices of one ring; only the edges
    # longer than one piece get cut points.
    seg = np.flatnonzero(~start[1:] & ok[1:] & ok[:-1])
    del start
    d = xy[seg + 1] - xy[seg]
    seg = seg[np.hypot(d[:, 0], d[:, 1]) > BOUNDARY_STEP_M]
    del d
    every = bool(ok.all())
    vertex_row = row if every else row[ok]
    has = np.zeros(keep.size, bool)
    has[vertex_row] = True
    if not vertex_row.size:
        return Boundaries(np.zeros((0, 2)), np.zeros(0, np.int64), vertex_row, has)
    raw = pa.FixedSizeBinaryArray.from_buffers(
        pa.binary(16), len(xy), [None, pa.py_buffer(xy)]
    )
    distinct = pc.dictionary_encode(raw)
    words = np.frombuffer(
        distinct.dictionary.buffers()[1], np.float64, 2 * len(distinct.dictionary)
    ).reshape(-1, 2)
    vid = distinct.indices.to_numpy()
    del raw, distinct
    cut, edge, first = _edge_points(words, vid[seg], vid[seg + 1], BOUNDARY_STEP_M)
    # A non-finite vertex hashes to its own distinct word; it is dropped from the
    # parcel vertices, and no edge touches it.
    return Boundaries(
        np.concatenate([words, cut]),
        vid if every else vid[ok],
        vertex_row,
        has,
        len(words),
        edge,
        row[seg],
        first,
    )


def _boundary_shapes(path: Path, keep: np.ndarray) -> np.ndarray:
    """The kept parcel polygons of one part in the metric CRS (None: no polygon),
    for the straight-line fallback only (no roads-tiger data)."""
    wkb = pq.read_table(path, columns=["geometry"])["geometry"].take(keep)
    shapes = shapely.from_wkb(wkb.to_numpy(zero_copy_only=False))
    to = _to_metric(path)
    if to is not None:
        shapes = shapely.transform(
            shapes, lambda c: np.column_stack(to.transform(c[:, 0], c[:, 1]))
        )
    return np.asarray(shapes, dtype=object)


def _transit(
    lon: np.ndarray,
    lat: np.ndarray,
    stops: pa.Table | None,
    roads: pa.Table | None,
    co_no: int,
    boundary: Callable[[], Boundaries | np.ndarray] | None = None,
) -> tuple[Columns, list[dict[str, Any]]]:
    """Walking distance in metric CRS metres to the nearest stop of every class
    (b2p.transit_classes: any, hub, hub_listed, tod_major) over the county's walk
    graph (built once, b2p.walknet), NULL beyond one mile; without roads the
    straight-line nearest stop distance, labelled as a proxy in walk_dist_basis.
    A partition with no rows counts as no data (no stops, or no roads). One graph pass
    runs per distinct non-empty class (V22 WP2); the class summary is returned with
    the D-1.29 boundary switch counts. boundary returns the parcel boundary points
    (_boundaries) with roads, the polygons (_boundary_shapes) without; _county reads
    them on their own thread while the graph is built (None: counts NULL)."""
    has, none = np.isfinite(lon) & np.isfinite(lat), [None] * len(lon)
    no_point = [None if h else _NO_POINT for h in has]
    if roads is not None and roads.num_rows == 0:
        roads = None
    if stops is None or stops.num_rows == 0:
        why: list[Any] = [_NO_STOPS if h else _NO_POINT for h in has]
        cols: Columns = dict.fromkeys(_CLASS_COLUMNS, none)
        cols |= {"walk_dist_basis": why, "tod_major_basis": why}
        return cols, [_summary(co_no, c, 0, _NO_STOPS, t, None) for c, t in SENSITIVITY]

    def field(name: str) -> list[Any]:
        if name in stops.column_names:
            return list(stops[name].to_pylist())
        return [None] * stops.num_rows

    found = transit_classes.classify(
        co_no, field("stop_type_text"), field("feed_id"), field("stop_id")
    )
    runs, alias = transit_classes.distinct(found.picks)
    sx, sy = _METERS.transform(stops["lon"].to_numpy(), stops["lat"].to_numpy())
    px, py = _METERS.transform(lon[has], lat[has])
    polygon = np.zeros(len(lon), bool)  # parcel rows with a polygon
    edge: dict[str, np.ndarray] = {}
    if roads is None:
        label = STRAIGHT
        got: dict[str, np.ndarray] = {}
        shapes = None
        if boundary is not None:
            shapes = np.asarray(boundary(), dtype=object)
            polygon = ~shapely.is_missing(shapes)
        for name, picks in runs.items():
            tree = shapely.STRtree(shapely.points(sx[picks], sy[picks]))
            got[name] = _straight(tree, shapely.points(px, py))
            if shapes is not None:
                # Exact distance to the polygon: its boundary for a stop outside it,
                # 0 for a stop inside, so it never exceeds the point's distance.
                edge[name] = _straight(tree, shapes)
    else:
        label = NETWORK
        lines = shapely.from_wkb(roads["geometry"].to_numpy(zero_copy_only=False))
        graph = walknet.graph_from_lines(lines, walknet.tiger_to_metric().transform)
        found_bounds = boundary() if boundary is not None else None
        bounds = found_bounds if isinstance(found_bounds, Boundaries) else None
        vertices = bounds.xy if bounds is not None else np.zeros((0, 2))
        sets = walknet.distance_sets(
            graph,
            sx,
            sy,
            runs,
            [(px, py), (vertices[:, 0], vertices[:, 1])],
            ONE_MILE_M,
        )
        got = sets[0]
        if bounds is not None:
            polygon = bounds.has
            edge = {k: bounds.per_row(v) for k, v in sets[1].items()}
    near: dict[str, np.ndarray] = {}
    for name in transit_classes.CLASSES:
        d = np.full(len(lon), np.inf)
        if alias[name]:
            d[has] = got[alias[name]]
        near[name] = d
    within = transit_classes.within(near["any"], has, ONE_MILE_M)
    cols = {
        "walk_dist_m": _metres(near["any"]),
        "walk_within_1mi": within,
        "walk_dist_basis": [b or label for b in no_point],
        "transit_stop_quarter_mi": transit_classes.within(
            near["any"], has, transit_classes.QUARTER_MILE_M
        ),
    }
    for name in ("hub", "hub_listed", "tod_major"):
        cols[f"{name}_dist_m"] = _metres(near[name])
        cols[f"{name}_half_mi"] = transit_classes.within(
            near[name], has, transit_classes.HALF_MILE_M
        )
    cols["tod_major_basis"] = [b or found.tod_basis for b in no_point]
    labels = {
        "any": _ANY,
        "hub": _HUB,
        "tod_major": found.tod_basis,
        "hub_listed": _LISTED,
    }
    summary = []
    for name, limit in SENSITIVITY:
        switches = None
        if boundary is not None:
            # Parcels with a point and a polygon; an empty class switches none.
            both = has & polygon
            far = np.full(len(lon), np.inf)
            if alias[name]:
                far = edge[alias[name]]
            switches = int(((near[name] <= limit) != (far <= limit))[both].sum())
            log.info(
                "county %02d class %s at %.3f m: %d parcels switch from the point "
                "to the nearest boundary point",
                co_no,
                name,
                limit,
                switches,
            )
        count = found.picks[name].size
        summary.append(
            _summary(co_no, name, count, labels.get(name, ""), limit, switches)
        )
    return cols, summary


def _straight(tree: shapely.STRtree, shapes: np.ndarray) -> np.ndarray:
    """Straight-line distance of each shape to its nearest tree stop, inf past one
    mile or for a missing shape (exact for a polygon, 0 for a stop inside it)."""
    best = np.full(len(shapes), np.inf)
    (shape_no, _), dist = tree.query_nearest(
        shapes, max_distance=ONE_MILE_M, return_distance=True
    )
    np.minimum.at(best, shape_no, dist)
    return best


def _metres(dist: np.ndarray) -> pa.Array:
    """Finite distances (all within the one mile cutoff), else NULL; built from the
    array at once (a Python loop per parcel cost 0.1 s per column on Alachua)."""
    finite = np.isfinite(dist)
    return pa.array(np.where(finite, dist, 0.0), pa.float64(), mask=~finite)


def _summary(
    co_no: int, name: str, count: int, label: str, limit: float, switches: int | None
) -> dict[str, Any]:
    log.info("county %02d transit class %s: %d stops", co_no, name, count)
    return {"co_no": co_no, "class": name, "stop_count": count, "label": label} | {
        "threshold_m": limit,
        "switch_count": switches,
    }


def _verified(
    points: np.ndarray, tree: PointIndex, table: pa.Table | None, co_no: int = 11
) -> Columns:
    """Class, confidence and reason of the covering zoning polygon, all read from
    the county's class table (Alachua classes.yaml; another county its zoning-rules
    table, Step 2 E) by its zone code at build time, so editing the table cannot split
    them (the stored zclass is not used). Classed codes only, smallest area, lowest id;
    mixed lists the classes when covering classed polygons disagree; code is the
    picked polygon's zone code (V12)."""
    keys = ("zclass", "confidence", "reason", "mixed", "code")
    if table is None:
        return {k: [None] * len(points) for k in keys}
    classes, coded = _rule("zoning-verified").class_tables(co_no)
    codes = table["zone_code"].to_pylist()
    keep = [i for i, c in enumerate(codes) if c in classes]
    table, codes = table.take(pa.array(keep, pa.int64())), [codes[i] for i in keep]
    shapes = _shapes(table, "zoning-verified")
    meters = shapely.transform(
        shapes, lambda xy: np.column_stack(_METERS.transform(*xy.T))
    )
    pairs = _covering(tree, shapes)
    by = [table["objectid"].to_numpy(), shapely.area(meters)]
    best = _best(len(points), pairs, len(shapes), by)
    seen: list[set[str]] = [set() for _ in points]
    for p, s in zip(*pairs, strict=True):
        seen[p].add(classes[codes[s]])
    return {
        "zclass": _pick([classes[c] for c in codes], best),
        "confidence": _pick([coded[c][0] for c in codes], best),
        "reason": _pick([coded[c][1] for c in codes], best),
        "mixed": [", ".join(sorted(c)) if len(c) > 1 else None for c in seen],
        # V12 (D-1.40): the picked polygon's full ZONECODE; its prefix is the parcel's
        # jurisdiction (b2p.scenario).
        "code": _pick(codes, best),
    }


def _rule(layer_id: str = "zoning-proxy") -> Any:
    """Load layers/<layer_id>/fetch.py: zoning-proxy holds load_lookup and
    proxy_class, zoning-verified holds code_confidence."""
    from b2p.registry import layers_dir

    script = layers_dir() / layer_id / "fetch.py"
    name = "b2p_rule_" + layer_id.replace("-", "_")
    spec = importlib.util.spec_from_file_location(name, script)
    if spec is None or spec.loader is None or not script.is_file():
        raise ValueError(f"layers/{layer_id}/fetch.py holds a zoning rule; not found")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def layer_rule(layer_id: str) -> Any:
    """Load layers/<layer_id>/fetch.py as a module (zoning-rules: read_table)."""
    return _rule(layer_id)


def verified_code_counts(data: Path, co_no: int) -> dict[str, int]:
    """Return the parcels per full ZONECODE of one county, each parcel counted under
    the zoning-verified polygon the parcel joins pick (V12 baseline district pick);
    read-only."""
    path = layer_dir(store.LAYER_VIEWS["parcel_polygons"], data) / f"co_no={co_no:02d}"
    table = pq.read_table(path / "part.parquet", columns=["parcel_id", "lon", "lat"])
    keep = store._first_rows(table["parcel_id"])
    lon = table["lon"].to_numpy(zero_copy_only=False)[keep].astype(float)
    lat = table["lat"].to_numpy(zero_copy_only=False)[keep].astype(float)
    has = np.isfinite(lon) & np.isfinite(lat)
    points = np.full(len(keep), None, dtype=object)
    points[has] = shapely.points(lon[has], lat[has])
    found = _verified(
        points, PointIndex(points), _part(data, "zoning-verified", co_no), co_no
    )
    counts: dict[str, int] = {}
    for code in found["code"]:
        if code:
            counts[code] = counts.get(code, 0) + 1
    return counts


def _proxy(
    points: np.ndarray, tree: PointIndex, uses: list[Any], table: pa.Table | None
) -> Columns:
    """Proxy class, basis and confidence per parcel by the zoning-proxy rule."""
    keys = ("zclass", "basis", "confidence")
    if table is None:
        return {k: [None] * len(points) for k in keys}
    rule = _rule()
    lookup = rule.load_lookup()
    ids, codes = table["objectid"].to_pylist(), table["flu_l2"].to_pylist()
    flu: list[list[tuple[int, str]]] = [[] for _ in points]
    hits = _covering(tree, _shapes(table, "zoning-proxy"))
    for p, s in zip(*hits, strict=True):
        flu[p].append((ids[s], codes[s]))
    got = [rule.proxy_class(u, f, lookup) for u, f in zip(uses, flu, strict=True)]
    return {k: [g[k] for g in got] for k in keys}


def _disagree(coded: tuple[Any, Any], mixed: str | None) -> tuple[Any, Any]:
    """Return (confidence, reason) of a code, NULL first when polygons disagree."""
    if mixed is None:
        return coded
    why = f"overlapping zoning polygons disagree ({mixed})"
    return None, "; ".join(w for w in (why, coded[1]) if w)


def _zoning(found: Columns, proxy: Columns) -> Columns:
    """Verified class when there is one, else the proxy class with its confidence.

    A verified class has the confidence of its code (1.0 or NULL with a reason), and
    NULL with a reason when the classed polygons covering the point disagree. A proxy
    row keeps its lookup.yaml confidence, with a reason saying it is not measured."""
    verified = found["zclass"]
    coded = [
        _disagree((c, r), m)
        for c, r, m in zip(
            found["confidence"], found["reason"], found["mixed"], strict=True
        )
    ]
    source = [
        "verified" if v else ("proxy" if c else None)
        for v, c in zip(verified, proxy["zclass"], strict=True)
    ]
    conf = [
        c if s == "proxy" else (k[0] if s == "verified" else None)
        for c, s, k in zip(proxy["confidence"], source, coded, strict=True)
    ]
    why = [
        k[1]
        if s == "verified"
        else (_JUDGED + b if s else (_NO_PROXY if b else _NO_ZONING))
        for s, k, b in zip(source, coded, proxy["basis"], strict=True)
    ]
    return {
        "zoning_verified_class": verified,
        "zoning_code": found["code"],
        "zoning_proxy_class": proxy["zclass"],
        "zoning_proxy_basis": proxy["basis"],
        "zoning_class": [
            v or c for v, c in zip(verified, proxy["zclass"], strict=True)
        ],
        "zoning_source": source,
        "zoning_confidence": conf,
        "zoning_reason": why,
    }


def _acsc(points: np.ndarray, tree: PointIndex, data: Path) -> Columns:
    """In-area flag and name; among areas sharing a point the first name wins."""
    files = store._layer_files(data, "acsc-boundaries")
    if not files:
        return {"in_acsc": [None] * len(points), "acsc_name": [None] * len(points)}
    has = ~shapely.is_missing(points)
    table = pq.read_table(files[0], columns=["name", "geometry"])
    names = table["name"].to_pylist()
    shapes = _shapes(table, "acsc-boundaries")
    pairs = _covering(tree, shapes)
    best = _best(len(points), pairs, len(shapes), [np.array(names, dtype=str)])
    found = [bool(b >= 0) if h else None for b, h in zip(best, has, strict=True)]
    return {"in_acsc": found, "acsc_name": _pick(names, best)}


def _use_codes(data: Path, co_no: int, ids: list[str]) -> list[Any]:
    """Return each parcel's NAL use code, picked as the parcels view picks it."""
    path = layer_dir("nal-dor", data) / f"co_no={co_no:02d}" / "part.parquet"
    if not path.is_file():
        return [None] * len(ids)
    con = store.open_duckdb()
    try:
        sql = ATTRIBUTES.format(source=store._source([path]))
        found = {str(r[1]): r[2] for r in con.sql(sql).fetchall()}
    finally:
        con.close()
    return [found.get(i) for i in ids]


def _stop_fields(path: Path) -> pa.Table:
    """Read the stop point and the class fields a transit-ntad part holds."""
    names = set(pq.read_schema(path).names)
    keep = ["lon", "lat", *(c for c in _STOP_CLASS_FIELDS if c in names)]
    table = pq.read_table(path, columns=keep)
    for c in _STOP_CLASS_FIELDS:  # a part without one gets a NULL column
        if c not in names:
            table = table.append_column(c, pa.nulls(table.num_rows, pa.string()))
    for c in _STOP_CLASS_FIELDS:  # one string type, so parts concatenate
        i = table.schema.get_field_index(c)
        table = table.set_column(i, c, table[c].cast(pa.string()))
    return table.select(["lon", "lat", *_STOP_CLASS_FIELDS])


_STOP_CLASS_FIELDS = ("stop_type_text", "feed_id", "stop_id")


def _county(
    data: Path, path: Path, co_no: int, chunk: int | None = None
) -> tuple[pa.Table, pa.Table]:
    """Return one county's joins, one row per parcel id (its first polygon row), and
    its transit class summary (co_no, class, stop_count, label)."""
    table = pq.read_table(path, columns=["parcel_id", "lon", "lat"])
    keep = store._first_rows(table["parcel_id"])
    lon = table["lon"].to_numpy(zero_copy_only=False)[keep].astype(float)
    lat = table["lat"].to_numpy(zero_copy_only=False)[keep].astype(float)
    ids = table["parcel_id"].take(keep).cast(pa.string()).to_pylist()
    has = np.isfinite(lon) & np.isfinite(lat)
    points = np.full(len(keep), None, dtype=object)
    points[has] = shapely.points(lon[has], lat[has])
    tree = PointIndex(points, chunk)  # shared by every polygon layer
    gtfs = None  # every county's stops, so a county line does not hide a stop
    if _part(data, "transit-gtfs", co_no) is not None:
        gtfs = pa.concat_tables(
            pq.read_table(f, columns=["lon", "lat"])
            for f in store.partitions(layer_dir("transit-gtfs", data))
        )
    stops = None  # the same for the walk distance on transit-ntad stops
    if _part(data, "transit-ntad", co_no) is not None:
        files = store.partitions(layer_dir("transit-ntad", data))
        stops = pa.concat_tables(
            (_stop_fields(f) for f in files), promote_options="default"
        )
    road_part = layer_dir("roads-tiger", data) / f"co_no={co_no:02d}" / "part.parquet"
    roads = (
        pq.read_table(road_part, columns=["geometry"]) if road_part.is_file() else None
    )
    flu = _part(data, "zoning-proxy", co_no)

    def proxy() -> Columns:
        uses = _use_codes(data, co_no, ids) if flu is not None else []
        return _proxy(points, tree, uses, flu)

    # The layers are joined on threads at once (GEOS, Arrow and DuckDB release the
    # GIL); results are read in the old order, so the first failure is the one raised.
    with ThreadPoolExecutor(max_workers=7) as pool:
        jobs = [
            pool.submit(proxy),
            pool.submit(
                _verified, points, tree, _part(data, "zoning-verified", co_no), co_no
            ),
            pool.submit(_flood, points, tree, _part(data, "flood-nfhl", co_no)),
        ]
        nearest = pool.submit(_nearest_stop, lon, lat, gtfs)
        boundary: Callable[[], Boundaries | np.ndarray] | None = None
        # Read only with stops to measure, and only when the opt-in pass is asked for.
        if stops is not None and stops.num_rows > 0 and boundary_requested():
            empty = roads is None or roads.num_rows == 0
            read: Callable[[Path, np.ndarray], Boundaries | np.ndarray]
            read = _boundary_shapes if empty else _boundaries
            boundary = pool.submit(read, path, keep).result  # type: ignore[assignment]
        moved = pool.submit(_transit, lon, lat, stops, roads, co_no, boundary)
        last = pool.submit(_acsc, points, tree, data)
        shape = pool.submit(_lot_shape, path, keep)
        proxied, verified, flood = (job.result() for job in jobs)
        transit = nearest.result()
        walked, summary = moved.result()
        acsc = last.result()
        lot_shape, wkb, metre = shape.result()
    cols: Columns = {"co_no": [co_no] * len(ids), "parcel_id": ids}
    cols |= flood | transit | _zoning(verified, proxied) | acsc | walked | lot_shape
    # V11e WP3 rest: compatibility distances (needs the zoning codes and the shapes).
    dist = (
        np.full(len(ids), np.nan)
        if wkb is None or metre is None
        else compat_distance_m(wkb, metre, list(cols["zoning_code"]), compat_rules())
    )
    cols[COMPAT_FIELD] = pa.array(dist, pa.float64(), mask=np.isnan(dist))
    table = pa.table(
        {
            k: v if isinstance(v, pa.Array) else pa.array(v, _TYPES.get(k, pa.string()))
            for k, v in cols.items()
        }
    )
    return table, pa.Table.from_pylist(summary, schema=_SUMMARY)


def lot_dimensions(wkb: np.ndarray, metre: float) -> tuple[np.ndarray, np.ndarray]:
    """Return the short and long side of each shape's minimum rotated rectangle in
    metres (metre: the CRS axis unit in metres); NaN without a shape (V11e).

    The store has no street frontage, so width is the short side and depth the long
    one; the envelope tries both orientations (b2p.envelope.buildable_sqft).
    """
    n = len(wkb)
    width, depth = np.full(n, np.nan), np.full(n, np.nan)
    every = shapely.from_wkb(wkb)  # None stays None
    has = ~shapely.is_missing(every) & ~shapely.is_empty(every)
    if not has.any():
        return width, depth
    shapes = every[has]
    with np.errstate(divide="ignore", invalid="ignore"):
        rect = shapely.oriented_envelope(shapes)
    ring = shapely.get_exterior_ring(rect)
    ok = shapely.get_type_id(rect) == 3  # a degenerate shape gives a line or point
    a, b = np.full(len(shapes), np.nan), np.full(len(shapes), np.nan)
    if ok.any():
        xy = shapely.get_coordinates(ring[ok]).reshape(-1, 5, 2)
        a[ok] = np.hypot(*(xy[:, 1] - xy[:, 0]).T)
        b[ok] = np.hypot(*(xy[:, 2] - xy[:, 1]).T)
    width[has] = np.fmin(a, b) * metre
    depth[has] = np.fmax(a, b) * metre
    return width, depth


LOT_THREADS = min(4, os.cpu_count() or 1)

# V11e WP3 rest (lead decision "V11e WP3 rest"): Gainesville Sec. 30-4.8 applies
# "within 100 feet of any property that is in a single-family zoning district, the
# U1 district, or a designated historic district". Sec. 30-4.1 lists one residential
# single-family district, "SF Single-Family" (the others: RC, MH, RMF-5, RMF-6 to 8);
# zoning_code is the zoning-rules jurisdiction key (0103 Gainesville) plus the
# zoning-verified ZONECODE, not a DOR use code. The store holds Gainesville's SF
# district (0103SF) and no U1 code; historic district boundaries are not fetched
# (labelled in b2p.envelope.KNOWN_LIMITS), so only SF neighbours count.
# The jurisdiction and neighbour districts are read from layers/zoning-rules/
# rules.yaml (compatibility); the store keeps each covered lot's edge-to-edge
# distance in metres, so the rule's distance (and its limits) are edited there and
# applied at resolve (b2p.scenario) without a store rebuild. Neighbours farther than
# COMPAT_SEARCH_M (1 mile, a search bound for speed, not a rule: the true nearest
# distance took 8.0 s against 3.6 s for Alachua at load 33, not judged) read NULL;
# the bound is written to the parcel_joins metadata and a rule whose distance_ft is
# above it is refused (b2p.scenario.CompatibilityRule).
COMPAT_FIELD = "compat_dist_m"
COMPAT_SEARCH_M = 1609.344
COMPAT_SEARCH_KEY = b"compat_search_m"  # parcel_joins parquet metadata key
ZONING_RULES = Path(__file__).resolve().parents[2] / "layers/zoning-rules/rules.yaml"


def compat_rules(path: Path = ZONING_RULES) -> list[tuple[str, tuple[str, ...]]]:
    """Return (jurisdiction key, neighbour zone codes) per rules.yaml compatibility
    rule; none when the file or the block is absent."""
    if not path.is_file():
        return []
    raw: Any = read_yaml(path)
    return [
        (str(c["jurisdiction"]), tuple(str(x) for x in c["neighbour_codes"]))
        for c in (raw or {}).get("compatibility") or []
    ]


def compat_distance_m(
    wkb: np.ndarray,
    metre: float,
    codes: list[Any],
    rules: list[tuple[str, tuple[str, ...]]],
) -> np.ndarray:
    """Return, per shape, the edge-to-edge distance in metres to the nearest parcel
    of a neighbour district of the rule covering its jurisdiction (metre: the CRS
    axis unit in metres); NaN for a lot no rule covers, a lot in a neighbour district
    itself, no shape, or no neighbour within COMPAT_SEARCH_M."""
    n = len(wkb)
    out = np.full(n, np.nan)
    if not rules:
        return out
    code = np.array(["" if c is None else str(c) for c in codes], dtype=str)
    shapes = shapely.from_wkb(wkb)
    has = ~shapely.is_missing(shapes) & ~shapely.is_empty(shapes)
    for key, neighbours in rules:
        near_to = np.isin(code, [key + c for c in neighbours])
        mine = np.char.startswith(code, key) & ~near_to
        src, dst = np.flatnonzero(near_to & has), np.flatnonzero(mine & has)
        if not len(src) or not len(dst):
            continue
        tree = shapely.STRtree(shapes[src])
        (at, _), dist = tree.query_nearest(
            shapes[dst], max_distance=COMPAT_SEARCH_M / metre, return_distance=True
        )
        best = np.full(len(dst), np.inf)
        np.minimum.at(best, at, dist * metre)
        found = np.isfinite(best)
        out[dst[found]] = np.fmin(out[dst[found]], best[found])
    return out


def _lot_shape(
    path: Path, keep: np.ndarray
) -> tuple[Columns, np.ndarray | None, float | None]:
    """Return the lot_width_m and lot_depth_m columns of the kept polygon rows, with
    the kept WKB and the CRS unit in metres (None without a named CRS)."""
    table = pq.read_table(path, columns=["geometry"])
    geo = (table.schema.metadata or {}).get(b"geo")
    crs = json.loads(geo)["columns"]["geometry"].get("crs") if geo else None
    wkb_kept: np.ndarray | None = None
    metre_kept: float | None = None
    if crs is None:  # no named CRS, so no unit: no dimensions (setbacks not applied)
        width = depth = np.full(len(keep), np.nan)
    else:
        column = table["geometry"].combine_chunks()
        wkb = column.to_numpy(zero_copy_only=False)[keep]
        metre = CRS.from_json_dict(crs).axis_info[0].unit_conversion_factor
        wkb_kept, metre_kept = wkb, metre
        # GEOS releases the GIL: 4 slices took 0.41 s, one 0.74 s for Alachua's
        # 107,934 lots (V11e, shared Mac at load 11, not judged).
        parts = np.array_split(wkb, LOT_THREADS) if len(wkb) else [wkb]
        with ThreadPoolExecutor(max_workers=len(parts)) as pool:
            done = list(pool.map(lambda w: lot_dimensions(w, metre), parts))
        width = np.concatenate([d[0] for d in done])
        depth = np.concatenate([d[1] for d in done])
    cols: Columns = {
        "lot_width_m": pa.array(width, pa.float64(), mask=np.isnan(width)),
        "lot_depth_m": pa.array(depth, pa.float64(), mask=np.isnan(depth)),
    }
    return cols, wkb_kept, metre_kept


def build_parcel_joins(
    data: Path, ready: Callable[[], object] = lambda: None, chunk: int | None = None
) -> dict[str, int]:
    """Write store/parcel_joins/co_no=NN/part.parquet, swapped in whole once ready()
    returns (build_store waits there for the place lookup); count rows. chunk is the
    points per tree (default store.chunk_parcels()); the files are the same at any."""
    polygons = store.partitions(layer_dir(store.LAYER_VIEWS["parcel_polygons"], data))
    if not polygons:
        raise ValueError("the parcel joins need parcels-fgio data")
    new = store.scratch_folder(data, "parcel-joins-")
    counts = dict.fromkeys(("parcels", "flood_zone", "verified", "proxy"), 0)
    try:
        for path in polygons:
            co_no = int(path.parent.name.removeprefix("co_no="))
            table, summary = _county(data, path, co_no, chunk)
            (new / path.parent.name).mkdir()
            # V11e: record the compatibility search bound, so a reader knows that a
            # distance beyond it reads NULL (b2p.scenario refuses a rule above it).
            meta = dict(table.schema.metadata or {})
            meta[COMPAT_SEARCH_KEY] = repr(COMPAT_SEARCH_M).encode()
            table = table.replace_schema_metadata(meta)
            pq.write_table(table, new / path.parent.name / "part.parquet")
            pq.write_table(summary, new / path.parent.name / SUMMARY)
            source = table["zoning_source"].to_pylist()
            counts["parcels"] += table.num_rows
            counts["flood_zone"] += table.num_rows - table["flood_zone"].null_count
            counts["verified"] += source.count("verified")
            counts["proxy"] += source.count("proxy")
        ready()
        store.swap_in(new, safe_child(data, JOINS))
    finally:
        shutil.rmtree(new, ignore_errors=True)
    return counts
