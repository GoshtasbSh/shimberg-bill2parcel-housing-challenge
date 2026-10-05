# These tests check the Census county and place layers and the b2p data fetch command.
# Session 02 made them; synthetic zipped shapefiles are served from 127.0.0.1.
import datetime as dt
import zipfile
from collections.abc import Iterator
from pathlib import Path

import pyarrow.parquet as pq
import pytest
import shapely
from b2p.cli import main
from b2p.download import DownloadError, check_zip
from b2p.manifests import load_layer
from b2p.registry import fetch_function, fetch_layer, scan
from synth import (
    SYN_COUNTIES,
    SYN_PLACES,
    add_layer_folder,
    copy_real_layers,
    counties_zip,
    layer_manifest,
    local_server,
    places_zip,
)

COUNTY = "/COUNTY/tl_2025_us_county.zip"
PLACE = "/PLACE/tl_2025_12_place.zip"
MANUAL_FETCH = """
from b2p.download import ManualStepsNeeded

def fetch(out_dir, counties=None):
    raise ManualStepsNeeded("Download the synthetic file by hand, then run the fetch.")
"""
COUNTY_FETCH = """
import datetime as dt
import pyarrow as pa
import pyarrow.parquet as pq
from b2p.download import snapshot_of

def fetch(out_dir, counties=None):
    for n in counties or range(11, 78):
        part = out_dir / f"co_no={n:02d}" / "part.parquet"
        part.parent.mkdir()
        pq.write_table(pa.table({"parcel_id": [f"SYN-{n:04d}"]}), part)
    return snapshot_of(out_dir, dt.date(2026, 1, 2))
"""

TWO_IDS = '["SYN-0001", "SYN-0002"]'
STATEWIDE_FETCH = f"""
import datetime as dt
import pyarrow as pa
import pyarrow.parquet as pq
from b2p.download import snapshot_of

def fetch(out_dir, counties=None):
    ids = pa.array({TWO_IDS}, pa.string())
    pq.write_table(pa.table({{"parcel_id": ids}}), out_dir / "syn-state.parquet")
    return snapshot_of(out_dir, dt.date(2026, 1, 2))
"""


