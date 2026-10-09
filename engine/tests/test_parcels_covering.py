# These tests check that the parcel joins' polygon query (a tree of the points, each
# polygon queried once with covers) finds the same point and polygon pairs as a tree
# of the polygons queried per point with covered_by. Session 03 made them in the
# performance pass; the shapes are synthetic.
import numpy as np
import pyarrow as pa
import shapely
from b2p.parcels import _best, _covering
from b2p.store import _lookup


def _point_query(points: np.ndarray, shapes: np.ndarray) -> list[tuple[int, int]]:
    pairs = shapely.STRtree(shapes).query(points, predicate="covered_by")
    return sorted(zip(*(a.tolist() for a in pairs), strict=True))


def _shapes() -> np.ndarray:
    square = shapely.box(0, 0, 10, 10)
    holed = shapely.Polygon(
        [(20, 0), (30, 0), (30, 10), (20, 10)], [[(22, 2), (28, 2), (28, 8), (22, 8)]]
    )
    many = shapely.Point(5, 5).buffer(4, quad_segs=2000)  # 8,000 vertices
    multi = shapely.MultiPolygon([shapely.box(40, 0, 45, 5), shapely.box(45, 0, 50, 5)])
    return np.array([square, holed, many, None, multi, shapely.box(0, 0, 10, 10)])


def _points() -> np.ndarray:
    rng = np.random.default_rng(3)
    xy = rng.uniform(-2, 52, size=(4000, 2))
    edges = [(0, 5), (10, 10), (25, 2), (25, 5), (45, 2.5), (45, 5), (9, 5), (60, 60)]
    points = shapely.points(np.vstack([xy, edges]))
    points[::97] = None  # parcels without a point
    return points


def test_covering_finds_the_pairs_of_a_point_query_on_edges_holes_and_gaps() -> None:
    points, shapes = _points(), _shapes()
    point_no, shape_no = _covering(shapely.STRtree(points), shapes)
    got = list(zip(point_no.tolist(), shape_no.tolist(), strict=True))
    assert got == _point_query(points, shapes)
    assert len(got) > 400


def test_covering_returns_pairs_sorted_by_point_then_shape() -> None:
    point_no, shape_no = _covering(shapely.STRtree(_points()), _shapes())
    assert np.array_equal(np.lexsort((shape_no, point_no)), np.arange(len(point_no)))


def test_best_picks_the_first_covering_shape_by_keys_and_minus_one_outside() -> None:
    points = shapely.points([(5, 5), (25, 5), (100, 100)])
    shapes = np.array([shapely.box(0, 0, 10, 10), shapely.box(0, 0, 30, 30)])
    pairs = _covering(shapely.STRtree(points), shapes)
    assert _best(3, pairs, 2, [np.array([1, 0])]).tolist() == [1, 1, -1]
    assert _best(3, pairs, 2, [np.array([0, 1])]).tolist() == [0, 1, -1]
    assert _best(3, pairs, 0, [np.array([])]).tolist() == [-1, -1, -1]


def test_place_lookup_matches_a_point_query_with_the_lowest_geoid_first() -> None:
    points, shapes = _points(), _shapes()
    lon = [None if p is None else shapely.get_x(p) for p in points]
    lat = [None if p is None else shapely.get_y(p) for p in points]
    ids = [f"P{i:05d}" for i in range(len(points))]
    columns = {"co_no": [11] * len(ids), "parcel_id": ids, "lon": lon, "lat": lat}
    table = pa.table(columns)
    geoids = np.array([f"G{i}" for i in range(len(shapes))], dtype=object)
    got = _lookup(table, shapes, geoids)["place_geoid"].to_pylist()
    first: dict[int, int] = {}
    for p, s in _point_query(points, shapes):
        first[p] = min(first.get(p, s), s)
    assert got == [geoids[first[i]] if i in first else None for i in range(len(ids))]
