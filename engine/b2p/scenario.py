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
from collections.abc import Mapping
from dataclasses import dataclass, field
from functools import cache, cached_property
from pathlib import Path
from typing import Any, Literal

import numpy as np
import numpy.typing as npt
import pyarrow as pa  # type: ignore[import-untyped]
import pyarrow.compute as pc  # type: ignore[import-untyped]
from pydantic import BaseModel, ConfigDict, Field, model_validator

from b2p import states
from b2p.assumptions import AssumptionSet, load_assumptions
from b2p.fields import REGISTRY
from b2p.rules import Rule, RulesFile, Semver, Slug, read_yaml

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


PRO_FORMA_KEYS: tuple[str, ...] = (
    "hard_cost_per_sqft",
    "soft_cost_share",
    "builder_margin",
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
    "fee_per_unit_default_usd",
    "breakeven_multiplier_min",
    "breakeven_multiplier_max",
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

    @model_validator(mode="after")
    def _not_found_has_no_value(self) -> "BaselineValue":
        if self.source.kind == "not_found" and self.value is not None:
            raise ValueError("a NOT FOUND value must be null")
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

    @model_validator(mode="after")
    def _value_types_fit(self) -> "BaselineRow":
        if self.zoning_class not in ZONING_CLASSES:
            raise ValueError(f"unknown zoning class {self.zoning_class!r}")
        for key in BASELINE_KEYS:
            value = getattr(self, key).value
            if value is None:
                continue
            if (key in BOOL_KEYS) != isinstance(value, bool):
                kind = "true or false" if key in BOOL_KEYS else "a number"
                raise ValueError(f"{self.district} {key} must be {kind}")
            if not isinstance(value, bool) and value < 0:
                raise ValueError(f"{self.district} {key} must not be negative")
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
        if set(self.proxy) != set(ZONING_CLASSES) or any(
            set(v) != set(BASELINE_KEYS) for v in self.proxy.values()
        ):
            raise ValueError("proxy needs every class and baseline key")
        for cls, values in self.proxy.items():
            for key, item in values.items():
                if item.source.kind not in ("proxy", "estimate", "not_found", "user"):
                    raise ValueError(f"proxy {cls} {key} is not PROXY or NOT FOUND")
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
        proxy = {c: dict(v) for c, v in self.proxy.items()}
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
            if not jur:
                for key, value in values.items():
                    proxy[cls][key] = _user_value(proxy[cls][key], value, note)
        data = {name: getattr(self, name) for name in type(self).model_fields}
        data |= {"rows": tuple(rows.values()), "proxy": proxy}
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
    # parcel -> jurisdiction lookups
    codes: pa.Array  # every listed full zone code
    code_county: Array  # [len(codes) + 1, 100] -> jurisdiction index or -1
    uninc_code: Array  # [100] co_no -> unincorporated jurisdiction code
    place_set: pa.Array  # listed place GEOIDs, then ""
    place_lut: Array  # index_in + 1 -> code: -1 unlisted place, "" -> _OUTSIDE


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
    size = n_j * _N_CLASS
    rows = {(r.jurisdiction, r.zoning_class): r for r in table.rows}
    values: dict[str, Array] = {}
    not_found: dict[str, Array] = {}
    kind: dict[str, Array] = {}
    unserved: dict[str, Array] = {}
    utility: dict[str, Array] = {}
    for key in BASELINE_KEYS:
        is_bool = key in BOOL_KEYS
        vals = np.zeros(size, dtype=bool) if is_bool else np.full(size, np.nan)
        nf = np.ones(size, dtype=bool)
        kd = np.full(size, NOT_FOUND, dtype=np.int8)
        for j in range(n_j):
            for c, cls in enumerate(ZONING_CLASSES):
                proxy = table.proxy[cls][key]
                row = rows.get((jurs[j].id, cls)) if j < len(jurs) else None
                item = proxy if row is None else _cell_value(getattr(row, key), proxy)
                at = j * _N_CLASS + c
                kd[at] = _KIND_OF[item.source.kind]
                # A cited field whose text is not machine-readable keeps its citation
                # kind (never a PROXY) with no value: NOT FOUND for the engine. A user
                # or estimate value of None stays "no limit".
                nf[at] = item.source.kind == "not_found" or (
                    item.value is None and item.source.kind in ("citation", "derived")
                )
                if item.value is not None:
                    vals[at] = item.value
                if getattr(item, "unserved", None) is not None:
                    if key not in unserved:
                        unserved[key] = vals  # filled with the arm's values below
                        utility[key] = np.zeros(size, dtype=bool)
                    utility[key][at] = True
        values[key], not_found[key], kind[key] = vals, nf, kd
        if key in utility:
            alt = vals.copy()
            for j in range(len(jurs)):
                for c, cls in enumerate(ZONING_CLASSES):
                    found = rows.get((jurs[j].id, cls))
                    if found is None:
                        continue
                    cell: BaselineValue = getattr(found, key)
                    if cell.unserved is not None:
                        alt[j * _N_CLASS + c] = cell.unserved
            unserved[key] = alt
    status = np.full(size, _UNKNOWN, dtype=np.int8)
    user = np.zeros(size, dtype=bool)
    cap_sqft, cap_share, min_lot = (np.full(size, np.nan) for _ in range(3))
    cap_greater = np.zeros(size, dtype=bool)
    for j, jur in enumerate(jurs):
        for c, cls in enumerate(ZONING_CLASSES):
            row = rows.get((jur.id, cls))
            at = j * _N_CLASS + c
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
    for c, cls in enumerate(ZONING_CLASSES):  # jurisdictions without a row
        user[(n_j - 1) * _N_CLASS + c] = (
            table.proxy[cls]["adu_allowed"].source.kind == "user"
        )
    # An unknown class is NOT FOUND whatever the ADU status says.
    status[_N_CLASS - 1 :: _N_CLASS] = _UNKNOWN
    codes = sorted({c for j in jurs for c in j.zone_codes})
    code_at = {c: i for i, c in enumerate(codes)}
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
        codes=pa.array(codes, pa.string()),
        code_county=code_county,
        uninc_code=uninc_code,
        place_set=pa.array([*places, ""], pa.string()),
        place_lut=lut,
    )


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
    row = np.where((jur >= 0) & (jur < len(g.ids)), jur, len(g.ids)).astype(np.intp)
    cell = row * _N_CLASS + cls
    return ParcelIndex(
        ids=g.ids, jurisdiction=jur, cls=cls, cell=cell, place_geoid=place
    )


