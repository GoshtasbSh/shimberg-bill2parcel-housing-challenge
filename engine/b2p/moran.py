"""This module tests backtest residuals for spatial autocorrelation across counties
(06-DESIGN D-1.9; Step 2 session D, team lead 2026-11-28, protocol validation_rule):
global Moran's I on queen-contiguity weights, row-standardised, with a 9,999
permutation pseudo p-value, the same test on k-nearest-neighbour (k = 4) weights as
a check, and Holm's step-down adjustment across the classes x blocks test family.

Weights come from the committed state map app/src/map/geo/fl.topo.json (Census
cb_2025_us_county_500k, EPSG:6439, shared arcs): two counties are queen neighbours
when they share at least one vertex, compared on the quantised integer coordinates,
so a shared arc or a single shared corner counts exactly. kNN-4 takes the four
nearest county centroids in metres (ties by FIPS order). Nothing here reads parcels
or downloads anything.

Sources (b2p.methods.CITATIONS S2D-moran, S2D-weights, S2D-holm): I = n / S0 x
z'Wz / z'z with z = y - mean(y) and S0 the weight sum (PySAL esda.Moran); pseudo
p = (M + 1) / (R + 1), M the permuted values at least as extreme (esda
calculate_significance; spdep moran.mc); queen = at least one shared vertex
(libpysal Queen; spdep poly2nb queen=TRUE); row-standardised = style "W" (spdep
nb2listw); Holm adjusted p = min(1, cummax((n + 1 - i) p_(i))) (R stats p.adjust,
"holm", citing Holm 1979).
"""

from __future__ import annotations

import json
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import numpy as np

Array = np.ndarray
REPO = Path(__file__).resolve().parents[2]
TOPO = REPO / "app" / "src" / "map" / "geo" / "fl.topo.json"
PERMUTATIONS = 9_999  # protocol validation_rule moran.permutations
KNN_K = 4  # protocol validation_rule moran.knn_check
MIN_COUNTIES = 3  # fewer counties with a neighbour: not tested


# --- weights --------------------------------------------------------------------------


def _decode_arcs(topo: Mapping[str, Any]) -> list[list[tuple[int, int]]]:
    """The arcs of a quantised TopoJSON as integer positions (delta-decoded)."""
    out = []
    for arc in topo["arcs"]:
        x = y = 0
        pts = []
        for dx, dy in arc:
            x += int(dx)
            y += int(dy)
            pts.append((x, y))
        out.append(pts)
    return out


def _arc_ids(arcs: Any) -> list[int]:
    """Every arc index of a Polygon or MultiPolygon arcs list (negative = reversed,
    ~i), flattened."""
    if isinstance(arcs, int):
        return [arcs]
    return [a for part in arcs for a in _arc_ids(part)]


@dataclass(frozen=True)
class Counties:
    """The counties of the map in FIPS order: their vertex sets (quantised) and
    centroids in metres (EPSG:6439, the map's CRS)."""

    fips: tuple[str, ...]
    vertices: tuple[frozenset[tuple[int, int]], ...]
    centroids: Array  # (n, 2) metres


def read_counties(path: Path = TOPO, layer: str = "counties") -> Counties:
    """Read the county layer of the state map."""
    from shapely.geometry import shape  # type: ignore[import-untyped]

    topo = json.loads(Path(path).read_text(encoding="utf-8"))
    arcs = _decode_arcs(topo)
    sx, sy = topo["transform"]["scale"]
    tx, ty = topo["transform"]["translate"]
    rows = []
    for g in topo["objects"][layer]["geometries"]:
        verts: set[tuple[int, int]] = set()
        for a in _arc_ids(g["arcs"]):
            verts.update(arcs[a if a >= 0 else ~a])
        rings = _rings(g, arcs)
        polys = shape({"type": g["type"], "coordinates": rings})
        c = polys.centroid
        cx, cy = c.x * sx + tx, c.y * sy + ty
        rows.append((str(g["properties"]["fips"]), frozenset(verts), (cx, cy)))
    rows.sort(key=lambda r: r[0])
    return Counties(
        fips=tuple(r[0] for r in rows),
        vertices=tuple(r[1] for r in rows),
        centroids=np.array([r[2] for r in rows], dtype=np.float64),
    )


