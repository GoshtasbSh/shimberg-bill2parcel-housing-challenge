"""These tests check b2p.smooth, the smooth best-hazard rule (protocol option_class_rule
2.0.0, team lead decision 2026-11-19): z = log sum over valid options of
exp(alpha_c + beta g), softmax class shares, alpha solved per draw to the class
targets. Session V20 made them; every number is planted.
"""

import math
from pathlib import Path
from typing import Any

import numpy as np
import pytest
from b2p import fit, fitted, protocol, smooth
from b2p import fit_write as fw
from b2p.hazard import CLASSES
from test_fit_floor import atoms, neutral, pair

C = len(CLASSES)
ONE, TWO, THREE_FOUR, FIVE = 0, 1, 2, 3
BETAS = [0.0, 0.02, 0.04, 0.06, 0.08]


def mixed(seed: int = 5, lots: int = 80) -> Any:
    """Lots with a 1-unit, a 2-unit, a 3-unit and a 6-unit option; some options not
    valid, so lots differ in what they can build."""
    rng = np.random.default_rng(seed)
    g = rng.uniform(-0.6, 0.4, (lots, 4))
    units = np.tile([1.0, 2.0, 3.0, 6.0], (lots, 1))
    valid = rng.uniform(size=(lots, 4)) < 0.7
    valid[:, 0] |= ~valid.any(axis=1)
    return atoms(g, units, valid)


def target(a: Any, u: Any, sd: float, alpha: Any, beta: float) -> Any:
    """A reachable annual target: the five-year class units of a known alpha over 5
    (the fit calibrates the five-year units to 5 x target, calibration fix
    2026-12-07)."""
    prep = smooth.prepare(fw.pool_2_4(a), u)
    return smooth.class_units(prep, alpha, beta, sd, five=True)[0].mean(axis=0) / 5.0


def five_units(a: Any, u: Any, alpha: Any, beta: float, sd: float) -> Any:
    """The five-year class units over 5 per draw, the quantity the fit calibrates."""
    prep = smooth.prepare(fw.pool_2_4(a), u)
    return smooth.class_units(prep, alpha, beta, sd, five=True)[0] / 5.0


def known(n: int) -> Any:
    a = np.tile([-2.0, -3.5, -np.inf, -2.5], (n, 1))
    return a


def test_one_option_per_lot_is_the_max_g_fit() -> None:
    """log-sum-exp of one option is that option: the smooth solver on annual units
    (five False) equals fit.fit_alpha when every lot has one valid option; the fitted
    file's smooth alpha (five-year calibration) reproduces 5 x the target."""
    base, _ = pair(seed=3, lots=60)
    one = np.zeros_like(np.asarray(base.valid))
    one[:, 0] = True
    import dataclasses

    b1 = dataclasses.replace(base, valid=one)
    u = neutral(3)
    t = np.zeros((1, C))
    t[0, THREE_FOUR] = 2.0
    for b in (0.0, 0.05):
        want = fit.fit_alpha(fit.picked(b1, u), np.full(3, b), t, 0.3).alpha[:, 0, :]
        prep = smooth.prepare(fw.pool_2_4(b1), u)
        annual = smooth.fit_alpha(prep, b, fw.smooth_target(t)[0], 0.3).alpha
        assert np.allclose(annual[:, TWO], want[:, THREE_FOUR], rtol=0, atol=1e-9)
        got = fw.smooth_by_beta(b1, u, t, 0.3, [b])[repr(b)][:, 0, :]
        assert np.isneginf(got[:, [ONE, THREE_FOUR, FIVE]]).all()
        five = five_units(b1, u, got, b, 0.3)
        assert np.all(np.abs(five[:, TWO] / 2.0 - 1) <= 1e-9)
        assert (got[:, TWO] > annual[:, TWO]).all()  # five-year needs a higher alpha


