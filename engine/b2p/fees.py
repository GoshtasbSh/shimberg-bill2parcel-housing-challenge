"""This module resolves the impact fees of each building option on each parcel (D-1.20).

It reads the impact-fees layer rows, stacks the rows that apply where a parcel sits
(countywide plus unincorporated outside every place, or the city rows of the parcel's
place), picks each row's amount for the option's housing type and computes it on the
row's basis (per unit, per sq ft, per ERC or a sq ft tier), so a fee is known_sum plus
a list of missing parts, never a fallback. Session V13 made it (ARCH-9, D-1.12, D-1.20).

Every basis is charged per dwelling unit, so an option's fee on a parcel is units x
the per-unit known_sum this module returns. Water and sewer rows are utility capital
charges, not impact fees: they never enter known_sum and are reported apart.
D-1.20's not_found fallback (Step 2 session C, team lead 2026-11-28, plan question 4
(b)): a not_found part takes the state same-purpose median of the found rows of the
state layer (one value per dwelling unit at the option's unit size), labelled
`estimate` with presence unknown, its p10 and p90 kept for the Sobol range. It needs
found rows from at least MIN_FALLBACK_COUNTIES counties: a median of one county is not
a state median, so with Alachua rows only a not_found row stays a missing part.
A county with no impact-fee row at all (team lead 2026-12-03, extending D-1.20)
takes the state median of the county totals instead: each county with found rows
gives its unincorporated per-unit total of the option's housing type (countywide and
unincorporated rows, utilities apart), and the median, p10 and p90 over those counties
(MIN_FALLBACK_COUNTIES or more) are the estimate, labelled, presence unknown.
TAX_AUTH_CD stacking (D-1.20) is not applied: no fee row carries a taxing authority
(the layer keys rows by county, place and applies_in only).
"""

import math
import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field, fields
from typing import Any

import numpy as np
import numpy.typing as npt
import pyarrow as pa  # type: ignore[import-untyped]
import pyarrow.compute as pc  # type: ignore[import-untyped]

from b2p.options import spec

Array = npt.NDArray[Any]

VIEW = "impact_fees"
# Rows of these categories are utility capital charges (layers/impact-fees manifest,
# known_limits "Per-ERC water and sewer charges"), summed apart from impact fees.
UTILITY_CATEGORIES: frozenset[str] = frozenset({"water", "sewer"})
BASES: tuple[str, ...] = ("per_unit", "per_sqft", "per_erc", "tiered")
_COLUMNS = (
    "county_fips",
    "place_geoid",
    "applies_in",
    "jurisdiction",
    "category",
    "housing_type",
    "status",
    "amount",
    "basis",
    "tiers",
)
NO_DATA = "no impact fee data given"
# Design choice (`estimate`): a state median needs found rows of two counties or more.
MIN_FALLBACK_COUNTIES = 2


@dataclass(frozen=True)
class Fallback:
    """The state same-purpose fallback of one category and housing type: the median,
    p10 and p90 per dwelling unit of the found rows, their count and counties."""

    median: float
    p10: float
    p90: float
    rows: int
    counties: int


@dataclass(frozen=True)
class FeeRows:
    """The impact-fee layer rows, one entry per row ('' for a NULL text, NaN for a
    NULL amount). Build with from_columns or read_fee_rows."""

    county_fips: tuple[str, ...]
    place_geoid: tuple[str, ...]
    applies_in: tuple[str, ...]
    jurisdiction: tuple[str, ...]
    category: tuple[str, ...]
    housing_type: tuple[str, ...]
    status: tuple[str, ...]
    amount: tuple[float, ...]
    basis: tuple[str, ...]
    tiers: tuple[str, ...]

    @classmethod
    def from_columns(cls, columns: Mapping[str, Sequence[Any]]) -> "FeeRows":
        """Return the rows of columns named as _COLUMNS; tiers may be absent."""
        n = len(columns["county_fips"])

        def text(name: str) -> tuple[str, ...]:
            values = columns.get(name)
            if values is None:
                return ("",) * n
            return tuple("" if v is None else str(v) for v in values)

        amounts = tuple(
            math.nan if v is None or v != v else float(v) for v in columns["amount"]
        )
        return cls(
            county_fips=text("county_fips"),
            place_geoid=text("place_geoid"),
            applies_in=text("applies_in"),
            jurisdiction=text("jurisdiction"),
            category=text("category"),
            housing_type=text("housing_type"),
            status=text("status"),
            amount=amounts,
            basis=text("basis"),
            tiers=text("tiers"),
        )


