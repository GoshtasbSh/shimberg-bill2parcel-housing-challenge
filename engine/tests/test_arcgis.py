# These tests check the shared ArcGIS REST paging helper b2p.arcgis.
# Session 03 made them; a synthetic ArcGIS-like layer is served from 127.0.0.1.
import datetime as dt
import json
from collections.abc import Iterator
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlsplit

import pyarrow as pa
import pytest
import shapely
from b2p.arcgis import count, features_to_table, layer_info, query_features
from synth import Routes, local_server

LAYER = "/arcgis/rest/services/Syn/MapServer/7"
# 2026-08-26 00:00:00 UTC in epoch milliseconds, as ArcGIS writes lastEditDate.
LAST_EDIT_MS = 1_787_702_400_000


def syn_features(n: int) -> list[dict[str, Any]]:
    """Return n synthetic GeoJSON point features with an OBJECTID and a zone code."""
    return [
        {
            "type": "Feature",
            "properties": {"OBJECTID": i + 1, "ZONE": "AE" if i % 2 else "X"},
            "geometry": {"type": "Point", "coordinates": [-82.3 + i / 1000, 29.6]},
        }
        for i in range(n)
    ]


def syn_info(**changes: Any) -> dict[str, Any]:
    info: dict[str, Any] = {
        "name": "Synthetic Zones",
        "maxRecordCount": 4,
        "objectIdField": "OBJECTID",
        "fields": [
            {"name": "OBJECTID", "type": "esriFieldTypeOID"},
            {"name": "ZONE", "type": "esriFieldTypeString"},
        ],
        "extent": {"spatialReference": {"wkid": 102100, "latestWkid": 3857}},
        "editingInfo": {"lastEditDate": LAST_EDIT_MS},
        "advancedQueryCapabilities": {"supportsPagination": True},
    }
    return info | changes


class ArcgisLike(Routes):
    """Answers like an ArcGIS layer from the state dict the test passes as routes."""

    def do_GET(self) -> None:
        state: dict[str, Any] = self.server.routes  # type: ignore[attr-defined]
        parts = urlsplit(self.path)
        query = {k: v[0] for k, v in parse_qs(parts.query).items()}
        state.setdefault("requests", []).append(query)
        if parts.path == LAYER:
            body: Any = state["info"]
        elif parts.path != LAYER + "/query":
            self.send_error(404, "no synthetic layer here")
            return
        elif "raw" in state:
            body = state["raw"]
        elif query.get("returnCountOnly") == "true":
            body = {"count": state.get("count", len(state["features"]))}
        else:
            start, size = int(query["resultOffset"]), int(query["resultRecordCount"])
            more = start + size < len(state["features"])
            if state.get("ignore_offset"):
                start = 0
            page = state["features"][start : start + size]
            body = {"type": "FeatureCollection", "features": page}
            if more or state.get("always_exceeded"):
                body["properties"] = {"exceededTransferLimit": True}
        data = body if isinstance(body, bytes) else json.dumps(body).encode()
        self.send_response(200)
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)


@pytest.fixture
def state() -> dict[str, Any]:
    return {"info": syn_info(), "features": syn_features(10)}


@pytest.fixture
def base(state: dict[str, Any]) -> Iterator[str]:
    with local_server(state, ArcgisLike) as url:  # type: ignore[arg-type]
        yield url + LAYER


def test_query_pages_until_every_feature_is_read(
    base: str, state: dict[str, Any], tmp_path: Path
) -> None:
    got = query_features(base, "1=1", ["ZONE"], root=tmp_path, allow_local_http=True)
    assert [f["properties"]["OBJECTID"] for f in got] == list(range(1, 11))
    pages = [r for r in state["requests"] if "resultOffset" in r]
    assert [r["resultOffset"] for r in pages] == ["0", "4", "8"]
    assert {r["resultRecordCount"] for r in pages} == {"4"}


def test_query_returns_each_geometry_as_wkb(base: str, tmp_path: Path) -> None:
    got = query_features(base, "1=1", ["ZONE"], root=tmp_path, allow_local_http=True)
    assert shapely.from_wkb(got[2]["geometry"]).equals(shapely.Point(-82.298, 29.6))


def test_layer_info_reads_the_coded_value_domains(
    base: str, state: dict[str, Any], tmp_path: Path
) -> None:
    coded = {"type": "codedValue", "codedValues": [{"code": 0, "name": "Alachua"}]}
    state["info"]["fields"][1]["domain"] = coded
    info = layer_info(base, root=tmp_path, allow_local_http=True)
    assert info["domains"] == {"ZONE": coded}


def test_query_orders_by_the_object_id_field_and_asks_for_geojson_in_4326(
    base: str, state: dict[str, Any], tmp_path: Path
) -> None:
    query_features(base, "1=1", ["ZONE"], root=tmp_path, allow_local_http=True)
    page = next(r for r in state["requests"] if "resultOffset" in r)
    assert page["orderByFields"] == "OBJECTID ASC"
    assert (page["f"], page["outSR"]) == ("geojson", "4326")


