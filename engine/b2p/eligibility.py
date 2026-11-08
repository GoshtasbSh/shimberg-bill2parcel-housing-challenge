"""This module runs the scope step and the eligibility step of the engine.

Scope keeps the parcels inside a rules file's jurisdictions; eligibility gives every
parcel and option one status (no_estimate, excluded, not_allowed, missing_inputs,
eligible) with a reason. Session 04 made it; every list it uses is a setting the UI
can change.
"""

from collections.abc import Mapping
from dataclasses import dataclass, field, replace
from functools import cache
from types import MappingProxyType
from typing import Any, Literal, cast

import numpy as np
import numpy.typing as npt
import pyarrow as pa  # type: ignore[import-untyped]
import pyarrow.compute as pc  # type: ignore[import-untyped]

from b2p import states
from b2p.assumptions import AssumptionSet
from b2p.rules import RulesFile, effective_county_area
from b2p.scenario import (
    BASELINE_FIELD,
    BASELINE_KEYS,
    ZONING_CLASSES,
    Resolved,
    default_assumptions,
    setting_values,
)

Array = npt.NDArray[Any]
Side = Literal["today", "bill"]

OPTIONS: tuple[str, ...] = (
    "keep",
    "adu",
    "duplex",
    "triplex_fourplex",
    "small_apartments",
    "transit_multifamily",
)
# In order of precedence: the first that applies to a parcel and option is its status.
STATUSES: tuple[str, ...] = (
    "no_estimate",
    "excluded",
    "not_allowed",
    "missing_inputs",
    "eligible",
)
_MULTI = OPTIONS[2:]
RENT_COLUMNS: tuple[str, ...] = tuple(f"rent_{b}br" for b in range(5))
PREMIUM_COLUMN = "rent_premium_new_build"  # per parcel, from rents-acs (V12)

# Per-lot unit caps an option may use; the largest known cap wins. NaN with no NOT
# FOUND flag means no per-lot cap (density governs, checked by the envelope).
UNIT_CAP_FIELDS: Mapping[str, tuple[str, ...]] = MappingProxyType(
    {
        "duplex": ("max_units_by_right", "mm_max_units"),
        "triplex_fourplex": ("max_units_by_right", "mm_max_units"),
        "small_apartments": ("max_units_by_right", "mm_max_units"),
        "transit_multifamily": ("max_units_by_right", "transit_max_units"),
    }
)
# Stories an option may use; the largest known value wins (as for the unit caps).
STORY_FIELDS: Mapping[str, tuple[str, ...]] = MappingProxyType(
    {
        "duplex": ("height_max_stories", "mm_max_stories"),
        "triplex_fourplex": ("height_max_stories", "mm_max_stories"),
        "small_apartments": ("height_max_stories", "mm_max_stories"),
        "transit_multifamily": ("height_max_stories", "transit_max_stories"),
    }
)

# Parcel columns that may be missing, in the order a missing list names them.
INPUT_COLUMNS: tuple[str, ...] = (
    "use_code",
    "zoning_class",
    "lot_sqft",
    "just_value",
    "living_area",
    "total_millage",
    "transit_dist_m",
    *RENT_COLUMNS,
    "in_acsc",
    "flood_zone",
    PREMIUM_COLUMN,  # V12: the county new-build premium (rents-acs B25111); bit 14
)
_BIT = {name: np.uint32(1 << i) for i, name in enumerate(INPUT_COLUMNS)}
# With not_found_as_missing_input on, a needed baseline value that is NOT FOUND (and
# no applied rule gives one) is a missing input: one bit per baseline key from bit
# 16, and the parcel's zoning class position in bits 24 to 27 so the entry names it.
_NF_SHIFT, _CLASS_SHIFT = 16, 24
_NF_BIT = {key: np.uint32(1 << (_NF_SHIFT + i)) for i, key in enumerate(BASELINE_KEYS)}
_NF_MASK = int(np.bitwise_or.reduce(list(_NF_BIT.values())))
# Columns each option needs besides use_code (base), rent and the exemption inputs.
_MULTI_NEEDS = (
    "zoning_class",
    "lot_sqft",
    "just_value",
    "living_area",
    "total_millage",
)
_NEEDS: Mapping[str, tuple[str, ...]] = MappingProxyType(
    {
        "adu": ("zoning_class", "lot_sqft", "living_area", "total_millage"),
        "duplex": _MULTI_NEEDS,
        "triplex_fourplex": _MULTI_NEEDS,
        "small_apartments": _MULTI_NEEDS,
        "transit_multifamily": (*_MULTI_NEEDS, "transit_dist_m"),
    }
)
_SIDE_TEXT = {"today": "today", "bill": "under the bill"}


