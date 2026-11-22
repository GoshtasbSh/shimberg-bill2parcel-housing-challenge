# Session FU1: LOW follow-up cleanup (F2, F3, F5 gate notes)

This report covers session FU1 (local Claude Code, branch v3/FU1 in worktrees/FU1, base main dd7d9fe, later main d97f05e merged). It closes the routed LOW/MEDIUM notes from the F2, F3 and F5 gates. Every kept item tightens a check and has a planted test that is red on main. The project lead ran both checkers.

## DONE

WP1 (harness and app):
- (b) F3 follow-up 2. `MASK_CAP_CEILINGS` = d2 5.2, d2-loading 5.2, d2b 7.1 (both themes).
  - `validateMaskCaps` errors on any other frame or on a cap over its ceiling.
  - `maskCapFor` falls back to 5% in those cases.
  - `MASK_CAP_OVERRIDE_MAX` stays only as the outer bound.
  - Tests: "plant: a d2 cap of 5.3 fails and is never applied"; "plant: an override on m3 (no approved ceiling) fails and is never applied".
- (c) F3 follow-up 3, geometry.h part only. `skipAxes(exempt, text)` skips geometry.h only for a TEXT node. New `maskExemptions(masks)` takes geometry.h only from a non-PENDING mask, and `gate.spec.ts` uses it in place of its local `exemptions()`.
  - Tests: "plant: a geometry.h shift on a non-TEXT key fails even under a geometry.h mask"; "plant: a geometry.h shift on a key outside an approved mask (PENDING) fails"; "skipAxes reads geometry.h for a TEXT node only (FU1)".
  - The y-band part is NOT DONE (see below).
- (d) F3 follow-up 5. The 10 F3-halfrow-* masks now have approved_by "project lead 2026-11-09 (F3 lead rulings: half-pixel row masks)". Text only: rect, reason and exempt are unchanged.
  - Test: "the 10 F3-halfrow masks cite F3 lead rulings; rect, reason and exempt unchanged".
- (e) F5 follow-up 3. `lazyFixtureSource` in app/src/data/context.tsx now resets the cache in a `.catch` after the success step, so a throw from `FixtureSource()` is not cached.
  - Test (context.test.ts): "plant: FixtureSource() throwing on the first load is not cached; the second unit call imports again and succeeds".
- (f) F2 LOW follow-up 2. New exempt value `"geometry"` skips the x, y, w and h axes and nothing else. It is set on F2-map-c12033, c12057 and c12087, light and dark (6 masks), with the detail text corrected.
  - These keys are now coverage-required, and colour checks 5 and 5b run on them and pass (see CHECKS).
  - Tests: "\"geometry\" skips all four box axes, nothing else"; "the six committed c12033, c12057, c12087 masks are geometry-only (colour checks 5/5b run there)".

