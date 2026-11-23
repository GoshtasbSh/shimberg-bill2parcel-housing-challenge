# Session V21-hazfast report: the beta-0 hazard fast path (P1r; P1 core and P2 open)

This report covers the hazard speed-up branch v3/V21-hazfast (from main ecd17ed, lead GO 2026-11-22). Session V26-sobol wrote it. Scope by the lead's split: `hazard._block_sum` and its fast path only; V20 (v3/V20-hazperf) owns methods.py and histograms.py.

## What was found
- The g skip at beta 0 already existed: `hazard.g_free` (V21) certifies finite g bounds, and certified atoms run smooth_max with g = 0 (the same bytes). On the real Alachua run 56,260 of 62,445 atoms were g_free.
- The 6,185 atoms still priced per draw were all r_dev-dependent (benchmark 4 parking). They were excluded because the box bounds read the stored other cost, not because beta 0 reads their g.
- The larger part of the proposal, the lse and softmax shares once per block (P1 core), sits inside `methods.smooth_max` and needs a hook there: V20's file. Sent to the lead to sequence.

## Built (tests first)
- 3eeab94 P1r: `_bounds_at(..., rdev_box=True)`, used only by `g_free` under smooth_max:
  - a dependent slot's other cost spans its values at the lowest and highest r_dev of the draws;
  - certified where units x cps >= 0 and k + phi l > 0, else not sure (so still priced);
  - the corners read the matching end (the lowest g at the highest cost).
  - The cost expression is one body (`_Block._rdev_other_at`) for the per-draw path and the bounds. max_g keeps excluding r_dev atoms. The max_g settle keeps its bounds.
- Tests (`engine/tests/test_v21_hazfast.py`, 59 cases):
  - r_dev atoms are free at beta 0, and the bytes equal the full pass (3 seeds);
  - the bounds hold every draw's g (20 seeds x 2 cost scales);
  - a falling parking cost is not certified;
  - above beta 0 r_dev atoms are priced;
  - a non-finite parking cost gives the same refusal on both paths;
  - checker fix (Sonnet checker of 3eeab94, lead 2026-11-22): atoms with r_dev terms on draws without r_dev lost the refusal on the fast path (`_rdev_box` None, the stored cost certified the dependent slots). Now `_bounds_at(rdev_box=True)` marks a dependent slot not sure when the draws carry no r_dev, so it is priced and refused with the same message as fast=False (6 seeds x dep share 0.5 and 1.0; the checker's nord.py seeds 1 to 3 raise on both paths);
  - a hand-made atom (lead 2026-11-22) whose binding loan line switches inside the parking cost range (D = A - B > 0 at low r, < 0 at high r; 1 - phi cap changes sign): the bounds hold every draw and the bytes equal the full pass.
- Mutants: no certificate, 1 test fails; corners swapped, 1 fails; stored cost in the t interval (M2, survived the random fixtures), killed by the hand-made atom: it certifies a wrong corner and the bounds test fails.
- Regression: test_hazard (V16 golden fixtures), test_settle, test_v21_fastpath, test_v21_rdev, test_v21_smooth, test_v21_run_v2, test_v23_reproduce_atoms, test_v21_sweep, test_v21_adu: 271 passed, 3 skipped (existing skips); after the M2 test, test_hazard + test_settle + fastpath + rdev + smooth + hazfast 152 passed, 1 skipped. ruff and mypy clean on the changed files.

## Real-data check (DIAGNOSTIC, not judged; load 75 to 87; scratch store, Parcels.gdb linked)
Script `worktrees/V26-sobol-scratch/bench/hazfast-ab.sh` (and `-ba`, the reverse order): one Alachua 2.x run, 1,024 draws, seed 42, fitted 12001-f3349e13, with this branch's hazard.py and with main's.
- Outputs: 26 compared; all equal except places_unit.json, which embeds the run_hash (the code tree differs); equal after swapping the run_hash.
- "hazard draws and simulation": new first 27.3 s vs old 9.6 s (the first run cold); old first 13.3 s vs new 11.7 s. At this load the difference is noise-level: no speed claim until the lead's quiet-window bench.

## NOT DONE
- P1 core (lse and shares once per block): lead 2026-11-22, waits for v3/V20-hazperf on main; then a smooth_max static/draws split on V20's slot-major class-sum order, byte-equal, on a branch from main.
- P2 (skip the ADU g when alpha_ADU is -inf): lead 2026-11-22 NO (a NaN-to-0 edge breaks refuse-never-zero). Not built.
- The judged before/after bench (the lead's quiet window, after hazperf). The full make test lint (lock).

### TEAM LEAD REVIEW
| Item | Value | Status |
|---|---|---|
| P1r scope | smooth_max at beta 0 only; max_g unchanged | design choice |
| Certificate | units x cps >= 0, k + phi l > 0 | design choice (sound sufficient condition) |

READY: unblocks the lead's quiet-window bench of v3/V21-hazfast (P1r)
