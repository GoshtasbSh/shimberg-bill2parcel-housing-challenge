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
| F5 | IN-PROGRESS | docs/reports/v2/session-F5.md | pending | 2026-11-08 |
| F5 | BLOCKED | docs/reports/v2/session-F5.md | pending (gate red pixel gate on cloud Linux: render.ts:68 harness bug, no W-frame text-width setup, 16 PENDING masks incl. w6 25.62% over 5% cap; all other gates green, 6 of 8 runs used) | 2026-11-09 |
| F2 | IN-PROGRESS | docs/reports/v2/session-F2.md | pending | 2026-11-08 |
| F2 | BLOCKED | docs/reports/v2/session-F2.md | pending (pixel gate red on 7 frames, harness-class only; team lead rulings + macOS merge check needed; make test lint green apart from the 6 cloud-only pytest) | 2026-11-09 |
| V22 | READY | docs/reports/v2/session-V22.md | pending (judged bench not run: load 5.54; merge step: fetch roads-tiger + transit-ntad into main data) | 2026-11-08 |
| V22 | READY | docs/reports/v2/session-V22.md | pending (fix round 1 done: G86 opt-in, 0 change, bench case alachua_walknet, fragment snap; judged bench owed) | 2026-11-08 |
| V11b | IN-PROGRESS | docs/reports/v2/session-V11b.md | pending | 2026-11-09 |
| V11b | READY | docs/reports/v2/session-V11b.md | pending (WP1+WP2 checker PASS, 1 fix round; make test lint green 4591; bench not judged load 4.67; TL items: 2014F 679 MB, origin-2024 millage as-of; merge step fetch 3 layers) | 2026-11-09 |
| F1 | MERGED | docs/reports/v2/session-F1.md | bc2b9ed (f6c6521); restated by the lead 2026-11-08 so the figma gate scope (scope.ts parseStatus reads only this section) counts F1 as merged | 2026-11-08 |
| F2 | MERGED | docs/reports/v2/session-F2.md | 5aa33bd local, not pushed (Actions off); gate details in the F2 MERGED row under Decisions | 2026-11-08 |
| F5 | READY | docs/reports/v2/session-F5.md | pending (F5r local macOS: figma-diff F5 18/20, w6 light 3.94 % / dark 4.33 % CARRYOVER -> F6; F2 14/14 exit 0; make test lint exit 0; first route JS 91160 B gz (cap 92160, recorded 91550) after lead ruling j: RefusalPage and FixtureSource lazy; 5 of 7 runs) | 2026-11-09 |
| V11b | READY | docs/reports/v2/session-V11b.md | pending (lead items done: merged local main 50a3318, V11b licence tuples + test; make test lint green 4607; judged pbf bench and merge step with the lead) | 2026-11-09 |
| V11b | READY | docs/reports/v2/session-V11b.md | pending (lead gate fix B3: Data Book as-of per sheet, portal date for sheets without a line; Statistician re-check PASS; make test lint green 4614; new TL item 10: origins 2023/2025 now refused per sheet) | 2026-11-09 |
| V11b | MERGED | docs/reports/v2/session-V11b.md | 70ec743 local, not pushed (Actions off); merge step cc65596; details in the V11b MERGED row under Decisions | 2026-11-09 |
| F5 | MERGED | docs/reports/v2/session-F5.md | fe2360c local, not pushed (Actions off); w6 light/dark red = F6 carryover; details in the F5 MERGED row under Decisions | 2026-11-09 |
| V14a | MERGED | docs/reports/v2/session-V14a.md | 30d0319 local, not pushed (Actions off); details in the V14a MERGED row under Decisions | 2026-11-09 |
| F3 | IN-PROGRESS | docs/reports/v2/session-F3.md | pending | 2026-11-09 |
| V14b | IN-PROGRESS | docs/reports/v2/session-V14b.md | pending | 2026-11-09 |
| V14b | READY | docs/reports/v2/session-V14b.md | pending (WP1 7b7ecb1 Model QA PASS, WP2 f20f11c Reality Checker PASS, 0 bugs; make test lint exit 0, pytest 4732; bench not judged load 7.33, judged bench at merge; merge step: fetch nfip-policies + oir-premiums --counties 11, verify, build-store, notice --check) | 2026-11-09 |
| V15 | MERGED | docs/reports/v2/session-V15.md | 0daf28c local, not pushed (Actions off); H.15, NFIP, ACS 2018-2020 carried to V19; details in the V15 MERGED row under Decisions | 2026-11-09 |
| V15 | IN-PROGRESS | docs/reports/v2/session-V15.md | pending | 2026-11-09 |
| V15 | CARRYOVER | docs/reports/v2/session-V15.md | pending (WP1+WP2 checker PASS after 1 fix round each; make test lint exit 0, pytest 4717; H.15, NFIP, ACS 2018-2020 vintages -> V19; 16 TL items; merge step fetch parcels-mapdata-dor + census-vintages) | 2026-11-09 |
| V15 | READY | docs/reports/v2/session-V15.md | pending (round 2: D-1.8 missing-input label fixed, rescale over rolled-back matched set, BPS 11-month t-1 (2019-2021 no Alachua line), nal-prior-dor 2023F Alachua layer, rule-file versions incl. sb962; round-2 Statistician PASS; make test lint green on scratch data, pytest 4739; H.15, NFIP, ACS 2018-2020 -> V19) | 2026-11-09 |
| V15 | READY | docs/reports/v2/session-V15.md | pending (round 3: origins 2020-2022 annual t-1 BPS labelled later, 2023-2025 11-month; rollback cutoff ACT_YR_BLT >= t-1, agreement with 2023F 98.72%, rolled back 1.94-3.43% of matched; V16 note in NEXT; make test lint on scratch data) | 2026-11-09 |
| F3 | READY | docs/reports/v2/session-F3.md | pending (WP1-WP3 + GA/AL band + harness H1-H4; final Reality Checker PASS; figma-diff 439 passed, only w6 (F6) red; make lint exit 0; make test green except 1 test_datalock failure inherited from main (V15 census-vintages rows); merge step `make geo-context`) | 2026-11-09 |
| V05a | MERGED | docs/reports/v2/session-V05a.md | 4555415 (local; re-stated: a later READY row had hidden the 2026-11-07 MERGED row) | 2026-11-10 |
| V05b | MERGED | docs/reports/v2/session-V05b.md | dc3c8f2 (local) | 2026-11-10 |
| V22 | MERGED | docs/reports/v2/session-V22.md | 6a99586 (local) | 2026-11-10 |
| V15 | MERGED | docs/reports/v2/session-V15.md | 0daf28c (local) | 2026-11-10 |
| F3 | MERGED | docs/reports/v2/session-F3.md | 37ad002 (local) | 2026-11-10 |
| V17 | IN-PROGRESS | docs/reports/v2/session-V17.md | merged: pending | 2026-11-10 |
| V17 | BLOCKED | docs/reports/v2/session-V17.md | merged: pending | 2026-11-10 |
| V13 | MERGED | docs/reports/v2/session-V13.md | e4e5876 (local) | 2026-11-08 |
| V14b | BLOCKED | docs/reports/v2/session-V14b.md | merged: pending (Decisions 'V14b bench') | 2026-11-10 |
| V17 | IN-PROGRESS | docs/reports/v2/session-V17.md | merged: pending (early start; WP1 BUILT, checker pending; gate pending V14b MERGED) | 2026-11-11 |
| V17 | IN-PROGRESS | docs/reports/v2/session-V17.md | merged: pending (early start; WP3 BUILT bd718c3, checker pending; gate pending V14b MERGED) | 2026-11-14 |
| V14b | MERGED | docs/reports/v2/session-V14b.md | 311aac7 (local) | 2026-11-15 |
| FU1 | IN-PROGRESS | docs/reports/v2/session-FU1.md | merged: pending | 2026-11-14 |
| FU1 | READY | docs/reports/v2/session-FU1.md | merged: pending | 2026-11-14 |
| F4 | IN-PROGRESS | — | merged: pending | 2026-11-10 |
| V05c | IN-PROGRESS | docs/reports/v2/session-V05c.md | pending | 2026-11-09 |
| V10 | IN-PROGRESS | docs/reports/v2/session-V10.md | merged: pending | 2026-11-11 |
| V10 | READY | docs/reports/v2/session-V10.md | merged: pending | 2026-11-14 |
| F4 | MERGED | docs/reports/v2/session-F4.md | 4a27ac8 (local; gate pass 2 gate/F4 0b2d79f: 74 non-w6 frames green, every F4 frame green, worst m6 0.27%; red only w6 light/dark (F6) and links-d1 m1 (F7 harness), both identical on main d97f05e and named known in "F4 masks"; pytest timing tests flaky at load 50, pass alone) | 2026-11-14 |
| V05c | MERGED | docs/reports/v2/session-V05c.md | c01bd89 (local; CARRYOVER WP3 + 5 security LOWs -> V05d, parcel summaries -> V28b; gate pass 2 gate/V05c 5d431cd READY; security review no real bug, 28 bypass probes refused) | 2026-11-14 |
