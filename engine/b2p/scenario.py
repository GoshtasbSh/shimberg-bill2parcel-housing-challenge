"""This module turns a rules file and the baseline zoning lookup into parcel values.

It reads assumptions/baseline-zoning.yaml (today's zoning per jurisdiction x zoning
class, each value cited, PROXY or NOT FOUND), checks the pro forma keys of an
assumption set, applies approved rules. Session 04 made it so eligibility, envelope and
pro forma read one resolved scenario. Session V12 (D-1.40, D-1.22, D-1.28, D-1.31)
keyed the baseline by jurisdiction (municipality, or the unincorporated county) and
class, so Gainesville's values apply to Gainesville only; a value NOT FOUND for a
jurisdiction takes the class PROXY (labelled), and ADUs today follow each
jurisdiction's ordinance, with `unknown` run as a two-arm switch outside the draws.
"""

import datetime as dt
import hashlib
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from functools import cache, cached_property
from pathlib import Path
from typing import TYPE_CHECKING, Any, Literal, get_args

import numpy as np
import numpy.typing as npt
import pyarrow as pa  # type: ignore[import-untyped]
import pyarrow.compute as pc  # type: ignore[import-untyped]
from pydantic import BaseModel, ConfigDict, Field, model_validator

from b2p import states
from b2p.assumptions import AssumptionSet, load_assumptions
from b2p.fields import REGISTRY
from b2p.options import BUILD_OPTIONS, UNIT_OPTIONS
from b2p.rules import Rule, RulesFile, Semver, Slug, read_yaml

if TYPE_CHECKING:
    from b2p.reftables import RefTable

Array = npt.NDArray[Any]

_STRICT = ConfigDict(extra="forbid", allow_inf_nan=False, frozen=True)
SQFT_PER_ACRE = 43_560.0

ZONING_CLASSES: tuple[str, ...] = (
    "single_family",
    "two_family",
    "multifamily",
    "mixed",
    "commercial",
    "agricultural",
    "industrial",
    "other",
)
# A rules narrowing may name a group; "residential" is every class whose district allows
# dwellings by right as a principal use (the transit benchmark narrows to it).
CLASS_GROUPS: dict[str, tuple[str, ...]] = {
    "residential": ("single_family", "two_family", "multifamily", "mixed"),
}

BASELINE_KEYS: tuple[str, ...] = (
    "max_units_by_right",
    "min_lot_per_unit_sqft",
    "lot_coverage_max",
    "height_max_stories",
    "parking_min_per_unit",
    "adu_allowed",
    "adu_by_right",
    "approval_by_right",
)
BOOL_KEYS = frozenset({"adu_allowed", "adu_by_right", "approval_by_right"})
# Statewide zoning estimate (team lead 2026-12-03, D1): the keys the estimate block
# may set for a county with no zoning table of its own; the by-right single-family
# permission is not a baseline key but the estimate gives it too.
ESTIMATE_KEYS: tuple[str, ...] = (*BASELINE_KEYS, "sf_detached_by_right")
_ADU_KEYS = ("adu_allowed", "adu_by_right")
# Baseline key -> resolved field name. Registry names where one exists; the keys
# max_units_by_right and adu_allowed have no registry field and keep their names.
BASELINE_FIELD: dict[str, str] = {
    "max_units_by_right": "max_units_by_right",
    "min_lot_per_unit_sqft": "min_lot_per_unit_sqft",
    "lot_coverage_max": "lot_coverage_max",
    "height_max_stories": "height_max_stories",
    "parking_min_per_unit": "parking_min_per_unit",
    "adu_allowed": "adu_allowed",
    "adu_by_right": "adu_allowed_by_right",
    "approval_by_right": "approval_by_right",
}
# Registry fields whose value today is the district's own limit (a baseline key).
TODAY_COPIES: dict[str, str] = {
    "mm_max_units": "max_units_by_right",
    "transit_max_units": "max_units_by_right",
    "mm_max_stories": "height_max_stories",
    "transit_max_stories": "height_max_stories",
    "adu_parking_spaces": "parking_min_per_unit",
}
# V12 (D-1.40, FI-23): the recorded ADU limits of an `allowed with limits` ordinance,
# as per-parcel fields of today (NaN: no limit). adu_max_size_sqft caps the ADU floor
# area (envelope and pro forma); adu_min_lot_sqft makes a smaller lot ADU-ineligible.
# A rule that allows ADUs (benchmark 1) lifts both on the parcels it covers.
ADU_LIMIT_FIELDS: tuple[str, ...] = ("adu_max_size_sqft", "adu_min_lot_sqft")


def _cap_floor(bill: dict[str, Any]) -> None:
    """V20-check (lead decision 2026-11-22): adu_min_size_sqft is a floor on the ADU
    size cap ("ADUs of at least 600 square feet are allowed", handbook Benchmark 1),
    so a bill cap below it rises to it; no cap (NaN) stays no cap."""
    floor, cap = bill.get("adu_min_size_sqft"), bill.get("adu_max_size_sqft")
    if floor is None or cap is None:
        return
    f, c = np.asarray(floor, np.float64), np.asarray(cap, np.float64)
    both = np.isfinite(f) & np.isfinite(c)
    if both.any():
        bill["adu_max_size_sqft"] = np.where(both, np.maximum(c, f), c)


# V11e: today's setbacks per parcel in ft (BaselineRow.setbacks); no bill rule sets
# them, so the bill side keeps today's arrays.
SETBACK_FIELDS: tuple[str, ...] = (
    "front_setback_ft",
    "side_setback_ft",
    "rear_setback_ft",
)

# D-1.40: ADUs today; `unknown` (no ordinance found) runs as the two arms below.
ADU_STATUSES: tuple[str, ...] = (
    "allowed",
    "allowed with limits",
    "not allowed",
    "unknown",
)
_UNKNOWN = ADU_STATUSES.index("unknown")
AduStatus = Literal["allowed", "allowed with limits", "not allowed", "unknown"]
# FI-18: the arm "ADUs not allowed where no ordinance is found" comes first (under
# s.163.31771(3) F.S. ADU permission comes from a local ordinance), then "allowed".
# The arm is a run setting, never a draws (Sobol) dimension; arms are never averaged.
AduArm = Literal["not_allowed", "allowed"]
ADU_ARMS: tuple[AduArm, ...] = ("not_allowed", "allowed")
# Team lead 2026-11-07 (decision 2): a value the code states with and without public
# water/sewer runs as two arms, served first (the headline) until a cited service
# layer exists. A cell without an unserved value is the same in both arms.
UTILITY_ARMS: tuple[str, ...] = ("served", "unserved")
UTILITY_LABEL = "utility-conditional"

# The source kind of every resolved value of today (D-1.40): the jurisdiction's own
# code (a cited or derived value), the class PROXY (or a labelled estimate sweep),
# NOT FOUND, or a value set in the UI settings panel.
SOURCE_KINDS: tuple[str, ...] = ("citation", "PROXY", "NOT FOUND", "user")
CITATION, PROXY, NOT_FOUND, USER = range(4)
_KIND_OF: dict[str, int] = {
    "citation": CITATION,
    "derived": CITATION,
    "proxy": PROXY,
    "estimate": PROXY,
    "not_found": NOT_FOUND,
    "user": USER,
}
PROXY_NOTE = "proxy precision measured in Alachua only"


def proxy_label(jurisdiction: str) -> str:
    """Return the D-1.40 label of a PROXY value in one jurisdiction."""
    return f"today's zoning NOT FOUND for {jurisdiction}: PROXY ({PROXY_NOTE})"


ESTIMATE_NOTE = "statewide zoning estimate from Alachua's cited rows of the class"


def estimate_label(jurisdiction: str) -> str:
    """Return the label of a value a parcel of a county with no zoning table takes
    from the statewide estimate block (team lead 2026-12-03, D1)."""
    return (
        f"today's zoning NOT FOUND for {jurisdiction} (no zoning table for this "
        f"county): estimate ({ESTIMATE_NOTE})"
    )


PRO_FORMA_KEYS: tuple[str, ...] = (
    "hard_cost_per_sqft",
    "hard_cost_scale_1_to_4_units",
    "hard_cost_scale_5_plus_units",
    "soft_cost_share",
    "builder_margin",
    # V11e WP2d: the for-sale stack (options valued for sale; derived, fixed).
    "soft_cost_share_for_sale",
    "builder_margin_for_sale",
    "cap_rate",
    "rent_premium_new_build",
    "operating_expense_share",
    "vacancy_rate",
    "demolition_cost_per_sqft",
    "parking_cost_surface_per_space",
    "parking_cost_structured_per_space",
    "review_cost_discretionary_usd",
    "unit_sqft_adu",
    "unit_sqft_multi",
    "bedrooms_adu",
    "bedrooms_multi",
    "breakeven_multiplier_min",
    "breakeven_multiplier_max",
    # V14b (D-1.17): construction financing.
    "interest_rate",
    "loan_to_cost",
    "loan_to_value_cap_1_to_4_units",
    "loan_to_value_cap_5_plus_units",
    "construction_months_1_unit",
    "construction_months_2_to_4_units",
    "construction_months_5_plus_units",
    # V14b (D-1.18): the wind insurance multiplier (a drawn estimate).
    "wind_insurance_multiplier",
)


class BaselineSource(BaseModel):
    """Where one value comes from. citation and derived name the jurisdiction's code
    section (no ordinance text is shipped); estimate and proxy carry the sweep range;
    proxy also names the jurisdictions its rows came from (at least two, so no single
    city's value stands in for another jurisdiction)."""

    model_config = _STRICT

    kind: Literal["citation", "derived", "estimate", "proxy", "not_found", "user"]
    url: str | None = None
    section: str | None = None
    read_date: dt.date | None = None
    district: str | None = None
    note: str | None = None
    low: float | None = None
    high: float | None = None
    rows: int | None = Field(default=None, ge=1)
    jurisdictions: tuple[str, ...] = ()

    @model_validator(mode="after")
    def _source_is_complete(self) -> "BaselineSource":
        if self.kind in ("citation", "derived"):
            if not (self.url or "").strip() or not (self.section or "").strip():
                raise ValueError(f"a {self.kind} source needs a url and a section")
            if self.read_date is None:
                raise ValueError(f"a {self.kind} source needs a read_date")
        if self.kind in ("estimate", "proxy"):
            if not (self.note or "").strip():
                raise ValueError(f"an {self.kind} source needs a note")
            if (self.low is None) != (self.high is None):
                raise ValueError("a sweep needs both low and high")
            if self.low is not None and self.high is not None and self.low > self.high:
                raise ValueError("a sweep low is above its high")
        if self.kind == "proxy" and (
            len(set(self.jurisdictions)) < 2 or self.rows is None
        ):
            raise ValueError("a PROXY needs cited rows from at least two jurisdictions")
        if self.kind == "not_found" and "NOT FOUND" not in (self.note or ""):
            raise ValueError("a not_found source needs a note saying NOT FOUND and why")
        if self.kind == "user" and not (self.note or "").strip():
            raise ValueError("a user source needs a note")
        return self


