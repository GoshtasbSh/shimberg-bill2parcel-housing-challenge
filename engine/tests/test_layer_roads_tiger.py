# These tests check the roads-tiger layer: walkable segments only (no S1100, no S1630),
# neighbour segments kept only within 805 m of the county line (FI-10), one row per
# LINEARID and every zip deleted. Session V22 made them; synthetic TIGER-like road
# shapefiles and a synthetic counties-census layer are served and written at run time.
import io
import zipfile
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pyarrow as pa
import pyarrow.parquet as pq
import pyogrio
import pytest
import shapely
from b2p.manifests import classify_licence, load_layer
from b2p.registry import fetch_layer
from synth import REAL_LAYERS, TIGER_PRJ, copy_real_layers, layer_path, local_server
from synth_parcels import box_wkb, write_statewide

# Synthetic counties: 11 (12001) and its east neighbour 12 (12003) share the line
# lon -82.30; county 13 (12005) is far away. At lat 29.6 one 0.001 degree of
# longitude is about 96.9 m.
COUNTIES = [
    ("12001", (-82.50, 29.50, -82.30, 29.70)),
    ("12003", (-82.30, 29.50, -82.10, 29.70)),
    ("12005", (-80.50, 25.00, -80.30, 25.20)),
]
# linearid, name, MTFCC, points. Synthetic codes and names, never real segments.
OWN = [
    ("SYN-1", "Syn Street", "S1400", [(-82.32, 29.60), (-82.30, 29.60)]),
    ("SYN-2", "Syn Expressway", "S1100", [(-82.40, 29.55), (-82.40, 29.65)]),
    ("SYN-3", "Syn Ramp", "S1630", [(-82.41, 29.55), (-82.41, 29.56)]),
    ("SYN-9", "Syn Line Road", "S1400", [(-82.30, 29.62), (-82.30, 29.63)]),
]
NEIGHBOUR = [
    # crosses into county 12 for about 290 m: within 805 m, kept
    ("SYN-4", "Syn Near Road", "S1400", [(-82.300, 29.60), (-82.297, 29.60)]),
    # about 1,450 m to 1,940 m past the line: dropped
    ("SYN-5", "Syn Far Road", "S1400", [(-82.285, 29.60), (-82.280, 29.60)]),
    # within 805 m but a ramp: dropped
    ("SYN-6", "Syn Near Ramp", "S1630", [(-82.299, 29.61), (-82.298, 29.61)]),
    # the same boundary road as county 11's SYN-9: kept once, county 11's row
    ("SYN-9", "Syn Line Road", "S1400", [(-82.30, 29.62), (-82.30, 29.63)]),
]


def roads_zip(folder: Path, fips: str, rows: list[tuple[Any, ...]]) -> bytes:
    """Return a zipped synthetic TIGER/Line roads shapefile of the given rows."""
    lines = [shapely.LineString(r[3]) for r in rows]
    table = pa.table(
        {
            "LINEARID": [r[0] for r in rows],
            "FULLNAME": [r[1] for r in rows],
            "RTTYP": ["M"] * len(rows),
            "MTFCC": [r[2] for r in rows],
            "geometry": pa.array(shapely.to_wkb(lines), pa.binary()),
        }
    )
    folder.mkdir(parents=True, exist_ok=True)
    shp = folder / f"tl_2025_{fips}_roads.shp"
    pyogrio.write_arrow(
        table,
        shp,
        geometry_name="geometry",
        geometry_type="LineString",
        crs="EPSG:4269",
        driver="ESRI Shapefile",
    )
    shp.with_suffix(".prj").write_text(TIGER_PRJ, encoding="utf-8")
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
        for path in sorted(folder.glob(f"tl_2025_{fips}_roads.*")):
            archive.write(path, path.name)
    return buffer.getvalue()


def write_counties(data: Path) -> None:
    write_statewide(
        data,
        "counties-census",
        {
            "county_fips": [c[0] for c in COUNTIES],
            "name": [f"Synthetic County {c[0]}" for c in COUNTIES],
            "geometry": pa.array([box_wkb(*c[1]) for c in COUNTIES], pa.binary()),
        },
    )


