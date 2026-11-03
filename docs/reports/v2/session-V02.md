# Session V02: bench harness, B0 bisect, B1 re-baseline

This report closes session V02 (RUNBOOK-v2 V02; ARCH-2, D-1.35 steps B0 and B1, gaps G293 and G360, held item 3, A1-3 draws). It was written on 2026-11-02 in worktree `worktrees/V02`, branch `v3/V02`, parent 843c807. Nothing is committed yet: commit and merge wait for the team lead's OK.

## DONE
- WP1 `make bench` (builder Software Architect, checker Model QA Specialist; one review round with a fresh builder and the same checker type).
  - `bench/` package, standard library only: `cli.py` (run, baseline, compare), `runner.py` (1 cold run discarded, then 5 warm; one confirm re-run of flagged cases), `gate.py` (D-1.35 per-stage gate, record checks), `stats.py` (median, min, max, spread = (max - min) / median), `lock.py` (the `worktrees/.bench.lock` mkdir lock), `machine.py` (chip, cores, memory, OS, versions, git state; machine id = first 16 hex of sha256 of the platform UUID, no hostname, user or path), `cases/__init__.py` (8 cases), `README.md`.
  - Cases: `alachua_simulate_1024` (real Alachua, 1,024 draws, A1-3), `alachua_reproduce` (real, pulls in its simulate run), `sample_simulate` (synthetic store), and the six ARCH-2 design scripts copied verbatim into `bench/cases/arch/` with a 3-line source header (store_bench, fit_bench, qa/sig, qa/mk, qa/rd, qa/ar1_falsepass). Each runs in a fresh temporary folder, so no .parquet or .arrow file lands in the repo.
  - Gate (D-1.35): a stage fails when it is slower by more than 10% while the warm spread is under 5%, else by more than 2x the spread, never looser than 25%. Spread used = the larger of baseline and candidate spread (see FOR THE TEAM LEAD 3). Stages under 20 ms must also be 5 ms slower (noise floor, labelled `estimate`). A flagged case is re-measured once; still over = confirmed.
  - Exit codes: 0 pass, 1 confirmed regression, 2 other machine, 3 stale lock, 4 lock timeout, 5 case crash, 6 baseline case or stage not measured, 64 bad usage or bad record file. A confirmed regression always wins over 5 and 6.
  - `Makefile`: `bench` and `bench-baseline SESSION=Vnn`; `lint` runs mypy on `bench` too. `pyproject.toml`: testpaths add `bench/tests`, ruff and mypy skip the verbatim copies. `.gitignore`: `bench/results/`.
  - Tests: 66 in `bench/tests/` (test_gate, test_lock, test_runner, test_cases, test_review).
- WP2 B0 bisect (builder Codebase Archaeologist, checker Reality Checker): `docs/reports/v2/V02-B0-bisect.md`. Verdict NOT FOUND (see NUMBERS and FOR THE TEAM LEAD 1).
- WP3 B1 re-baseline (builder Model QA Specialist, checker Statistician): `bench/baseline.json` (session V02, fixed M2, 8/8 cases, 1 cold + 5 warm) and `docs/reports/v2/V02-B1-remeasure.md` (11-ARCHITECTURE agent estimates re-measured with the copied scripts, labelled measured). WP3 also fixed a flaky gate test and an explicit-baseline hole found by the WP1 re-check.
- `docs/reports/v2/STATUS.md`: V02 rows (IN-PROGRESS, then READY with merged pending).

Files (all uncommitted): `bench/` (new), `Makefile`, `pyproject.toml`, `.gitignore`, `docs/reports/v2/STATUS.md`, `docs/reports/v2/V02-B0-bisect.md`, `docs/reports/v2/V02-B1-remeasure.md`, `docs/reports/v2/session-V02.md`. No engine file changed.

