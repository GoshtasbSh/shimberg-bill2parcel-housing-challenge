"""These tests check the ARCH-8 geo build (b2p.geo): shared-arc TopoJSON, coverage
simplification without gaps or overlaps, the CRS read from the state pack, projected
distances, the lock rows of a fetch and the committed Florida build. Session V06 made
them; unit tests use tiny synthetic polygons and a loopback server, never the network.
"""

import hashlib
import io
import json
import zipfile
from pathlib import Path
from typing import Any

import pyarrow as pa
import pyogrio
import pyproj
import pytest
import shapely
import yaml
from b2p import geo
from b2p.datalock import read_lock
from synth import local_server

REPO = Path(__file__).resolve().parents[2]
TOPO = REPO / "app" / "src" / "map" / "geo" / "fl.topo.json"
MAP_TS = REPO / "app" / "src" / "map" / "flMapData.ts"
PACK = REPO / "states" / "fl.yaml"
NAD83 = "EPSG:4269"


# ---------------------------------------------------------------- topology unit tests


def test_two_adjacent_squares_store_the_shared_edge_once() -> None:
    left = shapely.box(0, 0, 1000, 1000)
    right = shapely.box(1000, 0, 2000, 1000)
    topo = geo.encode_topology(
        {"squares": [({"id": "a"}, left), ({"id": "b"}, right)]}, quantization=1001
    )
    arcs = geo.decode_arcs(topo)
    shared = [
        a for a in arcs if {tuple(p) for p in a} == {(1000.0, 0.0), (1000.0, 1000.0)}
    ]
    assert len(shared) == 1, "the shared edge must be one arc"
    assert len(arcs) == 3  # the shared edge plus one outer chain per square
    geoms = topo["objects"]["squares"]["geometries"]
    used = [{i if i >= 0 else ~i for ring in g["arcs"] for i in ring} for g in geoms]
    idx = arcs.index(shared[0])
    assert idx in used[0] and idx in used[1]
    # One square walks the shared arc forward, the other backward.
    signs = {
        i >= 0
        for g in geoms
        for ring in g["arcs"]
        for i in ring
        if (i if i >= 0 else ~i) == idx
    }
    assert signs == {True, False}


def test_topology_round_trip_keeps_shapes_and_holes() -> None:
    donut = shapely.box(0, 0, 3000, 3000).difference(
        shapely.box(1000, 1000, 2000, 2000)
    )
    hole_fill = shapely.box(1000, 1000, 2000, 2000)
    island = shapely.MultiPolygon(
        [shapely.box(4000, 0, 4500, 500), shapely.box(5000, 5000, 5500, 5500)]
    )
    layer = [({"id": "d"}, donut), ({"id": "h"}, hole_fill), ({"id": "i"}, island)]
    topo = geo.encode_topology({"t": layer}, quantization=5501)
    back = geo.decode_layers(topo)["t"]
    assert [p["id"] for p, _ in back] == ["d", "h", "i"]
    for (_, want), (_, got) in zip(layer, back, strict=True):
        assert got.symmetric_difference(want).area < 1e-6
    # The hole ring and the enclave ring are the same cycle: stored once.
    assert len(geo.decode_arcs(topo)) == 4


def _wiggly_pair() -> list[shapely.Geometry]:
    """Two polygons sharing a 200-vertex wiggly border (a valid coverage)."""
    border = [(1000.0 + (37.0 if i % 2 else -41.0), 10.0 * i) for i in range(201)]
    left = shapely.Polygon([(0, 0), *border, (0, 2000)])
    right = shapely.Polygon([(2000, 0), (2000, 2000), *reversed(border)])
    return [left, right]


def test_coverage_simplify_leaves_no_gap_or_overlap() -> None:
    pair = _wiggly_pair()
    assert shapely.coverage_is_valid(pair)
    out = geo.simplify_coverage(pair, tolerance=150.0)
    assert sum(len(shapely.get_coordinates(g)) for g in out) < sum(
        len(shapely.get_coordinates(g)) for g in pair
    )
    assert shapely.coverage_is_valid(out)
    assert out[0].intersection(out[1]).area < 1e-6  # no overlap
    union = shapely.union_all(out)
    assert union.area == pytest.approx(sum(g.area for g in out), abs=1e-6)  # no gap
    assert shapely.get_num_interior_rings(union) == 0
    topo = geo.encode_topology({"p": [({}, g) for g in out]}, quantization=2001)
    decoded = [g for _, g in geo.decode_layers(topo)["p"]]
    assert decoded[0].intersection(decoded[1]).area < 1e-6
    assert shapely.union_all(decoded).area == pytest.approx(
        decoded[0].area + decoded[1].area, abs=1e-6
    )


