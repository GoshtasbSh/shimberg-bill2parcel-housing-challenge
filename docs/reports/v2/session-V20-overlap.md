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

## Lead follow-up (2026-11-22): historical label and refused-input hunt

- 5d6133c: docs/defaults-review.md now labels the 1,971 figures historical in sections 13.10 and 16.2. They came from run b2e31b7d of 2026-10-11, not from run 01406e66 as the lead's message said; the label names the real run.
- Hunt (engine-wide, read-only, one Sonnet subagent, results spot-checked here): it looked for any run.log line, manifest field, county or state line, export or calibration.json entry that prints a value from an input the code marks refused, NOT FOUND, undated, later than the origin or out of window. It found no new real case.
  - Checked: ceiling.py; runs.py summary_lines, run.log and lock_dates; calibrate.py and backtest.py; vintage.py and vintage_build.py, whose later inputs are named in later_inputs, inputs[].later and the pseudo-out-of-sample label; fit_inputs.py and fit_write.py; pipeline.py sales and acquisition reports; sales.py; hazard_run.py notes; hardcost.py; figure.py uncapped_line; evidence.py priors.
  - Not read in full: the baseline NOT FOUND flags in scenario.py, eligibility.py, proforma.py, baseline_build.py, fees.py, insurance.py, options.py and setaside.py. Those are value flags, not refused vintage inputs.
- cf0ad16 fixes two LOWs of the same class in ceiling.py, each with a test:
  - CeilingBasis.record() now writes bebr_annual None when the bulletin is refused. It has no caller today, so no output changes.
  - The refused-ACS note now says "(1 - v) and (1 - GQ share) taken as 1".
- Seen, not this class, left alone:
  - fit_write.py:237 turns a NaN share to 0 without a stamp. It feeds only the fit file's nb_k.
  - figure.py uncapped_line would crash on a None median (crash class).
  - runs.origin_ceiling_bases has no caller until V26 WP2 is built.

## Lead follow-up 2: the two outside-the-class items and the 8 modules (2026-11-22)

Main fecd521 was merged into the branch as d017787, with no conflicts.

- (a) fit_write.py `_wp3_inputs` (92f9ea8). It turned a NaN s_exist share into 0 (nan_to_num), a NaN NB k into 0, and a NaN rho_y class into 0, with no stamp, into the fitted file's nb_k and rho_y.
  - Reachable on real Alachua: no. The used fit years 2016 to 2019 have 0 NaN share cells at lag 1, and every class has 4 cells.
  - nb_k class 3 (3-4 units) = 0.0 is the documented Poisson rule (k <= 0; poisson True), not a NaN.
  - Reachable on other inputs: yes. A class with no fit-year cells gives NaN k, and a class with zero residual variance gives NaN rho.
  - Fix: `wp3_checked` refuses (ValueError) a non-finite share, k or rho. It keeps the Poisson clamp.
  - Real Alachua nb_k [0.02536, 0.70737, 0.0, 0.36489] and rho_y by class [-0.2076, 0.1164, -0.4167, 0.0316] are unchanged.
  - Tests: engine/tests/test_v20_refused_values.py (5).
- (b) figure.py `uncapped_line` with a None median. Reachable: no.
  - Level is strict (`allow_inf_nan=False`, median a required float), so None or NaN raises when the Level is built (aggregate._level, demand_fields) and never reaches the line.
  - runs.summary_lines already checks `all(sides)` first.
  - Draws are always 1 or more; an empty county set sums to 0.
  - A regression test pins this (Level refuses a None or NaN median; the line formats a valid Level).
