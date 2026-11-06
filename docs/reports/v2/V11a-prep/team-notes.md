# V11a-prep team notes: A55 and AR9

This file holds two research-only TEAM NOTEs written by session V11a-prep (WP-B) on 2026-11-05. A55 covers the source and licence of the Alachua County mobility fee and its districts. AR9 covers the official Florida Department of Revenue (DOR) residential land use codes.

Access date for every source below is 2026-11-05 (the session ran past midnight, so a few fetches were logged early on 2026-11-06). No data was written under `data/`; the PDFs read were small files kept in the session scratchpad only.

## TEAM NOTE A55: Alachua County mobility fee, districts and licence

Status: ordinance and district definitions cited; fee rates and district GIS layer NOT FOUND.

1. Adopting ordinance and code section (cited).
   - Alachua County Code of Ordinances, Part III ULDC, Title 36, Chapter 365 "Mobility Fee", Secs. 365.01 to 365.19, adopted by Ord. No. 2023-18, Sec. 2 (Exh. A), 11-14-23. Municode Supplement 64 Update 1 (Municode job 491378).
   - URL: https://library.municode.com/fl/alachua_county/codes/code_of_ordinances?nodeId=PTIIIUNLADECO_TIT36IN_CH365MOFE (read through the official Municode content API in a normal browser session).
   - Sec. 365.02(c): the chapter "shall apply in the unincorporated area of Alachua County". Cities are covered only through an interlocal agreement plus an ordinance amendment.
   - Sec. 365.06(a): applies to building permits "on or after March 1, 2024".
   - Sec. 365.07(b): residential floor area per unit is "capped at 4,500 square feet" and floor-area fees are charged per square foot.
   - Sec. 365.05: "Residential means residential development in areas within the urban cluster area designated on the comprehensive plan future land use map"; "Rural residential" means the rural/agricultural FLU area (one unit per five acres).
   - Sec. 365.01(12) and (13): assessment areas for eastern and western Alachua County, and separate TND and TOD assessment areas with lower fees.

2. Districts (cited).
   - Assessment areas (where fees are charged): the technical report says "The Mobility Fees features two (2) Assessment Areas" (East and West), split along SR 121 and I-75 south of SR 121, plus TND and TOD areas. Map A, "Mobility Fee Assessment Area", report page 25.
   - Benefit districts (where fees are spent), Sec. 365.09: "There are hereby established three mobility fee benefit districts as shown on the map included in the Technical Report". Northwest = north of SR 26 and west of SR 121; Southwest = south of SR 26, west of SR 121 and west of I-75 south of SR 121; East = east of SR 121 and east of I-75 south of SR 121. Map B, "Mobility Fee Benefit Districts", report page 55.
   - Urban cluster: Sec. 365.05 uses the Comprehensive Plan FLU urban cluster to decide between the residential rate and the rural residential rate.

3. Fee schedule (NOT FOUND as text).
   - Sec. 365.07(a): "the amount of the mobility fee may be determined by the mobility fee schedule in the technical report."
   - Technical report: "Alachua County 2045 Mobility Plan and Mobility Fee Technical Report", August 2023, NUE Urban Concepts, LLC (80-page PDF, PDF dates 27 Oct 2023, server Last-Modified 3 Apr 2024). URL: https://growth-management.alachuacounty.us/formsdocs/CapacityFees/CF_MobilityFeeTechnicalReport.pdf
   - The schedule is Appendix P, which is not in the 80-page PDF as text, so no rate was recorded. The ordinance PDF (https://growth-management.alachuacounty.us/formsdocs/CapacityFees/CF_MobilityFeeOrdinance.pdf, 24 pages) also has no rate table as text.
   - Blocked: the same files on https://epermit.alachuacounty.us/formsdocs/CapacityFees/ refused the connection (ECONNREFUSED). The growth-management host served them.
   - Next step: get the adopted Appendix P schedule (per square foot rates for East, West, TND, TOD and rural residential) from Growth Management, or a schedule page on alachuacounty.us.

4. District map or GIS layer and licence (NOT FOUND).
   - No mobility fee assessment area or benefit district layer was found on the county ArcGIS Server (https://maps.alachuacounty.us/server/rest/services?f=json, folders Hosted, Operational, Utilities). Checked names containing MOB, BENEFIT, ASSESS, CLUSTER, MMTM and FEE. "Hosted/Assessments_for_New_Developments" holds project assessments, not mobility districts.
   - The only official maps are Map A and Map B inside the technical report PDF. No licence text appears in the report or the REST metadata. Licence class: unknown lock-only.
   - The district edges are given in words in Sec. 365.09 (SR 26, SR 121, I-75), so the engine could build them from road centrelines once the team lead approves that method.

## TEAM NOTE AR9: Florida DOR residential land use codes

Status: cited from the official FDOR document; Rule 12D-8.008 F.A.C. page blocked.

Source: Florida Department of Revenue, Property Tax Oversight, "2026 User's Guide: Department Property Tax Data Files" (NAL, SDF, NAP), 47 pages, PDF modified 24 Jul 2026. URL: https://floridarevenue.com/property/dataportal/Documents/PTO%20Data%20Portal/User%20Guides/2026%20Users%20guide%20and%20quick%20reference/2026_NAL_SDF_NAP_Users_Guide.pdf . The table is under "Field 8 - Column H - DOR_UC", PDF page 8. The guide says the field "should appear as a three-digit number ranging from 000 through 099" and the appraiser "assigns the use code based on Department guidelines".

Labels copied exactly from that table:

| Code | Official label (verbatim) | Heading in the guide |
|---|---|---|
| 000 | Vacant Residential – with/without extra features | Residential |
| 001 | Single Family | Residential |
| 002 | Mobile Homes | Residential |
| 003 | Multi-family - 10 units or more | Commercial |
| 004 | Condominiums | Residential |
| 005 | Cooperatives | Residential |
| 006 | Retirement Homes not eligible for exemption | Residential |
| 007 | Miscellaneous Residential (migrant camps, boarding homes, etc.) | Residential |
| 008 | Multi-family - fewer than 10 units | Residential |
| 009 | Residential Common Elements/Areas | Residential |

Points the team should know:
- Code 003 (Multi-family, 10 units or more) is listed under the Commercial heading, not Residential. The guide's strata table also puts 003 in the commercial stratum ("003, 011 - 039, and 041 - 049") and puts 006 and 008 in stratum 02 ("Retirement homes and residential property that consists of two to nine primary living units").
- The en dash in the 000 label is copied from the source.
- The labels in the task brief are short forms. The official labels differ, for example 006 is "Retirement Homes not eligible for exemption" and 008 is "Multi-family - fewer than 10 units".
- Rule 12D-8.008 F.A.C. on flrules.org (https://www.flrules.org/gateway/ruleNo.asp?id=12D-8.008) returned HTTP 403 to a plain request and was not opened, so the rule text was not checked against the guide. Copies on county appraiser sites and law.cornell.edu were not used.
- Licence: the guide shows no licence. Class: public-record (a Florida agency document), with no explicit terms found.
