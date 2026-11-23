# These tests check the simulation: feasibility per draw read from the break-even
# histograms, permits, completions and stock per county, scenario and side, the demand
# ceiling, the per-parcel profit share and the speed of 1,000 draws. Session 05 made
# them; every histogram, run folder and number here is synthetic or illustrative.
import ast
import dataclasses
import inspect
import time
from pathlib import Path

import numpy as np
import pytest
from b2p import simulate as simulate_module
from b2p.assumptions import AssumptionSet, load_assumptions
from b2p.draws import DrawFrame, draw_frame, lag_months
from b2p.histograms import (
    TODAY,
    Histograms,
    HistogramSettings,
    Stratum,
    bin_edges,
    build,
    from_points,
)
from b2p.numprint import Ties
from b2p.options import cost_group_index
from b2p.pipeline import RUN_OPTIONS, read_parcels
from b2p.proforma import CLIP_FLAGS, ProForma, residual_at
from b2p.simulate import (
    Simulated,
    bin_centers,
    brute_force_feasible,
    feasible_units,
    p_profit,
    simulate,
)
from b2p.store import build_store
from legacy_cost import proforma
from synth_parcels import write_new_layers
from synth_store import CITY_A, CITY_B, write_attributes, write_places, write_polygons
from test_histograms import numbers, write_run
from test_proforma import default_params, fields
from test_proforma import table as design_table

ROOT = Path(__file__).resolve().parents[2]
DEFAULT = ROOT / "assumptions" / "fl-2026q3.yaml"
K = len(RUN_OPTIONS)
ALACHUA = "12001"
HORIZON = 5
# A ceiling far above any synthetic permits, for tests where it must not bind.
NO_CEILING = 1e12


def default_set() -> AssumptionSet:
    return load_assumptions(DEFAULT)


def edited(s: AssumptionSet, key: str, value: object) -> AssumptionSet:
    items = [
        a.model_copy(update={"value": value}) if a.key == key else a
        for a in s.assumptions
    ]
    return s.model_copy(update={"assumptions": items})


def edges() -> np.ndarray:
    hs = HistogramSettings.from_assumptions(default_set())
    return bin_edges(hs.multiplier_min, hs.multiplier_max, hs.bins)


def synthetic(
    strata: list[Stratum],
    stratum: np.ndarray,
    bc: np.ndarray,
    br: np.ndarray,
    units: np.ndarray,
) -> Histograms:
    """Return histograms of these parcels; stratum[i] indexes strata."""
    return from_points(strata, stratum, bc, br, units, edges())


def one_draw(
    cost: float, rent: float, take_up: float | tuple[float, float, float], veto: float
) -> DrawFrame:
    """Return one draw; a single take_up is the rate of all three option groups."""
    rates = take_up if isinstance(take_up, tuple) else (take_up,) * 3
    return DrawFrame(
        cost_mult=np.array([cost]),
        rent_mult=np.array([rent]),
        cap_rate=np.array([0.06]),
        interest_rate=np.array([0.07]),
        take_up=np.array([rates]),
        veto=np.array([veto]),
        keys=[],
    )


def feasible_parcels_at(option: str, count: int, units: float) -> Histograms:
    """Return one bill stratum of count parcels feasible at defaults (a bin center
    well inside the feasible quadrant), units each, for option in Alachua."""
    c = bin_centers(edges())
    strata = [Stratum(ALACHUA, "s1", "bill", option, "vacant")]
    hi, lo = c[c > 2.0][0], c[c < 0.5][-1]
    return synthetic(
        strata,
        np.zeros(count, dtype=np.int64),
        np.full(count, hi),
        np.full(count, lo),
        np.full(count, units),
    )


# --- feasibility rule against the pro forma ---


@pytest.fixture(scope="module")
def data(tmp_path_factory: pytest.TempPathFactory) -> Path:
    folder = tmp_path_factory.mktemp("sample") / "data"
    write_polygons(folder)
    write_attributes(folder)
    write_places(folder, [CITY_A, CITY_B])
    write_new_layers(folder)
    build_store(folder)
    return folder


