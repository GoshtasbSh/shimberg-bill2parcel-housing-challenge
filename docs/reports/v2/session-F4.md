# F4 builder report

## DONE

- Step 0 cd88626. WP1 79f62a1. WP2 8cf03a9. F4 runbook defines two implementation work packages, followed by final builder checks.
- D4/M6 Compare. Default-method benchmarks, fixture-driven RankAcrossBeta, existing Tornado specimen. No method, statistic or interval selectors or run control.
- D5/M7 Rules. Evidence quote and clause reference from the rules unit. D5 rejected count from rule statuses. Phone production view pages through available clauses.
- D8/M13 Housing Impact Note. Required legislative staff line beneath title. Caveats from Figure.cannot_say. Excluded counties from Figure FIPS and source places.
- Lazy run routes in compare.tsx. Pending, missing/invalid and empty states exercised by planted fixture cases.
- Files:
- `app/e2e/f4-states.spec.ts`
- `app/e2e/figma/allowances.json`
- `app/e2e/figma/masks.json`
- `app/src/charts/RankAcrossBeta.tsx`
- `app/src/charts/Tornado.tsx`
- `app/src/data/fixtureSource.ts`
- `app/src/data/source.ts`
- `app/src/fixtures/synthetic/public/figma-run.2e2cb981009bebbff24b3672334d176ec88152b8ec0e23c7c4db852089e5d9e6.json`
- `app/src/pages/compare/Compare.tsx`
- `app/src/pages/compare/CompareChrome.tsx`
- `app/src/pages/compare/Note.tsx`
- `app/src/pages/compare/NoteSpecimen.tsx`
- `app/src/pages/compare/Rules.tsx`
- `app/src/pages/compare/RulesSpecimen.tsx`
- `app/src/pages/compare/RunFrame.tsx`
- `app/src/pages/compare/compare-page.css`
- `app/src/pages/compare/compare.test.tsx`
- `app/src/pages/compare/figmaCompare.ts`
- `app/src/pages/compare/note-rules.css`
- `app/src/pages/compare/note-rules.test.tsx`
- `app/src/pages/home/links.test.ts`
- `app/src/routes/public/compare.tsx`
- `app/src/routes/routes.test.tsx`
- `docs/reports/v2/F4-checkpoint.md`
- `docs/reports/v2/STATUS.md`
- `docs/reports/v2/session-F4.md`

## NOT DONE

- CARRYOVER -> V30. Production ranking over β, tornado sensitivity and paired comparison logic. D4/M6 marks supplied by the design fixture.
- CARRYOVER -> V28 WP3 / V30. Live rule ledger and full clause provenance. Missing evidence uses NOT FOUND.
- CARRYOVER -> V28 / V34. Public data downloads, comparison exports and impact-note exports.
- CARRYOVER -> V31. M3 SourceMarker accessible name and review-frame axe triage.
- CARRYOVER -> F7. Shared Figma link-action and gallery county-tier plant checks.
- CARRYOVER -> F6. W6 light/dark pixel gate red inherited per STATUS.md F3 MERGED.

## BUGS

- F4 page tests RED before route registration. Lazy route registration and source-unit wiring fixed. Planted Figure, clause evidence and rejected count tests.
- Missing CountyMap style caused TS2741. Existing MapStyle supplied to the note specimen. Typecheck passed.
- M13 screenshot height short by 1 px. Rounded outer map height to 294 px. Geometry and coverage checked again.
- Figma-only route text reached production bundle. Compile-time figma guards and fixture-sensitive CSS cleanup. Production fixture-grep passed.
- Full Vitest caught direct status strings and old unbuilt /rules expectation. Route labels use vocabLabel. Link test asserts registered /rules and a separate unregistered route. Targeted 12 passed.
- `make lint` exit 2, case_lint rejected `Compare.tsx` and `compare.css` stems. Renamed CSS to compare-page.css and updated two imports. `uv run python -I tools/case_lint.py` exit 0.
- D5 active-card tile excess from chip placement. Moved the paint edge 0.5 px without moving text. Measured tile allowances, no mask for chip paint.

## BENCH

`pnpm -C app build` exit 0. First-route JS 91,699 → 91,831 (WP1) → 92,033 B gz (final). +334 B for lazy route registration and chunk references, including +3 B after the filename fix. Cap 92,160 B, 127 B headroom. Entry CSS 22,116 → 22,116 B gz. Pass.

