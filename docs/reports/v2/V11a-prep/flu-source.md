This note looks for an official keyless source of Florida generalized future land use (FLU_L2) to replace the UF GeoPlan FLU_L2_2020 FeatureServer, which now asks for a token (Amendment A1-4). Session V11a-prep (2026-11-05) made it, as research only. Nothing was downloaded, and no lock rows were written.

# Future land use source for proxy zoning (A1-4)

All checks below were made on 2026-11-05 with plain HTTP requests (no token, no login, no account). Feature counts come from `returnCountOnly` queries; no features were downloaded.

## Verdict

- **Statewide FLU_L2, keyless and official: FOUND.** UF GeoPlan Center (the original publisher) still serves the same Level 2 2020 layer keyless on its own server, and FGDL serves the statewide zip keyless.
- **Use for Alachua now:** candidate 2, the UF GeoPlan MapServer query, filtered to `COUNTY='ALACHUA'` (4,370 features). It has the same fields as the old FeatureServer, so `layers/zoning-proxy/fetch.py` needs only a new URL. That is V11a's change to make, not this session's.
- **Statewide use:** candidate 3, the FGDL zip, is 290,522,030 bytes (277 MB) and statewide. It needs the team lead's written approval (statewide data and a single download over 100 MB). Until then, query county by county through candidate 2.
- **Local fallback (Alachua only):** Alachua County's FluCountyWidePublic. It is keyless, newer, and covers all 10 jurisdictions, but no licence is stated, so it is lock-only.

## Candidates

### 1. Original endpoint, UF GeoPlan FLU_L2_2020 FeatureServer: NOT USABLE
- URL: `https://services.arcgis.com/LBbVDC0hKPAnLRpO/arcgis/rest/services/FLU_L2_2020/FeatureServer/0?f=json` (taken from `layers/zoning-proxy/manifest.yaml`).
- What I saw: HTTP 200 with body `{"error":{"code":499,"message":"Token Required","messageCode":"GWM_0003","details":["Token Required"]}}`. The service root gives the same result. ArcGIS item `a53ce1ffb46a4c919e2dd8e3753371c7` now returns `403 "You do not have permissions to access this resource or perform this operation."`
- The 499 is confirmed. No token was supplied.

### 2. UF GeoPlan Center, "GeoPlan Level 2 Future Land Use in Florida – 2020" MapServer: USE (Alachua, keyless)
- URL: `https://cancer.at.geoplan.ufl.edu/arcgis/rest/services/est/Future_Land_Use/MapServer/0`
- Owner: ArcGIS item `accf61ffb20e4222b975b1ef0bfcdcaf`, owner `UF.GeoPlan`, org `LBbVDC0hKPAnLRpO` (portal name "University of Florida"). The item was modified 2026-10-21. The host is a geoplan.ufl.edu server. I found it through an arcgis.com catalog search and confirmed it on the UF host.
- What I saw: HTTP 200 with no token. Layer name "Future Land Use 2020 (Level 2)". Capabilities "Map,Query,Data", maxRecordCount 2000.
- Fields used by `fetch.py` (the layer also has DESCRIPT, FGDLAQDATE, AUTOID and SHAPE fields): OBJECTID, FLU_ID, JURISDICT, COUNTY, FLU_L1, FLU_L1_DESC, FLU_L2, FLU_L2_DESC, FLUHORIZON, RES, DATASOURCE, FSOURCE, UPDATEDAY, GCID, ACRES. This includes every field in `fetch.py` FIELDS.
- Counts: 322,596 features in total. That equals `<ptvctcnt>322596` in the FGDL metadata `flu_l2_2020_apr22.xml`, so this is the April 2022 release. `COUNTY='ALACHUA'` returns 4,370 features, and their latest UPDATEDAY is 2019-10-27.
- Vintage: "Florida Level 2 Future Land Use 2020 - April 2022", pubdate 20220427, caldate 20200730 (FGDL metadata).
- Layer description, verbatim: "This dataset contains generalized future land use information for the State of Florida. Future land use designates intended future land use types as defined by local government. Data used to create this statewide layer were obtained from various local government data sources in Florida. ... For source dates and inputs see metadata."
- Licence: the item `licenseInfo` is `''` (empty), and the layer copyrightText is `''`. The dataset terms are therefore the FGDL metadata of this release, https://fgdl.org/zips/metadata/xml/flu_l2_2020_apr22.xml (section idinfo / distinfo), quoted verbatim:
  - Access constraints: "None"
  - Use constraints: "None. Please check sources, scale, accuracy, currentness and other available information. Please confirm that you are using the most recent copy of both data and metadata."
  - Distribution liability (extract): "Furthermore, the GIS data available in the FGDL are provided 'as is'. ... The University of Florida GeoPlan Center shall not be liable for any damages suffered as a result of using, modifying, contributing or distributing the materials."
