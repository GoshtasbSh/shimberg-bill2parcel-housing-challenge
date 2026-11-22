# Session V26: backtest with pass rule; Sobol sensitivity job

Branch v3/V26 from main f2a70e6. Worktree worktrees/V26, scratch worktrees/V26-scratch.
State: PREP ONLY (project lead 2026-11-15). No code, tests, rules, data or store changed.

## PREP plan

### Fence (RUNBOOK-v2 "### V26", lines 606-638)
- B15 + B14. Honest sealed backtest that controls only headline, map colour and "passed" stamp; Sobol job that names the drivers.
- Rolling 6 origins 2020-2025 on vintage inputs (D-1.38); count predictive NegBin over units per building, randomized PIT, persistence ensemble (no NegBin), t_5 = 2.015 pooled 90% CI (D-4.8).
- WP1: power and false-pass simulation BEFORE registering; register only if false-pass <= 10% at 0.72 and 0.88 under rho-hat; write pass_rule (with methods_default, fixed stamp "method variant: not backtested") to validation/protocol.yaml; print the new sha. STOP: team lead approves margins and sha.
- WP2: sealed read only under the approved sha; refuses any other sha and any methods map that differs from methods_default; never selects a method.
- WP3: B14 Sobol (Saltelli/Jansen, SEs) via the ARCH-16 supervisor; inputs 5-6-unit alpha, beta source, fee sign, hard-cost scale, L = 2,3, utility, flip_input bisection. A2 light: analysis entries (id, version, citation, input contract) cached by (run_hash, analysis@version); no citation row fails CI.
- Gate: make test lint bench green; bench = backtest wall, job wall. No answer at the STOP: `CARRYOVER: WP2-WP3 -> V26 (resume)`, backtest unread.

### File map (touch list)
- validation/protocol.yaml:118-120 (end): append `pass_rule:` after methods_default (header line 6 already names V26). V20 also edits this file (thresholds, e0, sha): append after V20's sections at full GO.
- engine/b2p/passrule.py (new): load and validate pass_rule; t_5 pooled CI; equivalence test; county shrink (beta-binomial coverage, normal-normal skill, own-data weight); verdict and seed-share.
- engine/b2p/passrule_sim.py (new): D-4.8(5) simulation through the count predictive, AR(1) at rho 0.3, 0.5, rho-hat. bench/cases/arch/qa/ar1_falsepass.py:1-15 stays verbatim (normal-origin check only).
- engine/b2p/backtest_sealed.py (new, WP2): origins from vintage_build.build_origin (engine/b2p/vintage_build.py:430-470), count predictive, randomized PIT, CRPS, persistence. engine/b2p/backtest.py:107-163 kept for calibrate.py:18,140 (one-window mean, not the gate).
- engine/b2p/aggregate.py:241-243 (backtest_pass=None) and 353-355 (pooled_gate_passed=False): wired to the verdict in WP2 only.
- engine/b2p/methods.py (default_methods) read for the methods_default check; engine/b2p/draws.py:212 sobol_uniforms reused for Saltelli A/B matrices.
- api/b2p_api/supervisor.py: Sobol and analysis job kinds (WP3); api/tests/test_supervisor.py.
- Tests: engine/tests/test_passrule.py, test_passrule_sim.py, test_backtest_sealed.py (new).

### Failing tests first (WP1)
1. test_sealed_read_refused_without_pass_rule: no pass_rule or sha mismatch, reading outcomes 2020-2025 raises.
2. test_t5_pooled_ci: 6 known values give mean +/- 2.015 * s / sqrt(6) exactly.
3. test_equivalence_not_contains: a wider interval that contains 0.80 but leaves [0.75, 0.85] fails.
4. test_skill_lower_bound: CRPS skill t_5 lower bound <= 0 fails the pooled gate.
5. test_sim_through_count_predictive: synthetic counts are NegBin x upb, not normal coverage draws; persistence gets no NegBin.
6. test_rho_hat_reads_fit_years_only: rho-hat from years <= 2019; any 2020+ outcome read raises.
7. test_registration_refused_if_falsepass_over_10pct (planted high-SD case).
8. test_register_writes_pass_rule_and_sha: sha printed, PIT seed and 100 verdict seeds inside the hashed block, two runs byte-identical.
9. test_pass_rule_names_methods_default and the fixed non-default stamp text.
10. test_randomized_pit_uniform (planted calibrated counts, KS p > 0.01) and test_zero_cell_not_covered_with_prob_1.