@dataclass(frozen=True)
class TodaySources:
    """The source kind of each value of today, gathered on demand (not on the hot
    path): SOURCE_KINDS codes per parcel, and the D-1.40 label naming the
    jurisdiction."""

    index: ParcelIndex
    names: tuple[str, ...]
    kinds: dict[str, Array]
    utility: dict[str, Array] = field(default_factory=dict)  # field -> cell flags
    utility_arm: str = "served"

    def kind(self, name: str) -> Array:
        """Return SOURCE_KINDS codes (int8) of field name for every parcel."""
        return self.kinds[name][self.index.cell]

    def label(self, name: str, i: int) -> str:
        """Return the source kind text of field name on parcel i."""
        cell = self.index.cell[i]
        k = int(self.kinds[name][cell])
        if k == PROXY:
            return proxy_label(self.index.name(self.names, i))
        flags = self.utility.get(name)
        if flags is not None and flags[cell]:
            return f"{SOURCE_KINDS[k]} ({UTILITY_LABEL}: {self.utility_arm} value)"
        return SOURCE_KINDS[k]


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
SETTING_OPTIONS: tuple[str, ...] = (
    "adu",
    "duplex",
    "triplex_fourplex",
    "small_apartments",
    "transit_multifamily",
)
_UNIT_SETTING_OPTIONS = SETTING_OPTIONS[1:]
# Every provisional default of the eligibility, envelope and pro forma settings, by
# kind: use_codes (a list of DOR codes 0 to 99), count (a whole number >= 0), number
# (>= 0) or flag (true or false). The values live only in the assumption set.
SETTING_KEYS: dict[str, str] = {
    **{f"base_use_codes_{o}": "use_codes" for o in SETTING_OPTIONS},
    "vacant_use_codes": "use_codes",
    **{f"min_units_{o}": "count" for o in _UNIT_SETTING_OPTIONS},
    **{f"max_units_{o}": "count" for o in _UNIT_SETTING_OPTIONS},
    "coverage_not_found": "number",
    "stories_not_found": "number",
    "existing_stories": "number",
    "adu_per_lot": "count",
    "parking_not_found": "number",
    **{f"structured_parking_{o}": "flag" for o in SETTING_OPTIONS},
    "adu_fee_per_unit_usd": "number",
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
    fill[_N_CLASS - 1 :: _N_CLASS] = False  # an unknown class stays NOT FOUND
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
    today["adu_min_lot_sqft"] = lot_min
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
) -> Resolved:
    """Return per-parcel field values today and under the rules file's approved rules.

    Only approved or edited rules apply; a narrowing restricts a rule by use_code and
    zoning_class. Scope (state, county, place) is applied later by eligibility.
    adu_arm (ADU_ARMS, "not_allowed" first, FI-18) is the value ADUs take today where
    the jurisdiction's ordinance is `unknown`; elsewhere the arms give the same arrays.
    index is index_parcels(baseline, parcels), computed here when not given (a run
    computes it once for today and every scenario). Bill arrays a rule does not touch
    are today's arrays themselves (not copies); callers never write into them.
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
        ),
        utility_arm=utility_arm,
    )
    if rf is None:
        return out
    bill, bill_nf = out.bill, out.bill_not_found
    idx = index.cls
    out.unknown_fields = sorted({r.field for r in rf.rules if r.field not in REGISTRY})
    for rule in rf.rules:
        if rule.status not in ("approved", "edited") or rule.field not in bill:
            continue
        if rule.value is None:
            out.lookup_rules.append(rule.id)
            continue
        mask = _rule_mask(rule, idx, parcels, out.unknown_classes)
        target = slice(None) if mask is None else mask
        _write(bill, today, rule.field, target, rule.value)
        if rule.field in bill_nf:
            _write(bill_nf, today_nf, rule.field, target, False)
        if rule.field in ("adu_allowed", "adu_allowed_by_right") and rule.value:
            # FI-23: benchmark 1 lifts the recorded ADU limits where it allows ADUs.
            for name in ADU_LIMIT_FIELDS:
                _write(bill, today, name, target, np.nan)
        out.causing_rules.setdefault(rule.field, []).append(rule.id)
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


def _write(
    side: dict[str, Array], base: dict[str, Array], name: str, target: Any, value: Any
) -> None:
    """Set side[name][target] = value, copying first while it is still base's array."""
    if side[name] is base[name]:
        side[name] = side[name].copy()
    side[name][target] = value
