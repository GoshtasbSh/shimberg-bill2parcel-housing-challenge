"""Tests of the WP3 fit inputs (B7b; 06-DESIGN D-1.3, D-1.4, D-1.42, D-4.8 (0), FI-7):
s_exist and the new-plat line, the mean annual fit target, the stock and flow beta
roots with the H0 / F5 check path, units per building shrunk county to RPC to state,
the NB dispersion, rho_y, the method-of-moments shock sd and the method-keyed rows.
Every atom and count here is synthetic. Session V20 made this file (WP3).
"""

import math
from typing import Any

import numpy as np
import pytest
from b2p import fit, fit_inputs, hazard
from test_fit_floor import neutral, pair, target_of

C = len(hazard.CLASSES)


# --- s_exist (D-1.42) -------------------------------------------------------------


def built() -> dict[str, Any]:
    """Eight parcels built in 2017 or 2018 in two counties: units 1, 1, 2, 6, 1, 3,
    1, 40 (classes 1-unit, 1-unit, 2-units, 5+, 1-unit, 3-4, 1-unit, 5+)."""
    return {
        "year": np.array([2017, 2017, 2017, 2017, 2018, 2018, 2018, 2018]),
        "county": np.array([0, 0, 0, 1, 0, 1, 1, 1]),
        "units": np.array([1.0, 1.0, 2.0, 6.0, 1.0, 3.0, 1.0, 40.0]),
    }


def test_s_exist_is_units_on_existing_parcels_over_all_units() -> None:
    b = built()
    existed = {2017: np.array([1, 0, 1, 1, 0, 0, 0, 0], bool),
               2018: np.array([0, 0, 0, 0, 1, 1, 0, 1], bool)}  # fmt: skip
    atoms_ = {y: np.ones(8, bool) for y in (2017, 2018)}
    s = fit_inputs.s_exist(b["year"], b["county"], b["units"], existed, atoms_,
                           years=(2017, 2018), counties=2, lag=1)  # fmt: skip
    assert s.share.shape == (2, 2, C)
    assert s.share[0, 0, 0] == 0.5  # 1-unit, county 0, 2017: 1 of 2 units existed
    assert s.share[0, 0, 1] == 1.0  # 2-units
    assert s.share[0, 1, 3] == 1.0  # 5+, county 1
    assert s.share[1, 1, 0] == 0.0  # 1-unit, county 1, 2018: the parcel is new
    assert s.share[1, 1, 3] == 1.0
    assert math.isnan(s.share[0, 0, 2])  # no units built: no share
    assert s.numerator[1, 1, 2] == 3.0 and s.denominator[1, 1, 2] == 3.0
    assert s.lag == 1 and s.found.tolist() == [True, True]


def test_s_exist_numerator_parcels_are_inside_the_vintage_atom_set() -> None:
    b = built()
    existed = {y: np.ones(8, bool) for y in (2017, 2018)}
    in_atoms = {2017: np.array([1, 1, 0, 1, 0, 0, 0, 0], bool),
                2018: np.array([0, 0, 0, 0, 1, 0, 1, 1], bool)}  # fmt: skip
    s = fit_inputs.s_exist(b["year"], b["county"], b["units"], existed, in_atoms,
                           years=(2017, 2018), counties=2, lag=1)  # fmt: skip
    for y in (2017, 2018):
        rows = s.in_numerator & (b["year"] == y)
        assert not (rows & ~in_atoms[y]).any()  # numerator parcels within the atoms
    assert s.share[0, 0, 1] == 0.0  # the 2-unit parcel is outside the 2017 atoms


def test_a_missing_prior_vintage_gives_not_found_for_its_year() -> None:
    b = built()
    existed = {2017: None, 2018: np.ones(8, bool)}
    s = fit_inputs.s_exist(b["year"], b["county"], b["units"], existed,
                           {y: np.ones(8, bool) for y in (2017, 2018)},
                           years=(2017, 2018), counties=2, lag=3)  # fmt: skip
    assert s.found.tolist() == [False, True]
    assert np.isnan(s.share[0]).all()
    assert s.share[1, 0, 0] == 1.0


