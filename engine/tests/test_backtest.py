# These tests check the backtest: the engine's today-side annual permits against the
# Census permits observed in the same counties over the backtest window.
# Session 06 WP3 made them; a three-county duckdb fixture holds hand-computed means.
from pathlib import Path
from typing import Any

import duckdb
import pytest
import yaml
from b2p.assumptions import CALIBRATION_KEYS, load_assumptions
from b2p.backtest import STRUCTURES, backtest, backtest_window, observed_permits
from b2p.manifests import Level

DEFAULT = Path(__file__).parents[2] / "assumptions" / "fl-2026q3.yaml"
FIPS = ["12001", "12003", "12005"]
HORIZON = 5
LABEL = "Alachua sample"
# (year, county, structure, units). 12001 has 2015 and 2016 (totals 200 and 400, mean
# 300), plus rows outside the 2015-2016 window; 12003 has 2016 only (mean 60); 12005
# has none; 12007 is not asked for.
ROWS = [
    (2014, "12001", "1-unit", 9999),
    (2015, "12001", "1-unit", 100),
    (2015, "12001", "2-units", 10),
    (2015, "12001", "3-4 units", 0),
    (2015, "12001", "5+ units", 90),
    (2016, "12001", "1-unit", 150),
    (2016, "12001", "2-units", 0),
    (2016, "12001", "3-4 units", 0),
    (2016, "12001", "5+ units", 250),
    (2017, "12001", "5+ units", 7777),
    (2016, "12003", "1-unit", 60),
    (2016, "12007", "1-unit", 5),
]


@pytest.fixture
def con() -> duckdb.DuckDBPyConnection:
    c = duckdb.connect()
    c.execute(
        "CREATE TABLE permits (year SMALLINT, county_fips VARCHAR, "
        "county_name VARCHAR, structure VARCHAR, units BIGINT)"
    )
    c.executemany(
        "INSERT INTO permits VALUES (?, ?, 'Synthetic', ?, ?)",
        [list(r) for r in ROWS],
    )
    return c


def modeled(**override: Level | None) -> dict[str, Level | None]:
    base: dict[str, Level | None] = {
        # Annual median 360 (p10 200, p90 500) against observed 300.
        "12001": Level(median=1800.0, p10=1000.0, p90=2500.0),
        # Annual median 30 against observed 60.
        "12003": Level(median=150.0, p10=100.0, p90=200.0),
        "12005": Level(median=50.0, p10=25.0, p90=75.0),
    }
    base.update(override)
    return base


def run(con: duckdb.DuckDBPyConnection, **override: Level | None) -> dict[str, Any]:
    observed = observed_permits(con, FIPS, 2015, 2016)
    return backtest(modeled(**override), HORIZON, observed, 2015, 2016, LABEL)


def row(result: dict[str, Any], fips: str) -> dict[str, Any]:
    found: dict[str, Any] = next(
        c for c in result["counties"] if c["county_fips"] == fips
    )
    return found


def test_observed_mean_is_the_mean_over_the_years_present(
    con: duckdb.DuckDBPyConnection,
) -> None:
    result = run(con)
    assert row(result, "12001")["observed_annual_mean"] == pytest.approx(300.0)
    assert row(result, "12001")["years_observed"] == 2
    assert row(result, "12003")["observed_annual_mean"] == pytest.approx(60.0)
    assert row(result, "12003")["years_observed"] == 1


def test_county_error_and_percent_error_on_three_counties(
    con: duckdb.DuckDBPyConnection,
) -> None:
    result = run(con)
    a = row(result, "12001")
    assert a["modeled_annual"] == pytest.approx(
        {"median": 360.0, "p10": 200.0, "p90": 500.0}
    )
    assert a["error"] == pytest.approx(60.0)
    assert a["pct_error"] == pytest.approx(20.0)
    assert a["abs_pct_error"] == pytest.approx(20.0)
    assert a["reason"] is None
    b = row(result, "12003")
    assert b["error"] == pytest.approx(-30.0)
    assert b["pct_error"] == pytest.approx(-50.0)
    assert b["abs_pct_error"] == pytest.approx(50.0)
    assert [c["county_fips"] for c in result["counties"]] == FIPS


def test_state_error_sums_counties_with_both_sides(
    con: duckdb.DuckDBPyConnection,
) -> None:
    state = run(con)["state"]
    assert state["counties_compared"] == 2
    assert state["modeled_annual_median"] == pytest.approx(390.0)
    assert state["observed_annual_mean"] == pytest.approx(360.0)
    assert state["error"] == pytest.approx(30.0)
    assert state["pct_error"] == pytest.approx(100 * 30.0 / 360.0)


def test_mean_absolute_percent_error_over_compared_counties(
    con: duckdb.DuckDBPyConnection,
) -> None:
    assert run(con)["state"]["mean_abs_pct_error"] == pytest.approx(35.0)


def test_a_county_without_estimate_has_null_error_and_reason(
    con: duckdb.DuckDBPyConnection,
) -> None:
    result = run(con, **{"12003": None})
    b = row(result, "12003")
    assert b["modeled_annual"] is None
    assert b["observed_annual_mean"] == pytest.approx(60.0)
    assert (b["error"], b["pct_error"], b["abs_pct_error"]) == (None, None, None)
    assert b["reason"] == "no estimate"
    assert result["state"]["counties_compared"] == 1
    assert result["state"]["mean_abs_pct_error"] == pytest.approx(20.0)


