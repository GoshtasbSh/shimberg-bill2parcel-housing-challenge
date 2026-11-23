# Session V21: fitted engine, RQMC 1,024, county checkpoints

**Pre-outage, not rerun.** Every section before "Rebuild after the UF Dropbox outage" was written before 2026-11-21. Its numbers (fits, e0, real-run results, bench, test counts) were measured on the old FGIO parcels and old code, and its commit shas no longer resolve. They are history, not results. Numbers measured after the outage are only in the rebuild section and below.

This file is the report of session V21 (Bill2Parcel, lane E). Session V21 wrote it. Today it holds only the read-only PREP plan; the WP sections follow after the full GO.

## PREP plan (pre-outage, not rerun)

GO V21 PREP ONLY (project lead, 2026-11-15). Read-only prep on v3/V21 at main f2a70e6. No code, test, data or store change. No make, bench or run. V20 (worktrees/V20, head 4e1ec8c) read read-only.

### The fence (RUNBOOK-v2.md:519-536, plus A1 and A2 lines) (pre-outage, not rerun)
- Purpose: switch the run path from break-even feasibility and take-up to the fitted hazard; retire take-up and veto (D-4.10); 16 x 64 scrambled Sobol = 1,024 draws with replicate SEs (D-4.7); per-county checkpoints for safe resume (ARCH-14).
- WP1 B7c: new assumption-set major version; retired keys refused; old runs reproduce by their version; re-baseline <= +15% vs B1. A2-M1: option_choice_max_surplus and demand_ceiling_enabled become methods.py slots.
- WP2 B8: R = 16 scrambles (SeedSequence spawn of simulation_seed), m = 64 each; SE = SD of replicate estimates / 4; quantile SEs "approximate"; SE of p_meaningful (FI-26). A2-M3: Sobol generated once at d_max, columns read by key through protocol.yaml `dims:`, same map for all 16 scrambles.
- WP3 ARCH-14: county checkpoints keyed (run_hash, fips), written whole via atomic_write; partial or foreign never read; killed run resumes byte-identical.
- D-2.6: one county set per run = intersection of estimated counties across scenarios (aggregate.py `_estimated`).
- A1-1: caps and moratoria act on draws with a sign (restrictive bills give a negative change). A1-3: RQMC 1,024 in the bench. A1-5: every new equation gets a citation row.
- Gate: make test lint bench green; adding a stochastic key leaves every column byte-equal; identical variant gives delta 0 per draw; 1,024 x d_max points within bench noise.

### File:line map (main f2a70e6; RUNBOOK line numbers have drifted, these are today's) (pre-outage, not rerun)
- engine/b2p/draws.py:42-63 TAKE_UP_KEYS, PROBABILITY_KEYS, veto keys; 96-126 DrawFrame take_up and veto fields; 212-227 `sobol_uniforms` (one scramble, sized by key count: the A2-M3 defect); 280-312 draws_max, check_draws, simulation_settings; 315-332 `_check_frame_keys` (veto_expected_value switch); 334-388 `_frame`; 390-404 `draw_frame` (r_dev = last of keys + 1 columns); 439-470 `take_up`.
- engine/b2p/simulate.py:162-246 `feasible_units` (break-even path); 900-918 `_settings`; 919-1008 `simulate` (take_up call at 986); 1010+ `p_profit` (test oracle until V21, V17 STATUS item E).
- engine/b2p/hazard.py (evaluator, alpha and beta planted; docstring :9, :49, :128, :561 say so); engine/b2p/methods.py:255-262 REGISTRY slots option_rule and demand_ceiling.
- engine/b2p/aggregate.py:250-258 `_estimated` (per scenario), 260-267 `_state`, 278-360 `state_results`, 363-393 `_stack` (tornado frames).
- engine/b2p/runs.py:700-745 chunk loop (deterministic, histograms, flags, funnel per county part); 756-757 draw_frame then simulate; 790-797 result writes (plain write_bytes into scratch).
- engine/b2p/io.py:63 `atomic_write`; engine/b2p/runhash.py:20 FIELDS (inputs, lock_sha, engine_version, tree_hash, methods).
- assumptions/fl-2026q3.yaml:59 version 1.11.0; :274-312 take_up_rate_* and take_up_ramp; :357 local_veto_probability; :370 demand_ceiling_enabled; :856 option_choice_max_surplus; :867 simulation_draws (1000); :878 simulation_draws_max; :900 veto_expected_value. New file for 2.0.0 (1.11.0 kept for reproduce).
- validation/protocol.yaml:90-115 `dims` (d_max 64; columns 0-14; 9-12 stay reserved after retirement; 48-63 method parameters). New keys take column 15 on.
- Tests: engine/tests/test_draws.py, test_simulate.py, test_simulate_property.py, test_aggregate.py, test_assumptions.py, test_runs.py; new test_checkpoints.py.

### Failing tests first (pre-outage, not rerun)
- WP1: a 2.0.0 set carrying any take_up_rate_*, take_up_ramp, local_veto_probability, veto_expected_value, option_choice_max_surplus or demand_ceiling_enabled key is refused with the key named; 1.11.0 still loads and an old manifest reproduces byte-equal; a 2.x run reads permits from hazard (P x units, 5-year transform) and matches a brute-force per-parcel hazard sum on a fixture at 1e-12 relative; the methods map replaces the two booleans in run_hash; the version changes run_hash; a cap or moratorium gives a signed delta <= 0 (A1-1).
- WP2: replicate r = Sobol(d_max, scramble, SeedSequence(seed).spawn(16)[r]) of 64 points; key k reads column dims[k]; adding a key leaves every old column byte-equal; a key missing from dims or a column >= d_max is refused; an identical variant gives delta 0 per draw; SE of mean and P(>0) equal the hand formula sd(ddof 1)/sqrt(16); an SE of 0 prints "< 1 in 1,024"; quantile SEs carry "approximate"; draws not equal to 16 x 2^k refused.
- WP3: resumed == fresh byte-equal; kill inside atomic_write (monkeypatched raise after the temp write) then resume == fresh; a checkpoint with a foreign run_hash, a wrong fips or a bad sha is ignored and recomputed; a temp or truncated file is never read.
- D-2.6: a county estimated in one scenario and not another drops from every scenario's state sum.

### Risks (pre-outage, not rerun)
- R1 Every number changes once (new draws, new path). Old 1.x runs must keep reproducing: two engine paths live side by side, picked by major version. Cost: code size; benefit: D-4.10 reproduce rule. No way round it.
- R2 Real alpha and beta are not ready: e0 is registered only after V11e merges (STATUS "V11e before e0"), and V20 WP3b stops before registration. V21 can build and test only on planted or fixture parameters; any run number before registration is a labelled planted value.
- R3 The study elasticity e is a new stochastic input (beta per prior draw, fit_inputs.beta_of_draws). It needs its own dims column (15), and the shock nodes may need more. The A2 gate test proves old columns stay put.
- R4 Checkpoint unit: today the chunk loop builds per-county pieces, but draw_frame and simulate run once over the merged histograms. Checkpointing the per-county deterministic piece is safe; checkpointing per-county sim sums needs the D-4.1 block order kept (blocks of 4096, FIPS-sorted county sums).
- R5 Perf: 16 Sobol generators at width 64 vs one at width 15. Generation is microseconds, but the hazard path per draw is heavier than break-even. The bench is judged only at the gate in a quiet window; builder timings carry uptime load, "not judged".
- R6 r_dev (benchmark 4) moves from "last of keys + 1" to fixed column 14: benchmark 4 draws change; covered by the major version.

### Interfaces needed from V20 (and what I assume) (pre-outage, not rerun)
- `fit.fit_alpha` -> AlphaFit: alpha per (county, class), fitted on the stacked fit-year vintage atoms with weight 1/Y (STATUS "V20 WP3b answers"). Assume: shape (counties, 4 BPS classes), -inf where the target is 0 (V20 Q3), NaN for unfit cells, each with a label.
- `fit_inputs.beta_of_draws` -> Roots(beta, labels, floor_share, ceiling_share): one beta per prior draw of e (D-1.4, D-1.39). Assume: V21 supplies the e draws from its own Sobol column, and V20 supplies the map e -> beta.
- `fit_inputs.shock_sd` -> ShockSd per class (Q-W3-4, labelled estimate), and `fit.shock_nodes`.
- `fit_inputs.units_per_building`, `nb_dispersion`, `rho_y`: read only for the band; not on the V21 path unless the lead says so.
- Handoff format: not found in V20. Assume V20 (or its follow-up) writes one fitted-parameter file whose sha enters run_hash `inputs`; V21 refuses a run whose file is missing or unregistered.

### TEAM LEAD questions (recommendation first) (pre-outage, not rerun)
- TL4 (1,024 draws). Recommend APPROVE: R = 16 x m = 64. D-4.7 (06-DESIGN.md:145) shows 1,000 of 1,024 breaks Sobol balance and gives SEs only with replicates; D-4.10 (:148) sets simulation_draws 1,024 in the same version; B8 budget +2.4% draws (:204); RUNBOOK-v2.md:989 item 18 recommends approve.
- TL7 (retire take-up and veto keys). Recommend APPROVE with major version 2.0.0: the hazard already carries take-up, so the keys would double-count (D-4.10, :148). Keys refused in 2.x; 1.x reproduces by version; their dims columns 9-12 stay reserved (protocol.yaml:93-94). option_rule=max_units leaves with 1.x (V17 TEAM NOTE 6).
- Q1 Fitted-parameter handoff: who writes the file, and where? Recommend V20 WP3b follow-up writes validation/fitted/<county>-<sha>.json (alpha, e -> beta map, shock sd, labels), locked by sha; V21 reads it and nothing else.
- Q2 Build before e0: may V21 build and test WP1-WP3 on planted parameters while e0 waits for V11e? Recommend yes; no number is published and the re-baseline is a wall-time bench, not an output.
- Q3 Draw counts other than 1,024 (--draws, simulation_draws_max): recommend only 16 x 2^k (k >= 2) in 2.x, refused otherwise; headline fixed at 1,024.
- Q4 Checkpoint unit: recommend per-county deterministic piece plus histogram piece, keyed (run_hash, fips), sha in the name; simulation stays one pass over all draws (D-4.1).
- Q5 Old-path code: keep the 1.x break-even path frozen for reproduce only (no new features) and drop `simulate.p_profit` export? Recommend keep the path, keep p_profit as the 1.x oracle only.
- Q6 New dims column for the elasticity draw e: column 15 (append-only)? Recommend yes; shock draws next (16 on), one column per shock level.

## STEP 0 (full GO, 2026-11-15) (pre-outage, not rerun)

Base: `git merge main` (fe636472, V27a merged) then `git merge v3/V20` (tip 42d5d1ae, not yet on main), no conflicts, HEAD d42144aa. Scratch exports B2P_DATA_DIR, B2P_DATA_LOCK, B2P_FGIO_GDB point at ROOT/worktrees/V21-scratch. `make test lint` ran under the fulltest lock (taken and released), load 5.97 at start, 9.31 at end.

### CHECKS (STEP 0) (pre-outage, not rerun)
- engine and api pytest: 6246 passed, 18 skipped, 2 warnings in 743.59 s.
- app vitest: 57 files, 765 passed, 20 skipped. e2e: 158 passed (44 skipped).
- lint: guard-tests ok, case_lint ok, ruff check "All checks passed!", ruff format 554 files formatted, mypy "Success: no issues found in 128 source files", lint-hex ok. EXIT 0. GREEN.

## WP1 BUILT (B7c: fitted engine, take-up and veto retired, assumption set 2.0.0) (pre-outage, not rerun)

Lead answers applied: STATUS "V21 prep answers", "V21 W1 answers" (W1-1 to W1-4), "V21 W1-5 answers".