def test_s_exist_rows_exist_for_lags_1_2_and_3() -> None:
    b = built()
    rows = fit_inputs.s_exist_lags(
        b["year"], b["county"], b["units"],
        lambda y, lag: np.ones(8, bool) if y - lag >= 2015 else None,
        {y: np.ones(8, bool) for y in (2017, 2018)},
        years=(2017, 2018), counties=2,
    )  # fmt: skip
    assert [r.lag for r in rows] == [1, 2, 3]
    assert rows[2].found.tolist() == [False, True]  # 2017 - 3 = 2014F not present


def test_the_match_rate_is_the_share_of_prior_ids_found_in_the_roll() -> None:
    assert fit_inputs.match_rate(["a", "b", "c", "c", None], ["a", "c", "z"]) == 2 / 3
    assert math.isnan(fit_inputs.match_rate([], ["a"]))


# --- the fit target and the new-plat line -------------------------------------------


def test_fit_target_is_bps_times_s_exist_averaged_and_new_plat_completes_bps() -> None:
    bps = np.zeros((3, 1, C))
    bps[:, 0, 0] = [100.0, 120.0, 80.0]
    bps[:, 0, 3] = [0.0, 60.0, 30.0]
    share = np.full((3, 1, C), 0.8)
    share[0, 0, 0] = 0.5
    t = fit_inputs.fit_target(bps, share, years=(2015, 2016, 2017))
    assert t.per_year[0, 0, 0] == 50.0
    assert abs(t.mean[0, 0] - (50 + 96 + 64) / 3) < 1e-12
    assert abs(t.mean[0, 3] - (0 + 48 + 24) / 3) < 1e-12
    np.testing.assert_allclose(t.mean + t.new_plat, bps.mean(axis=0), rtol=1e-15)
    np.testing.assert_allclose(t.per_year + t.new_plat_year, bps, rtol=1e-15)
    assert t.years == (2015, 2016, 2017)


def test_a_year_without_s_exist_is_left_out_of_the_target_and_named() -> None:
    bps = np.ones((2, 1, C)) * 10.0
    share = np.full((2, 1, C), 0.5)
    share[0] = np.nan  # its prior vintage is NOT FOUND
    t = fit_inputs.fit_target(bps, share, years=(2015, 2016))
    assert t.years == (2016,) and t.skipped == (2015,)
    np.testing.assert_allclose(t.mean, 5.0)


def test_a_cell_with_bps_units_but_no_built_parcels_takes_share_zero_labelled() -> None:
    bps = np.ones((1, 1, C)) * 10.0
    share = np.full((1, 1, C), np.nan)
    share[0, 0, 0] = 0.4
    t = fit_inputs.fit_target(bps, share, years=(2016,), found=np.array([True]))
    assert t.mean[0, 0] == 4.0
    assert t.mean[0, 1] == 0.0 and t.new_plat[0, 1] == 10.0
    assert (0, hazard.CLASSES[1]) in t.no_built


def test_today_reproduces_the_fit_target_per_draw_at_1e_9() -> None:
    base, _ = pair()
    bps = np.stack([target_of(base, 0.06), target_of(base, 0.04)])
    share = np.full(bps.shape, 0.9)
    t = fit_inputs.fit_target(bps, share, years=(2016, 2017))
    u = neutral(8, beta=np.linspace(0.0, 1.4, 8))
    p = fit.picked(base, u)
    f = fit.fit_alpha(p, u.beta, t.mean, 0.0)
    got = fit.annual_units(p, f.alpha, u.beta, 0.0)
    live = t.mean > 0
    for d in range(8):
        np.testing.assert_allclose(got[d][live], t.mean[live], rtol=1e-9)
        np.testing.assert_allclose((got[d] + t.new_plat)[live],
                                   bps.mean(axis=0)[live], rtol=1e-9)  # fmt: skip


# --- the beta root per prior draw (D-1.4 case c, numerator match) ---------------------


@pytest.mark.parametrize("numerator", ["flow", "stock"])
def test_planted_beta_is_recovered_for_a_flow_and_a_stock_row(numerator: str) -> None:
    base, plus = pair()
    u = neutral(4)
    t = target_of(base)
    kw: dict[str, Any] = {"numerator": numerator}
    if numerator == "stock":
        kw["h0"] = 5_000.0
    for beta in (0.35, 0.9):
        e_star = fit.elasticity(base, plus, u, t, 0.0, beta, **kw)
        b = fit.bounds(base, plus, u, t, 0.0, sweep_top=e_star, **kw)
        got = fit_inputs.beta_of_draws(b, [e_star, e_star])
        assert got.beta.shape == (2,)
        assert abs(got.beta[0] - beta) < 1e-6 and got.labels == [None, None]


