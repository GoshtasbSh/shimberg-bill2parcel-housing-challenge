# These tests check that the bebr-projections fetch refuses a projection table with a
# county printed twice or a county without its Low, Medium and High rows, and a
# workbook that unpacks past 5,000,000 bytes. Session 03 made them; the workbooks are
# synthetic and served from 127.0.0.1.
from pathlib import Path

import pytest
from b2p.download import DownloadError
from synth_bebr import households_xlsx, projections_xlsx
from synth_xlsx import padded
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
