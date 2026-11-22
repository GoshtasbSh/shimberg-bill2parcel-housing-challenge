# Session V13: ARCH-9 + B4 + B4b (options registry, townhouse, fees, BPS hard cost, cap fix, floor)

Branch v3/V13 from main 09f7a02. Local session: commits local only, never pushed. 6 agent runs (3 builders, 3 checkers), 0 review rounds.
Commits: a329284 (WP1), 8bb581a (WP2), 8e13c64 (WP3), plus the report/STATUS commit.

## DECLARED BUDGET (written before any change, 2026-11-08)
Baseline bench/baseline.json (session V05b, parent dab92ea, Apple M2 47cb8b30a5dfd124):
alachua_simulate_1024 det+hist median 1.397 s, process wall 2.257 s; sample_simulate det+hist 0.123 s.
Budget for V13 (model addition: townhouse option, fee axis, per-atom cap factor):
- Alachua det+hist: <= +30% (<= 1.82 s). Reason: one new option and a third atom axis (fee) plus exact millage key.
- Atoms per county: report before/after; growth <= 3x allowed.
- Peak RSS Alachua: <= +25%.
- Stages not touched (draws and simulation, write results): per-stage gate, no regression past noise floor.
- Settle cost gate (ARCH-12) kept: settle wall < dense wall saved.
A confirmed breach is reverted or set BLOCKED (bench over budget).