def test_a_new_legal_option_never_lowers_the_hazard() -> None:
    a = mixed()
    u = neutral(2)
    alpha = known(2)
    for b in (0.0, 0.08):
        z0 = smooth.log_odds(smooth.prepare(fw.pool_2_4(a), u), alpha, b)
        import dataclasses

        more = dataclasses.replace(a, valid=np.ones_like(np.asarray(a.valid)))
        z1 = smooth.log_odds(smooth.prepare(fw.pool_2_4(more), u), alpha, b)
        assert np.all(z1 >= z0 - 1e-12)
        assert np.any(z1 > z0)


def test_the_jacobian_is_the_finite_difference() -> None:
    a = mixed()
    u = neutral(2)
    prep = smooth.prepare(fw.pool_2_4(a), u)
    alpha = known(2)
    for five in (False, True):
        units, jac = smooth.class_units(prep, alpha, 0.05, 0.4, five=five, jac=True)
        for e in (ONE, TWO, FIVE):
            h = 1e-6
            up, dn = alpha.copy(), alpha.copy()
            up[:, e] += h
            dn[:, e] -= h
            hi = smooth.class_units(prep, up, 0.05, 0.4, five=five)[0]
            lo = smooth.class_units(prep, dn, 0.05, 0.4, five=five)[0]
            fd = (hi - lo) / (2 * h)
            live = [ONE, TWO, FIVE]
            assert np.allclose(jac[:, live, e], fd[:, live], rtol=1e-6, atol=1e-8)


@pytest.mark.parametrize("sd", [0.0, 0.79])
def test_the_fit_reproduces_the_class_targets_at_every_beta_and_draw(sd: float) -> None:
    a = mixed()
    u = neutral(4)
    t = target(a, u, sd, known(4), 0.0)[None, :]
    got = fw.smooth_by_beta(a, u, t, sd, BETAS)
    assert list(got) == [repr(b) for b in BETAS]
    prep = smooth.prepare(fw.pool_2_4(a), u)
    for b in BETAS:
        al = got[repr(b)][:, 0, :]
        assert np.isneginf(al[:, THREE_FOUR]).all()
        units = smooth.class_units(prep, al, b, sd, five=True)[0] / 5.0
        for k in (ONE, TWO, FIVE):
            assert np.all(np.abs(units[:, k] / t[0, k] - 1) <= 1e-9)
    assert np.allclose(got["0.0"][:, 0, ONE], -2.0, atol=1e-8)  # the planted alpha


def test_the_pooled_target_sums_2_and_3_4_units_and_keeps_the_others() -> None:
    t = np.array([[5.0, 2.0, 0.75, 9.0]])
    assert fw.smooth_target(t).tolist() == [[5.0, 2.75, 0.0, 9.0]]
    assert t.tolist() == [[5.0, 2.0, 0.75, 9.0]]


def test_an_unreachable_target_is_unfit_never_a_fake_alpha() -> None:
    a = mixed()
    u = neutral(2)
    t = np.zeros((1, C))
    t[0, ONE] = 1e6  # more 1-unit units than the lots hold
    t[0, FIVE] = 3.0
    got = fw.smooth_by_beta(a, u, t, 0.0, [0.0])["0.0"][:, 0, :]
    assert np.isnan(got[:, ONE]).all()


def test_chunks_give_the_same_alpha() -> None:
    a = mixed()
    u = neutral(5)
    t = target(a, u, 0.3, known(5), 0.0)[None, :]
    whole = fw.smooth_by_beta(a, u, t, 0.3, [0.0, 0.05], chunk=64)
    parts = fw.smooth_by_beta(a, u, t, 0.3, [0.0, 0.05], chunk=2)
    for k in whole:
        assert np.array_equal(whole[k], parts[k], equal_nan=True)


def test_more_counties_are_refused() -> None:
    a = mixed()
    u = neutral(2)
    with pytest.raises(ValueError, match="one county"):
        fw.smooth_by_beta(a, u, np.ones((2, C)), 0.0, [0.0])


