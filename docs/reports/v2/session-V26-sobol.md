# Session V26-sobol report: the `b2p sensitivity` Sobol job (V26 WP3, B14, D-1.25)

This report plans the V26 WP3 carryover: the `b2p sensitivity` job on the 2.x model. Session V26-sobol wrote it (PREP, branch v3/V26-sobol from main bb3de28, lead assignment 2026-11-22). No code is written yet; the questions below go to the lead first.

## Sources read
- Lead message 2026-11-22: B14 on the 2.x model through the ARCH-16 supervisor, Saltelli/Jansen, the V26 input groups, groups registered in an addendum file (validation/protocol.yaml, approved sha 685392f1, is not edited), bootstrap CI, a convergence check, Figure-ready JSON, the bench on an Alachua scratch store.
- RUNBOOK-v2 V26 (WP3 B14; A2 line A2-M11, A2-M13), 06-DESIGN D-1.25, D-4.7, D-3.5 (flip_input), B14 row.
- docs/reports/v2/session-V26.md: WP3 part built (analysis registry, saltelli_design, sobol_saltelli_jansen, cache), job not built (CARRYOVER).
- engine/b2p/analyses.py, engine/b2p/hazard_draws.py (dims layout), validation/protocol.yaml (dims, beta_rule, option_class_rule), validation/fitted/12001-f3349e13 (summary only).

## What the code already gives
- `analyses.saltelli_design(d, n, r, groups, seed)`: A, B and AB_g matrices of R scrambled Sobol replicates; `sobol_saltelli_jansen`: Saltelli first-order and Jansen total-order group indices, SE = replicate SD / sqrt(R); `cache_key` / `cached` / `store` by (run_hash, id@version). Ishigami test recovers the indices within 0.03.
- The registered entry `sobol_saltelli_jansen@1.0.0` cites A1-5a row 8b (Puy et al. 2022).
- Missing: the model wrapper (2.x outcome on any uniform matrix), the groups, the job (CLI and supervisor), the convergence check, the output file, the bench.

## Facts that shape the design
1. **B14 is two things.** D-1.25 is a group Sobol on the mean and P(effect > T) of the state five-year bill-minus-today total. The rest of the B14 row is one-way sensitivities: the 5-6-unit alpha class, beta source, fee sign, a hard-cost scale sweep, s_exist lag L = 2, 3, the gross-rent utility allowance, and the flip_input bisection. Those are discrete model choices, not uniform inputs.
2. **At the registered beta 0 the fitted alpha does not depend on the draw.** In fitted file 12001-f3349e13, alpha_smooth_by_beta at beta 0 has SD 0 across all 1,024 draws for every class (1-unit -4.2634, 2-4 pooled -8.5777, 5+ -2.8024). So the model can be evaluated on new Saltelli points at beta 0 with no alpha refit. At beta > 0 alpha varies by draw (1-unit SD 0.06 to 0.13; pooled 2-4 SD 10 to 50), so a Sobol run at a sweep beta would need a refit per design point.
3. **At beta 0 the start rate is logistic(alpha[class] + shock)**, and the smooth shares are softmax(alpha[class]) (methods.smooth_max). Margins g enter only with beta. So the cost and finance inputs can reach the outcome only through which options are valid, if at all. Expect indices near 0 for them; that is a true result of the registered point, to be shown and labelled, not hidden.
4. **Drawn inputs of a 2.x run** (dims columns): 0-14 the drawn assumption keys (costs, finance, take-up and veto, wind insurance, r_dev_u), 15 e, 16 the state shock, 17-26 one shock per RPC, 27 the ADU rate uniform. The county shock is not a column: it is a pseudo-random normal from SeedSequence([seed, fips]). The Saltelli design needs it as a design column, so the wrapper takes the county z from the design (via the normal quantile), job-local, never added to the dims map.
5. `hazard_draws.build` draws its own uniforms from the seed. The wrapper needs a build from a given uniform matrix; the run path keeps calling build with the seed, so run outputs do not change.
6. **Cost (estimate, to be benched):** one model run is one draw of the hazard evaluator on the run's atoms. V30-perf measured "draws and simulation" at 0.53 s per 1,024 draws on Alachua. n = 512, R = 8, G = 6 gives 4,096 x 8 = 32,768 draws: about 17 s of evaluation, plus one atoms read and build (about 25 s, the deterministic part of a run). The job reads the parent run's atoms and never re-runs the deterministic stages.