WP2 (engine):
- (a) F3 follow-up 4. In `build_context` (engine/b2p/geo.py), the current data.lock row for the source is reused when it equals the new row in every field except fetched_at. The module header then cites that row's fetched_at.
  - `atomic_write` of flContextData.ts now runs before `append_lock_only`.
  - Test: "test_context_rerun_on_another_day_keeps_the_ts_bytes_and_one_lock_row" (fake clock on geo's own `dt` only, loopback server). It checks equal .ts bytes, exactly 1 lock row, and that the .ts exists at each append.
- (b) F3 follow-up 7. test_geo_context.py loads the pack with `rules.read_yaml` and no longer imports yaml.
  - Test: "test_this_file_loads_yaml_only_through_the_rules_loader".
  - The skipif decorator is back on the committed-module test (WP2 checker L1).

Files: app/e2e/figma/lib/checks.ts, app/e2e/figma/lib/checks.test.ts, app/e2e/figma/gate.spec.ts, app/e2e/figma/masks.json, app/src/data/context.tsx, app/src/data/context.test.ts, engine/b2p/geo.py, engine/tests/test_geo_context.py, docs/reports/v2/STATUS.md (FU1 rows), this report. app/e2e/figma/a11y.spec.ts equals main again.

Commits:
- beda7ae: merge main dd7d9fe.
- a60bac9: item (e).
- 274423d: items (a) to (d) and (f).
- 6433d88: WP2.
- 44ce13d: (c) y-band revert.
- a7d1054: report and WP2 L1.
- Merge of main d97f05e (STATUS only).
- d285d10: (a) revert.
- The final report commit.

## NOT DONE

- (a) F3 follow-up 1, phone-only control passes. CARRYOVER -> F7.
  - Reverted in d285d10 because it turned a green frame red.
  - The final figma-diff showed d3 1.4.10 ("every control the 1280 px actions reach is reachable at 320 px by keyboard") red, missing `button "Showing: why this number" (x1)`.
  - d3 is a desk frame (1440 px). Its 320 px walk finds that disclosure only through pass 3 (disclosure name suffix), which (a) limited to phone frames.
  - A/B on the same build: main harness passes, branch fails. After the revert, d3 1.4.10 passes on the branch (2 of 2 alone).
- (c) y band for y_exempt runs. CARRYOVER -> F7.
  - The lead's bounded rule: band = the mask's keyed Figma rows ± tol_px. One edge may extend only by an offset the mask declares. A run's |dy| may be at most the declared offset, else tol_px.
  - That rule fails every committed y_exempt run in allowances.json:
    - BN-2-light and BN-2-dark (d2b, footer "Showing 11 of 67 counties ..."): dy 12.66 is over the declared offset 12. footer_region_y_offset_px holds only a = 12 and b = 2; the 13 px reading is in divider_note prose only.
    - BN-3-light and BN-3-dark (d3): dy -13, -32 and -38.5 are over tol 0.25, because the mask declares no offset.
  - So d2b and d3 (light and dark) would turn red. They are green on main.
  - Per lead rule 5, the band part was reverted in 44ce13d. textRunMisses, textMaskRects and the gate text-run wiring equal main.
  - The F3 LOW "y_exempt dy has no upper bound" stays open.

## BUGS

- WP1 (c), first build (274423d). Found by the WP1 checker: the y band joined the recorded rows (Figma y + dy), so it grew past the mask (BN-3 top 933 -> 920, BN-2 bottom 1042 -> 1054.66). Cause: the band was built from the record, not from the mask. Fix: band part reverted (44ce13d); see NOT DONE.
- WP2 L1. Found by the WP2 checker: the new test went in under the existing skipif, and the committed-module test lost its guard. Fix: decorator moved back (a7d1054). Test: the 5 geo context tests pass.
- WP1 (a). Found by the final figma-diff: d3 1.4.10 went red. Cause: the d3 desk frame relies on the disclosure-suffix pass. Fix: (a) reverted (d285d10). Test: d3 1.4.10 is green alone after the revert.

## BENCH

- No engine bench: the geo context write order only changed, which is not a hot path. No other engine file changed.
- App gz bytes (estimate). Method: `pnpm -C app build`, gzip -9 per JS asset, branch vs main with only context.tsx swapped, same machine, load about 30.
  - All JS: 217,902 -> 217,926 B (+24).
  - Entry chunk (index): 8,060 -> 8,071 B (+11, the lazyFixtureSource `.catch` step).
  - Other chunks differ by 1 to 3 B because of chunk-hash name strings.
  - Verdict: kept (no route budget crossed).

## NUMBERS

- Unit tests (synthetic): checks.test.ts 149 pass after both reverts (157 at 274423d). context.test.ts 2 pass. test_geo_context.py 5 pass.
- Planted tests red on main (checker-verified): WP1 had 18 cases red on main and green on the branch at 274423d. For WP2, the rerun test fails on main's geo.py (byte diff at the header date), and main's test file has 2 yaml hits.
- Final runs (real fixtures, macOS, load 15 to 45; each failure is explained under CHECKS):
  - make test pytest: 4745 passed, 5 failed, 2 skipped (2057 s).
  - pnpm -C app test: 753 passed, 6 failed, 18 skipped.
  - pnpm -C app e2e: 138 passed, 2 failed, 44 skipped.
  - figma-diff: 437 passed, 4 failed, 10 skipped.
- An early 1.4.10 A/B ran before the Dropbox fix, on stale fixtures (not judged): 8 fails on both sides. It missed the d3 regression that the final run found with real fixtures.

## CHECKS

- WP1 checker (UI Finish-Gate Reviewer, lead-run), worktrees/FU1-scratch/wp1-check-274423d.md: FAIL on (c) y band only; a, b, d, e and f PASS. Fixed by reverting the band part (44ce13d), which the lead accepted. Item (a) was reverted later after the final figma-diff (d285d10).
- WP2 checker (Codebase Archaeologist, lead-run), worktrees/FU1-scratch/wp2-check-6433d88.md: PASS. 6 hostile tests pass, and the planted tests are red on main.
- Design pack: fixed by the team lead (0 zero-byte JSON files). `fixtures:design` ran inside make figma-diff.
- `make test lint`: B2P_DATA_DIR, B2P_DATA_LOCK and B2P_FGIO_GDB on worktrees/FU1-scratch; main d97f05e merged.
  - pytest: 4745 passed, 5 failed, 2 skipped.
    - All 5 fails are timing asserts in engine/tests/test_licence_classes.py, at load about 40. For example, 1.36 s against < 1.0.
    - The tests: test_hostile_long_tokens_are_classified_in_linear_time [names spaced, by spaced, cc spaced sa, Creative Commons Attribution nd] and test_bug_k_patterns_run_in_linear_time_on_one_megabyte [by spaced, n c spaced].
    - Each passed when run alone at least once (load 21 to 28). "cc spaced sa" failed once alone (0.0915 s against < 0.05), then passed.
    - FLAKY under load. FU1 changes no licence code.
  - make test stopped at pytest, so the app steps were run one by one.
  - pnpm -C app test: 6 fails in why.test.tsx, review-page.test.tsx and run-pages.test.tsx (findBy timeouts, "Test timed out in 5000ms").
    - The 3 files alone then had 2 fails. Each of those passed alone twice.
    - FLAKY under load. FU1 changes none of these files.
  - pnpm -C app e2e: 2 fails, both "D2b overflow on a length-stress run" (desktop and phone, toBeVisible). Both passed when run alone. FLAKY under load.
  - make lint: red only at `b2p data notice --check`.
    - The check looks for NOTICE next to B2P_DATA_LOCK, and the scratch has no NOTICE. The scratch data.lock is byte-identical to the repo data.lock.
    - Rerun with B2P_DATA_LOCK unset (repo lock, same bytes): make lint exit 0 (ruff, mypy, call lint, tsc, lint-hex).
- `FIGMA_REQUIRED=1 B2P_SESSION=FU1 make figma-diff` (figma-diff id FU1; port 4393 waited for): 437 passed, 4 failed, 10 skipped.
  - w6 light and w6 dark: the known F6 red.
  - d3 1.4.10: caused by item (a). Reverted in d285d10; green alone after the revert.
  - m1 links-d1 "every drawn link's href is its destination route": fails the same with main's harness on the same build. Pre-existing, not FU1.
  - Per-frame table (pixel gate; item (a) touches only the a11y walk, so its revert does not change this table). 62 rows green; red only w6 light and w6 dark, as on main:

```
frame              theme  diff %   worst region %            geometry misses  coverage  result
d10                dark     0.14%  0.11% Top bar[74:7892]                  0     45/45  green
d10                light    0.14%  0.11% Top bar[62:2336]                  0     45/45  green
d1                 dark     0.06%  0.12% Hero[74:2796]                     0   165/165  green
d1                 light    0.07%  0.13% Hero[19:193]                      0   165/165  green
d2-loading         dark     0.05%  0.70% Breadcrumb[74:79                  0     53/53  green
d2-loading         light    0.04%  0.56% Breadcrumb[62:24                  0     53/53  green
d2-zoom200         dark     0.08%  0.10% Map header[74:82                  0     57/57  green
d2-zoom200         light    0.08%  0.15% Frame[62:2822]                    0     57/57  green
d2b                dark     0.08%  0.70% Breadcrumb[75:53                  0   243/243  green
d2b                light    0.07%  0.56% Breadcrumb[45:17                  0   243/243  green
d2c                dark     0.18%  0.70% Breadcrumb[74:63                  0   115/115  green
d2c                light    0.16%  0.56% Breadcrumb[45:22                  0   115/115  green
d2                 dark     0.16%  0.70% Breadcrumb[74:26                  0   122/122  green
d2                 light    0.17%  0.56% Breadcrumb[16:41                  0   122/122  green
d3                 dark     0.09%  0.71% Breadcrumb[74:29                  0   207/207  green
d3                 light    0.11%  0.80% Breadcrumb[20:34                  0   207/207  green
d6                 dark     0.05%  0.13% Top bar[74:3580]                  0   213/213  green
d6                 light    0.05%  0.11% Top bar[23:526]                   0   213/213  green
d7                 dark     0.01%  0.15% Top bar[74:3824]                  0   122/122  green
d7                 light    0.00%  0.11% Top bar[24:545]                   0   122/122  green
d9                 dark     0.10%  0.84% Breadcrumb[74:66                  0   196/196  green
d9                 light    0.09%  0.71% Breadcrumb[49:21                  0   196/196  green
m10                dark     0.17%  0.60% Bottom nav[154:5                  0     58/58  green
m10                light    0.19%  0.61% Bottom nav[148:3                  0     58/58  green
m12                dark     0.01%  0.13% Phone top bar[16                  0   116/116  green
m12                light    0.01%  0.11% Bottom nav[142:2                  0   116/116  green
m15                dark     0.04%  0.16% Bottom nav[154:7                  0     41/41  green
m15                light    0.05%  0.15% Bottom nav[144:2                  0     41/41  green
m16                dark     0.13%  0.24% Sheet (peek)[154                  0     35/35  green
m16                light    0.12%  0.24% Sheet (peek)[150                  0     35/35  green
m1                 dark     0.13%  0.14% Scroll[74:5513]                   0     47/47  green
m1                 light    0.14%  0.15% Scroll[32:1140]                   0     47/47  green
m2                 dark     0.08%  0.19% Sheet (peek)[74:                  0     45/45  green
m2                 light    0.07%  0.18% Sheet (peek)[32:                  0     45/45  green
m3                 dark     0.09%  0.23% Frame[74:5619]                    0     41/41  green
m3                 light    0.09%  0.24% Frame[32:1392]                    0     41/41  green
m4                 dark     0.01%  0.12% Bottom nav[74:56                  0     46/46  green
m4                 light    0.01%  0.12% Bottom nav[33:14                  0     46/46  green
m5                 dark     0.10%  0.17% Phone top bar[74                  0     60/60  green
m5                 light    0.10%  0.17% Phone top bar[33                  0     60/60  green
m8                 dark     0.15%  1.23% Bottom nav[74:59                  0     44/44  green
m8                 light    0.15%  1.20% Bottom nav[33:17                  0     44/44  green
m9                 dark     0.08%  0.16% Bottom nav[169:7                  0   108/108  green
m9                 light    0.07%  0.15% Bottom nav[147:2                  0   108/108  green
spec-focus-states  dark     0.01%  0.06% Frame[74:8259]                    0     17/17  green
spec-focus-states  light    0.01%  0.05% Frame[62:2878]                    0     17/17  green
w1                 dark     0.06%  0.07% Main[74:4032]                     0   130/130  green
w1                 light    0.01%  0.01% Workbench sideba                  0   130/130  green
w2b                dark     0.07%  0.08% Main[74:6465]                     0   110/110  green
w2b                light    0.01%  0.01% Main[45:2536]                     0   110/110  green
w2                 dark     0.07%  0.08% Main[74:4479]                     0   113/113  green
w2                 light    0.01%  0.01% Main[27:731]                      0   113/113  green
w3c                dark     0.01%  0.02% Dialog[74:7178]                   0   224/224  green
w3c                light    0.05%  0.06% Main[57:2200]                     0   224/224  green
w3                 dark     0.13%  0.15% Main[74:4220]                     0   204/204  green
w3d                dark     0.01%  0.03% Dialog[74:7461]                   0   219/219  green
w3d                light    0.05%  0.06% Main[57:2498]                     0   219/219  green
w3e                dark     0.01%  0.02% Main[74:7547]                     0   223/223  green
w3e                light    0.05%  0.06% Main[57:2797]                     0   223/223  green
w3                 light    0.20%  0.24% Main[26:677]                      0   204/204  green
w5                 dark     0.06%  0.07% Main[74:5427]                     0   109/109  green
w5                 light    0.01%  0.01% Workbench sideba                  0   109/109  green
w6                 dark     4.33%  5.27% Main[74:4792]                    38    71/109  RED
w6                 light    3.94%  4.79% Main[28:841]                     38    71/109  RED
```

- (f) check: d1 light and dark have colourMisses 0 and no unmatched entry for c12033, c12057 or c12087. Colour checks 5 and 5b now run on the three keyed county masks and pass, so (f) is kept.
- `graphify update .`: "No code-graph topology changes detected".
- `pnpm -C app exec tsc --noEmit` exit 0. ruff check and format --check pass on the WP2 files.
- LOW (checker notes, no review round):
  - WP1: the (f) plant "county key geometry-free" uses a 1 px shift, which the geometry tolerance absorbs, so it passes on main too. The red proof for (f) rests on the skipAxes test and the masks test.
  - WP1: the geometry.h plants fail on main through a missing export. The checker proved the behaviour separately with main's `exemptions()`.
  - WP2 L2: the kept-row lookup reads data.lock outside `gen_lock` (geo.py build_context), while `_appended` reads it again inside the lock. This is a race only with a concurrent context build of the same source, which does not happen in practice.
  - WP2 L3: the YAML scan test checks substrings; `__import__("yaml")` or `ruamel.yaml` would pass it. An AST import check would be stricter.

- Post-merge recheck (main 3e4ed92: F4, V05c and V10 merged; merge commit 0f12454, no conflicts; load 100 to 146):
  - masks.json keeps both sides: 330 masks, 28 F4 entries, the 10 halfrow approver texts and the 6 geometry-only county masks. allowances.json mask_caps are unchanged and within the ceilings. checks.test.ts and context.test.ts: 151 passed.
  - make lint: exit 0 with the repo data.lock. With the scratch data.lock it is red only at the NOTICE check (scratch has no NOTICE; same as before).
  - figma-diff (id FU1): 436 passed, 5 failed, 10 skipped. Per-frame table: 62 rows green and 2 RED (w6 light and dark, the known F6 red). This equals the table above.
  - The other 3 fails:
    - links-d1 m1: the known F7 red.
    - no-api "zero /api requests in figma mode": page.goto timeout of 120000 ms at load 146; passed alone, so FLAKY.
    - results-map "plant: a wrong tier on the component specimen fails the class check": misses [] where ["c12071"] was expected. It fails alone too, and it fails the same with every FU1 app file swapped to main 3e4ed92 (app diff vs main 0 files), so it is not FU1. TEAM NOTE for the F4 owner: this plant is red on main 3e4ed92 on this machine.

## FOR THE TEAM LEAD

- TEAM NOTE (route to F7): item (a) needs a ruling first. The d3 desk walk depends on the disclosure-suffix pass (`button "Showing: why this number"`). Options:
  - an approved per-frame allowance for pass 3 on d3;
  - an app change so the 320 px name equals the desk name.
- TEAM NOTE (route to F7): to bound the y band for y_exempt runs, the masks need numeric offsets. Then the band rule and the |dy| bound can run without turning d2b or d3 red.
  - BN-2 (d2b) needs a numeric declared footer offset: 13 (divider in flow) or the measured 12.66.
  - BN-3 (d3) needs a declared y offset per run (measured -13, -32, -38.5).
- TEAM NOTE: m1 links-d1 fails with main's harness too (pre-existing; no FU1 file touches it).
- TEAM NOTE: make lint's NOTICE check reads NOTICE next to B2P_DATA_LOCK. A lint run on a scratch clone fails unless NOTICE is copied with data.lock (add it to the scratch-clone rule).
- Flaky under load (passed alone): 6 licence timing params, 2 app vitest workbench tests, e2e D2b overflow.
- No data writes and no network fetch. Tests used worktrees/FU1-scratch. No main-checkout merge-step commands are needed.

## NEXT

- Project lead: merge gate (independent checker, merge main, make test lint). A judged bench is not needed: no engine hot path changed.
- F7: the (a) control-pass ruling, the (c) y band with numeric offsets, and the open "y_exempt dy has no upper bound" note.

SKILLS USED: caveman (session hook). The TDD order (failing test first, red on main proven) was followed by hand; no other skill was loaded through the Skill tool, and /find-skills was not run.
READY: unblocks F7, V29
