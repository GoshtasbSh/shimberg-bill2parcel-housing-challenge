# These tests check the 2.x run path of b2p.hazard_run (V21 WP1, D-4.10, D-1.1): the
# run's atoms regrouped to one row per county, scenario and side, five-year permits
# from the hazard evaluator with the demand ceiling on the five-year sum, chunk atoms
# merged, and the fitted parameters checked and read per draw (D-1.3). Session V21
# made them; every number is planted, never real.
import math
from types import SimpleNamespace
from typing import Any

import numpy as np
import pytest
from b2p import hazard, hazard_run, methods
from b2p.atoms import AtomSet, RowKey
from b2p.hazard import CLASSES
from b2p.histograms import NO_CELL, GeoCell
from test_hazard import NO_CAP, _draws, _parcels

C = len(CLASSES)
FIPS = ["12001", "12003"]


def _rows(n_rows: int) -> list[RowKey]:
    """Row keys in sorted order: sides x counties x two cells, so several rows fall
    in one (county, scenario, side) group."""
    keys = []
    for scenario, side in (("bill-a", "bill"), ("today", "today")):
        for fips in FIPS:
            for cell in (NO_CELL, GeoCell("1", "2", "")):
                keys.append(RowKey(scenario, side, fips, cell, "", ("", None)))
    keys = sorted(keys, key=lambda r: (r.scenario, r.side, r.county_fips, r.cell))
    assert len(keys) == n_rows
    return keys


def _found(seed: int = 3) -> AtomSet:
    rows = 8
    a = _parcels(seed, 400, 3, rows, 2)
    keys = _rows(rows)
    # an atom's county must be its row's county
    county = np.array([FIPS.index(keys[int(r)].county_fips) for r in a.row])
    a = _replace(a, county=county)
    return AtomSet(atoms=a, rows=keys, lots={}, missing={})


def _replace(a: hazard.Atoms, **kw: Any) -> hazard.Atoms:
    import dataclasses

    return dataclasses.replace(a, **kw)


def _rel(got: Any, want: Any) -> float:
    got, want = np.asarray(got, float), np.asarray(want, float)
    return float(np.max(np.abs(got - want) / np.maximum(np.abs(want), 1e-300)))


def test_regroup_gives_one_row_per_county_scenario_side() -> None:
    found = _found()
    atoms, groups = hazard_run.regroup(found)
    assert [(g.county_fips, g.scenario, g.side) for g in groups] == sorted(
        {(r.county_fips, r.scenario, r.side) for r in found.rows}
    )
    assert atoms.n_rows == len(groups) == 4
    assert (np.diff(atoms.row) >= 0).all()
    assert atoms.size == found.atoms.size


def test_regrouped_units_are_the_sum_of_the_rows_of_each_group() -> None:
    found = _found()
    u = _draws(5, 64, 2)
    atoms, groups = hazard_run.regroup(found)
    got = hazard.evaluate(atoms, u, methods=NO_CAP).units.sum(axis=1)
    by_row = hazard.evaluate(found.atoms, u, methods=NO_CAP).units.sum(axis=1)
    want = np.zeros_like(got)
    for i, r in enumerate(found.rows):
        j = [(g.county_fips, g.scenario, g.side) for g in groups].index(
            (r.county_fips, r.scenario, r.side)
        )
        want[j] += by_row[i]
    assert _rel(got, want) <= 1e-12


def test_simulate_gives_five_year_permits_with_the_ceiling_on_the_five_year_sum() -> (
    None
):
    found = _found()
    u = _draws(7, 64, 2)
    annual = {"12001": 3.0, "12003": 1e9}
    sim = hazard_run.simulate(
        found, u, annual, methods.resolve(methods.default_methods())
    )
    atoms, groups = hazard_run.regroup(found)
    limit = np.array([5.0 * annual[g.county_fips] for g in groups])
    want = hazard.evaluate(
        atoms, u, ceiling=limit, methods=methods.resolve(methods.default_methods())
    ).units.sum(axis=1)
    assert sim.groups == groups
    assert sim.permits.shape == (4, 64, 1)
    assert sim.period_years == 5
    assert np.array_equal(sim.permits[:, :, 0], want)
    capped = [i for i, g in enumerate(groups) if g.county_fips == "12001"]
    assert (sim.permits[capped, :, 0] <= 15.0 + 1e-9).all()


def test_simulate_is_byte_identical_on_a_rerun() -> None:
    found, u = _found(), _draws(9, 64, 2)
    run = methods.resolve(methods.default_methods())
    a = hazard_run.simulate(found, u, {"12001": 5.0, "12003": 5.0}, run)
    b = hazard_run.simulate(found, u, {"12001": 5.0, "12003": 5.0}, run)
    assert a.permits.tobytes() == b.permits.tobytes()


def test_completions_stock_and_feasible_are_not_defined_under_the_hazard() -> None:
    sim = hazard_run.simulate(_found(), _draws(1, 64, 2), {}, NO_CAP)
    for x in (sim.completions, sim.stock, sim.feasible_units):
        assert np.isnan(x).all()


def test_a_county_without_a_ceiling_is_refused_under_the_ceiling_method() -> None:
    run = methods.resolve(methods.default_methods())
    with pytest.raises(ValueError, match="12003"):
        hazard_run.simulate(_found(), _draws(1, 64, 2), {"12001": 1.0}, run)


