"""This module builds the parcels view SQL from parcels_view.sql next to it, adding
rents, limits, millage, impact fees, the demand ceiling and the parcels.py spatial joins
to the polygons. proxy_accuracy counts how often the zoning-proxy class matches the
verified class (b2p data proxy-accuracy). Session 03 made it from store.py's view.
Session V02b added county_parcels_sql: the same template with the county filter below
every whole-store window and aggregate, for reading one chunk of counties fast.
Session V07 added the House and Senate district codes (sldl, sldu) of parcel_districts.
Session V12 moved the rents to rents-acs (ACS B25031 per county) and added the B25111
new-build premium with the reasons for NULL rents and premiums.
Session V22 added the walk and stop class columns of CLASS_COLUMNS (walking-network
distance with its basis, statutory hub, TOD major stop); transit_dist_m and
transit_within_1mi keep the pre-V22 straight-line rule (V22 fix round).
"""

from collections.abc import Sequence
from pathlib import Path
from typing import Any

from b2p import store

JOINS = "store/parcel_joins"  # where parcels.py writes the spatial joins

# One attribute row per parcel, so a duplicate NAL id cannot add parcels to the view;
# the order makes the pick the same on every build.
ATTRIBUTES = (
    "SELECT co_no, parcel_id, dor_uc, jv, lnd_val, tot_lvg_area, act_yr_blt, "
    "homestead, phy_zipcd, tax_auth_cd FROM {source} QUALIFY row_number() OVER "
    "(PARTITION BY co_no, parcel_id ORDER BY asmnt_yr DESC, dor_uc, jv, lnd_val, "
    "tot_lvg_area, act_yr_blt, homestead, phy_zipcd, tax_auth_cd) = 1"
)
# Typed empty stand-ins for absent views, so every column exists with NULLs. V13: the
# view no longer reads impact_fees (b2p.fees resolves fees per option and parcel).
_EMPTY = {
    "parcel_attributes": "co_no SMALLINT, asmnt_yr BIGINT, jv BIGINT, lnd_val BIGINT, "
    "tot_lvg_area BIGINT, act_yr_blt BIGINT, homestead BOOLEAN, parcel_id, dor_uc, "
    "phy_zipcd, tax_auth_cd",
    "parcel_place": "co_no SMALLINT, parcel_id, place_geoid",
    "parcel_districts": "co_no SMALLINT, parcel_id, sldl, sldu",
    "rents": "county_fips, rent_0br INTEGER, rent_1br INTEGER, rent_2br INTEGER, "
    "rent_3br INTEGER, rent_4br INTEGER, rent_source, rent_reason, "
    "premium_new_build DOUBLE, premium_reason",
    "income_limits": "county_fips, category_pct SMALLINT, hera_special BOOLEAN, "
    "income_p4 INTEGER, rent_0br INTEGER, rent_1br INTEGER, rent_2br INTEGER, "
    "rent_3br INTEGER, rent_4br INTEGER",
    "millage": "kind, co_no SMALLINT, tax_year SMALLINT, tax_auth_cd, "
    "total_millage DOUBLE",
    "bebr_projections": "county_fips, ceiling_units_per_year DOUBLE",
    "parcel_joins": "co_no SMALLINT, parcel_id, flood_zone, sfha BOOLEAN, "
    "flood_reason, transit_dist_m DOUBLE, transit_within_1mi BOOLEAN, zoning_class, "
    "zoning_source, zoning_confidence DOUBLE, zoning_reason, in_acsc BOOLEAN, "
    "acsc_name, zoning_code, walk_dist_m DOUBLE, walk_within_1mi BOOLEAN, "
    "walk_dist_basis, transit_stop_quarter_mi BOOLEAN, "
    "hub_dist_m DOUBLE, hub_listed_dist_m DOUBLE, hub_half_mi BOOLEAN, "
    "hub_listed_half_mi BOOLEAN, tod_major_dist_m DOUBLE, tod_major_half_mi BOOLEAN, "
    "tod_major_basis, lot_width_m DOUBLE, lot_depth_m DOUBLE, compat_dist_m DOUBLE",
}
# V12 WP2 (D-1.40): a caller adds this name to views when the store's parcel_joins has
# the zoning_code column; a store built before V12 lacks it and reads zoning_code as
# NULL, so its parcels take their jurisdiction from the place code (b2p.scenario).
JOINS_CODE = "parcel_joins.zoning_code"
# V22 WP2 (D-1.29, D-1.37) and the V22 fix round: the walk and stop class columns,
# all written together, a stable contract for V23 and V27a; a store built before them
# (no walk_dist_m) reads every one as NULL.
CLASS_COLUMNS = (
    ("walk_dist_m", "DOUBLE"),
    ("walk_within_1mi", "BOOLEAN"),
    ("walk_dist_basis", "VARCHAR"),
    ("transit_stop_quarter_mi", "BOOLEAN"),
    ("hub_dist_m", "DOUBLE"),
    ("hub_listed_dist_m", "DOUBLE"),
    ("hub_half_mi", "BOOLEAN"),
    ("hub_listed_half_mi", "BOOLEAN"),
    ("tod_major_dist_m", "DOUBLE"),
    ("tod_major_half_mi", "BOOLEAN"),
    ("tod_major_basis", "VARCHAR"),
)
JOINS_CLASSES = "parcel_joins.walk_dist_m"
# V11e: the lot's minimum rotated rectangle sides (setback bound); a store built
# before V11e (no lot_width_m) reads lot_width_ft and lot_depth_ft as NULL, so no
# setback applies there (b2p.envelope, basis no_geometry).
JOINS_LOT = "parcel_joins.lot_width_m"
# V11e WP3 rest: the compatibility distance (b2p.parcels.compat_distance_m); a store
# built before reads it as NULL (no rule applies).
JOINS_COMPAT = "parcel_joins.compat_dist_m"
_MARKERS = (JOINS_CODE, JOINS_CLASSES, JOINS_LOT, JOINS_COMPAT)


