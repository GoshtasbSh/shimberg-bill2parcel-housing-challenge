# Bill2Parcel deterministic engine: method

This page states how the deterministic engine turns a rules file, the baseline zoning
lookup and the assumption set into one row per parcel and option. Session 04 made it;
every formula, assumption key, provisional default and deviation from master plan
section 4 is listed here, and the code in `engine/b2p/` must match it.

Run it with `b2p run deterministic --counties 11 [--scenarios a,b] [--out workspace/runs]`.
The five benchmark rules files run when `--scenarios` is left out.

## 1. Inputs

- Parcels: the `parcels` view of the store (`$B2P_DATA_DIR/b2p.duckdb`), read once per
  run for the named DOR counties, 29 columns (`pipeline.PARCEL_COLUMNS`), ordered by every column (`ORDER BY ALL`)
  so the row order never depends on the store's insert order.
- Rules files: `rules/<id>.yaml`. Only `approved` and `edited` rules apply; a file with
  a `pending` rule is refused (not runnable).
- Baseline zoning: `assumptions/baseline-zoning.yaml`, one row per jurisdiction and
  zoning class (Session V12, D-1.40), the district holding the most verified parcels of
  that class there; generated from `layers/zoning-rules/rules.yaml` by
  `uv run python -m b2p.baseline_build`. A value NOT FOUND for a jurisdiction runs as
  the class PROXY (labelled), ADUs with no ordinance found run as two arms. The section
  9 table below is the retired Session 04 per-class table, kept as history.
<!-- make docs: versions begin (generated from code by tools/make_docs.py; run make docs, do not edit) -->
- Assumption set: `assumptions/fl-2026q3.yaml` (version 1.13.1). Every number the engine uses that is not a parcel value, a baseline value or a rule value is a key there (section 8). Engine code holds no provisional default: the settings objects (`EligibilitySettings`, `EnvelopeSettings`, `ProFormaSettings`) have no default values and are built with `from_assumptions`, which raises `ValueError` naming every missing key (`b2p.scenario.setting_values`).
- Methods (AMENDMENT-A2 A2-M1): the default map is demand_ceiling `bebr_identity@1.0.0`, option_rule `smooth_max@2.0.0` (`b2p.methods.DEFAULTS`; section 27).
<!-- make docs: versions end -->
- UI settings: `b2p.pipeline.RunSettings` may replace any settings object or baseline
  value for one run; replaced baseline values are marked `user` with the old value in
  the note. The settings used are written to `run.json`.

## 2. Scenario resolution (today and under the bill)

For every parcel, field values come from its zoning class row in the baseline (today).
Fields that only a bill sets take today's district limit as their today value:
`mm_max_units` and `transit_max_units` copy `max_units_by_right`, `mm_max_stories` and
`transit_max_stories` copy `height_max_stories`, `adu_parking_spaces` copies
`parking_min_per_unit`. Under the bill, each applicable rule overwrites its field, only
on the parcels its narrowing (use codes, zoning classes, the group `residential`)
selects. A baseline value marked NOT FOUND stays NOT FOUND (flag per parcel) until a
rule sets it. A parcel with no known zoning class has every baseline value NOT FOUND.

Scope: a state scope keeps Florida parcels (county FIPS starting `12`), a county scope
the listed county FIPS (only their unincorporated parcels, place GEOID empty, unless the scope's `county_area` is `whole_county`), a municipality scope the listed place GEOIDs. Outside the scope
the bill values are exactly today's values.

Today has no rule and no exemption, so it is computed once per run and shared by every
scenario.

## 3. Eligibility (status per parcel and option)

Options: keep, adu, duplex, triplex_fourplex, small_apartments, transit_multifamily, townhouse, single_family_detached (`b2p.options`; townhouse and single_family_detached are the for-sale options).
Keep is eligible on every parcel and has no numbers, so it has no output row.
Each option gets exactly one status, the first that applies in this order:

1. `no_estimate`: the rules file exempts areas of critical state concern
   (`exempt_critical_state_concern`) and the parcel is in one (`in_acsc`). Never 0,
   never feasible, never infeasible; the reason names the area and the rule.
2. `missing_inputs`: the ACSC flag is NULL where that exemption applies, or the use
   code is NULL.
3. `not_allowed`: the use code is not in the option base (`base_use_codes_<option>`);
   for an ADU also a NULL living area (`missing_inputs`) or no existing dwelling
   (living area not above 0).
4. `missing_inputs`: the flood zone is NULL where the flood exemption applies.
5. `excluded`: the rules file exempts flood zones (`exempt_flood_zone`) and the parcel
   is in one: FEMA special flood hazard area (`sfha`) unless the rules file lists zones
   in `scope.thresholds.flood_zones`.
6. `missing_inputs`: the zoning class is NULL.
7. `missing_inputs` (switch `not_found_as_missing_input` true, the default): zoning's
   own answer is NOT FOUND on this side: ADU `adu_allowed`; unit options every per-lot
   cap field (`max_units_by_right` and `mm_max_units`, `transit_max_units` for
   transit).
8. `not_allowed`: zoning does not allow the option on this side. ADU: `adu_allowed`
   false (or NOT FOUND with the switch false). Unit options: the largest per-lot cap
   of `max_units_by_right` and `mm_max_units` (`transit_max_units` for transit) is
   below `min_units_<option>` (or NOT FOUND with the switch false); a cap with no
   value and no NOT FOUND flag means no cap.
9. `missing_inputs`: any other input the option needs is NULL: ADU `lot_sqft`,
   `living_area`, `total_millage`; unit options `lot_sqft`, `just_value`,
   `living_area`, `total_millage`, plus `transit_dist_m` for transit (NULL with
   `transit_within_1mi` false is known: no stop within 1 mile); the rent column of the
   option's bedrooms (`bedrooms_adu`, `bedrooms_multi`). With the switch true, also
   any other baseline value the option needs that is NOT FOUND (the list below).
10. `eligible`.

NOT FOUND as missing input (switch `not_found_as_missing_input`, Session 04
follow-up, approved by the user 2026-10-10). The baseline values each option needs:

| option | baseline values read (fields that can replace a NOT FOUND one) |
|---|---|
| adu | `adu_allowed`; `lot_coverage_max`; `parking_min_per_unit` (or `adu_parking_spaces`); `adu_by_right` |
| duplex, triplex_fourplex, small_apartments | per-lot cap `max_units_by_right` (or `mm_max_units`); density `min_lot_per_unit_sqft` (or `max_density_du_per_acre`); `lot_coverage_max`; stories `height_max_stories` (or `mm_max_stories`); `parking_min_per_unit`; `approval_by_right` |
| transit_multifamily | as above with `transit_max_units` and `transit_max_stories`; density also replaced by `transit_density_du_per_acre` |

A needed value counts as NOT FOUND only when every field the engine reads for it is NOT
FOUND on that side: a rule value on the field or on a field read beside it (the engine
takes the larger of the two) replaces it, as the envelope does. A parcel whose zoning
class has no baseline row stays `not_allowed` ("has no baseline row"). The missing
entry reads `baseline <key> NOT FOUND (<zoning class>)`, for example
`baseline lot_coverage_max NOT FOUND (mixed)`, after any NULL input columns. With the
switch false the engine takes the fallbacks `coverage_not_found`, `stories_not_found`
and `parking_not_found` (sections 4 and 5) and its output is byte-identical to Session
04 (test `test_switch_off_restores_the_permissive_fallbacks_byte_for_byte`, and equal
SHA-256 of every Parquet and funnel file on the Alachua sample). The engine stops with
`ValueError` naming the key when the switch is missing from the assumption set.

A NULL living area on a vacant use code (`vacant_use_codes`) is 0 sqft, not missing.
`missing` lists the missing entries only when the status is `missing_inputs`.
`proxy_flag` is true where the zoning class comes from the proxy, not verified zoning.

## 4. Envelope (units that fit)

`units = 0` unless the option is eligible on that side. For a unit option with lot
area `A` (sqft, known and above 0):

- cap `U_cap` = largest of the per-lot caps above (inf when uncapped), floored;
- density `U_den` = most permissive of `A / min_lot_per_unit_sqft`,
  `A x max_density_du_per_acre / 43,560` and, for transit within `transit_distance_m`
  of a stop, `A x transit_density_du_per_acre / 43,560`, floored (inf when none);
- volume `U_vol` = floor(`A x c x s / unit_sqft_multi`), with `c` = `lot_coverage_max`
  (`coverage_not_found` when NOT FOUND) and `s` = the largest of `height_max_stories`
  and `mm_max_stories` (`transit_max_stories` for transit), `stories_not_found` when
  NOT FOUND (the two fallbacks reach a counted unit only with
  `not_found_as_missing_input` false; true makes the option a missing input, section
  3);
- option maximum `U_max` = `max_units_<option>` (0 in the set means no maximum).

`units = min(U_cap, U_den, U_vol, U_max, U_park)` when that is at least `min_units_<option>`,
else 0. Since V11e the volume's footprint is the smaller of `A x c` and the setback
bound, and `U_park` is the units whose footprint plus surface stalls fit the lot; a
single_family_detached lot below the district's cited `min_lot_area_sqft` fits
nothing. `fit_limit` names the binding limit (first of cap, density, volume,
option_max, parking that equals the units; setback where the volume binds and the
setbacks set the footprint), or missing, no_stop, min_lot, below_min
(`envelope.LIMITS`). Floors use a slack of `min(|x| x 1e-9, 1e-9)` so
2.0000000000000004 and 1.9999999999999998 floor to 2.

ADU: it fits when `A x c - living_area / existing_stories >= the priced ADU size`
(`unit_sqft_adu`, capped by the side's ADU size cap; one-story footprint beside the
house); then `units = adu_per_lot`. `adu_min_size_sqft` is a floor on the cap, never a
forced build size, so it is not read here (V20-check, lead decision 2026-11-22).

## 5. Pro forma (value, cost, residual, feasibility)

For each option with `u` units on one side, rent `r` = the parcel's monthly rent column
of `bedrooms_adu` (ADU) or `bedrooms_multi` (unit options), `m` = `total_millage`:

```
V = (u x r x 12 x (1 + rent_premium_new_build) x (1 - vacancy_rate)
      x (1 - operating_expense_share) - u x (flood + w x wind)) / (cap_rate + m / 1000 x j)
      (j = just / market value, A1-5a row 5; 1 where it is not known)
      (V14b D-1.18: operating_expense_share excludes insurance; flood = NFIP
      sum(policyCost) / sum(policyCount) per county and occupancy group, multi-unit
      codes 15 and 16 only (whole-building 2, 3, 12, 13 not per unit), wind = OIR
      homeowners average incl. wind, w = wind_insurance_multiplier; for_sale values
      are not reduced)
K = u x unit_sqft x hard_cost_per_sqft x (1 + soft_cost_share)   (ADU)
K = u x hard_unit x group scale x (1 + soft_cost_share)       (unit options, V13:
      hard_unit = the BPS value per unit of the option's class; for-sale options use
      soft_cost_share_for_sale and builder_margin_for_sale)
F = u x fee x fee_multiplier
P = spaces x cost_per_space
R = review_cost_discretionary_usd when the path is not by right, else 0
I = u x (flood + w x wind) per year (reported; an operating cost, not in C)
C = K + F + P + R
residual = V - C x (1 + builder_margin) - carry - loan taxes   (V14b D-1.17:
      loan = min(loan_to_cost x C, the loan-to-value cap x V); carry and loan closing
      taxes on it; with no loan both are 0)
feasible = computed and residual >= T
```

- `unit_sqft` is `unit_sqft_adu` or `unit_sqft_multi`.
- `builder_margin` (0.15, `estimate`, swept 0.10 to 0.20) is the builder's margin on
  the whole cost total C. Recorded deviation (lead decision 2026-11-23, design D-1.19
  "FHFC 16% PROXY"): Florida Housing's cap, rule 67-48.0072(16)(a) F.A.C., in force
  from 2026-08-13 (https://flrules.org/gateway/ruleNo.asp?id=67-48.0072, read
  2026-11-23), says "the Developer Fee shall be limited to 16 percent of Development
  Cost", excluding land, operating deficit reserves and acquisition cash reserves or
  deposits; up to 21 percent for some Competitive Housing Credit developments; and
  (16)(b) limits the general contractor fee to 14 percent of the actual construction
  cost. It is not the source of `builder_margin`: it caps a developer fee on
  Development Cost excluding land, while the margin here applies to the whole cost
  total, so citing it would mislabel the key. The key stays `estimate`.
- `fee` (Session V13, D-1.20, `b2p.fees`) is the option's impact-fee known_sum per
  unit on the parcel: the rows of the impact-fees layer that apply where the parcel
  sits (countywide plus unincorporated outside every place, or the city rows of its
  place), each at the option's housing type (`options.py` fee_housing_type) on its
  basis: per_unit `amount`; per_sqft `amount x min(unit_sqft, cap)` (cap as the
  ordinance states it); per_erc `amount x ERC per unit` (NOT FOUND unless the
  ordinance defines it); tiered the amount of the unit-size tier holding `unit_sqft`.
  A not_found row, a missing housing type, an unparsed tier or an unresearched area is
  a missing part: the option stays computed with `fee_complete` false and the parts in
  `fee_missing`; nothing is filled (the D-1.20 state median is NOT FOUND with Alachua
  rows only). Water and sewer rows are utility capital charges, never in `fee`.
- A rule's `fee_per_unit_usd` is a flat basis over every major fee category (handbook
  benchmark 5, $50,000 per unit): it replaces known_sum, and `R` is folded into it
  (0, FI-14). The benchmark-5 scenario prices its own today at the same basis
  (`<scenario>/today.parquet`). `fee_multiplier` is the rule value, 1 when no rule
  sets it.
- `spaces = u x max(p, 0)` with `p` = `parking_min_per_unit` (for an ADU the lower of
  `adu_parking_spaces` and `parking_min_per_unit`), `parking_not_found` when neither
  has a value (only with `not_found_as_missing_input` false, section 3). `cost_per_space` is `parking_cost_structured_per_space` when
  `structured_parking_<option>` is true, else `parking_cost_surface_per_space`.
- By right: `adu_allowed_by_right` for an ADU, `approval_by_right` for unit options.
- Threshold `T`: 0 for an ADU (the owner's backyard unit). Unit options (Session
  V13, D-1.16): `A + A x d + demolition_cost_per_sqft x living_area` on a lot with a
  dwelling (living area above 0, a teardown), `A + A x d` on a vacant lot, where the
  acquisition `A = just_value x s` and `d` is the deed stamp tax per dollar of
  consideration from the state pack (`states/fl.yaml` deed_stamp_tax: 70 cents per
  $100, s.201.02(1)(a) F.S., opened 2026-11-08; a county row marked not_found, today
  Miami-Dade, leaves the option not computed). `s` is the county x use median
  qualified-sale / just value ratio of the DOR sales data file (SDF), shrunk toward its
  RPC and then the state by variance weights (`b2p.sales.shrink`); where the store has no
  SDF rows `s` is NOT FOUND and the floor uses just value as is (`s` = 1, run.json
  `acquisition.sale_just_ratio_note`: "sale/just ratio NOT FOUND, floor uses just
  value").
  `demolition_cost_per_sqft` is 0 (NOT FOUND for Alachua), so every teardown row has
  `demolition_not_included` true ("demolition cost not included").
- Not computed (`computed` false, every number 0, `feasible` false, both clip flags
  `not_computed`): units 0, rent or millage NULL or negative, `cap_rate + m/1000` not
  above 0, and for unit options a NULL just value, unknown living area or a deed stamp
  rate NOT FOUND for the county; also a NULL `rent_premium_new_build`, a NaN hard cost
  per unit, a loan-tax rate NOT FOUND in the state pack, or a NOT FOUND insurance part
  (V20-overlap).

Break-even multipliers (closed form without a loan, where the residual is linear in
each; with a loan, `proforma.financed` solves the piecewise LTC and loan-to-value
lines exactly):

```
m_cost = ((V - T) / (1 + builder_margin) - F - P - R) / K
m_rent = (T + C x (1 + builder_margin)) / V
```

The cost multiplier scales `K` only (fees, parking and review are policy values); the
rent multiplier scales gross rent. Both are clipped to [`breakeven_multiplier_min`,
`breakeven_multiplier_max`]; a clipped value carries `clipped_low` or `clipped_high`.
Over `K = 0` the cost multiplier is +inf (clipped_high) when the numerator is at least
0, else -inf (clipped_low); over `V = 0` the rent multiplier is +inf when the
numerator is above 0, else -inf. No output number is inf or NaN.

## 6. Funnel

Per scenario and side (today, under the bill), `funnel.json` counts parcels at each
stage: `all parcels`, `in scope`, `option base`, `eligible`, `fits` (units above 0),
`feasible`. A parcel reaches a stage when any non-keep option reaches it together with
every earlier stage for that same option, so the counts never increase from one stage
to the next. `missing inputs` (any option `missing_inputs`) and `no estimate` (any
option `no_estimate`) count in-scope parcels apart: they are never feasible and never
infeasible. `by_option` holds the same funnel for each option on its own.

## 7. Outputs (`<out>/<run_id>/`)

- `<scenario>/options.parquet`: one row per parcel and option (adu through
  transit_multifamily, option after option, parcels in read order): `co_no`,
  `parcel_id`, `option`, `in_scope`, `allowed_today`, `allowed_under_bill`,
  `status_today`, `status_bill`, `reason`, `units_today`, `units_bill`,
  `fit_limit_bill`, `computed`, `parking_spaces`, `cost_hard_soft`, `cost_fees`,
  `cost_parking`, `cost_review`, `insurance`, `cost_total`, `value`, `residual`,
  `threshold`, `breakeven_cost_multiplier`, `breakeven_rent_multiplier`,
  `feasible_today`, `feasible_under_bill`, `clip_flag_cost`, `clip_flag_rent`,
  `teardown`, `demolition_not_included`, `proxy_flag`, `missing`, `causing_rules`.
  Unsuffixed numbers are under the bill. `causing_rules` lists the rules that changed
  one of the parcel's field values, only on rows where the option changed (status,
  units, feasibility, cost or value differ from today), else empty.
- `today.parquet`: every today column (`*_today` numbers, reason, missing, limits,
  clip flags, teardown), row for row with each `options.parquet`; written once
  because today is the same for every scenario.
- `<scenario>/funnel.json`: section 6, both sides.
- `run.json`: run id, engine version, git commit, start time, counties and FIPS,
  assumption set id, version and hash, baseline id, version and hash, each scenario's
  id, version, hash, scope, unknown fields, lookup rules and unknown classes, parcel
  row count and content hash, rent column per option, insurance source, settings
  used, SHA-256 of every output file and the timing of every step.
- The run folder is written under a temporary name and renamed when complete, so it
  appears whole or not at all. A rerun with the same inputs writes byte-identical
  Parquet and funnel files. The run id is the run hash of the inputs and settings
  (`b2p.runhash`; no time enters it), so a rerun with the same inputs is the same run.

<!-- make docs: assumption-keys begin (generated from code by tools/make_docs.py; run make docs, do not edit) -->
## 8. Every assumption key (fl-2026q3 1.13.1)

