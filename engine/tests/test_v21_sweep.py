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
    # the max_g reading (V21: the default rule is smooth_max@2.0.0, tested below)
    return hazard_run.params_of(f, n=N, seed=42, points=N // 16,
                                option_rule="max_g@1.0.0")  # fmt: skip


def _by_beta(betas: list[float], fips: str = "12001") -> dict[str, Any]:
    return {repr(b): {fips: [[-6.0 - i] * C] * N} for i, b in enumerate(betas)}


BETAS = [0.0, 0.020231, 0.040462, 0.060693, 0.080924]


def test_the_fitted_files_sweep_is_read_rising_by_beta() -> None:
    label = "estimate: alpha refitted per draw at each sweep beta"
    f = _file(planted=False, alpha_draws_by_beta=_by_beta(BETAS[::-1]),
              beta_sweep_label=label)  # fmt: skip
    p = _params(f)
    assert p.alpha_by_beta is not None
    assert [b for b, _ in p.alpha_by_beta] == BETAS
    assert all(a.shape == (N, C) for _, a in p.alpha_by_beta)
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
    # dense (one shared pass) against a settled simulate: within 1e-12 (V18 bound)
    d = np.abs(sweeps[1][1].permits - again.permits).max()
    assert d <= 1e-13 + 1e-12 * np.abs(again.permits).max()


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
    assert pytest.approx(0.082005) == hazard_run.PLANTED_SWEEP_CAP  # V20, new data
    assert methods  # noqa: S101 (keeps the import for the run tests)


# --- one pass for every sweep variant (lead decision: (a) inside the sweep job) -----

from b2p import hazard  # noqa: E402


def test_evaluate_variants_equals_a_dense_evaluate_per_variant_bit_for_bit() -> None:
    """g is priced once per tile for every variant; each variant's units are the
    bytes a dense evaluate of that variant gives, and within 1e-12 of a settled one
    (V18 test_settle bound)."""
    atoms, groups = _two_sides(43)
    found = _set(atoms, groups)
    a, _ = hazard_run.regroup(found)
    u = _draws(43, N, 2)
    cap = methods.resolve(methods.default_methods())
    lim = np.full(a.n_rows, 40.0)
    alpha = np.asarray(u.alpha)
    variants = [(alpha, np.full(N, b)) for b in (0.0, 0.3, 1.5)]
    variants.append((alpha - 0.5, np.full(N, 0.3)))
    got = hazard.evaluate_variants(a, u, variants, ceiling=lim, methods=cap)
    assert len(got) == len(variants)
    for (al, be), ev in zip(variants, got, strict=True):
        uv = dataclasses.replace(u, alpha=al, beta=be)
        dense = hazard.evaluate(a, uv, ceiling=lim, methods=cap, settle=False)
        assert ev.units.tobytes() == dense.units.tobytes()
        assert ev.uncapped.tobytes() == dense.uncapped.tobytes()
        fast = hazard.evaluate(a, uv, ceiling=lim, methods=cap)
        assert np.abs(ev.units - fast.units).max() <= 1e-13 + 1e-12 * np.abs(
            fast.units).max()  # fmt: skip


