# These tests check aggregation: bill minus today outcomes, county and state medians
# with the 80% interval, build-out bands, the funnel's last stage, county flags read
# from a deterministic run folder, and the tornado. Session 05 made them; every
# histogram, run folder and number here is synthetic or illustrative.
import json
from pathlib import Path

import numpy as np
import pyarrow as pa
import pyarrow.parquet as pq
import pytest
from b2p.aggregate import (
    CountyFlags,
    county_results,
    no_estimate_share,
    outcome,
    read_county_flags,
    read_funnel,
    state_results,
    top_driver,
    tornado,
)
from b2p.assumptions import AssumptionSet, Fixed, load_assumptions, stochastic_keys
from b2p.draws import TAKE_UP_KEYS, draw_frame
from b2p.histograms import TODAY, Histograms, Stratum, from_points
from b2p.manifests import FunnelStage, TornadoBar
from b2p.pipeline import RUN_OPTIONS
from b2p.simulate import Group, Simulated, bin_centers, simulate
from b2p.store import COUNTY_FIPS
from hypothesis import given, settings
from hypothesis import strategies as st
from test_simulate import edges, every_option, synthetic

ROOT = Path(__file__).resolve().parents[2]
DEFAULT = ROOT / "assumptions" / "fl-2026q3.yaml"
ALACHUA, BAKER, MONROE = "12001", "12003", "12087"
HORIZON = 5
# Ceilings far above any synthetic permits, for tests where they must not bind.
CEILINGS = {ALACHUA: 1e12, BAKER: 1e12}
ACSC_REASON = (
    "in the area of critical state concern Florida Keys; r067 (166.04151(7)(o)6.) "
    "exempts it, so no estimate"
)
FUNNEL = [
    FunnelStage(name="all parcels", count=50),
    FunnelStage(name="feasible", count=7),
]


def default_set() -> AssumptionSet:
    return load_assumptions(DEFAULT)


def edited(s: AssumptionSet, key: str, **update: object) -> AssumptionSet:
    items = [a.model_copy(update=update) if a.key == key else a for a in s.assumptions]
    return s.model_copy(update={"assumptions": items})


def sim_of(series: dict[Group, np.ndarray]) -> Simulated:
    """Return a Simulated whose permits, completions and stock come from series, each
    (draws, horizon) permits; completions equal permits (no lag) for easy sums."""
    groups = sorted(series)
    permits = np.stack([np.asarray(series[g], dtype=np.float64) for g in groups])
    n = permits.shape[1]
    return Simulated(
        groups=groups,
        permits=permits,
        completions=permits.copy(),
        stock=np.cumsum(permits, axis=2),
        feasible_units=np.zeros((len(groups), n)),
        feasible_parcels=np.zeros((len(groups), n), dtype=np.int64),
    )


def empty_hist() -> Histograms:
    empty = np.zeros(0)
    return from_points([], empty.astype(np.int64), empty, empty, empty, edges())


def flags_for(counties: list[str], scenarios: list[str]) -> dict:
    return {
        (c, s): CountyFlags(no_estimate_reason=None, proxy_zoning=False)
        for c in counties
        for s in scenarios
    }


def bill(county: str, scenario: str = "s1") -> Group:
    return Group(county, scenario, "bill")


def today(county: str) -> Group:
    return Group(county, TODAY, "today")


def feasible_hist(
    county_units: dict[str, float], scenario: str = "s1", with_today: bool = False
) -> Histograms:
    """Return bill strata (and, when asked, today strata) of 10 parcels per county,
    feasible at default multipliers, units each as given (illustrative)."""
    c = bin_centers(edges())
    hi, lo = c[c > 2.0][0], c[c < 0.5][-1]
    strata, stratum, units = [], [], []
    for county, u in sorted(county_units.items()):
        sides = (
            [(scenario, "bill"), (TODAY, "today")]
            if with_today
            else [(scenario, "bill")]
        )
        for name, side in sides:
            strata.append(Stratum(county, name, side, "duplex", "vacant"))  # type: ignore[arg-type]
            stratum += [len(strata) - 1] * 10
            units += [u if side == "bill" else u / 2.0] * 10
    k = len(stratum)
    order = sorted(range(len(strata)), key=strata.__getitem__)
    remap = np.argsort(order)
    return synthetic(
        [strata[i] for i in order],
        remap[np.array(stratum)],
        np.full(k, hi),
        np.full(k, lo),
        np.array(units),
    )


