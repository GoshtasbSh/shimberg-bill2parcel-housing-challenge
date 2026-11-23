# Session V21-p1core report: lse and shares once per block at beta 0 (P1 core)

This report covers branch v3/V21-p1core: v3/V20-hazperf e8d8b47 (checked, byte-identical) merged with v3/V21-hazfast 0ef8c41, lead GO 2026-11-22. Session V26-sobol wrote it. Byte identity is the rule; the bench runs only in the lead's quiet window.

## What was built (tests first)
- `methods.smooth_max` static/draws split, both paths (slot-major K <= 7 and (d, m, K)):
  - gate `_maybe_draw_free(alpha, beta)`: more than one draw, beta 0 in every draw, the same alpha bits in every draw (cheap: one `beta.any()` and a (d, counties x classes) compare). A run at beta > 0 pays only `beta.any()`.
  - decision `_draw_free(v, axis)`: every draw's v row has the same bits as draw 0 (uint64 view; +0 and -0 differ).
  - then the lse and shares of draw 0 are computed once (`lse_shares` and `_lse_shares_slots` are per row) and broadcast; z = lse + shock, expit, five_year, share x units, then x five, and the class sums run per draw in the old order, so the same bytes.
  - otherwise the old per-draw pass, unchanged.
- Saved per block at beta 0: the K exp, the log and the divide over d x m x K (the bulk of smooth_max after V20); share x units runs once instead of d times.
- hazard.py is not changed: the free atoms (g = 0) and the priced atoms at beta 0 both reach the split through the rule.

## Tests (`engine/tests/test_v21_p1core.py`, 378 cases)
- smooth_max old vs new raw bytes: 6 seeds x K in {1, 3, 7, 8, 11} x (beta 0 and draw-free, beta 0 and drawn alpha, beta > 0) x d in {1, 2, 33}; invalid slots, a valid -inf g (beta > 0), an unfit -inf alpha, a 0 alpha; a spy asserts the split runs exactly in the beta-0 draw-free case with d > 1.
- a -0 alpha (v = +0 or -0 by draw): bytes equal (the bit check sends it to the per-draw pass).
- refusal messages old vs new: NaN or inf g in a valid slot, in every draw and in one draw only.
- hazard.evaluate old vs new (fast and full): 8 seeds x (no r_dev, r_dev terms with draws, r_dev terms on draws without r_dev); outputs byte-equal or the same refusal ("have no r_dev" kept); the split is shown to run. A drawn alpha or a drawn beta: unchanged.
- Checker gap M1 (Sonnet checker PASS, lead 2026-11-22; branch v3/V21-p1core-ulp from main 259bdcd): one draw's alpha moved 1 ulp (nextafter) on a valid slot with a finite alpha, the cheap gate forced open, so `_draw_free` alone decides: it refuses (spy sees False) and the bytes are the old ones. Mutant M1 (np.allclose instead of bit equality) fails it 8 of 8, three runs out of three.
- Mutants, each killed: units after five in the split (80 fail); no v bit check (108 fail); value equality instead of bits (76 fail).
- Regression: every test file that reads smooth_max, lse_shares or five_year_units (fit, hazard, sweep, hazard_run, newplat, preregistration, how equations, V20 hazperf, V21 hazfast and smooth): 1275 passed; hazard, settle, fastpath, rdev, smooth, run_v2, reproduce_atoms, adu: 1288 passed, 3 skipped (existing). ruff, format, mypy clean.

## NOT DONE
- The full make test lint (lock). The judged bench ran in the lead's quiet window (vs main adb7a5b): hazard draws -28.4%, simulate_v2 total -11.5%, sweep -17.1%; merged as main 259bdcd.

### TEAM LEAD REVIEW
| Item | Value | Status |
|---|---|---|
| Split condition | beta 0, alpha and v bit-identical across draws | design choice (exact) |

graphify: 3 queries. 1: callers of smooth_max and lse_shares (smooth_max, _smooth_max_slots and the lse helpers only; the rule is called through option_rule, so grep listed the tests that read it). 2: callers of _draw_free and _maybe_draw_free (smooth_max and _smooth_max_slots only). 3: none needed for hazard.py (unchanged). The graph was rebuilt with `graphify update .` after each merge.

READY: unblocks the lead's merge of v3/V21-p1core-ulp (checker gap M1, tests only)
