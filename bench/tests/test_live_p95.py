"""Tests of the lever slider bench summary (bench/live_p95.py). Session V25 wrote them
(WP2): each phase's p95 is checked against the 150 ms D-4.6 target, the bake wall
against the declared 3 min estimate, and every number is labelled not judged.
"""

import pytest

from bench import live_p95


def test_the_summary_checks_each_p95_and_the_bake_wall() -> None:
    out = live_p95.summarize(
        {"saved_read": [0.001] * 20, "live_evaluate": [0.1] * 8 + [4.5] * 2},
        bake_wall_s=200.0,
        load=7.0,
    )
    assert out["saved_read"]["within_150ms"] is True
    assert out["live_evaluate"]["p95_ms"] == 4500.0
    assert out["live_evaluate"]["within_150ms"] is False
    assert out["bake"] == {"wall_s": 200.0, "within_target": False}
    assert out["judged"] is False and out["load_1m"] == 7.0


@pytest.mark.parametrize("bad", [[], [float("nan")], [-1.0]])
def test_the_summary_refuses_a_phase_that_is_not_durations(bad: list[float]) -> None:
    with pytest.raises(ValueError):
        live_p95.summarize({"live_evaluate": bad}, bake_wall_s=None, load=0.0)