# --- outcome ---


def test_outcome_is_bill_minus_today() -> None:
    sim = sim_of(
        {
            bill(ALACHUA): np.full((3, HORIZON), 10.0),
            today(ALACHUA): np.full((3, HORIZON), 4.0),
        }
    )
    got = outcome(sim, "permits_authorized")
    assert set(got) == {(ALACHUA, "s1")}
    assert np.array_equal(got[(ALACHUA, "s1")], np.full(3, 30.0))


def test_stock_outcome_is_the_last_year_level_bill_minus_today() -> None:
    sim = sim_of(
        {
            bill(ALACHUA): np.full((2, HORIZON), 3.0),
            today(ALACHUA): np.full((2, HORIZON), 1.0),
        }
    )
    got = outcome(sim, "stock")[(ALACHUA, "s1")]
    assert np.array_equal(got, np.full(2, 2.0 * HORIZON))


def test_a_county_without_a_bill_group_gives_zero_minus_today() -> None:
    sim = sim_of(
        {bill(ALACHUA): np.ones((2, HORIZON)), today(BAKER): np.ones((2, HORIZON))}
    )
    got = outcome(sim, "completions", counties=[ALACHUA, BAKER], scenarios=["s1"])
    assert np.array_equal(got[(BAKER, "s1")], np.full(2, -float(HORIZON)))


def test_a_scenario_with_its_own_today_is_measured_against_it() -> None:
    # V13 D-1.20 benchmark 5: its today at the fee basis replaces the shared today
    # for that scenario only.
    sim = sim_of(
        {
            bill(ALACHUA): np.full((2, HORIZON), 10.0),
            bill(ALACHUA, "s2"): np.full((2, HORIZON), 10.0),
            Group(ALACHUA, "s2", "today"): np.full((2, HORIZON), 7.0),
            today(ALACHUA): np.full((2, HORIZON), 4.0),
        }
    )
    got = outcome(sim, "permits_authorized")
    assert np.array_equal(got[(ALACHUA, "s1")], np.full(2, 6.0 * HORIZON))
    assert np.array_equal(got[(ALACHUA, "s2")], np.full(2, 3.0 * HORIZON))


def test_an_unknown_metric_is_refused() -> None:
    sim = sim_of({bill(ALACHUA): np.ones((2, HORIZON))})
    with pytest.raises(ValueError, match="metric"):
        outcome(sim, "units")  # type: ignore[arg-type]


# --- county and state results ---


@settings(max_examples=60, deadline=None)
@given(
    st.integers(min_value=1, max_value=40),
    st.integers(min_value=0, max_value=2**32 - 1),
    st.sampled_from(["permits_authorized", "completions", "stock"]),
)
def test_p10_at_most_median_at_most_p90_everywhere(
    n: int, seed: int, metric: str
) -> None:
    rng = np.random.default_rng(seed)
    scale = rng.choice([0.0, 1e-9, 1.0, 1e6])

    def draws() -> np.ndarray:
        return rng.exponential(1.0, (n, HORIZON)) * scale

    sim = sim_of(
        {
            bill(ALACHUA): draws(),
            today(ALACHUA): draws(),
            bill(BAKER): draws(),
            today(BAKER): draws(),
        }
    )
    flags = flags_for([ALACHUA, BAKER], ["s1"])
    for c in county_results(sim, empty_hist(), flags, metric):  # type: ignore[arg-type]
        assert c.p10 is not None and c.median is not None and c.p90 is not None
        assert c.p10 <= c.median <= c.p90
    (state,) = state_results(sim, flags, {"s1": FUNNEL}, {"s1": []}, metric)  # type: ignore[arg-type]
    assert state.p10 <= state.median <= state.p90
    for band in state.buildout:
        assert band.p10 <= band.median <= band.p90