def test_draws_below_the_floor_map_to_zero_with_the_label() -> None:
    base, plus = pair()
    u = neutral(2)
    b = fit.bounds(base, plus, u, target_of(base), 0.0, sweep_top=0.1)
    got = fit_inputs.beta_of_draws(b, [b.e0 / 2, b.e0 * 1.0001])
    assert got.beta[0] == 0.0 and got.labels[0] is not None
    assert got.beta[1] > 0.0 and got.labels[1] is None
    assert got.floor_share == 0.5


def test_flow_from_stock_is_e_stock_times_h0_over_f5() -> None:
    assert fit_inputs.flow_from_stock(0.02, 50_000.0, 2_000.0) == 0.02 * 25.0
    with pytest.raises(ValueError, match="h0 and f5"):
        fit_inputs.flow_from_stock(0.02, 0.0, 2_000.0)


def test_the_simulate_path_and_the_h0_f5_path_agree_within_the_logged_bound() -> None:
    base, plus = pair()
    u = neutral(3)
    t = target_of(base)
    for h0 in (1e4, 1e6):
        c = fit_inputs.check_path(base, plus, u, t, 0.0, 0.6, h0=h0)
        assert c.f5 == c.u0  # F5 defaults to the simulated five-year units
        assert abs(c.converted - c.e_flow) <= c.bound * abs(c.e_flow)
        assert c.gap > 0.0  # the paths differ by the log curvature and F5 / H0
    small = fit_inputs.check_path(base, plus, u, t, 0.0, 0.6, h0=1e6)
    large = fit_inputs.check_path(base, plus, u, t, 0.0, 0.6, h0=1e4)
    assert small.bound < large.bound


# --- units per building (D-4.8 (0)) --------------------------------------------------


def bps_rows() -> dict[str, Any]:
    """Counties A (RPC r1), B (r1), D (r2); 5+ buildings only in A and D."""
    rows = [
        (2017, "A", "5+ units", 2, 60), (2018, "A", "5+ units", 1, 30),
        (2018, "B", "1-unit", 5, 5), (2018, "D", "5+ units", 1, 10),
        (2019, "A", "5+ units", 9, 900),  # after t-1: never read
        (2018, "A", "2-units", 2, 4),
    ]  # fmt: skip
    y, f, s, b, n = zip(*rows, strict=True)
    return {"year": np.array(y), "fips": np.array(f, object),
            "structure": np.array(s, object), "bldgs": np.array(b, float),
            "units": np.array(n, float)}  # fmt: skip


def test_units_per_building_shrinks_county_to_rpc_to_state() -> None:
    r = bps_rows()
    regions = {"A": "r1", "B": "r1", "D": "r2", "E": "r3"}
    up = fit_inputs.units_per_building(**r, regions=regions, last_year=2018)
    i = {c: k for k, c in enumerate(up.counties)}
    five = hazard.CLASSES.index("5+ units")
    assert up.value[i["A"], five] == 30.0  # own: 90 units over 3 buildings
    assert up.level[i["A"], five] == "county"
    assert up.value[i["B"], five] == 30.0  # RPC r1 (A only has buildings)
    assert up.level[i["B"], five] == "rpc"
    assert up.value[i["E"], five] == 100.0 / 4.0  # state: 100 units, 4 buildings
    assert up.level[i["E"], five] == "state"
    assert up.value[i["D"], five] == 10.0
    three = hazard.CLASSES.index("3-4 units")
    assert up.level[i["A"], three] == "not_found" and math.isnan(
        up.value[i["A"], three]
    )


# --- NB dispersion, rho_y and the shock sd ----------------------------------------