def join_markers(con: Any) -> set[str]:
    """Return the JOINS_* markers of the columns the store's parcel_joins view has."""
    found = con.sql(
        "SELECT column_name FROM duckdb_columns() WHERE table_name = 'parcel_joins' "
        "AND column_name IN ('zoning_code', 'walk_dist_m', 'lot_width_m', "
        "'compat_dist_m')"
    ).fetchall()
    names = {r[0] for r in found}
    return {m for m in _MARKERS if m.split(".")[1] in names}


# V12 (lead gate 2026-11-07): the rents columns the parcels view reads. A store built
# before V12 has the retired HUD rents view instead; its unresolved columns bound to
# the outer query inside a window and DuckDB failed with a Binder error.
RENTS_COLUMNS = (
    "county_fips",
    "rent_0br",
    "rent_1br",
    "rent_2br",
    "rent_3br",
    "rent_4br",
    "premium_new_build",
)
# Proven on a clone of main data (lead gate 2026-11-07): the fetch writes rents-acs
# and rebuilds the store (rents view and parcel_joins.zoning_code); build-store
# rebuilds it again from the data already there; verify checks the lock.
REBUILD_COMMANDS = (
    "uv run b2p data fetch rents-acs --counties 11",
    "uv run b2p data build-store",
    "uv run b2p data verify",
)
REBUILD = (
    f"{REBUILD_COMMANDS[0]} (fetches rents-acs and rebuilds the store; "
    f"{REBUILD_COMMANDS[1]} rebuilds it from data already fetched), then "
    f"{REBUILD_COMMANDS[2]}"
)


def check_rents_view(con: Any) -> None:
    """Raise ValueError naming the missing columns and the rebuild commands when the
    store has a rents view without the rents-acs columns (built before V12). No rents
    view is fine: the typed empty stand-in gives NULL rents with a reason."""
    have = {
        str(r[0])
        for r in con.sql(
            "SELECT column_name FROM duckdb_columns() WHERE table_name = 'rents'"
        ).fetchall()
    }
    if not have:
        return
    missing = [c for c in RENTS_COLUMNS if c not in have]
    if missing:
        raise ValueError(
            "the parcel store was built before V12: its rents view lacks the "
            f"rents-acs columns {', '.join(missing)} (it still reads the retired HUD "
            f"layer). Rebuild it: {REBUILD}"
        )


_VIEW = Path(__file__).with_name("parcels_view.sql")
# Views keyed by co_no that the per-county read filters below every window.
_FILTERED = ("parcel_polygons", "parcel_place", "parcel_joins", "parcel_districts")


def _empty(view: str) -> str:
    """Return a CTE named view with the typed columns of _EMPTY and no rows."""
    cols = [c.split() for c in _EMPTY[view].split(", ")]
    typed = (f"NULL::{c[1] if len(c) > 1 else 'VARCHAR'} AS {c[0]}" for c in cols)
    return f"{view} AS (SELECT {', '.join(typed)} WHERE false),"