Every row is read from `assumptions/fl-2026q3.yaml`, the source of truth. A source kind `estimate` is an unverified estimate. A value with a distribution other than fixed is drawn by the simulation in file order. Keys of step `take_up` belong to the legacy run path (section 13).

| key | value | unit | step | source | reference | note |
|---|---|---|---|---|---|---|
| `hard_cost_per_sqft` | 200 (normal_abs spread 30) | USD per sqft | pro_forma | estimate | none | estimate, calibrate in Session 06; since V13 it prices the ADU only (BPS has no ADU class); every other option takes the BPS county x class value per unit (D-1.11) |
| `hard_cost_scale_1_to_4_units` | 1.0 (normal_abs spread 0.15) | ratio | pro_forma | estimate | none | estimate (V13, D-1.11): multiplier on the BPS county value per unit of the 1-unit, 2-units and 3-4 units classes (duplex, triplex_fourplex, townhouse); own anchor NOT FOUND; 1.0 is the BPS value unscaled; the spread 0.15 keeps the relative spread the old hard_cost_per_sqft sweep had (30 / 200); team lead to review |
| `hard_cost_scale_5_plus_units` | 1.0 (uniform low 1.0, high 1.4) | ratio | pro_forma | estimate | Census BPS methodology https://www.census.gov/construction/bps/methodology.html (read 2026-10-04): valuations may frequently differ from the true cost of construction | estimate (V13, D-1.11): the one statewide scale s on the BPS value per unit of the 5+ units class only (small_apartments, transit_multifamily); the deterministic run is at 1.0 (BPS unscaled); the sweep starts at 1.0 because BPS valuation understates cost (D-1.11); the top 1.4 is a design range, no source, about as wide as the old hard_cost_per_sqft p10 to p90 (0.81 to 1.19); s_FHFC is never shipped (counsel item); team lead to review |
| `soft_cost_share` | 0.25 (uniform low 0.2, high 0.3) | ratio | pro_forma | estimate | none | estimate; soft cost share of hard cost, excluding all financing (D-1.17, G92): construction interest (carry) and loan closing taxes are their own pro forma lines since V14b |
| `builder_margin` | 0.15 (uniform low 0.1, high 0.2) | ratio | pro_forma | estimate | none | estimate, calibrate in Session 06 |
| `soft_cost_share_for_sale` | 0.0514 | ratio | pro_forma | citation | NAHB Eye on Housing, Eric Lynch, Cost of Constructing a Home in 2024 (2025-01-23), https://eyeonhousing.org/2025/01/cost-of-constructing-a-home-in-2024/ (read 2026-11-16): "Construction costs account for 64.4% of the average price of a home"; "At 5.7% in 2024, overhead and general expenses rose when compared to 2022 (5.1%)."; "The average builder profit margin was 11.0% in 2024"; "The remainder of the average home sale price consisted of sales commission (2.8%)," "financing costs (1.5%), and marketing costs (0.8%)."; BPS basis: Census BPS https://www.census.gov/construction/bps/methodology.html and https://www.census.gov/construction/bps/definitions.html | derived (V11e WP2d, LEAD DECISION 'For-sale cost stack' 2026-11-16), not read off the page: the soft share of a for-sale option (valuation for_sale) over its BPS hard cost. BPS valuation is the structure contract value, taken as construction plus overhead, so soft covers only the selling costs BPS does not carry: (marketing 0.8 + sales commission 2.8) / (construction 64.4 + overhead 5.7) = 3.6 / 70.1 = 0.05136, rounded 0.0514 (NAHB 2024 shares of the sale price). The match with the 2022 overhead share 5.1% is a coincidence. Financing 1.5% is left out because the construction carry (D-1.17) models it. Fixed (not drawn); for-sale stack not in draws yet (V21 WP2). Sensitivity: the old rent-path soft share 0.25. |
| `builder_margin_for_sale` | 0.1569 | ratio | pro_forma | citation | NAHB Eye on Housing, Eric Lynch, Cost of Constructing a Home in 2024 (2025-01-23), https://eyeonhousing.org/2025/01/cost-of-constructing-a-home-in-2024/ (read 2026-11-16): "Construction costs account for 64.4% of the average price of a home"; "At 5.7% in 2024, overhead and general expenses rose when compared to 2022 (5.1%)."; "The average builder profit margin was 11.0% in 2024"; "The remainder of the average home sale price consisted of sales commission (2.8%)," "financing costs (1.5%), and marketing costs (0.8%)."; BPS basis: Census BPS https://www.census.gov/construction/bps/methodology.html and https://www.census.gov/construction/bps/definitions.html | derived (V11e WP2d; V11e-fix LEAD DECISION 'review-table fixes' 2026-11-16): one rule for every cost stack: the BPS valuation is read as EXCLUDING builder profit (as in the V11e 5+ class check), so the for-sale margin is the NAHB 2024 profit over the cost rows BPS stands for, from the quoted rows only: profit 11.0 / (construction 64.4 + overhead 5.7) = 11.0 / 70.1 = 0.15692, rounded 0.1569. Sensitivities from quoted numbers: 0.1708 = 11.0 / 64.4 (BPS read as construction only); 0 = profit inside the BPS valuation (the V11e WP2d reading); and the rent-path margin 0.15. Fixed (not drawn); for-sale stack not in draws yet (V21 WP2). |
| `cap_rate` | 0.055 (normal_abs spread 0.005) | ratio | pro_forma | estimate | none | estimate, calibrate in Session 06 |
| `prime_rate_h15` | 0.07 | ratio per year | pro_forma | citation (verified) | Board of Governors of the Federal Reserve System, H.15 Selected Interest Rates, Data Download Program, series H15/H15/RIFSPBLP_N.M (Average majority prime rate charged by banks on short-term loans to business, monthly average), 2026-10 = 7.00 percent per year, https://www.federalreserve.gov/datadownload/Output.aspx?rel=H15&series=d7e27b7b09a3a7feae95b9c61781fcd8&lastobs=12&from=&to=&filetype=csv&label=include&layout=seriescolumn&type=package (Monthly Averages package); opened 2026-11-09 | the bank prime loan rate, latest monthly average (October 2026); interest_rate = this + interest_rate_spread (V14b, D-1.17) |
| `interest_rate_spread` | 0.01 | ratio per year | pro_forma | estimate | none | estimate (V14b): no official construction-loan spread over prime was found (the Federal Reserve Survey of Terms of Business Lending, the last federal series of loan rates by type, ended in 2017); one percentage point is a round pick inside the prime plus 0.5 to 2 points that lenders commonly quote, not a measured value; the interest_rate draw (normal_abs 0.01) spans that band |
| `interest_rate` | 0.08 (normal_abs spread 0.01) | ratio per year | pro_forma | estimate | prime_rate_h15 (0.07, H.15 bank prime loan rate, monthly average 2026-10, opened 2026-11-09) + interest_rate_spread (0.01, estimate) | construction loan rate = H.15 prime + spread (V14b, D-1.17); consumed by the carry, drawn independently of the cap rate until V21 (copula rho is V21, not this session) |
| `loan_to_cost` | 0.7 (uniform low 0.6, high 0.8) | ratio of cost_total (hard incl. soft, fees, parking, review; excludes margin, carry and loan taxes) | pro_forma | estimate | 06-DESIGN D-1.17: LTC estimate swept 0.60-0.80 | estimate (V14b): 0.70 is the midpoint of the design's 0.60-0.80 sweep; loan = min(loan_to_cost x cost_total, loan-to-value cap x value) |
| `loan_to_value_cap_1_to_4_units` | 0.85 | ratio of value | pro_forma | citation (verified) | 12 CFR Part 365 Appendix A, Interagency Guidelines for Real Estate Lending Policies, Supervisory Loan-to-Value Limits table, row Construction: 1- to 4-family residential, 85 percent; eCFR https://www.ecfr.gov/current/title-12/chapter-III/subchapter-B/part-365/appendix-Appendix%20A%20to%20Part%20365 (text read through the eCFR renderer https://www.ecfr.gov/api/renderer/v1/content/enhanced/current/title-12?part=365), opened 2026-11-09 | PROXY (V14b, D-1.17 FI-5): a bank supervisory loan-to-value limit, not a market loan term; applies to every option of 1 to 4 units (ADU, townhouse, 2-unit, 3-4 unit) |
| `loan_to_value_cap_5_plus_units` | 0.8 | ratio of value | pro_forma | citation (verified) | 12 CFR Part 365 Appendix A, Interagency Guidelines for Real Estate Lending Policies, Supervisory Loan-to-Value Limits table, row Construction: Commercial, multifamily, and other nonresidential, 80 percent (footnote 2: multifamily construction includes condominiums and cooperatives); eCFR https://www.ecfr.gov/current/title-12/chapter-III/subchapter-B/part-365/appendix-Appendix%20A%20to%20Part%20365 (text read through the eCFR renderer https://www.ecfr.gov/api/renderer/v1/content/enhanced/current/title-12?part=365), opened 2026-11-09 | PROXY (V14b, D-1.17 FI-5): a bank supervisory loan-to-value limit, not a market loan term; applies to every 5+ unit option |
| `construction_months_1_unit` | 6.6 | months from start to completion | pro_forma | citation (verified) | U.S. Census Bureau and HUD, Survey of Construction, Average Length of Time from Start to Completion of New Privately Owned Residential Buildings, sheet South, Annual Data, year 2025, https://www.census.gov/construction/nrc/xls/avg_starttocomp_cust.xlsx (linked from https://www.census.gov/construction/nrc/data/time.html), opened 2026-11-09, column Buildings with 1 unit, Total: 6.6 | construction months of the 1-unit options (ADU, townhouse) in the carry (V14b, A1-5a row 11); the South region holds Florida |
| `construction_months_2_to_4_units` | 7.8 | months from start to completion | pro_forma | citation (verified) | U.S. Census Bureau and HUD, Survey of Construction, Average Length of Time from Start to Completion of New Privately Owned Residential Buildings, sheet South, Annual Data, year 2025, https://www.census.gov/construction/nrc/xls/avg_starttocomp_cust.xlsx (linked from https://www.census.gov/construction/nrc/data/time.html), opened 2026-11-09, column Buildings with 2 units or more, 2 to 4 units: 7.8 | construction months of the 2-unit and 3-4 unit options in the carry (V14b, A1-5a row 11) |
| `construction_months_5_plus_units` | 14.7 | months from start to completion | pro_forma | citation (verified) | U.S. Census Bureau and HUD, Survey of Construction, Average Length of Time from Start to Completion of New Privately Owned Residential Buildings, sheet South, Annual Data, year 2025, https://www.census.gov/construction/nrc/xls/avg_starttocomp_cust.xlsx (linked from https://www.census.gov/construction/nrc/data/time.html), opened 2026-11-09, column Buildings with 2 units or more, Total 2: 14.7 (the table has no 5+ total since 1999; its 5 to 9, 10 to 19 and 20+ columns read 13.2, 15.3 and 18.4) | construction months of the 5+ unit options in the carry (V14b, A1-5a row 11); the published 2+ total is used because no 5+ total is published; the 13.2 to 18.4 size columns bracket it (team note: a size-specific pick is open) |
| `rent_premium_new_build` | 0.3547 (uniform low 0.2329, high 0.4766) | ratio | pro_forma | estimate | Alachua sample, rents-acs layer (ACS 2020-2024 5-year B25111, county 12001, fetched 2026-11-07 by Range from https://www2.census.gov/programs-surveys/acs/summary_file/2024/table-based-SF/data/5YRData/acsdt5y2024-b25111.dat): E002 built 2020 or later 1,814 (MOE 158) over E001 all 1,339 (MOE 30) minus 1 = 0.3547; the uniform range 0.2329 to 0.4766 is that value minus and plus MOE(R) = sqrt(158^2 + R^2 x 30^2) / 1,339, the ratio formula of the Census handbook 'Understanding and Using American Community Survey Data' (2020) chapter 8, applied to a ratio of medians (an approximation). A ratio of medians mixes age with unit mix and location, so it is an estimate of the new-build premium, not a measured one. | estimate; the pro forma uses each parcel's own county premium from rents-acs (NULL there means a missing input, never this value); the draws scale it by (1 + drawn) / (1 + 0.3547), so for Alachua the drawn value is the premium |
| `market_rent_acs_vintage` | 2024 | end year of the ACS 5-year period 2020-2024 whose county median gross rents each parcel takes from the rents-acs layer | pro_forma | citation (verified) | U.S. Census Bureau, American Community Survey 2020-2024 5-year estimates, table-based summary files: table B25031 Median Gross Rent by Bedrooms https://www2.census.gov/programs-surveys/acs/summary_file/2024/table-based-SF/data/5YRData/acsdt5y2024-b25031.dat and table B25111 Median Gross Rent by Year Structure Built https://www2.census.gov/programs-surveys/acs/summary_file/2024/table-based-SF/data/5YRData/acsdt5y2024-b25111.dat (Last-Modified 2026-01-29); cell labels from https://www2.census.gov/programs-surveys/acs/summary_file/2024/table-based-SF/documentation/ACS20245YR_Table_Shells.txt; opened 2026-11-07 | rents are per county in the rents-acs layer (B25031 cells 002 to 006 for 0 to 4 bedrooms, with margins of error); this key names the vintage read |
| `income_rent_limits_year` | 2026 | year of the Florida Housing income and rent limits each parcel takes from the income-limits-fhfc layer | pro_forma | citation (verified) | Florida Housing Finance Corporation 2026 income and rent limits PDF, header "HUD release: 5/1/2026, Effective: 5/1/2026", https://www.floridahousing.org/docs/default-source/developers-and-property-managers/compliance/limits/florida-housing-rental-programs---2026-income-and-rent-limits-(eff-5-1-2026).pdf?sfvrsn=21bc8923_1; opened 2026-10-04 | limits are per county in the income-limits-fhfc layer; not for public display without Florida Housing written consent |
| `take_up_rate_adu` | 0.0058 (lognormal_bounds p10 0.0048, p90 0.007) | share of feasible units per year | take_up | estimate | evidence/studies.yaml: ca_adu_2016_2025, vancouver_laneway_2009, seattle_adu_2019 | applies to the adu option; p10 and p90 are the lowest and highest implied rate of the verified ADU studies (0.48% to 0.70% of eligible lots per year, measured per lot, applied here to feasible units); edit p10 and p90; value is the deterministic-pass figure, keep it near sqrt(p10 x p90) |
| `take_up_rate_missing_middle` | 0.00055 (lognormal_bounds p10 0.0002, p90 0.0015) | share of feasible units per year | take_up | estimate | evidence/studies.yaml: ca_sb9_2021_2025, edmonton_zbr_2024, portland_rip_2021, minneapolis_2040, houston_lot_size_1998 | applies to the duplex and triplex_fourplex options; p10 and p90 are the lowest and highest implied rate of the verified missing middle studies (0.02% to 0.15% of eligible lots per year, measured per lot, applied here to feasible units); edit p10 and p90; value is the deterministic-pass figure, keep it near sqrt(p10 x p90) |
| `take_up_rate_multifamily` | 0.01 (lognormal_bounds p10 0.0041, p90 0.0245) | share of feasible units per year | take_up | estimate | evidence/studies.yaml: live_local_2023_2026, auckland_implied_rate | applies to the small_apartments and transit_multifamily options; no verified study carries a multifamily rate, so this is the research prior (median 1% of feasible units per year, log sigma 0.7, so p10 and p90 = 0.01 x exp(-/+ 1.2816 x 0.7)); the two cited studies are context, not the source of the numbers; edit p10 and p90; value is the deterministic-pass figure, keep it near sqrt(p10 x p90) |
| `take_up_ramp` | [0.2, 0.5, 0.8, 1.0, 1.0] | share of plateau | take_up | estimate | research-notes/03-evidence-notes.md, Recommended priors | estimate, calibrate in Session 06; the year-5 value extends the 4-step prior |
| `completion_lag_years_adu` | 1 | years | take_up | estimate | none | estimate, calibrate in Session 06 |
| `completion_lag_years_missing_middle` | 2 | years | take_up | estimate | none | estimate, calibrate in Session 06 |
| `completion_lag_years_multifamily` | 3 | years | take_up | estimate | none | estimate, calibrate in Session 06 |
| `local_veto_probability` | 0.1 (uniform low 0.0, high 0.2) | probability | take_up | estimate | none | estimate, calibrate in Session 06 |
| `demand_ceiling_enabled` | true | switch | take_up | estimate | none | estimate, calibrate in Session 06 |
| `operating_expense_share` | 0.3 | share of effective gross rent, excluding insurance | pro_forma | estimate | Terner Center Housing Policy Simulator operating expense parameter, per project research notes | excluding insurance (TL9, V14b): insurance is its own annual cost (D-1.18); whether Terner's 0.30 includes insurance is NOT FOUND (N7); provisional default, user to review (S04); estimate |
| `wind_insurance_multiplier` | 1.0 (uniform low 0.5, high 1.5) | ratio of the OIR average homeowners premium including wind (per dwelling) | pro_forma | estimate | 06-DESIGN D-1.18: OIR homeowners average premium including wind per dwelling, PROXY for apartments, swept 0.5-1.5x | estimate (V14b): 1.0 is the midpoint of the design's 0.5-1.5 sweep; wind per unit = OIR county average x this multiplier; with no oir-premiums data wind is NOT FOUND and the key moves nothing |
| `vacancy_rate` | 0.05 | share of gross rent | pro_forma | estimate | Terner Center Housing Policy Simulator vacancy parameter, per project research notes | provisional default, user to review (S04); estimate |
| `demolition_cost_per_sqft` | 0 | USD per sqft of existing living area | pro_forma | estimate | Session 04 research B: Alachua and Gainesville demolition cost per sqft NOT FOUND (read 2026-10-10) | provisional default, user to review (S04); NOT FOUND for Alachua, so 0 and every teardown row is flagged demolition cost not included; candidates for the UI setting: 10.50 or 4.26665 USD per sqft, Town of Davie ITB RM-22-64 tabulation 2022 (https://www.davie-fl.gov/DocumentCenter/View/18877), Broward 2022 single bid, not Alachua |
| `parking_cost_surface_per_space` | 6600 | USD per space | pro_forma | estimate | Terner Center Housing Policy Simulator surface parking cost, per project research notes | provisional default, user to review (S04); estimate; used for adu, duplex and triplex_fourplex |
| `parking_cost_structured_per_space` | 35500 | USD per space | pro_forma | estimate | Terner Center Housing Policy Simulator structured parking cost, per project research notes | provisional default, user to review (S04); estimate; used for small_apartments and transit_multifamily |
| `review_cost_discretionary_usd` | 6942 | USD per project | pro_forma | estimate | Gainesville Code of Ordinances Appendix A Schedule of Fees, LAND DEVELOPMENT CODE (2) c. Zoning map change $4,514.50 plus d.3 Rapid plan review $2,427.50, https://library.municode.com/fl/gainesville/codes/code_of_ordinances?nodeId=APXASCFERACH (read 2026-10-10) | provisional default, user to review (S04); derived estimate, the sum of two cited Gainesville fees for a project that is not by right; alternative for the UI setting: Alachua County rezoning, special use permit or special exception $5,900 (Development Services Fee Schedule FY2027, https://growth-management.alachuacounty.us/Development/DevelopmentServicesFeeSchedule); a 50 percent reduction applies in the Gainesville enterprise zone and County NE and SE urban clusters (not modeled); excludes consultant, survey, advertising and impact fees |
| `unit_sqft_adu` | 600 | sqft per unit | pro_forma | citation (verified) | Housing Challenge handbook https://housingchallenge.turnout.rocks/handbook.html (fetched 2026-10-04), Benchmark Policy Scenarios, 1. Accessory Dwelling Units (ADUs): Assume detached and semi-detached ADUs of at least 600 square feet are allowed, and no additional parking is required. | provisional default, user to review (S04); the benchmark minimum size |
| `unit_sqft_multi` | 1000 | sqft per unit | pro_forma | estimate | MBTA Communities compliance model unit size convention, per project research notes | provisional default, user to review (S04); estimate |
| `bedrooms_adu` | 1 | bedrooms per unit | pro_forma | estimate | none | provisional default, user to review (S04); estimate; picks the 1-bedroom rent |
| `bedrooms_multi` | 2 | bedrooms per unit | pro_forma | estimate | none | provisional default, user to review (S04); estimate; picks the 2-bedroom rent |
| `breakeven_multiplier_min` | 0.1 | ratio | pro_forma | estimate | none | provisional default, user to review (S04); estimate; lower clip of the break-even multipliers |
| `breakeven_multiplier_max` | 10 | ratio | pro_forma | estimate | none | provisional default, user to review (S04); estimate; upper clip of the break-even multipliers |
| `base_use_codes_adu` | [1] | DOR land use codes | eligibility | estimate | Florida Department of Revenue 2026 NAL Users Guide, DOR land use codes (000 Vacant Residential, 001 Single Family, 002 Mobile Homes, 008 Multi-family fewer than 10 units), as listed in layers/zoning-proxy/lookup.yaml | provisional default, user to review (S04); estimate; an ADU goes beside a single family house (001); codes are written as numbers, 1 is 001 |
| `base_use_codes_duplex` | [0, 1, 2] | DOR land use codes | eligibility | estimate | Florida Department of Revenue 2026 NAL Users Guide, DOR land use codes (000 Vacant Residential, 001 Single Family, 002 Mobile Homes, 008 Multi-family fewer than 10 units), as listed in layers/zoning-proxy/lookup.yaml | provisional default, user to review (S04); estimate; duplex rebuilds a vacant residential, single family or mobile home lot (000, 001, 002) |
| `base_use_codes_triplex_fourplex` | [0, 1, 2] | DOR land use codes | eligibility | estimate | Florida Department of Revenue 2026 NAL Users Guide, DOR land use codes (000 Vacant Residential, 001 Single Family, 002 Mobile Homes, 008 Multi-family fewer than 10 units), as listed in layers/zoning-proxy/lookup.yaml | provisional default, user to review (S04); estimate; triplex_fourplex rebuilds a vacant residential, single family or mobile home lot (000, 001, 002) |
| `base_use_codes_small_apartments` | [0, 1, 2, 8] | DOR land use codes | eligibility | estimate | Florida Department of Revenue 2026 NAL Users Guide, DOR land use codes (000 Vacant Residential, 001 Single Family, 002 Mobile Homes, 008 Multi-family fewer than 10 units), as listed in layers/zoning-proxy/lookup.yaml | provisional default, user to review (S04); estimate; small_apartments rebuilds a vacant or small residential lot, including multi-family fewer than 10 units (000, 001, 002, 008) |
| `base_use_codes_transit_multifamily` | [0, 1, 2, 8] | DOR land use codes | eligibility | estimate | Florida Department of Revenue 2026 NAL Users Guide, DOR land use codes (000 Vacant Residential, 001 Single Family, 002 Mobile Homes, 008 Multi-family fewer than 10 units), as listed in layers/zoning-proxy/lookup.yaml | provisional default, user to review (S04); estimate; transit_multifamily rebuilds a vacant or small residential lot, including multi-family fewer than 10 units (000, 001, 002, 008) |
| `base_use_codes_townhouse` | [0, 1, 2] | DOR land use codes | eligibility | estimate | Florida Department of Revenue 2026 NAL Users Guide, DOR land use codes (000 Vacant Residential, 001 Single Family, 002 Mobile Homes), as listed in layers/zoning-proxy/lookup.yaml | provisional default, user to review (V13); estimate; townhouse rebuilds a vacant residential, single family or mobile home lot (000, 001, 002), the duplex list; team lead to review |
| `base_use_codes_single_family_detached` | [0] | DOR land use codes | eligibility | estimate | Florida Department of Revenue 2026 NAL Users Guide, DOR land use codes (000 Vacant Residential), as listed in layers/zoning-proxy/lookup.yaml | provisional default, user to review (V11e); V11e WP2b (lead decision "V11e WP2b answers" 2026-11-15); estimate; a new detached house on vacant residential land (000) only; rebuilds on built lots wait for a cited teardown rule |
| `vacant_use_codes` | [0] | DOR land use codes | eligibility | estimate | Florida Department of Revenue 2026 NAL Users Guide, DOR land use codes (000 Vacant Residential, 001 Single Family, 002 Mobile Homes, 008 Multi-family fewer than 10 units), as listed in layers/zoning-proxy/lookup.yaml | provisional default, user to review (S04); estimate; a NULL living area on these codes means no dwelling (0 sqft), not a missing input; in Alachua the NAL living area is NULL on 8,279 of 8,286 code 000 parcels (S04 count) |
| `residential_use_codes` | [0, 1, 2, 4, 5, 6, 7, 8, 9] | DOR land use codes | eligibility | citation (verified) | Florida Department of Revenue, Property Tax Oversight, 2026 User's Guide: Department Property Tax Data Files (2026_NAL_SDF_NAP_Users_Guide.pdf, dated 2026-07-24), Field 8 DOR_UC, land use code table, heading Residential, printed p.5 (PDF p.8), https://floridarevenue.com/property/dataportal/Documents/PTO%20Data%20Portal/User%20Guides/2026%20Users%20guide%20and%20quick%20reference/2026_NAL_SDF_NAP_Users_Guide.pdf; opened 2026-11-16 | denominator of the per-1,000 residential parcel map rate (ARCH-20, V29 AR9, lead decision 2026-11-16, team lead may override); every code under the FDOR Residential heading (000 to 009 except 003, multi-family 10 units or more, which the guide lists under Commercial) |
| `min_units_duplex` | 2 | units per lot | eligibility | estimate | Census Bureau Building Permits Survey structure classes (1 unit, 2 units, 3 and 4 units, 5 units or more), per project research notes | provisional default, user to review (S04); estimate; fewest units that make duplex |
| `min_units_triplex_fourplex` | 3 | units per lot | eligibility | estimate | Census Bureau Building Permits Survey structure classes (1 unit, 2 units, 3 and 4 units, 5 units or more), per project research notes | provisional default, user to review (S04); estimate; fewest units that make triplex_fourplex |
| `min_units_small_apartments` | 5 | units per lot | eligibility | estimate | Census Bureau Building Permits Survey structure classes (1 unit, 2 units, 3 and 4 units, 5 units or more), per project research notes | provisional default, user to review (S04); estimate; fewest units that make small_apartments |
| `min_units_transit_multifamily` | 5 | units per lot | eligibility | estimate | Census Bureau Building Permits Survey structure classes (1 unit, 2 units, 3 and 4 units, 5 units or more), per project research notes | provisional default, user to review (S04); estimate; fewest units that make transit_multifamily |
| `min_units_townhouse` | 2 | units per lot | eligibility | estimate | Census BPS definitions https://www.census.gov/construction/bps/definitions.html (opened 2026-11-08): townhouses separated by a ground-to-roof wall are 1-unit | provisional default, user to review (V13); estimate; fewest units that make a townhouse row: 2 attached units (one unit alone is a detached house); team lead to review |
| `min_units_single_family_detached` | 1 | units per lot | eligibility | estimate | Census BPS definitions https://www.census.gov/construction/bps/definitions.html (opened 2026-11-08): a single-family detached house is 1-unit | provisional default, user to review (V11e); V11e WP2b (lead decision "V11e WP2b answers" 2026-11-15); estimate; one detached house |
| `max_units_duplex` | 2 | units per lot | envelope | estimate | Census Bureau Building Permits Survey structure classes (1 unit, 2 units, 3 and 4 units, 5 units or more), per project research notes | provisional default, user to review (S04); estimate; most units of duplex: Census class 2 units |
| `max_units_triplex_fourplex` | 4 | units per lot | envelope | estimate | Census Bureau Building Permits Survey structure classes (1 unit, 2 units, 3 and 4 units, 5 units or more), per project research notes | provisional default, user to review (S04); estimate; most units of triplex_fourplex: Census class 3 and 4 units |
| `max_units_small_apartments` | 9 | units per lot | envelope | estimate | Census Bureau Building Permits Survey structure classes (1 unit, 2 units, 3 and 4 units, 5 units or more), per project research notes | provisional default, user to review (S04); estimate; most units of small_apartments: DOR use code 008 is multi-family fewer than 10 units; ACS structure class 5 to 9 |
| `max_units_transit_multifamily` | 0 | units per lot | envelope | estimate | none | provisional default, user to review (S04); estimate; most units of transit_multifamily: 0 means no option maximum (unit caps, density and volume still apply) |
| `max_units_townhouse` | 0 | units per lot | envelope | estimate | none | provisional default, user to review (V13); estimate; most units of townhouse: 0 means no option maximum (unit caps, density and volume still apply); team lead to review |
| `max_units_single_family_detached` | 1 | units per lot | envelope | estimate | Census BPS definitions https://www.census.gov/construction/bps/definitions.html (opened 2026-11-08): a single-family detached house is 1-unit | provisional default, user to review (V11e); V11e WP2b (lead decision "V11e WP2b answers" 2026-11-15); estimate; one detached house per lot |
| `coverage_not_found` | 1.0 | share of lot area | envelope | estimate | none | provisional default, user to review (S04); estimate; lot coverage used where the baseline or rule lot coverage is NOT FOUND (1.0 is the whole lot) |
| `stories_not_found` | 1 | stories | envelope | estimate | none | provisional default, user to review (S04); estimate; story limit used where the baseline or rule height is NOT FOUND (the lowest building) |
| `existing_stories` | 1 | stories | envelope | estimate | none | provisional default, user to review (S04); estimate; stories of the existing house, turning its living area into a footprint for the ADU fit test |
| `adu_per_lot` | 1 | ADUs per lot | envelope | estimate | none | provisional default, user to review (S04); estimate; ADUs that one lot holds when an ADU fits |
| `parking_not_found` | 0 | parking spaces per unit | pro_forma | estimate | none | provisional default, user to review (S04); estimate; spaces per unit where the parking minimum has no value (no rule and NOT FOUND baseline) |
| `structured_parking_adu` | false | switch | pro_forma | estimate | none | provisional default, user to review (S04); estimate; true prices adu parking at parking_cost_structured_per_space, false at parking_cost_surface_per_space (surface for the small options, structured for 5 units or more) |
| `structured_parking_duplex` | false | switch | pro_forma | estimate | none | provisional default, user to review (S04); estimate; true prices duplex parking at parking_cost_structured_per_space, false at parking_cost_surface_per_space (surface for the small options, structured for 5 units or more) |
| `structured_parking_triplex_fourplex` | false | switch | pro_forma | estimate | none | provisional default, user to review (S04); estimate; true prices triplex_fourplex parking at parking_cost_structured_per_space, false at parking_cost_surface_per_space (surface for the small options, structured for 5 units or more) |
| `structured_parking_small_apartments` | true | switch | pro_forma | estimate | none | provisional default, user to review (S04); estimate; true prices small_apartments parking at parking_cost_structured_per_space, false at parking_cost_surface_per_space (surface for the small options, structured for 5 units or more) |
| `structured_parking_transit_multifamily` | true | switch | pro_forma | estimate | none | provisional default, user to review (S04); estimate; true prices transit_multifamily parking at parking_cost_structured_per_space, false at parking_cost_surface_per_space (surface for the small options, structured for 5 units or more) |
| `structured_parking_townhouse` | false | switch | pro_forma | estimate | none | provisional default, user to review (V13); estimate; townhouse parking is priced at parking_cost_surface_per_space (false), as the small options; team lead to review |
| `structured_parking_single_family_detached` | false | switch | pro_forma | estimate | none | provisional default, user to review (V11e); V11e WP2b (lead decision "V11e WP2b answers" 2026-11-15); estimate; a detached house's parking is priced at parking_cost_surface_per_space (false), as the townhouse |
| `not_found_as_missing_input` | true | switch | eligibility | estimate | none | lead recommendation approved by user 2026-10-10; set false to use the *_not_found fallbacks; provisional default, user to review (S04) |
| `histogram_bins` | 200 | bins per axis | take_up | estimate | none | provisional default, user to review (S05); change in the UI settings; log-spaced bins per axis of the break-even cost and rent histograms over [breakeven_multiplier_min, breakeven_multiplier_max]; 1.0 is always an exact edge |
| `option_choice_max_surplus` | true | switch | take_up | estimate | none | provisional default, user to review (S05); change in the UI settings; true counts each parcel once under the option with the largest surplus at defaults, residual minus the pro forma threshold (0 for an ADU, just value plus any demolition otherwise; ties to fewer units), false under the option with the most units |
| `simulation_draws` | 1000 | draws | take_up | estimate | none | provisional default, user to review (S05); change in the UI settings; number of Sobol draws per run (the CLI flag --draws overrides it); 1000 is not a power of two, so the engine draws 1024 and keeps the first 1000 |
| `simulation_draws_max` | 100000 | draws | take_up | estimate | none | provisional default, user to review (S05); change in the UI settings; the most draws a run may ask for (the --draws flag, simulation_draws, or a manifest given to reproduce); a larger count is refused before anything runs, so a crafted manifest cannot exhaust memory |
| `simulation_seed` | 42 | seed | take_up | estimate | none | provisional default, user to review (S05); change in the UI settings; seed of the scrambled Sobol draws (the CLI flag --seed overrides it); the same seed and inputs give the same results |
| `veto_expected_value` | true | switch | take_up | estimate | none | provisional default, user to review (S05); change in the UI settings; true applies the local veto as an expected reduction, permits x (1 - local_veto_probability) per county per draw; false (a yes or no veto draw per county) is reserved and refused until built |
| `no_estimate_county_share` | 0.5 | share of in-scope parcels | take_up | estimate | none | provisional default, user to review (S05); change in the UI settings; a county shows no estimate (its reason instead of numbers, and it is left out of the state totals) when at least this share of its in-scope parcels have the status no_estimate under the bill, such as Monroe under the critical state concern exemption; must lie above 0 and at most 1 |
| `simulation_horizon_years` | 5 | years | take_up | estimate | none | provisional default, user to review (S05); change in the UI settings; years of take-up a simulation run covers (the run manifest allows 5 or 10); lead ruling 7 runs five years, the ten-year horizon is optional and not tested yet |
| `simulation_counties_per_chunk` | 4 | counties per chunk | take_up | estimate | none | provisional default, user to review (S05); change in the UI settings; counties a simulation run reads and runs at once (the CLI flag --chunk overrides it); results do not depend on it, only memory and time do; Session 05 WP6 measures it on the Alachua sample |
| `backtest_first_year` | 2015 | calendar year | take_up | estimate | none | provisional default, user to review (S06); window of the Census permits backtest: first year whose observed permits (permits-bps layer) are averaged against the engine's today-side annual permits; a whole year, at most backtest_last_year |
| `backtest_last_year` | 2025 | calendar year | take_up | estimate | none | provisional default, user to review (S06); window of the Census permits backtest: last year whose observed permits are averaged; a whole year, at least backtest_first_year; 2025 is the latest annual county file in the permits-bps layer |
| `partial_state_excluded_parcel_share` | 0.05 | share of the run's residential parcels | take_up | estimate | none | estimate (06-DESIGN D-2.6: if excluded parcels > 5% of the state, design choice, estimate); a state result is stamped partial when the counties left out of the run's one county set hold more than this share of its residential parcels; must lie above 0 and at most 1; the engine planted 0.05 before this key (b2p.aggregate.partial_share) |
| `demand_limited_binding_share` | 0.5 | share of draws | take_up | estimate | none | estimate (design choice, no published source; team lead decision 2026-11-22); read by 2.x runs only (a 1.x run ignores it): a 2.x state headline is demand-limited when the BEBR demand ceiling binds in at least this share of draws; must lie above 0 and at most 1; the engine planted 0.5 before this key (b2p.aggregate.demand_limited_share) |
<!-- make docs: assumption-keys end -->

## 9. Provisional defaults (provisional default, user to review)

Every value below is explained for housing-policy experts, with the question to ask
them and where to change it, in [`docs/defaults-review.md`](defaults-review.md).
The user said "use default for now" (2026-10-10). Each value below is a provisional
default, user to review; each is a key in `assumptions/fl-2026q3.yaml` whose note names
it a provisional default and the session that set it (S04, S05, V11e, V13) and may be changed there or in the UI
settings panel, never in engine code. The engine fails loudly when one is missing.
Session V13 removed `adu_fee_per_unit_usd` (the handbook $50,000 charged to every
ADU): an ADU's fee is now its impact-fee known_sum, which no Alachua row gives for the
adu housing type, so every ADU fee is flagged incomplete (`fee_complete` false).

<!-- make docs: provisional-defaults begin (generated from code by tools/make_docs.py; run make docs, do not edit) -->
| key | value | step | source kind | status |
|---|---|---|---|---|
| `operating_expense_share` | 0.3 | pro_forma | estimate | excluding insurance (TL9, V14b): insurance is its own annual cost (D-1.18); whether Terner's 0.30 includes insurance is NOT FOUND (N7); provisional default, user to review (S04); estimate |
| `vacancy_rate` | 0.05 | pro_forma | estimate | provisional default, user to review (S04); estimate |
| `demolition_cost_per_sqft` | 0 | pro_forma | estimate | provisional default, user to review (S04); NOT FOUND for Alachua, so 0 and every teardown row is flagged demolition cost not included; candidates for the UI setting: 10.50 or 4.26665 USD per sqft, Town of Davie ITB RM-22-64 tabulation 2022 (https://www.davie-fl.gov/DocumentCenter/View/18877), Broward 2022 single bid, not Alachua |
| `parking_cost_surface_per_space` | 6600 | pro_forma | estimate | provisional default, user to review (S04); estimate; used for adu, duplex and triplex_fourplex |
| `parking_cost_structured_per_space` | 35500 | pro_forma | estimate | provisional default, user to review (S04); estimate; used for small_apartments and transit_multifamily |
| `review_cost_discretionary_usd` | 6942 | pro_forma | estimate | provisional default, user to review (S04); derived estimate, the sum of two cited Gainesville fees for a project that is not by right; alternative for the UI setting: Alachua County rezoning, special use permit or special exception $5,900 (Development Services Fee Schedule FY2027, https://growth-management.alachuacounty.us/Development/DevelopmentServicesFeeSchedule); a 50 percent reduction applies in the Gainesville enterprise zone and County NE and SE urban clusters (not modeled); excludes consultant, survey, advertising and impact fees |
| `unit_sqft_adu` | 600 | pro_forma | citation (verified) | provisional default, user to review (S04); the benchmark minimum size |
| `unit_sqft_multi` | 1000 | pro_forma | estimate | provisional default, user to review (S04); estimate |
| `bedrooms_adu` | 1 | pro_forma | estimate | provisional default, user to review (S04); estimate; picks the 1-bedroom rent |
| `bedrooms_multi` | 2 | pro_forma | estimate | provisional default, user to review (S04); estimate; picks the 2-bedroom rent |
| `breakeven_multiplier_min` | 0.1 | pro_forma | estimate | provisional default, user to review (S04); estimate; lower clip of the break-even multipliers |
| `breakeven_multiplier_max` | 10 | pro_forma | estimate | provisional default, user to review (S04); estimate; upper clip of the break-even multipliers |
| `base_use_codes_adu` | [1] | eligibility | estimate | provisional default, user to review (S04); estimate; an ADU goes beside a single family house (001); codes are written as numbers, 1 is 001 |
| `base_use_codes_duplex` | [0, 1, 2] | eligibility | estimate | provisional default, user to review (S04); estimate; duplex rebuilds a vacant residential, single family or mobile home lot (000, 001, 002) |
| `base_use_codes_triplex_fourplex` | [0, 1, 2] | eligibility | estimate | provisional default, user to review (S04); estimate; triplex_fourplex rebuilds a vacant residential, single family or mobile home lot (000, 001, 002) |
| `base_use_codes_small_apartments` | [0, 1, 2, 8] | eligibility | estimate | provisional default, user to review (S04); estimate; small_apartments rebuilds a vacant or small residential lot, including multi-family fewer than 10 units (000, 001, 002, 008) |
| `base_use_codes_transit_multifamily` | [0, 1, 2, 8] | eligibility | estimate | provisional default, user to review (S04); estimate; transit_multifamily rebuilds a vacant or small residential lot, including multi-family fewer than 10 units (000, 001, 002, 008) |
| `base_use_codes_townhouse` | [0, 1, 2] | eligibility | estimate | provisional default, user to review (V13); estimate; townhouse rebuilds a vacant residential, single family or mobile home lot (000, 001, 002), the duplex list; team lead to review |
| `base_use_codes_single_family_detached` | [0] | eligibility | estimate | provisional default, user to review (V11e); V11e WP2b (lead decision "V11e WP2b answers" 2026-11-15); estimate; a new detached house on vacant residential land (000) only; rebuilds on built lots wait for a cited teardown rule |
| `vacant_use_codes` | [0] | eligibility | estimate | provisional default, user to review (S04); estimate; a NULL living area on these codes means no dwelling (0 sqft), not a missing input; in Alachua the NAL living area is NULL on 8,279 of 8,286 code 000 parcels (S04 count) |
| `min_units_duplex` | 2 | eligibility | estimate | provisional default, user to review (S04); estimate; fewest units that make duplex |
| `min_units_triplex_fourplex` | 3 | eligibility | estimate | provisional default, user to review (S04); estimate; fewest units that make triplex_fourplex |
| `min_units_small_apartments` | 5 | eligibility | estimate | provisional default, user to review (S04); estimate; fewest units that make small_apartments |
| `min_units_transit_multifamily` | 5 | eligibility | estimate | provisional default, user to review (S04); estimate; fewest units that make transit_multifamily |
| `min_units_townhouse` | 2 | eligibility | estimate | provisional default, user to review (V13); estimate; fewest units that make a townhouse row: 2 attached units (one unit alone is a detached house); team lead to review |
| `min_units_single_family_detached` | 1 | eligibility | estimate | provisional default, user to review (V11e); V11e WP2b (lead decision "V11e WP2b answers" 2026-11-15); estimate; one detached house |
| `max_units_duplex` | 2 | envelope | estimate | provisional default, user to review (S04); estimate; most units of duplex: Census class 2 units |
| `max_units_triplex_fourplex` | 4 | envelope | estimate | provisional default, user to review (S04); estimate; most units of triplex_fourplex: Census class 3 and 4 units |
| `max_units_small_apartments` | 9 | envelope | estimate | provisional default, user to review (S04); estimate; most units of small_apartments: DOR use code 008 is multi-family fewer than 10 units; ACS structure class 5 to 9 |
| `max_units_transit_multifamily` | 0 | envelope | estimate | provisional default, user to review (S04); estimate; most units of transit_multifamily: 0 means no option maximum (unit caps, density and volume still apply) |
| `max_units_townhouse` | 0 | envelope | estimate | provisional default, user to review (V13); estimate; most units of townhouse: 0 means no option maximum (unit caps, density and volume still apply); team lead to review |
| `max_units_single_family_detached` | 1 | envelope | estimate | provisional default, user to review (V11e); V11e WP2b (lead decision "V11e WP2b answers" 2026-11-15); estimate; one detached house per lot |
| `coverage_not_found` | 1.0 | envelope | estimate | provisional default, user to review (S04); estimate; lot coverage used where the baseline or rule lot coverage is NOT FOUND (1.0 is the whole lot) |
| `stories_not_found` | 1 | envelope | estimate | provisional default, user to review (S04); estimate; story limit used where the baseline or rule height is NOT FOUND (the lowest building) |
| `existing_stories` | 1 | envelope | estimate | provisional default, user to review (S04); estimate; stories of the existing house, turning its living area into a footprint for the ADU fit test |
| `adu_per_lot` | 1 | envelope | estimate | provisional default, user to review (S04); estimate; ADUs that one lot holds when an ADU fits |
| `parking_not_found` | 0 | pro_forma | estimate | provisional default, user to review (S04); estimate; spaces per unit where the parking minimum has no value (no rule and NOT FOUND baseline) |
| `structured_parking_adu` | false | pro_forma | estimate | provisional default, user to review (S04); estimate; true prices adu parking at parking_cost_structured_per_space, false at parking_cost_surface_per_space (surface for the small options, structured for 5 units or more) |
| `structured_parking_duplex` | false | pro_forma | estimate | provisional default, user to review (S04); estimate; true prices duplex parking at parking_cost_structured_per_space, false at parking_cost_surface_per_space (surface for the small options, structured for 5 units or more) |
| `structured_parking_triplex_fourplex` | false | pro_forma | estimate | provisional default, user to review (S04); estimate; true prices triplex_fourplex parking at parking_cost_structured_per_space, false at parking_cost_surface_per_space (surface for the small options, structured for 5 units or more) |
| `structured_parking_small_apartments` | true | pro_forma | estimate | provisional default, user to review (S04); estimate; true prices small_apartments parking at parking_cost_structured_per_space, false at parking_cost_surface_per_space (surface for the small options, structured for 5 units or more) |
| `structured_parking_transit_multifamily` | true | pro_forma | estimate | provisional default, user to review (S04); estimate; true prices transit_multifamily parking at parking_cost_structured_per_space, false at parking_cost_surface_per_space (surface for the small options, structured for 5 units or more) |
| `structured_parking_townhouse` | false | pro_forma | estimate | provisional default, user to review (V13); estimate; townhouse parking is priced at parking_cost_surface_per_space (false), as the small options; team lead to review |
| `structured_parking_single_family_detached` | false | pro_forma | estimate | provisional default, user to review (V11e); V11e WP2b (lead decision "V11e WP2b answers" 2026-11-15); estimate; a detached house's parking is priced at parking_cost_surface_per_space (false), as the townhouse |
| `not_found_as_missing_input` | true | eligibility | estimate | lead recommendation approved by user 2026-10-10; set false to use the *_not_found fallbacks; provisional default, user to review (S04) |
| `histogram_bins` | 200 | take_up | estimate | provisional default, user to review (S05); change in the UI settings; log-spaced bins per axis of the break-even cost and rent histograms over [breakeven_multiplier_min, breakeven_multiplier_max]; 1.0 is always an exact edge |
| `option_choice_max_surplus` | true | take_up | estimate | provisional default, user to review (S05); change in the UI settings; true counts each parcel once under the option with the largest surplus at defaults, residual minus the pro forma threshold (0 for an ADU, just value plus any demolition otherwise; ties to fewer units), false under the option with the most units |
| `simulation_draws` | 1000 | take_up | estimate | provisional default, user to review (S05); change in the UI settings; number of Sobol draws per run (the CLI flag --draws overrides it); 1000 is not a power of two, so the engine draws 1024 and keeps the first 1000 |
| `simulation_draws_max` | 100000 | take_up | estimate | provisional default, user to review (S05); change in the UI settings; the most draws a run may ask for (the --draws flag, simulation_draws, or a manifest given to reproduce); a larger count is refused before anything runs, so a crafted manifest cannot exhaust memory |
| `simulation_seed` | 42 | take_up | estimate | provisional default, user to review (S05); change in the UI settings; seed of the scrambled Sobol draws (the CLI flag --seed overrides it); the same seed and inputs give the same results |
| `veto_expected_value` | true | take_up | estimate | provisional default, user to review (S05); change in the UI settings; true applies the local veto as an expected reduction, permits x (1 - local_veto_probability) per county per draw; false (a yes or no veto draw per county) is reserved and refused until built |
| `no_estimate_county_share` | 0.5 | take_up | estimate | provisional default, user to review (S05); change in the UI settings; a county shows no estimate (its reason instead of numbers, and it is left out of the state totals) when at least this share of its in-scope parcels have the status no_estimate under the bill, such as Monroe under the critical state concern exemption; must lie above 0 and at most 1 |
| `simulation_horizon_years` | 5 | take_up | estimate | provisional default, user to review (S05); change in the UI settings; years of take-up a simulation run covers (the run manifest allows 5 or 10); lead ruling 7 runs five years, the ten-year horizon is optional and not tested yet |
| `simulation_counties_per_chunk` | 4 | take_up | estimate | provisional default, user to review (S05); change in the UI settings; counties a simulation run reads and runs at once (the CLI flag --chunk overrides it); results do not depend on it, only memory and time do; Session 05 WP6 measures it on the Alachua sample |
| `backtest_first_year` | 2015 | take_up | estimate | provisional default, user to review (S06); window of the Census permits backtest: first year whose observed permits (permits-bps layer) are averaged against the engine's today-side annual permits; a whole year, at most backtest_last_year |
| `backtest_last_year` | 2025 | take_up | estimate | provisional default, user to review (S06); window of the Census permits backtest: last year whose observed permits are averaged; a whole year, at least backtest_first_year; 2025 is the latest annual county file in the permits-bps layer |
<!-- make docs: provisional-defaults end -->

Baseline zoning values (`assumptions/baseline-zoning.yaml` 2.0.0, read 2026-11-07, one
row per jurisdiction and class, D-1.40) marked `estimate` or `derived` are also provisional
defaults, user to review; each
value's URL and quote are in the YAML. NOT FOUND makes an option that needs the value a
missing input (switch `not_found_as_missing_input` true, section 3); with the switch
false the option is `not_allowed` (unit cap, ADU allowed) or takes the settings
fallback above (coverage, stories, parking).

The table below is the Session 04 per-class example of version 1.0.0 (historical: one district
per class, the one with the most verified Alachua parcels); version 2.0.0 holds every
jurisdiction's own row per class, with its URL and quote in the YAML.

| class | district (jurisdiction, parcels) | max_units_by_right | min_lot_per_unit_sqft | lot_coverage_max | height_max_stories | parking_min_per_unit | adu_allowed | adu_by_right | approval_by_right |
|---|---|---|---|---|---|---|---|---|---|
| single_family | 0103SF (City of Gainesville, 18,686) | 1 (citation) | 3,630 (derived) | 0.5 (estimate) | 3 (citation) | 0 (citation) | true (citation) | true (citation) | true (citation) |
| two_family | 0103RC (City of Gainesville, 1,000) | 2 (citation) | 3,630 (derived) | 0.5 (estimate) | 3 (citation) | 0 (citation) | true (citation) | true (citation) | true (citation) |
| multifamily | 0103RMF8 (City of Gainesville, 2,469) | none (citation) | 2,178 (derived) | 0.5 (estimate) | 3 (citation) | 0 (citation) | true (citation) | true (citation) | true (citation) |
| mixed | 0103U9 (City of Gainesville, 1,541) | none (citation) | 435.6 (derived) | NOT FOUND | 6 (citation) | 0 (citation) | true (citation) | true (citation) | true (citation) |
| commercial | 0101CI (City of Alachua, 247) | none (citation) | 2,904 (derived) | 1 (derived) | NOT FOUND | 1.5 (citation) | false (citation) | false (citation) | true (citation) |
| agricultural | 0100A (Alachua County (unincorporated), 19,319) | 1 (citation) | 217,800 (derived) | 0.2 (citation) | NOT FOUND | 2 (citation) | true (citation) | true (citation) | true (citation) |
| industrial | 0103I1 (City of Gainesville, 446) | 0 (citation) | NOT FOUND | NOT FOUND | 5 (citation) | NOT FOUND | false (citation) | false (citation) | false (citation) |
| other | 0100PD (Alachua County (unincorporated), 13,165) | NOT FOUND | NOT FOUND | NOT FOUND | NOT FOUND | 2 (citation) | NOT FOUND | NOT FOUND | NOT FOUND |

## 10. Deviations from master plan section 4

Session 04 wrote this table against the retired master plan (history). Rows that later
sessions changed say so in place (V20-docaudit, 2026-11-22).

| section 4 says | the engine does | reason |
|---|---|---|
| Pro forma value uses "taxes" | taxes enter as millage on value: the cap rate becomes `cap_rate + total_millage / 1000 x j`, j = just / market value (A1-5a row 5, V14a; 1 where not known) | a property tax proportional to value capitalizes exactly that way; no separate tax line can double count it |
| Value uses "insurance when connected" | since V14b (D-1.18): NFIP flood and OIR wind insurance per unit, an annual operating cost off the NOI (section 5); a NOT FOUND part leaves the option not computed (V20-overlap) | Session 04 had no insurance layer and wrote 0 with source `none`; the line was kept for the layer that now fills it |
| Default set includes interest rate | since V14b (D-1.17): `interest_rate` sets the construction-loan carry, with `loan_to_cost` and the loan closing taxes (section 5) | Session 04's pro forma had no financing term; V14b added it as the cited carry method |
| Cost from hard cost, soft share, fees and parking | adds `R`, the discretionary review cost, where the path is not by right | the bills and benchmarks change by-right approval; without a cost for review, the by-right rules would change nothing in the numbers |
| Threshold is existing value plus demolition for teardowns | V13 D-1.16: acquisition (just value x the SDF sale / just ratio, NOT FOUND, so just value) plus the deed stamp tax (s.201.02(1)(a), 70 cents per $100) plus demolition; demolition is 0 USD per sqft and every teardown row is flagged `demolition cost not included` | no Alachua or Gainesville demolition cost per sqft was found (NOT FOUND, research B, 2026-10-10); the threshold is the just value until the user sets a value |
| Break-even cost and rent multipliers stored | both clipped to [0.1, 10] with a flag; the cost multiplier scales hard and soft cost only | an unclipped multiplier is inf over a zero denominator; fees, parking and review are policy values a bill changes, not construction cost |
| Eligibility tests exemptions for critical state concern, historic and flood zones | critical state concern and flood zone apply; `exempt_historic` is a registry field the engine accepts but does not apply | there is no historic district layer; historic parcels are counted as eligible (limitation) |
| Envelope from lot size, coverage, stories and minimum lot per unit | also the per-lot unit caps, maximum density, transit density bonus near a stop and an option unit range (`min_units_*`, `max_units_*`); an ADU fits by footprint | the registry fields a rules file sets (caps, density) must change the units, and an option such as triplex_fourplex has a unit range by definition |
| Run manifest with draws, seed, horizon, layer snapshots | the deterministic `run.json` keeps its own shape; the Session 05 simulation run writes `manifest.json` as the run manifest, with input and output hashes added (section 16) | Session 04 is deterministic; a RunManifest needs draws above 0 (ledger ruling) |
| Parcel results with probability of profit | not written | probability of profit needs the Session 05 draws |
| Baseline is local zoning | since D-1.40: one row per jurisdiction and class (baseline-zoning.yaml 2.0.0) | Session 04 used one district per class; per-jurisdiction rows replaced it |
| Pro forma rent | ACS 5-year median gross rent per parcel's county (rents-acs layer, B25031 by bedrooms set by `bedrooms_adu` and `bedrooms_multi`, B25111 for the new-build premium) | HUD Fair Market Rent (rents-hud) is retired (A2, `test_rents_acs_retires_hud`) |
| Parcel results per option | today columns other than allowed, status, units and feasible are in `today.parquet`, row for row, not repeated in every scenario file | today is the same for every scenario; writing it once saves four repeated copies of the today columns per run of five scenarios (section 11) |

## 11. Performance (Alachua, 107,934 parcels, five benchmarks)

> Historical record, not current (stale-number audit 2026-11-22): measured 2026-10-11 with the 1.x engine on the pre-outage parcels (FGIO .gdb copy dated 2025-12-30, 107,934 parcels). Not rerun on the current data (FGIO snapshot 2026-11-16, 108,938 parcels). The current real 2.x run is in section 25.

The parcels view is read once (29 columns, Arrow). Every step is numpy or Arrow
vector arithmetic over whole columns; text columns are built once per distinct value.
Today is computed once. Today and the scenarios run in worker threads, four scenarios at once (numpy,
Arrow and Parquet encoding release the GIL); the break-even multipliers are closed form. Parquet
is written by pyarrow with zstd, no column statistics (one row group per file, so they
could prune nothing) and no dictionary attempt on float columns; text columns and
parcel ids are dictionary columns. Measured timings are in the Session 04 task 5
report; the 60 s limit is a ceiling. The NOT FOUND check (Session 04 follow-up) adds
vector work per side (bit masks shared by the options that read the same fields); it
was paid for by building empty text arrays with `np.empty` and `fill` (about 5 times
faster than `np.full` for object arrays), so eligibility is no slower than before.

Simulation runs (Session 05 WP6, Alachua sample; statewide deferred by user decision).
Counties run in chunks of `simulation_counties_per_chunk` (section 16): each chunk is
one deterministic run and one set of histograms, merged by adding histograms and funnel
counts, so only one chunk's parcel arrays are in memory at a time and a statewide run
needs no code change. The chunk size changes memory and time, never the results: a test
runs synthetic counties 11 and 12 one per chunk and both in one chunk and gets the same
bytes in `state.json`, `counties.json` and `funnel.json`. Measured on 2026-10-11 on this
machine (Apple silicon laptop), Alachua sample, 107,934 parcels, five benchmarks, 1,000
draws, one chunk:

| Measure | Value |
|---|---|
| `make run` wall time, three runs (`/usr/bin/time -l`) | 3.30 s, 2.81 s, 2.78 s |
| Peak memory (maximum resident set size), same three runs | 1.91 GB, 1.73 GB, 1.69 GB |
| Inside the run (`run.log`): deterministic run and histograms | 1.98 s, 1.74 s, 1.78 s |
| Inside the run: draws and simulation | 0.042 s, 0.038 s, 0.032 s |
| Inside the run: aggregation and tornado | 0.055 s, 0.047 s, 0.046 s |
| Inside the run: write results | 0.001 s to 0.002 s |
| Inside the run: total | 2.19 s, 1.94 s, 1.96 s |
| `b2p run deterministic --counties 11` alone: wall, peak memory | 2.54 s, 1.94 GB |
| `make reproduce` (seed 7 run): wall, peak memory | 2.93 s, 1.68 GB; matches |

Re-measured after the Session 05 final fix (exact feasibility from break-even atoms,
option by surplus; 2026-10-11, same machine and run): `make run` wall 3.67 s (first,
cold), 2.64 s, 2.64 s (before the fix, same session: 4.40 s cold, 2.76 s); peak memory
1.84, 1.61, 1.65 GB (before: 1.94, 1.82 GB); inside the run, deterministic run and
histograms 2.01, 1.65, 1.67 s, draws and simulation 0.021, 0.019, 0.019 s (before
0.033 s), aggregation and tornado 0.009, 0.008, 0.009 s (before 0.044 s); `make
reproduce` 3.16 s wall, 1.97 GB, matches.

The peak memory is the deterministic step's (the Session 04 run alone peaks at about the
same size); the draws, simulation and aggregation work on the histograms and add no
measurable memory or time. The three seed 42 runs gave identical SHA-256 for the three
results files. Results at defaults (Alachua sample, permits authorized over five years):

| Scenario | Seed 42: median, p10, p90 | Seed 7: median, p10, p90 |
|---|---|---|
| adu-benchmark | 0, 0, 0.0071 | 0, 0, 0.039 |
| fees-benchmark | 0, 0, 200.7 | 0, 0, 191.4 |
| missing-middle-benchmark | 0, 0, 0 | 0, 0, 0 |
| parking-benchmark | 0, 0, 0.0071 | 0, 0, 0.039 |
| transit-benchmark | 0, 0, 0 | 0, 0, 0 |

These are the values after the final fix (exact feasibility). With feasibility read at
bin centers before it, the same runs gave 0.019 and 0.070 (adu and parking) and 192.7
and 195.1 (fees); the option choice by surplus changed no Alachua parcel's option.

Every median is 0 because no parcel is feasible at default multipliers (Session 04);
the upper ends come from draws where costs fall or rents rise. These are estimates from
provisional defaults, not forecasts.

## 12. Break-even histograms (Session 05)

> Historical record, not current (stale-number audit 2026-11-22): measured 2026-10-11 with the 1.x engine on the pre-outage parcels (FGIO .gdb copy dated 2025-12-30, 107,934 parcels). Not rerun on the current data (FGIO snapshot 2026-11-16, 108,938 parcels). The current real 2.x run is in section 25.

The simulation never reads parcels. `engine/b2p/histograms.py` (`build`) reads one
deterministic run folder once and condenses it into per-stratum histograms; every draw
afterwards works on those.

- One option per parcel and side. Among the options that are allowed and have units
  that fit (units above 0), a computed option beats one that is not computed (no
  multipliers); then, with `option_choice_max_surplus` true, the largest surplus at
  default assumptions wins and a tie goes to fewer units; with it false, the most
  units win and a tie goes to the larger surplus. A full tie keeps the earlier option
  in the order adu, duplex, triplex_fourplex, small_apartments, transit_multifamily,
  townhouse, single_family_detached.
  This stops one lot from counting under ADU and duplex at once. Surplus is the
  Session 04 `residual` (value minus cost times one plus margin) minus its `threshold`
  as `proforma.py` defines it: 0 for an ADU, the acquisition floor of section 5 for
  a unit option (lead ruling R10b, final fix; V13 D-1.16). Raw residual would
  favor a larger building whose residual is larger but stays below its threshold over
  an ADU that is feasible. On the Alachua sample the switch from residual to surplus
  changed no parcel's option (0 of about 46,000 per side, 2026-10-11).
- Stratum: county FIPS, scenario, side (today or bill), chosen option and use class.
  The use class comes from the parcel's DOR use code in the store the run read:
  `vacant` (a code in `vacant_use_codes`), `improved` (another code) or `unknown` (no
  code). Today is the same for every scenario, so today's strata are stored once with
  scenario `today`; a scenario that writes its own today side (its own `today.parquet`,
  the fee basis of benchmark 5) gets its own today strata.
- Bins: `histogram_bins` log-spaced bins per axis over [`breakeven_multiplier_min`,
  `breakeven_multiplier_max`]. 1.0 is always an exact edge (inserted when the bin count
  is odd or the range is not symmetric in log terms). Cost bins are closed on the left,
  [e_i, e_i+1), and rent bins on the right, (e_j, e_j+1], so a parcel feasible at
  default cost and rent (cost multiplier at least 1, rent multiplier at most 1, the
  same inequality as `residual >= threshold`) lies in cost bins from the 1.0 edge up
  and rent bins below it. Where rounding puts a multiplier within 1e-9 (log) on the
  other side of 1.0 from the Session 04 `feasible` flag (by its bin, or for rent by the
  feasibility rule of section 14 at (1, 1)), the multiplier is moved to 1.0 (feasible)
  or 1e-12 past it (not feasible), so feasibility at (1, 1) equals the Session 04
  feasible count exactly in the bins and the atoms alike; a larger disagreement stops
  the build with an error naming the file. On the Alachua sample no multiplier moved.
- Clipped multipliers (at the clip bounds, flagged in Session 04) fall in the first or
  last bin; a value outside the bin range goes to the end bin. A multiplier that is
  not computed (flag `not_computed`), NaN, infinite or not positive never enters a
  histogram; that parcel still counts in the stratum's `affected`.
- Each stratum stores `parcels` (count) and `units` (sum of the chosen option's units
  that fit) per cell, and `affected`, every parcel assigned to the stratum.
- Atoms (final fix, ruling R13): in the same one pass over the parcels, each stratum
  also stores every distinct (break-even cost, break-even rent) point (since V12 to
  V14b the atom key also carries the geography cell, fee, millage, valuation and
  financing columns, `b2p.histograms`) with its summed
  parcel count and units, the multipliers exactly as Session 04 wrote them (clipped
  ones as clipped). The draws read feasibility from the atoms (section 14), so it is
  exact; the binned histograms stay the stored artifact for `p_profit` and the UI.
  Alachua sample (2026-10-11): 6,556 atoms in 26 strata for 279,470 parcel entries
  (today plus five benchmarks); the ADU strata hold 45,111 parcels in 46 to 69 atoms
  (6,796 parcels share one point), the others 44 to 1,366 atoms each.
- County chunks: `merge` adds two `Histograms` with the same edges (bins add, atoms at
  the same point of the same stratum add); histograms of two county chunks merged
  equal one build over both counties.
- Speed (Alachua sample, 107,934 parcels, today plus five benchmarks, 2026-10-11): one
  build takes about 0.31 to 0.38 s, of which about 0.17 s reads the parcels view; 26
  strata, 8.3 MB for units and 8.3 MB for parcels at 200 bins. Every step is vector
  work over whole columns; the option choice loops over the five options only.

<!-- make docs: take-up begin (generated from code by tools/make_docs.py; run make docs, do not edit) -->
## 13. Draws and the legacy take-up path

The model in force is the hazard model of section 27 (D-1.1; the take-up rates and the local veto are retired by D-4.10, since they double-count what the hazard fits). Until the V21 assumption-set major version, `b2p run simulate` still runs the legacy run path (`b2p.histograms`, `b2p.draws`, `b2p.simulate`): it reads the keys below, and its formulas are the docstrings of those modules. They are listed so the docs match the code; they are not the model the public pages describe.

| key | value | unit | source kind |
|---|---|---|---|
| `take_up_rate_adu` | 0.0058 (lognormal_bounds p10 0.0048, p90 0.007) | share of feasible units per year | estimate |
| `take_up_rate_missing_middle` | 0.00055 (lognormal_bounds p10 0.0002, p90 0.0015) | share of feasible units per year | estimate |
| `take_up_rate_multifamily` | 0.01 (lognormal_bounds p10 0.0041, p90 0.0245) | share of feasible units per year | estimate |
| `take_up_ramp` | [0.2, 0.5, 0.8, 1.0, 1.0] | share of plateau | estimate |
| `completion_lag_years_adu` | 1 | years | estimate |
| `completion_lag_years_missing_middle` | 2 | years | estimate |
| `completion_lag_years_multifamily` | 3 | years | estimate |
| `local_veto_probability` | 0.1 (uniform low 0.0, high 0.2) | probability | estimate |
| `demand_ceiling_enabled` | true | switch | estimate |
| `histogram_bins` | 200 | bins per axis | estimate |
| `option_choice_max_surplus` | true | switch | estimate |
| `simulation_draws` | 1000 | draws | estimate |
| `simulation_draws_max` | 100000 | draws | estimate |
| `simulation_seed` | 42 | seed | estimate |
| `veto_expected_value` | true | switch | estimate |
| `no_estimate_county_share` | 0.5 | share of in-scope parcels | estimate |
| `simulation_horizon_years` | 5 | years | estimate |
| `simulation_counties_per_chunk` | 4 | counties per chunk | estimate |
| `backtest_first_year` | 2015 | calendar year | estimate |
| `backtest_last_year` | 2025 | calendar year | estimate |
| `partial_state_excluded_parcel_share` | 0.05 | share of the run's residential parcels | estimate |
| `demand_limited_binding_share` | 0.5 | share of draws | estimate |
<!-- make docs: take-up end -->

## 14. Simulation (Session 05)

> Historical record, not current (stale-number audit 2026-11-22): measured 2026-10-11 with the 1.x engine on the pre-outage parcels (FGIO .gdb copy dated 2025-12-30, 107,934 parcels). Not rerun on the current data (FGIO snapshot 2026-11-16, 108,938 parcels). The current real 2.x run is in section 25.

`engine/b2p/simulate.py` runs the draws over the break-even histograms of section 12
and never reads a parcel table; its only inputs are the histograms, the draw frame of
section 13, the assumption set, the county ceilings and the horizon.

- Feasibility region in break-even coordinates. Write V for value, A for hard and soft
  cost times (1 + margin) and B for other cost times (1 + margin) plus the threshold
  (section 5). A draw scales hard and soft cost by c and gross rent (so value) by r;
  the parcel is feasible when r V - c A - B >= 0, the Session 04 inequality
  `residual >= threshold`. Its break-even multipliers are bc = (V - B) / A and
  br = (A + B) / V. Dividing by V, the rule is r >= br + (c - 1)(1 - br) / (bc - 1):
  the draw point (c, r) lies on or above the straight line through (bc, 1) and
  (1, br). Without division it reads s x g >= 0 with s = 1 where bc >= 1 and -1
  otherwise and g = (r (bc - 1) - (c - 1)) - (bc - c) br (`histograms.feasible_rule`,
  the one expression every feasibility count uses). At c = r = 1 this is feasible
  exactly when br <= 1 (or bc = 1), the Session 04 `residual >= threshold`, so
  feasibility at default multipliers equals the Session 04 feasible count (tested on a
  run folder made from `proforma` output).
- Exact reading from atoms (final fix, ruling R13). Per draw, each atom of section 12
  is feasible or not by `feasible_rule` at its own point, computed in the same order as
  the per-parcel rule, so feasible parcels and units per stratum equal the per-parcel
  rule (`brute_force_feasible`) exactly, rounding included; parcels sharing one point
  count together. For speed: for one atom, g is affine in (c, r), so over the box the
  draws span its extremes lie at the box corners; an atom whose signed g clears
  1e-12 times the size of its terms (rounding is about 1e-15 of it) at all four corners
  has the same verdict at every draw and adds once. The draws are then sorted into
  tiles of about 64 nearby draws, the test repeats per tile, and only atoms still open
  are evaluated draw by draw, in chunks of 4,096 atoms (memory stays a few MB). These
  three numbers are numeric guards and speed settings, not assumptions.
- Measured (2026-10-11, this machine, 1,000 draws, seed 42): Alachua sample 3.1 ms for
  `feasible_units` (bins before the fix: 16 ms); draws where the result differs from
  the per-parcel rule: 0 of 1,000 (fees benchmark strata 0; with bin centers before the
  fix 138 of 1,000 for the fees benchmark and 164 of 1,000 over all strata, worst
  7,475 parcels off in one stratum). Synthetic store sample (illustrative assumption
  copy, counties 11 and 12): 0 of 1,000 (bin centers: 156, fees benchmark 137).
  Synthetic Alachua-sized histograms with unsnapped points (647,604 distinct points,
  a worst case): 0 of 1,000 in 0.73 s (bin centers: 1,000 of 1,000 differ, 0.09 s);
  the 2 s timing test (points at bin centers, 593,000 atoms) about 0.4 s.
- Approximations (documented): a clipped multiplier (at `breakeven_multiplier_min` or
  `_max`, flagged in Session 04) is read at its clipped value, so its line is drawn
  through the clip. The two earlier approximations of the multiplier mapping (margin on
  other cost, millage term at default) are retired: the millage term is exact per atom
  and, in a financed run, the margin multiplies the whole cost total (`b2p.simulate`,
  `b2p.draws`, `b2p.histograms` docstrings).
- Groups: one series per county, scenario and side (today's strata form the scenario
  `today`). Feasible units of every option in a group add up; permits follow `take_up`
  (section 13: effective units, each option's units times its group's rate,
  `take_up_ramp`, expected veto and, when `demand_ceiling_enabled` is true, the
  county's `ceiling_units_per_year` in each year, on the sum over options). When the
  ceiling is on, a county with no ceiling stops the run with an error naming it. Each
  option takes its share of effective units (Session 06; feasible units before) as its
  share of permits and completes after its own lag;
  stock is the running sum of completions (new units only). A group with no feasible
  units gives 0 in every year and draw, never NaN.
- `p_profit` gives a parcel's share of draws in which it is feasible, for a selected
  county's parcels (Session 08 parcel inspector, lead ruling 12); it loops over draws
  with vector work over parcels and is not called in the draw loop. A parcel without
  multipliers gets NaN.
- No new assumption keys: the simulation reads `take_up_ramp`, `demand_ceiling_enabled`,
  the lag keys and the histogram settings of fl-2026q3 (1.4.0; 1.5.0 renames the
  option switch and adds `simulation_draws_max` for runs, section 16).
- Speed (2026-10-11, this machine): 1,000 draws (Sobol draws plus simulation, five
  years) on synthetic histograms with the Alachua parcel count on today and five
  scenarios (90 strata, 200 bins) took about 0.09 s with bin centers and take about
  0.4 s with exact atoms (final fix); on the real Alachua sample about 0.019 s (run
  log, both before and after). Alachua sample:
  0 parcels feasible at default multipliers (as in Session 04), so every scenario's
  median five-year permits is 0; some draws make parcels feasible (up to 46,200 in one
  group and draw), which the intervals of Session 05 aggregation will show.

## 15. Aggregation and tornado (Session 05)

> Historical record, not current (stale-number audit 2026-11-22): measured 2026-10-11 with the 1.x engine on the pre-outage parcels (FGIO .gdb copy dated 2025-12-30, 107,934 parcels). Not rerun on the current data (FGIO snapshot 2026-11-16, 108,938 parcels). The current real 2.x run is in section 25.

`engine/b2p/aggregate.py` turns the simulated series of section 14 into county and
state results; it reads no parcel table except the per-county flags below.

- Outcome (lead ruling 9): bill minus today of the run's metric, per county, scenario
  and draw. permits_authorized (the default) and completions are totals over the
  horizon (five years); stock is the level in the last year (new units only, so it
  equals the completions total). A county or side with no simulated group counts 0.
- Bill and today levels (lead ruling 9, closeout): beside the outcome, every county
  and state result holds `bill` and `today`, each the median, 10th and 90th
  percentile of that side's level of the same metric at the horizon end (five years).
  The outcome's numbers are percentiles of the per-draw difference, so they are not
  the bill numbers minus the today numbers in general. A county with a no-estimate
  reason has both empty; the state levels sum the same counties per draw as the
  outcome (0, 0, 0 when no county has an estimate). Today does not depend on the
  scenario, but the state today level can differ between scenarios when the set of
  counties with an estimate differs. Both fields are optional in the result models,
  so result files written before the closeout still validate.
- County results: median, 10th and 90th percentile of the county's outcome draws (the
  80% interval is the 10th to 90th percentile of draws, a product rule, not a
  setting). A county where no parcel is feasible in any draw gets 0, 0, 0, never NaN.
  `parcels_affected` counts the parcels of the county's bill strata (parcels with an
  allowed option with units under the bill, section 12); `newly_feasible` is bill minus
  today parcels feasible at default multipliers (1, 1) read from the histograms, set
  to 0 if negative (a bill that makes fewer parcels feasible than today shows 0, not a
  negative count).
- County flags (pre-flight ruling R1) are read from the deterministic run folder, one
  row per parcel (the first run option) of each scenario's `options.parquet`, counted
  per county with Arrow group-by. A county shows no estimate when at least
  `no_estimate_county_share` (0.5, provisional default, user to review (S05)) of its
  in-scope parcels have the bill status `no_estimate` (the critical state concern
  exemption, section 3); its reason reads "N of M in-scope parcels have no estimate:"
  followed by the most common reason text. Its median, 10th and 90th percentile are
  then empty and it is left out of the state totals. `proxy_zoning` is true when any
  parcel of the county uses proxy zoning.
- State results: per draw, the sum over counties without a no-estimate reason, then
  the percentiles, so the state interval is never a sum of county percentiles. The
  build-out holds each year's cumulative level (permits and completions summed from
  year 1, stock as is) with its band. A running maximum over p10, median and p90 only
  removes rounding steps of the interpolation. Rounding noise is not a number: every
  state and county value, the se.json rows and the beta sweep within `rqmc.sign_tol` of
  0 (1e-9 x max(1, the largest |today|)) is written as exactly 0.0 (`aggregate._snap`),
  so every reader shows the same 0.
- Funnel: the scenario's Session 04 bill funnel (all options, `funnel.json`) plus a
  last stage `permits_authorized_median`, the median over draws of five-year bill
  permits (bill level, not minus today) summed over the counties with an estimate,
  rounded half up. With a take-up rate of 0 it is 0.
- Tornado (lead ruling 7): each stochastic key moves to its 10th (low) and 90th (high)
  percentile with every other key at its distribution's median; each end is one
  deterministic evaluation of the state outcome (five-year horizon, counties with an
  estimate). All ends run as one simulation of 2 x keys draws plus one all-median
  draw. Bars are sorted by width (|high - low|) widest first, ties by key; the top
  driver is the widest bar and is empty when every width is 0. Since V14b the drawn
  `interest_rate` sets the carry of a financed run (`FinanceDraws`), so its bar has
  width only when the run is financed. A stochastic key
  the simulation does not read gets a zero-width bar at the all-median outcome.
- Speed (historical: measured 2026-10-11 on the 1.x engine and the parcel vintage of
  that date, not re-measured since; this machine, Alachua sample run, 107,934 parcels,
  five benchmarks, 1,000 draws): reading county flags about 0.05 s, the five tornadoes
  about 0.04 s, county results about 0.006 s, state results under 0.001 s.
  Alachua sample: every scenario's median five-year permits is 0 and the funnel's last
  stage is 0 (0 parcels feasible at defaults, as in Session 04); the fees benchmark
  shows a 90th percentile near 201 permits (200.7 at seed 42 after the final fix) and top driver `hard_cost_per_sqft`, the
  others a 90th percentile near 0 and no top driver.

## 16. Run and reproduce (Session 05)

> Historical record, not current (stale-number audit 2026-11-22): measured 2026-10-11 with the 1.x engine on the pre-outage parcels (FGIO .gdb copy dated 2025-12-30, 107,934 parcels). Not rerun on the current data (FGIO snapshot 2026-11-16, 108,938 parcels). The current real 2.x run is in section 25.

`engine/b2p/runs.py` writes one simulation run folder and reproduces it.
`b2p run simulate --counties 11` (`make run`, data from `B2P_DATA_DIR`, default
`data/` in the repo) and `b2p reproduce <run folder>` (`make reproduce`, the newest run
under `workspace/runs`, or `make reproduce RUN=<run id or folder>`) are the two commands;
on a match `b2p reproduce` prints the data.lock sha it verified (when the run recorded
one), the simulated futures and seed, and the published run_hash the outputs match; `make reproduce-sample` does both on the
clearly synthetic store sample with an illustrative assumption copy (hard cost 100 USD
per sqft, so the ranges are not all 0), and the CI job `reproduce` runs it.

- Settings: `--draws`, `--seed` and `--chunk` override `simulation_draws`,
  `simulation_seed` and `simulation_counties_per_chunk`; the horizon is
  `simulation_horizon_years` (5); `--metric` (permits_authorized, completions or stock,
  default permits_authorized) is a run setting because an assumption value cannot be
  text (lead ruling 11); `--assumptions` names another assumption set file (default
  `assumptions/fl-2026q3.yaml`, pre-flight ruling R3), and `--scenarios` takes rules
  ids or paths.
- Steps: the counties run in chunks of `simulation_counties_per_chunk`; each chunk is
  one deterministic run (section 7) under `<run_id>/deterministic/`, then its
  histograms (section 12), county flags and funnels; chunks merge by adding histograms
  and funnel counts, so results do not depend on the chunk size. The demand ceilings
  are b2p.ceiling's per county: the BEBR identity floored at the observed permits of
  the L years before the origin (section 28). Then the draws (section 13), the simulation
  (section 14), county and state results and one tornado per scenario (section 15,
  counties without an estimate left out).
- Folder `<out>/<run_id>/`: `manifest.json` (the run manifest), `state.json`,
  `counties.json`, `funnel.json` (each scenario's funnel with its last stage) and
  `run.log` (settings, step timings, and the footer line as its last line). The run id
  is the full run hash (sha256) of the inputs and settings; no time or path enters it.
  The folder is written under a temporary name and renamed when complete. A folder
  that already holds the same run hash is verified and reused (`reuse.verify_run_folder`;
  one that fails the check is refused); an output path with a `..` part, a symbolic link as the output folder or an
  output path that is not a folder is refused, and nothing is written outside `--out`.
  An absolute `--out` elsewhere stays allowed: the CLI is local and the operator
  chooses where runs go (ruling R14). An API that starts runs (Session 08) must confine
  them to its runs root itself.
- `--draws` (or `simulation_draws`) above `simulation_draws_max` (100,000, provisional
  default) is refused before anything is written. A 2.x set also needs draws = 16 x 2^k
  with k >= 2 (16 RQMC replicates, `b2p.draws`); the 2.x file's default is 1,024.
- Canonical results: JSON with sorted keys, two-space indent and every float at 12
  significant digits (-0.0 written as 0.0), so the same inputs and seed give the same
  bytes on the same machine.
- Manifest inputs (role, path, key, SHA-256): each rules file's bytes, the assumption
  set file's bytes and each assumption key's content, the baseline zoning file's bytes,
  the logical hash of each county chunk's parcels (column names, types and values, as
  Session 04 computes it), the demand ceilings, the active state pack (role
  `state_pack`: loan taxes, deed stamps and the county list, hashed from the bytes the
  engine parsed, V14b) and the snapshot hash of every active layer with a snapshot (from
  `layers/<id>/manifest.yaml`). Paths are relative to the
  repo root; a file under the data root (the store for parcels and ceilings, or a test
  assumption copy) is written `$B2P_DATA_DIR/<path under the data root>`, so neither
  the manifest nor `run.log` holds the data folder or a home directory; only a file
  outside both roots keeps its absolute path (and reproduce then refuses it). Outputs: the SHA-256 of the
  three results files and of every deterministic Parquet and funnel file. The footer
  names every scenario's rules id, version and hash, joined by " + "; every scenario is listed in
  `scenarios` and in the inputs. `data_snapshot_date` is the latest layer snapshot
  date.
- Reproduce: first refuses a manifest whose input paths lie outside the repo root and
  the data root (a layer snapshot may also lie in the layers folder), naming each
  path, so a crafted manifest cannot make it read or hash another file (ruling R15); a
  parcels key that is not a comma separated list of DOR county numbers, naming the
  key; and draws above `simulation_draws_max` of the manifest's assumption set. It
  then re-hashes every input and stops with a message naming each changed, missing or
  added input (path, and key for an assumption key, parcel chunk or layer) before
  anything runs; then re-runs with the manifest's counties, scenarios, draws,
  seed, metric, chunk size and assumption file into a temporary folder that is removed
  afterwards, and compares every output hash. The original folder is never written.
  Exit code 1 on a changed input or a differing output.
- Limits: the engine code is not an input (the git commit is recorded, not compared);
  results are compared on one machine, not across platforms.
- Speed (historical: measured 2026-10-11 on the 1.x engine and the parcel vintage of
  that date; the results quoted here are not the current ones. A fresh-clone run on
  main e63a0f8, 2026-11-22, under a machine load of 17, measured `make run` 26.4 s wall
  and `make reproduce` 9.5 s, with 1.x medians above 0 (fresh-e2e report,
  docs/reports/v2/fresh-e2e-2026-11-22.md on branch v3/V30-e2e); the current timings are in `bench/baseline.json`
  (`make bench`). Then: this machine, Alachua sample, 107,934 parcels, five benchmarks,
  1,000 draws): `make run` about 3.0 s wall (2.1 s inside the run: deterministic run
  and histograms 1.9 s, draws and simulation 0.04 s, aggregation and tornado 0.05 s),
  peak memory about 1.9 GB; `make reproduce` about 2.9 s wall; `make reproduce-sample`
  about 3.4 s. Alachua sample at defaults: every median 0, the fees benchmark 80%
  interval 0 to about 201 permits over five years (about 193 before the final fix read
  feasibility exactly).

## 17. Evidence library (Session 06)

- File: `evidence/studies.yaml` (version 1.2.0), loaded by `b2p.evidence.load_evidence`;
  its JSON Schema is `docs/schemas/evidence-studies.schema.json` (`b2p schemas export`).
  Nothing in it lives in code; a reviewer edits the YAML (see `docs/defaults-review.md`
  section 15).
- A study holds: id, title, place, years, reform type (adu, gentle_density,
  by_right_multifamily, broad_upzoning, lot_size, process, impact_fees), the measured effect as the
  opened source states it, the implied rate low and high in PERCENT of the eligible base
  per year (lead ruling R1; the assumption keys of WP2 hold fractions, so a prior divides
  by 100), the eligible base, `derived` (true when the rate is our own arithmetic), the
  priors it informs (adu, missing_middle, multifamily), confidence, an https url, the
  date the url was opened, the tag and the research note it comes from (`research_ref`).
- Tag rule (design rule 5, lead decision D4): the tag is copied from the research graph,
  [V] -> verified, otherwise estimate; our own derivation is always estimate. Confidence:
  high = verified with a counterfactual design, medium = verified descriptive count,
  low = estimate. A graph figure the opened source did not show stays in `note` with the
  words "source opened did not show ...; graph [V] from <research note>" (lead decision
  D1); the measured effect holds only text the opened source states.
- The loader refuses, naming the study id: one implied bound without the other; low
  above high or a bound at or below 0; an implied rate without `eligible_base`; derived
  true with tag verified; an estimate with confidence other than low; a plain http url;
  a duplicate study or limitation id; a limitation with no affected result.
- Library 1.2.0: 18 studies (15 verified, 3 estimate) and 9 limitations. Implied rates
  (percent per year of the named base): ADU 0.48-0.56 (California), 0.5-0.7 (Vancouver),
  0.70 (Seattle); missing middle 0.15 (SB 9, of feasible units), 0.15 (Edmonton), 0.08
  (Portland, middle housing only), 0.02 (Minneapolis), 0.04 (Houston); multifamily 0.35-0.65
  (Auckland, our derivation, estimate). Seven verified studies have no implied rate and
  inform no prior; they are context (Auckland JUE 2023, Auckland synthetic control 2026,
  Dong 2021, Live Local, Florida missing middle certificates, SB 35 / SB 423, Freemark
  2020 Chicago).
- Limitations (each names the results it affects): feasible_not_realized,
  permits_exclude_adus, veto_endogenous, proxy_zoning, no_parcel_forecasts,
  insurance_not_modeled, macro_timing, infill_only, base_mismatch (lead ruling R2).

## 18. Backtest against Census permits (Session 06 WP3)

- Code: `engine/b2p/backtest.py`. `observed_permits(con, fips, first, last)` reads the
  `permits` view (layer `permits-bps`, Census Building Permits Survey annual county
  files) and returns units per county, year and structure (1-unit, 2-units, 3-4 units,
  5+ units; the imputed totals, column `units`). Only the asked counties and the years
  first to last are read.
- Window: the editable keys `backtest_first_year` (2015) and `backtest_last_year`
  (2025) in `assumptions/fl-2026q3.yaml` (set `CALIBRATION_KEYS`, lead ruling R3),
  read by `backtest_window`, which refuses a missing key, a year that is not whole, or
  a first year after the last, naming the key. The keys are fixed, not drawn, so the
  draws and every simulated number are unchanged.
- Modeled side: each county's today-side level at the horizon end (median, p10, p90
  of `counties.json` `today`) divided by the horizon in years, the engine's permits
  per year with no bill (lead decision D6).
