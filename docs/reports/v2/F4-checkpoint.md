## STATE
WAITING TEAM LEAD: WP2 BUILT; checker handoff and 28 PENDING masks. Five-hour heartbeat active.

## DONE
1. Step 0a. Local main F2 MERGED 5aa33bd, F3 MERGED 37ad002.
2. Step 0b. v3-F0b confirmed. v3-F0b lists M13, confirmed as D8 phone in FRAME-MAP.csv. Include M13 in WP2 pixel gate. uncommitted: docs/reports/v2/F4-checkpoint.md
3. Step 0c merge commit 40998ca. Step 0d lockfile unchanged, app/node_modules present.
4. Step 0e IN-PROGRESS row added. Step 0f decision rows read. uncommitted: docs/reports/v2/STATUS.md, docs/reports/v2/F4-checkpoint.md
5. Step 0g baseline build exit 0. Step 0h recurring heartbeat already active per user. Step 0 commit cd88626.
6. Scoped pack inspected. pnpm -C app fixtures:design exit 0. Generated ignored fixtures: 47 frames, 1,185 data fields, 1,747 copy nodes, 1,137 later fields.
7. WP1 route and Tornado regression tests written. uncommitted: app/src/pages/compare/compare.test.tsx, docs/reports/v2/F4-checkpoint.md
8. WP1 RED: 3 comparison tests fail "No routes matched location". Planted Figure validates. Tornado direction/table regression passes.
9. Initial lazy Compare route and RankAcrossBeta runtime rows implemented. uncommitted: app/src/routes/public/compare.tsx, app/src/pages/compare/Compare.tsx, app/src/charts/RankAcrossBeta.tsx
10. Initial WP1 tests GREEN: 4 passed. Added D4/M6 shared desktop/phone chrome and registry test count. uncommitted: app/src/pages/compare/Compare.tsx, app/src/routes/routes.test.tsx
11. Compare + registry tests exit 0, 8 passed. Figma rank adapter and mark rendering added. uncommitted: app/src/pages/compare/figmaCompare.ts, app/src/charts/RankAcrossBeta.tsx
12. Rank fixture wired into D4/M6 layout. tsc and targeted tests exit 0 (8 passed) before Tornado specimen. Added D4 Tornado specimen in existing component; numeric direction/sort untouched. uncommitted: app/src/pages/compare/, app/src/charts/Tornado.tsx, app/src/charts/RankAcrossBeta.tsx
13. tsc exit 0. Compare, route registry and chart tests exit 0, 39 passed. WP1 first F4 gate started before D4 breadcrumb/provenance/axis/controls fixes. D4 captured red. Added those pieces, corrected seal width/status, h1 outline, inverse colors and mobile Reproduce link. uncommitted: app/src/pages/compare/, app/src/charts/{Tornado,RankAcrossBeta}.tsx, app/src/routes/{public/compare,routes.test}.tsx
14. First make figma-diff interrupted after WP1 captures because WP2 routes timed out at 2m per case. 216 passed, 10 failed, 4 interrupted, 10 skipped, 253 did not run. w6 red inherited (F6). M6 fixed scroll box and mark colors/border from screenshots. No harness changes.
15. Focused gate round 1: 10 a11y passed, 4 pixel red. Fixed missing D4 info icon, legend geometry, number pill line box, provenance type, mode widths, M6 unknown footer keys. No masks.
16. Focused round 2: 10 a11y passed, 4 pixel red. D4/M6 full coverage, zero type misses. Four measured text_widths entries added, no tiles yet. uncommitted: app/e2e/figma/allowances.json
17. WP1 interim production build exit 0. Compare lazy 2,051 B gz; first route +127 B gz for route/chunk registration, within cap.
18. WP1 round 3: frame/region pixel caps pass all four, full coverage, zero type misses. D4 residual geometry 5 (label pills) and text allowance dy -1.5 invalid. Tile sums D4 23.47/21, M6 6.09/5.77. Aligned D4 row content +1 px, exact pill widths and dot edge, M6 half-pixel interval antialias.
19. WP1 round 4: all frame/region pixel caps and geometry/coverage pass. Text color misses and D4 tile red. Corrected text tokens and Tornado mark colors from PNG. Saved allowances in app/node_modules/.cache/f4-allowances-r4.json, restored baseline for raw recapture (script needs unadjusted geometry).
20. WP1 raw round 5 measured text_widths; adjusted round 6 all pixel/geometry/coverage/text checks pass, tile entries missing. Added four measured tile_baselines. No masks. uncommitted: app/e2e/figma/allowances.json
21. WP1 verification focused gate exit 0, 14 passed (4 pixel, 10 a11y). pnpm -C app build exit 0, tsc exit 0, targeted 39 passed. uncommitted: app/e2e/figma/allowances.json, app/src/charts/{RankAcrossBeta,Tornado}.tsx, app/src/pages/compare/, app/src/routes/{public/compare,routes.test}.tsx, docs/reports/v2/F4-checkpoint.md
22. WP1 committed 79f62a1.
23. WP2 tests written: D8 staff line and planted validated cannot_say; D5 evidence_quote + citation.clause and planted rejected count. uncommitted: app/src/pages/compare/note-rules.test.tsx
24. WP2 RED: 3 tests failed with "No routes matched location" as expected.
25. WP2 initial Rules/Note lazy routes and data bodies. tsc exit 0, targeted 3 passed. Added design-only D8/M13 shell overlay of generated cannot_say through FixtureSource + V09 parser, synthetic rules status pending for count. uncommitted: app/src/pages/compare/{Rules,Note,RunFrame,CompareChrome}.tsx, note-rules.css, app/src/routes/{public/compare,routes.test}.tsx, app/src/data/{source,fixtureSource}.ts, app/src/fixtures/synthetic/public/figma-run.2e2cb981009bebbff24b3672334d176ec88152b8ec0e23c7c4db852089e5d9e6.json
26. D5/M7 clause layouts and D8/M13 note layout implemented. D5 rejected count masks PENDING, both themes. uncommitted: app/src/pages/compare/{NoteSpecimen,RulesSpecimen}.tsx, app/src/pages/compare/note-rules.css, app/e2e/figma/masks.json
27. WP2 full gate interrupted after tsc found NoteSpecimen CountyMap missing style prop (TS2741). Added existing MapStyle with stroke 0.36 (1.2 viewBox × 0.3 scale), dash [3,2] (F3 M4/M5 style precedent). Rebuild required. No harness edits.
28. WP2 tsc exit 0, targeted 31 passed/1 skipped, figma-mode validation 1 passed/3 skipped. Interim first route 92,030 B gz (130 headroom).
29. WP2 focused round 1: 14 pass, 14 fail. Fixed M13 .flow height (shared CSS scoped to other pages), Note map abs positioning causing clipping, M7 two missing accessible links, D5 clause line tagged number, WP2 unknown keys and known type errors.
30. WP2 focused round 2: full coverage 4 frames × 2 themes; 18 a11y pass, 2 fail. D8 height +9 px, M13 +77 px. Fixed documented section gaps, wrapping, county cell key position, M13 bottom nav, D5 stat and filter boxes.
31. WP2 round 3: 20 a11y pass, 8 pixel red. D8 exact dimensions. M13 390x2910 from specificity on county foot margin; fixed. Added Playwright no-frame tests for 3 routes. Offline uv sync exit 0.
32. dist fixture-grep red: ["HB 1389","100%","rules approved by a person"]. Explicit build-time guards for Figma specimen paths + split flex-basis layout declaration. Re-run dist fixture-grep.
33. WP2 raw round 4: M13 actual 390x2926, 1 px short. Map outer box expected 294 px (SVG 293.7), set min-height 294. D5/M7 text_widths measured on Mac. D8/M13 measure after raw capture.
34. WP2 round 5: all 8 exact sizes/full coverage/type checks. D5 measured text dy errors in cards (-1 to -1.5); pad selected card +0.5 px to match x/y and flow. Removed only provisional D5 allowances for recapture. M7 measured tiles written. Note export and map key width refined.
35. Runtime excluded counties test RED on missing region, then implemented from Figure FIPS + validated shell names. Production fixture grep remains red only "100%" due CSS minifier recombining flex-basis; replaced with width + flex:none. Re-run tests.
36. WP2 round 6: all exact sizes; M7 green both. Measured d5,d8,m13 text_widths. Round 7: D5/D8/M13 0 geom, full coverage; six Note text color misses, D5 active card tile, Note map and M13 last-row pixel differences. Fixed Note colors/book icon and D5 active card edge/shadow. Added map edge + M13 half row masks PENDING only.
37. D8/M13 proposed mask rects isolate V06 geometry and alpha row. Round 8 geometry/type/text pass. Measured note tiles 5.16/4.73, M13 5.20/4.72; entries added. D5 active stroke/shadow clip corrected. Round 9 D5 tile 6.46/5.90 at selected id chip; drew the chip background at half-pixel offset without moving its text. M7 green.
38. make test lint running offline, app/node_modules/.cache/f4-make-test-lint.log. Initial Python environment built offline.
39. WP2 D5 round 10: chip paint fixed; text/type/geometry pass, tiles 4.96/4.13 measured and added. Exact pnpm -C app build exit 0. First-route 92,031 B gz.
40. tsc exit 0. WP2 targeted 42 passed/1 skipped, figma validator 1 passed/3 skipped. Fixture privacy green. Excluded-county planted test reads expected name from the synthetic shell place, not real geography.
41. Full offline make test lint: pytest 4747 passed, 3 skipped. Vitest 2 failed on literal vocabulary and old unbuilt rules link expectation. Fixed through vocabLabel and kept an unregistered-route negative assertion. Targeted 12 passed.
42. WP2 committed 8cf03a9.
43. Draft builder report written. uncommitted: docs/reports/v2/session-F4.md.
44. graphify update . via WP2 post-commit hook. Verified fresh graphify-out/graph.json: 20,887 nodes, 50,496 links, F4 chart/rules/note nodes present.
45. Full gate exposed M1 links harness bug: M1→M3 href matches, links-d1.spec.ts waits for m3 without the routes.json click from m2. M3 pixel gate passes both themes. F7 follow-up, no harness edit.
46. Read RUN-WITHOUT-CLAUDE.md part C. main c361fd9 F3 MERGED in Sessions; newer main commits STATUS-only. F4-specific runbook and CODEX-F4.md define WP1, WP2 and final builder checks only. No WP3 implementation scope found. No F4-scratch present. Fixture-only tests use existing F4 setup.
47. All 12 final F4 frame captures recorded. 6 green; 6 red only PENDING masks. Geometry misses 0, coverage complete in each. Global gate still finishing.
48. FIGMA_REQUIRED=1 B2P_SESSION=F4 make figma-diff exit 2 (473 passed, 10 failed, 10 skipped). Six F4 PENDING mask cases, W6 light/dark F6 carryover, M1→M3 action harness, gallery wrong-tier plant expected c12071 got []. Axe started.
49. FIGMA_REQUIRED=1 B2P_SESSION=F4 pnpm -C app e2e:axe exit 0, 76 passed. 0 violations all 12 F4 cases. 8 serious non-F4 cases: M3 label, W3/W3d/W3e contrast, both themes. Detailed reproduction queued.
50. Final pnpm -C app build exit 0. First-route 92,030 B gz, baseline 91,699 (+331), cap 92,160 (130 headroom). CSS 22,116 B gz. Per-route bytes in report and f4-final-build.log.
51. Harness repro, one worker, exit 1. M1→M3 and gallery plant both reproduced. ESCALATE: links-d1.spec.ts:22 and results-map.spec.ts:162, full run + one-worker reproduction. Harness read-only.
52. Axe detail exit 0. M3 .rs-ph-src marker number omitted from aria-label (V31). W3/W3d/W3e .wb-dim contrast 2.18 light, 3.1 dark vs 4.5. Pack confirms button opacity 0.5 in six cases; design-origin TEAM NOTE. Focused F4 browser checks started during pytest.
53. Offline pnpm -C app e2e app/e2e/f4-states.spec.ts exit 0. 18 passed, desktop and phone. Pending, missing fixture refusal, empty data, all 3 routes.
54. Gallery plant isolated: county 12071 class changed to tier-1, then full-page screenshot restored tier-3 light / tier-2 dark. Five samples/theme match original Figma colors. f4-final-map-samples.log exit 0. Report F7; no harness change.
55. Independent offline make lint RED exit 2: case_lint: paths differ only by case: app/src/pages/compare/Compare, app/src/pages/compare/compare. Renamed compare.css -> compare-page.css and updated two imports. Case guard GREEN. staged: app/src/pages/compare/{Compare.tsx,RunFrame.tsx,compare-page.css,compare.css}.
56. Post-rename production build exit 0. 92,033 B gz (+334 vs baseline; 127 headroom); CSS 22,116 B gz. Post-rename figma build CSS SHA-256 multiset identical (10/10). Updated BENCH.
57. Standalone pnpm -C app test exit 1 at 1-minute load 240.21 during run: 69 failed, 701 passed, 1 skipped. F4 compare and note both 5000 ms timeouts. Serial retry --maxWorkers=1 running, no test changes.
58. Post-case-fix offline make lint exit 0. Ruff, mypy (106 files), NOTICE, types, typecheck, lint-hex pass. Generated tracked files unchanged. Full app e2e --workers=2 started independently during long pytest.
59. Full app e2e --workers=2 exit 1 before test execution: Timed out waiting 180000ms from config.webServer. Measured host load 280.66. Prior F4-focused 18/18 passed. Full pytest now at 93% with one F, failure details pending.

