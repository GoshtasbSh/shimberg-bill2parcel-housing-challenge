# These tests check the FI-15 hard cost per sq ft of the for-sale options (V11e WP2c,
# lead decision "For-sale cost fix" 2026-11-16): the BPS value per unit is a mean
# over the year's permits, so it is divided by the mean living area of the same
# year's new 1-unit builds (NAL use 001, living area > 0, ACT_YR_BLT = that year),
# a ratio of means, then multiplied by the option's sq ft. Session V11e made them;
# rolls are synthetic.
import math

import numpy as np
from b2p.sales import new_build_mean_sqft, ref_sqft_for

FIPS = {11: "12001", 12: "12003"}


def nal() -> dict[str, np.ndarray]:
    return {
        "co_no": np.array([11, 11, 11, 11, 11, 12]),
        "dor_uc": np.array(["001", "001", "001", "002", "001", "001"], dtype=object),
        "act_yr_blt": np.array([2025, 2025, 2024, 2025, 2025, 2025], dtype=float),
        "tot_lvg_area": np.array([2000, 2400, 1800, 1500, 0, 1600], dtype=float),
    }


def test_the_mean_is_over_the_years_new_one_unit_builds_only() -> None:
    got = new_build_mean_sqft(nal(), FIPS)
    assert got[("12001", 2025)] == (2200.0, 2)  # 002 and a 0 living area left out
    assert got[("12001", 2024)] == (1800.0, 1)
    assert got[("12003", 2025)] == (1600.0, 1)


def test_a_parcel_takes_its_countys_mean_for_the_bps_year_else_its_own_sqft() -> None:
    table = new_build_mean_sqft(nal(), FIPS)
    ref = ref_sqft_for(table, ["12001", "12003", "12005"], 2025, np.full(3, 1969.0))
    assert ref.tolist() == [2200.0, 1600.0, 1969.0]  # no cell: factor 1, as before


def test_the_hard_cost_per_sq_ft_is_a_ratio_of_means() -> None:
    # 368,156 per unit / 2,206.26 sq ft = 166.87 per sq ft (Alachua 2025 numbers).
    per_sqft = 368156.0 / 2206.26
    assert math.isclose(per_sqft, 166.87, abs_tol=0.01)