def test_a_grid_too_coarse_for_a_narrow_wedge_is_caught() -> None:
    # A 3 km arm that turns back at under 2 degrees (as House district 80 does in the
    # 2025 cb file): valid in floats, crossing itself on a coarse grid.
    wedge = shapely.Polygon([(0, 0), (3000, 0), (3000, 60), (40, 10), (0, 1000)])
    assert wedge.is_valid
    coarse = geo.encode_topology({"w": [({}, wedge)]}, quantization=30)
    fine = geo.encode_topology({"w": [({}, wedge)]}, quantization=3001)
    assert geo.check_topology(coarse) != []
    assert geo.check_topology(fine) == []


# ---------------------------------------------------------------- CRS and distances


def _pack(tmp: Path, crs: str) -> Path:
    """A copy of the Florida pack with another metric CRS (its URLs unchanged)."""
    real = yaml.safe_load(PACK.read_text(encoding="utf-8"))
    real["metric_crs"] = crs
    path = tmp / "xx.yaml"
    path.write_text(
        "# Synthetic state pack for tests.\n" + yaml.safe_dump(real), encoding="utf-8"
    )
    return path


def test_pack_crs_is_read_from_the_pack(tmp_path: Path) -> None:
    assert geo.load_pack(PACK).metric_crs == "EPSG:6439"
    other = geo.load_pack(_pack(tmp_path, "EPSG:26917"))
    assert other.metric_crs == "EPSG:26917"
    square = shapely.box(-82.5, 29.5, -82.4, 29.6)
    a = geo.project([square], NAD83, geo.load_pack(PACK).metric_crs)[0]
    b = geo.project([square], NAD83, other.metric_crs)[0]
    assert shapely.hausdorff_distance(a, b) > 1000  # a planted CRS moves the output


# Two test points (not data): about Pensacola and Key West, to 0.001 degree.
_P1 = (-87.216, 30.421)
_P2 = (-81.800, 24.555)
# EPSG:6439 is an Albers equal-area projection with standard parallels 24 and 31.5 N;
# between them the scale error is well under 0.2 percent (measured 0.03 percent here).
DISTANCE_TOLERANCE = 0.002


def test_projected_distance_matches_the_geodesic_within_0_2_percent() -> None:
    crs = geo.load_pack(PACK).metric_crs
    a, b = geo.project([shapely.Point(*_P1), shapely.Point(*_P2)], NAD83, crs)
    flat = shapely.distance(a, b)
    _, _, geodesic = pyproj.Geod(ellps="GRS80").inv(*_P1, *_P2)
    assert abs(flat / geodesic - 1) < DISTANCE_TOLERANCE


# ---------------------------------------------------------------- fetch and lock rows


def _zip(name: str, rows: list[dict[str, str]], boxes: list[shapely.Geometry]) -> bytes:
    """A zipped synthetic shapefile in NAD83 degrees, one polygon per row."""
    import tempfile

    with tempfile.TemporaryDirectory() as tmp:
        folder = Path(tmp)
        columns = {k: [r[k] for r in rows] for k in rows[0]}
        wkb = pa.array(shapely.to_wkb(boxes), pa.binary())
        table = pa.table({**columns, "geometry": wkb})
        pyogrio.write_arrow(
            table,
            folder / f"{name}.shp",
            geometry_name="geometry",
            geometry_type="Polygon",
            crs=NAD83,
            driver="ESRI Shapefile",
        )
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
            for p in sorted(folder.glob(f"{name}.*")):
                zf.write(p, p.name)
        return buf.getvalue()


def _grid(n: int) -> list[shapely.Geometry]:
    return [shapely.box(-83.0 + 0.2 * i, 29.0, -82.8 + 0.2 * i, 29.2) for i in range(n)]