| JS chunk | Baseline B gz | WP2 final B gz |
| --- | ---: | ---: |
| HomeBody | 3,621 | 3,617 |
| HowItWorks | 1,466 | 1,480 |
| Reproduce | 3,183 | 3,196 |
| Utah | 1,222 | 1,236 |
| Results | 4,947 | 4,983 |
| Why | 2,081 | 2,110 |
| County | 10,632 | 10,399 |
| CountyMap | 2,325 | 2,322 |
| Gallery | 14,671 | 13,484 |
| ProjectPage | 2,986 | 2,986 |
| DraftPage | 3,479 | 3,481 |
| CheckPage | 2,113 | 2,112 |
| ResultsPage | 2,522 | 2,522 |
| ReviewPage | 8,540 | 8,514 |
| RefusalPage | 771 | 771 |
| Compare | absent | 1,869 |
| Rules | absent | 1,146 |
| Note | absent | 1,111 |

## NUMBERS

Mac F4 captures, fixture mode.

| Frame | Theme | Diff | Worst region | Geometry misses | Coverage | Result |
| --- | --- | ---: | ---: | ---: | ---: | --- |
| D4 | light | 0.06% | 0.58% | 0 | 165/165 | Green |
| D4 | dark | 0.07% | 0.72% | 0 | 165/165 | Green |
| D5 | light | 0.03% | 0.58% | 0 | 169/169 | PENDING mask |
| D5 | dark | 0.04% | 0.72% | 0 | 169/169 | PENDING mask |
| D8 | light | 0.07% | 0.09% | 0 | 107/107 | PENDING mask |
| D8 | dark | 0.07% | 0.10% | 0 | 107/107 | PENDING mask |
| M6 | light | 0.26% | 0.29% | 0 | 56/56 | Green |
| M6 | dark | 0.27% | 0.30% | 0 | 56/56 | Green |
| M7 | light | 0.02% | 0.12% | 0 | 38/38 | Green |
| M7 | dark | 0.01% | 0.12% | 0 | 38/38 | Green |
| M13 | light | 0.07% | 0.61% | 0 | 103/103 | PENDING mask |
| M13 | dark | 0.06% | 0.60% | 0 | 103/103 | PENDING mask |

## CHECKS

- `FIGMA_REQUIRED=1 B2P_SESSION=F4 make figma-diff` exit 2. Playwright 473 passed, 10 failed, 10 skipped. Six F4 failures only PENDING mask metadata. W6 light/dark F6 carryover, M1→M3 link harness failure and gallery wrong-tier plant failure.
- Final stylesheet rename only changes asset references. Both figma builds emit 10 CSS assets with identical SHA-256 content. F4 gate accessibility checks passed (1.4.4, 1.4.10 incl. keyboard actions at 320 px, 1.4.12, 2.4.11).
- `FIGMA_REQUIRED=1 B2P_SESSION=F4 pnpm -C app e2e:axe` exit 0, 76 passed. All 12 F4 frame/theme runs zero axe violations. Eight serious findings on other sessions' frames in both themes. See FOR THE TEAM LEAD.
- `UV_OFFLINE=1 UV_PYTHON_DOWNLOADS=never B2P_STATEWIDE=0 pnpm -C app e2e app/e2e/f4-states.spec.ts` exit 0. 18 passed (desktop and phone).
- `UV_OFFLINE=1 UV_PYTHON_DOWNLOADS=never B2P_STATEWIDE=0 make lint` exit 0 after the stylesheet rename. Ruff, mypy (106 files), case guard, NOTICE, generated files, typecheck and lint-hex pass.
- `UV_OFFLINE=1 UV_PYTHON_DOWNLOADS=never B2P_STATEWIDE=0 make test lint` exit 2. Pytest 4746 passed, 3 skipped, 1 failed in 3972.84 s. `api/tests/test_runs.py::test_cancelling_a_queued_run_ends_it_cancelled_and_it_never_runs` timed out waiting for the follow-up job after its write-results step finished. Earlier run 4747 passed, 3 skipped. No F4 API/engine diff. `uv run pytest -q -rs api/tests/test_runs.py::test_cancelling_a_queued_run_ends_it_cancelled_and_it_never_runs` exit 0, 1 passed in 29.39 s.
- `pnpm -C app test` exit 1 (69 failed, 701 passed, 1 skipped) at measured 1-minute load 240.21. F4 compare/note 5000 ms timeouts. `pnpm -C app exec vitest run --maxWorkers=1` exit 1 (40 failed, 708 passed, 1 skipped, 2 fork-worker response timeouts). ESCALATE full Vitest after two attempts. Test timeouts unchanged. Focused final rerun exit 1 (24 passed, 1 skipped, 3 failed). Compare 1440/390 and Note disclaimer hit 5000 ms timeouts. Fixture privacy, link tests and route registry green in focused rerun. Earlier F4 targeted runs green.
- Standalone `pnpm -C app e2e --workers=2` exit 1 before running tests, `Timed out waiting 180000ms from config.webServer.` Host 1-minute load measured 280.66 around exit. `pnpm -C app e2e --workers=1` exit 1, 155 passed, 44 skipped, 3 failed. All 18 F4 cases passed again. Existing D2b checks at results.spec.ts:35 (desktop) and :117 (desktop/phone) waited 5000 ms for the first table row while the route was pending.
- Exact combined command tail:

  ```text
  1 failed, 4746 passed, 3 skipped, 2 warnings in 3972.84s (1:06:12)
  make: *** [test] Error 1
  ```

