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

### TEAM LEAD REVIEW

| Item | Proposed value | Status | Source |
|---|---|---|---|
| Groups G1-G6 | as in Q2 | design choice | D-1.25 (dependent inputs one group) |
| Point | beta 0 | registered | protocol beta_rule |
| R, n | 8, 512 | estimate | D-4.7 (R = 8 for Sobol SEs); n design choice |
| Convergence thresholds | 0.05 change, 0.10 half-width | estimate, design choice | none |
| Job seed | 20261122 | design choice | none |

BLOCKED: waiting for the lead's answers to Q1 to Q8 before code
