# These tests check the "NOT FOUND, cannot bind" rule (V11e WP1 FIX, lead decision
# 2026-11-15): an option whose only NOT FOUND values are upper bounds (lot coverage,
# height) and whose envelope at the most permissive value (coverage 1, no height
# limit) is still below its minimum units is eligible with 0 units, never missing,
# and nothing is filled. Session V11e made them; parcels and values are synthetic
# (the class_baseline fixture: mixed has coverage NOT FOUND, other has the cap NOT
# FOUND).
import numpy as np
from b2p.eligibility import eligibility
from b2p.envelope import LIMITS, cannot_bind, fit
from b2p.scenario import resolve
from test_eligibility import baseline, parcels
from test_not_found_missing import params, switched

NOTE = "NOT FOUND, cannot bind"


def _run(option: str, *rows: dict) -> tuple:
    table = parcels(*rows)
    r = resolve(None, baseline(), table)
    e = eligibility(r, table, "today", switched(True))[option]
    after = cannot_bind(option, e, r.today, table, params())
    return table, r, e, after


def test_a_coverage_not_found_that_cannot_bind_leaves_a_known_zero() -> None:
    # Mixed: 435.6 sq ft per unit; 600 sq ft lot: floor(600 / 435.6) = 1 < 2 for a
    # duplex at any coverage or height.
    table, r, before, after = _run(
        "duplex", {"zoning_class": "mixed", "lot_sqft": 600.0}
    )
    assert before.status[0] == "missing_inputs"
    assert after.status[0] == "eligible" and after.eligible[0]
    assert after.reason[0].startswith(NOTE)
    assert "lot_coverage_max" in after.reason[0]
    assert after.missing[0] == () and after.missing_bits[0] == 0
    out = fit("duplex", r.today, table, params())
    assert out.units.tolist() == [0]
    assert LIMITS[out.limit[0]] == "below_min"
    assert np.isnan(r.today["lot_coverage_max"][0])  # never filled


def test_a_coverage_not_found_that_can_bind_stays_missing() -> None:
    # 9,600 sq ft: density 22, option maximum 2, so coverage decides 2 or fewer.
    _, _, _, after = _run("duplex", {"zoning_class": "mixed", "lot_sqft": 9600.0})
    assert after.status[0] == "missing_inputs"
    assert "baseline lot_coverage_max NOT FOUND (mixed)" in after.missing[0]


def test_a_not_found_cap_or_density_always_stays_missing() -> None:
    _, _, before, after = _run("duplex", {"zoning_class": "other", "lot_sqft": 600.0})
    assert before.status[0] == "missing_inputs"
    assert after.status[0] == "missing_inputs"
    assert after.missing[0] == before.missing[0]


def test_a_missing_parcel_input_beside_the_coverage_stays_missing() -> None:
    row = {"zoning_class": "mixed", "lot_sqft": 600.0, "rent_2br": None}
    _, _, before, after = _run("duplex", row)
    assert before.status[0] == "missing_inputs"
    assert after.status[0] == "missing_inputs"


def test_rows_that_were_not_missing_are_untouched() -> None:
    rows = ({"zoning_class": "single_family"}, {"zoning_class": "multifamily"})
    _, _, before, after = _run("duplex", *rows)
    assert after.status.tolist() == before.status.tolist()
    assert list(after.reason) == list(before.reason)


def test_a_no_stop_transit_row_says_the_stop_not_the_envelope_gives_zero() -> None:
    # WP3a FIX (checker item 3): today has no transit rule, so no stop is near; the
    # reason names the stop distance, not a unit minimum.
    row = {"zoning_class": "mixed", "lot_sqft": 600.0}
    _, _, before, after = _run("transit_multifamily", row)
    assert before.status[0] == "missing_inputs"
    assert after.status[0] == "eligible"
    assert "no transit stop within the rule distance" in after.reason[0]
    assert "below the minimum" not in after.reason[0]