def parcels_sql(views: set[str], counties: Sequence[int] | None = None) -> str:
    """Return CREATE VIEW parcels over the polygons, one row per polygon row.

    An absent layer view is replaced by a typed empty stand-in, so its columns are NULL
    and the row count never depends on which layers are present. A place code is empty
    for a point outside every place and NULL with no point, no id or no places layer.

    With counties (validated ints, 11 to 77) the text is the bare query, not CREATE
    VIEW, with the county filter inside the polygons, attributes (before the window),
    place, parcel joins and millage sources; its rows for those counties equal the
    view's (Session V02b). Without counties it is the stored view, unfiltered.
    """
    place = "CASE WHEN p.lon IS NULL OR p.lat IS NULL OR p.parcel_id IS NULL THEN NULL "
    place += "ELSE coalesce(pp.place_geoid, '') END"
    if counties is None:
        cut = {"create": "CREATE VIEW parcels AS ", "county_and": ""}
        source = {v: v for v in _FILTERED}
        attributes = "parcel_attributes"
    else:
        keep = ", ".join(str(int(n)) for n in counties)
        cut = {"create": "", "county_and": f" AND co_no IN ({keep})"}

        def only(view: str) -> str:  # view is a fixed layer name, keep validated ints
            return f"(SELECT * FROM {view} WHERE co_no IN ({keep}))"  # noqa: S608

        source = {v: only(v) for v in _FILTERED}
        attributes = only("parcel_attributes")
    return _VIEW.read_text(encoding="utf-8").format(
        empty=" ".join(_empty(v) for v in _EMPTY if v not in views),
        place=place if "parcel_place" in views else "NULL::VARCHAR",
        zoning_code=(
            "j.zoning_code"
            if JOINS_CODE in views or "parcel_joins" not in views
            else "NULL::VARCHAR"
        ),
        transit_classes=", ".join(
            f"j.{c} AS {c}"
            if JOINS_CLASSES in views or "parcel_joins" not in views
            else f"NULL::{t} AS {c}"
            for c, t in CLASS_COLUMNS
        ),
        lot_shape=", ".join(
            f"j.lot_{s}_m * {1 / 0.3048!r} AS lot_{s}_ft"
            if JOINS_LOT in views or "parcel_joins" not in views
            else f"NULL::DOUBLE AS lot_{s}_ft"
            for s in ("width", "depth")
        )
        + (
            ", j.compat_dist_m AS compat_dist_m"
            if JOINS_COMPAT in views or "parcel_joins" not in views
            else ", NULL::DOUBLE AS compat_dist_m"
        ),
        sqft=repr(store.SQFT_PER_M2),
        fips=", ".join(f"({n}, '{code}')" for n, code in store.COUNTY_FIPS.items()),
        attributes=ATTRIBUTES.format(source=attributes),
        **cut,
        **source,
    )


def county_parcels_sql(views: set[str], counties: Sequence[int], columns: str) -> str:
    """Return the per-county read: the columns of the parcels rows of the counties.

    Same rows, column order, types and ORDER BY ALL order as selecting from the stored
    parcels view with the same co_no filter, whatever view the store holds.
    """
    query = parcels_sql(views, counties)
    keep = ", ".join(str(int(n)) for n in counties)
    # columns are PARCEL_COLUMNS constants and keep holds validated integers.
    return f"SELECT {columns} FROM ({query}) WHERE co_no IN ({keep}) ORDER BY ALL"  # noqa: S608


def _share(pairs: list[tuple[str, str]]) -> dict[str, Any]:
    """Compared, matched and share (None when nothing is compared) for class pairs."""
    matches = sum(v == p for v, p in pairs)
    share = matches / len(pairs) if pairs else None
    return {"compared": len(pairs), "matches": matches, "share": share}


def _two_family_note(pairs: list[tuple[str, str]]) -> str | None:
    """Why verified two_family parcels never match, or None when there are none."""
    n = sum(v == "two_family" for v, _ in pairs)
    if not n:
        return None
    return (
        f"{n:,} parcel{'' if n == 1 else 's'} verified two_family never match: the "
        "proxy never predicts two_family because the DOR use codes have no duplex "
        "code (2026 NAL/SDF/NAP Users Guide, Field 8; duplexes fall under 008 "
        "Multi-family - fewer than 10 units)"
    )


def proxy_accuracy(data: Path, co_no: int) -> dict[str, Any]:
    """Share of parcels with both classes where proxy equals verified, with counts.

    excluding_other repeats the share over parcels whose verified class is not other.
    """
    import pyarrow.parquet as pq  # type: ignore[import-untyped]  # loaded when used

    path = data / JOINS / f"co_no={co_no:02d}" / "part.parquet"
    if not path.is_file():
        raise ValueError(
            f"no parcel joins for county {co_no}; run b2p data build-store"
        )
    rows = pq.read_table(path, columns=["zoning_verified_class", "zoning_proxy_class"])
    pairs = [(v, p) for v, p in zip(*rows.to_pydict().values(), strict=True) if v and p]
    confusion: dict[str, dict[str, int]] = {}
    for v, p in pairs:
        confusion.setdefault(v, {})[p] = confusion.get(v, {}).get(p, 0) + 1
    kept = [(v, p) for v, p in pairs if v != "other"]
    return (
        {"co_no": co_no}
        | _share(pairs)
        | {"excluding_other": _share(kept), "two_family_note": _two_family_note(pairs)}
        | {"confusion": confusion}
    )