- Observed side: the mean over the years present in the window of the yearly total
  over the four structures, and the same mean per structure.
- Per county: error = modeled annual median - observed mean; pct_error = 100 x error /
  observed mean; abs_pct_error = |pct_error|. Reasons instead of a percent error: "no
  estimate" (the county has no today level), "no observed permits" (no row in the
  window), "observed mean is zero" (error kept, percent error null, never a division
  by zero).
- State: over the compared counties (an estimate and a nonzero observed mean), the sum
  of modeled annual medians against the sum of observed means, their error and
  percent error, and mean_abs_pct_error, the mean of the county absolute percent
  errors. With no county compared every state figure is null.
- No default is tuned from the backtest: the engine counts only units the bill
  options make feasible, while the Census counts every new privately owned unit (and
  leaves out ADUs that are not a separate structure, limitation
  `permits_exclude_adus`), so the gap is reported as a coverage gap.
- Historical run, not current (assumption set 1.6.0, 2026-10-11; the set is now
  newer, section 8). Alachua sample (2026-10-11, duckdb on the real store, 2015-2025, 11 years
  observed): observed mean 1,971 units a year (1-unit 779.7, 2-units 4.9, 3-4 units
  1.6, 5+ units 1,184.7). Run `20261011T162426881288Z-8a1d94ab` (assumptions 1.6.0
  before the window keys, seed 42, 1,000 draws, horizon 5): today-side annual median
  0 (p10 0, p90 9.6), so error -1,971 and percent error -100 (estimate; the default
  costs make no parcel feasible, section 4 of `docs/defaults-review.md`).