@dataclass(frozen=True)
class EligibilitySettings:
    """Values the UI settings panel may change; build them with from_assumptions.

    The provisional defaults (S04) live in the assumption set, never here:
    base_use_codes_<option>, vacant_use_codes, min_units_<option> and
    not_found_as_missing_input (true: a needed NOT FOUND baseline value with no rule
    value makes the option missing_inputs; false: the *_not_found fallbacks of the
    envelope and pro forma apply). flood_zones
    None means a flood exemption excludes FEMA special flood hazard areas (sfha
    true). rent_bedrooms None means every rent column is needed.
    """

    base_use_codes: Mapping[str, tuple[str, ...]]
    min_units: Mapping[str, int]
    vacant_use_codes: tuple[str, ...]
    not_found_as_missing_input: bool
    flood_zones: tuple[str, ...] | None = None
    rent_bedrooms: Mapping[str, int] | None = None

    def __post_init__(self) -> None:
        for name, options in (("base_use_codes", OPTIONS[1:]), ("min_units", _MULTI)):
            missing = [o for o in options if o not in getattr(self, name)]
            if missing:
                raise ValueError(f"{name} lacks options: {', '.join(missing)}")

    @classmethod
    def from_assumptions(cls, s: AssumptionSet) -> "EligibilitySettings":
        """Return the settings the assumption set gives; raise ValueError on a gap."""
        v = setting_values(s)
        return cls(
            base_use_codes={
                o: cast(tuple[str, ...], v[f"base_use_codes_{o}"]) for o in OPTIONS[1:]
            },
            min_units={o: int(cast(float, v[f"min_units_{o}"])) for o in _MULTI},
            vacant_use_codes=cast(tuple[str, ...], v["vacant_use_codes"]),
            not_found_as_missing_input=bool(v["not_found_as_missing_input"]),
        )


@cache
def default_settings() -> EligibilitySettings:
    """Return the settings of the default assumption set (fl-2026q3.yaml), once."""
    return EligibilitySettings.from_assumptions(default_assumptions())


@dataclass(frozen=True)
class Eligibility:
    """One option's per-parcel result, in parcel order.

    status holds one of STATUSES; eligible is status == "eligible"; base is True when
    the parcel's use (and, for an ADU, an existing dwelling) fits the option. missing
    holds a tuple of the option's missing entries per parcel (input columns, then
    "baseline <key> NOT FOUND (<class>)"), empty when none.
    """

    option: str
    base: Array
    eligible: Array
    status: Array
    reason: Array
    proxy_flag: Array
    missing: Array
    missing_bits: Array = field(repr=False)


def settings_for(
    rf: RulesFile | None,
    params: Mapping[str, float] | None,
    base: EligibilitySettings | None = None,
) -> EligibilitySettings:
    """Return settings with the rules file's flood zone list and the rent bedrooms.

    The flood zone list is scope.thresholds["flood_zones"], comma separated. Bedrooms
    come from the assumption keys bedrooms_adu and bedrooms_multi.
    """
    out = base or default_settings()
    if rf is not None and "flood_zones" in rf.scope.thresholds:
        listed = rf.scope.thresholds["flood_zones"]
        if not isinstance(listed, str):
            raise ValueError(
                "scope.thresholds.flood_zones must be comma separated text"
            )
        zones = tuple(z.strip() for z in listed.split(",") if z.strip())
        out = replace(out, flood_zones=zones)
    if params is not None:
        rooms: dict[str, int] = {}
        for key, options in (("bedrooms_adu", ("adu",)), ("bedrooms_multi", _MULTI)):
            value = float(params[key])
            if not value.is_integer() or not 0 <= value < len(RENT_COLUMNS):
                raise ValueError(f"{key} must be a whole number from 0 to 4: {value}")
            rooms |= dict.fromkeys(options, int(value))
        out = replace(out, rent_bedrooms=rooms)
    return out