def read_fee_rows(con: Any, county_fips: Sequence[str]) -> FeeRows | None:
    """Return the store's impact_fees rows of the counties, or None with no such view.

    A store whose view lacks the tiers column (an older layer) reads tiers as ''."""
    views = {
        str(r[0])
        for r in con.sql(
            "SELECT view_name FROM duckdb_views() WHERE NOT internal"
        ).fetchall()
    }
    if VIEW not in views:
        return None
    have = {
        str(r[0])
        for r in con.sql(
            "SELECT column_name FROM duckdb_columns() WHERE table_name = 'impact_fees'"
        ).fetchall()
    }
    cols = ", ".join(c if c in have else f"NULL AS {c}" for c in _COLUMNS)
    rows = con.execute(
        f"SELECT {cols} FROM {VIEW} WHERE county_fips IN "  # noqa: S608
        f"(SELECT unnest(?::VARCHAR[])) ORDER BY ALL",  # noqa: S608
        [list(county_fips)],
    ).fetchall()
    return FeeRows.from_columns(
        {c: [r[i] for r in rows] for i, c in enumerate(_COLUMNS)}
    )


def only_counties(rows: FeeRows | None, county_fips: Sequence[str]) -> FeeRows | None:
    """The rows of the given counties, in their order (read_fee_rows of the state
    filtered, so a run reads the layer once; Step 2 C)."""
    if rows is None:
        return None
    want = set(county_fips)
    keep = [i for i, c in enumerate(rows.county_fips) if c in want]
    return FeeRows(**{f.name: tuple(getattr(rows, f.name)[i] for i in keep)
                      for f in fields(FeeRows)})  # fmt: skip


@dataclass(frozen=True)
class FeeContext:
    """What the pro forma needs to resolve fees: the rows and each parcel's area.

    area[i] indexes areas, the distinct (county_fips, place) pairs of the parcels;
    place None is a parcel with no place code. erc_per_unit maps (option, category)
    to the equivalent residential connections one dwelling unit of the option uses,
    where the ordinance defines it (none read: every per_erc part is NOT FOUND).
    fee_types overrides the registry's fee_housing_type per option (tests only).
    cache holds resolve's results for one unit size per option (one run resolves
    each unit option once for every side and scenario); its arrays are read-only.
    """

    rows: FeeRows | None
    area: Array
    areas: tuple[tuple[str, str | None], ...]
    erc_per_unit: Mapping[tuple[str, str], float] = field(default_factory=dict)
    fee_types: Mapping[str, str | None] | None = None
    cache: dict[tuple[str, float], "OptionFees"] = field(
        default_factory=dict, compare=False, repr=False
    )
    # Step 2 C (D-1.20): the state layer's rows for the not_found fallback; None
    # gives no fallback (every not_found part stays missing).
    state_rows: FeeRows | None = None


def fee_context(
    parcels: pa.Table,
    rows: FeeRows | None,
    erc_per_unit: Mapping[tuple[str, str], float] | None = None,
    fee_types: Mapping[str, str | None] | None = None,
    state_rows: FeeRows | None = None,
) -> FeeContext:
    """Return the FeeContext of the parcels (county_fips, place_geoid columns): one
    dictionary encode, once per run. state_rows (the whole state layer) turns on the
    not_found fallback."""
    n = parcels.num_rows
    fips = pc.fill_null(pc.cast(parcels.column("county_fips"), pa.string()), "")
    place = pc.cast(parcels.column("place_geoid"), pa.string())
    no_place = pc.is_null(place)
    # Place codes are digits: "\x1f" cannot occur; "\x1e" marks a NULL place.
    key = pc.binary_join_element_wise(
        fips, pc.if_else(no_place, "\x1e", pc.fill_null(place, "")), "\x1f"
    ).combine_chunks()
    if n == 0:
        return FeeContext(
            rows, np.zeros(0, np.int64), (), erc_per_unit or {}, fee_types,
            state_rows=state_rows,
        )  # fmt: skip
    enc = key.dictionary_encode()
    areas = tuple(
        (a, None if b == "\x1e" else b)
        for a, b in (str(v).split("\x1f") for v in enc.dictionary.to_pylist())
    )
    area = np.asarray(enc.indices.to_numpy(zero_copy_only=False), dtype=np.int64)
    return FeeContext(rows, area, areas, erc_per_unit or {}, fee_types,
                      state_rows=state_rows)  # fmt: skip