## Plan (after the answers)
- **WP-A model wrapper (tests first):** `b2p.sensitivity.outcome(run_folder, uniforms) -> per-scenario state five-year bill-minus-today per row`, at beta 0 with the run's fitted alpha and methods map. Test: on the run's own 1,024 uniforms (county z from the run's stream) it reproduces the run's outcome_draws exactly.
- **WP-B job:** `b2p sensitivity --run <2.x run folder>` (its own job, never inside reproduce, D-1.25), and the API job kind `sensitivity` in the supervised child. It reads the addendum and builds the Saltelli design. It evaluates mean and P(effect > T) per scenario, computes the indices, the CI and the convergence check, and caches by (run_hash, sobol_saltelli_jansen@1.0.0) with the addendum sha in the key and in the output.
- **WP-C addendum:** `validation/sensitivity-addendum.yaml` (groups -> dims columns, the county-z design column, n, R, seed, outputs, convergence thresholds), each value labelled estimate or design choice. Its sha256 is in every output; protocol.yaml stays as approved.
- **WP-D output:** `sensitivity.json` next to the cache entry: per scenario and output (mean, P(effect > T)), per group S, T, SE, CI, the convergence rows, n, R, seed, addendum sha, run_hash, labels "variance shares at the registered beta 0; parameter uncertainty only". It has its own schema (docs/schemas/sensitivity.v1.json), not a Figure schema change.
- **Bench:** cost per model run (draws per second) and total job wall on an Alachua scratch store (Parcels.gdb linked, no copies), against a full run; reproduce wall unchanged (B14 gate).
- **One-way list (WP-E):** after the lead answers Q1.

## Questions for the lead (TEAM LEAD)

**Q1. Scope.** Build the group Sobol (D-1.25) now and the one-way list (5-6-unit class, beta source, fee sign, hard-cost scale sweep, L = 2, 3, utility, flip_input) as a later WP? Several one-way items change the fit (L changes the fit targets; the 5-6-unit class changes which alpha applies), so each needs a refit or a "fit held at the parent's data" stamp like a V25b variant. Recommendation: Sobol now; one-way items later, each as a variant run (layers or methods axis style) with its stamp, and refits only where you approve.

**Q2. Groups.** Proposal (D-1.25: dependent inputs form one group):
- G1 construction cost: hard_cost_per_sqft, hard_cost_scale_1_to_4_units, hard_cost_scale_5_plus_units, soft_cost_share (0-3);
- G2 finance: cap_rate, interest_rate, loan_to_cost (5-7; one group because of the cap-rate and interest copula);
- G3 revenue and margin: builder_margin, rent_premium_new_build (4, 8);
- G4 wind_insurance_multiplier (13);
- G5 demand shocks: state z, RPC z, county z (16-26 plus the county design column);
- G6 ADU rate uniform (27).
Left out: take_up_rate_* and local_veto_probability (9-12, not consumed by the 2.x hazard, D-4.10); e (15: beta is the registered point 0, so e does not reach the headline); r_dev_u (14: benchmark 4 only; include it as G7 for the parking scenario?). Approve, or change?

**Q3. Point.** Sobol at the registered beta 0 only (alpha is draw-free there, fact 2). A Sobol at a sweep beta would need an alpha refit per design point and is not offered. Approve?

**Q4. CI.** You asked for a bootstrap CI. D-4.7 sets the Sobol SEs from scrambled replicates of the estimator (8 replicates), and A2-M13 says no new statistic. Options:
- (a) the registered replicate SE, with the CI = index +/- t(R-1, 0.975) x SE;
- (b) a bootstrap over points inside each replicate, as well (a new statistic, diagnostic only).
Recommendation: (a), R = 8 as D-4.7 says.

**Q5. N and convergence.** Proposal: R = 8, n = 512 points per replicate (4,096 base points, 32,768 model runs with 6 groups). The convergence check uses nested Sobol prefixes of the same design: n = 128, 256, 512. Report the largest change in S and in T between n = 256 and 512, and the largest CI half-width. Stamp "not converged" when the change is above 0.05 or the half-width above 0.10. All three numbers are estimates (design choice). Approve, or set them?

**Q6. Outputs and scenarios.** Per scenario of the parent run (the bill and the benchmarks), state level, two outputs: the mean of the five-year bill-minus-today total, and P(effect > T) (T from protocol meaningful_effect). Note: where the BEBR ceiling binds in most draws (missing-middle 96.7%), the effect's variance is mostly the ceiling minus today, which the indices will show. Approve?

**Q7. Registration and ids.** Addendum `validation/sensitivity-addendum.yaml`, its sha256 in the cache key and the output. The job seed is registered in the addendum (separate from the run seed; proposal 20261122). The analysis id stays `sobol_saltelli_jansen@1.0.0` (already registered). For the manifest `analyses` field (F7 Q2, v3/F7), which V34 session or lead message do I coordinate the id with?

**Q8. Scratch store.** For the bench: `worktrees/V26-sobol-scratch/data`, an rsync of the store files of bill2parcel/data (about 182 MB, without Parcels.gdb, .run-roots and tmp/), with Parcels.gdb linked, and a copy of data.lock. Runs never point at bill2parcel/data. OK?

### Lead decisions (2026-11-22)
- Q1: Sobol now; the one-way list is a later WP (variants with stamps; a refit only with the lead's OK).
- Q2: groups as proposed plus G7 r_dev_u (14) for parking; left-out inputs listed by name with reason in the output.
- Q3: beta 0 only; the output says "at the registered beta 0, cost and finance inputs do not enter the start rate; sensitivity at beta > 0 needs a refit per point and is not computed".
- Q4: (a), the registered D-4.7 replicate SE, R = 8, t(R-1).
- Q5: yes; both thresholds labelled estimate.
- Q6: yes.
- Q7: yes; coordinate the analyses field with V34 (local_041d32c4, RunManifest.analyses id@semver on v3/F7 9a3358a+); the job writes its own record, the run manifest lists it only when the job ran.
- Q8: OK (store files only, Parcels.gdb linked, removed at merge).

### TEAM LEAD REVIEW

| Item | Value | Status | Source |
|---|---|---|---|
| Groups G1-G7 | as in Q2 plus G7 r_dev_u | design choice, lead approved | D-1.25 (dependent inputs one group) |
| Point | beta 0 | registered | protocol beta_rule |
| R, n | 8, 512 | R registered, n estimate | D-4.7; n design choice |
| Convergence thresholds | 0.05 change, 0.10 half-width | estimate, design choice | none |
| Job seed | 20261122 | design choice | none |
| Interval | index +/- t(7, 0.975) x SE = 2.365 SE | registered statistic | D-4.7, A2-M13 |
| Fixed columns | every dims column not in a group at 0.5 | design choice | test: left-out columns do not move the headline |

## Built (tests first, one commit each)
- cdbb2f0 WP-A: `b2p.sensitivity.Model` (state five-year bill minus today per scenario on any uniform matrix and county z, the run's draw-free alpha); `hazard_draws.build(uniforms=, county_z=)`; `runs.load_hazard_run` (the sweep job's loader, shared; sweep bytes unchanged).
- 443c649 WP-C and WP-D: `validation/sensitivity-addendum.yaml`; addendum checks; design map; t(R-1) intervals; nested-prefix convergence; the record `<runs>/analyses/<run_hash>/sobol_saltelli_jansen@1.0.0.json` (schema sensitivity.v1); cache reuse, another addendum under the same version refused, a constant output "not computed".
- 572f412 WP-B: `b2p sensitivity --run <folder> [--addendum]`; API job kind `sensitivity` (supervised child, `sensitivity_failed`), `POST` and `GET /projects/{id}/runs/{run_id}/sensitivity` (409 not_a_2x_run, 404 no_sensitivity); `docs/schemas/sensitivity.v1.json`; openapi.json and types.ts regenerated.
- 239e163 bench fix: an effect that is 0 within rounding (b2p.rqmc.sign_tol of today, the run's own zero rule) is not computed, never decomposed.
- Mutation checks: ignoring the given county z fails 2 tests; a 1.96 interval multiplier fails 1; comparing the first prefix instead of the last two fails 1.

## Findings for the lead
- **Main drift (not this branch):** `docs/schemas/layer-manifest.schema.json` lacks the `source_files` field added in a8cc12e (V20-vac lows). `engine/tests/test_cli.py::test_exported_schemas_match_committed_schemas` fails at base c1b53b1 too, and `make lint`'s schema diff would fail. I did not regenerate it here (out of scope); one `uv run b2p schemas export docs/schemas` on main fixes it.
- **The store sample has no valid option** (permits 0 in every draw), so the run-folder tests see constant outputs ("not computed"); the nonzero checks use synthetic atoms, and the Alachua bench checks the real reproduction.
- **G6 (ADU rate) is 0 by construction** on the permits headline: ADUs are never part of permits. Kept as approved, labelled in the addendum.
- **API child duplication:** `sensitivity_child` copies the sweep child's pattern; V25b's `_engine_child` (not merged) folds both; resolve at merge.

- **My cost estimate was wrong.** The PREP borrowed 0.53 s per 1,024 draws from V30-perf; the real `hazard.evaluate` on Alachua costs about 9 to 18 s per 1,024 rows at load 19 to 55 (profile: all time in `hazard.evaluate` block sums, none in the wrapper). The job is about 6 minutes, not 40 s.

## Bench (DIAGNOSTIC, not judged: load average 19 to 55, no quiet window)
Scratch store `worktrees/V26-sobol-scratch/data` (store files, 185 MB; Parcels.gdb linked); script `worktrees/V26-sobol-scratch/bench/bench.sh`. One Alachua 2.x run: 1,024 draws, seed 42, fitted 12001-f3349e13, default methods.
- The run: total 32.4 s, of it "hazard draws and simulation" 13.1 s. The run path is unchanged by this branch (the sweep loader refactor and the given-uniform branch of `hazard_draws.build` are not on it).
- `model_of` (the run read again): 24.6 s. `Model.outcome` on the run's own 1,024 rows: 17.7 to 21.2 s; profiled once at 8.9 s.
- **Reproduction on real data is exact**: per scenario the state effect and today equal the run's `outcome_draws.parquet` with max difference 0 (missing middle mean 3,991, transit 3,181).
- `run_sensitivity` with the registered addendum: 347 s for 36,864 model rows (106 rows per second), load 42 to 55.
- Results (diagnostic, real fitted file, beta 0): missing middle and transit, effect and meaningful: G5 demand shocks S 0.97 to 0.995, T 0.97 to 0.995, every other group exactly 0; converged (change at most 0.012, half-width at most 0.046). Fees, ADU and parking: effect 0 within rounding, not computed (bench fix commit); meaningful constant, not computed.
- First bench showed indices on rounding noise for fees, ADU and parking (mean about 1e-14); fixed test first (commit below).

## NOT DONE
- V34 coordination: message sent (queued, not confirmed read): the shape of `RunManifest.analyses` and where the listing goes after the job. No manifest change on this branch.
- A quiet-window cost per job (judged number); the job's speed (all in `hazard.evaluate`; at beta 0 with the cost groups at 0 a cheaper path may exist, a perf WP for the lead to decide).
- The one-way list (Q1: later WP).
- Full `make test lint` (only under the lock). Ran: ruff, format, mypy engine api tools bench, import and call lints, the V26 engine and API tests, test_cli, test_public, test_v21_run_v2, api test_runs and test_jobs: all pass except the main drift test above.
- Scratch store and `worktrees/V26-sobol-scratch` stay for the lead's re-bench; removed at merge.

## Perf WP proposal (lead GO 2026-11-22: profile, then propose with a before/after bench; no code yet)
Profile (DIAGNOSTIC: load 52 to 107; one thread, `hazard.EVAL_THREADS = 1`, 256 rows of the scratch Alachua run, 62,445 atoms x 6 option slots, 38% valid): 9.4 s in all. Shares of the time:
- `methods.smooth_max` 64% cumulative, of it `lse_shares` 23% and the alpha gather plus the share x units x five products and class sums about 24%;
- numpy reductions 15%; `block.g` with `histograms.financed_cols` and `_rent` about 19%; `_adu_g` 6% (the ADU g, priced even where alpha_ADU is -inf, as in the Sobol job).

Fact: at beta 0 `smooth_max` computes v = g x 0 + alpha[class]. For a finite g, g x 0 is +0 or -0 and v equals alpha exactly, so v, the lse and the softmax shares depend on the lot only, never on the draw, while alpha is the same in every draw (the registered fit; fact 2). Today every draw re-prices g and recomputes the lse and the shares.

Proposal (P1, bit-identical): in `hazard._block_sum`, when every draw of a tile has beta 0 and the tile's alpha rows are equal, skip g and compute the lse and shares once per block (lots x slots), then per draw only P = logistic(lse + shock), five_year, and the same share x units x five products and class sums in the same order. The same per-element operations, so the same bytes; the beta sweep (beta > 0) and any draw-varying alpha keep today's path. P2 (bit-identical): skip the ADU g when alpha_ADU is -inf for the whole tile (it adds exactly 0). Estimate: about 40 to 50% less hazard time per draw (the g, lse and ADU-g shares), to be benched. It is on the main run path too: the run's headline is beta 0.
- One semantic change for the lead: today a valid slot with a non-finite g at beta 0 gives v NaN and the run is refused; with P1 g is not read at beta 0, so that refusal no longer fires there (it still fires at beta > 0). Option: keep a cheap per-block finiteness check of g, at the cost of pricing g once per block (not per draw).
- Not proposed: factoring five out of the class sums (five x sum(share x units)) is faster but changes the last bits, so it would change run bytes and reproduce.
- Tests first: P1 and P2 against the current path on random atoms, beta 0, byte-equal (`np.array_equal`), and with beta > 0 or a draw-varying alpha the fast path is not taken; `b2p reproduce` of a run made before the change matches.
- Bench: base main vs branch, interleaved, quiet window, load gate 6.0 (the V25b ab-quiet script pattern): `alachua_simulate_1024` stage "hazard draws and simulation", plus the Sobol job wall on the scratch store.
- Branch: lead's choice (asked): v3/V26-sobol or a new branch from main.

## G1 to G4 proof on the real run (lead, after the checker PASS)
On the scratch Alachua run (fitted 12001-f3349e13, beta 0, smooth_max@2.0.0), one `Model.outcome` call on the run's 1,024 rows per group, with that group's dims columns replaced by fresh uniforms (seed 20261122): for G1 (0-3), G2 (5-7), G3 (4, 8) and G4 (13), in every scenario, the largest change of the effect and of today is exactly 0 (log: worktrees/V26-sobol-scratch/bench/g1g4-proof.txt). So the zero indices are true on real data, not a lost column. Mechanism: at beta 0 smooth_max computes v = g x 0 + alpha, so the cost and finance inputs never reach the start rate or the shares. The checker's synthetic outcome moves with them because that fixture uses max_g, whose pick (argmax g) reads g at any beta.

## After the checker
- 2b6b03a: the sensitivity child imports the engine of the API's own tree (python -I ignores PYTHONPATH; worktree and checker copies). Test plants an engine at that folder; the mutant without the insert fails.
- The analyses ref() helper (lead OK with conditions: atomic rewrite under the run lock, never in run_hash, reproduce still matches, re-publish notice): blocked on its dependency. `RunManifest.analyses` and `b2p.analyses.ref` are on v3/F7 (beb1c94), not on main ecd17ed; this branch has no field to append to.
- Perf: P1 and P2 go to a new branch v3/V21-hazfast from main (lead GO), `hazard._block_sum` only; V20 owns methods.py and histograms.py (v3/V20-hazperf).
BLOCKED: waiting for v3/F7 (RunManifest.analyses) on main, or the lead's word to build the analyses helper on top of it
