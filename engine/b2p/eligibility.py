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
from b2p.options import ALL_OPTIONS, REGISTRY, UNIT_OPTIONS, spec
from b2p.rules import RulesFile, effective_county_area
from b2p.scenario import (
    BASELINE_FIELD,
    BASELINE_KEYS,
    COMPAT_RULE_FIELD,
    PERMITTED_FIELD,
    PROXY,
    ZONING_CLASSES,
    Resolved,
    default_assumptions,
    option_bits,
    setting_values,
)

Array = npt.NDArray[Any]
Side = Literal["today", "bill"]

OPTIONS: tuple[str, ...] = ALL_OPTIONS  # keep plus the registry (V13, b2p.options)
# In order of precedence: the first that applies to a parcel and option is its status.
STATUSES: tuple[str, ...] = (
    "no_estimate",
    "excluded",
    "not_allowed",
    "missing_inputs",
    "eligible",
)
_MULTI = UNIT_OPTIONS  # every option that counts units (all but the ADU)
# BPS classes of multi-unit buildings (V11d per-building limit; townhouse is 1-unit).
_MULTI_UNIT_BPS = frozenset({"2-units", "3-4 units", "5+ units"})
RENT_COLUMNS: tuple[str, ...] = tuple(f"rent_{b}br" for b in range(5))
PREMIUM_COLUMN = "rent_premium_new_build"  # per parcel, from rents-acs (V12)

