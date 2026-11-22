# These tests check the ADU class on the 2.x hazard path (V21 WP2 item 2, D-1.41,
# lead decision "ADU alpha" 2026-11-16): the annual ADU rate drawn from its own dims
# column, alpha_ADU per draw and county solved so the mean annual ADU hazard over
# today's eligible lots equals the drawn rate, the ADU series kept out of the BPS
# permits, and its labels. Session V21 made them; every number is random or planted.
import dataclasses
import hashlib
from pathlib import Path
from typing import Any

import numpy as np
import pytest
from b2p import hazard, hazard_draws, hazard_run, methods, states
from b2p.atoms import AtomSet, RowKey
from b2p.histograms import NO_CELL
from scipy.special import expit
from test_hazard import NO_CAP, _draws, _parcels

RATE = {"kind": "uniform", "low": 0.002, "high": 0.02}


def _set(a: hazard.Atoms, rows: list[tuple[str, str, str]]) -> AtomSet:
    keys = [RowKey(sc, side, fips, NO_CELL, "", "") for sc, side, fips in rows]
    return AtomSet(a, keys, np.zeros(0), [])


def _two_sides(seed: int, counties: int = 2) -> tuple[hazard.Atoms, list[Any]]:
    """Atoms on rows today/today and bill/x per county (row r = 2 c + side)."""
    a = _parcels(seed, 600, 3, 2 * counties, counties)
    county = np.asarray(a.row) // 2
    rng = np.random.default_rng(seed)
    a = dataclasses.replace(
        a, county=county, parcels=rng.integers(1, 9, a.size).astype(np.float64)
    )
    fips = [f"120{c:02d}" for c in range(1, 2 * counties, 2)]
    rows = []
    for c in range(counties):
        rows += [("today", "today", fips[c]), ("x", "bill", fips[c])]
    atoms, groups = hazard_run.regroup(_set(a, rows))
    return atoms, groups


# --- the rate column ---------------------------------------------------------------


def test_the_adu_rate_takes_the_next_free_column_after_the_shocks() -> None:
    last_shock = hazard_draws.SHOCK_COLUMN + len(
        states.active().regional_planning_councils
    )
    assert hazard_draws.ADU_RATE_COLUMN == last_shock + 1 == 27
    reserved = hazard_draws.D_MAX - 16
    assert reserved > hazard_draws.ADU_RATE_COLUMN


def test_the_drawn_rate_reads_column_27_through_its_quantile_function() -> None:
    u = np.random.default_rng(1).random((64, hazard_draws.D_MAX))
    got = hazard_run.adu_rate_draws(u, RATE)
    want = 0.002 + u[:, 27] * (0.02 - 0.002)
    assert got.tobytes() == want.tobytes()


# --- the per-draw root --------------------------------------------------------------


def _eligible(atoms: hazard.Atoms, groups: list[Any]) -> np.ndarray:
    today = np.array([g.side == "today" and g.scenario == "today" for g in groups])
    assert atoms.adu is not None
    return today[np.asarray(atoms.row)] & np.asarray(atoms.adu.valid, bool)


@pytest.mark.parametrize("seed", [3, 4])
def test_alpha_adu_makes_the_mean_annual_hazard_equal_the_drawn_rate(
    seed: int,
) -> None:
    atoms, groups = _two_sides(seed)
    u = _draws(seed, 32, 2)
    rate = np.random.default_rng(seed).uniform(0.002, 0.05, u.n)
    alpha, labels = hazard_run.fit_alpha_adu(atoms, groups, u, rate)
    assert alpha.shape == (u.n, 2) and np.isfinite(alpha).all() and not labels
    g = hazard.adu_margins(atoms, u)
    ok = _eligible(atoms, groups)
    county = np.asarray(atoms.county)
    w = np.asarray(atoms.parcels)
    for c in range(2):
        on = ok & (county == c)
        p = expit(alpha[:, c, None] + np.asarray(u.beta)[:, None] * g[:, on])
        mean = (p * w[on]).sum(axis=1) / w[on].sum()
        assert np.allclose(mean, rate, rtol=1e-13, atol=0.0)


