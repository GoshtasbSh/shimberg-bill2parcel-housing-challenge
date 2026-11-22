# Florida Live Local session laws, dated

This file explains in plain English which version of the Live Local rules (s. 166.04151(7) for cities, s. 125.01055(7) for counties, Florida Statutes) was in force in each year from 2020 to 2026. Session V15 (DT-6, WP2) made it together with the machine-readable `rules/livelocal-session-laws.yaml`, which holds the same facts with one citation id per provision; `engine/tests/test_livelocal_session_laws.py` checks both.

All sources were opened on 2026-11-09 (America/New_York) on official hosts only: laws.flrules.org (Laws of Florida chapter PDFs, printed page numbers) and flsenate.gov (bill pages, enrolled PDFs, statute editions by year). Page numbers are the printed chapter pages. Where a chapter PDF prints struck and added words side by side, the clean wording was read in the next Florida Statutes edition on flsenate.gov and the YAML names that edition in `quote_source`. Citation ids in brackets point to `provisions` entries in the YAML.

The county section uses the same paragraph letters as the city section. One difference matters before 2025: the 20 percent commercial or industrial land rule ((7)(f) in 2023, (7)(g) from 2024) is a city rule; the county text applies a mixed-use-only rule inside a multicounty independent special district instead.

## Laws at a glance

| id | bill | chapter | approved | effective (section, page) | chapter PDF | enrolled bill |
|---|---|---|---|---|---|---|
| baseline-2022 | CS/HB 1339 (2020); CS/CS/SB 962 (2022) | 2022-176 (with 2020-27, 2019-165) | 2022-06-08 | 2022-06-08 (ch. 2022-176 s. 3, p. 2); ch. 2020-27 from 2020-07-01 (s. 36, p. 40) | https://laws.flrules.org/2022/176 , https://laws.flrules.org/2020/27 | not used (R1 baseline reuse) |
| sb102-2023 | CS/SB 102 (2023), Live Local Act | 2023-17 | 2023-03-29 | 2023-07-01 (s. 49, p. 55) | https://laws.flrules.org/2023/17 | https://www.flsenate.gov/Session/Bill/2023/102/BillText/er/PDF |
| sb328-2024 | CS/CS/SB 328 (2024) | 2024-188 | 2024-05-16 | 2024-05-16, upon becoming law (s. 12, p. 16) | https://laws.flrules.org/2024/188 | https://www.flsenate.gov/Session/Bill/2024/328/BillText/er/PDF |
| sb1730-2025 | CS/CS/SB 1730 (2025) | 2025-172 | 2025-06-23 | 2025-07-01 (s. 5, p. 15) | https://laws.flrules.org/2025/172 | https://www.flsenate.gov/Session/Bill/2025/1730/BillText/er/PDF |
| ch2026-179 | CS/CS/HB 1389 (2026) | 2026-179 | 2026-06-26 | 2026-07-01 (s. 13, p. 11) | https://laws.flrules.org/2026/179 | https://www.flsenate.gov/Session/Bill/2026/1389/BillText/er/PDF |

