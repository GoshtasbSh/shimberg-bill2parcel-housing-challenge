"""These tests check the D-1.20 not_found fallback of b2p.fees (Step 2 session C, team
lead 2026-11-28, plan question 4 (b)): a not_found part takes the state same-purpose
median of the found rows of the state layer, labelled estimate with presence unknown
and its p10 to p90 kept, only when the found rows come from two counties or more; a
one-county layer (Alachua today) keeps every not_found part missing, so its fees are
unchanged. Every fee row here is synthetic, never a real amount.
"""

import numpy as np
import pyarrow as pa
import pytest
from b2p.fees import FeeRows, fee_context, resolve, state_fallback

NAMES = ("county_fips", "applies_in", "place_geoid", "jurisdiction", "category",
         "housing_type", "status", "amount", "basis", "tiers")  # fmt: skip


def rows(*items: tuple) -> FeeRows:
    return FeeRows.from_columns({n: [r[i] for r in items] for i, n in enumerate(NAMES)})


# found parks fees per unit in three counties (sf type), a per-sq-ft one included;
# county 12007 lists parks as not_found and fire as found
STATE = rows(
    ("12001", "unincorporated", None, "Syn A", "parks", "sf", "found", 1000.0,
     "per_unit", ""),
    ("12003", "unincorporated", None, "Syn B", "parks", "sf", "found", 2.0,
     "per_sqft", "residential cap 4,500 ft2"),
    ("12005", "unincorporated", None, "Syn C", "parks", "sf", "found", 4000.0,
     "per_unit", ""),
    ("12005", "unincorporated", None, "Syn C", "water", "sf", "found", 9000.0,
     "per_unit", ""),
    ("12007", "unincorporated", None, "Syn D", "parks", "sf", "not_found", None,
     None, ""),
    ("12007", "unincorporated", None, "Syn D", "water", "sf", "not_found", None,
     None, ""),
    ("12007", "unincorporated", None, "Syn D", "fire", "sf", "found", 300.0,
     "per_unit", ""),
)  # fmt: skip


def own(fips: str) -> FeeRows:
    idx = [i for i, c in enumerate(STATE.county_fips) if c == fips]
    return FeeRows.from_columns({n: [getattr(STATE, n)[i] for i in idx] for n in NAMES})


def ctx(fips: str, state: FeeRows | None) -> object:
    table = pa.table({"county_fips": [fips], "place_geoid": [""]})
    return fee_context(table, own(fips), fee_types={"duplex": "sf"},
                       state_rows=state)  # fmt: skip


def test_the_state_median_is_per_unit_at_the_option_size() -> None:
    fb = state_fallback(STATE, "duplex", "sf", 1500.0, {})
    assert set(fb) == {"parks"}
    p = fb["parks"]  # 1000, 2 x 1500 = 3000, 4000
    assert (p.median, p.rows, p.counties) == (3000.0, 3, 3)
    assert p.p10 == pytest.approx(np.percentile([1000, 3000, 4000], 10))
    assert p.p90 == pytest.approx(np.percentile([1000, 3000, 4000], 90))
    assert "fire" not in fb  # found in one county only: no state median


def test_a_not_found_part_takes_the_median_labelled_and_incomplete() -> None:
    got = resolve(ctx("12007", STATE), "duplex", 1500.0)  # type: ignore[arg-type]
    assert got.per_unit[0] == 300.0  # found fire only
    assert got.estimate_per_unit[0] == 3000.0 and got.estimated[0]
    assert got.estimate_low[0] < 3000.0 < got.estimate_high[0]
    assert not got.complete[0]
    text = got.missing_texts[got.missing[0]]
    assert "Syn D parks: not_found, state median estimate $3,000 per unit" in text
    assert "presence unknown" in text and "3 rows of 3 counties" in text


def test_utility_charges_never_take_a_fallback() -> None:
    got = resolve(ctx("12007", STATE), "duplex", 1500.0)  # type: ignore[arg-type]
    assert got.utility_per_unit[0] == 0.0 and not got.utility_complete[0]


def test_without_the_state_layer_not_found_stays_missing() -> None:
    a = resolve(ctx("12007", None), "duplex", 1500.0)  # type: ignore[arg-type]
    assert a.estimate_per_unit[0] == 0.0 and not a.estimated[0]
    assert a.missing_texts[a.missing[0]].startswith("Syn D parks: not_found")


def test_a_one_county_layer_changes_nothing() -> None:
    one = rows(
        ("12001", "unincorporated", None, "Syn A", "parks", "sf", "found", 1000.0,
         "per_unit", ""),
        ("12001", "countywide", None, "Syn S", "school", "sf", "not_found", None,
         None, ""),
    )  # fmt: skip
    table = pa.table({"county_fips": ["12001"], "place_geoid": [""]})
    kw = {"fee_types": {"duplex": "sf"}}
    a = resolve(fee_context(table, one, **kw), "duplex", 1500.0)  # type: ignore[arg-type]
    with_state = fee_context(table, one, state_rows=one, **kw)  # type: ignore[arg-type]
    b = resolve(with_state, "duplex", 1500.0)
    assert np.array_equal(a.per_unit, b.per_unit)
    assert np.array_equal(a.complete, b.complete)
    assert a.missing_texts == b.missing_texts and not b.estimated.any()


def test_a_county_with_no_row_takes_the_state_median_of_county_totals() -> None:
    # team lead 2026-12-03: totals per county (utilities apart) at 1500 sq ft:
    # 12001 1000, 12003 3000, 12005 4000, 12007 300 (fire; not_found parks skipped)
    from b2p.fees import state_total_fallback

    tot = state_total_fallback(STATE, "duplex", "sf", 1500.0, {})
    assert tot is not None and tot.counties == 4
    assert tot.median == float(np.median([1000.0, 3000.0, 4000.0, 300.0]))
    got = resolve(ctx("12077", STATE), "duplex", 1500.0)  # type: ignore[arg-type]
    assert got.per_unit[0] == 0.0 and got.estimated[0]
    assert got.estimate_per_unit[0] == tot.median
    assert got.estimate_low[0] == tot.p10 and got.estimate_high[0] == tot.p90
    assert not got.complete[0]
    text = got.missing_texts[got.missing[0]]
    assert "state median of county totals estimate" in text and "4 counties" in text


def test_a_county_with_rows_never_takes_the_total_fallback() -> None:
    got = resolve(ctx("12007", STATE), "duplex", 1500.0)  # type: ignore[arg-type]
    text = got.missing_texts[got.missing[0]]
    assert "county totals" not in text  # its own rows and the parks median only
    none = resolve(ctx("12077", None), "duplex", 1500.0)  # type: ignore[arg-type]
    assert not none.estimated[0]  # no state layer: no estimate