@dataclass(frozen=True)
class OptionFees:
    """One option's fees per parcel, in parcel order.

    per_unit is known_sum per dwelling unit (USD): the sum of the found parts, 0 where
    none is found; complete is True where no part is missing; missing[i] indexes
    missing_texts, the '; '-joined missing parts of a parcel ('' when complete).
    utility_* are the same for the water and sewer utility capital charges.
    """

    per_unit: Array
    complete: Array
    missing: Array
    missing_texts: tuple[str, ...]
    utility_per_unit: Array
    utility_complete: Array
    # Step 2 C (D-1.20): the not_found fallback per dwelling unit (0 where none), its
    # p10 and p90 (the Sobol range), and where it was used; complete is False there.
    estimate_per_unit: Array = field(default_factory=lambda: np.zeros(0))
    estimate_low: Array = field(default_factory=lambda: np.zeros(0))
    estimate_high: Array = field(default_factory=lambda: np.zeros(0))
    estimated: Array = field(default_factory=lambda: np.zeros(0, dtype=bool))


# A unit-size term of a found row, evaluated per parcel: ("sqft", amount, cap) is
# amount x min(sqft, cap) (cap inf when none stated); ("tier", lowers, amounts) is the
# amount of the tier holding sqft.
_Term = tuple[str, Any, Any]


@dataclass(frozen=True)
class _Group:
    known: float
    missing: tuple[str, ...]
    terms: tuple[_Term, ...]
    utility: float
    utility_missing: tuple[str, ...]
    utility_terms: tuple[_Term, ...]
    estimate: tuple[float, float, float] = (0.0, 0.0, 0.0)  # median, p10, p90 sums
    estimated: bool = False


_NUM = r"([\d,]+(?:\.\d+)?)"
_SQFT = r"\s*(?:sf|sq\.?\s*ft\.?|ft2|square feet)"
_CAP = re.compile(r"cap(?:ped at)?\s+" + _NUM + _SQFT, re.IGNORECASE)
_LESS = re.compile(r"(?:less than|<)\s*" + _NUM + _SQFT + r"\s*\$" + _NUM, re.I)
_RANGE = re.compile(_NUM + r"\s*(?:to|-)\s*" + _NUM + _SQFT + r"\s*\$" + _NUM, re.I)
_MORE = re.compile(
    _NUM + _SQFT + r"\s*(?:or|and)\s*(?:greater|more|over)\s*\$" + _NUM, re.I
)


def _num(text: str) -> float:
    return float(text.replace(",", ""))


def sqft_cap(tiers: str) -> float | None:
    """Return the floor area cap per unit a per-sq-ft row's tiers text states (e.g.
    "residential cap 4,500 ft2"), or None."""
    hit = _CAP.search(tiers)
    return _num(hit.group(1)) if hit else None


def sqft_tiers(tiers: str) -> list[tuple[float, float]] | None:
    """Return [(lower sq ft bound, amount)] sorted, from a tiers text whose tiers are
    unit sizes ("Less than 1,500 sf $968; 1,500 to 2,499 sf $1,183; 2,500 sf or
    greater $1,329"), or None when the text has no contiguous sq ft tiers starting at
    0. Parenthesised later-year amounts are ignored. Tier i covers [lower_i,
    lower_i+1)."""
    text = re.sub(r"\([^)]*\)", "", tiers)
    found: list[tuple[float, float, float | None]] = []  # (lower, amount, top)
    for part in text.split(";"):
        if m := _LESS.search(part):
            found.append((0.0, _num(m.group(2)), _num(m.group(1)) - 1.0))
        elif m := _RANGE.search(part):
            found.append((_num(m.group(1)), _num(m.group(3)), _num(m.group(2))))
        elif m := _MORE.search(part):
            found.append((_num(m.group(1)), _num(m.group(2)), None))
    if len(found) < 2:
        return None
    found.sort()
    if found[0][0] != 0.0 or found[-1][2] is not None:
        return None
    for (_, _, top), (lower, _, _) in zip(found, found[1:], strict=False):
        if top is None or top + 1.0 != lower:
            return None
    return [(lower, amount) for lower, amount, _ in found]


