# These tests check the single_family_detached option (D-1.13; V11e WP2b, lead
# decision "V11e WP2b answers" 2026-11-15): a new 1-unit detached house on a vacant
# lot, for sale, allowed where the district permits a single-family dwelling by right
# (a quoted use table, or the V11d one-dwelling definition quotes), bounded by the
# minimum lot area, the lot coverage (or a quoted none), the setbacks and a 1-story
# footprint (estimate). Session V11e made them; districts and lots are synthetic.
import datetime as dt
from typing import Any

import numpy as np
import pyarrow as pa
import pytest
from b2p.assumptions import load_assumptions
from b2p.atoms import SLOTS
from b2p.baseline_build import district_values
from b2p.eligibility import eligibility
from b2p.envelope import LIMITS, cannot_bind, fit
from b2p.hazard import CLASSES
from b2p.options import spec
from b2p.scenario import resolve, setting_values
from test_eligibility import DEFAULT_SET
from test_not_found_missing import params, switched
from test_per_lot_cap import _code_table, _district, _u6, coded, zr

SFD = "single_family_detached"
URL = "https://example.org/synthetic-code"
SRC = {"kind": "citation", "url": URL, "section": "Table 1 (synthetic)",
       "read_date": "2026-11-15", "district": "11-A U6"}  # fmt: skip


def test_the_option_is_a_one_unit_for_sale_house_beside_the_townhouse() -> None:
    s, town = spec(SFD), spec("townhouse")
    assert s.bps_class == "1-unit" and s.valuation == "for_sale"
    assert s.fee_housing_type == "sf" and s.r_dev_class == "1-unit and townhouse"
    assert s.cost_group == "classes_1_4" and s.track == "multi"
    assert s.lag_group == town.lag_group
    assert SFD in SLOTS
    assert CLASSES[CLASSES.index(str(s.bps_class))] == "1-unit"


def test_the_settings_are_one_unit_on_vacant_land() -> None:
    v = setting_values(load_assumptions(DEFAULT_SET))
    assert v[f"min_units_{SFD}"] == 1 and v[f"max_units_{SFD}"] == 1
    assert tuple(v[f"base_use_codes_{SFD}"]) == ("000",)
    assert v[f"structured_parking_{SFD}"] is False


def _row(sf: Any, **keys: Any) -> dict[str, Any]:
    out = _u6(**keys)
    if sf is not None:
        out["sf_detached_by_right"] = sf
    return out


YES = {"value": True, "source": SRC | {"note": 'quote: "Single-family dwelling P"'}}
NO = {"value": False, "source": SRC | {"note": 'quote: "Single-family dwelling -"'}}


def _elig(sf: Any, use: str = "000", **row: Any) -> Any:
    t = _code_table([_row(sf, **row)])
    table = coded(
        {
            "zoning_class": "mixed",
            "place_geoid": "1200001",
            "zoning_code": "AU6",
            "use_code": use,
            "living_area": 0,
        }  # fmt: skip
    )
    r = resolve(None, t, table)
    return eligibility(r, table, "today", switched(True))[SFD], r, table


def test_a_vacant_lot_in_a_by_right_sf_district_is_eligible() -> None:
    e, _, _ = _elig(YES)
    assert e.status[0] == "eligible"


def test_a_built_lot_is_not_in_the_vacant_base() -> None:
    e, _, _ = _elig(YES, use="001")
    assert e.status[0] == "not_allowed"


def test_a_district_without_by_right_sf_is_not_allowed() -> None:
    e, _, _ = _elig(NO)
    assert e.status[0] == "not_allowed"


def test_no_quoted_sf_permission_is_missing() -> None:
    e, _, _ = _elig(None)
    assert e.status[0] == "missing_inputs"
    assert "sf_detached_by_right" in " ".join(e.missing[0])


