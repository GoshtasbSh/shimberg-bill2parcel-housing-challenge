# Session V11e-fix report: review-table fixes

This report records the V11e-fix work (branch v3/V11e-fix from main b0547057, worktree worktrees/V11e-fix), done on the lead decision "review-table fixes" of 2026-11-16 (delegated; the team lead may override). All numbers are real Alachua (CO_NO 11) on the repaired store worktrees/V27-scratch/data, unless named synthetic. The TEAM LEAD REVIEW table in session-V11e.md carries the updated rows.

## DONE
1. Gainesville residential lot coverage (item 1). Read on Municode 2026-11-16 (no CAPTCHA): Sec. 30-4.17 Table V-5 (columns SF, RC, MH, RMF-5, RMF-6, RMF-7, RMF-8) has one coverage row, "Nonresidential building coverage 50% 50% 50% 50% 50% 50% 50%"; a code-wide search for "building coverage" finds only nonresidential rows (Sec. 30-4.13, 30-4.17, 30-4.20) and the Sec. 30-2.1 intensity definition. No residential coverage exists in the Gainesville LDC, so the seven Gainesville residential rows keep coverage "none", now labelled INTERPRETATION in rules.yaml. Sensitivity at the code's only coverage number (50%, applied to every Gainesville residential row): ADU eligible today 46,392 both ways (coverage is known either way; the 10,065 of the session start was coverage NOT FOUND, which made ADUs missing); ADU fits today 45,475 -> 45,092 (bill 46,262 -> 45,879); single_family_detached fits 1,911 -> 1,907; every other eligible, fits and feasible count is equal. The ADU jump 10,065 -> 46,392 came from the single-family coverage-none rows (Gainesville SF among them), not from RMF-8.
2. For-sale builder margin (item 2). One rule for every cost stack: the BPS valuation is read as excluding builder profit, as in the V11e 5+ class check. builder_margin_for_sale = profit 11.0 / (construction 64.4 + overhead 5.7) = 0.1569 (quoted NAHB 2024 rows only; no 75.2 total). Sensitivities: 0.1708 = 11.0 / 64.4 (BPS read as construction only) and 0 (profit inside BPS, the WP2d reading); rent path 0.15. soft_cost_share_for_sale stays 0.0514. assumptions/fl-2026q3.yaml 1.13.0 -> 1.13.1 (pins in test_assumptions, test_cli, validation/protocol.yaml). Feasible, main b0547057 -> V11e-fix: adu-benchmark today townhouse 120 lots (6,051 units) -> 0, single_family_detached 58 (58 units) -> 0; missing-middle bill townhouse 195 lots (6,420 units) -> 0, single_family_detached 58 -> 0; parking bill 0 -> 0. V21 rebases its draw-side for-sale stack on this value.
3. Newberry A ADU (item 3). Quoted on Municode 2026-11-16: "4.2.4.2. Accessory dwelling units. In the A, RSF, RSF/MH, RMH, PRRD, MU, PRD, and PD zoning districts, located within the Agricultural, Low Density, or Medium Density Residential land use designations a single accessory dwelling unit is allowed as an accessory use to a principal structure, subject to the following standards." ADU stays in Newberry A's permitted options; the full quote and URL are in the rules.yaml note (the land use designation condition is not applied per parcel, as listed in adu_limits not_applied). No count changes.
4. 12 ft per story (item 4). A new TEAM LEAD REVIEW row (estimate, sensitivity): Gainesville Sec. 30-4.8 C pairs "3 stories and 36'" (12 ft) and "4 stories and 60'" (15 ft), not a story-height rule. A full run with story_height_ft.value 12 (baseline rebuilt in a copy) differs from 10 ft in 0 funnel rows and 0 unit counts (heights never bind today).
- Files: assumptions/fl-2026q3.yaml, assumptions/baseline-zoning.yaml and .json (notes only; every value equal to main's, checked), layers/zoning-rules/rules.yaml (notes), engine/tests/test_for_sale_stack.py, test_for_sale_k0.py (the mechanism test pins its own synthetic margin 0), test_assumptions.py, test_cli.py, validation/protocol.yaml, engine/tests/fixtures/v19/base-v11d-outputs.json, engine/tests/fixtures/golden-sample-v14b (hashes and README), docs/reports/v2/session-V11e.md (review rows), this report.

## NOT DONE
- None of the four items. The for-sale draw side stays with V21 (WP2).

## BUGS
- None found. The k0 mechanism test (test_for_sale_k0) assumed the for-sale margin below the rent margin; it now pins a synthetic 0, so it tests the mechanism, not the shipped value.

## BENCH
No engine code changed (assumption value and notes only). Builder A/B, NOT JUDGED (b2p run simulate --counties 11 --draws 1024; main b0547057 in worktrees/V11e-suite vs V11e-fix cb9d1992; alternating, 3 runs each; load 7.4 to 8.5; medians): deterministic and histograms 4.82 vs 5.11 s (one V11e-fix run at 9.24 s under load; others 4.63 and 5.11), draws and simulation 1.30 vs 1.12 s, aggregation and tornado 1.86 vs 1.90 s, total 8.24 vs 8.09 s. Verdict: no regression.

## NUMBERS
In DONE. Store check: main b0547057 on the repaired store reproduces V11e's final funnel exactly (today, adu-benchmark: adu eligible 46,392, fits 45,475, feasible 442; townhouse 120 feasible; single_family_detached 58 feasible; 3,144 lots within 100 ft for Gainesville Sec. 30-4.8).

## CHECKS
- Goldens, proof first: V19, with builder_margin_for_sale set back to 0 every stored hash is equal; at 0.1569 only the 20 for-sale pro forma keys change (_meta.v11e_fix_margin). v14b sample: main and V11e-fix compared row by row: only townhouse residual and breakeven_rent_multiplier change (34 rows per file); funnels, state.json and counties.json equal.
- Store repair (lead approval (a), worktrees/V27-scratch/data only, Alachua only, nothing written to bill2parcel/data, no single download over 100 MB): the store's views pointed at a deleted worktree; fetched the runtime layers below, then b2p data build-store and b2p data verify (data.lock ok, 127 rows). property-insurance is a proposed layer (no fetch). Layers (latest lock entry each; several were served from the store's content cache, so their fetched_at is older):