@pytest.fixture(autouse=True)
def data(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    folder = tmp_path / "data"
    monkeypatch.setenv("B2P_DATA_DIR", str(folder))
    write_counties(folder)
    return folder


@pytest.fixture
def layers(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    folder = copy_real_layers(tmp_path / "layers")
    monkeypatch.setenv("B2P_LAYERS_DIR", str(folder))
    return folder


@pytest.fixture
def routes(tmp_path: Path) -> dict[str, bytes]:
    return {
        "/ROADS/tl_2025_12001_roads.zip": roads_zip(tmp_path / "z1", "12001", OWN),
        "/ROADS/tl_2025_12003_roads.zip": roads_zip(
            tmp_path / "z3", "12003", NEIGHBOUR
        ),
    }


@pytest.fixture
def server(routes: dict[str, bytes], monkeypatch: pytest.MonkeyPatch) -> Iterator[str]:
    with local_server(routes) as url:
        monkeypatch.setenv("B2P_CENSUS_BASE_URL", url)
        yield url


def fetched(data: Path) -> pa.Table:
    return pq.read_table(layer_path(data, "roads-tiger") / "co_no=11" / "part.parquet")


def test_fetch_keeps_walkable_own_roads_and_near_neighbour_roads_once(
    layers: Path, server: str, data: Path
) -> None:
    fetch_layer("roads-tiger", [11], layers)
    table = fetched(data)
    rows = sorted(
        zip(
            table["linearid"].to_pylist(),
            table["mtfcc"].to_pylist(),
            table["source_fips"].to_pylist(),
            strict=True,
        )
    )
    assert rows == [
        ("SYN-1", "S1400", "12001"),
        ("SYN-4", "S1400", "12003"),
        ("SYN-9", "S1400", "12001"),
    ]
    assert table.schema.field("geometry").type == pa.binary()
    at = table["linearid"].to_pylist().index("SYN-4")
    near = shapely.from_wkb(table["geometry"].to_pylist()[at])
    assert near.equals(shapely.LineString([(-82.300, 29.60), (-82.297, 29.60)]))


def test_fetch_reads_only_the_county_and_its_neighbours_and_deletes_every_zip(
    layers: Path, server: str, data: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    fetch_layer("roads-tiger", [11], layers)  # 12005 has no route: never asked for
    assert not list((data / "tmp").glob("*.zip*"))
    err = capsys.readouterr().err
    assert "file 12001: kept 2; dropped {'S1100': 1, 'S1630': 1}" in err
    assert "file 12003: kept 2; dropped {'S1630': 1}" in err


def test_fetch_records_the_snapshot_and_a_permissive_licence(
    layers: Path, server: str, data: Path
) -> None:
    fetch_layer("roads-tiger", [11], layers)
    manifest = load_layer(layers / "roads-tiger" / "manifest.yaml")
    assert manifest.snapshot is not None and manifest.snapshot.rows == 3
    assert str(manifest.snapshot.date) == "2025-09-23"
    real = load_layer(REAL_LAYERS / "roads-tiger" / "manifest.yaml")
    assert classify_licence(real.license) == "permissive"


def test_fetch_without_counties_census_is_refused_and_keeps_nothing(
    layers: Path, server: str, data: Path
) -> None:
    (data / "counties-census" / "counties-census.parquet").unlink()
    with pytest.raises(ValueError, match="needs counties-census"):
        fetch_layer("roads-tiger", [11], layers)
    assert not (data / "roads-tiger").exists()


def test_a_missing_neighbour_file_fails_the_fetch(
    layers: Path, server: str, routes: dict[str, bytes]
) -> None:
    del routes["/ROADS/tl_2025_12003_roads.zip"]
    with pytest.raises(Exception, match="404|tl_2025_12003"):
        fetch_layer("roads-tiger", [11], layers)


# Statewide run fix of 2026-12-19: on the statewide server a fetch without a county
# list reads every county of the state pack, not Alachua alone.
def test_on_the_statewide_server_no_county_list_means_every_county(
    layers: Path, server: str, data: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from b2p import fetch_scope

    asked: list[object] = []

    def every(layer: str, counties: list[int] | None) -> list[int]:
        asked.append((layer, counties))
        return [11]

    monkeypatch.setenv("B2P_STATEWIDE", "1")
    monkeypatch.setattr(fetch_scope, "fetch_counties", every)
    fetch_layer("roads-tiger", None, layers)
    assert asked == [("roads-tiger", None)]
    assert fetched(data).num_rows == 3


# 2026-12-20: the Census site answers the Levy County 2025 file with an HTML
# "Request Rejected" page; that county's 2024 file is used and named.
def test_a_2025_file_that_cannot_be_read_is_taken_from_the_2024_edition(
    layers: Path, server: str, data: Path, routes: dict[str, bytes],
    capsys: pytest.CaptureFixture[str],
) -> None:  # fmt: skip
    fetch_layer("roads-tiger", [11], layers)
    served = fetched(data)
    good = routes["/ROADS/tl_2025_12003_roads.zip"]
    routes["/ROADS/tl_2025_12003_roads.zip"] = (
        b"<html><head><title>Request Rejected</title></head></html>"
    )
    routes["/TIGER2024/ROADS/tl_2024_12003_roads.zip"] = good.replace(
        b"tl_2025_12003", b"tl_2024_12003"
    )
    fetch_layer("roads-tiger", [11], layers)
    assert fetched(data).equals(served)
    err = capsys.readouterr().err
    assert "file 12003: TIGER/Line 2024 edition used" in err
    assert "file 12001: TIGER/Line 2024" not in err
    assert not list((data / "tmp").glob("*.zip*"))


def test_when_both_editions_fail_the_2025_error_is_raised(
    layers: Path, server: str, routes: dict[str, bytes]
) -> None:
    routes["/ROADS/tl_2025_12003_roads.zip"] = b"<html>Request Rejected</html>"
    with pytest.raises(Exception, match="tl_2025_12003"):
        fetch_layer("roads-tiger", [11], layers)
