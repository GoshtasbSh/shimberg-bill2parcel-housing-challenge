# Session 05 report: engine, stochastic pass

Branch `s05-engine-stochastic` (from main fb33f6a). Fast-forward merged to main after CI green (user approved, Q8, 2026-10-11).

## DONE

Deterministic pass -> ranges. Sobol draws -> exact feasibility from per-stratum break-even points -> 5-yr take-up (ramp, veto, county ceiling, lag) -> county + state median, p10, p90, funnel, build-out bands, tornado, top driver -> run folder + manifest -> reproduce command checks input hashes, re-runs, compares output hashes.

- `engine/b2p/histograms.py` (WP1): one parcel pass. Per stratum (county, scenario, side today/bill, option, use class): 2D log-binned histogram of break-even cost and rent multipliers (units-weighted + parcel counts), plus exact unique break-even points with summed weights (final fix). One option per parcel by largest surplus (residual minus threshold). 1.0 exact bin edge.
- `engine/b2p/draws.py` (WP2): scrambled Sobol (scipy), seeded, one column per stochastic key in file order, power-of-two generation then first n (no balance warning). Draw -> cost multiplier, rent multiplier, cap rate, interest rate, take-up rate, veto. Take-up, ramp, veto, ceiling, lag in months.
- `engine/b2p/simulate.py` (WP3): feasible units per stratum per draw, vectorized over draws x points, no parcel arrays. `p_profit` for selected county (Session 08 inspector), not in draw loop.
- `engine/b2p/aggregate.py` (WP4): outcome = bill minus today (permits authorized default; completions; stock). County results with no-estimate reason and proxy flag. State percentiles over per-draw county sums. Build-out bands. Tornado (p10/p90 one key at a time, others median), sorted by width, top driver.
- `engine/b2p/runs.py` (WP5, WP6): `run_simulation`, `reproduce`. Run folder: `manifest.json`, `state.json`, `counties.json`, `funnel.json`, `run.log` (+ `deterministic/`). Canonical JSON -> byte-identical results. Counties in chunks (`simulation_counties_per_chunk`), so statewide needs no code change.
- `engine/b2p/cli.py`: `b2p run simulate --counties --scenarios --draws --seed --metric --assumptions --out --chunk`; `b2p reproduce <run folder>`.
- Closeout (branch `s05-closeout`, lead ruling 9): `CountyResult.bill`, `CountyResult.today`, `StateResult.bill`, `StateResult.today` hold the bill and today levels (new strict model `Level`: median, p10, p90, ordered) beside the bill minus today outcome. County level = percentiles of each side's metric at the horizon end; state level = percentiles of per-draw sums over the counties with an estimate. Optional (`None` default) so older result files still validate; a county with a no-estimate reason has both None. Outcome numbers unchanged. `b2p schemas export` now also writes `docs/schemas/state-result.schema.json` and `docs/schemas/county-result.schema.json` (one row each of `state.json` / `counties.json`, with `Level`). `docs/method.md` section 15 bullet "Bill and today levels".
- `engine/b2p/manifests.py`: RunManifest gains `inputs` (path, role, sha256 of every rules file, assumption set, baseline zoning, parcels, layer snapshots; paths relative to repo or data root) and `outputs` (sha256 per file). Schemas regenerated.
- `engine/b2p/pipeline.py`: optional `assumptions` path; parcel_id dictionary deduplicated (bug fix, see BUGS).
- `engine/b2p/assumptions.py`: `SIMULATION_KEYS`.
- `Makefile`: `make run` (Alachua, real store), `make reproduce` (newest run), `make reproduce-sample` (synthetic store in temp dir, run + reproduce).
- `.github/workflows/ci.yml`: job `reproduce` (`make setup reproduce-sample`), actions SHA-pinned, persist-credentials false.
- `assumptions/fl-2026q3.yaml` 1.3.0 -> 1.5.0: 54 -> 63 keys (9 new, DECISIONS); `annual_take_up_rate` unit now "share of feasible units per year".
- `engine/tests/synth_store.py`: county 12 ceiling row; module main builds store for make.
- Docs: `docs/method.md` (draw mapping, exact feasibility, take-up, lag, veto, ceiling, aggregation, tornado, run/reproduce, performance), `docs/defaults-review.md` (new keys for housing-policy group).
- Tests: `test_histograms.py`, `test_draws.py`, `test_simulate.py`, `test_simulate_property.py` (hypothesis), `test_aggregate.py`, `test_runs.py`, `test_cli_run.py`; added to `test_pipeline.py`.

