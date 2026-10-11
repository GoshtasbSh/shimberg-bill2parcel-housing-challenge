# These tests check the Sobol draws, the mapping from a draw to cost and rent
# multipliers, and the take-up, veto, ceiling and completion lag arithmetic.
# Session 05 made them; every number here is synthetic or a provisional default.
import warnings
from pathlib import Path

import numpy as np
import pytest
from b2p.assumptions import (
    AssumptionSet,
    Fixed,
    LognormalPct,
    load_assumptions,
    stochastic_keys,
)
from b2p.draws import (
    DrawFrame,
    draw_frame,
    frame_at,
    lag,
    lag_months,
    percentile_value,
    simulation_settings,
    sobol_uniforms,
    take_up,
    values,
)
from hypothesis import given, settings
from hypothesis import strategies as st

ROOT = Path(__file__).resolve().parents[2]
DEFAULT = ROOT / "assumptions" / "fl-2026q3.yaml"
RAMP = (0.2, 0.5, 0.8, 1.0, 1.0)


def default_set() -> AssumptionSet:
    return load_assumptions(DEFAULT)


def edited(s: AssumptionSet, key: str, **update: object) -> AssumptionSet:
    items = [a.model_copy(update=update) if a.key == key else a for a in s.assumptions]
    return s.model_copy(update={"assumptions": items})


def defaults_of(s: AssumptionSet) -> dict[str, float]:
    by_key = {a.key: a for a in s.assumptions}
    return {key: float(by_key[key].value) for key in stochastic_keys(s)}  # type: ignore[arg-type]


def test_same_seed_gives_identical_draws() -> None:
    a = draw_frame(default_set(), 1000, 42)
    b = draw_frame(default_set(), 1000, 42)
    for name in ("cost_mult", "rent_mult", "cap_rate", "interest_rate", "take_up"):
        assert np.array_equal(getattr(a, name), getattr(b, name)), name
    assert np.array_equal(a.veto, b.veto)


def test_different_seeds_give_different_draws() -> None:
    a = draw_frame(default_set(), 1000, 42)
    b = draw_frame(default_set(), 1000, 43)
    assert not np.array_equal(a.cost_mult, b.cost_mult)
    assert not np.array_equal(a.take_up, b.take_up)


def test_one_column_per_stochastic_assumption_in_file_order() -> None:
    s = default_set()
    keys = stochastic_keys(s)
    u = np.full((3, len(keys)), 0.5)
    u[:, 0] = [0.1, 0.5, 0.9]  # hard_cost_per_sqft, normal_abs 200 plus or minus 30
    u[:, 2] = [0.0, 0.5, 1.0]  # builder_margin, uniform 0.10 to 0.20
    out = values(s, u)
    assert list(out) == keys
    assert draw_frame(s, 4, 1).keys == keys
    assert out["hard_cost_per_sqft"][1] == pytest.approx(200.0)
    assert out["hard_cost_per_sqft"][0] == pytest.approx(200.0 - 1.2815516 * 30)
    assert out["builder_margin"] == pytest.approx([0.10, 0.15, 0.20])
    assert out["soft_cost_share"] == pytest.approx([0.25, 0.25, 0.25])


def test_twenty_percent_lognormal_spread_gives_p10_near_0_77_and_p90_near_1_29() -> (
    None
):
    s = edited(
        default_set(),
        "hard_cost_per_sqft",
        distribution=LognormalPct(kind="lognormal_pct", spread_pct=20),
    )
    for key in ("soft_cost_share", "builder_margin"):
        s = edited(s, key, distribution=Fixed())
    frame = draw_frame(s, 4096, 7)
    p10, p90 = np.percentile(frame.cost_mult, [10, 90])
    assert p10 == pytest.approx(0.774, abs=0.01)
    assert p90 == pytest.approx(1.292, abs=0.01)
    hard = next(a for a in s.assumptions if a.key == "hard_cost_per_sqft")
    assert percentile_value(hard, 0.1) / 200 == pytest.approx(0.7739, abs=1e-3)
    assert percentile_value(hard, 0.9) / 200 == pytest.approx(1.2922, abs=1e-3)


def test_cost_multiplier_is_one_at_default_values() -> None:
    s = default_set()
    frame = frame_at(s, defaults_of(s))
    assert frame.cost_mult == pytest.approx([1.0])
    assert frame.rent_mult == pytest.approx([1.0])
    assert frame.take_up == pytest.approx([0.004])
    assert frame.veto == pytest.approx([0.10])


def test_rent_multiplier_falls_when_cap_rate_rises() -> None:
    s = default_set()
    low = frame_at(s, {**defaults_of(s), "cap_rate": 0.05})
    high = frame_at(s, {**defaults_of(s), "cap_rate": 0.06})
    assert high.rent_mult[0] < 1.0 < low.rent_mult[0]
    assert high.rent_mult[0] == pytest.approx(0.055 / 0.06)


