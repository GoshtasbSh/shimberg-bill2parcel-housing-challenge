# These tests check the permits-bps layer, Census building permits by county and year.
# Session 03 made them; synthetic annual county files shaped like co{YYYY}a.txt are
# built at test time and served from 127.0.0.1, so no data file is committed.
from collections.abc import Callable, Iterator
from pathlib import Path

import pyarrow as pa
import pyarrow.parquet as pq
import pytest
from b2p.download import DownloadError
from b2p.manifests import load_layer
from b2p.registry import fetch_function, fetch_layer, scan
from synth import copy_real_layers, layer_path, local_server

LAYER = "permits-bps"
YEARS = range(2015, 2026)
# The two header rows of the real files, as read from co2024a.txt on 2026-10-04.
HEAD_1 = (
    "Survey,FIPS,FIPS,Region,Division,County,,1-unit,,,2-units,,,3-4 units,,,"
    "5+ units,,,1-unit rep,,,2-units rep,,,3-4 units rep,,, 5+units rep"
)
HEAD_2 = "Date,State,County,Code,Code,Name," + ",".join(["Bldgs,Units,Value"] * 8)
# Synthetic Florida county codes: the 67 odd numbers 001 to 133.
FL_CODES = [f"{n:03d}" for n in range(1, 134, 2)]
# Synthetic counts for county 001 in 2015: imputed then reported, per structure.
SYN_001 = [
    "580,580,105946756,5,10,1289285,0,0,0,33,581,36472519",
    "452,452,80073693,5,10,1289285,0,0,0,11,297,19073120",
]


def county_row(year: int, state: str, code: str, counts: str = "") -> str:
    """Return one comma-delimited county row shaped like the real annual file."""
    name = f"Synthetic County {code}".ljust(30)
    body = counts or ",".join(["1,2,300"] * 8)
    return f"{year},{state},{code},3,5,{name},{body}"


def annual_file(year: int, rows: list[str] | None = None, crlf: bool = False) -> bytes:
    """Return a synthetic annual county file with 67 Florida rows and one other row."""
    if rows is None:
        rows = [county_row(year, "01", "001")]
        for code in FL_CODES:
            counts = ",".join(SYN_001) if code == "001" else ""
            rows.append(county_row(year, "12", code, counts))
    text = "\n".join([HEAD_1, HEAD_2, " ", *rows]) + "\n"
    return (text.replace("\n", "\r\n") if crlf else text).encode("ascii")


def path_of(year: int) -> str:
    return f"/co{year}a.txt"


