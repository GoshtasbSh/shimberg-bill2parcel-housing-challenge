# Session V20-backtest: the demand ceiling as of a backtest origin

This report covers the lead's request of 2026-11-22: a backtest at origin t must read the D-1.14 ceiling built from what existed before January 1 of t only. Branch v3/V20-backtest from main 31c10fc. Real data is Alachua only, read from the scratch store worktrees/V20-scratch/data (Parcels.gdb is a symlink); bill2parcel/data was not written. The approved protocol.yaml was not edited.

## What the backtest used before (trace)

- engine/b2p/backtest.py (Session 06, called by calibrate.py:118 `_backtest`) is not an origin backtest. It compares a forward run's today-side annual level with the mean BPS permits of backtest_first_year to backtest_last_year (2015 to 2025, assumptions fl-2026q3*.yaml). It reads no ceiling itself. The run it reads used the forward ceiling (origin 2026, BPS window 2021-2025, 2,329.6 units per year), and that window lies inside the comparison window. It is labelled a coverage gap, not a fit, and no default is tuned from it.
- The V26 pass rule (validation/protocol.yaml pass_rule, origins 2020 to 2025) has no scoring code on main. V26 WP2 was carried over to Phase S. Lead decision "V26 STOP answers" (3), option (b), says there is no Alachua sealed read: 4 cells give power 0, so the Alachua backtest shows "Baseline: backtest not run yet". passrule.require_sealed_read guards the read.
- So no backtest code called runs.read_ceilings(origin=...), as the V20-check checker found. A second gap was found: ceiling.bases(origin=t) took its floor from years t-5 to t-1 but always read the latest BEBR bulletin (dated 2026-02-03) and the ACS 2020-2024 terms (dated 2026-01-29). For every origin from 2020 to 2025 that is a look-ahead under D-1.38.

## What changed

- 24eeb52: there is one backtest read, `ceiling.origin_bases(con, fips, t, asof)`, and its store wrapper is `runs.origin_ceiling_bases(data, fips, t, con=None, lock=None)`.
  - The floor reads complete BPS years t-L to t-1 only.
  - The BEBR identity is read only when its data.lock last_edit_date is before January 1 of t. The same holds for its ACS vacancy and group quarters terms. `runs.lock_dates` takes the latest date of each source.
  - A later, undated or NOT FOUND date fails closed. The ACS terms are then 1, with a note. The BEBR side is NOT FOUND (bebr_note), so the floor alone is the ceiling.
  - A county with neither a floor nor a dated bulletin has no ceiling.
  - L is read from the bulletin's column names, that is its layout, not its values.
  - CeilingBasis gains bebr_note. record() adds that key only when it is set, so the forward run's record and its hashes are unchanged.
  - The tests in engine/tests/test_v20_backtest_ceiling.py (13) use planted stores. The forward floor is 300 a year (2021-2025) and the origin 2020 floor is 40 a year (2015-2019). They check five things:
    - years at or after t never move the result;
    - a bulletin dated on or after January 1 of t is not read;
    - an undated bulletin is refused;
    - ACS terms dated after t are not applied;
    - data.lock dates are read, latest date first.
- docs/method.md section 25 floor bullet: the dating rule and the Alachua origin ceilings were added.

## Real Alachua, per origin (units per year; seed-free, no forecast scored)

| origin | forward ceiling used by any run | ceiling.bases(origin=t) before (latest bulletin) | origin_bases after | window | BEBR side |
|---|---|---|---|---|---|
| 2020 | 2,329.6 | 1,653.2 observed | 1,653.2 observed | 2015-2019 (8,266) | NOT FOUND (bulletin 2026-02-03) |
| 2021 | 2,329.6 | 1,772.4 observed | 1,772.4 observed | 2016-2020 (8,862) | NOT FOUND |
| 2022 | 2,329.6 | 1,996.2 observed | 1,996.2 observed | 2017-2021 (9,981) | NOT FOUND |
| 2023 | 2,329.6 | 2,119.4 observed | 2,119.4 observed | 2018-2022 (10,597) | NOT FOUND |
| 2024 | 2,329.6 | 2,129.8 observed | 2,129.8 observed | 2019-2023 (10,649) | NOT FOUND |
| 2025 | 2,329.6 | 2,015.8 observed | 2,015.8 observed | 2020-2024 (10,079) | NOT FOUND |
| 2026 (forward) | 2,329.6 | 2,329.6 | 2,329.6 | 2021-2025 (11,648) | 1,374.5 identity, below the floor |

The floor is above the BEBR identity (1,374.5) at every origin, so dropping the later bulletin changes no Alachua value; only the BEBR status changes. The forward ceiling is above every origin ceiling: a backtest that read it would cap origins 2020 to 2025 at 9% to 41% more homes than the data of each origin allows.

Pass or fail per origin: not computed. No scoring code exists (V26 WP2 is carried over to Phase S), and the lead decision says there is no Alachua sealed read. Running one would spend the seal against the approved rule. The registered rule's verdict for Alachua stays "Baseline: backtest not run yet", before and after.

## Published backtest claims (file:line)

- docs/glossary.md:47-48, 120, 143-145; app/src/content/results.ts:38, 71, 80, 89; app/src/content/home.ts:22, 43, 52: these show pass or not-run labels and claim no result. They are unchanged and still true.
- docs/method.md, section 25 floor bullet ("a backtest at origin t reads years <= t - 1 only"): this was true but incomplete. It is updated here.
- No doc or app line quotes a backtest result number.

## Builder timings

Not judged. The load average was 20 to 72. 110 targeted tests took 77.6 s.

## TEAM LEAD REVIEW
| value | file:key | source | official / estimate / fitted | what changes if edited |
|---|---|---|---|---|
| an origin-t input is usable only when dated before January 1 of t | engine/b2p/ceiling.py origin_bases, _before | D-1.38 (vintage.cutoff, the same rule) | design rule | which ceiling inputs a backtest origin reads |
| input date = latest data.lock last_edit_date of the source; any NOT FOUND row makes it undated | engine/b2p/runs.py lock_dates | data.lock rows | estimate (fail-closed reading) | whether a bulletin counts as dated |
| BEBR NOT FOUND at t: ceiling = floor alone | ceiling.origin_bases | D-1.14 (never below observed permits); no as-of bulletin in the store | estimate (design choice) | the origin cap where the floor is below a dated identity |

## Tests

These were targeted only: test_v20_backtest_ceiling (13 new), test_v20_ceiling_floor, test_v21_checkpoint, test_v21_demand_limited, test_backtest and test_runs, 110 in total, all passing. Ruff is clean. tools/make_docs.py --check exited 0. No full make test lint was run and the lock was not taken.

## FOR THE TEAM LEAD

- V26 WP2, when it is built (Phase S), must call runs.origin_ceiling_bases(data, fips, t) per origin and never read_ceilings. A test can be added at that point.
- The calibrate permits comparison (calibrate.py:118) compares a forward run, whose ceiling floor reads 2021-2025, with BPS 2015-2025. The overlap is a mild circularity in a coverage-gap diagnostic. It is unchanged here, and you can decide whether the report should carry a note about it.
- The older BEBR bulletins (2020 to 2025 editions) are not in the store. Adding them would give each origin its own dated identity. That is a layer change and needs your OK.

## NEXT

- The full make test lint under worktrees/.fulltest.lock before merge.

READY: unblocks V20-backtest-merge
