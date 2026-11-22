# Session V20 report: beta floor, alpha fit, beta root (B7f + B7b, ARCH-13)

This report records session V20 work package by work package. V20 builds the beta floor e0 (WP1, B7f), the moment-histogram alpha fit (WP2, ARCH-13) and the beta root with the count dispersion (WP3, B7b). Session V20 wrote it; it grows after each WP.

Branch v3/V20, base 87cfeef (main with V19 merged cd179cb). Worktree and scratch per the lead's GO message (2026-11-15). No checker is spawned in this session (prompt rule); the project lead checks each WP.

## WP1 BUILT (B7f: beta floor e0, TL13 registration, sha)

### DONE

Files:
- `engine/b2p/fit.py` (new): the exact alpha fit and the beta floor.
  - `shock_nodes(sd, nodes=16)`: Gauss-Hermite nodes and weights (sum 1) of the normal shock; sd 0 is one node at 0.
  - `picked` / `picked_at`: the max-g pick per atom and draw (ties to the first slot, as `methods.max_g`), from `hazard.margins`; the pick does not depend on alpha or beta, so it is computed once per fit.
  - `fit_alpha(picked, beta, target, sd)`: per draw, county and class, solves "mean over the shock of sum P x units = target" (D-1.3) exactly. Bracketed safeguarded Newton; the bracket [logit(T/W) - M, logit(T/W) + M] is exact (M = max |beta g| + max |shock node| + 1). A zero target gives alpha = -inf; a target with no computable option, or at or above the units at stake, gives NaN and is listed `unfit` (never fitted; covers the missing_inputs rows).
  - `annual_units`, `five_year_units`: the D-1.3 fit sum and the D-1.1 five-year units (shock held over the five years, FI-8), per draw, county and class.
  - `elasticity`: e(beta) = d ln(five-year units) / d ln(capacity), finite difference over the +10% change (D-1.4), alpha refitted at beta on the base atoms. Flow numerator, or stock with h0 (ln(h0 + units)).
  - `floor`: e0 at beta = 0 with alpha refitted at 0 (D-1.39 a), split into the capacity-bound channel (base pick held, its units read at +10%) and the option-switch channel (the rest); per-class flow elasticities; unfit cells listed.
  - `beta_cap` = 10 / sd(g) (D-1.39 b, G256); `grid` (33 points, FI-25); `bounds`: e on the 33-point grid over [0, beta_cap], beta_max = the first grid beta whose e reaches 2 x the sweep top, else beta_cap with e_max kept; the 33-point grid on [0, beta_max] and its monotone flag (D-1.39 c).
  - `solve` / `sweep`: below e0 beta = 0 with the floor label; above the largest grid e, beta = beta_max (beta_cap when not reached) with the ceiling label; else the smallest root (brentq inside the first grid crossing, so a non-monotone e uses the smallest root, D-1.39 c). beta is never negative. Floor share, ceiling share, the headline caveat when the floor share exceeds phi = 0.5, and the cannot_say line (D-1.39 d, G258). Label texts are D-1.39's words with the values filled in.
  - Only the registered option rule is fitted: `max_g@1.0.0`; any other id is refused (A2-M6 alpha and e0 per method id; A2-e n/a).
- `engine/b2p/protocol.py` (new): `check` refuses `validation/protocol.yaml` when its sha256 differs from the registered `validation/protocol.sha256`; `register_e0` writes a measured e0 (with channels, per class, numerator, change, shock sd, units, unfit cells, fit years, atom set) for a methods_default id, once (a second write is refused), and re-registers the sha.
- `validation/protocol.yaml`: three sections added, V17's untouched (byte-identical above):
  - `thresholds`: every TL13 value as approved (STATUS TL13, 2026-11-15), each `estimate` with its design row: meaningful effect 1% and 10 homes; beta_max factor 2; beta_cap 10 / sd(g) with its formula; grid 33 points on [0, beta_cap] and [0, beta_max]; capacity change 0.10; phi 0.5; coverage tier cuts 0.80 / 0.20; r_dev 0.5-1.0 per class, ADU 0-1.0; static grid cap 25 MB; recent-build window 2 years; s_exist lag 1 with 2, 3 sensitivity; ADU under redevelopment (1 - P_r)^5; the DM4 N7 values; OA-1 (keep FI-7, widened band in the drill only).
  - `beta_source`: case "c: estimate sweep" over the cases (c) and (d) only (A2-M1); a test ties it to `evidence.screen_reforms`.
  - `beta_floor`: keyed by `max_g@1.0.0`, status NOT FOUND (not measured, reason below), e0 null. No beta sweep is registered (D-1.4 c, D-1.39 a: the sweep comes after e0).
- `validation/protocol.sha256` (new): `13485f6a39c086f3f3cd35648810d3ce32d2fd0ac6eeea793d79270a61143065  protocol.yaml`. The sha covers the whole file, so dims, methods_default (A2-M4 a), the thresholds and the e0 slot are inside it. This is the pre-e0 sha; it changes once when e0 is written.
- Tests (written first, red on import, then green): `engine/tests/test_fit_floor.py` (25), `engine/tests/test_preregistration.py` (14 incl. parametrised); `engine/tests/test_protocol.py` section test updated to the V17 sections plus V20's three.

Gate items of the fence for WP1 (synthetic atoms):
- planted e < e0 gives beta 0 and the floor label, never negative: `test_a_planted_value_below_e0_gives_beta_zero_and_the_floor_label`, `test_beta_is_never_negative`.
- planted saturating e(beta) stops at beta_cap with the ceiling label and a finite grid: `test_a_saturating_elasticity_stops_at_beta_cap_with_the_ceiling`.
- floor share > phi puts the caveat in the headline line, <= phi does not: `test_floor_share_caveat_above_phi_only`.
- planted e > e0 recovered within 1e-6: `test_planted_beta_is_recovered_within_1e_6` (planted 0.7).
- e0 present in protocol.yaml and inside the sha: `test_register_e0_writes_e0_inside_the_sha` (tmp copy), `test_any_edit_breaks_the_sha` (dims, methods_default, a threshold), `test_the_registered_sha_is_the_sha_of_the_whole_file`.
- alpha reproduces the target per draw, county and class at 1e-12 relative, beta 0 and 1.7, shock sd 0 and 0.5: `test_alpha_fit_reproduces_the_target_per_draw_county_and_class`.
- the fit's five-year units equal `hazard.evaluate` (no ceiling, no settle) at 1e-13: `test_five_year_units_match_the_hazard_evaluator`.
- no fit on missing_inputs rows: `test_a_cell_with_a_target_but_no_computable_option_is_unfit_not_fitted`, `test_no_computable_option_anywhere_is_refused`.

### NOT DONE

- Real e0 (Alachua). Not measurable now, for two reasons. (1) Every real Alachua atom has 0 valid redevelopment option slots (session-V18.md item 3; lead GO note: only the ADU option is computable until V11d). The ADU class is outside the BPS sum (D-1.41), so there is no today-units sum to fit or to differentiate. (2) No code yet builds fit-year (2015-2019) vintage atoms (D-1.38) as a base / +10% capacity pair. So `beta_floor.max_g@1.0.0` stays NOT FOUND and no beta sweep is registered. This limits every V20 fit: on Alachua today, alpha, e0, beta_max and the root can be run only on synthetic atoms. CARRYOVER -> decided by the lead (question Q1).
- WP2 and WP3: not started (wait for GO WP2).

### BUGS

- STEP 0 first run: 2 failures (`engine/tests/test_treehash.py::test_package_accessor_is_computed_once_and_matches_the_source`, `api/tests/test_runs.py::test_a_run_job_in_a_child_process_gives_the_same_run_and_steps_as_in_process`). Cause: I added engine files while `make test` ran, so the cached package tree hash and the live one differed. Not a code bug: both files pass alone after the edits (72 passed). The clean re-run is under CHECKS.
- `engine/b2p/protocol.py` first read the file with `yaml.safe_load`, which `engine/tests/test_yaml_guarded_sites.py::test_no_production_file_loads_yaml_outside_b2p_rules` refuses (every production YAML read goes through the guarded `b2p.rules` loader). Found by the 11:17 `make test lint` run (1 failed, 5942 passed). Fix: `protocol.register_e0` reads through `b2p.rules.parse_yaml`; the guard test passes.
- Test fixture, found while building: my first fixture moved a 4-unit option to 5 units at +10%, which crosses into the 5+ class; with no 5+ fit-year target that class has alpha = -inf, so those units vanished and e0 came out negative (-0.41). Fixed the fixture (3 -> 4 units stays in class 3-4, 6 -> 7 stays in 5+). The model behaviour itself is question Q3.

### BENCH

No engine run path changed (hazard.py, simulate.py and the run pipeline are untouched; `fit.py` is new and is called by nothing on the run path yet), so `make bench` stages are not affected. Builder timings, synthetic (`pair(seed=5, lots=20000)`, 64 draws, 1 county), this Mac shared, load 2.84-3.13, NOT JUDGED:

| step | wall |
|---|---|
| fit_alpha, 20,000 atoms x 64 draws, sd 0 | 0.298 s (10 Newton iterations) |
| fit_alpha, same, sd 0.4, 16 nodes | 1.675 s (14 iterations) |
| floor (one fit + 3 unit sums), sd 0.4 | 2.32 s |
| bounds (33 + 33 grid e values, each with its own alpha fit), sd 0.4 | 46.75 s |
| one root (brentq on exact e) | 9.89 s |

This is the dense exact path, the oracle the WP2 moment-histogram fit (ARCH-13, budget before ~6.5 h -> after ~0.5 h per fit-year, `estimate`) is checked against.

### NUMBERS

All synthetic: the timing case above gave e0 = 2.313002 (capacity-bound 1.125815, option switch 1.187187), beta = 0.980468 for a sweep value 1.5 x e0; these are fixture numbers, not Alachua values. No real number was measured in WP1.

### CHECKS

- STATUS: TL13 (row 389), OA-1 and A2-e (same row), §4 item 15 (row 386 "V19 dated rule files (D-4.11)"), V19 MERGED (row 390); V18, V15, V07 merged per the lead's GO message.
- STEP 0 (first run, 11:05 EST, scratch exports): `2 failed, 5902 passed, 18 skipped` (mid-run edit, see BUGS); the two pass alone: `72 passed, 1 warning in 47.31s`.
- WP1 end `make test lint` (scratch exports, 11:26-11:36 EST, load 2.8, no edits during the run): pytest `5943 passed, 18 skipped, 2 warnings in 505.21s`; app `Test Files  57 passed (57)`, `Tests  765 passed | 20 skipped (785)`; e2e `158 passed (53.1s)`; ruff `All checks passed!`, `529 files already formatted`; mypy `Success: no issues found in 121 source files`; `lint-hex: ok`; EXIT 0.

### FOR THE TEAM LEAD

Each question has my recommendation; the lead decides (STATUS "Lead decides team-lead questions").

- Q1 (real e0 and fit-year atoms). Who builds the fit-year (2015-2019) vintage atom pair (base and +10% capacity) from the V15 origin sets, and when is real e0 measured? Recommend: WP2 of this session builds the pair path and runs it on Alachua, measuring whatever is computable and labelling every missing_inputs cell unfit; real e0 is registered (and then the sweep) after V11d lands, as a short follow-up, before any sealed read. Until then `beta_floor` stays NOT FOUND.
- Q2 (what "+10% allowed capacity" scales). Recommend: the per-lot unit cap, the density limit and the building volume limit (stories x coverage) each x 1.1; the option's own maximum (its definition) unchanged. Design choice, `estimate`.
- Q3 (class crossing). A capacity gain can move an option into a BPS class whose fit-year target is 0 (alpha = -inf), so those units add nothing and a class elasticity can be negative. Recommend: keep (alpha per class is D-1.3's model) and list zero-target and unfit cells beside e0; option (b), keep the base class's alpha for the moved option, needs a design change.
- Q4 (shock sd). The fit takes the shock sd as an input; the county, region and state shocks of D-1.23 are NOT FOUND (protocol `axes.shock`). Recommend: WP3 estimates the shock sd from the fit-year county-year residuals (labelled), and e0 is registered at that sd; until then fits run at sd 0, labelled.
- Q5 (e over draws). e(beta) uses the log of the draw-mean units, summed over counties and classes (design choice, `estimate`). The alternative is the mean of per-draw log ratios. Recommend keep.
- Q6 (channel split order). Capacity-bound first (base pick held), option switch = the rest (design choice, `estimate`). Recommend keep.
- Q7 (W1-12 fit inputs). ACS 2018-2020, H.15 and NFIP are fit-year atom inputs, so they belong to Q1's pair path. Licence rows: H.15 public domain (Fed disclaimer, V15 item 5), nfip-policies permissive (STATUS "V14b lead rulings"); ACS via the Census API, Alachua only, small. Recommend fetching them in WP2 through Guard, each under 100 MB.
- Q8 (sha). The registered sha now is `13485f6a39c086f3f3cd35648810d3ce32d2fd0ac6eeea793d79270a61143065` (pre-e0). The team lead confirms the final sha (after e0 and the sweep) before any sealed read.

### NEXT

- Lead: check WP1 (hostile inputs: target above units at stake, all slots invalid, a non-monotone planted grid, an edited protocol file), answer Q1-Q8, then GO WP2.
- WP2 (ARCH-13 fit): moment histograms (sum u, u g, u g^2 per bin) with per-cell error bound and exact fallback per cell, exact Newton check on the first 64 Sobol draws, shock nodes 16 vs 64, against `fit.fit_alpha` as the dense oracle (planted 1e-6).

WP1 BUILT

## WP1 fix 1 (lead check FAIL aae6d3e, ROOT/worktrees/V20-scratch/check-WP1.md)

### BUGS (found -> cause -> fix -> test)
- Crash in `fit.floor` with "math domain error" when a class empties at +10% (every 3-4 pick switches to 5+). Cause: the per-class loop guarded today's units (c0 > 0) but not the +10% units (c1 = 0), so it took math.log(0). Fix: a class with units today and none at +10% gets the class elasticity -inf (CLASS_EMPTIED) and its name in the new `Floor.emptied` list; the total e0 is unaffected because it sums all classes. `protocol.register_e0` writes it as the text "class emptied" plus `emptied_classes`. A total that vanishes (every unit gone at +10%) is refused by name ("every unit vanishes"), not a log error. Tests: `test_a_class_that_empties_at_plus_10_percent_is_named_not_a_crash` (the lead's planted case), `test_every_unit_vanishing_at_plus_10_percent_is_refused_by_name`, `test_an_emptied_class_is_written_by_name`.
- Test gap: no test planted sd(g) = 0. While writing the test I also found the guard did not fire on a constant g: reading g through floating point gave an sd of rounding size, above 0, so beta_cap came out huge. Fix: an sd at or below SD_ROUNDING = 1e-12 x max(1, |g|) counts as 0 and is refused. Test: `test_sd_of_g_zero_is_refused` (red before the fix: "DID NOT RAISE").

### LOWs fixed
- Convergence flag: `AlphaFit.unconverged` (county, class) marks cells whose root neither met FIT_RTOL nor collapsed its bracket within the iteration cap. Every elasticity and e0 refuses an unconverged fit, naming the cells. Test: `test_alpha_fit_flags_cells_that_did_not_converge` (iteration cap 1 by monkeypatch).
- beta_max at grid[1]: when e0 already reaches 2 x the sweep top, `Bounds.note` = BETA_MAX_AT_E0 says beta_max is the first positive grid point and every sweep value is at or below the floor. Test: `test_beta_max_at_the_first_grid_point_when_e0_reaches_the_target_is_labelled`.
- beta_source in the methods.py registry: NOT registered there, for this reason. A registry slot enters `methods.default_methods()`, which feeds the run hash (A2-M2 methods field) and the V30 headline default-methods lock. A new slot would change every run id and every golden hash with no model change. It would also put a non-callable "method" into the conformance suite (A2-M7). A2-M1 asks only for a label over cases (c) and (d), with "no new math, no new figure". So the label lives in `validation/protocol.yaml` `beta_source`, inside the registered sha, and a test ties it to `evidence.screen_reforms`. The lead may override and ask for a registry slot: that costs a run-id change across the golden tests.

### Lead decisions applied (STATUS, delegated 2026-11-15)
Q1-Q8 as recommended. Q1: WP2 builds the fit-year atom pair; e0 is registered only after V11d is MERGED, never on the ADU-only store. Q2: +10% scales cap, density and volume, not the option maximum. Q3 keep, cells listed. Q4: WP3 estimates the shock sd; sd 0 is labelled until then. Q5, Q6 keep. Q7: W1-12 inputs are fetched in WP2 after the V15 licence rows, asking before any download over 100 MB. Q8: the lead confirms the final sha before the sealed read.

### PERF plan (bounds 46.8 s, root 9.9 s on 20,000 atoms x 64 draws; target < 2 s each, outputs identical)
cProfile of one e(0.7) at sd 0.4, 16 nodes: 1.13 s, of which `fit_alpha` takes 0.70 s (62%; logistic over atoms x draws x 16 nodes per Newton step) and three `five_year_units` take 0.43 s. bounds is 66 such calls, a root about 9. Plan, in WP2, because WP2's moment histograms are the main lever:
1. Moment histograms (ARCH-13): per cell and draw, sum u, u g and u g^2 per g bin, plus the exact fallback for cells over their error bound. The fit and the unit sums then cost per bin, not per atom (expected 50-100x fewer terms at 20,000 atoms).
2. Warm start: each grid beta starts its Newton root from the previous beta's alpha (2-3 steps instead of 8-14).
3. bounds and the root skip the capacity-bound unit sum (`same`); only `floor` needs it (one third of the unit work).
4. In-place logistic per node (no temporaries), and the node loop fused into the cell sums.
Gate check: the outputs equal the dense exact path (fit.fit_alpha as oracle) at 1e-12 on the WP1 fixtures; timings on the same 20,000 x 64 case. If WP2 cannot reach < 2 s, a perf WP runs before the gate.

### CHECKS (fix 1)
- `make test lint` (scratch exports): 11:45-11:55 EST, load 2.6-3.4, no edits during the run: pytest `5949 passed, 18 skipped, 2 warnings in 508.50s`; app `Test Files  57 passed (57)`, `Tests  765 passed | 20 skipped (785)`; e2e `158 passed (52.0s)`; ruff `All checks passed!`, `529 files already formatted`; mypy `Success: no issues found in 121 source files`; `lint-hex: ok`; EXIT 0. protocol.yaml unchanged (sha 13485f6a...1143065 still registered).

WP1 BUILT (fix 1)

## WP2 part 1 (ARCH-13 moment-histogram fit and PERF plan), commit 1140d08

GO WP2 (lead, 2026-11-15) after WP1 fix check PASS 021e1a2.

