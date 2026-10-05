# These tests check the FEMA flood zone layer flood-nfhl and its fetch through b2p.
# Session 03 made them; a synthetic NFHL-like map service is served from 127.0.0.1.
import datetime as dt
import json
import re
from collections.abc import Iterator
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlsplit

import pyarrow.parquet as pq
import pytest
import shapely
from b2p.manifests import load_layer
from b2p.registry import fetch_function, fetch_layer, scan
from synth import Routes, copy_real_layers, local_server

SERVICE = "/arcgis/rest/services/public/NFHL/MapServer"
ZONES, PANELS, LOMRS = SERVICE + "/28", SERVICE + "/3", SERVICE + "/1"
COLUMNS = ["fld_zone", "zone_subty", "sfha_tf", "static_bfe", "dfirm_id", "geometry"]
_DFIRM = re.compile(r"DFIRM_ID\s*=\s*'([^']*)'")


def epoch_ms(day: dt.date) -> int:
    """Return midnight UTC of day in epoch milliseconds, as ArcGIS writes dates."""
    return (
        int(dt.datetime(day.year, day.month, day.day, tzinfo=dt.UTC).timestamp()) * 1000
    )


# FEMA writes 9/9/9999 for a missing date (FIRM Database Technical Reference, Nov 2024).
NULL_DATE_MS = epoch_ms(dt.date(9999, 9, 9))
# Zone rows shaped like NFHL layer 28 for Alachua (12001C) and Baker (12003C):
# (DFIRM_ID, FLD_ZONE, ZONE_SUBTY, SFHA_TF, STATIC_BFE as the service sends it).
ZONE_ROWS = [
    ("12001C", "A", None, "T", -9999),
    ("12001C", "AE", "FLOODWAY", "T", -9999),
    ("12001C", "AE", None, "T", 63.2),
    ("12001C", "AE", None, "T", 61),
    ("12001C", "AO", None, "T", -9999),
    ("12001C", "X", "0.2 PCT ANNUAL CHANCE FLOOD HAZARD", "F", -9999),
    ("12001C", "X", "AREA OF MINIMAL FLOOD HAZARD", "F", -9999),
    ("12001C", "A", None, "T", -9999),
    ("12001C", "X", "AREA OF MINIMAL FLOOD HAZARD", "F", -9999),
    ("12001C", "A", None, "T", -9999),
    ("12001C", "AE", None, "T", 55),
    ("12001C", "X", "AREA OF MINIMAL FLOOD HAZARD", "F", -9999),
    ("12003C", "A", None, "T", -9999),
    ("12003C", "X", "AREA OF MINIMAL FLOOD HAZARD", "F", -9999),
    ("12003C", "AE", None, "T", 120.5),
]
# FIRM panel effective dates like NFHL layer 3 for 12001C (2006, 2018, 2021) and 12003C.
PANEL_ROWS = [
    ("12001C", dt.date(2006, 6, 16)),
    ("12001C", dt.date(2021, 9, 24)),
    ("12001C", dt.date(2018, 11, 2)),
    ("12003C", dt.date(2009, 1, 2)),
]
# LOMRs like NFHL layer 1 (DFIRM_ID, EFF_DATE, STATUS): by default one effective 12001C
# LOMR older than the newest panel, one superseded and one of another county, both
# newer, so the default snapshot stays the panel date.
LOMR_ROWS = [
    ("12001C", dt.date(2016, 6, 16), "Effective"),
    ("12001C", dt.date(2025, 1, 6), "Superseded"),
    ("12003C", dt.date(2026, 8, 3), "Effective"),
]


def feature(oid: int, props: dict[str, Any], x: float) -> dict[str, Any]:
    """Return a GeoJSON feature with a small square polygon near Gainesville."""
    square = shapely.box(-82.40 + x, 29.60, -82.39 + x, 29.61)
    return {
        "type": "Feature",
        "id": oid,
        "geometry": shapely.geometry.mapping(square),
        "properties": props | {"OBJECTID": oid},
    }


