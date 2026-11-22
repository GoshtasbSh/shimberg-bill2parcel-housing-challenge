# These tests check the D-1.29 G86 point sensitivity of the parcel joins: per class and
# threshold, the count of parcels whose within flag switches when the distance is taken
# from the nearest point of the parcel boundary instead of the representative point,
# on the walk network and on the straight-line fallback. Session V22 (fix round) made
# them; every layer is synthetic, built at run time.
from pathlib import Path

import numpy as np
import pyarrow as pa
import pyarrow.parquet as pq
import pytest
import shapely
from b2p import parcels, transit_classes, walknet
from b2p.store import build_store
from pyproj import Transformer
from synth_store import write_part

LAT = 29.60  # the road runs east along this latitude from the stop
STOP = (-82.40, LAT)
TO_METRIC = Transformer.from_crs(4326, 6439, always_xy=True)
QUARTER, ONE_MILE = transit_classes.QUARTER_MILE_M, transit_classes.ONE_MILE_M


def metric(lon: float, lat: float) -> tuple[float, float]:
    x, y = TO_METRIC.transform(lon, lat)
    return float(x), float(y)


@pytest.fixture
def data(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    folder = tmp_path / "data"
    monkeypatch.setenv("B2P_DATA_DIR", str(folder))
    monkeypatch.setenv(parcels.BOUNDARY_ENV, "1")  # the opt-in pass
    road = shapely.LineString(
        np.column_stack((np.linspace(-82.40, -82.37, 151), np.full(151, LAT)))
    )
    write_part(
        folder, "roads-tiger", 11, {"geometry": pa.array([shapely.to_wkb(road)])}
    )
    x0, y0 = metric(*STOP)
    # EDGE: point 500 m north of the road, 300 m east of the stop; its south edge
    # lies on the road (point about 800 m on foot, boundary about 300 m).
    # INSIDE: a 20 m box around a point 1 km north; both measures past 1/4 mile and
    # both within one mile.
    edge = shapely.box(x0 + 250, y0, x0 + 350, y0 + 520)
    inside = shapely.box(x0 + 290, y0 + 990, x0 + 310, y0 + 1010)
    back = Transformer.from_crs(6439, 4326, always_xy=True)
    points = [back.transform(x0 + 300, y0 + 500), back.transform(x0 + 300, y0 + 1000)]
    write_part(
        folder,
        "parcels-fgio",
        11,
        {
            "co_no": pa.array([11, 11], pa.int16()),
            "parcel_id": ["EDGE", "INSIDE"],
            "lot_area_m2": [52_000.0, 400.0],
            "lon": [p[0] for p in points],
            "lat": [p[1] for p in points],
            "geometry": pa.array([shapely.to_wkb(edge), shapely.to_wkb(inside)]),
        },
    )
    write_part(
        folder,
        "transit-ntad",
        11,
        {
            "stop_id": ["S"],
            "stop_type_text": ['"Bus"'],
            "lon": [STOP[0]],
            "lat": [STOP[1]],
        },
    )
    return folder


def switches(data: Path) -> dict[tuple[str, float], int | None]:
    build_store(data)
    path = data / "store" / "parcel_joins" / "co_no=11" / parcels.SUMMARY
    rows = pq.read_table(path).to_pylist()
    return {(r["class"], r["threshold_m"]): r["switch_count"] for r in rows}


def walk(data: Path) -> dict[str, float | None]:
    path = data / "store" / "parcel_joins" / "co_no=11" / "part.parquet"
    t = pq.read_table(path, columns=["parcel_id", "walk_dist_m"]).to_pylist()
    return {r["parcel_id"]: r["walk_dist_m"] for r in t}


def test_a_parcel_whose_boundary_touches_the_road_near_the_stop_switches(
    data: Path,
) -> None:
    got = switches(data)
    dist = walk(data)
    assert dist["EDGE"] is not None and dist["EDGE"] > QUARTER  # point: out
    assert dist["INSIDE"] is not None and QUARTER < dist["INSIDE"] < ONE_MILE
    assert got[("any", QUARTER)] == 1  # EDGE only; INSIDE stays out
    assert got[("any", ONE_MILE)] == 0  # both in by either measure
    for name in ("hub", "hub_listed", "tod_major"):  # empty classes switch none
        assert got[(name, transit_classes.HALF_MILE_M)] == 0


def test_the_straight_line_fallback_counts_the_same_switch(data: Path) -> None:
    (data / "roads-tiger").rename(data / "roads-gone")
    got = switches(data)
    assert got[("any", QUARTER)] == 1 and got[("any", ONE_MILE)] == 0


def test_polygon_straight_line_never_exceeds_the_point_straight_line() -> None:
    rng = np.random.default_rng(29)
    centre = rng.uniform(0, 3000, (300, 2))
    half = rng.uniform(5, 80, (300, 2))
    shapes = shapely.box(*(centre - half).T, *(centre + half).T)
    stops = shapely.points(rng.uniform(0, 3000, (25, 2)))
    tree = shapely.STRtree(stops)
    point = parcels._straight(tree, shapely.points(centre))
    edge = parcels._straight(tree, shapes)
    both = np.isfinite(point)
    assert both.sum() > 250
    assert np.all(edge[both] <= point[both] + 1e-9)
    # With no stop inside a parcel, the polygon distance is the boundary distance.
    ring = parcels._straight(tree, shapely.boundary(shapes))
    clear = both & ~np.array([any(shapely.contains(s, stops)) for s in shapes])
    assert clear.sum() > 200
    assert np.allclose(edge[clear], ring[clear])


def test_without_stops_the_switch_counts_are_null(data: Path) -> None:
    (data / "transit-ntad").rename(data / "ntad-gone")
    got = switches(data)
    assert got and all(v is None for v in got.values())


def test_the_wkb_vertex_parser_matches_shapely_and_refuses_other_encodings() -> None:
    shapes = [
        shapely.Polygon([(0, 0), (9, 0), (9, 9)], [[(1, 1), (2, 1), (2, 2)]]),
        None,
        shapely.MultiPolygon([shapely.box(5, 5, 6, 6), shapely.box(7, 7, 8, 9)]),
        shapely.Polygon(),
        shapely.box(1, 2, 3, 4),
    ]
    wkb = pa.array([None if s is None else shapely.to_wkb(s) for s in shapes])
    found = parcels._wkb_vertices(wkb)
    assert found is not None
    xy, row = shapely.get_coordinates(np.array(shapes, object), return_index=True)
    assert np.array_equal(found[0], xy) and np.array_equal(found[1], row)
    start = np.zeros(23, bool)
    start[[0, 4, 8, 13, 18]] = True  # shell, hole, box, box, box
    assert np.array_equal(found[2], start)
    slow = parcels._shapely_vertices(wkb)  # the fallback numbers rings the same way
    assert all(np.array_equal(a, b) for a, b in zip(found, slow, strict=True))
    sliced = parcels._wkb_vertices(wkb.slice(2))
    assert sliced is not None and sliced[1].tolist() == [0] * 10 + [2] * 5
    for other in (
        shapely.to_wkb(shapely.Point(1, 2)),
        shapely.to_wkb(shapely.box(0, 0, 1, 1), byte_order=0),
        shapely.to_wkb(shapely.box(0, 0, 1, 1))[:-3],  # truncated
    ):
        assert parcels._wkb_vertices(pa.array([other])) is None


def test_a_default_build_skips_the_boundary_pass(
    data: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.delenv(parcels.BOUNDARY_ENV)
    got = switches(data)
    assert got and all(v is None for v in got.values())
    assert walk(data)["EDGE"] is not None  # the point distances are still built


def test_a_long_edge_passing_a_road_node_is_measured_at_that_node(
    tmp_path: Path,
) -> None:
    # Metric coordinates (no geo metadata, so _boundaries does not project). Roads
    # (500,-300)-(500,0) and (0,0)-(500,0)-(1000,0); stop at (500,-300). The box
    # (0,0)-(1000,800) has its nearest boundary point (500,0) on a road node 300 m
    # from the stop, while its nearest vertex is 800 m and its point (500,400) 700 m.
    path = tmp_path / "part.parquet"
    box = shapely.box(0, 0, 1000, 800)
    pq.write_table(pa.table({"geometry": [shapely.to_wkb(box)]}), path)
    bounds = parcels._boundaries(path, np.array([0]))

    lines = np.array(
        [
            shapely.LineString([(500, -300), (500, 0)]),
            shapely.LineString([(0, 0), (500, 0), (1000, 0)]),
        ],
        object,
    )
    graph = walknet.graph_from_lines(lines)
    runs = {"any": np.array([0])}
    point, edge = walknet.distance_sets(
        graph,
        np.array([500.0]),
        np.array([-300.0]),
        runs,
        [(np.array([500.0]), np.array([400.0])), (bounds.xy[:, 0], bounds.xy[:, 1])],
        ONE_MILE,
    )
    near = bounds.per_row(edge["any"])[0]
    assert point["any"][0] == pytest.approx(700.0)
    assert near <= point["any"][0]
    assert near == pytest.approx(300.0, abs=parcels.BOUNDARY_STEP_M / 2)


def test_boundary_points_lie_on_the_rings_and_shared_edges_are_cut_once(
    tmp_path: Path,
) -> None:
    # A 200 m box with a 100 m hole, and its 200 m east neighbour sharing one edge.
    holed = shapely.Polygon(
        [(0, 0), (200, 0), (200, 200), (0, 200)],
        [[(50, 50), (150, 50), (150, 150), (50, 150)]],
    )
    east = shapely.box(200, 0, 400, 200)
    path = tmp_path / "part.parquet"
    wkb = [shapely.to_wkb(holed), shapely.to_wkb(east)]
    pq.write_table(pa.table({"geometry": wkb}), path)
    bounds = parcels._boundaries(path, np.array([0, 1]))
    points = shapely.points(bounds.xy)
    rings = shapely.union_all(shapely.boundary(np.array([holed, east], object)))
    assert np.allclose(shapely.distance(points, rings), 0)  # no chord between rings
    # Distinct: 4 + 4 + 2 vertices; 25 m pieces put 7 inner points on each of the
    # 7 distinct 200 m edges (4 + 4, the shared one once) and 3 on each 100 m hole
    # edge.
    assert bounds.n_vertex == 10 and len(bounds.xy) == 10 + 7 * 7 + 4 * 3
    # The per-row minimum sees the cut points: one value low only at (200, 100).
    value = np.where(np.all(bounds.xy == (200, 100), axis=1), 1.0, 5.0)
    assert bounds.per_row(value).tolist() == [1.0, 1.0]