### How WP1 prints power and false-pass (for the 0.72 / 0.88 STOP)
- One table per rho in {0 (independent), 0.3, 0.5, rho-hat, rho-hat 80% CI upper}; rows between-origin SD {0.03, 0.06, 0.10}; columns true pooled coverage {0.60, 0.72, 0.75, 0.80, 0.85, 0.88, 0.95}; cell = pass rate with its Monte Carlo SE (20,000 sims, seed in protocol.yaml).
- Bold lines: power at 0.80; false-pass at 0.72 and 0.88 (registration limit 10% under rho-hat); false-pass at the margins 0.75 and 0.85 (expected above 0.05 under correlation, printed in the gate diagnosis).
- rho-hat printed with its 80% CI and the fit years used; the measured fit-year between-origin SD printed beside it, so the team lead sees which SD row applies.
- One verdict line: "register: yes | no (false-pass X at 0.72, Y at 0.88, rho-hat Z)"; then the pass_rule diff and the new protocol.yaml sha256. Also saved as JSON under the scratch dir.

### Risks
- WP2 needs the fitted alpha and the V20 protocol sha; V20 is not merged (STATUS rows 398-413). WP1 can run on fit years only, but rho-hat needs fit-year predictions from the V20 fit.
- v3/V21 shows no diff against main here (git diff main...v3/V21 empty); its report is not on the branch. Re-read V21 FOR THE TEAM LEAD / NEXT at full GO (dims map: take-up/veto columns 9-12 retire under TL7).
- Alachua only on this Mac (A3): the "pooled" gate pools 1 county x 4 classes; county shrink has nothing to borrow from, so own-data weight is 1 and the county test equals the pooled test. Statewide read is Phase S.
- All six origins are pseudo-out-of-sample (V15: annual BPS t-1 posted after Jan 1 of t; Alachua missing in co1911y/co2011y/co2111y); every stamp carries the label (D-4.8 (4)).
- "Sealed" is partial: D-4.8 already quotes zero-count shares from permits-bps.parquet 2015-2025. Model forecasts at 2020-2025 have never been scored; the guard protects that.
- Runbook cite rules.py:370 is stale; the pending-rule refusal is rules.py:597-600. The four dated files hold 0 pending rules.
- Wording: the fence says "approve the margins (0.72 / 0.88 or changed)"; per D-4.8 and TL1 the margins are [0.75, 0.85] (county [0.65, 0.95]); 0.72 and 0.88 are the false-pass test points.

### Rollback cutoff check (STATUS "V20 WP3b answers")
- Code: vintage_build.py:464 `_parcels(con, pin_path, current, origin - 1, ...)` = ACT_YR_BLT >= t-1. D-1.38 text says ACT_YR_BLT >= t.
- Finding: >= t-1 is right for the sealed origins. Every origin input is the Jan 1 t-1 snapshot: the parcel set is the {t-1}F PIN roll (D-1.38) and the rescale target is the Data Book "{t-1} Real Property Just Value" (V15 R1-2). A building finished in t-1 is not on that roll and not in that level, so >= t keeps buildings the snapshot does not have.
- Evidence (session-V15.md lines 98, 122): against the only real prior roll, NAL 2023F (origin 2024), presence agrees 98.72% at t-1 vs 97.85% at t; false "building" drops 1,839 to 848 (991 of them built in 2023). Origin 2024 with prior NAL uses the real Jan 1 2023 roll directly, so t-1 makes the other five origins match it. STATUS "V15 rollback cutoff" (2026-11-09) records this lead decision.
- Neither cutoff leaks (a t-1 building exists before t). Cost of t-1: units finished in t-1 are neither origin state nor outcome (V16 counts outcomes from ACT_YR_BLT >= t only).
- Real risk: V20 fit years use >= y (D-1.38 text). If fit-year y atoms come from {y-1}F pins, the fit and the origins use different atom definitions, and alpha fitted on one is applied to the other (level bias). One rule must hold for both.

