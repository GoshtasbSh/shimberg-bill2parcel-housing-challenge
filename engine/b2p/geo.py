"""This module is the ARCH-8 state geo build (`b2p geo build`): it fetches the Census
boundary files a state pack names through the guarded download, keeps names and codes
of the state's rows, and writes a shared-arc TopoJSON of counties and both legislative
chambers plus the generated SVG county module the app map imports. Session V06 made it.

Every file is fetched by b2p.download (b2p.transport Guard), every write goes through
b2p.io, the pack is read by b2p.rules.read_yaml, and data.lock gets one row per file
only when every file of the build arrived and converted.
"""

from __future__ import annotations

import datetime as dt
import json
import os
import time
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import numpy as np
import pyarrow as pa  # type: ignore[import-untyped]
import pyarrow.compute as pc  # type: ignore[import-untyped]
import pyarrow.parquet as pq  # type: ignore[import-untyped]
import pyogrio  # type: ignore[import-untyped]
import pyproj
import shapely  # type: ignore[import-untyped]
from pydantic import ValidationError

from b2p.datalock import (
    NOT_FOUND,
    LockRow,
    append_lock_only,
    current_lock_sha,
    lock_path,
    read_lock,
    refuse_licence,
)
from b2p.download import (
    REPO,
    Downloaded,
    DownloadError,
    check_zip,
    data_dir,
    download,
    is_loopback_url,
    safe_child,
)
from b2p.io import atomic_path, atomic_write
from b2p.manifests import classify_licence
from b2p.rules import read_yaml
from b2p.states import SourceSpec, StatePack, join_file, metric_crs

__all__ = [
    "BASE_URL_ENV",
    "BUDGET_BYTES",
    "BuildReport",
    "GeoBuildError",
    "StatePack",
    "build",
    "build_point_join",
    "check_topology",
    "decode_arcs",
    "decode_layers",
    "encode_topology",
    "join_path",
    "load_pack",
    "lock_path",
    "project",
    "simplify_coverage",
]

# Tests point every fetch at a loopback server; the lock row keeps the pack URL.
BASE_URL_ENV = "B2P_GEO_BASE_URL"
# ARCH-8 display budget per state: counties plus both chambers (team lead, V06 prompt).
BUDGET_BYTES = 150_000
MAX_UNZIPPED_BYTES = 1_000_000_000
ATTEMPTS = 3
# The app map viewBox (FloridaMap.tsx) and the box the counties are fitted into: the
# union box of the S09 prototype outlines (25.6 to 974.4 by 25.6 to 953.3).
VIEW_W, VIEW_H = 1000, 979
FIT_BOX = (25.6, 25.6, 974.4, 953.3)
MIN_RING_PX2 = 0.5  # rings smaller than this many square viewBox units are not drawn
Point = tuple[int, int]


class GeoBuildError(RuntimeError):
    """The geo build stopped; nothing was written. attempts lists every fetch try."""

    def __init__(self, message: str, attempts: Sequence[str] = ()) -> None:
        super().__init__(message)
        self.attempts = list(attempts)


def load_pack(path: Path) -> StatePack:
    """Read and check a state pack through rules.read_yaml."""
    try:
        pack = StatePack.model_validate(read_yaml(path))
        metric_crs(pack)
    except (ValidationError, ValueError) as err:
        raise GeoBuildError(f"state pack {path.name}: {err}") from None
    return pack


# ------------------------------------------------------------------ geometry steps


def project(geoms: Sequence[Any], src_crs: Any, dst_crs: str) -> list[Any]:
    """Return geoms moved from src_crs to dst_crs (x, y order on both sides)."""

    tr = pyproj.Transformer.from_crs(src_crs, dst_crs, always_xy=True)

    def move(xy: np.ndarray) -> np.ndarray:
        x, y = tr.transform(xy[:, 0], xy[:, 1])
        return np.column_stack([x, y])

    return list(shapely.transform(np.asarray(geoms, dtype=object), move))