def test_query_asks_for_the_object_id_field_even_when_the_caller_did_not(
    base: str, state: dict[str, Any], tmp_path: Path
) -> None:
    query_features(base, "1=1", ["ZONE"], root=tmp_path, allow_local_http=True)
    page = next(r for r in state["requests"] if "resultOffset" in r)
    assert page["outFields"] == "ZONE,OBJECTID"


def test_query_raises_when_the_server_ignores_the_offset_and_repeats_a_page(
    base: str, state: dict[str, Any], tmp_path: Path
) -> None:
    state["features"], state["ignore_offset"] = syn_features(12), True
    with pytest.raises(ValueError, match="distinct"):
        query_features(base, "1=1", ["ZONE"], root=tmp_path, allow_local_http=True)


def test_query_raises_when_a_feature_has_no_object_id(
    base: str, state: dict[str, Any], tmp_path: Path
) -> None:
    del state["features"][5]["properties"]["OBJECTID"]
    with pytest.raises(ValueError, match="OBJECTID"):
        query_features(base, "1=1", ["ZONE"], root=tmp_path, allow_local_http=True)


def test_query_reads_a_layer_url_that_ends_with_a_slash(
    base: str, tmp_path: Path
) -> None:
    got = query_features(
        base + "/", "1=1", ["ZONE"], root=tmp_path, allow_local_http=True
    )
    assert len(got) == 10


def test_query_sends_the_where_clause_percent_encoded_and_unchanged(
    base: str, state: dict[str, Any], tmp_path: Path
) -> None:
    where = "DFIRM_ID='12001C' AND ZONE <> 'X&Y'"
    query_features(base, where, ["ZONE"], root=tmp_path, allow_local_http=True)
    assert {r["where"] for r in state["requests"] if "where" in r} == {where}


def test_query_uses_the_given_page_size_over_the_layer_maximum(
    base: str, state: dict[str, Any], tmp_path: Path
) -> None:
    query_features(
        base, "1=1", ["ZONE"], root=tmp_path, page_size=5, allow_local_http=True
    )
    pages = [r for r in state["requests"] if "resultOffset" in r]
    assert [r["resultOffset"] for r in pages] == ["0", "5"]


def test_query_raises_when_the_server_returns_an_error_body(
    base: str, state: dict[str, Any], tmp_path: Path
) -> None:
    state["raw"] = {"error": {"code": 400, "message": "Invalid query", "details": []}}
    with pytest.raises(ValueError, match="Invalid query"):
        query_features(base, "1=1", ["ZONE"], root=tmp_path, allow_local_http=True)


def test_query_raises_when_the_server_answers_an_html_page(
    base: str, state: dict[str, Any], tmp_path: Path
) -> None:
    state["raw"] = b"<html><body>Service unavailable</body></html>"
    with pytest.raises(ValueError, match="JSON"):
        query_features(base, "1=1", ["ZONE"], root=tmp_path, allow_local_http=True)


def test_query_raises_value_error_when_the_server_answers_deeply_nested_json(
    base: str, state: dict[str, Any], tmp_path: Path
) -> None:
    state["raw"] = b"[" * 200_000
    with pytest.raises(ValueError, match="JSON"):
        query_features(base, "1=1", ["ZONE"], root=tmp_path, allow_local_http=True)


def test_query_raises_when_pages_hold_fewer_features_than_the_count(
    base: str, state: dict[str, Any], tmp_path: Path
) -> None:
    state["count"] = 12
    with pytest.raises(ValueError, match="12"):
        query_features(base, "1=1", ["ZONE"], root=tmp_path, allow_local_http=True)


def test_query_raises_when_the_last_page_still_reports_more_features(
    base: str, state: dict[str, Any], tmp_path: Path
) -> None:
    state["always_exceeded"] = True
    with pytest.raises(ValueError, match="exceededTransferLimit"):
        query_features(base, "1=1", ["ZONE"], root=tmp_path, allow_local_http=True)


def test_query_refuses_more_than_max_features(
    base: str, state: dict[str, Any], tmp_path: Path
) -> None:
    with pytest.raises(ValueError, match="max_features"):
        query_features(
            base, "1=1", ["ZONE"], root=tmp_path, max_features=9, allow_local_http=True
        )
    assert not [r for r in state["requests"] if "resultOffset" in r]


def test_query_refuses_a_field_name_that_is_not_a_plain_identifier(
    base: str, tmp_path: Path
) -> None:
    with pytest.raises(ValueError, match="field"):
        query_features(base, "1=1", ["ZONE,1=1"], root=tmp_path, allow_local_http=True)


def test_query_leaves_no_page_files_in_the_tmp_folder(
    base: str, tmp_path: Path
) -> None:
    query_features(base, "1=1", ["ZONE"], root=tmp_path, allow_local_http=True)
    assert list((tmp_path / "tmp").iterdir()) == []


def test_count_reads_the_count_only_answer(
    base: str, state: dict[str, Any], tmp_path: Path
) -> None:
    assert count(base, "1=1", root=tmp_path, allow_local_http=True) == 10
    assert state["requests"][-1]["returnCountOnly"] == "true"