- Current (V20-numbers2, 2026-11-22; `b2p calibrate` on 1.x run `bbb4c5d1`, main
  594ccd5, scratch store of V20-vac): the years 2021-2025 are the run's ceiling window
  and are excluded, so 6 years are observed (2015-2020; in-sample for 2.x, whose fit years are 2016-2019), mean 1,672.2 units a year
  (1-unit 680.5, 2-units 3.3, 3-4 units 0.5, 5+ units 987.8); today-side annual
  median 1.8 (p10 0.4, p90 4.3), error -1,670.4, percent error -99.9.

## 19. Calibration file (Session 06 WP4)

- Command: `b2p calibrate --run <run folder> [--data <data folder>]` (code
  `engine/b2p/calibrate.py`); `make calibrate` runs it on the newest run under
  `workspace/runs` with `B2P_DATA_DIR` (default `data/` in the repo), and
  `make reproduce-sample` calibrates the synthetic sample run before reproducing it.
- Output: `calibration.json` in the run folder, canonical JSON (sorted keys, floats at
  12 significant digits), written to a temporary file in the folder and renamed, so a
  failure leaves no partial file. The same run, store and library give the same bytes.
- Sections: `run_id`; `label`; `evidence_version` (of `evidence/studies.yaml`);
  `priors` (one entry per take-up key, section 13 and `priors_payload`: value, p10,
  p90, source tag, the bounds derived from the verified studies, and the studies the
  key cites); `backtest` (section 18, plus `scenario`, the scenario whose today-side
  levels were used, which is the run's first; the today side does not depend on the
  bill, and `permits_layer`, "present" or "missing from the store"); `proxy_accuracy`
  (`counties`, one entry per run county: the `b2p data proxy-accuracy` result, or
  `{"co_no", "reason"}` with "no verified zoning" when no parcel has a verified class,
  or "no parcel joins in the store; run b2p data build-store"; and `label`);
  `compiler_accuracy`, the committed compiler gold evaluation
  `evidence/compiler-accuracy.json` copied as is, with `compiler_accuracy_note` naming
  the provider (fake provider replaying UF NaviGator gemma-4-31b-it recordings,
  prompt extract-v2), the prompt version and that the hashes match (see "Compiler accuracy" below);
  `limitations` (id, text, affects, from the library); `studies` (id, title, tag, url).
