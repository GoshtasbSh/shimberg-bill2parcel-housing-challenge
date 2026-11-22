This is the session report for F2 (public shell and static pages D1, M1, D6, D7, M12, D10, M15, and the DataSource interface), run in Claude Code cloud on branch claude/F2-public-shell from main 09f7a02 on 2026-11-08 and 2026-11-09.
Session F2 made it. It follows the RUNBOOK-v2 report sections; every timing and byte count here is from the cloud machine, not the bench machine, and is re-measured locally before merge.

# Session F2 report

## DONE
- WP3 data interface (builder UX Architect, checker Accessibility Auditor).
  - app/src/data/source.ts: DataSource interface, Result types ok / refused / unknown_run / superseded, createSource, ARCH-4 64-hex check, validator loaded lazily by dynamic import.
  - app/src/data/fixtureSource.ts: FixtureSource on synthetic runs; app/src/fixtures/synthetic/public/ (ok cafe, superseded dead, refused beef schema 2.0.0, refused 0bad no coverage_tier, figma-run under the F1 harness hash).
  - app/src/data/context.tsx (DataSourceProvider, useDataSource, useRouteRunHash), PageState.tsx (PageState, useUnit, combine, useFocusH1), defaultRun.ts.
  - app/e2e/reflow.spec.ts (390 and 320, no page scroll, Tab order) and static-routes.ts.