def test_layer_info_reads_last_edit_date(base: str, tmp_path: Path) -> None:
    info = layer_info(base, root=tmp_path, allow_local_http=True)
    assert info["lastEditDate"] == dt.date(2026, 8, 26)
    assert (info["maxRecordCount"], info["spatialReference"]) == (4, 3857)
    assert (info["objectIdField"], info["fields"]) == ("OBJECTID", ["OBJECTID", "ZONE"])


def test_layer_info_gives_no_last_edit_date_when_the_layer_has_none(
    base: str, state: dict[str, Any], tmp_path: Path
) -> None:
    del state["info"]["editingInfo"]
    assert (
        layer_info(base, root=tmp_path, allow_local_http=True)["lastEditDate"] is None
    )


def test_features_to_table_writes_wkb_points_and_polygons() -> None:
    square = shapely.box(-82.4, 29.6, -82.3, 29.7)
    features = [
        {"properties": {"ZONE": "AE"}, "geometry": shapely.to_wkb(square)},
        {"properties": {"ZONE": "X"}, "geometry": shapely.to_wkb(shapely.Point(1, 2))},
        {"properties": {}, "geometry": None},
    ]
    table = features_to_table(features, ["ZONE"])
    assert table.column_names == ["ZONE", "geometry"]
    assert table.schema.field("geometry").type == pa.binary()
    shapes = shapely.from_wkb(table["geometry"].to_pylist())
    assert shapes[0].equals(square) and shapes[1].equals(shapely.Point(1, 2))
    assert shapes[2] is None and table["ZONE"].to_pylist() == ["AE", "X", None]


def test_features_to_table_raises_value_error_naming_a_column_with_mixed_types() -> (
    None
):
    features = [
        {"properties": {"ZONE": 1}, "geometry": None},
        {"properties": {"ZONE": "x"}, "geometry": None},
    ]
    with pytest.raises(ValueError, match="ZONE"):
        features_to_table(features, ["ZONE"])


# ---- shrink_pages: a page the host cannot answer is asked again in halves (2026-12-19)


class Heavy(ArcgisLike):
    """ArcgisLike, but a page that holds a heavy feature with others gets HTTP 500, as
    the land-use host does for a page over about 200 MB."""

    def do_GET(self) -> None:
        state: dict[str, Any] = self.server.routes  # type: ignore[attr-defined]
        query = {k: v[0] for k, v in parse_qs(urlsplit(self.path).query).items()}
        if "resultOffset" in query:
            start, size = int(query["resultOffset"]), int(query["resultRecordCount"])
            if size > 1 and set(range(start, start + size)) & set(state["heavy"]):
                state.setdefault("requests", []).append(query)
                self.send_error(500, "Error performing query operation")
                return
        super().do_GET()


@pytest.fixture
def heavy(monkeypatch: pytest.MonkeyPatch) -> Iterator[tuple[str, dict[str, Any]]]:
    from b2p import download as dl

    monkeypatch.setattr(dl, "BACKOFF_S", 0.0)
    state = {"info": syn_info(), "features": syn_features(30), "heavy": [9]}
    with local_server(state, Heavy) as url:  # type: ignore[arg-type]
        yield url + LAYER, state


def test_without_shrink_pages_a_failed_page_fails_the_query(
    heavy: tuple[str, dict[str, Any]], tmp_path: Path
) -> None:
    with pytest.raises(Exception, match="gave up"):
        query_features(heavy[0], "1=1", ["ZONE"], root=tmp_path, allow_local_http=True)


def test_shrink_pages_halves_a_failed_page_and_reads_every_feature_once(
    heavy: tuple[str, dict[str, Any]], tmp_path: Path
) -> None:
    base, state = heavy
    got = query_features(
        base, "1=1", ["ZONE"], root=tmp_path, allow_local_http=True, shrink_pages=True
    )
    assert [f["properties"]["OBJECTID"] for f in got] == list(range(1, 31))
    pages = [
        (int(r["resultOffset"]), int(r["resultRecordCount"]))
        for r in state["requests"]
        if "resultOffset" in r
    ]
    # offset 8 fails at 4 and at 2 (each asked SHRINK_RETRIES + 1 times), then one
    # feature a page for SHRINK_HOLD pages, then the page doubles back to 4
    assert pages[:2] == [(0, 4), (4, 4)]
    assert pages.count((8, 4)) == pages.count((8, 2)) == 2
    assert [p for p in pages if p[1] == 1] == [(8, 1), (9, 1), (10, 1), (11, 1)]
    assert pages[-1][1] == 4


def test_shrink_pages_still_fails_when_one_feature_cannot_be_read(
    heavy: tuple[str, dict[str, Any]], tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from b2p import arcgis

    base, state = heavy
    monkeypatch.setattr(arcgis, "MAX_PAGE_BYTES", 150)  # under one feature's page
    with pytest.raises(Exception, match="150|too large|over"):
        query_features(
            base,
            "1=1",
            ["ZONE"],
            root=tmp_path,
            allow_local_http=True,
            shrink_pages=True,
        )
    asked = [int(r["resultRecordCount"]) for r in state["requests"]
             if "resultOffset" in r]  # fmt: skip
    assert asked[-1] == 1