- Standalone lint tail:

  ```text
  pnpm -C app lint:hex
  lint-hex: ok
  ```

- graphify update . via WP2 post-commit hook. Fresh graphify-out/graph.json verified, 20,887 nodes / 50,496 links. RankAcrossBeta, RulesSpecimen and NoteSpecimen nodes present.
- Targeted WP1 39 tests passed. Focused WP1 pixel/a11y 14 passed. WP2 targeted 42 passed, 1 skipped. Figma-mode fixture validator 1 passed, 3 skipped. Focused WP2 a11y 20 passed.
- F0b M13 pixel-gated. M6/M7 pixel-gated per F4 work order and scope. No F4 reflow-only frame.
- Mac text_widths / tile_baselines are estimates from captures. No text-width masks.
- F2 link helper resolves registered routes and canonical run_hash. Same-session D5/M7 targets registered in WP2. External drawn destinations are F2/F3/F5 MERGED. No external pending-session destination from F4 frames. Incoming D1/D6/D7/D10/M12/M15 links to F4 remain pending-F4 in the harness until merge.
- venue: Codex, model NOT FOUND (exact app model ID unavailable in session metadata).
- git rev-parse HEAD before report commit: 8cf03a9dd34a4909c356230ec185959a4e104e5e. Final build includes staged stylesheet rename.

## FOR THE TEAM LEAD

- All 28 F4 masks PENDING. Area per theme: D5 0.249%, D8 0.084%, M13 0.260%. Percent of whole frame from PNG dimensions D5 1440 × 1180, D8 1440 × 1972, M13 390 × 2927. Approval required for the masked frames to pass.

