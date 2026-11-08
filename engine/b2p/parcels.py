"""This module joins the Session 03 spatial layers to parcels.

build_parcel_joins writes one row per parcel with its flood zone, nearest stop, zoning
class (verified, else proxy) and ACSC area; parcels_view.py builds the parcels view
over them. Session 03 made it from store.py's view. Session V03 made it read every
layer through datalock.layer_dir. Session V06 (ARCH-7, D-2.5) replaced the whole-county
point tree with chunks of chunk_parcels points in Hilbert order, one small tree each.
"""

import importlib.util
import shutil
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any

import numpy as np
import pyarrow as pa  # type: ignore[import-untyped]
import pyarrow.parquet as pq  # type: ignore[import-untyped]
import shapely  # type: ignore[import-untyped]
from pyproj import Transformer

from b2p import states, store
from b2p.datalock import layer_dir
from b2p.download import safe_child
from b2p.neighbours import hilbert_order
from b2p.parcels_view import ATTRIBUTES, JOINS

ONE_MILE_M = 1609.344  # 5,280 international feet of 0.3048 m
# The Session 03 plan rule, not a FEMA ranking: SFHA first, then this zone order.
FLOOD_ORDER = ("V", "VE", "A", "AE", "AH", "AO", "AR", "A99", "X", "D")
SPATIAL = ("flood-nfhl", "transit-gtfs", "zoning-verified", "zoning-proxy")
# WGS84 to the state pack metric CRS (Florida: EPSG:6439, NAD83(2011) FL GDL Albers).
_METERS = Transformer.from_crs(4326, states.metric_crs(), always_xy=True)
_NO_POINT = "no parcel point"
_NO_ZONING = "no verified class at the point and no zoning-proxy data"
_JUDGED = "proxy: confidence is a lookup judgment, not measured; basis "
_NO_PROXY = "no use code in lookup.yaml and no classed FLU polygon at the point"
_TYPES = {"co_no": pa.int16(), "sfha": pa.bool_(), "in_acsc": pa.bool_()}
_TYPES |= {"transit_dist_m": pa.float64(), "transit_within_1mi": pa.bool_()}
_TYPES |= {"zoning_confidence": pa.float64()}
Columns = dict[str, list[Any]]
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


def _transit(lon: np.ndarray, lat: np.ndarray, stops: pa.Table | None) -> Columns:
    """Nearest stop distance in metric CRS meters; NULL beyond one mile."""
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


def _verified(points: np.ndarray, tree: PointIndex, table: pa.Table | None) -> Columns:
    """Class, confidence and reason of the covering zoning polygon, all read from
    classes.yaml by its zone code at build time, so editing the table cannot split
    them (the stored zclass is not used). Classed codes only, smallest area, lowest id;
    mixed lists the classes when covering classed polygons disagree; code is the
    picked polygon's zone code (V12)."""
    keys = ("zclass", "confidence", "reason", "mixed", "code")
    if table is None:
        return {k: [None] * len(points) for k in keys}
    rule = _rule("zoning-verified")
    classes, coded = rule.load_classes(), rule.code_confidence()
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
    found = _verified(points, PointIndex(points), _part(data, "zoning-verified", co_no))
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


def _county(data: Path, path: Path, co_no: int, chunk: int | None = None) -> pa.Table:
    """Return one county's joins, one row per parcel id (its first polygon row)."""
    table = pq.read_table(path, columns=["parcel_id", "lon", "lat"])
    keep = store._first_rows(table["parcel_id"])
    lon = table["lon"].to_numpy(zero_copy_only=False)[keep].astype(float)
    lat = table["lat"].to_numpy(zero_copy_only=False)[keep].astype(float)
    ids = table["parcel_id"].take(keep).cast(pa.string()).to_pylist()
    has = np.isfinite(lon) & np.isfinite(lat)
    points = np.full(len(keep), None, dtype=object)
    points[has] = shapely.points(lon[has], lat[has])
    tree = PointIndex(points, chunk)  # shared by every polygon layer
    stops = None  # every county's stops, so a county line does not hide a stop
    if _part(data, "transit-gtfs", co_no) is not None:
        files = store.partitions(layer_dir("transit-gtfs", data))
        stops = pa.concat_tables(
            pq.read_table(f, columns=["lon", "lat"]) for f in files
        )
    flu = _part(data, "zoning-proxy", co_no)

    def proxy() -> Columns:
        uses = _use_codes(data, co_no, ids) if flu is not None else []
        return _proxy(points, tree, uses, flu)

    # The layers are joined on threads at once (GEOS, Arrow and DuckDB release the
    # GIL); results are read in the old order, so the first failure is the one raised.
    with ThreadPoolExecutor(max_workers=5) as pool:
        jobs = [
            pool.submit(proxy),
            pool.submit(_verified, points, tree, _part(data, "zoning-verified", co_no)),
            pool.submit(_flood, points, tree, _part(data, "flood-nfhl", co_no)),
            pool.submit(_transit, lon, lat, stops),
            pool.submit(_acsc, points, tree, data),
        ]
        proxied, verified, flood, transit, acsc = (job.result() for job in jobs)
    cols: Columns = {"co_no": [co_no] * len(ids), "parcel_id": ids}
    cols |= flood | transit | _zoning(verified, proxied) | acsc
    return pa.table(
        {k: pa.array(v, _TYPES.get(k, pa.string())) for k, v in cols.items()}
    )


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
            table = _county(data, path, co_no, chunk)
            (new / path.parent.name).mkdir()
            pq.write_table(table, new / path.parent.name / "part.parquet")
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
