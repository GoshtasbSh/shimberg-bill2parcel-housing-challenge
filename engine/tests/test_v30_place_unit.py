"""Tests of the place rollup unit the app reads (A2-10 UI, V30 carryover after V23):
per county and scenario, each place's bill minus today paired by draw, unincorporated
land, the county's new-plat line and the county total, which equals the run's county
outcome per draw. Session V30 made them; every number is planted test data."""

import numpy as np
import pyarrow as pa
import pytest
from b2p import places

DRAWS = 4


def table(rows: list[tuple[str, str, str, str, list[float], float]]) -> pa.Table:
    flat = pa.array([v for r in rows for v in r[4]], pa.float64())
    units = pa.FixedSizeListArray.from_arrays(flat, DRAWS)
    zeros = pa.FixedSizeListArray.from_arrays(
        pa.array([0.0] * DRAWS * len(rows)), DRAWS
    )
    return pa.table(
        {
            "county_fips": [r[0] for r in rows],
            "scenario": [r[1] for r in rows],
            "side": [r[2] for r in rows],
            "place": [r[3] for r in rows],
            "units": units,
            "adu": zeros,
            "new_plat": pa.array([r[5] for r in rows], pa.float64()),
        }
    )


# Shared today (scenario "today"), one bill scenario; places A and B and unincorporated.
ROWS = [
    ("12001", "today", "today", "A", [10, 10, 10, 10], 2.0),
    ("12001", "today", "today", "B", [5, 5, 5, 5], 2.0),
    ("12001", "today", "today", "", [1, 1, 1, 1], 2.0),
    ("12001", "bill1", "bill", "A", [14, 12, 20, 10], 3.0),
    ("12001", "bill1", "bill", "B", [5, 9, 5, 6], 3.0),
    ("12001", "bill1", "bill", "", [1, 2, 1, 1], 3.0),
]
NAMES = {"A": "Alpha (synthetic)", "B": "Beta (synthetic)"}


def band(x: list[float]) -> tuple[float, float, float]:
    q = np.maximum.accumulate(np.percentile(np.asarray(x, float), [10, 50, 90]))
    return float(q[1]), float(q[0]), float(q[2])


def test_each_place_is_its_bill_minus_today_paired_by_draw() -> None:
    unit = places.place_unit(table(ROWS), NAMES, "h" * 64)
    (c,) = unit["counties"]
    assert (c["county_fips"], c["scenario"]) == ("12001", "bill1")
    by = {p["place"]: p for p in c["places"]}
    assert list(by) == ["A", "B"]  # named places, unincorporated apart
    a = by["A"]
    assert a["name"] == "Alpha (synthetic)"
    assert (a["median"], a["p10"], a["p90"]) == band([4, 2, 10, 0])
    assert c["unincorporated"]["median"] == band([0, 1, 0, 0])[0]
    # The county's new-plat line: bill 3 minus today 2, the same in every draw.
    assert (c["new_plat"]["median"], c["new_plat"]["p10"]) == (1.0, 1.0)


def test_the_county_total_is_the_per_draw_sum_and_matches_the_run() -> None:
    per_draw = [4 + 0 + 0 + 1, 2 + 4 + 1 + 1, 10 + 0 + 0 + 1, 0 + 1 + 0 + 1]
    unit = places.place_unit(
        table(ROWS), NAMES, "h" * 64,
        county_diff={("bill1", "12001"): np.asarray(per_draw, float)},
    )  # fmt: skip
    (c,) = unit["counties"]
    assert (c["county"]["median"], c["county"]["p10"], c["county"]["p90"]) == band(
        per_draw
    )
    assert c["matches_county"] is True
    off = places.place_unit(
        table(ROWS), NAMES, "h" * 64,
        county_diff={("bill1", "12001"): np.asarray(per_draw, float) + 1.0},
    )  # fmt: skip
    assert off["counties"][0]["matches_county"] is False
    # Without the run's county draws the check is not made, never assumed.
    assert (
        places.place_unit(table(ROWS), NAMES, "h" * 64)["counties"][0]["matches_county"]
        is None
    )


def test_an_unnamed_place_has_no_name_and_a_missing_today_counts_zero() -> None:
    rows = [*ROWS, ("12001", "bill1", "bill", "C", [2, 2, 2, 2], 3.0)]
    unit = places.place_unit(table(rows), NAMES, "h" * 64)
    c = {p["place"]: p for p in unit["counties"][0]["places"]}["C"]
    assert c["name"] is None and c["median"] == 2.0


def test_a_scenario_with_its_own_today_pairs_with_that_today() -> None:
    rows = [
        *ROWS,
        ("12001", "bill1", "today", "A", [14, 12, 20, 10], 3.0),
        ("12001", "bill1", "today", "B", [5, 9, 5, 6], 3.0),
        ("12001", "bill1", "today", "", [1, 2, 1, 1], 3.0),
    ]
    (c,) = places.place_unit(table(rows), NAMES, "h" * 64)["counties"]
    assert all(p["median"] == 0.0 for p in c["places"])


def test_the_unit_refuses_a_table_without_the_place_columns() -> None:
    with pytest.raises(ValueError, match="columns"):
        places.place_unit(pa.table({"x": [1]}), {}, "h" * 64)


def test_rows_with_different_draw_counts_are_refused_with_a_clear_message() -> None:
    t = table(ROWS)
    short = pa.FixedSizeListArray.from_arrays(pa.array([1.0, 2.0]), 2)
    bad = pa.table(
        {
            "county_fips": ["12001"], "scenario": ["bill1"], "side": ["bill"],
            "place": ["Z"], "units": short, "adu": short, "new_plat": [0.0],
        }
    )  # fmt: skip
    mixed = pa.concat_tables([t, bad], promote_options="permissive")
    with pytest.raises(ValueError, match="draws"):
        places.place_unit(mixed, NAMES, "h" * 64)


def test_a_county_outcome_of_another_length_is_refused() -> None:
    with pytest.raises(ValueError, match="draws"):
        places.place_unit(
            table(ROWS), NAMES, "h" * 64, county_diff={("bill1", "12001"): np.zeros(3)}
        )