def test_a_county_without_observed_permits_has_null_error_and_reason(
    con: duckdb.DuckDBPyConnection,
) -> None:
    c = row(run(con), "12005")
    assert c["modeled_annual"] == pytest.approx(
        {"median": 10.0, "p10": 5.0, "p90": 15.0}
    )
    assert c["observed_annual_mean"] is None
    assert c["years_observed"] == 0
    assert (c["error"], c["pct_error"], c["abs_pct_error"]) == (None, None, None)
    assert c["reason"] == "no observed permits"


def test_a_county_whose_observed_mean_is_zero_has_no_percent_error() -> None:
    observed = {"12001": {2015: {s: 0 for s in STRUCTURES}}}
    level = Level(median=10.0, p10=5.0, p90=15.0)
    result = backtest({"12001": level}, HORIZON, observed, 2015, 2015, LABEL)
    a = result["counties"][0]
    assert a["error"] == pytest.approx(2.0)
    assert (a["pct_error"], a["abs_pct_error"]) == (None, None)
    assert a["reason"] == "observed mean is zero"
    assert result["state"]["counties_compared"] == 0
    assert result["state"]["pct_error"] is None
    assert result["state"]["mean_abs_pct_error"] is None


def test_no_county_compared_gives_null_state_figures() -> None:
    result = backtest({"12001": None}, HORIZON, {}, 2015, 2016, LABEL)
    state = result["state"]
    assert state["counties_compared"] == 0
    assert state["modeled_annual_median"] is None
    assert state["observed_annual_mean"] is None
    assert state["error"] is None
    assert state["pct_error"] is None
    assert state["mean_abs_pct_error"] is None


def test_years_outside_the_window_are_ignored(
    con: duckdb.DuckDBPyConnection,
) -> None:
    observed = observed_permits(con, FIPS, 2015, 2016)
    assert sorted(observed["12001"]) == [2015, 2016]
    assert "12007" not in observed
    assert "12005" not in observed
    late = observed_permits(con, ["12001"], 2017, 2017)
    assert late == {"12001": {2017: {"5+ units": 7777}}}


def test_observed_by_structure_mean_keeps_the_four_structures(
    con: duckdb.DuckDBPyConnection,
) -> None:
    result = run(con)
    assert row(result, "12001")["observed_by_structure_mean"] == pytest.approx(
        {"1-unit": 125.0, "2-units": 5.0, "3-4 units": 0.0, "5+ units": 170.0}
    )
    assert row(result, "12003")["observed_by_structure_mean"] == pytest.approx(
        {"1-unit": 60.0, "2-units": 0.0, "3-4 units": 0.0, "5+ units": 0.0}
    )
    assert row(result, "12005")["observed_by_structure_mean"] is None


def test_the_result_carries_the_sample_label(
    con: duckdb.DuckDBPyConnection,
) -> None:
    result = run(con)
    assert result["label"] == LABEL
    assert result["years"] == [2015, 2016]
    assert result["metric"] == "permits_authorized"
    assert "no default is tuned" in result["note"]


@pytest.mark.parametrize("metric", ["stock", "completions"])
def test_a_run_whose_metric_is_not_permits_is_not_compared(
    con: duckdb.DuckDBPyConnection, metric: str
) -> None:
    observed = observed_permits(con, FIPS, 2015, 2016)
    result = backtest(modeled(), HORIZON, observed, 2015, 2016, LABEL, metric=metric)
    assert result["metric"] == metric
    reason = f"run metric is {metric}; the backtest needs permits_authorized"
    for county in result["counties"]:
        assert county["error"] is None and county["pct_error"] is None
        assert county["abs_pct_error"] is None
        assert county["reason"] == reason
    assert row(result, "12001")["observed_annual_mean"] == pytest.approx(300.0)
    assert result["state"]["counties_compared"] == 0
    assert result["state"]["pct_error"] is None


def test_a_bad_window_or_horizon_is_refused() -> None:
    with pytest.raises(ValueError, match="first year 2016 is after last year 2015"):
        backtest({}, HORIZON, {}, 2016, 2015, LABEL)
    with pytest.raises(ValueError, match="horizon must be at least 1"):
        backtest({}, 0, {}, 2015, 2016, LABEL)


def test_backtest_window_reads_the_two_editable_keys() -> None:
    s = load_assumptions(DEFAULT)
    assert set(CALIBRATION_KEYS) == {"backtest_first_year", "backtest_last_year"}
    assert backtest_window(s) == (2015, 2025)
    by_key = {a.key: a for a in s.assumptions}
    for key in CALIBRATION_KEYS:
        assert by_key[key].distribution.kind == "fixed"
        assert by_key[key].source.kind == "estimate"
        assert by_key[key].step == "take_up"


def edited(tmp_path: Path, **values: object) -> Path:
    data = yaml.safe_load(DEFAULT.read_text(encoding="utf-8"))
    for item in data["assumptions"]:
        if item["key"] in values:
            item["value"] = values[item["key"]]
    path = tmp_path / "set.yaml"
    path.write_text(yaml.safe_dump(data, sort_keys=False), encoding="utf-8")
    return path


def test_a_reviewer_window_with_first_after_last_is_refused_naming_the_key(
    tmp_path: Path,
) -> None:
    s = load_assumptions(edited(tmp_path, backtest_first_year=2026))
    with pytest.raises(ValueError, match="backtest_first_year"):
        backtest_window(s)


def test_a_reviewer_window_with_a_fractional_year_is_refused_naming_the_key(
    tmp_path: Path,
) -> None:
    s = load_assumptions(edited(tmp_path, backtest_last_year=2024.5))
    with pytest.raises(ValueError, match="backtest_last_year"):
        backtest_window(s)
