# Session V08 report: ARCH-16 child-process supervisor

Session V08 wrote this report (caveman style, STATUS Decisions "Caveman style"). It covers ARCH-16 (D-4.2, D-4.6, D-3.1, D-2.5; gaps A14, A16, A17, C6, V5, V19, W6; TALLY-R2 A02) on branch v3/V08, from main b33f655, with main 807200b and 32f2a5d merged in.

## DONE

Every API child now starts through one spawn path: `os.posix_spawn(sys.executable, argv, env, setpgroup=0, file_actions=...)`. No subprocess, fork or preexec_fn. Each child runs in its own process group, can be killed as a whole group, gets only the base-6 env, and its scratch is never leaked.

- WP1 spawn path, reaper, killpg, env allowlist, ingest parity:
  - `api/b2p_api/supervisor.py` (new):
    - `spawn`: posix_spawn, pipe dup2 file_actions, pipe fds above 2.
    - Reaper: one thread per child, `waitpid(pid)` only.
    - `communicate`: one selector loop writes stdin and drains stdout and stderr (TALLY-R2 A02).
    - `run_capture`: rebuilds `subprocess.run(input=, capture_output=, timeout=)`.
    - `kill_group`: SIGTERM, grace, SIGKILL, wait until the group is empty. EPERM on a zombie group is handled.
    - `child_env`: base 6 for the ingest child. Run and seed-store children (`engine=True`) also get `ENGINE_ENV` when the API has them: B2P_STATE, B2P_DATA_LOCK, B2P_DUCKDB_MEMORY_LIMIT, B2P_DUCKDB_THREADS, B2P_PARCELS_PER_CHUNK, B2P_WORKSPACE (team lead 2026-11-07, ARCH-16 amended). Never B2P_LLM_*, proxy or CA variables, keys, tokens or B2P_STATEWIDE.
    - SIGTERM prelude: raises SystemExit.
    - Job token `--b2p-job=<id>` on argv.
  - Ingest child (`projects.read_bill`) and seed store build (`app._build_store`) run on the supervisor. Errors and messages are unchanged.
  - Run lane: `runs.simulate` runs the engine in a child.
    - Args go in as JSON on stdin.
    - Events come back as JSON lines (steps from the TIMING lines, result, error).
    - The result run_id is checked: 64 hex, a folder directly under out, not a symlink.
    - V04 nonce = job id, as before.
  - `jobs.py`:
    - New state `cancelled`.
    - The process record (pid, pgid, start, token, out, scratch, pins) is saved.
    - New route `POST /jobs/{id}/cancel`. A queued job is cancelled and never runs. A running run has its group killed. An ended job answers 409 `job_ended`. A running non-run job answers 409 `not_cancellable`.
  - `app/src/api/types.ts` regenerated.
- WP2 restore, pid reuse, SIGTERM handler, sweep, cancel scratch delete:
  - `_restore` checks each running record.
    - It signals only when the leader has the SAME start time, or when pgid members carry the token, which is always derived from the job id (never from the stored field).
    - Then it kills the group (SIGTERM, then SIGKILL), waits until it is empty, drops the scratch and marks the job failed `server_stopped`.
    - A reused pid, a foreign token or pgid != pid is never signalled.
  - Group listing and argv are read without spawning:
    - macOS: libproc `proc_listpids` and sysctl `KERN_PROCARGS2`.
    - Linux: /proc.
  - Startup sweep (`sweep_scratch`, retention `sweep(dead_now, owned)`): removes `.tmp-*` scratch whose draft names that exact folder and whose owner is dead, on this host. Owned and live scratch is kept. Folders with no draft follow the 24 h TTL.
  - `retention.discard_scratch`: removes only the exact recorded path. It refuses symlinks, paths outside out, non-`.tmp-` names and swept names. It renames aside, then rmtree, so of two concurrent callers only one removes the folder.
  - Cancel and kill: after the group is empty, the supervisor deletes the stored scratch.
  - Cancel after the result line: the job stays done with its result.