Two other 2026 chapters touch subsection (7) and are filed under ch2026-179 in the YAML: ch. 2026-163 (SB 962, 2026; approved 2026-06-25, effective on becoming law, s. 3, p. 3) excludes farms from the use definitions in (7)(n) [ch2026-163.definitions], and ch. 2026-14 (SB 104, 2026, reviser's bill; s. 15, pp. 13-14; flsenate bill page gives effective 2026-05-12) makes an editorial fix in (7)(e)3. with no change in substance [ch2026-14.editorial].

## Pages per law (city section; county section in brackets)

- ch. 2019-165: s. 9, p. 11 [s. 1, p. 3]. ch. 2020-27: s. 6, pp. 7-8 [s. 1, pp. 4-5]. ch. 2022-176: s. 2, p. 1 [s. 1, p. 1].
- ch. 2023-17: s. 5, pp. 8-9 [s. 3, pp. 6-7].
- ch. 2024-188: s. 2, pp. 5-8 [s. 1, pp. 2-5]; pending-application rule s. 3, pp. 8-9.
- ch. 2025-172: s. 2, pp. 8-13 [s. 1, pp. 2-7]; pending-application rule s. 3, p. 14.
- ch. 2026-179: s. 2, pp. 4-8 [s. 1, pp. 1-4]; retroactivity s. 3, p. 8; pending-application rule s. 4, p. 8; airport rule s. 7, p. 10.

## Dated summary

### Before July 1, 2020
Both sections ended at subsection (3) (inclusionary housing ordinances, their incentives, and the area of critical state concern exception; linkage fees came with ch. 2020-27). There was no state rule letting housing go on commercial or industrial land. [baseline-2022.pre_july_2020]

### July 1, 2020 to June 7, 2022 (all of 2021)
Ch. 2020-27 added subsection (6): a city or county may approve affordable housing on any parcel zoned residential, commercial or industrial. It was discretionary, with no unit share, density, height or parking rule. [baseline-2022.approval_2020]

### June 8, 2022 to June 30, 2023
Ch. 2022-176 kept the discretionary approval and added that, on commercial or industrial parcels, a project needs at least 10 percent affordable units and the developer gives up SAIL funding (s. 420.5087). Subsection (7) did not exist. [baseline-2022.approval_2022, baseline-2022.no_subsection_7]

### July 1, 2023 to May 15, 2024: SB 102 (ch. 2023-17)
- Use: cities and counties must allow multifamily and mixed-use residential, by right, on land zoned commercial, industrial or mixed use. [sb102-2023.allowable_uses]
- Set-aside: at least 40 percent of units affordable (s. 420.0004) for at least 30 years. The enacted term is 30 years, not 15 as the codex R1 task list said. [sb102-2023.affordability_share, sb102-2023.affordability_term_years]
- Mixed use: at least 65 percent of floor area residential. [sb102-2023.residential_sqft_share]
- Density: not below the highest density allowed anywhere in the jurisdiction. [sb102-2023.max_density]
- Height: not below the highest currently allowed height within 1 mile, or 3 stories, whichever is higher. [sb102-2023.height_max]
- Parking: the city or county must only consider a cut within one-half mile of an accessible major transit stop; no set share. [sb102-2023.parking_cut_transit_stop]
- Not present: TOD parking elimination, military buffer, historic clause, FAR rule, airport exclusion. [sb102-2023.absent_clauses]
- Excluded: industrial working waterfront. Sunset: October 1, 2033. [sb102-2023.exempt_waterfront_industrial, sb102-2023.sunset_date]
- Subsection (6) was narrowed to commercial or industrial parcels at 10 percent affordable, and the SAIL condition was dropped. [sb102-2023.subsection_6]

### May 16, 2024 to June 30, 2025: SB 328 (ch. 2024-188)
- Set-aside unchanged (40 percent rental units, 30 years). [sb328-2024.affordability_share, sb328-2024.affordability_term_years]
- Density and height: "highest currently allowed" now leaves out Live Local buildings and buildings that got a bonus or variance. [sb328-2024.max_density, sb328-2024.height_max]
- New FAR floor: 150 percent of the highest currently allowed FAR. [sb328-2024.floor_area_ratio]
- New single-family rule: next to a single-family area of at least 25 homes on two or more sides, height may be held to 150 percent of the tallest adjacent building, the property's own limit, or 3 stories, whichever is higher. [sb328-2024.adjacent_single_family_development]
- New military rule: within one-quarter mile of a military installation in s. 163.3175(2), no administrative approval (the use is not excluded; it needs a hearing). [sb328-2024.exempt_military_installation_buffer]
- Parking: consider a cut within one-quarter mile of a transit stop; must cut at least 20 percent within one-half mile of a major transportation hub with parking available within 600 feet. Whether both hub conditions are needed is an `estimate` (see below). [sb328-2024.parking_cut_transit_stop, sb328-2024.parking_hub_conditions]
- TOD: parking eliminated for mixed-use residential projects in a transit-oriented development or area the city or county recognizes. [sb328-2024.parking_elimination_tod, sb328-2024.tod_mixed_use]
- New exclusion: airport-impacted areas (s. 333.03). No historic clause yet. [sb328-2024.exempt_airport_zone, sb328-2024.absent_historic]

### July 1, 2025 to June 30, 2026: SB 1730 (ch. 2025-172)
- Use adds the commercial, industrial or mixed-use portions of flexibly zoned areas such as PUDs; terms commercial, industrial and mixed use are defined. [sb1730-2025.allowable_uses, sb1730-2025.definitions]
- Set-aside unchanged (40 percent, 30 years); a local rule may not require more than 10 percent nonresidential floor area. [sb1730-2025.affordability_share, sb1730-2025.affordability_term_years, sb1730-2025.nonresidential_sqft_share]
- Density, FAR and height floors use the current or July 1, 2023 limit, whichever is less restrictive; FAR now counts lot coverage. [sb1730-2025.max_density, sb1730-2025.floor_area_ratio, sb1730-2025.height_max]
- Single-family height limit capped at 10 stories. [sb1730-2025.adjacent_single_family_development]
- Historic: not an exclusion. On a parcel with a National Register structure (individually listed, or contributing in a district listed before January 1, 2000) height may be held to the highest allowed within three-fourths of a mile or 3 stories, and design rules may apply. [sb1730-2025.exempt_historic]
- Parking: on request, a 15 percent cut if any one of: within one-quarter mile of a transit stop, within one-half mile of a major hub, or parking within 600 feet. TOD elimination kept. [sb1730-2025.parking_cut_transit_stop, sb1730-2025.parking_elimination_tod]
- Exclusions add the Wekiva Study Area and the Everglades Protection Area. Moratoria limited; annual reports from November 1, 2026. [sb1730-2025.exemptions, sb1730-2025.moratorium_and_reports]

### From July 1, 2026: ch. 2026-179 (HB 1389)
- Use adds land owned by a county, city or school district (inside its own boundaries, owner a party to the application) and religious-institution land over 3 acres with a house of worship for at least 10 years, regardless of zoning. [ch2026-179.allowable_uses]
- Assemblage: parcels under common control separated by no more than 15 feet (public pedestrian access only) may not be excluded; this rule expires July 1, 2030. [ch2026-179.parcel_separation_max]
- Height may not be cut through setbacks or stepbacks. [ch2026-179.height_max]
- From June 25, 2026 (ch. 2026-163, SB 962, in force on becoming law), farms, farm operations and associated uses are not commercial, industrial or mixed use; ch. 2026-179 repeats the commercial and industrial part from July 1, 2026. [ch2026-163.definitions, ch2026-179.definitions]
- Ch. 2026-179 s. 3 makes its (7)(n) farm sentences apply back to January 1, 2024. The year table records the law in force on each date and does not back-date them into 2024 or 2025 ((n) did not exist before July 1, 2025); TEAM LEAD decides whether the 2024 and 2025 rule files apply them. [ch2026-179.definitions_retroactive]
- New exclusions: open-space type districts that existed before July 1, 2026, every area of critical state concern, and the eased part of land under a recorded conservation easement. Airport areas are excluded unless the airport governing body approves. [ch2026-179.exemptions, ch2026-179.airport_zone]
- Density, FAR, parking, TOD and military text unchanged. [ch2026-179.unchanged_paragraphs]

## Year table (city section)

Split years show both versions; the YAML gives exact dates and the share of the year. D-1.38 weights SB 102 at half of 2023, with full and none as sensitivity runs.

| provision | 2020 | 2021 | 2022 | 2023 | 2024 | 2025 | 2026 |
|---|---|---|---|---|---|---|---|
| use | none, then discretionary (6) from Jul 1 | discretionary (6) | (6); 10 percent rule from Jun 8 | baseline, then by right from Jul 1 | SB 102, then SB 328 (same) | adds PUD portions from Jul 1 | adds public and religious land from Jul 1 |
| density cap | none | none | none | none, then highest in jurisdiction | then excl. bonus buildings | or Jul 1 2023 level | unchanged |
| height cap | none | none | none | none, then 1 mile or 3 stories | then excl. bonus buildings | or Jul 1 2023 level | no setback cuts |
| set-aside share | none | none | none ((6) 10 percent) | 0.40 from Jul 1 | 0.40 | 0.40 | 0.40 |
| set-aside term | none | none | none | 30 years from Jul 1 | 30 | 30 | 30 |
| parking cut near transit | none | none | none | consider, 1/2 mi major stop | consider 1/4 mi stop; 20 percent at hub | 15 percent on request | unchanged |
| parking elimination in TOD | none | none | none | none | from May 16 | yes | yes |
| military buffer | none | none | none | none | 1/4 mi, no admin approval | same | same |
| historic | none | none | none | none | none | height option, not exclusion | same |

Citation ids for every cell are in `year_table` in the YAML.

## Estimates and NOT FOUND

- `estimate` [sb328-2024.parking_hub_conditions]: in the 2024 text, (7)(f)2.a. and b. end with periods and have no "and" or "or". Read here as both required. Ch. 2025-172 rewrote the list with "or". A legal reviewer should confirm.
- Nothing else is NOT FOUND for the five laws. The 2019 and 2021 statute editions for the two sections were not opened again (codex R1 recorded them as failing to load); the chapter laws cover those years.

## Rule-file versions (round 2, 2026-11-09)

The YAML key `rule_file_versions` lists one dated version per segment label: pre2020 (to 2020-06-30), b2020 (2020-07-01), b2022 (2022-06-08), sb102 (2023-07-01), sb328 (2024-05-16), sb1730 (2025-07-01), sb962 (2026-06-25, ch. 2026-163 farm definitions only) and hb1389 (2026-07-01). Rule files use the law in force on each date: the sb328 and sb1730 versions note the ch. 2026-179 s. 3 retroactivity to January 1, 2024 but do not apply it (team lead 2026-11-09). [ch2026-179.definitions_retroactive, ch2026-163.definitions]
