# These tests check the 2.x run path of b2p.hazard_run (V21 WP1, D-4.10, D-1.1): the
# run's atoms regrouped to one row per county, scenario and side, five-year permits
# from the hazard evaluator with the demand ceiling on the five-year sum, chunk atoms
# merged, and the fitted parameters checked and read per draw (D-1.3). Session V21
# made them; every number is planted, never real.
import math
from pathlib import Path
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


# V21: these tests read the fields of the max_g file schema; the smooth_max@2.0.0
# default reads alpha_smooth_by_beta, tested in test_v21_sweep.py
MAX_G = "max_g@1.0.0"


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
        # D-1.42 (V21 WP2): every fitted file carries the new-plat line; planted 0
        "new_plat_units_per_year": [0.0] * C,
    }
    base.update(over)
    return SimpleNamespace(**base)


def test_a_planted_file_without_per_draw_alpha_broadcasts_and_says_so() -> None:
    p = hazard_run.params_of(_fitted(), n=64, seed=42, points=4, option_rule=MAX_G)
    assert p.alpha.shape == (64, C)
    assert (p.alpha == -3.0).all()
    assert "alpha at one beta (Jensen gap, D-1.3)" in p.labels


def test_a_real_file_without_per_draw_alpha_is_refused() -> None:
    with pytest.raises(ValueError, match="alpha_draws"):
        hazard_run.params_of(
            _fitted(planted=False), n=64, seed=42, points=4, option_rule=MAX_G
        )


def test_per_draw_alpha_is_read_draw_by_draw() -> None:
    rows = np.arange(64 * C, dtype=float).reshape(64, C) / 100.0 - 5.0
    f = _fitted(
        alpha_draws={"12001": rows.tolist()}, draws_seed=42, draws_points=4,
        shock_shares=[0.5, 0.3, 0.2], shock_shares_label="planted",
    )  # fmt: skip
    p = hazard_run.params_of(f, n=64, seed=42, points=4, option_rule=MAX_G)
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
        hazard_run.params_of(
            _fitted(**base), n=64, seed=42, points=4, option_rule=MAX_G
        )


def test_the_shock_sd_is_one_pooled_float() -> None:
    p = hazard_run.params_of(
        _real(shock_sd=0.25), n=64, seed=42, points=4, option_rule=MAX_G
    )
    assert p.shock_sd == 0.25


def test_shock_sd_by_class_is_a_diagnostic_never_used() -> None:
    f = _real(shock_sd=0.25, shock_sd_by_class=[0.1, 0.2, 0.3, 0.4])
    assert (
        hazard_run.params_of(f, n=64, seed=42, points=4, option_rule=MAX_G).shock_sd
        == 0.25
    )


def test_differing_class_values_are_refused_as_not_pooled() -> None:
    sd = dict(zip(CLASSES, [0.1, 0.2, 0.3, 0.4], strict=True))
    with pytest.raises(ValueError, match="pooled"):
        hazard_run.params_of(
            _fitted(shock_sd=sd), n=64, seed=42, points=4, option_rule=MAX_G
        )


@pytest.mark.parametrize("bad", [float("nan"), -0.1, float("inf")])
def test_a_real_file_with_a_bad_shock_sd_is_refused(bad: float) -> None:
    with pytest.raises(ValueError, match="shock_sd"):
        hazard_run.params_of(
            _real(shock_sd=bad), n=64, seed=42, points=4, option_rule=MAX_G
        )


def test_the_uniform_e_prior_maps_uniforms_linearly() -> None:
    ppf = hazard_run.e_ppf_of({"kind": "uniform", "low": 0.2, "high": 0.6})
    assert np.allclose(ppf(np.array([0.0, 0.5, 1.0])), [0.2, 0.4, 0.6])


def test_an_unknown_e_prior_kind_is_refused() -> None:
    with pytest.raises(ValueError, match="e_prior"):
        hazard_run.e_ppf_of({"kind": "beta"})


def _real(**over: Any) -> SimpleNamespace:
    base: dict[str, Any] = {
        "planted": False, "alpha_draws": {"12001": [[0.0] * C] * 64},
        "draws_seed": 42, "draws_points": 4, "shock_shares": [0.0, 0.0, 1.0],
        "shock_shares_label": "not identified on 1 county (A3)",
    }  # fmt: skip
    base.update(over)
    return _fitted(**base)


def test_a_real_file_with_every_field_is_read() -> None:
    p = hazard_run.params_of(_real(), n=64, seed=42, points=4, option_rule=MAX_G)
    assert p.shares == (0.0, 0.0, 1.0) and not p.planted
    assert "not identified on 1 county (A3)" in p.labels


def test_a_real_file_without_shock_shares_is_refused() -> None:
    with pytest.raises(ValueError, match="shock_shares"):
        hazard_run.params_of(
            _real(shock_shares=None), n=64, seed=42, points=4, option_rule=MAX_G
        )


