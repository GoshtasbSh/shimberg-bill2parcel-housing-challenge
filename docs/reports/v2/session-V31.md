# Session V31: Accessibility conformance

This report records session V31 (RUNBOOK-v2 "### V31: Accessibility conformance" plus its RUNBOOK-v3 row). Session V31 wrote it. Phase 1 is read-only prep; the build waits for V30 to merge and a lead message "GO V31".

## PREP plan

Prep date 2026-11-15 (EST). Worktree `worktrees/V31`, branch `v3/V31` at main f2a70e6. V30 is not built yet. Nothing was fixed.

### Fence (RUNBOOK-v2 line 742, v3 row line 514)

- Prove WCAG conformance (ARCH-27, FI-20; D-3.3, D-3.4, D-3.6, D-3.12, B16; gap C1) on every route x light/dark x 390/1280.
- WP1: @axe-core/playwright gate, tags wcag2a wcag2aa wcag21a wcag21aa wcag22aa, zero violations of any impact. Reuse the F1 pin (4.14.0) and harness, widen it. Fix Segmented `role="group"` with no label.
- v3 adds: keyboard gate on every F route; Spec focus-states geometry with ARCH-21 two-tone colours; no page-level horizontal scroll at 390 and 320 px on every public and workbench route (1.4.10 2-D exception for map and data tables); 1.4.12 text spacing and 2.4.11 focus-not-obscured on every F route, both themes, 390 and 1280.
- W6 and W6-rerunning (after F6 rebase): a Playwright step moves a slider to reach aria-busy re-running, asserts the D-3.2 visible text and the hidden "exact pre-computed point" chip. Keyboard script covers sliders (arrows, Home/End, aria-valuetext).
- A2 controls in scope: provenance Methods used / Variants run / Analyses computed, Method checks cards, workbench Methods tab, "Run as variant", parcel card "What changed here and why".
- WP2: screen-reader tasks T1-T5 on VoiceOver + Safari (NVDA + Firefox only if a Windows machine is named); script and log committed; log names machine and reader per task.
- WP3: simulated click test T1-T5 on the real views (T6 only if A2-8 shipped in V28b); simulated, n stated, no time claim. PDF brief tagged or with an HTML equivalent.
- Gate: axe job green, `make test lint` green, `FIGMA_REQUIRED=1 make figma-diff` green over all built frames (FIGMA_ALL=1 only once every FRAME-MAP builder incl. F6 is MERGED). Checker not spawned in this session per lead instruction.

### Axe findings so far (one read-only pass)

Command: `pnpm e2e:axe` (app/, Node 22.22.3, playwright.figma.config.ts project "axe", figma build on port 4393, viewport 1440 x 960 from routes.json). Stopped by the lead's instruction after w3e light; run exit was the stop, not a gate result.

- Checked, 0 violations of any impact, both themes: d1, d2, d2b, d2c, d2-loading, d2-zoom200, d3, d4, d5, d6, d7, d8, d9, d10, w1, w2, w2b, w3 (36 tests). Incomplete (needs-review) counts 0 to 2 per frame; not yet triaged.
- Timeout under load (uptime load averages 10.24 9.89 8.83), not checked: w3c light, w3c dark, w3d light, w3d dark, w3e light (each hit the 2.0 min test timeout).
- Not reached (run stopped): w3e dark, w4, w4b, w5, w6, w6-rerunning, w7, w8 or w8b, m1 to m17 phone frames, spec-focus-states, d11, d2d.
- Real axe violations found: none so far.
- Note for GO: the passing frames took 1.1 to 1.6 s each while the three dialog frames sat at the full 2.0 min. Under load this is expected, but the full pass must confirm the w3c/w3d/w3e click actions resolve (a missing action key would also time out).

### Coverage gaps in today's tooling (what WP1 must add)

- The F1 axe spec is a report, never a gate, and runs only figma-mode built frames at the routes.json viewport (1440). No 390 / 1280 sweep and no live (non-figma) routes.
- `e2e/reflow.spec.ts` covers only public static routes (staticPaths) at 390 and 320; workbench routes are not reflow-checked.
- `e2e/keyboard.spec.ts` checks only /gallery.
- 1.4.12 and 2.4.11 run in `e2e/figma/a11y.spec.ts` on built frames only, not at 390 / 1280 on every route.

