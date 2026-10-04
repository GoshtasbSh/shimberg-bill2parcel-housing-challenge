# Session 09 report: app kit, Florida map, chrome, phone layout

Date 2026-10-03. Branch `s09-app-kit` (worktree `~/code/bill2parcel-s09`), merged with main after Session 01. Lead orchestrated only. Builders and checkers fresh per WP, fix loops until PASS.

## DONE

Atlas kit built once. All data via props, no API. All numbers fixtures, labeled illustrative.

- WP0 deps: `react-router` 8.4.0, `@fontsource/albert-sans` 5.3.0, `@fontsource/jetbrains-mono` 5.3.0, exact pins. README disclosure: fonts bundled, no Google Fonts call at runtime.
- WP1 tokens + primitives: `app/src/kit/tokens.css` (KIT light + dark + `data-theme` + `data-theme-scope`), `Controls.tsx` (Button, SelectorPill, ThemeToggle, Segmented), `Icons.tsx`, `Pills.tsx` (Chip, StatusPill x8).
- WP2 `Panel.tsx` (Panel, Headline, Callout, FixtureBanner, formatCount), `Lists.tsx` (ListRow, Legend with hatched proxy swatch), `DataTable.tsx` (DataTable, RangeBar).
- WP3 map: `map/FloridaMap.tsx`, `map/flMapData.ts` (67 counties from prototype data), `map/ScaleBar.tsx`. Six-class ramp, hatch, no-estimate fill, callouts, selection event with FIPS, keyboard, titles.
- WP4 charts: `charts/ChartFrame.tsx` (table toggle + interval definition), `DotWhisker.tsx`, `BuildOutCurve.tsx`, `Funnel.tsx`, `Tornado.tsx`, plus `chartUtil.ts`, `charts.css`. Ramp checked with dataviz validator.
- WP5 chrome: `kit/TopBar.tsx` (TopBar, Breadcrumb), `kit/Rail.tsx` (Rail, ManifestFooter), `kit/Sheet.tsx` (Sheet 3 snaps, BottomNav), `layout/DesktopShell.tsx` (AppShell picks by width), `layout/PhoneShell.tsx`.
- WP6 gallery: `gallery/Gallery.tsx`, `gallery/fixtures.ts`, routes `/` and `/gallery` in `App.tsx`, `main.tsx`.
- Tests: vitest `kit/kit.test.tsx`, `kit/kit-data.test.tsx`, `map/map.test.tsx`, `charts/charts.test.tsx`, `layout/shells.test.tsx`, `gallery/gallery.test.tsx`. Playwright `e2e/gallery.spec.ts`, `keyboard.spec.ts`, `map-geometry.spec.ts`, `visual.spec.ts` (capture mode + compare mode), old `home.spec.ts`.
- Visual baselines: 12 PNG under `app/e2e/__screenshots__/{desktop-1440x900,phone-390x844}/`, captured from the prototype (not the gallery) via `B2P_PROTOTYPE_URL`. Seven regions: top bar, impact card, legend, county list, runs header, rail (1440 only), phone chrome (390 only).
- Gallery screenshots (lead, Playwright MCP): `docs/reports/session-09-shots/s09-gallery-{1440,390}-{light,dark}.png`.
- Touched only `app/`, `README.md` (1 line), report + shots. No `engine/`, `api/`.

## NOT DONE

- Map/List segmented control in gallery lacks the map and list icons the prototype has. Not in the seven pixel regions. Fix in Session 10 when Overview screen assembled.
- Gallery map hatch looks heavier than prototype map. Checker traced it: prototype has duplicate `id="hatch"` across hidden SVGs so its map hatch mostly invisible; our pattern def identical to KIT. Kept KIT behavior.
- File budget over: charts 7 source files vs 5 (`chartUtil.ts`, `charts.css` extra), map 3 vs 2 (`ScaleBar.tsx` extra, HTML bar to match prototype), vitest 6 files vs 5 (`kit-data.test.tsx`, split to stay under 300 lines). Total TS/TSX under `app/src` + `app/e2e`: 37 (project cap 60). Question for user in DECISIONS.
- Visual compare runs on macOS only (baselines are macOS font renders). Linux CI skips it with reason. Rail at 390 and phone chrome at 1440 skipped: prototype hides those regions at those widths.
- Subagent checkers could not load Playwright MCP (ToolSearch off for them): they used repo `@playwright/test` and viewed PNGs. Lead redid MCP check for map, 390/1440, light/dark.
- Dark theme has no prototype: legibility check only, not pixel match.
- Public flip, CodeQL, branch protection: still pending from Session 00.