60. Offline make test lint exit 2 at pytest: 4746 passed, 3 skipped, 1 failed after 3972.84s. api/tests/test_runs.py::test_cancelling_a_queued_run_ends_it_cancelled_and_it_never_runs, wait_job timeout after engine write results completed. No F4 API/engine diff. Isolated retry running.

61. Isolated queued-run pytest exit 0 (1 passed, 29.39s). Serial Vitest exit 1 (40 failed, 708 passed, 1 skipped; 2 fork worker response timeouts). ESCALATE: full Vitest default + one worker under host load 240–418. No timeout changes.

62. Focused final Vitest exit 1 (24 passed, 1 skipped, 3 failed): 5000 ms timeouts on Compare 1440/390 and Note disclaimer. Earlier focused runs green; final build and browser pass scoped cases. ESCALATE repeated timeouts, no test edits. Browser retry started successfully (202 discovered).

63. Full app e2e retry on post-rename build: all 18 F4 cases passed again. Global suite still running.

64. Full browser retry exit 1: 155 passed, 44 skipped, 3 failed; all 18 F4 passed. D2b first table-row waits 5000 ms (results.spec.ts:35 desk, :117 desk/phone).
65. Builder report finalized, including stylesheet case fix. staged: docs/reports/v2/{session-F4.md,F4-checkpoint.md}, app/src/pages/compare/{Compare.tsx,RunFrame.tsx,compare-page.css,compare.css}.