def _parcels(lots: list[float], widths: list[float | None]) -> pa.Table:
    n = len(lots)
    return pa.table(
        {
            "use_code": pa.array(["000"] * n, pa.string()),
            "lot_sqft": pa.array(lots, pa.float64()),
            "living_area": pa.array([0] * n, pa.int64()),
            "transit_dist_m": pa.array([480.0] * n, pa.float64()),
            "lot_width_ft": pa.array(widths, pa.float64()),
            "lot_depth_ft": pa.array([100.0] * n, pa.float64()),
        }
    )


def _fields(n: int, **over: float) -> dict[str, Any]:
    base = {
        "max_units_by_right": 1.0, "mm_max_units": 1.0, "transit_max_units": 1.0,
        "min_lot_per_unit_sqft": 1000.0, "max_density_du_per_acre": 43.56,
        "transit_density_du_per_acre": np.nan, "lot_coverage_max": 1.0,
        "height_max_stories": 3.0, "mm_max_stories": 3.0, "transit_max_stories": 3.0,
        "transit_distance_m": 800.0, "adu_min_size_sqft": 600.0,
        "front_setback_ft": 10.0, "side_setback_ft": 5.0, "rear_setback_ft": 10.0,
        "min_lot_area_sqft": np.nan,
    } | over  # fmt: skip
    return {k: np.full(n, v, dtype=np.float64) for k, v in base.items()}


PARAMS = {"unit_sqft_multi": 1000.0, "unit_sqft_adu": 600.0}
HOUSE = np.array([1969.0])  # sq ft, the 1-story footprint (estimate)


def test_a_1969_sq_ft_house_fits_inside_the_setbacks_on_one_story() -> None:
    # 50 x 100 ft: (50 - 10) x (100 - 20) = 3,200 >= 1,969 -> 1 unit.
    out = fit(SFD, _fields(1), _parcels([5000.0], [50.0]), PARAMS, unit_sqft=HOUSE)
    assert out.units.tolist() == [1]


def test_a_1969_sq_ft_house_does_not_fit_a_narrow_lot_on_one_story() -> None:
    # 30 x 100 ft: 20 x 80 = 1,600 < 1,969 at 1 story, although 3 stories are allowed.
    out = fit(SFD, _fields(1), _parcels([3000.0], [30.0]), PARAMS, unit_sqft=HOUSE)
    assert out.units.tolist() == [0]
    assert LIMITS[out.limit[0]] == "below_min"


def test_a_lot_below_the_cited_minimum_lot_area_fits_nothing() -> None:
    f = _fields(2, min_lot_area_sqft=6000.0)
    out = fit(SFD, f, _parcels([5000.0, 7000.0], [50.0, 70.0]), PARAMS,
              unit_sqft=np.full(2, 1969.0))  # fmt: skip
    assert out.units.tolist() == [0, 1]
    assert LIMITS[out.limit[0]] == "min_lot"


def test_a_not_found_coverage_can_bind_one_house_so_it_stays_missing() -> None:
    e, r, table = _elig(YES, lot_coverage_max={"value": None, "source": {
        "kind": "not_found", "note": "NOT FOUND: planted"}})  # fmt: skip
    assert e.status[0] == "missing_inputs"
    after = cannot_bind(SFD, e, r.today, table, params())
    assert after.status[0] == "missing_inputs"


def test_a_quoted_coverage_none_lot_where_the_house_fits_is_eligible_with_one() -> None:
    cov = {"value": None, "coverage": "none", "source": SRC | {"note": "no coverage"}}
    e, r, table = _elig(YES, lot_coverage_max=cov)
    assert e.status[0] == "eligible"
    out = fit(SFD, r.today, table, params(), unit_sqft=HOUSE)
    assert out.units.tolist() == [1]  # 9,600 sq ft lot, no setbacks: whole lot


