# Bill2Parcel v2 STATUS

Protocol (RUNBOOK-v2 §1, STATUS.md PROTOCOL). Both tables are append-only. A state change is a new row; the latest row for an id wins. States: IN-PROGRESS, READY, CARRYOVER, BLOCKED, MERGED. A session writes `merged: pending`; only the team lead fills in the merged commit and sets MERGED. Only the team lead writes the Decisions table; sessions read it and never edit it. `.gitattributes` sets `docs/reports/v2/STATUS.md merge=union` so parallel worktrees append without conflicts.

## Sessions

| id | state | report path | merged | date |
|---|---|---|---|---|
| V01 | IN-PROGRESS | docs/reports/v2/session-V01.md | pending | 2026-10-30 |
| V01 | READY | docs/reports/v2/session-V01.md | pending | 2026-10-30 |
| V01 | MERGED | docs/reports/v2/session-V01.md | 10c8806 (report 95b3a41) | 2026-10-30 |
| V02 | IN-PROGRESS | docs/reports/v2/session-V02.md | pending | 2026-11-02 |
| V02 | READY | docs/reports/v2/session-V02.md | pending | 2026-11-02 |
| V02 | MERGED | docs/reports/v2/session-V02.md | de64292 | 2026-11-02 |
| V16 | IN-PROGRESS | docs/reports/v2/session-V16.md | pending | 2026-11-02 |
| V16 | READY | docs/reports/v2/session-V16.md | pending | 2026-11-02 |
| V16 | MERGED | docs/reports/v2/session-V16.md | 0c0297d (WP1 cdd127b, WP2 e59910c) | 2026-11-02 |
| V02b | IN-PROGRESS | docs/reports/v2/session-V02b.md | pending | 2026-11-05 |
| V02b | READY | docs/reports/v2/session-V02b.md | pending | 2026-11-05 |
| V02b | MERGED | docs/reports/v2/session-V02b.md | cd70e72 (V02b 4224467) | 2026-11-05 |
| V11a-prep | IN-PROGRESS | docs/reports/v2/session-V11a-prep.md | pending | 2026-11-05 |
| V11a-prep | READY | docs/reports/v2/session-V11a-prep.md | pending | 2026-11-06 |
| V11a-prep | MERGED | docs/reports/v2/session-V11a-prep.md | a6443ce (notes aefd930, tables 732d347) | 2026-11-06 |
| V03 | IN-PROGRESS | docs/reports/v2/session-V03.md | pending | 2026-11-05 |
| V03 | BLOCKED | docs/reports/v2/session-V03.md | pending | 2026-11-06 |
| V03 | BLOCKED | docs/reports/v2/session-V03.md | pending | 2026-11-06 |
| V03 | CARRYOVER | docs/reports/v2/session-V03.md | pending | 2026-11-06 |
| V03 | READY | docs/reports/v2/session-V03.md | pending | 2026-11-07 |
| V05a | MERGED | docs/reports/v2/session-V05a.md | 4555415 (b8bdb1e) | 2026-11-07 |
| V03 | MERGED | docs/reports/v2/session-V03.md | 78fd408 (1c28c8b) | 2026-11-07 |
| F1 | MERGED | docs/reports/v2/session-F1.md | bc2b9ed (f6c6521) | 2026-11-07 |
| V05b | MERGED | docs/reports/v2/session-V05b.md | dc3c8f2 (69adce9) | 2026-11-07 |
| V05a | IN-PROGRESS | docs/reports/v2/session-V05a.md | pending | 2026-11-05 |
| V05a | READY | docs/reports/v2/session-V05a.md | pending | 2026-11-05 |
| V05a | READY | docs/reports/v2/session-V05a.md | pending | 2026-11-05 |
| V05a | READY | docs/reports/v2/session-V05a.md | pending (rebased on 25107f3; judged bench carried over, load) | 2026-11-06 |
| V05b | IN-PROGRESS | docs/reports/v2/session-V05b.md | pending | 2026-11-07 |
| V05b | READY | docs/reports/v2/session-V05b.md | pending (judged bench not run: load 4.15; merged main 78fd408) | 2026-11-07 |
| F1 | IN-PROGRESS | docs/reports/v2/session-F1.md | pending | 2026-11-02 |
| F1 | BLOCKED | docs/reports/v2/session-F1.md | pending | 2026-11-03 |
| F1 | IN-PROGRESS | docs/reports/v2/session-F1.md | pending | 2026-11-03 |
| F1 | BLOCKED | docs/reports/v2/session-F1.md | pending | 2026-11-03 |
| F1 | IN-PROGRESS | docs/reports/v2/session-F1.md | pending | 2026-11-05 |
| F1 | BLOCKED | docs/reports/v2/session-F1.md | pending | 2026-11-06 |
| F1 | BLOCKED | docs/reports/v2/session-F1.md | pending | 2026-11-06 |
| F1 | BLOCKED | docs/reports/v2/session-F1.md | pending | 2026-11-06 |
| F1 | BLOCKED | docs/reports/v2/session-F1.md | pending | 2026-11-06 |
| F1 | READY | docs/reports/v2/session-F1.md | pending | 2026-11-07 |
| V04 | IN-PROGRESS | docs/reports/v2/session-V04.md | pending | 2026-11-07 |
| V04 | READY | docs/reports/v2/session-V04.md | pending (judged bench not run: load 4.37; cross-machine CI runs at merge) | 2026-11-07 |
| V04 | READY | docs/reports/v2/session-V04.md | pending (merge-gate fix round: one store connection per run, sample_simulate total +3.7% vs main unjudged; .DS_Store reuse fix; judged bench not run: load 6.17) | 2026-11-07 |
| V04 | READY | docs/reports/v2/session-V04.md | pending (fix round 2: store open on a side thread during input load; sample_simulate total 193 ms vs main 5524f3b 194 ms unjudged; judged bench not run: load 7.56) | 2026-11-07 |
| V04 | READY | docs/reports/v2/session-V04.md | pending (fix round 3: gc freeze during a simulation; alachua aggregation 13 ms, write results 2 ms vs 4e6a24e 16-18 ms, unjudged load 6.4-7.6; outputs and 247 near_ties identical; judged bench not run: load 10.79) | 2026-11-07 |
| V04 | READY | docs/reports/v2/session-V04.md | pending (fix round 4: checker BLOCK fixed, store stamp re-checked before each chunk, after ceilings and before publish, about 0.2 ms; gc freeze kept for callers (L2); paired timing not run: load 4.73) | 2026-11-07 |
| V04 | READY | docs/reports/v2/session-V04.md | pending (fix round 5: false REBUILT in e2e seed fixed, store stamp drops ctime (macOS/Dropbox xattr touches), refusal logs changed file and field) | 2026-11-07 |
| V04 | MERGED | docs/reports/v2/session-V04.md | c03b0ce (CI fix eb6db96: fingerprint on macos-15, cross-machine compare green) | 2026-11-07 |
| V06 | IN-PROGRESS | docs/reports/v2/session-V06.md | pending | 2026-11-07 |
| V06 | READY | docs/reports/v2/session-V06.md | pending (judged bench not run: load 4.4 to 6.3; lead decisions L-1, L-2 in report) | 2026-11-07 |
| V06 | READY | docs/reports/v2/session-V06.md | pending (team lead L-1, L-2, point rule applied; judged bench at merge gate) | 2026-11-07 |
| V06 | MERGED | docs/reports/v2/session-V06.md | 3e1c2fd (a507392) | 2026-11-07 |
| V07 | IN-PROGRESS | docs/reports/v2/session-V07.md | pending | 2026-11-07 |
| V07 | READY | docs/reports/v2/session-V07.md | pending (judged bench at merge gate; TL: plan-in-force confirm, 0 qualifying reforms) | 2026-11-07 |
| V11a | IN-PROGRESS | docs/reports/v2/session-V11a.md | pending | 2026-11-07 |
| V11a | READY | docs/reports/v2/session-V11a.md | pending (merge step: re-fetch zoning-proxy, zoning-rules, Flix lock into main data, report FOR THE TEAM LEAD 1) | 2026-11-07 |
| V11a | READY | docs/reports/v2/session-V11a.md | pending (project-lead round done: source_url, stale texts, quoted keys, Flix polygon check; merge step in report FOR THE TEAM LEAD 1) | 2026-11-07 |
| V11a | MERGED | docs/reports/v2/session-V11a.md | 7ad08dd (e9ef64b) | 2026-11-07 |
| V08 | IN-PROGRESS | docs/reports/v2/session-V08.md | pending | 2026-11-07 |
| V08 | READY | docs/reports/v2/session-V08.md | pending (8/8 runs, final checker PASS; bench not judged load 4.71; lead decision FOR THE TEAM LEAD 1 run-lane import cost) | 2026-11-07 |
| V08 | READY | docs/reports/v2/session-V08.md | pending (lead-gate fix: run and seed children get ENGINE_ENV per team lead decision 1, stop_child LOW; make test lint green) | 2026-11-07 |
| V08 | MERGED | docs/reports/v2/session-V08.md | 4842b31 (CI test fixes V08b 4a6f846, V08c c955954; CI green c955954) | 2026-11-07 |
| V03b | READY | docs/reports/v2/session-V03b.md | pending (gc re-list fails closed on a new .tmp run folder; CI 42cfe1e pin flake; fix 606073e) | 2026-11-07 |
| V03b | MERGED | docs/reports/v2/session-V03b.md | 4722971 | 2026-11-07 |
| V07 | MERGED | docs/reports/v2/session-V07.md | 807200b | 2026-11-07 |
| V07b | MERGED | docs/reports/v2/session-V07.md | 2e2952e (main data current moved to gen/7500f24a686d, verify ok) | 2026-11-07 |
| V09 | IN-PROGRESS | docs/reports/v2/session-V09.md | pending | 2026-11-07 |
| V09 | BLOCKED | docs/reports/v2/session-V09.md | pending (awaiting decisions: later-owners.json owners for 7 design keys, figma-diff stops at fixtures:design; re-plant of 4 hallucination recordings under key v2) | 2026-11-07 |
| V09 | READY | docs/reports/v2/session-V09.md | pending (resume 28c75d0: later-owners.json per team-lead decision, 4 hallucination recordings re-planted under key v2, 14 skips cleared, compiler-accuracy 200; figma-diff F1 green on Linux; F2 must lazy-load the validator, 90 KB budget) | 2026-11-08 |
| V09 | READY | docs/reports/v2/session-V09.md | pending (project-lead gate fix db40f86: app gate mirrors the engine Figure rules, shared 25-case invalid table run by pytest and vitest; pooled_gate_passed const false, backtest_pass const null until V26; strict ints; FIPS prefix in schema; F2 must lazy-load the validator, 94442 B gz with first route; merge waits on the S08 note) | 2026-11-08 |
| V09 | MERGED | docs/reports/v2/session-V09.md | 04024f9 (branch 5dd1039 + main; lead gate: checker fix round closed, make test lint green, judged bench green) | 2026-11-08 |
| V12 | IN-PROGRESS | docs/reports/v2/session-V12.md | pending | 2026-11-07 |
| V12 | BLOCKED | docs/reports/v2/session-V12.md | pending (gate red: api inspector test, awaiting TEAM LEAD B1 on 3 zoning keys NOT FOUND; WP1+WP2 checker PASS) | 2026-11-07 |
| V12 | READY | docs/reports/v2/session-V12.md | pending (team lead B1 option A -> V11c, utility arms served default, API fixture via B2P_LAYERS_DIR; make test lint green 4196; judged bench at merge gate, load 5.7) | 2026-11-07 |
| V12 | READY | docs/reports/v2/session-V12.md | pending (lead-gate fix round: run identity hashes the baseline file used + JSON copy, HUD-era store refuses with rebuild commands, census host pin + mid-read change check; tests 4203 pass, lint ok) | 2026-11-07 |
| V12 | READY | docs/reports/v2/session-V12.md | pending (lead gate 2: refusal names real commands, proven on a main-data clone: fetch rents-acs rebuilds store, verify ok, Alachua simulate exit 0; tests 4204 pass, lint ok) | 2026-11-07 |
| V12 | MERGED | docs/reports/v2/session-V12.md | dab7517 (main data: rents-acs fetched, store rebuilt, verify 13 rows; lock + NOTICE 76bc6e2; CI green) | 2026-11-08 |