- WP3 memory cap, bounded records, GC job pin:
  - Linux: `RLIMIT_AS` is set in the child's own `-c` prelude as a backstop only, at `max(cap x 4, 16 GiB)` and never above the inherited hard limit. RLIMIT_AS counts virtual memory, so it is not the cap.
  - Cap on every OS: the RSS watchdog sums the group every 0.05 s and kills the group over the cap.
    - macOS reads `phys_footprint` (proc_pid_rusage V2; offset 72 checked against the SDK header and `/usr/bin/footprint`).
    - Linux reads statm RSS.
  - `memory_cap` comes only from the watchdog flag or from exit 86 with the prelude's marker.
  - Run cap derives from the D-2.5 budget the chunk model uses. New `engine/b2p/budget.py` holds the constants (unchanged); store.py re-imports them. Run cap = ceil((8e9 - 0.44e9) / MiB) + 256 = 7,466 MiB.
  - Caps for ingest and seed come from env: `B2P_CHILD_MEM_MB`, `B2P_INGEST_MEM_MB`, `B2P_SEED_MEM_MB`. Each has a minimum of 64 MB and a maximum of physical RAM.
  - Bounded job records: `JOB_RECORDS_MAX` 500 newest finished records are kept; queued and running jobs are never dropped. Env `B2P_JOB_RECORDS_MAX`.
  - GC job pin (V03 carry): queued and running job records pin their generations (`Job.pins`). gc reads `<workspace>/jobs` for each workspace it scans. An unreadable record makes gc delete nothing. Works with V03b's re-list rule (job pins are read after the re-list).
  - `JobRunner.stop()`: kills a running run's group and drops its scratch. A run that already sent its result stays done.
- Files:
  - api/b2p_api/supervisor.py (new), jobs.py, runs.py, projects.py, app.py
  - engine/b2p/budget.py (new), retention.py, store.py, public.py
  - app/src/api/types.ts
  - bench/api_jobs.py (new, manual bench)
  - api/tests/test_supervisor.py (new), test_orphans.py (new), test_memcap.py (new), test_runs.py, test_jobs.py, conftest.py (autouse no-fork fixture)
  - engine/tests/test_retention.py
- V04 carried in, proven:
  - Cancel uses the draft's stored scratch path. `find_scratch` reads the draft in out/.tmp-<run_hash>-<job id> and accepts it only when draft.scratch equals that folder. The path is never rebuilt from run_hash (test_orphans, test_runs cancel tests).
  - Reuse returns the same run_id for an identical run (test_cancelling_one_of_two_identical_concurrent_runs_leaves_the_other_to_publish).

## NOT DONE

- Live worker (D-4.2 live lane, D-4.5): not built here. No live worker exists yet. The supervisor has the hooks (spawn with token, watchdog-only cap). CARRYOVER -> V25 (RUNBOOK-v2 V25 WP1 "live worker + evaluate"; V08 unblocks it).
- Pre-imported standby run child (removes the +0.6 s run-lane import cost; team lead 2026-11-07 accepted the cost for now). CARRYOVER -> V25.
- D-2.5 sum over 8 GB (FOR THE TEAM LEAD 2): chunk sizing kept; decide after the B10 footprint measure on a full 434k chunk. CARRYOVER -> V25 (or Phase S).
- Linux RLIMIT_AS and /proc group listing were not run on Linux here (Mac only). The Linux tests skip on Darwin with a reason; CI (ubuntu) runs them. Owner: project lead at the merge gate (CI).
- Compile, refresh and calibrate jobs still run in-process on the worker thread, so a cancel of one of them answers 409 `not_cancellable`. ARCH-16 names run, live, ingest and seed children only.

## BUGS

