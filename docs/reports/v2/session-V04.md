# Session V04: run_hash and fingerprint

Session V04 report: tree hash, run_hash with methods map, 64-hex run ids, verified reuse, numeric fingerprint, near_ties, cross-machine CI. Written by the V04 session lead in caveman style (STATUS Decisions "Caveman style"). Branch v3/V04 from 2fd9ce8 (main with V03, V05a, V05b merged).

## BENCH BUDGET (written before any change)
- Before = bench/baseline.json on main (session V05b, parent dab92ea, engine_tree 9d398a2c882309f145ffbdc42c56233d53915807). Same engine as branch start 2fd9ce8.
- WP1 budget (`estimate`, design choice): tree hash once per process <= 50 ms warm on the M2; run_hash per run <= 5 ms; no per-stage regression beyond the D-1.35 gate on any stage.
- WP2 budget: reuse check (fingerprint verify of an existing folder) <= 100 ms on the Alachua run; no per-stage regression.
- WP3 budget: fingerprint + near_ties write <= 2% of run wall on Alachua; no per-stage regression.
- Load at session start 4.31 (1-minute): judged bench "not judged, load 4.31" until load <= 4.

## DONE
Commits (local, not pushed; author GoshtasbSh): 410c3cc WP1, 5da44e9 WP2, db2ca90 rule, fc4e79f WP3, 7f1cc18 WP3 round 1.

WP1 tree hash + run_hash + 64-hex validation + A2-M2 methods map (ARCH-4, D-3.3, D-1.34, TALLY-R2 A11).
- engine/b2p/treehash.py (new): sha256, domain tag `b2p-tree-v1\0`, 8-byte length prefix on path and bytes, sorted POSIX paths of b2p *.py + package data. Skips `__pycache__`, `*.pyc`, `*.pyo`, dot paths. Refuses a symlink and a tree without uv_lock.sha256. `package_tree_hash()` cached once per process. Never reads git.
- engine/b2p/uv_lock.sha256 (new package data): sha256 of uv.lock, so wheel and source agree. tools/uv_lock_digest.py (new) `--check` in `make lint`, `make uv-lock-digest` rewrites.
- engine/b2p/runhash.py (new): run_hash = sha256(canonical JSON {inputs, lock_sha, engine_version, tree_hash, methods}). No path, no time. Refuses missing/empty/partial methods map or unknown field. Provisional resolver `METHODS_VERSION = "0.1.0-provisional"`: option_choice_max_surplus true -> `option_rule=max_g`, false -> `max_units` (histograms.py "most units"); demand_ceiling_enabled true -> `demand_ceiling=bebr_identity`, false -> `none`. V17 replaces it with methods.py and keeps the ids.
- engine/b2p/runs.py run_simulation, engine/b2p/pipeline.py run_deterministic_with_parcels: folder name = run_hash. lock_sha read up front (`store_lock_sha`); mid-run regeneration refusal kept. Old `"data": str(root)` and the timestamp left the identity. Manifest/run.json gain run_hash, tree_hash, methods. reproduce compares run_hash.
- api/b2p_api/runs.py: `RUN_ID_RE = re.compile(r"[0-9a-f]{64}")`, fullmatch before any path; symlink + parent containment check kept. retention._RUN_ID accepts 64-hex and the legacy form (gc keeps pinning pre-V04 runs).
- Regenerated app/src/api/types.ts, docs/schemas/run-manifest.schema.json.