- Label: "statewide" when the run holds all 67 counties, "Alachua sample" when it
  holds Alachua alone, else "sample (N counties)". The backtest and proxy accuracy
  sections carry the same label, so no sample number reads as a state figure.
- Refusals (exit 1, one line, nothing written): a folder that is missing, not a
  folder or a symbolic link; no `manifest.json` or an unreadable one; no
  `counties.json`, a link in its place, or a `counties.json` whose hash differs from
  the manifest's; an assumption set path outside the repo and data roots, or a set
  whose hash differs from the one the run recorded (the backtest window and the
  priors must be the run's); a missing store; an evidence library that does not load;
  a store whose demand ceilings no longer hash to the run's recorded ceilings input
  ("the store's demand ceiling changed since the run, so its ceiling window is not
  known; make a new run first", `calibrate.CalibrateError`), since the backtest leaves
  out the run's ceiling window years.
- Compiler accuracy (Session 07 recheck): `make compiler-eval` (`b2p compiler-accuracy`,
  code `engine/b2p/compiler/evaluation.py`) compiles each compiler gold fixture offline
  with the fake provider replaying the committed recordings (seven synthetic bills and
  Live Local subsection (7) of ss. 166.04151 and 125.01055), scores it as
  `b2p compile-eval` does (field, clause and value), and writes per input and summed
  (synthetic, all) counts, precision, recall, citation accuracy, rejected
  hallucinations and per-field rows, plus the prompt version, the recording producer
  labels and sha256 hashes of the gold files, the recordings and the sources. The file
  is canonical JSON and the same fixtures give the same bytes (a test rebuilds it).
  Calibrate compiles nothing: it reads the file and re-hashes the fixtures (about
  6 ms). A missing or unreadable file, missing fixtures, or a gold, recordings,
  sources or prompt version that differ from the checkout leave `compiler_accuracy`
  null and the note says why and to run `make compiler-eval`, so a stale file never
  shows numbers. Values (2026-10-13, recordings made by UF NaviGator
  gemma-4-31b-it with prompt extract-v2, the only model endpoint the compiler
  allows; chosen over llama-3.3-70b-instruct after a Live Local model comparison):
  synthetic, 18 proposed, 13 gold, 13 matched, precision 0.7222, recall 1.0, citation
  accuracy 1.0, 1 rejected hallucination; Live Local, 91 proposed, 119 gold, 16
  matched, precision 0.1758, recall 0.1345, citation accuracy 1.0 (the Session 07
  report, section NAVIGATOR-ONLY). The evaluation replays the recordings
  offline; no endpoint is called when it runs.
- `reproduce` ignores `calibration.json`: it compares only the output hashes the
  manifest lists (state, counties, funnel and the deterministic files).
- No value is new here: the backtest window is the two keys of section 18, the priors
  the take-up keys of section 13, the studies and limitations the library of section
  17; every one is edited in YAML (`docs/defaults-review.md` sections 12, 13.10, 15
  and 16).
- Historical run, not current (assumption set 1.6.0, 2026-10-11; the set is now
  newer, section 8). Alachua sample (2026-10-11, run `20261011T170200205000Z-b2e31b7d`, assumptions
  fl-2026q3 1.6.0 hash f7ac4ab, seed 42, 1,000 draws, horizon 5): backtest 2015-2025,
  today-side annual median 0 (p10 0, p90 9.6) against an observed mean of 1,971 units
  a year, error -1,971, percent error -100, 1 county compared (estimate; the default
  costs make no parcel feasible; current values in section 18 and section 25).
  Proxy accuracy: 63,268 of 107,801 parcels with both
  classes match (58.7%); verified class not other 62,610 of 85,215 (73.5%); 1,000
  verified two_family parcels never match. Timing: `make calibrate` about 1.6 s wall;
  `make reproduce` still matches (14 output hashes).

## 20. Builder response prior (D-1.4 (c))

Session V20 (WP3c FIX3 and FIX4, 2026-11-16) wrote this section; the values are registered
in `validation/protocol.yaml` (`e_prior`) and read by `b2p.protocol.e_prior`. It answers the
question a judge will ask: why the prior's study point is 0.3075 and not the 0.12 that the
authors' own reading suggests.

**The case.** The evidence screen counts fewer than 2 independent qualifying reforms
(`b2p.evidence.screen_reforms`; one study opened in full, Buchler and Lutz), so D-1.4 case (c)
applies. The headline beta is an `estimate`: the study elasticity e is swept over a
pre-registered range that includes 0 (Freemark 2020) and the opened study value. The prior's
high end 0.4741 is below the measured floor e0 = 0.5126 (D-1.39), so the e to beta map has no
root: a real run reads the registered beta point 0 in every draw (protocol `beta_rule`, team
lead "e0 denominator and beta", 2026-11-16; `hazard_run.beta_of`), the drawn e (column 15) only
decides the "builder response at floor" label, and a labelled sweep over [0, beta_cap] is shown
beside the headline. The e to beta map is read by planted runs only.

**The source.** Buchler and Lutz, The local effects of relaxing land-use regulation on housing
supply and rents, ERES working paper, revision 14 March 2022
(https://eres.architexturez.net/system/files/P_20220506172947_8912.pdf, opened 2026-11-16; the
printed page numbers equal the PDF page numbers). The published version, JUE 143 (2024) 103689,
was not opened (subscriber only). Its abstract reports living space and units up about 9% five
to ten years after upzoning, with no capacity size, so it cannot give an elasticity.

- Table 3 column (1), p.31: the lead 5-year log change in square meters of living space,
  regressed on the change in the zoning index. Coefficient 0.123, SE 0.034 (clustered by
  municipality), 99,929 raster-period observations.
- Appendix A.1, p.38: the zoning index counts allowed stories. Code 1 is a one-story
  single-family zone and 2 a two-story one, from 0.75 (low-density one-story single-family) to
  7.25 (high-density seven-story and up apartment building).
- Table 1, p.18: the index has mean 2.50 (SD 0.92, min 0, max 7.25).

**Why 0.123 is not the elasticity.** On p.30 the authors read column (1) as "a 10% increase in
zoning leads to a 1.2% increase in housing supply", that is, as an elasticity of about 0.12.
The regressor, however, is a change in the LEVEL of the story index, not its log, while the
outcome is a log change. So 0.123 is a semi-elasticity: about +12.3% living space per one-story
step of the index. A 10% change of the index at its mean is 0.25 stories, not one step.

**Our derivation** (this is our derivation, not a value stated by the authors; labelled derived and `estimate`). The elasticity at the
mean index is d ln(space) / d ln(zoning) = 0.123 x mean zoning:

- point: 0.123 x 2.50 = 0.3075
- 95% interval at the mean, from the coefficient's interval 0.123 +/- 1.96 x 0.034 (0.06664):
  - low end: (0.123 - 1.96 x 0.034) x 2.50 = 0.1409
  - high end: (0.123 + 1.96 x 0.034) x 2.50 = 0.4741
- The SE at the mean is 0.034 x 2.50 = 0.085. The mean is treated as fixed: the sampling
  error of the mean index is not in it (with 122,640 cells it is negligible).

The conversion holds near the mean only: the index is ordinal and the response need not be
linear in it.

**The registered prior.** e ~ uniform(0.0, 0.4741), study point 0.3075 inside:

- The low end 0 is Freemark 2020: about 0 new construction after Chicago's transit-oriented
  upzoning (Urban Affairs Review 56(3):758-789, doi 10.1177/1078087418824672).
- The high end is the 95% upper bound at the mean above.
- Label: "estimate, one study (D-1.4 (c)); range spans 0 (Freemark 2020) to the 95% upper bound
  at the mean of Buchler & Lutz WP Table 3; study point 0.3075 inside". The study row in
  `evidence/studies.yaml` (buchler_lutz_2024_zurich, version 1.2.0) carries the same numbers as
  a check only, never a mixture candidate.

**Numerator match (D-1.4 R1).** The study's outcome is living space in place, a stock (used here
as a proxy for housing units), over 5 years. The root find therefore uses the D-1.4 primary path:
the simulated d ln(H0 + 5-year units) / d ln(capacity) under a +10% capacity change on fit-year
atoms equals e. Since the team lead's amendment of 2026-11-16 (protocol `e0_treated_area`, "amends
D-1.4's H0") the stock is the living area of the treated cells: H0 = their fit-year floor area
(5,942,090 sq ft), and units are counted as floor area (`b2p.e0_area`, numerator
`stock_floor_area`). The PEP housing-unit stock (layer housing-units-pep) now feeds the check
path only, which converts e_flow = e_stock x H0 / F5, with F5 the fit-year 5-year BPS units, and the
ratio, years and sources are logged (`b2p.fit_inputs.check_path`). For Alachua, H0 / F5 is about
13.3 on gross BPS (WP3 evidence), so feeding the stock value unconverted into the flow equation
would understate beta by about that factor.

**What this is not.** It is not a study mixture: one reform cannot carry one (D-1.4 (c)). It is
not a measured Florida elasticity, and every Figure that uses beta says so (D-1.4 labels).

## 21. The 2.x hazard run: draw columns, ADU class and new-plat line (Session V21)

Session V21 added this section (WP2). It describes the 2.x path (assumption set major version 2, the fitted logistic hazard of D-1.1); the 1.x sections above are unchanged.

**Draw columns.** The 2.x run draws 16 scrambled Sobol replicates of 2^k points over d_max = 64 columns (D-4.7, TL4). The columns are append-only; a column is never reused or moved.

| Columns | What | Where it is read |
|---|---|---|
| 0 to 13 | the drawn assumption keys of the 1.x assumption set fl-2026q3 in file order (validation/protocol.yaml `dims.columns`) | b2p.draws.values |
| 14 | `r_dev_u`, benchmark 4's one comonotone uniform (D-1.43) | b2p.hazard_draws._r_dev |
| 15 | e, the study elasticity, through the e prior (D-1.4 (c)) | b2p.hazard_draws.build |
| 16 | the state shock; 17 to 26 one per RPC (D-1.23) | b2p.hazard_draws._shocks |
| 27 | `adu_rate_u`, the annual ADU rate per eligible lot (D-1.41) | b2p.hazard_run.adu_rate_draws |
| 48 to 63 | reserved for method parameters | none yet |

Column 27 is a code constant (`b2p.hazard_draws.ADU_RATE_COLUMN`), like e and the shocks, because `dims.columns` lists only assumption keys (lead decision "V21 ADU and new-plat answers" (c)).

**ADU class (D-1.41).** The ADU is a fifth outcome class with its own hazard P_a = sigmoid(alpha_ADU + beta g_ADU), never in the max-g option set, never in the BPS permits or the alpha fit. Expected five-year ADUs on a lot = (1 - (1 - P_a)^5) x (1 - P_r)^5.
- The annual ADU rate per eligible lot is pre-registered as `adu_rate` in validation/protocol.yaml (`kind`, `u_column` 27, `per_year {low, point, high}`, `unit`, `n_lots` 20,924, `per_lot`, `denominator`, `source`, `label`); `hazard_run.adu_rate_of` turns it into the runtime prior `{kind, low, point, high, label}` drawn from column 27.
- Per draw and county, alpha_ADU solves sum w sigmoid(alpha + beta g_ADU) = rate x sum w over today's ADU-eligible lots (weights = parcels). The method is the alpha fit's safeguarded Newton root on an exact bracket.
- Only today's lots calibrate, never a bill's. The county's alpha applies to lots a bill newly makes eligible.
- A county with no eligible lot today takes the alpha pooled over its region's (RPC) eligible lots, else over the state's, labelled "ADU alpha from region (no eligible lots today, D-1.3 zero-history rule)".
- A real run whose protocol lacks `adu_rate` has alpha_ADU = -inf, prints "ADU alpha not fitted: 0 ADUs (adu_rate NOT FOUND)" (or "... (adu_rate n_lots NOT FOUND)" when n_lots is missing) and publishes no ADU number; the checked-in protocol registers both. A planted run draws the planted uniform 0.002 to 0.02, labelled "never real".
- Output: `adu.json`, one row per county and scenario, with units basis "ADUs built (most are not counted in Census permits)" and label "ADU response: estimate, not backtested".

**New-plat line (D-1.42).** The fitted file carries `new_plat_units_per_year`, 4 floats in class order: the fit-year mean BPS x (1 - s_exist) per class, labelled by `new_plat_label`. The fit years are the fitted file's years only (2021-2025 for the forward run); the lag-1 share of year y reads the {y-1}F roll, but year y-1 itself is not averaged in (calibration fix 2026-12-07; before it, a county whose {y0-2}F roll exists, Clay for example, also averaged year y0-1 into the target and this line).
- The five-year output adds 5 x that line to both sides' parcel-model units, so today's total = parcel hazard + new-plat line. The demand ceiling covers that total (D-1.14; lead decision "Ceiling covers new plats"): the parcel part is capped at max(0, ceiling - 5 x new_plat), and rows where the cap binds are labelled "demand ceiling binds (new plats included, D-1.14)". The bill minus today can then shrink.
- The line is shown on its own in `new_plat.json` (units per class, total, bill minus today 0, units basis "homes on newly platted land: trend held fixed; the bill's parcel rules do not change it").
- A real fitted file without the field is refused. A planted file without it gets 0 per class, labelled "planted new-plat line: 0 per class, never real".
- Where 5 x new_plat alone is above the ceiling, the parcel part is 0, the ceiling binds in every draw (also where the uncapped parcel part is 0) and the row reads "new plats alone exceed the demand ceiling; parcel part 0 (D-1.14)".

## 22. County checkpoints and resume (Session V21 WP3, ARCH-14)

A simulation run keeps one checkpoint per county chunk, so a run killed part way (a statewide run is many chunks) resumes without building the finished chunks again, to the same bytes as a fresh run.
- **Where:** `<runs folder>/.ckpt-<run_id>/`. The name is not a run id, so run listings skip it. Each chunk's deterministic folder is written into `.ckpt-<run_id>/deterministic/` and hard-linked into the run folder at publish. The checkpoint folder is removed once the run is published.
- **What:** `chunk-<fips,...>.ckpt` holds what the chunk built from the parcels: the histogram piece, the 2.x atom set and the near ties, plus the sha256 of every file of its deterministic folder. Flags, funnels, r_dev ranges and inputs are read again from that folder. The hazard simulation is never checkpointed; it runs once over all counties after the chunks, so the ADU region pooling stays exact.
- **Key:** the header holds the run hash, the chunk's county fips, the format version, the engine code id (the ARCH-4 package tree hash) and the body's sha256 and length. With one county per chunk the key is exactly (run hash, fips). A file is written whole (`io.atomic_write`: temporary file, fsync, rename). A file is never read when it is missing, partial, of another run hash, fips, format or engine code, or fails its sha256, or when its deterministic folder changed; the chunk is then built again.
- **Safety:** the body is a NumPy .npz read with `allow_pickle=False` and a JSON tree whose classes come from an allowlist, so a checkpoint cannot run code. Floats keep their exact bits. Mostly-zero arrays (the histogram bins) are stored as positions and values of their nonzero bit patterns; compression was measured and rejected (0.44 to 0.54 s against 0.05 s, lead decision (c)).
- **Sweep:** at each run start, checkpoint folders in the same runs folder whose newest file is older than `B2P_CHECKPOINT_SWEEP_DAYS` days (default 7, a positive number) are removed.

## 23. One county set, the fail rule and the partial stamp (Session V21 WP3 part 2, D-2.6)
- **One county set per run.** A county with no estimate in any scenario (at least no_estimate_county_share of its in-scope parcels are no_estimate under the bill) is left out of every scenario. Its rows in the other scenarios read "left out of every scenario: no estimate in <scenario> (<reason>); one county set per run (D-2.6)". Every state total, county row, ADU, new-plat and SE row uses that one set.
- **Fail rule.** A county with no data (no parcels in the store) fails the whole run; no partial statewide number is written. A model reason (no_estimate) only excludes the county, as above.
- **Partial stamp.** When the excluded counties hold more than partial_state_excluded_parcel_share of the run's residential parcels (5%, a "design choice, estimate" in D-2.6), every state result is stamped partial (StateResult.partial with its label). A partial state Figure must carry source_status "partial". The app starts every headline sentence of a partial result with "partial" and draws the stamp; the API's run diff marks a delta partial when either run is. The key is in assumptions/fl-2026q3.yaml (0.05, estimate; Session V30, 2026-11-22); a set without it falls back to 0.05 with the label "estimate, not registered".

## 24. Demand-limited 2.x headlines (Session V21, team lead decision 2026-11-22)
The smooth best-hazard rule and the BEBR demand ceiling stay. Where the ceiling binds in most draws, the 2.x headline is the ceiling minus today, not what the parcels could supply, and every output says so.
- **Binding share.** `ceiling_binds_share` is the share of draws in which the ceiling caps today or the bill (D-3.5; V20-check, 2026-11-22): a draw counts when the ceiling binds on the bill row or on the scenario's today row (its own, else the shared one) of any estimated county (`Simulated.cap_binds`, the same flags as the new-plat line's share). A county row (beta sweep) gives that county's share.
- **Flag and label.** `demand_limited` is True when that share is at least `demand_limited_binding_share`; `demand_limited_label` then reads "demand-limited: the demand ceiling (the higher of the BEBR household projection and the permits of the last five years) binds in N% of draws; the headline is the ceiling minus today, not the parcels' supply", else None.
- **Threshold.** `demand_limited_binding_share` is read from the assumption set when the key is there. The key is in assumptions/fl-2026q3.yaml and its 2.x file (0.5, estimate: design choice, no published source; team lead decision 2026-11-22; Session V30, 2026-11-22); a set without it falls back to 0.5 and prints the label "estimate, not registered".
- **Uncapped supply potential.** `uncapped_today` and `uncapped_bill` are the median and 80% interval of each side's five-year units before the ceiling (new plats included), summed per draw over the estimated counties; `uncapped_delta` is bill minus today paired by draw. They come from the hazard evaluator's own pre-cap sum (`Simulated.uncapped`), with no extra evaluate pass.
- **Where.** The six fields are on every 2.x state row (`state.json`), the state rows of `se.json` and every beta sweep row (`beta_sweep.json`). The run manifest's `demand_limited` holds per scenario the share, flag, label, threshold and threshold label. The API run detail carries the state rows and `demand_limited_labels`. A state Figure puts the label in `labels`, the flag in `ceiling_binding` and the uncapped band in `cannot_say`. A 1.x run writes none of them, so its files are unchanged.

