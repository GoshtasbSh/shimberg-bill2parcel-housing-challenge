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


def _without_lots(atoms: hazard.Atoms, counties: list[int]) -> hazard.Atoms:
    assert atoms.adu is not None
    off = np.isin(np.asarray(atoms.county), counties)
    v = np.asarray(atoms.adu.valid, bool) & ~off
    return dataclasses.replace(atoms, adu=atoms.adu._replace(valid=v))


def _pool_mean(atoms: Any, groups: Any, u: Any, alpha: Any, on: Any) -> Any:
    g = hazard.adu_margins(atoms, u)
    w = np.asarray(atoms.parcels)
    p = expit(alpha[:, None] + np.asarray(u.beta)[:, None] * g[:, on])
    return (p * w[on]).sum(axis=1) / w[on].sum()


def test_a_county_with_no_eligible_lot_today_takes_the_region_then_state_alpha() -> (
    None
):
    """Lead decision "V21 ADU and new-plat answers" (a): a county with no ADU-
    eligible lot today takes the pooled alpha_ADU of its region (RPC), else of the
    state, labelled (D-1.3 zero-history rule); never one calibrated on a bill."""
    atoms, groups = _two_sides(7, 4)
    fips = sorted({g.county_fips for g in groups})
    regions = dict(zip(fips, ["r1", "r1", "r2", "r3"], strict=True))
    atoms = _without_lots(atoms, [1, 2])
    u = _draws(7, 16, 4)
    rate = np.random.default_rng(7).uniform(0.002, 0.02, u.n)
    alpha, labels = hazard_run.fit_alpha_adu(atoms, groups, u, rate, regions=regions)
    assert np.isfinite(alpha).all()
    ok = _eligible(atoms, groups)
    county = np.asarray(atoms.county)
    # region r1 pools county 0 only: county 1 takes that alpha
    assert np.allclose(alpha[:, 1], alpha[:, 0], rtol=1e-13, atol=0.0)
    # county 2 (alone in r2) takes the state pool over counties 0 and 3
    state = ok & np.isin(county, [0, 3])
    got = _pool_mean(atoms, groups, u, alpha[:, 2], state)
    assert np.allclose(got, rate, rtol=1e-13, atol=0.0)
    assert any(fips[1] in x and hazard_run.ADU_FROM_REGION in x for x in labels)
    assert any(fips[2] in x and hazard_run.ADU_FROM_STATE in x for x in labels)
    assert hazard_run.ADU_FROM_REGION == (
        "ADU alpha from region (no eligible lots today, D-1.3 zero-history rule)"
    )


def test_with_no_eligible_lot_anywhere_today_there_is_no_adu() -> None:
    atoms, groups = _two_sides(11)
    atoms = _without_lots(atoms, [0, 1])
    u = _draws(11, 16, 2)
    alpha, labels = hazard_run.fit_alpha_adu(atoms, groups, u, np.full(u.n, 0.01))
    assert (alpha == -np.inf).all()
    assert len([x for x in labels if "no ADU-eligible lot today" in x]) == 2


def test_the_region_pool_never_reads_the_bill_side() -> None:
    """Only today's lots calibrate: removing every bill-side ADU option leaves the
    fallback alpha the same bytes."""
    atoms, groups = _two_sides(12, 2)
    fips = sorted({g.county_fips for g in groups})
    regions = dict.fromkeys(fips, "r1")
    atoms = _without_lots(atoms, [1])
    u = _draws(12, 16, 2)
    rate = np.full(u.n, 0.01)
    a1, _ = hazard_run.fit_alpha_adu(atoms, groups, u, rate, regions=regions)
    assert atoms.adu is not None
    today = np.array([g.side == "today" for g in groups])[np.asarray(atoms.row)]
    v = np.asarray(atoms.adu.valid, bool) & today
    no_bill = dataclasses.replace(atoms, adu=atoms.adu._replace(valid=v))
    a2, _ = hazard_run.fit_alpha_adu(no_bill, groups, u, rate, regions=regions)
    assert a1.tobytes() == a2.tobytes()


# --- the ADU series and the BPS sum ---------------------------------------------


def test_the_adu_series_is_kept_out_of_the_permits() -> None:
    atoms, groups = _two_sides(8)
    a = AtomSet(atoms, [RowKey(g.scenario, g.side, g.county_fips, NO_CELL, "", "")
                        for g in groups], np.zeros(0), [])  # fmt: skip
    u = _draws(8, 16, 2)
    run = methods.resolve(methods.default_methods())
    lim = {g.county_fips: 1e9 for g in groups}
    off_u = dataclasses.replace(u, alpha_adu=np.full((u.n, 2), -np.inf))
    off = hazard_run.simulate(a, off_u, lim, run)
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


def _adu(n: str = "20924", per_lot: str | None = None, kind: str = "uniform") -> str:
    """A V20-schema adu_rate section (b2p.protocol.adu_rate); planted numbers."""
    if per_lot is None:
        per_lot = (
            "NOT FOUND" if n == "NOT FOUND"
            else f"{{low: {9.333 / int(n)!r}, point: {10.154 / int(n)!r}, "
            f"high: {19.154 / int(n)!r}}}"
        )  # fmt: skip
    return (
        f"adu_rate:\n  kind: {kind}\n  u_column: 27\n"
        "  per_year: {low: 9.333, point: 10.154, high: 19.154}\n"
        f"  n_lots: {n}\n  per_lot: {per_lot}\n"
        "  denominator: planted lots\n  derived: planted arithmetic\n"
        "  source: planted test\n  label: estimate, planted, never real\n"
    )


