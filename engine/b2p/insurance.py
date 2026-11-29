"""This module turns the insurance layers into the annual insurance cost per unit.

Flood is the NFIP average annual policy cost per insured unit per county and
occupancy group (OpenFEMA NFIP Redacted Policies v3, layer nfip-policies); wind is the
OIR average homeowners premium including wind per county (layer oir-premiums, fetch
only). Session V14b made it (D-1.18): insurance is an annual operating cost that lowers
net operating income, never a development cost.
"""

import datetime as dt
import math
from collections.abc import Mapping, Sequence, Set
from dataclasses import dataclass
from typing import Any, NamedTuple

import numpy as np
import numpy.typing as npt

from b2p.options import spec

Array = npt.NDArray[Any]

# D-1.18: until a part is wired its output says so.
NOT_MODELED = "insurance: not modeled"
WIND_NOT_FOUND = "wind insurance: NOT FOUND"
FLOOD_NOT_FOUND = "flood insurance: NOT FOUND"
# occupancyType and policyCount, NFIP Redacted Policies v3 data dictionary
# (https://www.fema.gov/openfema-data-page/nfip-redacted-policies-v3 and
# https://www.fema.gov/api/open/v1/OpenFemaDataSetFields, dataset NfipPolicies v3,
# fields occupancyType and policyCount, read 2026-11-09): 1 single family residence,
# 11 single-family residential building (Risk Rating 2.0); 15 a residential condo
# association (RCBAP) building, whose policyCount is its insured units; 16 a single
# residential unit within a multi-unit building. Codes 2, 12 (2 to 4 units) and 3, 13
# (5 or more units) insure a whole building as one policy (policyCount 1), so their
# cost is not a per-unit cost and they are not used (team lead, gate round 1,
# 2026-11-09). Mobile homes (14, 17) and non-residential codes are not used.
SINGLE_FAMILY_CODES: tuple[int, ...] = (1, 11)
MULTI_UNIT_CODES: tuple[int, ...] = (15, 16)
GROUPS: tuple[str, ...] = ("single_family", "multi_unit")
# The option -> NFIP group mapping (V14b): one-unit options (ADU, townhouse and V11e
# single_family_detached: BPS class
# 1-unit or none) read single-family rows; 2-unit, 3-4 unit and 5+ unit options read
# the unit-level multi-unit rows, codes 15 and 16 (a PROXY for apartments).
FLOOD_FORMULA = (
    "flood per unit = sum(policyCost) / sum(policyCount) over the county's NFIP "
    "policies in force on the as-of date that took effect in the 365 days before it "
    "(policyEffectiveDate in (as_of - 365 d, as_of], policyTerminationDate > as_of), "
    "per occupancy group"
)
WIND_FORMULA = (
    "wind per unit = OIR average homeowners premium including wind per county x "
    "wind_insurance_multiplier"
)
NOI_FORMULA = (
    "rent_cap value = (units x rent x 12 x (1 + premium) x (1 - vacancy) x (1 - "
    "operating_expense_share) - units x (flood + wind_insurance_multiplier x wind)) "
    "/ (cap + millage / 1000 x just / market); for_sale value is not reduced (the "
    "owner pays), insurance is still reported"
)
FEMA_NOTICE = (
    "This product uses the Federal Emergency Management Agency's OpenFEMA API, but is "
    "not endorsed by FEMA. The Federal Government or FEMA cannot vouch for the data or "
    "analyses derived from these data after the data have been retrieved from the "
    "Agency's website(s)."
)
NFIP_SOURCE = (
    "OpenFEMA FIMA NFIP Redacted Policies v3, https://www.fema.gov/api/open/v3/"
    "NfipPolicies (data dictionary https://www.fema.gov/openfema-data-page/"
    "nfip-redacted-policies-v3, read 2026-11-09), layer nfip-policies"
)
OIR_SOURCE = (
    "Florida OIR Property Insurance Stability Report, July 1, 2026, table 'Average "
    "Premiums Charged for Homeowners and Condominium Unit Owners', printed pages 19 "
    "to 21 (MIR data as of March 31, 2026), https://floir.gov/docs-sf/default-source/"
    "property-and-casualty/stability-unit-reports/july-2026-isu-report.pdf, layer "
    "oir-premiums (fetch-only)"
)


