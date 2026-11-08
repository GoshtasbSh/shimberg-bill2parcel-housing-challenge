"""This module runs the envelope step: how many units of each option fit on a lot.

Units are the smallest of the per-lot cap, the density limit, the building volume
(lot x coverage x stories / unit size) and the option's range; an ADU fits when its
footprint fits within lot coverage beside the house. Session 04 made it.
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
from b2p.eligibility import STORY_FIELDS, UNIT_CAP_FIELDS, existing_living_area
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
)
_CODE = {name: np.int8(i) for i, name in enumerate(LIMITS)}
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
        )


@cache
def default_settings() -> EnvelopeSettings:
    """Return the settings of the default assumption set (fl-2026q3.yaml), once."""
    return EnvelopeSettings.from_assumptions(default_assumptions())


@dataclass(frozen=True)
class Fit:
    """Units that fit per parcel (int64, 0 when nothing fits) and why (LIMITS index)."""

    option: str
    units: Array
    limit: Array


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


def _coverage(fields: Mapping[str, Array], cfg: EnvelopeSettings) -> Array:
    cov = np.asarray(fields["lot_coverage_max"], dtype=np.float64)
    return np.where(np.isnan(cov), cfg.coverage_not_found, cov)


def _floor(x: Array) -> Array:
    return np.floor(x * (1.0 + _EPS))


def adu_size(fields: Mapping[str, Array], params: Mapping[str, float]) -> Array | float:
    """Return the ADU floor area: unit_sqft_adu, capped where today's ordinance
    records a size cap (adu_max_size_sqft, V12 FI-23; NaN or absent: no cap)."""
    size = _positive(params, "unit_sqft_adu")
    cap = fields.get("adu_max_size_sqft")
    if cap is None:
        return size
    return np.fmin(np.asarray(cap, dtype=np.float64), size)


def adu_fits(
    fields: Mapping[str, Array],
    parcels: pa.Table,
    params: Mapping[str, float],
    settings: EnvelopeSettings | None = None,
    living: Array | None = None,
) -> Array:
    """Return True where an ADU footprint fits within lot coverage beside the house.

    Room is lot_sqft x lot_coverage_max - living_area / existing_stories; the ADU
    needs the larger of the rule's adu_min_size_sqft and the ADU size (adu_size).
    """
    cfg = settings or default_settings()
    size = adu_size(fields, params)
    need = np.fmax(np.asarray(fields["adu_min_size_sqft"], dtype=np.float64), size)
    lot = _column(parcels, "lot_sqft")
    house = existing_living_area(parcels) if living is None else living
    room = lot * _coverage(fields, cfg) - house / cfg.existing_stories
    ok = np.isfinite(lot) & (lot > 0) & (room >= need * (1.0 - _EPS))
    return np.asarray(ok, dtype=bool)


def fit(
    option: str,
    fields: Mapping[str, Array],
    parcels: pa.Table,
    params: Mapping[str, float],
    settings: EnvelopeSettings | None = None,
    living: Array | None = None,
) -> Fit:
    """Return the units of one option that fit on each parcel, and the binding limit.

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
        return Fit(option=option, units=units, limit=limit)
    if option not in UNIT_OPTIONS:
        raise ValueError(f"no envelope for option {option!r}; use adu or a unit option")
    unit_sqft = _positive(params, "unit_sqft_multi")
    lot = _column(parcels, "lot_sqft")
    known = np.isfinite(lot) & (lot > 0)
    area = np.where(known, lot, 0.0)
    transit = option == "transit_multifamily"
    if transit:
        dist = _column(parcels, "transit_dist_m")
        with np.errstate(invalid="ignore"):
            near = dist <= np.asarray(fields["transit_distance_m"], dtype=np.float64)
    else:
        near = np.ones(len(lot), dtype=bool)

    cap = _floor(_largest(fields, UNIT_CAP_FIELDS[option]))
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
    density = _floor(density)
    density = np.where(np.isnan(density), np.inf, np.maximum(density, 0.0))

    stories = _largest(fields, STORY_FIELDS[option])
    stories = np.where(np.isnan(stories), cfg.stories_not_found, stories)
    coverage = np.maximum(_coverage(fields, cfg), 0.0)
    volume = _floor(area * coverage * stories / unit_sqft)
    volume = np.maximum(volume, 0.0)

    top = np.full(len(lot), float(cfg.max_units[option]))
    stack = np.stack((cap, density, volume, top))
    first = np.argmin(stack, axis=0)
    envelope = np.take_along_axis(stack, first[None, :], axis=0)[0]

    fits = known & near & (envelope >= cfg.min_units[option])
    units = np.where(fits, envelope, 0.0).astype(np.int64)
    limit = (first + _CODE["cap"]).astype(np.int8)
    limit[~fits] = _CODE["below_min"]
    limit[known & ~near] = _CODE["no_stop"]
    limit[~known] = _CODE["missing"]
    return Fit(option=option, units=units, limit=limit)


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
