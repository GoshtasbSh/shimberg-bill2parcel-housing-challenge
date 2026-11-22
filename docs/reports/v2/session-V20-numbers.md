# Session V20-numbers: audit of published numbers after the V20-check and V20-vac fixes

This report lists every place in the repository, and in the unmerged branch v3/V21-stale (e4854be..b4c589c), that quotes the Alachua headline values or claims built on them from before the D-1.14 ceiling floor and the ADU size-cap fix. Branch v3/V20-numbers from 985c28f (v3/V20-vac). Frozen historical session reports get a dated note only; synthetic fixtures stay synthetic.

## Sources of the new values (real Alachua, seed 42; DIAGNOSTIC until the gate)

- 2.x: run 08d346a2 (branch v3/V20-vac 7bf060a, scratch store worktrees/V20-scratch/data on data generation 208313ab plus the rents-acs and permits-bps refetches; fl-2026q3-v2.yaml; fitted file f3349e13; 1,024 draws; beta 0) and its sweep. Same headline as run d778c046 (V20-check tip 2a4bd38).
- 1.x: run 01406e66 (same branch and store; fl-2026q3.yaml; 1,000 draws).
- Old values: 2.x run 7b5b4f43 (main e63a0f8, V21-stale's reference run); 1.x run c095e093 (main e63a0f8 engine, V20-check reproduction of V30 F12).

## Old to new

| # | File:line | Old | New | Action |
|---|---|---|---|---|
| 1 | docs/method.md:1072 (section 23, Binding share) | share counts a draw when the ceiling binds on the bill row | today or bill row (D-3.5, code since V20-check 2a4bd38) | fixed here |
| 2 | docs/method.md section 25 (new, end of file) | none: the floor, v, GQ and the new Alachua results were nowhere in the docs | ceiling 2,329.6 per year (observed 2021-2025 11,648; identity 1,374.5; v 0.05707; GQ 0.06709); 2.x mm 4,345.7, transit 3,432.4, binds 80.9% / 58.3% / 6.7%; sweep; 1.x adu 4.8 (run 08d346a2, 01406e66) | added here |
| 3 | docs/data.md bebr-projections, known limits | "the ceiling counts net new households from population growth only; it ignores vacancy" (true of the column, not of the run) | a new bullet before it: the engine multiplies the column by (1 - GQ) / (1 - v) and floors it at observed permits; Alachua 1,389.2 column, 1,374.5 identity, 2,329.6 used | fixed here |
| 4 | docs/data.md parcels view columns, `ceiling_units_per_year` | "the county's BEBR demand ceiling" | "the county's BEBR identity", the run's ceiling adds the terms and the floor | fixed here |
| 5 | docs/data.md rents-acs | fields and use: rents only | B25002, B25004, B26001, B01003 fields, used by take_up, Alachua cells | fixed here |
| 6 | docs/data.md permits-bps | fields without `period`, used by calibration only | `period` ('annual'), used by take_up too | fixed here |
| 7 | docs/reports/v2/session-V21.md:738-740 (frozen) | mm +246.2 [0, 2,663.5]; transit +246.2 [0, 2,223.7]; "The BEBR ceiling (4,390.3) sets the headline" | dated note: mm 4,345.7 [808.8, 6,381.0]; transit 3,432.4 [792.5, 5,087.7]; ceiling 2,329.6 per year (run 08d346a2) | dated note added here |
| 8 | docs/reports/v2/session-V21.md:667 (frozen) | earlier state numbers (mm -474.3 and so on, before the smooth rule) | superseded twice; covered by the note of row 7 | left as history |
| 9 | docs/reports/v2/STATUS.md:530 (TEAM LEAD DECISION row) | "Headlines are reported as DEMAND-LIMITED" built on the 96.7% / 88.7% run | still true for mm and transit (80.9% / 58.3% bind), no longer zero | lead-owned row, not edited; for the lead |
| 10 | docs/reports/v2/session-V20-check.md, session-V20-vac.md | the before/after records | current | none |
| 11 | V21-stale docs/MODEL_AND_ASSUMPTIONS.md:13 | reference run `7b5b4f43` | run `08d346a2` (method section 25) | for V21-stale (file not on this branch) |
| 12 | V21-stale docs/MODEL_AND_ASSUMPTIONS.md:161-169 | mm 246.2 (0.0 to 2,663.5), 96.7%; transit 246.2 (0.0 to 2,223.7), 88.7%; adu, fees, parking 0.0, 47.1% | mm 4,345.7 (808.8 to 6,381.0), 80.9% (demand-limited); transit 3,432.4 (792.5 to 5,087.7), 58.3% (demand-limited); adu, fees, parking 0.0 (0.0 to 0.0), 6.7% | for V21-stale |
| 13 | V21-stale docs/MODEL_AND_ASSUMPTIONS.md:171 | "The two demand-limited headlines equal the ceiling minus today" | still the reading where the bill binds; the ceiling is now 2,329.6 per year (11,648 over five years), never below observed permits | for V21-stale (add the floor sentence) |
| 14 | V21-stale docs/MODEL_AND_ASSUMPTIONS.md:179 | "The reference run's ADU benchmark headline is 0.0 at every beta" | still 0.0 in 2.x (ADUs are their own line, D-1.41); the 2.x ADU line moved 2.674 to 2.695; 1.x adu is 4.8, was -6.4 | for V21-stale (true; may add the ADU line value) |
| 15 | V21-stale docs/MODEL_AND_ASSUMPTIONS.md:192 | uncapped mm 19,138.2 (8,957.1 to 36,152.9), transit 12,745.9 (6,658.2 to 21,775.2) | unchanged (run 08d346a2 gives the same uncapped values) | none |
| 16 | V21-stale docs/MODEL_AND_ASSUMPTIONS.md:194-202 (sweep table) | beta 0: 246.2 (2,663.5) / 246.2 (2,223.7) / 0 / 0 / 0; beta 0.0205 to 0.0820: mm 0.0, transit 0.0, fees 30.4 to 60.8, parking 0.0 | beta 0: 4,345.7 (6,381.0) / 3,432.4 (5,087.7) / 0.0 / 0.0 / 0.0; 0.0205: 3,697.8 (6,356.2) / 2,833.7 (4,959.0) / fees 129.2 (272.2) / parking 19.4 (35.1) / adu 0.0; 0.0410: 3,612.5 (6,426.9) / 2,634.4 (4,909.9) / 192.9 (424.5) / 32.8 (61.9); 0.0615: 3,456.8 (6,470.6) / 2,561.9 (4,841.3) / 245.5 (540.7) / 41.8 (85.6); 0.0820: 3,352.2 (6,476.1) / 2,484.5 (4,814.1) / 291.5 (614.2) / 48.7 (107.5) (sweep of run 08d346a2, wall 110.0 s) | for V21-stale |
| 17 | V21-stale docs/method.md:1089-1092 (section 24) | run 7b5b4f43; mm 246.2, transit 246.2, binds 96.7% / 88.7% / 47.1% | run 08d346a2 values as in row 12, or point to section 25 | for V21-stale |
| 18 | V21-stale docs/method.md section 24, atoms | 62,880 atoms | 63,478 (run 08d346a2; the ADU cap fix adds bill-side ADU atoms) | for V21-stale |
| 19 | V21-stale docs/reports/v2/stale-numbers-2026-11-22.md:29 | row 10 quotes 246.2 / 96.7% | frozen audit; a dated note pointing here | for V21-stale |

## Checked, no change

- README.md: no result numbers.
- App copy (app/src, app/src/content): no Alachua result values. The demand-limited label text comes from the engine (aggregate.demand_label) and stays true. app/src/content/model-sources.ts is generated from engine/b2p/hazard.py and says "capped by the demand ceiling", still true.
- Synthetic fixtures with ceiling or binding numbers (api/tests/test_runs.py:1981 "97% of draws", app/src/data/demand.test.tsx:11 "72.0%", bench/tests/test_scale_store.py:142 BEBR column 1389.2) are synthetic or the raw BEBR column, not run results; unchanged.
- docs/glossary.md "change in homes ... can be negative when a bill tightens rules": still true (a relaxing benchmark is no longer negative).
- No deck or video notes are in the repository.

## Conflict note for v3/V21-stale

This branch does not create docs/MODEL_AND_ASSUMPTIONS.md or method section 24. Its method.md edit is one bullet of section 23 (line 1072, outside V21-stale's hunk after line 1075) and a new section 25 at the end of the file; its data.md edits are in the rents-acs, permits-bps and bebr-projections sections, outside V21-stale's hunks (data.md lines 30 and 492). Rows 11 to 19 are for whoever lands V21-stale: apply them there, or after both merge.

## Tests

`tools/make_docs.py --check` exit 0; engine/tests/test_sample_and_docs.py and the docs tests pass (45). No code changed.

READY: unblocks V21-stale-numbers