def test_state_percentiles_come_from_summed_draws_not_summed_percentiles() -> None:
    up = np.linspace(0.0, 100.0, 11)
    a = np.zeros((11, HORIZON))
    b = np.zeros((11, HORIZON))
    a[:, 0], b[:, 0] = up, up[::-1]  # perfectly opposed: the state sum is 100 always
    sim = sim_of({bill(ALACHUA): a, bill(BAKER): b})
    flags = flags_for([ALACHUA, BAKER], ["s1"])
    counties = county_results(sim, empty_hist(), flags, "permits_authorized")
    (state,) = state_results(
        sim, flags, {"s1": FUNNEL}, {"s1": []}, "permits_authorized"
    )
    assert (state.p10, state.median, state.p90) == (100.0, 100.0, 100.0)
    assert sum(c.p10 or 0.0 for c in counties) != state.p10


def test_monroe_shows_no_estimate_reason_when_the_critical_state_concern_exemption_is_on(  # noqa: E501
    tmp_path: Path,
) -> None:
    run = write_flag_run(tmp_path / "run", monroe_exempt=True)
    flags = read_county_flags(run, ["s1"], no_estimate_share(default_set()))
    sim = sim_of({bill(ALACHUA): np.ones((4, HORIZON))})
    by_county = {
        c.county_fips: c
        for c in county_results(sim, empty_hist(), flags, "permits_authorized")
    }
    monroe = by_county[MONROE]
    assert monroe.no_estimate_reason is not None
    assert "critical state concern" in monroe.no_estimate_reason
    assert (monroe.median, monroe.p10, monroe.p90) == (None, None, None)
    assert by_county[ALACHUA].no_estimate_reason is None
    assert by_county[ALACHUA].median == float(HORIZON)


def test_monroe_has_numbers_when_the_exemption_is_off(tmp_path: Path) -> None:
    run = write_flag_run(tmp_path / "run", monroe_exempt=False)
    flags = read_county_flags(run, ["s1"], no_estimate_share(default_set()))
    sim = sim_of({bill(ALACHUA): np.ones((4, HORIZON))})
    results = county_results(sim, empty_hist(), flags, "permits_authorized")
    monroe = next(c for c in results if c.county_fips == MONROE)
    assert monroe.no_estimate_reason is None
    assert (monroe.median, monroe.p10, monroe.p90) == (0.0, 0.0, 0.0)


def test_a_no_estimate_county_is_left_out_of_the_state_draws(tmp_path: Path) -> None:
    run = write_flag_run(tmp_path / "run", monroe_exempt=True)
    flags = read_county_flags(run, ["s1"], no_estimate_share(default_set()))
    sim = sim_of(
        {bill(ALACHUA): np.ones((4, HORIZON)), bill(MONROE): np.ones((4, HORIZON))}
    )
    (state,) = state_results(
        sim, flags, {"s1": FUNNEL}, {"s1": []}, "permits_authorized"
    )
    assert state.median == float(HORIZON)


def test_gate_fields_come_from_what_the_engine_knows(tmp_path: Path) -> None:
    # V09: no backtest pass rule and no tier shares exist yet, so no pass and no tier
    # is invented; the excluded county and its parcel share are reported (D-3.14).
    run = write_flag_run(tmp_path / "run", monroe_exempt=True)
    flags = read_county_flags(run, ["s1"], no_estimate_share(default_set()))
    sim = sim_of(
        {bill(ALACHUA): np.ones((4, HORIZON)), bill(MONROE): np.ones((4, HORIZON))}
    )
    rows = {
        c.county_fips: c
        for c in county_results(sim, empty_hist(), flags, "permits_authorized")
    }
    assert rows[ALACHUA].coverage_tier == "not_computed"
    assert rows[MONROE].coverage_tier == "excluded"
    assert {c.backtest_pass for c in rows.values()} == {None}
    assert rows[ALACHUA].residential_parcels == 10
    (state,) = state_results(
        sim, flags, {"s1": FUNNEL}, {"s1": []}, "permits_authorized"
    )
    assert state.pooled_gate_passed is False
    assert state.excluded_counties == [MONROE]
    assert state.excluded_parcel_share == 0.5


