# These tests check that the bebr-projections fetch refuses a projection table with a
# county printed twice or a county without its Low, Medium and High rows. Session 03
# made them; the workbooks are synthetic and served from 127.0.0.1.
from pathlib import Path

import pytest
from synth_bebr import projections_xlsx
from test_layer_bebr import PROJ, data, routes, run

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
