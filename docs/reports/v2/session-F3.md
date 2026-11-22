# Session F3: results pages (map, table, county, why)

Session F3 (v3 design-build, wave W6) built the main results pages to the Figma frames: the county map and table (D2 family, M2/M3, F0b M9/M10/M16), the county page with the before/after figure (D3, M4, M5) and the "why this result" source list (D9). Local Mac, branch v3/F3, worktree worktrees/F3. Report written 2026-11-09 (EST clock).

## DONE

WP1 map and table (D2, D2b, D2c, D2-loading, D2-zoom200, M2, M3, F0b M9, M10, M16):
- Route `/fl/:bill/:run`, lazy page chunk plus a lazy county-map chunk started from the route file.
- Map/Table toggle as a deep link (`?view=table`). The D2b table sorts by any header, keyboard-operable with aria-sort set, and rows keep their stamps.
- Copy sentence, Cite this and Share: client clipboard plus one polite role="status". Download CSV is hidden outside figma mode (V28).
- Existing county map restyled with tier tokens only (`--tier-1..3`, `--tier-excluded`). Map logic stays with V29.
- Not-computed or missing county draws "none" on desk and phone.
- Pending, error and empty states use vocab strings.

WP2 county (D3, M4, M5):
- `?geo=county:<fips>` (regex `^county:(\d{5})$`).
- `app/src/charts/DifferenceFigure.tsx`: built once, visual only, props typed from V09 `CountyFigure`, comment "logic: V30".
- "What we could not check" is read from `Figure.cannot_say` (BN-3, 12 px stack gap).
- Today stamp follows `today.stamp`.
- Focus returns to the opener when the sheet or view closes.
- A negative median reads "N fewer homes".

WP3 why (D9):
- Route `/fl/:bill/:run/why`, lazy.
- Clause ledger, the DC-16 methods line, and cannot_say rows taken only from figure.v1.json or later-fields.json. Every cell carries data-src, and a walk test checks all of them.
- Frame placeholders exist only in figma mode.
- The D2 methods line drops "(see provenance)" until DC-12 ships.

GA/AL context band (team lead row "F3 GA/AL context"):
- `b2p geo context` builds `app/src/map/flContextData.ts` from Census `cb_2025_us_state_500k.zip`, using the V06 projection, simplify and view transform. The county paths rebuild byte for byte.
- data.lock row `geo-cb-state-500k`, a NOTICE section, `states/fl.yaml` cites, docs/data.md.
- Drawn in the lazy CountyMap chunk only (aria-hidden, `--bg-inset`).

Harness fixes (lead ruling "F3 lead rulings"; each its own commit with a planted red test):
- H1: the 1.4.10 walk runs phone actions at the phone viewport, fails a missing action control, and matches controls by role and name.
- H2: the component gate viewport is sized to the Figma PNG; the map specimen keeps its PNG width.
- H3: BN-3 exempts its geometry band (y_exempt runs of approved geometry.y mask keys).
- H4: per-frame `mask_caps` override in allowances.json, for d2, d2-loading and d2b only.

Other:
- `ENTRY_SHARED` codeSplitting group in vite.config.ts (approved).
- U+2192 Inter file (`app/src/kit/fonts/inter-arrow-wght-normal.woff2`, OFL, SOURCE.json), loaded only by unicode-range.
- D3 chip: the accessible name is its visible label.
- M2 peek "Why" is a button.
- D3 body clips its bottom edge (the sheet shadow no longer lands on the footer).
- case_lint renames: `results-page.css`, `county-page.css`.

Commits (local only, author GoshtasbSh, no attribution lines):
- a01943d WP1/WP2 checkpoint
- 4b0253c WP3
- 4fbf179 mask approvals 1
- 6f2e5d9 merge main
- ed3bfd0 GA/AL band
- 2b8c0bd H1
- b160e19 H2
- 5f1ea6d H3
- 66f8ab0 H4
- 276f97b font, chip, phone why, clip
- 8f541ec tile masks to text widths, edge and component masks, mask caps, class checks
- c96696a ruff line length
- a459d53 merge main (V15)