- WP1 checker: `kill_group` raised PermissionError (EPERM) on a zombie-only group on macOS, so concurrent cancels gave HTTP 500. Cause: killpg EPERM was not handled. Fix: EPERM counts as present, then the code waits until the group is gone. Tests: test_kill_group_on_a_group_of_unreaped_zombies_waits_and_never_raises, test_concurrent_cancels_of_a_running_run_answer_200_or_409_never_500.
- WP1 checker LOW, fixed as wrong output: a cancel after the result line marked a published run cancelled. Fix: the result wins. Test: test_a_cancel_after_the_result_line_keeps_the_published_run_done.
- WP1 checker LOW, fixed: a child result run_id was trusted. Fix: `_checked_run_id`. Tests: test_a_result_line_that_names_no_run_folder_under_out_fails_as_internal, test_a_result_naming_a_symlinked_folder_fails_as_internal.
- WP2 checker: restore used the record's stored token, so a forged record for job D could kill job A's group. Fix: the token is always JOB_FLAG + job.id, and pgid != pid is never signalled. Tests: test_a_record_carrying_another_jobs_token_never_signals_that_group[wrong|None], test_a_record_whose_group_is_not_its_pid_never_signals.
- WP3 checker: `stop()` after the result line marked a published run failed. Cause: the job was ended before the worker's finish. Fix: kill first, then let the worker decide. Tests: test_a_server_stop_after_the_result_line_keeps_the_published_run_done, test_a_watchdog_kill_after_the_result_line_keeps_the_published_run_done.
- WP3 checker HIGH-1 (valid runs would be killed): the run cap of 5,120 MiB was below the engine's planned chunk peak (about 7.55e9 B at 434,176 parcels). Fix: the cap derives from the same D-2.5 constants. Test: test_the_largest_default_chunk_the_engine_plans_fits_under_the_run_cap.
- WP3 checker HIGH-2: Linux RLIMIT_AS at the RSS cap would kill runs on many-core servers. Fix: RLIMIT_AS is a backstop (4x, at least 16 GiB) and the watchdog is the cap. A plain exit 86 is no longer memory_cap. Tests: test_the_linux_backstop_is_a_generous_multiple_of_the_cap, test_a_capped_child_exiting_86_on_its_own_is_not_over_memory, test_the_preludes_memory_error_handler_is_over_memory.
- WP3 checker HIGH-3: the 0.25 s sample let a 256 MB cap reach 1.8 GB, and pti_resident_size misses compressed pages. Fix: phys_footprint, 0.05 s. Tests: test_the_macos_footprint_struct_matches_the_sdk_header, test_the_watchdog_stops_a_fast_allocator_close_to_its_cap.
- WP3 checker LOW, fixed: env caps above physical RAM are refused (test_a_memory_cap_above_physical_memory_is_refused). A cancel or wait on a pruned job gave KeyError 500 and now answers 404 (test_cancel_of_a_job_pruned_after_its_lookup_answers_404, test_cancel_of_a_run_pruned_while_cancel_waits_answers_404).
- Lead-gate checker (project lead, on 3855170): run and seed children got only the base 6, so B2P_STATE (silent wrong state pack), B2P_DATA_LOCK, the DuckDB limits and B2P_PARCELS_PER_CHUNK set on the API never reached a run. Cause: ARCH-16 env allowlist too narrow. Fix: `ENGINE_ENV` passed to run and seed children (team lead decision 1, 2026-11-07); ingest stays base 6. Tests (red first, 3 failed): test_the_engine_child_env_adds_exactly_the_named_engine_settings, test_the_seed_store_child_sees_the_base_six_and_the_engine_settings, test_a_run_child_sees_the_base_env_and_the_engine_settings; test_the_ingest_child_sees_exactly_the_base_six now plants the engine settings too.
- Lead-gate LOW, fixed: cancel and simulate signalled the stored pgid even after the leader was reaped and the group was empty (pid-reuse window). Fix: `supervisor.stop_child` skips an empty group, or one that a reused pid now leads, once the leader is reaped; it still kills members left behind. Tests: test_stop_child_skips_a_reaped_empty_group_without_signalling, test_stop_child_still_kills_members_left_after_the_leader_was_reaped.
- WP2 builder: the restore stand-in test's child work returned {} on kill. Changed to raise, as simulate does.

- V08b (post-merge CI red on ubuntu, main 4842b31, run 42411002041: 5 env tests failed). Cause: the runner has no TMPDIR. child_env passes only the base names present, so the tests' "exactly the base six" sets differed. This was a test bug, not a product bug. Fix: the env tests set every base name (TMPDIR, HOME, LANG) before they compare (api/tests/test_supervisor.py planted_env, api/tests/test_runs.py run env test). Reproduced first with `env -u TMPDIR -u LANG` (5 red), then green with and without those variables. The Makefile pytest line now has `-rs`, so CI prints skip reasons. Expected Linux skips: the 2 darwin-only memcap tests ("the real macOS skip", "the macOS footprint path"). The Linux RLIMIT_AS test runs there.

