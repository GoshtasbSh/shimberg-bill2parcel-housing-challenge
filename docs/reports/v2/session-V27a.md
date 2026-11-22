# Session V27a report: today's law wired (B11b; critical path)

This report covers Session V27a, which wires the approved rules/livelocal.yaml (ch. 2026-179, effective 2026-07-01) as the forecast "today" rules and the Live Local bill scenario (B11b; D-1.27, D-1.30). It also covers the lead's scope additions of 2026-11-15. Worktree worktrees/V27a, branch v3/V27a, base main d398ca8, scratch worktrees/V27a-scratch.

## BENCH BUDGET
Declared at WP1 BUILT. It was not declared before the code was written, so the lead may treat this as a late declaration.
- Non-Live-Local scenarios: 0 change in det wall and output bytes. Their parcels query is unchanged: the extra columns are read only when a loaded scenario has an approved parking_cut_transit_m rule.
- A run with livelocal: at most +3 % det wall. The cost is 2 more DOUBLE columns in the same parcels query, plus the parking cut.

## STEP 0
- First attempt (19:20-19:32 EST, in the worktree): invalid. I edited the worktree while it ran. 8 API run tests failed because their child processes hit a half-edited import (`8 failed, 5945 passed, 18 skipped`; make stopped before app, e2e and lint). Log: V27a-scratch/step0.log.
- Re-run on a clean detached copy of d398ca8 (V27a-scratch/base, sharing app/node_modules): see CHECKS. Log: V27a-scratch/step0b.log.

## WP1 BUILT
Tests came first: engine/tests/test_v27a_today_law.py (26 tests). It failed on import and then per test (22 failed, 2 passed with a stub), and it passes now.

1. D-1.30 today's law. rules/livelocal.yaml 0.5.1: `source.effective_date` null -> '2026-07-01' and `session_year` 2026. Cited to ch. 2026-179 s. 13: "This act shall take effect July 1, 2026." (laws.flrules.org/2026/179 p. 11, opened 2026-11-09, rules/livelocal-session-laws.yaml law ch2026-179). The header comment no longer says "every rule is pending" (V19 LOW). No rule changed: the rules list sha256 equals the L0b file (4bf1b59c..., pinned by test_no_rule_changed_since_the_l0b_approval). The clause ledger .md was regenerated; only the rules-file content hash line changed (40ae6f79 -> 539ad49b), and the csv is identical.
2. Forecast "today" rules: `b2p.dated_rules.forecast_file(day)` and `forecast_rules(day)`.
   - Before 2026-07-01, a day reads its dated file (file_on).
   - From the effective date until the (7)(p) sunset, it reads livelocal ("expires October 1, 2033", r060/r091, source.sunset_date). This holds past the session-law table's last day (2026-12-31), because that table only lists the fit and backtest years.
   - On or after 2033-10-01 the call is refused. The law after the sunset is not modelled and never guessed.
   - forecast_rules refuses a file with any pending or unsigned rule (runnable_problems). A test proves the refusal with a pending copy.
   - No forecast engine exists yet. V20, V21 and V23 call these functions.
3. Live Local bill scenario: `b2p run deterministic --scenarios livelocal` loads and runs. A pending copy is refused ("is not runnable"). Both are tested.
4. D-1.27 transit columns in a real run: before V27a, a run never read the V22 walk columns. PARCEL_COLUMNS lacks them, so r005/r006/r019/r020 were always "missing_columns" and no transit cut ever applied.
   - `scenario.rule_parcel_columns(rf)` names the distance columns of approved parking_cut_transit_m rules.
   - `pipeline.read_parcels_and_lock(extra=...)` adds them to the same query. Only names in RULE_PARCEL_COLUMNS (the Rule.distance_column literals) are allowed, so arbitrary SQL is refused.
   - The run hands the wide table only to the resolve of the scenarios that need it. Every other reader, and the parcels hash and reuse check, get the plain table, so dropping the extra columns gives exactly the plain read (tested on the sample store).
   - The consumer test V22 asked for: a real run's livelocal resolve receives walk_dist_m and hub_dist_m, r005/r006/r019/r020 are no longer missing, and adu-benchmark's resolve never sees walk_dist_m.
