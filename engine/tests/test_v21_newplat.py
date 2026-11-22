# These tests check the D-1.42 new-plat line on the 2.x path (V21 WP2 item 3, lead
# decision "V21 ADU and new-plat answers"): the fitted file's new_plat_units_per_year
# (fit-year mean BPS x (1 - s_exist) per class), 5 x that added to both sides' parcel
# model units, its own line with bill minus today 0, and the refusals. Session V21
# made them; every number is random or planted, never real.
import dataclasses
import math
from types import SimpleNamespace
from typing import Any

import numpy as np
import pytest
from b2p import hazard_run
from b2p.atoms import AtomSet, RowKey
from b2p.hazard import CLASSES
from b2p.histograms import NO_CELL
from test_hazard import NO_CAP, _draws
from test_v21_adu import _two_sides

C = len(CLASSES)


def _file(**extra: Any) -> SimpleNamespace:
    return SimpleNamespace(
        county_fips="12001", alpha={"12001": dict.fromkeys(CLASSES, -6.0)},
        e_to_beta=[(0.0, 0.0), (1.0, 1.0)], shock_sd=0.2, labels=[],
        alpha_draws=None, shock_shares=(1.0, 0.0, 0.0), **extra,
    )  # fmt: skip


def _params(f: Any) -> hazard_run.Params:
    return hazard_run.params_of(f, n=64, seed=42, points=4)


def test_a_real_file_without_the_new_plat_line_is_refused() -> None:
    f = _file(planted=False, alpha_draws={"12001": np.full((64, C), -6.0)},
              draws_seed=42, draws_points=4)  # fmt: skip
    with pytest.raises(ValueError, match="new_plat_units_per_year"):
        _params(f)


def test_a_planted_file_without_it_gets_zeros_labelled() -> None:
    p = _params(_file(planted=True))
    assert p.new_plat == (0.0,) * C
    assert hazard_run.NEW_PLAT_PLANTED in p.labels


def test_the_new_plat_line_and_its_label_are_read() -> None:
    p = _params(_file(planted=True, new_plat_units_per_year=[1.5, 0.5, 0.0, 4.0]))
    assert p.new_plat == (1.5, 0.5, 0.0, 4.0)
    assert hazard_run.NEW_PLAT_LABEL in p.labels
    assert hazard_run.NEW_PLAT_LABEL == (
        "new subdivisions and plats, not on existing parcels (D-1.42), estimate"
    )


@pytest.mark.parametrize(
    "bad", [[1.0, 2.0, 3.0], [1.0, -1.0, 0.0, 0.0], [1.0, math.nan, 0.0, 0.0]]
)
def test_a_bad_new_plat_line_is_refused(bad: list[float]) -> None:
    with pytest.raises(ValueError, match="new_plat_units_per_year"):
        _params(_file(planted=True, new_plat_units_per_year=bad))


def _set(atoms: Any, groups: Any) -> AtomSet:
    rows = [RowKey(g.scenario, g.side, g.county_fips, NO_CELL, "", "") for g in groups]
    return AtomSet(atoms, rows, np.zeros(0), [])


def test_five_times_the_line_is_added_to_both_sides() -> None:
    atoms, groups = _two_sides(21)
    found = _set(atoms, groups)
    u = _draws(21, 16, 2)
    lim = {g.county_fips: 1e9 for g in groups}
    plain = hazard_run.simulate(found, u, lim, NO_CAP)
    line = {"12001": (1.5, 0.5, 0.0, 4.0), "12003": (2.0, 0.0, 1.0, 0.0)}
    got = hazard_run.simulate(found, u, lim, NO_CAP, new_plat=line)
    assert got.new_plat is not None and got.new_plat.shape == (len(groups), C)
    for i, g in enumerate(groups):
        want = 5.0 * np.asarray(line[g.county_fips])
        assert got.new_plat[i].tobytes() == want.tobytes()
        assert np.array_equal(got.permits[i, :, 0], plain.permits[i, :, 0] + want.sum())
    assert got.adu is not None and plain.adu is not None
    assert got.adu.tobytes() == plain.adu.tobytes()


def test_a_zero_line_leaves_the_permits_the_same_bytes() -> None:
    atoms, groups = _two_sides(22)
    found = _set(atoms, groups)
    u = _draws(22, 16, 2)
    lim = {g.county_fips: 1e9 for g in groups}
    plain = hazard_run.simulate(found, u, lim, NO_CAP)
    zero = {g.county_fips: (0.0,) * C for g in groups}
    got = hazard_run.simulate(found, u, lim, NO_CAP, new_plat=zero)
    assert got.permits.tobytes() == plain.permits.tobytes()


def test_new_plat_rows_are_their_own_line_with_bill_minus_today_zero() -> None:
    from b2p.aggregate import NEW_PLAT_UNITS_BASIS, new_plat_results

    assert NEW_PLAT_UNITS_BASIS == (
        "homes on newly platted land: trend held fixed; the bill's parcel rules do "
        "not change it"
    )
    atoms, groups = _two_sides(23)
    u = _draws(23, 16, 2)
    line = {"12001": (1.5, 0.5, 0.0, 4.0), "12003": (2.0, 0.0, 1.0, 0.0)}
    sim = hazard_run.simulate(
        _set(atoms, groups), u, {g.county_fips: 1e9 for g in groups}, NO_CAP,
        new_plat=line,
    )  # fmt: skip
    rows = new_plat_results(sim, ["x"])
    assert [(r.scenario, r.county_fips) for r in rows] == [
        ("x", "12001"), ("x", "12003")
    ]  # fmt: skip
    for r in rows:
        want = [5.0 * v for v in line[r.county_fips]]
        assert [r.units_by_class[c] for c in CLASSES] == want
        assert r.units == sum(want) and r.bill_minus_today == 0.0
        assert r.label == hazard_run.NEW_PLAT_LABEL
        assert r.units_basis == NEW_PLAT_UNITS_BASIS
    excluded = new_plat_results(sim, ["x"], refused={"12003": "excluded county"})
    assert excluded[1].units is None and excluded[1].no_estimate_reason == (
        "excluded county"
    )
