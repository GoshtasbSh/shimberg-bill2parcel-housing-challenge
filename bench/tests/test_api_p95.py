"""Tests for the API read p95 harness: percentiles, the idle-to-busy ratio against the
N7 threshold, the not-judged stamp and refusals of empty or bad samples.

Session V25 made them (BN-3). The timed run itself is by hand, not in the test run.
"""

from __future__ import annotations

import math

import pytest

from bench import api_p95


def test_percentile_is_nearest_rank_on_sorted_values() -> None:
    values = [5.0, 1.0, 3.0, 2.0, 4.0]
    assert api_p95.pct(values, 0.5) == 3.0
    assert api_p95.pct(values, 0.95) == 5.0
    assert api_p95.pct(values, 0.0) == 1.0


def test_summary_gives_each_phase_and_the_ratio_to_idle() -> None:
    idle = [0.001] * 95 + [0.002] * 5
    busy = [0.001] * 90 + [0.003] * 10
    out = api_p95.summarize({"idle": idle, "run": busy}, load=3.2)
    assert out["phases"]["idle"]["p95_ms"] == pytest.approx(1.0)
    assert out["phases"]["run"]["p95_ms"] == pytest.approx(3.0)
    assert out["phases"]["run"]["ratio_to_idle"] == pytest.approx(3.0)
    assert out["phases"]["run"]["within"] is False
    assert out["ratio_max"] == api_p95.RATIO_MAX == 1.25
    assert out["judged"] is False
    assert out["label"] == "synthetic"
    assert out["load"] == 3.2


def test_a_busy_phase_within_the_ratio_is_marked_within() -> None:
    out = api_p95.summarize({"idle": [0.002] * 20, "live": [0.0024] * 20}, load=1.0)
    assert out["phases"]["live"]["ratio_to_idle"] == pytest.approx(1.2)
    assert out["phases"]["live"]["within"] is True
    assert "ratio_to_idle" not in out["phases"]["idle"]


@pytest.mark.parametrize(
    "phases",
    [
        {"run": [0.001]},
        {"idle": [], "run": [0.001]},
        {"idle": [0.001], "run": []},
        {"idle": [0.001, math.nan], "run": [0.001]},
        {"idle": [0.001, -1.0], "run": [0.001]},
    ],
)
def test_empty_missing_or_bad_samples_are_refused(
    phases: dict[str, list[float]],
) -> None:
    with pytest.raises(ValueError):
        api_p95.summarize(phases, load=1.0)


def test_the_stub_live_load_is_labelled_a_stub() -> None:
    assert "stub" in api_p95.LIVE_NOTE
    assert "h_evaluate" in api_p95.SPIN
