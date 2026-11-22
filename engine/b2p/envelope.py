"""This module runs the envelope step: how many units of each option fit on a lot.

Units are the smallest of the per-lot cap, the density limit, the building volume
(footprint x stories / unit size) and the option's range; an ADU fits when its
footprint fits within lot coverage beside the house. Session 04 made it. Session V11e
bounds the footprint by the setbacks where the lot shape and the district's front,
side and rear setbacks are known (County Sec. 407.02(a)).
"""

import math
from collections.abc import Mapping
from dataclasses import dataclass, field, replace
from functools import cache
from typing import Any, cast

import numpy as np
import numpy.typing as npt
import pyarrow as pa  # type: ignore[import-untyped]
import pyarrow.compute as pc  # type: ignore[import-untyped]

from b2p.assumptions import AssumptionSet
from b2p.eligibility import (
    STORY_FIELDS,
    UNIT_CAP_FIELDS,
    Eligibility,
    existing_living_area,
    only_upper_bounds,
)
from b2p.options import spec
from b2p.scenario import SQFT_PER_ACRE, default_assumptions, setting_values

Array = npt.NDArray[Any]

UNIT_OPTIONS: tuple[str, ...] = tuple(UNIT_CAP_FIELDS)
# Why a parcel has the units it has. For a unit option with units > 0 the first of
# cap, density, volume, option_max that equals the units binds.
LIMITS: tuple[str, ...] = (
    "missing",
    "no_stop",
    "below_min",
    "cap",
    "density",
    "volume",
    "option_max",
    "footprint",
    "one_adu",
    "setback",  # V11e: volume binds and the setbacks, not coverage, set the footprint
    "min_lot",  # V11e WP2b: the lot is below the district's cited minimum lot area
    "parking",  # V11e WP2: the building footprint plus the surface stalls fill the lot
)
# V11e WP2: why a unit option did or did not take the surface-parking bound.
PARKING_BASIS: tuple[str, ...] = (
    "applied",
    "structured",
    "no_stall",
    "no_minimum",
    "estimate",  # WP2c: the minimum is an estimate fill, bound not from a cited rule
)
# V11e WP2b (lead decision "V11e WP2b answers" Q5): the detached house is one story,
# so its whole floor area is its footprint (estimate: "1-story footprint, the most
# restrictive"); the district's height limit does not raise it. The cited minimum lot
# area bounds these options.
ONE_STORY_OPTIONS = frozenset({"single_family_detached"})
HOUSE_STORIES = 1.0
_CODE = {name: np.int8(i) for i, name in enumerate(LIMITS)}
# V11e: why a unit option's footprint did or did not take the setback bound. Applied
# needs the lot width and depth (parcel_joins, oriented envelope of the polygon) and
# all three setbacks of the parcel's own district; otherwise coverage alone bounds the
# footprint, as before V11e, and the parcel says which input is missing.
SETBACK_BASIS: tuple[str, ...] = ("applied", "no_geometry", "not_found")
SETBACK_FIELDS: tuple[str, ...] = (
    "front_setback_ft",
    "side_setback_ft",
    "rear_setback_ft",
)
# What the limits above leave out (V11d, lead decision "V11d WP1 checks" 2026-11-15;
# V11e replaced the setbacks line).
KNOWN_LIMITS: tuple[str, ...] = (
    "setbacks bound the footprint only where the lot width and depth and all three "
    "setbacks of the parcel's own district are known (estimate: the lot's minimum "
    "rotated rectangle scaled by the lot's share of it, frontage on the side that "
    "leaves the larger area; a stated condition such as lot size, alley or arterial "
    "takes the smallest value stated); elsewhere lot coverage and height bound it",
    "ADU footprint: setbacks not applied (accessory setbacks differ)",
    "historic overlay may modify coverage, case by case, not applied: Gainesville Sec. "
    "30-4.28 lets the historic preservation/conservation overlay set lot coverage case "
    "by case (no number; lead helper quote H6); a Gainesville coverage none is read as "
    "stated",
    "single_family_detached: 1-story footprint, the most restrictive (estimate); "
    "the cited minimum lot area applies to this option only",
    "setbacks NOT FOUND, footprint = whole lot (upper bound): where the lot coverage "
    'is a cited "none" (V11e WP3a) and no setback bound applies (Fit.whole_lot)',
    "height cited in feet only: stories = floor(feet / 10), estimate: 10 ft per "
    "residential story (assumed), sensitivity 12 ft (no Alachua code read states a "
    "floor-to-floor height; edit layers/zoning-rules/rules.yaml story_height_ft)",
    "Gainesville Sec. 30-4.8 within 100 ft: applied next to parcels in the SF "
    "district only (small-scale multi-family of 2-4 units per building, 3 stories; "
    "edit layers/zoning-rules/rules.yaml compatibility); the U1 district has no "
    "parcels in the data and designated historic districts are not fetched, so lots "
    "near them are not counted (undercount)",
)
# Relative slack so a quotient like 2.0000000000000004 or 1.9999999999999998 floors
# to the whole number the hand calculation gives.
_EPS = 1e-9


