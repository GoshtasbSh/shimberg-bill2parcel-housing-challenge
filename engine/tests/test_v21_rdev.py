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
            f.name: (getattr(u, f.name)[d : d + 1] if f.name not in ("cap0",) else u.cap0)
            for f in dataclasses.fields(u)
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