## NOT DONE
- Held item 3, cross-machine (x86) numeric spread for ARCH-5: NOT MEASURED, only one machine available and no x86 download made. Same-machine evidence recorded instead (every arm64 `b2p reproduce` this session exited 0, i.e. byte-equal hashes). CARRYOVER -> V04 (owns ARCH-5).
- B0 assumption-set swap: not runnable across the range. Each end refuses the other end's assumption file (schema change at 4e4b880: "1.5.0 lacks draw keys take_up_rate_*" at 26589ad; "Input tag 'lognormal_bounds' ... does not match" at c88b508). With no slowdown to split, no within-era swap was needed. Logged, not carried.
- B0 full halving and revert-confirm: no fast/slow split to halve; two midpoints (4e4b880, f80447e) probed, flat.
- A bench load guard (Statistician HIGH note) is not built: the run cap was used up. See FOR THE TEAM LEAD 2.

## BUGS
1. Gate passed silently on skipped, missing or crashed cases (forgetting B2P_DATA_DIR turned off every real-data stage, exit 0) -> `check` and `compare` only printed MISSING -> new exit 6 (5 for a crash) naming each case and stage -> `test_run_skipped_baseline_case_exit_6`, `test_compare_error_status_exit_5`, `test_compare_skipped_or_missing_stage_exit_6`.
2. A broken baseline or record file exited 1, the regression code (traceback or KeyError) -> no schema check on load -> `record_problem` validates on load, exit 64, checked before the lock -> `test_compare_bad_record_exit_64`, `test_run_bad_baseline_exit_64`.
3. A crash during the confirm re-run exited 0 -> confirm results not checked -> exit 5 -> `test_confirm_run_crash_exit_5`.
4. `bench baseline` wrote the file even when a case crashed, with `/Users/...` paths in the error text -> write before the error check, no scrubbing -> no write on any error or skip; home and repo paths scrubbed -> `test_baseline_not_written_when_case_errors`, `test_error_reason_scrubbed_of_home_and_repo`.
5. `alachua_reproduce` alone always skipped (its simulate never ran), which hid bug 1 -> no case dependency -> `Case.needs`, simulate auto-added -> `test_select_reproduce_pulls_in_its_simulate`.
6. Flaky gate test `test_planted_slowdown_confirmed_exit_1` (8 of 30 failed under load) -> the 1.2x plant sat at the 25% cap and fake cases timed their own busy-wait -> fakes report planned durations, plant 1.5x, noise 1.03x, new `test_plant_confirmed_when_spread_hits_cap`; 0 of 30 failed under 8x `yes` load.
7. An explicit `--baseline typo.json` skipped the gate with exit 0 -> path not checked -> exit 64 before the lock -> test in `test_review.py`.
8. Non-integer lock owner pid crashed with ValueError -> treated as stale, exit 3, lock kept -> `test_lock_owner_pid_not_a_number_is_stale`.

## BENCH
- This session changes no engine code, so there is no before -> after engine comparison. It creates the first baseline.
- Machine: the fixed bench M2 (16 GB, 4P + 4E cores, macOS 26.6.2, arm64), machine id 47cb8b30a5dfd124. Baseline parent sha 843c807, `dirty: true` because `bench/` was uncommitted when measured. Python 3.12.13, numpy 2.5.3, pyarrow 25.0.1, duckdb 1.5.6.
- Baseline load: 1-minute load 2.88 to 3.44 (macOS background services). abm310 paused through its supervisor during measurement and resumed after; the land_inventory job had already ended.
- Gate-ready stages (spread under 5%, so the 10% threshold applies): every real Alachua stage of 20 ms or more except reproduce (5.6%, threshold 11.2%).
- Verdict: baseline kept. Final `make bench` at session end: see CHECKS (busy machine).

## NUMBERS
Baseline medians (5 warm runs, M2, 2026-11-03 02:05 UTC):

| case | stage | median s | spread | data |
|---|---|---|---|---|
| alachua_simulate_1024 | deterministic and histograms | 1.449 | 3.2% | real Alachua |
| alachua_simulate_1024 | total | 1.499 | 3.1% | real Alachua |
| alachua_simulate_1024 | process wall | 2.209 | 2.2% | real Alachua |
| alachua_simulate_1024 | draws and simulation | 0.017 | 5.9% | real Alachua |
| alachua_reproduce | process wall | 2.417 | 5.6% | real Alachua |
| sample_simulate | total | 0.190 | 2.1% | synthetic |
| sample_simulate | process wall | 0.861 | 1.2% | synthetic |
| arch_qa_sig | script | 0.439 | 1.1% | synthetic |
| arch_fit_bench | script | 0.601 | 8.6% | synthetic |
| arch_store_bench | pq / ipc | 0.139 / 0.092 | 2.4% / 1.6% | synthetic |
| arch_qa_store | mk | 1.066 | 28.8% | synthetic (disk-bound) |
| arch_store_bench | build | 0.581 | 31.1% | synthetic (disk-bound) |