@dataclass(frozen=True)
class EnvelopeSettings:
    """Values the UI settings panel may change; build them with from_assumptions.

    The provisional defaults (S04) live in the assumption set, never here.
    coverage_not_found and stories_not_found replace a NaN (NOT FOUND) lot coverage
    or story limit; with not_found_as_missing_input on (the default set) eligibility
    has already made such an option missing_inputs, so they only reach units that
    are then zeroed. existing_stories turns the house living area into its footprint
    for the ADU test. A max_units of inf is no option maximum (0 in the set).
    """

    min_units: Mapping[str, int]
    max_units: Mapping[str, float]
    coverage_not_found: float
    stories_not_found: float
    existing_stories: float
    adu_per_lot: int
    # V20 WP2 (STATUS "V20 WP2 design (a)", D-1.39 a): the fit-year +10% capacity
    # run multiplies the per-lot cap, the density limit and the building volume by
    # this before the floor; never the option range or the ADU. 1.0 (every real run)
    # is left out of the run identity, so it keeps the run hash and the bytes.
    capacity_scale: float = 1.0
    # V11e WP2: True where the option parks on the surface (structured_parking off in
    # the assumption set); only those take the surface-parking footprint bound.
    surface_parking: Mapping[str, bool] = field(default_factory=dict)

    def __post_init__(self) -> None:
        for name in ("min_units", "max_units"):
            missing = [o for o in UNIT_OPTIONS if o not in getattr(self, name)]
            if missing:
                raise ValueError(f"{name} lacks options: {', '.join(missing)}")
        if not 0.0 <= self.coverage_not_found <= 1.0:
            raise ValueError("coverage_not_found must be from 0 to 1")
        if not self.stories_not_found > 0 or not self.existing_stories > 0:
            raise ValueError("stories_not_found and existing_stories must be positive")
        if self.adu_per_lot < 0:
            raise ValueError("adu_per_lot must not be negative")
        if not (math.isfinite(self.capacity_scale) and self.capacity_scale > 0):
            raise ValueError(
                f"capacity_scale must be finite and positive: {self.capacity_scale}"
            )

    @classmethod
    def from_assumptions(cls, s: AssumptionSet) -> "EnvelopeSettings":
        """Return the settings the assumption set gives; raise ValueError on a gap."""
        v = cast(dict[str, float], setting_values(s))
        top = {o: v[f"max_units_{o}"] for o in UNIT_OPTIONS}
        return cls(
            min_units={o: int(v[f"min_units_{o}"]) for o in UNIT_OPTIONS},
            max_units={o: m if m > 0 else float("inf") for o, m in top.items()},
            coverage_not_found=v["coverage_not_found"],
            stories_not_found=v["stories_not_found"],
            existing_stories=v["existing_stories"],
            adu_per_lot=int(v["adu_per_lot"]),
            surface_parking={
                o: not bool(v[f"structured_parking_{o}"]) for o in UNIT_OPTIONS
            },
        )


