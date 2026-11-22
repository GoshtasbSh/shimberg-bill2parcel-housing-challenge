# Session V21: fitted engine, RQMC 1,024, county checkpoints

This file is the report of session V21 (Bill2Parcel, lane E). Session V21 wrote it. Today it holds only the read-only PREP plan; the WP sections follow after the full GO.

## PREP plan

GO V21 PREP ONLY (project lead, 2026-11-15). Read-only prep on v3/V21 at main f2a70e6. No code, test, data or store change. No make, bench or run. V20 (worktrees/V20, head 4e1ec8c) read read-only.

### The fence (RUNBOOK-v2.md:519-536, plus A1 and A2 lines)
- Purpose: switch the run path from break-even feasibility and take-up to the fitted hazard; retire take-up and veto (D-4.10); 16 x 64 scrambled Sobol = 1,024 draws with replicate SEs (D-4.7); per-county checkpoints for safe resume (ARCH-14).
- WP1 B7c: new assumption-set major version; retired keys refused; old runs reproduce by their version; re-baseline <= +15% vs B1. A2-M1: option_choice_max_surplus and demand_ceiling_enabled become methods.py slots.
- WP2 B8: R = 16 scrambles (SeedSequence spawn of simulation_seed), m = 64 each; SE = SD of replicate estimates / 4; quantile SEs "approximate"; SE of p_meaningful (FI-26). A2-M3: Sobol generated once at d_max, columns read by key through protocol.yaml `dims:`, same map for all 16 scrambles.
- WP3 ARCH-14: county checkpoints keyed (run_hash, fips), written whole via atomic_write; partial or foreign never read; killed run resumes byte-identical.
- D-2.6: one county set per run = intersection of estimated counties across scenarios (aggregate.py `_estimated`).
- A1-1: caps and moratoria act on draws with a sign (restrictive bills give a negative change). A1-3: RQMC 1,024 in the bench. A1-5: every new equation gets a citation row.
- Gate: make test lint bench green; adding a stochastic key leaves every column byte-equal; identical variant gives delta 0 per draw; 1,024 x d_max points within bench noise.

### File:line map (main f2a70e6; RUNBOOK line numbers have drifted, these are today's)
- engine/b2p/draws.py:42-63 TAKE_UP_KEYS, PROBABILITY_KEYS, veto keys; 96-126 DrawFrame take_up and veto fields; 212-227 `sobol_uniforms` (one scramble, sized by key count: the A2-M3 defect); 280-312 draws_max, check_draws, simulation_settings; 315-332 `_check_frame_keys` (veto_expected_value switch); 334-388 `_frame`; 390-404 `draw_frame` (r_dev = last of keys + 1 columns); 439-470 `take_up`.
- engine/b2p/simulate.py:162-246 `feasible_units` (break-even path); 900-918 `_settings`; 919-1008 `simulate` (take_up call at 986); 1010+ `p_profit` (test oracle until V21, V17 STATUS item E).
- engine/b2p/hazard.py (evaluator, alpha and beta planted; docstring :9, :49, :128, :561 say so); engine/b2p/methods.py:255-262 REGISTRY slots option_rule and demand_ceiling.
- engine/b2p/aggregate.py:250-258 `_estimated` (per scenario), 260-267 `_state`, 278-360 `state_results`, 363-393 `_stack` (tornado frames).
- engine/b2p/runs.py:700-745 chunk loop (deterministic, histograms, flags, funnel per county part); 756-757 draw_frame then simulate; 790-797 result writes (plain write_bytes into scratch).
- engine/b2p/io.py:63 `atomic_write`; engine/b2p/runhash.py:20 FIELDS (inputs, lock_sha, engine_version, tree_hash, methods).
- assumptions/fl-2026q3.yaml:59 version 1.11.0; :274-312 take_up_rate_* and take_up_ramp; :357 local_veto_probability; :370 demand_ceiling_enabled; :856 option_choice_max_surplus; :867 simulation_draws (1000); :878 simulation_draws_max; :900 veto_expected_value. New file for 2.0.0 (1.11.0 kept for reproduce).
- validation/protocol.yaml:90-115 `dims` (d_max 64; columns 0-14; 9-12 stay reserved after retirement; 48-63 method parameters). New keys take column 15 on.
- Tests: engine/tests/test_draws.py, test_simulate.py, test_simulate_property.py, test_aggregate.py, test_assumptions.py, test_runs.py; new test_checkpoints.py.

