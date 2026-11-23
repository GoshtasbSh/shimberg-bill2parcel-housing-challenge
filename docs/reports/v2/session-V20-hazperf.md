# Session V20-hazperf: byte-identical speed-ups of the hazard option rule and the financed residual

This report covers the lead's request of 2026-11-22: build the three speed-ups the V20-overlap profile proposed. Branch v3/V20-hazperf from main ecd17ed, one commit per item. hazard._block_sum, hazard_draws.py and the sensitivity wrapper were not touched (scope split: V21 owns the beta-0 fast path, V26-sobol the wrapper). Real data is Alachua only, read from the scratch store worktrees/V20-scratch/data; outputs went to the session scratchpad. bill2parcel/data was not written.

## What changed

- 6641722 (A): methods.smooth_max reads alpha[draw, county, class] with one flat gather, `alpha.reshape(d, -1)[:, county x C + cls]`, in place of the 3D fancy index. It reads the same elements, so the bytes are the same.
- 335e76f (C): `_Block` keeps each fin column as its own contiguous (1, m, K) array (`fin_cols`), and `_Block.g` prices with `histograms.financed_cols` on them instead of `financed_g` on strided column views. The operations are the same, so the bytes are the same. `_Block.fin` stays for the bounds path.
- 8b97751 (B): below 8 option slots, smooth_max runs on slot planes (K, d, m) through `_smooth_max_slots` and `_lse_shares_slots`. It does the same operations in the same slot order on contiguous planes. The class sums add from 0. slot by slot, which matches numpy's sequential sum of a short axis.
  - With 8 or more slots numpy sums in pairwise blocks, so wider atoms keep the (d, m, K) path.
  - `lse_shares` is unchanged, so the b2p.fit path is byte-unchanged.
  - The option rule's interface and its (d, m, C) output are unchanged.

## Byte identity

- engine/tests/test_v20_hazperf.py has 21 tests. They compare raw bytes against a reference copy of the pre-change smooth_max on synthetic inputs: invalid slots, -inf margins, a lot with no valid option, non-contiguous alpha, beta 0, and K = 1, 2, 6, 7, 8 and 11. They also compare slot-major and plain lse_shares, check the NaN refusal, and check financed_cols on contiguous columns against financed_g with 4, 5 and 6 columns, with and without `other`.
- Suites: test_v21_fastpath, test_hazard, test_hazard_draws, test_methods, test_histograms, test_fit_floor, test_fit_hist, test_fit_inputs, test_fit_write, test_fit_year, test_fitted, test_inspect, test_v21_rdev, and test_livelocal_ops (which holds the V19 golden byte test). 1,032 passed after (B).
- Real Alachua: one 2.x run (fl-2026q3-v2.yaml, fitted f3349e13, seed 42, 1,024 draws, the five benchmarks) was made on ecd17ed with hazard.evaluate wrapped to save its arguments. It made one evaluate call: 62,445 atoms, 6 slots, 8 rows, beta 0. A second call reused the same atoms and draws at beta 0.0820, the sweep's top point. Both calls were replayed after each commit, and all 10 output arrays (units, uncapped, adu, sub_units, sub_adu of both calls) were byte-equal in shape, dtype and raw bytes to ecd17ed, after A, after A+C and after A+C+B. Two replays on ecd17ed were byte-equal to each other.
  - The lead's message gave 63,478 atoms. That was the reference run of the V20-check data; this run on main ecd17ed has 62,445.

## Timings (NOT JUDGED; load average 58 to 194; builder timings only)

These are per 16-draw tile on one thread: one real block of 4,096 atoms, the minimum over 60 tiles, and the best of 3 interleaved rounds per version.

| version | _Block.g ms (beta 0 / 0.082) | smooth_max ms (beta 0 / 0.082) |
|---|---|---|
| ecd17ed | 6.32 / 8.15 | 7.26 / 9.18 |
| + A (6641722) | 7.74 / 7.77 | 7.86 / 7.93 |
| + C (335e76f) | 6.57 / 6.55 | 8.14 / 8.05 |
| + B (8b97751) | 5.50 / 5.24 | 5.38 / 5.12 |

- The machine noise (plus or minus 2 ms between rounds) is larger than the effects of A and C on these real shapes. On the synthetic bench they measured -1.7 ms (A) and -24% of financed_cols (C).
- B is the clearest: smooth_max went from about 7.3 to 9.2 ms down to about 5.1 to 5.4 ms.
- Whole-call walls on 4 threads ranged from 9.6 to 23.7 s for the same code, so they say nothing here.
- The judged before/after is the lead's make bench in the quiet window.

## `_TILE_DRAWS` sweep (diagnostic only, not changed)

The tip replayed on 4 threads, both real calls, two rounds:

| tile | round 1 (s) | round 2 (s) | bytes vs ecd17ed |
|---|---|---|---|
| 8 | 36.8 | 44.5 | equal |
| 16 (current) | 24.7 | 29.6 | equal |
| 32 | 27.9 | 39.6 | equal |

16 was fastest in both rounds and the outputs do not depend on the tile size. Not judged.

## TEAM LEAD REVIEW

No new value. Every change is a speed-only refactor with byte-identical outputs. `_SLOT_MAJOR_MAX = 7` is a numerical fact of numpy's summation, documented at its definition, not a model parameter.

## Tests

These were targeted only, as listed above. Ruff is clean. No full make test lint was run (the lock is the lead's).

## FOR THE TEAM LEAD

- Run the judged make bench (hazard_evaluate case) on ecd17ed against 8b97751 in the quiet window.
- Correction (2026-11-22): an earlier version of this section said the adu-benchmark ADU line had turned negative. That was a misread. The -2.9 (-6.2 to -1.1) is the transit-benchmark ADU line; the adu-benchmark line on ecd17ed is +2.7 (1.9 to 3.4), the same as run 08d346a2 (adu.json 2.6945). The negative transit (-2.93) and missing-middle (-8.45) ADU lines are unchanged since 08d346a2. They are the designed D-1.41 competing risk: ADU units are multiplied by keep, the lot's five-year chance of not being redeveloped (hazard.py `lots *= keep`).

## NEXT

- The full make test lint under worktrees/.fulltest.lock before merge.

READY: unblocks V20-hazperf-merge
