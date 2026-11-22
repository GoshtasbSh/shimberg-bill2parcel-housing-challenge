"""Tests of b2p.sales: the SAIPE variance-ratio shrink (A1-5a row 12a), qualified sales
(DOR codes 01 and 02), the recent-build rule (D-1.44) and the LOA flag (D-1.16).
Session V14a made them; every number here is synthetic."""

import numpy as np
import pytest
from b2p.sales import (
    QUALIFIED_CODES,
    between_variance,
    loa_flag,
    log_median_cell,
    per_parcel,
    qualified,
    sales_stats,
    shrink,
    shrink_weight,
)

REGIONS = {"12001": "r1", "12003": "r1", "12005": "r2"}
FIPS = {11: "12001", 12: "12003", 13: "12005"}


def test_weight_is_sampling_over_total_variance() -> None:
    assert float(shrink_weight(0.01, 0.03)) == pytest.approx(0.25)
    est, w = shrink(np.log(1.2), 0.01, np.log(1.0), 0.03)
    assert float(w) == pytest.approx(0.25)
    assert float(est) == pytest.approx(0.75 * np.log(1.2))


def test_n_zero_takes_the_prior_and_huge_n_keeps_the_direct_value() -> None:
    d, v, n = log_median_cell(np.array([]))
    assert n == 0 and np.isnan(d) and np.isinf(v)
    est, w = shrink(d, v, np.log(1.1), 0.02)
    assert float(w) == 1.0 and float(est) == pytest.approx(np.log(1.1))
    est, w = shrink(np.log(1.3), 1e-15, np.log(1.1), 0.02)
    assert float(w) < 1e-12 and float(est) == pytest.approx(np.log(1.3))
    est, w = shrink(np.log(1.3), 0.0, np.log(1.1), 0.02)
    assert float(w) == 0.0 and float(est) == np.log(1.3)


def test_tau_not_estimable_keeps_direct_and_no_prior_keeps_direct() -> None:
    assert np.isnan(between_variance([0.1], [0.01]))
    est, w = shrink(np.log(1.3), 0.01, np.log(1.1), float("nan"))
    assert float(w) == 0.0 and float(est) == pytest.approx(np.log(1.3))
    est, w = shrink(np.log(1.3), 0.01, float("nan"), 0.02)
    assert float(est) == pytest.approx(np.log(1.3))


def test_between_variance_by_moments() -> None:
    d = np.array([0.0, 0.2, 0.4])
    assert between_variance(d, [0.001] * 3) == pytest.approx(0.04 - 0.001)
    assert between_variance(d, [1.0] * 3) == 0.0


def test_log_median_variance_is_pi_over_two_s2_over_n() -> None:
    x = np.log(np.array([1.0, 1.1, 1.2, 1.3]))
    d, v, n = log_median_cell(x)
    assert n == 4 and d == pytest.approx(np.median(x))
    assert v == pytest.approx(np.pi / 2 * np.var(x, ddof=1) / 4)


def test_qualified_codes_and_multi_parcel_and_price() -> None:
    assert QUALIFIED_CODES == ("01", "02")
    q = qualified(
        np.array(["01", "02", "03", "11", "01", "01"], dtype=object),
        np.array([None, "", None, None, "C", None], dtype=object),
        np.array([1.0, 1.0, 1.0, 1.0, 1.0, 0.0]),
    )
    assert q.tolist() == [True, True, False, False, False, False]


def _synthetic() -> tuple[dict[str, np.ndarray], dict[str, np.ndarray]]:
    ids = [f"p{i}" for i in range(8)]
    nal = {
        "co_no": np.array([11] * 6 + [12] * 2),
        "parcel_id": np.array(ids, dtype=object),
        "dor_uc": np.array(["001"] * 4 + ["000"] * 2 + ["001"] * 2, dtype=object),
        "jv": np.array([100.0, 200.0, 300.0, 400.0, 50.0, 60.0, 100.0, 100.0]),
        "act_yr_blt": np.array([2024, 2023, 2020, 2025, np.nan, np.nan, 2025, 2025]),
        "tot_lvg_area": np.array([1000.0, 2000.0, 1500.0, 1800.0, 0, 0, 900.0, 1100.0]),
        "asmnt_yr": np.array([2026] * 8),
    }
    sales = {
        "co_no": np.array([11] * 6 + [12] * 2),
        "parcel_id": np.array(ids, dtype=object),
        "qual_cd": np.array(["01", "02", "01", "01", "01", "11", "01", "01"], object),
        "sale_yr": np.array([2025] * 8),
        "sale_prc": np.array([120.0, 220.0, 330.0, 480.0, 100.0, 70.0, 150.0, 130.0]),
        "multi_par_sal": np.array([None] * 8, dtype=object),
    }
    return sales, nal


