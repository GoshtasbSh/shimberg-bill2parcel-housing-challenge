This is the session report for F1 (design foundation in code and the Figma pixel harness), run in Claude Code cloud on branch claude/F1-design-foundation on 2026-11-02 and 2026-11-03.
Session F1 made it. It follows the RUNBOOK-v2 report sections; every timing here is from the cloud machine, not the bench machine, and is re-measured locally before merge.

# Session F1 report

## DONE

Step 0: Decisions rows v3-d, v3-e and v3-F0 present; depends-on V01 MERGED. Agent runs used: 7 of 8 (WP1 builder + 2 checkers, WP3 builder + checker, WP2 builder + checker). WPs ran in the order WP1, WP3, WP2, because the WP2 checker gates components through the WP3 harness.

WP1 tokens, fonts, lint, icons (builder UX Architect; checkers UI Designer PASS, Accessibility Auditor PASS)
- app/scripts/tokens.mjs (`pnpm tokens`, `--check`): tokens.json, effects.json and type.json to app/src/kit/tokens.gen.css, only custom properties, in the three existing selector groups. Never emits --mark-core.
- app/src/kit/tokens.css hand-written: @import of tokens.gen.css first; block 1 aliases (old names to new); block 2 light-only `--mark-core: #18272D`; block 3 empty ARCH-21 override groups for V30; block 4 every base, primitive and legend rule from main with the same selector names; `.t-*` type classes for all 19 text styles. Theme mechanism unchanged.
- Focus ring = ARCH-21 FA4 two-tone (2 px --mark-core inner, 2 px #FFFFFF outer) at the offset the Spec frame draws (3 px; see TEAM NOTE 2).
- Fonts: @fontsource-variable/inter 5.3.0, opsz.css (opsz + wght files), font-optical-sizing:auto, font-display swap; @fontsource/albert-sans removed; JetBrains Mono 5.3.0 kept. app/e2e/figma/fonts.ts is the only Figma-family map (cssFamily, platformName per weight measured with CDP, opsz axis 14 to 32 read from the woff2).
- app/scripts/icons.mjs (`pnpm icons`): 44 icons to app/src/kit/icons/*.tsx with SVGO 4.1.0, path-changing plugins off, paints replaced through icons/INDEX.json (all 44 one-colour, 0 UNBOUND).
- app/scripts/lint-hex.mjs (`pnpm lint:hex`, in `make lint`): no raw hex in app/src outside tokens.css and tokens.gen.css, covering .ts/.tsx/.js/.mjs/.css/.svg, inline SVG and JSX fill/stroke.
- app/scripts/contrast-pairs.mjs to app/src/kit/contrast-pairs.json (109 pairs) plus app/src/kit/contrast-allowlist.json (known failing pairs marked TEAM NOTE v3-e pending; a new unlisted failing pair or a stale entry fails the test).
- app/e2e/figma/masks.json: F0 seed (6 entries, unchanged) plus SPEC-RING-light and SPEC-RING-dark (kind colour, reason "ARCH-21 FA4: accent ring fails 1.4.11 (11-ARCHITECTURE:68, --accent on ramp-5 1.35:1 light / 1.02:1 dark)", approved_by PENDING).
- Tests: app/src/kit/{tokens,fonts,icons,lint-hex,contrast}.test.ts.

WP3 pixel harness, fixture builder, API wiring (builder Frontend Developer; checker Evidence Collector FAIL on one bug, see BUGS)
- Route registries: app/src/routes/public.tsx, workbench.tsx, types.ts, public/{static,results,compare}.tsx (empty arrays), composed by App.tsx.
- `pnpm fixtures:design` (app/scripts/fixtures-design.mjs): 38 frames, 1024 data fields, 1403 copy nodes, 25 files into app/src/fixtures/design-v2/ and design-v2/workbench/. figure.v1.json does not exist yet (V09 runs after F1), so it prints "figure.v1.json absent (V09 not merged); later-fields split skipped" and writes an empty later-fields.json; the split is tested on a synthetic schema. app/src/fixtures/later-owners.json is `{}` (no source names an owner). app/src/fixtures/laterField.ts is the only reader of later-fields.json. app/src/fixtures/synthetic/sample.json committed (no Figma text, labelled synthetic).
- Fixture privacy: .gitignore, .githooks/pre-commit (staged and --tracked) and tests/guard-names.sh cover app/src/fixtures/design-v2/ and app/e2e/figma/report/.
- Vite mode figma: design fixture only through import.meta.glob; `?figma-state` hook and `[data-figma-gate] .fixture-banner{display:none}` only in the figma build (prod dist grep: figma-state 0, data-figma-gate 0).
- Harness app/e2e/figma/ (run.ts, gate.spec.ts, a11y.spec.ts, axe.spec.ts, fonts.spec.ts, banner.spec.ts, no-api.spec.ts, components.spec.ts, lib/{scope,checks,pack,render,report}.ts) with its own config app/playwright.figma.config.ts that never starts the API: pixelmatch, regions, geometry with coverage, type (incl. CDP platform font), colour, masks schema, HTML report, built-frame filter per RUNBOOK-v3 §1 step 2, §5.0 a11y checks (1.4.10 at 320, 1.4.12, 1.4.4 at 640, 320 px keyboard loss-of-function walk, 2.4.11). `pnpm e2e:figma`, `make figma-diff`, `pnpm e2e:axe`.
- Spec Focus states frame: TEAM NOTE TN-2 option (b), `/gallery?figma-state=focus-all` draws the ring on all 5 specimens (figma mode only).
- API wiring: vite server.proxy and preview.proxy for /api to 127.0.0.1:8000 (changeOrigin false); app/src/api/base.ts `API_BASE = import.meta.env.VITE_API_BASE ?? "/api"`; app/playwright.config.ts webServer is an array (API with the exact `env -u ...` command, then the unchanged preview); the API e2e project runs only with E2E_API=1 (health through the preview proxy passes, so HostGuard accepts the forwarded Host). A figma-mode test proves zero /api requests.
- dist fixture-grep (app/scripts/fixture-grep.mjs, app/src/fixtures/dist.test.ts).

WP2 components and gallery (builder Frontend Developer; checker UI Finish-Gate Reviewer FAIL on three bugs, see BUGS)
- Page-04 components, tokens only, each with figmaKey rendered as data-figma-key: Button (kind primary/secondary/ghost, size m/l; Controls.tsx), Tier chip, Source marker, Seal, Brand (Marks.tsx), Stamp (Stamp.tsx, visual only, "logic: V30"), Futures strip (FuturesStrip.tsx), Range bar (DataTable.tsx, now SVG), Clause quote and Trace chain (Evidence.tsx); styles in app/src/kit/components.css; icons as generated.
- Frame-level pieces: Card and Dialog (Card.tsx), Sheet (now --elevation-3-sheet) built and shown in the gallery under "No page-04 PNG; gated in first frame gate"; Segmented and TopBar only got a11y fixes (see NOT DONE).
- Gallery: app/src/gallery/{Page04.tsx,page04.ts} specimens in both themes; app/e2e/figma/components.json filled (130 component-theme cases); Session 09 gallery values that matched Figma frame text replaced with synthetic values (dist grep now green); /gallery lazy-loaded; gallery fixed for 1.4.10 at 320 and 1.4.12.
- app/perf-budget.json ("interim, pre-V28; V28 WP2 adopts or replaces it as the ARCH-18 committed budget"), app/scripts/{perf-bytes,perf-measure}.mjs, app/src/perf-budget.test.ts (fails over the JS cap or over the recorded CSS and Inter bytes); vite font-preload plugin preloads only inter-latin-opsz.

Lead change: the WP2 builder had switched Inter to the wght-only file. The session prompt requires the opsz+wght files with font-optical-sizing:auto when type.json has Display sizes of 28 px or more (it has Display/XL 56 px), so I reverted to opsz.css (tokens.css, fonts.ts, fonts.test.ts, vite.config.ts, perf-budget.test.ts) and re-measured perf-budget.json. The width data behind the builder's change is TEAM NOTE 1.

Other files changed: Makefile (lint-hex, figma-diff), app/package.json and lockfile, app/tsconfig.json, app/src/main.tsx, app/src/figma/{state.ts,install.ts,SpecFocusStates.tsx}, app/src/vite-env.d.ts, app/src/charts/Funnel.tsx (one line, --accent-on), docs/reports/v2/STATUS.md (rows).

Existing test assertions changed (same check, new value or name; none removed or skipped): kit.test.tsx accent, surface, mono and focus-ring token names and values; kit.test.tsx primary button 48 px / radius 12 to 44 px / radius 8 (Figma Button L PNG); kit-data.test.tsx range-bar reads SVG x/width; kit-data.test.tsx "long labels truncate with ellipsis" to "wrap instead of clipping" (WCAG 1.4.12; needs your OK, TEAM NOTE 8); charts.test.tsx --accent-text to --accent-on; gallery.test.tsx button count excludes the spec sheet; App.test.tsx uses findByRole for the lazy gallery.

## NOT DONE

- Confirmed bugs B1 to B4 below are not fixed: a review round needs a builder plus a checker (2 runs) and only 1 of the 8 runs was left. CARRYOVER: F1 bugs B1-B4 -> F1 resume run.
- Component pixel gates and the Spec Focus states frame are red on the cloud machine (see CHECKS); the macOS merge check decides. CARRYOVER: component and spec-frame gate -> F1 resume run (macOS).
- Segmented (Map/Table) and TopBar are not restyled to the frames, and Segmented, TopBar and Sheet take no figmaKey prop yet; the gallery labels the Segmented "Map/List" where the frames say "Table". CARRYOVER -> F2/F3 first frame gates (or F1 resume).
- Colour check of opacity and gradient stops against effects.json: the pack has no per-node opacity (ask F0). Exact Figma opsz equality: strings/ record no opsz, so only "font-optical-sizing auto and no opsz in font-variation-settings" is checked. "Once green stays in scope" tracking and the W6 F6-pending mask exist only as a flag.
- later-fields split against the real figure.v1.json: waits for V09; F2 and F5 re-run `pnpm fixtures:design` after V09.
- New contrast pairs introduced by the WP2 components (tier swatch edge, stamp border, range bar, futures dots, .st-bad) are not yet appended to contrast-pairs.json (all measured passing by the Accessibility Auditor).
- app/e2e/visual.spec.ts (Session 09 prototype baselines) is macOS-only and was skipped here; its baselines will change with the new tokens and synthetic gallery values. Re-baseline on macOS.
- Report a correction (v3-k) not in scope.

## BUGS

Found by checkers, not fixed (run cap):
- B1 Stamp border is 1 px, Figma draws 1.5 px (truth pixels just inside the edge are an exact 50% blend on all 12 stamp PNGs) -> app/src/kit/components.css:6 -> fix: 1.5 px via inset box-shadow or SVG rect (dashed kinds need an SVG dash) -> test: components.spec.ts stamp cases.
- B2 Seal border is 1 px, Figma draws 1.5 px -> app/src/kit/components.css:23 -> same fix -> components.spec.ts seal-run-check.
- B3 Trace-step corner radius is 6 px, Figma draws 8 px -> app/src/kit/components.css:64 -> 8px -> components.spec.ts trace-chain.
- B4 The e2e re-seed does nothing: `rm -rf ../workspace/sample/projects && make api-sample` leaves workspace/sample/state/seeded.json, so seed_sample returns early (api/b2p_api/app.py:263) and every e2e run starts with no sample project -> app/playwright.config.ts:38 -> fix: also remove state/seeded.json (app-side; api/ unchanged) -> test: API e2e asserts /api/projects lists the sample project.
Spec deviations found by the WP3 checker (medium-low, same carryover):
- B5 Geometry is checked only on coverage-required nodes; §5.0 check 3 says every data-figma-key element -> app/e2e/figma/gate.spec.ts:129.
- B6 dist fixture-grep counts only digits toward the 4-character minimum, so 22 values such as "1.25", "0.50", "100%" and exact county names are never grepped -> app/scripts/fixture-grep.mjs:20 (deliberate, documented by the builder; the spec skips only values under 4 characters and bare single digits). Needs your ruling: county names ship in the map data.
Fixed in session:
- Session 09 gallery values matched Figma frame text, so the dist grep was red -> gallery fixtures predated the design pack -> synthetic values -> app/src/fixtures/dist.test.ts.
- Gallery failed 1.4.10 at 320 (scrollWidth 343) and 1.4.12 (clipped labels) -> fixed widths and ellipsis -> wrap and flexible layout -> app/e2e/figma/a11y.spec.ts.
- First-route JS 110,437 B gz, over the 90 KB cap -> /gallery loaded eagerly -> React.lazy -> app/src/perf-budget.test.ts.
- --accent-text name clash (Figma accent/text vs old on-accent) -> renamed old meaning to --accent-on -> charts.test.tsx.

## BENCH

No engine change; `make bench` does not apply, and no bench baseline is written in the cloud (CLOUD.md). app/perf-budget.json is F1's new baseline (the placeholder app is not the "before"). Timings are cloud machine, not the bench machine; parent sha 843c807 (origin/main). Verdict: kept; both caps met on this machine.

## NUMBERS

All measured on the cloud machine; bytes are machine-independent.
- First-route JS 81,204 B gz (gzip -9; cap 90 KB = 92,160 B; the ARCH-18 validator is not in the app yet). Before the lazy gallery: 110,437 B.
- CSS 19,896 B gz (43.97 kB raw before WP2).
- Fonts shipped (woff2): Inter opsz+wght 340,256 B over all subsets; a Latin page loads inter-latin-opsz 72.92 kB (one file, weights 400 to 700); JetBrains Mono 77,060 B (Latin 400 21.16 kB + 500 21.83 kB). The wght-only Inter file would be 218,512 B.
- LCP /gallery, median of 5, CPU 4x + Fast 4G (165 ms, 9 Mbps x0.9 down, 1.5 Mbps x0.9 up; preset values marked estimate in the file, verify before V28): 1440x900 1332 ms (1264 to 1372), 390x844 1268 ms (1236 to 1308). Cap 2 s (D-4.12).
- Contrast (ARCH-21 token pairs, recomputed independently, 109 pairs): failing control-border --line-control on --status-bad-bg light 2.85, dark 2.92 (frame w2b). Near: --line-control on --bg-canvas light 3.11 (dark 3.57). Text lowest: --text-tertiary on --bg-canvas light 4.98 (dark 6.21); --accent-on on --accent-default 5.60; --text-secondary on --stamp-bg 5.80. Graphic lowest: --text-tertiary on --bg-surface-2 light 4.81; --line-control on --bg-surface light 3.34, dark 3.30. Focus ring better layer lowest light 5.60, dark 7.13 (on --accent-default); against all 52 colour tokens the lowest is 4.38. Frame-level text pairs for F2-F7: --text-tertiary on --accent-soft dark 4.52, light 4.63 (d4, d5, w2, w2b, w3, w8); --text-tertiary on --bg-inset light 4.54 (w1). Tier fill adjacency, recorded only (F7 WP2 / V29 / V31): light 2.47 / 2.66 / 1.76, dark 2.32 / 2.47 / 1.51.
- Fixtures (design pack, not real): 38 frames, 1024 data fields (number 763, clause_text 95, run_id 48, range 36, cannot_say 31, county 23, date 20, run_hash 7, fips 1), 1403 copy nodes, 0 later fields.
- Tests: vitest 22 files / 242 tests; pytest 2709 passed, 6 skipped with the proxy variables unset (2706 passed, 3 failed with them set, TEAM NOTE 9); Playwright e2e 22 passed, 34 skipped.

## CHECKS

- Design pack restored from private-docs by the setup script; `git rev-parse origin/private-docs` = 116357dd3c8e69809be2bb7af515e926d6e8e9ce; docs/design/figma-v2/INDEX.md present.
- Agents: all named agents (UX Architect, UI Designer, Accessibility Auditor, Frontend Developer, UI Finish-Gate Reviewer, Evidence Collector) loaded as installed types; no general-purpose substitute.
- find-skills: `npx skills find` reached the network and returned nothing better than the restored skills; nothing installed.
- WP1 gate: UI Designer PASS (52/52 Figma variables in both modes, exact, also resolved in Chromium in 7 theme cases; 19/19 text styles; effects; tokens.gen.css regenerates byte-equal; all 84 main selectors kept; icons byte-equal paths; planted hex fails lint). Accessibility Auditor PASS (109 ratios recomputed, coverage scan of 4928 text fills finds no hidden failing text pair; planted new failing pair and stale allowlist entry fail; FA4 ring renders 2 px #18272D + 2 px #FFFFFF at 3 px offset in light and dark; --mark-core only in light :root).
- WP3 gate: Evidence Collector FAIL on B4 only. Every planted input went red and returned green: 2 px shift (geometry 14 -> 16 misses), untagged node (coverage 16/17), weight 700 vs 500 (type), hex in icon .svg and icon .tsx (lint), planted data value in dist (red) while D8 title + "This is not an official legislative staff analysis." stays green, PENDING / empty reason / missing approved_date masks (red), banner (a) (b) (c) and prod CSS without data-figma-gate, B2P_SESSION missing, FIGMA_ALL with unmerged builder F2, design pack missing, built frame without PNG, branch id claude/F2-x to F2, privacy guard refuses force-added design-v2/ and report/ paths, laterField only reader, copy-in-data fails generation, API_BASE outside api/ fails, figma-mode fetch fails no-api, API health through the proxy passes.
- WP2 gate: UI Finish-Gate Reviewer FAIL on B1 to B3. Focus-ring geometry and offset PASS against the Spec frame (ring x=32-33, gap 34-36, control from 37, both themes). masks.json diff against the pack: 6 seed entries unchanged, 2 added (SPEC-RING-light, SPEC-RING-dark, approved_by PENDING, approved_date null). Frame-level pieces listed as deferred. No node ids in app/src.
- Component pixel gate (cloud Linux, reported, not final): 74 of 130 component-theme cases pass. Pass: range-bar 0.10/0.09 %, futures-strip 0.14/0.12 %, 68 of 82 icon cases, button primary-M dark, ghost-L dark. Fail (light/dark %): brand 8.55/7.30, button sheet 0.83, ghost-L 0.98/pass, ghost-M 1.71/0.55, primary-L 2.33/2.09, primary-M 3.13/pass, secondary-L 4.68/3.27, secondary-M 6.13/2.47, clause-quote 7.08/6.24, seal 7.00/6.97, source-marker 8.95/5.25, stamp sheet 4.22, stamp estimate 8.65/8.33, illustrative 10.81/10.08, not-backtested 10.18/6.23, not-passed 8.45/9.17, passed 9.08/4.69, proxy 12.88/7.82, tier sheet 1.43, tier-1 2.28/2.06, tier-2 3.15/2.61, tier-3 4.13/3.62, tier-excluded 4.11/3.11, trace-chain 4.58 (no dark PNG); icons arrow-right L 0.52, chart D 2.22, check-circle D 0.51, check D 0.69, circle-slash 0.69/1.53, clock D 0.51, database L 0.69, grid D 0.93, info D 1.53, layers D 1.02, sparkles D 0.51, undo L 0.52, x D 1.39. The checker classed all but B1 to B3 as text raster or anti-aliasing (positions within 1 px, colours equal) plus a text width gap (TEAM NOTE 1).
- `B2P_SESSION=F1 FIGMA_REQUIRED=1 make figma-diff` (id F1; 36 frames `not built yet (builder ...)`, w8b `not chosen (v3-c: W8)`):

| frame | theme | diff % | worst region % | geometry misses | coverage matched/required | type | colour | mask errors | result |
|---|---|---|---|---|---|---|---|---|---|
| spec-focus-states | light | 3.30 | 18.09 (heading region) | 14 | 17/17 | 0 | 0 | SPEC-RING PENDING, approved_date missing | RED |
| spec-focus-states | dark | 3.25 | 17.75 (heading region) | 14 | 17/17 | 0 | 0 | SPEC-RING PENDING, approved_date missing | RED |

Whole run: 90 passed, 58 failed (56 component cases, 2 spec rows), 12 skipped; exit 2. Fonts, banner, no-api and a11y specs pass. Geometry misses are text box widths (Figma about 1.6% wider, TEAM NOTE 1).

- axe (`pnpm e2e:axe`, spec frame, both themes, wcag2a/2aa/21a/21aa/22aa): 0 violation rules, 17 passes, 0 incomplete.
- a11y on /gallery: 1.4.10 at 320, 1.4.12, 1.4.4 at 640, 320 px loss-of-function walk, 2.4.11: all green.
- `make test` as is in the cloud container: pytest 3 failed (TEAM NOTE 9, proxy), 2706 passed, 6 skipped; make stops there.
- `env -u HTTPS_PROXY -u https_proxy -u HTTP_PROXY -u http_proxy make test`: exit 0. Tails: guard-tests ok; pytest "2709 passed, 6 skipped, 3 warnings in 335.75s"; vitest "Test Files 22 passed (22), Tests 242 passed (242)"; Playwright e2e "22 passed, 34 skipped" (the skips are the macOS-only visual.spec and viewport-specific map checks, skipped on main too).
- `make lint`: exit 0 (ruff, ruff format, mypy, import lint, types.ts unchanged, typecheck, lint-hex ok).
- `make sbom`: exit 0, both files CycloneDX. New packages for TL-5: pixelmatch 8.0.0 ISC, pngjs 7.0.0 MIT, @fontsource-variable/inter 5.3.0 OFL-1.1, @axe-core/playwright 4.14.0 MPL-2.0, svgo 4.1.0 MIT, fontkit 2.0.4 MIT, @types/pngjs 6.0.5 MIT.
- `graphify update .`: done (AST only).
- No em dashes in any changed or new file; every new file starts with its F1 header.

## FOR THE TEAM LEAD

1. TEAM NOTE (font, v3-e): Figma's Inter is the 3.x variable font (type.json variationSettings carry wght and slnt) and Figma draws it at opsz 14 at every size. The packaged Inter 4 (opsz+wght, optical sizing auto, as the session prompt requires) is narrower at display sizes ("Alachua County" at 40 px: Figma 300, opsz 14 300.22, auto 282.22; Brand at 18 px: 91 / 91.02 / 89.63), and Figma text boxes are about 1.6% wider overall (spec title 722 vs 710.5). This drives most text geometry misses and will likely persist on macOS. Choose: keep opsz + auto (rule as written; display text geometry stays red), or approve the wght-only file (matches Figma widths at opsz 14, 121 kB fewer font bytes), or another Inter build. I kept the rule as written.
2. TEAM NOTE (focus ring): the Spec frame draws a 3 px gap between control and ring; RUNBOOK-v3:347 and the Spec label say 2 px. Built at 3 px to match the drawing. CSS cannot leave a transparent gap, so it is filled with var(--focus-gap, var(--bg-canvas)). Approve the SPEC-RING-light/dark masks (approved_by PENDING) or ask for a change; the FA4 white halo sits 2 px outside the masked ring box.
3. TEAM NOTE (pixel cap, v3-e): the 0.5% frame cap fails small text-heavy components on Linux from glyph rasterising alone. Decide the cap from your macOS run, as §5.0 says.
4. TEAM NOTE (contrast, v3-e): --line-control on --status-bad-bg fails 3:1 for a control border (light 2.85, dark 2.92, frame w2b); allow-listed as pending, rule wins over Figma, colour not changed.
5. TEAM NOTE (fonts): Inter has no glyph for U+2192 and U+2197, JetBrains Mono none for U+2318 and U+25B8 in any fontsource file; they fall back to a system font (app/src/kit/font-coverage-gaps.json) and will break "one platform font per node" on those nodes. A supplementary subset is a new font source and needs your OK.
6. TEAM NOTE (privacy): the F0 mask keys in app/e2e/figma/masks.json carry Figma layer names that include copy and data-like text (for example "about 410"). That path is committed. Data text node keys also contain the value, so pages must emit data-figma-key for data nodes only in figma mode, or the dist grep fails. Please confirm masks.json may be committed as is.
7. TEAM NOTE (aliases): --proxy -> --stamp-line, --ramp-n -> --data-seq-n (seq-7 unused, top class lighter than before), --shadow -> --elevation-2-floating; elevation colours are the same in both themes (Figma unbound); --scrim dropped (unused; the Figma scrim #000 at 0.5 light / 0.6 dark is unbound); --radius and --radius-sm kept (no Figma token).
8. TEAM NOTE (copy and test): list labels now wrap instead of truncating (1.4.12); the old "truncate with ellipsis" test was changed. Button M is 36 px in Figma; on phones (480 px or less) it is 44 px (house touch rule). The page-04 specimen text sits in app/src/gallery/page04.ts in a figma-mode-only branch (tree-shaken; dist grep proves it); F0 could add page-04 strings to the pack instead.
9. TEAM NOTE (environment): three API tests fail in this cloud container only, because its HTTPS_PROXY variable captures the local stub requests (test_compile.py: real provider chosen; model key never in logs; test_parcels.py: slow model). They pass with the proxy variables unset; F1 changes nothing in api/ or engine/.
10. TEAM NOTE (fixtures): the design fixture has no 64-hex run_hash, so the harness uses sha256("bill2parcel design fixture (not a run)"); :id is "design" until F5 names one. Copy/data tagging is heuristic; F2 and F5 should refine it.
11. Decide B6 (whether exact county names and short decimals like "1.25" must be grepped in dist).
12. Commit and push of claude/F1-design-foundation wait for your OK; nothing is committed.

## NEXT

An F1 resume run on this branch fixes B1 to B6 and is then merge-checked on macOS (`rm -rf docs/design` restore, `make test lint`, `FIGMA_REQUIRED=1 make figma-diff` with B2P_SESSION=F1, and `pnpm -C app exec node scripts/perf-measure.mjs` to re-measure LCP locally). After F1 merges: V09, then F2 and F5 (they re-run `pnpm fixtures:design` once figure.v1.json exists).

SKILLS USED: caveman, find-skills, graphify (CLI), test-driven-development, verification-before-completion, systematic-debugging, ui-tokens, vitest-skill, figma-to-react (extraction only), figma-design-to-code (pack in place of the Figma MCP), frontend-ui-engineering, ui-visual-validator, playwright-skill, ui-a11y, react-best-practices, frontend-api-integration-patterns
BLOCKED: gate red component pixel gates and spec-focus-states (cloud Linux), confirmed bugs B1-B6 left after the run cap