def group_of(option: str) -> str:
    """Return the NFIP occupancy group of an option (GROUPS)."""
    cls = spec(option).bps_class
    return "single_family" if cls in (None, "1-unit") else "multi_unit"


class GroupStat(NamedTuple):
    """One county x group NFIP aggregate: rows, sum of policyCost and policyCount
    (units)."""

    rows: int
    cost: float
    units: float

    @property
    def per_unit(self) -> float:
        """sum(policyCost) / sum(policyCount); NaN when no unit is counted."""
        return self.cost / self.units if self.units > 0 else float("nan")


def nfip_stats(
    rows: Mapping[str, Array], as_of: dt.date
) -> dict[str, dict[str, GroupStat]]:
    """Return per county FIPS (the first five censusGeoid characters) and group the
    NFIP aggregate of the window rule: effective in (as_of - 365 d, as_of] and
    terminating after as_of. Rows with a null cost, count, code or date are left out;
    a negative cost or count is refused (no such row in the dictionary's terms)."""
    geoid = np.asarray(rows["census_geoid"], dtype=object)
    code = np.asarray(rows["occupancy_type"], dtype=np.float64)
    cost = np.asarray(rows["policy_cost"], dtype=np.float64)
    count = np.asarray(rows["policy_count"], dtype=np.float64)
    eff = np.asarray(rows["policy_effective_date"], dtype="datetime64[D]")
    end = np.asarray(rows["policy_termination_date"], dtype="datetime64[D]")
    day = np.datetime64(as_of, "D")
    start = day - np.timedelta64(365, "D")
    ok = np.isfinite(code) & np.isfinite(cost) & np.isfinite(count)
    ok &= ~np.isnat(eff) & ~np.isnat(end)
    if ((cost < 0) | (count < 0))[ok].any():
        raise ValueError("an NFIP row has a negative policy cost or count")
    with np.errstate(invalid="ignore"):
        ok &= (eff > start) & (eff <= day) & (end > day)
    out: dict[str, dict[str, GroupStat]] = {}
    county = np.array([str(g)[:5] for g in geoid], dtype=object)
    for group, codes in zip(
        GROUPS, (SINGLE_FAMILY_CODES, MULTI_UNIT_CODES), strict=True
    ):
        on = ok & np.isin(code, codes)
        for f in sorted(set(county[on])):
            m = on & (county == f)
            out.setdefault(f, {})[group] = GroupStat(
                int(np.count_nonzero(m)), float(cost[m].sum()), float(count[m].sum())
            )
    return out


@dataclass(frozen=True)
class InsuranceInputs:
    """The run's insurance inputs: NFIP aggregates per county and group (None: no
    nfip-policies layer), the as-of date, and OIR premium per county (None: no
    oir-premiums layer, wind NOT FOUND)."""

    nfip: dict[str, dict[str, GroupStat]] | None
    as_of: dt.date | None
    wind: dict[str, float] | None

    def report(self, w0: float) -> dict[str, Any]:
        """Return run.json's insurance block."""
        flood: Any = FLOOD_NOT_FOUND
        if self.nfip is not None:
            flood = {
                f: {
                    g: {"rows": s.rows, "policy_cost_sum": s.cost,
                        "policy_count_sum": s.units,
                        "per_unit_annual_usd": (s.per_unit if s.units > 0 else None)}
                    for g, s in groups.items()
                }
                for f, groups in sorted(self.nfip.items())
            }  # fmt: skip
        return {
            "version": "V14b-D-1.18",
            "source": insurance_source(self),
            "noi_formula": NOI_FORMULA,
            "flood_formula": FLOOD_FORMULA,
            "wind_formula": WIND_FORMULA,
            "flood_source": NFIP_SOURCE,
            "flood_notice": FEMA_NOTICE,
            "flood_as_of": None if self.as_of is None else self.as_of.isoformat(),
            "flood_groups": {
                "single_family": list(SINGLE_FAMILY_CODES),
                "multi_unit": list(MULTI_UNIT_CODES),
                "option_group": "1-unit and ADU options read single_family; 2-unit, "
                "3-4 unit and 5+ unit options read multi_unit (PROXY)",
            },
            "flood": flood,
            "flood_label": (
                "estimate: NFIP covers only insured buildings (selection bias); "
                "PROXY where used for apartment options"
            ),
            "wind": WIND_NOT_FOUND if self.wind is None else "oir-premiums",
            "wind_source": None if self.wind is None else OIR_SOURCE,
            "wind_label": (
                WIND_NOT_FOUND
                if self.wind is None
                else "PROXY estimate: homeowners premium per dwelling, every option"
            ),  # fmt: skip
            "wind_insurance_multiplier": w0,
            "operating_expense_share": "excluding insurance (TL9); whether Terner's "
            "0.30 includes insurance is NOT FOUND (N7)",
        }


