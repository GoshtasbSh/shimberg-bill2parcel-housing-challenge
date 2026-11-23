# Defaults review: values we need housing-policy experts to check

This page lists every value the Bill2Parcel engine uses today that is a provisional
default, an estimate or NOT FOUND, written for housing-policy researchers who are asked
to supply or confirm them. For each value it says what it means, how the engine uses it,
where the current number comes from, what it changes in the results and the question we
would like answered; no value needs a code change to replace.

Status: Session 04 follow-up, 2026-10-10; Session 05 simulation keys added 2026-10-11
(final fix: one key renamed, one added, version 1.5.0); closeout: `annual_take_up_rate` row added to section 12;
Session 06 WP1 (2026-10-11): evidence library `evidence/studies.yaml` 1.0.0 added (section 15);
Session 06 WP2 (2026-10-11): `annual_take_up_rate` split into three take-up priors (section 12);
Session 06 WP3 (2026-10-11): backtest window keys `backtest_first_year` and `backtest_last_year` added (section 13.10);
Session 06 WP4 (2026-10-11): `b2p calibrate` and the calibration file, with how to change what feeds it (section 16);
Session 07 (2026-10-13): Live Local Act rule questions, 13 questions (section 17).
Files: `assumptions/fl-2026q3.yaml` version 1.6.0 and `assumptions/baseline-zoning.yaml` version 1.0.0. Every number on this page is
copied from those files or from a measured run on the Alachua County sample (107,934
parcels); a number with no source there is labeled estimate.

> Historical record, not current (stale-number audit 2026-11-22): measured 2026-10-11 with the 1.x engine on the pre-outage parcels (FGIO .gdb copy dated 2025-12-30, 107,934 parcels). Not rerun on the current data (FGIO snapshot 2026-11-16, 108,938 parcels). Every Alachua count, timing and result on this page (sections 4 and 10, the 107,934-parcel figures) is such a 1.x measurement; the current real 2.x run is in docs/method.md section 25.

## Contents

