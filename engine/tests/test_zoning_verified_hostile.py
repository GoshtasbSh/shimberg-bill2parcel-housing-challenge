# These tests check that zoning-verified refuses hostile or broken answers with a clear
# ValueError. Session 03 made them; the synthetic layer, server and data folder are the
# ones test_layer_zoning_verified uses.
from pathlib import Path
from typing import Any

import pyarrow as pa
import pytest
from b2p.arcgis import features_to_table
from test_layer_zoning_verified import data, run, server, state, syn_features

__all__ = ["data", "server", "state"]  # pytest fixtures used by name below

RING = [[-82.4, 29.6], [-82.39, 29.6], [-82.39, 29.61]]
BAD_GEOMETRY = {
    "point with string coordinates": {"type": "Point", "coordinates": ["a", "b"]},
    "ring of two points": {"type": "Polygon", "coordinates": [RING[:2]]},
    "ring with NaN": {"type": "Polygon", "coordinates": [[*RING, [float("nan"), 1]]]},
    "one point line": {"type": "LineString", "coordinates": [[-82.4, 29.6]]},
    "unknown type": {"type": "Nope", "coordinates": []},
    "empty polygon": {"type": "Polygon", "coordinates": []},
}


def test_features_to_table_keeps_a_missing_geometry_as_null() -> None:
    table = features_to_table([{"properties": {"objectid": 1}}], ["objectid"])
    assert table.column("geometry").to_pylist() == [None]
    assert table.column("geometry").type == pa.binary()


@pytest.mark.parametrize("name", sorted(BAD_GEOMETRY))
def test_fetch_refuses_bad_geometry_and_writes_nothing(
    name: str, server: str, state: dict[str, Any], tmp_path: Path
) -> None:
    state["features"][2]["geometry"] = BAD_GEOMETRY[name]
    with pytest.raises(ValueError, match="objectid 3"):
        run(tmp_path)
    assert not (tmp_path / "out" / "co_no=11").exists()


@pytest.mark.parametrize("juris", [[0], {"a": 0}, False, True, 0.0, "0"])
def test_fetch_refuses_a_jurisdiction_that_is_not_a_plain_integer(
    juris: Any, server: str, state: dict[str, Any], tmp_path: Path
) -> None:
    state["features"][0]["properties"]["JURIS"] = juris
    with pytest.raises(ValueError, match="JURIS"):
        run(tmp_path)


@pytest.mark.parametrize(
    "entry",
    [
        {"name": "No code"},
        {"code": 5},
        {"code": [5], "name": "x"},
        {"code": True, "name": "x"},
        {"code": 5, "name": ""},
        "5",
    ],
)
def test_fetch_refuses_a_coded_value_without_an_integer_code_and_a_name(
    entry: Any, server: str, state: dict[str, Any], tmp_path: Path
) -> None:
    field = next(f for f in state["info"]["fields"] if f["name"] == "JURIS")
    field["domain"]["codedValues"].append(entry)
    with pytest.raises(ValueError, match="codedValues"):
        run(tmp_path)


def test_fetch_refuses_a_layer_that_states_no_last_edit_date(
    server: str, state: dict[str, Any], tmp_path: Path
) -> None:
    del state["info"]["editingInfo"]
    with pytest.raises(ValueError, match="no last edit date"):
        run(tmp_path)
    assert not (tmp_path / "out" / "co_no=11").exists()


def test_fetch_refuses_a_layer_that_answers_no_polygons_and_writes_nothing(
    server: str, state: dict[str, Any], tmp_path: Path
) -> None:
    state["features"] = []
    with pytest.raises(ValueError, match="returned no zoning polygons.*old data"):
        run(tmp_path)
    assert not (tmp_path / "out" / "co_no=11").exists()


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


def test_fetch_refuses_plain_http_to_a_remote_host(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    remote = "http://example.org/arcgis/rest/services/Z/FeatureServer/0"
    monkeypatch.setenv("B2P_ZONING_VERIFIED_BASE_URL", remote)
    with pytest.raises(ValueError, match="https"):
        run(tmp_path)