def test_the_e_split_of_an_unchanged_pair_is_zero() -> None:
    base, _ = pair(seed=3, lots=60)
    u = neutral(2)
    alpha = np.tile([-np.inf, -2.0, -np.inf, -2.5], (2, 1))
    r = smooth.e_at(fw.pool_2_4(base), fw.pool_2_4(base), u, alpha, 0.0, 0.3, 5e4, 1e3)
    assert r.e == 0.0 and r.capacity_bound == 0.0 and r.u0 == r.u1


def test_the_e_split_holds_the_base_shares_for_the_capacity_bound() -> None:
    """At beta > 0 the +10% margins move the shares (the option switch); the capacity
    bound holds the base shares. At beta 0 the shares do not read g, so the split is
    all capacity bound."""
    base, plus = pair(seed=3, lots=60)
    u = neutral(2)
    alpha = np.tile([-np.inf, -2.0, -np.inf, -2.5], (2, 1))
    b0, bp = fw.pool_2_4(base), fw.pool_2_4(plus)
    zero = smooth.e_at(b0, bp, u, alpha, 0.0, 0.3, 5e4, 1e3)
    assert zero.capacity_bound == pytest.approx(zero.e, rel=1e-12)
    r = smooth.e_at(b0, bp, u, alpha, 2.0, 0.3, 5e4, 1e3)
    assert r.e > 0 and r.capacity_bound > 0 and r.capacity_bound != r.e
    pb = smooth.prepare(b0, u)
    t0 = smooth.class_units(pb, alpha, 2.0, 0.3, five=True)[0].sum(axis=1).mean()
    th = smooth.class_units(smooth.held(pb, bp), alpha, 2.0, 0.3, five=True)[0]
    lg = math.log1p(fit.CHANGE)
    assert r.capacity_bound == pytest.approx(
        math.log((5e4 + 1e3 * th.sum(axis=1).mean()) / (5e4 + 1e3 * t0)) / lg
    )


# --- the registered rule and the fitted fields --------------------------------------


def test_the_registered_rule_is_the_smooth_best_hazard() -> None:
    r = protocol.option_rule()
    assert r.version == "2.0.0" and r.choice_scale == 1.0
    assert r.pick == protocol.SMOOTH_PICK
    assert r.hazard_class["3-4 units"] == protocol.POOLED_2_4
    assert protocol.option_class_rule() == r.hazard_class


def _rule_file(tmp: Path, body: str) -> tuple[Path, Path]:
    import hashlib

    path = tmp / "protocol.yaml"
    path.write_text(f"schema_version: 1\n{body}beta_floor: {{}}\n", encoding="utf-8")
    sha = tmp / "protocol.sha256"
    digest = hashlib.sha256(protocol.canonical(path.read_text()).encode()).hexdigest()
    sha.write_text(f"{digest}  protocol.yaml\n", encoding="utf-8")
    return path, sha


_OK = ("option_class_rule:\n  version: 2.0.0\n"
       f"  pick: {protocol.SMOOTH_PICK}\n"
       "  choice_scale:\n    value: 1.0\n"
       "  hazard_class:\n"
       "    1-unit: 1-unit\n    2-units: 2-4 units pooled\n"
       "    3-4 units: 2-4 units pooled\n    5+ units: 5+ units\n")  # fmt: skip


@pytest.mark.parametrize(
    ("body", "match"),
    [
        (_OK.replace("version: 2.0.0", "version: 1.0.0"), "version"),
        (_OK.replace(f"pick: {protocol.SMOOTH_PICK}", "pick: max g"), "pick"),
        (_OK.replace("value: 1.0", "value: 2.0"), "choice_scale"),
    ],
)
def test_a_bad_smooth_rule_is_refused(tmp_path: Path, body: str, match: str) -> None:
    p, s = _rule_file(tmp_path, body)
    with pytest.raises(ValueError, match=match):
        protocol.option_rule(p, s)


def test_a_planted_smooth_rule_reads(tmp_path: Path) -> None:
    p, s = _rule_file(tmp_path, _OK)
    assert protocol.option_rule(p, s).version == "2.0.0"


