# These tests check the g-free fast path of the hazard evaluate (V21, lead decision
# 2026-11-19 item (2)): an atom with no valid option, and at beta 0 an atom with one
# valid option whose g the box bounds certify finite, is never priced per draw, and
# the units, uncapped and ADU arrays are byte-equal to the full pass (fast=False).
# Session V21 made them; every number is random or planted.
import dataclasses
from typing import Any

import numpy as np
import pytest
from b2p import hazard, methods
from test_hazard import _draws
from test_v21_adu import _two_sides

N = 64


def _case(seed: int, beta: float, unfit: bool = False) -> tuple[Any, Any, Any, Any]:
    atoms, _ = _two_sides(seed)
    u = dataclasses.replace(_draws(seed, N, 2), beta=np.full(N, beta))
    if unfit:  # a class with no fit: alpha -inf in every draw (V20 NaN -> -inf)
        a = np.array(u.alpha, dtype=np.float64)
        a[:, :, 2] = -np.inf
        u = dataclasses.replace(u, alpha=a)
    cap = methods.resolve(  # the max_g fast path (V21)
        {
            **methods.default_methods(),
            "option_rule": methods.ref("option_rule", "max_g"),
        }
    )
    lim = np.full(atoms.n_rows, 40.0)
    return atoms, u, cap, lim


def _same(a: hazard.Evaluated, b: hazard.Evaluated) -> None:
    assert a.units.tobytes() == b.units.tobytes()
    assert a.uncapped.tobytes() == b.uncapped.tobytes()
    assert a.adu.tobytes() == b.adu.tobytes()


@pytest.mark.parametrize("seed", [41, 42, 43])
@pytest.mark.parametrize("beta", [0.0, 0.3])
@pytest.mark.parametrize("settle", [True, False])
def test_the_fast_path_gives_the_bytes_of_the_full_pass(
    seed: int, beta: float, settle: bool
) -> None:
    atoms, u, cap, lim = _case(seed, beta)
    fast = hazard.evaluate(atoms, u, ceiling=lim, methods=cap, settle=settle)
    full = hazard.evaluate(atoms, u, ceiling=lim, methods=cap, settle=settle,
                           fast=False)  # fmt: skip
    _same(fast, full)


def test_the_fast_path_keeps_the_bytes_with_an_unfit_class() -> None:
    atoms, u, cap, lim = _case(44, 0.0, unfit=True)
    fast = hazard.evaluate(atoms, u, ceiling=lim, methods=cap)
    _same(fast, hazard.evaluate(atoms, u, ceiling=lim, methods=cap, fast=False))


def _priced(monkeypatch: pytest.MonkeyPatch) -> list[np.ndarray]:
    seen: list[np.ndarray] = []
    real = hazard._Block.g

    def spy(self: Any, *x: Any, **k: Any) -> Any:
        seen.append(self.valid.sum(axis=1))
        return real(self, *x, **k)

    monkeypatch.setattr(hazard._Block, "g", spy)
    return seen