def test_sales_stats_ratio_and_recent_builds() -> None:
    sales, nal = _synthetic()
    st = sales_stats(sales, nal, REGIONS, FIPS)
    rows = {(r["county_fips"], r["key"]): r for r in st.ratio.rows()}
    # County 11 use 001: ratios 1.2, 1.1, 1.1, 1.2 -> median of logs = log(sqrt(1.32)).
    assert rows[("12001", "001")]["n"] == 4
    # Recent builds (2025 - 2 <= built <= 2025): p0, p1, p3 in county 11 (p2 is 2020).
    ps = {(r["county_fips"]): r for r in st.price_sqft.rows()}
    assert ps["12001"]["n"] == 3
    sq = {(r["county_fips"]): r for r in st.sqft_sf.rows()}
    assert sq["12001"]["n"] == 3
    # The disqualified code 11 sale of p5 is not counted.
    assert rows[("12001", "000")]["n"] == 1
    got = per_parcel(st, ["12001", "12001", "12099"], ["001", "000", "001"])
    assert got is not None
    assert np.isfinite(got.sale_ratio[:2]).all() and np.isnan(got.sale_ratio[2])
    assert got.sqft_sf[0] == pytest.approx(sq["12001"]["value"])


def test_no_sdf_gives_no_parcel_values() -> None:
    assert per_parcel(None, ["12001"], ["001"]) is None


def test_loa_flag_beyond_ten_percent() -> None:
    got = loa_flag([1.0, 1.0, 1.0, np.nan], [1.05, 1.2, 0.85, 1.0])
    assert got.tolist() == [False, True, True, False]


def _plant(
    sales: dict[str, np.ndarray], parcel: str, year: int, price: float
) -> dict[str, np.ndarray]:
    """Return sales plus one qualified single-parcel sale of parcel (county 11)."""
    extra = {
        "co_no": 11,
        "parcel_id": parcel,
        "qual_cd": "01",
        "sale_yr": year,
        "sale_prc": price,
        "multi_par_sal": None,
    }
    return {
        k: np.append(v, np.asarray([extra[k]], dtype=v.dtype)) for k, v in sales.items()
    }


def _cell(st: object, key: str) -> dict[str, object]:
    rows = {(r["county_fips"], r["key"]): r for r in st.ratio.rows()}  # type: ignore[attr-defined]
    return rows[("12001", key)]


def test_post_assessment_date_sale_does_not_move_the_ratio() -> None:
    # A vacant (000) lot sold after the Jan 1 2026 roll date at a finished-home price
    # is not a sale of the property the 2026 just value describes (DOR SDF note).
    sales, nal = _synthetic()
    base = sales_stats(sales, nal, REGIONS, FIPS)
    late = sales_stats(_plant(sales, "p4", 2026, 5_000.0), nal, REGIONS, FIPS)
    assert _cell(late, "000")["n"] == _cell(base, "000")["n"] == 1
    assert _cell(late, "000")["value"] == pytest.approx(_cell(base, "000")["value"])
    rows = {r["county_fips"]: r for r in late.county_ratio.rows()}
    was = {r["county_fips"]: r for r in base.county_ratio.rows()}
    assert rows["12001"]["value"] == pytest.approx(was["12001"]["value"])
    assert late.ratio_window["dropped_on_or_after_assessment"] == 1


def test_pre_assessment_date_sale_does_move_the_ratio() -> None:
    sales, nal = _synthetic()
    base = sales_stats(sales, nal, REGIONS, FIPS)
    early = sales_stats(_plant(sales, "p4", 2025, 5_000.0), nal, REGIONS, FIPS)
    assert _cell(early, "000")["n"] == 2
    assert _cell(early, "000")["value"] > _cell(base, "000")["value"]
    assert early.ratio_window["kept"] == early.ratio_window["joined"]


def test_ratio_window_report_and_no_draw_note() -> None:
    sales, nal = _synthetic()
    st = sales_stats(_plant(sales, "p4", 2026, 5_000.0), nal, REGIONS, FIPS)
    rep = st.report()
    win = rep["ratio_window"]
    assert win["rule"].startswith("sale_yr < ASMNT_YR")
    assert (
        win["kept"]
        + win["dropped_on_or_after_assessment"]
        + win["dropped_no_assessment_year"]
        == win["joined"]
    )
    assert "estimate" in rep["for_sale_price_draw"]
    assert "unchanged" in rep["recent_build_window"]


def test_level_reports_where_the_weight_sits() -> None:
    # A noisy two-sale county inflates the mean sampling variance, tau2 falls to 0 and
    # every cell takes its prior (weight 1): no cell may then be labelled "county";
    # data_level keeps the deepest level with data.
    from b2p.sales import shrunk_cells

    county = ["12001"] * 2 + ["12003"] * 40 + ["12005"] * 40
    rng = np.random.default_rng(1)
    logs = np.concatenate(
        [np.log([1.0, 3.0]), rng.normal(0.1, 0.02, 40), rng.normal(0.3, 0.02, 40)]
    )
    rows = shrunk_cells(county, ["x"] * len(county), logs, REGIONS).rows()
    assert all(r["data_level"] == "county" for r in rows)
    assert all(r["prior_weight"] >= 0.5 and r["level"] != "county" for r in rows)
    # Precise, well separated counties keep their own data: level "county".
    logs = np.concatenate([rng.normal(m, 0.02, 40) for m in (0.0, 0.5, 1.0)])
    county = ["12001"] * 40 + ["12003"] * 40 + ["12005"] * 40
    rows = shrunk_cells(county, ["x"] * len(county), logs, REGIONS).rows()
    assert all(r["prior_weight"] < 0.5 and r["level"] == "county" for r in rows)