## BUGS

- Gallery map cropped at 390 (panhandle off left edge, SVG 160 px wide, no callouts) and over-zoomed at 1440 (south cut, Duval/Orange callouts missing, Map/List hidden) -> root cause: gallery map container sizing differed from prototype `.flmap` rules; only viewBox attribute was unit-tested -> fixed container sizing -> `the 67 counties, four callouts and Map/List control fit the container and viewport` + `the county union has the prototype's aspect and position` (map-geometry.spec.ts, both viewports).
- Scale bar text cut, N arrow collided with "0" at 390 -> bar drawn inside SVG, prototype uses HTML bar hidden on phone -> `ScaleBar.tsx` -> `the scale bar and north arrow are complete, clear of the impact card, and the size of the prototype's`, `on phones the map carries no scale bar, so nothing collides at the lower left`.
- `fixtures.ts` redeclared full hex palettes + `rgb(255 255 255)` for side-by-side themes (drift risk, breaks no-#fff rule intent) -> `tokens.css` now has `[data-theme-scope=light|dark]` -> checker grep: zero hex in fixtures; `gallery has both a light and a dark section`.
- CI red on first push (run 37168541680): 3 map-geometry tests `net::ERR_FILE_NOT_FOUND` for `docs/design/3-projects.html` -> root cause: spec read the prototype, gitignored by private-repo rule, absent on fresh clone and CI; local `make test` hid it because docs/design exists here; lead caught it only after push, checker had not used a fresh clone -> split each test into gallery-only (always runs) + prototype-relative (skips with printed reason via `existsSync`) -> `the 67 counties, four callouts and Map/List control fit the container and viewport`, `the scale bar and north arrow are complete and clear of the impact card`, `on phones the map carries no scale bar, so nothing collides at the lower left`; prototype-relative twins `the county union has the prototype's aspect and position`, `the scale bar is the size of the prototype's`. Fresh-clone check now part of the checker script.
- Builder rounds before this (commits `b86333b`, `d37bf52`, `8eeade7`, `4cee562`, `083426f`, `0a69631`): checker FAILs on chrome geometry, sheet handle under 44 px, tornado/dot-median colors, status pill fallback, chip overflow, map sign format. All fixed with tests-first; see `git log main..HEAD`.
- Pixel round 1 FAIL: interval en dash, run/seed footer wrapped, phone selector columns -> fixed in `43c632f`.

## NUMBERS

All real measurements. Fixture values (31,000 etc.) are illustrative design data, not model output.

- `make test` (final tree 4fb5df8, merged with S01, Node 22.22.3, prototype present locally): rc 0, 38 s wall. pytest 103 passed in 8.03 s (Session 01 tests included). vitest 7 files, 128 tests passed. Playwright 32 passed, 22 skipped, 13.6 s.
- Fresh clone, no gitignored docs (checker, `CI=1 make test`): rc 0. pytest 103, vitest 128, Playwright 29 passed, 25 skipped (prototype-relative tests skip with printed reason). Gallery-only geometry tests ran there.
- `make lint` (final tree): rc 0. ruff "All checks passed!", "21 files already formatted", mypy "Success: no issues found in 7 source files", tsc clean, guard ok.
- `make sbom`: rc 0.
- Gallery measured by lead (Playwright MCP, 390 px): scrollWidth 390 = innerWidth 390; 67 counties, 0 outside map box; map box 390 x 388 px; console 0 errors. Only elements under 44 px: 62 county map shapes (map geometry; county list rows are the 48 px touch path).
- Seven regions bbox identical to prototype (checker): top bar 1440x93 / 390x191, impact card 308x664 / 390x580, rail 240x807, legend 236x251 / 358x234, county list 204x240 / 326x240, runs header 1152x44 / 358x44, phone chrome 390x64.
- Visual test: `maxDiffPixelRatio` 0.01, no masks. Anti-aliasing drift beyond baselines 0.1 to 0.5 percent, worst runs header at 390 3.5 percent in an ad hoc sub-pixel-offset diff (committed test passes).
- Files: kit 12 incl. tests (1 css, 9 components, 2 tests), map 4 (3 src + 1 test), charts 8 (7 src + 1 test), layout 3, gallery 3, e2e 5. Largest file `Gallery.tsx` 280 lines, `shells.test.tsx` 296.
- Diff vs main (before merge of S01): 53 files, +3,226 / -13. 22 commits on branch.
- Agents: build workflow 39 agents, 3,393,796 ms, 2,222,730 subagent tokens, 531 tool uses. Map fix workflow 4 agents, 716,295 ms, 266,254 tokens, 92 tool uses.
- Repo: no datasets committed (`git ls-files` grep parquet/gdb/shp/zip/csv: 0). Em dash count in `app/` and README: 0. `#000`/`#fff` outside tokens.css: 0.

## CHECKS

Master plan section 5:

- [x] `make test` pass (rc 0, tails above).
- [x] `make lint` pass (rc 0).
- [x] Screens touched (gallery): 1440 and 390, light and dark, console clean, no horizontal scroll at 390 (lead MCP + e2e). Four shots in `docs/reports/session-09-shots/`.
- [x] No fixture number without illustrative label (gallery test `all illustrative numbers carry the illustrative label`); no unverified figure in docs.
- [x] No dataset committed.
- [x] CI green on pushed commit 93aab76: ci success https://github.com/GoshtasbSh/bill2parcel/actions/runs/37168862335 (secrets + test jobs). Earlier push b4cd83b was red, see BUGS.
- [x] SBOM generated (`make sbom` rc 0).
- [~] CodeQL: skipped while repo private (Session 00 decision). Dependabot enabled.
- [x] Graph update: post-commit hook runs `graphify update .` (AST); see NEXT for mirror copy.
- [x] Report written.

Session evaluation script:

1. [x] Unit + e2e pass; gallery opened with Playwright at both widths and themes, compared with prototype screenshots side by side (lead MCP at 1440/390, checker scripts). No visible difference in the seven regions. Dark: legible, no prototype.
2. [x] Keyboard-only pass: `keyboard only: every control is reachable with Tab and operable with Enter or Space` passes at 1440 and 390 (county row Enter, segmented + chart toggle Space, theme toggle Enter, sheet handle Enter, Escape collapses, focus kept).
3. [~] Component file budget: kit 9 of 9 OK, map 3 of 2, charts 7 of 5 (see NOT DONE).

CI: run 37168862335 success on 93aab76 (1m9s). Linux skips visual compare and prototype-relative tests with printed reasons; gallery-only geometry tests run.

## DECISIONS

Assumptions made (user said "do the best for all"):

1. Brand dots coral, amber, accent: final, copied.
2. One `fixture` flag drives "Illustrative demo" pill and the banner; both hidden when false.
3. Dark proposed in gallery from KIT dark tokens; not pixel gated.
4. Baselines captured from prototype crops, committed PNG; `maxDiffPixelRatio` 0.01.
5. Fonts bundled via `@fontsource`, not Google Fonts. Same families and weights; disclosure line added.
6. Kit merged into 9 component files. Over budget in charts and map, see NOT DONE.
7. Fifth chart file is `ChartFrame.tsx` (toggle + interval text).
8. Only `react-router` and two `@fontsource` packages added.
9. Visual compare tests macOS-only; CI Linux skips with reason (font render differs).
10. County map shapes exempt from 44 px rule (geometry); county list rows 48 px are the touch path.
11. Gallery hatch kept as KIT pattern (prototype hatch duplicate-id bug not copied).

Questions for user:

1. Accept charts +2 and map +1 file over the session budget (total app TS/TSX 37 of 60), or merge `chartUtil.ts` into `ChartFrame.tsx`, `charts.css` into `tokens.css`, `ScaleBar.tsx` into `FloridaMap.tsx`? Merging pushes `FloridaMap.tsx` and `ChartFrame.tsx` near 300 lines.
2. Want a Linux baseline set (generated in CI container) so visual tests also gate CI? Costs a second baseline folder.

## NEXT

Session 10 (API client, hooks, number formatting, mock API, screens A). Wave 4 session 08 (API) must be READY first per master plan. Entry: `~/code/bill2parcel`, main after this merge, `make setup && make test` green. Read `docs/plans/11-SESSION-10-screens-a.md`, this report, master plan sections 1, 3, 4, 5, 7. Build screens only from `app/src/kit`, `map`, `charts`, `layout`. Gallery route `/gallery` is the visual reference; `B2P_PROTOTYPE_URL=http://localhost:4400/3-projects.html pnpm -C app e2e e2e/visual.spec.ts` recaptures baselines from the prototype (serve `docs/design` with `python3 -m http.server 4400`). Graph mirror: copy `graphify-out/graph.json` to `docs/graph/` in main checkout after merge.

READY FOR SESSION 10
