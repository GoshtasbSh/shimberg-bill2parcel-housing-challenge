# These tests check the envelope step: how many units of each option physically fit on
# a lot from lot size, coverage, stories, minimum lot per unit and the per-lot caps, and
# whether an ADU footprint fits beside the house. Session 04 made them.
from dataclasses import replace
from pathlib import Path
from typing import Any

import numpy as np
import pyarrow as pa
import pytest
from b2p.eligibility import existing_living_area
from b2p.envelope import (
    LIMITS,
    adu_fits,
    default_settings,
    fit,
    units_that_fit,
)
from b2p.rules import load_rules
from b2p.scenario import resolve
from class_baseline import class_baseline

ROOT = Path(__file__).resolve().parents[2]
BASELINE = ROOT / "assumptions" / "baseline-zoning.yaml"
RULES = ROOT / "rules"

PARAMS = {"unit_sqft_multi": 1000.0, "unit_sqft_adu": 600.0}
SMALL, MEDIUM, LARGE = 4000.0, 9600.0, 30000.0


def parcels(
    lots: list[float | None],
    living: list[int | None] | None = None,
    dist: list[float | None] | None = None,
    use_code: str = "001",
) -> pa.Table:
    """A synthetic parcels table with the columns the envelope reads."""
    n = len(lots)
    return pa.table(
        {
            "use_code": pa.array([use_code] * n, pa.string()),
            "lot_sqft": pa.array(lots, pa.float64()),
            "living_area": pa.array(living or [1480] * n, pa.int64()),
            "transit_dist_m": pa.array(dist or [480.0] * n, pa.float64()),
        }
    )


def fields(n: int, **over: float) -> dict[str, Any]:
    """Single family under the missing middle and transit benchmarks (illustrative).

    Caps 1 (district) and 6 (benchmark), 3,630 sqft per unit (12 per acre), coverage
    0.5, 3 stories, stop distance 800 m.
    """
    base = {
        "max_units_by_right": 1.0,
        "mm_max_units": 6.0,
        "transit_max_units": 6.0,
        "min_lot_per_unit_sqft": 3630.0,
        "max_density_du_per_acre": 12.0,
        "transit_density_du_per_acre": np.nan,
        "lot_coverage_max": 0.5,
        "height_max_stories": 3.0,
        "mm_max_stories": 3.0,
        "transit_max_stories": 3.0,
        "transit_distance_m": 800.0,
        "adu_min_size_sqft": 600.0,
    } | over
    return {k: np.full(n, v, dtype=np.float64) for k, v in base.items()}


# Hand calculation, lots of 4,000 / 9,600 / 30,000 sqft, unit 1,000 sqft:
#   density: floor(4000/3630)=1, floor(9600/3630)=2, floor(30000/3630)=8
#   volume (coverage x stories / unit): floor(4000*0.5*3/1000)=6,
#     floor(9600*0.5*3/1000)=14, floor(30000*0.5*3/1000)=45
#   cap: max(1, 6)=6
#   envelope = min(cap, density, volume): 1, 2, 6
# Each option keeps the envelope inside its range [min, max], else 0:
#   duplex [2, 2]: 1<2 -> 0; 2; min(6,2)=2
#   triplex_fourplex [3, 4]: 0; 2<3 -> 0; min(6,4)=4
#   small_apartments [5, 9]: 0; 0; 6
#   transit_multifamily [5, no max], stop 480 m <= 800 m: 0; 0; 6
# ADU footprint, 1 unit when lot x 0.5 - 1,480 (house, one story) >= 600:
#   2000-1480=520 -> 0; 4800-1480=3320 -> 1; 15000-1480=13520 -> 1
HAND = {
    "adu": (0, 1, 1),
    "duplex": (0, 2, 2),
    "triplex_fourplex": (0, 0, 4),
    "small_apartments": (0, 0, 6),
    "transit_multifamily": (0, 0, 6),
}


@pytest.mark.parametrize("option", list(HAND))
def test_units_match_hand_calculation_for_small_medium_large_lot(option: str) -> None:
    table = parcels([SMALL, MEDIUM, LARGE])
    units = units_that_fit(option, fields(3), table, PARAMS)
    assert units.tolist() == list(HAND[option])
    assert np.issubdtype(units.dtype, np.integer)


def test_adu_requires_minimum_footprint_within_coverage() -> None:
    # lot x 0.5 - 1,480: 2,079 sqft lot gives 1039.5-1480 < 0; 4,160 gives 600 (fits);
    # 4,158 gives 599 (does not fit).
    table = parcels([2079.0, 4160.0, 4158.0])
    assert adu_fits(fields(3), table, PARAMS).tolist() == [False, True, False]


