"""This module measures walking-network distance from parcels to stops (D-1.29, FI-9).

It builds one undirected graph of road vertices in the state metric CRS, snaps stops and
parcel points to their nearest node through a KD-tree and runs one cutoff Dijkstra per
stop class from a virtual super-source. Session V22 made it. The V22 fix round made the
snaps component aware: a stop snaps into a component of at least MIN_COMPONENT_NODES
nodes and a parcel point into a component that holds a stop, so a small disconnected
road piece next to a parcel no longer hides a connected road a few metres further.

Distance of a parcel to a class = min over its stops of (stop-to-node snap) + (network
path) + (parcel-to-node snap); the cutoff applies to that total. scipy's dijkstra takes
no start distance per source, so a super-source node is joined to each stop's snap node
by an edge of the stop's snap distance (the smallest where stops share a node), and one
call from it with limit gives every node distance at once (FI-9).
"""

from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path

import numpy as np
import shapely  # type: ignore[import-untyped]
from pyproj import Transformer
from scipy.sparse import csr_matrix  # type: ignore[import-untyped]
from scipy.sparse.csgraph import (  # type: ignore[import-untyped]
    connected_components,
    dijkstra,
)
from scipy.spatial import cKDTree  # type: ignore[import-untyped]

from b2p import states
from b2p.datalock import layer_dir

# The largest consumer distance, transit_within_1mi (D-1.37 one-mile sensitivity):
# 5,280 international feet of 0.3048 m. The quarter and half mile rules are applied
# downstream on the distances this cutoff keeps.
CUTOFF_M = 1609.344
# FI-10: the walk graph and stop set of a county reach at least 805 m (half a mile,
# 804.672 m, rounded up) past the county line, so a stop just across it counts.
BUFFER_M = 805.0
# TIGER/Line and the counties-census layer are NAD83 geographic degrees (EPSG:4269).
TIGER_CRS = 4269
# estimate (V22 fix round), not a cited value: a stop snaps only into a road component
# of at least this many nodes (else the overall nearest node, when no component is that
# large). Real Alachua 2026-11-08 (roads-tiger 16,816 segments, 141,193 nodes): 38
# components, the largest 139,961 nodes (99.1%), then 169, 109, 85, 74 ...; the 7
# below 10 nodes hold 47 nodes (isolated drive or ramp pieces). Every one of the 979
# NTAD stops snaps into the largest component at any value from 2 to 200, so 10 drops
# only those short pieces and keeps any multi-block isolated street network.
MIN_COMPONENT_NODES = 10
Project = Callable[[np.ndarray, np.ndarray], tuple[np.ndarray, np.ndarray]]


