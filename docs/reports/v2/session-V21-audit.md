# Session V21-audit report: uncapped draws kept, place bands snapped (audit of run c120eab3)

This report covers branch v3/V21-audit from main cedda57c, lead GO 2026-11-23, after the independent recompute of V23's release run c120eab3 (every capped headline, SE, ADU and place figure matched; the uncapped headline could not be recomputed and places_unit.json printed -4.8e-13). Session V26-sobol wrote it; tests came first.

## What was built
- Low 1: a 2.x run keeps each side's uncapped five-year units per draw in outcome_draws.parquet, as two new row kinds, uncapped_bill and uncapped_today, per (scenario, county) plus the state's per-draw sum over the estimated counties. These are the arrays aggregate.demand_fields bands for uncapped_bill, uncapped_today and uncapped_delta.
  - `outcome_draws.KINDS` fixes the write order (diff, today, uncapped_bill, uncapped_today). The new rows come after the old ones, so a 1.x run (no uncapped units) writes the same bytes as before.
  - The reader routes each kind to its own dict and refuses an unknown kind. Before, any kind that was not "diff" was read as today, so new rows would have overwritten today.
- Low 2: places_unit.json bands snap a value within rqmc.sign_tol of the county's largest |today| (today's place units plus today's new plats, the same today the county row uses) to exactly 0.0, as state.json and counties.json do.
- Low 3 (no run.json in the run folder): note only, no change.
- docs/ARCHITECTURE.md names the new kinds.

## Tests (`engine/tests/test_v21_audit_uncapped.py`, 7 tests)
- A planted 2.x run: the uncapped rows exist for the state and every county; their bands equal state.json's uncapped_delta, uncapped_bill and uncapped_today exactly; the county rows sum to the state per draw; capped bill <= uncapped bill.
- The reader returns diff and today exactly as written and the uncapped kinds apart.
- A table without uncapped draws keeps the old row layout; the uncapped rows come after the old rows, whose slice is equal to the old table; round trip.
- An unknown kind is refused.
- places: rounding noise of 3e-13 against a 4,000-home today gives +0.0 in every band; a real 2 homes is kept; a county total of noise is 0.0 and still matches the run.
- Mutants: the old reader dispatch (3 tests fail); no place snap (2 tests fail, seen at the red stage).
- Regression: every engine and API test file that reads outcome_draws, places, aggregate, levers, variant_delta, reproduce or figure (86 files): 2427 passed, 2 skipped, 3 failed. Two fail on main cedda57c the same way (test_v20_refused_values: uncapped_line() missing 'unit', code this branch does not touch); api test_runs child-process test failed once at load 50 and passes alone. ruff, format and mypy (113 files) are clean.

## Real run A/B (Alachua, 1,024 draws, seed 42, V23-scratch store, outputs under /private/tmp)
Main cedda57c gave run fa58b05b, this branch gave run 8714c9c0. The run hash differs only because the code changed (tree_hash; git_dirty while uncommitted). Output hashes:

| Output | main | branch | Why |
|---|---|---|---|
| outcome_draws.parquet | 78acfc72 | 0570a6f2 | new uncapped_bill and uncapped_today rows (main's file equals the published c120eab3 file) |
| places_unit.json | fe589a1f | 519d9f59 | county p10 -4.80759876353e-13 is now 0.0, and the run_hash inside |
| adu.json, counties.json, state.json, se.json, new_plat.json, funnel.json, places.parquet, atoms/*, deterministic/* | same | same | unchanged bytes |

- `b2p reproduce` of the branch run: matches (16 output hashes); `--from-atoms`: matches (11 output hashes, outcome_draws.parquet rebuilt with the uncapped rows).
- The independent recompute script (numpy and pyarrow only) on the branch run: uncapped bill minus today 1,018 [407, 1,899], uncapped bill 7,718 [4,572, 12,738], uncapped today 6,700 [4,164, 10,839] all MATCH to 6 decimals; the binding share recomputed from the uncapped draws is 0.6123046875 (MATCH).

## NOT DONE
- The full make test lint (lock).
- c120eab3 itself is not rewritten; a new release run gets the new files.

### TEAM LEAD REVIEW
| Item | Value | Status |
|---|---|---|
| Place snap tolerance | rqmc.sign_tol(max abs county today) | same rule as state and county rows |

graphify: 1 query on this branch, used to locate the outcome_draws writer and readers (OutcomeDraws, state_results, county_results); the readers were then listed with grep. The graph will be updated with `graphify update .` after the merge.

READY: unblocks the lead's merge of v3/V21-audit