class BaselineValue(BaseModel):
    model_config = _STRICT

    value: bool | float | None
    source: BaselineSource
    unserved: float | None = None  # the value without public water/sewer (V12)
    # V11d: "none" = the cited code sets no per-lot dwelling count (max_units_by_right
    # only): no value, citation kind, and a known "no cap" for the engine (density
    # governs), never NOT FOUND and never a PROXY.
    # Left out of dumps when None, so tables without it keep their bytes and hashes.
    per_lot_cap: Literal["none"] | None = Field(
        default=None, exclude_if=lambda v: v is None
    )
    # V11e WP3a: "none" = the cited code sets no lot coverage maximum
    # (lot_coverage_max only): no value, citation kind; the engine reads coverage 1
    # (the setbacks, or the whole lot where they are NOT FOUND, bound the footprint).
    # Left out of dumps when None.
    coverage: Literal["none"] | None = Field(
        default=None, exclude_if=lambda v: v is None
    )
    # V11d: on max_units_by_right only, any kind: the cited units-per-building limit
    # (a multi-unit building option needing more is not allowed). Left out when None.
    per_building_max: float | None = Field(
        default=None, gt=0, exclude_if=lambda v: v is None
    )

    @model_validator(mode="after")
    def _not_found_has_no_value(self) -> "BaselineValue":
        if self.source.kind == "not_found" and self.value is not None:
            raise ValueError("a NOT FOUND value must be null")
        if self.per_lot_cap is not None and (
            self.value is not None or self.source.kind != "citation"
        ):
            raise ValueError("per_lot_cap none needs a cited source and no value")
        if self.coverage is not None and (
            self.value is not None or self.source.kind != "citation"
        ):
            raise ValueError("coverage none needs a cited source and no value")
        if self.unserved is not None and (
            isinstance(self.value, bool)
            or self.value is None
            or self.source.kind not in ("citation", "derived")
        ):
            raise ValueError("an unserved value needs a cited served number beside it")
        return self


class AduLimits(BaseModel):
    """The recorded limits of an ADU ordinance (FI-23) the engine applies: a size cap
    in sq ft, a share of the principal dwelling's living area (combined with the cap
    by the lesser or the greater, as the code says) and a lot minimum. Conditions it
    cannot apply (owner occupancy, a FLU condition) are listed in not_applied."""

    model_config = _STRICT

    max_size_sqft: float | None = Field(default=None, gt=0)
    max_size_share: float | None = Field(default=None, gt=0, le=1)
    combine: Literal["lesser", "greater"] | None = None
    min_lot_sqft: float | None = Field(default=None, gt=0)
    not_applied: str | None = None
    source: BaselineSource

    @model_validator(mode="after")
    def _combine_fits(self) -> "AduLimits":
        both = self.max_size_sqft is not None and self.max_size_share is not None
        if both != (self.combine is not None):
            raise ValueError("combine is set exactly when a cap and a share are both")
        if self.max_size_share is not None and self.max_size_sqft is None:
            raise ValueError("a share of the living area needs a sq ft cap beside it")
        if self.source.kind not in ("citation", "derived", "user"):
            raise ValueError("ADU limits come from a cited ordinance section")
        return self


class Setbacks(BaseModel):
    """The front, side and rear setbacks of a district in ft (V11e, County Sec.
    407.02(a)); each cited, derived (the smallest value a conditional text states)
    or with no value. The envelope bounds the footprint only where all three have a
    value and the parcel is in this district; a missing one is never a PROXY."""

    model_config = _STRICT

    front: BaselineValue
    side: BaselineValue
    rear: BaselineValue

    @model_validator(mode="after")
    def _numbers(self) -> "Setbacks":
        for name in ("front", "side", "rear"):
            item = getattr(self, name)
            if isinstance(item.value, bool) or (
                item.value is not None and item.value < 0
            ):
                raise ValueError(f"{name} setback must be a number of ft, not negative")
        return self


# V11e b1: today's per-parcel bit mask of permitted options (bit OPTION_BITS[o]).
PERMITTED_FIELD = "permitted_options_mask"

# V11e WP3 rest: development compatibility near listed districts (Gainesville Sec.
# 30-4.8). The rule's numbers are edited in layers/zoning-rules/rules.yaml
# (compatibility) and reach the baseline (BaselineTable.compatibility); the store
# holds each lot's edge-to-edge distance to the nearest listed-district parcel
# (parcel column compat_dist_m, b2p.parcels), so the distance is edited without a
# store rebuild. COMPAT_RULE_FIELD is today's index of the rule that applies.
COMPAT_COLUMN = "compat_dist_m"
COMPAT_RULE_FIELD = "compat_rule"
COMPAT_STORY_FIELDS = ("height_max_stories", "mm_max_stories", "transit_max_stories")
FT_TO_M = 0.3048


def compat_text(rule: "CompatibilityRule") -> str:
    """Return the start of the reason a compatibility rule's refusal gives."""
    return (
        f"{rule.source.section}: within {rule.distance_ft:g} ft of "
        f"{' or '.join(rule.neighbour_codes)} multi-family is at most "
        f"{rule.units_per_building_max:g} units per building"
    )


def compat_distance(parcels: pa.Table, n: int) -> Array:
    """Return compat_dist_m in metres (NaN where absent or NULL: an older store, or
    a lot no rule covers)."""
    if COMPAT_COLUMN not in parcels.column_names:
        return np.full(n, np.nan)
    col = pc.cast(parcels.column(COMPAT_COLUMN), pa.float64())
    return np.asarray(col.to_numpy(zero_copy_only=False), dtype=np.float64)


def option_bits() -> dict[str, int]:
    """Return each option's bit in a permitted-options mask (b2p.options order)."""
    from b2p.options import BY_NAME

    return {name: i for i, name in enumerate(BY_NAME)}


def permitted_mask(options: Sequence[str]) -> int:
    """Return the bit mask of the listed options."""
    bits = option_bits()
    return sum(1 << bits[o] for o in set(options))


class PermittedOptions(BaseModel):
    """V11e b1 (lead decision 2026-11-16): the unit options a district's quoted use
    table permits (b2p.options names); every other option is not allowed on the
    district's own parcels. Cited only; a district without a quoted list has none."""

    model_config = _STRICT

    options: tuple[str, ...] = Field(min_length=1)
    source: BaselineSource

    @model_validator(mode="after")
    def _known(self) -> "PermittedOptions":
        from b2p.options import BY_NAME

        unknown = [o for o in self.options if o not in BY_NAME]
        if unknown:
            raise ValueError(f"permitted_options lists unknown options {unknown}")
        if self.source.kind != "citation":
            raise ValueError("permitted_options must be cited")
        return self


class BaselineRow(BaseModel):
    """Today's zoning of one jurisdiction and class: the values of one district."""

    model_config = _STRICT

    jurisdiction: str
    zoning_class: str
    district: str
    district_name: str
    zone_codes: tuple[str, ...] = ()
    parcels: int = Field(ge=0)
    pick: str
    # V11d WP4: set only on a code row (BaselineTable.code_rows): the one full zone
    # code whose parcels take this row instead of the class pick. Left out of dumps
    # when None, so tables without code rows keep their bytes and hashes.
    zone_code: str | None = Field(default=None, exclude_if=lambda v: v is None)
    max_units_by_right: BaselineValue
    min_lot_per_unit_sqft: BaselineValue
    lot_coverage_max: BaselineValue
    height_max_stories: BaselineValue
    parking_min_per_unit: BaselineValue
    adu_allowed: BaselineValue
    adu_by_right: BaselineValue
    approval_by_right: BaselineValue
    adu_status: AduStatus
    adu_status_source: BaselineSource
    adu_limits: AduLimits | None = None
    # V11e: left out of dumps when None, so tables without setbacks keep their bytes.
    setbacks: Setbacks | None = Field(default=None, exclude_if=lambda v: v is None)
    # V11e WP2b: whether the district permits a single-family dwelling by right (a
    # quoted use table, or derived from the one-dwelling definition) and its cited
    # minimum lot area in sq ft; left out of dumps when None.
    sf_detached_by_right: BaselineValue | None = Field(
        default=None, exclude_if=lambda v: v is None
    )
    min_lot_area: BaselineValue | None = Field(
        default=None, exclude_if=lambda v: v is None
    )
    # V11e WP2: the jurisdiction's cited surface stall area in sq ft.
    parking_stall: BaselineValue | None = Field(
        default=None, exclude_if=lambda v: v is None
    )
    # V11e WP2c: the aisle share per space (sq ft) for spaces above 4 units.
    parking_aisle: BaselineValue | None = Field(
        default=None, exclude_if=lambda v: v is None
    )
    # V11e b1: the options the district's quoted use table permits.
    permitted_options: PermittedOptions | None = Field(
        default=None, exclude_if=lambda v: v is None
    )

    @model_validator(mode="after")
    def _value_types_fit(self) -> "BaselineRow":
        if self.zoning_class not in ZONING_CLASSES:
            raise ValueError(f"unknown zoning class {self.zoning_class!r}")
        for key in BASELINE_KEYS:
            if key != "max_units_by_right" and getattr(self, key).per_building_max:
                raise ValueError(
                    f"{self.district} {key}: per_building_max is for "
                    "max_units_by_right only"
                )
            if key != "lot_coverage_max" and getattr(self, key).coverage:
                raise ValueError(
                    f"{self.district} {key}: coverage none is for lot_coverage_max only"
                )
            if key != "max_units_by_right" and getattr(self, key).per_lot_cap:
                raise ValueError(
                    f"{self.district} {key}: per_lot_cap is for max_units_by_right only"
                )
            value = getattr(self, key).value
            if value is None:
                continue
            if (key in BOOL_KEYS) != isinstance(value, bool):
                kind = "true or false" if key in BOOL_KEYS else "a number"
                raise ValueError(f"{self.district} {key} must be {kind}")
            if not isinstance(value, bool) and value < 0:
                raise ValueError(f"{self.district} {key} must not be negative")
        sf = self.sf_detached_by_right
        if sf is not None and sf.value is not None and not isinstance(sf.value, bool):
            raise ValueError(
                f"{self.district} sf_detached_by_right must be true or false"
            )
        lot = self.min_lot_area
        if lot is not None and (isinstance(lot.value, bool) or (lot.value or 0) < 0):
            raise ValueError(
                f"{self.district} min_lot_area must be sq ft, not negative"
            )
        if self.adu_limits is not None and self.adu_status not in (
            "allowed",
            "allowed with limits",
        ):
            raise ValueError(f"{self.district}: ADU limits need ADUs allowed")
        return self


class Jurisdiction(BaseModel):
    """A municipality, or a county's unincorporated area (s.125.01055 F.S.); the key is
    the zoning-verified ZONECODE prefix (D-1.40), the place GEOID the Census place."""

    model_config = _STRICT

    id: str
    co_no: int = Field(ge=1, le=99)
    key: str = Field(min_length=1)
    name: str
    kind: Literal["unincorporated", "municipality"]
    place_geoid: str | None = None
    place_source: str | None = None
    # The full zoning-verified ZONECODEs of this jurisdiction (each starts with key);
    # a parcel with one of them belongs here (D-1.40), else its place code decides.
    zone_codes: tuple[str, ...] = ()

    @model_validator(mode="after")
    def _place_fits(self) -> "Jurisdiction":
        if self.id != f"{self.co_no:02d}-{self.key}":
            raise ValueError(f"jurisdiction id {self.id!r} is not co_no-key")
        wrong = [c for c in self.zone_codes if not c.startswith(self.key)]
        if wrong:
            raise ValueError(f"{self.id}: zone codes {wrong} lack the key prefix")
        if (self.kind == "municipality") != (self.place_geoid is not None):
            raise ValueError(f"{self.id}: a municipality, and only one, has a place")
        if self.place_geoid is not None:
            fips = states.active().state_fips
            if not (self.place_geoid.startswith(fips) and len(self.place_geoid) == 7):
                raise ValueError(f"{self.id}: place {self.place_geoid} is not {fips}")
            if not self.place_source:
                raise ValueError(f"{self.id}: a place GEOID needs its place_source")
        return self


class CompatibilityRule(BaseModel):
    """A cited development-compatibility rule (V11e WP3 rest; Gainesville Sec.
    30-4.8): lots of the jurisdiction within distance_ft (edge to edge) of a parcel
    in a neighbour district take multi-family of at most units_per_building_max
    units per building and at most stories_max stories (height_ft_max recorded).
    Edited in layers/zoning-rules/rules.yaml, then `python -m b2p.baseline_build`."""

    model_config = _STRICT

    jurisdiction: str  # a baseline jurisdiction id, e.g. 11-0103
    neighbour_codes: tuple[str, ...] = Field(min_length=1)
    distance_ft: float = Field(gt=0)
    units_per_building_max: float = Field(gt=0)
    stories_max: float = Field(gt=0)
    height_ft_max: float | None = Field(default=None, gt=0)
    source: BaselineSource

    @model_validator(mode="after")
    def _cited(self) -> "CompatibilityRule":
        if self.source.kind != "citation":
            raise ValueError("a compatibility rule must be cited")
        from b2p.parcels import COMPAT_SEARCH_M  # the store's bound (no import cycle)

        if self.distance_ft * FT_TO_M > COMPAT_SEARCH_M:
            raise ValueError(
                f"compatibility distance_ft {self.distance_ft:g} is beyond the "
                f"compat_dist_m search bound of the store ({COMPAT_SEARCH_M:g} m = "
                f"{COMPAT_SEARCH_M / FT_TO_M:g} ft): lots farther away read NULL, so "
                "the rule would undercount; raise b2p.parcels.COMPAT_SEARCH_M and "
                "rebuild the store (uv run b2p data build-store) first"
            )
        return self


