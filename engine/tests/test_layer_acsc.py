# These tests check the Areas of Critical State Concern layer, layers/acsc-boundaries.
# Session 03 made them; a synthetic copy of the FDEP Map Direct layer 5 is served
# from 127.0.0.1 with the real field names (NAME, CNTYS, FGDLAQDATE) and codes.
import datetime as dt
import json
import time
from collections.abc import Iterator
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlsplit

import pyarrow.parquet as pq
import pytest
import shapely
import shapely.geometry
from b2p import arcgis
from b2p.manifests import load_layer
from b2p.registry import fetch_function, fetch_layer
from synth import Routes, copy_real_layers, layer_path, local_server
from test_arcgis_guards import star

LAYER = "/arcgis/rest/services/Map_Direct/Program_Support/MapServer/5"
# 2010-04-19 00:00:00 UTC in epoch milliseconds, as the real FGDLAQDATE is written.
ACQ_2010 = 1_271_635_200_000
ACQ_2009 = 1_230_768_000_000  # 2009-01-01 00:00:00 UTC
SQUARE = [[[-0.05, -0.05], [0.05, -0.05], [0.05, 0.05], [-0.05, 0.05], [-0.05, -0.05]]]


def square_at(lon: float, lat: float, size: float = 1.0) -> dict[str, Any]:
    ring = [[lon + x * size * 10, lat + y * size * 10] for x, y in SQUARE[0]]
    return {"type": "Polygon", "coordinates": [ring]}


def area(oid: int, name: str, cntys: str, geometry: Any) -> dict[str, Any]:
    props = {"NAME": name, "CNTYS": cntys, "FGDLAQDATE": ACQ_2010, "OBJECTID": oid}
    return {"type": "Feature", "id": oid, "geometry": geometry, "properties": props}


def syn_areas() -> list[dict[str, Any]]:
    """Five synthetic areas named and coded like the real layer; KEY WEST touches
    FLORIDA KEYS along an edge, as the real polygons do."""
    keys = square_at(-81.0, 24.7)
    key_west = {
        "type": "Polygon",
        "coordinates": [
            [[-81.8, 24.5], [-81.5, 24.5], [-81.5, 24.6], [-81.8, 24.6], [-81.8, 24.5]]
        ],
    }
    return [
        area(1, "APALACHICOLA", "FRANKLIN", square_at(-84.99, 29.73, 0.02)),
        area(2, "GREEN SWAMP", "POLK,LAKE", square_at(-81.8, 28.3)),
        area(3, "FLORIDA KEYS", "MONROE", keys),
        area(4, "KEY WEST", "MONROE", key_west),
        area(5, "BIG CYPRESS", "COLLIER, MONROE, MIAMI-DADE", square_at(-81.2, 26.0)),
    ]


class FdepLike(Routes):
    """Answers like the FDEP MapServer layer from the state dict given as routes."""

    def do_GET(self) -> None:
        state: dict[str, Any] = self.server.routes  # type: ignore[attr-defined]
        parts = urlsplit(self.path)
        query = {k: v[0] for k, v in parse_qs(parts.query).items()}
        if parts.path == LAYER:
            body: Any = {
                "name": "Areas of Critical State Concern",
                "maxRecordCount": 4000,
                "objectIdField": "OBJECTID",
                "fields": [{"name": "OBJECTID", "type": "esriFieldTypeOID"}],
                "advancedQueryCapabilities": {"supportsPagination": True},
            }
        elif parts.path != LAYER + "/query":
            self.send_error(404, "no synthetic layer here")
            return
        elif "raw" in state:
            body = state["raw"]
        elif query.get("returnCountOnly") == "true":
            body = {"count": state.get("count", len(state["features"]))}
        else:
            start, size = int(query["resultOffset"]), int(query["resultRecordCount"])
            page = state["features"][start : start + size]
            body = {"type": "FeatureCollection", "features": page}
        data = body if isinstance(body, bytes) else json.dumps(body).encode()
        self.send_response(200)
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)