def not_found_parts(
    ins: "InsuranceInputs | None", fips: Sequence[str]
) -> dict[str, list[str]]:
    """Return county fips -> the NOT FOUND insurance parts of a wired source (Step 2
    session C, the V14b follow-up): the flood groups with no NFIP value and a missing
    OIR row. Every parcel of such a county and group is not computed (V20-overlap);
    this names why. Counties with every part found are left out."""
    out: dict[str, list[str]] = {}
    if ins is None:
        return out
    for f in sorted(set(fips)):
        parts = []
        if ins.nfip is not None:
            for g in GROUPS:
                if not math.isfinite(ins.nfip.get(f, {}).get(g, GroupStat(0, 0, 0))
                                     .per_unit):  # fmt: skip
                    parts.append(
                        f"flood insurance NOT FOUND: no NFIP policy for {g} options "
                        "in this county; those options are not computed"
                    )
        if ins.wind is not None and not math.isfinite(ins.wind.get(f, math.nan)):
            parts.append(
                "wind insurance NOT FOUND: no OIR premium row for this county; every "
                "option is not computed"
            )
        if parts:
            out[f] = parts
    return out


def insurance_source(ins: "InsuranceInputs | None") -> str:
    """Return the INSURANCE_SOURCE text of a run (D-1.18)."""
    if ins is None or (ins.nfip is None and ins.wind is None):
        return NOT_MODELED
    flood = (
        FLOOD_NOT_FOUND if ins.nfip is None
        else f"flood: nfip-policies (OpenFEMA NFIP v3), as of {ins.as_of}"
    )  # fmt: skip
    wind = WIND_NOT_FOUND if ins.wind is None else "wind: oir-premiums (OIR, PROXY)"
    return f"{flood}; {wind}"


class InsuranceTerms(NamedTuple):
    """Per parcel annual insurance per unit of one option (USD): flood (NFIP, NaN
    where NOT FOUND), wind (OIR at multiplier 1, NaN where NOT FOUND), and proxy, True
    where an input of the option is a PROXY (wind used, or NFIP for apartments)."""

    flood: Array
    wind: Array
    proxy: Array
    # flood and wind with NaN as 0, made once per option by per_parcel (None: finite
    # makes them on each call); review round 2 of V14b, speed only.
    flood_finite: Array | None = None
    wind_finite: Array | None = None
    # V20-overlap (lead): False where a wired source (nfip-policies, oir-premiums)
    # has no value for the parcel's county and group, so its part is NOT FOUND and
    # the pro forma leaves the option not computed instead of counting it $0. A
    # source not wired at all is the run-level stamp of insurance_source. None: every
    # parcel found (terms made before V20-overlap).
    found: Array | None = None

    def finite(self) -> tuple[Array, Array]:
        """Return (flood, wind) as float64 with every NaN part counted 0."""
        if self.flood_finite is not None and self.wind_finite is not None:
            return self.flood_finite, self.wind_finite
        return _finite(self.flood), _finite(self.wind)


def _finite(values: Array) -> Array:
    """Return values as float64 with each non-finite value 0."""
    a = np.asarray(values, dtype=np.float64)
    return np.where(np.isfinite(a), a, 0.0)