@cache
def default_settings() -> EnvelopeSettings:
    """Return the settings of the default assumption set (fl-2026q3.yaml), once."""
    return EnvelopeSettings.from_assumptions(default_assumptions())


@dataclass(frozen=True)
class Fit:
    """Units that fit per parcel (int64, 0 when nothing fits) and why (LIMITS index);
    setback is the SETBACK_BASIS index (V11e; the ADU option never applies one)."""

    option: str
    units: Array
    limit: Array
    setback: Array = field(default_factory=lambda: np.zeros(0, dtype=np.int8))
    parking: Array = field(default_factory=lambda: np.zeros(0, dtype=np.int8))
    # V11e WP3a: True where the lot coverage is a cited "none" and no setback bound
    # applied, so the footprint is the whole lot (an upper bound, labelled).
    whole_lot: Array = field(default_factory=lambda: np.zeros(0, dtype=bool))


def _positive(params: Mapping[str, float], key: str) -> float:
    value = float(params[key])
    if not value > 0:
        raise ValueError(f"{key} must be positive: {value}")
    return value


def _column(parcels: pa.Table, name: str) -> Array:
    column = pc.cast(parcels.column(name), pa.float64())
    return np.array(column.to_numpy(zero_copy_only=False), dtype=np.float64)


def _largest(fields: Mapping[str, Array], names: tuple[str, ...]) -> Array:
    """Return the largest known value per parcel; NaN only where every one is NaN."""
    out = np.asarray(fields[names[0]], dtype=np.float64)
    for name in names[1:]:
        out = np.fmax(out, fields[name])
    return out


def _no_coverage(fields: Mapping[str, Array], n: int) -> Array:
    """Return True where today's lot coverage is a cited "none" still read as 1."""
    flag = fields.get("coverage_none")
    if flag is None:
        return np.zeros(n, dtype=bool)
    cov = np.asarray(fields["lot_coverage_max"], dtype=np.float64)
    return np.asarray(flag, dtype=bool) & (cov >= 1.0)


def _coverage(fields: Mapping[str, Array], cfg: EnvelopeSettings) -> Array:
    cov = np.asarray(fields["lot_coverage_max"], dtype=np.float64)
    return np.where(np.isnan(cov), cfg.coverage_not_found, cov)


def _floor(x: Array) -> Array:
    # V11e (checker LOW): the float-noise tolerance is relative below 1 and at most
    # _EPS absolute above it, so a value a real 1e-7 below a large integer (n >= 100)
    # no longer rounds up; below 1 the result is unchanged.
    x = np.asarray(x, dtype=np.float64)
    with np.errstate(invalid="ignore"):
        return np.floor(x + np.minimum(np.abs(x) * _EPS, _EPS))


def buildable_sqft(
    lot: Array,
    width: Array,
    depth: Array,
    front: Array,
    side: Array,
    rear: Array,
) -> Array:
    """Return the area inside the setbacks, in sq ft (NaN where an input is NaN).

    width and depth are the sides of the lot's minimum rotated rectangle. The front
    and rear setbacks come off one side and two side setbacks off the other; the
    frontage is not in the store, so the orientation that leaves the larger area is
    taken (never a smaller bound than the code's). The rectangle's area is scaled by
    the lot's share of it (lot / (width x depth), at most 1) for a lot that is not a
    rectangle (estimate).
    """
    a = np.maximum(width - 2.0 * side, 0.0) * np.maximum(depth - front - rear, 0.0)
    b = np.maximum(depth - 2.0 * side, 0.0) * np.maximum(width - front - rear, 0.0)
    rect = width * depth
    with np.errstate(invalid="ignore", divide="ignore"):
        fill = np.where(rect > 0, np.minimum(lot / rect, 1.0), np.nan)
    return np.asarray(np.fmax(a, b) * fill, dtype=np.float64)


