# These tests check the RQMC standard errors of the 2.x run (V21 WP2 item 4, D-4.7,
# FI-26): pooled numbers over all 16 x m draws, the SE of the mean, of P(>0) and of
# P(effect > T) as the SD over the 16 replicate estimates / sqrt(16), quantile SEs
# by the same formula labelled approximate, and "< 1 in N" when the P(>0) SE is 0.
# Session V21 made them; every number is random.
import math
from typing import Any

import numpy as np
import pytest
from b2p import rqmc

R, M = 16, 8
N = R * M
REP = np.repeat(np.arange(R), M)


def _by_rep(x: np.ndarray, f) -> np.ndarray:  # type: ignore[no-untyped-def]
    return np.array([f(x[r == REP]) for r in range(R)])


def test_the_replicate_se_is_the_sd_over_16_replicates_over_4() -> None:
    x = np.random.default_rng(1).normal(10.0, 3.0, N)
    s = rqmc.summary(x, REP)
    means = _by_rep(x, np.mean)
    assert s.mean == pytest.approx(float(x.mean()), rel=1e-15)
    assert s.se_mean == pytest.approx(float(means.std(ddof=1) / 4.0), rel=1e-12)
    p = _by_rep(x, lambda v: (v > 0).mean())
    assert s.p_gt0 == pytest.approx(float((x > 0).mean()))
    assert s.se_p_gt0 == pytest.approx(float(p.std(ddof=1) / 4.0), rel=1e-12)


def test_quantile_ses_use_the_same_formula_and_are_labelled_approximate() -> None:
    x = np.random.default_rng(2).normal(0.0, 1.0, N)
    s = rqmc.summary(x, REP)
    for q, got in ((50, s.se_median), (10, s.se_p10), (90, s.se_p90)):
        per = _by_rep(x, lambda v, q=q: np.percentile(v, q))
        assert got == pytest.approx(float(per.std(ddof=1) / 4.0), rel=1e-12)
    assert s.quantile_se_label == rqmc.APPROXIMATE
    assert "approximate" in rqmc.APPROXIMATE


@pytest.mark.parametrize("sign", [1.0, -1.0])
def test_a_p_gt0_se_of_zero_shows_less_than_one_in_n(sign: float) -> None:
    x = sign * np.random.default_rng(3).uniform(1.0, 2.0, N)
    s = rqmc.summary(x, REP)
    assert s.se_p_gt0 == 0.0
    assert s.p_gt0_note == f"< 1 in {N:,}"
    y = np.random.default_rng(4).normal(0.0, 1.0, N)
    assert rqmc.summary(y, REP).p_gt0_note is None


def test_p_meaningful_reads_its_threshold_per_draw_with_its_se() -> None:
    """FI-26: P(effect > T) with T per draw (D-3.16) and its replicate SE."""
    rng = np.random.default_rng(5)
    x = rng.normal(20.0, 15.0, N)
    t = rng.uniform(5.0, 25.0, N)
    s = rqmc.summary(x, REP, threshold=t)
    assert s.p_meaningful == pytest.approx(float((x > t).mean()))
    per = _by_rep(
        np.arange(N, dtype=float),
        lambda i: (x[i.astype(int)] > t[i.astype(int)]).mean(),
    )
    assert s.se_p_meaningful == pytest.approx(float(per.std(ddof=1) / 4.0), rel=1e-12)
    assert rqmc.summary(x, REP).p_meaningful is None


def test_the_meaningful_threshold_follows_d_3_16() -> None:
    today = np.array([0.0, 500.0, 2000.0, 100_000.0])
    county = rqmc.meaningful_threshold(today, share=0.01, min_homes=10.0)
    assert county.tolist() == [10.0, 10.0, 20.0, 1000.0]
    state = rqmc.meaningful_threshold(today, share=0.01, min_homes=None)
    assert state.tolist() == [0.0, 5.0, 20.0, 1000.0]


def test_replicates_must_be_16_equal_contiguous_blocks() -> None:
    x = np.zeros(N)
    with pytest.raises(ValueError, match="16"):
        rqmc.summary(x, np.repeat(np.arange(8), 2 * M))
    with pytest.raises(ValueError, match="block"):
        rqmc.summary(x, np.tile(np.arange(R), M))


def test_every_number_is_finite() -> None:
    s = rqmc.summary(np.random.default_rng(6).normal(size=N), REP)
    assert all(
        math.isfinite(v)
        for v in (s.mean, s.se_mean, s.p_gt0, s.se_p_gt0, s.se_median, s.se_p10,
                  s.se_p90)
    )  # fmt: skip
