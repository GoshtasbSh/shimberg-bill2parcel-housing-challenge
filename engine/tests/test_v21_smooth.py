# These tests check the smooth best-hazard option rule (team lead decision 2026-11-19,
# lead GO for planted data only; not registered until V20 registers it): z = log sum
# over valid options of exp(alpha_c + beta x g) + shock, class units by softmax
# shares, the shared lse helper V20's fit reads, and its g-free fast path at beta 0.
# Session V21 made them; every number is random or planted.
import dataclasses
import math
from typing import Any

import numpy as np
import pytest
from b2p import hazard, methods
from scipy.special import expit
from test_hazard import _draws
from test_v21_adu import _two_sides

N = 64
C = len(hazard.CLASSES)


def _arrays(seed: int, d: int = 8, m: int = 40, k: int = 5) -> dict[str, Any]:
    rng = np.random.default_rng(seed)
    valid = rng.random((m, k)) < 0.6
    g = np.where(valid[None], rng.normal(0.0, 1.0, (d, m, k)), -np.inf)
    return {
        "g": g,
        "alpha": rng.uniform(-6.0, -0.5, (d, 2, C)),
        "shock": rng.normal(0.0, 0.5, (d, 2)),
        "beta": rng.uniform(0.0, 1.5, d),
        "county": rng.integers(0, 2, m),
        "units": np.where(valid, rng.choice([1.0, 2.0, 4.0, 6.0], (m, k)), 0.0),
        "cls": rng.integers(0, C, (m, k)),
        "valid": valid,
    }


def _call(rule: Any, x: dict[str, Any]) -> tuple[Any, Any]:
    return rule(x["g"], x["alpha"], x["shock"], x["beta"], x["county"], x["units"],
                x["cls"], x["valid"])  # fmt: skip


def test_the_rule_matches_a_per_atom_oracle_loop() -> None:  # (a)
    x = _arrays(1)
    by_class, keep = _call(methods.smooth_max, x)
    d, m, k = x["g"].shape
    for t in range(d):
        for i in range(m):
            vs = [(x["alpha"][t, x["county"][i], x["cls"][i, j]]
                   + x["beta"][t] * x["g"][t, i, j], j)
                  for j in range(k) if x["valid"][i, j]]  # fmt: skip
            want = np.zeros(C)
            if vs:
                top = max(v for v, _ in vs)
                s = sum(math.exp(v - top) for v, _ in vs)
                z = math.log(s) + top + x["shock"][t, x["county"][i]]
                p = float(expit(z))
                five = 1.0 - (1.0 - p) ** 5
                for v, j in vs:
                    want[x["cls"][i, j]] += (
                        five * math.exp(v - top) / s * x["units"][i, j]
                    )
                kp = (1.0 - p) ** 5
            else:
                kp = 1.0
            assert by_class[t, i] == pytest.approx(want, rel=1e-12, abs=1e-300)
            assert keep[t, i] == pytest.approx(kp, rel=1e-12)


def test_one_valid_option_gives_max_g_bytes() -> None:  # (b)
    x = _arrays(2)
    rng = np.random.default_rng(2)
    one = np.zeros_like(x["valid"])
    one[np.arange(one.shape[0]), rng.integers(0, one.shape[1], one.shape[0])] = True
    one[::7] = False  # some lots with no valid option
    x["valid"] = one
    x["g"] = np.where(one[None], x["g"], -np.inf)
    x["g"] = np.where(np.isfinite(x["g"]), x["g"], -np.inf)
    x["g"][:, one] = np.random.default_rng(3).normal(0, 1, (x["g"].shape[0], one.sum()))
    x["units"] = np.where(one, 3.0, 0.0)
    a, ka = _call(methods.smooth_max, x)
    b, kb = _call(methods.max_g, x)
    assert a.tobytes() == b.tobytes() and ka.tobytes() == kb.tobytes()


def test_unfit_classes_add_no_units_and_never_nan() -> None:  # (d)
    x = _arrays(4)
    x["alpha"][:, :, 2] = -np.inf
    by_class, keep = _call(methods.smooth_max, x)
    assert np.isfinite(by_class).all() and np.isfinite(keep).all()
    assert (by_class[:, :, 2] == 0.0).all()
    x["alpha"][:] = -np.inf  # every class unfit: no units, keep 1
    by_class, keep = _call(methods.smooth_max, x)
    assert (by_class == 0.0).all() and (keep == 1.0).all()


