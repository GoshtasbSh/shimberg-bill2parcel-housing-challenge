"""This module runs the pro forma step: value, cost, residual and feasibility.

Value capitalizes net rent at the cap rate plus the millage rate; cost adds hard and
soft cost, fees, parking and discretionary review; the break-even multipliers say how
far cost or rent must move for the residual to meet the threshold. Session 04 made it.
Session V12 takes the new-build rent premium per parcel from rents-acs (county B25111).
Session V13 takes the options from the registry (b2p.options) and the hard cost of every
unit option from the BPS county x class value per unit (b2p.hardcost, D-1.11), and the
fee of every option from the impact-fees layer per option and parcel (b2p.fees,
D-1.20): a missing fee part is flagged (fee_complete, fee_missing), never filled.
V13 WP3 (D-1.16): a unit option's floor is acquisition (just value x the qualified
sale / just value ratio, NOT FOUND today, so just value) plus the deed stamp tax on it
(the state pack rate, s.201.02(1)(a) F.S.) plus demolition on a built lot.
V14a (D-1.44, FI-15, A1-5a row 5): a for_sale option (the registry valuation) with
SDF recent-build data is valued as unit sq ft x price per sq ft (no cap rate, no
millage), its hard cost is the BPS 1-unit value per unit / unit_sqft_sf per sq ft,
and the rent value's tax load is millage / 1000 x (just / market).
V14b (D-1.17, D-1.19, A1-5a row 11): construction financing. loan = min(loan_to_cost x
cost_total, cap x value) with the 12 CFR 365 App. A cap per class (PROXY), carry = 0.5 x
rate x loan x (months + 2) / 12 (HUD MAP Guide 4430.G s.7.13.8 p.7-46), loan closing
taxes = loan x the state pack rate (FL s.201.08(1)(b) plus s.199.133(1)); residual =
value - (1 + margin) x cost_total - carry - loan taxes (carry and taxes outside k).
V14b (D-1.18, A1-5a): insurance is an annual operating cost: the rent_cap value is
(NOI - units x (flood + w x wind)) / denom (b2p.insurance), never a development cost;
the for_sale value is not reduced (the owner pays) but the insurance is reported.
"""

import weakref
from collections.abc import Mapping
from dataclasses import dataclass, field
from functools import cache
from typing import Any, NamedTuple, cast

import numpy as np
import numpy.typing as npt
import pyarrow as pa  # type: ignore[import-untyped]
import pyarrow.compute as pc  # type: ignore[import-untyped]

from b2p import states
from b2p.assumptions import AssumptionSet
from b2p.eligibility import PREMIUM_COLUMN, RENT_COLUMNS, existing_living_area
from b2p.envelope import ADU_SIZE_CAPS, adu_cap
from b2p.fees import NO_DATA, FeeContext, resolve
from b2p.insurance import NOT_MODELED, InsuranceTerms
from b2p.options import BUILD_OPTIONS, COST_GROUP_KEYS, spec
from b2p.scenario import default_assumptions, setting_values
from b2p.setaside import SetAside, blended_rent

Array = npt.NDArray[Any]

PRO_FORMA_OPTIONS: tuple[str, ...] = BUILD_OPTIONS  # the registry (b2p.options)
SIDES: tuple[str, ...] = ("today", "bill")
# Why a break-even multiplier has the value it has; clip_flag_* index this tuple.
CLIP_FLAGS: tuple[str, ...] = ("none", "clipped_low", "clipped_high", "not_computed")
_NONE, _LOW, _HIGH, _NOT = (np.int8(i) for i in range(len(CLIP_FLAGS)))
# V14b (D-1.18): the default insurance source text, until a run wires a layer
# (b2p.insurance.insurance_source gives the run's own text).
INSURANCE_SOURCE = NOT_MODELED
DEMOLITION_NOTE = "demolition cost not included"
# D-1.16: the county x use median qualified-sale / just value ratio needs the DOR
# sales data file (SDF), not in data; until a session fetches it the floor uses just
# value as is (ratio 1), flagged with this text in run.json, never a made-up ratio.
SALE_RATIO_NOT_FOUND = "sale/just ratio NOT FOUND, floor uses just value"
# V14a: the valuation path per parcel (ProForma.valuation codes index this tuple).
VALUATIONS: tuple[str, ...] = ("rent_cap", "for_sale")
FOR_SALE_FALLBACK = (
    "for-sale price NOT FOUND (no SDF recent-build cell): rent capitalisation, "
    "estimate (the pre-V14a path)"
)
ETR_NOT_FOUND = "just/market NOT FOUND: tax load millage / 1000 (pre-V14a)"
# V14b: the construction-months and loan-to-value-cap keys per BPS class (None: ADU).
_MONTHS_KEY: dict[str | None, str] = {
    None: "construction_months_1_unit",
    "1-unit": "construction_months_1_unit",
    "2-units": "construction_months_2_to_4_units",
    "3-4 units": "construction_months_2_to_4_units",
    "5+ units": "construction_months_5_plus_units",
}
_CAP_KEY: dict[str | None, str] = {
    None: "loan_to_value_cap_1_to_4_units",
    "1-unit": "loan_to_value_cap_1_to_4_units",
    "2-units": "loan_to_value_cap_1_to_4_units",
    "3-4 units": "loan_to_value_cap_1_to_4_units",
    "5+ units": "loan_to_value_cap_5_plus_units",
}
CARRY_FORMULA = "carry = 0.5 x interest_rate x loan x (construction_months + 2) / 12"
CARRY_SOURCE = (
    "HUD MAP Guide 4430.G s.7.13.8 p.7-46, "
    "https://www.hud.gov/sites/dfiles/OCHCO/documents/4430GHSGG.pdf (A1-5a row 11); "
    "one-half outstanding also 12 CFR 1026 App. D Part I para. A.1"
)
LOAN_FORMULA = "loan = min(loan_to_cost x cost_total, loan_to_value_cap x value)"
LOAN_CAP_SOURCE = (
    "12 CFR Part 365 Appendix A, Supervisory Loan-to-Value Limits (PROXY): "
    "construction 1- to 4-family residential 85 percent, multifamily 80 percent"
)