Full table: `bench/baseline.json`.

Re-measured 11-ARCHITECTURE estimates (synthetic, M2; detail in `V02-B1-remeasure.md`):
- ARCH-15 store: parquet +172.5 MB (estimate +170, within), 47 ms (75-150, faster); IPC +80.6 MB (+81, within), 5.1 ms (7-11, faster).
- ARCH-13 fit: dense sigmoid+dot 3.29 ns/atom (estimate 5.1, faster), about 4.2 h per fit-year (measured cost x design count; count still `estimate`); second-order histogram errors match the panel exactly (seeded).
- A1-3 sigmoid: 6.48 ns/eval (estimate 10-12, faster): 0.70 s at 108k atoms, 3.0 min at 28 M (measured cost x count).
- ARCH-12 settle: 0.043-1.82 s (estimate 0.06-2.5 s); AR2 corners 87 s vs dense 4.3 s (estimate 119 s vs 5.8 s). Decisions unchanged: corners still cost about 20x dense.
- D-4.8 false-pass script: AR(1) rho 0.5 at the 0.75 boundary gives 16.5% (sd 0.03) and 11.5% (sd 0.06), above 10%; at 0.72 and 0.88 at most 0.4%. First record.

B0 bisect (real Alachua, 1,000 draws, seed 42, warm medians; checker re-time in brackets):
- c88b508 (was 47a442c): engine total 1.72-2.03 s [1.797 s], reproduce 2.78-3.39 s [2.726 s].
- 26589ad (was c4086bd): engine total 1.67-1.83 s [1.569 s], reproduce 2.77-2.80 s [2.565 s].
- Midpoints 4e4b880 1.73 s, f80447e 1.82 s; v3/V02 head 1.56 s. Cold first run in a fresh venv: 22-25 s wall.

Other measured figures: real Alachua `b2p run simulate` 1,024 draws first cold run 34.3 s wall, warm 5.3 s wall (3.66 s engine) at session start under load. Full bench wall about 55-60 s on a quiet machine. Agent token use (NG2): 8 agent runs, about 1.30 M subagent tokens in total (184,655 / 158,590 / 152,472 / 156,536 / 153,668 / 141,577 / 186,598 / 163,169), wall 6 to 23 min each.

## CHECKS
- Gate: baseline committed before any B2 change: baseline written and ready; the commit waits for the team lead's OK, and no B2 change exists. PASS once committed.
- Gate: compare mode red on a planted 20% slowdown: PASS. `time.sleep` planted in engine/b2p/runs.py before the stage tick (reverted, `git diff --stat engine/` empty): exit 1 naming `sample_simulate/deterministic and histograms`, twice by two checkers; no-plant runs exit 0.
- Gate: a second bench started while the lock is held waits: PASS ("waiting for bench lock held by ..."; release mid-wait -> proceeds; dead pid -> exit 3, lock kept).
- Privacy: no hostname, user name or /Users path in any bench JSON: PASS.
- Copied scripts byte-equal to panel/run-2026-10-16/11-arch/bench/ apart from the header: PASS.
- Baseline numbers recomputed exactly from stored samples (59 entries, 0 mismatches): PASS.
- `make test lint` (session end, run by the lead): 2781 passed, 1 warning (starlette); app 128 tests passed; e2e 29 passed; ruff check clean; ruff format 287 files formatted; mypy no issues in 64 files; import_lint ok; tsc ok. EXIT 0.
- `make bench` (session end, run by the lead): RED, but not a code regression. Load 19.77 at start, 9.31 at end (two Cursor extension hosts at about 99% CPU each, Dropbox, abm310 resumed). Every stage came out uniformly slower (for example `sample_simulate/deterministic and histograms` 0.145 -> 0.253 s, +74.5%; `arch_store_bench/pq` +100.5%), all 20 judged stages "CONFIRMED", script exit 1, make exit 2, total wall 256.5 s. No engine file changed in this session (`git diff --stat engine/` empty), so this is the load effect of FOR THE TEAM LEAD 2, not something to revert. Record: `bench/results/20261103T023355Z.json` (git-ignored). The quiet-machine check against the same baseline (02:07 UTC, load 2.5 to 4.4) exited 0 with one flag cleared by the confirm run.
- `graphify update .`: graph rebuilt (10,904 nodes); graphify-out is git-ignored.
- Skills: caveman, find-skills, superpowers:test-driven-development (builders), superpowers:systematic-debugging (checkers), superpowers:verification-before-completion. The RUNBOOK-v3 §7 V02 skills (python-performance-optimization, performance-profiling, everything-claude-code:python-testing) are installed but were not loaded; their ground was covered by the D-1.35 spec and the Statistician check.

