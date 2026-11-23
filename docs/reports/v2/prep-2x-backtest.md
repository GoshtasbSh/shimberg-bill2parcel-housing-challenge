# PREP: a 2.x backtest for Alachua (lead request 2026-11-22, no code)

This note answers the lead's question: what would a 2.x backtest on the 1.x comparison window (2015-2020) need? It covers why `b2p calibrate` refuses a 2.x run, which inputs and code exist, what is missing, the cost, and the design references. Session V20-numbers2 wrote it. Nothing here was run except the reads named.

## 1. Why `b2p calibrate` refuses 2.x

- `b2p calibrate --run <2.x run 5ee27c64>` stops with "cannot read the evidence library: assumption set fl-2026q3 2.0.0 lacks take_up_rate_adu".
- calibrate.py builds calibration.json around the 1.x evidence library (b2p.evidence.load_evidence). That library reads the take-up priors (`take_up_rate_*`), which the 2.x set retires (D-4.10: the fitted hazard replaces take-up rates).
- Its backtest (backtest.py, Session 06) is also a 1.x object. It compares one window mean of the today level against the mean BPS of the window. That is inventory item 1.8-1.10 M that V26 was set to replace.

## 2. The 2015-2020 window is in-sample for 2.x

- The 2.x fitted file f3349e13 fits alpha on BPS fit years 2016-2019 (label "real Alachua fit, fit years 2016-2019"). The alphas are solved so that the mean over shocks of the sum of P x units equals the fit-year BPS units (D-1.3).
- So a 2.x number on 2015-2020 would mostly check that the fit reproduces its own targets. Near-zero error there is true by construction and is not a backtest. Only 2020 is outside the fit years.
- A like-for-like answer to "1.8 a year against 1,672.2" therefore does not exist for 2.x. The design's test is the rolling-origin backtest below.

## 3. What the design asks for (06-DESIGN)

- D-1.8: rolling origins 2020-2025 (6 origins). Origin t fits on years <= t-1, with inputs as they stood before t and the rules in force in year t. Report per origin and per block {2020-21, 2022-25}.
  - Metrics: 80% coverage, CRPS and randomized PIT on the count predictive.
  - The model must beat 5-year persistence scored as an ensemble.
- D-4.8 (0): the count predictive. Buildings ~ NegBin(mean = sum of P x units / upb, dispersion per class from years <= t-1), units = buildings x upb.
  - The pass rule is an equivalence test, pre-registered in validation/protocol.yaml. The margins are approved: pooled [0.75, 0.85], county [0.65, 0.95]; protocol sha 3c2a6fa8 (STATUS "V26 STOP answers").
- D-1.38: the vintage of every input.
  - Parcels: Map Data {t-1}F PIN set, with attributes rolled back by ACT_YR_BLT and rescaled to the Data Book level of t-1.
  - Rent: ACS ending t-2. Hard cost: BPS t-1. Rate: H.15 at t-1. Insurance: NFIP in force at t-1.
  - Fees in force at t. Ceiling: BEBR before t, plus the floor from years <= t-1.
  - Count-noise parameters from years <= t-1.
  - Any later input labels that origin "pseudo-out-of-sample".
- D-3.17: level Figures carry "Baseline: backtest passed / not passed (6 origins)". D-1.10: no headline and no outcome colour while the backtest fails.
- RUNBOOK-v2 V26 (B15) built and registered the pass rule. Its WP2 (the sealed read and scoring) was carried to Phase S, statewide (STATUS V26 row). Alachua shows "Baseline: backtest not run yet".

## 4. What exists on main

- Origin input sets: b2p.vintage_build (V15) builds all six origins 2020-2025 for Alachua in about 1.6 s (V15 report).
  - Attributes: prior-year NAL is NOT FOUND except NAL 2023F, so origins other than 2024 roll back the current NAL (estimate). By D-1.38 they are pseudo-out-of-sample.
- Origin ceilings: runs.origin_ceiling_bases (V20-backtest) gives 2020-2025 as 1,653.2 to 2,015.8 a year, floor alone. The BEBR bulletin and the ACS cells are dated 2026, after every origin, so they are NOT FOUND.
- Fit-year stores and the fit: b2p.fit_year and b2p.fit (V20). The stores for 2016-2019 exist in the scratch store (worktrees/V20-scratch/fit-new, 291 MB). nb_k, rho_y and upb are in the fitted file.
- Dated rule files for 2020-2025 (V16 per the RUNBOOK): pre-Live-Local for 2020-2022, then SB 102 (2023), SB 328 (2024) and SB 1730 (2025).
- The 2.x hazard run, the sweep, the Sobol job (V26-sobol) and the registered pass rule (protocol sha 3c2a6fa8).

## 5. What is missing

1. A refit per origin on years <= t-1.
   - Origin 2020 can use the current 2016-2019 fit.
   - Origins 2021-2025 need fit years 2020-2024, so 5 new fit-year stores (Map Data 2019F-2023F PIN sets, already used by the origin builder) and 5 refits.
2. An origin runner: for each origin, the 2.x simulate on the origin store with that year's rule file, the origin-dated ceiling and the origin's fitted file.
3. The scoring (V26 WP2):
   - the NB count predictive per draw;
   - randomized PIT with the registered seed;
   - CRPS against the 5-year persistence ensemble;
   - coverage per origin and per block;
   - the sealed-read guard (approved sha, methods_default).
4. The Figure stamp wiring from a scored result. V30 already renders the passed / not passed / not run states.

## 6. Cost (estimates, builder machine, not judged)

- Fit-year stores: about 1 to 3 min each (PIN roll and store build), so about 15 min for five.
- Refits: the V20 fit took about 0.5 h for four fit years after its speed-ups (V20 report, estimate). Six origins with 4 to 8 fit years each come to about 3 to 5 h of CPU.
- Origin runs: about 1.5 to 2 min each for 1,024 draws (the forward run is 93 s), so about 15 min for six. Add the sweep if it is reported per origin.
- New code: one session, about 1 window. That covers the scoring, the origin runner and its tests, with a statistician check, as V26 WP2 planned.
- Downloads: none new for Alachua; every PIN set needed is already in the store.

## 7. Decisions for the team lead before any run

- The sealed read happens once ("no re-read after a change", V26). Scoring Alachua now uses the seal on one county, whose county-level power is low (D-4.8: SE about 0.16 per cell). The registered plan reads it statewide in Phase S. So an Alachua-only scored read needs the team lead's word that it counts as the sealed read, or a labelled "diagnostic, not the sealed read" run that never sets a stamp.
- Pseudo-out-of-sample: origins other than 2024 lack prior-year NAL attributes, so their stamps say "pseudo-out-of-sample (later inputs: NAL)".
- In-sample overlap: if the 2015-2020 comparison is still wanted next to the 1.x line, it can only be labelled "fit-year check, in-sample", never a backtest.

## Estimate

- A diagnostic Alachua 2.x rolling-origin backtest (origins 2020-2025, not sealed, no stamp) is about one session of code plus about 4 to 6 h of machine time in a quiet window.
- The sealed, stamped read stays as registered: Phase S, statewide.

graphify: 1 query (six-origin backtest, vintage atoms, calibrate evidence library). It returned AssumptionSet, EvidenceLibrary and load_evidence, which led to the take-up refusal. The module headers, the V15, V20 and V26 reports, 06-DESIGN D-1.3, D-1.8, D-1.10, D-1.38, D-3.17 and D-4.8, and RUNBOOK-v2 V26 were read by line range.