class BaselineTable(BaseModel):
    model_config = _STRICT

    id: Slug
    version: Semver
    title: str
    read_date: dt.date
    source: str
    jurisdictions: tuple[Jurisdiction, ...]
    rows: tuple[BaselineRow, ...]
    proxy: dict[str, dict[str, BaselineValue]]
    # V11d WP4: rows of one exact zone code (a district that is not the class pick but
    # has its own cited values). A parcel with that code and the row's class takes it;
    # every other parcel takes its jurisdiction x class row (D-1.40 pick) as before.
    code_rows: tuple[BaselineRow, ...] = Field(
        default=(), exclude_if=lambda v: len(v) == 0
    )
    # V11e WP3 rest: cited compatibility rules (left out of dumps when none).
    compatibility: tuple[CompatibilityRule, ...] = Field(
        default=(), exclude_if=lambda v: len(v) == 0
    )
    # Statewide zoning estimate (team lead 2026-12-03, D1): per class, labelled
    # estimate values for parcels of a county with no jurisdiction in this table
    # (no zoning table of its own). Keys the class PROXY already gives are left out;
    # a key not here takes the class PROXY. Alachua parcels never read it.
    estimate: dict[str, dict[str, BaselineValue]] = Field(
        default_factory=dict, exclude_if=lambda v: len(v) == 0
    )

    @model_validator(mode="after")
    def _keys_fit(self) -> "BaselineTable":
        ids = [j.id for j in self.jurisdictions]
        if len(ids) != len(set(ids)):
            raise ValueError("a jurisdiction appears twice")
        places = [j.place_geoid for j in self.jurisdictions if j.place_geoid]
        if len(places) != len(set(places)):
            raise ValueError("a place GEOID belongs to two jurisdictions")
        uninc = [j.co_no for j in self.jurisdictions if j.kind == "unincorporated"]
        if len(uninc) != len(set(uninc)):
            raise ValueError("a county has two unincorporated jurisdictions")
        cells = [(r.jurisdiction, r.zoning_class) for r in self.rows]
        if len(cells) != len(set(cells)):
            raise ValueError("a jurisdiction and class has two rows")
        unknown = sorted({j for j, _ in cells} - set(ids))
        if unknown:
            raise ValueError(f"rows name unknown jurisdictions: {unknown}")
        if any(r.zone_code is not None for r in self.rows):
            raise ValueError("a jurisdiction x class row has no zone_code")
        own = {j.id: set(j.zone_codes) for j in self.jurisdictions}
        seen: set[str] = set()
        for r in self.code_rows:
            if r.zone_code is None:
                raise ValueError(f"code row {r.district} needs its zone_code")
            if r.jurisdiction not in own:
                raise ValueError(f"code row {r.zone_code}: unknown jurisdiction")
            if r.zone_code not in own[r.jurisdiction]:
                raise ValueError(
                    f"code row {r.zone_code} is not a zone code of {r.jurisdiction}"
                )
            if r.zone_code in seen:
                raise ValueError(f"zone code {r.zone_code} has two code rows")
            seen.add(r.zone_code)
        if set(self.proxy) != set(ZONING_CLASSES) or any(
            set(v) != set(BASELINE_KEYS) for v in self.proxy.values()
        ):
            raise ValueError("proxy needs every class and baseline key")
        for cls, values in self.proxy.items():
            for key, item in values.items():
                if item.source.kind not in ("proxy", "estimate", "not_found", "user"):
                    raise ValueError(f"proxy {cls} {key} is not PROXY or NOT FOUND")
        for cls, values in self.estimate.items():
            if cls not in ZONING_CLASSES:
                raise ValueError(f"estimate names an unknown zoning class {cls}")
            for key, item in values.items():
                if key not in ESTIMATE_KEYS:
                    raise ValueError(f"estimate {cls} has an unknown key {key}")
                if item.source.kind not in ("estimate", "user"):
                    raise ValueError(f"estimate {cls} {key} is not an estimate")
                boolean = key in BOOL_KEYS or key == "sf_detached_by_right"
                if boolean != isinstance(item.value, bool):
                    raise ValueError(
                        f"estimate {cls} {key} has a value of the wrong type"
                    )
        return self

    @cached_property
    def grids(self) -> "_Grids":
        """The 2-D lookups (jurisdiction x class) the resolver gathers from; built once
        per table (with_overrides makes a new table, so never stale)."""
        return _build_grids(self)

    def with_overrides(
        self,
        overrides: Mapping[str, Mapping[str, bool | float | None]],
        note: str = "set in the UI settings panel",
    ) -> "BaselineTable":
        """Return a copy with some values replaced and marked user set (UI settings).

        A key "<class>" sets that class in every jurisdiction (and its PROXY, so parcels
        of jurisdictions without a row get it too); "<jurisdiction id>:<class>" sets one
        row and wins over a class-wide value. Raise ValueError for an unknown class,
        jurisdiction row or baseline key.
        """
        rows = {(r.jurisdiction, r.zoning_class): r for r in self.rows}
        code = list(self.code_rows)
        proxy = {c: dict(v) for c, v in self.proxy.items()}
        estimate = {c: dict(v) for c, v in self.estimate.items()}
        wide = [(k, v) for k, v in overrides.items() if ":" not in k]
        one = [(k, v) for k, v in overrides.items() if ":" in k]
        for name, values in [*wide, *one]:
            unknown = sorted(set(values) - set(BASELINE_KEYS))
            if unknown:
                raise ValueError(f"unknown baseline keys in override: {unknown}")
            jur, _, cls = name.rpartition(":")
            if cls not in ZONING_CLASSES:
                raise ValueError(f"unknown zoning class in override: {cls}")
            if jur and (jur, cls) not in rows:
                raise ValueError(f"no baseline row for {jur} {cls} to override")
            cells = [jur] if jur else [j for j, c in rows if c == cls]
            for j in cells:
                rows[(j, cls)] = _override_row(rows[(j, cls)], values, note)
            # V11d WP4: a code row of the same jurisdiction and class takes it too.
            for i, r in enumerate(code):
                if r.zoning_class == cls and (not jur or r.jurisdiction == jur):
                    code[i] = _override_row(r, values, note)
            if not jur:
                for key, value in values.items():
                    proxy[cls][key] = _user_value(proxy[cls][key], value, note)
                    # D1: a class-wide value reaches the statewide estimate too.
                    if key in estimate.get(cls, {}):
                        estimate[cls][key] = _user_value(
                            estimate[cls][key], value, note
                        )
        data = {name: getattr(self, name) for name in type(self).model_fields}
        data |= {"rows": tuple(rows.values()), "proxy": proxy, "code_rows": tuple(code)}
        data["estimate"] = estimate
        return type(self).model_validate(data)


def _user_value(was: BaselineValue, value: bool | float | None, note: str) -> Any:
    told = f"{note}; was {was.value} ({was.source.kind})"
    return {"value": value, "source": {"kind": "user", "note": told}}


def _override_row(
    row: BaselineRow, values: Mapping[str, bool | float | None], note: str
) -> BaselineRow:
    data = {name: getattr(row, name) for name in type(row).model_fields}
    for key, value in values.items():
        data[key] = _user_value(getattr(row, key), value, note)
    return BaselineRow.model_validate(data)


@dataclass(frozen=True)
class _Grids:
    """Flat (jurisdictions + 1) x (classes + 1) lookups. The last jurisdiction row is
    a jurisdiction without a row (its class PROXY); the last class column is an
    unknown class (NOT FOUND). ADU allowed and by right hold False in `unknown`
    cells: the arm fills them at resolve time."""

    ids: tuple[str, ...]
    names: tuple[str, ...]
    values: dict[str, Array]
    not_found: dict[str, Array]
    kind: dict[str, Array]
    unserved: dict[str, Array]  # keys with a utility-conditional cell: unserved arm
    utility: dict[str, Array]  # same keys: True on utility-conditional cells
    adu_status: Array
    adu_user: Array
    cap_sqft: Array
    cap_share: Array
    cap_greater: Array
    min_lot: Array
    has_limits: bool
    per_building: Array  # V11d: cited units per building per cell, NaN none
    setback: Array  # V11e: (3, cells) front, side, rear ft of the cell's row, NaN none
    coverage_none: Array  # V11e WP3a: the cell's coverage is a cited "none" (bool)
    sf_by_right: Array  # V11e WP2b: int8 per cell, 1 yes, 0 no, -1 NOT FOUND
    min_lot_area: Array  # V11e WP2b: cited minimum lot area per cell, sq ft, NaN none
    parking_stall: Array  # V11e WP2: cited stall area per cell, sq ft, NaN none
    parking_aisle: Array  # V11e WP2c: aisle share per space per cell, sq ft, NaN none
    # V11e b1: per cell, the bit mask (OPTION_BITS) of the options its row's quoted
    # use table permits (NaN: no list) and that row's section text ("" none).
    permitted: Array
    permitted_section: tuple[str, ...]
    # V11d WP4: cells 0 .. base_size - 1 are the (jurisdictions + 1) x (classes + 1)
    # grid; code rows follow, one cell each. code_set lists their zone codes, and
    # code_cell, code_jur and code_cls (one extra -1 sentinel at the end) give each
    # code row's cell, jurisdiction index and class position. code_row maps a listed
    # zone code's position in `codes` (plus a -1 sentinel) to its code row or -1.
    base_size: int
    # V11d WP4 part 2: per cell, whether a row listing zone codes fills it, its district
    # ("" when none), and the jurisdiction id and class of the cell; pick_cell maps a
    # listed zone code's position in `codes` (plus a -1 sentinel) to the grid cell of
    # the class-pick row that lists it, or -1.
    has_row: Array
    cell_district: tuple[str, ...]
    cell_where: tuple[tuple[str, str], ...]
    pick_cell: Array
    code_set: pa.Array
    code_row: Array
    code_cell: Array
    code_jur: Array
    code_cls: Array
    # parcel -> jurisdiction lookups
    codes: pa.Array  # every listed full zone code
    code_county: Array  # [len(codes) + 1, 100] -> jurisdiction index or -1
    uninc_code: Array  # [100] co_no -> unincorporated jurisdiction code
    place_set: pa.Array  # listed place GEOIDs, then ""
    place_lut: Array  # index_in + 1 -> code: -1 unlisted place, "" -> _OUTSIDE
    # V19 (D-1.26): per listed jurisdiction, True for a municipality, and its
    # reference-table code (county FIPS for unincorporated land, else place GEOID).
    muni: Array = field(default_factory=lambda: np.zeros(0, dtype=bool))
    ref_codes: tuple[str, ...] = ()
    # Statewide zoning estimate (D1): its cells are est_start .. est_start + classes
    # - 1, after the code rows (-1: the table has none); listed_county[co_no] is True
    # for a county with a jurisdiction in the table (its parcels never take it).
    est_start: int = -1
    listed_county: Array = field(default_factory=lambda: np.zeros(100, dtype=bool))


_N_CLASS = len(ZONING_CLASSES) + 1


def _cell_value(item: BaselineValue, proxy: BaselineValue) -> BaselineValue:
    """A row value NOT FOUND for its jurisdiction takes the class PROXY when there is
    one (D-1.40 order: own code, else PROXY, else NOT FOUND). Only a not_found value
    is filled: a cited value with no number (cited text not machine-readable) is not."""
    if item.source.kind == "not_found" and proxy.source.kind != "not_found":
        return proxy
    return item


