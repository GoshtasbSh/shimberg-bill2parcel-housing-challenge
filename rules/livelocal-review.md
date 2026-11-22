# Live Local draft rules file: review sheet

This sheet lists every rule in `rules/livelocal.yaml`, the draft compiled from subsection (7) of ss. 166.04151 (municipalities) and 125.01055 (counties), Florida Statutes 2026.
Session 07 made it from the compile log and the draft; the NaviGator-only change (2026-10-13) regenerated it after the recompile with UF NaviGator. Every rule is pending (or rejected by the verifier) and nothing is approved until you answer.
To answer, fill the last column of each row with approve, edit to ... (the new value or field), or reject because ..., and answer the numbered questions below; a builder then applies exactly your decisions.

Compile: `b2p compile` on `engine/tests/fixtures/compiler/statutes/166.04151-2026.html` and `125.01055-2026.html` with `--subsection 7`, provider `navigator` (UF NaviGator, model `gemma-4-31b-it` at api.ai.it.ufl.edu), prompt `extract-v2`, response format mode: json_schema 76 (of 76 clauses), 243 s on 2026-10-13. The answers are committed as recordings in `engine/tests/fixtures/compiler/recordings/livelocal/` (labeled "UF NaviGator gemma-4-31b-it (api.ai.it.ufl.edu), prompt extract-v2"), so `--provider fake --recordings` replays this draft offline. The rule ids are new: they do not match the ids of the earlier drafts (0.1.x, Claude subagent recordings; 0.2.0, UF NaviGator llama-3.3-70b-instruct). gemma-4-31b-it was chosen over llama-3.3-70b-instruct after a Live Local model comparison (docs/reports/session-07.md, NAVIGATOR-ONLY).
Counts: 95 rules in the draft (42 parameter, 9 principle, 19 exemption, 20 scope, 5 date); 91 pending, 4 rejected by the verifier (kept in the draft with `note: rejected: <codes>`, listed at the end).
Values and quotes below are copied from the draft and the statute text; no other figure appears on this sheet except where a source is named.
Citation line numbers (`line_start`, `line_end`) count lines of the text extracted from the HTML fixtures by the compiler, not lines of the statute `.txt` fixtures; to find a cited clause in a `.txt` file, search for its marker or quote instead of its line number.

## V19 WP3: decisions applied and clause ledger (A2-1), for L0b

Session V19 (WP3, 2026-11-15) applied the D-1.27 edits, the L0a TEAM NOTEs (panel/run-2026-10-29-v3/L0a-LEAD-REVIEW-20261115.md, LEAD DECISION; X5 back-dating dropped per lead decision W1-10) and the (7)(a) land scope with `tools/v19_livelocal_edits.py` (livelocal.yaml 0.4.0, then the L0b edits and approval, 0.5.0). This section supersedes the counts and the open questions above; the rows below them describe draft 0.3.0.

Counts (from rule statuses in rules/livelocal.yaml 0.5.0, after L0b): 128 rules (95 compiled, 33 added in review: 27 in WP3, 6 in L0b); **113 approved** by the project lead (L0b LEAD DECISION delegated by the team lead, STATUS.md row "L0b (livelocal.yaml)", main c07c711, 2026-11-15T09:49:08-05:00), 15 rejected by the reviewer (L0a: r007, r013, r017, r021, r022, r024, r027, r048, r050, r051, r082, r083; D-1.27 duplicates: r047, r081 (parking 0 everywhere), r049 (duplicate of r011)), 0 pending, 0 rejected by the verifier (r092 to r095 revived with the right field and unit). Every rule carries `jurisdiction_kind` (city or unincorporated county); every rule except dates and the public and religious land rules (eligible "regardless of the underlying zoning") is narrowed to zoning classes commercial, industrial and mixed ((7)(a)); the working-waterfront exemptions keep industrial. L0b edits: the historic listing date 2000-01-01 (r123, r124), the (d)1. 1 mile and (d)3. 0.75 mile lookup radii (r125 to r128; the height table is NOT FOUND, so recorded, not applied), no zoning narrowing on r098 to r103, stale draft notes on r004 and r092 to r095 refreshed.

Clause ledger (rules/livelocal-clause-ledger.md, regenerated from an offline replay after L0b): **28 of 76 clauses modelled** (an approved rule on a field the engine reads cites it; each still needs a human check that its rules capture the whole clause). 12 of the 28 are wired but lack input data for at least one rule, and the ledger says "modelled by r0xx, data NOT FOUND: ..." there: the height table livelocal-max-height (r035, r068), the 2023-07-01 density vintage (r033, r066; the current value is used), the parcel columns available_parking_dist_m (r008, r095) and in_tod_area (r009, r011, r023, r026), and the set-aside utility allowance (r002, r015; 0 is used, the upper bound of the cap rent). 34 clauses are not modelled with rules: their approved rules sit on fields the engine does not read (FAR, demolition and bonus approval, design rules, the (g) land-share condition, the (n) definitions, the (o) exemptions other than (o)6., the assemblage and open-space dates) or every rule was rejected ((k), (m)). 14 clauses have no rule proposed (human check): (f)3. in both sections (the hub definition, encoded by D-1.29 in b2p.transit_classes), (i) (general compliance with other law), (j)1. (permissive bonus), (l) (court priority for civil actions), (n) and (o) (lead-in text), (n)4. (the planned unit development definition: no engine zoning class). The clauses of r008, r009 and r011 are modelled (approved registry fields), never "not consumed by the engine". The 48 du/ac Alachua sensitivity (Q1) is CARRYOVER V27a (lead decision W3-2).