def in_scope(rf: RulesFile | None, parcels: pa.Table) -> Array:
    """Return True for each parcel inside the rules file's jurisdictions.

    No rules file reaches every parcel. A state scope matches county FIPS codes of
    the active state pack (Florida 12...), a municipality scope place_geoid. A county
    scope matches county_fips and, unless its effective county_area is whole_county
    (A1-6, Session V07), only unincorporated parcels: place_geoid '' or NULL (no
    place, so unincorporated). Before V07 a county scope also took city parcels.
    """
    n = parcels.num_rows
    if rf is None:
        return np.ones(n, dtype=bool)
    level, codes = rf.scope.applies_to, rf.scope.jurisdictions
    if level == "state":
        state = states.active().state_fips
        hit = pc.starts_with(parcels.column("county_fips"), state)
    else:
        column = "county_fips" if level == "county" else "place_geoid"
        hit = pc.is_in(parcels.column(column), value_set=pa.array(codes, pa.string()))
        if level == "county" and effective_county_area(rf) == "unincorporated":
            place = pc.fill_null(parcels.column("place_geoid"), "")
            hit = pc.and_(hit, pc.equal(place, ""))
    return np.asarray(pc.fill_null(hit, False).to_numpy(zero_copy_only=False), bool)


def apply_scope(resolved: Resolved, scope: Array) -> Resolved:
    """Return a copy whose bill values outside the scope are today's values."""
    bill = {k: np.where(scope, v, resolved.today[k]) for k, v in resolved.bill.items()}
    bill_nf = {
        k: np.where(scope, v, resolved.today_not_found[k])
        for k, v in resolved.bill_not_found.items()
    }
    return replace(resolved, bill=bill, bill_not_found=bill_nf)


def _bool(parcels: pa.Table, name: str, null: bool) -> Array:
    filled = pc.fill_null(parcels.column(name), null)
    return np.asarray(filled.to_numpy(zero_copy_only=False), dtype=bool)


def _number(parcels: pa.Table, name: str) -> Array:
    column = pc.cast(parcels.column(name), pa.float64())
    return np.array(column.to_numpy(zero_copy_only=False), dtype=np.float64)


def existing_living_area(
    parcels: pa.Table, settings: EligibilitySettings | None = None
) -> Array:
    """Return each parcel's living area in sqft, NaN where it is unknown.

    A vacant-coded parcel with no value gets 0. Envelope and pro forma read it here.
    """
    cfg = settings or default_settings()
    living = _number(parcels, "living_area")
    vacant = _bool_in(parcels, "use_code", cfg.vacant_use_codes)
    living[np.isnan(living) & vacant] = 0.0
    return living


def _null_bits(parcels: pa.Table, living: Array) -> Array:
    """Return a bit per input column that is NULL (or empty text) for each parcel."""
    bits = np.zeros(parcels.num_rows, dtype=np.uint32)
    for name in INPUT_COLUMNS:
        if name == "living_area":
            bits[np.isnan(living)] |= _BIT[name]
            continue
        column = parcels.column(name)
        null = pc.is_null(column, nan_is_null=pa.types.is_floating(column.type))
        if pa.types.is_string(column.type) or pa.types.is_large_string(column.type):
            null = pc.or_(null, pc.equal(pc.utf8_trim_whitespace(column), ""))
        if name == "transit_dist_m" and "transit_within_1mi" in parcels.column_names:
            # The parcels view leaves the distance NULL with transit_within_1mi false
            # when the nearest stop is over 1 mile away: known, not missing.
            null = pc.and_(null, pc.is_null(parcels.column("transit_within_1mi")))
        flags = np.asarray(pc.fill_null(null, True).to_numpy(zero_copy_only=False))
        bits[flags.astype(bool)] |= _BIT[name]
    return bits


