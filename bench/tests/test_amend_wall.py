"""Tests of the amendment wall bench summary (bench/amend_wall.py). Session V25 wrote
them before the code (WP3 Q5 targets, declared before any measure, `estimate`): one
clause level at most 1.25 x the base run wall, the full clause pre-bake at most
4 x n_levers x the base run wall; every number labelled not judged.
"""

import pytest

from bench import amend_wall


def test_the_summary_checks_both_q5_targets() -> None:
    out = amend_wall.summarize(
        base_wall_s=10.0, level_walls_s=[11.0, 12.0, 14.0], n_levers=2, load=4.0
    )
    assert out["level"]["max_ratio"] == 1.4 and out["level"]["within_target"] is False
    assert out["level"]["median_ratio"] == 1.2
    assert out["prebake"]["wall_s"] == 37.0
    assert out["prebake"]["target_s"] == 80.0 and out["prebake"]["within_target"]
    assert out["judged"] is False and out["load_1m"] == 4.0


@pytest.mark.parametrize(
    ("base", "levels", "n"),
    [(0.0, [1.0], 1), (1.0, [], 1), (1.0, [-1.0], 1), (1.0, [1.0], 0)],
)
def test_the_summary_refuses_what_is_not_a_measure(
    base: float, levels: list[float], n: int
) -> None:
    with pytest.raises(ValueError):
        amend_wall.summarize(base, levels, n, load=0.0)