## 25. Current real Alachua 2.x run (stale-number audit, 2026-11-22; updated by V20-numbers after the V20-check and V20-vac fixes; DIAGNOSTIC until the gate)
- Run `08d346a2` (branch v3/V20-vac 7bf060a): `b2p run simulate --counties 11 --draws 1024 --seed 42 --assumptions assumptions/fl-2026q3-v2.yaml --fitted 12001=f3349e13...`, the 2.x assumption set, fitted file `validation/fitted/12001-f3349e13...json` (schema 4, real Alachua fit, fit years 2016-2019), data snapshot 2026-11-21 (parcels-fgio 2026-11-16, nal-dor 2026-10-16) plus the rents-acs and permits-bps refetches of 2026-11-22 (section 28), option rule smooth_max@2.0.0. The run before the fixes, `7b5b4f43` (main e63a0f8), is kept in docs/reports/v2/stale-numbers-2026-11-22.md.
- Reproduced on main 594ccd5 (V20-numbers2, 2026-11-22, scratch store worktrees/V20-scratch/data, the same command): run `5ee27c64` (2.x) gives every value of this section and of section 28 unchanged, 63,478 atoms, total 93.0 s at a load of 50 to 109 (not judged); `b2p run sweep` gives the same sweep; the 1.x run is `bbb4c5d1`. The run id changes with the code sha.
- Builder floor: e0 0.512592832849 against the prior's high end 0.4741 (run manifest `builder_floor`); the run prints "builder response at floor".
- Five-year permits authorized, bill minus today, median (80% interval): missing-middle 4,345.7 (808.8 to 6,381.0), transit 3,432.4 (792.5 to 5,087.7), adu, fees and parking 0.0 (0.0 to 0.0). Before the fixes (run 7b5b4f43): 246.2 and 246.2.
- Demand-limited (section 23): the ceiling (2,329.6 units per year, section 28) caps today or the bill in 80.9% of missing-middle draws (`ceiling_binds_share` 0.8086) and in 58.3% of transit draws (0.5830), so both headlines are labelled demand-limited; adu, fees and parking 6.7% (0.0674, not flagged).
- Speed (builder machine, load 22 to 130, not judged): 91.1 s inside the run (63,478 atoms); the run before the fixes took 28.4 s at a load of 8 to 16 (62,880 atoms). The sweep took 110.0 s.
- Proxy accuracy now (`b2p data proxy-accuracy --county 11`, 1.6 s): 63,746 of 108,795 parcels match (58.6%); verified class not other 63,034 of 85,879 (73.4%); 1,005 verified two_family parcels never match.

