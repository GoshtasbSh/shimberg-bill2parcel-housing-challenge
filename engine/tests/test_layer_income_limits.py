# These tests check the income-limits-fhfc layer: the Florida Housing limits PDF parser
# and its fetch. Session 03 made them; a synthetic PDF is served from 127.0.0.1.
import datetime as dt
import importlib.util
from pathlib import Path
from types import ModuleType

import pyarrow.parquet as pq
import pytest
from b2p.download import DownloadError
from b2p.manifests import load_layer
from b2p.registry import fetch_layer
from b2p.store import COUNTY_FIPS
from synth import REAL_LAYERS, copy_real_layers, local_server
from synth_fhfc import (
    COUNTIES,
    county_lines,
    fhfc_pdf,
    numbers,
    pdf_bytes,
    shared_stream_pdf,
)

LAYER = "income-limits-fhfc"
FOLDER = REAL_LAYERS / LAYER


def _module() -> ModuleType:
    spec = importlib.util.spec_from_file_location("fhfc_fetch", FOLDER / "fetch.py")
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


FHFC = _module()


@pytest.fixture(autouse=True)
def data(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    folder = tmp_path / "data"
    monkeypatch.setenv("B2P_DATA_DIR", str(folder))
    return folder


def _pages(pdf: bytes, tmp_path: Path) -> list[str]:
    path = tmp_path / "limits.pdf"
    path.write_bytes(pdf)
    return FHFC.page_texts(path)


def _rows(pdf: bytes, tmp_path: Path) -> list[dict[str, object]]:
    return FHFC.parse_pages(_pages(pdf, tmp_path))


def _row(rows: list[dict[str, object]], fips: str, pct: int, hera: bool = False):
    found = [
        r
        for r in rows
        if r["county_fips"] == fips
        and r["category_pct"] == pct
        and r["hera_special"] is hera
    ]
    assert len(found) == 1
    return found[0]


def test_parser_reproduces_the_alachua_80_percent_row(tmp_path: Path) -> None:
    row = _row(_rows(fhfc_pdf(["Alachua"]), tmp_path), "12001", 80)
    incomes = [row[f"income_p{n}"] for n in range(1, 9)]
    rents = [row[f"rent_{n}br"] for n in range(6)]
    assert incomes == [55520, 63440, 71360, 79280, 85680, 92000, 98320, 104720]
    assert rents == [1388, 1487, 1784, 2062, 2300, 2538]


def test_parser_reproduces_the_alachua_120_percent_row(tmp_path: Path) -> None:
    row = _row(_rows(fhfc_pdf(["Alachua"]), tmp_path), "12001", 120)
    incomes = [row[f"income_p{n}"] for n in range(1, 9)]
    rents = [row[f"rent_{n}br"] for n in range(6)]
    assert incomes == [83280, 95160, 107040, 118920, 128520, 138000, 147480, 157080]
    assert rents == [2082, 2230, 2676, 3093, 3450, 3807]


def test_parser_reads_nine_and_ten_person_incomes(tmp_path: Path) -> None:
    row = _row(_rows(fhfc_pdf(["Alachua"]), tmp_path), "12001", 120)
    assert (row["income_p9"], row["income_p10"]) == (166488, 176002)


def test_parser_reads_the_median_metro_and_effective_date(tmp_path: Path) -> None:
    row = _row(_rows(fhfc_pdf(["Alachua"]), tmp_path), "12001", 20)
    assert row["median_income"] == 99100
    assert row["hud_area_name"] == "Synthetic Alachua HMFA"
    assert row["county"] == "Alachua County"
    assert row["effective_date"] == dt.date(2026, 5, 1)


def test_parser_joins_an_area_name_printed_over_two_rows(tmp_path: Path) -> None:
    lines = county_lines("Brevard")
    lines[1] = [(25.9, f"(Palm Bay-Melbourne- 25% {numbers(25)}")]
    lines[2] = [(25.9, f" Titusville MSA) 28% {numbers(28)}")]
    row = _row(_rows(pdf_bytes([lines]), tmp_path), "12009", 20)
    assert row["hud_area_name"] == "Palm Bay-Melbourne-Titusville MSA"


def test_parser_leaves_the_area_name_null_when_none_is_printed(tmp_path: Path) -> None:
    lines = county_lines("Union")
    lines[1] = [(160.6, f"25% {numbers(25)}")]
    row = _row(_rows(pdf_bytes([lines]), tmp_path), "12125", 20)
    assert row["hud_area_name"] is None


def test_parser_flags_hera_special_rows_apart_from_standard_rows(
    tmp_path: Path,
) -> None:
    rows = _rows(fhfc_pdf(["Alachua"]), tmp_path)
    hera = _row(rows, "12001", 80, hera=True)
    assert hera["income_p1"] == 81000
    assert len(rows) == 17 + 10


def test_parser_maps_saint_johns_and_miami_dade_to_census_fips(tmp_path: Path) -> None:
    rows = _rows(fhfc_pdf(["Saint Johns", "Miami-Dade"]), tmp_path)
    assert {r["county_fips"] for r in rows} == {"12109", "12086"}


def test_parser_skips_the_usda_rural_page(tmp_path: Path) -> None:
    rows = _rows(fhfc_pdf(["Baker"]), tmp_path)
    assert {r["county"] for r in rows} == {"Baker County"}


def test_reader_refuses_a_pdf_with_more_pages_than_the_cap(tmp_path: Path) -> None:
    pdf = shared_stream_pdf(FHFC.MAX_PAGES + 1, b"BT /F1 9 Tf 10 10 Td (x) Tj ET")
    with pytest.raises(ValueError, match="more than 100 pages"):
        _pages(pdf, tmp_path)


def test_reader_refuses_pages_sharing_one_large_content_stream(tmp_path: Path) -> None:
    content = b"BT /F1 9 Tf 10 10 Td (x) Tj ET\n" * 40_000  # about 1.2 MB a page
    with pytest.raises(ValueError, match="content bytes"):
        _pages(shared_stream_pdf(10, content), tmp_path)


def test_reader_refuses_a_pdf_holding_more_text_than_the_cap(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(FHFC, "MAX_TEXT", 100)
    with pytest.raises(ValueError, match="more than 100 characters"):
        _pages(fhfc_pdf(["Baker"]), tmp_path)


def test_reader_stops_when_reading_runs_past_the_time_cap(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(FHFC, "MAX_SECONDS", -1.0)
    with pytest.raises(ValueError, match="longer than"):
        _pages(fhfc_pdf(["Baker"]), tmp_path)


@pytest.mark.parametrize(
    "error", [ValueError, IndexError, AttributeError, ZeroDivisionError]
)
def test_reader_reports_an_internal_pdf_library_error_as_an_unreadable_pdf(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, error: type[Exception]
) -> None:
    def broken(*_: object, **__: object) -> None:
        raise error("synthetic library failure")

    monkeypatch.setattr(FHFC.pypdf, "PdfReader", broken)
    with pytest.raises(ValueError, match="limits.pdf is not a readable PDF: synth"):
        _pages(fhfc_pdf(["Baker"]), tmp_path)


def test_reader_keeps_its_own_cap_message_without_the_unreadable_prefix(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(FHFC, "MAX_TEXT", 100)
    with pytest.raises(ValueError, match="^limits.pdf holds more than 100 characters"):
        _pages(fhfc_pdf(["Baker"]), tmp_path)


def test_county_table_holds_the_67_fips_codes_of_the_store() -> None:
    assert sorted(FHFC.COUNTY_FIPS_BY_NAME.values()) == sorted(COUNTY_FIPS.values())


def test_parser_refuses_a_page_without_a_florida_county(tmp_path: Path) -> None:
    pdf = pdf_bytes([county_lines("Atlantis")])
    with pytest.raises(ValueError, match="page 1.*no Florida county"):
        _rows(pdf, tmp_path)


def test_parser_refuses_a_row_with_two_rents_run_together(tmp_path: Path) -> None:
    lines = county_lines("Baker")
    glued = numbers(50).replace("600 650", "6001,650")
    lines[8] = [(160.6, f"50% {glued}")]
    with pytest.raises(ValueError, match="page 1.*50%"):
        _rows(pdf_bytes([lines]), tmp_path)


def test_parser_refuses_a_county_without_a_median(tmp_path: Path) -> None:
    lines = county_lines("Baker")
    lines[11] = [(160.6, f"80% {numbers(80)}")]
    with pytest.raises(ValueError, match="Baker County.*median"):
        _rows(pdf_bytes([lines]), tmp_path)


def test_parser_refuses_a_county_printed_twice(tmp_path: Path) -> None:
    pdf = pdf_bytes([county_lines("Baker"), county_lines("Baker")])
    with pytest.raises(ValueError, match="Baker County.*twice"):
        _rows(pdf, tmp_path)


def test_fetch_writes_rows_for_all_67_counties(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    with local_server({FHFC.PDF_PATH: fhfc_pdf()}) as base:
        monkeypatch.setenv("B2P_INCOME_LIMITS_FHFC_BASE_URL", base)
        out = tmp_path / "out"
        out.mkdir()
        snap = FHFC.fetch(out, [11])
    table = pq.read_table(out / f"{LAYER}.parquet")
    assert len(set(table["county_fips"].to_pylist())) == 67
    assert snap.rows == table.num_rows


def test_fetch_deletes_the_downloaded_pdf(
    tmp_path: Path, data: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    with local_server({FHFC.PDF_PATH: fhfc_pdf()}) as base:
        monkeypatch.setenv("B2P_INCOME_LIMITS_FHFC_BASE_URL", base)
        out = tmp_path / "out"
        out.mkdir()
        FHFC.fetch(out, None)
    assert not list(data.rglob("*.pdf*"))


def test_fetch_refuses_a_pdf_missing_a_county(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    with local_server({FHFC.PDF_PATH: fhfc_pdf(list(COUNTIES[1:]))}) as base:
        monkeypatch.setenv("B2P_INCOME_LIMITS_FHFC_BASE_URL", base)
        with pytest.raises(ValueError, match="66 of 67 counties.*12001"):
            FHFC.fetch(tmp_path, None)


def test_fetch_refuses_an_html_page_served_as_the_pdf(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    html = b"<!DOCTYPE html><html><body>Page not found</body></html>"
    with local_server({FHFC.PDF_PATH: html}) as base:
        monkeypatch.setenv("B2P_INCOME_LIMITS_FHFC_BASE_URL", base)
        with pytest.raises(ValueError, match="not a PDF"):
            FHFC.fetch(tmp_path, None)


def test_fetch_refuses_plain_http_to_a_remote_host(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("B2P_INCOME_LIMITS_FHFC_BASE_URL", "http://example.org")
    with pytest.raises(ValueError, match="refusing"):
        FHFC.fetch(tmp_path, None)


def test_fetch_refuses_a_file_over_the_size_cap(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(FHFC, "MAX_PDF_BYTES", 1_000)
    with local_server({FHFC.PDF_PATH: fhfc_pdf()}) as base:
        monkeypatch.setenv("B2P_INCOME_LIMITS_FHFC_BASE_URL", base)
        with pytest.raises(DownloadError):
            FHFC.fetch(tmp_path, None)


def test_failed_fetch_keeps_the_old_data(
    tmp_path: Path, data: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    layers = copy_real_layers(tmp_path / "layers")
    routes = {FHFC.PDF_PATH: fhfc_pdf()}
    with local_server(routes) as base:
        monkeypatch.setenv("B2P_INCOME_LIMITS_FHFC_BASE_URL", base)
        first = fetch_layer(LAYER, [11], layers)
        routes[FHFC.PDF_PATH] = fhfc_pdf(["Alachua"])
        with pytest.raises(ValueError, match="1 of 67 counties"):
            fetch_layer(LAYER, [11], layers)
    assert first.status == "connected"
    assert load_layer(layers / LAYER / "manifest.yaml").snapshot == (
        first.manifest.snapshot if first.manifest else None
    )
    table = pq.read_table(data / LAYER / f"{LAYER}.parquet")
    assert len(set(table["county_fips"].to_pylist())) == 67


def test_manifest_quotes_the_terms_and_the_consent_limit() -> None:
    manifest = load_layer(FOLDER / "manifest.yaml")
    assert "You may not sell or republish" in manifest.license
    assert any("written consent" in limit for limit in manifest.known_limits)
