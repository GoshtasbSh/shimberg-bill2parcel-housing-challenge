# These tests check that the rents-hud fetch refuses an odd or hostile source instead of
# writing it: bad ZIP or county rows, missing counties, HTML or broken workbooks, and
# sheets past the row, column, size or cell caps. Session 03 made them; synthetic
# workbooks are served from 127.0.0.1.
import io
import zipfile

import pytest
from b2p.download import DownloadError
from synth_xlsx import padded, with_dimension, with_row_below, with_strings
from test_layer_rents import (
    AREA_A,
    AREA_GA,
    COUNTY,
    SAFMR,
    Files,
    county_book,
    county_rows,
    data,
    layers,
    routes,
    run,
    safmr_book,
    safmr_row,
    safmr_rows,
)

__all__ = ["data", "layers", "routes"]  # pytest fixtures used by name below


def test_a_zip_that_is_not_five_digits_is_refused(routes: Files) -> None:
    routes[SAFMR] = safmr_book([safmr_row("9990", AREA_A, [1, 2, 3, 4, 5])])
    with pytest.raises(ValueError, match="ZIP '9990' is not five digits"):
        run()


def test_a_florida_county_fips_that_is_not_twelve_and_eight_digits_is_refused(
    routes: Files,
) -> None:
    rows = county_rows()
    rows[0][7] = "12001"
    routes[COUNTY] = county_book(rows)
    with pytest.raises(ValueError, match="fips '12001' is not 12 \\+ 8 digits"):
        run()


def test_a_zip_listed_twice_in_one_hud_area_is_refused(routes: Files) -> None:
    rows = [*safmr_rows(), safmr_row("99901", AREA_A, [9, 9, 9, 9, 9])]
    routes[SAFMR] = safmr_book(rows)
    with pytest.raises(ValueError, match="ZIP 99901 appears more than once"):
        run()


def test_a_small_area_file_without_florida_zip_rows_is_refused(routes: Files) -> None:
    routes[SAFMR] = safmr_book([safmr_row("30001", AREA_GA, [1, 2, 3, 4, 5])])
    with pytest.raises(ValueError, match="has no ZIP rows for Florida HUD areas"):
        run()


def test_a_small_area_workbook_unpacking_past_eighty_million_bytes_is_refused(
    routes: Files,
) -> None:
    routes[SAFMR] = padded(safmr_book(), 80_000_000)
    with pytest.raises(DownloadError, match="over the 80,000,000 limit"):
        run()


def test_a_small_area_workbook_of_more_than_two_million_shared_strings_is_refused(
    routes: Files,
) -> None:
    routes[SAFMR] = with_strings(safmr_book(), 2_000_001)
    with pytest.raises(
        ValueError, match="more than 2,000,000 cells and shared strings"
    ):
        run()


def test_fewer_than_67_florida_counties_is_refused(routes: Files) -> None:
    routes[COUNTY] = county_book(county_rows()[1:])
    with pytest.raises(ValueError, match="66 Florida counties"):
        run()


def test_a_repeated_florida_county_row_is_refused(routes: Files) -> None:
    rows = county_rows()
    routes[COUNTY] = county_book([*rows, rows[0]])
    with pytest.raises(ValueError, match="more than once"):
        run()


def test_an_empty_202_answer_is_refused_as_a_bot_challenge(routes: Files) -> None:
    routes[COUNTY] = b""
    with pytest.raises(ValueError, match="empty answer"):
        run()


def test_an_html_page_instead_of_the_workbook_is_refused(routes: Files) -> None:
    routes[SAFMR] = b"<!doctype html><html><body>Service unavailable</body></html>"
    with pytest.raises(DownloadError, match="not a readable zip"):
        run()


def test_a_workbook_with_invalid_xml_is_refused_with_a_clear_message(
    routes: Files,
) -> None:
    good = zipfile.ZipFile(io.BytesIO(routes[COUNTY]))
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as broken:
        for item in good.infolist():
            body = good.read(item)
            if item.filename == "xl/worksheets/sheet1.xml":
                body = body.replace(b"<sheetData>", b"<sheetData><row r='1'><c", 1)
            broken.writestr(item, body)
    routes[COUNTY] = buffer.getvalue()
    with pytest.raises(ValueError, match="could not be read as an Excel workbook"):
        run()


def test_a_small_area_sheet_stated_wider_than_the_column_cap_is_refused(
    routes: Files,
) -> None:
    routes[SAFMR] = with_dimension(routes[SAFMR], "A1:XFD60")
    with pytest.raises(ValueError, match="16384 columns, more than the cap"):
        run()


def test_a_county_sheet_with_data_below_the_row_cap_is_refused(routes: Files) -> None:
    routes[COUNTY] = with_row_below(routes[COUNTY], 100_001)
    with pytest.raises(ValueError, match="more than 100000 rows"):
        run()