def _setback_bound(
    fields: Mapping[str, Array], parcels: pa.Table, lot: Array
) -> tuple[Array, Array]:
    """Return the buildable sq ft per parcel (inf where not applied) and its basis."""
    n = len(lot)
    names = parcels.column_names
    if "lot_width_ft" in names and "lot_depth_ft" in names:
        width = _column(parcels, "lot_width_ft")
        depth = _column(parcels, "lot_depth_ft")
        shaped = np.isfinite(width) & np.isfinite(depth) & (width > 0) & (depth > 0)
    else:
        width = depth = np.full(n, np.nan)
        shaped = np.zeros(n, dtype=bool)
    nan = np.full(n, np.nan)
    rules = [np.asarray(fields.get(k, nan), dtype=np.float64) for k in SETBACK_FIELDS]
    known = np.isfinite(rules[0]) & np.isfinite(rules[1]) & np.isfinite(rules[2])
    basis = np.where(
        ~known, np.int8(2), np.where(shaped, np.int8(0), np.int8(1))
    ).astype(np.int8)
    on = known & shaped
    bound = np.full(n, np.inf)
    if on.any():
        bound[on] = buildable_sqft(
            lot[on], width[on], depth[on], rules[0][on], rules[1][on], rules[2][on]
        )
    return bound, basis


def _parking_bound(
    option: str,
    fields: Mapping[str, Array],
    area: Array,
    per_sqft: Array | float,
    stories: Array,
    cfg: EnvelopeSettings,
    spaces: Array | float | None = None,
) -> tuple[Array, Array]:
    """Return the units the surface stalls allow (inf where not applied) and the basis.

    V11e WP2: on a surface-parking option, units x (footprint per unit + spaces per
    unit x stall sq ft) must fit on the lot, so units <= lot / (unit sq ft / stories +
    parking_min_per_unit x parking_stall_sqft). The stall is the cited stall alone (a
    1 to 4 unit lot parks in its driveway, no aisle; estimate). The parking minimum is
    the side's own field, so a bill-side cut (D-1.27) is already in it.
    """
    n = len(area)
    nan = np.full(n, np.nan)
    stall = np.asarray(fields.get("parking_stall_sqft", nan), dtype=np.float64)
    rate = np.asarray(fields.get("parking_min_per_unit", nan), dtype=np.float64)
    cited = np.asarray(fields.get("parking_min_cited", np.ones(n, bool)), dtype=bool)
    basis = np.where(
        ~np.isfinite(rate),
        np.int8(3),
        np.where(~cited, np.int8(4), np.where(~np.isfinite(stall), np.int8(2), 0)),
    ).astype(np.int8)
    if spaces is not None:  # WP2c: the count the pro forma charges, max(local, r_dev)
        rate = np.where(
            np.isfinite(rate), np.maximum(rate, np.asarray(spaces, np.float64)), rate
        )
    bound = np.full(n, np.inf)
    if not cfg.surface_parking.get(option, False):
        basis[:] = 1
        return bound, basis
    on = basis == 0
    need = rate * stall
    on &= need > 0  # a zero minimum (or a cut to zero) takes no area
    if on.any():
        per_unit = np.broadcast_to(np.asarray(per_sqft, dtype=np.float64), (n,))
        foot = per_unit[on] / stories[on]
        small = _floor(area[on] / (foot + need[on]))
        # WP2c: above 4 units the spaces of the extra units also take the drive
        # aisle share (County Table 407.19.1 two-way aisle 24 ft, half per space).
        aisle = np.asarray(fields.get("parking_aisle_sqft", nan), np.float64)[on]
        r = rate[on]
        with np.errstate(invalid="ignore"):
            big = _floor(
                (area[on] + 4.0 * r * aisle) / (foot + r * (stall[on] + aisle))
            )
            bound[on] = np.where(np.isfinite(aisle) & (small > 4), big, small)
    return bound, basis


