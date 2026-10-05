# These tests check that the impact-fees table refuses a group whose county is not a
# Florida county or whose place code and place name are not set together. Session 03
# made them; the fee table is synthetic and written into tmp_path.
from pathlib import Path

import pytest
from test_layer_impact_fees import data, group, layers, run, write_table

__all__ = ["data", "layers"]  # pytest fixtures used by name below


def test_a_group_whose_county_code_is_no_florida_county_is_refused(
    layers: Path, tmp_path: Path
) -> None:
    write_table(layers, [group(county_fips="12002")])
    with pytest.raises(ValueError, match="county_fips 12002 is not a Florida county"):
        run(layers, tmp_path / "out")


def test_a_city_group_with_a_place_code_but_no_place_name_is_refused(
    layers: Path, tmp_path: Path
) -> None:
    city = group(applies_in="city", place_geoid="1299999", place_name=None)
    write_table(layers, [city])
    with pytest.raises(ValueError, match="place_geoid and place_name are set together"):
        run(layers, tmp_path / "out")