@pytest.fixture(autouse=True)
def data(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    folder = tmp_path / "data"
    monkeypatch.setenv("B2P_DATA_DIR", str(folder))
    return folder


@pytest.fixture
def layers(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    folder = copy_real_layers(tmp_path / "layers")
    monkeypatch.setenv("B2P_LAYERS_DIR", str(folder))
    return folder


@pytest.fixture
def routes(monkeypatch: pytest.MonkeyPatch) -> Iterator[dict[str, bytes]]:
    files = {path_of(y): annual_file(y, crlf=y < 2017) for y in YEARS}
    with local_server(files) as base:
        monkeypatch.setenv("B2P_PERMITS_BPS_BASE_URL", base)
        yield files


@pytest.fixture
def run(layers: Path, tmp_path: Path) -> Callable[[], pa.Table]:
    """Return a function that runs the fetch into a new folder and reads the output."""

    def go() -> pa.Table:
        out = tmp_path / "out"
        out.mkdir(exist_ok=True)
        fetch_function(LAYER, layers)(out, [11])
        return pq.read_table(out / f"{LAYER}.parquet")

    return go


def test_fetch_writes_one_row_per_year_county_and_structure(
    routes: dict[str, bytes], run: Callable[[], pa.Table]
) -> None:
    table = run()
    assert table.column_names == [
        "year",
        "county_fips",
        "county_name",
        "structure",
        "bldgs",
        "units",
        "bldgs_reported",
        "units_reported",
        "period",
    ]
    assert table.num_rows == 11 * 67 * 4


def test_every_row_says_it_comes_from_an_annual_file(
    routes: dict[str, bytes], run: Callable[[], pa.Table]
) -> None:
    # V20-vac: the demand ceiling's floor counts only complete years (b2p.ceiling)
    assert set(run()["period"].to_pylist()) == {"annual"}


def test_fetch_keeps_florida_rows_only(
    routes: dict[str, bytes], run: Callable[[], pa.Table]
) -> None:
    fips = set(run()["county_fips"].to_pylist())
    assert fips == {"12" + code for code in FL_CODES}


def test_fetch_reads_imputed_and_reported_units_for_each_structure(
    routes: dict[str, bytes], run: Callable[[], pa.Table]
) -> None:
    rows = [
        r
        for r in run().to_pylist()
        if r["year"] == 2015 and r["county_fips"] == "12001"
    ]
    got = [(r["structure"], r["bldgs"], r["units"], r["units_reported"]) for r in rows]
    assert got == [
        ("1-unit", 580, 580, 452),
        ("2-units", 5, 10, 10),
        ("3-4 units", 0, 0, 0),
        ("5+ units", 33, 581, 297),
    ]


def test_fetch_strips_the_padding_from_county_names(
    routes: dict[str, bytes], run: Callable[[], pa.Table]
) -> None:
    assert run()["county_name"][0].as_py() == "Synthetic County 001"


def test_fetch_reads_files_with_windows_line_endings(
    routes: dict[str, bytes], run: Callable[[], pa.Table]
) -> None:
    assert b"\r\n" in routes[path_of(2015)]
    years = run()["year"].to_pylist()
    assert (years.count(2015), years.count(2025)) == (67 * 4, 67 * 4)


def test_fetch_refuses_an_html_page_served_with_status_200(
    routes: dict[str, bytes], run: Callable[[], pa.Table]
) -> None:
    routes[path_of(2020)] = b"<!DOCTYPE html><html><body>Error</body></html>"
    with pytest.raises(ValueError, match="co2020a.txt.*header"):
        run()


def test_fetch_refuses_a_file_with_an_extra_header_row(
    routes: dict[str, bytes], run: Callable[[], pa.Table]
) -> None:
    good = routes[path_of(2018)].decode("ascii")
    routes[path_of(2018)] = ("Building Permits Survey\n" + good).encode("ascii")
    with pytest.raises(ValueError, match="header"):
        run()


def test_fetch_refuses_a_florida_row_with_a_non_numeric_count(
    routes: dict[str, bytes], run: Callable[[], pa.Table]
) -> None:
    rows = [county_row(2019, "12", code) for code in FL_CODES]
    rows[5] = rows[5].removesuffix("1,2,300") + "1,(D),300"
    routes[path_of(2019)] = annual_file(2019, rows)
    with pytest.raises(ValueError, match="co2019a.txt.*not a whole number"):
        run()


def test_fetch_refuses_a_year_missing_a_florida_county(
    routes: dict[str, bytes], run: Callable[[], pa.Table]
) -> None:
    rows = [county_row(2021, "12", code) for code in FL_CODES[:-1]]
    routes[path_of(2021)] = annual_file(2021, rows)
    with pytest.raises(ValueError, match="co2021a.txt.*66 Florida counties"):
        run()


def test_fetch_refuses_a_duplicate_florida_county(
    routes: dict[str, bytes], run: Callable[[], pa.Table]
) -> None:
    rows = [county_row(2022, "12", code) for code in [*FL_CODES[:-1], "001"]]
    routes[path_of(2022)] = annual_file(2022, rows)
    with pytest.raises(ValueError, match="co2022a.txt.*12001 more than once"):
        run()


def test_fetch_refuses_a_row_whose_survey_date_is_not_the_file_year(
    routes: dict[str, bytes], run: Callable[[], pa.Table]
) -> None:
    routes[path_of(2023)] = routes[path_of(2024)]
    with pytest.raises(ValueError, match="co2023a.txt.*survey date 2024"):
        run()


def test_fetch_refuses_a_row_with_the_wrong_number_of_fields(
    routes: dict[str, bytes], run: Callable[[], pa.Table]
) -> None:
    rows = [county_row(2016, "12", code) for code in FL_CODES]
    rows[7] = rows[7].removesuffix(",1,2,300")
    routes[path_of(2016)] = annual_file(2016, rows, crlf=True)
    with pytest.raises(ValueError, match="co2016a.txt.*27 fields, expected 30"):
        run()


def test_fetch_refuses_a_body_over_the_size_cap(
    routes: dict[str, bytes], layers: Path, tmp_path: Path
) -> None:
    fetch = fetch_function(LAYER, layers)
    fetch.__globals__["MAX_FILE_BYTES"] = 1_000
    with pytest.raises(DownloadError, match="byte limit"):
        fetch(tmp_path, None)


def test_fetch_refuses_plain_http_to_a_remote_host(
    layers: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("B2P_PERMITS_BPS_BASE_URL", "http://example.org/bps")
    with pytest.raises(ValueError, match="only https"):
        fetch_function(LAYER, layers)(tmp_path, None)


def test_fetch_deletes_the_downloaded_files_after_conversion(
    routes: dict[str, bytes], run: Callable[[], pa.Table], data: Path
) -> None:
    run()
    assert not [p for p in data.rglob("*") if p.is_file()]


def test_fetch_deletes_the_downloaded_files_when_a_file_is_refused(
    routes: dict[str, bytes], run: Callable[[], pa.Table], data: Path
) -> None:
    routes[path_of(2025)] = b"<html>busy</html>"
    with pytest.raises(ValueError):
        run()
    assert not [p for p in data.rglob("*") if p.is_file()]


def test_fetch_layer_marks_the_unindexed_layer_connected_statewide(
    routes: dict[str, bytes], layers: Path
) -> None:
    state = fetch_layer(LAYER, [11], layers)
    saved = load_layer(layers / LAYER / "manifest.yaml")
    assert (state.status, saved.coverage) == ("connected", "statewide")
    assert saved.snapshot is not None and saved.snapshot.rows == 11 * 67 * 4


def test_failed_fetch_keeps_the_old_data_and_manifest(
    routes: dict[str, bytes], layers: Path, data: Path
) -> None:
    fetch_layer(LAYER, None, layers)
    parquet = layer_path(data, LAYER) / f"{LAYER}.parquet"
    manifest = layers / LAYER / "manifest.yaml"
    before = (parquet.read_bytes(), manifest.read_text(encoding="utf-8"))
    routes[path_of(2017)] = b"<html>maintenance</html>"
    with pytest.raises(ValueError):
        fetch_layer(LAYER, None, layers)
    assert (parquet.read_bytes(), manifest.read_text(encoding="utf-8")) == before


def test_manifest_is_stale_and_feeds_calibration_and_the_ceiling(layers: Path) -> None:
    # V20-vac: the demand ceiling (take_up) reads the permits for its D-1.14 floor
    state = {s.id: s for s in scan(layers)}[LAYER]
    assert (state.status, state.steps) == ("stale", ("calibration", "take_up"))


def test_manifest_license_quotes_the_census_terms_with_the_check_date() -> None:
    real = Path(__file__).resolve().parents[2] / "layers" / LAYER / "manifest.yaml"
    text = load_layer(real).license
    assert text.startswith("Same Census Bureau statements as construction-cost-bps.")
    assert "Checked on 2026-10-04: https://www2.census.gov/" in text
