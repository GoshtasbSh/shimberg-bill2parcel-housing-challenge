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
    base: dict[str, Any] = {
        "county_fips": "12001", "alpha": {"12001": dict.fromkeys(CLASSES, -6.0)},
        "e_to_beta": [(0.0, 0.0), (1.0, 1.0)], "shock_sd": 0.2, "labels": [],
        "alpha_draws": None, "shock_shares": (1.0, 0.0, 0.0),
    }  # fmt: skip
    return SimpleNamespace(**{**base, **extra})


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


# --- the demand ceiling covers new plats (lead decision "Ceiling covers new plats") --

from b2p import methods  # noqa: E402

# bebr_identity, with NO_CAP's option rule (max_g@1.0.0) so the two runs differ only
# in the ceiling (V21: the registry default rule is smooth_max@2.0.0)
CAP = methods.resolve(
    {**methods.default_methods(), "option_rule": methods.ref("option_rule", "max_g")}
)


def _run(seed: int, annual: float, line: Any) -> tuple[Any, Any, Any]:
    atoms, groups = _two_sides(seed)
    found = _set(atoms, groups)
    u = _draws(seed, 32, 2)
    lim = {g.county_fips: annual for g in groups}
    free = hazard_run.simulate(found, u, lim, NO_CAP)
    capped = hazard_run.simulate(found, u, lim, CAP, new_plat=line)
    return groups, free, capped


def test_the_parcel_part_is_capped_at_the_ceiling_less_the_new_plats() -> None:
    line = {"12001": (1.0, 0.0, 0.0, 2.0), "12003": (0.5, 0.5, 0.0, 0.0)}
    groups, free, capped = _run(31, 4.0, line)
    assert capped.cap_binds is not None and capped.cap_binds.any()
    for i, g in enumerate(groups):
        plat = 5.0 * sum(line[g.county_fips])
        room = max(0.0, 5.0 * 4.0 - plat)
        parcel = np.minimum(free.permits[i, :, 0], room)
        assert np.allclose(capped.permits[i, :, 0], parcel + plat, rtol=1e-12)
        assert (capped.permits[i, :, 0] <= max(5.0 * 4.0, plat) * (1 + 1e-12)).all()
        binds = free.permits[i, :, 0] > room
        assert np.array_equal(capped.cap_binds[i], binds)


def test_new_plats_above_the_ceiling_leave_no_room_for_the_parcels() -> None:
    from b2p.aggregate import NEW_PLATS_EXCEED, new_plat_results

    assert NEW_PLATS_EXCEED == (
        "new plats alone exceed the demand ceiling; parcel part 0 (D-1.14)"
    )
    line = {"12001": (10.0, 0.0, 0.0, 0.0), "12003": (10.0, 0.0, 0.0, 0.0)}
    groups, _, capped = _run(32, 4.0, line)
    assert np.allclose(capped.permits[:, :, 0], 50.0, rtol=0, atol=1e-9)
    # the ceiling binds in every draw, also where the uncapped parcel part is 0
    assert capped.cap_binds is not None and capped.cap_binds.all()
    rows = new_plat_results(capped, ["x"])
    assert rows and all(
        r.ceiling_note == NEW_PLATS_EXCEED and r.ceiling_binds_share == 1.0
        for r in rows
    )


def test_an_uncapped_parcel_part_of_zero_is_still_labelled() -> None:
    """No atom can build (alpha -inf): the uncapped parcel part is exactly 0, and
    the new plats alone exceed the ceiling, so every draw is labelled binding."""
    atoms, groups = _two_sides(34)
    found = _set(atoms, groups)
    u = _draws(34, 16, 2)
    u = dataclasses.replace(u, alpha=np.full_like(np.asarray(u.alpha), -np.inf))
    line = {g.county_fips: (10.0, 0.0, 0.0, 0.0) for g in groups}
    lim = {g.county_fips: 4.0 for g in groups}
    free = hazard_run.simulate(found, u, lim, NO_CAP)
    assert not free.permits.any()
    capped = hazard_run.simulate(found, u, lim, CAP, new_plat=line)
    assert capped.cap_binds is not None and capped.cap_binds.all()
    loose = hazard_run.simulate(found, u, {g.county_fips: 1e12 for g in groups}, CAP,
                                new_plat=line)  # fmt: skip
    assert loose.cap_binds is not None and not loose.cap_binds.any()


def test_a_ceiling_that_does_not_bind_changes_nothing() -> None:
    line = {"12001": (1.0, 0.0, 0.0, 2.0), "12003": (0.5, 0.5, 0.0, 0.0)}
    groups, free, capped = _run(33, 1e12, line)
    assert capped.cap_binds is not None and not capped.cap_binds.any()
    for i, g in enumerate(groups):
        plat = 5.0 * sum(line[g.county_fips])
        assert np.array_equal(capped.permits[i, :, 0], free.permits[i, :, 0] + plat)


def test_rows_where_the_ceiling_binds_are_labelled() -> None:
    from b2p.aggregate import CEILING_BINDS, new_plat_results

    assert CEILING_BINDS == "demand ceiling binds (new plats included, D-1.14)"
    line = {"12001": (1.0, 0.0, 0.0, 2.0), "12003": (0.5, 0.5, 0.0, 0.0)}
    _, _, capped = _run(31, 4.0, line)
    rows = new_plat_results(capped, ["x"])
    assert all(r.ceiling_binds_share is not None for r in rows)
    for r in rows:
        assert (r.ceiling_note == CEILING_BINDS) == (r.ceiling_binds_share > 0)
    assert any(r.ceiling_note == CEILING_BINDS for r in rows)
    _, _, loose = _run(33, 1e12, line)
    assert all(
        r.ceiling_binds_share == 0.0 and r.ceiling_note is None
        for r in new_plat_results(loose, ["x"])
    )
