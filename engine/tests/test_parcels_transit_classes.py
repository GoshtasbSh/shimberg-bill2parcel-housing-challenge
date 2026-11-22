# These tests check the V22 WP2 transit class columns end to end through build_store
# and the parcels view: statutory hub distances (rail only, and with listed bus
# transfer stations), the TOD major stop with its rail-only or CARRYOVER basis, the
# quarter and half mile flags and the per-county class summary. Session V22 made them;
# every layer, hub list and licence register is synthetic, built at run time.
from pathlib import Path
from typing import Any

import pyarrow.parquet as pq
import pytest
import yaml
from b2p import gtfs_licences
from b2p.store import build_store, connect
from synth_store import write_part
from test_gtfs_licences import LABEL, agency, register
from test_parcels_walk import NEAR_STOP, data, roads  # noqa: F401  (fixtures)

COLUMNS = (
    "walk_dist_m, transit_stop_quarter_mi, hub_dist_m, hub_listed_dist_m, "
    "hub_half_mi, hub_listed_half_mi, tod_major_dist_m, tod_major_half_mi, "
    "tod_major_basis"
)


def write_stops(root: Path, *stops: tuple[float, float, str, str]) -> None:
    write_part(
        root,
        "transit-ntad",
        11,
        {
            "feed_id": ["syn"] * len(stops),
            "stop_id": [s[3] for s in stops],
            "stop_type_text": [s[2] for s in stops],
            "lon": [s[0] for s in stops],
            "lat": [s[1] for s in stops],
        },
    )


def write_hubs(layers: Path, stop_id: str) -> None:
    hub = {
        "county_fips": "12001",
        "name": "Synthetic Transfer Station",
        "agency": "Synthetic Transit",
        "stops": [{"feed_id": "syn", "stop_id": stop_id, "ntad_stop_name": "Syn"}],
        "source_url": "https://example.org/hubs",
        "access_date": "2026-11-08",
        "quote": "synthetic",
        "match_note": "synthetic",
    }
    text = yaml.safe_dump({"schema_version": 1, "statewide_list": "NOT FOUND"})
    path = layers / "transit-ntad" / "hubs.yaml"
    path.write_text(text + yaml.safe_dump({"hubs": [hub]}), encoding="utf-8")


def row(root: Path, pid: str) -> dict[str, Any]:
    build_store(root)
    con = connect(root)
    try:
        sql = f"SELECT {COLUMNS} FROM parcels WHERE parcel_id = ?"  # noqa: S608
        found = con.execute(sql, [pid]).fetchall()
    finally:
        con.close()
    assert len(found) == 1
    return dict(zip([c.strip() for c in COLUMNS.split(",")], found[0], strict=True))


def summary(root: Path) -> dict[str, tuple[int, str]]:
    path = root / "store" / "parcel_joins" / "co_no=11" / "transit_classes.parquet"
    t = pq.read_table(path).to_pylist()
    assert {r["co_no"] for r in t} == {11}
    return {r["class"]: (r["stop_count"], r["label"]) for r in t}


def test_a_rail_stop_is_a_hub_and_a_tod_major_stop(
    data: Path,  # noqa: F811
    roads: None,  # noqa: F811
) -> None:
    write_stops(data, (*NEAR_STOP, '"Rail"', "R1"))
    got = row(data, "P")
    assert 800 < got["walk_dist_m"] < 850  # WP1 planted path
    assert got["hub_dist_m"] == got["walk_dist_m"] == got["tod_major_dist_m"]
    assert got["hub_listed_dist_m"] == got["hub_dist_m"]
    assert got["transit_stop_quarter_mi"] is False
    assert got["hub_half_mi"] is (got["hub_dist_m"] <= 804.672)
    assert got["tod_major_basis"] == LABEL
    assert summary(data)["tod_major"] == (1, LABEL)


def test_a_listed_bus_hub_moves_only_the_listed_distance(
    data: Path,  # noqa: F811
    roads: None,  # noqa: F811
    tmp_path: Path,
) -> None:
    write_hubs(tmp_path / "layers", "B1")
    write_stops(data, (*NEAR_STOP, '"Bus"', "B1"))
    got = row(data, "P")
    assert got["hub_dist_m"] is None and got["hub_half_mi"] is False
    assert got["tod_major_dist_m"] is None and got["tod_major_half_mi"] is False
    assert got["hub_listed_dist_m"] == got["walk_dist_m"]
    assert got["hub_listed_half_mi"] is (got["walk_dist_m"] <= 804.672)
    found = summary(data)
    assert found["hub"][0] == 0 and found["hub_listed"][0] == 1
    assert found["any"][0] == 1


def test_a_licensed_feed_labels_tod_carryover(
    data: Path,  # noqa: F811
    roads: None,  # noqa: F811
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    reg = tmp_path / "licences.yaml"
    licensed = agency(
        licence_quote="CC BY 4.0", licence_class="attribution", derived_use_allowed=True
    )
    reg.write_text(yaml.safe_dump(register(licensed)), encoding="utf-8")
    monkeypatch.setattr(gtfs_licences, "REGISTER", reg)
    write_stops(data, (*NEAR_STOP, '"Bus"', "B1"))
    got = row(data, "P")
    assert got["tod_major_basis"] == "bus headway not built: CARRYOVER"
    assert summary(data)["tod_major"] == (0, "bus headway not built: CARRYOVER")


def test_without_stops_every_class_is_null_and_says_why(
    data: Path,  # noqa: F811
    roads: None,  # noqa: F811
) -> None:
    got = row(data, "P")
    assert got["tod_major_basis"] == "no transit-ntad data"
    assert all(v is None for k, v in got.items() if k != "tod_major_basis")


def test_a_parcel_without_a_point_gets_no_class_values(
    data: Path,  # noqa: F811
    roads: None,  # noqa: F811
) -> None:
    write_stops(data, (*NEAR_STOP, '"Rail"', "R1"))
    got = row(data, "NOPOINT")
    assert got["tod_major_basis"] == "no parcel point"
    assert all(v is None for k, v in got.items() if k != "tod_major_basis")


def test_stops_without_class_fields_still_count_as_any_stop(
    data: Path,  # noqa: F811
    roads: None,  # noqa: F811
) -> None:
    write_part(data, "transit-ntad", 11, {"lon": [NEAR_STOP[0]], "lat": [NEAR_STOP[1]]})
    got = row(data, "P")
    assert got["walk_dist_m"] is not None and got["hub_dist_m"] is None
    assert got["tod_major_basis"] == LABEL


def test_a_store_built_before_wp2_reads_the_class_columns_as_null() -> None:
    from b2p.parcels_view import JOINS_CLASSES, parcels_sql

    old = parcels_sql({"parcel_polygons", "parcel_joins"})
    assert "NULL::DOUBLE AS hub_dist_m" in old
    assert "NULL::VARCHAR AS tod_major_basis" in old
    new = parcels_sql({"parcel_polygons", "parcel_joins", JOINS_CLASSES})
    assert "j.hub_dist_m AS hub_dist_m" in new
