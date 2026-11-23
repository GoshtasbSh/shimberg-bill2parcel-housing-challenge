# Session V25: live worker, run lane, amendment jobs

## PREP plan

Written 2026-11-16 00:35 EST on the lead's PREP prompt. Read only: no code, test, rule, data or store change; no make test lint, bench or run. Branch v3/V25 from main fe636472.

### The fence (RUNBOOK-v2 "### V25", line 587; v2 §3 row line 864; A4)
- V25 = B10 + B10b. Implements ARCH-16 (run lane), ARCH-11, ARCH-12; D-4.5, D-4.2, D-4.6, D-3.1; FI-4, FI-34. Unblocks V27, V25b.
- A4 (STATUS "A4 Alachua app first"): depends on V23 and V08 only, runs on the REAL Alachua store (CO_NO 11) V23 builds. A 67-county synthetic fixture only where tests need many counties. The statewide grid re-bake moves to Phase S (V35, RM9).
- WP1 live worker + `evaluate` endpoint over the mapped store. Gate: slider == job byte-equal; p95 <= 150 ms or the request becomes a job. Builder Software Architect, checker Model QA Specialist.
- WP2 run lane + API p95 during a run and during a statewide evaluate. Builder Workflow Architect, checker AI-Generated Code Security Auditor.
- WP3 B10b: affected-county and statewide amendment jobs, clause-lever levels (3-5 each), 5 lever grids (hard-cost scale, fee multiplier, r_dev, rent premium, beta quantile; D-4.12 line 164), cache keyed by run_hash. Builder Software Architect, checker Reality Checker (wall vs a target declared before measuring, N7; cache bytes).
- Every grid/cache entry records the data.lock lock_sha; any output built on a synthetic store carries `synthetic: true`, with a failing test if missing.
- D-3.1: the API reads the engine's per-draw diff; the API `_minus` percentile subtraction is removed.
- Bench: live p95 Alachua / RPC / synthetic statewide; decoded RSS of the live worker counted in the 8 GB sum (D-2.5, FI-34). Gate `make test lint bench`.

### File:line map (main fe636472; graphify query ran, but the graph is stale and hit only compiler `evaluate`, so this map is from grep)
- Run lane already on posix_spawn (V08): `api/b2p_api/runs.py:485-571` `simulate` spawns `RUN_CHILD` (runs.py:82) through `supervisor.spawn` (supervisor.py:266). The fence's "runs.py:420 in-process" and "projects.py:282-298" are stale. Left for V25: the pre-imported standby run child (V08 CARRYOVER, STATUS line 224, about +0.6 s per job).
- `api/b2p_api/jobs.py:224` `JobRunner`: one worker thread, FIFO. The live lane must never queue behind it (D-4.2): a separate path, not `runner.submit`.
- `api/b2p_api/supervisor.py:331` `watch_memory`: "the live worker (not built yet) is meant to use this alone, without RLIMIT_AS". `child_env` (supervisor.py:172) already passes the live-worker engine settings (STATUS line 223).
- `api/b2p_api/app.py:92-108`: D-2.5 caps. `RUN_MEM_MB` = 7,466 MB for the run child alone. A live-worker share must be added and the sum kept at 8 GB.
- `api/b2p_api/runs.py:232` `cached`: the pattern V23 plans to reuse for `livestore.py` (LRU by mapped bytes).
- `api/b2p_api/runs.py:736-822` `_minus` and `_county_delta`/`diff_runs`: percentile subtraction to remove (D-3.1). Replaced by the engine per-draw diff (`engine/b2p/aggregate.py:124` `_diff`, edited by V21).
- `engine/b2p/hazard.py:1192` `evaluate(atoms, u, overrides, *, ceiling, methods, settle, chunk_blocks)`; `hazard.py:394` `Overrides` has cost_scale, rent_scale, fee_per_unit, fee_multiplier only. r_dev and beta quantile levers are missing; adding them edits hazard.py (V21 edits it now).
- New files planned: `api/b2p_api/live.py` (worker spawn, respawn, per-request time limit, framed stdin/stdout protocol), `api/b2p_api/evaluate.py` (route), `engine/b2p/levers.py` (clause levels, grids, cache), `bench/live_p95.py`, `bench/api_p95.py`.

### Failing tests first
WP1 (`api/tests/test_live.py`, `engine/tests/test_levers.py`):
1. `test_slider_equals_job_byte_equal`: Alachua store, fee / cost / rent x 3 points; slider Figure bytes == job Figure bytes (D-4.5).
2. `test_live_worker_not_in_api_process`: evaluate runs in a child pid != API pid.
3. `test_live_request_over_limit_becomes_job`: planted slow evaluate past the time limit returns a job id, never a partial answer.
4. `test_live_never_queues_behind_run`: evaluate answers while a run job holds the runner.
5. `test_live_worker_respawns_after_kill`: SIGKILL the worker; next request succeeds; no foreign store read.
6. `test_evaluate_refuses_unknown_or_unfinished_run`: wrong run_hash, partial store.
7. `test_slider_figure_has_cannot_say_line` (D-3.2, G142).
8. `test_synthetic_store_output_is_stamped` and `test_entry_records_lock_sha`.
WP2 (`api/tests/test_runs.py`, `api/tests/test_supervisor.py`):
1. `test_standby_child_is_preimported_and_single_use`.
2. `test_api_read_p95_during_run_within_1_25x_idle` (N7 threshold, `estimate`; bench, not a unit gate on the shared Mac).
3. `test_diff_reads_engine_per_draw_band` (D-3.1): API band == engine band; `_minus` gone.
4. `test_live_memory_share_in_8gb_sum`: run + API + live caps <= 8e9 B.
WP3 (`engine/tests/test_levers.py`, `api/tests/test_amend.py`):
1. `test_grid_point_equals_job_figure` per lever.
2. `test_clause_lever_has_3_to_5_levels`.
3. `test_amended_job_runs_only_affected_counties` (67-county synthetic fixture).
4. `test_cache_key_is_run_hash_and_purged_on_lock_change`.

### Interfaces assumed from unmerged sessions
- V23 (prep 2f68bdd; lead answers STATUS line 420): live store = Arrow IPC mmap per run_hash under the run folder, one file under 256 MB or per-county shards; schema version in file metadata and manifest; `api/b2p_api/livestore.py` with LRU 1,024 MB mapped bytes; stored U + draw-frame hash, shocks, parameter draws; split cost terms (fees, parking, review). Over-cap shard -> job lane. I assume V23 owns livestore.py and V25 only calls it; if V23 lands without it, V25 builds it.
- V21 (unmerged, worktree V21 e3dabbe8): `hazard.evaluate` signature as on main plus the 2.0.0 assumption set; draws R=16 x m=64 (TL4); aggregate per-draw diff for D-3.1. Names are mapped at the full GO.
- V08 merged: supervisor, ENGINE_ENV, cancel route.

### BUILDABLE NOW
No active session (V20, V11e, V21, V34) edits `api/b2p_api/` or `bench/` (checked `git diff --name-only main...HEAD` in each worktree; V34 edits Makefile, V21 and V11e edit app/src/api/openapi.json). Candidates that need no unmerged dependency:
- BN-1 live-worker process shell in new `api/b2p_api/live.py`: spawn through supervisor, watchdog-only cap, respawn, per-request time limit, request framing, job fallback; tested with a stub evaluate (no store). No route yet (a route changes openapi.json, which V21 and V11e edit).
- BN-2 pre-imported standby run child (V08 CARRYOVER) in `supervisor.py` / `runs.py`, with its wall before/after on the existing run bench.
- BN-3 `bench/api_p95.py`: API read p95 idle vs during a run (harness only, not judged).
Not buildable now: evaluate over the store (V23), r_dev and beta levers (hazard.py, V21), D-3.1 diff (aggregate.py, V21), grids and amendment jobs (V23 + V21).

### Risks
- Memory: RUN_MEM_MB 7,466 already fills the 8 GB sum (V08: 8.27e9 B over). A live share forces a lower run cap or a TL decision; footprint at the full chunk is unmeasured (STATUS line 225).
- p95: D-4.6 estimate 8.8 ns per atom-draw; Alachua atoms now 46,258 (STATUS line 431) x 1,024 draws is about 0.42 s dense per side, before settling. 150 ms likely needs the settled share or becomes a job. Measured, never assumed.
- Byte equality needs the same atom order, 4096 blocks, fixed threads (V21 now evaluates on 4 threads, e3dabbe8) in both lanes.
- Real Alachua store depends on V11e, V20 e0 and V21 merging first; numbers move until then.
- Shared Mac: builder timings carry uptime load, "not judged".

### TEAM LEAD questions (recommended answer first)
1. TL5 (Alachua case, A4): (a, rec.) V25 runs on V23's real Alachua store; only the D-4.6 statewide p95 bench uses a synthetic store (Alachua atoms replicated to 658k, no download), stamped `synthetic: true`; (b) no synthetic statewide bench until Phase S.
2. TL6 live scope: (a, rec.) county and RPC live while measured p95 <= 150 ms at that scope; otherwise that scope is a job; statewide sliders always jobs plus pre-baked grids (D-4.6). On the Alachua store, RPC = the Alachua members present, labelled; (b) county only.
3. N7 amendment wall target, declared before WP3 measures: (a, rec.) affected-county (Alachua) amendment job wall <= the measured full Alachua run wall at the same draws, `estimate`; statewide target deferred to Phase S; (b) a fixed seconds value from you.
4. Live memory share: (a, rec.) live worker cap = V23 LRU 1,024 MB + worker margin, run cap lowered by the same amount so the sum stays 8 GB, measured footprint reported; (b) keep the run cap and record the sum over 8 GB as known.
5. Lever set: (a, rec.) add r_dev and beta quantile to `Overrides` after V21 merges (5 grids as D-4.12 line 164), 5 levels each, `estimate` ranges from the assumption set bounds; (b) 3 grids now (cost, fee, rent) and the rest CARRYOVER -> V25b.
6. BUILDABLE NOW: (a, rec.) GO BN-1 to BN-3 before V23 merges; (b) wait for V23.

OTHER-TEAM (lead does not act): any push; Phase S statewide re-bake and real statewide p95 (server, TL10, v3-g); counsel on exporting grids for the public site (B10c, V27).


## BN BUILT (BUILDABLE NOW, lead GO 2026-11-16, STATUS "A-wave prep answers")

Lead answers Q1-Q6 all (a). Main merged first (593a3d17). Only BN-1 to BN-3 built; the rest waits for V23 and the full "GO V25". No checker agent run (prompt rule). Builder timings carry uptime load and are not judged.

### Commits
- 1ea78417 BN-1: `api/b2p_api/live.py` `LiveWorker`, `api/tests/test_live.py`.
- 735b3b11 BN-1 fix: `close()` waited for a busy request up to its time limit (found writing BN-3; red test first, then fixed: kill the group first, close pipes under the lock).
- 9f2c87d8 BN-2: standby run child in `api/b2p_api/runs.py`, close at API stop in `api/b2p_api/app.py`, tests in `api/tests/test_runs.py`.
- 2831a09f BN-3: `bench/api_p95.py`, `bench/tests/test_api_p95.py`.