def _synthetic_routes() -> dict[str, bytes]:
    county_rows = [
        {"STATEFP": "12", "COUNTYFP": "001", "GEOID": "12001", "NAME": "Synthetic A"},
        {"STATEFP": "12", "COUNTYFP": "003", "GEOID": "12003", "NAME": "Synthetic B"},
        {"STATEFP": "13", "COUNTYFP": "001", "GEOID": "13001", "NAME": "Not Florida"},
    ]
    boxes = _grid(2) + [shapely.box(-84.0, 31.0, -83.8, 31.2)]
    house = [{"STATEFP": "12", "SLDLST": "001", "NAMELSAD": "Synthetic House 1"}]
    senate = [{"STATEFP": "12", "SLDUST": "001", "NAMELSAD": "Synthetic Senate 1"}]
    whole = [shapely.box(-83.0, 29.0, -82.6, 29.2)]
    tl_house = [h | {"GEOID": "12001", "LSAD": "LL"} for h in house]
    tl_senate = [h | {"GEOID": "12001", "LSAD": "LU"} for h in senate]
    return {
        "/cb_2025_us_county_500k.zip": _zip(
            "cb_2025_us_county_500k", county_rows, boxes
        ),
        "/cb_2025_12_sldl_500k.zip": _zip("cb_2025_12_sldl_500k", house, whole),
        "/cb_2025_12_sldu_500k.zip": _zip("cb_2025_12_sldu_500k", senate, whole),
        "/tl_2025_us_county.zip": _zip("tl_2025_us_county", county_rows, boxes),
        "/tl_2025_12_sldl.zip": _zip("tl_2025_12_sldl", tl_house, whole),
        "/tl_2025_12_sldu.zip": _zip("tl_2025_12_sldu", tl_senate, whole),
    }


def _outputs(tmp: Path) -> dict[str, Path]:
    return {
        "topo": tmp / "out" / "xx.topo.json",
        "ts": tmp / "out" / "xxMapData.ts",
        "data": tmp / "data",
    }


