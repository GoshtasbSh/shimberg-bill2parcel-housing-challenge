# Bill2Parcel deterministic engine: method

This page states how the deterministic engine turns a rules file, the baseline zoning
lookup and the assumption set into one row per parcel and option. Session 04 made it;
every formula, assumption key, provisional default and deviation from master plan
section 4 is listed here, and the code in `engine/b2p/` must match it.

Run it with `b2p run deterministic --counties 11 [--scenarios a,b] [--out workspace/runs]`.
The five benchmark rules files run when `--scenarios` is left out.

## 1. Inputs

- Parcels: the `parcels` view of the store (`$B2P_DATA_DIR/b2p.duckdb`), read once per
  run for the named DOR counties, 22 columns, ordered by every column (`ORDER BY ALL`)
  so the row order never depends on the store's insert order.
- Rules files: `rules/<id>.yaml`. Only `approved` and `edited` rules apply; a file with
  a `pending` rule is refused (not runnable).
- Baseline zoning: `assumptions/baseline-zoning.yaml`, one row per jurisdiction and
  zoning class (Session V12, D-1.40), the district holding the most verified parcels of
  that class there; generated from `layers/zoning-rules/rules.yaml` by
  `uv run python -m b2p.baseline_build`. A value NOT FOUND for a jurisdiction runs as
  the class PROXY (labelled), ADUs with no ordinance found run as two arms. The section
  9 table below is the retired Session 04 per-class table, kept as history.
- Assumption set: `assumptions/fl-2026q3.yaml` (version 1.3.0). Every number the engine
  uses that is not a parcel value, a baseline value or a rule value is a key there
  (section 8). Engine code holds no provisional default: the settings objects
  (`EligibilitySettings`, `EnvelopeSettings`, `ProFormaSettings`) have no default
  values and are built with `from_assumptions`, which raises `ValueError` naming every
  missing key (`b2p.scenario.setting_values`).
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
the listed county FIPS, a municipality scope the listed place GEOIDs. Outside the scope
the bill values are exactly today's values.

Today has no rule and no exemption, so it is computed once per run and shared by every
scenario.

## 3. Eligibility (status per parcel and option)

Options: keep, adu, duplex, triplex_fourplex, small_apartments, transit_multifamily.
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

`units = min(U_cap, U_den, U_vol, U_max)` when that is at least `min_units_<option>`,
else 0. `fit_limit` names the binding limit (first of cap, density, volume,
option_max that equals the units), or missing, no_stop, below_min. Floors use a
relative slack of 1e-9 so 2.0000000000000004 and 1.9999999999999998 floor to 2.

ADU: it fits when `A x c - living_area / existing_stories >= max(adu_min_size_sqft,
unit_sqft_adu)` (one-story footprint beside the house); then `units = adu_per_lot`.

## 5. Pro forma (value, cost, residual, feasibility)

For each option with `u` units on one side, rent `r` = the parcel's monthly rent column
of `bedrooms_adu` (ADU) or `bedrooms_multi` (unit options), `m` = `total_millage`:

```
V = (u x r x 12 x (1 + rent_premium_new_build) x (1 - vacancy_rate)
      x (1 - operating_expense_share) - u x (flood + w x wind)) / (cap_rate + m / 1000)
      (V14b D-1.18: operating_expense_share excludes insurance; flood = NFIP
      sum(policyCost) / sum(policyCount) per county and occupancy group, multi-unit
      codes 15 and 16 only (whole-building 2, 3, 12, 13 not per unit), wind = OIR
      homeowners average incl. wind, w = wind_insurance_multiplier; for_sale values
      are not reduced)
K = u x unit_sqft x hard_cost_per_sqft x (1 + soft_cost_share)
F = u x fee x fee_multiplier
P = spaces x cost_per_space
R = review_cost_discretionary_usd when the path is not by right, else 0
I = u x (flood + w x wind) per year (reported; an operating cost, not in C)
C = K + F + P + R
residual = V - C x (1 + builder_margin)
feasible = computed and residual >= T
```

