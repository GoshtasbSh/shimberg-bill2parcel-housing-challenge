# These tests check the demand-limited 2.x headline (team lead decision 2026-11-22):
# the share of draws where the BEBR demand ceiling binds on the bill side, the
# demand_limited flag and label at the estimate threshold demand_limited_binding_share,
# and the uncapped supply potential (each side's five-year units before the ceiling
# and bill minus today paired by draw) on state, SE and beta sweep rows. Session V21
# made them; every number is planted, never real.
from types import SimpleNamespace
from typing import Any

import numpy as np
import pytest
from b2p import aggregate, hazard_run
from b2p.aggregate import (
    CountyFlags,
    beta_sweep_results,
    demand_limited_share,
    se_results,
    state_results,
)
from b2p.manifests import Level, StateResult
from b2p.simulate import Group, Simulated
from test_hazard import NO_CAP, _draws
from test_v21_adu import _two_sides
from test_v21_newplat import CAP, _set

A, B = "12001", "12003"
N = 8


def _sim(
    binds: dict[Group, list[bool]],
    uncapped: dict[Group, list[float]],
    permits: dict[Group, list[float]] | None = None,
) -> Simulated:
    groups = sorted(uncapped)
    perm = np.array([(permits or uncapped)[g] for g in groups], dtype=np.float64)
    nan = np.full((len(groups), N, 1), np.nan)
    return Simulated(
        groups=groups, permits=perm[:, :, None], completions=nan, stock=nan.copy(),
        feasible_units=np.full((len(groups), N), np.nan),
        feasible_parcels=np.full((len(groups), N), np.nan), period_years=5,
        cap_binds=np.array([binds.get(g, [False] * N) for g in groups], dtype=bool),
        uncapped=np.array([uncapped[g] for g in groups], dtype=np.float64),
        replicate=np.arange(N) % 16,
    )  # fmt: skip


def _flags(excluded: dict[str, str] | None = None) -> dict[tuple[str, str], Any]:
    ex = excluded or {}
    return {
        (c, "x"): CountyFlags(no_estimate_reason=ex.get(c), proxy_zoning=False,
                              residential_parcels=10)
        for c in (A, B)
    }  # fmt: skip


T = [False] * N
# county A's bill binds in draws 0, 1; B's bill in draw 2 and 0; the today groups
# never bind here (V20-check: D-3.5 counts a draw where today OR bill binds; the
# today-side case is test_a_draw_where_only_today_binds_counts_too)
BINDS = {
    Group(A, "x", "bill"): [True, True] + [False] * (N - 2),
    Group(B, "x", "bill"): [True, False, True] + [False] * (N - 3),
    Group(A, "today", "today"): [False] * N,
    Group(B, "today", "today"): [False] * N,
}
UNCAPPED = {
    Group(A, "x", "bill"): [10.0, 1.0, 7.0, 3.0, 9.0, 2.0, 8.0, 4.0],
    Group(B, "x", "bill"): [1.0, 2.0, 3.0, 4.0, 5.0, 6.0, 7.0, 8.0],
    Group(A, "today", "today"): [1.0, 9.0, 2.0, 8.0, 3.0, 7.0, 4.0, 6.0],
    Group(B, "today", "today"): [0.5] * N,
}


def _state(threshold: float, excluded: dict[str, str] | None = None) -> StateResult:
    (row,) = state_results(
        _sim(BINDS, UNCAPPED), _flags(excluded), {"x": []}, {"x": []},
        "permits_authorized", demand_threshold=threshold,
    )  # fmt: skip
    return row


def _level(x: Any) -> Level:
    q = np.maximum.accumulate(np.percentile(np.asarray(x), [10.0, 50.0, 90.0]))
    return Level(median=float(q[1]), p10=float(q[0]), p90=float(q[2]))


def test_the_state_share_is_of_draws_where_any_county_bill_row_binds() -> None:
    row = _state(0.25)
    assert row.ceiling_binds_share == 3 / N  # draws 0, 1, 2: any county's bill binds
    assert row.demand_limited is True
    assert row.demand_limited_label == (
        "demand-limited: the demand ceiling (the higher of the BEBR household "
        "projection and the permits of the last five years) binds in "
        "37.5% of draws; the "
        "headline is the ceiling minus today, not the parcels' supply"
    )


def test_at_or_above_the_threshold_is_demand_limited_below_is_not() -> None:
    assert _state(3 / N).demand_limited is True  # >= the threshold
    below = _state(0.5)
    assert below.ceiling_binds_share == 3 / N
    assert below.demand_limited is False and below.demand_limited_label is None