Answers applied (L0a numbered questions):
1. Alachua density: 24 du/ac stays primary; 48 du/ac is a flagged sensitivity (not built: the run setting is CARRYOVER V27a). Counsel O1 open.
2. Ten-foot story: r040 `story_max_height_ft` 10 ft, read as ACSC-only (design choice), not consumed. Counsel O2 open.
3. One height table `livelocal-max-height` for every height principle (r035, r068 op reference; r037, r070, r042, r075 optional caps); the table does not exist (NOT FOUND), so these rules are listed, not applied; radius not modelled (lead decision W2-3).
4. `source.sunset_date` 2033-10-01; r032/r065 `assemblage_rule_expiration_date`; r057 (and its new county twin) `open_space_ldr_in_existence_before_date`.
5. Gold spot-check ticks stay the team lead's; until then the gold reads "agent-labeled, lead-agent checked" (O8).
6. Twin names: r008/r095 `parking_reduction_available_parking_distance_ft` 600 ft; r010/r025 `mixed_use_only_below_commercial_industrial_land_share` kind scope; r004/r078 `exempt_admin_approval_military_distance_mi` 0.25 mi (removes administrative approval only; not modelled); r009/r023 `parking_eliminated_tod_mixed_use`; (o)3.-(o)5. `exempt_wekiva_study_area`, `exempt_everglades_protection_area`, `exempt_open_space_districts`; only (o)6. keeps `exempt_critical_state_concern`.
7. `mixed_use_min_residential_share` 0.65 and `mixed_use_max_required_nonresidential_share` 0.1.
8. The six 3-story rules are floors (`op: at_least` on height_max_stories, lead decision W1-7); r039/r072 `height_adjacent_sf_cap_stories` 10 (optional cap, never general).
9. Added (not modelled, no engine zoning class): `eligible_public_owned_land`, `religious_site_min_acres` 3 (strict "more than"), `religious_worship_min_years` 10; also X5 `far_includes_lot_coverage`, the (n) definitions (by-right zoning counts, farms and residential recreation not commercial, industrial or mixed use), the city twin of r016 and the county twin of r012.

## Questions for you

The policy questions below (1, 2, 4, 8, 9 and the dates in 4) are also written for housing-policy experts, with full statute quotes and four more questions (floor area ratio, height within 1 mile, affordability band, planned unit developments), in `docs/defaults-review.md` section 17. Every rule id below is an id of this draft (0.3.0, UF NaviGator gemma-4-31b-it); the ids of the earlier drafts (0.1.x and 0.2.0) no longer exist.