def _ring(ids: Sequence[int], arcs: list[list[tuple[int, int]]]) -> list[Any]:
    pts: list[tuple[int, int]] = []
    for a in ids:
        seg = arcs[a] if a >= 0 else arcs[~a][::-1]
        pts.extend(seg if not pts else seg[1:])
    return pts


def _rings(g: Mapping[str, Any], arcs: list[list[tuple[int, int]]]) -> list[Any]:
    if g["type"] == "Polygon":
        return [_ring(r, arcs) for r in g["arcs"]]
    if g["type"] == "MultiPolygon":
        return [[_ring(r, arcs) for r in p] for p in g["arcs"]]
    raise ValueError(f"county geometry {g['type']} is not a polygon")


def queen(c: Counties) -> dict[str, tuple[str, ...]]:
    """Queen neighbours: counties that share at least one vertex."""
    owner: dict[tuple[int, int], set[int]] = {}
    for i, vs in enumerate(c.vertices):
        for v in vs:
            owner.setdefault(v, set()).add(i)
    nb: list[set[int]] = [set() for _ in c.fips]
    for who in owner.values():
        if len(who) > 1:
            for i in who:
                nb[i] |= who - {i}
    return {c.fips[i]: tuple(c.fips[j] for j in sorted(nb[i])) for i in range(len(nb))}


def knn(c: Counties, k: int = KNN_K) -> dict[str, tuple[str, ...]]:
    """The k nearest counties by centroid distance (ties by FIPS order)."""
    if not 0 < k < len(c.fips):
        raise ValueError(f"k must lie in 1..{len(c.fips) - 1}")
    d = np.hypot(
        *(c.centroids[:, None, :] - c.centroids[None, :, :]).transpose(2, 0, 1)
    )
    np.fill_diagonal(d, np.inf)
    order = np.argsort(d, axis=1, kind="stable")[:, :k]
    return {c.fips[i]: tuple(sorted(c.fips[j] for j in order[i]))
            for i in range(len(c.fips))}  # fmt: skip


def lattice(rows: int, cols: int, n: int | None = None) -> dict[str, tuple[str, ...]]:
    """Queen neighbours of a rows x cols grid of synthetic ids "r,c", the first n
    cells in row order (tests only)."""
    cells = [(r, q) for r in range(rows) for q in range(cols)][: n or rows * cols]
    have = set(cells)
    return {
        f"{r},{q}": tuple(f"{a},{b}" for a in (r - 1, r, r + 1)
                          for b in (q - 1, q, q + 1)
                          if (a, b) != (r, q) and (a, b) in have)
        for r, q in cells
    }  # fmt: skip


def row_standardised(
    nb: Mapping[str, Sequence[str]], ids: Sequence[str]
) -> tuple[Array, list[str], list[str]]:
    """The row-standardised weight matrix of nb restricted to ids (style "W"): a
    county keeps the neighbours that are in ids; one left with none (an isolate) is
    dropped. Returns (W, kept ids in the given order, dropped ids)."""
    pos = {f: i for i, f in enumerate(ids)}
    if len(pos) != len(ids):
        raise ValueError("ids repeat")
    kept = [f for f in ids if any(n in pos for n in nb.get(f, ()))]
    # dropping an isolate can isolate no one else: it had no neighbour in ids
    at = {f: i for i, f in enumerate(kept)}
    w = np.zeros((len(kept), len(kept)))
    for f, i in at.items():
        js = [at[n] for n in nb[f] if n in at]
        w[i, js] = 1.0 / len(js)
    return w, kept, [f for f in ids if f not in at]


# --- Moran's I ------------------------------------------------------------------------