- `unit_sqft` is `unit_sqft_adu` or `unit_sqft_multi`.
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
  qualified-sale / just value ratio of the DOR sales data file (SDF); the SDF is not
  in the data, so `s` is NOT FOUND and the floor uses just value as is (`s` = 1, run.json
  `acquisition.sale_just_ratio_note`: "sale/just ratio NOT FOUND, floor uses just
  value"); the 30-sale minimum and the RPC / state shrink come with the SDF.
  `demolition_cost_per_sqft` is 0 (NOT FOUND for Alachua), so every teardown row has
  `demolition_not_included` true ("demolition cost not included").
- Not computed (`computed` false, every number 0, `feasible` false, both clip flags
  `not_computed`): units 0, rent or millage NULL or negative, `cap_rate + m/1000` not
  above 0, and for unit options a NULL just value, unknown living area or a deed stamp
  rate NOT FOUND for the county.

Break-even multipliers (closed form; the residual is linear in each):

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
  Parquet and funnel files (the run id differs: it holds the start time).

## 8. Every assumption key (fl-2026q3 1.6.0)

Generated from `assumptions/fl-2026q3.yaml`; the YAML is the source of truth. A source
kind `estimate` is an unverified estimate. The take-up keys and the two HUD and Florida
Housing edition keys are read by later sessions, not by the deterministic engine;
`interest_rate` is not read (section 10); the Session 05 draws record it but do not
consume it (section 13).

| key | value | unit | step | source | reference | note |
|---|---|---|---|---|---|---|
| `hard_cost_per_sqft` | 200 | USD per sqft | pro_forma | estimate | none | estimate, calibrate in Session 06 |
| `soft_cost_share` | 0.25 | ratio | pro_forma | estimate | none | estimate, calibrate in Session 06 |
| `builder_margin` | 0.15 | ratio | pro_forma | estimate | none | estimate, calibrate in Session 06 |
| `cap_rate` | 0.055 | ratio | pro_forma | estimate | none | estimate, calibrate in Session 06 |
| `interest_rate` | 0.07 | ratio | pro_forma | estimate | none | estimate, calibrate in Session 06 |
| `rent_premium_new_build` | 0.1 | ratio | pro_forma | estimate | none | estimate, calibrate in Session 06 |
| `market_rent_fmr_fiscal_year` | 2,027 | HUD fiscal year of the Fair Market Rents each parcel takes from the rents-hud layer | pro_forma | citation (verified) | HUD FY2027 Fair Market Rents, county file https://www.huduser.gov/portal/datasets/fmr/fmr2027/FY27_FMRs.xlsx and Small Area file https://www.huduser.gov/portal/datasets/fmr/fmr2027/FY27_safmrs.xlsx, effective 2026-10-01 (91 FR 56156); opened 2026-10-04 | rents are per parcel in the rents-hud layer (ZIP Small Area FMR, else county FMR); this key names the edition read |
| `income_rent_limits_year` | 2,026 | year of the Florida Housing income and rent limits each parcel takes from the income-limits-fhfc layer | pro_forma | citation (verified) | Florida Housing Finance Corporation 2026 income and rent limits PDF, header "HUD release: 5/1/2026, Effective: 5/1/2026", https://www.floridahousing.org/docs/default-source/developers-and-property-managers/compliance/limits/florida-housing-rental-programs---2026-income-and-rent-limits-(eff-5-1-2026).pdf?sfvrsn=21bc8923_1; opened 2026-10-04 | limits are per county in the income-limits-fhfc layer; not for public display without Florida Housing written consent |
| `take_up_rate_adu` | 0.0058 (lognormal_bounds p10 0.0048, p90 0.0070) | share of feasible units per year | take_up | estimate | evidence/studies.yaml: ca_adu_2016_2025, vancouver_laneway_2009, seattle_adu_2019 | Session 06: adu option; bounds = lowest and highest implied rate of the verified ADU studies; edit p10 and p90, keep value near sqrt(p10 x p90) |
| `take_up_rate_missing_middle` | 0.00055 (lognormal_bounds p10 0.0002, p90 0.0015) | share of feasible units per year | take_up | estimate | evidence/studies.yaml: ca_sb9_2021_2025, edmonton_zbr_2024, portland_rip_2021, minneapolis_2040, houston_lot_size_1998 | Session 06: duplex and triplex_fourplex; bounds = lowest and highest implied rate of the verified missing middle studies |
| `take_up_rate_multifamily` | 0.01 (lognormal_bounds p10 0.0041, p90 0.0245) | share of feasible units per year | take_up | estimate | evidence/studies.yaml: live_local_2023_2026, auckland_implied_rate | Session 06: small_apartments and transit_multifamily; research prior (median 1%/yr, log sigma 0.7), no verified study carries a multifamily rate; the two studies are context |
| `take_up_ramp` | [0.2, 0.5, 0.8, 1, 1] | share of plateau | take_up | estimate | research-notes/03-evidence-notes.md, Recommended priors | estimate, calibrate in Session 06; the year-5 value extends the 4-step prior |
| `completion_lag_years_adu` | 1 | years | take_up | estimate | none | estimate, calibrate in Session 06 |
| `completion_lag_years_missing_middle` | 2 | years | take_up | estimate | none | estimate, calibrate in Session 06 |
| `completion_lag_years_multifamily` | 3 | years | take_up | estimate | none | estimate, calibrate in Session 06 |
| `local_veto_probability` | 0.1 | probability | take_up | estimate | none | estimate, calibrate in Session 06 |
| `demand_ceiling_enabled` | true | switch | take_up | estimate | none | estimate, calibrate in Session 06 |
| `operating_expense_share` | 0.3 | share of effective gross rent, excluding insurance | pro_forma | estimate | Terner Center Housing Policy Simulator operating expense parameter, per project research notes | excluding insurance (TL9, V14b); whether Terner's 0.30 includes insurance is NOT FOUND (N7); provisional default, user to review (S04); estimate |
| `vacancy_rate` | 0.05 | share of gross rent | pro_forma | estimate | Terner Center Housing Policy Simulator vacancy parameter, per project research notes | provisional default, user to review (S04); estimate |
| `demolition_cost_per_sqft` | 0 | USD per sqft of existing living area | pro_forma | estimate | Session 04 research B: Alachua and Gainesville demolition cost per sqft NOT FOUND (read 2026-10-10) | provisional default, user to review (S04); NOT FOUND for Alachua, so 0 and every teardown row is flagged demolition cost not included; candidates for the UI setting: 10.50 or 4.26665 USD per sqft, Town of Davie ITB RM-22-64 tabulation 2022 (https://www.davie-fl.gov/DocumentCenter/View/18877), Broward 2022 single bid, not Alachua |
| `parking_cost_surface_per_space` | 6,600 | USD per space | pro_forma | estimate | Terner Center Housing Policy Simulator surface parking cost, per project research notes | provisional default, user to review (S04); estimate; used for adu, duplex and triplex_fourplex |
| `parking_cost_structured_per_space` | 35,500 | USD per space | pro_forma | estimate | Terner Center Housing Policy Simulator structured parking cost, per project research notes | provisional default, user to review (S04); estimate; used for small_apartments and transit_multifamily |
| `review_cost_discretionary_usd` | 6,942 | USD per project | pro_forma | estimate | Gainesville Code of Ordinances Appendix A Schedule of Fees, LAND DEVELOPMENT CODE (2) c. Zoning map change $4,514.50 plus d.3 Rapid plan review $2,427.50, https://library.municode.com/fl/gainesville/codes/code_of_ordinances?nodeId=APXASCFERACH (read 2026-10-10) | provisional default, user to review (S04); derived estimate, the sum of two cited Gainesville fees for a project that is not by right; alternative for the UI setting: Alachua County rezoning, special use permit or special exception $5,900 (Development Services Fee Schedule FY2027, https://growth-management.alachuacounty.us/Development/DevelopmentServicesFeeSchedule); a 50 percent reduction applies in the Gainesville enterprise zone and County NE and SE urban clusters (not modeled); excludes consultant, survey, advertising and impact fees |
| `unit_sqft_adu` | 600 | sqft per unit | pro_forma | citation (verified) | Housing Challenge handbook https://housingchallenge.turnout.rocks/handbook.html (fetched 2026-10-04), Benchmark Policy Scenarios, 1. Accessory Dwelling Units (ADUs): Assume detached and semi-detached ADUs of at least 600 square feet are allowed, and no additional parking is required. | provisional default, user to review (S04); the benchmark minimum size |
| `unit_sqft_multi` | 1,000 | sqft per unit | pro_forma | estimate | MBTA Communities compliance model unit size convention, per project research notes | provisional default, user to review (S04); estimate |
| `bedrooms_adu` | 1 | bedrooms per unit | pro_forma | estimate | none | provisional default, user to review (S04); estimate; picks the 1-bedroom rent |
| `bedrooms_multi` | 2 | bedrooms per unit | pro_forma | estimate | none | provisional default, user to review (S04); estimate; picks the 2-bedroom rent |
| `breakeven_multiplier_min` | 0.1 | ratio | pro_forma | estimate | none | provisional default, user to review (S04); estimate; lower clip of the break-even multipliers |
| `breakeven_multiplier_max` | 10 | ratio | pro_forma | estimate | none | provisional default, user to review (S04); estimate; upper clip of the break-even multipliers |
| `base_use_codes_adu` | [1] | DOR land use codes | eligibility | estimate | Florida Department of Revenue 2026 NAL Users Guide, DOR land use codes (000 Vacant Residential, 001 Single Family, 002 Mobile Homes, 008 Multi-family fewer than 10 units), as listed in layers/zoning-proxy/lookup.yaml | provisional default, user to review (S04); estimate; an ADU goes beside a single family house (001); codes are written as numbers, 1 is 001 |
| `base_use_codes_duplex` | [0, 1, 2] | DOR land use codes | eligibility | estimate | Florida Department of Revenue 2026 NAL Users Guide, DOR land use codes (000 Vacant Residential, 001 Single Family, 002 Mobile Homes, 008 Multi-family fewer than 10 units), as listed in layers/zoning-proxy/lookup.yaml | provisional default, user to review (S04); estimate; duplex rebuilds a vacant residential, single family or mobile home lot (000, 001, 002) |
| `base_use_codes_triplex_fourplex` | [0, 1, 2] | DOR land use codes | eligibility | estimate | Florida Department of Revenue 2026 NAL Users Guide, DOR land use codes (000 Vacant Residential, 001 Single Family, 002 Mobile Homes, 008 Multi-family fewer than 10 units), as listed in layers/zoning-proxy/lookup.yaml | provisional default, user to review (S04); estimate; triplex_fourplex rebuilds a vacant residential, single family or mobile home lot (000, 001, 002) |
| `base_use_codes_small_apartments` | [0, 1, 2, 8] | DOR land use codes | eligibility | estimate | Florida Department of Revenue 2026 NAL Users Guide, DOR land use codes (000 Vacant Residential, 001 Single Family, 002 Mobile Homes, 008 Multi-family fewer than 10 units), as listed in layers/zoning-proxy/lookup.yaml | provisional default, user to review (S04); estimate; small_apartments rebuilds a vacant or small residential lot, including multi-family fewer than 10 units (000, 001, 002, 008) |
| `base_use_codes_transit_multifamily` | [0, 1, 2, 8] | DOR land use codes | eligibility | estimate | Florida Department of Revenue 2026 NAL Users Guide, DOR land use codes (000 Vacant Residential, 001 Single Family, 002 Mobile Homes, 008 Multi-family fewer than 10 units), as listed in layers/zoning-proxy/lookup.yaml | provisional default, user to review (S04); estimate; transit_multifamily rebuilds a vacant or small residential lot, including multi-family fewer than 10 units (000, 001, 002, 008) |
| `vacant_use_codes` | [0] | DOR land use codes | eligibility | estimate | Florida Department of Revenue 2026 NAL Users Guide, DOR land use codes (000 Vacant Residential, 001 Single Family, 002 Mobile Homes, 008 Multi-family fewer than 10 units), as listed in layers/zoning-proxy/lookup.yaml | provisional default, user to review (S04); estimate; a NULL living area on these codes means no dwelling (0 sqft), not a missing input; in Alachua the NAL living area is NULL on 8,279 of 8,286 code 000 parcels (S04 count) |
| `min_units_duplex` | 2 | units per lot | eligibility | estimate | Census Bureau Building Permits Survey structure classes (1 unit, 2 units, 3 and 4 units, 5 units or more), per project research notes | provisional default, user to review (S04); estimate; fewest units that make duplex |
| `min_units_triplex_fourplex` | 3 | units per lot | eligibility | estimate | Census Bureau Building Permits Survey structure classes (1 unit, 2 units, 3 and 4 units, 5 units or more), per project research notes | provisional default, user to review (S04); estimate; fewest units that make triplex_fourplex |
| `min_units_small_apartments` | 5 | units per lot | eligibility | estimate | Census Bureau Building Permits Survey structure classes (1 unit, 2 units, 3 and 4 units, 5 units or more), per project research notes | provisional default, user to review (S04); estimate; fewest units that make small_apartments |
| `min_units_transit_multifamily` | 5 | units per lot | eligibility | estimate | Census Bureau Building Permits Survey structure classes (1 unit, 2 units, 3 and 4 units, 5 units or more), per project research notes | provisional default, user to review (S04); estimate; fewest units that make transit_multifamily |
| `max_units_duplex` | 2 | units per lot | envelope | estimate | Census Bureau Building Permits Survey structure classes (1 unit, 2 units, 3 and 4 units, 5 units or more), per project research notes | provisional default, user to review (S04); estimate; most units of duplex: Census class 2 units |
| `max_units_triplex_fourplex` | 4 | units per lot | envelope | estimate | Census Bureau Building Permits Survey structure classes (1 unit, 2 units, 3 and 4 units, 5 units or more), per project research notes | provisional default, user to review (S04); estimate; most units of triplex_fourplex: Census class 3 and 4 units |
| `max_units_small_apartments` | 9 | units per lot | envelope | estimate | Census Bureau Building Permits Survey structure classes (1 unit, 2 units, 3 and 4 units, 5 units or more), per project research notes | provisional default, user to review (S04); estimate; most units of small_apartments: DOR use code 008 is multi-family fewer than 10 units; ACS structure class 5 to 9 |
| `max_units_transit_multifamily` | 0 | units per lot | envelope | estimate | none | provisional default, user to review (S04); estimate; most units of transit_multifamily: 0 means no option maximum (unit caps, density and volume still apply) |
| `coverage_not_found` | 1 | share of lot area | envelope | estimate | none | provisional default, user to review (S04); estimate; lot coverage used where the baseline or rule lot coverage is NOT FOUND (1.0 is the whole lot) |
| `stories_not_found` | 1 | stories | envelope | estimate | none | provisional default, user to review (S04); estimate; story limit used where the baseline or rule height is NOT FOUND (the lowest building) |
| `existing_stories` | 1 | stories | envelope | estimate | none | provisional default, user to review (S04); estimate; stories of the existing house, turning its living area into a footprint for the ADU fit test |
| `adu_per_lot` | 1 | ADUs per lot | envelope | estimate | none | provisional default, user to review (S04); estimate; ADUs that one lot holds when an ADU fits |
| `parking_not_found` | 0 | parking spaces per unit | pro_forma | estimate | none | provisional default, user to review (S04); estimate; spaces per unit where the parking minimum has no value (no rule and NOT FOUND baseline) |
| `structured_parking_adu` | false | switch | pro_forma | estimate | none | provisional default, user to review (S04); estimate; true prices adu parking at parking_cost_structured_per_space, false at parking_cost_surface_per_space (surface for the small options, structured for 5 units or more) |
| `structured_parking_duplex` | false | switch | pro_forma | estimate | none | provisional default, user to review (S04); estimate; true prices duplex parking at parking_cost_structured_per_space, false at parking_cost_surface_per_space (surface for the small options, structured for 5 units or more) |
| `structured_parking_triplex_fourplex` | false | switch | pro_forma | estimate | none | provisional default, user to review (S04); estimate; true prices triplex_fourplex parking at parking_cost_structured_per_space, false at parking_cost_surface_per_space (surface for the small options, structured for 5 units or more) |
| `structured_parking_small_apartments` | true | switch | pro_forma | estimate | none | provisional default, user to review (S04); estimate; true prices small_apartments parking at parking_cost_structured_per_space, false at parking_cost_surface_per_space (surface for the small options, structured for 5 units or more) |
| `structured_parking_transit_multifamily` | true | switch | pro_forma | estimate | none | provisional default, user to review (S04); estimate; true prices transit_multifamily parking at parking_cost_structured_per_space, false at parking_cost_surface_per_space (surface for the small options, structured for 5 units or more) |
| `not_found_as_missing_input` | true | switch | eligibility | estimate | none | lead recommendation approved by user 2026-10-10; set false to use the *_not_found fallbacks; provisional default, user to review (S04) |
| `histogram_bins` | 200 | bins per axis | take_up | estimate | none | provisional default, user to review (S05); change in the UI settings; log-spaced bins per axis of the break-even cost and rent histograms over [breakeven_multiplier_min, breakeven_multiplier_max]; 1.0 is always an exact edge |
| `option_choice_max_surplus` | true | switch | take_up | estimate | none | provisional default, user to review (S05); change in the UI settings; true counts each parcel once under the option with the largest surplus at defaults, residual minus the pro forma threshold (0 for an ADU, just value plus any demolition otherwise; ties to fewer units), false under the option with the most units |
| `simulation_draws` | 1,000 | draws | take_up | estimate | none | provisional default, user to review (S05); change in the UI settings; number of Sobol draws per run (the CLI flag --draws overrides it); 1000 is not a power of two, so the engine draws 1024 and keeps the first 1000 |
| `simulation_draws_max` | 100,000 | draws | take_up | estimate | none | provisional default, user to review (S05); change in the UI settings; the most draws a run may ask for (the --draws flag, simulation_draws, or a manifest given to reproduce); a larger count is refused before anything runs, so a crafted manifest cannot exhaust memory |
| `simulation_seed` | 42 | seed | take_up | estimate | none | provisional default, user to review (S05); change in the UI settings; seed of the scrambled Sobol draws (the CLI flag --seed overrides it); the same seed and inputs give the same results |
| `veto_expected_value` | true | switch | take_up | estimate | none | provisional default, user to review (S05); change in the UI settings; true applies the local veto as an expected reduction, permits x (1 - local_veto_probability) per county per draw; false (a yes or no veto draw per county) is reserved and refused until built |
| `no_estimate_county_share` | 0.5 | share of in-scope parcels | take_up | estimate | none | provisional default, user to review (S05); change in the UI settings; a county shows no estimate (its reason instead of numbers, and it is left out of the state totals) when at least this share of its in-scope parcels have the status no_estimate under the bill, such as Monroe under the critical state concern exemption; must lie above 0 and at most 1 |
| `simulation_horizon_years` | 5 | years | take_up | estimate | none | provisional default, user to review (S05); change in the UI settings; years of take-up a simulation run covers (the run manifest allows 5 or 10); lead ruling 7 runs five years, the ten-year horizon is optional and not tested yet |
| `simulation_counties_per_chunk` | 4 | counties per chunk | take_up | estimate | none | provisional default, user to review (S05); change in the UI settings; counties a simulation run reads and runs at once (the CLI flag --chunk overrides it); results do not depend on it, only memory and time do; Session 05 WP6 measures it on the Alachua sample |
| `backtest_first_year` | 2015 | calendar year | take_up | estimate | none | provisional default, user to review (S06); window of the Census permits backtest: first year whose observed permits are averaged (section 18) |
| `backtest_last_year` | 2025 | calendar year | take_up | estimate | none | provisional default, user to review (S06); window of the Census permits backtest: last year whose observed permits are averaged; 2025 is the latest annual county file in permits-bps |

## 9. Provisional defaults (provisional default, user to review)

Every value below is explained for housing-policy experts, with the question to ask
them and where to change it, in [`docs/defaults-review.md`](defaults-review.md).
The user said "use default for now" (2026-10-10). Each value below is a provisional
default, user to review; each is a key in `assumptions/fl-2026q3.yaml` with the note
"provisional default, user to review (S04)" and may be changed there or in the UI
settings panel, never in engine code. The engine fails loudly when one is missing.
Session V13 removed `adu_fee_per_unit_usd` (the handbook $50,000 charged to every
ADU): an ADU's fee is now its impact-fee known_sum, which no Alachua row gives for the
adu housing type, so every ADU fee is flagged incomplete (`fee_complete` false).

| key | value | consumer | source kind | status |
|---|---|---|---|---|
| `operating_expense_share` | 0.3 | pro_forma | estimate | excluding insurance (TL9); provisional default, user to review |
| `vacancy_rate` | 0.05 | pro_forma | estimate | provisional default, user to review |
| `demolition_cost_per_sqft` | 0 | pro_forma | estimate | provisional default, user to review |
| `parking_cost_surface_per_space` | 6,600 | pro_forma | estimate | provisional default, user to review |
| `parking_cost_structured_per_space` | 35,500 | pro_forma | estimate | provisional default, user to review |
| `review_cost_discretionary_usd` | 6,942 | pro_forma | estimate | provisional default, user to review |
| `unit_sqft_adu` | 600 | pro_forma | citation | provisional default, user to review |
| `unit_sqft_multi` | 1,000 | pro_forma | estimate | provisional default, user to review |
| `bedrooms_adu` | 1 | pro_forma | estimate | provisional default, user to review |
| `bedrooms_multi` | 2 | pro_forma | estimate | provisional default, user to review |
| `breakeven_multiplier_min` | 0.1 | pro_forma | estimate | provisional default, user to review |
| `breakeven_multiplier_max` | 10 | pro_forma | estimate | provisional default, user to review |
| `base_use_codes_adu` | [1] | eligibility | estimate | provisional default, user to review |
| `base_use_codes_duplex` | [0, 1, 2] | eligibility | estimate | provisional default, user to review |
| `base_use_codes_triplex_fourplex` | [0, 1, 2] | eligibility | estimate | provisional default, user to review |
| `base_use_codes_small_apartments` | [0, 1, 2, 8] | eligibility | estimate | provisional default, user to review |
| `base_use_codes_transit_multifamily` | [0, 1, 2, 8] | eligibility | estimate | provisional default, user to review |
| `vacant_use_codes` | [0] | eligibility | estimate | provisional default, user to review |
| `min_units_duplex` | 2 | eligibility | estimate | provisional default, user to review |
| `min_units_triplex_fourplex` | 3 | eligibility | estimate | provisional default, user to review |
| `min_units_small_apartments` | 5 | eligibility | estimate | provisional default, user to review |
| `min_units_transit_multifamily` | 5 | eligibility | estimate | provisional default, user to review |
| `max_units_duplex` | 2 | envelope | estimate | provisional default, user to review |
| `max_units_triplex_fourplex` | 4 | envelope | estimate | provisional default, user to review |
| `max_units_small_apartments` | 9 | envelope | estimate | provisional default, user to review |
| `max_units_transit_multifamily` | 0 | envelope | estimate | provisional default, user to review |
| `coverage_not_found` | 1 | envelope | estimate | provisional default, user to review |
| `stories_not_found` | 1 | envelope | estimate | provisional default, user to review |
| `existing_stories` | 1 | envelope | estimate | provisional default, user to review |
| `adu_per_lot` | 1 | envelope | estimate | provisional default, user to review |
| `parking_not_found` | 0 | pro_forma | estimate | provisional default, user to review |
| `structured_parking_adu` | false | pro_forma | estimate | provisional default, user to review |
| `structured_parking_duplex` | false | pro_forma | estimate | provisional default, user to review |
| `structured_parking_triplex_fourplex` | false | pro_forma | estimate | provisional default, user to review |
| `structured_parking_small_apartments` | true | pro_forma | estimate | provisional default, user to review |
| `structured_parking_transit_multifamily` | true | pro_forma | estimate | provisional default, user to review |
| `not_found_as_missing_input` | true | eligibility | estimate | provisional default, user to review |
| `histogram_bins` | 200 | simulation (histograms) | estimate | provisional default, user to review (S05) |
| `option_choice_max_surplus` | true | simulation (histograms) | estimate | provisional default, user to review (S05) |
| `simulation_draws` | 1,000 | simulation (draws) | estimate | provisional default, user to review (S05) |
| `simulation_draws_max` | 100,000 | simulation (run and reproduce) | estimate | provisional default, user to review (S05) |
| `simulation_seed` | 42 | simulation (draws) | estimate | provisional default, user to review (S05) |
| `veto_expected_value` | true | simulation (take-up) | estimate | provisional default, user to review (S05) |
| `no_estimate_county_share` | 0.5 | aggregation (county flags) | estimate | provisional default, user to review (S05) |
| `simulation_horizon_years` | 5 | simulation (take-up horizon) | estimate | provisional default, user to review (S05) |
| `simulation_counties_per_chunk` | 4 | simulation run (county chunks) | estimate | provisional default, user to review (S05) |

Baseline zoning values (`assumptions/baseline-zoning.yaml` 1.0.0, read 2026-10-10)
marked `estimate` or `derived` are also provisional defaults, user to review; each
value's URL and quote are in the YAML. NOT FOUND makes an option that needs the value a
missing input (switch `not_found_as_missing_input` true, section 3); with the switch
false the option is `not_allowed` (unit cap, ADU allowed) or takes the settings
fallback above (coverage, stories, parking).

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

| section 4 says | the engine does | reason |
|---|---|---|
| Pro forma value uses "taxes" | taxes enter as millage on value: the cap rate becomes `cap_rate + total_millage / 1000` | a property tax proportional to value capitalizes exactly that way; no separate tax line can double count it |
| Value uses "insurance when connected" | insurance is 0 with source `none` | the property-insurance layer ships as proposed (no fetch script); the line exists so a later layer fills it |
| Default set includes interest rate | `interest_rate` is not read | section 4's pro forma has no financing term (cost, value, residual after margin); adding one would be a new method |
| Cost from hard cost, soft share, fees and parking | adds `R`, the discretionary review cost, where the path is not by right | the bills and benchmarks change by-right approval; without a cost for review, the by-right rules would change nothing in the numbers |
| Threshold is existing value plus demolition for teardowns | V13 D-1.16: acquisition (just value x the SDF sale / just ratio, NOT FOUND, so just value) plus the deed stamp tax (s.201.02(1)(a), 70 cents per $100) plus demolition; demolition is 0 USD per sqft and every teardown row is flagged `demolition cost not included` | no Alachua or Gainesville demolition cost per sqft was found (NOT FOUND, research B, 2026-10-10); the threshold is the just value until the user sets a value |
| Break-even cost and rent multipliers stored | both clipped to [0.1, 10] with a flag; the cost multiplier scales hard and soft cost only | an unclipped multiplier is inf over a zero denominator; fees, parking and review are policy values a bill changes, not construction cost |
| Eligibility tests exemptions for critical state concern, historic and flood zones | critical state concern and flood zone apply; `exempt_historic` is a registry field the engine accepts but does not apply | there is no historic district layer; historic parcels are counted as eligible (limitation) |
| Envelope from lot size, coverage, stories and minimum lot per unit | also the per-lot unit caps, maximum density, transit density bonus near a stop and an option unit range (`min_units_*`, `max_units_*`); an ADU fits by footprint | the registry fields a rules file sets (caps, density) must change the units, and an option such as triplex_fourplex has a unit range by definition |
| Run manifest with draws, seed, horizon, layer snapshots | the deterministic `run.json` keeps its own shape; the Session 05 simulation run writes `manifest.json` as the run manifest, with input and output hashes added (section 16) | Session 04 is deterministic; a RunManifest needs draws above 0 (ledger ruling) |
| Parcel results with probability of profit | not written | probability of profit needs the Session 05 draws |
| Baseline is local zoning | one district per zoning class (the district with the most verified Alachua parcels in it) | the zoning layer gives a class, not every district's limits; values are per class until per-district rows are added |
| Pro forma rent | HUD Fair Market Rent per parcel (Small Area by ZIP, else county), bedrooms set by `bedrooms_adu` and `bedrooms_multi` | the rents-hud layer is the connected market rent source |
| Parcel results per option | today columns other than allowed, status, units and feasible are in `today.parquet`, row for row, not repeated in every scenario file | today is the same for every scenario; writing it once saves four repeated copies of the today columns per run of five scenarios (section 11) |

## 11. Performance (Alachua, 107,934 parcels, five benchmarks)

The parcels view is read once (22 columns, Arrow). Every step is numpy or Arrow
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

The simulation never reads parcels. `engine/b2p/histograms.py` (`build`) reads one
deterministic run folder once and condenses it into per-stratum histograms; every draw
afterwards works on those.

- One option per parcel and side. Among the options that are allowed and have units
  that fit (units above 0), a computed option beats one that is not computed (no
  multipliers); then, with `option_choice_max_surplus` true, the largest surplus at
  default assumptions wins and a tie goes to fewer units; with it false, the most
  units win and a tie goes to the larger surplus. A full tie keeps the earlier option
  in the order adu, duplex, triplex_fourplex, small_apartments, transit_multifamily.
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
  scenario `today`.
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
  also stores every distinct (break-even cost, break-even rent) point with its summed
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

## 13. Draws and take-up (Session 05; per-option rates Session 06)

`engine/b2p/draws.py` turns the assumption set into draws and the draws into permits
and completions per year. Every number it uses is a key in `assumptions/fl-2026q3.yaml`.

- Draws: scrambled Sobol points from `scipy.stats.qmc.Sobol` (LMS plus digital shift
  scrambling), seeded by `simulation_seed`, one column per stochastic assumption in
  file order (today: `hard_cost_per_sqft`, `soft_cost_share`, `builder_margin`,
  `cap_rate`, `interest_rate`, `rent_premium_new_build`, `take_up_rate_adu`,
  `take_up_rate_missing_middle`, `take_up_rate_multifamily`, `local_veto_probability`;
  ten columns since Session 06, eight before, so the Sobol points of every column
  differ from Session 05 runs at the same seed). For `simulation_draws` = n the engine draws the next power
  of two at or above n (1,024 for 1,000) and keeps the first n, so scipy never warns
  about balance and the first n points do not depend on how many more were drawn. One
  draw and seed 0 work; any whole seed of at least 0 works, also a very large one.
- Point to value (z is the standard normal quantile of the point u, which is kept
  inside (2^-53, 1 - 2^-53) so z is finite): `lognormal_pct` gives value x exp(sigma z)
  with sigma = spread_pct / 100 (a 20 percent spread puts the 10th and 90th
  percentiles at 0.774 and 1.292 of the value); `normal_abs` gives value + spread x z,
  floored at the smallest positive number; `uniform` gives low + u (high - low);
  `lognormal_bounds` (Session 06) gives exp(m + s z) with m = (ln p10 + ln p90) / 2 and
  s = (ln p90 - ln p10) / (2 x 1.2816), 1.2816 being the normal 90th percentile, so
  u = 0.1 maps to p10, u = 0.9 to p90 and the median is sqrt(p10 x p90). Its key's
  `value` is the deterministic-pass figure and must lie in [p10, p90]; p10 must be
  above 0 and below p90 (the loader refuses otherwise, naming the key).
  The three take-up rates and `local_veto_probability` are clipped to [0, 1].
- Draw to multipliers (lead ruling 3). Cost multiplier = hard x (1 + soft) x (1 +
  margin) at the draw over the same at defaults. Rent multiplier (Session V13, D-1.36)
  = (1 + premium) / (1 + premium at default) x (cap0 + m / 1000) / (cap + m / 1000),
  cap0 the cap rate at default, cap the cap rate at the draw, m the atom's
  `total_millage` (an exact atom key, so each atom is read at its own factor). Before
  V13 the factor was cap0 / cap at every parcel; run.json and the simulation manifest
  log the method (`cap_fix`), and the manifest the old method's median feasible units
  per group beside the new. The simulation
  reads feasibility by comparing these with the Session 04 break-even multipliers
  (section 5, `proforma.py`: cost multiplier = ((value - threshold) / (1 + margin) -
  other cost) / hard and soft cost; rent multiplier = (threshold + total cost x (1 +
  margin)) / value, where other cost is fees, parking, review and insurance).
  - Exact: hard cost and soft share scale `cost_hard_soft` linearly, so a draw that moves
    only these two is exact. The rent premium scales value linearly, so a draw that
    moves only the premium is exact. The threshold (acquisition floor) holds no drawn
    key, so it is exact at every draw. The cap rate moves value by exactly (cap0 + m /
    1000) / (cap + m / 1000) per atom (V13 D-1.36), so a draw that moves only the cap
    rate is exact too (test: brute pro forma at the cap's p10, median and p90 against
    the atom path, relative difference at most 1e-12).
  - Approximate (documented): the margin multiplies the whole cost (hard and soft plus
    other cost), but the cost multiplier puts the margin change on hard and soft cost
    only; at a margin above default the true cost is higher by other cost x (margin at
    the draw - margin at default). This is exact when the margin is at default or the
    parcel has no fees, parking or review cost.
  - Fixed in V13 (D-1.36): before, the rent multiplier used cap0 / cap, which
    overstates the swing of value where millage is above 0 (Alachua millages, 1000
    draws: max relative error 0.152, median 0.0167; after, at most 2.2e-16).
  - `interest_rate` is drawn and recorded in the frame but not consumed: the pro forma
    has no financing term (section 10).
- Tornado frames: `frame_at` builds one draw with chosen keys set (for example one key
  at its 10th or 90th percentile from `percentile_value`) and every other key at its
  distribution's median (lognormal and normal: the value; uniform: the midpoint).
- Take-up (lead ruling 1, per option group since Session 06): effective units of a
  draw = sum over options of feasible units of the option (parcels x units that fit,
  from the histograms) x the take-up rate of its group; permits in year y = effective
  units x `take_up_ramp[y]` x (1 - `local_veto_probability`). Years past the ramp keep
  its last value. Groups (the same as the lag keys, `TAKE_UP_GROUPS` in draws.py): adu
  takes `take_up_rate_adu`; duplex and triplex_fourplex `take_up_rate_missing_middle`;
  small_apartments and transit_multifamily `take_up_rate_multifamily`. The draw frame
  holds the three rates per draw (shape draws x 3). Each unit reads "share of feasible
  units per year". The bounds of the adu and missing middle keys equal
  `evidence.derive_prior` of their group (lowest low and highest high implied rate of
  the verified studies informing it, percent / 100); multifamily has no verified study
  with a rate, so its key is the research prior (estimate). `evidence.priors_payload`
  lists for the Evidence screen each key with its value, p10, p90, unit, source tag,
  evidence bounds and the studies its source ref names. Base mismatch: the studies
  measure rates per eligible lot or parcel, the engine applies them to feasible units
  (limitation `base_mismatch`). Session 05 used one `annual_take_up_rate` (0.004,
  lognormal_pct 60) for every option; a set still holding it is refused with the
  missing keys named.
- Veto (lead ruling 4): with `veto_expected_value` true the veto is an expected
  reduction, permits x (1 - p) per county per draw. False is reserved for a later yes
  or no veto draw per county; it is not built, and the engine refuses it with an error
  naming the key.
- Demand ceiling (lead ruling 5): when `demand_ceiling_enabled` is true the caller
  passes the county's `ceiling_units_per_year` (parcels view) and permits are at most
  that ceiling in each year, so five-year permits are at most ceiling x 5. The ceiling
  applies after the veto.
- Lags (lead ruling 2): the lag keys stay in years (`completion_lag_years_adu` 1,
  `_missing_middle` 2, `_multifamily` 3); the engine works in months (years x 12).
  adu takes the ADU lag; duplex and triplex_fourplex the missing middle lag;
  small_apartments and transit_multifamily the multifamily lag. A lag of k whole years
  and a fraction f moves (1 - f) of a year's permits k years on and f of them k + 1
  years on (six months splits half and half over two years). Completions after the
  horizon are dropped.
- Speed (2026-10-11, this machine): 1,000 draws of the default set take about 0.7 ms
  (Sobol about 0.45 ms of it); take-up plus one lag for 1,000 draws over five years
  about 0.14 ms. Every step is vector work over the draws; no loop over parcels.
- Sample figures (default set, 1,000 draws, seed 42; illustrative, provisional
  defaults): cost multiplier 10th, 50th, 90th percentiles 0.802, 0.997, 1.196; rent
  multiplier 0.891, 1.000, 1.136; take-up rate 0.0019, 0.0040, 0.0086; veto 0.020,
  0.100, 0.180. Seed 43 gives a cost multiplier of 0.802, 0.998, 1.198.
- Session 06 sample figures (fl-2026q3 1.6.0, 1,000 draws, seed 42; ten Sobol
  columns): take-up rate 10th, 50th, 90th percentiles adu 0.00480, 0.00580, 0.00699;
  missing middle 0.00020, 0.00055, 0.00149; multifamily 0.00410, 0.01003, 0.02447;
  cost multiplier 0.803, 0.999, 1.198; rent multiplier 0.891, 1.000, 1.136; veto 0.020,
  0.100, 0.180. Alachua sample run (`make run`, three runs each): in-run total
  3.8 to 5.2 s before and 2.9 to 3.5 s after; draws and simulation 0.032 to 0.035 s
  before, 0.028 to 0.084 s after (0.084 is the first run, 0.028 and 0.029 the others);
  aggregation and tornado 0.015 to 0.017 s before, 0.020 to 0.024 s after (ten tornado
  keys instead of eight); peak memory 1.71 to 1.82 GB after, 1.85 to 1.94 GB before.

## 14. Simulation (Session 05)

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
  through the clip; the cost and rent multiplier mapping of section 13 keeps its two
  stated approximations (margin on other cost, millage term at default).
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
  removes rounding steps of the interpolation.
- Funnel: the scenario's Session 04 bill funnel (all options, `funnel.json`) plus a
  last stage `permits_authorized_median`, the median over draws of five-year bill
  permits (bill level, not minus today) summed over the counties with an estimate,
  rounded half up. With a take-up rate of 0 it is 0.
- Tornado (lead ruling 7): each stochastic key moves to its 10th (low) and 90th (high)
  percentile with every other key at its distribution's median; each end is one
  deterministic evaluation of the state outcome (five-year horizon, counties with an
  estimate). All ends run as one simulation of 2 x keys draws plus one all-median
  draw. Bars are sorted by width (|high - low|) widest first, ties by key; the top
  driver is the widest bar and is empty when every width is 0. `interest_rate` is
  drawn but not consumed (section 13), so its bar always has width 0. A stochastic key
  the simulation does not read gets a zero-width bar at the all-median outcome.
- Speed (2026-10-11, this machine, Alachua sample run, 107,934 parcels, five
  benchmarks, 1,000 draws): reading county flags about 0.05 s, the five tornadoes
  about 0.04 s, county results about 0.006 s, state results under 0.001 s.
  Alachua sample: every scenario's median five-year permits is 0 and the funnel's last
  stage is 0 (0 parcels feasible at defaults, as in Session 04); the fees benchmark
  shows a 90th percentile near 201 permits (200.7 at seed 42 after the final fix) and top driver `hard_cost_per_sqft`, the
  others a 90th percentile near 0 and no top driver.

## 16. Run and reproduce (Session 05)

`engine/b2p/runs.py` writes one simulation run folder and reproduces it.
`b2p run simulate --counties 11` (`make run`, data from `B2P_DATA_DIR`, default
`data/` in the repo) and `b2p reproduce <run folder>` (`make reproduce`, the newest run
under `workspace/runs`) are the two commands; `make reproduce-sample` does both on the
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
  are the smallest `ceiling_units_per_year` per county in the store's projections
  layer (as the parcels view takes it). Then the draws (section 13), the simulation
  (section 14), county and state results and one tornado per scenario (section 15,
  counties without an estimate left out).
- Folder `<out>/<run_id>/`: `manifest.json` (the run manifest), `state.json`,
  `counties.json`, `funnel.json` (each scenario's funnel with its last stage) and
  `run.log` (settings, step timings, and the footer line as its last line). The run id
  is the UTC start time plus 8 hex characters of a hash of the inputs and settings. The
  folder is written under a temporary name and renamed when complete; an existing run
  folder, an output path with a `..` part, a symbolic link as the output folder or an
  output path that is not a folder is refused, and nothing is written outside `--out`.
  An absolute `--out` elsewhere stays allowed: the CLI is local and the operator
  chooses where runs go (ruling R14). An API that starts runs (Session 08) must confine
  them to its runs root itself.
- `--draws` (or `simulation_draws`) above `simulation_draws_max` (100,000, provisional
  default) is refused before anything is written.
- Canonical results: JSON with sorted keys, two-space indent and every float at 12
  significant digits (-0.0 written as 0.0), so the same inputs and seed give the same
  bytes on the same machine.
- Manifest inputs (role, path, key, SHA-256): each rules file's bytes, the assumption
  set file's bytes and each assumption key's content, the baseline zoning file's bytes,
  the logical hash of each county chunk's parcels (column names, types and values, as
  Session 04 computes it), the demand ceilings, and the snapshot hash of every active
  layer with a snapshot (from `layers/<id>/manifest.yaml`). Paths are relative to the
  repo root; a file under the data root (the store for parcels and ceilings, or a test
  assumption copy) is written `$B2P_DATA_DIR/<path under the data root>`, so neither
  the manifest nor `run.log` holds the data folder or a home directory; only a file
  outside both roots keeps its absolute path (and reproduce then refuses it). Outputs: the SHA-256 of the
  three results files and of every deterministic Parquet and funnel file. The footer
  names the first scenario's rules id, version and hash; every scenario is listed in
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
- Speed (2026-10-11, this machine, Alachua sample, 107,934 parcels, five benchmarks,
  1,000 draws): `make run` about 3.0 s wall (2.1 s inside the run: deterministic run
  and histograms 1.9 s, draws and simulation 0.04 s, aggregation and tornado 0.05 s),
  peak memory about 1.9 GB; `make reproduce` about 2.9 s wall; `make reproduce-sample`
  about 3.4 s. Alachua sample at defaults: every median 0, the fees benchmark 80%
  interval 0 to about 201 permits over five years (about 193 before the final fix read
  feasibility exactly).

## 17. Evidence library (Session 06)

- File: `evidence/studies.yaml` (version 1.0.0), loaded by `b2p.evidence.load_evidence`;
  its JSON Schema is `docs/schemas/evidence-studies.schema.json` (`b2p schemas export`).
  Nothing in it lives in code; a reviewer edits the YAML (see `docs/defaults-review.md`
  section 15).
- A study holds: id, title, place, years, reform type (adu, gentle_density,
  by_right_multifamily, broad_upzoning, lot_size, process), the measured effect as the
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
- Library 1.0.0: 15 studies (14 verified, 1 estimate) and 9 limitations. Implied rates
  (percent per year of the named base): ADU 0.48-0.56 (California), 0.5-0.7 (Vancouver),
  0.70 (Seattle); missing middle 0.15 (SB 9, of feasible units), 0.15 (Edmonton), 0.08
  (Portland, middle housing only), 0.02 (Minneapolis), 0.04 (Houston); multifamily 0.35-0.65
  (Auckland, our derivation, estimate). Six verified studies have no implied rate and
  inform no prior; they are context (Auckland JUE 2023, Auckland synthetic control 2026,
  Dong 2021, Live Local, Florida missing middle certificates, SB 35 / SB 423).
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
- Alachua sample (2026-10-11, duckdb on the real store, 2015-2025, 11 years
  observed): observed mean 1,971 units a year (1-unit 779.7, 2-units 4.9, 3-4 units
  1.6, 5+ units 1,184.7). Run `20261011T162426881288Z-8a1d94ab` (assumptions 1.6.0
  before the window keys, seed 42, 1,000 draws, horizon 5): today-side annual median
  0 (p10 0, p90 9.6), so error -1,971 and percent error -100 (estimate; the default
  costs make no parcel feasible, section 4 of `docs/defaults-review.md`).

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
  priors must be the run's); a missing store; an evidence library that does not load.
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
- Alachua sample (2026-10-11, run `20261011T170200205000Z-b2e31b7d`, assumptions
  fl-2026q3 1.6.0 hash f7ac4ab, seed 42, 1,000 draws, horizon 5): backtest 2015-2025,
  today-side annual median 0 (p10 0, p90 9.6) against an observed mean of 1,971 units
  a year, error -1,971, percent error -100, 1 county compared (estimate; the default
  costs make no parcel feasible). Proxy accuracy: 63,268 of 107,801 parcels with both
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
pre-registered range that includes 0 (Freemark 2020) and the opened study value, and each draw's
e maps to beta by the root find on fit-year atoms (D-1.4, D-1.39). A sweep value below the
measured floor e0 maps to beta = 0 with a label.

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
atoms equals e. H0 is the fit-year housing-unit stock (Census PEP, layer housing-units-pep). The
check path converts e_flow = e_stock x H0 / F5, with F5 the fit-year 5-year BPS units, and the
ratio, years and sources are logged (`b2p.fit_inputs.check_path`). For Alachua, H0 / F5 is about
13.3 on gross BPS (WP3 evidence), so feeding the stock value unconverted into the flow equation
would understate beta by about that factor.

**What this is not.** It is not a study mixture: one reform cannot carry one (D-1.4 (c)). It is
not a measured Florida elasticity, and every Figure that uses beta says so (D-1.4 labels).

## 20. The 2.x hazard run: draw columns, ADU class and new-plat line (Session V21)

Session V21 added this section (WP2). It describes the 2.x path (assumption set major version 2, the fitted logistic hazard of D-1.1); the 1.x sections above are unchanged.

**Draw columns.** The 2.x run draws 16 scrambled Sobol replicates of 2^k points over d_max = 64 columns (D-4.7, TL4). The columns are append-only; a column is never reused or moved.

| Columns | What | Where it is read |
|---|---|---|
| 0 to 13 | the drawn assumption keys of fl-2026q3 1.11.0 in file order (validation/protocol.yaml `dims.columns`) | b2p.draws.values |
| 14 | `r_dev_u`, benchmark 4's one comonotone uniform (D-1.43) | b2p.hazard_draws._r_dev |
| 15 | e, the study elasticity, through the e prior (D-1.4 (c)) | b2p.hazard_draws.build |
| 16 | the state shock; 17 to 26 one per RPC (D-1.23) | b2p.hazard_draws._shocks |
| 27 | `adu_rate_u`, the annual ADU rate per eligible lot (D-1.41) | b2p.hazard_run.adu_rate_draws |
| 48 to 63 | reserved for method parameters | none yet |

Column 27 is a code constant (`b2p.hazard_draws.ADU_RATE_COLUMN`), like e and the shocks, because `dims.columns` lists only assumption keys (lead decision "V21 ADU and new-plat answers" (c)).

**ADU class (D-1.41).** The ADU is a fifth outcome class with its own hazard P_a = sigmoid(alpha_ADU + beta g_ADU), never in the max-g option set, never in the BPS permits or the alpha fit. Expected five-year ADUs on a lot = (1 - (1 - P_a)^5) x (1 - P_r)^5.
- The annual ADU rate per eligible lot is pre-registered as `adu_rate {kind uniform, low, high, point, source, label}` in validation/protocol.yaml and drawn from column 27.
- Per draw and county, alpha_ADU solves sum w sigmoid(alpha + beta g_ADU) = rate x sum w over today's ADU-eligible lots (weights = parcels). The method is the alpha fit's safeguarded Newton root on an exact bracket.
- Only today's lots calibrate, never a bill's. The county's alpha applies to lots a bill newly makes eligible.
- A county with no eligible lot today takes the alpha pooled over its region's (RPC) eligible lots, else over the state's, labelled "ADU alpha from region (no eligible lots today, D-1.3 zero-history rule)".
- Until adu_rate is registered, a real run has alpha_ADU = -inf, prints "ADU alpha not fitted: 0 ADUs (adu_rate NOT FOUND)" and publishes no ADU number. A planted run draws the planted uniform 0.002 to 0.02, labelled "never real".
- Output: `adu.json`, one row per county and scenario, with units basis "ADUs built (most are not counted in Census permits)" and label "ADU response: estimate, not backtested".

**New-plat line (D-1.42).** The fitted file carries `new_plat_units_per_year`, 4 floats in class order: the fit-year mean BPS x (1 - s_exist) per class, labelled by `new_plat_label`.
- The five-year output adds 5 x that line to both sides' parcel-model units, so today's total = parcel hazard + new-plat line. The demand ceiling covers that total (D-1.14; lead decision "Ceiling covers new plats"): the parcel part is capped at max(0, ceiling - 5 x new_plat), and rows where the cap binds are labelled "demand ceiling binds (new plats included, D-1.14)". The bill minus today can then shrink.
- The line is shown on its own in `new_plat.json` (units per class, total, bill minus today 0, units basis "homes on newly platted land: trend held fixed; the bill's parcel rules do not change it").
- A real fitted file without the field is refused. A planted file without it gets 0 per class, labelled "planted new-plat line: 0 per class, never real".
- Where 5 x new_plat alone is above the ceiling, the parcel part is 0, the ceiling binds in every draw (also where the uncapped parcel part is 0) and the row reads "new plats alone exceed the demand ceiling; parcel part 0 (D-1.14)".

## 21. County checkpoints and resume (Session V21 WP3, ARCH-14)

A simulation run keeps one checkpoint per county chunk, so a run killed part way (a statewide run is many chunks) resumes without building the finished chunks again, to the same bytes as a fresh run.
- **Where:** `<runs folder>/.ckpt-<run_id>/`. The name is not a run id, so run listings skip it. Each chunk's deterministic folder is written into `.ckpt-<run_id>/deterministic/` and hard-linked into the run folder at publish. The checkpoint folder is removed once the run is published.
- **What:** `chunk-<fips,...>.ckpt` holds what the chunk built from the parcels: the histogram piece, the 2.x atom set and the near ties, plus the sha256 of every file of its deterministic folder. Flags, funnels, r_dev ranges and inputs are read again from that folder. The hazard simulation is never checkpointed; it runs once over all counties after the chunks, so the ADU region pooling stays exact.
- **Key:** the header holds the run hash, the chunk's county fips, the format version, the engine code id (the ARCH-4 package tree hash) and the body's sha256 and length. With one county per chunk the key is exactly (run hash, fips). A file is written whole (`io.atomic_write`: temporary file, fsync, rename). A file is never read when it is missing, partial, of another run hash, fips, format or engine code, or fails its sha256, or when its deterministic folder changed; the chunk is then built again.
- **Safety:** the body is a NumPy .npz read with `allow_pickle=False` and a JSON tree whose classes come from an allowlist, so a checkpoint cannot run code. Floats keep their exact bits. Mostly-zero arrays (the histogram bins) are stored as positions and values of their nonzero bit patterns; compression was measured and rejected (0.44 to 0.54 s against 0.05 s, lead decision (c)).
- **Sweep:** at each run start, checkpoint folders in the same runs folder whose newest file is older than `B2P_CHECKPOINT_SWEEP_DAYS` days (default 7, a positive number) are removed.

## 22. One county set, the fail rule and the partial stamp (Session V21 WP3 part 2, D-2.6)
- **One county set per run.** A county with no estimate in any scenario (at least no_estimate_county_share of its in-scope parcels are no_estimate under the bill) is left out of every scenario. Its rows in the other scenarios read "left out of every scenario: no estimate in <scenario> (<reason>); one county set per run (D-2.6)". Every state total, county row, ADU, new-plat and SE row uses that one set.
- **Fail rule.** A county with no data (no parcels in the store) fails the whole run; no partial statewide number is written. A model reason (no_estimate) only excludes the county, as above.
- **Partial stamp.** When the excluded counties hold more than partial_state_excluded_parcel_share of the run's residential parcels (5%, a "design choice, estimate" in D-2.6), every state result is stamped partial (StateResult.partial with its label). A partial state Figure must carry source_status "partial". The app starts every headline sentence of a partial result with "partial" and draws the stamp; the API's run diff marks a delta partial when either run is. Until the key joins the assumption set (the V21 merge to main), the run reads 0.05 and labels it "estimate, not registered".