- V08c (CI red on ubuntu, main 4a6f846, run 42412674413): test_cancelling_one_of_two_identical_concurrent_runs_leaves_the_other_to_publish failed with "False or 'running' == 'done'". Cause: a test race, not a product bug. B can publish (its scratch renamed into out/<run_hash>) before its job state turns done, and the test accepted only "scratch present" or "state done". Proof: the assert was instrumented and run 40x under 6 CPU burners with `env -u TMPDIR -u LANG`. 1 of 40 failed, and in that run B's scratch was gone, out/<run_hash> was published and the state was running; out held only B's folder. Cancelling A never touched B. Fix: the test now waits on the real condition "B's scratch is present or B's run folder is published" (no sleep). Re-stress after the fix: 0 of 20 failed under the same load. make test lint: pytest 4157 passed, 2 skipped; vitest 354 passed, 9 skipped; e2e 31 passed; ruff, format and mypy clean (vitest was re-run after `pnpm install` in the fresh worktree).

## BENCH

No `make bench` stage is touched on the engine hot path. The only engine edit is constants moved to budget.py (same values), plus retention sweep, discard and job pins (startup and gc only). `make bench` result: see the BENCH-RUN line below. Paired API numbers: synthetic seed store, Apple M2 8 cores, before = untouched b33f655 tree.

- API read p95 during a run (200 GET /api/jobs/<id>, 8 queued runs):
  - before: 2.599 and 2.592 ms
  - after WP1: 0.613 and 0.617 ms
  - after round 1: 0.761 ms
  - Load 3.9 to 5.2. Verdict: kept. The engine no longer shares the API's GIL.
- Child cold start, trivial `-I -c pass`, median of 20:
  - before (subprocess.run): 12.73 and 12.79 ms
  - after (supervisor): 13.64 and 13.61 ms (+0.9 ms for the reaper thread and the start-time sysctl)
  - Load about 4.
- Run child cold start, spawn with the full prelude to the first event line: median 685 ms over 10 (612 to 712). Not judged: load 4.7 to 5.2.
- Run job wall (synthetic, 4,096 draws): mean 0.113 s before, 0.814 s after. The cost is about 0.6 s of engine import in the child (`-X importtime`: scipy.stats via b2p.draws qmc 0.33 s). ARCH-16 and D-4.2 require the separate run child, so the import cannot be avoided in-process. No budget was declared before the change (session miss). See FOR THE TEAM LEAD 1. Not reverted.
- Cancel latency, from the cancel call to an empty group with the scratch gone: median 15.8 ms over 10. Load 3.76 (judged).
- Runner start with 100 records (10 left running): WP1 5.91 to 6.08 ms, WP2 6.69 to 6.81 ms (orphan checks and sweep; startup only). Load 2.6 to 3.8 (judged).
- Restore:
  - 1,000 records: before 0.034 s; after, first start 0.061 s (prunes to 500), later starts 0.015 s.
  - 10,000 records: before 0.438 s; after, first start 0.965 to 1.044 s (one-time unlink of 9,500 files), later starts 0.015 s.
  - Not judged: load 4.6 to 4.9.
- Watchdog cost:
  - One group sample: 7.3 to 9.3 us. At 20 Hz that is about 0.015% of a core.
  - Busy child wall without and with the watchdog (medians of 5): 1.352 vs 1.445 s and 1.354 vs 1.266 s. Within noise.
- BENCH-RUN: `make bench SESSION=V08` exit 7, not judged, load 4.71 (14:52, after merge of 32f2a5d). No engine hot-path stage changed. Judged bench and new baseline.json: project lead at the merge gate.

## NUMBERS

All synthetic unless labelled otherwise.

- Overshoot at 0.05 s sampling, 512 MB cap:
  - paced allocator (3.6 GB/s reached): 515 to 616 MB
  - unpaced memset (about 10 GB/s): 971 to 1,126 MB
  - test bound with 8 CPU burners: 541 to 748 MB