## DONE
- WP1 (a329284, builder Software Architect, checker Financial Analyst PASS): engine/b2p/options.py, the one option registry (bps_class, fee_housing_type, valuation path, r_dev class, cost group, track, lag group); townhouse option wired through eligibility, envelope, pro forma, simulate, outputs, API types; engine/b2p/hardcost.py BPS hard cost per county x class at t-1 with ladder own -> pooled_county -> rpc -> state (`estimate`, level stored per cell, fallback share per class in run.json and the sim manifest); RPC map from s.186.512 F.S. in states/fl.yaml; draws cost_mult (n, 3) per cost group (ADU, classes 1-4, 5+); simulate one exact pass per cost group.
- WP2 (8bb581a, builder Financial Analyst, checker Model QA Specialist PASS): engine/b2p/fees.py resolver (stacking countywide + not_stated, unincorporated outside places or the place's city rows; bases per_unit, per_sqft with cap, per_erc, tiered by sq ft; known_sum, complete, missing[]); pro forma fee = units x known_sum x fee_multiplier, fee_complete and fee_missing on options.parquet and today.parquet; $50,000 fallback removed (fee_per_unit_default_usd, adu_fee_per_unit_usd gone; fl-2026q3.yaml 1.9.0); $50,000 left only in rules/fees-benchmark.yaml:31 (benchmark 5, review folded per FI-14), which gets its own today; parcels_view.sql sf-only join removed; fee is the third atom key (exact); aggregate measures a scenario against its own today.
- WP3 (8e13c64, builder Software Architect, checker judge-housing-economist PASS): D-1.36 cap fix, factor (cap0 + m) / (cap + m) per atom, m = total_millage / 1000, total_millage an exact atom key, simulate passes per millage group x cost group, p_profit and the API inspector read the parcel's millage; D-1.16 floor = A + A x deed rate + demolition, A = just x sale ratio (NOT FOUND, flagged), deed rate 0.70 per $100 from states/fl.yaml (Miami-Dade row not_found); run.json acquisition and cap_fix blocks; sim manifest cap_fix with old and new median feasible.
- Files (58 changed, +3940 -476): api/b2p_api/parcels.py, app/src/api/types.ts, assumptions/fl-2026q3.yaml, docs/data.md, docs/defaults-review.md, docs/method.md, docs/schemas/run-manifest.schema.json, engine/b2p/{aggregate,draws,eligibility,envelope,fees (new),hardcost (new),histograms,manifests,options (new),parcels_view.py,parcels_view.sql,pipeline,proforma,runs,scenario,simulate,states}.py, states/fl.yaml, golden-sample-2fd9ce8 (re-made, README notes), tests (new test_options, test_hardcost, test_cost_groups, test_fees, test_cap_fix, legacy_cost.py; updated 20 others).

## NOT DONE
- Sale/just ratio per county x use (D-1.16), >= 30-sale minimum + empirical-Bayes shrink, LOA +/-10% flag, ETR just/market factor (A1-5a row 5): need the DOR SDF sales file, not in data. CARRYOVER -> V14a (which fetches SDF for D-1.44). Hook `sale_ratio=` exists; run.json says "NOT FOUND".
- Fee housing types for duplex, triplex_fourplex, small_apartments, transit_multifamily, townhouse: NOT FOUND (team lead decision 2026-11-08); fee carried as flagged missing part. Needs ordinance research, owner: team lead (see FOR THE TEAM LEAD 3).
- D-1.20 not_found fallback (presence gate x state same-purpose median): state median NOT FOUND (fee rows Alachua only). Phase S (statewide fee data).
- Real Alachua run-level numbers (atoms, feasible counts): 0 options computed (V12 decision B1: zoning keys NOT FOUND until V11c). Pending V11c.
- citations.yaml rows: docs/method/citations.yaml does not exist yet (V34 builds it); equations listed below under NUMBERS for V34.

## BUGS
- WP2 first build: pro forma 7x slower (0.50 s per side) -> np.unique over per-parcel ADU sq ft gave ~1,265 groups per call -> sq ft terms per area plus a per-option cache -> fixed before commit (resolve ~3 ms on 108k parcels).
- Pre-existing, not V13 (LOW, from WP3 checker): feasible_rule counts a parcel exactly at break-even at default (bc = br = 1) as feasible at every draw; dense path same. Measure-zero on real data. Owner: V17 (engine rework).

## BENCH
Machine Apple M2 47cb8b30a5dfd124, baseline parent dab92ea (V05b). `make bench SESSION=V13` at load 2.9-3.5 flagged regressions on stages V13 never touched (arch_store_bench build +58%, arch_qa_sig +16%): machine slower than at baseline time. So judged by paired A/B vs main 09f7a02, interleaved, 3 rounds x 5 warm, load 3.6-4.4:
| case / stage | main 09f7a02 | V13 8e13c64 | change |
|---|---|---|---|
| alachua_simulate_1024 det+hist | 1.386 s | 1.605 s | +15.8% (budget +30%) |
| alachua_simulate_1024 total | 1.459 s | 1.678 s | +15.0% |
| alachua_simulate_1024 process wall | 3.138 s | 2.547 s | -18.8% |
| alachua_simulate_1024 draws and simulation | 0.009 s | 0.008 s | noise |
| alachua_simulate_1024 aggregation and tornado | 0.011 s | 0.014 s | under noise floor (median < 0.02 s); 2 new tornado keys |
| alachua_reproduce process wall | 3.289 s | 2.783 s | -15.4% |
| sample_simulate det+hist | 0.127 s | 0.141 s | +11.0% |
| sample_simulate process wall | 1.825 s | 0.994 s | -45.5% |
Untouched cases in the single full run, V13 vs main same hour: arch_ar1 -0.4%, arch_fit -0.4%, arch_qa_sig +1.3%, store ipc/pq +-2%, RSS equal (qa_store pq 590.6 vs 590.1 MB).
Cause of det+hist growth: townhouse adds 20% option rows (eligibility, envelope, pro forma, write scale with it) and benchmark 5 own today (~0.35 s thread work). Per-change micro benches: pro forma one option 5.20 -> 5.33 ms; feasible_units 600k atoms x 1000 draws 1-D path noise; with drawn cap and 14 millage groups +10% (builder) / +29% (checker, 150k synthetic atoms, 0.210 -> 0.271 s); single millage or undrawn cap one pass, no overhead. Peak RSS feasible_units bench 331 -> 289 MB.
Verdict: KEPT (inside declared budget). baseline.json NOT rewritten: load above 4.0 cap at session end; project lead runs the judged bench and writes the V13 baseline at the merge gate.

## NUMBERS
- BPS hard cost Alachua 2025 own cells (real): 1-unit 368,156.32; 2-units 106,353.00; 3-4 units 174,751.50; 5+ 129,855.84 USD per unit (construction-cost-bps, Census). Levels statewide (real, 268 cells): 1-unit own 67; 2-units own 47 / pooled 6 / rpc 14; 3-4 units own 29 / pooled 11 / rpc 27; 5+ own 39 / pooled 10 / rpc 18; state 0. Checker hand ladder: 268 cells max rel diff 3.79e-16.
- Real Alachua fees (resolver, 87 rows, 107,934 parcels): every option x jurisdiction known_sum 0, complete False (ADU no adu rows; others housing type NOT FOUND; countywide school not_found everywhere; Hawthorne city rows not researched). Reference only, sf at 1,000 sq ft: unincorporated 3,869.41 (fire 104.50 + mobility 3,420 + parks 344.91; cap 4,500 sq ft -> 17,412.35 at 5,000); High Springs sf 4,989, mf_low 3,130; Newberry sf 5,475 (< 1,500), 6,251 (1,500), 7,051 (2,500); Gainesville 0 (mobility not_found).
- Atoms per county: synthetic class-baseline 12 (main) -> 14 (V13; fee axis adds 0, +2 from benchmark 5 own-today stratum); millage axis adds 0 there. Real Alachua 0 -> 0 (pending V11c).
- Cap fix error (old method vs exact), 1000 draws seed 7: synthetic 40 parcels / 2 millages old max 0.139, median 0.0170, new 2.2e-16; real Alachua 107,934 parcels / 14 millages (18.9855-25.5196) old max 0.152, median 0.0167, new 2.2e-16. D-1.36 example 20 mills, cap 0.050 vs 0.055: 1.0714285714 (old 1.100, +2.67%).
- Gate (checker, 6,000 planted duplex parcels, 9 millages, 2,821 atoms): value multiplier max rel diff cap p10 0.048592 2.17e-16, median 0.055 0, p90 0.061408 2.48e-16; feasible units atom vs brute 0 rel diff at all three (only exact float ties <= 9.5e-17). Old method at p90: 2,072 units vs brute 3,414.
- Floor: 268,400 x 1.007 = 270,278.80 (synthetic design parcel).
- Golden sample (synthetic): adu-benchmark feasible 0 -> 34 (ADU fee no longer $50,000); fees-benchmark funnel byte-equal (sha 2a52fdb5dd2e), today fees 1,700,000 = 34 x 50,000, bill 850,000.
- Equations (A1-5; for citations.yaml when V34 builds it):
  E1 hard_unit = BPS value / units, county x class, t-1 (Census BPS county file; D-1.11). E2 pooled = sum_y V x r / sum_y U, r = state x class value/unit t-1 over year y (D-1.11, no external formula source). E3 hard = units x hard_unit x scale_g x (1 + soft) (D-1.11). E4 cost_mult per group (draws). E5 fee = units x known_sum x fee_multiplier (D-1.12, D-1.20). E6 known_sum stacking (D-1.20; impact-fees manifest join_key; row source_url/page/quote). E7-E10 per_unit, per_sqft x min(sqft, cap), per_erc x ERC, tiered (Alachua Co. Ord. 23-20 Sec. 362.27(a), 23-19 Sec. 368, 23-18 Sec. 365.07(b); Hawthorne Code 27-51(a), 27-71(a); Newberry Code 87-42(a), 87-52(a), Ord. 2023-14). E11 complete (D-1.20). E12 benchmark 5 = $50,000 x 0.5, review folded (handbook.txt:121-125; FI-14). E13 water/sewer excluded (impact-fees manifest known_limits). E14 value multiplier = premium ratio x (cap0 + m)/(cap + m) (FL DOR Real Property Appraisal Guidelines 2002 s.15.11 p.56, A1-5a row 5). E15 floor = A + A x 0.007 + demolition (s.201.02(1)(a) F.S., opened 2026-11-08).

## CHECKS
- ARCH-9 gate: one test per option x basis (per_unit, per_sqft, per_erc, tiered) vs hand-computed fees: PASS (test_fees.py, 6 options x 4 bases, units 1 and 7). No non-SF option gets a copied sf fee: PASS (test + checker hostile). Atoms per county and det wall vs baseline: reported above, inside budget. Declared budget: PASS.
- D-1.11 tests: rank (Spearman 1.0 own cells), fallback ladder, scale on 5+ only, s_FHFC in no file: PASS.
- D-1.20: NaN-fee test (never $50,000), none_levied 0, not_found missing, stacking, benchmark 5: PASS.
- D-1.36: brute vs atom at cap p10/median/p90 <= 1e-12 relative: PASS (max 2.48e-16). Exact millage key test: PASS. Settle vs 2^d corner oracle: PASS.
- D-1.16: deed stamp 0.70 per $100 (statute opened by builder and checker); ratio NOT FOUND flagged in run.json; Miami-Dade NaN -> not computed: PASS.
- Checkers: WP1 Financial Analyst PASS; WP2 Model QA Specialist PASS; WP3 judge-housing-economist PASS.
- `make test lint` (session lead, final, on 8e13c64, exit 0): pytest 4435 passed, 2 skipped, 2 warnings in 450.56s; vitest Test Files 31 passed, Tests 427 passed | 9 skipped; e2e 31 passed (17.1s); ruff "All checks passed!"; lint-hex: ok.
- Item-4 test engine/tests/test_fee_basis_benchmark_only.py (added after the gate answer): 1 passed; ruff, format, mypy clean.
- Lead-gate adds (D-1.36 log): run.json cap_fix now logs deterministic_factor_old 1.0 / new 1.0 / deterministic_numbers_changed false (det run at cap0) and points to the simulation manifest cap_fix new/old median feasible units per group; tests test_cap_fix_log_records_old_and_new_numbers, test_run_json_cap_fix_logs_old_and_new_at_the_default_cap. Stale impact_fee_total_sf text fixed in layers/impact-fees/manifest.yaml (rewritten by write_manifest) and docs/data.md.
- `make test lint` after lead-gate adds (exit 0): pytest 4438 passed, 2 skipped, 2 warnings in 443.19s; vitest 427 passed | 9 skipped; e2e 31 passed (17.4s); "All checks passed!"; lint-hex: ok.
- graphify update . run after the final commit.
- Not a UI session: no Figma diff.

## FOR THE TEAM LEAD
1. DECIDED 2026-11-08: fee housing types NOT FOUND flagged; hard-cost ranges approved as `estimate` (s uniform 1.0-1.4; classes 1-4 normal_abs 1.0 +/- 0.15).
2. Accept bench: Alachua det+hist +15.8% paired vs main (budget +30%), feasible_units +10% to +29% when the cap is drawn and several millages exist (exact D-1.36 fix; 0% with one millage). Project lead: judged bench + V13 baseline.json at merge gate.
3. Fee housing-type mapping for duplex, triplex_fourplex, small_apartments, transit_multifamily, townhouse (sf / mf_low / mf_mid / mf_high per ordinance definitions). Until then every non-ADU option is costed at fee 0 with a flag: feasibility biased up. TEAM NOTE.
4. DECIDED 2026-11-08 (team lead via project lead): fee_per_unit_usd is benchmark-5 only; compiler never sets it for real bills. Test engine/tests/test_fee_basis_benchmark_only.py: only rules/fees-benchmark.yaml and the synthetic-fees compiler gold (handbook restatement) set it. TEAM NOTE: engine/b2p/fields.py:116 still describes it as "Impact or permit fee charged for each dwelling unit."; that text feeds the extract prompt, so changing it re-keys LLM recordings: needs the S08 lead first (not changed here).
5. DECIDED 2026-11-08: keep D-1.16 (deed stamp in buyer floor); Miami-Dade stays NOT FOUND until s.201.02(1)(b) and s.201.031 are opened, before any statewide run (Phase S).
6. DECIDED 2026-11-08: origin / as-of year key CARRYOVER -> backtest session (V15/V17 vintage path). Today t-1 = latest BPS year (2025), recorded as year_rule in run.json; read_hard_cost takes bps_year=.
7. TEAM NOTE: ADU has no BPS class, so ADU hard cost stays hard_cost_per_sqft x ADU size (`estimate`).
8. TEAM NOTE: townhouse uses missing_middle take-up and lag, the multi zoning track and unit_sqft_multi (V14a replaces with unit_sqft_sf and for-sale value). No townhouse zoning key yet (V11c).
9. TEAM NOTE: A1-5a row 5 form differs: our ETR = millage/1000, source ETR = millage/1000 x (just / market). Ratio needs SDF -> V14a. Direction: ETR overstated, value slightly understated; floor at just value understated, feasibility overstated. operating_expense_share not yet checked for a property-tax part.
10. TEAM NOTE: water/sewer per-ERC charges reported separately (utility_per_unit), not charged; links to V12 utility arms (served/unserved). ERC per unit NOT FOUND for every option.
11. TEAM NOTE: unincorporated mobility fee uses the single West Urban Cluster rate 3.42 per sq ft countywide; East (1.623) and rural (3.524) zones not mapped (layer limit). layers/impact-fees/manifest.yaml:53-54 still names the removed impact_fee_total_sf (stale text, not edited).
12. TEAM NOTE: tornado all-median point puts s at 1.2 (median of 1.0-1.4); the deterministic run stays at 1.0. Two keys renamed (hard_cost_scale_1_to_4_units, hard_cost_scale_5_plus_units) after a gitleaks false positive.
13. LOW: hardcost negative rows not dropped before state sums; value 0 with units > 0 gives cost 0; own cells labelled "bps" per cell (block label carries `estimate`); normal_abs scale no positive floor; fees status `reported` listed missing (none in data); negative fee amount passes; per_sqft no cap + inf sq ft; fee area grouping O(n x areas) statewide; NaN sq ft cache miss; cap_fix_report / acquisition_report no direct unit test; no millage plausibility guard; pre-existing bc = br = 1 break-even rule (BUGS).

## NEXT
- Project lead: independent check, merge main, make test lint, judged bench + V13 baseline.json, merge.
- V14a: SDF fetch (Alachua), sale/just ratio + shrink, ETR just/market, for-sale value for 1-unit and townhouse, unit_sqft_sf, r_dev per class (reads options.py r_dev_class).
- V11c: zoning keys so real Alachua options compute; then real run-level fee, hard cost and cap-fix numbers.
- Team lead: fee housing-type mapping research (item 3, TEAM NOTE). S08 lead: fields.py fee_per_unit_usd description (item 4).

SKILLS USED: caveman, python-testing-patterns, citation-management, python-patterns, superpowers:test-driven-development, superpowers:systematic-debugging, superpowers:verification-before-completion
READY: unblocks V14a