## 26. Variant runs: layers or methods (Session V25b, AMENDMENT-A1 A1-4, AMENDMENT-A2 A2-M5)
A variant is a new run made from a published run. It never edits its parent. It changes exactly one axis: the layer set or one slot of the methods map. Rules, assumptions, seed, draws, counties and fitted files stay the parent's, and the fit is not redone (team lead decision Q3, 2026-11-22).
- **Command.** `b2p run variant --parent <run folder> --layers=-<layer id>` turns a layer off (`+<layer id>` turns it back on). `b2p run variant --parent <run folder> --method <slot>=<method id>` sets one slot. The API runs the same call as a job: `POST /api/projects/{project}/runs/{run}/variants` with `{"layers": ...}` or `{"method": ...}`.
- **Run identity.** A layer variant adds `settings.layers_off` to the run identity, and only when the set is not empty. A method variant changes the identity's `methods` map. So a variant's run_hash differs from its parent's by that one field, and a change back gives the parent's run_hash: the parent's folder is reused, byte for byte.
- **Layer fallbacks.** Each layer manifest declares a fallback or none. A layer that is off reads as if the store had been built without it. Verified zoning falls back to the proxy class, with no zoning code and no compatibility distance (that distance is built from the verified codes, so no compatibility rule applies). Flood, transit and ACSC read as no data; with transit-ntad off every lot of the hazard path's atoms has no stop class, in the run and in its beta sweep. The impact fees and insurance views are hidden from their readers. A layer with no fallback is refused with its reason.
- **Method checks.** The method must be registered in `b2p.methods.REGISTRY`, at its registered version, cited (or labelled a design choice) and runnable by the hazard path. Anything else is refused. A method variant needs a 2.x assumption set. An option-rule variant reads that rule's own alpha table and builder floor row from the parent's fitted file (`b2p.hazard_run`); a rule with no floor row prints the no-floor note.
- **Stamps.** A layer variant carries "data sensitivity of the bill's change, not a policy effect; fit held at the parent's data" and each fallback's text. A method variant carries "method sensitivity, not a policy effect", "method variant: not backtested" and one line per changed slot. The stamps follow from the run's identity alone, so switching back writes no stamp.
- **Ledger.** Every variant is appended to `<runs>/index.json` with its parent run_hash, its kind (`layers` or `methods`) and its change, under a file lock.
- **Delta Figure.** `b2p.variant_delta.variant_delta` (API: `GET /api/projects/{project}/runs/{run}/delta`) pairs the variant with its parent draw by draw. Per scenario, for the state and each county, it gives the median and p10-p90 of the per-draw difference of the bill's change in homes (variant minus parent, D-3.1), and its mean. Both runs must have the same frame hash, so each draw meets the same simulated future. On a 2.x run the standard errors use the D-4.7 replicate formula (SD across the 16 replicate estimates divided by 4); the median and percentile SEs are labelled approximate. A 1.x run has no replicate blocks, so it shows no SE and says why.
- **Job lane.** A variant is a full run, so it runs only as a job (ARCH-16). Methods whose `monotone_in_z` is false never use the interactive settle path.