class Financing(NamedTuple):
    """One option's construction loan terms (V14b, D-1.17): ltc the loan-to-cost
    ratio, cap the loan-to-value cap of its class, alpha = 0.5 x (months + 2) / 12 (so
    carry = loan x alpha x rate), rate the loan interest rate, tau the loan closing
    taxes per dollar of loan (state pack). Floats in the pro forma; b2p.rdev passes
    per-option arrays (broadcast element for element)."""

    ltc: Any
    cap: Any
    alpha: Any
    rate: Any
    tau: Any

    @property
    def phi(self) -> Any:
        """Carry plus loan taxes per dollar of loan: alpha x rate + tau."""
        return self.alpha * self.rate + self.tau


def finance_terms(option: str, p: Mapping[str, float], tau: float) -> Financing:
    """Return the Financing of option from the pro forma parameters p (V14b): the
    construction months and loan-to-value cap of its BPS class (b2p.options)."""
    cls = spec(option).bps_class
    months = float(p[_MONTHS_KEY[cls]])
    return Financing(
        ltc=float(p["loan_to_cost"]),
        cap=float(p[_CAP_KEY[cls]]),
        alpha=0.5 * (months + 2.0) / 12.0,
        rate=float(p["interest_rate"]),
        tau=float(tau),
    )


class Financed(NamedTuple):
    """financed's result per parcel: the loan, whether the value cap binds, carry,
    loan taxes, residual and the numerators of the two break-even ratios."""

    loan: Array
    binding: Array
    carry: Array
    taxes: Array
    residual: Array
    num_cost: Array
    num_rent: Array


def financed(
    value: Array,
    hard: Array,
    other: Array,
    floor: Array,
    k: float,
    f: Financing,
    total: Array | None = None,
) -> Financed:
    """Return the financed residual of value against hard + other (V14b, D-1.17).

    loan = min(ltc x total, cap x value); residual = value - total x k - (carry +
    taxes). The residual is the larger of two lines (LTC binding: value - (k + phi
    ltc) total; cap binding: value (1 - phi cap) - k total), each linear in the cost
    and rent multipliers, so the cost break-even total is the larger of the two
    lines' crossings of the floor and the rent break-even multiplier the smaller:
    exact for the piecewise loan. b2p.rdev re-prices through this same function.
    total, when given, is hard + other already summed (the pro forma's cost_total).
    """
    if total is None:
        total = hard + other
    if np.ndim(f.ltc) == 0 and np.ndim(f.cap) == 0 and np.ndim(f.phi) == 0:
        return _financed_scalar(value, total, other, floor, k, f)
    by_cost = total * f.ltc
    by_value = value * f.cap
    loan = np.minimum(by_cost, by_value)
    carry = loan * (f.alpha * f.rate)
    taxes = loan * f.tau
    residual = value - total * k - (carry + taxes)
    phi = f.phi
    qa = k + phi * f.ltc
    pb = 1.0 - phi * f.cap
    t_a = (value - floor) / qa
    t_b = (value * pb - floor) / k
    num_cost = np.maximum(t_a, t_b) - other
    r_a = floor + total * qa
    # pb <= 0: the cap line never gains with rent, so only the LTC line can cross.
    with np.errstate(divide="ignore", invalid="ignore"):
        r_b = (floor + total * k) / pb
    num_rent = np.where(pb > 0.0, np.minimum(r_a, r_b), r_a)
    return Financed(
        loan, by_value < by_cost, carry, taxes, residual, num_cost, num_rent
    )