1. [How to read this page](#1-how-to-read-this-page)
2. [How to change a value](#2-how-to-change-a-value)
3. [Decisions taken for now](#3-decisions-taken-for-now)
4. [What the results look like with the current values](#4-what-the-results-look-like-with-the-current-values)
5. [Pro forma values (cost, rent, fees)](#5-pro-forma-values-cost-rent-fees)
6. [Parking values](#6-parking-values)
7. [Which parcels each option starts from (option bases)](#7-which-parcels-each-option-starts-from-option-bases)
8. [Unit ranges of each option](#8-unit-ranges-of-each-option)
9. [Building size values (envelope)](#9-building-size-values-envelope)
10. [NOT FOUND handling (the switch and its fallbacks)](#10-not-found-handling-the-switch-and-its-fallbacks)
11. [Baseline local zoning values (today's rules per zoning class)](#11-baseline-local-zoning-values-todays-rules-per-zoning-class)
12. [Take-up priors (Session 06)](#12-take-up-priors-session-06)
13. [Simulation values (Session 05)](#13-simulation-values-session-05)
14. [Answer sheet](#14-answer-sheet)
15. [Evidence library: studies and limitations (Session 06)](#15-evidence-library-studies-and-limitations-session-06)
16. [Calibration file: what it shows and how to change it (Session 06)](#16-calibration-file-what-it-shows-and-how-to-change-it-session-06)
17. [Live Local Act rules: questions for housing-policy experts (Session 07)](#17-live-local-act-rules-questions-for-housing-policy-experts-session-07)

## 1. How to read this page

The engine asks, for every parcel and each building option (an accessory dwelling unit
or ADU, a duplex, a triplex or fourplex, small apartments of 5 to 9 units, and
multifamily near transit), four questions in order:

1. Eligibility: may this option be built here (today, and under the bill)?
2. Envelope: how many units fit on the lot?
3. Pro forma: what would the finished building be worth, and what would it cost?
4. Feasibility: is the building worth more than it costs, with a builder margin, and
   more than what is on the lot now?

In formulas (from `docs/method.md` section 5):

- value = units x monthly rent x 12 x (1 + new-build premium) x (1 - vacancy) x
  (1 - operating expenses) / (cap rate + millage / 1000)
- cost = hard and soft cost + fees + parking + review cost (+ insurance, now 0)
- residual = value - cost x (1 + builder margin)
- feasible when residual is at least the threshold: 0 for an ADU; the assessed just
  value of the lot (plus demolition, now 0) for the other options.

Each entry below has the same parts:

- Meaning: the value in plain words.
- Engine use: the step, the formula and the options it touches, and which way it moves
  feasibility (up means more parcels become feasible when the number goes up).
- Current value and source: the number, and the quote or link it comes from, or
  "estimate" when it has no source yet.
- Effect on results: what we measured, or "not measured yet".
- Question: what we would like you to tell us.
- Where: the key and file to change.

Words used here:

- DOR use code: the Florida Department of Revenue land use code on every parcel (000
  vacant residential, 001 single family, 002 mobile home, 008 multi-family fewer than
  10 units).
- Missing input: a parcel the engine cannot judge because a needed value is unknown. It
  is counted apart and is never called feasible or infeasible.
- NOT FOUND: we searched the adopting code and could not read the value; we did not
  guess it.

## 2. How to change a value

No value on this page lives in program code. Three ways to change one:

1. Today (Session 04): change the `value:` line of the key in
   `assumptions/fl-2026q3.yaml`, or the value of the class and key in
   `assumptions/baseline-zoning.yaml`. A baseline value that was NOT FOUND also needs
   its `source` changed to kind `user` with a note saying who gave it (the file refuses
   a value under a NOT FOUND source). The project lead can do this for you from your
   answer sheet (section 14). The engine stops with an error naming the key if a key
   is deleted, so nothing silently falls back to a hidden number.
2. For one run only: `b2p.pipeline.RunSettings` replaces any of these values for one
   run (baseline values through `baseline_overrides`, marked `user` with the old value
   kept in the note). The values used are written into the run's `run.json`.
3. From Session 12 on: the Run screen assumption editor shows and edits every key of
   `assumptions/fl-2026q3.yaml` and every row of `assumptions/baseline-zoning.yaml`
   (value, source quote, NOT FOUND state), grouped as Pro forma, Envelope, Option bases
   and Baseline zoning. Editing a value duplicates the set as a new version and marks
   current results stale, so a new run is needed; the switch
   `not_found_as_missing_input` is a visible toggle. No code change is needed.

## 3. Decisions taken for now

These are the four questions from the Session 04 report and what was decided on
2026-10-10. Each stays open for the experts.

| # | question | decision for now | still to ask experts |
|---|---|---|---|
| Q1 | Charge ADUs the handbook fee of 50,000 per unit, or a local ADU fee? | Superseded by D-1.20 (V13 removed `adu_fee_per_unit_usd`; fees come from the impact-fees layer). Was: keep 50,000 per unit, the handbook value, for comparability with other teams. Handbook: "Teams should assume development fees total $50,000 per unit across all major fee categories." | Yes: what do ADUs really pay in Alachua County and Gainesville (section 5)? |
| Q2 | Hard cost 200 USD per sqft and builder margin 0.15 make nothing feasible in Alachua. Keep them? | Keep until the Session 06 calibration. | Yes: section 12. |
| Q3 | When a baseline zoning value is NOT FOUND, use permissive fallbacks (coverage 1.0, 1 story, 0 parking) or something else? | NOT FOUND now makes the option a missing input, behind the switch `not_found_as_missing_input` (true). Lead recommendation approved by the user 2026-10-10. | Yes: the NOT FOUND values themselves (section 11). |
| Q4 | Merge the Session 04 branch into main? | Yes, merge to main. | No. |

## 4. What the results look like with the current values

Historical (1.x engine, pre-outage parcels, not rerun). Measured on the Alachua sample (107,934 parcels), five handbook benchmark scenarios:

- Feasible parcels: 0 in every benchmark, today and under the bill, with the current
  defaults (Session 04 report; the follow-up run of 2026-10-11 gives 0 again).
- The single biggest lever we have measured: with the ADU fee at 4,120 per unit (the
  impact fee of the design example) instead of 50,000, 8,359 of 46,300 Alachua ADU
  candidates become feasible (Session 04 task 4 check).
- NOT FOUND as missing input (Q3): parcels counted as missing inputs (any option,
  today) went from 169 to 21,704; 18,937 of them are in the class `other` (planned
  development, section 11).

- Take-up priors (Session 06, section 12; seed 42, 1,000 draws): every scenario's
  median five-year permits stays 0; the 90th percentile of today's five-year permits
  rose from 15.3 (one rate, 0.004) to 48.2, of the fees benchmark outcome (bill minus
  today) from 200.7 to 273.4, and of the ADU and parking benchmark outcomes from 0.007
  to 0.019; missing middle and transit stay 0.

Values with no measured effect yet say "not measured yet". The Session 06 calibration
and the Session 05 simulation will add measured ranges.

## 5. Pro forma values (cost, rent, fees)

### 5.1 and 5.2 (retired in Session V13)

`adu_fee_per_unit_usd` and `fee_per_unit_default_usd` (both the handbook $50,000) were
removed on 2026-11-08 (D-1.20, ARCH-9). Fees now come per option and parcel from the
impact-fees layer (`b2p.fees`); a missing part is flagged, never filled. $50,000 stays
only in `rules/fees-benchmark.yaml` (handbook benchmark 5). Open question for the
reviewer: the ADU and the duplex, triplex, apartment and townhouse options have no
housing type in any Alachua ordinance read, so their fees are NOT FOUND.

### 5.3 `operating_expense_share`

- Meaning: the share of rent (after vacancy) spent on running the building: management,
  maintenance, utilities paid by the owner, reserves.
- Engine use: pro forma value: value x (1 - operating_expense_share). Every option. Excluding insurance (TL9, V14b): insurance is its own annual cost off the NOI (D-1.18); whether Terner's 0.30 includes insurance is NOT FOUND (N7).
  Higher: down.
- Current value and source: 0.3 (30 percent). Estimate: Terner Center Housing Policy
  Simulator operating expense parameter, per project research notes (not verified).
- Effect on results: not measured yet.
- Question: What operating expense share fits small rental buildings (1 to 9 units) in
  Alachua County? Does it differ between an ADU and an apartment building?
- Where: `operating_expense_share` in `assumptions/fl-2026q3.yaml`.

### 5.4 `vacancy_rate`

- Meaning: the share of the year a unit stands empty or rent is not collected.
- Engine use: pro forma value: value x (1 - vacancy_rate). Every option. Higher: down.
- Current value and source: 0.05 (5 percent). Estimate: Terner Center Housing Policy
  Simulator vacancy parameter, per project research notes (not verified).
- Effect on results: not measured yet.
- Question: What vacancy and collection loss should we assume for new small rentals in
  Alachua County (and near the University of Florida)?
- Where: `vacancy_rate` in `assumptions/fl-2026q3.yaml`.

### 5.5 `demolition_cost_per_sqft`

- Meaning: the cost to tear down the existing house, per square foot of its living
  area, when a lot is rebuilt as a duplex or larger.
- Engine use: feasibility threshold of non-ADU options on a lot with a house: threshold
  = just value + demolition_cost_per_sqft x living area. Higher: down.
- Current value and source: 0. NOT FOUND for Alachua and Gainesville (Session 04
  research, read 2026-10-10), so every teardown row carries the flag "demolition cost
  not included". Candidates in the YAML note, not from Alachua: 10.50 or 4.26665 USD per
  sqft, Town of Davie ITB RM-22-64 tabulation 2022
  (https://www.davie-fl.gov/DocumentCenter/View/18877), a Broward County bid of 2022.
- Effect on results: not measured yet; at 0 the threshold is the lowest it can be.
- Question: What does demolishing a single-family house cost in Alachua County, per
  sqft or per house? Is there a public bid or permit record we can cite?
- Where: `demolition_cost_per_sqft` in `assumptions/fl-2026q3.yaml`.

### 5.6 `review_cost_discretionary_usd`

- Meaning: the cost of a discretionary approval (rezoning, special use permit, public
  hearing) for a project that is not allowed by right.
- Engine use: pro forma cost line `review`, only where the approval is not by right
  (`approval_by_right`, or `adu_by_right` for an ADU, is false). Higher: down, only on
  those parcels.
- Current value and source: 6,942 USD per project. Derived estimate: the sum of two
  cited Gainesville fees, Code of Ordinances Appendix A Schedule of Fees, LAND
  DEVELOPMENT CODE (2) c. Zoning map change $4,514.50 plus d.3 Rapid plan review
  $2,427.50 (https://library.municode.com/fl/gainesville/codes/code_of_ordinances?nodeId=APXASCFERACH,
  read 2026-10-10). Alternative in the note: Alachua County rezoning, special use
  permit or special exception $5,900 (Development Services Fee Schedule FY2027,
  https://growth-management.alachuacounty.us/Development/DevelopmentServicesFeeSchedule).
  A 50 percent reduction in the Gainesville enterprise zone and County NE and SE urban
  clusters is not modeled. Consultant, survey, advertising and impact fees are not
  included.
- Effect on results: not measured yet.
- Question: What does a discretionary approval really cost a small builder, in fees and
  in time and consultants? Should the cost include holding cost for the months it
  takes?
- Where: `review_cost_discretionary_usd` in `assumptions/fl-2026q3.yaml`.

### 5.7 `unit_sqft_adu`

- Meaning: the size of one ADU.
- Engine use: pro forma hard cost = units x unit_sqft_adu x hard cost per sqft x (1 +
  soft cost share); envelope: an ADU fits only if its footprint fits within lot coverage
  beside the house. Larger: down (more cost, fewer lots fit; the rent does not change).
- Current value and source: 600 sqft. Handbook
  (https://housingchallenge.turnout.rocks/handbook.html, fetched 2026-10-04), Benchmark
  Policy Scenarios, 1. Accessory Dwelling Units (ADUs): "Assume detached and
  semi-detached ADUs of at least 600 square feet are allowed, and no additional parking
  is required."
- Effect on results: not measured yet.
- Question: Is 600 sqft a typical ADU size in Alachua County, or should we use the size
  most ADU permits show?
- Where: `unit_sqft_adu` in `assumptions/fl-2026q3.yaml`.

### 5.8 `unit_sqft_multi`

- Meaning: the size of one unit in a duplex, triplex or fourplex or apartment building.
- Engine use: pro forma hard cost per unit; envelope: units that fit by building volume
  = floor(lot area x coverage x stories / unit_sqft_multi). Larger: down.
- Current value and source: 1,000 sqft. Estimate: MBTA Communities compliance model
  unit size convention, per project research notes (not verified).
- Effect on results: not measured yet.
- Question: What unit size should we assume for new small multi-unit buildings in
  Alachua County (gross or net of common areas)?
- Where: `unit_sqft_multi` in `assumptions/fl-2026q3.yaml`.

### 5.9 `bedrooms_adu` and `bedrooms_multi`

- Meaning: the bedrooms of one new unit; they pick which HUD Fair Market Rent column a
  parcel uses (0 to 4 bedrooms).
- Engine use: pro forma value uses that rent; eligibility counts the parcel as a
  missing input when that rent is unknown. More bedrooms: up (higher rent; the cost
  does not change, since size is set by 5.7 and 5.8).
- Current value and source: `bedrooms_adu` 1 and `bedrooms_multi` 2. Estimate, no
  source.
- Effect on results: not measured yet.
- Question: How many bedrooms do new ADUs and new small multi-unit units in Alachua
  County typically have? Should the bedrooms match the unit size?
- Where: `bedrooms_adu`, `bedrooms_multi` in `assumptions/fl-2026q3.yaml`.

### 5.10 `breakeven_multiplier_min` and `breakeven_multiplier_max`

- Meaning: the lowest and highest break-even multiplier reported. A break-even cost
  multiplier of 0.8 means construction cost must fall 20 percent for the project to
  work; a rent multiplier of 1.3 means rents must rise 30 percent.
- Engine use: only clips the two reported multipliers and flags clipped values. No
  effect on feasibility.
- Current value and source: 0.1 and 10. Estimate, no source.
- Effect on results: none on feasible counts; changes only the reported range.
- Question: What range is useful for a reader: is anything below 0.1 or above 10 worth
  showing as a number?
- Where: `breakeven_multiplier_min`, `breakeven_multiplier_max` in
  `assumptions/fl-2026q3.yaml`.

## 6. Parking values

### 6.1 `parking_cost_surface_per_space` and `parking_cost_structured_per_space`

- Meaning: the cost of one parking space, in a surface lot or in a structure.
- Engine use: pro forma parking cost = spaces x cost per space, where spaces = units x
  required spaces per unit (from zoning or the bill). Which cost applies is set by 6.2.
  Higher: down.
- Current value and source: surface 6,600 USD and structured 35,500 USD per space.
  Estimate: Terner Center Housing Policy Simulator parking costs, per project research
  notes (not verified).
- Effect on results: not measured yet. Today most residential classes require 0 spaces
  per unit (section 11), so these costs bite mainly in the agricultural, commercial
  and planned development classes.
- Question: What does a surface space and a structured space cost to build in Alachua
  County?
- Where: the two keys in `assumptions/fl-2026q3.yaml`.

### 6.2 `structured_parking_<option>` (five switches)

- Meaning: whether an option's parking is priced as structured (true) or surface
  (false).
- Engine use: picks the cost per space in 6.1. True: down (structured costs more).
- Current value and source: estimate, no source; surface for the small options,
  structured for 5 units or more.

| key | value |
|---|---|
| `structured_parking_adu` | false |
| `structured_parking_duplex` | false |
| `structured_parking_triplex_fourplex` | false |
| `structured_parking_small_apartments` | true |
| `structured_parking_transit_multifamily` | true |

- Effect on results: not measured yet.
- Question: Do 5 to 9 unit buildings in Alachua County ever build structured parking,
  or is surface parking the norm up to some size?
- Where: the five keys in `assumptions/fl-2026q3.yaml`.

### 6.3 `parking_not_found`

See section 10: it is a fallback used only when the switch there is off.

## 7. Which parcels each option starts from (option bases)

- Meaning: the DOR use codes on which an option may be built at all. An ADU goes beside
  an existing single-family house; the other options rebuild a vacant or small
  residential lot.
- Engine use: eligibility, first test: a parcel whose use code is not in the list is
  "not allowed" for that option. A longer list: more candidate parcels.
- Current value and source: estimate. Codes from the Florida Department of Revenue 2026
  NAL Users Guide (000 Vacant Residential, 001 Single Family, 002 Mobile Homes, 008
  Multi-family fewer than 10 units), as listed in `layers/zoning-proxy/lookup.yaml`; the
  choice of codes per option is ours.

| key | codes | plain words |
|---|---|---|
| `base_use_codes_adu` | 001 | beside a single-family house |
| `base_use_codes_duplex` | 000, 001, 002 | vacant residential, single family, mobile home |
| `base_use_codes_triplex_fourplex` | 000, 001, 002 | same as duplex |
| `base_use_codes_small_apartments` | 000, 001, 002, 008 | also small multi-family |
| `base_use_codes_transit_multifamily` | 000, 001, 002, 008 | also small multi-family |
| `vacant_use_codes` | 000 | a lot with no dwelling: unknown living area means 0 sqft, not missing |

- Effect on results: for `vacant_use_codes`, the NAL living area is NULL on 8,279 of
  8,286 Alachua code 000 parcels (Session 04 count), so without this list they would all
  be missing inputs. Others not measured yet.
- Question: Should ADUs also be allowed beside a mobile home (002) or a duplex? Should
  the multi-unit options include other codes (for example 003 multi-family 10 units or
  more, or commercial vacant land)? Is 000 the only code that means "no dwelling"?
- Where: the six keys in `assumptions/fl-2026q3.yaml` (codes are written as numbers: 1
  is 001).

## 8. Unit ranges of each option

- Meaning: the fewest units that make an option (eligibility) and the most units it may
  have (envelope).
- Engine use: eligibility: an option is "not allowed" when zoning's per-lot unit cap is
  below its minimum; envelope: units = the smallest of the zoning cap, density, building
  volume and the option maximum, and 0 when that is below the minimum. A higher minimum:
  down; a higher maximum: more units per lot.
- Current value and source: estimate. Census Bureau Building Permits Survey structure
  classes (1 unit, 2 units, 3 and 4 units, 5 units or more), per project research
  notes; small apartments end at 9 because DOR code 008 is multi-family fewer than 10
  units (ACS structure class 5 to 9).

| option | minimum key, value | maximum key, value |
|---|---|---|
| duplex | `min_units_duplex` 2 | `max_units_duplex` 2 |
| triplex_fourplex | `min_units_triplex_fourplex` 3 | `max_units_triplex_fourplex` 4 |
| small_apartments | `min_units_small_apartments` 5 | `max_units_small_apartments` 9 |
| transit_multifamily | `min_units_transit_multifamily` 5 | `max_units_transit_multifamily` 0 (no option maximum; zoning caps, density and volume still apply) |

- Effect on results: not measured yet. Note: the handbook's missing middle benchmark
  speaks of 2 to 6 units per lot; the 5 to 9 range of small apartments is ours.
- Question: Do these ranges match how Florida and Alachua practitioners talk about
  missing middle housing? Should missing middle be one 2 to 6 unit option, as in the
  handbook?
- Where: the eight keys in `assumptions/fl-2026q3.yaml`.

## 9. Building size values (envelope)

### 9.1 `existing_stories`

- Meaning: the stories of the existing house, used to turn its living area into a
  ground footprint.
- Engine use: ADU fit test: room = lot area x lot coverage - living area /
  existing_stories; the ADU fits when room is at least its size. Higher: up (a smaller
  house footprint leaves more room).
- Current value and source: 1 story. Estimate, no source.
- Effect on results: not measured yet.
- Question: Should we read stories from the property appraiser record instead, or is 1
  story right for most Alachua single-family houses?
- Where: `existing_stories` in `assumptions/fl-2026q3.yaml`.

### 9.2 `adu_per_lot`

- Meaning: how many ADUs one lot holds when an ADU fits.
- Engine use: envelope units of the ADU option. Higher: more units per feasible lot.
- Current value and source: 1. Estimate, no source.
- Effect on results: not measured yet.
- Question: Do Gainesville or Alachua County allow more than one ADU per lot, and
  should the benchmark assume it?
- Where: `adu_per_lot` in `assumptions/fl-2026q3.yaml`.

## 10. NOT FOUND handling (the switch and its fallbacks)

### 10.1 `not_found_as_missing_input` (the switch)

- Meaning: what to do when a zoning value an option needs is NOT FOUND in the baseline
  (section 11) and no rule of the bill gives a value.
- Engine use: eligibility. True: the option on that parcel becomes a missing input,
  with an entry such as `baseline lot_coverage_max NOT FOUND (mixed)` naming the value
  and the zoning class; it is counted under "missing inputs", never as feasible or
  infeasible. A rule value on the same field, or on a field the option reads beside it
  (for example the bill's story limit beside the district's), replaces the NOT FOUND
  value. False: the fallbacks 10.2 to 10.4 are used instead, and the output is exactly
  what Session 04 produced.
- Current value and source: true. Lead recommendation approved by the user 2026-10-10;
  provisional default, user to review.
- Effect on results (Alachua, today, measured 2026-10-11): parcels with any option
  missing inputs went from 169 to 21,704. Parcels moved by each NOT FOUND value:

| NOT FOUND value (class) | parcels |
|---|---|
| max units, min lot per unit, lot coverage, height, approval by right (other) | 18,937 |
| ADU allowed, ADU by right (other) | 17,122 |
| lot coverage (mixed) | 2,081 |
| height in stories (commercial) | 550 |
| height in stories (agricultural) | 67 |

  Industrial NOT FOUND values move no parcel: industrial already allows 0 units.
- Question: Do you agree that an unknown zoning value should mean "we cannot say" rather
  than a guess? If not, which fallback values would you defend?
- Where: `not_found_as_missing_input` in `assumptions/fl-2026q3.yaml`; a toggle in the
  Session 12 Run screen.

### 10.2 `coverage_not_found`, 10.3 `stories_not_found`, 10.4 `parking_not_found`

- Meaning: the values used in place of a NOT FOUND lot coverage, story limit or parking
  requirement.
- Engine use: only when the switch 10.1 is false. Coverage and stories enter the
  envelope (building volume, ADU fit); parking enters the pro forma parking cost.
  Higher coverage or stories: up; higher parking: down.
- Current value and source: estimate, no source; all three are the most permissive
  choice except stories.

| key | value | meaning |
|---|---|---|
| `coverage_not_found` | 1.0 | the whole lot may be covered |
| `stories_not_found` | 1 | the lowest building |
| `parking_not_found` | 0 | no parking required |

- Effect on results: none while the switch is true.
- Question: If the switch is turned off, are these fallbacks defensible, or would you
  give different ones?
- Where: the three keys in `assumptions/fl-2026q3.yaml`.

## 11. Baseline local zoning values (today's rules per zoning class)

Today's zoning comes from one district per zoning class: the district holding the most
verified Alachua parcels in that class. Each value quotes the adopting code (read
2026-10-10) or says NOT FOUND. The values below are the ones that are NOT FOUND,
estimates, or derived (computed by us from a cited number). All other values cite the
code directly and are not listed.

How the engine uses each key:

- `max_units_by_right`: principal units allowed per lot by right. Eligibility (a unit
  option needs at least its minimum, section 8) and the envelope cap. Higher: up.
- `min_lot_per_unit_sqft`: lot area needed per unit (density). Envelope: units by
  density = lot area / this value. Higher: down.
- `lot_coverage_max`: share of the lot a building may cover. Envelope: building volume
  and ADU fit. Higher: up.
- `height_max_stories`: story limit. Envelope: building volume. Higher: up.
- `parking_min_per_unit`: required spaces per unit. Pro forma parking cost. Higher: down.
- `adu_allowed`, `adu_by_right`, `approval_by_right`: whether an ADU is allowed, and
  whether the ADU or a unit option needs a discretionary review (cost in 5.6). True: up.

### 11.1 Read by V11c on 2026-11-10 (three keys, 17 districts; fix round 2026-11-14)

Session V11c opened the adopting codes (Municode, read in a browser) for the picked
district of each class in Gainesville, Alachua County (unincorporated) and the City of
Alachua. Each value quotes the code in `layers/zoning-rules/rules.yaml` (fields
`max_units_by_right`, `lot_coverage_max`, `approval_by_right`; the section, URL, access
date and exact words are on each field). `assumptions/baseline-zoning.yaml` is rebuilt
from it with `uv run python -m b2p.baseline_build`.

Rules the fix round applied (checker FAIL at a992e78): a use permission is not a dwelling
count, a density on the minimum lot is not a per-lot cap, and a row that is expressly
nonresidential is not a residential coverage. Those stay NOT FOUND with the reason. "No
unit count stated, density limits it" means the code allows the use by right and limits
it by density (units per acre) only; the engine reads a cited value with no number as
NOT FOUND for the per-lot cap, so those rows stay missing_inputs until the team lead
decides how to carry "no cap" (question 1 below).

| class (district, jurisdiction, parcels) | max_units_by_right | lot_coverage_max | approval_by_right |
|---|---|---|---|
| single_family (R-1a, Alachua County unincorporated, 8,266) | NOT FOUND | NOT FOUND | yes |
| multifamily (R-2, Alachua County unincorporated, 1,160) | no unit count stated, density limits it | NOT FOUND | yes |
| mixed (RP, Alachua County unincorporated, 29) | NOT FOUND | 20% | yes |
| agricultural (A, Alachua County unincorporated, 19,510) | NOT FOUND | 20% | yes |
| other (PD, Alachua County unincorporated, 13,165) | NOT FOUND | NOT FOUND | NOT FOUND |
| single_family (RSF-3, City of Alachua, 1,465) | NOT FOUND | 40% | yes |
| multifamily (RMF-8, City of Alachua, 72) | no unit count stated, density limits it | 75% | yes |
| mixed (CBD, City of Alachua, 114) | no unit count stated, density limits it | 100% (derived, "None") | yes |
| commercial (CI, City of Alachua, 247) | no unit count stated, density limits it | 100% (derived, "None") | yes |
| agricultural (A, City of Alachua, 908) | NOT FOUND | 20% | yes |
| industrial (ILW, City of Alachua, 102) | NOT FOUND | 100% (derived, "None") | NOT FOUND |
| other (PD-R, City of Alachua, 414) | NOT FOUND | NOT FOUND | NOT FOUND |
| single_family (SF, Gainesville, 18,686) | NOT FOUND | NOT FOUND | yes |
| two_family (RC, Gainesville, 1,000) | NOT FOUND | NOT FOUND | yes |
| multifamily (RMF-8, Gainesville, 2,469) | no unit count stated, density limits it | NOT FOUND | yes |
| mixed (U9, Gainesville, 1,541) | no unit count stated, density limits it | NOT FOUND | yes |
| commercial (OF, Gainesville, 206) | no unit count stated, density limits it | NOT FOUND | yes |
| agricultural (AGR, Gainesville, 9) | NOT FOUND | 20% | yes |
| industrial (W, Gainesville, 9) | NOT FOUND | NOT FOUND | yes |
| other (PD, Gainesville, 5,726) | NOT FOUND | NOT FOUND | NOT FOUND |

The other seven jurisdictions (Archer, Hawthorne, High Springs, La Crosse, Micanopy,
Newberry, Waldo) and every district that is not the picked row of its class were not
read: NOT FOUND, no estimate. Where the code is silent or does not give the value:

- Gainesville SF, RC, RMF-8 (Table V-5) print only "Nonresidential building coverage 50%",
  and OF and W (Table V-8) the same kind of row: no residential coverage. The old 0.5
  estimate and the 0.5 OF figure are gone (no estimate defaults).
- Gainesville U9 (Table V-2) prints "Nonresidential building coverage (max)" as four
  cells: 60%, 80% (merged over U2 to U8), 90%, 100%. U9 is 90%, for nonresidential
  buildings only.
- County R-1a and R-2 (Sec. 403.07, 403.09) give density, height and setbacks, no
  coverage row.
- Per-lot unit caps for SF, RC, R-1a, RSF-3, County A, AGR and City A: the Use Table
  or the density row does not state a dwelling count per lot (RC note 1 is per building;
  County R-1a also permits attached dwellings; the A and AGR figures hold on the
  minimum lot only).
- County RP: Table 403.18.1 gives lot sizes and 20% building coverage, no density row;
  Sec. 403.18 limits residential use in areas the Comprehensive Plan designates
  nonresidential to an integral part of an office or institutional structure. No
  district-wide unit rule is stated.
- Planned developments (County PD, City PD-R, Gainesville PD) are set by each master plan.
- City of Alachua ILW allows no principal dwelling by right (it allows "Dwelling,
  live/work"). Gainesville W permits the single-family and multi-family dwelling by right
  (Table V-7, columns MU-1 MU-2 OR OF CP BUS BA BT BI W I-1 I-2: W = P for both) and
  states no dwelling count per lot, so its unit cap is NOT FOUND and its by-right
  answer is yes.

### 11.2 Other NOT FOUND values (unchanged from V12)

| class (district, jurisdiction, parcels) | key | why NOT FOUND | question |
|---|---|---|---|
| commercial (CI, City of Alachua, 247) | `height_max_stories` | height is 65 feet by right; no feet per story chosen | How many feet per story should we use? |
| agricultural (A, Alachua County, 19,510) | `height_max_stories` | residential height is 35 feet | Stories for 35 feet (2 or 3)? |
| other (PD, all three) | every key | each PD master plan sets its own standards | see question 3 |

### 11.3 Derived values (computed by us from a cited number)

| class (district) | key | value | how derived |
|---|---|---|---|
| mixed, commercial, industrial (CBD, CI, ILW, City of Alachua) | `lot_coverage_max` | 1.0 | the Max. Lot Coverage cell reads "None", taken as no maximum |

### 11.4 Questions for the team lead (V11c)

1. "No unit count stated, density limits it" (RMF-8, U9, OF, R-2, CBD, CI): the code states no per-lot unit cap, only density. The engine reads a cited value with no number as NOT FOUND. Recommendation: let the baseline carry "no per-lot cap" as its own value so the envelope's density limit governs; this is an engine change for a later session.
2. Per-lot unit caps for single-family, agricultural and two-family districts: no section read states a dwelling count per lot. Is there an accepted rule (for example one principal dwelling per lot from the definition of the use) we may cite? Recommendation: find the definition sections in each code before any value is filled.
3. Planned developments (13,165 County PD parcels, 5,726 Gainesville PD, 414 City PD-R): is there a typical PD density, or a source listing each PD's approved units? Recommendation: keep NOT FOUND and follow each parcel's Future Land Use category.
4. Gainesville U9, SF, RC, RMF-8, OF: use the nonresidential coverage (90% U9, 50% others) for residential buildings? Recommendation: no; keep NOT FOUND until the Land Development Code or city staff states a residential coverage.
5. Now that cited rows exist, the class PROXY (D-1.40) fills NOT FOUND rows with the median of cited rows of at least two jurisdictions (today: mixed lot coverage 0.6, agricultural lot coverage 0.2). Accept the labelled PROXY for the jurisdictions not read?

### 11.5 Entries from the earlier review that V11c did not resolve

These come from the earlier reading (2026-10-10) of the one district per class that held the
most parcels. The baseline now picks one district per jurisdiction and class, so some
districts differ (Gainesville industrial is now W, not I-1), but the open items below
were not re-read in V11c and stay open.

#### Earlier 11.1 NOT FOUND values (13)

| class (district, jurisdiction, parcels in district) | key | why NOT FOUND (from the YAML) | question |
|---|---|---|---|
| mixed (0103U9, City of Gainesville, 1,541) | `lot_coverage_max` | Table V-2 prints four merged values across ten transect columns, so the U9 value cannot be read, and it is nonresidential only. Quote: "Nonresidential building coverage (max) 60% 80% 90% 100%" | What residential lot coverage applies in U9 (or in the Gainesville urban transects in general)? |
| commercial (0101CI, City of Alachua, 247) | `height_max_stories` | NOT FOUND in stories; height is 65 feet by right; a feet per story setting has not been chosen | How many stories does 65 feet allow in practice (what feet per story should we use)? |
| agricultural (0100A, Alachua County unincorporated, 19,319) | `height_max_stories` | NOT FOUND in stories; residential height is 35 feet. Quote: "Building heights are unlimited with the exception of residential structures, which shall not exceed thirty-five (35) feet in height." | How many stories does 35 feet allow for a house (2, or 3)? |
| industrial (0103I1, City of Gainesville, 446) | `min_lot_per_unit_sqft` | not applicable because residential use is not allowed in I-1 | Confirm that no residential use is possible in I-1 (then the value is not needed). |
| industrial | `lot_coverage_max` | same as above | Same. |
| industrial | `parking_min_per_unit` | same as above | Same. |
| other (0100PD, Alachua County unincorporated, 13,165) | `max_units_by_right` | each planned development (PD) master plan sets its own standards. Quote: "The development standards and expiration dates shall be established by the zoning master plan and development order approved for each district." | Is there a typical PD density or unit count we may use for Alachua County PDs, or a source listing each PD's approved units? |
| other | `min_lot_per_unit_sqft` | each PD master plan sets its own density. Quote: "Permitted uses and residential densities approved by the BOCC shall be consistent with the designations on the Future Land Use Map." | Should PD density follow the Future Land Use Map category of each parcel? |
| other | `lot_coverage_max` | each PD master plan sets its own standards | A typical PD coverage? |
| other | `height_max_stories` | each PD master plan sets its own standards | A typical PD height? |
| other | `adu_allowed` | PD uses are set by each master plan; the county use table read has no PD column | Are ADUs generally allowed in Alachua County PDs? |
| other | `adu_by_right` | PD uses are set by each master plan | If allowed, by right or by review? |
| other | `approval_by_right` | standards and uses are approved by the BOCC per PD; a new option needs the master plan to allow it | Would adding units in a PD need a master plan amendment (not by right)? |

The class `other` matters most: 18,937 parcels (section 10.1).

#### Earlier 11.2 Estimates (3)

| class (district) | key | value | source and note | question |
|---|---|---|---|---|
| single_family (0103SF, City of Gainesville, 18,686) | `lot_coverage_max` | 0.5 | estimate: the nonresidential figure is used; residential coverage NOT FOUND in Table V-5. Quote: "Nonresidential building coverage 50% 50% 50% 50% 50% 50% 50%" (https://library.municode.com/fl/gainesville/codes/code_of_ordinances?nodeId=PTIICOOR_CH30LADECO_ARTIVZO_DIV3RE_S30-4.17DIST) | What lot coverage limits a house and an ADU in Gainesville SF (setbacks, impervious surface)? |
| two_family (0103RC, City of Gainesville, 1,000) | `lot_coverage_max` | 0.5 | same estimate and quote | Same for RC. |
| multifamily (0103RMF8, City of Gainesville, 2,469) | `lot_coverage_max` | 0.5 | same estimate and quote | Same for RMF-8. |

#### Earlier 11.3 Derived values (7)

| class (district) | key | value | how derived (from the YAML) | question |
|---|---|---|---|---|
| single_family (0103SF) | `min_lot_per_unit_sqft` | 3,630 | 43,560 / 12 units per acre; Table V-5 minimum lot area is 3,000 sqft | Which governs for a new unit: 12 units per acre or the 3,000 sqft minimum lot? |
| two_family (0103RC) | `min_lot_per_unit_sqft` | 3,630 | 43,560 / 12 units per acre; minimum lot area 3,000 sqft | Same for RC. |
| multifamily (0103RMF8) | `min_lot_per_unit_sqft` | 2,178 | 43,560 / 20 units per acre | Is 20 units per acre by right correct for RMF-8? |
| mixed (0103U9) | `min_lot_per_unit_sqft` | 435.6 | 43,560 / 100 units per acre | Is 100 units per acre by right correct for U9? |
| commercial (0101CI) | `min_lot_per_unit_sqft` | 2,904 | 43,560 / 15 units per acre | Is 15 units per acre correct for City of Alachua CI? |
| commercial (0101CI) | `lot_coverage_max` | 1.0 | the Max. Lot Coverage column reads None, taken as no maximum | Is there really no coverage limit in CI? |
| agricultural (0100A) | `min_lot_per_unit_sqft` | 217,800 | 5 x 43,560: "Maximum residential density 1 unit per 5 acres" | Confirm 1 unit per 5 acres for the A district. |


Where: `layers/zoning-rules/rules.yaml` (source), `assumptions/baseline-zoning.yaml` (generated).

## 12. Take-up priors (Session 06)

The take-up rate is the share of feasible new units that get a building permit each
year once a reform allows them. Until Session 05 one rate (`annual_take_up_rate`,
0.004) served every building type. Since Session 06 there is one rate per option
group, each with a range (its 10th and 90th percentile) taken from the published
studies in `evidence/studies.yaml` (section 15). The simulation draws each rate from
a lognormal curve that passes through those two numbers, so 80 percent of draws fall
between them.

| key | applies to | p10 | p90 | value | studies (ids in `evidence/studies.yaml`) | tag |
|---|---|---|---|---|---|---|
| `take_up_rate_adu` | adu | 0.0048 | 0.0070 | 0.0058 | `ca_adu_2016_2025`, `vancouver_laneway_2009`, `seattle_adu_2019` | estimate (bounds from verified studies) |
| `take_up_rate_missing_middle` | duplex, triplex_fourplex | 0.0002 | 0.0015 | 0.00055 | `ca_sb9_2021_2025`, `edmonton_zbr_2024`, `portland_rip_2021`, `minneapolis_2040`, `houston_lot_size_1998` | estimate (bounds from verified studies) |
| `take_up_rate_multifamily` | small_apartments, transit_multifamily | 0.0041 | 0.0245 | 0.01 | `live_local_2023_2026`, `auckland_implied_rate` (context only) | estimate (research prior) |

Unit of all three: share of feasible units per year (0.0058 means 0.58 percent a
year). Where the numbers come from:

- ADU: p10 is the lowest and p90 the highest implied rate of the verified ADU studies
  (California 0.48 to 0.56, Vancouver 0.5 to 0.7, Seattle 0.70 percent of eligible
  lots a year), divided by 100.
- Missing middle: the same rule over the verified missing middle studies (Minneapolis
  0.02 up to California SB 9 and Edmonton 0.15 percent of eligible lots a year).
- Multifamily: no verified study gives a rate per feasible unit, so the range is the
  research prior: median 1 percent a year with a log spread of 0.7, which puts p10 at
  0.0041 and p90 at 0.0245. Live Local Act counts and the Auckland implied rate (our
  own arithmetic, tagged estimate) are cited as context, not as the source.
- `value` is the figure the deterministic pass and the tornado midpoint use; it is
  near the curve's median, the square root of p10 x p90.

Caution (limitation `base_mismatch`, section 15.3): the studies count permits per
eligible lot or parcel; the engine applies the rates to feasible units (parcels x
units that fit). A rate per lot applied to units may overstate or understate take-up.

Effect on results: higher rates mean more permits in every year, in proportion; on the
Alachua sample the median is 0 permits in every scenario (no parcel is feasible at
default costs, section 4), so the rates move the upper end (90th percentile) of the
range only.

How to change these values (no code):

1. Open `assumptions/fl-2026q3.yaml` and find the key, for example
   `- key: take_up_rate_adu`.
2. Change `p10:` and `p90:` under `distribution:`. Both must be above 0 and p10 must be
   below p90; write them as shares, not percent (0.5 percent a year is 0.005).
3. Set `value:` near the square root of p10 x p90 (for p10 0.004 and p90 0.009 that is
   0.006); it must lie between p10 and p90.
4. If your numbers come from a different study, add the study to
   `evidence/studies.yaml` (section 15.1) and list its id after
   `evidence/studies.yaml:` in the key's `ref:` line, separated by commas; the Evidence
   screen lists exactly those studies.
5. Raise `version:` at the top of the file and add a changelog line, then run
   `uv run b2p validate assumptions/fl-2026q3.yaml`. A value outside its bounds, a
   bound of 0 or below, or p10 not below p90 stops the check with a message naming the
   key. The project lead can do all of this for you from your answer sheet (section 14).

Questions: Are the ADU and missing middle ranges, measured per eligible lot in other
cities, fair for feasible units in Florida? What multifamily take-up rate per year
would you expect on parcels where apartments become feasible by right (Live Local
Act sites)? Should missing middle stay this far below ADU?

### 12.2 Other estimates you may see (calibrated in Session 06)

These Session 01 values are labeled "estimate, calibrate in Session 06" rather than
provisional defaults. They are listed so experts can comment on them now (decision
Q2). Change each by its `value:` line in `assumptions/fl-2026q3.yaml` (section 2).

| key | value | meaning | direction |
|---|---|---|---|
| `hard_cost_per_sqft` | 200 USD per sqft | construction cost | higher: down |
| `soft_cost_share` | 0.25 | soft costs (design, engineering and the like) as a share of hard cost | higher: down |
| `builder_margin` | 0.15 | profit the builder needs on cost | higher: down |
| `cap_rate` | 0.055 | yield that turns yearly net rent into value | higher: down |
| `rent_premium_new_build` | 0.10 | how much more a new unit rents for than the Fair Market Rent | higher: up |

Question: What hard cost per sqft, soft cost share, margin and cap rate would a small
local builder use in Alachua County in 2026?

## 13. Simulation values (Session 05)

These keys steer the Session 05 simulation, not the deterministic pass. Each is a
provisional default, user to review (S05), set in `assumptions/fl-2026q3.yaml` and
meant to be changed in the UI settings; no value lives in code.

### 13.1 `histogram_bins`

- Meaning: how finely the simulation sorts parcels by their break-even cost and rent
  multipliers: the number of log-spaced bins per axis between
  `breakeven_multiplier_min` and `breakeven_multiplier_max`.
- Engine use: the bins are the stored summary of each stratum, used by the per-parcel
  profit share and the UI. Since the Session 05 final fix the draws no longer read
  feasibility from the bins: they read it exactly from each distinct break-even point
  kept beside them, so the bin count no longer changes any simulated number. 1.0 is
  always an exact bin edge, so feasibility at default values matches the
  deterministic count exactly.
- Current value and source: 200. Estimate, no source.
- Effect on results: none on the simulated permits; more bins give a finer picture in
  the UI and use more memory (about 0.64 MB per stratum at 200).
- Question: Is a resolution of about 2.3 percent per bin (200 bins from 0.1 to 10)
  fine enough for the charts you expect?
- Where: `histogram_bins` in `assumptions/fl-2026q3.yaml`.

### 13.2 `option_choice_max_surplus`

- Meaning: which single option a parcel is counted under when several fit (for
  example an ADU and a duplex on the same lot).
- Engine use: true picks the option with the largest surplus at default values, the
  residual minus the threshold the pro forma compares it with (0 for an ADU, the just
  value for a vacant lot, the just value plus demolition for a teardown); ties go to
  fewer units. False picks the option with the most units. Renamed from
  `option_choice_max_residual` in version 1.5.0 (lead ruling R10b): a raw residual
  would count a lot under a duplex whose residual is larger but below its threshold
  instead of a feasible ADU.
- Current value and source: true. Estimate (lead ruling, user said go, 2026-10-11).
- Effect on results: decides which building type and lag a parcel's units take, and
  how many units a feasible parcel adds. On the Alachua sample the change from
  residual to surplus moved no parcel to another option (measured 2026-10-11).
- Question: Should a lot be counted under its most profitable option, or under the
  option with the most homes?
- Where: `option_choice_max_surplus` in `assumptions/fl-2026q3.yaml`.

### 13.3 `simulation_draws`

- Meaning: how many sets of assumption values the simulation tries in one run.
- Engine use: the number of scrambled Sobol draws; the 80% interval is the 10th to
  90th percentile over them. 1000 is not a power of two, so the engine draws 1,024
  and keeps the first 1,000, so scipy gives no balance warning.
- Current value and source: 1,000. Estimate (lead ruling, user said go, 2026-10-11).
- Effect on results: more draws give steadier percentiles and take longer; the
  draws themselves take about 0.7 ms per 1,000.
- Question: Is 1,000 draws enough for the intervals you want to show, or should the
  final runs use more?
- Where: `simulation_draws` in `assumptions/fl-2026q3.yaml`; the CLI flag `--draws`
  overrides it for one run.

### 13.4 `simulation_seed`

- Meaning: the starting number of the draws; the same seed and inputs give the same
  results byte for byte.
- Engine use: seeds the scrambled Sobol sequence.
- Current value and source: 42. Estimate, no source (any whole number of at least 0).
- Effect on results: a different seed moves the percentiles slightly (for the
  default set the cost multiplier median is 0.997 at seed 42 and 0.998 at seed 43);
  it should never change a conclusion.
- Question: none for experts; the project keeps one fixed seed so results reproduce.
- Where: `simulation_seed` in `assumptions/fl-2026q3.yaml`; the CLI flag `--seed`
  overrides it for one run.

### 13.5 `veto_expected_value`

- Meaning: how the local veto probability (`local_veto_probability`, 0.10, uniform
  0 to 0.2) reduces permits.
- Engine use: true multiplies each county's permits in each draw by (1 - p), the
  expected reduction. False would draw a yes or no veto per county; it is not built
  and the engine refuses it with a clear error.
- Current value and source: true. Estimate (lead ruling, user said go, 2026-10-11).
- Effect on results: the median is the same either way; a yes or no draw would widen
  the intervals.
- Question: Should a local veto be shown as an average reduction, or as a chance
  that a whole county blocks the change?
- Where: `veto_expected_value` in `assumptions/fl-2026q3.yaml`.

### 13.6 `no_estimate_county_share`

- Meaning: when a whole county shows "no estimate" instead of numbers. A parcel gets
  the status no estimate when an exemption the bill grants, such as the area of
  critical state concern exemption (Monroe, the Florida Keys), applies to it.
- Engine use: a county shows no estimate (its reason instead of a median and
  interval, and it is left out of the state totals) when at least this share of its
  in-scope parcels have that status. Below the share, the exempt parcels simply drop
  out and the county keeps numbers for the rest.
- Current value and source: 0.5 (a majority). Estimate (lead choice, S05).
- Effect on results: a lower share hides more partly exempt counties; a share of 1
  hides a county only when every in-scope parcel is exempt.
- Question: Should a county that is mostly exempt show no estimate, or numbers for
  its parcels that are not exempt?
- Where: `no_estimate_county_share` in `assumptions/fl-2026q3.yaml`.

### 13.7 `simulation_horizon_years`

- Meaning: how many years of take-up a simulation run covers.
- Engine use: permits, completions and stock are simulated for this many years; the
  outcome is the total (or last-year level) over them. The run manifest allows 5 or 10.
- Current value and source: 5. Estimate (lead ruling 7: five-year horizon; ten years
  optional, not tested yet).
- Effect on results: a longer horizon adds plateau years of the take-up ramp, so
  totals grow.
- Question: Should the headline numbers cover five years or ten?
- Where: `simulation_horizon_years` in `assumptions/fl-2026q3.yaml`.

### 13.8 `simulation_counties_per_chunk`

- Meaning: how many counties a simulation run reads and runs at once.
- Engine use: the counties are split into chunks of this size; each chunk is one
  deterministic run and one set of histograms, merged afterwards. The CLI flag
  `--chunk` overrides it.
- Current value and source: 4. Estimate (lead choice, S05). Session 05 WP6 measured
  one chunk of Alachua (107,934 parcels) at about 3 s wall and about 1.7 to 1.9 GB peak
  memory (method.md section 11). Memory grows with the parcels in a chunk; a chunk of
  four real counties was not measured, because the statewide run is deferred by the
  data rule.
- Effect on results: none; only memory and run time change.
- Question: none for the results; change it only if a run runs out of memory or is
  slow.
- Where: `simulation_counties_per_chunk` in `assumptions/fl-2026q3.yaml`.

### 13.9 `simulation_draws_max`

- Meaning: the most draws one run may ask for.
- Engine use: a run (the `--draws` flag or `simulation_draws`) or a run manifest given
  to reproduce that asks for more draws is refused before anything runs, so a crafted
  manifest cannot exhaust memory. Added in version 1.5.0 (lead ruling R15).
- Current value and source: 100,000. Estimate (lead choice, S05): one hundred times
  the default draw count. Not measured at that size; on the Alachua sample 1,000
  draws take about 0.02 s of simulation (method.md section 11).
- Effect on results: none; it only caps what a run may ask for.
- Question: none for the results; raise it only if final runs need more draws.
- Where: `simulation_draws_max` in `assumptions/fl-2026q3.yaml`.

### 13.10 `backtest_first_year` and `backtest_last_year` (Session 06)

- Meaning: the years of the backtest, which compares what the engine predicts with no
  bill (permits per year today) against the building permits the Census Building
  Permits Survey actually counted in the same county.
- Engine use: the observed side is the mean, over the years from
  `backtest_first_year` to `backtest_last_year` that have data, of each county's
  yearly permitted units (1-unit, 2-units, 3-4 units and 5+ units). The modeled side
  is the engine's today-side level at the horizon end divided by the horizon. The
  result is an error and a percent error per county and for the state. Nothing in the
  results is tuned from it; it shows how much of the real permit flow the engine's
  options cover. These keys are not drawn, so no simulated number changes. Only a
  run made with the permits metric (`--metric permits_authorized`, the default of
  `make run`) is compared; a `stock` or `completions` run keeps its observed side but
  every county shows no error and the reason "run metric is stock; the backtest needs
  permits_authorized", because the Census counts permits, not units built or standing.
- Ceiling window (V20-overlap, 2026-11-22): years inside the run's demand ceiling
  window are left out of the observed mean and listed per county
  (`years_excluded`, `ceiling_window`). The ceiling floor (D-1.14) read the permits of
  those years, so they shaped the modeled level and are not out-of-sample. A county
  whose window lies wholly inside the ceiling window is not compared, with the reason
  "every observed year is inside the run's ceiling window (in-sample)". calibrate
  refuses a store whose ceiling no longer hashes to the run's recorded ceiling.
- Current value and source: 2015 and 2025, eleven years. Estimate (lead decision D6
  and ruling R3, 2026-10-11); 2025 is the latest annual county file in the
  `permits-bps` layer.
- Effect on results (historical: run `20261011T162426881288Z-8a1d94ab`, assumptions
  1.6.0, Alachua sample, 2026-10-11; current values in the dated note of 16.2): observed mean
  1,971 units a year (1-unit 779.7, 2-units 4.9, 3-4 units 1.6, 5+ units 1,184.7).
  The engine's today-side median is 0 a year (90th percentile 9.6), because no parcel
  is feasible at the default costs (section 4), so the error is -1,971 (-100 percent).
  A shorter window (for example 2020 to 2025) weighs recent years more; Alachua's
  yearly totals range from 1,060 (2016) to 3,336 (2025).
- Question: Which years best stand for "today's" permit flow in Florida: the full
  2015 to 2025 window, or recent years only (after 2020)?
- How to change it (no code):
  1. Open `assumptions/fl-2026q3.yaml` and find `- key: backtest_first_year` (and
     `- key: backtest_last_year` just below it).
  2. Change the `value:` line to a whole year, for example `value: 2020`. The first
     year must not be after the last year.
  3. Add a changelog line at the top of the file, then run
     `uv run b2p validate assumptions/fl-2026q3.yaml`. A year that is not whole, or a
     first year after the last, stops the backtest with a message naming the key.
     The project lead can do this for you from your answer sheet (section 14).
- Where: `backtest_first_year` and `backtest_last_year` in
  `assumptions/fl-2026q3.yaml`.

## 14. Answer sheet

Copy this table, fill the last two columns and send it back; the project lead enters
the values (section 2). Please give a source (document, link, or "expert judgment")
for each number so the page can cite it.

| section | key (class) | current value | your value | your source |
|---|---|---|---|---|
| 5.3 | `operating_expense_share` | 0.3 | | |
| 5.4 | `vacancy_rate` | 0.05 | | |
| 5.5 | `demolition_cost_per_sqft` | 0 | | |
| 5.6 | `review_cost_discretionary_usd` | 6,942 | | |
| 5.7 | `unit_sqft_adu` | 600 | | |
| 5.8 | `unit_sqft_multi` | 1,000 | | |
| 5.9 | `bedrooms_adu`, `bedrooms_multi` | 1, 2 | | |
| 5.10 | `breakeven_multiplier_min`, `_max` | 0.1, 10 | | |
| 6.1 | `parking_cost_surface_per_space`, `parking_cost_structured_per_space` | 6,600, 35,500 | | |
| 6.2 | `structured_parking_<option>` | false, false, false, true, true | | |
| 7 | `base_use_codes_<option>`, `vacant_use_codes` | see table | | |
| 8 | `min_units_<option>`, `max_units_<option>` | see table | | |
| 9.1 | `existing_stories` | 1 | | |
| 9.2 | `adu_per_lot` | 1 | | |
| 10.1 | `not_found_as_missing_input` | true | | |
| 10.2 to 10.4 | `coverage_not_found`, `stories_not_found`, `parking_not_found` | 1.0, 1, 0 | | |
| 11.1 | 3 keys read from the codes (17 districts) | see table | | |
| 11.2 | 3 other NOT FOUND values | NOT FOUND | | |
| 11.3 | derived values | see table | | |
| 12 | `take_up_rate_adu` p10, p90, value | 0.0048, 0.0070, 0.0058 | | |
| 12 | `take_up_rate_missing_middle` p10, p90, value | 0.0002, 0.0015, 0.00055 | | |
| 12 | `take_up_rate_multifamily` p10, p90, value | 0.0041, 0.0245, 0.01 | | |
| 12.2 | other Session 06 estimates | see table | | |
| 13.1 | `histogram_bins` | 200 | | |
| 13.2 | `option_choice_max_surplus` | true | | |
| 13.3 | `simulation_draws` | 1,000 | | |
| 13.4 | `simulation_seed` | 42 | | |
| 13.5 | `veto_expected_value` | true | | |
| 13.6 | `no_estimate_county_share` | 0.5 | | |
| 13.7 | `simulation_horizon_years` | 5 | | |
| 13.8 | `simulation_counties_per_chunk` | 4 | | |
| 13.9 | `simulation_draws_max` | 100,000 | | |
| 13.10 | `backtest_first_year`, `backtest_last_year` | 2015, 2025 | | |
| 15.2 | study implied rates (`implied_pct_per_year_low`, `_high`, `eligible_base`) | see table 15.2 | | |
| 15.2 | study confidence and reform type | see table 15.2 | | |
| 15.3 | limitation wording and affected results | see table 15.3 | | |

## 15. Evidence library: studies and limitations (Session 06)

File: `evidence/studies.yaml` version 1.0.0. It holds the published studies on how fast
owners actually build after a zoning reform, which the take-up priors (Session 06 WP2)
are drawn from, and the plain-language list of what the model cannot say, which the
Evidence screen and the overview document show. No value here lives in program code.

### 15.1 How to change a study or a limitation

1. Open `evidence/studies.yaml` in any text editor. Each study starts with `- id:`.
2. To change a number, edit its line, for example `implied_pct_per_year_low: 0.48`.
   Rates are in percent per year of the base named in `eligible_base` (0.48 means 0.48%
   of California single-family parcels a year, not 48%).
3. To add a study, copy a whole entry, give it a new `id` (lower case letters, digits
   and underscores), and fill every line: `url` must start with `https://`, `opened` is
   the date you opened the link (YYYY-MM-DD), `measured_effect` is what the source says.
4. Tag and confidence: `tag: verified` only when the figure was checked in the source;
   a number we worked out ourselves is `derived: true`, `tag: estimate` and
   `confidence: low`. `confidence: high` means the study compares against what would
   have happened without the reform (a counterfactual); `medium` is a verified count.
5. To change a limitation, edit its `text:` (plain words) or its `affects:` list (the
   results it changes, such as state median, county map, build-out curve).
6. Raise `version:` at the top (for example 1.0.0 to 1.1.0) and add a changelog line.
7. Run `uv run pytest engine/tests/test_evidence.py -q`. If an entry breaks a rule the
   check stops and names the study id (for example an implied rate with no
   `eligible_base`, a low above the high, or an estimate tagged verified). The project
   lead can do all of this for you from your answer sheet (section 14).

Note: the test `test_every_study_tag_matches_the_graph_tag` pins each study's tag to
the research graph; changing a tag on purpose also needs that table changed, so a tag
never flips silently.

### 15.2 Studies (all opened 2026-10-11)

Rate: implied percent per year of the base. Graph [V] notes: where the opened page did
not show a figure, the file keeps it in `note` with the research note it came from.

| id | place, years | rate (%/yr) | base | informs | tag | confidence |
|---|---|---|---|---|---|---|
| `ca_adu_2016_2025` | California, 2016-2025 | 0.48-0.56 | single-family parcels (about 7.5 million) | ADU | verified | medium |
| `vancouver_laneway_2009` | Vancouver, 2009-2023 | 0.5-0.7 | laneway-eligible lots (about 68,000) | ADU | verified | medium |
| `seattle_adu_2019` | Seattle, 2018-2024 | 0.70 | single-family lots (about 130,000) | ADU | verified | medium |
| `ca_sb9_2021_2025` | California, 2021-2025 | 0.15 | SB 9 net new feasible units (714,000) | missing middle | verified | medium |
| `edmonton_zbr_2024` | Edmonton, 2024 | 0.15 | mature-neighbourhood lots | missing middle | verified | medium |
| `portland_rip_2021` | Portland, 2021-2024 | 0.08 | single-dwelling lots (middle housing only) | missing middle | verified | medium |
| `minneapolis_2040` | Minneapolis, 2020-2024 | 0.02 | single-family parcels (about 75,000) | missing middle | verified | medium |
| `houston_lot_size_1998` | Houston, 1999-2016 | 0.04 | single-family lots | missing middle | verified | medium |
| `auckland_implied_rate` | Auckland, 2016-2021 | 0.35-0.65 | upzoned parcels | multifamily | estimate (our derivation) | low |
| `auckland_aup_jue_2023` | Auckland, 2016-2021 | none | | context | verified | high |
| `auckland_synthetic_2026` | Auckland, 2017-2023 | none | | context | verified | high |
| `dong_2021_portland` | Portland, 2000-2017 | none | | context | verified | high |
| `live_local_2023_2026` | Florida, 2023-2026 | none | | context (multifamily) | verified | medium |
| `fl_missing_middle_certs` | Florida, 2024-2026 | none | | context | verified | medium |
| `ca_sb35_sb423` | California, 2018-2021 | none | | context | verified | medium |

Question: Are these bases right for Florida (lots versus parcels versus feasible units)?
Is there a Florida or Southeast study we should add, especially for ADUs or duplexes?
Should any medium study be high or low?

### 15.3 Limitations

| id | plain text (short) | affects |
|---|---|---|
| `feasible_not_realized` | feasible is not built | state median, county map, build-out curve |
| `permits_exclude_adus` | Census permits undercount ADUs and conversions | backtest error, county map |
| `veto_endogenous` | local pushback is not random | state median, county map, tornado |
| `proxy_zoning` | counties without verified zoning use a proxy (Alachua is verified) | county map, state median, proxy accuracy |
| `no_parcel_forecasts` | no prediction of which parcel builds | parcel view, county map |
| `insurance_not_modeled` | insurance cost is 0 until connected | state median, county map, break-even histograms |
| `macro_timing` | the economy can move results outside the ranges | build-out curve, state median |
| `infill_only` | existing parcels only, no new subdivisions | backtest error, build-out curve |
| `base_mismatch` | study rates per eligible lot, engine applies them to feasible homes | state median, county map, build-out curve, tornado |

Question: Is each limitation clear to a non-specialist, and is any missing?

## 16. Calibration file: what it shows and how to change it (Session 06)

Every simulation run can get a `calibration.json` file next to its results
(`make calibrate`, or `uv run b2p calibrate --run <run folder>`). It holds no new
number of its own: it gathers, for one run, the values already on this page and what
they lead to. Session 12 shows it on the Evidence screen.

### 16.1 What is in it

| section | what it shows | where its values come from (change them there) |
|---|---|---|
| `label` | "Alachua sample", "sample (N counties)" or "statewide" | the counties of the run (no setting) |
| `priors` | the three take-up rates, their 80% range, and the studies each cites | section 12 (`take_up_rate_*` keys) and section 15 |
| `backtest` | the engine's no-bill permits per year against the Census permits counted | section 13.10 (window keys) |
| `proxy_accuracy` | how often the zoning proxy matches verified zoning, per county | the zoning layers (no setting) |
| `limitations` | the plain-language list of what the model cannot say | section 15.3 |
| `studies` | id, title, tag and link of every study | section 15.2 |
| `compiler_accuracy` | how well the bill compiler matched hand-labeled gold rules (offline replay, not a live model) | `evidence/compiler-accuracy.json`, rebuilt by `make compiler-eval` (no setting) |

### 16.2 What it says on the Alachua sample (2026-10-11)

Run `20261011T170200205000Z-b2e31b7d` (assumptions fl-2026q3 1.6.0, seed 42, 1,000
draws, five years), labeled Alachua sample:

- Backtest 2015 to 2025 (historical: run b2e31b7d of 2026-10-11, before V20-overlap;
  the current figures are in the dated note below): the Census counted 1,971 new units
  a year in Alachua; the
  engine predicts 0 a year with no bill (90th percentile 9.6), so the error is -1,971
  (-100 percent). This is a coverage gap, not a fit: at the default costs no parcel is
  feasible (section 4), and no value is tuned from the backtest.
- Dated note (V20-overlap, 2026-11-22; run 01406e66, scratch store of V20-vac): the
  ceiling window is 2021 to 2025, so the observed mean now covers 2015 to 2020 only (a 1.x comparison; in-sample for 2.x, whose fit years are 2016-2019):
  1,672.2 units a year (was 1,971.0 over 2015 to 2025). The engine's today-side median
  is 1.8 a year (90th percentile 4.3), error -1,670.4 (-99.9 percent; was -1,969.2,
  -99.9 percent). The ceiling never binds on this today side, so the change is in the
  observed side only. Reproduced unchanged on main 594ccd5 (V20-numbers2, 2026-11-22,
  1.x run `bbb4c5d1`, p10 0.4).
- Proxy accuracy: of 107,801 parcels with both a verified and a proxy zoning class,
  63,268 match (58.7 percent); leaving out verified class "other", 62,610 of 85,215
  (73.5 percent). The proxy never predicts two-family (1,000 parcels), because the
  property-use codes have no duplex code.
- Priors: ADU 0.0058 (80% range 0.0048 to 0.0070, three studies), missing middle
  0.00055 (0.0002 to 0.0015, five studies), multifamily 0.01 (0.0041 to 0.0245, an
  estimate citing two studies; no verified study gives a rate).

### 16.3 How to change what the file shows (no code)

1. Change the value at its source, as the table in 16.1 says: the backtest years in
   section 13.10, a take-up rate in section 12, a study or a limitation in section 15.
   Each section has its own step-by-step "How to change it".
2. Run `uv run b2p validate assumptions/fl-2026q3.yaml` (for an assumption) or
   `uv run pytest engine/tests/test_evidence.py -q` (for the evidence library).
3. A changed assumption set needs a new run before calibrating: run `make run`, then
   `make calibrate`. Calibrating an old run after its assumption set changed is
   refused with a message naming the file, so the file never mixes two sets. A change
   to `evidence/studies.yaml` alone only needs `make calibrate` again.
4. The new `calibration.json` replaces the old one in the run folder; the run's
   results and `make reproduce` are not affected.

The project lead can do all of this for you from your answer sheet (section 14).

## 17. Live Local Act rules: questions for housing-policy experts (Session 07)

Added 2026-10-13. The compiler read subsection (7) of ss. 166.04151 (cities) and 125.01055
(counties), Florida Statutes 2026 (the Live Local Act, SB 102 of 2023 as amended through
HB 1389 of 2026), and drafted rules in `rules/livelocal.yaml` (since 2026-10-13 compiled
with UF NaviGator gemma-4-31b-it, chosen after a Live Local model comparison: 95 rules,
91 pending and 4 rejected by the verifier; rule ids below are ids of that draft, 0.3.0;
ids of the earlier drafts 0.1.x and 0.2.0 are labeled by version). Every rule is still
pending or rejected: nothing runs until the project lead approves, edits or rejects each one in
`rules/livelocal-review.md`. The questions below are the ones that need housing-policy or
land-use judgment, not software judgment. Quotes are copied word for word from
https://www.flsenate.gov/Laws/Statutes/2026/166.04151 (the county section uses the same
wording with "county" and "unincorporated land" unless noted).

How the answer is used: the lead turns each answer into an approve, edit or reject
decision in `rules/livelocal-review.md`, or a row change in
`rules/livelocal-max-density.yaml`. No answer needs a code change.

### 17.1 Highest allowed density (paragraph (b))

Statute: "A municipality may not restrict the density of a proposed development
authorized under this subsection below the highest currently allowed, or allowed on
July 1, 2023, density on any land in the municipality where residential development is
allowed under the municipality’s land development regulations."

The lookup table `rules/livelocal-max-density.yaml` holds one verified row per Alachua
County jurisdiction (dwelling units per acre, each copied from an opened code or plan
page on 2026-10-04): Alachua County unincorporated 24, City of Alachua 20, Archer 12,
Gainesville 150, Hawthorne 20, High Springs 12, LaCrosse 2, Micanopy 12, Newberry 20,
Waldo 4. These are current values only; the July 1, 2023 values were not checked. In the
0.3.0 draft the two density principle rules r033 (cities) and r066 (counties) point at
this table and are pending (in the 0.2.0 llama draft, r084 and r097 were rejected).

Questions:
1. Unincorporated Alachua County: the row uses 24 (High Density Residential, Policy
   1.3.10). The same county page says "The maximum allowable density within the Village
   Center is forty-eight (48) units per acre" (Transit Oriented Development, Policy
   1.7.5.2). Does that Village Center maximum count as "allowed on any land" (use 48), or
   is it a bonus or special exception that the statute excludes (keep 24)?
2. Should any row use its July 1, 2023 value because it was higher than today's?
3. Gainesville's row comes from the adopted comprehensive plan PDF (Urban Core, 150); a
   newer plan (ImagineGNV) was in draft in April 2026. Which document is in force?
4. Hawthorne: its downtown commercial district allows apartments but states no density;
   is 20 (RMF-2) the right highest value?

### 17.2 Floor area ratio (paragraph (c))

Statute: "A municipality may not restrict the floor area ratio of a proposed development
authorized under this subsection below 150 percent of the highest currently allowed, or
allowed on July 1, 2023, floor area ratio on any land in the municipality where
development is allowed under the municipality’s land development regulations."

There is no floor area ratio table yet (NOT FOUND for every jurisdiction).

Question 5: where should the highest allowed floor area ratio for each Alachua
jurisdiction come from (which code table or district), and should the model apply it at
all for apartments when density and height already limit the building?

### 17.3 Height floor (paragraph (d)1.)

Statute: "A municipality may not restrict the height of a proposed development authorized
under this subsection below the highest currently allowed, or allowed on July 1, 2023,
height for a commercial or residential building located in its jurisdiction within 1 mile
of the proposed development or three stories, whichever is higher."

The draft stores the "three stories" as a height cap (0.3.0 rules r036 and r069, field
`height_max_stories` 3; the (d)2. and (d)3. three-story rules r038, r071, r043 and r076
do the same; 0.1.x ids r038 and r076). Read as a cap, it would lower heights: on a test
run of the earlier draft (0.1.1, the same field and value) on the Alachua sample, mixed-use classes dropped from 6
to 3 stories (5,950 parcels) and industrial from 5 to 3 (1,663); the run was not repeated
on the 0.3.0 draft. Our reading is that it is a floor (the lowest height a local
government may impose).

Questions:
6. Is "three stories, whichever is higher" a floor, so the allowed height is the higher of
   three stories and the highest height within 1 mile?
7. "Highest currently allowed ... height for a commercial or residential building located
   in its jurisdiction within 1 mile": should this be the highest height any zoning
   district allows within 1 mile, or the tallest building actually built within 1 mile?
   Which Alachua data source would you use?

### 17.4 Optional local height limit next to single-family homes (paragraph (d)2., cities only)

Statute: "If the proposed development is adjacent to, on two or more sides, a parcel zoned
for single-family residential use that is within a single-family residential development
with at least 25 contiguous single-family homes, the municipality may restrict the height
of the proposed development to 150 percent of the tallest building on any property
adjacent to the proposed development, the highest currently allowed, or allowed on July 1,
2023, height for the property provided in the municipality’s land development regulations,
or three stories, whichever is higher, not to exceed 10 stories." The same paragraph also
says: "A story may not exceed 10 feet in height measured from finished floor to finished
floor, including space for mechanical equipment."

Questions:
8. Should the model assume cities use this optional limit wherever a parcel qualifies, or
   assume they do not (it is "may", not "must")?
9. Does the 10-foot story rule apply to every story counted under paragraph (d)2., or only
   in the case described in the sentence just before it? The county section has no
   10-foot story sentence.

### 17.5 Affordability condition (paragraph (a)1.)

Statute: the use is allowed "if at least 40 percent of the residential units in a proposed
multifamily development are rental units that, for a period of at least 30 years, are
affordable as defined in s. 420.0004".

The engine does not yet price this condition (no rent limit on the 40 percent).

Question 10: for the pro forma, which income band should the affordable 40 percent use
(the s. 420.0004 definition covers several bands), and should the model use the Florida
Housing Finance Corporation rent limits for Alachua (already a data layer) for those
units?

### 17.6 Which land is eligible (paragraph (a)1.)

Statute: the use is allowed "in any area zoned for commercial, industrial, or mixed use;
in portions of any flexibly zoned area such as a planned unit development permitted for
commercial, industrial, or mixed use; on property owned by a county, municipality, or
school district; and on property that is more than 3 acres in size and owned by a
religious institution".

Questions:
11. "More than 3 acres": the statute says strictly more than 3 acres. Confirm a parcel
    of exactly 3 acres is not eligible. (The 0.1.x and 0.2.0 drafts stored 3 as a minimum,
    0.2.0 rules r004 and r017; the 0.3.0 draft has no rule for this test yet, review
    question 9.)
12. Planned unit developments: when zoning only says "PUD", how should the model decide
    which part is "permitted for commercial, industrial, or mixed use"?

### 17.7 Dates

Statute: paragraph (p) "This subsection expires October 1, 2033." (0.3.0 rules r060 and
r091). Subparagraph (a)2. ends "This subparagraph expires July 1, 2030." (0.3.0 rules
r032 and r065).

Question 13: over the five-year horizon (2026 to 2031), should the model stop applying
subparagraph (a)2. after July 1, 2030 and treat the rest of subsection (7) as in force for
the whole horizon?

### 17.8 Answer lines

Copy into the answer sheet (section 14): `17.<question number>: <answer> | source or
reasoning | your name | date`.
