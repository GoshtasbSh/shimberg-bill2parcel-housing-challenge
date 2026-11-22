# These tests check the walking-network distance of b2p.walknet (D-1.29, FI-9): the
# super-source snap leg of each stop, the cutoff on the total, the network distance is
# never below the straight line, and the component-aware snaps of the V22 fix round (a
# stop skips a fragment under MIN_COMPONENT_NODES, a parcel skips a component with no
# stop). Session V22 made them; every graph is synthetic, in metres, built at run time.
import math

import numpy as np
import pytest
import shapely
from b2p import walknet

CUTOFFS = (402.336, 804.672, 1609.344)  # quarter, half and one mile in metres


def graph(*lines: list[tuple[float, float]]) -> walknet.WalkGraph:
    return walknet.graph_from_lines(np.array([shapely.LineString(c) for c in lines]))


def dist(
    g: walknet.WalkGraph,
    stops: list[tuple[float, float]],
    points: list[tuple[float, float]],
    cutoff: float = walknet.CUTOFF_M,
    classes: dict[str, list[int]] | None = None,
) -> dict[str, np.ndarray]:
    sx, sy = np.array(stops, float).reshape(-1, 2).T
    px, py = np.array(points, float).reshape(-1, 2).T
    picks = classes or {"any": list(range(len(stops)))}
    return walknet.distances(
        g,
        sx,
        sy,
        {k: np.array(v, np.int64) for k, v in picks.items()},
        px,
        py,
        cutoff,
    )


def test_graph_nodes_are_shared_vertices_and_edges_are_segment_lengths() -> None:
    g = graph([(0, 0), (300, 0), (300, 400)], [(300, 400), (0, 400)])
    assert g.n_nodes == 4 and g.n_edges == 3
    assert sorted(g.weights.tolist()) == sorted([300.0, 300.0, 400.0, 400.0, 300, 300])


def test_a_duplicate_segment_keeps_its_shorter_length_once() -> None:
    g = graph([(0, 0), (100, 0)], [(100, 0), (0, 0)], [(0, 0), (100, 0)])
    assert g.n_edges == 1


def test_a_stop_far_off_the_network_adds_its_snap_distance() -> None:
    g = graph([(0, 0), (1000, 0), (2000, 0)])
    got = dist(g, [(0, 300)], [(1000, 0), (2000, 0)])["any"]
    assert got.tolist() == pytest.approx([1300.0, math.inf])


def test_the_parcel_snap_distance_adds_to_the_total() -> None:
    g = graph([(0, 0), (1000, 0)])
    got = dist(g, [(0, 0)], [(1000, 250)])["any"]
    assert got.tolist() == pytest.approx([1250.0])


def test_stops_sharing_a_node_enter_with_the_smallest_snap_distance() -> None:
    g = graph([(0, 0), (1000, 0)])
    got = dist(g, [(0, 300), (0, 50), (0, 900)], [(1000, 0)])["any"]
    assert got.tolist() == pytest.approx([1050.0])


@pytest.mark.parametrize("cutoff", CUTOFFS)
def test_the_cutoff_applies_to_the_total_just_under_and_just_over(
    cutoff: float,
) -> None:
    # Stop leg 100 m, then the road, then a parcel leg of 0: total = 100 + road.
    under, over = cutoff - 100 - 0.01, cutoff - 100 + 0.01
    for road, inside in ((under, True), (over, False)):
        g = graph([(0, 0), (road, 0)])
        got = dist(g, [(0, 100)], [(road, 0)], cutoff)["any"][0]
        assert math.isfinite(got) is inside, (cutoff, road)
        if inside:
            assert got == pytest.approx(cutoff - 0.01)


def test_a_parcel_leg_past_the_cutoff_gives_no_distance() -> None:
    g = graph([(0, 0), (1000, 0)])
    got = dist(g, [(0, 0)], [(1000, 700)], cutoff=1609.344)["any"]
    assert got.tolist() == [math.inf]


def test_a_stop_snap_leg_alone_past_the_cutoff_reaches_nothing() -> None:
    g = graph([(0, 0), (100, 0)])
    got = dist(g, [(0, 1700)], [(0, 0), (100, 0)])["any"]
    assert got.tolist() == [math.inf, math.inf]


