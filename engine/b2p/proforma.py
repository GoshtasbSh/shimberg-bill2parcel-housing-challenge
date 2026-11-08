"""This module runs the pro forma step: value, cost, residual and feasibility.

Value capitalizes net rent at the cap rate plus the millage rate; cost adds hard and
soft cost, fees, parking and discretionary review; the break-even multipliers say how
far cost or rent must move for the residual to meet the threshold. Session 04 made it.
Session V12 takes the new-build rent premium per parcel from rents-acs (county B25111).
"""

from collections.abc import Mapping
from dataclasses import dataclass
from functools import cache
from typing import Any, cast

import numpy as np
import numpy.typing as npt
import pyarrow as pa  # type: ignore[import-untyped]
import pyarrow.compute as pc  # type: ignore[import-untyped]

from b2p.assumptions import AssumptionSet
from b2p.eligibility import PREMIUM_COLUMN, RENT_COLUMNS, existing_living_area
from b2p.scenario import default_assumptions, setting_values

Array = npt.NDArray[Any]

PRO_FORMA_OPTIONS: tuple[str, ...] = (
    "adu",
    "duplex",
    "triplex_fourplex",
    "small_apartments",
    "transit_multifamily",
)
SIDES: tuple[str, ...] = ("today", "bill")
# Why a break-even multiplier has the value it has; clip_flag_* index this tuple.
CLIP_FLAGS: tuple[str, ...] = ("none", "clipped_low", "clipped_high", "not_computed")
_NONE, _LOW, _HIGH, _NOT = (np.int8(i) for i in range(len(CLIP_FLAGS)))
# The property-insurance layer is proposed, not built: insurance costs 0 from no source.
INSURANCE_SOURCE = "none"
DEMOLITION_NOTE = "demolition cost not included"


@dataclass(frozen=True)
class ProFormaSettings:
    """Values the UI settings panel may change; build them with from_assumptions.

    The provisional defaults (S04) live in the assumption set, never here.
    structured_parking picks the structured (True) or surface (False) cost per space.
    parking_not_found is the spaces per unit when the parking field has no value
    (reached only with not_found_as_missing_input off; on, eligibility already made
    the option missing_inputs).
    adu_fee_per_unit_usd is the default per-unit fee of an ADU (the handbook 50,000
    in the set); a rule fee always wins. rent_bedrooms None takes bedrooms_adu and
    bedrooms_multi from the pro forma parameters.
    """

    structured_parking: Mapping[str, bool]
    parking_not_found: float
    adu_fee_per_unit_usd: float
    rent_bedrooms: Mapping[str, int] | None = None

    def __post_init__(self) -> None:
        missing = [o for o in PRO_FORMA_OPTIONS if o not in self.structured_parking]
        if missing:
            raise ValueError(f"structured_parking lacks options: {', '.join(missing)}")
        if not self.parking_not_found >= 0.0:
            raise ValueError("parking_not_found must not be negative")
        if not self.adu_fee_per_unit_usd >= 0:
            raise ValueError("adu_fee_per_unit_usd must not be negative")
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
            adu_fee_per_unit_usd=cast(float, v["adu_fee_per_unit_usd"]),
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
    insurance_source: str = INSURANCE_SOURCE


def _checked(params: Mapping[str, float]) -> dict[str, float]:
    """Return the pro forma parameters as floats; raise ValueError when out of range."""
    p = {key: float(value) for key, value in params.items()}
    at_least_zero = (
        "hard_cost_per_sqft",
        "soft_cost_share",
        "builder_margin",
        "cap_rate",
        "demolition_cost_per_sqft",
        "parking_cost_surface_per_space",
        "parking_cost_structured_per_space",
        "review_cost_discretionary_usd",
        "fee_per_unit_default_usd",
    )
    for key in at_least_zero:
        if not p[key] >= 0.0:
            raise ValueError(f"{key} must not be negative: {p[key]}")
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
    column = pc.cast(parcels.column(name), pa.float64())
    return np.array(column.to_numpy(zero_copy_only=False), dtype=np.float64)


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