def test_ramp_scales_each_year() -> None:
    permits = take_up(
        np.array([1000.0]), np.array([0.01]), RAMP, np.array([0.0]), None, 5
    )
    assert permits.shape == (1, 5)
    assert permits[0] == pytest.approx([2.0, 5.0, 8.0, 10.0, 10.0])


def test_ceiling_binds_exactly() -> None:
    permits = take_up(
        np.array([1000.0, 10.0]), np.array([0.5, 0.5]), RAMP, np.zeros(2), 3.0, 5
    )
    assert permits.max() == 3.0
    assert permits[0] == pytest.approx([3.0, 3.0, 3.0, 3.0, 3.0])
    assert permits[1] == pytest.approx([1.0, 2.5, 3.0, 3.0, 3.0])
    assert permits[0].sum() == 3.0 * 5


def test_zero_rate_gives_zero_permits() -> None:
    permits = take_up(
        np.array([5000.0, 0.0]), np.zeros(2), RAMP, np.array([0.1, 0.1]), 10.0, 5
    )
    assert np.array_equal(permits, np.zeros((2, 5)))


@settings(max_examples=50, deadline=None)
@given(p=st.floats(0.0, 1.0), units=st.floats(0.0, 1e6), rate=st.floats(0.0, 1.0))
def test_veto_reduces_by_one_minus_p(p: float, units: float, rate: float) -> None:
    free = take_up(np.array([units]), np.array([rate]), RAMP, np.array([0.0]), None, 5)
    vetoed = take_up(np.array([units]), np.array([rate]), RAMP, np.array([p]), None, 5)
    assert vetoed == pytest.approx(free * (1.0 - p))


def test_lag_of_twelve_months_shifts_one_year() -> None:
    permits = np.array([[1.0, 2.0, 3.0, 4.0, 5.0]])
    assert lag(permits, 12.0)[0] == pytest.approx([0.0, 1.0, 2.0, 3.0, 4.0])


def test_lag_of_six_months_splits_across_two_years() -> None:
    permits = np.array([[10.0, 0.0, 0.0, 0.0, 0.0]])
    assert lag(permits, 6.0)[0] == pytest.approx([5.0, 5.0, 0.0, 0.0, 0.0])
    assert lag(permits, 18.0)[0] == pytest.approx([0.0, 5.0, 5.0, 0.0, 0.0])


def test_completions_after_the_horizon_are_dropped() -> None:
    permits = np.ones((2, 5))
    done = lag(permits, 36.0)
    assert done[0] == pytest.approx([0.0, 0.0, 0.0, 1.0, 1.0])
    assert lag(permits, 120.0).sum() == 0.0
    assert lag_months(default_set(), "small_apartments") == 36.0
    assert lag_months(default_set(), "adu") == 12.0
    assert lag_months(default_set(), "duplex") == 24.0


def test_one_draw_and_seed_zero_work() -> None:
    frame = draw_frame(default_set(), 1, 0)
    assert frame.cost_mult.shape == (1,)
    assert np.isfinite(frame.cost_mult).all() and np.isfinite(frame.rent_mult).all()
    again = draw_frame(default_set(), 1, 0)
    assert np.array_equal(frame.rent_mult, again.rent_mult)
    big = sobol_uniforms(5, 3, 2**80 + 1)
    assert np.array_equal(big, sobol_uniforms(5, 3, 2**80 + 1))


def test_non_power_of_two_draws_raise_no_warning() -> None:
    with warnings.catch_warnings():
        warnings.simplefilter("error")
        u = sobol_uniforms(1000, 8, 42)
        draw_frame(default_set(), 1000, 42)
    assert u.shape == (1000, 8)
    assert ((u >= 0.0) & (u < 1.0)).all()
    assert np.array_equal(u, sobol_uniforms(1024, 8, 42)[:1000])


def test_veto_switch_false_is_refused_with_a_clear_error() -> None:
    s = edited(default_set(), "veto_expected_value", value=False)
    with pytest.raises(ValueError, match="veto_expected_value"):
        draw_frame(s, 10, 42)
    with pytest.raises(ValueError, match="veto_expected_value"):
        frame_at(s, {})


def test_simulation_draws_and_seed_come_from_the_assumption_set() -> None:
    assert simulation_settings(default_set()) == (1000, 42)
    with pytest.raises(ValueError, match="simulation_draws"):
        simulation_settings(edited(default_set(), "simulation_draws", value=0))


def test_frame_has_one_value_per_draw_in_every_field() -> None:
    frame = draw_frame(default_set(), 7, 3)
    assert isinstance(frame, DrawFrame)
    for name in ("cost_mult", "rent_mult", "cap_rate", "interest_rate", "take_up"):
        array = getattr(frame, name)
        assert array.shape == (7,) and array.dtype == np.float64, name
    assert ((frame.veto >= 0.0) & (frame.veto <= 1.0)).all()
    assert ((frame.take_up >= 0.0) & (frame.take_up <= 1.0)).all()
