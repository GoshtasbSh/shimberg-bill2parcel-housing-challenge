# These tests check NULL rules of the parcels view: rent_source stays NULL where the
# parcel's county has no HUD county FMR row, a ZIP row with a blank rent gives way to
# the county FMR, and in_acsc stays NULL (not false) when the store has no ACSC data.
# It also checks that the build refuses a stored polygon that is not valid, since every
# fetch now stores shapes repaired, instead of repairing it with no time limit.
# Session 03 made them after reviews; every layer is synthetic, written into tmp_path.
from pathlib import Path
from typing import Any

import pyarrow as pa
import pytest
import shapely
import synth_parcels
from b2p.store import build_store, connect
from synth_parcels import COUNTY_A_FMR, NO_POINT, write_flood, write_new_layers
from synth_store import (
    CITY_A,
    CITY_B,
    write_attributes,
    write_part,
    write_places,
    write_polygon_part,
    write_polygons,
)


@pytest.fixture(autouse=True)
def data(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    folder = tmp_path / "data"
    monkeypatch.setenv("B2P_DATA_DIR", str(folder))
    monkeypatch.delenv("B2P_LAYERS_DIR", raising=False)
    return folder


def base_store(data: Path) -> None:
    write_polygons(data)
    write_attributes(data)
    write_places(data, [CITY_A, CITY_B])


def one(data: Path, co_no: int, pid: str, columns: str) -> tuple[Any, ...]:
    con = connect(data)
    try:
        sql = f"SELECT {columns} FROM parcels WHERE co_no = ? AND parcel_id = ?"  # noqa: S608
        found = con.execute(sql, [co_no, pid]).fetchall()
    finally:
        con.close()
    assert len(found) == 1
    return found[0]


def test_a_parcel_in_a_county_without_a_county_fmr_row_has_no_rent_source(
    data: Path,
) -> None:
    base_store(data)
    write_polygon_part(data, NO_POINT[0], [(NO_POINT[1], None, None)])  # type: ignore[list-item]
    write_new_layers(data)  # county FMR rows for FIPS 12001 and 12003 only
    build_store(data)
    columns = "rent_0br, rent_1br, rent_2br, rent_3br, rent_4br, rent_source"
    assert one(data, NO_POINT[0], NO_POINT[1], columns) == (None,) * 6


def test_in_acsc_is_null_not_false_when_the_store_has_no_acsc_data(data: Path) -> None:
    base_store(data)
    write_flood(data)  # a spatial layer, so the parcel joins are built
    build_store(data)
    got = one(data, 11, "SYN-11004", "lon IS NOT NULL, flood_zone, in_acsc, acsc_name")
    assert got[0] is True and got[1] is not None
    assert got[2:] == (None, None)


def test_a_zip_row_with_one_blank_rent_gives_way_to_the_county_fmr(
    data: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(synth_parcels, "ZIP_A_FMR", [1100, 1101, 1102, None, 1104])
    base_store(data)
    write_new_layers(data)  # SYN-11004 has ZIP 32601, whose ZIP row now lacks fmr_3
    build_store(data)
    columns = "rent_0br, rent_1br, rent_2br, rent_3br, rent_4br, rent_source"
    assert one(data, 11, "SYN-11004", columns) == (*COUNTY_A_FMR, "county_fmr")


def test_the_build_refuses_a_stored_flood_polygon_that_is_not_valid(
    data: Path,
) -> None:
    base_store(data)
    bowtie = shapely.Polygon(
        [(-82.4, 29.6), (-82.3, 29.7), (-82.3, 29.6), (-82.4, 29.7)]
    )
    columns = {"fld_zone": ["X"], "sfha_tf": ["F"]}
    columns["geometry"] = pa.array([shapely.to_wkb(bowtie)], pa.binary())  # type: ignore[list-item]
    write_part(data, "flood-nfhl", 11, columns)
    with pytest.raises(ValueError, match="flood-nfhl holds 1 invalid shape"):
        build_store(data)