def varied_proforma(n: int, seed: int) -> ProForma:
    """Return a duplex pro forma over n design-fixture parcels with varied just value
    and rent (illustrative), some feasible at defaults and some not."""
    rng = np.random.default_rng(seed)
    parcels = design_table(
        n,
        just_value=list(rng.uniform(5_000, 900_000, n)),
        rent_2br=list(rng.uniform(600, 6_000, n)),
    )
    units = np.full(n, 2.0)
    return proforma("duplex", units, fields(n), parcels, default_params(), "bill")


def test_brute_force_rule_matches_the_proforma_residual_at_scaled_multipliers() -> None:
    pf = varied_proforma(300, 1)
    rng = np.random.default_rng(2)
    plain = (pf.clip_flag_cost == 0) & (pf.clip_flag_rent == 0) & pf.computed
    rows = np.flatnonzero(plain)
    assert rows.size > 100
    for c, r in np.exp(rng.uniform(-1.5, 1.5, (25, 2))):
        rule = brute_force_feasible(
            pf.breakeven_cost_multiplier[rows],
            pf.breakeven_rent_multiplier[rows],
            float(c),
            float(r),
        )
        gap = np.array([residual_at(c, r, pf, int(i)) for i in rows])
        gap -= pf.threshold[rows]
        clear = np.abs(gap) > 1e-6 * (1.0 + np.abs(pf.value[rows]))
        assert np.array_equal(rule[clear], gap[clear] >= 0.0)


def test_at_default_multipliers_feasibility_matches_session_04(
    tmp_path: Path, data: Path
) -> None:
    parcels = read_parcels(data, [11, 12])
    n = parcels.num_rows
    pf = varied_proforma(n, 3)
    duplex = RUN_OPTIONS.index("duplex")
    bill = numbers(n, 4)
    for key in bill:
        bill[key] = bill[key].copy()
    bill["allowed"][:] = False
    bill["units"][:] = 0
    bill["allowed"][duplex] = True
    bill["units"][duplex] = pf.units
    bill["computed"][duplex] = pf.computed
    bill["residual"][duplex] = pf.residual
    bill["cost"][duplex] = pf.breakeven_cost_multiplier
    bill["rent"][duplex] = pf.breakeven_rent_multiplier
    flags = np.array(CLIP_FLAGS)
    bill["clip_cost"] = bill["clip_cost"].astype(object)
    bill["clip_rent"] = bill["clip_rent"].astype(object)
    bill["clip_cost"][duplex] = flags[pf.clip_flag_cost]
    bill["clip_rent"][duplex] = flags[pf.clip_flag_rent]
    bill["clip_cost"] = bill["clip_cost"].astype(str)
    bill["clip_rent"] = bill["clip_rent"].astype(str)
    bill["feasible"][duplex] = pf.feasible
    run = write_run(tmp_path / "run", data, parcels, numbers(n, 5), {"s1": bill})
    h = build(run, ["s1"], HistogramSettings.from_assumptions(default_set()))
    units, count = feasible_units(h, np.array([1.0]), np.array([1.0]))
    rows = [i for i, s in enumerate(h.strata) if s.side == "bill"]
    want = pf.feasible
    assert 0 < int(want.sum()) < n
    assert int(count[rows, 0].sum()) == int(want.sum())
    assert float(units[rows, 0].sum()) == float(pf.units[want].sum())


# --- simulate ---


def test_zero_feasible_gives_zero_everywhere_not_nan() -> None:
    c = bin_centers(edges())
    strata = [
        Stratum(ALACHUA, TODAY, "today", "adu", "vacant"),
        Stratum(ALACHUA, "s1", "bill", "duplex", "improved"),
    ]
    m = 40
    h = synthetic(
        strata,
        np.arange(m) % 2,
        np.full(m, c[0]),  # far below any drawn cost multiplier
        np.full(m, c[-1]),  # far above any drawn rent multiplier
        np.full(m, 3.0),
    )
    frame = draw_frame(default_set(), 64, 42)
    sim = simulate(h, frame, default_set(), {ALACHUA: NO_CEILING}, HORIZON)
    for name in ("permits", "completions", "stock"):
        values = getattr(sim, name)
        assert values.shape == (2, 64, HORIZON)
        assert np.isfinite(values).all() and not values.any(), name
    assert np.isfinite(sim.feasible_parcels).all() and not sim.feasible_parcels.any()