def test_baseline_build_reads_a_quoted_use_table_and_the_definition_quote() -> None:
    quoted = {"status": "cited", "value": "true", "section": "Table V-1",
              "url": URL, "access_date": dt.date(2026, 11, 15),
              "note": 'Quote: "Single-family dwelling P"'}  # fmt: skip
    d = zr.District.model_validate(_district(sf_detached_by_right=quoted))
    got = district_values(d, "mixed")["sf_detached_by_right"]
    assert got["value"] is True and got["source"]["kind"] == "citation"
    one = {"status": "cited", "value": "1", "number": 1.0, "section": "Sec. 1",
           "url": URL, "access_date": dt.date(2026, 11, 15),
           "note": 'Sec. 1: "Single-family dwelling means a detached residential '
                   'building"'}  # fmt: skip
    d = zr.District.model_validate(_district(max_units_by_right=one))
    got = district_values(d, "single_family")["sf_detached_by_right"]
    assert got["value"] is True and got["source"]["kind"] == "derived"
    d = zr.District.model_validate(_district())
    got = district_values(d, "single_family")["sf_detached_by_right"]
    assert got["value"] is None and got["source"]["kind"] == "not_found"


@pytest.mark.parametrize("value", ["yes", "1"])
def test_a_by_right_sf_field_must_say_true_or_false(value: str) -> None:
    bad = {"status": "cited", "value": value, "section": "S", "url": URL,
           "access_date": dt.date(2026, 11, 15), "note": 'Quote: "x"'}  # fmt: skip
    with pytest.raises(ValueError):
        zr.District.model_validate(_district(sf_detached_by_right=bad))


def test_a_not_found_height_never_makes_the_one_story_house_missing() -> None:
    # The house is one story whatever the district's height limit, so a NOT FOUND
    # height cannot bind it (lead rule: only a value that can bind keeps it missing).
    nf = {"value": None, "source": {"kind": "not_found", "note": "NOT FOUND: planted"}}
    e, _, _ = _elig(YES, height_max_stories=nf)
    assert e.status[0] == "eligible"
    town, _, _ = _elig(YES, height_max_stories=nf)
    assert "height" not in " ".join(town.missing[0])


def test_a_lot_below_min_lot_with_not_found_coverage_names_the_minimum_lot() -> None:
    # WP2b FIX (checker 4): the reason names the minimum lot area, not coverage 1.
    nf = {"value": None, "source": {"kind": "not_found", "note": "NOT FOUND: planted"}}
    lot = {"value": 20000.0, "source": SRC | {"note": "min lot 20,000 sq ft"}}
    e, r, table = _elig(YES, lot_coverage_max=nf, min_lot_area=lot)
    after = cannot_bind(SFD, e, r.today, table, params())
    assert after.status[0] == "eligible"
    assert "below the cited minimum lot area" in after.reason[0]
    assert "coverage 1" not in after.reason[0]


def test_a_fallback_parcel_does_not_take_the_class_picks_minimum_lot() -> None:
    # WP2b FIX (checker 2): the minimum lot area is own-district only (like the
    # setbacks); a parcel on the class pick of another district gets none.
    t = _code_table([_row(YES)])
    data = t.model_dump(mode="json")
    data["rows"][0]["min_lot_area"] = {"value": 20000.0, "source": SRC | {"note": "x"}}
    t = type(t).model_validate(data)
    table = coded(
        {"zoning_class": "mixed", "place_geoid": "1200001", "zoning_code": "AU9"},
        {"zoning_class": "mixed", "place_geoid": "1200001", "zoning_code": "AX"},
    )
    r = resolve(None, t, table)
    assert r.today["min_lot_area_sqft"][0] == 20000.0  # U9's own parcel
    assert np.isnan(r.today["min_lot_area_sqft"][1])  # AX takes the pick: none


def test_the_definition_derivation_needs_a_cap_of_exactly_one() -> None:
    # WP2b FIX (checker 2): a single-family definition quote beside a cap of 2 is
    # not a one-dwelling district, so no by-right permission is derived.
    two = {"status": "cited", "value": "2", "number": 2.0, "section": "Sec. 1",
           "url": URL, "access_date": dt.date(2026, 11, 15),
           "note": 'Sec. 1: "Single-family dwelling means a detached '
                   'building"'}  # fmt: skip
    d = zr.District.model_validate(_district(max_units_by_right=two))
    got = district_values(d, "single_family")["sf_detached_by_right"]
    assert got["value"] is None and got["source"]["kind"] == "not_found"
