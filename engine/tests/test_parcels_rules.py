# These tests check the stated tie rules of the parcel joins: classed zoning polygons
# only, lowest objectid among equal areas, no confidence when covering polygons
# disagree, SFHA first, and stops of every county.
# Session 03 made them; every layer is synthetic and written into tmp_path at run time.
from pathlib import Path
from typing import Any

import pyarrow as pa
import pytest
from b2p.store import build_store, connect
from synth_parcels import box_wkb
from synth_store import write_part, write_polygon_part

# One county 11 parcel point per rule, each far from the others.
POINTS = {
    "UNCLASSED": (-82.35, 29.65),
    "EQUAL": (-82.25, 29.65),
    "SFHA": (-82.15, 29.65),
    "STOP": (-82.05, 29.65),
    "AGREE": (-81.95, 29.65),
}


@pytest.fixture(autouse=True)
def data(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    folder = tmp_path / "data"
    monkeypatch.setenv("B2P_DATA_DIR", str(folder))
    monkeypatch.delenv("B2P_LAYERS_DIR", raising=False)
    return folder


def around(name: str, half: float) -> bytes:
    lon, lat = POINTS[name]
    return box_wkb(lon - half, lat - half, lon + half, lat + half)


def write_zoning(data: Path) -> None:
    """A small unclassed box inside a classed one; two equal boxes of two classes,
    higher id first; two boxes of one class, one inside the other."""
    rows = [
        (1, "0100R-1A", "single_family", around("UNCLASSED", 0.01)),
        (2, None, None, around("UNCLASSED", 0.001)),
        (9, "0100R-2", "multifamily", around("EQUAL", 0.01)),
        (4, "0100BW", "industrial", around("EQUAL", 0.01)),
        (21, "0100R-1A", "single_family", around("AGREE", 0.01)),
        (22, "0100R-1AA", "single_family", around("AGREE", 0.001)),
    ]
    write_part(
        data,
        "zoning-verified",
        11,
        {
            "objectid": pa.array([r[0] for r in rows], pa.int64()),
            "zone_code": pa.array([r[1] for r in rows], pa.string()),
            "zclass": pa.array([r[2] for r in rows], pa.string()),
            "geometry": pa.array([r[3] for r in rows], pa.binary()),
        },
    )


def write_flood(data: Path) -> None:
    """X (not SFHA) first, then a made-up zone outside the stated order marked SFHA."""
    rows = [("X", "F"), ("SYN-ZONE", "T")]
    write_part(
        data,
        "flood-nfhl",
        11,
        {
            "fld_zone": [r[0] for r in rows],
            "sfha_tf": [r[1] for r in rows],
            "geometry": pa.array([around("SFHA", 0.01)] * 2, pa.binary()),
        },
    )


def write_stops(data: Path) -> None:
    """County 11's only stop is far away; county 12's stop is 0.005 degree east."""
    lon, lat = POINTS["STOP"]
    for co_no, at in ((11, (-82.35, 29.9)), (12, (lon + 0.005, lat))):
        columns = {"stop_id": [f"S{co_no}"], "lon": [at[0]], "lat": [at[1]]}
        write_part(data, "transit-gtfs", co_no, columns)


@pytest.fixture
def sample(data: Path) -> Path:
    write_polygon_part(data, 11, [(n, *p) for n, p in POINTS.items()])
    write_zoning(data)
    write_flood(data)
    write_stops(data)
    build_store(data)
    return data


def one(data: Path, pid: str, columns: str) -> tuple[Any, ...]:
    con = connect(data)
    try:
        sql = f"SELECT {columns} FROM parcels WHERE parcel_id = ?"  # noqa: S608
        found = con.execute(sql, [pid]).fetchall()
    finally:
        con.close()
    assert len(found) == 1
    return found[0]


def test_small_unclassed_zoning_polygon_does_not_hide_the_classed_one_around_it(
    sample: Path,
) -> None:
    got = one(sample, "UNCLASSED", "zoning_class, zoning_source")
    assert got == ("single_family", "verified")


def test_equal_area_zoning_polygons_give_the_class_of_the_lowest_objectid(
    sample: Path,
) -> None:
    got = one(sample, "EQUAL", "zoning_class, zoning_source")
    assert got == ("industrial", "verified")


def test_a_special_flood_hazard_zone_outside_the_stated_order_beats_zone_x(
    sample: Path,
) -> None:
    assert one(sample, "SFHA", "flood_zone, sfha") == ("SYN-ZONE", True)


def test_a_stop_across_the_county_line_counts_within_one_mile(sample: Path) -> None:
    dist, within = one(sample, "STOP", "transit_dist_m, transit_within_1mi")
    assert within is True and 400 < dist < 600


def test_zoning_polygons_that_disagree_at_a_point_give_no_confidence_and_say_why(
    sample: Path,
) -> None:
    columns = "zoning_class, zoning_source, zoning_confidence, zoning_reason"
    why = "overlapping zoning polygons disagree (industrial, multifamily)"
    assert one(sample, "EQUAL", columns) == ("industrial", "verified", None, why)


def test_zoning_polygons_that_agree_at_a_point_keep_the_code_confidence(
    sample: Path,
) -> None:
    columns = "zoning_class, zoning_source, zoning_confidence, zoning_reason"
    assert one(sample, "AGREE", columns) == ("single_family", "verified", 1.0, None)


def test_an_unclassed_polygon_over_a_classed_one_is_not_a_disagreement(
    sample: Path,
) -> None:
    columns = "zoning_confidence, zoning_reason"
    assert one(sample, "UNCLASSED", columns) == (1.0, None)


def write_stale_zoning(data: Path) -> None:
    """Stored classes that classes.yaml no longer gives: 0100PD is other there and
    0100R-1A single_family, as if the table changed after the fetch."""
    rows = [
        (31, "0100PD", "single_family", around("UNCLASSED", 0.01)),
        (32, "0100R-1A", "other", around("EQUAL", 0.01)),
    ]
    write_part(
        data,
        "zoning-verified",
        11,
        {
            "objectid": pa.array([r[0] for r in rows], pa.int64()),
            "zone_code": pa.array([r[1] for r in rows], pa.string()),
            "zclass": pa.array([r[2] for r in rows], pa.string()),
            "geometry": pa.array([r[3] for r in rows], pa.binary()),
        },
    )


def test_class_confidence_and_reason_all_follow_classes_yaml_when_the_store_is_stale(
    data: Path,
) -> None:
    write_polygon_part(data, 11, [(n, *p) for n, p in POINTS.items()])
    write_stale_zoning(data)
    build_store(data)
    columns = "zoning_class, zoning_source, zoning_confidence, zoning_reason"
    got = one(data, "UNCLASSED", columns)
    assert got[:3] == ("other", "verified", None)
    assert got[3].startswith("verified class other: planned development")
    assert one(data, "EQUAL", columns) == ("single_family", "verified", 1.0, None)


def test_a_zoning_partition_of_only_unclassed_polygons_leaves_the_proxy_in_place(
    data: Path,
) -> None:
    write_polygon_part(data, 11, [(n, *p) for n, p in POINTS.items()])
    columns = {
        "objectid": pa.array([1], pa.int64()),
        "zone_code": pa.array([None], pa.string()),
        "zclass": pa.array([None], pa.string()),
        "geometry": pa.array([around("UNCLASSED", 0.01)], pa.binary()),
    }
    write_part(data, "zoning-verified", 11, columns)
    build_store(data)
    got = one(data, "UNCLASSED", "zoning_source, zoning_reason")
    assert got == (None, "no verified class at the point and no zoning-proxy data")