def test_the_uncapped_levels_and_the_paired_delta() -> None:
    row = _state(0.5)
    bill = np.add(UNCAPPED[Group(A, "x", "bill")], UNCAPPED[Group(B, "x", "bill")])
    today = np.add(
        UNCAPPED[Group(A, "today", "today")], UNCAPPED[Group(B, "today", "today")]
    )
    assert row.uncapped_bill == _level(bill)
    assert row.uncapped_today == _level(today)
    assert row.uncapped_delta == _level(bill - today)  # paired by draw
    assert row.uncapped_delta.median != row.uncapped_bill.median - (
        row.uncapped_today.median
    )  # the planted draws make the paired median differ from a difference


def test_an_excluded_county_is_left_out_of_the_share_and_the_uncapped_sums() -> None:
    row = _state(0.25, excluded={B: "no estimate"})
    assert row.ceiling_binds_share == 2 / N  # A's bill only
    a_bill = UNCAPPED[Group(A, "x", "bill")]
    assert row.uncapped_bill == _level(a_bill)


def test_a_1x_simulation_leaves_every_demand_field_none() -> None:
    sim = _sim(BINDS, UNCAPPED)
    one = Simulated(
        groups=sim.groups, permits=sim.permits, completions=sim.completions,
        stock=sim.stock, feasible_units=sim.feasible_units,
        feasible_parcels=sim.feasible_parcels,
    )  # fmt: skip
    (row,) = state_results(one, _flags(), {"x": []}, {"x": []}, "permits_authorized")
    for k in aggregate.DEMAND_FIELDS:
        assert getattr(row, k) is None, k


def test_a_demand_limited_row_needs_its_label() -> None:
    row = _state(0.25)
    with pytest.raises(ValueError, match="label"):
        StateResult.model_validate({**row.model_dump(), "demand_limited_label": None})
    with pytest.raises(ValueError, match="label"):
        StateResult.model_validate({**row.model_dump(), "demand_limited": False})


def test_the_threshold_is_read_from_the_set_or_a_labelled_planted_default() -> None:
    assert aggregate.DEMAND_LIMITED_KEY == "demand_limited_binding_share"
    empty: Any = SimpleNamespace(assumptions=[])
    value, label = demand_limited_share(empty)
    assert value == aggregate.DEMAND_LIMITED_DEFAULT == 0.5
    assert label == aggregate.DEMAND_LIMITED_PLANTED
    assert "estimate, not registered" in label
    assert "team lead decision 2026-11-22" in label
    item = SimpleNamespace(key=aggregate.DEMAND_LIMITED_KEY, value=0.8)
    s: Any = SimpleNamespace(assumptions=[item])
    assert demand_limited_share(s) == (0.8, None)
    for bad in (0.0, 1.5, -0.1):
        s = SimpleNamespace(assumptions=[SimpleNamespace(key=item.key, value=bad)])
        with pytest.raises(ValueError, match="demand_limited_binding_share"):
            demand_limited_share(s)


def test_the_se_state_row_carries_the_demand_fields_county_rows_do_not() -> None:
    import dataclasses

    sim = _sim(BINDS, UNCAPPED)
    sim = dataclasses.replace(  # 4 copies of the 8 draws: 16 replicates of 2
        sim, permits=np.tile(sim.permits, (1, 4, 1)),
        cap_binds=np.tile(np.asarray(sim.cap_binds), (1, 4)),
        uncapped=np.tile(np.asarray(sim.uncapped), (1, 4)),
        replicate=np.repeat(np.arange(16), 2),
    )  # fmt: skip
    rows = se_results(sim, ["x"], meaningful=None, demand_threshold=0.25)
    state = next(r for r in rows if r.level == "state")
    (want,) = state_results(
        sim, _flags(), {"x": []}, {"x": []}, "permits_authorized",
        demand_threshold=0.25,
    )  # fmt: skip
    assert want.ceiling_binds_share == 3 / N
    for k in aggregate.DEMAND_FIELDS:
        assert getattr(state, k) == getattr(want, k), k
    for r in rows:
        if r.level == "county":
            assert all(getattr(r, k) is None for k in aggregate.DEMAND_FIELDS)