def test_proxy_zoning_is_flagged_per_county(tmp_path: Path) -> None:
    run = write_flag_run(tmp_path / "run", monroe_exempt=False)
    flags = read_county_flags(run, ["s1"], no_estimate_share(default_set()))
    assert flags[(ALACHUA, "s1")].proxy_zoning is True
    assert flags[(MONROE, "s1")].proxy_zoning is False


def test_county_results_count_affected_and_newly_feasible_parcels() -> None:
    h = feasible_hist({ALACHUA: 2.0}, with_today=False)
    s = default_set()
    frame = draw_frame(s, 8, 1)
    sim = simulate(h, frame, s, CEILINGS, HORIZON)
    flags = flags_for([ALACHUA], ["s1"])
    (alachua,) = county_results(sim, h, flags, "permits_authorized")
    assert alachua.parcels_affected == 10
    assert alachua.newly_feasible == 10


def test_buildout_bands_are_cumulative_and_ordered() -> None:
    rng = np.random.default_rng(7)
    sim = sim_of(
        {
            bill(ALACHUA): rng.uniform(0.0, 5.0, (50, HORIZON)),
            bill(BAKER): rng.uniform(0.0, 5.0, (50, HORIZON)),
        }
    )
    flags = flags_for([ALACHUA, BAKER], ["s1"])
    (state,) = state_results(
        sim, flags, {"s1": FUNNEL}, {"s1": []}, "permits_authorized"
    )
    assert [b.year for b in state.buildout] == list(range(1, HORIZON + 1))
    medians = [b.median for b in state.buildout]
    assert medians == sorted(medians)
    assert all(b.p10 <= b.median <= b.p90 for b in state.buildout)
    assert state.buildout[-1].median == pytest.approx(state.median)


def test_zero_take_up_gives_zero_medians_and_funnel_last_stage_zero() -> None:
    s = default_set()
    for key in TAKE_UP_KEYS:
        s = edited(s, key, value=0.0, distribution=Fixed())
    h = feasible_hist({ALACHUA: 2.0, BAKER: 3.0}, with_today=True)
    frame = draw_frame(s, 64, 3)
    sim = simulate(h, frame, s, CEILINGS, HORIZON)
    flags = flags_for([ALACHUA, BAKER], ["s1"])
    for c in county_results(sim, h, flags, "permits_authorized"):
        assert (c.median, c.p10, c.p90) == (0.0, 0.0, 0.0)
    bars = tornado(h, s, CEILINGS, "permits_authorized", HORIZON, "s1")
    (state,) = state_results(
        sim, flags, {"s1": FUNNEL}, {"s1": bars}, "permits_authorized"
    )
    assert (state.median, state.p10, state.p90) == (0.0, 0.0, 0.0)
    assert state.funnel[-1] == FunnelStage(name="permits_authorized_median", count=0)
    assert state.funnel[:-1] == FUNNEL
    assert all(b.low == b.high == 0.0 for b in state.tornado)
    assert state.top_driver is None


def every_option_hist() -> Histograms:
    """Return one bill stratum per run option in Alachua, feasible at defaults."""
    return every_option(dict.fromkeys(RUN_OPTIONS, 2.0))


def test_zero_rates_give_zero_permits_and_no_top_driver() -> None:
    s = default_set()
    for key in TAKE_UP_KEYS:
        s = edited(s, key, value=0.0, distribution=Fixed())
    h = every_option_hist()
    sim = simulate(h, draw_frame(s, 64, 5), s, CEILINGS, HORIZON)
    assert not sim.permits.any() and not sim.completions.any()
    assert np.isfinite(sim.completions).all()
    bars = tornado(h, s, CEILINGS, "permits_authorized", HORIZON, "s1")
    assert all(b.low == b.high == 0.0 for b in bars)
    assert top_driver(bars) is None


def test_funnel_last_stage_is_the_rounded_median_of_five_year_bill_permits() -> None:
    sim = sim_of(
        {
            bill(ALACHUA): np.full((3, HORIZON), 2.5),
            today(ALACHUA): np.full((3, HORIZON), 1.0),
        }
    )
    flags = flags_for([ALACHUA], ["s1"])
    (state,) = state_results(sim, flags, {"s1": FUNNEL}, {"s1": []}, "stock")
    assert state.funnel[-1] == FunnelStage(name="permits_authorized_median", count=13)


