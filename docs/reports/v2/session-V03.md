# Session V03 report: data.lock, licence gate and CI dependency audit

This report records what session V03 (data track DT-1, ARCH-3) built, checked and left open on 2026-11-05 and 2026-11-06, including the resume after the laptop restart.
Session V03 wrote it. Nothing is merged. The WP2 gate is green and the WP1 gate is still red after the last review round, so the session ends BLOCKED.

## DONE

Branch v3/V03 in worktrees/V03, rebased onto main 25107f3 on 2026-11-06 (no conflicts; main brought only research notes and a guard script, no engine change). WIP commits ecd041d, ea7e0aa and 20d0e2b hold the work up to the resume; the review round 5 edits are uncommitted. Agent runs used: 14 of 14 (8 in the first part, then 6 extra approved by the team lead: run 9 WP1 round 3 builder, stopped by the pause and saved as WIP; run 10 WP1 checker; run 11 WP2 checker; run 12 one review-round builder for both WPs (team lead choice, 2026-11-06); run 13 WP1 re-check; run 14 WP2 re-check).

WP1 (built, gate red, see CHECKS):
- engine/b2p/manifests.py: `classify_licence` with classes refused, share-alike, fetch-only, public-record, attribution, permissive, unclassified. Since round 3 a usable class comes only from a positive allowlist: the whole token form equals a licence identifier (SPDX ids and names, CC deed names and URLs, "Public Domain", "U.S. Government Work"), or the sha256 of the token form is one of the 11 reviewed real manifest texts (`REVIEWED_LICENCES`). Refused patterns and the restriction-word rule run first; a foreign-character rule makes any text with non-ASCII outside a fixed harmless set unusable; share-alike patterns run last; everything else is unclassified. Round 5 added refused rules for NC or ND glued to SA (BUG-H). `ships()` is true only for permissive and attribution (D-4.9); `license_problem` refuses a refused class even with free_path (D-2.4). CountyFips is `^[0-9]{5}$` plus STATE_FIPS {09 CT, 12 FL, 49 UT} cited to U.S. Census Bureau ANSI/FIPS state codes, https://www.census.gov/library/reference/code-lists/ansi.html, accessed 2026-11-05, "State" table.
- engine/b2p/datalock.py (new): strict LockRow/DataLock models, canonical JSON, lock_sha = sha256 of the file bytes, append-only writer, `layer_dir`, immutable generations (data/objects/<layer>/<sha>/, data/gen/<lock_sha>/<layer> relative symlinks, data/current pointer swapped by rename), `commit_fetch`, `b2p data adopt` (synthetic only), `gen_lock`, `pinned()` with a bounded readlink retry on EINVAL (round 5, BUG-3).
- data.lock (new): zero rows, `{"entries": [], "schema_version": 1}` (team lead decision 2026-11-05: no seeding).
- `b2p data verify [--previous FILE]` and `b2p data adopt` in engine/b2p/cli.py, next to A3's `_county_list`/`_statewide` guard and LOCAL_ONLY text (both kept); `verify_lock`, `layer_dir`, `classify_licence`, `ships` in b2p.public.
- Readers moved to `layer_dir` with legacy fallback (team lead decision 2026-11-05: no migration of real data): store.py, parcels.py, registry.py, layers/nal-dor/fetch.py, layers/millage-dor/fetch.py. Runs record `lock_sha` in run.json and RunManifest. Store writes a `b2p_lock` table.
- Regenerated docs/schemas/county-result.schema.json, run-manifest.schema.json and app/src/api/types.ts.
- Tests: engine/tests/test_licence_classes.py, test_state_fips.py, test_datalock.py, test_data_gen.py, test_data_verify.py, test_run_lock_sha.py.