def zone_features() -> list[dict[str, Any]]:
    keys = ("DFIRM_ID", "FLD_ZONE", "ZONE_SUBTY", "SFHA_TF", "STATIC_BFE")
    return [
        feature(27412000 + i, dict(zip(keys, row, strict=True)), i / 100)
        for i, row in enumerate(ZONE_ROWS)
    ]


def panel_features() -> list[dict[str, Any]]:
    return [
        feature(500 + i, {"DFIRM_ID": d, "EFF_DATE": epoch_ms(day)}, i / 100)
        for i, (d, day) in enumerate(PANEL_ROWS)
    ]


def lomr_features() -> list[dict[str, Any]]:
    return [
        feature(700 + i, {"DFIRM_ID": d, "EFF_DATE": epoch_ms(day), "STATUS": st}, 0.3)
        for i, (d, day, st) in enumerate(LOMR_ROWS)
    ]


def info(name: str, fields: list[str]) -> dict[str, Any]:
    """Return layer metadata like NFHL: no objectIdField key, OID by field type."""
    return {
        "name": name,
        "maxRecordCount": 5,
        "fields": [{"name": "OBJECTID", "type": "esriFieldTypeOID"}]
        + [{"name": f, "type": "esriFieldTypeString"} for f in fields],
        "extent": {"spatialReference": {"wkid": 4269, "latestWkid": 4269}},
        "advancedQueryCapabilities": {"supportsPagination": True},
    }


class NfhlLike(Routes):
    """Answers like NFHL layers 28 and 3, filtering features by the DFIRM_ID clause."""

    def do_GET(self) -> None:
        state: dict[str, Any] = self.server.routes  # type: ignore[attr-defined]
        parts = urlsplit(self.path)
        query = {k: v[0] for k, v in parse_qs(parts.query).items()}
        layer = parts.path.removesuffix("/query")
        if layer not in state["layers"]:
            self.send_error(404, "no synthetic layer here")
            return
        state.setdefault("requests", []).append((layer, query))
        held = state["layers"][layer]
        match = (
            None if held.get("ignore_where") else _DFIRM.search(query.get("where", ""))
        )
        chosen = [
            f
            for f in held["features"]
            if match is None or f["properties"]["DFIRM_ID"] == match.group(1)
        ]
        if not parts.path.endswith("/query"):
            body: Any = held["info"]
        elif "raw" in held:
            body = held["raw"]
        elif query.get("returnCountOnly") == "true":
            body = {"count": len(chosen)}
        else:
            start, size = int(query["resultOffset"]), int(query["resultRecordCount"])
            body = {
                "type": "FeatureCollection",
                "features": chosen[start : start + size],
            }
        data = json.dumps(body).encode()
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
    zones = ["DFIRM_ID", "FLD_ZONE", "ZONE_SUBTY", "SFHA_TF", "STATIC_BFE"]
    return {
        "layers": {
            ZONES: {
                "info": info("Flood Hazard Zones", zones),
                "features": zone_features(),
            },
            PANELS: {
                "info": info("FIRM Panels", ["DFIRM_ID", "EFF_DATE"]),
                "features": panel_features(),
            },
            LOMRS: {
                "info": info("LOMRs", ["DFIRM_ID", "EFF_DATE", "STATUS"]),
                "features": lomr_features(),
            },
        }
    }


@pytest.fixture
def server(state: dict[str, Any], monkeypatch: pytest.MonkeyPatch) -> Iterator[str]:
    with local_server(state, NfhlLike) as base:  # type: ignore[arg-type]
        monkeypatch.setenv("B2P_FLOOD_NFHL_BASE_URL", base + SERVICE)
        yield base


