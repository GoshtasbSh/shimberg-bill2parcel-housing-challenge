# These tests check the parcel joins' walking distance to transit-ntad stops (D-1.29):
# network metres when roads-tiger is present, a labelled straight-line proxy without
# it, NULL without stops, and a stop across the county line found through the 805 m
# road buffer. Session V22 made them; every layer is synthetic, built at run time.
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pyarrow as pa
import pytest
from b2p.registry import fetch_layer
from b2p.store import build_store, connect
from pyproj import Transformer
from synth import copy_real_layers, local_server
from synth_store import write_part, write_polygon_part
from test_layer_roads_tiger import NEIGHBOUR, OWN, roads_zip, write_counties

PARCEL = (-82.305, 29.60)  # county 11, about 484 m west of the line lon -82.30
NEAR_STOP = (-82.2975, 29.60)  # county 12, about 242 m east of the line, on SYN-4
FAR_STOP = (-82.2825, 29.60)  # county 12, about 1,700 m east, on the dropped SYN-5
COLUMNS = "walk_dist_m, walk_within_1mi, walk_dist_basis"


@pytest.fixture(autouse=True)
def data(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    folder = tmp_path / "data"
    monkeypatch.setenv("B2P_DATA_DIR", str(folder))
    write_counties(folder)
    write_polygon_part(folder, 11, [("P", *PARCEL), ("NOPOINT", None, None)])  # type: ignore[list-item]
    return folder


@pytest.fixture
def roads(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    """Fetch roads-tiger for county 11 from synthetic TIGER zips (with the buffer)."""
    layers = copy_real_layers(tmp_path / "layers")
    monkeypatch.setenv("B2P_LAYERS_DIR", str(layers))
    routes = {
        "/ROADS/tl_2025_12001_roads.zip": roads_zip(tmp_path / "z1", "12001", OWN),
        "/ROADS/tl_2025_12003_roads.zip": roads_zip(
            tmp_path / "z3", "12003", NEIGHBOUR
        ),
    }
    with local_server(routes) as url:
        monkeypatch.setenv("B2P_CENSUS_BASE_URL", url)
        fetch_layer("roads-tiger", [11], layers)
    yield


def write_stops(data: Path, *stops: tuple[float, float]) -> None:
    write_part(
        data,
        "transit-ntad",
        11,
        {
            "stop_id": [f"S{i}" for i in range(len(stops))],
            "stop_type_text": ['"Bus"'] * len(stops),
            "lon": [s[0] for s in stops],
            "lat": [s[1] for s in stops],
        },
    )


def one(data: Path, pid: str) -> tuple[Any, ...]:
    build_store(data)
    con = connect(data)
    try:
        sql = f"SELECT {COLUMNS} FROM parcels WHERE parcel_id = ?"  # noqa: S608
        found = con.execute(sql, [pid]).fetchall()
    finally:
        con.close()
    assert len(found) == 1
    return found[0]


def straight(a: tuple[float, float], b: tuple[float, float]) -> float:
    to = Transformer.from_crs(4326, 6439, always_xy=True)
    (ax, bx), (ay, by) = to.transform([a[0], b[0]], [a[1], b[1]])
    return float(((ax - bx) ** 2 + (ay - by) ** 2) ** 0.5)


def test_a_stop_across_the_county_line_is_reached_through_the_buffered_roads(
    data: Path, roads: None
) -> None:
    write_stops(data, NEAR_STOP)
    dist, within, basis = one(data, "P")
    # parcel leg to the line node (about 484 m), SYN-4 (about 290 m), stop leg (48 m)
    assert basis == "network" and within is True
    assert 800 < dist < 850
    assert dist >= straight(PARCEL, NEAR_STOP)


def test_a_stop_on_a_road_past_the_buffer_is_not_reached(
    data: Path, roads: None
) -> None:
    write_stops(data, FAR_STOP)
    assert one(data, "P") == (None, False, "network")


def test_without_roads_the_distance_is_a_labelled_straight_line_proxy(
    data: Path,
) -> None:
    write_stops(data, NEAR_STOP)
    dist, within, basis = one(data, "P")
    assert basis == "straight-line: no roads-tiger data" and within is True
    assert dist == pytest.approx(straight(PARCEL, NEAR_STOP), abs=0.01)


def test_without_stops_the_distance_is_null_and_says_why(
    data: Path, roads: None
) -> None:
    assert one(data, "P") == (None, None, "no transit-ntad data")


def test_a_parcel_without_a_point_gets_no_distance(data: Path, roads: None) -> None:
    write_stops(data, NEAR_STOP)
    assert one(data, "NOPOINT") == (None, None, "no parcel point")


def test_an_empty_stop_partition_says_there_is_no_transit_data(
    data: Path, roads: None
) -> None:
    write_stops(data)
    assert one(data, "P") == (None, None, "no transit-ntad data")


def test_an_empty_road_partition_falls_back_to_the_labelled_straight_line(
    data: Path,
) -> None:
    write_stops(data, NEAR_STOP)
    write_part(data, "roads-tiger", 11, {"geometry": pa.array([], pa.binary())})
    dist, within, basis = one(data, "P")
    assert basis == "straight-line: no roads-tiger data" and within is True
    assert dist == pytest.approx(straight(PARCEL, NEAR_STOP), abs=0.01)