def _part_value(
    basis: str, amount: float, tiers: str, sqft_ok: bool, erc: float | None
) -> tuple[float | _Term | None, str]:
    """Return a found row's amount per dwelling unit, its unit-size term (per sq ft
    and tiered rows, evaluated per parcel by resolve), or (None, why not). sqft_ok
    False is a parcel with no positive unit sq ft."""
    if basis == "per_unit":
        return amount, ""
    if basis == "per_erc":
        if erc is None:
            return None, "ERC per unit NOT FOUND"
        return amount * erc, ""
    if basis == "per_sqft":
        if not sqft_ok:
            return None, "unit sq ft NOT FOUND"
        cap = sqft_cap(tiers)
        return ("sqft", amount, math.inf if cap is None else cap), ""
    if basis == "tiered":
        table = sqft_tiers(tiers)
        if table is None:
            return None, "tier variable is not unit sq ft (not parsed)"
        if not sqft_ok:
            return None, "unit sq ft NOT FOUND"
        return (
            "tier",
            np.array([x[0] for x in table]),
            np.array([x[1] for x in table]),
        ), ""
    return None, f"basis {basis or 'none'} unknown"


def _term(term: _Term, sqft: Array) -> Array:
    """Return a unit-size term per parcel of sqft (all positive)."""
    kind, a, b = term
    if kind == "sqft":
        return np.asarray(a * np.minimum(sqft, b), dtype=np.float64)
    return np.asarray(b[np.searchsorted(a, sqft, side="right") - 1], dtype=np.float64)


def state_fallback(
    rows: FeeRows | None,
    option: str,
    fee_type: str | None,
    sqft: float,
    erc: Mapping[tuple[str, str], float],
) -> dict[str, Fallback]:
    """Return category -> Fallback over the found impact-fee rows of the state layer
    of fee_type, each row's amount per dwelling unit at sqft per unit (rows whose
    amount needs what is NOT FOUND are left out); only categories with found rows
    from MIN_FALLBACK_COUNTIES counties or more."""
    if rows is None or fee_type is None:
        return {}
    ok = math.isfinite(sqft) and sqft > 0
    vals: dict[str, list[tuple[float, str]]] = {}
    for i in range(len(rows.status)):
        cat = rows.category[i]
        if (rows.status[i] != "found" or cat in UTILITY_CATEGORIES
                or rows.housing_type[i] != fee_type
                or rows.applies_in[i] == "not_stated"
                or math.isnan(rows.amount[i])):  # fmt: skip
            continue
        v, _ = _part_value(rows.basis[i], rows.amount[i], rows.tiers[i], ok,
                           erc.get((option, cat)))  # fmt: skip
        if v is None:
            continue
        if isinstance(v, tuple):
            v = float(_term(v, np.array([sqft]))[0])
        vals.setdefault(cat, []).append((float(v), rows.county_fips[i]))
    out = {}
    for cat, xs in sorted(vals.items()):
        counties = len({c for _, c in xs})
        if counties < MIN_FALLBACK_COUNTIES:
            continue
        a = np.array([v for v, _ in xs])
        p10, med, p90 = (float(x) for x in np.percentile(a, [10, 50, 90]))
        out[cat] = Fallback(med, p10, p90, len(xs), counties)
    return out


def state_total_fallback(
    rows: FeeRows | None,
    option: str,
    fee_type: str | None,
    sqft: float,
    erc: Mapping[tuple[str, str], float],
) -> Fallback | None:
    """Return the state fallback of a county with no impact-fee row (team lead
    2026-12-03): the median, p10 and p90 of the counties' unincorporated per-unit
    totals of fee_type at sqft per unit (found countywide and unincorporated rows,
    utilities apart; a row whose amount needs what is NOT FOUND is left out); None
    with fewer than MIN_FALLBACK_COUNTIES counties."""
    if rows is None or fee_type is None:
        return None
    ok = math.isfinite(sqft) and sqft > 0
    totals: dict[str, float] = {}
    for i in range(len(rows.status)):
        if (rows.status[i] != "found" or rows.category[i] in UTILITY_CATEGORIES
                or rows.housing_type[i] != fee_type
                or rows.applies_in[i] not in ("countywide", "unincorporated")
                or math.isnan(rows.amount[i])):  # fmt: skip
            continue
        v, _ = _part_value(rows.basis[i], rows.amount[i], rows.tiers[i], ok,
                           erc.get((option, rows.category[i])))  # fmt: skip
        if v is None:
            continue
        if isinstance(v, tuple):
            v = float(_term(v, np.array([sqft]))[0])
        totals[rows.county_fips[i]] = totals.get(rows.county_fips[i], 0.0) + float(v)
    if len(totals) < MIN_FALLBACK_COUNTIES:
        return None
    a = np.array(sorted(totals.values()))
    p10, med, p90 = (float(x) for x in np.percentile(a, [10, 50, 90]))
    return Fallback(med, p10, p90, len(a), len(a))


