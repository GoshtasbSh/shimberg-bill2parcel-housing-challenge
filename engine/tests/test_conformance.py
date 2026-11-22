"""The method conformance suite (AMENDMENT-A2 A2-M7, A2-M10), parametrised over every
entry of b2p.methods.REGISTRY plus the unregistered MNL candidate.

Checks per entry: (1) hand-computed fixture at 1e-12 and named tests that exist;
(2) the settle is allowed only for a monotone, sign-proven rule, else every atom is
evaluated; (3) funnel counts never increase; (4) a county's numbers do not depend on
other counties, so state = sum of counties; (5) same inputs give the same bytes and
the run hash changes with the id; (6) citation rows or the design-choice label;
(7) a bench row, and a method slower than +15% of the reference goes to the job lane;
(8) planted-parameter recovery for fitted methods (V20 WP3: alpha and beta recovered
within 1e-6; an entry with no fit is refused or not fitted). Session V18 (WP2) made
this file.
"""

import dataclasses
from collections.abc import Callable
from pathlib import Path
from typing import Any

import numpy as np
import pytest
from b2p import hazard, methods
from b2p.methods import MethodSpec
from b2p.runhash import run_hash
from scipy.special import expit  # type: ignore[import-untyped]
from test_settle import draws, synthetic

ROOT = Path(__file__).resolve().parents[2]
C = len(hazard.CLASSES)
ENTRIES = [
    *((slot, spec) for slot, ent in methods.REGISTRY.items() for spec in ent.values()),
    ("option_rule", methods.MNL_CANDIDATE),
]
IDS = [f"{slot}={spec.id}" for slot, spec in ENTRIES]


def runnable(spec: MethodSpec) -> Callable[..., Any]:
    if spec.fn is None:
        pytest.skip(f"{spec.id}: no hazard callable (read by b2p.histograms only)")
    return spec.fn


def resolved(slot: str, spec: MethodSpec) -> methods.Resolved:
    fn = runnable(spec)
    if slot == "option_rule":
        return methods.Resolved(fn, methods.none, {})
    return methods.Resolved(methods.max_g, fn, {})


@pytest.mark.parametrize(("slot", "spec"), ENTRIES, ids=IDS)
def test_1_hand_fixture_at_1e_12_and_the_named_tests_exist(
    slot: str, spec: MethodSpec
) -> None:
    for test_id in spec.test_ids:
        path, name = test_id.split("::")
        assert f"def {name}(" in (ROOT / path).read_text("utf-8"), test_id
    fn = runnable(spec)
    if slot == "option_rule":
        # one lot, one valid option: P = logistic(alpha + shock + beta g) for both
        # rules (MNL with one option and no-development utility 0 is the same logit)
        g = np.array([[[0.4]]])
        alpha = np.full((1, 1, C), -1.0)
        shock = np.array([[0.25]])
        beta = np.array([2.0])
        by_class, keep = fn(
            g, alpha, shock, beta, np.zeros(1, np.int64), np.array([[3.0]]),
            np.array([[1]]), np.ones((1, 1), bool),
        )  # fmt: skip
        p = float(expit(-1.0 + 0.25 + 2.0 * 0.4))
        want = 3.0 * (1.0 - (1.0 - p) ** 5)
        assert by_class[0, 0, 1] == pytest.approx(want, rel=1e-12, abs=1e-12)
        assert keep[0, 0] == pytest.approx((1.0 - p) ** 5, rel=1e-12, abs=1e-12)
        assert by_class[0, 0, [0, 2, 3]].sum() == 0.0
    else:
        total = np.array([[5.0, 1.0], [2.0, 9.0]])
        capped = fn(total, np.array([4.0, 3.0]))
        want = {"bebr_identity": [[4.0, 1.0], [2.0, 3.0]], "none": total}[spec.id]
        assert np.asarray(capped).tolist() == np.asarray(want).tolist()


@pytest.mark.parametrize(("slot", "spec"), ENTRIES, ids=IDS)
def test_2_settle_only_for_a_monotone_sign_proven_rule(
    slot: str, spec: MethodSpec
) -> None:
    if slot != "option_rule":
        assert spec.monotone_in_z  # a ceiling is monotone in its total
        return
    allowed = spec.fn is not None and hazard.settle_allowed(spec.fn)
    assert allowed == (spec.monotone_in_z and spec.fn is methods.max_g)
    if spec.fn is None:
        return
    a, u = synthetic(), draws()
    s = hazard.settle(a, u, methods=resolved(slot, spec))
    if not allowed:  # the declared dense fallback
        assert not (s.p1 | s.p0 | s.skip).any()
    else:
        assert (s.p1 | s.p0).any()


