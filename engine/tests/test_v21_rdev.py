# These tests check developer-provided parking r_dev on the hazard path (V21 WP2,
# D-1.43, STATUS "V21 W1 answers" W1-3): a slot whose parking depends on r_dev is
# re-priced per draw with the pipeline's operation order, other slots keep their
# stored numbers (the same bytes as a run without r_dev), such atoms are never
# settled and never merged with atoms of other parking terms. Session V21 made them;
# every number is random or planted.
import dataclasses
from typing import Any

import numpy as np
import pytest
from b2p import hazard, methods
from b2p.hazard import RDevTerms
from b2p.options import R_DEV_CLASSES
from test_hazard import _draws, _parcels

R = len(R_DEV_CLASSES)
NO_CAP = methods.resolve(
    {
        **methods.default_methods(),
        "option_rule": methods.ref("option_rule", "max_g"),  # V21: the max_g path
        "demand_ceiling": methods.ref("demand_ceiling", "none"),
    }
)


def _terms(a: hazard.Atoms, seed: int, dep_share: float) -> RDevTerms:
    rng = np.random.default_rng(seed)
    n, k = np.asarray(a.valid).shape
    dep = (rng.random((n, k)) < dep_share) & np.asarray(a.valid)
    adu_dep = (rng.random(n) < dep_share) & np.asarray(a.adu.valid)  # type: ignore[union-attr]
    return RDevTerms(
        base=rng.uniform(0.0, 0.9, (n, k)),
        fees=rng.uniform(0.0, 3e4, (n, k)),
        review=rng.uniform(0.0, 5e3, (n, k)),
        dep=dep,
        cps=rng.uniform(5e3, 3e4, k),
        rcls=rng.integers(0, R, k),
        adu_base=rng.uniform(0.0, 0.5, n),
        adu_fees=rng.uniform(0.0, 1e4, n),
        adu_review=rng.uniform(0.0, 2e3, n),
        adu_dep=adu_dep,
        adu_cps=1.2e4,
        adu_rcls=R - 1,
    )


def _with(a: hazard.Atoms, terms: RDevTerms | None) -> hazard.Atoms:
    return dataclasses.replace(a, rdev=terms)


def _r_draws(u: hazard.Draws, seed: int) -> hazard.Draws:
    rng = np.random.default_rng(seed)
    return dataclasses.replace(u, r_dev=rng.uniform(0.0, 1.0, (u.n, R)))


def _other(t: RDevTerms, units: Any, r: Any) -> Any:
    """The pipeline's parking line (rdev._price): (fees + u max(max(base, r), 0)
    cps) + review."""
    per_unit = np.maximum(t.base, r)
    spaces = units * np.maximum(per_unit, 0.0)
    return (t.fees + spaces * t.cps) + t.review


def test_dependent_slots_are_re_priced_per_draw_bit_for_bit() -> None:
    a = _parcels(3, 800, 3, 4, 2)
    terms = _terms(a, 3, 0.5)
    u = _r_draws(_draws(3, 20, 2), 3)
    got = hazard.margins(_with(a, terms), u)
    units = np.where(np.asarray(a.valid), np.asarray(a.units, np.float64), 0.0)
    for d in range(u.n):
        r = u.r_dev[d][terms.rcls][None, :]  # type: ignore[index]
        fin = np.array(a.fin, dtype=np.float64, copy=True)
        fin[:, :, 2] = np.where(terms.dep, _other(terms, units, r), fin[:, :, 2])
        one = dataclasses.replace(u, **{
            f.name: getattr(u, f.name)[d : d + 1]
            for f in dataclasses.fields(u)
            if f.name not in ("cap0", "k_fs") and getattr(u, f.name) is not None
        })  # fmt: skip
        want = hazard.margins(dataclasses.replace(a, fin=fin), one)
        assert got[d].tobytes() == want[0].tobytes(), d


def test_no_dependent_slot_gives_the_bytes_of_a_run_without_r_dev() -> None:
    a = _parcels(4, 900, 3, 4, 2)
    u = _draws(4, 32, 2)
    base = hazard.evaluate(a, u, methods=NO_CAP)
    none_dep = _terms(a, 4, 0.0)
    got = hazard.evaluate(_with(a, none_dep), _r_draws(u, 4), methods=NO_CAP)
    for name in ("units", "uncapped", "adu"):
        assert getattr(base, name).tobytes() == getattr(got, name).tobytes(), name


def test_r_dev_moves_the_units_of_dependent_atoms() -> None:
    a = _parcels(5, 900, 3, 4, 2)
    terms = _terms(a, 5, 0.6)
    u = _draws(5, 32, 2)
    low = dataclasses.replace(u, r_dev=np.zeros((u.n, R)))
    high = dataclasses.replace(u, r_dev=np.ones((u.n, R)))
    lo = hazard.evaluate(_with(a, terms), low, methods=NO_CAP).uncapped
    hi = hazard.evaluate(_with(a, terms), high, methods=NO_CAP).uncapped
    assert (hi <= lo + 1e-9 * np.abs(lo)).all() and (hi < lo).any()


def test_atoms_with_a_dependent_slot_are_never_settled() -> None:
    a = _parcels(6, 1500, 3, 4, 2)
    terms = _terms(a, 6, 0.3)
    u = _r_draws(_draws(6, 32, 2), 6)
    # a strong hazard so that many atoms would settle at P = 1
    u = dataclasses.replace(u, alpha=np.full_like(u.alpha, 40.0))
    st = hazard._settle(_with(a, terms), u, hazard.NO_OVERRIDES, NO_CAP.option_rule)
    dep = np.asarray(terms.dep).any(axis=1) | np.asarray(terms.adu_dep)
    assert not (st.p1 | st.p0 | st.skip)[dep].any()
    assert (st.p1 | st.p0 | st.skip)[~dep].any()


