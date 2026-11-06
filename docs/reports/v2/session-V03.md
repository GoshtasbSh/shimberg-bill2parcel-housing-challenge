# Session V03 report: data.lock, licence gate and CI dependency audit

This report records what session V03 (data track DT-1, ARCH-3) built, checked and left open on 2026-11-05 and 2026-11-06.
Session V03 wrote it. Nothing is committed or merged; two gate items are red, so the session ends BLOCKED.

## DONE

All work is uncommitted in worktrees/V03 (branch v3/V03, base main 44b6c63). Agent runs used: 8 of 8 (WP1 builder + checker, two WP1 review rounds, WP2 builder + checker).

WP1 (built, gate red, see CHECKS):
- engine/b2p/manifests.py: `classify_licence` with classes refused, share-alike, fetch-only, public-record, attribution, permissive, unclassified; NFKC + casefold; NC/ND and share-alike matched before any permissive or "cc by" match (FI-2); restriction words (commerc, profit, resale, deriv) make a text refused unless inside an allow phrase; `ships()` true only for permissive and attribution (D-4.9); `license_problem` refuses a refused class even with free_path (D-2.4). CountyFips is `^[0-9]{5}$` plus STATE_FIPS {09 CT, 12 FL, 49 UT} cited to U.S. Census Bureau ANSI/FIPS state codes, https://www.census.gov/library/reference/code-lists/ansi.html, accessed 2026-11-05, "State" table.
- engine/b2p/datalock.py (new): strict LockRow/DataLock models, canonical JSON, lock_sha = sha256 of the file bytes, append-only writer (refuses edits, removals, refused/unclassified rows, class mismatch), `layer_dir`, immutable generations (data/objects/<layer>/<sha>/, data/gen/<lock_sha>/<layer> relative symlinks, data/current pointer swapped by rename), `commit_fetch` (hard links for untouched counties, lock rows written before the pointer swap), `b2p data adopt` (synthetic only), one rename helper `replace_path` for the later b2p.io swap.
- data.lock (new): zero rows, `{"entries": [], "schema_version": 1}` (team lead decision 2026-11-05: no seeding).
- `b2p data verify [--previous FILE]` and `b2p data adopt` in engine/b2p/cli.py; `verify_lock`, `layer_dir`, `classify_licence`, `ships` in b2p.public.
- Readers moved to `layer_dir` with legacy fallback (team lead decision 2026-11-05: no migration of real data): store.py, parcels.py, registry.py, layers/nal-dor/fetch.py, layers/millage-dor/fetch.py. Runs record `lock_sha` in run.json and RunManifest (not in the run id; that is V04). Store writes a `b2p_lock` table.
- Regenerated docs/schemas/county-result.schema.json, run-manifest.schema.json and app/src/api/types.ts.
- Tests: engine/tests/test_licence_classes.py, test_state_fips.py, test_datalock.py, test_data_gen.py, test_data_verify.py, test_run_lock_sha.py; conftest.py points B2P_DATA_LOCK at a temp file per test.

WP2 (built, gate red, see CHECKS):
- engine/b2p/retention.py (new): run draft `.tmp-<id>/run.json` (lock_sha, pins, pid, process start time, host, started_at), live rule, `b2p runs sweep`, `b2p data gc [--dry-run] [--runs DIR] [--worktrees DIR]` with pins from data/current, the store, published runs, live drafts, main and worktree working-tree data.lock, every local branch's data.lock, and an empty `job_record_pins()` hook for V08. GC fails closed on any unreadable pin source, holds data/.gen.lock, and refuses a linked worktree, a folder without .git and a data folder that is not the main checkout's.
- engine/b2p/notice.py (new) and NOTICE (new): `b2p data notice [--check]`; `make lint` runs the check (about 0.45 s warm). One test compares NOTICE with the render of data.lock (V28 adds the provenance panel to it).
- pipeline.py makes the run id and .tmp folder before the parcel read and writes the draft; runs.py writes one draft per simulation and removes it before publish.
- Tests: engine/tests/test_retention.py (32), test_notice.py (3).

Changed old tests (each for a spec reason): test_registry.py (proprietary text with free_path is now refused, D-2.4), 18 layer and registry-fetch tests read fetched data through `layer_dir`, test_registry_fetch_stop and test_registry_fetch_second_stop hook `commit_fetch`, synth.copy_real_layers gives refused or unclassified copied manifests a synthetic "public domain" text, api/tests/conftest.py gives the fake layer a source_url, api/tests/test_layers.py asserts the object path.

## NOT DONE