def _financed_scalar(
    value: Array, total: Array, other: Array, floor: Array, k: float, f: Financing
) -> Financed:
    """financed for one option's scalar loan terms (the pro forma's case): the same
    IEEE operations in the same order, written into reused buffers (fewer temporaries,
    review round 2 of V14b), so every result is bit for bit the general path's."""
    by_cost = total * f.ltc
    by_value = value * f.cap
    loan = np.minimum(by_cost, by_value)
    binding = np.less(by_value, by_cost)
    carry = loan * (f.alpha * f.rate)
    taxes = loan * f.tau
    tk = total * k
    residual = np.subtract(value, tk)
    np.subtract(residual, np.add(carry, taxes, out=by_cost), out=residual)
    phi = f.phi
    qa = k + phi * f.ltc
    pb = 1.0 - phi * f.cap
    num_cost = np.subtract(value, floor)
    num_cost /= qa
    t_b = np.multiply(value, pb, out=by_value)
    t_b -= floor
    t_b /= k
    np.maximum(num_cost, t_b, out=num_cost)
    num_cost -= other
    num_rent = np.multiply(total, qa, out=by_cost)
    np.add(floor, num_rent, out=num_rent)
    if pb > 0.0:  # pb <= 0: the cap line never gains with rent (see financed)
        r_b = np.add(floor, tk, out=tk)
        r_b /= pb
        np.minimum(num_rent, r_b, out=num_rent)
    return Financed(loan, binding, carry, taxes, residual, num_cost, num_rent)


def _loan_tax_rate() -> float:
    """Return the active state pack's loan taxes per dollar (NaN: NOT FOUND)."""
    return states.active().loan_tax_rate()


class ForSale(NamedTuple):
    """Per parcel D-1.44 inputs of a for_sale option (b2p.sales): price per sq ft and
    unit sq ft of the option's type, and the detached 1-unit sq ft the BPS value per
    unit is spread over (FI-15). NaN where NOT FOUND (that parcel keeps rent cap)."""

    price_sqft: Array
    sqft_sf: Array
    ref_sqft: Array


@dataclass(frozen=True)
class ProFormaSettings:
    """Values the UI settings panel may change; build them with from_assumptions.

    The provisional defaults (S04) live in the assumption set, never here.
    structured_parking picks the structured (True) or surface (False) cost per space.
    parking_not_found is the spaces per unit when the parking field has no value
    (reached only with not_found_as_missing_input off; on, eligibility already made
    the option missing_inputs). rent_bedrooms None takes bedrooms_adu and
    bedrooms_multi from the pro forma parameters. V13 (D-1.20) removed the ADU
    default fee setting: fees come from b2p.fees, never a default.
    """

    structured_parking: Mapping[str, bool]
    parking_not_found: float
    rent_bedrooms: Mapping[str, int] | None = None

    def __post_init__(self) -> None:
        missing = [o for o in PRO_FORMA_OPTIONS if o not in self.structured_parking]
        if missing:
            raise ValueError(f"structured_parking lacks options: {', '.join(missing)}")
        if not self.parking_not_found >= 0.0:
            raise ValueError("parking_not_found must not be negative")
        for option, rooms in (self.rent_bedrooms or {}).items():
            if not 0 <= rooms < len(RENT_COLUMNS):
                raise ValueError(f"rent bedrooms for {option} must be 0 to 4: {rooms}")

    @classmethod
    def from_assumptions(cls, s: AssumptionSet) -> "ProFormaSettings":
        """Return the settings the assumption set gives; raise ValueError on a gap."""
        v = setting_values(s)
        return cls(
            structured_parking={
                o: bool(v[f"structured_parking_{o}"]) for o in PRO_FORMA_OPTIONS
            },
            parking_not_found=cast(float, v["parking_not_found"]),
        )


@cache
def default_settings() -> ProFormaSettings:
    """Return the settings of the default assumption set (fl-2026q3.yaml), once."""
    return ProFormaSettings.from_assumptions(default_assumptions())


@dataclass(frozen=True)
class ProForma:
    """One option's pro forma per parcel, in parcel order (USD unless named otherwise).

    computed is False where an input is missing, units are 0 or cap rate plus millage
    is not positive; there every number is 0, feasible is False and both clip flags
    are not_computed. Break-even multipliers lie in [min_multiplier, max_multiplier].
    fee_complete is False where a fee part is missing (D-1.20); cost_fees then holds
    the known_sum only, and fee_missing[i] indexes fee_missing_texts, the missing
    parts ('' when complete). The option stays computed (team lead, 2026-11-08).
    """

    option: str
    side: str
    rent_column: str
    units: Array
    computed: Array
    parking_spaces: Array
    cost_hard_soft: Array
    cost_fees: Array
    cost_parking: Array
    cost_review: Array
    insurance: Array
    cost_total: Array
    value: Array
    residual: Array
    threshold: Array
    feasible: Array
    teardown: Array
    demolition_not_included: Array
    breakeven_cost_multiplier: Array
    breakeven_rent_multiplier: Array
    clip_flag_cost: Array
    clip_flag_rent: Array
    margin: float
    min_multiplier: float
    max_multiplier: float
    fee_complete: Array = field(default_factory=lambda: np.zeros(0, dtype=bool))
    fee_missing: Array = field(default_factory=lambda: np.zeros(0, dtype=np.int32))
    fee_missing_texts: tuple[str, ...] = ("",)
    insurance_source: str = INSURANCE_SOURCE
    # V14a (D-1.43): the local parking spaces per unit before the developer floor
    # r_dev (after the ADU cap and the NOT FOUND fill); the r_dev path re-prices it.
    parking_min_used: Array = field(default_factory=lambda: np.zeros(0))
    # V14a (D-1.44, ARCH-10): VALUATIONS code per parcel (0 rent_cap, 1 for_sale).
    valuation: Array = field(default_factory=lambda: np.zeros(0, dtype=np.int8))
    # V14b (D-1.17): the construction loan, carry and loan closing taxes per parcel,
    # whether the loan-to-value cap binds, and the option's loan terms.
    loan: Array = field(default_factory=lambda: np.zeros(0))
    carry: Array = field(default_factory=lambda: np.zeros(0))
    loan_taxes: Array = field(default_factory=lambda: np.zeros(0))
    loan_cap_binding: Array = field(default_factory=lambda: np.zeros(0, dtype=bool))
    financing: Financing = Financing(0.0, 0.0, 0.0, 0.0, 0.0)
    # V14b (D-1.18): insurance is the annual cost per parcel (USD per year); its
    # capitalised value deduction per parcel is insurance_value_flood + w x
    # insurance_value_wind (w = wind_multiplier; 0 on for_sale rows and without
    # insurance). insurance_proxy marks parcels whose insurance uses a PROXY.
    insurance_value_flood: Array = field(default_factory=lambda: np.zeros(0))
    insurance_value_wind: Array = field(default_factory=lambda: np.zeros(0))
    insurance_proxy: Array = field(default_factory=lambda: np.zeros(0, dtype=bool))
    # V20-overlap: False where the parcel's insurance input is NOT FOUND (the option
    # is then not computed, never priced at $0 insurance); empty without insurance.
    insurance_found: Array = field(default_factory=lambda: np.zeros(0, dtype=bool))
    wind_multiplier: float = 1.0