def proforma(
    option: str,
    units: Array,
    fields: Mapping[str, Array],
    parcels: pa.Table,
    params: Mapping[str, float],
    side: str,
    settings: ProFormaSettings | None = None,
    living: Array | None = None,
) -> ProForma:
    """Return the pro forma of one option on each parcel for one side (today or bill).

    fields is that side of a resolved scenario; units come from the envelope. The ADU
    threshold is 0; a unit option's is just value, plus demolition on a built lot.
    """
    if option not in PRO_FORMA_OPTIONS:
        raise ValueError(f"no pro forma for option {option!r}; keep has none")
    if side not in SIDES:
        raise ValueError(f"side must be today or bill: {side!r}")
    cfg = settings or default_settings()
    p = _checked(params)
    n = parcels.num_rows
    count = np.asarray(units, dtype=np.float64)
    if count.shape != (n,):
        raise ValueError(f"units has shape {count.shape}, parcels have {n} rows")
    adu = option == "adu"
    if cfg.rent_bedrooms is not None and option in cfg.rent_bedrooms:
        rooms = int(cfg.rent_bedrooms[option])
    else:
        rooms = int(p["bedrooms_adu" if adu else "bedrooms_multi"])
    rent_column = RENT_COLUMNS[rooms]
    rent = _column(parcels, rent_column)
    millage = _column(parcels, "total_millage")
    # V12 (D-1.15, A53): the new-build premium is the parcel's county value from
    # rents-acs (B25111 E002 / E001 - 1); NULL there means not computed, never a
    # substitute. The rent_premium_new_build assumption is swept by the draws as a ratio
    # around it (draws.py rent_mult), so it does not enter here.
    premium = _column(parcels, PREMIUM_COLUMN)

    denom = p["cap_rate"] + millage / 1000.0
    ok = (count > 0) & (rent >= 0) & (millage >= 0) & (denom > 0) & (premium > -1.0)
    if adu:
        teardown = np.zeros(n, dtype=bool)
        floor = np.zeros(n)
    else:
        house = existing_living_area(parcels) if living is None else living
        just = _column(parcels, "just_value")
        ok &= np.isfinite(just) & (house >= 0)
        teardown = ok & (house > 0)
        demolition = np.where(teardown, p["demolition_cost_per_sqft"] * house, 0.0)
        floor = np.where(ok, just + demolition, 0.0)
    u = np.where(ok, count, 0.0)

    net = 12.0 * np.where(ok, 1.0 + premium, 0.0)
    net *= (1.0 - p["vacancy_rate"]) * (1.0 - p["operating_expense_share"])
    value = np.zeros(n)
    np.divide(u * np.where(ok, rent, 0.0) * net, denom, out=value, where=ok)

    sqft: Array | float = p["unit_sqft_adu"] if adu else p["unit_sqft_multi"]
    if adu and "adu_max_size_sqft" in fields:  # V12 FI-23: a recorded size cap today
        sqft = np.fmin(np.asarray(fields["adu_max_size_sqft"], np.float64), sqft)
    hard = u * (sqft * p["hard_cost_per_sqft"] * (1.0 + p["soft_cost_share"]))
    fee = np.asarray(fields["fee_per_unit_usd"], dtype=np.float64)
    default_fee = p["fee_per_unit_default_usd"]
    if adu:
        default_fee = float(cfg.adu_fee_per_unit_usd)
    fee = np.where(np.isnan(fee), default_fee, fee)
    factor = np.asarray(fields["fee_multiplier"], dtype=np.float64)
    fees = u * fee * np.where(np.isnan(factor), 1.0, factor)

    per_unit = np.asarray(fields["parking_min_per_unit"], dtype=np.float64)
    if adu:
        per_unit = np.fmin(fields["adu_parking_spaces"], per_unit)
    per_unit = np.where(np.isnan(per_unit), cfg.parking_not_found, per_unit)
    spaces = u * np.maximum(per_unit, 0.0)
    kind = "structured" if cfg.structured_parking[option] else "surface"
    parking = spaces * p[f"parking_cost_{kind}_per_space"]

    by_right = fields["adu_allowed_by_right" if adu else "approval_by_right"]
    review_needed = ok & ~np.asarray(by_right, dtype=bool)
    review = np.where(review_needed, p["review_cost_discretionary_usd"], 0.0)
    insurance = np.zeros(n)

    other = fees + parking + review + insurance
    total = hard + other
    k = 1.0 + p["builder_margin"]
    residual = value - total * k
    feasible = ok & (residual >= floor)

    lo, hi = p["breakeven_multiplier_min"], p["breakeven_multiplier_max"]
    # Cost multiplier scales hard and soft cost only; rent multiplier scales gross rent.
    cost_m, cost_flag = _ratio((value - floor) / k - other, hard, np.inf, ok, lo, hi)
    rent_m, rent_flag = _ratio(floor + total * k, value, -np.inf, ok, lo, hi)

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
        insurance=insurance,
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
        margin=p["builder_margin"],
        min_multiplier=lo,
        max_multiplier=hi,
    )


def residual_at(
    multiplier_cost: float, multiplier_rent: float, pf: ProForma, index: int
) -> float:
    """Return one parcel's residual with hard and soft cost and gross rent scaled.

    residual_at(1, 1, pf, i) is pf.residual[i]; at a break-even multiplier that is not
    clipped it equals pf.threshold[i] within rounding.
    """
    other = (
        pf.cost_fees[index]
        + pf.cost_parking[index]
        + pf.cost_review[index]
        + pf.insurance[index]
    )
    cost = multiplier_cost * pf.cost_hard_soft[index] + other
    return float(multiplier_rent * pf.value[index] - cost * (1.0 + pf.margin))
