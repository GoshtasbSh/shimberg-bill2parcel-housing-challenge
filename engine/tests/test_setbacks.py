# These tests check setbacks as a bound on the buildable footprint (County Sec.
# 407.02(a): structures are "erected within the area bounded by the setback
# requirements"). Session V11e made them; lot shapes and setbacks are synthetic.
from typing import Any

import numpy as np
import pyarrow as pa
from b2p.envelope import LIMITS, SETBACK_BASIS, buildable_sqft, fit

PARAMS = {"unit_sqft_multi": 1000.0, "unit_sqft_adu": 600.0}


def parcels(
    lots: list[float], widths: list[float | None], depths: list[float | None]
) -> pa.Table:
    n = len(lots)
    return pa.table(
        {
            "use_code": pa.array(["001"] * n, pa.string()),
            "lot_sqft": pa.array(lots, pa.float64()),
            "living_area": pa.array([1480] * n, pa.int64()),
            "transit_dist_m": pa.array([480.0] * n, pa.float64()),
            "lot_width_ft": pa.array(widths, pa.float64()),
            "lot_depth_ft": pa.array(depths, pa.float64()),
        }
    )


def fields(n: int, **over: float) -> dict[str, Any]:
    """No cap, no density limit, coverage 0.5, 3 stories: volume governs."""
    base = {
        "max_units_by_right": np.nan,
        "mm_max_units": np.nan,
        "transit_max_units": np.nan,
        "min_lot_per_unit_sqft": np.nan,
        "max_density_du_per_acre": np.nan,
        "transit_density_du_per_acre": np.nan,
        "lot_coverage_max": 0.5,
        "height_max_stories": 3.0,
        "mm_max_stories": 3.0,
        "transit_max_stories": 3.0,
        "transit_distance_m": 800.0,
        "adu_min_size_sqft": 600.0,
        "front_setback_ft": 25.0,
        "side_setback_ft": 10.0,
        "rear_setback_ft": 25.0,
    } | over
    return {k: np.full(n, v, dtype=np.float64) for k, v in base.items()}


# Hand calculation, 100 ft x 100 ft lot (10,000 sq ft), unit 1,000 sq ft, 3 stories:
#   coverage footprint 10000 x 0.5 = 5,000; volume floor(5000 x 3 / 1000) = 15
#   setbacks 25 / 10 / 25: (100 - 2 x 10) x (100 - 25 - 25) = 80 x 50 = 4,000
#   footprint min(5000, 4000) = 4,000 -> floor(4000 x 3 / 1000) = 12, setback binds


def test_setbacks_bind_where_they_leave_less_than_lot_coverage() -> None:
    out = fit(
        "transit_multifamily", fields(1), parcels([1e4], [100.0], [100.0]), PARAMS
    )
    assert out.units.tolist() == [12]
    assert LIMITS[out.limit[0]] == "setback"
    assert SETBACK_BASIS[out.setback[0]] == "applied"


def test_setbacks_that_leave_more_than_lot_coverage_do_not_bind() -> None:
    # 5 / 5 / 5: 90 x 90 = 8,100 > 5,000, so coverage binds: 15 units, volume.
    f = fields(1, front_setback_ft=5.0, side_setback_ft=5.0, rear_setback_ft=5.0)
    out = fit("transit_multifamily", f, parcels([1e4], [100.0], [100.0]), PARAMS)
    assert out.units.tolist() == [15]
    assert LIMITS[out.limit[0]] == "volume"
    assert SETBACK_BASIS[out.setback[0]] == "applied"


def test_missing_geometry_or_setback_keeps_coverage_and_says_why() -> None:
    table = parcels([1e4, 1e4, 1e4], [None, 100.0, 100.0], [100.0, 100.0, 100.0])
    f = fields(3)
    f["rear_setback_ft"][1] = np.nan  # NOT FOUND for this district
    f["side_setback_ft"][2] = np.nan
    out = fit("transit_multifamily", f, table, PARAMS)
    assert out.units.tolist() == [15, 15, 15]
    assert [LIMITS[i] for i in out.limit] == ["volume"] * 3
    assert [SETBACK_BASIS[i] for i in out.setback] == [
        "no_geometry",
        "not_found",
        "not_found",
    ]


def test_no_setback_fields_at_all_is_not_found_and_changes_nothing() -> None:
    f = fields(1)
    for k in ("front_setback_ft", "side_setback_ft", "rear_setback_ft"):
        del f[k]
    out = fit("transit_multifamily", f, parcels([1e4], [100.0], [100.0]), PARAMS)
    assert out.units.tolist() == [15]
    assert SETBACK_BASIS[out.setback[0]] == "not_found"


def test_buildable_area_takes_the_more_permissive_frontage_and_the_lot_fill() -> None:
    # 50 x 200 rectangle: front on the 50 ft side (50 - 20) x (200 - 50) = 4,500;
    # front on the 200 ft side (200 - 20) x (50 - 50) = 0; frontage unknown -> 4,500.
    # A lot filling 0.8 of its 10,000 sq ft rectangle scales that to 3,600.
    got = buildable_sqft(
        np.array([10000.0, 8000.0]),
        np.array([50.0, 50.0]),
        np.array([200.0, 200.0]),
        np.full(2, 25.0),
        np.full(2, 10.0),
        np.full(2, 25.0),
    )
    assert got.tolist() == [4500.0, 3600.0]


def test_setbacks_wider_than_the_lot_leave_no_footprint() -> None:
    f = fields(1, side_setback_ft=30.0)  # 100 - 60 = 40 wide, 50 deep; other way 40
    out = fit("transit_multifamily", f, parcels([1e4], [100.0], [100.0]), PARAMS)
    assert out.units.tolist() == [6]  # floor(2000 x 3 / 1000)
    tight = fields(1, side_setback_ft=50.0, front_setback_ft=50.0)
    out = fit("transit_multifamily", tight, parcels([1e4], [100.0], [100.0]), PARAMS)
    assert out.units.tolist() == [0]
    assert LIMITS[out.limit[0]] == "below_min"