def test_stock_is_cumulative_completions() -> None:
    h = feasible_parcels_at("small_apartments", 30, 12.0)
    sim = simulate(
        h, draw_frame(default_set(), 128, 7), default_set(), {ALACHUA: NO_CEILING}, 8
    )
    assert sim.completions.any()
    assert np.allclose(sim.stock, np.cumsum(sim.completions, axis=-1), rtol=0, atol=0)


def test_permits_are_feasible_units_times_rate_ramp_and_one_minus_veto() -> None:
    s = default_set()
    h = feasible_parcels_at("duplex", 10, 2.0)
    frame = one_draw(1.0, 1.0, 0.25, 0.2)
    sim = simulate(h, frame, s, {ALACHUA: NO_CEILING}, HORIZON)
    ramp = np.array(next(a.value for a in s.assumptions if a.key == "take_up_ramp"))
    g = sim.index(ALACHUA, "s1", "bill")
    assert np.allclose(sim.permits[g, 0], 20.0 * 0.25 * ramp[:HORIZON] * 0.8)
    assert sim.feasible_parcels[g, 0] == 10
    assert sim.feasible_units[g, 0] == 20.0


def test_completions_follow_each_options_lag() -> None:
    s = default_set()
    frame = one_draw(1.0, 1.0, 0.1, 0.0)
    for option in ("adu", "triplex_fourplex", "transit_multifamily"):
        h = feasible_parcels_at(option, 5, 4.0)
        sim = simulate(h, frame, s, {ALACHUA: NO_CEILING}, 8)
        years = int(lag_months(s, option) // 12)
        g = sim.index(ALACHUA, "s1", "bill")
        assert years >= 1
        assert not sim.completions[g, 0, :years].any(), option
        assert np.allclose(
            sim.completions[g, 0, years:], sim.permits[g, 0, : 8 - years]
        ), option


def test_demand_ceiling_caps_each_county_and_year_when_enabled() -> None:
    s = default_set()
    h = feasible_parcels_at("small_apartments", 100, 20.0)
    frame = one_draw(1.0, 1.0, 0.5, 0.0)
    capped = simulate(h, frame, s, {ALACHUA: 7.0}, HORIZON)
    g = capped.index(ALACHUA, "s1", "bill")
    assert np.allclose(capped.permits[g, 0], 7.0)
    assert capped.permits[g].sum() <= 7.0 * HORIZON + 1e-9
    off = simulate(h, frame, edited(s, "demand_ceiling_enabled", False), {}, HORIZON)
    assert off.permits[g, 0, -1] == pytest.approx(2000.0 * 0.5)


def test_a_county_without_a_ceiling_is_refused_when_the_ceiling_is_enabled() -> None:
    h = feasible_parcels_at("adu", 3, 1.0)
    with pytest.raises(ValueError, match=ALACHUA):
        simulate(h, one_draw(1.0, 1.0, 0.1, 0.0), default_set(), {}, HORIZON)


def test_today_and_each_scenario_are_separate_groups() -> None:
    c = bin_centers(edges())
    strata = [
        Stratum(ALACHUA, TODAY, "today", "adu", "vacant"),
        Stratum(ALACHUA, "s1", "bill", "adu", "vacant"),
        Stratum(ALACHUA, "s1", "bill", "duplex", "improved"),
    ]
    hi, lo = c[c > 2.0][0], c[c < 0.5][-1]
    h = synthetic(
        strata,
        np.array([0, 1, 1, 2]),
        np.full(4, hi),
        np.full(4, lo),
        np.array([1.0, 1.0, 1.0, 2.0]),
    )
    sim = simulate(
        h, one_draw(1.0, 1.0, 1.0, 0.0), default_set(), {ALACHUA: NO_CEILING}, 1
    )
    assert [tuple(gr) for gr in sim.groups] == [
        (ALACHUA, "s1", "bill"),
        (ALACHUA, TODAY, "today"),
    ]
    assert sim.feasible_units[sim.index(ALACHUA, "s1", "bill"), 0] == 4.0
    assert sim.feasible_units[sim.index(ALACHUA, TODAY, "today"), 0] == 1.0


# --- Session 06: one take-up rate per option group ---

# Distinct synthetic rates of the adu, missing middle and multifamily groups.
RATES = (0.1, 0.02, 0.005)


def every_option(units: dict[str, float], count: int = 10) -> Histograms:
    """Return one bill stratum per option in units, count parcels each feasible at
    defaults, units each as given (illustrative)."""
    c = bin_centers(edges())
    hi, lo = c[c > 2.0][0], c[c < 0.5][-1]
    options = sorted(units)
    strata = [Stratum(ALACHUA, "s1", "bill", o, "vacant") for o in options]  # type: ignore[arg-type]
    order = sorted(range(len(strata)), key=strata.__getitem__)
    remap = np.argsort(order)
    stratum = np.repeat(np.arange(len(options)), count)
    return synthetic(
        [strata[i] for i in order],
        remap[stratum],
        np.full(stratum.size, hi),
        np.full(stratum.size, lo),
        np.repeat([units[o] for o in options], count),
    )


def ramp_of(s: AssumptionSet) -> np.ndarray:
    return np.array(next(a.value for a in s.assumptions if a.key == "take_up_ramp"))


def test_each_option_uses_its_group_rate() -> None:
    s = default_set()
    units = {
        "adu": 1.0,
        "duplex": 2.0,
        "triplex_fourplex": 4.0,
        "small_apartments": 10.0,
        "transit_multifamily": 20.0,
    }
    h = every_option(units)
    sim = simulate(h, one_draw(1.0, 1.0, RATES, 0.25), s, {ALACHUA: NO_CEILING}, 5)
    g = sim.index(ALACHUA, "s1", "bill")
    # Hand values: 10 parcels per option; adu 10 x 0.1, missing middle (20 + 40) x
    # 0.02, multifamily (100 + 200) x 0.005, all x (1 - 0.25) x ramp.
    plateau = (10.0 * 0.1 + 60.0 * 0.02 + 300.0 * 0.005) * 0.75
    assert plateau == pytest.approx(2.775)
    assert np.allclose(sim.permits[g, 0], plateau * ramp_of(s)[:5])
    assert sim.feasible_units[g, 0] == 370.0
    alone = simulate(
        h, one_draw(1.0, 1.0, (0.1, 0.0, 0.0), 0.0), s, {ALACHUA: NO_CEILING}, 5
    )
    assert np.allclose(alone.permits[g, 0], 1.0 * ramp_of(s)[:5])


def test_ceiling_caps_the_sum_over_option_groups() -> None:
    s = default_set()
    h = every_option({"adu": 1.0, "duplex": 2.0, "small_apartments": 10.0})
    frame = one_draw(1.0, 1.0, RATES, 0.0)
    # Plateau 10 x 0.1 + 20 x 0.02 + 100 x 0.005 = 1.9 units per year; each group
    # alone is below 1.5, the sum is above it.
    sim = simulate(h, frame, s, {ALACHUA: 1.5}, 5)
    g = sim.index(ALACHUA, "s1", "bill")
    want = np.minimum(1.9 * ramp_of(s)[:5], 1.5)
    assert np.allclose(sim.permits[g, 0], want)
    assert sim.permits[g, 0, -1] == pytest.approx(1.5)


def test_lag_split_follows_rate_weighted_share() -> None:
    s = default_set()
    h = every_option({"adu": 1.0, "small_apartments": 10.0})
    sim = simulate(
        h, one_draw(1.0, 1.0, (0.3, 0.0, 0.01), 0.0), s, {ALACHUA: NO_CEILING}, 8
    )
    g = sim.index(ALACHUA, "s1", "bill")
    # Effective units: adu 10 x 0.3 = 3, multifamily 100 x 0.01 = 1, so the adu share
    # of permits is 3 / 4 (its feasible unit share would be 10 / 110).
    permits = sim.permits[g, 0]
    a, m = int(lag_months(s, "adu") // 12), int(lag_months(s, "small_apartments") // 12)
    want = np.zeros(8)
    want[a:] += 0.75 * permits[: 8 - a]
    want[m:] += 0.25 * permits[: 8 - m]
    assert np.allclose(sim.completions[g, 0], want)


# --- p_profit and structure ---


def test_p_profit_is_share_of_draws_feasible() -> None:
    rng = np.random.default_rng(11)
    bc = np.exp(rng.normal(0.0, 0.3, 200))
    br = np.exp(rng.normal(0.0, 0.01, 200)) / bc
    frame = draw_frame(default_set(), 256, 3)
    # V13: each row is read at its option's hard-cost group (here all duplex).
    got = p_profit(bc, br, frame, ["duplex"] * bc.size)
    g = cost_group_index("duplex")
    want = np.mean(
        [
            brute_force_feasible(bc, br, float(c[g]), float(r))
            for c, r in zip(frame.cost_mult, frame.rent_mult, strict=True)
        ],
        axis=0,
    )
    assert np.array_equal(got, want)
    assert 0.0 < got.mean() < 1.0


def test_p_profit_of_a_parcel_without_multipliers_is_nan() -> None:
    got = p_profit(
        np.array([np.nan, 2.0]),
        np.array([0.5, np.nan]),
        draw_frame(default_set(), 4, 0),
        ["adu", "small_apartments"],
    )
    assert np.isnan(got).all()


def test_no_parcel_level_array_enters_the_draw_loop() -> None:
    params = inspect.signature(simulate).parameters
    assert [p.annotation for p in params.values()] == [
        Histograms,
        DrawFrame,
        AssumptionSet,
        dict[str, float],
        int,
        Ties | None,  # V04: the near-tie collector, never parcel data
    ]
    assert inspect.signature(simulate).return_annotation is Simulated
    tree = ast.parse(Path(simulate_module.__file__).read_text(encoding="utf-8"))
    imported = {
        alias.name
        for node in ast.walk(tree)
        if isinstance(node, ast.Import | ast.ImportFrom)
        for alias in node.names
    } | {
        node.module
        for node in ast.walk(tree)
        if isinstance(node, ast.ImportFrom) and node.module
    }
    for parcel_level in ("pyarrow", "duckdb", "b2p.pipeline", "read_parcels", "build"):
        assert parcel_level not in imported, parcel_level


def test_parcels_sharing_one_break_even_point_are_counted_exactly() -> None:
    # 6,796 parcels at one break-even point (the count the final review found sharing
    # one point on the Alachua sample), plus scattered parcels; draws whose break-even
    # line passes exactly through that point, so rounding alone decides.
    rng = np.random.default_rng(23)
    point_c, point_r, heavy = 1.37, 0.83, 6_796
    scattered = 500
    bc = np.concatenate(
        [np.full(heavy, point_c), np.exp(rng.uniform(-2, 2, scattered))]
    )
    br = np.concatenate(
        [np.full(heavy, point_r), np.exp(rng.uniform(-2, 2, scattered))]
    )
    units = np.concatenate([np.full(heavy, 2.0), rng.integers(1, 9, scattered) * 1.0])
    stratum = np.zeros(bc.size, dtype=np.int64)
    h = synthetic(
        [Stratum(ALACHUA, "s1", "bill", "duplex", "improved")], stratum, bc, br, units
    )
    c = np.exp(rng.uniform(-0.6, 0.6, 400))
    on_line = ((point_c - c) * point_r + (c - 1.0)) / (point_c - 1.0)
    r = np.concatenate(
        [on_line, np.nextafter(on_line, 0.0), np.exp(rng.normal(0, 0.3, 400))]
    )
    c = np.concatenate([c, c, c])
    got_units, got_parcels = feasible_units(h, c, r)
    for d in range(c.size):
        ok = brute_force_feasible(bc, br, float(c[d]), float(r[d]))
        assert got_parcels[0, d] == int(ok.sum()), d
        assert got_units[0, d] == float(units[ok].sum()), d
    at_point = got_parcels[0] - np.array(
        [
            brute_force_feasible(bc[heavy:], br[heavy:], float(x), float(y)).sum()
            for x, y in zip(c, r, strict=True)
        ]
    )
    assert set(np.unique(at_point)) <= {0, heavy}
    assert len(set(np.unique(at_point))) == 2  # the draws do cross the shared point


# --- speed ---

ALACHUA_PARCELS = 107_934  # Alachua sample parcel count (Session 04)
SCENARIOS = ("s1", "s2", "s3", "s4", "s5")


def alachua_sized() -> Histograms:
    """Return synthetic histograms with the Alachua parcel count on each of today and
    five scenarios, over every option and use class (90 strata)."""
    rng = np.random.default_rng(5)
    labels = [(TODAY, "today")] + [(name, "bill") for name in SCENARIOS]
    uses = ("vacant", "improved", "unknown")
    strata = sorted(
        Stratum(ALACHUA, sc, side, o, u)
        for sc, side in labels
        for o in RUN_OPTIONS
        for u in uses
    )
    index = {(st.scenario, st.option, st.use_class): i for i, st in enumerate(strata)}
    c = bin_centers(edges())
    parts = []
    for sc, _ in labels:
        lookup = np.array([[index[(sc, o, u)] for u in uses] for o in RUN_OPTIONS])
        o = rng.integers(0, K, ALACHUA_PARCELS)
        u = rng.integers(0, len(uses), ALACHUA_PARCELS)
        parts.append(lookup[o, u])
    stratum = np.concatenate(parts)
    m = stratum.size
    return synthetic(
        strata,
        stratum,
        c[rng.integers(0, len(c), m)],
        c[rng.integers(0, len(c), m)],
        rng.integers(1, 5, m).astype(np.float64),
    )


# Lead (2026-11-22, V30 and V27 saw 2.085 s and 2.290 s against a 2.0 s cap at load 41
# to 42, 0.6 s quiet): a fixed wall-clock cap failed when other programs loaded the
# Mac, yet sat 3 x above the quiet time, so a real 2 x slowdown (1.3 s) passed it. The
# gate is now the run's wall time over a fixed numpy reference timed in the same rounds
# (both slow down together under load). simulate runs in one thread; the ratio is wall
# time, so a slowdown from waiting (I/O, sleep, locks) still counts.
# estimate (measured 2026-11-22, best of 6 interleaved rounds): ratio 1.87 quiet, 1.91
# to 2.10 under 8 CPU hogs; a 2 x slowdown gives about 3.8. 2.8 sits between.
SIM_REF_RATIO = 2.8
SIM_CEILING_S = 4.0  # loose: only a gross slowdown passes 4 s even under load


def _reference() -> None:
    """A fixed numpy workload (draws, sort, cumsum, search) about half the run."""
    rng = np.random.default_rng(0)
    a = rng.random(3_000_000)
    c = np.cumsum(np.sort(a))
    np.searchsorted(c, a[:500_000])


def _sim_vs_reference(run, rounds: int = 3, more: int = 5) -> tuple[float, float]:  # type: ignore[no-untyped-def]
    """Best wall time of run and of the reference over interleaved rounds; a failing
    ratio earns up to `more` extra rounds (load only ever adds time)."""
    _reference()
    best_run = best_ref = np.inf
    for i in range(rounds + more):
        start = time.perf_counter()
        run()
        best_run = min(best_run, time.perf_counter() - start)
        start = time.perf_counter()
        _reference()
        best_ref = min(best_ref, time.perf_counter() - start)
        if i + 1 >= rounds and best_run / best_ref < SIM_REF_RATIO:
            break
    return best_run, best_ref


def test_one_thousand_draws_on_the_sample_keep_their_speed() -> None:
    h = alachua_sized()
    s = default_set()
    out = {}

    def run() -> None:
        frame = draw_frame(s, 1000, 42)
        out["sim"] = simulate(h, frame, s, {ALACHUA: NO_CEILING}, HORIZON)

    best, ref = _sim_vs_reference(run)
    sim = out["sim"]
    assert sim.permits.shape == (len(SCENARIOS) + 1, 1000, HORIZON)
    assert sim.feasible_parcels.any()
    assert best / ref < SIM_REF_RATIO, (
        f"1,000 draws {best:.3f} s, reference {ref:.3f} s"
    )
    assert best < SIM_CEILING_S, f"1,000 draws took {best:.3f} s"
    print(f"1,000 draws on {ALACHUA_PARCELS} parcels x 6 sides: {best:.3f} s "
          f"({best / ref:.2f} x the reference)")  # fmt: skip


def test_the_speed_gate_fails_on_a_two_times_slower_run() -> None:
    """Lead (2026-11-22): the load-robust gate must still catch a real 2 x slowdown;
    the slow path here runs the 1,000 draws twice per round."""
    h = alachua_sized()
    s = default_set()

    def slow() -> None:
        for _ in range(2):
            simulate(h, draw_frame(s, 1000, 42), s, {ALACHUA: NO_CEILING}, HORIZON)

    best, ref = _sim_vs_reference(slow)
    assert best / ref >= SIM_REF_RATIO, (best, ref)


def broken(**changes: object) -> Histograms:
    """Return a one-stratum synthetic histogram with fields replaced."""
    h = feasible_parcels_at("duplex", 3, 2.0)
    return dataclasses.replace(h, **changes)  # type: ignore[arg-type]


ONE = np.array([1.0])


@pytest.mark.parametrize(
    ("call", "match"),
    [
        (lambda: feasible_units(broken(), np.ones(2), ONE), "one value per draw"),
        (lambda: feasible_units(broken(), np.array([np.nan]), ONE), "finite"),
        (
            lambda: feasible_units(broken(atom_cost=np.ones(2)), ONE, ONE),
            "one value per atom",
        ),
        (
            lambda: feasible_units(broken(atom_stratum=np.array([5])), ONE, ONE),
            "within the 1 strata",
        ),
        (
            lambda: feasible_units(broken(atom_cost=np.array([np.inf])), ONE, ONE),
            "finite break-even",
        ),
        (
            lambda: simulate(
                feasible_parcels_at("adu", 1, 1.0),
                one_draw(1.0, 1.0, 0.1, 0.0),
                default_set(),
                {ALACHUA: NO_CEILING},
                0,
            ),
            "horizon",
        ),
        (
            lambda: simulate(
                feasible_parcels_at("keep", 1, 1.0),
                one_draw(1.0, 1.0, 0.1, 0.0),
                default_set(),
                {ALACHUA: NO_CEILING},
                1,
            ),
            "no completion lag",
        ),
        (
            lambda: simulate(
                feasible_parcels_at("adu", 1, 1.0),
                one_draw(1.0, 1.0, 0.1, 0.0),
                edited(default_set(), "take_up_ramp", "fast"),
                {ALACHUA: NO_CEILING},
                1,
            ),
            "take_up_ramp",
        ),
        (
            lambda: simulate(
                feasible_parcels_at("adu", 1, 1.0),
                one_draw(1.0, 1.0, 0.1, 0.0),
                edited(default_set(), "demand_ceiling_enabled", "yes"),
                {ALACHUA: NO_CEILING},
                1,
            ),
            "demand_ceiling_enabled",
        ),
        (
            lambda: p_profit(np.ones(2), np.ones(3), draw_frame(default_set(), 2, 0)),
            "differ in shape",
        ),
        (
            lambda: Simulated([], *[np.zeros(0)] * 5).index("1", "2", "bill"),
            "no simulated",
        ),
    ],
)
def test_simulation_refuses_bad_input_by_name(call: object, match: str) -> None:
    with pytest.raises(ValueError, match=match):
        call()  # type: ignore[operator]


def test_a_histogram_without_atoms_has_nothing_feasible() -> None:
    empty = np.zeros(0)
    h = broken(
        atom_stratum=empty.astype(np.int64),
        atom_cost=empty,
        atom_rent=empty,
        atom_units=empty,
        atom_parcels=empty.astype(np.int64),
    )
    units, parcels = feasible_units(h, np.ones(4), np.ones(4))
    assert units.shape == (1, 4) and not units.any() and not parcels.any()