def test_build_writes_one_lock_row_per_file_with_the_file_sha(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    routes = _synthetic_routes()
    out = _outputs(tmp_path)
    with local_server(routes) as base:
        monkeypatch.setenv(geo.BASE_URL_ENV, base)
        pack = _pack(tmp_path, "EPSG:6439")
        report = geo.build(
            pack, topo_path=out["topo"], ts_path=out["ts"], data=out["data"]
        )
    lock = read_lock(geo.lock_path())
    by_url = {str(r.url).rsplit("/", 1)[1]: r for r in lock.entries}
    assert len(lock.entries) == 6
    for path, body in routes.items():
        row = by_url[path.lstrip("/")]
        assert row.sha256 == hashlib.sha256(body).hexdigest()
        assert row.licence_class == "permissive"
        assert row.county_fips is None
    assert by_url["cb_2025_us_county_500k.zip"].rows == 2  # Florida rows only
    topo = json.loads(out["topo"].read_text(encoding="utf-8"))
    assert topo["crs"] == "EPSG:6439"
    assert {s["sha256"] for s in topo["sources"]} == {
        by_url[k].sha256 for k in by_url if k.startswith("cb_")
    }
    assert [n for n, _, _ in report.files] and not list(
        (out["data"] / "tmp").glob("*.zip")
    )
    assert (out["data"] / "geo" / "fl" / "tl_2025_county.parquet").is_file()
    ts = out["ts"].read_text(encoding="utf-8")
    assert by_url["cb_2025_us_county_500k.zip"].sha256 in ts
    assert '"name":"Synthetic A"' in ts and "Not Florida" not in ts


def test_build_moves_data_current_to_the_new_lock_generation(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """V07b: the geo build rows are lock-only rows, so data/current moves to the
    generation of the new lock sha and `b2p data verify` still agrees."""
    from b2p.datalock import (
        _make_gen,
        _swap_current,
        current_lock_sha,
        pinned,
        verify_lock,
    )

    out = _outputs(tmp_path)
    out["data"].mkdir(parents=True, exist_ok=True)
    old = current_lock_sha(geo.lock_path())
    _make_gen(out["data"], old, {})
    _swap_current(out["data"], old)
    with local_server(_synthetic_routes()) as base:
        monkeypatch.setenv(geo.BASE_URL_ENV, base)
        pack = _pack(tmp_path, "EPSG:6439")
        geo.build(pack, topo_path=out["topo"], ts_path=out["ts"], data=out["data"])
    new = current_lock_sha(geo.lock_path())
    assert new != old
    assert pinned(out["data"]).lock_sha == new
    assert verify_lock(geo.lock_path(), out["data"]) == []


def test_a_planted_crs_changes_the_display_output(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    routes = _synthetic_routes()
    texts = []
    for crs in ("EPSG:6439", "EPSG:26917"):
        here = tmp_path / crs.replace(":", "-")
        here.mkdir()
        out = _outputs(here)
        with local_server(routes) as base:
            monkeypatch.setenv(geo.BASE_URL_ENV, base)
            pack = _pack(here, crs)
            geo.build(pack, topo_path=out["topo"], ts_path=out["ts"], data=out["data"])
        topo = json.loads(out["topo"].read_text(encoding="utf-8"))
        assert topo["crs"] == crs
        texts.append(topo["transform"])
    assert texts[0] != texts[1]


def test_a_failed_fetch_writes_no_lock_row_and_no_output(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    routes = _synthetic_routes()
    del routes["/cb_2025_12_sldu_500k.zip"]
    out = _outputs(tmp_path)
    with local_server(routes) as base:
        monkeypatch.setenv(geo.BASE_URL_ENV, base)
        pack = _pack(tmp_path, "EPSG:6439")
        with pytest.raises(geo.GeoBuildError) as err:
            geo.build(
                pack,
                topo_path=out["topo"],
                ts_path=out["ts"],
                data=out["data"],
                backoff_s=0,
            )
    assert "cb_2025_12_sldu_500k.zip" in str(err.value)
    assert len(err.value.attempts) >= 3  # every attempt is recorded
    assert read_lock(geo.lock_path()).entries == []
    assert not out["topo"].exists() and not out["ts"].exists()


def test_a_file_over_the_size_cap_is_refused_before_its_body(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    routes = _synthetic_routes()
    out = _outputs(tmp_path)
    with local_server(routes) as base:
        monkeypatch.setenv(geo.BASE_URL_ENV, base)
        pack = _pack(tmp_path, "EPSG:6439")
        with pytest.raises(geo.GeoBuildError) as err:
            geo.build(
                pack,
                topo_path=out["topo"],
                ts_path=out["ts"],
                data=out["data"],
                max_bytes=1000,
                backoff_s=0,
            )
    assert "larger than" in str(err.value)
    assert read_lock(geo.lock_path()).entries == []


# ---------------------------------------------------------------- the committed build


def _real() -> dict[str, Any]:
    return json.loads(TOPO.read_text(encoding="utf-8"))


def test_real_build_fits_the_150_kb_budget() -> None:
    assert TOPO.stat().st_size <= geo.BUDGET_BYTES == 150_000
    counts = {k: len(v["geometries"]) for k, v in _real()["objects"].items()}
    assert counts == {"counties": 67, "house": 120, "senate": 40}


def test_real_build_cites_the_lock_rows() -> None:
    topo = _real()
    assert topo["crs"] == geo.load_pack(PACK).metric_crs
    rows = {r.sha256: r for r in read_lock(REPO / "data.lock").entries}
    for src in topo["sources"]:
        row = rows[src["sha256"]]
        assert str(row.url) == src["url"] and row.source == src["source"]
    ts = MAP_TS.read_text(encoding="utf-8")
    county = next(s for s in topo["sources"] if s["layer"] == "counties")
    assert county["sha256"] in ts and county["url"] in ts


# Largest distance between the outline of the union of each district layer and the
# outline of the union of counties after the shared simplification (metres). The
# 2026-11-07 build measured 444 m (House) and 291 m (Senate) at a 400 m tolerance.
COAST_MAX_DEVIATION_M = 600.0


def test_real_build_district_coasts_match_the_county_coast() -> None:
    layers = geo.decode_layers(_real())
    outline = {
        k: shapely.union_all([g for _, g in v]).boundary for k, v in layers.items()
    }
    for name in ("house", "senate"):
        dev = shapely.hausdorff_distance(outline[name], outline["counties"])
        assert dev <= COAST_MAX_DEVIATION_M, f"{name} coast deviates {dev:.0f} m"
    for name, items in layers.items():
        geoms = [g for _, g in items]
        union = shapely.union_all(geoms)
        assert union.area == pytest.approx(sum(g.area for g in geoms), rel=1e-6), name