@cache
def missing_names(bits: int) -> tuple[str, ...]:
    """Return the missing entries one bit pattern stands for, input columns first.

    A NOT FOUND baseline value reads "baseline <key> NOT FOUND (<zoning class>)".
    """
    names = [name for name in INPUT_COLUMNS if bits & int(_BIT[name])]
    if bits & _NF_MASK:
        cls = ZONING_CLASSES[(bits >> _CLASS_SHIFT) & 0xF]
        names += [
            f"baseline {key} NOT FOUND ({cls})"
            for key in BASELINE_KEYS
            if bits & int(_NF_BIT[key])
        ]
    return tuple(names)


def _names(bits: Array) -> tuple[Array, Array, Array]:
    """Return tuples of missing entries and reasons per distinct bit pattern.

    The third array maps each parcel to its pattern; the last slot holds no names.
    """
    keys, inverse = np.unique(bits, return_inverse=True)
    tuples = np.empty(len(keys) + 1, dtype=object)
    texts = np.empty(len(keys) + 1, dtype=object)
    for i, key in enumerate(keys):
        names = missing_names(int(key))
        tuples[i] = names
        texts[i] = f"missing inputs: {', '.join(names)}"
    tuples[-1], texts[-1] = (), ""
    return tuples, texts, inverse.reshape(-1)


def _by_value(column: pa.ChunkedArray, template: str, null: str = "") -> Array:
    """Return template.format(value=...) per parcel, built once per distinct value."""
    encoded = pc.dictionary_encode(pc.fill_null(column, null)).combine_chunks()
    texts = np.array(
        [template.format(value=v) for v in encoded.dictionary.to_pylist()] or [""],
        dtype=object,
    )
    return texts[np.asarray(encoded.indices.to_numpy(zero_copy_only=False), np.intp)]


def _class_names(parcels: pa.Table) -> tuple[Array, Array]:
    """Return each parcel's class position (unknown last) and its class text."""
    column = parcels.column("zoning_class")
    index = pc.fill_null(
        pc.index_in(column, value_set=pa.array(ZONING_CLASSES)), len(ZONING_CLASSES)
    )
    idx = np.asarray(index.to_numpy(zero_copy_only=False), dtype=np.intp)
    return idx, _by_value(column, "{value}")


def _rules_text(resolved: Resolved, name: str) -> str:
    ids = resolved.causing_rules.get(name, [])
    return f"rule {', '.join(ids)}" if ids else "the rules file"


def _unit_cap(
    values: Mapping[str, Array], not_found: Mapping[str, Array], names: tuple[str, ...]
) -> Array:
    """Return the largest per-lot cap; inf when uncapped, NaN when NOT FOUND."""
    caps = [
        np.where(np.isnan(values[name]) & ~not_found[name], np.inf, values[name])
        for name in names
    ]
    return np.fmax.reduce(caps) if len(caps) > 1 else caps[0]


def _all(not_found: Mapping[str, Array], names: tuple[str, ...]) -> Array:
    """Return True where every one of the fields is NOT FOUND (no value to use)."""
    out = not_found[names[0]]
    for name in names[1:]:
        out = out & not_found[name]
    return np.asarray(out, dtype=bool)


def _flag_bits(parts: list[tuple[str, Array]], n: int) -> Array:
    """Return the uint32 NOT FOUND bits of (baseline key, flags) pairs, in place."""
    bits = np.zeros(n, dtype=np.uint32)
    for name, flags in parts:
        part = flags.astype(np.uint32)
        part <<= np.uint32(_NF_SHIFT + BASELINE_KEYS.index(name))
        bits |= part
    return bits


