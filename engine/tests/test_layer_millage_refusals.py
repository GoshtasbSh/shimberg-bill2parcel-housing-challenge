# These tests check that the millage-dor fetch refuses a taxing authority code listed
# twice and county numbers outside 11 to 77, so no TACD key repeats in the store, and
# a workbook that unpacks past 20,000,000 bytes, and a TACD file listing no code.
# Session 03 made them; a fake DOR portal on 127.0.0.1 serves synthetic files.
from pathlib import Path
from typing import Any

import pytest
from synth_millage import county_xlsx, tacd_pdf, tacd_xlsx
from synth_xlsx import padded
from test_layer_millage import ALACHUA_PDF, STANDARD, data, portal, run, use

__all__ = ["data", "portal"]  # pytest fixtures used by name below


def test_millage_refuses_a_tacd_workbook_listing_a_code_twice(
    portal: dict[str, bytes], tmp_path: Path
) -> None:
    row = ["001", "SYN NORTH", 9.7603, 3.75, 2.248, 3.7623]
    lee = {
        ALACHUA_PDF: STANDARD[ALACHUA_PDF],
        "2025 Lee TACD.xlsx": tacd_xlsx([row, row]),
    }
    use(portal, county_xlsx(), lee)
    with pytest.raises(ValueError, match="lists a taxing authority code twice"):
        run(tmp_path, [46])


@pytest.mark.parametrize("number", [10, 78, True, "11"])
def test_millage_refuses_a_county_number_outside_eleven_to_seventy_seven(
    tmp_path: Path, number: Any
) -> None:
    with pytest.raises(ValueError, match="DOR county numbers run from 11 to 77"):
        run(tmp_path, [number])


def test_millage_refuses_a_county_workbook_unpacking_past_twenty_million_bytes(
    portal: dict[str, bytes], tmp_path: Path
) -> None:
    use(portal, padded(county_xlsx(), 20_000_000), STANDARD)
    with pytest.raises(ValueError, match="over the 20,000,000 limit"):
        run(tmp_path, [11])


def test_millage_refuses_a_tacd_workbook_unpacking_past_twenty_million_bytes(
    portal: dict[str, bytes], tmp_path: Path
) -> None:
    lee = {**STANDARD, "2025 Lee TACD.xlsx": padded(tacd_xlsx(), 20_000_000)}
    use(portal, county_xlsx(), lee)
    with pytest.raises(ValueError, match="over the 20,000,000 limit"):
        run(tmp_path, [46])


def test_millage_refuses_a_tacd_pdf_with_its_title_and_year_but_no_code_lines(
    portal: dict[str, bytes], tmp_path: Path
) -> None:
    use(portal, county_xlsx(), {ALACHUA_PDF: tacd_pdf(rows=[])})
    with pytest.raises(ValueError, match="lists no taxing authority code"):
        run(tmp_path, [11])
    assert not (tmp_path / "out" / "millage-dor.parquet").exists()
