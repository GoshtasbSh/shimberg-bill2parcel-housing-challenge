# Session F7: full pixel and wiring audit

This is the report of session F7 (RUNBOOK-v3 "### F7"): the final design audit before the video, WP1 first. The lead asked for WP1 as an audit only on 2026-11-22, run by the V34 session in worktree `worktrees/F7` on branch v3/F7.

## PREP (2026-11-22)

- Base: main 5f36a99. Design pack restored fresh per RUNBOOK-v3 §2 (`rm -rf docs/design && git fetch origin private-docs && git archive origin/private-docs bill2parcel/docs/design | tar -x --strip-components=1`); `docs/design/figma-v2/INDEX.md` present; `git rev-parse origin/private-docs` = 8069db5c9b853677d739e564cb564d94d1969c17. The pack is gitignored and never committed.
- STEP 0: Decisions row v3-k-date is missing on main. Lead ruling (2026-11-22): v3-k-date is a team lead decision the lead is asking for now; run WP1 as an audit only (findings plus test-first fixes on v3/F7), with no UI freeze and no "pixel final" claim until v3-k-date is recorded. Decisions row v3-k (Report a correction channel) is also not recorded, so that control stays NOT DONE.
- Dependencies (STATUS.md on main): F2, F3, F4, F5, V28, V29, V30, V31 MERGED. F6 and V28b have no MERGED row, so W6 and W6-rerunning are out of this pass (re-run after F6 merges) and the V28b frames (W4, W4b, W7, W8) are audited as they render now, with every red listed against V28b.
- Frame list: FRAME-MAP.csv has 47 frames. v3-c (Decisions, 2026-10-30) chose W8, so W8b is out of scope and not counted. v3-F0b pixel-gated: M9, M10, M12, M13, M15, M16, D11, M17, D2d; reflow-only: M11, M14 (V31 390/320 px reflow check only).
- Masks on main (`app/e2e/figma/masks.json`): 330 entries (pixel 314, build-condition 8, build-note 6, colour 2); none has approved_by PENDING or missing.
- Machine: shared Mac, load average about 60 to 150 during this session; targeted runs only, one heavy build at a time; timings here are not benches.
- Venue: Claude (STATUS "F7 venue"). Builder role: Evidence Collector; the checker (UI Finish-Gate Reviewer) is the lead's.

## WP1 plan (RUNBOOK-v3 F7 bullets)
1. Pixel gate on main: `B2P_SESSION=F7 FIGMA_REQUIRED=1 make figma-diff` (built-frame filter; FIGMA_ALL=1 only after every builder merged).
2. Link walker: every links.json destination through routes.json; pending-<session> links walked.
3. Routes on current real data (Alachua) with no console error and no FIXTURE banner outside figma mode.
4. No-frame states: planted API 500, empty project list, missing static file, unknown and superseded run_hash; no string outside vocab.ts.
5. Dead-control walk outside figma mode, with each drawn action's owner and state.
6. D6 and D7 in real mode: every rendered command runs and is in `b2p --help`.
7. later-fields.json and masks.json rules.
8. Real-data overflow pass at 1440 and 390 px (720 px for D2-zoom200), light and dark, plus the length-stress fixture.
9. Mask list (frame, theme, area_pct, large_area, reason, approver, date).

## WP1 results so far (2026-11-22)

### Pixel gate (item 1)
- Run 1 on main 5f36a99 (`B2P_SESSION=F7 FIGMA_REQUIRED=1 make figma-diff`, macOS, load about 72): 465 passed, 18 failed, 10 skipped (319 s). Log: `worktrees/F7-evidence/run1-before-fixes.log`.
- Run 2 on v3/F7 with the fixes below (load about 23): 481 passed, 2 failed, 10 skipped (374 s). The 2 red are w6 light (3.94 %) and w6 dark (4.33 %), the F6 carryover; they are re-run after F6 merges. Log: `worktrees/F7-evidence/run2-after-fixes.log`.
- Not claimed final: v3-k-date is not recorded (lead ruling), so no frame is called pixel final.