@dataclass(frozen=True)
class WalkGraph:
    """Nodes (metric x, y), a symmetric CSR of segment lengths, a node KD-tree and
    the connected component of every node with the node count of each component."""

    xy: np.ndarray
    indptr: np.ndarray
    indices: np.ndarray
    weights: np.ndarray
    tree: cKDTree | None
    component: np.ndarray
    component_nodes: np.ndarray

    @property
    def n_nodes(self) -> int:
        return int(self.xy.shape[0])

    @property
    def n_edges(self) -> int:
        """Undirected edges (each is stored both ways)."""
        return int(self.weights.size // 2)

    def snap(self, x: np.ndarray, y: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
        """Return the nearest node and its straight distance per finite point (-1 and
        inf for a missing point or an empty graph)."""
        return _query(self.tree, None, x, y)

    def snapper(self, eligible: np.ndarray) -> Snapper:
        """Return a snap to the nearest node where eligible (a bool per node) holds."""
        if self.n_nodes == 0 or not eligible.any() or eligible.all():
            return Snapper(self, None)
        return Snapper(self, eligible)

    def stop_snapper(self) -> Snapper:
        """Snap into a component of at least MIN_COMPONENT_NODES nodes; the overall
        nearest node when no component is that large."""
        if self.n_nodes == 0:
            return Snapper(self, None)
        return self.snapper(self.component_nodes[self.component] >= MIN_COMPONENT_NODES)

    def point_snapper(self, stop_nodes: np.ndarray) -> Snapper:
        """Snap into a component that holds one of stop_nodes (-1 entries ignored);
        the largest component when there is no stop node."""
        if self.n_nodes == 0:
            return Snapper(self, None)
        held = np.unique(self.component[stop_nodes[stop_nodes >= 0]])
        if held.size == 0:
            held = np.array([int(np.argmax(self.component_nodes))])
        keep = np.zeros(self.component_nodes.size, bool)
        keep[held] = True
        return self.snapper(keep[self.component])


# A point whose nearest node is not eligible first tries this many nearest nodes of
# the whole graph; only points with none eligible among them use a KD-tree built over
# the eligible nodes (real Alachua: 120 of 107,934 parcel points re-snap, so the
# subset tree, 0.07 s to build, is rarely needed).
_NEAR_NODES = 16


@dataclass(frozen=True)
class Snapper:
    """The nearest eligible graph node (eligible: a bool per node; None: every node)."""

    graph: WalkGraph
    eligible: np.ndarray | None

    def snap(self, x: np.ndarray, y: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
        """Return the nearest eligible node and its straight distance per finite
        point (-1 and inf for a missing point or no eligible node)."""
        node, gap = _query(self.graph.tree, None, x, y)
        if self.eligible is None:
            return node, gap
        bad = np.flatnonzero((node >= 0) & ~self.eligible[np.maximum(node, 0)])
        if not bad.size:
            return node, gap
        k = min(_NEAR_NODES, self.graph.n_nodes)
        tree = self.graph.tree
        if tree is None:  # a graph with nodes always has a tree
            return node, gap
        d, i = tree.query(np.column_stack((x[bad], y[bad])), k=k, workers=-1)
        d, i = d.reshape(bad.size, k), i.reshape(bad.size, k)
        ok = self.eligible[i]
        hit = ok.any(axis=1)
        first = np.argmax(ok, axis=1)
        got = bad[hit]
        node[got] = i[hit, first[hit]]
        gap[got] = d[hit, first[hit]]
        rest = bad[~hit]
        if rest.size:
            ids = np.flatnonzero(self.eligible)
            node[rest], gap[rest] = _query(
                cKDTree(self.graph.xy[ids]), ids, x[rest], y[rest]
            )
        return node, gap


def _query(
    tree: cKDTree | None, ids: np.ndarray | None, x: np.ndarray, y: np.ndarray
) -> tuple[np.ndarray, np.ndarray]:
    node = np.full(len(x), -1, np.int64)
    gap = np.full(len(x), np.inf)
    ok = np.isfinite(x) & np.isfinite(y)
    if tree is not None and ok.any():
        d, i = tree.query(np.column_stack((x[ok], y[ok])), k=1, workers=-1)
        node[ok], gap[ok] = (i if ids is None else ids[i]), d
    return node, gap


def _empty() -> WalkGraph:
    zero = np.zeros(0, np.int32)
    return WalkGraph(
        np.zeros((0, 2)),
        np.zeros(1, np.int32),
        zero,
        np.zeros(0),
        None,
        zero,
        np.zeros(0, np.int64),
    )


def graph_from_lines(lines: np.ndarray, to_metric: Project | None = None) -> WalkGraph:
    """Return the walk graph of linestrings (a shapely array); to_metric projects
    their coordinates (None: they are already metric). Vertices with equal input
    coordinates are one node; each consecutive vertex pair is an edge of its metric
    length; a repeated edge keeps its shortest length; zero-length edges are dropped."""
    lines = np.asarray(lines, dtype=object)
    if lines.size:
        lines = lines[~shapely.is_missing(lines) & ~shapely.is_empty(lines)]
    if not lines.size:
        return _empty()
    # Split multi-part lines first: get_coordinates indexes per geometry, so without
    # this the last vertex of one part would join the first vertex of the next.
    coords, line_no = shapely.get_coordinates(
        shapely.get_parts(lines), return_index=True
    )
    # One sort of the coordinate pairs as complex numbers finds the shared vertices
    # (exact equality, before projection, so a node is projected once).
    pairs = np.ascontiguousarray(coords, np.float64).view(np.complex128).ravel()
    uniq, inverse = np.unique(pairs, return_inverse=True)
    ux, uy = uniq.real.copy(), uniq.imag.copy()
    if to_metric is not None:
        ux, uy = to_metric(ux, uy)
        ux, uy = np.asarray(ux, np.float64), np.asarray(uy, np.float64)
    inverse = inverse.ravel()
    # A non-finite vertex (input or projected) cannot enter the KD-tree: it is dropped
    # with every edge touching it and the kept nodes are renumbered.
    finite = np.isfinite(ux) & np.isfinite(uy)
    if not finite.all():
        new_no = np.cumsum(finite) - 1
        new_no[~finite] = -1
        inverse = new_no[inverse]
        ux, uy = ux[finite], uy[finite]
    same = line_no[1:] == line_no[:-1]
    u, v = inverse[:-1][same], inverse[1:][same]
    keep = (u != v) & (u >= 0) & (v >= 0)
    u, v = u[keep], v[keep]
    a, b = np.minimum(u, v), np.maximum(u, v)
    w = np.hypot(ux[a] - ux[b], uy[a] - uy[b])
    order = np.lexsort((w, b, a))
    a, b, w = a[order], b[order], w[order]
    first = np.ones(a.size, bool)
    first[1:] = (a[1:] != a[:-1]) | (b[1:] != b[:-1])
    a, b, w = a[first], b[first], w[first]
    n = ux.size
    if n == 0:
        return _empty()
    rows = np.concatenate((a, b))
    cols = np.concatenate((b, a)).astype(np.int32)
    data = np.concatenate((w, w))
    by_row = np.argsort(rows, kind="stable")
    indptr = np.zeros(n + 1, np.int64)
    np.cumsum(np.bincount(rows, minlength=n), out=indptr[1:])
    xy = np.column_stack((ux, uy))
    indices, weights = cols[by_row], data[by_row]
    # One component labelling (undirected) per graph: about 5 ms on real Alachua.
    _, label = connected_components(
        csr_matrix((weights, indices, indptr), shape=(n, n)), directed=False
    )
    label = np.asarray(label, np.int32)
    return WalkGraph(
        xy, indptr, indices, weights, cKDTree(xy), label, np.bincount(label)
    )


def _node_distances(
    g: WalkGraph, nodes: np.ndarray, legs: np.ndarray, cutoff: float
) -> np.ndarray:
    """Return each node's distance from the nearest stop (snap leg included), inf
    past cutoff, from one dijkstra call at a super-source (node n)."""
    n = g.n_nodes
    keep = (nodes >= 0) & (legs <= cutoff)
    if not keep.any():
        return np.full(n, np.inf)
    entry = np.full(n, np.inf)
    np.minimum.at(entry, nodes[keep], legs[keep])
    start = np.flatnonzero(np.isfinite(entry))
    indptr = np.concatenate((g.indptr, [g.indptr[-1] + start.size]))
    indices = np.concatenate((g.indices, start.astype(np.int32)))
    data = np.concatenate((g.weights, entry[start]))
    graph = csr_matrix((data, indices, indptr), shape=(n + 1, n + 1))
    found = dijkstra(graph, directed=True, indices=n, limit=cutoff, min_only=True)
    return np.asarray(found[:n], np.float64)


def distances(
    g: WalkGraph,
    stop_x: np.ndarray,
    stop_y: np.ndarray,
    classes: Mapping[str, np.ndarray],
    point_x: np.ndarray,
    point_y: np.ndarray,
    cutoff: float = CUTOFF_M,
) -> dict[str, np.ndarray]:
    """Return per class the walking distance of every point to its nearest stop of
    that class (classes maps a name to stop indices), inf past cutoff, unreachable or
    without a point. Stops and points are snapped once; one graph pass per class."""
    return distance_sets(g, stop_x, stop_y, classes, [(point_x, point_y)], cutoff)[0]


def distance_sets(
    g: WalkGraph,
    stop_x: np.ndarray,
    stop_y: np.ndarray,
    classes: Mapping[str, np.ndarray],
    point_sets: Sequence[tuple[np.ndarray, np.ndarray]],
    cutoff: float = CUTOFF_M,
) -> list[dict[str, np.ndarray]]:
    """Return distances() for each (x, y) point set from one graph pass per class:
    the parcel points and, for the D-1.29 sensitivity, their boundary vertices.

    Stops snap into a component of at least MIN_COMPONENT_NODES nodes (stop_snapper)
    and points into a component holding a stop of the whole stop set (point_snapper,
    one KD-tree shared by every class and point set)."""
    sets = [(np.asarray(x, float), np.asarray(y, float)) for x, y in point_sets]
    out = [{k: np.full(len(x), np.inf) for k in classes} for x, _ in sets]
    if g.n_nodes == 0 or not any(len(x) for x, _ in sets):
        return out
    stop_node, stop_leg = g.stop_snapper().snap(
        np.asarray(stop_x, float), np.asarray(stop_y, float)
    )
    snap = g.point_snapper(stop_node)
    snapped = [snap.snap(x, y) for x, y in sets]
    for name, picks in classes.items():
        picks = np.asarray(picks, np.int64)
        if picks.size == 0:
            continue
        reach = _node_distances(g, stop_node[picks], stop_leg[picks], cutoff)
        for got, (node, leg) in zip(out, snapped, strict=True):
            has = node >= 0
            total = np.full(len(node), np.inf)
            total[has] = reach[node[has]] + leg[has]
            total[total > cutoff] = np.inf
            got[name] = total
    return out


def tiger_to_metric() -> Transformer:
    """Return the TIGER/Line degrees (EPSG:4269) to state metric CRS transformer."""
    return Transformer.from_crs(TIGER_CRS, states.metric_crs(), always_xy=True)


@dataclass(frozen=True)
class CountyReach:
    """One county's polygon and its BUFFER_M buffer (metric CRS), the buffer's box in
    TIGER degrees and in WGS84 degrees, and the FIPS of the other counties of the
    state pack whose polygon meets the buffer."""

    fips: str
    polygon: object
    buffer: object
    box_tiger: tuple[float, float, float, float]
    box_wgs84: tuple[float, float, float, float]
    neighbours: tuple[str, ...]


def county_reach(co_no: int, data: Path) -> CountyReach:
    """Return the reach of county co_no from the counties-census layer in data;
    raise when the layer or the county is missing (fetch counties-census first)."""
    import pyarrow.parquet as pq  # type: ignore[import-untyped]  # loaded when used

    fips = states.active().county_fips.get(co_no)
    if fips is None:
        raise ValueError(f"county {co_no} is not in the {states.active_id()} pack")
    path = layer_dir("counties-census", data) / "counties-census.parquet"
    if not path.is_file():
        raise ValueError(
            "the walk network reach needs counties-census data; run b2p data fetch "
            "counties-census first; the old data is kept"
        )
    table = pq.read_table(path, columns=["county_fips", "geometry"])
    codes = [str(c) for c in table["county_fips"].to_pylist()]
    if fips not in codes:
        raise ValueError(
            f"county {fips} is not in counties-census; the old data is kept"
        )
    shapes = shapely.from_wkb(table["geometry"].to_numpy(zero_copy_only=False))
    project = tiger_to_metric()
    metric = shapely.transform(
        shapes, lambda c: np.column_stack(project.transform(c[:, 0], c[:, 1]))
    )
    own = metric[codes.index(fips)]
    buffer = shapely.buffer(own, BUFFER_M)
    shapely.prepare(buffer)
    near = shapely.intersects(buffer, metric)
    neighbours = tuple(
        sorted(c for c, n in zip(codes, near, strict=True) if n and c != fips)
    )
    back = Transformer.from_crs(states.metric_crs(), TIGER_CRS, always_xy=True)
    wgs = Transformer.from_crs(states.metric_crs(), 4326, always_xy=True)
    ring = shapely.get_coordinates(shapely.segmentize(buffer, 100.0))

    def box(t: Transformer) -> tuple[float, float, float, float]:
        x, y = t.transform(ring[:, 0], ring[:, 1])
        return (float(np.min(x)), float(np.min(y)), float(np.max(x)), float(np.max(y)))

    return CountyReach(fips, own, buffer, box(back), box(wgs), neighbours)