### TEAM LEAD questions (recommended answer first)
1. TL1 form of the pass rule. Recommend: approve D-4.8 as amended: equivalence only ("contains 0.80" withdrawn); pooled t_5 90% CI inside [0.75, 0.85] and t_5 lower bound of CRPS skill vs persistence > 0; county shrunk 80% coverage interval inside [0.65, 0.95], P(skill > 0) >= 0.8, own-data weight >= 0.5; class flags diagnostic; registered only if false-pass <= 10% at 0.72 and 0.88 under rho-hat. Gate controls only headline, colour and stamp; stamped baseline and benchmark Figures always reported.
2. OA-3 (floor-share caveat always in the headline). Recommend: reject; keep D-1.39(d) (caveat when floor share > phi = 0.5, registered). The floor share is already printed in every difference Figure.
3. §4 item 15 (four dated rule files). Recommend: confirm the lead decision (STATUS "V19 dated rule files", 2026-11-15) as the team lead's approval before WP2. WP1 reads no rule file.
4. Margins at the STOP. Recommend: keep [0.75, 0.85] and [0.65, 0.95] if false-pass at 0.72 / 0.88 <= 10% under rho-hat; revise once only if that fails, before the sealed read. Approve the printed sha only.
5. Alachua-only sealed read. Recommend: WP2 reads Alachua under the approved sha, labelled "1 county, not the state gate"; the statewide read in Phase S uses the same sha; no rule change between them.
6. Rollback cutoff. Recommend: keep >= t-1 for origins; V20 fit-year atoms use the same rule (cutoff = PIN roll year, >= y-1 when pins are {y-1}F); amend the D-1.38 text to ">= t-1 (the PIN roll year)". Register `parcels.rollback_cutoff` in protocol.yaml before the sealed read.
7. Order. Recommend: full GO after V21 and V20 merge (WP1 rho-hat needs the V20 fit).

## WP1 part A BUILT (full GO 2026-11-16; main 1e1e872a merged as 607d7130)

State: the pass rule statistics, the D-4.8 (5) simulation through the count predictive and the pass_rule section are built and tested. Registration (write pass_rule to validation/protocol.yaml, new sha) and rho-hat are NOT done: both need V20 (engine/b2p/protocol.py register/check, validation/protocol.sha256, fitted nb_k / upb / rho_y in b2p.fitted), which is on v3/V20 and not on main. No sealed year was read.

Files (new):
- engine/b2p/passrule.py: pooled_ci (t interval, t_5 = 2.015048 at 0.90), inside (strict equivalence), pooled_gate (coverage inside [0.75, 0.85] and skill t lower bound > 0), nb_mixture_cdf, randomized_pit, covered80, crps_from_cdf / crps_units (CRPS on buildings times upb), empirical_cdf (persistence, observed counts only), skill, section() (the pass_rule to register), validate().
- engine/b2p/passrule_sim.py: Cell, inside_outside (exact per-cell covered probabilities under the randomized PIT), ar1, pass_rate, table (rows with pass rate and MC SE, common random numbers per (rho, SD)), register_verdict, fit_cells (BPS buildings 2015-2019, k per class by moments pooled over 67 counties), require_fit_years (SealedYear for 2020 on).
- tools/v26_passrule_sim.py: prints and saves the tables.
- engine/tests/test_passrule.py (21 tests), engine/tests/test_passrule_sim.py (9 tests): written first, red (import error), then green. Ruff, format and mypy clean on these files.

Method of the simulation: each county x class cell is a NegBin building count (mean = fit-year mean, k per class). An origin's true pooled coverage c_o = target + SD z_o (AR(1) z over the 6 origins). The observed count is the predictive quantile of V, with V uniform on [0.1, 0.9] with probability chosen so the expected randomized-PIT coverage equals c_o exactly (linear map over the cells' exact inside/outside constants). Coverage is then Bernoulli per cell, pooled per origin, and the t_5 rule is applied. The skill half of the gate is not simulated (it has no D-4.8 (5) target).

