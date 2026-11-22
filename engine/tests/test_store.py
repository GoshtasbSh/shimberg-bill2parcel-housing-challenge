# These tests check the DuckDB store, the parcel to place lookup and the parcels view.
# Session 02 made them; each test writes a clearly synthetic data folder at run time.
# Session 03 added the Session 03 column list.
from pathlib import Path
from typing import Any

import duckdb
import pyarrow as pa
import pyarrow.parquet as pq
import pytest
import shapely
from b2p.cli import main
from b2p.store import (
    COUNTY_FIPS,
    build_place_lookup,
    build_store,
    connect,
    join_report,
)
from synth import (
    SYN_PARCELS,
    add_layer_folder,
    copy_real_layers,
    layer_manifest,
    parcels_gdb,
)
from synth_parcels import write_new_layers
from synth_store import (
    CITY_A,
    CITY_B,
    NO_NAL,
    nal_columns,
    parcel_id,
    parcel_point,
    write_attributes,
    write_counties,
    write_part,
    write_places,
    write_polygon_part,
    write_polygons,
)

COLUMNS = [
    "parcel_id",
    "co_no",
    "county_fips",
    "place_geoid",
    "use_code",
    "lot_area_m2",
    "lot_sqft",
    "just_value",
    "land_value",
    "living_area",
    "year_built",
    "homestead",
    "lon",
    "lat",
    # Session 03 columns
    *["phy_zipcd", "tax_auth_cd"],
    *["sldl", "sldu"],  # Session V07 districts
    *[f"rent_{n}br" for n in range(5)],
    *["rent_source", "rent_reason", "rent_premium_new_build", "rent_premium_reason"],
    *["income_limit_80_p4", "income_limit_120_p4"],
    *[f"rent_limit_{p}_{n}br" for p in (80, 120) for n in range(5)],
    *["total_millage", "millage_source"],
    *["ceiling_units_per_year", "flood_zone", "sfha", "flood_reason", "transit_dist_m"],
    *["transit_within_1mi", "zoning_class", "zoning_source", "zoning_confidence"],
    *["zoning_reason", "in_acsc", "acsc_name", "zoning_code"],
    # Session V22: the walk distance (fix round: transit_dist_m keeps the pre-V22
    # rule) and the stop class columns (D-1.29 hub, D-1.37 TOD major stop)
    *["walk_dist_m", "walk_within_1mi", "walk_dist_basis"],
    *["transit_stop_quarter_mi", "hub_dist_m", "hub_listed_dist_m", "hub_half_mi"],
    *["hub_listed_half_mi", "tod_major_dist_m", "tod_major_half_mi"],
    "tod_major_basis",
    # Session V11e: the lot's minimum rotated rectangle sides (setback bound)
    *["lot_width_ft", "lot_depth_ft"],
    "compat_dist_m",  # V11e WP3 rest: distance to a compatibility neighbour district
]
EXPECTED_REPORT = {
    "polygons": 50,
    "attributes": 49,
    "joined": 48,
    "polygons_without_attributes": 2,
    "attributes_without_polygon": 1,
    "outside_any_place": 14,
}
PLACES_FETCH = """
import datetime as dt
import pyarrow as pa
import pyarrow.parquet as pq
import shapely
from b2p.download import snapshot_of

def fetch(out_dir, counties=None):
    box = shapely.to_wkb(shapely.box(-82.4, 29.6, -82.3, 29.7))
    table = pa.table({"place_geoid": ["1200001"], "name": ["Synthetic City A"],
                      "geometry": pa.array([box], pa.binary())})
    pq.write_table(table, out_dir / "places-census.parquet")
    return snapshot_of(out_dir, dt.date(2026, 1, 2))
"""


