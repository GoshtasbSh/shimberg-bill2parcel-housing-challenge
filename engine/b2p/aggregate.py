"""This module turns simulated series into county and state results and the tornado.

It takes bill minus today per draw, gives medians with the 80% interval (10th to 90th
percentile of draws) of that outcome and of the bill and today levels behind it,
build-out bands, the funnel's last stage and county flags read
from the deterministic run folder, and moves one assumption at a time for the tornado.
Session 05 made it. Session V09 added the gate fields (coverage tier, backtest pass,
pooled gate, residential parcels, excluded counties and their parcel share). Session
V21 added the demand-limited fields of the 2.x headline rows (team lead decision
2026-11-22): the ceiling binding share, the flag at an estimate threshold and the
uncapped supply potential.
"""

import json
from collections.abc import Collection, Mapping, Sequence
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Any, Final, Literal

import numpy as np
import numpy.typing as npt
import pyarrow as pa  # type: ignore[import-untyped]
import pyarrow.compute as pc  # type: ignore[import-untyped]
import pyarrow.parquet as pq  # type: ignore[import-untyped]

from b2p.assumptions import AssumptionSet, stochastic_keys
from b2p.draws import FRAME_KEYS, DrawFrame, frame_at, percentile_value
from b2p.histograms import TODAY, Histograms
from b2p.manifests import (
    AduResult,
    BetaSweepRow,
    CeilingNote,
    CountyResult,
    CoverageShares,
    FunnelStage,
    Level,
    NewPlatResult,
    SeResult,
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
class Shares:
    """A county's D-3.18 coverage shares of residential parcels: z zoning dimensions,
    f impact fees and p parking minimums from the jurisdiction's own code."""

    z: float
    f: float
    p: float

    def __post_init__(self) -> None:
        for name in ("z", "f", "p"):
            v = getattr(self, name)
            if not (isinstance(v, int | float) and 0.0 <= v <= 1.0):
                raise ValueError(f"coverage share {name} must lie in [0, 1]: {v!r}")


@dataclass(frozen=True)
class CountyFlags:
    """What the deterministic run says about one county under one scenario."""

    no_estimate_reason: str | None
    proxy_zoning: bool
    residential_parcels: int = 0
    # V26-sobol (worklist row 2, D-3.18): None on a run written before the shares.
    shares: Shares | None = None


# protocol.yaml thresholds.coverage_tier_cuts (D-3.18, TL13, `estimate`): (high, low).
COVERAGE_CUTS_KEY = "coverage_tier_cuts"


def coverage_cuts(path: Path | None = None) -> tuple[float, float]:
    """Return the registered tier cuts (high, low) from protocol.yaml; refuse a file
    without them (a tier is never computed on cuts the protocol does not hold)."""
    from b2p.figure import PROTOCOL
    from b2p.rules import read_yaml

    thresholds = read_yaml(path or PROTOCOL).get("thresholds")
    rule = thresholds.get(COVERAGE_CUTS_KEY) if isinstance(thresholds, dict) else None
    value = rule.get("value") if isinstance(rule, dict) else None
    if not (isinstance(value, list) and len(value) == 2):
        raise ValueError(f"protocol.yaml has no thresholds.{COVERAGE_CUTS_KEY} pair")
    high, low = float(value[0]), float(value[1])
    if not 0.0 <= low <= high <= 1.0:
        raise ValueError(f"coverage tier cuts must be 0 <= low <= high <= 1: {value}")
    return high, low


def shares_of(counts: Mapping[str, int]) -> Shares | None:
    """Return the shares of one county's coverage counts (run.json coverage_counts),
    None when the county has no residential parcel (no share to show)."""
    n = int(counts["residential"])
    if n <= 0:
        return None
    return Shares(z=counts["z"] / n, f=counts["f"] / n, p=counts["p"] / n)


def tier_of(s: Shares, cuts: tuple[float, float]) -> CoverageTier:
    """D-3.18 Florida ladder: tier 1 when z, f and p are all at least the high cut;
    tier 2 when not tier 1 and z is at least the low cut or f at least the high cut;
    tier 3 otherwise."""
    high, low = cuts
    if s.z >= high and s.f >= high and s.p >= high:
        return "tier_1"
    if s.z >= low or s.f >= high:
        return "tier_2"
    return "tier_3"


def coverage_tier(
    f: CountyFlags, cuts: tuple[float, float] | None = None
) -> CoverageTier:
    """Return a county's coverage tier (D-3.18): "excluded" with no estimate, else the
    ladder on its shares (tier_of) with the protocol's cuts; "not_computed" only
    when the run holds no shares (written before V26-sobol, or no residential
    parcel), so no tier is guessed."""
    if f.no_estimate_reason is not None:
        return "excluded"
    if f.shares is None:
        return "not_computed"
    return tier_of(f.shares, coverage_cuts() if cuts is None else cuts)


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


def _snap(values: Array, today: Array) -> Array:
    """values with every entry within rqmc.sign_tol of the largest |today| set to
    exactly 0.0 (lead: rounding noise is not a number; one rule for the state and
    county results, se.json and the beta sweep, so every reader shows the same 0)."""
    from b2p import rqmc

    t = np.asarray(today, dtype=np.float64)
    tol = rqmc.sign_tol(float(np.abs(t).max()) if t.size else 0.0)
    v = np.asarray(values, dtype=np.float64)
    return np.where(np.abs(v) <= tol, 0.0, v)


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


# Team lead decision 2026-11-22: the share of draws at or above which a 2.x headline
# is demand-limited. No published source sets it; the key joins the assumption set
# at the V21 merge to main, until then this planted value is read, labelled.
DEMAND_LIMITED_KEY = "demand_limited_binding_share"
DEMAND_LIMITED_DEFAULT = 0.5
DEMAND_LIMITED_PLANTED = (
    "demand_limited_binding_share 0.5 (design choice, no published source; team lead "
    "decision 2026-11-22): estimate, not registered (joins the assumption set at the "
    "V21 merge to main)"
)
# The fields demand_fields fills (manifests.DemandFields); a 1.x row leaves them out.
DEMAND_FIELDS: Final = (
    "ceiling_binds_share",
    "demand_limited",
    "demand_limited_label",
    "uncapped_today",
    "uncapped_bill",
    "uncapped_delta",
)


def demand_limited_share(s: AssumptionSet) -> tuple[float, str | None]:
    """Return demand_limited_binding_share of the set and None, or the planted 0.5
    and its label when the set has no such key; a value outside (0, 1] raises."""
    item = next((a for a in s.assumptions if a.key == DEMAND_LIMITED_KEY), None)
    if item is None:
        return DEMAND_LIMITED_DEFAULT, DEMAND_LIMITED_PLANTED
    value = float(item.value)  # type: ignore[arg-type]
    if not 0.0 < value <= 1.0:
        raise ValueError(
            f"{DEMAND_LIMITED_KEY} must lie above 0 and at most 1: {value}"
        )
    return value, None


def demand_label(share: float) -> str:
    """The fixed label of a demand-limited row, its binding share formatted."""
    return (
        "demand-limited: the demand ceiling (the higher of the BEBR household "
        "projection and the permits of the last five years) binds in "
        f"{share:.1%} of draws; "
        "the headline is the ceiling minus today, not the parcels' supply"
    )


def demand_fields(
    sim: Simulated, counties: Sequence[str], scenario: str, threshold: float
) -> dict[str, Any]:
    """Return the DemandFields of one scenario over counties (team lead decision
    2026-11-22), empty off the 2.x path (no uncapped units).

    ceiling_binds_share is the share of draws in which the ceiling caps today or
    the bill (D-3.5; V20-check, lead item 3): a draw counts when the ceiling binds on
    the bill group (county, scenario, bill) or on the scenario's today group (its
    own, else the shared one) of any of the counties (Simulated.cap_binds, the flags
    new_plat_results reads); one county gives that county's share. demand_limited is
    share >= threshold. uncapped_bill and uncapped_today are the median and 80%
    interval of each side's five-year units before the ceiling (new plats included)
    summed per draw over the counties, uncapped_delta those of bill minus today
    paired by draw, noise snapped to 0 as every other band."""
    if sim.uncapped is None or sim.cap_binds is None:
        return {}
    binds = np.asarray(sim.cap_binds, dtype=bool)
    n = binds.shape[1]
    where = {(g.county_fips, g.scenario, g.side): i for i, g in enumerate(sim.groups)}
    sides = _sides(sim, np.asarray(sim.uncapped, dtype=np.float64), list(counties),
                   [scenario])  # fmt: skip
    hit = np.zeros(n, dtype=bool)
    bill, today = np.zeros(n), np.zeros(n)
    for c in counties:
        own = (c, scenario, "today")  # the scenario's own today, else the shared
        today_key = own if own in where else (c, TODAY, "today")
        for key in ((c, scenario, "bill"), today_key):
            i = where.get(key)
            if i is not None:
                hit |= binds[i]
        b, t = sides[(c, scenario)]
        bill, today = bill + b, today + t
    share = float(hit.mean()) if n else 0.0
    limited = share >= threshold
    median, p10, p90 = _floats(_snap(_bands(bill - today), today))
    return {
        "ceiling_binds_share": share,
        "demand_limited": limited,
        "demand_limited_label": demand_label(share) if limited else None,
        "uncapped_today": _level(today),
        "uncapped_bill": _level(bill),
        "uncapped_delta": Level(median=median, p10=p10, p90=p90),
    }


# D-1.41: every ADU Figure carries this units basis and label (AduResult types them).
ADU_UNITS_BASIS: Final = "ADUs built (most are not counted in Census permits)"
ADU_LABEL: Final = "ADU response: estimate, not backtested"


def adu_results(
    sim: Simulated,
    scenarios: Sequence[str],
    *,
    refused: str | None,
    flags: Mapping[tuple[str, str], CountyFlags] | None = None,
) -> list[AduResult]:
    """Return one ADU row per county and scenario, sorted by scenario, county (V21
    WP2, D-1.41): the median and 80% interval of the per-draw bill minus today
    five-year ADUs and each side's level. refused (for example adu_rate NOT FOUND)
    or a county's no-estimate reason leaves the numbers None with that reason."""
    if sim.adu is None:
        raise ValueError("the simulation has no ADU series (the 2.x path makes one)")
    counties = sorted({g.county_fips for g in sim.groups})
    order = sorted(scenarios)
    sides = _sides(sim, np.asarray(sim.adu, dtype=np.float64), counties, order)
    out: list[AduResult] = []
    for s in order:
        for c in counties:
            f = None if flags is None else flags.get((c, s))
            reason = refused or (None if f is None else f.no_estimate_reason)
            median = p10 = p90 = None
            bill = today = None
            if reason is None:
                b, t = sides[(c, s)]
                median, p10, p90 = _floats(_snap(_bands(b - t), t))
                bill, today = _level(b), _level(t)
            out.append(
                AduResult(
                    scenario=s,
                    county_fips=c,
                    median=median,
                    p10=p10,
                    p90=p90,
                    bill=bill,
                    today=today,
                    units_basis=ADU_UNITS_BASIS,
                    label=ADU_LABEL,
                    no_estimate_reason=reason,
                )  # fmt: skip
            )
    return out


# V21 3b: the note beside every beta sweep row (b2p.protocol.BETA_NOTE's words).
BETA_SWEEP_NOTE: Final = (
    "beta not identified by the study elasticity; sensitivity shown"
)


def beta_sweep_results(
    sweeps: Sequence[tuple[float, Simulated]],
    scenarios: Sequence[str],
    *,
    label: str,
    refused: Mapping[str, str] | None = None,
    demand_threshold: float = DEMAND_LIMITED_DEFAULT,
) -> list[BetaSweepRow]:
    """Return the bill minus today five-year permits band (median, p10, p90) per
    sweep beta, scenario and county, then the state (the per-draw sum over the
    counties not refused), in beta order (V21 3b). Each estimated row carries the
    demand fields of its county or the state at that beta (demand_fields)."""
    out: list[BetaSweepRow] = []
    for b, sim in sweeps:
        counties = sorted({g.county_fips for g in sim.groups})
        levels = _yearly(sim, "permits_authorized")[:, :, -1]
        n = levels.shape[1]
        for s in sorted(scenarios):
            sides = _sides(sim, levels, counties, [s])
            total = np.zeros(n)
            today_all = np.zeros(n)
            kept: list[str] = []
            for c in counties:
                reason = None if refused is None else refused.get(c)
                if reason is not None:
                    out.append(BetaSweepRow(
                        scenario=s, level="county", county_fips=c, beta=b,
                        median=None, p10=None, p90=None, note=BETA_SWEEP_NOTE,
                        label=label, no_estimate_reason=reason,
                    ))  # fmt: skip
                    continue
                bill, today = sides[(c, s)]
                total += bill - today
                today_all += today
                kept.append(c)
                row = _sweep_row(s, "county", c, b, bill - today, label, today)
                out.append(_with(row, demand_fields(sim, [c], s, demand_threshold)))
            row = _sweep_row(s, "state", None, b, total, label, today_all)
            out.append(_with(row, demand_fields(sim, kept, s, demand_threshold)))
    return out


def _with[R: (BetaSweepRow, SeResult, StateResult)](
    row: R, fields: dict[str, Any]
) -> R:
    """row with the demand fields set (validated again), row itself when empty."""
    if not fields:
        return row
    return type(row).model_validate({**dict(row), **fields})


def _sweep_row(
    s: str, level: Literal["county", "state"], c: str | None, b: float, d: Array,
    label: str, today: Array,
) -> BetaSweepRow:  # fmt: skip
    # the state and county results' bands, noise snapped to 0 the same way
    median, p10, p90 = _floats(_snap(_bands(d), today))
    return BetaSweepRow(
        scenario=s, level=level, county_fips=c, beta=b, median=median, p10=p10,
        p90=p90, note=BETA_SWEEP_NOTE, label=label, no_estimate_reason=None,
    )  # fmt: skip


def se_results(
    sim: Simulated,
    scenarios: Sequence[str],
    *,
    meaningful: tuple[float, float] | None,
    refused: Mapping[str, str] | None = None,
    notes: Sequence[str] = (),
    demand_threshold: float = DEMAND_LIMITED_DEFAULT,
) -> list[SeResult]:
    """Return the RQMC standard errors (V21 WP2, D-4.7, FI-26) of the bill minus
    today five-year permits per county and scenario, then the state per scenario
    (the sum over the counties not refused), sorted by scenario. meaningful is
    (share of today's total, minimum homes) of D-3.16 from the registered protocol;
    None leaves p_meaningful out. Each state row carries the state's demand fields
    (demand_fields over the same counties); county rows leave them None."""
    from b2p import rqmc

    if sim.replicate is None:
        raise ValueError("the simulation has no RQMC replicate index (2.x path)")
    counties = sorted({g.county_fips for g in sim.groups})
    levels = _yearly(sim, "permits_authorized")[:, :, -1]
    out: list[SeResult] = []
    n = levels.shape[1]
    for s in sorted(scenarios):
        sides = _sides(sim, levels, counties, [s])
        b_all = np.zeros(n)
        t_all = np.zeros(n)
        kept: list[str] = []
        for c in counties:
            reason = None if refused is None else refused.get(c)
            if reason is not None:
                out.append(_se_row(s, c, n, reason))
                continue
            kept.append(c)
            b, t = sides[(c, s)]
            b_all += b
            t_all += t
            out.append(
                _se_of(
                    rqmc,
                    s,
                    "county",
                    c,
                    b - t,
                    t,
                    sim.replicate,
                    meaningful,
                    meaningful[1] if meaningful else None,
                )  # fmt: skip
            )
        state = _se_of(
            rqmc, s, "state", None, b_all - t_all, t_all, sim.replicate,
            meaningful, None,
        )  # fmt: skip
        out.append(_with(state, demand_fields(sim, kept, s, demand_threshold)))
    if notes:  # V21 (lead): the fit notes beside the SEs; the state row has all
        out = [
            r.model_copy(update={"fit_notes": [
                x for x in notes
                if r.county_fips is None or x.startswith(f"{r.county_fips} ")
            ]})
            for r in out
        ]  # fmt: skip
    return out


def _se_row(s: str, c: str, n: int, reason: str) -> SeResult:
    from b2p.rqmc import APPROXIMATE

    return SeResult(
        scenario=s, level="county", county_fips=c, n_draws=n, mean=None, se_mean=None,
        p_gt0=None, se_p_gt0=None, p_gt0_note=None, se_median=None, se_p10=None,
        se_p90=None, quantile_se_label=APPROXIMATE, threshold_rule=None,
        p_meaningful=None, se_p_meaningful=None, no_estimate_reason=reason,
    )  # fmt: skip


def _se_of(
    rqmc: Any, s: str, level: Literal["county", "state"], c: str | None,
    effect: Array, today: Array,
    replicate: Array, meaningful: tuple[float, float] | None,
    min_homes: float | None,
) -> SeResult:  # fmt: skip
    t = None
    rule = None
    if meaningful is not None:
        t = rqmc.meaningful_threshold(today, share=meaningful[0], min_homes=min_homes)
        rule = (
            f"T = {meaningful[0]:g} x today's five-year total per draw"
            + (f", at least {min_homes:g} homes" if min_homes is not None else "")
            + " (D-3.16)"
        )
    x = rqmc.summary(effect, replicate, threshold=t, today=today)
    return SeResult(
        scenario=s, level=level, county_fips=c, n_draws=x.n_draws,
        mean=float(_snap(np.array([x.mean]), today)[0]),
        se_mean=x.se_mean, p_gt0=x.p_gt0, se_p_gt0=x.se_p_gt0,
        p_gt0_note=x.p_gt0_note, se_median=x.se_median, se_p10=x.se_p10,
        se_p90=x.se_p90, quantile_se_label=x.quantile_se_label, threshold_rule=rule,
        p_meaningful=x.p_meaningful, se_p_meaningful=x.se_p_meaningful,
        no_estimate_reason=None,
    )  # fmt: skip


# Lead decision "Ceiling covers new plats": the label of rows where the cap bound.
CEILING_BINDS: Final[CeilingNote] = "demand ceiling binds (new plats included, D-1.14)"
NEW_PLATS_EXCEED: Final[CeilingNote] = (
    "new plats alone exceed the demand ceiling; parcel part 0 (D-1.14)"
)
# D-1.42: the new-plat line's units basis (NewPlatResult types it).
NEW_PLAT_UNITS_BASIS: Final = (
    "homes on newly platted land: trend held fixed; the bill's parcel rules do not "
    "change it"
)


def new_plat_results(
    sim: Simulated,
    scenarios: Sequence[str],
    *,
    label: str | None = None,
    refused: Mapping[str, str] | None = None,
) -> list[NewPlatResult]:
    """Return the new-plat line per county and scenario, sorted by scenario, county
    (V21 WP2, D-1.42): the five-year units per class of the county's today group
    (the same on every side), their sum, and bill minus today 0. refused maps a
    county to its no-estimate reason."""
    from b2p.hazard import CLASSES
    from b2p.hazard_run import NEW_PLAT_LABEL

    if sim.new_plat is None:
        raise ValueError("the simulation has no new-plat line (the 2.x path makes one)")
    plat = np.asarray(sim.new_plat, dtype=np.float64)
    first: dict[str, int] = {}
    where: dict[tuple[str, str, str], int] = {}
    for i, g in enumerate(sim.groups):
        first.setdefault(g.county_fips, i)
        where[(g.county_fips, g.scenario, g.side)] = i
    n = sim.permits.shape[1]
    binds = (
        np.zeros((len(sim.groups), n), dtype=bool)
        if sim.cap_binds is None
        else np.asarray(sim.cap_binds, dtype=bool)
    )

    over = (
        np.zeros(len(sim.groups), dtype=bool)
        if sim.plat_over_ceiling is None
        else np.asarray(sim.plat_over_ceiling, dtype=bool)
    )

    def exceeds(c: str, s: str) -> bool:
        keys = ((c, s, "bill"), (c, s, "today"), (c, TODAY, "today"))
        return any(bool(over[where[k]]) for k in keys if k in where)

    def note(c: str, s: str, bound: float | None) -> CeilingNote | None:
        if not bound:
            return None
        return NEW_PLATS_EXCEED if exceeds(c, s) else CEILING_BINDS

    def share(c: str, s: str) -> float:
        hit = np.zeros(n, dtype=bool)
        for key in ((c, s, "bill"), (c, s, "today"), (c, TODAY, "today")):
            if key in where:
                hit |= binds[where[key]]
        return float(hit.mean()) if n else 0.0

    out: list[NewPlatResult] = []
    for s in sorted(scenarios):
        for c in sorted(first):
            reason = None if refused is None else refused.get(c)
            by = None if reason else {
                k: float(v) for k, v in zip(CLASSES, plat[first[c]], strict=True)
            }  # fmt: skip
            bound = None if by is None else share(c, s)
            out.append(
                NewPlatResult(
                    scenario=s,
                    county_fips=c,
                    units_by_class=by,
                    units=None if by is None else float(plat[first[c]].sum()),
                    bill_minus_today=None if by is None else 0.0,
                    units_basis=NEW_PLAT_UNITS_BASIS,
                    label=label or NEW_PLAT_LABEL,
                    ceiling_binds_share=bound,
                    ceiling_note=note(c, s, bound),
                    no_estimate_reason=reason,
                )
            )
    return out


Counts = tuple[dict[tuple[str, str, str], float], dict[tuple[str, str, str], float]]


def county_counts(h: Histograms) -> Counts:
    """Return (feasible, affected): parcels feasible at default multipliers (1, 1)
    and parcels affected, summed per (county, scenario or TODAY, side). V23 WP3
    (B15b): the counts county_results reads from the histograms, so a run re-made
    from its atom tables needs no parcel."""
    one = np.ones(1)
    _, parcels = feasible_units(h, one, one)
    return _by_group(h, parcels[:, 0]), _by_group(h, h.affected)


def county_results(
    sim: Simulated,
    h: Histograms | None,
    flags: Mapping[tuple[str, str], CountyFlags],
    metric: Metric,
    counts: Counts | None = None,
) -> list[CountyResult]:
    """Return one result per county and scenario in flags, sorted by scenario, county.

    Numbers are the median, 10th and 90th percentile of the outcome draws, and bill
    and today hold the same three numbers of each side's level at the horizon end (the
    outcome's percentiles are of the per-draw difference, not a difference of these);
    a county with a no-estimate reason gets None for all of them. parcels_affected
    counts the bill
    strata's parcels; newly_feasible is bill minus today parcels feasible at default
    multipliers (1, 1), never below 0. counts (V23 WP3), when given, are
    county_counts(h) and h is not read.
    """
    counties, scenarios = _counties(flags), _scenarios(flags)
    # D-3.18 cuts read once per call, only when some county holds its shares.
    cuts = (
        coverage_cuts() if any(f.shares is not None for f in flags.values()) else None
    )
    levels = _yearly(sim, _metric(metric))[:, :, -1]
    sides = _sides(sim, levels, counties, scenarios)
    if counts is None:
        if h is None:
            raise ValueError("county_results needs the histograms or their counts")
        counts = county_counts(h)
    feasible, affected = counts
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
                median, p10, p90 = _floats(_snap(_bands(b - t), t))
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
                    coverage_tier=coverage_tier(f, cuts),
                    coverage_shares=None
                    if f.shares is None or f.no_estimate_reason is not None
                    else CoverageShares(z=f.shares.z, f=f.shares.f, p=f.shares.p),
                )
            )
    return out