### BN-1 live worker shell (no route, stub evaluate)
- One child per `LiveWorker`, started by `supervisor.spawn` (posix_spawn, own group, engine allowlist env), watchdog-only memory cap (no RLIMIT_AS), kept between requests.
- Protocol: one JSON line per request (`id`, `op`, `args`), one JSON line per reply (`ok` or `error`). The child sends `ready` after start.
- `LiveFallback` (caller turns it into a job), never a partial answer: `time_limit`, `busy`, `memory_cap`, `crashed`, `bad_reply` (reply over its byte cap or not JSON), `start_failed`, `closed`. The worker is killed on each and respawned on the next request.
- `LiveError` for a refusal; the worker stays up.
- Defaults, each `estimate`: time limit 1.0 s (about 6.7 x the 150 ms p95 target); start 30 s; cap `LIVE_MEM_MB` = 1,024 + 256 MB (lead Q4); reply cap 64 MiB.
- Default handlers: `ping`; `evaluate` refuses "not built yet: it waits for the V23 store".
- Tests: 14 pass. Mutants: 5 of 5 killed (no kill on stop, reply cap check off, memory reason lost, restart count, close wait).

### BN-2 standby run child (V08 CARRYOVER)
- One pre-imported run child waits for the next run. It is spawned at run submit and after each finished run, so the engine import (about 0.6 s, V08) overlaps the wait.
- Single use. Taken only when its code, memory cap and environment equal the run's; otherwise it is stopped and a fresh tokened child is spawned.
- Only for a child whose code starts with `STANDBY_SAFE`: it reads its arguments before any work. `RUN_CHILD` now imports `b2p.public.run_simulation` before it reads stdin. Planted test children without the marker never wait as standby.
- An idle standby exits when the API goes away (stdin EOF), and `close_standby()` runs at API stop.
- Behaviour change (TEAM NOTE): a run in a standby has no `--b2p-job=<id>` argv token, so its job record shows `token ""`. At restore only the leader start time proves the group. A standby is kept only when its start time is known. The V08 test that asserted the token now accepts "" with a start time.
- Tests: 9 new pass. Mutants: 2 of 2 killed once a direct take test was added (the first survivor was the take-side key check).
- Targeted suites test_runs, test_orphans, test_jobs, test_memcap: 122 passed, 1 skipped.

### BENCH (BN-2, pre-outage, not rerun after rebuild; `uv run python -m bench.api_jobs`, synthetic sample, 8 queued runs x 256 draws, not judged)
| | load (1 min) | run_mean_s, 3 reps | median |
|---|---|---|---|
| before (593a3d17) | 26.1 / 37.5 / 44.1 | 6.42 / 3.79 / 4.43 | 4.43 s |
| after (9f2c87d8 tree) | 67.0 / 59.1 / 57.6 | 2.72 / 2.92 / 3.14 | 2.92 s |
- (pre-outage, not rerun after rebuild) About 1.5 s less per run job (median) at a higher load: kept. The shared Mac makes the size of the gain noisy; a judged measure belongs on the quiet window.
- (pre-outage, not rerun after rebuild) Idle standby footprint: about 90 MB (phys_footprint, one sample). It exists only between runs: a run takes it at its start and the next one is spawned after the run ends.

### BN-3 `bench/api_p95.py` (synthetic temp sample, never the data folder)
- Phases: idle, during 8 queued runs, during a live worker running a stub evaluate that spins one core. Each busy p95 is compared with idle against `RATIO_MAX` 1.25 (N7, `estimate`). Output stamped `label: synthetic`, `judged: false`, with the load.
- (pre-outage, not rerun after rebuild) One run 2026-11-16 01:05 EST, load 16.0, 200 reads each: idle p95 1.757 ms; run p95 4.637 ms (2.64 x); live stub p95 15.545 ms (8.85 x). Both over 1.25 here. That is a shared Mac at load 16, not a verdict. The live phase is a separate process, so its effect on API reads is CPU contention. The real check needs the judged machine and the real evaluate (WP2).
- Tests: 9 pass (percentile, ratio, within flag, refusals of empty or bad samples, stub label).

### CHECKS (pre-outage, not rerun after rebuild)
- `make test lint` once, under the fulltest lock, 02:05-02:23 EST at 2831a09f, scratch exports set, load 7.9 at start. Exit 0.
  - (pre-outage, not rerun after rebuild) pytest: 6027 passed, 18 skipped.
  - (pre-outage, not rerun after rebuild) vitest: 57 files, 765 passed, 20 skipped.
  - (pre-outage, not rerun after rebuild) playwright: 158 passed.
  - ruff: all checks passed. mypy: no issues in 122 files.

### NOT DONE (waits for V23 and the full GO)
- evaluate over the mapped store and its route (openapi.json is edited by V21 and V11e).
- Lower run cap so run + API + live stay at 8 GB (Q4 a), measured with the store.
- D-3.1 `_minus` removal (V21 aggregate).
- r_dev and beta levers (V21 hazard), grids, amendment jobs.

### LOW
- A restore of a standby-run job logs the existing "record names token ''" warning before it proves the group by start time (jobs.py unchanged on purpose: V08 checker BUG-1 logic).
- If a standby dies between take and the args write, that run fails as `internal` (the next submit spawns fresh). Rare: only an external kill.
- BN-3 code was drafted together with its tests, not strictly test first.

BN BUILT

## BN FIX (lead checker PASS on BN-1 to BN-3, six items, 2026-11-16)

Commit 8b473305. Every item started from a failing test. The two that already passed were made to kill their mutant.
1. `prepare_standby` catches OSError on spawn, logs it and goes on without a standby. A submit stays 202 and a published run stays done. Tests: `test_a_standby_that_cannot_spawn_never_fails_the_submit_or_the_run`, `test_a_published_run_stays_done_when_the_next_standby_cannot_spawn`.
2. Reply-id check: `test_a_reply_to_another_request_id_is_never_taken_as_the_answer`. The handler sends a stale id first; the mutant `if False` now fails.
3. The allowlist test ignores LC_CTYPE (PEP 538 coercion) as well as __CF_USER_TEXT_ENCODING.
4. Restore: a record with token "", a start time and pgid == pid takes a quiet info path ("standby run child, proved by start time only"), not the "forged or corrupt" warning. A tokenless record with no start time is still never signalled. Tests in `api/tests/test_orphans.py`.
5. `RUN_CHILD` sends `{"took": true}` right after it reads its arguments. A standby that ends before that line (watchdog kill while idle, external signal) raises `_StandbyLost`, and the job retries once on a fresh tokened child. A standby that ends after `took` is not retried: the job fails as before. Tests: `test_a_standby_killed_before_it_took_the_args_retries_on_a_fresh_child`, `test_a_standby_that_dies_after_it_took_the_args_is_not_retried`.
6. Live `close()` repeats the group kill while it waits for the lock, at most `LIVE_CLOSE_S` 5.0 s (`estimate`). `_ensure` checks `_closed` right after the spawn and stops the new child. Tests: `test_close_during_a_worker_start_is_bounded_and_leaves_no_child`, `test_a_close_that_lands_during_the_spawn_stops_the_new_child`.

Mutants: 7 of 8 killed. The survivor is equivalent: dropping the start-time condition in item 4 changes only the log line, because with no start time no proof exists and the group is never signalled either way.

Targeted: test_live, test_orphans, test_runs, test_jobs, test_memcap: 146 passed, 1 skipped.

### CHECKS (BN FIX, pre-outage, not rerun after rebuild)
- `make test lint` under the fulltest lock, 02:42-02:55 EST at 8b473305, load 10.6.
  - (pre-outage, not rerun after rebuild) pytest: 6036 passed, 18 skipped. vitest: 765 passed, 20 skipped.
  - (pre-outage, not rerun after rebuild) playwright: 157 passed, 1 failed, so make stopped before lint (EXIT 2). The failure is `[phone-390x844] e2e/results.spec.ts:171` "M2 build condition: the map fits the 390 px frame": `box` was null, so the map was not laid out yet.
- No file under `app/` changed since the green full run at 2831a09f.
- The spec run alone 3 times at load 9.7-11.9: 3 passed. A load flake, not this change.
- `make lint` alone after it: exit 0 (ruff all checks passed, mypy no issues in 122 files).
- Not re-run: the full suite as one green pass at 8b473305. Ask if you want it before merge.

BN FIX BUILT

## Lead items A and B (after checker PASS on 8b473305)

Commit 6b969cd1, test first. No hot-path change, so no bench.
- **A.** `supervisor.spawn` now guards its setup after `posix_spawn`: the start-time read, the reaper thread and the memory watchdog thread.
  - On any failure it SIGKILLs the group and reaps the child: it joins the reaper if one started, otherwise it calls `waitpid` itself.
  - It closes the parent's pipe ends and re-raises, so no orphan waits on stdin and no fd leaks.
  - `prepare_standby` catches `Exception` on the standby spawn only, logs it and goes on.
  - Tests: `test_a_thread_start_failure_after_spawn_kills_the_child_and_closes_its_fds` (reaper and watchdog cases: child gone, no zombie, fd count unchanged), `test_a_standby_whose_spawn_setup_fails_never_fails_the_submit` (202, fresh tokened child), `test_a_published_run_stays_done_when_the_next_standby_setup_fails`.
- **B.** Chose the true bound: `stop_child` takes `gone_s`. `close()` passes the time it has left into every kill wait and into `_stop` (empty group, leader reaped). Close now returns within about `LIVE_CLOSE_S` (5.0 s, `estimate`) plus one 50 ms lock try, not the up-to-10 s `GONE_WAIT_S` per kill.
  - Tests: `test_close_is_bounded_even_when_the_group_never_empties` (busy worker) and `test_close_of_an_idle_worker_is_bounded_when_its_group_never_empties` (idle worker; group never empties, a non-leader member stays): both under 2 s with the bound at 0.5 s.
- Mutants: 6 of 6 caught.
  - No killpg: the test hangs on `waitpid`, stopped by hand.
  - No waitpid, no fd close, and catching only OSError on the standby path all fail.
  - Unbounded first kill: 10.8 s, fail. Unbounded `_stop`: 11.0 s, fail.
- Targeted: test_live, test_supervisor, test_orphans, test_runs, test_jobs, test_memcap: 170 passed, 1 skipped. `make lint` exit 0 (mypy found one fd variable type clash, fixed before the commit).
- Full suite: not run here; it runs at the gate after V23 (lead).

LEAD ITEMS A B BUILT

## Bounded reap after a failed spawn setup (lead item, 2026-11-16)

Original commit 88a664ef, now e16bc62.
- `supervisor.spawn` reaps a child whose setup failed with a WNOHANG loop of at most `GONE_WAIT_S` (`_reap_within`). At the deadline it logs "outlived SIGKILL" and goes on, so it never blocks the API.
- The spawn-failure test lowers `GONE_WAIT_S` to 0.5 s and uses a child that only a kill can end. It fails with a clear message, and its finally block kills any survivor.
- The no-killpg mutant now fails in 5.5 s instead of hanging. Targeted (supervisor, live, orphans): 50 passed.

## RECOVERY after the UF Dropbox outage (2026-11-22 02:23 EST)

Dropbox wiped `.git`, `data/` and `worktrees/`. The lead's replay rebuilt v3/V25 with 5 of 10 commits, and those were not sound:
- 3d274af overwrote `api/b2p_api/supervisor.py` with the content of `live.py`.
- BN-1 fix and BN FIX lost most of their tests.
That tip is kept as tag `v25-replay-broken-3d274af`.

