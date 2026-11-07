# Session V03 report: data.lock, licence gate and CI dependency audit

Session V03 (data track DT-1, ARCH-3) wrote this report on 2026-11-05 and 2026-11-06.
Caveman style, per the team lead's STATUS Decisions row "Caveman style" (2026-11-06). WP1 and WP2 gates green; WP3 carried to V03c.

## DONE

Branch v3/V03, worktrees/V03, rebased onto main 0f9c2b1 (only STATUS rows came in), then merged origin/main 6ae44a8 (V05a) in merge commit b09c3ac. All commits local, none pushed or squashed. Code: allow-list commit d0656fe, then the Tier 3 fix commit; report commit last. Author GoshtasbSh, no attribution lines.

Runs: 20 agent runs, plus Tier 3 fixes by the session lead (no agent run; project lead, 2026-11-07).
- Runs 1-8: first part.
- Runs 9-14: 6 extra, team lead.
  - Run 9: WP1 round 3 builder, saved as WIP at the pause.
  - Runs 10 and 11: WP1 and WP2 checkers.
  - Run 12: one review builder for both WPs (team lead choice).
  - Runs 13 and 14: WP1 and WP2 re-checks.
- Runs 15-16: project lead, Decisions row "Project lead".
- Runs 17-18: team lead, row "V03 extra runs".
- Runs 19-20: team lead, row "V03 licence allow-list".

WP1 (gate green, run 20):
- engine/b2p/manifests.py `classify_licence`. Classes: permissive, attribution, share-alike, public-record, fetch-only, refused, unclassified.
- Since run 19 it is a reviewed EXACT-MATCH ALLOW-LIST (team lead decision 2026-11-06).
  - Key: NFKC, casefold, token form of `[a-z]+`/`[0-9]+` runs. Drop noise tokens version, international, license, licence, and "v" before a number.
  - Usable class only when the key equals an `ALLOW_LIST` entry, or the token-form sha256 equals one of 11 reviewed real manifest texts.
  - `ALLOW_LIST`: 24 entries, 345 spellings, each entry with a cited source.
  - Old refused patterns stay, for refusal messages only. Acceptance never depends on them (test_acceptance_never_depends_on_the_refused_patterns).
  - Anything else is unclassified. license_problem accepts unclassified only with a free path (D-2.4).
  - Foreign-character rule kept: non-ASCII outside HARMLESS_NON_ASCII is never usable.
