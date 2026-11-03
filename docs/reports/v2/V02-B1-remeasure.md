# V02 B1: re-measured 11-ARCHITECTURE estimates

This report compares the agent estimates in 11-ARCHITECTURE (ARCH-12, ARCH-13, ARCH-15,
A1-3, D-4.8) with the same scripts re-run on the fixed bench machine. Session V02 (WP3
builder) made it as part of the B1 re-baseline.

Session V02, 2026-11-02 (local; record date 2026-11-03T02:05:41Z). Builder: WP3.
This file reports measurements only. It does not change 11-ARCHITECTURE.md (a plan file);
the lead reports the differences to the team lead.

## How it was measured

- Machine: the fixed bench machine (STATUS Decisions section 4, item 5), Apple M2, 4
  performance + 4 efficiency cores, 16 GB, macOS 26.6.2, arm64, `machine_id`
  47cb8b30a5dfd124. Python 3.12.13, numpy 2.5.3, pyarrow 25.0.1, duckdb 1.5.6.
- Scripts: the copies in `bench/cases/arch/` (verbatim from
  `panel/run-2026-10-16/11-arch/bench/`, only a 3-line source header added), run by
  `make bench-baseline SESSION=V02`: 1 cold run thrown away, then 5 warm runs, each in a
  fresh subprocess in a temporary folder.
- Every number below is the median of the 5 warm runs, with
  `spread = (max - min) / median`. They come from `bench/baseline.json` (the second of two
  baseline runs, kept because the real-data stage `alachua_reproduce/process wall` had
  14.2% spread in the first run and 5.6% in the second, same median). Checker note: the
  second run's spread was lower on 15 of 22 stages and higher on 5; medians agree within
  2.6% except `store_bench/build` (+9.0%) and `fit_bench script` (+4.9%), and the
  `ipc_read_touch` metric differs by -17.7%. Choosing the lower-spread run is a mild
  selection effect (mean spread 7.8% to 5.6%, median shift -0.2%), judged LOW.
- Load: the 1-minute load average was 2.88 to 3.44 during the measurement (sampled every
  5 s). macOS background services kept it near 3. The unrelated `land_inventory_finder`
  job had already finished, so nothing was paused; the separate `abm310` job was already
  stopped by its own supervisor and was not touched.
- All numbers are synthetic (seeded random data), as the scripts were written. They are
  `measured` on this machine, not `estimate`, but they measure the design benchmark, not
  the engine.

## Results

"Within" means the measured value falls inside the estimate (or within 5% of a single
number). "Outside" says in which direction.

### ARCH-15 live store (store_bench.py, 658k rows x 15 columns; qa/mk.py + qa/rd.py, 2M x 15)

| Item | Estimate (11-ARCHITECTURE) | Measured median | Spread | Verdict |
|---|---|---|---|---|
| Parquet file size | 42 MB (AR4) | 42.13 MB | 0% | within |
| IPC file size | 79 MB (reality checker) | 78.96 MB | 0% | within |
| Parquet read + touch, RSS added | +170 MB | +172.5 MB | 1.6% | within |
| Parquet read + touch, time | 75-150 ms | 47.4 ms | 6.5% | outside: faster (first run 49.0 ms) |
| IPC mmap read + touch, RSS added | +81 MB | +80.6 MB | 0.1% | within |
| IPC mmap read + touch, time | 7-11 ms | 5.1 ms | 9.8% | outside: faster (first run 6.2 ms) |
| qa/rd.py parquet peak RSS (2M rows) | 590 MB (D2 rebuttal) | 588.8 MB | 1.2% | within |
| qa/rd.py IPC peak RSS (2M rows) | 292 MB (D2 rebuttal) | 292.2 MB | 0.1% | within |

The memory numbers reproduce. Both read times are faster than the estimate on this
machine; the design conclusion (IPC needs about half the memory and is about 9x faster
than parquet) holds.

### ARCH-13 alpha fit (fit_bench.py, 10M synthetic atoms)

| Item | Estimate | Measured median | Spread | Verdict |
|---|---|---|---|---|
| Dense sigmoid + dot, ns per atom | 5.1 ns (D3 rebuttal, software architect) | 3.29 ns | 8.8% | outside: faster (first run 3.14 ns) |
| Moment histogram eval, us per call (4096 bins) | none stated | 26.6 us | 22.2% | recorded only |
| 2nd-order rel. error, beta 0.5 / 2 / 10 / 33 | 3.6e-16 / 2.1e-15 / 4.6e-13 / 1.2e-11 | 3.57e-16 / 2.05e-15 / 4.64e-13 / 1.19e-11 | 0% | within (identical: seeded) |
| Mean-bin rel. error, beta 0.5 / 2 / 10 / 33 | none stated | 6.6e-9 / 1.03e-7 / 6.67e-7 / 4.65e-7 | 0% | recorded only |
| Dense fit, hours per fit-year (28M atoms x 16 nodes x 10 iterations x 1,024 draws) | ~6.5 h (at 5.1 ns) | 4.2 h | - | outside: lower. Measured per-atom cost x design count (count still `estimate`) |

All error rows stay far below the 1e-6 gate. The "~0.4 h" moment-histogram fit time is not
recomputed: 11-ARCHITECTURE does not state the count it multiplies, so it stays
`estimate` until B7b measures the fit on the real atom count.