def _side_nf_bits(
    values: Mapping[str, Array], not_found: Mapping[str, Array], known: Array
) -> dict[str, Array]:
    """Return one side's NOT FOUND baseline bits per option, before the zoning step.

    A value counts as NOT FOUND only when no field the option reads for it has a
    value: a rule value on the field or on a sibling (mm_max_stories beside
    height_max_stories, the larger is used) overrides it. Unknown classes get no
    bits: they are left to the "no baseline row" refusal. Options that read the same
    fields share one array, so each is built once per side.
    """
    n = len(known)
    key = BASELINE_FIELD
    coverage = ("lot_coverage_max", not_found[key["lot_coverage_max"]])
    density = _all(not_found, ("min_lot_per_unit_sqft", "max_density_du_per_acre"))
    common = _flag_bits(
        [
            coverage,
            ("parking_min_per_unit", not_found[key["parking_min_per_unit"]]),
            ("approval_by_right", not_found[key["approval_by_right"]]),
        ],
        n,
    )
    adu = _flag_bits(
        [
            coverage,
            (
                "parking_min_per_unit",
                _all(not_found, (key["parking_min_per_unit"], "adu_parking_spaces")),
            ),
            ("adu_by_right", not_found[key["adu_by_right"]]),
        ],
        n,
    )
    multi = common | _flag_bits(
        [
            ("min_lot_per_unit_sqft", density),
            ("height_max_stories", _all(not_found, STORY_FIELDS["duplex"])),
        ],
        n,
    )
    transit = common | _flag_bits(
        [
            (
                "min_lot_per_unit_sqft",
                density & np.isnan(values["transit_density_du_per_acre"]),
            ),
            (
                "height_max_stories",
                _all(not_found, STORY_FIELDS["transit_multifamily"]),
            ),
        ],
        n,
    )
    out = {"adu": adu, "transit_multifamily": transit}
    out |= {o: multi for o in _MULTI if o != "transit_multifamily"}
    for bits in (adu, multi, transit):
        np.multiply(bits, known, out=bits)
    return out


def _nf_bits(
    option: str, side_bits: Array, zoning_nf: Array, known: Array, class_bits: Array
) -> Array:
    """Return one option's NOT FOUND bits with its zoning step's own NOT FOUND
    (adu_allowed, or every per-lot unit cap field) and the class bits."""
    name = "adu_allowed" if option == "adu" else "max_units_by_right"
    bits = (zoning_nf & known).astype(np.uint32)
    bits <<= np.uint32(_NF_SHIFT + BASELINE_KEYS.index(name))
    bits |= side_bits
    np.bitwise_or(bits, class_bits, out=bits, where=bits != 0)
    return bits


class _Assign:
    """Fill status and reason in precedence order: the first claim of a parcel wins."""

    def __init__(self, n: int) -> None:
        self.status = np.full(n, "eligible", dtype="<U14")
        self.reason = _no_texts(n)
        self.done = np.zeros(n, dtype=bool)

    def claim(self, mask: Array, status: str, reason: Array | str) -> None:
        hit = mask & ~self.done
        if not hit.any():
            return
        self.status[hit] = status
        self.reason[hit] = reason[hit] if isinstance(reason, np.ndarray) else reason
        self.done |= hit