Files:
- New:
  - `app/src/pages/results/` (Results, Desk, Phone, County, Why, parts, data, CountyMap, mapSlot, figmaResults, figmaWhy, results-page.css, results-phone.css, county-page.css, why-page.css, results.test, county.test, why.test, countyMapContext.test)
  - `app/src/charts/DifferenceFigure.tsx`, `difference-figure.css`
  - `app/src/content/results.ts`
  - `app/src/map/flContextData.ts`
  - `app/src/kit/fonts/inter-arrow-*` (woff2, OFL.txt, SOURCE.json), `scripts/inter-arrow-subset.py`
  - `app/e2e/results.spec.ts`, `why.spec.ts`, `e2e/figma/results-map.spec.ts`
  - `engine/tests/test_geo_context.py`
- Changed:
  - `app/src/routes/public/results.tsx`, `pages/home/links.ts` (DEST.d9), `gallery/Page04.tsx` (add-only map specimen)
  - `vite.config.ts`, `perf-budget.json`, `perf-budget.test.ts`, `tokens.css`
  - `e2e/figma/{masks,allowances,components}.json`, `e2e/figma/lib/{checks,capture}.ts`, `gate.spec.ts`, `a11y.spec.ts`, `components.spec.ts`, `scripts/measure-text-widths.mjs`
  - `engine/b2p/{geo,states,cli}.py`, `engine/tests/test_datalock.py`
  - `Makefile` (geo-context), `data.lock`, `NOTICE`, `docs/data.md`, `states/fl.yaml`

## NOT DONE

- Report a correction is not rendered (v3-k). CARRYOVER -> owner per v3-k.
- Map logic (breaks, patterns, about-zero, overlay, keyboard) and the signed D2c/M10 passed state outside figma mode. CARRYOVER -> V29.
- Real ledger, method checks (DC-15), DC-10 jurisdiction/field/cite/parcel cells, "x of N" (DC-4), ledger letters, citation hrefs. NOT FOUND in any fixture; nothing renders in production. CARRYOVER -> V30 / V28 WP3.
- Download CSV, Download county CSV, Get the data: figma mode only. CARRYOVER -> V28 / V34.
- GA/AL county lines drawn in Figma: not drawn (A3, no other-state county data). Masked per "F3 masks round 2".

## BUGS

- Phone drew not-computed counties as Tier 3. Cause: TIER_CLASS mapped not_computed to "tier-3". Fix: `mapClassOf` maps it to "none". Test: results.test "not-computed county is none".
- Today stamp hard-coded "not passed". Fix: it follows `today.stamp`. Test: county.test "today card stamp follows the Figure's stamp".
- Focus dropped to body when the D3 sheet or M4 closed. Fix: `useFocusOn`. Test: county.test "closing the why sheet returns focus"; checker verified the phone path in Chromium.
- "Report a correction" icon was grey, hidden under 2 masks. Cause: `.cy-in-head svg` beat `.cy-link`. Fix: CSS; masks removed. Check: d3 gate.
- "About -1,700 more homes". Fix: `RESULTS_COUNTY.change`. Test: county.test "negative median reads fewer".
- First route 93,046 B gz, over the cap. Cause: a rolldown third consumer split entry modules. Fix: the ENTRY_SHARED group. Test: perf-budget.
- case_lint collision (County.tsx vs county.css). Fix: renames. Check: make lint.
- D3 sheet shadow over the footer. Fix: body bottom clip. Check: d3 gate.
- M2 peek "Why" was a dead span. Fix: it is a button. Check: 1.4.10.

## BENCH

