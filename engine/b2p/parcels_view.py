"""This module builds the parcels view SQL from parcels_view.sql next to it.

parcels_sql adds rents, limits, millage, impact fees and the demand ceiling by county
to the polygons, and the spatial joins parcels.py writes. Session 03 made it from
store.py's view and moved it out of parcels.py to keep that file short.
"""

from pathlib import Path

from b2p import store

# One attribute row per parcel, so a duplicate NAL id cannot add parcels to the view;
# the order makes the pick the same on every build.
ATTRIBUTES = (
    "SELECT co_no, parcel_id, dor_uc, jv, lnd_val, tot_lvg_area, act_yr_blt, "
    "homestead, phy_zipcd, tax_auth_cd FROM {source} QUALIFY row_number() OVER "
    "(PARTITION BY co_no, parcel_id ORDER BY asmnt_yr DESC, dor_uc, jv, lnd_val, "
    "tot_lvg_area, act_yr_blt, homestead, phy_zipcd, tax_auth_cd) = 1"
)
# Typed empty stand-ins for absent views, so every column exists with NULLs.
_EMPTY = {
    "parcel_attributes": "co_no SMALLINT, asmnt_yr BIGINT, jv BIGINT, lnd_val BIGINT, "
    "tot_lvg_area BIGINT, act_yr_blt BIGINT, homestead BOOLEAN, parcel_id, dor_uc, "
    "phy_zipcd, tax_auth_cd",
    "parcel_place": "co_no SMALLINT, parcel_id, place_geoid",
    "rents": "kind, county_fips, zip, hud_area_code, fmr_0 INTEGER, fmr_1 INTEGER, "
    "fmr_2 INTEGER, fmr_3 INTEGER, fmr_4 INTEGER",
    "income_limits": "county_fips, category_pct SMALLINT, hera_special BOOLEAN, "
    "income_p4 INTEGER, rent_0br INTEGER, rent_1br INTEGER, rent_2br INTEGER, "
    "rent_3br INTEGER, rent_4br INTEGER",
    "millage": "kind, co_no SMALLINT, tax_year SMALLINT, tax_auth_cd, "
    "total_millage DOUBLE",
    "impact_fees": "county_fips, place_geoid, applies_in, category, jurisdiction, "
    "housing_type, status, basis, amount DOUBLE",
    "bebr_projections": "county_fips, ceiling_units_per_year DOUBLE",
    "parcel_joins": "co_no SMALLINT, parcel_id, flood_zone, sfha BOOLEAN, "
    "flood_reason, transit_dist_m DOUBLE, transit_within_1mi BOOLEAN, zoning_class, "
    "zoning_source, zoning_confidence DOUBLE, zoning_reason, in_acsc BOOLEAN, "
    "acsc_name",
}
_VIEW = Path(__file__).with_name("parcels_view.sql")


def _empty(view: str) -> str:
    """Return a CTE named view with the typed columns of _EMPTY and no rows."""
    cols = [c.split() for c in _EMPTY[view].split(", ")]
    typed = (f"NULL::{c[1] if len(c) > 1 else 'VARCHAR'} AS {c[0]}" for c in cols)
    return f"{view} AS (SELECT {', '.join(typed)} WHERE false),"


def parcels_sql(views: set[str]) -> str:
    """Return CREATE VIEW parcels over the polygons, one row per polygon row.

    An absent layer view is replaced by a typed empty stand-in, so its columns are NULL
    and the row count never depends on which layers are present. A place code is empty
    for a point outside every place and NULL with no point, no id or no places layer.
    """
    place = "CASE WHEN p.lon IS NULL OR p.lat IS NULL OR p.parcel_id IS NULL THEN NULL "
    place += "ELSE coalesce(pp.place_geoid, '') END"
    return _VIEW.read_text(encoding="utf-8").format(
        empty=" ".join(_empty(v) for v in _EMPTY if v not in views),
        place=place if "parcel_place" in views else "NULL::VARCHAR",
        sqft=repr(store.SQFT_PER_M2),
        fips=", ".join(f"({n}, '{code}')" for n, code in store.COUNTY_FIPS.items()),
        attributes=ATTRIBUTES.format(source="parcel_attributes"),
    )
