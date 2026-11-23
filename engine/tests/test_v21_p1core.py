# These tests check P1 core (v3/V21-p1core, lead GO 2026-11-22): methods.smooth_max
# computes the log-sum-exp and the softmax shares once for a block whose v rows are
# bit-identical in every draw (beta 0 with a draw-free alpha) and broadcasts them,
# with the same bytes and the same refusals as the per-draw pass. Session V26-sobol
# made them (tests first); every number is random or planted, never real.
import dataclasses
from typing import Any

import numpy as np
import pytest
from b2p import hazard, methods
from test_hazard import _draws, _parcels
from test_v21_fastpath import _same
from test_v21_rdev import _r_draws, _terms, _with

SMOOTH = methods.resolve(
    {
        **methods.default_methods(),
        "option_rule": methods.ref("option_rule", "smooth_max"),
        "demand_ceiling": methods.ref("demand_ceiling", "none"),
    }
)


def _inputs(
    seed: int, d: int, m: int, k: int, beta0: bool, free: bool, negzero: bool = False
) -> tuple[Any, ...]:
    """smooth_max inputs with invalid slots, -inf margins, an unfit class (-inf
    alpha), a zero and a negative-zero alpha, several counties."""
    rng = np.random.default_rng(seed)
    c, n_c = 4, 3
    valid = rng.random((m, k)) < 0.7
    valid[0] = False  # a lot with no valid option
    g = rng.normal(0.0, 0.4, (d, m, k))
    g[:, ~valid] = -np.inf
    if m > 1 and k and not beta0:  # at beta 0, 0 x -inf is NaN: refused (below)
        g[:, 1, 0] = -np.inf  # a valid slot with g -inf
    alpha = rng.normal(-3.0, 1.0, (d, n_c, c))
    if free:
        alpha = np.repeat(alpha[:1], d, axis=0)
    alpha[:, 0, 1] = -np.inf  # an unfit class
    alpha[:, 1, 2] = 0.0
    if negzero:  # -0 + (+-0 from beta 0 x g) has a sign that follows g's sign
        alpha[:, 2, 3] = -0.0
    shock = rng.normal(0.0, 0.4, (d, n_c))
    beta = np.zeros(d) if beta0 else np.abs(rng.normal(0.08, 0.05, d))
    county = rng.integers(0, n_c, m)
    units = rng.choice([1.0, 2.0, 4.0, 48.0], (m, k)) * valid
    cls = np.where(valid, rng.integers(0, c, (m, k)), 0)
    return g, alpha, shock, beta, county, units, cls, valid


def _old(monkeypatch: pytest.MonkeyPatch, fn: Any, *a: Any, **k: Any) -> Any:
    """fn with the static split off: the per-draw pass of e8d8b47."""
    with monkeypatch.context() as mp:
        mp.setattr(methods, "_draw_free", lambda *x: False)
        return fn(*a, **k)


def _bytes(x: Any) -> list[bytes]:
    return [np.ascontiguousarray(a).tobytes() for a in x]


@pytest.mark.parametrize("seed", range(6))
@pytest.mark.parametrize("k", [1, 3, 7, 8, 11])  # slot-major (<= 7) and (d, m, K)
@pytest.mark.parametrize(
    ("beta0", "free"), [(True, True), (True, False), (False, True)]
)
@pytest.mark.parametrize("d", [1, 2, 33])
def test_smooth_max_keeps_every_byte(
    seed: int, k: int, beta0: bool, free: bool, d: int,
    monkeypatch: pytest.MonkeyPatch,
) -> None:  # fmt: skip
    a = _inputs(seed, d, 41, k, beta0, free)
    seen: list[bool] = []
    real = methods._draw_free

    def spy(*x: Any) -> bool:
        seen.append(real(*x))
        return seen[-1]

    monkeypatch.setattr(methods, "_draw_free", spy)
    new = methods.smooth_max(*a)
    assert _bytes(new) == _bytes(_old(monkeypatch, methods.smooth_max, *a))
    # the split is taken exactly where every draw's v is the same bits
    assert any(seen) is (beta0 and free and d > 1)