- Engine: `make bench SESSION=F3` was not judged: load 5.25, above the 4.0 cap (exit 7). geo.py changes are on the CLI path only (`b2p geo context`), not on the simulation path.
- First-route JS gz (sample, macOS, production build):
  - main before F3: 91,359
  - WP1 raw: 93,046
  - with ENTRY_SHARED: 91,600
  - a01943d: 91,603
  - with D9: 91,699 (one route entry plus DEST.d9, about 96 B)
  - final (checker, fresh build): 91,699
  - Cap 92,160. Verdict: kept.
- CSS on "/": 22,097 before, 22,116 after (+19, test allows +64).
- LCP: not judged (Mac load above the cap).

## NUMBERS (all sample / synthetic, macOS, Chromium of the gate)

- Lazy chunks, gz B:
  - Results: about 13,200
  - Why: 2,094
  - CountyMap: 2,325 (769 before the GA/AL band)
  - flMapData (county geometry): 15,791, map routes only
  - flContextData (GA/AL): 2,042, inside CountyMap
- Inter: 220,832 B total. U+2192 file: 2,320 B.
- Final figma-diff, diff% light/dark, worst region light/dark:
  - d2: 0.17/0.16, 0.56/0.70
  - d2b: 0.07/0.08
  - d2c: 0.16/0.18
  - d2-loading: 0.04/0.05
  - d2-zoom200: 0.08/0.08
  - d3: 0.11/0.09, 0.80/0.71
  - d9: 0.09/0.10, 0.71/0.84
  - m3: 0.09/0.09
  - m4: 0.01/0.01
  - m9: 0.07/0.08
  - m16: 0.12/0.13
  - m2, m5, m10 green
  - map-florida-counties: 0.135/0.238
- Geometry, type, colour and text misses: 0 on every F3 frame.
- Mask totals, % of frame:
  - d2 4.95 (cap override 4.96)
  - d2-loading 5.19 (5.2)
  - d2b 6.67 (6.68)
  - d2c 4.87/4.77
  - m3 2.35
  - m16 2.68/2.61
  - component map 19.64/18.47 (about 11% is the GA/AL rect)
- Download: cb_2025_us_state_500k.zip, 3,245,373 B, sha256 9cbfe171dad1555e11770c981d8f4db9e687a65c86f5bdae684eeb487e2e9b80, Last-Modified 2026-04-23, fetched 2026-11-09 15:04 EST in worktrees/F3-scratch, deleted after the build.

## CHECKS