### Failing tests first
- WP1: a 2.0.0 set carrying any take_up_rate_*, take_up_ramp, local_veto_probability, veto_expected_value, option_choice_max_surplus or demand_ceiling_enabled key is refused with the key named; 1.11.0 still loads and an old manifest reproduces byte-equal; a 2.x run reads permits from hazard (P x units, 5-year transform) and matches a brute-force per-parcel hazard sum on a fixture at 1e-12 relative; the methods map replaces the two booleans in run_hash; the version changes run_hash; a cap or moratorium gives a signed delta <= 0 (A1-1).
- WP2: replicate r = Sobol(d_max, scramble, SeedSequence(seed).spawn(16)[r]) of 64 points; key k reads column dims[k]; adding a key leaves every old column byte-equal; a key missing from dims or a column >= d_max is refused; an identical variant gives delta 0 per draw; SE of mean and P(>0) equal the hand formula sd(ddof 1)/sqrt(16); an SE of 0 prints "< 1 in 1,024"; quantile SEs carry "approximate"; draws not equal to 16 x 2^k refused.
- WP3: resumed == fresh byte-equal; kill inside atomic_write (monkeypatched raise after the temp write) then resume == fresh; a checkpoint with a foreign run_hash, a wrong fips or a bad sha is ignored and recomputed; a temp or truncated file is never read.
- D-2.6: a county estimated in one scenario and not another drops from every scenario's state sum.

### Risks
- R1 Every number changes once (new draws, new path). Old 1.x runs must keep reproducing: two engine paths live side by side, picked by major version. Cost: code size; benefit: D-4.10 reproduce rule. No way round it.
- R2 Real alpha and beta are not ready: e0 is registered only after V11e merges (STATUS "V11e before e0"), and V20 WP3b stops before registration. V21 can build and test only on planted or fixture parameters; any run number before registration is a labelled planted value.
- R3 The study elasticity e is a new stochastic input (beta per prior draw, fit_inputs.beta_of_draws). It needs its own dims column (15), and the shock nodes may need more. The A2 gate test proves old columns stay put.
- R4 Checkpoint unit: today the chunk loop builds per-county pieces, but draw_frame and simulate run once over the merged histograms. Checkpointing the per-county deterministic piece is safe; checkpointing per-county sim sums needs the D-4.1 block order kept (blocks of 4096, FIPS-sorted county sums).
- R5 Perf: 16 Sobol generators at width 64 vs one at width 15. Generation is microseconds, but the hazard path per draw is heavier than break-even. The bench is judged only at the gate in a quiet window; builder timings carry uptime load, "not judged".
- R6 r_dev (benchmark 4) moves from "last of keys + 1" to fixed column 14: benchmark 4 draws change; covered by the major version.

### Interfaces needed from V20 (and what I assume)
- `fit.fit_alpha` -> AlphaFit: alpha per (county, class), fitted on the stacked fit-year vintage atoms with weight 1/Y (STATUS "V20 WP3b answers"). Assume: shape (counties, 4 BPS classes), -inf where the target is 0 (V20 Q3), NaN for unfit cells, each with a label.
- `fit_inputs.beta_of_draws` -> Roots(beta, labels, floor_share, ceiling_share): one beta per prior draw of e (D-1.4, D-1.39). Assume: V21 supplies the e draws from its own Sobol column, and V20 supplies the map e -> beta.
- `fit_inputs.shock_sd` -> ShockSd per class (Q-W3-4, labelled estimate), and `fit.shock_nodes`.
- `fit_inputs.units_per_building`, `nb_dispersion`, `rho_y`: read only for the band; not on the V21 path unless the lead says so.
- Handoff format: not found in V20. Assume V20 (or its follow-up) writes one fitted-parameter file whose sha enters run_hash `inputs`; V21 refuses a run whose file is missing or unregistered.

### TEAM LEAD questions (recommendation first)
- TL4 (1,024 draws). Recommend APPROVE: R = 16 x m = 64. D-4.7 (06-DESIGN.md:145) shows 1,000 of 1,024 breaks Sobol balance and gives SEs only with replicates; D-4.10 (:148) sets simulation_draws 1,024 in the same version; B8 budget +2.4% draws (:204); RUNBOOK-v2.md:989 item 18 recommends approve.
- TL7 (retire take-up and veto keys). Recommend APPROVE with major version 2.0.0: the hazard already carries take-up, so the keys would double-count (D-4.10, :148). Keys refused in 2.x; 1.x reproduces by version; their dims columns 9-12 stay reserved (protocol.yaml:93-94). option_rule=max_units leaves with 1.x (V17 TEAM NOTE 6).
- Q1 Fitted-parameter handoff: who writes the file, and where? Recommend V20 WP3b follow-up writes validation/fitted/<county>-<sha>.json (alpha, e -> beta map, shock sd, labels), locked by sha; V21 reads it and nothing else.
- Q2 Build before e0: may V21 build and test WP1-WP3 on planted parameters while e0 waits for V11e? Recommend yes; no number is published and the re-baseline is a wall-time bench, not an output.
- Q3 Draw counts other than 1,024 (--draws, simulation_draws_max): recommend only 16 x 2^k (k >= 2) in 2.x, refused otherwise; headline fixed at 1,024.
- Q4 Checkpoint unit: recommend per-county deterministic piece plus histogram piece, keyed (run_hash, fips), sha in the name; simulation stays one pass over all draws (D-4.1).
- Q5 Old-path code: keep the 1.x break-even path frozen for reproduce only (no new features) and drop `simulate.p_profit` export? Recommend keep the path, keep p_profit as the 1.x oracle only.
- Q6 New dims column for the elasticity draw e: column 15 (append-only)? Recommend yes; shock draws next (16 on), one column per shock level.