def test_adu_footprint_is_the_priced_size_not_the_cap_floor() -> None:
    # 4,160 sqft lot leaves 600 sqft. V20-check (lead decision 2026-11-22): a 700 sqft
    # adu_min_size_sqft is a floor on the cap, never a forced build size, so the
    # modeled 600 sqft ADU still fits; a 4,158 sqft lot (599 sqft room) does not.
    floor = fields(1, adu_min_size_sqft=700.0)
    assert adu_fits(floor, parcels([4160.0]), PARAMS)[0]
    assert adu_fits(fields(1, adu_min_size_sqft=np.nan), parcels([4160.0]), PARAMS)[0]
    assert not adu_fits(floor, parcels([4158.0]), PARAMS)[0]


def test_adu_on_a_vacant_lot_or_unknown_inputs_does_not_fit() -> None:
    table = parcels([9600.0, None, 9600.0], living=[1480, 1480, None])
    assert adu_fits(fields(3), table, PARAMS).tolist() == [True, False, False]


def test_transit_option_needs_a_stop_within_the_rule_distance() -> None:
    table = parcels([LARGE] * 4, dist=[800.0, 800.1, None, 10.0])
    f = fields(4)
    f["transit_distance_m"][3] = np.nan  # no transit rule on this parcel
    units = units_that_fit("transit_multifamily", f, table, PARAMS)
    assert units.tolist() == [6, 0, 0, 0]


def test_transit_density_raises_the_density_limit_only_within_the_distance() -> None:
    # 9,600 sqft at 48 du per acre: floor(9600*48/43560)=10; volume 14; cap 6 -> 6.
    table = parcels([MEDIUM, MEDIUM], dist=[100.0, 900.0])
    f = fields(2, transit_density_du_per_acre=48.0)
    assert units_that_fit("transit_multifamily", f, table, PARAMS).tolist() == [6, 0]
    assert units_that_fit("small_apartments", f, table, PARAMS).tolist() == [0, 0]


@pytest.mark.parametrize("option", ["duplex", "triplex_fourplex", "small_apartments"])
def test_units_never_exceed_the_rule_maximum(option: str) -> None:
    # A huge lot with no density or volume limit: only the caps bind.
    lots = [1e7, 1e7, 1e7]
    f = fields(3, min_lot_per_unit_sqft=1.0, max_density_du_per_acre=np.nan)
    f["mm_max_units"][:] = [2.0, 3.0, 6.0]
    units = units_that_fit(option, f, parcels(lots), PARAMS)
    cap = np.fmax(f["max_units_by_right"], f["mm_max_units"])
    assert (units <= cap).all()
    assert (units <= default_settings().max_units[option]).all()


def test_transit_units_never_exceed_the_transit_maximum() -> None:
    f = fields(1, min_lot_per_unit_sqft=1.0, max_density_du_per_acre=np.nan)
    f["transit_max_units"][:] = 7.0
    f["mm_max_units"][:] = 50.0  # not a transit cap
    units = units_that_fit("transit_multifamily", f, parcels([1e7]), PARAMS)
    assert units.tolist() == [7]


def test_no_per_lot_cap_lets_density_govern() -> None:
    # Multifamily district: no cap (NaN), 2,178 sqft per unit; 30,000 sqft lot:
    # floor(30000/2178)=13 units, volume 45, transit has no max -> 13.
    f = fields(
        1,
        max_units_by_right=np.nan,
        mm_max_units=np.nan,
        transit_max_units=np.nan,
        min_lot_per_unit_sqft=2178.0,
        max_density_du_per_acre=43560.0 / 2178.0,
    )
    assert units_that_fit("transit_multifamily", f, parcels([LARGE]), PARAMS)[0] == 13


def test_volume_limits_units_when_coverage_and_stories_are_tight() -> None:
    # 30,000 sqft lot, coverage 0.2, 1 story: floor(30000*0.2*1/1000)=6 < density 8,
    # cap 50, option maximum 9.
    f = fields(1, lot_coverage_max=0.2, height_max_stories=1.0, mm_max_stories=1.0)
    f["mm_max_units"][:] = 50.0
    out = fit("small_apartments", f, parcels([LARGE]), PARAMS)
    assert out.units.tolist() == [6]
    assert LIMITS[out.limit[0]] == "volume"


def test_a_raised_density_from_a_rule_overrides_the_derived_minimum_lot() -> None:
    # Rule sets 24 du per acre; the baseline 3,630 sqft per unit is 12 per acre.
    # 9,600 sqft: floor(9600*24/43560)=5 > floor(9600/3630)=2; cap 6, volume 14 -> 5.
    f = fields(1, max_density_du_per_acre=24.0)
    assert units_that_fit("small_apartments", f, parcels([MEDIUM]), PARAMS)[0] == 5


def test_missing_lot_size_fits_nothing_and_says_so() -> None:
    out = fit("duplex", fields(2), parcels([None, -5.0]), PARAMS)
    assert out.units.tolist() == [0, 0]
    assert [LIMITS[i] for i in out.limit] == ["missing", "missing"]