### Dense sigmoid cost (qa/sig.py, 10M evaluations)

| Item | Estimate | Measured median | Spread | Verdict |
|---|---|---|---|---|
| Sigmoid, ns per evaluation | 10-12 ns per atom-draw (AMENDMENT-A1 A1-3); 11.0 ns (D1/D3 rebuttals); 8.8 ns (D-4.6) | 6.48 ns | 2.7% | outside: faster than all three (first run 6.44 ns) |
| A1-3 "~1 s per side at 108k atoms" (x 1,000 draws) | ~1 s | 0.70 s | - | outside: lower. Measured cost x design count |
| A1-3 "~5-6 min per side at 28M atoms" (x 1,000 draws) | 5-6 min | 3.0 min | - | outside: lower. Measured cost x design count |

qa/sig.py and fit_bench.py time slightly different work (fit_bench adds a dot product but
its inputs are mostly negative, which makes `exp` cheaper), so the two per-atom costs
differ by about 2x. Both are below the estimates.

### ARCH-12 settle and AR2 corner cost (measured per-eval cost x design eval count)

These are not timed runs of a settle step (none exists yet). Each is the measured 6.48 ns
per sigmoid evaluation times the evaluation count the design uses. The counts are still
`estimate` until B7a-1 measures the atom count.

| Item | Design count | Estimate | Measured cost x count | Verdict |
|---|---|---|---|---|
| Interval settle, Alachua-scale 658k atoms (2 corners x 5 options) | 6.58e6 evals | ~0.06 s | 0.043 s | outside: lower |
| Interval settle, 28M atoms statewide | 2.8e8 evals | ~2.5 s | 1.82 s | outside: lower |
| AR2 literal 2^12 corners x 658k atoms x 5 options | 1.35e10 evals | 119 s (at 8.8 ns) / 148 s (at 11.0 ns) | 87 s | outside: lower |
| Dense, 658k atoms x 1,000 draws | 6.58e8 evals | 5.8 s | 4.3 s | outside: lower |

The design decisions do not change: literal corners still cost about 20x the dense path
(the ratio is the count ratio, so it does not depend on speed), and the statewide settle
(1.82 s) is still far over the 150 ms live budget, so the ARCH-12 job-lane rule is still
needed. One-county settle at 658k atoms (43 ms) is under 150 ms.

### D-4.8 false-pass check (qa/ar1_falsepass.py, 20,000 simulations, seed 1)

This is a statistic, not a time. The seeded output was identical in all 6 runs of the
baseline, the 6 runs of the earlier V02 record (2026-11-02T23:23Z) and the 6 runs of the
`make bench` check. No recorded panel value for these rates was found in
11-ARCHITECTURE.md, 06-DESIGN.md or `11-arch/`, so they are recorded here as the first
record.

Rate at which the t_5 interval of 6 origins falls inside [0.75, 0.85] (a "pass"):

| sd | true 0.72 | 0.75 | 0.80 | 0.85 | true 0.88 | AR(1) rho 0.5, true 0.75 |
|---|---|---|---|---|---|---|
| 0.03 | 0.000 | 0.049 | 0.931 | 0.051 | 0.000 | 0.165 |
| 0.06 | 0.003 | 0.044 | 0.228 | 0.043 | 0.003 | 0.115 |
| 0.10 | 0.004 | 0.011 | 0.023 | 0.011 | 0.004 | 0.027 |

Plain reading: at a true value of 0.72 or 0.88 the false-pass rate is at most 0.4%, under
the 10% limit (D-4.8). With independent origins at the 0.75 boundary it is about 5%, as
designed. With correlated origins (AR(1), rho 0.5) at the 0.75 boundary it rises to 16.5%
(sd 0.03) and 11.5% (sd 0.06), above 10%. The script tests correlation only at 0.75, not
at 0.72 / 0.88 under rho-hat as D-4.8(d) requires. Note for WP1 (the D-4.8
pre-registration): this is information, not a V02 finding.

## Held item 3: ARCH-5 cross-machine reproduce

- Same machine (arm64, M2): `alachua_reproduce` ran `b2p reproduce` 6 times in each of the
  two baseline runs and 6 times in the `make bench` run (18 total, plus 6 in the earlier
  V02 record). `b2p reproduce` exits 1 when any output hash differs from the run it
  reproduces, and the bench marks a non-zero exit as an error; every run exited 0. So all
  outputs were byte-equal on this machine.
- Cross-machine (x86 against arm64): NOT MEASURED. Only one machine is available and no
  x86 image was downloaded. Carried to V04.

## Baseline spreads (for the gate)

Stages with spread at or above 12.5% in the kept baseline (from there the gate allows the
full 25% cap, so a smaller slowdown on them goes unseen): `arch_qa_store/mk` 28.8%, `arch_store_bench/build`
31.1%, `arch_qa_store/rd_pq` 17.0% (synthetic scripts that write 40-240 MB files; disk and
file-system background work make them noisy), and `alachua_simulate_1024/write results`
(1 ms stage, timer rounding; under the 20 ms noise floor, so the gate also needs it to be
5 ms slower). Every real Alachua stage of 20 ms or more is under 6%: in the first baseline
run `alachua_reproduce/process wall` was 14.2%, which is why the second run was kept
(5.6%, same median 2.42 s).
