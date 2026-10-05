# These tests check the construction-cost-bps layer, Census permit valuation per unit.
# Session 03 made them; synthetic annual county files shaped like the Census BPS
# co{YYYY}a.txt files (two header rows, a blank third line, padded names) are served
# from 127.0.0.1.
import datetime as dt
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

import pyarrow.parquet as pq
import pytest
from b2p import download as dl
from b2p.download import DownloadError
from b2p.manifests import load_layer
from b2p.registry import fetch_function, fetch_layer, scan
from synth import REAL_LAYERS, Routes, copy_real_layers, local_server

LAYER = "construction-cost-bps"
YEARS = range(2015, 2026)
HEAD1 = (
    "Survey,FIPS,FIPS,Region,Division,County,,1-unit,,,2-units,,,3-4 units,,,"
    "5+ units,,,1-unit rep,,,2-units rep,,,3-4 units rep,,, 5+units rep"
)
HEAD2 = "Date,State,County,Code,Code,Name," + ",".join(["Bldgs,Units,Value"] * 8)
# The 67 Florida county FIPS codes: odd 001 to 133, with 086 (Miami-Dade) for 025.
FL = sorted("086" if n == 25 else f"{n:03d}" for n in range(1, 134, 2))
# Alachua 2015 from the Census file: imputed and reported columns differ.
ALACHUA_2015 = (
    "580,580,105946756,5,10,1289285,0,0,0,33,581,36472519,"
    "452,452,80073693,5,10,1289285,0,0,0,11,297,19073120"
)
# Alachua 2024 from the Census file (imputed equals reported).
ALACHUA_2024 = (
    "822,822,332213754,3,6,1167000,0,0,0,17,922,75360470,"
    "822,822,332213754,3,6,1167000,0,0,0,17,922,75360470"
)
SYN_NUMBERS = "4,4,1000000,1,2,300000,0,0,0,0,0,0,9,9,9,9,9,9,9,9,9,9,9,9"


def row(year: int, state: str, county: str, numbers: str, name: str = "") -> str:
    label = (name or f"Synthetic County {state}{county}").ljust(30)
    return f"{year},{state},{county},3,5,{label},{numbers}"


def bps_text(year: int, rows: list[str] | None = None, crlf: bool = False) -> bytes:
    """Return a synthetic annual county file for a year, Florida plus two others."""
    if rows is None:
        rows = [row(year, "01", "001", SYN_NUMBERS)]
        for county in FL:
            numbers = SYN_NUMBERS
            if county == "001":
                numbers = {2015: ALACHUA_2015, 2024: ALACHUA_2024}.get(year, numbers)
            rows.append(row(year, "12", county, numbers))
        rows.append(row(year, "13", "001", SYN_NUMBERS))
    lines = [HEAD1, HEAD2, " " * 40, *rows]
    end = "\r\n" if crlf else "\n"
    return (end.join(lines) + end).encode("ascii")


def standard_routes() -> dict[str, bytes]:
    return {f"/County/co{y}a.txt": bps_text(y, crlf=y in (2015, 2016)) for y in YEARS}