## NEXT
Paste CODEX-F4.md part D in a new chat. Checker reruns broad tests and reports failures. Team lead reviews PENDING masks. Await feedback. No WP3 scope in F4 plan. Keep heartbeat.

## OPEN
ESCALATE: broad tests under host load, combined make exit 2, full Vitest and browser exits 1. Isolated pytest, focused F4 e2e and make lint green. See report.
D5 light/dark rejected count masks PENDING: [1280,292,132,32] px, 0.249% each; frame has no count; build condition final-approval.md:23,:105.
D8/M13 V06 map edge masks PENDING, 6 per frame/theme (F3 precedent). M13 final half-row PENDING, both themes, [0,2926,390,1], 0.034% each. Exact rectangles in app/e2e/figma/masks.json.

## NUMBERS
Baseline first route 91,699 / 92,160 B gz. Entry chunks: index 8,040; runtime 428; shared 83,407 (first-route total uses repo measureDist).
Route chunks B gz: HomeBody 3,621; HowItWorks 1,466; Reproduce 3,183; Utah 1,222; Results 4,947; Why 2,081; County 10,632 (+ CountyMap 2,325); Gallery 14,671; ProjectPage 2,986; DraftPage 3,479; CheckPage 2,113; ResultsPage 2,522; ReviewPage 8,540; RefusalPage 771. D4/D5/D8/M6/M7/M13 absent.
CSS 22,116 B gz.
First WP1 gate partial: D4 light 8.35%, region 8.96%, geometry 148, coverage 126/165. D4 dark 17.95%, region 19.93%, geometry 148, coverage 126/165. M6 light 3.23%, region 3.58%, geometry 12, coverage 56/56. M6 dark 3.21%, region 3.57%, geometry 12, coverage 56/56. Captured before D4 chrome and M6 color/scroll fixes.
Focused round 1: D4 light 1.88%, region 5.40%, geometry 67, coverage 164/165. D4 dark 1.90%, region 5.66%, geometry 67, coverage 164/165. M6 light 1.76%, region 1.84%, geometry 13, coverage 56/56. M6 dark 1.70%, region 1.79%, geometry 13, coverage 56/56.
Round 2: D4 light 1.72%, region 5.40%, geometry 53, coverage 165/165. D4 dark 1.73%, region 5.66%, geometry 53, coverage 165/165. M6 light 1.76%, region 1.84%, geometry 11, coverage 56/56. M6 dark 1.70%, region 1.79%, geometry 11, coverage 56/56.
Round 3: D4 light 0.20%, region 0.58%, geometry 5, coverage 165/165. D4 dark 0.20%, region 0.72%, geometry 5, coverage 165/165. M6 light 0.27%, region 0.30%, geometry 0, coverage 56/56. M6 dark 0.27%, region 0.30%, geometry 0, coverage 56/56.
Round 4: D4 light 0.19%, region 0.58%, geometry 0, coverage 165/165. D4 dark 0.20%, region 0.72%, geometry 0, coverage 165/165. M6 light 0.26%, region 0.29%, geometry 0, coverage 56/56. M6 dark 0.27%, region 0.30%, geometry 0, coverage 56/56. Tiles: D4 14.44/10.39, M6 5.84/5.57 (light/dark).
Round 6: D4 light 0.06%, region 0.58%, geometry 0, coverage 165/165, tile 5.22. D4 dark 0.07%, region 0.72%, geometry 0, coverage 165/165, tile 4.35. M6 light 0.26%, region 0.29%, geometry 0, coverage 56/56, tile 5.84. M6 dark 0.27%, region 0.30%, geometry 0, coverage 56/56, tile 5.57.
WP1 final first route 91,699 -> 91,831 B gz (+132 route registration/chunk map; 329 B headroom), entry CSS 22,116 -> 22,116. Compare lazy chunk 2,057 B gz.
WP1 route chunks B gz: HomeBody 3,622; HowItWorks 1,480; Reproduce 3,200; Utah 1,234; Results 4,975; Why 2,099; County 10,660 (+ CountyMap 2,325); Gallery 13,530; ProjectPage 2,988; DraftPage 3,481; CheckPage 2,115; ResultsPage 2,525; ReviewPage 8,542; RefusalPage 770. Existing chunk hashes moved; shared entry bytes unchanged.