- At 0.25 s, the old value: 1,012 MB (512 cap) and 1,797 MB (256 cap).
- phys_footprint for a 300 MB child: 307.0 MB; `/usr/bin/footprint` gives 307 MB.
- Planted group (leader 300 MB plus grandchild 300 MB, cap 512): killed at 631 MB in 0.27 s (at 0.25 s sampling).
- Run cap 7,466 MiB. Model peak at the default chunk (434,176 parcels): 7,204 MiB, so 262 MiB headroom.
- 3 MB stdin with 6 MB stdout and 4 MB stderr: 0.03 s, no deadlock. fd count unchanged after 50 spawns. No zombies.
- 200 MB of stderr with a 64 KiB tail: parent maxrss +0.4 MB.
- Engine-library private virtual size on macOS (vmmap, shared cache excluded): 1.5 GB for a 194 MB footprint. This is the reason for the HIGH-2 fix.

## CHECKS

- Gate, ARCH-16 gate cells (final Reality Checker, run 8: PASS):
  - no-fork: os.fork, _posixsubprocess.fork_exec and subprocess._fork_exec raise for every API test (autouse conftest); full API suite green. PASS.
  - env: the ingest child sees exactly the base 6; run and seed children see the base 6 plus exactly the named ENGINE_ENV settings. All this holds even with HTTPS_PROXY, NO_PROXY, SSL_CERT_FILE, B2P_LLM_*, B2P_STATEWIDE, B2P_GEO_BASE_URL and LD/DYLD/PYTHON* set, which no child gets. PASS (re-run after the lead-gate fix).
  - ingest parity: stdin delivered (>1 MB), stdout and stderr captured, timeout kills the whole group including a grandchild. PASS.
  - memory: a planted over-cap child is killed on macOS. The Linux test skips on Darwin ("RLIMIT_AS is a Linux path (CI)"). PASS on Mac; Linux by CI.
  - restart: SIGKILL the API mid-run, then restart. Zero old-pgid members, job failed, scratch gone, resubmit has one child per job. Also passes with a child that ignores SIGTERM and with a grandchild. PASS.
  - pid reuse: a record with a different start time, a None start, another job's token or a bare token is never signalled. PASS.
  - cancel: with a SIGTERM-ignoring child, the SIGKILL path leaves no pgid member and no scratch. Cancelling one of two identical jobs lets the other publish with the same run_id. PASS.
  - startup sweep: unowned scratch is removed, owned and live scratch is kept, the prefix trap and symlinks are refused. PASS.
  - GC job pin: the pinned lock_sha survives gc while its job runs, and is collectable after the job ends. PASS.
  - Live p95 <= 150 ms or job: no live worker yet (CARRYOVER). Read p95 during a run is 0.76 ms.
  - Cold start: measured (BENCH).
- Race tests: test_concurrent_cancels..., test_cancelling_one_of_two_identical..., the stop-after-result tests and the fast-allocator test each passed 3 to 5 times across checkers. No flakes.
- `make test lint`, before the 32f2a5d merge (on 4bd7151 plus the comment fix):
  - pytest: 4150 passed, 2 skipped
  - vitest: 25 files, 354 passed, 9 skipped
  - e2e: 31 passed
  - ruff: all checks passed; format: 374 files formatted; mypy: no issues in 86 files
  - After the lead-gate env fix (15:09, load 2.7): pytest 4157 passed, 2 skipped; vitest 25 files, 354 passed, 9 skipped; e2e 31 passed; ruff clean; 375 files formatted; mypy no issues in 86 files. No engine code changed in this round, so no bench (project lead: judged bench on 3855170 exit 0, bench/results/20261107T200553Z.json).
  - After merging 32f2a5d: pytest 4154 passed, 2 skipped; vitest 25 files, 354 passed, 9 skipped; e2e 31 passed; ruff clean; 375 files formatted; mypy no issues in 86 files.