- Licence class: **attribution** (pending team-lead confirmation). No NC, ND or share-alike text is present, and the use constraint is "None", but "None" is not a licence grant. FGDL asks for attribution at https://fgdl.org/info/cite-fgdl/ (HTTP 200, 2026-11-05), verbatim: "We don’t have a preference for the style manual that you use and have one simple ask, which is to include “FGDL” and/or “Florida Geographic Data Library” somewhere in your research." Attribution text for exports: "Florida Geographic Data Library (FGDL), UF GeoPlan Center, www.fgdl.org". No redistribution ban was found; https://fgdl.org/terms and https://fgdl.org/disclaimer return HTTP 404. UF is a state university, so a Ch. 119 public-record basis may also apply (counsel note). Class changed from permissive by the session lead after the WP-A check.
- Risks:
  - The service description is "ETDM service group tests" (documentInfo Title "Untitled.aprx"), so the service may be a working service for the Efficient Transportation Decision Making tool rather than a published product. It could be moved or token-gated like the FeatureServer was.
  - The data is 2020 vintage (Alachua updates up to 2019-10-27).
- Verdict: **USE** for Alachua through a `COUNTY='ALACHUA'` query. Lock it with the FGDL metadata as its licence source.
- Not used: `https://leo.at.geoplan.ufl.edu/arcgis/rest/services/geoplan/flu_l2_2020_jdx/MapServer/0` (item `flu_l2_2020_jdx_test3`, owner UF.GeoPlan). It is a test service, and only 96 features match `COUNTY='ALACHUA'`.

### 3. FGDL (UF GeoPlan Center) statewide zip: USE only with team-lead approval
- Catalog: https://fgdl.org/ (HTTP 200). The directory https://fgdl.org/zips/geospatial_data/ says, verbatim: "archive/ contains all current and previous versions of FGDL zips. current/ contains only the most recent zip version of an FGDL dataset."
- Zip: `https://fgdl.org/zips/geospatial_data/current/flu_l2_2020_apr22.zip`. HEAD returned 200 with no login, content-length 290522030, last-modified Fri, 06 May 2022 18:34:36 GMT. The same file is under `archive/`. There is no newer FLU_L2 release: the metadata index lists `flu_l2_2020.xml` and `flu_l2_2020_apr22.xml` only.
- Metadata: https://fgdl.org/zips/metadata/xml/flu_l2_2020_apr22.xml (HTTP 200). Licence quotes and class are the same as candidate 2: **attribution**, pending team-lead confirmation.
- Verdict: **USE**, but statewide and 277 MB, so it needs the team lead's written approval (project rule: no statewide download and no single download over 100 MB without approval). It was not downloaded.

### 4. Florida Geographic Information Office (FGIO), geodata.floridagio.gov: NOT FOUND
- The hub is up (HTTP 200). The hub search `/api/search/v1/collections/all/items?q=future%20land%20use` returned 0 items, and `q=FLU` returned 0. `q=land use` returned only SFWMD land use / land cover, which is not future land use.
- Verdict: NOT USABLE (no statewide FLU layer).

### 5. FDOT and FloridaCommerce (former DEO): NOT FOUND
- An arcgis.com catalog search for land use items by FDOT, FloridaCommerce or the Department of Economic Opportunity found no statewide FLU layer. The only FDOT-staff hit is `TOL_FLU`, a local project layer.
- I did not search floridajobs.org itself. FDOT's role is as FGDL's funder ("compiled by the University of Florida GeoPlan Center with support from the Florida Department of Transportation", FGDL metadata distliab).
- Verdict: NOT USABLE (no separate official statewide source).