def test_evaluate_variants_prices_g_once_per_tile(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    atoms, groups = _two_sides(44)
    a, _ = hazard_run.regroup(_set(atoms, groups))
    u = _draws(44, N, 2)
    calls: list[int] = []
    real = hazard._Block.g

    def count(self: Any, *x: Any, **k: Any) -> Any:
        calls.append(1)
        return real(self, *x, **k)

    monkeypatch.setattr(hazard._Block, "g", count)
    alpha = np.asarray(u.alpha)
    hazard.evaluate_variants(a, u, [(alpha, np.full(N, b)) for b in (0.0, 1.0)],
                             methods=NO_CAP)  # fmt: skip
    once = len(calls)
    calls.clear()
    four = [(alpha, np.full(N, b)) for b in (0.0, 1.0, 2.0, 3.0)]
    hazard.evaluate_variants(a, u, four, methods=NO_CAP)
    assert len(calls) == once  # four variants, the same g calls as two


# --- the option class rule: 2-units and 3-4 units picks read the pooled alpha -------
# (protocol option_class_rule, lead decision 2026-11-19; V20-fit schema 3)

from b2p import fitted, protocol  # noqa: E402

_POOLED = [CLASSES.index(k) for k, v in protocol.option_class_rule().items()
           if v == protocol.POOLED_2_4]  # fmt: skip


def _pooled(betas: list[float]) -> dict[str, Any]:
    return {repr(b): {"12001": [-3.0 - i - 0.01 * d for d in range(N)]}
            for i, b in enumerate(betas)}  # fmt: skip


def test_the_rule_pools_exactly_the_2_and_3_4_unit_classes() -> None:
    assert [CLASSES[i] for i in _POOLED] == ["2-units", "3-4 units"]


def test_2_and_3_4_unit_picks_read_the_pooled_alpha_at_every_beta() -> None:
    f = _file(planted=False, alpha_draws_by_beta=_by_beta(BETAS),
              alpha_pooled_2_4_by_beta=_pooled(BETAS),
              pooled_2_4_label=fitted.POOLED_LABEL)  # fmt: skip
    p = _params(f)
    want0 = np.array(_pooled(BETAS)[repr(0.0)]["12001"])
    for c in range(C):
        if c in _POOLED:
            assert (p.alpha[:, c] == want0).all(), CLASSES[c]
        else:
            assert (p.alpha[:, c] == -6.0).all(), CLASSES[c]
    assert p.alpha_by_beta is not None
    for i, (b, a) in enumerate(p.alpha_by_beta):
        want = np.array(_pooled(BETAS)[repr(b)]["12001"])
        assert all((a[:, c] == want).all() for c in _POOLED), b
        assert all((a[:, c] == -6.0 - i).all() for c in range(C) if c not in _POOLED)
    assert fitted.POOLED_LABEL in p.labels


def test_a_planted_file_without_the_pooled_alpha_keeps_its_classes() -> None:
    p = _params(_file(planted=True))
    assert (p.alpha == -6.0).all()


@pytest.mark.parametrize(
    "bad",
    [{"0.0": {"12001": [-3.0] * N}},  # other betas than alpha_draws_by_beta
     {**{repr(b): {"12001": [-3.0] * N} for b in BETAS}, "0.0": {"12003": [-3.0] * N}},
     {**{repr(b): {"12001": [-3.0] * N} for b in BETAS}, "0.0": {"12001": [-3.0] * 3}}],
)  # fmt: skip
def test_a_bad_pooled_alpha_is_refused(bad: dict[str, Any]) -> None:
    f = _file(planted=False, alpha_draws_by_beta=_by_beta(BETAS),
              alpha_pooled_2_4_by_beta=bad,
              pooled_2_4_label=fitted.POOLED_LABEL)  # fmt: skip
    with pytest.raises(ValueError, match="alpha_pooled_2_4_by_beta"):
        _params(f)


# --- smooth_max@2.0.0 reads the schema 4 smooth alpha (V20-fit 6dbb5cd4) -----------

SMOOTH = "smooth_max@2.0.0"
MAX_G = "max_g@1.0.0"


def _smooth_by(betas: list[float]) -> dict[str, Any]:
    out = {}
    for i, b in enumerate(betas):
        rows = [[-1.0 - i, -5.0 - i - 0.01 * d, -math.inf, -2.0 - i] for d in range(N)]
        out[repr(b)] = {"12001": rows}
    return out


def _schema4(**extra: Any) -> SimpleNamespace:
    return _file(planted=False, alpha_draws_by_beta=_by_beta(BETAS),
                 alpha_pooled_2_4_by_beta=_pooled(BETAS),
                 pooled_2_4_label=fitted.POOLED_LABEL,
                 alpha_smooth_by_beta=_smooth_by(BETAS),
                 smooth_label=fitted.SMOOTH_LABEL, **extra)  # fmt: skip


def test_smooth_max_reads_the_smooth_alpha_and_fills_3_4_from_pooled() -> None:
    p = hazard_run.params_of(_schema4(), n=N, seed=42, points=N // 16,
                             option_rule=SMOOTH)  # fmt: skip
    want = np.array(_smooth_by(BETAS)[repr(0.0)]["12001"])
    pooled = want[:, CLASSES.index("2-units")]
    for c in range(C):
        col = pooled if c in _POOLED else want[:, c]
        assert (p.alpha[:, c] == col).all(), CLASSES[c]
    assert np.isfinite(p.alpha).all()  # the file's -inf 3-4 column is never read
    assert p.alpha_by_beta is not None
    for b, a in p.alpha_by_beta:
        w = np.array(_smooth_by(BETAS)[repr(b)]["12001"])
        three, two = CLASSES.index("3-4 units"), CLASSES.index("2-units")
        assert (a[:, three] == w[:, two]).all()
        assert (a[:, 0] == w[:, 0]).all() and (a[:, 3] == w[:, 3]).all()
    assert fitted.SMOOTH_LABEL in p.labels


def test_max_g_keeps_its_own_alpha_from_a_schema_4_file() -> None:
    p = hazard_run.params_of(_schema4(), n=N, seed=42, points=N // 16,
                             option_rule=MAX_G)  # fmt: skip
    want0 = np.array(_pooled(BETAS)[repr(0.0)]["12001"])
    assert all((p.alpha[:, c] == want0).all() for c in _POOLED)
    assert (p.alpha[:, 0] == -6.0).all()


def test_the_default_rule_is_smooth_and_a_real_file_needs_its_alpha() -> None:
    p = hazard_run.params_of(_schema4(), n=N, seed=42, points=N // 16)
    assert (p.alpha[:, 0] == -1.0).all()  # the smooth file's 1-unit alpha at beta 0
    f = _file(planted=False, alpha_draws_by_beta=_by_beta(BETAS),
              alpha_pooled_2_4_by_beta=_pooled(BETAS),
              pooled_2_4_label=fitted.POOLED_LABEL)  # fmt: skip
    with pytest.raises(ValueError, match="alpha_smooth_by_beta"):
        hazard_run.params_of(f, n=N, seed=42, points=N // 16, option_rule=SMOOTH)
    planted = hazard_run.params_of(_file(planted=True), n=N, seed=42, points=N // 16,
                                   option_rule=SMOOTH)  # fmt: skip
    assert (planted.alpha == -6.0).all()  # a planted file keeps its alpha, labelled


@pytest.mark.parametrize(
    "bad",
    [{"0.0": {"12001": [[-1.0] * C] * N}},
     {**{repr(b): {"12001": [[-1.0] * C] * N} for b in BETAS},
      "0.0": {"12001": [[-1.0] * C] * 3}}],
)  # fmt: skip
def test_a_bad_smooth_alpha_is_refused(bad: dict[str, Any]) -> None:
    f = _schema4()
    f.alpha_smooth_by_beta = bad
    with pytest.raises(ValueError, match="alpha_smooth_by_beta"):
        hazard_run.params_of(f, n=N, seed=42, points=N // 16, option_rule=SMOOTH)


def test_the_pooled_fill_reads_the_files_pooled_column_whatever_the_rule_order(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The schema 4 file stores the pooled 2-4 alpha in the 2-units column
    (fit_write.smooth_target); the fill reads that column by name, not by the
    first pooled class of the protocol map."""
    from b2p import fit_write, protocol

    assert hazard_run.SMOOTH_POOLED_COLUMN == CLASSES[fit_write.TWO] == "2-units"
    real = protocol.option_class_rule()
    swapped = {"3-4 units": real["3-4 units"], "2-units": real["2-units"],
               "5+ units": real["5+ units"], "1-unit": real["1-unit"]}  # fmt: skip
    monkeypatch.setattr(protocol, "option_class_rule", lambda *a, **k: swapped)
    p = hazard_run.params_of(_schema4(), n=N, seed=42, points=N // 16,
                             option_rule=SMOOTH)  # fmt: skip
    want = np.array(_smooth_by(BETAS)[repr(0.0)]["12001"])
    two = CLASSES.index("2-units")
    for c in _POOLED:
        assert (p.alpha[:, c] == want[:, two]).all(), CLASSES[c]
    assert np.isfinite(p.alpha).all()