Rebuilt by this session:
- Reset to the PREP commit d80f908 (byte-identical to the old 46d18914 report) and merged main 9bcf58b (de70c52).
- Replayed this session's own transcript in order:
  - exact Write and Edit inputs;
  - the Bash python edits, `cat >>` appends and ruff format and fix runs;
  - mutant `sed`/`cp` steps and errored calls skipped;
  - one commit at each original point with its original subject. Hooks ran; none skipped.
- One manual step: main's `app.py` lifespan has new V27 lines after `runner.stop()`. So the BN-2 `runs.close_standby()` line went in by hand at the same place, with the same text.

| old | new | subject |
|---|---|---|
| 46d18914 | d80f908 | V25 PREP plan (read only) |
| 1ea78417 | 3477125 | BN-1 live worker shell |
| 735b3b11 | 281c789 | BN-1 fix |
| 9f2c87d8 | eb87e8d | BN-2 standby run child |
| 2831a09f | 384931a | BN-3 bench/api_p95.py |
| 01bfcd9d | 7aa822e | BN BUILT report |
| 8b473305 | 7304cfe | BN FIX (6 files +315/-15, same as the original) |
| c54b5aa8 | 85a31ae | BN FIX BUILT report |
| 6b969cd1 | 1fcd226 | lead items A and B |
| 33857361 | 018b952 | report: lead items A and B |
| 88a664ef | e16bc62 | bounded reap after a failed spawn setup |

Checks after the rebuild (load 79 to 162, Proxima busy, not judged):
- Targeted pytest (test_live, test_supervisor, test_orphans, test_runs, test_jobs, test_memcap, bench test_api_p95): 185 passed, 1 skipped.
  - The original was 179 plus 1 skip. The 6 extra tests come from main's restored test files: test_runs has 56 tests on main, against 71 now with V25's 15 added.
- `make lint`: ruff clean, mypy no issues in 141 files, import and call lint pass.
- `make lint` stops at `NOTICE is stale; run b2p data notice`. NOTICE and data.lock equal main's, so this comes from main's data change 9bcf58b, not from V25. Left to the lead (data rule).
- Not run, per the lead: full suite, e2e, bench. The full suite runs at the gate after V23.
- Unrecoverable: none. Every file change and commit came back from the transcript.

RECOVERED

## WP3 part 1: statewide amendment-job route (lead GO 2026-11-22, on main 4cad5d5)
- `POST /api/projects/{id}/amendments/statewide` (api/b2p_api/runs.py `statewide_amendment`): queues one supervised run (kind `run`, so the V27 per-user quota counts it) of the project's committed rules over every county in `COUNTY_FIPS`. A machine without every county refuses 409 `statewide_not_here` with the missing county numbers and queues nothing (A3: this Mac holds Alachua only). The body is the run body without `counties` (422 if named). `create_run` and the new route share `_queue_run`.
- ARCH-24 (f), AM4': `exposure.EXPOSED_403` now also holds `^/api/projects/[^/]+/amendments/statewide`, so an exposed server answers 403 `not_on_exposed_server`. This unblocks V27 WP2b (statewide-job 403).
- Tests first, red then green: `api/tests/test_amend.py` (3), `test_exposure.py` (2). Mutant: drop the missing-county check, the refusal test fails.
- Not yet: the affected-county amendment job (which counties a bill touches), lever grids and clause levels. They need override plumbing in the run pipeline (V21 `hazard_run.py`) and the V23 live store, both unmerged.
- Checks: targeted pytest (test_amend, test_exposure, test_runs, test_openapi) 167 passed; make lint exit 0; mypy clean on 143 files. No bench (route only, no engine change).