# Per-lot unit caps an option may use; the largest known cap wins. NaN with no NOT
# FOUND flag means no per-lot cap (density governs, checked by the envelope).
# The fields follow the option's zoning track in the registry (multi or transit).
_TRACK_CAPS = {
    "multi": ("max_units_by_right", "mm_max_units"),
    "transit": ("max_units_by_right", "transit_max_units"),
}
_TRACK_STORIES = {
    "multi": ("height_max_stories", "mm_max_stories"),
    "transit": ("height_max_stories", "transit_max_stories"),
}
UNIT_CAP_FIELDS: Mapping[str, tuple[str, ...]] = MappingProxyType(
    {o: _TRACK_CAPS[spec(o).track] for o in UNIT_OPTIONS}
)
# Stories an option may use; the largest known value wins (as for the unit caps).
STORY_FIELDS: Mapping[str, tuple[str, ...]] = MappingProxyType(
    {o: _TRACK_STORIES[spec(o).track] for o in UNIT_OPTIONS}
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
# V11e WP2b: the by-right single-family permission (Resolved field, not a baseline
# key) of the options that build a detached house; its NOT FOUND takes free bit 15.
SF_PERMISSION = "sf_detached_by_right"
SF_PERMISSION_OPTIONS = frozenset({"single_family_detached"})
_SF_BIT = np.uint32(1 << 15)
_CLASS_BITS = np.uint32(0xF << _CLASS_SHIFT)
# V11e WP1 FIX (lead decision 2026-11-15): baseline values that only lower the
# units (an upper bound on the footprint or the building), so a NOT FOUND one cannot
# bind where the envelope at its most permissive value is already below the minimum
# (b2p.envelope.cannot_bind). The per-lot cap and the density are never in it.
UPPER_BOUND_KEYS: tuple[str, ...] = ("lot_coverage_max", "height_max_stories")
_UPPER_MASK = np.uint32(sum(int(_NF_BIT[k]) for k in UPPER_BOUND_KEYS))
_BELOW_CLASS = np.uint32((1 << _CLASS_SHIFT) - 1)


def only_upper_bounds(bits: Array) -> Array:
    """Return True where a missing-bits pattern holds at least one NOT FOUND upper
    bound (UPPER_BOUND_KEYS) and no other missing entry (the class bits only name
    the zoning class)."""
    low = np.asarray(bits, dtype=np.uint32) & _BELOW_CLASS
    return np.asarray(((low & _UPPER_MASK) > 0) & ((low & ~_UPPER_MASK) == 0))


# Columns each option needs besides use_code (base), rent and the exemption inputs.
_MULTI_NEEDS = (
    "zoning_class",
    "lot_sqft",
    "just_value",
    "living_area",
    "total_millage",
)
_TRACK_NEEDS = {
    "adu": ("zoning_class", "lot_sqft", "living_area", "total_millage"),
    "multi": _MULTI_NEEDS,
    "transit": (*_MULTI_NEEDS, "transit_dist_m"),
}
_NEEDS: Mapping[str, tuple[str, ...]] = MappingProxyType(
    {o.name: _TRACK_NEEDS[o.track] for o in REGISTRY}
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
    if bits & (_NF_MASK | int(_SF_BIT)):
        cls = ZONING_CLASSES[(bits >> _CLASS_SHIFT) & 0xF]
        names += [
            f"baseline {key} NOT FOUND ({cls})"
            for key in BASELINE_KEYS
            if bits & int(_NF_BIT[key])
        ]
        if bits & int(_SF_BIT):
            names.append(f"baseline {SF_PERMISSION} NOT FOUND ({cls})")
    return tuple(names)


def _sf_permission(
    values: Mapping[str, Array],
    not_found: Mapping[str, Array],
    allowed: Array,
    why: Array,
    zoning_nf: Array,
    bits: Array,
    known: Array,
    class_bits: Array,
    class_text: Array,
    flag: bool,
    when: str,
) -> tuple[Array, Array, Array, Array]:
    """Add the by-right single-family permission (V11e WP2b) to the zoning answer.

    A cited or derived False refuses the option; NOT FOUND (no quoted use table or
    definition) is a missing input, its own bit (15) with the class bits."""
    n = len(allowed)
    sf = np.asarray(values.get(SF_PERMISSION, np.zeros(n, bool)), dtype=bool)
    sf_nf = np.asarray(not_found.get(SF_PERMISSION, np.ones(n, bool)), dtype=bool)
    no = ~sf & ~sf_nf & allowed
    why = why.copy()
    why[no] = (
        "zoning class " + class_text[no] + " does not permit a single-family "
        f"dwelling by right {when}"
    )
    if not flag:
        # Step 2 E: switch off, a NOT FOUND permission refuses with its reason (it
        # had none: an empty reason on a not_allowed parcel)
        gone = sf_nf & allowed
        why[gone] = (
            "zoning class " + class_text[gone] + ": whether a single-family dwelling "
            f"is permitted by right is NOT FOUND {when}"
        )
    allowed = allowed & sf & ~sf_nf
    if flag:
        add = sf_nf & known
        bits = bits | np.where(add, _SF_BIT, np.uint32(0)).astype(np.uint32)
        np.bitwise_or(bits, class_bits, out=bits, where=add)
    return allowed, why, zoning_nf | sf_nf, bits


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
            ("height_max_stories", _all(not_found, _TRACK_STORIES["multi"])),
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
                _all(not_found, _TRACK_STORIES["transit"]),
            ),
        ],
        n,
    )
    by_track = {"adu": adu, "multi": multi, "transit": transit}
    out = {o.name: by_track[o.track] for o in REGISTRY}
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
    # V11d: a parcel whose zoning values come from the D-1.40 class pick (not its
    # own district or code row) is PROXY too.
    src = resolved.sources
    if src is not None and len(src.index.fallback) == n:
        proxy = proxy | src.index.fallback
    else:
        src = None
    # V11e c1 (lead decision 2026-11-16): per option, also PROXY where a field the
    # option reads holds a class PROXY fill (on the bill side, where no rule moved it).
    proxy_read = _proxy_reads(src, values, resolved.today, side == "bill", n)
    permitted = values.get(PERMITTED_FIELD)
    bit_of = option_bits()
    living = existing_living_area(parcels, cfg)
    null_bits = _null_bits(parcels, living)
    # V11e WP3 rest: lots within 100 ft of Gainesville's SF district (Sec. 30-4.8).
    rule_of = values.get(COMPAT_RULE_FIELD)
    compat = np.zeros(n, dtype=bool) if rule_of is None else np.isfinite(rule_of)
    rule_at = np.where(compat, rule_of if rule_of is not None else 0, 0).astype(int)
    sources_now = resolved.sources
    compat_texts = () if sources_now is None else sources_now.compat_texts
    compat &= rule_at < len(compat_texts)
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
        if option in SF_PERMISSION_OPTIONS:
            # A one-story house (b2p.envelope.ONE_STORY_OPTIONS): no height limit can
            # bind it, so a NOT FOUND height is never one of its missing inputs.
            bits = bits & ~_NF_BIT["height_max_stories"]
            bits = np.where(bits & ~_CLASS_BITS, bits, np.uint32(0)).astype(np.uint32)
            allowed, why, zoning_nf, bits = _sf_permission(
                values, not_found, allowed, why, zoning_nf, bits, known, class_bits,
                class_text, side_nf is not None, when,
            )  # fmt: skip
        per_building = values.get("max_units_per_building")
        if (
            compat.any()
            and per_building is not None
            and option != "adu"
            and spec(option).bps_class in _MULTI_UNIT_BPS
        ):  # V11e WP3 rest: name the compatibility rule that refuses the building
            need_units = cfg.min_units[option]
            hit = compat & ~allowed & (per_building < need_units)
            if hit.any():
                why = why.copy()
                texts = np.array(compat_texts, dtype=object)
                why[hit] = texts[rule_at[hit]] + f" {when}; {option} needs {need_units}"
        if permitted is not None and src is not None:  # V11e b1: the use table
            allowed, why, zoning_nf = _permitted(
                option, permitted, bit_of, src, allowed, why, zoning_nf
            )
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
            proxy_flag=proxy | proxy_read.get(option, False),
            missing=missing,
            missing_bits=bits,
        )
    return out