def test_sweep_rows_carry_the_demand_fields_per_beta_and_row() -> None:
    sim = _sim(BINDS, UNCAPPED)
    rows = beta_sweep_results(
        [(0.0, sim), (1.0, sim)], ["x"], label="planted", demand_threshold=0.25
    )
    assert len(rows) == 6
    want = _state(0.25)
    for r in rows:
        if r.level == "state":
            for k in aggregate.DEMAND_FIELDS:
                assert getattr(r, k) == getattr(want, k), k
        else:
            share = np.mean(BINDS[Group(r.county_fips or "", "x", "bill")])
            assert r.ceiling_binds_share == share
            assert r.demand_limited is bool(share >= 0.25)
    refused = beta_sweep_results(
        [(0.0, sim)], ["x"], label="planted", refused={B: "no estimate"},
        demand_threshold=0.25,
    )  # fmt: skip
    gone = next(r for r in refused if r.county_fips == B)
    assert all(getattr(gone, k) is None for k in aggregate.DEMAND_FIELDS)
    state = next(r for r in refused if r.level == "state")
    assert state.ceiling_binds_share == 2 / N


# --- the simulation keeps the units before the ceiling (no extra evaluate pass) -----


def test_simulate_keeps_the_uncapped_units_new_plats_included() -> None:
    atoms, groups = _two_sides(41)
    found = _set(atoms, groups)
    u = _draws(41, 32, 2)
    lim = {g.county_fips: 4.0 for g in groups}
    line = {"12001": (1.0, 0.0, 0.0, 2.0), "12003": (0.5, 0.5, 0.0, 0.0)}
    free = hazard_run.simulate(found, u, lim, NO_CAP)
    capped = hazard_run.simulate(found, u, lim, CAP, new_plat=line)
    assert capped.uncapped is not None and capped.cap_binds is not None
    assert capped.cap_binds.any()
    for i, g in enumerate(groups):
        plat = 5.0 * sum(line[g.county_fips])
        assert np.allclose(capped.uncapped[i], free.permits[i, :, 0] + plat, rtol=1e-12)
    assert (capped.uncapped >= capped.permits[:, :, 0] * (1 - 1e-12)).all()
    assert free.uncapped is not None
    assert np.array_equal(free.uncapped, free.permits[:, :, 0])  # no ceiling


def test_simulate_variants_keeps_the_uncapped_units_too() -> None:
    atoms, groups = _two_sides(42)
    found = _set(atoms, groups)
    u = _draws(42, 32, 2)
    lim = {g.county_fips: 4.0 for g in groups}
    alpha = np.asarray(u.alpha)
    (one,) = hazard_run.simulate_variants(
        found, u, lim, CAP, [(alpha, np.full(u.n, 0.5))]
    )
    import dataclasses

    dense = hazard_run.simulate(found, dataclasses.replace(u, beta=np.full(u.n, 0.5)),
                                lim, CAP)  # fmt: skip
    assert one.uncapped is not None and dense.uncapped is not None
    assert np.allclose(one.uncapped, dense.uncapped, rtol=1e-12, atol=1e-12)


def test_the_label_never_rounds_a_share_below_1_up_to_100_percent() -> None:
    assert "binds in 99.6% of draws" in aggregate.demand_label(0.996)
    assert "binds in 96.7% of draws" in aggregate.demand_label(0.967)
    assert "binds in 100.0% of draws" in aggregate.demand_label(1.0)


def test_a_draw_where_only_today_binds_counts_too() -> None:
    # V20-check (lead item 3, D-3.5 "caps today or bill in > 50% of draws"): A's
    # shared today group binds in draw 5, a draw where no bill binds; a scenario's
    # own today group (fees, parking) binds in draw 6
    binds = dict(BINDS)
    binds[Group(A, "today", "today")] = [False] * 5 + [True] + [False] * (N - 6)
    (row,) = state_results(
        _sim(binds, UNCAPPED), _flags(), {"x": []}, {"x": []},
        "permits_authorized", demand_threshold=0.5,
    )  # fmt: skip
    assert row.ceiling_binds_share == 4 / N  # draws 0, 1, 2 (bill) and 5 (today)
    own = {g: v for g, v in UNCAPPED.items()} | {
        Group(A, "x", "today"): [1.0] * N,
    }
    binds_own = dict(BINDS) | {
        Group(A, "x", "today"): [False] * 6 + [True] + [False] * (N - 7),
    }
    (row,) = state_results(
        _sim(binds_own, own), _flags(), {"x": []}, {"x": []},
        "permits_authorized", demand_threshold=0.5,
    )  # fmt: skip
    assert row.ceiling_binds_share == 4 / N  # draws 0, 1, 2 and 6
