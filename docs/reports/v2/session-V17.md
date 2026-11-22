# Session V17 report: hazard evaluator and atom count

This report covers session V17 (RUNBOOK-v2 B7a-1 + ARCH-10 count + ARCH-11 inspector, Lane E). It is an early start: V14b is not MERGED yet, so the gate waits for it. WP1 (the evaluator and the method registry) is built and waits for its checker; WP2 and WP3 have not started.

Start: 2026-11-11 01:58 EST. Branch v3/V17 at 75b10a5 (main c361fd9 and v3/V14b merged in). Builder: Claude Code session (role Software Architect). No checker subagent was run (team lead instruction): a separate Codex thread checks each WP.

## BENCH BUDGET (declared before any change)

- WP1 adds new modules only (`engine/b2p/hazard.py`, `engine/b2p/methods.py`) and moves `resolve_methods` out of `runhash.py`. No stage of the existing run path (`simulate`, `histograms`, `pipeline`) is edited, so every existing `make bench` stage must stay within noise of bench/baseline.json (budget +0%, judged at the gate).
- New case `hazard_evaluate` (synthetic, 8,192 atoms x 6 option slots x 1,024 draws): no baseline exists; its first judged value becomes the baseline. The session gate (sim wall <= +15% of the re-baselined total) is judged at the gate when load < 4.
- The Mac was loaded for the whole WP (load 36 to 85). No bench was judged.

## WP1 BUILT

State: WP1 BUILT, waiting for the checker (Model QA Specialist role: brute vs atom 1e-12; band == V16 oracle within the committed tolerances; A2 gate items).

### What was built