def per_parcel(
    ins: InsuranceInputs | None, county_fips: Any, options: Sequence[str]
) -> dict[str, InsuranceTerms] | None:
    """Return each option's InsuranceTerms per parcel, or None when no part is wired
    (insurance: not modeled; the pro forma then runs bit for bit as before V14b)."""
    if ins is None or (ins.nfip is None and ins.wind is None):
        return None
    # Fixed-width text sorts about 2x faster than Python str objects (perf round 3,
    # speed only): the same str(f) per parcel, the same code-point order and inverse.
    names, inverse = np.unique(np.asarray(county_fips, dtype=str), return_inverse=True)
    names = names.astype(object)
    inverse = inverse.reshape(-1)

    def lookup(values: list[float]) -> Array:
        return np.asarray(values, dtype=np.float64)[inverse]

    wind = lookup(
        [np.nan if ins.wind is None else ins.wind.get(f, np.nan) for f in names]
    )
    flood_of: dict[str, Array] = {}
    for group in GROUPS:
        flood_of[group] = lookup(
            [
                np.nan if ins.nfip is None
                else ins.nfip.get(f, {}).get(group, GroupStat(0, 0.0, 0.0)).per_unit
                for f in names
            ]
        )  # fmt: skip
    n_parcels = len(inverse)
    wind_ok = np.ones(n_parcels, dtype=bool) if ins.wind is None else np.isfinite(wind)
    wind_used = np.isfinite(wind) & (wind > 0)
    wind0 = _finite(wind)
    flood0 = {g: _finite(a) for g, a in flood_of.items()}
    out = {}
    for o in options:
        g = group_of(o)
        flood = flood_of[g]
        proxy = wind_used | (np.isfinite(flood) & (g == "multi_unit"))
        found = wind_ok & (np.isfinite(flood) if ins.nfip is not None else True)
        out[o] = InsuranceTerms(flood, wind, proxy, flood0[g], wind0, found)
    return out


NFIP_VIEW = "nfip_policies"
OIR_VIEW = "oir_premiums"


def read_insurance(
    con: Any, fips: Sequence[str], hidden: Set[str] = frozenset()
) -> InsuranceInputs:
    """Return the run's InsuranceInputs from the store views (absent view: that part
    NOT FOUND). fips are the run's counties (the OIR rows of others are skipped).
    hidden (V25b) names views a layer-variant run turned off; they read as absent."""
    views = {
        str(r[0])
        for r in con.sql(
            "SELECT view_name FROM duckdb_views() WHERE NOT internal"
        ).fetchall()
    } - set(hidden)
    nfip = as_of = None
    if NFIP_VIEW in views:
        raw = con.sql(
            "SELECT census_geoid, occupancy_type, policy_cost, policy_count, "
            "policy_effective_date, policy_termination_date, as_of FROM nfip_policies"
        ).fetchnumpy()
        cols = {k: _plain(v) for k, v in raw.items()}
        days = {
            d for d in np.asarray(cols["as_of"], "datetime64[D]") if not np.isnat(d)
        }
        if len(days) > 1:
            raise ValueError("nfip-policies rows carry more than one as-of date")
        if days:
            as_of = dt.date.fromisoformat(str(next(iter(days))))
            nfip = nfip_stats(cols, as_of)
    wind = None
    if OIR_VIEW in views:
        from b2p.store import COUNTY_FIPS

        got = con.sql("SELECT co_no, ho_avg_incl_wind FROM oir_premiums").fetchall()
        wanted = set(fips)
        wind = {
            COUNTY_FIPS[int(c)]: float(v)
            for c, v in got
            if v is not None and COUNTY_FIPS.get(int(c)) in wanted
        }
    return InsuranceInputs(nfip=nfip, as_of=as_of, wind=wind)


def _plain(values: Any) -> Array:
    """Return a fetchnumpy column with masked values as NaN, NaT or None."""
    if isinstance(values, np.ma.MaskedArray):
        mask = np.ma.getmaskarray(values)
        kind = values.dtype.kind
        if kind in "iuf":
            out = np.asarray(values.data, dtype=np.float64).copy()
            out[mask] = np.nan
            return out
        if kind == "M":
            out = np.asarray(values.data, dtype="datetime64[D]").copy()
            out[mask] = np.datetime64("NaT")
            return out
        text = np.asarray(values.data, dtype=object).copy()
        text[mask] = None
        return text
    return np.asarray(values)