- `ALLOW_LIST` table, one source per entry:
  - SPDX License List https://spdx.org/licenses/ (lists every id) plus the CC deed, ODC, OSI or ASF page, accessed 2026-11-06. Every cited page was fetched that day: by run 20, or by the session lead (CC by/4.0, by/3.0, by/2.5, by-sa/4.0, by-sa/3.0, by-sa/2.0; each named its licence, no NC or ND, SA only on by-sa). The per-id spdx.org/licenses/<id>.html pages were never fetched, so they are no longer cited.
  - permissive: CC0-1.0, PDDL-1.0, Public Domain, Public Domain Mark 1.0, U.S. Government Work (17 U.S.C. 105, https://www.law.cornell.edu/uscode/text/17/105), MIT, BSD-2-Clause, BSD-3-Clause, Apache-2.0.
  - attribution: CC-BY-4.0, CC-BY-3.0, CC-BY-3.0-US, CC-BY-2.5, CC-BY-2.0, ODC-By-1.0.
  - share-alike: CC-BY-SA-4.0, 3.0, 3.0-IGO, 2.5, 2.0, ODbL-1.0.
- `ships()`: permissive and attribution only (D-4.9). license_problem refuses refused even with a free_path (D-2.4).
- CountyFips is `^[0-9]{5}$` plus STATE_FIPS {09 CT, 12 FL, 49 UT}. Source: U.S. Census Bureau ANSI/FIPS state codes, https://www.census.gov/library/reference/code-lists/ansi.html, accessed 2026-11-05, "State" table.
- engine/b2p/datalock.py (new):
  - strict LockRow/DataLock models, canonical JSON, lock_sha = sha256 of the file bytes;
  - append-only writer, `layer_dir`;
  - generations: data/objects/<layer>/<sha>/, data/gen/<lock_sha>/<layer> symlinks, data/current swapped by rename;
  - `commit_fetch`, `b2p data adopt` (synthetic only), `gen_lock`, `pinned()` with a bounded EINVAL readlink retry.
- data.lock: 0 rows (team lead 2026-11-05: no seeding).
- engine/b2p/cli.py: `b2p data verify [--previous FILE]` and `b2p data adopt`. A3 `_county_list`/`_statewide` guard and LOCAL_ONLY text kept.
- b2p.public: `verify_lock`, `layer_dir`, `classify_licence`, `ships`.
- Readers use `layer_dir` with legacy fallback, no real data migrated (team lead 2026-11-05): store.py, parcels.py, registry.py, layers/nal-dor/fetch.py, layers/millage-dor/fetch.py.
- Runs record `lock_sha` in run.json and RunManifest. Store writes a `b2p_lock` table.
- Regenerated docs/schemas/county-result.schema.json, run-manifest.schema.json, app/src/api/types.ts.
- Tests: test_licence_classes.py, test_state_fips.py, test_datalock.py, test_data_gen.py, test_data_verify.py, test_run_lock_sha.py.

WP2 (gate green, run 14):
- engine/b2p/retention.py (new): run drafts, live rule, `b2p runs sweep`, `b2p data gc [--dry-run] [--runs DIR] [--worktrees DIR]`.
- gc pin sources:
  - data/current and the store;
  - published runs and live drafts;
  - every checkout's workspace and workspace/sample runs;
  - main and worktree data.lock;
  - every local branch's data.lock;
  - `job_record_pins()` hook, empty, for V08.
- gc holds data/.gen.lock exclusive and fails closed on any unreadable pin source.
- gc refuses a linked worktree, a folder without .git, and a non-main data folder.
- `start_run`/`publish_run` hold gen_lock shared for the .tmp mkdir plus draft write and for the rename to the run id. Used by runs.py and pipeline.py.
- Re-list belt: a run id new since gc's first listing raises PinError.
- `_git`: strict stderr; ref set cross-checked against refs/heads plus packed-refs; ls-tree check on a missing data.lock blob; no GIT_* variables.
- build_store holds gen_lock shared for its last check and swap.
- engine/b2p/notice.py and NOTICE: `b2p data notice [--check]`, run by `make lint`. One test: NOTICE == render of data.lock.
- Tests: test_retention.py, test_notice.py, test_datalock.py.

Changed old tests, each for a spec reason:
- test_registry.py: proprietary text plus free_path is now refused (D-2.4).
- 18 layer and fetch tests read through `layer_dir`; fetch-stop tests hook `commit_fetch`.
- synth.copy_real_layers and the api conftest fake layer gained a licence text and source_url.
- test_retention killed-run test: the old fixed date fell behind the real clock (date bomb), so ages now count from the draft's real start time.
- Run 19 licence tests: share-alike spellings without an exact table match now expect unclassified.

## NOT DONE

- WP3 CI audit, CARRYOVER -> V03c (team lead 2026-11-06, run cap): pip-audit, `pnpm audit --audit-level high`, licence allowlist over sbom/*.cdx.json, pin upgrades for the open alerts (39 on 2026-11-05: 1 critical, 16 high).
- Bench: not judged. Project lead runs `make bench` at the merge gate at load 4 or below.
- Real data.lock rows: none (team lead). Each layer's next fetch writes its rows (V06, V11a, V11b, V12).
- Real data folder migration to generations: not run (team lead). `b2p data adopt` is ready for main.
- Job-record gc pin: V08.
- Squash of the WIP commits: waits for team lead OK.

## BUGS

Format: bug -> cause -> fix -> test.

WP1 classifier:
- Tier 3 Legal/Reality notes (2026-11-07): `_REVIEW_NOTE` said "pending team lead" -> now cites row "V03 reviewed layer licences"; transit-gtfs permissive -> fetch-only per that row; per-id SPDX pages cited with an access date nobody made -> cite the fetched SPDX list page; test file header described the old patterns -> rewritten. Tests: test_reviewed_table_is_exactly_the_reviewed_real_layers, test_real_layer_manifest_classes_are_pinned, test_allow_list_is_exactly_the_reviewed_entries_with_sources (all red first).
- BUG-A: "CC-BY-NC4.0", "CC BY (NC)" shipped as attribution -> separators did not split letters from digits -> token form -> test_every_spelling_of_nc_and_nd_is_refused.
- BUG-B: "public domain except commercial use prohibited" was permissive -> no commercial rule -> restriction-word rule -> test_commercial_restrictions_are_refused_over_permissive_words.
- BUG-C: CC by-nc/by-nd URLs unclassified, free_path admitted them -> no "by nc" rule -> same tests.
- BUG-D: fullwidth "CC BY-ＮＣ" was attribution -> no NFKC -> NFKC before casefold.
- CountyFips took Unicode digits -> `\d` -> `[0-9]` -> test_state_fips.
- BUG-E: "MIT; no modifications" permissive -> denylist of following words -> positive identifier list -> test_licence_classes.
- BUG-F, BUG-G: restriction in another script or symbols vanished from the token form -> foreign-character rule.
- BUG-H (run 10): 'CCBYNCSA4.0' share-alike -> `\b` after nc/nd -> nc/nd/sa run rules -> test_glued_nc_or_nd_is_refused.
- BUG-J (run 13): ReDoS. 'cc by '+'nc'*16000+'x' took 12.9 s, quadratic -> backtracking `(?:sa|nc|nd)*n[cd](?:sa|nc|nd)*` -> possessive linear `_CC_RUN` -> test_hostile_long_tokens_are_classified_in_linear_time (under 50 ms).
- BUG-I (run 13): 'Attribution-NC-SA 4.0' plus free path accepted -> CC name check only knew cc/by -> attribution and creative commons count -> test_attribution_or_creative_commons_next_to_nc_or_nd_is_refused.
- BUG-K (run 16): 'Attribution-ShareAlike-NC 4.0' share-alike, accepted with no free path -> NC/ND before the name or across words missed -> NC/ND token plus CC word, either order -> test_bug_k_nc_or_nd_with_a_cc_word_is_refused_in_any_order.
- BUG-L (run 18): 'CC BY-SA NonDerivatives 4.0' share-alike, accepted with no free path. Same class: 'CC BY-SA nonresale'.
  - Cause: every block-list fix left a new spelling family.
  - Fix (run 19): the exact-match allow-list. Share-alike now needs an exact table match.
  - Tests: BUG-H to BUG-L repro tests, an extra-token property test (100,000+ cases), table spelling tests.
  - Run 20: 0 bad.

WP2 gc pins:
- F3, Tier 3 Reality checker (2026-11-07): a run published with `b2p run --out <dir>` outside known runs folders was never pinned, so gc freed its generation and `b2p reproduce` broke -> gc only scanned fixed roots -> `start_run` records the out folder in data/.run-roots (JSON line, O_APPEND, once per folder) under the shared lock; gc reads it under the exclusive lock; a bad line, relative path, torn last line or symlinked registry fails gc closed -> test_a_run_published_outside_known_roots_keeps_its_generation (red first: gc deleted the generation), test_an_unreadable_run_roots_registry_fails_gc_closed. Cost: about 20 us per run start.
- F1 and BUG-1 (run 11): gc could free a published run's generation when the run was renamed during the listing. APFS readdir missed it under both names: 14 losses in 400 passes.
  - Cause: publish and gc not mutually exclusive.
  - Fix: shared gen_lock around start and publish, plus the re-list belt.
  - Tests: test_publish_waits_for_gc, test_a_run_missed_by_the_listing_fails_gc_closed, test_locked_publishers_never_lose_a_pin_under_gc.
  - Run 14: 0 losses in 1,700 stress passes.
- F2: workspace/sample runs not scanned -> added -> test_runs_under_a_worktrees_sample_workspace_are_pin_sources.
- F4: GIT_DIR could redirect the branch scan -> GIT_*-free environment -> test_git_children_never_see_git_variables.
- F5: build_store read current without the lock -> shared lock for check and swap -> store stress, 0 freed.
- BUG-2 (run 11): broken or unreadable refs dropped branch pins silently -> trusted exit 0 -> strict stderr, refs cross-check, ls-tree -> test_broken_refs_fail_gc_closed[chmod|badref|missingobj].
- BUG-3 (run 11): readlink EINVAL during a current swap (7,840 of 886,765 reads) -> no retry -> bounded retry -> test_pinned_survives_a_concurrent_swap_of_current. Run 14: 0 in 2.45 M reads.

## BENCH

- Before: bench/baseline.json on main (V02b, machine 47cb8b30a5dfd124, Apple M2, engine_tree ba0709e2659ed3e99dac17dfd4c7d81f53029c14). Unchanged on main since.
- After: NOT JUDGED, not a regression.
  - 2026-11-06 `make bench`: "load 12.41 above cap 4.0: not judged (exit 7)".
  - Later runs skipped (load 6 to 24; project lead instruction: lead runs bench at the merge gate, load 4 or below).
- Micro timings (busy machine, `estimate`):
  - classify_licence over 17 real manifests: 1.05 ms/pass at round 3, 1.24-1.30 ms after round 7, 0.73-0.74 ms after run 19 (allow-list; the hash hit returns before the pattern scan).
  - pinned(): 6.6-7.3 us.
  - start_run +25 to +38 us, publish_run +35 to +49 us per run (lock open plus flock).
  - gc dry-run, 20-run synthetic repo: 65-74 ms.
  - layer_dir legacy 0.9 -> 12.1 us; generation lookup 20.4 us.

## NUMBERS

- Final at a3de93d, Tier 3 fixes (2026-11-06 23:58 to 2026-11-07 00:03, load 6.87-7.61):
  - `make test` exit 0: pytest "3560 passed, 1 warning in 304.71s", vitest "Tests 128 passed (128)", playwright "29 passed (7.8s)".
  - `make lint` exit 0: ruff "All checks passed!", "321 files already formatted", mypy "Success: no issues found in 69 source files", "NOTICE ok".
  - No load flake.
- Earlier at 167fe01, before rebase to d0656fe (2026-11-06 23:34-23:40, load 6.35-8.56):
  - `make test` exit 0: pytest "3558 passed, 1 warning in 307.87s", vitest "Tests 128 passed (128)", playwright "29 passed (8.0s)".
  - `make lint` exit 0: ruff "All checks passed!", "321 files already formatted", mypy "Success: no issues found in 69 source files", "NOTICE ok".
- Earlier load flake at c5a01f5: test_a_second_ctrl_c_waits_for_a_commit_in_progress hit its 15 s subprocess timeout. Alone it passed 3/3 at 3.7 s; the full rerun passed. Did not recur at 167fe01.
- Run 20 grids. a = usable or accepted with no free path (BAD); b = unclassified, accepted with a free path only; c = refused.

| Grid | a | b | c |
|---|---|---|---|
| run 13, 399,177 texts | 0 | 0 | 399,177 |
| run 16, 407,234 texts | 0 | 0 | 407,234 |
| run 18, 3,184,173 texts | 0 | 264,952 | 2,919,221 |
| run 20 own, 6,340,590 texts | 0 | 4,070,467 | 2,230,152 |

- Run 20 own grid: the usable 39,971 texts are allow-list spellings plus only noise words or punctuation, all checked benign.
- Run 20 with patterns disabled: same usable set; 0 usable on the other three grids.
- data.lock: 0 rows. `b2p data verify`: "data.lock ok: 0 rows".
- Real layer classes (real texts, unchanged):
  - permissive 5: construction-cost-bps, counties-census, permits-bps, places-census, rents-hud.
  - fetch-only 1 more: transit-gtfs (team lead row "V03 reviewed layer licences", 2026-11-07: lock-only, not shipped, until its current licence is confirmed, D-2.3).
  - public-record 5: millage-dor, nal-dor, parcels-fgio, zoning-proxy, zoning-verified.
  - fetch-only 1: bebr-projections.
  - refused 2: impact-fees, income-limits-fhfc.
  - unclassified 3: acsc-boundaries, flood-nfhl, property-insurance.
- WP2 stress (synthetic): before the fix up to 14 losses in 400 passes; after, 0 losses in 1,700 passes; deadlock test 900 cycles in 1.9 s, no hang.

## CHECKS

- STEP 0: §4 item 7 answered 2026-11-05; V01, V02 MERGED. PASS.
- WP1 gate, run 20 (Model QA Specialist):
  - tests "546 passed" PASS;
  - 4 grids 0 bad PASS;
  - exact key cannot carry a restriction PASS;
  - table classes PASS. Citations fetched and confirmed: spdx.org (all 18 ids), the CC deeds by-sa/3.0/igo, by/3.0/us, by/2.0, by-sa/2.5, zero/1.0, mark/1.0, ODC by/pddl/odbl, OSI mit/bsd-2/bsd-3, apache.org, 17 USC 105;
  - 17 real classes unchanged PASS;
  - linear to 1 MB, worst 0.38 s PASS;
  - speed 0.74 ms PASS;
  - acceptance independent of the patterns PASS.
  - Gate GREEN.
- WP1 earlier gate items still PASS: BTS 3e2023ee/b9c32a2b CC-BY-NC refused; ND refused; CC-BY-SA-4.0 and ODbL-1.0 share-alike; CT 09001 and UT 49035 accepted.
- WP2 gate, run 14 (Reality Checker), all PASS. Gate GREEN.
  - killed run, sweep, gc frees its lock_sha;
  - pinned lock_sha survives;
  - worktree-only and branch-only lock_sha survive;
  - gc from a worktree refused;
  - F1/BUG-1 0 losses; F2, F4, F5; BUG-2, BUG-3; NOTICE == data.lock; speed.
- WP3: not started (CARRYOVER).
- V05a merge (2026-11-07, project lead request, session-lead edit, no agent run): `git merge origin/main` (6ae44a8, V05a 4555415) into v3/V03, merge commit b09c3ac. Conflicts in Makefile, pipeline.py, public.py, registry.py, runs.py and store.py were resolved keeping both sides. Lint runs `tools/call_lint.py` and `b2p data notice --check`.
  - Failing lint first: call_lint "engine/b2p/datalock.py:180: calls os.replace; use b2p.io".
  - Port: every V03 rename already went through `datalock.replace_path`, which is now `b2p.io.move_dir` (renames plus a folder fsync). `write_atomic_bytes` is now `b2p.io.atomic_write`, and `_fsync_folder` was dropped (move_dir syncs). The store swap uses `move_file`. publish/start runs keep `retention.publish_run`/`start_run`, which go through the same path.
  - `.run-roots` uses an O_APPEND write, not a rename, so call_lint does not flag it. No allowlist entry was added.
  - At b09c3ac (load 3.49-7.57): `make test` exit 0, pytest "3617 passed, 1 warning in 303.54s", vitest "Tests 128 passed (128)", playwright "29 passed (8.4s)". `make lint` exit 0: ruff "All checks passed!", "327 files already formatted", mypy "Success: no issues found in 71 source files", call_lint ok, "NOTICE ok". No bench (the lead runs it).
- Real data folder: checkers confirmed top-level names unchanged. No gc or sweep on real data.
- Agent roles:
  - WP1 builders: Spatial Data Engineer, Workflow Architect (run 12), python-pro (runs 17, 19).
  - Checkers: Legal Compliance Checker, Reality Checker, AI-Generated Code Security Auditor, penetration-tester, Model QA Specialist.
- Skills: RUNBOOK-v3 §7 V03 row read; no new skill installed. `graphify update .` run.

## FOR THE TEAM LEAD

1. Merge path (a), set by the project lead: WP1 and WP2 together after the lead's bench at load 4 or below and CI green. Commit NOTICE, data.lock and app/src/api/types.ts with the code, or CI lint fails.
2. Squash of the 10 WIP/report commits into one: waits for your OK. Push: waits for your OK.
3. Real-layer rulings. Row "V03 reviewed layer licences" (2026-11-07) approved the 11 reviewed texts; `_REVIEW_NOTE` now cites it. Still open, fail closed:
   - impact-fees refused: CivicPlus "non-commercial", "All Rights Reserved"; D-2.3 says lock-only, A1-4 says USE as hand table.
   - income-limits-fhfc refused: A1-4 dropped FHFC; retire the layer?
   - flood-nfhl, acsc-boundaries, property-insurance unclassified: add reviewed hashes once ruled.
   - transit-gtfs: now fetch-only per the row; confirm the Fall 2026 feed licence to ship it.
4. TL-5 licence exceptions (MPL-2.0 lightningcss, blank app and Python licences): V03c.
5. TEAM NOTE (behaviour change): licence spellings that were share-alike by pattern are now unclassified, so they need a free path or a table entry. Examples: 'CC BY-SA', 'CC-BY-SA', 'ShareAlike', 'Open Database License', '© OpenStreetMap contributors, ODbL', 'ODbL-1.0 (OpenStreetMap)'. No real layer is affected. 103 spellings went the other way (unclassified to usable): long Apache and BSD names, CC BY 2.0-4.0 URLs, ODC and PDM URLs.
6. TEAM NOTE (behaviour change): run start and publish wait for a running gc or fetch (gc about 100 ms on a small repo). A run on a legacy data folder creates data/.gen.lock, as build_store already did.
7. TEAM NOTE: test_a_second_ctrl_c_waits_for_a_commit_in_progress has a tight 15 s subprocess timeout under load.
8. TEAM NOTE: a repo using git's reftable backend makes gc always fail closed. The real repo uses "files".
9. TEAM NOTE: macOS fork after `b2p.eligibility` import plus a store build crashes the child, so retention uses posix_spawn. Hard links and symlinks in the Dropbox data folder are untested on the real folder: check before `b2p data adopt`.
10. LOW, WP1:
    - Look-alike host URLs keep a class because URL punctuation drops out of the token form (e.g. 'https://creativecommons.org.licenses.by/4.0/' -> attribution). It restricts nothing, but a cited URL is never resolved.
    - Per-id spdx.org pages and the CC deeds by/4.0, by/3.0, by/2.5, by-sa/4.0, by-sa/3.0, by-sa/2.0 were not fetched one by one; all ids are on the SPDX list.
    - Bare 'NC 4.0' is unclassified, accepted only with a free path.
11. LOW, WP2:
    - Runs whose data folder differs from gc's are covered only by the re-list belt.
    - note_store_lock rewrites the draft outside the lock (stress: 0 losses).
    - A regular-file current costs about 40 ms of retries before LockError.
    - A symlinked .git or .gen.lock is followed.

## NEXT

V03c: WP3 CI audit and pin upgrades, TL-5 (row "V03 WP3 carry", 2026-11-07). Merge gate (project lead): bench at load 4 or below, new baseline, CI green. Once V03 merges, it unblocks V04, V06, V08, V11a, V11b, V34.

SKILLS USED: caveman, find-skills, superpowers:test-driven-development (builders), superpowers:systematic-debugging, superpowers:verification-before-completion
READY: unblocks V04, V06, V08, V11a, V11b, V34
