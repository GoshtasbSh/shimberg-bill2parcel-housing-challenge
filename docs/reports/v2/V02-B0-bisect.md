# V02 B0: performance bisect (D-1.35)

Session V02, work package WP2, 2026-11-02. Measurement only: no engine code changed, nothing committed.

## Verdict

**NOT FOUND.** The reported slowdown does not reproduce on this machine today. The "slow" end
of the range (26589ad, which was c4086bd) runs as fast as the "fast" end (c88b508, which was
47a442c), so there is no fast/slow split to bisect and no culprit commit. Our best explanation is
that the 2026-10-13 run.log was taken while the machine was under load or with a cold cache.
This is a **suspect** explanation only, not a confirmed one (evidence in the "Why" section).

## Range

| Design name (before the 2026-11-02 history rewrite) | Same tree today | Commit |
|---|---|---|
| 47a442c | c88b508 | S05 final fix: exact feasibility from break-even atoms… (2026-10-11) |
| c4086bd | 26589ad | S07 recheck: record CI result in report (2026-10-13) |

`git rev-list --count c88b508..26589ad` = 29. Of those, 20 change engine/b2p, rules, layers,
evidence or assumptions. `uv.lock` and `pyproject.toml` do not change in the range, so all
tested commits ran with the same library versions. (The "33ff4e5..f7ac4ab" pair in DM1-31 is a
pair of assumption-set hashes, not commits. The design already says so.)

## Method

- Each tested commit got its own detached worktree under `worktrees/V02-b0-<sha>` with its
  own `uv sync` .venv. HEAD of v3/V02 ran from `worktrees/V02` itself.
- Per commit: 1 cold run (thrown away), then 5 warm runs of
  `b2p run simulate --counties 11 --draws 1000 --seed 42 --out <mktemp>`, with
  `b2p reproduce <that run>` after each one. 1000 draws and seed 42 are every tested commit's
  defaults (`simulation_draws`, `simulation_seed`); we passed both flags explicitly, and
  every commit has them.
- We recorded the run.log stage timers (chunk lines summed, using the same parser as bench/),
  the process wall time (perf_counter around the subprocess) and the reproduce wall time. For
  each we report the median and spread_rel = (max - min) / median.
- Assumptions pinned: each commit used its own default `assumptions/fl-2026q3.yaml`. That file
  changes only at 4e4b880 (1.5.0 to 1.6.0, per-option take-up) and at 2af7665 (backtest keys,
  which are not drawn). Inputs were real Alachua data (`B2P_DATA_DIR=bill2parcel/data`,
  store "data 2026-10-04"). Every reproduce matched, with 14 output hashes compared.
