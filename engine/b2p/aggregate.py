"""This module turns simulated series into county and state results and the tornado.

It takes bill minus today per draw, gives medians with the 80% interval (10th to 90th
percentile of draws) of that outcome and of the bill and today levels behind it,
build-out bands, the funnel's last stage and county flags read
from the deterministic run folder, and moves one assumption at a time for the tornado.
Session 05 made it. Session V09 added the gate fields (coverage tier, backtest pass,
pooled gate, residential parcels, excluded counties and their parcel share).
"""

import json
from collections.abc import Collection, Mapping, Sequence
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Any

import numpy as np
import numpy.typing as npt
import pyarrow as pa  # type: ignore[import-untyped]
import pyarrow.compute as pc  # type: ignore[import-untyped]
import pyarrow.parquet as pq  # type: ignore[import-untyped]

from b2p.assumptions import AssumptionSet, stochastic_keys
from b2p.draws import FRAME_KEYS, DrawFrame, frame_at, percentile_value
from b2p.histograms import TODAY, Histograms
from b2p.manifests import (
    CountyResult,
    FunnelStage,
    Level,
    StateResult,
    TornadoBar,
    YearBand,
)
from b2p.outcome_draws import STATE, OutcomeDraws
from b2p.pipeline import RUN_OPTIONS
from b2p.runnames import METRICS as METRICS
from b2p.runnames import Metric as Metric
from b2p.simulate import Simulated, feasible_units, simulate
from b2p.vocab import CoverageTier

Array = npt.NDArray[Any]
# The 80% simulation interval is the 10th to 90th percentile (product rule, not a
# setting); the tornado moves each key to the same two percentiles (lead ruling 7).
LOW_Q, HIGH_Q = 0.1, 0.9
_PERCENTILES = (100.0 * LOW_Q, 50.0, 100.0 * HIGH_Q)
# The stage appended to the Session 04 funnel: median five-year permits under the bill.
LAST_STAGE = "permits_authorized_median"


@dataclass(frozen=True)
class CountyFlags:
    """What the deterministic run says about one county under one scenario."""

    no_estimate_reason: str | None
    proxy_zoning: bool
    residential_parcels: int = 0


def coverage_tier(f: CountyFlags) -> CoverageTier:
    """Return a county's coverage tier (D-3.18) from what the engine knows today.

    No estimate is "excluded". Otherwise "not_computed": the tier needs the shares z,
    f and p of parcels with local zoning, fees and parking from data.lock and the
    per-jurisdiction baseline rows (D-1.40), which no session computes yet; PROXY
    zoning alone cannot tell tier 2 from tier 3, so no tier is guessed.
    """
    return "excluded" if f.no_estimate_reason is not None else "not_computed"


def _metric(metric: str) -> str:
    if metric not in METRICS:
        raise ValueError(f"metric must be one of {', '.join(METRICS)}: {metric!r}")
    return metric


def _yearly(sim: Simulated, metric: str) -> Array:
    """Return the metric per group, draw and year as cumulative levels.

    Permits and completions are summed from year 1; stock already is a level.
    """
    if metric == "stock":
        return np.asarray(sim.stock, dtype=np.float64)
    values = sim.permits if metric == "permits_authorized" else sim.completions
    return np.cumsum(np.asarray(values, dtype=np.float64), axis=2)


def _labels(
    sim: Simulated, counties: Sequence[str] | None, scenarios: Sequence[str] | None
) -> tuple[list[str], list[str]]:
    if counties is None:
        counties = sorted({g.county_fips for g in sim.groups})
    if scenarios is None:
        scenarios = sorted({g.scenario for g in sim.groups if g.side == "bill"})
    if TODAY in scenarios:
        raise ValueError(f"{TODAY!r} is today's label, not a scenario")
    return list(counties), list(scenarios)


def _sides(
    sim: Simulated, levels: Array, counties: list[str], scenarios: list[str]
) -> dict[tuple[str, str], tuple[Array, Array]]:
    """Return per (county, scenario) the bill levels and today's levels (a missing
    group is 0); levels has shape (groups, draws, ...)."""
    zero = np.zeros(levels.shape[1:])
    where: dict[tuple[str, str, str], int] = {
        (g.county_fips, g.scenario, g.side): i for i, g in enumerate(sim.groups)
    }

    def level(key: tuple[str, str, str]) -> Array:
        i = where.get(key)
        return zero if i is None else levels[i]

    def today(c: str, s: str) -> Array:
        """A scenario's own today (V13 fee basis, benchmark 5), else the shared one."""
        own = (c, s, "today")
        return level(own if own in where else (c, TODAY, "today"))

    return {
        (c, s): (level((c, s, "bill")), today(c, s))
        for s in scenarios
        for c in counties
    }


