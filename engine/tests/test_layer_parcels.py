# These tests check the FGIO parcel polygons layer read from a File Geodatabase.
# Session 02 made them; synth.py writes a small synthetic geodatabase at test time.
import datetime as dt
import json
import os
from pathlib import Path

import pyarrow as pa
import pyarrow.parquet as pq
import pyproj
import pytest
import shapely
from b2p.cli import main
from b2p.download import ManualStepsNeeded
from b2p.manifests import Snapshot, load_layer
from b2p.registry import fetch_function, fetch_layer
from synth import REAL_LAYERS, SYN_PARCELS, copy_real_layers, parcels_gdb

FGIO_URL = (
    "https://geodata.floridagio.gov/datasets/FGIO::florida-statewide-parcels/about"
)
COLUMNS = {
    "co_no": pa.int16(),
    "parcel_id": pa.string(),
    "lot_area_m2": pa.float64(),
    "lon": pa.float64(),
    "lat": pa.float64(),
    "polygon_rows": pa.int32(),
    "geometry": pa.binary(),
}
WEST = shapely.box(566_000, 640_000, 566_020, 640_030)
EAST = shapely.box(566_100, 640_000, 566_120, 640_030)
OVERLAP = shapely.box(566_010, 640_000, 566_030, 640_030)  # half on WEST
# Pieces of one parcel: two apart, and two stacked copies plus an overlapping piece.
PIECES = [(11, "SYN-PAIR", WEST), (11, "SYN-PAIR", EAST)]
PIECES += [(11, "SYN-STACK", WEST), (11, "SYN-STACK", WEST), (11, "SYN-STACK", OVERLAP)]