def test_a_registered_adu_rate_is_read_per_lot_with_its_label(tmp_path: Path) -> None:
    """V20's reader (b2p.protocol.adu_rate_per_lot): the drawn rate is uniform on the
    per-lot low and high, the point kept, the label printed."""
    prior, labels = hazard_run.adu_rate_of(*_proto(tmp_path, _adu()), planted=False)
    assert prior is not None
    assert prior["kind"] == "uniform"
    assert prior["low"] == pytest.approx(9.333 / 20924, rel=1e-12)
    assert prior["high"] == pytest.approx(19.154 / 20924, rel=1e-12)
    assert prior["point"] == pytest.approx(10.154 / 20924, rel=1e-12)
    assert labels == ["ADU rate: estimate, planted, never real"]


def test_a_rate_without_its_lot_count_fits_no_adu_on_a_real_run(tmp_path: Path) -> None:
    prior, labels = hazard_run.adu_rate_of(
        *_proto(tmp_path, _adu("NOT FOUND")), planted=False
    )
    assert prior is None and labels == [hazard_run.ADU_NO_N]
    assert "n_lots NOT FOUND" in hazard_run.ADU_NO_N
    planted, _ = (
        hazard_run.adu_rate_of(*_proto(tmp_path / "p", _adu("NOT FOUND")), planted=True)
        if (tmp_path / "p").mkdir() is None
        else (None, None)
    )
    assert planted == hazard_run.PLANTED_ADU_RATE


def test_the_registered_protocol_gives_v20s_per_lot_rate() -> None:
    from b2p import protocol

    prior, labels = hazard_run.adu_rate_of(
        protocol.PROTOCOL, protocol.SHA_FILE, planted=False
    )
    lot = protocol.adu_rate_per_lot()
    assert prior is not None
    assert (prior["low"], prior["point"], prior["high"]) == (
        lot["low"],
        lot["point"],
        lot["high"],
    )
    assert labels and labels[0].startswith("ADU rate: estimate")


@pytest.mark.parametrize(
    "bad", ["adu_rate: 0.004\n", None, "bad per_lot"],
)  # fmt: skip
def test_a_bad_adu_rate_is_refused(tmp_path: Path, bad: str | None) -> None:
    text = (
        _adu(kind="beta") if bad is None
        else _adu(per_lot="{low: 0.1, point: 0.2, high: 0.3}") if bad == "bad per_lot"
        else bad
    )  # fmt: skip
    with pytest.raises(ValueError, match="adu_rate"):
        hazard_run.adu_rate_of(*_proto(tmp_path, text), planted=False)


def test_an_edited_protocol_is_refused(tmp_path: Path) -> None:
    path, sha = _proto(tmp_path, "")
    path.write_text("version: 2\n", encoding="utf-8")
    with pytest.raises(ValueError):
        hazard_run.adu_rate_of(path, sha, planted=True)


# --- the ADU result rows ---------------------------------------------------------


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


def test_the_adu_is_never_in_the_max_g_pick_nor_the_bps_units() -> None:
    """D-1.41: redevelopment units (what the BPS reproduce test and the alpha fit
    read) are the same bytes with no ADU option and with a certain ADU."""
    atoms, groups = _two_sides(10)
    u = _draws(10, 32, 2)
    run = NO_CAP
    plain = hazard.evaluate(dataclasses.replace(atoms, adu=None), u, methods=run)
    sure = hazard.evaluate(
        atoms, dataclasses.replace(u, alpha_adu=np.full((u.n, 2), 40.0)), methods=run
    )
    assert plain.units.tobytes() == sure.units.tobytes()
    assert plain.uncapped.tobytes() == sure.uncapped.tobytes()
    assert sure.adu.any()


# --- the registered beta rule (V21 3b; team lead "e0 denominator and beta") -------


def test_the_registered_beta_rule_gives_beta_point_in_every_draw() -> None:
    from b2p import protocol

    beta, labels = hazard_run.beta_of(protocol.PROTOCOL, protocol.SHA_FILE,
                                      planted=False)  # fmt: skip
    assert beta == protocol.beta_rule().point == 0.0
    assert labels == [protocol.BETA_NOTE]


def test_without_a_beta_rule_a_planted_run_keeps_the_e_map(tmp_path: Path) -> None:
    beta, labels = hazard_run.beta_of(*_proto(tmp_path, ""), planted=True)
    assert beta is None and labels == [hazard_run.BETA_FROM_E_MAP]
    (tmp_path / "r").mkdir()
    with pytest.raises(ValueError, match="beta_rule"):
        hazard_run.beta_of(*_proto(tmp_path / "r", ""), planted=False)


def test_draws_for_reads_the_point_beta(tmp_path: Path) -> None:
    from b2p.assumptions import load_assumptions
    from b2p.hazard import CLASSES

    root = Path(__file__).resolve().parents[2]
    s = load_assumptions(root / "assumptions" / "fl-2026q3-v2.yaml")
    p = hazard_run.Params(
        alpha=np.zeros((64, len(CLASSES))), e_to_beta=[(0.0, 0.0), (1.0, 2.0)],
        shock_sd=0.2, shares=(1.0, 0.0, 0.0), labels=[], planted=True,
    )  # fmt: skip
    prior = {"kind": "uniform", "low": 0.0, "high": 1.0}
    mapped = hazard_run.draws_for(s, ["12001"], {"12001": p}, prior, seed=42,
                                  points=4)  # fmt: skip
    point = hazard_run.draws_for(s, ["12001"], {"12001": p}, prior, seed=42,
                                 points=4, beta=0.0)  # fmt: skip
    assert np.asarray(mapped.u.beta).any()  # the e map gives beta > 0 somewhere
    assert not np.asarray(point.u.beta).any()  # the registered point: 0 everywhere
    assert point.uniforms.tobytes() == mapped.uniforms.tobytes()  # same columns
