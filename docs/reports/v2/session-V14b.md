# Session V14b report: financing carry, loan cap, insurance as operating cost

This report covers session V14b (RUNBOOK-v2 B5 + B6, Lane E, critical path V12 -> V13 -> V14a -> V14b -> V17). It finishes the pro forma: construction carry with a per-class loan cap, loan closing taxes, the drawn interest rate consumed, the margin on the whole total, and insurance as an annual operating cost.

Start: 2026-11-09 09:15 EST. Branch v3/V14b, merged local main 539c0de (fast-forward from 0100dc7). STEP 0: V14a MERGED (30d0319) in "## Sessions"; no TEAM LEAD before-start items.

## BENCH BUDGET (declared before any change)

Baseline: bench/baseline.json on main (session V22 file, parent 4d131bb; main head 539c0de). Paired A/B against main at load <= 4.0; above that "not judged".

| case / stage | baseline median | budget |
|---|---|---|
| alachua_simulate_1024 deterministic and histograms | 1.532 s | <= 1.69 s (+10 %) |
| alachua_simulate_1024 draws and simulation | 0.007 s | <= 0.012 s (+5 ms abs) |
| alachua_simulate_1024 total | 1.598 s | <= 1.76 s (+10 %) |
| alachua_simulate_1024 process wall | 2.504 s | <= 2.63 s (+5 %) |
| alachua_reproduce process wall | 2.534 s | <= 2.66 s (+5 %) |
| sample_simulate total | 0.196 s | <= 0.216 s (+10 %) |
| atoms per county (histogram atoms) | main value | <= +10 % |
| peak RSS (det + hist) | main value | <= +5 % |
| every stage V14b does not touch (walknet, store, arch_*) | baseline | per-stage gate (TL2), no regression |

Why +10 % on det + hist: carry, loan cap and loan taxes add about six vector ops per option and side; insurance adds one NOI term. No new pass over parcels.

## DONE

WP1 B5 (7b7ecb1), builder Financial Analyst, checker Model QA Specialist PASS:
- Loan = min(loan_to_cost x cost_total, cap x value). cost_total = hard (with soft) + fees + parking + review, so no margin, carry or loan taxes inside (no circularity).
- Cap per class from registry bps_class: 0.85 for 1-4 unit options (adu, townhouse, duplex, triplex_fourplex), 0.80 for 5+. PROXY, 12 CFR 365 App. A supervisory LTV table (eCFR, opened 2026-11-09).
- Carry = 0.5 x rate x loan x (months + 2) / 12 (A1-5a row 11, HUD MAP Guide 4430.G s.7.13.8 p.7-46; 12 CFR 1026 App. D Part I para A.1).
- Loan closing taxes = loan x (0.0035 + 0.002): s.201.08(1)(b) and s.199.133(1) F.S. 2026, in states/fl.yaml loan_taxes (state pack, no hardcoded FL).
- Residual = value - (1 + margin) x cost_total - carry - loan taxes (D-1.19 margin on whole total; carry and taxes after k; matches oracle/model.py).
- Exact piecewise break-even cost and rent multipliers (LTC line and cap line).
- Draws: cost_mult = hard x (1 + soft) only. Margin k, interest_rate and new loan_to_cost each a drawn axis, consumed per draw. D-1.2 settle box extended (8 fixed-sign products), brute-force test green.
- interest_rate = H.15 prime 0.07 (RIFSPBLP_N.M, 2026-10) + spread 0.01 (`estimate`) = 0.08. Independent draw until V21 (copula rho).
- soft_cost_share note: "excluding all financing (D-1.17, G92)".
- V14a follow-up 4: new golden fixture golden-sample-v14b covers the sales view (for-sale townhouse) and benchmark 4 (parking-benchmark).
- Files: engine/b2p/{proforma,draws,histograms,simulate,rdev,pipeline,aggregate,runs,scenario,states,public}.py, api/b2p_api/parcels.py, assumptions/fl-2026q3.yaml (1.10.0), states/fl.yaml, engine/tests/test_financing.py (new, 21 tests) + edited tests, goldens.

