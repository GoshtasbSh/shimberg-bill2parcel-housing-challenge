# Live Local draft rules file: review sheet

This sheet lists every rule in `rules/livelocal.yaml`, the draft compiled from subsection (7) of ss. 166.04151 (municipalities) and 125.01055 (counties), Florida Statutes 2026.
Session 07 made it from the compile log and the draft; every rule is pending and nothing is approved until you answer.
To answer, fill the last column of each row with approve, edit to ... (the new value or field), or reject because ..., and answer the numbered questions below; a builder then applies exactly your decisions.

Compile: `b2p compile` on `engine/tests/fixtures/compiler/statutes/166.04151-2026.html` and `125.01055-2026.html` with `--subsection 7`, provider `fake` (fake provider replaying recordings), prompt `extract-v1`. The recordings are answers written by a Claude subagent following the extraction prompt; no real model endpoint was called.
Values and quotes below are copied from the draft and the statute text; no other figure appears on this sheet except where a source is named.
Citation line numbers (`line_start`, `line_end`) count lines of the text extracted from the HTML fixtures by the compiler, not lines of the statute `.txt` fixtures; to find a cited clause in a `.txt` file, search for its marker or quote instead of its line number.

## Questions for you

The policy questions below (1, 2, 4, 8, 9 and the dates in 4) are also written for housing-policy experts, with full statute quotes and four more questions (floor area ratio, height within 1 mile, affordability band, planned unit developments), in `docs/defaults-review.md` section 17.