### File:line map (main f2a70e6; v2 anchors were c158a5f)

- `app/src/kit/Controls.tsx:41-50` Segmented, `role="group"` at :43 with no accessible name (v2 anchor Controls.tsx:41).
- `app/package.json:27` script `e2e:axe`; `:38` `@axe-core/playwright` 4.14.0 (v2 said "no axe today"; F1 added it).
- `app/e2e/figma/axe.spec.ts:10-28` report-only loop (TAGS :10, built-frame filter :12).
- `app/e2e/figma/a11y.spec.ts` 1.4.10 at 320, 1.4.12, 1.4.4, 2.4.11 on built frames.
- `app/e2e/reflow.spec.ts:20-21` 390/320 loop over `staticPaths()`.
- `app/e2e/keyboard.spec.ts:13` gallery-only keyboard test.
- `app/e2e/static-routes.ts:16-27` route list; `app/src/routes/public/static.tsx:25-28`, `app/src/routes/public/results.tsx:23,31`, `app/src/routes/public/compare.tsx:11,15,19`, `app/src/routes/workbench.tsx:21-26` all routes.
- `app/playwright.config.ts:25-34` projects desktop 1440 x 900 and phone 390 x 844 (no 1280 project).
- `app/playwright.figma.config.ts:20-23` projects gate / axe.
- `app/src/kit/tokens.css:59,65-66` focus ring (two-tone :focus-visible).
- Other groups, labelled today: `app/src/kit/PublicBars.tsx:92,155`, `app/src/pages/results/Desk.tsx:236,399`, `app/src/pages/results/Phone.tsx:235`, `app/src/pages/public/HowItWorks.tsx:202`, `app/src/map/FloridaMap.tsx:58`.
- aria-busy states: `app/src/workbench/states.tsx:9`, `app/src/workbench/CheckPage.tsx:68,190`, `app/src/workbench/Shell.tsx:111`, `app/src/pages/results/Phone.tsx:265`.
- W6 sliders (`input type="range"`, aria-valuetext): not in the tree yet (V30 / F6).
- PDF brief: only `app/src/pages/compare/NoteSpecimen.tsx` mentions pdf; the brief generator is to be located at GO (V30 output).

### Failing tests to write first (WP1)

1. `app/src/kit/kit.test.tsx`: Segmented must render a group with an accessible name (`getByRole("group", { name })`); red today at Controls.tsx:43.
2. `app/e2e/a11y-gate.spec.ts` (new): for every route in static-routes plus workbench routes (synthetic ids), x light/dark x 390/1280, AxeBuilder with the 5 tags, `expect(violations).toEqual([])`. Includes a planted unlabeled control fixture that must turn it red (checker condition).
3. Same spec: no page-level horizontal scroll at 390 and 320 on workbench routes (public already covered).
4. Same spec: 1.4.12 text-spacing and 2.4.11 focus-not-obscured at 390 and 1280 on every route, reusing `textProblems` and the Tab walk from `e2e/figma/a11y.spec.ts`.
5. Keyboard spec over every route: Tab reaches every control, no positive tabindex; W6 slider arrows / Home / End change value and aria-valuetext (after V30/F6).
6. W6 re-running: slider move reaches aria-busy, D-3.2 text visible, hidden "exact pre-computed point" chip present.
7. A2 controls listed in the fence appear in the axe and keyboard route set.

### TEAM LEAD questions (with recommended answers)

1. Zero-violation target on wcag2a, wcag2aa, wcag21a, wcag21aa, wcag22aa, any impact, every route x theme x 390/1280 (ARCH §6 item 7)? Recommended: approve. 18 of 18 frames reached so far already show 0 violations, so the cost is the not-yet-run W frames. Design-origin findings become TEAM NOTEs for v3-e, never silent colour changes.
2. Screen reader (item 12): name a Windows machine for NVDA + Firefox, or accept a VoiceOver + Safari only log? Recommended: VoiceOver only on this Mac, logged as "VoiceOver only, NVDA not run". No Windows machine is named in STATUS, and V31 is off the critical path; add NVDA later only if a Windows machine appears.
3. Full axe rerun at GO in a quieter window (load under 4.0)? Recommended: yes, as the lead already said; record any further timeouts with uptime.

