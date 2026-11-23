"""Tests that the uncapped supply line names the run's own metric and horizon (lead
2026-11-22, low): b2p.figure.uncapped_line takes the unit from the row's metric, never
a fixed "five-year homes", and the run summary passes it. Session V28b made them;
every number here is planted test data."""

from b2p import runs
from b2p.figure import metric_unit, uncapped_line

BAND = {"median": 100.0, "p10": 50.0, "p90": 150.0}


def test_the_unit_follows_the_metric_and_the_horizon() -> None:
    assert metric_unit("permits_authorized", 5) == "homes permitted in five years"
    assert metric_unit("completions", 10) == "homes completed in ten years"
    line = uncapped_line(BAND, BAND, BAND, metric_unit("completions", 5))
    assert "homes completed in five years" in line
    assert "five-year homes" not in line


def test_the_summary_line_takes_the_run_metric() -> None:
    row = {
        "scenario": "a", "median": 1.0, "p10": 0.0, "p90": 2.0, "demand_limited": True,
        "demand_limited_label": "demand-limited: planted", "uncapped_delta": BAND,
        "uncapped_bill": BAND, "uncapped_today": BAND,
    }  # fmt: skip
    lines = runs.summary_lines([row], None, None, "permits_authorized")
    line = next(x for x in lines if "uncapped supply potential" in x)
    assert "homes permitted in five years" in line
    assert "five-year homes" not in line