def _checked(params: Mapping[str, float]) -> dict[str, float]:
    """Return the pro forma parameters as floats; raise ValueError when out of range."""
    p = {key: float(value) for key, value in params.items()}
    at_least_zero = (
        "hard_cost_per_sqft",
        "hard_cost_scale_1_to_4_units",
        "hard_cost_scale_5_plus_units",
        "soft_cost_share",
        "builder_margin",
        "soft_cost_share_for_sale",
        "builder_margin_for_sale",
        "cap_rate",
        "demolition_cost_per_sqft",
        "parking_cost_surface_per_space",
        "parking_cost_structured_per_space",
        "review_cost_discretionary_usd",
        "interest_rate",
        "construction_months_1_unit",
        "construction_months_2_to_4_units",
        "construction_months_5_plus_units",
    )
    for key in at_least_zero:
        if not p[key] >= 0.0:
            raise ValueError(f"{key} must not be negative: {p[key]}")
    if "wind_insurance_multiplier" in p and not p["wind_insurance_multiplier"] >= 0:
        raise ValueError("wind_insurance_multiplier must not be negative")
    for key in (
        "loan_to_cost",
        "loan_to_value_cap_1_to_4_units",
        "loan_to_value_cap_5_plus_units",
    ):  # V14b: a loan share of cost or value
        if not 0.0 <= p[key] <= 1.0:
            raise ValueError(f"{key} must be from 0 to 1: {p[key]}")
    for key in ("vacancy_rate", "operating_expense_share"):
        if not 0.0 <= p[key] < 1.0:
            raise ValueError(f"{key} must be from 0 to below 1: {p[key]}")
    for key in ("bedrooms_adu", "bedrooms_multi"):
        if not (p[key].is_integer() and 0 <= p[key] < len(RENT_COLUMNS)):
            raise ValueError(f"{key} must be a whole number from 0 to 4: {p[key]}")
    if not p["rent_premium_new_build"] > -1.0:
        raise ValueError("rent_premium_new_build must be above -1")
    for key in ("unit_sqft_adu", "unit_sqft_multi", "breakeven_multiplier_min"):
        if not p[key] > 0.0:
            raise ValueError(f"{key} must be positive: {p[key]}")
    if not p["breakeven_multiplier_max"] > p["breakeven_multiplier_min"]:
        raise ValueError(
            "breakeven_multiplier_max must exceed breakeven_multiplier_min"
        )
    return p


def _column(parcels: pa.Table, name: str) -> Array:
    """Return the parcels' column name as a read-only float64 array, cast once per
    table: every option and side of a run reads the same few columns (review round 2
    of V14b, speed only; read-only, so no caller can change the shared copy)."""
    global _COLUMNS_SEEN
    held, cache = _COLUMNS_SEEN  # one atomic read: the pair always belongs together
    if held() is not parcels:
        cache = {}
        _COLUMNS_SEEN = (weakref.ref(parcels), cache)
    found = cache.get(name)
    if found is None:
        column = pc.cast(parcels.column(name), pa.float64())
        found = np.array(column.to_numpy(zero_copy_only=False), dtype=np.float64)
        found.setflags(write=False)
        cache[name] = found
    return found


def _no_table() -> None:
    return None


# _column's cast columns of the last parcels table, which is held by weak reference
# only; a run on another table swaps in a new pair, never edits this one's dict.
_COLUMNS_SEEN: tuple[Any, dict[str, Array]] = (_no_table, {})