Fit-year inputs (BPS 2015-2019 only, 67 counties): k by class 1-unit 24.25, 2-units 2.22, 3-4 units 2.62, 5+ units 5.74 (`estimate`, moments; V20's fitted nb_k replaces them at registration). Alachua mean buildings per year: 1-unit 644.4, 2-units 2.0, 3-4 units 0.2, 5+ units 23.0.

Results (20,000 sims, seed 20261116, margins [0.75, 0.85]; ../V26-scratch/passrule_sim.json sha256 79ddedfc...0825). Builder timing, not judged: load 72.9 at start, state set 95.1 s, Alachua 2.4 s.

State (268 cells), pass rate by true pooled coverage:

| rho | SD | 0.60 | 0.72 | 0.75 | **0.80 (power)** | 0.85 | 0.88 | 0.95 |
|---|---|---|---|---|---|---|---|---|
| 0 | 0.03 | 0.000 | 0.000 | 0.050 | **0.719** | 0.043 | 0.000 | 0.000 |
| 0 | 0.06 | 0.000 | 0.004 | 0.041 | **0.174** | 0.035 | 0.004 | 0.000 |
| 0 | 0.10 | 0.000 | 0.004 | 0.011 | **0.021** | 0.011 | 0.004 | 0.000 |
| 0.3 | 0.03 | 0.000 | 0.002 | 0.082 | **0.686** | 0.078 | 0.001 | 0.000 |
| 0.3 | 0.06 | 0.000 | 0.013 | 0.065 | **0.176** | 0.058 | 0.012 | 0.000 |
| 0.3 | 0.10 | 0.000 | 0.007 | 0.018 | **0.025** | 0.016 | 0.009 | 0.001 |
| 0.5 | 0.03 | 0.000 | 0.006 | 0.109 | **0.676** | 0.114 | 0.005 | 0.000 |
| 0.5 | 0.06 | 0.000 | 0.028 | 0.093 | **0.189** | 0.084 | 0.026 | 0.000 |
| 0.5 | 0.10 | 0.000 | 0.013 | 0.021 | **0.029** | 0.022 | 0.014 | 0.002 |

MC SE is at most 0.0032 (at 0.719). False-pass at 0.72 / 0.88 is at most 0.028 in every row, so at rho 0, 0.3 and 0.5 the margins meet the 10% limit (register_verdict yes in all 9 rows). The margin false-pass at 0.75 / 0.85 reaches 0.114 at rho 0.5 (above the nominal 0.05; printed in the gate diagnosis, as D-4.8 says). Power at 0.80 is 0.72 at SD 0.03 (the drafter's normal check said 0.93: the cell counts add binomial noise) and 0.17-0.19 at SD 0.06. True coverage 0.95 is not reachable with lumpy cells (expected 0.917).

Alachua alone (4 cells): pass rate 0.000 in every row (power 0 at every SD and rho). With 4 cells an origin's coverage is 0, 0.25, 0.5, 0.75 or 1, so the t interval of 6 such values can never lie strictly inside (0.75, 0.85). The local Alachua sealed read cannot pass by construction; only the statewide read (Phase S) can.

Seal note: b2p.calibrate already compares the today-side level with BPS 2015-2025 (keys backtest_first_year 2015, backtest_last_year 2025; backtest.py:107, calibrate.py:118-140). That is a one-window mean, not the origin forecasts, but it has shown 2020-2025 observed means beside model output. Disclosed; the sealed origin forecasts 2020-2025 have never been scored.

Registered values this WP will write (passrule.section, validate refuses any change): form equivalence; origins 2020-2025; level 0.90, t 2.015048; pooled [0.75, 0.85] and skill lower bound > 0 vs 5-year persistence ensemble without NegBin noise; county [0.65, 0.95], P(skill > 0) >= 0.8, own-data weight >= 0.5; PIT seed 20261116 plus 100 verdict seeds, share cut 0.95; false-pass <= 0.10 at 0.72 / 0.88 under rho-hat; rollback_cutoff pin_roll_year (STATUS "V20 WP3b cutoff correction"; D-1.38 note: cutoff = the PIN roll year, ACT_YR_BLT >= t-1); methods_default from b2p.methods; stamp "method variant: not backtested"; for-sale sweep diagnostic only, verdict at the registered point (soft 0.0514, margin 0.1569, assumptions 1.13.1), other points (0.0514, 0), (0.0514, 0.146), (0.25, 0.15).

Stale cite: RUNBOOK-v2 V26 line 607 "rules.py:370" is now rules.py:597-600 (pending-rule refusal).

### FOR THE TEAM LEAD (WP1 part A)
1. Merge order: V20 first (protocol.py, protocol.sha256, fitted nb_k / upb / rho_y). Then V26 WP1 part B: swap the moment k for V20's nb_k, compute rho-hat with its 80% CI from fit years <= 2019, add the rho-hat row to the table, append pass_rule after V20's sections, register, print the sha. Then the STOP.
2. Alachua power is 0 by construction (4 cells). Decide before the STOP: (a) keep the rule; the local read reports "not passed (1 county; gate unreachable)" and the statewide read decides; or (b) no local sealed read; WP2 waits for Phase S. Recommend (b): a read that cannot pass spends the seal and tells nothing.
3. The for-sale points: the lead's list predates margin 0.1569; I made the registered point (0.0514, 0.1569) first and kept the three listed points. Confirm.

WP1 part A BUILT. Registration waits on V20.

## WP1 part B BUILT: pass_rule registered (lead "V20 MERGED", main 76d96a70 merged as ce28cea0)

- rho-hat = 0.024: V20 fitted rho_y pooled (b2p.fit_inputs.rho_y; session-V20.md WP3, line 375), lag-1 correlation of annual fit-year unit residuals, Alachua, 4 years. It is a proxy for D-4.8's coverage-residual rho-hat (fit-year coverage residuals need the in-sample predictive per fit year, which no session builds); labelled estimate. 80% CI by Bartlett SE 1/sqrt(4): [-0.617, 0.665].
- Alachua cells use V20's overdispersion r (session-V20.md line 374: 0.0254, 0.712, Poisson, 0.365; size k = 1/r). V20's "NB k" is r in variance m + r m^2 (fit_inputs.nb_dispersion), so passrule_sim.size_from_r converts it. State cells keep the BPS 2015-2019 moment k (V20 fits Alachua only).
- Rerun: 20,000 sims, seed 20261116, rho {0, 0.024, 0.3, 0.5, 0.665}; ../V26-scratch/passrule_sim2.json sha256 599e5a49...f253b. Builder timing, not judged: load 52.7, 75.7 s.

At rho-hat 0.024 (state, 268 cells):

| SD | 0.72 false-pass | 0.75 margin | **0.80 power** | 0.85 margin | 0.88 false-pass |
|---|---|---|---|---|---|
| 0.03 | 0.0004 | 0.055 | **0.716** | 0.047 | 0.0002 |
| 0.06 | 0.0049 | 0.041 | **0.172** | 0.035 | 0.0034 |
| 0.10 | 0.0038 | 0.011 | **0.021** | 0.012 | 0.0040 |

At the CI upper end (rho 0.665): false-pass at 0.72 / 0.88 at most 0.050 (SD 0.06); margin false-pass up to 0.151 (SD 0.03); power 0.657 / 0.210 / 0.043. Alachua (4 cells): 0.000 in every row.

register: yes (false-pass <= 0.10 at 0.72 and 0.88 for every SD at rho-hat, and at the CI upper end).

- `tools/v26_register_pass_rule.py` wrote pass_rule (section plus evidence) into validation/protocol.yaml just before beta_floor (beta_floor stays last for register_e0) and re-registered the sha:
  - old protocol sha ae22ac05257f1dc15b46a31a125ce653fb78629305e91509da4e91b212c790f8
  - **new protocol sha 3d23484e912a75caee1602064b219f01f3a2df8e610253251e4d0b2904c46ea6**
- Tests: engine/tests/test_passrule_register.py (7: insert before beta_floor, refuse twice, refuse failed false-pass, refuse edited file, load refuses an edit, the real file holds the rule, the base copy is the V20 file); test_protocol.py and test_preregistration.py section lists now include pass_rule (updated first, red, then green after registration); test_passrule_sim.py +2 (rho_ci, size_from_r). Targeted: 159 passed (protocol, preregistration, passrule*, fitted, e_prior).
- Effect on others: any fitted file (b2p.fitted) must be written under the new sha; none is committed on main. V21 (unmerged) writes its fitted file after merging main.

### TEAM LEAD STOP (RUNBOOK-v2 V26, after WP1)
Approve or change, before WP2 (the sealed read):
1. Margins pooled [0.75, 0.85], county [0.65, 0.95] (false-pass at 0.72 / 0.88 is at most 0.005 at rho-hat, 0.050 at the CI upper end; power at 0.80 is 0.72 at SD 0.03 and 0.17 at SD 0.06).
2. The new protocol sha 3d23484e...46ea6.
3. Alachua-only read: power 0 by construction (4 cells). Recommend no local sealed read; WP2 waits for the statewide read (Phase S) under this sha. If you want a local read anyway, it reports "not passed (1 county; gate unreachable)".
4. rho-hat proxy (V20 units residuals, 4 years) instead of coverage residuals. Recommend accept, labelled estimate; the CI upper end already passes.
5. For-sale sweep points: registered point (0.0514, 0.1569) first, then (0.0514, 0), (0.0514, 0.146), (0.25, 0.15).

WP1 BUILT. STOP: waiting for the margins and sha approval. WP2 and WP3 not started; no sealed year read.

## STOP answered (lead, 2026-11-16; STATUS "V26 STOP answers")
1. Margins approved as registered: pooled [0.75, 0.85], county [0.65, 0.95]. Plainly: at between-origin SD 0.06 the gate passes a well-calibrated model (true coverage 0.80) only 17% of the time (72% at SD 0.03, 2% at SD 0.10). A fail at SD 0.06 or more says "gate underpowered", not "model failed" (D-4.8 (5)).
2. For-sale point 0.146 (from the flagged 75.2 denominator) replaced by 0.1708 = 11.0 / 64.4 (V11e-fix quoted sensitivity). pass_rule was re-registered once, before any sealed read (79cf59fb): **approved protocol sha 3c2a6fa82ad827e6f63b139a603c06d8ec93c5310743a3b7f1a6c61b313971b4** (was 3d23484e at e7bb9721, never used). Points: (0.0514, 0.1569) registered, (0.0514, 0), (0.0514, 0.1708), (0.25, 0.15).
3. Option (b): no local Alachua sealed read. WP2 (the sealed read) waits for the statewide read in Phase S under the approved sha. The Alachua backtest shows "Baseline: backtest not run yet" (V30 renders backtest.ts states; engine aggregate.py keeps backtest_pass None and pooled_gate_passed False, unchanged).
4. rho-hat proxy accepted, labelled estimate.

## WP2 guards (no sealed read)
- passrule.APPROVED_SHA (the approved sha) and passrule.require_sealed_read(methods_map): refuses an edited protocol, any sha other than APPROVED_SHA, a missing pass_rule, and a methods map that differs from methods_default (A2-M4; fence gate "a planted run with a non-default map is refused by the sealed read"). Tests in test_passrule_register.py: the approved sha is the registered one; planted option_rule mnl@1.0.0 refused; a copy registered under another sha refused. The scoring code of the sealed read (origins, count predictive per draw, persistence members, county shrink, 100-seed share) is NOT built: it needs the 2.x model run per origin (V21, unmerged) and is only used in Phase S. CARRYOVER.

## WP3 part BUILT: analysis registry and Sobol estimators (A2-M11, D-1.25)
- engine/b2p/analyses.py (new): REGISTRY of three entries, each id, version 1.0.0, citation rows, input contract:
  - tornado_oat: label "design choice, no published source" (no A1-5a row); contract b2p.aggregate.tornado.
  - sobol_saltelli_jansen: A1-5a-8b (Puy, Lo Piano, Saltelli and Levin 2022, JSS 102(5), Tables 1-2; VERIFIED in AMENDMENT-A1, not reopened here).
  - mase_vs_naive: A1-5a-10 (Hyndman and Koehler 2006, IJF 22(4):679-688, section 3; VERIFIED in AMENDMENT-A1, not reopened here). Diagnostic only, never the gate.
  - binomial_coverage and PIT are not registered (Kupiec 1995, Christoffersen 1998, Czado 2009 not opened).
- check(): refuses an entry without citation rows that exist (gate "an analysis entry without a citation row fails CI"), without a semver, or without a contract.
- saltelli_design (A, B, AB_g per group, R RQMC replicates of scrambled Sobol points via b2p.draws.sobol_uniforms, SeedSequence([seed, j])); sobol_saltelli_jansen (Saltelli first-order, Jansen total-order, group indices, replicate SE = SD / sqrt(R), D-4.7); mase; cache_key (run_hash, id@version), cached, store (workspace/analyses/<run_hash>/<id@version>.json).
- b2p.methods.CITATIONS gains rows A1-5a-8b and A1-5a-10 (same text as AMENDMENT-A1 section A1-5a).
- engine/tests/test_analyses.py (9 tests, red first): Ishigami (a 7, b 0.1) indices recovered within 0.03 at n 1,024 x R 16; group indices (closed first-order of {1, 3} = 1 - T_2); deterministic design and run count n R (2 + G); zero-variance refusal; MASE by hand; cache round trip and refusals.
- Not built (needs V21, unmerged): the `b2p sensitivity` job on the 2.x model through the ARCH-16 supervisor, its input groups (5-6-unit alpha, beta source, fee sign, hard-cost scale, L = 2, 3, utility, flip_input bisection, the for-sale points) and their registration in protocol.yaml (D-1.25: N and groups registered there, which changes the approved sha, so it needs a new approval). Bench "job wall" waits with it. CARRYOVER.
- protocol.yaml does not list the analyses (the approved sha stays), so the app feature flag repro_analyses (features.ts:32, checks protocol.yaml for "sobol_saltelli_jansen") stays off.

## WP1 close: one rolled-back dor_uc rule (lead routing note, before any sealed read)
- Found: fit years (b2p.fit_year) gave a rolled-back parcel the vacant code of its DOR group; origins (b2p.vintage_build.build_origin) gave null, so a parcel built in t-1 or later was never eligible at origin t but was a vacant lot in the fit year.
- Decided (lead recommendation): the vacant group code in both paths, labelled estimate (VACANT_NOTE: 000, 010, 040, 070, 080; agricultural and miscellaneous groups null and counted). dor_uc_current keeps the current code.
- Code: VACANT_NOTE, _VACANT and vacant_code moved to b2p.vintage_build; _VACANT_SQL is the same rule in DuckDB SQL inside the origins' parcel query; b2p.fit_year now reuses vb.vacant_code and vb.VACANT_NOTE (one definition).
- Tests (red first): test_vintage_build.py test_origin_2021_parcel_set_match_rollback_and_teardowns now expects "000" for the rolled-back "001" parcel; test_the_vacant_code_sql_matches_the_python_rule (13 codes incl. agricultural 055, misc 095, "1", "abc", null); test_fit_years_and_origins_use_one_rolled_back_dor_uc_rule (same function object and note).

## DONE
- WP1: D-4.8 pass rule (equivalence form, TL1) built and registered in validation/protocol.yaml before any sealed read; simulation evidence (false-pass at 0.72 / 0.88 under rho-hat); rollback cutoff pin_roll_year with the D-1.38 note; one rolled-back dor_uc rule. Approved sha 3c2a6fa8...71b4.
- WP2 (part): sealed-read guards (APPROVED_SHA, require_sealed_read refuses another sha or a non-default methods map).
- WP3 (part): analysis registry (A2-M11) with Saltelli/Jansen Sobol, replicate SEs, MASE, cache.
- Files: engine/b2p/passrule.py, passrule_sim.py, analyses.py (new); engine/b2p/methods.py, vintage_build.py, fit_year.py; validation/protocol.yaml, protocol.sha256; tools/v26_passrule_sim.py, tools/v26_register_pass_rule.py; engine/tests/test_passrule.py, test_passrule_sim.py, test_passrule_register.py, test_analyses.py (new); test_protocol.py, test_preregistration.py, test_vintage_build.py; docs/reports/v2/STATUS.md; this report.

## NOT DONE
- WP2 scoring of the sealed read (origins 2020-2025, count predictive per draw, persistence members, county shrink, 100-seed share): lead STOP answer (3), no local Alachua read; it runs in Phase S under the approved sha and needs V21's 2.x model path. CARRYOVER: WP2 -> Phase S statewide read (lead names the session).
- WP3 `b2p sensitivity` job on the 2.x model through the ARCH-16 supervisor, its input groups and their registration in protocol.yaml (changes the approved sha, needs a new approval); bench "job wall". Needs V21 (unmerged). CARRYOVER: WP3 job -> V26 follow-up after V21 merges.

## BUGS
- Found by the full suite: passrule.load and tools/v26_register_pass_rule.py read protocol.yaml with yaml.safe_load, outside the one guarded loader -> cause: new code missed the V05b rule -> fix: b2p.rules.read_yaml in both -> test: test_yaml_guarded_sites.py::test_no_production_file_loads_yaml_outside_b2p_rules.
- Rolled-back dor_uc differed between fit years and origins -> fix and tests above.

## BENCH
- Shared Mac, builder timings only, not judged. The dor_uc change adds one SQL CASE per rolled-back row in the origins' parcel query. test_vintage_build.py (21 tests, synthetic) 2.98 / 2.47 / 2.68 s wall at load 5.93 (uptime 18:47). No engine hot path changed; no baseline judged.

## NUMBERS
- See WP1 part A/B tables (simulation, synthetic AR(1) draws through the count predictive; rho-hat proxy from V20 units residuals, real Alachua BPS, labelled estimate). Power at true coverage 0.80: 0.716 / 0.172 / 0.021 at SD 0.03 / 0.06 / 0.10; false-pass at 0.72 / 0.88 at most 0.005 at rho-hat, 0.050 at the CI upper end.
- Ishigami check (synthetic): Saltelli/Jansen indices within 0.03 of analytic at n 1,024 x R 16.

## CHECKS
- Full `make test lint` under worktrees/.fulltest.lock, scratch exports, Node v22.22.3, start 18:59 EST at load 83.44 (shared Mac). Tail (step1.log):
  - pytest: 6777 passed, 18 skipped, 2 warnings in 764.17s
  - vitest: Test Files 68 passed (68); Tests 990 passed | 20 skipped (1010)
  - playwright e2e: 161 passed, 47 skipped (56.1s)
  - ruff: All checks passed!; tsc --noEmit ok; lint-hex: ok; EXIT 0
- First run (step0.log, 18:32 EST) had 1 failure, test_yaml_guarded_sites (BUGS above), fixed before this run.
- Gate items: pass rule registered before any sealed read (sha chain test); false-pass at 0.72 / 0.88 at most 0.10 (evidence in protocol.yaml); planted non-default methods map refused; analysis entry without a citation row refused; one rolled-back dor_uc rule. Sealed years not read.

## FOR THE TEAM LEAD
- Approved protocol sha 3c2a6fa82ad827e6f63b139a603c06d8ec93c5310743a3b7f1a6c61b313971b4 is unchanged by this close (the dor_uc fix is code, not protocol.yaml).
- Decided per the lead's routing note: rolled-back parcels take the vacant group code in fit years and origins (estimate). Origins built before this change gave null; any cached origin artifact must be rebuilt (its run hash changes with the code).
- Alachua backtest stays "Baseline: backtest not run yet" (V30 renders backtest.ts states). Low power at SD 0.06 (0.17) stated in STOP answered.
- TEAM NOTE: the WP3 sensitivity job registration will change the approved sha; it needs a new approval before Phase S.

## NEXT
- V30: backtest.ts states (passed / not passed / not run); Alachua is "not run".
- After V21 merges: WP3 `b2p sensitivity` job, groups registered in protocol.yaml (new sha approval).
- Phase S: WP2 sealed-read scoring under the approved sha, statewide.

READY: unblocks V30
