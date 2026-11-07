"""These tests check the B13 parcel to House and Senate district point join
(b2p.districts) and the point-join-only geo fetch (b2p.geo.build_point_join): one
district per chamber, the lowest GEOID on a shared edge, NULL and counted outside, the
county cross-check and the parcels view columns. Session V07 made them; every district
and parcel is synthetic.
"""

import hashlib
import io
import zipfile
from pathlib import Path

import pyarrow as pa
import pyarrow.parquet as pq
import pyogrio
import pytest
import shapely
from b2p import districts, geo, states
from b2p.datalock import read_lock
from b2p.store import build_store, connect
from synth import local_server
from synth_store import write_polygon_part

REPO = Path(__file__).resolve().parents[2]
PACK = REPO / "states" / "fl.yaml"
NAD83 = "EPSG:4269"
# Synthetic House districts 001 (west) and 002 (east) share the edge lon -82.30; one
# Senate district 001 covers both; synthetic county boxes 12001 and 12003.
HOUSE = [("12001", "001", (-82.50, 29.50, -82.30, 29.80)),
         ("12002", "002", (-82.30, 29.50, -82.10, 29.80))]  # fmt: skip
SENATE = [("12001", "001", (-82.50, 29.50, -82.10, 29.80))]
COUNTIES = [("12001", (-82.50, 29.50, -82.20, 29.80)),
            ("12003", (-82.20, 29.50, -82.10, 29.80))]  # fmt: skip


def _geo_table(rows: list[tuple[str, str, tuple[float, ...]]], code: str) -> pa.Table:
    return pa.table(
        {
            "GEOID": [r[0] for r in rows],
            code: [r[1] for r in rows],
            "NAMELSAD": [f"Synthetic district {r[1]}" for r in rows],
            "geometry": pa.array(
                [shapely.to_wkb(shapely.box(*r[2])) for r in rows], pa.binary()
            ),
        }
    )


def write_geo(data: Path, house: list[tuple[str, str, tuple[float, ...]]]) -> None:
    """Write the three synthetic point join files where b2p.districts reads them."""
    paths = districts.files(data)
    for path in paths.values():
        path.parent.mkdir(parents=True, exist_ok=True)
    pq.write_table(_geo_table(house, "SLDLST"), paths["sldl"])
    pq.write_table(_geo_table(SENATE, "SLDUST"), paths["sldu"])
    county = pa.table(
        {
            "STATEFP": ["12"] * len(COUNTIES),
            "COUNTYFP": [c[0][2:] for c in COUNTIES],
            "GEOID": [c[0] for c in COUNTIES],
            "NAME": ["Synthetic A", "Synthetic B"],
            "geometry": pa.array(
                [shapely.to_wkb(shapely.box(*c[1])) for c in COUNTIES], pa.binary()
            ),
        }
    )
    pq.write_table(county, paths["county"])


# (parcel id, lon, lat): inside 001, inside 002, on the shared edge, outside every
# district, without a point, inside 002 but in county box 12003, a repeated id.
ROWS = [
    ("SYN-W", -82.40, 29.65),
    ("SYN-E", -82.25, 29.65),
    ("SYN-EDGE", -82.30, 29.65),
    ("SYN-SEA", -81.00, 29.65),
    ("SYN-NOPT", None, None),
    ("SYN-OTHERCO", -82.15, 29.65),
    ("SYN-TWICE", -82.40, 29.60),
    ("SYN-TWICE", -82.25, 29.60),
]