def test_county_results_keep_the_bill_and_today_levels_behind_the_outcome() -> None:
    sim = sim_of(
        {
            bill(ALACHUA): np.full((3, HORIZON), 10.0),
            today(ALACHUA): np.full((3, HORIZON), 4.0),
        }
    )
    flags = flags_for([ALACHUA], ["s1"])
    (alachua,) = county_results(sim, empty_hist(), flags, "permits_authorized")
    assert alachua.bill is not None and alachua.today is not None
    assert (alachua.bill.median, alachua.bill.p10, alachua.bill.p90) == (50.0,) * 3
    assert (alachua.today.median, alachua.today.p10, alachua.today.p90) == (20.0,) * 3
    assert alachua.median == alachua.bill.median - alachua.today.median


def test_a_no_estimate_county_has_no_bill_or_today_level(tmp_path: Path) -> None:
    run = write_flag_run(tmp_path / "run", monroe_exempt=True)
    flags = read_county_flags(run, ["s1"], no_estimate_share(default_set()))
    sim = sim_of({bill(ALACHUA): np.ones((4, HORIZON))})
    by_county = {
        c.county_fips: c
        for c in county_results(sim, empty_hist(), flags, "permits_authorized")
    }
    assert (by_county[MONROE].bill, by_county[MONROE].today) == (None, None)
    alachua = by_county[ALACHUA]
    assert alachua.bill is not None and alachua.bill.median == float(HORIZON)
    assert alachua.today is not None and alachua.today.median == 0.0


def test_state_bill_and_today_levels_sum_draws_over_estimated_counties() -> None:
    up = np.linspace(0.0, 10.0, 11)
    a = np.zeros((11, HORIZON))
    b = np.zeros((11, HORIZON))
    a[:, 0], b[:, 0] = up, up[::-1]  # opposed: the bill sum is 10 in every draw
    sim = sim_of(
        {
            bill(ALACHUA): a,
            bill(BAKER): b,
            today(ALACHUA): np.full((11, HORIZON), 1.0),
            today(BAKER): np.full((11, HORIZON), 2.0),
        }
    )
    flags = flags_for([ALACHUA, BAKER], ["s1"])
    (state,) = state_results(
        sim, flags, {"s1": FUNNEL}, {"s1": []}, "permits_authorized"
    )
    assert state.bill is not None and state.today is not None
    assert (state.bill.p10, state.bill.median, state.bill.p90) == (10.0,) * 3
    assert (state.today.p10, state.today.median, state.today.p90) == (15.0,) * 3
    assert state.median == state.bill.median - state.today.median


def test_state_levels_are_zero_when_every_county_has_no_estimate() -> None:
    sim = sim_of({bill(ALACHUA): np.ones((4, HORIZON))})
    flags = {
        (ALACHUA, "s1"): CountyFlags(no_estimate_reason="none", proxy_zoning=False)
    }
    (state,) = state_results(
        sim, flags, {"s1": FUNNEL}, {"s1": []}, "permits_authorized"
    )
    assert state.bill is not None and state.today is not None
    assert (state.bill.median, state.bill.p10, state.bill.p90) == (0.0,) * 3
    assert (state.today.median, state.today.p10, state.today.p90) == (0.0,) * 3


def test_read_funnel_returns_the_bill_side_stages(tmp_path: Path) -> None:
    run = write_flag_run(tmp_path / "run", monroe_exempt=False)
    assert read_funnel(run, "s1") == FUNNEL


# --- tornado ---


def test_tornado_bars_sorted_by_width() -> None:
    s = default_set()
    h = feasible_hist({ALACHUA: 2.0, BAKER: 3.0}, with_today=True)
    bars = tornado(h, s, CEILINGS, "permits_authorized", HORIZON, "s1")
    assert [b.assumption_key for b in bars] != []
    assert sorted(b.assumption_key for b in bars) == sorted(stochastic_keys(s))
    widths = [abs(b.high - b.low) for b in bars]
    assert widths == sorted(widths, reverse=True)
    assert widths[0] > 0.0


