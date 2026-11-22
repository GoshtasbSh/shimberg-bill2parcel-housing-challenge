"""This module backtests the engine against the Census building permits it can see.

It compares each county's today-side permits per year (the engine's level at the
horizon end, divided by the horizon) with the mean yearly permits the Census Building
Permits Survey observed there over the backtest window (the editable keys
backtest_first_year and backtest_last_year). No default is tuned from it: the gap is
reported as a coverage gap. Session 06 WP3 made it. V20-overlap leaves out the years
inside the run's demand ceiling window: the D-1.14 floor read them, so they shaped
the modeled level and are not out-of-sample.
"""

from collections.abc import Mapping
from typing import TYPE_CHECKING, Any

from b2p.assumptions import AssumptionSet
from b2p.manifests import Level

if TYPE_CHECKING:
    import duckdb

# The four structure classes of the permits view, in the Census file order.
STRUCTURES: tuple[str, ...] = ("1-unit", "2-units", "3-4 units", "5+ units")
# The Census counts permits, so only a run of this outcome metric is compared.
METRIC = "permits_authorized"
NOTE = (
    "Observed permits count every new privately owned unit the Census Building Permits "
    "Survey reports (1-unit to 5+ units, imputed totals); they leave out ADUs that are "
    "not a separate structure. The engine counts only units the bill options make "
    "feasible, so the error is a coverage gap, not a fit: no default is tuned from it. "
    "Years inside the run's demand ceiling window are left out (years_excluded): the "
    "ceiling floor (D-1.14) read their permits, so they are in-sample."
)
IN_CEILING = "every observed year is inside the run's ceiling window (in-sample)"

Observed = dict[str, dict[int, dict[str, int]]]


def observed_permits(
    con: "duckdb.DuckDBPyConnection", fips: list[str], first: int, last: int
) -> Observed:
    """Return units permitted per county, year and structure from the permits view.

    Only the asked counties and years first to last are read; a county with no row in
    the window is left out, and a year is present only when it has a row.
    """
    if not fips:
        return {}
    rows = con.execute(
        "SELECT county_fips, year, structure, sum(units) FROM permits "
        "WHERE county_fips IN (SELECT unnest(?)) AND year BETWEEN ? AND ? "
        "AND units IS NOT NULL GROUP BY ALL ORDER BY ALL",
        [list(fips), first, last],
    ).fetchall()
    out: Observed = {}
    for county, year, structure, units in rows:
        out.setdefault(str(county), {}).setdefault(int(year), {})[str(structure)] = int(
            units
        )
    return out


def _county(
    fips: str,
    level: Level | None,
    horizon: int,
    years: dict[int, dict[str, int]],
    metric: str,
    window: tuple[int, int] | None = None,
) -> dict[str, Any]:
    """Return one county's backtest row: modeled, observed, errors and reason.

    A run whose metric is not permits_authorized gets no error and a reason naming it.
    Years inside window (the run's ceiling window) are left out and listed.
    """
    excluded = (
        []
        if window is None
        else sorted(y for y in years if window[0] <= y <= window[1])
    )
    years = {y: v for y, v in years.items() if y not in excluded}
    annual = None
    if level is not None:
        annual = {
            "median": level.median / horizon,
            "p10": level.p10 / horizon,
            "p90": level.p90 / horizon,
        }
    n = len(years)
    mean = by_structure = None
    if n:
        by_structure = {
            s: sum(y.get(s, 0) for y in years.values()) / n for s in STRUCTURES
        }
        mean = sum(sum(y.values()) for y in years.values()) / n
    error = pct = reason = None
    if metric != METRIC:
        reason = f"run metric is {metric}; the backtest needs {METRIC}"
    elif annual is None:
        reason = "no estimate"
    elif mean is None:
        reason = IN_CEILING if excluded else "no observed permits"
    else:
        error = annual["median"] - mean
        if mean > 0:
            pct = 100 * error / mean
        else:
            reason = "observed mean is zero"
    return {
        "county_fips": fips,
        "modeled_annual": annual,
        "observed_annual_mean": mean,
        "observed_by_structure_mean": by_structure,
        "years_observed": n,
        "years_excluded": excluded,
        "ceiling_window": None if window is None else list(window),
        "error": error,
        "pct_error": pct,
        "abs_pct_error": None if pct is None else abs(pct),
        "reason": reason,
    }


def backtest(
    modeled: dict[str, Level | None],
    horizon: int,
    observed: Observed,
    first: int,
    last: int,
    label: str,
    metric: str = METRIC,
    ceiling_windows: Mapping[str, tuple[int, int]] | None = None,
) -> dict[str, Any]:
    """Return the backtest of every modeled county and the state over compared counties.

    metric is the run's outcome metric; only permits_authorized is compared with the
    Census permits, so any other metric leaves every county uncompared with a reason.
    A county is compared when it has an estimate and a nonzero observed mean; the state
    figures sum the compared counties' annual medians and observed means, and
    mean_abs_pct_error averages their absolute percent errors. With none compared the
    state figures are None. ceiling_windows maps a county to the run's ceiling window,
    whose years leave its observed mean (V20-overlap). Raise ValueError for a
    window or horizon that cannot hold.
    """
    if first > last:
        raise ValueError(f"backtest first year {first} is after last year {last}")
    if horizon < 1:
        raise ValueError(f"backtest horizon must be at least 1 year, got {horizon}")
    counties = [
        _county(
            f,
            modeled[f],
            horizon,
            observed.get(f, {}),
            metric,
            (ceiling_windows or {}).get(f),
        )
        for f in sorted(modeled)
    ]
    compared = [c for c in counties if c["pct_error"] is not None]
    state: dict[str, Any] = {
        "modeled_annual_median": None,
        "observed_annual_mean": None,
        "error": None,
        "pct_error": None,
        "mean_abs_pct_error": None,
        "counties_compared": len(compared),
    }
    if compared:
        model = sum(c["modeled_annual"]["median"] for c in compared)
        seen = sum(c["observed_annual_mean"] for c in compared)
        state.update(
            modeled_annual_median=model,
            observed_annual_mean=seen,
            error=model - seen,
            pct_error=100 * (model - seen) / seen,
            mean_abs_pct_error=sum(c["abs_pct_error"] for c in compared)
            / len(compared),
        )
    return {
        "label": label,
        "years": [first, last],
        "metric": metric,
        "counties": counties,
        "state": state,
        "note": NOTE,
    }


def backtest_window(s: AssumptionSet) -> tuple[int, int]:
    """Return (backtest_first_year, backtest_last_year) from the set.

    Raise ValueError naming the key when one is missing, not a whole year, or when the
    first year is after the last.
    """
    by_key = {a.key: a.value for a in s.assumptions}
    years: list[int] = []
    for key in ("backtest_first_year", "backtest_last_year"):
        value = by_key.get(key)
        if (
            isinstance(value, bool)
            or not isinstance(value, int | float)
            or value != int(value)
        ):
            raise ValueError(f"{key}: must be a whole year, got {value!r}")
        years.append(int(value))
    if years[0] > years[1]:
        raise ValueError(
            f"backtest_first_year ({years[0]}) must not be after backtest_last_year "
            f"({years[1]})"
        )
    return years[0], years[1]