def _resolve_group(
    rows: FeeRows | None,
    fips: str,
    place: str | None,
    option: str,
    fee_type: str | None,
    sqft_ok: bool,
    erc: Mapping[tuple[str, str], float],
    fallback: Mapping[str, Fallback] | None = None,
    total: Fallback | None = None,
) -> _Group:
    """Return the per-unit fees of one area and option (D-1.20 stacking), with the
    unit-size terms left for resolve; sqft_ok False: parcels with no unit sq ft."""
    if place is None:
        why = ("no place code, so city or unincorporated is unknown",)
        return _Group(0.0, why, (), 0.0, why, ())
    if rows is None:
        return _Group(0.0, (NO_DATA,), (), 0.0, (NO_DATA,), ())
    city = place != ""
    hit = [
        i
        for i in range(len(rows.status))
        if rows.county_fips[i] == fips
        and (
            rows.applies_in[i] in ("countywide", "not_stated")
            or (rows.applies_in[i] == "unincorporated" and not city)
            or (rows.applies_in[i] == "city" and city and rows.place_geoid[i] == place)
        )
    ]
    if not hit:
        why = ("no impact fee row for this county or place",)
        county_rows = any(c == fips for c in rows.county_fips)
        if total is not None and not county_rows:
            # team lead 2026-12-03: a county with no row takes the state median
            # of the county totals (module docstring), labelled, presence unknown
            text = (
                f"no impact fee row for this county: state median of county totals "
                f"estimate ${total.median:,.0f} per unit (p10 ${total.p10:,.0f} to "
                f"p90 ${total.p90:,.0f}, {total.counties} counties); presence unknown"
            )
            return _Group(0.0, (text,), (), 0.0, why, (),
                          (total.median, total.p10, total.p90), True)  # fmt: skip
        return _Group(0.0, why, (), 0.0, why, ())
    out: dict[bool, list[Any]] = {False: [0.0, [], []], True: [0.0, [], []]}
    own = "city" if city else "unincorporated"
    if not any(
        rows.applies_in[i] == own and rows.category[i] not in UTILITY_CATEGORIES
        for i in hit
    ):
        out[False][1].append(f"{own} impact fees not researched")
    est = [0.0, 0.0, 0.0]
    estimated = False
    parts: dict[tuple[str, str], list[int]] = {}
    for i in hit:
        parts.setdefault((rows.jurisdiction[i], rows.category[i]), []).append(i)
    if not any(cat in UTILITY_CATEGORIES for _, cat in parts):
        out[True][1].append("no water or sewer row for this area")
    for (jur, cat), idx in sorted(parts.items()):
        acc = out[cat in UTILITY_CATEGORIES]
        name = f"{jur} {cat}"
        if any(rows.applies_in[i] == "not_stated" for i in idx):
            acc[1].append(f"{name}: area not stated")
            continue
        if fee_type is None:
            acc[1].append(f"{name}: housing type NOT FOUND for {option}")
            continue
        mine = [i for i in idx if rows.housing_type[i] == fee_type]
        if not mine:
            acc[1].append(f"{name}: no {fee_type} row")
            continue
        if len(mine) > 1:
            acc[1].append(f"{name}: more than one {fee_type} row")
            continue
        i = mine[0]
        status = rows.status[i]
        if status == "none_levied":
            continue  # 0 from a quoted official sentence (manifest status rules)
        fb = (fallback or {}).get(cat) if status == "not_found" else None
        if fb is not None and cat not in UTILITY_CATEGORIES:
            est = [est[0] + fb.median, est[1] + fb.p10, est[2] + fb.p90]
            estimated = True
            acc[1].append(
                f"{name}: not_found, state median estimate ${fb.median:,.0f} per unit "
                f"(p10 ${fb.p10:,.0f} to p90 ${fb.p90:,.0f}, {fb.rows} rows of "
                f"{fb.counties} counties); presence unknown"
            )
            continue
        if status != "found":
            acc[1].append(f"{name}: {status or 'no status'}")
            continue
        if math.isnan(rows.amount[i]):
            acc[1].append(f"{name}: found, no amount")
            continue
        value, reason = _part_value(
            rows.basis[i],
            rows.amount[i],
            rows.tiers[i],
            sqft_ok,
            erc.get((option, cat)),
        )
        if value is None:
            acc[1].append(f"{name}: {reason}")
        elif isinstance(value, tuple):
            acc[2].append(value)
        else:
            acc[0] += value
    imp, util = out[False], out[True]
    return _Group(
        imp[0], tuple(imp[1]), tuple(imp[2]), util[0], tuple(util[1]), tuple(util[2]),
        (est[0], est[1], est[2]), estimated,
    )  # fmt: skip


