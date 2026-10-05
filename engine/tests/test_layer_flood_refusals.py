# These tests check that the flood-nfhl fetch refuses county numbers that are not DOR
# numbers 11 to 77 before it asks the server for anything. Session 03 made them; no
# network is used.
from pathlib import Path

import pytest
from test_layer_flood import data, layers, run_fetch

__all__ = ["data", "layers"]  # pytest fixtures used by name below


@pytest.mark.parametrize("number", [10, 78])
def test_fetch_refuses_a_county_number_that_is_not_a_dor_number(
    layers: Path, tmp_path: Path, number: int
) -> None:
    with pytest.raises(
        ValueError, match=rf"not DOR county numbers \(11 to 77\): \[{number}\]"
    ):
        run_fetch(layers, tmp_path, [number])