def test_atoms_with_other_parking_terms_do_not_merge() -> None:
    a = _parcels(7, 400, 3, 2, 1)
    terms = _terms(a, 7, 1.0)
    grouped = hazard.group_atoms(_with(a, terms))
    plain = hazard.group_atoms(_with(a, _terms(a, 7, 0.0)))
    assert grouped.size >= plain.size
    assert (
        grouped.rdev is not None
        and np.asarray(grouped.rdev.base).shape[0] == grouped.size
    )


def test_r_dev_terms_need_r_dev_draws() -> None:
    a = _parcels(8, 300, 3, 2, 1)
    with pytest.raises(ValueError, match="r_dev"):
        hazard.evaluate(_with(a, _terms(a, 8, 0.5)), _draws(8, 16, 1), methods=NO_CAP)


# --- r_dev draws (column 14) and the run's atoms --------------------------------

from pathlib import Path  # noqa: E402

from b2p import hazard_draws  # noqa: E402
from b2p.assumptions import load_assumptions  # noqa: E402

V2 = Path(__file__).resolve().parents[2] / "assumptions" / "fl-2026q3-v2.yaml"
LOW = (0.5, 0.5, 0.5, 0.5, 0.0)
HIGH = (1.0, 1.0, 1.0, 1.0, 1.0)


def _build(**kw: Any) -> Any:
    return hazard_draws.build(
        load_assumptions(V2), counties=["12001"], seed=42,
        e_ppf=lambda u: np.asarray(u), e_to_beta=[(0.0, 0.0), (1.0, 1.0)],
        shock_sd=0.0, shares=(1.0, 0.0, 0.0), points=4, **kw,
    )  # fmt: skip


def test_r_dev_is_drawn_from_column_14_comonotone() -> None:
    hd = _build(r_dev=(LOW, HIGH))
    u14 = hd.uniforms[:, 14][:, None]
    want = np.asarray(LOW) + u14 * (np.asarray(HIGH) - np.asarray(LOW))
    assert np.asarray(hd.u.r_dev).tobytes() == want.tobytes()


def test_no_r_dev_ranges_draw_no_r_dev_and_leave_every_column() -> None:
    plain, with_r = _build(), _build(r_dev=(LOW, HIGH))
    assert plain.u.r_dev is None
    assert plain.uniforms.tobytes() == with_r.uniforms.tobytes()
    for name in ("cost", "premium", "k", "rate", "ltc", "wind", "beta", "shock"):
        assert np.asarray(getattr(plain.u, name)).tobytes() == (
            np.asarray(getattr(with_r.u, name)).tobytes()
        ), name


def test_r_at_the_deterministic_r_reproduces_the_stored_margin_bit_for_bit() -> None:
    a = _parcels(9, 900, 3, 4, 2)
    terms = _terms(a, 9, 0.7)
    r0 = np.linspace(0.6, 0.9, R)
    units = np.where(np.asarray(a.valid), np.asarray(a.units, np.float64), 0.0)
    fin = np.array(a.fin, dtype=np.float64, copy=True)
    stored = _other(terms, units, r0[terms.rcls][None, :])
    fin[:, :, 2] = np.where(terms.dep, stored, fin[:, :, 2])
    adu = a.adu
    assert adu is not None
    afin = np.array(adu.fin, dtype=np.float64, copy=True)
    aper = np.maximum(terms.adu_base, r0[terms.adu_rcls])
    aspaces = np.maximum(aper, 0.0) * terms.adu_cps
    astored = (terms.adu_fees + aspaces) + terms.adu_review
    afin[:, 2] = np.where(terms.adu_dep, astored, afin[:, 2])
    a = dataclasses.replace(a, fin=fin, adu=adu._replace(fin=afin))
    u = _draws(9, 32, 2)
    at_r0 = dataclasses.replace(u, r_dev=np.tile(r0, (u.n, 1)))
    run = NO_CAP
    got = hazard.evaluate(_with(a, terms), at_r0, methods=run, settle=False)
    want = hazard.evaluate(a, u, methods=run, settle=False)
    for name in ("units", "uncapped", "adu"):
        assert getattr(got, name).tobytes() == getattr(want, name).tobytes(), name


# --- WP2 performance: financed_g takes the re-priced other cost alone ---------------

from b2p.histograms import financed_g  # noqa: E402


@pytest.mark.parametrize("cols", [4, 5, 6])
def test_financed_g_with_other_equals_a_fin_copy_with_column_2(cols: int) -> None:
    rng = np.random.default_rng(cols)
    d, m, k = 7, 50, 3
    fin = rng.uniform(1e3, 1e6, (1, m, k, cols))
    other = rng.uniform(0.0, 5e4, (d, m, k))
    full = np.broadcast_to(fin, (d, m, k, cols)).copy()
    full[..., 2] = other
    args = (
        rng.uniform(0, 1, (1, m, k)), rng.uniform(0.5, 1, (1, m, k)), 0.01,
        rng.uniform(0.8, 1.2, (d, m, k)), rng.uniform(0.9, 1.1, (d, m, k)),
        rng.uniform(1.0, 1.2, (d, 1, 1)), rng.uniform(0.05, 0.1, (d, 1, 1)),
        rng.uniform(0.6, 0.8, (d, 1, 1)), rng.uniform(0.9, 1.0, (d, m, k)),
        rng.uniform(0.9, 1.1, (d, 1, 1)),
    )  # fmt: skip
    want = financed_g(full, *args)
    got = financed_g(fin, *args, other=other)
    assert got.tobytes() == want.tobytes()