def test_nb_dispersion_is_the_moment_estimate_per_class() -> None:
    obs = np.zeros((3, 1, C))
    mean = np.zeros((3, 1, C))
    obs[:, 0, 0] = [8.0, 12.0, 10.0]
    mean[:, 0, 0] = 10.0
    nb = fit_inputs.nb_dispersion(obs, mean)
    # k = sum((y - mu)^2 - y) / sum(mu^2) = (4 + 4 + 0 - 30) / 300 < 0: Poisson
    assert nb.k[0] == 0.0 and nb.poisson[0]
    obs[:, 0, 3] = [0.0, 30.0, 0.0]
    mean[:, 0, 3] = 10.0
    nb = fit_inputs.nb_dispersion(obs, mean)
    assert abs(nb.k[3] - (100 + 400 + 100 - 30) / 300) < 1e-15
    assert nb.cells[3] == 3 and nb.cells[1] == 0 and math.isnan(nb.k[1])


def test_nb_dispersion_recovers_a_planted_k() -> None:
    rng = np.random.default_rng(7)
    k, mu = 0.5, 40.0
    y = rng.negative_binomial(1 / k, 1 / (1 + k * mu), size=(4000, 1, C)).astype(float)
    nb = fit_inputs.nb_dispersion(y, np.full(y.shape, mu))
    assert abs(nb.k[0] - k) < 0.05


def test_rho_y_is_the_pooled_lag_1_correlation_of_the_residuals() -> None:
    r = np.zeros((4, 1, C))
    r[:, 0, 0] = [1.0, -1.0, 2.0, -2.0]
    got = fit_inputs.rho_y(r)
    assert abs(got.pooled - (-1 - 2 - 4) / 10) < 1e-15
    assert abs(got.by_class[0] - got.pooled) < 1e-15 and math.isnan(got.by_class[1])
    rng = np.random.default_rng(1)
    e = rng.normal(size=(20000, 1, 1))
    x = np.zeros((20000, 1, C))
    for t in range(1, 20000):
        x[t, 0, 0] = 0.6 * x[t - 1, 0, 0] + e[t, 0, 0]
    assert abs(fit_inputs.rho_y(x).pooled - 0.6) < 0.03


def test_the_shock_sd_recovers_planted_year_offsets() -> None:
    base, _ = pair()
    u = neutral(2, beta=0.5)
    p = fit.picked(base, u)
    alpha = np.full((2, 1, C), -3.0)
    alpha[:, 0, 3] = -2.5
    delta = np.array([0.3, -0.2, 0.1, -0.4, 0.2])
    yearly = np.stack([fit.annual_units(p, alpha + d, u.beta, 0.0)[0] for d in delta])
    live = yearly[0] > 0
    sd = fit_inputs.shock_sd(p, u.beta, yearly)
    want = math.sqrt(((delta - delta.mean()) ** 2).sum() / (delta.size - 1))
    for k in np.flatnonzero(live[0]):
        assert abs(sd.by_class[k] - want) < 1e-9
        np.testing.assert_allclose(np.diff(sd.offsets[:, 0, 0, k]), np.diff(delta),
                                   atol=1e-9)  # fmt: skip
    assert sd.label == "estimate"


def test_a_year_with_no_units_is_counted_not_an_offset() -> None:
    base, _ = pair()
    u = neutral(1)
    p = fit.picked(base, u)
    yearly = np.stack([target_of(base, 0.05), target_of(base, 0.0)])
    sd = fit_inputs.shock_sd(p, u.beta, yearly)
    assert sd.zero_years[hazard.CLASSES.index("3-4 units")] == 1
    assert math.isnan(sd.by_class[hazard.CLASSES.index("3-4 units")])  # one year left


# --- A2: rows keyed by method id ----------------------------------------------------


def test_alpha_and_e0_rows_are_keyed_by_method_id() -> None:
    rows = fit_inputs.method_rows(e0=0.12, alpha_mean=np.zeros((1, C)))
    assert list(rows) == [fit.DEFAULT_RULE]
    assert rows[fit.DEFAULT_RULE]["e0"] == 0.12
    with pytest.raises(ValueError, match="not fitted"):
        fit_inputs.method_rows(e0=0.1, alpha_mean=np.zeros((1, C)), method="mnl@0.1.0")


# --- the store readers (NAL built years, Map Data PINs, BPS) -------------------------