- `FIGMA_REQUIRED=1 B2P_SESSION=F3 make figma-diff`: 439 passed, 2 failed, 10 skipped. The only reds are w6 light/dark (F6's frame, red before F3). Every F3 frame and map-florida-counties is green in both themes. No tracked file changed after the run.
- a11y: 1.4.4, 1.4.10 (320 px plus actions), 1.4.12, 2.4.11 green on all F3 frames.
- axe: 0 serious/critical in both themes; d3 0 violations.
- `make test`:
  - pytest 4667 passed, 3 skipped;
  - vitest 763/763 (2 F5 workbench tests flake under load, pass alone);
  - app e2e 140 passed.
  - After the a459d53 merge of main (V15): 1 failure inherited from main, `test_datalock::test_committed_data_lock_rows_are_geo_build_rows_and_canonical` (census-vintages rows not allowed). It reproduces on a clean `git archive main`; it is not from F3. See FOR THE TEAM LEAD.
- `make lint`: exit 0.
- Checkers:
  - WP1: Cartography Designer, FAIL (1 bug) then PASS.
  - WP2: UI Finish-Gate Reviewer, FAIL (3 bugs), fixed by the session lead.
  - WP3 plus the WP2 re-check: Reality Checker, A PASS, B fixes OK.
  - Final run 11: Reality Checker, PASS (6 LOW).
- Agent runs: 11 of 11 (the extra budget of 3 was approved by the lead). Run 1's builder also spawned one fork for the phone frames.
- Mask-count audit (checker): 239 new, 0 PENDING. Every approved_by matches its STATUS row. Round 3 has 74 masks, matching the per-frame counts in the ruling (its "73" was an arithmetic slip).
- Frames: all 14 F3 frames are pixel-gated, including F0b M9, M10 and M16. Reflow-only F0b frames: none of F3's.
- origin/private-docs: 8069db5c9b853677d739e564cb564d94d1969c17.
- graphify update . ran (no topology change).

## FOR THE TEAM LEAD

- Main merge step (shared data rule):
  - Run `make geo-context` (= `uv run b2p geo context --state fl && uv run b2p data notice`). This creates the data/current generation for the geo-cb-state-500k lock row. The row itself is unchanged except fetched_at.
  - Then delete worktrees/F3-scratch and branch v3/F3-scratch.
- Main is red: `engine/tests/test_datalock.py::test_committed_data_lock_rows_are_geo_build_rows_and_canonical` refuses the V15 census-vintages-* rows. Owner V15 or lead; F3 asked.
- Approvals used: STATUS rows "F3 masks", "F3 GA/AL context", "F3 lead rulings", "F3 masks round 2", "F3 component map masks", "F3 masks round 3", "F3 component half-edge".
- Harness commits to review at the gate: 2b8c0bd H1, b160e19 H2, 5f1ea6d H3, 66f8ab0 H4, and measure-text-widths.mjs in 8f541ec.
- TEAM NOTE: Cite template "Bill2Parcel, <bill>, run <run> (run_hash <hash>), engine <v>, data.lock <sha7>. <url>" (approved).
- TEAM NOTE: new strings, all in app/src/content/results.ts: RESULTS, RESULTS_FIGMA, RESULTS_TEMPLATES, RESULTS_PHONE, RESULTS_COUNTY (incl. change), RESULTS_WHY (28), RESULTS_WHY_TEMPLATES (2). "no rule proposed: human check" and "not modelled: no field for this" could become vocab entries.
- TEAM NOTE: the fixtures:design tagger marks "City of Gainesville", N and "fewer than k" on D9 as copy. They should be later fields (owner V28/V30).
- TEAM NOTE: d9 later fields all have key "number" and owner F2; the real wiring owner is V30 / V28 WP3.
- LOW, checker run 11:
  - an expanded "Close details" button can match an unrelated "Details" in the H1 suffix rule;
  - the H3 y_exempt dy has no upper bound (BN-3/BN-2 keys only);
  - the search icon moved by -4 px passes the tile check (the geometry check still fails);
  - F3-map-m3-c12087 also covers the sheet handle and the top 7 rows of the stamp (its geometry, text and paint checks stay);
  - a dropped county path would pass the figma gate (the 67-county count is tested in map.test.tsx only);
  - workbench vitest flakes under load.
- LOW: links.ts fill() puts run_hash/bill into hrefs unencoded (from F2: query smuggling, not XSS).
- LOW: D2 lists methods in map order, D9 in DC-16 slot order.
- LOW: a median between -0.5 and 0 renders "0 fewer".
- d2-loading round 3 tiles are 12x12, not 16x16, to stay at or under 5.2%. Stricter; the checker accepts it.
- Incident: the run 11 checker deleted top-level scratch logs and scripts of earlier runs in the session scratchpad (outside the repo). No repo file was affected.
- Rolldown note for V28 stays (F5 follow-up 1): ENTRY_SHARED lists the D1/M1 bar icons by name. A new bar icon adds a small chunk, not a failure.

## NEXT

- Lead gate: independent checker, merge main, make test lint (with the V15 test fix), judged bench when the Mac is quiet.
- F4 rebases on F3. V29 adds map logic into CountyMap (tier masks stay with the per-county class check). V30 wires DifferenceFigure, D9 ledger and method checks. V10, PA and F7 follow.

SKILLS USED: caveman, figma:figma-design-to-code, dataviz, playwright-skill, fixing-accessibility, superpowers:test-driven-development, superpowers:systematic-debugging, superpowers:verification-before-completion, graphify (CLI)
READY: unblocks V10, V29, V30, PA, F7