@pytest.fixture(autouse=True)
def data(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    folder = tmp_path / "data"
    monkeypatch.setenv("B2P_DATA_DIR", str(folder))
    monkeypatch.delenv("B2P_FGIO_GDB", raising=False)
    monkeypatch.delenv("B2P_FGIO_LAYER", raising=False)
    return folder


@pytest.fixture
def gdb(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    path = parcels_gdb(tmp_path / "Parcels.gdb")
    monkeypatch.setenv("B2P_FGIO_GDB", str(path))
    return path


@pytest.fixture
def pieces_gdb(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    path = parcels_gdb(tmp_path / "Pieces.gdb", SYN_PARCELS + PIECES)
    return use_gdb(monkeypatch, path)


def use_gdb(monkeypatch: pytest.MonkeyPatch, path: Path) -> Path:
    monkeypatch.setenv("B2P_FGIO_GDB", str(path))
    return path


def run(tmp_path: Path, counties: list[int] | None) -> tuple[Path, Snapshot]:
    """Run the real parcels fetch.py into a fresh folder; return it and the snapshot."""
    out = tmp_path / "out"
    out.mkdir()
    return out, fetch_function("parcels-fgio", REAL_LAYERS)(out, counties)


def part(out: Path, co_no: int) -> pa.Table:
    return pq.ParquetFile(out / f"co_no={co_no:02d}" / "part.parquet").read()


def by_id(table: pa.Table) -> dict[str, dict[str, object]]:
    return {row["parcel_id"]: row for row in table.to_pylist()}


def test_parcels_fetch_writes_one_partition_per_requested_county(
    gdb: Path, tmp_path: Path
) -> None:
    out, snap = run(tmp_path, [12])
    assert sorted(p.name for p in out.iterdir()) == ["co_no=12"]
    assert part(out, 12).num_rows == 20
    assert set(part(out, 12)["co_no"].to_pylist()) == {12}
    assert snap.rows == 20


def test_parcels_fetch_writes_the_documented_columns_and_types(
    gdb: Path, tmp_path: Path
) -> None:
    out, snap = run(tmp_path, [11, 12])
    for co_no, rows in ((11, 30), (12, 20)):
        table = part(out, co_no)
        assert dict(zip(table.column_names, table.schema.types, strict=True)) == COLUMNS
        assert table.num_rows == rows
    assert snap.rows == 50


def test_parcels_fetch_computes_lot_area_in_square_metres(
    gdb: Path, tmp_path: Path
) -> None:
    out, _ = run(tmp_path, [11])
    rows = by_id(part(out, 11))
    assert rows["SYN-11003"]["lot_area_m2"] == pytest.approx(23 * 30)
    assert rows["SYN-U"]["lot_area_m2"] == pytest.approx(30 * 30 - 10 * 20)


def test_parcels_fetch_converts_lot_area_from_a_feet_projection_to_square_metres(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    square = shapely.box(2_600_000, 250_000, 2_600_100, 250_100)
    use_gdb(
        monkeypatch,
        parcels_gdb(tmp_path / "Feet.gdb", [(11, "SYN-FT", square)], crs="EPSG:2238"),
    )
    out, _ = run(tmp_path, [11])
    foot = pyproj.CRS("EPSG:2238").axis_info[0].unit_conversion_factor
    assert part(out, 11)["lot_area_m2"][0].as_py() == pytest.approx((100 * foot) ** 2)


def test_parcels_fetch_puts_centroid_inside_the_parcel_in_lon_lat(
    gdb: Path, tmp_path: Path
) -> None:
    out, _ = run(tmp_path, [11, 12])
    back = pyproj.Transformer.from_crs("EPSG:4269", "EPSG:6439", always_xy=True)
    for co_no in (11, 12):
        for row in part(out, co_no).to_pylist():
            assert -88 < row["lon"] < -79 and 24 < row["lat"] < 32
            point = shapely.Point(back.transform(row["lon"], row["lat"]))
            assert shapely.from_wkb(row["geometry"]).contains(point), row["parcel_id"]


def test_parcels_fetch_merges_rows_that_share_a_parcel_id_into_one_parcel(
    pieces_gdb: Path, tmp_path: Path
) -> None:
    out, snap = run(tmp_path, [11])
    ids = part(out, 11)["parcel_id"].to_pylist()
    assert len(ids) == len(set(ids)) == snap.rows == 32
    row = by_id(part(out, 11))["SYN-PAIR"]
    merged = shapely.from_wkb(row["geometry"])
    assert merged.equals(shapely.union(WEST, EAST))
    back = pyproj.Transformer.from_crs("EPSG:4269", "EPSG:6439", always_xy=True)
    assert merged.contains(shapely.Point(back.transform(row["lon"], row["lat"])))


def test_merged_parcel_area_is_the_area_of_the_union_not_the_sum_of_copies(
    pieces_gdb: Path, tmp_path: Path
) -> None:
    out, _ = run(tmp_path, [11])
    rows = by_id(part(out, 11))
    assert rows["SYN-STACK"]["lot_area_m2"] == pytest.approx(30 * 30)
    assert rows["SYN-PAIR"]["lot_area_m2"] == pytest.approx(2 * 20 * 30)


def test_merged_parcel_records_how_many_rows_were_merged(
    pieces_gdb: Path, tmp_path: Path
) -> None:
    out, _ = run(tmp_path, [11])
    rows = by_id(part(out, 11))
    counts = {pid: rows[pid]["polygon_rows"] for pid in ("SYN-STACK", "SYN-PAIR")}
    assert counts == {"SYN-STACK": 3, "SYN-PAIR": 2}
    assert rows["SYN-11003"]["polygon_rows"] == 1


def test_parcels_fetch_keeps_parcel_ids_as_strings_with_leading_zeros(
    gdb: Path, tmp_path: Path
) -> None:
    out, _ = run(tmp_path, [11])
    table = part(out, 11)
    assert table.schema.field("parcel_id").type == pa.string()
    assert table["parcel_id"].to_pylist()[:3] == ["00042", "0000000001", "12E3"]


@pytest.mark.filterwarnings("ignore:Field PARCEL_ID")
def test_parcels_fetch_refuses_a_numeric_parcel_id_field(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    box = shapely.box(560_000, 640_000, 560_020, 640_030)
    use_gdb(monkeypatch, parcels_gdb(tmp_path / "Num.gdb", [(11, 42, box)]))
    with pytest.raises(ValueError, match="PARCEL_ID"):
        run(tmp_path, [11])


def test_parcels_fetch_drops_z_and_keeps_native_coordinates(
    gdb: Path, tmp_path: Path
) -> None:
    out, _ = run(tmp_path, [11])
    shapes = shapely.from_wkb(part(out, 11)["geometry"].to_pylist())
    assert not shapely.has_z(shapes).any()
    assert set(shapely.get_type_id(shapes).tolist()) == {6}  # MultiPolygon
    first = by_id(part(out, 11))["SYN-11003"]["geometry"]
    assert shapely.from_wkb(first).bounds == (560_300, 640_000, 560_323, 640_030)


def test_parcels_fetch_records_the_native_crs_in_geoparquet_metadata(
    gdb: Path, tmp_path: Path
) -> None:
    out, _ = run(tmp_path, [11])
    meta = pq.read_schema(out / "co_no=11" / "part.parquet").metadata
    geo = json.loads(meta[b"geo"])
    column = geo["columns"]["geometry"]
    assert (geo["primary_column"], column["encoding"]) == ("geometry", "WKB")
    assert column["crs"]["id"] == {"authority": "EPSG", "code": 6439}


def test_parcels_fetch_keeps_a_parcel_without_geometry_with_empty_area_and_centroid(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    parcels = [*SYN_PARCELS, (12, "SYN-NOSHAPE", None)]
    use_gdb(monkeypatch, parcels_gdb(tmp_path / "Null.gdb", parcels))
    out, _ = run(tmp_path, [12])
    row = by_id(part(out, 12))["SYN-NOSHAPE"]
    assert part(out, 12).num_rows == 21
    assert [row[k] for k in ("lot_area_m2", "lon", "lat", "geometry")] == [None] * 4


def test_parcels_fetch_skips_a_county_without_parcels_and_says_so(
    gdb: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    out, _ = run(tmp_path, [11, 13])
    assert sorted(p.name for p in out.iterdir()) == ["co_no=11"]
    assert "no parcels for CO_NO 13" in capsys.readouterr().err


def test_parcels_fetch_refuses_a_geographic_crs(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    degrees = shapely.box(-82.3, 29.6, -82.2, 29.7)
    path = parcels_gdb(tmp_path / "Deg.gdb", [(11, "SYN-1", degrees)], crs="EPSG:4269")
    use_gdb(monkeypatch, path)
    with pytest.raises(ValueError, match="geographic"):
        run(tmp_path, [11])


def test_parcels_fetch_reads_the_layer_named_by_b2p_fgio_layer(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    use_gdb(monkeypatch, parcels_gdb(tmp_path / "Other.gdb", layer="SYN_PARCELS"))
    monkeypatch.setenv("B2P_FGIO_LAYER", "SYN_PARCELS")
    out, _ = run(tmp_path, [11])
    assert part(out, 11).num_rows == 30


def test_parcels_fetch_names_the_layers_it_found_when_the_layer_is_missing(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    use_gdb(monkeypatch, parcels_gdb(tmp_path / "Other.gdb", layer="SYN_PARCELS"))
    with pytest.raises(ValueError, match="CADASTRAL_DOR.*SYN_PARCELS"):
        run(tmp_path, [11])


def test_parcels_fetch_without_gdb_variable_goes_to_the_rest_layer(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """V25 row 18 (A1-4): without B2P_FGIO_GDB the fetch reads the REST layer, never a
    manual step. Here the REST host refuses (a closed loopback port, so no test
    reaches the network): the fetch fails with that reason and nothing changes."""
    from b2p import arcgis_pbf

    layers = copy_real_layers(tmp_path / "layers")
    monkeypatch.setenv("B2P_LAYERS_DIR", str(layers))
    monkeypatch.setenv("B2P_DATA_DIR", str(tmp_path / "data"))
    monkeypatch.setenv("B2P_FGIO_REST_URL", "http://127.0.0.1:9/rest")
    monkeypatch.setattr(arcgis_pbf, "_backoff", lambda ctx, attempt: 0.0)
    manifest = layers / "parcels-fgio" / "manifest.yaml"
    before = manifest.read_text(encoding="utf-8")
    assert main(["data", "fetch", "parcels-fgio", "--counties", "11"]) != 0
    err = capsys.readouterr().err
    assert "fetching parcels-fgio-rest for CO_NO [11]" in err
    assert "Connection refused" in err and "B2P_FGIO_GDB is not set" not in err
    assert manifest.read_text(encoding="utf-8") == before


def test_parcels_fetch_with_a_gdb_path_that_does_not_exist_asks_for_manual_steps(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    use_gdb(monkeypatch, tmp_path / "Nowhere.gdb")
    with pytest.raises(ManualStepsNeeded, match="Nowhere.gdb"):
        run(tmp_path, [11])


def test_fetch_layer_records_parcels_as_partial_dated_by_the_gdb_folder(
    gdb: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    layers = copy_real_layers(tmp_path / "layers")
    stamp = dt.datetime(2025, 7, 1, 12).timestamp()
    os.utime(gdb, (stamp, stamp))
    manifest = fetch_layer("parcels-fgio", [11, 12], layers).manifest
    assert manifest is not None and manifest.snapshot is not None
    assert (manifest.status, manifest.coverage) == (
        "partial",
        "2 of 67 counties (11, 12)",
    )
    assert (manifest.snapshot.rows, manifest.snapshot.date) == (50, dt.date(2025, 7, 1))


def test_parcels_manifest_states_projection_and_area_unit() -> None:
    manifest = load_layer(REAL_LAYERS / "parcels-fgio" / "manifest.yaml")
    limits = " ".join(manifest.known_limits)
    assert "EPSG:6439" in limits and "square metres" in limits
    assert "EPSG:4269" in limits
    assert manifest.fields == list(COLUMNS)