def _diff(
    sim: Simulated, levels: Array, counties: list[str], scenarios: list[str]
) -> dict[tuple[str, str], Array]:
    """Return per (county, scenario) the bill levels minus today's (a missing group is
    0); levels has shape (groups, draws, ...)."""
    return {k: b - t for k, (b, t) in _sides(sim, levels, counties, scenarios).items()}


def outcome(
    sim: Simulated,
    metric: Metric,
    counties: Sequence[str] | None = None,
    scenarios: Sequence[str] | None = None,
) -> dict[tuple[str, str], Array]:
    """Return per (county, scenario) the outcome per draw, shape (draws,).

    The outcome is bill minus today of the metric over the horizon: the total of
    permits or completions, or the stock level in the last year. Counties and scenarios
    default to those simulated; a missing group counts 0.
    """
    levels = _yearly(sim, _metric(metric))[:, :, -1]
    c, s = _labels(sim, counties, scenarios)
    return _diff(sim, levels, c, s)


def _bands(x: Array) -> Array:
    """Return the 10th, 50th and 90th percentiles over axis 0, shape (3, ...).

    A running maximum over the three removes rounding steps of the interpolation, so
    p10 <= median <= p90 holds exactly.
    """
    q = np.percentile(np.asarray(x, dtype=np.float64), _PERCENTILES, axis=0)
    return np.asarray(np.maximum.accumulate(q, axis=0) + 0.0)


def _floats(q: Array) -> tuple[float, float, float]:
    return float(q[1]), float(q[0]), float(q[2])


def _level(x: Array) -> Level:
    """Return the median and 80% interval of one side's level draws, shape (draws,)."""
    median, p10, p90 = _floats(_bands(x))
    return Level(median=median, p10=p10, p90=p90)


def _scenarios(flags: Mapping[tuple[str, str], CountyFlags]) -> list[str]:
    return sorted({s for _, s in flags})


def _counties(flags: Mapping[tuple[str, str], CountyFlags]) -> list[str]:
    return sorted({c for c, _ in flags})


def _by_group(h: Histograms, values: Array) -> dict[tuple[str, str, str], float]:
    """Return values (one per stratum) summed per (county, scenario or TODAY, side)."""
    out: dict[tuple[str, str, str], float] = {}
    for t, v in zip(h.strata, np.asarray(values).tolist(), strict=True):
        key = (t.county_fips, t.scenario, t.side)
        out[key] = out.get(key, 0.0) + float(v)
    return out


def county_results(
    sim: Simulated,
    h: Histograms,
    flags: Mapping[tuple[str, str], CountyFlags],
    metric: Metric,
) -> list[CountyResult]:
    """Return one result per county and scenario in flags, sorted by scenario, county.

    Numbers are the median, 10th and 90th percentile of the outcome draws, and bill
    and today hold the same three numbers of each side's level at the horizon end (the
    outcome's percentiles are of the per-draw difference, not a difference of these);
    a county with a no-estimate reason gets None for all of them. parcels_affected
    counts the bill
    strata's parcels; newly_feasible is bill minus today parcels feasible at default
    multipliers (1, 1), never below 0.
    """
    counties, scenarios = _counties(flags), _scenarios(flags)
    levels = _yearly(sim, _metric(metric))[:, :, -1]
    sides = _sides(sim, levels, counties, scenarios)
    one = np.ones(1)
    _, parcels = feasible_units(h, one, one)
    feasible = _by_group(h, parcels[:, 0])
    affected = _by_group(h, h.affected)
    out: list[CountyResult] = []
    for s in scenarios:
        for c in counties:
            f = flags[(c, s)]
            median: float | None = None
            p10: float | None = None
            p90: float | None = None
            bill: Level | None = None
            today: Level | None = None
            if f.no_estimate_reason is None:
                b, t = sides[(c, s)]
                median, p10, p90 = _floats(_bands(b - t))
                bill, today = _level(b), _level(t)
            own = (c, s, "today")
            today_key = (
                own if own in feasible or own in affected else (c, TODAY, "today")
            )
            newly = feasible.get((c, s, "bill"), 0.0) - feasible.get(today_key, 0.0)
            out.append(
                CountyResult(
                    scenario=s,
                    county_fips=c,
                    median=median,
                    p10=p10,
                    p90=p90,
                    bill=bill,
                    today=today,
                    parcels_affected=int(round(affected.get((c, s, "bill"), 0.0))),
                    newly_feasible=max(0, int(round(newly))),
                    proxy_zoning=f.proxy_zoning,
                    no_estimate_reason=f.no_estimate_reason,
                    residential_parcels=f.residential_parcels,
                    # No backtest with a pass rule exists yet (b2p.backtest reports
                    # errors only; the six-origin pass rule is V26): not yet tested.
                    backtest_pass=None,
                    coverage_tier=coverage_tier(f),
                )
            )
    return out