### DONE
- `engine/b2p/fit.py` (extended):
  - `moments(picked, counties, bins)` / `bin_of`: per draw, county and class, the picked g on a uniform grid over the draw's g range; per nonzero bin sum w, weighted mean, d2 = sum w (g - mean)^2, a3 = sum w |g - mean|^3 and the g range. Built once per pick (moments do not depend on alpha or beta).
  - `fit_alpha_hist`: the second-order fit around each bin mean (the first-order term is 0 there), f = sum W s(x) + 1/2 beta^2 d2 s''(x), with the exact remainder bound beta^3 a3 / 6 x max s' on the bin's range (|s'''| <= s' for the logistic). At beta = 0 it is exact.
  - `five_year_units_hist`: the same for the five-year transform F = 1 - (1 - s)^5, with |F'''| <= K3 s', K3 = 5.0000000 x (1 + 1e-9) computed from the polynomial (max of |d/ds 5 s (1-s)^5 (1-6s)| on [0, 1]).
  - `fit_alpha_fast`: histogram root (warm start), cells over HIST_RTOL = 1e-6 x target refit on finer bins (HIST_LEVELS 128, 1024, 8192, each built only when reached and only for the failing cells), then on their exact atoms; the exact check of the first CHECK_DRAWS = 64 draws (a bound that fails there sends every cell to the exact fit); `polish=True` (every reported fit) solves every cell exactly from the histogram root.
  - `fit_alpha(init=, solve=)`: warm start, and an exact solve that reads only the atoms of the cells being solved.
  - `_Pair`: warm-start cache of alphas by beta; `e` exact (no capacity-bound sum: only `floor` needs it), `e_hist` with a first-order error bound.
  - `bounds(fast=True)`: grid points on the moments (GRID_RTOL = 1e-4 per cell, GRID_CHECK_DRAWS = 8), every point whose bound could change a decision (the beta_max hit, a monotonicity step) recomputed exactly, `Bounds.e_bound` published; e0 at beta 0 on the moments (exact there). `fast=False` keeps the WP1 dense path.
  - Root: brentq on the histogram e, then Newton steps on the exact e with the histogram slope until |e(beta) - e*| <= 1e-13; a polish that leaves the bracket falls back to brentq on the exact e.
- Tests first (red: 15 failed on import), then green: `engine/tests/test_fit_hist.py` (15): moments vs atoms; beta 0 exact; bound covers the exact error at beta 0.5, 3, 12; planted alpha recovered within 1e-6 (ARCH-13); fast fit = dense fit (units at 1e-12, alpha at 1e-9) at beta 0, 1.5, 12; over-tolerance cells exact at 1e-12; a lying bound (planted 0) caught by the 64-draw check and refit exactly; 16 vs 64 nodes; histogram units within their bound; fast bounds = dense bounds (e0, beta_cap, beta_max, reached, monotone equal; grid within e_bound; root within 1e-10 of the dense root and within 1e-6 of the planted 0.7); fast root polished to |e - e*| <= 1e-12.

### NUMBERS (synthetic fixtures; builder timings, Mac shared, NOT judged)
- 16 vs 64 shock nodes, max relative difference of five-year units: 4.7e-16 at sd 0.2, 2.9e-15 at sd 0.5, 1.3e-8 at sd 1.0 (NODES_RTOL = 1e-7 asserted for sd <= 1).
- Histogram bound at beta_cap (9.9 to 39.5 on the 20,000-lot fixture), max relative: 128 bins 2.2e-6 to 1.1e-4; 1024 bins 3.8e-9 to 1.9e-7; 8192 bins 4.3e-12 to 1.9e-10. Bins: 13,888 / 108,224 / 617,216 vs 1,280,000 atom-draws.
- Exact check at beta 0: bin sums vs atom sums differ by 2.8e-13 relative (summation order), so the check allows SUM_RTOL = 1e-12.

### BENCH (PERF plan; case `pair(seed=5, lots=20000)`, 64 draws, sd 0.4, 16 nodes, sweep top 3 x e0)
| step | WP1 dense | WP2 fast | load |
|---|---|---|---|
| bounds | 46.75 s | 1.94-1.96 s (3 runs) | 2.4-3.2 |
| one root | 9.89 s | 1.43-1.45 s (3 runs) | 2.4-3.2 |
Same outputs: root 0.9804682233965356 (dense 0.9804682233965347, difference 9e-16), monotone and reached equal, e_bound 2.96e-3 (grid only; no decision fell inside it). When the sweep top is reached, the second 33-point grid on [0, beta_max] doubles the bounds time (not measured on this case). Not judged; the judged bench runs at the gate.

### NOT DONE (WP2 part 2)
- Fit-year atom pair (Q1) and W1-12 inputs (ACS 2018-2020, H.15, NFIP): not started. Context reached the session checkpoint; part 2 continues after a compact (or in a fresh session) with this report as the anchor.
- Design note for part 2 (for the lead): the run pipeline builds the envelope from the assumption set, and the rules ops have no "scale today's value". Two ways to make the +10% side: (a) an envelope `capacity_scale` setting (cap, density, volume x 1.1 before the floor; 1.0 byte-identical) passed to a fit-year run, with `run_atoms(group=False)` on the base and +10% runs, paired lot by lot; (b) a new rules op `scale` and a generated "+10% capacity" scenario, so one run gives both sides (today = base, bill = +10%). Recommend (a): no rules-schema change, no run-hash change at 1.0.

### CHECKS (WP2 part 1)
- `make test lint` (scratch exports, 12:14-12:24 EST, no edits during the run): pytest `5964 passed, 18 skipped, 2 warnings in 507.62s`; app `Test Files  57 passed (57)`, `Tests  765 passed | 20 skipped (785)`; e2e `158 passed (53.8s)`; ruff `All checks passed!`, `530 files already formatted`; mypy `Success: no issues found in 121 source files`; `lint-hex: ok`; EXIT 0. protocol.yaml unchanged; no e0 registered, no sealed read.

WP2 part 1 BUILT (part 2: atom pair and W1-12 inputs, after a compact)

## WP2 part 1 fix 1 (lead check FAIL 1140d08, ROOT/worktrees/V20-scratch/check-WP2a.md)

Plan (written first, as the anchor):
1. Root interval and ceiling from exact e: Bounds keeps each grid point's bound (`grid_bound`). The fast `_root` scans the grid in order. A point whose histogram e is certainly below the target (e_hist + bound < e*) is skipped; an uncertain point is computed exactly. The first point at or above e* is the dense first crossing; its left neighbour is made exact, then brentq runs on the exact e. The ceiling label is set only when no exact crossing exists, and its e_max is the exact max over every point that could be the max.
2. Polish stops on beta: Newton on the exact e until |d beta| <= 4 eps x max(1, |beta|), with a bisect fallback, so the root matches dense brentq precision.
3. Bound-tightness tests: a planted one-bin tail case where the third-order term dominates (bound / true error in [1, 1.5] for the fit and the five-year units; kills factor 0.5 and K3 1.0 / 4.0); K3 pinned against a fine grid; HIST_RTOL pinned (a cell with level-0 bound between 1e-6 and 1e-2 relative must not stay on the histogram).
4. LOW: negative beta refused in the histogram fit.

### DONE (fix 1)
- Bug 1 (wrong interval, crash, flipped ceiling label). Cause: `_root` picked the crossing interval from histogram e, and `solve` decided the ceiling from the histogram grid max. A target lying between the histogram and the exact e at a grid point therefore landed in an interval with no exact bracket. Fix: `Bounds.search_bound` / `grid_bound` keep each point's bound. `_crossing` scans the grid in order, skips a point only when it is certainly below (e_hist + bound < e*) and computes uncertain points exactly, so its index equals the dense first crossing. The bracket is exact by construction: the left point is certainly or exactly below, the right one certainly or exactly at or above. The ceiling is set only when no exact crossing exists, and its label's e_max is `_exact_max` (the exact max over every point that could be the max). Tests: `test_a_value_between_histogram_and_exact_e_gives_the_dense_root` (every grid point where the histogram and exact e differ, target at their midpoint), `test_ceiling_is_decided_on_the_exact_e` (targets 1e-12 either side of the exact top).
- Bug 2 (polish precision). The polish is a safeguarded Newton on the exact e. The bracket is kept by the sign of the exact residual, and the loop stops on beta (|step| <= 4 eps max(1, |beta|)) or when the residual is at the noise floor of the exact e (4 ulp of e*). Measured on the flattest interval (slope 4.5e-4): the exact e repeats only to about 10 ulp (4.4e-15 vs 1.3e-15 at the dense root), so beta is defined only to about 1e-11 there. Both roots solve e(beta) = e* to that floor; the test asserts this and bounds |beta_fast - beta_dense| by 8 floor / slope + 2e-14 beta (`test_root_precision_is_on_beta_where_e_is_flat`). On the timing case the root is 0.9804682233965704 vs dense 0.9804682233965347 (3.6e-14 relative, inside that band).
- Bug 3 (test gaps). `test_the_fit_bound_is_tight_on_a_planted_tail_bin` and `test_the_five_year_bound_is_tight_on_a_planted_tail_bin`: one bin, 1,000 lots at g 0 and 1 at g 1, alpha -14, beta 0.1, where the third-order term dominates, so bound / true error must lie in [1, 1.5]. `test_k3_is_the_max_of_the_five_year_third_derivative_factor` (exact polynomial derivative, max 5 at s = 0). `test_hist_rtol_keeps_only_cells_within_1e_6`: a planted level-0 bound between 1e-6 and 1e-2; every such cell leaves the histogram. Mutants, one process each: K3 = 4.0 KILLED, K3 = 1.0 KILLED, HIST_RTOL = 1e-2 KILLED, bound x 0.5 KILLED, `_make_exact` no-op KILLED.
- LOW: `fit_alpha_hist` refuses a negative or non-finite beta (`test_negative_beta_is_refused_by_the_histogram_fit`). New public `annual_units_hist` (fit sum on moments with its bound).
- Speed, not a bug: the exact logistic is one exp per element times a per-node constant (`_logistic_nodes`, the same function as expit to rounding), on the exact and histogram paths alike; the root's histogram e uses HIST_RTOL.
- Order note: for bugs 1 and 2 the code went in before the new tests; each new test was then checked against the mutant of its fix (KILLED above).

### BENCH (fix 1; same case; builder timing, load 2.2-2.4, NOT judged)
bounds 1.71-1.75 s, root 1.96 s (before fix 1: 1.94-1.98 s and 1.43-1.45 s; the root now needs 3 exact e evaluations to reach dense precision, 0.52-0.63 s each).

### CHECKS (fix 1)
- `make test lint` (scratch exports, 13:39-13:49 EST, no edits during the run): pytest `5972 passed, 18 skipped, 2 warnings in 506.29s`; app `Test Files  57 passed (57)`, `Tests  765 passed | 20 skipped (785)`; e2e `158 passed (53.6s)`; ruff `All checks passed!`, `530 files already formatted`; mypy `Success: no issues found in 121 source files`; `lint-hex: ok`; EXIT 0. No e0 registered, no sealed read.

WP2 part 1 BUILT (fix 1)

## WP2 part 1 fix 2

### DONE (fix 2)
1. Fit bound pinned. New test `test_the_bound_the_fit_uses_is_tight_on_a_planted_tail_bin` checks the `fit_alpha_hist` bound against the exact error on a planted tail bin. The x0.5 mutant at the bound line (fit.py:556, applied with sed) now fails that test: KILLED.
2. Ceiling test fails before the fix. New fixtures `HIST_TOPS = [(13, 0.3), (15, 0.0)]`. On 1140d08 (scratch copy, pre_ceiling.py) the old code labels ceiling where dense finds a crossing: betas 27.39 vs 6.48 and 29.5516 vs 29.5511. On this commit the labels and betas match dense.
3. Oracle unchanged. The exact functions (`annual_units`, `five_year_units`, the `fit_alpha` evaluate) are back on `expit` with `df += wk*pk*(1.0-pk)`, byte-identical to 021e1a2. `_Pair(dense=True)` routes `elasticity`, `floor` and `bounds(fast=False)` through plain `fit_alpha`. Compare against 021e1a2: 24 + 20 checks, 0 differences. Histogram paths keep `_logistic_nodes` (one exp per element).
4. `solve` no longer mutates its input. It calls `refine(b, values)`, which returns picks and a new `Bounds` with copied arrays. A test checks the input arrays are unchanged.
5. Extra (found in this fix): a warm start taken from call history made repeated solves differ by 7.8e-13, so same inputs did not give the same bytes (A2-M7 check 5). `_init` now returns None. Only the explicit grid-loop init (previous grid point's alpha) is used. Decisions in `bounds(fast=True)` read the dense oracle e (`dataclasses.replace(pr, dense=True, cache={})`); only the root polish iterates on the fast exact e. An e0 tie is recomputed with dense e. Same-bytes test added.

### BENCH (fix 2)
Builder timing, not judged, shared Mac, `uptime` load about 2.5. 20k x 64, sd 0.4: bounds 1.97-1.98 s, root 2.01 s (fix 1: 1.71-1.75 s and 1.96 s; WP1 dense: 46.75 s and 9.89 s). The root sits at the 2 s line because the exact polish now starts cold, for reproducibility. A judged run in a quiet window decides.

### CHECKS (fix 2)
- `make test lint` (scratch exports, 14:01-14:11 EST, no edits during the run): pytest `5976 passed, 18 skipped, 2 warnings in 513.57s`; app `Test Files  57 passed (57)`, `Tests  765 passed | 20 skipped (785)`; e2e `158 passed (54.2s)`; ruff `All checks passed!`, `530 files already formatted`; mypy `Success: no issues found in 121 source files`; `lint-hex: ok`; EXIT 0. protocol.yaml unchanged (sha 13485f6a...). No e0 registered, no sealed read.

WP2 part 1 BUILT (fix 2)

## WP2 part 2 plan (anchor, written before the build)

GO WP2 part 2 (lead, 2026-11-15): option (a) envelope capacity_scale, the lot-by-lot pair, the W1-12 inputs. No e0 registration, no sealed read (both wait for V11d MERGED).

1. capacity_scale (STATUS "V20 WP2 design (a)"). `EnvelopeSettings.capacity_scale` (default 1.0, finite and positive) multiplies the per-lot cap, the density limit and the building volume before `_floor`. It never touches the option range (`max_units`, `min_units`) or the ADU (Q2). At 1.0 no product is taken, so the bytes are the same; `pipeline._envelope_json` leaves the field out of the run identity at 1.0, so every earlier run hash is unchanged.
2. Pair. `AtomSet.lot` (ungrouped atoms only) gives each atom its lot. `fit.capacity_pair(base_run, plus_run)` checks that the scales are 1 and above 1 and that the inputs and other settings agree (run.json counties, assumptions, scenarios, baseline, parcels, settings). It reads `run_atoms(group=False)` on both runs, checks lots and row keys, and puts the plus atoms in base order (`lot_alignment`).
3. W1-12 inputs (D-1.38 origins 2020 to 2025; vintage_build NOT_DONE today):
   - ACS 2018-2020 B25031/B25111: the table-based summary files answer 404 (V15). V15 lead ruling (7) says Census API, Alachua only. Licence: the census-vintages entry (rents-acs text), plus the Census Data API notice, which then binds word for word.
   - NFIP policies in force at t-1: the nfip-policies query (V14b window rule) with as-of day (t-1)-12-31 per origin. Licence permissive (V14b lead ruling).
   - H.15 bank prime at t-1: the licence is not reviewed (V15 ruling 5, V19 routed it to V20). Open the Federal Reserve Board terms page and propose a licence row; the lead confirms before the fetch.
   - Each download is a few hundred kB at most. I ask the lead before any single download over 100 MB.
4. Tests first, then `make test lint`, then "WP2 BUILT" with evidence, commit, stop.

## WP2 part 2

### DONE (part 2)
1. capacity_scale (option (a), STATUS "V20 WP2 design (a)"). `EnvelopeSettings.capacity_scale` (default 1.0, finite and positive, engine/b2p/envelope.py) multiplies the per-lot cap, the density limit and the building volume before `_floor`. It never touches the option range or the ADU (Q2). At 1.0 no product is taken, and `pipeline._envelope_json` leaves the field out of the run identity. Tests (engine/tests/test_capacity_pair.py):
   - scale 1.0 gives byte-identical units and limits on 500 random lots;
   - the scale 1.0 run reuses the default run's folder (same run id) and run.json has no capacity_scale;
   - a 1.1 run is its own run and records 1.1;
   - each binding limit goes 10 to 11;
   - option max and minimum are unchanged;
   - ADU is unchanged.

   Mutants: dropping the scale on cap, density or volume, and scaling the option max, are all KILLED. The option-max test first let its mutant survive (4 x 1.1 floors to 4); the fixture now uses max 10.
2. Pair. `AtomSet.lot` holds the lot of each ungrouped atom (atoms.py `atom_order`, the same stable order as keyed_atoms). `fit.capacity_pair(base_run, plus_run)`:
   - refuses scales other than 1 and above 1;
   - refuses differing run.json inputs (counties, assumptions, scenarios, baseline, parcels) or settings beyond capacity_scale;
   - reads `run_atoms(group=False)` on both runs, checks lots and row keys, and puts the plus atoms in base order (`lot_alignment`, refuses non-matching lot sets).

   On the synthetic sample, more capacity never drops a slot or a unit, and the floor refuses a base run with no computable option ("no atom has a computable option"), as on Alachua before V11d. No e0 registered, no sealed read.
3. W1-12 inputs (lead rows "V20 W1-12 licences" and "V20 ACS 2018-2020 (A2)"). Two new layers, both permissive with lead-confirmed licence rows (manifests `_V20_ROWS`):
   - fit-vintages: H.15 prime, November t-1 (DDP Monthly Averages package of H15/H15/RIFSPBLP_N.M), and NFIP policies in force at December 31 of t-1. It uses the nfip-policies query unsorted, in one page, with a 240 s timeout: the id sort of a past window hit the server's 60 s limit (HTTP 503); unsorted, 2,781 rows came back in 83 s. A full page is refused.
   - census-seq-vintages: ACS 2018 to 2020 B25031 and B25111 from the keyless sequence-based summary files. Per year it reads the lookup (2020 renumbers the sequences: 0118 and 0123), the geography file (Alachua LOGRECNO) and two zips. It keeps only the Alachua row, deletes the raw files, and records each raw file's sha256. The keyless Census API route is gone (302 to missing_key.html); no key was created or handled.
   - `vintage.census_for_origin` reads an ACS vintage from census-seq-vintages only when census-vintages lacks it, and refuses one in both. vintage_build reads both layers plus fit-vintages, and the fixed NOT_DONE list is gone.
4. Builder choice for the lead (`estimate`): an NFIP row with a negative policyCost or policyCount is left out of a fit-vintages window and counted (`<group>_negative_rows`). 1 of 2,781 rows in the 2019 window (cost -225). nfip_stats still refuses such rows, and nfip-policies is unchanged.

### EVIDENCE (part 2, scratch store, real fetches 2026-11-15)
- fit-vintages: 12 entries, as-of 2026-11-15 (fetch date). Prime 2019 to 2024: 4.75, 3.25, 3.25, 6.95, 8.50, 7.81 percent.
- NFIP single-family per unit, 2019 to 2024: 654.70, 687.77, 727.03, 689.94, 717.14, 767.77 USD. Rows 2418, 2265, 2267, 1987, 1967, 1965.
- NFIP multi-unit: NOT FOUND in 2019 and 2020 (no policy of the group). 2021 to 2024: 15, 231, 478, 464 units.
- census-seq-vintages: 6 entries. B25031_E001 (median gross rent) 958, 983, 1004 for 2018 to 2020. As-of 2019-11-27, 2020-11-03, 2022-03-17.
- `verify_lock() == []`. No raw file left in data/tmp (only the earlier parcels-fgio-fids.npz).
- vintage_build origins 2020 to 2025: `missing_inputs` is [] for every origin (was H.15, NFIP and ACS 2018 to 2020). Every label is pseudo-out-of-sample, naming the H.15 and NFIP entries as later inputs; origin 2022 also names the ACS 2020 files (posted 2022-03-17).

### BENCH (part 2)
Builder timing, not judged, shared Mac, `uptime` load 5.08. `envelope.fit` on 1,000,000 random lots x 2 options (small_apartments, transit_multifamily), HEAD vs working tree at scale 1.0, 5 interleaved rounds, median: 0.0739 s vs 0.0734 s. Units and limits bytes equal. The layer fetches are network bound (NFIP about 80 s per window, server side).

### CHECKS (part 2)
- `make test lint` (scratch exports, 14:56-15:07 EST):
  - pytest `6023 passed, 18 skipped, 2 warnings in 555.28s`;
  - app `Test Files  57 passed (57)`, `Tests  765 passed | 20 skipped (785)`;
  - e2e `158 passed (54.0s)`;
  - ruff `All checks passed!`, `535 files already formatted`;
  - mypy `Success: no issues found in 121 source files`.
  - Lint then stopped at `b2p data notice --check`: the scratch NOTICE was stale after the 18 new lock rows. `b2p data notice` regenerated the scratch NOTICE (it now carries both new licence texts), and `make lint` re-run gave EXIT 0 with `lint-hex: ok`. The repo NOTICE and data.lock are unchanged (no fetch into ROOT data).
- protocol.yaml unchanged (sha 13485f6a...). No e0 registered, no sealed read (both wait for V11d MERGED).
- LOW from the fix 2 check, noted: solving values in another order changes picks by up to 1.4e-14 rel, with no label change.

WP2 BUILT

## WP2 fix (lead check WP2b FAIL 9a4c813, test gaps)

### DONE (WP2 fix)
1. Floor-order fixture. test_scale_multiplies_the_binding_capacity_before_the_floor now plants 9.5 for each binding quantity: a non-integer cap, density 9.5 per acre, and volume 9,500 x 0.5 x 2 / 1000. The want is (9, 10). Mutants `_floor(room) * scale`, `_floor(raw_cap) * scale` and `_floor(density) * scale`: all KILLED (each gives 9 at 1.1). envelope.py unchanged.
2. Sequence numbers. The real 2019 lookup gives B25031 0112 and B25111 0117 (checked again 2026-11-15). The manifest known_limits now gives the numbers per year and says the lookup of each year decides them. The test fixture uses 2018 0113/0118, 2019 0112/0117 and 2020 0118/0123, and asserts every entry's zip URL and details.sequence come from its year's lookup.
3. Lock shas. New `vintage.SupportFile` (source, url, bytes, sha256, as-of) on `VintageInput.support`, default empty, so old catalogue footers keep their bytes. `lock_rows` writes one data.lock row per support file (deduped, one sha per source), and `verify_rows` checks it like any vintage object. census-seq-vintages lists the lookup and the geography file of each year (sources census-seq-vintages-lookup-<year>, census-seq-vintages-geo-<year>). Tests: the lock holds both rows per year with the raw sha256; a tampered geo sha is reported by verify_lock. test_vintage_v15 footer test: `support` added to the default-field list it strips (the footer omits it when empty, as the V15 rule wants).
4. Lead decision recorded: the negative-cost NFIP row stays excluded and counted (STATUS lead row); fit-vintages known_limits label it.

### EVIDENCE (WP2 fix, scratch)
census-seq-vintages re-fetched: 6 support rows. lookup-2018 407287ea (Last-Modified 2019-12-12), geo-2018 e2c721ca (2019-11-27), lookup-2019 19687946 (2020-12-03), geo-2019 4bbef2d5 (2020-11-03), lookup-2020 caff1529 (2022-02-03), geo-2020 c8901d00 (2022-03-17). `verify_lock() == []`. Scratch NOTICE regenerated.

### CHECKS (WP2 fix)
- First run, 15:23-15:32 EST: 1 failed (the V15 footer test above). After that fix, `make test lint` (scratch exports, 15:33-15:43 EST):
  - pytest `6024 passed, 18 skipped, 2 warnings in 534.04s`;
  - app `Test Files  57 passed (57)`, `Tests  765 passed | 20 skipped (785)`;
  - e2e `158 passed (53.1s)`;
  - ruff `All checks passed!`, `535 files already formatted`;
  - mypy `Success: no issues found in 121 source files`;
  - `lint-hex: ok`; EXIT 0.
- No e0, no sealed read; protocol.yaml unchanged.

WP2 BUILT (fix)

## WP3 plan (anchor, written before the build)

GO WP3 (lead, 2026-11-15): B7b root plus dispersion, as the fence says. No e0 registration and no sealed read until V11d is MERGED. Checker bar: planted-beta recovery at 1e-6, and today reproduces fit-year BPS per draw at 1e-9.

Build order (each test first, planted parameters only until V11d lands):
1. s_exist (D-1.42, D-1.3): per county x class x year, units built in y on parcels whose PIN is in the {y-L}F Map Data file, divided by all units built in y (NAL ACT_YR_BLT = y). Computed for L = 1, 2, 3 with the match rate logged; numerator parcels are a subset of the year's vintage atoms. Fit target = BPS units x s_exist; new-plat line = BPS x (1 - s_exist). Tests:
   - parcel hazard reproduces BPS x s_exist per draw (1e-9);
   - hazard plus new-plat line equals BPS;
   - L = 2 and 3 rows present.
2. Beta root per prior draw (D-1.4 case c), numerator match:
   - flow row: d ln(5-year units);
   - stock row: d ln(H0 + 5-year units);
   - check path: e_flow = e_stock x H0 / F5.

   Builds on fit.refine and solve (WP1). Tests: planted beta recovered within 1e-6 for a stock row and a flow row; the simulate path and the H0/F5 path agree within a logged tolerance.
3. Count predictive inputs (D-4.8(0)):
   - units per building per county x class from BPS bldgs, years up to t-1, shrunk county to RPC region to state where a cell has no buildings;
   - NB dispersion per class on fit years up to t-1;
   - rho_y, the lag-1 correlation of annual fit-year residuals (FI-7).
4. Shock sd (Q4, WP1 decision): estimated here (method in Q-W3-4); until fitted, sd 0 stays labelled.
5. A2: alpha and e0 rows keyed by method id (max_g@1.0.0); A2-M7 check (8) planted-parameter recovery.
6. Bench: fit wall (estimate about 6.5 h dense, about 0.5 h after), builder timing, not judged.

Open questions for the lead (Q-W3-1 to Q-W3-4), sent 2026-11-15:
- Q-W3-1 fit target level: alpha reproduces the mean annual fit-year units (BPS x s_exist averaged over fit years 2015-2019), so each fit year's deviation from that mean is the residual for dispersion and rho_y. If alpha instead reproduced every year, the residuals would be 0 by construction.
- Q-W3-2 answered by the builder: permits-bps holds all 67 Florida county lines (2,948 rows, columns year, county_fips, structure, bldgs, units, *_reported; scratch store, 2026-11-15), so the RPC region and state shrink levels are computable from it (the BPS county files are public summary counts, not parcel data).
- Q-W3-3 H0 for stock rows: the Census county housing-unit estimates (PEP) must be opened and fetched as a small new layer; until then the check path is used with H0 labelled `estimate`.
- Q-W3-4 shock sd: the sd over fit years of the per-year logit offset that reproduces each year given the pooled alpha (method of moments, per class), labelled `estimate`.

Lead answers (STATUS row "V20 WP3 decisions", 2026-11-15):
- Q-W3-1: yes. Alpha reproduces the mean annual fit-year target; the yearly deviations are the residuals (NB dispersion, rho_y, shock sd).
- Q-W3-3: yes. Fetch the Census PEP county housing-unit estimates as a new layer: keyless Census files, the Census licence quotes, permissive, the Alachua row only for the vintage years, raw files deleted after parsing, shas in data.lock, every file under 100 MB (stop and ask otherwise). The H0 `estimate` path stands until it lands.
- Q-W3-4: yes. Method-of-moments shock sd per class, labelled `estimate`.
- Start: WP3 code only after the lead's GO WP3 (sent once the e3d0e06 recheck passes) and after the team lead's /compact (anchor: this "WP3 plan" section).

## WP2 fix 2 (lead recheck of e3d0e06: one missing label)

- layers/fit-vintages/manifest.yaml known_limits now carries the negative NFIP row: rows with policyCost < 0 (or policyCount < 0) are left out of a fit-vintages window and counted as <group>_negative_rows; 1 of 2,781 in the 2019 window, -225 USD; nfip-policies still refuses them (STATUS Decisions row "V20 WP2 checks").
- Test test_the_manifest_labels_the_excluded_negative_nfip_rows: failed before the edit, passes after.
- Checks: `make test` (scratch exports, 15:49-15:59 EST): pytest `6025 passed, 18 skipped, 2 warnings in 529.01s`; app `57 passed`, `765 passed | 20 skipped`; e2e `158 passed (54.7s)`. `make lint` EXIT 0.

WP2 BUILT (fix 2)

## WP3 (B7b root plus dispersion; GO WP3 from the lead, 2026-11-15)

### STEP 1 and 2 of the GO
- `git merge main` (main 7cfd4ac, with V11d 6ad7928 and ca1ce52): merge commit 719aecd, normal merge, no conflict, no stash, no hook skip. WP1 and WP2 tests after the merge: 867 passed (test_capacity_pair, test_layer_fit_vintages, test_layer_census_seq_vintages, test_vintage_build, test_vintage_v15, test_licence_classes, test_manifests, test_status_s03, test_per_lot_cap, test_fit_floor, test_fit_hist, test_envelope, test_evidence_beta, test_vintage, test_layer_census_vintages).
- `b2p data fetch zoning-rules --counties 11` into V20-scratch (B2P_DATA_DIR and B2P_DATA_LOCK = V20-scratch): exit 0, store rebuilt by the fetch; `b2p data verify`: `data.lock ok: 148 rows`; `b2p data notice --check`: ok. data.lock sha256 then: 862044b57614da026d4f93a7d253fdabf686297e9ab7826eaded7cfac31f2120 (after the PEP fetch below it is 151 rows; the final sha is under EVIDENCE).

### DONE (WP3)
- `engine/b2p/fit_inputs.py` (new):
  - s_exist (D-1.42): `s_exist`, `s_exist_lags` (L = 1, 2, 3), `match_rate`; the numerator parcels are those in year y's vintage atom set (G261). A prior vintage that is not in the store gives NOT FOUND for that year (found False).
  - Fit target (Q-W3-1): `fit_target` gives the mean annual BPS x s_exist over the used years, and the new-plat line as BPS x (1 - s_exist). A year without s_exist is skipped and named. A cell with BPS units but no built parcel takes share 0, labelled (NO_BUILT_NOTE).
  - Beta root per prior draw (D-1.4 case c): `beta_of_draws` maps each draw to beta on [0, beta_max] with the floor and ceiling labels and shares, on fit.bounds and fit.sweep from WP1 and WP2.
  - Check path: `flow_from_stock` (e_flow = e_stock x H0 / F5). `check_path` runs the simulate path, flow and stock at one beta on the same refitted alpha, and logs the gap and its first-order bound beside it: the log curvature over the change, plus U1 / H0, plus the F5 versus simulated-units ratio.
  - Units per building (D-4.8 (0)): `units_per_building` uses BPS bldgs and units of years <= t-1. The ladder is county, then RPC region (states.active().county_region, s.186.512 F.S.), then state, then NOT FOUND.
  - NB dispersion: `nb_dispersion` gives the moment estimate k = 1/r per class; k <= 0 is Poisson. Label: estimate.
  - rho_y (FI-7): `rho_y` is the pooled lag-1 correlation of the annual residuals target_y - mean target, also per class. Label: estimate.
  - Shock sd (Q-W3-4): `shock_sd` fits the pooled alpha to the mean target, then each year's alpha_y at shock sd 0. The sample sd (ddof 1) of alpha_y - alpha, per class, is the shock sd. A year with no units is counted, not used as an offset. Label: estimate.
  - A2-M6: `method_rows` keys the alpha and e0 rows by method id (max_g@1.0.0) and refuses any other id.
  - Store readers: `read_s_exist` (NAL roll act_yr_blt and no_res_unts, Map Data PINs in their NAL spelling), `read_bps`, `read_h0` (PEP, the mean July 1 stock of the used fit years).
- `engine/tests/test_conformance.py`: A2-M7 check (8), planted-parameter recovery. For the fitted default max_g@1.0.0, planted alpha is recovered within 1e-6 and planted beta within 1e-6; max_units@1.0.0 and mnl are refused as not fitted; the cap methods have no fitted parameter.
- New layer housing-units-pep (Q-W3-3): `layers/housing-units-pep/fetch.py` and `manifest.yaml`, index entry, docs/data.md section, b2p.vintage.PEP, and kind pep-housing-units.
  - Source: two keyless Census workbooks, CO-EST2019-ANNHU-12.xlsx (17,857 bytes) and CO-EST2024-HU-12.xlsx (16,554 bytes).
  - Kept: the Alachua July 1 lines of 2014 to 2024 only. The workbooks are deleted after parsing; each has its own data.lock row with its raw sha256.
  - Licence: the three Census quotes word for word plus a keyless popest-tables sentence; class permissive, sha 01bb7be0..., REVIEWED_LICENCES `_V20_ROWS` (lead row "V20 WP3 decisions" Q-W3-3).
- `tools/v20_fit_inputs.py`: computes the inputs that need no atoms on the real store and prints JSON. It writes nothing.

### Tests first
- `engine/tests/test_fit_inputs.py` (24 tests) was written before `fit_inputs.py`. The first run failed at collection (no module); then 3 failures were fixed (a wrong class-name spelling in the test, and a fixed bound cap of 0.08 that was wrong because the fixture elasticity is 3: the curvature term alone is 15%; the test now checks gap <= logged bound and that the bound shrinks with H0).
- The reader tests were red before the readers were written. read_h0's test and code were written in the same step (not red first).
- `engine/tests/test_layer_housing_units_pep.py` (8 tests) was red before the layer existed. A2-M7 check (8) passed on its first run: it covers fit code from WP1 and WP2.

### EVIDENCE (WP3, real Alachua, V20-scratch store, 2026-11-15)
- Fit years used, L = 1: 2016 to 2019. 2015 is skipped because 2014F is not in the store: it is over the 100 MB cap and was never fetched (V11b). L = 2 uses 2017 to 2019; L = 3 uses 2018 and 2019.
- Match rate, the share of {y-L}F distinct ids found in the NAL 2026 roll: 98.15% (2015F), 98.22% (2016F), 98.32% (2017F), 98.55% (2018F). Built parcels read (act_yr_blt 2015 to 2019): 3,774.
- s_exist, L = 1 (1-unit, 2-units, 3-4 units, 5+ units):
  - 2016: 0.819, 0.889, 1.0, 1.0
  - 2017: 0.899, 0.95, 1.0, 0.141
  - 2018: 0.749, 0.824, 1.0, 0.653
  - 2019: 0.920, 0.804, 0.88, 1.0
- BPS units, Alachua (12001), 2015 to 2019:
  - 1-unit: 580, 559, 626, 688, 769
  - 2-units: 10, 0, 0, 2, 8
  - 3-4 units: 0, 0, 0, 3, 0
  - 5+ units: 581, 501, 1585, 811, 1543
- Mean annual fit target, L = 1 (BPS x s_exist, 2016 to 2019): 560.68, 2.02, 0.75, 699.41.
- New-plat line, L = 1: 99.82, 0.48, 0.0, 410.59.
- Targets at L = 2 and L = 3 are in `V20-scratch/wp3-inputs.json`.
- Units per building (years <= 2019; all four at the county level): 1.0, 2.0, 3.0, 43.66.
- NB dispersion k per class: 0.0254, 0.712, 0 (Poisson), 0.365. Each class has 4 fit-year cells, so these are noisy (estimate).
- rho_y: pooled 0.024; per class -0.204, 0.115, -0.417, 0.032 (4 years each; estimate).
- H0 (PEP July 1 mean, 2016 to 2019): 118,013.5.
- F5, two readings: 5 x mean annual BPS = 8,868.75, so H0 / F5 = 13.31. On the parcel-hazard units, 5 x mean annual BPS x s_exist = 6,314.29, so H0 / F5 = 18.69.
- PEP fetch into scratch: exit 0. `data.lock ok: 151 rows`; NOTICE ok. Lock rows: housing-units-pep, housing-units-pep-co-est2019-annhu-12, housing-units-pep-co-est2024-hu-12. Alachua July 1 values: 2014 114,440; 2015 115,033; 2016 116,020; 2017 116,903; 2018 118,905; 2019 120,226; 2020 123,890; 2021 125,485; 2022 127,495; 2023 130,149; 2024 131,548.

### NOT DONE (WP3)
- Real shock sd, real e0, real beta_max and the beta sweep registration need atoms. The run pipeline builds atoms only on today's parcels; no code builds fit-year vintage atoms (D-1.38). Question Q-W3-5 was sent to the lead (options A, B, C). No e0 is registered, protocol.yaml is unchanged, and no sealed read is done. The shock sd, NB, upb and rho_y code is tested on planted data. NB, upb and rho_y also ran on real BPS (above).
- Caveat on real s_exist: a parcel's class is its NAL no_res_unts, so a condominium unit with its own parcel counts as 1-unit (ATOMS_NOTE, estimate). Year y's vintage atom set is read as the {y-1}F PIN set.
- Mutation checks, builder only and not a checker: 6 hand mutants of fit_inputs were run against test_fit_inputs. 6 killed: in_atoms ignored, NB without the -y term, rho_y fixed at 1, no RPC level, new-plat halved, shock sd with ddof 0. The ddof-0 mutant first survived, because the test computed its expectation with the same patched np.std. The test now uses the explicit ddof-1 formula, and the mutant is killed.
- Q-W3-5 answer (lead decision, STATUS cc648a8 on main, row "V20 Q-W3-5 atom set for e0"): option (B).
  - Why: D-1.3 evaluates each fit year on its vintage atoms, "never on 2026 parcels", and D-1.42 puts s_exist on the same atoms.
  - This commit is WP3 BUILT part 1: the engine pieces, tested on planted data.
  - WP3b, next: the fit-year run path. The pipeline reads a vintage parcel set built from the DOR Map Data {y-1}F Alachua PIN zips (folders 2014F to 2018F, about 16 MB each; raw files deleted after parse, shas in data.lock, stop if a file is over 100 MB). It applies the D-1.38 rollback (ACT_YR_BLT >= y back to land only, estimate, the rolled-back share reported) and reuses vintage_build where it fits.
  - Zoning: today's zoning-rules (data.lock 862044b5...), with every e0 and alpha row labelled "fit-year zoning NOT FOUND, today's rules used".
  - (A) runs only as a labelled check row, "proxy atoms: today's parcels", and is never registered.
  - Bench: the vintage path against the store path, builder timings with uptime load, not judged.
  - Stop: before the e0 registration and the sealed read, write the code sha and the data.lock sha, then STOP for the lead's confirm (Q8).

### BENCH (WP3)
Builder timing, NOT judged. Shared Mac, `uptime` load 2.82 at the start and 3.66 at the end (`make test` started part way through). Synthetic case `pair(seed=5, lots=20000)`, 64 draws, sd 0.4, 16 nodes; script in the session scratchpad, not committed.

| step | fast (WP2 path) | dense (WP1 oracle) |
|---|---|---|
| bounds | 2.04 s | 45.08 s |
| beta root, 64 prior draws | 129.93 s (about 2.0 s per draw) | 31.74 s for 4 draws, about 508 s for 64 (extrapolated, not measured) |
| shock sd, 6 exact alpha fits | 0.89 s | - |
| check path, one beta | 1.44 s | - |

- Fast and dense beta agree within 1.5e-14 on the 4 draws.
- Per-draw root cost dominates the WP3 fit wall: the 64-draw sweep is about 132 s fast against about 553 s dense. The fence's 6.5 h before and 0.5 h after per fit year is for the real atom count and 1,024 draws; it is measured on the vintage path in WP3b.
- No run-path stage changed (fit_inputs is called by no run step), so the `make bench` stages are not affected.

### CHECKS (WP3 part 1)
- First `make test lint` (18:58-19:07 EST): 1 failed, 6115 passed. `test_docs_data_lists_every_layer_with_license_and_refresh` failed because the docs/data.md "Refresh:" line of housing-units-pep did not match the manifest word for word. Fixed, and the test passes.
- `make test lint` again (scratch exports, 19:07-19:18 EST, no edits during the run):
  - pytest `6116 passed, 18 skipped, 2 warnings in 521.81s`
  - app `Test Files  57 passed (57)`, `Tests  765 passed | 20 skipped (785)`
  - e2e `158 passed (52.8s)`
  - ruff `All checks passed!`, `543 files already formatted`; mypy `Success: no issues found in 124 source files`; `lint-hex: ok`
  - EXIT 0
- Scratch data.lock (151 rows) sha256: cf119db4c959cc4146df582c87ea5bca91f5be885477561619f5aa7e366b5cf8.
- protocol.yaml is unchanged. No e0 is registered and no sealed read is done.
- Merge step for the lead (main checkout): `b2p data fetch housing-units-pep --counties 11`, then `b2p data verify` and `b2p data notice` (as for fit-vintages and census-seq-vintages).

WP3 BUILT part 1 (engine pieces on planted data, PEP layer, real atom-free inputs; WP3b fit-year run path next, after GO)

## WP3b plan (anchor, written before the build)

GO WP3b (lead, 2026-11-15). The WP3 part 1 checker passed: 10 of 11 mutants killed, and the numbers were recomputed and match.
- Map Data: 2015F to 2018F only, for fit years 2016 to 2019. 2014F stays skipped (STATUS "V11b 2014F PIN zip"), so fit year 2015 is MissingVintage, labelled.
- V11e (setbacks, parking footprint, NOT FOUND groups) runs in parallel. e0 is registered only on main with V11e merged (STATUS "V11e before e0"). WP3b ends with the run path and the check row on today's rules, the code sha and the data.lock sha, and STOP.

### Checker LOWs: done, commit 4f73e56
1. When y's atom roll {y-1}F is missing, L = 2 and L = 3 give NaN with found False, not 0.
2. check_path refuses u0 or u1 = 0.
3. shock_sd counts unfit_years (alpha NaN, target above the units at stake) beside zero_years. Both are left out of the sd, not imputed, and the note says so.
4. read_h0 refuses a year that appears in two PEP vintages.
5. A 2-county shock sd fixture kills a median-pooled-target mutant.

Each had a test written first; 4 were red before the fix. The 2-county test is the fixture the checker asked for, and the median mutant is killed. test_fit_inputs: 29 passed.

### What the pipeline does today (read-only map, file:line in engine/b2p)
- One parcel read: `pipeline.read_parcels_and_lock` (346-395), over the store views `parcel_polygons` (parcels-fgio: co_no, parcel_id, lot_area_m2, lon, lat, polygon_rows, geometry) and `parcel_attributes` (nal-dor). The views `parcel_place`, `parcel_districts` and `parcel_joins` are built by `store.build_store` from the parcels-fgio points only.
- `atoms.run_atoms` re-reads the parcels from the store named in run.json `parcels.store` (358-360), and so does `reuse._verify_deterministic`.
- The parcels content is not in the run hash (runhash FIELDS is closed). The data.lock sha is in the hash.
- `vintage_build.build_origin(t)` already makes a rolled-back parcel table from {t-1}F, NAL and the Data Book. It has no geometry and no points, and its rollback cutoff is ACT_YR_BLT >= t - 1 (vintage_build.py:464).
- capacity_scale is reachable only through `EnvelopeSettings` in code; no CLI flag.

### Design (recommended)
1. Fit-year data folder, `b2p.fit_year.build(y, src, out)`. It derives `out/data` from the scratch data folder and builds its own store, so every join (place, districts, zoning, flood, transit) runs on the vintage parcels with the existing code.
   - parcels-fgio replaced: from the {y-1}F PIN polygons, one row per NAL-spelled parcel id.
     - lot_area_m2: the area of the id's polygons merged as FGIO does (make_valid, then the union of the parts, fetch.parcels_table) in US survey ft² x 0.09290341. (Corrected after the checker, LOW 3: the plan first said a summed area; the build uses the FGIO union.)
     - lon and lat: the centroid of the largest polygon, projected from the file's .prj CRS with pyproj.
     - polygon_rows: the count of shapefile rows; geometry is the WKB. pyproj, shapely and duckdb spatial are installed (checked), so nothing new is installed.
   - nal-dor replaced: the 2026 NAL attributes of those ids with the D-1.38 rollback at the lead's cutoff, ACT_YR_BLT >= y. Rolled-back parcels go to land only: dor_uc vacant, year built NULL, living area 0, jv = lnd_val. Ids not in the NAL roll are kept as NOT FOUND attributes and counted. The rolled-back share is reported.
   - Every other layer is hard-linked unchanged (today's zoning-rules, labelled "fit-year zoning NOT FOUND, today's rules used").
   - Its data.lock: the source rows, plus one row per derived part (source fit-year-<y>-parcels and fit-year-<y>-attributes, url the derivation, sha256 of the parquet, rows). The derived lock gets its own sha, so the run hash differs from a store run.
   - The raw PIN zips are already parsed and locked (parcels-mapdata-dor-2015f to -2018f, V11b), so nothing is downloaded.
2. Runs: `b2p.fit_year.run_pair(y)` runs the deterministic pipeline twice on that folder, at capacity_scale 1.0 and 1.1, through `run_deterministic_with_parcels` with the settings passed in. `fit.capacity_pair` pairs them lot by lot.
3. Pooling over fit years (Q-W3b-1): alpha reproduces the mean annual target (Q-W3-1), each year on its own atoms. The fit stacks the four years' atom sets with parcels weighted 1/Y, so that sum over years of P x units / Y = the mean target. e0 is on the stacked base and +10% pairs. The shock sd offsets are per year, each on that year's atoms and target.
4. Check row: the same fit on today's store atoms, labelled "proxy atoms: today's parcels". It is never registered.
5. Bench: the vintage path (folder build, store build, two runs, pair) against the store path (two runs, pair). Builder timings with uptime load, not judged.
6. Tests first: the polygon to point and area derivation on a synthetic WKB in State Plane feet, the rollback cutoff and rolled-back share, the derived lock rows and sha, one row per parcel id, the stacked fit reproducing the mean target at 1e-9, and the check-row label.

### Questions for the lead
- Q-W3b-1 (pooling): stack the fit years' atoms with parcels weight 1/Y (recommended), or fit alpha per year? Per year would make the residuals 0 by construction, so Q-W3-1 implies stacking.
- Q-W3b-2 (cutoff): your rule ACT_YR_BLT >= y, with the {y-1}F roll as the atom set, rolls back what was built during year y and later. vintage_build's origin rule is >= t - 1. Under >= y, a parcel completed during y - 1 counts as existing and cannot develop again in y. I will follow >= y as a parameter of build_origin's rollback, origin rule unchanged, unless you say otherwise.
- Q-W3b-3 (run path): a derived fit-year data folder with its own store (recommended, so all joins are the store code), or a parcel-substitution hook inside the pipeline (more code on the run path, and it would need a parcels key in the run hash)?

Context: this session is past the 40% compact point. Stop here for the team lead's /compact (anchor: this "WP3b plan" section) and the lead's answers.

Lead answers (STATUS row "V20 WP3b answers", 2026-11-15). The design in 72baef0 is approved.
- Q-W3b-1: stack the fit years' atom sets with parcels weight 1/Y. The shock sd offsets stay per year, each on its own atoms.
- Q-W3b-2: the rollback cutoff ACT_YR_BLT >= y is a parameter (the D-1.38 text). vintage_build's origin rule (>= t-1) is not changed in V20. The difference goes under FOR THE TEAM LEAD; the lead routes it to V26 for a check before the sealed backtest.
- Q-W3b-3: a derived fit-year data folder with its own store. Bench the folder build and the store build against the store path; if the per-year store build is slow, cache it by the derived lock sha.
- After the /compact: tests first, then commit "WP3b BUILT" with the code sha and the data.lock sha, and STOP. No e0 registration until V11e is merged.

Lead correction (STATUS row "V20 WP3b cutoff correction", 2026-11-15), supersedes the Q-W3b-2 answer above.
- Fit-year y atoms from the {y-1}F PIN roll use ACT_YR_BLT >= y - 1, the origins' rule (STATUS "V15 rollback cutoff": 98.72% agreement with the NAL 2023F roll at t - 1 against 97.85% at t). One rule for fit and backtest, so alpha carries no level bias into the backtest.
- build_origin's rule is reused. It stays a named parameter, parcels.rollback_cutoff = "pin_roll_year", for V26 to register.
- Units finished in y - 1 are neither atom state nor a fit-year y outcome; the method row says so.

## WP3b (fit-year run path; GO WP3b and the lead's answers, 2026-11-15)

### DONE (WP3b)
1. `b2p.fit_year` (new). `build(y, src, src_lock, out)` makes `out/data`, `out/data.lock` and `out/fit-year.json` for fit year y. The source folder and its data.lock are only read.
   - parcels-fgio: the Map Data {y-1}F PIN rows with a usable id (`vintage_build.ID_SQL`), converted by the FGIO layer's own rule (`layers/parcels-fgio/fetch.py` `parcels_table`, a public name for `_parcels`): one row per id, the area in the file's CRS units x the metre factor (EPSG:2238 US survey feet), the centroid or point on surface in lon, lat EPSG:4269.
   - nal-dor: the current NAL rows of the matched PIN ids, rolled back by the origins' rule (`vintage_build.rolled_parcels`, a public wrapper of `_parcels`) at ACT_YR_BLT >= y - 1 (lead correction, parameter `ROLLBACK_CUTOFF = "pin_roll_year"`). A rolled-back parcel keeps land only. Its dor_uc is the vacant code of its DOR group (000, 010, 040, 070, 080; layers/zoning-proxy/lookup.yaml, DOR 2026 NAL Users Guide, estimate). An agricultural or miscellaneous group has none (null, counted). PIN ids absent from the NAL get no row (NOT FOUND attributes, counted). The NAL schema is kept column for column.
   - Every other layer and data/geo are hard links of the source objects. The derived lock is the source lock plus one parcels-fgio and one nal-dor row of 12001 (append only). Url, date and licence come from the source layer's lock row, else from its manifest with date NOT FOUND (the scratch nal-dor and parcels-fgio were adopted without rows). fetched_at is the latest source stamp, so the derived lock sha is deterministic. `datalock.publish_generation` (new, public) makes the generation; `build_store` makes the folder's own store.
   - Cache: fit-year.json keeps a key (year, rule version, source lock sha, every source object) and the lock sha. A rebuild with the same key reuses the folder (`cached`).
2. `run_pair(fy, scenarios, out)`: the deterministic pipeline on the fit-year store at capacity_scale 1.0 and 1.1 (same envelope otherwise), paired by `fit.capacity_pair`, then `today_only`. The run atoms hold today plus every scenario's bill side (`atoms.run_atoms`), and the fit reproduces today's building, so only the shared today rows are kept. `fit.CapacityPair` gained `rows` (the row keys) for this.
3. `stack(pairs)`: the fit years' pairs stacked, parcels weighted 1 / Y, rows offset per year, scales and tau must agree (Q-W3b-1).
4. Labels: `ZONING_LABEL` "fit-year zoning NOT FOUND, today's rules used", `CHECK_LABEL` "proxy atoms: today's parcels", `OUTCOME_NOTE` (units finished in y - 1 are neither atom state nor a fit-year y outcome) and `VACANT_NOTE` are in the module and in every fit-year protocol.
5. Fitted-parameter handoff for V21 (lead, STATUS "V21 prep answers"): `b2p.fitted` (new). `write` makes `validation/fitted/<fips>-<sha>.json` (sha = sha256 of the file's bytes; sorted JSON; NaN and infinities as texts). It holds alpha (county x class), the e to beta pairs, shock sd, NB k, upb and rho_y per class, the method ids with labels, labels, the data.lock sha, the code sha, a planted flag and the protocol sha it was written under. `load(fips, sha)` refuses a missing file, bytes that are not the name's sha, an edited protocol, a file written under another protocol sha or naming a method without a measured e0 ("unregistered"), and a planted file unless `allow_planted`. Only a planted fixture is written (tests); the real Alachua file is written at the e0 registration.
6. `tools/v20_fit_year.py`: builds 2016 to 2019, runs each pair and the today's-store check pair, prints counts and timings. It writes only under --out.

### Tests first (WP3b)
- engine/tests/test_fit_year.py, 32 tests, written before b2p.fit_year (red at collection, no module). They cover the cutoff (y - 1), the vacant codes, one row per id, area in m2 from a State Plane foot box, the lon, lat point, the rolled-back fields, the counts, the derived lock (verify_lock clean, append only, sha = store sha = data/current), hard links, the deterministic and cached build, the untouched source, MissingVintage for 2015, run_pair (base and +10% on the fit-year store, today rows only, fewer atoms than the whole run), stack (1 / Y, scales), and the stacked fit reproducing the mean annual target at 1e-9 on planted atoms. The manifest fallback test was written red after the real run showed the scratch lock has no nal-dor row; the today-only test was red before `today_only`.
- engine/tests/test_fitted.py, 17 tests. They were written before b2p.fitted, but run first only after it existed (not seen red). Five hand mutants of the refusals were run instead: four were killed at once. The missing-file mutant first survived (the tmp folder name held the word "refused"); the match now names the message, and it is killed.
- Hand mutants of fit_year, builder only: cutoff y instead of y - 1, a wrong vacant code, weight 1 instead of 1 / Y, other counties not linked, absent count 0: all killed. `AND r.matched` removed survives: it is equivalent (an unmatched id has no NAL row to join).

### EVIDENCE (WP3b, real Alachua, V20-scratch, 2026-11-15 19:48 EST)
Source data.lock cf119db4c959cc4146df582c87ea5bca91f5be885477561619f5aa7e366b5cf8 (scratch, unchanged).

| fit year | PIN | rows | no id | set | matched | absent | rolled back (share of matched) | no vacant code | derived data.lock sha |
|---|---|---|---|---|---|---|---|---|---|
| 2016 | 2015F | 119,024 | 9,426 | 101,419 | 99,545 | 1,874 | 4,706 (4.73%) | 436 | 24d549824176... |
| 2017 | 2016F | 111,708 | 5 | 102,060 | 100,247 | 1,813 | 4,639 (4.63%) | 410 | 2a1429cf6509... |
| 2018 | 2017F | 111,919 | 11 | 102,246 | 100,532 | 1,714 | 4,043 (4.02%) | 393 | bc0018b96395... |
| 2019 | 2018F | 112,876 | 30 | 102,885 | 101,392 | 1,493 | 4,024 (3.97%) | 367 | 536043e84ad0... |

Full shas are in fit-year-<y>/fit-year.json in the scratch folder.

Today-side atoms (scenario adu-benchmark; today atoms do not depend on the scenario):
- each fit year: about 102,000 lots, 1,089 to 1,095 lots with a computable redevelopment option, 715 to 722 option slots whose units grow at +10%.
- stacked (4 years, weight 1/4): 408,610 atoms, 102,152.5 weighted lots, 1,090.75 weighted lots with an option.
- check row ("proxy atoms: today's parcels", never registered): 107,934 lots, 1,076 with an option, 655 growing slots.
- Reading (corrected after the checker): about 1% of lots have a computable option on today's rules. Per lot, fit year 2019: 30.7% (31,587) have every option not_allowed, 60.5% (62,195) have at least one missing_inputs option and none eligible, and 8.8% (9,103) have an eligible option. not_allowed is not missing: single-family zoning allows 1 unit, and the ADU base use code is 001. The missing values are zoning baseline fields (lot_coverage_max, max_units_by_right, height_max_stories and others; ranking sent to the lead for V11e). V11e adds the D-1.13 single_family_detached option and the cannot-bind rule, and e0 registration waits for both (STATUS "V11e single-family option").
- 2015F has 9,426 PIN rows without a usable id (placeholders by the id rule). The later rolls have 5 to 30.

### NOT DONE (WP3b)
- No e0, alpha, shock sd or beta value was computed on the real atoms. `fit.floor` needs hazard draws (`hazard.Draws`), and no engine code yet turns the assumption set's draws into them (b2p.draws gives DrawFrame only). That builder and the real fit belong to the rerun after V11e ("merge main, rerun, register"). No e0 is registered, protocol.yaml is unchanged, no sealed read is done, and no real fitted file is written.
- Units per building, NB k and rho_y on the real BPS are the WP3 values above; they go into the real fitted file at registration.

### BENCH (WP3b, builder timings, not judged)
Load averages 6.50 / 8.62 / 8.24 at the start and 13.32 / 10.08 / 8.80 at the end (shared Mac).
- Vintage path, per fit year: folder build 4.8 to 6.5 s (derive 0.5 to 0.7 s, polygons 1.9 to 2.6 s, folder 0.4 to 1.1 s, store 1.8 to 2.2 s), then the pair 5.4 to 7.5 s.
- Store path (today's store, check row): the pair alone 8.1 s.
- The store build is about 2 s per year, so no extra cache was added beyond the one keyed by the derived lock sha.

### FOR THE TEAM LEAD (WP3b)
- Rollback difference for V26: fit years and origins now share the cutoff (ACT_YR_BLT >= y - 1, `pin_roll_year`). The remaining difference is dor_uc of a rolled-back parcel. The fit-year folder gives the vacant code of the DOR group, so the parcel can take a redevelopment option. `vintage_build.build_origin` leaves dor_uc null (dor_uc_current kept), which no use-code list matches. V26 should pick one rule for the origins before the sealed read.
- Shared files touched: `engine/b2p/datalock.py` (`publish_generation`), `engine/b2p/vintage_build.py` (`ID_SQL`, `rolled_parcels`), `engine/b2p/fit.py` (`CapacityPair.rows`), `layers/parcels-fgio/fetch.py` (`parcels_table`). All are additions; no rule changed.
- The real fitted file needs the hazard draws builder (NOT DONE above).

### CHECKS (WP3b)
- The first `make test lint` (19:51 to 20:04 EST) had 1 failure: `test_layer_housing_units_pep` (WP3) compared the lock sha with a rebuilt workbook. openpyxl stamps the save time into the xlsx, so a workbook rebuilt in a later second has other bytes (a flaky test, not a fetch bug). The test now hashes the bytes the fixture served. It passed 3 times in a row.
- `make test lint` rerun 20:04 to 20:17 EST: pytest 6169 passed, 19 skipped; app 765 passed; e2e 158 passed; ruff, ruff format (548 files), mypy (127 source files), import and call lint, lint-hex ok. EXIT 0.

### WP3b BUILT
- Code sha: the commit "V20 WP3b BUILT" on v3/V20 (parent 4e1ec8c26b8b106b24592ef0784b2783922f5474). `git log -1 --format=%H` gives it.
- Source data.lock sha (V20-scratch): cf119db4c959cc4146df582c87ea5bca91f5be885477561619f5aa7e366b5cf8. protocol.yaml is unchanged.
- Fit-year data.lock shas:
  - 2016: 24d54982417622e1cc311b74748843083e2815cdbb2c8e41ee15e484f7282920
  - 2017: 2a1429cf6509446c4cc568baedee6de1babae3487021eb82a010b398bdb8b2e2
  - 2018: bc0018b963950c60968ff9864bd50bc2bcd8c369258003d7c18c49ee8dcba443
  - 2019: 536043e84ad02b6b375054b4d0339951f44610fedb5b9246670ea67583d28ad0
- STOP. Waiting for "merge main, rerun, register" after V11e merges. No e0 is registered and no sealed read is done.

Lead after WP3b (2026-11-15): the checker is running. WP3c is the hazard draws builder: the assumption-set DrawFrame becomes hazard.Draws with V21's dims columns (16 x 64, e = column 15, shocks 16 on). It is built test first on planted data, and only after the checker result and the lead's GO. The dor_uc rule for rolled-back parcels goes to V26: one rule for both, decided before the sealed read. The fit-year 2019 missing_inputs ranking was sent to the lead for V11e.

## WP3c (hazard draws builder; GO WP3c, lead 2026-11-15, after the WP3b checker PASS)

### Checker LOWs (WP3b), folded in
1. test_stack_weights_each_year_one_over_y now asserts the row-offset values; the mutant that drops the offset in `_stack` is killed.
2. The cache key is built from named fields, `source_lock_sha` among them, and fit-year.json stores them (`key_fields`). A new test shows that another source data.lock gives another key and no reuse. A mutant that blanks the field is killed.
3. The report now says the FGIO union, not a summed area (WP3b plan, Design 1).
4. Homestead: a rolled-back parcel gets homestead False. It is rolled back with the building: a parcel with no building at the {y-1}F roll has no residence on it. The {y-1}F flag itself is NOT FOUND without the prior roll. `HOMESTEAD_NOTE`, estimate. RULE_VERSION is fit-year-2, so older caches are rebuilt. Test first (red, then green).
- The WP3b reading is corrected in place: 30.7% of lots not_allowed, 60.5% missing a zoning baseline field, 8.8% with an eligible option (fit year 2019).

### DONE (WP3c)
`b2p.hazard_draws` (new). `build(s, counties, regions, seed, e_ppf, e_to_beta, shock_sd, shares, columns=None)` returns HazardDraws: `u` (hazard.Draws), the uniforms (1,024 x 64), each draw's replicate, e, the dims columns used, the counties and the shock parts.
- Sobol: R = 16 scrambled Sobol replicates of m = 64 points (D-4.7, TL4). Replicate r is seeded by SeedSequence(seed).spawn(16)[r], and all 64 columns are always drawn.
- Assumption keys: columns 0 to 14 come from the registered validation/protocol.yaml dims (read only after `protocol.check`). Each drawn key reads its own column through its distribution: `draws.values`, then `draws.frame_of` (new public wrapper of `_frame`). The DrawFrame maps to Draws as cost_mult, premium_mult, cap_rate, cap_base, margin_k, interest_rate, loan_to_cost and wind_mult.
- e and beta: column 15 is e through the e prior's quantile function. beta is the e to beta map, linear between pairs, 0 below the first pair (D-1.4 (c)). An e above the last pair is refused, never extrapolated.
- Shocks: column 16 is the state z, and columns 17 to 26 hold one z per RPC (the sorted regions of the state pack). County z comes from SeedSequence([seed, FIPS]) (D-1.23: keyed by FIPS, never by order). shock = shock_sd x (sqrt(s_state) z_state + sqrt(s_rpc) z_rpc + sqrt(s_county) z_county), the shares summing to 1. The realised z matrix and the weights are kept (D-1.23, stored with the draws).
- Bad input is refused: a key with no column, a column at 15 or above (e, shocks, reserved 48 to 63), two keys on one column, a county with no RPC, shares that do not sum to 1, and a negative sd.
- alpha starts at 0 and alpha_adu at -inf (ADU hazard off until its own fit, D-1.41). `with_alpha(u, alpha)` sets the per-draw fit, an unfit NaN cell becoming -inf.
- Inputs still to be fitted or registered: the e prior, the e to beta map, shock_sd and the variance shares. The real values come at registration (the fitted file, b2p.fitted). Every test value is planted.

### Tests first (WP3c)
engine/tests/test_hazard_draws.py, 21 tests, written before the module (red at collection). They cover:
- the layout and the replicate index;
- each replicate a balanced (0, m, s)-net in 1/64 cells on columns 0, 5, 15 and 16, with independent scrambles;
- the registered columns, values read from their own column, and a moved column moving only its key;
- the refused columns and missing keys;
- e and beta, including the floor at 0 off a non-zero first pair, and the refusal above the map;
- the shock sum per county, the RPC columns and FIPS-keyed county streams (order-invariant);
- shares and sd checks, determinism, the alpha and ADU starts;
- alpha fitted per draw on planted atoms, reproducing the target in every one of the 1,024 draws at 1e-9 (D-1.3);
- with_alpha.

Hand mutants, builder only:
- killed: RPC column offset dropped; sd x share instead of sd x sqrt(share); the e column moved; the e refusal removed; left = 0 removed (killed after the new floor test); county streams keyed by list position.
- survived: sharing one SeedSequence object across replicates. It still gives independent scrambles (scipy draws from the generator anew), so it is equivalent.

### BENCH (WP3c, builder timings, not judged)
Load 4.78 / 6.46 / 7.84 at 20:31 EST. `build` takes a median of 5 runs: 0.022 s for 1 county and 0.024 s for 67 counties, at 1,024 draws.

### FOR THE TEAM LEAD (WP3c)
- Layout choice: the 67 county shocks do not fit in columns 16 to 47, so the county z come from FIPS-keyed streams (D-1.23's own rule), not from Sobol columns. The state and the 10 RPCs take Sobol columns 16 to 26. V21 should read the same.
- Shared file touched: `engine/b2p/draws.py` (`frame_of`, an addition).

### CHECKS (WP3c)
- First `make test lint` (20:31 to 20:44 EST): pytest 6191 passed. 3 app tests failed (review-page x2, run-pages x1), each "Unable to find role ..." at load 17. This session changed no app code. Both files passed twice when run alone (56 of 56).
- Rerun (20:45 to 21:05 EST, load up to 26.9): pytest 6191 passed, 19 skipped; app 765 passed; e2e 158 passed; ruff, ruff format (550 files), mypy (128 source files), import and call lint, lint-hex ok. EXIT 0.
- The lead's full-test lock rule (fulltest-lock.md) came in while the rerun was in progress. The lock was held by V11e, so this run finished without it. Later full runs take the lock first.

### WP3c BUILT
- Code sha: the commit "V20 WP3c BUILT" on v3/V20 (parent 643354f3cbc023d62d9d306e6b257ea1cbc6c2e8).
- The data.lock shas are unchanged from WP3b (source cf119db4c959cc4146df582c87ea5bca91f5be885477561619f5aa7e366b5cf8; fit-year folders built before the homestead change are rebuilt on their next use, by RULE_VERSION fit-year-2). protocol.yaml is unchanged. No e0 is registered and no sealed read is done.
- STOP. Waiting for the lead.

## WP3c FIX (lead after the WP3c checker PASS, 2026-11-15)
Checker PASS: the replicates match scipy and are balanced, the columns follow the registered layout, the inverse CDFs are exact, the FIPS-keyed county shocks are reproducible (variance 0.040), and 6 of 6 mutants were killed. Written during the lead's quiet window, with no test or run until "QUIET OVER".
- (a) `points` (m) is a parameter of `build`: 16 x 2^k draws, k >= 2 (V21). 0, 2, 3, 6, 100 and a float are refused. Every replicate stays a balanced net at m = 4, 8 and 128, and a replicate's first 64 points are the same at m = 64 and m = 128.
- (b) `rpc_index` of an unknown region raises "unknown RPC region '<name>'" and lists the active pack's regions.
- (c) An inverse-CDF test computes cap_rate, interest_rate (normal_abs) and the ADU cost multiplier (normal_abs hard cost x uniform soft share) from the assumption file with scipy.stats.norm. It compares them with the draws at 1e-12 relative.
- Routed elsewhere by the lead: the homestead difference with the origins goes to V26. The retired take-up and veto columns (9 to 12) and r_dev_u (14) stay as they are; they go to V21 (TL7, D-1.43).
- Tests first: against the WP3c module the new tests gave 11 failed, 22 passed; with the fix, 33 passed (test_hazard_draws.py). The first targeted run after "QUIET OVER" hung at a 15-minute load of 48 (the judged bench) and was stopped. The rerun at 22:19 EST took 2.8 s.
- CHECKS: `make test lint` under the fulltest lock (taken 22:31, released after the run), 22:31 to 22:47 EST: pytest 6203 passed, 19 skipped; app 765; e2e 158; ruff, format (550 files), mypy (128 source files), import and call lint, lint-hex ok. EXIT 0.
- Lock note for the lead: while waiting, the documented stale check (lock older than 60 min) printed "stale lock removed" each round. Its `rmdir` cannot remove a lock that holds an `owner` file, so it removed nothing and only waited. That is harmless, but the message is misleading.
- WP3c FIX: commit "V20 WP3c FIX" (parent dae440d0e2302c6a9baadd8caa9526b816358622). STOP.

## WP3c FIX2 (lead, STATUS "V21 W1 answers" and "V21 W1-5 answers", 2026-11-15)
Field names agreed with V21; V20 owns b2p.fitted, and V21 does not edit it. Real values come at registration, after V11e; only a planted fixture is written here.
- `alpha_draws`: dict, county fips -> n rows of 4 floats in CLASSES order. n = 16 x `draws_points`, the draws of `hazard_draws.build` at `draws_seed`, in its order. NaN is unfit, -inf a zero target, and +inf is refused. `Fitted.alpha_array()` returns (n, 4). (D-1.3, DM4 vote: alpha solved per draw given beta_d.)
- `draws_seed` (whole number >= 0) and `draws_points` (2^k, k >= 2): the seed and m that alpha_draws was fitted on.
- `alpha`: the single alpha per class stays, as a summary only. The file carries `alpha_summary_label` = `ALPHA_SUMMARY_LABEL`, and load refuses a file without it.
- `shock_sd`: a list of 4 floats in CLASSES order, each >= 0 or NaN (Q-W3-4).
- `shock_shares`: [s_state, s_rpc, s_county], each >= 0 and summing to 1, plus `shock_shares_label`. For Alachua alone: [0, 0, 1], label `SHARES_ONE_COUNTY` = "not identified on 1 county (A3); Phase S fits ANOVA, shrunk (D-1.23)".
- Every field is required. load refuses a file that lacks any field ("lacks fields [...]") or has an unknown one (e_prior is not a fitted-file field). Both write and load check the shapes. The file sha covers every field.
- e_prior (item 4): NOT FOUND, and protocol.yaml is not edited. D-1.4 (c) says the sweep range "includes 0 (Freemark 2020 ...) and the opened study value", but no numeric range is written in 06-DESIGN.md, protocol.yaml or evidence/studies.yaml. Every studies.yaml beta_row elasticity is NOT FOUND: Buchler and Lutz 2024's 0.123 is a check-only semi-elasticity per zoning-code step with no capacity denominator, and Freemark 2020 and the Auckland rows are NOT FOUND too. So kind, params and source cannot be filled without choosing numbers. Adding a NOT FOUND entry would change the registered protocol sha (in the run hash), so it waits for the lead's word.
- For V21: hazard.Draws.shock is per county (n, counties), not per class, and `hazard_draws.build` takes one shock_sd. A per-class shock_sd needs a class axis on the shock or a rule for picking one sd. That is not built here; it is written for the lead.
- Tests first: 45 tests in test_fitted.py, red with the agreed names (43 of 44 failed before the code, and the unknown-field test was red before its check), then green. Hand mutants killed: the shares sum check, the whole shares check, the missing-field check, a shape fixed at 64 draws, and the seed sign check. An earlier full run on the first FIX2 shapes was stopped when the names changed (lock released).
- CHECKS: `make test lint` under the fulltest lock, 23:41 to 23:54 EST: pytest 6231 passed, 19 skipped; app 765; e2e 158; ruff, format (550 files), mypy (128 source files), import and call lint, lint-hex ok. EXIT 0.
- WP3c FIX2: commit "V20 WP3c FIX2" (parent 42d5d1ae514b0d62e30fe0f43507ddd4b5fe0d80). STOP.

## WP3c FIX3 (lead, STATUS "Shock sd pooled" and "e_prior registered", 2026-11-16)
1. Pooled shock sd (D-1.23: one shock per draw x [state + RPC + county], with no class axis; this corrects the earlier per-class call).
   - `fit_inputs.shock_sd` now also returns `pooled`: per draw, the square root of the class variances of the per-year logit offsets, weighted by each class's mean target units, over classes with at least 2 offsets, then averaged over draws (method of moments; `SHOCK_POOLED_NOTE`, estimate). It also returns `weights` (C,). The per-class values stay as a diagnostic.
   - In b2p.fitted, `shock_sd` is one pooled float (finite, >= 0), with `shock_sd_label` (must say estimate). `shock_sd_by_class` holds the 4 values in CLASSES order, with `shock_sd_by_class_label` = `SHOCK_BY_CLASS_LABEL` ("diagnostic, not used (D-1.23 shares the shock across classes)"). All four are required on load.
   - `hazard_draws.build` still takes one float.
2. e_prior, registered in validation/protocol.yaml (section before beta_floor, which stays last):
   - Values: kind uniform, low 0.0, high 0.4741, point 0.3075, numerator_type stock, horizon_years 5, quantity "living space (proxy for housing units)". The `derived` field shows the arithmetic; `source` and `label` are as the lead wrote (label point 0.3075).
   - Root find: stock-type, so it uses the D-1.4 primary path d ln(H0 + 5-year units), with the H0 / F5 check path logged.
   - Source check: the Buchler and Lutz working paper was opened on 2026-11-16 and every cite checked; printed page = PDF page.
     - Table 3 column (1), p.31: 0.123 (SE 0.034, municipality clusters, N 99,929); outcome the lead 5-year log change in living space.
     - Table 1, p.18: Zoning mean 2.50 (SD 0.92, 0 to 7.25).
     - Appendix A.1, p.38: the story-count code, 0.75 to 7.25. The lead's p.37 was off by one, and p.30 holds the authors' "10% to 1.2%" text.
   - Arithmetic: high = (0.123 + 1.96 x 0.034) x 2.50 = 0.4741. The lead first wrote 0.48 and corrected it after this session's check.
   - The protocol sha changed from 13485f6a39c086f3f3cd35648810d3ce32d2fd0ac6eeea793d79270a61143065 to 1ede06bae03249772f9fd14b730d271327fb3bf9ae7db4cbfb1294b4c897ba7e (validation/protocol.sha256). This is expected, and the sha is in every run hash.
   - Loader: `protocol.e_prior()` returns EPrior and `protocol.e_ppf(prior)` gives u -> e for hazard_draws column 15 (uniform, normal, lognormal_bounds). It refuses an edited file, a missing section ("NOT FOUND"), an unknown kind and bad params.
3. evidence/studies.yaml 1.2.0, the buchler_lutz_2024_zurich row:
   - It is re-cited (printed and PDF pages).
   - beta_row: elasticity 0.3075 at the mean story index (0.123 x 2.50), numerator_type stock, and a denominator stating the story-index percent change at mean 2.50 (derived).
   - The study is now derived: true, tag estimate, confidence low. It stays a check only (mixture_candidate false), so the case is still "c: estimate sweep" with 0 qualifying reforms.

Tests first:
- test_e_prior.py (15 tests) was red (13 of 13) before the loader and the section. It re-derives 0.3075 and 0.4741 from 0.123, 0.034 and 2.50.
- test_fit_inputs pooled tests were red (2), and test_fitted got new field cases (49 of 51 red).
- test_evidence_beta and test_evidence were updated on purpose (3 red, then green); test_protocol and test_preregistration gained the e_prior section.
- Hand mutants killed: weights dropped, pooled as a plain class mean, label checks off, the pooled sd range check, the protocol check removed in e_prior, low dropped from the uniform quantile (killed after a nonzero-low case), and the uniform bounds check.

CHECKS:
- Full `make test lint` under the fulltest lock, 00:08 to 00:25 EST (load up to 21.7): pytest 6256 passed, 19 skipped; app 765 passed. e2e had 157 passed and 1 failed: results.spec.ts D2b, a "Counties, sortable table" row not visible within 5 s. This session changed no app file (git status app is clean). The test passed twice when run alone (12.1 s and 13.2 s).
- The e2e failure stopped make before lint. `make lint` then found one quote-style format issue in fit_inputs.py (no logic change). After ruff format: `make lint` EXIT 0 (ruff, format with 551 files, mypy with 128 source files, import and call lint, lint-hex ok), and test_fit_inputs 31 passed.
- WP3c FIX3: commit "V20 WP3c FIX3" (parent 26f6b546815c859a070bf44c82a48aacd62ff7c8). STOP.

## WP3c FIX4 and FIX5 (lead, 2026-11-16; one commit, the two touch the same files)
The checker passed on FIX, FIX2 and FIX3: 240 tests, the e_prior numbers match the PDF at pp.18, 31 and 38, and 4 of 4 mutants were killed.

FIX4:
- `protocol.e_prior()` now refuses a uniform point outside [low, high], a numerator_type other than stock or flow, and a horizon <= 0.
- `fitted.fit_counties` (new, required) lists the counties the fit pooled over: distinct fips including the file's county. A one-county fit must have shock_shares [0, 0, 1] and the label SHARES_ONE_COUNTY; a many-county fit may carry fitted shares.
- docs/method.md section 20, "Builder response prior (D-1.4 (c))". It explains that the authors read 0.123 on p.30 as an elasticity ("10% to 1.2%"), but the regressor is a level change of a story index with mean 2.50. So the elasticity at the mean is 0.123 x 2.50 = 0.3075, our derivation, with 95% interval (0.123 -/+ 1.96 x 0.034) x 2.50 = [0.1409, 0.4741]. The section also gives the registered prior, the stock-type root find and the H0 / F5 check. A test reads the section.

FIX5 (STATUS "ADU rate registered", with the corrections the lead accepted):
- protocol.yaml adu_rate: kind uniform, u_column 27, per_year {low 9.333, point 10.154, high 19.154}, unit "ADUs per year in Gainesville", n_lots and per_lot NOT FOUND, plus the denominator text, derived, source and label.
  - low = 21 COs over 27 months; point = 44 COs over 52 months; high = 83 applications over 52 months; months counted as whole calendar months. The lead's 9.0 was a rounding error.
  - `protocol.adu_rate()` refuses an edited file, a missing section, a kind other than uniform, rates out of order or <= 0, n_lots and per_lot not set together, per_lot not equal to per_year / n_lots, a u_column outside 27 to 47, and a label not starting with estimate. `protocol.adu_rate_per_lot()` refuses while n_lots is NOT FOUND.
- adu_rate_u = dims column 27 (lead, STATUS "V21 ADU and new-plat answers"): `hazard_draws.ADU_RATE_COLUMN`, after the state and RPC shocks (16 to 26).
- fitted: `new_plat_units_per_year` (4 values >= 0, CLASSES order; the fit-year mean of BPS x (1 - s_exist); WP3 measured 99.82, 0.48, 0, 410.59) and `new_plat_label` = NEW_PLAT_LABEL ("new subdivisions and plats, not on existing parcels (D-1.42), estimate"). Both are required on load.
- Protocol sha: 1ede06bae03249772f9fd14b730d271327fb3bf9ae7db4cbfb1294b4c897ba7e (FIX3) -> a9f171b0... (adu_rate) -> 897ada1ba15903332d464b751a30bf6afd2502e9aa5214ef0dde4047b3a8aec8 (with u_column). It changes once more when n_lots is set.

Tests first:
- test_e_prior FIX4 cases and the method-note test were red, then green. One expected value in my own test was wrong: 0.1410 should be 0.1409, now fixed.
- test_fitted: fit_counties and new-plat cases (64 red at first).
- test_adu_rate: 17 tests, red at first.
- Hand mutants killed: the point range, the horizon and numerator_type checks, the one-county shares rule, the per-lot consistency, the rate order, the per-lot refusal, the label start, the new-plat checks, and the u_column range. The u_column test first passed for the wrong reason (a duplicate YAML key); it now replaces the value and matches the exact message.

CHECKS: the targeted suites gave 259 passed (e_prior, fitted, adu_rate, hazard_draws, protocol, preregistration, evidence_beta, fit_inputs), and ruff and mypy are clean. Two queued full runs were stopped unrun: one so the lead's additions could go in first, one because V28 held the lock. The full `make test lint` for this commit is the STEP 0 run after the main merge (lead GO V20, 2026-11-16), which covers this code.

## Merge of main, STEP 0, and the e0 denominator options (lead GO V20, 2026-11-16)

### Merge (steps 1 and 2 of the GO)
- `git merge --no-ff --no-autostash main` twice: 735c733 (main 9e7b7f8a, V11e merged) and 2d44190 (main 27f36336: NOTICE regenerated, V28 merged).
- One conflict, engine/b2p/envelope.py: kept both new fields (V20 `capacity_scale`, V11e `surface_parking`). The +10% run now scales V11e's setback- and coverage-bounded volume (footprint x stories / sq ft), never the new parking bound. Lead decision needed: should the surface-parking bound also scale? It is not a zoning capacity, so I left it unscaled.
- protocol.yaml: main changed only the assumption version text (1.11.0 -> 1.12.1, no value). The merged file was re-registered: sha 24ededef3211f2f2b7f0a2ef1f53052aad82f6d8389217c13b3c7138d61f9960 (from 897ada1b..., the FIX5 sha).
- Scratch data refreshed to main's inputs; main data was only read.
  - New scratch data.lock = main's 123 rows (aa96933b...) + the 30 V20-only rows (census-seq-vintages, fit-vintages, housing-units-pep) = 05c4d8819acbd22ff076d07e07b10bcf87e2e620e1b392a543bd5466f68665ae.
  - Main's zoning-rules object was cloned in (cp -c). The old scratch lock is kept as V20-scratch/data.lock.cf119db4.pre-v11e.
  - `b2p data build-store`: parcel_joins has lot_width_m, lot_depth_m and compat_dist_m. `b2p data verify`: ok, 153 rows.
- STEP 0 under the fulltest lock:
  - Run 1 (main 9e7b7f8a): 1 failure, test_notice_equals_render. That was main's own gap, fixed on main by c18bd66a after the first merge; merged.
  - Run 2: pytest 6484 passed. 3 app workbench tests (review-page x2, run-pages x1) failed "Unable to find role" at load 17, partly from this session's fit analysis running beside it. This is the same load flake seen before; no V20 app change.
  - Run 3 on a quieter machine: result below (CHECKS).

### e0 refit after V11e: nothing registered (stop rule)
Fit years 2016-2019, rollback >= y-1, stacked 1/4. Target: mean BPS x s_exist (L1): 560.68, 2.02, 0.75, 699.41. 1,024 draws (16 x 64, seed 42, b2p.hazard_draws). Atoms with no computable option are dropped (they carry no units). Scratch tools: v20_fit_e0.py, v20_treated.py, v20_cells.py (scratchpad, not committed).
- Before V11e (code e307783 exported read-only with git archive, old runs; county H0):
  - e0 0.00418 (replicate SE 3.5e-6) = capacity-bound 0.00263 + option-switch 0.00155; e_max 0.00419; beta_cap 0.0431; prior ceiling share 97%.
  - alpha: 1-unit unfit (no 1-unit option), 2-units -26.52 (SE 0.29), 3-4 units unfit, 5+ -0.956 (SE 0.0017). Pooled shock sd 1.224. Atoms kept 4,430 (weighted lots 1,108); five-year units U5 1,633.
- After V11e (code 735c733, county H0):
  - e0 0.01737 (SE 5.5e-6) = 0.00491 + 0.01246; e_max 0.01739; beta_cap 0.0809; ceiling share 94%.
  - alpha: 1-unit -0.808 (SE 0.0004), 2-units -44.93 (SE 0.57), 3-4 units unfit, 5+ -1.285 (SE 0.0014). Pooled shock sd 0.788. Atoms kept 23,801 (weighted lots 5,950); U5 3,592.
  - Why it moved: V11e's single_family_detached option and the filled baseline fields make about 5 times more lots computable (ADU eligible today 10,065 -> 46,392 per the lead). That gives the 1-unit class an option (1-unit alpha fitted), more lots that switch options at +10% (the option-switch channel 0.0016 -> 0.0125), and twice the five-year units.
- Lead decision (a) (team lead approved, STATUS "e0 H0 definition: team lead"): H0 = stock on the treated land. With (a), e0 = 0.988 > 0.4741, so the whole prior lies below the floor. Stop rule: nothing registered.

### e0 denominator options (builder output for the team lead, nothing registered)
Treated rule: today atoms (the shared today side) with some valid slot, base or +10%, whose units differ between the base and the capacity_scale 1.1 run. That is 1,925 / 1,914 / 1,921 / 1,968 parcels in 2016-2019; about a third are vacant.
Cell rule, proposed key `e0_treated_area` (scratch, not committed):
- 100 m cells in EPSG:3087 (NAD83(HARN) Florida GDL Albers, metres), aligned to the CRS origin. A parcel belongs to the cell holding its parcels-fgio point. A treated cell holds at least one treated parcel: 1,325 to 1,341 cells per year, about 4,700 parcels.
- (i-area) uses NAL TOT_LVG_AREA of residential parcels only (DOR use 000-009 with units). The first run counted every parcel, so one state parcel (13036-001-000, DOR 087, 268,563,964 sq ft, no units) and a college parcel (15505-000-000, DOR 084, 3.6 M sq ft) inflated H0 about 37-fold.
- New floor area = units x unit_sqft_multi 1,000 (existing key, estimate) for every redevelopment slot. For-sale 1-unit options price with unit_sqft_sf from sales (D-1.44), which the atoms do not carry.

| version | H0 | U5 (base, 5-year) | e0 (replicate SE) | e at beta = 0, 0.020, 0.040, 0.061, 0.081 | shape | e_min | e_max | prior floor / ceiling share |
|---|---|---|---|---|---|---|---|---|
| (a) treated parcels | 1,681 units | 360 units | 0.988 (0.0004) | 0.988, 0.977, 0.968, 0.960, 0.952 | falling | 0.952 | 0.988 | 100% / 0% |
| (i-units) treated cells | 5,458 units | 1,400 units | 0.304 (0.00005) | 0.304, 0.301, 0.298, 0.295, 0.293 | falling | 0.293 | 0.304 | 64% / 36% |
| (i-area) treated cells | 5.94 M sq ft (414 m2 per cell; study 2,104 m2) | 1.40 M sq ft | 0.284 (0.00005) | 0.284, 0.281, 0.278, 0.276, 0.274 | falling | 0.274 | 0.284 | 60% / 40% |
| county stock (old D-1.4) | 118,014 units | 3,592 units | 0.0174 (0.00001) | 0.0174, 0.0172, 0.0170, 0.0169, 0.0167 | falling | 0.0167 | 0.0174 | 4% / 96% |
| (b) flow (prior x H0/F5 = 18.69, [0, 8.86]) | - | 3,592 units | 0.573 (0.00007) | 0.573, 0.570, 0.566, 0.562, 0.558 | falling | 0.558 | 0.573 | 6% / 94% |

Shares: floor = P(prior e <= e(0)), ceiling = P(prior e > e_max), under the registered uniform prior [0, 0.4741].

How strongly beta is identified:
- In every version e(beta) is nearly flat. It moves by at most about 4% of its level over the whole search interval [0, beta_cap], and it falls rather than rises.
- beta_cap = 10 / sd(g) = 0.081 is small because the picked g has a very wide spread (sd about 124), so the D-1.39 search interval is short.
- Falling e: at a larger beta the per-draw alpha refit puts the hazard on the high-g lots, and their units grow less in proportion at +10%. So beta does not raise the simulated response here.
- As a result, the prior can barely move beta. Nearly every draw lands at the floor (beta 0) or the ceiling (beta_cap). Only the thin band between e_min and e0 (2% of the prior for (i-area)) maps to an interior beta, and there a larger e gives a smaller beta.
- (i-units) and (i-area) put the model's e near the study's point (0.30 and 0.28 against 0.3075), but beta still cannot be identified from this prior. That is the decision for the team lead: register e0 with the floor-dominated headline (D-1.39 d caveat), or revisit the D-1.39 search interval and the sign of e(beta) before any beta sweep is registered.

### FOR THE TEAM LEAD (merge and e0)
- Choose the e0 denominator: (a), (i-units), (i-area), the county stock or (b). Each was computed with the same draws and target. Under every option beta is weakly identified (see above).
- The capacity scale on V11e's surface-parking bound (left unscaled).
- Input shas for the registration once decided:
  - code 2d441908aa554b7a60c4b262262908642f47d454
  - scratch data.lock 05c4d8819acbd22ff076d07e07b10bcf87e2e620e1b392a543bd5466f68665ae
  - assumptions/fl-2026q3.yaml c8970a9c4b53e39fccd5be5955ecc8826e05fdf967b0ffdb2fe04825c71e9fd4
  - baseline-zoning.yaml a3d232f2a23fbb1a23de60d4e9d87559679dccc991b0673444f3581dc0a7c5dc
  - protocol.yaml 24ededef3211f2f2b7f0a2ef1f53052aad82f6d8389217c13b3c7138d61f9960
- ADU N (step 5) and the e0 registration (step 4) wait for this decision. new_plat_units_per_year (step 6) is in since FIX5.

### ADU N after V11e (step 5; computed read-only, not registered: it goes in with the e0 registration)
- Count: today's store run b9159afb9e3cd8af6502383fecb85a746e7d3da6b3215c86cb0450b85ca43dc4 (scenario adu-benchmark, scratch data.lock 05c4d881..., code 2d44190), option adu on the today side, joined to parcel_place GEOID 1225175 (Gainesville). Gainesville: 20,924 eligible, 63 missing_inputs, 18,034 not_allowed. Countywide eligible: 46,392, matching the lead's figure.
- N = 20,924. Why this count: the AHAC rates count ADUs in the City of Gainesville only, so the denominator is the model's ADU-eligible lots in the same city on today's parcels, after V11e filled the baseline fields (before V11e, 778 with 20,209 missing). The 63 lots still missing_inputs are not counted.
- Per-lot annual rates (per_year / N): low 9.333 / 20,924 = 0.000446, point 10.154 / 20,924 = 0.000485, high 19.154 / 20,924 = 0.000915. These are written to protocol.yaml adu_rate (n_lots, per_lot) at the registration, which changes the protocol sha once.

### Protocol sha on the canonical form (lead decision 2026-11-16, option b; found by V21)
- Problem: main relabels the axis sources "fl-2026q3.yaml 1.11.0" to "1.12.1" (V17's test_protocol requires the current version), and V29 brings 1.13.0. A raw-bytes sha refuses every such relabel.
- Fix: `protocol.canonical(text)` replaces only the token `fl-NNNNqN.yaml X.Y.Z` with `fl-NNNNqN.yaml <version>`, wherever it appears (12 axis source strings and one comment line). `protocol.sha` hashes the canonical UTF-8 text, and check and register_e0 use it. Every value, range, distribution, key, the file name and all other text stay covered.
- Tests first (test_preregistration.py), 3 red before the code:
  - a relabel to 1.13.0 passes;
  - refused: a value edit, other source text, the file name (fl-2026q4), a registered prior bound and a distribution kind;
  - canonical changes only the token.
  The raw-sha test became the canonical-sha test. A mutant with canonical() as the identity fails 7 tests.
- Re-registered once on main's merged text: 24ededef3211f2f2b7f0a2ef1f53052aad82f6d8389217c13b3c7138d61f9960 -> 3eec16ed16aecc2eb136d8cc88954034a6e2752a7ec360c50fefd00919cd98c0.
- The V20 protocol sha chain: 13485f6a (WP1 to FIX2) -> 1ede06ba (e_prior) -> a9f171b0 -> 897ada1b (adu_rate) -> 24ededef (merge relabel) -> 3eec16ed (canonical).
- Lead: no further main merge is needed (27f36336..11e74b0c is STATUS rows only). The surface-parking bound stays unscaled (lead decision, delegated). Steps 4 (e0 registration) and 5 (ADU N) are held for the team lead's choice of e0 denominator (the lead recommends (i-area)).

### CHECKS (merge, STEP 0 and the protocol fix)
- `make test lint` under the fulltest lock, 09:42 to 10:01 EST (load 18 to 27, other sessions): pytest 6491 passed, 19 skipped. App: 903 passed, 3 failed (review-page "focuses the pending rule...", run-pages "shows the committed version..." and "with a parent: the slow input check..."), each "Unable to find role". V20 has no app diff against main (`git diff main -- app` is empty). The two files then passed 3 of 3 alone at load 10 (56 of 56 each time), so these are load timeouts.
- The app failure stopped make before e2e and lint, so they were run on their own at 10:02: `pnpm -C app e2e` 158 passed; `make lint` EXIT 0 (ruff, format with 575 files, mypy with 128 source files, import and call lint, lint-hex ok).
- Earlier STEP 0 runs: run 1, 1 failure (main's NOTICE gap, fixed by merging main again); run 2, the same 3 app load flakes at load 17.

## e0 decision: what and why (STATUS "e0 denominator and beta", lead decision at the team lead's request, 2026-11-16; team lead may override)

What:
1. H0 = (i-area): the NAL residential living area (TOT_LVG_AREA, DOR use 000-009 with units) in the whole 100 m cells (EPSG:3087, origin-aligned) that hold at least one treated parcel. New floor area = five-year units x unit_sqft_multi. The rule is committed as `e0_treated_area` in validation/protocol.yaml, one comment line per field (b2p.e0_area.cell_rule).
2. beta point = 0, with a labelled sensitivity sweep over [0, beta_cap] reported beside every headline, noted "beta not identified by the study elasticity; sensitivity shown". It is registered as `beta_rule` (point 0, sweep_points 5, the note; protocol.beta_rule). The D-1.39 floor and ceiling two-point mapping is not used for beta draws. hazard_draws.build(beta=0.0) fixes beta and still draws e at column 15.

Why (quoting the STATUS row):
- Same quantity as the study. Buchler and Lutz WP Table 3 p.31 measures living space on the upzoned 100 m cell relative to that cell's own living space (Table 1 p.18: Floorspace mean 2,104 sq m per cell). With (i-area) the model gives e0 = 0.284 (replicate SE 0.00005) against the study point 0.3075, inside the registered prior [0, 0.4741].
- The other denominators measure other quantities. (a) treated parcels gave 0.988, outside the prior; the county stock gave 0.017 and (b) flow 0.573. Our cells hold less floor space (414 sq m mean against 2,104 sq m), which is labelled.
- beta. e(beta) is nearly flat and falling, 0.284 to 0.274 over [0, beta_cap = 0.081], so the study cannot identify beta. The D-1.39 prior mapping would put about 60% of the draws at beta 0 and 40% at beta_cap with almost nothing between: an arbitrary two-point mix. At beta 0 the model already matches the study (0.284 against 0.3075), so 0 is the evidence-consistent point, and the sweep shows the honest range.

Measured with the engine (b4a2a451, tools/v20_e0.py, scratch data.lock 05c4d881, 1,024 draws, seed 42; it reproduces the scratch value):
- e0 = 0.28407 (replicate SE 5.1e-5) = capacity-bound 0.08103 + option-switch 0.20304.
- Five-year units on the treated cells: 1,400.4 (base) and 1,601.9 (+10%).
- H0 = 5,942,090 sq ft (stacked mean of 5.94, 5.91, 5.91 and 6.00 M); 1,325 to 1,341 treated cells per year, 414 sq m of residential living area per cell.
- Labelled sweep at beta = 0, 0.0202, 0.0405, 0.0607, 0.0809: e = 0.2841, 0.2810, 0.2785, 0.2761, 0.2737.
- alpha at beta 0 (mean over draws, replicate SE): 1-unit -1.127 (0.0; at beta 0 the hazard does not depend on g, so alpha is the same in every draw), 2-units -8.259 (0.0005), 3-4 units unfit (target 0.75 above its units at stake), 5+ -1.484 (0.0012).
- Pooled shock sd 0.788 (D-1.23); per-class diagnostic 0.262, 0.965, NaN, 1.030.

ADU N writer: `protocol.set_adu_n(n_lots, run_hash)` writes n_lots, n_lots_run and per_lot = per_year / n_lots once and re-registers. Tests first, 3 red: it refuses a second set, n_lots <= 0 and a malformed run hash. Two mutants killed.

### TEAM LEAD REVIEW (V20, every fitted or chosen value)
| value | file:key | source | official / estimate / fitted | what changes if edited |
|---|---|---|---|---|
| e0 = 0.28407 (SE 5.1e-5) | validation/protocol.yaml beta_floor.max_g@1.0.0.e0 (at registration) | fit on 2016-2019 fit-year atoms, b2p.e0_area | fitted | the floor of the elasticity; it is never changed after registration (D-1.39) |
| H0 = residential living area of the treated 100 m cells | validation/protocol.yaml e0_treated_area | team lead choice (i-area), WP Table 3 p.31 / Table 1 p.18 | estimate (design choice) | e0; another denominator moves e0 a lot (0.017 to 0.988 across the options) |
| cell size 100 m, EPSG:3087, origin-aligned | protocol.yaml e0_treated_area.cell_m, crs, origin | the study's 100 m raster cells | estimate (matches the study's unit) | the treated area and H0, so e0 |
| residential living area = DOR 000-009 with units >= 1 | protocol.yaml e0_treated_area.residential_use_codes, min_units | DOR NAL Users Guide codes; the study's living space | estimate | H0 (it excludes state and college parcels such as 13036-001-000, 268.6 M sq ft) |
| two residential lists, on purpose: e0_treated_area 000-009 (with 003) vs assumption key residential_use_codes [0, 1, 2, 4-9] (without 003) | protocol.yaml e0_treated_area.residential_use_codes; assumptions/fl-2026q3.yaml residential_use_codes (V29) | e0: the study's living space of all dwellings on the cell (WP Table 3 p.31), and 003 apartments are dwellings; the map: FDOR 2026 Users Guide Residential heading p.5, which files 003 under Commercial | estimate (e0) / official heading (map) | dropping 003 from e0 would lower H0 and change e0 (re-registration); adding it to the map would change the per-1,000 denominator. LEAD DECISION 2026-11-16 (delegated): keep both |
| new floor area per unit 1,000 sq ft | assumptions/fl-2026q3.yaml unit_sqft_multi | existing key ("MBTA Communities compliance model unit size convention") | estimate | the numerator, so e0; for-sale 1-unit options price with unit_sqft_sf from sales (D-1.44), not used here |
| beta point = 0 | protocol.yaml beta_rule.point | team lead choice (e(beta) flat, beta not identified) | estimate (design choice) | every headline; the sweep shows the range |
| beta sweep: 5 points on [0, beta_cap = 0.0809] | protocol.yaml beta_rule.sweep_points; beta_cap = 10 / sd(g) (D-1.39 b) | TL13 beta_cap | estimate | the sensitivity rows beside each headline |
| e_prior uniform [0, 0.4741], point 0.3075 | protocol.yaml e_prior | Buchler and Lutz WP (0.123 x 2.50), Freemark 2020 | estimate, derived | recorded; with beta = 0 it no longer maps draws to beta |
| shock sd 0.788 pooled | fitted file shock_sd (at the real file) | method of moments, fit years (D-1.23) | fitted | the hazard's shock spread |
| shock shares [0, 0, 1] | fitted file shock_shares | SHARES_ONE_COUNTY (one county) | estimate | the shock split (Phase S fits ANOVA) |
| ADU rate 9.333 / 10.154 / 19.154 per year | protocol.yaml adu_rate.per_year | Gainesville AHAC IRR 2023 and 2025 p.9 | estimate (official counts, our rates) | the ADU hazard |
| ADU N = 20,924 lots | protocol.yaml adu_rate.n_lots (at registration) | store run b9159afb..., Gainesville ADU-eligible after V11e | fitted (model count) | the per-lot ADU rate (0.000446 / 0.000485 / 0.000915) |
| new-plat units 99.8 / 0.5 / 0 / 410.6 per year | fitted file new_plat_units_per_year | BPS x (1 - s_exist), fit years | fitted | the new-plat line outside the parcel hazard (D-1.42) |

### Registration (lead confirmed the input shas 2026-11-16 after recomputing them)
Inputs:
- code b4a2a45100816b24e97296566ea589844fb1b281
- scratch data.lock 05c4d8819acbd22ff076d07e07b10bcf87e2e620e1b392a543bd5466f68665ae
- assumptions/fl-2026q3.yaml c8970a9c4b53e39fccd5be5955ecc8826e05fdf967b0ffdb2fe04825c71e9fd4
- assumptions/baseline-zoning.yaml a3d232f2a23fbb1a23de60d4e9d87559679dccc991b0673444f3581dc0a7c5dc
- protocol (canonical) 8ba2a623209cacdcaf72b389fe96f02b6ae01e4f76b4723b89b0741ed482ead6

Steps:
1. ADU N: `protocol.set_adu_n(20924, b9159afb9e3cd8af6502383fecb85a746e7d3da6b3215c86cb0450b85ca43dc4)`. n_lots 20,924; per_lot low 0.000446, point 0.000485, high 0.000915. Protocol sha -> 570ad245681489831f18ddec561aeaf51c0bbdbe1d8cc2894c124f3cb7f7402a.
2. e0: `protocol.register_e0` for max_g@1.0.0: e0 0.28407194708753136, capacity_bound 0.08103, option_switch 0.20304, numerator stock_floor_area, change 0.1, shock_sd 0.788, fit_years 2016-2019, u0 and u1 the treated-cell five-year units. The atoms text names the denominator, H0, SE and the input shas; by_class is null (a shared floor-area stock has no per-class elasticity). Protocol sha -> 7e290841fc7a904f8ff8ec7597957b72c65caca091f82fe3abf4ea64aab1fde8.

The values were written from the engine measurement record (tools/v20_e0.py without --register on b4a2a451, finished 12:13 EST). The measurement is deterministic (seed 42, fixed inputs), so it was not run a second time.

Tests that assumed the pre-registration state were updated:
- test_preregistration: beta_floor now asserts the measured row, and its writer tests run on a copy with beta_floor reset to NOT FOUND.
- test_adu_rate: it asserts n_lots 20,924 and the run id, and the refusal and writer tests run on copies with N NOT FOUND.

### Merge of main ed85038b (V29, assumptions 1.13.0) and the e0 record (lead question 2026-11-16)
- `git merge --no-ff --no-autostash main` -> 59b88b90456cb2a21983b028e8fba13fb67345a9, no conflict. protocol.check stays 7e290841 (canonical form; 1.13.0 relabels no protocol text).
- Is the e0 record's assumptions sha (c8970a9c, 1.12.1) checked at run time? No: it is provenance only.
  - It appears only in the free-text `atoms` field of beta_floor (validation/protocol.yaml:295).
  - The beta_floor readers are engine/b2p/fitted.py:258 (whether e0 is measured, for a fitted file's registration) and engine/b2p/protocol.py:351-353 (register_e0 rewrites the section). Neither parses the shas.
  - The only assumptions-hash comparison in the engine is engine/b2p/calibrate.py:103, a calibration manifest against its own set, unrelated to e0.
  - New test test_fitted.py::test_the_e0_record_shas_are_provenance_only: the live 1.13.0 sha differs from c8970a9c, and a fitted file still writes and loads against the live protocol.
- Did a used value change? No, so e0 is not re-registered.
  - 1.13.0 adds only residential_use_codes [0, 1, 2, 4, 5, 6, 7, 8, 9] (no drawn key). It feeds the per-1,000 map denominator only (engine/b2p/pipeline.py:1402 and 2095), not eligibility, atoms or draws.
  - e0's inputs (unit_sqft_multi 1000, the drawn keys, seed 42, the fit-year atoms, BPS, NAL) are unchanged. The run hash of a new run changes (the assumptions hash names a run); the values do not.
- FOR THE TEAM LEAD, a consistency choice:
  - e0_treated_area counts residential living area on DOR 000-009, which includes 003 (multi-family of 10 units or more).
  - V29's cited residential_use_codes leaves 003 out, because the FDOR guide lists it under Commercial (2026 Users Guide p.5).
  - For the study's living space (all dwellings on the cell, WP Table 3), keeping 003 matches the quantity, and I recommend keeping it.
  - If the team lead prefers the FDOR heading, H0 and e0 change and the registration is redone. It is not changed without a decision.
- 003 decision (lead, delegated 2026-11-16): keep 003 in e0_treated_area. A comment line on the key names both lists. Protocol sha 7e290841 -> ae22ac05257f1dc15b46a31a125ce653fb78629305e91509da4e91b212c790f8 (comment only; e0 and every value unchanged, no re-registration of e0).

### TEAM LEAD REVIEW fixes (lead decision, delegated 2026-11-16; report only, e0 not re-registered)
- r2 H0, kept. The study's Table 3 notes define the outcome as "the lead 5-year log change in square meters of living space" (Buchler and Lutz WP, printed p.31, PDF p.31). Table 1 (p.18) gives Floorspace, the total living surface in sq m per raster cell, mean 2,104. e0 under each denominator option, same draws, target and atoms (2016-2019, 1,024 draws, seed 42), all NOT REGISTERED except (i-area):

| option | H0 | e0 (replicate SE) | status |
|---|---|---|---|
| (a) treated parcels | 1,681 units | 0.988 (0.0004) | not registered |
| (i-units) treated cells, units | 5,458 units | 0.304 (0.00005) | not registered |
| (i-area) treated cells, living area | 5,942,090 sq ft | 0.28407 (0.00005) | REGISTERED (e0_treated_area) |
| county stock (D-1.4 before the amendment) | 118,014 units | 0.0174 (0.00001) | not registered |
| (b) flow | - | 0.573 (0.00007) | not registered |

- r6 unit_sqft_multi 1,000 (assumption key; its source is "MBTA Communities compliance model unit size convention, per project research notes", estimate): kept as registered. Labelled sensitivity, e0 recomputed exactly from the registered five-year units (U0 1,400.38, U1 1,601.90, H0 5,942,090 sq ft): e0 = ln((H0 + s U1) / (H0 + s U0)) / ln(1.1). At s = 1,000 it reproduces the registered 0.28407, which checks the formula.
  - NAL Alachua living area per multi-family unit, parcels built 2016 to 2026 (current roll, official NAL fields TOT_LVG_AREA and NO_RES_UNTS; our ratio, estimate):
    - DOR 003 and 008 together: 1,446 sq ft per unit (107 parcels, 7,441 units) -> e0 sensitivity 0.377;
    - DOR 008 only (fewer than 10 units): 1,094 sq ft -> e0 0.305;
    - DOR 003 only: 1,451 sq ft.
  - NAL TOT_LVG_AREA of an apartment building may include shared heated area (corridors), so 1,446 is an upper bound on the unit size.
  - The 2-year recent-build window (recent_build_window_years, built 2024 to 2026) is unstable: 6,177 sq ft per unit over 22 parcels (units under-counted on complexes still finishing). It is not used.
  - All the sensitivities stay inside the registered prior [0, 0.4741].
- r8: beta_cap and capacity_bound are DIFFERENT quantities that happen to be close.
  - beta_cap = 10 / sd(g) = 0.080924 (D-1.39 b; the parcel-weighted sd of the picked g on the fit-year atoms, about 123.6). It is the top of the beta search and sweep interval.
  - capacity_bound = 0.081035 is the part of e0 from the capacity-bound channel (the base pick held, its units at +10%; D-1.39 a), an elasticity.
  - Their closeness (difference 0.0001) is a coincidence. Rounding rule in this report: elasticities to 5 decimals in the registration record, 3 in prose; beta_cap to 4 significant figures (0.08092).
- r9 e_prior upper bound 0.4741. Derivation and source:
  - (0.123 + 1.96 x 0.034) x 2.50 = 0.18964 x 2.50 = 0.4741.
  - 0.123 and 0.034: Buchler and Lutz WP Table 3 column (1), printed p.31 (PDF p.31), the coefficient on the change in the story-count zoning index and its SE clustered by municipality.
  - 2.50: Table 1, printed p.18, the mean of the index (Appendix A.1, p.38, defines it in stories).
  - 1.96: the two-sided 95% normal quantile.
  - Label: derived, estimate. The arithmetic is ours (a semi-elasticity per story-index step converted to an elasticity at the mean); the authors do not state an elasticity.
  - Written in validation/protocol.yaml e_prior.derived and docs/method.md section 20.

### e0 re-measure after V11e-fix (lead decision (a), delegated 2026-11-16): provenance, no re-registration
- Merge of main 1e1e872a: no conflict. Assumptions 1.13.1 (builder_margin_for_sale 0.1569); protocol.yaml only bumps the version token, which the canonical form absorbs, so the protocol still checks at ae22ac05257f1dc15b46a31a125ce653fb78629305e91509da4e91b212c790f8.
- Scratch data refreshed: lock 08bc7ea268dbea7dca819c7c2a7975819dfa857f4fee528f1823f6e9263e5c2c = main d4dfbfa4 (125 rows; zoning-rules 1a4393a8 and impact-fees cloned) + the 30 V20 rows. Store rebuilt; verify ok (155 rows).
- New fit-year folders, rebuilt on the new source lock (not cached): 2016 847369e0, 2017 9cabc266, 2018 90138b16, 2019 8eee30ae. New run pairs on code ac2f7e27 with assumptions 1.13.1 (hash a614caf8); the old runs were 735c733 / 1.12.1. Then tools/v20_e0.py on HEAD (646 s).
- Result: e0 = 0.28407194708753136 (SE 5.1e-5), bit-identical to the registered value (difference 0.0 SE). capacity_bound, option_switch, U0 1,400.38, U1 1,601.90, H0 5,942,090 sq ft, the treated cells, alpha at beta 0 and the 5-point sweep are all unchanged.
- Why it is identical: at beta 0 the hazard does not depend on g, so a lot's units change only if its max-g option flips. The for-sale margin (0.1569) moves g for the for-sale options but flipped no pick on the stacked fit-year atoms, and the zoning-rules refresh changed no envelope on them (same units and classes).
- Decision rule (within 2 SE): keep the registration ae22ac05; this re-measure is provenance. No STATUS re-registration row is needed.

### CHECKS (final)
`make test lint` on the merged code (main 1e1e872a), under the fulltest lock, 16:39 to 16:58 EST: pytest 6723 passed, 19 skipped; app 990 passed; e2e 161 passed; ruff, ruff format (586 files), mypy (132 source files), import and call lint, lint-hex ok. EXIT 0.

READY: unblocks V21, V26

## V20-fit: the real fitted-parameter file writer (lead GO V20-fit 2026-11-16; branch v3/V20-fit from main 76d96a70)
Gap closed: main had no real Alachua fitted file and no code wrote one. The V20 report had said the real file is written at the e0 registration, but only the planted test fixture was ever written.
- `b2p fit write-fitted --pairs <json {year: [base run, plus run, fit-year data]}> [--out <folder>]` (b2p.fit_write.cli; `cli.build_parser()` split out of main for the test). It writes validation/fitted/<fips>-<sha>.json, bound to the registered protocol sha.
- Contents (planted False):
  - alpha_draws: the beta 0 rows, n = 16 x 64 = 1,024 draws at simulation_seed 42.
  - alpha_draws_by_beta: the 5 betas of the registered sweep, evenly on [0, beta_cap = 10 / sd(g) = 0.080924], each refitted per draw so the BPS target is matched at that beta (D-1.3).
  - The pooled shock sd 0.788 with its per-class diagnostic; shares [0, 0, 1].
  - new_plat 99.82 / 0.48 / 0 / 410.59.
  - NB k, units per building and rho_y as WP3 measured them.
  - e_to_beta flat [(0, 0), (0.4741, 0)], because the registered beta rule is point 0.
  - The data.lock sha and the code sha.
- Schema agreed with V21 (its message 2026-11-16):
  - `alpha_draws_by_beta: dict[str, dict[str, list[list[float]]]] | None` (repr(beta) -> fips -> n x 4) and `beta_sweep_label` (fitted.SWEEP_LABEL).
  - A real file must carry both, with exactly beta_rule.sweep_points betas, rising from 0, and the "0.0" rows equal to alpha_draws.
  - V20-fit owns fitted.py; V21 reads the fields and does not add them.
- The fit-year helpers moved from tools/v20_e0.py into b2p.fit_write (targets, year_pair, keep_live, draws_subset, pooled_shock); the tool imports them.
- Tests first (test_fit_write.py, 13 tests, red at collection before the module):
  - alpha_by_beta matches the target at every beta and draw (1e-9);
  - the sweep betas follow the registered rule;
  - a real file needs the sweep;
  - the by-beta fields round-trip;
  - refusals: not rising, beta < 0, wrong rows, wrong county, a non-float key, beta 0 rows differing from alpha_draws;
  - the CLI parses;
  - assemble builds a valid real record.
  My own assemble test first compared NaN rows with dict equality; it now uses a NaN-aware compare.
- Bench (builder timing, not judged; load 49 to 121 on the shared Mac): `b2p fit write-fitted` on the real 2016-2019 pairs (scratch lock 08bc7ea2): 417.8 s wall, 279.5 s user, peak RSS 2.7 GB.
  - The bench file loads as a real file. Mean alpha over draws at beta 0 / 0.0809: 1-unit -1.127 / -0.793, 2-units -8.26 / -46.84, 5+ -1.484 / -1.275. 3-4 units is unfit in 1,023 of 1,024 draws.
- Next: after V26 merges (pass_rule, protocol sha 3c2a6fa8), merge main and write the real file under the final sha; then the full suite under the lock.

### V20-fit: the real file under the final protocol sha (lead GO after V26 merged, 2026-11-16)
- Merged main 4e25b091 (V26: pass_rule, protocol sha 3c2a6fa8) into v3/V20-fit as f4041613, `--no-ff`, no conflicts.
  - The only fit-path change is fit_year.py: the vacant-code rule now comes from b2p.vintage_build (same table; lead and V26 checker: codes identical over all 1,000 codes).
  - Targeted suites on the merged code: 194 passed.
- Rebuilt the 2016-2019 fit-year folders and base/+10% pairs on the merged code (scratch lock 08bc7ea2).
  - Run ids changed (V26 manifest fields), but every today.parquet is byte-identical to the earlier runs (8 of 8 sha256 equal).
- Wrote the real file with `b2p fit write-fitted --pairs <pairs json>`:
  - `validation/fitted/12001-7bef479587d5a0578bda0e4fa10a467175ec513825fded365cc4ccd4e0609e9a.json` (614 KB; the name holds the file sha256).
  - protocol_sha 3c2a6fa8..., code_sha f4041613..., data_lock_sha 08bc7ea2..., planted false, 1,024 draws (16 x 64, seed 42).
  - 5 sweep betas 0 to 0.080924 (beta_cap = 10 / sd(g)), shock sd 0.78760, 23,801 atoms kept; one class cell (3-4 units) unfit at beta 0.
  - b2p.fitted.load reads it as a real, registered file. Every alpha value equals the bench file; only code_sha and protocol_sha differ.
- Bench (builder timing, not judged; load 11 to 16 on the shared Mac): 387.5 s wall (prepare 40.9 s, alpha sweep 341.2 s), 270.9 s user, peak RSS 2.8 GB.

### fit-vintages H.15 fetch fix (lead, 2026-11-16: main's `b2p data fetch fit-vintages --counties 11` failed with "the H.15 package has no H15/H15/RIFSPBLP_N.M column")
- Cause: not a layout change. The live package read at 19:30 EST has the same label rows as the test fixture ("Unique Identifier: " row with H15/H15/RIFSPBLP_N.M, "Time Period" row with RIFSPBLP_N.M), and the unchanged parser read it: 96 months, 2025-11 = 7.00.
  - The DDP builds the package on request; main got a 200 body without the series once. That body was deleted after the parse, so it was not kept.
- Fix (layers/fit-vintages/fetch.py), tests first (5 new tests, 4 failed before the fix):
  - A body without the series is fetched again, 3 tries in all, 5 s then 10 s apart (estimate).
  - The refusal now quotes the first 120 characters of what came back.
  - The series is found by its full id in the Unique Identifier row (the old layout, unchanged). Only when a package has no such row, it is found by the short id in the Time Period row. An identifier row naming other series still refuses.
  - A fixture of the live 2026-11-16 label rows is pinned.
- Live check: the fetch function into a throwaway folder (not the V20-scratch lock) read 66 rows; prime 2019-2024 = 4.75, 3.25, 3.25, 6.95, 8.50, 7.81 percent.
- Command for main: `b2p data fetch fit-vintages --counties 11`.

### CHECKS (V20-fit, final)
- Merged main f6a44d70 (lead fetch of census-seq-vintages and housing-units-pep) as 50eea8e4, no conflicts.
  - Main's new per-input lock rows equal the scratch lock 08bc7ea2 rows (same sha256). Only the two layer rows differ (fetched_at and part sha), so the fit inputs are the same data.
  - fit-vintages is not yet on main; it waits for this branch (H.15 retry).
- Full `make test lint` under the lock, 50eea8e4, scratch data (lock 08bc7ea2), load 22 to 41 on the shared Mac:
  - pytest 6818 passed, 18 skipped; vitest 1065 passed, 28 skipped; e2e 226 passed.
  - The first lint run stopped at `b2p data notice --check`: the scratch NOTICE was stale after the earlier scratch refresh (impact-fees row). It is a scratch file only. Rendered again; `make lint` then passed (ruff, format, mypy 139 files, import and call lint, uv lock digest, NOTICE, types, typecheck, lint:hex).
  - The earlier run of the same tests before the laptop pause stopped only at a missing app node_modules (installed from the lockfile).
- The fitted file is a validation file, not data: 614 KB, committed, sha256 in its name (7bef4795).
- Nothing pushed, nothing merged to main.

### Strict JSON fitted file (lead merge hold, 2026-11-16)
- The lead asked about 6,139 NaN in the fitted file. They were the quoted string "NaN" (allow_nan=False), so strict parsers already read the file; JS read them as strings.
  - Where they were: 3-4 units alpha unfit in 1,023 of 1,024 draws (alpha_draws 1,023, alpha_draws_by_beta 5 x 1,023) and shock_sd_by_class[3-4 units] (1, a diagnostic only).
- Engine path: an unfit (NaN) alpha becomes -inf in hazard_draws.with_alpha and in V21's hazard_run.beta_sweep, and hazard.Draws refuses a NaN alpha. logistic(-inf) = 0, so the cell adds 0 units.
  - New test: an unfit class gives exactly 0 units, every unit count finite, and Draws refuses the NaN alpha.
  - The run-level label for an unfit class in run.json belongs to V21's hazard_run (sent to the lead).
- Fix, tests first (3 tests; the null round trip and the label failed before the fix):
  - Schema 2: NaN is written as JSON null; inf and -inf keep their text.
  - Every file carries the fixed alpha_unfit_label.
  - load refuses any non-JSON constant and a missing label.
- New real file: `validation/fitted/12001-89a31e50b8c3aff02ebb074e02dbac283cc587db749f93de67011b8db06cd1f9.json`.
  - protocol 3c2a6fa8, code e5982628, lock 08bc7ea2; 0 NaN tokens; JS JSON.parse reads null.
  - Every value equals the schema 1 file 7bef4795 (removed); only schema, code_sha and the label differ.
- Bench (not judged, load 12 to 15): 678.9 s wall, 368.6 s user, 2.0 GB peak. Slower than 387.5 s under heavier system time on the shared Mac; the writer code is unchanged.
- Targeted tests: test_fit_write, test_fitted, test_preregistration, test_hazard_draws, test_e0_area, test_hazard: 190 passed. ruff, format and mypy (139 files) clean.

### Option-switch alpha rule (lead question after V21's real 2.x run, 2026-11-16)
- V21's run shows a missing-middle bill minus today of median -474 units. The lead asked which alpha a parcel gets after its max-g option switches class.
- Answer (sent to the lead and to V21): e0 and V21 use the same registered rule, 06-DESIGN D-1.1 option rule: "the option with the highest g in that draw (ties broken by a fixed option order); its class's alpha applies; options are never summed".
  - In e0 the +10% pick is re-made by max g (engine/b2p/e0_area.py:162, engine/b2p/fit.py:164).
  - The pick's class and units are set at fit.py:130-135; alpha is read by that class at fit.py:192-195 (NaN read as -inf).
  - option_switch = e - capacity_bound (e0_area.py:182), the net change in units over all classes, and positive under a uniform +10%.
- The bill's negative sign comes from the scenario under the same rule. 1-unit lots switch to 2-unit options (mean alpha -8.26) and 3-4 unit options (unfit in 1,023 of 1,024 draws, so 0 units). Mean alpha: 1-unit -1.13, 5+ -1.48.
  - D-1.1 sends 5-6 unit options to the 5+ alpha (3-4 only as a sensitivity); V21 is asked to check that.
  - A fallback for the 2-unit and 3-4 unit classes is a team-lead design decision.
- The class-transition diagnostic (units by base to +10% transition) was lost in the laptop restart; not rerun.

READY: unblocks V21

## V20-fit: pooled 2-4 unit hazard class (lead CONTINUE and LEAD DECISION 2026-11-19, team lead may override)

### Registered rule (written and committed before the real fit)
- validation/protocol.yaml gains `option_class_rule` (version 1.0.0), before beta_floor. Commit 5b473436, protocol sha 2dd3bfabab5b73d64b83e210188d33215521de0180a95a0b0cd85497be2af026 (was 3c2a6fa8).
- Rule: in every draw the option with the highest g carries the parcel's hazard (D-1.1). Its BPS class picks the hazard class: 1-unit -> 1-unit; 2-units and 3-4 units -> "2-4 units pooled"; 5+ units -> 5+ units. A parcel whose pick switches class (today to policy, or base to +10% in e0) takes the alpha of its new pick's hazard class.
- 5 to 6 unit options are BPS class 5+ and take the 5+ alpha (D-1.1).
- Label: estimate. Chosen after the per-class fit, not pre-registered: 2-units alone fits mean alpha -8.26 at beta 0 and 3-4 units alone is unfit in 1,023 of 1,024 draws (Alachua fit-year BPS targets 2.02 and 0.75 units a year).
- The registered beta_floor e0 (per-class rule) is not changed (D-1.39).
- Reader: `protocol.option_class_rule()` refuses an edited file, a missing section, a missing class and any other map.
- Sealed-read guard: passrule.APPROVED_SHA set to 2dd3bfab in its own commit 44955686 (lead approved 2026-11-19, option_class_rule 1.0.0). No sealed read has run.

### Code (tests first: 17 new tests in test_fit_write.py, red before the code)
- b2p.fit_write: `pool_2_4(atoms)` moves 3-4 unit options into the 2-unit cell; `pool_target(t)` puts 2-units + 3-4 units in that column and 0 elsewhere; `pooled_by_beta(...)` fits the pooled alpha per draw at each sweep beta on the same atoms, draws and shock sd. Other cells get target 0 (not refitted), which saves their Newton work; a test shows a cell's alpha depends only on its own atoms and target.
- b2p.fitted schema 3: `alpha_pooled_2_4_by_beta` (beta -> fips -> n values, same betas as alpha_draws_by_beta) and `pooled_2_4_label` (POOLED_LABEL). Required in a real file; checks: same betas, one county, n values, no +inf.

### Real file
- Scratch rebuilt (V20-scratch was removed after the V20-fit merge): main's data objects cloned (cp -c), Parcels.gdb linked to bill2parcel/data, main data.lock copied; scratch lock c59fdc5f84383ada05265b1aa1d30bdd9c29715a6e42c65c4fd090787676a6bc (154 rows); store built, verify ok. Fit-year folders and base/+10% pairs rebuilt on merged code (main 5f5ca021).
- `b2p fit write-fitted` wrote validation/fitted/12001-08bf6800e4f0dc037d7092069cc585d616dd54b85a5dd59eaeb22bfefc09095b.json (732 KB): schema 3, protocol 2dd3bfab, data lock c59fdc5f, planted false, 1,024 draws (16 x 64, seed 42). code_sha 44955686: the fit ran on 5b473436; 44955686 landed during the run and changes only passrule. b2p.fitted.load reads it as a real file. The 89a31e50 file is removed (written under the old protocol sha).
- Reproduction: every per-class alpha at every beta equals the 89a31e50 file within 5.4e-13, same null cells; shock sd 0.7875953235936219 identical; beta_cap 0.080924, 23,801 atoms kept.
- Pooled 2-4 alpha (1,024 draws, 0 unfit at every beta):

| beta | mean | sd over draws |
|---|---|---|
| 0 | -7.9442 | 0.0126 |
| 0.020231 | -14.1853 | 10.6202 |
| 0.040462 | -23.8526 | 23.8640 |
| 0.060693 | -33.7811 | 37.1474 |
| 0.080924 | -43.7781 | 50.4358 |

- Bench (builder timing, not judged; load 12 to 25 on the shared Mac): 1,207 s wall (prepare 128 s, 4-class sweep 778 s, pooled sweep 291 s), 622 s user, peak RSS 2.75 GB.
- Not done: e0 under the pooled rule (diagnostic only) was not run.

READY: unblocks V21

## V20-fit after the Dropbox outage (2026-11-21): rebuild and re-measure on FGIO parcels 2026-11-18 (team lead decision 2026-11-22)

### Rebuilt (old hashes lost)
- The replayed 4dfc00ec was partial: it held only early drafts of smooth.py and test_smooth.py. Rebuilt from the session record:
  - Solver fix (was 0cc6bf94): saturated-class test first, 22/22 green.
  - Rule 2.0.0 text with the formula line, method id, beta notes and floor note; smooth_max@2.0.0 in methods_default and the pass_rule copy; protocol.option_rule; fitted schema 4; fit_write smooth fit and smooth e0 (was 4dfc00ec and 7d8279eb).
- Merged main 9bcf58b.
- New: register_e0(remeasure=<reason>, superseded=<label>, on=<ISO date>), tests first.
  - It replaces a measured e0 only with a reason, a label and a date. The old numbers stay under superseded with label, date and reason.
  - A method that left methods_default but has a row (max_g@1.0.0) may be re-measured, never newly added.
- Scratch: V20-scratch's Parcels.gdb was an 11 GB directory copy, identical to main's. It is moved aside to V20-scratch/Parcels.gdb.copy-20261122 (not deleted) and replaced by a symlink to bill2parcel/data/Parcels.gdb. Lock = main 9bcf58b data.lock; verify ok, 191 rows.

### Re-measure (1,024 draws, seed 42, fit years 2016-2019)
- nal-prior-dor 2023F (no longer served) is not read: fit_year builds atoms from Map Data 2015F-2018F PINs plus current NAL rolled back. Only the V26 backtest origin 2024 reads it.
- Not byte-identical to the old vintage: atoms kept 23,793 (old 23,801), and H0 moved, so the inputs changed.
- One protocol change, sha 685392f1353a22de068986ad4f3f155038573d0bbc4a05541c5233a07747280f (awaiting lead approval; APPROVED_SHA unchanged).
  - max_g@1.0.0 re-measured, the old value kept as "superseded (FGIO parcels 2025 vintage, no longer served; Dropbox outage 2026-11-21)", 2026-11-22.
  - smooth_max@2.0.0 measured.

| value | old (FGIO 2025 vintage) | new (FGIO 2026-11-18) |
|---|---|---|
| max_g e0 | 0.28407194708753136 | 0.28605669910642284 (SE 5.1e-5) |
| max_g capacity_bound / option_switch | 0.08103 / 0.20304 | 0.08104 / 0.20502 |
| max_g U0 / U1 five-year units | 1,400.38 / 1,601.90 | 1,402.66 / 1,605.45 |
| H0 (sq ft, mean of years) | 5,942,090 | 5,934,266 |
| smooth e0 | 0.511822858841108 | 0.51259 (capacity_bound 0.30543, option_switch 0.20716) |
| beta_cap | 0.080924 | 0.082005 |
| shock sd | 0.78760 | 0.78740 |
| atoms kept | 23,801 | 23,793 |

Alpha means at beta 0, old / new:
- max_g: 1-unit -1.1268 / -1.1304; 2-units -8.2592 / -8.2532; 5+ -1.4839 / -1.4862; 3-4 units unfit in 1,023 of 1,024 draws in both.
- pooled 2-4: -7.9442 / -7.9388.
- smooth: 1-unit -4.2659 / -4.2634; pooled 2-4 -8.5836 / -8.5777; 5+ -2.8076 / -2.8024.

At the top sweep beta, old 0.080924 / new 0.082005:
- smooth: 1-unit -3.2224 / -3.2103; pooled -44.018 / -44.198; 5+ -2.4932 / -2.4841.
- Unfit draws: 0 in every smooth class at every beta.

- The smooth e0 (0.513) is still above the whole e prior (high 0.4741), so the floor label and caveat stay on every headline. option_switch is positive at every beta.
- Rebind chain (lead, 2026-11-22): every step is b2p.fitted.rebind (tests first), which refuses any difference other than protocol_sha and, when named, code_sha.
  - Fit output 5a68d22d (protocol de72aafc, code 5ee7ad9f), then 5fcd8628 (protocol 1dfb8d47; differs only in protocol_sha), then 8a11fcb3 (protocol 6126d250; protocol_sha only), then f3349e13 (protocol 685392f1).
  - The last step (tools/v20_rebind_fitted.py --code-sha 4164ccc8...) reported "differs_only_in": ["code_sha", "protocol_sha"].
- Lead text fix 2: option_class_rule e0, floor and beta_cap notes now state the measured values (smooth e0 0.5126 above the prior high 0.4741; beta_cap 0.082005, was 0.080924); the beta_floor atoms lines name code 4164ccc8. Re-registered as sha 685392f1.
- Lead text fix: both beta_floor atoms lines name H0 5,934,266 sq ft; max_g gives replicate SE 5.1e-5, and smooth says its replicate SE was not measured (full-sample e0 only). Re-registered (sha 6126d250, was 1dfb8d47) and the fitted file rebound with the same assertion (content identical but protocol_sha).
- Fitted file: validation/fitted/12001-f3349e130768a9e7955f0fa2676f1820bdbd725553e93fe72135c3a9e01d6485.json.
  - Schema 4, protocol 685392f1, data.lock 208313ab, 1,024 draws. It loads as a real file.
  - code_sha 4164ccc8f4fedadfb3bda46941e936fb04a934e0, the code the fit ran on (the build had stamped 5ee7ad9f, the HEAD at write time; 5ee7ad9 changes only register_e0).
  - The stale 08bf6800 file is removed.
- Bench (builder timing, not judged; load 160 to 17): 3,634 s wall. max_g e0 2,044 s; build: prepare 86, 4-class sweep 448, pooled 184, smooth sweep 651, smooth e0 213 s. Peak RSS 2.4 GB.

### Open
- Red until others act: test_methods_default_equals_the_registry_defaults (V21 REGISTRY default) and the 2 approved-sha tests (lead approval of 685392f1).
- The full make test lint has not run (the lead holds the lock).
- One-rule check at V21's merge: b2p.smooth agrees with methods.lse_shares within 1e-12 on planted data, then smooth.py imports lse_shares.

READY: unblocks V21