def write_inputs(tmp: Any) -> tuple[Any, Any, Any]:
    import pyarrow as pa
    import pyarrow.parquet as pq

    nal = tmp / "nal.parquet"
    pq.write_table(pa.table({
        "parcel_id": ["00001-000-000", "00002-000-000", "00003-000-000",
                      "00004-000-000", "00005-000-000"],
        "act_yr_blt": [2017, 2017, 2018, 2010, 2018],
        "no_res_unts": [1, 4, 1, 1, 0],
    }), nal)  # fmt: skip
    pin = tmp / "pin.parquet"
    pq.write_table(pa.table({
        "vintage": ["2015F", "2016F", "2016F", "2017F", "2017F", "2017F"],
        "parcel_id": ["00001 000 000", "00001-000-000", "00002-000-000",
                      "00001-000-000", "00003-000-000", "Null"],
    }), pin)  # fmt: skip
    bps = tmp / "bps.parquet"
    rows = [(y, "12001", s, b, n) for y in (2017, 2018)
            for s, b, n in (("1-unit", 3, 3), ("2-units", 0, 0), ("3-4 units", 1, 4),
                            ("5+ units", 0, 0))]  # fmt: skip
    rows.append((2018, "12003", "5+ units", 2, 20))
    y, f, s, b, n = zip(*rows, strict=True)
    pq.write_table(pa.table({"year": list(y), "county_fips": list(f),
                             "structure": list(s), "bldgs": list(b),
                             "units": list(n)}), bps)  # fmt: skip
    return nal, pin, bps


def test_read_s_exist_reads_built_years_and_prior_pins(tmp_path: Any) -> None:
    nal, pin, _ = write_inputs(tmp_path)
    r = fit_inputs.read_s_exist(nal, pin, years=(2017, 2018))
    one, three = r.rows[0], r.rows[2]
    assert [x.lag for x in r.rows] == [1, 2, 3]
    # 2017, L 1: the 2016F file holds parcels 1 and 2 (both built in 2017)
    assert one.share[0, 0, 0] == 1.0 and one.share[0, 0, 2] == 1.0
    # 2018, L 1: 2017F holds parcel 3; parcel 5 has no units and is not counted
    assert one.share[1, 0, 0] == 1.0
    # L 3: 2014F and 2015F are needed; 2014F is not in the file: NOT FOUND
    assert three.found.tolist() == [False, True]
    assert three.share[1, 0, 0] == 0.0  # parcel 3 is not in 2015F
    assert r.match[(2017, 2)] == 1.0  # the 2015F spaced id is read in NAL spelling
    assert r.match[(2018, 1)] == 1.0  # the Null id is no id
    assert math.isnan(r.match[(2017, 3)])  # 2014F NOT FOUND
    assert r.vintages == ("2015F", "2016F", "2017F")


def test_read_bps_gives_units_and_buildings_per_year_and_class(tmp_path: Any) -> None:
    _, _, bps = write_inputs(tmp_path)
    b = fit_inputs.read_bps(bps, "12001", years=(2017, 2018))
    assert b.units.shape == (2, 1, C) and b.units[0, 0, 2] == 4.0
    assert b.bldgs[1, 0, 0] == 3.0
    assert b.all_rows["county_fips"].tolist().count("12003") == 1


def test_h0_is_the_mean_july_1_stock_of_the_used_fit_years(tmp_path: Any) -> None:
    import pyarrow as pa
    import pyarrow.parquet as pq

    p = tmp_path / "pep.parquet"
    pq.write_table(pa.table({"vintage": ["2019"] * 3 + ["2024"],
                             "year": [2016, 2017, 2018, 2020],
                             "measure": ["housing_units_july_1"] * 4,
                             "value": [100.0, 110.0, 120.0, 200.0]}), p)  # fmt: skip
    h = fit_inputs.read_h0(p, years=(2016, 2017, 2018))
    assert h.h0 == 110.0 and h.by_year == {2016: 100.0, 2017: 110.0, 2018: 120.0}
    with pytest.raises(ValueError, match="2019"):
        fit_inputs.read_h0(p, years=(2018, 2019))


# --- WP3 part 1 checker LOWs (folded into WP3b) -------------------------------------


def test_a_missing_atom_roll_gives_not_found_even_when_the_lag_file_exists(
    tmp_path: Any,
) -> None:
    import pyarrow as pa
    import pyarrow.parquet as pq

    nal, _, _ = write_inputs(tmp_path)
    pin = tmp_path / "pin2.parquet"
    ids = ["00001-000-000", "00002-000-000"]
    pq.write_table(pa.table({"vintage": ["2015F", "2015F"], "parcel_id": ids}), pin)
    r = fit_inputs.read_s_exist(nal, pin, years=(2017,))
    two = r.rows[1]  # L 2 reads 2015F, but the 2017 atom roll 2016F is missing
    assert two.lag == 2 and two.found.tolist() == [False]
    assert np.isnan(two.share).all()