def test_each_stop_class_gets_its_own_pass() -> None:
    g = graph([(0, 0), (1000, 0), (2000, 0)])
    got = dist(g, [(0, 0), (2000, 0)], [(1000, 0), (1900, 0)], 5000, {"a": [0]})
    # The 1900 m parcel snaps to the 2000 m node: 2000 + 100.
    assert got["a"].tolist() == pytest.approx([1000.0, 2100.0])
    both = dist(g, [(0, 0), (2000, 0)], [(1000, 0), (1900, 0)], 5000)["any"]
    assert both.tolist() == pytest.approx([1000.0, 100.0])


def test_an_empty_class_and_a_missing_point_give_no_distance() -> None:
    g = graph([(0, 0), (100, 0)])
    got = dist(g, [(0, 0)], [(100, 0), (math.nan, 0)], classes={"none": []})
    assert got["none"].tolist() == [math.inf, math.inf]
    got = dist(g, [(0, 0)], [(100, 0), (math.nan, 0)])["any"]
    assert got.tolist() == [100.0, math.inf]


def street(x0: float, y: float, nodes: int, step: float = 50.0) -> list[tuple]:
    """A straight street of nodes vertices step metres apart (one component)."""
    return [(x0 + i * step, y) for i in range(nodes)]


def test_a_parcel_by_a_two_node_fragment_gets_the_connected_road_20_m_away() -> None:
    main = street(0, 0, walknet.MIN_COMPONENT_NODES + 2)  # 0 to 550 m, stop at 0
    fragment = [(300, 25), (310, 25)]  # 2 nodes, never joined to the street
    g = graph(main, fragment)
    # The parcel at (305, 20) is 5 m from the fragment and 20 m from the street node
    # (300, 0); the fragment holds no stop, so the parcel snaps to the street.
    got = dist(g, [(0, 0)], [(300, 20)])["any"]
    assert got.tolist() == pytest.approx([320.0])


def test_a_parcel_on_a_road_with_no_stop_snaps_to_the_stop_component() -> None:
    g = graph([(0, 0), (500, 0)], [(0, 50), (500, 50)])  # parallel, never joined
    got = dist(g, [(0, 0)], [(500, 0), (500, 50)])["any"]
    # (500, 50) skips its own stopless road and snaps 50 m to (500, 0).
    assert got.tolist() == pytest.approx([500.0, 550.0])


def test_a_parcel_ringed_by_more_fragments_than_the_near_node_check_still_snaps() -> (
    None
):
    main = street(0, 0, walknet.MIN_COMPONENT_NODES)  # 0 to 450 m, stop at 0
    # 12 two-node fragments (24 nodes, more than walknet._NEAR_NODES) within 10 m of
    # the parcel at (200, 100); the street node (200, 0) is 100 m away.
    bits = [[(195 + i, 95 + j), (195 + i, 96 + j)] for i in range(4) for j in (0, 3, 6)]
    g = graph(main, *bits)
    assert sum(len(b) for b in bits) > walknet._NEAR_NODES
    got = dist(g, [(0, 0)], [(200, 100)])["any"]
    assert got.tolist() == pytest.approx([300.0])


def test_a_stop_on_a_small_fragment_re_snaps_to_the_large_component() -> None:
    main = street(0, 0, walknet.MIN_COMPONENT_NODES)  # 0 to 450 m
    fragment = [(0, 30), (10, 30)]  # 2 nodes, 30 m north of the street start
    g = graph(main, fragment)
    # The stop at (0, 28) is 2 m from the fragment, 28 m from the street: it snaps
    # to (0, 0), so a parcel at (450, 0) is reached along the street.
    got = dist(g, [(0, 28)], [(450, 0)])["any"]
    assert got.tolist() == pytest.approx([478.0])
    node, leg = g.stop_snapper().snap(np.array([0.0]), np.array([28.0]))
    assert g.component_nodes[g.component[node[0]]] == walknet.MIN_COMPONENT_NODES
    assert leg[0] == pytest.approx(28.0)