@pytest.fixture(autouse=True)
def data(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    folder = tmp_path / "data"
    monkeypatch.setenv("B2P_DATA_DIR", str(folder))
    return folder


@pytest.fixture
def layers(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    folder = copy_real_layers(tmp_path / "layers")
    monkeypatch.setenv("B2P_LAYERS_DIR", str(folder))
    return folder


@pytest.fixture
def state() -> dict[str, Any]:
    return {"features": syn_areas()}


@pytest.fixture
def server(state: dict[str, Any], monkeypatch: pytest.MonkeyPatch) -> Iterator[str]:
    with local_server(state, FdepLike) as base:  # type: ignore[arg-type]
        monkeypatch.setenv("B2P_ACSC_BASE_URL", base)
        yield base


def run_fetch(layers: Path, tmp_path: Path, counties: list[int] | None = None) -> Any:
    out = tmp_path / "out"
    out.mkdir(exist_ok=True)
    snap = fetch_function("acsc-boundaries", layers)(out, counties)
    return snap, out / "acsc-boundaries.parquet"


def areas_at(path: Path, lon: float, lat: float) -> list[str]:
    table = pq.read_table(path)
    point = shapely.geometry.Point(lon, lat)
    shapes = shapely.from_wkb(table["geometry"].to_pylist())
    names = table["name"].to_pylist()
    return [n for n, g in zip(names, shapes, strict=True) if g.covers(point)]


def test_fetch_writes_one_row_per_area_with_name_counties_and_geometry(
    server: str, layers: Path, tmp_path: Path
) -> None:
    _, path = run_fetch(layers, tmp_path)
    table = pq.read_table(path)
    assert table.column_names == ["name", "counties", "geometry"]
    assert table["name"].to_pylist() == [
        "APALACHICOLA",
        "BIG CYPRESS",
        "FLORIDA KEYS",
        "GREEN SWAMP",
        "KEY WEST",
    ]


def test_fetch_writes_the_county_list_with_one_comma_and_space_between_names(
    server: str, layers: Path, tmp_path: Path
) -> None:
    _, path = run_fetch(layers, tmp_path)
    table = pq.read_table(path).to_pydict()
    counties = dict(zip(table["name"], table["counties"], strict=True))
    assert counties["GREEN SWAMP"] == "POLK, LAKE"
    assert counties["BIG CYPRESS"] == "COLLIER, MONROE, MIAMI-DADE"


def test_fetch_keeps_every_florida_area_when_only_alachua_is_requested(
    server: str, layers: Path, tmp_path: Path
) -> None:
    snap, path = run_fetch(layers, tmp_path, [11])
    assert pq.read_metadata(path).num_rows == 5
    assert snap.rows == 5


def test_a_synthetic_monroe_point_falls_in_the_florida_keys_area_only(
    server: str, layers: Path, tmp_path: Path
) -> None:
    _, path = run_fetch(layers, tmp_path)
    assert areas_at(path, -81.0, 24.7) == ["FLORIDA KEYS"]


def test_an_alachua_point_falls_in_no_area(
    server: str, layers: Path, tmp_path: Path
) -> None:
    _, path = run_fetch(layers, tmp_path)
    assert areas_at(path, -82.3248, 29.6516) == []


def test_snapshot_date_is_the_latest_fgdl_acquisition_date(
    server: str, layers: Path, state: dict[str, Any], tmp_path: Path
) -> None:
    for feature in state["features"][:2]:
        feature["properties"]["FGDLAQDATE"] = ACQ_2009
    snap, _ = run_fetch(layers, tmp_path)
    assert snap.date == dt.date(2010, 4, 19)


def test_fetch_repairs_a_self_intersecting_ring_into_a_valid_polygon(
    server: str, layers: Path, state: dict[str, Any], tmp_path: Path
) -> None:
    bowtie = [[-81.8, 24.5], [-81.5, 24.6], [-81.5, 24.5], [-81.8, 24.6], [-81.8, 24.5]]
    state["features"][3]["geometry"] = {"type": "Polygon", "coordinates": [bowtie]}
    _, path = run_fetch(layers, tmp_path)
    for wkb in pq.read_table(path)["geometry"].to_pylist():
        shape = shapely.from_wkb(wkb)
        assert shape.is_valid
        assert shape.geom_type in ("Polygon", "MultiPolygon")


def test_fetch_refuses_a_2001_vertex_star_area_quickly_and_writes_nothing(
    server: str,
    layers: Path,
    state: dict[str, Any],
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(arcgis, "REPAIR_SECONDS", 2.0)
    state["features"][3]["geometry"] = star(2001)
    started = time.monotonic()
    with pytest.raises(ValueError, match="took over 2 s|byte memory cap"):
        run_fetch(layers, tmp_path)
    assert time.monotonic() - started < 20
    assert not (tmp_path / "out" / "acsc-boundaries.parquet").exists()


def test_fetch_raises_when_the_server_answers_an_arcgis_error_body(
    server: str, layers: Path, state: dict[str, Any], tmp_path: Path
) -> None:
    state["raw"] = {"error": {"code": 500, "message": "Unable to complete operation"}}
    with pytest.raises(ValueError, match="Unable to complete"):
        run_fetch(layers, tmp_path)


def test_fetch_raises_when_the_server_answers_an_html_page(
    server: str, layers: Path, state: dict[str, Any], tmp_path: Path
) -> None:
    state["raw"] = b"<html><body>Service temporarily unavailable</body></html>"
    with pytest.raises(ValueError, match="JSON"):
        run_fetch(layers, tmp_path)


def test_fetch_raises_when_the_layer_holds_no_areas(
    server: str, layers: Path, state: dict[str, Any], tmp_path: Path
) -> None:
    state["features"] = []
    with pytest.raises(ValueError, match="no areas"):
        run_fetch(layers, tmp_path)


def test_fetch_raises_when_an_area_has_a_blank_name(
    server: str, layers: Path, state: dict[str, Any], tmp_path: Path
) -> None:
    state["features"][2]["properties"]["NAME"] = " "
    with pytest.raises(ValueError, match="name"):
        run_fetch(layers, tmp_path)


def test_fetch_raises_when_an_area_has_no_geometry(
    server: str, layers: Path, state: dict[str, Any], tmp_path: Path
) -> None:
    state["features"][1]["geometry"] = None
    with pytest.raises(ValueError, match="polygon"):
        run_fetch(layers, tmp_path)


def test_fetch_raises_when_an_area_is_a_point_not_a_polygon(
    server: str, layers: Path, state: dict[str, Any], tmp_path: Path
) -> None:
    state["features"][1]["geometry"] = {"type": "Point", "coordinates": [-81.8, 28.3]}
    with pytest.raises(ValueError, match="polygon"):
        run_fetch(layers, tmp_path)


def test_fetch_refuses_a_plain_http_override_to_a_remote_host(
    layers: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("B2P_ACSC_BASE_URL", "http://example.org")
    with pytest.raises(ValueError, match="refusing"):
        run_fetch(layers, tmp_path)


def test_layer_manifest_is_valid_and_states_the_join_rule(layers: Path) -> None:
    manifest = load_layer(layers / "acsc-boundaries" / "manifest.yaml")
    assert manifest.fetch_command == "b2p data fetch acsc-boundaries"
    assert manifest.fields == ["name", "counties", "geometry"]
    assert "in_acsc" in manifest.join_key
    assert "alphabetical" in manifest.join_key


def test_b2p_fetch_marks_the_layer_connected_statewide_with_five_rows(
    server: str, layers: Path, data: Path
) -> None:
    state = fetch_layer("acsc-boundaries", [11], layers)
    assert (state.status, state.manifest and state.manifest.coverage) == (
        "connected",
        "statewide",
    )
    assert state.manifest and state.manifest.snapshot
    assert state.manifest.snapshot.rows == 5
    assert (layer_path(data, "acsc-boundaries") / "acsc-boundaries.parquet").is_file()


def test_a_failed_fetch_keeps_the_old_data_and_manifest(
    server: str, layers: Path, state: dict[str, Any], data: Path
) -> None:
    fetch_layer("acsc-boundaries", None, layers)
    path = layers / "acsc-boundaries" / "manifest.yaml"
    before = (path.read_text(encoding="utf-8"), _bytes(data))
    state["count"] = 6  # the pages then hold fewer areas than the count
    with pytest.raises(ValueError, match="6"):
        fetch_layer("acsc-boundaries", None, layers)
    assert (path.read_text(encoding="utf-8"), _bytes(data)) == before


def _bytes(data: Path) -> bytes:
    return (
        layer_path(data, "acsc-boundaries") / "acsc-boundaries.parquet"
    ).read_bytes()