def simplify_coverage(geoms: Sequence[Any], tolerance: float) -> list[Any]:
    """Simplify a polygon coverage so every shared border is simplified once (GEOS
    CoverageSimplifier via shapely.coverage_simplify): no gap, no overlap."""

    out = shapely.coverage_simplify(
        np.asarray(geoms, dtype=object), tolerance, simplify_boundary=True
    )
    return list(out)


# ------------------------------------------------------------------ TopoJSON


def _polygons(geom: Any) -> list[Any]:

    if geom.geom_type == "Polygon":
        return [geom]
    if geom.geom_type == "MultiPolygon":
        return list(geom.geoms)
    if geom.geom_type == "GeometryCollection":
        return [p for g in geom.geoms for p in _polygons(g)]
    if shapely.is_empty(geom):
        return []
    raise GeoBuildError(f"{geom.geom_type} is not a polygon")


def _quantized_ring(
    coords: np.ndarray, x0: float, y0: float, kx: float, ky: float
) -> list[Point]:
    """Return a ring on the integer grid: open (no closing point), no repeats."""
    q = np.rint(np.column_stack([(coords[:, 0] - x0) / kx, (coords[:, 1] - y0) / ky]))
    pts = [(int(a), int(b)) for a, b in q]
    out: list[Point] = []
    for p in pts:
        if not out or out[-1] != p:
            out.append(p)
    while len(out) > 1 and out[0] == out[-1]:
        out.pop()
    return out


def _cycle_key(ring: list[Point]) -> tuple[Point, ...]:
    """A junction-free ring rotated to start at its smallest point, closed."""
    i = ring.index(min(ring))
    rot = ring[i:] + ring[:i]
    return (*rot, rot[0])


class _Arcs:
    """Arc store: one arc per chain between junctions, found forward or reversed."""

    def __init__(self) -> None:
        self.index: dict[tuple[Point, ...], int] = {}
        self.arcs: list[tuple[Point, ...]] = []

    def ref(self, arc: tuple[Point, ...]) -> int:
        got = self.index.get(arc)
        if got is not None:
            return got
        back = self.index.get(arc[::-1])
        if back is not None:
            return ~back
        self.index[arc] = len(self.arcs)
        self.arcs.append(arc)
        return len(self.arcs) - 1


