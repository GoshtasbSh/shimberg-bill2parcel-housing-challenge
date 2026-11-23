"""V20-overlap (lead, 2026-11-22): the Session 06 permits comparison of b2p calibrate
never counts a BPS year inside the run's demand ceiling window as out-of-sample.

The run's today side is capped by a ceiling floored at the observed permits of its
window (D-1.14, 2021-2025 for the forward Alachua run), so those years shaped the
modeled level and cannot also test it. They are left out of the observed mean and
listed. Synthetic stores; every number is illustrative.
"""

from __future__ import annotations

from typing import Any

import duckdb
import pytest
from b2p import calibrate, runs
from b2p.backtest import backtest, observed_permits
from b2p.manifests import Level
from tests.test_v20_ceiling_floor import FIPS, _store

LEVEL = Level(median=1000.0, p10=500.0, p90=1500.0)  # 200 a year over 5 years
# 2015-2019 at 100 a year, 2020-2024 at 300 a year
PER_YEAR = {
    **{y: 100 for y in range(2015, 2020)},
    **{y: 300 for y in range(2020, 2025)},
}


def _row(result: dict[str, Any]) -> dict[str, Any]:
    found: dict[str, Any] = result["counties"][0]
    return found


def _observed(first: int = 2015, last: int = 2024) -> dict:
    con = _store(PER_YEAR)
    try:
        return observed_permits(con, [FIPS], first, last)
    finally:
        con.close()


def test_years_inside_the_ceiling_window_leave_the_observed_mean() -> None:
    got = backtest(
        {FIPS: LEVEL}, 5, _observed(), 2015, 2024, "Alachua sample",
        ceiling_windows={FIPS: (2020, 2024)},
    )  # fmt: skip
    row = _row(got)
    assert row["observed_annual_mean"] == pytest.approx(100.0)
    assert row["years_observed"] == 5
    assert row["years_excluded"] == [2020, 2021, 2022, 2023, 2024]
    assert row["ceiling_window"] == [2020, 2024]
    assert row["error"] == pytest.approx(100.0)
    assert got["state"]["observed_annual_mean"] == pytest.approx(100.0)
    assert "ceiling window" in got["note"]


def test_no_ceiling_window_keeps_every_year() -> None:
    got = backtest({FIPS: LEVEL}, 5, _observed(), 2015, 2024, "Alachua sample")
    row = _row(got)
    assert row["observed_annual_mean"] == pytest.approx(200.0)
    assert row["years_excluded"] == []
    assert row["ceiling_window"] is None


def test_a_window_wholly_inside_the_ceiling_window_compares_nothing() -> None:
    got = backtest(
        {FIPS: LEVEL}, 5, _observed(2020, 2024), 2020, 2024, "Alachua sample",
        ceiling_windows={FIPS: (2020, 2024)},
    )  # fmt: skip
    row = _row(got)
    assert row["error"] is None and row["pct_error"] is None
    assert row["observed_annual_mean"] is None
    assert "ceiling window" in row["reason"]
    assert got["state"]["counties_compared"] == 0


def test_calibrate_reads_the_runs_ceiling_windows_from_the_store() -> None:
    con = _store(PER_YEAR)
    try:
        found = runs.ceiling_bases(None, [FIPS], con=con)  # type: ignore[arg-type]
        got = calibrate.ceiling_windows(con, [FIPS], runs.ceiling_input_of(found))
    finally:
        con.close()
    assert got == {FIPS: (2020, 2024)}


def test_calibrate_refuses_a_store_whose_ceiling_changed_since_the_run() -> None:
    con = _store(PER_YEAR)
    stale = runs.ceiling_input_of({})  # the run recorded no ceiling
    try:
        with pytest.raises(calibrate.CalibrateError, match="ceiling"):
            calibrate.ceiling_windows(con, [FIPS], stale)
    finally:
        con.close()


def test_a_run_without_a_ceilings_input_excludes_nothing() -> None:
    con = duckdb.connect(":memory:")
    try:
        assert calibrate.ceiling_windows(con, [FIPS], None) == {}
    finally:
        con.close()