def eligibility(
    resolved: Resolved,
    parcels: pa.Table,
    side: Side,
    settings: EligibilitySettings | None = None,
) -> dict[str, Eligibility]:
    """Return each option's per-parcel eligibility on one side (today or the bill).

    Precedence: no_estimate (critical state concern exemption), missing base inputs,
    not in the option base, excluded (listed flood zone), no zoning class, zoning's
    answer NOT FOUND (switch on), not allowed by zoning, other missing inputs (with
    the switch on, also every other NOT FOUND baseline value the option needs),
    eligible. Keep is eligible for every parcel.
    """
    if side not in _SIDE_TEXT:
        raise ValueError(f"side must be 'today' or 'bill', not {side!r}")
    cfg = settings or default_settings()
    values = resolved.today if side == "today" else resolved.bill
    not_found = resolved.today_not_found if side == "today" else resolved.bill_not_found
    n = parcels.num_rows
    when = _SIDE_TEXT[side]

    proxy = _bool_text(parcels, "zoning_source", "proxy")
    living = existing_living_area(parcels, cfg)
    null_bits = _null_bits(parcels, living)
    idx, class_text = _class_names(parcels)
    known = idx < len(ZONING_CLASSES)
    class_bits = np.where(known, idx, 0).astype(np.uint32)
    class_bits <<= np.uint32(_CLASS_SHIFT)
    side_nf = (
        _side_nf_bits(values, not_found, known)
        if cfg.not_found_as_missing_input
        else None
    )

    acsc_on = values["exempt_critical_state_concern"].astype(bool)
    in_acsc = _bool(parcels, "in_acsc", False)
    no_estimate = acsc_on & in_acsc
    acsc_text = _by_value(
        parcels.column("acsc_name"),
        "in the area of critical state concern {value}; "
        f"{_rules_text(resolved, 'exempt_critical_state_concern')} exempts it, "
        "so no estimate",
        null="(no name given)",
    )
    flood_on = values["exempt_flood_zone"].astype(bool)
    if cfg.flood_zones is None:
        in_listed = _bool(parcels, "sfha", False)
    else:
        in_listed = _bool_in(parcels, "flood_zone", cfg.flood_zones)
    excluded = flood_on & in_listed
    flood_text = _by_value(
        parcels.column("flood_zone"),
        "flood zone {value} is excluded by "
        f"{_rules_text(resolved, 'exempt_flood_zone')}",
    )
    # Exemption inputs count only where that exemption applies to the parcel.
    exempt_bits = np.where(acsc_on, _BIT["in_acsc"], 0) | np.where(
        flood_on, _BIT["flood_zone"], 0
    )
    exempt_bits = exempt_bits.astype(np.uint32)

    keep = np.ones(n, dtype=bool)
    out = {
        "keep": Eligibility(
            option="keep",
            base=keep,
            eligible=keep.copy(),
            status=np.full(n, "eligible", dtype="<U14"),
            reason=_no_texts(n),
            proxy_flag=proxy,
            missing=_empty_tuples(n),
            missing_bits=np.zeros(n, dtype=np.uint32),
        )
    }
    for option in OPTIONS[1:]:
        codes = cfg.base_use_codes[option]
        in_codes = _bool_in(parcels, "use_code", codes)
        base_bits = np.uint32(_BIT["use_code"])
        base = in_codes.copy()
        if option == "adu":
            base_bits |= _BIT["living_area"]
            base &= living > 0
        use_missing = (null_bits & _BIT["use_code"]) > 0
        rent = (
            RENT_COLUMNS
            if cfg.rent_bedrooms is None
            else (RENT_COLUMNS[cfg.rent_bedrooms[option]],)
        )
        need = np.uint32(0)
        for name in (*_NEEDS[option], *rent, PREMIUM_COLUMN):
            need |= _BIT[name]
        bits = null_bits & (need | base_bits | exempt_bits)
        allowed, why, zoning_nf = _zoning(
            option, values, not_found, idx, class_text, cfg, when
        )
        if side_nf is not None:
            bits |= _nf_bits(option, side_nf[option], zoning_nf, known, class_bits)
        tuples, texts, pattern = _names(bits)
        missing_text = texts[pattern]

        a = _Assign(n)
        a.claim(no_estimate, "no_estimate", acsc_text)
        a.claim(
            acsc_on & ((null_bits & _BIT["in_acsc"]) > 0),
            "missing_inputs",
            missing_text,
        )
        a.claim(use_missing, "missing_inputs", missing_text)
        a.claim(
            ~in_codes,
            "not_allowed",
            f"use code not in the {option} base ({', '.join(codes)})",
        )
        if option == "adu":
            a.claim((null_bits & base_bits) > 0, "missing_inputs", missing_text)
            a.claim(~base, "not_allowed", "an ADU needs an existing dwelling")
        a.claim(
            flood_on & ((null_bits & _BIT["flood_zone"]) > 0),
            "missing_inputs",
            missing_text,
        )
        a.claim(excluded, "excluded", flood_text)
        a.claim((null_bits & _BIT["zoning_class"]) > 0, "missing_inputs", missing_text)
        if cfg.not_found_as_missing_input:
            # Zoning's answer is NOT FOUND: unknown, so a missing input, not a no.
            a.claim(zoning_nf & known, "missing_inputs", missing_text)
        a.claim(~allowed, "not_allowed", why)
        a.claim(bits > 0, "missing_inputs", missing_text)
        is_missing = a.status == "missing_inputs"
        # The missing list is non-empty exactly when the status is missing_inputs.
        bits = np.where(is_missing, bits, 0).astype(np.uint32)
        missing = tuples[np.where(is_missing, pattern, len(tuples) - 1)]
        out[option] = Eligibility(
            option=option,
            base=base,
            eligible=a.status == "eligible",
            status=a.status,
            reason=a.reason,
            proxy_flag=proxy,
            missing=missing,
            missing_bits=bits,
        )
    return out