| layer | rows | sha256 | fetched_at (UTC) | source URL | local size |
|---|---|---|---|---|---|
| nfip-policies | 2363 | 47f5144297bc22c3d333bd3f91475afbe96b26c798f283b3784bc3aaff353ad3 | 2026-11-16T20:26:28Z | https://www.fema.gov/api/open/v3/NfipPolicies | 0.20 MB |
| oir-premiums | 1 | 056081ce5ef748d8823626c50f05c9e0fb82ce566ab9e91817722d13c6cbc0f8 | 2026-11-15T07:17:01Z | https://floir.gov/docs-sf/default-source/property-and-casualty/stability-unit-reports/july-2026-isu-report.pdf | 0.03 MB |
| rents-acs | 1 | 62a7faf79ec108b68a16fbb20be94b72989a839d4ab277066445f8d41ad2c58b | 2026-11-08T02:29:01Z | https://www2.census.gov/programs-surveys/acs/summary_file/2024/table-based-SF/data/5YRData/acsdt5y2024-b25031.dat | 0.37 MB |
| sdf-dor | 20987 | 0d6a472164e53bb1755d98ec7d6bc56862353cb83eda24fae4e16fdcc5c8d1b5 | 2026-11-09T05:20:51Z | https://floridarevenue.com/property/dataportal/Documents/PTO%20Data%20Portal/Tax%20Roll%20Data%20Files/SDF | 4.04 MB |
| transit-ntad | 979 | 53f7289380f18128453376a86b4943da21c91258ac065be3d8e865bf948e0538 | 2026-11-09T00:35:14Z | https://services.arcgis.com/xOi1kZaI0eWDREZv/arcgis/rest/services/NTAD_National_Transit_Map_Stops/FeatureServer/0/query | 1.73 MB |
| zoning-rules | 2076 | d87208743522e99fdabbcf6ad39cb967fa5b36bc4e2fd0daa0ccfb63990da7d6 | 2026-11-16T20:25:21Z | https://github.com/GoshtasbSh/shimberg-bill2parcel-housing-challenge/blob/main/layers/zoning-rules/rules.yaml | 1.29 MB |

- Checker fixes (checker PASS, 0 bugs): two new tests pin adu in the Newberry A use list, test_newberry_a_permits_an_adu_with_the_sec_4_2_4_2_quote (rules.yaml) and test_newberry_a_permits_an_adu_in_the_generated_baseline (baseline-zoning.yaml). Both pass; with adu removed from both files both fail (mutation run, files restored). The proforma.py for-sale margin comment now states the 0.1569 rule (comment only). Targeted pytest: 108 passed (zoning rules, baseline jurisdiction, for-sale stack, for-sale k0, pro forma).
- Full make test and lint: Full make test at e6154875 under the fulltest lock (15:56 to 16:10 EST): guard-tests ok; pytest 6356 passed, 18 skipped; app unit 982 passed, 28 skipped (68 files); e2e 158 passed; make lint: every check passed except b2p data notice --check, which read V27-scratch/NOTICE through B2P_DATA_LOCK (stale after the approved fetch into the scratch store); the same check on the repo's own data.lock and NOTICE prints NOTICE ok (exit 0).

## FOR THE TEAM LEAD
1. The for-sale margin 0.1569 turns every for-sale feasible row to 0 today (townhouse 120, single_family_detached 58); the WP2d margin 0 was what made them feasible. This is the largest effect of V11e-fix.
2. Gainesville residential coverage stays "none" as an interpretation (no residential coverage in the code); the 50% sensitivity changes ADU fits by 383 lots and no eligibility.
3. To bring the fetched layers into bill2parcel/data on main: b2p data fetch zoning-rules, rents-acs, sdf-dor, nfip-policies, oir-premiums, transit-ntad (--counties 11), then build-store and verify; the source sha of each is in the table above.

## NEXT
V21 rebases its draw-side for-sale stack on builder_margin_for_sale 0.1569.

READY: unblocks V21