Commits: 160ca42 WP1, ba3b93b WP2, 6ab50e2 WP3, 887d8b2 WP4, b027bef WP5, 32c4991 WP5 fix, 4f09383 WP6, 47a442c final fix, 7352618 report; closeout branch `s05-closeout`: 113e546 bill and today levels, then the closeout fix commit (result schemas, report, graph).

## NOT DONE

- Full-state run + timing: statewide deferred by user decision (data rule). Alachua sample only. Chunk default 4 counties untested on real data (only 1 county exists locally).
- Real Alachua medians 0 in every scenario: 0 feasible parcels at defaults (S04 provisional defaults: fee 50,000/unit, hard cost 200/sqft, margin 0.15). Not bug. Draws make some parcels feasible in upper tail (fees p90 about 200 permits authorized over 5 years vs current rules, Alachua sample). Defaults wait for Session 06 calibration + expert review.
- Ten-year horizon: optional, not run (`simulation_horizon_years` 5; 10 accepted by contract).
- Live Local scenario: rules still pending (S07 questions), not run.
- `veto_expected_value` false (per-county yes/no veto draw): refused with clear error, not built.
- Deterministic sub-run `run.json` inside run folder still holds absolute store path (manifest + log are clean). Session 13.
- Memory: histograms dense float64/int64 (about 0.64 MB per stratum); peak RSS 1.6 to 1.9 GB per Alachua chunk, mostly the S04 deterministic pass. Statewide memory unmeasured; float32 option left for Session 13 (measure first).
- Manifest `rules` field and footer name only the first scenario's rules file (contract has one `rules` InputRef); every rules file's hash is in `manifest.inputs` (role rules), so reproduce checks all. Session 08 builds the footer per scenario from `manifest.inputs`, or a later session makes `RunManifest.rules` a list (method.md 16).
- API confinement of run output folder: CLI `--out` trusts operator (absolute allowed; `..` and symlink refused). Session 08 API must confine to runs root.

## BUGS