# V21 WP3 part 2 (D-2.6, lead decision (ii)): the share of the state's residential
# parcels in excluded counties above which every state result is stamped partial.
# D-2.6 sets 5% as a "design choice, estimate"; the key joins fl-2026q3.yaml at the
# V21 merge to main, until then this planted value is read, labelled.
PARTIAL_SHARE_KEY = "partial_state_excluded_parcel_share"
PARTIAL_SHARE_DEFAULT = 0.05
PARTIAL_SHARE_PLANTED = (
    "partial_state_excluded_parcel_share 0.05 (D-2.6 design choice): estimate, "
    "not registered (joins the assumption set at the V21 merge to main)"
)


def partial_share(s: AssumptionSet) -> tuple[float, str | None]:
    """Return the partial-stamp share of the set and None, or the planted 0.05 and
    its label when the set has no such key; a value outside (0, 1] raises."""
    item = next((a for a in s.assumptions if a.key == PARTIAL_SHARE_KEY), None)
    if item is None:
        return PARTIAL_SHARE_DEFAULT, PARTIAL_SHARE_PLANTED
    value = float(item.value)  # type: ignore[arg-type]
    if not 0.0 < value <= 1.0:
        raise ValueError(f"{PARTIAL_SHARE_KEY} must lie above 0 and at most 1: {value}")
    return value, None


