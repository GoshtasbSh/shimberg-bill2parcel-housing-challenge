# These tests check the surface-parking footprint (V11e WP2): where the district
# cites a parking minimum, the option parks on the surface (structured_parking off)
# and the jurisdiction's stall size is cited (County Sec. 407.19: 8.5 ft x 18 ft),
# the building footprint plus the stalls must fit on the lot. The parking minimum is
# the side's value, so a bill-side parking cut (D-1.27) is never counted twice.
# Session V11e made them; lots and values are synthetic.
from dataclasses import replace
from typing import Any

import numpy as np
import pyarrow as pa
from b2p.envelope import LIMITS, PARKING_BASIS, default_settings, fit

PARAMS = {"unit_sqft_multi": 1000.0, "unit_sqft_adu": 600.0}


def parcels(lots: list[float]) -> pa.Table:
    n = len(lots)
    return pa.table(
        {
            "use_code": pa.array(["001"] * n, pa.string()),
            "lot_sqft": pa.array(lots, pa.float64()),
            "living_area": pa.array([1480] * n, pa.int64()),
            "transit_dist_m": pa.array([480.0] * n, pa.float64()),
        }
    )


def fields(n: int, **over: float) -> dict[str, Any]:
    base = {
        "max_units_by_right": np.nan, "mm_max_units": np.nan,
        "transit_max_units": np.nan,
        "min_lot_per_unit_sqft": np.nan, "max_density_du_per_acre": np.nan,
        "transit_density_du_per_acre": np.nan, "lot_coverage_max": 1.0,
        "height_max_stories": 3.0, "mm_max_stories": 3.0, "transit_max_stories": 3.0,
        "transit_distance_m": 800.0, "adu_min_size_sqft": 600.0,
        "parking_min_per_unit": 2.0, "parking_stall_sqft": 153.0,
    } | over  # fmt: skip
    return {k: np.full(n, v, dtype=np.float64) for k, v in base.items()}


# Hand calculation, 2,000 sq ft lot, unit 1,000 sq ft, 3 stories, coverage 1:
#   volume floor(2000 x 3 / 1000) = 6; footprint per unit 1000 / 3 = 333.3
#   2 stalls x 153 = 306 per unit -> floor(2000 / (333.3 + 306)) = floor(3.13) = 3


def test_surface_parking_binds_where_stalls_and_footprint_fill_the_lot() -> None:
    out = fit("triplex_fourplex", fields(1), parcels([2000.0]), PARAMS)
    assert out.units.tolist() == [3]
    assert LIMITS[out.limit[0]] == "parking"
    assert PARKING_BASIS[out.parking[0]] == "applied"


def test_a_low_parking_minimum_does_not_bind() -> None:
    # 0.5 x 153 = 76.5 per unit: floor(2000 / 409.8) = 4 = the option maximum 4.
    out = fit("triplex_fourplex", fields(1, parking_min_per_unit=0.5),
              parcels([2000.0]), PARAMS)  # fmt: skip
    assert out.units.tolist() == [4]
    assert LIMITS[out.limit[0]] == "option_max"


def test_a_bill_side_parking_cut_to_zero_removes_the_bound() -> None:
    out = fit("triplex_fourplex", fields(1, parking_min_per_unit=0.0),
              parcels([2000.0]), PARAMS)  # fmt: skip
    assert out.units.tolist() == [4]


def test_missing_stall_size_or_parking_minimum_keeps_todays_behaviour() -> None:
    f = fields(2)
    f["parking_stall_sqft"][0] = np.nan  # stall size NOT FOUND (e.g. Gainesville)
    f["parking_min_per_unit"][1] = np.nan  # parking minimum NOT FOUND
    out = fit("triplex_fourplex", f, parcels([2000.0, 2000.0]), PARAMS)
    assert out.units.tolist() == [4, 4]
    assert [PARKING_BASIS[b] for b in out.parking] == ["no_stall", "no_minimum"]


def test_structured_parking_options_take_no_surface_bound() -> None:
    cfg = default_settings()
    assert cfg.surface_parking["transit_multifamily"] is False
    f = fields(1, transit_max_units=np.nan)
    out = fit("transit_multifamily", f, parcels([20000.0]), PARAMS, cfg)
    assert PARKING_BASIS[out.parking[0]] == "structured"
    flipped = replace(cfg, surface_parking={**cfg.surface_parking,
                                            "triplex_fourplex": False})  # fmt: skip
    out = fit("triplex_fourplex", fields(1), parcels([2000.0]), PARAMS, flipped)
    assert out.units.tolist() == [4]


def test_the_footprint_uses_the_space_count_the_pro_forma_charges() -> None:
    # Checker item 1: under benchmark 4 the pro forma charges max(local, r_dev).
    # Local 0.5 does not bind (4 units); r_dev 2.0 gives floor(2000 / 639.3) = 3.
    f = fields(1, parking_min_per_unit=0.5)
    out = fit("triplex_fourplex", f, parcels([2000.0]), PARAMS,
              spaces_per_unit=np.array([2.0]))  # fmt: skip
    assert out.units.tolist() == [3]
    assert LIMITS[out.limit[0]] == "parking"


def test_an_estimated_parking_minimum_takes_no_bound_and_says_so() -> None:
    # Checker item 2: only a cited minimum bounds the footprint.
    f = fields(1)
    f["parking_min_cited"] = np.zeros(1, dtype=bool)
    out = fit("triplex_fourplex", f, parcels([2000.0]), PARAMS)
    assert out.units.tolist() == [4]
    assert PARKING_BASIS[out.parking[0]] == "estimate"


def test_spaces_above_four_units_take_the_aisle_share() -> None:
    # Checker item 3: 20,000 sq ft, coverage 1, 3 stories, unit 1,000, 2 spaces,
    # stall 153, aisle share 102 per space above 4 units:
    #   u <= 4: floor(20000 / 639.33) = 31 > 4, so the aisle applies:
    #   u <= (20000 + 4 x 2 x 102) / (333.33 + 2 x 255) = 20816 / 843.33 = 24.68 -> 24
    f = fields(1, parking_aisle_sqft=102.0, mm_max_units=np.nan)
    out = fit("townhouse", f, parcels([20000.0]), PARAMS)
    assert out.units.tolist() == [24]
    assert LIMITS[out.limit[0]] == "parking"
    f["parking_aisle_sqft"][:] = np.nan  # aisle NOT FOUND: stall only -> 31
    assert fit("townhouse", f, parcels([20000.0]), PARAMS).units.tolist() == [31]
