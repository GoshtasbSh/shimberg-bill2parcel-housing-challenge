# These tests check the envelope's floor tolerance (V11e WP3, checker LOW on
# envelope._floor): a relative 1e-9 grew with n, so for n >= 100 a value a real
# 1e-7 below an integer rounded up. The tolerance is now relative below 1 and at
# most 1e-9 absolute above it. Session V11e made them; values are synthetic.
import numpy as np
from b2p.envelope import _floor


def test_a_value_truly_below_an_integer_floors_down_at_any_size() -> None:
    x = np.array([99.9999999, 4_999.999999, 1_000_000.0 - 1e-6])
    assert _floor(x).tolist() == [99.0, 4_999.0, 999_999.0]


def test_float_noise_just_below_an_integer_still_rounds_up() -> None:
    x = np.array([3.0 - 1e-12, 100.0 - 1e-11, 0.1 * 3 * 10])  # 2.9999..., 3.0000...4
    assert _floor(x).tolist() == [3.0, 100.0, 3.0]


def test_values_below_one_keep_the_relative_tolerance() -> None:
    x = np.array([0.5, 1.0 - 1e-10, 1.0 - 1e-8])
    assert _floor(x).tolist() == [0.0, 1.0, 0.0]