def one_county_set(
    flags: Mapping[tuple[str, str], CountyFlags],
) -> dict[tuple[str, str], CountyFlags]:
    """Return flags with one county set per run (D-2.6): a county with no estimate
    in any scenario has none in every scenario; the others take the reason of the
    first such scenario in order, named."""
    first: dict[str, tuple[str, str]] = {}
    for (c, s), f in sorted(flags.items()):
        if f.no_estimate_reason is not None and c not in first:
            first[c] = (s, f.no_estimate_reason)
    out = dict(flags)
    for (c, s), f in flags.items():
        if c in first and f.no_estimate_reason is None:
            s0, why = first[c]
            out[(c, s)] = replace(
                f,
                no_estimate_reason=(
                    f"left out of every scenario: no estimate in {s0} ({why}); "
                    "one county set per run (D-2.6)"
                ),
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
    counties estimated in every scenario. On a 2.x run it also keeps each side's
    uncapped five-year units per draw, per county and summed for the state, the
    arrays demand_fields bands (audit of run c120eab3, lead 2026-11-23)."""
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
    if sim.uncapped is not None:  # 2.x (audit 2026-11-23): demand_fields' inputs
        raw = _sides(sim, np.asarray(sim.uncapped, dtype=np.float64), counties,
                     scenarios)  # fmt: skip
        for s in scenarios:
            bill_sum, today_sum = np.zeros(n), np.zeros(n)
            for c in _estimated(flags, s):
                b, t = raw[(c, s)]
                out.uncapped_bill[(s, c)] = np.asarray(b, dtype=np.float64)
                out.uncapped_today[(s, c)] = np.asarray(t, dtype=np.float64)
                bill_sum, today_sum = bill_sum + b, today_sum + t
            out.uncapped_bill[(s, STATE)] = bill_sum
            out.uncapped_today[(s, STATE)] = today_sum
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
    partial_share: float | None = None,
    demand_threshold: float = DEMAND_LIMITED_DEFAULT,
) -> list[StateResult]:
    """Return one state result per scenario in flags.

    demand_threshold (team lead decision 2026-11-22): on the 2.x path each result
    carries demand_fields over its estimated counties, demand_limited when the share
    of draws where the bill total is capped is at least this; a 1.x simulation
    leaves those fields None.

    partial_share (D-2.6): when the excluded counties hold more than this share of
    the state's residential parcels, every result is stamped partial (not a
    headline); None never stamps.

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
        bill_end, today_end = np.zeros(n), np.zeros(n)
        for c in kept:
            b, t = ends[(c, s)]
            bill_end, today_end = bill_end + b, today_end + t
        bands = _snap(_bands(series), today_end)  # (3, years); noise is 0
        median, p10, p90 = _floats(bands[:, -1])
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
        partial = (
            partial_share is not None and share is not None and share > partial_share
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
                        year=(y + 1) * sim.period_years,  # V21: 5 on the 2.x path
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
                partial=partial,
                partial_label=(
                    f"partial: counties holding {share:.1%} of the state's "
                    f"residential parcels have no estimate (above "
                    f"{partial_share:.1%}, D-2.6); not a headline"
                    if partial and share is not None and partial_share is not None
                    else None
                ),
                **demand_fields(sim, kept, s, demand_threshold),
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
    # V26-sobol (D-3.18): the coverage counts; absent on a run written before them.
    coverage = {
        int(k): shares_of(v) for k, v in (run.get("coverage_counts") or {}).items()
    }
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
                shares=coverage.get(co),
            )
    return out


def read_funnel(run_folder: Path, scenario: str) -> list[FunnelStage]:
    """Return the Session 04 bill funnel (all options) of one scenario."""
    path = run_folder / scenario / "funnel.json"
    content = json.loads(path.read_text(encoding="utf-8"))
    return [FunnelStage.model_validate(stage) for stage in content["bill"]["all"]]
