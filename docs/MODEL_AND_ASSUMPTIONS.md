# Bill2Parcel: Model and Assumptions Overview

**Note of 21 December 2026.** The Model & Assumptions Overview submitted to the competition as a PDF is the later text. It adds a three-county test and states which results rest on partial county coverage. Where this page and the submitted PDF differ, the PDF is correct. This page still describes the Alachua-only state of 22 November 2026.

This is the Model & Assumptions Overview that the Official Rules require (section 7a, item 4). It has one numbered section for each of the seven required topics, and engine/tests/test_model_overview.py checks the headings, the length limit and the Alachua labels. Session V21 drafted it on 2026-11-22 from docs/method.md, validation/protocol.yaml and the fitted file.

**Status of every number on this page.** Real data covers Alachua County only (DOR county 11, FIPS 12001). The 67-county run is in progress; no statewide result is claimed (TL-6). Every result below is an Alachua result, and every real 2.x number is DIAGNOSTIC until the pre-registered gate is read. Each value names its source or is labelled `estimate` (our design choice or judgment) or NOT FOUND (we looked and found no source).

Main sources:
- the method page, docs/method.md (section numbers are given as "method §n");
- the pre-registration file, validation/protocol.yaml ("protocol");
- the Alachua fitted file, validation/fitted/12001-f3349e13...json ("fitted file");
- the 2.x assumption set, assumptions/fl-2026q3-v2.yaml (version 2.0.0, 81 keys);
- the data page, docs/data.md;
- the reference run `08d346a2` (method §25 and §28), reproduced unchanged on main 594ccd5 as run `5ee27c64` (2.x) and run `bbb4c5d1` (1.x), V20-numbers2, 2026-11-22; the run id changes with the code sha, the values do not.

## 1. Purpose and scope

**Question.** If Florida passes a housing bill, how many more homes will be permitted over five years than under today's rules, where, and how sure can we be?

**Process.** Bill2Parcel reads the bill and turns its land-use and fee changes into a structured rules file (a language model only extracts the rules; the engine computes every number). It then applies today's rules and the bill's rules to every parcel and reports the difference. That difference is the bill's effect. Rules that tighten building (permit caps, moratoria, down-zoning) are not supported yet.

**Outputs.**
- Five-year permits authorized, bill minus today, with a median and an 80% simulation interval (the 10th to 90th percentile of the simulated outcomes).
- Results per county, rolled up to the state.
- A per-parcel map (in the local workbench only), the ADU count, a new-subdivision line and a sensitivity sweep.
- A "what the tool cannot say" list on every output.