## WP3 part 2: lever points and grids (engine, on main 9d49a68 via merge eca1e87)
- `engine/b2p/levers.py` (new, exported through `b2p.public`). One lever point is the run's own from-atoms simulation at one registered level. It returns canonical JSON bytes: run_hash, lock_sha, lever, level, the run's Figures at that point (`figure.answers`) and its ADU rows (D-1.41); `synthetic: true` only when the caller says the store is synthetic.
- The live worker passes the live store's mapped tables; a job reads the release tables. The bytes are equal (test). The default level is the run itself, so the default point equals the run's own Figures and adu.json (test).
- Levers (`assumptions/levers.yaml`, config, every level `estimate`, TEAM LEAD REVIEW below): cost_scale, fee_multiplier, rent_scale (the slider `Overrides`), r_dev (quantile of each class's registered range, every draw at that r), beta_quantile (position in the fitted beta sweep, every draw at that beta with its own fitted alpha, as `hazard_run.beta_sweep`). 5 levels each.
- Grid: `<run>/levers/<lever>.json`, every level in order. Cache key: run_hash, run lock_sha, levers.yaml sha, synthetic stamp. An entry with another key is purged and rebuilt; a matching one is read.
- Engine changes:
  - `runs.reproduce_from_atoms` split into `load_atoms_run` (checks, optional mapped tables) and `remade` (simulate at an optional `LeverPoint`). Reproduce bytes are unchanged (its 20 tests pass).
  - `_hazard_sim` takes `point`; `_point_draws` sets r_dev or beta and alpha before the ADU fit.
  - `hazard_run.simulate` passes `overrides` to `hazard.evaluate` (None = as before).
  - `outcome_draws.outcome_draws_of(table)` split out of `read_outcome_draws`.
- Finding: the planted 2.x sample has no valid permit-class option, only ADUs, so in the tests a lever moves the ADU rows and the permit Figures stay 0. On real Alachua a lever changes permits through the option validity (registered beta point 0: g enters only through which options are valid) and through beta for the beta lever. Real numbers are not measured yet.
- Tests first (`engine/tests/test_levers.py`, 9), red then green. Mutants: overrides not passed to evaluate (killed); cache key ignores lock_sha (killed).
- BENCH (builder, not judged, load 31 to 53 during the lead's full suite): `reproduce_from_atoms` on the planted fixture, median of 7, after: 98.1 and 104.0 ms. The before tree did not load (PYTHONPATH not honoured by the editable install), so there is no before number here. The change only restructures the calls and adds one `None` argument; the lead's quiet-window bench is the judge.
- Checks: engine neighbour tests (levers, v23 reproduce, v23 livestore, v21 run v2, public) 87 passed 2 skipped; ruff clean; mypy clean on 152 files.
- Not yet: the evaluate route (WP1 API), clause-lever levels, affected-county amendment job.

### TEAM LEAD REVIEW (levers.yaml, all `estimate`, editable there)
| lever | levels | default | basis |
|---|---|---|---|
| cost_scale | 0.8, 0.9, 1.0, 1.1, 1.2 | 1.0 | plus or minus 20% of the run's hard cost |
| fee_multiplier | 0, 0.5, 1, 1.5, 2 | 1.0 | no fees to double today's fees |
| rent_scale | 0.9, 0.95, 1.0, 1.05, 1.1 | 1.0 | plus or minus 10% of the run's rents |
| r_dev | quantiles 0, 0.25, 0.5, 0.75, 1 of the TL13 range | 0.5 (the run's own drawn r) | D-1.43 range 0.5 to 1.0 spaces per unit, ADU 0 to 1.0 |
| beta_quantile | sweep positions 0, 0.25, 0.5, 0.75, 1 | 0.0 (the run's own beta) | the fitted beta sweep on [0, beta_cap] |

## WP1 BUILT: live evaluate route (D-4.2, D-4.5, D-4.6)
- `api/b2p_api/evaluate.py` (new). `POST /api/projects/{id}/runs/{run}/evaluate` with `{lever, level}`. The order:
  1. Refuse an unknown lever or unregistered level 400 (`unknown_lever`, `not_a_level`, the registered levels listed; since the 2026-11-23 walk: a level outside the lever's range, or an off-sweep beta_quantile), a non-finite level 422, an unknown run 404, a run without a readable manifest 409 `run_not_finished`. All before any child is asked.
  2. A point saved under the run (`levers/points/<lever>/<level>.json`) is returned as it is.
  3. Else the live worker child (BN-1 `LiveWorker`, its own process, not behind the job runner) runs `b2p.levers.evaluate_point` over the live store's mapped tables within `LIVE_TIME_S` (1.0 s, `estimate`); the answer is saved and returned.
  4. A `LiveFallback` (time limit, busy, crash, memory cap, bad reply, start failure) becomes a job (202, the Job). The job runs the same handler code in a one-shot supervised worker on the release tables, with a 600 s limit (`estimate`), and saves the point. A worker refusal (`LiveError`) is 409 `evaluate_refused`.
- `GET .../points/{lever}/{level}` reads a saved point (404 `no_point` before it is made).
- The live worker pre-imports the engine before it says ready, so the first request does not pay the import. The API lifespan closes it (`evaluate.close_live`), after the standby run child.
- D-4.5: the slider and the job run one handler. Job bytes = live bytes because the engine point is the same from mapped and release tables (engine test). A synthetic store (the sample label) stamps `synthetic: true` through the handler args.
- Tests first (`api/tests/test_evaluate.py`, 9), red then green. They plant the handler, because a 1.x sample run has no atoms. They cover: answered by a child pid != API pid; a slow point becomes a job, is saved, the next request reads it (same bytes as GET); live answers while a run holds the runner; a SIGKILLed worker respawns; bad lever, level and NaN refused; unknown or unfinished run refused; the worker dies with the API. Mutant: saved-point read dropped, the slow test fails.
- openapi.json and types.ts regenerated; the router declares ApiError for 400, 404, 409 and 422.
- Checks: API pytest (evaluate, exposure, live, openapi, amend, orphans, job_quota) all pass after the ApiError fix (one openapi failure first, fixed); make lint exit 0; mypy clean on 153 files.
- Not measured: live p95 on real Alachua (needs a real 2.x Alachua run and the lead's quiet window). V23's bench: from-atoms about 4.5 to 5.2 s for planted Alachua. So a full point is far over 150 ms, and on this evidence every Alachua point becomes a job unless it is pre-baked in a grid or saved (TL6: live scope only where measured p95 <= 150 ms). A faster live path (county band only, no full Figures) would need a design call: D-4.5 asks for the same Figure bytes as the job.
- LOW: a job point's worker is not attached to the job for cancel; it is bounded by its 600 s limit and closed after.

## Lever pre-bake job (lead decision 2026-11-22)

- Wall target, declared before any measure: the pre-bake of one Alachua 2.x run (5 levers x 5 levels, 25 points) takes under 3 min (`estimate`, lead). Real Alachua lever effects and the real wall are measured at the gate, not here.
- What it does: after each 2.x run the run job queues "sweep" and then "levers" from the worker thread (JobContext.queue), so neither holds a user quota slot. The levers job starts one supervised worker (the live handler code, op "bake") that calls `b2p.public.bake`: one atoms load, every registered point saved at `<run>/levers/points/<lever>/<level>.json`, each the bytes `evaluate_point` gives (D-4.5 unchanged). A saved point is kept. A lever the run lacks (r_dev with no developer parking terms) is named in the job result; its default level (the run itself) is still saved.
- A slider on a baked point is a saved-point read: no child is asked (test pins that no live worker is made). An unbaked point keeps the live and 202-job path.
- Job limit LEVERS_TIME_S 1800 s (`estimate`: 10x the declared target, for a loaded machine).
- Tests: engine test_levers.py 11 (2 new: bake bytes equal evaluate_point, refusals, keep on re-bake, path naming), api test_evaluate.py 11 (2 new: levers job then saved read with no live worker; a 2.x run queues sweep and levers). Mutant killed: the run queues another kind instead of "levers".
- Builder timing (shared Mac, not judged): planted 2-lever bake about 3 s in the test run.

## WP2 remainder

- D-3.1 `_minus`: gone from the API and engine (checked by grep 2026-11-22); the per-draw diff is the engine's. Only the unrelated `bill_minus_today` field remains.
- D-2.5 memory sum: `b2p.budget.LIVE_BYTES` = 1,280 MiB (1,342,177,280 B; `estimate`, lead prep answer Q4: 1,024 MiB live-store LRU + 256 MiB margin) is now one source for the live worker cap (`b2p_api.live.LIVE_MEM_MB`). RUN_SHARE_BYTES = 8e9 - API_BYTES - LIVE_BYTES = 6,217,822,720. DEFAULT_PARCELS_PER_CHUNK 434,521 -> 352,426 (whole blocks 434,176 -> 352,256). RUN_MEM_MB 7,466 -> 6,186 MiB.
- This changes the default chunk size, so the lead measures it in the next quiet window (more, smaller chunks on a 250,000+ parcel county; Alachua's real run size decides whether it is 1 or 2 chunks). Outputs do not depend on the chunk size (D-4.1 blocks by global index), per test_memcap.
- Job-lane workers (a point job, the levers job) run in place of a run child, one job at a time, so they get the run cap; the live worker gets the live cap (test pins both).
- Bench case `bench/live_p95.py` (written, not judged): `uv run python -m bench.live_p95 --run <2.x run> [--data <dir>] --bake` gives the bake wall against the declared 180 s, the live evaluate p50/p95 over mapped tables and the saved-point read p95 against 150 ms. Builder smoke on the planted fixture (load 18.6, not judged): bake 21 points 0.86 s, live evaluate p95 84 ms, saved read p95 0.035 ms.

| TEAM LEAD REVIEW | value | source |
|---|---|---|
| LIVE_BYTES (live worker cap in the D-2.5 sum) | 1,280 MiB | estimate, lead prep answer Q4 |
| LEVERS_TIME_S (levers job limit) | 1,800 s | estimate, 10x the declared 3 min target |
| Pre-bake wall target, Alachua | under 180 s | estimate, lead 2026-11-22, declared before measure |

## WP3 part 3: clause levers (engine)

- `b2p.clauses` (D-3.1, B10b): a clause lever is an approved or edited `parameter` rule with a number value (not bool). Levels = value x multipliers in `assumptions/clause_levers.yaml` ([0.5, 0.75, 1.0, 1.25, 1.5], `estimate`). An int rule is rounded and repeats are dropped. A level the rule's own value check refuses is dropped. Fewer than 3 levels means no lever.
- `edited_rules(rf, rule_id, level)` changes that one rule, tagged `edited` with reviewer `clause-lever`. It keeps the rule's review time, so the same level gives the same file hash.
- `affected_counties(rf, run_counties, place_counties)`: state scope = all run counties; county scope = the named ones; municipality scope = counties holding a parcel in a named place.
- The TEAM LEAD questions Q1 to Q5 (lever definition, affected counties, the amendment job shape, the pre-bake, the N7 wall target) were sent to the lead 2026-11-22. This part is built on default (a) of Q1 and Q2.
- Tests: engine test_clauses.py 4, written before the code.

| TEAM LEAD REVIEW | value | source |
|---|---|---|
| Clause-lever multipliers | 0.5, 0.75, 1.0, 1.25, 1.5 | estimate |

## WP3 part 4: affected-county amendment job and clause pre-bake

- `api/b2p_api/amend.py` (D-3.1, B10b).
  - GET `/projects/{id}/runs/{run}/clauses` lists the run bill's clause levers, their levels and the affected run counties.
  - POST `/projects/{id}/runs/{run}/amendments` takes a `rule_id` and a `level`. A saved amendment is read back (200). Otherwise it gives 202 and a run job (run lane, user quota, data pins).
  - The run job writes the edited bill (one rule at the level, tagged `edited`) to `<run>/amendments/<rule>/<level>/rules.yaml`. It runs that file alone over the affected counties with the base run's seed, draws and metric (common random numbers), then saves `amendment.json` (base run id and hash, rule, level, rules hash, counties, amendment run id).
  - GET `.../amendments` lists the saved ones.
  - An unknown clause or level is refused 400 before any job is queued.
- After each 2.x run the run job queues "sweep", then "levers", then "clauses" from the worker thread (no quota). The clauses job runs every non-default level of every clause lever, one at a time in the job lane, and keeps the saved ones.
- Built on defaults Q3 (a) and Q4 (a) of the TEAM LEAD questions sent 2026-11-22. A lead override reshapes this part.
- Open in this part:
  - A municipality-scope bill is refused 409 `clause_scope_not_here`; the place-to-county map from the store is not built yet.
  - The amended Figure (base bill column plus the per-county per-draw deltas of the affected counties) is not assembled yet. The amendment runs are the inputs it needs.
  - The N7 amendment wall target waits for the lead's number (Q5) before any measure.
- Tests: api test_amend.py 9 (6 new, written before the code; the sample ADU bill has 2 levers, 6 non-default levels). Mutants killed: an amendment that ignores the base seed; a pre-bake that ignores saved amendments.

## WP3 part 5: lead decisions Q1 to Q5, clamp, municipality scope, coupling check

Lead decisions (2026-11-22), recorded here:
- Q1 (a), plus clamp to bounds.
- Q2 (a), with a municipality scope through the run's place table.
- Q3 (a) only with proof of no cross-county coupling, else apply it or fall back to (b).
- Q4 (a), cancellable.
- Q5 targets (`estimate`, declared before any measure): one Alachua clause level <= 1.25 x the base run wall; the full clause pre-bake <= 4 x n_levers x the base run wall. The lead measures.

Done:
- Merge of main bf48ae3 (e7104c0). Merge fix 9688d37: reproduce_from_atoms lost the data root that V30's place unit reads.
- Clamp (615fca2). No statutory minimum or maximum for a clause value is recorded in the repo (b2p.fields.FieldSpec has none: NOT FOUND). The bounds in assumptions/clause_levers.yaml are by definition: every value >= 0, every `_share` field in [0, 1]. A statutory bound goes under `fields` with its citation. Clamped repeats are dropped; under 3 levels means no lever.
- n_levers, with non-default levels in brackets:
  - rules/livelocal.yaml: 29 (100)
  - livelocal-sb1730-2025: 10 (36)
  - livelocal-sb328-2024: 10 (36)
  - livelocal-sb102-2023: 6 (20)
  - livelocal-baseline-2020-2022: 2 (8)
  - A full pre-bake of livelocal.yaml is 100 runs of the affected counties.
  - Each municipality/county rule pair (d003/d004, ...) counts as two levers.
- Municipality scope (fcfd5c4): `place_counties_of(run)` reads a 2.x run's places.parquet (place_geoid to the run counties holding it). A 1.x run has no place table and is refused 409 with that reason.

Coupling check (Q3), read in the code 2026-11-22:
- Shocks do not depend on the run's county set (hazard_draws._shocks). The state z is a fixed uniform column, the RPC z a fixed column per rpc_index, the county z SeedSequence([seed, fips]).
- e, beta and the stochastic frame are per draw. The demand ceiling is per county (hazard_run, D-1.14).
- Coupling found: the ADU alpha of a county with no eligible ADU lot today is pooled over its RPC's eligible lots in the run, else the state's (hazard_run ADU fit, D-1.3 zero-history rule). A subset run can change that pool. Only today's lots calibrate, so a full re-run leaves every pool as in the base run.
- Planned fix:
  - The amendment run covers the affected counties plus, when any affected county takes a pooled alpha in the base run, every run county.
  - The proof test: affected-county assembly == full re-run, 1e-9, on a 2-county planted store, one county with no ADU history.

## WP3 part 6: cancel, coupling widening, assembly proof, amended Figure (lead GO 2026-11-22)

Done:
- Cancel (a0664df). A running "clauses" pre-bake can be cancelled (POST /api/jobs/{id}/cancel). It stops before its next level. A level whose run is killed has no amendment.json, so a later clauses job makes it again; saved levels are kept. Other running kinds still answer 409 not_cancellable.
- Coupling widening (dd820ce). `b2p.clauses.pooled_adu_counties(run)` reads the base run's run.log labels "<fips>: ADU alpha from region|state" (hazard_run.fit_alpha_adu). `amendment_counties` re-runs every run county when an affected county is in that set, or when the run has no run.log (pooling unknown). Otherwise it re-runs the affected counties only.
- The clauses listing now gives `affected` (the scope's counties) and `counties` (the re-run ones). amendment.json carries both.
- Assembly (dd820ce). `assemble_draws` takes the amendment's draws for the re-run counties and the base run's for the others. The state row is the base state plus each re-run county's change, draw by draw. It refuses a county set or draw count that does not match.
- Amended Figure (dd820ce). `amended_figure` gives, for the state and each affected county: today, bill and amended (levels), bill change, amended change and amended minus bill (paired per draw, common random numbers), with p_gt0 on the changes. The record has status "edited", reviewer "clause-lever" and two labels: the edited clause (never approved by a reviewer, D-3.1) and the `estimate` note on levels. It refuses two runs with different frame hashes, or a re-run county whose today changed.
- It is saved as figure.json before amendment.json, so a record always means a whole amendment. GET /api/projects/{pid}/runs/{run}/amendments/figure?rule_id=..&level=.. reads it (404 no_amendment when none).

Proof (engine/tests/test_clause_assembly.py, synthetic 2-county store, planted fitted files):
- In the store, Alachua 12001 has ADU lots. Baker 12003 has none today, so its alpha is pooled from the state (Baker's RPC has no other run county).
- The bill is adu-benchmark scoped to one county, and its adu-min-size clause is moved to its top level.
- 12001 affected: no widening, only 12001 is re-run. Assembled draws (each county and the state row) and ADU rows equal a full re-run of the amended bill at 1e-9.
- 12003 affected: the base run.log shows 12003 pooled, so the amendment re-runs both counties. The assembled result equals the full re-run at 1e-9.
- Baker re-run alone has no pool (run.log: "no ADU-eligible lot today; ADU alpha -inf"), so widening is needed.
- Limit: on this store no permit pencils and the ADU numbers do not move under this clause. The end-to-end test therefore proves that the counties do not couple (Alachua re-run alone gives its rows of the 2-county run, draw by draw), not a moving delta. The arithmetic of a moving delta is a unit test with crafted draws. A store where a clause moves numbers in both counties would make it stronger.
- Mutants killed: no state delta, and no widening on a pooled affected county.

Performance: the run path is unchanged. The new work per amendment is one run.log read and one Figure built from two outcome-draw tables. When widening applies, an amendment costs one full run, which is within the Q5 per-level target (<= 1.25 x the base run wall). No bench is judged here; the lead measures.

File contract for V27 WP1c (static export of clause levels, D-4.12). It is stable from dd820ce:
- `<run>/amendments/<rule_id>/<repr(float(level))>/`
  - `rules.yaml`: the edited bill (that one rule at the level, status edited, reviewer clause-lever).
  - `<amended_run_id>/`: the amendment's own run folder (manifest.json, state.json, counties.json, outcome_draws.parquet, adu.json, run.log, ...).
  - `figure.json`: schema "b2p.amended_figure/1" (b2p.clauses.AmendedFigure).
  - `amendment.json`: schema "b2p.amendment/1". Fields: base_run_id, base_run_hash, rule_id, level, rules_hash, counties (re-run), affected, run_id. It is written last.
- A level folder without amendment.json is unfinished and is skipped.

Tests: test_clause_assembly 5, test_clauses 7, test_amend 12. The targeted set (engine clauses, assembly, public, import lint, levers; api amend, jobs, evaluate, openapi) passed 116. The full suite was not run; the lead holds the lock.

### TEAM LEAD REVIEW (WP3 part 6)
| Item | Value | Source |
|---|---|---|
| Widen trigger | an affected county is labelled pooled ADU alpha in the base run.log, or run.log is missing | lead decision 2026-11-22; D-1.3 |
| Assembly tolerance | 1e-9 absolute | lead decision 2026-11-22 |
| Amended label | "edited by the clause lever, never approved by a reviewer" | D-3.1 |
| Level label | `estimate`: bill value times a registered multiplier | assumptions/clause_levers.yaml |

## Merge of main e63a0f8 (lead CONTINUE 2026-11-22)
- Merge ca02d4a: V30, V27, V30-perf r_dev speedup, V30-config keys. No conflicts.
- After the merge: ruff, format and mypy (engine api tools bench, 158 files) are clean. make types gives no diff.
- Targeted tests: 365 passed, 2 skipped. The set: engine clauses, clause assembly, public, import lint, cli imports, levers, v30 config keys, v30 perf guard, parcels chunks; api amend, jobs, evaluate, openapi, memcap; bench tests. The full suite was not run because the lead holds the lock.
- Lead items 1 to 3 are in WP3 part 6 (a0664df, dd820ce). Item 4: the Q5 targets were written in WP3 part 5, before any measure.


## Live worker memory bench (lead item 2026-11-22, while the checkers run on 8dda51c)
- New files only: bench/live_rss.py and bench/tests/test_live_rss.py (7028cbb). No file checked at 8dda51c changed.
- The bench starts the API's own live worker (LIVE_HANDLER, live cap). It reads the worker's idle memory after the ready line. Then it serves every registered lever point of a 2.x run while a thread samples supervisor.process_rss (the number the watchdog kills on) every 20 ms.
- It prints the peak against LIVE_BYTES (1280 MiB, `estimate`) and the D-2.5 sum: run share + API + measured peak against 8e9 B. Numbers are labelled not judged, with the uptime load.
- It refuses a run where the worker answered no point, so an all-refused run cannot pass as a reading.
- Run it: `uv run python -m bench.live_rss --run <2.x run> [--data] [--repeats] [--every]`.
- Tests: 5 (summary and sum, bad samples refused, the sampler sees a planted handler allocate 64 MB, a refused request is not counted). Bench tests: 193 passed.
- Not measured: a real reading needs a real 2.x Alachua run in the lead's quiet window. On the planted fixtures the child cannot see the tests' fitted-file folder, so it would answer no point.

Still not built (V25 scope):
- Live p95 at RPC scope and on a synthetic statewide store. This needs a multi-county synthetic fixture; it can be built as new files.
- amendment.json and figure.json carry no lock_sha and no `synthetic: true` stamp, which the RUNBOOK rule requires of every cache entry. The fix goes in amend.py after the checkers end.
- The real statewide grid re-bake, statewide p95 and statewide amendment runs are server work (A3, OTHER-TEAM).

## Checker B items, item 3 and item 2 (lead GO 2026-11-22; checker B PASS on 8dda51c, 10/12 mutants)
- B1, B2 (e67fac5), tests only:
  - A failing amended Figure leaves no amendment.json. This pins the write order; the mutant that swaps the two writes is killed.
  - With login on, a user who already holds a job gets 429 job_quota on POST .../amendments, and nothing is queued. One API holds a workspace, so the test builds its own logged-in app.
- B3, B4 (8b9cae6):
  - Both amendment routes now check the lever and level with one helper, `_lever_of`. The Figure route does this before any amendment folder is read: 400 no_clause_lever or not_a_level, never 404.
  - `level_of` (level + 0.0) makes -0.0 and 0.0 name one folder and one record. An int rule of value 1 has level 0.0, from round(0.5).
- B5 (slug pattern on Rule.id) is an engine file. It is held for checker A.
- Item 3 (e048025): amendment.json records lock_sha (the base run's data.lock) and synthetic (true on the sample store).
  - An amendment whose run read another data.lock is refused 409 amendment_lock_differs and is not saved.
  - A saved record from before this change no longer validates, so its level is made again.
  - Tests: lock and stamp on the saved record, the lock refusal, and the synthetic stamp (it fails if missing).
  - figure.json does not carry the stamp yet. Its model, b2p.clauses.AmendedFigure, is an engine file under checker A, so the stamp goes in after checker A. Until then amendment.json, which is written last, carries it for the whole folder.
- Item 2 (a5ddc94): bench/live_scope.py with test_live_scope.py.
  - Scopes: county (Alachua), rpc (Alachua's RPC in the state pack: 13 counties) and state (67). The synthetic store is the engine tests' sample, copied into replica counties by bench.scale_store (V02b), with planted fitted files.
  - It makes one 2.x fees-benchmark run over the scope, then times its points with live_p95.measure.
  - Output is stamped synthetic: true and not judged. The engine paths it patches are restored after the run.
  - Builder readings (planted, load 11 to 13, not judged): live evaluate p50 / p95, 21 points each. They size the code path only.
    - county: 73 / 94 ms.
    - rpc: 165 / 241 ms.
    - state: 639 / 1615 ms.
  - Planted run walls: 0.27 s, 1.34 s, 5.96 s.
  - Read against TL6: the RPC p95 is over 150 ms on planted counties, so RPC would be a job unless the quiet-window measure says otherwise. Statewide is a job in all cases (D-4.6).
- Tests: test_amend 19 (corrected from 21); bench tests 195 passed; api amend, openapi and jobs 60 passed. ruff, format, mypy (api, bench) and call_lint are clean; make types was regenerated.

## Checker A fix list (lead 2026-11-22; checker A PASS on 8dda51c)
- Levers (7c641cb):
  - A1: a saved point now carries levers_sha (point schema b2p.lever_point/2). `saved_point` returns its bytes only when run_hash, lock_sha, levers_sha and the synthetic stamp all match. bake keeps only such points and makes the others again. The API serves a point only through `saved_point`, in three places: the evaluate route, the point job and the points GET. A stale point is never served.
  - A3, M15: a refused lever is recorded in levers/points/refused.json with the same key. A re-bake does not retry it and loads no atoms when nothing is missing. Tests count the load_atoms_run calls: 1, then 0.
  - M16: an r_dev level q puts every draw at lo + q (hi - lo) of each class range. Pinned at q = 0, 0.25 and 1.
  - Tests: an edited levers.yaml remakes every point and matches evaluate_point; a planted stale point gives 404, and the slider then makes it again. Mutant: serving the file without the key check is killed.
- Clauses (32705ca):
  - A2: the 1.0 level is the bill's exact value, so a value with more than 12 decimals stays a lever.
  - M13: int levels round half to even (Python round). Pinned for values 1, 3 and 5.
  - A5: a re-run county row that is missing is refused, never dropped.
  - A6: an amendment that changes which counties are estimated is refused, in both directions.
  - M9: the refusal when today changed is now tested.
- A4, M3, figure stamp (09ffadd):
  - A4: a 2.x manifest records adu_pooled ({fips: "region" or "state"}, {} when none). It is left out of 1.x manifests, so their bytes do not change; run_hash does not change either. `pooled_adu_counties` reads the field first. Only a run written before it falls back to run.log. An unreadable manifest or log gives None, which widens and never raises. The planted zero-history test now asserts manifest adu_pooled == {"12003": "state"}.
  - M3 (the checker's setup): sb1730 with d007 and d008 as parameter rules at a planted 140 du per acre, planted alpha +2.0, 64 draws, seed 7, counties 12001 and 12003.
    - Case 1: scoped to 12001 at level 70. Only Alachua is re-run.
    - Case 2: state scope at level 105.
    - In both cases, assembled == the full re-run at 1e-9 for every county row and the state row, and the state delta is not zero. In the probe, the Alachua 64-draw diff sum moved from 1644 to 914 at level 70.
    - Mutant: dropping the state delta is killed.
  - figure.json now carries lock_sha and synthetic, taken from the amendment record. The API test checks both.
- B5 (39ff3bf): a rule id is a slug (lower-case letters, digits, '.', '_' and '-'; at most 64 characters; never '..'). It is refused at load. All 177 rule ids in the repo's rules and fixtures pass. Rule and compiler tests: 893 passed.
- Broad engine set after A4 (manifests, publish, runs, every v21, v23 and v30 test, levers, clauses): 549 passed, 2 skipped.

## Do shipped bill clauses move the real Alachua store? (lead item 2026-11-22)
- Setup:
  - Store: the real Alachua scratch store (worktrees/V25-scratch/data, CO_NO 11).
  - Fitted file: the real one (validation/fitted 12001-f3349e13...). It holds 1,024 draws at seed 42, so a 64-draw run is refused ("alpha_draws fitted at seed 42"), and every run used 1,024 draws, seed 42.
  - Assumptions: fl-2026q3-v2.yaml. Metric: permits_authorized.
  - Runs: one base run per bill, then one amended run per clause lever at its lowest non-default level. A clause "moves" when the state per-draw permit difference changes by more than 1e-9.
  - Load was 24 to 31, so the walls (6 to 14 s a run) are not judged.
- Result: 3 of 18 clause levers move Alachua permits.

| Bill | Base diff mean | Clause | Level (default) | Mean change | Max abs change |
|---|---|---|---|---|---|
| missing-middle-benchmark | 875.5 | mm-max-units | 3 (6) | -234.0 | 2294.6 |
| transit-benchmark | 774.1 | transit-distance | 400 m (800) | -105.7 | 928.3 |
| transit-benchmark | 774.1 | transit-max-units | 3 (6) | -774.1 (the whole bill effect) | 2657.0 |

- No move (change 0, or under 2e-12):
  - livelocal-sb1730-2025 (base diff mean 286.2): all 10 levers (d003, d004 affordability_share; d005, d006 affordability_term_years; d009, d010 height_max_stories; d015, d016 floor_area_ratio; d019, d020 parking_reduction_share).
  - fees-benchmark (base about 0): fee-per-unit, fee-multiplier.
  - adu-benchmark (base about 0): adu-min-size. Only permits were compared here. The ADU class is published apart (adu.json) and was not checked.
  - missing-middle mm-max-stories.
  - transit transit-max-stories.
- Read: on real Alachua the clause lever moves permits for missing-middle and transit unit caps and the transit distance. For sb1730, the bill moves Alachua by 286 permits, yet none of its numeric clauses moves at half its value. Those clauses do not bind on Alachua's options here, or the engine does not consume those fields on this path. Finding out which is a follow-up, not done.

## sb1730 clause trace on real Alachua (lead item 2026-11-22)
- Setup:
  - Store: the real Alachua scratch store. Fitted file: real 12001 (1,024 draws, seed 42). Assumptions: fl-2026q3-v2.yaml.
  - Parcels changed: per parcel and option, the base run's deterministic options.parquet is compared with the run at the lever level (allowed_under_bill, status_bill, units_bill, residual, parking_spaces, feasible_under_bill, cost_parking, value).
  - In the base run, 108,938 parcels are in scope. 107 parcels are newly allowed under the bill and 2 newly feasible (deterministic). The state permit diff mean is +286.2.
- The two rules of each pair (municipal and county) carry the same field and value, so each pair is one row.

| Field (rules) | Engine use, 2.x path | Level tried (default) | Parcels changed | Permit diff mean change | Why |
|---|---|---|---|---|---|
| affordability_share (d003, d004) | CONSUMED: pipeline.py:808 set_aside_of, proforma.py:577, setaside.py:150 blended_rent | 0.2 (0.4) | 0 | 0 | Non-binding. Cap rent (HUD FY26 120% AMI, rent_120: $2,082 0 br to $3,093 3 br) divided by (1 + new-build premium) is above Alachua's market rent (ACS B25031: $1,161 to $1,603) for every bedroom count. So min(market, cap) = market and no share changes rent. |
| affordability_term_years (d005, d006) | NOT CONSUMED: only the registry (fields.py:144) | 15 (30) | 0 | 0 | The set-aside is valued as a perpetual rent mix in a cap-rate residual; no number reads the term. D-1.21 states "40% ... for 30 years", but no design item says how the term enters value. Design scope is for the lead. |
| height_max_stories (d009, d010), op at_least | CONSUMED: scenario.py:61-86 (resolve, compat story fields) | 2 (3): 0 parcels, 0 change. 4 (3): 284 parcels, 1 newly feasible, 18 parking changes | see level | 0 at 2; +19.0 at 4 (max 75.8) | A floor "at least 3 stories" binds only where the local height is lower. Every in-scope parcel already allows 3 or more, so a floor of 2 or 3 is the same; 4 binds. |
| floor_area_ratio (d015, d016), op scale_of_reference | NOT CONSUMED: rules.unconsumed_fields lists it (recorded, not simulated) | 0.75 (1.5) | 0 | 0 | D-1.26 models the 150% FAR floor through the reference op, but the reference table livelocal-max-far is NOT FOUND (the rule's own note). No zoning layer has a FAR column, and the envelope has no FAR term. A data gap, not a silent bug. |
| parking_reduction_share (d019, d020) | CONSUMED: scenario.py:1948 (folded into parking_min_per_unit) | 0.075 (0.15) | 385 (residual and parking only; option set 0; feasible 0) | 0 | It binds but changes no decision. The moved options are far below their threshold (small_apartments median residual -$469k to -$488k against a +$337k threshold), and none crosses it. |

- ADU class (adu.json, adu-benchmark adu-min-size). envelope.py:363 needs max(rule minimum, ADU size). The ADU size is unit_sqft_adu = 600 sq ft (assumptions/fl-2026q3-v2.yaml).
  - Bill ADU median: 156.12 at the default 600; 156.12 at 300 (non-binding, below the ADU size); 155.22 at 900 (binds). Today's line is 153.45 in every case.
- Fix (5ad79dc): a rule on a field the 2.x path never reads is no clause lever, so a slider never moves nothing. Such a field is a registry-unknown one (rules.unconsumed_fields) or one listed in clauses.NOT_READ, which today holds only affordability_term_years, with its reason.
  - n_levers is now: livelocal.yaml 10 (28 non-default levels, was 29 and 100), sb1730 6 (20), sb328 6 (20), sb102 4 (12), baseline 0 (was 2).
  - The earlier "0 of 10 sb1730 levers move" used the lowest level only. The height lever does move at its top level.

### TEAM LEAD REVIEW (sb1730 trace)
| Item | Value | Source |
|---|---|---|
| 120% AMI cap rent, Alachua | $2,082 to $3,093 by bedrooms | HUD FY26 MTSP (setaside rent_120), D-1.21 |
| Alachua market rent | $1,161 to $1,603 by bedrooms | ACS B25031 (rents-acs layer) |
| ADU size | 600 sq ft | unit_sqft_adu, `estimate` (assumptions/fl-2026q3-v2.yaml) |
| Local max FAR table | NOT FOUND | rules/livelocal-sb1730-2025.yaml d015 note |

## Lead decisions on the sb1730 trace, and the FAR research (2026-11-22)
- Decision 1 (0828eec): the affordability term stays not modelled.
  - It is now recorded but not simulated (A2-2), because fields.NOT_READ also feeds pipeline._rules_simulated.
  - Every Figure of a bill with a term rule carries "The 30-year affordability term is not valued; the set-aside is treated as permanent." (figure.term_line, from the rule's value).
- Decision 3 (0828eec): the pipeline records per county the set-aside parcels and those whose cap rent (bedrooms_multi, over 1 + new-build premium) is below market rent: run.json set_aside_rent, summed over the chunks into the manifest field set_aside_rent.
  - Each county Figure says "The 120% AMI cap rent is at or above this county's market rent, so the set-aside does not lower rent here." (or the measured below-market count), and the state Figure says in how many counties that holds.
  - Measured, never asserted. The tests are engine/tests/test_setaside_lines.py (3).
  - Regression set (figure, set-aside, manifests, publish, runs, pipeline, v21, v23, v30, levers, clauses, rules, dated rules): 832 passed, 2 skipped.
- Re-check fixes (a973075):
  - -0.0 is the 0.0 lever level on POST /evaluate and GET /points, and in point files and bodies (D-4.5 bytes).
  - A second POST /amendments of a level whose job is queued or running answers that job.
  - New tests: a stale point on another data.lock; widening when there is no run.log and no adu_pooled field.
- Re-check item 3 (loaders), with file:line. The four files that fail load_rules each have their own reader:
  - livelocal-max-density.yaml: reftables.load_reftable (reftables.py:110)
  - livelocal-rent-cap.yaml: setaside.load_rent_caps (setaside.py:110)
  - livelocal-session-laws.yaml: dated_rules.segments (dated_rules.py:53)
  - layers/zoning-rules/rules.yaml: parcels.compat_rules (parcels.py:1033) and baseline_build.py (RULES, line 49)
  - The load_rules call sites read scenario files (pipeline.py:452) and the dated bill files (dated_rules.py:166). Every one of those loads, so this is not a bug.

### FAR research (decision 2; table before any wiring)
- Statute: s.166.04151(7)(c) and s.125.01055(7)(c), F.S. 2026 (flsenate.gov, opened 2026-11-22).
  - The floor is 150% of the highest currently allowed FAR on any land in the jurisdiction where development is allowed, not only residential land.
  - Bonus, variance and special-exception FAR is excluded.
  - "floor area ratio" includes floor lot ratio and lot coverage.
  - The fetch tool paraphrased the long sentence, so re-read paragraph (7)(c) verbatim before citing.
- Access: Municode (library.municode.com) answered 403 (bot challenge), so the CURRENT text of every Municode-hosted code is NOT FOUND. The values below come from official PDFs on the jurisdictions' own sites, and from the repo's V11a hand table.
- LL-eligible zoning polygons (zoning-verified, classes commercial, industrial and mixed) by jurisdiction: Gainesville 891, Alachua County 425, City of Alachua 134, High Springs 123, Newberry 103, Hawthorne 59, Waldo 49, Archer 40, LaCrosse 15, Micanopy 11.

| Jurisdiction | Highest base FAR, any district | Districts / note | Source (section; URL; accessed) |
|---|---|---|---|
| Gainesville | no FAR limit in zoning (2017 adopted text) | MU-1, MU-2, OR, OF, CP, BUS, BA, BT, W, BI, I-1, I-2: no FAR row (density 20 to 30 du/ac, height 3 to 5 stories). Transects U3 to U9 and DT: no FAR row (DT 150 du/ac by right). Article IV mentions FAR only in the historic-district modification clause. Current Municode text NOT FOUND. | Sec. 30-4.20 Table V-8; Sec. 30-4.13 Table V-2; gainesvillefl.gov/files/assets/public/sustainable-development/documents/article-iv_20170720.pdf; 2026-11-22 |
| Gainesville (comp plan FLU, not zoning) | 4.0 (Business Industrial FLU); Office and Commercial FLU use height "instead of a maximum floor area ratio" | | FLU Element Policy 4.1.1; gainesvillefl.gov/.../future-land-use-element_240919.pdf; 2026-11-22 |
| Alachua County (unincorporated) | no FAR limit in the commercial table (2016 text). Industrial and mixed-use tables NOT FOUND. | AP, BP, BR, BH, BA, MB: height 35 to 65 ft, coverage 40% (AP, BP). FAR is defined in the ULDC but not used in that table. A 2024 draft Live Local section 402.195 reportedly says "no maximum floor area ratio"; it was not opened (403), so it is NOT FOUND. | Sec. 403.12 Table 403.12.1; growth-management.alachuacounty.us/formsdocs/Replacement_Pages_03_13_18.pdf; 2026-11-22 |
| Alachua County (comp plan FLU, not zoning) | 1.0 (Springhills Activity Center; sub-areas 0.25 to 0.50) | | FLU Policy 2.2.1; growth-management.alachuacounty.us/compplan/futurelanduse; 2026-11-22 |
| City of Alachua | 1.0 (1 acre or less); 0.75 and 0.5 on larger parcels | CBD, CC, CI, ILW, OR | V11a hand table: Sec. 5.1.3 Table 5.1-3 note [2], accessed 2026-11-05 (not re-opened this round) |
| High Springs | 0.75 | C-1, C-2, C-3 | V11a hand table: Sec. 7.02.01 Table 7.02.01, 2026-11-05 |
| Newberry | 1.0 (residential and agricultural notes); commercial and industrial NOT FOUND (the city PDF answered 404) | | V11a hand table: Sec. 4.x notes, 2026-11-05 |
| Archer | 0.75 | C-1, C-2 | V11a hand table: Sec. 19.01, 2026-11-05 |
| Micanopy | 0.75 | C-1, C-2 | V11a hand table: Sec. 2.02.04 E, 2026-11-05 |
| Hawthorne, Waldo, LaCrosse | NOT FOUND | Waldo's Article 2 is a scan with no text layer; no official code located for Hawthorne or LaCrosse | waldo-fl.com/land-development-codes/; 2026-11-22 |

- Read:
  - Gainesville and unincorporated Alachua County cap intensity by density and height, not FAR, in the official zoning text that could be opened (2017 and 2016 versions). Together they hold 1,316 of the 1,850 LL-eligible zoning polygons. So the statutory FAR floor has no local FAR to scale there, and the density and height floors (D-1.26, which are modelled) carry the bill.
  - The small cities cite FAR 0.75 to 1.0 for some districts, but those values come from the hand table and were not re-opened.
  - The engine envelope has no FAR term at all, today or bill side, so wiring FAR would also cap today's units in those cities.
  - That is a model change with a det bench, and it waits for the lead's word.

## FAR decision (a), statute (7)(c) verbatim, and quiet-window bench prep (lead 2026-11-22)
- FAR (2c26d7b): not wired.
  - A Figure of a bill with a recorded (not simulated) floor_area_ratio rule carries the FAR line.
  - A county Figure of 12001, and a state Figure over 12001 alone, get the researched words (figure.FAR_LINES; reworded after the lead re-check to say only what the sources show): "The Live Local floor-area-ratio floor is not modelled. In the zoning text that could be opened (Gainesville 2017, the unincorporated Alachua County commercial table 2016) no district sets a floor-area ratio; intensity there is by density and height, both modelled. The current Gainesville text and the County's industrial and mixed-use tables are NOT FOUND, and the floor-area ratios a few smaller cities set are not in the model."
  - Every other Figure gets the plain line: "The Live Local floor-area-ratio floor is not modelled. Local floor-area ratios are not in the model, so the bill's effect may be understated where one binds."
  - Tested in engine/tests/test_setaside_lines.py. The NOT FOUND rows of the research table stay as they are.
- Statute (7)(c), verbatim from the official 2026 Florida Statutes text kept in the repo (engine/tests/fixtures/compiler/statutes/166.04151-2026.txt line 14 and 125.01055-2026.txt line 14, captured from https://www.flsenate.gov/Laws/Statutes/2026/166.04151 and /125.01055, committed 2026-10-03; the live pages were re-opened 2026-11-22 and match the opening words and the definition sentence):
  - s.166.04151(7)(c): "A municipality may not restrict the floor area ratio of a proposed development authorized under this subsection below 150 percent of the highest currently allowed, or allowed on July 1, 2023, floor area ratio on any land in the municipality where development is allowed under the municipality's land development regulations. For purposes of this paragraph, the term "highest currently allowed floor area ratio" does not include the floor area ratio of any building that met the requirements of this subsection or the floor area ratio of any building that has received any bonus, variance, or other special exception for floor area ratio provided in the municipality's land development regulations as an incentive for development. For purposes of this subsection, the term "floor area ratio" includes floor lot ratio and lot coverage."
  - s.125.01055(7)(c) is parallel, reading "A county", "on any unincorporated land in the county" and "the county's land development regulations".

### Quiet-window bench prep (for the lead; none judged here)
- Store: worktrees/V25-scratch/data (real Alachua). Fitted file: validation/fitted 12001-f3349e13... (real; 1,024 draws, seed 42). Run these only in a quiet window (load at or below 4; bench run refuses above that).
- Context: Alachua has about 109,000 parcels, under both the old chunk (434,521 parcels; 434,176 in whole blocks) and the new one (352,426; 352,256 in whole blocks). So the chunk A/B on Alachua is expected neutral; the change bites only on counties above 352,256 parcels (statewide server).

| Target | What it checks | Command |
|---|---|---|
| Chunk change a10c35f (352,426 parcels per chunk) | alachua_simulate_1024, alachua_reproduce and alachua_simulate_v2 at the tip against a10c35f^ (old chunk), each in its own detached copy | in worktrees/V25-ab-new at the tip and worktrees/V25-ab-old at a10c35f^: `B2P_DATA_DIR=<data> uv run python -m bench run --cases alachua_simulate_1024,alachua_reproduce,alachua_simulate_v2 --session V25 --results-dir <dir>`, then `uv run python -m bench compare <old results json> <new results json>` |
| Live worker memory (D-2.5, FI-34) | peak decoded RSS while serving every point of a 2.x run, against LIVE_BYTES 1,280 MiB, and the 8e9 B sum | `B2P_DATA_DIR=<data> uv run python -m bench.live_rss --run <2.x run folder> --data <data>` |
| Live p95 (D-4.6, 150 ms) and pre-bake wall (180 s, `estimate`) | live evaluate p50/p95 per point, saved-point read p95 and bake wall, on a real 2.x Alachua run | `B2P_DATA_DIR=<data> uv run python -m bench.live_p95 --run <2.x run folder> --data <data> --bake` |
| Live p95 by scope (TL6) | county / RPC / state on the synthetic replica, stamped synthetic | `uv run python -m bench.live_scope --scope county --work <scratch>` (repeat with rpc and state) |
| Amendment wall (Q5, `estimate`) | one level <= 1.25 x the warm base wall; full pre-bake <= 4 x n_levers x the base wall | `B2P_DATA_DIR=<data> uv run python -m bench.amend_wall --bill livelocal --work <scratch> --data <data>` (full pre-bake of livelocal: 10 levers, 28 levels); `--one` times only the first lever |

- The 2.x run folder the live benches read: `B2P_DATA_DIR=<data> uv run b2p run simulate --counties 11 --scenarios livelocal --draws 1024 --seed 42 --assumptions assumptions/fl-2026q3-v2.yaml --fitted 12001=<sha> --out <scratch>/runs`.
- Builder smoke of amend_wall (load 74.5, not judged; transit-benchmark --one, cold base): base 11.4 s, level median 0.79 x, max 0.93 x. Since then the base is timed warm (f687eb1), so the ratios will rise. amend_wall's tests were written in the same step as the code, not run failing first (noted honestly).
## NEXT
- Lead: run the checker. Then, in a quiet window, judge the WP2 chunk A/B (alachua_simulate_1024, reproduce, live_p95) and the Q5 walls.
- V27 WP1c: export the clause levels from the amendments file contract in WP3 part 6.
- A test store where a clause moves numbers in both counties would make the assembly proof stronger.

## Re-check of 915b61d (2026-11-22): cap rent NOT FOUND

Bug: `_set_aside_rent` counted a NaN cap rent or NaN market rent as "not below". A county with no cap-rent row (66 of 67, rules/livelocal-rent-cap.yaml:32) would get the false line "cap rent is at or above market rent".

Fix:
- `SetAsideRent` gains `measured`: parcels with a set-aside share and a finite cap rent and market rent. A validator checks cap_below_market <= measured <= parcels. Schema, openapi.json and types.ts regenerated.
- County line: measured 0 says "cap rent or market rent is NOT FOUND for this county ... not measured". Measured < parcels says "of M measured" and names the NOT FOUND rest.
- State line counts only measured counties and names the unmeasured ones NOT FOUND.
- Words say "parcels with a set-aside share" (what the count is), not "set-aside parcels".
- Unit test of `_set_aside_rent` on hand-built arrays pins: premium > 0 flips a case, equal rents are not below (<, not <=), NaN cap, NaN market, NaN or 0 share, rooms 2 (0-bedroom cap and market set to flip).
- Lows: `_checked` has its own -0.0 test; `edited_rules` and `amended_figure` fold -0.0 themselves, each tested.
- The synthetic 12003 has no parcel with a set-aside share, so the NaN cap case is pinned on hand-built parcels, not on the run.

Perf: one more boolean mask over the parcels in `_set_aside_rent`, inside the deterministic run (bench case alachua_simulate_1024 covers it; builder did not judge it).

Old records (lead, after cdb2cbd): no committed run JSON, fixture (app/src/fixtures) or app dist file carries set_aside_rent (grep for cap_below_market: none; the field exists only on v3/V25 since 0828eec), and V25-scratch has none either. A run made locally between 0828eec and cdb2cbd would have failed the strict load, so `measured` is now optional: None loads, the county and state Figures say "This run was recorded before the cap rent and market rent were checked per parcel, so whether the 120% AMI cap rent lowers rent ... is not measured", never at or above market. A chunk without measured makes the county None. Test: test_a_run_recorded_before_the_measured_count_loads_and_says_not_measured.

Lead re-check LOWs (after 2308974): the 12001 FAR line now says only what the sources show and names the NOT FOUND parts (test pins the words); amend_wall --one sets the pre-bake target from the levers run (levers_run, output prebake.n_levers and levers_of_bill), tested.

## Quiet-window A/B, main merges, no-feedback line (2026-11-22)

Quiet A/B (lead GO 21:50 to 21:59 EST): new = V25 tip e290e6b, old = a10c35f^ = 24506e6, real Alachua store (V25-scratch/data), fitted 12001 f3349e13, 1,024 draws, seed 42, 5 warm runs. The cap was raised to --max-load 6 for both sides (lead decision). Reason: Dropbox fileproviderd churn from the bench's own writes kept the 1-min load at 4.4 to 6.0 (default cap 4). Results and run outputs went under /private/tmp/b2p-v25-ab; the JSONs are copied to V25-scratch/ab/quiet-2026-11-22/. Rule: PASS = ratio within the gate and both spreads under 10%; NJ = a spread of 10% or more.

| case / stage | old s | new s | new/old | verdict |
|---|---|---|---|---|
| reproduce process wall | 7.865 | 6.485 | 0.825 | PASS |
| simulate_1024 total | 5.623 | 4.595 | 0.817 | NJ (spread 13.5% new) |
| simulate_1024 aggregation and tornado | 1.495 | 0.899 | 0.601 | PASS |
| simulate_v2 total | 12.252 | 12.333 | 1.007 | PASS |
| simulate_v2 process wall | 14.098 | 14.074 | 0.998 | PASS |
| simulate_v2 hazard draws and simulation | 3.968 | 3.985 | 1.004 | PASS |

No judged regression. Both sides were also far from bench/baseline.json (simulate_1024 total 1.598 s there), which predates the 2026-11-21 store: a re-baseline follows as its own commit.

Live benches (new tip, not judged by design):
- live_rss: idle 125 MB, peak 372 MB (cap 1,280 MB); D-25 sum 7.05 GB (cap 8.0 GB).
- live_p95 saved-point read: p95 0.17 ms.
- live_p95 pre-bake: 16.0 s, 21 points.
- live_scope (synthetic): county p95 81 ms, RPC p95 127 ms, state p95 332 ms (over 150 ms, as D-4.6 says: statewide sliders are jobs).
- amend_wall: one level at most 1.06 x base (cap 1.25); pre-bake 79.6 s against a 117.3 s target.
- Live evaluate on real Alachua: p95 1,165 ms, over the 150 ms target. A slider at a registered level reads its saved point; an off-grid point shows a wait state (the evaluate job). The proof that the app never live-evaluates at default slider points follows as its own commit.

Main merges: 83579d7 (main 2595fe2, 8 conflicts), f59fce7 (259bdcd), 08ea0ba (dd68bae), 304ae92b (d8a750c8).
- Manifest fields: both sides kept (adu_pooled, set_aside_rent, ledgers, layer_variant, method_variant).
- Job kinds: sensitivity and variant from main, plus levers and clauses.
- refuse_statewide is the first line of _queue_run, so it covers the run route and the statewide amendment route; EXPOSED_403 keeps the statewide amendment path.
- remade() rebuilds a lever point with the run's own methods map and variant stamps.
- Generated files regenerated.
- f59fce7 also re-wraps main's test_statewide_exposed docstring (E501).

Merge follow-ups:
- 0198246a: a rule id may hold upper case (the workbench fixtures name rules S-1 to S-5 and failed the merged OpenAPI); two ids that differ only by case are refused, since a case-insensitive disk would give them one amendments folder.
- c9ae63de: bench/live_scope reads YAML through read_yaml.

Lead decision (D-3.2, G142), 17ea0daf and 758c599c:
- Every lever point Figure's cannot_say carries the vocab term terms.no_feedback, "holds rents, land prices and the permit trend fixed: no price or demand feedback". It goes into points from evaluate, saved points, grids and the static export.
- Tests first: an evaluated point and a baked saved point each carry it once.
- The workbench W6 line reads it from vocab.ts.
- The validator bundle is re-recorded 14490 -> 14574 B gz (the vocab chunk is lazy, so it is not on the first route).

Full suite (make test lint, lock 23:24 to 23:50 EST) on 304ae92b: 8720 passed, 21 skipped, 2 failed.
- test_yaml_guarded_sites (bench/live_scope yaml.safe_load): fixed in c9ae63de, and the test passes.
- api test_a_dead_standby_is_replaced_by_a_fresh_child: _gone(pgid) timed out at 10 s under suite load. It passed 3 of 3 alone, with the other 14 standby tests. Read as a load flake, not a code failure.
- make lint after the fix: rc 0.

## Lever walk through the API on the sample store (lead task 2026-11-23, branch v3/V25-walk from main 9da51e38)

Test first: `api/tests/test_v25_lever_walk.py` (3 tests). It makes one real 2.x run through `POST /runs` on the synthetic sample store (1024 draws, seed 42, the registered fitted file), waits for its levers job, then calls the API with the real evaluate handler (no planted worker). Every point is checked for: schema `b2p.lever_point/3`, run_hash = the run's manifest run_hash = run id, lock_sha = the manifest's, levers_sha = the levers file sha, `synthetic: true`, lever and level, a non-empty Figure list, and the no-feedback cannot_say line exactly once per Figure. The default level of each lever is the run itself (its Figures plus the line).

| Step | Result before the fixes | Result now |
|---|---|---|
| Levers bake job of an API 2.x run | FAILED `levers_failed`: "input paths lie outside the repo root and the data root" (the project's rules and the assumption set) | done; 21 points saved, r_dev refused |
| cost_scale, fee_multiplier, rent_scale, beta_quantile at every registered level (20 points) | not reached | 200, saved point, all checks pass; GET .../points/... gives the same bytes |
| r_dev at every level | not reached | default 0.5: 200 (the run itself); other 4 levels: 409 `evaluate_refused` (the sample run has no developer parking terms) |
| Off-grid 1.15 / 0.75 / 1.025 (cost, fee, rent), live forced to fall back | 400 `not_a_level` (the report said an off-grid point becomes a job: it did not) | 202 job, done; next ask 200 from the saved point; bytes equal the engine point (D-4.5); each Figure median lies between its two neighbour levels' medians |
| Off-grid r_dev 0.6 | 400 | 409 `evaluate_refused` (refused lever) |
| Off-grid beta_quantile 0.1 | 400 | 400 `not_a_level`, on purpose (below) |
| Cancel of a running point job | the cancel waited 30 s and the job ran on to done (its worker was not the job's child) | 200 `cancelled` within 10 s, the worker process is gone, no point is saved |
| Stale point (run_hash changed on disk) | not reached | GET 404; POST makes it again; the new bytes equal the good point |
| Bad asks: unknown lever, 5.0 and 0.79 cost, -0.1 r_dev, NaN, unknown run | not reached | 400 `unknown_lever`, 400 `not_a_level` x4, 422, 404 |

Fixes (each with its failing test first):
1. Input roots. `runs.load_atoms_run`, `levers.evaluate_point` and `levers.bake` take `roots` (extra input folders the caller vouches for, as `run_variant` already does since V25b). The API passes the project folder and the assumption set folder (`evaluate._roots`, the same two folders the variant job passes) to the live handler and the bake. Before, every point and bake of an API run whose workspace or assumption set lies outside the repo was refused. A real deployment sets `B2P_WORKSPACE` to any folder, so this was a real bug, not only a test artefact.
2. Off-grid levels. New `levers.level_ok` (exported through `b2p.public` with `GRID_ONLY`): cost_scale, fee_multiplier, rent_scale and r_dev take any finite level inside their registered range (D-3.2 number field; D-4.12 "other values need the workbench"). beta_quantile is a position on the discrete fitted beta sweep, where each beta has its own fitted alpha, so only its registered levels are points. Out of range stays 400 with the registered levels listed. The pre-bake and grids still hold the registered levels only.
3. Beta sweep guard. `runs._point_draws` refused nothing when a beta quantile fell between sweep positions: it rounded to the nearest beta. It now raises ValueError, so a changed sweep_points can never label a snapped beta with another level.
4. Point job cancel. `LiveWorker.child()` starts the worker and returns its child; `_point_job` attaches it to the job (`JobContext.attach`), so a cancel kills its process group, and the job ends cancelled with nothing saved.
- Tests changed with the rule: `api/tests/test_evaluate.py` (1.17 was "off grid", now 1.3 out of range; beta 0.1 added) and `engine/tests/test_levers.py` (renamed: out of range or off the beta sweep is refused; `level_ok` cases).
- `make types` regenerated `openapi.json` and `types.ts` (the EvaluateRequest description).

Checks: walk 3 passed; test_evaluate, test_levers, test_live and the walk: 60 passed (load 13 to 20); test_v23_reproduce_atoms, test_v25b_methods, api test_runs, test_v28b_run_fitted, test_amend: 161 passed, 1 skipped; mypy clean on the 4 changed modules; `make lint` fails only on 2 lines already on main (`api/b2p_api/parcels.py:89` private imports, `api/b2p_api/supervisor.py:235`), none in this change.

Numbers here are synthetic (sample store, illustrative assumption set), never real.

NOT DONE:
- `bench/baseline.json` re-baseline: skipped on the lead's word (team lead: no speed work); the file is as on main.
- The levers job itself cannot be cancelled (kind "levers" is not in CANCELLABLE). Not asked; same attach fix would work.
- lock_sha on the sample store is null (the synthetic store has no data.lock); the walk checks point = manifest, so a real lock_sha is checked only on real Alachua (V25 proof run 77aa893d).
- No app slider calls the evaluate route yet (app has no caller); the off-grid number field is API-only until an app session wires it.
- Full suite not run (lock); the broader subset above only.

graphify: 1 query (evaluate API routes), returned oracle and app nodes only, so exact grep was used instead.
## Completeness worklist rows 8, 9, 10, 18, 20, 33 (lead 2026-11-23, branch v3/V25-rows from main cc81af38)

One commit per row, each test first. No headline moves: rows 8, 9 and 10 add cannot_say text only, row 33 adds a run.log line and row 18 changes where the parcel table comes from.

| Row | Item | Commit | What now holds | Test |
|---|---|---|---|---|
| 33 | D-2.6 atoms per county | 0bcbea66 | A 2.x run's run.log lists `atoms by county: <fips>=<n>` next to the stage timers. The published run folder has no run.json; its stage timers live in run.log, and the deterministic chunk's run.json is the parcel stage. | `engine/tests/test_v21_run_v2.py::test_the_run_log_lists_the_atom_count_of_every_county` (each count = rows of atoms/<fips>.parquet) |
| 9 | D-3.10 engine part | d7a33f57 | Every Figure of a bill with a set-aside term carries "the Live Local property-tax exemption (s.196.1978(3)) is not modelled, so the bill's effect is understated" and "up to 120% of area median income; this is not low-income housing". s.196.1978(3) opened 2026-11-23 (2026 Florida Statutes, leg.state.fl.us): the exemption for set-aside units of households up to 120 percent of median income. | `engine/tests/test_setaside_lines.py::test_both_who_benefits_lines_are_on_every_live_local_figure` |
| 8 | A1-6 engine part | d3294e7e | A county or city bill records its scope in rules_simulated (left out for a statewide bill, so its bytes are unchanged). Every Figure of it carries "This bill applies only to county 12001 (the whole county). Parcels outside it are unchanged by construction." and the A1-6 neighbours line. The jurisdiction is named by code (county FIPS, place GEOID) because the engine holds no name table; the app maps codes to names. | `engine/tests/test_scope_lines.py` (3 tests: county run, place wording, statewide run carries neither) |
| 10 | D-1.40 counts | 0bc7aaf8 | The deterministic run counts per county the eligible lots (base_use_codes_adu, DOR 001) and, for today's ADU status "not allowed" and "unknown" (assumptions/baseline-zoning.yaml), their lots and jurisdictions. The run sums them into manifest `adu_baseline`, and every adu-benchmark Figure prints the D-1.40 statement with n, x, m, y. Rule (the status is per jurisdiction and zoning class): a jurisdiction counts when any of its eligible lots has that status. NOT FOUND without eligible lots or on a run before the count. | `engine/tests/test_adu_statement.py` (3 tests; eligible lots checked against an independent use-code count) |
| 18 | A1-4 REST consumer part | e3f8ceb6 | Without B2P_FGIO_GDB the parcels-fgio fetch reads the parcels-fgio-rest layer (fetching it first for a county it lacks) and merges its rows into one row per parcel id with the same `_parcels` merge, so no step is manual. `make fetch` passes data/Parcels.gdb only when it exists. | `engine/tests/test_layer_parcels_from_rest.py` (3 tests: planted REST server, areas against shapely sums, no second fetch, a named missing GDB still asks); `test_layer_parcels.py` no-GDB test now pins the REST path on a refused loopback port |
| 20 | D-1.4 label + three results | none | NOT DONE: it conflicts with the lead decision of 2026-11-19 (case c, headline beta point 0, sweep, no study prior), so it waits for the lead's mapping (question sent 2026-11-23). | none |

Real Alachua checks (read-only on bill2parcel/data, outputs under /private/tmp):
- Row 10: 65,541 eligible lots. ADUs not allowed in 2 jurisdictions (Alachua County unincorporated, City of Alachua) covering 887 lots, 1.4%. Unknown in 9 jurisdictions covering 15,991 lots, 24.4%. Hand check: 887 / 65,541 = 1.35%, 15,991 / 65,541 = 24.40%. The count takes 0.005 s on 108,938 parcels (5-run median), after a first version took 0.144 s and was rewritten before commit.
- Row 18: REST build (snapshot 2026-11-16, 118,526 polygon rows) against the GDB build: the same 108,929 parcel ids; lot area relative difference median 1.8e-11, p99 2.7e-10; the same lon and lat on every shared id; the same polygon row counts. 9 ids are only in the GDB build (another vintage). The REST build took 8.7 s.

Checks:
- Figure, golden, ADU, reproduce and levers tests: 279 passed, 2 skipped.
- api test_runs and test_v28b_parcel_card: 87 passed.
- Parcel, layer, licence and registry tests: 803 passed, 1 failed. The failure was the old manual-steps test, now rewritten: 21 passed.
- Generated files: `make types` regenerated openapi.json, types.ts and run-manifest.schema.json; `tools/data_provenance.py` regenerated 1 line.
- mypy clean on the changed engine modules.
- `make lint` fails only on the 3 lines already on main (`api/b2p_api/parcels.py:89` twice, `api/b2p_api/supervisor.py:235`).

Incident: before the old no-GDB test was rewritten, one run of it found no GDB and fetched the real Alachua REST layer from FGIO over the network (the public, keyless FGIO FeatureServer; Alachua only). Nothing was written to bill2parcel/data (its newest generation is still 2026-11-22). The rewritten test points the REST URL at a refused loopback port, so no test reaches the network.

NOT DONE:
- Row 20 (D-1.4): waits for the lead's decision on the label and the p10/p90, zero and sign-reversed results under case (c).
- Row 8 app part (hatched "not in scope" render) and seriousness metrics: not in this engine part. The scope line names codes, not names.
- Row 9 app part (the statute quote on the results page): not in this engine part.
- Row 10 Overview text (F7): not done here; the Figure statement only.
- Row 18 screen part (Data screen add, remove, variant and delta): V30, not here. The 9 GDB-only ids are not traced.
- Worklist test file names differ: row 33's test is in test_v21_run_v2.py (it has the 2.x run fixture), row 10's in test_adu_statement.py.
- Full suite not run (lock).

graphify: 2 queries (D-1.4 beta and fee Figure fields: schema nodes only; REST parcel fetch: found ManualStepsNeeded and the parcels tests), the rest exact grep.

READY: unblocks V27, V25b