def test_shares_sum_to_one_where_an_option_is_valid() -> None:  # (e)
    x = _arrays(5)
    v = (
        x["alpha"][:, x["county"][:, None], x["cls"]]
        + x["beta"][:, None, None] * x["g"]
    )
    lse, share = methods.lse_shares(v, x["valid"])
    anyv = x["valid"].any(axis=1)
    assert np.allclose(share.sum(axis=2)[:, anyv], 1.0, rtol=0, atol=1e-15)
    assert (share[:, ~anyv] == 0.0).all() and (lse[:, ~anyv] == -np.inf).all()
    assert (share[:, ~x["valid"]] == 0.0).all()
    big = np.where(x["valid"][None], 800.0, 0.0)  # no overflow: shifted by the max
    lse, share = methods.lse_shares(big, x["valid"])
    assert np.isfinite(lse[:, anyv]).all() and np.isfinite(share).all()
    w = v.copy()
    methods.lse_shares(w, x["valid"])
    assert np.array_equal(w, v, equal_nan=True)  # the input is never overwritten


def test_the_choice_scale_is_1_and_labelled_an_estimate() -> None:  # (f)
    assert methods.SMOOTH_CHOICE_SCALE == 1.0
    assert methods.SMOOTH_CHOICE_LABEL.startswith("estimate")


# --- evaluate: the g-free fast path at beta 0 (c) ------------------------------------


def _smooth() -> methods.Resolved:
    return methods.resolve(methods.default_methods())._replace(
        option_rule=methods.smooth_max
    )


@pytest.mark.parametrize("seed", [41, 42, 43])
@pytest.mark.parametrize("beta", [0.0, 0.3])
def test_smooth_fast_path_gives_the_bytes_of_the_full_pass(
    seed: int, beta: float
) -> None:
    atoms, _ = _two_sides(seed)
    u = dataclasses.replace(_draws(seed, N, 2), beta=np.full(N, beta))
    lim = np.full(atoms.n_rows, 40.0)
    run = _smooth()
    fast = hazard.evaluate(atoms, u, ceiling=lim, methods=run)
    full = hazard.evaluate(atoms, u, ceiling=lim, methods=run, fast=False)
    assert fast.units.tobytes() == full.units.tobytes()
    assert fast.uncapped.tobytes() == full.uncapped.tobytes()
    assert fast.adu.tobytes() == full.adu.tobytes()


