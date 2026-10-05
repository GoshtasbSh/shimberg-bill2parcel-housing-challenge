# These tests check the Session 03 parcel joins: rents, limits, millage, fees, ceiling,
# flood zone, transit stop, zoning (verified or proxy), ACSC and proxy accuracy.
# Session 03 made them; every layer is synthetic and written into tmp_path at run time.
from pathlib import Path
from typing import Any

import pyarrow as pa
import pytest
from b2p.cli import main
from b2p.parcel_accuracy import proxy_accuracy
from b2p.store import build_store, connect
from synth_parcels import (
    COUNTY_A_FMR,
    NO_POINT,
    ZIP_A_FMR,
    write_new_layers,
)
from synth_store import (
    CITY_A,
    CITY_B,
    parcel_id,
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
        row = con.sql(sql).fetchone()
    finally:
        con.close()
    assert row is not None
    return row[0]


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


def test_parcel_without_zip_gets_county_rent_and_flag(sample: Path) -> None:
    for pid in ("SYN-11010", "SYN-11011"):  # blank ZIP, NULL ZIP
        got = one(sample, 11, pid, "phy_zipcd, rent_2br, rent_source")
        assert got[1:] == (COUNTY_A_FMR[2], "county_fmr")


def test_parcel_with_a_zip_missing_from_small_area_rents_gets_county_rent(
    sample: Path,
) -> None:
    assert one(sample, 11, "SYN-11012", "rent_2br, rent_source") == (
        COUNTY_A_FMR[2],
        "county_fmr",
    )


def test_a_zip_row_of_another_hud_area_is_not_used(sample: Path) -> None:
    assert one(sample, 11, "SYN-11020", "rent_2br, rent_source") == (
        COUNTY_A_FMR[2],
        "county_fmr",
    )


def test_parcel_with_a_small_area_zip_gets_every_zip_rent(sample: Path) -> None:
    columns = "rent_0br, rent_1br, rent_2br, rent_3br, rent_4br, rent_source"
    assert one(sample, 11, "SYN-11004", columns) == (*ZIP_A_FMR, "zip")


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
    columns = "flood_zone, flood_reason, transit_within_1mi, in_acsc, impact_fee_reason"
    assert one(sample, 13, NO_POINT[1], columns) == (
        None,
        "no parcel point",
        None,
        None,
        "no place code, so city or unincorporated is unknown",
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
        assert got == ("multifamily", "verified")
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


def test_verified_class_from_the_layer_name_only_has_null_confidence_and_a_reason(
    sample: Path,
) -> None:
    columns = "zoning_class, zoning_confidence, zoning_reason"
    got = one(sample, 11, parcel_id(11, 0), columns)
    assert got[:2] == ("multifamily", None)
    assert "district name in the layer, not a quoted code definition" in got[2]


def test_verified_class_other_has_null_confidence_and_a_reason(sample: Path) -> None:
    columns = "zoning_class, zoning_source, zoning_confidence, zoning_reason"
    got = one(sample, 11, parcel_id(11, 22), columns)
    assert got[:3] == ("other", "verified", None)
    assert got[3].startswith("verified class other:")


def test_proxy_row_with_a_confidence_has_no_zoning_reason(sample: Path) -> None:
    columns = "zoning_source, zoning_confidence, zoning_reason"
    assert one(sample, 11, "SYN-11020", columns) == ("proxy", 0.8, None)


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


def test_impact_fee_total_adds_per_unit_rows_that_apply(sample: Path) -> None:
    columns = "impact_fee_total_sf, impact_fee_reason"
    assert one(sample, 11, "SYN-11004", columns) == (1000.0, None)  # city A: 0 + school
    assert one(sample, 11, "SYN-11036", columns) == (1500.0, None)  # unincorporated


def test_impact_fee_total_is_null_when_a_component_is_missing(sample: Path) -> None:
    total, why = one(sample, 11, "SYN-11020", "impact_fee_total_sf, impact_fee_reason")
    assert total is None and "mobility" in why and "not_found" in why
    total, why = one(sample, 12, "SYN-12001", "impact_fee_total_sf, impact_fee_reason")
    assert (total, why) == (None, "no impact fee row for this county or place")


def test_county_limits_and_ceiling_join_by_county(sample: Path) -> None:
    columns = (
        "income_limit_80_p4, income_limit_120_p4, rent_limit_80_2br, "
        "rent_limit_120_2br, ceiling_units_per_year"
    )
    assert one(sample, 11, "SYN-11004", columns) == (
        50_004,
        75_004,
        1_502,
        2_002,
        1389.2,
    )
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


def write_joins(data: Path, pairs: list[tuple[str | None, str | None]]) -> None:
    n = len(pairs)
    write_part(
        data,
        "store/parcel_joins",
        11,
        {
            "co_no": pa.array([11] * n, pa.int16()),
            "parcel_id": [f"P{i}" for i in range(n)],
            "zoning_verified_class": pa.array([p[0] for p in pairs], pa.string()),
            "zoning_proxy_class": pa.array([p[1] for p in pairs], pa.string()),
        },
    )


PAIRS: list[tuple[str | None, str | None]] = [
    ("single_family", "single_family"),
    ("single_family", "single_family"),
    ("single_family", "multifamily"),
    ("commercial", "commercial"),
    (None, "single_family"),  # no verified class: not compared
    ("other", None),  # no proxy class (basis none): not compared
]


def test_proxy_accuracy_counts_matches_and_mismatches(data: Path) -> None:
    write_joins(data, PAIRS)
    got = proxy_accuracy(data, 11)
    assert (got["compared"], got["matches"]) == (4, 3)
    assert got["share"] == pytest.approx(0.75)
    assert got["confusion"] == {
        "single_family": {"single_family": 2, "multifamily": 1},
        "commercial": {"commercial": 1},
    }


def test_proxy_accuracy_refuses_a_county_without_joins(data: Path) -> None:
    with pytest.raises(ValueError, match="no parcel joins for county 12"):
        proxy_accuracy(data, 12)


def test_proxy_accuracy_command_prints_the_share(
    data: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    write_joins(data, PAIRS)
    assert main(["data", "proxy-accuracy", "--county", "11"]) == 0
    out = capsys.readouterr().out
    assert "county 11: 3 of 4 parcels match (75.0%)" in out
    assert "single_family -> multifamily: 1" in out


OTHER_PAIRS: list[tuple[str | None, str | None]] = [
    *PAIRS,
    ("other", "single_family"),
    ("other", "other"),
    ("two_family", "multifamily"),
]


def test_proxy_accuracy_also_reports_parcels_whose_verified_class_is_not_other(
    data: Path,
) -> None:
    write_joins(data, OTHER_PAIRS)
    got = proxy_accuracy(data, 11)
    assert (got["compared"], got["matches"]) == (7, 4)
    kept = got["excluding_other"]
    assert (kept["compared"], kept["matches"]) == (5, 3)
    assert kept["share"] == pytest.approx(0.6)


def test_proxy_accuracy_excluding_other_is_null_when_every_verified_class_is_other(
    data: Path,
) -> None:
    write_joins(data, [("other", "single_family")])
    kept = proxy_accuracy(data, 11)["excluding_other"]
    assert (kept["compared"], kept["matches"], kept["share"]) == (0, 0, None)


def test_proxy_accuracy_notes_that_the_proxy_never_predicts_two_family(
    data: Path,
) -> None:
    write_joins(data, OTHER_PAIRS)
    note = proxy_accuracy(data, 11)["two_family_note"]
    assert note.startswith("1 parcel verified two_family")
    assert "no duplex code" in note and "never predicts two_family" in note


def test_proxy_accuracy_has_no_two_family_note_without_two_family_parcels(
    data: Path,
) -> None:
    write_joins(data, PAIRS)
    assert proxy_accuracy(data, 11)["two_family_note"] is None


def test_proxy_accuracy_command_prints_the_share_without_other_and_the_note(
    data: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    write_joins(data, OTHER_PAIRS)
    assert main(["data", "proxy-accuracy", "--county", "11"]) == 0
    out = capsys.readouterr().out
    assert "4 of 7 parcels match (57.1%)" in out
    assert "verified class not other: 3 of 5 parcels match (60.0%)" in out
    assert "never predicts two_family" in out
