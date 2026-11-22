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


# --- the run's se.json (2.x) -------------------------------------------------------

import dataclasses  # noqa: E402

from b2p import hazard_run  # noqa: E402
from test_hazard import NO_CAP, _draws  # noqa: E402
from test_v21_adu import _two_sides  # noqa: E402
from test_v21_newplat import _set  # noqa: E402


def _sim(seed: int) -> object:
    atoms, groups = _two_sides(seed)
    u = _draws(seed, N, 2)
    sim = hazard_run.simulate(
        _set(atoms, groups), u, {g.county_fips: 1e9 for g in groups}, NO_CAP
    )
    return dataclasses.replace(sim, replicate=REP)


def test_se_rows_cover_every_county_and_the_state_with_their_ses() -> None:
    from b2p.aggregate import se_results

    sim = _sim(51)
    rows = se_results(sim, ["x"], meaningful=(0.01, 10.0))
    levels = [(r.level, r.county_fips) for r in rows]
    assert levels == [("county", "12001"), ("county", "12003"), ("state", None)]
    i = {g: k for k, g in enumerate(sim.groups)}
    for r in rows[:2]:
        from b2p.simulate import Group

        b = sim.permits[i[Group(r.county_fips, "x", "bill")], :, 0]
        t = sim.permits[i[Group(r.county_fips, "today", "today")], :, 0]
        want = rqmc.summary(b - t, REP, threshold=rqmc.meaningful_threshold(
            t, share=0.01, min_homes=10.0))  # fmt: skip
        assert r.se_mean == want.se_mean and r.p_meaningful == want.p_meaningful
        assert r.se_p_meaningful == want.se_p_meaningful
        assert r.quantile_se_label == rqmc.APPROXIMATE
    assert rows[2].n_draws == N


def test_without_registered_thresholds_there_is_no_p_meaningful() -> None:
    from b2p.aggregate import se_results

    rows = se_results(_sim(52), ["x"], meaningful=None)
    assert all(r.p_meaningful is None and r.se_p_meaningful is None for r in rows)
    assert all(r.se_p_gt0 is not None for r in rows)


def test_the_threshold_is_read_from_the_registered_protocol(tmp_path: object) -> None:
    from pathlib import Path

    from test_v21_adu import _proto

    tmp = Path(str(tmp_path))
    (tmp / "a").mkdir()
    (tmp / "b").mkdir()
    text = (
        "thresholds:\n  meaningful_effect:\n    value: "
        "{share_of_today_5yr_total_per_draw: 0.01, min_homes_county_or_district: 10}\n"
    )
    got, labels = hazard_run.meaningful_of(*_proto(tmp / "a", text))
    assert got == (0.01, 10.0) and labels == []
    none, labels = hazard_run.meaningful_of(*_proto(tmp / "b", ""))
    assert none is None and "NOT FOUND" in labels[0]


# --- rounding noise is not a sign (lead, bug found by V23) ---------------------------


def test_rounding_noise_counts_as_zero_and_a_real_delta_still_counts() -> None:
    """|delta| <= 1e-9 x max(1, |today|) is 0, neither > 0 nor < 0: planted +/-1e-13
    deltas give P(>0) 0; a real +1 still counts."""
    rng = np.random.default_rng(7)
    noise = rng.choice([-1e-13, 1e-13], N)
    today = rng.uniform(0.0, 50.0, N)
    s = rqmc.summary(noise, REP, today=today)
    assert s.p_gt0 == 0.0 and s.se_p_gt0 == 0.0
    real = noise.copy()
    real[:5] = 1.0
    assert rqmc.summary(real, REP, today=today).p_gt0 == 5 / N
    assert rqmc.SIGN_TOL_REL == 1e-9
    big = np.full(N, 1e6)
    assert rqmc.summary(np.full(N, 5e-4), REP, today=big).p_gt0 == 0.0  # <= 1e-3
    assert rqmc.summary(np.full(N, 2e-3), REP, today=big).p_gt0 == 1.0


def test_sign_of_uses_the_shared_tolerance() -> None:
    today = np.array([0.0, 0.0, 1e6, 1e6, 3.0])
    delta = np.array([1e-13, -1e-10, -5e-4, 2e-3, -1.0])
    assert rqmc.sign_of(delta, today).tolist() == [0, 0, 0, 1, -1]


