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

PREP DONE (waiting for "GO V25" after V23 merges)