def resolve(ctx: FeeContext, option: str, unit_sqft: float | Array) -> OptionFees:
    """Return the fees of option on every parcel of ctx, unit_sqft the sq ft per unit
    the pro forma uses for it (one number or one per parcel). Each area is resolved
    twice at most (parcels with and without a positive unit sq ft), then gathered;
    per sq ft and tiered parts are evaluated as numpy terms over the area's parcels.
    No loop over parcels."""
    if np.ndim(unit_sqft) == 0:
        key = (option, float(unit_sqft))
        hit = ctx.cache.get(key)
        if hit is None:
            hit = ctx.cache[key] = _resolve(ctx, option, unit_sqft)
        return hit
    return _resolve(ctx, option, unit_sqft)


def _resolve(ctx: FeeContext, option: str, unit_sqft: float | Array) -> OptionFees:
    fee_type = (
        ctx.fee_types[option]
        if ctx.fee_types is not None and option in ctx.fee_types
        else spec(option).fee_housing_type
    )
    n = ctx.area.size
    sq = np.broadcast_to(np.asarray(unit_sqft, dtype=np.float64), (n,))
    bad = ~(sq > 0)  # NaN too
    fallback: dict[str, Fallback] = {}
    total: Fallback | None = None
    if ctx.state_rows is not None:
        # one unit size for the state median: the option's, or the median of the
        # parcels' positive sizes when it varies by parcel (estimate)
        pos = sq[sq > 0]
        one = float(np.median(pos)) if pos.size else math.nan
        fallback = state_fallback(ctx.state_rows, option, fee_type, one,
                                  ctx.erc_per_unit)  # fmt: skip
        total = state_total_fallback(ctx.state_rows, option, fee_type, one,
                                     ctx.erc_per_unit)  # fmt: skip
    groups = [
        _resolve_group(ctx.rows, fips, place, option, fee_type, ok, ctx.erc_per_unit,
                       fallback, total)
        for fips, place in ctx.areas
        for ok in (True, False)
    ]  # fmt: skip
    at = ctx.area * 2 + bad
    known = np.array([g.known for g in groups] or [0.0])[at]
    util = np.array([g.utility for g in groups] or [0.0])[at]
    for a in range(len(ctx.areas)):
        g = groups[2 * a]
        if g.terms or g.utility_terms:
            idx = np.flatnonzero(at == 2 * a)
            s = sq[idx]
            for term in g.terms:
                known[idx] += _term(term, s)
            for term in g.utility_terms:
                util[idx] += _term(term, s)
    complete = np.array([not g.missing for g in groups] or [False])
    util_complete = np.array([not g.utility_missing for g in groups] or [False])
    texts_of = ["; ".join(g.missing) for g in groups]
    texts = tuple(dict.fromkeys(texts_of))
    code = np.array([texts.index(t) for t in texts_of] or [0], dtype=np.int32)
    est = np.array([g.estimate for g in groups] or [(0.0, 0.0, 0.0)])[at]
    out = OptionFees(
        per_unit=known,
        complete=complete[at],
        missing=code[at],
        missing_texts=texts or ("",),
        utility_per_unit=util,
        utility_complete=util_complete[at],
        estimate_per_unit=np.ascontiguousarray(est[:, 0]),
        estimate_low=np.ascontiguousarray(est[:, 1]),
        estimate_high=np.ascontiguousarray(est[:, 2]),
        estimated=np.array([g.estimated for g in groups] or [False])[at],
    )
    for array in (out.per_unit, out.complete, out.missing, out.utility_per_unit,
                  out.estimate_per_unit, out.estimate_low, out.estimate_high,
                  out.estimated):  # fmt: skip
        array.flags.writeable = False
    out.utility_complete.flags.writeable = False
    return out
