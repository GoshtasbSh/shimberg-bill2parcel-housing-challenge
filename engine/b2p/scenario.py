"""This module turns a rules file and the baseline zoning lookup into parcel values.

It reads assumptions/baseline-zoning.yaml (today's zoning per class, each value sourced
or NOT FOUND), checks the pro forma keys of an assumption set, applies approved rules.
Session 04 made it so eligibility, envelope and pro forma read one resolved scenario.
"""

import datetime as dt
from collections.abc import Mapping
from dataclasses import dataclass, field
from functools import cache
from pathlib import Path
from typing import Any, Literal

import numpy as np
import numpy.typing as npt
import pyarrow as pa  # type: ignore[import-untyped]
import pyarrow.compute as pc  # type: ignore[import-untyped]
from pydantic import BaseModel, ConfigDict, Field, model_validator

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
_BOOL_KEYS = frozenset({"adu_allowed", "adu_by_right", "approval_by_right"})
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
    model_config = _STRICT

    kind: Literal["citation", "derived", "estimate", "not_found", "user"]
    url: str | None = None
    quote: str | None = None
    read_date: dt.date | None = None
    note: str | None = None

    @model_validator(mode="after")
    def _source_is_complete(self) -> "BaselineSource":
        if self.kind in ("citation", "derived", "estimate"):
            if not (self.url or "").strip() or not (self.quote or "").strip():
                raise ValueError(f"a {self.kind} source needs a url and a quote")
            if self.read_date is None:
                raise ValueError(f"a {self.kind} source needs a read_date")
        if self.kind == "not_found" and "NOT FOUND" not in (self.note or ""):
            raise ValueError("a not_found source needs a note saying NOT FOUND and why")
        if self.kind == "user" and not (self.note or "").strip():
            raise ValueError("a user source needs a note")
        return self


class BaselineValue(BaseModel):
    model_config = _STRICT

    value: bool | float | None
    source: BaselineSource

    @model_validator(mode="after")
    def _not_found_has_no_value(self) -> "BaselineValue":
        if self.source.kind == "not_found" and self.value is not None:
            raise ValueError("a NOT FOUND value must be null")
        return self


class BaselineRow(BaseModel):
    model_config = _STRICT

    district: str
    district_name: str
    jurisdiction: str
    parcels: int = Field(ge=0)
    max_units_by_right: BaselineValue
    min_lot_per_unit_sqft: BaselineValue
    lot_coverage_max: BaselineValue
    height_max_stories: BaselineValue
    parking_min_per_unit: BaselineValue
    adu_allowed: BaselineValue
    adu_by_right: BaselineValue
    approval_by_right: BaselineValue

    @model_validator(mode="after")
    def _value_types_fit(self) -> "BaselineRow":
        for key in BASELINE_KEYS:
            value = getattr(self, key).value
            if value is None:
                continue
            if (key in _BOOL_KEYS) != isinstance(value, bool):
                kind = "true or false" if key in _BOOL_KEYS else "a number"
                raise ValueError(f"{self.district} {key} must be {kind}")
            if not isinstance(value, bool) and value < 0:
                raise ValueError(f"{self.district} {key} must not be negative")
        return self


class BaselineTable(BaseModel):
    model_config = _STRICT

    id: Slug
    version: Semver
    title: str
    read_date: dt.date
    rows: dict[str, BaselineRow]

    @model_validator(mode="after")
    def _one_row_per_class(self) -> "BaselineTable":
        if set(self.rows) != set(ZONING_CLASSES):
            missing = sorted(set(ZONING_CLASSES) - set(self.rows))
            extra = sorted(set(self.rows) - set(ZONING_CLASSES))
            raise ValueError(f"baseline rows: missing {missing}, unknown {extra}")
        return self

    def with_overrides(
        self,
        overrides: Mapping[str, Mapping[str, bool | float | None]],
        note: str = "set in the UI settings panel",
    ) -> "BaselineTable":
        """Return a copy with some values replaced and marked user set (UI settings)."""
        rows = dict(self.rows)
        for cls, values in overrides.items():
            if cls not in rows:
                raise ValueError(f"unknown zoning class in override: {cls}")
            unknown = sorted(set(values) - set(BASELINE_KEYS))
            if unknown:
                raise ValueError(f"unknown baseline keys in override: {unknown}")
            data = rows[cls].model_dump()
            for key, value in values.items():
                was = data[key]
                data[key] = {
                    "value": value,
                    "source": {
                        "kind": "user",
                        "note": f"{note}; was {was['value']} ({was['source']['kind']})",
                    },
                }
            rows[cls] = BaselineRow.model_validate(data)
        return self.model_copy(update={"rows": rows})


