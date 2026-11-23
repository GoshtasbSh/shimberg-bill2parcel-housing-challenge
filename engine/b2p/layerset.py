"""This module holds the layer set of a layer-variant run (AMENDMENT-A1 A1-4): which
layers a run turns off, the fallback each one takes, and the stamps a variant carries.
Session V25b made it (WP1, lead decisions Q1 to Q4 of 2026-11-22).

A layer turned off reads as if the store had been built without it, so the variant
never rebuilds the store and never writes data/. The joined layers (zoning, flood,
transit, ACSC) are merged into store/parcel_joins at build time, so their fallback is a
rule on the parcels table after the read. The view layers (impact fees, insurance) are
hidden from their readers. A layer whose manifest declares no fallback, or declares
kind none, is refused with the reason.
"""

from collections.abc import Iterable, Mapping
from functools import cache

import pyarrow as pa  # type: ignore[import-untyped]
import pyarrow.compute as pc  # type: ignore[import-untyped]

from b2p.manifests import Fallback, is_active, load_layer
from b2p.parcels_view import CLASS_COLUMNS
from b2p.registry import layers_dir

ZONING = "zoning-verified"
# Every variant carries this stamp first (lead decision Q3): the fit is not redone.
SENSITIVITY_LABEL = (
    "data sensitivity of the bill's change, not a policy effect; "
    "fit held at the parent's data"
)
_NO_STOPS = "no transit-ntad data"  # the build's basis without stops (b2p.parcels)
# The columns each joined layer writes into parcel_joins and the parcels view reads.
COLUMNS: Mapping[str, tuple[str, ...]] = {
    "flood-nfhl": ("flood_zone", "sfha"),
    "transit-gtfs": ("transit_dist_m", "transit_within_1mi"),
    "transit-ntad": tuple(c for c, _ in CLASS_COLUMNS),
    "acsc-boundaries": ("in_acsc", "acsc_name"),
}
_BASIS = frozenset({"walk_dist_basis", "tod_major_basis"})
# The store views a view layer feeds; its readers skip a hidden view.
VIEWS: Mapping[str, frozenset[str]] = {
    "impact-fees": frozenset({"impact_fees"}),
    "nfip-policies": frozenset({"nfip_policies"}),
    "oir-premiums": frozenset({"oir_premiums"}),
}
_RULES = frozenset(COLUMNS) | frozenset(VIEWS) | {ZONING}


@cache
def _manifests() -> dict[str, tuple[bool, Fallback | None]]:
    out: dict[str, tuple[bool, Fallback | None]] = {}
    for path in sorted(layers_dir().glob("*/manifest.yaml")):
        m = load_layer(path)
        out[m.id] = (is_active(m), m.fallback)
    return out


def layer_ids() -> list[str]:
    """Return every layer id with a manifest, sorted."""
    return sorted(_manifests())


def fallbacks() -> dict[str, Fallback]:
    """Return the declared fallback of every layer that declares one."""
    return {k: f for k, (_, f) in _manifests().items() if f is not None}


def check(off: Iterable[str]) -> tuple[str, ...]:
    """Return the layer set sorted and unique; raise ValueError (starting "refused:")
    for an unknown or proposed layer, one that declares no fallback or kind none, or
    one whose fallback the engine has no rule for."""
    got = tuple(sorted(set(off)))
    if not got:  # the normal path reads no manifest (lead perf check)
        return got
    known = _manifests()
    for lid in got:
        if lid not in known:
            raise ValueError(f"refused: no layer {lid!r} (layers/{lid}/manifest.yaml)")
        active, fall = known[lid]
        if not active:
            raise ValueError(f"refused: layer {lid} is proposed, so no run reads it")
        if fall is None:
            raise ValueError(
                f"refused: layer {lid} declares no fallback in its manifest"
            )
        if fall.kind == "none":
            raise ValueError(f"refused: layer {lid} has no fallback: {fall.text}")
        if lid not in _RULES:
            raise ValueError(
                f"refused: layer {lid} has no fallback rule in b2p.layerset"
            )
    return got


def changed(parent: Iterable[str], change: str) -> tuple[str, ...]:
    """Return the layer set of a variant: change is comma separated -id (turn off) or
    +id (turn back on) against the parent's set. Refuse an entry with no sign, a layer
    already in the asked state, or a set check refuses."""
    now = set(parent)
    for part in (p.strip() for p in change.split(",")):
        sign, lid = part[:1], part[1:]
        if sign not in ("-", "+") or not lid:
            raise ValueError(f"refused: layer change {part!r} is not -<id> or +<id>")
        if sign == "-":
            if lid in now:
                raise ValueError(f"refused: layer {lid} is already off in the parent")
            now.add(lid)
        else:
            if lid not in now:
                raise ValueError(f"refused: layer {lid} is already on in the parent")
            now.discard(lid)
    return check(now)


def hidden_views(off: Iterable[str]) -> set[str]:
    """Return the store views the readers must treat as absent."""
    return {v for lid in off for v in VIEWS.get(lid, ())}


def labels(off: Iterable[str]) -> list[str]:
    """Return the stamps of a variant: the sensitivity label, then each fallback's."""
    got = tuple(off)
    if not got:
        return []
    fall = fallbacks()
    return [SENSITIVITY_LABEL, *(fall[lid].text for lid in got)]


def _nulls(table: pa.Table, names: Iterable[str]) -> pa.Table:
    for name in names:
        i = table.schema.get_field_index(name)
        if i < 0:
            continue
        typ = table.schema.field(i).type
        if name in _BASIS:
            col = pa.array([_NO_STOPS] * table.num_rows, typ)
        else:
            col = pa.nulls(table.num_rows, typ)
        table = table.set_column(i, name, col)
    return table


def apply(
    table: pa.Table, off: tuple[str, ...], proxy_class: pa.Array | None = None
) -> pa.Table:
    """Return the parcels table as read without the joined layers in off.

    zoning-verified off: zoning_class is the parcel's proxy class (proxy_class, read
    from parcel_joins row for row), zoning_source "proxy" where that class is set
    else NULL, zoning_code and compat_dist_m NULL, as b2p.parcels writes with no
    verified polygon. Refuse zoning-verified off without proxy_class. Other columns
    keep."""
    if not off:
        return table
    names = [c for lid in off for c in COLUMNS.get(lid, ())]
    table = _nulls(table, names)
    if ZONING in off:
        if proxy_class is None or len(proxy_class) != table.num_rows:
            raise ValueError(
                "refused: zoning-verified off needs the proxy class of every parcel"
            )
        cls = proxy_class.cast(table.schema.field("zoning_class").type)
        src_type = table.schema.field("zoning_source").type
        source = pc.if_else(
            pc.is_valid(cls), pa.scalar("proxy", src_type), pa.scalar(None, src_type)
        )
        for name, col in (
            ("zoning_class", cls),
            ("zoning_source", source),
        ):
            table = table.set_column(table.schema.get_field_index(name), name, col)
        # V25b (checker B3): the compatibility distance is built from the verified
        # zoning codes (b2p.parcels), so without them it is NULL, as the build writes
        table = _nulls(table, ["zoning_code", "compat_dist_m"])
    return table