- WP1 classifier gate (BUG-E): CARRYOVER -> V03b (new session; redesign as a positive allowlist, see FOR THE TEAM LEAD 2).
- WP2 GC fixes F1 and F2 (and MED F3 to F5): CARRYOVER -> V03b.
- WP3 CI audit job (pip-audit, pnpm audit --audit-level high, licence allowlist over sbom/*.cdx.json, pin upgrades): CARRYOVER -> V03c, by team lead decision 2026-11-06 (run cap).
- Real data.lock rows: none, by team lead decision; each layer's next fetch writes its rows (V06 parcels, V11a, V11b, V12).
- Migration of the real data folder to generations: not run, by team lead decision; `b2p data adopt` exists for the team lead to run on main later.
- Bench: not judged (load above cap), see BENCH.
- Job-record GC pin: V08 (as planned).

## BUGS

- Licence classifier BUG-A: "CC-BY-NC4.0", "CC BY (NC)", "CC-BY/NC" classed attribution and shipped -> separators did not split letters from digits and punctuation -> letter and digit runs as words -> test_every_spelling_of_nc_and_nd_is_refused.
- BUG-B: "public domain except commercial use prohibited" permissive -> no commercial-restriction rule -> restriction words refused unless allowed -> test_commercial_restrictions_are_refused_over_permissive_words, test_any_restriction_word_is_refused.
- BUG-C: CC URLs (by-nc, by-nd) and glued forms unclassified, free_path admitted them -> "by nc" rule without "cc" -> same tests.
- BUG-D: fullwidth "CC BY-ＮＣ" attribution -> no NFKC -> NFKC before casefold -> test_any_restriction_word_is_refused.
- CountyFips accepted Unicode digits -> `\d` -> `[0-9]` -> test_state_fips.
- OPEN BUG-E (WP1 round 2 check): a restriction written after an allow phrase still ships, e.g. "MIT; commercial use permitted solely for government" -> permissive, ships True; "Public domain; may not be sold" and "MIT; no modifications" -> permissive. Cause: allow phrases are lifted by a denylist of following words, and punctuation is dropped (manifests.py:215-218, :239-242). Not fixed (review rounds used up).
- OPEN F1 (WP2 check): a `.tmp-<id>` published between GC's folder listing and its draft read loses its pin (retention.py:550-571); repro with real processes in 1 of 68 GC passes. Fix: a vanished .tmp raises PinError.
- OPEN F2 (WP2 check): runs under `<worktree>/workspace/sample` are not scanned (retention.py:573-579, :524). Fix: add each checkout's workspace/sample.

## BENCH

- Before: bench/baseline.json on main (session V02b, machine 47cb8b30a5dfd124, Apple M2, engine_tree ba0709e2659ed3e99dac17dfd4c7d81f53029c14 = `git rev-parse HEAD:engine` at 44b6c63, parent edc1936).
- After: `make bench` on 2026-11-06 refused: "bench: load 12.41 above cap 4.0: not judged (exit 7)". The load came from other sessions (Cursor extension host, an A3-alachua python, npm hooks), not from V03.
- Verdict: NOT JUDGED. Not a regression and not a revert reason. The re-run at load 4 or below is owed before any merge (V03b).
- Micro measures by builders (busy machine, `estimate` quality): `layer_dir` legacy lookup 0.9 -> 12.1 us (one readlink); generation lookup 20.4 us (10.0 us pinned); symlink entry 25 us vs JSON map 56 us per lookup (symlinks kept); classify_licence about 2.1 ms per pass over 17 manifests (+6% after round 2); run draft write 437 us median warm, 1.5 ms first call, one per run.

## NUMBERS

- pytest (WP2 checker, real data env): 3171 passed; vitest 128 passed; playwright 29 passed (synthetic fixtures and Alachua sample).
- WP1 test files: 163 passed; retention + notice: 35 passed, 3 runs in a row.
- `make reproduce-sample`: "matches (14 output hashes compared)" (Alachua sample).
- data.lock: 0 rows; `b2p data verify`: "data.lock ok: 0 rows".
- Real layer licence classes (from layers/*/manifest.yaml text, real): permissive 6 (construction-cost-bps, counties-census, permits-bps, places-census, rents-hud, transit-gtfs); public-record 5 (millage-dor, nal-dor, parcels-fgio, zoning-proxy, zoning-verified); fetch-only 1 (bebr-projections); refused 2 (impact-fees, income-limits-fhfc); unclassified 3 (acsc-boundaries, flood-nfhl, property-insurance).
- Dependabot open alerts on 2026-11-05: 39 (1 critical certifi uv.lock fixed in 2026.10.18; 16 high: pypdf x10 uv.lock fixed in 6.21.4, undici x4 pnpm-lock fixed in 8.12.2, vite x2 fixed in 8.3.3; 19 moderate; 3 low). 17 Dependabot branches, untouched.
- Load averages seen: 8 to 94 during the session; 12.41 at bench.

## CHECKS

