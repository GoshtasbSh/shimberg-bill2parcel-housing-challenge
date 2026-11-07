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
- B1 Stamp border is 1 px, Figma draws 1.5 px per the WP2 checker (the resume run measured 1.25 px, see RESUME RUN) -> app/src/kit/components.css:6 -> fix: 1.5 px via inset box-shadow or SVG rect (dashed kinds need an SVG dash) -> test: components.spec.ts stamp cases.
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

# RESUME RUN (2026-11-03)

Team lead decisions given in the session on 2026-11-02 (recorded here; the Decisions table is the team lead's to write). Agent runs: 2 (builder Frontend Developer, checker Evidence Collector), as the team lead instructed; with the first run's 7 this session has used 9 runs, one over the v2 cap of 8. Design pack restored fresh from private-docs 6c2f75a (INDEX.md sha256 916d3757da1aec33..., same pack as before).

## DONE
- Decision 1 (Inter): the wght-only file (@fontsource-variable/inter/wght.css) with Figma opsz fixed at 14. This decision overrides the RUNBOOK-v3 opsz rule ("opsz+wght files, font-optical-sizing:auto") for F1 to F7. Changed app/src/kit/tokens.css (import, override comment, font-optical-sizing removed), app/e2e/figma/fonts.ts (packaged opsz null, figmaOpsz 14), app/src/kit/fonts.test.ts, app/vite.config.ts (preload inter-latin-wght), app/src/perf-budget.test.ts, app/perf-budget.json (re-measured). Harness type check 4 now checks that computed font-variation-settings sets no opsz and that any Figma opsz recorded is 14 (app/e2e/figma/lib/checks.ts opszMisses).
- Decision 2 (focus ring): the 3 px gap stays as drawn. masks.json SPEC-RING-light and SPEC-RING-dark now carry approved_by "team lead", approved_date 2026-11-02; nothing else in masks.json changed. The spec frame has 0 mask errors.
- Decision 3 (B6): app/scripts/fixture-grep.mjs greps every data value of 4 or more characters, decimals and percentages included. Exact county names are exempt only when they appear in the shipped map data file app/src/map/flMapData.ts, read at run time (67 names; no list in the script). Approved second exemption (team lead answer in this run): stripLayoutValues drops the values of sizing declarations only (width, height, min and max sizes, flex-basis, line-height, text-size-adjust) before the grep, because layout CSS contains "100%" and "1.25". Tests: a planted "1.25" and a planted multiplier:1.25 go red; Alachua is exempt; a county-like name not in the map file goes red. Known gap: a sizing value at the end of an object literal is stripped too.
- Decision 4 (wrap instead of ellipsis): approved; no code change.
- Decision 5 (glyphs): no new font source. app/src/kit/glyphIcons.ts maps U+2192 to arrow-right, U+2197 to external, U+2318 to command and U+25B8 to chevron-right (existing generated icons); app/src/kit/GlyphText.tsx renders them as aria-hidden icons. font-coverage-gaps.json now lists no gaps; the font audit fails on any uncovered code point without a mapped icon. The harness string check normalises only these 4 code points. No shipped string uses them yet (they occur in F2+ frames), so GlyphText is infrastructure for F2 to F5.
- Decision 7 (scoped-bill): app/src/figma/state.ts accepts figma_state "scoped-bill" in figma mode only (prod dist count 0); app/e2e/figma/lib/scope.ts resolves a scoped-bill frame to its own slug, keys and strings, distinct from M2 on the same route, and prints `not built yet (builder <id>)` until its builder merges. Tested on synthetic D11 and M17 rows; the pack has no D11 or M17 yet.
- B1 Stamp border: the truth is 1.25 px, not 1.5 px (the pixel just inside the edge is a 25% blend on every stamp PNG, confirmed by the checker: not-passed 214 between 142 and 237). Drawn as an SVG rect with stroke 1.25 and rx 3.375; dashed kinds use dasharray 3 2. Inner edge pixel built 213, truth 213.
- B2 Seal border: 1.5 px confirmed (50% blend); SVG rect stroke 1.5, rx 7.25. Built 127, truth 128.
- B3 Trace step radius 8 px.
- B4 Re-seed: app/playwright.config.ts removes ../workspace/sample before make api-sample; new app/e2e/api/sample.spec.ts asserts the sample project is listed through the proxy.
- B5 Geometry is checked within plus or minus 1 px on every element with data-figma-key; coverage stays required-only.
- LOW fixes: a mask exempting both x and y skips both; a mask key missing from keys/ fails.
- Comments in fixture-grep.mjs and dist.test.ts updated to say the layout exemption is approved.
- Files: app/src/kit/{tokens.css,components.css,Stamp.tsx,Marks.tsx,fonts.test.ts,figma-components.test.tsx,font-coverage-gaps.json}, new app/src/kit/{glyphIcons.ts,GlyphText.tsx,GlyphText.test.tsx}, app/src/figma/{state.ts,SpecFocusStates.tsx}, new app/src/figma/state.test.ts, app/src/fixtures/dist.test.ts, app/src/perf-budget.test.ts, app/perf-budget.json, app/vite.config.ts, app/playwright.config.ts, app/scripts/{fixture-grep.mjs,fixture-grep.d.mts}, app/e2e/figma/{fonts.ts,gate.spec.ts,masks.json}, app/e2e/figma/lib/{checks.ts,checks.test.ts,pack.ts,scope.ts,scope.test.ts}, new app/e2e/api/sample.spec.ts, docs/reports/v2/{session-F1.md,STATUS.md}.

## NOT DONE
- Decision 6 (context/ left over from F0b): there is no context/ folder in the repo or on private-docs, no F0b report and no v3-F0b Decisions row (private-docs at 6c2f75a). Nothing to read or own yet. CARRYOVER: context/ -> F1 (once F0b pushes its report).
- Dashed stamps (proxy, illustrative, not-backtested): Figma fits a whole number of dashes per side (period about 4.93 px) and paints the fill under the dash gaps; the build uses a fixed 3 2 dash and its fill is inset 0.625 px, so gap pixels are half transparent (checker: proxy-light x=8 y=0 Figma alpha 255, built 128) and the dash phase differs. These are the three highest component diffs. Confirmed pixel defect, not fixed (no review round left).
- Text width gap: the wght-only Inter is still about 0.8% narrower than Figma's Inter 3.x (label 203.4 vs 205 px), so 16 text-width geometry misses remain on the spec frame and most small text components stay above 0.5% on Linux.
- Dark seal sits about 0.3 px off horizontally (LOW).
- scripts/fixtures-design.mjs keeps its own list of 67 counties for tagging data (not for the grep exemption); a later session may read it from flMapData.ts too (LOW).

## BUGS
- B1 to B5 and B6 (decision 3) fixed with failing tests first: "B1", "B2", "B3" (figma-components.test.tsx), sample.spec.ts (B4), "a planted 2 px shift on a keyed node that is not coverage-required" (checks.test.ts, B5), "D3" and "fixture grep haystack" (dist.test.ts). The checker re-broke each fix and saw it go red: trace radius 6 px, a planted "1.25" and multiplier:1.25 in App.tsx, geometry back to required-only, a mask key not in keys/, the old re-seed command.
- Found: the first-run report's stamp "1.5 px" was wrong; the truth is 1.25 px.

## BENCH
No engine change; cloud machine, not the bench machine. Perf before (first run, opsz) -> after (wght-only): Inter woff2 shipped 340,256 -> 218,512 B; preloaded Latin Inter file 72.92 kB -> 48,256 B; first-route JS 81,204 -> 81,207 B gz; CSS 19,896 -> 20,049 B gz; LCP /gallery median 1332 -> 1388 ms (1440x900) and 1268 -> 1420 ms (390x844). Both caps met (90 KB JS, 2 s). The LCP rise is within cloud noise but must be re-measured on the bench machine before merge; a confirmed regression is reverted.

## CHECKS
- Checker Evidence Collector: PASS on every fix and decision (table in its run: tests 268/268, dist.test 11/11, D2 masks diff 4 lines, D5 no new font, D7 prod dist 0 "scoped-bill"), with one confirmed pixel defect (dashed stamps, NOT DONE above). All plants restored byte-identical.
- `env -u HTTPS_PROXY -u https_proxy -u HTTP_PROXY -u http_proxy make test`: exit 0. pytest "2709 passed, 6 skipped, 3 warnings in 327.32s"; vitest "Test Files 24 passed (24), Tests 268 passed (268)"; Playwright "22 passed". (`E2E_API=1 pnpm -C app e2e --project api`: 2 passed, health and sample.)
- `make lint`: exit 0 ("lint-hex: ok").
- `B2P_SESSION=F1 FIGMA_REQUIRED=1 make figma-diff`: exit 2; 90 passed, 58 failed (56 component cases, 2 spec rows), 12 skipped. Component cases 74 of 130 pass (unchanged).

| frame | theme | diff % | worst region % | geometry misses | coverage matched/required | type | colour | mask errors | result |
|---|---|---|---|---|---|---|---|---|---|
| spec-focus-states | light | 2.75 (was 3.30) | 12.32 (was 18.09) | 16 (was 14) | 17/17 | 0 | 0 | 0 (was PENDING) | RED |
| spec-focus-states | dark | 2.67 (was 3.25) | 11.99 (was 17.75) | 16 (was 14) | 17/17 | 0 | 0 | 0 (was PENDING) | RED |

The two extra misses are B5 now checking the row containers; all 16 are text widths 1.1 to 1.7 px narrower than Figma.
- Component diffs light/dark % (first run -> now): seal 7.00/6.97 -> 5.73/5.45; trace-chain light 4.58 -> 4.35; stamp not-passed 8.45/9.17 -> 6.30/5.98, passed 9.08/4.69 -> 6.19/4.61, estimate 8.65/8.33 -> 6.18/6.39, not-backtested 10.18/6.23 -> 9.90/6.43, proxy 12.88/7.82 -> 11.49/8.46, illustrative 10.81/10.08 -> 10.78/10.73, stamp sheet 4.22 -> 5.00.
- `graphify update .`: done.

## FOR THE TEAM LEAD
1. The macOS merge check decides the pixel gates: please run `FIGMA_REQUIRED=1 make figma-diff` with B2P_SESSION=F1 locally. On Linux the remaining red is text width (Figma's Inter 3.x is about 0.8% wider than the packaged Inter 4, even at opsz 14) plus glyph rasterising. If macOS stays red on text width, the choices are a geometry tolerance for text width at v3-e, or an Inter 3.x build (a new font source).
2. Dashed stamps need one more fix (whole dashes per side and fill under the gaps); it needs a fix session or a resume run.
3. Decision 6: please push the F0b report and context/ to private-docs (and add the v3-F0b row) so F1 can take them over.
4. Please add Decisions rows for the 2026-11-02 answers (Inter wght-only overriding the opsz rule for F1 to F7, focus ring 3 px and masks, B6 grep rule with the layout exemption, wrap instead of ellipsis, glyph icons, scoped-bill state).
5. ebd89c1 still has author Claude; you said you would fix it at merge.

## NEXT
macOS merge check of claude/F1-design-foundation; then a short fix run for the dashed stamps and, if needed, the text width decision. After F1 merges: V09, then F2 and F5.

SKILLS USED: caveman, find-skills, graphify (CLI), test-driven-development, verification-before-completion, systematic-debugging, ui-tokens, vitest-skill, figma-to-react (extraction only), figma-design-to-code (pack in place of the Figma MCP), frontend-ui-engineering, ui-visual-validator, playwright-skill, ui-a11y, react-best-practices, frontend-api-integration-patterns

## MACOS MERGE CHECK (team lead, 2026-11-02)

Run by the team lead's Claude Code lead session on the bench Mac (16 GB M2, macOS 26.6.2), branch d09ccf2, design pack restored fresh from private-docs 4a1840c.

- Build bug found and fixed: the branch did not build on macOS or Windows. Two path pairs differed only by letter case: app/src/kit/Icons.tsx next to the folder app/src/kit/icons/, and app/src/gallery/Page04.tsx next to page04.ts. On a case-insensitive file system "./icons" resolved to Icons.tsx and "./Page04" to page04.ts, so vite failed with MISSING_EXPORT and 22 vitest cases failed. Fix: the generated icon folder is now app/src/kit/figma-icons/ and page04.ts is page04-text.ts, with every import and the icons.mjs output path updated. New guard tools/case_lint.py (run by make guard, so by make lint and CI) fails on any two tracked paths that match when lowercased, comparing folders and file stems; it flags both pairs on d09ccf2 and passes after the fix.
- Stale generated files: tokens.gen.css and contrast-pairs.json were made from the pack before F0b. Regenerated from 4a1840c: the tokens change only in the Figma file version line; contrast gains 4 pairs from the F0b frames (--text-primary on --accent-soft, M9; --text-tertiary on --bg-surface-2, D11 and M17; both themes), all passing.
- Merge-check step missing from the procedure above: run `pnpm -C app fixtures:design` after the pack restore (the fixtures are gitignored). Without it the spec heading has no data and the frame reads 8.5 to 11.1%.
- Results (macOS): make lint rc 0. make test: pytest 2713 passed, 2 failed (the endless-trailer test, fixed on main in 1f1075a for CPython 3.12.15, and api test_the_model_key_never_appears_in_logs_responses_or_job_files, a tmp-file race under load that passes 5 of 5 alone); vitest (run separately, since make test stops at the pytest failure): 268 of 268 after regeneration, twice, once the contrast-pairs regeneration test got a 60 s timeout (it timed out at the 5 s default in a parallel run because it decodes all 47 frame PNGs); e2e 22 passed, 34 skipped. figma-diff with B2P_SESSION=F1 FIGMA_REQUIRED=1: 88 passed, 60 failed, 12 skipped; spec-focus-states light 2.80% (worst region 12.38%), dark 2.75% (11.88%), 16 geometry misses, coverage 17/17. These match the cloud numbers, so the text-width gap is real on macOS too, not a Linux rendering effect.
- Verdict: F1 stays BLOCKED. Text width against Figma's Inter 3.x and the dashed stamps remain.

BLOCKED: gate red component pixel gates (74 of 130) and spec-focus-states on cloud Linux (text width), dashed-stamp pixel defect

# RESUME RUN 2 (macOS, 2026-11-06)

Local run on the bench Mac (16 GB M2, macOS 26.6.2), worktree worktrees/F1-check, branch v3/F1 rebased onto main 44b6c63 with every F1 commit authored GoshtasbSh <goshtasbshahriari@gmail.com> and no attribution trailers (conflicts in .gitignore and Makefile kept both sides; STATUS.md merged by union). Design pack restored fresh from private-docs 2f7efae (only graph syncs since 4a1840c), then `pnpm -C app fixtures:design` (47 frames, 1226 data fields, 1706 copy nodes, 0 later fields). Agent runs: 4 of 4 (builder Frontend Developer, checker UI Finish-Gate Reviewer, one review round of each). The named agents live in Shimberg_Competition/.claude/agents/, which a worktree session does not load, so each run was a general-purpose agent told to read and follow its role file (engineering-frontend-developer.md, design-ui-finish-gate-reviewer.md). No engine/, api/ or bench/ change.

## DONE
- Item 1, dashed stamps (proxy, illustrative, not-backtested). Figma truth measured on the six dashed page-04 PNGs (the pack has no dash metadata): per side of length L, dash centres 6 px in from each corner, n = round((L-12)/5) periods, period P = (L-12)/n, dash 0.6P (fit residual under 0.06 px on widths 295, 85, 275, 328 and height 30.5); one dash per corner arc; fill reaches the outer edge, so gap pixels are opaque fill. New app/src/kit/stampDash.ts computes one explicit dasharray around the rect (corner length from the browser's getTotalLength, because Chromium's arc is about 2.5% short) and keeps it current with one shared ResizeObserver that reads everything, then writes only the dasharray (no layout change, no feedback loop; SSR and jsdom safe, falls back to the CSS 3 2 dash). Stamp.tsx: dashed kinds draw rect.bg (full box) plus rect.line. components.css: `.stamp.dashed .edge{clip-path:inset(0 round 4px);opacity:.999}`; the opacity layer makes Chromium clip once, so the half bottom row is alpha 128 as in Figma (isolation did not). Solid stamps unchanged (plain rect; every new rule scoped to .stamp.dashed).
- Item 2, contrast pairs: app/scripts/contrast-pairs.mjs gains a CSS_PAIRS block for the WP2 components (tier swatch edge, stamp edge and fills, range bar track, bar and median, futures dots, T line and bracket, .st-bad); pairs carry a css field and frame "page-04"; contrast-pairs.json regenerated (133 pairs). Six new failing pairs allow-listed as "TEAM NOTE v3-e pending" (see NUMBERS); no colour changed (tokens*.css untouched).
- Item 3, app/e2e/visual.spec.ts re-baselined on macOS (12 PNGs). The spec had a render race: it counted regions before the gallery rendered and skipped them (one run skipped 28 of 28); it now waits for g-impact-card, which makes it stricter (a gallery that never renders times out red). Baselines changed: desktop g-topbar, g-impact-card, g-legend, g-county-list, g-runs-header, g-rail; phone g-topbar, g-impact-card, g-legend, g-county-list, g-runs-header, g-phone-chrome. Why: Inter replaced Albert Sans, the F1 tokens, the F1 synthetic gallery values (fixture-grep work, e.g. "Synthetic bill SB-0"), and a new phone breadcrumb row. On phone, "Live Local 4.0" now wraps to two lines in its selector (region 191 to 303 px tall); allowed by Decision "F1 notes 5 and 8" (wrap, nothing clipped), LOW cosmetic note for the TopBar owner (F2/F3).
- Item 4, measured on this Mac (CHECKS).
- Review round (confirmed by the checker): BUG A contrast test rounded before the threshold; BUG B the component gate captured specimens at fractional layout positions. Both fixed (BUGS).
- Files: app/src/kit/{Stamp.tsx,components.css,contrast.test.ts,contrast-allowlist.json,contrast-pairs.json,figma-components.test.tsx}, new app/src/kit/{stampDash.ts,stampDash.test.ts}, app/scripts/contrast-pairs.mjs, app/e2e/figma/components.spec.ts, new app/e2e/figma/stamp-dash.spec.ts, app/e2e/visual.spec.ts, app/e2e/__screenshots__/ (12 PNGs), app/perf-budget.json, docs/reports/v2/{session-F1.md,STATUS.md}.

## NOT DONE
- Component pixel gates and spec-focus-states stay red (CHECKS). Run cap used. CARRYOVER: F1 gate -> F1 re-run or split after the team lead's decision.
- Two confirmed bugs found by the last checker run, not fixed (no run left): R1 corner radius, R2 trace-chain end-step token (BUGS). CARRYOVER -> F1 re-run.
- Unchanged carries: Segmented, TopBar and Sheet restyle and figmaKey -> F2/F3; later-fields split -> V09; context/ -> F2; Report a correction (v3-k).

## BUGS
- BUG A: app/src/kit/contrast.test.ts rounded the ratio to 2 decimals before the threshold, so dark --stamp-line on --stamp-bg (#5E7480 on #1E2A30, 2.99901:1) passed as 3.00 -> cause: Math.round before compare -> fix: ratio() raw, shown() floors for display only, every threshold raw; pair allow-listed at 2.99 -> test "gates the raw ratio, never a rounded one" (red "expected 3 to be less than 3", then green). Checker plant 2.9999977 goes red. Flooring moved 4 listed display ratios by 0.01; no pass or fail changed except the one pair.
- BUG B: app/e2e/figma/components.spec.ts captured specimens at fractional layout positions (dark proxy x 1019.625, every specimen y .03125, light buttons x 476.3125); the transform snap moved the box but not the SVG paint -> fix: pin each specimen at position:fixed 0,0 with its measured border box, inside its [data-theme-scope] -> test: per-case probe (integer x,y, transform none, size and computed paint of node and descendants unchanged), red on 130 of 130 before, green after. Effect: source-marker light 8.95 -> 1.54 %, dark 4.94 -> 0.93 %; secondary buttons 0.7 to 1.4 points lower. It also turns 17 icon cases from pass to fail (2 go fail to pass): the old passes came from the fractional placement. The checker fitted Figma's icon strokes to whole-pixel centres (offset about 0.002 px; menu rows 223/224 = 0.875 coverage each side of a 1.75 px stroke); Chromium quantises that stroke to 192/255 at whole pixels and to 255/192 at the old offset, and no sub-pixel shift from -0.25 to +0.25 px gives 223/224. So the icon reds are a rasterizer anti-aliasing difference, not placement; nudging icons would game the gate.
- Dashed stamp test: app/e2e/figma/stamp-dash.spec.ts "dashed stamp <kind> <theme>: whole dashes per side and fill under the gaps" (6 cases) red on the old code ("top period 5 vs Figma 4.9646"), green after; plants (fixed 3 2 dash, no fill, old inset fill) all red; app/src/kit/stampDash.test.ts (3 tests).
- R1 (open, confirmed by the checker from the raw F0 REST json and pixel corner profiles): every page-04 component corner radius is 2 px under Figma: Stamp 6 (ours 4), Button 10 (8), Tier chip 6 (4), Seal 10 (8), Clause quote 12 (10), Trace step 10 (8). This contradicts the first-run checker's B3 reading (8 px), so it needs one more look before the change.
- R2 (open): trace-chain end step border is --accent-default; Figma node binds accent/text (#005C53 vs #00756A) -> fix `.trace-step.end{border-color:var(--accent-text)}`.
- Found by the lead: app/scripts/perf-measure.mjs writes the machine label "cloud machine" on every run; corrected by hand in perf-budget.json for this run (LOW, fix in the re-run).

## BENCH
No engine change; `make bench` not run (the session changes no engine code). Front-end perf, this Mac, load average 12 to 16 (V03 and V05a running): first-route JS 81,204 -> 81,203 B gz (cap 92,160); CSS 20,049 -> 20,133 B gz (+84, the dashed edge rules); LCP /gallery median of 5, CPU 4x + Fast 4G: 1440x900 1028 -> 1064 ms, 390x844 1028 -> 1088 ms (cap 2 s). No first-route code change, so the LCP rise is load noise; re-measure on a quiet machine. Verdict: kept.

## NUMBERS
All measured on this Mac; fixtures are design-pack values, never real.
- Dashed stamp gate light/dark % (natural size, after the whole-pixel fix): not-backtested 12.18/7.94, proxy 13.13/5.35, illustrative 13.09/11.80 (before this run 11.77/8.60, 13.25/9.72, 12.48/12.32). With each stamp pinned to its Figma box, the dashed edge band differs in 31 to 39 px (solid stamps 25 to 38), so the dash fix is right and the rest follows the text: the natural stamp is 293.5 px wide against 295, which changes n and P along the whole side. Text-masked diff (label masked / label and icon masked), as built: not-backtested 4.91, 4.84 light / 1.56, 1.53 dark; proxy 6.11, 5.58 / 3.42, 1.37; illustrative 5.87, 5.76 / 4.55, 4.43; solid not-passed 0.96, 0.73 / 0.66, 0.44.
- New contrast pairs (light / dark): .st-bad text 5.68 / 6.36; --stamp-line on --stamp-bg 2.31 FAIL / 2.99 FAIL (raw 2.99901); --stamp-line on --bg-surface 2.65 FAIL / 3.56; --status-good-text on --status-good-bg 6.07 / 7.80; --status-warn-text on --status-warn-bg 5.66 / 7.92; --status-warn-text on --bg-surface 6.33 / 9.46; --bg-inset on --bg-surface (range track) 1.17 FAIL / 1.20 FAIL; --data-seq-5 on --bg-inset 3.72 / 7.47; --bg-inverse on --data-seq-5 (median) 3.94 / 1.65 FAIL; --bg-inverse on --bg-inset 14.65 / 12.39; --data-gain-3 on --bg-surface 6.36 / 10.77; --text-secondary on --bg-surface 6.63 / 8.48; --line-control on --bg-surface (tier swatch edge) 3.34 / 3.30. Not added: futures axis --line-strong (LOW).
- Text width on spec-focus-states (both themes): button labels 205 -> 203.4 px (-1.6, -0.78%), 130 -> 130.3 (+0.23%), 114 -> 113.6 (-0.35%); stamp label 187 -> 185.9 (-0.59%).

## CHECKS
- `git rev-parse origin/private-docs` = 2f7efae0433ea44576be094bf8ee8cb915160217; docs/design/figma-v2/INDEX.md present.
- Step 0: v3-d and v3-e Decisions rows present; V01 MERGED.
- Checker run 1 (UI Finish-Gate Reviewer): items 1 and 3 PASS (gap pixels alpha 255 in all 12 cases; periods 4.9646/4.8604/4.9618/4.6245 match the unit table; plants red; visual spec runs 12 regions twice), item 2 FAIL on BUG A, item 4 BUG B confirmed. Checker run 2: A PASS, B PASS (57 of 130 reproduced, all 130 probes green, icon verdict above), lint and vitest PASS; found R1 and R2. All plants restored byte-identical (24 sha checks).
- `FIGMA_REQUIRED=1 B2P_SESSION=F1 make figma-diff`: exit 2; 79 passed, 75 failed (73 component cases, 2 spec rows), 12 skipped (36 frames `not built yet (builder ...)`, w8b `not chosen (v3-c: W8)`). Component cases 57 of 130 pass (72 before BUG B on this Mac, 74 on cloud Linux).

| frame | theme | diff % | worst region % | geometry misses | coverage matched/required | result |
|---|---|---|---|---|---|---|
| spec-focus-states | light | 2.80 | 12.38 (Focus states: 2) | 16 | 17/17 | RED |
| spec-focus-states | dark | 2.75 | 11.88 (Focus states: 2) | 16 | 17/17 | RED |

- Classification of the 73 red component cases (checker run 2): text width (ink drifts 0.5 px or more): buttons secondary L/M both themes, ghost and primary light, clause-quote, seal, stamps, tier-3, button and stamp sheets; text raster (no drift, diff inside glyphs): brand 4.82/4.76, source-marker 0.93/1.54, tier-1, tier-2, tier-excluded, tier sheet, dark ghost and primary; icon anti-aliasing: 29 icons 0.51 to 3.11 % (light arrow-right, chart, circle-slash, copy, download, external, file-text, filter, grid, lock, menu, scale, sliders, stop, table, undo, upload; dark chart, check-circle, circle-slash, clock, grid, info, layers, map, menu, pin, sparkles, x); other: trace-chain light 5.00 (R2 end border plus R1 radius). Corner radius R1 adds to every chip, stamp, button, seal and clause case.
- `make test`: exit 0. pytest "2972 passed, 1 warning in 528.14s"; vitest "Test Files 25 passed (25), Tests 273 passed (273)"; Playwright e2e "34 passed".
- `make lint`: exit 0 ("lint-hex: ok", case_lint, guard).
- `make sbom`: exit 0, both CycloneDX. No new packages this run (first-run list for TL-5 stands: pixelmatch 8.0.0 ISC, pngjs 7.0.0 MIT, @fontsource-variable/inter 5.3.0 OFL-1.1, @axe-core/playwright 4.14.0 MPL-2.0, svgo 4.1.0 MIT, fontkit 2.0.4 MIT, @types/pngjs 6.0.5 MIT).
- `graphify update .`: done (AST only).
- No em dashes in changed or new files; new files carry the Session F1 header; no raw hex added.
- find-skills (`npx skills find "figma pixel"`): no candidate with 1K+ installs; nothing installed.

## FOR THE TEAM LEAD
1. The stop rule (item 5) does not apply as written: text width is not the only red. Remaining reds: text width (above), text raster, icon anti-aliasing (29 icons, Chromium 192/255 vs Figma 223/224 edge rows, not fixable by placement), and two confirmed bugs R1 (radius 2 px under, all components) and R2 (trace end token). I changed no cap, tolerance or font.
2. Decide together: a text-width tolerance or an Inter 3.x build; an anti-aliasing tolerance or icon mask (pixelmatch includeAA or a per-icon cap); then a re-run (2 agent runs) fixes R1 and R2 and re-gates.
3. TEAM NOTE (contrast, v3-e): six new failing pairs allow-listed pending: --stamp-line on --stamp-bg (light 2.31, dark 2.99), --stamp-line on --bg-surface light 2.65, range track --bg-inset on --bg-surface 1.17/1.20, median --bg-inverse on --data-seq-5 dark 1.65. Rule wins over Figma; colours unchanged.
4. TEAM NOTE (Figma data): the proxy-dark stamp instance is 30.625 px tall; the other stamps are 30.5.
5. LOW: phone TopBar wraps "Live Local 4.0" (owner F2/F3); futures strip has an inner translateY(0.125px) in app/src/gallery/Page04.tsx that the probe does not see; allowlist stores display ratios, so drift under 0.01 is not caught; perf-measure.mjs machine label.
6. Commit of this run, push and merge wait for your OK. Nothing is committed.

## NEXT
Team lead decision on text width and icon anti-aliasing, then an F1 re-run: fix R1 and R2 with failing tests first, apply the decision, re-run `FIGMA_REQUIRED=1 B2P_SESSION=F1 make figma-diff` and LCP on a quiet machine. After F1 merges: V09, then F2 and F5.

SKILLS USED: caveman, find-skills, graphify (CLI), test-driven-development, verification-before-completion, systematic-debugging, ui-visual-validator, playwright-skill, vitest-skill, figma-design-to-code (pack in place of the Figma MCP)
BLOCKED: gate red component pixel gates (57 of 130) and spec-focus-states (text width, icon anti-aliasing, corner radius R1, trace-end token R2)

# RESUME RUN 3 (macOS, 2026-11-06, after the laptop restart)

Resumed by a Claude Desktop session on the bench Mac in worktrees/F1-check, branch v3/F1 from WIP 986e796 (paused 04:18). Team lead rulings: STATUS Decisions "F1 icon guard", "F1 text width", "F1 other reds" (2026-11-06). Agent runs: the 2 approved extra runs are both used. Builder run 7 (03:10) finished rulings 1 to 4. Checker run 8 (04:09) was killed by the pause partway through its plant set B, so it gave no verdict. This resume used no agent run; every check below is the lead's own.

## DONE
- app/.dp-tmp.mjs (scratch) deleted.
- Found and removed a checker plant left in the WIP commit: run 8 appended plant B (three rules: `[data-spec="button"] .btn.secondary` border colour, and the focus-all ring swapped back to an outline) to app/src/kit/components.css. It was killed before its restore step ran, so 986e796 carries the plant. The plant script (from the run 8 transcript) restores components.css and src/gallery/page04-text.ts after each plant; plant B used no page04-text change, and git shows no other file touched after the builder's hand-back. The three lines are deleted; components.css is again the builder's run 7 state.
- Design pack restored fresh (RUNBOOK-v3 §2 DURING); `pnpm -C app fixtures:design` 47 frames, 1226 data fields, 1706 copy nodes, 0 later fields.
- Rulings as built by run 7 (lead re-ran the gate, numbers in CHECKS): 1 icon guard on every icon-* case, lost/added ink (alpha >= 160 vs <= 32), ink_ratio 0.97..1.03; 2 text-width records (48, `estimate`, tol 0.25 px, text plus edge strips masked; brand, source marker and seal count as text); 3a ::after focus ring at --ctl-r + 3 (13 buttons, 9 stamps), 3 px gap and ARCH-21 colours kept; 3b/3c/3d masks with reason, measured value and approved_by team lead 2026-11-06.

## NOT DONE
- Checker verdict on run 7 (run 8 killed). Lead plants only (CHECKS).
- LCP budget: not measured. The machine was never quiet (load 15 to 24 the whole resume; mediaanalysisd, Spotlight and the V03 session). Run 7 reported CSS 20,133 -> 20,254 B gz (+121); no first-route JS change.

## BUGS
- BUG T (open, confirmed by the lead): ruling 2 masks every text box and its edge strip, and textRunMisses (app/e2e/figma/lib/checks.ts:519) checks only size, weight and width, so a wrong text colour passes the whole gate. Plant `.srcmark{color:var(--text-primary)}` plus `.stamp>span{color:var(--accent-text)}` on the real classes: vitest 308/308 green, `make figma-diff` component cases unchanged (only the 3 known reds). Checker run 8's plant set A showed the same on source-marker dark and stamp not-passed light. Fix: add each run's computed colour to the text-run record and compare it with the Figma text fill (token-resolved per theme), failing test first. Needs a builder + checker run (none left).
- Run 7 went beyond the rulings in four places; each needs the team lead's OK: (1) per-icon ink baseline (`ink_baseline`, `estimate`) with the 0.97..1.03 band around it, because Figma's 1/16 coverage gives raw ratios down to 0.873 (chevron-right dark); (2) an 8-connected ink-shape check (peak alpha >= 96, no ink > 32 under it), because Figma's info dot is alpha 144 and slipped under the 160 rule; (3) source marker drops tabular-nums (+1.47 px on "1", Figma style has no tnum); (4) stamp icon `translate(.25px,.25px)` to undo Chromium's whole-pixel snap of the inline SVG (Figma 9.25, 8.25).
- Gate note (LOW, not a bug of F1 code): the component pixel diff does not see a 2 px corner-radius change (button radius 8 plant: pct 0.00, pass), because pixelmatch skips anti-aliased edge pixels. Radii are held by the R1 unit tests instead.

## BENCH
No engine/, api/ or bench/ change; `make bench` not run. Front end: LCP not re-measured (load); CSS +121 B gz per run 7.

## CHECKS
- `git rev-parse origin/private-docs` = caff946c478a0d6d99a5ffcb3f7d9bc4c47d5874; docs/design/figma-v2/INDEX.md present.
- `pnpm -C app install --frozen-lockfile --offline`: already up to date.
- `make test lint`: exit 0. pytest "2990 passed, 1 warning in 249.30s"; vitest "Tests 308 passed (308)"; Playwright e2e "34 passed"; ruff "All checks passed!"; "lint-hex: ok".
- `FIGMA_REQUIRED=1 B2P_SESSION=F1 make figma-diff`: exit 2; 175 passed, 3 failed, 12 skipped. Components 127 of 130.

| frame | theme | diff % | worst region % | geometry misses | coverage matched/required | result |
|---|---|---|---|---|---|---|
| spec-focus-states | dark | 0.01 | 0.06 (Frame[74:8259]) | 0 | 17/17 | green |
| spec-focus-states | light | 0.01 | 0.05 (Frame[62:2878]) | 0 | 17/17 | green |

- Red component cases (no ruling covers them): stamp light set sheet 1.30% (half-rows of the solid Passed and Estimate stamps, rows 59, 88, 144, 173; same cause as 3b, which names only the dark stamps); stamp--kind-proxy dark 0.65% (17 px anti-aliasing on the layers icon inside the stamp; the icon allowance covers standalone icons only); source-marker light 0.62% (2 circle-edge pixels at 16,12 and 16,13).
- Lead plants (components.css restored, sha checked after each): ring drawn as outline instead of ::after, ring radius control + 5, ring colours swapped: "FA4 focus ring" a11y test red in both themes (2 failed each). Text colour on the real classes: not caught (BUG T). Button radius 8: not caught by the pixel diff (gate note).
- No em dashes added; no raw hex added to app CSS by this resume.

## FOR THE TEAM LEAD
1. BUG T (wrong text colour passes) needs a fix before the gate is trusted: one builder + one checker run.
2. OK or reject run 7's four extensions (BUGS).
3. Rule on the three reds: extend 3b to the light set sheet; an allowance for icons inside components (proxy dark); a mask for the 2 source-marker light circle-edge pixels.
4. LCP on a quiet machine still owed.
5. Nothing merged or pushed.

## NEXT
Team lead rulings on items 1 to 3, then 2 runs (builder fixes BUG T and applies the rulings, a different checker re-plants: text colour, ring, icon set, text width), then `make figma-diff` and LCP on a quiet machine.

SKILLS USED: caveman, systematic-debugging, verification-before-completion
Status at the end of RESUME RUN 3: BLOCKED (BUG T, 3 reds, run 7 extensions awaiting OK, no checker verdict, LCP not measured); superseded by RESUME RUN 3b below.

# RESUME RUN 3b (macOS, 2026-11-06, runs 9 and 10 plus lead fixes)

Team lead rulings (STATUS Decisions "F1 run 7 extensions", "F1 remaining reds", "F1 extra runs", 2026-11-06, recorded on main cd5089b by the project lead): run 7's four extensions accepted; 3b extended to the light stamp sheet, the icon allowance extended to icons inside components, the 2 source-marker light pixels masked; +2 agent runs. Run 9 builder (Frontend Developer) and run 10 checker (Evidence Collector, a different role) used them; the cap is reached. The project lead then allowed session-lead edits (no new agent run) to close the holes run 10 found.

## DONE
- Run 9 (builder): BUG T fixed, failing tests first. Each text run records its painted colour per character (-webkit-text-fill-color times every opacity up to the root; app/e2e/figma/lib/capture.ts, render.ts) and must equal the Figma fill recorded in allowances.json text_widths (103 runs, fill and fill_src from the REST pages, bound variables resolved per theme). TEXT_COLOUR_TOL rgb 1, alpha 0.01; measured 0/0 on all 3,688 characters.
- Run 9 found and fixed Bug U: the trace-chain step labels used --text-secondary; Figma binds text/tertiary (REST 14:62, 14:73, 14:85, 14:95). app/src/kit/components.css `.trace-lab`; contrast 5.36 light / 5.73 dark on bg/surface, 4.63 / 4.52 on accent/soft.
- Run 9 masks (approved_by team lead, 2026-11-06, reason and measured value each): C-3b-stamp-light-sheet rows 59, 88, 144, 173 within x 16..310 (1,121 px; 1.298 -> 0.047 %); C-2c-source-marker-light pixels (16,12) and (16,13) (0.617 -> 0 %); CI-2b-stamp--kind-proxy-dark icon box under the full icon guard (0.645 -> 0.114 %).
- Checker run 10: FAIL. BUG T fix, masks, .trace-lab and every earlier regression PASS; four holes found (2a, 5, 7b, 7d below). No plant left in the tree (diff sha d8035548... equal at start and end).
- Lead fixes after run 10 (each with failing tests first; unit tests in app/e2e/figma/lib/checks.test.ts):
  - BUG 2a and 7b (text paint under the text masks): each text segment records its effects from the text's element up to the root: a ::first-letter or ::first-line colour, fill or shadow, text-decoration-line, filter, mix-blend-mode, text-shadow and -webkit-text-stroke-width. textColourMisses fails any effect, because no gated Figma text has a decoration or an effect (REST page_11-2, the page_45-2716 instances and Spec frames 62:2876 and 74:8257 read 2026-11-06).
  - BUG 5 (icons inside components): allowances.json component_icons now has 26 entries, one per Figma icon instance inside every gated component case and theme: the 6 stamp kinds in both themes, the 3 whole-row icons of the light stamp sheet, seal-run-check, clause-quote and 7 trace-chain icons. Boxes and ink come from the REST instance box and the bound vector paint, as for proxy dark. New: an entry may carry a measured ink_baseline (`estimate`, 10 entries, 0.946 to 0.978), because the unmix of an icon over an opaque fill reads less ink than the standalone baseline; an icon on a transparent part (the trace-chain chevrons) is gated on its straight-alpha crop; the guard reads the build without the masks (the ruling-2 edge strips covered the chevrons). The light sheet's three half-row icons (Passed, Estimate, Illustrative at Figma y .75) are not boxed in the sheet: Chromium's whole-pixel SVG snap puts them 0.5 px off on those half rows (the ruling-3b geometry); the same icons are guarded in their stamp--kind cases in both themes.
  - Seal fix found by BUG 5: the seal disc and icon sat at 15, 24 against Figma's 15.5, 23.5 (REST 38:25; icon centroid -0.51, +0.41 px). components.css `.seal-disc{transform:translate(.5px,-.5px)}`, the same mechanism as run 7's stamp icon nudge: seal-run-check 0.435 -> 0.261 % light, 0.408 -> 0.253 % dark. This product CSS change needs the team lead's OK.
  - BUG 7d (close token swaps on non-text paints): allowances.json component_paints records the paint colours Figma uses in each of the 48 gated non-icon component cases and in the Spec frame per theme (visible SOLID fills and strokes, shadow colours; text fills excluded). The component gate fails any non-transparent build paint (background, border, outline and box-shadow of each element and its ::before and ::after, fill and stroke of each SVG shape, alpha times the opacity chain) that is not one of them (PAINT_TOL rgb 1, alpha 0.02; 364 build paints matched 0/0). The frame gate gains check 5b with the same rule per keyed element (ring colours stay under the approved SPEC-RING exemption).

## NOT DONE
- LCP budget: not measured, load 10.11 (1-minute load average at 22:18; cap 4).
- No checker run on the lead fixes (cap reached); lead plants only (CHECKS).

## BUGS
- All four run-10 holes are closed by the lead fixes (plants in CHECKS).
- LOW: component_paints is a set per component, so a swap to a colour the same component already paints elsewhere still passes (for example a stamp edge in the stamp's own text colour).
- LOW (run 10 notes, unchanged): the "diff over the cap" failure prints only pass:false; dark trace-chain, stamp sheet and tier-chip sheet have no PNG and are never gated; text-tertiary on accent-soft is not in contrast-pairs.json; the 2 px corner-radius change is invisible to the pixel diff (held by the R1 unit tests).

## BENCH
No engine/, api/ or bench/ change. Front end: dist-figma index CSS 20,284 B gzip -9 (run 9 reported 20,275; +9 for the seal rule). Gate time unchanged (Playwright 1.2 m). LCP not measured (load 10.11).

## CHECKS
- Rebased onto origin/main cd5089b (no conflicts; tree equal to the pre-rebase branch plus main's changes).
- `make test lint`: exit 0. pytest "2990 passed, 1 warning in 255.43s"; vitest "Tests 334 passed (334)"; Playwright e2e "34 passed"; ruff "All checks passed!"; "lint-hex: ok".
- `FIGMA_REQUIRED=1 B2P_SESSION=F1 make figma-diff`: exit 0; 178 passed, 12 skipped (no dark PNG or not built yet). Components 130 of 130.

| frame | theme | diff % | worst region % | geometry misses | coverage matched/required | result |
|---|---|---|---|---|---|---|
| spec-focus-states | dark | 0.01 | 0.06 (Frame[74:8259]) | 0 | 17/17 | green |
| spec-focus-states | light | 0.01 | 0.05 (Frame[62:2878]) | 0 | 17/17 | green |

- Lead plants (appended to components.css, restored with a trap, sha checked after each batch; all red unless noted):
  - 2a/7b: `.stamp>span::first-letter` colour 13 cases red; `.btn::first-line` colour 11 red (the 4 ghost cases already paint that colour, so nothing changes there); underline on .btn 15 red incl. spec frame; text-shadow, filter brightness 13 red each; -webkit-text-stroke on ghost 5 red; mix-blend-mode on srcmark 2 red.
  - 5: wrong icon colour on every stamp (accent/text, text/primary) 13 red each; a removed icon part 13 red; a 0.5 px icon shift 13 red; seal icon colour 2 red; clause-quote icon colour 2 red; trace-step icon colour and chevron colour 1 red each.
  - 7d: passed stamp edge accent/text 3 red; stamp edge line/control red where the rule applies; secondary button border line-strong 5 red; clause rule accent/text 2 red; trace end border accent/default 1 red; seal edge text/secondary 2 red; trace join line-strong 1 red; source-marker fill bg/inset 2 red. Spec frame (check 5b): stamp icon colour, secondary border, primary background each red in both themes.
  - Regression batch after the final gate: srcmark colour, ::first-letter, button weight 600, ring radius control + 5 (FA4), icon-menu colour, stamp icon colour, stamp edge swap, text-shadow: all red.
- Unit tests added: text effects (4), component icons (3: every icon has an entry, per-entry ink_baseline, transparent crop), component paints (5).
- No em dashes, no raw hex added; graphify update run (exit 0).

## FOR THE TEAM LEAD
1. OK or revert the seal disc translate(.5px,-.5px) (product CSS, fidelity fix found by the new icon guard).
2. OK the per-entry ink_baseline on 10 component icons (`estimate`, same method as run 7's accepted icon baselines) and leaving the 3 light-sheet half-row icons to their stamp--kind cases.
3. LCP still owed on a quiet machine (load <= 4).
4. Commit is local only; merge and push are the lead's.

## NEXT
Team lead OK on items 1 and 2 and the LCP measure, then merge. After F1: V09, then F2 and F5.

SKILLS USED: caveman, systematic-debugging, test-driven-development, verification-before-completion
Status at the end of RESUME RUN 3b: BLOCKED (LCP, two OKs; both OKs given, STATUS "F1 seal and icon baselines"); superseded by RESUME RUN 4 below.

# RESUME RUN 4 (macOS, 2026-11-06, runs 11 and 12)

Lead Tier 3 on 7e77e85: NEEDS WORK (lead UI checker: 14 plants, 7 passed). Team lead ruling STATUS Decisions "F1 gate tightening" (main 9887ec5): +2 runs, ruling 2 narrowed. Branch rebased onto 9887ec5 (tree equal plus main). Run 11 builder (Frontend Developer), run 12 checker (UI Finish-Gate Reviewer, a third role). Cap reached.

## DONE (run 11)
- Text runs gated on x and y: per-run dx/dy from the Figma box (`estimate`), tol 0.25.
- Text masks narrowed to the Figma box joined with the recorded build box (TEXT_MASK_AA_PX 0).
- Edge strips re-measured to the measured shift: 104 strips -> 1,069 rects (button-primary-l light 572 -> 65 px, trace-chain 11,168 -> 106, spec frame 17,518 -> 1,255 / 1,093).
- Tile check per component: signed coverage per 8x8 tile, stride 4, `tile_baselines` (48, `estimate`, margin 1, cap 6).
- Focus ring: FA4 and spec check 5c test the painted ring (core --mark-core, halo white); app/src/figma/install.ts derives the focus-all rules from the real :focus-visible rules, so the production ring is gated.
- Growth: overflow past the pinned specimen fails (per-side allowance from the record + 0.25) and a root-size check against the Figma box + delta_w.
- Makefile figma-diff runs `pnpm -C app fixtures:design` first.
- Gate time unchanged (1:16.87 -> 1:15.26 total).

## CHECKS (run 12, on the identical tree, diff sha 49560f4b)
- `make test lint` exit 0: pytest "2990 passed, 1 warning in 244.63s"; vitest "Tests 347 passed (347)"; e2e "34 passed"; ruff and mypy clean; "lint-hex: ok".
- `FIGMA_REQUIRED=1 B2P_SESSION=F1 make figma-diff` exit 0: 178 passed, 12 skipped; components 130/130; spec-focus-states 0.01 % both themes, 0 geometry misses, 17/17, green.
- All 14 lead plants red (tier-3 radius +2, clause radius 14, secondary padding +3, ghost label +2 x, primary-m label +1.5 y, futures line-height 24, production ring visibility/opacity/display, weight 600, letter-spacing, tier-2 swap, brand dot, opacity .9, stamp padding). Regression classes red (text colour, ::first-letter, text-shadow, icon in component, check 5b, icon-guard plants). Run 12's own plants: 25 red.

## BUGS (run 12 verdict FAIL, confirmed, not fixed: no run left)
1. Edge strips hide the edge they move. The 1,069 strip rects are exactly the pixels where the approved build differs from Figma (3,057 of 3,057), and checks.ts:747 returns them as masks for the pixel diff and the tile check (components.spec.ts:57, gate.spec.ts). Slipped plants: `.tierchip.t-3{border-right-color:var(--bg-surface)}` (all 9 tier cases), the same with --line-control, `.btn.secondary{border-right-color:var(--bg-surface)}` (4 cases, both spec frames, the button sheet), secondary M right radii 12 (3 cases). Fix: compare each strip with the Figma PNG shifted by the recorded delta instead of masking it, or require each element's border side and SVG stroke colour to equal its own Figma node stroke (not set membership).
2. The frame gate has no tile or edge check (pixelmatch includeAA false only): spec-frame button bottom radii 13 and the spec stamp with its edge removed pass. Fix: tileDiffMisses per frame with per-frame baselines (`estimate`), same masks.
3. Seal text 0.5 px left of Figma, accepted through a recorded dx -0.5 on six runs (checks.ts:567 calls it a layout snap). Figma 38:25: padding L14/T12/R18/B12 plus a 1.5 INSIDE stroke puts the text at 69.5; build `.seal` padding (components.css:38) 13.5px 19px 13.5px 15px puts it at 69.0. Fix: padding 13.5px 19.5px 13.5px 15.5px, re-measure the disc translate (only y may stay), seal dx 0, correct the comment.
- LOW (run 12): root-size check blind under `max-width:100%` clamp (stamp--kind-proxy dark right padding +1 passes; measure the root at width:max-content); sheets have no box record; one tile baseline per case (N04 dark at 3.05 vs limit 3.11; stamp edge 1.25 -> 1.75 on passed dark and primary radius +1 dark pass); light halo check vacuous (#F5F7F8 within RING_TOL 16 of white); dx schema bound loose; install.ts does not walk nested rules, @layer or @container; gate at DPR 1 only (border 1.5 px renders as 1 px).

## FOR THE TEAM LEAD
1. New measured tolerances from run 11 need OK: per-run dx/dy (`estimate`), tile_baselines (margin 1), strip corner-arc rows up to ceil|delta| + 12, overflow allowances, stamp Figma box = PNG - 0.5.
2. Bugs 1 to 3 need a fix: 2 more runs or a session-lead edit OK. LCP still owed (the lead measures it).
3. Commit is local only.

SKILLS USED: caveman, verification-before-completion
Status at the end of RESUME RUN 4: BLOCKED (run 12 bugs 1 to 3); run 11 tolerances accepted (STATUS "F1 run 11 tolerances"); superseded by RESUME RUN 5 below.

# RESUME RUN 5 (macOS, 2026-11-07, final runs 13 and 14)

Team lead rulings: STATUS Decisions "F1 final runs" (+2 final runs) and "F1 run 11 tolerances" (accepted), main 7682370. Branch rebased onto 7682370 (V05a merged 4555415; tree equal plus main). Run 13 builder (test-automator, a new role), run 14 checker (Reality Checker; not the roles of runs 8, 10, 12, 13). F1 runs end here; LOW findings go to F2 as CARRYOVER.

## DONE (run 13, failing test first per bug)
- Bug 1 (edge strips hid the edge they move): every element's border sides (all four present and equal) and SVG strokes must equal the stroke of its own Figma node (strokeMisses), and every corner (computed radius, SVG rx plus half the stroke, clip-path round) must equal the node's REST cornerRadius (radiusMisses). All 50 component_paints entries carry `strokes` rows from REST page_11-2, page_45-2716 and page_16-2. Frame gate check 5d applies the same per keyed element. Measured radii: buttons 10, stamps 6, tier chip 6 and swatch 3, source marker 9, seal 10, clause 12, trace step 10.
- Bug 2 (no frame tile check): frame check 1b runs tileDiffMisses per frame with the same masks; baselines frame:spec-focus-states light 1.38 (tile 36,76) and dark 1.51 (tile 276,88), `estimate`, margin 1. The Spec accent ring corner arcs are masked for the frame tile check only (light 4.97 / dark 6.61 unmasked). collectDom counts a stroke only if it paints.
- Bug 3 (seal): `.seal` padding 13.5px 19.5px 13.5px 15.5px (Figma 38:25 L14/T12/R18/B12 plus the 1.5 INSIDE stroke); disc translate re-measured to (-.5px,-.5px) (Chromium rounds 15.5 up); 6 seal runs dx 0; TEXT_DX_SNAP 0 with the comment corrected. Seal diff 0.248 % both themes. Exact insets make the 0.7 px wider detail line wrap in the 431 px gallery box, so app/src/gallery/Page04.tsx has a gallery-only `[data-spec="seal-run-check"] .seal-detail{white-space:nowrap}` at min-width 600px; the production seal still wraps.
- Gate time 1:17.14 -> 1:14.87 (no slowdown).

## CHECKS
- Run 14 verdict PASS, no HIGH. Diff sha 67a6702d equal at start and end; every plant restored and sha-checked.
- All 14 lead plants red; run 12's slipped plants red (tier-3 right border bg-surface and line-control: 3 cases each; secondary right border: 7 cases incl. both spec frames and the button sheet; secondary M right radii 12: 3; spec button bottom radii 13: both frames, check 1b tile 10.46 / 7.64 and check 5d; spec stamp edge removed: both frames; seal old padding: 2). Run 14's own plants: 39 red in the main batch. Regression classes red (text colour, ::first-letter, text-shadow, icon in component, check 5b, icon-guard, stamp-dash and stamp-icon plant specs 28 passed).
- Run 14 spot-checked 18 stroke rows against raw REST in both themes: colour, strokeAlign and cornerRadius all match; frame tile baselines re-measured equal.
- Lead run at the final commit: see the last lines of this section.

## CARRYOVER -> F2 (run 14 LOW findings)
1. Light focus-ring corners are not checked: the ring masks and ringCornerRects (checks.ts ~995) cover the arcs and check 5c reads straight edges only; ring radius 0 passes in light, radius 11 to 14 passes in both themes (dark catches large errors). Fix: sample core and halo along each corner arc at the Figma radius in check 5c. Run 14 rated it LOW; the team lead may promote it.
2. Border and stroke width not checked (a one-side 2 px border passes in dark on tier-3 and secondary M). Fix: compare border-*-width and stroke-width with the REST strokeWeight.
3. Sheets use one worst-tile baseline (stamp sheet 4.09 hides a dasharray change on the sheet; the per-kind cases catch it). Fix: per-row baselines or per-stamp boxes.
4. Gallery-only seal nowrap: at its Figma width the seal wraps its detail line (87 -> 103 px); recorded as a fixture divergence from production CSS (Seal not used outside the gallery today).
5. Stroke rows match generic SVG tags (path, rect, circle) by set membership within a case.
6. From run 12: gate at DPR 1 only; root-size check blind under the max-width clamp; light halo check vacuous (#F5F7F8 within RING_TOL 16 of white); install.ts does not walk nested rules, @layer or @container; sheets without box records; one tile baseline per case.
7. Dark trace-chain, stamp sheet and tier-chip sheet have no PNG (12 skipped): light only.

## FOR THE TEAM LEAD
1. New measured tolerances (`estimate`) from run 13: frame tile baselines 1.38 / 1.51 (margin 1) and the ring-corner-arc mask for the frame tile check (see CARRYOVER 1).
2. LCP: the lead measures it on an idle machine.
3. Commits are local only; merge and push are the lead's.

SKILLS USED: caveman, verification-before-completion
READY: unblocks V09, F2, F5

