# Live Local draft rules file: review sheet

This sheet lists every rule in `rules/livelocal.yaml`, the draft compiled from subsection (7) of ss. 166.04151 (municipalities) and 125.01055 (counties), Florida Statutes 2026.
Session 07 made it from the compile log and the draft; the NaviGator-only change (2026-10-13) regenerated it after the recompile with UF NaviGator. Every rule is pending (or rejected by the verifier) and nothing is approved until you answer.
To answer, fill the last column of each row with approve, edit to ... (the new value or field), or reject because ..., and answer the numbered questions below; a builder then applies exactly your decisions.

Compile: `b2p compile` on `engine/tests/fixtures/compiler/statutes/166.04151-2026.html` and `125.01055-2026.html` with `--subsection 7`, provider `navigator` (UF NaviGator, model `llama-3.3-70b-instruct` at api.ai.it.ufl.edu), prompt `extract-v2`, response format mode: json_schema 76 (of 76 clauses), 370 s on 2026-10-13. The answers are committed as recordings in `engine/tests/fixtures/compiler/recordings/livelocal/` (labeled "UF NaviGator llama-3.3-70b-instruct (api.ai.it.ufl.edu), prompt extract-v2"), so `--provider fake --recordings` replays this draft offline. The rule ids are new: they do not match the ids of the earlier draft (0.1.x, Claude subagent recordings).
Counts: 108 rules in the draft (53 parameter, 10 principle, 21 exemption, 12 scope, 12 date); 82 pending, 26 rejected by the verifier (kept in the draft with `note: rejected: <codes>`, listed at the end).
Values and quotes below are copied from the draft and the statute text; no other figure appears on this sheet except where a source is named.
Citation line numbers (`line_start`, `line_end`) count lines of the text extracted from the HTML fixtures by the compiler, not lines of the statute `.txt` fixtures; to find a cited clause in a `.txt` file, search for its marker or quote instead of its line number.

## Questions for you

The policy questions below (1, 2, 4, 8, 9 and the dates in 4) are also written for housing-policy experts, with full statute quotes and four more questions (floor area ratio, height within 1 mile, affordability band, planned unit developments), in `docs/defaults-review.md` section 17. Every rule id below is an id of this draft (0.2.0); the ids of the earlier draft (0.1.x) no longer exist.

