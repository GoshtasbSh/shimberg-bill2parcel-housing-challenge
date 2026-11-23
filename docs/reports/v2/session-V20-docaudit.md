# Session V20-docaudit: docs/method.md and MODEL_AND_ASSUMPTIONS against the code

This report covers the lead's request of 2026-11-22. For every formula, default value and refusal that docs/method.md sections 1 to 29 and docs/MODEL_AND_ASSUMPTIONS.md state, it confirms that the code on main does the same. It fixes only real mismatches, tests first. Branch v3/V20-docaudit from main 80c4f4c.

## Method

- Five read-only Sonnet agents each took one part: method sections 1-7, 8-11, 12-19 and 20-29, and MODEL_AND_ASSUMPTIONS. Each classed every checkable claim as MATCH (file:line), MISMATCH, NO-SOURCE or UNVERIFIABLE.
- I rechecked the claimed mismatches myself before editing: the run id, folder reuse, the footer, the studies version and counts, the reform types, the ADU size rule, the cap-rate term, the envelope bounds, the parcels-view column count, the SDF shrink, the beta rule, the e0 denominator and the adu_rate registry.
- Totals: about 330 claims. MATCH about 283, MISMATCH 38, NO-SOURCE 1 (a confidence convention, not a number), UNVERIFIABLE about 15 (data values, timings, history).

## Result

- No code bug. Every mismatch is stale or incomplete doc text: the code is right, and the doc predates a later session (V11e, V13, V14a/b, V20-check, V20-overlap, the beta rule, the e0 amendment).
- No value without a source or an "estimate" label was found in either document.
- Section 8 matches the yaml row by row: 89 of 89 keys.

## Mismatches fixed (doc only)

| # | doc | claim (old) | code (truth) | fix |
|---|---|---|---|---|
| 1 | method §1 and §11 | the parcels view has 22 columns | 29 (pipeline.PARCEL_COLUMNS) | 29 |
| 2 | method §3 and §12 | the option list of 6 (5 in the tie order) | 8 with keep (options.py; RUN_OPTIONS adds townhouse and single_family_detached) | both lists completed |
| 3 | method §2 | a county scope is "the listed county FIPS" | only unincorporated parcels unless county_area is whole_county (eligibility.py:250-252) | said |
| 4 | method §4 | units = min(cap, density, volume, max); limits cap, density, volume, option_max, missing, no_stop, below_min | adds a parking bound, a setback footprint and the single_family_detached min_lot refusal (envelope.py:463-493, LIMITS) | formula and limit names |
| 5 | method §4 | the floor slack is "relative 1e-9" | min(abs(x) x 1e-9, 1e-9) (envelope.py:223-229) | stated exactly |
| 6 | method §4 | an ADU fits at max(adu_min_size_sqft, unit_sqft_adu) | the priced ADU size only; adu_min_size_sqft is not read (envelope.py:377-390, V20-check) | fixed |
| 7 | method §5 | V divides by cap + m/1000 | cap + m/1000 x just/market (proforma.py:590-593) | j added |
| 8 | method §5 | K = u x unit_sqft x hard_cost_per_sqft x (1 + soft) for every option | ADU only; unit options use BPS hard_unit x group scale; for-sale options use the for_sale shares (proforma.py:538-542, 652-660) | split |
| 9 | method §5 | residual = V - C x (1 + margin) | minus carry and loan taxes (proforma.py:145-190, 733-736) | added |
| 10 | method §5 | the break-even multipliers are closed form | closed form only without a loan; financed() solves the piecewise lines | said |
| 11 | method §5 | the not-computed list | also a NULL rent premium, a NaN hard_unit, a loan-tax rate NOT FOUND, insurance NOT FOUND (proforma.py:600-615) | added |
| 12 | method §5 | SDF absent; "30-sale minimum" | the SDF ratio is shrunk RPC then state by variance weights (sales.py:90-117, 236-248); s = 1 only without SDF rows; no 30-sale rule | fixed |
| 13 | method §7 and §16 | the run id holds the UTC start time plus 8 hex | the full sha256 run hash; no time enters it (runs.py:1260, runhash.py) | fixed |
| 14 | method §16 | an existing run folder is refused | the same run hash is verified and reused (runs.py:1262-1267) | fixed |
| 15 | method §16 | the footer names the first scenario's rules | every scenario, joined by " + " (manifests.py:1336) | fixed |
| 16 | method §16 | the ceilings are the smallest BEBR column | the BEBR identity floored at observed permits (ceiling.py) | fixed, points to §28 |
| 17 | method §16 | --draws is capped by the maximum only | 2.x also needs 16 x 2^k, k >= 2 (draws.py:302-318) | added |
| 18 | method §12 | today strata are stored once | a scenario with its own today.parquet (benchmark 5) gets its own | added |
| 19 | method §12 | atoms are distinct (cost, rent) points | the key also carries geography, fee, millage, valuation and financing columns | added |
| 20 | method §14 | "two stated approximations" kept | retired: millage exact per atom, margin on the whole cost when financed | fixed |
| 21 | method §15 | interest_rate is drawn but not consumed | V14b FinanceDraws consumes it in a financed run | fixed |
| 22 | method §17 | studies.yaml 1.0.0; 15 studies (14/1); 6 without a rate | 1.2.0; 18 (15 verified, 3 estimate); 9 limitations; 7 without a rate (adds Freemark 2020) | fixed |
| 23 | method §17 | reform types without impact_fees | ReformType includes impact_fees (evidence.py:40-48) | added |
| 24 | method §9 | each note reads "provisional default, user to review (S04)" | the notes name their own session (S04, S05, V11e, V13) | wording |
| 25 | method §9 | baseline-zoning.yaml 1.0.0, read 2026-10-10, one district per class | 2.0.0, read 2026-11-07, one row per jurisdiction and class (D-1.40) | fixed; the class table is labelled the historical 1.0.0 example |
| 26-30 | method §10 (Session 04 deviations) | taxes without j; insurance 0; interest_rate not read; one district per class; HUD FMR rent | j factor; NFIP/OIR insurance (V14b); financing carry (V14b); per-jurisdiction rows (D-1.40); ACS rents-acs (HUD retired) | rows updated; the section is labelled Session 04 history |
| 31 | method §20 | each draw's e maps to beta by the root find | a real run reads the registered beta point 0 (protocol beta_rule, hazard_run.beta_of); the map is for planted runs only | fixed |
| 32 | method §20 | H0 is the PEP housing-unit stock | the e0 denominator is the treated-cell floor area, 5,942,090 sq ft (protocol e0_treated_area, numerator stock_floor_area); PEP is check path only | fixed |
| 33 | method §21 | the adu_rate shape is {kind, low, high, point, source, label}; "until registered" | the registered block (u_column 27, per_year, n_lots 20,924, ...); the runtime prior is adu_rate_of's; the second NOT FOUND text added | fixed |
| 34 | MODEL §4 | V divides by cap + millage/1000, one formula for all | the just/market factor, set-aside rent caps, and for-sale value = sq ft x price (V14a) | fixed |
| 35 | MODEL §4 | RLV = V - cost | V - (1 + margin) x C - carry - loan taxes | fixed |
| 36 | MODEL §4 | draw columns 0 to 13, then 15 (and "method §20") | 0-13 (9-12 retired, reserved), 14 r_dev_u, 15 e (method §21) | fixed |
| 37 | MODEL A6 | v is "vacant-for-sale-or-rent" | it also counts rented or sold but not occupied (B25004 002 to 005, ceiling.py:55) | fixed |
| 38 | MODEL §6 | every key in section 2 is editable | the protocol values (choice_scale, e prior, beta_cap, beta point) are fixed by its sha; ceiling_units_per_year is a data column | fixed |