| Frame | Theme | Rect px | Frame area | Reason |
| --- | --- | --- | ---: | --- |
| D5 | light | [1280,292,132,32] | 0.249% | frame has no count; build condition final-approval.md:23,:105 |
| D5 | dark | [1280,292,132,32] | 0.249% | frame has no count; build condition final-approval.md:23,:105 |
| D8 | light | [568,1160,24,32] | 0.027% | V06 cb_2025 coast and county boundary geometry differs from the Figma vector. Localized map edge cluster measured in the F4 Mac captures. Uses F3 tier classes and existing display geometry. |
| D8 | light | [508,1056,24,24] | 0.020% | V06 cb_2025 coast and county boundary geometry differs from the Figma vector. Localized map edge cluster measured in the F4 Mac captures. Uses F3 tier classes and existing display geometry. |
| D8 | light | [532,1116,16,24] | 0.014% | V06 cb_2025 coast and county boundary geometry differs from the Figma vector. Localized map edge cluster measured in the F4 Mac captures. Uses F3 tier classes and existing display geometry. |
| D8 | light | [604,1172,16,20] | 0.011% | V06 cb_2025 coast and county boundary geometry differs from the Figma vector. Localized map edge cluster measured in the F4 Mac captures. Uses F3 tier classes and existing display geometry. |
| D8 | light | [556,1204,16,12] | 0.007% | V06 cb_2025 coast and county boundary geometry differs from the Figma vector. Localized map edge cluster measured in the F4 Mac captures. Uses F3 tier classes and existing display geometry. |
| D8 | light | [428,992,12,12] | 0.005% | V06 cb_2025 coast and county boundary geometry differs from the Figma vector. Localized map edge cluster measured in the F4 Mac captures. Uses F3 tier classes and existing display geometry. |
| D8 | dark | [568,1160,24,32] | 0.027% | V06 cb_2025 coast and county boundary geometry differs from the Figma vector. Localized map edge cluster measured in the F4 Mac captures. Uses F3 tier classes and existing display geometry. |
| D8 | dark | [508,1056,24,24] | 0.020% | V06 cb_2025 coast and county boundary geometry differs from the Figma vector. Localized map edge cluster measured in the F4 Mac captures. Uses F3 tier classes and existing display geometry. |
| D8 | dark | [532,1116,16,24] | 0.014% | V06 cb_2025 coast and county boundary geometry differs from the Figma vector. Localized map edge cluster measured in the F4 Mac captures. Uses F3 tier classes and existing display geometry. |
| D8 | dark | [604,1172,16,20] | 0.011% | V06 cb_2025 coast and county boundary geometry differs from the Figma vector. Localized map edge cluster measured in the F4 Mac captures. Uses F3 tier classes and existing display geometry. |
| D8 | dark | [556,1204,16,12] | 0.007% | V06 cb_2025 coast and county boundary geometry differs from the Figma vector. Localized map edge cluster measured in the F4 Mac captures. Uses F3 tier classes and existing display geometry. |
| D8 | dark | [428,992,12,12] | 0.005% | V06 cb_2025 coast and county boundary geometry differs from the Figma vector. Localized map edge cluster measured in the F4 Mac captures. Uses F3 tier classes and existing display geometry. |
| M13 | light | [260,1552,24,32] | 0.067% | V06 cb_2025 coast and county boundary geometry differs from the Figma vector. Localized map edge cluster measured in the F4 Mac captures. Uses F3 tier classes and existing display geometry. |
| M13 | light | [196,1448,28,24] | 0.059% | V06 cb_2025 coast and county boundary geometry differs from the Figma vector. Localized map edge cluster measured in the F4 Mac captures. Uses F3 tier classes and existing display geometry. |
| M13 | light | [220,1508,16,24] | 0.034% | V06 cb_2025 coast and county boundary geometry differs from the Figma vector. Localized map edge cluster measured in the F4 Mac captures. Uses F3 tier classes and existing display geometry. |
| M13 | light | [292,1564,16,20] | 0.028% | V06 cb_2025 coast and county boundary geometry differs from the Figma vector. Localized map edge cluster measured in the F4 Mac captures. Uses F3 tier classes and existing display geometry. |
| M13 | light | [244,1596,20,12] | 0.021% | V06 cb_2025 coast and county boundary geometry differs from the Figma vector. Localized map edge cluster measured in the F4 Mac captures. Uses F3 tier classes and existing display geometry. |
| M13 | light | [116,1384,16,12] | 0.017% | V06 cb_2025 coast and county boundary geometry differs from the Figma vector. Localized map edge cluster measured in the F4 Mac captures. Uses F3 tier classes and existing display geometry. |
| M13 | dark | [260,1552,24,32] | 0.067% | V06 cb_2025 coast and county boundary geometry differs from the Figma vector. Localized map edge cluster measured in the F4 Mac captures. Uses F3 tier classes and existing display geometry. |
| M13 | dark | [196,1448,28,24] | 0.059% | V06 cb_2025 coast and county boundary geometry differs from the Figma vector. Localized map edge cluster measured in the F4 Mac captures. Uses F3 tier classes and existing display geometry. |
| M13 | dark | [220,1508,16,24] | 0.034% | V06 cb_2025 coast and county boundary geometry differs from the Figma vector. Localized map edge cluster measured in the F4 Mac captures. Uses F3 tier classes and existing display geometry. |
| M13 | dark | [292,1564,16,20] | 0.028% | V06 cb_2025 coast and county boundary geometry differs from the Figma vector. Localized map edge cluster measured in the F4 Mac captures. Uses F3 tier classes and existing display geometry. |
| M13 | dark | [244,1596,20,12] | 0.021% | V06 cb_2025 coast and county boundary geometry differs from the Figma vector. Localized map edge cluster measured in the F4 Mac captures. Uses F3 tier classes and existing display geometry. |
| M13 | dark | [116,1384,16,12] | 0.017% | V06 cb_2025 coast and county boundary geometry differs from the Figma vector. Localized map edge cluster measured in the F4 Mac captures. Uses F3 tier classes and existing display geometry. |
| M13 | light | [0,2926,390,1] | 0.034% | M13 export is 2926.5 px tall. Figma PNG last row is partial alpha, Chromium full-page capture last row is opaque. F3 half-pixel row precedent. |
| M13 | dark | [0,2926,390,1] | 0.034% | M13 export is 2926.5 px tall. Figma PNG last row is partial alpha, Chromium full-page capture last row is opaque. F3 half-pixel row precedent. |

