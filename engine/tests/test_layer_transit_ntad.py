# These tests check the transit-ntad layer: one envelope query of the county box plus
# 805 m in EPSG:4326, paged, with the stop fields kept as given and the point lon/lat.
# Session V22 made them; a synthetic ArcGIS-like stops layer is served from 127.0.0.1.
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pyarrow.parquet as pq
import pytest
from b2p.manifests import classify_licence, load_layer
from b2p.registry import fetch_layer
from synth import REAL_LAYERS, copy_real_layers, layer_path, local_server
from test_arcgis import LAYER, ArcgisLike, syn_info
from test_layer_roads_tiger import write_counties

FIELDS = ["OBJECTID", "ntd_id", "feed_id", "stop_id", "stop_name", "stop_lat"]
FIELDS += ["stop_lon", "location_type", "parent_station", "stop_type"]
FIELDS += ["stop_type_text", "download_date"]
DOWNLOADED_MS = 1_760_000_000_000  # 2025-10-09 UTC, a synthetic download date


def stop(i: int, lon: float, lat: float, kind: str | None) -> dict[str, Any]:
    props = {
        "OBJECTID": i,
        "ntd_id": "00000",
        "feed_id": 999,
        "stop_id": f"SYN-{i}",
        "stop_name": f"Synthetic Stop {i}",
        "stop_lat": lat,
        "stop_lon": lon,
        "location_type": 0,
        "parent_station": None,
        "stop_type": 3,
        "stop_type_text": kind,
        "download_date": DOWNLOADED_MS + i,
    }
    point = {"type": "Point", "coordinates": [lon, lat]}
    return {"type": "Feature", "properties": props, "geometry": point}


