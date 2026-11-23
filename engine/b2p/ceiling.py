"""This module reads each county's demand ceiling from the store with its D-1.14
floor: never below the observed BPS permits of the L full years before the run origin.
Session V20-check made it (lead decision 2026-11-22, the D-1.14 spec).

annual = max(BEBR identity units per year, observed permits of the window / L), so
the five-year ceiling is max(L x BEBR annual, observed window total) when L is 5. L is
the BEBR projection step, read from the projection columns (est_YYYY to the first
medium_YYYY after it), never hard-coded. The forward origin is the year after the
county's latest permit year in the store; a backtest passes its origin t, and the
window then holds years <= t - 1 only. Only complete years count: a year whose rows
are not all from an annual BPS file (period 'annual') is left out (V20-vac). Where L
or a full window is not in the store, no floor is applied and the basis says why
(NOT FOUND).

V20-backtest: origin_bases is the backtest read. At origin t it keeps the floor of
years <= t - 1 and reads the BEBR identity and its ACS terms only when their data.lock
date is before January 1 of t (D-1.38, the vintage rule); a later or undated bulletin
is NOT FOUND for t and the floor alone is the ceiling.
"""

from __future__ import annotations

import dataclasses
import datetime as dt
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
# V20-vac (checker of V20-check): only complete permit years enter the origin and
# the window. permits-bps rows carry period 'annual' when they come from the Census
# BPS annual county file co{YYYY}a.txt (layers/permits-bps); any other period (a
# monthly or year-to-date file) leaves that year out.
PERIOD_COLUMN = "period"
ANNUAL = "annual"
NO_COMPLETENESS = (
    "floor NOT FOUND: the store's permits do not say which years are complete (no "
    "period column); the BEBR identity alone is the ceiling"
)
NO_PERMITS = (
    "floor NOT FOUND: no BPS permits for the county in the store; the BEBR identity "
    "alone is the ceiling"
)


# V20-check fix 3 (lead item 2): D-1.14 units = households x (1 - GQ share) / (1 - v),
# v = sum B25004_002..005 / (B25002_002 + sum B25004_002..005) (ACS 5-year). A term
# whose source is not in the store is 1, stamped NOT FOUND (no download).
VACANCY_COLUMNS: tuple[str, ...] = (
    "b25002_e002", "b25004_e002", "b25004_e003", "b25004_e004", "b25004_e005",
)  # fmt: skip
# V20-vac: the D-1.14 sensitivities read these too (v with and without B25004_003 and
# _005, with B25004_008 "Other vacant", and all vacant units over all units, B25002),
# and the GQ share B26001_001 (group quarters population) / B01003_001 (population).
OPTIONAL_COLUMNS: tuple[str, ...] = (
    "b25002_e001", "b25002_e003", "b25004_e008", "b26001_e001", "b01003_e001",
)  # fmt: skip
NO_VACANCY = (
    "vacancy v NOT FOUND: ACS B25002/B25004 are not in the store; (1 - v) taken as 1"
)
NO_GQ = (
    "group quarters share NOT FOUND: no cited group quarters source in the store; "
    "(1 - GQ share) taken as 1"
)


