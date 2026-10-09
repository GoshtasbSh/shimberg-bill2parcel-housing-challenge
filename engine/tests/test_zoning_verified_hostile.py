# These tests check that zoning-verified refuses hostile values with a clear ValueError.
# Session 03 made them; the synthetic layer is the one test_layer_zoning_verified uses.
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pyarrow as pa
import pytest
from b2p.arcgis import features_to_table
from synth import local_server
from test_layer_zoning_verified import (
    LAYER,
    ROWS,
    ZoningLike,
    run,
    syn_features,
    syn_info,
)

RING = [[-82.4, 29.6], [-82.39, 29.6], [-82.39, 29.61]]
BAD_GEOMETRY = {
    "point with string coordinates": {"type": "Point", "coordinates": ["a", "b"]},
    "ring of two points": {"type": "Polygon", "coordinates": [RING[:2]]},
    "ring with NaN": {"type": "Polygon", "coordinates": [[*RING, [float("nan"), 1]]]},
    "one point line": {"type": "LineString", "coordinates": [[-82.4, 29.6]]},
    "unknown type": {"type": "Nope", "coordinates": []},
    "empty polygon": {"type": "Polygon", "coordinates": []},
}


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


@pytest.mark.parametrize("name", sorted(BAD_GEOMETRY))
def test_features_to_table_refuses_bad_geometry_naming_the_object_id(
    name: str,
) -> None:
    feats = [{"properties": {"objectid": 7}, "geometry": BAD_GEOMETRY[name]}]
    with pytest.raises(ValueError, match="objectid 7"):
        features_to_table(feats, ["objectid"])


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