WP2 B6 (f20f11c), builder Financial Analyst, checker Reality Checker PASS:
- Insurance is an annual operating cost: out of other and cost_total; rent_cap value = (NOI - units x (flood + w x wind)) / (cap + millage / 1000 x just / market). for_sale value not reduced (owner pays), insurance still reported.
- Rent break-even m* = (v* + cut) / (value + cut): insurance does not scale with the rent multiplier. Exact in both loan regimes.
- Flood: new layer nfip-policies (OpenFEMA NFIP Redacted Policies v3), per county and occupancy group sum(policyCost) / sum(policyCount), policies effective in (as_of - 365 d, as_of] and in force at as_of (as_of 2026-09-01). Single-family codes 1, 11 for adu and townhouse; multi-unit codes 15, 16 (round 1; was 2, 3, 12, 13, 15, 16) for duplex, triplex_fourplex, small_apartments, transit_multifamily (PROXY).
- Wind: new fetch-only layer oir-premiums (OIR Property Insurance Stability Report, July 1 2026, table "Average Premiums Charged for Homeowners and Condominium Unit Owners", printed pp.19-21; Alachua row p.19). PDF deleted after parsing; table in data dir only; no OIR number in any tracked file (checker intersected all 225 values: 0 hits). PROXY on every option.
- New drawn key wind_insurance_multiplier 1.0, uniform 0.5-1.5, `estimate` (D-1.18 sweep); settle-box axis.
- Texts: "insurance: not modeled" (no layer), "wind insurance: NOT FOUND", "flood insurance: NOT FOUND". PROXY flag: ProForma.insurance_proxy, run.json insurance.proxy per option, API ParcelResult.insurance_proxy + insurance_annual_usd.
- TL9: operating_expense_share labelled "excluding insurance" (yaml unit and note, run.json, docs/method.md, docs/defaults-review.md); "whether Terner's 0.30 includes insurance is NOT FOUND (N7)".
- V14a follow-up 2: sales report price_basis "nominal USD, not deflated".
- WP1 LOW 3 fixed: run.json financing.loan_tax_rate null + loan_tax_status NOT FOUND (no NaN in JSON).
- Files: engine/b2p/insurance.py (new), layers/nfip-policies/, layers/oir-premiums/ (new), engine/tests/test_insurance.py (new, 36 tests), engine/b2p/{proforma,histograms,simulate,rdev,draws,aggregate,pipeline,sales,scenario,store,manifests}.py, api/b2p_api/parcels.py, assumptions/fl-2026q3.yaml (1.11.0), layers/index.yaml, docs/{data,method,defaults-review}.md, app/src/api/{openapi.json,types.ts} (make types, additions only), goldens.