- 8 modules (scenario, eligibility, proforma, baseline_build, fees, insurance, options, setaside): read by a Sonnet subagent, and the key item was checked here on the scratch store.
  1. insurance.py:222 `_finite` turns a NaN flood or wind part into 0 with no per-parcel found flag. Reachable on real Alachua: no. NFIP as of 2026-09-01 has single_family 1,828 rows ($820 per unit) and multi_unit 129 rows (644 units, $300 per unit); OIR wind is $2,525. Only a parcel with a NULL county_fips could get 0. LATENT, not fixed. Fix idea: per-parcel insurance_flood_found and insurance_wind_found columns.
  2. proforma.py:693 fills NOT FOUND parking with cfg.parking_not_found. Reachable: no with the default `not_found_as_missing_input` on (the option goes to missing_inputs, not computed); yes only if a user turns it off. LATENT.
  3. pipeline.py sale_ratio and just_over_market NaN become 1.0. This is labelled in the run's sales and acquisition reports ("a parcel whose cell is NOT FOUND keeps just value (ratio 1)"), so it is not this class.
  4. scenario.py:1862-1870 `_bound` at_most clears the NOT FOUND flag when the current value is NaN. Reachable: no; no shipped rules file uses `op: at_most`. LATENT.
  5. scenario.py `_parking` skips a null-valued rule silently. It prints no value, so it is not this class.
  - Checked and not bugs: fees (fee_complete and fee_missing travel with the partial sum), set-aside (utility allowance 0 labelled), proforma NaN costs (ok False, not computed), baseline_build (kinds and notes), eligibility (not_found and proxy_flag set).

## Lead follow-up 3: items #1 and #4 closed (e8789e5, 2026-11-22)

- #1 insurance. Real Alachua parcels with a NULL county_fips: 0 of 108,938 (one county_fips, 12001).
  - A parcel whose wired source (nfip-policies or oir-premiums) has no value for its county and group now has `InsuranceTerms.found` False.
  - The pro forma then leaves the option not computed (`ok`, set before the teardown and floor terms) instead of pricing $0 insurance. `ProForma.insurance_found` records it.
  - A source that is not wired at all stays the run-level insurance_source stamp ("flood insurance: NOT FOUND", "wind insurance: NOT FOUND", or "insurance: not modeled"), not a per-parcel refusal.
  - Real Alachua: per_parcel gives found False on 0 parcels for all 7 options (NFIP single_family and multi_unit and OIR wind all present). The pro forma `ok` is therefore unchanged and outputs are equal by construction; no full rerun was made (load average 60 to 75).
  - The V19 golden fixture gains only the new field's hash (70 pro forma entries, meta note v20_overlap); every other hash is equal.
- #4 at_most. On a NaN current value that is NOT FOUND, at_most now keeps the value NaN and the NOT FOUND flag. A no-limit NaN (found) still takes the operand.
  - The test was shown to fail on the old line (it gave 4.0).
  - No shipped rules file uses at_most, so outputs are unchanged.
- Tests: test_v20_refused_values (10); insurance, proforma, livelocal (5 files), scenario, pipeline, rdev, v21_rdev, hazard, envelope and eligibility, 407 in total, all passing. Ruff is clean.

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
- Checker mutants (lead, 2026-11-22): test_v20_refused_values gains two tests. One: a parcel whose NFIP group is found but whose OIR wind row is missing or NaN is NOT FOUND (kills `wind_ok` always True). Two: the pro forma leaves the feasible Session 04 ADU fixture not computed and not feasible when its insurance is not found (kills dropping `ok &= ins_found`). Each mutant was applied by hand and failed its test; the sources are unchanged. 12 passed.
- LOW (insurance 0 for unfound parcels), fixed at the lead's word (2026-11-22). The pipeline writes null in the options.parquet `insurance` column (and `insurance_today`) where insurance_found is False, never 0 or NaN, via pipeline._insurance_unfound. The test was written first and failed red. Found rows and runs without insurance keep their values, and the V19 golden is unchanged. The API's insurance_annual_usd already maps null to None (api/b2p_api/parcels.py:581), and split_rows sends not-computed rows to not_computed anyway. Real Alachua has 0 unfound, so no current output changes. Builder timing, not judged, load 31 to 46: building the column over 762,566 rows takes 0.19 ms with all found (an all-True fast path, old path 0.15 to 0.37 ms) and 3.2 ms with some unfound. Tests: test_v20_refused_values 13; with test_insurance, test_livelocal_ops (golden), test_pipeline, api test_exports, test_parcels and test_parcels_neighbours, 188 passed. graphify: 1 query (pipeline insurance column), used to find the V19 golden fixture that hashes `insurance`.

## FOR THE TEAM LEAD

- calibration.json gains two keys per county row (`years_excluded`, `ceiling_window`). No API or app code reads the backtest rows, and the exports route serves the file as it is.
- A calibrate on a run made before the D-1.14 floor, run against today's store, is now refused (the ceiling hash differs) rather than compared with the wrong window.

## NEXT

- The full make test lint under worktrees/.fulltest.lock before merge.

READY: unblocks V20-overlap-merge
