# These tests check that the bebr-projections fetch refuses a projection table with a
# county printed twice or a county without its Low, Medium and High rows, a workbook
# that unpacks past 5,000,000 bytes, and a count or household size that is negative or
# infinite. Session 03 made them; the workbooks are synthetic and served from 127.0.0.1.
from pathlib import Path

import pytest
from b2p.download import DownloadError
from synth_bebr import households_xlsx, projections_xlsx
from synth_xlsx import padded, with_value
from test_layer_bebr import HOUSE, PROJ, data, routes, run

__all__ = ["data", "routes"]  # pytest fixtures used by name below


def test_a_county_printed_twice_in_the_projections_stops_the_fetch(
    routes: dict[str, bytes], tmp_path: Path
) -> None:
    routes[PROJ] = projections_xlsx(extra=[("ALACHUA     ", 5)])
    with pytest.raises(ValueError, match="county 'ALACHUA' appears twice"):
        run(tmp_path)


def test_a_county_without_its_series_rows_stops_the_fetch(
    routes: dict[str, bytes], tmp_path: Path
) -> None:
    routes[PROJ] = projections_xlsx(skip=frozenset({11}), extra=[("ALACHUA", 5)])
    with pytest.raises(
        ValueError, match="missing Low, Medium or High rows for Alachua"
    ):
        run(tmp_path)


@pytest.mark.parametrize("which", ["projections", "households"])
def test_a_workbook_unpacking_past_five_million_bytes_stops_the_fetch(
    routes: dict[str, bytes], tmp_path: Path, which: str
) -> None:
    if which == "projections":
        routes[PROJ] = padded(projections_xlsx(), 5_000_000)
    else:
        routes[HOUSE] = padded(households_xlsx(), 5_000_000)
    with pytest.raises(DownloadError, match="over the 5,000,000 limit"):
        run(tmp_path)


@pytest.mark.parametrize("size", ["1E999", "-2.32"])
def test_a_household_size_that_is_infinite_or_negative_stops_the_fetch(
    routes: dict[str, bytes], tmp_path: Path, size: str
) -> None:
    routes[HOUSE] = with_value(households_xlsx(), "2.32", size)
    with pytest.raises(ValueError, match="is not a finite size above 0"):
        run(tmp_path)


def test_a_negative_household_count_stops_the_fetch(
    routes: dict[str, bytes], tmp_path: Path
) -> None:
    routes[HOUSE] = with_value(households_xlsx(), "120809", "-120809")
    with pytest.raises(ValueError, match="is below 0; the old data is kept"):
        run(tmp_path)


def test_an_infinite_household_count_stops_the_fetch(
    routes: dict[str, bytes], tmp_path: Path
) -> None:
    routes[HOUSE] = with_value(households_xlsx(), "120809", "1E999")
    with pytest.raises(
        ValueError, match="is not a finite number; the old data is kept"
    ):
        run(tmp_path)


def test_a_negative_projection_stops_the_fetch(
    routes: dict[str, bytes], tmp_path: Path
) -> None:
    routes[PROJ] = with_value(projections_xlsx(), "314600", "-314600")
    with pytest.raises(ValueError, match="is below 0; the old data is kept"):
        run(tmp_path)