def _zoning(
    option: str,
    values: Mapping[str, Array],
    not_found: Mapping[str, Array],
    idx: Array,
    class_text: Array,
    cfg: EligibilitySettings,
    when: str,
) -> tuple[Array, Array, Array]:
    """Return whether zoning allows the option on this side, why not, and where the
    answer is NOT FOUND (adu_allowed, or every per-lot unit cap field)."""
    n = len(idx)
    unknown = idx == len(ZONING_CLASSES)
    classes = [*ZONING_CLASSES, ""]
    if option == "adu":
        nf = not_found["adu_allowed"]
        allowed = values["adu_allowed"].astype(bool) & ~nf
        no = [f"ADUs are not allowed in zoning class {c} {when}" for c in classes]
        unknown_text = [
            f"ADU allowed is NOT FOUND for zoning class {c}" for c in classes
        ]
        reason = np.where(
            nf, np.array(unknown_text, object)[idx], np.array(no, object)[idx]
        )
    else:
        need = cfg.min_units[option]
        cap = _unit_cap(values, not_found, UNIT_CAP_FIELDS[option])
        nf = np.isnan(cap)
        allowed = ~nf & (cap >= need)
        blocked = ~allowed & ~nf
        reason = _no_texts(n)
        if blocked.any():
            # One text per distinct (class, cap) pair, then a lookup per parcel.
            caps, cap_at = np.unique(cap[blocked], return_inverse=True)
            pairs, pair_at = np.unique(
                idx[blocked] * len(caps) + cap_at.reshape(-1), return_inverse=True
            )
            texts = []
            for pair in pairs:
                c = caps[pair % len(caps)]
                words = f"at most {c:g} unit{'' if c == 1 else 's'} per lot"
                texts.append(
                    f"zoning class {classes[pair // len(caps)]} allows {words} "
                    f"{when}; {option} needs {need}"
                )
            reason[blocked] = np.array(texts, object)[pair_at.reshape(-1)]
        nf_text = np.array(
            [f"max units per lot is NOT FOUND for zoning class {c}" for c in classes],
            object,
        )
        reason[nf] = nf_text[idx[nf]]
    reason[unknown] = "zoning class " + class_text[unknown] + " has no baseline row"
    return allowed, reason, np.asarray(nf, dtype=bool)


def _bool_in(parcels: pa.Table, name: str, values: tuple[str, ...]) -> Array:
    hit = pc.is_in(parcels.column(name), value_set=pa.array(values, pa.string()))
    return np.asarray(pc.fill_null(hit, False).to_numpy(zero_copy_only=False), bool)


def _bool_text(parcels: pa.Table, name: str, value: str) -> Array:
    hit = pc.equal(parcels.column(name), value)
    return np.asarray(pc.fill_null(hit, False).to_numpy(zero_copy_only=False), bool)


def _no_texts(n: int) -> Array:
    """Return n empty texts; empty then fill is about 5 times faster than np.full."""
    out = np.empty(n, dtype=object)
    out.fill("")
    return out


def _empty_tuples(n: int) -> Array:
    out = np.empty(n, dtype=object)
    out.fill(())
    return out