@dataclass(frozen=True)
class CeilingBasis:
    """One county's demand ceiling and how it was set (D-1.14, D-1.38 vintage input).

    bebr_annual is the BEBR identity (units per year); step_years L; origin the run's
    first year; window the (first, last) permit years read; observed_total their BPS
    units; annual the ceiling used (units per year); binding the side that set it;
    note why no floor applied (None when the floor was computed); terms_note which
    D-1.14 term (1 - GQ share) / (1 - v) is NOT FOUND and taken as 1 (V20-check)."""

    county_fips: str
    bebr_annual: float
    step_years: int | None
    origin: int | None
    window: tuple[int, int] | None
    observed_total: float | None
    annual: float
    binding: Binding
    note: str | None
    terms_note: str | None = None
    vacancy: float | None = None
    gq_share: float | None = None
    vacancy_variants: Mapping[str, float] | None = None
    bebr_note: str | None = None

    def record(self) -> dict[str, Any]:
        """The basis as plain JSON values (replay context, run.log)."""
        return {
            "county_fips": self.county_fips,
            # a refused bulletin (bebr_note) records no value (V20-overlap hunt)
            "bebr_annual": None if self.bebr_note else self.bebr_annual,
            "step_years": self.step_years,
            "origin": self.origin,
            "window": None if self.window is None else list(self.window),
            "observed_total": self.observed_total,
            "annual": self.annual,
            "binding": self.binding,
            "note": self.note,
            "terms_note": self.terms_note,
            "vacancy": self.vacancy,
            "gq_share": self.gq_share,
            "vacancy_variants": None
            if self.vacancy_variants is None
            else dict(self.vacancy_variants),
        } | ({} if self.bebr_note is None else {"bebr_note": self.bebr_note})

    def line(self) -> str:
        """One run.log line: the ceiling, its side and the floor's window."""
        # V20-backtest checker LOW: a refused bulletin (bebr_note) prints NOT FOUND,
        # never the value of a bulletin dated after the origin
        bebr = "NOT FOUND" if self.bebr_note else f"{self.bebr_annual:,.1f}"
        head = (
            f"demand ceiling {self.county_fips}: {self.annual:,.1f} units per year "
            f"(binding: {self.binding}; BEBR identity {bebr}"
        )
        tail = "".join(f"; {n}" for n in (self.terms_note, self.bebr_note) if n)
        if self.window is None or self.observed_total is None:
            return f"{head}; {self.note}{tail})"
        return (
            f"{head}; observed BPS {self.window[0]}-{self.window[1]} "
            f"{self.observed_total:,.0f} over L = {self.step_years}{tail})"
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
    con: Any, fips: Sequence[str], origin: int | None = None, *, acs: bool = True
) -> dict[str, CeilingBasis]:
    """Return the ceiling basis per county FIPS from an open store connection; a
    county without a BEBR ceiling (or a store without the layer) is left out. The
    smallest BEBR ceiling of a county is read, as the parcels view does. acs False
    leaves the ACS vacancy and group quarters cells unread (origin_bases)."""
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
    cells_of = _acs(con, views, [str(r[0]) for r in rows]) if acs else {}
    years: dict[str, dict[int, float]] = {}
    unknown = False
    if "permits" in views:
        pcols = {str(r[0]) for r in con.execute("DESCRIBE permits").fetchall()}
        if PERIOD_COLUMN not in pcols:
            unknown = True
        else:
            # V20-vac: a year counts only when every row of it comes from an annual
            # file (period 'annual'); a year-to-date, monthly or NULL row makes it
            # partial (bool_and skips NULL, so coalesce reads it as false)
            for c, y, u in con.execute(
                "SELECT county_fips, year, sum(units) FROM permits WHERE units IS NOT "
                "NULL AND county_fips IN (SELECT unnest(?)) GROUP BY 1, 2 "
                "HAVING bool_and(coalesce(period = ?, false))",
                [[str(r[0]) for r in rows], ANNUAL],
            ).fetchall():
                years.setdefault(str(c), {})[int(y)] = float(u)
    out: dict[str, CeilingBasis] = {}
    for c, v in rows:
        f = str(c)
        cells = cells_of.get(f, {})
        variants = vacancy_variants(cells)
        vac = None if variants is None else variants["base_002_005"]
        gq = gq_share(cells)
        bebr = float(v)
        if vac is not None:
            bebr /= 1.0 - vac
        if gq is not None:
            bebr *= 1.0 - gq
        missing = [n for n, x in ((NO_VACANCY, vac), (NO_GQ, gq)) if x is None]
        b = (
            _no_floor(f, bebr, step, origin, NO_COMPLETENESS)
            if unknown
            else _basis(f, bebr, step, years.get(f, {}), origin)
        )
        out[f] = dataclasses.replace(
            b, terms_note="; ".join(missing) or None, vacancy=vac, gq_share=gq,
            vacancy_variants=variants,
        )  # fmt: skip
    return out


BEBR = "bebr-projections"
ACS = "rents-acs"
AsOf = dt.date | str | None


def _before(asof: AsOf, origin: int) -> bool:
    """True when an input's date is known and before January 1 of the origin."""
    return isinstance(asof, dt.date) and asof < dt.date(origin, 1, 1)


def _refused(source: str, asof: AsOf, origin: int) -> str:
    when = asof.isoformat() if isinstance(asof, dt.date) else "NOT FOUND"
    return (
        f"{source} dated {when} is not before {origin}-01-01, so it is NOT FOUND "
        f"for origin {origin} (D-1.38)"
    )