def test_adu_margins_are_the_g_evaluate_uses() -> None:
    """With no redevelopment (P_r = 0) evaluate's ADU units are 1 - (1 - P_a)^5 per
    lot, P_a = sigmoid(alpha_ADU + beta g_ADU) with g_ADU from adu_margins."""
    atoms, groups = _two_sides(5, 1)
    u = _draws(5, 16, 1)
    u = dataclasses.replace(
        u, alpha=np.full_like(u.alpha, -np.inf), alpha_adu=np.full((u.n, 1), -3.0)
    )
    ev = hazard.evaluate(atoms, u, methods=NO_CAP, settle=False)
    g = hazard.adu_margins(atoms, u)
    assert atoms.adu is not None
    v = np.asarray(atoms.adu.valid, bool)
    p = np.where(v, expit(-3.0 + np.asarray(u.beta)[:, None] * np.nan_to_num(g)), 0.0)
    lots = (1.0 - (1.0 - p) ** 5) * np.asarray(atoms.parcels)
    want = np.stack([lots[:, np.asarray(atoms.row) == r].sum(axis=1)
                     for r in range(atoms.n_rows)])  # fmt: skip
    assert np.allclose(ev.adu, want, rtol=1e-12, atol=1e-12)
    assert np.isnan(g[:, ~v]).all() and np.isfinite(g[:, v]).all()


def test_a_zero_rate_gives_minus_infinity_and_a_rate_of_one_is_refused() -> None:
    atoms, groups = _two_sides(6, 1)
    u = _draws(6, 16, 1)
    rate = np.full(u.n, 0.01)
    rate[3] = 0.0
    alpha, _ = hazard_run.fit_alpha_adu(atoms, groups, u, rate)
    assert alpha[3, 0] == -np.inf and np.isfinite(np.delete(alpha, 3, 0)).all()
    with pytest.raises(ValueError, match="ADU rate"):
        hazard_run.fit_alpha_adu(atoms, groups, u, np.full(u.n, 1.0))


def test_a_county_with_no_eligible_lot_today_gets_no_adu_and_a_label() -> None:
    atoms, groups = _two_sides(7)
    assert atoms.adu is not None
    v = np.asarray(atoms.adu.valid, bool) & ~(np.asarray(atoms.county) == 1)
    atoms = dataclasses.replace(atoms, adu=atoms.adu._replace(valid=v))
    u = _draws(7, 16, 2)
    alpha, labels = hazard_run.fit_alpha_adu(atoms, groups, u, np.full(u.n, 0.01))
    assert (alpha[:, 1] == -np.inf).all() and np.isfinite(alpha[:, 0]).all()
    assert any(
        groups[2].county_fips in x and "no ADU-eligible lot" in x for x in labels
    )


# --- the ADU series and the BPS sum ------------------------------------------------------


def test_the_adu_series_is_kept_out_of_the_permits() -> None:
    atoms, groups = _two_sides(8)
    a = AtomSet(atoms, [RowKey(g.scenario, g.side, g.county_fips, NO_CELL, "", "")
                        for g in groups], np.zeros(0), [])  # fmt: skip
    u = _draws(8, 16, 2)
    run = methods.resolve(methods.default_methods())
    lim = {g.county_fips: 1e9 for g in groups}
    off = hazard_run.simulate(a, u, lim, run)
    on = hazard_run.simulate(
        a, dataclasses.replace(u, alpha_adu=np.full((u.n, 2), -2.0)), lim, run
    )
    assert off.permits.tobytes() == on.permits.tobytes()
    assert off.adu is not None and on.adu is not None
    assert not off.adu.any() and on.adu.any()
    assert on.adu.shape == (len(groups), u.n)
    # at most one ADU per lot in five years
    lots = np.bincount(np.asarray(atoms.row), np.asarray(atoms.parcels), len(groups))
    assert (on.adu <= lots[:, None] + 1e-9).all()


# --- the rate prior and its labels ----------------------------------------------------