## Decisions

| §4 item | answer | date |
|---|---|---|
| §4 item 2 | APPROVED: fast-forward main to s08-api, then cherry-pick 4e05e6b, then 3c2183f. Still ask the team lead's OK at each git step. (from team lead message) | 2026-10-30 |
| §4 item 3 | Drop the old bill2parcel/CLAUDE.md file and line budgets, keep performance first; rewrite bill2parcel/CLAUDE.md to point at the v2 plan + v3 overlay. (from team lead message) | 2026-10-30 |
| A1-a | Amendment A1 approved, 2026-10-18. (from team lead message) | 2026-10-30 |
| A2-a | Amendment A2 approved, 2026-10-29. (from team lead message) | 2026-10-30 |
| A2-i | Confirm the integrator placements. (from team lead message) | 2026-10-30 |
| v3-a | v3 overlay approved (panel/run-2026-10-29-v3/RUNBOOK-v3.md, committee 17/17 APPROVE, private-docs 3a9af34). (from team lead message) | 2026-10-30 |
| v3-b | Yes (F0b draws the missing public phone frames); workbench on phone = option (i), reflow only. (from team lead message) | 2026-10-30 |
| v3-c | W8 (provider choice, user key never stored). (from team lead message) | 2026-10-30 |
| v3-d | Confirm D1-D6. (from team lead message) | 2026-10-30 |
| v3-e | Approve the pixel-gate values as `estimate`; the team lead reviews each mask when asked. (from team lead message) | 2026-10-30 |
| v3-h | V16 runs on Codex. (from team lead message) | 2026-10-30 |
| v3-F0 | done, private-docs 6a27429, INDEX.md sha256 916d3757da1aec33484a93f86823f68afb9b3ab1e3a639d3c8eee5f8bcb2f7c4 (team lead) | 2026-10-30 |
| §4 item 4 (TL2) | Approved: refactors are judged against the baseline; model additions against a budget written before the change. (team lead, recommended answer) | 2026-10-30 |
| §4 item 5 (bench machine) | This Mac: the team lead's 16 GB Apple M2 laptop (A1-g), the one fixed bench machine for every baseline.json. (team lead, recommended answer) | 2026-10-30 |
| v3-F0b | done, private-docs 4a1840c, pixel-gated: M9, M10, M12, M13, M15, M16, D11, M17, D2d, reflow-only: M11, M14 (team lead) | 2026-11-02 |
| v3-F0b copy | D2d card title "Try other assumptions"; D7 and M12 clone URL github.com/GoshtasbSh/shimberg-bill2parcel-housing-challenge (cd on its own line); D11, M17 and D2d strings approved; D2 pixel row retired in favour of D2d in the V30 merge; V30 builds D11, M17 and D2d; figma_state scoped-bill approved; M11 and M14 reflow-only, V31 checks the ARCH-19 "fewer than k" notice stays visible at 390 and 320 px. (team lead) | 2026-11-02 |
| V02 load guard | V02b adds a load guard first: the bench refuses to judge above a load cap. Until then no revert on a red bench unless the load average was 4 or below. (team lead) | 2026-11-02 |
| V02 spread rule | Switch the D-1.35 gate to the baseline spread only (not the larger of baseline and candidate); V02b implements it and re-runs a red result once to confirm. (team lead) | 2026-11-02 |
| V02 bisect | NOT FOUND accepted (old 2-4x slowdown is machine noise). (team lead) | 2026-11-02 |
| F1 font | Inter ships as the wght-only file (opsz 14, matching Figma); overrides the opsz rule for F1 to F7. (team lead) | 2026-11-02 |
| F1 focus ring | 3 px gap as drawn in the Spec frame; masks SPEC-RING-light and SPEC-RING-dark approved. (team lead) | 2026-11-02 |
| F1 B6 | fixture-grep checks every value of 4 or more characters, decimals and percentages included; exact county names exempt only when they appear in the shipped map data file. (team lead) | 2026-11-02 |
| F1 notes 5 and 8 | Long labels wrap instead of ellipsis (WCAG 1.4.12). Missing glyphs U+2192, U+2197, U+2318, U+25B8 drawn with existing icons; no new font source. (team lead) | 2026-11-02 |
| context/ owner | F2 owns context/ (F1 is past its run cap). (team lead) | 2026-11-02 |
| V16 independent checks | WP1 and WP2 checked by the team lead's Claude Code lead session (Codex built both); WP2 bug fixed before commit: carry and loan closing taxes outside the margin multiplier k (D-1.17). (team lead) | 2026-11-02 |
| §4 item 7 (CI dependency gate) | APPROVED: the V03 CI dependency and licence audit job fails the build on high or critical findings and on unapproved licences; V03 WP3 upgrades the affected pins so main stays green, each exception with a written reason listed for team-lead approval. (from team lead message) | 2026-11-05 |
| A3 Alachua-local | APPROVED: Phase L on this machine is Alachua only for every session, real and synthetic (panel/run-2026-10-29-v3/AMENDMENT-A3-ALACHUA-LOCAL.md); statewide (V24-S, the V35 statewide run, SZ/v3-g, V33) moves to Phase S on the team lead's server; TL10 = Alachua only for V06; V22 pinned to Alachua roads + 805 m buffer; B2P_STATEWIDE=1 only on the server; engine, API and bench refuse other counties without it. (team lead) | 2026-11-06 |
| F1 icon guard | 2 more agent runs approved (builder + checker) to fix the icon anti-aliasing guard (runs on every icon case; lost/added ink check alpha >= 160 vs <= 32; ink_ratio 0.97..1.03; plants must go red). (team lead) | 2026-11-06 |
| F1 text width | Text-width tolerance, not an Inter 3.x build: text regions gated by geometry (width within the measured wght-only vs Figma delta, `estimate`), everything else at the normal cap with text and its edge strip masked; text raster without width change counts as text. (team lead) | 2026-11-06 |
| F1 other reds | Focus-ring corners fixed in code (::after ring, radius control+3, 3 px gap and ARCH-21 colours kept). Masked with reason and measured value: Figma export half-rows (dark stamps passed/proxy/estimate, spec-frame bottom), Figma dash raster on dashed stamps, icon-chart dark anti-aliasing 3.11%. (team lead) | 2026-11-06 |
| Project lead | APPROVED: a project-lead session (Shimberg_Competition/.claude/agents/project-lead.md) runs the build: watches all sessions every 30 min and on finish, corrects or stops sessions that break rules, approves up to +2 runs for a confirmed real bug, verifies finished sessions independently, and merges and pushes READY sessions to main after its gate (tests, lint, bench where engine, figma-diff where UI, CI green). Decisions answers, plan changes, downloads over 100 MB, non-Alachua data and provider changes stay with the team lead; the team lead starts every new session. (team lead) | 2026-11-06 |
| F1 run 7 extensions | ACCEPTED all four: per-icon ink baseline (`estimate`) with the 0.97 to 1.03 band; 8-connected ink-shape check (peak alpha >= 96, no ink > 32 under it); source marker without tabular-nums (Figma style); stamp icon translate(.25px,.25px) against Chromium whole-pixel snap. (team lead) | 2026-11-06 |
| F1 remaining reds | Ruled as proposed: ruling 3b extends to the light stamp set sheet half-rows; the icon anti-aliasing allowance extends to icons inside components (stamp--kind-proxy dark); mask the 2 source-marker light circle-edge pixels (16,12 and 16,13) with reason and measured value. (team lead) | 2026-11-06 |
| F1 extra runs | APPROVED +2 runs beyond the lead cap: one builder fixes BUG T (text colour unchecked under text masks) and applies the F1 rulings, then a different checker re-plants text colour, focus ring, icon set and text width. (team lead) | 2026-11-06 |
| V03 extra runs | APPROVED +2 runs (17, 18) beyond the lead cap for BUG-K: builder refuses any NC/ND token (noncommercial, noderivatives) in a licence text with any CC-family word, either order, never share-alike when one is present; a different checker re-tests with a broad generated grid. (team lead) | 2026-11-06 |
| F1 seal and icon baselines | ACCEPTED: seal disc translate(.5px,-.5px) to sit at Figma 15.5,23.5; per-entry ink_baseline (`estimate`) on 10 component icons, the 3 light-sheet half-row icons left to their stamp--kind cases. (team lead) | 2026-11-06 |
| F1 B6 layout exemption | APPROVED 2026-11-02, recorded 2026-11-06: fixture-grep (app/scripts/fixture-grep.mjs stripLayoutValues) drops the values of sizing declarations only (width, height, min and max sizes, flex-basis, line-height, text-size-adjust) before the grep. Known gap: a sizing value at the end of a JS object literal is stripped too. (team lead) | 2026-11-06 |
| F1 gate tightening | APPROVED +2 runs (11, 12). Ruling 2 narrowed: edge strips cover only the measured shift (not radius-wide, full-height); text runs also gated on x and y position (text masks no longer hide a moved run). Gate must also catch: a hidden focus ring (visibility, opacity, display) on the production ring (tokens.css), corner-radius and edge errors on large components (per-region or edge check, not only framePct), component growth (no clip to Figma width), and figma-diff runs `pnpm fixtures:design` first. A different checker re-plants the lead checker's 14 plants; all must go red. (team lead) | 2026-11-06 |
| V03 licence allow-list | APPROVED +2 runs (19, 20). WP1 licence classifier switches from a restriction block-list to a reviewed allow-list: a licence is permissive or share-alike only when its normalised text exactly matches a reviewed list (SPDX ids such as CC-BY-4.0, CC-BY-SA-4.0, CC0-1.0, ODbL-1.0 and their known spellings); every other text is unclassified and fails closed (free path or team-lead review). Builder run 19, a different checker run 20; runs 13, 16, 18 grids must show 0 bad. (team lead) | 2026-11-06 |
| Caveman style | All session reports, STATUS notes, new-session prompts and messages to the lead use caveman style (terse, all technical facts, commands and numbers exact). Questions to the team lead stay full sentences. (team lead) | 2026-11-06 |
| V03 WP3 carry | APPROVED: V03 WP3 (CI dependency and licence audit job, §4 item 7, pin upgrades incl. the critical Dependabot alert) carries to V03c, next high-priority session. V03 merges with WP1 and WP2. (team lead) | 2026-11-07 |
| V03 reviewed layer licences | APPROVED as reviewed: bebr-projections fetch-only; construction-cost-bps, counties-census, places-census, permits-bps, rents-hud permissive; millage-dor, nal-dor, parcels-fgio, zoning-proxy, zoning-verified public-record. transit-gtfs is fetch-only (lock-only, not shipped) until its current licence is confirmed (D-2.3). (team lead) | 2026-11-07 |
| F1 final runs | APPROVED +2 final runs (13, 14): run 13 fixes run 12 bugs 1-3 structurally (each border and stroke colour checked against its own Figma node instead of masking edge strips; per-frame tile or edge check with per-frame baselines; seal padding so text dx is 0). Run 14, a different checker, re-plants. Then F1 merges; further LOW holes go to F2 as CARRYOVER, not more F1 runs. (team lead) | 2026-11-07 |
| F1 run 11 tolerances | ACCEPTED: text dx/dy offsets (`estimate`), tile_baselines margin 1, strip arc rows ceil(abs(delta))+12, overflow allowances, stamp box = Figma PNG size - 0.5 px. Every lead and checker plant must still go red with them. (team lead) | 2026-11-07 |
| TL3 | YES: the S08 lead was messaged that compiler/provider.py:261 moves onto transport.Guard, host allowlist and recordings unchanged; V05b may move the provider. (team lead) | 2026-11-07 |
| F1 frame tiles | ACCEPTED: frame tile check baselines 1.38 and 1.51 (`estimate`, margin 1) and the focus-ring corner-arc mask for that check only. Light ring-corner check stays a LOW CARRYOVER to F2. (team lead) | 2026-11-07 |
| V06 geo boundaries (A3 exception) | APPROVED: V06 may fetch Census boundary outlines on this Mac: cb_2025_us_county_500k (display), cb_2025_12_sldl_500k and cb_2025_12_sldu_500k (display), tl_2025 county file (point join only); each file under 100 MB, sha in data.lock, fetched through Guard. Only names and codes are kept; no parcels or other model data outside Alachua (A3 otherwise unchanged). (team lead) | 2026-11-07 |
| V06 L-2 parcels_per_chunk | REMOVE from run inputs: chunk size never changes outputs (byte-identical at every chunk size), so it must not change the assumptions hash; runs made before V06 keep reproducing. No version bump. (team lead) | 2026-11-07 |
| V06 L-1 chunk size | LOWER the configured parcels per chunk from 496,167 to about 436,000 (`estimate`), sized with the measured fixed memory 0.42 to 0.46 GB under the 8 GB cap; real 250k+ memory test stays Phase S. (team lead) | 2026-11-07 |
| V06 point rule | KEEP "centroid if inside the parcel, else point-on-surface"; no parcel point moves. Recorded as a D-2.1 clarification (design text said plain point-on-surface). (team lead) | 2026-11-07 |
| V06 order and parcel count | ACCEPTED: new tie order for equal-distance neighbours and new parcel row order. TEAM NOTE: local Alachua parcel file has 107,934 distinct ids (D-2.1 text says 108,938; older code gives the same 107,934, so the file version differs). (team lead) | 2026-11-07 |
| V04 comparator scope | ACCEPTED: comparator LOWs L1 (today block in a tied scenario), L2 (identity keys in tied rows), L3 (tie covers its scenario/county) go to V09 (schema). The 247 exact option ties stay listed in full in the manifest (about 45 KB). The near-tie window stays recorded in run.json and out of run_hash. (team lead) | 2026-11-07 |
| V09 types target | APPROVED: the `types` target switches from openapi to figure.v1.json (ARCH §6 item 5, ARCH-17): pydantic Figure -> `b2p schemas export` -> figure.v1.json -> figure.ts (sole TS source of the Figure type) + build-time ajv standalone validator; openapi types.ts stays for API routes only, and the openapi Figure component is a `$ref` to figure.v1.json with an equality test. (team lead delegated to the project lead: "whatever is your best", 2026-11-07) | 2026-11-07 |
| V09 recording key (D-4.3) | APPROVED as designed: recording key v2 = sha256 of key_version "2", host, model id, sampling parameters, prompt_version, clause id and text, system/user/response_format sha; run.json records host and model; old recordings re-recorded per D-4.3. The team lead tells the S08 lead before V09 merges. (team lead delegated to the project lead, 2026-11-07) | 2026-11-07 |
| V11a licence classes | APPROVED: (a) zoning proxy re-sourced to UF GeoPlan Future_Land_Use MapServer (keyless, FGDL metadata "Use constraints: None") = attribution; (b) hand-built zoning-rules table (jurisdiction x district dimensions, ADU status, parking minimums, section cites; values from public ordinances, Municode text not shipped) = public-record; (c) intercity GTFS (FlixBus/Greyhound, Megabus, Groome), no licence found = fetch-only (lock only, never shipped). Each text's sha256 goes into manifests._REVIEWED_ROWS at the V11a gate. (team lead) | 2026-11-07 |
| RTS GTFS licence | KEEP fetch-only: the 2022 portal says Public Domain but go-rts.com terms forbid re-use; the stricter term wins until RTS confirms re-use in writing. Alachua runs use no RTS bus headways in outputs. (team lead) | 2026-11-07 |
| V07 TIGER districts (A3 exception) | APPROVED: V07 may fetch tl_2025_12_sldl.zip (2,332,116 B) and tl_2025_12_sldu.zip (1,301,645 B) from www2.census.gov TIGER2025 for the parcel-to-district point join only (D-3.7, ARCH-8): through Guard, sha in data.lock, licence class as the geo-cb rows, never drawn, raw zip deleted after build, only GEOID, name and code kept. No other non-Alachua data. (team lead) | 2026-11-07 |
| V11a zoning values check | CARRYOVER: no zoning value was re-opened in V11a (Municode, CivicPlus and municipalcodeonline block scripts); values rest on the prep reading in the team lead's Chrome (2026-11-05/06) and match it 1,026 of 1,026. Before any page shows tier z/p claims (V29), the team lead spot-checks 20 random zoning-rules rows in a browser. (team lead) | 2026-11-07 |
| V11a source and lock rows | ACCEPTED: zoning-rules source_url names layers/zoning-rules/rules.yaml plus the jurisdiction list (new lock row); committed Alachua layer rows in data.lock are wanted (the widened V06 lock test stays). (team lead) | 2026-11-07 |
| V07 districts | APPROVED: districts use the 2022 plan through TIGER 2025 sldl/sldu (D-3.7 N6). (team lead) | 2026-11-07 |
| V08 child env (ARCH-16 amended) | APPROVED: run, seed-store and live-worker children get the base 6 plus the non-secret engine settings B2P_STATE, B2P_DATA_LOCK, B2P_DUCKDB_MEMORY_LIMIT, B2P_DUCKDB_THREADS, B2P_PARCELS_PER_CHUNK, B2P_WORKSPACE when the API has them; ingest child stays base 6; never B2P_LLM_*, proxy or CA variables, keys or tokens. (team lead) | 2026-11-07 |
| V08 run-job wall | ACCEPTED: about +0.6 s per run job from engine import in the ARCH-16 run child is the lane cost; a pre-imported standby child is CARRYOVER -> V25. (team lead) | 2026-11-07 |
| V08 D-2.5 memory sum | DEFERRED: largest chunk + API + margin = 8.27e9 B exceeds the 8 GB sum; chunk sizing unchanged; decide after the B10 footprint measure on a full 434k chunk (V25 or Phase S). (team lead) | 2026-11-07 |
| V12 rents-acs licence | APPROVED: rents-acs (ACS 2020-2024 B25031/B25111, Alachua row only, through Guard) gets licence class permissive, same Census basis as construction-cost-bps, census.gov cited. (team lead) | 2026-11-07 |
| V12 zoning keys B1 | OPTION A: max_units_by_right, lot_coverage_max, approval_by_right stay NOT FOUND (not_found_as_missing_input true, no estimate defaults); real Alachua options are missing_inputs until follow-up V11c researches the 3 fields per district with citations. (team lead) | 2026-11-07 |
| V12 utility-conditional values | TWO ARMS: served and unserved values both computed (utility_arm in run identity, not drawn); served is the headline, labelled utility-conditional, until a cited water/sewer service layer exists; owner/option conditions never set today's value. (team lead) | 2026-11-07 |
| CI Actions minutes | APPROVED (team lead 2026-11-08: stay under the free 2,000 min, shared with other projects): ci.yml on main pushes only (no pull_request), skips docs/reports-only commits; gitleaks.yml every main push (never filtered or cancelled); fingerprint.yml (ARCH-5 macOS/ubuntu) weekly + manual; codeql weekly + manual; sbom only on lock changes; Dependabot version PRs off (alerts stay on). The project lead pushes main only when something online needs it (cloud session, other machine or session sync, a needed Linux CI check), batching merges and STATUS rows locally until then. (team lead) | 2026-11-08 |
| V09 later-field owners | ACCEPTED: run_id, fips, number, range -> F2/F5 alias the tags to Figure keys (run_hash, county_fips, median, p10/p90); clause_text -> V30 (with V28 WP3); county, date -> V28. (team lead) | 2026-11-07 |
| V09 re-plant | ALLOWED: the 4 hand-written synthetic hallucination recordings re-planted under key v2 (produced_by unchanged); compiler-accuracy refreshed. (team lead) | 2026-11-07 |
| V09 S08 lead note | SENT by the team lead before merge (recording key v2, host/model target check, 104 recordings rekeyed; provider unchanged). (team lead) | 2026-11-08 |