### 6. Alachua County GIS, FluCountyWidePublic: local fallback, lock-only
- URL: `https://services1.arcgis.com/MiBZ4u97DWldovjI/arcgis/rest/services/FluCountyWidePublic/FeatureServer/0`. Item `3f484919a1cf4d1aafa898d4f15e1c90`, owner `AlachuaCountyGIS`, org `MiBZ4u97DWldovjI` (portal name "Alachua County Board of County Commissioners", urlKey `acgm`). The county GIS page https://growth-management.alachuacounty.us/gis/ links the county hub https://alachuacountygiscenterpoint-acgm.hub.arcgis.com/.
- What I saw: HTTP 200 with no token. 5,973 features. Fields: OBJECTID, JURIS, FLUCODE, APP_NO, ORD_NO, FluPolicy, FLUDEFIN, FLULINK. The last edit was 2026-08-26 (editingInfo.lastEditDate 1787766649312).
- Scope: Alachua County only. The JURIS domain "Alachua County Jurisdictions" covers 0 Alachua County (1,376 features), 100 Alachua (531), 200 Archer (76), 300 Gainesville (3,019), 400 Hawthorne (180), 500 High Springs (241), 600 Lacrosse (59), 700 Micanopy (13), 800 Newberry (355) and 900 Waldo (114). Another 9 features have no JURIS value.
- FLUCODE is each jurisdiction's own local category. It is not FLU_L2, so `lookup.yaml` would need a new crosswalk.
- Licence: the item `licenseInfo` is null and `accessInformation` is null. The FluCountyWide item `licenseInfo` is `''`, and the portal `licenseInfo` is null. The county web footer says: "Under Florida law (Statute 119.011), all information, including e-mail, written letters, documents and phone messages, sent to the Alachua County Board of County Commissioners is subject to Public Records law." That statement covers correspondence, not GIS data. The county "Legal Disclaimer" page was NOT FOUND (the guessed URLs returned 404).
- Licence class: **unknown (lock-only)**. A public-record basis would need counsel.
- Verdict: NOT USABLE as the primary source. Keep it as an Alachua-only check of candidate 2 (newer, local categories), lock-only.
- Related items, same org, keyless, no licence read: FluCounty (unincorporated only, 1,376 features), FluCountyWide (same 5,973 features), and the per-city layers FluAlachua, FluArcher, FluHawthorne, FluHighSprings, FluLacrosse, FluMicanopy and FluWaldo.

### 7. City of Gainesville open data: NOT FOUND
- The Socrata catalog for data.cityofgainesville.org (q="future land use") lists only "Existing Land Use" items, with no FLU. The City's ArcGIS org (`Zzhtlau4ccHkQgTu`, "City of Gainesville, FL") has no public FLU layer in the catalog search.
- `City_of_Gainesville_Future_Land_Use` on services.arcgis.com/LBbVDC0hKPAnLRpO belongs to a UF user account (`lawrencea_ufl`), not the City, so it is not an official city source.
- Verdict: NOT USABLE. Gainesville FLU is inside candidates 2 and 6.

### Not used (unofficial copies)
These copies are public but not official, so they are not used: FSU (`FLU_L2_2022_WFL1`, `Future_Land_Use__gdb`, `FLUM_LVL2_v2`), HDR (`flu_l2_2020_apr22`), `dmiller_mp` (`flu_l2_2020_apr22`, `FLU`), and Defenders of Wildlife (`Generalized_Future_Land_Use`).

## What V11a must do (later, not now)
1. In `layers/zoning-proxy/manifest.yaml` and `fetch.py`, change `source_url` to `https://cancer.at.geoplan.ufl.edu/arcgis/rest/services/est/Future_Land_Use/MapServer/0` with the `COUNTY='ALACHUA'` filter. Benchmark before and after, because a MapServer query may page differently from the FeatureServer.
2. Write a data.lock row for FLU_L2 (Alachua) with these values:
   - URL as above.
   - Layer "Future Land Use 2020 (Level 2)", vintage April 2022 (pubdate 20220427).
   - Feature count 4,370, distinct FLU_ID, and sha256 of the fetched rows.
   - Licence text quoted at fetch time from item `accf61ffb20e4222b975b1ef0bfcdcaf` (currently empty) plus FGDL `flu_l2_2020_apr22.xml` accconst, useconst and distliab.
   - Licence class attribution (FGDL cite request quoted above), pending team-lead confirmation.
3. Record a check that the statewide total is still 322,596, so a silent change of release is caught.
4. Ask the team lead for written approval before any statewide fetch: either the FGDL zip (277 MB) or a 67-county query loop.
5. Optionally, write a lock-only row (class unknown) for Alachua County `FluCountyWidePublic` (5,973 features, edit date 2026-08-26) as a local cross-check. Do not use it for model values until its licence is found.
6. Rewrite the A1-4 BLOCKED line in the STATUS notes (the team lead sets Decisions) to "keyless official source found: UF GeoPlan MapServer".
