"""Tests of b2p.passrule, the D-4.8 pass rule statistics (equivalence form, TL1).

They pin the t_5 pooled interval, the equivalence test (never "contains 0.80"), the
randomized PIT and 80% coverage for counts, the count CRPS and the persistence score
(no negative-binomial noise), and the pooled gate. Session V26 (WP1) made this file.
"""

import numpy as np
import pytest
from b2p import passrule
from scipy import stats  # type: ignore[import-untyped]

MARGIN = (0.75, 0.85)


def test_t5_pooled_ci_is_mean_plus_minus_t_times_se() -> None:
    x = np.array([0.78, 0.81, 0.80, 0.79, 0.82, 0.80])
    mean, lo, hi = passrule.pooled_ci(x, level=0.90)
    t = stats.t.ppf(0.95, df=5)
    half = t * x.std(ddof=1) / np.sqrt(6)
    assert t == pytest.approx(2.015, abs=5e-4)
    assert mean == pytest.approx(x.mean())
    assert (lo, hi) == pytest.approx((x.mean() - half, x.mean() + half))


def test_ci_needs_at_least_two_values() -> None:
    with pytest.raises(ValueError, match="at least 2"):
        passrule.pooled_ci(np.array([0.8]), level=0.90)


def test_equivalence_is_inside_the_margin_not_contains() -> None:
    assert passrule.inside((0.76, 0.84), MARGIN)
    # Contains 0.80 but leaves the margin: a wider interval must not pass.
    assert not passrule.inside((0.70, 0.90), MARGIN)
    assert not passrule.inside((0.75, 0.84), MARGIN)  # strict, as the D-4.8 check


def test_pooled_gate_needs_coverage_inside_and_skill_lower_bound_above_zero() -> None:
    cov = np.array([0.79, 0.80, 0.81, 0.80, 0.79, 0.81])
    good = np.array([0.10, 0.12, 0.08, 0.11, 0.09, 0.10])
    g = passrule.pooled_gate(cov, good, MARGIN, level=0.90)
    assert g["passed"] and g["coverage_inside"] and g["skill_lower"] > 0
    weak = np.array([0.10, -0.12, 0.08, -0.11, 0.09, -0.10])
    g = passrule.pooled_gate(cov, weak, MARGIN, level=0.90)
    assert g["coverage_inside"] and not g["passed"] and g["skill_lower"] <= 0
    wide = np.array([0.60, 0.95, 0.70, 0.90, 0.65, 1.00])
    assert not passrule.pooled_gate(wide, good, MARGIN, level=0.90)["passed"]


def test_nb_mixture_cdf_matches_scipy_for_one_draw() -> None:
    f = passrule.nb_mixture_cdf(np.array([3.0]), k=1.5, upto=30)
    want = stats.nbinom.cdf(np.arange(31), 1.5, 1.5 / (1.5 + 3.0))
    assert f == pytest.approx(want)
    two = passrule.nb_mixture_cdf(np.array([1.0, 5.0]), k=2.0, upto=40)
    a = stats.nbinom.cdf(np.arange(41), 2.0, 2.0 / 3.0)
    b = stats.nbinom.cdf(np.arange(41), 2.0, 2.0 / 7.0)
    assert two == pytest.approx((a + b) / 2)


def test_randomized_pit_is_uniform_on_planted_calibrated_counts() -> None:
    rng = np.random.default_rng(7)
    k, m = 0.8, 2.5
    f = passrule.nb_mixture_cdf(np.array([m]), k=k, upto=400)
    y = stats.nbinom.rvs(k, k / (k + m), size=4000, random_state=rng)
    u = passrule.randomized_pit(f, y, np.random.default_rng(11))
    assert stats.kstest(u, "uniform").pvalue > 0.01
    cov = passrule.covered80(u).mean()
    assert cov == pytest.approx(0.80, abs=0.03)


def test_zero_cell_is_not_covered_with_probability_one() -> None:
    # Predictive with 95% mass at zero; observed zero.
    f = passrule.nb_mixture_cdf(np.array([0.02]), k=0.5, upto=50)
    assert f[0] > 0.9
    u = passrule.randomized_pit(f, np.zeros(20000, int), np.random.default_rng(3))
    share = passrule.covered80(u).mean()
    assert share == pytest.approx(0.8 / f[0], abs=0.02)
    assert share < 0.95


def test_pit_seed_reproduces_byte_for_byte() -> None:
    f = passrule.nb_mixture_cdf(np.array([2.0, 4.0]), k=1.0, upto=60)
    y = np.array([0, 1, 3, 7, 2])
    a = passrule.randomized_pit(f, y, np.random.default_rng(5))
    b = passrule.randomized_pit(f, y, np.random.default_rng(5))
    assert a.tobytes() == b.tobytes()