@pytest.fixture
def layers(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    folder = copy_real_layers(tmp_path / "layers")
    monkeypatch.setenv("B2P_LAYERS_DIR", str(folder))
    return folder


def run_fetch(layers: Path, tmp_path: Path, counties: list[int] | None) -> Any:
    out = tmp_path / "out"
    out.mkdir()
    snap = fetch_function("flood-nfhl", layers)(out, counties)
    return out, snap


def test_fetch_writes_one_alachua_partition_with_the_flood_columns(
    server: str, layers: Path, tmp_path: Path
) -> None:
    out, snap = run_fetch(layers, tmp_path, [11])
    assert [p.relative_to(out).as_posix() for p in out.rglob("*.parquet")] == [
        "co_no=11/part.parquet"
    ]
    table = pq.read_table(out / "co_no=11" / "part.parquet")
    assert table.column_names == COLUMNS
    assert table.num_rows == 12 and snap.rows == 12
    assert set(table["dfirm_id"].to_pylist()) == {"12001C"}
    assert table["fld_zone"].to_pylist()[:3] == ["A", "AE", "AE"]
    assert table["zone_subty"].to_pylist()[1] == "FLOODWAY"
    assert table["sfha_tf"].to_pylist()[5] == "F"


def test_fetch_asks_the_zones_layer_only_for_the_county_dfirm_id(
    server: str, state: dict[str, Any], layers: Path, tmp_path: Path
) -> None:
    run_fetch(layers, tmp_path, [11])
    asked = state["requests"]
    wheres = {q["where"] for layer, q in asked if "where" in q and layer != LOMRS}
    assert wheres == {"DFIRM_ID='12001C'"}  # the zones and panels layers


def test_fetch_asks_for_zone_pages_of_500_features(
    server: str, state: dict[str, Any], layers: Path, tmp_path: Path
) -> None:
    run_fetch(layers, tmp_path, [11])
    sizes = {
        q.get("resultRecordCount") for layer, q in state["requests"] if layer == ZONES
    }
    assert sizes - {None} == {"500"}


def test_fetch_turns_the_fema_null_bfe_minus_9999_into_null_and_keeps_real_values(
    server: str, layers: Path, tmp_path: Path
) -> None:
    out, _ = run_fetch(layers, tmp_path, [11])
    bfe = pq.read_table(out / "co_no=11" / "part.parquet")["static_bfe"]
    assert str(bfe.type) == "double"
    assert bfe.to_pylist()[:4] == [None, None, 63.2, 61.0]
    assert -9999 not in bfe.to_pylist()


def test_fetch_writes_polygons_as_wkb_in_lon_lat(
    server: str, layers: Path, tmp_path: Path
) -> None:
    out, _ = run_fetch(layers, tmp_path, [11])
    table = pq.read_table(out / "co_no=11" / "part.parquet")
    first = shapely.from_wkb(table["geometry"][0].as_py())
    assert first.equals(shapely.box(-82.40, 29.60, -82.39, 29.61))


def test_snapshot_date_is_the_latest_firm_panel_effective_date_of_the_county(
    server: str, layers: Path, tmp_path: Path
) -> None:
    _, snap = run_fetch(layers, tmp_path, [11])
    assert snap.date == dt.date(2021, 9, 24)


def test_snapshot_date_is_a_later_effective_lomr_date_of_the_county(
    server: str, state: dict[str, Any], layers: Path, tmp_path: Path
) -> None:
    props = {"DFIRM_ID": "12001C", "EFF_DATE": epoch_ms(dt.date(2026, 4, 20))}
    state["layers"][LOMRS]["features"].append(
        feature(950, props | {"STATUS": "Effective"}, 0.6)
    )
    _, snap = run_fetch(layers, tmp_path, [11])
    assert snap.date == dt.date(2026, 4, 20)


def test_snapshot_date_ignores_superseded_lomrs_and_lomrs_of_other_counties(
    server: str, state: dict[str, Any], layers: Path, tmp_path: Path
) -> None:
    state["layers"][LOMRS]["ignore_where"] = True  # the server sends every county
    _, snap = run_fetch(layers, tmp_path, [11])
    assert snap.date == dt.date(2021, 9, 24)


def test_fetch_asks_the_lomr_layer_for_effective_lomrs_of_the_county(
    server: str, state: dict[str, Any], layers: Path, tmp_path: Path
) -> None:
    run_fetch(layers, tmp_path, [11])
    wheres = {q.get("where", "") for layer, q in state["requests"] if layer == LOMRS}
    assert any("12001C" in w and "STATUS='Effective'" in w for w in wheres)


def test_snapshot_date_skips_the_fema_null_date_9999_09_09(
    server: str, state: dict[str, Any], layers: Path, tmp_path: Path
) -> None:
    state["layers"][PANELS]["features"].append(
        feature(900, {"DFIRM_ID": "12001C", "EFF_DATE": NULL_DATE_MS}, 0.5)
    )
    _, snap = run_fetch(layers, tmp_path, [11])
    assert snap.date == dt.date(2021, 9, 24)


def test_fetch_raises_when_no_panel_of_the_county_has_an_effective_date(
    server: str, state: dict[str, Any], layers: Path, tmp_path: Path
) -> None:
    for f in state["layers"][PANELS]["features"]:
        f["properties"]["EFF_DATE"] = None
    with pytest.raises(ValueError, match="effective date"):
        run_fetch(layers, tmp_path, [11])


def test_fetch_for_two_counties_writes_two_partitions(
    server: str, layers: Path, tmp_path: Path
) -> None:
    out, snap = run_fetch(layers, tmp_path, [11, 12])
    parts = sorted(p.parent.name for p in out.rglob("part.parquet"))
    assert parts == ["co_no=11", "co_no=12"] and snap.rows == 15
    baker = pq.read_table(out / "co_no=12" / "part.parquet")
    assert set(baker["dfirm_id"].to_pylist()) == {"12003C"}


def test_fetch_raises_when_a_county_has_no_flood_zones(
    server: str, layers: Path, tmp_path: Path
) -> None:
    with pytest.raises(ValueError, match="12005C"):
        run_fetch(layers, tmp_path, [11, 13])


def test_fetch_raises_when_a_feature_belongs_to_another_dfirm_id(
    server: str, state: dict[str, Any], layers: Path, tmp_path: Path
) -> None:
    state["layers"][ZONES]["ignore_where"] = True  # a server that drops the filter
    with pytest.raises(ValueError, match="DFIRM_ID"):
        run_fetch(layers, tmp_path, [11])


def test_fetch_raises_when_a_feature_has_no_geometry(
    server: str, state: dict[str, Any], layers: Path, tmp_path: Path
) -> None:
    state["layers"][ZONES]["features"][2]["geometry"] = None
    with pytest.raises(ValueError, match="geometry"):
        run_fetch(layers, tmp_path, [11])


def test_fetch_layer_keeps_old_data_when_the_service_answers_an_arcgis_error(
    server: str, state: dict[str, Any], layers: Path, data: Path
) -> None:
    fetch_layer("flood-nfhl", [11], layers)
    part = data / "flood-nfhl" / "co_no=11" / "part.parquet"
    manifest = layers / "flood-nfhl" / "manifest.yaml"
    before = (part.read_bytes(), manifest.read_text(encoding="utf-8"))
    state["layers"][ZONES]["raw"] = {"error": {"code": 500, "message": "boom"}}
    with pytest.raises(ValueError, match="boom"):
        fetch_layer("flood-nfhl", [11], layers)
    assert (part.read_bytes(), manifest.read_text(encoding="utf-8")) == before


def test_fetch_layer_records_partial_coverage_for_alachua_only(
    server: str, layers: Path
) -> None:
    assert {s.id: s.status for s in scan(layers)}["flood-nfhl"] == "stale"
    fetch_layer("flood-nfhl", [11], layers)
    saved = load_layer(layers / "flood-nfhl" / "manifest.yaml")
    assert (saved.status, saved.coverage) == ("partial", "1 of 67 counties (11)")
    assert saved.snapshot is not None
    assert (saved.snapshot.date, saved.snapshot.rows) == (dt.date(2021, 9, 24), 12)


def test_manifest_states_the_zone_order_the_parcel_join_uses(layers: Path) -> None:
    order = fetch_function("flood-nfhl", layers).__globals__["ZONE_ORDER"]
    join = load_layer(layers / "flood-nfhl" / "manifest.yaml").join_key
    assert ", ".join(order) in join