V14a follow-ups (lead note):
1. tau-squared prior vs fitted spread: not checkable on this Mac. Alachua alone gives fewer than two cells per level, so tau^2 is NaN (not estimable) and the prior weight is 0 (V14a NUMBERS: "prior weight 0"). CARRYOVER -> Phase S (statewide on the team lead's server): fit tau^2 across counties and compare.
2. Nominal basis: labelled (above). No deflator applied.
3. r_dev in Sobol: one joint factor (one comonotone u for every class). Report it as one factor "r_dev (all classes, one u)". Tornado has no r_dev bar yet (r_dev is a scenario input, not a YAML stochastic key): V17 adds it as one bar.
4. Golden: done (golden-sample-v14b).

## NOT DONE

- Wind and flood are not on any app screen (no screen shows opex or insurance today), so no on-screen PROXY badge was wired. Any later screen that shows value or feasibility must carry insurance_proxy. CARRYOVER -> V17 (parcel page / inspector).
- validation/protocol.yaml (FI-3 drawn-input registry) does not exist; new axes (margin k, interest_rate, loan_to_cost, wind multiplier) are box axes in code. CARRYOVER -> V34 / whoever creates protocol.yaml.
- docs/method/citations.yaml does not exist; A1-5 rows listed under NEXT. CARRYOVER -> V34.
- tau^2 check: CARRYOVER -> Phase S.
- Real Alachua outputs do not move: every option is missing_inputs on main and here (zoning fields NOT FOUND until V11c, V12 decision). Financing and insurance are exercised by synthetic tests and goldens only. Real numbers "pending V11c".
- OIR reuse terms request: text under FOR THE TEAM LEAD, not sent.

## BUGS

- WP1: builder mypy error (financed_g return type) -> fixed before commit -> make lint green.
- WP1 checker LOW 3: missing loan_taxes wrote NaN into run.json (invalid JSON) -> fixed in WP2 (null + loan_tax_status) -> test in test_insurance.py / test_financing.py.
- No confirmed bug from either checker. No review round used (4 of 8 agent runs).

## BENCH

- Judged bench not run here: lead rule (bench lock and judged bench belong to the project lead at the merge gate). Load at gate 7.33 (> 4.0): "not judged, load 7.33".
- Budget declared above before any change. Builder unpaired and paired A/B on the scratch clone (simulate --counties 11 --draws 1024, median of 3, load 3.3-7.8, not judged): det+hist main/WP1 2.414 s -> WP1 2.349 s; WP1 2.536 s -> WP2 2.395 s; draws+sim 11 -> 9-11 ms; process wall 3.55 -> 3.30 s. Within budget (det+hist +10 %, draws+sim +5 ms, wall +5 %) where measurable; no regression seen.
- Real Alachua computes 0 atoms (zoning NOT FOUND), so the financed kernel is not exercised by alachua_simulate_1024. Synthetic microbench: financed_g 4096 x 64 draws 1.50 ms (4 cols) -> 2.18 ms (6 cols, insured); 100k atoms x 1024 draws old line rule 0.241 s vs financed 0.319 s (about 1.3x), open atoms only.
- Round 3 (2026-11-11, load 10 to 25): CPU profile main c14f47f vs V14b; extra time is the 7 new written columns (+46 ms per table, inherent), financed (+0.15 s CPU) and insurance.per_parcel (serial, fixed 0.104 -> 0.021 s). BENCH WAITING: judged A/B pending, see ROUND 3.
- Baseline parent: bench/baseline.json on main (V22, parent 4d131bb). New baseline.json: lead measures at the merge gate (judged bench). Verdict: kept (no confirmed regression); judged A/B pending at merge.

## NUMBERS

All real numbers are Alachua, scratch clone, real sample. Fixtures synthetic.
- Values used: prime 0.07 (H.15 2026-10); spread 0.01 estimate; interest_rate 0.08; loan_to_cost 0.70 (0.60-0.80) estimate; LTV cap 0.85 / 0.80 PROXY; construction months 6.6 (1 unit), 7.8 (2-4 units), 14.7 (5+, "2 units or more, Total"; 5-9 13.2, 10-19 15.3, 20+ 18.4) Census SOC South 2025; loan taxes 0.0055.
- NFIP real sample: 2,358 policies effective 2025-09-02 to 2026-09-01, all in force 2026-09-01. Single-family 1,825 rows, $1,496,211 / 1,825 = $819.84 per unit per year. Multi-unit 271 rows, $488,345 / 786 = $621.30 per unit (checker recomputed both in DuckDB). Round 1: codes 15 and 16 only, 129 rows, $193,197 / 644 = $300.00 per unit.
- OIR Alachua homeowners incl. wind: in data dir only (fetch-only, not written here).
- Checker hand cases (WP1, synthetic duplex): LTC-binding loan 535,627.40, carry 17,497.16, taxes 2,945.95, residual -211,030.68 (oracle equal); rel diff <= 1e-9 everywhere; WP2 math worst rel error 7.5e-16.
- Design fixture ADU (Gainesville, Session 04): carry + taxes about $3,686 exceed its $1,998 surplus, so it flips to not feasible under the bill (synthetic fixture).
- Builder timing (not judged, load > 4): det+hist WP1 HEAD 2.414 / 2.349 s vs WP2 2.536 / 2.395 s; draws+sim 11 / 9 ms. Microbench financed_g 4096 atoms x 64 draws: 1.50 ms (4 columns) -> 2.18 ms (6 columns), open atoms only.

## CHECKS

- STEP 0: V14a MERGED (30d0319) in "## Sessions"; merged local main 539c0de (fast-forward).
- WP1 gate (Model QA Specialist): PASS, 0 bugs, 5 LOW. Carry test (zero rate -> zero carry) pass; loan-cap-per-class test (0.85 1-4 units, 0.80 5+) pass; settle extension test (D-1.2) pass; oracle agreement pass; hand checks 8 cases rel diff <= 1e-9; own brute force 1,500 atoms x 3 seeds x 9 draw modes exact.
- WP2 gate (Reality Checker): PASS, 0 bugs, 5 LOW. PROXY badge test pass (planted with and without layers); sources opened by checker (OpenFEMA v3 dictionary, API page, terms, OIR July 2026 pp.19-21); OIR not shipped (225 values, 0 hits); NFIP averages recomputed in DuckDB equal; hostile fetch inputs refused with 0 lock rows; run id changes with new key and layer rows.
- Final gate (session lead, f20f11c + report): `make test lint` exit 0. Tails: pytest `4732 passed, 3 skipped, 2 warnings in 501.61s`; vitest `Test Files 51 passed (51)`, `Tests 676 passed | 25 skipped (701)`; e2e `101 passed (41.3s)`; `All checks passed!`; `lint-hex: ok`.
- make bench: not judged (load 7.33); lead runs judged bench at merge.
- graphify update . run (CLI, AST only).
- Agent runs: 4 of 8 (no review round).
- Skills: caveman, find-skills (not run: skill list known from prompt), python-testing-patterns, citation-management, statsmodels (not needed), python-patterns, superpowers:test-driven-development, superpowers:systematic-debugging, superpowers:verification-before-completion, graphify CLI.

## FOR THE TEAM LEAD

1. Merge steps on main (Alachua only, after merge):
   - `b2p data fetch nfip-policies --counties 11` (about 430 KB)
   - `b2p data fetch oir-premiums --counties 11` (1.4 MB PDF, deleted after parsing)
   - `b2p data verify`
   - `b2p data build-store`
   - `b2p data notice` then `b2p data notice --check`
   - Fetch fresh on main: the scratch lock rows carry an older licence text wording.
   - Delete scratch clone <ROOT>/worktrees/V14b-scratch after.
2. Decision: confirm licence classes nfip-policies = permissive (OpenFEMA terms + US Government Work, 17 USC 105) and oir-premiums = fetch-only.
3. Decision: OpenFEMA second notice sentence holds the word "derived" (restriction rule), so NOTICE carries only "not endorsed by FEMA"; the full text sits in known_limits and run.json insurance.flood_notice. Reviewed exception, or keep?
4. RESOLVED in round 1 (team lead 2026-11-09): multi-unit rate from codes 15 and 16 only, $300.00 per unit.
5. TEAM NOTE: OIR table row for Alachua is printed p.19 (design cites p.20). Table spans pp.19-21.
6. TEAM NOTE: 5+ construction months 14.7 is the "2 units or more" total (no 5+ total published since 1999); alternatives 13.2-18.4 by building size.
7. TEAM NOTE: states/fl.yaml is not in the run identity (tree hash covers engine/b2p only). A loan-tax or deed-stamp edit keeps the run id. Pre-existing. Fix: hash the active state pack into inputs.
8. TEAM NOTE: wind PROXY applied to 1-unit options too (adu, townhouse) and ADU pays a full homeowners premium plus single-family flood: conservative, flagged.
9. OIR reuse terms request (FINAL-REPORT §6 item 16), text only, not sent:
   > To: Florida Office of Insurance Regulation, Property and Casualty Product Review / Public Records. Subject: Reuse terms for the Property Insurance Stability Report tables. We are a University of Florida Shimberg Center team building Bill2Parcel, an open-source, non-commercial tool for the 2026 housing policy challenge that estimates how proposed Florida housing bills change what can be built parcel by parcel. We would like to use the county average homeowners premium (including wind) from the table "Average Premiums Charged for Homeowners and Condominium Unit Owners" in the July 1, 2026 Property Insurance Stability Report (printed pp.19-21) as an input. Today our tool only downloads the public PDF on the user's own machine and never redistributes it. We ask: (1) may we redistribute the county table, or values derived from it, inside an open-source repository and in published model outputs, with attribution to OIR; (2) what attribution or disclaimer text do you require; (3) is there a machine-readable version of this table. Thank you.
10. LOW list (no round): WP1 _agree_fin floor-0 one-ulp edge (not reproduced); atoms keyed by four USD values (fewer merges, untested on real atoms); missing per-county insurance becomes 0 without per-parcel label; NFIP pager stops at first short page with no count check; app does not read insurance_proxy yet.

## NEXT

- V17: unblocked. Tornado gains loan_to_cost and wind bars; add r_dev as one bar (one u); parcel page shows insurance and the PROXY badge.
- V34 citation rows (A1-5), one per equation added:
  - loan = min(LTC x cost_total, cap x value): LTC 06-DESIGN D-1.17 estimate; cap 12 CFR 365 App. A (PROXY).
  - cap per class 0.85 (1-4 units) / 0.80 (5+): 12 CFR 365 App. A table.
  - carry = 0.5 x rate x loan x (months + 2) / 12: HUD MAP Guide 4430.G s.7.13.8 p.7-46; 12 CFR 1026 App. D Part I para A.1; months Census SOC South 2025.
  - loan taxes = loan x (0.0035 + 0.002): s.201.08(1)(b), s.199.133(1) F.S.
  - residual = V - (1 + margin) x cost_total - carry - taxes: D-1.19 + A1-5a row 11.
  - rate = H.15 prime + spread (estimate).

WP2 builder notes for V34 (A1-5 citation rows, one per equation V14b WP2 added):
- NOI with insurance: rent_cap value = (NOI - units x (flood + w x wind)) / (cap + millage / 1000 x just / market); for_sale value not reduced. Source 06-DESIGN D-1.18; code b2p.insurance.NOI_FORMULA, run.json insurance.noi_formula.
- Flood per unit: sum(policyCost) / sum(policyCount) per county and occupancy group, policies effective in (as_of - 365 d, as_of] and terminating after as_of. Source OpenFEMA NFIP Redacted Policies v3 data dictionary (https://www.fema.gov/openfema-data-page/nfip-redacted-policies-v3, read 2026-11-09); code b2p.insurance.FLOOD_FORMULA.
- Wind proxy: OIR homeowners average premium including wind per county x wind_insurance_multiplier (estimate, uniform 0.5-1.5). Source OIR Property Insurance Stability Report July 1, 2026, printed pages 19 to 21; code b2p.insurance.WIND_FORMULA.
- Rent break-even with insurance: m* = (break-even value + deduction) / (value + deduction) (the rent multiplier scales gross rent, insurance fixed). Code b2p.proforma.

## ROUND 1 (gate round 1, lead message 2026-11-09)
Main 4ba306d merged in first (clean). Tests written first for all three items (red, then green). Code commit f4c03d8.
1. BUG fixed: NFIP multi-unit per unit. `MULTI_UNIT_CODES` is now (15, 16): 15 RCBAP (policyCount = insured units), 16 one unit in a multi-unit building. Whole-building codes 2, 3, 12, 13 (policyCount 1 per building) are no longer used. Source: OpenFEMA data dictionary, dataset NfipPolicies v3, fields occupancyType and policyCount, https://www.fema.gov/api/open/v1/OpenFemaDataSetFields (and https://www.fema.gov/openfema-data-page/nfip-redacted-policies-v3), read 2026-11-09. Test: planted building-code rows (2, 3, 12, 13 at $50,000 each) leave the multi-unit stat equal to GroupStat(2, 3600, 12) = $300 per unit; only building rows give no multi-unit stat (NOT FOUND, not a guess).
   - Real Alachua (scratch clone, as_of 2026-09-01): multi-unit old $621.30 per unit (271 rows, $488,345 / 786) -> new $300.00 per unit (129 rows, $193,197 / 644). Single-family unchanged $819.84.
   - No golden moved (goldens are synthetic; the full suite passed without a rebuild).
   - Docs: insurance.py comment, layers/nfip-policies/manifest.yaml, docs/data.md, docs/method.md.
2. Run identity fixed: the active state pack is a run input. `b2p.states` reads the pack bytes once and keeps their SHA-256 (`active_sha256()`, `active_path()`, `pack_path()`), so the hash is of the bytes the engine parsed. Simulate runs add an input `role="state_pack"`, key = pack id (new InputRole value; run-manifest schema, openapi.json and types.ts regenerated, additions only); `_current` re-hashes it for reproduce. Deterministic runs add `"state_pack": [id, sha256]` to the identity. Tests: a copy of fl.yaml with the same bytes gives the same run id (reused); mortgage stamp 0.35 -> 0.40 (simulate) or intangible 2.0 -> 2.5 mills (deterministic) gives a new run id. Every run id changes once at merge (new identity key); V04 reuse rules otherwise unchanged.
3. LOW fixed: `histograms.check_cap_phi` refuses cap x phi >= 1 at the highest drawn rate (phi = alpha x rate + tau) with a clear message; called in `simulate._fin_box` and in the r_dev settle box (`rdev.py`). Florida values give cap x phi about 0.05. Cost: one vector max per call.
- OIR email: not sent (team lead).
- Gate (B2P_DATA_DIR = scratch clone): `make test lint` pytest `4737 passed, 2 skipped, 2 warnings in 544.37s`; vitest `Tests 676 passed | 25 skipped (701)`; e2e `101 passed (40.5s)`; `All checks passed!`. That lint stopped only on "types.ts or openapi.json is stale" (regenerated files not yet committed); after commit f4c03d8 `make lint` exit 0, `lint-hex: ok`.
- Bench not judged (load 4.5 to 4.8); judged bench at merge by the project lead.

## ROUND 2 (perf round, lead message 2026-11-09)
Lead A/B before this round: det+hist main 2.181/2.259/2.189 s vs V14b 208e7b7 2.520/2.459/2.534 s (median +15.1%, budget +10%). Every change below keeps the run outputs byte-identical: on the scratch clone every parquet and json of a 1,024-draw Alachua run equals the 208e7b7 run's bytes; run.json and manifest.json differ only in run_hash, run_id, tree_hash, git_commit and times. Commits bf11827 and 88a497f.
1. `proforma.financed`: scalar loan terms (the pro forma case) take `_financed_scalar`, the same IEEE operations in the same order written into reused buffers (fewer n-sized temporaries; the cap <= 0 rent line is skipped when 1 - phi cap <= 0, as np.where did); the pro forma passes its cost_total so the sum is not done twice. b2p.rdev's per-option array path is unchanged. Test: scalar path equals the general path bit for bit in the LTC, cap and 1 - phi cap <= 0 regimes.
2. `proforma._column`: each parcels column is cast once per parcels table (held by weak reference, read-only copy, swapped atomically per table) instead of once per option and side (208 casts per run before). Test: per table, never another table's values, not writable.
3. Insurance: `InsuranceTerms.finite()` gives flood and wind with NaN as 0, made once per option in `per_parcel` (was twice per option per side); the capitalised cut is computed once (it was computed twice).
4. Critical path (the fee-basis chain: today, then the scenario's own today, then its options table): the scenario's own today.parquet is written in a writer thread beside the options table (only the hashes wait for it), and the fee-basis today prices from today's side as soon as it exists (today's columns join at the end).
- Single-thread pro forma, one side, 9 options, real Alachua inputs: main 36.8 ms, 208e7b7 48.1 ms, now 42.0 ms. What is left of the gap is the feature itself: 6 more output columns per table (parquet write +18 ms per table, 8 tables), the financed and insurance atom keys in the histogram sort (+30 ms), and the financed and insurance terms in each pro forma.
- Paired A/B, lead method (`python -m bench run --cases alachua_simulate_1024 --warm 3 --max-load 99`, scratch env, worktrees/bench-main c14f47f and V14b alternated 3x), det+hist medians: after bf11827 main 3.700/2.020/2.155 vs V14b 2.376/2.549/2.416; after 88a497f main 2.591/2.647/3.765 vs V14b 3.005/3.403/3.588. Load average 7 to 17 throughout (F3-gate tests and four other Python jobs), so main alone swung from 1.96 to 4.39 s: not judged, no conclusion either way. 8 more interleaved rounds (in-process runner) gave det+hist minimum main 2.573, 208e7b7 2.683, now 3.045 s at the same load, equally unusable.
- Gate after bf11827 (scratch env): pytest `4817 passed, 2 skipped` (the 2 new tests were written after collection; alone `2 passed`); vitest `676 passed | 25 skipped`; e2e `101 passed`; `All checks passed!`; `lint-hex: ok`. Gate after 88a497f (scratch env, load 13 to 20): pytest `4819 passed, 2 skipped`; vitest `3 failed | 673 passed | 25 skipped` (review-page and run-pages findBy lookups timing out under load; no app file changed since 208e7b7, where vitest passed 676; the two files alone: `Tests 56 passed (56)`). make stopped at vitest, so e2e and lint did not run after 88a497f; ruff, ruff format and mypy on the changed files pass.
- NOT DONE: a paired A/B on a quiet machine (load below 4). The lead decides.

SKILLS USED: caveman, python-testing-patterns, citation-management, python-patterns, superpowers:test-driven-development, superpowers:systematic-debugging, superpowers:verification-before-completion, graphify (CLI)

## ROUND 3 (perf round 3, lead message 2026-11-10/11)
Load 91 at start, 10 to 25 through the round (`uptime`): no paired A/B (rule: load < 4). Profiling only.
- Profiler hang (lead report, PID 75911 asleep 8h39m): my harness wrapped `threading.Thread.run` with a cProfile per thread. Python 3.12 cProfile takes the one interpreter-wide `sys.monitoring` profiler slot, so `p.enable()` in thread `b2p-open_0` raised `ValueError: Another profiling tool is already active`; the thread died before its job ran and the main thread waited forever on its lock (`sample 75911`: main thread in `_pthread_cond_wait`). Harness bug, not engine. Killed prof.sh 75899, its children and the loop. New harness (scratch only): every ThreadPoolExecutor runs its jobs inline and one main-thread cProfile with `time.thread_time` sees all CPU (load-robust); a second harness records a wall timeline per thread with the real threads.
- Where the extra time goes (inline CPU, 2 runs each, main c14f47f vs V14b 3a9d1ec): `pq.write_table` 3.03/3.07 -> 3.43/3.48 s (9 tables, +46 ms per table: the 6 float columns and loan_cap_binding; bytes fixed by the writer settings, so kept); `proforma._financed_scalar` 0 -> 0.15/0.16 s (54 calls); `insurance.per_parcel` 0 -> 0.10/0.11 s; `_side_columns` per key: the V14b keys add about 0.06 s over 8 sides (the heavy keys reason, status, missing are pre-V14b and already on the fastest encoding: arrow dictionary_encode 36 ms vs a dict encode 63 ms per 648k rows); histograms build 0.52/0.59 -> 0.55/0.57 s.
- Critical path (timeline + run.json timings): every scenario waits about 0.86 s for today (eligibility, pro forma, today columns), and `insurance.per_parcel` ran on the main thread before the pool starts (0.103 to 0.105 s wall at load 15).
- Fix (only change of this round): `insurance.per_parcel` finds the counties with `np.unique` on fixed-width text instead of Python str objects (same str(f) per parcel, same code-point order, same inverse). Serial path 0.103/0.105 s -> 0.019/0.023 s (traces tv1, tv2 vs tv3, tv4, same load band). New test `test_per_parcel_county_lookup_matches_str_keys` (mixed str, int and unknown counties).
- Tried, not kept: SCENARIO_THREADS 4 -> 5 (the 5th scenario waits for today's thread, run_side starts at 2.5 s vs 0.7 to 0.9 s). Three alternating traces each: det 5.28/5.24/9.58 s (4) vs 7.26/9.33/6.30 s (5): no gain visible and one more concurrent scenario risks the RSS budget (+5 %). Not committed; the lead may A/B it on a quiet machine.
- Outputs byte-identical: 1,024-draw Alachua run after the fix vs the 3a9d1ec run, 21 files compared, every parquet and json equal; run.json and manifest.json differ only in run_hash, run_id, tree_hash, timings_s, started_*, duration_s (`same.py`, exit 0).
- Gate (scratch env, load 21): `make test` pytest `1 failed, 4819 passed, 2 skipped`: the failure is `test_treehash.py::test_wheel_tree_hash_equals_source_tree_hash`, `uv build --offline` "hatchling was not found in the cache" (the uv cache lost hatchling; network is off by rule; passed in round 2; not this change). make stopped there, so vitest and e2e did not run (no app or API file changed since round 2). `make lint` exit 0 (`All checks passed!`, `473 files already formatted`, mypy `no issues found in 107 source files`, `NOTICE ok`, `lint-hex: ok`). Targeted: test_insurance, test_pipeline, test_financing, test_proforma `134 passed`.
- BENCH WAITING: judged paired A/B (lead method, `python -m bench run --cases alachua_simulate_1024 --warm 3 --max-load 99`, 5 rounds per tree, worktrees/bench-main vs worktrees/V14b) not run: load 10 to 25. Expected effect of this round about -0.05 to -0.08 s on det+hist (serial path), so the round 2 gap (+15 % at load 7 to 17) is not shown closed. The project lead runs the A/B; the TEAM LEAD decides if still above +10 %.
- FOR THE TEAM LEAD: restore hatchling in the uv cache (one `uv build` with network, or the lead's usual offline cache fill) so test_treehash passes offline; then re-run `make test`.

SKILLS USED: caveman, superpowers:systematic-debugging, python-testing-patterns, superpowers:verification-before-completion
Round 3 last line was: BENCH WAITING (load 10-25, judged A/B det+hist vs main pending; round 3 per_parcel serial path 0.104 -> 0.021 s, outputs byte-identical; make test 1 env failure test_treehash hatchling not in uv cache)

## ROUND 4 (perf round 4, lead message 2026-11-14)
Lead judged 9-round A/B of 3cfbf72 (06:42-06:57, load 2.7-4.2): total median of medians +13.4 % (limit +10 %), median paired ratio +9.3 %, min vs min +6.8 %; the whole gap is det+hist (main 1.79-2.05 s, V14b 1.91-2.28 s). Target now: total <= +5 %. Load here 12 to 66: no wall judgement possible; my paired same-moment runs swing +-50 % (main 2.65-6.31 s, V14b 2.89-6.29 s), so they are not quoted as evidence.
- Profile (main-thread cProfile on thread_time, inline executors, 2 runs each, main c14f47f vs 3cfbf72): CPU excluding import compile main 9.42 s, V14b 9.62 s (+0.20 s, about 2 %): `pq.write_table` 1.80 -> 1.99 s (7 new columns, +21 ms per table here), `proforma._financed_scalar` 0 -> 0.11 s (54 calls), the rest within +-0.03 s. No per-parcel Python loop, join or upcast in the V14b code paths. Timeline with thread CPU per job: each job's thread CPU is a small part of its wall (run_side 0.25 s CPU in 1.7-2.1 s wall at load), so det+hist is core and GIL bound and the gap follows added CPU on the critical path: today (eligibility, pro forma, columns) then the 5th scenario, which waits for a free pool thread until today's job ends.
- Fix 4a (e5ec28a): a scenario's own today.parquet whose table equals today's (`Table.equals`, check_metadata) is a copy of today.parquet, not a second encode; the main thread hands today's table and hashes to the basis writer through a Future (set in a finally, so a failure never leaves the writer waiting). On Alachua parking-benchmark/today.parquet equals today.parquet, so one 648k-row encode goes: write_table CPU 1.86/1.89 s (9 writes) -> 1.62/1.64 s (8 writes) in 2 of 3 traced runs (third 1.95 s, load 17). Main has the same duplicate write, so this cuts below the shared cost.
- Fix 4b (ca4ba3f): a basis today's join with today's columns, its table, write and fingerprint run in the writer job; the basis pool thread returns as soon as its own side and columns exist, so it takes the 5th scenario before today's job ends (trace t4v3: 5th run_side starts 5.70 s, today's columns end 6.10 s; before, it started after today's job). Pool size is unchanged (7 workers). Risk: more work competes with today's chain on 8 cores; split into its own commit so the lead can A/B e5ec28a and ca4ba3f separately and revert 4b alone if it does not help.
- Tried, not kept: SCENARIO_THREADS 5 (peak RSS 1814-2217 MB vs 1856-1949 MB at 4, likely over the +5 % RSS budget; wall not judgeable). Faster `reason` encoding: arrow dictionary_encode is already fastest (dict encode 63 ms vs 36 ms per 648k rows; 71 long distinct texts).
- Outputs byte-identical: 1,024-draw Alachua runs of e5ec28a and ca4ba3f vs the 3cfbf72 run, 21 files each (5 benchmarks' options.parquet and funnel.json, today.parquet, the 2 basis today.parquet, rdev files, histograms and results): every parquet and json equal; run.json and manifest.json differ only in run_hash, run_id, tree_hash, timings_s, started_*, duration_s (the run hash names the code tree, so it changes with any code change by design). New test `test_basis_today_bytes_and_hash` (own today.parquet equals a fresh encode of its table; run.json hash equals the file's SHA-256).
- Gate (scratch env, load 38-57): pytest `1 failed, 4820 passed, 2 skipped`; the failure is `test_licence_classes.py::test_hostile_long_tokens_are_classified_in_linear_time[cc spaced sa]`, a < 0.05 s wall-time assert under load 57 (not touched by this round); alone `10 passed`. make stopped there, so vitest and e2e did not run (no app or API file changed). `make lint` exit 0 (`All checks passed!`, `473 files already formatted`, mypy `no issues found in 107 source files`, `NOTICE ok`, `lint-hex: ok`). test_treehash passes again (lead restored hatchling).
- BENCH WAITING: judged A/B is the lead's (quiet load). Suggested: main c14f47f vs e5ec28a vs ca4ba3f. Expected: 4a about -0.2 s CPU off the 8-thread pool; 4b moves the 5th scenario's start earlier by up to the today-columns time. Neither is proven at quiet load here.

SKILLS USED: caveman, superpowers:systematic-debugging, python-testing-patterns, superpowers:verification-before-completion
BLOCKED: BENCH WAITING (round 4: e5ec28a copy of an equal basis today.parquet, one encode less; ca4ba3f basis thread freed before today ends; outputs byte-identical; judged A/B vs main pending, target total <= +5 %)