@pytest.fixture(autouse=True)
def data(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    folder = tmp_path / "data"
    monkeypatch.setenv("B2P_DATA_DIR", str(folder))
    return folder


@pytest.fixture
def sample(data: Path) -> Path:
    """Write all four synthetic layers, build the store and return the data folder."""
    write_polygons(data)
    write_attributes(data)
    write_places(data, [CITY_A, CITY_B])
    write_counties(data)
    build_store(data)
    return data


def rows(
    sql: str, data: Path, params: list[Any] | None = None
) -> list[tuple[Any, ...]]:
    con = connect(data)
    try:
        return con.execute(sql, params).fetchall()
    finally:
        con.close()


def place_of(data: Path, co_no: int, pid: str) -> str | None:
    sql = "SELECT place_geoid FROM parcels WHERE co_no = ? AND parcel_id = ?"
    found = rows(sql, data, [co_no, pid])
    assert len(found) == 1
    return found[0][0]


def test_county_fips_maps_alachua_and_miami_dade() -> None:
    assert (COUNTY_FIPS[11], COUNTY_FIPS[23], COUNTY_FIPS[24]) == (
        "12001",
        "12086",
        "12027",
    )
    assert (COUNTY_FIPS[12], COUNTY_FIPS[77]) == ("12003", "12133")
    assert sorted(COUNTY_FIPS) == list(range(11, 78))
    assert len(set(COUNTY_FIPS.values())) == 67


def test_parcels_view_count_equals_polygon_count(sample: Path) -> None:
    assert rows("SELECT count(*) FROM parcels", sample) == [(50,)]
    assert rows("SELECT count(*) FROM parcel_polygons", sample) == [(50,)]


def test_join_count_equals_expected_on_synthetic_sample(sample: Path) -> None:
    assert join_report(sample) == EXPECTED_REPORT


def test_parcels_outside_any_municipality_have_empty_place_code(sample: Path) -> None:
    outside = rows(
        "SELECT co_no, parcel_id FROM parcels WHERE place_geoid = ''", sample
    )
    expected = {(11, f"SYN-11{i:03d}") for i in range(35, 39)}
    expected |= {(12, parcel_id(12, i)) for i in range(10)}
    assert set(outside) == expected
    assert rows("SELECT count(*) FROM parcels WHERE place_geoid IS NULL", sample) == [
        (0,)
    ]
    assert place_of(sample, 11, "SYN-11020") == CITY_B[0]


def test_parcel_on_a_municipal_boundary_is_inside(sample: Path) -> None:
    assert parcel_point(11, 39) == (-82.40, 29.65)  # on the west edge of city A
    assert place_of(sample, 11, "SYN-11039") == CITY_A[0]


def test_parcels_view_has_the_documented_columns(sample: Path) -> None:
    described = rows("DESCRIBE parcels", sample)
    assert [r[0] for r in described] == COLUMNS
    types = {r[0]: r[1] for r in described}
    assert {types[c] for c in ("parcel_id", "county_fips", "place_geoid")} == {
        "VARCHAR"
    }
    assert (types["use_code"], types["homestead"]) == ("VARCHAR", "BOOLEAN")
    sql = "SELECT * FROM parcels WHERE co_no = 11 AND parcel_id = 'SYN-11004'"
    row = dict(zip(COLUMNS, rows(sql, sample)[0], strict=True))
    assert row["county_fips"] == "12001" and row["use_code"] == "001"
    assert row["lot_area_m2"] == pytest.approx(604.0)
    assert row["lot_sqft"] == pytest.approx(604.0 / 0.3048**2)
    assert (row["just_value"], row["land_value"], row["living_area"]) == (
        11004,
        504,
        1204,
    )
    assert (row["year_built"], row["homestead"]) == (1990, True)


def test_parcel_ids_with_leading_zeros_join(sample: Path) -> None:
    sql = "SELECT co_no, parcel_id, just_value FROM parcels"
    sql += " WHERE parcel_id IN ('00042', '42', '0000000001', '12E3') ORDER BY 1, 2"
    assert rows(sql, sample) == [
        (11, "0000000001", 11001),
        (11, "00042", 11000),
        (11, "12E3", 11002),
        (12, "00042", 12000),
    ]


def test_parcels_without_attributes_stay_in_the_view(sample: Path) -> None:
    sql = "SELECT co_no, parcel_id FROM parcels WHERE use_code IS NULL ORDER BY 1"
    assert rows(sql, sample) == sorted(NO_NAL)


def test_parcels_view_has_one_row_per_parcel_id(
    data: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    west = shapely.box(566_000, 640_000, 566_020, 640_030)
    east = shapely.box(566_100, 640_000, 566_120, 640_030)
    twice = [(11, "SYN-TWICE", west), (11, "SYN-TWICE", east)]
    gdb = parcels_gdb(tmp_path / "Twice.gdb", SYN_PARCELS + twice)
    monkeypatch.setenv("B2P_FGIO_GDB", str(gdb))
    monkeypatch.setenv("B2P_LAYERS_DIR", str(copy_real_layers(tmp_path / "layers")))
    assert main(["data", "fetch", "parcels-fgio", "--counties", "11"]) == 0
    sql = "SELECT count(*), count(DISTINCT (co_no, parcel_id)) FROM parcels"
    assert rows(sql, data) == [(31, 31)]


def test_parcels_view_has_the_lot_width_and_depth_in_feet(
    data: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # V11e: a 20 m x 30 m box in the synthetic metre projection; the joins (and so
    # the lot shape) are built when a spatial layer is there.
    write_new_layers(data)
    box = [(11, "SYN-BOX", shapely.box(566_200, 640_000, 566_220, 640_030))]
    gdb = parcels_gdb(tmp_path / "Box.gdb", SYN_PARCELS + box)
    monkeypatch.setenv("B2P_FGIO_GDB", str(gdb))
    monkeypatch.setenv("B2P_LAYERS_DIR", str(copy_real_layers(tmp_path / "layers")))
    assert main(["data", "fetch", "parcels-fgio", "--counties", "11"]) == 0
    sql = "SELECT lot_width_ft, lot_depth_ft FROM parcels WHERE parcel_id = 'SYN-BOX'"
    ((width, depth),) = rows(sql, data)
    assert width == pytest.approx(20 / 0.3048, rel=1e-9)
    assert depth == pytest.approx(30 / 0.3048, rel=1e-9)


def test_a_duplicate_attribute_row_does_not_add_a_parcel(data: Path) -> None:
    write_polygons(data)
    write_part(data, "nal-dor", 11, nal_columns(11, ["SYN-11004", "SYN-11004"]))
    build_store(data)
    assert rows("SELECT count(*) FROM parcels", data) == [(50,)]
    sql = "SELECT just_value FROM parcels WHERE parcel_id = 'SYN-11004'"
    assert rows(sql, data) == [(11000,)]


def test_a_duplicate_polygon_id_keeps_each_polygon_once(data: Path) -> None:
    write_polygons(data)
    twice = [("SYN-TWICE", -82.35, 29.65), ("SYN-TWICE", -82.25, 29.65)]
    write_polygon_part(data, 13, twice)
    write_places(data, [CITY_A, CITY_B])
    build_store(data)
    sql = "SELECT place_geoid FROM parcels WHERE parcel_id = 'SYN-TWICE'"
    assert rows(sql, data) == [(CITY_A[0],), (CITY_A[0],)]


def test_store_builds_without_optional_layers(data: Path) -> None:
    write_polygons(data)
    path = build_store(data)
    assert path == data / "b2p.duckdb"
    views = rows("SELECT view_name FROM duckdb_views() WHERE NOT internal", data)
    assert sorted(v[0] for v in views) == ["parcel_polygons", "parcels"]
    assert rows("SELECT count(*), count(use_code) FROM parcels", data) == [(50, 0)]
    assert rows("SELECT count(place_geoid) FROM parcels", data) == [(0,)]
    assert join_report(data)["polygons_without_attributes"] == 50


def test_place_lookup_writes_one_partition_per_county_with_text_ids(
    data: Path,
) -> None:
    write_polygons(data)
    write_places(data, [CITY_A, CITY_B])
    assert build_place_lookup(data) == 50
    folder = data / "store" / "parcel_place"
    assert sorted(p.name for p in folder.iterdir()) == ["co_no=11", "co_no=12"]
    table = pq.read_table(folder / "co_no=11" / "part.parquet")
    assert table.column_names == ["co_no", "parcel_id", "place_geoid"]
    assert table.schema.field("parcel_id").type == pa.string()
    assert table.column("parcel_id")[0].as_py() == "00042"


def test_overlapping_places_give_the_lowest_place_geoid(data: Path) -> None:
    write_polygons(data)
    wide = ("1200009", "Synthetic City Wide", (-83.0, 29.0, -82.0, 30.0))
    write_places(data, [wide, CITY_B, CITY_A])
    write_polygon_part(data, 13, [("SYN-EDGE", -82.30, 29.65)])  # A, B and wide
    build_store(data)
    assert place_of(data, 13, "SYN-EDGE") == CITY_A[0]
    assert place_of(data, 11, "SYN-11004") == CITY_A[0]
    assert place_of(data, 11, "SYN-11036") == wide[0]


def test_connect_opens_the_store_read_only(sample: Path) -> None:
    con = connect(sample)
    try:
        with pytest.raises(duckdb.Error, match="read-only"):
            con.execute("CREATE TABLE syn (x INTEGER)")
    finally:
        con.close()


def test_data_build_store_command_prints_the_join_report(
    sample: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert main(["data", "build-store"]) == 0
    out = capsys.readouterr().out
    assert str(sample / "b2p.duckdb") in out
    assert "polygons_without_attributes: 2" in out and "joined: 48" in out


def test_data_fetch_builds_the_store_after_success(
    data: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    layers = tmp_path / "layers"
    path = add_layer_folder(layers, layer_manifest("places-census"))
    (path.parent / "fetch.py").write_text(PLACES_FETCH, encoding="utf-8")
    monkeypatch.setenv("B2P_LAYERS_DIR", str(layers))
    assert main(["data", "fetch", "places-census"]) == 0
    assert rows("SELECT place_geoid FROM places", data) == [("1200001",)]