def test_two_chunks_merge_to_the_same_permits_as_one_atom_set() -> None:
    found = _found()
    u = _draws(4, 64, 2)
    run = methods.resolve(methods.default_methods())
    ceil = {"12001": 4.0, "12003": 9.0}
    whole = hazard_run.simulate(found, u, ceil, run)
    parts = []
    for fips in FIPS:
        keep = [i for i, r in enumerate(found.rows) if r.county_fips == fips]
        rows = [found.rows[i] for i in keep]
        idx = np.flatnonzero(np.isin(found.atoms.row, keep))
        a = hazard_run._take(found.atoms, idx)
        remap = {old: new for new, old in enumerate(keep)}
        a = _replace(
            a, row=np.array([remap[int(r)] for r in a.row], np.int64),
            n_rows=len(rows), county=np.zeros(idx.size, np.int64),
        )  # fmt: skip
        parts.append(AtomSet(atoms=a, rows=rows, lots={}, missing={}))
    merged = hazard_run.merge(parts, FIPS)
    sim = hazard_run.simulate(merged, u, ceil, run)
    assert sim.groups == whole.groups
    assert _rel(sim.permits, whole.permits) <= 1e-12


# --- fitted parameters (D-1.3 alpha per draw) -----------------------------------


def _fitted(**over: Any) -> SimpleNamespace:
    base: dict[str, Any] = {
        "county_fips": "12001",
        "alpha": {"12001": dict.fromkeys(CLASSES, -3.0)},
        "e_to_beta": [(0.0, 0.0), (1.0, 2.0)],
        "shock_sd": dict.fromkeys(CLASSES, 0.3),
        "planted": True,
        "labels": ["planted fixture, never real"],
    }
    base.update(over)
    return SimpleNamespace(**base)


def test_a_planted_file_without_per_draw_alpha_broadcasts_and_says_so() -> None:
    p = hazard_run.params_of(_fitted(), n=64, seed=42, points=4)
    assert p.alpha.shape == (64, C)
    assert (p.alpha == -3.0).all()
    assert "alpha at one beta (Jensen gap, D-1.3)" in p.labels


def test_a_real_file_without_per_draw_alpha_is_refused() -> None:
    with pytest.raises(ValueError, match="alpha_draws"):
        hazard_run.params_of(_fitted(planted=False), n=64, seed=42, points=4)


def test_per_draw_alpha_is_read_draw_by_draw() -> None:
    rows = np.arange(64 * C, dtype=float).reshape(64, C) / 100.0 - 5.0
    f = _fitted(
        alpha_draws={"12001": rows.tolist()}, draws_seed=42, draws_points=4,
        e_prior={"kind": "uniform", "low": 0.0, "high": 1.0, "source": "planted"},
        shock_shares=[0.5, 0.3, 0.2], shock_shares_label="planted",
    )  # fmt: skip
    p = hazard_run.params_of(f, n=64, seed=42, points=4)
    assert np.array_equal(p.alpha, rows)


@pytest.mark.parametrize(
    ("over", "word"),
    [
        ({"draws_seed": 7}, "seed"),
        ({"draws_points": 8}, "points"),
        ({"alpha_draws": {"12001": [[0.0] * C] * 32}}, "64"),
    ],
)
def test_per_draw_alpha_of_other_draws_is_refused(
    over: dict[str, Any], word: str
) -> None:
    base: dict[str, Any] = {
        "alpha_draws": {"12001": [[0.0] * C] * 64}, "draws_seed": 42,
        "draws_points": 4,
    }  # fmt: skip
    base.update(over)
    with pytest.raises(ValueError, match=word):
        hazard_run.params_of(_fitted(**base), n=64, seed=42, points=4)


def test_a_per_class_shock_sd_is_refused_until_built() -> None:
    sd = dict.fromkeys(CLASSES, 0.3) | {CLASSES[-1]: 0.5}
    with pytest.raises(ValueError, match="per-class shock sd"):
        hazard_run.params_of(_fitted(shock_sd=sd), n=64, seed=42, points=4)


def test_the_uniform_e_prior_maps_uniforms_linearly() -> None:
    ppf = hazard_run.e_ppf_of({"kind": "uniform", "low": 0.2, "high": 0.6})
    assert np.allclose(ppf(np.array([0.0, 0.5, 1.0])), [0.2, 0.4, 0.6])


def test_an_unknown_e_prior_kind_is_refused() -> None:
    with pytest.raises(ValueError, match="e_prior"):
        hazard_run.e_ppf_of({"kind": "beta"})


def test_a_missing_e_prior_on_a_real_file_is_refused() -> None:
    f = _fitted(
        planted=False, alpha_draws={"12001": [[0.0] * C] * 64}, draws_seed=42,
        draws_points=4, shock_shares=[1.0, 0.0, 0.0], shock_shares_label="x",
    )  # fmt: skip
    with pytest.raises(ValueError, match="e_prior"):
        hazard_run.params_of(f, n=64, seed=42, points=4)


def test_the_planted_shock_shares_default_is_labelled() -> None:
    p = hazard_run.params_of(_fitted(), n=64, seed=42, points=4)
    assert math.isclose(sum(p.shares), 1.0)
    assert any("shock shares" in x for x in p.labels)