- Harness bug -> F7. M1 links-d1.spec.ts checks the correct M1→M3 href, opens the route, then waits 5000 ms for `data-figma-key=m3` without running the routes.json action. First render is m2. Pixel gate clicks `m2/Sheet (peek)[0]`, and M3 light/dark pass. F4 did not edit the harness.
- Harness bug -> F7. results-map.spec.ts:162 plants a different tier on gallery county 12071. Light expects `["c12071"]`, got `[]`. Diagnostic confirmed tier-1 on county 12071 before full-page screenshot, then original tier-3 light / tier-2 dark after capture. Five sampled pixels per theme equal Figma colors. Unplanted checks pass. F4 did not edit the gallery component or class check.
- Both harness failures reproduced with `B2P_SESSION=F4 pnpm -C app exec playwright test -c playwright.figma.config.ts --project=gate --workers=1 -g 'm1: every drawn link|wrong tier on the component specimen'` exit 1, 2 failed.
- F3 follow-ups (1)–(3) remain harness work for F7. F4 harness read-only.
- TEAM NOTE (design-origin, V31): W3/W3d/W3e serious color-contrast on `.wb-dim > span` (Commit rules v1.3.0), all six theme cases. Figma button opacity 0.5, verified in nodes/{light,dark} for those frames. Axe ratios 2.18:1 light (#ffffff on #80bab5) and 3.1:1 dark (#0f171b on #2f6f69) vs 4.5:1. Dimmed button enabled in figma mode, disabled when commit is unavailable in production.
- TEAM NOTE (implementation, V31): M3 serious label-content-name-mismatch both themes. `.rs-ph-src` shows SourceMarker text. Its aria-label "Why this number: clause, rule, engine" omits the number (Phone.tsx:188). Outside F4 scope.
- TEAM NOTE: D5 count region required by final-approval.md:23,:105. D8/M13 coast and county edges use V06 geometry.

## NEXT

WP2 BUILT

Paste CODEX-F4.md part D in a new chat. Team lead reviews 28 PENDING masks. Checker reruns broad tests when the host is available and owns the gate decision and STATUS row. F4-specific plan has no WP3 implementation scope. Five-hour heartbeat stays active per user.

SKILLS USED: figma-design-to-code, ui-visual-validator, playwright-skill, fixing-accessibility, test-driven-development, systematic-debugging, verification-before-completion, caveman

## CHECKS (checker)

Reviewed `git diff main...HEAD` at `a7ffde4` on `v3/F4`. Verdict **FAIL** for the D4 Tornado text and the D8/M13 later-field reader. Figma mask approvals remain **PENDING**.

| Item | Verdict | Evidence |
| --- | --- | --- |
| WP1 D4/M6 default methods and read-only compare | PASS | `app/src/pages/compare/Compare.tsx:50` excludes method variants. `app/src/pages/compare/compare.test.tsx:21` checks desktop and phone controls, and :36 plants a validated median. |
| WP1 RankAcrossBeta | PASS | `app/src/charts/RankAcrossBeta.tsx:1` marks V30 ownership. `app/src/pages/compare/Compare.tsx:77` uses the shared component for both fixture layouts. |
| WP1 Tornado reuse and direction in text | FAIL | D4 calls the existing Tornado's specimen branch at `app/src/pages/compare/Compare.tsx:87`. `app/src/charts/Tornado.tsx:29` names the low and high input ends globally, but :41–45 puts each row's direction exclusively in bars hidden from assistive technology. The accessible row reads only the input name, so it cannot convey which end moves the answer up or down. The passing direction test at `app/src/pages/compare/compare.test.tsx:54` exercises the separate runtime branch. |
| WP2 D5/M7 clause quote and citation | PASS | `app/src/pages/compare/RulesSpecimen.tsx:39` and :182 read design quotes. `app/src/pages/compare/Rules.tsx:19`–22 reads the runtime evidence quote and clause citation. The planted quote and citation passed at `app/src/pages/compare/note-rules.test.tsx:50`. |
| WP2 D5 rejected-rule count | PASS | `app/src/pages/compare/Rules.tsx:27`–33 counts rejected statuses from the rules unit and passes the result to D5. `app/src/pages/compare/RulesSpecimen.tsx:163` renders it. The planted count moved from 1 to 2 in the test at `app/src/pages/compare/note-rules.test.tsx:50`. |
| WP2 D8/M13 staff disclaimer and Figure caveats | PASS | `app/src/pages/compare/Note.tsx:24`–25 and `app/src/pages/compare/NoteSpecimen.tsx:164`–165 place the disclaimer below the heading. Both render `Figure.cannot_say` at `Note.tsx:40` and `NoteSpecimen.tsx:192`. The runtime caveat plant at `app/src/pages/compare/note-rules.test.tsx:27` passed. The generated-figure test at :64 passed with `pnpm -C app exec vitest run --mode figma src/pages/compare/note-rules.test.tsx -t 'validates the generated'` (exit 0, 1 passed, 3 skipped). |
| WP2 F1 later-field reader | FAIL | `app/src/data/fixtureSource.ts:31` eagerly loads the D8/M13 design JSON in a second reader. Lines 52–53 extract the later-field values `cannot_say` and `run_hash` directly, bypassing `laterField()`. The caveat rendering test verifies the output and the diff proves the reader rule is broken. |
| Route registration and F4 links | PASS | `app/src/routes/public/compare.tsx:9`–22 registers the three lazy run routes. `app/src/pages/compare/CompareChrome.tsx:42` and `app/src/pages/compare/RulesSpecimen.tsx:123` and :175 resolve links through `linkTo`. The registered D5 route and canonical hash assertion passed at `app/src/pages/home/links.test.ts:26`. |
| No-frame states | PASS | `pnpm -C app e2e app/e2e/f4-states.spec.ts` exited 0, 18 passed. Pending, missing and empty cases passed at desktop 1440 px and phone 390 px for all three routes (`app/e2e/f4-states.spec.ts:25`, :34, :41). |
| Vitest | PASS on rerun | `pnpm -C app test` exited 1 (769 passed, 1 skipped, 1 failed), waiting on a W5 heading at `app/src/workbench/run-pages.test.tsx:76`. `pnpm -C app exec vitest run --maxWorkers=2` exited 0 (770 passed, 1 skipped). |
| Lint | PASS | `uv run b2p data notice` and `make lint` both exited 0 using `worktrees/F4-scratch`. Ruff, mypy, generated files, typecheck and lint-hex passed. |
| F4 reflow and focus | PASS | `app/e2e/figma/a11y.spec.ts:105`, :112, :120, :127 and :199 passed on all six F4 frames, including keyboard access at 320 px. |
| F4 axe | PASS | `FIGMA_REQUIRED=1 B2P_SESSION=F4 pnpm -C app e2e:axe` exited 0 (76 passed). All 12 F4 frame/theme cases at `app/e2e/figma/axe.spec.ts:16` reported zero violations. |
| First-route gzip budget | PASS | `pnpm -C app build` exited 0. Gzipping the three JS assets in `app/dist/index.html:9`–11 with Python zlib gave 92,037 B against the 92,160 B cap. Lazy chunks measured Compare 1,870 B, Rules 1,152 B and Note 1,106 B. These are checker build sizes. Before/after values in BENCH are the builder's measurements. |

`FIGMA_REQUIRED=1 B2P_SESSION=F4 make figma-diff` exited 2 (474 passed, 9 failed, 10 skipped). Frame verdicts below come from the independent gate run at `app/e2e/figma/gate.spec.ts:79`. For the six PENDING cases the only F4 errors were mask approval metadata at :275. The shared run also reproduced W6 light and dark pixel failures at :276–280 and the M1→M3 harness failure at `app/e2e/figma/links-d1.spec.ts:42`. The gallery wrong-tier failure from the builder report did not recur.

| Frame | Theme | Diff | Worst region | Geometry misses | Coverage | Verdict |
| --- | --- | ---: | ---: | ---: | ---: | --- |
| D4 | light | 0.061% | 0.579% | 0 | 165/165 | PASS |
| D4 | dark | 0.071% | 0.723% | 0 | 165/165 | PASS |
| M6 | light | 0.264% | 0.295% | 0 | 56/56 | PASS |
| M6 | dark | 0.265% | 0.295% | 0 | 56/56 | PASS |
| D5 | light | 0.035% | 0.579% | 0 | 169/169 | PENDING |
| D5 | dark | 0.043% | 0.723% | 0 | 169/169 | PENDING |
| M7 | light | 0.018% | 0.125% | 0 | 38/38 | PASS |
| M7 | dark | 0.015% | 0.125% | 0 | 38/38 | PASS |
| D8 | light | 0.071% | 0.094% | 0 | 107/107 | PENDING |
| D8 | dark | 0.067% | 0.095% | 0 | 107/107 | PENDING |
| M13 | light | 0.073% | 0.608% | 0 | 103/103 | PENDING |
| M13 | dark | 0.064% | 0.604% | 0 | 103/103 | PENDING |

**For the team lead**

- PENDING D5 count region, 2 masks total, 0.249% per theme (`app/e2e/figma/masks.json:6395`, :6413).
- PENDING D8 map edges, 12 masks total, 0.084% per theme (`app/e2e/figma/masks.json:6431`, :6533).
- PENDING M13 map edges and partial PNG row, 14 masks total, 0.260% per theme (`app/e2e/figma/masks.json:6635`, :6737, :6839, :6856). All 28 rectangles and reasons are listed in the builder table above.
- Axe reproduced six serious contrast findings on W3/W3d/W3e and two serious accessible-name findings on M3, across both themes. See the builder TEAM NOTEs at `docs/reports/v2/session-F4.md:172`–173.

## FIX BUILT

- WP1. Each D4 Tornado row now announces its input, the direction at each end, and the illustrated bar widths in pixels (`app/src/charts/Tornado.tsx:40`). The design has no numeric sensitivity output. D4's Figma keys, bar styles, and measured pixel differences match the checker run.
- WP2. The extractor sends the D8/M13 caveats and formatted citation through the existing reader in `laterField.ts` (`app/scripts/fixtures-design.mjs:177`, `app/src/data/fixtureSource.ts:44`). It preserves the bill and run aliases needed by the existing link harness. Missing caveats and citation show “not computed,” and Copy appears only when the citation is available (`app/src/pages/compare/NoteSpecimen.tsx:202`).
- Test first. `pnpm -C app exec vitest run --mode figma src/pages/compare/compare.test.tsx src/pages/compare/note-rules.test.tsx src/fixtures/fixtures-design.test.ts -t 'exposes the specimen|note later fields are missing|sends note specimen'` exited 1 with all three new tests failing. The final focused command `pnpm -C app exec vitest run --mode figma --maxWorkers=1 src/pages/compare/compare.test.tsx src/pages/compare/note-rules.test.tsx src/fixtures/fixtures-design.test.ts src/data/fixtureSource.test.ts -t 'exposes the specimen|note later fields are missing|sends note specimen|validates the generated|no owned later key|every key of the generated'` exited 0 with 6 passed and 36 skipped by the filter.
- Full Vitest. `pnpm -C app exec vitest run --maxWorkers=1 --testTimeout=20000` exited 1 with 771 passed, 2 skipped, and the existing W5 heading timeout at `app/src/workbench/run-pages.test.tsx:76`. `pnpm -C app exec vitest run --maxWorkers=1 src/workbench/run-pages.test.tsx src/pages/public/pages.test.tsx` then exited 0 with 32 passed. The two Figma-mode tests ran separately above.
- `make lint` exited 0 after the scratch NOTICE refresh. `FIGMA_REQUIRED=1 B2P_SESSION=F4 pnpm -C app e2e:axe` exited 0 with 76 passed. All 12 F4 frame/theme cases reported zero violations.
- `FIGMA_REQUIRED=1 B2P_SESSION=F4 make figma-diff` exited 2 with 474 passed, 9 failed, and 10 skipped. D4, M6 and M7 passed in both themes, with the same pixel differences and coverage as the checker run. D5, D8 and M13 still have 28 PENDING masks across six frame/theme cases. W6 light/dark and the M1→M3 harness check reproduced the checker failures.

## CHECKS (recheck)

Rechecked `v3/F4` at `af6e463` using `git diff f1bf715...HEAD` and `git diff main...HEAD`. **PASS for F4.** Both prior failures cleared; no new F4 defect found. Mask approvals remain pending.

| Item | Verdict | Evidence |
| --- | --- | --- |
| D4 Tornado accessible text | PASS | `app/src/charts/Tornado.tsx:40` gives each list item an accessible name with the input, both directions, and the illustrated bar widths. `app/src/pages/compare/compare.test.tsx:67` checks that name; :54 checks the runtime table separately. |
| D8/M13 later-field caveats and citation | PASS | `app/scripts/fixtures-design.mjs:177` sends both values to the shared later-field store and preserves the link aliases. The second JSON reader is gone. `app/src/data/fixtureSource.ts:44` reads all caveats via the F1 module's `laterNodes()`; :47 reads the citation via `laterField()`. `app/src/pages/compare/NoteSpecimen.tsx:202` shows “not computed” and omits Copy when the citation is absent. |
| Focused Figma Vitest | PASS | `pnpm -C app exec vitest run --mode figma --maxWorkers=1 --testTimeout=20000 src/pages/compare/compare.test.tsx src/pages/compare/note-rules.test.tsx src/fixtures/fixtures-design.test.ts src/data/fixtureSource.test.ts -t 'exposes the specimen\|note later fields are missing\|sends note specimen\|validates the generated\|no owned later key\|every key of the generated\|the design run hash \(F1 harness\|laterField reads later-fields'` exited 0: 8 passed, 34 filtered out. This covered the two fixes, both generated Note figures, and the missing-field plant at `app/src/pages/compare/note-rules.test.tsx:75`. The initial unfiltered Figma-mode run exited 1 (36 passed, 6 failed); the six failures were production-only expectations run against Figma content. |
| Full Vitest | PASS | `pnpm -C app exec vitest run --maxWorkers=1 --testTimeout=20000` exited 0: 57 files passed, 772 tests passed, 2 skipped. The first run with `--maxWorkers=2` exited 1 (770 passed, 2 skipped, 2 failed on W3 queries at `app/src/workbench/review-page.test.tsx:88` and :100); both passed on rerun. |
| Lint | PASS | `uv run b2p data notice` and `make lint` (target at `Makefile:45`) each exited 0 with F4 scratch data. Typecheck, generated-file checks and lint-hex passed. |
| Axe | PASS | `FIGMA_REQUIRED=1 B2P_SESSION=F4 pnpm -C app e2e:axe` exited 0: 76 passed. All 12 F4 frame/theme cases had zero violation rules (`app/e2e/figma/axe.spec.ts:16`). Shared W3/W3d/W3e and M3 findings were already recorded above. |
| F4 reflow and focus | PASS | All 25 F4 checks that ran passed (`app/e2e/figma/a11y.spec.ts:105`, :112, :120, :127 and :199). |
| F4 Figma pixel gate | PASS | D4, M6 and M7 passed in both themes (`app/e2e/figma/gate.spec.ts:79`). D5, D8 and M13 reported only the known 28 pending masks at :275. |

`FIGMA_REQUIRED=1 B2P_SESSION=F4 make figma-diff` exited 2: 474 passed, 9 failed, 10 skipped. Six red cases were mask approval metadata; the other three were the known W6 light/dark failures (`app/e2e/figma/gate.spec.ts:276`) and the M1→M3 link harness failure (`app/e2e/figma/links-d1.spec.ts:42`).

| Frame | Theme | Diff | Worst region | Geometry misses | Coverage | Verdict |
| --- | --- | ---: | ---: | ---: | ---: | --- |
| D4 | light | 0.061% | 0.579% | 0 | 165/165 | PASS |
| D4 | dark | 0.071% | 0.723% | 0 | 165/165 | PASS |
| M6 | light | 0.264% | 0.295% | 0 | 56/56 | PASS |
| M6 | dark | 0.265% | 0.295% | 0 | 56/56 | PASS |
| M7 | light | 0.018% | 0.125% | 0 | 38/38 | PASS |
| M7 | dark | 0.015% | 0.125% | 0 | 38/38 | PASS |
| D5 | light | 0.035% | 0.579% | 0 | 169/169 | PENDING |
| D5 | dark | 0.043% | 0.723% | 0 | 169/169 | PENDING |
| D8 | light | 0.071% | 0.094% | 0 | 107/107 | PENDING |
| D8 | dark | 0.067% | 0.095% | 0 | 107/107 | PENDING |
| M13 | light | 0.073% | 0.608% | 0 | 103/103 | PENDING |
| M13 | dark | 0.064% | 0.604% | 0 | 103/103 | PENDING |

## MASK APPROVAL (2026-11-14)

The team lead approved all 28 masks: D5 rejected-rule count (2), D8/M13 V06 `cb_2025` coast and county boundaries (24), and the M13 partial-alpha half-pixel export row (2). See the **F4 masks** decision in `STATUS.md`. Only the approver and date fields changed.

Post-approval pixel checks passed for all 12 F4 frame/theme cases, including D5, D8 and M13 in both themes.

READY: unblocks FU1