def test_2_a_planted_non_monotone_method_is_never_settled(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    a, u = synthetic(), draws()
    run = methods.Resolved(methods.max_g, methods.none, {})
    assert hazard.settle(a, u, methods=run).p1.any()
    flat = dataclasses.replace(methods.REGISTRY["option_rule"]["max_g"],
                               monotone_in_z=False)  # fmt: skip
    monkeypatch.setitem(methods._OPTION_RULES, "max_g", flat)
    s = hazard.settle(a, u, methods=run)
    assert not (s.p1 | s.p0).any()
    fast = hazard.evaluate(a, u, methods=run)
    dense = hazard.evaluate(a, u, methods=run, settle=False)
    assert fast.units.tobytes() == dense.units.tobytes()
    monkeypatch.undo()

    def wrapped(*args: Any) -> Any:  # same numbers, but not a registered method
        return methods.max_g(*args)

    s = hazard.settle(a, u, methods=methods.Resolved(wrapped, methods.none, {}))
    assert not (s.p1 | s.p0).any()


@pytest.mark.parametrize(("slot", "spec"), ENTRIES, ids=IDS)
def test_3_funnel_counts_never_increase(slot: str, spec: MethodSpec) -> None:
    run = resolved(slot, spec)
    a, u = synthetic(seed=61), draws(seed=62, alpha=-1.0)
    rows = a.n_rows
    ceiling = np.full(rows, 50.0)
    out = hazard.evaluate(a, u, ceiling=ceiling, methods=run, settle=False)
    valid = np.asarray(a.valid, bool)
    most = np.where(valid, np.asarray(a.units), 0.0).max(axis=1) * a.parcels
    capacity = np.bincount(np.asarray(a.row), weights=most, minlength=rows)
    assert (out.units >= 0.0).all()
    assert (out.uncapped <= capacity[:, None] * (1 + 1e-12)).all()
    capped = out.units.sum(axis=1)
    assert (capped <= out.uncapped * (1 + 1e-12) + 1e-12).all()
    if slot == "demand_ceiling" and spec.id == "bebr_identity":
        assert (capped <= ceiling[:, None] * (1 + 1e-12)).all()


@pytest.mark.parametrize(("slot", "spec"), ENTRIES, ids=IDS)
def test_4_a_county_does_not_depend_on_other_counties(
    slot: str, spec: MethodSpec
) -> None:
    run = resolved(slot, spec)
    a, u = synthetic(atoms=400, seed=63), draws(seed=64, alpha=-1.0)
    order = np.argsort(np.asarray(a.county), kind="stable")
    both = _take(a, order, row=np.asarray(a.county)[order], n_rows=2)
    out = hazard.evaluate(both, u, ceiling=np.full(2, 1e3), methods=run)
    for c in (0, 1):
        at = np.flatnonzero(np.asarray(both.county) == c)
        own = _take(both, at, row=np.asarray(both.row)[at], n_rows=2)
        alone = hazard.evaluate(own, u, ceiling=np.full(2, 1e3), methods=run)
        assert alone.units[c].tobytes() == out.units[c].tobytes()
    state = out.units.sum(axis=0)
    assert state.tobytes() == (out.units[0] + out.units[1]).tobytes()


def _take(a: hazard.Atoms, at: Any, row: Any, n_rows: int) -> hazard.Atoms:
    per = ("county", "parcels", "millage", "fin", "carry", "cap", "units", "cls",
           "group", "for_sale", "valid")  # fmt: skip
    return hazard.Atoms(
        **{
            **a.__dict__,
            **{k: np.asarray(getattr(a, k))[at] for k in per},
            "row": np.asarray(row),
            "n_rows": n_rows,
        }
    )


@pytest.mark.parametrize(("slot", "spec"), ENTRIES, ids=IDS)
def test_5_same_inputs_same_bytes_and_the_hash_changes_with_the_id(
    slot: str, spec: MethodSpec
) -> None:
    run = resolved(slot, spec)
    a, u = synthetic(seed=65), draws(seed=66)
    one = hazard.evaluate(a, u, ceiling=np.full(a.n_rows, 50.0), methods=run)
    two = hazard.evaluate(a, u, ceiling=np.full(a.n_rows, 50.0), methods=run)
    assert one.units.tobytes() == two.units.tobytes()
    assert one.adu.tobytes() == two.adu.tobytes()
    base = methods.default_methods()
    mine = {**base, slot: f"{spec.id}@{spec.version}"}
    other = {**base, slot: f"{spec.id}x@{spec.version}"}
    fields = {"inputs": {}, "lock_sha": "0", "engine_version": "0", "tree_hash": "0"}
    assert run_hash({**fields, "methods": mine}) != run_hash(
        {**fields, "methods": other}
    )


@pytest.mark.parametrize(("slot", "spec"), ENTRIES, ids=IDS)
def test_6_citation_rows_or_the_design_choice_label(
    slot: str, spec: MethodSpec
) -> None:
    cites = spec.citation_ids
    assert cites == methods.DESIGN_CHOICE or (
        isinstance(cites, tuple)
        and cites
        and all(c in methods.CITATIONS for c in cites)
    )


@pytest.mark.parametrize(("slot", "spec"), ENTRIES, ids=IDS)
def test_7_bench_row_and_the_job_lane_over_15_percent(
    slot: str, spec: MethodSpec
) -> None:
    stages = (ROOT / "bench" / "cases" / "hazard.py").read_text("utf-8")
    if spec.fn is None:
        assert spec.bench_row == "none"
    elif spec.bench_row == "hazard_evaluate":
        assert 'name = "hazard_evaluate"' in (
            ROOT / "bench" / "cases" / "__init__.py"
        ).read_text("utf-8")
    else:
        stage = spec.bench_row.removeprefix("hazard_evaluate_").replace("_", " ")
        assert f"stage evaluate {stage} " in stages, spec.bench_row
    assert hazard.BENCH_BUDGET == 1.15
    assert hazard.method_lane(1.15, 1.0) == "live"
    assert hazard.method_lane(1.1501, 1.0) == "job"


def test_2_a_monotone_rule_without_a_proven_settle_is_never_settled(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # MNL planted into the registry and declared monotone_in_z: its settle is not
    # derived (only the max_g form is, V18), so every atom is still evaluated.
    planted = dataclasses.replace(methods.MNL_CANDIDATE, monotone_in_z=True)
    monkeypatch.setitem(methods._OPTION_RULES, "mnl", planted)
    assert not hazard.settle_allowed(methods.mnl)
    a, u = synthetic(), draws()
    s = hazard.settle(a, u, methods=methods.Resolved(methods.mnl, methods.none, {}))
    assert not (s.p1 | s.p0 | s.skip).any()


@pytest.mark.parametrize(("slot", "spec"), ENTRIES, ids=IDS)
def test_8_planted_parameter_recovery_for_fitted_methods(
    slot: str, spec: MethodSpec
) -> None:
    from b2p import fit
    from test_fit_floor import neutral, pair, target_of

    base, plus = pair()
    u = neutral(4, beta=0.7)
    ref = f"{spec.id}@{spec.version}"
    if slot != "option_rule" or ref != fit.DEFAULT_RULE:
        if slot == "option_rule":  # an option rule with no fit is refused (A2-M6)
            with pytest.raises(ValueError, match="not fitted"):
                fit.picked(base, u, method=ref)
        return  # a cap method has no fitted parameter (nothing to recover)
    assert not spec.needs_refit  # the fitted default needs no own refit (A2-e n/a)
    p = fit.picked(base, u)
    planted = np.full((4, 1, C), -2.0)
    planted[:, 0, 3] = -2.6
    t = fit.annual_units(p, planted, u.beta, 0.0)
    got = fit.fit_alpha(p, u.beta, t, 0.0)
    live = t > 0
    np.testing.assert_allclose(got.alpha[live], planted[live], atol=1e-6)
    tt = target_of(base)
    e_star = fit.elasticity(base, plus, u, tt, 0.0, 0.7)
    b = fit.bounds(base, plus, u, tt, 0.0, sweep_top=e_star)
    assert abs(fit.solve(b, [e_star])[0].beta - 0.7) < 1e-6