WP2 round 1: D5 light 3.53%, region 5.05%, geometry 63, coverage 168/169. Dark 3.29%, region 5.35%, geometry 63, coverage 168/169. D8 light 3.33%, dark 4.01%, geometry 70, coverage 106/107. M7 light 3.92%, dark 3.78%, geometry 13, coverage 35/38. M13 390x844 actual, 390x2927 required, geometry 127, coverage 102/103.

WP2 round 2: D5 light 3.58%, region 5.05%, geometry 61, coverage 169/169. Dark 3.29%, region 5.35%, geometry 61, coverage 169/169. M7 light 3.51%, region 3.91%, geometry 8, coverage 38/38. Dark 3.37%, region 3.75%, geometry 8, coverage 38/38. D8 1440x1981 vs 1440x1972, coverage 107/107. M13 390x3004 vs 390x2927, coverage 103/103.

WP2 round 3: D5 light 3.42%, dark 3.10%, geometry 50. D8 light 1.83%, dark 1.79%, geometry 50. M7 light 3.51%, dark 3.37%, geometry 8. M13 390x2910 vs 390x2927. All 8 full coverage.

WP2 round 5: D5 light 0.07%, dark 0.20%, geom 0. M7 light 0.02%, dark 0.01%, geom 0. D8 light 1.76%, dark 1.73%, geom 50. M13 light 3.52%, dark 3.42%, geom 58. Full coverage all. Raw note cases lack allowances.