def test_check_path_refuses_a_today_with_no_units() -> None:
    base, plus = pair()
    u = neutral(2)
    with pytest.raises(ValueError, match="no units"):
        fit_inputs.check_path(base, plus, u, np.zeros((1, C)), 0.0, 0.5, h0=1e4)


def two_counties() -> tuple[Any, Any]:
    from test_fit_floor import atoms

    rng = np.random.default_rng(11)
    g = np.stack([rng.uniform(-0.5, 0.5, 80), rng.uniform(-0.8, 0.2, 80)], 1)
    units = np.stack([np.full(80, 3.0), np.full(80, 6.0)], 1)
    return atoms(g, units, county=np.arange(80) % 2), g


def test_the_shock_sd_pools_counties_around_the_mean_target_alpha() -> None:
    base, _ = two_counties()
    u = neutral(1, counties=2, beta=0.5)
    p = fit.picked(base, u)
    alpha = np.full((1, 2, C), -3.0)
    delta = np.array([[0.6, -0.1], [-0.3, 0.0], [0.1, 0.9], [-0.5, -0.4], [0.9, 0.3]])
    yearly = np.stack(
        [fit.annual_units(p, alpha + d[None, :, None], u.beta, 0.0)[0] for d in delta]
    )
    sd = fit_inputs.shock_sd(p, u.beta, yearly)

    def pooled_sd(centre: Any) -> float:
        a0 = fit.fit_alpha(p, u.beta, centre, 0.0).alpha
        x = [fit.fit_alpha(p, u.beta, yearly[y], 0.0).alpha[:, :, 2] for y in range(5)]
        v = (np.stack(x) - a0[:, :, 2])[:, 0, :].ravel()  # 3-4 units, both counties
        return math.sqrt(((v - v.mean()) ** 2).sum() / (v.size - 1))

    k = hazard.CLASSES.index("3-4 units")
    mean_sd = pooled_sd(yearly.mean(axis=0))
    assert abs(sd.by_class[k] - mean_sd) < 1e-9
    assert abs(pooled_sd(np.median(yearly, axis=0)) - mean_sd) > 1e-3  # discriminates


def test_years_above_capacity_and_zero_years_are_counted_and_left_out() -> None:
    base, _ = pair()
    u = neutral(1)
    p = fit.picked(base, u)
    ok = target_of(base, 0.05)
    over = target_of(base, 2.0)  # above the units at stake: alpha NaN
    yearly = np.stack([ok, ok * 1.2, over, target_of(base, 0.0)])
    sd = fit_inputs.shock_sd(p, u.beta, yearly)
    k = hazard.CLASSES.index("3-4 units")
    assert sd.unfit_years[k] == 1 and sd.zero_years[k] == 1
    assert np.isfinite(sd.by_class[k])  # the two usable years
    assert "left out" in sd.note and "counted" in sd.note


def test_read_h0_refuses_a_year_in_two_pep_vintages(tmp_path: Any) -> None:
    import pyarrow as pa
    import pyarrow.parquet as pq

    p = tmp_path / "pep.parquet"
    pq.write_table(pa.table({"vintage": ["2019", "2024"], "year": [2019, 2019],
                             "measure": ["housing_units_july_1"] * 2,
                             "value": [100.0, 101.0]}), p)  # fmt: skip
    with pytest.raises(ValueError, match="two PEP vintages"):
        fit_inputs.read_h0(p, years=(2019,))


# --- WP3c FIX3: one pooled shock sd (lead, STATUS "Shock sd pooled"; D-1.23) ---------