def _estimated(
    flags: Mapping[tuple[str, str], CountyFlags], scenario: str
) -> list[str]:
    return [
        c
        for (c, s), f in sorted(flags.items())
        if s == scenario and f.no_estimate_reason is None
    ]


def outcome_draws(
    sim: Simulated,
    flags: Mapping[tuple[str, str], CountyFlags],
    metric: Metric,
    frame_hash: str,
) -> OutcomeDraws:
    """Return the run's per-draw outcomes (V30 WP1, D-3.1, D-3.16) for
    b2p.outcome_draws: per scenario and estimated county, bill minus today and today
    per draw at the horizon end, the state as their per-draw sum over the same
    counties as state_results, and the shared baseline (scenario "today") over the
    counties estimated in every scenario."""
    counties, scenarios = _counties(flags), _scenarios(flags)
    levels = _yearly(sim, _metric(metric))[:, :, -1]
    sides = _sides(sim, levels, counties, scenarios)
    n = levels.shape[1]
    out = OutcomeDraws(frame_hash=frame_hash)
    for s in scenarios:
        bill_sum, today_sum = np.zeros(n), np.zeros(n)
        for c in _estimated(flags, s):
            b, t = sides[(c, s)]
            out.diff[(s, c)] = np.asarray(b - t, dtype=np.float64)
            out.today[(s, c)] = np.asarray(t, dtype=np.float64)
            bill_sum, today_sum = bill_sum + b, today_sum + t
        out.diff[(s, STATE)] = bill_sum - today_sum
        out.today[(s, STATE)] = today_sum
    where = {(g.county_fips, g.scenario, g.side): i for i, g in enumerate(sim.groups)}
    everywhere = [
        c
        for c in counties
        if all(flags[(c, s)].no_estimate_reason is None for s in scenarios)
    ]
    base = np.zeros(n)
    for c in everywhere:
        i = where.get((c, TODAY, "today"))
        level = np.zeros(n) if i is None else np.asarray(levels[i], dtype=np.float64)
        out.today[(TODAY, c)] = level
        base = base + level
    out.today[(TODAY, STATE)] = base
    return out


def _state(parts: dict[tuple[str, str], Array], counties: list[str], s: str) -> Array:
    """Return the sum over counties per draw of one scenario's parts."""
    first = next(iter(parts.values()))
    total = np.zeros(first.shape)
    for c in counties:
        total = total + parts[(c, s)]
    return total


def top_driver(bars: Sequence[TornadoBar]) -> str | None:
    """Return the key of the widest bar (ties to the first in key order), None when
    every width is 0 or there are no bars."""
    if not bars:
        return None
    best = min(bars, key=lambda b: (-abs(b.high - b.low), b.assumption_key))
    return best.assumption_key if abs(best.high - best.low) > 0.0 else None


