# Session V29: The map (ARCH-20)

## PREP plan

Written 2026-11-16, read only. Worktree worktrees/V29, branch v3/V29 at main fe636472. No code, test, rule or data changed; no make test, bench or pipeline run.

### Fence (RUNBOOK-v2 :706-721, v3 row RUNBOOK-v3 :512, A4)
- Purpose: a map that cannot be misread. Tier map first (neutral steps, never the teal ramp); outcome colour only after the pooled gate passes and only on counties with backtest_pass true; every other county grey + "not passed" pattern.
- Outcome colour = median bill minus today per 1,000 residential parcels. One break set per (data.lock sha, engine version, metric), shared by baseline and every benchmark of that lock.
- Signed (AM2'): level Figures sequential; difference Figures diverging at 0 only when the shared set minimum < 0; every difference Figure has an "about zero" class (interval contains 0), distinct from not-passed grey and from the midpoint. Asymmetric breaks per side of 0 (A14).
- Status marks (PROXY, not passed, no estimate) and the county outline and focus ring: two-layer stroke, core --mark-core #18272D + #FFFFFF halo, opacity 1, each layer >= 1.5 screen px; better layer >= 3:1 vs every fill, light and dark. Overlay path drawn last (A07). Patterns in screen px.
- Label and sign from stamp_scope (FI-19); fmt never "+" on level, never bare "0", cap "over 999,999,999". SE Florida inset; SVG scale bars in user units, inset has its own.
- Keyboard: map = 1 tab stop, role listbox, one option per county, arrows in table order, Home/End, Enter. Name = county, tier, backtest status, value, class, interval, excluded share, every pattern. Map/Table toggle via ChartFrame.
- "% of today": table/drill only, when today's median >= 10, else "today too small to compare".
- v3: logic goes into the F3 map; D2, D2b, D2c, M2 pixel gates stay green; where an ARCH-20 mark is not drawn in the frame, the rule wins (masks.json reason + lead OK + TEAM NOTE). Gate adds FIGMA_REQUIRED=1 make figma-diff, pixel bound +1 run then deferred mask.
- WP1 mapspec/tier/gate/breaks/signed (Web GIS Developer, checker Cartography Designer). WP2 patterns/tokens/overlay/legend/pair test (Frontend Developer, checker Accessibility Auditor). WP3 keyboard/names/toggle/fmt (Frontend Developer, checker UX Architect). Prompt says CHECKER: do NOT spawn one, so checks are self-run and listed.

### File:line map (main fe636472; v2 anchors were c158a5f)
| v2 anchor | now | note |
|---|---|---|
| FloridaMap.tsx:10,52 props | app/src/pages/results/CountyMap.tsx:25-33 Props, :36 | F3 map. Takes classOf(fips) only; no tier/passed props yet |
| FloridaMap.tsx:19-26 classOf, edges | app/src/map/FloridaMap.tsx:20-28 (gallery only); real data: app/src/pages/results/data.ts:78-84 mapClassOf (tier only) | fixed edges [50,250,1000,5000]; negative -> class 0 bug lives in FloridaMap |
| FloridaMap.tsx:29-38 fmt | app/src/map/FloridaMap.tsx:30-39 | "+" and trailing "+" cap; results pages use their own formatting (to locate in WP3) |
| FloridaMap.tsx:57 label | CountyMap.tsx:45 aria-label from caller; Desk.tsx:324, Phone.tsx:69 | role img today |
| FloridaMap.tsx:59-61, :96 hatch .55 | app/src/map/FloridaMap.tsx:60-62, :96-98 | CountyMap has no pattern defs |
| FloridaMap.tsx:77,79-96 outline, 67 tab stops | FloridaMap.tsx:73-93; CountyMap.tsx:58-60 (no tab stops, role img) | |
| FloridaMap.tsx:112 callout fmt | FloridaMap.tsx:113 | gallery only |
| class CSS | CountyMap.tsx:12 MAP_CSS (.rs-c tier-1..3, excluded, gain-1..3, loss-1..3, zero, none, not-passed) | classes already match V29 output set |
| frame classes | app/src/pages/results/figmaResults.ts:16-36 frameTierClass, framePassedClass (figma mode only) | |
| callers | app/src/pages/results/Desk.tsx:317-324, Phone.tsx:61-69, :271, :372, :390, :420; app/src/routes/public/results.tsx (lazy import); mapSlot.tsx:7-16 | |
| W6 map | app/src/workbench/TierMap.tsx:9-27 (F5, tier fill only) | not in fence; leave unless lead says |
| ScaleBar.tsx:5-9 | app/src/map/ScaleBar.tsx:3-12 HTML, "approximate" | Gallery.tsx:22,130 only |
| ChartFrame.tsx | app/src/charts/ChartFrame.tsx (70 lines) | toggle host |
| tokens.css:10-21 --mark-core | app/src/kit/tokens.css:27-30 (F1 block 2, light :root only) | exists, do not redefine |
| tokens.css:46 outline | tokens.css:57-66 FA4 ring rules | find by selector |
| tokens.css:106 .sw2.hatch | tokens.css:130-132 (.sw2, .sw2.none, .sw2.hatch single tone) | |
| dark selectors | tokens.css:35-36, :40-41 (override block, empty) | test scans tokens.css + tokens.gen.css |
| palette | tokens.gen.css:31-45 (--tier-1..3, --tier-excluded, --data-seq-1..7, --data-zero; gain/loss defined there too) | never edit by hand |
| pair test | app/src/kit/contrast.test.ts, contrast-pairs.json, contrast-allowlist.json (F1) | extend, never a second test |
| gate fields | app/src/api/figure.ts:85 pooled_gate_passed: false (literal), :146 backtest_pass: null (literal), :55/:171 coverage_tier, :115/:226 stamp_scope, :197 residential_parcels?, :59-60 excluded_counties, excluded_parcel_share | |
| engine source | engine/b2p/figure.py:208,378 residential_parcels; engine/b2p/pipeline.py:1270-1281 _residential (base_use_codes, assumptions/fl-2026q3.yaml:527-541 kind estimate); engine/b2p/aggregate.py:241-243, 353-355 (V26 wires the gate) | |
| tests today | app/src/map/map.test.tsx (161), app/src/pages/results/results.test.tsx:53-57, countyMapContext.test.tsx | |

### Failing tests first (vitest unless noted)
1. mapspec.test.ts (new module app/src/map/mapspec.ts): break-set key (lock sha, engine version, metric); baseline + 2 benchmarks of one lock share breaks; per-run_hash never used; breaks match the named method; per-1,000 values from residential_parcels; residential_parcels null or 0 -> no class, never divide by zero.
2. Signed: planted negative never gets a gain class; interval crossing 0 -> "zero" (about zero); all >= 0 difference set still has the about-zero class; level Figure with zeros stays sequential; diverging only when set minimum < 0; asymmetric per-side breaks.
3. Gate: pooled gate false -> no ramp fill on any county, first panel = tier map; gate true + planted not-passed county -> no ramp fill, not-passed pattern + name text.
4. FI-32: planted tier-2 county with z = 0 carries the PROXY hatch.
5. Pair test (extend contrast.test.ts): each status pattern, outline, focus ring vs every tier, seq, gain/loss, zero, grey, surface fill, light and dark: better layer >= 3:1. --mark-core not redefined under either dark selector or [data-theme-scope="dark"], scanning tokens.css and tokens.gen.css. Legend .sw2.hatch renders both layers, one swatch per pattern.
6. fmt: level unsigned, no "+"; cap "over 999,999,999"; zero renders no bare "0"; group label from stamp_scope.
7. Keyboard (vitest + Playwright): tab stops on map = 1; role listbox with 67 options; arrow order == D2b table order; Home/End; Enter selects; name has all eight parts.
8. Scale bar: SVG bar length in user units == projected distance, main and inset (Playwright or geometry unit test).
9. "% of today": shown only in table/drill when today median >= 10, else "today too small to compare".
10. Pixel: FIGMA_REQUIRED=1 make figma-diff D2, D2b, D2c, M2 green light and dark, before and after.

### Interfaces needed from unmerged sessions (assumed)
- V28 DataSource (not started; worktree at main): assume a hook/adapter returning validated Figure rows for one run plus a shell with data.lock sha and engine version. Figure has no lock sha or engine version field today (engine/b2p/figure.py). Assumption: the V28 answers shell carries both; else V29 needs a schema field (V09 owner) and asks.
- V26 gate (prep only): pooled_gate_passed and backtest_pass become boolean (today literal false / null). mapspec types take boolean | null now and tests plant both, so V26 changes nothing in V29.
- Today side for "% of today": assume V28 gives the paired level Figure (side today) per county next to the difference Figure.
- V27 static export: assume per-county files hold residential_parcels and the interval (p10, p90).
- F3 (merged 37ad002): CountyMap classOf contract and MAP_CSS class names kept; V29 adds props (patterns, overlay, keyboard) without renaming.

### BUILDABLE NOW
- WP1a: new app/src/map/mapspec.ts + mapspec.test.ts (breaks, per-1,000, signed, about-zero, gate, key), pure functions over figure.ts types. No unmerged dependency; no active session (V20, V11e, V21, V34) edits app/src/map or app/src/pages/results (V11e/V21 touch app/src/api/openapi.json, types.ts; V34 touches app/src/content, app/src/fixtures/dist.test.ts).
- WP3a: fmt + label from stamp_scope as pure functions in mapspec.ts, with tests.
- WP2a: contrast.test.ts extension for the pattern/outline/ring pair test over existing tokens (F1 files, no active editor). Risk: it may go red on today's tokens; then it records ratios and waits for the token fix.
- Not buildable now: wiring into Desk/Phone (needs V28 DataSource), break-set key (needs lock sha + engine version source).

### Risks
- F3 map is role img and a picture; ARCH-20 wants listbox with 67 options and an overlay path. Frames D2/M2 do not draw patterns or a ring: masks with rule-wins reason expected, lead OK needed.
- Two map components: FloridaMap.tsx (S09, gallery only) and CountyMap.tsx (F3). Logic in one place (mapspec.ts) used by both, or FloridaMap retired.
- Contrast: ramp adjacency 1.31-2.06:1 cannot meet 3:1; only marks/outline must. Tier fills vs halo/core may fail on mid tiers (--tier-2 #56707F); measure first.
- Per-1,000 denominator = base_use_codes, labelled estimate, not sourced DOR codes (AR9). Numbers cannot ship as sourced until fixed.
- Break method on Alachua only: one county gives a degenerate break set (n = 1); method must handle n < classes.
- Bundle: listbox + patterns add bytes in the lazy map chunk; first-route cap (ARCH-18) unaffected if kept in that chunk. Record gz bytes before/after.
- Pixel bound: +1 run, then deferred mask (v3 §1).
- Shared Mac load: e2e and figma-diff timings not judged.

### TEAM LEAD questions (lead decides, A4 delegated)
1. D-3.4/D-3.16 amendment text. Recommend: "Map colour = median bill minus today per 1,000 residential parcels, one break set per (data.lock sha, engine version, metric). '% of today' appears only in the table and drill, and only when today's median >= 10; otherwise 'today too small to compare'. D-3.4 tier-map-first, pass-gated colour and 3:1 status-mark rules unchanged." Record as STATUS Decisions row.
2. Classification method. Recommend: quantile breaks per side of 0 over the shared set, 3 classes per side (matches F3 gain-1..3 / loss-1..3), rounded to 2 significant figures; sequential level map 7 classes on --data-seq-1..7 by quantile; method named "quantile, per side of zero" in legend. Fallback when n < classes: one class per distinct value. `estimate` design choice.
3. Where the logic lives. Recommend: new app/src/map/mapspec.ts, CountyMap.tsx gains tier/passed/pattern/keyboard props; FloridaMap.tsx gallery specimen switches to mapspec (no second classOf). TierMap.tsx (W6) out of fence.
4. Masks for ARCH-20 marks the D2/D2c/M2 frames do not draw (patterns, ring, about-zero). Recommend: approve rule-wins masks per region with reason + TEAM NOTE, as v3 row 512.
5. Break-set key source. Recommend: V28 shell fields data_lock_sha + engine_version; if V28 does not add them, V29 adds them to the Figure via V09 schema export (one PR-sized change) with the lead's OK.
6. Scale bar: replace the HTML ScaleBar with SVG bars in user units in CountyMap (main + SE inset). Recommend yes; ScaleBar.tsx kept only if gallery needs it.
7. Start WP1a/WP2a/WP3a before V28 merges (BUILDABLE NOW). Recommend yes, pure modules + tests only.

### OTHER-TEAM items
- AR9: residential DOR use-code set must be sourced (FDOR use code table, page) before real per-1,000 numbers ship. Today base_use_codes are `estimate` (assumptions/fl-2026q3.yaml:527-541).
- A1-d counsel answer for public parcel results (V28b), only if the map links to parcel views.
- Any push.

## BN BUILT (BUILDABLE NOW: WP1a, WP3a, WP2a)

GO from the project lead 2026-11-16 ("GO V29 BUILDABLE NOW", STATUS row "A-wave prep answers"). Main 5488aaf9 merged first.

### Lead decisions recorded (LEAD DECISION, delegated 2026-11-16, team lead may override)
- **D-3.4/D-3.16 amendment (Q1, approved as written):** map colour = median bill minus today per 1,000 residential parcels, one break set per (data.lock sha, engine version, metric). "% of today" appears only in the table and drill, and only when today's median >= 10; otherwise "today too small to compare". D-3.4 tier-map-first, pass-gated colour and 3:1 status-mark rules unchanged.
- Q2 quantile per side of zero, 3 classes per side, 7 sequential for level, 2 significant figures, one class per distinct value when n <= k (`estimate` design choice). Q3 logic in app/src/map/mapspec.ts. Q4 rule-wins masks need a reason and a TEAM NOTE. Q5 V28 shell carries data_lock_sha + engine_version (else V09 schema field with lead OK). Q6 SVG scale bars. Q7 build now.

### AR9: residential DOR use-code set, sourced
- Source: Florida Department of Revenue, Property Tax Oversight, "2026 User's Guide, Department Property Tax Data Files" (file 2026_NAL_SDF_NAP_Users_Guide.pdf, PDF dated 2026-07-24), Field 8, Column H, DOR_UC, table "Use Code", heading "Residential", printed page 5 (PDF page 8). URL: https://floridarevenue.com/property/dataportal/Documents/PTO%20Data%20Portal/User%20Guides/2026%20Users%20guide%20and%20quick%20reference/2026_NAL_SDF_NAP_Users_Guide.pdf. Accessed 2026-11-16.
- Codes under "Residential": 000 Vacant Residential, 001 Single Family, 002 Mobile Homes, 004 Condominiums, 005 Cooperatives, 006 Retirement Homes not eligible for exemption, 007 Miscellaneous Residential, 008 Multi-family fewer than 10 units, 009 Residential Common Elements/Areas. Note: 003 Multi-family 10 units or more is listed under "Commercial" in the same table.
- Resolved by the checker fix below (BUG 2): the engine denominator is now this set, from the editable assumption key residential_use_codes.

### WP1a + WP3a BUILT (commit 41cde2a7)
- New app/src/map/mapspec.ts (pure, draws nothing): per1000, quantileEdges, breakKeyId, buildBreakSets (one set per key across runs; run_hash never in the key; level = sequential, difference = diverging only when set minimum < 0, else one-sided), classifyOutcome (no ramp before the pooled gate, excluded, not-passed when backtest_pass is not true, about-zero when p10 <= 0 <= p90, gain/loss per side, seq-1..7), mapPanels (tier always first), tierClass, statusPatterns (PROXY when z < 0.80 or proxy_zoning, FI-32; not passed; no estimate), groupLabel/fmtCount/fmtRate (level unsigned, difference signed, never bare 0, cap "over 999,999,999" / "under -999,999,999"), legendTitle, pctOfToday, countyName (county, tier, backtest status, value, class, interval, excluded share, patterns), rowFromFigure (widens the V26 literal gate fields).
- Tests first: app/src/map/mapspec.test.ts, 34 tests, red before the module existed (vitest "no tests", import failed), green after. vocab-literals gate green (status words via vocabLabel).
- Choices to review: zero count shows the vocab "No value" label (ARCH-20 (f)); interval endpoints that round to 0 read "zero"; negative cap reads "under -999,999,999" (ARCH-20 names only the positive cap); "not passed", "about zero", "backtest not run yet", "today too small to compare" are map strings not yet in vocab.yaml (adding them needs `make types`, which regenerates files V11e/V21 edit; do at WP3 wiring).

### WP2a BUILT (commit dd63edef)
- Extended the F1 test app/src/kit/contrast.test.ts (no second test): better layer of --mark-core #18272D and the FA4 halo #FFFFFF vs 23 map fills (tier 1-3, excluded, seq 1-7, gain 1-3, loss 1-3, zero, surface, surface-2, inset, canvas, map-water), light and dark; same for the three patterns, outline and ring (one stroke spec). --mark-core theme-invariant and not redefined under any dark selector in tokens.css; absent from tokens.gen.css.
- Result: 46 of 46 pass, no tokens changed. Lowest: 4.38 (light --data-seq-5, dark --data-seq-3), 4.54 dark --tier-2, 4.60 dark --data-gain-2. MARK_RECORDED is empty.
- Not covered yet (WP2 proper): pattern stroke widths in screen px, the legend .sw2.hatch two-layer swatch, browser ring screenshots.

### CHECKS
- Targeted: vitest src/map, src/kit/contrast.test.ts, src/kit/tokens.test.ts: 78 passed. tsc --noEmit clean. lint:hex ok.
- No engine change, so no bench. mapspec is not imported by any route yet: first-route bytes unchanged (wiring is WP1b/WP3b after V28).
- Full `make test lint` under the fulltest lock with the scratch exports, three runs:
  - Run 1: the fee guard test (`test_no_50000_fee_lives_outside_the_benchmark_5_rules_file`) caught a 50_000 literal in mapspec.test.ts. Changed to 25_000 (commit 1e51feb6).
  - Run 2: lint-hex caught a raw hex in a contrast.test.ts comment. Reworded (commit 82c501e6).
  - Run 3: pytest 5995 passed. vitest 802 passed, 1 failed: review-page.test.tsx "focuses the pending rule the model rated lowest" timed out finding region /S-3/ under load 44. The workbench files pass alone (56/56).
  - Then e2e plus lint under the lock: e2e 158 passed (E2E_RC 0), `make lint` all checks passed (LINT_RC 0).

## WP1b BUILT (map gate wired, after V28 merged)
- app/src/pages/results/data.ts: Row gains residential (residential_parcels) and proxy (proxy_zoning). New gateOf(shell, run): pooled = the headline state Figure's pooled_gate_passed, scope = its stamp_scope, break-set key = (run lock_sha, engine_version, "homes_<scope>"), never the run hash; no run or no headline means the gate is shut. mapClassOf(rows, gate) is the one real-data class map: before the gate, the tier map (tier class, "none" for not computed or no Figure); after it, mapspec classifyOutcome over one break set (ramp only where backtest_pass is true, not-passed otherwise, excluded kept, about-zero).
- Desk.tsx and Phone.tsx real mode call mapClassOf(rows, gateOf(...)); figma mode unchanged (frameTierClass, framePassedClass), so D2/D2b/D2c/M2 pixels do not move. pooled_gate_passed is the literal false until V26, so the real map today is the tier map, as ARCH-20 wants.
- CountyMap.tsx: classOf takes MapFill (MapClass plus seq-1..7) and MAP_CSS styles seq-1..7 (--data-seq-*), for level Figures after the gate.
- Tests first (results.test.tsx, red then green): rows carry residential and proxy; gate shut gives the tier map; gate open gives gain/loss/zero on passed counties, not-passed on backtest null, excluded, none without a Figure; gateOf reads pooled, scope, lock sha and engine version; the map CSS covers every class; Desk and Phone call mapClassOf(rows, gateOf(.
- Checks: vitest src/pages/results src/map src/kit/contrast.test.ts src/routes 120 passed 1 skipped; tsc clean.
- Bundle (vite build, perf-bytes gzip): first route 91,926 -> 91,928 B gz (+2, chunk map hash; cap 92,160, 232 B left). mapspec lives in the lazy results chunks; Results chunk 5,358 B gz, CountyMap chunk 2,369 B gz after.

## WP2b BUILT (status patterns and legend)
- New app/src/map/patternGeom.tsx: one geometry for the three ARCH-20 patterns (PROXY 45 deg, not passed -45 deg, no estimate 0 deg), each a line pair, FA4 white halo 4.5 px under a --mark-core core 1.5 px (1.5 px of halo each side), 8 px spacing, opacity 1, in screen px.
- CountyMap.tsx: optional patternsOf; when given, <defs> with one userSpaceOnUse pattern per status (sized by 1000 / width, so the layers stay 1.5 px on screen at any map width) and an overlay group drawn after every county (aria-hidden, pointer-events none, one path per county and pattern). Its tile is a copy of patternGeom on purpose: importing patternGeom made a shared chunk and added +24 B gz to the first route's chunk map (measured 91,952); a test pins the copy to patternGeom.
- data.ts patternsOf(rows, gate): the tier map (gate shut) carries PROXY and no estimate only; not passed belongs to the outcome map. presentPatterns lists the ones on the map.
- New PatternLegend.tsx: one swatch per present pattern, the same line pair, with the pattern words (mapspec patternWord); on a --bg-surface chip (text-secondary on bg-surface is a gated text pair, light and dark). CSS in the lazy results-page.css.
- Desk.tsx and Phone.tsx pass patternsOf and the legend in real-data mode only. Figma mode draws none: the frames draw no pattern, so the D2/D2b/D2c/M2/M10 pixel gates do not move and no mask is needed yet. When V26 opens the gate in real data, the frames' D2c/M10 will still lack patterns: rule-wins (ARCH-20) and a masks.json reason will be needed then (TEAM NOTE).
- Tests first (countyMapPatterns.test.tsx, red at import before the code): no pattern without patternsOf; two layers, halo then core, each >= 1.5 screen px at 300 and 760 px wide, no opacity, three distinct angles; halo = the FA4 ring halo; overlay after the last county, hidden, one path per county and pattern with the right url; map geometry = patternGeom; patternsOf on the shut and open gate; legend swatches and words, nothing when no pattern; Desk and Phone pass patterns in real mode only.
- Checks: vitest src/pages/results src/map src/kit 227 passed 1 skipped before the inline change, src/pages/results src/map 112 passed 1 skipped after; tsc clean; lint-hex ok. e2e results.spec + reflow.spec: run 1, 1 failed (D2b length-stress, table view, passes alone, load 15); run 2, 27 passed 19 skipped.
- Bundle: first route 91,928 -> 91,929 B gz (+1; cap 92,160, 231 B left). Lazy: CountyMap 2,369 -> 2,846 B gz, ResultsPage 2,540, Results 5,411.
- Not done (TEAM NOTE): the gallery Legend .sw2.hatch (app/src/kit/Lists.tsx, tokens.css) stays single tone: tokens.css is first-route CSS under the recorded cssGzipBytes, and the gallery is a specimen, not a results page. The grey no-estimate fill joins FILLS in contrast.test.ts when its token lands.

## WP3b BUILT (keyboard map, names, table rules, scale bar)
- CountyMap.tsx optional listbox {order, nameOf, onSelect}: the map is one tab stop (svg role listbox, tabindex 0, no inner tab stop); one option per county in the table's own order (aria-owns in table order, aria-posinset/aria-setsize; paint order stays the outline file's); ArrowDown/Right and ArrowUp/Left move, Home/End jump, focus starts on the first county; aria-activedescendant follows; Enter sets aria-selected and calls onSelect. The active county has a two-layer outline drawn last (white halo 5 px under --mark-core 2 px, non-scaling, so 1.5 px of halo each side). The global FA4 ring still marks the focused map. Without listbox the map stays role img (figma mode).
- Names: data.ts nameOf(rows, gate) = mapspec countyName: county, tier, backtest status, value (FI-19 signed), class, interval (8 in 10 futures), excluded share when known, patterns.
- Table (real data, parts.tsx RealRow): data.ts aboutCount keeps the frames' "about" style with the FI-19 rules: signed on a difference ("about +410"), unsigned on a level, a measured zero reads "about zero" (never a bare 0), the cap reads "over 999,999,999"; range endpoints follow the same rule. "% of today" (shareOf, mapspec pctOfToday): a fifth column only when the run carries today's county Figures (loadCounties now also keeps each county's side "today" Figure; rowsOf pairs it); shown when today's median >= 10, else "today too small to compare". The synthetic runs carry no today county Figure, so the column does not show today. Figma mode keeps its frame rows (pixels unchanged).
- Scale bar (Q6): SVG bar in map units from flMapData UNIT_METRES (781.3 m per unit): 100 miles = 206.0 units, bottom left over the Gulf, on a --bg-surface chip with a --text-secondary "100 mi" label (a gated text pair), role img "Scale: 100 miles, approximate (equal-area projection)". Desk only, never on the pending page.
- Desk.tsx and Phone.tsx pass listbox (Enter opens ?geo=county:<fips>, the F3 county page) in real-data mode, never on the pending page (no empty listbox, no digit on the pending page).
- Tests first (countyMapKeyboard.test.tsx, red at the missing exports, then green): picture without listbox; one tab stop and named options in table order (aria-owns, posinset); arrows, Home, End, focus start; Enter selects; active outline two layers drawn last; scale bar length; names carry the eight parts; aboutCount sign, zero and cap; % of today rule; Desk wiring. contrast.test.ts text guard: CountyMap's only text is the scale label on its surface chip. New e2e (results.spec.ts): focus the map, ArrowDown, End, Home, two-layer outline, Enter opens the county page. Two F3 e2e locators changed from role img to role listbox (the map is a listbox now, ARCH-20).
- Checks: vitest src/pages src/map src/kit src/routes src/data 489 passed 5 skipped, 2 failed (pages.test.tsx Reproduce, load 27, pass alone 8/8; not touched by V29); why.test.tsx first test timed out once under load 56, passes alone 8/8. tsc clean; lint-hex ok. e2e results + reflow: 26 passed, 1 failed (D2b length-stress phone; passes alone 2/2); keyboard e2e passed.
- Bundle: first route 91,929 -> 91,925 B gz (-4, chunk hash noise; cap 92,160, 235 B left). Lazy: CountyMap 2,846 -> 3,595 B gz, Results 5,503, ResultsPage 2,539.

## MAP WORDS IN VOCAB (lead request 2026-11-16)
- engine/b2p/vocab.yaml gains group map (10 entries, each with a gloss): about, about_zero ("about zero"), over_cap ("over"), under_cap ("under"), pct_of_today ("% of today"), today_too_small, backtest_not_run, not_passed ("not passed, no outcome colour"), scale_name, scale_unit ("mi"). `uv run python -I tools/vocab_gen.py` regenerated app/src/api/vocab.ts and docs/glossary.md (not the whole make types).
- The pattern word for not passed is "not passed, no outcome colour": a bare "not passed" label would make the D-3.12 literal gate fail eight F3, home and gallery strings that are not map words ("Baseline: backtest not passed", "Not passed yet", the backtest column template and others).
- Code reads them through vocabLabel: mapspec (zero, cap, today too small, backtest not run, not passed, pattern words), data.ts aboutCount ("about"), content/results.ts aboutZero and cols.share (so the figma table header reads the same text), CountyMap scale bar name and label, PatternLegend through patternWord.
- Tests first: app/src/map/mapVocab.test.tsx (5 tests, red before the group existed): the group's ids; table style, zero and cap; % of today label and wording; name and legend words; scale bar name and label. vocab-literals gate green.
- Bytes: first route 91,925 -> 91,924 B gz (cap 92,160, 236 B left); the app's vocab chunk is lazy (3,144 B gz). The standalone validator build bundles all of VOCAB: 13,240 -> 13,712 B gz (+472, HEAD vocab.ts vs this one on one Mac); recorded in perf-budget.json measured.validator with the reason (v29_vocab_map), as validator-bundle.test.ts requires.
- Checks: vitest validator-bundle, mapVocab, vocab-literals, perf-budget 22 passed; tsc clean; pytest -k "vocab or glossary" 14 passed.

## CHECKER FIXES WP1b-WP3b (project lead checker at ebc8d7a9, VERDICT FAIL on 2 bugs)

### BUG 1: three backtest states, one rule for name, overlay and legend
- LEAD DECISION (delegated 2026-11-16, team lead may override): passed (backtest_pass true), not passed (false, only after a real backtest fails), not run (null, today everywhere). Not-passed words and the not_passed pattern only for false, on the tier map and the outcome map alike; null has no pattern and reads "backtest not run yet".
- app/src/data/backtest.ts: backtestState(pass) -> "passed" | "not_passed" | "not_run". V30 owns this file (its API adds runBacktestState, backtestText, backtestStampKind); V29 carries the per-value subset with V30's exact API. On merge, take V30's file (add/add, superset).
- mapspec statusPatterns(r) (no gate argument): not_passed only for backtestState "not_passed". countyName: the tier map (gate shut) names no outcome class (the tier is named); the outcome map names the class, and a not-run county's no-colour class reads the new vocab map.no_outcome_colour ("no outcome colour until a backtest runs"; "no outcome colour" alone is part of the F3 "Why there is no outcome colour yet" copy, so the literal gate refused it). data.ts patternsOf = statusPatterns, so name, overlay and legend come from one function.
- Tests first: mapspec.test.ts (backtestState; not_passed only for false whatever the gate; names never say not passed for null, on either map); countyMapPatterns.test.tsx (the old "gate open adds not passed where not true" test replaced; new test: every county's name pattern list equals patternsOf's words, both gates); countyMapKeyboard.test.tsx and mapVocab.test.tsx fixed to the rule.

### BUG 2: scale bar out of the listbox tree, axe on the real-data map
- CountyMap: the scale bar <g> is aria-hidden with no role (drawn exactly as before, so no layout change); its text reaches assistive technology through the map's aria-describedby, a visually hidden <span> after the svg (outside the listbox). Non-option county paths are role presentation; overlays aria-hidden. The lead asked for a sibling element: the description is the sibling; the drawn bar stays in the svg, hidden, so the map box keeps its size. Axe is the check (below).
- Tests first: unit (g aria-hidden, no role; describedby target outside the svg holds "100 mi"; only option or presentation roles inside the listbox); e2e results.spec.ts axe (AxeBuilder include .rs-map on the real-data map) and describedby text.

### LOW 3 and LOW 4
- LOW 3: CountyTable takes an optional lifted sort (sort, onSort); Desk Canvas and PhonePage own the sort state, and the listbox order is (sort ? sortRows(rows, sort) : rows). Figma mode and the zoom table keep their own sort. Tests: unit (onSort gets the click, rows follow the prop; Desk and Phone order by the lifted sort); e2e (sort by county descending, Map, Home = the table's first row).
- LOW 4: CountyMap keeps the active county by fips; a new order keeps it (unit test with an order that moves its index).

### Checks
- vitest src/pages/results src/map src/api/vocab-literals src/kit/contrast: 151 passed 1 skipped, 3 failed under load 120 (csv D2b and why first test timeouts, county today-card waitFor), each passes alone (county 10/10). tsc clean, lint-hex ok, validator-bundle and perf-budget 10 passed.
- e2e results.spec.ts -g "ARCH-20" (desktop): 4 passed (listbox map view, keyboard, axe on .rs-map of the real-data map with 0 violations, sort-ordered listbox). The first two tries could not start (ports 8000 and 4391 held by other sessions), not code failures.
- Bundle: first route 91,924 -> 91,925 B gz (cap 92,160, 235 B left). Lazy CountyMap 3,605 -> 3,713 B gz.

## OUTCOME LEGEND AND OUTLINE CONTRAST (lead notes 2026-11-16)
- Gap found and fixed (lead agreed): real-data mode never showed an outcome-class legend (Desk/Phone picked ChangeLegend only in figma's passed state). New OutcomeLegend.tsx: when gate.pooled, one swatch per class the map draws (ramp order: loss 3..1, about zero, gain 1..3, or seq 1..7), each with its per-1,000 range from the shared break set ("0 to under 4", "7 and over", "-6 and under"), under legendTitle; nothing before the gate (the tier legend stays). data.ts breakSetOf is now the one break set for classes, names and legend; legendClasses builds the rows. New vocab map words: range_to ("to under"; a bare "to" is JSX text in two other files), range_and_over, range_and_under. CSS in the lazy results-page.css on a --bg-surface chip.
- Outline: LEAD DECISION (c) (delegated 2026-11-16, team lead may override): keep the F3 county outline; WCAG 1.4.11 is met by the text alternative. Test: every county's name carries its value and class words, and the legend lists every drawn class (outcomeLegend.test.tsx). Comment in contrast.test.ts points here.
- Tests first: outcomeLegend.test.tsx (6 tests; red at the missing module): classes equal what the map draws, in order; ranges from the break set in vocab words; level Figures list seq classes; render and nothing before the gate; Desk and Phone wiring; class and value in every name.
- Checks: vitest results, countyMap, map, api, perf-budget, contrast 192 passed; outcomeLegend + contrast 20 passed; tsc clean; lint-hex ok. Validator build 13,712 -> 13,891 B gz (+179, recorded in perf-budget.json v29_checker_fixes).
- Bytes: first route 91,925 -> 91,923 B gz (cap 92,160, 237 B left). Lazy: Results 5,571, CountyMap 3,713, results-page.css 2,730, vocab 3,328 B gz.
- e2e build provenance: the ARCH-20 e2e run (listbox, keyboard, axe, sort order) started only after `lsof -tiTCP:4391` showed no listener, so Playwright built and served worktrees/V29/app; its tests assert V29-only features that no other build has. Earlier WP2b/WP3b results+reflow runs did not check the 4391 owner and may have attached to another session's preview (V28's stray server, pid 38131, reported by V30); treat those as unverified. The final run below logs the 4391 owner.
- Full `make test lint` under the fulltest lock with the scratch exports at dcad57b8, one run, no retry (2026-11-16 13:44 to 13:57 EST): pytest 6147 passed 18 skipped; vitest 68 files, 990 passed 20 skipped; e2e 161 passed; make lint all checks passed; lint-hex ok; MAKE_RC 0. Port 4391 had no listener at start; the only listener during e2e was pid 9430 with cwd worktrees/V29/app, so e2e tested this build. (The run before it, at 6dfad747, had pytest 6147 passed and vitest 1 failure in workbench/pages.test.tsx "remembers the opened project", which passes alone 15/15 and is not V29 code.)

## DOC CARRYOVER r2 (branch v3/V29-doc from main b0547057, lead request 2026-11-16)
- Review row r2 (county outline below 3:1, ACCEPTED under decision (c)) now cites WCAG 2.2 SC 1.4.11 from the W3C Recommendation of 12 December 2024 (dated URL with the #non-text-contrast anchor) and the WAI Understanding page, both opened 2026-11-16. It quotes the operative phrase of the Graphical Objects bullet verbatim and paraphrases the rest (only one short verbatim quote per source, by this session's quoting rule; the full text is at the anchor). It names what is relied on: no normative exception applies; the outline is out of scope because it is not "required to understand the content", as the Understanding page explains for information also given in a table or in conforming text. contrast.test.ts comment points to row r2. No code changed.

## OPEN (TEAM NOTES)
- Merge with V30: take V30's app/src/data/backtest.ts (be9f838c, a superset with the same backtestState); merge engine/b2p/vocab.yaml from both sides (V30 terms.backtest_not_run, V29 group map) and rerun tools/vocab_gen.py; Desk.tsx imports line conflicts (one line).
- Rule-wins masks: when V26 opens the pooled gate in real data, the D2c/M10 frames draw no status pattern, outline or scale bar; ARCH-20 wins and masks.json needs a reason plus lead OK then.
- Gallery Legend .sw2.hatch (app/src/kit/Lists.tsx, tokens.css) stays single tone: tokens.css is first-route CSS under the recorded cssGzipBytes; the gallery is a specimen.
- Grey no-estimate fill: add it to FILLS in contrast.test.ts when its token lands (F1/V30).
- SE Florida inset and its own scale bar: the F3 map has no inset and no frame draws one; not built (needs a frame or lead OK).
- "% of today" shows only when the run carries side "today" county Figures; the engine's county units carry only the difference Figure today (owner: engine/V28 data path).
- Flaky under shared-Mac load: workbench run-pages/review-page vitest, why.test first test, pages.test Reproduce, e2e D2b length-stress.

## TEAM NOTE: flaky workbench tests
- run-pages and review-page vitest tests time out (1 s findBy) when the shared Mac is under heavy load. They pass alone. V29 touches no workbench file. Owner: the workbench session; suggest a longer findBy timeout.

## CHECKER FIXES (project lead checker at c943a8a1, VERDICT FAIL on 2 bugs)

Tests first for each; every new test was red before its fix (or is a guard that a mutation turns red, noted).

### BUG 1: no-estimate pattern on a county with no rate (app/src/map/mapspec.ts statusPatterns)
- A county with a median but residential_parcels null or 0 got class "none" and no pattern. Now no_estimate is pushed whenever there is no rate (excluded tier, null median, or a null or 0 denominator), the same rule the class uses.
- Test: "a county with a median but no rate ... carries the no-estimate pattern" (red, then green).

### BUG 2: per-1,000 denominator is the sourced AR9 set (engine)
- LEAD DECISION (delegated 2026-11-16, team lead may override): the denominator is the FDOR Residential codes. New editable assumption key residential_use_codes in assumptions/fl-2026q3.yaml (kind citation, verified, one-line note), kind use_codes in engine/b2p/scenario.py SETTING_KEYS. engine/b2p/pipeline.py: `_residential` (union of base_use_codes_*) replaced by public `residential_parcels(parcels, co_no, numbers, codes)`, docstring fixed; manifests.py comment fixed.
- Tests: new engine/tests/test_residential_parcels.py (default set lists the 9 codes; 004 and 009 parcels count, 003, 010 and null do not; a county with no parcels counts 0; the key is editable and checked), red at collection before the fix. test_engine_settings: a verified citation key is exempt from the "provisional default" note rule. test_figure_run: residential parcels now cover (>=) the funnel option base instead of equal it.
- Assumption set version 1.11.0 to 1.12.0, then 1.13.0 after merging main (V11e took 1.12.0 and 1.12.1) (header comment; test_assumptions CITED gains the key, test_assumptions and test_cli version strings updated). Every assumptions hash changes with it.
- Alachua (CO_NO 11, scratch data, 107,934 parcels): residential_parcels 81,121 before, 90,299 after (+9,178: 004 7,311, 006 3, 007 912, 009 952; 005 none). Per-1,000 rates fall by about 10 percent.
- Bench (builder timing, shared Mac, not judged): the changed stage, 5 warm runs, median: before 0.45 ms (OR of the six option base masks eligibility already built, plus one bincount), after 1.61 ms (one is_in over use_code plus one bincount). About 1 ms per deterministic run, which takes seconds; no other stage changed.
- Legend: the denominator is sourced, so legendTitle drops "(estimate)" (test updated first).

### Risks fixed
- contrast.test.ts: the dark-selector check missed the OS-dark block (`:root:not([data-theme="light"])` has no "dark" text). Now the test strips comments and asserts exactly one --mark-core declaration, in the plain :root block. Mutation check: adding `--mark-core:#FFFFFF` in the OS-dark block turns it red; tokens.css restored, unchanged.
- Class boundary: new test pins quantileEdges([1..9],3) = [4,7] inside a break set and rates 3.9, 4, 6.9, 7 to gain-1, 2, 2, 3. Mutation check: `e <= v` to `e < v` turns it red.
- Measured zero: fmtCount and fmtRate now read "about zero" (RESULTS.aboutZero, F3 content) for a measured value that rounds to 0; only a missing value reads the vocab "No value". The accessible name of a zero county no longer says "No value". Supersedes the WP1a choice "zero count shows No value".
- Text on fills: no visible text sits on a tier or ramp fill. CountyMap, TierMap and MiniMap draw no `<text>`; the gallery FloridaMap callout text sits on a `--surface` chip. New guard test asserts both, so no text pair on a fill needs gating today.
- ARCH-20 (d) quotes 3.94 as the lowest mark ratio; today's generated tokens measure 4.38 (light --data-seq-5, dark --data-seq-3). The test gates on 3:1, not on the quoted number; the ARCH text is the team lead's to update.

### Merge and full run
- Main 27f36336 (V28, V11e, V27a-FIX) merged --no-ff (328ad7e6). Conflicts in assumptions/fl-2026q3.yaml, test_assumptions.py and test_cli.py: V11e's keys and 1.12.1 header kept, residential_use_codes on top, set 1.13.0 (a new key bumps the minor, as V11e's 1.12.0 did). validation/protocol.yaml axis sources now cite 1.13.0 (test_protocol pins it; not sealed yet, V20 seals it), commit 24e9f854.
- Full `make test lint` under the fulltest lock with the scratch exports, after the merge: first run 1 failed (test_protocol version string, fixed above); second run green: pytest 6147 passed 18 skipped, vitest 64 files 948 passed 20 skipped, e2e 158 passed, make lint all checks passed, lint-hex ok, MAKE_RC 0.

## TEAM LEAD REVIEW: check with others before use

| value | file:key | source | quote | official or estimate | what changes |
|---|---|---|---|---|---|
| 000, 001, 002, 004, 005, 006, 007, 008, 009 | assumptions/fl-2026q3.yaml:residential_use_codes | FDOR Property Tax Oversight, 2026 User's Guide: Department Property Tax Data Files, Field 8 DOR_UC, printed p.5 (PDF p.8), opened 2026-11-16 | the 000 to 009 rows under the "Residential" heading (003 sits under "Commercial") | official | the per-1,000 map denominator (residential_parcels in every run manifest and county row); Alachua 81,121 to 90,299 |
| county outline vs adjacent map fills: no single colour >= 3:1 (best existing token 1.34:1 light, 1.16:1 dark; best text-primary/bg-surface mix 1.19:1) | app/src/pages/results/CountyMap.tsx MAP_CSS .rs-c stroke var(--map-border) | W3C, WCAG 2.2, W3C Recommendation 12 December 2024, SC 1.4.11 Non-text Contrast (Level AA), https://www.w3.org/TR/2024/REC-WCAG22-20241212/#non-text-contrast (normative); and W3C WAI, Understanding SC 1.4.11, section "Graphical Objects", subsection "Required for understanding", https://www.w3.org/WAI/WCAG22/Understanding/non-text-contrast.html (informative, page dated 04 October 2026); both opened 2026-11-16. LEAD DECISION (c) 2026-11-16, accepted as review row r2 | SC 1.4.11, Graphical Objects bullet (verbatim): "Parts of graphics required to understand the content". The rest is paraphrased, not quoted: the bullet asks 3:1 against adjacent colours for those parts, and its only exception is a presentation that is essential to the information. Exception relied on: none of the normative exceptions. The outline is out of scope because it is not "required to understand the content": the Understanding page, under "Required for understanding", says a graphic is not required when its information is available in another form, such as a table, and treats chart slices as not applicable when their values are presented in a conforming manner. Here every county's class and value is in the listbox option name and in the sortable county table, and the outcome legend labels each class in text (outcomeLegend.test.tsx checks both) | official rule (normative SC plus informative Understanding guidance); measured ratios are V29's own | kept as F3 draws it; revisit if a two-layer outline is wanted or the text alternative is ever removed |

## NEXT
- A1-d stays OTHER-TEAM.

READY: unblocks V30