# V20-check (lead decision 2026-11-22): the ADU size caps read, the side's own and
# today's (the scenario never lifts adu_size_cap_today_sqft). A cap is a maximum, so
# lifting it only widens the builder's choice; while value is not size-scaled the
# best allowed size is the smallest one, today's size.
ADU_SIZE_CAPS: tuple[str, ...] = ("adu_max_size_sqft", "adu_size_cap_today_sqft")


def adu_size(fields: Mapping[str, Array], params: Mapping[str, float]) -> Array | float:
    """Return the ADU floor area priced: unit_sqft_adu, capped by the side's
    recorded size cap (adu_max_size_sqft, V12 FI-23) and by today's
    (adu_size_cap_today_sqft, V20-check), NaN or absent: no cap."""
    size: Array | float = _positive(params, "unit_sqft_adu")
    for key in ADU_SIZE_CAPS:
        cap = fields.get(key)
        if cap is not None:
            size = np.fmin(adu_cap(key, cap), size)
    return size


def adu_cap(key: str, cap: Array) -> Array:
    """One ADU size cap as read for pricing (V20-vac): today's cap at or below 0 sq ft
    builds nothing today, so it caps no bill (NaN); the side's own cap is read as it
    is, and a priced size of 0 is no ADU (adu_fits)."""
    c = np.asarray(cap, dtype=np.float64)
    if key == "adu_size_cap_today_sqft":
        return np.where(c > 0.0, c, np.nan)
    return c


def adu_fits(
    fields: Mapping[str, Array],
    parcels: pa.Table,
    params: Mapping[str, float],
    settings: EnvelopeSettings | None = None,
    living: Array | None = None,
) -> Array:
    """Return True where an ADU footprint fits within lot coverage beside the house.

    Room is lot_sqft x lot_coverage_max - living_area / existing_stories; the ADU
    needs the size it is priced at (adu_size). adu_min_size_sqft is a floor on the
    cap ("ADUs of at least 600 square feet are allowed"), never a forced build size
    (V20-check, lead decision 2026-11-22), so it is not read here.
    """
    cfg = settings or default_settings()
    need = adu_size(fields, params)
    lot = _column(parcels, "lot_sqft")
    house = existing_living_area(parcels) if living is None else living
    room = lot * _coverage(fields, cfg) - house / cfg.existing_stories
    # V20-vac: a priced size <= 0 sq ft (a cap of 0) is no ADU, never a free one
    ok = np.isfinite(lot) & (lot > 0) & (need > 0) & (room >= need * (1.0 - _EPS))
    return np.asarray(ok, dtype=bool)