def deed_stamp_rates(parcels: pa.Table) -> Array:
    """Return per parcel the deed stamp tax per dollar of consideration from the
    active state pack (b2p.states, D-1.16), by its county_fips; NaN where the county
    row is NOT FOUND or the parcel has no county. Without a county_fips column (test
    tables) every parcel gets the pack's base rate."""
    pack = states.active()
    n = parcels.num_rows
    if "county_fips" not in parcels.column_names:
        stamp = pack.deed_stamp_tax
        base = np.nan if stamp is None else stamp.rate_per_100_usd / 100.0
        return np.full(n, base)
    codes = pc.cast(parcels.column("county_fips"), pa.string()).combine_chunks()
    found = pc.dictionary_encode(codes)
    names = found.dictionary.to_pylist()
    rates = np.array([pack.deed_stamp_rate(f) for f in names] + [np.nan])
    index = pc.fill_null(found.indices, len(names)).to_numpy(zero_copy_only=False)
    out = np.asarray(rates[index], dtype=np.float64)
    # 2026-12-21: a county surtax (Florida s.201.031, Miami-Dade) is added on every
    # parcel of the county whose use code is not one the surtax is not due on.
    surtax = [pack.deed_stamp_surtax(f) for f in names]
    if any(rate for rate, _ in surtax):
        codes = (
            np.asarray(
                pc.fill_null(
                    pc.cast(parcels.column("use_code"), pa.string()), ""
                ).to_numpy(zero_copy_only=False),
                dtype=object,
            )
            if "use_code" in parcels.column_names
            else np.full(n, "", dtype=object)
        )
        for k, (rate, exempt) in enumerate(surtax):
            if rate:
                due = (index == k) & ~np.isin(codes, sorted(exempt))
                out[due] += rate
    return out


def _ratio(
    num: Array, den: Array, zero_over_zero: float, ok: Array, lo: float, hi: float
) -> tuple[Array, Array]:
    """Return num / den clipped to [lo, hi] and its CLIP_FLAGS code.

    den is never negative. Over den 0 the ratio is +inf for num > 0, -inf for num < 0
    and zero_over_zero for 0 / 0 (the limit the residual implies). Not ok rows get 0.
    """
    raw = np.where(num > 0, np.inf, -np.inf)
    raw[(num == 0) & (den == 0)] = zero_over_zero
    with np.errstate(over="ignore"):  # a tiny den gives inf, clipped to hi
        np.divide(num, den, out=raw, where=den > 0)
    flag = np.where(raw < lo, _LOW, np.where(raw > hi, _HIGH, _NONE)).astype(np.int8)
    flag[~ok] = _NOT
    out = np.where(ok, np.clip(raw, lo, hi), 0.0)
    return out, flag


# V14a: the public name b2p.rdev re-prices the break-even multipliers with.
breakeven_ratio = _ratio