def test_p_meaningful_ignores_noise_at_a_zero_threshold() -> None:
    noise = np.random.default_rng(8).choice([-1e-13, 1e-13], N)
    s = rqmc.summary(noise, REP, threshold=np.zeros(N), today=np.zeros(N))
    assert s.p_meaningful == 0.0


def test_se_rows_pass_today_so_noise_never_counts() -> None:
    """The run's se.json: a bill identical to today (delta exactly 0 up to rounding)
    gives P(>0) 0 at the county and the state."""
    from b2p.aggregate import se_results
    from b2p.simulate import Group

    sim = _sim(53)
    i = {g: k for k, g in enumerate(sim.groups)}
    p = sim.permits.copy()
    for c in ("12001", "12003"):
        t = p[i[Group(c, "today", "today")], :, 0]
        wiggle = np.random.default_rng(int(c)).choice([-1e-13, 1e-13], t.size)
        p[i[Group(c, "x", "bill")], :, 0] = t + wiggle * np.maximum(1.0, t)
    rows = se_results(dataclasses.replace(sim, permits=p), ["x"], meaningful=None)
    assert [r.p_gt0 for r in rows] == [0.0, 0.0, 0.0]


# --- the summaries snap noise to exactly 0 (lead: fix in the engine, one source) ---


def _noisy(seed: int, shift: float) -> Any:
    """A simulation whose bill is today plus +/-1e-12 (or plus shift) per draw."""
    from b2p.simulate import Group

    sim = _sim(seed)
    i = {g: k for k, g in enumerate(sim.groups)}
    p = sim.permits.copy()
    for c in ("12001", "12003"):
        t = p[i[Group(c, "today", "today")], :, 0]
        noise = np.random.default_rng(seed).choice([-1e-12, 1e-12], t.size)
        p[i[Group(c, "x", "bill")], :, 0] = t + (shift if shift else noise)
    return dataclasses.replace(sim, permits=p)


@pytest.mark.parametrize("shift", [0.0, -1.0])
def test_a_noise_median_comes_out_0_and_a_real_minus_1_stays(shift: float) -> None:
    from b2p.aggregate import CountyFlags, beta_sweep_results, se_results, state_results
    from test_aggregate import FUNNEL

    sim = _noisy(61, shift)
    want = 0.0 if shift == 0.0 else -1.0
    flags = {(c, s): CountyFlags(no_estimate_reason=None, proxy_zoning=False)
             for c in ("12001", "12003") for s in ("x",)}  # fmt: skip
    (state,) = state_results(sim, flags, {"x": FUNNEL}, {"x": []},
                             "permits_authorized")  # fmt: skip
    total = 2 * want
    assert (state.median, state.p10, state.p90) == (total, total, total)
    assert all(y.median == total for y in state.buildout)
    assert str(state.median) != "-0.0"
    rows = se_results(sim, ["x"], meaningful=None)
    assert [r.mean for r in rows] == [want, want, total]
    sweep = beta_sweep_results([(0.0, sim)], ["x"], label="planted")
    assert [(r.median, r.p10, r.p90) for r in sweep] == [
        (want,) * 3,
        (want,) * 3,
        (total,) * 3,
    ]


def test_county_rows_snap_noise_to_0() -> None:
    from b2p.aggregate import CountyFlags, county_results
    from test_aggregate import empty_hist

    sim = _noisy(62, 0.0)
    flags = {(c, "x"): CountyFlags(no_estimate_reason=None, proxy_zoning=False)
             for c in ("12001", "12003")}  # fmt: skip
    for r in county_results(sim, empty_hist(), flags, "permits_authorized"):
        if r.scenario == "x":
            assert (r.median, r.p10, r.p90) == (0.0, 0.0, 0.0)


def test_the_paired_band_of_two_runs_snaps_noise_too() -> None:
    """The API run diff (V30 paired_band): the same rule, so a diff of identical runs
    up to rounding reads 0 and a real -1 stays."""
    from b2p.outcome_draws import paired_band

    rng = np.random.default_rng(9)
    a = rng.uniform(0.0, 50.0, N)
    noise = a + rng.choice([-1e-12, 1e-12], N)
    today = rng.uniform(0.0, 500.0, N)
    assert paired_band(noise, a, today=today) == (0.0, 0.0, 0.0)
    assert paired_band(a - 1.0, a, today=today) == (-1.0, -1.0, -1.0)