def fit(
    option: str,
    fields: Mapping[str, Array],
    parcels: pa.Table,
    params: Mapping[str, float],
    settings: EnvelopeSettings | None = None,
    living: Array | None = None,
    unit_sqft: Array | None = None,
    spaces_per_unit: Array | float | None = None,
) -> Fit:
    """Return the units of one option that fit on each parcel, and the binding limit.

    unit_sqft (V14a, D-1.44), when given, is the sq ft per unit per parcel of a
    for-sale option (unit_sqft_sf, NaN: unit_sqft_multi); None reads unit_sqft_multi.

    fields is one side of a resolved scenario (today or bill). A NaN cap or density
    means no limit; a NaN coverage or story limit takes the settings value. NULL or
    non-positive lot size, or (transit) no stop within the rule distance, fits 0.
    """
    cfg = settings or default_settings()
    if option == "adu":
        lot = _column(parcels, "lot_sqft")
        house = existing_living_area(parcels) if living is None else living
        ok = adu_fits(fields, parcels, params, cfg, house)
        missing = ~(np.isfinite(lot) & (lot > 0)) | np.isnan(house)
        limit = np.where(ok, _CODE["one_adu"], _CODE["footprint"])
        limit = np.where(missing, _CODE["missing"], limit).astype(np.int8)
        units = np.where(ok, cfg.adu_per_lot, 0).astype(np.int64)
        whole = _no_coverage(fields, len(lot))
        return Fit(option=option, units=units, limit=limit, whole_lot=whole)
    if option not in UNIT_OPTIONS:
        raise ValueError(f"no envelope for option {option!r}; use adu or a unit option")
    multi_sqft = _positive(params, "unit_sqft_multi")
    if unit_sqft is None:
        per_sqft: Array | float = multi_sqft
    else:
        given = np.asarray(unit_sqft, dtype=np.float64)
        with np.errstate(invalid="ignore"):
            per_sqft = np.where(np.isfinite(given) & (given > 0), given, multi_sqft)
    lot = _column(parcels, "lot_sqft")
    known = np.isfinite(lot) & (lot > 0)
    area = np.where(known, lot, 0.0)
    transit = spec(option).track == "transit"  # V13: the registry track
    if transit:
        dist = _column(parcels, "transit_dist_m")
        with np.errstate(invalid="ignore"):
            near = dist <= np.asarray(fields["transit_distance_m"], dtype=np.float64)
    else:
        near = np.ones(len(lot), dtype=bool)

    scale = cfg.capacity_scale  # 1.0 skips every product: the same bytes
    raw_cap = _largest(fields, UNIT_CAP_FIELDS[option])
    cap = _floor(raw_cap if scale == 1.0 else raw_cap * scale)
    cap = np.where(np.isnan(cap), np.inf, np.maximum(cap, 0.0))

    # Density: the most permissive of minimum lot per unit, maximum density and (near
    # a stop) transit density; today the first two agree by construction.
    per_unit = np.asarray(fields["min_lot_per_unit_sqft"], dtype=np.float64)
    by_lot = np.full(len(lot), np.nan)
    np.divide(area, per_unit, out=by_lot, where=per_unit > 0)
    density = np.fmax(by_lot, area * fields["max_density_du_per_acre"] / SQFT_PER_ACRE)
    if transit:
        bonus = area * fields["transit_density_du_per_acre"] / SQFT_PER_ACRE
        density = np.fmax(density, np.where(near, bonus, np.nan))
    density = _floor(density if scale == 1.0 else density * scale)
    density = np.where(np.isnan(density), np.inf, np.maximum(density, 0.0))

    stories = _largest(fields, STORY_FIELDS[option])
    stories = np.where(np.isnan(stories), cfg.stories_not_found, stories)
    if option in ONE_STORY_OPTIONS:
        stories = np.full(len(lot), HOUSE_STORIES)
    coverage = np.maximum(_coverage(fields, cfg), 0.0)
    bound, setback = _setback_bound(fields, parcels, area)
    covered = area * coverage
    footprint = np.fmin(covered, bound)
    room = footprint * stories / per_sqft
    # V20 WP2 on V11e's footprint: the +10% run scales the building volume (the
    # setback and coverage bound footprint x stories), never the parking bound.
    volume = _floor(room if scale == 1.0 else room * scale)
    volume = np.maximum(volume, 0.0)

    top = np.full(len(lot), float(cfg.max_units[option]))
    by_parking, parking = _parking_bound(
        option, fields, area, per_sqft, stories, cfg, spaces_per_unit
    )
    stack = np.stack((cap, density, volume, top, by_parking))
    first = np.argmin(stack, axis=0)
    envelope = np.take_along_axis(stack, first[None, :], axis=0)[0]

    small = np.zeros(len(lot), dtype=bool)
    if option in ONE_STORY_OPTIONS and "min_lot_area_sqft" in fields:
        need = np.asarray(fields["min_lot_area_sqft"], dtype=np.float64)
        with np.errstate(invalid="ignore"):
            small = area < need * (1.0 - _EPS)  # NaN: no cited minimum
    fits = known & near & ~small & (envelope >= cfg.min_units[option])
    units = np.where(fits, envelope, 0.0).astype(np.int64)
    limit = (first + _CODE["cap"]).astype(np.int8)
    limit[first == 4] = _CODE["parking"]  # the fifth row of the stack
    limit[(limit == _CODE["volume"]) & (bound < covered)] = _CODE["setback"]
    limit[~fits] = _CODE["below_min"]
    limit[known & near & small] = _CODE["min_lot"]
    limit[known & ~near] = _CODE["no_stop"]
    limit[~known] = _CODE["missing"]
    whole = _no_coverage(fields, len(lot)) & (setback != 0)
    return Fit(
        option=option,
        units=units,
        limit=limit,
        setback=setback,
        whole_lot=whole,
        parking=parking,
    )