@pytest.fixture(autouse=True)
def data(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    folder = tmp_path / "data"
    monkeypatch.setenv("B2P_DATA_DIR", str(folder))
    write_counties(folder)
    return folder


@pytest.fixture
def state() -> dict[str, Any]:
    info = syn_info(
        fields=[{"name": n, "type": "esriFieldTypeString"} for n in FIELDS],
        editingInfo={},
    )
    kinds = ['"Bus"', '"Bus"', None, '"Bus"', '"Bus"', ""]
    feats = [stop(i + 1, -82.4 + i / 100, 29.6, k) for i, k in enumerate(kinds)]
    return {"info": info, "features": feats}


@pytest.fixture
def server(state: dict[str, Any], monkeypatch: pytest.MonkeyPatch) -> Iterator[str]:
    with local_server(state, ArcgisLike) as url:  # type: ignore[arg-type]
        monkeypatch.setenv("B2P_NTAD_BASE_URL", url + LAYER)
        yield url + LAYER


@pytest.fixture
def layers(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    folder = copy_real_layers(tmp_path / "layers")
    monkeypatch.setenv("B2P_LAYERS_DIR", str(folder))
    return folder


def test_fetch_pages_an_envelope_query_of_the_buffered_county_box(
    layers: Path, server: str, state: dict[str, Any]
) -> None:
    fetch_layer("transit-ntad", [11], layers)
    pages = [r for r in state["requests"] if "resultOffset" in r]
    assert [r["resultOffset"] for r in pages] == ["0", "4"]
    counted = [r for r in state["requests"] if r.get("returnCountOnly") == "true"]
    for r in [*pages, *counted]:
        assert r["geometryType"] == "esriGeometryEnvelope"
        assert (r["inSR"], r["spatialRel"]) == ("4326", "esriSpatialRelIntersects")
        xmin, ymin, xmax, ymax = map(float, r["geometry"].split(","))
        # county 11 box -82.50..-82.30, 29.50..29.70 grown by about 805 m
        assert -82.51 < xmin < -82.505 and -82.295 < xmax < -82.29
        assert 29.49 < ymin < 29.495 and 29.705 < ymax < 29.71


def test_fetch_keeps_the_stop_fields_as_given_and_the_point_lon_lat(
    layers: Path, server: str, data: Path
) -> None:
    fetch_layer("transit-ntad", [11], layers)
    table = pq.read_table(
        layer_path(data, "transit-ntad") / "co_no=11" / "part.parquet"
    )
    assert table.num_rows == 6
    assert table["stop_type_text"].to_pylist() == [
        '"Bus"',
        '"Bus"',
        None,
        '"Bus"',
        '"Bus"',
        "",
    ]
    assert table["feed_id"].to_pylist()[0] == "999"
    assert table["lon"].to_pylist()[1] == pytest.approx(-82.39)
    assert table["lat"].to_pylist() == [29.6] * 6
    assert str(table["download_date"].to_pylist()[0]) == "2025-10-09"


def test_fetch_dates_the_snapshot_by_the_latest_download_without_an_edit_date(
    layers: Path, server: str
) -> None:
    fetch_layer("transit-ntad", [11], layers)
    manifest = load_layer(layers / "transit-ntad" / "manifest.yaml")
    assert manifest.snapshot is not None
    assert (str(manifest.snapshot.date), manifest.snapshot.rows) == ("2025-10-09", 6)


def test_an_empty_answer_is_refused_and_keeps_the_old_data(
    layers: Path, server: str, state: dict[str, Any]
) -> None:
    state["features"] = []
    with pytest.raises(ValueError, match="no NTAD stops"):
        fetch_layer("transit-ntad", [11], layers)


def test_the_real_licence_is_attribution_and_quotes_both_texts() -> None:
    real = load_layer(REAL_LAYERS / "transit-ntad" / "manifest.yaml")
    assert classify_licence(real.license) == "attribution"
    assert (
        '"Creative Commons Attribution 3.0 United States (CC-BY-3.0)"' in real.license
    )
    assert "City of Lawndale; and Via Mobility Services." in real.license


# Statewide run fixes of 2026-12-19: on the statewide server a fetch without a county
# list reads every county, and a county with no stop in its box is left without a file.
def test_on_the_statewide_server_a_county_without_stops_gets_no_file(
    layers: Path,
    server: str,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    import importlib.util

    spec = importlib.util.spec_from_file_location(
        "ntad_fetch_under_test", layers / "transit-ntad" / "fetch.py"
    )
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    real = mod.county_stops

    def stops(layer: str, co_no: int, local: bool) -> Any:
        if co_no == 13:  # the synthetic server does not filter by box
            raise mod.NoStops("no NTAD stops in the county 13 box")
        return real(layer, co_no, local)

    monkeypatch.setattr(mod, "county_stops", stops)
    out = tmp_path / "out"
    with pytest.raises(mod.NoStops):  # off the server: refused, as before
        mod.fetch(out, [11, 13])
    monkeypatch.setenv("B2P_STATEWIDE", "1")
    mod.fetch(out, [11, 13])
    assert (out / "co_no=11" / "part.parquet").is_file()
    assert not (out / "co_no=13").exists()
    assert "transit-ntad county 13: no file written" in capsys.readouterr().err


def test_on_the_statewide_server_no_county_list_means_every_county(
    layers: Path, server: str, data: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from b2p import fetch_scope

    asked: list[Any] = []

    def every(layer: str, counties: list[int] | None) -> list[int]:
        asked.append((layer, counties))
        return [11, 13]

    monkeypatch.setenv("B2P_STATEWIDE", "1")
    monkeypatch.setattr(fetch_scope, "fetch_counties", every)
    fetch_layer("transit-ntad", None, layers)
    assert asked == [("transit-ntad", None)]
    assert (layer_path(data, "transit-ntad") / "co_no=11" / "part.parquet").is_file()


def test_on_the_statewide_server_no_stop_anywhere_is_still_refused(
    layers: Path, server: str, state: dict[str, Any], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("B2P_STATEWIDE", "1")
    state["features"] = []
    with pytest.raises(ValueError, match="no NTAD stops in any of the 2"):
        fetch_layer("transit-ntad", [11, 13], layers)