STATE: PREP DONE, waiting for V30 MERGED and "GO V31".

### Lead answers (2026-11-15, lead decision delegated by the team lead; STATUS row "V31 prep answers")

1. Zero-violation target APPROVED: wcag2a, wcag2aa, wcag21a, wcag21aa, wcag22aa, any impact, every route x theme x 390/1280. Design-origin findings become TEAM NOTEs, never silent colour changes.
2. VoiceOver + Safari only on this Mac, logged "VoiceOver only, NVDA not run".
3. Full axe rerun at GO in a quiet window (load under 4.0), including a check that the w3c/w3d/w3e dialog click actions resolve.

## WP1 BUILT: axe gate + fixes (2026-11-16)

GO V31 from the lead 2026-11-16 (V30 merged). Merged main into v3/V31 (dd4940b8). Own ports: B2P_E2E_PORT=4471, B2P_E2E_API_PORT=8471, B2P_E2E_API2_PORT=8472, B2P_E2E_FIGMA_PORT=4473; scratch data exports as in the session prompt.

STEP 0: `make test lint` under worktrees/.fulltest.lock (lock taken 18:15 EST, load 27.2), exit 0: pytest 6748 passed, 18 skipped; vitest 1073 passed, 20 skipped; e2e 229 passed, 47 skipped; lint "All checks passed!".

### Tests first (red, then green)

- `app/src/kit/kit.test.tsx` "segmented control is a group named by its label": red ("Unable to find an accessible element with the role "group" and name "Show as""), green after the fix.
- New `app/e2e/a11y-gate.spec.ts` (desktop project sets its own viewport): every public route (static, results, compare groups, plus ?view=table and ?geo=county:12001) and every workbench route (seeded synthetic API sample, ids read through /api) x light/dark x 390/1280:
  - axe with tags wcag2a wcag2aa wcag21a wcag21aa wcag22aa, `expect(violations).toEqual([])` (any impact);
  - keyboard: no positive tabindex, Tab reaches every visible control, in document order (390 and 1280);
  - 1.4.12 text spacing (section 5.0 clip and overlap rule) and 2.4.11 focus not obscured, both themes, 390 and 1280;
  - workbench routes: no page-level horizontal scroll at 390 and 320 (public routes stay in e2e/reflow.spec.ts);
  - slider script on every route (Home = min, End = max, ArrowRight moves, aria-valuetext set and follows the value);
  - two plants that must turn red: an empty `<button>` (button-name) and a range input with a fixed aria-valuetext. Both are caught.
- First run of the widened gate: 14 red, all 1.4.12 (keyboard, 2.4.11 and axe all green):
  - `/fl/:bill/:run/reproduce` 1280: "overlap: code.t-mono-default pg-term-line / dt.t-body-small pg-note" (the `git clone` line ran out of the terminal into the facts column);
  - `/fl/:bill/:run` (map, table, county) 1280: "clipped: section.rs-canvas" (the 839 px map was cropped by the 700 px canvas at 1280: east-coast counties hidden, even without spacing);
  - same routes 390: "overlap: span / span" (the V29 pattern legend sat under the tier pill and under the absolutely placed map).
- F5 workbench specs tightened from "serious or critical, no tags" to the V31 rule (5 tags, any impact): `e2e/workbench.spec.ts`, `e2e/workbench-run.spec.ts`, `e2e/workbench-review.spec.ts` (the last opens W3c, W3d and W3e in both themes at 1440 and 390). 54 passed, 2 skipped (unchanged skips).

### Fixes

