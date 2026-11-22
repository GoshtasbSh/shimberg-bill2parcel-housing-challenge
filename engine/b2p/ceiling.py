"""This module reads each county's demand ceiling from the store with its D-1.14
floor: never below the observed BPS permits of the L full years before the run origin.
Session V20-check made it (lead decision 2026-11-22, the D-1.14 spec).

annual = max(BEBR identity units per year, observed permits of the window / L), so
the five-year ceiling is max(L x BEBR annual, observed window total) when L is 5. L is
the BEBR projection step, read from the projection columns (est_YYYY to the first
medium_YYYY after it), never hard-coded. The forward origin is the year after the
county's latest permit year in the store; a backtest passes its origin t, and the
window then holds years <= t - 1 only. Where L or a full window is not in the store,
no floor is applied and the basis says why (NOT FOUND).
"""

from __future__ import annotations

import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Any, Literal

Binding = Literal["bebr", "observed"]

_EST = re.compile(r"^est_(\d{4})$")
_MEDIUM = re.compile(r"^medium_(\d{4})$")
NO_STEP = (
    "floor NOT FOUND: the BEBR projection step (est_YYYY to medium_YYYY) is not in the "
    "store; the BEBR identity alone is the ceiling"
)
NO_PERMITS = (
    "floor NOT FOUND: no BPS permits for the county in the store; the BEBR identity "
    "alone is the ceiling"
)


@dataclass(frozen=True)
class CeilingBasis:
    """One county's demand ceiling and how it was set (D-1.14, D-1.38 vintage input).

    bebr_annual is the BEBR identity (units per year); step_years L; origin the run's
    first year; window the (first, last) permit years read; observed_total their BPS
    units; annual the ceiling used (units per year); binding the side that set it;
    note why no floor applied (None when the floor was computed)."""

    county_fips: str
    bebr_annual: float
    step_years: int | None
    origin: int | None
    window: tuple[int, int] | None
    observed_total: float | None
    annual: float
    binding: Binding
    note: str | None

    def record(self) -> dict[str, Any]:
        """The basis as plain JSON values (replay context, run.log)."""
        return {
            "county_fips": self.county_fips,
            "bebr_annual": self.bebr_annual,
            "step_years": self.step_years,
            "origin": self.origin,
            "window": None if self.window is None else list(self.window),
            "observed_total": self.observed_total,
            "annual": self.annual,
            "binding": self.binding,
            "note": self.note,
        }

    def line(self) -> str:
        """One run.log line: the ceiling, its side and the floor's window."""
        head = (
            f"demand ceiling {self.county_fips}: {self.annual:,.1f} units per year "
            f"(binding: {self.binding}; BEBR identity {self.bebr_annual:,.1f}"
        )
        if self.window is None or self.observed_total is None:
            return f"{head}; {self.note})"
        return (
            f"{head}; observed BPS {self.window[0]}-{self.window[1]} "
            f"{self.observed_total:,.0f} over L = {self.step_years})"
        )


def step_years(columns: Sequence[str]) -> int | None:
    """The BEBR projection step L: the first medium_YYYY year after est_YYYY, minus
    est_YYYY; None when either is missing."""
    est = [int(m.group(1)) for c in columns if (m := _EST.match(c))]
    med = [int(m.group(1)) for c in columns if (m := _MEDIUM.match(c))]
    if len(est) != 1:
        return None
    later = [y for y in med if y > est[0]]
    return min(later) - est[0] if later else None


def _views(con: Any) -> set[str]:
    return {
        str(r[0])
        for r in con.sql(
            "SELECT view_name FROM duckdb_views() WHERE NOT internal"
        ).fetchall()
    }


def bases(
    con: Any, fips: Sequence[str], origin: int | None = None
) -> dict[str, CeilingBasis]:
    """Return the ceiling basis per county FIPS from an open store connection; a
    county without a BEBR ceiling (or a store without the layer) is left out. The
    smallest BEBR ceiling of a county is read, as the parcels view does."""
    views = _views(con)
    if "bebr_projections" not in views:
        return {}
    rows = con.execute(
        "SELECT county_fips, min(ceiling_units_per_year) FROM bebr_projections "
        "WHERE ceiling_units_per_year IS NOT NULL AND county_fips IN "
        "(SELECT unnest(?)) GROUP BY 1 ORDER BY 1",
        [list(fips)],
    ).fetchall()
    if not rows:
        return {}
    cols = [str(r[0]) for r in con.execute("DESCRIBE bebr_projections").fetchall()]
    step = step_years(cols)
    years: dict[str, dict[int, float]] = {}
    if "permits" in views:
        for c, y, u in con.execute(
            "SELECT county_fips, year, sum(units) FROM permits WHERE units IS NOT NULL "
            "AND county_fips IN (SELECT unnest(?)) GROUP BY 1, 2",
            [[str(r[0]) for r in rows]],
        ).fetchall():
            years.setdefault(str(c), {})[int(y)] = float(u)
    return {
        str(c): _basis(str(c), float(v), step, years.get(str(c), {}), origin)
        for c, v in rows
    }


def _basis(
    fips: str, bebr: float, step: int | None, years: Mapping[int, float],
    origin: int | None,
) -> CeilingBasis:  # fmt: skip
    def none(note: str, at: int | None) -> CeilingBasis:
        return CeilingBasis(fips, bebr, step, at, None, None, bebr, "bebr", note)

    if step is None:
        return none(NO_STEP, origin)
    if not years and origin is None:
        return none(NO_PERMITS, None)
    at = max(years) + 1 if origin is None else int(origin)
    window = (at - step, at - 1)
    missing = [y for y in range(window[0], window[1] + 1) if y not in years]
    if missing:
        note = (
            f"floor NOT FOUND: BPS permits missing for {', '.join(map(str, missing))} "
            f"in the window {window[0]}-{window[1]}; the BEBR identity alone is the "
            "ceiling"
        )
        return none(note, at)
    total = sum(years[y] for y in range(window[0], window[1] + 1))
    floor = total / step
    side: Binding = "observed" if floor > bebr else "bebr"
    annual = max(bebr, floor)
    return CeilingBasis(fips, bebr, step, at, window, total, annual, side, None)