def moran_i(y: Array, w: Array) -> float:
    """I = n / S0 x z'Wz / z'z, z = y - mean(y); refuse a constant y."""
    z = np.asarray(y, dtype=np.float64) - np.mean(y)
    zz = float(z @ z)
    if zz <= 0:
        raise ValueError("refused: Moran's I of a constant series")
    return float(len(z) / w.sum() * (z @ w @ z) / zz)


@dataclass(frozen=True)
class MoranTest:
    i: float
    expected: float  # -1 / (n - 1)
    p: float  # one-sided, greater (clustered residuals)
    n: int
    permutations: int
    dropped: tuple[str, ...]


def moran_test(
    values: Mapping[str, float], nb: Mapping[str, Sequence[str]], *,
    permutations: int = PERMUTATIONS, seed: int,
) -> MoranTest | str:  # fmt: skip
    """Moran's I of the finite values over nb with the pseudo p (M + 1) / (R + 1),
    M the permutations whose I is at least the observed one (alternative greater:
    neighbouring counties' residuals alike). A reason text when fewer than
    MIN_COUNTIES counties with a neighbour remain or the values are constant."""
    ids = sorted(f for f, v in values.items() if np.isfinite(v))
    w, kept, dropped = row_standardised(nb, ids)
    if len(kept) < MIN_COUNTIES:
        return f"not tested: {len(kept)} counties with a neighbour (need 3 or more)"
    y = np.array([values[f] for f in kept], dtype=np.float64)
    z = y - y.mean()
    zz = float(z @ z)
    if zz <= 0:
        return "not tested: the residuals are constant"
    n = len(z)
    scale = n / w.sum() / zz
    obs = float(scale * (z @ w @ z))
    rng = np.random.default_rng(seed)
    zp = rng.permuted(np.broadcast_to(z, (permutations, n)), axis=1)
    sims = scale * np.einsum("ri,ij,rj->r", zp, w, zp)
    # a permuted value equal to the observed one up to rounding counts as extreme
    m = int(np.count_nonzero(sims >= obs - 1e-12 * max(1.0, abs(obs))))
    return MoranTest(i=obs, expected=-1.0 / (n - 1), p=(m + 1) / (permutations + 1),
                     n=n, permutations=permutations,
                     dropped=tuple(dropped))  # fmt: skip


def holm(p: Sequence[float]) -> list[float]:
    """Holm adjusted p-values: min(1, cummax((n + 1 - i) p_(i))) in sorted order,
    returned in the input order (R stats p.adjust "holm"). NaN entries are left out
    of n and stay NaN."""
    arr = np.asarray(p, dtype=np.float64)
    ok = np.flatnonzero(np.isfinite(arr))
    out = np.full(arr.shape, np.nan)
    if ok.size == 0:
        return out.tolist()
    q = arr[ok]
    o = np.argsort(q, kind="stable")
    n = q.size
    adj = np.minimum(1.0, np.maximum.accumulate((n - np.arange(n)) * q[o]))
    back = np.empty(n)
    back[o] = adj
    out[ok] = back
    return out.tolist()


def family(
    tests: Mapping[str, MoranTest | str], alpha: float
) -> dict[str, dict[str, Any]]:
    """Holm across a test family: each tested member gets its adjusted p and whether
    it rejects (adjusted p <= alpha); a not-tested member keeps its reason."""
    names = list(tests)
    raw = [t.p if isinstance(t, MoranTest) else float("nan") for t in tests.values()]
    adj = holm(raw)
    out: dict[str, dict[str, Any]] = {}
    for name, t, a in zip(names, tests.values(), adj, strict=True):
        if isinstance(t, MoranTest):
            out[name] = {"i": t.i, "expected": t.expected, "p": t.p, "p_holm": a,
                         "clustered": bool(a <= alpha), "counties": t.n,
                         "dropped": list(t.dropped)}  # fmt: skip
        else:
            out[name] = {"tested": False, "reason": t}
    return out