@pytest.mark.parametrize("seed", range(6))
@pytest.mark.parametrize("k", [3, 9])
def test_a_negative_zero_alpha_keeps_every_byte(
    seed: int, k: int, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A -0 alpha with g of either sign gives v = +0 or -0 by draw: the rows are not
    the same bits, so the per-draw pass runs (whatever the split decides, the bytes
    are the old ones)."""
    a = _inputs(seed, 17, 41, k, True, True, negzero=True)
    new = methods.smooth_max(*a)
    assert _bytes(new) == _bytes(_old(monkeypatch, methods.smooth_max, *a))


@pytest.mark.parametrize("seed", range(4))
@pytest.mark.parametrize("k", [3, 9])
@pytest.mark.parametrize("bad", [np.nan, np.inf])
@pytest.mark.parametrize("where", ["every draw", "one draw"])
def test_a_non_finite_v_is_refused_with_the_same_message(
    seed: int, k: int, bad: float, where: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    g, alpha, *rest = _inputs(seed, 9, 30, k, True, True)
    valid = rest[-1]
    i, j = np.argwhere(valid)[0]
    if where == "every draw":
        alpha[:, :, :] = alpha[:1]
        g[:, i, j] = bad  # 0 x NaN or 0 x inf is NaN in every draw
    else:
        g[4, i, j] = bad  # one draw only: v differs, so the per-draw pass runs
    with pytest.raises(ValueError) as old:
        _old(monkeypatch, methods.smooth_max, g, alpha, *rest)
    with pytest.raises(ValueError) as new:
        methods.smooth_max(g, alpha, *rest)
    assert str(new.value) == str(old.value)


# ---- through hazard.evaluate (the fast path's free atoms and the full pass) -------


def _draw_free_alpha(u: Any) -> Any:
    a = np.asarray(u.alpha)
    return dataclasses.replace(
        u,
        alpha=np.ascontiguousarray(np.broadcast_to(a[:1], a.shape)),
        alpha_adu=np.ascontiguousarray(
            np.broadcast_to(np.asarray(u.alpha_adu)[:1], np.shape(u.alpha_adu))
        ),
        beta=np.zeros(u.n),
    )


def _outcome(fn: Any) -> Any:
    try:
        return ("ok", fn())
    except ValueError as exc:
        return ("refused", str(exc))


def _same_outcome(a: Any, b: Any) -> None:
    assert a[0] == b[0], (a, b)
    if a[0] == "ok":
        _same(a[1], b[1])
    else:
        assert a[1] == b[1]


@pytest.mark.parametrize("seed", range(8))
@pytest.mark.parametrize("rdev", ["none", "terms", "terms, draws without r_dev"])
@pytest.mark.parametrize("fast", [True, False])
def test_evaluate_keeps_every_byte_and_refusal(
    seed: int, rdev: str, fast: bool, monkeypatch: pytest.MonkeyPatch
) -> None:
    base = _parcels(seed, 900, 3, 4, 2)
    u = _draw_free_alpha(_draws(seed, 48, 2))
    atoms = base
    if rdev != "none":
        atoms = _with(base, _terms(base, seed, 0.5))
        if rdev == "terms":
            u = _r_draws(u, seed)
    seen: list[bool] = []
    real = methods._draw_free

    def spy(*x: Any) -> bool:
        seen.append(real(*x))
        return seen[-1]

    with monkeypatch.context() as mp:
        mp.setattr(methods, "_draw_free", spy)
        new = _outcome(lambda: hazard.evaluate(atoms, u, methods=SMOOTH, fast=fast))
    old = _outcome(
        lambda: _old(monkeypatch, hazard.evaluate, atoms, u, methods=SMOOTH, fast=fast)
    )
    _same_outcome(new, old)
    if rdev == "terms, draws without r_dev":
        assert new[0] == "refused" and "have no r_dev" in new[1]
    else:
        assert any(seen)  # the split ran (beta 0, draw-free alpha)


@pytest.mark.parametrize("seed", range(4))
@pytest.mark.parametrize("drawn", ["alpha", "beta"])
def test_evaluate_at_a_drawn_alpha_or_beta_is_unchanged(
    seed: int, drawn: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    atoms = _parcels(seed, 900, 3, 4, 2)
    u = _draws(seed, 48, 2)  # alpha and beta drawn
    if drawn == "alpha":
        u = dataclasses.replace(u, beta=np.zeros(48))
    new = _outcome(lambda: hazard.evaluate(atoms, u, methods=SMOOTH))
    old = _outcome(lambda: _old(monkeypatch, hazard.evaluate, atoms, u, methods=SMOOTH))
    _same_outcome(new, old)


@pytest.mark.parametrize("seed", range(4))
@pytest.mark.parametrize("k", [3, 9])  # slot-major and (d, m, K)
def test_one_draw_one_ulp_away_is_never_split(
    seed: int, k: int, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Checker gap M1 (lead 2026-11-22): with the cheap gate forced open, a single
    draw whose v is 1 ulp from draw 0 must be refused by _draw_free alone (bits, not
    a tolerance), so the per-draw pass runs and the bytes are the old ones."""
    g, alpha, shock, beta, county, units, cls, valid = _inputs(
        seed, 9, 41, k, True, True
    )
    fin = valid & np.isfinite(alpha[0][county[:, None], cls])  # a finite alpha
    i, j = np.argwhere(fin)[0]
    c = int(county[i])
    alpha[5, c, cls[i, j]] = np.nextafter(alpha[5, c, cls[i, j]], np.inf)
    a = (g, alpha, shock, beta, county, units, cls, valid)
    seen: list[bool] = []
    real = methods._draw_free

    def spy(*x: Any) -> bool:
        seen.append(real(*x))
        return seen[-1]

    monkeypatch.setattr(methods, "_maybe_draw_free", lambda *x: True)
    monkeypatch.setattr(methods, "_draw_free", spy)
    new = methods.smooth_max(*a)
    assert seen == [False]  # the v check saw the 1 ulp and refused the split
    monkeypatch.undo()
    assert _bytes(new) == _bytes(_old(monkeypatch, methods.smooth_max, *a))