- Multi-county chunk -> options.parquet hash varied run to run (WP5 checker: 5 distinct hashes over 6 runs; builder RED: 3 distinct byte sets in 6 runs) -> reproduce false-failed -> `pipeline._keys` used raw parcel_id column as Arrow dictionary; two counties share id ("00042") -> duplicate dictionary values, order unstable -> dictionary-encode ids once, tile codes -> `test_parcel_id_dictionary_has_no_duplicate_ids_when_two_counties_share_an_id`, `test_two_county_pipeline_output_is_byte_identical_on_six_reruns` (32c4991). Found by WP5 checker.
- Option choice by raw residual (lead ruling 10 as first written) -> picks redevelopment over feasible ADU (ADU threshold 0, duplex threshold = just value) -> undercount where feasibility exists -> choose by surplus = residual minus threshold -> `test_option_choice_uses_surplus_not_raw_residual` (47a442c). Found by final reviewer. Alachua impact today 0 parcels.
- Bin-center feasibility inexact when many parcels share one break-even point -> 138 of 1,000 draws differed from parcel brute force on Alachua fees-benchmark, worst draw 16,464 vs 8,989 parcels (final reviewer's figure; 6,796 parcels share one point); over all strata 164 of 1,000 draws differed, worst 7,475 (final fix builder) -> read feasibility from exact unique points with summed weights -> `test_parcels_sharing_one_break_even_point_are_counted_exactly`, `test_histogram_feasibility_equals_brute_force_on_500_random_parcels_without_snapping` (47a442c). Now 0 of 1,000 differ. Found by final reviewer.
- Crafted manifest -> reproduce read/hashed any file (e.g. /etc/hosts); draws 1e12 -> MemoryError traceback -> confine input paths to repo or data root; cap draws at `simulation_draws_max` -> `test_reproduce_refuses_an_input_path_outside_the_allowed_roots`, `test_reproduce_refuses_draws_above_the_maximum`, `test_reproduce_names_a_malformed_parcels_key` (47a442c). Found by WP5 security reviewer (workflow agent `security WP5`, verdict PASS with these as minors; lead ruled R15 to fix).
- Manifest held absolute home path -> paths relative to data root -> `test_manifest_holds_no_absolute_home_path`. Symlinked `--out` accepted -> refused -> `test_symlinked_out_folder_is_refused`. take_up accepted NaN -> refused -> `test_take_up_refuses_non_finite_inputs` (47a442c).

## NUMBERS

Tests (lead, 2026-10-11, `make test` on 47a442c):
```
pytest: 2197 passed in 287.75s (0:04:47)
vitest: Test Files 7 passed (7), Tests 128 passed (128)
playwright: 32 passed (14.4s), 22 skipped (by design)
make lint: rc 0; mypy: Success: no issues found in 38 source files; tsc clean
make reproduce-sample: reproduce: run 20261011T091340117346Z-0be38b86 matches (14 output hashes compared)
make sbom: rc 0
```
- Closeout (lead, 2026-10-11, branch `s05-closeout`): `uv run pytest -q` 2208 passed (311 s); `make lint` rc 0 (mypy 38 source files clean, tsc clean). 113e546 added 9 tests (bill and today levels); the fix commit added 2 (committed result schemas hold `Level` for `bill` and `today`) and changed 1 (export writes six files). Alachua sample `state.json` and `counties.json` (run 20261011T100115053116Z-6981d40c, `make reproduce` matches) validate row by row against the new committed schemas (jsonschema, 5 + 5 rows).
- Lead verification on closeout head (2026-10-11, `make test`): pytest 2208 passed in 307.99s (0:05:07); vitest Test Files 7 passed (7), Tests 128 passed (128); playwright 32 passed (13.8s), 22 skipped; `make lint` rc 0 (All checks passed!, 224 files already formatted, mypy Success: no issues found in 38 source files); `make reproduce-sample` matches (14 output hashes compared).
- Tests 2039 (S04) -> 2197 (+158) -> 2208 after closeout (+11).
- Coverage new files (final fix checker): aggregate 99%, draws 100%, histograms 97%, runs 94%, simulate 99%.
- Engine new .py files: 5 (budget 5). Lines: histograms 730, runs 632, aggregate 445, simulate 369, draws 360 (all over 300: accepted under user rule performance first).
- Alachua sample, real, 107,934 parcels, 5 benchmarks, 1,000 draws, seed 42 (WP6 builder at 4f09383, before final fix, 3 runs, `/usr/bin/time -l make run`): wall 3.30 / 2.81 / 2.78 s; peak RSS 1.91 / 1.73 / 1.69 GB; in run: deterministic + histograms 1.99 / 1.74 / 1.78 s, draws + simulation 0.042 / 0.038 / 0.032 s, aggregation + tornado 0.055 / 0.047 / 0.046 s, total 2.19 / 1.94 / 1.96 s. Labeled Alachua sample.
- Final fix perf (lead, interleaved, same machine, load average about 4.3): in-run total before (4f09383) 3.83 / 3.96 / 3.18 / 3.18 / 3.12 s (median 3.18), after (47a442c) 3.10 / 3.85 / 3.66 / 3.25 / 3.27 s (median 3.27), within noise; draws + simulation 0.055-0.064 -> 0.031-0.038 s; aggregation + tornado 0.068-0.080 -> 0.014-0.016 s; histogram build alone (15 reps x 2) median 0.667 / 0.614 s before, 0.596 / 0.660 s after (min 0.45-0.47 -> 0.51-0.52). Kept: exactness fix, net neutral.
- Results changed by exactness fix (not by option rule; final fix builder, Alachua sample): seed 42 fees p90 192.7 -> 200.7, adu/parking p90 0.019 -> 0.0071; seed 7 fees 195.1 -> 191.4, adu/parking 0.070 -> 0.039. Medians still 0. Figures above and below are after the fix.
- Exact points, Alachua: 26 strata, 279,470 parcel entries, 6,556 points; 1,000-draw feasible_units 3.1 ms (bins 16.1 ms). Synthetic worst case 648k points: 0.73 s (limit 2 s).
- Histogram vs brute force, Alachua fees-benchmark, 1,000 draws: bins 138 differ (max 7,475 parcels); exact points 0 differ (independent oracle by checker).
- Determinism, Alachua sample: two seed 42 runs SHA-256 identical (state.json, counties.json, funnel.json; 14 manifest output hashes equal). Synthetic: same.
- Seed change, Alachua sample (final fix checker), p90 five-year permits authorized vs current rules, seed 42 / seed 7: adu 0.007 / 0.039; fees 200.7 / 191.4; parking 0.007 / 0.039; missing-middle 0 / 0; transit 0 / 0. All medians 0, all p10 0. Top driver fees: hard_cost_per_sqft.
- Seed change, synthetic sample (illustrative assumption copy, hard cost 100): fees median 0.117 / 0.118, p90 0.59 / 0.57 (seed 42 / 7). Illustrative.
- Zero take-up (fixed 0): every scenario median, p10, p90 0; funnel last stage 0; top driver None (synthetic + Alachua).
- Tiny ceiling: synthetic 0.01/yr -> county p90 0.05 and 0.0468, state median 0.0458 (<= 0.05 = ceiling x 5); Alachua 1.0/yr -> bill and today 5-yr permits max 5.0.
- Reproduce: matches 14 hashes (sample and Alachua); edited assumption -> rc 1 "changed assumptions: ..." naming file and key; edited rules -> rc 1 naming rules id; changed ceiling -> rc 1 "changed ceilings"; original files unchanged.
- Funnel Alachua at defaults (bill side, all options; 107,934 parcels, 0 feasible everywhere, same as S04): adu, fees, parking: eligible 47,902, fits 45,870, missing inputs 21,704; missing-middle: eligible 52,706, fits 49,632, missing 21,729; transit: eligible 52,735, fits 46,358, missing 21,729.
- After final fix (final fix builder, 47a442c, `make run` warm): 2.64 s wall, peak RSS 1.61-1.84 GB.
- CI branch run 38127638413: test success, reproduce success, secrets success (6m26s). https://github.com/GoshtasbSh/bill2parcel/actions/runs/38127638413
- Agents: 3 workflows (build + final review, final fix, closeout audit), 24 agents, about 2.4M subagent tokens, about 3 h 15 min.

## CHECKS

- [x] make test pass (above).
- [x] make lint clean (rc 0).
- [x] Screens: none touched.
- [x] No unlabeled fixture numbers: synthetic figures labeled illustrative; real labeled Alachua sample; new keys labeled provisional estimates in YAML + docs.
- [x] No dataset committed (git ls-files data-extension check empty).
- [x] CI green on branch head 47a442c (run 38127638413, incl. new reproduce job). CodeQL off while private (as S00-S04). Dependabot config unchanged.
- [x] Main CI after merge (7352618): ci success run 38128207563 https://github.com/GoshtasbSh/bill2parcel/actions/runs/38128207563, sbom success, codeql skipped while private. Closeout merge CI (5d5a0bd): ci success run 38132356952 (test, reproduce, secrets) https://github.com/GoshtasbSh/bill2parcel/actions/runs/38132356952, sbom success.
- [x] SBOM: make sbom rc 0.
- [x] Graph updated (`graphify update .`, 2026-10-11): 8,216 -> 9,008 nodes, 19,758 -> 22,442 edges, 439 communities; mirrored to docs/graph (private); session-05.md (10 nodes), method.md and the 5 new modules in graph (structural). Closeout (2026-10-11, after f166eea): `graphify update .` -> 9,208 nodes, 22,748 edges, 461 communities; new nodes include `Level`, `_sides()`, `state-result.schema.json`, `county-result.schema.json` and the new schema tests; mirrored to docs/graph (byte-identical copy). Final (lead, after report edits): semantic pass on `docs/reports/session-05.md`, `docs/method.md`, `docs/defaults-review.md`, the S05 spec and plan, and the S06 spec (253 nodes, 468 edges, 3 hyperedges; 1 edge dropped, its code symbol has no node) merged -> 9,461 nodes, 23,137 edges, 477 communities; mirrored to docs/graph. Query "session 05 run folder entry point reproduce" returns this report's NEXT and the S06 spec. Project-folder `graphify-out` is the Session 00 planning graph, superseded by `docs/graph` per the session protocol; not refreshed.
- [x] Report written.
- [x] Simplicity: 5 new engine files, as budgeted.

Session evaluation script:
1. [x] Tests pass; sample twice same seed -> identical hashes.
2. [x] Seed changed -> differ, intervals overlap; medians recorded above.
3. [x] Take-up fixed zero -> every median 0, funnel last stage 0.
4. [x] Tiny ceiling -> county medians <= ceiling x 5.
5. [x] Code read (checkers + final reviewer): no parcel loop after histogram building; loops over strata, options, cost bins, point chunks, counties, keys.

Timing table (Alachua sample, 107,934 parcels, 1,000 draws): see NUMBERS. Statewide deferred by user decision.

## DECISIONS

User 2026-10-11: "go" to all 8 lead assumptions; put all in this report; anything changeable in settings so defaults can change later.

Lead assumptions accepted by user (Q1-Q8):
1. Take-up base = feasible units (parcels x units that fit) x annual rate x ramp. `annual_take_up_rate` 0.004 unchanged, unit text fixed. Note: evidence prior was measured on eligible lots.
2. Lags stay years in YAML (ADU 1, missing middle 2, multifamily 3); engine uses months (x 12), fractional split across years, completions after horizon dropped.
3. Draw -> multipliers: cost = hard x (1 + soft) x (1 + margin) over defaults; rent = (1 + premium)/(1 + default premium) x default cap / drawn cap. Approximations (method.md 13): margin on hard+soft only; millage term of cap stays default; interest rate drawn, recorded, not consumed.
4. Veto = expected reduction x (1 - p) per county per draw. Switch `veto_expected_value` true.
5. Ceiling = parcels view `ceiling_units_per_year`, annual, caps permits per year per county (bill and today separately).
6. Real Alachua reported as is (zeros); seed/zero/ceiling checks also on synthetic, illustrative. No default changed.
7. Tornado: each stochastic key to p10/p90, others median, one evaluation per end; sorted by width; top driver widest, None if all 0. 5-yr only.
8. Branch + ff merge after green; CI reproduce on synthetic sample.

Lead rulings (made during session; cost if wrong in brackets):
- 9. Outcome = bill minus today (spec "Compared with current rules"); bill and today levels stored as `bill` and `today` (median, p10, p90) in every `state.json` and `counties.json` row (closeout 113e546; schemas `state-result.schema.json`, `county-result.schema.json`). Effect: a ceiling binding both sides gives outcome 0, but the levels still show what each side builds [was: rework aggregate output field; now done].
- 10/R10b. One option per parcel, largest surplus (residual minus threshold), ties fewer units; switch `option_choice_max_surplus` (false = most units) [one-line revert].
- 11. New keys in YAML, never code (list below).
- 12. `p_profit` vectorized fn for selected county; Session 08 calls it.
- R1 county flags read from deterministic folder. R2 1.0 exact bin edge. R3 `--assumptions` path through run_deterministic (fixtures show 0 feasible at defaults).
- R13 exact feasibility from unique break-even points; bins kept as stored artifact [slower draws if points explode; 648k points = 0.73 s].
- R14 CLI `--out` operator-chosen; API must confine [S08 work].
- R15 reproduce confines input paths, caps draws.
- `no_estimate_county_share` 0.5 (builder choice, lead accepted): county shows no estimate when this share of in-scope parcels is no_estimate.
- Builder printed some real parcel ids and use codes (public NAL roll) to terminal once while timing; nothing written or committed.

NEW S05 SETTINGS (provisional defaults, user to review; UI settings Sessions 10-12; `assumptions/fl-2026q3.yaml` 1.5.0):
- `simulation_draws` 1000, `simulation_seed` 42, `simulation_draws_max` 100000, `simulation_horizon_years` 5, `simulation_counties_per_chunk` 4.
- `histogram_bins` 200 (per axis, log over [0.1, 10]).
- `option_choice_max_surplus` true, `veto_expected_value` true, `no_estimate_county_share` 0.5.
- Outcome metric: run setting (CLI `--metric`, default permits_authorized); assumption values cannot be text.

PROVISIONAL DEFAULTS FROM S04, still open (user to review, keep to final; details `docs/defaults-review.md`):
- opex 0.30, vacancy 0.05 (Terner); demolition 0 (NOT FOUND); parking 6,600 surface / 35,500 structured; review cost 6,942; unit sizes ADU 600 / multi 1,000, bedrooms 1 / 2; fees 50,000 per unit incl. ADU (handbook); break-even clip 0.1 to 10; option bases by use code; units per option; NOT FOUND -> missing inputs switch true; 18 NOT FOUND baseline zoning values; transit class mapping; structured parking switch (apartments, transit yes; others no); NOT FOUND fallbacks coverage 1.0 / stories 1 / parking 0 (used only when `not_found_as_missing_input` is false); existing house 1 story; 1 ADU per lot; residential lot coverage 0.5 estimate (SF, RC, RMF-8); hard cost 200/sqft and margin 0.15 until S06 calibration.

Questions for user (lead best answers, 2026-10-11; open for the user and the team to revise):
1. Take-up prior 0.004 was measured on eligible lots; applied now to feasible units. Keep, or raise for feasible base after Session 06 calibration?
   - Answer: keep 0.004 for now (editable key `annual_take_up_rate`, no default changed). Evidence from the knowledge graph: spec prior 0.2-0.7%/yr of feasible (`prototypes/SPEC_V2.md` Stage 5); light infill LogNormal median 0.4%/yr of eligible lots and by-right multifamily median 1%/yr of feasible units (`research-notes/03-evidence-notes.md`, Recommended priors); California ADU uptake 0.48-0.56%/yr of single-family parcels 2023-25 and SB 9 duplexes about 0.15%/yr of feasible lots (`research-notes/08-california-verified.md`). 0.004 sits inside the feasible-based range, so it stays. Session 06 backtests against Census permits 2015-2025 and may split the rate by option (missing middle evidence lower, multifamily prior higher); flagged for expert review in `docs/defaults-review.md` 12.
2. Outcome bill minus today: OK, or also headline bill level?
   - Answer: keep bill minus today as the headline (spec "Compared with current rules"), and also show the bill level beside it. Done in closeout: `bill` and `today` levels (median, p10, p90) are stored in `state.json` and `counties.json` (ruling 9), so Session 08 screens can show both without a rerun. Example, Alachua sample, permits authorized, 1,000 draws, seed 42, state: today median 0, p90 15.27 in every scenario; fees-benchmark bill median 0, p90 256.6 (outcome p90 200.7).
3. Merge done per Q8. Anything to change before Session 06?
   - Answer: nothing blocks Session 06. Open items stay as listed under NOT DONE (statewide run deferred by user decision, Live Local rules pending, 10-year horizon optional).
- If needed, the user has asked other team members to look at these questions, so the answers can be revised in future sessions. Experts' answer sheet: `docs/defaults-review.md`.

## NEXT

Session 06 (calibration, evidence). Entry point: `make run` -> `workspace/runs/<run_id>/` with `manifest.json`, `state.json`, `counties.json`, `funnel.json`, `run.log`, `deterministic/`; `make reproduce` passes. Library: `b2p.runs.run_simulation(counties, scenarios, out, draws, seed, metric, assumptions=...)`, `b2p.runs.reproduce(manifest_path)`. Read `docs/method.md` sections 11-16 (performance, histograms, draws, simulation, aggregation, run and reproduce). Session 08 reads the same run folder; parcel inspector uses `b2p.simulate.p_profit`.

READY FOR SESSION 06
