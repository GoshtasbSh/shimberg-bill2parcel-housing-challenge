# These tests check the zoning-verified layer: zoning polygons, each with a class.
# Session 03 made them; a synthetic ArcGIS layer shaped like Alachua ZoningCountyWide is
# served from 127.0.0.1, with the same field names, coded JURIS domain and zone codes.
import datetime as dt
import json
from collections.abc import Iterator
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlsplit

import pyarrow.parquet as pq
import pytest
import shapely
import yaml
from b2p.manifests import load_layer
from b2p.registry import fetch_function, fetch_layer
from synth import REAL_LAYERS, Routes, copy_real_layers, local_server

LAYER = "/arcgis/rest/services/ZoningCountyWide/FeatureServer/0"
CLASSES_YAML = REAL_LAYERS / "zoning-verified" / "classes.yaml"
EIGHT = {
    "single_family",
    "two_family",
    "multifamily",
    "mixed",
    "commercial",
    "industrial",
    "agricultural",
    "other",
}
# 2026-08-26 00:00:00 UTC in epoch milliseconds, as ArcGIS writes lastEditDate.
LAST_EDIT_MS = 1_787_702_400_000
JURIS = [
    (0, "Alachua County"),
    (100, "Alachua"),
    (300, "Gainesville"),
    (800, "Newberry"),
    (900, "Waldo"),
    (1000, "Undefined"),
]
# (JURIS, ZONECODE, ZONEDISTRICT, ZONEDEFIN) shaped like the real layer read 2026-10-04.
ROWS: list[tuple[int, str | None, str | None, str | None]] = [
    (0, "0100A", "A", "Agricultural (A)"),
    (0, "0100R-1A", "R-1A", "Residential Single Family (R-1A)"),
    (0, "0100R-2", "R-2", "Residential Multi-Family (R-2)"),
    (0, "0100BR", "BR", "Business, Retail Sales, and Services (BR)"),
    (0, "0100MS", "MS", "Manufacturing and Services Industrial (MS)"),
    (100, "0101RSF-6", "RSF-6", "Residential, Single Family(RSF-5)"),
    (300, "0103SF", "SF", "Single Family"),
    (300, "0103RC", "RC", "Residential Conservation (RC)"),
    (300, "0103U6", "U6", "Urban 6"),
    (300, None, None, None),
    (800, "0108RSF/MH-2", "RSF/MH-2", "RSF MH 2"),
    (900, "0109RESLOW", "Residential Low Density", "Residential Low Density"),
]


def syn_features(rows: list[tuple[int, str | None, str | None, str | None]]) -> list:
    """Return one small square polygon per row inside the Alachua extent."""
    feats = []
    for i, (juris, code, district, defin) in enumerate(rows):
        x, y = -82.4 + i * 0.001, 29.6
        ring = [[x, y], [x + 0.0005, y], [x + 0.0005, y + 0.0005], [x, y + 0.0005]]
        props = {"OBJECTID": i + 1, "JURIS": juris, "ZONECODE": code}
        props |= {"ZONEDISTRICT": district, "ZONEDEFIN": defin}
        geom = {"type": "Polygon", "coordinates": [[*ring, ring[0]]]}
        feats.append({"type": "Feature", "properties": props, "geometry": geom})
    return feats


def syn_info() -> dict[str, Any]:
    domain = {"type": "codedValue", "name": "0100Jurisdiction"}
    domain["codedValues"] = [{"name": n, "code": c} for c, n in JURIS]
    fields = [
        {"name": "OBJECTID", "type": "esriFieldTypeOID"},
        {"name": "JURIS", "type": "esriFieldTypeSmallInteger", "domain": domain},
        {"name": "ZONECODE", "type": "esriFieldTypeString"},
        {"name": "ZONEDISTRICT", "type": "esriFieldTypeString"},
        {"name": "ZONEDEFIN", "type": "esriFieldTypeString"},
    ]
    return {
        "name": "ZoningCountyWide",
        "maxRecordCount": 5,
        "objectIdField": "OBJECTID",
        "fields": fields,
        "extent": {"spatialReference": {"wkid": 102100, "latestWkid": 3857}},
        "editingInfo": {"lastEditDate": LAST_EDIT_MS},
        "advancedQueryCapabilities": {"supportsPagination": True},
    }