@pytest.fixture(autouse=True)
def data(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    folder = tmp_path / "data"
    monkeypatch.setenv("B2P_DATA_DIR", str(folder))
    monkeypatch.delenv("B2P_CONSTRUCTION_COST_BPS_BASE_URL", raising=False)
    return folder


@pytest.fixture
def routes(monkeypatch: pytest.MonkeyPatch) -> Iterator[dict[str, bytes]]:
    files = standard_routes()
    with local_server(files) as base:
        monkeypatch.setenv("B2P_CONSTRUCTION_COST_BPS_BASE_URL", base)
        yield files


@pytest.fixture
def layers(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    folder = copy_real_layers(tmp_path / "layers")
    monkeypatch.setenv("B2P_LAYERS_DIR", str(folder))
    return folder


def run(tmp_path: Path) -> list[dict[str, object]]:
    out = tmp_path / "out"
    out.mkdir(exist_ok=True)
    fetch_function(LAYER, REAL_LAYERS)(out, None)
    rows: list[dict[str, object]] = pq.read_table(out / f"{LAYER}.parquet").to_pylist()
    return rows


def pick(rows: list[dict[str, object]], year: int, structure: str) -> dict[str, object]:
    return next(
        r
        for r in rows
        if (r["year"], r["county_fips"], r["structure"]) == (year, "12001", structure)
    )


def test_fetch_writes_four_structure_rows_per_florida_county_per_year(
    routes: dict[str, bytes], tmp_path: Path
) -> None:
    rows = run(tmp_path)
    assert list(rows[0]) == [
        "year",
        "county_fips",
        "structure",
        "bldgs",
        "units",
        "value_usd",
        "value_per_unit",
    ]
    assert len(rows) == 11 * 67 * 4
    assert {str(r["county_fips"])[:2] for r in rows} == {"12"}
    assert {r["structure"] for r in rows} == {
        "1-unit",
        "2-units",
        "3-4 units",
        "5+ units",
    }
    assert {r["year"] for r in rows} == set(YEARS)


def test_alachua_2024_matches_the_census_file(
    routes: dict[str, bytes], tmp_path: Path
) -> None:
    rows = run(tmp_path)
    one = pick(rows, 2024, "1-unit")
    five = pick(rows, 2024, "5+ units")
    assert (one["bldgs"], one["units"], one["value_usd"]) == (822, 822, 332_213_754)
    assert (five["bldgs"], five["units"], five["value_usd"]) == (17, 922, 75_360_470)
    assert five["value_per_unit"] == pytest.approx(75_360_470 / 922)


def test_fetch_reads_the_imputed_columns_not_the_reported_ones(
    routes: dict[str, bytes], tmp_path: Path
) -> None:
    one = pick(run(tmp_path), 2015, "1-unit")
    assert (one["units"], one["value_usd"]) == (580, 105_946_756)


def test_value_per_unit_is_null_when_units_are_zero(
    routes: dict[str, bytes], tmp_path: Path
) -> None:
    three = pick(run(tmp_path), 2024, "3-4 units")
    assert (three["units"], three["value_usd"], three["value_per_unit"]) == (0, 0, None)


def test_fetch_reads_crlf_files_with_a_blank_third_line(
    routes: dict[str, bytes], tmp_path: Path
) -> None:
    assert b"\r\n" in routes["/County/co2015a.txt"]
    rows = run(tmp_path)
    assert sum(1 for r in rows if r["year"] == 2015) == 67 * 4


def test_fetch_deletes_the_raw_text_files(
    routes: dict[str, bytes], tmp_path: Path, data: Path
) -> None:
    run(tmp_path)
    assert list(data.rglob("*.txt")) == []
    assert list(data.rglob("*.part")) == []


def test_snapshot_date_is_the_last_modified_date_of_the_files(
    routes: dict[str, bytes], tmp_path: Path
) -> None:
    out = tmp_path / "out"
    out.mkdir()
    snap = fetch_function(LAYER, REAL_LAYERS)(out, None)
    assert (snap.date, snap.rows) == (dt.date(2025, 9, 23), 11 * 67 * 4)


@pytest.mark.parametrize(
    ("body", "message"),
    [
        (b"<html><body>Service unavailable</body></html>\n", "header"),
        (bps_text(2020, [row(2020, "12", "001", "1,2,3")]), "not 30"),
        (bps_text(2020, [row(2019, "12", c, SYN_NUMBERS) for c in FL]), "year"),
        (bps_text(2020, [row(2020, "12", c, SYN_NUMBERS) for c in FL[:-1]]), "67"),
        (
            bps_text(2020, [row(2020, "12", c, SYN_NUMBERS) for c in [*FL, "001"]]),
            "twice",
        ),
        (
            bps_text(2020, [row(2020, "12", "001", SYN_NUMBERS.replace("4", "x", 1))]),
            "not a whole number",
        ),
        (b"\xff\xfe" + bps_text(2020), "ASCII"),
    ],
    ids=["html", "fields", "year", "missing", "duplicate", "number", "encoding"],
)
def test_fetch_refuses_a_file_that_is_not_a_clean_county_file(
    routes: dict[str, bytes], tmp_path: Path, body: bytes, message: str
) -> None:
    routes["/County/co2020a.txt"] = body
    with pytest.raises(ValueError, match=message):
        run(tmp_path)


def test_fetch_refuses_a_file_over_the_size_cap(
    routes: dict[str, bytes], tmp_path: Path
) -> None:
    routes["/County/co2020a.txt"] = b"0" * 2_000_001
    with pytest.raises(DownloadError, match="limit"):
        run(tmp_path)


def test_fetch_refuses_a_remote_plain_http_override(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.setenv("B2P_CONSTRUCTION_COST_BPS_BASE_URL", "http://example.org/bps")
    with pytest.raises(ValueError, match="only https"):
        run(tmp_path)


def test_failed_fetch_keeps_the_old_data_and_manifest(
    routes: dict[str, bytes], layers: Path, data: Path
) -> None:
    fetch_layer(LAYER, [11], layers)
    parquet = data / LAYER / f"{LAYER}.parquet"
    manifest = layers / LAYER / "manifest.yaml"
    before = parquet.read_bytes(), manifest.read_text(encoding="utf-8")
    del routes["/County/co2025a.txt"]
    with pytest.raises(DownloadError, match="404"):
        fetch_layer(LAYER, [11], layers)
    assert (parquet.read_bytes(), manifest.read_text(encoding="utf-8")) == before


def test_fetch_layer_marks_the_layer_connected_statewide(
    routes: dict[str, bytes], layers: Path
) -> None:
    state = fetch_layer(LAYER, [11], layers)
    saved = load_layer(layers / LAYER / "manifest.yaml")
    assert (state.status, saved.coverage) == ("connected", "statewide")
    assert saved.snapshot is not None and saved.snapshot.rows == 11 * 67 * 4


def test_manifest_is_stale_until_fetched_and_scanned_without_an_index_entry(
    tmp_path: Path,
) -> None:
    layers = copy_real_layers(tmp_path / "layers")
    state = next(s for s in scan(layers) if s.id == LAYER)
    assert (state.status, state.problem) == ("stale", None)
    assert state.manifest is not None and state.manifest.snapshot is None


def test_manifest_quotes_the_census_terms_and_states_the_estimate_limits() -> None:
    m = load_layer(REAL_LAYERS / LAYER / "manifest.yaml")  # terms read 2026-10-04
    assert m.license.startswith("U.S. Census Bureau Data Stewardship Policy DS027")
    assert "https://www2.census.gov/foia/ds_policies/ds027.pdf" in m.license
    assert m.consumer_steps == ["pro_forma"]
    limits = " ".join(m.known_limits)
    for phrase in ("estimate", "conversions", "dollars", "2026-10-04"):
        assert phrase in limits


class Ranged(Routes):
    """Answers a Range request with 206 and the rest of the file.

    With cut set, it never sends the last 10 bytes of co2016a.txt.
    """

    cut = False

    def do_GET(self) -> None:
        body: bytes = self.server.routes.get(self.path, b"")  # type: ignore[attr-defined]
        start = int((self.headers.get("Range") or "bytes=0-")[6:].rstrip("-") or 0)
        end = len(body) - (10 if self.cut and self.path.endswith("co2016a.txt") else 0)
        self.send_response(206 if start else 200)
        if start:
            self.send_header(
                "Content-Range", f"bytes {start}-{len(body) - 1}/{len(body)}"
            )
        self.send_header("Content-Length", str(len(body) - start))
        self.end_headers()
        self.wfile.write(body[start:end])


@contextmanager
def ranged_server(monkeypatch: pytest.MonkeyPatch, cut: bool) -> Iterator[None]:
    handler = type("CutRanged", (Ranged,), {"cut": True}) if cut else Ranged
    with local_server(standard_routes(), handler) as base:
        monkeypatch.setenv("B2P_CONSTRUCTION_COST_BPS_BASE_URL", base)
        yield


def test_fetch_never_resumes_a_stale_part_file_from_an_earlier_run(
    tmp_path: Path, data: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    stale = data / "tmp" / LAYER / "co2024a.txt.part"
    stale.parent.mkdir(parents=True)
    stale.write_bytes(b"JUNK" * 100)
    with ranged_server(monkeypatch, cut=False):
        rows = run(tmp_path)
    assert pick(rows, 2024, "1-unit")["units"] == 822
    assert not stale.exists()


def test_a_failed_fetch_leaves_no_part_file_behind(
    tmp_path: Path, data: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(dl, "BACKOFF_S", 0.0)
    with ranged_server(monkeypatch, cut=True), pytest.raises(DownloadError):
        run(tmp_path)
    assert list((data / "tmp").rglob("*.part")) == []