WP2 (built, gate green):
- engine/b2p/retention.py (new): run drafts, live rule, `b2p runs sweep`, `b2p data gc [--dry-run] [--runs DIR] [--worktrees DIR]` with pins from data/current, the store, published runs, live drafts, every checkout's workspace and workspace/sample runs (F2), main and worktree data.lock, every local branch's data.lock, and an empty `job_record_pins()` hook for V08. GC holds data/.gen.lock exclusive, fails closed on any unreadable pin source, and refuses a linked worktree, a folder without .git and a data folder that is not the main checkout's.
- Round 4 and 5 fixes: a .tmp listed then gone fails gc closed (F1); git children get no GIT_* variables (F4); build_store holds gen_lock shared for its last check and swap (F5); new `start_run` and `publish_run` hold gen_lock shared around the .tmp mkdir plus draft write and the rename to the run id, used by runs.py run_simulation and pipeline.py run_deterministic_with_parcels, plus a re-list belt (BUG-1); strict for-each-ref, a cross-check against a walk of refs/heads and packed-refs, and an ls-tree check on a missing data.lock blob (BUG-2).
- engine/b2p/notice.py (new) and NOTICE (new): `b2p data notice [--check]`; `make lint` runs the check. One test compares NOTICE with the render of data.lock.
- Tests: engine/tests/test_retention.py, test_notice.py, test_datalock.py.

Changed old tests (each for a spec reason): test_registry.py (proprietary text with free_path is now refused, D-2.4), 18 layer and registry-fetch tests read fetched data through `layer_dir`, test_registry_fetch_stop and test_registry_fetch_second_stop hook `commit_fetch`, synth.copy_real_layers gives refused or unclassified copied manifests a synthetic "public domain" text, api/tests/conftest.py gives the fake layer a source_url, api/tests/test_layers.py asserts the object path. On resume, test_killed_run_is_swept_after_ttl_then_gc_frees_its_generation failed every time: its fixed NOW (2026-11-06 12:00 UTC) fell behind the real clock that stamps the child's draft, so the dead run was still young at LATER. The test now counts ages from the draft's real started_at; the code was right.

## NOT DONE