@dataclass
class Resolved:
    """Per-parcel field arrays today (baseline) and under the bill, in parcel order.

    Numbers are float64 with NaN for no value; flags are bool. A *_not_found array is
    True where the baseline value is NOT FOUND or the parcel has no known zoning class.
    """

    today: dict[str, Array]
    bill: dict[str, Array]
    today_not_found: dict[str, Array]
    bill_not_found: dict[str, Array]
    unknown_fields: list[str] = field(default_factory=list)
    causing_rules: dict[str, list[str]] = field(default_factory=dict)
    lookup_rules: list[str] = field(default_factory=list)
    unknown_classes: list[str] = field(default_factory=list)


def load_baseline(path: Path) -> BaselineTable:
    """Read and validate the baseline zoning table; raise YamlError, ValidationError."""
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


def _class_index(parcels: pa.Table) -> Array:
    """Return each parcel's class position; unknown or NULL gets len(ZONING_CLASSES)."""
    index = pc.index_in(
        parcels.column("zoning_class"), value_set=pa.array(ZONING_CLASSES)
    )
    filled = pc.fill_null(index, len(ZONING_CLASSES))
    return np.asarray(filled.to_numpy(), dtype=np.int8)


def _lookup(table: BaselineTable, key: str) -> tuple[Array, Array]:
    """Return value and NOT FOUND lookups for one key, plus a slot for unknown class."""
    is_bool = key in _BOOL_KEYS
    values = np.zeros(len(ZONING_CLASSES) + 1, dtype=bool if is_bool else np.float64)
    if not is_bool:
        values[:] = np.nan
    not_found = np.ones(len(ZONING_CLASSES) + 1, dtype=bool)
    for i, cls in enumerate(ZONING_CLASSES):
        item: BaselineValue = getattr(table.rows[cls], key)
        not_found[i] = item.source.kind == "not_found"
        if item.value is not None:
            values[i] = item.value
    return values, not_found


def _today(
    table: BaselineTable, idx: Array
) -> tuple[dict[str, Array], dict[str, Array]]:
    """Return the baseline field arrays and NOT FOUND flags for every parcel."""
    today: dict[str, Array] = {}
    not_found: dict[str, Array] = {}
    for key in BASELINE_KEYS:
        values, missing = _lookup(table, key)
        today[BASELINE_FIELD[key]] = values[idx]
        not_found[BASELINE_FIELD[key]] = missing[idx]
    for name, key in TODAY_COPIES.items():
        today[name] = today[key].copy()
        not_found[name] = not_found[key].copy()
    min_lot = today["min_lot_per_unit_sqft"]
    density = np.full(len(idx), np.nan)
    np.divide(SQFT_PER_ACRE, min_lot, out=density, where=min_lot > 0)
    today["max_density_du_per_acre"] = density
    not_found["max_density_du_per_acre"] = not_found["min_lot_per_unit_sqft"].copy()
    for name, spec in REGISTRY.items():
        if name in today or spec.value_type in ("date", "text"):
            continue
        if spec.value_type == "bool":
            today[name] = np.zeros(len(idx), dtype=bool)
        else:
            today[name] = np.full(len(idx), np.nan)
    return today, not_found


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
    rf: RulesFile | None, baseline: BaselineTable, parcels: pa.Table
) -> Resolved:
    """Return per-parcel field values today and under the rules file's approved rules.

    Only approved or edited rules apply; a narrowing restricts a rule by use_code and
    zoning_class. Scope (state, county, place) is applied later by eligibility.
    """
    idx = _class_index(parcels)
    today, today_nf = _today(baseline, idx)
    bill = {name: values.copy() for name, values in today.items()}
    bill_nf = {name: flags.copy() for name, flags in today_nf.items()}
    out = Resolved(
        today=today, bill=bill, today_not_found=today_nf, bill_not_found=bill_nf
    )
    if rf is None:
        return out
    out.unknown_fields = sorted({r.field for r in rf.rules if r.field not in REGISTRY})
    for rule in rf.rules:
        if rule.status not in ("approved", "edited") or rule.field not in bill:
            continue
        if rule.value is None:
            out.lookup_rules.append(rule.id)
            continue
        mask = _rule_mask(rule, idx, parcels, out.unknown_classes)
        target = slice(None) if mask is None else mask
        bill[rule.field][target] = rule.value
        if rule.field in bill_nf:
            bill_nf[rule.field][target] = False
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