WP2 verified reuse + concurrent identical runs (ARCH-4 FA2').
- engine/b2p/reuse.py (new): check_nonce (hex 8-64), scratch_path `.tmp-<run_hash>-<nonce>`, verify_run_folder, publish_or_reuse. Nonce = API job id (`_run_work` passes `ctx.job_id`), else uuid4 hex.
- engine/b2p/io.py: move_dir_new, no-replace rename (macOS renamex_np RENAME_EXCL, Linux renameat2 RENAME_NOREPLACE); EEXIST onto an empty dir too. Fallback maps ENOTEMPTY/EEXIST to FileExistsError.
- engine/b2p/retention.py: draft stores run_id and exact scratch abspath; publish_once under the generation lock (shared, BUG-1 kept); sweep acts only via the stored path (samefile). start_run, publish_run, pins, .run-roots unchanged.
- Existing final folder: verify then return; mismatch = hard error, folder untouched. Loser of a race deletes its scratch and returns the winner.

WP3 fingerprint + near_ties + cross-machine CI (ARCH-5, held item 3).
- bench/cross_machine_rule.yaml committed in db2ca90 BEFORE any cross-machine test: default 1e-12 relative (`estimate`), near_ties window 1e-9 (`estimate`), overrides only for solver/fit outputs at measured spread x 10 with reason, never silent. overrides: [] today.
- engine/b2p/numprint.py (new): per-column fingerprint (rows, nulls, nan/inf counts, min/max, CRC-32, sha256 digest), Ties collector, compare_runs (per-value compare under the rule; fails closed when a difference cannot be placed on a listed tie).
- near_ties steps: option (histograms.py), feasible (pipeline.py), verdict and settle (simulate.py). Ties never change outputs (tested, byte-equal on/off).
- run.json and manifest.json gain fingerprint, near_ties, near_ties_window_rel, store_fingerprint, store_stamp. verify_run_folder checks the fingerprint and a fast content store fingerprint (sha256 of b2p.duckdb(+.wal) and every parquet a view reads; fallback to parcels read).
- `b2p fingerprint compare A B [--rule]` (exit 0 pass, 1 differ, 2 unreadable); public.py exports compare_runs, load_rule, Comparison. `make fingerprint-sample`.
- .github/workflows/ci.yml: jobs `fingerprint` (matrix ubuntu-latest, macos-14) and `fingerprint-compare`.
- Round 1: comparator scenario from the manifest scenario list (fail closed); one-pass option margins; feasible mask; prints and ties on a side thread.

Tests added: engine/tests/test_treehash.py, test_runhash.py, test_reuse.py, test_numprint.py, test_reuse_fingerprint.py; additions in test_retention.py, test_pipeline.py, test_runs.py, test_io.py, test_simulate.py, api/tests/test_runs.py.

## NOT DONE
- Cross-machine proof (ubuntu x86 vs macOS arm64, same run_hash and 1e-12 agreement) is unproven until CI runs the new jobs on push. Session cannot push. The merge-gate CI run proves or fails it (owner: project lead at merge; any widened override goes through the rule, never silent).
- CI compare job downloads artifacts with `gh run download` (actions: read); no pinned sha for actions/download-artifact exists in the repo. Marked `TODO(V04)`. CARRYOVER -> V03c (pins and CI audit).
- API cancel route does not exist (V08). Engine-level cancel of one of two identical runs is tested. V08 gate must show its cancel uses the draft's stored scratch path. CARRYOVER -> V08.
- run.json/answers.json schema field `methods_ref` (A2-M2 V09 part): V09.
- D-1.34 "refuse a dirty tree": not in the V04 gate cells; not built. Tree hash already makes code identity independent of git.
- LOW atom ids for verdict/settle use a position index (`#i`); content ids would hold floats. Kept.

## BUGS
- WP1 found: rerun into the same deterministic folder died with OSError 66 in os.replace -> no existing-folder check before publish -> WP1 refusal, then WP2 reuse -> test_a_rerun_into_the_same_folder_reuses_it.
- WP1 checker M1: killed run left `.tmp-<hash>`, blocked identical rerun with "[Errno 17] File exists" -> scratch named only by run_hash -> nonce scratch `.tmp-<run_hash>-<nonce>` -> test_reuse M1 tests.
- WP1 checker M2: second identical API run failed `run_failed` "already exists" -> refusal by design in WP1 -> verified reuse -> api test_a_second_identical_run_reuses_the_first_run_folder.
- WP1 checker L1: tree hash followed symlinked files -> is_file/read_bytes follow links -> refuse symlinks -> test_treehash symlink tests.
- WP2 checker LOW-1: fallback rename raised OSError 66 instead of reuse -> os.replace ENOTEMPTY -> map to FileExistsError -> test_reuse_fingerprint fallback test.
- WP2 checker LOW-2: tampered chunk counties `[[11]]` crashed with TypeError -> unguarded set() -> ReuseError -> test_reuse_fingerprint bad counties tests.
- WP3 checker (CONFIRMED, round 1): comparator passed with exit 0 a +1000 change in funnel.json `$.adu-benchmark[3].count` (scenario without ties) -> walk() set scenario only for tied scenarios, place(None, None) matched every tie -> scenario from run scenario list, place fails closed -> test_difference_in_a_scenario_without_ties_fails, test_unattributable_json_difference_fails, test_an_unattributable_place_has_no_ties.

## BUGS (merge gate, fix round)
- Project lead judged bench RED: `sample_simulate total 0.169 -> 0.190 (+12.4%, allowed +10%) REGRESSION` (results 20261107T114732Z.json, ae4a2e8). Stage sum fell, so the time sat outside named stages. Cause: V04 opened the store 4 times per simulate run (up-front lock sha, chunk parcels, ceilings, store-file list in a side thread) where main opens it 2 times; the first open also moved the lazy `import duckdb` (about 24 ms) from the chunk stage to before it. Fix: one read-only store connection per run serves the lock sha, every chunk's parcels, the ceilings and the store file list; closed after the ceilings read. Deterministic runs: one connection for lock sha and parcels. The store is rebuilt by rename, so the open file is one data generation for the whole run. Stamp check now inline (stat calls only), side thread removed. Tests: test_simulation_opens_the_store_once, test_deterministic_opens_the_store_once (failed first: 4 and 2 opens).
- Independent checker MEDIUM: a `.DS_Store` inside `<run>/deterministic/` made every later identical run refuse reuse (`deterministic/.DS_Store is not a run folder`) -> reuse._chunk_folders checked every entry -> skip names starting with "." as numprint._load does -> test_reuse_skips_dot_files_in_deterministic (failed first).
- Independent checker BLOCK (CONFIRMED, wrong output) on the one-connection change: the run read the lock sha once and every chunk re-read it on the same connection, so the "store rebuilt" check could never trip; views read Parquet by path at query time, so after a rebuild between chunks chunk 12 held new-store parcels (hash 0876984d716a) under the old lock sha. ae4a2e8 refused it. The comment "one generation throughout" was false for Parquet-backed views. Fix: at open (side thread) the store files are stamped (inode, size, times of b2p.duckdb and each Parquet file the views read) and b2p.duckdb's inode is checked before and after, so the open file is the stamped one; the stamp is re-checked before each chunk read, after the ceilings read and before publish; a change raises REBUILT. A store whose files cannot be listed gets no stamp and falls back to one connection per read with each chunk comparing its own lock sha (as before V04). Also covers checker L1 (gc freeing the old generation between open and the pin: checked before the first read). Tests (failed first): test_a_store_rebuilt_between_chunks_is_refused (new store and lock; Parquet only), test_a_store_without_a_stamp_reads_on_fresh_connections. Checker repro rep.py now raises REBUILT.
- Checker L2: gc.freeze/unfreeze no longer undo a caller's freeze. The interpreter starts with 375 objects frozen, so a plain "count > 0" test would have turned the freeze off for every run; instead a module counter shares one freeze among concurrent runs (given back when the last ends) and a count above the start baseline with no run active means a caller froze, which is left alone. Test: test_a_run_keeps_a_callers_gc_freeze.

## BENCH
- Machine: fixed M2 (bench machine). Baseline parent dab92ea (V05b, engine_tree 9d398a2c882309f145ffbdc42c56233d53915807).
- `make bench SESSION=V04` at head 7f1cc18: `bench: load 4.37 above cap 4.0: not judged (exit 7)`. Not judged, load 4.37. Project lead runs the judged bench and refreshes baseline.json at the merge gate (bench-when-quiet.sh).
- WP1 hashing cost: tree hash cold 2.0-2.9 ms (budget 50 ms), warm cached 0.33 us; run_hash 22.7 us (budget 5 ms); store_lock_sha up front 7.0 ms once per run. Kept.
- WP2: full Alachua run 1.526 s before, 1.470 s after (median of 3, noise); reuse (second identical run) 0.219 s; verify 185-250 ms (over the 100 ms estimate) -> fixed in WP3.
- WP3: verify_run_folder 196.6 -> 36.7 ms (simulation), 180.5 -> 35.3 ms (deterministic); checker 35.9 / 33.5 ms. Budget 100 ms met.
- WP3 overhead first build: +5.0% median paired, 95% CI [3.85, 9.8] at load 2.9-3.7: over 2% -> round 1.
- WP3 overhead after round 1 (checker, 13 pairs at load 3.57-3.98, judged): process wall +0.37%, 95% CI [-0.46, +1.38]; internal duration_s +1.75% [-0.45, +2.05]. Budget 2% met (thin on internal duration). CPU overhead about +3.6% (115 ms) runs off the critical path. Kept.
- Outputs byte-identical between fc4e79f and 7f1cc18 (14 files, fingerprints, 247 near_ties in order).
- Merge gate (project lead, judged at ae4a2e8, load < 3.5): `sample_simulate total 0.169 -> 0.190 (+12.4%, allowed +10%) REGRESSION`; process wall -1.8% ok. Fixed this round (see BUGS, merge gate).
- Fix before/after, same synthetic sample store, 11 alternating rounds, median run.log ms (not judged, load 3.1-4.0): base main 2fd9ce8 / ae4a2e8 / fix. total 188 / 208 / 195 (ae4a2e8 +10.6%, fix +3.7%). deterministic and histograms 138 / 122 / 117; draws and simulation 15 / 18 / 12; aggregation and tornado 12 / 12 / 12; write results 1 / 2 / 2. Store opens per one-chunk simulate run: main 2, ae4a2e8 4, fix 1. Each open about 6 ms; first open in a process also pays `import duckdb` about 24 ms.
- `make bench SESSION=V04` after the fix: `bench: load 6.17 above cap 4.0: not judged (exit 7)`. Not judged, load 6.17. Project lead runs the judged one.
- Judged bench at merge 4f45108 (project lead, start load 3.22, 4 sessions opening): `sample_simulate total 0.169 -> 0.189 / 0.193` (+11.8% / +14.2%) RED; named stages 0.139 s, so about 50 ms outside named stages vs about 21 ms on main.
- Fix round 2, per-step wall timers on the bench sample (main 5524f3b vs V04 4f45108, fresh process each, unjudged load 3.2-4.0, median of 9): store open with the first `import duckdb` 31.4 ms (main: inside the chunk read, deterministic stage) vs 29.3 ms (V04: before the first stage, unstaged); store_files 0 vs 4.3 ms; run_identity (tree hash) 0 vs 2.5 ms; numprint json_print 0 vs 1.0 ms; chunk store print 0 vs 0.8 ms; publish_or_reuse 0 vs 0.6 ms; lock_sha_of 0.5 vs 0.8 ms. Everything else within 1 ms. The about 30 ms unstaged is the store open moved ahead of the stages (needed: the lock sha names the run); the new V04 work is about 10 ms.
- Fix: the store open, lock sha, store file list and tree hash run on one side thread started at run start, while the main thread loads assumptions, rules, file and layer inputs (about 20-30 ms of Python); the run is named after both finish. An input error still raises first and the side thread's connection is closed (test_a_bad_input_closes_the_side_thread_store_open); a missing store still fails (test_a_missing_store_still_fails_the_run). Outputs unchanged (same run_hash, reuse tests pass).
- Before/after, same flow as the bench case (fresh `b2p run simulate` process per run, cwd the tree's repo, synthetic sample store, 11 alternating rounds, median, unjudged load 4.3-5.1): total main 5524f3b 194 ms / V04 4f45108 202 ms / fix 193 ms; deterministic and histograms 142 / 122 / 120; draws and simulation 16 / 12 / 10; process wall 1035 / 1062 / 985 ms. Unstaged 23 / 54 / 49 ms (the open still sits before the stages, now overlapped with input loading).
- Judged bench at 4e6a24e (project lead, start load 3.39): sample_simulate GREEN (total 0.169 -> 0.175, +3.6%; process wall +0.5%). New RED: `alachua_simulate_1024 aggregation and tornado 0.012 -> 0.023 / 0.024 (+92% / +100%, allowed +16.7%)`.
- Fix round 3 cause: not near-tie work. Timed in one real Alachua run (1024 draws): tornado with ties 10.1 ms vs ties=None 10.5 ms; _Near.settle, draws, done and Ties.add 0.2 ms together. The stage is bimodal: V04 runs show aggregation 12-13 ms or 21-32 ms, and write results 1-2 ms or 16-31 ms. gc callbacks show why: V04 makes more Python containers (chunk run.json with its fingerprint, result JSON fingerprints, near_ties), so a second full (gen2) collection, 14.5-27.8 ms, lands near the end of the run, inside aggregation or write results; main stays under the gen2 threshold until the run ends.
- Fix: run_simulation freezes the objects alive at its start out of the cyclic collector (gc.freeze) and gives them back after (gc.unfreeze, also on error). A full collection during the run then scans only run objects; with it, 3 of 3 traced runs had no gen2 collection inside the run. Reference counting frees memory as before; both calls are constant time. Test: test_a_run_freezes_old_objects_out_of_gc_and_gives_them_back.
- Before/after on real Alachua, `b2p run simulate --counties 11 --draws 1024`, fresh process, alternating, median, unjudged load 6.4-7.6 (noisy): round A (7): total main 56d7074 1520 / 4e6a24e 1569 / fix 1631 ms; aggregation 13 / 13 / 13; write results 1 / 18 / 2. Round B (9): total 1405 / 1483 / 1449 ms; aggregation 12 / 13 / 13 (outliers over 20 ms: main 0, 4e6a24e 2 of 9, fix 1 of 9 at load 7.6); write results 1 / 16 / 2. Outputs (14 hashes), fingerprint and all 247 near_ties identical between 4e6a24e and fix.

## NUMBERS
- Real (Alachua, CO_NO 11, 107,934 parcels in the deterministic read, default 5 scenarios): near_ties 247, all step "option", margin 0.0, all transit-benchmark/12001; feasible, verdict, settle 0. Deterministic run near_ties 0.
- Real: chunk run.json fingerprint 28,741 bytes compact; run.json 61 KB; manifest fingerprint 442 bytes; manifest.json 70 KB (about 45 KB near_ties).
- Real: store fingerprint 72 MB, 19 files, about 24-27 ms warm.
- Real: two Alachua runs, compare passes over 106,856,185 values in 2.4 s.
- Synthetic sample: two runs in different folders, same run_hash, byte-equal fingerprints, compare "pass: 14 outputs, 41,125 values compared".
- Synthetic: 4 spawned processes x 5 repeats, identical runs: one folder, 0 `.tmp-*`, publish_once 1 True / 3 False per repeat.
- Hostile API ids (checker): 234 requests, 18 ids x 13 routes, all 404.
- Wheel == source tree hash: `uv build --wheel --offline --package b2p` about 0.34 s; equal.

## CHECKS
- `make test lint` after fix round 4 (store stamp checks, gc freeze counter), exit 0: pytest `3901 passed, 1 skipped, 2 warnings in 352.32s`; vitest `Tests 354 passed | 9 skipped (363)`; e2e `31 passed (15.4s)`; ruff, mypy (80 files), uv-lock-digest, NOTICE, lint-hex ok. Stamp check cost: median 0.052 ms (p95 0.166) on the real Alachua store's 20 files, 0.045 ms on the sample's 21; a one-chunk run does 3 checks plus one stamp and two stats at open, about 0.2 ms. Paired bench timing not run: load 4.73 (> 4), not judged.
- `make test lint` after fix round 3 (gc freeze during a simulation), exit 0: pytest `3897 passed, 1 skipped, 2 warnings in 340.87s`; vitest `Tests 354 passed | 9 skipped (363)`; e2e `31 passed (16.3s)`; ruff, mypy (80 files), uv-lock-digest, NOTICE, lint-hex ok. Re-bench not run: load 10.79.
- `make test lint` after fix round 2 (side-thread store open), exit 0: pytest `3896 passed, 1 skipped, 2 warnings in 345.52s`; vitest `Tests 354 passed | 9 skipped (363)`; e2e `31 passed (16.6s)`; ruff, mypy (80 files), uv-lock-digest, NOTICE, lint-hex ok. Re-bench not run: load 7.56.
- `make test lint` after the merge-gate fix round, exit 0: pytest `3832 passed, 2 warnings in 329.41s`; vitest `Tests 354 passed | 9 skipped (363)`; e2e `31 passed (13.8s)`; ruff `All checks passed!`; mypy `Success: no issues found in 77 source files`; uv-lock-digest match; NOTICE ok; `lint-hex: ok`.
- `make test lint` at 7f1cc18, exit 0: pytest `3829 passed, 2 warnings in 314.93s`; vitest `Tests 354 passed | 9 skipped (363)`; e2e `31 passed (15.0s)`; ruff `All checks passed!`; mypy `Success: no issues found in 77 source files`; `uv-lock-digest: engine/b2p/uv_lock.sha256 matches uv.lock`; NOTICE ok; `lint-hex: ok`.
- ARCH-4 gate: same hash on two machines PENDING CI (path-independence proven on one machine: other out folder and other data root give the same run_hash); editing one engine file changes run_hash PASS; editing package data changes it PASS; .pyc present/absent same hash PASS; wheel == source PASS; cancel one of two identical concurrent runs, other completes PASS (engine level; API cancel route is V08); two identical concurrent CLI runs no collision PASS; second identical run returns first folder PASS; concurrent identical runs one folder no `.tmp-*` PASS; refusals `../`, 63, 65 chars, upper-case hex, symlinked run dir PASS.
- A2-M2 gate: one slot changed -> different run_hash PASS; same map -> same run_hash PASS; config without map refused PASS; hashing cost inside WP1 bench PASS.
- ARCH-5 gate: comparator fails any difference outside near_ties PASS (after round 1); listed-atom differences reported with count and size PASS; cross-machine CI run PENDING (merge gate).
- Held item 3: rule committed db2ca90 before test; unchanged through 7f1cc18 (git log empty) PASS.
- Agent runs: 8 of 8 (WP1 Software Architect / AI-Generated Code Security Auditor PASS; WP2 Workflow Architect / Reality Checker PASS; WP3 Model QA Specialist / Statistician FAIL; round 1 Model QA Specialist / Statistician PASS).
- `graphify update .`: run, "No code-graph topology changes detected".
- Skills used: caveman, find-skills (no new skill installed; best match under 10 installs), python-patterns, python-testing-patterns, superpowers:test-driven-development, superpowers:systematic-debugging, python-performance-optimization, superpowers:verification-before-completion.

## FOR THE TEAM LEAD
1. Merge gate: judged `make bench` at load <= 4 and new baseline.json; CI must run the new `fingerprint` (ubuntu, macos-14) and `fingerprint-compare` jobs green. A red compare is the first real cross-machine number: widen only per bench/cross_machine_rule.yaml (solver/fit outputs, spread x 10, reason), never silently.
2. TEAM NOTE (behaviour change): run folders are now 64-hex run_hash names. Pre-V04 timestamp-named runs no longer list or open in the API (404); gc still pins them. If any real workspace holds old runs, re-run them.
3. TEAM NOTE (behaviour change): reproduce now fails on any engine code, package data or uv.lock change (run_hash differs), even when outputs match. ARCH-4 intends this.
4. TEAM NOTE: legacy store (lock_sha None, the real Alachua store today): a store content change keeps the same run_hash, so every identical rerun hard-errors ("store content ... differs") until the old run folder is removed. Matches "mismatch = hard error"; rebuild the store under data.lock to give lock_sha.
5. TEAM NOTE: engine runs append the run root to data/.run-roots and write a cache data/.store-digest in the data folder. Checker runs added 7 temp roots (folders deleted since) to the real bill2parcel/data/.run-roots; prune if wanted.
6. TEAM NOTE: macOS subprocess started after duckdb/pyarrow import segfaulted about 1 in 5 in one builder's ad-hoc runs (existed before V04); full-suite order passes.
7. Decided by team lead 2026-11-07 (Decisions rows by project lead): comparator LOWs L1-L3 go to V09. Was (LOW, comparator scope): L1 a difference in a `today` block of a JSON output (state.json, counties.json, chunk funnel.json) in a tied scenario passes as a bill tie; the same cause also fails today.parquet and untied scenarios, so a run still fails. L2 identity keys (`scenario`, `county_fips`, `proxy_zoning`) in a tied row pass as tie diffs; should compare exactly. L3 any tied scenario/county number is covered by any tie in it (accepted design). Suggested owner: V09 (schema) or a V04b fix run.
8. Decided 2026-11-07: list all 247 exact ties in full. Was: 247 exact option ties (margin 0) on Alachua take about 45 KB per manifest. List in full (today) or collapse?
9. Decided 2026-11-07: the near-tie window stays out of run_hash (recorded in run.json only).
10. LOW notes not fixed: verify accepts extra unlisted files in a run folder; sweep never removes a draft whose recorded path moved (disk leak, by design); error text in API job failures holds absolute server paths; non-UTF-8 or NFD/NFC file names in the package would crash or differ (none today); stray files hatch would exclude still count in the source hash (none today); no real-data run exercises feasible near ties.
11. Commit, merge and push need your OK. Local commits on v3/V04 only (WP1, WP2, rule, WP3, round 1, report, merge-gate fix round); nothing pushed.
12. Merge gate after the fix round: judged `make bench` again (sample_simulate total). Not judged here: load 6.17.

## NEXT
V08 (job cancel must use the draft's stored scratch path; reuse returns the same run_id), V09 (methods_ref, run.json/answers.json map, near_ties/fingerprint schema), V17 (methods.py replaces the provisional resolver, keeps ids option_rule=max_g/max_units, demand_ceiling=bebr_identity/none). V03c: pin actions/download-artifact for the fingerprint-compare job.

SKILLS USED: caveman, find-skills, python-patterns, python-testing-patterns, superpowers:test-driven-development, superpowers:systematic-debugging, python-performance-optimization, superpowers:verification-before-completion
READY: unblocks V08, V09, V17