1. Alachua County maximum density, 24 or 48 du/ac. The lookup row for unincorporated Alachua County (`rules/livelocal-max-density.yaml`) uses 24 from Policy 1.3.10 (High Density Residential, 14 to 24 dwelling units per acre). Policy 1.7.5.2 on the same page (https://growth-management.alachuacounty.us/compplan/futurelanduse, opened 2026-10-04) reads: "The maximum allowable density within the Village Center is forty-eight (48) units per acre." Is the Transit Oriented Development Village Center maximum a base allowance (use 48) or a bonus or special exception that the statute excludes (keep 24)? The table keeps 24 until you rule.
2. Ten-foot story limit in 166.04151(7)(d)2. (rules r038 `story_height_max_ft` 10 feet and r039 `top_plate_height_max_ft` 10 feet). The gold labeler (note 11 of `engine/tests/fixtures/compiler/gold/livelocal.gold.yaml`) found it unclear whether "A story may not exceed 10 feet in height measured from finished floor to finished floor, including space for mechanical equipment." applies only to a development inside an area of critical state concern (the sentence before it) or to every story under (7)(d)2. Which reading do you want: limit only inside an area of critical state concern, or limit on every story in a height-restricted development under (7)(d)2.? The county twin 125.01055(7)(d)2. has no story definition.
3. Missing lookup tables and rejected principle rules. The pending principle rules point at `livelocal-max-far` (r032, 166.04151(7)(c), value 1.5) and `livelocal-max-height` (r036 and r063, the (d)2. "highest currently allowed" height). Neither table exists yet; only `livelocal-max-density` exists. Approving those rules will make the file runnable, but the engine will have no values for them until the tables are built. Approve them as placeholders, or reject them for now? Also: the verifier rejected both maximum density principle rules (r084 for 166.04151(7)(b) and r097 for 125.01055(7)(b), `quote_not_found`: the model wrote "the highest currently allowed density", which is not a passage of the clause), the (d)1. and (d)3. height principles (r085, r087, r100, r101, `quote_not_found`) and the county floor area ratio principle (r098). So no pending rule points at `livelocal-max-density` in this draft. Edit r084 and r097 to a verbatim quote (for example "below the highest currently allowed, or allowed on July 1, 2023, density", found in both clauses) and approve them, or leave them rejected?
4. Sunset date. Paragraph (p) of both sections reads "This subsection expires October 1, 2033." (rules r055 and r082). The compiler set `source.sunset_date` to 2033-10-01; it was cleared to empty in the draft because the plan sets it only after you confirm. Should `source.sunset_date` be 2033-10-01? Note also that 166.04151(7)(a)2. and 125.01055(7)(a)2. say "This subparagraph expires July 1, 2030." (the assemblage rule only); the compiler proposed that as `sunset_date` too (rules r031 and r059), which conflicts with (p). Edit those two rules to a subparagraph-level field, or reject them? New in this draft: r042, r066 and r069 store "or allowed on July 1, 2023" as `sunset_date` 2023-07-01, and r033, r037 and r060 store it as `effective_date` 2023-07-01; it is the reference date of the "highest currently allowed" test, not a sunset or an effective date. r041 and r068 store "before January 1, 2000" (the historic district listing date in (d)3.) as `effective_date` 2000-01-01. Reject these eight, or edit them to a reference-date field?
5. Gold spot-check. Please tick the ten items in `engine/tests/fixtures/compiler/gold/livelocal-spotcheck.md` (scope, two thresholds, the density and height principles, approval by right, transit distance, the under-20-percent carve-out, the working waterfront exemption, and the 2033 sunset). The report labels the gold as "agent-labeled, user spot-checked" only after you do.
6. Two field names for the same rule. The earlier draft's pairs (the 600-foot parking distance and the 20 percent land share) no longer apply as asked: in this draft the 600-foot rules were rejected (r093 and r107, `transit_distance_m` 600 with unit feet, `wrong_unit`), and only the county 20 percent rule survives (r027 `commercial_industrial_land_area_pct`); the city (7)(g) rule was rejected (r095 `income_cap_ami_pct` 20, unit "percent of land area", `wrong_unit`). The city and county twins that now have different field names are: r043 `exempt_military_installation` and r070 `exempt_military_installation_buffer` ((e)1.); r046 `mixed_use_required` and r073 `mixed_use_residential_required` ((g)); r032 (principle `floor_area_ratio` 1.5 with lookup `livelocal-max-far`) and r061 (parameter `floor_area_ratio_max` 1.5, no lookup) ((c)). The (e)1. distance twins r010 (402 m) and r023 (402.34 m) share a field but differ in value (both converted from "one-quarter mile", see the warnings). Pick one field name (and kind) for each pair, or keep both?
7. Field name and unit for the residential share, and share units. r029 and r057 use `min_residential_sqft_percent` with unit percent and value 65, but the name says square feet while the value is a share of floor area. The gold labels name this field `mixed_use_min_residential_share`. Proposed edit: rename both rules to `mixed_use_min_residential_share` with unit ratio and value 0.65. `scope.thresholds` also mixes a ratio (`affordability_share` 0.4) with a percent value (`commercial_industrial_land_area_pct` 20 from r027). Proposed edit: write every share threshold as a ratio (0.65, 0.2), matching `affordability_share`. Accept both proposed edits, or keep the draft as is?
8. Height floor stored as a height cap. r007 (166.04151(7)(d)1.) and r020 (125.01055(7)(d)1.) quote "or three stories, whichever is higher", which the statute uses as a floor (the local government may not restrict height below it); r040 and r067 ((d)3.) quote the same words, and r035 and r064 ((d)2.) quote "or three stories". r034 (166.04151(7)(d)2.) and r062 (125.01055(7)(d)2.) "not to exceed 10 stories" cap an optional local restriction. All eight use the engine field `height_max_stories`, and `scope.thresholds` holds `height_max_stories: 3` from r007. The gold labels name the floor `height_min_stories`. If approved as drafted, the engine reads them as caps: on an approved copy of the earlier draft (0.1.1, the same field and value 3) run on the Alachua sample in the 2026-10-11 re-check, mixed-use classes dropped from 6 to 3 stories (5,950 parcels) and industrial from 5 to 3 (1,663); that run was not repeated on this draft. Proposed edit: rename the six 3-story rules to `height_min_stories` (not yet read by the engine, so no effect until an engine session consumes it) and r034 and r062 to a field for the optional restriction cap, or reject them. Which do you want?
9. Strict versus inclusive threshold. r004 and r017 store `min_lot_size_acres` 3, but the quote says "on property that is more than 3 acres in size" (strictly more than 3), and the statute applies it only to property owned by a religious institution, which the field name no longer says. Keep 3 with a note that the limit is exclusive, or rename to `religious_property_acres_more_than` 3?

## Warnings

- `sunset_applies_to_subsection`
- `value_conflict zoning_classes: ['commercial', 'commercial or industrial', 'industrial', 'mixed_use']`
- `value_conflict sunset_date: ['2023-07-01', '2030-07-01', '2033-10-01']`
- `threshold_conflict height_max_stories: ['10', '3', 'None']; first one kept`
- `threshold_conflict transit_distance_m: ['1219.2', '1609.34', '402', '804.7']; first one kept`
- `value_conflict effective_date: ['2000-01-01', '2023-07-01']`
- `threshold_conflict distance_to_military_installation_m: ['402', '402.34']; first one kept`
- step flag: `not_consumed_by_engine: 50`
- step flag: `review_first: 42`
- step flag: `value_not_in_quote: 11`
- step flag: `short_quote: 13`
- step attach_quotes: 13 quotes not found in their clause
- No `struck_text_undetectable` warning and no `struck_text_possible` flag: the inputs are statute pages, not a PDF bill.

## REVIEW FIRST: scope and threshold rules

Provisional `scope.thresholds` values copied by the compiler from these pending rules (a numeric threshold whose value is not in its quote is not copied). They are rewritten from your approved or edited values after review; a threshold whose rule you reject is removed.

- `min_lot_size_acres`: 3
- `affordability_share`: 0.4
- `max_separation_feet`: 15
- `height_max_stories`: 3
- `commercial_industrial_land_area_pct`: 20

| id | clause | kind | field | value | unit | lookup table | confidence | flags | quote | model note | Your decision (approve / edit to ... / reject because ...) |
|---|---|---|---|---|---|---|---|---|---|---|---|
| r005 | 166.04151(7)(a)1. | parameter | affordability_share | 0.4 | ratio |  | 0.9 | review first (threshold) | at least 40 percent of the residential units in a proposed multifamily development are rental units |  |  |
| r018 | 125.01055(7)(a)1. | parameter | affordability_share | 0.4 | ratio |  | 0.9 | review first (threshold) | at least 40 percent of the residential units in a proposed multifamily development are rental units |  |  |
| r004 | 166.04151(7)(a)1. | parameter | min_lot_size_acres | 3 | acres |  | 0.81 | review first (threshold), not_consumed_by_engine | on property that is more than 3 acres in size |  |  |
| r017 | 125.01055(7)(a)1. | parameter | min_lot_size_acres | 3 | acres |  | 0.81 | review first (threshold), not_consumed_by_engine | on property that is more than 3 acres in size |  |  |
| r001 | 166.04151(7)(a)1. | scope | zoning_classes | commercial | none |  | 0.81 | review first (scope rule), not_consumed_by_engine | any area zoned for commercial, industrial, or mixed use |  |  |
| r002 | 166.04151(7)(a)1. | scope | zoning_classes | industrial | none |  | 0.81 | review first (scope rule), not_consumed_by_engine | any area zoned for commercial, industrial, or mixed use |  |  |
| r003 | 166.04151(7)(a)1. | scope | zoning_classes | mixed_use | none |  | 0.81 | review first (scope rule), not_consumed_by_engine | any area zoned for commercial, industrial, or mixed use |  |  |
| r014 | 125.01055(7)(a)1. | scope | zoning_classes | commercial | none |  | 0.81 | review first (scope rule), not_consumed_by_engine | any area zoned for commercial, industrial, or mixed use |  |  |
| r015 | 125.01055(7)(a)1. | scope | zoning_classes | industrial | none |  | 0.81 | review first (scope rule), not_consumed_by_engine | any area zoned for commercial, industrial, or mixed use |  |  |
| r016 | 125.01055(7)(a)1. | scope | zoning_classes | mixed_use | none |  | 0.81 | review first (scope rule), not_consumed_by_engine | any area zoned for commercial, industrial, or mixed use |  |  |
| r006 | 166.04151(7)(a)2. | parameter | max_separation_feet | 15 | feet |  | 0.81 | review first (threshold), not_consumed_by_engine | separated by no more than 15 feet of land |  |  |
| r019 | 125.01055(7)(a)2. | parameter | max_separation_feet | 15 | feet |  | 0.81 | review first (threshold), not_consumed_by_engine | separated by no more than 15 feet of land |  |  |
| r007 | 166.04151(7)(d)1. | parameter | height_max_stories | 3 | stories |  | 0.9 | review first (threshold) | or three stories, whichever is higher |  |  |
| r020 | 125.01055(7)(d)1. | parameter | height_max_stories | 3 | stories |  | 0.9 | review first (threshold) | or three stories, whichever is higher |  |  |
| r008 | 166.04151(7)(d)1. | parameter | transit_distance_m | 1609.34 | m |  | 0.5 | review first (threshold), value_not_in_quote, short_quote | within 1 mile |  |  |
| r021 | 125.01055(7)(d)1. | parameter | transit_distance_m | 1609.34 | m |  | 0.5 | review first (threshold), value_not_in_quote, short_quote | within 1 mile | Assuming 1 mile equals 1609.34 meters |  |
| r009 | 166.04151(7)(d)3. | parameter | transit_distance_m | 1219.2 | m |  | 0.5 | review first (threshold), value_not_in_quote | within three-fourths of a mile |  |  |
| r010 | 166.04151(7)(e)1. | parameter | distance_to_military_installation_m | 402 | m |  | 0.5 | review first (threshold), value_not_in_quote, not_consumed_by_engine | within one-quarter mile of a military installation |  |  |
| r023 | 125.01055(7)(e)1. | parameter | distance_to_military_installation_m | 402.34 | m |  | 0.5 | review first (threshold), value_not_in_quote, not_consumed_by_engine | within one-quarter mile of a military installation | Conversion from miles to meters |  |
| r022 | 125.01055(7)(e)1. | scope | jurisdiction_level | county | none |  | 0.81 | review first (scope rule), not_consumed_by_engine | Each county shall maintain on its website a policy containing procedures and expectations for administrative approval pursuant to this subsection. |  |  |
| r011 | 166.04151(7)(f)1.a. | parameter | transit_distance_m | 402 | m |  | 0.5 | review first (threshold), value_not_in_quote | within one-quarter mile of a transit stop |  |  |
| r024 | 125.01055(7)(f)1.a. | parameter | transit_distance_m | 402 | m |  | 0.5 | review first (threshold), value_not_in_quote | within one-quarter mile of a transit stop |  |  |
| r012 | 166.04151(7)(f)1.b. | parameter | transit_distance_m | 804.7 | m |  | 0.5 | review first (threshold), value_not_in_quote, short_quote | within one-half mile |  |  |
| r025 | 125.01055(7)(f)1.b. | parameter | transit_distance_m | 804.7 | m |  | 0.5 | review first (threshold), value_not_in_quote, short_quote | within one-half mile |  |  |
| r027 | 125.01055(7)(g) | parameter | commercial_industrial_land_area_pct | 20 | percent |  | 0.81 | review first (threshold), not_consumed_by_engine | less than 20 percent of the land area within such district is designated for commercial or industrial use |  |  |
| r026 | 125.01055(7)(g) | scope | multifamily_development | True | none |  | 0.72 | review first (scope rule), not_consumed_by_engine | proposed multifamily developments in an unincorporated area zoned for commercial or industrial use |  |  |
| r013 | 166.04151(7)(g) | scope | zoning_classes | commercial or industrial | none |  | 0.81 | review first (scope rule), not_consumed_by_engine | areas zoned for commercial or industrial use |  |  |

## Parameter rules (20)

| id | clause | kind | field | value | unit | lookup table | confidence | flags | quote | model note | Your decision (approve / edit to ... / reject because ...) |
|---|---|---|---|---|---|---|---|---|---|---|---|
| r028 | 166.04151(7)(a)1. | parameter | affordability_term_years | 30 | years |  | 0.9 |  | for a period of at least 30 years, are affordable |  |  |
| r056 | 125.01055(7)(a)1. | parameter | affordability_term_years | 30 | years |  | 0.9 |  | for a period of at least 30 years, are affordable |  |  |
| r029 | 166.04151(7)(a)1. | parameter | min_residential_sqft_percent | 65 | percent |  | 0.81 | not_consumed_by_engine | at least 65 percent of the total square footage must be used for residential purposes |  |  |
| r057 | 125.01055(7)(a)1. | parameter | min_residential_sqft_percent | 65 | percent |  | 0.81 | not_consumed_by_engine | at least 65 percent of the total square footage must be used for residential purposes |  |  |
| r061 | 125.01055(7)(c) | parameter | floor_area_ratio_max | 1.5 | ratio |  | 0.81 | not_consumed_by_engine | 150 percent of the highest currently allowed |  |  |
| r034 | 166.04151(7)(d)2. | parameter | height_max_stories | 10 | stories |  | 0.9 |  | not to exceed 10 stories |  |  |
| r035 | 166.04151(7)(d)2. | parameter | height_max_stories | 3 | stories |  | 0.9 | short_quote | or three stories |  |  |
| r062 | 125.01055(7)(d)2. | parameter | height_max_stories | 10 | stories |  | 0.9 |  | not to exceed 10 stories |  |  |
| r064 | 125.01055(7)(d)2. | parameter | height_max_stories | 3 | stories |  | 0.9 | short_quote | or three stories |  |  |
| r065 | 125.01055(7)(d)2. | parameter | height_multiplier | 1.5 | ratio |  | 0.81 | not_consumed_by_engine | 150 percent of the tallest building |  |  |
| r038 | 166.04151(7)(d)2. | parameter | story_height_max_ft | 10 | feet |  | 0.81 | not_consumed_by_engine | A story may not exceed 10 feet in height measured from finished floor to finished floor |  |  |
| r039 | 166.04151(7)(d)2. | parameter | top_plate_height_max_ft | 10 | feet |  | 0.81 | not_consumed_by_engine | The highest story may not exceed 10 feet from finished floor to the top plate |  |  |
| r040 | 166.04151(7)(d)3. | parameter | height_max_stories | 3 | stories |  | 0.9 |  | or three stories, whichever is higher |  |  |
| r067 | 125.01055(7)(d)3. | parameter | height_max_stories | 3 | stories |  | 0.9 |  | or three stories, whichever is higher |  |  |
| r045 | 166.04151(7)(f)2. | parameter | parking_min_per_unit | 0 | spaces per unit |  | 0.5 | value_not_in_quote, short_quote | eliminate parking requirements |  |  |
| r072 | 125.01055(7)(f)2. | parameter | parking_min_per_unit | 0 | spaces per unit |  | 0.5 | value_not_in_quote, short_quote | eliminate parking requirements |  |  |
| r046 | 166.04151(7)(g) | parameter | mixed_use_required | True | none |  | 0.81 | not_consumed_by_engine | the proposed multifamily development is mixed-use residential |  |  |
| r073 | 125.01055(7)(g) | parameter | mixed_use_residential_required | True | none |  | 0.81 | not_consumed_by_engine | such development only if the development is mixed-use residential |  |  |
| r047 | 166.04151(7)(m) | parameter | fee_max_usd | 250000 | USD |  | 0.81 | not_consumed_by_engine | may not exceed $250,000 |  |  |
| r074 | 125.01055(7)(m) | parameter | fee_max_usd | 250000 | USD |  | 0.81 | not_consumed_by_engine | may not exceed $250,000 |  |  |

## Principle rules (3)

| id | clause | kind | field | value | unit | lookup table | confidence | flags | quote | model note | Your decision (approve / edit to ... / reject because ...) |
|---|---|---|---|---|---|---|---|---|---|---|---|
| r032 | 166.04151(7)(c) | principle | floor_area_ratio | 1.5 | ratio | livelocal-max-far | 0.81 | not_consumed_by_engine | 150 percent of the highest currently allowed |  |  |
| r036 | 166.04151(7)(d)2. | principle | height_max_stories |  | stories | livelocal-max-height | 0.8 |  | the highest currently allowed | Ambiguous principle, may refer to local code |  |
| r063 | 125.01055(7)(d)2. | principle | height_max_stories |  | stories | livelocal-max-height | 0.8 |  | the highest currently allowed |  |  |

## Exemption rules (20)

| id | clause | kind | field | value | unit | lookup table | confidence | flags | quote | model note | Your decision (approve / edit to ... / reject because ...) |
|---|---|---|---|---|---|---|---|---|---|---|---|
| r030 | 166.04151(7)(a)1. | exemption | exempt_zoning_change | True | none |  | 0.81 | not_consumed_by_engine | a municipality may not require a proposed multifamily development to obtain a zoning or land use change |  |  |
| r058 | 125.01055(7)(a)1. | exemption | exempt_zoning_change | True | none |  | 0.81 | not_consumed_by_engine | a county may not require a proposed multifamily development to obtain a zoning or land use change |  |  |
| r043 | 166.04151(7)(e)1. | exemption | exempt_military_installation | True | none |  | 0.81 | not_consumed_by_engine | A proposed development located within one-quarter mile of a military installation identified in s. 163.3175(2) may not be administratively approved. |  |  |
| r070 | 125.01055(7)(e)1. | exemption | exempt_military_installation_buffer | True | none |  | 0.81 | not_consumed_by_engine | A proposed development located within one-quarter mile of a military installation identified in s. 163.3175(2) may not be administratively approved. |  |  |
| r044 | 166.04151(7)(e)3. | exemption | exempt_historic | False | none |  | 0.8 |  | on a parcel with a contributing structure or building within a historic district which was listed in the National Register of Historic Places |  |  |
| r071 | 125.01055(7)(e)3. | exemption | exempt_historic | False | none |  | 0.8 |  | on a parcel with a contributing structure or building within a historic district which was listed in the National Register of Historic Places before January 1, 2000, or is on a parcel with a structure or building individually listed in the National Register of Historic Places |  |  |
| r048 | 166.04151(7)(o)1. | exemption | exempt_airport_zone | True | none |  | 0.81 | not_consumed_by_engine | Airport-impacted areas as provided in s. 333.03 |  |  |
| r075 | 125.01055(7)(o)1. | exemption | exempt_airport_zone | True | none |  | 0.81 | not_consumed_by_engine | Airport-impacted areas as provided in s. 333.03 |  |  |
| r049 | 166.04151(7)(o)2. | exemption | exempt_working_waterfront | True | none |  | 0.81 | not_consumed_by_engine | Property defined as recreational and commercial working waterfront in s. 342.201(2)(b) in any area zoned as industrial. |  |  |
| r076 | 125.01055(7)(o)2. | exemption | exempt_working_waterfront | True | none |  | 0.81 | not_consumed_by_engine | Property defined as recreational and commercial working waterfront in s. 342.201(2)(b) in any area zoned as industrial. |  |  |
| r050 | 166.04151(7)(o)3. | exemption | exempt_wekiva_study_area | True | none |  | 0.81 | not_consumed_by_engine | The Wekiva Study Area, as described in s. 369.316. |  |  |
| r077 | 125.01055(7)(o)3. | exemption | exempt_wekiva_study_area | True | none |  | 0.81 | not_consumed_by_engine | The Wekiva Study Area, as described in s. 369.316. |  |  |
| r051 | 166.04151(7)(o)4. | exemption | exempt_everglades_protection_area | True | none |  | 0.81 | not_consumed_by_engine | The Everglades Protection Area, as defined in s. 373.4592(2). |  |  |
| r078 | 125.01055(7)(o)4. | exemption | exempt_everglades_protection_area | True | none |  | 0.81 | not_consumed_by_engine | The Everglades Protection Area, as defined in s. 373.4592(2) |  |  |
| r052 | 166.04151(7)(o)5. | exemption | exempt_open_space | True | none |  | 0.81 | not_consumed_by_engine | open space districts, open space recreation districts, open use estate districts, open use rural districts, and park and open space districts |  |  |
| r079 | 125.01055(7)(o)5. | exemption | exempt_open_space | True | none |  | 0.81 | not_consumed_by_engine | open space districts, open space recreation districts, open use estate districts, open use rural districts, and park and open space districts |  |  |
| r053 | 166.04151(7)(o)6. | exemption | exempt_critical_state_concern | True | none |  | 1.0 |  | Any area of critical state concern, as designated in ss. 380.055, 380.0551, 380.0552, 380.0553, and 380.0555. |  |  |
| r080 | 125.01055(7)(o)6. | exemption | exempt_critical_state_concern | True | none |  | 0.9 |  | Any area of critical state concern, as designated in ss. 380.055, 380.0551, 380.0552, 380.0553, and 380.0555. |  |  |
| r054 | 166.04151(7)(o)7. | exemption | exempt_conservation_easement | True | none |  | 0.81 | not_consumed_by_engine | Any portion of a property encumbered by a recorded conservation easement, as defined in s. 704.06(1). |  |  |
| r081 | 125.01055(7)(o)7. | exemption | exempt_conservation_easement | True | none |  | 0.81 | not_consumed_by_engine | Any portion of a property encumbered by a recorded conservation easement, as defined in s. 704.06(1) |  |  |

## Date rules (12)

| id | clause | kind | field | value | unit | lookup table | confidence | flags | quote | model note | Your decision (approve / edit to ... / reject because ...) |
|---|---|---|---|---|---|---|---|---|---|---|---|
| r031 | 166.04151(7)(a)2. | date | sunset_date | 2030-07-01 | none |  | 0.9 |  | This subparagraph expires July 1, 2030 |  |  |
| r059 | 125.01055(7)(a)2. | date | sunset_date | 2030-07-01 | none |  | 0.9 |  | This subparagraph expires July 1, 2030 |  |  |
| r060 | 125.01055(7)(b) | date | effective_date | 2023-07-01 | none |  | 1.0 | short_quote | July 1, 2023 |  |  |
| r033 | 166.04151(7)(d)1. | date | effective_date | 2023-07-01 | none |  | 0.9 |  | or allowed on July 1, 2023 |  |  |
| r037 | 166.04151(7)(d)2. | date | effective_date | 2023-07-01 | none |  | 0.9 |  | or allowed on July 1, 2023 |  |  |
| r066 | 125.01055(7)(d)2. | date | sunset_date | 2023-07-01 | none |  | 0.9 |  | or allowed on July 1, 2023 |  |  |
| r041 | 166.04151(7)(d)3. | date | effective_date | 2000-01-01 | none |  | 0.9 |  | before January 1, 2000 |  |  |
| r068 | 125.01055(7)(d)3. | date | effective_date | 2000-01-01 | none |  | 0.9 |  | before January 1, 2000 |  |  |
| r042 | 166.04151(7)(d)3. | date | sunset_date | 2023-07-01 | none |  | 0.9 |  | or allowed on July 1, 2023 |  |  |
| r069 | 125.01055(7)(d)3. | date | sunset_date | 2023-07-01 | none |  | 0.9 |  | or allowed on July 1, 2023 |  |  |
| r055 | 166.04151(7)(p) | date | sunset_date | 2033-10-01 | none |  | 1.0 |  | This subsection expires October 1, 2033. |  |  |
| r082 | 125.01055(7)(p) | date | sunset_date | 2033-10-01 | none |  | 1.0 |  | This subsection expires October 1, 2033. |  |  |

## Rejected proposals (26)

The verifier rejected these; they stay in the draft with status `rejected` so you can see them. `quote_not_found`: the quote is not a passage of the clause; `wrong_unit`: the unit is not the registry unit of the field; `wrong_type`: the value type does not fit the field (for example a null value with no lookup table). Approve only by editing a rule to a verbatim quote and the registry unit.

| id | clause | kind | field | value | unit | lookup table | codes | quote | Your decision (approve / edit to ... / reject because ...) |
|---|---|---|---|---|---|---|---|---|---|
| r083 | 166.04151(7)(a)1. | parameter | max_nonresidential_sqft_percent | 10 | percent |  | quote_not_found | the municipality may not require that more than 10 percent of the total square footage of such mixed-use residential projects be used for nonresidential purposes |  |
| r096 | 125.01055(7)(a)1. | parameter | max_nonresidential_sqft_percent | 10 | percent |  | quote_not_found | the county may not require that more than 10 percent of the total square footage of such mixed-use residential projects be used for nonresidential purposes |  |
| r084 | 166.04151(7)(b) | principle | max_density_du_per_acre |  | du per acre | livelocal-max-density | quote_not_found | the highest currently allowed density |  |
| r097 | 125.01055(7)(b) | principle | max_density_du_per_acre |  | du per acre | livelocal-max-density | quote_not_found | the highest currently allowed density |  |
| r099 | 125.01055(7)(c) | exemption | exempt_bonus_variances | True | none |  | quote_not_found | does not include the floor area ratio of any building that has received any bonus, variance, or other special exception |  |
| r098 | 125.01055(7)(c) | principle | floor_area_ratio_max |  | ratio | livelocal-max-far | quote_not_found | the highest currently allowed floor area ratio |  |
| r085 | 166.04151(7)(d)1. | principle | height_max_stories |  | stories | livelocal-max-height | quote_not_found | the highest currently allowed height |  |
| r100 | 125.01055(7)(d)1. | principle | height_max_stories |  | stories | livelocal-max-height | quote_not_found | the highest currently allowed height |  |
| r086 | 166.04151(7)(d)2. | parameter | height_max_stories | 150 | percent of adjacent |  | wrong_unit | 150 percent of the tallest building on any property adjacent to the proposed development |  |
| r087 | 166.04151(7)(d)3. | principle | height_max_stories |  | stories | livelocal-max-height | quote_not_found | the highest currently allowed height for a commercial or residential building located in its jurisdiction |  |
| r101 | 125.01055(7)(d)3. | principle | height_max_stories |  | stories | livelocal-max-height | quote_not_found | the highest currently allowed height for a commercial or residential building |  |
| r102 | 125.01055(7)(d)3. | parameter | transit_distance_m | 0.75 | miles |  | wrong_unit | within three-fourths of a mile |  |
| r088 | 166.04151(7)(e)1. | scope | municipal_land_use |  | none |  | wrong_type | the municipality’s land development regulations for multifamily developments in areas zoned for such use |  |
| r090 | 166.04151(7)(e)3. | parameter | height_max_stories |  | stories |  | wrong_type | provided it does not affect height |  |
| r104 | 125.01055(7)(e)3. | parameter | height_max_stories |  | stories |  | wrong_type | provided it does not affect height, floor area ratio, or density of the proposed development |  |
| r089 | 166.04151(7)(e)3. | scope | local_regulations |  | none |  | wrong_type | comply with local regulations relating to architectural design |  |
| r103 | 125.01055(7)(e)3. | scope | local_regulations |  | none |  | wrong_type | comply with local regulations relating to architectural design |  |
| r091 | 166.04151(7)(e)3. | parameter | max_density_du_per_acre |  | du per acre |  | quote_not_found, wrong_type | provided it does not affect ... density |  |
| r105 | 125.01055(7)(e)3. | parameter | max_density_du_per_acre |  | du per acre |  | wrong_type | provided it does not affect height, floor area ratio, or density of the proposed development |  |
| r092 | 166.04151(7)(f)1. | parameter | parking_min_per_unit | 0.15 | ratio |  | wrong_unit | by 15 percent |  |
| r106 | 125.01055(7)(f)1. | parameter | parking_min_per_unit | 0.15 | ratio |  | wrong_unit | reduce parking requirements by 15 percent |  |
| r094 | 166.04151(7)(f)1.c. | parameter | parking_min_per_unit | 0.15 | ratio |  | quote_not_found, wrong_unit | by 15 percent |  |
| r108 | 125.01055(7)(f)1.c. | parameter | parking_min_per_unit | 0.15 | ratio |  | quote_not_found, wrong_unit | reduce parking requirements by 15 percent |  |
| r093 | 166.04151(7)(f)1.c. | parameter | transit_distance_m | 600 | feet |  | wrong_unit | within 600 feet |  |
| r107 | 125.01055(7)(f)1.c. | parameter | transit_distance_m | 600 | feet |  | wrong_unit | within 600 feet |  |
| r095 | 166.04151(7)(g) | parameter | income_cap_ami_pct | 20 | percent of land area |  | wrong_unit | less than 20 percent of the land area |  |

## Five quotes to spot-check

Open the statute page and find each quote in subsection (7). The five ids are a seeded random sample (seed 20261013) of the pending rules.

- r025 (125.01055(7)(f)1.b.): https://www.flsenate.gov/Laws/Statutes/2026/125.01055
- r042 (166.04151(7)(d)3.): https://www.flsenate.gov/Laws/Statutes/2026/166.04151
- r059 (125.01055(7)(a)2.): https://www.flsenate.gov/Laws/Statutes/2026/125.01055
- r074 (125.01055(7)(m)): https://www.flsenate.gov/Laws/Statutes/2026/125.01055
- r079 (125.01055(7)(o)5.): https://www.flsenate.gov/Laws/Statutes/2026/125.01055

## Max-density lookup status

- File: `rules/livelocal-max-density.yaml`, id `livelocal-max-density`, 10 rows, all Alachua County jurisdictions (the county for unincorporated land plus nine municipalities).
- Coverage line: "10 of 478 Florida jurisdictions coded". Denominator re-verified on 2026-10-04 from opened Census files: 411 places with FUNCSTAT A in https://www2.census.gov/geo/docs/maps-data/data/gazetteer/2025_Gazetteer/2025_gaz_place_12.txt and 67 counties in https://www2.census.gov/geo/docs/reference/codes2020/cou/st12_fl_cou2020.txt .
- Two rows re-opened on 2026-10-04 and their quotes found: Alachua County (Policy 1.3.10, 24 du/ac) and Town of LaCrosse (2.0 du/ac).
- The unit was changed from `du_per_acre` to `du per acre` so it matches the field registry unit of `max_density_du_per_acre`.
- The two density principle rules that name this table (r084, r097) were rejected by the verifier in this draft (question 3).
- Tables `livelocal-max-far` and `livelocal-max-height` do not exist (question 3).
