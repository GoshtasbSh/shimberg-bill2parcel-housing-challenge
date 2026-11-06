This folder holds the cited research notes that session V11a loads before it writes data.lock rows for transit licences, future land use, zoning, ADU and parking values. Prep task V11a-prep made it on 2026-11-05 (some fetches ran past midnight into 2026-11-06), at the team lead's request, as research only. No code was changed, no dataset was downloaded, nothing was written under `data/`, and no data.lock row was written.

# V11a-prep research notes

## Files

| File | What it holds |
|---|---|
| `gtfs-licences.csv` | Every transit agency checked for Alachua County (FIPS 12001): GTFS feed URL, HTTP status, licence text quoted verbatim, licence class under D-2.4, and whether derived use (bus headway, D-1.37) is allowed. 10 agencies. |
| `flu-source.md` | A keyless official replacement for the dead UF GeoPlan FLU_L2_2020 FeatureServer (A1-4), with licence and what V11a must lock. |
| `zoning-adu-parking.csv` | One row per jurisdiction x zoning district x field: dimensions, density, FAR, ADU status and limits, parking minimums for single-family, ADU and multifamily, and each jurisdiction's zoning map with its licence. 1,181 rows. |
| `team-notes.md` | TEAM NOTE A55 (Alachua County mobility-fee districts, source and licence) and TEAM NOTE AR9 (FL DOR residential land-use codes 000 to 009, official labels). |

CSV files start with three lines that begin with `#`. Loaders skip them. Both CSVs are RFC 4180 with every field quoted.

## Method

- Builders and checkers ran one at a time: WP-A builder Technical Consultant, checker Legal Compliance Checker; WP-B builder Research Synthesist, checker judge-land-use-planner. Each agent loaded its named persona file from `Shimberg_Competition/.claude/agents/`.
- Sources are official only: agency and city sites, the City of Gainesville open data portal, UF GeoPlan and FGDL, Municode (library.municode.com, the publisher of record for most codes here), municipalcodeonline.com and CivicPlus where the town publishes its code there, the Alachua County growth management site, and FDOR Property Tax Oversight.
- No token, login, archive copy or mirror was used. Unofficial copies (FSU, HDR and others for FLU) are listed as not used.
- Municode answers plain scripts with a Cloudflare challenge (HTTP 403). Its pages were read in the team lead's normal Chrome session, with no user-agent change. FDOR rule page flrules 12D-8.008 answered 403; the FDOR user guide PDF was used instead.
- Licence classes follow D-2.4: non-commercial and no-derivatives are matched first (REFUSED), share-alike next, then permissive, attribution or public-record. No licence text found = unknown, lock-only.
- WP-B checker re-opened a seeded random 20% of cited rows (207 of 1,037, `random.seed(20261105)`) and every NOT FOUND row (144). All 207 sampled values matched the cited section.

## Access dates

Every row says 2026-11-05. The WP-B builder's fetches ran past midnight, so some were made early on 2026-11-06, and the lead's re-reads of corrected rows were made on 2026-11-06 (stated in those rows' notes). V11a records the date of its own fetch in each lock row.

## Headline findings

- **GTFS:** no feed serving Alachua has a licence that allows derived use. RTS (Gainesville) is `unknown` (lock-only): the city portal tags a 2022 listing "Public Domain", but the go-rts.com Terms of Use say "Commercial use of this information is prohibited without the written permission of RTS". Intercity feeds (Amtrak, Flix/Greyhound, Megabus, Groome) have no licence text and are `unknown`. Under D-1.37 Alachua runs on "major stops: rail only, bus headway not licensed" until RTS gives a written licence.
- **FLU:** keyless official source found: UF GeoPlan MapServer `https://cancer.at.geoplan.ufl.edu/arcgis/rest/services/est/Future_Land_Use/MapServer/0` (322,596 features, Alachua 4,370; FGDL April 2022 release). Class `attribution` (FGDL cite request), pending team-lead confirmation. The service is labelled "ETDM service group tests", so it may change.
- **ADU today:** Gainesville `allowed` (850 sq ft cap); Alachua County, City of Alachua, High Springs, Newberry, Archer and Waldo `allowed with limits`; Hawthorne, Micanopy and La Crosse `unknown`. Some districts in each jurisdiction are `not allowed` or `unknown`, row by row.
- **Parking:** Gainesville U1 to U4 and U8 to U9 have no residential vehicle minimum (Sec. 30-7.5 sets maximums only), but U5 to U7 keep 1 per 3 bedrooms (Sec. 30-4.15 A). Elsewhere single-family is 2 per unit; multifamily ranges from 1.5 per bedroom to 2 per unit plus 1 per 3 units.
- **Zoning maps:** all ten jurisdictions' zoning layers are county-hosted ArcGIS layers with empty licence fields: `unknown`, lock-only. No licensed zoning map was found.

## NOT FOUND

- GTFS licence text for Amtrak, Flix/Greyhound, Megabus and Groome; any feed for MV Transportation (Alachua CTC), RedCoach or RideSolutions; whether intercity feeds have Alachua stops (not downloaded).
- Statewide FLU from FGIO, FDOT or FloridaCommerce; City of Gainesville FLU; an Alachua County data licence page.
- Zoning: 144 field rows (see the CSV `status` column), most in High Springs (51, the form-based table 7.02.02 is an image), Hawthorne (30) and Newberry (25). 18 of them carry a CANDIDATE value from the WP-B checker in their notes, not yet second-checked; V11a cites them before use.
- La Crosse has no zoning code online; Waldo has no zoning districts (FLU districts only); Micanopy's 2013 LDC PDF has no parking ratios.
- Mobility fee: rates (Appendix P) as text and a district GIS layer.
- Comprehensive plans for High Springs, Newberry, Archer, Hawthorne and Micanopy were not read, so density NOT FOUND rows there are checked against the zoning code only.