- WP1 shell + D1 + M1 (builder Frontend Developer, checker UI Finish-Gate Reviewer).
  - Public shell: PublicDesktopShell, PublicShell, usePhone (DesktopShell.tsx), PublicPhoneShell, BottomNav (PhoneShell.tsx), app/src/kit/PublicBars.tsx (top bar, phone bar, theme toggle with aria-pressed), public-shell.css.
  - "/" is D1 (desktop) and M1 (phone): app/src/pages/home/*, copy in app/src/content/home.ts and shell.ts. Range bars, county mini map (lazy, figma mode only), link rule in links.ts.
- WP2 D6, D7, D10, M12, M15 (builder Frontend Developer, checker Reality Checker).
  - app/src/pages/public/{HowItWorks,Reproduce,Utah}.tsx, one lazy chunk each; copy in app/src/content/{how-it-works,reproduce,utah}.ts; frame-only values in figmaHow.ts and figmaRepro.ts (figma mode only).
  - app/src/content/features.ts registry {id, session, check}, app/scripts/features-check.mjs, build-time flags in app/vite.config.ts (define block only). Unbuilt claims are absent from the production build; a features-dist test proves it, also with every check forced true for frame values.
  - D7 commands: production shows only git clone, cd (own line) and make setup; Copy writes exactly the shown lines (Playwright clipboard test).
  - D10 shows the vocab capacity-only stamp; no page shows a pass for backtest_pass null or pooled_gate_passed false.
- Lead fixes after review:
  - fixtures:design tags a bare "run_hash" label as copy (team lead ruling 2026-11-08); dist fixture-grep green again.
  - masks.json: dom_test and source line corrected for the 4 build-condition masks.
  - D1 map: the fake context rectangle is gone; the context node is an unpainted keyed box plus a PENDING pixel mask.
  - Card: optional tabIndex, role, ariaLabel (add-only); D6 registry scroll box is a named focusable region.
  - PageState pending and unknown-run states render in a main landmark.
- Tests added: Home.test.tsx (13), links.test.ts (4), source.test.ts (20), fixtureSource.test.ts (21), PageState.test.tsx (18), routes-variants.test.tsx (4 routes x 5 variants), features.test.ts, features-dist.test.ts, pages.test.tsx, a11y-fixes.test.tsx (2), fixtures-design.test.ts (+1); e2e home-states.spec.ts, reflow.spec.ts, reproduce-copy.spec.ts, figma/links-d1.spec.ts, figma/links-wp2.spec.ts.
- Existing assertions changed: App.test.tsx and routes.test.tsx "keeps / working" (h1 is now the D1 title), routes.test.tsx static count, e2e/home.spec.ts h1 regex, Home.test.tsx pending check (main.hm-main instead of main#main).
- Order deviation: WP3 builder ran first, then WP1 builder and checker, WP2 builder and checker, WP2 fix round, WP3 checker last (it audits the real pages).

## NOT DONE
- Pixel gate is RED on all 7 frames in both themes (table under CHECKS). Every remaining red is harness-class or approval-class; the team lead ruled them report only.
- D1 Rules bars: no Figure field holds per-rule numbers, so the Rules half of build condition final-approval.md:105 is unmet. Outside figma mode the Rules card shows the vocab "not computed" stamp; in figma mode the range is the headline spread over frame bar lengths. The Benchmarks bars are data-driven and tested.
- 1.4.10 loss of function at 320/390 (Bug B of the WP3 check): the phone frames draw no theme toggle and no How it works / Reproduce entry; bottom nav More goes to M8 (F5, unbuilt). Caused by the frames: v3-e item, not patched here.
- useFocusH1 is exported and tested but not wired (V28 wires it); unknown and superseded states do not move focus yet.
- L1: home.css keeps its own .sr-only rule (the kit rule in charts.css loads only with ChartFrame).

## BUGS
- Fixed in session: WP1 B1 to B3, WP2 B1 to B5 (one review round), WP3 Bug A (registry region) and Bug C (main landmark).
- Open, reported: WP3 Bug B (frames lose functions at 320/390, see NOT DONE).
- Cloud only, not F2 (same 6 as baseline main 09f7a02): test_broken_refs_fail_gc_closed[chmod], test_a_run_child_sees_the_base_env_and_the_engine_settings, test_a_run_child_ignoring_sigterm_is_sigkilled_and_its_scratch_removed, test_a_spawned_child_sees_exactly_its_allowlist_env, test_the_ingest_child_sees_exactly_the_base_six, test_the_seed_store_child_sees_the_base_six_and_the_engine_settings.

## BENCH
No make bench in the cloud. Byte sizes gz (vite production build, scripts/perf-bytes.mjs):
| item | before (main 09f7a02) | after |
|---|---|---|
| first-route JS | 81205 | 91333 (cap 92160, margin 827) |
| first-route CSS | 20269 | 21920 |
| validator chunk (lazy, not preloaded) | not loaded | 10540 (gzip -9) |
| lazy page chunks | none | HomeBody about 4.3 KB, HowItWorks 1457, Reproduce 3166, Utah 1210, public-pages JS 2144 |
- First-route growth has a reason per step, recorded in app/perf-budget.json (f2_wp1, f2_wp2, f2_end). Caps untouched.

## NUMBERS
No real numbers. Every number on F2 pages comes from synthetic fixtures (FIXTURE banner) or, in figma mode only, the gitignored design fixture. Real numbers arrive with V28.
- fixtures:design: 47 frames, 1185 data fields (was 1187: the two bare "run_hash" labels on D7 and M12 are copy now), 1137 later fields.

## CHECKS
- Agent definitions: Frontend Developer, UI Finish-Gate Reviewer, Reality Checker and Accessibility Auditor ran as their agent types. The WP3 builder ran as general-purpose and read the restored UX Architect definition as its first step. Agent runs: 7 of 8; one review round.
- git rev-parse origin/private-docs: 8069db5c9b853677d739e564cb564d94d1969c17. Base: origin/main 09f7a023a6a8c749d0220febe3acc808dcabb10c.
- make test (lead run, 2026-11-09): guard-tests ok; pytest "6 failed, 4338 passed, 9 skipped, 4 warnings in 643.81s" (the 6 cloud-only tests under BUGS), so make stopped there; I ran the rest directly:
  - pnpm -C app test: "Test Files 41 passed (41)", "Tests 563 passed (563)"
  - pnpm -C app e2e: "38 passed", "42 skipped"
- make lint: "All checks passed!", "NOTICE ok", "lint-hex: ok", exit 0. make guard: exit 0. pnpm -C app typecheck: clean.
- B2P_SESSION=F2 FIGMA_REQUIRED=1 make figma-diff: 206 passed, 21 failed, 12 skipped. The 21: 14 frame gates below plus 7 a11y.spec.ts:79 "1.4.10: every control the 1280 px actions reach is reachable at 320 px" (routes.json actions are empty for these frames, so the harness check can never pass).

```
frame              theme  diff %   worst region %            geometry misses  coverage  result
d10                dark     1.78%  1.80% Top bar[74:7892]                 10     45/45  RED
d10                light    1.79%  1.86% Top bar[62:2336]                 10     45/45  RED
d1                 dark     1.61%  2.41% Hero[74:2796]                    68   165/165  RED
d1                 light    1.65%  2.43% Hero[19:193]                     68   165/165  RED
d6                 dark     1.60%  1.82% Top bar[74:3580]                112   213/213  RED
d6                 light    1.66%  1.87% Top bar[23:526]                 112   213/213  RED
d7                 dark     1.06%  1.84% Top bar[74:3824]                 40   122/122  RED
d7                 light    1.08%  1.87% Top bar[24:545]                  40   122/122  RED
m12                dark     1.60%  1.61% Scroll[169:7495]                 55   116/116  RED
m12                light    1.64%  1.65% Scroll[142:2704]                 55   116/116  RED
m15                dark     2.74%  2.92% Scroll[154:7040]                 16     41/41  RED
m15                light    2.79%  2.97% Scroll[144:2704]                 16     41/41  RED
m1                 dark     1.72%  1.85% Scroll[74:5513]                  23     47/47  RED
m1                 light    1.78%  1.92% Scroll[32:1140]                  23     47/47  RED
```
  - Coverage full, colour misses 0, unknown keys 0 on every frame. Component gate green (130 passed in the WP2 check). Link specs green.
  - Causes of the reds (checked by two independent checkers): text raster (Linux vs Figma antialiasing); text geometry measured on ink while Figma text boxes are fixed width; textCase UPPER not applied before the string compare; exact float font-size compare (8.64px vs 8.640000343322754px); no tile_baselines entry for any F2 frame; PENDING masks; D1 county outlines c12033/c12057/c12087 differ by up to 2.6 px (V06 geometry vs the Figma drawing). Linux run is reported, not final; the macOS merge check decides.
- axe (pnpm -C app e2e:axe, grep d1|m1|d6|d7|m12|d10|m15), 14 passed, zero serious/critical:
```
axe d1 light: 0 violation rules (none), 26 passes, 1 incomplete
axe d1 dark: 0 violation rules (none), 26 passes, 1 incomplete
axe d6 light: 0 violation rules (none), 28 passes, 1 incomplete
axe d6 dark: 0 violation rules (none), 28 passes, 1 incomplete
axe d7 light: 0 violation rules (none), 24 passes, 0 incomplete
axe d7 dark: 0 violation rules (none), 24 passes, 0 incomplete
axe d10 light: 0 violation rules (none), 21 passes, 1 incomplete
axe d10 dark: 0 violation rules (none), 21 passes, 1 incomplete
axe m1 light: 0 violation rules (none), 23 passes, 1 incomplete
axe m1 dark: 0 violation rules (none), 23 passes, 1 incomplete
axe m12 light: 0 violation rules (none), 25 passes, 0 incomplete
axe m12 dark: 0 violation rules (none), 25 passes, 0 incomplete
axe m15 light: 0 violation rules (none), 21 passes, 1 incomplete
axe m15 dark: 0 violation rules (none), 21 passes, 1 incomplete
```
  - The WP3 checker also ran axe on production-mode pages at 1440 and 390 in both themes: 0 violations. Best practice only: M1 heading jumps h1 to h3 "Statewide".
- No em dash in any new or changed file; every new file names Session F2 in its first lines.
- graphify update . run (CLI).

## FOR THE TEAM LEAD
TEAM NOTEs and items that need your OK:
1. .gitignore: `!/app/src/data/` unignores the DataSource code folder (the root `data/` rule caught it). It holds no data file. Needs your OK.
2. fixtures:design (main-owned) changed by your ruling: a bare "run_hash" label is copy. One line plus one test.
3. Shared kit, add-only changes: Card (optional tabIndex, role, ariaLabel), Marks.tsx (Brand dot keys when figmaKey is passed; Seal detail optional, line left out when undefined), FuturesStrip (optional scale, figmaBoxes), Stamp and Marks icon imports by file path. Defaults render as before; component gate green. vite.config.ts: added a define block for feature flags (shared file, not main-owned).
4. Masks added, all approved_by PENDING: F2-BC105-rules-light/dark, F2-BC105-benchmarks-light/dark (build condition final-approval.md:105), F2-map-context-light/dark (no out-of-state geometry in the repo for the D1 map context). The Rules masks cover bars with no data source (see NOT DONE).
5. Harness defects (report only, per your ruling): textCase UPPER, float font-size compare, ink vs fixed text box width, no tile_baselines for F2 frames, a11y 1.4.10 action-reach fails on every frame whose routes.json actions are empty.
6. ARCH-18 reading: first route 91333 + lazy validator 10540 is about 101.9 KB gz, over 92160 if the validator counts. perf-budget.json says "including the validator"; the brief said lazy-load it. Your call.
7. Strings not in vocab.ts and not in the frame (rendered figma only or need entries): "District numbers pending", "affordable units: not modeled", "Baseline: backtest not passed", "Illustrative numbers for design review", "Illustrative", rule names and ranking sentence, the "NOT DONE" heading with ids "<id> (<session>)", "AI model needed" / "No", "backtested" (built as vocab "backtest" + "ed"), "Backtested" head, chips "sourced" / "design choice, no published source", Utah stamp reason ": no permit model for Utah", data.lock line without "(14 sources)", the unknown-run title and "superseded by " banner, the pending text. No copy confirmation string for the D7 Copy.
8. D6 glossary: frame wording differs from vocab.ts glosses, and "AI's own rating" differs from vocab "confidence". Production shows vocab; open design item.
9. features.ts checks for unbuilt features are guesses from RUNBOOK and A2 names (engine/b2p/hazard.py V17, engine/b2p/citations.yaml, engine/b2p/methods.py, validation/protocol.yaml V26, app/src/data/staticSource.ts V28 invented name, make docs and docs/method/ADDING-A-METHOD.md V34, cli "run variant" V25b, states/ut.yaml V33, Makefile reproduce reading $(RUN) V23). The owning session makes its check pass or you edit the check. New id home_county_table (F3, route /fl/:bill/:run).
10. `make reproduce RUN=0418` as drawn on D7/M12 is not real: the target ignores RUN. Hidden in production.
11. Clone URL github.com/GoshtasbSh/shimberg-bill2parcel-housing-challenge (v3-F0b) asks for credentials: the repo is not public, so a reader cannot clone it today. Keep or gate? The frame draws "cd ... && make setup" on one line; production splits cd and make setup. Confirm both meet "cd on its own line".
12. D7 terminal Copy renders in production. Reality Checker ruled it allowed (the F3 Copy rule covers "Copy sentence"); a Playwright clipboard test proves it copies the shown lines. Confirm.
13. D6 backtest stamp and D10 stamp are fixed in code (not passed / capacity only), not bound to pooled_gate_passed or source_status: V26 and V33 wire them.
14. Refusal is per unit: in fixture 0bad, county 12003 is valid and loads ok while the shell and 12001 refuse. If ARCH-17 means one bad Figure refuses the whole run, V28 needs a run-level check.
15. No schema field for the :bill slug: outside figma mode every /fl/:bill/:run link is left out until V28.
16. Three widths tuned to Chromium Inter metrics so frame line breaks hold (M15 lead max-width 355, M15 "Why" padding-right 17, M12 prerequisites max-width 322); the macOS check may need other values.
17. M12 frame draws the Results nav icon in accent with no current pill (looks like a design slip); left as a pixel diff.
18. FRAME-MAP.csv unchanged (no frame added). STATUS.md: one row appended.

Carried in from F1: the run 14 LOW harness findings (light focus-ring corners unchecked, border width unchecked, sheet single baseline, gallery seal nowrap, stroke rows by tag set, DPR 1 only, dark trace-chain/stamp/tier sheets with no PNG); Segmented/TopBar/Sheet restyle and figmaKey (F2 added PublicBars instead of changing TopBar; Segmented and Sheet still for F3); phone TopBar wraps "Live Local 4.0" (public phone bar is new, old one untouched); context/ (no folder in the pack, nothing to own yet); F1 TEAM NOTE 10 design fixture hash (FixtureSource serves the figma-run under it).

## NEXT
- Team lead: rule on items 1, 4, 5, 6, 7, 11, 12 above and on Bug B (v3-e); run the macOS merge check for the pixel gate.
- F3: D2/D2b/M2/M3 pages turn on home_county_table and the pending-F3 links; Segmented and Sheet restyle.
- V28: StaticSource implementing app/src/data/source.ts DataSource, wire useFocusH1, bill slug field, run-level refusal decision, remove FIGMA guards on Download.
- F4/F5: D4, D5, D8, M7 and M8 links turn live when those routes register.

## Resume (local)
F2r, macOS, worktree worktrees/F2-gate, branch gate/F2, main ecd1885 merged (4c2f140). pack: symlink to main checkout docs/design (figma-v2/INDEX.md present). Run budget: 1 of 8 left at start; 0 used so far in F2r.

STEP 1 (measure, macOS, 2026-11-08): `FIGMA_REQUIRED=1 B2P_SESSION=F2 make figma-diff` exit 2: 21 failed, 206 passed, 12 skipped (1.5 min, load 2.8).

| frame | theme | diff % | worst region % | geometry misses | coverage | type misses (UPPER / float size) | mask errors | tile |
|---|---|---|---|---|---|---|---|---|
| d1 | light | 1.67 | 2.50 Hero[19:193] | 68 | 165/165 | 17 (14 / 3) | 6 (3 masks PENDING) | no baseline |
| d1 | dark | 1.64 | 2.49 Hero[74:2796] | 68 | 165/165 | 17 (14 / 3) | 6 | no baseline |
| d6 | light | 1.57 | 1.70 Top bar[23:526] | 112 | 213/213 | 9 (9 / 0) | 0 | no baseline |
| d6 | dark | 1.51 | 1.64 Top bar[74:3580] | 112 | 213/213 | 9 (9 / 0) | 0 | no baseline |
| d7 | light | 1.20 | 1.70 Top bar[24:545] | 40 | 122/122 | 1 (1 / 0) | 0 | no baseline |
| d7 | dark | 1.18 | 1.66 Top bar[74:3824] | 40 | 122/122 | 1 (1 / 0) | 0 | no baseline |
| d10 | light | 1.74 | 1.77 Frame[62:2362] | 10 | 45/45 | 4 (4 / 0) | 0 | no baseline |
| d10 | dark | 1.73 | 1.76 Frame[74:7918] | 10 | 45/45 | 4 (4 / 0) | 0 | no baseline |
| m1 | light | 1.87 | 2.01 Scroll[32:1140] | 23 | 47/47 | 7 (4 / 3) | 0 | no baseline |
| m1 | dark | 1.81 | 1.95 Scroll[74:5513] | 23 | 47/47 | 7 (4 / 3) | 0 | no baseline |
| m12 | light | 1.87 | 1.89 Scroll[142:2704] | 55 | 116/116 | 1 (1 / 0) | 0 | no baseline |
| m12 | dark | 1.83 | 1.85 Scroll[169:7495] | 55 | 116/116 | 1 (1 / 0) | 0 | no baseline |
| m15 | light | 2.84 | 3.02 Scroll[144:2704] | 16 | 41/41 | 4 (4 / 0) | 0 | no baseline |
| m15 | dark | 2.81 | 2.98 Scroll[154:7040] | 16 | 41/41 | 4 (4 / 0) | 0 | no baseline |

Cap 0.5%. No frame has a text_widths entry yet. Every type miss is harness-class: textCase UPPER compare (frame string vs Figma raw case) or float font-size compare (8.64 vs 8.640000343). Allowances cannot clear check 4; only a harness fix can (harness edits banned in this session).

1.4.10 at 320 px, red on all 7 frames. Unreached on every frame: link Florida results, Rules from the bill, How it works, Reproduce; button Find a place, Toggle light and dark theme. d1 and m1 also: link "Open the answer and the map", link "Open the answer" (x2, not on the lead list), the Reproduce card link.

After STEP 1 the team lead approved +3 runs (STATUS "F2r/F5r runs"): 4 runs used in F2r = WP-A builder, WP-A checker, WP-B builder, WP-B checker. Lead rulings came in mid-session; the WP-A builder and checker were resumed (same runs) to apply and confirm them. No review round.

Merged local main during F2r: 45be2f6, 3f58bc7 (type check: textCase + float32 size), 3f5f8a5 (1801121 a11y walk role+name, e006f11 frame tile_baselines test), 73ab1cf, 226600d.

### WP-A text width (commits 9f48b92, 86be855, 6d7e763)
DONE:
- app/e2e/figma/allowances.json: 14 text_widths entries TW-<slug>-<theme> (target frame:<slug>) for d1 d6 d7 d10 m1 m12 m15, measured on macOS 2026-11-08, label estimate, approved_by team lead 2026-11-08. Runs method box (hug texts, delta_w -1.84..+2.53; texts ending in the D5 arrow icon to -13.55) and ink (Figma fixed-width TEXT boxes, delta -9.52..+4.48), dy -0.50..+0.01. Geometry rows for Figma fixed-width TEXT boxes (reason "Figma fixed-width TEXT box, Range ink narrower", lead 2026-11-08) and boxes that follow text deltas (<= 1.61 px on non-text nodes). 14 tile_baselines frame:<slug>/<theme>.
- app/e2e/figma/masks.json: 6 F2 masks approved_by "team lead 2026-11-08". New masks (kind pixel): F2-map-c12033/c12057/c12087 light+dark (STATUS "F2r pixel items" 1), F2-m12-nav-results, F2-m12-nav-more, F2-m12-citation-1..3 light+dark (items 3), F2-map-tile-736-816 light+dark [736,816,8,8] (STATUS "F2r pixel items 2"). Mask area d1 1.49%, m12 0.08% (cap 5%).
- Code: app/src/layout/public-shell.css (Figma radii 10/5, .ps-kbd svg line height so ⌘K is 1 line, icon colour text-secondary), app/src/pages/public/public-pages.css (Figma radii, containers stretch to Figma width: .pg-eqs, variant text 300, phone .pg-variant/.pg-lic-head/.pg-actions), app/src/pages/home/Home.css (Figma radii; Districts and Counties "Open the answer" label min-width 107px = Figma box), app/src/pages/home/HomeBody.tsx (card class q-<id>), app/src/kit/FuturesStrip.tsx (add-only: scaled labels paddingTop 1, Chrome baseline 1 px high at 8.64/10.32 px). Tests: figma-components.test.tsx (scaled label padding), Home.test.tsx (q-<id> class), red first.
- Radius and icon colour values read from F0b REST nodes (worktrees/f0b-raw, read only).

### WP-B 1.4.10 at 320 px (commit b817540)
DONE:
- app/src/kit/PublicBars.tsx (add-only): PhoneTopBar `menu` prop + PhoneMenu: native button "Menu" (aria-expanded, aria-controls), visually hidden until focus (approved, STATUS "F2r WP-B items"), panel `<nav aria-label="Main">` rendered only while open: Florida results, Rules from the bill, How it works, Reproduce (aria-current) and the theme button (aria-pressed). Escape closes, focus returns. Drawn "More" link to M8 kept.
- app/src/layout/public-shell.css menu rules; app/src/content/shell.ts menuLabel; app/src/pages/public/chrome.tsx (sectionNav shared by DeskBar and PhoneBar), HowItWorks.tsx, Reproduce.tsx, Utah.tsx (PhoneBar current).
- app/src/pages/home/Home.tsx + HomeBody.tsx: M1Rest below the M1 fold (hero link, Benchmarks, Districts, Fees, Who benefits cards, Reproduce card) with D1 text and names (approved). Phone search name "Find a place" = 1280 name.
- Tests: app/src/layout/phone-menu.test.tsx (6, red first), Home.test.tsx D1/M1 control parity.
- app/perf-budget.json: cssGzipBytes 22097, firstRouteJsGzipBytes 91550 (cap 92160), note f2r_wpb (approved).
Root causes: phone shell (<= 480 px) is a separate tree with no top-bar section links or theme toggle; phone search name differed; M1 rendered only its 3 drawn cards. None was display:none, tabindex or clipping.

### BUGS (F2r)
- ⌘K counted 2 lines -> svg taller than mono-small line -> svg height var(--type-mono-small-line) -> gate check 3 d1.
- F2 cards radius 12 vs Figma 14/16/18 -> kit default -> per-class Figma radii -> gate check 5d.
- Futures strip scaled label baseline 1 px high (dy -1.0 > TEXT_DY_MAX 0.75) -> Chrome rounds baseline -> paddingTop 1 on scaled labels -> figma-components.test.tsx.
- Districts/Counties arrow 1.3 px left -> label narrower than Figma box -> min-width 107px -> gate geometry d1.
- 320 px controls unreachable -> no phone menu, name mismatch, M1 missing D1 links -> Menu disclosure, name, M1Rest -> phone-menu.test.tsx, Home.test.tsx parity, a11y 1.4.10.

### BENCH
UI only, no engine change: no make bench (load 4.9-19 during session, would be not judged).

### CHECKS (F2r, macOS, HEAD before report commit 8208d9e)
- pack: symlink to main checkout docs/design.
- `make test lint` exit 0: pytest 4537 passed, 2 skipped; vitest 42 files 572 passed; e2e 50 passed; ruff "All checks passed!"; mypy "Success: no issues found in 98 source files"; lint-hex ok.
- `FIGMA_REQUIRED=1 B2P_SESSION=F2 make figma-diff` exit 0: 227 passed, 12 skipped (component variants without a theme), 0 failed. 1.4.10, 1.4.12, 1.4.4, 2.4.11, axe all pass on the 7 frames.

| frame | theme | diff % | worst region % | geometry misses | coverage | result |
|---|---|---|---|---|---|---|
| d1 | light | 0.065 | 0.130 | 0 | 165/165 | PASS |
| d1 | dark | 0.063 | 0.119 | 0 | 165/165 | PASS |
| d6 | light | 0.051 | 0.107 | 0 | 213/213 | PASS |
| d6 | dark | 0.052 | 0.130 | 0 | 213/213 | PASS |
| d7 | light | 0.005 | 0.107 | 0 | 122/122 | PASS |
| d7 | dark | 0.007 | 0.152 | 0 | 122/122 | PASS |
| d10 | light | 0.144 | 0.107 | 0 | 45/45 | PASS |
| d10 | dark | 0.145 | 0.107 | 0 | 45/45 | PASS |
| m1 | light | 0.142 | 0.150 | 0 | 47/47 | PASS |
| m1 | dark | 0.132 | 0.137 | 0 | 47/47 | PASS |
| m12 | light | 0.005 | 0.114 | 0 | 116/116 | PASS |
| m12 | dark | 0.006 | 0.128 | 0 | 116/116 | PASS |
| m15 | light | 0.050 | 0.153 | 0 | 41/41 | PASS |
| m15 | dark | 0.043 | 0.157 | 0 | 41/41 | PASS |

Tile worst / baseline: d1 5.83 / 4.32, d6 5.98 / 4.86, d7 4.96 / 4.13, d10 4.96 / 4.13, m1 5.18 / 4.17, m12 4.96 / 4.13, m15 4.96 / 4.13 (light / dark, estimate, margin 1).
- WP-A checker (Evidence Collector): PASS twice. 1124 runs vs DOM within 0.005 px; ink runs = inkSpan of pack PNG; baselines = tileDiffWorst; masks no larger than pixelmatch diff bbox; plants red: letter-spacing, 3 px shift, dx past bound, PENDING mask, 2 px county shift, 2 px arrow shift, PENDING tile mask.
- WP-B checker (Accessibility Auditor): PASS. 240 keyboard checks at 320/390 px light/dark (Tab, Enter/Space, Escape, Shift+Tab, focus ring 15.4:1 light, white halo dark), axe open menu 0 violations, one "Main" landmark, no horizontal scroll. Plants red: no aria-expanded, renamed link, tabindex -1, display:none Reproduce card.
- Harness files unchanged by F2r (only allowances.json and masks.json entries).

### FOR THE TEAM LEAD (F2r)
1. STATUS "F2r pixel items 2" names Manatee/Hardee; the 8x8 tile [736,816] touches Lee 12071, Collier 12021, Charlotte 12015 (both checkers confirm). Rect right, row text needs the fix (only the project lead writes Decisions).
2. LOW harness: county masks with keys and no `exempt` get "all" (gate.spec.ts:59), so the 3 county paths also skip colour checks; `["geometry","pixel"]` would keep the choropleth fill checked. checks.ts:633 dx bound (sum of |delta_w|) is loose for frames (105.58 on d7); checks.ts:285-290 a geometry dw row widens a non-text key's band. a11y.spec.ts tabWalk re-walks the page per menu (slow, not wrong).
3. LOW UI (WP-B checker): Menu pill covers half the brand when focused (2.4.11 AA ok, 2.4.12 AAA fail); panel stays open after focus leaves, Escape works only inside the wrapper; aria-controls points to a missing id while closed; D1 audience section and two H2s have no M1 counterpart; M1 Counties/Rules card links go to the base answer (from the M1 frame).
4. LOW tests: pages.test.tsx:31 findByRole default 1000 ms flakes under load; one unexplained vitest exit 1 right after a figma-diff, not reproduced in 3 reruns. FuturesStrip paddingTop measured only at 8.64 and 10.32 px.
5. Run count: 4 of 4 approved F2r runs used.

### NEXT (F2r)
- Project lead: independent re-gate on macOS, merge F2, then F5.
- F3 / V28 / F4 as in NEXT above.

SKILLS USED: caveman, graphify (CLI query + update), superpowers:test-driven-development (builders, tests red first), Playwright (checkers own scripts), superpowers:verification-before-completion. Not run in F2r: find-skills, ui-visual-validator, fixing-accessibility, figma:figma-design-to-code skills (agents used the gate and Playwright directly).
READY: unblocks F3, F4, V28, V33, V34, F7