1. Alachua County maximum density, 24 or 48 du/ac. The lookup row for unincorporated Alachua County (`rules/livelocal-max-density.yaml`) uses 24 from Policy 1.3.10 (High Density Residential, 14 to 24 dwelling units per acre). Policy 1.7.5.2 on the same page (https://growth-management.alachuacounty.us/compplan/futurelanduse, opened 2026-10-04) reads: "The maximum allowable density within the Village Center is forty-eight (48) units per acre." Is the Transit Oriented Development Village Center maximum a base allowance (use 48) or a bonus or special exception that the statute excludes (keep 24)? The table keeps 24 until you rule.
2. Ten-foot story limit in 166.04151(7)(d)2. (rule r040 `story_height_max` 10 feet; this draft has no separate rule for the top-plate sentence). The gold labeler (note 11 of `engine/tests/fixtures/compiler/gold/livelocal.gold.yaml`) found it unclear whether "A story may not exceed 10 feet in height measured from finished floor to finished floor, including space for mechanical equipment." applies only to a development inside an area of critical state concern (the sentence before it) or to every story under (7)(d)2. Which reading do you want: limit only inside an area of critical state concern, or limit on every story in a height-restricted development under (7)(d)2.? The county twin 125.01055(7)(d)2. has no story definition.
3. Missing lookup tables. Only `livelocal-max-density` exists. The density principle rules r033 (166.04151(7)(b)) and r066 (125.01055(7)(b)) point at it. The other names in the draft have no table yet: `livelocal-max-far` (r034 and r067, parameter `floor_area_ratio` 1.5), `livelocal-highest-allowed-height` (principles r035, r042, r068, r075, the (d)1. and (d)3. height), `livelocal-max-height` (principle r070, county (d)2.), `livelocal-adjacent-building-height` (r073, `height_multiplier` 1.5) and `livelocal-tallest-adjacent-building` (rejected r092). The model also gave the city (d)2. height principle r037 (`height_max_stories`) the table `livelocal-max-density`, which looks wrong for a height rule; its county twin r070 names `livelocal-max-height`. Approve the rules without a table as placeholders, or reject them for now? Should r037 be edited to the height table, and should one height table name replace `livelocal-highest-allowed-height` and `livelocal-max-height`?
4. Sunset date. Paragraph (p) of both sections reads "This subsection expires October 1, 2033." (rules r060 and r091). The compiler set `source.sunset_date` to 2033-10-01; it was cleared to empty in the draft because the plan sets it only after you confirm. Should `source.sunset_date` be 2033-10-01? Note also that 166.04151(7)(a)2. and 125.01055(7)(a)2. say "This subparagraph expires July 1, 2030." (the assemblage rule only); the compiler proposed that as `sunset_date` too (rules r032 and r065), which conflicts with (p). Edit those two rules to a subparagraph-level field, or reject them? New in this draft: r057 stores "July 1, 2026" from 166.04151(7)(o)5. as `effective_date` 2026-07-01; it is the date before which the open-space regulations must exist, not an effective date. Reject r057, or edit it to a reference-date field?
5. Gold spot-check. Please tick the ten items in `engine/tests/fixtures/compiler/gold/livelocal-spotcheck.md` (scope, two thresholds, the density and height principles, approval by right, transit distance, the under-20-percent carve-out, the working waterfront exemption, and the 2033 sunset). The report labels the gold as "agent-labeled, user spot-checked" only after you do.
6. Field names for city and county twins. The earlier pairs are now: 600-foot parking distance r008 `parking_reduction_distance` 600 feet (city, pending) against r095 `transit_distance_m` 600 feet (county, rejected `wrong_unit`); 20 percent land share r010 and r025 share the field `commercial_industrial_land_share` 0.2 but r010 is kind scope and r025 kind parameter. Other twins with different names or kinds: (e)1. military buffer r004 (city, scope `transit_distance_m` 402.336 m, a converted distance) against r078 (county, exemption `exempt_military_installation_buffer`); (k) r013 `municipality` against r027 `jurisdiction_level`; (f)2. r009 `transit_oriented_development` against r021, r022 and r023 (`jurisdiction_level`, `land_use`, `area_type`). Also the model used `exempt_critical_state_concern` for four different exemptions in each section ((o)3. Wekiva r054/r086, (o)4. Everglades r055/r087, (o)5. open-space regulations r056/r088, (o)6. critical state concern r058/r089); only (o)6. is that exemption. Pick one field name (and kind) for each pair, and a separate exemption name for (o)3. to (o)5., or keep the draft as is?
7. Field name for the residential share. r030 and r063 use `residential_sqft_share` 0.65 ratio (the nonresidential cap r031 and r064 `nonresidential_sqft_share` 0.1 ratio). The share unit question of the earlier drafts no longer applies: every share in this draft and in `scope.thresholds` is already a ratio (`affordability_share` 0.4, `commercial_industrial_land_share` 0.2). The gold labels name the residential field `mixed_use_min_residential_share`. Proposed edit: rename r030 and r063 to `mixed_use_min_residential_share`. Accept, or keep the draft name?
8. Height floor stored as a height cap. r036 (166.04151(7)(d)1.) and r069 (125.01055(7)(d)1.) quote "three stories", which the statute uses as a floor (the local government may not restrict height below it, "or three stories, whichever is higher"); r038 and r071 ((d)2.) and r043 and r076 ((d)3.) do the same. r039 (166.04151(7)(d)2.) and r072 (125.01055(7)(d)2.) "not to exceed 10 stories" cap an optional local restriction. All eight use the engine field `height_max_stories`. The gold labels name the floor `height_min_stories`. If approved as drafted, the engine reads them as caps: on an approved copy of the 0.1.1 draft (the same field and value 3) run on the Alachua sample in the 2026-10-11 re-check, mixed-use classes dropped from 6 to 3 stories (5,950 parcels) and industrial from 5 to 3 (1,663); that run was not repeated on this draft. Proposed edit: rename the six 3-story rules to `height_min_stories` (not yet read by the engine, so no effect until an engine session consumes it) and r039 and r072 to a field for the optional restriction cap, or reject them. Which do you want?
9. Strict versus inclusive threshold. This question no longer applies to this draft: no rule stores the "more than 3 acres in size" test for religious-institution property (r002's model note mentions religious institutions, but its value is the 40 percent affordability share). Should a builder add that eligibility rule after review (from the quote "on property that is more than 3 acres in size and owned by a religious institution"), or leave it out?

## Warnings

- `sunset_applies_to_subsection`
- `value_conflict approval_by_right: ['False', 'True']`
- `value_conflict sunset_date: ['2030-07-01', '2033-10-01']`
- `value_conflict height_max_stories: ['10', '3', 'None']`
- `threshold_conflict transit_distance_m: ['402.336', '804.67']; first one kept`
- `value_conflict transit_oriented_development: ['True', 'mixed-use residential', 'transit-oriented development or area']`
- `value_conflict land_use: ['commercial or industrial', 'mixed-use residential', 'mixed-use residential development']`
- step flag: `not_consumed_by_engine: 38`
- step flag: `review_first: 28`
- step flag: `short_quote: 17`
- step flag: `value_not_in_quote: 8`
- step attach_quotes: 0 quotes not found in their clause
- No `struck_text_undetectable` warning and no `struck_text_possible` flag: the inputs are statute pages, not a PDF bill.

## REVIEW FIRST: scope and threshold rules

Provisional `scope.thresholds` values copied by the compiler from these pending rules (a numeric threshold whose value is not in its quote is not copied). They are rewritten from your approved or edited values after review; a threshold whose rule you reject is removed.

- `affordability_share`: 0.4
- `parking_reduction_distance`: 600
- `commercial_industrial_land_share`: 0.2
- `parcel_separation_max`: 15

| id | clause | kind | field | value | unit | lookup table | confidence | flags | quote | model note | Your decision (approve / edit to ... / reject because ...) |
|---|---|---|---|---|---|---|---|---|---|---|---|
| r002 | 166.04151(7)(a)1. | parameter | affordability_share | 0.4 | ratio |  | 1.0 | review first (threshold) | at least 40 percent of the residential units in a proposed multifamily development are rental units | Applies to specific property types including those owned by religious institutions meeting criteria. |  |
| r015 | 125.01055(7)(a)1. | parameter | affordability_share | 0.4 | ratio |  | 0.9 | review first (threshold) | at least 40 percent of the residential units in a proposed multifamily development are rental units |  |  |
| r001 | 166.04151(7)(a)1. | scope | allowable_uses | multifamily and mixed-use residential | none |  | 0.9 | review first (scope rule), not_consumed_by_engine | A municipality must authorize multifamily and mixed-use residential as allowable uses in any area zoned for commercial, industrial, or mixed use |  |  |
| r014 | 125.01055(7)(a)1. | scope | allowable_uses | multifamily and mixed-use residential | none |  | 0.81 | review first (scope rule), not_consumed_by_engine | authorize multifamily and mixed-use residential as allowable uses in any area zoned for commercial, industrial, or mixed use |  |  |
| r016 | 125.01055(7)(a)2. | parameter | parcel_separation_max | 15 | feet |  | 0.81 | review first (threshold), not_consumed_by_engine | separated by no more than 15 feet of land |  |  |
| r017 | 125.01055(7)(d)1. | scope | jurisdiction | county | none |  | 0.9 | review first (scope rule), not_consumed_by_engine, short_quote | A county |  |  |
| r003 | 166.04151(7)(d)2. | scope | adjacent_single_family_development | at least 25 contiguous single-family homes | none |  | 0.81 | review first (scope rule), not_consumed_by_engine | within a single-family residential development with at least 25 contiguous single-family homes | Condition for the municipality to restrict height. |  |
| r018 | 125.01055(7)(d)2. | scope | adjacent_single_family_development | at least 25 contiguous single-family homes | none |  | 0.9 | review first (scope rule), not_consumed_by_engine | within a single-family residential development with at least 25 contiguous single-family homes | Condition for the county to restrict height. |  |
| r004 | 166.04151(7)(e)1. | scope | transit_distance_m | 402.336 | m |  | 0.5 | review first (scope rule), value_not_in_quote | within one-quarter mile of a military installation | One-quarter mile converted to meters |  |
| r005 | 166.04151(7)(f)1.a. | scope | transit_distance_m | 402.336 | m |  | 0.5 | review first (scope rule), value_not_in_quote | within one-quarter mile of a transit stop | Converted one-quarter mile to meters |  |
| r019 | 125.01055(7)(f)1.a. | parameter | transit_distance_m | 402.336 | m |  | 0.5 | review first (threshold), value_not_in_quote, short_quote | one-quarter mile | Converted one-quarter mile to meters |  |
| r006 | 166.04151(7)(f)1.b. | parameter | transit_distance_m | 804.67 | m |  | 0.5 | review first (threshold), value_not_in_quote, short_quote | within one-half mile | Converted one-half mile to meters |  |
| r020 | 125.01055(7)(f)1.b. | scope | transit_distance_m | 804.67 | m |  | 0.5 | review first (scope rule), value_not_in_quote | located within one-half mile of a major transportation hub | Converted one-half mile to meters. |  |
| r007 | 166.04151(7)(f)1.b. | scope | transit_hub_proximity | major transportation hub | none |  | 0.9 | review first (scope rule), not_consumed_by_engine | located within one-half mile of a major transportation hub |  |  |
| r008 | 166.04151(7)(f)1.c. | parameter | parking_reduction_distance | 600 | feet |  | 0.9 | review first (threshold), not_consumed_by_engine | within 600 feet of the proposed development |  |  |
| r023 | 125.01055(7)(f)2. | scope | area_type | transit-oriented development or area | none |  | 0.9 | review first (scope rule), not_consumed_by_engine | area recognized by the county as a transit-oriented development or area |  |  |
| r021 | 125.01055(7)(f)2. | scope | jurisdiction_level | county | none |  | 0.9 | review first (scope rule), not_consumed_by_engine, short_quote | A county |  |  |
| r022 | 125.01055(7)(f)2. | scope | land_use | mixed-use residential development | none |  | 0.9 | review first (scope rule), not_consumed_by_engine, short_quote | mixed-use residential development |  |  |
| r009 | 166.04151(7)(f)2. | scope | transit_oriented_development | transit-oriented development or area | none |  | 0.9 | review first (scope rule), not_consumed_by_engine | within an area recognized by the municipality as a transit-oriented development or area |  |  |
| r010 | 166.04151(7)(g) | scope | commercial_industrial_land_share | 0.2 | ratio |  | 0.9 | review first (scope rule), not_consumed_by_engine | less than 20 percent of the land area within its jurisdiction for commercial or industrial use | Condition for the municipality to apply the mixed-use requirement. |  |
| r025 | 125.01055(7)(g) | parameter | commercial_industrial_land_share | 0.2 | ratio |  | 0.9 | review first (threshold), not_consumed_by_engine | less than 20 percent of the land area within such district is designated for commercial or industrial use |  |  |
| r024 | 125.01055(7)(g) | scope | land_use | commercial or industrial | none |  | 0.9 | review first (scope rule), not_consumed_by_engine | zoned for commercial or industrial use |  |  |
| r011 | 166.04151(7)(h) | scope | transit_oriented_development | True | none |  | 0.9 | review first (scope rule), not_consumed_by_engine | located within a transit-oriented development or area |  |  |
| r026 | 125.01055(7)(h) | scope | transit_oriented_development | mixed-use residential | none |  | 0.9 | review first (scope rule), not_consumed_by_engine | located within a transit-oriented development or area, as recognized by the county, must be mixed-use residential |  |  |
| r012 | 166.04151(7)(j)2. | scope | approval_by_right | True | none |  | 0.9 | review first (scope rule) | the bonus must be administratively approved by the municipality and no further action by the governing body of the municipality is required | Applies to the administrative approval of density, height, or floor area ratio bonuses. |  |
| r027 | 125.01055(7)(k) | scope | jurisdiction_level | county | none |  | 0.9 | review first (scope rule), not_consumed_by_engine | a county may allow |  |  |
| r013 | 166.04151(7)(k) | scope | municipality | municipality | none |  | 0.81 | review first (scope rule), not_consumed_by_engine | a municipality may allow |  |  |

## Parameter rules (32)

| id | clause | kind | field | value | unit | lookup table | confidence | flags | quote | model note | Your decision (approve / edit to ... / reject because ...) |
|---|---|---|---|---|---|---|---|---|---|---|---|
| r028 | 166.04151(7)(a)1. | parameter | affordability_term_years | 30 | years |  | 1.0 |  | for a period of at least 30 years |  |  |
| r061 | 125.01055(7)(a)1. | parameter | affordability_term_years | 30 | years |  | 0.9 |  | for a period of at least 30 years |  |  |
| r029 | 166.04151(7)(a)1. | parameter | approval_by_right | True | none |  | 1.0 |  | a municipality may not require a proposed multifamily development to obtain a zoning or land use change, special exception, conditional use approval, variance, transfer of density or development units, amendment to a development of regional impact, amendment to a municipal charter, or comprehensive plan amendment |  |  |
| r062 | 125.01055(7)(a)1. | parameter | approval_by_right | True | none |  | 0.9 |  | a county may not require a proposed multifamily development to obtain a zoning or land use change, special exception, conditional use approval, variance, transfer of density or development units, amendment to a development of regional impact, or comprehensive plan amendment |  |  |
| r031 | 166.04151(7)(a)1. | parameter | nonresidential_sqft_share | 0.1 | ratio |  | 0.9 | not_consumed_by_engine | not require that more than 10 percent of the total square footage of such mixed-use residential projects be used for nonresidential purposes |  |  |
| r064 | 125.01055(7)(a)1. | parameter | nonresidential_sqft_share | 0.1 | ratio |  | 0.81 | not_consumed_by_engine | not require that more than 10 percent of the total square footage of such mixed-use residential projects be used for nonresidential purposes |  |  |
| r030 | 166.04151(7)(a)1. | parameter | residential_sqft_share | 0.65 | ratio |  | 0.9 | not_consumed_by_engine | at least 65 percent of the total square footage must be used for residential purposes |  |  |
| r063 | 125.01055(7)(a)1. | parameter | residential_sqft_share | 0.65 | ratio |  | 0.81 | not_consumed_by_engine | at least 65 percent of the total square footage must be used for residential purposes |  |  |
| r034 | 166.04151(7)(c) | parameter | floor_area_ratio | 1.5 | ratio | livelocal-max-far | 0.81 | not_consumed_by_engine | 150 percent of the highest currently allowed | The rule prohibits restricting the FAR below this multiplier of the highest currently allowed FAR. |  |
| r067 | 125.01055(7)(c) | parameter | floor_area_ratio | 1.5 | ratio | livelocal-max-far | 0.81 | not_consumed_by_engine | 150 percent of the highest currently allowed | The rule prevents restriction below 150% of the highest currently allowed FAR. |  |
| r036 | 166.04151(7)(d)1. | parameter | height_max_stories | 3 | stories |  | 1.0 | short_quote | three stories |  |  |
| r069 | 125.01055(7)(d)1. | parameter | height_max_stories | 3 | stories |  | 1.0 | short_quote | three stories | Minimum height floor regardless of comparable buildings. |  |
| r038 | 166.04151(7)(d)2. | parameter | height_max_stories | 3 | stories |  | 0.9 | short_quote | three stories |  |  |
| r039 | 166.04151(7)(d)2. | parameter | height_max_stories | 10 | stories |  | 0.9 |  | not to exceed 10 stories |  |  |
| r071 | 125.01055(7)(d)2. | parameter | height_max_stories | 3 | stories |  | 1.0 | short_quote | three stories |  |  |
| r072 | 125.01055(7)(d)2. | parameter | height_max_stories | 10 | stories |  | 1.0 |  | not to exceed 10 stories | Absolute maximum cap. |  |
| r073 | 125.01055(7)(d)2. | parameter | height_multiplier | 1.5 | ratio | livelocal-adjacent-building-height | 0.9 | not_consumed_by_engine | 150 percent of the tallest building on any property adjacent to the proposed development |  |  |
| r040 | 166.04151(7)(d)2. | parameter | story_height_max | 10 | feet |  | 0.81 | not_consumed_by_engine | A story may not exceed 10 feet in height |  |  |
| r043 | 166.04151(7)(d)3. | parameter | height_max_stories | 3 | stories |  | 1.0 | short_quote | three stories | Alternative height limit if higher than the local jurisdiction's allowed height. |  |
| r076 | 125.01055(7)(d)3. | parameter | height_max_stories | 3 | stories |  | 1.0 | short_quote | three stories |  |  |
| r044 | 166.04151(7)(e)1. | parameter | approval_by_right | True | none |  | 0.9 |  | must be administratively approved without further action by the governing body of the municipality or any quasi-judicial or administrative board or reviewing body | Conditional on satisfying land development regulations and comprehensive plan consistency, excluding density, FAR, height, and land use. |  |
| r077 | 125.01055(7)(e)1. | parameter | approval_by_right | True | none |  | 0.9 |  | must be administratively approved without further action by the board of county commissioners or any quasi-judicial or administrative board or reviewing body | Applies if development satisfies land development regulations and is consistent with the comprehensive plan, except for density, FAR, height, and land use. |  |
| r045 | 166.04151(7)(e)2. | parameter | approval_by_right | True | none |  | 0.9 |  | The municipality must administratively approve the demolition of an existing structure associated with a proposed development under this subsection, without further action by the governing body of the municipality or any quasi-judicial or administrative board or reviewing body |  |  |
| r079 | 125.01055(7)(e)2. | parameter | approval_by_right | True | none |  | 0.9 |  | The county must administratively approve the demolition of an existing structure associated with a proposed development under this subsection | Applies to demolition of existing structures associated with proposed developments. |  |
| r047 | 166.04151(7)(f)2. | parameter | parking_min_per_unit | 0 | spaces per unit |  | 0.5 | value_not_in_quote, short_quote | eliminate parking requirements | Applies to mixed-use residential development in transit-oriented development areas. |  |
| r081 | 125.01055(7)(f)2. | parameter | parking_min_per_unit | 0 | spaces per unit |  | 0.5 | value_not_in_quote, short_quote | eliminate parking requirements | Eliminating requirements is interpreted as setting the minimum to 0. |  |
| r048 | 166.04151(7)(g) | parameter | approval_by_right | False | none |  | 0.9 |  | must authorize a proposed multifamily development as provided in this subsection in areas zoned for commercial or industrial use only if the proposed multifamily development is mixed-use residential | Authorization is conditional upon the development being mixed-use residential. |  |
| r082 | 125.01055(7)(g) | parameter | approval_by_right | False | none |  | 0.9 |  | a county must authorize, as provided in this subsection, such development only if the development is mixed-use residential |  |  |
| r049 | 166.04151(7)(h) | parameter | land_use | mixed-use residential | none |  | 0.9 | not_consumed_by_engine | must be mixed-use residential |  |  |
| r050 | 166.04151(7)(k) | parameter | adjacent_parcel_inclusion | True | none |  | 0.81 | not_consumed_by_engine | may allow an adjacent parcel of land to be included within a proposed multifamily development |  |  |
| r051 | 166.04151(7)(m) | parameter | attorney_fees_max_usd | 250000 | USD |  | 0.9 | not_consumed_by_engine | may not exceed $250,000 |  |  |
| r083 | 125.01055(7)(m) | parameter | attorney_fees_max_usd | 250000 | USD |  | 0.9 | not_consumed_by_engine | may not exceed $250,000 |  |  |

## Principle rules (8)

| id | clause | kind | field | value | unit | lookup table | confidence | flags | quote | model note | Your decision (approve / edit to ... / reject because ...) |
|---|---|---|---|---|---|---|---|---|---|---|---|
| r033 | 166.04151(7)(b) | principle | max_density_du_per_acre |  | du per acre | livelocal-max-density | 0.9 |  | highest currently allowed, or allowed on July 1, 2023, density on any land in the municipality where residential development is allowed | The rule refers to the least restrictive density between the current and July 1, 2023 values. |  |
| r066 | 125.01055(7)(b) | principle | max_density_du_per_acre |  | du per acre | livelocal-max-density | 0.9 |  | highest currently allowed, or allowed on July 1, 2023, density on any unincorporated land in the county where residential development is allowed | The rule applies to the least restrictive density between the current and July 1, 2023 levels. |  |
| r035 | 166.04151(7)(d)1. | principle | height_max_stories |  | stories | livelocal-highest-allowed-height | 1.0 |  | highest currently allowed, or allowed on July 1, 2023, height for a commercial or residential building located in its jurisdiction within 1 mile of the proposed development |  |  |
| r068 | 125.01055(7)(d)1. | principle | height_max_stories |  | stories | livelocal-highest-allowed-height | 0.9 |  | highest currently allowed, or allowed on July 1, 2023, height for a commercial or residential building located in its jurisdiction within 1 mile of the proposed development | Refers to the highest allowed height within 1 mile. |  |
| r037 | 166.04151(7)(d)2. | principle | height_max_stories |  | stories | livelocal-max-density | 0.9 |  | the highest currently allowed |  |  |
| r070 | 125.01055(7)(d)2. | principle | height_max_stories |  | stories | livelocal-max-height | 1.0 |  | the highest currently allowed |  |  |
| r042 | 166.04151(7)(d)3. | principle | height_max_stories |  | stories | livelocal-highest-allowed-height | 0.8 |  | highest currently allowed, or allowed on July 1, 2023, height for a commercial or residential building located in its jurisdiction within three-fourths of a mile of the proposed development | Reference to the highest allowed height in the jurisdiction within a specific radius. |  |
| r075 | 125.01055(7)(d)3. | principle | height_max_stories |  | stories | livelocal-highest-allowed-height | 0.9 |  | the highest currently allowed, or allowed on July 1, 2023, height for a commercial or residential building located in its jurisdiction within three-fourths of a mile of the proposed development |  |  |

## Exemption rules (19)

| id | clause | kind | field | value | unit | lookup table | confidence | flags | quote | model note | Your decision (approve / edit to ... / reject because ...) |
|---|---|---|---|---|---|---|---|---|---|---|---|
| r041 | 166.04151(7)(d)3. | exemption | exempt_historic | True | none |  | 0.9 |  | on a parcel with a contributing structure or building within a historic district which was listed in the National Register of Historic Places before January 1, 2000, or is on a parcel with a structure or building individually listed in the National Register of Historic Places | The clause describes conditions under which the municipality may restrict height, effectively treating these as historic exemptions/restrictions. |  |
| r074 | 125.01055(7)(d)3. | exemption | exempt_historic | True | none |  | 1.0 |  | on a parcel with a contributing structure or building within a historic district which was listed in the National Register of Historic Places before January 1, 2000, or is on a parcel with a structure or building individually listed in the National Register of Historic Places |  |  |
| r078 | 125.01055(7)(e)1. | exemption | exempt_military_installation_buffer | True | none |  | 0.81 | not_consumed_by_engine | A proposed development located within one-quarter mile of a military installation identified in s. 163.3175(2) may not be administratively approved | Exempts developments within 0.25 miles of specific military installations from administrative approval. |  |
| r046 | 166.04151(7)(e)3. | exemption | exempt_historic | True | none |  | 0.9 |  | on a parcel with a contributing structure or building within a historic district which was listed in the National Register of Historic Places before January 1, 2000, or is on a parcel with a structure or building individually listed in the National Register of Historic Places |  |  |
| r080 | 125.01055(7)(e)3. | exemption | exempt_historic | True | none |  | 0.9 |  | on a parcel with a contributing structure or building within a historic district which was listed in the National Register of Historic Places before January 1, 2000, or is on a parcel with a structure or building individually listed in the National Register of Historic Places | The clause describes conditions under which the county may require compliance with architectural design regulations. |  |
| r052 | 166.04151(7)(o)1. | exemption | exempt_airport_zone | True | none |  | 0.9 | not_consumed_by_engine, short_quote | Airport-impacted areas |  |  |
| r084 | 125.01055(7)(o)1. | exemption | exempt_airport_zone | True | none |  | 0.9 | not_consumed_by_engine, short_quote | Airport-impacted areas |  |  |
| r053 | 166.04151(7)(o)2. | exemption | exempt_waterfront_industrial | True | none |  | 0.9 | not_consumed_by_engine | Property defined as recreational and commercial working waterfront in s. 342.201(2)(b) in any area zoned as industrial |  |  |
| r085 | 125.01055(7)(o)2. | exemption | exempt_waterfront_industrial | True | none |  | 0.9 | not_consumed_by_engine | Property defined as recreational and commercial working waterfront in s. 342.201(2)(b) in any area zoned as industrial |  |  |
| r054 | 166.04151(7)(o)3. | exemption | exempt_critical_state_concern | True | none |  | 1.0 |  | The Wekiva Study Area |  |  |
| r086 | 125.01055(7)(o)3. | exemption | exempt_critical_state_concern | True | none |  | 0.9 |  | The Wekiva Study Area | The parent context indicates this is an exception to the subsection. |  |
| r055 | 166.04151(7)(o)4. | exemption | exempt_critical_state_concern | True | none |  | 0.9 |  | The Everglades Protection Area | Exemption based on the parent context stating 'This subsection does not apply to'. |  |
| r087 | 125.01055(7)(o)4. | exemption | exempt_critical_state_concern | True | none |  | 0.9 |  | The Everglades Protection Area | Exemption based on the parent context 'This subsection does not apply to:' |  |
| r056 | 166.04151(7)(o)5. | exemption | exempt_critical_state_concern | True | none |  | 0.8 |  | Areas subject to land development regulations, as defined in s. 163.3164, which are in existence before July 1, 2026, and are intended to retain the open character of land, including, but not limited to, open space districts, open space recreation districts, open use estate districts, open use rural districts, and park and open space districts. | The clause defines areas where the subsection does not apply based on land development regulations intended to retain open character. |  |
| r088 | 125.01055(7)(o)5. | exemption | exempt_critical_state_concern | True | none |  | 0.7 |  | Areas subject to land development regulations, as defined in s. 163.3164, which are in existence before July 1, 2026, and are intended to retain the open character of land | The clause defines areas where the subsection does not apply based on land development regulations intended to retain open character. |  |
| r058 | 166.04151(7)(o)6. | exemption | exempt_critical_state_concern | True | none |  | 1.0 |  | Any area of critical state concern |  |  |
| r089 | 125.01055(7)(o)6. | exemption | exempt_critical_state_concern | True | none |  | 1.0 |  | Any area of critical state concern |  |  |
| r059 | 166.04151(7)(o)7. | exemption | exempt_conservation_easement | True | none |  | 0.9 | not_consumed_by_engine | Any portion of a property encumbered by a recorded conservation easement |  |  |
| r090 | 125.01055(7)(o)7. | exemption | exempt_conservation_easement | True | none |  | 0.9 | not_consumed_by_engine | Any portion of a property encumbered by a recorded conservation easement |  |  |

## Date rules (5)

| id | clause | kind | field | value | unit | lookup table | confidence | flags | quote | model note | Your decision (approve / edit to ... / reject because ...) |
|---|---|---|---|---|---|---|---|---|---|---|---|
| r032 | 166.04151(7)(a)2. | date | sunset_date | 2030-07-01 | none |  | 1.0 |  | expires July 1, 2030 |  |  |
| r065 | 125.01055(7)(a)2. | date | sunset_date | 2030-07-01 | none |  | 1.0 |  | expires July 1, 2030 |  |  |
| r057 | 166.04151(7)(o)5. | date | effective_date | 2026-07-01 | none |  | 0.9 | short_quote | July 1, 2026 |  |  |
| r060 | 166.04151(7)(p) | date | sunset_date | 2033-10-01 | none |  | 1.0 |  | expires October 1, 2033 |  |  |
| r091 | 125.01055(7)(p) | date | sunset_date | 2033-10-01 | none |  | 1.0 |  | expires October 1, 2033 |  |  |

## Rejected proposals (4)

The verifier rejected these; they stay in the draft with status `rejected` so you can see them. `quote_not_found`: the quote is not a passage of the clause; `wrong_unit`: the unit is not the registry unit of the field; `wrong_type`: the value type does not fit the field (for example a null value with no lookup table). Approve only by editing a rule to a verbatim quote and the registry unit.

| id | clause | kind | field | value | unit | lookup table | codes | quote | Your decision (approve / edit to ... / reject because ...) |
|---|---|---|---|---|---|---|---|---|---|
| r092 | 166.04151(7)(d)2. | principle | height_max_stories | 1.5 | ratio | livelocal-tallest-adjacent-building | wrong_type, wrong_unit | 150 percent of the tallest building on any property adjacent to the proposed development |  |
| r093 | 166.04151(7)(f)1. | parameter | parking_min_per_unit | 0.85 | ratio |  | wrong_unit | reduce parking requirements for a proposed development authorized under this subsection by 15 percent |  |
| r094 | 125.01055(7)(f)1. | parameter | parking_min_per_unit | 0.15 | ratio |  | wrong_unit | reduce parking requirements by 15 percent |  |
| r095 | 125.01055(7)(f)1.c. | parameter | transit_distance_m | 600 | feet |  | wrong_unit | within 600 feet |  |

## Five quotes to spot-check

Open the statute page and find each quote in subsection (7). The five ids are a seeded random sample (seed 20261013) of the pending rules.

- r025 (125.01055(7)(g)): https://www.flsenate.gov/Laws/Statutes/2026/125.01055
- r059 (166.04151(7)(o)7.): https://www.flsenate.gov/Laws/Statutes/2026/166.04151
- r074 (125.01055(7)(d)3.): https://www.flsenate.gov/Laws/Statutes/2026/125.01055
- r079 (125.01055(7)(e)2.): https://www.flsenate.gov/Laws/Statutes/2026/125.01055
- r091 (125.01055(7)(p)): https://www.flsenate.gov/Laws/Statutes/2026/125.01055

## Max-density lookup status

- File: `rules/livelocal-max-density.yaml`, id `livelocal-max-density`, 10 rows, all Alachua County jurisdictions (the county for unincorporated land plus nine municipalities).
- Coverage line: "10 of 478 Florida jurisdictions coded". Denominator re-verified on 2026-10-04 from opened Census files: 411 places with FUNCSTAT A in https://www2.census.gov/geo/docs/maps-data/data/gazetteer/2025_Gazetteer/2025_gaz_place_12.txt and 67 counties in https://www2.census.gov/geo/docs/reference/codes2020/cou/st12_fl_cou2020.txt .
- Two rows re-opened on 2026-10-04 and their quotes found: Alachua County (Policy 1.3.10, 24 du/ac) and Town of LaCrosse (2.0 du/ac).
- The unit was changed from `du_per_acre` to `du per acre` so it matches the field registry unit of `max_density_du_per_acre`.
- The density principle rules r033 and r066 name this table and are pending; r037 (a height rule) also names it (question 3).
- Tables `livelocal-max-far`, `livelocal-highest-allowed-height`, `livelocal-max-height`, `livelocal-adjacent-building-height` and `livelocal-tallest-adjacent-building` do not exist (question 3).