@pytest.fixture(autouse=True)
def data(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    folder = tmp_path / "data"
    monkeypatch.setenv("B2P_DATA_DIR", str(folder))
    return folder


@pytest.fixture
def layers(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """Copy the real layers; only the Census fetchers run, all against 127.0.0.1.

    Session 03 made it drop every other fetch.py, so new layers never reach the network.
    """
    folder = copy_real_layers(tmp_path / "layers")
    for script in folder.glob("*/fetch.py"):  # every other layer calls a real source
        if script.parent.name not in {"counties-census", "places-census"}:
            script.unlink()
    monkeypatch.setenv("B2P_LAYERS_DIR", str(folder))
    return folder


@pytest.fixture
def routes(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> Iterator[dict[str, bytes]]:
    files = {
        COUNTY: counties_zip(tmp_path / "shp-county"),
        PLACE: places_zip(tmp_path / "shp-place"),
    }
    with local_server(files) as base:
        monkeypatch.setenv("B2P_CENSUS_BASE_URL", base)
        yield files


def test_boundary_tests_keep_only_the_census_fetchers_so_no_real_source_is_called(
    layers: Path,
) -> None:
    kept = {p.parent.name for p in layers.glob("*/fetch.py")}
    assert kept == {"counties-census", "places-census"}


def synthetic_layer(layers: Path, layer_id: str, script: str) -> Path:
    path = add_layer_folder(layers, layer_manifest(layer_id))
    (path.parent / "fetch.py").write_text(script, encoding="utf-8")
    return path


def saved(data: Path, layers: Path, layer_id: str) -> tuple[bytes, str]:
    """Return the bytes of a statewide layer's Parquet file and its manifest text."""
    parquet = data / layer_id / f"{layer_id}.parquet"
    manifest = layers / layer_id / "manifest.yaml"
    return parquet.read_bytes(), manifest.read_text(encoding="utf-8")


def test_counties_fetch_writes_florida_counties_only(
    routes: dict[str, bytes], layers: Path, tmp_path: Path
) -> None:
    out = tmp_path / "out"
    out.mkdir()
    snap = fetch_function("counties-census", layers)(out)
    table = pq.read_table(out / "counties-census.parquet")
    assert table.column_names == ["county_fips", "name", "geometry"]
    fips = table["county_fips"].to_pylist()
    assert fips[:3] == ["12001", "12003", "12005"]
    assert (len(fips), fips == sorted(fips)) == (67, True)
    assert {f[:2] for f in fips} == {"12"}
    assert "Synthetic County Outside" not in table["name"].to_pylist()
    assert table["name"].to_pylist()[0] == "Synthetic County A"
    assert shapely.from_wkb(table["geometry"][0].as_py()).geom_type == "Polygon"
    assert snap.rows == 67


def test_places_fetch_keeps_incorporated_places_and_drops_cdps(
    routes: dict[str, bytes], layers: Path, tmp_path: Path
) -> None:
    out = tmp_path / "out"
    out.mkdir()
    fetch_function("places-census", layers)(out)
    table = pq.read_table(out / "places-census.parquet")
    assert table.column_names == ["place_geoid", "name", "geometry"]
    assert table["place_geoid"].to_pylist() == ["1200001", "1200002"]
    assert table["name"].to_pylist() == ["Synthetic City A", "Synthetic City B balance"]


def test_fetch_layer_sets_connected_and_writes_snapshot_into_manifest(
    routes: dict[str, bytes], layers: Path
) -> None:
    path = layers / "counties-census" / "manifest.yaml"
    header = path.read_text(encoding="utf-8").splitlines()[:2]
    state = fetch_layer("counties-census", layers=layers)
    saved = load_layer(path)
    assert (state.status, saved.status, saved.coverage) == (
        "connected",
        "connected",
        "statewide",
    )
    assert saved.snapshot is not None
    assert (saved.snapshot.date, saved.snapshot.rows) == (dt.date(2025, 9, 23), 67)
    assert path.read_text(encoding="utf-8").splitlines()[:2] == header


def test_fetch_layer_keeps_old_data_when_fetch_fails(
    routes: dict[str, bytes], layers: Path, data: Path
) -> None:
    fetch_layer("counties-census", layers=layers)
    parquet = data / "counties-census" / "counties-census.parquet"
    manifest = layers / "counties-census" / "manifest.yaml"
    before = (parquet.read_bytes(), manifest.read_text(encoding="utf-8"))
    routes[COUNTY] = b"this is not a zip file"
    with pytest.raises(DownloadError):
        fetch_layer("counties-census", layers=layers)
    assert (parquet.read_bytes(), manifest.read_text(encoding="utf-8")) == before
    assert [p.name for p in (data / "tmp").iterdir() if p.is_dir()] == []


def test_fetch_deletes_the_downloaded_zip_after_conversion(
    routes: dict[str, bytes], layers: Path, data: Path
) -> None:
    fetch_layer("places-census", layers=layers)
    assert (data / "places-census" / "places-census.parquet").is_file()
    assert [p.name for p in data.rglob("*.zip*")] == []


def test_cli_data_fetch_all_continues_after_one_layer_fails(
    routes: dict[str, bytes],
    layers: Path,
    data: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    del routes[COUNTY]
    assert main(["data", "fetch", "--all"]) == 1
    states = {s.id: s.status for s in scan(layers)}
    assert (states["counties-census"], states["places-census"]) == (
        "stale",
        "connected",
    )
    assert "counties-census" in capsys.readouterr().err


def test_cli_data_fetch_exits_two_and_keeps_manifest_when_manual_steps_are_needed(
    layers: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    path = synthetic_layer(layers, "syn-manual", MANUAL_FETCH)
    before = path.read_text(encoding="utf-8")
    assert main(["data", "fetch", "syn-manual"]) == 2
    assert "Download the synthetic file by hand" in capsys.readouterr().err
    assert path.read_text(encoding="utf-8") == before


def test_fetch_layer_for_some_counties_keeps_the_other_county_partitions(
    layers: Path, data: Path
) -> None:
    synthetic_layer(layers, "syn-county", COUNTY_FETCH)
    fetch_layer("syn-county", [11, 12], layers=layers)
    state = fetch_layer("syn-county", [11], layers=layers)
    assert state.manifest is not None and state.manifest.snapshot is not None
    assert (state.status, state.manifest.coverage) == (
        "partial",
        "2 of 67 counties (11, 12)",
    )
    assert state.manifest.snapshot.rows == 2
    assert (data / "syn-county" / "co_no=12" / "part.parquet").is_file()


def test_fetch_layer_marks_a_county_layer_connected_when_all_67_are_present(
    layers: Path,
) -> None:
    synthetic_layer(layers, "syn-county", COUNTY_FETCH)
    state = fetch_layer("syn-county", layers=layers)
    assert state.manifest is not None
    assert (state.status, state.manifest.coverage) == ("connected", "67 of 67 counties")


def test_fetch_layer_refuses_a_layer_without_a_fetch_script(layers: Path) -> None:
    add_layer_folder(layers, layer_manifest("syn-no-script"))
    with pytest.raises(ValueError, match="fetch.py"):
        fetch_layer("syn-no-script", layers=layers)


def test_fetch_layer_refuses_a_proposed_layer(layers: Path) -> None:
    with pytest.raises(ValueError, match="proposed"):
        fetch_layer("property-insurance", layers=layers)


def test_fetch_layer_refuses_an_id_that_escapes_the_layers_folder(layers: Path) -> None:
    for hostile in ("../x", "/etc/x", "x/../../y"):
        with pytest.raises(ValueError):
            fetch_layer(hostile, layers=layers)


def test_check_zip_refuses_a_member_name_that_leaves_the_folder(tmp_path: Path) -> None:
    path = tmp_path / "escape.zip"
    with zipfile.ZipFile(path, "w") as archive:
        archive.writestr("../escape.shp", b"synthetic")
    with pytest.raises(DownloadError, match="unsafe member"):
        check_zip(path, 1000)


def test_check_zip_refuses_a_member_name_with_a_windows_drive(tmp_path: Path) -> None:
    path = tmp_path / "drive.zip"
    with zipfile.ZipFile(path, "w") as archive:
        archive.writestr("C:\\evil.txt", b"synthetic")
    with pytest.raises(DownloadError, match="unsafe member"):
        check_zip(path, 1000)


def test_check_zip_refuses_an_archive_that_unpacks_over_the_limit(
    tmp_path: Path,
) -> None:
    path = tmp_path / "big.zip"
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as archive:
        archive.writestr("big.shp", bytes(10_000))
    with pytest.raises(DownloadError, match="unpacks to"):
        check_zip(path, 1000)


def test_counties_fetch_refuses_a_file_without_florida_rows_and_keeps_old_data(
    routes: dict[str, bytes], layers: Path, data: Path, tmp_path: Path
) -> None:
    fetch_layer("counties-census", layers=layers)
    before = saved(data, layers, "counties-census")
    outside = [c for c in SYN_COUNTIES if c[0] != "12"]
    routes[COUNTY] = counties_zip(tmp_path / "shp-outside", outside)
    with pytest.raises(ValueError, match="no STATEFP 12 rows"):
        fetch_layer("counties-census", layers=layers)
    assert saved(data, layers, "counties-census") == before


def test_counties_fetch_refuses_a_file_without_all_67_florida_counties(
    routes: dict[str, bytes], layers: Path, tmp_path: Path
) -> None:
    routes[COUNTY] = counties_zip(tmp_path / "shp-short", SYN_COUNTIES[:5])
    out = tmp_path / "out"
    out.mkdir()
    with pytest.raises(ValueError, match="expected 67 Florida counties, found 3"):
        fetch_function("counties-census", layers)(out)
    assert list(out.iterdir()) == []


def test_places_fetch_refuses_a_file_without_incorporated_places_and_keeps_old_data(
    routes: dict[str, bytes], layers: Path, data: Path, tmp_path: Path
) -> None:
    fetch_layer("places-census", layers=layers)
    before = saved(data, layers, "places-census")
    cdps = [p for p in SYN_PLACES if p[2].startswith("U")]
    routes[PLACE] = places_zip(tmp_path / "shp-cdp", cdps)
    with pytest.raises(ValueError, match="no incorporated places"):
        fetch_layer("places-census", layers=layers)
    assert saved(data, layers, "places-census") == before


def test_fetch_layer_keeps_old_data_when_the_fetch_writes_an_empty_parquet_file(
    layers: Path, data: Path
) -> None:
    script = synthetic_layer(layers, "syn-state", STATEWIDE_FETCH).with_name("fetch.py")
    fetch_layer("syn-state", layers=layers)
    before = saved(data, layers, "syn-state")
    script.write_text(STATEWIDE_FETCH.replace(TWO_IDS, "[]"), encoding="utf-8")
    with pytest.raises(ValueError, match="empty Parquet file syn-state.parquet"):
        fetch_layer("syn-state", layers=layers)
    assert saved(data, layers, "syn-state") == before