WP2 round 7 light/dark: D5 0.03%/0.04%, region 0.58%/0.72%, tiles 8.12/5.93; D8 0.09%/0.09%, region 0.09%/0.10%, map tiles 24.07/20.40; M13 0.16%/0.15%, region 1.77%/1.77%, map tiles 22.44/19.01; M7 green 0.02%/0.01%, region 0.12% both. 0 geom, full coverage each.

WP2 round 8 with PENDING rects: D8 0.07%/0.07%, region 0.09%/0.10%, coverage 107/107. M13 0.07%/0.06%, region 0.61%/0.60%, coverage 103/103. Round 9 D5 0.03%/0.04%, region 0.58%/0.72%, coverage 169/169. All geom 0.

WP2 first route 91,831 -> 92,031 B gz (+200 WP2 route/chunk registration, +332 vs baseline, 129 B headroom); CSS 22,116 unchanged. Lazy JS chunks B gz: Compare 1,831; Rules 1,142; Note 1,077. Other chunks HomeBody 3,623; HowItWorks 1,480; Reproduce 3,199; Utah 1,235; Results 4,992; Why 2,110; County 10,415 (+ CountyMap 2,325); Gallery 13,530; ProjectPage 2,987; DraftPage 3,479; CheckPage 2,115; ResultsPage 2,524; ReviewPage 8,541; RefusalPage 771.

Final F4 captures (light/dark diff %, worst region %, coverage; geom 0 all): D4 0.06%/0.07%, 0.58%/0.72%, 165/165; D5 0.03%/0.04%, 0.58%/0.72%, 169/169; D8 0.07%/0.07%, 0.09%/0.10%, 107/107; M6 0.26%/0.27%, 0.29%/0.30%, 56/56; M7 0.02%/0.01%, 0.12%/0.12%, 38/38; M13 0.07%/0.06%, 0.61%/0.60%, 103/103.

## LAST UPDATE
2026-11-11 00:35