### DONE (pre-outage, not rerun)
- Assumption set 2.0.0 (D-4.10, TL7): new file `assumptions/fl-2026q3-v2.yaml`, derived by `b2p.assumptions.derive_v2` from the latest 1.x file, which stays byte-unchanged (sha 46b9359a..., so old runs reproduce by path and sha). `RETIRED_IN_2` (take_up_rate_adu, _missing_middle, _multifamily, take_up_ramp, local_veto_probability, veto_expected_value, option_choice_max_surplus, demand_ceiling_enabled) is refused in any 2.x set, naming the key. `simulation_draws` is 1024. A drift test keeps the v2 file equal to `derive_v2(fl-2026q3.yaml)`, so V11e's 1.12.0 is one regeneration (lead heads-up).
- Draws (TL4): a 2.x set takes only 16 x 2^k draws, k >= 2 (`draws.check_draws`); 1.x is unchanged.
- Methods (A2-M1): a 2.x set has no switches; `resolve_methods` gives the pre-registered defaults; histograms read the max-surplus pick from the option rule max_g.
- Draw frame (TL7, V20 checker note): a 2.x frame maps no take-up or veto key (columns 9-12 are not read); take_up and veto are NaN, never read. Every other hazard draw column is byte-equal to the 1.x build (test).
- `engine/b2p/hazard_run.py` (new): the run's atoms regrouped to one row per (county, scenario, side); `simulate` gives the expected five-year permitted units from `hazard.evaluate` with the demand ceiling on the five-year sum, 5 x ceiling units per year (D-1.14, `estimate` reading); chunk atom sets merged on the draws' county axis; `params_of` reads per-draw alpha (`alpha_draws`, checked against the run's seed and points), shock sd per class (C,), shock shares with their label; `e_prior_of` reads the e prior from the registered `validation/protocol.yaml` (D-1.4(c)); `draws_for` builds the hazard draws with each county's alpha per draw.
- Run path (`runs.py`): a 2.x set runs the hazard. `fitted={fips: sha}` names each county's file; its sha is a run input (role `fitted`, path `validation/fitted/<fips>-<sha>.json`), so it is in the run hash. A missing, edited, unregistered or (without `allow_planted`) planted file is refused before anything runs. Metric completions or stock is refused, "not defined under the hazard (D-1.1); 1.x path only" (W1-1). The horizon must be 5. The buildout is one band labelled year 5 (`Simulated.period_years`). Reproduce re-hashes the fitted file and re-runs with it. Labels (planted, Jensen gap, e prior, shares) go to run.log.
- Real files are refused when they lack alpha_draws, shock_shares, a finite shock sd per class, or the protocol e_prior. A planted file may lack them; each stand-in is labelled ("alpha at one beta (Jensen gap, D-1.3)", "planted e prior: uniform over the map's e range", "planted shock shares: all state").
- Schema: InputRole gains `fitted`; `make types` regenerated `docs/schemas/run-manifest.schema.json`, `app/src/api/openapi.json`, `app/src/api/types.ts` (one enum value each).
- The 1.x default (fl-2026q3.yaml) stays the default (W1-4); the lead flips it at e0 registration.

### Tests first (pre-outage, not rerun)
- `engine/tests/test_v21_assumptions_v2.py` (33), `test_v21_hazard_run.py` (25), `test_v21_run_v2.py` (14): 72 tests, all on planted fixtures.
- Red before code: each file first failed at collection (ImportError: `RETIRED_IN_2`, `hazard_run` missing), then the W1-5 change gave 9 red assertions (per-class sd, protocol e prior, shares label) and the frame change 2 red assertions, each green only after the code.
- Neighbor suites (41 files: runs, simulate, aggregate, draws, histograms, manifests, atoms, hazard, fit, reuse, runhash, methods, cli, assumptions, registry, protocol and the V21 files): 1361 passed, 1 red (`test_exported_schemas_match_committed_schemas`, the new role), green after `make types`.
- ruff check, ruff format, mypy (129 files): clean.

### BENCH (builder timings, Mac shared, NOT judged) (pre-outage, not rerun)
- 1.x path before/after, `python -m bench run --cases sample_simulate,alachua_simulate_1024,alachua_reproduce --warm 3`, alternating before (detached worktree at d42144aa) and after, compared with `bench compare`:
  - pair 1 (load 6.8 then 6.0): alachua_simulate_1024 total 6.548 -> 5.194 s (-20.7%); sample_simulate total 0.230 -> 0.226 s; alachua_reproduce wall 7.035 -> 7.009 s.
  - pair 2 (load 6.4 then 11.2): alachua_simulate_1024 total 5.536 -> 5.977 s (+8.0%, aggregation +21.0% at load 11.2); sample_simulate total 0.229 -> 0.219 s; alachua_reproduce wall 6.627 -> 6.662 s.
  - Reading: no change attributable to V21 on the 1.x path (the branch only adds a version check); the spread is load. The judged bench is the lead's gate.
- 2.x path vs 1.x, Alachua fees-benchmark, 1,024 draws, planted fitted file in scratch, two alternating runs each (load 7.7 to 9.0); timings only, no number kept:
  - 1.x total 1.365 to 1.942 s; 2.x total 3.167 to 5.486 s (about 2.3x).
  - Where (sum over 2 runs of each): `run_atoms` 3.31 s, `hazard.evaluate` 1.36 s, histograms 0.64 s, `hazard_draws.build` 0.06 s, merge 0.003 s. Inside `run_atoms`: `keyed_atoms` 1.02 s of 1.38 s, of which two `np.unique` calls 0.64 s (void-row unique in `hazard.group_atoms`, int64 axis-0 unique of the row keys) and argsort 0.39 s.
  - This is above the B7a/B7c budget (<= +15% of the re-baselined total, 06-DESIGN B7a, B7c). See PERF plan.

### PERF plan (2.x path; outputs must stay byte-identical, existing atom tests are the oracle) (pre-outage, not rerun)
1. `hazard.group_atoms`: replace the void-row `np.unique` by a 64-bit row hash (vectorized over the int64 view of the key), a 1-D argsort of the hash, and an exact equality check of neighbours; on any hash collision with unequal keys, fall back to today's exact path. Same first-appearance order, same bincount, so the same bytes.
2. `atoms.keyed_atoms`: the int64 row keys by `np.lexsort` over the few key columns instead of `np.unique(axis=0)` (same sorted rows and inverse).
3. Reuse the parcel table the chunk already read (`run_deterministic_with_parcels` returns it) instead of a second `read_parcels` in `run_atoms` (0.15 s per run).
4. Then re-measure `hazard.evaluate` on the Alachua atoms (settle share, block size) before any change there.
Items 1 and 2 touch V17/V18 code (atoms, hazard); they need the lead's OK as a WP1 fix or as their own WP.

### NOT DONE (pre-outage, not rerun)
- No real number: there is no real fitted file (e0 waits for V11e, STATUS "V11e before e0"); every 2.x run here is planted.
- `hazard_draws.build` takes one shock sd; a run whose files have different sd per class is refused until V20's (C,) build lands (STATUS "V21 W1-5 answers" (c)); then V21 passes the vector (safeguard 2).
- V20's file fields (alpha_draws, draws_seed, draws_points, shock_shares, shock_shares_label) and the protocol e_prior are read by the names sent to V20; adapt at the V20 merge if they change.
- 2.x tornado: none is printed (`tornado: []`, `top_driver: null`). The 1.x tornado moves one key with the others at the median, but under the hazard alpha is fitted per draw (D-1.3), so a median point has no alpha. The group Sobol indices of D-1.25 replace it.
- ADU (D-1.41): the hazard path's permits are the BPS classes only; alpha_adu is -inf until its own fit, so ADUs add 0 and are not reported. The new-plat line (D-1.42) is not added to the today total yet.
- `cap_fix` is None on 2.x runs (it measures the break-even path only).

### FOR THE TEAM LEAD (pre-outage, not rerun)
- W1-1 check (yearly series): the handbook asks for "a five year time horizon" with the outcome chosen by the team (handbook.txt:75-77); no Figure needs a yearly series. The app has no page that renders the buildout series (only types and a workbench fixture). `app/src/charts/Tornado.tsx` will show no bars on a 2.x run until D-1.25.
- PERF plan items 1 and 2 above: OK to do them as a WP1 fix before WP2, or as their own WP?
- 2.x tornado: confirm "no bar until D-1.25" (recommended: yes; an invented bar would be a number the engine did not compute).
- ADU and new-plat line on the 2.x path: confirm they wait for D-1.41's own ADU fit and the D-1.42 line (recommended: name the session; V21 does not invent either).

### CHECKS (WP1) (pre-outage, not rerun)
- 72 V21 tests passed; 41 neighbor files 1361 passed after `make types`; ruff, format, mypy clean. Full `make test lint` not rerun (fulltest lock rule); it runs at the gate.

### NEXT (pre-outage, not rerun)
- Lead: check WP1, answer the four items above, then "GO WP2" (RQMC SEs, r_dev column 14 wired into hazard.Atoms/Draws per W1-3, the dims-map gate tests).

WP1 BUILT

## WP1 FIX (lead: STATUS "V21 WP1 answers", "Shock sd pooled") (pre-outage, not rerun)

### DONE (pre-outage, not rerun)
- Shock sd is one pooled float (D-1.23 shares the shock across classes). `params_of` reads `shock_sd` as a float. A per-class mapping or list is read only when its finite values are equal, otherwise it is refused as "not pooled". `shock_sd_by_class` is a diagnostic and is never read. A real file with a NaN, negative or infinite sd is refused. Commit e9ec6b85.
- e prior: `e_prior: NOT FOUND` in protocol.yaml is treated like a missing e prior. A real run is refused ("no real number is computed without it"); a planted run gets the labelled stand-in. V21 registers no e0. e9ec6b85.
- 2.x tornado: no bars; run.log prints "sensitivity bars come from the group Sobol job (V26)". e9ec6b85.
- Perf 1, `atoms.distinct_rows`: the row keys of `keyed_atoms` come from one `np.lexsort` instead of `np.unique(axis=0)`; same rows and same inverse (test). In-process A/B on the Alachua key (539,670 lots x 5 columns), 7 alternating calls: np.unique median 1.647 s, lexsort median 0.137 s (load 23.9).
- Perf 2, one parcel read per chunk: `run_atoms(..., table=)` takes the table the chunk already read (`run_deterministic_with_parcels`). A test refuses a second `atoms.read_parcels` in a 2.x run, and a test checks that the atom table equals the one from reading again.
- Tried and reverted: `hazard.group_atoms` by a 64-bit row hash with an exact fallback. Tests passed and goldens matched, but the in-process A/B lost: 5 alternating calls on the Alachua atoms gave the hash path median 2.397 s and np.unique 1.782 s (load 21). The per-column hash over 77 strided key columns costs as much as the sort it replaces. `hazard.py` is back to the committed code.

### Byte identity (goldens, before = e9ec6b85 code, after = this fix) (pre-outage, not rerun)
- sha256 of the Alachua atom table (Arrow IPC), grouped (8,070 atoms, 137 rows) and ungrouped (539,670), plus state.json, counties.json and funnel.json of a 1.x Alachua run and of a planted 2.x Alachua run (fees-benchmark and parking-benchmark, 1,024 draws, seed 42): all identical before and after. run_hash is left out, since it carries the engine tree hash and changes with any code edit.

### Tests first (pre-outage, not rerun)
- `engine/tests/test_v21_perf.py`: lexsort rows equal np.unique(axis=0), including the one-lot case. Red first (AttributeError: no distinct_rows), then green.
- `test_v21_hazard_run.py`: the pooled-sd and NOT FOUND tests were red first (4 failures), then green. `test_v21_run_v2.py`: the tornado label test, the read-once test and the table-equality test were red first, then green.
- Affected suites (atoms, fit*, inspect, hazard*, runs, cli, settle, the V21 files): 481 passed, 1 skipped. ruff, format and mypy are clean on the changed files.

### BENCH (builder timings, Mac very loaded, NOT judged) (pre-outage, not rerun)
- Paired Alachua runs, before (detached worktree at e9ec6b85) and after, alternated 3 times, 2 runs each of 1.x and 2.x per side, load 17 to 25 throughout:
  - 2.x/1.x wall ratio within each round, before: 1.31, 3.38, 3.81, 2.27, 2.49, 3.85 (median about 3.0); after: 1.88, 1.97, 2.76, 2.04, 2.24, 2.45 (median about 2.1).
  - 2.x wall, best of each side: before 5.41 s, after 4.61 s; 1.x wall, best: before 2.05 s, after 2.06 s.
- Reading: the fix lowers the 2.x cost, and the 1.x path is unchanged (its stages do not touch either change). The 2.x path is still far above the B7a/B7c budget (+15% of the re-baselined total). Load 17 to 25 hides the size of the gain; the judged bench is the lead's gate.

### Still over budget: remaining 2.x stages and plan (not hidden) (pre-outage, not rerun)
- From the earlier quieter profile (load about 8): `run_atoms` about 1.4 s per run (keyed_atoms row build 0.08 s self, `_side_lots` 0.27 s, `group_atoms` 0.6 s, of which the void-row `np.unique` is about 0.4 s), `hazard.evaluate` 0.68 s, histograms 0.16 s.
- `hazard.evaluate` on Alachua (8,070 atoms x 1,024 draws, cProfile at load 22): `histograms.financed_g` 0.59 s, `hazard.g` 0.33 s, `methods.max_g` 0.23 s, `_adu_g` 0.13 s, argmax 0.11 s, over 128 draw tiles.
- Plan (each change byte-identical and checked against these goldens):
  1. `group_atoms`: group within each output row first (rows are already sorted), so each np.unique sorts only that row's lots; or presort by a cheap sub-key (millage, units). Measure in process first.
  2. Build the atom option columns inside the deterministic pass, where the columns are in memory, instead of re-reading today.parquet and the scenario parquets in `run_atoms` (`_side_lots`).
  3. `evaluate`: fuse `financed_g` and `g` per tile into one pass over (atoms, slots) with preallocated buffers; settle more atoms where the planted box allows (settled share to be printed). This is V17/V18 evaluator code and needs your OK.
  4. Skip histograms in 2.x by reading `affected` per group from the deterministic files; this needs a check of what else `h` feeds (hard_cost fallback shares).
- A full statewide-shape measure is not run (Alachua only).

### FOR THE TEAM LEAD (pre-outage, not rerun)
- Perf plan items 1 to 4 above: OK to continue them inside WP1 FIX (round 2), or move them to WP3 beside the checkpoints, or to their own WP? Recommend: items 1 and 2 now (atom code, byte-identical, no evaluator change); items 3 and 4 after your OK, with a quiet-window bench.

### NEXT (pre-outage, not rerun)
- Lead: check the WP1 FIX; answer the perf question; then GO for perf round 2 or WP2 (RQMC SEs, r_dev column 14 in hazard.Atoms/Draws, ADU class and the D-1.42 new-plat line on the 2.x path, test first).

WP1 FIX BUILT

## WP1 FIX2 (checker on 9cff456b PASS; lead: STATUS "V21 perf round 2") (pre-outage, not rerun)

### DONE: checker items (commit 485d3828) (pre-outage, not rerun)
1. run.json byte-stable: `pipeline.sorted_tree` writes the thread-filled dicts `option_switch` and `timings_s` in sorted key order. Before the fix, three identical deterministic runs gave run.json diffs of 88 lines (timing keys in thread finish order). Now three runs (4 scenarios, 2 counties, synthetic sample) give equal bytes once `started_utc` and the timing values are masked (test).
2. `derive_v2` writes `derived_from: "fl-2026q3 1.11.0 sha256 46b9359a..."`. AssumptionSet has the optional field; `assumptions_hash` leaves it out when it is None, so every 1.x hash is unchanged (test pins 187679d0...). The assumption-set schema was regenerated.
3. `hazard_run.planted_run`: a run is planted only when every county's file is; a mix is refused.
4. An `e_prior` that is not a mapping (a plain string other than NOT FOUND, or a number) is refused with "refused: validation/protocol.yaml e_prior is ...; it must be a mapping {kind, params, source, label}, or NOT FOUND".

### DONE: performance round 2 (pre-outage, not rerun)
- (1) `hazard.group_atoms` by one stable lexsort over the key columns instead of np.unique over row bytes; `atoms.pattern_codes` and `atoms.longest_text` replace two per-lot Python loops (323,802 dict lookups and 107,934 max calls on Alachua) with np.unique on the few distinct texts. Commit 39140913. In process on the Alachua key (323,802 x 77, load 8.4): void unique 0.223 s, lexsort 0.123 s.
- (3) `hazard.evaluate`: the draw tiles of a block run on `EVAL_THREADS` = min(4, cpu) threads. Tiles are independent (each writes only its own draw columns), so every value comes from the same operations: bit-identical (test at 1 vs 4 threads on random atoms over two blocks, and the Alachua goldens). In process on the Alachua atoms (8,070 x 1,024 draws, load 10 to 11): 1 thread 0.77 to 1.81 s, 4 threads 0.29 to 0.69 s. Fusing `financed_g` and `g` was not done: `financed_g` is already in place with fixed buffers, and the tile-size test (16, 32, 64, 128 draws) gave no gain (memory bound). Commit e3dabbe8. Result: BIT-IDENTICAL, not within 1e-12.
- (2) Atom columns from the deterministic pass: not done; measured too small. In `run_atoms` the parquet reads are 0.05 s and the casts 0.04 s of about 1.3 s (cProfile, load 7.8). The rest is lot arithmetic that a move into the pipeline would not remove. The parcel table is already reused (FIX round 1).
- (4) Histograms in 2.x: kept. They are read on the 2.x path: `county_results` reads `h.affected` per group, and the manifest `hard_cost.fallback_share` reads `h.strata` and `h.atom_stratum`. The API, the app Figures, the F3/F5 pages and V26's backtest read the run's JSON files, not the histograms, but the two engine reads above need them.

### Byte identity (pre-outage, not rerun)
- Alachua goldens (atom tables grouped 8,070 and ungrouped 539,670; state, counties and funnel of a 1.x run and of a planted 2.x run, fees-benchmark and parking-benchmark, 1,024 draws, seed 42) identical after each of 39140913 and e3dabbe8 (run_hash left out: it carries the tree hash).

### Tests first (pre-outage, not rerun)
- `test_v21_runjson.py` (2), `test_v21_assumptions_v2.py` (+3), `test_v21_hazard_run.py` (+4), `test_v21_perf.py` (+5): each red first (import or assertion), then green. The lexsort grouping test is a characterization test against a copy of the old void-unique code (green before and after, it guards the change).
- Suites: test_v21_* , test_atoms, test_hazard, test_settle, test_inspect, test_assumptions, test_cli green; ruff, format, mypy clean.

### BENCH (builder only, NOT judged; load 16 to 37) (pre-outage, not rerun)
- Paired Alachua runs, before 485d3828, after e3dabbe8, alternated 3 times, 2 runs each of 1.x and 2.x:
  - hazard draws and simulation stage: before 1.35, 0.99, 1.23, 1.28 s (round 2 at load 23 to 37 left out: 20.2 and 1.6 s); after 0.61, 0.67, 1.03, 1.53, 0.70, 0.60 s.
  - 2.x/1.x wall ratio: before 1.69, 1.58, 2.43, 2.10 (round 2 left out); after 2.02, 2.17, 2.28, 1.82, 1.71, 1.41. The load hides any change of the whole run.
- 2.x is still over the B7a/B7c budget (+15% of the re-baselined total). What remains is building the atoms at all: the 1.x path builds none. `run_atoms` is about 1.3 s per Alachua run at load 8 (`_side_lots` 0.37 s, key build 0.16 s, grouping 0.12 s, the rest numpy gathers), and `evaluate` 0.3 to 0.7 s on 4 threads.
- Next options (for the lead, not built): build the atom key and option columns in `_side_lots` once per lot table instead of per side, and thread the sides; or move the hazard atoms to V23's store and its live worker (ARCH-15), so a run reads built atoms. The judged A/B at the gate decides how far 2.x is over budget.

### NEXT (pre-outage, not rerun)
- Lead: judged A/B in a quiet window; decide on the remaining 2.x cost; GO WP2 (RQMC SEs, r_dev column 14 in hazard.Atoms/Draws, the ADU class and the D-1.42 new-plat line on the 2.x path).

WP1 FIX2 BUILT

## WP1 FIX3 (lead: STATUS "V21 perf round 3") (pre-outage, not rerun)

- Built test first and measured: the run_atoms sides (Alachua: today, fees-benchmark bill, its own today, parking-benchmark bill; each reads its own parquet, so nothing is shared to build once) read on SIDE_THREADS = 4 threads, pattern codes still in side order. A test showed the same atom table, rows, lots and missing at 1 and 4 threads, and the Alachua goldens stayed identical.
- In-process paired A/B on Alachua (5 alternating runs each, load 14.3): 1 thread median 1.871 s, 4 threads median 1.886 s. No gain: the per-side work (pyarrow casts and small numpy steps) does not run in parallel here.
- Reverted (performance first: no win, more code). atoms.py is unchanged by FIX3. The atom store of V23 (ARCH-15) is where the remaining 2.x cost goes (lead decision).

## WP2 plan (anchor, written before the build; lead: go on from FIX3 with no stop) (pre-outage, not rerun)

Scope (STATUS "V21 W1 answers" W1-3, "V21 WP1 answers" (3), RUNBOOK V21 WP2 with its A2 line):
1. r_dev on the hazard path (D-1.43, benchmark 4).
   - Data: each benchmark-4 scenario folder already has rdev.json (cost_per_space per option, low and high per R_DEV class, deterministic_quantile, k) and rdev.parquet (parking_min_per_unit and _today per option and lot). options.parquet holds cost_fees, cost_review (bill) and the _today twins.
   - hazard.Atoms gets optional r_dev terms: per atom and slot the base spaces per unit, fees and review, plus a dependency mask (base < the class high). Per slot it gets the cost per space and the R_DEV class; the ADU option gets the same terms. hazard.Draws gets r_dev (n, R_DEV classes) = low + u x (high - low), with u the column-14 uniform (one comonotone draw).
   - Evaluator: for dependent slots only, other_d = (fees + units x max(max(base, r_d), 0) x cps) + review, the pipeline's operation order (rdev._price). Every other slot keeps its stored fin, so non-benchmark-4 runs stay byte-identical.
   - Settle: atoms with a dependent slot are not settled (their g moves with r), and group_atoms keys on the new terms.
   - Tests first: an oracle that rebuilds fin per draw with that formula and calls margins one draw at a time (bit-identical); no r_dev terms gives the same bytes as today; r at q0 reproduces the deterministic other; dims column 14 is the draw.
2. ADU class on the 2.x path (D-1.41).
   - evaluate already returns adu (rows, n), never in the BPS sum or the ceiling. hazard_run carries it as its own five-year series, and the run reports it beside the permits.
   - alpha_adu comes from the fitted file when present, else -inf (labelled "ADU alpha not fitted: 0 ADUs"). The fitted file has no alpha_adu name yet; ask V20.
3. D-1.42 new-plat line.
   - The five-year output = parcel-model units + new-plat units, with new-plat = BPS x (1 - s_exist) at the fit-year mean, per county and class, labelled "homes on newly platted land: trend held fixed; the bill's parcel rules do not change it". Its bill-minus-today is 0.
   - Needs the fitted file to carry the fit-year mean BPS x (1 - s_exist) per class (name to agree with V20); refused for a real file without it, planted stand-in 0, labelled.
4. RQMC SEs (D-4.7, FI-26).
   - The SE of the mean and of P(>0) = SD over the 16 replicate estimates / 4; median and p10/p90 SEs labelled "approximate"; an SE of 0 on P(>0) reads "< 1 in 1,024". Fields added to the state and county results (schema regenerated).
5. A2 gates.
   - Adding a stochastic key leaves every column byte-equal (hazard_draws test exists in V20: rerun and cite).
   - A variant identical to its parent gives delta 0 in every draw.
   - 1,024 x d_max generation is within noise.

Order: 1, 2, 3, 4, 5. Each part: test first, goldens (1.x and planted 2.x) unchanged where the part must not move them, builder bench, commit.

Added by the lead after the WP1 FIX checker PASS (9cff456b..ab33046d), carried as WP2 items 7 and 8:
7. Checker items: (1) a group_atoms test with non-unit parcels; (2) a run.json test with a non-empty option_switch; (3) run-order timings in the `b2p run` print, sorted only in run.json; (4) _pooled_sd refuses None in a legacy per-class list and names dropped NaN classes.
8. git_dirty (true/false) next to git_commit in run.json; metadata only, never in run_hash.

## WP2 progress (pre-outage, not rerun)

### Part 1a and 1b: r_dev on the hazard path (commits b8ae0fd7, 80029ee4) (pre-outage, not rerun)
- r_dev is drawn from dims column 14, comonotone, as lo + u14 x (hi - lo). Slots whose parking depends on r_dev are re-priced per draw in the pipeline's operation order. Other slots keep their stored bytes.
- Benchmark-4 atoms carry their parking terms. They are never settled, and they never merge with atoms that have other parking terms.
- Goldens: 1.x is byte-identical. The planted 2.x parking-benchmark output changed, as expected, because it now draws r_dev. The grouped atom count went from 8,070 to 8,071 because atoms now split on their parking terms.
- Real Alachua check at the deterministic r (r0): max relative difference 2.7e-14, 99.1% of values bit-equal, and every non-dependent slot bit-identical. The bit-exact r0 test runs on planted atoms.
- Bench (builder, NOT judged, load 30.6): evaluate with r_dev had a median of 2.42 s, against 1.39 s without. This will be re-measured on a quieter Mac. If the cost holds, the dependent-slot re-pricing is the next performance target in this WP.

### Part 1c: checker items and git_dirty (items 7 and 8) (pre-outage, not rerun)
- Tests were written first. Each failed red for the right reason (TypeError on None, no label, no timings kwarg, no git_dirty).
- Mutants were run by hand. Both die:
  - `inverse = np.cumsum(new) - 1` (no scatter) in group_atoms fails the new non-unit parcels test.
  - Removing sorted_tree from option_switch fails the new test, which uses the synthetic store with sales, so option_switch is non-empty.
- The CLI now prints timings in run order. run_deterministic takes `timings=` and the caller gets clock.timings. run.json stays sorted.
- _pooled_sd:
  - None in a legacy per-class list or mapping is refused, and the message names the class.
  - Dropped NaN classes are named in a label.
- git_dirty (run.json and the simulation manifest):
  - True means a changed tracked file, or an untracked file outside docs/. docs/design is private and never feeds a run.
  - None means unknown.
  - git runs by posix_spawn on a worker thread that starts with the run, so its 46 ms (median in this Dropbox checkout) stays off the critical path.
  - A test proves that run_hash is the same for git_dirty true and false.
- Lint: one E501 left over from part 1b in test_v21_rdev.py is fixed. Two test-file formats are fixed.
- Byte identity against part 1b: every Alachua output sha and atom-table sha is equal for 1.x and planted 2.x. Only run_hash moved, because run_identity includes the engine tree hash and the code changed.
- Bench (builder, NOT judged, load 13 to 24, 3 pairs): best 1.x was 2.066 s before and 1.612 s after; best 2.x was 2.857 s before and 2.925 s after. Within noise.
- Note on the lead's SIDE_THREADS remark: the tree has no SIDE_THREADS edit and no test_threaded_sides test. Both were reverted before commit (WP1 FIX3 notes). git status is clean apart from the untracked private docs/design.
- test_cli.py::test_console_script_b2p_validate_runs failed once under load in a batch run. It passed twice alone; it times a subprocess. Recorded as flaky under load, not fixed here.

### Part 1d: r_dev evaluate cost (lead: re-measure, then optimize bit-identically) (pre-outage, not rerun)
- Re-measured at load 6.9 to 8.2 (builder, NOT judged): the slowdown held. evaluate on the planted 2.x Alachua atoms (8,071 atoms, 2,527 dependent on r_dev) took a median of 1.53 s with r_dev and 0.77 s without, on 4 threads.
- Settle is not the cause: 310 atoms settle either way. The profile named `_rdev_fin`, which copied the whole (d, m, K, 6) fin block per draw tile, although only column 2 (other cost) changes.
- Fix: financed_g takes `other=` (the re-priced column 2) and uses the same operations. The block reads its r_dev terms once, not per tile, and re-prices in place on one buffer. Every step is the same IEEE operation, using only a x b == b x a and a + b == b + a.
- A test checks that financed_g with other= gives the same bytes as a fin copy holding that column 2, for 4, 5 and 6 columns. The existing bit-for-bit r_dev tests pass.
- Byte identity:
  - The real-atom evaluate sha is unchanged (abb9e7044bc09b76).
  - Every 1.x and planted 2.x Alachua output sha and atom-table sha is unchanged against part 1c. Only run_hash moved, from the code tree hash.
- Bench (builder, NOT judged, load 32): with r_dev, median 0.95 s and min 0.69 s; without, median 0.82 s and min 0.58 s. The r_dev overhead fell from about 2.0x to about 1.16x.

### Part 2: the ADU class on the 2.x path (item 2; lead decision "ADU alpha", 2026-11-16, D-1.41) (pre-outage, not rerun)
- **Rate column.** The annual ADU rate per eligible lot is drawn from dims column 27 (`hazard_draws.ADU_RATE_COLUMN`). That is the next free column after the 10 RPC shocks (17 to 26), append-only, and below the reserved block 48 to 63. Recorded in the hazard_draws docstring.
  - protocol.yaml is V20's file, so `dims.columns` is not edited here. V20 can add the column note when it registers adu_rate. A key in `dims.columns` would also trip the 0..14 key check in `_check_columns`, so the column stays a module constant like e (15) and the shocks (16 on).
- **Rate prior.** `hazard_run.adu_rate_of` reads `adu_rate {kind uniform, low, high, point, source, label}` from the registered protocol, and refuses an edited one. It refuses a non-mapping, a kind other than uniform, or bounds outside 0 <= low <= high < 1.
  - Without adu_rate, a real run gets None and the label "ADU alpha not fitted: 0 ADUs (adu_rate NOT FOUND)".
  - Without adu_rate, a planted run draws the planted range uniform 0.002 to 0.02, labelled "planted ADU rate ... never real".
- **alpha_ADU per draw and county.** `hazard_run.fit_alpha_adu` solves sum w sigmoid(alpha + beta g_ADU) = rate x sum w over today's ADU-eligible lots, weighted by parcels.
  - g_ADU comes from the new `hazard.adu_margins`, the same `_adu_g` evaluate uses, including the r_dev terms.
  - The root is the alpha fit's safeguarded Newton (`b2p.fit.newton_root`, a public name for `_newton`, one line added in fit.py) on an exact bracket logit(rate) +- (max |beta g| + 1).
  - A zero rate gives -inf. A county with no eligible lot today gets -inf and a label. A non-converged root is refused.
  - The ADU hazard carries no shock, as in evaluate.
- **Output.** The ADU series is carried as `Simulated.adu` (groups x draws) and is never part of permits. It is written as its own 2.x file `adu.json` (ADU_FILE), so 1.x result bytes never change. It appears in manifest outputs.
  - Each `AduResult` row holds the median, p10 and p90 of bill minus today, both side levels, units_basis "ADUs built (most are not counted in Census permits)", label "ADU response: estimate, not backtested", badge adu_response_estimate (vocab), and no_estimate_reason.
  - Without adu_rate, or for an excluded county, every ADU number is None and the reason is given.
- **Tests (written first, red for missing names).** test_v21_adu.py has 17 tests; test_v21_run_v2.py has 3 new run tests. They cover:
  - The column number, and the rate read through its quantile function, bit for bit.
  - The mean annual hazard equals the drawn rate per draw and county (rtol 1e-13).
  - adu_margins is the g that evaluate uses.
  - Rate 0 gives -inf; rate 1 is refused; a county with no eligible lot gets -inf and a label.
  - Permits are the same bytes with the ADU on and off.
  - At most one ADU per lot.
  - Redevelopment units are the same bytes with no ADU option and with a certain ADU: never in the max-g pick, never in the BPS sum or the fit.
  - The prior cases (real without the key, planted, registered, bad, edited protocol), and the row labels with the refused rows.
  - A planted run writes adu.json with its labels; the run without adu_rate publishes no ADU number; the ADU class never moves state.json or counties.json.
  - The D-1.41 P_r = 1 and P_r = 0 cases are V18's test_adu_is_its_own_class_and_competes_with_redevelopment.
- **Performance.** The first version spent 0.85 s in the root: 12 Newton steps of expit plus bincount over draws x atoms. Two exact changes cut it to 0.032 s (load 15, not judged):
  - Atoms with the same g_ADU inputs are read once with summed parcels.
  - One BLAS product per county replaces bincount.
  - adu.json is byte-identical across the change.
- **Goldens against part 1d.** 1.x is byte-identical. The planted 2.x state, counties and funnel files are byte-identical. adu.json is new. run_hash moved (tree hash).
- **Bench** (builder, NOT judged, load 10 to 12, 3 pairs): 2.x wall best 3.513 s before and 3.341 s after. The hazard stage was best 0.477 s before and 0.367 s after. Within noise.
- **Open for the lead.**
  - (a) Calibration uses today's eligible lots. In a county where today has none (ADUs not allowed today, D-1.40), alpha_ADU is -inf, so a bill that allows ADUs there also gives 0. Say if the rate should then be calibrated on the bill side's eligible lots instead.
  - (b) A planted run without adu_rate uses the planted range; a real run without it publishes none.
  - (c) V20 should note column 27 in dims when it registers adu_rate.

### Part 3: ADU fallback and the new-plat line (items 2a and 3; lead decision "V21 ADU and new-plat answers", 2026-11-16) (pre-outage, not rerun)
- **ADU fallback (a).** alpha_ADU is calibrated on today's lots only, never a bill's. A county with no ADU-eligible lot today takes the alpha pooled over its region's (RPC) eligible lots. With none in the region, it takes the state's, labelled "ADU alpha from region (no eligible lots today, D-1.3 zero-history rule)" (or "from state ..."). With none anywhere in the run, alpha is -inf.
  - The root now solves any set of pools with one BLAS product per pool. The run passes its FIPS order (county_order).
  - Tests (written first, red): a region pool gives the region's alpha (rtol 1e-13); a state pool makes the mean hazard over the state's lots equal the rate; labels; -inf with no lot anywhere; removing every bill-side ADU option leaves the alpha the same bytes.
  - Alachua has eligible lots, so this matters only in Phase S.
- **Column 27 (c).** Documented in docs/method.md section 20 (the 2.x draw column table) and the hazard_draws docstring. protocol.yaml is not edited, because it is V20's sealed file.
- **New-plat line (item 3, D-1.42).** params_of reads the fitted file's new_plat_units_per_year (4 floats >= 0 in class order) and new_plat_label (default "new subdivisions and plats, not on existing parcels (D-1.42), estimate").
  - A real file without it is refused. A planted file without it gets 0 per class, labelled "planted new-plat line: 0 per class, never real". A bad length, a negative or a NaN is refused.
  - simulate adds 5 x the line to every group of the county, today and bill alike, after the demand ceiling, and keeps it as Simulated.new_plat.
  - new_plat.json (2.x only, in manifest outputs) has one row per county and scenario: units per class, total, bill_minus_today 0, the units basis "homes on newly platted land: trend held fixed; the bill's parcel rules do not change it" and the label.
  - Tests: 9 unit tests plus 1 run test. The older real-file fixtures in test_v21_hazard_run.py now carry the field (planted 0).
- **Note for the lead.** The new-plat line is added after the demand ceiling, so a county's today total can exceed 5 x ceiling units per year by the line. D-1.14 caps the parcel hazard; the design does not say whether the cap also covers new plats. Say if it should.
- **Goldens against part 2.** 1.x is byte-identical. Planted 2.x state, counties, funnel and adu.json are byte-identical (the planted line is 0). new_plat.json is new.
- **Wide targeted suites:** 552 passed, 1 skipped.
- **Bench** (builder, NOT judged, load 7 to 19, 3 pairs): best 2.x wall 3.228 s before and 3.617 s after; best hazard stage 0.467 s before and 0.501 s after. Within noise. The new work is O(groups) plus the pooled roots.

### Part 4: the demand ceiling covers new plats (lead decision "Ceiling covers new plats", 2026-11-16) (pre-outage, not rerun)
- D-1.14 caps the total. When the ceiling method runs, the parcel part of each group is now capped at max(0, 5 x ceiling per year - 5 x new_plat) per county and group, so parcels plus new plats stay within the ceiling. New plats above the ceiling leave the parcels 0.
- The D-1.14 floor (never below observed permits) is inside the annual ceiling and is unchanged. Bill minus today can shrink when the cap binds.
- Simulated.cap_binds (groups x draws) records where the cap bound. Each new_plat.json row now has ceiling_binds_share (the share of draws where it bound on the bill or today side) and ceiling_note "demand ceiling binds (new plats included, D-1.14)" when that share is above 0.
- Tests (written first, red): the cap binds (parcel part = min(free, room) + line, total within the ceiling, binds where free > room); new plats above the ceiling; the cap does not bind (same bytes as no cap plus the line); the label on binding rows only. The 1.x path is untouched (1.x goldens byte-identical).
- Goldens against part 3: 1.x is byte-identical. Planted 2.x state, counties, funnel and adu.json are byte-identical. new_plat.json gained the two fields.
- Bench (builder, NOT judged, load 18 to 29): best 2.x wall 4.602 s before and 4.699 s after; best hazard stage 0.615 s before and 0.678 s after. Noise.
- Docs: method.md section 20 now says the line sits inside the ceiling.

### Part 5a: the for-sale cost stack in the frame and the 2.x hazard (lead decision "For-sale stack in simulation", 2026-11-16) (pre-outage, not rerun)
- **Frame (draws.py).** With V11e's fixed keys `soft_cost_share_for_sale` and `builder_margin_for_sale` (FOR_SALE_KEYS) in the set, the frame carries:
  - `cost_mult_for_sale` (n x groups): hard x (1 + fixed soft) over its set value, so the drawn soft share never reaches a for-sale option.
  - `margin_k_for_sale` = 1 + fixed margin.
  - One key without the other is refused. A drawn (distributed) for-sale key is refused ("fixed, not drawn"). Rental cost_mult and margin_k are the same bytes with or without the keys. At the set values the for-sale multiplier is exactly 1, so the deterministic pro forma equals the simulation at the median draw.
- **2.x hazard (hazard.py).**
  - Draws gains cost_fs and k_fs (they come together and are validated); from_frame and hazard_draws.build pass them.
  - _Block.g: a for-sale slot reads cost_fs and k_fs, a rental slot the drawn cost and k (np.where per slot; the rental bytes are unchanged).
  - The settle box (_bounds_at) takes each slot's own cost interval and k. registry_signs sets soft_cost_share and builder_margin to sign 0 on for-sale slots (RENTAL_ONLY_AXES; hazard.py:75-76).
- **Tests (written first, red).** test_v21_forsale.py has 13 tests:
  - the key names;
  - for-sale multiplier bytes = h (1 + s_fs) / (h0 (1 + s_fs)) and independent of the drawn soft;
  - rental frame bytes unchanged; multiplier 1 at the set values;
  - refusals (one key, drawn key, bad Draws);
  - for-sale margins = margins at (cost_fs, k_fs) and rental margins the same bytes;
  - settled = dense bytes with the stack;
  - soft and margin signs 0 on for-sale slots;
  - hazard_draws carries the stack.
  - test_v21_rdev's per-draw slicer now skips None fields.
- **Not yet (part 5b).** The 1.x simulation consumers (simulate.feasible_units kernels, p_profit, the benchmark-4 r_dev path, histograms FinanceTerms k0) still read the drawn soft and margin for for-sale atoms. Next.
- **Goldens against part 4:** every output is byte-identical. The shipped sets have no for-sale keys yet (V11e 1.12.x adds them).
- **Bench** (builder, NOT judged, load 10 to 13, 3 pairs): best 1.x wall 2.186 s before and 2.213 s after; best 2.x hazard stage 0.708 s before and 0.660 s after. Noise.

### Part 5b: the for-sale cost stack in the 1.x simulation (pre-outage, not rerun)
- **simulate.feasible_units and feasible_by_cell** take `for_sale` (cost multiplier (n, groups), 1 + fixed margin); simulate() and the cap-fix count pass the frame's (`frame_for_sale`).
  - The for-sale atoms (atom_valuation 1) run in their own passes at that cost and a kernel with k = 1 + fixed margin. The rental atoms run as before.
  - Counts are whole numbers, so splitting the passes changes no sum. With no stack, the code path is the old one, byte for byte.
- **Deterministic terms.** histograms.FinanceTerms gains `k0_for_sale` (read from run.json financing `builder_margin_for_sale` when V11e's pipeline writes it). A run read at its deterministic terms (finance None) gives for-sale atoms that k.
- **Benchmark-4 r_dev path (rdev.sums).** For-sale options read the fixed cost and k in `_add`.
  - Parcels whose option is for sale are never settled by the box (`box_status(exact=...)`); they are read per draw, exactly.
  - This is conservative and costs time only when the stack is on and benchmark 4 runs.
- **p_profit:** for-sale rows read the stack.
- **Tests (red first; test_v21_forsale.py now 22):**
  - 1.x financed atoms equal a brute force per draw with the stack (two seeds); no stack gives the same bytes; rental-only histograms give the same bytes with the stack.
  - The r_dev path equals a brute-force re-run per draw (townhouse for sale, two spreads).
  - The deterministic terms (k0_for_sale) equal the simulation at the median draw, byte for byte, and the stack is what moved it.
  - p_profit equals a brute force per row; derive_v2 carries the keys into the 2.x set.
- **Goldens against 5a:** every output is byte-identical. The shipped sets have no for-sale keys until V11e 1.12.x lands.
- **Broad targeted suites:** 812 passed, 11 skipped.
- **Bench** (builder, NOT judged, load 14 to 19, 3 pairs): best 1.x wall 2.564 s before and 2.447 s after. Noise.
- **After V11e merges:**
  - Regenerate fl-2026q3-v2.yaml (derive_v2; the no-drift test will ask).
  - Remove V11e's "for-sale stack not in draws yet (V21 WP2)" label.
  - The gate check "deterministic = simulation at the median draw for for-sale rows" can then run on the real pipeline.
- **Coordination note (lead, "for-sale k0 in histograms").** V11e's c0938a1b adds FinanceTerms.k0_by_option / k0_of(option), read from run.json financing.for_sale_stack. When V11e and V20 land, I merge main, drop my k0_for_sale, use k0_by_option / k0_of everywhere (simulate passes, the r_dev path, p_profit) and add a test that the deterministic and draw paths read the same value. No rework before that. _agree_fin and the deterministic financed_g calls are V11e's; I do not touch them.

### Part 6: RQMC standard errors (item 4; D-4.7, FI-26) (pre-outage, not rerun)
- **New module b2p/rqmc.py.** `summary(x, replicate, threshold=None)` pools over all 16 x m draws:
  - The SE of the mean, of P(>0) and of P(x > T) is the SD (ddof 1) across the 16 replicate estimates / sqrt(16).
  - The median, p10 and p90 SEs use the same formula and are labelled "approximate (each replicate quantile of m points is biased; D-4.7)".
  - A P(>0) SE of 0 shows "< 1 in N" (N = 1,024 at the default).
  - The draws must be 16 contiguous equal replicate blocks, in hazard_draws order; anything else is refused.
  - `meaningful_threshold` is D-3.16: T = share x today's five-year total per draw, at least min homes for a county (none for the state).
- **Run output.** Simulated.replicate carries hd.replicate. hazard_run.meaningful_of reads thresholds.meaningful_effect from the registered protocol (0.01 and 10 there); without it, p_meaningful is left out with the label "p_meaningful not computed: ... NOT FOUND".
  - aggregate.se_results writes se.json (2.x only, in manifest outputs): one row per county and scenario for bill minus today five-year permits, then the state row (sum over counties not excluded). Each row holds mean, se_mean, p_gt0, se_p_gt0, p_gt0_note, se_median, se_p10, se_p90, quantile_se_label, threshold_rule, p_meaningful and se_p_meaningful (FI-26: beside the probability). Excluded counties carry their reason and no numbers.
  - The Figure model's `se` field (figure.py) is filled from se.json by the Figure builder, which is not built yet. These result models are not in the exported schemas, so make types is unchanged.
- **Tests (red first):** test_v21_rqmc.py (11) and 1 run test. They cover:
  - SE = SD over replicates / 4 for the mean, P(>0), the quantiles and p_meaningful, against a by-hand reference;
  - the "< 1 in N" note at p = 0 and p = 1, and no note otherwise;
  - D-3.16 thresholds; the replicate-block refusals;
  - se_results rows against rqmc.summary of the simulated sides; p_meaningful absent without thresholds; the protocol read;
  - the planted 2.x run writes se.json with 64 draws.
- **Goldens against 5b:** 1.x and every planted 2.x file are byte-identical; se.json is new.
- **Broad targeted suites:** 824 passed, 11 skipped.
- **Bench** (builder, NOT judged, load 10 to 13, 3 pairs): best 2.x wall 3.457 s before and 3.584 s after. Aggregation is 0.002 to 0.010 s either way. Noise.
- **Left in WP2:** item 5 (the A2 gates).

### Part 7: the A2 gates (item 5; A2-M1, A2-M3) (pre-outage, not rerun)
- **A variant identical to its parent gives delta 0 in every draw.** This was a real failure: the first test gave a delta of up to 7.3e-12. evaluate cut blocks of 4,096 atoms by global index, so two rows with the same atoms could fall on different block cuts and add their partial sums in a different order.
  - Fix: `hazard.block_bounds` makes blocks row-aligned (each row in blocks of ATOM_CHUNK from its own first atom; a block never holds two rows). Identical rows now sum in the same order, byte for byte. D-4.1's chunk contract still holds (a chunk is whole blocks; any chunking and any arrival order give the same bytes).
  - V18's test_chunks: the block count of many() is now 11 (4 rows), the single-block cases use one row, and the "few settled atoms" case puts both counties in one row.
  - Tests: test_v21_a2.py, 6 cases (3,000 / 12,000 / 30,000 lots, with and without the ceiling): permits and ADUs are the same bytes and the delta is exactly 0.
- **Adding a stochastic key leaves every column byte-equal.** A new key now takes the free block 28 to 47 (FIRST_FREE_COLUMN 28, after the ADU rate 27; 48 to 63 stay reserved). Before, keys were allowed only on columns 0 to 14, which are all taken.
  - Tests: with a planted extra key on column 28, the uniforms and every drawn input (cost, premium, cap rate, k, rate, ltc, wind, beta, shock) are the same bytes. A key on e, a shock, the ADU column or the reserved block is refused.
- **Generating 1,024 x d_max points is within noise.** At d_max 64 it takes 24.5 ms against 6.8 ms at width 16 (load 5.9). The extra 17.7 ms is about 0.6% of a 2.x run.
- **Goldens against part 6.** 1.x is byte-identical. The planted 2.x counties, state and se files moved by rounding noise only: 3 of 70 numbers, one p10 of bill minus today at -1.8e-15 that is now -8.9e-16 (0 homes). adu.json and new_plat.json are byte-identical.
- **Broad targeted suites:** 845 passed, 12 skipped.
- **Bench** (builder, NOT judged, load about 8, 3 pairs): best 2.x hazard stage 0.515 s before and 0.512 s after; best wall 3.621 s before and 3.914 s after. Noise.

### Fix after the first full run (pre-outage, not rerun)
- The first full make test lint (08:06 EST) failed 1 of 6,446 tests: V18's `test_settle.py::test_a_run_where_no_atom_can_settle_skips_the_interval_bounds`. Its spy read the settle argument as the last argument of `_block_sum`; part 7 added `bounds` after it. Test-only fix: the spy reads the settle argument by position (cbecb3f9). No engine change.

## WP2 BUILT (pre-outage, not rerun)
- **Commits, in order:** parts 1a to 1d (lead WP1 follow-ups, r_dev speed-up, run-order timings, git_dirty), part 2 (ADU class, D-1.41), part 3 (new-plat line, D-1.42, and the ceiling that covers new plats), parts 4 and 5a/5b (for-sale stack), 90ac1d69 (5b), c303e75f (part 6, RQMC SEs), e1112bdc (part 7, A2 gates), cbecb3f9 (settle spy fix). Each part's section above names its tests and evidence.
- **Full make test lint (under the fulltest lock, 09:01 to 09:23 EST, load 34 at start): rc=0.** Engine and API 6,446 passed, 19 skipped; app unit 765 passed, 20 skipped; e2e 158 passed; lint, typecheck and lint:hex clean.
- **Goldens:** 1.x byte-identical through every part. Planted 2.x outputs changed only where a part said so; the only numeric move was rounding noise in 3 of 70 numbers in part 7.
- **Benches:** builder timings only, NOT judged (shared Mac). Within noise in every part; r_dev overhead went from 2.0x to 1.16x with bit-identical outputs, and the ADU root from 0.85 s to 0.032 s.
- **No real Alachua number is written or published.** The ADU rate and the new-plat line are planted and labelled "never real" until V20 registers them; a real run refuses to publish ADU numbers until then.
- **Open, after V11e and V20 merge:** merge main; read e_prior and adu_rate from protocol.yaml and new_plat_units_per_year from the fitted file; drop k0_for_sale for V11e's k0_by_option / k0_of everywhere, with a test that both paths read the same value; regenerate fl-2026q3-v2.yaml; rerun the V21 suites and goldens and report the diff.
- **Next:** WP3 (ARCH-14 county checkpoints), on the lead's GO WP3.

## WP3 (pre-outage, not rerun)

### Part 0: merge main (lead GO WP3, 2026-11-16) (pre-outage, not rerun)
- **Merged** main 27f36336 (V11e, V27a-FIX, V28) into v3/V21 with --no-ff --no-autostash: 292f9b86.
- **Conflicts resolved:**
  - envelope.py: V20's capacity_scale and V11e's surface_parking both kept; the volume is the V11e setback-bounded footprint x stories / per_sqft, then V20's scale (1.0 skips it, same bytes).
  - histograms.py: V11e's FinanceTerms.k0_by_option / k0_of taken; my k0_for_sale is dropped.
  - rdev.py: sums() takes both V11e's dedupe (mult) and my for_sale stack; _add weights merged parcels by mult and gives for-sale options their fixed stack.
- **k0 switch (lead decision "for-sale k0 in histograms").** simulate._k0_for_sale reads the deterministic for-sale margin from k0_by_option, the same value _agree_fin reads through k0_of. _agree_fin and the deterministic financed_g calls are untouched. Refused: two for-sale margins, or a for-sale atom whose option has no for-sale margin.
- **Tests (red first):** 4 new in test_v21_forsale.py:
  - both paths read 1 + builder_margin_for_sale for every for-sale option of the run.json block;
  - no stack gives None;
  - two margins are refused;
  - a missing option is refused.
  The median-draw test now uses k0_by_option. The helper tests drop or replace the keys V11e registered, and derive_v2 is checked on the real 1.12.1 file.
- **fl-2026q3-v2.yaml** regenerated from 1.12.1 by derive_v2 (the for-sale keys and V11e's new option keys come in); the no-drift test passes.
- **V14a test adapted.** test_valuation_path's p_profit for-sale row reads the fixed for-sale cost stack, now that the keys are registered.
- **protocol.yaml.** Main relabels every axis source "1.11.0" to "1.12.1"; V20's registered sha covers the 1.11.0 text. I keep the registered text. LEAD DECISION (b): V20 normalises the version token in the pre-registration sha and re-registers on main. Until then 1 known failure: test_protocol::test_every_g_axis_is_a_drawn_key_and_its_range_is_the_assumption_set.
- **Still planted, labelled "never real":** e_prior and e0 (team lead chose H0 option (a); V20 registers), adu_rate (the counts per year are in STATUS "ADU rate correction", N stays NOT FOUND with V20), new_plat_units_per_year (V20).
- **Checker incident.** The lead's first checker ran in this worktree during the merge (mutations in hazard_run.py and runs.py). The lead stopped it and restored the files. Before the commit, runs.py, hazard_run.py and rqmc.py had no diff against HEAD and no "# MUT" line anywhere. Every suite from that window was rerun.
- **Targeted suites after the merge:** 798 passed, 4 skipped, 2 failed (test_protocol above; the V14a test, since fixed: 5 of 5 pass).
- **Goldens, merged tree against main (detached at 27f36336, real Alachua data in V21-scratch, numbers not written here):**
  - Deterministic 1.x: every output file byte-identical; run.json differs only in git_commit, git_dirty and run_id.
  - Ungrouped atoms: byte-identical. Grouped atoms: +2 (part 1b keeps atoms with different benchmark-4 r_dev terms apart).
  - 1.x simulation (256 draws): state and counties moved up, as expected. For-sale rows now read the fixed for-sale stack (soft 0.0514, margin 0) in every draw instead of the drawn soft and margin (V11e's "for-sale stack not in draws yet" gap is closed). funnel.json is byte-identical.
- **Bench, merge against main** (builder, NOT judged, load 15 to 25, 2 pairs, detached copies at 27f36336 and 292f9b86): alachua_simulate_1024 total 13.156 s to 11.258 s and 17.860 s to 10.620 s. sample_simulate 0.657 s to 1.311 s in pair 1, then 1.130 s to 0.618 s in pair 2. The two pairs disagree in sign: noise. Every run exits 1 against the committed baseline under this load, as in earlier parts.

### Part 0b: the lead's WP2 check items (checker PASS on b133cb61) (pre-outage, not rerun)
- **(3) _agree_fin reads k0_of per option.** Confirmed after the merge: histograms.py `k0 = np.array([finance.k0_of(o) for o in options])[option]`, then financed_g at that k0 and the nudge at k0[wrong]. Not edited.
- **(1) One deterministic for-sale margin for Draws.from_frame and the simulation.** New FinanceTerms.sale_k0(): the one k0_of value of the for-sale stack, None without a stack, two values refused.
  - simulate._k0_for_sale reads it (and still refuses a for-sale atom whose option has no for-sale margin).
  - Draws.from_frame: a frame without drawn finance and without the stack takes the frame's own cost and sale_k0, as simulate._for_sale_of does. A frame whose fixed for-sale margin differs from sale_k0 is refused.
  - Effect: the parcel inspector (hazard.inspect, the only from_frame caller in the engine) now prices for-sale options at the for-sale margin when its frame has no stack.
  - Tests (red first, 4): fallback to the terms, none without a stack anywhere, disagreement refused, and from_frame and the simulation give the same k.
- **(2) The ceiling label when new plats alone exceed it.** hazard_run.simulate records per group where 5 x new_plat is above the ceiling (Simulated.plat_over_ceiling). There the ceiling binds in every draw, also where the uncapped parcel part is exactly 0. aggregate.new_plat_results labels those rows NEW_PLATS_EXCEED "new plats alone exceed the demand ceiling; parcel part 0 (D-1.14)". Other binding rows keep CEILING_BINDS. manifests.CeilingNote types both.
  - Tests (red first): test_new_plats_above_the_ceiling_leave_no_room_for_the_parcels now asserts cap_binds in every draw, the note and share 1. New: with alpha -inf (uncapped parcel part exactly 0) the row is still labelled binding, and a loose ceiling labels nothing.
- **Goldens against the merge commit:** every 1.x and planted 2.x output file is byte-identical; run.json differs only in git_commit and run_id.
- **Targeted suites:** v21 new-plat, run, for-sale, hazard, inspect and monotone: 128 passed, 11 skipped. ruff, ruff format and mypy are clean.

## WP3 part 0 BUILT (pre-outage, not rerun)
- Commits: 292f9b86 (merge), then this part's commit (items 1 to 3 and the report).
- 1 known failure until V20's normalised sha lands: test_protocol::test_every_g_axis_is_a_drawn_key_and_its_range_is_the_assumption_set.
- Next: WP3 proper (ARCH-14 county checkpoints: atomic, resumable, byte-identical after a kill), on the lead's GO.

### Part 1: county checkpoints (ARCH-14; lead decision "WP3 checkpoint design", GO 2026-11-16) (pre-outage, not rerun)
- **New module b2p/checkpoint.py; runs._run_simulation uses it** (method.md section 21):
  - one file per county chunk in out/.ckpt-<run_id>/, chunk-<fips,...>.ckpt, written by io.atomic_write;
  - the header holds run_hash, fips, format, the engine code id (package tree hash, lead (a)), the body sha256 and its length;
  - the body is the histogram piece, the 2.x AtomSet and the chunk's near ties, plus the sha256 of every file of the chunk's deterministic folder. Everything else is read again from that folder.
- **Deterministic chunk folders.** They are now written into .ckpt-<run_id>/deterministic/. The existing V04 verify-and-reuse logic covers a kill after a chunk's deterministic run. They are hard-linked into the run folder at publish, so the published layout and bytes are unchanged. The checkpoint folder is removed after publish.
- **Near ties.** Each chunk collects its ties in its own numprint.Ties. The new Ties.absorb merges them in run order with the same smaller-margin rule, so near_ties is unchanged.
- **Never read:** a missing, partial, foreign, wrong-fips, other-format, other-code or sha-failing file, or one whose deterministic folder changed. The chunk is then built again.
- **No pickle.** The codec writes a JSON tree plus an npz (allow_pickle=False) with a class allowlist. Floats keep their exact bits; dict keys and tuples are kept. Object arrays and unknown classes are refused.
- **Sweep (lead (b)).** B2P_CHECKPOINT_SWEEP_DAYS, default 7, with a comment at the constant. At a run start, .ckpt- folders in the runs folder whose newest file is older than that are removed.
- **Tests (red first, test_v21_checkpoint.py, 22):**
  - resumed == fresh, byte for byte (run.json, manifest.json and run.log up to timings and start times);
  - no chunk is built again on resume; only a removed chunk is built again;
  - chunk size 1 gives keys exactly (run_hash, fips), and chunk size 4 gives the same state, counties and funnel as chunk size 1 (lead (d));
  - truncated, flipped, garbage and empty files are ignored;
  - another run hash, a wrong fips or other engine code is ignored and the chunk recomputed (lead (a));
  - SIGKILL in the middle of the 1st and of the 2nd checkpoint write, then resume == fresh, with the partial temp file never read;
  - codec: exact round trip of a real histogram piece, floats/keys/scalars, allowlist refusals, sparse arrays bit-exact, no pickle in a file;
  - sweep setting and sweep.
  Plus test_v21_run_v2: a resumed planted 2.x run == fresh. That one was written after the code and passed on its first run.
- **Suites:** runs, retention, reuse, numprint, free path, lock sha, states, figure run, v21 run/checkpoint, and api runs/jobs/orphans: 385 passed, 1 skipped. ruff, ruff format and mypy are clean.
- **Goldens against part 0** (real Alachua data in V21-scratch): every 1.x and planted 2.x output file is byte-identical; det run.json differs only in git fields. No .ckpt- folder is left after a run.
- **Performance (lead (c); builder timings, NOT judged, load 8 to 25):**
  - Checkpoint cost inside one Alachua 1.x run at 1,024 draws: 0.12 to 0.17 s of 11.8 to 16.6 s, that is 0.8 to 1.2%. Per run: write about 0.10 to 0.14 s, deterministic folder hashing 0.013 to 0.016 s, links 0.008 to 0.011 s, sweep under 1 ms.
  - First version: 71 MB body, 0.23 to 0.54 s (up to 3.5%). The histogram bins (41 x 200 x 200) are mostly 0, so they are now stored sparse (exact bits); body 28.8 MB.
  - npz compression was measured: 0.7 MB but 0.44 to 0.54 s, against 0.05 s uncompressed, so it stays uncompressed.
  - bench pairs (fea538b3 without checkpoints against this tree): alachua_simulate_1024 total 10.562 s to 9.870 s and 8.138 s to 7.621 s. sample_simulate total 0.408 s to 0.487 s and 0.454 s to 0.602 s. The sample is a 0.4 s run, where the fixed costs (folder, write, links, about 0.05 to 0.1 s) show; noise at this load is the same size.
  - Resume: an Alachua run stopped after its chunk then resumed took 7.398 s and 5.739 s, against 10.747 s and 13.327 s fresh.
  - Disk: the checkpoint is about 29 MB per Alachua chunk plus the deterministic folder (16 MB) the run had before. It exists only until publish. Statewide it is the sum over the chunks still unpublished. For the lead: a statewide run's peak disk grows by the checkpoint bodies (Alachua size x 67 would be about 2 GB; not measured).

### 1.x on real Alachua data (unfitted engine; private report, not for publication) (pre-outage, not rerun)
**SUPERSEDED by "After V11e-fix" below (margin 0.1569).** The tables in this section used margin 0. **Lead, review row r1 FLAGGED, 2026-11-16.** These numbers use builder_margin_for_sale 0. LEAD DECISION (delegated; team lead may override): BPS valuation is treated as excluding builder profit, so the NAHB margin applies. V11e fixes the stack on v3/V11e-fix. After it reaches main I merge main and report the townhouse and single_family_detached rows again; until then these are not the final numbers.

The for-sale stack in the draws (merge of V11e, lead decision "For-sale stack in simulation") moves the 1.x simulation. For-sale rows (townhouse, single_family_detached) now read soft 0.0514 and margin 0 in every draw, instead of the drawn soft (0.2 to 0.3) and margin (0.10 to 0.20). Builder probe: run_simulation [11], fees-benchmark and parking-benchmark, 1,024 draws, seed 42, feasible units and parcels per stratum, with the stack (now) and without it (main before the merge). Only the rows that moved are listed:

| scenario / side / option | units mean before | after | parcels mean before | after | units median before | after |
|---|---|---|---|---|---|---|
| fees-benchmark / bill / single_family_detached | 48.2 | 189.2 | 48.2 | 189.2 | 0 | 0 |
| fees-benchmark / bill / townhouse | 2.2 | 8.4 | 1.1 | 4.2 | 0 | 0 |
| fees-benchmark / today / single_family_detached | 17.2 | 85.9 | 17.2 | 85.9 | 0 | 0 |
| fees-benchmark / today / townhouse | 2.0 | 10.2 | 1.0 | 5.1 | 0 | 0 |
| parking-benchmark / bill / single_family_detached | 94.1 | 290.6 | 94.1 | 290.6 | 0 | 0 |
| parking-benchmark / today / single_family_detached | 81.3 | 262.7 | 81.3 | 262.7 | 0 | 0 |
| today / today / single_family_detached | 89.2 | 279.0 | 89.2 | 279.0 | 0 | 42 |
| today / today / townhouse | 1,705.5 | 4,100.5 | 37.8 | 92.9 | 0 | 6,021 |

Every other stratum (adu, duplex, triplex_fourplex, small_apartments) is unchanged. The today/today townhouse row is a few large parcels (about 44 to 57 units each), so its median jumps from 0 to 6,021 units once about half the draws make them feasible.

State five-year permits (golden runs, 256 draws, seed 42; main 27f36336 before, the merge after):

| scenario | today median | bill median | bill minus today median | p10 | p90 |
|---|---|---|---|---|---|
| fees-benchmark | 0.035 to 0.085 | 1.903 to 2.173 | 1.806 to 1.973 | 0.119 to 0.146 | 7.088 to 7.406 |
| parking-benchmark | 8.816 to 9.086 | 12.606 to 13.109 | 3.564 to 3.561 | 1.263 to 1.286 | 5.726 to 5.825 |

## WP3 part 1 BUILT (pre-outage, not rerun)
- Commit: this part's commit.
- Still 1 known failure until V20's normalised sha lands: test_protocol::test_every_g_axis_is_a_drawn_key_and_its_range_is_the_assumption_set.
- Open for the lead: statewide checkpoint disk (above).
- Next WP3 parts on GO. The stale V11e note and run.json label are done at my merge to main (lead decision).

### Part 1 notes (lead, part 1 accepted) (pre-outage, not rerun)
- **Peak disk per run.** The checkpoint folder holds one body per finished chunk until the run publishes: 28.8 MB for Alachua's chunk. If all 67 counties' chunks were Alachua-sized and kept at once, about 1.9 GB (estimate, scaled, not measured). The deterministic chunk folders (16 MB for Alachua) moved from the scratch folder into the checkpoint folder; that is not new disk.
- **A failed run's folder.** A run that fails or is killed keeps its .ckpt-<run_id> folder, so it can resume. The folder is removed at the next run start in the same runs folder once its newest file is older than B2P_CHECKPOINT_SWEEP_DAYS (default 7). A successful identical rerun resumes from it and removes it at publish. The part 2 test covers a failed run's folder being swept.

## TEAM LEAD REVIEW (pre-outage, not rerun)
Every value below is editable where named. Official sources are cited where they exist; the rest are labelled estimate.

| item | value | where to edit | source | effect seen (private 1.x, real Alachua) | question for the team lead |
|---|---|---|---|---|---|
| For-sale cost stack in the draws (r1 resolved by V11e-fix: margin 0.1569; see "After V11e-fix") | soft_cost_share_for_sale 0.0514, builder_margin_for_sale 0.1569 (fixed, not drawn); the margin-0 numbers in the row are superseded | assumptions/fl-2026q3.yaml (V11e, 1.12.1) | derived by V11e from NAHB 2024 shares of the sale price (marketing 0.8 + commission 2.8) / (construction 64.4 + overhead 5.7); estimate | today/today townhouse median feasible units 0 to 6,021 (mean 1,706 to 4,101); single_family_detached about x3; state bill minus today median fees 1.806 to 1.973, parking 3.564 to 3.561 (256 draws) | Keep the NAHB-derived stack for for-sale rows in every draw (lead decision "For-sale stack in simulation"), or draw it, or sweep it? |
| Checkpoint sweep age | 7 days | env B2P_CHECKPOINT_SWEEP_DAYS | estimate (lead decision (b)) | none on results | Keep 7 days? |
| Partial stamp share (D-2.6) | 0.05 of the run's residential parcels in excluded counties | partial_state_excluded_parcel_share in fl-2026q3.yaml (joins at the V21 merge to main, lead decision (ii)); until then planted, labelled "estimate, not registered" | 06-DESIGN.md D-2.6: "if excluded parcels > 5% of the state (design choice, `estimate`)"; the design itself labels it estimate | none on Alachua (no county excluded) | Keep 5%? |

### Part 2: one county set, the fail rule and the partial stamp (D-2.6; lead GO, decision (ii)) (pre-outage, not rerun)
- **(A) One county set per run.** aggregate.one_county_set: a county with no estimate in any scenario is left out of every scenario. Its other scenarios read "left out of every scenario: no estimate in <scenario> (<reason>); one county set per run (D-2.6)". runs applies it after the chunk loop, so state totals, county rows, the 1.x tornado exclusions and the 2.x ADU, new-plat and SE rows use one set. Replaces the per-scenario `_estimated` behaviour named in the fence (aggregate.py:222-230).
- **(B) Fail rule.** A county with no parcels already fails the whole run ("no parcels for county ... in the store"), with no published folder. The new test names that. It passed on its first run, because the behaviour already existed.
- **(C) Partial stamp.**
  - Engine: StateResult.partial and partial_label are set when the excluded counties hold more than partial_state_excluded_parcel_share of the run's residential parcels. Label: "partial: counties holding X% of the state's residential parcels have no estimate (above Y%, D-2.6); not a headline".
  - Figure: StateFigure.partial; a partial state Figure must carry source_status "partial" (validator).
  - API: the run diff's ScenarioDelta.partial is True when either run is partial.
  - App: app/src/data/partial.ts (isPartial, partialPrefix). The results answer (desk and phone), the phone answer, the home statewide sentence and the workbench run headline all start with "partial: "; desk, phone and workbench also draw an estimate stamp "partial", and the workbench shows the label.
  - The key reads planted 0.05, labelled "estimate, not registered", until it joins fl-2026q3.yaml at my merge to main (lead decision (ii)). D-2.6 itself calls 5% a "design choice, estimate", so the key will be labelled estimate with that quote.
  - Schemas, openapi.json, types.ts and the Figure validator were regenerated (make types).
- **Found and fixed during part 2: a real part-1 bug.** Two identical runs at once share .ckpt-<run_id>. The first to publish removed it while the other still worked in it: test_reuse concurrent threads and two retention gc tests failed under load.
  - Fix: every run holds a shared flock on .ckpt-<run_id>/.inuse (checkpoint.hold, with an inode check against a delete in between). At the end it removes the folder only when a non-blocking exclusive lock succeeds; the last run out removes it. The sweep never removes a held folder. A killed process drops its lock.
  - Test (red first): a run paused inside a chunk while an identical run publishes; the folder is kept, and the late run finishes and returns the same folder. The concurrency tests passed 3 times in a row after the fix.
- **Kill test flake fixed.** The kill test's child could get SIGSEGV before exec, because a fork of the multithreaded pytest process crashes on macOS (faulthandler showed the test's own subprocess.run). close_fds=False makes CPython use posix_spawn: 6 of 6 green after, about 1 in 5 failed before.
- **Tests (red first):**
  - test_v21_county_set.py: 9 tests (one county set; reason order; no change when all counties are estimated; the fail rule; the stamp above 5%, none at 0% or 5%; the planted key and its label; the StateFigure rule);
  - api test_runs: the diff partial flag;
  - app partial.test.tsx: 3;
  - test_v21_checkpoint.py: shared folder kept while another identical run works, and a failed run's folder swept at a later run start.
  - test_states goldens skip the two new keys like the V09 keys and assert that the sample is not partial.
- **Suites:** the runs, aggregate, county set, checkpoint, run v2, figure, reuse, retention, numprint, free path and states engine tests, plus api runs and jobs: 430 passed before the fix, with the 6 failures above. After the fixes, reuse, retention and jobs: 141 passed, and the goldens pass.
  - The app vitest suite is noisy at load 20 to 37: 4 to 38 tests time out, a different set each run. The same 3 files at 605fef76 failed as often (16 against 14), so the cause is load, not this change. The full make test lint under the lock decides.
- **Goldens against part 1** (real Alachua data in V21-scratch): counties.json and every deterministic file are byte-identical. state.json gains only "partial": false and "partial_label": null; every old key is equal. run.log gains the planted-key label line.
- **Bench** (builder, NOT judged, load 15 to 28, 605fef76 against this tree): alachua_simulate_1024 total 11.564 s to 11.041 s; sample 2.261 s to 0.759 s. Noise.

## WP3 part 2 BUILT (pre-outage, not rerun)
- Commit: this part's commit; then the full make test lint under the lock.
- Still 1 known failure until V20's normalised sha lands: test_protocol::test_every_g_axis_is_a_drawn_key_and_its_range_is_the_assumption_set.
- At my merge to main: partial_state_excluded_parcel_share 0.05 and the stale V11e note/label, as a patch bump on top of main's version then.

### After V11e-fix (merge of main 0f8dab72, 67275120): 1.x on real Alachua data (unfitted engine; private report, not for publication) (pre-outage, not rerun)
- **Merge.** Main brought V11e-fix: builder_margin_for_sale 0.1569, assumptions 1.13.1, and only single_family_detached valued for sale in this run.
  - Conflicts: Desk/Phone imports (both kept), manifests licence rows and the licence test (both kept), protocol.yaml (11 label-only blocks, 1.11.0 against 1.13.1; registered text kept, sha 13485f6a).
  - fl-2026q3-v2.yaml regenerated from 1.13.1.
  - Targeted suites: engine 1,219 passed; app pages and workbench 229 passed.
- **Data fix.** The V21-scratch store's views pointed into V11d-scratch, which is now removed. I rebuilt the store with `b2p data build-store` against V21-scratch's own objects (same parcels object 1a0a644c, 107,934 parcels); no download. The old store is kept as V21-scratch/b2p.duckdb.bak-*.
- **For-sale shift with the corrected margin** (builder probe, run_simulation [11], fees-benchmark and parking-benchmark, 1,024 draws, seed 42; with the stack against the drawn rental soft and margin). Rows that move:

| scenario / side / option | units mean before | after | parcels mean before | after | median before | after |
|---|---|---|---|---|---|---|
| fees-benchmark / bill / single_family_detached | 39.7 | 34.7 | 39.7 | 34.7 | 0 | 0 |
| fees-benchmark / today / single_family_detached | 14.1 | 11.2 | 14.1 | 11.2 | 0 | 0 |
| parking-benchmark / bill / single_family_detached | 94.1 | 84.6 | 94.1 | 84.6 | 0 | 0 |
| parking-benchmark / today / single_family_detached | 81.3 | 73.1 | 81.3 | 73.1 | 0 | 0 |
| today / today / single_family_detached | 89.2 | 80.4 | 89.2 | 80.4 | 0 | 0 |

Townhouse is no longer valued for sale in this run, and its rows do not move; the earlier today townhouse median of 6,021 is gone. With the margin, the fixed stack (soft 0.0514 + margin 0.1569) prices single-family slightly above the drawn rental soft and margin, so single-family feasible units drop by about 10%.
- **State five-year permits** (golden runs, 256 draws, seed 42; main 0f8dab72 before, this merge after):

| scenario | today median | bill median | bill minus today median | p10 | p90 |
|---|---|---|---|---|---|
| fees-benchmark | 0.035 to 0.034 | 1.941 to 1.973 | 1.849 to 1.936 | 0.119 to 0.119 | 7.240 to 7.240 |
| parking-benchmark | 8.816 to 8.911 | 12.606 to 12.606 | 3.564 to 3.556 | 1.263 to 1.263 | 5.726 to 5.724 |

- **Goldens against main:** every deterministic output file is byte-identical. Grouped atoms differ as before (part 1b). Only the 1.x simulation state and counties move, from the for-sale stack in the draws.

### Part 3a: reproduce wall (builder, NOT judged) (pre-outage, not rerun)
- `bench run --cases alachua_simulate_1024,alachua_reproduce --warm 3` on d21cd993, load 8.0 to 9.6. Medians: alachua_simulate_1024 total 6.505 s, process wall 7.524 s; alachua_reproduce process wall 8.761 s (spread 37%).
- The bench reports "CONFIRMED regression" against bench/baseline.json (quiet machine: 1.598 s total, 2.504 s and 2.534 s walls). Every same-load pair today against main or the previous part showed no V21 regression (part 0: 13.156 s to 11.258 s; part 1: 10.562 s to 9.870 s; part 2: 11.564 s to 11.041 s), so the gap is the load, not this branch. The lead's quiet-window A/B against main and the re-baseline at the gate judge it (lead decision 3c).
- **Reconcile with V11e's deterministic funnel (lead question).** V11e gives SFD feasible today 58 to 0 at margin 0.1569; this run gives a mean of 80.4 units. The two agree; the difference is the statistic, not the engine:
  - At the median draw (every key at its set value, the deterministic point), this engine also gives 0 units and 0 parcels for today/today single_family_detached.
  - The mean comes from the draws. 20.8% of 1,024 draws make some lots feasible (median 0, p75 0, p90 306, max 1,434 units), when the drawn hard cost, rent, rate and loan-to-cost fall on the favourable side.
  - Units equal parcels here (one home per lot), so it is not lots against units. Same case: today, Alachua.
  (Builder probe sfd_tail.py in V21-scratch/scripts; real data, private.)

### Part 3b: V20 merged; registered beta and ADU rate; the beta sweep job (lead decisions 2026-11-16) (pre-outage, not rerun)
- **Merge of main 76d96a70 (V20, e0 0.28407, protocol ae22ac05): 2f32de96.**
  - Conflicts: method.md (V20's section 20 kept; V21's sections renumbered 21 to 23), envelope.py (main's comment), hazard_draws.py (column 27 named as protocol adu_rate.u_column).
  - protocol.yaml and its sha taken from main. V20's canonical sha normalises the version token, so the known test_protocol failure is gone.
  - The planted fitted fixture is on V20's full Fitted schema.
- **ADU rate (1d350e76).** hazard_run.adu_rate_of reads V20's b2p.protocol.adu_rate (per_year counts over n_lots 20,924), so each draw is uniform on the per-lot low to high (point kept). A real run without the lot count fits no ADU (ADU_NO_N). With N registered, real runs now fit and publish ADUs.
- **Beta (92a21c2c).** Every draw reads beta_rule.point (0) through hazard_run.beta_of, with the note "beta not identified by the study elasticity; sensitivity shown". A real run without a beta rule is refused; a planted protocol without one keeps the e map, labelled. Column 15 (e) is still drawn, so no column moves.
- **The beta sweep is its own job** (lead decision (c) + (a), conditions 1 to 5):
  - `b2p run sweep <run>` (runs.run_sweep) writes <runs>/<run_id>-sweep/: beta_sweep.json (BetaSweepRow per beta, scenario, county and state: bill minus today median, p10, p90, note, label) and sweep.json (run_id, betas, headline beta, code id, body sha, wall).
  - It reads the run's own inputs again and refuses if the store's lock sha or ceilings changed.
  - The headline beta's rows are the run's own bytes: the settled headline is simulated again, and a test checks the state and county medians, p10 and p90 against state.json and counties.json exactly.
  - The other betas run in one dense pass with g priced once per draw tile (hazard.evaluate_variants, hazard_run.simulate_variants). Each variant has the bytes of its own dense pass, and so is within 1e-12 of a settled pass (V18 test_settle bound; stated in sweep.json's note). Accepted by the lead (condition 4).
  - Sweep betas come from the fitted file's alpha_draws_by_beta (names and shapes agreed with V20; V20 adds the field to fitted.py on v3/V20-fit, and V21 reads it by name only). A planted file without it sweeps 5 betas on [0, 0.080924] with the run's alpha, labelled "planted beta sweep ... never real". A real file without it is refused.
- **API (109f0d51).**
  - Condition 1: after each run job, a 2.x run queues a sweep job (job kind sweep; supervised child as for runs; a refusal ends sweep_failed with the engine's reason). Users never start it by hand.
  - RunDetail carries beta_sweep_status (not_applicable, computing, ready) and the rows.
  - Condition 2: an export of a 2.x run with no sweep answers 409 sweep_missing, naming `b2p run sweep`. runs.require_sweep (in b2p.public) is the guard publish and report call when they land (V27, V34).
- **App, condition 3.** The workbench results page shows "Sensitivity to beta: computing" until the sweep exists, then a table of the state band per beta with the engine's note. A 1.x run shows nothing. The synthetic workbench fixture names its run not_applicable.
- **CLI and bench, condition 5 (52cc082e).** `b2p run simulate --fitted FIPS=SHA [--allow-planted]` can start a 2.x run. New bench cases alachua_simulate_v2 (a normal 2.x run, 1,024 draws) and alachua_sweep_v2 (its sweep job, a fresh sweep each sample). They read only a real fitted file, so they skip ("no real fitted file ... V20's writer") until V20 writes one.
- **Measurements** (builder, NOT judged, planted Alachua 2.x, 1,024 draws):
  - Normal run against 1d350e76 (before the sweep), 5 interleaved pairs at load 26 to 65: total median 12.335 s before, 12.541 s after; hazard stage median 3.669 s before, 3.610 s after. That is +0 within noise (condition 5).
  - Sweep job: 9.35 to 16.9 s (median 11.4 s, load 11 to 62), about one normal run. It covers the parcels re-read, the settled headline again (3.0 s) and the shared pass for the other betas (4.3 s for 5 variants, against 13.4 s as 5 separate dense passes).
  - The sweep built into the run had cost 16.4 to 16.9 s of a 28 s run (+130%); that version was never committed.
- **Tests (red first unless named):**
  - test_v21_sweep.py (11): sweep read and refusals, sweep inputs, headline reuse, rows, evaluate_variants bit-equal to dense per variant and pricing g once;
  - test_v21_adu.py: V20 schema, the lot-count refusal, the registered protocol, the beta rule and draws_for;
  - test_v21_run_v2.py: the run writes no sweep; the sweep job; reuse; 1.x refused; headline rows exact; CLI sweep; require_sweep; CLI --fitted;
  - api test_runs: 1.x not applicable, computing then ready, the queued sweep job, the real sweep child, the export 409. The API tests were not run red first;
  - app run-pages (3);
  - bench test_cases (named cases and their skip).
- **Fixed in passing:** hazard._can_settle warned "invalid value" at beta 0 (0 x -inf in a masked, invalid slot). The two products now sit in the errstate block the next lines already use; values unchanged.
- **Still open:** the real 2.x numbers, the alachua_*_v2 bench cases and 3c wait for V26's merge and then V20's writer, which makes the real Alachua fitted file with alpha_draws_by_beta.

### Fix: rounding noise is not a sign, and not a number (bug found by V23; lead decisions 2026-11-16) (pre-outage, not rerun)
- **Signs (73281c9b).** rqmc.SIGN_TOL_REL = 1e-9. A per-draw delta within 1e-9 x max(1, |today|) counts as 0, neither above nor below, for P(>0), P(x > T) and rqmc.sign_of. Before the fix, on planted Alachua 2.x: |bill - today| <= 2.7e-12 in 101 (fees) and 186 (parking) of 1,024 draws with random sign; the fees P(>0) of 0.030 was all noise. se.json passes today per draw. The API run diff computes no per-draw sign (median minus median), so it is unchanged.
- **Values (this commit).** aggregate._snap sets a summary value to exactly 0.0 when |value| <= rqmc.sign_tol(max |today|). It applies to the median, p10 and p90 of the state results (and their per-year build-out), the county results, the ADU rows, the beta sweep rows and the se.json mean, so the app, export and reports all read the same 0. A real value is unchanged.
- **Tests (red first):** planted +/-1e-13 deltas give P(>0) 0 and a real +1 counts; noise at T = 0 is not meaningful; sign_of cases; se rows with a bill equal to today give P(>0) 0; a planted +/-1e-12 median comes out 0.0 (never -0.0) at state, county, se and sweep, and a real -1 stays -1. Engine suites (aggregate, states, goldens, v21, runs, numprint, figure, sweep): 532 passed.

### Fitted file on another data.lock: a warning, never a refusal (lead, before V20-fit's real file merges) (pre-outage, not rerun)
- runs.fit_lock_warnings: each county whose fitted file's data_lock_sha differs from the run's data lock gives "<fips>: fitted on data lock <x>, run on <y>" ("no data lock" when the store has none). The run records it in RunManifest.warnings and run.log ("warning: ..."); the API's RunDetail.warnings shows it. The run is never refused for it (the fit inputs are fit only).
- Tests: the planted fixture (data lock "a" x 64) gives the warning in the manifest and run.log; the helper gives none for the same lock and one per differing county; RunDetail shows the manifest's warnings (API test not run red first).
- Also in this merge round (cd81e024): main 4e25b091 merged; paired_band snaps noise; an unpublished twin removes the shared checkpoint folder once the run is published (a part-1 bug found by test_reuse's concurrent-cancel test, 2 of 6 failing before, 6 of 6 after).

### Unfit classes labelled; no NaN in any output (lead, from V20-fit's real file) (pre-outage, not rerun)
- V20-fit's real Alachua file has the 3-4 units class unfit in 1,023 of 1,024 draws (null alpha, read through fitted.load as NaN, which the hazard reads as -inf: 0 units).
- hazard_run.fit_notes gives one note per county and class whose alpha is unfit (NaN) or a zero target (-inf) in some draws: "<fips> <class>: no fit-year starts, adds 0 units in K of N draws". The run writes the notes to RunManifest.fit_notes and run.log ("note: ..."), and se.json rows carry them (fit_notes: the county's own; the state row has all). The API's RunDetail.fit_notes shows them, and the workbench prints them under the headline. The export is still 501; it shows them when it lands (V27).
- Test: a run with 63 of 64 draws unfit in 3-4 units gives exactly that note in the manifest, the log and every se row; a fully fit file gives none.
- No-NaN test: every JSON output (results, se, ADU, new plat, the beta sweep; manifest.json checked for bare NaN), the per-draw outcome parquet and the sweep folder parse strictly with no non-finite number, also with the unfit class. It passed on its first run, because the outputs were already clean; it now guards them.

### First real 2.x run (main 3313db7d merged at 5ce387d6: V20-fit's real Alachua fitted file 89a31e50, schema 2, protocol 3c2a6fa8) (pre-outage, not rerun)
**DIAGNOSTIC ONLY, not results (lead decision 2026-11-16): the engine's per-parcel hazard and units rule must first match V20's registered e0 computation (its positive option_switch term). Real Alachua data, private report, not for publication.**
- `b2p run simulate --counties 11 --draws 1024 --seed 42 --assumptions assumptions/fl-2026q3-v2.yaml --fitted 12001=89a31e50...` ran in 54.8 s wall at load 41 (deterministic and histograms 21.2 s, hazard draws and simulation 29.3 s, aggregation 0.8 s).
- The manifest warns "12001: fitted on data lock 08bc7ea2..., run on 7d89da31..." (the fit used main's data, my scratch store is its own generation). It notes "12001 3-4 units: no fit-year starts, adds 0 units in 1,023 of 1,024 draws". All registered labels print (beta rule point 0, e prior, ADU rate, new plat, shock shares, real fit years 2016-2019).
- State five-year permits, bill minus today: adu 0 [0, 0]; fees 0 [-122.9, 0] (mean 28.7, SE 8.3, P(>0) 0.041); missing-middle -474.3 [-688.6, 0] (mean -392.2, SE 5.5, P(>0) 0.009); parking 0 [0, 0]; transit 357.7 [0, 2,401.2] (mean 791.1, SE 32.6, P(>0) 0.598). New plats 2,554 homes over five years; the ceiling binds in 40% of draws.
- **The missing-middle sign is a model-design issue, not a code bug.** Units by class, medians, today to bill: 1-unit 1,442.6 to 567.5; 2-units 6.8 to 54.7; 5+ 1,977.7 to 2,064.8; 3-4 0 to 0. The bill switches parcels' max-g option from single-family to duplex and 5+ options. At beta 0 the hazard ignores g, so each switched parcel takes the new class's lower fitted base hazard, and expected permits fall although the bill only adds options. It is not the unfit 3-4 class: giving 3-4 the 2-units alpha changes nothing, and no parcel's best option is a 3-4 option. Sent to the lead for a team-lead decision.
- **Beta sweep** (`b2p run sweep`): the beta-0 rows equal the headline. Over [0, 0.0809] the median moves: fees 0 to 58.3, missing-middle -474.3 to -506.9, parking 0 to 6.9, transit 357.7 to 413.4. 239 s wall at load 150 (82 s CPU); not judged.
- **Perf note.** The real evaluate has 40,346 atoms (2 scenarios) and nothing settles (the real per-draw alpha varies): 6.5 s settled against 8.1 s dense at load 29. A beta-0 fast path (no per-draw g for an atom whose chosen option is fixed over the box) is proposed to the lead.

### Beta-0 fast path (lead decision 2026-11-19, item (2)); builder timing, NOT judged (pre-outage, not rerun)
- **What it does.** `hazard.g_free` marks the atoms whose g need not be priced per draw, under the max_g rule only. (a) An atom with no valid option: P = 0 at every beta. (b) At beta 0 in every draw, an atom with exactly one valid option whose g the box bounds certify finite: sure on that slot, with finite g_lo and g_hi (ARCH-12 FA11'). That option is its max-g pick in every draw, and z = alpha + shock + 0 x g needs no g. An atom whose r_dev moves its g (D-1.43) is always priced. `_FreeSplit` prices the other atoms of a block as a sub-block. `_free_units` computes the g-free ones with max_g's own operations in the same order. Both are scattered back in atom order, so the per-row sums are unchanged. A block below SETTLE_BLOCK_SHARE (5%) free atoms is priced whole. `evaluate(fast=False)` and `block_sums(free=None)` keep the full pass. No new value or rule; the option rule is unchanged.
- **Bit identity, planted.** `engine/tests/test_v21_fastpath.py` (17 tests): for 3 seeds x beta {0, 0.3} x settle on/off, plus an unfit class (alpha -inf), units, uncapped and ADU are byte-equal to the full pass. At beta 0 only atoms with 2 or more valid options are priced. Above beta 0 only empty atoms are free. An uncertified single option stays priced. mnl gets no fast path.
- **Bit identity, real.** Real Alachua 2.x inputs (fitted 89a31e50, 1,024 draws, 62,581 atoms; 15,687 g-free): `hazard.evaluate` fast against full, with units, uncapped and ADU byte-equal. A full `b2p run simulate` with the new code against the run at 9ff62c4b gives byte-equal state.json, counties.json, adu.json, se.json, funnel.json, new_plat.json and outcome_draws.parquet. The manifest differs only in run hash, tree hash, git_dirty, start time and duration.
- **Timing (builder, load 10 to 50 from other sessions, NOT judged).** g per 16-draw tile on a mixed block falls from 13.45 to 6.58 ms (block 17, 40% free), and to 2.53 ms on block 20 (75% free; min of 30). Block sums, one thread, min of 5 interleaved: 24.99 s full against 24.69 s fast (-1.2%); block 20 -47%, while blocks 16-17 are flat to +8% from the scatter cost. Whole evaluate, 4 threads, 9 interleaved pairs: full median 12.47 s (min 10.51), fast median 12.55 s (min 11.20). The gain is inside the load noise. The judged A/B in the 3c quiet window decides whether it stays (revert if it regresses).
- **Lint fix carried.** `call_lint` flagged `engine/b2p/fit_write.py:148` (V20-fit, merged from main) for `subprocess.run`. `_code_sha` now uses `b2p.io.spawn` with `git -C`; it returns the same sha.

### Option class rule: pooled 2-4 unit alpha (lead decision 2026-11-19; main e6bb4133 merged at 934cfa04) (pre-outage, not rerun)
- **Merge.** Main e6bb4133 (V20-fit pooled rule, protocol 2dd3bfab, fitted 12001-08bf6800 schema 3; V31) merged without conflict. My `fit_write._code_sha` spawn fix is kept.
- **Code (tests first, 6 new in test_v21_sweep.py, red before the code).** `hazard_run._pool_2_4` reads `protocol.option_class_rule()`. Every BPS class mapped to "2-4 units pooled" (2-units, 3-4 units) reads the file's `alpha_pooled_2_4_by_beta`: at the registered point beta for the headline, and at each sweep beta for the sweep. The 1-unit and 5+ classes are unchanged. 5-6 unit options are BPS class 5+ (options.py) and take the 5+ alpha. The option rule is unchanged: the max-g pick's class picks the alpha (D-1.1). Its units still go to the pick's own BPS class, so reports by class keep 2-units and 3-4 units apart. The label POOLED_LABEL ("estimate ...") is added to the run labels. Refused: pooled betas other than alpha_draws_by_beta, a missing county, wrong draws, a key that is not a beta >= 0, a missing point beta. A planted file without the field keeps its classes.
- **Real file check.** params_of on 08bf6800 gives mean alpha per class at beta 0: 1-unit -1.1268, 2-units -7.9442, 3-4 units -7.9442, 5+ -1.4839. The label reaches run.log.
- **option_switch on V20's fit-year pairs** (V20's scratch, read only; shock sd 0.78760). Per-class rule (registered): e 0.284072, capacity_bound 0.081035, option_switch 0.203037. This reproduces the registered value exactly. Pooled rule with V20's own machinery (fit.five_year_units, Gauss-Hermite shock): e 0.284826, capacity_bound 0.081859, option_switch 0.202966 (U0 1,402.7, U1 1,604.8). Pooled rule through the engine (hazard.evaluate on the same atoms and alpha, drawn shocks, no ceiling): e 0.289618, option_switch 0.207758 against V20's capacity_bound (U0 1,435.0, U1 1,641.4). Same sign, size within 2.4%. The gap is shock integration (Gauss-Hermite nodes against the 1,024 drawn shocks): U0 differs by 2.3%. One rule.
- **Real missing-middle, DIAGNOSTIC ONLY (not a result until the gate).** Fitted 08bf6800, 1,024 draws: median -452.4 [-657.4, 0] (was -474.3 under the per-class rule). Medians by class, today to bill: 1-unit 1,438.1 to 565.2; 2-units 9.4 to 74.9; 3-4 units 0 to 0; 5+ 1,977.7 to 2,064.8. The pooled alpha (-7.94) is still far below the 1-unit alpha (-1.13), so a parcel the bill moves from a 1-unit pick to a duplex or 3-4 unit pick still has a much lower base hazard, and the sign stays negative. Other scenarios: fees 0 [-122.7, 0], parking 0 [0, 0], transit 353.4 [0, 2,400.0], adu 0 [0, 0].
- **Tests.** 283 targeted tests passed (sweep, fastpath, run_v2, hazard, settle, chunks, adu, newplat, fitted, fit_write, protocol); ruff clean. Full suite not run (lock).

### Full suite at e9922e90 (under worktrees/.fulltest.lock, own ports 5321/8321/8322/8323) (pre-outage, not rerun)
- `make -k test lint` RC 0: pytest 7,160 passed, 19 skipped (10 min 59 s); vitest 78 files, 1,084 passed, 20 skipped; e2e 519 passed, 337 skipped (5.2 min); lint, ruff and the hex lint all clean. Lock released after the run.
- Checker PASS on e9922e90 (fast path and pooled class; fuzz 0 byte diffs).

### Checker items (lead, 2026-11-19), 3 tests in test_v21_fastpath.py (pre-outage, not rerun)
- Pooled 2-4 alpha NaN (unfit, read as -inf by hazard_draws.with_alpha) or -inf in a draw gives exactly 0 units to 2-units and 3-4 units in that draw, all units finite, and the fast path keeps the bytes. This already held; the test guards it.
- An r_dev-dependent atom with one valid option at beta 0 is never in the g_free mask and is priced; non-dependent one-option atoms are free; the bytes match the full pass. This already held; the test guards it.
- `block_sums(free=mask)` refuses a mask under any rule but the settled max_g (settle_allowed), and a mask that is not one bool per atom. This was new: red first, then the guard in hazard.block_sums.
- The team lead decided the option rule becomes the best-hazard pick (STATUS 59264146). It is not applied here; V20 registers it first.

### Smooth best-hazard rule, planted only (team lead decision 2026-11-19; lead GO, plan items 1-3, 5, 8) (pre-outage, not rerun)
- **Rule (`methods.smooth_max`).** v_k = alpha[class_k] + beta x g_k over the valid options; P = logistic(log sum exp(v) + shock); the lot's units x (1 - (1 - P)^5) split by the softmax shares of v, each share to its option's class. A lot with no valid option, or every valid class unfit (-inf), has P = 0 and keep 1, with no NaN. Choice scale `SMOOTH_CHOICE_SCALE` = 1, labelled `SMOOTH_CHOICE_LABEL` ("estimate: ..."). Not in REGISTRY and not wired to the protocol or the real fitted file: it waits for V20's registered sha, like the MNL candidate.
- **Shared helper (`methods.lse_shares(v, valid)`).** It returns (lse, share) over the valid slots, shifted by the largest valid v. One exp pass serves both, and v is never overwritten. smooth_max calls it; V20's fit.five_year_units is to import it (one rule, no duplicate math).
- **Fast path.** At beta 0, `g_free` marks every atom whose valid options all have a certified finite g (sure plus finite g_lo and g_hi), whatever the number of options. r_dev-dependent atoms are priced, and atoms with no option are free at any beta. `_FreeSplit` runs smooth_max itself on the free atoms with g = 0: beta 0 x a finite g is +-0, so v = alpha in the same bytes, and invalid slots are masked by valid on both paths. `block_sums(free=mask)` accepts smooth_max as well as the settled max_g. Settle stays off for smooth_max (settle_allowed is max_g only; item 6 later).
- **Sweep.** evaluate_variants is unchanged in shape: g is priced once per tile, and each variant runs the rule.
- **Tests first (14 in test_v21_smooth.py, red before the code):** (a) a per-atom oracle loop within 1e-12; (b) one valid option gives max_g's bytes; (c) fast and full byte-equal for 3 seeds at beta 0 and 0.3; at beta 0 only uncertified atoms are priced, and above beta 0 only empty atoms are free; (d) unfit classes add no units and no NaN; (e) shares sum to 1 within 1e-15, invalid shares are 0, no overflow at v = 800, the input is untouched; (f) the choice scale is 1 and labelled an estimate; settle stays off.
- **Rule-step cost (builder, load 2, one 16 x 4,096 x 6 tile, min of 30; NOT judged).** max_g 2.72 ms. smooth_max first cut 10.0 ms; with slot-by-slot max and sum and a per-class sum, 8.56 ms (3.1x max_g). The parts are the alpha gather 1.25 ms, lse_shares about 3.7 ms, the class split 2.4 ms and expit 0.2 ms. At the beta-0 headline, g (13 of 20 s single-thread on the real inputs) is skipped for every certified atom, so the headline should fall overall. The beta > 0 sweep pays the rule step per variant. The judged A/B is against a same-rule baseline, once the final rule lands.
- Targeted tests 743 passed, 2 skipped; ruff and mypy (engine, 98 files) clean; import and call lints clean. Full suite not run.

### smooth_max@2.0.0 is the registry default (lead GO 2026-11-19; protocol b5e2ee1f approved) (pre-outage, not rerun)
- **Merge.** v3/V20-fit 7d8279eb (protocol b5e2ee1f, b2p.smooth, option_class_rule 2.0.0, methods_default option_rule smooth_max@2.0.0) merged at 5c556a0f, without conflict. I merge it again when V20 sends the schema 4 fitted sha.
- **Registry.** `methods.REGISTRY["option_rule"]["smooth_max"]`: version 2.0.0, design choice, needs_refit, monotone_in_z False (no settle, A2-M7). `DEFAULTS` option_rule is smooth_max, so `default_methods()` equals the protocol's methods_default; V20's test_methods_default_equals_the_registry_defaults passes. 2.x assumption sets take the defaults. 1.x sets keep their switch (max_g@1.0.0, frozen). `fit.DEFAULT_RULE` is pinned to max_g@1.0.0: b2p.fit fits max_g, b2p.smooth fits smooth_max. app/src/content/model-sources.ts is regenerated (tools/how_sources.py).
- **One rule (lead decision: home methods.lse_shares).** `b2p.smooth._weights` now calls `methods.lse_shares` and keeps its own Jacobian. Parity tests (test_v21_smooth.py): smooth._weights z and shares are the bytes of lse_shares on the same v, at beta 0 and 0.4. With shock 0 and the pooled alpha in both columns, the engine's five-year units per class through hazard.evaluate equal b2p.smooth.class_units(five=True) within 1e-12, and 2-units + 3-4 units equal V20's pooled class (V20's parity assert). V20's test_smooth passes on the shared helper.
- **Tests pinned to max_g.** The max_g, settle and chunk tests that took the registry default now pin max_g@1.0.0: NO_CAP in test_hazard and test_v21_rdev, and the fastpath max_g cases; a `pin_max_g` fixture covers test_hazard, test_settle, test_monotone and test_chunks. The monotone test restores MONOTONE_TESTS itself instead of calling monkeypatch.undo. No max_g assertion was changed.
- **Checks.** The default switch first broke 32 engine tests, all from implicit defaults; all are fixed. 1,071 passed and 17 skipped over every affected file; ruff, mypy (99 files), import and call lints clean; vitest 78 files, 1,084 passed; make types unchanged. Full suite not run under the lock.
- Not wired yet: the schema 4 file (alpha_smooth_by_beta), the real run, option_switch and missing-middle wait for V20's fitted sha.

### Schema 4 smooth alpha wired; real run and V20 parity (V20-fit c6443334 merged at 7ac42a33) (pre-outage, not rerun)
- **Wiring (574a287d; tests first, 6 new in test_v21_sweep.py).** `hazard_run.params_of(..., option_rule=)` takes the run's rule (runs._hazard_setup passes resolve_methods). Under smooth_max@2.0.0 it reads `alpha_smooth_by_beta`: the point beta for the headline, each beta for the sweep. Every BPS class mapped to the pooled 2-4 class reads the file's pooled column (2-units), so the file's -inf 3-4 units column is never read. SMOOTH_LABEL is in the run labels. A real file without the field is refused; a planted one keeps its alpha. max_g keeps its own alpha (alpha_draws plus the pooled 2-4).
- **Merge bug fixed.** `fit_write.draws_subset` (V20) did not slice `cost_fs` and `r_dev` (V21 WP2), so smooth_e0 crashed on the merged code. Fixed with a test that failed first.
- **Parity on V20's fit-year pairs (read only; shock sd 0.78760, 1,024 draws).**
  - V20's path on the merged code, through methods.lse_shares, with the file's alpha at beta 0 gives class units per draw equal to the targets 560.6767 / 2.7707 (pooled) / 699.4115 within 5.1e-11.
  - Smooth e0 0.511822858841108 = capacity_bound 0.30577 + option_switch 0.20605; exactly V20's registered value.
  - Engine (hazard.evaluate, smooth_max) with V20's 16 Gauss-Hermite shock nodes: e 0.5118228588411347, relative difference 5.2e-14 (U0 4,182.435, U1 4,688.574). One rule.
  - Engine with its own 1,024 drawn shocks: e 0.52223, option_switch 0.21646 against V20's capacity_bound. Same sign, size +5%; the gap is shock integration only.
- **Real Alachua run, DIAGNOSTIC ONLY (fitted 6dbb5cd4, 1,024 draws, smooth_max@2.0.0).** State five-year permits, bill minus today, median [80% interval]: missing-middle +266.5 [0, 2,662.7]; transit +266.5 [0, 2,223.4]; fees 0 [0, 0]; parking 0 [0, 0]; adu 0 [0, 0].
  - Missing-middle class medians, today to bill: 1-unit 1,633.0 to 1,757.1; 2-units 5.6 to 11.9; 3-4 units 5.3 to 13.4; 5+ 2,426.0 to 2,602.0.
  - **The demand ceiling sets the number.** Uncapped units: today 4,125.2, missing-middle 16,496.8 (4.0x), transit 10,136.2. The BEBR ceiling is 4,391.7. It binds in 46.6% of today's draws, 96.6% of the missing-middle draws and 88.5% of the transit draws. So both medians are the ceiling minus today, and they are equal. A model question for the team lead, not a code issue.
  - Wall 45.8 s at load 14 to 17 (builder, not judged).

## Rebuild after the UF Dropbox outage (2026-11-21) and the re-measure on the new parcels (lead GO 2026-11-22)
- **Rebuild.** The outage wiped `.git` and `worktrees/`. The first automated replay of this branch rebuilt 24 commits but dropped many edits: its sandbox blocked zsh here-documents, had no `.venv`, and lost the edits of commits whose gating check failed. A second replay of the whole transcript (1,438 events) with those fixed rebuilt the tree. 9 events were adapted by hand to main's newer text. Every missing commit was re-created with its original subject; the report-only commits sit in one commit. The commit table is in the lead's recovery notes. Hashes before the outage no longer resolve; the shas in the sections above are the old ones.
- Fixed after the rebuild: the D-2.6 stamp on the results Desk page and the results data re-export (they failed against main's newer app files); test_v21_newplat's CAP pins max_g like NO_CAP; lse_shares takes zero option slots (a lost edit); test_v21_hazard_run's field tests pin the max_g reading.
- **Merges.** Main c06f817 (V27, V34, V25 after the outage) merged at f1faa7a, keeping both sides in api runs (the sweep job, then V25's standby child), api test_runs and method.md. v3/V20-fit d50cf90 (protocol 685392f1 approved, fitted 12001-f3349e13 schema 4 on the FGIO 2026-11-18 parcels, beta_cap 0.082005) merged at f636803, without conflict.
- **One rule (8bf81f7).** b2p.smooth computes z and shares with methods.lse_shares; the parity tests pass. PLANTED_SWEEP_CAP mirrors the re-measured beta_cap 0.082005.
- **Parity on V20's new fit-year pairs (read only; shock sd 0.78740, 1,024 draws).**
  - With the file's alpha at beta 0, the class units per draw equal the targets (560.3999 / 2.7755 pooled / 699.4115) within 8.4e-11.
  - Smooth e0 through V20's path on the merged code is 0.5125928328488318, exactly V20's registered value: capacity_bound 0.30543 plus option_switch 0.20716.
  - The engine (hazard.evaluate, smooth_max) with V20's 16 Gauss-Hermite nodes gives e 0.5125928328488163, a relative difference of -3.0e-14 (U0 4,182.728, U1 4,689.270). Not byte-equal (summation order), so one rule within float rounding.
  - The engine with its own 1,024 drawn shocks gives e 0.52300 and option_switch 0.21757. Same sign, size +5%; the gap is shock integration.
- **Real Alachua run on the new data, DIAGNOSTIC ONLY until the gate.** Fitted f3349e13, 1,024 draws, smooth_max@2.0.0, data 2026-11-21, run 8f5fccc3, 24 s wall at load 14 (builder).
  - State five-year permits, bill minus today, median [80% interval]: missing-middle +246.2 [0, 2,663.5]; transit +246.2 [0, 2,223.7]; fees 0 [0, 0]; parking 0 [0, 0]; adu 0 [0, 0].
  - Class medians, today to bill. Missing-middle: 1-unit 1,653.8 to 1,757.1; 2-units 5.8 to 12.0; 3-4 units 5.4 to 13.4; 5+ 2,413.8 to 2,600.5. Transit: 1-unit 1,653.8 to 667.3; 2-units 5.8 to 2.4; 3-4 units 5.4 to 2.2; 5+ 2,413.8 to 3,713.0.
  - The BEBR ceiling (4,390.3) sets the headline. Uncapped medians: today 4,144.1, missing-middle 16,582.4, transit 10,190.1; fees, parking and adu equal today. Share of draws at the ceiling: today 47.1%, missing-middle 96.7%, transit 88.7%, fees, parking and adu 47.1%. So both medians are the ceiling minus today. A model question for the team lead, not a code issue.
  - Note added 2026-11-22 (V20-numbers, historical record kept): these headline numbers are superseded. V20-check found the D-1.14 floor "never below observed permits" missing and the ADU size cap priced as a forced size; after the fixes (main d557aac) and on run 08d346a2 (V20-vac) the state medians are missing-middle 4,345.7 [808.8, 6,381.0] and transit 3,432.4 [792.5, 5,087.7], with the ceiling 2,329.6 units per year (observed 2021-2025). See docs/method.md section 25 and docs/reports/v2/session-V20-numbers.md.
- **Full make test lint at 8bf81f7** (lock 04:22 EST): pytest 7,337 passed, 5 failed, 20 skipped. All 5 were V34's make docs checks (the generated method docs were stale after the merge and the smooth_max registry entry; one table line named an old set version). Lint failed only on `../V21-scratch/NOTICE is stale` (the scratch copy after the data rebuild). Both fixed at d3bc309. The app and e2e stages did not run because make stops a recipe at its first failure; rerun below.
- **Full make test lint at eda616c** (lock 04:40 EST, ports 5321/8321/8322/8323): RC 0. pytest 7,342 passed, 20 skipped (15 min 40 s); vitest 78 files, 1,077 passed, 28 skipped; e2e 516 passed, 340 skipped (5.7 min); lint clean (ruff, format, mypy 148 files, import and call lints, uv lock digest, NOTICE, types, hex). Lock released.

- **Decomposition of the ceiling question (read only, run 8f5fccc3, means over 1,024 draws, uncapped).** Today 4,699.5; missing-middle 18,964.7; transit 11,226.3. 100% of the rise comes from parcels that gain a valid option: missing-middle 21,680 parcels, 20,619 of which had none today (92.3% of the rise); transit 4,397 parcels (81.8% from parcels with none today). At beta 0, g plays no role. With z = the best option's v instead of lse, the levels are 3,729.4 / 16,555.9 / 9,556.4, so log-sum-exp adds 26% to the level and 11 to 12% of the rise. Valid options per parcel, mean: today 0.10, missing-middle 0.68, transit 0.14. For the team lead.
- **Checker PASS on f2c6123** (lead; 145 tests). Hardening after it, tests first: `methods.lse_shares` refuses a valid option whose v is NaN or +inf (an unfit class stays -inf); A/B on one 16 x 4,096 x 6 tile, min of 40 interleaved, 4.738 ms before and 4.731 after (builder, load 41). The smooth pooled fill reads the file's pooled column by name (`hazard_run.SMOOTH_POOLED_COLUMN` = "2-units", the column fit_write.smooth_target writes), whatever the order of option_class_rule. A run's queued sweep carries no CURRENT_USER (worker threads do not inherit context variables), so it holds no per-user quota slot; comment on JobContext.queue and a test in test_job_quota.py. Targeted tests 1,291 passed; make docs current.

## Demand-limited 2.x headlines (team lead decision 2026-11-22: keep the rule and the BEBR ceiling)

### Why: decomposition of the ceiling question (read only, run 8f5fccc3, DIAGNOSTIC)
Means over 1,024 draws of the five-year units before the ceiling, new plats excluded, at the point beta 0. My per-parcel sums equal hazard.evaluate with no ceiling exactly. At beta 0, v = the alpha of each option's class, so g plays no role; only which options are valid matters.

(a) Uncapped units by class

| side | 1-unit | 2-units | 3-4 units | 5+ | total |
|---|---|---|---|---|---|
| today | 1,927.6 | 7.2 | 6.4 | 2,758.3 | 4,699.5 |
| missing-middle | 7,964.0 | 56.0 | 61.3 | 10,883.4 | 18,964.7 |
| transit | 1,767.8 | 6.9 | 6.0 | 9,445.6 | 11,226.3 |

(b) Where the rise comes from (108,938 parcels, paired)

| scenario | rise | parcels with no option today that gain one | parcels that gain more options | same options |
|---|---|---|---|---|
| missing-middle | +14,265.2 | 20,619 (+13,169.7, 92.3%) | 1,061 (+1,095.5, 7.7%) | 87,258 (0) |
| transit | +6,526.8 | 3,095 (+5,338.9, 81.8%) | 1,302 (+1,187.9, 18.2%) | 104,541 (0) |

(c) Valid options per parcel, and z

| side | median | p90 | max | mean | parcels with >= 1 | mean rise in z = lse(v) (max of v; ln n) |
|---|---|---|---|---|---|---|
| today | 0 | 0 | 5 | 0.10 | 5,359 | |
| missing-middle | 0 | 3 | 5 | 0.68 | 25,978 | +0.247 (+0.138; +0.282) |
| transit | 0 | 0 | 6 | 0.14 | 8,454 | +0.209 (+0.079; +0.116) |

(d) Counterfactual: z = the best option's v (max instead of lse), its units only, same alphas

| side | lse total | max-of-v total | lse share of the rise |
|---|---|---|---|
| today | 4,699.5 | 3,729.4 | (lse adds 26% to the level) |
| missing-middle | 18,964.7 (rise 14,265.2) | 16,555.9 (rise 12,826.5) | 11% of the rise |
| transit | 11,226.3 (rise 6,526.8) | 9,556.4 (rise 5,827.0) | 12% of the rise |

Reading: the log-sum-exp adds little. The rise comes from about 20,600 parcels with no valid option today that gain one, each at the fitted class hazard (fitted on today's 5,359 candidates). Against BEBR's 4,390.3 the ceiling binds in 96.7% of the missing-middle draws.

### Build (2bc1785, 2666047; tests first, planted data)
- **Fields.** Every 2.x state row (state.json, se.json state rows, beta_sweep.json county and state rows per beta) carries `ceiling_binds_share` (the share of draws where the bill total is capped: any estimated county's bill row binds), `demand_limited` (share >= threshold), `demand_limited_label` ("demand-limited: the BEBR household ceiling binds in 96.7% of draws; the headline is the ceiling minus today, not the parcels' supply", share to one decimal) and the uncapped supply potential `uncapped_today`, `uncapped_bill`, `uncapped_delta` (median, p10, p90; new plats included; delta paired by draw). 1.x rows have none (goldens byte-identical).
- **Manifest and API.** `RunManifest.demand_limited` gives per scenario the share, flag, label, threshold and threshold label. RunDetail carries the state fields, the summary and `demand_limited_labels`. The state Figure (the export's headline path; the export route still answers 501) puts the label in `labels`, the flag in `ceiling_binding` and the uncapped bands in a `cannot_say` line, so figure.v1.json is unchanged.
- **Threshold.** `demand_limited_binding_share` = 0.5, labelled estimate (design choice, no published source; team lead decision 2026-11-22). Same precedent as the partial share: read from the assumption set when the key is there, otherwise planted "estimate, not registered"; the key joins the assumption set at the V21 merge to main. The run log prints the label. No yaml or protocol file was edited.
- **Uncapped source.** `Simulated.uncapped` is filled from the evaluate's existing uncapped sums plus 5 x new plats, with no extra pass. `hazard_run.simulate` on planted atoms (600 atoms, 1,024 draws), min of 5 interleaved rounds: before 191.0 ms, after 159.0 ms (noise; the added work is one array add, 2.8 us; builder, not judged).
- **Real run 93cc564d, DIAGNOSTIC ONLY** (fitted f3349e13, new parcels). Missing-middle: share 0.967, demand-limited; uncapped bill 19,138.2 [8,957.1, 36,152.9] against today 6,700.0 [4,164.2, 10,839.2]; uncapped delta 12,438.3 [4,792.8, 25,313.7]. Transit: share 0.887, demand-limited; uncapped delta 6,046.0 [2,493.9, 10,936.0]. Fees, parking and adu: share 0.471, not demand-limited, delta 0. The headlines are unchanged: +246.2 for both.
- Targeted tests 641 passed and 156 passed after the label fix; ruff, mypy, call_lint and import_lint clean; make types regenerated (openapi.json, types.ts, run-manifest and state-result schemas); make docs current (method.md section 23).

### Spawn in tests (521771d; V23 checker finding, lead 2026-11-22)
- `test_cli_imports.py` (2 calls) and `test_cli.py::test_console_script_b2p_validate_runs` start their processes with `b2p.io.spawn` (posix_spawn). A fork after pyarrow, DuckDB or threads in the pytest process can crash on macOS; the console-script test had failed once under load in the build run. spawn takes no cwd, so the CLI test passes the project and the rule file as absolute paths.
- call_lint's spawn rules now check `engine/tests`, `api/tests` and `bench/tests` too (`RuleSet.tests`; the IO and HTTP rules still skip tests). 25 test files that still start processes another way are in `SPAWN_TEST_EXEMPT`, each with its reason:
  - 3 call os.posix_spawn directly (no fork), for the supervisor tests;
  - 9 keep a live Popen child that they signal or kill;
  - 4 need a cwd for git;
  - 9 only run to the end and should be converted next (a follow-up).
- Any new raw start in a test file fails the lint. Tests first: 3 new tests in test_call_lint.py.

### Full make test lint at 28dacf0 (lock 06:10 EST, ports 5321/8321/8322/8323)
- pytest 7,366 passed, 20 skipped; vitest 78 files, 1,077 passed, 28 skipped; lint clean.
- e2e 515 passed, 340 skipped, 1 failed: `keyboard.spec.ts` (desktop) hit the 30 s test timeout at load about 20. Re-run alone it passed in 1.0 s. No app code changed in this round (types.ts was regenerated only). RC 2 from that one timeout. Lock released.

### The run-to-end test starts converted (lead 2026-11-22; no Figure schema bump, decision recorded)
- The 9 test files that only ran a process to its end now use `b2p.io.spawn` (10 calls): api test_openapi, engine test_compiler_ingest_pdf, test_dated_rule_files (its spawn_python helper), test_download_tls, test_io, test_pdf_form_caps, test_public (2), test_states and test_v21_checkpoint. They are out of `SPAWN_TEST_EXEMPT`, which keeps 16 files: 3 call os.posix_spawn directly, 9 keep a live Popen child, 4 need a cwd for git. Removing them first made call_lint red (10 calls); after the conversion it is clean. 174 tests passed over the 9 files and test_call_lint; mypy clean (148 files).
- Lead decision: no Figure schema bump; the demand-limited label, flag and uncapped bands stay in `labels`, `ceiling_binding` and `cannot_say`.

BLOCKED: waiting for the lead: the quiet-window A/B and bench