def test_at_beta_0_no_certified_atom_is_priced(monkeypatch: pytest.MonkeyPatch) -> None:
    atoms, _ = _two_sides(41)
    u = dataclasses.replace(_draws(41, N, 2), beta=np.zeros(N))
    free = hazard.g_free(atoms, u, None, methods.smooth_max)
    nv = np.asarray(atoms.valid).sum(axis=1)
    assert free is not None and free[nv >= 2].any() and free[nv == 0].all()
    calls: list[int] = []
    real = hazard._Block.g

    def spy(self: Any, *x: Any, **k: Any) -> Any:
        calls.append(self.valid.shape[0])
        return real(self, *x, **k)

    monkeypatch.setattr(hazard._Block, "g", spy)
    hazard.evaluate(atoms, u, methods=_smooth()._replace(
        demand_ceiling=methods.resolve(
            {**methods.default_methods(),
             "demand_ceiling": methods.ref("demand_ceiling", "none")}
        ).demand_ceiling))  # fmt: skip
    assert sum(calls) == int((~free).sum()) * (-(-N // hazard._TILE_DRAWS))


def test_above_beta_0_only_empty_atoms_are_free_for_smooth() -> None:
    atoms, _ = _two_sides(42)
    u = dataclasses.replace(_draws(42, N, 2), beta=np.full(N, 0.3))
    free = hazard.g_free(atoms, u, None, methods.smooth_max)
    nv = np.asarray(atoms.valid).sum(axis=1)
    assert free is not None and (free == (nv == 0)).all()


def test_settle_stays_off_for_smooth() -> None:
    assert not hazard.settle_allowed(methods.smooth_max)
    atoms, _ = _two_sides(43)
    u = _draws(43, N, 2)
    hazard.block_sums(atoms, u, methods=_smooth(), settle=True)  # dense, no error


# --- smooth_max@2.0.0 is the registered default (protocol b5e2ee1f, lead GO) --------

from b2p import smooth  # noqa: E402


def test_smooth_max_2_0_0_is_the_registry_default_option_rule() -> None:
    assert methods.default_methods()["option_rule"] == "smooth_max@2.0.0"
    spec = methods.spec_of("option_rule", "smooth_max@2.0.0")
    assert spec.fn is methods.smooth_max and spec.needs_refit
    assert not spec.monotone_in_z  # settle off until its interval settle is proven
    run = methods.resolve(methods.default_methods())
    assert run.option_rule is methods.smooth_max
    assert not hazard.settle_allowed(run.option_rule)
    assert methods.spec_of("option_rule", "max_g@1.0.0").fn is methods.max_g


def _prepared(seed: int) -> tuple[Any, Any, Any]:
    atoms, _ = _two_sides(seed)
    u = _draws(seed, N, 2)
    return atoms, u, smooth.prepare(atoms, u)


def test_b2p_smooth_and_the_engine_share_one_lse_and_shares() -> None:
    """Parity (lead decision: home methods.lse_shares): b2p.smooth's z and shares
    are the bytes of lse_shares on the same v."""
    atoms, u, p = _prepared(46)
    alpha = np.asarray(u.alpha)[:, 0, :]
    for beta in (0.0, 0.4):
        z, sh = smooth._weights(p, alpha, beta)
        al = alpha[np.arange(u.n)[:, None, None], p.cls[None]]
        with np.errstate(invalid="ignore"):
            v = al + beta * p.g
        lz, ls = methods.lse_shares(v, p.ok)
        assert z.tobytes() == lz.tobytes() and sh.tobytes() == ls.tobytes()


def test_engine_class_units_match_b2p_smooth_with_no_shock() -> None:
    """The engine's five-year units per class (smooth_max through hazard.evaluate,
    shock 0, no ceiling) equal b2p.smooth.class_units(five=True, sd 0) within 1e-12;
    with the pooled 2-4 alpha in both columns, 2-units + 3-4 units equal the pooled
    class of V20's pooled atoms (V20's parity assert)."""
    from b2p import fit_write as fw

    atoms, _ = _two_sides(47)
    one = dataclasses.replace(atoms, county=np.zeros_like(atoms.county))
    u = _draws(47, N, 1)
    a = np.array(u.alpha, dtype=np.float64)
    a[:, :, fw.THREE_FOUR] = a[:, :, fw.TWO]  # pooled: one alpha for both classes
    u = dataclasses.replace(u, alpha=a, shock=np.zeros_like(u.shock),
                            beta=np.full(N, 0.3))  # fmt: skip
    none = methods.ref("demand_ceiling", "none")
    nocap = methods.resolve({**methods.default_methods(), "demand_ceiling": none})
    ev = hazard.evaluate(one, u, methods=nocap).units.sum(axis=0)  # (C, n)
    p = smooth.prepare(fw.pool_2_4(one), u)
    pooled_alpha = a[:, 0, :].copy()
    want, _ = smooth.class_units(p, pooled_alpha, 0.3, 0.0, five=True)  # (n, C)
    got = ev.T.copy()
    got[:, fw.TWO] += got[:, fw.THREE_FOUR]
    got[:, fw.THREE_FOUR] = 0.0
    assert np.allclose(got, want, rtol=1e-12, atol=1e-9)


def test_lse_shares_with_no_option_slot_at_all() -> None:
    """b2p.smooth passes atoms with zero slots (K = 0): lse -inf, empty shares."""
    lse, share = methods.lse_shares(np.zeros((3, 5, 0)), np.zeros((5, 0), dtype=bool))
    assert lse.shape == (3, 5) and (lse == -np.inf).all() and share.shape == (3, 5, 0)


@pytest.mark.parametrize("bad", [np.nan, np.inf])
def test_lse_shares_refuses_a_valid_slot_with_nan_or_plus_inf(bad: float) -> None:
    """A valid option whose v is NaN or +inf (a planted g) is refused, never passed
    on as a NaN share or a certain hazard; -inf (an unfit class) stays allowed."""
    x = _arrays(6)
    v = (
        x["alpha"][:, x["county"][:, None], x["cls"]]
        + x["beta"][:, None, None] * x["g"]
    )
    i, j = np.argwhere(x["valid"])[0]
    v[3, i, j] = bad
    with pytest.raises(ValueError, match="refused: a valid option"):
        methods.lse_shares(v, x["valid"])
    v[3, i, j] = -np.inf
    lse, share = methods.lse_shares(v, x["valid"])
    assert np.isfinite(share).all()
    v2 = np.where(x["valid"][None], v, np.nan)  # NaN in invalid slots is masked
    methods.lse_shares(v2, x["valid"])