**Scenarios.** The five handbook benchmark scenarios (rules/*-benchmark.yaml, each quoting the competition handbook) are:

| Rules file | Title |
|---|---|
| adu-benchmark | Handbook benchmark 1: accessory dwelling units by right |
| missing-middle-benchmark | Handbook benchmark 2: missing middle housing |
| transit-benchmark | Handbook benchmark 3: transit-oriented density |
| parking-benchmark | Handbook benchmark 4: parking minimums removed |
| fees-benchmark | Handbook benchmark 5: per-unit fees halved |

Compiled Live Local Act rules files (rules/livelocal*.yaml) run on the same path; on real Alachua data rules r008, r095, r009, r011, r023 and r026 are listed as missing columns (`docs/reports/v2/session-V27a.md`), because the parcel columns `available_parking_dist_m` and `in_tod_area` are not built yet.

**Scope.**
- Geography: Florida. The engine runs any county set and aggregates to the state. The real data on this machine is Alachua only, and a three-county test and the 67-county run are described in the README (TL-6).
- Unit of analysis: the parcel. Parcels with identical inputs are grouped into atoms and priced once. The reference run had 63,478 atoms (run 08d346a2, method §25).
- Horizon: 5 years (`simulation_horizon_years` 5, estimate).
- Draws: 1,024 (`simulation_draws`, estimate). Seed: 42 (`simulation_seed`).
- Outcome: permits authorized, the Census Building Permits Survey (BPS) measure.
- Building options per parcel: ADU, duplex, triplex/fourplex, townhouse, small apartments (5 to 9 units), transit multifamily and single-family detached. Each option's unit range is set by keys such as `min_units_small_apartments` 5 and `max_units_small_apartments` 9 (estimate, from the BPS structure classes).

## 2. Core assumptions and their rationale

**A1. Builders build where a project pays.**
- The margin of an option is g = RLV / acquisition - 1, where RLV is the residual land value and acquisition is the lot's cost. Source: AMENDMENT-A1 A1-5a row 2; Terner Center, Casey et al. 2022, p.12 and fn 24. The ADU margin g_ADU = RLV / total ADU cost is a design choice with no published source (estimate).
- Rationale: a bill changes what may be built and what it costs, and the margin carries both into the decision.

**A2. Uptake is a fitted yearly hazard, not an assumed take-up rate.**
- Formula: P = logistic(alpha[county, class] + shock + beta x g). Source: D-1.1, D-1.39; Train (2009), eq. 3.6 p.36.
- Five-year units: units x (1 - (1 - P)^5). Source: Jenkins (2005), eq. 2.48 p.20.
- The alphas are fitted so that the model reproduces Alachua's 2016-2019 BPS permits by structure class (fitted file label "real Alachua fit, fit years 2016-2019"). They are solved per draw at each beta of the sweep (D-1.3).
- Rationale: the old fixed take-up rates had no Florida source and are retired (A2-M14).

**A3. The choice among options is smooth, not winner-take-all.**
- Default rule: smooth_max@2.0.0 (team lead decision 2026-11-19; protocol `option_class_rule`). The rule:
  - z = log sum over the valid options k of exp(alpha[class(k)] + beta x g_k);
  - P = logistic(z + shock);
  - option k gets the share softmax_k of the expected units.
- `choice_scale` 1.0 (estimate): no source names another scale.
- Rationale: a lot with several good options is more likely to be built than a lot with one.

**A4. Small multi-unit classes share one intercept.**
- The 2-unit and 3-4 unit classes use one pooled alpha (estimate). Alachua's fit-year BPS targets, 2.02 and 0.75 units a year, are too few to fit each class alone: 3-4 units alone is unfit in 1,023 of 1,024 draws (protocol `pooled_2_4`).
- Fitted alphas at beta 0 (the same in all 1,024 draws): 1-unit -4.263, pooled 2-4 units -8.578, 5+ units -2.802 (fitted file `alpha_smooth_by_beta`).

**A5. How strongly builders respond to the margin (beta) is not identified.**
- The builder response prior is e ~ uniform(0, 0.4741), with study point 0.3075 (estimate, one study; protocol `e_prior`, method §20).
  - Source: Buchler and Lutz, Table 3 column (1), p.31: coefficient 0.123 x mean zoning index 2.50.
  - The low end 0 is Freemark 2020.
- The model's own mechanical response at beta 0 is e0 = 0.5126 (protocol `beta_floor`, smooth_max). This is above the whole prior, so beta is held at its floor and every headline carries the label "builder response at floor" (D-1.39).
- Registered point: beta 0. A labelled sweep over [0, beta_cap] is shown beside every headline (protocol `beta_rule`, lead decision 2026-11-19).
- beta_cap = 10 / sd(g) = 0.082005 (estimate; protocol `thresholds.beta_cap`, re-measured on the current parcels, FGIO snapshot 2026-11-16; see the erratum in section 3).

**A6. Demand caps supply.**
- County five-year units are capped by a demand ceiling (D-1.14, method §28): households from BEBR growth, (medium 2030 - estimate 2025) / 5 / average household size 2025 (the bebr-projections column `ceiling_units_per_year`, computed from the bulletins, estimate), times (1 - group quarters share) / (1 - v), with v the share of units vacant for rent or sale, including rented or sold but not occupied (B25004 cells 002 to 005; ACS 2020-2024 B25002, B25004, B26001, B01003), and never below the observed BPS permits of the five full years before the run. Alachua: 1,389.2 from BEBR, 1,374.5 with the two terms, 2,329.6 units per year from observed permits 2021-2025 (11,648), so the observed floor sets the ceiling.
- Where the ceiling binds in at least 50% of draws, the headline is labelled demand-limited (`demand_limited_binding_share` 0.5, estimate; method §23).

**A7. Pro forma values.** The main keys, from the 2.x assumption set:

| Key | Value | Status |
|---|---|---|
| `cap_rate` | 0.055 (normal, spread 0.005) | estimate |
| `interest_rate` | 0.08 (normal, spread 0.01) = `prime_rate_h15` 0.07 + `interest_rate_spread` 0.01 | prime: Federal Reserve H.15; spread: estimate |
| `loan_to_cost` | 0.7 (uniform 0.6 to 0.8) | estimate (D-1.17) |
| `soft_cost_share`, `builder_margin` (rental) | 0.25 (0.2 to 0.3); 0.15 (0.1 to 0.2) | estimate |
| `soft_cost_share_for_sale`, `builder_margin_for_sale` | 0.0514; 0.1569 | NAHB Eye on Housing, Cost of Constructing a Home |
| `construction_months_1_unit`, `construction_months_2_to_4_units`, `construction_months_5_plus_units` | 6.6, 7.8, 14.7 | Census and HUD Survey of Construction |
| Hard cost, non-ADU options | BPS county value per unit x `hard_cost_scale_1_to_4_units` 1.0 (spread 0.15) or `hard_cost_scale_5_plus_units` 1.0 to 1.4 | BPS (construction-cost-bps layer); scales estimate |
| `hard_cost_per_sqft` (ADU only; BPS has no ADU class) | 200 (spread 30) | estimate |
| `rent_premium_new_build` | 0.3547 (uniform 0.2329 to 0.4766) | estimate from ACS B25111 (rents-acs layer) |
| `vacancy_rate`, `operating_expense_share` | 0.05, 0.3 | estimate (Terner Center simulator defaults) |
| `parking_cost_surface_per_space`, `structured` | 6,600; 35,500 USD | estimate (Terner Center simulator) |
| `demolition_cost_per_sqft` | 0 | NOT FOUND for Alachua; every teardown row is flagged |
| Impact fees | per jurisdiction and housing type from the impact-fees layer | each row cites its ordinance; a missing part is flagged, never filled (D-1.20) |

**A8. Zoning today.**
- Each parcel takes its county's or city's verified zoning class where one exists (zoning-verified layer). Otherwise it takes proxy zoning from the state land use map, labelled PROXY.
- On Alachua, of the parcels the proxy calls single-family, 56 in 100 are; the proxy finds 91 in 100 of the verified single-family parcels (39,202 of 70,432 and of 43,086; evidence/proxy-accuracy-alachua.yaml).

## 3. Data sources and data cleaning steps

The layer index (layers/index.yaml) lists 31 layers. Each has a manifest with its source URL, licence, snapshot date and row count, and data.lock pins the sha256 of every fetched file. Those used by an Alachua run:

| Layer | Source | Alachua snapshot |
|---|---|---|
| parcels-fgio | Florida Geographic Information Office statewide parcels | 2026-11-16, 108,938 parcels |
| nal-dor | Florida Department of Revenue NAL tax roll | 2026-10-16, 109,374 rows (2026 Final roll) |
| sdf-dor, nal-prior-dor | DOR sales and prior rolls | data.lock |
| zoning-verified, zoning-rules | county and city zoning maps and codes | data.lock |
| zoning-proxy | state future land use map plus DOR use codes | data.lock |
| impact-fees | county, city and school board fee schedules | 87 rows, each with its own source |
| permits-bps, construction-cost-bps | Census Building Permits Survey | data.lock |
| rents-acs | ACS B25031 and B25111 | ACS 2020-2024 5-year |
| income-limits-fhfc | Florida Housing Finance Corporation 2026 limits | data.lock |
| bebr-projections | BEBR population projections | data.lock |
| housing-units-pep | Census PEP housing units | data.lock |
| transit-gtfs, transit-ntad, roads-tiger | GTFS feeds, NTAD, TIGER/Line 2025 roads | data.lock |
| flood-nfhl, nfip-policies, oir-premiums, millage-dor | FEMA, NFIP, Florida OIR, DOR | data.lock |

Erratum: validation/protocol.yaml (sha 685392f1, approved and registered, so not edited) calls this parcel vintage "FGIO parcels 2026-11-18" in `option_class_rule` (the e0, beta_cap_note and floor strings); the true FGIO snapshot is 2026-11-16 per data.lock (last_edit_date). The lead records the erratum; the measured values are unaffected.

Cleaning steps (docs/data.md has each in full):
1. **One row per parcel.** FGIO stores some parcels as several polygons with the same id. They are merged into one row; the lot area is the area of the union. Alachua: 118,535 polygon rows; 7,898 parcels merged from 17,495 rows; 101,040 single-row parcels.
2. **Join to the tax roll** on county and parcel id. Alachua: 108,923 joined; 15 polygons without a roll row; 451 roll rows without a polygon.
3. **Place.** Each parcel's point is located in a city or left unincorporated. Alachua: 58,445 in 9 cities, 50,493 outside.
4. **Vacant lots.** For vacant use code 000, a missing living area means no dwelling (0 sq ft), not a missing input (`vacant_use_codes` [0], estimate).
5. **Never fill a gap with 0.** A layer that is not fetched leaves its columns NULL, never 0. A NOT FOUND rule value marks the parcel as a missing input (`not_found_as_missing_input` true, estimate) rather than guessing.
6. **Transit distance.** The transit benchmark counts a parcel as near transit when its straight-line distance to a stop in the listed stop file is at most 800 m (`rules/transit-benchmark.yaml`). Distances are stored up to 1,609.344 m (1 mile), which is a data cutoff, not the threshold. A walk-network distance is also built (TIGER roads, 805 m buffer across county lines) but the benchmark does not use it. Outside Alachua there is no stop file, so transit is not modelled there.
7. **Data rules.** Raw downloads are deleted after conversion. The parcel file is read in place and never copied. Only Alachua and its neighbours' road files are fetched on this machine.

## 4. Methodological approach (equations, logic flows, scenario definitions)

**Logic flow, per county:**
1. **Resolve the scenario.** Today's rules are the local zoning baseline (assumptions/baseline-zoning.yaml). The bill's rules are the baseline with the rules file applied, scoped to the jurisdictions the bill names (method §2).
2. **Eligibility.** For each parcel and option, decide whether the option is allowed, by right or by review (method §3).
3. **Envelope.** Find the units that fit: lot area x density / 43,560, the lot-per-unit, coverage, height and the transit bonus, floored (method §4).
4. **Pro forma.**
   - Value (rental options): V = (u x r x 12 x (1 + rent premium) x (1 - vacancy) x (1 - opex) - insurance) / (cap rate + millage / 1000 x just / market), where a set-aside caps the rent of its share of units (no utility allowance is deducted: none was found for Alachua, so it is held at 0, NOT FOUND); the just / market factor is 1 where it is not known (A1-5a row 5). A for-sale option (townhouse, single_family_detached) with SDF recent-build sales is valued as unit sq ft x price per sq ft, with no cap rate or millage (V14a, D-1.44).
   - Cost: hard cost, soft cost, fees, parking and review (the cost total C), then financing: the carry and loan closing taxes of a loan of min(loan_to_cost x C, the loan-to-value cap x V).
   - Residual: RLV = V - (1 + builder margin) x C - carry - loan taxes.
   - Margin: g = RLV / acquisition - 1, with acquisition = just value plus the deed stamp tax plus demolition (method §5).
5. **Hazard (2.x).** Per draw and atom, apply the smooth rule of A3 to the valid options. Then units_5 = units x (1 - (1 - P)^5), capped by the county demand ceiling.
6. **ADU class.** ADUs have their own hazard, P_a = logistic(alpha_ADU + beta x g_ADU), never in the option set or the BPS fit. alpha_ADU is solved so that today's eligible lots match the registered annual ADU rate: 9.333 to 19.154 a year in Gainesville, 20,924 eligible lots (protocol `adu_rate`; Gainesville AHAC counts applied countywide as PROXY, estimate).
7. **New subdivisions.** They are a separate line, not parcels: 100.10, 0.47, 0 and 410.59 units a year by class (fitted file `new_plat_units_per_year`, estimate, D-1.42).
8. **Effect.** effect = homes(bill) - homes(today), on the same draws, so shared noise cancels (D-1.1, D-4.5).
9. **Aggregate.** County results are summed to the state per draw. The median and the 80% interval are taken over the 1,024 draws.

**Uncertainty draws.** Scrambled Sobol points over 64 append-only columns (method §21, 2.x hazard run):
- columns 0 to 13: the drawn assumption keys of protocol `dims` (columns 9 to 12, the take-up and veto keys, are retired in 2.x and stay as reserved columns, append-only);
- column 14: the developer floor uniform `r_dev_u` (benchmark 4);
- column 15: e;
- columns 16 to 26: the state and regional shocks, sd 0.7874, pooled method of moments (fitted file `shock_sd`, estimate);
- column 27: the ADU rate.

**Scenario definitions.** A rules file states each changed parameter with a verbatim quote of its source (bill text or handbook), its jurisdiction scope, and its effective and sunset dates. The five benchmarks restate the handbook (`source.kind: synthetic`). Bill files cite their bill number and text hash.

**Reference result (Alachua, DIAGNOSTIC; run 08d346a2, method §25).** Five-year permits authorized, bill minus today:

| Scenario | Median | 80% interval | Ceiling caps today or bill in |
|---|---|---|---|
| missing-middle-benchmark | 4,345.7 | 808.8 to 6,381.0 | 80.9% of draws (demand-limited) |
| transit-benchmark | 3,432.4 | 792.5 to 5,087.7 | 58.3% of draws (demand-limited) |
| adu-benchmark | 0.0 | 0.0 to 0.0 | 6.7% |
| fees-benchmark | 0.0 | 0.0 to 0.0 | 6.7% |
| parking-benchmark | 0.0 | 0.0 to 0.0 | 6.7% |

Each draw's difference is at most the ceiling minus today, and equals it where the bill hits the ceiling, so the two demand-limited headlines measure demand, not what the parcels could supply; the ceiling is never below observed permits (A6). Section 6 gives the uncapped figures. The ADUs are a separate line (D-1.41): the adu benchmark adds 2.7 ADUs (1.9 to 3.4) over five years.

## 5. Limitations and known edge cases

- **One county.** Alachua alone is fitted and run. Regional and state pooling of the alphas (ANOVA, shrunk, D-1.23) is "not identified on 1 county (A3)" until Phase S. No statewide figure exists yet; the 67-county run is in progress (TL-6).
- **Builder response at floor.** The study elasticity (high 0.4741) is below the model's mechanical response (e0 0.5126). beta is therefore held at 0, and its effect is shown only in the sweep (A5).
- **Fit-year zoning NOT FOUND.** The 2016-2019 fit uses today's zoning rules (fitted file `methods` note), so a rule change inside the fit window is not seen.
- **Thin small-multiplex history.** The 2-4 unit classes are pooled (A4). The 3-4 unit class alone cannot be fitted.
- **ADU rate is a PROXY.** It comes from Gainesville counts applied countywide and is not backtested (D-1.41). The reference run's ADU benchmark permits headline is 0.0 at every beta, because ADUs are their own line (2.7 ADUs, 1.9 to 3.4). The missing-middle and transit ADU lines are below 0, -8.5 (-19.8 to -3.1) and -2.9 (-6.2 to -1.1), fewer ADUs than today: redevelopment those bills make likelier takes lots that would have added an ADU (D-1.41 competing risk; run 5ee27c64); the 1.x run gives the adu benchmark 4.8 homes (2.2 to 7.5, run 01406e66). 1.x limit: the 1.x model does not reproduce past permits. Its backtest gives 1.8 homes a year against 1,672.2 observed in 2015-2020, an error of -99.9% (a 1.x comparison; for 2.x this window is in-sample, since its fit years are 2016-2019) (method §18), so 1.x numbers are not headlines.
- **Proxy zoning.** It is right for 56 in 100 of the parcels it calls single-family (A8). It never predicts two_family: the DOR use codes have no duplex code, so 1,005 verified duplex parcels never match.
- **NOT FOUND values** are labelled, never given an invented value: the demolition cost and the Live Local utility allowance are held at 0 and flagged, acquisition uses just value because the sale-to-just-value ratio is NOT FOUND, and missing fee parts are listed as missing.
- **Demand-limited headlines.** Where the BEBR ceiling binds, the headline measures household demand, not the bill's supply effect (A6).
- **Edge cases the engine refuses or labels.**
  - A NaN or +inf option value is refused.
  - An atom with no valid option adds 0.
  - An unfit class (alpha -inf) adds 0 units.
  - If more than 5% of a state's residential parcels are excluded, the result is stamped partial (`partial_state_excluded_parcel_share` 0.05, estimate).
  - A count above 999,999,999 prints as "over".

## 6. Sensitivity notes (what changes when input changes)

- **Uncapped supply (Alachua, run 08d346a2).** Without the demand ceiling, the five-year units are a median 19,138.2 (80% interval 8,957.1 to 36,152.9; every interval in this item shows parameter uncertainty only, as the count-predictive band is not computed yet) under the missing-middle bill and 12,745.9 (6,658.2 to 21,775.2) under transit, against 6,700.0 (4,164.2 to 10,839.2) today, new plats included (DIAGNOSTIC; state.json fields `uncapped_bill` and `uncapped_today`, method §23). The ceiling (11,648 over five years) is what holds the headlines at 4,345.7 and 3,432.4 in the median.
- **Where the rise comes from.** The whole missing-middle rise comes from parcels that gain a valid option: 20,619 parcels go from no option to at least one. Valid options per parcel rise on average from 0.10 today to 0.68 under missing-middle and 0.14 under transit. The smooth rule (A3) adds about 11-12% of the rise (V21 decomposition on run 8f5fccc3, the same fit and data date, before the D-1.14 floor; the uncapped values are unchanged by the floor; its numbers are means over 1,024 draws on 8f5fccc3; docs/reports/v2/session-V21.md).
- **beta sweep** (`b2p run sweep`, 110 s at a load of 22 to 130, not judged; beta-sweep output of run 08d346a2, DIAGNOSTIC). Five-year permits, bill minus today, median (p90), at each registered beta:

| beta | missing-middle | transit | fees | parking | adu |
|---|---|---|---|---|---|
| 0 (headline) | 4,345.7 (6,381.0) | 3,432.4 (5,087.7) | 0.0 (0.0) | 0.0 (0.0) | 0.0 (0.0) |
| 0.0205 | 3,697.8 (6,356.2) | 2,833.7 (4,959.0) | 129.2 (272.2) | 19.4 (35.1) | 0.0 (0.0) |
| 0.0410 | 3,612.5 (6,426.9) | 2,634.4 (4,909.9) | 192.9 (424.5) | 32.8 (61.9) | 0.0 (0.0) |
| 0.0615 | 3,456.8 (6,470.6) | 2,561.9 (4,841.3) | 245.5 (540.7) | 41.8 (85.6) | 0.0 (0.0) |
| 0.0820 (beta_cap) | 3,352.2 (6,476.1) | 2,484.5 (4,814.1) | 291.5 (614.2) | 48.7 (107.5) | 0.0 (0.0) |

  The p10 of the capacity bills is 808.8 and 792.5 at beta 0 and 0.0 above it; the fees p10 rises from 32.3 to 71.2. Read: as builders respond more to the margin, the cost-only bills (fees, parking) gain, and the median of the capacity bills falls (missing-middle 4,345.7 to 3,352.2) because today rises toward the ceiling, while their upper tail stays. The ranking of the bills therefore depends on beta, which the study evidence does not identify (A5). This is why the sweep is shown beside every headline.
- **Group sensitivity.** Sensitivity bars come from the group Sobol job (V26). They rank the drawn assumption groups by their share of the outcome variance.
- **Editable values.** Every assumption-set key in section 2 is editable in the assumption set or the UI settings. The pre-registered values (choice_scale, the e prior, beta_cap and the beta point, validation/protocol.yaml) are fixed by the protocol sha, and `ceiling_units_per_year` is a data column, not a key. A changed value gives a new assumption set version and a new run hash, so two runs are never confused.

## 7. Intended users and appropriate use cases

**Intended users.**
- Legislative and committee staff comparing housing bills.
- State housing finance agency analysts.
- County and city planners.
- Advocates and builders who want to see which parcels a bill reaches.

**Appropriate uses.**
- Ranking bills that relax rules against today's rules, and each other, by their five-year permit effect, with the 80% interval; bills that tighten or mix rules are not modelled yet.
- Finding where a bill acts (county and city rollups; the parcel map in the local workbench only) and which drawn assumption group explains most of the spread (Sobol bars).
- Reading the "what the tool cannot say" list before quoting a number.

**Not appropriate.**
- A forecast of total construction, a permit count for one parcel, or a market price.
- A statewide figure: the 67-county run is in progress (TL-6).
- Quoting a demand-limited headline as the bill's supply effect.
- Treating a DIAGNOSTIC 2.x number as validated before the gate.
- Using proxy-zoning parcels as legal zoning determinations.