def proforma(
    option: str,
    units: Array,
    fields: Mapping[str, Array],
    parcels: pa.Table,
    params: Mapping[str, float],
    side: str,
    settings: ProFormaSettings | None = None,
    living: Array | None = None,
    hard_unit: Array | None = None,
    fee_ctx: FeeContext | None = None,
    deed_rate: Array | None = None,
    sale_ratio: Array | None = None,
    r_dev: float | None = None,
    for_sale: ForSale | None = None,
    just_over_market: Array | None = None,
    loan_tax_rate: float | None = None,
    insurance: InsuranceTerms | None = None,
    set_aside: SetAside | None = None,
) -> ProForma:
    """Return the pro forma of one option on each parcel for one side (today or bill).

    fields is that side of a resolved scenario; units come from the envelope. The ADU
    threshold is 0; a unit option's (V13 D-1.16) is acquisition plus the deed stamp
    tax on it plus demolition on a built lot: acquisition = just value x sale_ratio
    (the county x use qualified-sale / just value ratio; None, today: NOT FOUND, so
    just value, SALE_RATIO_NOT_FOUND), deed stamp = acquisition x deed_rate (per
    dollar; None: deed_stamp_rates(parcels), the state pack). A NaN rate or ratio
    makes the option not computed (no rate is made up).
    hard_unit (V13, D-1.11) is per parcel the BPS hard cost per unit of the option's
    class (b2p.hardcost.per_parcel); a unit option needs it (NaN: not computed). Its
    hard cost is units x hard_unit x the class group's scale
    (hard_cost_scale_5_plus_units, s, for the 5+ class only;
    hard_cost_scale_1_to_4_units for classes 1 to 4) x (1 + soft share).
    The ADU (no BPS class) keeps hard_cost_per_sqft x ADU size (estimate).

    Fees (V13, D-1.20): units x the option's known_sum per unit from b2p.fees over
    fee_ctx (unit sq ft: the ADU size used for its hard cost, else unit_sqft_multi),
    x fee_multiplier where a rule sets one. A rule's fee_per_unit_usd is a flat basis
    of every major fee category (handbook benchmark 5), so where it is set it replaces
    known_sum, is complete, and the discretionary review cost is folded into it, not
    added (FI-14). No fee_ctx: known_sum 0, every parcel flagged NO_DATA.

    Parking (V14a, D-1.43): spaces per unit are the local minimum (the ADU takes the
    lower of its own and the per-unit minimum first; NaN takes parking_not_found),
    then max(that, r_dev) when r_dev (the option's developer-provided spaces per
    unit, benchmark 4 only) is given. None keeps the old lines bit for bit.

    Valuation (V14a, D-1.44): an option whose registry valuation is for_sale takes,
    where for_sale has a finite positive price and sq ft, value = units x sqft_sf x
    price_sqft (cost of sale NOT FOUND, 0; never cap or millage), hard cost per unit
    = hard_unit x sqft_sf / ref_sqft (FI-15), fees at sqft_sf; elsewhere rent cap.
    just_over_market (A1-5a row 5): the rent value's denominator is cap + millage /
    1000 x just / market; None keeps cap + millage / 1000 bit for bit.

    Financing (V14b, D-1.17, D-1.19): see financed; loan_tax_rate (per dollar of
    loan) None reads the active state pack (NaN there: not computed, NOT FOUND).

    Insurance (V14b, D-1.18): insurance (b2p.insurance.InsuranceTerms, per unit per
    year; NaN parts count 0) lowers a rent_cap value by units x (flood + w x wind) /
    denom, w = wind_insurance_multiplier; a for_sale value is not lowered. The rent
    break-even multiplier scales gross rent only, so it is (break-even value + that
    deduction) / gross value. None (insurance: not modeled) keeps the old lines bit
    for bit.

    Set-aside (V19, D-1.21, TL8): where fields["affordability_share"] is a share s > 0
    (Live Local (7)(a)1.) and the option is not the ADU, the rent per unit is
    (1 - s) x market + s x min(market, cap), market = rent x (1 + premium) and cap the
    set_aside cap rent of the option's bedrooms (b2p.setaside); a NaN cap there is
    not computed. No share, or set_aside None, keeps the old lines bit for bit. The
    draws' rent multiplier scales the capped part too (TEAM NOTE, V19 report).
    """
    if option not in PRO_FORMA_OPTIONS:
        raise ValueError(f"no pro forma for option {option!r}; keep has none")
    if side not in SIDES:
        raise ValueError(f"side must be today or bill: {side!r}")
    cfg = settings or default_settings()
    p = _checked(params)
    # V11e WP2d (lead decision "For-sale cost stack"): an option valued for sale takes
    # the for-sale soft share (selling costs only) and margin (V11e-fix: 0.1569 =
    # NAHB profit 11.0 / (construction 64.4 + overhead 5.7), the BPS valuation read as
    # excluding builder profit). Per option, so k stays one number; the draws still read
    # the rent-path keys (for-sale stack not in draws yet, V21 WP2).
    if spec(option).valuation == "for_sale":
        soft, margin = p["soft_cost_share_for_sale"], p["builder_margin_for_sale"]
    else:
        soft, margin = p["soft_cost_share"], p["builder_margin"]
    tau = _loan_tax_rate() if loan_tax_rate is None else float(loan_tax_rate)
    fin = finance_terms(option, p, tau)
    n = parcels.num_rows
    count = np.asarray(units, dtype=np.float64)
    if count.shape != (n,):
        raise ValueError(f"units has shape {count.shape}, parcels have {n} rows")
    adu = option == "adu"
    if not adu:
        if hard_unit is None:
            raise ValueError(f"option {option} needs the BPS hard cost per unit")
        per_unit_cost = np.asarray(hard_unit, dtype=np.float64)
        if per_unit_cost.shape != (n,):
            raise ValueError(f"hard_unit has shape {per_unit_cost.shape}, need ({n},)")
    if cfg.rent_bedrooms is not None and option in cfg.rent_bedrooms:
        rooms = int(cfg.rent_bedrooms[option])
    else:
        rooms = int(p["bedrooms_adu" if adu else "bedrooms_multi"])
    rent_column = RENT_COLUMNS[rooms]
    rent = _column(parcels, rent_column)
    millage = _column(parcels, "total_millage")
    # V12 (D-1.15, A53): the new-build premium is the parcel's county value from
    # rents-acs (B25111 E002 / E001 - 1); NULL there means not computed. A county whose
    # premium ACS suppressed takes the RPC or state median at fetch, labelled estimate
    # (layers/rents-acs, team lead 2026-12-03). The rent_premium_new_build assumption is
    # swept by the draws as a ratio
    # around it (draws.py rent_mult), so it does not enter here.
    premium = _column(parcels, PREMIUM_COLUMN)
    share = fields.get("affordability_share")
    if set_aside is not None and share is not None and not adu:
        s = np.asarray(share, dtype=np.float64)
        if (np.isfinite(s) & (s > 0)).any():
            with np.errstate(invalid="ignore", divide="ignore"):
                cap = set_aside.for_bedrooms(rooms) / (1.0 + premium)
            rent = blended_rent(rent, cap, s)

    if just_over_market is None:
        denom = p["cap_rate"] + millage / 1000.0
    else:  # A1-5a row 5: ETR = millage / 1000 x (just / market)
        jm = np.asarray(just_over_market, dtype=np.float64)
        denom = p["cap_rate"] + millage / 1000.0 * jm
    sale = np.zeros(n, dtype=bool)
    if for_sale is not None and spec(option).valuation == "for_sale":
        price = np.asarray(for_sale.price_sqft, dtype=np.float64)
        sale_sqft = np.asarray(for_sale.sqft_sf, dtype=np.float64)
        ref = np.asarray(for_sale.ref_sqft, dtype=np.float64)
        with np.errstate(invalid="ignore"):
            sale = (
                np.isfinite(price) & (price > 0) & np.isfinite(sale_sqft)
                & (sale_sqft > 0) & np.isfinite(ref) & (ref > 0)
            )  # fmt: skip
    rent_ok = (rent >= 0) & (millage >= 0) & (denom > 0) & (premium > -1.0)
    ok = (count > 0) & (rent_ok | sale) if sale.any() else (count > 0) & rent_ok
    if not np.isfinite(tau):  # V14b: loan taxes NOT FOUND in the state pack
        ok &= False
    if not adu:
        ok &= np.isfinite(per_unit_cost) & (per_unit_cost >= 0)
    ins_found = np.ones(n, dtype=bool)
    if insurance is not None and insurance.found is not None:
        ins_found = np.asarray(insurance.found, dtype=bool)
        ok &= ins_found  # V20-overlap: a NOT FOUND insurance part is not $0
    if adu:
        teardown = np.zeros(n, dtype=bool)
        floor = np.zeros(n)
    else:
        house = existing_living_area(parcels) if living is None else living
        just = _column(parcels, "just_value")
        stamp = deed_stamp_rates(parcels) if deed_rate is None else deed_rate
        stamp = np.asarray(stamp, dtype=np.float64)
        if sale_ratio is None:  # SALE_RATIO_NOT_FOUND: just value as is
            acquisition = just
        else:
            acquisition = just * np.asarray(sale_ratio, dtype=np.float64)
        ok &= np.isfinite(acquisition) & (house >= 0) & np.isfinite(stamp)
        teardown = ok & (house > 0)
        demolition = np.where(teardown, p["demolition_cost_per_sqft"] * house, 0.0)
        floor = np.where(ok, (acquisition + acquisition * stamp) + demolition, 0.0)
    u = np.where(ok, count, 0.0)

    net = 12.0 * np.where(ok, 1.0 + premium, 0.0)
    net *= (1.0 - p["vacancy_rate"]) * (1.0 - p["operating_expense_share"])
    value = np.zeros(n)
    if sale.any():
        rent_on = ok & ~sale
        np.divide(
            u * np.where(rent_on, rent, 0.0) * net, denom, out=value, where=rent_on
        )
        value = np.where(ok & sale, u * (sale_sqft * price), value)
    else:
        np.divide(u * np.where(ok, rent, 0.0) * net, denom, out=value, where=ok)
    gross = value
    ins_f = ins_w = np.zeros(n)
    annual = np.zeros(n)
    proxy = np.zeros(n, dtype=bool)
    w0 = 1.0
    if insurance is not None:  # V14b D-1.18: an annual cost off the NOI
        w0 = p["wind_insurance_multiplier"]
        fl, wd = insurance.finite()  # NaN parts count 0 (once per option, review r2)
        annual = u * (fl + w0 * wd)
        rent_on = ok & ~sale if sale.any() else ok
        ins_f, ins_w = np.zeros(n), np.zeros(n)
        np.divide(u * fl, denom, out=ins_f, where=rent_on)
        np.divide(u * wd, denom, out=ins_w, where=rent_on)
        cut = ins_f + w0 * ins_w
        value = gross - cut
        proxy = ok & np.asarray(insurance.proxy, dtype=bool)

    if adu:
        sqft: Array | float = p["unit_sqft_adu"]
        # V12 FI-23 the side's recorded size cap; V20-check also today's, never
        # lifted: the best allowed size while value is not size-scaled (the
        # envelope's adu_size reads the same two caps)
        for key in ADU_SIZE_CAPS:
            if key in fields:
                sqft = np.fmin(adu_cap(key, fields[key]), sqft)
        hard = u * (sqft * p["hard_cost_per_sqft"] * (1.0 + soft))
    else:  # V13 D-1.11: BPS value per unit x the class group's scale
        scale = p[COST_GROUP_KEYS[spec(option).cost_group]]
        unit_cost = np.where(ok, per_unit_cost, 0.0)
        if sale.any():  # FI-15: BPS 1-unit value per unit / ref sq ft, x unit sq ft
            with np.errstate(invalid="ignore", divide="ignore"):
                scaled = per_unit_cost * (sale_sqft / ref)
            unit_cost = np.where(ok & sale, scaled, unit_cost)
        hard = u * (unit_cost * (scale * (1.0 + soft)))
    if fee_ctx is not None:
        unit_sqft: Array | float = sqft if adu else p["unit_sqft_multi"]
        if sale.any():  # D-1.44: the for-sale option reads unit_sqft_sf
            unit_sqft = np.where(sale, sale_sqft, p["unit_sqft_multi"])
        found = resolve(fee_ctx, option, unit_sqft)
        known, complete = found.per_unit, found.complete
        if found.estimated.any():  # Step 2 C (D-1.20): the not_found state median
            known = known + found.estimate_per_unit
        missing, texts = found.missing, found.missing_texts
    else:
        known, complete = np.zeros(n), np.zeros(n, dtype=bool)
        missing, texts = np.zeros(n, dtype=np.int32), (NO_DATA,)
    basis = np.asarray(fields["fee_per_unit_usd"], dtype=np.float64)
    flat = ~np.isnan(basis)
    if flat.any():  # benchmark 5: the handbook basis over every major fee category
        known = np.where(flat, basis, known)
        complete = complete | flat
        texts = (*texts, "")
        missing = np.where(flat, np.int32(len(texts) - 1), missing).astype(np.int32)
    factor = np.asarray(fields["fee_multiplier"], dtype=np.float64)
    fees = u * known * np.where(np.isnan(factor), 1.0, factor)

    per_unit = np.asarray(fields["parking_min_per_unit"], dtype=np.float64)
    if adu:
        per_unit = np.fmin(fields["adu_parking_spaces"], per_unit)
    per_unit = np.where(np.isnan(per_unit), cfg.parking_not_found, per_unit)
    local = per_unit
    if r_dev is not None:  # V14a D-1.43: the developer floor, after the local cap
        per_unit = np.maximum(per_unit, r_dev)
    spaces = u * np.maximum(per_unit, 0.0)
    kind = "structured" if cfg.structured_parking[option] else "surface"
    parking = spaces * p[f"parking_cost_{kind}_per_space"]

    by_right = fields["adu_allowed_by_right" if adu else "approval_by_right"]
    review_needed = ok & ~np.asarray(by_right, dtype=bool) & ~flat  # FI-14
    review = np.where(review_needed, p["review_cost_discretionary_usd"], 0.0)
    other = fees + parking + review
    total = hard + other
    k = 1.0 + margin
    money = financed(value, hard, other, floor, k, fin, total)
    residual = money.residual
    feasible = ok & (residual >= floor)

    lo, hi = p["breakeven_multiplier_min"], p["breakeven_multiplier_max"]
    # Cost multiplier scales hard and soft cost only (the loan follows the total);
    # rent multiplier scales value (the loan cap follows it). V14b: piecewise exact.
    cost_m, cost_flag = _ratio(money.num_cost, hard, np.inf, ok, lo, hi)
    # V14b D-1.18: the rent multiplier scales gross rent; insurance stays fixed, so
    # value(m) = m x gross - deduction and the break-even m = (v* + deduction) / gross.
    if insurance is None:
        rent_m, rent_flag = _ratio(money.num_rent, value, -np.inf, ok, lo, hi)
    else:
        # value + cut (not gross) so b2p.rdev re-prices it bit for bit from the files.
        rent_m, rent_flag = _ratio(
            money.num_rent + cut, value + cut, -np.inf, ok, lo, hi
        )

    return ProForma(
        option=option,
        side=side,
        rent_column=rent_column,
        units=u.astype(np.int64),
        computed=ok,
        parking_spaces=spaces,
        cost_hard_soft=hard,
        cost_fees=fees,
        cost_parking=parking,
        cost_review=review,
        insurance=annual,
        insurance_found=ins_found if insurance is not None else np.zeros(0, dtype=bool),
        cost_total=total,
        value=value,
        residual=residual,
        threshold=floor,
        feasible=feasible,
        teardown=teardown,
        demolition_not_included=teardown & (p["demolition_cost_per_sqft"] == 0.0),
        breakeven_cost_multiplier=cost_m,
        breakeven_rent_multiplier=rent_m,
        clip_flag_cost=cost_flag,
        clip_flag_rent=rent_flag,
        margin=margin,
        min_multiplier=lo,
        max_multiplier=hi,
        fee_complete=np.asarray(complete, dtype=bool),
        fee_missing=np.asarray(missing, dtype=np.int32),
        fee_missing_texts=tuple(texts),
        parking_min_used=np.asarray(local, dtype=np.float64),
        valuation=(ok & sale).astype(np.int8),
        loan=money.loan,
        carry=money.carry,
        loan_taxes=money.taxes,
        loan_cap_binding=ok & money.binding,
        financing=fin,
        insurance_value_flood=ins_f,
        insurance_value_wind=ins_w,
        insurance_proxy=proxy,
        wind_multiplier=w0,
    )