def state_results(
    sim: Simulated,
    flags: Mapping[tuple[str, str], CountyFlags],
    funnels: Mapping[str, Sequence[FunnelStage]],
    tornadoes: Mapping[str, Sequence[TornadoBar]],
    metric: Metric,
) -> list[StateResult]:
    """Return one state result per scenario in flags.

    State draws are the per-draw sum over counties without a no-estimate reason, then
    percentiles (never a sum of county percentiles); bill and today are the same for
    each side's level at the horizon end, summed per draw over the same counties (0
    when none is estimated). The build-out holds each year's
    cumulative level with its band; the funnel is the scenario's Session 04 bill
    funnel plus LAST_STAGE, the median five-year bill permits, rounded half up.
    """
    _metric(metric)
    counties, scenarios = _counties(flags), _scenarios(flags)
    metric_levels = _yearly(sim, metric)
    yearly = _diff(sim, metric_levels, counties, scenarios)
    ends = _sides(sim, metric_levels[:, :, -1], counties, scenarios)
    permit_levels = _yearly(sim, "permits_authorized")[:, :, -1]
    where: dict[tuple[str, str, str], int] = {
        (g.county_fips, g.scenario, g.side): i for i, g in enumerate(sim.groups)
    }
    n = sim.permits.shape[1]
    out: list[StateResult] = []
    for s in scenarios:
        kept = _estimated(flags, s)
        series = (
            _state(yearly, kept, s) if kept else np.zeros((n, sim.permits.shape[2]))
        )
        bands = _bands(series)  # (3, years)
        median, p10, p90 = _floats(bands[:, -1])
        bill_end, today_end = np.zeros(n), np.zeros(n)
        for c in kept:
            b, t = ends[(c, s)]
            bill_end, today_end = bill_end + b, today_end + t
        bill_permits = np.zeros(n)
        for c in kept:
            i = where.get((c, s, "bill"))
            if i is not None:
                bill_permits = bill_permits + permit_levels[i]
        last = float(np.median(bill_permits)) if n else 0.0
        bars = list(tornadoes.get(s, []))
        left_out = [c for c in counties if flags[(c, s)].no_estimate_reason is not None]
        parcels_all = sum(flags[(c, s)].residential_parcels for c in counties)
        share = (
            sum(flags[(c, s)].residential_parcels for c in left_out) / parcels_all
            if parcels_all
            else None
        )
        out.append(
            StateResult(
                scenario=s,
                median=median,
                p10=p10,
                p90=p90,
                bill=_level(bill_end),
                today=_level(today_end),
                funnel=[
                    *funnels[s],
                    FunnelStage(name=LAST_STAGE, count=int(np.floor(last + 0.5))),
                ],
                buildout=[
                    YearBand(
                        year=y + 1,
                        median=float(bands[1, y]),
                        p10=float(bands[0, y]),
                        p90=float(bands[2, y]),
                    )
                    for y in range(bands.shape[1])
                ],
                tornado=bars,
                top_driver=top_driver(bars),
                # The pooled backtest gate (D-4.8, V26) does not exist yet, so it
                # has not passed; never a pass the engine did not test.
                pooled_gate_passed=False,
                excluded_counties=left_out,
                excluded_parcel_share=share,
            )
        )
    return out


def _stack(frames: Sequence[DrawFrame], keys: list[str]) -> DrawFrame:
    """Return one frame whose draws are the given one-draw frames in order; the rent
    split (V13 D-1.36) is kept when every frame has it with one default cap."""

    def join(name: str) -> Array:
        return np.concatenate([getattr(f, name) for f in frames])

    bases = {f.cap_base for f in frames}
    split = len(bases) == 1 and None not in bases
    split = split and all(f.premium_mult is not None for f in frames)
    fin = all(f.finance() is not None for f in frames)
    return DrawFrame(
        cost_mult=join("cost_mult"),
        rent_mult=join("rent_mult"),
        cap_rate=join("cap_rate"),
        interest_rate=join("interest_rate"),
        take_up=join("take_up"),
        veto=join("veto"),
        keys=keys,
        premium_mult=join("premium_mult") if split else None,
        cap_base=frames[0].cap_base if split else None,
        # V14b: the finance draws, kept when every frame has them.
        margin_k=join("margin_k") if fin else None,
        loan_to_cost=join("loan_to_cost") if fin else None,
        wind_mult=(
            join("wind_mult")
            if fin and all(f.wind_mult is not None for f in frames)
            else None
        ),
    )


def tornado(
    h: Histograms,
    s: AssumptionSet,
    ceilings: dict[str, float],
    metric: Metric,
    horizon: int,
    scenario: str,
    exclude: Collection[str] = (),
    ties: Any = None,
) -> list[TornadoBar]:
    """Return one bar per stochastic key, sorted by width (widest first, then key).

    Each key moves to its 10th (low) and 90th (high) percentile with every other key
    at its median; each end is one deterministic evaluation, and the outcome is the
    state metric over the horizon (counties in exclude left out). All ends run as one
    simulation of 2 x keys draws. A stochastic key the simulation does not read gets a
    zero-width bar at the all-median outcome. ties (b2p.numprint.Ties) collects the
    near ties of these draws too (V04 ARCH-5).
    """
    _metric(metric)
    keys = stochastic_keys(s)
    by_key = {a.key: a for a in s.assumptions}
    moved = [k for k in keys if k in FRAME_KEYS]
    frames = [frame_at(s, {})]
    for key in moved:
        for q in (LOW_Q, HIGH_Q):
            frames.append(frame_at(s, {key: percentile_value(by_key[key], q)}))
    sim = simulate(h, _stack(frames, keys), s, ceilings, horizon, ties)
    counties = sorted({g.county_fips for g in sim.groups} - set(exclude))
    parts = outcome(sim, metric, counties, [scenario])
    state = _state(parts, counties, scenario) if counties else np.zeros(len(frames))
    ends = {key: (2 * i + 1, 2 * i + 2) for i, key in enumerate(moved)}
    bars = [
        TornadoBar(
            assumption_key=key,
            low=float(state[ends[key][0]] if key in ends else state[0]),
            high=float(state[ends[key][1]] if key in ends else state[0]),
        )
        for key in keys
    ]
    return sorted(bars, key=lambda b: (-abs(b.high - b.low), b.assumption_key))