## FOR THE TEAM LEAD
1. Bisect verdict (please read): NOT FOUND. The 2x to 4x slowdown does not reproduce; both ends of 47a442c..c4086bd run at the same speed today. The old numbers were machine noise: code identical to the fast end (7352618) ran about 3x slower one hour later on 2026-10-11. D-1.35's "2.09x" also compares two different measures (engine total vs `make run` wall); like for like it was about 3.1x. Suggested design note: replace the D-1.35 symptom line with "not reproduced, machine noise (V02 B0)".
2. HIGH, decide: the bench has no load guard. On a busy machine (load 7 to 9) the Statistician's `make bench` confirmed 8 regressions with no code change. Under the rule "a confirmed regression is reverted", that could revert good code. Recommended: record `os.getloadavg()` in every record and refuse to judge (its own exit code) when the 1-minute load is above a cap set from the baseline (2.9 to 3.4). Owner suggestion: V02b (next lane S session that runs the bench). Until then, read a red `make bench` only when load is near 3.
3. Decide: the gate uses the larger of baseline and candidate spread. That is looser than a literal reading of D-1.35 ("the warm spread"): miss rate for a 20% slowdown on the main Alachua stages is about 63% with it, about 30% with the baseline spread alone; false alarms on a quiet machine stay low either way (about 1.6% vs 2.7% family-wise). Keep (fewer false alarms) or switch to baseline spread (more sensitive)?
4. Note: by design the gate cannot catch slowdowns under about 25% on the disk-bound synthetic stages (qa_store mk, store_bench build, spread 29-31%), and under about 30% to 6x on the six stages below 20 ms (noise floor `estimate`).
5. Bench machine: the fixed M2 is confirmed in the baseline (machine id 47cb8b30a5dfd124). It is shared with your other work: for V02 the abm310 run was paused via its own supervisor and resumed (RUNNING, restart count unchanged), and the stuck Cursor "Proxima" extension host (pid 67898) was stopped at your request. A new Proxima and a GeoMesa extension host were each at about 99% CPU at session end.
6. TEAM NOTE: the history rewrite of 2026-11-02 changed the bisect SHAs: 47a442c = c88b508 and c4086bd = 26589ad (identical trees). Plan files still name the old ones.
7. TEAM NOTE: a V16 session committed in the wrong worktree: commit fbf437b ("V16 WP1: oracle tolerances") on `v3/V02` held only V02's files. At your choice it was undone with `git reset --mixed 843c807`; all files kept, nothing pushed; fbf437b stays in the reflog. V16's own commit cdd127b in `worktrees/V16-oracle` is untouched. Worth telling the V16 session.
8. After commit: re-run `make bench-baseline SESSION=V02` on a quiet machine if you want `dirty: false` and the commit sha as parent (optional; the numbers will not change materially).
9. Commit and merge need your OK.

## NEXT
V03, V04 (also after V03), V05a and V02b can use `make bench` once V02 is merged. V02b should add the load guard (item 2). V04 lists "held item 3, cross-machine ARCH-5 spread" under Carried in. All three WPs and all V02 gate items are green, so the last line is READY.

SKILLS USED: caveman, find-skills, superpowers:test-driven-development, superpowers:systematic-debugging, superpowers:verification-before-completion
READY: unblocks V03, V04, V05a, V02b