def _proto(tmp: Path, extra: str) -> tuple[Path, Path]:
    path = tmp / "protocol.yaml"
    path.write_text("version: 1\n" + extra, encoding="utf-8")
    sha = tmp / "protocol.sha256"
    digest = hashlib.sha256(path.read_bytes()).hexdigest()
    sha.write_text(f"{digest}  protocol.yaml\n", encoding="utf-8")
    return path, sha


def test_a_real_run_without_adu_rate_fits_no_adu_and_says_so(tmp_path: Path) -> None:
    prior, labels = hazard_run.adu_rate_of(*_proto(tmp_path, ""), planted=False)
    assert prior is None
    assert labels == [hazard_run.ADU_NOT_FITTED]
    assert hazard_run.ADU_NOT_FITTED == (
        "ADU alpha not fitted: 0 ADUs (adu_rate NOT FOUND)"
    )


def test_a_planted_run_without_adu_rate_uses_the_planted_range(tmp_path: Path) -> None:
    prior, labels = hazard_run.adu_rate_of(*_proto(tmp_path, ""), planted=True)
    assert prior == hazard_run.PLANTED_ADU_RATE
    assert any("planted ADU rate" in x and "never real" in x for x in labels)


def test_a_registered_adu_rate_is_read_with_its_label(tmp_path: Path) -> None:
    text = (
        "adu_rate:\n  kind: uniform\n  low: 0.001\n  high: 0.01\n  point: 0.004\n"
        "  source: planted test\n  label: estimate, not backtested (D-1.41)\n"
    )
    prior, labels = hazard_run.adu_rate_of(*_proto(tmp_path, text), planted=False)
    assert prior is not None and prior["low"] == 0.001
    assert labels == ["ADU rate: estimate, not backtested (D-1.41)"]


@pytest.mark.parametrize(
    "bad", ["adu_rate: 0.004\n", "adu_rate:\n  kind: beta\n  low: 0\n  high: 1\n",
            "adu_rate:\n  kind: uniform\n  low: 0.1\n  high: 1.5\n"],
)  # fmt: skip
def test_a_bad_adu_rate_is_refused(tmp_path: Path, bad: str) -> None:
    with pytest.raises(ValueError, match="adu_rate"):
        hazard_run.adu_rate_of(*_proto(tmp_path, bad), planted=False)


def test_an_edited_protocol_is_refused(tmp_path: Path) -> None:
    path, sha = _proto(tmp_path, "")
    path.write_text("version: 2\n", encoding="utf-8")
    with pytest.raises(ValueError):
        hazard_run.adu_rate_of(path, sha, planted=True)


# --- the ADU result rows ----------------------------------------------------------------


def test_adu_rows_carry_the_units_basis_and_label() -> None:
    from b2p.aggregate import ADU_LABEL, ADU_UNITS_BASIS, adu_results

    assert ADU_UNITS_BASIS == "ADUs built (most are not counted in Census permits)"
    assert ADU_LABEL == "ADU response: estimate, not backtested"
    atoms, groups = _two_sides(9)
    a = AtomSet(atoms, [RowKey(g.scenario, g.side, g.county_fips, NO_CELL, "", "")
                        for g in groups], np.zeros(0), [])  # fmt: skip
    u = dataclasses.replace(_draws(9, 16, 2), alpha_adu=np.full((16, 2), -2.0))
    run = methods.resolve(methods.default_methods())
    sim = hazard_run.simulate(a, u, {g.county_fips: 1e9 for g in groups}, run)
    rows = adu_results(sim, ["x"], refused=None)
    assert {r.county_fips for r in rows} == {g.county_fips for g in groups}
    for r in rows:
        assert r.units_basis == ADU_UNITS_BASIS and r.label == ADU_LABEL
        assert r.median is not None and r.bill is not None and r.today is not None
    refused = adu_results(sim, ["x"], refused=hazard_run.ADU_NOT_FITTED)
    for r in refused:
        assert r.median is None and r.bill is None
        assert r.no_estimate_reason == hazard_run.ADU_NOT_FITTED