1. Alachua County maximum density, 24 or 48 du/ac. The lookup row for unincorporated Alachua County (`rules/livelocal-max-density.yaml`) uses 24 from Policy 1.3.10 (High Density Residential, 14 to 24 dwelling units per acre). Policy 1.7.5.2 on the same page (https://growth-management.alachuacounty.us/compplan/futurelanduse, opened 2026-10-04) reads: "The maximum allowable density within the Village Center is forty-eight (48) units per acre." Is the Transit Oriented Development Village Center maximum a base allowance (use 48) or a bonus or special exception that the statute excludes (keep 24)? The table keeps 24 until you rule.
2. Ten-foot story limit in 166.04151(7)(d)2. The gold labeler (note 11 of `engine/tests/fixtures/compiler/gold/livelocal.gold.yaml`) found it unclear whether "A story may not exceed 10 feet in height measured from finished floor to finished floor, including space for mechanical equipment." applies only to a development inside an area of critical state concern (the sentence before it) or to every story under (7)(d)2. Which reading do you want: limit only inside an area of critical state concern, or limit on every story in a height-restricted development under (7)(d)2.? The county twin 125.01055(7)(d)2. has no story definition.
3. Missing lookup tables. The draft points principle rules at `livelocal-max-far` and `livelocal-max-height` (and two other height rules at `adjacent-building-height` and `tallest-adjacent-building`). None of these tables exists yet; only `livelocal-max-density` exists. Approving those rules will make the file runnable, but the engine will have no values for them until the tables are built. Approve them as placeholders, or reject them for now?
4. Sunset date. Paragraph (p) of both sections reads "This subsection expires October 1, 2033." The compiler set `source.sunset_date` to 2033-10-01; it was cleared to empty in the draft because the plan sets it only after you confirm. Should `source.sunset_date` be 2033-10-01? Note also that 166.04151(7)(a)2. and 125.01055(7)(a)2. say "This subparagraph expires July 1, 2030." (the assemblage rule only); the compiler proposed that as `sunset_date` too (rules r034 and r072), which conflicts with (p). Edit those two rules to a subparagraph-level field, or reject them?
5. Gold spot-check. Please tick the ten items in `engine/tests/fixtures/compiler/gold/livelocal-spotcheck.md` (scope, two thresholds, the density and height principles, approval by right, transit distance, the under-20-percent carve-out, the working waterfront exemption, and the 2033 sunset). The report labels the gold as "agent-labeled, user spot-checked" only after you do.
6. Two field names for the same number. The compiler gave the city and county twins different field names: r014 `parking_reduction_available_parking_distance_ft` (166.04151(7)(f)1.c.) and r029 `available_parking_distance_ft` (125.01055(7)(f)1.c.), both 600 feet; r015 `commercial_industrial_land_share_max` and r030 `district_commercial_industrial_land_share_max`, both 20 percent. Each pair also appears twice in `scope.thresholds`. Pick one field name for each pair (the other rule is edited to it and its threshold key removed), or keep both?
7. Field name and unit for the residential share, and share units. r007 and r023 use `mixed_use_residential_sqft_min` with unit percent and value 65, but the name says square feet while the value is a share of floor area. The gold labels name this field `mixed_use_min_residential_share`. Proposed edit: rename both rules to `mixed_use_min_residential_share` with unit ratio and value 0.65. `scope.thresholds` also mixes a ratio (`affordability_share` 0.4) with percent values (the 65 above and the land share maximums at 20). Proposed edit: write every share threshold as a ratio (0.65, 0.2), matching `affordability_share`. Accept both proposed edits, or keep the draft as is?
8. Height floor stored as a height cap (added in the 2026-10-11 re-check). r038 (166.04151(7)(d)1.) and r076 (125.01055(7)(d)1.) quote "three stories, whichever is higher", which the statute uses as a floor (the local government may not restrict height below it), and r043 (166.04151(7)(d)2.) "not to exceed 10 stories" caps an optional local restriction; all three use the engine field `height_max_stories`. The model's own notes on r038 and r076 say "floor", and the gold labels name the floor `height_min_stories`. If approved as drafted, the engine reads them as caps: on an approved copy run on the Alachua sample in the re-check, mixed-use classes dropped from 6 to 3 stories (5,950 parcels) and industrial from 5 to 3 (1,663). Proposed edit: rename r038 and r076 to `height_min_stories` (not yet read by the engine, so no effect until an engine session consumes it) and r043 to a field for the optional restriction cap, or reject the three. Which do you want?
9. Strict versus inclusive threshold. r003 and r019 store `religious_property_min_acres` 3, but the quote says "more than 3 acres in size" (strictly more than 3). Keep 3 with a note that the limit is exclusive, or rename to `religious_property_acres_more_than` 3?

## Warnings

- `sunset_applies_to_subsection`
- `value_conflict sunset_date: ['2030-07-01', '2033-10-01']`
- `value_conflict height_max_stories: ['10', '3', 'None']`
- `value_conflict height_lookup_radius_miles: ['0.75', '1']`
- step flag: `not_consumed_by_engine: 77`
- step flag: `review_first: 31`
- step flag: `value_not_in_quote: 0` (was 8 before the 2026-10-11 verifier fix C1, which reads fraction words and dates whole)
- step flag: `short_quote: 2`
- No `struck_text_undetectable` warning and no `struck_text_possible` flag: the inputs are statute pages, not a PDF bill.

## REVIEW FIRST: scope and threshold rules

Provisional `scope.thresholds` values copied by the compiler from these pending rules. They are rewritten from your approved or edited values after review; a threshold whose rule you reject is removed.

- `religious_property_min_acres`: 3
- `religious_worship_min_years`: 10
- `affordability_share`: 0.4
- `affordability_term_years`: 30
- `mixed_use_residential_sqft_min`: 65
- `assemblage_max_separation_ft`: 15
- `min_contiguous_single_family_homes`: 25
- `min_adjacent_sides_single_family`: 2
- `military_installation_distance_miles`: 0.25
- `parking_reduction_transit_stop_distance_mi`: 0.25
- `parking_reduction_transit_hub_distance_mi`: 0.5
- `parking_reduction_available_parking_distance_ft`: 600
- `commercial_industrial_land_share_max`: 20
- `adjacent_single_family_min_homes`: 25
- `transit_stop_distance_miles`: 0.25
- `transit_hub_distance_miles`: 0.5
- `available_parking_distance_ft`: 600
- `district_commercial_industrial_land_share_max`: 20

| id | clause | kind | field | value | unit | lookup table | confidence | flags | quote | model note | Your decision (approve / edit to ... / reject because ...) |
|---|---|---|---|---|---|---|---|---|---|---|---|
| r005 | 166.04151(7)(a)1. | parameter | affordability_share | 0.4 | ratio |  | 0.95 | review first (threshold) | at least 40 percent of the residential units |  |  |
| r021 | 125.01055(7)(a)1. | parameter | affordability_share | 0.4 | ratio |  | 0.95 | review first (threshold) | at least 40 percent of the residential units |  |  |
| r006 | 166.04151(7)(a)1. | parameter | affordability_term_years | 30 | years |  | 0.9 | review first (threshold) | for a period of at least 30 years |  |  |
| r022 | 125.01055(7)(a)1. | parameter | affordability_term_years | 30 | years |  | 0.9 | review first (threshold) | for a period of at least 30 years |  |  |
| r007 | 166.04151(7)(a)1. | parameter | mixed_use_residential_sqft_min | 65 | percent |  | 0.81 | review first (threshold), not_consumed_by_engine | at least 65 percent of the total square footage must be used for residential purposes |  |  |
| r023 | 125.01055(7)(a)1. | parameter | mixed_use_residential_sqft_min | 65 | percent |  | 0.81 | review first (threshold), not_consumed_by_engine | at least 65 percent of the total square footage must be used for residential purposes |  |  |
| r002 | 166.04151(7)(a)1. | scope | multifamily_mixed_use_allowed_public_property | county, municipality, or school district | none |  | 0.765 | review first (scope rule), not_consumed_by_engine | on property owned by a county, municipality, or school district |  |  |
| r018 | 125.01055(7)(a)1. | scope | multifamily_mixed_use_allowed_public_property | county, municipality, or school district | none |  | 0.765 | review first (scope rule), not_consumed_by_engine | on property owned by a county, municipality, or school district |  |  |
| r001 | 166.04151(7)(a)1. | scope | multifamily_mixed_use_allowed_zoning | commercial, industrial, or mixed use | none |  | 0.81 | review first (scope rule), not_consumed_by_engine | any area zoned for commercial, industrial, or mixed use |  |  |
| r017 | 125.01055(7)(a)1. | scope | multifamily_mixed_use_allowed_zoning | commercial, industrial, or mixed use | none |  | 0.81 | review first (scope rule), not_consumed_by_engine | any area zoned for commercial, industrial, or mixed use |  |  |
| r003 | 166.04151(7)(a)1. | parameter | religious_property_min_acres | 3 | acres |  | 0.81 | review first (threshold), not_consumed_by_engine | more than 3 acres in size | Applies to property owned by a religious institution. |  |
| r019 | 125.01055(7)(a)1. | parameter | religious_property_min_acres | 3 | acres |  | 0.81 | review first (threshold), not_consumed_by_engine | more than 3 acres in size | Applies to property owned by a religious institution. |  |
| r004 | 166.04151(7)(a)1. | parameter | religious_worship_min_years | 10 | years |  | 0.765 | review first (threshold), not_consumed_by_engine | for at least 10 years | House of public worship must have been on the property this long. |  |
| r020 | 125.01055(7)(a)1. | parameter | religious_worship_min_years | 10 | years |  | 0.765 | review first (threshold), not_consumed_by_engine | for at least 10 years | House of public worship must have been on the property this long. |  |
| r008 | 166.04151(7)(a)2. | parameter | assemblage_max_separation_ft | 15 | feet |  | 0.765 | review first (threshold), not_consumed_by_engine | separated by no more than 15 feet of land | Separating land must be limited to public pedestrian access. |  |
| r024 | 125.01055(7)(a)2. | parameter | assemblage_max_separation_ft | 15 | feet |  | 0.765 | review first (threshold), not_consumed_by_engine | separated by no more than 15 feet of land | Separating land must be limited to public pedestrian access. |  |
| r025 | 125.01055(7)(d)2. | parameter | adjacent_single_family_min_homes | 25 | homes |  | 0.72 | review first (threshold), not_consumed_by_engine | at least 25 contiguous single-family homes | Applies only when the development is adjacent on two or more sides to such a parcel. |  |
| r010 | 166.04151(7)(d)2. | parameter | min_adjacent_sides_single_family | 2 | sides |  | 0.72 | review first (threshold), not_consumed_by_engine | adjacent to, on two or more sides, a parcel zoned for single-family residential use |  |  |
| r009 | 166.04151(7)(d)2. | parameter | min_contiguous_single_family_homes | 25 | homes |  | 0.765 | review first (threshold), not_consumed_by_engine | at least 25 contiguous single-family homes |  |  |
| r011 | 166.04151(7)(e)1. | parameter | military_installation_distance_miles | 0.25 | miles |  | 0.72 | review first (threshold), not_consumed_by_engine | within one-quarter mile of a military installation |  |  |
| r026 | 125.01055(7)(e)1. | parameter | military_installation_distance_miles | 0.25 | miles |  | 0.72 | review first (threshold), not_consumed_by_engine | within one-quarter mile of a military installation |  |  |
| r012 | 166.04151(7)(f)1.a. | parameter | parking_reduction_transit_stop_distance_mi | 0.25 | miles |  | 0.72 | review first (threshold), not_consumed_by_engine | within one-quarter mile of a transit stop | Transit stop must also be accessible from the development transit stop defined by local code. |  |
| r027 | 125.01055(7)(f)1.a. | parameter | transit_stop_distance_miles | 0.25 | miles |  | 0.72 | review first (threshold), not_consumed_by_engine | within one-quarter mile of a transit stop | Transit stop must also be accessible from the development qualifies for a parking reduction. |  |
| r013 | 166.04151(7)(f)1.b. | parameter | parking_reduction_transit_hub_distance_mi | 0.5 | miles |  | 0.72 | review first (threshold), not_consumed_by_engine | within one-half mile of a major transportation hub | Hub must be accessible by safe, pedestrian-friendly means. |  |
| r028 | 125.01055(7)(f)1.b. | parameter | transit_hub_distance_miles | 0.5 | miles |  | 0.765 | review first (threshold), not_consumed_by_engine | within one-half mile of a major transportation hub | Distance test for qualifying for the parking reduction stated in the parent context. |  |
| r029 | 125.01055(7)(f)1.c. | parameter | available_parking_distance_ft | 600 | feet |  | 0.765 | review first (threshold), not_consumed_by_engine | within 600 feet of the proposed development | Distance test for qualifying for the parking reduction stated in the parent context. |  |
| r014 | 166.04151(7)(f)1.c. | parameter | parking_reduction_available_parking_distance_ft | 600 | feet |  | 0.765 | review first (threshold), not_consumed_by_engine | within 600 feet of the proposed development | Distance test for the parking reduction stated in the parent context. |  |
| r015 | 166.04151(7)(g) | parameter | commercial_industrial_land_share_max | 20 | percent |  | 0.765 | review first (threshold), not_consumed_by_engine | less than 20 percent of the land area within its jurisdiction for commercial or industrial use | Municipal land-area test that triggers the mixed-use requirement. |  |
| r030 | 125.01055(7)(g) | parameter | district_commercial_industrial_land_share_max | 20 | percent |  | 0.63 | review first (threshold), not_consumed_by_engine | less than 20 percent of the land area within such district is designated for commercial or industrial use | Applies only within a multicounty independent special district created to provide municipal services and not authorized to levy ad valorem taxes. |  |
| r016 | 166.04151(7)(h) | scope | tod_mixed_use_residential_required | True | none |  | 0.675 | review first (scope rule), not_consumed_by_engine | must be mixed-use residential | Applies to developments located within a transit-oriented development or area recognized by the municipality. |  |
| r031 | 125.01055(7)(h) | scope | tod_mixed_use_residential_required | True | none |  | 0.63 | review first (scope rule), not_consumed_by_engine | must be mixed-use residential | Applies only when the development is within a transit-oriented development or area recognized by the county. |  |

## Parameter rules (38)

| id | clause | kind | field | value | unit | lookup table | confidence | flags | quote | model note | Your decision (approve / edit to ... / reject because ...) |
|---|---|---|---|---|---|---|---|---|---|---|---|
| r032 | 166.04151(7)(a)1. | parameter | approval_by_right | True | none |  | 0.85 |  | a municipality may not require a proposed multifamily development to obtain a zoning or land use change |  |  |
| r070 | 125.01055(7)(a)1. | parameter | approval_by_right | True | none |  | 0.85 |  | a county may not require a proposed multifamily development to obtain a zoning or land use change |  |  |
| r033 | 166.04151(7)(a)1. | parameter | mixed_use_nonresidential_sqft_max_required | 10 | percent |  | 0.765 | not_consumed_by_engine | more than 10 percent of the total square footage | The municipality may not require more than this share be nonresidential. |  |
| r071 | 125.01055(7)(a)1. | parameter | mixed_use_nonresidential_sqft_max_required | 10 | percent |  | 0.765 | not_consumed_by_engine | more than 10 percent of the total square footage | The county may not require more than this share be nonresidential. |  |
| r039 | 166.04151(7)(d)1. | parameter | height_lookup_radius_miles | 1 | miles |  | 0.72 | not_consumed_by_engine | within 1 mile of the proposed development | Radius for finding the highest allowed commercial or residential height. |  |
| r038 | 166.04151(7)(d)1. | parameter | height_max_stories | 3 | stories |  | 0.8 |  | three stories, whichever is higher | Height floor the higher of this and the local highest allowed height applies. |  |
| r076 | 125.01055(7)(d)1. | parameter | height_max_stories | 3 | stories |  | 0.85 |  | three stories, whichever is higher | Minimum height floor the county may not restrict below. |  |
| r043 | 166.04151(7)(d)2. | parameter | height_max_stories | 10 | stories |  | 0.8 |  | not to exceed 10 stories | Cap on the optional municipal height restriction. |  |
| r080 | 125.01055(7)(d)2. | parameter | height_restriction_cap_stories | 10 | stories |  | 0.72 | not_consumed_by_engine | not to exceed 10 stories |  |  |
| r042 | 166.04151(7)(d)2. | parameter | height_restriction_min_stories | 3 | stories |  | 0.675 | not_consumed_by_engine | three stories, whichever is higher | Floor of the optional municipal height restriction. |  |
| r079 | 125.01055(7)(d)2. | parameter | height_restriction_min_stories | 3 | stories |  | 0.675 | not_consumed_by_engine, short_quote | three stories | Alternative height floor whichever is higher applies. |  |
| r044 | 166.04151(7)(d)2. | parameter | story_max_height_ft | 10 | feet |  | 0.72 | not_consumed_by_engine | A story may not exceed 10 feet in height measured from finished floor to finished floor |  |  |
| r045 | 166.04151(7)(d)2. | parameter | top_story_max_height_ft | 10 | feet |  | 0.72 | not_consumed_by_engine | The highest story may not exceed 10 feet from finished floor to the top plate |  |  |
| r083 | 125.01055(7)(d)3. | parameter | height_lookup_radius_miles | 0.75 | miles |  | 0.54 | not_consumed_by_engine | within three-fourths of a mile of the proposed development | Radius used to find the comparable building height. |  |
| r082 | 125.01055(7)(d)3. | parameter | height_restriction_min_stories | 3 | stories |  | 0.675 | not_consumed_by_engine | three stories, whichever is higher | Floor of the optional county height restriction on historic parcels. |  |
| r047 | 166.04151(7)(d)3. | parameter | historic_height_floor_stories | 3 | stories |  | 0.675 | not_consumed_by_engine | or three stories, whichever is higher | Restricted height may not be lower than three stories. |  |
| r048 | 166.04151(7)(d)3. | parameter | historic_height_lookup_radius_mi | 0.75 | miles |  | 0.63 | not_consumed_by_engine | within three-fourths of a mile of the proposed development |  |  |
| r050 | 166.04151(7)(e)1. | parameter | approval_by_right | True | none |  | 0.9 |  | must be administratively approved without further action by the governing body of the municipality or any quasi-judicial or administrative board or reviewing body | Applies if the development meets multifamily land development regulations and is otherwise consistent with the comprehensive plan. |  |
| r084 | 125.01055(7)(e)1. | parameter | approval_by_right | True | none |  | 0.9 |  | must be administratively approved without further action by the board of county commissioners or any quasi-judicial or administrative board or reviewing body | Applies if the development meets multifamily land development regulations and is otherwise consistent with the comprehensive plan. |  |
| r052 | 166.04151(7)(e)2. | parameter | demolition_administrative_approval | True | none |  | 0.765 | not_consumed_by_engine | The municipality must administratively approve the demolition of an existing structure associated with a proposed development under this subsection | Conditional on the demolition complying with all state and local regulations. |  |
| r086 | 125.01055(7)(e)2. | parameter | demolition_administrative_approval | True | none |  | 0.765 | not_consumed_by_engine | The county must administratively approve the demolition of an existing structure | Applies only if the proposed demolition otherwise complies with all state and local regulations. |  |
| r053 | 166.04151(7)(e)3. | parameter | historic_architectural_design_compliance_allowed | True | none |  | 0.675 | not_consumed_by_engine | the municipality may administratively require the proposed development to comply with local regulations relating to architectural design, such as facade replication | Applies only to parcels with listed historic structures and may not affect height, floor area ratio, or density. |  |
| r087 | 125.01055(7)(e)3. | parameter | historic_architectural_design_compliance_allowed | True | none |  | 0.675 | not_consumed_by_engine | the county may administratively require the proposed development to comply with local regulations relating to architectural design, such as facade replication | Applies only to parcels with listed historic structures and may not affect height, floor area ratio, or density. |  |
| r054 | 166.04151(7)(f)1. | parameter | parking_reduction_pct | 15 | percent |  | 0.72 | not_consumed_by_engine | reduce parking requirements for a proposed development authorized under this subsection by 15 percent | Applies upon applicant request only if the development meets conditions listed in sub-clauses. |  |
| r088 | 125.01055(7)(f)1. | parameter | parking_reduction_pct | 15 | percent |  | 0.675 | not_consumed_by_engine | reduce parking requirements by 15 percent | Applies upon applicant request and only if the development meets conditions listed in subsequent clauses. |  |
| r055 | 166.04151(7)(f)2. | parameter | parking_requirements_eliminated | True | none |  | 0.675 | not_consumed_by_engine | must eliminate parking requirements | Only for mixed-use residential development in an area the municipality recognizes as transit-oriented. |  |
| r089 | 125.01055(7)(f)2. | parameter | parking_requirements_eliminated | True | none |  | 0.765 | not_consumed_by_engine | A county must eliminate parking requirements for a proposed mixed-use residential development authorized under this subsection within an area recognized by the county as a transit-oriented development or area | Limited to mixed-use residential developments within a county-recognized transit-oriented development or area. |  |
| r056 | 166.04151(7)(g) | parameter | mixed_use_required | True | none |  | 0.765 | not_consumed_by_engine | only if the proposed multifamily development is mixed-use residential | Applies only where the municipality designates less than 20 percent of land for commercial or industrial use. |  |
| r090 | 125.01055(7)(g) | parameter | mixed_use_required | True | none |  | 0.63 | not_consumed_by_engine | such development only if the development is mixed-use residential | Applies only to unincorporated commercial or industrial land within the described special district. |  |
| r057 | 166.04151(7)(j)1. | parameter | local_height_density_far_bonus_allowed | True | none |  | 0.585 | not_consumed_by_engine | Nothing in this subsection precludes a municipality from granting a bonus, variance, conditional use, or other special exception to height, density, or floor area ratio | Discretionary local bonus in addition to the subsection's requirements. |  |
| r091 | 125.01055(7)(j)1. | parameter | local_height_density_far_bonus_allowed | True | none |  | 0.585 | not_consumed_by_engine | Nothing in this subsection precludes a county from granting a bonus, variance, conditional use, or other special exception for height, density, or floor area ratio | Discretionary local bonus in addition to the subsection's requirements. |  |
| r092 | 125.01055(7)(j)2. | parameter | bonus_administrative_approval | True | none |  | 0.72 | not_consumed_by_engine | the bonus must be administratively approved by the county | Applies to density, height, or floor area ratio bonuses under local ordinance. |  |
| r059 | 166.04151(7)(j)2. | parameter | bonus_approval_by_right | True | none |  | 0.765 | not_consumed_by_engine | the bonus must be administratively approved by the municipality |  |  |
| r058 | 166.04151(7)(j)2. | parameter | bonus_eligible | True | none |  | 0.72 | not_consumed_by_engine | Nothing in this subsection precludes a proposed development authorized under this subsection from receiving a bonus for density, height, or floor area ratio | Development must satisfy the local bonus conditions except those conflicting with this subsection. |  |
| r060 | 166.04151(7)(k) | parameter | adjacent_parcel_inclusion_allowed | True | none |  | 0.675 | not_consumed_by_engine | a municipality may allow an adjacent parcel of land to be included within a proposed multifamily development | Inclusion is at the municipality's discretion. |  |
| r093 | 125.01055(7)(k) | parameter | adjacent_parcel_inclusion_allowed | True | none |  | 0.72 | not_consumed_by_engine | a county may allow an adjacent parcel of land to be included | Permissive the county may allow but is not required to. |  |
| r061 | 166.04151(7)(m) | parameter | attorney_fee_award_cap_usd | 250000 | USD |  | 0.72 | not_consumed_by_engine | may not exceed $250,000 |  |  |
| r094 | 125.01055(7)(m) | parameter | attorney_fee_award_max_usd | 250000 | USD |  | 0.72 | not_consumed_by_engine | may not exceed $250,000 | Cap on attorney fees and costs awarded in civil actions under this subsection. |  |

## Principle rules (12)

| id | clause | kind | field | value | unit | lookup table | confidence | flags | quote | model note | Your decision (approve / edit to ... / reject because ...) |
|---|---|---|---|---|---|---|---|---|---|---|---|
| r035 | 166.04151(7)(b) | principle | max_density_du_per_acre |  | du per acre | livelocal-max-density | 0.9 |  | may not restrict the density of a proposed development authorized under this subsection below the highest currently allowed | Highest currently allowed or allowed on July 1, 2023, whichever is least restrictive. |  |
| r073 | 125.01055(7)(b) | principle | max_density_du_per_acre |  | du per acre | livelocal-max-density | 0.9 |  | A county may not restrict the density of a proposed development authorized under this subsection below the highest currently allowed, or allowed on July 1, 2023, density on any unincorporated land in the county where residential development is allowed | Baseline is whichever of the current or July 1, 2023 highest density is least restrictive. |  |
| r036 | 166.04151(7)(c) | principle | max_floor_area_ratio | 150 | percent | livelocal-max-far | 0.765 | not_consumed_by_engine | below 150 percent of the highest currently allowed, or allowed on July 1, 2023, floor area ratio | FAR floor is 150 percent of the highest currently allowed or July 1, 2023 FAR, whichever is least restrictive FAR includes floor lot ratio and lot coverage. |  |
| r074 | 125.01055(7)(c) | principle | max_floor_area_ratio | 150 | percent | livelocal-max-far | 0.765 | not_consumed_by_engine | below 150 percent of the highest currently allowed, or allowed on July 1, 2023, floor area ratio | FAR floor is 150 percent of the highest currently allowed or July 1, 2023 FAR, whichever is least restrictive FAR includes floor lot ratio and lot coverage. |  |
| r037 | 166.04151(7)(d)1. | principle | height_max_stories |  | stories | livelocal-max-height | 0.85 |  | may not restrict the height of a proposed development authorized under this subsection below the highest currently allowed | Highest height within 1 mile, currently or on July 1, 2023, or three stories, whichever is higher. |  |
| r075 | 125.01055(7)(d)1. | principle | height_max_stories |  | stories | livelocal-max-height | 0.85 |  | below the highest currently allowed, or allowed on July 1, 2023, height for a commercial or residential building located in its jurisdiction within 1 mile of the proposed development | Height floor is the greater of this lookup or three stories July 1, 2023 is an alternative reference date. |  |
| r040 | 166.04151(7)(d)2. | principle | adjacent_building_height_pct | 150 | percent | adjacent-building-height | 0.63 | not_consumed_by_engine | 150 percent of the tallest building on any property adjacent to the proposed development | Municipality may restrict height to the highest of the listed alternatives. |  |
| r041 | 166.04151(7)(d)2. | principle | height_max_stories |  | stories | livelocal-max-height | 0.7 |  | the highest currently allowed, or allowed on July 1, 2023, height for the property provided in the municipality’s land development regulations |  |  |
| r078 | 125.01055(7)(d)2. | principle | height_max_stories |  | stories | livelocal-max-height | 0.7 |  | the highest currently allowed, or allowed on July 1, 2023, height for the property | Alternative height floor based on current or July 1, 2023 land development regulations. |  |
| r077 | 125.01055(7)(d)2. | principle | height_restriction_pct_of_tallest_adjacent | 150 | percent | tallest-adjacent-building | 0.675 | not_consumed_by_engine | 150 percent of the tallest building on any property adjacent to the proposed development | One of several alternatives whichever is higher applies. |  |
| r046 | 166.04151(7)(d)3. | principle | height_max_stories |  | stories | livelocal-max-height | 0.7 |  | the highest currently allowed, or allowed on July 1, 2023, height for a commercial or residential building located in its jurisdiction | Optional municipal height restriction for parcels with National Register historic structures. |  |
| r081 | 125.01055(7)(d)3. | principle | height_max_stories |  | stories | livelocal-max-height | 0.7 |  | the highest currently allowed, or allowed on July 1, 2023, height for a commercial or residential building located in its jurisdiction within three-fourths of a mile of the proposed development | Optional county restriction for parcels with listed historic structures. |  |

## Exemption rules (16)

| id | clause | kind | field | value | unit | lookup table | confidence | flags | quote | model note | Your decision (approve / edit to ... / reject because ...) |
|---|---|---|---|---|---|---|---|---|---|---|---|
| r051 | 166.04151(7)(e)1. | exemption | exempt_military_installation_proximity | True | none |  | 0.765 | not_consumed_by_engine | A proposed development located within one-quarter mile of a military installation identified in s. 163.3175(2) may not be administratively approved | Excludes only administrative approval, not the development itself. |  |
| r085 | 125.01055(7)(e)1. | exemption | exempt_military_installation_proximity | True | none |  | 0.765 | not_consumed_by_engine | A proposed development located within one-quarter mile of a military installation identified in s. 163.3175(2) may not be administratively approved | Excludes only administrative approval, not the development itself. |  |
| r062 | 166.04151(7)(o)1. | exemption | exempt_airport_zone | True | none |  | 0.765 | not_consumed_by_engine | Airport-impacted areas as provided in s. 333.03. |  |  |
| r095 | 125.01055(7)(o)1. | exemption | exempt_airport_zone | True | none |  | 0.81 | not_consumed_by_engine, short_quote | Airport-impacted areas |  |  |
| r063 | 166.04151(7)(o)2. | exemption | exempt_working_waterfront | True | none |  | 0.81 | not_consumed_by_engine | Property defined as recreational and commercial working waterfront in s. 342.201(2)(b) in any area zoned as industrial |  |  |
| r096 | 125.01055(7)(o)2. | exemption | exempt_working_waterfront_industrial | True | none |  | 0.765 | not_consumed_by_engine | Property defined as recreational and commercial working waterfront in s. 342.201(2)(b) in any area zoned as industrial. |  |  |
| r064 | 166.04151(7)(o)3. | exemption | exempt_wekiva_study_area | True | none |  | 0.81 | not_consumed_by_engine | The Wekiva Study Area |  |  |
| r097 | 125.01055(7)(o)3. | exemption | exempt_wekiva_study_area | True | none |  | 0.81 | not_consumed_by_engine | The Wekiva Study Area |  |  |
| r065 | 166.04151(7)(o)4. | exemption | exempt_everglades_protection_area | True | none |  | 0.81 | not_consumed_by_engine | The Everglades Protection Area |  |  |
| r098 | 125.01055(7)(o)4. | exemption | exempt_everglades_protection_area | True | none |  | 0.81 | not_consumed_by_engine | The Everglades Protection Area |  |  |
| r066 | 166.04151(7)(o)5. | exemption | exempt_open_space_areas | True | none |  | 0.765 | not_consumed_by_engine | Areas subject to land development regulations, as defined in s. 163.3164, which are in existence before July 1, 2026, and are intended to retain the open character of land | Applies only to such regulations in existence before July 1, 2026. |  |
| r099 | 125.01055(7)(o)5. | exemption | exempt_open_space_districts | True | none |  | 0.765 | not_consumed_by_engine | intended to retain the open character of land | Applies to such regulations in existence before July 1, 2026. |  |
| r067 | 166.04151(7)(o)6. | exemption | exempt_critical_state_concern | True | none |  | 0.95 |  | Any area of critical state concern |  |  |
| r100 | 125.01055(7)(o)6. | exemption | exempt_critical_state_concern | True | none |  | 0.95 |  | Any area of critical state concern |  |  |
| r068 | 166.04151(7)(o)7. | exemption | exempt_conservation_easement | True | none |  | 0.855 | not_consumed_by_engine | Any portion of a property encumbered by a recorded conservation easement |  |  |
| r101 | 125.01055(7)(o)7. | exemption | exempt_conservation_easement | True | none |  | 0.855 | not_consumed_by_engine | Any portion of a property encumbered by a recorded conservation easement |  |  |

## Date rules (5)

| id | clause | kind | field | value | unit | lookup table | confidence | flags | quote | model note | Your decision (approve / edit to ... / reject because ...) |
|---|---|---|---|---|---|---|---|---|---|---|---|
| r034 | 166.04151(7)(a)2. | date | sunset_date | 2030-07-01 | none |  | 0.95 |  | This subparagraph expires July 1, 2030. |  |  |
| r072 | 125.01055(7)(a)2. | date | sunset_date | 2030-07-01 | none |  | 0.95 |  | This subparagraph expires July 1, 2030. |  |  |
| r049 | 166.04151(7)(d)3. | date | historic_height_reference_date | 2023-07-01 | none |  | 0.63 | not_consumed_by_engine | allowed on July 1, 2023 | Alternative reference date for the highest allowed height, not an effective date. |  |
| r069 | 166.04151(7)(p) | date | sunset_date | 2033-10-01 | none |  | 0.95 |  | This subsection expires October 1, 2033. |  |  |
| r102 | 125.01055(7)(p) | date | sunset_date | 2033-10-01 | none |  | 0.95 |  | This subsection expires October 1, 2033. |  |  |

## Rejected proposals

None: the verifier rejected no proposal in this compile (`rejected: []` in the log).

## Five quotes to spot-check

Open the statute page and find each quote in subsection (7).

- r007 (166.04151(7)(a)1.): https://www.flsenate.gov/Laws/Statutes/2026/166.04151
- r020 (125.01055(7)(a)1.): https://www.flsenate.gov/Laws/Statutes/2026/125.01055
- r042 (166.04151(7)(d)2.): https://www.flsenate.gov/Laws/Statutes/2026/166.04151
- r051 (166.04151(7)(e)1.): https://www.flsenate.gov/Laws/Statutes/2026/166.04151
- r084 (125.01055(7)(e)1.): https://www.flsenate.gov/Laws/Statutes/2026/125.01055

## Max-density lookup status

- File: `rules/livelocal-max-density.yaml`, id `livelocal-max-density`, 10 rows, all Alachua County jurisdictions (the county for unincorporated land plus nine municipalities).
- Coverage line: "10 of 478 Florida jurisdictions coded". Denominator re-verified on 2026-10-04 from opened Census files: 411 places with FUNCSTAT A in https://www2.census.gov/geo/docs/maps-data/data/gazetteer/2025_Gazetteer/2025_gaz_place_12.txt and 67 counties in https://www2.census.gov/geo/docs/reference/codes2020/cou/st12_fl_cou2020.txt .
- Two rows re-opened on 2026-10-04 and their quotes found: Alachua County (Policy 1.3.10, 24 du/ac) and Town of LaCrosse (2.0 du/ac).
- The unit was changed from `du_per_acre` to `du per acre` so it matches the field registry unit of `max_density_du_per_acre`.
- Tables `livelocal-max-far` and `livelocal-max-height` do not exist (question 3).