def residual_at(
    multiplier_cost: float, multiplier_rent: float, pf: ProForma, index: int
) -> float:
    """Return one parcel's residual with hard and soft cost and gross rent scaled.

    residual_at(1, 1, pf, i) is pf.residual[i] within rounding; at a break-even
    multiplier that is not clipped it equals pf.threshold[i] within rounding. V14b:
    the loan, carry and loan taxes are re-computed at the scaled cost and value; the
    rent multiplier scales gross rent, never the annual insurance (D-1.18), so the
    value is m x (value + deduction) - deduction.
    """
    other = pf.cost_fees[index] + pf.cost_parking[index] + pf.cost_review[index]
    cut = 0.0
    if pf.insurance_value_flood.size:
        cut = float(
            pf.insurance_value_flood[index]
            + pf.wind_multiplier * pf.insurance_value_wind[index]
        )
    value = (
        multiplier_rent * pf.value[index]
        if cut == 0.0
        else multiplier_rent * (pf.value[index] + cut) - cut
    )
    out = financed(
        np.array([value]),
        np.array([multiplier_cost * pf.cost_hard_soft[index]]),
        np.array([other]),
        np.array([pf.threshold[index]]),
        1.0 + pf.margin,
        pf.financing,
    )
    return float(out.residual[0])