def test_at_beta_0_only_atoms_with_two_or_more_valid_options_are_priced(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    atoms, u, cap, lim = _case(41, 0.0)
    nv = np.asarray(atoms.valid).sum(axis=1)
    assert (nv == 0).any() and (nv == 1).any() and (nv >= 2).any()
    seen = _priced(monkeypatch)
    hazard.evaluate(atoms, u, ceiling=lim, methods=cap, settle=False)
    assert seen and all((s >= 2).all() for s in seen)
    tiles = -(-N // hazard._TILE_DRAWS)
    assert sum(s.size for s in seen) == int((nv >= 2).sum()) * tiles


def test_above_beta_0_only_empty_atoms_are_free_and_single_ones_are_priced(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    atoms, u, cap, lim = _case(41, 0.3)
    nv = np.asarray(atoms.valid).sum(axis=1)
    free = hazard.g_free(atoms, u, None, cap.option_rule)
    assert free is not None and (free == (nv == 0)).all()
    seen = _priced(monkeypatch)
    hazard.evaluate(atoms, u, ceiling=lim, methods=cap, settle=False)
    assert any((s == 1).any() for s in seen)


def test_an_uncertified_single_option_is_priced(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    atoms, u, cap, lim = _case(42, 0.0)
    nv = np.asarray(atoms.valid).sum(axis=1)
    real = hazard._bounds_at

    def unsure(*x: Any, **k: Any) -> hazard.Bounds:
        b = real(*x, **k)
        return b._replace(sure=np.zeros_like(b.sure))

    monkeypatch.setattr(hazard, "_bounds_at", unsure)
    free = hazard.g_free(atoms, u, None, cap.option_rule)
    assert free is not None
    assert (free == (nv == 0)).all()
    monkeypatch.setattr(hazard, "_bounds_at", real)
    free = hazard.g_free(atoms, u, None, cap.option_rule)
    assert free is not None and (free[nv == 1]).any() and not free[nv >= 2].any()


def test_another_option_rule_gets_no_fast_path() -> None:
    atoms, u, _, _ = _case(41, 0.0)
    assert hazard.g_free(atoms, u, None, methods.mnl) is None


# --- checker items on e9922e90 (lead, 2026-11-19) -----------------------------------

from test_v21_rdev import _r_draws, _terms, _with  # noqa: E402


def test_unfit_pooled_draws_give_no_2_to_4_units_on_both_paths() -> None:
    """A pooled 2-4 alpha that is NaN (unfit, read as -inf by with_alpha) or -inf
    in a draw adds 0 units to the 2-units and 3-4 units classes in that draw, and
    the fast path keeps the bytes."""
    from b2p import hazard_draws

    atoms, u, cap, lim = _case(45, 0.0)
    a = np.array(u.alpha, dtype=np.float64)
    pooled = [hazard.CLASSES.index("2-units"), hazard.CLASSES.index("3-4 units")]
    for c in pooled:
        a[0, :, c] = np.nan
        a[1, :, c] = -np.inf
        a[2:, :, c] = 3.0  # a strong hazard elsewhere, so the zeros are not chance
    u = hazard_draws.with_alpha(u, a)
    fast = hazard.evaluate(atoms, u, ceiling=lim, methods=cap)
    _same(fast, hazard.evaluate(atoms, u, ceiling=lim, methods=cap, fast=False))
    for c in pooled:
        assert (fast.units[:, c, :2] == 0.0).all()
        assert (fast.units[:, c, 2:] > 0.0).any()
    assert np.isfinite(fast.units).all()


def test_an_r_dev_atom_with_one_option_at_beta_0_is_priced_not_skipped(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from test_hazard import _parcels

    base = _parcels(7, 1500, 3, 4, 2)
    terms = _terms(base, 7, 0.5)
    atoms = _with(base, terms)
    u = _r_draws(dataclasses.replace(_draws(7, N, 2), beta=np.zeros(N)), 7)
    cap = methods.resolve(
        {**methods.default_methods(),
         "option_rule": methods.ref("option_rule", "max_g"),
         "demand_ceiling": methods.ref("demand_ceiling", "none")}
    )  # fmt: skip
    nv = np.asarray(atoms.valid).sum(axis=1)
    dep = terms.dependent()
    assert ((nv == 1) & dep).any() and ((nv == 1) & ~dep).any()
    free = hazard.g_free(atoms, u, None, cap.option_rule)
    assert free is not None
    assert not free[(nv == 1) & dep].any()
    assert free[(nv == 1) & ~dep].any()
    seen = _priced(monkeypatch)
    fast = hazard.evaluate(atoms, u, methods=cap)
    monkeypatch.undo()
    assert sum(int((s == 1).sum()) for s in seen) > 0  # one-option r_dev atoms priced
    _same(fast, hazard.evaluate(atoms, u, methods=cap, fast=False))


def test_a_free_mask_is_refused_under_any_rule_but_the_settled_max_g() -> None:
    atoms, u, _, lim = _case(41, 0.0)
    # mnl is not registered (A2-M10): the default methods with its rule swapped in
    mnl = methods.resolve(methods.default_methods())._replace(option_rule=methods.mnl)
    mask = np.asarray(atoms.valid).sum(axis=1) == 0
    with pytest.raises(ValueError, match="free"):
        hazard.block_sums(atoms, u, methods=mnl, settle=False, free=mask)
    hazard.block_sums(atoms, u, methods=mnl, settle=False)  # computes none: fine
