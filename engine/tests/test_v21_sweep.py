# These tests check the beta sensitivity sweep of the 2.x run (V21 3b; team lead
# decision "e0 denominator and beta", lead decision 2026-11-16): the headline reads the
# registered point beta (0); beside it, the bill minus today band at each sweep beta,
# each with alpha refitted per draw at that beta (fitted file alpha_draws_by_beta,
# written by V20's writer); a planted file without it gets planted betas with the run's
# alpha, labelled never real; a real file without it is refused. Session V21 made
# them; every number is random or planted.
import dataclasses
import math
from types import SimpleNamespace
from typing import Any

import numpy as np
import pytest
from b2p import hazard_run, methods
from b2p.hazard import CLASSES
from test_hazard import NO_CAP, _draws
from test_v21_adu import _two_sides
from test_v21_newplat import _set

C = len(CLASSES)
N = 64


def _file(**extra: Any) -> SimpleNamespace:
    base: dict[str, Any] = {
        "county_fips": "12001", "alpha": {"12001": dict.fromkeys(CLASSES, -6.0)},
        "e_to_beta": [(0.0, 0.0), (1.0, 1.0)], "shock_sd": 0.2, "labels": [],
        "alpha_draws": {"12001": [[-6.0] * C] * N}, "draws_seed": 42,
        "draws_points": N // 16, "shock_shares": (1.0, 0.0, 0.0),
        "new_plat_units_per_year": [0.0] * C,
    }  # fmt: skip
    return SimpleNamespace(**{**base, **extra})


def _params(f: Any) -> hazard_run.Params:
    return hazard_run.params_of(f, n=N, seed=42, points=N // 16)


def _by_beta(betas: list[float], fips: str = "12001") -> dict[str, Any]:
    return {repr(b): {fips: [[-6.0 - i] * C] * N} for i, b in enumerate(betas)}


BETAS = [0.0, 0.020231, 0.040462, 0.060693, 0.080924]


def test_the_fitted_files_sweep_is_read_rising_by_beta() -> None:
    f = _file(planted=False, alpha_draws_by_beta=_by_beta(BETAS[::-1]),
              beta_sweep_label="estimate: alpha refitted per draw at each sweep beta")  # fmt: skip
    p = _params(f)
    assert p.alpha_by_beta is not None
    assert [b for b, _ in p.alpha_by_beta] == BETAS
    for b, a in p.alpha_by_beta:
        assert a.shape == (N, C)
    assert "estimate: alpha refitted per draw at each sweep beta" in p.labels


@pytest.mark.parametrize(
    "bad",
    [{"x": {"12001": [[-6.0] * C] * N}}, {"-0.1": {"12001": [[-6.0] * C] * N}},
     {"0.0": {"12001": [[-6.0] * C] * 3}}, {"0.0": {"12003": [[-6.0] * C] * N}}],
)  # fmt: skip
def test_a_bad_sweep_is_refused(bad: dict[str, Any]) -> None:
    with pytest.raises(ValueError, match="alpha_draws_by_beta"):
        _params(_file(planted=False, alpha_draws_by_beta=bad))


def test_sweep_inputs_take_the_files_betas_or_planted_ones() -> None:
    real = {"12001": _params(_file(planted=False,
                                   alpha_draws_by_beta=_by_beta(BETAS)))}  # fmt: skip
    got, labels = hazard_run.sweep_inputs(real, ["12001"], points=5)
    assert [b for b, _ in got] == BETAS and labels == []
    assert got[1][1].shape == (N, 1, C) and (got[1][1] == -7.0).all()
    planted = {"12001": _params(_file(planted=True))}
    got, labels = hazard_run.sweep_inputs(planted, ["12001"], points=5)
    assert [b for b, _ in got] == pytest.approx(
        list(np.linspace(0.0, hazard_run.PLANTED_SWEEP_CAP, 5))
    )
    assert labels == [hazard_run.SWEEP_PLANTED] and "never real" in labels[0]
    with pytest.raises(ValueError, match="alpha_draws_by_beta"):
        hazard_run.sweep_inputs({"12001": _params(_file(planted=False))}, ["12001"],
                                points=5)  # fmt: skip
    with pytest.raises(ValueError, match="sweep_points"):
        hazard_run.sweep_inputs(real, ["12001"], points=4)


def test_the_sweep_at_beta_0_is_the_headline_and_other_betas_move() -> None:
    atoms, groups = _two_sides(41)
    found = _set(atoms, groups)
    u = _draws(41, N, 2)
    u = dataclasses.replace(u, beta=np.zeros(N))
    lim = {g.county_fips: 1e9 for g in groups}
    head = hazard_run.simulate(found, u, lim, NO_CAP)
    a = np.asarray(u.alpha)
    inputs = [(0.0, a), (0.5, a), (2.0, a)]
    sweeps = hazard_run.beta_sweep(found, u, lim, NO_CAP, inputs, head, beta=0.0)
    assert [b for b, _ in sweeps] == [0.0, 0.5, 2.0]
    assert sweeps[0][1] is head  # the headline is reused, never run again
    for b, sim in sweeps[1:]:
        assert not np.array_equal(sim.permits, head.permits), b
    again = hazard_run.simulate(found, dataclasses.replace(u, beta=np.full(N, 0.5)),
                                lim, NO_CAP)  # fmt: skip
    assert sweeps[1][1].permits.tobytes() == again.permits.tobytes()


def test_sweep_rows_give_each_betas_band_per_county_and_state() -> None:
    from b2p.aggregate import BETA_SWEEP_NOTE, beta_sweep_results

    atoms, groups = _two_sides(42)
    found = _set(atoms, groups)
    u = dataclasses.replace(_draws(42, N, 2), beta=np.zeros(N))
    lim = {g.county_fips: 1e9 for g in groups}
    head = hazard_run.simulate(found, u, lim, NO_CAP)
    a = np.asarray(u.alpha)
    sweeps = hazard_run.beta_sweep(found, u, lim, NO_CAP, [(0.0, a), (1.0, a)], head,
                                   beta=0.0)  # fmt: skip
    rows = beta_sweep_results(sweeps, ["x"], label="planted, never real")
    keys = [(r.beta, r.level, r.county_fips) for r in rows]
    assert keys == [(0.0, "county", "12001"), (0.0, "county", "12003"),
                    (0.0, "state", None), (1.0, "county", "12001"),
                    (1.0, "county", "12003"), (1.0, "state", None)]  # fmt: skip
    i = {(g.county_fips, g.scenario, g.side): k for k, g in enumerate(head.groups)}
    d = head.permits[i[("12001", "x", "bill")], :, 0] - head.permits[
        i[("12001", "today", "today")], :, 0]  # fmt: skip
    assert rows[0].median == pytest.approx(float(np.median(d)))
    assert rows[0].p10 == pytest.approx(float(np.percentile(d, 10)))
    assert all(r.note == BETA_SWEEP_NOTE and r.label == "planted, never real"
               for r in rows)  # fmt: skip
    assert (
        BETA_SWEEP_NOTE
        == "beta not identified by the study elasticity; sensitivity shown"
    )
    left = beta_sweep_results(sweeps, ["x"], label="x", refused={"12003": "gone"})
    assert [r.county_fips for r in left if r.beta == 0.0] == ["12001", "12003", None]
    assert left[1].median is None and left[1].no_estimate_reason == "gone"


def test_the_sweep_cap_mirrors_v20s_registered_value() -> None:
    assert pytest.approx(0.080924) == hazard_run.PLANTED_SWEEP_CAP
    assert methods  # noqa: S101 (keeps the import for the run tests)