CANNOT_BIND = "NOT FOUND, cannot bind"
NO_HEIGHT_LIMIT = 1e12  # stories


def cannot_bind(
    option: str,
    elig: Eligibility,
    fields: Mapping[str, Array],
    parcels: pa.Table,
    params: Mapping[str, float],
    settings: EnvelopeSettings | None = None,
    living: Array | None = None,
    unit_sqft: Array | None = None,
) -> Eligibility:
    """Return elig with the rows whose NOT FOUND values cannot bind made eligible.

    V11e WP1 FIX (lead decision 2026-11-15): a missing_inputs row whose only missing
    entries are NOT FOUND upper bounds (lot coverage, height) and whose envelope at
    the most permissive values (coverage 1, no height limit) is still below the
    option's minimum has a known answer, 0 units: it becomes eligible, its reason
    says CANNOT_BIND and names the values. Nothing is filled: fields are untouched
    and the real envelope then gives 0 (it can only give fewer units). The ADU and
    every other row are returned as they are.
    """
    if option not in UNIT_OPTIONS:
        return elig
    rows = (elig.status == "missing_inputs") & only_upper_bounds(elig.missing_bits)
    if not rows.any():
        return elig
    cfg = settings or default_settings()
    at = np.flatnonzero(rows)
    loose = {k: np.asarray(v)[at] for k, v in fields.items()}
    loose["lot_coverage_max"] = np.ones(len(at))
    for name in STORY_FIELDS[option]:  # no height limit (finite: 0 x inf is NaN)
        loose[name] = np.full(len(at), NO_HEIGHT_LIMIT)
    sqft = None if unit_sqft is None else np.asarray(unit_sqft)[at]
    most = fit(option, loose, parcels.take(at), params, cfg, None, sqft)
    below = most.units < cfg.min_units[option]
    known = at[below]
    no_stop = dict(zip(at[below], most.limit[below] == _CODE["no_stop"], strict=True))
    small = dict(zip(at[below], most.limit[below] == _CODE["min_lot"], strict=True))
    if not len(known):
        return elig
    status = elig.status.copy()
    reason = elig.reason.copy()
    missing = elig.missing.copy()
    bits = elig.missing_bits.copy()
    status[known] = "eligible"
    for i in known:
        missing_i = missing[i]
        missing[i] = ()
        if no_stop[i]:  # WP3a FIX: the stop distance, not the envelope, gives 0
            why = "no transit stop within the rule distance, so 0 units at any value"
        elif small[i]:  # WP2b FIX: the cited minimum lot area, not coverage, gives 0
            why = "the lot is below the cited minimum lot area, so 0 units at any value"
        else:
            why = (
                f"below the minimum {cfg.min_units[option]:g} units at coverage 1 "
                "and no height limit"
            )
        reason[i] = f"{CANNOT_BIND}: {', '.join(missing_i)}; {why}"
    bits[known] = 0
    return replace(
        elig,
        status=status,
        eligible=status == "eligible",
        reason=reason,
        missing=missing,
        missing_bits=bits,
    )


def units_that_fit(
    option: str,
    fields: Mapping[str, Array],
    parcels: pa.Table,
    params: Mapping[str, float],
    settings: EnvelopeSettings | None = None,
    living: Array | None = None,
) -> Array:
    """Return the units of one option that fit on each parcel (0 when nothing fits)."""
    return fit(option, fields, parcels, params, settings, living).units