def _or_nan(value: float | None) -> float:
    return np.nan if value is None else value


def _build_grids(table: BaselineTable) -> _Grids:
    jurs = table.jurisdictions
    n_j = len(jurs) + 1
    base_size = n_j * _N_CLASS
    rows = {(r.jurisdiction, r.zoning_class): r for r in table.rows}
    # One slot per cell: (jurisdiction index, class position, row or None). The grid
    # first, in cell order (the last class column, unknown, is never read: its kind
    # and flags are overwritten by the unknown-class handling); then the code rows.
    jur_at = {j.id: i for i, j in enumerate(jurs)}
    slots: list[tuple[int, int, BaselineRow | None]] = []
    for j in range(n_j):
        for c, cls in enumerate(ZONING_CLASSES):
            slots.append((j, c, rows.get((jurs[j].id, cls)) if j < len(jurs) else None))
        slots.append((j, len(ZONING_CLASSES), None))
    for r in table.code_rows:
        slots.append((jur_at[r.jurisdiction], ZONING_CLASSES.index(r.zoning_class), r))
    # D1: one estimate cell per known class after the code rows (no row: values
    # from table.estimate, else the class PROXY).
    est_start = len(slots) if table.estimate else -1
    if table.estimate:
        slots += [(len(jurs), c, None) for c in range(len(ZONING_CLASSES))]
    size = len(slots)
    values: dict[str, Array] = {}
    not_found: dict[str, Array] = {}
    kind: dict[str, Array] = {}
    unserved: dict[str, Array] = {}
    utility: dict[str, Array] = {}
    coverage_none = np.zeros(size, dtype=bool)  # V11e WP3a
    for key in BASELINE_KEYS:
        is_bool = key in BOOL_KEYS
        vals = np.zeros(size, dtype=bool) if is_bool else np.full(size, np.nan)
        nf = np.ones(size, dtype=bool)
        kd = np.full(size, NOT_FOUND, dtype=np.int8)
        for at, (_, c, row) in enumerate(slots):
            if c == len(ZONING_CLASSES):
                continue  # unknown class: NOT FOUND
            proxy = table.proxy[ZONING_CLASSES[c]][key]
            item = proxy if row is None else _cell_value(getattr(row, key), proxy)
            if 0 <= est_start <= at:
                item = table.estimate.get(ZONING_CLASSES[c], {}).get(key, proxy)
            kd[at] = _KIND_OF[item.source.kind]
            # A cited field whose text is not machine-readable keeps its citation
            # kind (never a PROXY) with no value: NOT FOUND for the engine. A user
            # or estimate value of None stays "no limit".
            # V11d: a cited "no per-lot cap" is known (NaN, not NOT FOUND).
            nf[at] = item.source.kind == "not_found" or (
                item.value is None
                and item.source.kind in ("citation", "derived")
                and item.per_lot_cap is None
                and item.coverage is None
            )
            if item.value is not None:
                vals[at] = item.value
            elif item.coverage is not None:  # V11e: no coverage maximum, known
                vals[at] = 1.0
                coverage_none[at] = True
            if getattr(item, "unserved", None) is not None:
                if key not in unserved:
                    unserved[key] = vals  # filled with the arm's values below
                    utility[key] = np.zeros(size, dtype=bool)
                utility[key][at] = True
        values[key], not_found[key], kind[key] = vals, nf, kd
        if key in utility:
            alt = vals.copy()
            for at, (_, _, found) in enumerate(slots):
                if found is None:
                    continue
                cell: BaselineValue = getattr(found, key)
                if cell.unserved is not None:
                    alt[at] = cell.unserved
            unserved[key] = alt
    status = np.full(size, _UNKNOWN, dtype=np.int8)
    user = np.zeros(size, dtype=bool)
    cap_sqft, cap_share, min_lot = (np.full(size, np.nan) for _ in range(3))
    cap_greater = np.zeros(size, dtype=bool)
    per_building = np.full(size, np.nan)
    setback = np.full((3, size), np.nan)
    sf_by_right = np.full(size, -1, dtype=np.int8)
    min_lot_area = np.full(size, np.nan)
    parking_stall = np.full(size, np.nan)
    parking_aisle = np.full(size, np.nan)
    permitted = np.full(size, np.nan)
    permitted_section = [""] * size
    for at, (_, _, found) in enumerate(slots):
        if found is not None and found.permitted_options is not None:
            permitted[at] = float(permitted_mask(found.permitted_options.options))
            permitted_section[at] = str(found.permitted_options.source.section or "")
        if found is not None and found.parking_aisle is not None:
            aisle_value = found.parking_aisle.value
            if aisle_value is not None:
                parking_aisle[at] = float(aisle_value)
        if found is not None and found.parking_stall is not None:
            stall_value = found.parking_stall.value
            if stall_value is not None:
                parking_stall[at] = float(stall_value)
        if found is not None and found.sf_detached_by_right is not None:
            sf_value = found.sf_detached_by_right.value
            if sf_value is not None:
                sf_by_right[at] = 1 if sf_value else 0
        if 0 <= est_start <= at:  # D1: the estimate's by-right permission
            sf_est = table.estimate.get(ZONING_CLASSES[slots[at][1]], {})
            sf_item = sf_est.get("sf_detached_by_right")
            if sf_item is not None and sf_item.value is not None:
                sf_by_right[at] = 1 if sf_item.value else 0
        if found is not None and found.min_lot_area is not None:
            lot_value = found.min_lot_area.value
            if lot_value is not None:
                min_lot_area[at] = float(lot_value)
        if found is not None and found.max_units_by_right.per_building_max:
            per_building[at] = found.max_units_by_right.per_building_max
        if found is not None and found.setbacks is not None:
            for k, name in enumerate(("front", "side", "rear")):
                value = getattr(found.setbacks, name).value
                if value is not None:
                    setback[k, at] = value
    for at, (_, c, row) in enumerate(slots):
        if c == len(ZONING_CLASSES):
            continue
        cls = ZONING_CLASSES[c]
        if row is None:
            user[at] = table.proxy[cls]["adu_allowed"].source.kind == "user"
            continue
        status[at] = ADU_STATUSES.index(row.adu_status)
        user[at] = row.adu_allowed.source.kind == "user"
        lim = row.adu_limits
        if lim is not None:
            cap_sqft[at] = _or_nan(lim.max_size_sqft)
            cap_share[at] = _or_nan(lim.max_size_share)
            cap_greater[at] = lim.combine == "greater"
            min_lot[at] = _or_nan(lim.min_lot_sqft)
    # An unknown class is NOT FOUND whatever the ADU status says.
    status[_N_CLASS - 1 : base_size : _N_CLASS] = _UNKNOWN
    m = len(table.code_rows)
    code_cell = np.full(m + 1, -1, dtype=np.intp)
    code_jur = np.full(m + 1, -1, dtype=np.int32)
    code_cls = np.full(m + 1, -1, dtype=np.int8)
    for k, r in enumerate(table.code_rows):
        code_cell[k] = base_size + k
        code_jur[k] = jur_at[r.jurisdiction]
        code_cls[k] = ZONING_CLASSES.index(r.zoning_class)
    codes = sorted({c for j in jurs for c in j.zone_codes})
    code_at = {c: i for i, c in enumerate(codes)}
    # A row that lists no zone codes (a planted or legacy table) covers its whole cell,
    # so only rows that list their district's codes can be a pick for other codes.
    has_row = np.array([r is not None and bool(r.zone_codes) for _, _, r in slots])
    cell_district = tuple("" if r is None else r.district for _, _, r in slots)
    cell_where = tuple(
        (
            jurs[j].id if j < len(jurs) else "",
            ZONING_CLASSES[c] if c < len(ZONING_CLASSES) else "",
        )
        for j, c, _ in slots
    )
    pick_cell = np.full(len(codes) + 1, -1, dtype=np.intp)
    for at, (_, _, picked) in enumerate(slots[:base_size]):
        for zc in () if picked is None else picked.zone_codes:
            if zc in code_at:
                pick_cell[code_at[zc]] = at
    code_row = np.full(len(codes) + 1, -1, dtype=np.intp)
    for k, r in enumerate(table.code_rows):
        if r.zone_code is not None:  # always set: BaselineTable checks code rows
            code_row[code_at[r.zone_code]] = k
    code_county = np.full((len(codes) + 1, 100), -1, dtype=np.int32)
    uninc_code = UNLISTED_COUNTY + np.arange(100, dtype=np.int32)
    places: list[str] = []
    place_jur: list[int] = []
    for j, jur in enumerate(jurs):
        for zc in jur.zone_codes:
            code_county[code_at[zc], jur.co_no] = j
        if jur.kind == "unincorporated":
            uninc_code[jur.co_no] = j
        elif jur.place_geoid is not None:
            places.append(jur.place_geoid)
            place_jur.append(j)
    lut = np.array([UNLISTED_PLACE, *place_jur, _OUTSIDE], dtype=np.int32)
    listed_county = np.zeros(100, dtype=bool)
    for jur in jurs:
        listed_county[int(jur.co_no)] = True
    return _Grids(
        ids=tuple(j.id for j in jurs),
        names=tuple(j.name for j in jurs),
        values=values,
        not_found=not_found,
        kind=kind,
        unserved=unserved,
        utility=utility,
        adu_status=status,
        adu_user=user,
        cap_sqft=cap_sqft,
        cap_share=cap_share,
        cap_greater=cap_greater,
        min_lot=min_lot,
        has_limits=bool(np.isfinite(cap_sqft).any() or np.isfinite(min_lot).any()),
        per_building=per_building,
        setback=setback,
        coverage_none=coverage_none,
        sf_by_right=sf_by_right,
        min_lot_area=min_lot_area,
        parking_stall=parking_stall,
        parking_aisle=parking_aisle,
        permitted=permitted,
        permitted_section=tuple(permitted_section),
        base_size=base_size,
        has_row=has_row,
        cell_district=cell_district,
        cell_where=cell_where,
        pick_cell=pick_cell,
        code_set=pa.array([r.zone_code for r in table.code_rows], pa.string()),
        code_row=code_row,
        code_cell=code_cell,
        code_jur=code_jur,
        code_cls=code_cls,
        codes=pa.array(codes, pa.string()),
        code_county=code_county,
        uninc_code=uninc_code,
        place_set=pa.array([*places, ""], pa.string()),
        place_lut=lut,
        muni=np.array([j.kind != "unincorporated" for j in jurs], dtype=bool),
        ref_codes=tuple(_ref_code(j) for j in jurs),
        est_start=est_start,
        listed_county=listed_county,
    )


def _ref_code(jur: Any) -> str:
    """The reference-table code of a listed jurisdiction (V19, b2p.reftables)."""
    if jur.kind == "unincorporated":
        return states.active().county_fips.get(int(jur.co_no), "")
    return jur.place_geoid or ""


# Jurisdiction codes of parcels without a row of their own; listed jurisdictions are
# 0 .. len(ids) - 1. An unlisted county's unincorporated area is UNLISTED_COUNTY +
# co_no, so two counties never share one (their values are both the class PROXY).
NO_POINT = -1  # no parcel point or no county: the jurisdiction is unknown
UNLISTED_PLACE = -2  # a municipality (place GEOID) without a row
UNLISTED_COUNTY = 1_000
_OUTSIDE = -3  # internal: outside every place, so the county's unincorporated area