5. Lead scope (1), the preemption of a local per-building limit (V11d follow-up). An approved reference-op rule on max_density_du_per_acre that has its table (r033/r066, the (7)(b) density floor) sets the bill-side max_units_per_building to NaN (no limit) on the land it covers, and names the rule as the cause.
   - Statute: s.166.04151(7)(b) / s.125.01055(7)(b), F.S. 2026 (rules/livelocal-max-density.yaml statute_wording): "A municipality may not restrict the density of a proposed development authorized under this subsection below the highest currently allowed, or allowed on July 1, 2023, density ...".
   - A density rule with op set (benchmarks) or without its table lifts nothing.
   - Tested on the real Gainesville U2 row (per_building_max 4): today small_apartments is "not_allowed ... at most 4 units per building", and under the bill it is no longer refused for that reason.
   - envelope.py is not touched. The hook is in scenario.resolve.
   - Alachua effect: 0 parcels. U2 is engine class multifamily, and the Live Local rules cover commercial, industrial and mixed land only ((7)(a)). RC has no per_building_max row (V11d). The hook takes effect wherever a C/I/M district carries a per-building limit.
6. Lead scope (2), the V19 LOWs from the STATUS "V19 follow-ups" row:
   - Rule.reference and Rule.lookup_table are Slugs. A path such as "../../etc/passwd" is refused. The compiler already dropped non-slug names. Every rules/*.yaml still loads.
   - Stale "pending" header comment: fixed (item 1).
   - Parking conflict message: one wording for every case, "share rule cut2 overlaps cut on 4 parcels; cut applies there". The old text said "only cut applies" even where cut2 applied off the overlap.
   - Empty assert: test_the_unbuilt_parcel_columns_are_not_in_the_parcel_schema ended with `assert cols is not None`. It now checks that the distance_column literals are exactly the four V22 columns and that all are in the parcel schema.
   - These are L1-L4 of the lead's gate file worktrees/gate-V19-20261115.md lines 64-72 (lead message, 2026-11-15): L1 Slug, L2 header comment, L3 share wording, L4 empty assert. All four are fixed as listed. L2 changed the comment only; the effective_date and session_year edit is the separate D-1.30 item.
7. Lead scope (3), data NOT FOUND stays labelled:
   - available_parking_dist_m (r008/r095) and in_tod_area (r009/r011, r023/r026) are still unbuilt (UNBUILT_COLUMNS) and still appear in run.json rule_flags.missing_columns.
   - The ledger still says "data NOT FOUND".
   - The utility allowance stays 0, labelled as the upper bound.
   - The 2023-07-01 density vintage stays NOT FOUND (reference_not_found flags).
   - No default was added.

Files: engine/b2p/dated_rules.py, engine/b2p/pipeline.py, engine/b2p/rules.py, engine/b2p/scenario.py, rules/livelocal.yaml, rules/livelocal-clause-ledger.md, engine/tests/test_v27a_today_law.py (new), engine/tests/test_livelocal_ops.py, engine/tests/test_livelocal_wp3.py, docs/reports/v2/session-V27a.md.

## NUMBERS (real Alachua, scratch store, not judged)
- Alachua run, base d398ca8 vs V27a (all 5 benchmarks + livelocal):
  - Every output file except livelocal/options.parquet is byte-identical (sha256), funnel.json files included. run.json was not compared byte for byte.
  - In livelocal/options.parquet, 1,266 option rows on 385 parcels get the transit parking cut: r005/r019 quarter mile of a stop, with r093/r094 at 15 %.
  - Sum of parking_spaces drops from 30,823.3 to 30,061.6. cost_parking drops from $293.6 M to $279.2 M (synthetic pro forma inputs as configured).
  - Feasible counts are unchanged, because the funnel is identical.
  - hub_dist_m is NULL on all 107,934 parcels (no statutory hub in Alachua), so r006/r020 cut nothing.
  - run.json livelocal missing_columns went from {r005, r006, r008, r019, r020, r095, r009} to {r008, r095, r009}.
- Builder timings (3 rounds, alternating, load averages 18-21; not judged). The b2p total ranged 3.5-4.9 s on V27a and 3.5-5.7 s on base, with and without livelocal. read parcels was 0.46-0.65 s on V27a and 0.33-0.55 s on base. The noise is larger than any difference.
- Statute quote checked 2026-11-15 for item 8 below (Alachua County Comprehensive Plan 2019-2040, Future Land Use Element, growth-management.alachuacounty.us/compplan/futurelanduse), Policy 1.7.5.2: "The maximum allowable density within the Village Center is forty-eight (48) units per acre."

## NOT DONE
8. The 48 du/ac Alachua sensitivity: built in WP1b (below). It no longer belongs under NOT DONE (lead decision 2026-11-15).
9. A cited utility allowance schedule (W1-3) is NOT FOUND and stays 0, labelled as the upper bound, with no default. LEAD DECISION 2026-11-15: V28b shows the label, and no owner fetches the schedule now.
10. Judged bench: at the gate, in a quiet window (lead).

## CHECKS
- STEP 0 (clean copy of d398ca8, scratch exports, Node v22.22.3, 19:40-19:57 EST, load 13.9 -> 17.5). Tail of V27a-scratch/step0b.log: `5953 passed, 18 skipped, 2 warnings in 841.28s`; app `Test Files 57 passed (57)`, `Tests 757 passed | 28 skipped (785)`; e2e `155 passed (58.7s)`; ruff `All checks passed!`; `lint-hex: ok`; `exit 0`. Green.
- WP1, `make test lint` run 1 (19:57-20:08 EST): 2 failures, both stale pins of this change. docs/schemas/rules-file.schema.json lacked the new Slug pattern, and test_rdev pinned the old livelocal.yaml hash. Fixed: `b2p schemas export` and `make types` added only the two `pattern` lines in docs/schemas/rules-file.schema.json and app/src/api/openapi.json (types.ts unchanged), and the test_rdev pin moved to 539ad49b with a comment.
- WP1 run 2 (20:09-20:20 EST, load 7.5 -> 16.9): pytest `5978 passed, 18 skipped, 2 warnings in 618.18s`. App first run had `2 failed | 763 passed`: src/workbench/run-pages.test.tsx (W5, the known load flake) and src/workbench/review-page.test.tsx (W3). V27a touches no app source. Both files re-run alone gave `56 passed`, and the full app re-run at load 7.9 gave `Test Files 57 passed (57)`, `Tests 765 passed | 20 skipped (785)`. e2e `158 passed (55.2s)`.
- `make lint` before commit failed only on "types.ts or openapi.json is stale; run make types and commit them": the regenerated openapi.json was not committed yet. Re-run after commit 7b3b3a4c (20:25 EST): ruff `All checks passed!`, `lint-hex: ok`, EXIT 0.
- Targeted: engine/tests/test_v27a_today_law.py, test_livelocal_ops, test_livelocal_run, test_livelocal_wp3, test_dated_rules, test_dated_rule_files, test_live_local_distance_guard, test_rules, test_clause_ledger, test_per_lot_cap, test_benchmarks, test_pipeline: all pass. mypy is clean on scenario.py, pipeline.py and dated_rules.py.
- Zero change: the Alachua benchmark outputs are byte-identical to base (NUMBERS). test_non_live_local_outputs_equal_the_base_commit_byte_for_byte (V19 golden) passes.

## FOR THE TEAM LEAD
- LEAD DECISION in force (scope (1)): the (7)(b) density floor lifts a local units-per-building count on Live Local land. OTHER-TEAM (counsel): is a units-per-building count a "density" restriction under (7)(b)? The engine follows the lead's ruling, with the statute quoted in scenario.py.
- Owners decided (lead 2026-11-15): 8 built in WP1b; 9 stays NOT FOUND, labelled in V28b. LOW: b2p.datalock._head_lock fork (WP1b item 3).
- Judged bench in a quiet window at the gate: det wall vs the budget above, with and without livelocal.
- The scratch has a detached base copy at V27a-scratch/base (git worktree, d398ca8), used for the clean STEP 0 and the A/B. Remove it with `git worktree remove` when the gate is done.

## NEXT
- Lead: independent check (judge-land-use-planner per the fence), judged bench, merge.
- V20/V21/V23: call dated_rules.forecast_rules(day) for every forecast day under today's law.
- A data session: build available_parking_dist_m and in_tod_area. r008/r095 and r009/r011/r023/r026 then apply without engine change.

WP1 BUILT

## WP1 CHECK (lead's independent checker, 7b3b3a4c): PASS
The livelocal rules are identical to L0b, the sunset is correct, the paired Alachua run reconciles, the (7)(b) reading is sound, and L1-L4 are fixed. 4 of 5 mutants were killed. The survivor was the `table is not None` guard on the density floor; WP1b item 2 below kills it.

## WP1b BUILT (lead GO 2026-11-15, test first)
New tests: engine/tests/test_v27a_density_sensitivity.py (17 tests). RED was seen first: an import error, then each new behaviour against a mutant or the old code, as listed per item.
1. The 48 du/ac Alachua sensitivity is a run setting: `RunSettings.reference_arm`, one of `REFERENCE_ARMS = ("current", "sensitivity")`.
   - "current" is the headline and comes first.
   - The 12001 row of rules/livelocal-max-density.yaml (0.3.0) carries a cited `sensitivity` block. Alachua County Comprehensive Plan 2019-2040, Future Land Use Element, Policy 1.7.5.2: "The maximum allowable density within the Village Center is forty-eight (48) units per acre." (growth-management.alachuacounty.us/compplan/futurelanduse, fetched 2026-11-15; label: counsel O1 open.)
   - load_reftable refuses a block missing any of value, quote, section, source_url, fetched or label, on either arm.
   - Only the sensitivity arm reads it. Every parcel that reads it is flagged "SENSITIVITY, not the headline: 48 (...)" in run.json rule_flags, and the run's settings carry `"reference_arm": "sensitivity"`.
   - The headline settings JSON has no reference_arm key, so every existing run id and output byte is unchanged.
   - CLI: `b2p run deterministic --reference-arm sensitivity`; the default call is unchanged.
2. The surviving mutant: test_a_density_bound_without_a_table_lifts_no_per_building_limit, an at_least density rule with no table on the real U2 row. With the guard removed it fails (1 failed); restored, it passes.
3. The generator test crash.
   - Cause: test_the_generator_reproduces_the_committed_files called subprocess.run with the default close_fds=True, which forks. After an engine run has started the native thread pools in the pytest process, a forked child on macOS can crash before exec with returncode -11. Even `-c "print(1)"` crashed, so the child crashed before running any code.
   - It is not an env leak or shared state: the env difference was only B2P_DATA_LOCK and PYTEST_*, and removing those did not help; cwd made no difference either.
   - It depends on timing, in about half of the processes, which is why test order decided it. b2p.retention and b2p.compiler.pdf already avoid it the same way.
   - Fix: a `spawn_python` helper in test_dated_rule_files.py uses close_fds=False with the absolute sys.executable, so subprocess takes posix_spawn.
   - Proof: with the helper forced back to fork, the regression test (a livelocal run, then 6 child interpreters, then the generator) failed 4 of 4. With posix_spawn it passed 4 of 4. test_livelocal_run + test_rdev + the generator test passed 4 of 4.
   - LOW (not in my files): b2p.datalock._head_lock still forks `git` with default close_fds. In a process that has run the engine, it can return None from a crashed child. Owner: data-lock code owner, lead to decide.
4. The conflict text names only the earlier share rules whose land overlaps: "share rule c overlaps a on 2 parcels; a applies there". With several, it reads "the first of a, b applies there". With the old all-earlier logic the test fails; the two-rule text is unchanged.

Files: engine/b2p/reftables.py, engine/b2p/pipeline.py, engine/b2p/cli.py, engine/b2p/scenario.py, rules/livelocal-max-density.yaml, engine/tests/test_dated_rule_files.py, engine/tests/test_v27a_density_sensitivity.py (new), docs/reports/v2/session-V27a.md.

NUMBERS (real Alachua, scratch store): livelocal headline vs `--reference-arm sensitivity`.
- Only `fit_limit_bill` changes, on 190 option rows and 126 parcels. The binding limit moves off density on unincorporated C/I/M land.
- funnel.json is identical, so feasible counts are unchanged.
- run.json r066 flag: "12001: SENSITIVITY, not the headline: 48 (... Policy 1.7.5.2 ...); 2023 local maximum NOT FOUND".

CHECKS (WP1b):
- `make test lint` (20:42-20:58 EST; load 10.4 at start, 64.3 at end): pytest `5995 passed, 18 skipped, 2 warnings in 892.67s`. App had `5 failed | 760 passed` in src/workbench/pages, run-pages and review-page. These are the W3/W5 load flakes; V27a changes no app source, and only 2 pattern lines in openapi.json come from WP1.
- Re-run at load 64.8 to 81.8: app `3 failed | 762 passed`, the same files. e2e `158 passed (1.3m)`. `make lint`: ruff `All checks passed!`, `lint-hex: ok`, EXIT 0.
- The three app files alone at load 28.5: `Test Files 3 passed (3)`, `Tests 72 passed (72)`.
- mypy is clean on reftables, pipeline, cli and scenario.
- `make types` gives no diff (RunSettings is not in the API schema).
- Gate note: the full app suite needs a quiet-window re-run. It passed 57/57 at load 7.9 in WP1, with the same app code.

WP1b BUILT

## V27a-FIX BUILT (lead GO 2026-11-16, STATUS row "V27a scope fix"; branch v3/V27a-fix from main a5d67d62)
Gap (found by V11e): the Live Local rules had no option scope. Height, approval, parking and the set-aside therefore reached adu, duplex and townhouse rows (and single_family_detached on v3/V11e).

1. Scope words.
   - Statute, from the official 2026 text (flsenate.gov fixtures engine/tests/fixtures/compiler/statutes/166.04151-2026.txt and 125.01055-2026.txt, sha256 in SOURCES.md). s.166.04151(7)(a)1.: "A municipality must authorize multifamily and mixed-use residential as allowable uses ... if at least 40 percent of the residential units in a proposed multifamily development are rental units that, for a period of at least 30 years, are affordable as defined in s. 420.0004." s.125.01055(7)(a)1. reads the same for "A county".
   - Definitions: subsection (7) does not define "multifamily" or "mixed-use residential". Neither do s.420.0004 or s.420.503 (flsenate.gov/Laws/Statutes/2026/420.0004 and /420.503, read 2026-11-16).
   - House-type line (LEAD DECISION 2026-11-16, after my question): Florida Building Code, Residential, 8th Edition (2023), R101.2 Scope. The residential code covers "detached one- and two-family dwellings and townhouses" (codes.iccsafe.org/content/FLRC2023P1/chapter-1-scope-and-administration, read 2026-11-16 in Chrome; WebFetch got HTTP 403).
   - That page shows the July 2023 version, effective Dec 31, 2023, and marks itself "Historical version".
   - Current version (lead request, read 2026-11-16 in Chrome; no bot check): 2023 Florida Building Code, Residential, Eighth Edition, "Version: Mar 2026", effective Dec 31, 2023 (codes.iccsafe.org/content/FLRC2023P2/chapter-1-scope-and-administration). The R101.2 scope sentence has the same words, "detached one- and two-family dwellings and townhouses". Only Exception 1 changed its cross-reference (Section 419.5 -> 508.5.7), and that text is not used here.
   - The current cite is added next to the old one in livelocal.yaml scope.options_note. The file hash is now 2bb52501 (re-pinned in test_v27a_option_scope and test_rdev).
   - The clause ledger is generated from clauses and rules and holds no scope note, so only its content-hash line changed (the csv is identical). The cite lives in livelocal.yaml and this report.
2. Scope decision.
   - In scope: triplex_fourplex (labelled "statute silent; FBC R101.2 treats 3+ units as multiple-family; counsel may differ"), small_apartments and transit_multifamily.
   - Out of scope: adu, duplex, townhouse and any option not listed (V11e single_family_detached), labelled "not multifamily per statute text; counsel may differ". FBC R101.2 puts them in the one- and two-family and townhouse code.
3. Encoding only:
   - rules/livelocal.yaml 0.5.2 adds `scope.options` (an allow-list) and `scope.options_note` (the quotes and labels).
   - No rule changed: the rules list sha256 is still 4bf1b59c (pinned). The file hash was fd4c179f at cd5afb51 and is 2bb52501 after the current FBC cite (pinned in test_v27a_option_scope and test_rdev).
   - `rules.Scope.options` and `options_note` are left out of dumps when None, so every other file keeps its bytes and hash.
   - load_scenarios refuses an unknown option name.
4. Engine:
   - `pipeline.out_of_scope_options(rf)` lists every build option not in the allow-list.
   - On the bill side, `_run_side` (and the FI-31 `_before_v14a` path) give those options today's field values, today's eligibility (worded "under the bill"), no set-aside and no causing rules. The bill side then equals today for them.
   - Cost: one extra eligibility pass on the bill side, for a scenario with an allow-list only.
5. Tests (engine/tests/test_v27a_option_scope.py, 18 tests; RED first: AttributeError on Scope.options, then the pin):
   - One in/out test per option: triplex_fourplex, small_apartments and transit_multifamily in; duplex, townhouse, adu and single_family_detached out.
   - The probe is a copy of the missing-middle benchmark (it changes every option on the sample), run with and without an allow-list. Out-of-scope rows have causing_rules "" and equal today on units, status, allowed, feasible, cost_total, parking_spaces, value and residual. In-scope rows equal the run without an allow-list, column by column. Without the allow-list the rule reaches the out options (the V11e gap).
   - The run.json of livelocal shows scope.options and the note.
   - Mutant: with out_of_scope_options disabled, 1 test fails.
   - Downstream pins: test_livelocal_wp3 version 0.5.2, the test_rdev hash, and the clause ledger .md content-hash line (the csv is identical).
   - Generated files: docs/schemas/rules-file.schema.json, app/src/api/openapi.json and app/src/api/types.ts (two optional Scope fields).

NUMBERS (real Alachua, scratch store, main a5d67d62 vs V27a-FIX):
- Every benchmark file is byte-identical, adu/fees/missing-middle/parking/transit, today.parquet included. Only livelocal/options.parquet and livelocal/funnel.json differ.
- livelocal: 7,882 option rows on 5,683 parcels change, all out of scope: townhouse 5,389, duplex 2,328, adu 165. In-scope rows changed: 0 (triplex_fourplex included).
- Before the fix, 1,610 out-of-scope rows carried Live Local causing rules (townhouse 826, duplex 619, adu 165). After it, 0.
- Out-of-scope rows now equal today on units, status, feasible, cost_total and residual.
- Feasibility: 4 duplex rows that were feasible only under the Live Local bill are no longer feasible.
- Bill funnel (all options): fits 10,515 -> 10,388; feasible 452 -> 448; missing inputs 72,325 -> 72,579; eligible unchanged.
- The STATUS row said "No count changes today". The 4 duplex feasibility flips are a change.
- With triplex_fourplex out instead (my first build), 2,531 more triplex rows would have changed, and fits would have been 10,216.

CHECKS (V27a-FIX):
- Full `make test lint` under worktrees/.fulltest.lock (taken 00:25:45, released 00:51:08 EST; load 10.6 -> 31.9): pytest `1 failed, 6012 passed, 18 skipped` in 1470 s. The failure was api/tests/test_runs.py::test_cancelling_one_of_two_identical_concurrent_runs_leaves_the_other_to_publish, a deadline assertion on time.monotonic under load. V27a-FIX touches no api/ file. Run alone it passed 2 of 2 (load 32). make stopped at pytest, so the rest was run separately.
- App, e2e and lint under the lock (02:56-02:59 EST, load 10.6 -> 13.5):
  - App: `2 failed | 763 passed`, the known W3 review-page and W5 run-pages load flakes. Both files alone: `56 passed`.
  - e2e first run failed early. The re-run under the lock gave `157 passed`, `1 failed`: D2b, the known pre-existing load flake. D2b alone: `2 passed`.
  - `make lint` failed only on "types.ts or openapi.json is stale" (the regenerated files were not committed yet). After commit cd5afb51 (03:02 EST): ruff `All checks passed!`, `lint-hex: ok`, EXIT 0.
- Targeted: test_v27a_option_scope (18), test_v27a_today_law, test_v27a_density_sensitivity, test_livelocal_*, test_rdev, test_clause_ledger, test_rules, test_benchmarks, test_pipeline, test_dated_rule_files: all pass. ruff and mypy are clean.

V27a-FIX BUILT

## V27a-FIX gaps after the lead check (cd5afb51 PASS; fixes in 68554122)
1. Fee basis today.
   - Before: _fee_basis_today priced every option of a scenario's own today at the file's fee basis (benchmark 5 path). With scope.options, the out-of-scope rows' own today then differed from their bill side.
   - Test: a probe of fees-benchmark with scope.options [small_apartments], on the class-baseline fixture so rows are buildable. It was RED: causing rules on out rows, and cost differences.
   - Fix: _fee_basis_today takes the out set, and an out option keeps plain today's pro forma. Its bill side already reads plain today. Out rows now equal both the plain today.parquet and the scenario's own today.parquet on cost_total, cost_fees, parking_spaces, value and residual.
   - Mutant: removing the override fails the test.
2. Developer parking (r_dev).
   - The deterministic sides could be scoped the same way, but the draws (b2p.histograms._read_rdev) re-price the r_dev floor for every option from rdev.json and rdev.parquet. Scoping it would need draw changes.
   - Instead, load_scenarios refuses a file with both scope.options and developer_parking ("not supported"), with a test. No file in rules/ combines them. This leaves no wrong output; extending the draws is a later item if a scoped r_dev file is ever needed.
3. Misspelled option name.
   - Scope.options items are now `Literal[BUILD_OPTIONS]`. "triplex_fourplx" is refused by the model and by `b2p validate`.
   - The JSON Schema item is an enum of the six build options. types.ts now lists the six names. The load-time check stays as a second guard.
   - V11e adding single_family_detached to BUILD_OPTIONS extends the enum automatically. It stays out of scope (allow-list).

Checks (03:00-03:10 EST):
- 23 scope tests pass, the targeted set passes (338), mypy and ruff are clean.
- `make lint` EXIT 0 after 68554122.
- Spot check, Alachua: fees-benchmark options.parquet and today.parquet, parking-benchmark options.parquet and livelocal options.parquet are byte-identical to the earlier V27a-FIX run.
- No full `make test lint`: the engine change is limited to these two paths, as the lead allowed.

V27a-FIX BUILT (gaps fixed)

## TEAM LEAD REVIEW: check with others before use

Every value V27a set or decided, with its class (official / interpretation / estimate). Lead request 2026-11-16 (V27a-doc). Values come from the sources quoted; none is invented.

| row | value | code site | class | source (verbatim, URL, access date) | status |
|---|---|---|---|---|---|
| r1 | Today's law effective date 2026-07-01 (rules/livelocal.yaml source.effective_date, session_year 2026; D-1.30) | rules/livelocal.yaml source; dated_rules.forecast_file / forecast_rules | official | ch. 2026-179 (CS/CS/HB 1389) s. 13: "This act shall take effect July 1, 2026." https://laws.flrules.org/2026/179 p. 11, accessed 2026-11-09 (V15, recorded in rules/livelocal-session-laws.yaml law ch2026-179) | Built (V27a WP1); checker PASS |
| r2 | Forecast today ends at the sunset 2033-10-01; days on or after it are refused | dated_rules.forecast_file (reads rules/livelocal.yaml source.sunset_date; rules r060/r091) | official | s.166.04151(7)(p), F.S. 2026: "This subsection expires October 1, 2033." https://www.flsenate.gov/Laws/Statutes/2026/166.04151, accessed 2026-11-16 15:17 EST; same in s.125.01055(7)(p) | Built (V27a WP1); the law after the sunset is not modelled (refused) |
| r3 | (7)(b) density floor lifts a local units-per-building limit on Live Local land (V11d follow-up) | scenario.py _lift_per_building (an approved reference-op rule on max_density_du_per_acre with its table: r033 municipal, r066 county) | interpretation | s.166.04151(7)(b), F.S. 2026: "A municipality may not restrict the density of a proposed development authorized under this subsection below the highest currently allowed, or allowed on July 1, 2023, density on any land in the municipality where residential development is allowed under the municipality’s land development regulations. For purposes of this paragraph, the term “highest currently allowed density” does not include the density of any building that met the requirements of this subsection or the density of any building that has received any bonus, variance, or other special exception for density provided in the municipality’s land development regulations as an incentive for development. For purposes of this paragraph, “highest currently allowed, or allowed on July 1, 2023,” means whichever is least restrictive at the time of development." https://www.flsenate.gov/Laws/Statutes/2026/166.04151, accessed 2026-11-16 15:17 EST (same words as engine/tests/fixtures/compiler/statutes/166.04151-2026.txt). The county twin s.125.01055(7)(b) reads the same for "A county" and "unincorporated land in the county". | ACCEPTED as interpretation pending counsel (OTHER-TEAM): is a units-per-building count a "density" restriction under (7)(b)? |
| r4 | Live Local option scope: in triplex_fourplex, small_apartments, transit_multifamily; out adu, duplex, townhouse and any unlisted option (single_family_detached) | rules/livelocal.yaml scope.options and options_note; pipeline.out_of_scope_options, _run_side, _fee_basis_today | interpretation | s.166.04151(7)(a)1., F.S. 2026: "A municipality must authorize multifamily and mixed-use residential as allowable uses" (https://www.flsenate.gov/Laws/Statutes/2026/166.04151, accessed 2026-11-16 15:17 EST); no definition of "multifamily" or "mixed-use residential" in s.166.04151, s.125.01055, s.420.0004 or s.420.503 (https://www.flsenate.gov/Laws/Statutes/2026/420.0004 and /420.503, accessed 2026-11-16); Florida Building Code, Residential, 8th Edition (2023), R101.2 covers "detached one- and two-family dwellings and townhouses" (https://codes.iccsafe.org/content/FLRC2023P2/chapter-1-scope-and-administration, Version Mar 2026, effective Dec 31, 2023, accessed 2026-11-16; same words in the Jul 2023 version FLRC2023P1) | LEAD DECISIONS 2026-11-16; labels in the file: triplex_fourplex "statute silent; FBC R101.2 treats 3+ units as multiple-family; counsel may differ", others "not multifamily per statute text; counsel may differ" |
| r5 | 48 du/ac Alachua (unincorporated) density sensitivity; the headline stays 24 | rules/livelocal-max-density.yaml row 12001 sensitivity block; reftables.load_reftable(arm); RunSettings.reference_arm "sensitivity"; CLI --reference-arm | official value, used as a sensitivity | Alachua County Comprehensive Plan 2019-2040, Future Land Use Element, Policy 1.7.5.2: "The maximum allowable density within the Village Center is forty-eight (48) units per acre." https://growth-management.alachuacounty.us/compplan/futurelanduse, accessed 2026-11-15 | Built (V27a WP1b), labelled SENSITIVITY, never the headline; counsel O1 (OTHER-TEAM): base allowance or special exception |
| r6 | Set-aside utility allowance: NOT FOUND, 0 USD per month (the upper bound of the cap rent) | setaside.py (utility allowance label); scenario.rule_data_gaps | estimate (NOT FOUND) | No cited utility allowance schedule was opened (V19 W1-3). The cap rent itself cites HUD FY2026 Income Limits (rules/livelocal-rent-cap.yaml) | NOT FOUND, labelled, no default beyond the 0 upper bound (LEAD DECISION 2026-11-15); V28b shows the label; no owner fetches it now |

READY: unblocks V30, V35 (V27a-FIX gate pending: lead quiet judged A/B, merge)