- `engine/b2p/methods.py` (new, A2-M1, A2-M9, A2-M14): the closed static registry slot -> method id -> MethodSpec (id, semver, citation ids or the label "design choice, no published source", vectorised contract, formula, monotone_in_z, needs_refit, Sobol columns, test ids, bench row, plain gloss, callable). Slots: `option_rule` (`max_g` default; `max_units` kept as the V04 id of the older option choice, no hazard callable) and `demand_ceiling` (`bebr_identity` default; `none`, design-choice label). No entry points, no dynamic import, no evaluation of text. An unknown slot, id or version is refused. `check_registry` runs at import and refuses a missing citation row and every retired formula of the A2-M14 deny-list. It replaces the V04 provisional resolver: `resolve_methods` now lives here (re-exported by `runhash.py`), same ids, version `1.0.0` in place of `0.1.0-provisional`.
- `engine/b2p/hazard.py` (new, ARCH-11): `evaluate(atoms, U, overrides, ceiling=, methods=)` is the one hazard path. Per atom and draw: margin g per option slot, the option rule (max-g per draw, ties to the first slot), P = logistic(alpha[county, class] + shock + beta x g), five-year units = units x (1 - (1 - P)^5), an ADU class that competes with redevelopment on the same lot (D-1.41) and never enters the BPS sum, and the demand ceiling on the five-year sum (D-1.14). The callables are looked up once, before the 4,096-atom block loop; no atom or draw branches on the method. Also `margins` (g per draw, atom and slot, for the inspector and tests), `group_atoms` (exact merge of identical lots), `Draws.from_frame` (reads a DrawFrame and a run's FinanceTerms) and `Overrides` (cost scale, rent scale, fee per unit x fee multiplier, D-3.2).
- `engine/b2p/runhash.py`: the provisional resolver and `METHODS_VERSION` removed; imports `SLOTS` and `resolve_methods` from `methods.py`.
- `bench/cases/hazard.py` and the `hazard_evaluate` case in `bench/cases/__init__.py` (stages `evaluate` and `evaluate mnl`; metrics atoms, draws, ns per option-draw, settled share 0).
- Tests: `engine/tests/test_methods.py` (45 tests), `engine/tests/test_hazard.py` (25 tests), `engine/tests/test_runhash.py` (ids read from the registry), `bench/tests/test_cases.py` (case name).

### Decisions taken with the team lead in this session (2026-11-11)

1. Margin g. The plan files disagreed: 06-DESIGN D-1.1 and the V16 oracle use (RLV - acquisition) / total cost; AMENDMENT-A1 A1-5a row 2 replaces it with RLV / acquisition - 1 and A2-M14 puts the old form on the deny-list. Team lead answer: **g = RLV / acquisition - 1**. The engine computes it as (RLV - acquisition) / acquisition from `histograms.financed_g` (the one financed expression of the engine); acquisition is the pro forma floor (`FIN_COLUMNS` "floor").
2. ADU margin. An ADU has acquisition 0, so RLV / acquisition - 1 is undefined. Team lead answer: **g_ADU = RLV / total ADU cost**, labelled "design choice, no published source", `estimate` (`hazard.ADU_MARGIN_LABEL`).

### Evidence (commands run in this session, exit codes)

- `uv run pytest -q engine/tests/test_hazard.py engine/tests/test_methods.py bench/tests/test_cases.py -W error`: exit 0, `78 passed in 4.37s`.
- `uv run pytest -q engine/tests/test_runhash.py engine/tests/test_methods.py engine/tests/test_hazard.py engine/tests/test_figure.py engine/tests/test_manifests.py`: exit 0, `136 passed in 39.95s` (before the speed pass; the first three files were rerun after it, above and in the full run below).
- Full `uv run pytest -q -rs` on the WP1 tree, run 1 (02:25 to 02:54 EST, load 306 at start): exit 1, `1 failed, 4891 passed, 2 skipped`; the failure is `test_a_single_line_of_a_million_spaces_and_tabs_is_ingested_in_under_a_second` (a 1.0 s wall-clock limit); alone: `1 passed`. Run 2 (inside `make test lint`, 02:56 to 03:15 EST, load 5 rising to 76): exit 1, `1 failed, 4891 passed, 2 skipped`; the failure is `test_locked_publishers_never_lose_a_pin_under_gc` (counts passes in a time window, `assert 4 > 5`); alone: `1 passed, 61 deselected`. Both are flaky under load (a pass alone at load above 8), neither touches WP1 code, and each of the 4,892 tests passed in at least one of the two runs.
- `make test lint` as one command never reached exit 0 in this session: make stops at the first red step. The steps after pytest were run one by one: `pnpm -C app test` exit 1 (see APP FEATURE GATE below), `pnpm -C app e2e` exit 0 (`140 passed, 44 skipped`), `make lint` exit 0 (`All checks passed!`, `483 files already formatted`, `Success: no issues found in 110 source files`, `lint-hex: ok`).
- `uv run ruff check .` on the changed folders: `All checks passed!`; `uv run ruff format --check .`: `482 files already formatted` (before bench/cases/hazard.py; that file formatted alone: `1 file left unchanged`); `uv run mypy engine api tools bench`: `Success: no issues found in 110 source files`; `uv run python -I tools/import_lint.py` and `tools/call_lint.py`: exit 0, no output.
- Mutation checks (each change made, tests run, change reverted; `grep` confirmed the revert): five-year exponent 5 -> 4: `7 failed, 18 passed`; acquisition x 1.0000001 in g: `6 failed, 19 passed`.

### Gate items, test by test

| Gate item | Test | Result |
|---|---|---|
| brute vs atom 1e-12 (ARCH-11) | `test_atoms_match_brute_force_per_parcel` (240 lots, 3 slots, ADU, 4 rows, 2 counties, 23 draws; plain-float per-parcel loop vs parcel-level and merged atoms) | pass |
| band == V16 oracle within committed tolerances | `test_golden_synthetic_fixture_of_the_v16_oracle`, `test_max_g_matches_the_v16_oracle` (60 lots x 7 draws, ties, +/-inf alpha, beta 0), `test_bill_minus_today_on_the_same_draws`, `test_demand_ceiling_caps_the_sum`; tolerances read from oracle/tolerances.yaml | pass |
| g = RLV / acquisition - 1 | `test_margin_is_rlv_over_acquisition_minus_one_on_the_oracle_pro_forma` (RLV from the oracle's pro_forma; also asserts g is not the retired form) | pass |
| option rule: argmax, ties, class alpha | `test_ties_go_to_the_first_slot_and_its_class_alpha`, `test_an_invalid_slot_never_wins`, `test_a_lot_with_no_valid_option_adds_nothing` | pass |
| 5-year: P = 0 -> 0, P = 1 -> units | `test_five_year_transform_endpoints` | pass |
| ADU: own class, excluded from BPS sum, P_r = 1 -> 0, P_r = 0 -> 1 - (1 - P_a)^5 | `test_adu_is_its_own_class_and_competes_with_redevelopment` | pass |
| slider == job (D-4.5), fee through total cost (D-3.2) | `test_overrides_match_brute_force_and_a_rebuilt_job` (byte-equal to rebuilt atoms) | pass |
| same inputs -> same bytes; draw-tile size never changes a byte | `test_same_bytes_at_any_draw_tile_and_on_a_rerun` | pass |
| A2: default path byte-identical to the direct call | `test_default_path_is_byte_identical_to_the_direct_call` | pass |
| A2: unknown id or version refused | `test_unknown_id_version_or_slot_is_refused`, `test_a_map_lacking_a_slot_is_refused`, `test_an_unknown_method_is_refused_before_any_atom_is_read` | pass |
| A2: citation row or design-choice label on every entry | `test_every_entry_has_citation_rows_or_the_design_choice_label`, `test_a_citation_id_without_a_row_is_refused`, `test_an_empty_citation_is_refused` | pass |
| A2-M14 deny-list, a planted entry for each | `test_deny_list_refuses_a_planted_retired_formula` (13 planted entries x cited and design-choice label = 26 cases: old g by id, callable name and formula; take_up_rate_*; veto; 55-60% carry balance) | pass |
| A2: no entry_points, importlib or eval; registry read-only | `test_registry_is_closed_and_static` | pass |
| A2-M10 MNL vs oracle 1e-12 | `test_mnl_matches_the_v16_oracle` (golden_mnl.json and 40 lots x 5 draws) | pass |

### APP FEATURE GATE (open, needs a team lead decision)

`app/src/content/features.ts` (session F2) turns page claims on at build time when a file exists: `how_model_equations` checks `engine/b2p/hazard.py` and `how_methods_registry` checks `engine/b2p/methods.py`, both marked session V17. WP1 creates both files, so both flags flip to true, and three app unit tests that assert the state before V17 now fail every time:

- `src/content/features-dist.test.ts` "with every feature check true ...": line 92 expects the heading "The model in five equations, and the check it has not passed yet" to be absent from the production bundle.
- `src/content/features-dist.test.ts` "lists every unbuilt id under NOT DONE ...": line 119, the NOT DONE list no longer equals the unbuilt ids.
- `src/pages/public/pages.test.tsx` "D6 How it works (production copy)": expects no "five equations", no "Methods registry" and the line "how_model_equations (V17)" under NOT DONE.

Proof it is these two files and nothing else: with `hazard.py` and `methods.py` moved aside, `pnpm -C app exec vitest run` on the four affected files gave `2 failed | 67 passed`, the two being workbench tests (`review-page`, `run-pages`) that pass when run alone (`32 passed`; `24 passed` twice), so they are load flakes. With the files in place, the three tests above fail on every run. `pnpm -C app test` in full: `6 failed | 739 passed | 18 skipped` at load 20 to 56 (the three above plus load flakes).

The How it works page has no real source for the equations or the registry rows outside the Figma mode (`HowItWorks.tsx` lists them as missing), so the claim is not built on the app side yet. I did not edit app code or app tests: this crosses into the UI lane and its design rules. See FOR THE TEAM LEAD item 0.

### MNL (A2-M10) status

`option_rule=mnl` is NOT registered. Gate 1 (oracle at 1e-12): met. Gate 2 (monotonicity): declared `monotone_in_z = false`, so its atoms would go to the dense path (V18). Gate 3 (bench within budget): not judged (load 36 to 85). Its alphas also need the A2-M6 refit (V20). So, as A2-M10 says, the comparison is evidence only for now. `methods.MNL_CANDIDATE` holds the ready spec; registering it is one line once gate 3 is judged. The D-1.41 ADU rule restated for MNL: ADUs accrue only on lots not redeveloped in five years, units = (1 - (1 - P_a)^5) x q^5, q the annual no-development mass (the V16 oracle's convention).

## WP3 SCOPE ADDED (lead decision, STATUS Decisions "V17 app feature gate", main 6f7e9ba, 2026-11-11)

Option (a). WP3 also builds the real How it works sources for `how_model_equations` (equations from `hazard.py`) and `how_methods_registry` (rows from the `methods.py` registry), cited, no invented values, and updates the three app unit tests named under APP FEATURE GATE. The checks in `app/src/content/features.ts` stay unchanged. `make test lint` must be green at the end of WP3. Until then the three app tests stay red on this branch.

## DONE

WP1 only (see WP1 BUILT). Files:

- new: `engine/b2p/hazard.py`, `engine/b2p/methods.py`, `engine/tests/test_hazard.py`, `engine/tests/test_methods.py`, `bench/cases/hazard.py`
- changed: `engine/b2p/runhash.py`, `engine/tests/test_runhash.py`, `bench/cases/__init__.py`, `bench/tests/test_cases.py`, this report, `docs/reports/v2/V17-checkpoint.md`, `docs/reports/v2/STATUS.md` (one Sessions row)

## NOT DONE

- WP2 (atom count on the full key, cap decision, protocol.yaml axes, dims, methods_default): not started, waits for "GO WP2".
- WP3 (inspector on evaluate, retire p_profit): not started.
- The run path still uses break-even feasibility and take-up. `simulate.py`, `histograms.py` and `proforma.py` are not edited in WP1. Reason: alpha and beta are planted until V20, RUNBOOK V21 ("switch the engine to fitted parameters, retire take-up/veto") owns the switch, and a run on planted parameters would print numbers that are not real. The atoms `hazard.evaluate` reads (every option of a lot, not one chosen at defaults) are built from run files in WP2 (atom key) and V18 WP3 (pattern key). See FOR THE TEAM LEAD item 3.
- Settle (ARCH-12) is V18; every atom is read densely here, settled share 0.
- Judged bench: not run (load). Owed at the gate.
- `make test lint` is not green: three app unit tests fail because of the app feature gate (WP1 BUILT, APP FEATURE GATE). Not fixed here; team lead decision.

## BUGS

None found in existing code. One defect of my own caught by the tests before any commit: the deny-list pattern for `old_g` missed a callable named `_old_g` (word boundary next to an underscore); fixed in `methods._DENY`, covered by `test_deny_list_refuses_a_planted_retired_formula[cited-change2]`.

## BENCH

Not judged. Builder timings of `uv run python -I bench/cases/hazard.py` (synthetic, 8,192 atoms x 6 slots x 1,024 draws, one run each, Apple Silicon Mac under Proxima load):

| when | `uptime` load (1 min) before -> after | evaluate | evaluate mnl |
|---|---|---|---|
| first build | 62.25 -> 53.75 | 19.37 s | 25.14 s |
| after the speed pass | 35.70 -> 54.15 | 18.50 s | 40.53 s |

The speed pass (alpha gathered for the picked option only, parcels folded into units once per block, five-year probability as a polynomial without log1p and expm1, invalid slots masked in place) cannot be judged from these two runs: the load moved more than the code. Both values go to the gate as "not judged". Existing stages: no code of theirs changed.

## NUMBERS

- Synthetic only. No real-data number was produced in WP1. The atom count (WP2) is not measured yet.
- hazard_evaluate (synthetic, fixed seeds 17 and 18): mean five-year units over draws 1,554,366.428692 (max_g) and 1,685,072.223538 (MNL candidate, same planted alphas, not refitted); the first value was the same to six decimals before and after the speed pass.

## CHECKS

### early STEP 0

`make test lint` on v3/V17, started 01:58 EST at 75b10a5 with the scratch exports and a fresh `uv run b2p data notice` (exit 0). Load 49 at start, peak above 85, 17 at the end (02:51 EST). Result: exit 2. Tail:

```
SKIPPED [1] engine/tests/test_parcels_chunks.py:293: set B2P_REAL_ALACHUA_GDB to the real Parcels.gdb
SKIPPED [1] api/tests/test_memcap.py:112: RLIMIT_AS is a Linux path (CI); macOS refuses setrlimit(RLIMIT_AS)
13 failed, 4809 passed, 2 skipped, 2 warnings in 3061.33s (0:51:01)
make: *** [test] Error 1
make test lint exit 2
```

This run is not clean evidence, and that is my error: I started WP1 edits in the same worktree while it ran. The 13 failures:

- 2 caused by my edits during the run: `test_treehash.py::test_package_accessor_is_computed_once_and_matches_the_source` and `api/tests/test_runs.py::test_a_run_job_in_a_child_process_gives_the_same_run_and_steps_as_in_process` (the package tree hash changed between two reads when files were added).
- 11 timing tests under load: `test_compiler_ingest_limits.py` (OCR fallback, 1 test), `test_layer_millage_fonts.py` (1), `test_licence_classes.py` (9 linear-time cases, e.g. `assert 0.0809 < 0.05`).

Rerun of those five files alone at load 6 to 9: `uv run pytest -q engine/tests/test_compiler_ingest_limits.py engine/tests/test_layer_millage_fonts.py engine/tests/test_licence_classes.py engine/tests/test_treehash.py api/tests/test_runs.py`: exit 0, `621 passed`. By the part D rule (a pass alone under load above 8 is flaky) these are flaky, not red, so I went on. A clean base-tree `make test lint` was not obtained; the two later full pytest runs were on the WP1 tree (see WP1 BUILT, Evidence). The checker or the gate should run `make test lint` at load below 8.

### final STEP 0

Run 2026-11-15 on the project lead's GO (V14b MERGED on main 311aac7, merge step e9c7bf7, main HEAD 329e92d). Load 9 to 440 (other projects); no bench judged.

- `git merge main` into v3/V17: clean, no conflict (STATUS.md merged without conflict, both sides' rows kept), merge commit 53516b1.
- Scratch exports B2P_DATA_DIR, B2P_DATA_LOCK, B2P_FGIO_GDB = ROOT/worktrees/V17-scratch/... `uv run b2p data fetch nfip-policies --counties 11`: exit 0, `fetched nfip-policies: partial, 1 of 67 counties (11), 2,358 rows, snapshot 2026-09-01`. `uv run b2p data fetch oir-premiums --counties 11`: exit 0, `fetched oir-premiums: partial, 1 of 67 counties (11), 1 rows, snapshot 2026-03-31`. Scratch only. `uv run b2p data notice`: exit 0.
- `make test lint` (logs in ROOT/worktrees/V17-scratch/final-make.log), exit 2, tail:

```
5695 passed, 2 skipped, 2 warnings in 1416.65s (0:23:36)
pnpm -C app test
 Test Files  3 failed | 54 passed (57)
      Tests  5 failed | 760 passed | 20 skipped (785)
make: *** [test] Error 1
```

The 5 app failures, each re-run alone:

| Test | Alone | Verdict |
|---|---|---|
| `src/api/vocab-literals.test.ts` "finds no vocabulary label typed outside vocab.ts" and "finds no user-facing bare draws" (both on `content/model-sources.ts` equation 5: "simulated futures", "draws") | failed | RED, V17's own (WP3 wording). Fixed in fccebdf: equation 5 in `hazard.EQUATIONS` reworded, file regenerated; `vocab-literals`, `pages.test.tsx`, `features-dist.test.ts`: `20 passed`; `test_how_sources.py`, `test_hazard.py`, `test_inspect.py` with `-W error`: `47 passed` |
| `src/pages/home/Home.test.tsx` D1 desktop heading | passed alone twice | flaky under load |
| `src/workbench/run-pages.test.tsx` "first run: no parent ..." | passed alone twice | flaky under load |
| `src/workbench/run-pages.test.tsx` "shows the committed version and its hash ..." (page stays `aria-busy`, no heading) | failed alone three times | RED, NOT V17: it fails the same way on main 329e92d (detached worktree of main, same node_modules, `1 failed`; removed after). No V17 change touches app/src/workbench |

make stops at the first red step, so the rest ran one by one after the fix: `pnpm -C app e2e` exit 0 (`158 passed`, `44 skipped`, 2.6 min); `make lint` exit 0 (`All checks passed!`, `506 files already formatted`, `Success: no issues found in 114 source files`, `lint-hex: ok`). `fonts.test.ts` passed in this full run (the docs/design JSON problem did not show).

Bench: not run, not judged (project lead: the V17 bench runs in a quiet window with the Pilot A timing repeat).

## FOR THE TEAM LEAD

0. DECISION NEEDED (blocks a green `make test lint`): the two new engine files flip the app feature flags `how_model_equations` and `how_methods_registry`, and three app unit tests fail (WP1 BUILT, APP FEATURE GATE). Choose: (a) a UI session (or V17 WP3, venue NAVIGATOR) builds the real source for the How it works equations and registry rows and updates the three tests; or (b) the two checks in `app/src/content/features.ts` are changed to a file the UI work will create, so the flags stay off until the page is built; or (c) V17 only updates the three tests to the new state. I recommend (b) now and (a) in its own session.
1. Please add two Decisions rows for your answers of 2026-11-11 (only you write that table): "V17 margin g: g = RLV / acquisition - 1 (A1-5a row 2); the D-1.1 form is retired" and "V17 ADU margin: g_ADU = RLV / total ADU cost, design choice, no published source, estimate".
2. TEAM NOTE: the V16 oracle still computes `margin_g` as (RLV - acquisition) / total cost (it was only allowed to read D-1.1). WP1 checks the oracle's hazard, option pick, five-year, ADU, ceiling and bill-minus-today outputs, and checks g against RLV / acquisition - 1 with RLV from the oracle's pro_forma. The oracle's own `margin_g` output and its tolerance row are now stale: a V16 follow-up should change them, in a session that does not read engine/b2p.
3. Decision needed before WP3 or V21: WP1 leaves the run path (feasibility and take-up in `simulate.py`) as it is and builds the evaluator beside it, because alpha and beta are planted until V20 and V21 owns the switch. The V17 text also lists `proforma.py:265` and `simulate.py:301-353` as "Revised". If you want the run path switched to planted parameters inside V17, say so; every run number would then be a labelled planted value until V21.
4. TEAM NOTE: the shock enters the redevelopment hazard only. D-1.41 writes the ADU hazard as sigmoid(alpha_ADU[county] + beta x g_ADU) with no shock, so `Draws.alpha_adu` is per draw and county and the caller decides what it holds.
5. TEAM NOTE: when the ceiling binds, each class keeps its share of the capped sum (the rule the current run path uses for options). D-1.14 only says the ceiling applies to the total; the split is a design choice.
6. TEAM NOTE: `option_rule=max_units` stays in the registry as the id of `option_choice_max_surplus: false`, with no hazard callable, so old assumption sets still resolve and run on the current path. It leaves with the V21 major version.
7. TEAM NOTE: the method versions changed from `0.1.0-provisional` to `1.0.0`, so every run_hash changes once (A2-M2 expects this: "only the version part changes then").
8. Citation rows added in WP1 (`methods.CITATIONS`, for V34's citations.yaml): A1-5a-3 (logit form: Train 2009 eq. 3.6 p.36; Waddell 2003 section 5.4 p.39), A1-5a-4 (five-year chance: Jenkins 2005 eq. 2.48 p.20; Kvamme and Borgan 2021 eq. 4), A1-5a-6 (demand ceiling: BEBR Estimates of Population 2025 p.6; Census HVS definitions p.5; CRS IN12628 p.1). They are the VERIFIED rows of AMENDMENT-A1; the sources were not opened again here. The max-g rule itself carries the design-choice label (A1-5a, "kept only as labelled design choices").
9. LOW notes (no round): `Atoms` checks finiteness only in valid slots; ADU fee change is the per-unit fee x 1 unit; the five-year probability is computed as P (1 + q + q^2 + q^3 + q^4), the same number as 1 - (1 - P)^5 without cancellation at small P; block size 4,096 is fixed here and its byte contract across block sizes is V18 WP3 (sums agree at 1e-12 across block sizes today, not byte for byte).

## NEXT

- Checker (Codex thread): re-run the WP1 tests and gate items above; hostile inputs: unknown method ids, planted deny-list entries, NaN and unsorted atoms, acquisition 0.
- On "GO WP2": atom key (pattern code + geo cell + valuation path + fee_stack_id) from the run files, the one atom count and Arrow IPC bytes on real Alachua, the cap and shard decision, `validation/protocol.yaml` (axes, `dims`, `methods_default`).
- At the gate (load < 4): judged `make bench`, including `hazard_evaluate`; then decide MNL gate 3.

SKILLS USED: caveman

WP1 BUILT (checker pending; app feature gate decision open; gate pending V14b MERGED)

## CHECKS (WP1)

Checker verdict: **FAIL** at `2d39567`. The finite brute-force and V16 oracle comparisons pass. The evaluator has reproducible wrong outputs and crashes on accepted inputs, and the A2-M14 deny-list accepts two spellings of the retired margin formula.

| WP1 check | Result | Evidence |
|---|---|---|
| Brute vs atom at 1e-12 | PASS | `engine/tests/test_hazard.py:513`. Rechecked all 23 draws with explicit finite assertions. The 240 parcels grouped into 60 atoms. Max absolute errors were `5.684341886080802e-13` for redevelopment and `3.552713678800501e-15` for ADUs, both before and after grouping. |
| V16 oracle band within committed tolerances | PASS | `engine/tests/test_hazard.py:121`, `:160`, `:642`, `:692`. An additional 101-common-draw, two-row bill/today comparison used V16 per-lot evaluation and demand caps, then computed NumPy P10/P50/P90 on the paired capped differences. Oracle `[-8.86030619622018, -2.9498507390762327, 0.0]`; engine `[-8.860306196220183, -2.94985073907624, 7.105427357601002e-15]`. Max draw delta `1.7763568394002505e-14`, max band delta `7.105427357601002e-15` against the committed `bill_minus_today_units` tolerance. Used common margins for the hazard comparison and independently reran the revised financing margin check at `:289`. |
| Default rule, ceiling and numerical behavior on the reported fixtures | PASS | `engine/tests/test_hazard.py:529`, `:559`, `:590`, `:598`, `:618`, `:718`, `:733`. Fee override matched rebuilt atoms byte for byte. Reruns, draw tiles and direct versus resolved defaults passed their byte checks. |
| MNL candidate on oracle fixtures | PASS | `engine/tests/test_hazard.py:219`, `:283`. Supplemental evaluator-to-oracle comparison over 40 lots and 5 draws gave max absolute errors `1.4210854715202004e-14` for redevelopment and `4.9960036108132044e-16` for ADUs. MNL is unregistered and its performance gate remains unjudged. |
| Registry closed, default refs, citations and refusal of unknown ids/versions/slots | PASS | `engine/b2p/methods.py:253`, `:356`, `:410`, `engine/tests/test_methods.py:54`, `:81`, `:170`. Registry dispatch is static and the public registry mappings are read-only. |
| A2-M14 deny-list | FAIL | `engine/b2p/methods.py:290`, `:330`. All 26 committed cases passed. A planted callable computing `(rlv - acquisition) / total_cost` was accepted with either a published citation or the design-choice label when the formula was written as `(RLV - acquisition) / total_cost` or `(RLV − acquisition) / (total cost)`. |
| Invalid redevelopment acquisition and signed unsorted rows | PASS | `engine/tests/test_hazard.py:762`. Zero acquisition and signed unsorted rows were refused. |
| Unsigned unsorted rows | FAIL | `engine/b2p/hazard.py:109`, `:438`. Unsigned rows `uint32([0, 1, 0])` passed validation because `np.diff` wraps. Repeated output indices then dropped a contribution. Row 0 returned `0.96875` instead of `1.9375`. |
| Finite atom values and invalid slots | FAIL | `engine/b2p/hazard.py:113`, `:132`, `:370`, `:427` and `engine/b2p/methods.py:126`. The committed NaN slot-finance and draw checks passed. Separate probes returned NaNs from a NaN parcel count, a valid ADU with NaN carry, and a valid ADU with zero evaluated cost. A NaN unit count in an invalid-only redevelopment slot also contaminated the sum, where the lot should contribute zero. |
| Empty atoms and ADU-only atoms | FAIL | `engine/b2p/hazard.py:98`, `:472` and `engine/b2p/methods.py:114`. A valid zero-row `Atoms` crashes in `group_atoms` at `reshape(0, -1)`. An accepted ADU-only lot with zero redevelopment slots crashes in `evaluate` at `argmax`. |

Checker commands ran from `worktrees/V17` with the three scratch exports from Part C and Node 22.22.3. Here `$scratch` is `ROOT/worktrees/V17-scratch`.

- `uv run b2p data notice` exited 0.
- `uv run pytest -q engine/tests/test_hazard.py engine/tests/test_methods.py bench/tests/test_cases.py -W error` exited 0, 78 passed.
- `uv run pytest -q engine/tests/test_runhash.py engine/tests/test_methods.py engine/tests/test_hazard.py engine/tests/test_figure.py engine/tests/test_manifests.py` exited 0, 136 passed.
- `PYTHONPATH="$PWD" uv run python "$scratch/wp1-check-probes.py"` exited 0. The script asserts the finite numerical comparisons and records the hostile cases in `wp1-check-probes.log`.
- `PYTHONPATH="$PWD" uv run python "$scratch/wp1-check-mutations.py" four_years` exited 1 (7 failed, 18 passed). The same command with `acquisition` exited 1 (6 failed, 19 passed). The checker used in-process mutations and made no source edits.
- `uv run python -I bench/cases/hazard.py` exited 0. The seeded fixture reproduced 8,192 atoms, 1,024 draws, settled share 0, and uncapped mean five-year units of 1,554,366.428692 (max-g) and 1,685,072.223538 (MNL). Raw elapsed times were 1.638678 s and 2.388271 s, respectively. One-minute load was 4.98 at start and 5.06 at finish. These are single-case timings, and the judged performance gate is still pending.
- `make lint` exited 0. Ruff passed, 483 files were already formatted, mypy passed on 110 source files, and app lint/type checks passed.
- `make test lint` started at one-minute load 4.88 and exited 2 at app unit tests. The Python step passed with 4,892 passed, 2 skipped and 2 warnings. App unit tests had 741 passed, 18 skipped and 4 failed. Three failures were the known WP3 feature-gate tests. The fourth was the W3 review test in `app/src/workbench/review-page.test.tsx` waiting for region S-3. `pnpm -C app test src/workbench/review-page.test.tsx` exited 0 with 32 passed on isolated rerun, at load 15.19 to 16.62.
- `pnpm -C app e2e` ran separately with port 4393 clear and exited 0 with 140 passed and 44 skipped.

## WP1 FIX BUILT (round 1, after the checker FAIL at 2d39567)

State: WP1 FIX BUILT, waiting for a fresh checker. Lead message of 2026-11-14: fix the 4 real bugs, failing test first, outputs on valid inputs byte-identical to 7317b40. No bench was run (lead instruction: a judged V14b A/B is waiting).

Each bug got its tests first; the run before any fix: `uv run pytest -q engine/tests/test_hazard.py engine/tests/test_methods.py` exit 1, `29 failed, 76 passed` (every failure one of the new tests below).

| # | Bug (checker) | Cause | Fix | Tests |
|---|---|---|---|---|
| 1 | A2-M14 deny-list accepts `(RLV - acquisition) / total_cost` and `(RLV − acquisition) / (total cost)` | the pattern wanted `acq`, optional `)`, then `/` and `cost` with only spaces between, so an underscore or a bracket slipped through | `methods._squash` reduces each text to letters, digits, `-` and `/` (every dash and division sign, `minus`, `less`, `over`, `divided by`, `per` mapped), and `_OLD_MARGIN` reads the reduced text of the id, callable name, formula, gloss and contract. The margin in force (`RLV / acquisition - 1`) and `RLV / total ADU cost` do not match | `test_deny_list_refuses_a_planted_retired_formula` (10 new spellings x cited and design-choice label = 20 new cases, 46 in all), `test_deny_list_lets_the_approved_forms_through` (4), `test_the_shipped_registry_passes_the_deny_list` (now also the MNL candidate) |
| 2 | unsigned rows `[0, 1, 0]` pass validation and a lot's units are dropped | `np.diff` wraps on unsigned integers | `Atoms` casts rows to int64 before the order check and refuses rows or counties that are not whole-number arrays | `test_unsigned_unsorted_rows_are_refused_and_no_parcel_is_lost` (uint8, uint32, uint64, int64 refused; sorted unsigned rows give every lot's units) |
| 3 | NaN parcel count, NaN ADU carry, zero ADU cost and NaN units in an invalid-only slot give NaN | parcels, the ADU's carry and cap and its cost were not validated; an invalid slot's units were multiplied in | `Atoms` refuses non-finite or negative parcels, negative or non-finite millage, a valid ADU with non-finite fin, carry or cap, with a negative hard or other cost or with hard + other = 0; `Draws` refuses a cap rate or default cap rate that is not above 0; invalid slots and invalid ADUs are zeroed before any arithmetic; `_adu_g` refuses a total ADU cost that is not above 0 at some draw (an override can cause it); `evaluate` refuses any non-finite result as a last guard | `test_non_finite_or_negative_parcel_counts_are_refused`, `test_a_valid_adu_with_bad_numbers_is_refused`, `test_an_override_that_makes_the_adu_cost_zero_is_refused_not_nan`, `test_nan_units_in_an_invalid_only_lot_contribute_zero`, `test_bad_millage_and_cap_rate_are_refused` |
| 4 | zero atoms crash `group_atoms`; an ADU-only lot with zero redevelopment slots crashes at `argmax` | `reshape(0, -1)`; the option rule was called with no slot | explicit reshape width; with zero slots `evaluate` skips the option rule (P_r = 0, keep = 1) and runs the ADU path; `margins` returns its empty array | `test_zero_atoms_give_empty_results` (4 cases: 0 or 2 slots, with and without ADU), `test_an_adu_only_lot_with_no_redevelopment_slot` (max_g and MNL, equals the oracle's `adu_units(P_a, 0)`) |

Design note on bug 3: refused with a clear error, not marked missing_inputs. `hazard.Atoms` is the evaluator's input; the atom builder (WP2) is where a lot with a missing input is set aside and counted, so a bad number reaching the evaluator is a builder defect and must stop the run.

Evidence (commands, exit codes):

- `uv run pytest -q engine/tests/test_hazard.py engine/tests/test_methods.py engine/tests/test_runhash.py bench/tests/test_cases.py -W error`: exit 0, `132 passed in 4.98s`.
- Byte identity on valid inputs: a script (session scratchpad, `bytes.py`) prints the sha256 of `units`, `uncapped` and `adu` (and of `margins` and `group_atoms`) for six cases: the bench atoms at 5,000 atoms x 96 draws with the default methods and a ceiling, with overrides, with the MNL candidate; `margins` with overrides; the 240-parcel test set grouped; the same without ADU. Run at the 7317b40 code (`git diff --quiet 7317b40 HEAD -- engine bench` exit 0 before any edit) and after the fixes: `diff` exit 0, all six lines identical (`23742d0d20824973`, `41707dbdb25f0158`, `fc6f40d4da72d1ec`, `b39ea2a00b757724`, `60 8c728d45a06d453e 2d0425cb7af21322`, `8f4c3e2cd8d831c9`).
- The checker's own probe script (`worktrees/V17-scratch/wp1-check-probes.py`, read only, its log left untouched) now stops at its first hostile case with `ValueError: atom parcels must be finite counts of at least 0`.
- `uv run ruff check engine bench`: `All checks passed!`; `uv run ruff format --check .`: `483 files already formatted`; `uv run mypy engine api tools bench`: `Success: no issues found in 110 source files`; `tools/import_lint.py` and `tools/call_lint.py`: exit 0.
- Full `uv run pytest -q -rs`: exit 0, `4927 passed, 2 skipped, 2 warnings in 549.89s` (01:06 to 01:15 EST, load 14.3 falling to 9.8; scratch exports set).
- Full `make test lint`: not run (load 9 to 16, the lead allows it only below 8). The three app feature-gate tests stay red until WP3 by the lead's decision.

Files changed in this round: `engine/b2p/hazard.py`, `engine/b2p/methods.py`, `engine/tests/test_hazard.py`, `engine/tests/test_methods.py`, this report, the checkpoint.

WP1 FIX BUILT (fresh checker pending; gate pending V14b MERGED)

## CHECKS (WP1 recheck)

Independent recheck of the WP1 fix round 1 at `7368bfe` (diff `24d9d8d..HEAD`: `engine/b2p/hazard.py`, `engine/b2p/methods.py`, two test files, two reports). Overall verdict: **FAIL**. Items 2, 3 and 4 and the no-regression checks pass. Item 1, the A2-M14 deny-list, still accepts planted entries named for or spelling three of the four retired forms.

| # | Item | Result | Evidence |
|---|---|---|---|
| 1 | A2-M14 deny-list | FAIL | `engine/b2p/methods.py:287`, `:300`, `:311`, `:315`, `:322`, `:354`. Script `recheck/deny.py` planted 458 entries into `max_g` with `dataclasses.replace`, each with its published citation and again with the design-choice label, and called `methods.check_registry`. 340 were refused and 118 were accepted. The accepted cases follow. (a) Names in camelCase, in `id` and in the callable's `__qualname__`: `rlvMinusAcqOverTotalCost`, `RlvMinusAcqOverCost`, `rlvMinusAcquisitionOverCost`, `oldG`, `OldG`. `_squash` maps `minus` and `over` only at word boundaries, and the `old_g` pattern needs the underscore. (b) Formula, gloss or contract text `(RLV - acq) / total-cost`: `_squash` keeps the hyphen, so the reduced text `totalcost` never forms. (c) The 55-60% carry balance in every field: `carry balance`, `carryBalance`, `CarryBalance`, `carry-balance`, `55%-60% balance`, `55% to 60% of the loan`, `55 - 60 percent balance`, and `55`, U+2014 dash, `60% balance`. The pattern at `:300` matches only the literal `carry_balance` and `55` then `-`, U+2013 dash or `to`, then `60` and `%`. Lower-weight accepted cases: `(rlv - acq) / dev_cost` and `(rlv - acq) / (hard + soft cost)`. Refused as required: all 23 other margin spellings, including `total_cost`, `(total cost)`, `total   cost`, `totalCost`, `TotalCost`, U+2212, U+2013 and U+2014 dashes, the division sign, `minus ... divided by`, `residual land value`, `acquisition_cost`, `costs`; all take-up spellings (`take_up_rate_adu`, `takeUpRate`, `TakeUpRateAdu`, `take-up rate`, `take up rate`); all veto spellings (`veto`, `local_veto`, `vetoProbability`, `VETO_RATE`); `carry_balance`, `0.55 x loan`, `0.6 * loan`, `0.575` times-sign `loan`, `0.60x loan`. The approved forms `g = RLV / acquisition - 1` and `g_ADU = RLV / total ADU cost` and the shipped registry still pass. Note: the check reads text only, so a callable with clean names that computes the retired margin would pass. That limit was also true at `7317b40` and is recorded here, not counted. |
| 2 | Atom row order | PASS | `engine/b2p/hazard.py:107`, `:110`. Script `recheck/haz.py` gave rows `[0, 1, 0]` as uint8, uint16, uint32, uint64, int32 and int64, and rows `[1, 0, 0]` as int64. Every case was refused with `atom rows must be sorted and lie in 0..2`. Float and bool rows were refused with `atom rows and counties must be whole numbers`. Conservation: for sorted duplicate rows `[0, 0, 1]` as uint8, uint32, uint64 and int64, the evaluation equals the sum of the three single-atom evaluations, with max abs difference `0.0` for units and ADUs. `group_atoms` on 80 parcels gave 20 atoms, parcel sum 80.0 before and after. Max abs differences against the ungrouped run were `5.684341886080802e-14` for units and `2.220446049250313e-16` for ADUs. The same held with uint32 rows. |
| 3 | Non-finite inputs | PASS | `engine/b2p/hazard.py:115`, `:143`, `:340`, `:402`, `:489`. Refused with clear errors: NaN or inf parcels (`atom parcels must be finite counts of at least 0`); NaN carry or NaN cap on a valid ADU (`a valid ADU option needs finite fin, carry and loan-to-value cap`); zero hard plus other cost on a valid ADU (`refused: ... a total above 0 (g_ADU = RLV / total ADU cost)`); NaN units in a valid slot; NaN millage; `cost_scale=0`. Marked missing as designed, with the lot contributing zero and the output finite: NaN carry or NaN fin on a lot whose ADU is invalid gave max abs difference `0.0` against the clean run. NaN units, fin and carry in a lot with every slot invalid gave `0.0` against the same lot simply marked invalid, under max_g, under MNL and with a fee override. The builder's choice to refuse, not set aside, at the evaluator is consistent with WP2 owning the missing-input count. |
| 4 | Crashes | PASS | `engine/b2p/hazard.py:320`, `:471`, `:519`. Zero atoms with K = 0, 1 and 3 slots, with and without ADU: `evaluate` returned shapes `(3, 4, 16)`, `(3, 16)` and `(3, 16)` with all zeros; `group_atoms` returned size 0; `margins` returned `(16, 0, K)`. MNL gave the same with K = 2. ADU-only lot (80 atoms, K = 0): no exception. Units were all zero and the ADU sum was `102.00438752124649`, identical (max abs difference `0.0`) to the same atoms with every redevelopment slot invalid and to the MNL run. After `group_atoms` the max abs difference was `1.7763568394002505e-15`. With every ADU invalid the ADU sum was `0.0`. |
| R | No regression | PASS | `uv run pytest -q engine/tests/test_hazard.py engine/tests/test_methods.py -W error`: exit 0, `105 passed in 5.27s` (the only V17 test files). Byte identity: `recheck/bytes.py` hashes dtype, shape and bytes of `units`, `uncapped` and `adu`, plus `margins` and `group_atoms`. It ran on 10 cases: the bench fixture `bench/cases/hazard.py` `atoms()` and `draws()` (8,192 atoms x 1,024 draws) with a ceiling, with overrides (cost 1.1, rent 0.95, fee 5,000 x 1.5), with MNL, and `margins` with overrides; the 240-parcel test fixture grouped (60 atoms); parcels and grouped, each with a ceiling and with MNL plus overrides; and the fixture without ADU. Run at `7317b40` in a temporary `git worktree` (asserted that `b2p` loaded from that tree), then at HEAD: `diff` exit 0, all 10 hashes identical (for example `bench default ceil e18af994ef881437`, `bench mnl 83ff1a21df7692bd`, `group_atoms 60 94fdb8068e6f7f13`). The temp worktree was removed. |

Commands, run from `worktrees/V17` with the three scratch exports set. `recheck/` is `worktrees/V17-scratch/recheck`.

- `PYTHONPATH="$PWD/engine" uv run python ../V17-scratch/recheck/deny.py`: `total 458 accepted/failed 118`, then the accepted list above.
- `WT="$PWD" PYTHONPATH="$PWD/engine:$PWD" uv run python ../V17-scratch/recheck/haz.py`: all item 2 to 4 lines as recorded.
- `git -C V17 worktree add --detach "$ROOT/worktrees/V17-recheck-tmp" 7317b40`; `WT=<tree> uv run python -I ../V17-scratch/recheck/bytes.py` at both trees; `diff` exit 0; `git worktree remove`.
- `make test lint`: skipped for load. `uptime` one-minute load was 13.11 at start and 12.35 at the byte check, above the limit of 8. No bench was run.

Fix needed for item 1: reduce camelCase to words before the minus and over mapping, drop hyphens between letters, and give the carry-balance key and the 55-60% range the same `_squash` treatment as the margin.

## WP1 FIX 2 BUILT (round 2, after the recheck at a14a376)

State: WP1 FIX 2 BUILT, waiting for the checker. Lead message of 2026-11-14: one bounded round on the A2-M14 deny-list only (items 2, 3, 4 and byte identity passed the recheck). No bench was run.

Tests first: the checker's planted lists (`worktrees/V17-scratch/recheck/deny.py`: 23 margin texts x formula, gloss, contract; 10 names x id, callable; 28 take-up, veto and carry texts x all five fields; each with a citation and with the design-choice label = 458 entries) were copied into `engine/tests/test_methods.py::test_deny_list_refuses_every_planted_spelling`. Before the fix: `uv run pytest -q engine/tests/test_methods.py` exit 1, `118 failed, 427 passed`, the same 118 the checker counted.

Fix (`engine/b2p/methods.py`, deny-list only): every field of an entry is now read in three spellings and each pattern names the one it reads.

- words: camelCase split into words, `_` as a space, lower case (`oldG`, `OldG`, `carryBalance`, `takeUpRate`, `rlvMinusAcqOverTotalCost`).
- squash: the words reduced to letters, digits, `-` and `/`; `minus`, `less`, every dash (em dash included) become `-`; `over`, `divided by`, `per`, every division sign become `/`; `%` and `percent` become `pct`.
- The margin pattern accepts a hyphen inside the denominator (`total-cost`) and the denominators `dev_cost`, `(hard + soft cost)` and other cost words before `cost`.
- The carry balance is caught as `carry balance` in any joining (space, hyphen, underscore, camelCase) and the range as 55 to 60 with a percent sign or word on either number (`55%-60%`, `55% to 60% of the loan`, `55 - 60 percent`, en and em dash).
- The take-up pattern reads the words spelling, so `takeUpRate` is caught.

Evidence (commands, exit codes):

- `uv run pytest -q engine/tests/test_methods.py`: exit 0, `545 passed`.
- `PYTHONPATH="$PWD" uv run python ../V17-scratch/recheck/deny.py` (the checker's script, unchanged): exit 0, `total 458 accepted/failed 0`, `approved forms pass; shipped registry: True`.
- Shipped registry, the MNL candidate and the approved forms still pass: `test_the_shipped_registry_passes_the_deny_list`, `test_deny_list_lets_the_approved_forms_through`, and the new `test_deny_list_does_not_refuse_text_that_is_not_retired` (18 cases: `RLV / acquisition - 1`, `RLV / total ADU cost`, the HUD carry formula, loan percentages that are not the 55 to 60 range, plain cost wording, words that contain "old g" letters).
- Byte identity on valid inputs: the same six sha256 lines as at 7317b40 (`diff` exit 0). Only the import-time registry check changed; no evaluator arithmetic was touched.
- `uv run pytest -q engine/tests/test_hazard.py engine/tests/test_methods.py engine/tests/test_runhash.py bench/tests/test_cases.py -W error`: exit 0, `608 passed in 6.88s`.
- `uv run ruff check engine bench`: `All checks passed!`; `uv run ruff format --check .`: `483 files already formatted`; `uv run mypy engine api tools bench`: `Success: no issues found in 110 source files`; import and call lints exit 0.
- Full `uv run pytest -q -rs`: exit 0, `5403 passed, 2 skipped, 2 warnings in 1325.27s` (02:15 to 02:37 EST, load 18 at start; scratch exports set; the 476 more tests than round 1 are the new planted deny-list cases).
- Full `make test lint`: not run (load 10 to 16, above the lead's limit of 8).

LOW (recorded, no further round, lead instruction):

- A text check cannot see what a callable computes. A callable with clean names that computes the old margin (RLV - acquisition) / cost passes the deny-list. The guards against that are review of any new registry entry (the registry is closed and static, so an entry is a code change) and the oracle and brute-force tests of the registered callables.
- Spellings outside the lists above (another language, abbreviations such as "acqn", a formula split over two fields, digits written as words) are not caught.
- The deny-list may over-refuse a harmless text that names "take up" or "veto" in another sense; a refused entry is fixed by rewording, never by weakening the list.

Files changed in this round: `engine/b2p/methods.py`, `engine/tests/test_methods.py`, this report, the checkpoint.

WP1 FIX 2 BUILT (checker pending; gate pending V14b MERGED)

## WP2

Lead message of 2026-11-14 after the recheck of ed2ceab (`worktrees/V17-scratch/recheck/recheck2-ed2ceab.txt`): no separate fix round; GO WP2; the first WP2 commit is a small deny-list normalize patch; the rest goes to the known-limitation list.

### Deny-list normalize patch (first WP2 commit)

Tests first: `test_deny_list_refuses_the_fresh_spellings` (the 7 named forms: kebab `rlv-minus-acq-over-cost` as id and callable plus `rlv minus minus acq over cost`; en dash `carry–balance`, `Take–up rate`; double space `carry  balance`, `take  up rate`; `55-to-60% balance`; `between 55 and 60 percent of the loan`; `55/60% balance`; `carrying balance`) and `test_deny_list_accepts_the_checkers_legitimate_probes` (the checker's 17 probes). Before the fix: `29 failed, 562 passed`.

Fix in `engine/b2p/methods.py`: the words spelling turns every dash (en, em, minus sign, `-`) into one `-`; the squash spelling collapses runs of `-` and drops a `-` next to `/` (the kebab bug of fix 2: `rlv---acq-/-cost`); `_SEP` matches `[\s\-\u2013\u2014_]*`; `carry(ing)? balance`; the range accepts `-to-`, `to`, `-`, `and` and `/` between 55 and 60 with a percent on either number.

Evidence: `uv run pytest -q engine/tests/test_methods.py` exit 0, `591 passed`; the checker's `fresh.py` (lead scratchpad, unchanged): 28 of 37 refused, all 17 legitimate probes accepted, shipped registry and MNL candidate pass; `deny.py`: `total 458 accepted/failed 0`; byte identity: the six sha256 lines equal to 7317b40 (`diff` exit 0); `-W error` on the four V17 test files: `654 passed`; ruff, format, mypy, import and call lints clean.

Known limitations of the text deny-list (LOW, no more rounds, lead decision): the 9 fresh spellings still accepted are `(land value - acquisition) / cost`, `(RLV - acquisition) / all-in cost`, `(RLV - acq) / (land + build cost)`, `(-acq + RLV) / cost`, `0.55-0.60 of the loan`, and the abbreviations and words-for-digits `rlv_minus_acq_div_cost`, `carryBal`, `(RLV - acq) / TDC`, `fifty-five to sixty percent balance`; plus the earlier note that a callable with clean names computing a retired formula passes any text check.

### V14b merge

`git merge --no-edit v3/V14b` (no rebase, no stash) merged 3cfbf72 (V14b perf round 3: insurance per-parcel county lookup) as 1feada8. Files: `engine/b2p/insurance.py`, `engine/tests/test_insurance.py`, `docs/reports/v2/session-V14b.md`; no conflict. Tests after the merge: a full `uv run pytest -q -rs` (03:25 to 03:56 EST, load 11 rising to 74) gave `4 failed, 5446 passed, 2 skipped`. Two failures (`test_treehash.py::test_package_accessor_is_computed_once_and_matches_the_source`, `api/tests/test_runs.py::test_a_run_job_in_a_child_process_gives_the_same_run_and_steps_as_in_process`) were caused by my adding WP2 files to the package while the run was going (the tree hash changed between two reads); two were load flakes (`test_arcgis_pbf.py::test_a_transient_bad_page_is_retried[short]`, `test_licence_classes.py` linear-time case `0.0521 < 0.05`). The four files alone at load 19 to 22: `623 passed`.

### WP2 BUILT

State: WP2 BUILT, waiting for the checker (Reality Checker role). The session stopped at about 03:25 EST when the app restarted; the uncommitted WP2 files were intact (`git status`, `git diff` checked) and the work continued from there. Load was 18 to 26 from other projects: targeted tests only, no bench (lead instruction).

#### What was built

- `engine/b2p/atoms.py` (new): the hazard atoms of a deterministic run on the full ARCH-10 key. Key parts: side and scenario (today once, each scenario's bill side, a scenario's own today), county, geo cell (House, Senate and, with `place_key`, place; `histograms.geo_cells`), rule pattern code (D-1.32: the run's per-parcel `causing_rules`, the ids of the rules that changed one of the lot's field values, `pipeline._parcel_rules`), fee_stack_id (the lot's fee area, county and place, `fees.fee_context`, D-1.20) and, per option slot, the valuation path (D-1.44) with the slot's six USD values and units. `run_atoms` reads the same files `histograms.build` reads; `keyed_atoms` merges lots with equal keys and numbers (`hazard.group_atoms`); `atom_table` is the stored atom table (one row per atom, 56 columns: row, county, parcels, millage, per slot value, hard, other, floor, flood, wind, units, valid, for-sale, then the ADU); `ipc_bytes` writes it as one uncompressed Arrow IPC file; `over_cap` is the cap decision. Slots set aside as missing_inputs (eligibility's status, or allowed slots with units whose numbers are not computed, not finite or whose acquisition is not above 0) are counted, never valued.
- `tools/atom_count.py` (new): prints the count, the bytes, the decision and the upper bound (one atom per lot and side) of a run folder.
- `validation/protocol.yaml` (new): `axes` (the 12 registry box axes the evaluator reads, `hazard.G_AXES` + `hazard.Z_AXES`, each with range, source, expected sign and scope), `dims` (append-only key -> Sobol column, d_max 64, columns 48 to 63 reserved for method parameters), `methods_default` (`b2p.methods.default_methods()`).
- `engine/b2p/hazard.py`: `G_AXES`, `Z_AXES` constants only (byte identity of every evaluate output kept). `engine/b2p/histograms.py`: public `geo_cells` wrapper of `_cells` only.
- Tests: `engine/tests/test_atoms.py` (15), `engine/tests/test_protocol.py` (7).

#### Atom count and Arrow IPC bytes (for the team lead; real Alachua, scratch store)

Run: `uv run b2p run deterministic --counties 11 --scenarios adu-benchmark,fees-benchmark,missing-middle-benchmark,parking-benchmark,transit-benchmark --out ROOT/worktrees/V17-scratch/runs` (exit 0, 21.06 s wall, load 25), run folder `c168406b726986a41e33de8fa84ff4279ea6ab1018dffe7e085f8345f4b66d2d`. Count: `uv run python -I tools/atom_count.py <run folder>` (exit 0; output kept in `ROOT/worktrees/V17-scratch/runs/atom-count-final.txt`).

| measure | value |
|---|---|
| sides (today, 5 bill sides, 2 scenario todays) | 8 |
| lots per side | 107,934 |
| lots in atoms | 863,472 |
| **atoms on the full key** | **500** |
| output rows (side x county x cell x pattern x fee area) | 172 |
| geo cells / fee areas / rule patterns | 6 / 10 / 2 |
| valid redevelopment slots / valid ADUs | 0 / 0 |
| missing_inputs option slots | 3,602,511 |
| **Arrow IPC file bytes** | **185,426** |
| cap (D-4.4 amendment, 256 MB = 256,000,000 B) | under, one file |
| upper bound: one atom per lot and side | 863,472 atoms, **303,412,218 B, over the cap** |
| with `--place-key` | 500 atoms, 21 geo cells, 172 rows, same bytes |

What these numbers mean: today every Alachua option slot is missing_inputs (STATUS Decisions "V12 zoning keys B1": `max_units_by_right`, `lot_coverage_max`, `approval_by_right` stay NOT FOUND until V11c), so no lot has a valued slot and all lots of one row merge into one atom. 500 is the true count of this run, but it is a floor, not a basis. The real count lies between 500 and 863,472. At the upper bound the atom table alone is 303 MB, over the 256 MB cap, and Alachua is one county, so per-county shards (the ARCH-10 fallback) cannot bring it under: its sliders would go to the job lane (D-4.4).

Cap decision recorded: the cap is counted on uncompressed Arrow IPC file bytes of the atom table; at this count the run is one file (185,426 B). The cap basis for ARCH-12/13 cannot be fixed on this count; it must be measured again with `tools/atom_count.py` once V11c gives the Alachua options values (see FOR THE TEAM LEAD, WP2 item A). Statewide counts are not measured (Alachua only; statewide awaits approval).

#### Gate items, test by test

| Gate item | Test | Result |
|---|---|---|
| key test: two lots differing only in valuation path or fee stack land in different atoms | `test_two_lots_differing_in_one_key_part_never_share_an_atom[valuation]`, `[fee_stack]` (also `[pattern]`, `[geo_cell]`, `[side]`, `[county]`, `[value]`) | pass |
| identical lots share one atom; invalid-slot numbers never split atoms | `test_identical_lots_share_one_atom`, `test_an_invalid_slot_never_splits_atoms` | pass |
| every lot of every side is in the atoms, valid slots and ADUs equal the run files | `test_run_atoms_hold_every_lot_of_every_side_and_its_valid_slots` (synthetic run, 3 scenarios, per-class test baseline, planted computed duplex rows because the synthetic lots fit no redevelopment unit) | pass |
| grouping changes no evaluated number | `test_grouping_changes_no_evaluated_number` (grouped vs one atom per lot, 1e-12) | pass |
| count and bytes recorded; over-cap gives per-county shards | table above; `test_cap_decision`, `test_ipc_bytes_reads_back_the_same_table` | pass |
| protocol.yaml axes list every axis the evaluator reads and nothing else | `test_axes_are_every_axis_the_evaluator_reads_and_nothing_else`, `test_every_drawn_key_that_enters_g_is_an_axis`, `test_every_g_axis_is_a_drawn_key_and_its_range_is_the_assumption_set` | pass |
| dims and methods_default present (A2) | `test_dims_is_an_append_only_map_within_d_max`, `test_methods_default_equals_the_registry_defaults`, `test_only_the_three_v17_sections_and_the_schema_version` | pass |

#### Evidence (commands, exit codes)

- `uv run pytest -q engine/tests/test_atoms.py engine/tests/test_protocol.py engine/tests/test_hazard.py engine/tests/test_methods.py engine/tests/test_runhash.py engine/tests/test_histograms.py engine/tests/test_insurance.py bench/tests/test_cases.py -W error`: exit 0, `753 passed in 32.44s` (load 19).
- Byte identity of every evaluate output vs 7317b40: the six sha256 lines equal (`diff` exit 0).
- `uv run ruff check engine bench tools`: `All checks passed!`; `uv run ruff format --check .`: `487 files already formatted`; `uv run mypy engine api tools bench`: `Success: no issues found in 112 source files`; `tools/import_lint.py` and `tools/call_lint.py`: exit 0.
- Full `make test lint`: not run (load 18 to 26, above 8). The three app feature-gate tests stay red until WP3 (lead decision).

#### Design choices to confirm (no published source)

- d_max 64 and the reserved method block 48 to 63.
- MB = 10^6 bytes for the cap, as the D-4.4 size table computes it.
- The pattern code is the run's `causing_rules` text per lot (rules that changed a field value of the lot), not the set of rules whose narrowing covers it: a rule that covers a lot but changes nothing does not split atoms.
- The atom table stores per slot only what differs per lot; class, cost group, carry factor and loan cap follow from the slot and the run's terms.

#### FOR THE TEAM LEAD (WP2)

A. The measured count (500 atoms, 185,426 B) is a floor: every Alachua option is missing_inputs until V11c. Re-measure with `uv run python -I tools/atom_count.py <run folder>` after V11c, before ARCH-12/13 use the count as their basis. At the upper bound (303,412,218 B) one county alone is over the 256 MB cap, so per-county shards do not help Alachua; decide whether the cap, the stored columns (for example float32 for the USD values, about half the bytes) or the job lane carries that case.
B. Confirm the four design choices above.

WP2 BUILT (checker pending; gate pending V14b MERGED)

## WP3

GO WP3 from the project lead after the WP2 check PASSED at 171dda1 (worktrees/V17-scratch/recheck/wp2-check-171dda1.txt), with three additions: fix L1 (multi-county cap decision), leave the untracked docs/design folder alone, merge v3/V14b again when its perf round 4 lands. Machine load 18 to 148 during the work: targeted tests only, no bench.

### WP3 BUILT

Commits: bd718c3 (WP3 code), 41d29e1 (merge of v3/V14b ca4ba3f, perf rounds 4a and 4b; clean, touches engine/b2p/pipeline.py and engine/tests/test_rdev.py only), then this report commit. Author GoshtasbSh, no attribution lines, not pushed.

What was built:

- Inspector on the hazard path (ARCH-11, retires p_profit; drift NG5). New `hazard.inspect_lot(frame, terms, options, fin, millage, for_sale, overrides)`: per option row of one lot, the share of the run's draws whose margin g is at least 0. g comes from `hazard.margins` (the same `_Block.g` evaluate reads; RLV / acquisition - 1) and, for the ADU row, from `_adu_g` (RLV / total ADU cost, D-1.41). `hazard.lot_atoms` builds one atom per row; a row the model cannot read (a number not finite, millage below 0, a redevelopment option with no acquisition above 0, an ADU with no cost above 0) gives NaN, which the API lists under not_computed with the reason `NO_ROW_MARGIN` (WP3 check item, below).
- API (`api/b2p_api/parcels.py`): `parcel_results` calls `inspect_lot` through `b2p.public`; `p_profit` is removed from `b2p.public` (LAZY, the type-checking imports and `__all__`). A run written before V14b (no financing block) lists its computed options under not_computed with the new reason `NO_MARGIN` instead of reading the break-even rule. The response field keeps its name `p_profit` (schema, OpenAPI and app types unchanged); its value is now the hazard inspector's share, equal to the old number on every row the atoms can read.
- How it works sources (lead decision "V17 app feature gate", option (a)): `hazard.EQUATIONS` (the five equations evaluate computes, each with its source or the design-choice label; no number in them) and `hazard.how_sources()` (those plus one row per `methods.REGISTRY` entry: slot, method, version, sourced or design choice, default, backtested, citation text from `methods.CITATIONS`, formula, gloss). New `tools/how_sources.py` writes `app/src/content/model-sources.ts` from it (`--check` compares). `HowItWorks.tsx` reads that module outside the Vite mode figma; the figma build still shows the frame values. `features.ts` unchanged.
- L1 (WP2 check): `tools/atom_count.py` passed an empty county map to `over_cap` when a run had more than one county, so it always printed "one file". New `atoms.cap_decision(atoms, fips, table)` (bytes per county: the whole file for one county, the table split by county for more) and `atoms.county_fips(found)`; `over_cap` takes the measured one-file size (`whole`). The tool prints `counties` and one `county_ipc_bytes` line per county.

Tests (failing first, then the code):

| Item | Test | Result |
|---|---|---|
| inspector == retired p_profit on financed rows (exact) | `test_inspect.py::test_the_share_equals_the_retired_p_profit_on_financed_rows` (fl-2026q3 draws, 256 draws, 42 rows near break-even, rent and sale rows) | pass, `assert_array_equal` |
| inspector reads the margins evaluate reads | `test_the_share_is_the_sign_of_the_margins_evaluate_reads` (with cost, rent and fee overrides) | pass |
| ADU reads its own margin, equals p_profit with no acquisition | `test_the_adu_reads_its_own_margin` | pass |
| bad rows are NaN and leave the others | `test_a_row_the_model_cannot_read_is_nan_and_leaves_the_others` | pass |
| no reader of retired take-up, veto or break-even draws in api/ (checker item) | `api/tests/test_parcels.py::test_the_api_reads_no_retired_take_up_veto_or_break_even_draws` (greps every api module for take_up, veto, `p_profit(`, `b2p.simulate`, `feasible_rule`) | pass |
| API share equals the engine inspector | `test_the_inspector_p_profit_is_between_0_and_1_and_comes_from_the_run_draws` (oracle changed from the break-even p_profit to `inspect_lot` on the row's own financed numbers) | pass |
| pre-V14b run refused, not read by another rule | `test_a_run_written_before_financed_margins_lists_its_options_as_not_computed` | pass |
| committed app source equals the generator | `test_how_sources.py` (5 tests: stale file fails `--check`, one row per registry entry with its own version and citation, every equation sourced, no retired form) | pass |
| L1 multi-county decision | `test_atoms.py`: `test_county_bytes_keeps_every_county_of_a_multi_county_set`, `test_a_one_county_set_is_judged_on_its_whole_file`, `test_a_multi_county_set_over_the_cap_is_judged_as_shards`, `test_the_atom_count_tool_judges_a_multi_county_run` (the tool itself, two counties) | 4 failed before the fix, pass after |
| app: the three feature-gate tests | `features-dist.test.ts` (frame placeholders `max_g v<v>`, `citation \u2197`, `removed layer X` still never ship; real `bebr_identity`, the design-choice label and `g = RLV / acquisition - 1` now ship; the heading ships in production; NOT DONE equals the unbuilt ids), `pages.test.tsx` D6 (five equation headings and formulas, one table row per registry entry, no `<v>` or link arrow, NOT DONE no longer lists how_model_equations or how_methods_registry) | pass |

Evidence (commands, exit codes):

- Engine, after the V14b merge: `uv run pytest -q -p no:cacheprovider -W error` on test_rdev, test_inspect, test_how_sources, test_hazard, test_atoms, test_methods, test_protocol, test_public, test_import_lint, test_runhash, test_pipeline: `766 passed`. Before the merge, the same set with test_simulate and bench/tests/test_cases.py: `745 passed`.
- API: `uv run pytest -q -p no:cacheprovider api/tests/test_parcels.py`: `36 passed, 1 warning` (starlette's httpx deprecation, the environment's; with `-W error` that warning stops collection, as before WP3).
- App (Node 22): `pnpm -C app exec vitest run src/pages/public/pages.test.tsx src/content/features-dist.test.ts src/pages/public/a11y-fixes.test.tsx`: `15 passed`; `pnpm -C app exec tsc -b --noEmit`: exit 0. `vitest run src/kit/fonts.test.ts src/content src/pages/public`: `2 failed | 29 passed`: fonts.test.ts fails with `SyntaxError: Unexpected end of JSON input` reading the design pack strings (the untracked docs/design folder, left alone as asked: an environment problem, not WP3), and pages.test.tsx D7 Reproduce failed once under load and passed alone twice (`8 passed`, `8 passed`).
- Lint: `uv run ruff check .` exit 0; `uv run ruff format --check .`: `490 files already formatted`; `uv run mypy engine api tools bench`: `Success: no issues found in 113 source files`; `tools/import_lint.py` and `tools/call_lint.py` exit 0; `tools/how_sources.py --check` exit 0.
- Evaluator bytes: the six sha256 lines of the WP1 byte script equal the 7317b40 baseline after bd718c3 and after the merge (`diff` empty).
- Real Alachua atom count with the fixed tool (run c168406b..., scratch store): `atoms 500`, `ipc_bytes 185426`, `counties 1`, `county_ipc_bytes 12001 185426`, `over_cap False layout one file`, `upper_atoms 863472`, `upper_ipc_bytes 303412218`, `upper_over_cap True` (output in ROOT/worktrees/V17-scratch/runs/atom-count-wp3.txt). Same as WP2.

Not run: the full `make test lint` (load), the bench (load; never judged). Final STEP 0 is owed after V14b MERGED.

Design choices for the team lead (WP3):

C. The API field keeps the name `p_profit`. Its value is the share of draws with g >= 0 from the hazard inspector, equal to the old number on every row the atoms can read. Renaming it (and adding the hazard probability P and five-year units per lot) needs fitted alpha and beta (V20) and a schema change across the app; until then the inspector shows no hazard probability made of planted parameters.
D. A run written before V14b has no financed margin; the inspector lists its options as not computed (`NO_MARGIN`) rather than reading the retired break-even rule. Re-running such a run fixes it.
E. `simulate.p_profit` stays in the engine (not exported) as the test oracle of `test_inspect.py` and for the engine tests that use it; V21 retires the break-even path.
F. The registry table's "Backtested" column reads "no" for every entry until V26 registers the pass rule. The column labels are ungated copy in how-it-works.ts; the table renders only when how_methods_registry is built.

## CHECKS (WP3)

The project lead's independent check of WP3 at 35149ca PASSED (worktrees/V17-scratch/recheck/wp3-check-35149ca.txt): no retired reader in api/, inspect_lot equal to the old p_profit on 900 synthetic financed rows, how_sources `--check` exit 0, the L1 cap right per shard, evaluator bytes identical, clean merge. One small item, fixed without a new round:

- A financed redevelopment row with acquisition (threshold) <= 0 gave NaN, shown as "engine values out of range"; the old p_profit gave a share (duplex with floor 0: NaN new, 1.0 old). Decision: the row is unreadable, NaN kept. g = RLV / acquisition - 1 (AMENDMENT-A1 A1-5a row 2; Terner Center, Casey et al. 2022, p.12 and fn 24; team lead 2026-11-11) has no value at acquisition 0 and changes sign meaning below it, and `hazard.Atoms` already refuses such a slot (WP1, "a redevelopment option needs an acquisition above 0"), so evaluate never values it either. The API now lists such a row under not_computed with its own reason `NO_ROW_MARGIN` instead of "engine values out of range". Test first: `test_a_computed_row_with_no_margin_is_listed_with_the_margin_reason` (failed, then passes). Report wording fixed to "equal on every row the atoms can read".


## FINAL STATE (2026-11-15)

Commits on v3/V17 after the WP3 check: 09e8c2d (NO_ROW_MARGIN), 53516b1 (merge of main), fccebdf (vocabulary gate wording), this report. Not pushed. Gate: make test lint green except one W5 test that is red on main 329e92d itself (above; owner: the workbench lane, not V17); judged bench pending in a quiet window.

READY: unblocks V18 (gate pending: judged bench in quiet window)