def _by(n: int = 64, keys: list[float] | None = None) -> dict[str, Any]:
    from test_fitted import alpha_rows

    keys = BETAS if keys is None else keys
    return {repr(b): {"12001": alpha_rows(n)} for b in keys}


def _real(**over: Any) -> fitted.Fitted:
    from test_fit_write import _pooled
    from test_fitted import planted

    kw: dict[str, Any] = {"alpha_draws_by_beta": _by(),
                          "beta_sweep_label": fitted.SWEEP_LABEL,
                          "alpha_pooled_2_4_by_beta": _pooled(),
                          "pooled_2_4_label": fitted.POOLED_LABEL,
                          "alpha_smooth_by_beta": _by(),
                          "smooth_label": fitted.SMOOTH_LABEL}  # fmt: skip
    return planted(**(kw | over))


def test_a_real_file_needs_the_smooth_alpha(tmp_path: Path) -> None:
    from test_fitted import _protocol

    path, sha = _protocol(tmp_path, 0.12)
    f = _real(planted=False, alpha_smooth_by_beta=None)
    with pytest.raises(ValueError, match="alpha_smooth_by_beta"):
        fitted.write(f, tmp_path / "fitted", path, sha)


def test_the_smooth_alpha_round_trips(tmp_path: Path) -> None:
    from test_fitted import _protocol

    path, sha = _protocol(tmp_path, 0.12)
    out = fitted.write(_real(), tmp_path / "fitted", path, sha)
    got = fitted.load("12001", out.stem.split("-")[1], tmp_path / "fitted", path, sha,
                      allow_planted=True)  # fmt: skip
    assert got.smooth_label == fitted.SMOOTH_LABEL
    assert got.alpha_smooth_by_beta is not None
    a = np.asarray(got.alpha_smooth_by_beta["0.04"]["12001"], dtype=float)
    assert a.shape == (64, C) and math.isnan(a[5, 0])


@pytest.mark.parametrize(
    ("over", "match"),
    [
        ({"alpha_smooth_by_beta": _by(keys=BETAS[:4])}, "same betas"),
        ({"alpha_smooth_by_beta": _by(n=63)}, "rows"),
        ({"smooth_label": "x"}, "smooth_label"),
    ],
)
def test_bad_smooth_fields_are_refused(
    tmp_path: Path, over: dict[str, Any], match: str
) -> None:
    from test_fitted import _protocol

    path, sha = _protocol(tmp_path, 0.12)
    with pytest.raises(ValueError, match=match):
        fitted.write(_real(**over), tmp_path / "fitted", path, sha)


def test_a_saturated_class_is_still_solved() -> None:
    """A 2-unit option whose beta g is so large that P is exactly 1.0 makes the
    Jacobian column 0 (V20-fit real draws 254 and 848 at beta >= 0.06). Units still
    fall to 0 as alpha falls, so the root exists and must be found."""
    rng = np.random.default_rng(9)
    lots = 40
    g = rng.uniform(-0.5, 0.5, (lots, 2))
    g[0, 0] = 2000.0  # beta g = 200 at beta 0.1: P = 1.0 in float
    units = np.tile([2.0, 6.0], (lots, 1))
    valid = np.ones((lots, 2), bool)
    a = atoms(g, units, valid)
    u = neutral(2)
    t = np.zeros((1, C))
    t[0, TWO] = 0.3  # five-year 1.5, below the saturated lot's 2 units
    t[0, FIVE] = 3.0
    got = fw.smooth_by_beta(a, u, t, 0.3, [0.1])["0.1"][:, 0, :]
    assert np.isfinite(got[:, [TWO, FIVE]]).all()
    assert (got[:, TWO] < -150).all()
    units_ = five_units(a, u, got, 0.1, 0.3)
    for k in (TWO, FIVE):
        assert np.all(np.abs(units_[:, k] / t[0, k] - 1) <= 1e-9)