def origin_bases(
    con: Any, fips: Sequence[str], origin: int, asof: Mapping[str, AsOf]
) -> dict[str, CeilingBasis]:
    """Return the ceiling basis per county as of backtest origin t (V20-backtest).

    The floor reads complete BPS years t - L to t - 1 only. The BEBR identity and the
    ACS terms are read only when asof (data.lock date per source) is before January
    1 of t; a later, undated or NOT FOUND date fails closed: the ACS terms are taken
    as 1, and the BEBR side is NOT FOUND, so the floor alone is the ceiling. A county
    with neither a floor nor a dated bulletin has no ceiling and is left out. L is
    the projection step read from the bulletin's column names (its layout, not its
    values)."""
    if origin is None:
        raise ValueError("origin_bases needs the backtest origin year t")
    t = int(origin)
    bebr_at, acs_at = asof.get(BEBR), asof.get(ACS)
    acs_ok = _before(acs_at, t)
    out: dict[str, CeilingBasis] = {}
    for f, b in bases(con, fips, t, acs=acs_ok).items():
        if not acs_ok:
            # the ACS cells were not read, so both terms are 1 for this reason alone
            note = _refused(ACS, acs_at, t) + "; (1 - v) and (1 - GQ share) taken as 1"
            b = dataclasses.replace(b, terms_note=note)
        if _before(bebr_at, t):
            out[f] = b
            continue
        if b.window is None or b.observed_total is None or not b.step_years:
            continue
        out[f] = dataclasses.replace(
            b, annual=b.observed_total / b.step_years, binding="observed",
            bebr_note=_refused(BEBR, bebr_at, t) + "; the floor alone is the ceiling",
        )  # fmt: skip
    return out


def _ratio(num: float | None, den: float | None) -> float | None:
    if num is None or den is None or den <= 0:
        return None
    return num / den


def vacancy_variants(cells: Mapping[str, float | None]) -> dict[str, float] | None:
    """The D-1.14 v and its sensitivities from one county's ACS cells; None without
    the base cells. base_002_005 = sum B25004_002..005 / (B25002_002 + that sum)
    (the v the ceiling uses); without_003_005 drops "Rented, not occupied" and "Sold,
    not occupied"; with_008 adds "Other vacant"; all_vacant_b25002 = B25002_003 /
    B25002_001 (every vacant unit over all units)."""
    get = cells.get
    occ = get("b25002_e002")
    parts = [get(f"b25004_e{i:03d}") for i in (2, 3, 4, 5)]
    if occ is None or any(x is None for x in parts):
        return None
    base = float(sum(x for x in parts if x is not None))
    narrow = float((get("b25004_e002") or 0.0) + (get("b25004_e004") or 0.0))
    out = {
        "base_002_005": base / (occ + base),
        "without_003_005": narrow / (occ + narrow),
    }
    other = get("b25004_e008")
    if other is not None:
        out["with_008"] = (base + other) / (occ + base + other)
    total = _ratio(get("b25002_e003"), get("b25002_e001"))
    if total is not None:
        out["all_vacant_b25002"] = total
    return out


def gq_share(cells: Mapping[str, float | None]) -> float | None:
    """B26001_001 group quarters population / B01003_001 total population, None
    when either cell is missing (D-1.14 GQ share)."""
    return _ratio(cells.get("b26001_e001"), cells.get("b01003_e001"))


def _acs(
    con: Any, views: set[str], fips: Sequence[str]
) -> dict[str, dict[str, float | None]]:
    """The ACS cells per county from the first store view with the B25002/B25004
    columns (summed over the county's rows; an all-NULL cell stays None); {} when no
    view has them."""
    for view in sorted(views):
        have = {str(r[0]).lower() for r in con.execute(f'DESCRIBE "{view}"').fetchall()}
        if "county_fips" not in have or not set(VACANCY_COLUMNS) <= have:
            continue
        cols = [c for c in (*VACANCY_COLUMNS, *OPTIONAL_COLUMNS) if c in have]
        sums = ", ".join(f"sum({c})" for c in cols)
        rows = con.execute(
            f'SELECT county_fips, {sums} FROM "{view}" WHERE county_fips IN '  # noqa: S608
            "(SELECT unnest(?)) GROUP BY 1",
            [list(fips)],
        ).fetchall()
        return {
            str(r[0]): {
                c: None if x is None else float(x)
                for c, x in zip(cols, r[1:], strict=True)
            }
            for r in rows
        }
    return {}


def _no_floor(
    fips: str, bebr: float, step: int | None, origin: int | None, note: str
) -> CeilingBasis:
    return CeilingBasis(fips, bebr, step, origin, None, None, bebr, "bebr", note)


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