def test_a_county_of_fragments_only_still_measures() -> None:
    # Every component is below MIN_COMPONENT_NODES: the stop takes its overall nearest
    # node and parcels the stop's component.
    g = graph([(0, 0), (100, 0)], [(1000, 0), (1100, 0)])
    assert g.component_nodes.max() < walknet.MIN_COMPONENT_NODES
    got = dist(g, [(0, 5)], [(100, 0), (1100, 0)], 1000)["any"]
    assert got.tolist() == pytest.approx([105.0, math.inf])  # 1,105 m over 1,000 m
    got = dist(g, [(0, 5)], [(100, 0), (1100, 0)], 5000)["any"]
    assert got.tolist() == pytest.approx([105.0, 1105.0])


def test_no_stop_snaps_points_into_the_largest_component() -> None:
    g = graph(street(0, 0, 3), [(0, 10), (5, 10)])
    node, _ = g.point_snapper(np.array([], np.int64)).snap(
        np.array([2.0]), np.array([9.0])
    )
    assert g.component[node[0]] == int(np.argmax(g.component_nodes))


def test_no_roads_gives_no_distance() -> None:
    g = walknet.graph_from_lines(np.array([], dtype=object))
    assert g.n_nodes == 0
    got = dist(g, [(0, 0)], [(0, 0)])["any"]
    assert got.tolist() == [math.inf]


def test_network_distance_is_never_below_the_straight_line() -> None:
    rng = np.random.default_rng(22)
    # A street grid 2 km wide with 120 m blocks; every crossing is a shared vertex,
    # moved up to 20 m so streets are not straight.
    ticks = np.arange(0, 2001, 120.0)
    gx = ticks[:, None] + rng.uniform(-20, 20, (ticks.size, ticks.size))
    gy = ticks[None, :] + rng.uniform(-20, 20, (ticks.size, ticks.size))
    lines = [list(zip(gx[i], gy[i], strict=True)) for i in range(ticks.size)]
    lines += [list(zip(gx[:, j], gy[:, j], strict=True)) for j in range(ticks.size)]
    g = graph(*lines)
    stops = rng.uniform(0, 2000, (40, 2))
    points = rng.uniform(-100, 2100, (2000, 2))
    got = dist(g, [tuple(s) for s in stops], [tuple(p) for p in points])["any"]
    dx = points[:, None, 0] - stops[None, :, 0]
    straight = np.min(np.hypot(dx, points[:, None, 1] - stops[None, :, 1]), axis=1)
    found = np.isfinite(got)
    assert found.sum() > 1500
    assert np.all(got[found] >= straight[found] - 1e-6)
    assert np.all(got[found] <= walknet.CUTOFF_M + 1e-9)


def test_a_multilinestring_does_not_join_the_end_of_one_part_to_the_next() -> None:
    lines = np.array(
        [shapely.multilinestrings([[(0, 0), (10, 0)], [(500, 0), (510, 0)]])],
        dtype=object,
    )
    g = walknet.graph_from_lines(lines)
    assert g.n_nodes == 4 and g.n_edges == 2
    assert g.component_nodes.tolist() == [2, 2]  # the parts stay apart
    assert dist(g, [(500, 0)], [(510, 0)])["any"][0] == pytest.approx(10.0)


def test_a_non_finite_road_vertex_is_dropped_with_its_edges() -> None:
    lines = np.array(
        [
            shapely.LineString([(0, 0), (10, 0), (math.nan, 0), (30, 0)]),
            shapely.LineString([(30, 0), (40, 0)]),
        ],
        dtype=object,
    )
    g = walknet.graph_from_lines(lines)
    assert np.isfinite(g.xy).all()
    assert g.n_nodes == 4 and g.n_edges == 2
    assert g.component_nodes.tolist() == [2, 2]  # no edge across the dropped vertex
    assert dist(g, [(0, 0)], [(10, 0)])["any"][0] == pytest.approx(10.0)


def test_a_projection_to_non_finite_values_drops_those_vertices() -> None:
    def to_metric(x: np.ndarray, y: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
        return np.where(x > 15, np.inf, x), y

    g = walknet.graph_from_lines(
        np.array([shapely.LineString([(0, 0), (10, 0), (20, 0)])]), to_metric
    )
    assert g.n_nodes == 2 and g.n_edges == 1 and np.isfinite(g.xy).all()