- `app/src/kit/Controls.tsx:42-44` Segmented takes a required `label` and sets `aria-label` on the group (v2 anchor Controls.tsx:41 at c158a5f is now :42). Callers: `app/src/gallery/Gallery.tsx:133,196` ("Show as").
- `app/src/pages/results/results-page.css:56-59` the canvas is an inline-size container; the desk map width is min(839.122 px, 100cqw - 14 px), height min(821.5 px, (100cqw - 14 px) x 0.979), and top keeps the map bottom (scale bar) where the 1440 frame draws it. Measured: 1440 px map box 839.109 x 821.484 at (15, 180.5) as before (same 1/64 px layout rounding as the width attribute); 1280 px 684 x 669.6, fully inside the canvas (scrollWidth 698 = clientWidth 698).
- `app/src/pages/results/results-phone.css:19-21` the outcome and pattern legends inside the phone map are `position:relative` (painted above the map) and start 56 px down, below the tier pill.
- `app/src/pages/public/public-pages.css:59` terminal lines wrap inside the terminal (`max-width:100%; white-space:pre-wrap; overflow-wrap:anywhere`).
- Refactor, no behaviour change: the F1 `textProblems`, `SPACING` and the 2.4.11 probe moved unchanged from `app/e2e/figma/a11y.spec.ts` to `app/e2e/a11y-checks.ts` (also holds `AXE_TAGS`); the F1 spec imports them and its 1.4.10, 1.4.12, 1.4.4 and 2.4.11 tests still pass in the pixel-gate run below.

### Evidence