class ZoningLike(Routes):
    """Answers like the Alachua zoning layer from the state dict the test holds."""

    def do_GET(self) -> None:
        state: dict[str, Any] = self.server.routes  # type: ignore[attr-defined]
        parts = urlsplit(self.path)
        query = {k: v[0] for k, v in parse_qs(parts.query).items()}
        if parts.path == LAYER:
            body: Any = state["info"]
        elif parts.path != LAYER + "/query":
            self.send_error(404, "no synthetic layer here")
            return
        elif "raw" in state:
            body = state["raw"]
        elif query.get("returnCountOnly") == "true":
            body = {"count": len(state["features"])}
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
def state() -> dict[str, Any]:
    return {"info": syn_info(), "features": syn_features(ROWS)}


@pytest.fixture
def server(state: dict[str, Any], monkeypatch: pytest.MonkeyPatch) -> Iterator[str]:
    with local_server(state, ZoningLike) as base:  # type: ignore[arg-type]
        monkeypatch.setenv("B2P_ZONING_VERIFIED_BASE_URL", base + LAYER)
        yield base


@pytest.fixture
def layers(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    folder = copy_real_layers(tmp_path / "layers")
    monkeypatch.setenv("B2P_LAYERS_DIR", str(folder))
    return folder


def run(tmp_path: Path, counties: list[int] | None = None) -> Path:
    out = tmp_path / "out"
    out.mkdir(exist_ok=True)
    fetch_function("zoning-verified", REAL_LAYERS)(out, counties if counties else [11])
    return out / "co_no=11" / "part.parquet"


def classes_by_code(path: Path) -> dict[str | None, str | None]:
    table = pq.read_table(path).to_pylist()
    return {row["zone_code"]: row["zclass"] for row in table}


def test_fetch_writes_the_alachua_partition_with_the_planned_columns(
    server: str, tmp_path: Path
) -> None:
    table = pq.read_table(run(tmp_path))
    assert table.column_names == [
        "objectid",
        "juris_code",
        "juris_name",
        "zone_code",
        "zone_district",
        "zone_desc",
        "zclass",
        "geometry",
    ]
    assert table.num_rows == len(ROWS)


def test_fetch_names_each_jurisdiction_from_the_coded_domain(
    server: str, tmp_path: Path
) -> None:
    rows = pq.read_table(run(tmp_path)).to_pylist()
    names = {r["juris_code"]: r["juris_name"] for r in rows}
    assert names == {
        0: "Alachua County",
        100: "Alachua",
        300: "Gainesville",
        800: "Newberry",
        900: "Waldo",
    }


def test_fetch_classes_each_zone_code_from_the_class_table(
    server: str, tmp_path: Path
) -> None:
    got = classes_by_code(run(tmp_path))
    assert got["0100A"] == "agricultural"
    assert got["0100R-1A"] == "single_family"
    assert got["0100R-2"] == "multifamily"
    assert got["0100BR"] == "commercial"
    assert got["0100MS"] == "industrial"
    assert got["0101RSF-6"] == "single_family"
    assert got["0103SF"] == "single_family"
    assert got["0103RC"] == "two_family"
    assert got["0103U6"] == "mixed"
    assert got["0108RSF/MH-2"] == "single_family"


def test_waldo_residential_low_density_is_single_family_from_the_comprehensive_plan(
    server: str, tmp_path: Path
) -> None:
    assert classes_by_code(run(tmp_path))["0109RESLOW"] == "single_family"


def class_table() -> dict[str, Any]:
    return dict(yaml.safe_load(CLASSES_YAML.read_text(encoding="utf-8")))


@pytest.mark.parametrize(
    ("code", "zclass"),
    [
        ("0109RESLOW", "single_family"),
        ("0109RESMED", "single_family"),
        ("0109CC", "mixed"),
        ("0100C-1", "single_family"),
        ("0103CON", "single_family"),
        ("0108PRD", "multifamily"),
        ("0108PRRD", "multifamily"),
    ],
)
def test_district_whose_official_text_permits_dwellings_takes_that_class(
    code: str, zclass: str
) -> None:
    table = class_table()
    got, ref = table["codes"][code]
    assert got == zclass
    assert table["evidence"][ref]["source"] != "layer"


@pytest.mark.parametrize(
    "code",
    ["0100PD", "0103PD", "0101PD-R", "0101PUD", "0104PUD", "0105PD", "0108PD"],
)
def test_planned_development_stays_other_with_the_planned_development_reason(
    code: str,
) -> None:
    table = class_table()
    got, ref = table["codes"][code]
    assert got == "other"
    assert table["evidence"][ref]["why"].startswith(
        "planned development: uses set per approved PD ordinance"
    )


def test_waldo_sources_cite_the_comprehensive_plan_with_its_url_and_read_date() -> None:
    source = class_table()["sources"]["waldo_plan"]
    assert source["url"] == (
        "https://waldo-fl.com/wp-content/uploads/Waldo-Comprehensive-Plan-Final-2009.pdf"
    )
    assert source["read"] == "2026-10-05"


def test_a_polygon_without_a_zone_code_keeps_a_null_class(
    server: str, tmp_path: Path
) -> None:
    rows = pq.read_table(run(tmp_path)).to_pylist()
    blank = [r for r in rows if r["zone_code"] is None]
    assert [(r["juris_name"], r["zclass"]) for r in blank] == [("Gainesville", None)]


def test_geometry_is_stored_as_wkb_polygons_in_lon_lat(
    server: str, tmp_path: Path
) -> None:
    table = pq.read_table(run(tmp_path))
    shape = shapely.from_wkb(table["geometry"][0].as_py())
    assert shape.geom_type == "Polygon"
    assert -82.66 < shape.centroid.x < -82.04 and 29.41 < shape.centroid.y < 29.95


def test_snapshot_date_is_the_layer_last_edit_date(server: str, tmp_path: Path) -> None:
    out = tmp_path / "out"
    out.mkdir()
    snap = fetch_function("zoning-verified", REAL_LAYERS)(out, [11])
    assert (snap.date, snap.rows) == (dt.date(2026, 8, 26), len(ROWS))


def test_fetch_refuses_a_zone_code_missing_from_the_class_table(
    server: str, state: dict[str, Any], tmp_path: Path
) -> None:
    state["features"] = syn_features([*ROWS, (300, "0103ZZ9", "ZZ9", "New")])
    with pytest.raises(ValueError, match="0103ZZ9"):
        run(tmp_path)


def test_fetch_refuses_a_jurisdiction_code_outside_the_coded_domain(
    server: str, state: dict[str, Any], tmp_path: Path
) -> None:
    state["features"] = syn_features([(4242, "0100A", "A", "Agricultural (A)")])
    with pytest.raises(ValueError, match="4242"):
        run(tmp_path)


def test_fetch_refuses_an_arcgis_error_body(
    server: str, state: dict[str, Any], tmp_path: Path
) -> None:
    state["raw"] = {"error": {"code": 400, "message": "Invalid query"}}
    with pytest.raises(ValueError, match="error"):
        run(tmp_path)


def test_fetch_refuses_an_html_page_instead_of_json(
    server: str, state: dict[str, Any], tmp_path: Path
) -> None:
    state["raw"] = b"<html><body>Service unavailable</body></html>"
    with pytest.raises(ValueError, match="JSON"):
        run(tmp_path)


def test_fetch_refuses_a_statewide_request_under_the_data_rule(
    server: str, tmp_path: Path
) -> None:
    out = tmp_path / "out"
    out.mkdir()
    with pytest.raises(ValueError, match="data rule"):
        fetch_function("zoning-verified", REAL_LAYERS)(out, None)


def test_fetch_refuses_a_documented_county_it_does_not_fetch(
    server: str, tmp_path: Path
) -> None:
    with pytest.raises(ValueError, match="Hillsborough.*data rule"):
        run(tmp_path, [11, 39])


def test_fetch_refuses_counties_without_any_verified_source(
    server: str, tmp_path: Path
) -> None:
    with pytest.raises(ValueError, match="zoning-proxy"):
        run(tmp_path, [12])


def test_fetch_refuses_plain_http_to_a_remote_host(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    remote = "http://example.org/arcgis/rest/services/Z/FeatureServer/0"
    monkeypatch.setenv("B2P_ZONING_VERIFIED_BASE_URL", remote)
    with pytest.raises(ValueError, match="https"):
        run(tmp_path)


def test_fetch_layer_marks_the_layer_partial_with_one_county(
    server: str, layers: Path
) -> None:
    state = fetch_layer("zoning-verified", [11], layers)
    saved = load_layer(layers / "zoning-verified" / "manifest.yaml")
    assert (state.status, saved.coverage) == ("partial", "1 of 67 counties (11)")


def test_a_failed_fetch_keeps_the_old_partition(
    server: str, state: dict[str, Any], layers: Path, data: Path
) -> None:
    fetch_layer("zoning-verified", [11], layers)
    part = data / "zoning-verified" / "co_no=11" / "part.parquet"
    before = part.read_bytes()
    state["raw"] = {"error": {"code": 500, "message": "down"}}
    with pytest.raises(ValueError):
        fetch_layer("zoning-verified", [11], layers)
    assert part.read_bytes() == before


def test_class_table_uses_only_the_eight_classes() -> None:
    table = yaml.safe_load(CLASSES_YAML.read_text(encoding="utf-8"))
    assert set(table["classes"]) == EIGHT
    assert {entry[0] for entry in table["codes"].values()} <= EIGHT


def test_every_class_table_entry_cites_evidence_that_exists() -> None:
    table = yaml.safe_load(CLASSES_YAML.read_text(encoding="utf-8"))
    evidence = table["evidence"]
    missing = [c for c, entry in table["codes"].items() if entry[1] not in evidence]
    assert missing == []
    assert all(e["source"] in table["sources"] for e in evidence.values())


def test_every_cited_source_has_an_https_url_and_the_date_it_was_read() -> None:
    table = yaml.safe_load(CLASSES_YAML.read_text(encoding="utf-8"))
    for source in table["sources"].values():
        assert source["url"].startswith("https://")
        assert source["read"] in {"2026-10-04", "2026-10-05"}


def _confidence() -> dict[str, tuple[float | None, str | None]]:
    module = fetch_function("zoning-verified", REAL_LAYERS).__globals__
    return module["code_confidence"]()


def test_a_code_with_a_quoted_code_definition_has_confidence_one() -> None:
    assert _confidence()["0100R-1A"] == (1.0, None)


def test_a_code_classed_from_the_layer_name_only_has_no_confidence() -> None:
    value, reason = _confidence()["0103RH1"]
    assert value is None and reason is not None
    assert "district name in the layer, not a quoted code definition" in reason


def test_a_code_of_class_other_has_no_confidence_and_cites_its_text() -> None:
    value, reason = _confidence()["0100PD"]
    assert value is None and reason is not None
    assert reason.startswith(
        "verified class other: planned development: uses set per approved PD ordinance"
    )


def test_every_mapped_code_has_a_confidence_or_a_reason() -> None:
    assert all((v is None) != (r is None) for v, r in _confidence().values())


def test_manifest_states_that_a_null_confidence_is_not_a_low_one() -> None:
    manifest = load_layer(REAL_LAYERS / "zoning-verified" / "manifest.yaml")
    assert any(
        "zoning_confidence" in k and "not a low one" in k for k in manifest.known_limits
    )


def test_manifest_says_confidence_one_means_a_quoted_code_not_a_verified_mapping() -> (
    None
):
    manifest = load_layer(REAL_LAYERS / "zoning-verified" / "manifest.yaml")
    assert any(
        "1.0 means the district is quoted from the adopting code" in k
        and "not that the class mapping was verified" in k
        for k in manifest.known_limits
    )


def test_docs_say_confidence_one_means_a_quoted_code_not_a_verified_mapping() -> None:
    text = (REAL_LAYERS.parent / "docs" / "data.md").read_text(encoding="utf-8")
    assert "1.0 means the district is quoted from the adopting code" in text
    assert "not that the class mapping was verified" in text