@dataclass(frozen=True)
class ParcelIndex:
    """Each parcel's jurisdiction and class positions in a table's grids, computed
    once per parcels table (the run passes it to every resolve; Session V12 perf)."""

    ids: tuple[str, ...]
    jurisdiction: Array  # int32 code (see NO_POINT, UNLISTED_*)
    cls: Array  # int8 class position; len(ZONING_CLASSES) is unknown
    cell: Array  # intp flat grid position
    place_geoid: pa.ChunkedArray | None  # for the label of an unlisted place
    # V11d WP4 part 2: True where the parcel's values come from the D-1.40 class pick
    # (a row of its jurisdiction and class that is not its own district: another or
    # no zone code); its cited values are then PROXY for this parcel.
    fallback: Array = field(default_factory=lambda: np.zeros(0, dtype=bool))

    def name(self, names: tuple[str, ...], i: int) -> str:
        """Return the jurisdiction name of parcel i."""
        code = int(self.jurisdiction[i])
        if 0 <= code < len(names):
            return names[code]
        if code >= UNLISTED_COUNTY:
            return f"unincorporated county (DOR county {code - UNLISTED_COUNTY})"
        if code == UNLISTED_PLACE and self.place_geoid is not None:
            return f"municipality (Census place {self.place_geoid[i].as_py()})"
        return "unknown jurisdiction (no parcel point)"


_CLASS_SET = pa.array(ZONING_CLASSES, pa.string())


def _class_index(parcels: pa.Table) -> Array:
    """Return each parcel's class position; unknown or NULL gets len(ZONING_CLASSES)."""
    index = pc.index_in(parcels.column("zoning_class"), value_set=_CLASS_SET)
    return _ints(index, len(ZONING_CLASSES)).astype(np.int8)


def _column(parcels: pa.Table, name: str) -> pa.ChunkedArray | None:
    return parcels.column(name) if name in parcels.column_names else None


def _ints(found: Any, missing: int) -> Array:
    """Return an Arrow int32 result (index_in) as numpy with NULL as missing, read
    from the value buffer (about 4x faster than fill_null and to_numpy)."""
    arr = found.combine_chunks() if isinstance(found, pa.ChunkedArray) else found
    if arr.type != pa.int32():
        arr = pc.cast(arr, pa.int32())
    end = len(arr) + arr.offset
    values = np.frombuffer(arr.buffers()[1], dtype=np.int32, count=end)[arr.offset :]
    if arr.null_count:
        valid = np.asarray(arr.is_valid(), dtype=bool)
        return np.where(valid, values, np.int32(missing))
    return values.copy()


def index_parcels(table: BaselineTable, parcels: pa.Table) -> ParcelIndex:
    """Return each parcel's jurisdiction and class positions, vectorized.

    Jurisdiction, in order: a verified zone code's prefix (with the parcel's county);
    else a place GEOID of a listed municipality; else, outside every place, the
    county's unincorporated area; else (no point) unknown. A missing column counts as
    NULL. Raise nothing for an unknown place or county: it gets an UNLISTED code.
    """
    g = table.grids
    n = parcels.num_rows
    cls = _class_index(parcels)
    co = _column(parcels, "co_no")
    co_no = np.zeros(n, dtype=np.intp) if co is None else _ints(co, 0).clip(0, 99)
    place = _column(parcels, "place_geoid")
    if place is None:
        jur = np.full(n, NO_POINT, dtype=np.int32)
    else:
        # One hash pass: a listed place, "" (outside every place) or neither.
        at = _ints(pc.index_in(place, value_set=g.place_set), -1)
        jur = g.place_lut[at + 1]
        jur = np.where(jur == _OUTSIDE, g.uninc_code[co_no], jur)
        if place.null_count:
            valid = np.asarray(place.is_valid(), dtype=bool)
            jur = np.where(valid | (jur >= 0), jur, NO_POINT)
        if co is not None:
            lost = (co_no == 0) & ((jur < 0) | (jur >= UNLISTED_COUNTY))
            jur = np.where(lost, NO_POINT, jur)
    code = _column(parcels, "zoning_code")
    if code is not None and len(g.codes) and code.null_count < n:
        # A full zone code listed under a jurisdiction (its key is the prefix); the
        # county must match. Code -1 reads the all -1 last row.
        code_at = _ints(pc.index_in(code, value_set=g.codes), -1)
        by_code = g.code_county[code_at, co_no]
        jur = np.where(by_code >= 0, by_code, jur)
    else:
        code_at = np.full(n, -1, dtype=np.intp)
    row = np.where((jur >= 0) & (jur < len(g.ids)), jur, len(g.ids)).astype(np.intp)
    cell = row * _N_CLASS + cls
    if len(g.code_set):
        # V11d WP4: the parcel's own zone code row, when its jurisdiction and class
        # match; else the class pick above. -1 reads the sentinel (never matches).
        # Reuses the zone code hash pass above (no second index_in).
        k = g.code_row[code_at]
        own = (g.code_jur[k] == jur) & (g.code_cls[k] == cls)
        cell = np.where(own, g.code_cell[k], cell)
    if g.est_start >= 0:
        # D1: a parcel of a county with no jurisdiction in the table (no zoning
        # table of its own) and a known class takes the statewide estimate cell.
        est = (row == len(g.ids)) & (cls < len(ZONING_CLASSES)) & (co_no > 0)
        est &= ~g.listed_county[co_no]
        cell = np.where(est, g.est_start + cls.astype(np.intp), cell)
    fallback = (cell < g.base_size) & g.has_row[cell] & (g.pick_cell[code_at] != cell)
    return ParcelIndex(
        ids=g.ids,
        jurisdiction=jur,
        cls=cls,
        cell=cell,
        place_geoid=place,
        fallback=fallback,
    )


@dataclass(frozen=True)
class TodaySources:
    """The source kind of each value of today, gathered on demand (not on the hot
    path): SOURCE_KINDS codes per parcel, and the D-1.40 label naming the
    jurisdiction."""

    index: ParcelIndex
    names: tuple[str, ...]
    kinds: dict[str, Array]
    districts: tuple[str, ...] = ()  # per grid cell: its row's district ("" none)
    where: tuple[tuple[str, str], ...] = ()  # per grid cell: jurisdiction id, class
    base_size: int = 0
    utility: dict[str, Array] = field(default_factory=dict)  # field -> cell flags
    utility_arm: str = "served"
    permitted_section: tuple[str, ...] = ()  # V11e b1: per cell, the use table section
    # V11e WP3 rest: per compatibility rule, the reason text its refusals start with.
    compat_texts: tuple[str, ...] = ()
    est_start: int = -1  # D1: the first statewide estimate cell (-1: none)

    def kind(self, name: str) -> Array:
        """Return SOURCE_KINDS codes (int8) of field name for every parcel; a cited
        value a parcel takes from the class pick (not its own district) is PROXY."""
        k = self.kinds[name][self.index.cell]
        return np.where(self.index.fallback & (k == CITATION), np.int8(PROXY), k)

    def label(self, name: str, i: int) -> str:
        """Return the source kind text of field name on parcel i."""
        cell = self.index.cell[i]
        k = int(self.kinds[name][cell])
        if k == CITATION and bool(self.index.fallback[i]):
            jur, cls = self.where[cell]
            return (
                f"PROXY: class pick {self.districts[cell]} row ({jur} {cls}, D-1.40), "
                "not the parcel's own district"
            )
        if k == PROXY and 0 <= self.est_start <= cell:
            return estimate_label(self.index.name(self.names, i))
        if k == PROXY:
            return proxy_label(self.index.name(self.names, i))
        flags = self.utility.get(name)
        if flags is not None and flags[cell]:
            return f"{SOURCE_KINDS[k]} ({UTILITY_LABEL}: {self.utility_arm} value)"
        return SOURCE_KINDS[k]

    def pick_summary(self) -> list[dict[str, Any]]:
        """Return pick_summary of this side's parcels (see the module function)."""
        return _pick_summary(self.index, self.districts, self.where, self.base_size)


def pick_summary(table: "BaselineTable", index: ParcelIndex) -> list[dict[str, Any]]:
    """Return, per jurisdiction and class with a row that lists zone codes, the
    parcels on their own district (the pick's own codes), on their own code rows, and
    on the D-1.40 class pick (their cited values labelled PROXY), naming the picked
    district (V11d WP4 part 2; written to run.json)."""
    g = table.grids
    return _pick_summary(index, g.cell_district, g.cell_where, g.base_size)


def _pick_summary(
    index: ParcelIndex,
    districts: tuple[str, ...],
    where: tuple[tuple[str, str], ...],
    base: int,
) -> list[dict[str, Any]]:
    cell = index.cell
    home = {w: at for at, w in enumerate(where[:base])}
    to_home = np.array([home.get(w, -1) for w in where], dtype=np.intp)
    at = to_home[cell]
    size = base + 1
    keyed = np.where(at >= 0, at, base)
    on_code = cell >= base
    fall = index.fallback
    own = np.bincount(keyed[~on_code & ~fall], minlength=size)
    codes = np.bincount(keyed[on_code], minlength=size)
    pick = np.bincount(keyed[fall], minlength=size)
    out = []
    for c in np.flatnonzero((own + codes + pick)[:base]):
        if not districts[c]:
            continue
        jur, cls = where[c]
        out.append(
            {
                "jurisdiction": jur,
                "zoning_class": cls,
                "picked_district": districts[c],
                "own_district": int(own[c]),
                "own_code_rows": int(codes[c]),
                "class_pick_proxy": int(pick[c]),
            }
        )
    return out


@dataclass
class Resolved:
    """Per-parcel field arrays today (baseline) and under the bill, in parcel order.

    Numbers are float64 with NaN for no value; flags are bool. A *_not_found array is
    True where the baseline value is NOT FOUND or the parcel has no known zoning class.
    V12: jurisdiction holds each parcel's jurisdiction code (ParcelIndex), adu_status
    its ADU_STATUSES position today, adu_arm the arm `unknown` ran with, and sources
    the source kind of every value of today.
    """

    today: dict[str, Array]
    bill: dict[str, Array]
    today_not_found: dict[str, Array]
    bill_not_found: dict[str, Array]
    unknown_fields: list[str] = field(default_factory=list)
    causing_rules: dict[str, list[str]] = field(default_factory=dict)
    lookup_rules: list[str] = field(default_factory=list)
    unknown_classes: list[str] = field(default_factory=list)
    jurisdiction: Array | None = None
    adu_status: Array | None = None
    adu_arm: str = ADU_ARMS[0]
    sources: TodaySources | None = None
    utility_arm: str = UTILITY_ARMS[0]
    # V19 (D-1.26, D-1.27): per reference rule the "<code>: <flag>" texts of the
    # jurisdictions its parcels read NOT FOUND (2023 vintage or whole row), and per
    # rule the parcel column it needed but the parcels table lacks.
    reference_flags: dict[str, list[str]] = field(default_factory=dict)
    missing_columns: dict[str, str] = field(default_factory=dict)
    # V19 (checker LOWs): per field the named rule conflicts resolve met (a second
    # parking share rule, an at_least bound above an at_most bound), never silent.
    rule_conflicts: dict[str, list[str]] = field(default_factory=dict)


BASELINE_CACHE_SUFFIX = ".json"


class _BaselineCache(BaseModel):
    model_config = ConfigDict(extra="forbid")

    source_sha256: str
    table: BaselineTable


def baseline_digest(path: Path) -> str:
    """sha256 of the baseline YAML bytes plus its JSON copy's bytes when one is
    beside it: the run identity of the table a run loads (lead gate 2026-11-07: an
    edited copy with a kept pin must never reuse a run)."""
    h = hashlib.sha256(path.read_bytes())
    copy = path.with_suffix(BASELINE_CACHE_SUFFIX)
    if copy.is_file():
        h.update(b"\0json\0")
        h.update(copy.read_bytes())
    return h.hexdigest()


def load_baseline(path: Path) -> BaselineTable:
    """Read and validate the baseline zoning table; raise YamlError, ValidationError.

    The generated table is large, so b2p.baseline_build also writes a JSON copy beside
    it pinned to the YAML bytes by sha256 (V12 bench: 24 ms YAML parse per run). The
    copy is used only when the pin matches the YAML on disk; otherwise the YAML is read
    through read_yaml. Run identity hashes the loaded content either way.
    """
    copy = path.with_suffix(BASELINE_CACHE_SUFFIX)
    if copy.is_file():
        sha = hashlib.sha256(path.read_bytes()).hexdigest()
        cache = _BaselineCache.model_validate_json(copy.read_bytes())
        if cache.source_sha256 == sha:
            return cache.table
    return BaselineTable.model_validate(read_yaml(path))