def encode_topology(
    layers: Mapping[str, Sequence[tuple[Mapping[str, Any], Any]]],
    quantization: int,
    extra: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    """Return a quantized, delta-encoded TopoJSON Topology of polygon layers.

    Rings are cut at junctions (grid points with other than two distinct neighbours
    across all rings of all layers), so a border two polygons share, in any layer, is
    one arc; a junction-free ring (an island, a hole and its enclave) is one closed arc
    keyed by its smallest point. Exteriors are counter-clockwise in the input y-up
    coordinates, holes clockwise.
    """

    feats = [
        (name, props, [shapely.orient_polygons(p) for p in _polygons(g)])
        for name, items in layers.items()
        for props, g in items
    ]
    every = [p for _, _, polys in feats for p in polys]
    if not every:
        raise GeoBuildError("no polygons to encode")
    x0, y0, x1, y1 = shapely.total_bounds(every)
    kx = (x1 - x0) / (quantization - 1) or 1.0
    ky = (y1 - y0) / (quantization - 1) or 1.0
    # Quantize every ring; a ring that collapses to under three points is dropped.
    shaped: list[tuple[str, Mapping[str, Any], list[list[list[Point]]]]] = []
    for name, props, polys in feats:
        kept = []
        for poly in polys:
            ext = _quantized_ring(np.asarray(poly.exterior.coords), x0, y0, kx, ky)
            if len(ext) < 3:
                continue
            holes = [
                r
                for r in (
                    _quantized_ring(np.asarray(h.coords), x0, y0, kx, ky)
                    for h in poly.interiors
                )
                if len(r) >= 3
            ]
            kept.append([ext, *holes])
        if not kept:
            raise GeoBuildError(f"{name} feature {dict(props)} vanished on the grid")
        shaped.append((name, props, kept))
    neighbours: dict[Point, set[Point]] = {}
    for _, _, polys in shaped:
        for rings in polys:
            for ring in rings:
                n = len(ring)
                for i in range(n):
                    a, b = ring[i], ring[(i + 1) % n]
                    neighbours.setdefault(a, set()).add(b)
                    neighbours.setdefault(b, set()).add(a)
    store = _Arcs()

    def ring_arcs(ring: list[Point]) -> list[int]:
        cuts = [i for i, p in enumerate(ring) if len(neighbours[p]) != 2]
        if not cuts:
            # The reverse of a cycle key is the cycle key of the reversed ring, so a
            # hole and its enclave find one arc, each in its own direction.
            return [store.ref(_cycle_key(ring))]
        start = cuts[0]
        rot = ring[start:] + ring[:start]
        marks = [i - start for i in cuts] + [len(ring)]
        closed = [*rot, rot[0]]
        return [
            store.ref(tuple(closed[marks[k] : marks[k + 1] + 1]))
            for k in range(len(marks) - 1)
        ]

    objects: dict[str, dict[str, Any]] = {
        n: {"type": "GeometryCollection", "geometries": []} for n in layers
    }
    for name, props, polys in shaped:
        parts = [[ring_arcs(r) for r in rings] for rings in polys]
        geom: dict[str, Any] = (
            {"type": "Polygon", "arcs": parts[0]}
            if len(parts) == 1
            else {"type": "MultiPolygon", "arcs": parts}
        )
        geom["properties"] = dict(props)
        objects[name]["geometries"].append(geom)
    arcs = []
    for arc in store.arcs:
        enc = [list(arc[0])]
        enc += [[b[0] - a[0], b[1] - a[1]] for a, b in zip(arc, arc[1:], strict=False)]
        arcs.append(enc)
    topo: dict[str, Any] = {"type": "Topology"}
    topo.update(extra or {})
    topo["bbox"] = [float(x0), float(y0), float(x1), float(y1)]
    topo["transform"] = {"scale": [kx, ky], "translate": [float(x0), float(y0)]}
    topo["objects"] = objects
    topo["arcs"] = arcs
    return topo


def decode_arcs(topo: Mapping[str, Any]) -> list[list[list[float]]]:
    """Return every arc of a quantized Topology in real coordinates."""
    (kx, ky), (tx, ty) = topo["transform"]["scale"], topo["transform"]["translate"]
    out = []
    for arc in topo["arcs"]:
        x = y = 0
        pts = []
        for dx, dy in arc:
            x, y = x + dx, y + dy
            pts.append([x * kx + tx, y * ky + ty])
        out.append(pts)
    return out


def _ring(arcs: list[list[list[float]]], refs: Iterable[int]) -> list[list[float]]:
    pts: list[list[float]] = []
    for i in refs:
        seg = arcs[i] if i >= 0 else arcs[~i][::-1]
        pts.extend(seg if not pts else seg[1:])
    return pts


def decode_layers(
    topo: Mapping[str, Any],
) -> dict[str, list[tuple[dict[str, Any], Any]]]:
    """Return layer -> [(properties, shapely geometry)] of a Topology."""

    arcs = decode_arcs(topo)

    def poly(rings: list[list[int]]) -> Any:
        return shapely.Polygon(
            _ring(arcs, rings[0]), [_ring(arcs, r) for r in rings[1:]]
        )

    out: dict[str, list[tuple[dict[str, Any], Any]]] = {}
    for name, obj in topo["objects"].items():
        items = []
        for g in obj["geometries"]:
            if g["type"] == "Polygon":
                geom = poly(g["arcs"])
            else:
                geom = shapely.MultiPolygon([poly(p) for p in g["arcs"]])
            items.append((dict(g.get("properties", {})), geom))
        out[name] = items
    return out


def check_topology(topo: Mapping[str, Any]) -> list[str]:
    """Return one line per decoded polygon that is not valid and per layer that is not
    a valid coverage (gap or overlap); empty when the grid kept every shape."""

    problems = []
    for name, items in decode_layers(topo).items():
        geoms = np.asarray([g for _, g in items], dtype=object)
        for (props, g), ok in zip(items, shapely.is_valid(geoms), strict=True):
            if not ok:
                problems.append(f"{name} {dict(props)}: {shapely.is_valid_reason(g)}")
        if not problems and not shapely.coverage_is_valid(geoms):
            problems.append(f"{name}: not a valid coverage after quantization")
    return problems


# ------------------------------------------------------------------ SVG module


def _num(v: float) -> str:
    text = f"{v:.1f}"
    text = text[:-2] if text.endswith(".0") else text
    return "0" if text == "-0" else text


def _svg_ring(coords: np.ndarray) -> tuple[str, float] | None:
    pts: list[tuple[str, str]] = []
    for x, y in coords[:-1]:
        p = (_num(x), _num(y))
        if not pts or pts[-1] != p:
            pts.append(p)
    while len(pts) > 1 and pts[0] == pts[-1]:
        pts.pop()
    if len(pts) < 3:
        return None
    xy = np.array([[float(a), float(b)] for a, b in pts])
    area = 0.5 * abs(
        float(
            np.dot(xy[:, 0], np.roll(xy[:, 1], -1))
            - np.dot(xy[:, 1], np.roll(xy[:, 0], -1))
        )
    )
    if area < MIN_RING_PX2:
        return None
    body = " ".join(f"{a} {b}" for a, b in pts[1:])
    return f"M{pts[0][0]} {pts[0][1]}L{body}Z", area


def _fit(bounds: Sequence[float]) -> tuple[float, float, float, float, float]:
    """Return (scale, x0, y_top, left, top) fitting bounds into FIT_BOX, y flipped."""
    x0, y0, x1, y1 = bounds
    bx0, by0, bx1, by1 = FIT_BOX
    s = min((bx1 - bx0) / (x1 - x0), (by1 - by0) / (y1 - y0))
    left = bx0 + ((bx1 - bx0) - s * (x1 - x0)) / 2
    top = by0 + ((by1 - by0) - s * (y1 - y0)) / 2
    return s, x0, y1, left, top


def svg_counties(
    counties: Sequence[tuple[Mapping[str, Any], Any]],
) -> tuple[list[dict[str, Any]], float]:
    """Return the CountyShape records (fips, name, d, cx, cy) in viewBox units and the
    metres per viewBox unit."""

    bounds = shapely.total_bounds([g for _, g in counties])
    s, x0, ytop, left, top = _fit(bounds)

    def to_view(xy: np.ndarray) -> np.ndarray:
        return np.column_stack(
            [left + (xy[:, 0] - x0) * s, top + (ytop - xy[:, 1]) * s]
        )

    shapes = []
    for props, geom in counties:
        view = shapely.transform(geom, to_view)
        parts: list[str] = []
        best: tuple[float, Any] = (-1.0, None)
        for p in _polygons(view):
            ext = _svg_ring(np.asarray(p.exterior.coords))
            if ext is None:
                continue
            parts.append(ext[0])
            parts += [
                h[0]
                for h in (_svg_ring(np.asarray(r.coords)) for r in p.interiors)
                if h
            ]
            if p.area > best[0]:
                best = (p.area, p)
        if best[1] is None:
            raise GeoBuildError(
                f"county {props['fips']} has no ring large enough to draw"
            )
        circle = shapely.maximum_inscribed_circle(best[1], 0.5)
        cx, cy = shapely.get_coordinates(circle)[0]
        shapes.append(
            {
                "fips": props["fips"],
                "name": props["name"],
                "d": "".join(parts),
                "cx": round(float(cx), 1),
                "cy": round(float(cy), 1),
            }
        )
    return shapes, 1.0 / s


def svg_shapes(
    pack: StatePack, topo: Mapping[str, Any]
) -> tuple[list[dict[str, Any]], float]:
    """Return the county SVG records and metres per viewBox unit of a Topology."""
    items = decode_layers(topo)["counties"]
    simple = simplify_coverage([g for _, g in items], pack.geo.display.svg_tolerance_m)
    return svg_counties([(p, g) for (p, _), g in zip(items, simple, strict=True)])


def svg_module(
    pack: StatePack,
    topo: Mapping[str, Any],
    lock_file: Path,
    shaped: tuple[list[dict[str, Any]], float] | None = None,
) -> str:
    """Return the generated app module (the S09 CountyShape interface) from a built
    Topology: its counties, coverage-simplified again at svg_tolerance_m (shared
    borders stay shared), fitted into the map viewBox. The header cites the county
    source and its data.lock row (found by sha256) and the lock's sha256."""

    disp = pack.geo.display
    county = next(s for s in topo["sources"] if s["layer"] == "counties")
    row = next(
        (r for r in read_lock(lock_file).entries if r.sha256 == county["sha256"]), None
    )
    if row is None:
        raise GeoBuildError(f"data.lock has no row with sha256 {county['sha256']}")
    shapes, unit_m = shaped or svg_shapes(pack, topo)
    lock_sha = current_lock_sha(lock_file)
    head = [
        f"// Typed {pack.name} county outlines for the inline SVG map, generated by"
        " `b2p geo build` (session V06, ARCH-8); do not edit by hand, rebuild instead.",
        f"// Source: {row.url} (sha256 {row.sha256}, data.lock row {row.source},"
        f" Last-Modified {row.last_edit_date}, fetched {row.fetched_at.date()}),"
        f" {pack.name} rows only.",
        f"// Projected to {pack.metric_crs}, coverage-simplified with shared arcs at"
        f" {disp.tolerance_m:g} m (TopoJSON) then {disp.svg_tolerance_m:g} m (this"
        f" file), fitted into viewBox 0 0 {VIEW_W} {VIEW_H}; data.lock sha256"
        f" {lock_sha}.",
        "export interface CountyShape"
        " { fips: string; name: string; d: string; cx: number; cy: number }",
        "",
        "/** Metres of the metric CRS per viewBox unit (about; the projection is"
        " equal-area, not conformal). */",
        f"export const UNIT_METRES = {unit_m:.1f};",
        "/** Context shapes drawn under the counties; the build keeps only state rows,"
        " so there are none. */",
        "export const context: string[] = [];",
        "",
    ]
    body = ",\n".join(
        json.dumps(s, separators=(",", ":"), ensure_ascii=False) for s in shapes
    )
    return "\n".join(head) + f"export const counties: CountyShape[] = [\n{body},\n];\n"


# ------------------------------------------------------------------ fetch and build


@dataclass
class Fetched:
    spec: SourceSpec
    got: Downloaded
    attempts: list[str]


@dataclass
class BuildReport:
    files: list[tuple[str, int, str]] = field(default_factory=list)  # name, bytes, sha
    attempts: list[str] = field(default_factory=list)
    layer_bytes: dict[str, int] = field(default_factory=dict)
    topo_bytes: int = 0
    ts_bytes: int = 0
    arcs: int = 0
    crs: str = ""
    lock_sha: str = ""
    coverage_valid: dict[str, bool] = field(default_factory=dict)


def _fetch(spec: SourceSpec, root: Path, max_bytes: int, backoff_s: float) -> Fetched:
    """Download one file (one try per attempt, every try recorded); raise
    GeoBuildError after ATTEMPTS failures or at once when it is over max_bytes."""
    base = os.environ.get(BASE_URL_ENV, "").strip()
    url = f"{base.rstrip('/')}/{spec.file}" if base else spec.url
    tries: list[str] = []
    for n in range(1, ATTEMPTS + 1):
        stamp = dt.datetime.now(dt.UTC).replace(microsecond=0).isoformat()
        try:
            got = download(
                url,
                safe_child(root, f"tmp/geo/{spec.file}"),
                root=root,
                max_bytes=max_bytes,
                retries=0,
                allow_local_http=is_loopback_url(url),
            )
        except DownloadError as err:
            tries.append(f"{spec.file} attempt {n} at {stamp}: {err}")
            if "larger than" in str(err) or "byte limit" in str(err):
                raise GeoBuildError(f"{spec.file} refused: {err}", tries) from err
            if n < ATTEMPTS:
                time.sleep(backoff_s * 2 ** (n - 1))
            continue
        tries.append(
            f"{spec.file} attempt {n} at {stamp}: ok, {got.bytes} bytes,"
            f" sha256 {got.sha256}"
        )
        return Fetched(spec, got, tries)
    raise GeoBuildError(
        f"{spec.file} failed after {ATTEMPTS} attempts: {tries[-1]}", tries
    )


def _read(
    f: Fetched, state: str, extra_cols: Sequence[str] = ()
) -> tuple[dict[str, Any], Any]:
    """Read the state's rows of a fetched zip: id, name (and extra) columns plus WKB."""

    check_zip(f.got.path, MAX_UNZIPPED_BYTES)
    path = f"/vsizip/{f.got.path}"
    names = set(pyogrio.read_info(path)["fields"])
    cols = ["STATEFP", f.spec.id_field, f.spec.name_field, *extra_cols]
    missing = [c for c in cols if c not in names]
    if missing:
        raise GeoBuildError(f"{f.spec.file} lacks {missing}; it has {sorted(names)}")
    meta, table = pyogrio.read_arrow(path, columns=list(dict.fromkeys(cols)))
    if meta["crs"] is None:
        raise GeoBuildError(f"{f.spec.file} has no CRS")
    table = table.filter(pc.equal(table["STATEFP"], state))  # state rows, after reading
    if table.num_rows == 0:
        raise GeoBuildError(f"no STATEFP {state} rows in {f.spec.file}")
    return meta, table


def _lock_row(
    f: Fetched, licence: str, rows: int, ids: int, now: dt.datetime
) -> LockRow:
    return LockRow(
        source=f.spec.source,
        county_fips=None,
        url=f.spec.url,
        last_edit_date=f.got.last_modified or NOT_FOUND,
        rows=rows,
        distinct_ids=ids,
        sha256=f.got.sha256,
        licence_text=licence,
        licence_class=classify_licence(licence),
        fetched_at=now,
    )


def _join_file(
    pack: StatePack, spec: SourceSpec, f: Fetched, root: Path, now: dt.datetime
) -> tuple[Path, Any, LockRow]:
    """Return where one point join file goes in data/geo/<pack>, its table (the kept
    columns, id, name and WKB geometry in the source CRS, sorted by id) and its row."""
    meta, table = _read(f, pack.state_fips, spec.keep)
    geom = table[meta["geometry_name"] or "wkb_geometry"].cast(pa.binary())
    columns = {c: table[c] for c in dict.fromkeys([*spec.keep, spec.id_field])}
    out = pa.table(
        {**columns, spec.name_field: table[spec.name_field], "geometry": geom}
    ).sort_by(spec.id_field)
    out = out.replace_schema_metadata(
        {"crs": str(meta["crs"]), "source_sha256": f.got.sha256}
    )
    ids = int(pc.count_distinct(out[spec.id_field]).as_py())
    row = _lock_row(f, pack.geo.licence, out.num_rows, ids, now)
    key = next(k for k, v in pack.geo.point_join.items() if v == spec)
    return join_path(pack, key, root), out, row


def join_path(pack: StatePack, key: str, data: Path | None = None) -> Path:
    """Return the data/geo file of point join layer key (counties, house, senate)."""
    root = (data or data_dir()).resolve()
    return root / "geo" / pack.id / join_file(pack, key)


def build_point_join(
    pack_path: Path,
    keys: Sequence[str],
    *,
    data: Path | None = None,
    max_bytes: int | None = None,
    backoff_s: float = 2.0,
) -> BuildReport:
    """Fetch and write only the named point join files (Session V07: the House and
    Senate districts), never the display layers; one data.lock row per file, written
    only when every named file arrived and converted. Raises GeoBuildError (nothing
    written, no lock row) on any failed fetch or read. The raw zips are deleted."""

    pack = load_pack(pack_path)
    g = pack.geo
    unknown = sorted(set(keys) - set(g.point_join))
    if unknown or not keys:
        raise GeoBuildError(
            f"point join layers {unknown or 'none'} are not in the pack; it has "
            f"{sorted(g.point_join)}"
        )
    refuse_licence("geo", g.licence)
    root = (data or data_dir()).resolve()
    root.mkdir(parents=True, exist_ok=True)
    cap = max_bytes or g.max_bytes
    rep = BuildReport(crs=pack.metric_crs)
    specs = [g.point_join[k] for k in dict.fromkeys(keys)]
    fetched: dict[str, Fetched] = {}
    try:
        for spec in specs:
            try:
                f = _fetch(spec, root, cap, backoff_s)
            except GeoBuildError as err:
                rep.attempts += err.attempts
                raise GeoBuildError(str(err), rep.attempts) from err
            rep.attempts += f.attempts
            fetched[spec.source] = f
        now = dt.datetime.now(dt.UTC).replace(microsecond=0)
        made = [
            _join_file(pack, spec, fetched[spec.source], root, now) for spec in specs
        ]
        # Lock-only rows (no layer object): append_lock_only also makes the
        # generation of the new lock sha and moves data/current to it (V07b).
        rep.lock_sha = append_lock_only([row for _, _, row in made], data=root)
        for path, table, _ in made:
            path.parent.mkdir(parents=True, exist_ok=True)
            with atomic_path(path) as tmp:
                pq.write_table(table, tmp)
        rep.files = [
            (s.file, fetched[s.source].got.bytes, fetched[s.source].got.sha256)
            for s in specs
        ]
        return rep
    finally:
        for f in fetched.values():
            f.got.path.unlink(missing_ok=True)


def build(
    pack_path: Path,
    *,
    topo_path: Path,
    ts_path: Path,
    data: Path | None = None,
    max_bytes: int | None = None,
    backoff_s: float = 2.0,
) -> BuildReport:
    """Run the geo build of one state pack; see the module text. Raises GeoBuildError
    (nothing written, no lock row) on any failed fetch, read or budget check."""

    pack = load_pack(pack_path)
    g = pack.geo
    refuse_licence("geo", g.licence)
    root = (data or data_dir()).resolve()
    root.mkdir(parents=True, exist_ok=True)
    cap = max_bytes or g.max_bytes
    rep = BuildReport(crs=pack.metric_crs)
    specs = [*g.display.layers.values(), *g.point_join.values()]
    fetched: dict[str, Fetched] = {}
    try:
        for spec in specs:
            try:
                f = _fetch(spec, root, cap, backoff_s)
            except GeoBuildError as err:
                rep.attempts += err.attempts
                raise GeoBuildError(str(err), rep.attempts) from err
            rep.attempts += f.attempts
            fetched[spec.source] = f
        now = dt.datetime.now(dt.UTC).replace(microsecond=0)
        rows: list[LockRow] = []
        layers: dict[str, list[tuple[dict[str, Any], Any]]] = {}
        sources = []
        for key, spec in g.display.layers.items():
            f = fetched[spec.source]
            meta, table = _read(f, pack.state_fips)
            ids = table[spec.id_field].to_pylist()
            names = table[spec.name_field].to_pylist()
            geoms = shapely.from_wkb(
                np.asarray(
                    table[meta["geometry_name"] or "wkb_geometry"].to_pylist(),
                    dtype=object,
                )
            )
            geoms = project(list(geoms), meta["crs"], pack.metric_crs)
            rep.coverage_valid[key] = bool(
                shapely.coverage_is_valid(np.asarray(geoms, dtype=object))
            )
            simple = simplify_coverage(geoms, g.display.tolerance_m)
            id_key = "fips" if key == "counties" else "id"
            items = [
                ({id_key: i, "name": n}, s)
                for i, n, s in zip(ids, names, simple, strict=True)
            ]
            items.sort(
                key=lambda it: (
                    (it[0]["name"], it[0][id_key])
                    if key == "counties"
                    else it[0][id_key]
                )
            )
            layers[key] = items
            rows.append(_lock_row(f, g.licence, table.num_rows, len(set(ids)), now))
            sources.append(
                {
                    "layer": key,
                    "source": spec.source,
                    "url": spec.url,
                    "sha256": f.got.sha256,
                    "last_modified": str(f.got.last_modified or NOT_FOUND),
                }
            )
        # Point join files: names, codes and full geometry in the source CRS, in data/.
        joins: list[tuple[Path, Any]] = []
        for spec in g.point_join.values():
            path, out, row = _join_file(pack, spec, fetched[spec.source], root, now)
            joins.append((path, out))
            rows.append(row)
        topo = encode_topology(
            layers,
            g.display.quantization,
            extra={
                "crs": pack.metric_crs,
                "state": pack.state_fips,
                "sources": sources,
                "simplify_tolerance_m": g.display.tolerance_m,
            },
        )
        topo_bytes = (
            json.dumps(topo, separators=(",", ":"), ensure_ascii=False).encode("utf-8")
            + b"\n"
        )
        rep.topo_bytes, rep.arcs = len(topo_bytes), len(topo["arcs"])
        for key in layers:
            one = {**topo, "objects": {key: topo["objects"][key]}}
            rep.layer_bytes[key] = len(
                json.dumps(one["objects"], separators=(",", ":"))
            )
        rep.layer_bytes["arcs"] = len(json.dumps(topo["arcs"], separators=(",", ":")))
        if problems := check_topology(topo):
            raise GeoBuildError(
                "the quantization grid broke shapes; raise geo.display.quantization: "
                + "; ".join(problems[:5])
            )
        if rep.topo_bytes > BUDGET_BYTES:
            raise GeoBuildError(
                f"the TopoJSON is {rep.topo_bytes:,} bytes, over the "
                f"{BUDGET_BYTES:,} byte budget"
            )
        lock_file = lock_path()
        shaped = svg_shapes(pack, topo)  # before the lock write: it may still fail
        rep.lock_sha = append_lock_only(rows, data=root)  # V07b: moves current
        ts = svg_module(pack, topo, lock_file, shaped)
        rep.ts_bytes = len(ts.encode("utf-8"))
        for path, table in joins:
            path.parent.mkdir(parents=True, exist_ok=True)
            with atomic_path(path) as tmp:
                pq.write_table(table, tmp)
        topo_path.parent.mkdir(parents=True, exist_ok=True)
        ts_path.parent.mkdir(parents=True, exist_ok=True)
        atomic_write(topo_path, topo_bytes)
        atomic_write(ts_path, ts)
        rep.files = [
            (s.file, fetched[s.source].got.bytes, fetched[s.source].got.sha256)
            for s in specs
        ]
        return rep
    finally:
        for f in fetched.values():
            f.got.path.unlink(missing_ok=True)


def default_outputs(pack: StatePack) -> tuple[Path, Path]:
    """Return where the app imports the build: the TopoJSON and the SVG module."""
    return (
        REPO / "app" / "src" / "map" / "geo" / f"{pack.id}.topo.json",
        REPO / "app" / "src" / "map" / f"{pack.id}MapData.ts",
    )