def test_not_found_coverage_and_stories_use_the_settings_values() -> None:
    # NaN coverage and stories: defaults 1.0 and 1 story; volume floor(30000/1000)=30.
    # With the setting at 0.1 coverage: floor(30000*0.1*1/1000)=3 (below 5) -> 0.
    f = fields(
        1,
        lot_coverage_max=np.nan,
        height_max_stories=np.nan,
        mm_max_stories=np.nan,
        min_lot_per_unit_sqft=1.0,
        max_density_du_per_acre=np.nan,
    )
    f["mm_max_units"][:] = 50.0
    table = parcels([LARGE])
    assert units_that_fit("small_apartments", f, table, PARAMS)[0] == 9
    tight = replace(default_settings(), coverage_not_found=0.1)
    assert units_that_fit("small_apartments", f, table, PARAMS, tight)[0] == 0


def test_option_ranges_are_a_setting() -> None:
    top = default_settings().max_units
    wide = replace(default_settings(), max_units={**top, "small_apartments": 6.0})
    f = fields(1, min_lot_per_unit_sqft=1.0, max_density_du_per_acre=np.nan)
    f["mm_max_units"][:] = 50.0
    table = parcels([LARGE])
    assert units_that_fit("small_apartments", f, table, PARAMS, wide)[0] == 6
    assert units_that_fit("small_apartments", f, table, PARAMS)[0] == 9


def test_limit_names_the_binding_constraint() -> None:
    out = fit("transit_multifamily", fields(3), parcels([SMALL, MEDIUM, LARGE]), PARAMS)
    assert [LIMITS[i] for i in out.limit] == ["below_min", "below_min", "cap"]
    far = fit("transit_multifamily", fields(1), parcels([LARGE], dist=[900.0]), PARAMS)
    assert LIMITS[far.limit[0]] == "no_stop"


def test_keep_and_unknown_options_are_refused() -> None:
    with pytest.raises(ValueError, match="keep"):
        units_that_fit("keep", fields(1), parcels([LARGE]), PARAMS)
    with pytest.raises(ValueError, match="castle"):
        units_that_fit("castle", fields(1), parcels([LARGE]), PARAMS)


def test_a_non_positive_unit_size_is_refused() -> None:
    with pytest.raises(ValueError, match="unit_sqft_multi"):
        units_that_fit("duplex", fields(1), parcels([LARGE]), {"unit_sqft_multi": 0.0})
    with pytest.raises(ValueError, match="unit_sqft_adu"):
        adu_fits(fields(1), parcels([LARGE]), {"unit_sqft_adu": -1.0})


def test_precomputed_living_area_gives_the_same_adu_answer() -> None:
    table = parcels([SMALL, MEDIUM, LARGE], living=[None, 1480, 9000], use_code="000")
    living = existing_living_area(table)
    assert (
        adu_fits(fields(3), table, PARAMS, living=living).tolist()
        == adu_fits(fields(3), table, PARAMS).tolist()
    )


def test_resolved_missing_middle_fields_feed_the_envelope() -> None:
    # Real baseline single family row with the missing middle benchmark: today cap 1
    # (no duplex), under the bill cap 6; 9,600 sqft gives floor(9600/3630)=2 units.
    table = parcels([MEDIUM]).append_column("zoning_class", pa.array(["single_family"]))
    rf = load_rules(RULES / "missing-middle-benchmark.yaml")
    resolved = resolve(rf, class_baseline(), table)
    assert units_that_fit("duplex", resolved.today, table, PARAMS)[0] == 0
    assert units_that_fit("duplex", resolved.bill, table, PARAMS)[0] == 2


def test_no_inf_or_nan_reaches_the_unit_counts() -> None:
    f = fields(
        3,
        max_units_by_right=np.nan,
        mm_max_units=np.nan,
        min_lot_per_unit_sqft=np.nan,
        max_density_du_per_acre=np.nan,
        lot_coverage_max=np.nan,
        height_max_stories=np.nan,
        mm_max_stories=np.nan,
    )
    units = units_that_fit("triplex_fourplex", f, parcels([1e9, 0.0, None]), PARAMS)
    assert units.tolist() == [4, 0, 0]


@pytest.mark.parametrize(
    ("values", "words"),
    [
        ({"coverage_not_found": 1.5}, "coverage_not_found"),
        ({"stories_not_found": 0.0}, "positive"),
        ({"existing_stories": -1.0}, "positive"),
        ({"adu_per_lot": -1}, "adu_per_lot"),
    ],
)
def test_out_of_range_envelope_settings_are_refused(
    values: dict[str, Any], words: str
) -> None:
    with pytest.raises(ValueError, match=words):
        replace(default_settings(), **values)
