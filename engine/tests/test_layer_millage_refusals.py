# These tests check that the millage-dor fetch refuses a taxing authority code listed
# twice and county numbers outside 11 to 77, so no TACD key repeats in the store.
# Session 03 made them; a fake DOR portal on 127.0.0.1 serves synthetic files.
from pathlib import Path
from typing import Any

import pytest
from synth_millage import county_xlsx, tacd_xlsx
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
