# Session V20-overlap: the calibrate permits comparison leaves out the ceiling window

This report covers the lead's request of 2026-11-22: the Session 06 permits comparison of `b2p calibrate` must not count BPS years inside the run's demand ceiling window as out-of-sample. Branch v3/V20-overlap from main 9bd3ace. Real data is Alachua only, from the scratch store worktrees/V20-scratch/data (Parcels.gdb is a symlink); bill2parcel/data was not written.

## What was wrong

calibrate.py `_backtest` compares a forward run's today-side annual level with the mean BPS permits of backtest_first_year to backtest_last_year (2015 to 2025). The run's ceiling is floored at the observed permits of its window (D-1.14, 2021 to 2025 for the forward Alachua run), so those five years shaped the modeled level. Counting them on the observed side as well is in-sample.

## Choice

The overlapping years are left out of the observed mean. They are not kept with a label. A comparison that mixes in-sample years into one mean cannot be read honestly even when it is labelled. The excluded years are still listed, so nothing is hidden.

## What changed (658e8bd)

- `backtest.backtest(..., ceiling_windows=None)`: each county's years inside its ceiling window leave the observed mean. Each county row adds `years_excluded` and `ceiling_window`.
- A county whose comparison window lies wholly inside the ceiling window is not compared. Its reason is "every observed year is inside the run's ceiling window (in-sample)".
- The NOTE says this.
- `calibrate.ceiling_windows(con, fips, recorded)` reads each county's window from the store with `ceiling.bases`. It refuses (CalibrateError) when the store's ceilings no longer hash to the run's recorded `ceilings` input, because the window could then differ from the one the run used. A run with no ceilings input excludes nothing.
- `_backtest` passes the windows on.
- Tests: engine/tests/test_v20_overlap.py has 6 tests on planted stores (2015-2019 at 100 a year, 2020-2024 at 300). They cover:
  - excluded years and the mean;
  - no window keeps every year;
  - a comparison window wholly inside the ceiling window compares nothing;
  - the windows read from the store;
  - the refusal of a changed ceiling;
  - no ceilings input.
- docs/defaults-review.md section 13.10 gets a "Ceiling window" bullet, and section 16.2 gets a dated note with the new values.

## V20-backtest checker LOW (c0e32b8, after merging v3/V20-backtest as 33b2d22)

A refused bulletin no longer prints its value. Before, CeilingBasis.line printed "BEBR identity 100.0" beside a NOT FOUND bebr_note (the checker saw 1,389.2). It now prints "BEBR identity NOT FOUND" whenever bebr_note is set. record() keeps the raw value, which stays labelled by bebr_note. One test was added (test_a_refused_bulletin_prints_not_found_not_its_value).

## Real Alachua (run 01406e66, fl-2026q3.yaml, 1,000 draws, seed 42; calibrate on copies of manifest.json and counties.json)

| | before (main 9bd3ace) | after (this branch) |
|---|---|---|
| comparison years | 2015-2025 (11) | 2015-2020 (6); 2021-2025 excluded |
| ceiling window | not read | 2021-2025 |
| observed mean, units a year | 1,971.0 | 1,672.2 |
| today-side median (p10, p90) | 1.8 (0.4, 4.3) | 1.8 (0.4, 4.3) |
| error | -1,969.2 (-99.9%) | -1,670.4 (-99.9%) |

On this run the ceiling (2,329.6 a year) never binds the 1.x today side (median 1.8 a year). The overlap therefore changed only which years are called out-of-sample. It did not change the modeled side. The percent error is still -99.9, a coverage gap, not a fit.

## Builder timings

Not judged. The load average was 28 to 72.

## TEAM LEAD REVIEW
| value | file:key | source | official / estimate / fitted | what changes if edited |
|---|---|---|---|---|
| years inside the run's ceiling window are not out-of-sample | engine/b2p/backtest.py _county; calibrate.ceiling_windows | D-1.14 floor (it reads those permits) | design rule | the observed side of the calibrate comparison |
| a store whose ceilings hash differs from the run's is refused | calibrate.ceiling_windows | run manifest ceilings input (D-1.38 vintage input) | design rule (fail closed) | whether calibrate runs on a changed store |

## Tests

These were targeted only: test_v20_overlap (6 new), test_backtest, test_calibrate, test_v20_ceiling_floor and api test_exports, 76 in total, all passing. Ruff is clean. tools/make_docs.py --check exited 0. No full make test lint was run (another session holds the lock).

## FOR THE TEAM LEAD

- calibration.json gains two keys per county row (`years_excluded`, `ceiling_window`). No API or app code reads the backtest rows, and the exports route serves the file as it is.
- A calibrate on a run made before the D-1.14 floor, run against today's store, is now refused (the ceiling hash differs) rather than compared with the wrong window.

## NEXT

- The full make test lint under worktrees/.fulltest.lock before merge.

READY: unblocks V20-overlap-merge