- Agent runs: 8 of 8.
  - 1 WP1 builder (Workflow Architect)
  - 2 WP1 checker (AI-Generated Code Security Auditor): FAIL, EPERM
  - 3 WP2 builder (Software Architect), which also fixed the WP1 bugs
  - 4 WP2 checker (Workflow Architect): FAIL, token
  - 5 WP3 builder (Software Architect), which also fixed the token
  - 6 WP3 checker (Reality Checker): FAIL, stop race plus HIGH-1 to HIGH-3
  - 7 round 1 builder (Software Architect)
  - 8 round 1 checker (Reality Checker): PASS
  - Lead-gate round (after 8/8): the session lead made the env fix and the stop_child LOW directly, tests first, on the team lead's decision 1. No agent run was left, so no separate checker ran on this fix; the project lead's gate re-checks it.
  - Deviation: to fit the 8-run cap, the WP1 and WP2 confirmed fixes were folded into the next WP's builder and re-checked by that WP's checker. These were not separate review rounds with the same checker type.

## FOR THE TEAM LEAD

1. DECIDED by team lead 2026-11-07: the run-job +0.6 s import cost is accepted as the ARCH-16 lane cost; a pre-imported standby child goes to V25 (CARRYOVER). Was: run-job wall now carries about 0.6 s of child engine import (synthetic 0.11 s to 0.81 s).
2. DECIDED by team lead 2026-11-07: keep chunk sizing; decide after the B10 footprint measure on a full 434k chunk (CARRYOVER -> V25 or Phase S). Was: store.py reserves no live-worker or ingest share; largest chunk + API + margin = 8.27e9 B, already over the 8 GB D-2.5 sum.
3. RESOLVED (team lead 2026-11-07, ARCH-16 amended): run and seed children now get the named non-secret engine settings (ENGINE_ENV). Still not passed: MALLOC_ARENA_MAX and OPENBLAS_NUM_THREADS (not B2P settings; ask if wanted).
4. TEAM NOTE (behaviour change):
   - Job state `cancelled` and route POST /jobs/{id}/cancel are new.
   - Job records now carry `process` (pid, absolute out and scratch paths, token) and `pins`. This is fine for a loopback single-user app; redact for a hosted venue (D-4.12 static site is unaffected).
   - Finished job records over 500 are deleted (oldest first).
5. TEAM NOTE: engine WARNING logs from a run child go to its stderr tail, which is logged only when the job fails. Before, they reached the API log.
6. TEAM NOTE: the first API start on a workspace with thousands of old job records prunes them synchronously (10k records: about 1 s, once).
7. Merge gate: CI ubuntu must run the Linux-only memcap tests (RLIMIT_AS backstop, /proc group listing), which skip on this Mac. Judged `make bench` at load <= 4 and new baseline.json (here: not judged, load 4.71).
8. Commit, merge and push need your OK. Local commits only on v3/V08; nothing pushed.

LOW (not fixed):
- A grandchild that calls setsid escapes the group kill and the watchdog sum.
- With no timeout (the run lane), a daemon holding the pipes outside the group would hang communicate.
- Restore stops orphans one by one, worst case about 15 s per stuck record.
- `stop()` can block for grace + 30 s + 5 s.
- `stop()` during the run job's pre-spawn or spawn-to-attach window finds no child, so a child can start after stop returns; the next start's restore covers it.
- `run_capture` children (ingest, seed) have no job record. After an API SIGKILL they end by BrokenPipe or their time limit.
- The cap headroom (262 MiB) assumes footprint is about maxrss. Footprint at the full 434k chunk is unmeasured (Phase S).
- Python 3.12 posix_spawn has no closefrom, so fds that C libraries open without CLOEXEC can reach children. Same as the old close_fds=False path.
- bench/api_jobs.py has no `--help`.

## NEXT

V25 builds the live worker on this supervisor (watchdog-only cap, respawn; standby pre-import also fixes item 1). Unblocked: V24, V25, V26, V32. Phase S: measure footprint at the full chunk on the server; CI Linux memcap run.

SKILLS USED: caveman, error-handling-patterns, python-testing-patterns, python-patterns, superpowers:test-driven-development, superpowers:systematic-debugging, superpowers:verification-before-completion (find-skills not run this session)
READY: unblocks V24, V25, V26, V32