- `pnpm exec playwright test e2e/a11y-gate.spec.ts --project=desktop-1440x900`: 286 passed (251 at 18:51 EST before the slider tests, then the slider group 35 passed), 0 failed, 0 violations of any impact on any route x theme x width.
- `pnpm exec vitest run src/pages src/kit`: 274 passed, 3 skipped; `pnpm exec tsc --noEmit` exit 0.
- Pixel gate `B2P_SESSION=V31 FIGMA_REQUIRED=1 make figma-diff` (18:57 to 19:02 EST, load 14 to 33): rc 2, 465 passed, 18 failed, 10 skipped. Baseline on main e15a7232 in a detached copy (worktrees/V31-check, same command, port 4474): rc 2, the same 18 failures with identical diff percentages (d1, d6, d7, d10, m1, m12, m15 dark; d2, d2b, d2-zoom200 both themes, string "Baseline: backtest not run yet" vs drawn "backtest not passed (6 origins"; w6 both themes, F6-pending; d10 and m15 1.4.10 walk; m1 link rule). V31 adds no pixel failure. Main's red pixel gate is pre-existing and is not V31's to fix.
- Full `make test lint` rerun after merging main again (26958938; the earlier rerun's 3 vitest failures came from the figma-diff run leaving the ignored `app/src/fixtures/design-v2` and `app/dist`, which were deleted), 2026-11-16 under the lock at load 80 to 124: pytest 6801 passed, 18 skipped; vitest 1074 passed, 20 skipped; e2e 514 passed, 1 failed, 333 skipped. The failure was a 30 s test timeout in the a11y-gate keyboard walk on `/fl/:bill/:run/compare` at 1280 (two round trips per Tab under heavy load), not a missed control; lint did not run because `make test` stopped there.
- Fix a84239a8 (test only): the keyboard walk records focus order with an in-page `focusin` listener (one round trip per Tab), and the keyboard and 2.4.11 walks get a timeout of 30 s plus 1 s per control.
- `pnpm -C app e2e` on a84239a8 under the lock, 2026-11-19 18:03 to 18:08 EST (5.8 min, load about 6): 515 passed, 0 failed, 333 skipped, rc 0. pytest, vitest and lint were not rerun on a84239a8; a84239a8 changes only `app/e2e/a11y-gate.spec.ts`.
- After the checker PASS on a84239a8 the lead asked that every gate be shown able to fail. Main (5f5ca021) was merged into v3/V31 (06a796ee). Three planted red proofs were added, in the same style as the button-name and slider proofs: each defect turns its gate red, and the same page passes again without it.
  - Keyboard: a `tabindex=2` button at the end of `main` on `/fl/:bill/:run`. The gate reports the positive tabindex and the order break (Tab order `...15,17,16,0...`).
  - 1.4.12: a 12 px high `overflow:hidden` box whose text wraps. The gate reports it as `clipped:`.
  - 2.4.11: a `position:fixed` full-viewport layer over a planted button. The gate reports the planted button as obscured.
- The keyboard order check is now strict, as the lead asked (no rotation can hide a wrong order). The first Tab must land on the first control after the load focus point, and the whole order must be document order from there, wrapping once. The load focus point is the document start when nothing is focused, or the page heading that the app's route focus selects (`h1 tabindex=-1`). The walk starts from the page's own load state, not a planted anchor. A first try with a `tabindex=-1` anchor showed Chromium then visits a positive-tabindex control in place, which would hide the defect.
- `pnpm exec playwright test e2e/a11y-gate.spec.ts --project=desktop-1440x900`, 2026-11-19 18:30 to 18:36 EST, load 10 to 19: 289 passed, 0 failed (286 route checks plus the 3 new proofs). `tsc --noEmit` exit 0. No vitest file changed, so vitest was not run. The full suite was not rerun, per the lead.
- Checker PASS on 5da90bc2 with one fix: when the load focus is itself a listed control, Tab starts at the next control. A new test focuses control 2 on `/fl/:bill/:run` and expects a pass. Before the fix it gave a false red ("first Tab lands on control 3, not the first page control 2"); now `first` is that control's index + 1, wrapping. `a11y-gate.spec.ts` desktop, 2026-11-19 18:39 to 18:45 EST, load 6 rising to 101: 290 passed, 0 failed; `tsc --noEmit` exit 0.

### Not covered yet (carried)

- W6 live sliders and W6-rerunning (aria-busy, D-3.2 text, hidden "exact pre-computed point" chip): `GridSlider` is not mounted on any route until F6 merges. The slider script above already runs on every route; per RUNBOOK-v3 W20, F6 must pass this gate and the slider script before it merges.
- The lead's full `pnpm e2e:axe` rerun on the figma frames (including the w3c/w3d/w3e dialog actions) waits for a load under 4.0. The dialog states are already axe-clean on the live route through `e2e/workbench-review.spec.ts`.
- WP2 (VoiceOver task log) and WP3 (simulated click test).

## WP3 T6 BUILT: simulated click test task T6 (worklist row 39, AMENDMENT-A2.md A2-11 Y11, 2026-11-23)

- Task T6, in the amendment's words: "For Gainesville, find one lot Live Local changes, name the clause and its status (PROXY or cited)." It runs only because A2-8 shipped (the W7 parcel drawer, V28b).
- Built tests first. `app/src/study/model.test.ts` pins the T6 wording and its answer options (a source status, PROXY or the cited "found"); red before T6 was in TASKS. `app/e2e/study/clicktest.spec.ts` adds T6 for every persona (the participant is given the address `/workbench/projects/design/parcels`, as in T5) and asserts the recorded answer is PROXY; red before (no T6 "Start task"), green after.
- Code: `TASKS.T6` in `app/src/study/model.ts`; one attribute in `app/src/workbench/ParcelPage.tsx`, `data-study-answer="T6:proxy"` on the PROXY change row's status chip of the figma-mode design drawer only (`FigmaDrawer`, rendered only when FIGMA; the live drawer is unchanged), the same pattern as T3's marker. `scoring.spec.ts` now expects six tasks and pins T6's chance rate (13 options).
- Result, **simulated** (scripted personas reading the page text, not people), **n = 6** (P1 to P6, 1280 and 390 px), no time claim: T6 success 6 of 6 (chance rate 1 in 13). T1 to T5 are unchanged from the committed logs (T1 and T2: 3 don't know, 3 misread; T3 to T5: 6 don't know). The 6 of 6 shows that the drawer prints the clause and its status where a reader looks; a scripted reader that follows the page's own marker cannot show that people would succeed.
- Logs: `docs/reports/v2/study-logs/sim-P1.json` to `sim-P6.json` re-exported (STUDY_EXPORT=1) with T6; scored with `app/e2e/study/score-logs.ts`.
- Run on the figma design fixture: it needs the design pack restored (`docs/design`, then `pnpm -C app fixtures:design`); without it the study build has no frame links and T1 cannot start (environment, not a code fault).