def test_count_crps_matches_the_sample_formula() -> None:
    rng = np.random.default_rng(1)
    k, m, y = 1.2, 3.0, 4
    f = passrule.nb_mixture_cdf(np.array([m]), k=k, upto=300)
    x = stats.nbinom.rvs(k, k / (k + m), size=200000, random_state=rng)
    xp = rng.permutation(x)
    sample = np.abs(x - y).mean() - 0.5 * np.abs(x - xp).mean()
    assert passrule.crps_from_cdf(f, y) == pytest.approx(sample, rel=0.02)


def test_crps_scales_with_units_per_building() -> None:
    f = passrule.nb_mixture_cdf(np.array([2.0]), k=1.0, upto=200)
    assert passrule.crps_units(f, 3, upb=4.0) == pytest.approx(
        4.0 * passrule.crps_from_cdf(f, 3)
    )


def test_persistence_scores_observed_members_without_negbin_noise() -> None:
    members = np.array([2, 5, 5, 9])
    f = passrule.empirical_cdf(members, upto=20)
    assert f[1] == 0 and f[2] == 0.25 and f[5] == 0.75 and f[9] == 1.0
    # Its CRPS is the ensemble formula on the members alone.
    y = 4
    want = (
        np.abs(members - y).mean()
        - 0.5 * np.abs(members[:, None] - members[None, :]).mean()
    )
    assert passrule.crps_from_cdf(f, y) == pytest.approx(want)


def test_skill_is_one_minus_model_over_persistence() -> None:
    assert passrule.skill(np.array([1.0, 2.0]), np.array([2.0, 4.0])) == 0.5
    with pytest.raises(ValueError, match="persistence CRPS"):
        passrule.skill(np.array([1.0]), np.array([0.0]))


def test_section_is_the_tl1_equivalence_rule() -> None:
    s = passrule.section(methods_default={"option_rule": "max_g@1.0.0"})
    assert s["form"] == "equivalence"
    assert s["origins"] == [2020, 2021, 2022, 2023, 2024, 2025]
    assert s["level"] == 0.90 and s["t_quantile"] == pytest.approx(2.015, abs=5e-4)
    assert s["pooled"]["coverage_margin"] == [0.75, 0.85]
    assert s["pooled"]["skill_lower_above"] == 0.0
    assert s["county"]["coverage_margin"] == [0.65, 0.95]
    assert s["county"]["p_skill_above_zero_min"] == 0.8
    assert s["county"]["own_data_weight_min"] == 0.5
    assert s["persistence"]["years_before_origin"] == 5
    assert s["false_pass"] == {"limit": 0.10, "at": [0.72, 0.88], "under": "rho_hat"}
    assert s["rollback_cutoff"] == "pin_roll_year"
    assert "ACT_YR_BLT >= the PIN roll year" in s["rollback_cutoff_note"]
    assert s["methods_default"] == {"option_rule": "max_g@1.0.0"}
    assert s["stamp_non_default_method"] == "method variant: not backtested"
    passrule.validate(s)


def test_section_seeds_are_fixed_and_one_hundred_distinct() -> None:
    s = passrule.section(methods_default={})
    seeds = s["pit"]["verdict_seeds"]
    assert len(set(seeds)) == 100 and s["pit"]["seed"] not in seeds
    assert passrule.section(methods_default={}) == s
    assert s["pit"]["seed_share_cut"] == 0.95


def test_for_sale_sweep_is_diagnostic_and_lists_the_registered_point_first() -> None:
    sw = passrule.section(methods_default={})["sensitivity_for_sale"]
    assert sw["diagnostic_only"] is True
    assert sw["points"][0] == {"soft": 0.0514, "margin": 0.1569, "registered": True}
    assert {"soft": 0.0514, "margin": 0.0, "registered": False} in sw["points"]
    # 0.1708 = 11.0 / 64.4, V11e-fix quoted sensitivity (lead STOP answer 2026-11-16)
    assert {"soft": 0.0514, "margin": 0.1708, "registered": False} in sw["points"]
    assert len(sw["points"]) == 4
    assert sw["verdict_at"] == "registered"


@pytest.mark.parametrize(
    ("path", "value", "match"),
    [
        (("form",), "contains", "equivalence"),
        (("pooled", "coverage_margin"), [0.82, 0.85], "0.80"),
        (("pooled", "coverage_margin"), [0.85, 0.75], "0.80"),
        (("county", "coverage_margin"), [0.70, 0.80], "pooled"),
        (("false_pass", "limit"), 0.2, "0.10"),
        (("pit", "verdict_seeds"), [1, 1], "100"),
    ],
)
def test_validate_refuses_a_changed_rule(
    path: tuple[str, ...], value: object, match: str
) -> None:
    s = passrule.section(methods_default={})
    node = s
    for p in path[:-1]:
        node = node[p]
    node[path[-1]] = value
    with pytest.raises(ValueError, match=match):
        passrule.validate(s)