<!-- make docs: equations begin (generated from code by tools/make_docs.py; run make docs, do not edit) -->
## 27. Model equations and code map

Each equation is read from `b2p.hazard.equations()` (EQUATIONS, with equations 2 to 4 from the default option rule's registry entry), with the code that computes it. The How it works page shows the same rows (`app/src/content/model-sources.ts`, written by `tools/how_sources.py`).

| equation | formula | code | source |
|---|---|---|---|
| Margin of each building option | `g = RLV / acquisition - 1` | `b2p.hazard.margins` | AMENDMENT-A1 A1-5a row 2; Terner Center, Casey et al. 2022, p.12 and fn 24 (team lead, 2026-11-11). ADU margin: g_ADU = RLV / total ADU cost: design choice, no published source (estimate) |
| Every allowed option weighs in | `v_i = alpha[class of i] + beta x g_i over the allowed options; z = log sum_i exp(v_i)` | `b2p.methods.smooth_max` | D-1.1 option rule smooth_max@2.0.0 (validation/protocol.yaml methods_default): design choice, no published source |
| Chance of a permit each year, over all options | `P = logistic(z + shock)` | `b2p.methods.smooth_max` | D-1.1, D-1.39; smooth_max@2.0.0; A1-5a row 3: Train (2009) Discrete Choice Methods with Simulation, eq. 3.6 p.36 |
| Homes over five years, shared across options | `units_5 = (1 - (1 - P)^5) x sum_i share_i units_i, share = softmax(v), capped by the demand ceiling` | `b2p.methods.smooth_max`, `b2p.methods.five_year`, `b2p.methods.bebr_identity` | D-1.1, D-1.14, D-1.41; smooth_max@2.0.0; A1-5a row 4: Jenkins (2005) Survival Analysis notes, eq. 2.48 p.20 |
| The bill's effect | `effect = homes(bill) - homes(today)` | `b2p.hazard.evaluate` | D-1.1 (bill effect on the same model runs), D-4.5 |
<!-- make docs: equations end -->

<!-- make docs: methods-registry begin (generated from code by tools/make_docs.py; run make docs, do not edit) -->
## Methods registry

One row per entry of `b2p.methods.REGISTRY`; citations are the `b2p.methods.CITATIONS` rows. The registry gate (make docs and `engine/tests/test_make_docs.py`) refuses an entry without a citation, contract, existing test or bench row, and any retired formula (AMENDMENT-A2 A2-M14). How to add one: [`docs/method/ADDING-A-METHOD.md`](method/ADDING-A-METHOD.md).

| slot | method | version | default | callable | monotone_in_z | needs_refit | citation | tests | bench row |
|---|---|---|---|---|---|---|---|---|---|
| option_rule | max_g | 1.0.0 | no | `b2p.methods.max_g` | yes | no | design choice, no published source | `engine/tests/test_hazard.py::test_max_g_matches_the_v16_oracle`; `engine/tests/test_hazard.py::test_atoms_match_brute_force_per_parcel` | hazard_evaluate |
| option_rule | smooth_max | 2.0.0 | yes | `b2p.methods.smooth_max` | no | yes | design choice, no published source | `engine/tests/test_v21_smooth.py::test_the_rule_matches_a_per_atom_oracle_loop`; `engine/tests/test_v21_smooth.py::test_engine_class_units_match_b2p_smooth_with_no_shock` | hazard_evaluate |
| option_rule | max_units | 1.0.0 | no | `none` | no | yes | design choice, no published source | `engine/tests/test_methods.py::test_the_legacy_max_units_choice_has_no_hazard_callable` | none |
| demand_ceiling | bebr_identity | 1.0.0 | yes | `b2p.methods.bebr_identity` | yes | no | A1-5a-6: BEBR Estimates of Population 2025 p.6 (P = H x PPH + GQ); Census HVS definitions p.5; CRS IN12628 (2025) p.1 | `engine/tests/test_hazard.py::test_demand_ceiling_caps_the_sum` | hazard_evaluate |
| demand_ceiling | none | 1.0.0 | no | `b2p.methods.none` | yes | no | design choice, no published source | `engine/tests/test_hazard.py::test_no_ceiling_passes_the_sum` | hazard_evaluate |
<!-- make docs: methods-registry end -->

<!-- make docs: clause-ledgers begin (generated from code by tools/make_docs.py; run make docs, do not edit) -->
## Clause ledgers (compiled bills)

Totals per compiled bill, read from its clause ledger (AMENDMENT-A2 A2-1). A modelled clause still needs a human check that its rules capture the whole clause; the ledger is never a claim that all clauses are covered.

- Clause ledger: Live Local Act, ss. 125.01055(7) and 166.04151(7), F.S. 2026 (`rules/livelocal-clause-ledger.md`): 28 of 76 clauses modelled (12 of them with data NOT FOUND for at least one rule: the rule is wired, its input does not exist yet); 34 not modelled with rules; 14 with no rule proposed (human check).
- Clause ledger: Live Local Act, ch. 2023-17 (CS/SB 102), ss. 125.01055(7) and 166.04151(7), F.S. 2023 (`rules/livelocal-sb102-2023-clause-ledger.md`): 10 of 18 clauses modelled (6 of them with data NOT FOUND for at least one rule: the rule is wired, its input does not exist yet); 6 not modelled with rules; 2 with no rule proposed (human check).
- Clause ledger: Live Local Act as amended by ch. 2025-172 (CS/CS/SB 1730), ss. 125.01055(7) and 166.04151(7), F.S. 2025 (`rules/livelocal-sb1730-2025-clause-ledger.md`): 22 of 68 clauses modelled (12 of them with data NOT FOUND for at least one rule: the rule is wired, its input does not exist yet); 6 not modelled with rules; 40 with no rule proposed (human check).
- Clause ledger: Live Local Act as amended by ch. 2024-188 (CS/CS/SB 328), ss. 125.01055(7) and 166.04151(7), F.S. 2024 (`rules/livelocal-sb328-2024-clause-ledger.md`): 20 of 42 clauses modelled (12 of them with data NOT FOUND for at least one rule: the rule is wired, its input does not exist yet); 6 not modelled with rules; 16 with no rule proposed (human check).
<!-- make docs: clause-ledgers end -->

<!-- make docs: compiler-confidence begin (generated from code by tools/make_docs.py; run make docs, do not edit) -->
## Compiler confidence and match

Every kept proposal of the compiler gold evaluation (`evidence/compiler-accuracy.json`, written by `make compiler-eval`; 109 proposals, 29 matched to a gold rule), by the confidence the verifier gave it, with the 95% Wilson score interval of the matched share (AMENDMENT-A2 A2-11 Y7b). The bin edges are a design choice, no published source. Published whatever it shows; n per bin is small.

| confidence | n | matched | unmatched | matched share | 95% Wilson |
|---|---|---|---|---|---|
| 0.0-0.6 | 6 | 1 | 5 | 0.1667 | 0.0301-0.5635 |
| 0.6-0.7 | 0 | 0 | 0 | none | none |
| 0.7-0.8 | 1 | 0 | 1 | 0.0 | 0.0-0.7935 |
| 0.8-0.9 | 13 | 0 | 13 | 0.0 | 0.0-0.2281 |
| 0.9-1.0 | 89 | 28 | 61 | 0.3146 | 0.2275-0.417 |
<!-- make docs: compiler-confidence end -->

## 28. The demand ceiling: observed-permit floor, vacancy and group quarters (Sessions V20-check and V20-vac, 2026-11-22)
The demand ceiling of D-1.14 is set per county by b2p.ceiling and read by both run paths (the 2.x five-year limit and the 1.x yearly cap).
- **Identity.** BEBR households per year (the bebr-projections column `ceiling_units_per_year`, (medium_2030 - est_2025) / 5 / average household size 2025) x (1 - GQ share) / (1 - v). v = (B25004_002 + 003 + 004 + 005) / (B25002_002 + that sum) and GQ share = B26001_001 / B01003_001, ACS 2020-2024 5-year (rents-acs). A term whose cells are not in the store is 1, stamped NOT FOUND.
- **Floor.** The ceiling is never below observed permits (D-1.14): annual ceiling = max(identity, observed BPS units of the L full years before the origin / L). L is the BEBR projection step read from the projection columns (est_2025 to medium_2030 = 5). The forward origin is the year after the latest complete permit year in the store; a backtest at origin t reads years <= t - 1 only. The backtest read (b2p.ceiling.origin_bases, runs.origin_ceiling_bases, V20-backtest) also reads the BEBR identity and its ACS vacancy and group quarters terms only when their data.lock date is before January 1 of t (D-1.38); a later or undated bulletin is NOT FOUND for t and the floor alone is the ceiling. Alachua's bulletin is dated 2026-02-03 and its ACS 2026-01-29, so origins 2020 to 2025 use the floor alone: 1,653.2, 1,772.4, 1,996.2, 2,119.4, 2,129.8 and 2,015.8 units per year (BPS 2015-2019 to 2020-2024 over L = 5); the floor was above the BEBR identity at every origin, so the values equal the earlier origin read. A year is complete when every permits-bps row of it comes from an annual file (period 'annual'). A missing year, no projection columns or no period column applies no floor, stamped NOT FOUND.
- **Same years for the fit and the floor (team lead 2026-12-06, option A).** The statewide run fits each county on the last five full BPS years, 2021-2025 (atoms from the 2020F to 2024F PIN rolls, D-1.38), the same five years as the observed-permit floor. Before this, the fit used 2016-2019 while the floor used 2021-2025; in Clay (2026-12-06 run) BPS 2021-2025 was 76% above the 2016-2019 mean, so today sat far below the ceiling and the missing-middle headline (ceiling minus today) was mostly that gap, not the bill. Rolling origins still fit years up to t-1 only (D-1.8). Alachua's reference fitted file f3349e13 keeps 2016-2019 until it is refitted.
- **Five-year calibration (calibration fix 2026-12-07).** The smooth alphas are solved per draw so the five-year class units, the shock held over the five years (FI-8), equal 5 x the annual BPS target; the forecast reports that same five-year quantity. Before the fix the alphas matched the annual units (mean over the shock of P), and the five-year transform 1 - (1 - P)^5 with a held shock then gave less than 5 x the target (in Clay about 1,020 fewer homes on existing parcels over five years). The fitted file's `smooth_label` says which calibration it holds; a file with the old label is refused until it is refitted. The pick rule (max_g) alphas are unchanged (annual).
- **Record.** run.log has one line per county with the ceiling, the binding side (bebr or observed), the window and the totals; the run's ceilings input hash (D-1.38 vintage input) covers the ceiling used.
- **Alachua (DIAGNOSTIC).** BEBR column 1,389.2; identity 1,374.5 (v 0.05707, GQ share 0.06709); observed BPS 2021-2025 11,648, so the ceiling is 2,329.6 units per year (11,648 over five years), the observed side. The floor binds under every D-1.14 vacancy variant (without B25004_003 and _005: identity 1,364.2; with _008: 1,410.5; all vacant over all units: 1,417.5).
- **Alachua 2.x result after these changes (run 08d346a2, 1,024 draws, seed 42, fitted file f3349e13, beta 0; DIAGNOSTIC).** Five-year permits authorized, bill minus today, median (80% interval): missing-middle 4,345.7 (808.8 to 6,381.0), transit 3,432.4 (792.5 to 5,087.7); adu, fees and parking 0.0 (0.0 to 0.0). ADU lines (D-1.41, bill minus today, ADUs built): adu-benchmark 2.7 (1.9 to 3.4), missing-middle -8.5 (-19.8 to -3.1), transit -2.9 (-6.2 to -1.1), fees and parking 0.0; the two negative lines are the competing risk (redevelopment takes lots that would have added an ADU). The ceiling caps today or the bill in 80.9% of missing-middle draws and 58.3% of transit draws, so both are demand-limited (section 23); adu, fees and parking 6.7%. Uncapped five-year units: today 6,700.0 (4,164.2 to 10,839.2), missing-middle 19,138.2 (8,957.1 to 36,152.9), transit 12,745.9 (6,658.2 to 21,775.2). Beta sweep (0.0205 to 0.0820): missing-middle 3,697.8 down to 3,352.2, transit 2,833.7 down to 2,484.5, fees 129.2 up to 291.5, parking 19.4 up to 48.7, adu 0.0. The 63,478 atoms are those of run 08d346a2.
- **Alachua 1.x result (run 01406e66, seed 42, fl-2026q3).** 1.x limit: the 1.x model does not reproduce past permits. Its backtest gives 1.8 homes a year against 1,672.2 observed in 2015-2020, an error of -99.9% (a 1.x comparison; for 2.x this window is in-sample, since its fit years are 2016-2019) (section 18), so these are not headlines. adu-benchmark 4.8 (2.2 to 7.5), fees 1.8 (0.1 to 7.6), missing-middle 0.2 (0.0 to 3.4), parking 3.6 (1.3 to 6.0), transit 0.0. The adu-benchmark was -6.4 before the ADU size-cap fix of V20-check (an ADU size cap is a maximum; the benchmark's "at least 600 square feet are allowed" is a floor on the cap).

## 29. The 2.x rolling-origin backtest, a diagnostic (Session V20-rolling, lead decision 2026-11-22)
b2p.rolling scores the 2.x model on Alachua the way D-1.8 and D-4.8 (0) describe. It is a DIAGNOSTIC: never the sealed read (that stays for Phase S, statewide, under the approved pass rule), and never a stamp. Status: real scoring held for the Phase S sealed read (team lead 2026-11-22); no origin is scored on real data, and the code is tested on synthetic inputs only. Every output carries "diagnostic, not sealed; origins before 2024 pseudo-out-of-sample (prior-year NAL NOT FOUND)".
- **Origins.** 2020 to 2025 (vintage_build.SEALED). Origin t uses the {t-1}F PIN parcel set (b2p.fit_year.build, as the fit years), the origin-dated ceiling (runs.origin_ceiling_bases, section 28), and a fitted file whose fit years end before t. A file whose labels name a later fit year is refused (D-1.8). An origin without its refit is reported "not run" with the reason; the refits run in a quiet window the lead schedules.
- **Forecast.** Per draw at beta 0: the smooth rule's expected five-year units per class on the origin's today atoms over 5 (smooth.class_units with five, the quantity the fit calibrates). The 3-4 unit options take the pooled 2-4 intercept, as the engine does (hazard_run._smooth_alpha), so the two classes add to the pooled fit. The fitted new-plat line is added, and the draw is scaled down in proportion where it exceeds the origin's annual ceiling (estimate: the engine caps the total only).
- **Predictive (D-4.8 (0)).** Year-t buildings per class ~ the equal-weight mixture over draws of NegBin(units / upb, size 1 / nb_k). The fitted nb_k is k = 1 / r with r the NegBin size (fit_inputs NB_NOTE; variance mu + k mu^2), so the size is 1 / k, and k <= 0 is Poisson. upb is the fitted file's units per building. A class with no units per building is NOT FOUND and not scored.
- **Scores.** Randomized PIT with the registered seed (protocol pass_rule.pit.seed 20261116; one generator, origin by origin, classes in CLASSES order) and coverage of the central 80%. CRPS in units for the model and for the 5-year persistence ensemble (observed buildings t-5 to t-1, no NegBin noise), with the skill 1 - model / persistence. Coverage per block {2020-21, 2022-25}. The registered pooled rule (t interval at 0.90, margin [0.75, 0.85], skill lower end above 0) is applied and reported as "would pass the registered rule", never as passed.
- **In-sample window.** The 2.x fit years are 2016-2019, so a 2015-2020 window (the 1.x comparison of section 18) is in-sample for 2.x and is never shown as a 2.x backtest (rolling.window_label).
- **Run.** `uv run python tools/v20_rolling.py --out <folder> --real-ok --fitted 2020=<sha> ...` with B2P_DATA_DIR and B2P_DATA_LOCK at the store. Without --real-ok (or B2P_ROLLING_REAL=1) the tool refuses before reading anything and names the team-lead hold. With no fitted files every origin reports its refit reason (checked on the scratch store, 2026-11-22: ceilings 1,653.2 to 2,015.8, no origin run). Scoring six origins at 1,024 draws took 4.5 s (builder machine, load 30 to 72, not judged).

## 30. The questions the AI asks, skipped topics and a project's own questions (team lead approval 2026-11-25)

- **Cited list.** In pieces mode every piece of a bill is asked the 36 cited questions of `engine/b2p/compiler/questions.yaml` and the catch-all ("no question fits"). Each question cites a published codebook, index, federal form or Florida statute. The Draft rules page shows them in nine topics (`api/b2p_api/questions.py` TOPICS, the lead's grouping for reading; it never changes what is asked).
- **Skipped topics.** By default every topic is asked. A user may untick a topic's Ask box on the Draft rules page (stored as `skipped` in `projects/<id>/questions.json`); the next compile leaves that topic's questions out of every piece's prompt, so no rule is drawn for them. The page warns that a skipped topic can hide a change the bill makes, and the catch-all question is always asked.
- **Own questions.** A project may add up to 10 of its own questions (`projects/<id>/questions.json`), asked of every piece after the cited set. They cite nothing, since the user wrote them, and the compile log lists them as "Your question: ...". With an engine field the answer is locked to that field. Without one the rule is kept under the question's own id, flagged not consumed by the engine, and shown as Not modelled: it keeps its quote but cannot change the number of homes.
- **Prompt pieces-v6.** The parking question also offers `adu_parking_spaces`, and both the parking and the accessory dwelling unit questions say that a bar on requiring or increasing ADU parking is `adu_parking_spaces at_most 0`. Found on SB 184 (2025): under v5 the model wrote such a bar under a made-up field the engine never read. On the live redraft (2026-11-25) both bars came back as `adu_parking_spaces at_most 0`, held for the reviewer because 0 is not stated in the quote. The step 9 accuracy figures (workspace/step9/RESULTS.md) were measured on pieces-v5.
- **Prompt pieces-v7 (fix round 1, HB 399 live test, 2026-11-30).** The prompt asks for one rule per number a definition or condition states (a site size, a count of rooms or units, a share, a number of years), with threshold true when the number decides whether the rule applies; a limit on who or what a rule covers (only existing structures, only one class of applicant) is its own rule; and the bill's title summary is never a rule. A project's own question is answered only when the piece states the asked rule itself, and a yes or no answer is a JSON true or false. Why: on HB 399 (2026) the readers left the large destination resort thresholds (5 acres, 500 rooms, 70 percent occupancy) inside one text rule, dropped the "large destination resort only" limit of s. 163.31803(3), drew an approval_by_right rule from the title summary, and a yes/no question matched 7 of 8 pieces that held only a related rule (live-test-2026-11-30 BUG-17, BUG-18, BUG-22). With v7 code also skips the front matter piece, merges near-copy scope rules of one section, and holds for review every rule the engine reads, every yes/no rule, a rule naming a narrow class of applicant and a ban whose value reads against its words. The accuracy of pieces-v7 is not re-measured yet; the step 9 figures above are pieces-v5.