### Findings and fixes (each fix test first: the red gate or a new failing unit test, then the change, then green)
| # | Finding | Evidence | Cause (file:line on main) | Fix on v3/F7 | Proof |
| --- | --- | --- | --- | --- | --- |
| F7-1 | d2, d2b, d2-zoom200 red in light and dark (6 cases): check 3 geometry (Status box 226.6 px wide, frame 312) and text "Baseline: backtest not run yet" instead of the frame's "Baseline: backtest not passed (6 origins)" | `worktrees/F7-evidence/run1-before-fixes.log` (failures 4 to 9) | `app/src/pages/results/Desk.tsx:216`: in figma mode only the passed frame used the frame words; the design fixture has no backtest fields, so the V30 rule (`app/src/data/backtest.ts:17`) gives "not run" | figma mode uses the frame's not-passed status, as `HomeBody.tsx:153` and `Phone.tsx:162` already do; real mode unchanged (`backtestText`) | the 6 cases green (`worktrees/F7-evidence/F7-rerun1.log`, run 2) |
| F7-2 | d1, d6, d7, d10, m1, m12, m15 red in dark only: check 1b per-tile miss (coverage diff 38 to 39 px) | crops `worktrees/F7-evidence/d1-expected.png`, `worktrees/F7-evidence/d1-actual.png`, `worktrees/F7-evidence/d1-diff.png`, `worktrees/F7-evidence/d1-wide.png`, `worktrees/F7-evidence/m1-wide.png`: a white ring round the page h1 | `app/src/data/PageState.tsx:208-216` (useFocusH1) focuses the route h1 (tabindex -1) by script; Chromium matches `:focus-visible` and draws the FA4 ring with its #FFFFFF halo (`app/src/kit/tokens.css:59`); results and county pages suppress it per page (`results-page.css:27`, `county-page.css:97`), these pages did not | one rule in tokens.css: `h1[tabindex="-1"]:focus,h1[tabindex="-1"]:focus-visible{outline:none;box-shadow:none}`; every Tab-reachable control keeps the ring | new test in `app/src/kit/tokens.test.ts` failed first, then passed; `kit.test.tsx` ring-rule list extended by exactly this selector; 7 frames green |
| F7-3 | d10 and m15 red: a11y 1.4.10 "controls reachable at the wide width but not by keyboard at 320 px" (top bar links, Find a place, theme toggle) | `worktrees/F7-evidence/run1-before-fixes.log` (failures 1, 2) | harness, `app/e2e/figma/a11y.spec.ts:112`: the Tab walk starts at the route-focused h1 and stopped at the first page body, so controls before the h1 (top bar) were never walked at 320 px, where bottom tabs follow the h1; a keyboard user does wrap to them (probe: 320 px stops Questions, Results, Rules, More, body, Bill2Parcel, Menu, Find a place) | the walk passes the body once and stops at the second body or a repeated control (reset when a menu opens) | all 38 1.4.10 control tests green (`worktrees/F7-evidence/F7-rerun2.log`) |
| F7-4 | m1 link test red (known since F4: "M1 to M3 link harness (F7)"): destination m3 ready key never attached | `worktrees/F7-evidence/run1-before-fixes.log` (failure 18) | harness, `app/e2e/figma/links-d1.spec.ts:42-43`: the walker opened the destination URL only; m3 is the sheet-half state reached by its routes.json action (click m2 Sheet (peek)), as the F7 rule "route + state_id + actions" requires | run `runActions(dest)` (`app/e2e/figma/lib/render.ts:65`) before the ready-key check | links-d1 and links-wp2: 7 passed (`worktrees/F7-evidence/F7-rerun3.log`) |
| F7-5 | D6/D7 feature claims compiled out (item 6): 7 NOT DONE, of which 3 name a MERGED owner: `how_data_used` and `repro_download` (V28: `app/src/data/staticSource.ts` absent; V28's report lists the static adapter under "Not now"), `repro_run` and `repro_one_command` (V23: `make reproduce` takes no RUN), `repro_analyses` (V26: `validation/protocol.yaml` has no `sobol_saltelli_jansen`) | `node` over `app/scripts/features-check.mjs` builtMap | `app/src/content/features.ts:26-34` | none here (no unbuilt feature is shown, so no false claim): the owners of the static adapter, `make reproduce RUN=` and the Sobol protocol key are lead decisions | NOT DONE correct; owner labels to update |
| F7-6 | later-fields.json (item 7) is not empty: 1,151 entries, owners F2 (974), V30 (108), V28 (69), all MERGED; the rule allows only owners listed NOT DONE | `app/src/fixtures/design-v2/later-fields.json` (generated by `pnpm fixtures:design`, not committed) | `app/scripts/fixtures-design.mjs:7`, owners from later-owners.json | open: needs the lead (either the owners' data now replaces these fields, or later-owners.json names the real remaining owner) | |

### Items not yet run
Items 3 (routes on real data, no console error, no FIXTURE banner), 4 (no-frame states), 5 (dead-control walk with owners), 8 (real-data and length-stress overflow pass) are next.

### Masks (item 9)
masks.json on main: 330 entries, 155 large_area; none PENDING. Every entry has an approver and date (team lead 2026-11-02, -06, -08, -09, -14; project lead 2026-11-08, -09 rulings). Per frame: d1 14, d2 76, d2-loading 41, d2-zoom200 2, d2b 6, d2c 54, d3 2, d5 2, d8 12, m2 2, m3 16, m8 1, m10 12, m12 10, m13 14, m16 11, spec-focus-states 4, w2 1, w3 8, w3c 2, w3d 2, w3e 2, w6 2, components 34. The full table (frame, theme, area_pct, large_area, reason, approver, date) is below.

| Frame | Theme | area_pct | large_area | Kind | Reason | Approved by | Date |
| --- | --- | --- | --- | --- | --- | --- | --- |
| d2b | light | None | False | build-note | D2b change column: 12 px right padding in code; change-cell text boxes exempt from the +-1 px x check only (y, w, h, type and colour still checked). | team lead 2026-11-09 | 2026-11-09 |
| d2b | light | None | False | build-note | D2b Monroe row: add bottom divider + 12 px gap before the footer; the footer region is checked with the measured y offset. | team lead 2026-11-09 | 2026-11-09 |
| d3 | light | None | False | build-note | D3 "What we could not check": 12 px stack gap; paragraph text nodes exempt from string equality (text comes from Figure.cannot_say); font, size, weight, line height and letter spacing still checked. | project lead 2026-11-09 (RUNBOOK §5.0 BN-3 pre-approved; F3 lead rulings) | 2026-11-09 |
| d2b | dark | None | False | build-note | D2b change column: 12 px right padding in code; change-cell text boxes exempt from the +-1 px x check only (y, w, h, type and colour still checked). | team lead 2026-11-09 | 2026-11-09 |
| d2b | dark | None | False | build-note | D2b Monroe row: add bottom divider + 12 px gap before the footer; the footer region is checked with the measured y offset. | team lead 2026-11-09 | 2026-11-09 |
| d3 | dark | None | False | build-note | D3 "What we could not check": 12 px stack gap; paragraph text nodes exempt from string equality (text comes from Figure.cannot_say); font, size, weight, line height and letter spacing still checked. | project lead 2026-11-09 (RUNBOOK §5.0 BN-3 pre-approved; F3 lead rulings) | 2026-11-09 |
| spec-focus-states | light | None | False | colour | ARCH-21 FA4: accent ring fails 1.4.11 (11-ARCHITECTURE:68, --accent on ramp-5 1.35:1 light / 1.02:1 dark) | team lead | 2026-11-02 |
| spec-focus-states | dark | None | False | colour | ARCH-21 FA4: accent ring fails 1.4.11 (11-ARCHITECTURE:68, --accent on ramp-5 1.35:1 light / 1.02:1 dark) | team lead | 2026-11-02 |
| component:stamp--kind-passed | dark | 2.72 | False | pixel | Figma export half-row: the 30.5 px stamp ends on a half pixel; the REST PNG writes the last row at partial alpha, Chromium's half row differs in coverage (team lead ruling 3b, 2026-11-06) | team lead | 2026-11-06 |
| component:stamp--kind-estimate | dark | 2.98 | False | pixel | Figma export half-row: the 30.5 px stamp ends on a half pixel; the REST PNG writes the last row at partial alpha, Chromium's half row differs in coverage (team lead ruling 3b, 2026-11-06) | team lead | 2026-11-06 |
| component:stamp--kind-proxy | light | 7.84 | True | pixel | Figma dash raster: Figma steps the dashes of a dashed stamp in 3 px groups along the top and bottom rows; the build's dasharray (stampDash.ts) is continuous, so the dash ends fall on other pixels (team lead ruling 3c, 20 | team lead | 2026-11-06 |
| component:stamp--kind-illustrative | light | 10.19 | True | pixel | Figma dash raster: Figma steps the dashes of a dashed stamp in 3 px groups along the top and bottom rows; the build's dasharray (stampDash.ts) is continuous, so the dash ends fall on other pixels (team lead ruling 3c, 20 | team lead | 2026-11-06 |
| component:stamp--kind-illustrative | dark | 7.91 | True | pixel | Figma dash raster: Figma steps the dashes of a dashed stamp in 3 px groups along the top and bottom rows; the build's dasharray (stampDash.ts) is continuous, so the dash ends fall on other pixels (team lead ruling 3c, 20 | team lead | 2026-11-06 |
| component:stamp--kind-not-backtested | light | 7.88 | True | pixel | Figma dash raster: Figma steps the dashes of a dashed stamp in 3 px groups along the top and bottom rows; the build's dasharray (stampDash.ts) is continuous, so the dash ends fall on other pixels (team lead ruling 3c, 20 | team lead | 2026-11-06 |
| component:stamp--kind-not-backtested | dark | 4.4 | False | pixel | Figma dash raster: Figma steps the dashes of a dashed stamp in 3 px groups along the top and bottom rows; the build's dasharray (stampDash.ts) is continuous, so the dash ends fall on other pixels (team lead ruling 3c, 20 | team lead | 2026-11-06 |
| component:stamp | light | 1.94 | False | pixel | Figma dash raster: Figma steps the dashes of a dashed stamp in 3 px groups along the top and bottom rows; the build's dasharray (stampDash.ts) is continuous, so the dash ends fall on other pixels (team lead ruling 3c, 20 | team lead | 2026-11-06 |
| component:icon-chart | dark | 3.11 | False | pixel | icon-chart dark: stroke anti-aliasing at 7 pixels over the 2% icon cap (3.11%); the guard holds on every other pixel (team lead ruling 3d, 2026-11-06) | team lead | 2026-11-06 |
| spec-focus-states | light | 0.4 | False | pixel | Figma export half-row: the Spec frame is 246.5 px tall; the REST PNG writes row 246 at partial alpha over the canvas, the 247 px capture renders it whole (team lead ruling 3b, 2026-11-06) | team lead | 2026-11-06 |
| spec-focus-states | dark | 0.4 | False | pixel | Figma export half-row: the Spec frame is 246.5 px tall; the REST PNG writes row 246 at partial alpha over the canvas, the 247 px capture renders it whole (team lead ruling 3b, 2026-11-06) | team lead | 2026-11-06 |
| component:stamp | light | 1.31 | False | pixel | Figma export half-row: the solid 30.5 px Passed (y 58.5) and Estimate (y 143.5) stamps of the light set sheet start and end on half pixels; the REST PNG writes those rows at partial alpha, Chromium's half rows differ in  | team lead | 2026-11-06 |
| component:source-marker | light | 0.62 | False | pixel | Source marker light: anti-aliasing at 2 pixels of the circle edge (team lead ruling 2c, 2026-11-06) | team lead | 2026-11-06 |
| d1 | light | None | False | build-condition | build condition final-approval.md:105 | team lead 2026-11-08 | 2026-11-08 |
| d1 | light | None | False | build-condition | build condition final-approval.md:105 | team lead 2026-11-08 | 2026-11-08 |
| d1 | dark | None | False | build-condition | build condition final-approval.md:105 | team lead 2026-11-08 | 2026-11-08 |
| d1 | dark | None | False | build-condition | build condition final-approval.md:105 | team lead 2026-11-08 | 2026-11-08 |
| d1 | light | None | False | pixel | D1 Counties map context (out-of-state outlines): the Figma vector has no geometry in the repo (V06 flMapData context is empty), so the build draws no shape there; the keyed box keeps its geometry check (Session F2, TEAM  | team lead 2026-11-08 | 2026-11-08 |
| d1 | dark | None | False | pixel | D1 Counties map context (out-of-state outlines): the Figma vector has no geometry in the repo (V06 flMapData context is empty), so the build draws no shape there; the keyed box keeps its geometry check (Session F2, TEAM  | team lead 2026-11-08 | 2026-11-08 |
| d1 | light | None | False | pixel | V06 county geometry, Figma vector simplified | project lead 2026-11-08 (STATUS F2r pixel items) | 2026-11-08 |
| d1 | light | None | False | pixel | V06 county geometry, Figma vector simplified | project lead 2026-11-08 (STATUS F2r pixel items) | 2026-11-08 |
| d1 | light | None | False | pixel | V06 county geometry, Figma vector simplified | project lead 2026-11-08 (STATUS F2r pixel items) | 2026-11-08 |
| m12 | light | None | False | pixel | Figma frame slip (F2 item 17) | project lead 2026-11-08 (STATUS F2r pixel items) | 2026-11-08 |
| m12 | light | None | False | pixel | Figma frame slip (F2 item 17) | project lead 2026-11-08 (STATUS F2r pixel items) | 2026-11-08 |
| m12 | light | None | False | pixel | D5 icon | project lead 2026-11-08 (STATUS F2r pixel items) | 2026-11-08 |
| m12 | light | None | False | pixel | D5 icon | project lead 2026-11-08 (STATUS F2r pixel items) | 2026-11-08 |
| m12 | light | None | False | pixel | D5 icon | project lead 2026-11-08 (STATUS F2r pixel items) | 2026-11-08 |
| d1 | dark | None | False | pixel | V06 county geometry, Figma vector simplified | project lead 2026-11-08 (STATUS F2r pixel items) | 2026-11-08 |
| d1 | dark | None | False | pixel | V06 county geometry, Figma vector simplified | project lead 2026-11-08 (STATUS F2r pixel items) | 2026-11-08 |
| d1 | dark | None | False | pixel | V06 county geometry, Figma vector simplified | project lead 2026-11-08 (STATUS F2r pixel items) | 2026-11-08 |
| m12 | dark | None | False | pixel | Figma frame slip (F2 item 17) | project lead 2026-11-08 (STATUS F2r pixel items) | 2026-11-08 |
| m12 | dark | None | False | pixel | Figma frame slip (F2 item 17) | project lead 2026-11-08 (STATUS F2r pixel items) | 2026-11-08 |
| m12 | dark | None | False | pixel | D5 icon | project lead 2026-11-08 (STATUS F2r pixel items) | 2026-11-08 |
| m12 | dark | None | False | pixel | D5 icon | project lead 2026-11-08 (STATUS F2r pixel items) | 2026-11-08 |
| m12 | dark | None | False | pixel | D5 icon | project lead 2026-11-08 (STATUS F2r pixel items) | 2026-11-08 |
| d1 | light | None | False | pixel | V06 county geometry, Figma vector simplified | project lead 2026-11-08 (STATUS F2r pixel items 2) | 2026-11-08 |
| d1 | dark | None | False | pixel | V06 county geometry, Figma vector simplified | project lead 2026-11-08 (STATUS F2r pixel items 2) | 2026-11-08 |
| w3 | light | None | False | pixel | design gap: no frame draws a reviewer input (lead decision 2026-11-08) | team lead 2026-11-08 | 2026-11-08 |
| w3 | dark | None | False | pixel | design gap: no frame draws a reviewer input (lead decision 2026-11-08) | team lead 2026-11-08 | 2026-11-08 |
| w3c | light | None | False | pixel | design gap: no frame draws a reviewer input (lead decision 2026-11-08) | team lead 2026-11-08 | 2026-11-08 |
| w3c | dark | None | False | pixel | design gap: no frame draws a reviewer input (lead decision 2026-11-08) | team lead 2026-11-08 | 2026-11-08 |
| w3d | light | None | False | pixel | design gap: no frame draws a reviewer input (lead decision 2026-11-08) | team lead 2026-11-08 | 2026-11-08 |
| w3d | dark | None | False | pixel | design gap: no frame draws a reviewer input (lead decision 2026-11-08) | team lead 2026-11-08 | 2026-11-08 |
| w3e | light | None | False | pixel | design gap: no frame draws a reviewer input (lead decision 2026-11-08) | team lead 2026-11-08 | 2026-11-08 |
| w3e | dark | None | False | pixel | design gap: no frame draws a reviewer input (lead decision 2026-11-08) | team lead 2026-11-08 | 2026-11-08 |
| w6 | light | None | False | pixel | build condition (final-approval.md:35 and :105): the W6 strip is drawn from W6's own run values (state[] p10, median, p90) with value ticks, never D2's strip, so it cannot match the drawn 20-dot strip | team lead 2026-11-08 | 2026-11-08 |
| w6 | dark | None | False | pixel | build condition (final-approval.md:35 and :105): the W6 strip is drawn from W6's own run values (state[] p10, median, p90) with value ticks, never D2's strip, so it cannot match the drawn 20-dot strip | team lead 2026-11-08 | 2026-11-08 |
| w2 | light | None | False | pixel | text-driven layout shift: job-tray clock icon dx -0.8 (TW-w2-light tray geometry) | team lead 2026-11-08 | 2026-11-08 |
| w3 | light | None | False | pixel | pill follows text-driven Review bar, +2 px (lead decision "F5r w3 pill mask", 2026-11-08) | team lead 2026-11-08 | 2026-11-08 |
| w3 | dark | None | False | pixel | sub-pixel snap: R-15 chip at y 216.5 | team lead 2026-11-08 | 2026-11-08 |
| m8 | light | None | False | pixel | sub-pixel snap: Workbench tag at y 17.5 | team lead 2026-11-08 | 2026-11-08 |
| w3 | light | None | False | pixel | sub-pixel snap: Approve A top edge at y 565.5 | team lead 2026-11-08 | 2026-11-08 |
| w3 | light | None | False | pixel | sub-pixel snap: R-15 chip at y 216.5 | team lead 2026-11-08 | 2026-11-08 |
| w3 | light | None | False | pixel | sub-pixel snap: Read checkbox tick at 895.5,538.5 | team lead 2026-11-08 | 2026-11-08 |
| w3 | light | None | False | pixel | text-driven Pending pill right end (Frame[1] dw -4.3) | team lead 2026-11-08 | 2026-11-08 |
| d2 | light | None | True | pixel | V06 county geometry (cb_2025 display build) differs from the Figma county vector | team lead 2026-11-09 | 2026-11-09 |
| d2 | light | None | True | pixel | V06 county geometry (cb_2025 display build) differs from the Figma county vector | team lead 2026-11-09 | 2026-11-09 |
| d2 | light | None | True | pixel | V06 county geometry (cb_2025 display build) differs from the Figma county vector | team lead 2026-11-09 | 2026-11-09 |
| d2 | light | None | True | pixel | V06 county geometry (cb_2025 display build) differs from the Figma county vector | team lead 2026-11-09 | 2026-11-09 |
| d2 | light | None | True | pixel | V06 county geometry (cb_2025 display build) differs from the Figma county vector | team lead 2026-11-09 | 2026-11-09 |
| d2 | light | None | True | pixel | V06 county geometry (cb_2025 display build) differs from the Figma county vector | team lead 2026-11-09 | 2026-11-09 |
| d2 | light | None | True | pixel | V06 county geometry (cb_2025 display build) differs from the Figma county vector | team lead 2026-11-09 | 2026-11-09 |
| d2 | light | None | True | pixel | V06 county geometry (cb_2025 display build) differs from the Figma county vector | team lead 2026-11-09 | 2026-11-09 |
| d2 | light | None | True | pixel | V06 county geometry (cb_2025 display build) differs from the Figma county vector | team lead 2026-11-09 | 2026-11-09 |
| d2 | light | None | True | pixel | V06 county geometry (cb_2025 display build) differs from the Figma county vector | team lead 2026-11-09 | 2026-11-09 |
| d2 | light | None | True | pixel | V06 county geometry (cb_2025 display build) differs from the Figma county vector | team lead 2026-11-09 | 2026-11-09 |
| d2 | light | None | True | pixel | V06 county geometry (cb_2025 display build) differs from the Figma county vector | team lead 2026-11-09 | 2026-11-09 |
| d2 | light | None | True | pixel | V06 county geometry (cb_2025 display build) differs from the Figma county vector | team lead 2026-11-09 | 2026-11-09 |
| d2 | light | None | True | pixel | V06 county geometry (cb_2025 display build) differs from the Figma county vector | team lead 2026-11-09 | 2026-11-09 |
| d2 | light | None | True | pixel | V06 county geometry (cb_2025 display build) differs from the Figma county vector | team lead 2026-11-09 | 2026-11-09 |
| d2 | light | None | True | pixel | V06 county geometry (cb_2025 display build) differs from the Figma county vector | team lead 2026-11-09 | 2026-11-09 |
| d2 | dark | None | True | pixel | V06 county geometry (cb_2025 display build) differs from the Figma county vector | team lead 2026-11-09 | 2026-11-09 |
| d2 | dark | None | True | pixel | V06 county geometry (cb_2025 display build) differs from the Figma county vector | team lead 2026-11-09 | 2026-11-09 |
| d2 | dark | None | True | pixel | V06 county geometry (cb_2025 display build) differs from the Figma county vector | team lead 2026-11-09 | 2026-11-09 |
| d2 | dark | None | True | pixel | V06 county geometry (cb_2025 display build) differs from the Figma county vector | team lead 2026-11-09 | 2026-11-09 |
| d2 | dark | None | True | pixel | V06 county geometry (cb_2025 display build) differs from the Figma county vector | team lead 2026-11-09 | 2026-11-09 |
| d2 | dark | None | True | pixel | V06 county geometry (cb_2025 display build) differs from the Figma county vector | team lead 2026-11-09 | 2026-11-09 |
| d2 | dark | None | True | pixel | V06 county geometry (cb_2025 display build) differs from the Figma county vector | team lead 2026-11-09 | 2026-11-09 |
| d2 | dark | None | True | pixel | V06 county geometry (cb_2025 display build) differs from the Figma county vector | team lead 2026-11-09 | 2026-11-09 |
| d2 | dark | None | True | pixel | V06 county geometry (cb_2025 display build) differs from the Figma county vector | team lead 2026-11-09 | 2026-11-09 |
| d2 | dark | None | True | pixel | V06 county geometry (cb_2025 display build) differs from the Figma county vector | team lead 2026-11-09 | 2026-11-09 |
| d2 | dark | None | True | pixel | V06 county geometry (cb_2025 display build) differs from the Figma county vector | team lead 2026-11-09 | 2026-11-09 |
| d2 | dark | None | True | pixel | V06 county geometry (cb_2025 display build) differs from the Figma county vector | team lead 2026-11-09 | 2026-11-09 |
| d2 | dark | None | True | pixel | V06 county geometry (cb_2025 display build) differs from the Figma county vector | team lead 2026-11-09 | 2026-11-09 |
| d2 | dark | None | True | pixel | V06 county geometry (cb_2025 display build) differs from the Figma county vector | team lead 2026-11-09 | 2026-11-09 |
| d2 | dark | None | True | pixel | V06 county geometry (cb_2025 display build) differs from the Figma county vector | team lead 2026-11-09 | 2026-11-09 |
| d2 | dark | None | True | pixel | V06 county geometry (cb_2025 display build) differs from the Figma county vector | team lead 2026-11-09 | 2026-11-09 |
| d2c | light | None | True | pixel | V06 county geometry (cb_2025 display build) differs from the Figma county vector | team lead 2026-11-09 | 2026-11-09 |
| d2c | light | None | True | pixel | V06 county geometry (cb_2025 display build) differs from the Figma county vector | team lead 2026-11-09 | 2026-11-09 |
| d2c | light | None | True | pixel | V06 county geometry (cb_2025 display build) differs from the Figma county vector | team lead 2026-11-09 | 2026-11-09 |
| d2c | light | None | True | pixel | V06 county geometry (cb_2025 display build) differs from the Figma county vector | team lead 2026-11-09 | 2026-11-09 |
| d2c | light | None | True | pixel | V06 county geometry (cb_2025 display build) differs from the Figma county vector | team lead 2026-11-09 | 2026-11-09 |
| d2c | light | None | True | pixel | V06 county geometry (cb_2025 display build) differs from the Figma county vector | team lead 2026-11-09 | 2026-11-09 |
| d2c | light | None | True | pixel | V06 county geometry (cb_2025 display build) differs from the Figma county vector | team lead 2026-11-09 | 2026-11-09 |
| d2c | light | None | True | pixel | V06 county geometry (cb_2025 display build) differs from the Figma county vector | team lead 2026-11-09 | 2026-11-09 |
| d2c | light | None | True | pixel | V06 county geometry (cb_2025 display build) differs from the Figma county vector | team lead 2026-11-09 | 2026-11-09 |
| d2c | light | None | True | pixel | V06 county geometry (cb_2025 display build) differs from the Figma county vector | team lead 2026-11-09 | 2026-11-09 |
| d2c | light | None | True | pixel | V06 county geometry (cb_2025 display build) differs from the Figma county vector | team lead 2026-11-09 | 2026-11-09 |
| d2c | light | None | True | pixel | V06 county geometry (cb_2025 display build) differs from the Figma county vector | team lead 2026-11-09 | 2026-11-09 |
| d2c | light | None | True | pixel | V06 county geometry (cb_2025 display build) differs from the Figma county vector | team lead 2026-11-09 | 2026-11-09 |
| d2c | light | None | True | pixel | V06 county geometry (cb_2025 display build) differs from the Figma county vector | team lead 2026-11-09 | 2026-11-09 |
| d2c | light | None | True | pixel | V06 county geometry (cb_2025 display build) differs from the Figma county vector | team lead 2026-11-09 | 2026-11-09 |
| d2c | light | None | True | pixel | V06 county geometry (cb_2025 display build) differs from the Figma county vector | team lead 2026-11-09 | 2026-11-09 |
| d2c | dark | None | True | pixel | V06 county geometry (cb_2025 display build) differs from the Figma county vector | team lead 2026-11-09 | 2026-11-09 |
| d2c | dark | None | True | pixel | V06 county geometry (cb_2025 display build) differs from the Figma county vector | team lead 2026-11-09 | 2026-11-09 |
| d2c | dark | None | True | pixel | V06 county geometry (cb_2025 display build) differs from the Figma county vector | team lead 2026-11-09 | 2026-11-09 |
| d2c | dark | None | True | pixel | V06 county geometry (cb_2025 display build) differs from the Figma county vector | team lead 2026-11-09 | 2026-11-09 |
| d2c | dark | None | True | pixel | V06 county geometry (cb_2025 display build) differs from the Figma county vector | team lead 2026-11-09 | 2026-11-09 |
| d2c | dark | None | True | pixel | V06 county geometry (cb_2025 display build) differs from the Figma county vector | team lead 2026-11-09 | 2026-11-09 |
| d2c | dark | None | True | pixel | V06 county geometry (cb_2025 display build) differs from the Figma county vector | team lead 2026-11-09 | 2026-11-09 |
| d2c | dark | None | True | pixel | V06 county geometry (cb_2025 display build) differs from the Figma county vector | team lead 2026-11-09 | 2026-11-09 |
| d2c | dark | None | True | pixel | V06 county geometry (cb_2025 display build) differs from the Figma county vector | team lead 2026-11-09 | 2026-11-09 |
| d2c | dark | None | True | pixel | V06 county geometry (cb_2025 display build) differs from the Figma county vector | team lead 2026-11-09 | 2026-11-09 |
| d2c | dark | None | True | pixel | V06 county geometry (cb_2025 display build) differs from the Figma county vector | team lead 2026-11-09 | 2026-11-09 |
| d2c | dark | None | True | pixel | V06 county geometry (cb_2025 display build) differs from the Figma county vector | team lead 2026-11-09 | 2026-11-09 |
| d2c | dark | None | True | pixel | V06 county geometry (cb_2025 display build) differs from the Figma county vector | team lead 2026-11-09 | 2026-11-09 |
| d2c | dark | None | True | pixel | V06 county geometry (cb_2025 display build) differs from the Figma county vector | team lead 2026-11-09 | 2026-11-09 |
| d2c | dark | None | True | pixel | V06 county geometry (cb_2025 display build) differs from the Figma county vector | team lead 2026-11-09 | 2026-11-09 |
| d2c | dark | None | True | pixel | V06 county geometry (cb_2025 display build) differs from the Figma county vector | team lead 2026-11-09 | 2026-11-09 |
| d2-loading | light | None | True | pixel | V06 county geometry (cb_2025 display build) differs from the Figma county vector | team lead 2026-11-09 | 2026-11-09 |
| d2-loading | light | None | True | pixel | V06 county geometry (cb_2025 display build) differs from the Figma county vector | team lead 2026-11-09 | 2026-11-09 |
| d2-loading | light | None | True | pixel | V06 county geometry (cb_2025 display build) differs from the Figma county vector | team lead 2026-11-09 | 2026-11-09 |
| d2-loading | light | None | True | pixel | V06 county geometry (cb_2025 display build) differs from the Figma county vector | team lead 2026-11-09 | 2026-11-09 |
| d2-loading | light | None | True | pixel | V06 county geometry (cb_2025 display build) differs from the Figma county vector | team lead 2026-11-09 | 2026-11-09 |
| d2-loading | light | None | True | pixel | V06 county geometry (cb_2025 display build) differs from the Figma county vector | team lead 2026-11-09 | 2026-11-09 |
| d2-loading | light | None | True | pixel | V06 county geometry (cb_2025 display build) differs from the Figma county vector | team lead 2026-11-09 | 2026-11-09 |
| d2-loading | light | None | True | pixel | V06 county geometry (cb_2025 display build) differs from the Figma county vector | team lead 2026-11-09 | 2026-11-09 |
| d2-loading | light | None | True | pixel | V06 county geometry (cb_2025 display build) differs from the Figma county vector | team lead 2026-11-09 | 2026-11-09 |
| d2-loading | light | None | True | pixel | V06 county geometry (cb_2025 display build) differs from the Figma county vector | team lead 2026-11-09 | 2026-11-09 |
| d2-loading | light | None | True | pixel | V06 county geometry (cb_2025 display build) differs from the Figma county vector | team lead 2026-11-09 | 2026-11-09 |
| d2-loading | light | None | True | pixel | V06 county geometry (cb_2025 display build) differs from the Figma county vector | team lead 2026-11-09 | 2026-11-09 |
| d2-loading | light | None | True | pixel | V06 county geometry (cb_2025 display build) differs from the Figma county vector | team lead 2026-11-09 | 2026-11-09 |
| d2-loading | light | None | True | pixel | V06 county geometry (cb_2025 display build) differs from the Figma county vector | team lead 2026-11-09 | 2026-11-09 |
| d2-loading | light | None | True | pixel | V06 county geometry (cb_2025 display build) differs from the Figma county vector | team lead 2026-11-09 | 2026-11-09 |
| d2-loading | light | None | True | pixel | V06 county geometry (cb_2025 display build) differs from the Figma county vector | team lead 2026-11-09 | 2026-11-09 |
| d2-loading | dark | None | True | pixel | V06 county geometry (cb_2025 display build) differs from the Figma county vector | team lead 2026-11-09 | 2026-11-09 |
| d2-loading | dark | None | True | pixel | V06 county geometry (cb_2025 display build) differs from the Figma county vector | team lead 2026-11-09 | 2026-11-09 |
| d2-loading | dark | None | True | pixel | V06 county geometry (cb_2025 display build) differs from the Figma county vector | team lead 2026-11-09 | 2026-11-09 |
| d2-loading | dark | None | True | pixel | V06 county geometry (cb_2025 display build) differs from the Figma county vector | team lead 2026-11-09 | 2026-11-09 |
| d2-loading | dark | None | True | pixel | V06 county geometry (cb_2025 display build) differs from the Figma county vector | team lead 2026-11-09 | 2026-11-09 |
| d2-loading | dark | None | True | pixel | V06 county geometry (cb_2025 display build) differs from the Figma county vector | team lead 2026-11-09 | 2026-11-09 |
| d2-loading | dark | None | True | pixel | V06 county geometry (cb_2025 display build) differs from the Figma county vector | team lead 2026-11-09 | 2026-11-09 |
| d2-loading | dark | None | True | pixel | V06 county geometry (cb_2025 display build) differs from the Figma county vector | team lead 2026-11-09 | 2026-11-09 |
| d2-loading | dark | None | True | pixel | V06 county geometry (cb_2025 display build) differs from the Figma county vector | team lead 2026-11-09 | 2026-11-09 |
| d2-loading | dark | None | True | pixel | V06 county geometry (cb_2025 display build) differs from the Figma county vector | team lead 2026-11-09 | 2026-11-09 |
| d2-loading | dark | None | True | pixel | V06 county geometry (cb_2025 display build) differs from the Figma county vector | team lead 2026-11-09 | 2026-11-09 |
| d2-loading | dark | None | True | pixel | V06 county geometry (cb_2025 display build) differs from the Figma county vector | team lead 2026-11-09 | 2026-11-09 |
| d2-loading | dark | None | True | pixel | V06 county geometry (cb_2025 display build) differs from the Figma county vector | team lead 2026-11-09 | 2026-11-09 |
| d2-loading | dark | None | True | pixel | V06 county geometry (cb_2025 display build) differs from the Figma county vector | team lead 2026-11-09 | 2026-11-09 |
| d2-loading | dark | None | True | pixel | V06 county geometry (cb_2025 display build) differs from the Figma county vector | team lead 2026-11-09 | 2026-11-09 |
| d2-loading | dark | None | True | pixel | V06 county geometry (cb_2025 display build) differs from the Figma county vector | team lead 2026-11-09 | 2026-11-09 |
| m3 | light | None | True | pixel | V06 county geometry (cb_2025 display build) differs from the Figma county vector | team lead 2026-11-09 | 2026-11-09 |
| m3 | light | None | True | pixel | V06 county geometry (cb_2025 display build) differs from the Figma county vector | team lead 2026-11-09 | 2026-11-09 |
| m3 | light | None | True | pixel | V06 county geometry (cb_2025 display build) differs from the Figma county vector | team lead 2026-11-09 | 2026-11-09 |
| m3 | light | None | True | pixel | V06 county geometry (cb_2025 display build) differs from the Figma county vector | team lead 2026-11-09 | 2026-11-09 |
| m3 | light | None | True | pixel | V06 county geometry (cb_2025 display build) differs from the Figma county vector | team lead 2026-11-09 | 2026-11-09 |
| m3 | dark | None | True | pixel | V06 county geometry (cb_2025 display build) differs from the Figma county vector | team lead 2026-11-09 | 2026-11-09 |
| m3 | dark | None | True | pixel | V06 county geometry (cb_2025 display build) differs from the Figma county vector | team lead 2026-11-09 | 2026-11-09 |
| m3 | dark | None | True | pixel | V06 county geometry (cb_2025 display build) differs from the Figma county vector | team lead 2026-11-09 | 2026-11-09 |
| m3 | dark | None | True | pixel | V06 county geometry (cb_2025 display build) differs from the Figma county vector | team lead 2026-11-09 | 2026-11-09 |
| m3 | dark | None | True | pixel | V06 county geometry (cb_2025 display build) differs from the Figma county vector | team lead 2026-11-09 | 2026-11-09 |
| m10 | light | None | True | pixel | V06 county geometry (cb_2025 display build) differs from the Figma county vector | team lead 2026-11-09 | 2026-11-09 |
| m10 | light | None | True | pixel | V06 county geometry (cb_2025 display build) differs from the Figma county vector | team lead 2026-11-09 | 2026-11-09 |
| m10 | light | None | True | pixel | V06 county geometry (cb_2025 display build) differs from the Figma county vector | team lead 2026-11-09 | 2026-11-09 |
| m10 | light | None | True | pixel | V06 county geometry (cb_2025 display build) differs from the Figma county vector | team lead 2026-11-09 | 2026-11-09 |
| m10 | light | None | True | pixel | V06 county geometry (cb_2025 display build) differs from the Figma county vector | team lead 2026-11-09 | 2026-11-09 |
| m10 | dark | None | True | pixel | V06 county geometry (cb_2025 display build) differs from the Figma county vector | team lead 2026-11-09 | 2026-11-09 |
| m10 | dark | None | True | pixel | V06 county geometry (cb_2025 display build) differs from the Figma county vector | team lead 2026-11-09 | 2026-11-09 |
| m10 | dark | None | True | pixel | V06 county geometry (cb_2025 display build) differs from the Figma county vector | team lead 2026-11-09 | 2026-11-09 |
| m10 | dark | None | True | pixel | V06 county geometry (cb_2025 display build) differs from the Figma county vector | team lead 2026-11-09 | 2026-11-09 |
| m10 | dark | None | True | pixel | V06 county geometry (cb_2025 display build) differs from the Figma county vector | team lead 2026-11-09 | 2026-11-09 |
| m16 | light | None | True | pixel | V06 county geometry (cb_2025 display build) differs from the Figma county vector | team lead 2026-11-09 | 2026-11-09 |
| m16 | light | None | True | pixel | V06 county geometry (cb_2025 display build) differs from the Figma county vector | team lead 2026-11-09 | 2026-11-09 |
| m16 | light | None | True | pixel | V06 county geometry (cb_2025 display build) differs from the Figma county vector | team lead 2026-11-09 | 2026-11-09 |
| m16 | light | None | True | pixel | V06 county geometry (cb_2025 display build) differs from the Figma county vector | team lead 2026-11-09 | 2026-11-09 |
| m16 | light | None | True | pixel | V06 county geometry (cb_2025 display build) differs from the Figma county vector | team lead 2026-11-09 | 2026-11-09 |
| m16 | dark | None | True | pixel | V06 county geometry (cb_2025 display build) differs from the Figma county vector | team lead 2026-11-09 | 2026-11-09 |
| m16 | dark | None | True | pixel | V06 county geometry (cb_2025 display build) differs from the Figma county vector | team lead 2026-11-09 | 2026-11-09 |
| m16 | dark | None | True | pixel | V06 county geometry (cb_2025 display build) differs from the Figma county vector | team lead 2026-11-09 | 2026-11-09 |
| m16 | dark | None | True | pixel | V06 county geometry (cb_2025 display build) differs from the Figma county vector | team lead 2026-11-09 | 2026-11-09 |
| m16 | dark | None | True | pixel | V06 county geometry (cb_2025 display build) differs from the Figma county vector | team lead 2026-11-09 | 2026-11-09 |
| m2 | light | None | True | build-condition | M2 build condition: the map fits the 390 px frame (final-approval.md:105) | team lead 2026-11-09 | 2026-11-09 |
| m2 | dark | None | True | build-condition | M2 build condition: the map fits the 390 px frame (final-approval.md:105) | team lead 2026-11-09 | 2026-11-09 |
| d2 | light | None | False | pixel | Fractional Figma frame height: the PNG's last row is half transparent (alpha 128), which a screenshot cannot draw | project lead 2026-11-09 (F3 lead rulings: half-pixel row masks) | 2026-11-09 |
| d2 | dark | None | False | pixel | Fractional Figma frame height: the PNG's last row is half transparent (alpha 128), which a screenshot cannot draw | project lead 2026-11-09 (F3 lead rulings: half-pixel row masks) | 2026-11-09 |
| d2b | light | None | False | pixel | Fractional Figma frame height: the PNG's last row is half transparent (alpha 128), which a screenshot cannot draw | project lead 2026-11-09 (F3 lead rulings: half-pixel row masks) | 2026-11-09 |
| d2b | dark | None | False | pixel | Fractional Figma frame height: the PNG's last row is half transparent (alpha 128), which a screenshot cannot draw | project lead 2026-11-09 (F3 lead rulings: half-pixel row masks) | 2026-11-09 |
| d2c | light | None | False | pixel | Fractional Figma frame height: the PNG's last row is half transparent (alpha 128), which a screenshot cannot draw | project lead 2026-11-09 (F3 lead rulings: half-pixel row masks) | 2026-11-09 |
| d2c | dark | None | False | pixel | Fractional Figma frame height: the PNG's last row is half transparent (alpha 128), which a screenshot cannot draw | project lead 2026-11-09 (F3 lead rulings: half-pixel row masks) | 2026-11-09 |
| d2-zoom200 | light | None | False | pixel | Fractional Figma frame height: the PNG's last row is half transparent (alpha 128), which a screenshot cannot draw | project lead 2026-11-09 (F3 lead rulings: half-pixel row masks) | 2026-11-09 |
| d2-zoom200 | dark | None | False | pixel | Fractional Figma frame height: the PNG's last row is half transparent (alpha 128), which a screenshot cannot draw | project lead 2026-11-09 (F3 lead rulings: half-pixel row masks) | 2026-11-09 |
| m10 | light | None | False | pixel | Fractional Figma frame height: the PNG's last row is half transparent (alpha 128), which a screenshot cannot draw | project lead 2026-11-09 (F3 lead rulings: half-pixel row masks) | 2026-11-09 |
| m10 | dark | None | False | pixel | Fractional Figma frame height: the PNG's last row is half transparent (alpha 128), which a screenshot cannot draw | project lead 2026-11-09 (F3 lead rulings: half-pixel row masks) | 2026-11-09 |
| d2 | dark | None | False | pixel | 8 x 8 tile check: map county edges (V06 outline vs Figma vector) at the Florida north border, plus one Georgia county line the Figma context draws and the build does not (team lead: state outlines only) (lead ruling STAT | project lead 2026-11-09 (inside team lead F3 masks) | 2026-11-09 |
| d2 | light | None | False | pixel | 8 x 8 tile check: map county edges (V06 outline vs Figma vector) at the Florida north border, plus one Georgia county line the Figma context draws and the build does not (team lead: state outlines only) (lead ruling STAT | project lead 2026-11-09 (inside team lead F3 masks) | 2026-11-09 |
| m3 | light | None | False | pixel | 8 x 8 tile check: map county edges (V06 coast vs Figma vector) at Charlotte Harbor (lead ruling STATUS 'F3 masks round 2': kept as a mask, no Georgia/Alabama county lines drawn) | project lead 2026-11-09 (inside team lead F3 masks) | 2026-11-09 |
| d2 | light | None | False | pixel | 8 x 8 tile check: map county edges (V06 outline vs Figma vector) at the Florida north border, plus one Georgia county line the Figma context draws and the build does not (team lead: state outlines only) (lead ruling STAT | project lead 2026-11-09 (inside team lead F3 masks) | 2026-11-09 |
| d2 | light | None | False | pixel | 8 x 8 tile check: map county edge of c12071 Lee (V06 cb_2025 coast or county line vs the Figma vector) | project lead 2026-11-09 (inside team lead F3 masks; STATUS F3 masks round 3) | 2026-11-09 |
| d2 | light | None | False | pixel | 8 x 8 tile check: map county edge of c12071 Lee (V06 cb_2025 coast or county line vs the Figma vector) | project lead 2026-11-09 (inside team lead F3 masks; STATUS F3 masks round 3) | 2026-11-09 |
| d2 | light | None | False | pixel | 8 x 8 tile check: map county edge of c12071 Lee (V06 cb_2025 coast or county line vs the Figma vector) | project lead 2026-11-09 (inside team lead F3 masks; STATUS F3 masks round 3) | 2026-11-09 |
| d2 | light | None | False | pixel | 8 x 8 tile check: map county edge of c12071 Lee (V06 cb_2025 coast or county line vs the Figma vector) | project lead 2026-11-09 (inside team lead F3 masks; STATUS F3 masks round 3) | 2026-11-09 |
| d2 | light | None | False | pixel | 8 x 8 tile check: map county edge of c12071 Lee (V06 cb_2025 coast or county line vs the Figma vector) | project lead 2026-11-09 (inside team lead F3 masks; STATUS F3 masks round 3) | 2026-11-09 |
| d2 | light | None | False | pixel | 8 x 8 tile check: map county edge of c12045 Gulf (V06 cb_2025 coast or county line vs the Figma vector) | project lead 2026-11-09 (inside team lead F3 masks; STATUS F3 masks round 3) | 2026-11-09 |
| d2 | light | None | False | pixel | 8 x 8 tile check: map county edge of c12015 Charlotte (V06 cb_2025 coast or county line vs the Figma vector) | project lead 2026-11-09 (inside team lead F3 masks; STATUS F3 masks round 3) | 2026-11-09 |
| d2 | light | None | False | pixel | 8 x 8 tile check: map county edge of c12045 Gulf (V06 cb_2025 coast or county line vs the Figma vector) | project lead 2026-11-09 (inside team lead F3 masks; STATUS F3 masks round 3) | 2026-11-09 |
| d2 | light | None | False | pixel | 8 x 8 tile check: map county edge of c12037 Franklin (V06 cb_2025 coast or county line vs the Figma vector) | project lead 2026-11-09 (inside team lead F3 masks; STATUS F3 masks round 3) | 2026-11-09 |
| d2 | light | None | False | pixel | 8 x 8 tile check: map county edge of c12037 Franklin (V06 cb_2025 coast or county line vs the Figma vector) | project lead 2026-11-09 (inside team lead F3 masks; STATUS F3 masks round 3) | 2026-11-09 |
| d2 | light | None | False | pixel | 8 x 8 tile check: map county edge of c12045 Gulf (V06 cb_2025 coast or county line vs the Figma vector) | project lead 2026-11-09 (inside team lead F3 masks; STATUS F3 masks round 3) | 2026-11-09 |
| d2 | light | None | False | pixel | 8 x 8 tile check: map county edge of c12037 Franklin (V06 cb_2025 coast or county line vs the Figma vector) | project lead 2026-11-09 (inside team lead F3 masks; STATUS F3 masks round 3) | 2026-11-09 |
| d2 | light | None | False | pixel | 8 x 8 tile check: map county edge of c12007 Bradford (V06 cb_2025 coast or county line vs the Figma vector) | project lead 2026-11-09 (inside team lead F3 masks; STATUS F3 masks round 3) | 2026-11-09 |
| d2 | light | None | False | pixel | 8 x 8 tile check: map county edge of c12045 Gulf (V06 cb_2025 coast or county line vs the Figma vector) | project lead 2026-11-09 (inside team lead F3 masks; STATUS F3 masks round 3) | 2026-11-09 |
| d2 | light | None | False | pixel | 8 x 8 tile check: map county edge of c12001 Alachua (V06 cb_2025 coast or county line vs the Figma vector) | project lead 2026-11-09 (inside team lead F3 masks; STATUS F3 masks round 3) | 2026-11-09 |
| d2 | light | None | False | pixel | 8 x 8 tile check: map county edge of c12073 Leon (V06 cb_2025 coast or county line vs the Figma vector) | project lead 2026-11-09 (inside team lead F3 masks; STATUS F3 masks round 3) | 2026-11-09 |
| d2 | light | None | False | pixel | 8 x 8 tile check: toggle icon half-pixel SVG raster (sub-pixel snap, precedent F5r) | project lead 2026-11-09 (inside team lead F3 masks; STATUS F3 masks round 3) | 2026-11-09 |
| d2 | light | None | False | pixel | 8 x 8 tile check: map county edge of c12095 Orange (V06 cb_2025 coast or county line vs the Figma vector) | project lead 2026-11-09 (inside team lead F3 masks; STATUS F3 masks round 3) | 2026-11-09 |
| d2 | light | None | False | pixel | 8 x 8 tile check: toggle icon half-pixel SVG raster (sub-pixel snap, precedent F5r) | project lead 2026-11-09 (inside team lead F3 masks; STATUS F3 masks round 3) | 2026-11-09 |
| d2 | dark | None | False | pixel | 8 x 8 tile check: map county edge of c12071 Lee (V06 cb_2025 coast or county line vs the Figma vector) | project lead 2026-11-09 (inside team lead F3 masks; STATUS F3 masks round 3) | 2026-11-09 |
| d2 | dark | None | False | pixel | 8 x 8 tile check: map county edge of c12071 Lee (V06 cb_2025 coast or county line vs the Figma vector) | project lead 2026-11-09 (inside team lead F3 masks; STATUS F3 masks round 3) | 2026-11-09 |
| d2 | dark | None | False | pixel | 8 x 8 tile check: map county edge of c12071 Lee (V06 cb_2025 coast or county line vs the Figma vector) | project lead 2026-11-09 (inside team lead F3 masks; STATUS F3 masks round 3) | 2026-11-09 |
| d2 | dark | None | False | pixel | 8 x 8 tile check: map county edge of c12071 Lee (V06 cb_2025 coast or county line vs the Figma vector) | project lead 2026-11-09 (inside team lead F3 masks; STATUS F3 masks round 3) | 2026-11-09 |
| d2 | dark | None | False | pixel | 8 x 8 tile check: map county edge of c12071 Lee (V06 cb_2025 coast or county line vs the Figma vector) | project lead 2026-11-09 (inside team lead F3 masks; STATUS F3 masks round 3) | 2026-11-09 |
| d2 | dark | None | False | pixel | 8 x 8 tile check: map county edge of c12045 Gulf (V06 cb_2025 coast or county line vs the Figma vector) | project lead 2026-11-09 (inside team lead F3 masks; STATUS F3 masks round 3) | 2026-11-09 |
| d2 | dark | None | False | pixel | 8 x 8 tile check: map county edge of c12015 Charlotte (V06 cb_2025 coast or county line vs the Figma vector) | project lead 2026-11-09 (inside team lead F3 masks; STATUS F3 masks round 3) | 2026-11-09 |
| d2 | dark | None | False | pixel | 8 x 8 tile check: map county edge of c12045 Gulf (V06 cb_2025 coast or county line vs the Figma vector) | project lead 2026-11-09 (inside team lead F3 masks; STATUS F3 masks round 3) | 2026-11-09 |
| d2 | dark | None | False | pixel | 8 x 8 tile check: map county edge of c12037 Franklin (V06 cb_2025 coast or county line vs the Figma vector) | project lead 2026-11-09 (inside team lead F3 masks; STATUS F3 masks round 3) | 2026-11-09 |
| d2 | dark | None | False | pixel | 8 x 8 tile check: map county edge of c12037 Franklin (V06 cb_2025 coast or county line vs the Figma vector) | project lead 2026-11-09 (inside team lead F3 masks; STATUS F3 masks round 3) | 2026-11-09 |
| d2 | dark | None | False | pixel | 8 x 8 tile check: map county edge of c12037 Franklin (V06 cb_2025 coast or county line vs the Figma vector) | project lead 2026-11-09 (inside team lead F3 masks; STATUS F3 masks round 3) | 2026-11-09 |
| d2 | dark | None | False | pixel | 8 x 8 tile check: map county edge of c12007 Bradford (V06 cb_2025 coast or county line vs the Figma vector) | project lead 2026-11-09 (inside team lead F3 masks; STATUS F3 masks round 3) | 2026-11-09 |
| d2 | dark | None | False | pixel | 8 x 8 tile check: map county edge of c12045 Gulf (V06 cb_2025 coast or county line vs the Figma vector) | project lead 2026-11-09 (inside team lead F3 masks; STATUS F3 masks round 3) | 2026-11-09 |
| d2 | dark | None | False | pixel | 8 x 8 tile check: toggle icon half-pixel SVG raster (sub-pixel snap, precedent F5r) | project lead 2026-11-09 (inside team lead F3 masks; STATUS F3 masks round 3) | 2026-11-09 |
| d2 | dark | None | False | pixel | 8 x 8 tile check: map county edge of c12065 Jefferson (V06 cb_2025 coast or county line vs the Figma vector) | project lead 2026-11-09 (inside team lead F3 masks; STATUS F3 masks round 3) | 2026-11-09 |
| d2 | dark | None | False | pixel | 8 x 8 tile check: map county edge of c12095 Orange (V06 cb_2025 coast or county line vs the Figma vector) | project lead 2026-11-09 (inside team lead F3 masks; STATUS F3 masks round 3) | 2026-11-09 |
| d2 | dark | None | False | pixel | 8 x 8 tile check: map county edge of c12073 Leon (V06 cb_2025 coast or county line vs the Figma vector) | project lead 2026-11-09 (inside team lead F3 masks; STATUS F3 masks round 3) | 2026-11-09 |
| d2 | dark | None | False | pixel | 8 x 8 tile check: map county edge of c12001 Alachua (V06 cb_2025 coast or county line vs the Figma vector) | project lead 2026-11-09 (inside team lead F3 masks; STATUS F3 masks round 3) | 2026-11-09 |
| d2 | dark | None | False | pixel | 8 x 8 tile check: map county edge of c12045 Gulf (V06 cb_2025 coast or county line vs the Figma vector) | project lead 2026-11-09 (inside team lead F3 masks; STATUS F3 masks round 3) | 2026-11-09 |
| d2 | dark | None | False | pixel | 8 x 8 tile check: toggle icon half-pixel SVG raster (sub-pixel snap, precedent F5r) | project lead 2026-11-09 (inside team lead F3 masks; STATUS F3 masks round 3) | 2026-11-09 |
| d2c | light | None | False | pixel | 8 x 8 tile check: map county edge of c12095 Orange (V06 cb_2025 coast or county line vs the Figma vector) | project lead 2026-11-09 (inside team lead F3 masks; STATUS F3 masks round 3) | 2026-11-09 |
| d2c | light | None | False | pixel | 8 x 8 tile check: map county edge of c12125 Union (V06 cb_2025 coast or county line vs the Figma vector) | project lead 2026-11-09 (inside team lead F3 masks; STATUS F3 masks round 3) | 2026-11-09 |
| d2c | light | None | False | pixel | 8 x 8 tile check: map county edge of c12041 Gilchrist (V06 cb_2025 coast or county line vs the Figma vector) | project lead 2026-11-09 (inside team lead F3 masks; STATUS F3 masks round 3) | 2026-11-09 |
| d2c | light | None | False | pixel | 8 x 8 tile check: map county edge of c12117 Seminole (V06 cb_2025 coast or county line vs the Figma vector) | project lead 2026-11-09 (inside team lead F3 masks; STATUS F3 masks round 3) | 2026-11-09 |
| d2c | light | None | False | pixel | 8 x 8 tile check: toggle icon half-pixel SVG raster (sub-pixel snap, precedent F5r) | project lead 2026-11-09 (inside team lead F3 masks; STATUS F3 masks round 3) | 2026-11-09 |
| d2c | light | None | False | pixel | 8 x 8 tile check: map county edge of c12071 Lee (V06 cb_2025 coast or county line vs the Figma vector) | project lead 2026-11-09 (inside team lead F3 masks; STATUS F3 masks round 3) | 2026-11-09 |
| d2c | light | None | False | pixel | 8 x 8 tile check: toggle icon half-pixel SVG raster (sub-pixel snap, precedent F5r) | project lead 2026-11-09 (inside team lead F3 masks; STATUS F3 masks round 3) | 2026-11-09 |
| d2c | light | None | False | pixel | 8 x 8 tile check: map county edge of c12045 Gulf (V06 cb_2025 coast or county line vs the Figma vector) | project lead 2026-11-09 (inside team lead F3 masks; STATUS F3 masks round 3) | 2026-11-09 |
| d2c | light | None | False | pixel | 8 x 8 tile check: map county edge of c12037 Franklin (V06 cb_2025 coast or county line vs the Figma vector) | project lead 2026-11-09 (inside team lead F3 masks; STATUS F3 masks round 3) | 2026-11-09 |
| d2c | light | None | False | pixel | 8 x 8 tile check: map county edge of c12045 Gulf (V06 cb_2025 coast or county line vs the Figma vector) | project lead 2026-11-09 (inside team lead F3 masks; STATUS F3 masks round 3) | 2026-11-09 |
| d2c | light | None | False | pixel | 8 x 8 tile check: map county edge of c12037 Franklin (V06 cb_2025 coast or county line vs the Figma vector) | project lead 2026-11-09 (inside team lead F3 masks; STATUS F3 masks round 3) | 2026-11-09 |
| d2c | light | None | False | pixel | 8 x 8 tile check: map county edge of c12071 Lee (V06 cb_2025 coast or county line vs the Figma vector) | project lead 2026-11-09 (inside team lead F3 masks; STATUS F3 masks round 3) | 2026-11-09 |
| d2c | light | None | False | pixel | 8 x 8 tile check: map county edge of c12071 Lee (V06 cb_2025 coast or county line vs the Figma vector) | project lead 2026-11-09 (inside team lead F3 masks; STATUS F3 masks round 3) | 2026-11-09 |
| d2c | light | None | False | pixel | 8 x 8 tile check: map county edge of c12071 Lee (V06 cb_2025 coast or county line vs the Figma vector) | project lead 2026-11-09 (inside team lead F3 masks; STATUS F3 masks round 3) | 2026-11-09 |
| d2c | dark | None | False | pixel | 8 x 8 tile check: map county edge of c12095 Orange (V06 cb_2025 coast or county line vs the Figma vector) | project lead 2026-11-09 (inside team lead F3 masks; STATUS F3 masks round 3) | 2026-11-09 |
| d2c | dark | None | False | pixel | 8 x 8 tile check: map county edge of c12117 Seminole (V06 cb_2025 coast or county line vs the Figma vector) | project lead 2026-11-09 (inside team lead F3 masks; STATUS F3 masks round 3) | 2026-11-09 |
| d2c | dark | None | False | pixel | 8 x 8 tile check: map county edge of c12125 Union (V06 cb_2025 coast or county line vs the Figma vector) | project lead 2026-11-09 (inside team lead F3 masks; STATUS F3 masks round 3) | 2026-11-09 |
| d2c | dark | None | False | pixel | 8 x 8 tile check: map county edge of c12041 Gilchrist (V06 cb_2025 coast or county line vs the Figma vector) | project lead 2026-11-09 (inside team lead F3 masks; STATUS F3 masks round 3) | 2026-11-09 |
| d2c | dark | None | False | pixel | 8 x 8 tile check: toggle icon half-pixel SVG raster (sub-pixel snap, precedent F5r) | project lead 2026-11-09 (inside team lead F3 masks; STATUS F3 masks round 3) | 2026-11-09 |
| d2c | dark | None | False | pixel | 8 x 8 tile check: toggle icon half-pixel SVG raster (sub-pixel snap, precedent F5r) | project lead 2026-11-09 (inside team lead F3 masks; STATUS F3 masks round 3) | 2026-11-09 |
| d2-loading | light | None | False | pixel | 8 x 8 tile check: map county edge of c12071 Lee (V06 cb_2025 coast or county line vs the Figma vector) | project lead 2026-11-09 (inside team lead F3 masks; STATUS F3 masks round 3) | 2026-11-09 |
| d2-loading | light | None | False | pixel | 8 x 8 tile check: map county edge of c12071 Lee (V06 cb_2025 coast or county line vs the Figma vector) | project lead 2026-11-09 (inside team lead F3 masks; STATUS F3 masks round 3) | 2026-11-09 |
| d2-loading | light | None | False | pixel | 8 x 8 tile check: map county edge of c12071 Lee (V06 cb_2025 coast or county line vs the Figma vector) | project lead 2026-11-09 (inside team lead F3 masks; STATUS F3 masks round 3) | 2026-11-09 |
| d2-loading | light | None | False | pixel | 8 x 8 tile check: map county edge of c12071 Lee (V06 cb_2025 coast or county line vs the Figma vector) | project lead 2026-11-09 (inside team lead F3 masks; STATUS F3 masks round 3) | 2026-11-09 |
| d2-loading | light | None | False | pixel | 8 x 8 tile check: map county edge of c12071 Lee (V06 cb_2025 coast or county line vs the Figma vector) | project lead 2026-11-09 (inside team lead F3 masks; STATUS F3 masks round 3) | 2026-11-09 |
| d2-loading | dark | None | False | pixel | 8 x 8 tile check: map county edge of c12071 Lee (V06 cb_2025 coast or county line vs the Figma vector) | project lead 2026-11-09 (inside team lead F3 masks; STATUS F3 masks round 3) | 2026-11-09 |
| d2-loading | dark | None | False | pixel | 8 x 8 tile check: map county edge of c12071 Lee (V06 cb_2025 coast or county line vs the Figma vector) | project lead 2026-11-09 (inside team lead F3 masks; STATUS F3 masks round 3) | 2026-11-09 |
| d2-loading | dark | None | False | pixel | 8 x 8 tile check: map county edge of c12071 Lee (V06 cb_2025 coast or county line vs the Figma vector) | project lead 2026-11-09 (inside team lead F3 masks; STATUS F3 masks round 3) | 2026-11-09 |
| d2-loading | dark | None | False | pixel | 8 x 8 tile check: map county edge of c12071 Lee (V06 cb_2025 coast or county line vs the Figma vector) | project lead 2026-11-09 (inside team lead F3 masks; STATUS F3 masks round 3) | 2026-11-09 |
| m3 | light | None | False | pixel | 8 x 8 tile check: map county edge of c12015 Charlotte (V06 cb_2025 coast or county line vs the Figma vector) | project lead 2026-11-09 (inside team lead F3 masks; STATUS F3 masks round 3) | 2026-11-09 |
| m3 | light | None | False | pixel | 8 x 8 tile check: map county edge of c12045 Gulf (V06 cb_2025 coast or county line vs the Figma vector) | project lead 2026-11-09 (inside team lead F3 masks; STATUS F3 masks round 3) | 2026-11-09 |
| m3 | dark | None | False | pixel | 8 x 8 tile check: map county edge of c12015 Charlotte (V06 cb_2025 coast or county line vs the Figma vector) | project lead 2026-11-09 (inside team lead F3 masks; STATUS F3 masks round 3) | 2026-11-09 |
| m3 | dark | None | False | pixel | 8 x 8 tile check: map county edge of c12071 Lee (V06 cb_2025 coast or county line vs the Figma vector) | project lead 2026-11-09 (inside team lead F3 masks; STATUS F3 masks round 3) | 2026-11-09 |
| m3 | dark | None | False | pixel | 8 x 8 tile check: map county edge of c12045 Gulf (V06 cb_2025 coast or county line vs the Figma vector) | project lead 2026-11-09 (inside team lead F3 masks; STATUS F3 masks round 3) | 2026-11-09 |
| m16 | light | None | False | pixel | 8 x 8 tile check: map county edge of c12071 Lee (V06 cb_2025 coast or county line vs the Figma vector) | project lead 2026-11-09 (inside team lead F3 masks; STATUS F3 masks round 3) | 2026-11-09 |
| component:map-florida-counties | light | 10.98 | True | pixel | Figma context draws other-state county lines; A3 forbids that data (STATUS F3 masks round 2) | project lead 2026-11-09 (inside team lead F3 masks) | 2026-11-09 |
| component:map-florida-counties | light | 4.94 | True | pixel | V06 cb_2025 coast/county edges vs Figma vector (c12087 Monroe) | project lead 2026-11-09 (inside team lead F3 masks) | 2026-11-09 |
| component:map-florida-counties | light | 0.66 | True | pixel | V06 cb_2025 coast/county edges vs Figma vector (c12071 Lee) | project lead 2026-11-09 (inside team lead F3 masks) | 2026-11-09 |
| component:map-florida-counties | light | 0.83 | True | pixel | V06 cb_2025 coast/county edges vs Figma vector (c12057 Hillsborough) | project lead 2026-11-09 (inside team lead F3 masks) | 2026-11-09 |
| component:map-florida-counties | light | 0.72 | True | pixel | V06 cb_2025 coast/county edges vs Figma vector (c12037 Franklin) | project lead 2026-11-09 (inside team lead F3 masks) | 2026-11-09 |
| component:map-florida-counties | light | 0.44 | True | pixel | V06 cb_2025 coast/county edges vs Figma vector (c12015 Charlotte) | project lead 2026-11-09 (inside team lead F3 masks) | 2026-11-09 |
| component:map-florida-counties | light | 0.34 | True | pixel | V06 cb_2025 coast/county edges vs Figma vector (c12103 Pinellas) | project lead 2026-11-09 (inside team lead F3 masks) | 2026-11-09 |
| component:map-florida-counties | light | 0.42 | True | pixel | V06 cb_2025 coast/county edges vs Figma vector (c12045 Gulf) | project lead 2026-11-09 (inside team lead F3 masks) | 2026-11-09 |
| component:map-florida-counties | light | 1.28 | True | pixel | V06 cb_2025 coast/county edges vs Figma vector (c12086 Miami-Dade) | project lead 2026-11-09 (inside team lead F3 masks) | 2026-11-09 |
| component:map-florida-counties | light | 0.43 | True | pixel | V06 cb_2025 coast/county edges vs Figma vector (c12129 Wakulla) | project lead 2026-11-09 (inside team lead F3 masks) | 2026-11-09 |
| component:map-florida-counties | dark | 10.93 | True | pixel | Figma context draws other-state county lines; A3 forbids that data (STATUS F3 masks round 2) | project lead 2026-11-09 (inside team lead F3 masks) | 2026-11-09 |
| component:map-florida-counties | dark | 0.84 | True | pixel | V06 cb_2025 coast/county edges vs Figma vector (c12057 Hillsborough) | project lead 2026-11-09 (inside team lead F3 masks) | 2026-11-09 |
| component:map-florida-counties | dark | 0.35 | True | pixel | V06 cb_2025 coast/county edges vs Figma vector (c12103 Pinellas) | project lead 2026-11-09 (inside team lead F3 masks) | 2026-11-09 |
| component:map-florida-counties | dark | 1.3 | True | pixel | V06 cb_2025 coast/county edges vs Figma vector (c12086 Miami-Dade) | project lead 2026-11-09 (inside team lead F3 masks) | 2026-11-09 |
| component:map-florida-counties | dark | 0.68 | True | pixel | V06 cb_2025 coast/county edges vs Figma vector (c12071 Lee) | project lead 2026-11-09 (inside team lead F3 masks) | 2026-11-09 |
| component:map-florida-counties | dark | 0.44 | True | pixel | V06 cb_2025 coast/county edges vs Figma vector (c12045 Gulf) | project lead 2026-11-09 (inside team lead F3 masks) | 2026-11-09 |
| component:map-florida-counties | dark | 0.74 | True | pixel | V06 cb_2025 coast/county edges vs Figma vector (c12037 Franklin) | project lead 2026-11-09 (inside team lead F3 masks) | 2026-11-09 |
| component:map-florida-counties | dark | 0.47 | True | pixel | V06 cb_2025 coast/county edges vs Figma vector (c12015 Charlotte) | project lead 2026-11-09 (inside team lead F3 masks) | 2026-11-09 |
| component:map-florida-counties | dark | 0.62 | True | pixel | V06 cb_2025 coast/county edges vs Figma vector (c12001 Alachua) | project lead 2026-11-09 (inside team lead F3 masks) | 2026-11-09 |
| component:map-florida-counties | dark | 1.39 | True | pixel | V06 cb_2025 coast/county edges vs Figma vector (c12021 Collier) | project lead 2026-11-09 (inside team lead F3 masks) | 2026-11-09 |
| component:map-florida-counties | dark | 1.07 | True | pixel | V06 cb_2025 coast/county edges vs Figma vector (c12009 Brevard) | project lead 2026-11-09 (inside team lead F3 masks) | 2026-11-09 |
| component:map-florida-counties | dark | 0.12 | True | pixel | Figma export half pixel: the dark instance is 839.12 x 821.5 px, so the REST PNG writes its last column and row at partial alpha, which a screenshot cannot draw (as ruling 3b and the F3 half-row masks) | project lead 2026-11-09 (half-pixel edge, as F3-halfrow) | 2026-11-09 |
| component:map-florida-counties | dark | 0.12 | True | pixel | Figma export half pixel: the dark instance is 839.12 x 821.5 px, so the REST PNG writes its last column and row at partial alpha, which a screenshot cannot draw (as ruling 3b and the F3 half-row masks) | project lead 2026-11-09 (half-pixel edge, as F3-halfrow) | 2026-11-09 |
| d5 | light | None | False | build-condition | frame has no count; build condition final-approval.md:23,:105 | team lead (STATUS: F4 masks) | 2026-11-14 |
| d5 | dark | None | False | build-condition | frame has no count; build condition final-approval.md:23,:105 | team lead (STATUS: F4 masks) | 2026-11-14 |
| d8 | light | None | False | pixel | V06 cb_2025 coast and county boundary geometry differs from the Figma vector. Localized map edge cluster measured in the F4 Mac captures. Uses F3 tier classes and existing display geometry. | team lead (STATUS: F4 masks) | 2026-11-14 |
| d8 | light | None | False | pixel | V06 cb_2025 coast and county boundary geometry differs from the Figma vector. Localized map edge cluster measured in the F4 Mac captures. Uses F3 tier classes and existing display geometry. | team lead (STATUS: F4 masks) | 2026-11-14 |
| d8 | light | None | False | pixel | V06 cb_2025 coast and county boundary geometry differs from the Figma vector. Localized map edge cluster measured in the F4 Mac captures. Uses F3 tier classes and existing display geometry. | team lead (STATUS: F4 masks) | 2026-11-14 |
| d8 | light | None | False | pixel | V06 cb_2025 coast and county boundary geometry differs from the Figma vector. Localized map edge cluster measured in the F4 Mac captures. Uses F3 tier classes and existing display geometry. | team lead (STATUS: F4 masks) | 2026-11-14 |
| d8 | light | None | False | pixel | V06 cb_2025 coast and county boundary geometry differs from the Figma vector. Localized map edge cluster measured in the F4 Mac captures. Uses F3 tier classes and existing display geometry. | team lead (STATUS: F4 masks) | 2026-11-14 |
| d8 | light | None | False | pixel | V06 cb_2025 coast and county boundary geometry differs from the Figma vector. Localized map edge cluster measured in the F4 Mac captures. Uses F3 tier classes and existing display geometry. | team lead (STATUS: F4 masks) | 2026-11-14 |
| d8 | dark | None | False | pixel | V06 cb_2025 coast and county boundary geometry differs from the Figma vector. Localized map edge cluster measured in the F4 Mac captures. Uses F3 tier classes and existing display geometry. | team lead (STATUS: F4 masks) | 2026-11-14 |
| d8 | dark | None | False | pixel | V06 cb_2025 coast and county boundary geometry differs from the Figma vector. Localized map edge cluster measured in the F4 Mac captures. Uses F3 tier classes and existing display geometry. | team lead (STATUS: F4 masks) | 2026-11-14 |
| d8 | dark | None | False | pixel | V06 cb_2025 coast and county boundary geometry differs from the Figma vector. Localized map edge cluster measured in the F4 Mac captures. Uses F3 tier classes and existing display geometry. | team lead (STATUS: F4 masks) | 2026-11-14 |
| d8 | dark | None | False | pixel | V06 cb_2025 coast and county boundary geometry differs from the Figma vector. Localized map edge cluster measured in the F4 Mac captures. Uses F3 tier classes and existing display geometry. | team lead (STATUS: F4 masks) | 2026-11-14 |
| d8 | dark | None | False | pixel | V06 cb_2025 coast and county boundary geometry differs from the Figma vector. Localized map edge cluster measured in the F4 Mac captures. Uses F3 tier classes and existing display geometry. | team lead (STATUS: F4 masks) | 2026-11-14 |
| d8 | dark | None | False | pixel | V06 cb_2025 coast and county boundary geometry differs from the Figma vector. Localized map edge cluster measured in the F4 Mac captures. Uses F3 tier classes and existing display geometry. | team lead (STATUS: F4 masks) | 2026-11-14 |
| m13 | light | None | False | pixel | V06 cb_2025 coast and county boundary geometry differs from the Figma vector. Localized map edge cluster measured in the F4 Mac captures. Uses F3 tier classes and existing display geometry. | team lead (STATUS: F4 masks) | 2026-11-14 |
| m13 | light | None | False | pixel | V06 cb_2025 coast and county boundary geometry differs from the Figma vector. Localized map edge cluster measured in the F4 Mac captures. Uses F3 tier classes and existing display geometry. | team lead (STATUS: F4 masks) | 2026-11-14 |
| m13 | light | None | False | pixel | V06 cb_2025 coast and county boundary geometry differs from the Figma vector. Localized map edge cluster measured in the F4 Mac captures. Uses F3 tier classes and existing display geometry. | team lead (STATUS: F4 masks) | 2026-11-14 |
| m13 | light | None | False | pixel | V06 cb_2025 coast and county boundary geometry differs from the Figma vector. Localized map edge cluster measured in the F4 Mac captures. Uses F3 tier classes and existing display geometry. | team lead (STATUS: F4 masks) | 2026-11-14 |
| m13 | light | None | False | pixel | V06 cb_2025 coast and county boundary geometry differs from the Figma vector. Localized map edge cluster measured in the F4 Mac captures. Uses F3 tier classes and existing display geometry. | team lead (STATUS: F4 masks) | 2026-11-14 |
| m13 | light | None | False | pixel | V06 cb_2025 coast and county boundary geometry differs from the Figma vector. Localized map edge cluster measured in the F4 Mac captures. Uses F3 tier classes and existing display geometry. | team lead (STATUS: F4 masks) | 2026-11-14 |
| m13 | dark | None | False | pixel | V06 cb_2025 coast and county boundary geometry differs from the Figma vector. Localized map edge cluster measured in the F4 Mac captures. Uses F3 tier classes and existing display geometry. | team lead (STATUS: F4 masks) | 2026-11-14 |
| m13 | dark | None | False | pixel | V06 cb_2025 coast and county boundary geometry differs from the Figma vector. Localized map edge cluster measured in the F4 Mac captures. Uses F3 tier classes and existing display geometry. | team lead (STATUS: F4 masks) | 2026-11-14 |
| m13 | dark | None | False | pixel | V06 cb_2025 coast and county boundary geometry differs from the Figma vector. Localized map edge cluster measured in the F4 Mac captures. Uses F3 tier classes and existing display geometry. | team lead (STATUS: F4 masks) | 2026-11-14 |
| m13 | dark | None | False | pixel | V06 cb_2025 coast and county boundary geometry differs from the Figma vector. Localized map edge cluster measured in the F4 Mac captures. Uses F3 tier classes and existing display geometry. | team lead (STATUS: F4 masks) | 2026-11-14 |
| m13 | dark | None | False | pixel | V06 cb_2025 coast and county boundary geometry differs from the Figma vector. Localized map edge cluster measured in the F4 Mac captures. Uses F3 tier classes and existing display geometry. | team lead (STATUS: F4 masks) | 2026-11-14 |
| m13 | dark | None | False | pixel | V06 cb_2025 coast and county boundary geometry differs from the Figma vector. Localized map edge cluster measured in the F4 Mac captures. Uses F3 tier classes and existing display geometry. | team lead (STATUS: F4 masks) | 2026-11-14 |
| m13 | light | None | False | pixel | M13 export is 2926.5 px tall. Figma PNG last row is partial alpha, Chromium full-page capture last row is opaque. F3 half-pixel row precedent. | team lead (STATUS: F4 masks) | 2026-11-14 |
| m13 | dark | None | False | pixel | M13 export is 2926.5 px tall. Figma PNG last row is partial alpha, Chromium full-page capture last row is opaque. F3 half-pixel row precedent. | team lead (STATUS: F4 masks) | 2026-11-14 |