@pytest.fixture
def data(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    folder = tmp_path / "data"
    monkeypatch.setenv("B2P_DATA_DIR", str(folder))
    write_polygon_part(folder, 11, ROWS)  # type: ignore[arg-type]
    write_geo(folder, HOUSE)
    return folder


def lookup(data: Path) -> dict[str, tuple[str | None, str | None]]:
    table = pq.read_table(data / districts.LOOKUP / "co_no=11" / "part.parquet")
    assert table.column_names == ["co_no", "parcel_id", "sldl", "sldu"]
    rows = table.to_pylist()
    return {r["parcel_id"]: (r["sldl"], r["sldu"]) for r in rows}


def test_each_parcel_gets_one_district_per_chamber(data: Path) -> None:
    report = districts.build_district_lookup(data)
    got = lookup(data)
    assert len(got) == 7 and report.parcels == 7  # one row per parcel id
    assert got["SYN-W"] == ("001", "001")
    assert got["SYN-E"] == ("002", "001")
    assert got["SYN-TWICE"] == ("001", "001")  # the id's first row, as parcel_place


def test_a_point_on_a_shared_edge_takes_the_lowest_geoid(data: Path) -> None:
    report = districts.build_district_lookup(data)
    assert lookup(data)["SYN-EDGE"] == ("001", "001")
    assert report.ties == {"sldl": 1, "sldu": 0}


def test_the_lowest_geoid_wins_whatever_the_file_order(data: Path) -> None:
    write_geo(data, list(reversed(HOUSE)))
    districts.build_district_lookup(data)
    assert lookup(data)["SYN-EDGE"] == ("001", "001")


def test_points_outside_every_district_or_without_a_point_are_null_and_counted(
    data: Path,
) -> None:
    report = districts.build_district_lookup(data)
    got = lookup(data)
    assert got["SYN-SEA"] == (None, None)
    assert got["SYN-NOPT"] == (None, None)
    assert report.outside == {"sldl": 1, "sldu": 1}
    assert report.no_point == 1


def test_the_county_cross_check_counts_mismatches(data: Path) -> None:
    report = districts.build_district_lookup(data)
    assert report.county_mismatch == 1  # SYN-OTHERCO lies in the 12003 box
    assert report.county_outside == 1  # SYN-SEA lies in no county
    assert lookup(data)["SYN-OTHERCO"] == ("002", "001")  # never moved or dropped


def test_report_counts_districts_and_geo_cells_and_is_saved(data: Path) -> None:
    report = districts.build_district_lookup(data)
    assert report.districts == {"sldl": 2, "sldu": 1}
    # (11, 001, 001), (11, 002, 001), (11, NULL, NULL)
    assert report.cells == 3
    assert districts.last_report(data) == report
    assert any("boundary ties" in line for line in report.lines())


def test_the_store_exposes_districts_in_the_parcels_view(data: Path) -> None:
    build_store(data)
    con = connect(data)
    try:
        rows = con.sql(
            "SELECT parcel_id, sldl, sldu FROM parcels ORDER BY parcel_id, sldl"
        ).fetchall()
        views = {
            r[0] for r in con.sql("SELECT view_name FROM duckdb_views()").fetchall()
        }
    finally:
        con.close()
    assert "parcel_districts" in views
    assert ("SYN-EDGE", "001", "001") in rows and ("SYN-SEA", None, None) in rows
    assert [r for r in rows if r[0] == "SYN-TWICE"] == [("SYN-TWICE", "001", "001")] * 2


def test_without_district_files_the_columns_are_null_and_no_lookup_is_left(
    data: Path,
) -> None:
    build_store(data)
    for path in districts.files(data).values():
        path.unlink()
    build_store(data)
    assert not (data / districts.LOOKUP).exists()
    con = connect(data)
    try:
        assert con.sql("SELECT count(sldl), count(sldu) FROM parcels").fetchall() == [
            (0, 0)
        ]
    finally:
        con.close()


def test_a_missing_district_file_is_refused_by_name(data: Path) -> None:
    districts.files(data)["sldu"].unlink()
    with pytest.raises(ValueError, match="sldu"):
        districts.build_district_lookup(data)


# ---------------------------------------------------------------- point join fetch


def _zip(name: str, rows: list[dict[str, str]], boxes: list[shapely.Geometry]) -> bytes:
    """A zipped synthetic shapefile in NAD83 degrees, one polygon per row."""
    import tempfile

    with tempfile.TemporaryDirectory() as tmp:
        folder = Path(tmp)
        columns = {k: [r[k] for r in rows] for k in rows[0]}
        table = pa.table(
            {**columns, "geometry": pa.array(shapely.to_wkb(boxes), pa.binary())}
        )
        pyogrio.write_arrow(
            table,
            folder / f"{name}.shp",
            geometry_name="geometry",
            geometry_type="Polygon",
            crs=NAD83,
            driver="ESRI Shapefile",
        )
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
            for p in sorted(folder.glob(f"{name}.*")):
                zf.write(p, p.name)
        return buf.getvalue()


def _routes() -> dict[str, bytes]:
    def rows(code: str) -> list[dict[str, str]]:
        return [
            {"STATEFP": "12", code: "001", "GEOID": "12001", "NAMELSAD": "Syn 1",
             "LSAD": "LL", "MTFCC": "G5210"},
            {"STATEFP": "12", code: "002", "GEOID": "12002", "NAMELSAD": "Syn 2",
             "LSAD": "LL", "MTFCC": "G5210"},
            {"STATEFP": "13", code: "001", "GEOID": "13001", "NAMELSAD": "Other",
             "LSAD": "LL", "MTFCC": "G5210"},
        ]  # fmt: skip

    boxes = [shapely.box(*h[2]) for h in HOUSE] + [shapely.box(-84, 31, -83.8, 31.2)]
    return {
        "/tl_2025_12_sldl.zip": _zip("tl_2025_12_sldl", rows("SLDLST"), boxes),
        "/tl_2025_12_sldu.zip": _zip("tl_2025_12_sldu", rows("SLDUST"), boxes),
    }


def test_point_join_fetch_writes_only_the_named_files_with_lock_rows(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    routes = _routes()  # no display or county file is served: none may be asked for
    data = tmp_path / "data"
    with local_server(routes) as base:
        monkeypatch.setenv(geo.BASE_URL_ENV, base)
        report = geo.build_point_join(PACK, ["house", "senate"], data=data)
    lock = read_lock(geo.lock_path())
    assert len(lock.entries) == 2
    for row in lock.entries:
        name = str(row.url).rsplit("/", 1)[1]
        assert row.sha256 == hashlib.sha256(routes[f"/{name}"]).hexdigest()
        assert row.licence_class == "permissive"
        assert row.licence_text == "public domain (US government work)"
        assert (row.rows, row.distinct_ids) == (2, 2)  # Florida rows only
    pack = states.load("fl")
    for key, code in (("house", "SLDLST"), ("senate", "SLDUST")):
        table = pq.read_table(geo.join_path(pack, key, data))
        assert table.column_names == ["GEOID", code, "NAMELSAD", "geometry"]
        assert table.column(code).to_pylist() == ["001", "002"]
    assert [f for f, _, _ in report.files] == [
        "tl_2025_12_sldl.zip",
        "tl_2025_12_sldu.zip",
    ]
    assert not list((data / "tmp").rglob("*.zip"))  # raw zips deleted


def test_point_join_fetch_moves_data_current_to_the_new_lock_generation(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """V07b: the point-join rows are lock-only rows (no layer object), so they are
    written through append_lock_only: a generation for the new lock sha is made and
    data/current swapped to it, so `b2p data verify` still agrees after the fetch."""
    from b2p.datalock import (
        _make_gen,
        _swap_current,
        current_lock_sha,
        pinned,
        verify_lock,
    )

    data = tmp_path / "data"
    data.mkdir()
    old = current_lock_sha(geo.lock_path())
    _make_gen(data, old, {})
    _swap_current(data, old)
    with local_server(_routes()) as base:
        monkeypatch.setenv(geo.BASE_URL_ENV, base)
        geo.build_point_join(PACK, ["house", "senate"], data=data)
    new = current_lock_sha(geo.lock_path())
    assert new != old
    assert pinned(data).lock_sha == new
    assert verify_lock(geo.lock_path(), data) == []


def test_a_failed_point_join_fetch_writes_no_lock_row_and_no_file(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    routes = _routes()
    del routes["/tl_2025_12_sldu.zip"]
    data = tmp_path / "data"
    with local_server(routes) as base:
        monkeypatch.setenv(geo.BASE_URL_ENV, base)
        with pytest.raises(geo.GeoBuildError) as err:
            geo.build_point_join(PACK, ["house", "senate"], data=data, backoff_s=0)
    assert len([a for a in err.value.attempts if "sldu" in a]) == 3
    assert read_lock(geo.lock_path()).entries == []
    assert not geo.join_path(states.load("fl"), "house", data).exists()
    assert not list((data / "tmp").rglob("*.zip"))


def test_an_unknown_point_join_layer_is_refused(tmp_path: Path) -> None:
    with pytest.raises(geo.GeoBuildError, match="not in the pack"):
        geo.build_point_join(PACK, ["roads"], data=tmp_path)