def pro_forma_params(s: AssumptionSet) -> dict[str, float]:
    """Return the pro forma keys as floats; raise ValueError naming each missing key."""
    values = {a.key: a.value for a in s.assumptions}
    missing = [key for key in PRO_FORMA_KEYS if key not in values]
    if missing:
        names = ", ".join(missing)
        raise ValueError(
            f"assumption set {s.id} {s.version} lacks pro forma keys: {names}"
        )
    bad = [
        key
        for key in PRO_FORMA_KEYS
        if isinstance(values[key], bool) or not isinstance(values[key], int | float)
    ]
    if bad:
        raise ValueError(f"pro forma keys need a scalar number: {', '.join(bad)}")
    return {key: float(values[key]) for key in PRO_FORMA_KEYS}  # type: ignore[arg-type]


DEFAULT_ASSUMPTIONS = Path(__file__).resolve().parents[2] / "assumptions/fl-2026q3.yaml"
SETTING_OPTIONS: tuple[str, ...] = BUILD_OPTIONS  # the registry (V13, b2p.options)
_UNIT_SETTING_OPTIONS = UNIT_OPTIONS
# Every provisional default of the eligibility, envelope and pro forma settings, by
# kind: use_codes (a list of DOR codes 0 to 99), count (a whole number >= 0), number
# (>= 0) or flag (true or false). The values live only in the assumption set.
SETTING_KEYS: dict[str, str] = {
    **{f"base_use_codes_{o}": "use_codes" for o in SETTING_OPTIONS},
    "vacant_use_codes": "use_codes",
    "residential_use_codes": "use_codes",  # per-1,000 map denominator (V29 AR9)
    **{f"min_units_{o}": "count" for o in _UNIT_SETTING_OPTIONS},
    **{f"max_units_{o}": "count" for o in _UNIT_SETTING_OPTIONS},
    "coverage_not_found": "number",
    "stories_not_found": "number",
    "existing_stories": "number",
    "adu_per_lot": "count",
    "parking_not_found": "number",
    **{f"structured_parking_{o}": "flag" for o in SETTING_OPTIONS},
    "not_found_as_missing_input": "flag",
}
SettingValue = bool | float | tuple[str, ...]


def _setting(key: str, kind: str, value: object) -> SettingValue:
    """Return one setting value checked against its kind; raise ValueError if not."""
    if kind == "flag":
        if not isinstance(value, bool):
            raise ValueError(f"setting {key} must be true or false: {value!r}")
        return value
    if kind == "use_codes":
        if not isinstance(value, list) or not all(
            not isinstance(v, bool)
            and isinstance(v, int | float)
            and float(v).is_integer()
            and 0 <= v <= 99
            for v in value
        ):
            raise ValueError(
                f"setting {key} must list whole DOR codes 0 to 99: {value}"
            )
        return tuple(f"{int(v):03d}" for v in value)
    if isinstance(value, bool) or not isinstance(value, int | float) or value < 0:
        raise ValueError(f"setting {key} must be a number >= 0: {value!r}")
    if kind == "count" and not float(value).is_integer():
        raise ValueError(f"setting {key} must be a whole number: {value!r}")
    return float(value)


def setting_values(s: AssumptionSet) -> dict[str, SettingValue]:
    """Return every SETTING_KEYS value of the set; raise ValueError naming each gap.

    Use codes come back as three-digit text ("001"), numbers as floats.
    """
    values = {a.key: a.value for a in s.assumptions}
    missing = [key for key in SETTING_KEYS if key not in values]
    if missing:
        names = ", ".join(missing)
        raise ValueError(
            f"assumption set {s.id} {s.version} lacks setting keys: {names}"
        )
    return {key: _setting(key, kind, values[key]) for key, kind in SETTING_KEYS.items()}


@cache
def default_assumptions() -> AssumptionSet:
    """Return the default assumption set, read once from assumptions/fl-2026q3.yaml.

    Engine functions called without settings take their provisional defaults here.
    """
    return load_assumptions(DEFAULT_ASSUMPTIONS)


def _number_column(parcels: pa.Table, name: str, n: int) -> Array:
    column = _column(parcels, name)
    if column is None:
        return np.full(n, np.nan)
    cast = pc.cast(column, pa.float64())
    return np.asarray(cast.to_numpy(zero_copy_only=False), dtype=np.float64)


def _adu_grids(g: _Grids, arm: str) -> dict[str, Array]:
    """ADU allowed and by right per cell for one arm: `unknown` cells (no ordinance
    found) take the arm, other cells keep their own value; a user value always wins."""
    if arm not in ADU_ARMS:
        raise ValueError(f"unknown ADU arm {arm!r}; one of {list(ADU_ARMS)}")
    fill = (g.adu_status == _UNKNOWN) & ~g.adu_user
    fill[_N_CLASS - 1 : g.base_size : _N_CLASS] = False  # unknown class: NOT FOUND
    out: dict[str, Array] = {}
    for key in _ADU_KEYS:
        vals = g.values[key].copy()
        vals[fill] = arm == "allowed"
        nf = g.not_found[key] & ~fill
        out[key], out[key + ":nf"] = vals, nf
    return out


def _today(
    table: BaselineTable,
    index: ParcelIndex,
    parcels: pa.Table,
    arm: str,
    utility_arm: str = UTILITY_ARMS[0],
) -> tuple[dict[str, Array], dict[str, Array]]:
    """Return the baseline field arrays and NOT FOUND flags for every parcel."""
    if utility_arm not in UTILITY_ARMS:
        raise ValueError(
            f"unknown utility arm {utility_arm!r}; one of {list(UTILITY_ARMS)}"
        )
    g = table.grids
    alt = g.unserved if utility_arm == "unserved" else {}
    cell = index.cell
    n = len(cell)
    adu = _adu_grids(g, arm)
    today: dict[str, Array] = {}
    not_found: dict[str, Array] = {}
    for key in BASELINE_KEYS:
        name = BASELINE_FIELD[key]
        if key in adu:
            today[name] = adu[key][cell]
            not_found[name] = adu[key + ":nf"][cell]
        else:
            today[name] = alt.get(key, g.values[key])[cell]
            not_found[name] = g.not_found[key][cell]
    for name, key in TODAY_COPIES.items():
        today[name] = today[BASELINE_FIELD[key]].copy()
        not_found[name] = not_found[BASELINE_FIELD[key]].copy()
    min_lot = today["min_lot_per_unit_sqft"]
    density = np.full(n, np.nan)
    np.divide(SQFT_PER_ACRE, min_lot, out=density, where=min_lot > 0)
    today["max_density_du_per_acre"] = density
    not_found["max_density_du_per_acre"] = not_found["min_lot_per_unit_sqft"].copy()
    cap = np.full(n, np.nan)
    lot_min = np.full(n, np.nan)
    if g.has_limits:
        sqft = g.cap_sqft[cell]
        lot_min = g.min_lot[cell]
        limited = np.isfinite(sqft) | np.isfinite(lot_min)
        if limited.any():
            share = g.cap_share[cell]
            cap = sqft
            if np.isfinite(share).any():
                part = share * _number_column(parcels, "living_area", n)
                cap = np.where(
                    g.cap_greater[cell], np.fmax(sqft, part), np.fmin(sqft, part)
                )
            if np.isfinite(lot_min).any():
                lot = _number_column(parcels, "lot_sqft", n)
                small = lot < lot_min  # NaN lot: not known small, left to eligibility
                today["adu_allowed"] = today["adu_allowed"] & ~small
    today["adu_max_size_sqft"] = cap
    # V20-check: today's cap again, never lifted by a bill (the priced ADU size never
    # grows past today's while value is not size-scaled, envelope.ADU_SIZE_CAPS)
    today["adu_size_cap_today_sqft"] = cap.copy()
    today["adu_min_lot_sqft"] = lot_min
    today["max_units_per_building"] = g.per_building[cell]
    # V11e WP3 rest (lead decision "V11e WP3 rest"): the baseline's cited
    # compatibility rules (Gainesville Sec. 30-4.8: within 100 ft of SF or U1,
    # multi-family "small-scale (2-4 units per building)" and "3 stories and 36'"),
    # values from layers/zoning-rules/rules.yaml. A cited story limit is known there
    # even where the district's own height is NOT FOUND, and lowers a taller one.
    today[COMPAT_RULE_FIELD] = np.full(n, np.nan)
    if table.compatibility:
        dist = compat_distance(parcels, n)
        jur = np.array([w[0] for w in g.cell_where], dtype=object)[cell]
        for k, rule in enumerate(table.compatibility):
            with np.errstate(invalid="ignore"):
                near = (jur == rule.jurisdiction) & (dist <= rule.distance_ft * FT_TO_M)
            if not near.any():
                continue
            today[COMPAT_RULE_FIELD] = np.where(
                near, float(k), today[COMPAT_RULE_FIELD]
            )
            limit = today["max_units_per_building"]
            today["max_units_per_building"] = np.where(
                near, np.fmin(limit, rule.units_per_building_max), limit
            )
            for name in COMPAT_STORY_FIELDS:
                today[name] = np.where(
                    near, np.fmin(today[name], rule.stories_max), today[name]
                )
                not_found[name] = not_found[name] & ~near
    # V11e: a parcel takes setbacks only from its own district's row (never the class
    # pick of another district, never a PROXY); NaN elsewhere (b2p.envelope).
    # V11e WP3a: True where today's lot coverage is a cited "none" (read as 1).
    today["coverage_none"] = g.coverage_none[cell]
    # V11e WP2b: the cell row's by-right single-family answer (the class pick's for a
    # fallback parcel, labelled PROXY like every other value) and minimum lot area
    # (own district only, like the setbacks).
    sf_code = g.sf_by_right[cell]
    today["sf_detached_by_right"] = sf_code == 1
    not_found["sf_detached_by_right"] = sf_code < 0
    own = ~index.fallback if len(index.fallback) == n else np.ones(n, dtype=bool)
    for k, name in enumerate(SETBACK_FIELDS):
        today[name] = np.where(own, g.setback[k][cell], np.nan)
    today["min_lot_area_sqft"] = np.where(own, g.min_lot_area[cell], np.nan)
    # V11e WP2: jurisdiction-wide, so the cell row's value (pick or own) applies.
    today["parking_stall_sqft"] = g.parking_stall[cell]
    today["parking_aisle_sqft"] = g.parking_aisle[cell]
    # V11e b1: the options the parcel's own district's quoted use table permits
    # (OPTION_BITS mask; NaN: no list, nothing refused); own district only.
    today[PERMITTED_FIELD] = np.where(own, g.permitted[cell], np.nan)
    # V11e WP2c: the surface-parking bound applies only where the parking minimum is
    # the parcel's own district's cited value (not an estimate sweep, not a PROXY).
    today["parking_min_cited"] = own & (
        g.kind["parking_min_per_unit"][cell] == CITATION
    )
    for name, spec in REGISTRY.items():
        if name in today or spec.value_type in ("date", "text"):
            continue
        if spec.value_type == "bool":
            today[name] = np.zeros(n, dtype=bool)
        else:
            today[name] = np.full(n, np.nan)
    return today, not_found


def _kinds(g: _Grids) -> dict[str, Array]:
    """Source kind lookups per field; the arm sets values of `unknown` cells, whose
    kind stays NOT FOUND (no ordinance found)."""
    kinds = {BASELINE_FIELD[k]: g.kind[k] for k in BASELINE_KEYS}
    for name, key in TODAY_COPIES.items():
        kinds[name] = g.kind[key]
    kinds["max_density_du_per_acre"] = g.kind["min_lot_per_unit_sqft"]
    return kinds