- WP1 classifier gate: red after the last review round (BUG-J, BUG-I). CARRYOVER -> V03b.
- WP2 MED F3 (a live CLI run with `--out` outside known roots is invisible to GC): not done. CARRYOVER -> V03b.
- WP3 CI audit job (pip-audit, pnpm audit --audit-level high, licence allowlist over sbom/*.cdx.json, pin upgrades for the 39 open alerts: 1 critical, 16 high): CARRYOVER -> V03c, by team lead decision 2026-11-06 (run cap).
- Real data.lock rows: none, by team lead decision; each layer's next fetch writes its rows (V06 parcels, V11a, V11b, V12).
- Migration of the real data folder to generations: not run, by team lead decision; `b2p data adopt` exists for the team lead to run on main later.
- Bench: not judged (load above cap), see BENCH.
- Job-record GC pin: V08 (as planned).
- Squash of the WIP commits into one final commit: waits for the team lead's OK.

## BUGS

- BUG-A: "CC-BY-NC4.0", "CC BY (NC)", "CC-BY/NC" classed attribution and shipped -> separators did not split letters from digits and punctuation -> letter and digit runs as tokens -> test_every_spelling_of_nc_and_nd_is_refused.
- BUG-B: "public domain except commercial use prohibited" permissive -> no commercial-restriction rule -> restriction words refused unless allowed -> test_commercial_restrictions_are_refused_over_permissive_words, test_any_restriction_word_is_refused.
- BUG-C: CC URLs (by-nc, by-nd) and glued forms unclassified, free_path admitted them -> "by nc" rule without "cc" -> same tests.
- BUG-D: fullwidth "CC BY-ＮＣ" attribution -> no NFKC -> NFKC before casefold -> test_any_restriction_word_is_refused.
- CountyFips accepted Unicode digits -> `\d` -> `[0-9]` -> test_state_fips.
- BUG-E: a restriction after an allow phrase still shipped ("MIT; no modifications" permissive) -> denylist of following words -> positive allowlist of identifiers and reviewed texts -> tests in test_licence_classes.py. Closed: about 110 hostile inputs (run 10) and the same set again (run 13) reached no usable class.
- BUG-F, BUG-G: a restriction in another script or in symbols dropped out of the token form -> foreign-character rule -> tests in test_licence_classes.py.
- BUG-H (run 10): NC or ND glued to SA ('CCBYNCSA4.0', 'CC BY-NCSA 4.0') classed share-alike or unclassified, so a NonCommercial row could enter data.lock -> refused rules needed a word boundary right after nc or nd -> rules for nc/nd/sa runs -> test_glued_nc_or_nd_is_refused, test_bug_h_fix_keeps_share_alike, test_bug_h_fix_does_not_refuse_plain_words. Closed (run 13: 399,168 grid variants).
- OPEN BUG-J (run 13, introduced by the BUG-H fix): ReDoS. `classify_licence('cc by ' + 'nc'*16000 + 'x')` takes 12.9 s, and license_problem, which checks the form licence field, takes the same. The time is quadratic: 0.05, 0.2 and 0.8 s at 1000, 2000 and 4000 pairs (lead re-run). Cause: `(?:sa|nc|nd)*n[cd](?:sa|nc|nd)*` backtracks over every split of one long token (manifests.py:92 `_CC_GLUED_REFUSED`, :115, :116). The old patterns took 0.0065 s on a 1 MB input. Suggested fix: match the whole token once with `(?:sa|nc|nd)+` and a boundary, then test it for nc or nd, or use a possessive group. Not fixed (review round used up).
- OPEN BUG-I (run 13, older than this round): some NC/ND spellings are unclassified, so license_problem accepts them when a free path is given: 'Attribution-NC-SA 4.0', 'Attribution-NC 4.0', 'Attribution NC', 'Attribution-ND', 'Creative Commons NC', 'creativecommonsbyncsa', 'CREATIVE COMMONS ATTRIBUTIONNCSA 4.0 INTERNATIONAL'. Without a free path all are refused, and data.lock refuses unclassified rows. Cause: `_NAMES_CC` and the refused rules anchor on cc, by or ccby only (manifests.py:81-83, :105-116).
- F1 (run 11 found it incomplete): gc could delete the generation of a published run when the run was renamed during gc's folder listing; on APFS readdir can miss the entry under both names (14 losses in 400 passes with 20000 entries) -> no mutual exclusion between publish and gc -> BUG-1 fix above -> test_publish_waits_for_gc, test_start_run_makes_the_folder_and_draft_under_the_shared_lock, test_a_run_missed_by_the_listing_fails_gc_closed, test_locked_publishers_never_lose_a_pin_under_gc, test_a_run_published_between_list_and_read_fails_gc_closed. Closed (run 14: 0 losses in 1700 stress passes).
- F2: runs under workspace/sample were not scanned -> added each checkout's workspace/sample -> test_runs_under_a_worktrees_sample_workspace_are_pin_sources.
- F4: GIT_DIR could redirect the branch scan -> GIT_*-free environment -> test_git_children_never_see_git_variables.
- F5: build_store read data/current without gen.lock -> shared lock for the last check and swap -> store tests; run 11 and 14 stress: 0 builds named a freed generation.
- BUG-2 (run 11): unreadable or broken refs dropped branch pins silently, and gc deleted the branch-only generation -> `_git` trusted exit 0 and a cat-file "missing" -> strict stderr, refs cross-check, ls-tree check -> test_broken_refs_fail_gc_closed[chmod|badref|missingobj], test_packed_refs_still_pin_and_pass_the_cross_check, test_a_ref_git_does_not_list_fails_gc_closed.
- BUG-3 (run 11): os.readlink of data/current returned EINVAL on APFS during a swap (7840 of 886,765 reads), so build_store or begin_run could crash -> bounded retry -> test_pinned_survives_a_concurrent_swap_of_current, test_pinned_still_refuses_a_current_that_is_not_a_link. Run 14: 0 errors in 2,447,632 reads.
- Test date bomb (resume): see DONE, last paragraph.

## BENCH

- Before: bench/baseline.json on main (session V02b, machine 47cb8b30a5dfd124, Apple M2, engine_tree ba0709e2659ed3e99dac17dfd4c7d81f53029c14 at 44b6c63). Main's baseline did not change in 44b6c63..25107f3.
- After: not run. The 1-minute load was 9.78 when the final `make test lint` started and 18.83 when it ended (21:08, 2026-11-06), above the cap of 4. By the team lead's rule, bench runs only at load 4 or below. On 2026-11-06 the first `make bench` was refused with "load 12.41 above cap 4.0: not judged (exit 7)".
- Verdict: NOT JUDGED. Not a regression and not a revert reason. A judged run at load 4 or below is owed before any merge.
- Micro measures (busy machine, `estimate` quality): classify_licence 1.05 ms per pass over the 17 real manifests before round 5, 1.07 ms after; pinned() 6.6 us before, 6.6 to 7.3 us after; start_run 199-208 us -> 224-245 us and publish_run 152-158 us -> 199-200 us (the added lock open and flock, +25 to +49 us per run, one each per run); gc dry-run pass on a 20-run synthetic repo 65 to 74 ms; `layer_dir` legacy lookup 0.9 -> 12.1 us; generation lookup 20.4 us (10.0 us pinned); run draft write 437 us median warm.

## NUMBERS

- Final `make test lint` (lead, 2026-11-06 21:02 to 21:08, load 9.78 to 18.83): exit 0; pytest "3405 passed, 1 warning in 296.85s"; vitest "Tests 128 passed (128)"; playwright "29 passed (8.6s)"; ruff "All checks passed!", "321 files already formatted"; mypy "Success: no issues found in 69 source files"; import_lint clean; "NOTICE ok".
- Resume `make test lint` on the WIP before any change: "1 failed, 3360 passed" (the date-bomb test).
- Run 13 WP1 tests: 366 passed. Run 14 WP2 tests: 76 passed, 3 times.
- data.lock: 0 rows; `b2p data verify`: "data.lock ok: 0 rows".
- Real layer licence classes (real manifest texts, unchanged by round 5): permissive 6 (construction-cost-bps, counties-census, permits-bps, places-census, rents-hud, transit-gtfs); public-record 5 (millage-dor, nal-dor, parcels-fgio, zoning-proxy, zoning-verified); fetch-only 1 (bebr-projections); refused 2 (impact-fees, income-limits-fhfc); unclassified 3 (acsc-boundaries, flood-nfhl, property-insurance).
- WP2 stress (synthetic): run 11 unlocked publishers, up to 14 losses in 400 passes; run 14 after the fix, 450 + 800 unlocked passes and 450 locked passes, 0 losses; deadlock test 900 cycles in 1.9 s, no hang.
- Dependabot open alerts on 2026-11-05: 39 (1 critical, 16 high, 19 moderate, 3 low); 17 Dependabot branches, untouched.

## CHECKS

- STEP 0: §4 item 7 answered 2026-11-05; V01 and V02 MERGED. PASS.
- WP1 gate (Legal Compliance Checker, run 13): tests PASS; BTS 3e2023ee/b9c32a2b CC-BY-NC refused PASS; BUG-H closed PASS; CC-BY-SA and ODbL share-alike, no over-refusal, 17 real classes unchanged PASS; BUG-E hostile set PASS; CT 09001 and UT 49035 accepted, non-ASCII digits refused PASS; speed FAIL (BUG-J ReDoS); leftover NC/ND spellings with free path FAIL (BUG-I). Gate RED.
- WP2 gate (Reality Checker, run 14): killed run, sweep, GC frees its lock_sha PASS; pinned lock_sha survives PASS; worktree-only and branch-only lock_sha survive PASS; GC from a worktree refused PASS; F1/BUG-1 race 0 losses PASS; F2, F4, F5 PASS; BUG-2 broken refs fail closed PASS; BUG-3 0 errors PASS; NOTICE == data.lock PASS; speed PASS. Gate GREEN.
- WP3: not started (CARRYOVER).
- make test lint: green (see NUMBERS).
- Real data folder: checkers confirmed its top-level names were unchanged; no current, gen, objects, .gc-* or .gen.lock created. No gc or sweep ran on real data.
- Agent names: "Spatial Data Scientist" and "AI-Generated Code Security Auditor" were not installed in the first part; WP1 used Spatial Data Engineer. Run 12 used Workflow Architect for both WPs (one builder for the single review round).
- Skills: RUNBOOK-v3 §7 V03 row read; no new skill installed. `graphify update .` run.

## FOR THE TEAM LEAD

1. WP1 is BLOCKED: BUG-J (ReDoS from the BUG-H fix, a hang on a long licence field) and BUG-I (NC/ND spellings accepted with a free path). Nothing here may merge as is. Suggested V03b WP1: replace the three nc/nd/sa run patterns with one linear token match, then close BUG-I by also refusing NC or ND next to "attribution" or "creative commons", and keep the run 13 grid and ReDoS cases as tests.
2. Choice for the merge path: (a) V03b fixes WP1, re-checks it, runs the bench, then one merge; or (b) split WP2 (green) into its own merge after a judged bench, with the BUG-H patterns reverted to the pre-round-5 form so no ReDoS lands on main. Option (b) brings back BUG-H, which is a lock-entry hole, so I recommend (a).
3. Rulings needed on real layers (still open; the lock writer and fetch refuse them, fail closed): impact-fees refused (CivicPlus "non-commercial", "All Rights Reserved"; D-2.3 lock-only vs A1-4 USE as hand table); income-limits-fhfc refused (A1-4 dropped FHFC; retire the layer?); flood-nfhl, acsc-boundaries, property-insurance unclassified (add reviewed hashes once ruled); transit-gtfs permissive from a 2022 "Public Domain" listing while its Fall 2026 zip has no licence (D-2.3: unlicensed GTFS is lock-only).
4. TEAM NOTE (behaviour change): every run start and publish now waits for a running gc or fetch (they hold the generation lock exclusive; gc takes about 100 ms on a small repo). A run on an existing legacy data folder creates data/.gen.lock, as build_store already did.
5. TEAM NOTE: a repo using git's reftable ref backend would make gc always fail closed. The real repo uses "files".
6. TEAM NOTE: test files that stamp drafts with the real clock must not compare them with fixed dates; the resume found one such date bomb.
7. WP2 LOW notes for V03b: F3 (`--out` outside known roots, suggest a registry of active drafts); runs whose data folder differs from gc's are covered only by the re-list belt; note_store_lock rewrites the draft outside the lock (stress showed 0 losses); a current that is a regular file costs about 40 ms of retries before LockError; `main_checkout_problem` accepts a symlinked .git; `gen_lock` follows a symlinked .gen.lock.
8. WP1 LOW notes: 'CC BY 4.0, provided by NCSA' is now refused (fails closed); bare 'CC0' is unclassified ('CC0-1.0' is permissive); 'MIT ©' stays permissive by design.
9. Licence exceptions (TL-5): not listed or reviewed; WP3 did not run. MPL-2.0 lightningcss and the blank app and Python licences go to V03c.
10. TEAM NOTE (unchanged): on macOS, forking after `b2p.eligibility` import plus a store build crashes the child; retention uses posix_spawn. Hard links and symlinks in the Dropbox data folder were never tested on the real folder; check before `b2p data adopt`.
11. When committed: NOTICE, data.lock and app/src/api/types.ts go with the code, or lint fails in CI. Squashing the three WIP commits plus the round 5 edits into one commit, and any push, wait for your OK.

## NEXT

V03b: WP1 BUG-J and BUG-I plus the real-layer rulings, WP2 F3, `make bench` at load 4 or below, new baseline. V03c: WP3 CI audit and pin upgrades. V04, V06, V08, V11a, V11b and V34 stay blocked on V03.

SKILLS USED: caveman, find-skills, superpowers:test-driven-development (builders), superpowers:systematic-debugging (builders and lead), superpowers:verification-before-completion
BLOCKED: gate red WP1 licence classifier (BUG-J regex backtracking, BUG-I NC/ND spellings with a free path)