def no_estimate_share(s: AssumptionSet) -> float:
    """Return no_estimate_county_share of the set; raise ValueError when it is missing
    or not above 0 and at most 1."""
    item = next((a for a in s.assumptions if a.key == "no_estimate_county_share"), None)
    if item is None:
        raise ValueError(
            f"assumption set {s.id} {s.version} lacks no_estimate_county_share"
        )
    value = item.value
    if (
        isinstance(value, bool)
        or not isinstance(value, int | float)
        or not 0.0 < float(value) <= 1.0
    ):
        raise ValueError(
            f"no_estimate_county_share must lie above 0 and at most 1: {value!r}"
        )
    return float(value)


def _strings(column: pa.ChunkedArray) -> pa.ChunkedArray:
    return pc.fill_null(pc.cast(column, pa.string()), "")


def read_county_flags(
    run_folder: Path, scenarios: Sequence[str], share: float
) -> dict[tuple[str, str], CountyFlags]:
    """Return the flags of every county of a deterministic run under each scenario.

    A county shows no estimate when at least share of its in-scope parcels have the
    bill status no_estimate; its reason names how many and the most common reason
    text (ties to the first in text order). proxy_zoning is True when any of its
    parcels uses proxy zoning. One row per parcel is read (the first run option),
    counted per county with Arrow group-by, no parcel loop.
    """
    run = json.loads((run_folder / "run.json").read_text(encoding="utf-8"))
    numbers = [int(c) for c in run["counties"]]
    residential = {int(k): int(v) for k, v in run["residential_parcels"].items()}
    fips = dict(zip(numbers, (str(f) for f in run["county_fips"]), strict=True))
    out: dict[tuple[str, str], CountyFlags] = {}
    for scenario in scenarios:
        table = pq.read_table(
            run_folder / scenario / "options.parquet",
            columns=[
                "co_no",
                "option",
                "in_scope",
                "status_bill",
                "reason",
                "proxy_flag",
            ],
        )
        table = table.filter(pc.equal(_strings(table.column("option")), RUN_OPTIONS[0]))
        scope = pc.fill_null(table.column("in_scope"), False)
        none = pc.and_(
            scope, pc.equal(_strings(table.column("status_bill")), "no_estimate")
        )
        rows = pa.table(
            {
                "co_no": pc.cast(table.column("co_no"), pa.int64()),
                "scope": pc.cast(scope, pa.int64()),
                "none": pc.cast(none, pa.int64()),
                "proxy": pc.fill_null(table.column("proxy_flag"), False),
                "reason": _strings(table.column("reason")),
            }
        )
        counts = rows.group_by("co_no").aggregate(
            [("scope", "sum"), ("none", "sum"), ("proxy", "any")]
        )
        per = {
            int(r["co_no"]): (
                int(r["scope_sum"]),
                int(r["none_sum"]),
                bool(r["proxy_any"]),
            )
            for r in counts.to_pylist()
        }
        texts = (
            rows.filter(pc.equal(rows.column("none"), 1))
            .group_by(["co_no", "reason"])
            .aggregate([("none", "sum")])
            .to_pylist()
        )
        common: dict[int, tuple[int, str]] = {}
        for r in texts:
            co, text, count = int(r["co_no"]), str(r["reason"]), int(r["none_sum"])
            have = common.get(co)
            if have is None or (-count, text) < (-have[0], have[1]):
                common[co] = (count, text)
        for co in numbers:
            in_scope, no_est, proxy = per.get(co, (0, 0, False))
            reason = None
            if no_est > 0 and no_est >= share * in_scope:
                reason = (
                    f"{no_est:,} of {in_scope:,} in-scope parcels have no estimate: "
                    f"{common[co][1]}"
                )
            out[(fips[co], scenario)] = CountyFlags(
                no_estimate_reason=reason,
                proxy_zoning=proxy,
                residential_parcels=residential[co],
            )
    return out


def read_funnel(run_folder: Path, scenario: str) -> list[FunnelStage]:
    """Return the Session 04 bill funnel (all options) of one scenario."""
    path = run_folder / scenario / "funnel.json"
    content = json.loads(path.read_text(encoding="utf-8"))
    return [FunnelStage.model_validate(stage) for stage in content["bill"]["all"]]
