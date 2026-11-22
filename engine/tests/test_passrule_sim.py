"""Tests of b2p.passrule_sim, the D-4.8 (5) power and false-pass simulation.

The simulation runs through the count predictive (negative-binomial building counts
per cell, randomized PIT), with AR(1) correlation across the six origins. Tests use
planted cells only; no sealed year is read. Session V26 (WP1) made this file.
"""

from pathlib import Path

import numpy as np
import pytest
from b2p import passrule_sim as ps

MARGIN = (0.75, 0.85)


def cells(n: int, m: float = 3.0, k: float = 1.0) -> list[ps.Cell]:
    return [ps.Cell(mean_bldgs=m, k=k) for _ in range(n)]


def test_cell_constants_give_exact_pooled_expectation() -> None:
    c = cells(1, m=0.3, k=0.5)[0]
    a, b = ps.inside_outside(c)
    # A calibrated predictive (V uniform) covers 80% under randomized PIT.
    assert 0.8 * a + 0.2 * b == pytest.approx(0.8, abs=1e-9)
    assert 0 <= b < a <= 1


def test_ar1_origins_have_the_asked_lag1_correlation() -> None:
    z = ps.ar1(np.random.default_rng(2), 200000, 6, 0.5)
    r = np.corrcoef(z[:, :-1].ravel(), z[:, 1:].ravel())[0, 1]
    assert r == pytest.approx(0.5, abs=0.01)
    assert z.std() == pytest.approx(1.0, abs=0.01)


def test_pass_rate_matches_the_normal_check_with_many_cells() -> None:
    # With many cells the binomial noise vanishes and the t_5 rule matches the
    # drafter's normal-origin check (06-DESIGN D-4.8: power 0.93 at SD 0.03).
    r = ps.pass_rate(cells(2000), 0.80, 0.03, 0.0, MARGIN, 4000, seed=1)
    assert r == pytest.approx(0.93, abs=0.03)
    f = ps.pass_rate(cells(2000), 0.72, 0.03, 0.0, MARGIN, 4000, seed=1)
    assert f < 0.02


def test_few_cells_add_binomial_noise_and_cut_power() -> None:
    many = ps.pass_rate(cells(2000), 0.80, 0.03, 0.0, MARGIN, 4000, seed=3)
    four = ps.pass_rate(cells(4), 0.80, 0.03, 0.0, MARGIN, 4000, seed=3)
    assert four < many / 2


def test_same_seed_same_table() -> None:
    a = ps.table(cells(8), [0.72, 0.80], [0.03], [0.0, 0.5], MARGIN, 500, seed=9)
    b = ps.table(cells(8), [0.72, 0.80], [0.03], [0.0, 0.5], MARGIN, 500, seed=9)
    assert a == b
    row = a[0]
    assert set(row) >= {"rho", "sd", "coverage", "pass_rate", "mc_se"}
    assert row["mc_se"] == pytest.approx(
        np.sqrt(row["pass_rate"] * (1 - row["pass_rate"]) / 500)
    )


def test_register_verdict_needs_false_pass_at_most_limit_at_both_points() -> None:
    rows = [
        {"rho": 0.4, "sd": 0.06, "coverage": 0.72, "pass_rate": 0.05},
        {"rho": 0.4, "sd": 0.06, "coverage": 0.88, "pass_rate": 0.11},
    ]
    v = ps.register_verdict(rows, rho=0.4, sd=0.06, limit=0.10)
    assert not v["register"] and v["false_pass"] == {0.72: 0.05, 0.88: 0.11}
    rows[1]["pass_rate"] = 0.10
    assert ps.register_verdict(rows, rho=0.4, sd=0.06, limit=0.10)["register"]


def test_fit_cells_read_only_fit_years() -> None:
    with pytest.raises(ps.SealedYear):
        ps.require_fit_years([2015, 2019, 2020])
    ps.require_fit_years([2015, 2016, 2017, 2018, 2019])


def planted_bps(tmp_path: Path, rows: list[tuple[object, ...]]) -> Path:
    import duckdb

    p = tmp_path / "permits-bps.parquet"
    con = duckdb.connect()
    con.execute(
        "CREATE TABLE t (year SMALLINT, county_fips VARCHAR, structure VARCHAR, "
        "bldgs BIGINT, units BIGINT)"
    )
    con.executemany("INSERT INTO t VALUES (?, ?, ?, ?, ?)", rows)
    con.execute(f"COPY t TO '{p}' (FORMAT parquet)")
    return p


def test_fit_cells_use_fit_years_and_moment_dispersion(tmp_path: Path) -> None:
    rows: list[tuple[object, ...]] = []
    for y, b in zip(range(2015, 2020), [2, 4, 6, 8, 10], strict=True):
        rows.append((y, "12001", "5+ units", b, b * 30))
        rows.append((y, "12003", "5+ units", b * 2, b * 60))
    rows.append((2020, "12001", "5+ units", 999, 999))  # sealed: never read
    p = planted_bps(tmp_path, rows)
    got = ps.fit_cells(p, ["12001", "12003"], range(2015, 2020))
    cell = got[("12001", "5+ units")]
    assert cell.mean_bldgs == 6.0
    # moments over counties: sum m^2 / sum (s^2 - m); m 6, 12; s^2 10, 40
    assert cell.k == pytest.approx((36 + 144) / ((10 - 6) + (40 - 12)))
    assert got[("12003", "5+ units")].k == cell.k
    with pytest.raises(ps.SealedYear):
        ps.fit_cells(p, ["12001"], range(2016, 2021))


def test_fit_cells_without_overdispersion_fall_back_to_poisson(tmp_path: Path) -> None:
    rows: list[tuple[object, ...]] = [
        (y, "12001", "1-unit", 5, 5) for y in range(2015, 2020)
    ]
    got = ps.fit_cells(planted_bps(tmp_path, rows), ["12001"], range(2015, 2020))
    assert got[("12001", "1-unit")].k == ps.POISSON_K


def test_rho_ci_uses_the_bartlett_se() -> None:
    lo, hi = ps.rho_ci(0.024, years=4, level=0.80)
    z = 1.2815515655446004
    assert (lo, hi) == pytest.approx((0.024 - z * 0.5, 0.024 + z * 0.5))
    assert ps.rho_ci(0.9, years=4, level=0.80)[1] == 0.99  # capped below 1


def test_size_from_v20_overdispersion() -> None:
    assert ps.size_from_r(0.5) == 2.0
    assert ps.size_from_r(0.0) == ps.POISSON_K
