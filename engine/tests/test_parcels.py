# These tests check the Session 03 parcel joins: rents, limits, millage, fees, ceiling,
# flood zone, transit stop, zoning (verified or proxy) and ACSC. Session 03 made them;
# every layer is synthetic and written into tmp_path at run time.
from pathlib import Path
from typing import Any

import pytest
from b2p.fees import fee_context, read_fee_rows, resolve
from b2p.pipeline import read_parcels
from b2p.store import build_store, connect
from synth_parcels import (
    COUNTY_A_RENTS,
    NO_POINT,
    write_new_layers,
)
from synth_store import (
    CITY_A,
    CITY_B,
    parcel_id,
    write_attributes,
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


@pytest.fixture
def sample(data: Path) -> Path:
    """The Session 02 store sample, one parcel without a point, and every new layer."""
    write_polygons(data)
    write_polygon_part(data, NO_POINT[0], [(NO_POINT[1], None, None)])  # type: ignore[list-item]
    write_attributes(data)
    write_places(data, [CITY_A, CITY_B])
    write_new_layers(data)
    build_store(data)
    return data


def one(data: Path, co_no: int, pid: str, columns: str) -> tuple[Any, ...]:
    con = connect(data)
    try:
        sql = f"SELECT {columns} FROM parcels WHERE co_no = ? AND parcel_id = ?"  # noqa: S608
        found = con.execute(sql, [co_no, pid]).fetchall()
    finally:
        con.close()
    assert len(found) == 1
    return found[0]


def scalar(data: Path, sql: str) -> Any:
    con = connect(data)
    try:
        return con.sql(sql).fetchall()[0][0]
    finally:
        con.close()


def test_parcels_view_keeps_every_parcel_after_the_new_joins(sample: Path) -> None:
    assert scalar(sample, "SELECT count(*) FROM parcel_polygons") == 51
    assert scalar(sample, "SELECT count(*) FROM parcels") == 51


def test_every_parcel_with_a_point_has_a_zoning_class_and_source_or_a_reason(
    sample: Path,
) -> None:
    sql = (
        "SELECT count(*) FROM parcels WHERE lon IS NOT NULL AND zoning_class IS NOT "
        "NULL AND zoning_source NOT IN ('verified', 'proxy')"
    )
    assert scalar(sample, sql) == 0
    sql = (
        "SELECT list((parcel_id, zoning_reason IS NOT NULL)) FROM parcels WHERE lon "
        "IS NOT NULL AND (zoning_class IS NULL OR zoning_source IS NULL)"
    )
    # Only the parcel with no use code and no classed polygon, and it has a reason.
    assert scalar(sample, sql) == [("SYN-12003", True)]
    assert one(sample, 13, NO_POINT[1], "zoning_class, zoning_source") == (None, None)


def test_every_parcel_of_a_county_gets_the_county_rent_whatever_its_zip(
    sample: Path,
) -> None:
    # V12: rents are per county (rents-acs, ACS B25031); the ZIP no longer matters.
    columns = "rent_0br, rent_1br, rent_2br, rent_3br, rent_4br, rent_source"
    for pid in ("SYN-11004", "SYN-11010", "SYN-11011", "SYN-11012", "SYN-11020"):
        assert one(sample, 11, pid, columns) == (*COUNTY_A_RENTS, "acs_b25031")


def test_point_in_two_flood_zones_takes_the_special_flood_hazard_zone(
    sample: Path,
) -> None:
    assert one(sample, 11, "SYN-11003", "flood_zone, sfha") == ("AE", True)
    assert one(sample, 11, "SYN-11039", "flood_zone, sfha") == ("AE", True)
    assert one(sample, 11, "SYN-11004", "flood_zone, sfha") == ("X", False)


def test_point_in_two_special_flood_hazard_zones_takes_the_first_in_the_stated_order(
    sample: Path,
) -> None:
    assert one(sample, 11, parcel_id(11, 2), "flood_zone, sfha") == ("VE", True)


def test_a_zone_beats_ae_zone_where_both_cover_the_point(sample: Path) -> None:
    assert one(sample, 11, parcel_id(11, 1), "flood_zone, sfha") == ("A", True)


def test_parcel_inside_a_flood_zone_has_no_flood_reason(sample: Path) -> None:
    assert one(sample, 11, "SYN-11004", "flood_zone, flood_reason") == ("X", None)
    assert one(sample, 11, "SYN-11003", "flood_zone, flood_reason") == ("AE", None)


def test_x_zone_beats_d_zone_where_both_cover_the_point(sample: Path) -> None:
    assert one(sample, 11, parcel_id(11, 21), "flood_zone, sfha") == ("X", False)


def test_parcel_outside_every_flood_zone_gets_null_zone_with_reason(
    sample: Path,
) -> None:
    got = one(sample, 11, "SYN-11020", "flood_zone, sfha, flood_reason")
    assert got == (None, None, "outside every flood zone polygon")


def test_parcel_in_a_county_without_flood_data_gets_null_zone_with_reason(
    sample: Path,
) -> None:
    got = one(sample, 12, "SYN-12001", "flood_zone, flood_reason")
    assert got == (None, "no flood-nfhl data for this county")


def test_parcel_without_a_point_gets_null_zone_with_reason(sample: Path) -> None:
    got = one(sample, 13, NO_POINT[1], "flood_zone, sfha, flood_reason")
    assert got == (None, None, "no parcel point")


def test_parcel_without_a_point_keeps_its_row_with_reasons(sample: Path) -> None:
    columns = "flood_zone, flood_reason, transit_within_1mi, in_acsc, place_geoid"
    assert one(sample, 13, NO_POINT[1], columns) == (
        None,
        "no parcel point",
        None,
        None,
        None,
    )


def test_transit_distance_is_meters_within_one_mile_else_null(sample: Path) -> None:
    near = one(sample, 11, parcel_id(11, 0), "transit_dist_m, transit_within_1mi")
    assert near[1] is True and 1_090 < near[0] < 1_130
    far = one(sample, 11, "SYN-11010", "transit_dist_m, transit_within_1mi")
    assert far == (None, False)
    assert one(sample, 12, "SYN-12001", "transit_dist_m, transit_within_1mi") == (
        None,
        None,
    )


def test_parcel_in_two_overlapping_zoning_polygons_gets_the_smaller_one(
    sample: Path,
) -> None:
    for pid in (parcel_id(11, i) for i in range(3)):
        got = one(sample, 11, pid, "zoning_class, zoning_source")
        assert got == ("commercial", "verified")
    got = one(sample, 11, "SYN-11003", "zoning_class, zoning_source")
    assert got == ("single_family", "verified")


def test_parcel_on_a_shared_zoning_edge_gets_one_class(sample: Path) -> None:
    got = one(sample, 11, "SYN-11039", "zoning_class, zoning_source")
    assert got == ("industrial", "verified")


def test_parcel_outside_verified_zoning_or_in_an_unclassed_polygon_uses_proxy(
    sample: Path,
) -> None:
    columns = "zoning_class, zoning_source, zoning_confidence"
    assert one(sample, 11, "SYN-11020", columns) == ("single_family", "proxy", 0.8)
    assert one(sample, 11, "SYN-11036", columns) == ("single_family", "proxy", 0.8)


def test_parcel_without_use_code_or_classed_flu_polygon_has_no_class_and_a_reason(
    sample: Path,
) -> None:
    columns = "zoning_class, zoning_source, zoning_confidence, zoning_reason"
    assert one(sample, 12, "SYN-12003", columns) == (
        None,
        None,
        None,
        "no use code in lookup.yaml and no classed FLU polygon at the point",
    )


def test_verified_class_with_a_quoted_code_definition_has_confidence_one(
    sample: Path,
) -> None:
    columns = "zoning_class, zoning_source, zoning_confidence, zoning_reason"
    got = one(sample, 11, "SYN-11004", columns)
    assert got == ("single_family", "verified", 1.0, None)


def test_verified_class_from_a_plan_file_has_null_confidence_and_a_reason(
    sample: Path,
) -> None:
    columns = "zoning_class, zoning_confidence, zoning_reason"
    got = one(sample, 11, parcel_id(11, 0), columns)
    assert got[:2] == ("commercial", None)
    assert "comprehensive plan file whose adoption was not confirmed" in got[2]


def test_verified_class_other_has_null_confidence_and_a_reason(sample: Path) -> None:
    columns = "zoning_class, zoning_source, zoning_confidence, zoning_reason"
    got = one(sample, 11, parcel_id(11, 22), columns)
    assert got[:3] == ("other", "verified", None)
    assert got[3].startswith("verified class other:")


def test_proxy_row_says_its_confidence_is_a_lookup_judgment_and_names_the_basis(
    sample: Path,
) -> None:
    columns = "zoning_source, zoning_confidence, zoning_reason"
    why = "proxy: confidence is a lookup judgment, not measured; basis use_code"
    assert one(sample, 11, "SYN-11020", columns) == ("proxy", 0.8, why)


def test_parcel_with_no_zoning_class_has_a_zoning_reason(sample: Path) -> None:
    got = one(sample, 13, NO_POINT[1], "zoning_class, zoning_reason")
    assert got == (None, "no verified class at the point and no zoning-proxy data")


def test_parcel_in_two_acsc_areas_takes_the_first_name(sample: Path) -> None:
    assert one(sample, 12, parcel_id(12, 0), "in_acsc, acsc_name") == (
        True,
        "SYN AREA A",
    )
    assert one(sample, 12, "SYN-12001", "in_acsc, acsc_name") == (False, None)


def test_millage_takes_the_tax_authority_row_else_the_county_total(
    sample: Path,
) -> None:
    columns = "tax_auth_cd, total_millage, millage_source"
    assert one(sample, 11, "SYN-11004", columns) == ("0100", 22.5, "tacd")
    assert one(sample, 11, "SYN-11020", columns) == ("0999", 20.0, "county")
    assert one(sample, 11, "SYN-11005", columns) == (None, 20.0, "county")
    assert one(sample, 12, "SYN-12001", columns) == ("0100", 18.0, "county")


def _sf_fee(data: Path, co_no: int, pid: str) -> tuple[float, bool, str]:
    """V13: the resolver's sf fee of pid (sf standing in for an option, tests only)."""
    con = connect(data)
    try:
        fee_rows = read_fee_rows(con, ["12001", "12003"])
    finally:
        con.close()
    parcels = read_parcels(data, [co_no])
    i = parcels.column("parcel_id").to_pylist().index(pid)
    got = resolve(
        fee_context(parcels, fee_rows, fee_types={"duplex": "sf"}), "duplex", 1500.0
    )
    return (
        float(got.per_unit[i]),
        bool(got.complete[i]),
        got.missing_texts[got.missing[i]],
    )


def test_the_parcels_view_has_no_sf_only_impact_fee_total(sample: Path) -> None:
    # ARCH-9: the parcels_view.sql `housing_type = 'sf'` join is gone.
    con = connect(sample)
    try:
        names = {r[0] for r in con.sql("DESCRIBE parcels").fetchall()}
    finally:
        con.close()
    assert not {"impact_fee_total_sf", "impact_fee_reason"} & names


def test_impact_fee_total_adds_per_unit_rows_that_apply(sample: Path) -> None:
    assert _sf_fee(sample, 11, "SYN-11004") == (1000.0, True, "")  # city A: 0 + school
    assert _sf_fee(sample, 11, "SYN-11036") == (1500.0, True, "")  # unincorporated


def test_impact_fee_total_is_flagged_when_a_component_is_missing(sample: Path) -> None:
    total, complete, why = _sf_fee(sample, 11, "SYN-11020")
    assert total == 1000.0 and not complete and "mobility: not_found" in why
    total, complete, why = _sf_fee(sample, 12, "SYN-12001")
    assert (total, complete, why) == (
        0.0,
        False,
        "no impact fee row for this county or place",
    )


def test_county_limits_and_ceiling_join_by_county(sample: Path) -> None:
    columns = (
        "income_limit_80_p4, income_limit_120_p4, rent_limit_80_2br, "
        "rent_limit_120_2br, ceiling_units_per_year"
    )
    expected = (50_004, 75_004, 1_502, 2_002, 1389.2)
    assert one(sample, 11, "SYN-11004", columns) == expected
    assert one(sample, 12, "SYN-12001", columns) == (None, None, None, None, None)


def test_store_without_new_layers_keeps_the_new_columns_as_nulls(data: Path) -> None:
    write_polygons(data)
    build_store(data)
    sql = "SELECT count(*), count(rent_2br), count(zoning_class) FROM parcels"
    con = connect(data)
    try:
        assert con.sql(sql).fetchall() == [(50, 0, 0)]
    finally:
        con.close()