def _protocol_with(tmp: Path, extra: str) -> tuple[Path, Path]:
    import hashlib

    path = tmp / "protocol.yaml"
    path.write_text("version: 1\n" + extra, encoding="utf-8")
    sha_path = tmp / "protocol.sha256"
    digest = hashlib.sha256(path.read_bytes()).hexdigest()
    sha_path.write_text(f"{digest}  protocol.yaml\n", encoding="utf-8")
    return path, sha_path


E_PRIOR = (
    "e_prior:\n  kind: uniform\n  low: 0.0\n  high: 0.4\n"
    "  source: planted\n  label: estimate, one study (D-1.4(c))\n"
)


def test_the_e_prior_is_read_from_the_registered_protocol(tmp_path: Path) -> None:
    path, sha = _protocol_with(tmp_path, E_PRIOR)
    prior, labels = hazard_run.e_prior_of(path, sha, planted=False, e_range=(0, 1))
    assert prior["kind"] == "uniform" and prior["high"] == 0.4
    assert labels == ["e prior: estimate, one study (D-1.4(c))"]


def test_a_real_run_without_an_e_prior_in_the_protocol_is_refused(
    tmp_path: Path,
) -> None:
    path, sha = _protocol_with(tmp_path, "")
    with pytest.raises(ValueError, match="e_prior"):
        hazard_run.e_prior_of(path, sha, planted=False, e_range=(0, 1))


def test_a_planted_run_without_an_e_prior_gets_a_labelled_stand_in(
    tmp_path: Path,
) -> None:
    path, sha = _protocol_with(tmp_path, "")
    prior, labels = hazard_run.e_prior_of(path, sha, planted=True, e_range=(0.1, 0.9))
    assert (prior["low"], prior["high"]) == (0.1, 0.9)
    assert labels == ["planted e prior: uniform over the map's e range"]


def test_an_e_prior_marked_not_found_refuses_a_real_run(tmp_path: Path) -> None:
    path, sha = _protocol_with(tmp_path, "e_prior: NOT FOUND\n")
    with pytest.raises(ValueError, match="e_prior"):
        hazard_run.e_prior_of(path, sha, planted=False, e_range=(0, 1))
    prior, labels = hazard_run.e_prior_of(path, sha, planted=True, e_range=(0, 1))
    assert prior["kind"] == "uniform" and labels


def test_an_edited_protocol_is_refused(tmp_path: Path) -> None:
    path, sha = _protocol_with(tmp_path, E_PRIOR)
    path.write_text(path.read_text(encoding="utf-8") + "# edit\n", encoding="utf-8")
    with pytest.raises(ValueError):
        hazard_run.e_prior_of(path, sha, planted=False, e_range=(0, 1))


def test_the_planted_shock_shares_default_is_labelled() -> None:
    p = hazard_run.params_of(_fitted(), n=64, seed=42, points=4, option_rule=MAX_G)
    assert math.isclose(sum(p.shares), 1.0)
    assert any("shock shares" in x for x in p.labels)


# --- checker items 3 and 4 --------------------------------------------------------


def _p(planted: bool) -> Any:
    return hazard_run.params_of(
        _real() if not planted else _fitted(),
        n=64,
        seed=42,
        points=4,
        option_rule=MAX_G,
    )


def test_a_run_is_planted_only_when_every_county_is() -> None:
    assert hazard_run.planted_run({"12001": _p(True), "12003": _p(True)}) is True
    assert hazard_run.planted_run({"12001": _p(False)}) is False


def test_a_mix_of_planted_and_real_files_is_refused() -> None:
    with pytest.raises(ValueError, match="planted and real"):
        hazard_run.planted_run({"12001": _p(True), "12003": _p(False)})


@pytest.mark.parametrize(
    "text", ["e_prior: NOT FOUND (research running)\n", "e_prior: 0.3\n"]
)
def test_an_e_prior_that_is_not_a_mapping_gives_a_clear_refusal(
    tmp_path: Path, text: str
) -> None:
    path, sha = _protocol_with(tmp_path, text)
    with pytest.raises(ValueError, match="refused: validation/protocol.yaml e_prior"):
        hazard_run.e_prior_of(path, sha, planted=False, e_range=(0, 1))


# --- WP2 (checker on WP1 FIX): legacy per-class shock sd lists ---------------------


def test_a_none_in_a_legacy_per_class_shock_sd_is_refused_clearly() -> None:
    with pytest.raises(ValueError, match="None"):
        hazard_run._pooled_sd("12001", [0.2, None, 0.2], planted=False)


def test_dropped_nan_classes_are_named_in_a_label() -> None:
    by = dict(zip(CLASSES, [0.2] * len(CLASSES), strict=True))
    by[CLASSES[1]] = float("nan")
    sd, labels = hazard_run._pooled_sd("12001", by, planted=False)
    assert sd == 0.2
    assert any("NaN" in x and CLASSES[1] in x for x in labels)
