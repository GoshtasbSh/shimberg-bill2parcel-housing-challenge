# These tests check that the parcels view keeps one row per polygon row: a polygon row
# without a parcel id gets reasons, and duplicate keys in a joined table add no rows.
# Session 03 made them; every layer is synthetic and written into tmp_path at run time.
from pathlib import Path
from typing import Any

import pyarrow as pa
import pyarrow.parquet as pq
import pytest
from b2p.store import build_store, connect
from synth_parcels import NO_POINT, ZIP_A_FMR, write_new_layers
from synth_store import (
    CITY_A,
    CITY_B,
    parcel_point,
    parcels,
    write_attributes,
    write_places,
    write_polygon_part,
    write_polygons,
)

NO_ID = "no parcel id, so no parcel joins"


@pytest.fixture(autouse=True)
def data(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    folder = tmp_path / "data"
    monkeypatch.setenv("B2P_DATA_DIR", str(folder))
    monkeypatch.delenv("B2P_LAYERS_DIR", raising=False)
    return folder


def write_sample(data: Path) -> None:
    """The store sample with every new layer and one county 11 row without an id.

    The row without an id sits on the point of the fifth county 11 parcel, inside the
    X flood zone and the single family zoning polygon.
    """
    write_polygons(data)
    rows = [(p, *parcel_point(co, i)) for co, i, p in parcels() if co == 11]
    write_polygon_part(data, 11, [*rows, (None, *parcel_point(11, 4))])  # type: ignore[list-item]
    write_polygon_part(data, NO_POINT[0], [(NO_POINT[1], None, None)])  # type: ignore[list-item]
    write_attributes(data)
    write_places(data, [CITY_A, CITY_B])
    write_new_layers(data)


def rows(data: Path, sql: str) -> list[tuple[Any, ...]]:
    con = connect(data)
    try:
        return con.sql(sql).fetchall()
    finally:
        con.close()


def test_polygon_row_without_a_parcel_id_keeps_its_row(data: Path) -> None:
    write_sample(data)
    build_store(data)
    assert rows(data, "SELECT count(*) FROM parcels") == [(52,)]


def test_polygon_row_without_a_parcel_id_says_why_flood_and_zoning_are_null(
    data: Path,
) -> None:
    write_sample(data)
    build_store(data)
    sql = (
        "SELECT lon IS NOT NULL, flood_zone, flood_reason, zoning_class, "
        "zoning_source, zoning_reason FROM parcels WHERE parcel_id IS NULL"
    )
    assert rows(data, sql) == [(True, None, NO_ID, None, None, NO_ID)]


def add_copy(data: Path, layer_id: str, row: int, changes: dict[str, Any]) -> None:
    """Append a copy of one row of a statewide synthetic table, some values changed."""
    path = data / layer_id / f"{layer_id}.parquet"
    table = pq.read_table(path)
    copy = table.slice(row, 1)
    for name, value in changes.items():
        i = copy.schema.get_field_index(name)
        copy = copy.set_column(i, name, pa.array([value], copy.schema.field(i).type))
    pq.write_table(pa.concat_tables([table, copy]), path)


def write_duplicates(data: Path) -> None:
    """A second row for every key the parcels view must pick one row for.

    Rents: county 12001 under a later area code, and ZIP 32601 again with higher rents.
    Limits: a second standard 80% row. Millage: a newer TACD 0100 row and an older
    county 11 row. BEBR: a second 12001 row with a higher ceiling.
    """
    add_copy(data, "rents-hud", 0, {"hud_area_code": "METRO-SYN-Z", "fmr_2": 7002})
    add_copy(data, "rents-hud", 2, {"fmr_2": 1202})
    add_copy(data, "income-limits-fhfc", 0, {"income_p4": 52_004})
    add_copy(data, "millage-dor", 2, {"tax_year": 2026, "total_millage": 23.5})
    add_copy(data, "millage-dor", 0, {"tax_year": 2024, "total_millage": 99.0})
    add_copy(data, "bebr-projections", 0, {"ceiling_units_per_year": 9999.0})


@pytest.fixture
def doubled(data: Path) -> Path:
    write_polygons(data)
    write_polygon_part(data, NO_POINT[0], [(NO_POINT[1], None, None)])  # type: ignore[list-item]
    write_attributes(data)
    write_places(data, [CITY_A, CITY_B])
    write_new_layers(data)
    write_duplicates(data)
    build_store(data)
    return data


def test_duplicate_keys_in_joined_tables_add_no_parcel_rows(doubled: Path) -> None:
    assert rows(doubled, "SELECT count(*) FROM parcels") == [(51,)]


def test_duplicate_county_rent_rows_take_the_lowest_hud_area_code(
    doubled: Path,
) -> None:
    sql = "SELECT rent_2br, rent_source FROM parcels WHERE parcel_id = 'SYN-11012'"
    assert rows(doubled, sql) == [(1002, "county_fmr")]


def test_duplicate_zip_rent_rows_take_the_lowest_two_bedroom_rent(
    doubled: Path,
) -> None:
    sql = "SELECT rent_2br, rent_source FROM parcels WHERE parcel_id = 'SYN-11004'"
    assert rows(doubled, sql) == [(1102, "zip")]


def test_a_zip_with_a_cheaper_row_in_another_hud_area_keeps_its_own_area_rents(
    data: Path,
) -> None:
    write_sample(data)  # rents row 2 is ZIP 32601 in the county's own area
    add_copy(data, "rents-hud", 2, {"hud_area_code": "OTHER-SYN-C", "fmr_2": 902})
    build_store(data)
    sql = (
        "SELECT rent_0br, rent_1br, rent_2br, rent_3br, rent_4br, rent_source "
        "FROM parcels WHERE parcel_id = 'SYN-11004'"
    )
    assert rows(data, sql) == [(*ZIP_A_FMR, "zip")]


def test_duplicate_limit_rows_take_the_lowest_income_limit(doubled: Path) -> None:
    sql = "SELECT income_limit_80_p4 FROM parcels WHERE parcel_id = 'SYN-11004'"
    assert rows(doubled, sql) == [(50_004,)]


def test_duplicate_millage_rows_take_the_latest_tax_year(doubled: Path) -> None:
    sql = (
        "SELECT parcel_id, total_millage, millage_source FROM parcels "
        "WHERE parcel_id IN ('SYN-11004', 'SYN-11020') ORDER BY parcel_id"
    )
    assert rows(doubled, sql) == [
        ("SYN-11004", 23.5, "tacd"),
        ("SYN-11020", 20.0, "county"),
    ]


def test_duplicate_projection_rows_take_the_lowest_ceiling(doubled: Path) -> None:
    sql = "SELECT ceiling_units_per_year FROM parcels WHERE parcel_id = 'SYN-11004'"
    assert rows(doubled, sql) == [(1389.2,)]


def test_impact_fee_reason_lists_its_parts_in_one_fixed_order(data: Path) -> None:
    write_polygons(data)
    write_polygon_part(data, NO_POINT[0], [(NO_POINT[1], None, None)])  # type: ignore[list-item]
    write_attributes(data)
    write_places(data, [CITY_A, CITY_B])
    write_new_layers(data)
    path = data / "impact-fees" / "co_no=11" / "part.parquet"
    table = pq.read_table(path)
    names = [f"Body {n:02d}" for n in (7, 31, 2, 19, 40, 11, 26, 3, 35, 14, 22, 9)]
    school = table.slice(0, 1).to_pylist()[0]  # the countywide school row
    changed = {"status": "not_found", "amount": None, "basis": None}
    copies = [school | changed | {"jurisdiction": name} for name in names]
    pq.write_table(
        pa.concat_tables([table, pa.Table.from_pylist(copies, table.schema)]), path
    )
    build_store(data)
    [(why,)] = rows(data, "SELECT impact_fee_reason FROM parcels "
                    "WHERE parcel_id = 'SYN-11036'")  # fmt: skip
    expected = [f"{name} school: not_found, no amount" for name in sorted(names)]
    assert why == "not summed: " + "; ".join(expected)


def test_a_parcel_with_two_assessment_years_shows_the_newest_year(data: Path) -> None:
    write_sample(data)
    part = data / "nal-dor" / "co_no=11" / "part.parquet"
    table = pq.read_table(part)
    at = table.column("parcel_id").to_pylist().index("SYN-11010")
    older = table.slice(at, 1)
    newest_jv = older.column("jv")[0].as_py()
    for name, value in (("asmnt_yr", 2025), ("jv", 1)):  # lower jv: no tie break win
        i = older.schema.get_field_index(name)
        older = older.set_column(i, name, pa.array([value], older.schema.field(i).type))
    pq.write_table(pa.concat_tables([older, table]), part)
    build_store(data)
    sql = "SELECT just_value FROM parcels WHERE parcel_id = 'SYN-11010'"
    assert rows(data, sql) == [(newest_jv,)]


def test_polygon_row_without_a_parcel_id_has_no_place_code_and_says_so(
    data: Path,
) -> None:
    write_sample(data)  # the row without an id sits inside Synthetic City A
    build_store(data)
    sql = "SELECT place_geoid, impact_fee_reason FROM parcels WHERE parcel_id IS NULL"
    why = "no place code, so city or unincorporated is unknown"
    assert rows(data, sql) == [(None, why)]
