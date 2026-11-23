-- The parcels view: every parcel polygon row once, with Session 02 attributes and places
-- and the Session 03 rents, limits, millage, impact fees, ceiling and parcel joins.
-- Parcel joins are keyed by parcel id, so a row without one gets a reason, not joins.
-- Session 03 made it; parcels.py fills the names in braces and adds typed empty stand-ins.
-- Session V02b: the create slot is the stored view header, and empty
-- for the per-county read; there the polygons, place, parcel joins, attributes (before
-- their QUALIFY) and millage slots keep only the counties asked for, below every window
-- and aggregate, so a read costs the counties' rows, not the store's. One template.
-- Session V07: sldl and sldu, the parcel's House and Senate district (NULL: none).
-- Session V12: rents per county from rents-acs, with the new-build premium and reasons;
-- WP2 adds zoning_code (the picked zoning-verified ZONECODE; jurisdiction prefix, D-1.40).
-- Session V13 (ARCH-9, D-1.20) removed the single family impact fee total: fees are
-- resolved per option and parcel by b2p.fees from the impact_fees view itself.
{create}WITH {empty}
base AS (SELECT p.parcel_id, p.co_no, f.county_fips, {place} AS place_geoid,
    a.dor_uc AS use_code, p.lot_area_m2, p.lot_area_m2 * {sqft} AS lot_sqft,
    a.jv AS just_value, a.lnd_val AS land_value, a.tot_lvg_area AS living_area,
    a.act_yr_blt AS year_built, a.homestead, p.lon, p.lat, a.phy_zipcd, a.tax_auth_cd,
    pd.sldl, pd.sldu
  FROM {parcel_polygons} AS p
  LEFT JOIN (VALUES {fips}) AS f(co_no, county_fips) ON f.co_no = p.co_no
  LEFT JOIN ({attributes}) AS a ON a.co_no = p.co_no AND a.parcel_id = p.parcel_id
  LEFT JOIN {parcel_place} AS pp ON pp.co_no = p.co_no AND pp.parcel_id = p.parcel_id
  LEFT JOIN {parcel_districts} AS pd
    ON pd.co_no = p.co_no AND pd.parcel_id = p.parcel_id
  -- V20-complete (D-2.1): DOR_UC 093 (subsurface rights) and 098 (centrally
  -- assessed) are not parcels to build on; excluded here, counted by universe_log.
  WHERE a.dor_uc IS NULL OR a.dor_uc NOT IN ({excluded_codes})),
limits AS (SELECT * FROM income_limits WHERE NOT hera_special
  QUALIFY row_number() OVER (PARTITION BY county_fips, category_pct
  ORDER BY income_p4) = 1)
SELECT b.*,
  r.rent_0br, r.rent_1br, r.rent_2br, r.rent_3br, r.rent_4br, r.rent_source,
  CASE WHEN r.county_fips IS NULL THEN 'no rents-acs row for this county'
    ELSE r.rent_reason END AS rent_reason,
  r.premium_new_build AS rent_premium_new_build,
  CASE WHEN r.county_fips IS NULL THEN 'no rents-acs row for this county'
    ELSE r.premium_reason END AS rent_premium_reason,
  l80.income_p4 AS income_limit_80_p4, l120.income_p4 AS income_limit_120_p4,
  l80.rent_0br AS rent_limit_80_0br, l80.rent_1br AS rent_limit_80_1br,
  l80.rent_2br AS rent_limit_80_2br, l80.rent_3br AS rent_limit_80_3br,
  l80.rent_4br AS rent_limit_80_4br, l120.rent_0br AS rent_limit_120_0br,
  l120.rent_1br AS rent_limit_120_1br, l120.rent_2br AS rent_limit_120_2br,
  l120.rent_3br AS rent_limit_120_3br, l120.rent_4br AS rent_limit_120_4br,
  coalesce(mt.total_millage, mc.total_millage) AS total_millage,
  CASE WHEN mt.total_millage IS NOT NULL THEN 'tacd'
    WHEN mc.total_millage IS NOT NULL THEN 'county' END AS millage_source,
  bb.ceiling_units_per_year, j.flood_zone, j.sfha,
  CASE WHEN j.flood_zone IS NULL THEN coalesce(j.flood_reason,
    CASE WHEN b.lon IS NULL OR b.lat IS NULL THEN 'no parcel point'
      WHEN b.parcel_id IS NULL THEN 'no parcel id, so no parcel joins'
      ELSE 'no flood-nfhl data for this county' END) END AS flood_reason,
  j.transit_dist_m, j.transit_within_1mi, j.zoning_class, j.zoning_source,
  j.zoning_confidence, CASE WHEN b.parcel_id IS NULL
    THEN 'no parcel id, so no parcel joins' ELSE j.zoning_reason END AS zoning_reason, j.in_acsc, j.acsc_name,
  {zoning_code} AS zoning_code, {transit_classes}, {lot_shape}
FROM base AS b
-- One rents-acs row per county (ACS B25031 bedroom medians, B25111 premium; V12).
LEFT JOIN (SELECT * FROM rents AS ra QUALIFY row_number() OVER (PARTITION BY
  ra.county_fips ORDER BY ra.rent_2br, ra.rent_0br, ra.rent_1br, ra.rent_3br,
  ra.rent_4br, ra.premium_new_build) = 1) AS r
  ON r.county_fips = b.county_fips
LEFT JOIN limits AS l80 ON l80.county_fips = b.county_fips AND l80.category_pct = 80
LEFT JOIN limits AS l120 ON l120.county_fips = b.county_fips AND l120.category_pct = 120
LEFT JOIN (SELECT * FROM millage WHERE kind = 'tacd'{county_and} QUALIFY row_number() OVER
  (PARTITION BY co_no, tax_auth_cd ORDER BY tax_year DESC) = 1) AS mt
  ON mt.co_no = b.co_no AND mt.tax_auth_cd = trim(b.tax_auth_cd)
LEFT JOIN (SELECT * FROM millage WHERE kind = 'county'{county_and} QUALIFY row_number() OVER
  (PARTITION BY co_no ORDER BY tax_year DESC) = 1) AS mc ON mc.co_no = b.co_no
LEFT JOIN (SELECT * FROM bebr_projections QUALIFY row_number() OVER
  (PARTITION BY county_fips ORDER BY ceiling_units_per_year) = 1) AS bb
  ON bb.county_fips = b.county_fips
LEFT JOIN {parcel_joins} AS j ON j.co_no = b.co_no AND j.parcel_id = b.parcel_id
