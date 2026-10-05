# These tests check that the rents-hud fetch refuses an odd county or ZIP row instead of
# writing it: a ZIP that is not five digits, a bad county fips, a repeated ZIP and no
# ZIP rows, a workbook unpacking past 80,000,000 bytes and one holding more than
# 2,000,000 cells and shared strings. Session 03 made them;
# synthetic workbooks are served from 127.0.0.1.
import pytest
from b2p.download import DownloadError
from synth_xlsx import padded, with_strings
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