def test_the_pooled_shock_sd_weights_class_variances_by_mean_target_units() -> None:
    """D-1.23 shares one shock across classes: the pooled sd is the method-of-moments
    sd over every class's per-year offsets, each class's variance weighted by its
    mean target units; the per-class sds stay as a diagnostic."""
    base, _ = pair()
    u = neutral(1, beta=0.5)
    p = fit.picked(base, u)
    alpha = np.full((1, 1, C), -3.0)
    deltas = np.zeros((5, C))
    deltas[:, :] = np.array([0.3, -0.2, 0.1, -0.4, 0.2])[:, None]
    deltas[:, 3] = [0.6, -0.5, 0.0, 0.4, -0.5]  # the 5+ class moves more
    yearly = np.stack([fit.annual_units(p, alpha + d, u.beta, 0.0)[0] for d in deltas])
    sd = fit_inputs.shock_sd(p, u.beta, yearly)
    w = yearly.mean(axis=0).sum(axis=0)  # mean target units per class
    live = np.isfinite(sd.by_class) & (w > 0)
    assert live[3] and live.sum() >= 2
    want = math.sqrt((w[live] * sd.by_class[live] ** 2).sum() / w[live].sum())
    assert abs(sd.pooled - want) < 1e-12
    assert np.allclose(sd.weights, w)
    assert sd.by_class[3] > sd.by_class[live][0]
    assert "pooled" in fit_inputs.SHOCK_POOLED_NOTE
    assert "estimate" in fit_inputs.SHOCK_POOLED_NOTE


def test_the_pooled_shock_sd_is_nan_when_no_class_has_two_offsets() -> None:
    base, _ = pair()
    u = neutral(1)
    p = fit.picked(base, u)
    yearly = np.stack([target_of(base, 0.05)])  # one year: no class has 2 offsets
    sd = fit_inputs.shock_sd(p, u.beta, yearly)
    assert math.isnan(sd.pooled)


def _row(num: np.ndarray, den: np.ndarray, found: list[bool]) -> Any:
    share = np.full(num.shape, np.nan)
    np.divide(num, den, out=share, where=den > 0)
    return fit_inputs.SExist(1, (2016, 2017, 2018), share, num, den,
                             np.array(found), np.zeros(0, bool))  # fmt: skip


def test_gap_cells_take_the_county_class_share_pooled_over_found_years() -> None:
    # D2 (team lead 2026-12-03): 2017 has BPS 5+ units but no NAL 5+ unit built.
    num, den = np.zeros((3, 1, C)), np.zeros((3, 1, C))
    num[0, 0, 3], den[0, 0, 3] = 2.0, 8.0  # 2016: 2 of 8 on existing parcels
    num[2, 0, 3], den[2, 0, 3] = 4.0, 8.0  # 2018: 4 of 8
    num[:, 0, 0], den[:, 0, 0] = 1.0, 2.0  # 1-unit: built every year
    bps = np.zeros((3, 1, C))
    bps[:, 0, 3] = 20.0
    bps[:, 0, 0] = 5.0
    bps[1, 0, 2] = 4.0  # 3-4 units permitted in 2017, never built in a found year
    share, cells = fit_inputs.gap_filled(_row(num, den, [True, True, True]), bps)
    assert share[1, 0, 3] == 6.0 / 16.0  # pooled over the found years
    assert share[1, 0, 2] == 0.0  # none built in any found year: NO_BUILT_NOTE
    assert share[0, 0, 3] == 0.25 and share[1, 0, 0] == 0.5  # others unchanged
    assert math.isnan(share[0, 0, 1])  # no BPS units: no gap, stays NaN
    assert cells == [(2017, 0, hazard.CLASSES[2]), (2017, 0, hazard.CLASSES[3])]
    t = fit_inputs.fit_target(bps, share, years=(2016, 2017, 2018),
                              found=np.array([True, True, True]))  # fmt: skip
    assert not t.no_built  # every gap was filled before the target


def test_gap_filling_skips_years_not_found_and_leaves_a_full_county_as_it_was() -> None:
    num, den = np.zeros((3, 1, C)), np.zeros((3, 1, C))
    num[:, 0, :], den[:, 0, :] = 1.0, 4.0
    bps = np.full((3, 1, C), 3.0)
    full = _row(num, den, [True, True, True])
    share, cells = fit_inputs.gap_filled(full, bps)
    assert cells == [] and np.array_equal(share, full.share)
    den[1, 0, 3] = 0.0  # a gap in a year whose prior vintage is NOT FOUND
    share, cells = fit_inputs.gap_filled(_row(num, den, [True, False, True]), bps)
    assert cells == [] and math.isnan(share[1, 0, 3])