def test_tornado_moves_one_key_to_its_10th_and_90th_percentile() -> None:
    s = default_set()
    h = feasible_hist({ALACHUA: 2.0}, with_today=False)
    bars = {
        b.assumption_key: b
        for b in tornado(h, s, CEILINGS, "permits_authorized", HORIZON, "s1")
    }
    rate = bars["take_up_rate_missing_middle"]  # the duplex group's rate
    assert rate.low < rate.high
    for key in ("take_up_rate_adu", "take_up_rate_multifamily"):  # no such option
        assert bars[key].low == bars[key].high
    assert bars["interest_rate"].low == bars["interest_rate"].high  # recorded only


def test_top_driver_is_the_widest_bar() -> None:
    bars = [
        TornadoBar(assumption_key="a", low=0.0, high=1.0),
        TornadoBar(assumption_key="b", low=5.0, high=-3.0),
        TornadoBar(assumption_key="c", low=2.0, high=4.0),
    ]
    assert top_driver(bars) == "b"


def test_all_zero_widths_give_no_top_driver() -> None:
    bars = [
        TornadoBar(assumption_key="a", low=3.0, high=3.0),
        TornadoBar(assumption_key="b", low=0.0, high=0.0),
    ]
    assert top_driver(bars) is None
    assert top_driver([]) is None


# --- settings ---


def test_no_estimate_share_is_read_from_the_assumption_set() -> None:
    s = default_set()
    assert no_estimate_share(s) == 0.5
    assert no_estimate_share(edited(s, "no_estimate_county_share", value=1.0)) == 1.0


def test_a_no_estimate_share_outside_zero_to_one_is_refused() -> None:
    with pytest.raises(ValueError, match="no_estimate_county_share"):
        no_estimate_share(edited(default_set(), "no_estimate_county_share", value=0.0))


# --- helpers ---


def write_flag_run(folder: Path, monroe_exempt: bool) -> Path:
    """Write a run folder with the files read_county_flags and read_funnel read: 10
    Alachua parcels (eligible, proxy zoning) and 10 Monroe parcels (synthetic) that the
    critical state concern exemption marks no estimate when monroe_exempt is True."""
    folder.mkdir(parents=True)
    counties = [11, 54]
    run = {
        "counties": counties,
        "county_fips": [COUNTY_FIPS[c] for c in counties],
        "scenarios": [{"id": "s1"}],
        # V09: every synthetic parcel counts as residential (an option base).
        "residential_parcels": {"11": 10, "54": 10},
    }
    (folder / "run.json").write_text(json.dumps(run), encoding="utf-8")
    co_no = [11] * 10 + [54] * 10
    ids = [f"A{i}" for i in range(10)] + [f"M{i}" for i in range(10)]
    status = ["eligible"] * 10 + (
        ["no_estimate"] if monroe_exempt else ["eligible"]
    ) * 10
    reason = [""] * 10 + ([ACSC_REASON] if monroe_exempt else [""]) * 10
    proxy = [True] * 10 + [False] * 10
    k = len(RUN_OPTIONS)
    table = pa.table(
        {
            "co_no": pa.array(co_no * k, pa.int16()),
            "parcel_id": pa.array(ids * k),
            "option": pa.array(np.repeat(np.array(RUN_OPTIONS), 20)),
            "in_scope": pa.array([True] * 20 * k),
            "status_bill": pa.array(status * k).dictionary_encode(),
            "reason": pa.array(reason * k).dictionary_encode(),
            "proxy_flag": pa.array(proxy * k),
        }
    )
    (folder / "s1").mkdir()
    pq.write_table(table, folder / "s1" / "options.parquet")
    funnel = {
        "scenario": "s1",
        "bill": {"all": [f.model_dump() for f in FUNNEL], "by_option": {}},
        "today": {"all": [], "by_option": {}},
    }
    (folder / "s1" / "funnel.json").write_text(json.dumps(funnel), encoding="utf-8")
    return folder