- STEP 0: §4 item 7 answered 2026-11-05; V01 and V02 MERGED. PASS.
- WP1 gate (Legal Compliance Checker, three passes): BTS 3e2023ee/b9c32a2b CC-BY-NC refused PASS; ND refused PASS; CC-BY-SA and ODbL share-alike PASS; CT 09001 and UT 49035 accepted PASS; data.lock writer and verify PASS; hostile wording FAIL (BUG-E). Gate RED.
- WP2 gate (Reality Checker): killed CLI run, sweep, GC frees its lock_sha PASS; pinned lock_sha survives PASS (with F1 race); worktree-only and branch-only lock_sha survive PASS; GC from a worktree refused PASS; NOTICE == data.lock PASS; reproduce PASS; hostile symlink and corrupt-source cases PASS; F1 and F2 FAIL. Gate RED.
- WP3: not started (CARRYOVER).
- make test lint (lead re-run 2026-11-06, load 15 to 18): pytest "3171 passed, 1 warning in 507.19s"; vitest "Tests 128 passed (128)"; e2e "1 failed, 28 passed" (gallery sheet snaps collapsed-half-full, phone 390x844; V03 changed no app UI, only 2 lines of app/src/api/types.ts), re-run alone "29 passed". Lint: "All checks passed!", "315 files already formatted", mypy "Success: no issues found in 69 source files", import_lint ok, "NOTICE ok", then "types.ts is stale; run make types and commit it." (expected: regenerated types.ts is uncommitted; it clears on commit).
- Real data folder: checkers confirmed no current, gen, objects, .gc-* or .gen.lock were created.
- Agent names: "Spatial Data Scientist" and "AI-Generated Code Security Auditor" are not installed; WP1 used Spatial Data Engineer (WP3 never started).
- Skills: RUNBOOK-v3 §7 V03 row read; no new skill installed.

## FOR THE TEAM LEAD

1. Decide the next step for the red gates: re-run as V03b (WP1 classifier redesign + WP2 F1/F2 + bench) and V03c (WP3), or another split. Nothing here may merge as is.
2. Recommendation for V03b WP1: replace the denylist with a positive allowlist. A text gets a shipping class only when the whole normalised text is a known licence id or an exact reviewed licence text (SPDX CC-BY-4.0, CC-BY-3.0-US, CC0-1.0, MIT, Apache-2.0, "Public Domain", "U.S. Government Work", and each reviewed real manifest text); everything else is refused or unclassified unless you set its class in a reviewed table. Free prose cannot be closed with patterns (three check passes found new bypasses each time).
3. Rulings needed on real layers (the lock writer and fetch now refuse them, fail closed): impact-fees refused (CivicPlus "non-commercial", "All Rights Reserved"; D-2.3 says Municode/CivicPlus lock-only, A1-4 says USE as hand table); income-limits-fhfc refused (A1-4 dropped FHFC; retire the layer?); flood-nfhl unclassified (FEMA "free of copyright and may be copied and distributed without permission"; A1-4 USE); acsc-boundaries unclassified (disclaimer only; A1-4 USE); property-insurance unclassified; transit-gtfs permissive from a 2022 "Public Domain" listing while its Fall 2026 zip has no licence (D-2.3: unlicensed GTFS is lock-only).
4. WP2 MED items for V03b: F3 a live CLI run with `--out` outside known roots is invisible to GC (suggest a registry of active drafts under data/); F4 GC passes GIT_* variables to git, so GIT_DIR can point the branch scan at another repo; F5 build_store reads data/current without gen.lock.
5. Licence exceptions (TL-5): not listed or reviewed; WP3 did not run. MPL-2.0 lightningcss and the blank app and Python licences go to V03c.
6. TEAM NOTE: on macOS, forking after `b2p.eligibility` import plus a store build crashes the child; retention uses posix_spawn with an absolute git path and an explicit environment. Other subprocess calls inside the API or engine may hit the same crash.
7. TEAM NOTE: hard links and symlinks in the Dropbox data folder were never tested on the real folder; check Dropbox behaviour before running `b2p data adopt` on main.
8. TEAM NOTE: load flakes not from V03: api/tests/test_jobs.py atomic-save and api/tests/test_compile.py key-never-appears (FileNotFoundError on a .tmp rename) failed once each under load and passed alone.
9. When committed: NOTICE, data.lock and app/src/api/types.ts must be committed with the code, or lint (types.ts stale, notice --check) fails in CI.
10. Commit and merge need your OK; this report and the STATUS row are uncommitted.

## NEXT

V03b: WP1 classifier as a positive allowlist plus the four real-layer rulings, WP2 F1 to F5, `make bench` at load 4 or below, new baseline. V03c: WP3 CI audit and pin upgrades. V04, V06, V08, V11a, V11b and V34 stay blocked on V03.

SKILLS USED: caveman, find-skills, superpowers:test-driven-development (builders), superpowers:systematic-debugging (builders), superpowers:verification-before-completion
BLOCKED: gate red WP1 licence classifier (BUG-E) and WP2 GC pins (F1, F2)