def _rule_mask(
    rule: Rule, idx: Array, parcels: pa.Table, unknown_classes: list[str]
) -> Array | None:
    """Return the parcels a rule's narrowing selects, or None when it selects all."""
    narrowing = rule.narrowing
    if narrowing is None or not (narrowing.use_codes or narrowing.zoning_classes):
        return None
    mask = np.ones(len(idx), dtype=bool)
    if narrowing.use_codes:
        codes = pc.is_in(
            parcels.column("use_code"), value_set=pa.array(narrowing.use_codes)
        )
        mask &= np.asarray(pc.fill_null(codes, False).to_numpy(), dtype=bool)
    if narrowing.zoning_classes:
        wanted: set[int] = set()
        for name in narrowing.zoning_classes:
            members = CLASS_GROUPS.get(name, (name,))
            if not set(members) <= set(ZONING_CLASSES):
                if name not in unknown_classes:
                    unknown_classes.append(name)
                continue
            wanted.update(ZONING_CLASSES.index(m) for m in members)
        mask &= np.isin(idx, np.fromiter(wanted, dtype=np.int8, count=len(wanted)))
    return mask


def resolve(
    rf: RulesFile | None,
    baseline: BaselineTable,
    parcels: pa.Table,
    adu_arm: str = ADU_ARMS[0],
    index: ParcelIndex | None = None,
    utility_arm: str = UTILITY_ARMS[0],
    references: "Mapping[str, RefTable] | None" = None,
) -> Resolved:
    """Return per-parcel field values today and under the rules file's approved rules.

    Only approved or edited rules apply; a narrowing restricts a rule by use_code and
    zoning_class. Scope (state, county, place) is applied later by eligibility.
    adu_arm (ADU_ARMS, "not_allowed" first, FI-18) is the value ADUs take today where
    the jurisdiction's ordinance is `unknown`; elsewhere the arms give the same arrays.
    index is index_parcels(baseline, parcels), computed here when not given (a run
    computes it once for today and every scenario). Bill arrays a rule does not touch
    are today's arrays themselves (not copies); callers never write into them.

    V19 (D-1.26): a rule's op sets how it meets the current value (Rule.op); a
    reference op reads references[rule.reference] (b2p.reftables) and, without that
    table, is listed in lookup_rules and not applied. jurisdiction_kind and
    unincorporated limit a rule to municipal or county land. The D-1.27 parking-cut
    fields are folded into parking_min_per_unit after every other rule (_parking).
    """
    if index is None or index.ids != baseline.grids.ids:
        index = index_parcels(baseline, parcels)
    if len(index.cell) != parcels.num_rows:
        raise ValueError("the parcel index is for another parcels table")
    today, today_nf = _today(baseline, index, parcels, adu_arm, utility_arm)
    g = baseline.grids
    out = Resolved(
        today=today,
        bill=dict(today),
        today_not_found=today_nf,
        bill_not_found=dict(today_nf),
        jurisdiction=index.jurisdiction,
        adu_status=g.adu_status[index.cell],
        adu_arm=adu_arm,
        sources=TodaySources(
            index=index,
            names=g.names,
            kinds=_kinds(g),
            utility={BASELINE_FIELD[k]: v for k, v in g.utility.items()},
            utility_arm=utility_arm,
            districts=g.cell_district,
            where=g.cell_where,
            base_size=g.base_size,
            permitted_section=g.permitted_section,
            compat_texts=tuple(compat_text(r) for r in baseline.compatibility),
            est_start=g.est_start,
        ),
        utility_arm=utility_arm,
    )
    if rf is None:
        return out
    bill, bill_nf = out.bill, out.bill_not_found
    idx = index.cls
    out.unknown_fields = sorted({r.field for r in rf.rules if r.field not in REGISTRY})
    kinds: tuple[Array, Array] | None = None
    parking: list[Rule] = []
    bounds: dict[str, list[tuple[str, str, Any, Array]]] = {}
    for rule in rf.rules:
        if rule.status not in ("approved", "edited") or rule.field not in bill:
            continue
        if rule.field in PARKING_RULE_FIELDS:
            parking.append(rule)
            continue
        table = None
        if rule.op in _REFERENCE_OPS:
            table = (references or {}).get(rule.reference or "")
            if table is None:
                out.lookup_rules.append(rule.id)
                continue
        elif rule.value is None:
            out.lookup_rules.append(rule.id)
            continue
        mask = _rule_mask(rule, idx, parcels, out.unknown_classes)
        if rule.jurisdiction_kind is not None:
            kinds = kinds or _jurisdiction_kinds(index, g)
            mask = _and(mask, _kind_mask(rule, kinds))
        if rule.op != "set":
            on = np.ones(len(idx), dtype=bool) if mask is None else mask
            operand: Any = rule.value
            if table is not None:
                ref, flags = _reference_operand(
                    table, index, g, on, rule.reference_vintage
                )
                if flags:
                    out.reference_flags[rule.id] = flags
                if rule.op == "scale_of_reference":
                    operand = float(rule.value) * ref  # type: ignore[arg-type]
                elif isinstance(rule.value, int | float) and not isinstance(
                    rule.value, bool
                ):
                    operand = np.fmax(ref, float(rule.value))
                else:
                    operand = ref
            op = "at_most" if rule.op == "at_most" else "at_least"
            _bound(bill, bill_nf, today, today_nf, rule.field, on, operand, op)
            bounds.setdefault(rule.field, []).append((rule.id, op, operand, on))
            out.causing_rules.setdefault(rule.field, []).append(rule.id)
            if table is not None and rule.field == DENSITY_FLOOR_FIELD:
                _lift_per_building(out, today, rule.id, on)
            continue
        target = slice(None) if mask is None else mask
        _write(bill, today, rule.field, target, rule.value)
        if rule.field in bill_nf:
            _write(bill_nf, today_nf, rule.field, target, False)
        if rule.field in ("adu_allowed", "adu_allowed_by_right") and rule.value:
            # FI-23: benchmark 1 lifts the recorded ADU limits where it allows ADUs.
            for name in ADU_LIMIT_FIELDS:
                _write(bill, today, name, target, np.nan)
        out.causing_rules.setdefault(rule.field, []).append(rule.id)
    for name, items in bounds.items():
        _crossing(out, name, items, len(idx))
    if parking:
        kinds = kinds or _jurisdiction_kinds(index, g)
        _parking(out, today, today_nf, parking, parcels, idx, kinds)
    _cap_floor(bill)
    by_right = bill["adu_allowed_by_right"]
    if (
        "adu_allowed_by_right" in out.causing_rules
        and (by_right & ~bill["adu_allowed"]).any()
    ):
        bill["adu_allowed"] = bill["adu_allowed"] | by_right
        bill_nf["adu_allowed"] = bill_nf["adu_allowed"] & ~by_right
        out.causing_rules.setdefault("adu_allowed", []).extend(
            out.causing_rules["adu_allowed_by_right"]
        )
    return out


# V19 (D-1.27): the Live Local parking-cut fields resolve folds into
# parking_min_per_unit. parking_cut_transit_m reads its rule's distance_column; the
# 600 ft rule reads AVAILABLE_PARKING_COLUMN and the TOD rules TOD_AREA_COLUMN, parcel
# columns no layer builds yet (V22/V27a): without them nothing is cut and the rule id
# is listed in Resolved.missing_columns.
PARKING_RULE_FIELDS = frozenset(
    {
        "parking_reduction_share",
        "parking_cut_transit_m",
        "parking_reduction_available_parking_distance_ft",
        "parking_eliminated_tod_mixed_use",
        "tod_requires_mixed_use",
    }
)
AVAILABLE_PARKING_COLUMN = "available_parking_dist_m"
TOD_AREA_COLUMN = "in_tod_area"
FOOT_M = 0.3048  # international foot, exact (b2p.transit_classes.FOOT_M)
# Parcel columns a V19 rule reads that no layer builds yet (data NOT FOUND); a test
# pins them against b2p.parcels, so the set shrinks when a session builds one.
UNBUILT_COLUMNS = frozenset({AVAILABLE_PARKING_COLUMN, TOD_AREA_COLUMN})
# Why each unbuilt column stays NOT FOUND (lead decision B, 2026-11-23, worklist row 1,
# D-1.27); the run names every rule it blocks (Resolved.missing_columns) and the
# Figures print the reason (b2p.figure.missing_column_lines).
MISSING_COLUMN_REASONS: dict[str, str] = {
    TOD_AREA_COLUMN: (
        "no official map of the transit-oriented areas a city or county recognizes "
        "(s. 166.04151(7)(h), s. 125.01055(7)(h)) is in the data"
    ),
    AVAILABLE_PARKING_COLUMN: (
        "no official layer of available parking within 600 feet: the Property "
        "Appraiser parking-lot use code also holds mobile home parks, no on-street "
        "parking layer exists, and OpenStreetMap is share-alike, which the licence "
        "gate blocks (D-2.4)"
    ),
}
_RULES_DIR = Path(__file__).resolve().parents[2] / "rules"


def rule_data_gaps(rule: Rule, rules_dir: Path = _RULES_DIR) -> list[str]:
    """Return what input data an applied rule needs and does not have (each text
    reads after "data NOT FOUND: "): a reference or lookup table with no file, a
    reference table whose 2023-07-01 vintage is NOT FOUND on every row, an unbuilt
    parcel column, or the set-aside utility allowance (V19, honest ledger labels)."""
    gaps: list[str] = []
    table = rule.reference or (rule.lookup_table if rule.kind == "principle" else None)
    if table:
        path = rules_dir / f"{table}.yaml"
        if not path.is_file():
            gaps.append(f"table {table}")
        elif rule.op in _REFERENCE_OPS:
            rows = read_yaml(path).get("rows") or []
            if (
                isinstance(rows, list)
                and rows
                and all(
                    isinstance(r, Mapping) and r.get("value_2023_07_01") is None
                    for r in rows
                )
            ):
                gaps.append(f"table {table} 2023-07-01 vintage (current value used)")
    if rule.field == "parking_reduction_available_parking_distance_ft":
        column: str | None = AVAILABLE_PARKING_COLUMN
    elif rule.field in ("parking_eliminated_tod_mixed_use", "tod_requires_mixed_use"):
        column = TOD_AREA_COLUMN
    else:
        column = None
    if column in UNBUILT_COLUMNS:
        gaps.append(f"column {column}")
    if rule.field == "affordability_share":
        gaps.append("utility allowance (0 used, the upper bound of the cap rent)")
    return gaps


_REFERENCE_OPS = ("reference", "scale_of_reference")
# V27a (lead decision 2026-11-15, V11d follow-up): the Live Local density floor
# preempts a local units-per-building count on the land it covers. s.166.04151(7)(b)
# and s.125.01055(7)(b), F.S. 2026 (rules/livelocal-max-density.yaml): "A municipality
# [county] may not restrict the density of a proposed development authorized under
# this subsection below the highest currently allowed, or allowed on July 1, 2023,
# density". Only a reference-op rule on this field (the statutory "highest currently
# allowed" floor, with its table) lifts it; a benchmark that sets a density value does
# not, so non-Live-Local scenarios keep every byte.
DENSITY_FLOOR_FIELD = "max_density_du_per_acre"
PER_BUILDING_FIELD = "max_units_per_building"


def _lift_per_building(
    out: Resolved, today: dict[str, Array], rid: str, on: Array
) -> None:
    """Drop the per-building unit limit (NaN: no limit) on the parcels a density floor
    rule covers, and name the rule as its cause where a limit was lifted."""
    limit = out.bill.get(PER_BUILDING_FIELD)
    if limit is None:
        return
    hit = on & ~np.isnan(limit)
    if hit.any():
        _write(out.bill, today, PER_BUILDING_FIELD, hit, np.nan)
        causes = out.causing_rules.setdefault(PER_BUILDING_FIELD, [])
        if rid not in causes:
            causes.append(rid)


# The parcel columns a rule may name as its distance_column (Rule.distance_column),
# the only extra columns a run reads for a scenario (b2p.pipeline, V27a).
RULE_PARCEL_COLUMNS = frozenset(
    get_args(
        next(
            a
            for a in get_args(Rule.model_fields["distance_column"].annotation)
            if a is not type(None)
        )
    )
)