- We held the shared bench lock (`worktrees/.bench.lock`, through the bench/ BenchLock with
  session `V02-WP2` and the driver's pid) for every timing block, and recorded `uptime`.
- Driver script: a scratch copy outside the repo, not committed.

## Machine and load

The team lead's Apple M2 (8 cores, 16 GB). The machine was busy throughout: load average
5.5 to 9.9. Other jobs running included a land_inventory_finder Python job at about 50% of one
core, tesseract, a Cursor renderer at about 50%, and ecosystemd at about 65%. Spreads are
therefore 5% to 46%. That noise is far smaller than the 2x to 4x effect being chased, so the
verdict holds.

## Results (real Alachua, county 11, 1000 draws, seed 42, 5 warm runs)

| Commit | Subject | Draws | Engine total median (spread) | det+hist median | Sim wall median (spread) | Reproduce wall median (spread) | Verdict |
|---|---|---|---|---|---|---|---|
| c88b508 (r1) | S05 final fix… (fast end) | 1000 | 2.027 s (0.46) | 1.884 s | 2.835 s (0.40) | 3.385 s (0.30) | fast |
| c88b508 (r2) | same, repeat | 1000 | 1.719 s (0.09) | 1.586 s | 2.529 s (0.09) | 2.780 s (0.10) | fast |
| 4e4b880 | S06 WP2: per-option take-up priors (assumptions 1.6.0) | 1000 | 1.733 s (0.14) | 1.599 s | 2.477 s (0.10) | 2.744 s (0.24) | fast |
| f80447e | S07 recheck: K2 run.json commit test (midpoint, 15/29) | 1000 | 1.816 s (0.17) | 1.673 s | 2.677 s (0.13) | 3.048 s (0.11) | fast |
| 26589ad (r1) | S07 recheck: record CI result (named slow end) | 1000 | 1.832 s (0.22) | 1.774 s | 2.613 s (0.19) | 2.803 s (0.16) | fast |
| 26589ad (r2) | same, repeat | 1000 | 1.674 s (0.46) | 1.624 s | 2.407 s (0.32) | 2.772 s (0.20) | fast |
| v3/V02 HEAD (843c807 + bench, engine untouched) | context | 1000 | 1.555 s (0.06) | 1.504 s | 2.305 s (0.05) | 2.449 s (0.09) | fast |

Raw warm samples (seconds, real Alachua):

- c88b508 r1: sim 2.68, 3.29, 2.83, 3.83, 2.83 · reproduce 2.76, 3.67, 3.38, 3.39, 3.77 · total 1.93, 2.46, 2.01, 2.87, 2.03
- c88b508 r2: sim 2.57, 2.43, 2.34, 2.54, 2.53 · reproduce 2.89, 2.87, 2.63, 2.72, 2.78 · total 1.66, 1.72, 1.62, 1.77, 1.77
- 4e4b880: sim 2.61, 2.43, 2.48, 2.37, 2.58 · reproduce 2.65, 2.74, 2.73, 2.89, 3.30 · total 1.87, 1.70, 1.73, 1.63, 1.81
- f80447e: sim 2.58, 2.92, 2.76, 2.62, 2.68 · reproduce 3.11, 3.05, 2.96, 3.21, 2.88 · total 1.77, 2.07, 1.92, 1.82, 1.81
- 26589ad r1: sim 2.45, 2.47, 2.74, 2.61, 2.94 · reproduce 2.61, 2.80, 2.75, 2.96, 3.06 · total 1.65, 1.70, 1.96, 1.83, 2.05
- 26589ad r2: sim 2.41, 2.25, 3.03, 2.33, 2.57 · reproduce 2.44, 2.40, 2.79, 2.77, 2.97 · total 1.67, 1.51, 2.29, 1.59, 1.78
- HEAD: sim 2.38, 2.30, 2.27, 2.35, 2.27 · reproduce 2.48, 2.45, 2.59, 2.38, 2.41 · total 1.63, 1.55, 1.53, 1.57, 1.54

Cold (discarded) first runs: the first run in a fresh worktree and .venv took 23.0 to 25.0 s of
simulate wall at c88b508, 4e4b880, f80447e and 26589ad. Later cold runs took 2.9 to 3.2 s.
Cold reproduce runs took 2.5 to 3.3 s.

## Assumption-set swap

We could not run the swap across the endpoints, because each code version refuses the other's
assumption file:

- 26589ad with c88b508's file (1.5.0): `assumption set fl-2026q3 1.5.0 lacks draw keys:
  take_up_rate_adu, take_up_rate_missing_middle, take_up_rate_multifamily`.
- c88b508 with 26589ad's file (1.6.0): refused, because the
  `lognormal_bounds` distribution kind is unknown to that engine.

The schema changed at 4e4b880, so a swap is possible only within one schema era. We did not run
a within-era swap, because no slowdown exists to separate into a code cause and an assumption
cause. Each commit ran with its own assumptions, and the timings are flat across the 4e4b880
boundary. So the change in assumptions has no measurable effect on speed.

## Why NOT FOUND (and the suspect)

1. The named slow commit is fast today: 26589ad gives an engine total of 1.67 to 1.83 s,
   against 5.518 s in the 2026-10-13 run.log. That log
   (`bill2parcel/workspace/runs/20261013T230041090536Z-07f7e232`, git_commit c4086bd) used the
   same code, the same assumptions (hash f7ac4ab), 1000 draws, seed 42 and data dated 2026-10-04.
2. In that log every stage is slower by a similar factor, compared with the 2026-10-11 run
   `20261011T170200205000Z-b2e31b7d`, which used the same assumption hash:
   det+hist 5.296 vs 2.671 s (2.0x), draws 0.078 vs 0.030 (2.6x), aggregation 0.058 vs 0.020
   (2.9x), write 0.006 vs 0.002 (3x). A code regression usually hits one stage. A uniform
   slowdown points to the machine (load, thermal state or cache), not to the code. Runs on
   2026-10-11 alone already range from 2.9 to 3.5 s total.
3. The reproduce times of 13.7 s (MQA) vs 2.93/3.16 s are not reproduced either: today every
   tested commit's warm reproduce takes 2.4 to 3.4 s. The 23 to 25 s first runs from a fresh
   .venv show that a cold or first-ever run can be 5 to 10 times slower than a warm one. So a
   cold or loaded measurement is the suspect cause of 13.7 s, but this is unproven, because the
   conditions of that measurement were not recorded.

So there is no culprit commit to revert or confirm.

## Cleanup

All four bisect worktrees (V02-b0-c88b508, -26589ad, -4e4b880, -f80447e) were removed with
`git worktree remove --force` and the worktree list was pruned. No side branch was created, all
temp run folders were deleted, and no `.bench.lock` was left behind.

## Checker findings (Reality Checker, 2026-11-02)

Verdict PASS: NOT FOUND holds. Independent re-time (own worktrees, 1 cold + 6 warm alternated A/B, bench lock held, load 4.9 to 6.5, real Alachua, 1,000 draws, seed 42): c88b508 engine total 1.797 s (spread 0.19), sim wall 2.680 s, reproduce 2.726 s; 26589ad engine total 1.569 s (spread 0.27), sim wall 2.360 s, reproduce 2.565 s. All 12 reproduce runs matched. The slow end is not slower.

Corrections to the symptom record:
1. The design's "5.518 vs 2.64 s (2.09x)" mixes two measures: 2.64 s is the `make run` wall (uv start-up included, method.md:436-441), 5.518 s is the engine total in run.log 20261013T230041090536Z-07f7e232 (c4086bd). Like for like (engine total) the old gap was about 1.8 s vs 5.518 s (about 3.1x).
2. The "fast" runs (20261011T0842{24,27,30}Z, totals 2.159 / 1.783 / 1.801 s) record git_commit 4f09383 (parent of 47a442c) and ran before the fix was committed (08:50:21Z), so they used an uncommitted working tree.
3. The 13.7 s reproduce comes from panel/run-2026-10-16/01-individual/model-qa-specialist.md:3: one unrepeated `uv run --no-sync b2p reproduce` on 2026-10-16, during the parallel panel run.
4. Strongest evidence for machine noise: 7352618 changes no engine, rules, layers, assumptions or evidence file versus 47a442c, yet its runs on 2026-10-11 took 5.659 s and 3.546 s total, while code-identical runs an hour earlier took 1.78 to 2.16 s.
5. The full 2026-10-11 range of engine totals is 1.78 to 5.66 s, not 2.9 to 3.5 s.
6. reproduce does no extra work between the endpoints (runs.py byte-identical; only cli.py changed: lazy imports, calibrate and compiler-accuracy commands).