# V11e c1: the fields each option reads whose value can be a class PROXY fill: unit
# cap, density (min lot per unit), coverage and height; the ADU its permission.
def _read_fields(option: str) -> tuple[str, ...]:
    if option == "adu":
        return ("adu_allowed",)
    return (
        *UNIT_CAP_FIELDS[option],
        "min_lot_per_unit_sqft",
        "lot_coverage_max",
        *STORY_FIELDS[option],
    )


def _proxy_reads(
    src: Any,
    values: Mapping[str, Array],
    today: Mapping[str, Array],
    bill: bool,
    n: int,
) -> dict[str, Array]:
    """Return, per option, where a field it reads holds a class PROXY fill (the
    parcel's own row is NOT FOUND there); on the bill side only where the bill
    value is today's (no rule moved it)."""
    if src is None:
        return {}
    flag: dict[str, Array] = {}
    hit: dict[str, Array] = {}
    for option in OPTIONS[1:]:
        out = np.zeros(n, dtype=bool)
        for name in _read_fields(option):
            if name not in hit:
                if name not in src.kinds:
                    hit[name] = np.zeros(n, dtype=bool)
                    continue
                k = src.kinds[name][src.index.cell] == PROXY
                if bill and name in values and name in today:
                    a = np.asarray(values[name])
                    b = np.asarray(today[name])
                    if a.dtype.kind == "f":
                        k &= (a == b) | (np.isnan(a) & np.isnan(b))
                    else:
                        k &= a == b
                hit[name] = k
            out |= hit[name]
        flag[option] = out
    return flag


def _permitted(
    option: str,
    mask: Array,
    bit_of: Mapping[str, int],
    src: Any,
    allowed: Array,
    why: Array,
    zoning_nf: Array,
) -> tuple[Array, Array, Array]:
    """Refuse the option where the parcel's own district lists the options its quoted
    use table permits and this option is not one (V11e b1)."""
    m = np.asarray(mask, dtype=np.float64)
    listed = np.isfinite(m)
    if not listed.any():
        return allowed, why, zoning_nf
    bits = np.where(listed, m, 0.0).astype(np.int64)
    off = listed & ((bits >> bit_of[option]) & 1 == 0)
    if not off.any():
        return allowed, why, zoning_nf
    why = why.copy()
    sections = np.array(src.permitted_section, dtype=object)[src.index.cell[off]]
    why[off] = np.array(
        [f"use not permitted in district ({s})" for s in sections], dtype=object
    )
    return allowed & ~off, why, zoning_nf & ~off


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
        # V11d: a cited units-per-building limit refuses a multi-unit building option
        # that needs more (Gainesville U2: small-scale multi-family 2 to 4 per
        # building), whatever the per-lot answer; one-unit forms (townhouse) are not
        # multi-unit buildings.
        per_building = values.get("max_units_per_building")
        if per_building is not None and spec(option).bps_class in _MULTI_UNIT_BPS:
            over = per_building < need  # NaN: no limit
            if over.any():
                allowed &= ~over
                nf = nf & ~over
                blocked = blocked & ~over
                # One text per distinct (class, limit) pair, then a lookup per parcel.
                lims, lim_at = np.unique(per_building[over], return_inverse=True)
                pairs, pair_at = np.unique(
                    idx[over] * len(lims) + lim_at.reshape(-1), return_inverse=True
                )
                limit_texts = [
                    f"zoning class {classes[p // len(lims)]} allows at most "
                    f"{lims[p % len(lims)]:g} units per building {when}; "
                    f"{option} needs {need}"
                    for p in pairs
                ]
                reason[over] = np.array(limit_texts, object)[pair_at.reshape(-1)]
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