## Not fixed

- NO-SOURCE (low): the evidence confidence mapping (high: verified counterfactual; medium: verified descriptive; low: estimate) is a convention of the studies.yaml header. The loader enforces only "estimate is low". It is not a number.
- UNVERIFIABLE: data values (H0 / F5 about 13.3, the bulletin and ACS dates), the historical timings, run results, and generated tables (clause ledgers, compiler confidence). These were checked elsewhere or are history.
- Smaller omissions, not contradictions, left as they are: the state_pack manifest role; the calibrate refusal when the ceiling changed (calibrate.py:129-146); the county sign snap at rqmc.sign_tol. And calibrate refuses a 2.x set ("lacks take_up_rate_adu"); that refusal is documented in prep-2x-backtest.md, not in method §19.

## Tests (written first)

- engine/tests/test_v20_docaudit.py has 5 tests. They pin the code-checkable facts: every run option in the option list and the tie order; the parcels-view column count equal to len(PARCEL_COLUMNS); the evidence library version, counts and limitations from studies.yaml; the reform types equal to the ReformType literal; no doc saying the run id holds a time or that interest_rate is unused.
- All 5 failed before the edits and pass after.
- Every test file that names method.md or MODEL_AND_ASSUMPTIONS: 64 passed. make_docs --check exits 0, and ruff is clean. No engine code changed.

## FOR THE TEAM LEAD

- Sections 1 to 19 describe the Session 04 to 06 engine. They are now right in their facts but still read as the 1.x path in places, by design (section 13 says so).
- graphify: 1 query ("method.md formulas defaults refusals code map equations assumption keys"). It returned only app UI nodes (vocab.ts, HowItWorks, PublicBars) and was not used. The agents and I located the code by git grep and narrow reads.

## NEXT

- The full make test lint under worktrees/.fulltest.lock before merge.

READY: unblocks V20-docaudit-merge