def rule_parcel_columns(rf: RulesFile) -> tuple[str, ...]:
    """Return, sorted, the parcel distance columns the file's applied
    parking_cut_transit_m rules read (D-1.27, V22 walking-network columns), so a run
    reads them from the store only for the scenarios that need them (V27a)."""
    return tuple(
        sorted(
            {
                r.distance_column
                for r in rf.rules
                if r.status in ("approved", "edited")
                and r.field == "parking_cut_transit_m"
                and r.distance_column is not None
            }
        )
    )


def _and(a: Array | None, b: Array) -> Array:
    return b if a is None else a & b


def _jurisdiction_kinds(index: ParcelIndex, g: _Grids) -> tuple[Array, Array]:
    """Per parcel (municipal land, unincorporated county land); a parcel with no
    point is neither."""
    jur = index.jurisdiction
    listed = (jur >= 0) & (jur < len(g.ids))
    is_muni = np.zeros(len(jur), dtype=bool)
    if len(g.ids):
        at = np.where(listed, jur, 0)
        is_muni = listed & g.muni[at]
    muni = is_muni | (jur == UNLISTED_PLACE)
    county = (listed & ~is_muni) | (jur >= UNLISTED_COUNTY)
    return muni, county


def _kind_mask(rule: Rule, kinds: tuple[Array, Array]) -> Array:
    muni, county = kinds
    if rule.jurisdiction_kind == "municipality":
        return muni
    return county if rule.unincorporated else muni | county


def _reference_operand(
    table: "RefTable",
    index: ParcelIndex,
    g: _Grids,
    on: Array,
    vintage: str = "higher_of_both",
) -> tuple[Array, list[str]]:
    """Per parcel the larger of the reference table's two vintages (NaN: NOT FOUND)
    and the sorted flag texts of the jurisdictions the selected parcels read."""
    from b2p.reftables import NOT_FOUND

    found = table.lookup(vintage)
    jur = index.jurisdiction
    n = len(jur)
    out = np.full(n, np.nan)
    flags: set[str] = set()

    def look_quiet(found: dict[str, tuple[float, str | None]], code: str) -> float:
        return found.get(code, (np.nan, NOT_FOUND))[0]

    def look(code: str) -> float:
        value, flag = found.get(code, (np.nan, NOT_FOUND))
        if flag is not None and code:
            flags.add(f"{code}: {flag}")
        return value

    listed = on & (jur >= 0) & (jur < len(g.ids))
    if listed.any():
        vals = np.array([look_quiet(found, c) for c in g.ref_codes], dtype=np.float64)
        at = jur[listed]
        out[listed] = vals[at]
        for j in np.unique(at):
            look(g.ref_codes[int(j)])
    county = on & (jur >= UNLISTED_COUNTY)
    if county.any():
        fips = states.active().county_fips
        codes = [fips.get(c, "") for c in range(100)]
        vals = np.array([look_quiet(found, c) for c in codes], dtype=np.float64)
        at = (jur[county] - UNLISTED_COUNTY).clip(0, 99)
        out[county] = vals[at]
        for c in np.unique(at):
            look(codes[int(c)])
    place = on & (jur == UNLISTED_PLACE)
    if place.any() and index.place_geoid is not None:
        keys = sorted(found)
        names = pc.filter(index.place_geoid, pa.array(place))
        hit = pc.index_in(names, value_set=pa.array(keys, pa.string()))
        pos = np.asarray(pc.fill_null(hit, len(keys)).to_numpy(), dtype=np.intp)
        vals = np.array([found[k][0] for k in keys] + [np.nan], dtype=np.float64)
        out[place] = vals[pos]
        for code in pc.unique(names).to_pylist():
            if code is not None:
                look(str(code))
    return out, sorted(flags)


def _bound(
    side: dict[str, Array],
    side_nf: dict[str, Array],
    base: dict[str, Array],
    base_nf: dict[str, Array],
    name: str,
    on: Array,
    operand: Any,
    op: str,
) -> None:
    """at_least: the larger of the current value and the operand, where the current
    value is NOT FOUND the operand, where it is no limit (NaN, found) no limit;
    at_most: the smaller, where the current value is no limit (NaN, found) the
    operand; where it is NOT FOUND it stays NOT FOUND (a cap on an unknown value is
    not a value; V20-overlap, lead). A NaN operand (reference NOT FOUND) leaves the
    parcel as it is."""
    cur = np.asarray(side[name], dtype=np.float64)
    v = np.broadcast_to(np.asarray(operand, dtype=np.float64), cur.shape)
    nf = side_nf.get(name)
    cur_nf = np.zeros(len(cur), dtype=bool) if nf is None else nf
    sel = on & ~np.isnan(v)
    if not sel.any():
        return
    blank = np.isnan(cur)
    if op == "at_least":
        new = np.where(blank, np.where(cur_nf, v, np.nan), np.fmax(cur, v))
    else:
        new = np.where(blank, np.where(cur_nf, np.nan, v), np.fmin(cur, v))
    _write(side, base, name, sel, new[sel])
    if nf is not None:
        _write(side_nf, base_nf, name, sel, cur_nf[sel] & np.isnan(new[sel]))


def _crossing(
    out: Resolved, name: str, items: list[tuple[str, str, Any, Array]], n: int
) -> None:
    """Name the conflict where an at_least bound is above an at_most bound of the
    same field on some parcel: the result then depends on rule order (the later
    rule wins), so it is never silent."""
    lows = [i for i in items if i[1] == "at_least"]
    highs = [i for i in items if i[1] == "at_most"]
    for lo_id, _, lo_v, lo_on in lows:
        lo = np.broadcast_to(np.asarray(lo_v, dtype=np.float64), (n,))
        for hi_id, _, hi_v, hi_on in highs:
            hi = np.broadcast_to(np.asarray(hi_v, dtype=np.float64), (n,))
            with np.errstate(invalid="ignore"):
                cross = lo_on & hi_on & (lo > hi)
            k = int(cross.sum())
            if k:
                text = (
                    f"at_least {lo_id} ({_show(lo[cross])}) above at_most {hi_id} "
                    f"({_show(hi[cross])}) on {k} parcels; the later rule wins"
                )
                out.rule_conflicts.setdefault(name, []).append(text)


def _show(values: Array) -> str:
    """One value as the rule wrote it, or the range over the parcels."""
    a, b = float(np.min(values)), float(np.max(values))

    def one(x: float) -> str:
        return str(int(x)) if x.is_integer() else f"{x:g}"

    return one(a) if a == b else f"{one(a)} to {one(b)}"


def _number_or_nan(parcels: pa.Table, name: str) -> Array | None:
    if name not in parcels.column_names:
        return None
    col = parcels.column(name)
    return np.asarray(pc.fill_null(pc.cast(col, pa.float64()), np.nan).to_numpy())


def _parking(
    out: Resolved,
    today: dict[str, Array],
    today_nf: dict[str, Array],
    rules: list[Rule],
    parcels: pa.Table,
    idx: Array,
    kinds: tuple[Array, Array],
) -> None:
    """Fold the D-1.27 parking rules into parcels' parking_min_per_unit: a cut of the
    share rule's value ((7)(f)1., "upon request": the applicant always asks) where any
    condition holds ((f)1.a.-c.), and 0 ((f)2.) where the parcel lies in a TOD area
    and both the elimination and the (h) mixed-use rule apply; (f)2. wins."""
    n = len(idx)

    def scope(rule: Rule) -> Array:
        mask = _rule_mask(rule, idx, parcels, out.unknown_classes)
        if rule.jurisdiction_kind is not None:
            mask = _and(mask, _kind_mask(rule, kinds))
        return np.ones(n, dtype=bool) if mask is None else mask

    def number(rule: Rule) -> float | None:
        v = rule.value
        if isinstance(v, bool) or not isinstance(v, int | float):
            return None
        return float(v)

    share = [r for r in rules if r.field == "parking_reduction_share"]
    share = [r for r in share if (number(r) or 0.0) > 0.0]
    # Condition rules: per rule its land (scope) and where it holds (near).
    conds: list[tuple[str, Array, Array]] = []
    for rule in rules:
        if rule.field == "parking_cut_transit_m":
            column: str = rule.distance_column or ""
            limit = number(rule)
        elif rule.field == "parking_reduction_available_parking_distance_ft":
            column, limit = AVAILABLE_PARKING_COLUMN, number(rule)
            limit = None if limit is None else limit * FOOT_M
        else:
            continue
        if limit is None:
            continue
        land = scope(rule)
        dist = _number_or_nan(parcels, column)
        if dist is None:
            out.missing_columns[rule.id] = column
            near = np.zeros(
                n, dtype=bool
            )  # a condition that cannot be read holds nowhere
        else:
            with np.errstate(invalid="ignore"):
                near = (dist <= limit) & land
        conds.append((rule.id, land, near))
    bill, bill_nf = out.bill, out.bill_not_found
    name = "parking_min_per_unit"
    ids: list[str] = []
    taken = np.zeros(n, dtype=bool)  # parcels a share rule already covers
    keep = np.ones(n)
    lands: list[tuple[str, Array]] = []  # the share rules seen so far, in order
    for rule in share:
        land = scope(rule)
        twice = land & taken
        if twice.any():  # never silent (checker LOW): the earlier rule applies
            # V27a (V19 L3, lead WP1b): name only the earlier rules whose land
            # overlaps this one, and where.
            hit_ids = [rid for rid, other in lands if (other & land).any()]
            names = ", ".join(hit_ids)
            who = names if len(hit_ids) == 1 else f"the first of {names}"
            k = int(twice.sum())
            out.rule_conflicts.setdefault("parking_reduction_share", []).append(
                f"share rule {rule.id} overlaps {names} on {k} "
                f"parcel{'' if k == 1 else 's'}; {who} applies there"
            )
        lands.append((rule.id, land))
        mine = land & ~taken
        taken |= land
        if rule.conditions == "all":  # every condition on the parcel's land holds
            some = np.zeros(n, dtype=bool)
            ok = mine.copy()
            for _, c_land, c_near in conds:
                some |= c_land
                ok &= c_near | ~c_land
            hit = ok & some
        else:
            hit = np.zeros(n, dtype=bool)
            for _, _land, c_near in conds:
                hit |= c_near
            hit &= mine
        if hit.any():
            keep[hit] = 1.0 - float(number(rule))  # type: ignore[arg-type]
            ids.append(rule.id)
            ids.extend(cid for cid, _, c_near in conds if (c_near & hit).any())
    cut = keep < 1.0
    if cut.any():
        _write(bill, today, name, cut, bill[name][cut] * keep[cut])
    elim = [
        r
        for r in rules
        if r.field == "parking_eliminated_tod_mixed_use" and r.value is True
    ]
    mixed = [
        r for r in rules if r.field == "tod_requires_mixed_use" and r.value is True
    ]
    if elim and mixed:
        area = _number_or_nan(parcels, TOD_AREA_COLUMN)
        if area is None:  # every rule the column blocks is named (D-1.27, row 1)
            for r in (*elim, *mixed):
                out.missing_columns[r.id] = TOD_AREA_COLUMN
        else:
            e_land = np.zeros(n, dtype=bool)
            for r in elim:
                e_land |= scope(r)
            m_land = np.zeros(n, dtype=bool)
            for r in mixed:
                m_land |= scope(r)
            tod = (area == 1.0) & e_land & m_land
            if tod.any():
                _write(bill, today, name, tod, 0.0)
                _write(bill_nf, today_nf, name, tod, False)
                ids += [r.id for r in elim if (scope(r) & tod).any()]
                ids += [r.id for r in mixed if (scope(r) & tod).any()]
    if ids:
        out.causing_rules.setdefault(name, []).extend(ids)


def _write(
    side: dict[str, Array], base: dict[str, Array], name: str, target: Any, value: Any
) -> None:
    """Set side[name][target] = value, copying first while it is still base's array."""
    if side[name] is base[name]:
        side[name] = side[name].copy()
    side[name][target] = value
