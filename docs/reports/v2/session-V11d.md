# Session V11d report: "no per-lot cap" encoding

Session V11d builds the team lead's answer 1 of "V11c team-lead answers" (STATUS Decisions, 2026-11-15): a zoning district whose cited ordinance gives a density and no per-lot dwelling count lets density x lot area set the unit count, still bounded by every other cited limit. Branch v3/V11d from main 015efc7.

## WP1 BUILT (encoding: schema, loader, envelope path, baseline_build, tests)

### What changed
- `layers/zoning-rules/fetch.py`: a rules.yaml field may carry `per_lot_cap: none`. Allowed only on `max_units_by_right`, only with status cited, a quote in `value`, section, URL and access date, and never with a `number`. A NOT FOUND field may not carry it. The layer Parquet gets a new nullable column `per_lot_cap` ("none" or NULL).
- `engine/b2p/scenario.py`: `BaselineValue.per_lot_cap` ("none" or absent; left out of dumps when absent so existing tables keep their bytes and run hashes). Valid only with no value and a citation source, and only on the `max_units_by_right` key of a row. In the parcel grids a cited "no per-lot cap" is a known value (NaN, NOT FOUND flag false); a cited text with no number and no flag stays NOT FOUND as before.
- `engine/b2p/baseline_build.py`: `_v11c` writes a `per_lot_cap: none` rule as `{value: null, per_lot_cap: none, source: citation (url, section, read date, note "no per-lot cap; quote: ...")}`. A numeric cap and NOT FOUND are unchanged. `_cited_count` (pick tie-break) counts the cited no-cap key as cited. The class PROXY never uses it (it is not a count).
- Engine path, unchanged code: eligibility already read a NaN cap with no NOT FOUND flag as "uncapped" (`_unit_cap` gives inf), and the envelope already takes the smallest of cap, density, volume and option maximum. So a no-cap district now reaches that path; a NOT FOUND cap still makes the option `missing_inputs`.

### Bounds that bind (same as for a numeric cap)
- Density: min lot area per unit and max density (min lot per unit, `max_density_du_per_acre`); a NOT FOUND density stays a missing input.
- Volume: lot area x lot coverage x stories / unit size.
- Option maximum (for example small_apartments 9).
- Parking: NOT FOUND gates eligibility (`engine/b2p/eligibility.py:388`); the rate is a pro forma cost only (`engine/b2p/proforma.py:658` spaces per unit, `:665` spaces = units x rate, `:667` cost = spaces x cost per space). It is not a unit bound and takes no buildable area.
- Setbacks: not read anywhere. rules.yaml cites `front_setback`, `side_setback`, `rear_setback` (`layers/zoning-rules/fetch.py:42`), but `engine/b2p/baseline_build.py` `district_values` never reads them and `grep -rn setback engine/b2p` has 0 hits. The envelope bound is `engine/b2p/envelope.py:232-237` (coverage x stories volume, density, cap, option max).

### Tests (written first, red before the code)
`engine/tests/test_per_lot_cap.py`, 17 tests, synthetic districts only:
- schema: a cited no-cap row with a quote reads; refused with a number, another word, no quote or no section; refused on NOT FOUND; refused on any field but `max_units_by_right`; layer Parquet carries the column.
- baseline_build: no-cap gives cited, no value, the flag and the quote; numeric cap and NOT FOUND unchanged; `BaselineValue` refuses the flag with a value, a NOT FOUND source or a PROXY source; `BaselineRow` refuses it on another key.
- engine, one capped (6), three uncapped and one NOT FOUND district: resolve marks no-cap known and NOT FOUND NOT FOUND; small_apartments units 6 (cap binds), 8 (density binds), 9 (option max binds), 6 (coverage 0.1 volume binds); NOT FOUND cap and uncapped-with-NOT-FOUND-density are `missing_inputs`; a duplex on a no-cap lot is eligible.
- Red run before the code: `9 failed, 8 passed` (the 8 were refusals that pass on the old strict schema too).

### Evidence (commands run in this worktree, scratch exports set)
- `uv run pytest -q engine/tests/test_per_lot_cap.py`: red first (`9 failed, 8 passed`), then `17 passed`.
- Related suites (per_lot_cap, baseline_jurisdiction, envelope, layer_zoning_rules, not_found_missing, scenario, eligibility): `188 passed`.
- Full `uv run pytest -q -rs`: `5793 passed, 18 skipped` in 567 s, exit 0 (skips: real-data and Linux-only tests).
- `make lint`: exit 0 (ruff, format, mypy, import and call lint, hex lint).
- `uv run python -m b2p.baseline_build`: exit 0; `assumptions/baseline-zoning.yaml` and `.json` byte-identical (no rules row uses the flag yet; WP2 adds them).
- `uv run b2p data verify`: exit 0.
- `graphify update .`: done.

### Bench (builder timing, shared Mac, NOT JUDGED)
`uv run python -m bench run --cases sample_simulate,alachua_reproduce --warm 3`, median of 3, A/B on the same Mac and scratch store (main 015efc7 files swapped in for "before", then restored; the "after" run went first, at 14:55, "before" at 14:57):

| case / stage | before (main) | after (V11d) |
|---|---|---|
| sample_simulate total | 0.231 s | 0.228 s |
| sample_simulate deterministic and histograms | 0.148 s | 0.148 s |
| alachua_simulate_1024 total | 5.003 s | 5.451 s |
| alachua_simulate_1024 deterministic and histograms | 2.463 s | 2.710 s |
| alachua_reproduce process wall | 6.120 s | 6.252 s |

Load (uptime 1-min): before 3.97 to 4.38 (bench exit 7, "not judged"); after 3.44 to 4.70. Both runs sit far above the committed bench/baseline.json (V22, bench machine, alachua total 1.598 s), so the gap to the baseline is the shared machine and store, not this change. The only code on the run path is one extra boolean test per baseline grid cell (8 keys x a few dozen cells, once per resolve), so the Alachua spread is load noise. The lead runs the judged bench in a quiet window at the gate.

### Merge-step note
The zoning-rules Parquet has a new `per_lot_cap` column: after merge the lead re-runs `b2p data fetch zoning-rules --counties 11` (already in V11c item 7) so the main store carries it.

WP1 BUILT

## WP1 FIX (lead check PASS 8d73e23, fixes asked before WP2)
- BUG 1 (wrong output, older than V11d): `_lot_per_unit` rounded 43,560 / density to 4 dp, so 14 du/acre gave 3111.4286 (rounded up) and 43,560 / 3111.4286 = 13.99999998, which the envelope floor (1e-9 slack, `engine/b2p/envelope.py:131`) took to 13, not 14. Fix: keep the full-precision quotient (`engine/b2p/baseline_build.py`, `_lot_per_unit`). Tests: `test_min_lot_per_unit_is_the_exact_quotient_of_the_cited_density`, `test_density_times_lot_area_floors_exactly` (14 on 1 acre = 14; 7 and 12 exact; 43,000 sq ft = 13, which kills a 43,560 -> 43,000 mutant; 43,559 sq ft = 13; 8.5 floors to 8, which kills a floor -> round mutant; exactly 9).
- BUG 2: a whitespace-only quote passed for `per_lot_cap: none`. Fix: `layers/zoning-rules/fetch.py` refuses blank text. Test: `test_a_blank_quote_is_refused_for_no_cap`.
- Red before the fix: `3 failed, 23 passed`; after: `26 passed`.
- Baseline regenerated: one number changed, the multifamily PROXY sweep low 3007.7143 -> 3007.714285714286 (same cited densities, no 4 dp round). No row value changed.
- Full `uv run pytest -q -rs`: `5802 passed, 18 skipped` in 515 s, exit 0; `make lint`: exit 0.
- Bench not re-run: the only run-path change is the stored quotient (no new code on the hot path); the lead's judged bench covers it.

WP1 FIX BUILT

## WP2 BUILT (rules: Municode quotes, regenerated baseline)

All pages read in Claude in Chrome on 2026-11-15, about 10 s wait per deep link; no CAPTCHA or bot check appeared on any page (a DOM check for "captcha", "are you a robot" and "verify you are human" returned none each time). Values read from the table DOM cells.

### per_lot_cap: none (density x lot area governs), with the quote
| district | density quote | use quote | why no per-lot cap |
|---|---|---|---|
| Gainesville RMF-8 | Sec. 30-4.17 Table V-5: "Residential density (units/acre) ... Max. by right ... 20" | Sec. 30-4.16 Table V-4: "Multi-family dwelling - - - P P" (SF RC MH RMF-5 RMF-6 to 8) | V-5 rows: density, nonresidential building coverage, lot area, width, depth, setbacks, height; no dwelling count per lot |
| Gainesville U9 | Sec. 30-4.13 Table V-2: "Residential density by right (max. units per acre) ... 100" | Sec. 30-4.12 Table V-1: "Multi-family dwelling - - P P P P P P P P" (U1 to U9, DT) | V-2 parts A to I (block, lot configuration, intensity, frontage, placement, setbacks, height, floor height, glazing); no "per lot" text |
| Gainesville OF | Sec. 30-4.20 Table V-8: "Max. by right ... 30 30 20 20" (MU-1 MU-2 OR OF) | Sec. 30-4.19 Table V-7: "Multi-family dwelling P P P P S" (MU-1 MU-2 OR OF CP) | V-8 rows: density, nonresidential coverage, GLA, lot area, width, depth, setbacks, height |
| County R-2 | Sec. 403.09 Table 403.09.1: "Density Range—Dwelling units per acre 4—8 8—14 14—24" (R-2 R-2a R-3) | Ch. 404 Use Table: "Multiple-family dwelling" R-2/R-2a/R-3 = P | table rows: density, perimeter setbacks, height only |
| City CBD | Sec. 5.1.3 Table 5.1-3: "All uses ... 15" (Max. Gross Residential Density (DU/acre)) | Table 4.1-1: "Dwelling, multiple-family" CBD = P | columns: lot area, width, yards, height, coverage, FAR, density; note [2] dwellings not counted in FAR |
| City CI | Sec. 5.1.3 Table 5.1-3: "All uses ... 15" | Table 4.1-1: "Dwelling, multiple-family" CI = P | same columns |
| City RMF-8 (in V11c's density-only set; the decision's "RMF-8") | Sec. 5.1.2 Table 5.1-2: "Max. Gross Density (DU/acre)" 8; "Dwelling, multiple-family, group living ... 16,335 for site" | Table 4.1-1: "Dwelling, multiple-family" RMF-8 = P | columns: lot area, width, yards, height, lot cover, density |

URL fixes made with the quotes: Gainesville U9 and OF `max_units_by_right` cited the Sec. 30-4.17 page; they now cite their own Sec. 30-4.13 and Sec. 30-4.20 pages.

### 1 dwelling per lot (definition section quoted; STATUS answer 2)
- Gainesville SF: Sec. 30-2.1: "Single-family dwelling means a detached residential building consisting of one dwelling unit." Table V-4 SF: single-family dwelling P; attached dwelling, multi-family and small-scale multi-family "-"; ADU accessory (A, the separate ADU option).
- City of Alachua RSF-3: Sec. 10.2: "Dwelling, single-family detached, means a residential building containing not more than one dwelling unit to be occupied by one family"; "Manufactured buildings constructed for use as single-family dwelling units (manufactured home dwellings) are treated similar to single-family detached dwellings." Table 4.1-1 RSF-3: single-family detached P, manufactured home P, townhouse S, two- to four-family S, multiple-family and single-family attached blank.

### Kept NOT FOUND
- County RP (one of the seven): Table 403.18.1 gives lot areas ("Single-family detached, min (sq. ft) 8,500"; "Other residential or nonresidential use, min. (sq. ft) 15,000"), setbacks, height and "Building coverage, max (% of gross land area) 20%", but no density and no dwelling count; Sec. 403.18(c) ties residential use in a nonresidential FLU to "an integral part of the office/institutional structure", at most 50 percent of floor area. With no density, "no cap" cannot let density govern, so the code is silent and the cap stays NOT FOUND (reason now quotes this).
- County R-1a (single family): Ch. 404 Use Table: "Single-family attached dwelling" R1-aa/R-1a = P as well as detached, so the permitted uses are not only one-dwelling uses: NOT FOUND (unchanged).
- Gainesville RC: "2 per building" stays per building (unchanged NOT FOUND). Gainesville W, PD rows: unchanged NOT FOUND.
- Nonresidential coverage: unchanged (never used as residential coverage).

### Files
- `layers/zoning-rules/rules.yaml`: 10 `max_units_by_right` blocks (7 none, 2 one unit, RP reason).
- `layers/zoning-rules/manifest.yaml`: snapshot sha256 refreshed by `uv run b2p data fetch zoning-rules --counties 11` (scratch clone, exit 0).
- `assumptions/baseline-zoning.yaml` and `.json`: regenerated with `uv run python -m b2p.baseline_build` (exit 0).
- `engine/tests/test_layer_zoning_rules.py`: V11c tests moved to the 2026-11-15 decision (SF and RSF-3 cap 1, density-only rows need `per_lot_cap: none`, cited count 32 -> 34 = 7 + 2 + 9 + 16, a no-cap row's quote is its value). First full run before this: `3 failed` in exactly these V11c tests.
- `engine/b2p/envelope.py` `KNOWN_LIMITS` and `layers/zoning-rules/manifest.yaml` known_limits: "setbacks not modelled; lot coverage and height bound the footprint" (lead decision "V11d WP1 checks"); test `test_the_envelope_and_the_layer_say_setbacks_are_not_modelled` (red, then green).
- `engine/tests/test_per_lot_cap.py`: 4 real-table tests (no-cap districts carry a quote and no number; one unit only with the definition words; RP, R-1a, RC, W and PD stay NOT FOUND; picked baseline rows are known no-cap). Red on the old rules (assertions on RMF-8 per_lot_cap and SF number), green on the new.

### Baseline changes (head 67251df -> WP2), no pick changed (46 rows)
- `max_units_by_right` NOT FOUND for the engine -> known no cap: 11-0100 R-2 (multifamily), 11-0101 RMF-8 (multifamily), CBD (mixed), CI (commercial), 11-0103 RMF-8 (multifamily), U9 (mixed), OF (commercial).
- `max_units_by_right` NOT FOUND -> 1 (cited): 11-0101 RSF-3, 11-0103 SF (single_family).
- PROXY single_family `max_units_by_right`: NOT FOUND -> 1.0 (median of 2 jurisdictions, City of Alachua and Gainesville). See FOR THE TEAM LEAD 3.
- No other value changed.

### Evidence
- `uv run pytest -q engine/tests/test_per_lot_cap.py engine/tests/test_layer_zoning_rules.py`: `61 passed`.
- Full `uv run pytest -q -rs`: `5807 passed, 18 skipped` in 537 s, exit 0. `make lint`: exit 0.
- `uv run b2p data fetch zoning-rules --counties 11` (scratch): exit 0; `uv run b2p data verify`: `data.lock ok: 121 rows`; `uv run b2p data notice --check`: ok.
- `uv run python -m b2p.baseline_build`: exit 0.
- Bench: not re-run for WP2 (data and labels only, no engine code on the run path besides a constant); WP3 runs the Alachua deterministic runs.

WP2 BUILT

## WP2 FIX (lead check PASS 1f3f0c8, asked before WP3)
1. Gainesville Sec. 30-4.8(D)(1) (Municode read 2026-11-15, no bot check): "Multi-family development shall contain no more than six dwelling units per building and shall be in the form of single-family dwellings, attached dwellings, or small-scale multi-family when located within 100 feet of any property that is in a single-family zoning district, the U1 district, or a designated historic district." Per building, so Gainesville RMF-8, U9 and OF stay `per_lot_cap: none`; the quote is added to their notes. Test: `test_gainesville_no_cap_rows_note_the_per_building_limit_near_single_family`.
2. County Sec. 407.01 "Dwelling units on lot" (Municode read 2026-11-15, no bot check): "Where a single lot or parcel of land is used for a single-family attached or detached dwelling unit, only one (1) dwelling unit shall be allowed on the lot, except as otherwise provided for in this ULDC." In R1-aa/R-1a the Use Table permits only single-family detached and attached dwellings (multiple-family blank; ADU accessory), so the quote covers every by-right dwelling use: County R-1a `max_units_by_right` = 1, cited (was NOT FOUND, then PROXY-filled). Tests: `test_real_one_unit_only_where_the_definition_says_one_dwelling_unit`, `test_v11c_unit_caps_are_cited_only_where_the_code_states_one` (cited count 34 -> 35).
3. run.json now carries `envelope_known_limits` (from `b2p.envelope.KNOWN_LIMITS`): ["setbacks not modelled; lot coverage and height bound the footprint"]. Test: `test_run_json_names_the_envelope_known_limits` (red KeyError, then green).
- Baseline regenerated: County single_family row `max_units_by_right` NOT FOUND -> 1 (cited Sec. 407.01); the single_family PROXY is now the median of 3 jurisdictions (County, City of Alachua, Gainesville), still 1.0; Gainesville RMF-8, U9, OF notes longer. Layer refreshed in scratch (`b2p data fetch zoning-rules --counties 11` exit 0).
- Full `uv run pytest -q -rs`: `5809 passed, 18 skipped`, exit 0; `make lint`: exit 0. Commit 15eeda5.

WP2 FIX BUILT

## WP3 BUILT (effect on the Alachua deterministic run)

Command, same scratch store, both sides: `uv run b2p run deterministic --counties 11 --scenarios adu-benchmark,fees-benchmark,missing-middle-benchmark,parking-benchmark,transit-benchmark --out <V11d-scratch/runs/before|after>`, exit 0 both.
- before: main 015efc7 versions of the 9 changed engine, layer and assumption files checked out into the worktree (`git diff --stat 015efc7 -- engine/b2p layers assumptions` empty), run, then restored from HEAD (`git status` clean). Run id b12d7cfb.
- after: HEAD 15eeda5. Run id ed8e0d4d.
- Builder timings (shared Mac, NOT JUDGED): total 2.490 s before, 2.348 s after; uptime load 3.6 to 3.8.

### Eligible, missing_inputs and feasible per benchmark, side and option (funnel.json counts; * = changed)
| benchmark | side | option | eligible before -> after | missing before -> after | feasible before -> after |
|---|---|---|---|---|---|
| adu-benchmark | bill | ALL * | 10,065 -> 10,571 | 81,266 -> 73,488 | 33 -> 90 |
| adu-benchmark | bill | adu | 10,065 -> 10,065 | 39,538 -> 39,538 | 33 -> 33 |
| adu-benchmark | bill | duplex * | 0 -> 964 | 79,626 -> 38,175 | 0 -> 57 |
| adu-benchmark | bill | small_apartments * | 0 -> 1,282 | 81,266 -> 39,341 | 0 -> 0 |
| adu-benchmark | bill | townhouse * | 0 -> 964 | 79,626 -> 38,175 | 0 -> 0 |
| adu-benchmark | bill | transit_multifamily * | 0 -> 1,282 | 81,266 -> 39,341 | 0 -> 0 |
| adu-benchmark | bill | triplex_fourplex * | 0 -> 964 | 79,626 -> 38,175 | 0 -> 0 |
| adu-benchmark | today | ALL * | 10,065 -> 10,571 | 81,266 -> 72,689 | 417 -> 474 |
| adu-benchmark | today | adu | 10,065 -> 10,065 | 38,739 -> 38,739 | 417 -> 417 |
| adu-benchmark | today | duplex * | 0 -> 964 | 79,626 -> 38,175 | 0 -> 57 |
| adu-benchmark | today | small_apartments * | 0 -> 1,282 | 81,266 -> 39,341 | 0 -> 0 |
| adu-benchmark | today | townhouse * | 0 -> 964 | 79,626 -> 38,175 | 0 -> 0 |
| adu-benchmark | today | transit_multifamily * | 0 -> 1,282 | 81,266 -> 39,341 | 0 -> 0 |
| adu-benchmark | today | triplex_fourplex * | 0 -> 964 | 79,626 -> 38,175 | 0 -> 0 |
| fees-benchmark | bill | ALL * | 10,065 -> 10,571 | 81,266 -> 72,689 | 93 -> 93 |
| fees-benchmark | bill | adu | 10,065 -> 10,065 | 38,739 -> 38,739 | 93 -> 93 |
| fees-benchmark | bill | duplex * | 0 -> 964 | 79,626 -> 38,175 | 0 -> 0 |
| fees-benchmark | bill | small_apartments * | 0 -> 1,282 | 81,266 -> 39,341 | 0 -> 0 |
| fees-benchmark | bill | townhouse * | 0 -> 964 | 79,626 -> 38,175 | 0 -> 0 |
| fees-benchmark | bill | transit_multifamily * | 0 -> 1,282 | 81,266 -> 39,341 | 0 -> 0 |
| fees-benchmark | bill | triplex_fourplex * | 0 -> 964 | 79,626 -> 38,175 | 0 -> 0 |
| fees-benchmark | today | ALL * | 10,065 -> 10,571 | 81,266 -> 72,689 | 2 -> 2 |
| fees-benchmark | today | adu | 10,065 -> 10,065 | 38,739 -> 38,739 | 2 -> 2 |
| fees-benchmark | today | duplex * | 0 -> 964 | 79,626 -> 38,175 | 0 -> 0 |
| fees-benchmark | today | small_apartments * | 0 -> 1,282 | 81,266 -> 39,341 | 0 -> 0 |
| fees-benchmark | today | townhouse * | 0 -> 964 | 79,626 -> 38,175 | 0 -> 0 |
| fees-benchmark | today | transit_multifamily * | 0 -> 1,282 | 81,266 -> 39,341 | 0 -> 0 |
| fees-benchmark | today | triplex_fourplex * | 0 -> 964 | 79,626 -> 38,175 | 0 -> 0 |
| missing-middle-benchmark | bill | ALL * | 10,642 -> 11,148 | 81,266 -> 77,740 | 417 -> 474 |
| missing-middle-benchmark | bill | adu | 10,065 -> 10,065 | 38,739 -> 38,739 | 417 -> 417 |
| missing-middle-benchmark | bill | duplex * | 2,235 -> 3,199 | 77,391 -> 76,427 | 0 -> 57 |
| missing-middle-benchmark | bill | small_apartments * | 2,244 -> 3,526 | 79,022 -> 77,740 | 0 -> 0 |
| missing-middle-benchmark | bill | townhouse * | 2,235 -> 3,199 | 77,391 -> 76,427 | 0 -> 0 |
| missing-middle-benchmark | bill | transit_multifamily * | 0 -> 1,282 | 81,266 -> 39,341 | 0 -> 0 |
| missing-middle-benchmark | bill | triplex_fourplex * | 2,235 -> 3,199 | 77,391 -> 76,427 | 0 -> 0 |
| missing-middle-benchmark | today | ALL * | 10,065 -> 10,571 | 81,266 -> 72,689 | 417 -> 474 |
| missing-middle-benchmark | today | adu | 10,065 -> 10,065 | 38,739 -> 38,739 | 417 -> 417 |
| missing-middle-benchmark | today | duplex * | 0 -> 964 | 79,626 -> 38,175 | 0 -> 57 |
| missing-middle-benchmark | today | small_apartments * | 0 -> 1,282 | 81,266 -> 39,341 | 0 -> 0 |
| missing-middle-benchmark | today | townhouse * | 0 -> 964 | 79,626 -> 38,175 | 0 -> 0 |
| missing-middle-benchmark | today | transit_multifamily * | 0 -> 1,282 | 81,266 -> 39,341 | 0 -> 0 |
| missing-middle-benchmark | today | triplex_fourplex * | 0 -> 964 | 79,626 -> 38,175 | 0 -> 0 |
| parking-benchmark | bill | ALL * | 10,065 -> 10,571 | 81,266 -> 72,689 | 588 -> 609 |
| parking-benchmark | bill | adu | 10,065 -> 10,065 | 38,739 -> 38,739 | 588 -> 588 |
| parking-benchmark | bill | duplex * | 0 -> 964 | 79,626 -> 38,175 | 0 -> 21 |
| parking-benchmark | bill | small_apartments * | 0 -> 1,282 | 81,266 -> 39,341 | 0 -> 0 |
| parking-benchmark | bill | townhouse * | 0 -> 964 | 79,626 -> 38,175 | 0 -> 0 |
| parking-benchmark | bill | transit_multifamily * | 0 -> 1,282 | 81,266 -> 39,341 | 0 -> 0 |
| parking-benchmark | bill | triplex_fourplex * | 0 -> 964 | 79,626 -> 38,175 | 0 -> 0 |
| parking-benchmark | today | ALL * | 10,065 -> 10,571 | 81,266 -> 72,689 | 417 -> 438 |
| parking-benchmark | today | adu | 10,065 -> 10,065 | 38,739 -> 38,739 | 417 -> 417 |
| parking-benchmark | today | duplex * | 0 -> 964 | 79,626 -> 38,175 | 0 -> 21 |
| parking-benchmark | today | small_apartments * | 0 -> 1,282 | 81,266 -> 39,341 | 0 -> 0 |
| parking-benchmark | today | townhouse * | 0 -> 964 | 79,626 -> 38,175 | 0 -> 0 |
| parking-benchmark | today | transit_multifamily * | 0 -> 1,282 | 81,266 -> 39,341 | 0 -> 0 |
| parking-benchmark | today | triplex_fourplex * | 0 -> 964 | 79,626 -> 38,175 | 0 -> 0 |
| transit-benchmark | bill | ALL * | 11,214 -> 11,214 | 81,266 -> 77,740 | 417 -> 474 |
| transit-benchmark | bill | adu | 10,065 -> 10,065 | 38,739 -> 38,739 | 417 -> 417 |
| transit-benchmark | bill | duplex * | 0 -> 964 | 79,626 -> 38,175 | 0 -> 57 |
| transit-benchmark | bill | small_apartments * | 0 -> 1,282 | 81,266 -> 39,341 | 0 -> 0 |
| transit-benchmark | bill | townhouse * | 0 -> 964 | 79,626 -> 38,175 | 0 -> 0 |
| transit-benchmark | bill | transit_multifamily | 3,592 -> 3,592 | 77,674 -> 77,674 | 0 -> 0 |
| transit-benchmark | bill | triplex_fourplex * | 0 -> 964 | 79,626 -> 38,175 | 0 -> 0 |
| transit-benchmark | today | ALL * | 10,065 -> 10,571 | 81,266 -> 72,689 | 417 -> 474 |
| transit-benchmark | today | adu | 10,065 -> 10,065 | 38,739 -> 38,739 | 417 -> 417 |
| transit-benchmark | today | duplex * | 0 -> 964 | 79,626 -> 38,175 | 0 -> 57 |
| transit-benchmark | today | small_apartments * | 0 -> 1,282 | 81,266 -> 39,341 | 0 -> 0 |
| transit-benchmark | today | townhouse * | 0 -> 964 | 79,626 -> 38,175 | 0 -> 0 |
| transit-benchmark | today | transit_multifamily * | 0 -> 1,282 | 81,266 -> 39,341 | 0 -> 0 |
| transit-benchmark | today | triplex_fourplex * | 0 -> 964 | 79,626 -> 38,175 | 0 -> 0 |

### Where every changed count comes from (today side, joined to the store's zoning_code)
- missing_inputs -> not_allowed for duplex and every larger option (about 40,500 parcels per unit option: missing_inputs 79,626 -> 38,175 for duplex, of which 964 became eligible): single-family codes. Cited caps of 1: Gainesville SF (0103SF, 18,279; Sec. 30-2.1), County R-1a and the County single-family codes that share its row (0100R-1A 7,918, RE-1 1,791, R-1AA 1,305, R-1B 1,227, R-1C 996, RE 439; Sec. 407.01), City of Alachua RSF-3 and its class (0101RSF-3 1,318, RSF-6 373, RSF-1 320, RSF-4 228; Sec. 10.2). The single_family PROXY 1.0 (labelled PROXY, answer 5) for the jurisdictions with no read row: High Springs (0105R-2 1,538, R-1 850, R-3 510), Newberry (0108RSF-2 1,061 and others), Hawthorne, Archer, Micanopy, Waldo, La Crosse.
- missing_inputs -> eligible: Gainesville mixed-class codes (0103U9 303, U4 228, U6 168, U5 72, MU1 53, DT 52, U7 40, U8 32, OR 13, MU2 3 for duplex; 1,282 for small_apartments). They take the picked Gainesville mixed row, U9 (D-1.40 pick: one row per jurisdiction and class), now `per_lot_cap: none` (Table V-2 density 100). Binding limits today: duplex 2 = option maximum on most, density on 58, below minimum on 135; small_apartments 9 = option maximum on most, density 5 to 9 on 103, below minimum on 272.
- duplex feasible 0 -> 57 today (57 under the adu, missing-middle and transit bills, 21 under the parking bill, 0 under the fees bill): all in those Gainesville mixed-class codes (U6 16, U9 11, U4 9, U7 8, U8 6, MU1 6, U5 1).
- ADU counts are unchanged (10,065 eligible, 417 feasible today), as expected: no ADU input changed.
- Not yet unlocked, and why (duplex missing_inputs today, top reasons): Gainesville multifamily (RMF-8 row) lot coverage NOT FOUND, 2,347 parcels (Table V-5 prints nonresidential coverage only; answer 4); County multifamily (R-2) coverage and height NOT FOUND, 646; City of Alachua commercial (CI) height NOT FOUND, 236; agricultural caps NOT FOUND (County 12,298, City 608, Newberry 652); PD and other classes (all keys NOT FOUND, about 18,500); Gainesville two_family (RC per building) 894.

### Alachua atoms (`uv run python -I tools/atom_count.py <run>`, cap 256 MB)
| | before | after |
|---|---|---|
| atoms | 6,013 | 13,427 |
| valid_slots | 1,823 | 26,849 |
| valid_adu | 4,948 | 8,399 |
| missing_inputs_slots | 3,509,450 | 2,047,855 |
| ipc_bytes | 2,122,554 | 4,727,658 |
| over_cap | False | False |
| upper bound (one atom per lot) ipc_bytes | 303,412,218 (over cap) | same |

Run folders and the full trace: `worktrees/V11d-scratch/runs/`, `worktrees/V11d-scratch/wp3_trace.txt`, `worktrees/V11d-scratch/wp3_funnel.md` (scratch, not committed).

WP3 BUILT

## WP4 BUILT (own zoning-code rows: lead decision "V11d WP3 decisions")

Bug (accuracy, older than V11d): D-1.40 gave every parcel its jurisdiction x class row, so the Gainesville mixed-class codes U4 to U8, DT, MU-1, MU-2 and OR took the picked U9 row (density 100). Their own cited densities are U4 20, U5 75, U6 50, U7 50, U8 60, DT 150 (Table V-2) and MU-1 30, MU-2 30, OR 20 (Table V-8), so density-bound units were overstated (DT understated), and their own heights and parking were not used.

### Rules (`layers/zoning-rules/rules.yaml`, Municode read in Chrome 2026-11-15, no CAPTCHA or bot check)
For each of U4, U5, U6, U7, U8, DT (Table V-2 and V-1, Sec. 30-4.13 and 30-4.12) and MU-1, MU-2, OR (Table V-8 and V-7, Sec. 30-4.20 and 30-4.19), the two fields that V11c had left "not researched":
- `max_units_by_right`: cited, `per_lot_cap: none`, value = the density quote ("Residential density by right (max. units per acre) ... 12 15 20 20 75 50 50 60 100 150" for U1 to U9, DT; "Max. by right ... 30 30 20 20 30" for MU-1 MU-2 OR OF CP) and the use quote ("Multi-family dwelling - - P P P P P P P P"; "Multi-family dwelling P P P P S"); note = the table has no dwelling-count-per-lot row, plus the Sec. 30-4.8(D)(1) per-building quote.
- `approval_by_right`: cited true with the same use quote (P = permitted by right).
- Their density, height, parking, lot and ADU fields were already cited (V11a-prep) and are unchanged. Lot coverage stays NOT FOUND (Tables V-2 and V-8 print nonresidential coverage only; answer 4), so it falls to the mixed class PROXY 0.6, as for U9.

### Engine
- `engine/b2p/scenario.py`: `BaselineTable.code_rows` (rows of one exact zone code, `BaselineRow.zone_code`); both are left out of dumps when empty, so older tables and the test fixture keep their bytes and run hashes. Checks: every code row names a listed zone code of its own jurisdiction, at most one row per code, and a jurisdiction x class row never carries a zone_code. `_build_grids` appends one cell per code row after the jurisdiction x class grid; `index_parcels` gives a parcel its code row's cell when its zone code, jurisdiction and class all match, else the class pick as before (that fallback keeps its label: the picked district's citation, or PROXY where the jurisdiction has no row). The D-1.40 order holds inside a code row (own value, else class PROXY, else NOT FOUND). UI overrides (`with_overrides`, class-wide or "<jurisdiction>:<class>") also set the code rows of that class.
- `engine/b2p/baseline_build.py`: `code_rows()` emits one code row per zone code of every district that is not its class pick and cites its own per-lot cap (a number, or `per_lot_cap: none`). Today that is the 9 Gainesville codes above; picks, rows and PROXY are unchanged (checked: `rows`, `proxy` and `jurisdictions` equal to 15eeda5, only `code_rows` added).
- Tests (`engine/tests/test_per_lot_cap.py`, red first: 3 failed on the old schema and table): a U6-like parcel uses its own row (density 50) while a code with no own row and a parcel of another class use the class pick; NOT FOUND in a code row still takes the class PROXY; a code row must name a listed code of its jurisdiction (and never twice); a table without code rows dumps as before; the real table gives U6 50, U9 100, U4 20, DT 150, MU-1 30, OR 20, and CP (no own row) the commercial pick OF 20; a class or row override reaches code rows. `engine/tests/test_layer_zoning_rules.py`: cited count 35 -> 53 (9 caps + 9 by-right answers).

### Bench (builder, shared Mac, NOT JUDGED)
Index plus resolve on the 107,934 Alachua parcels, median of 9: 7.08 ms without code rows -> 7.34 ms with them (+0.3 ms) after reusing the existing zone-code hash pass (a second `index_in` first cost +1.4 ms and was removed). Deterministic Alachua run total 2.348 s (WP3) -> 2.340 s (WP4), load 3.3 to 3.7.

### Effect: WP3 after -> WP4 after (changed rows only)
| benchmark | side | option | eligible before -> after | missing before -> after | feasible before -> after |
|---|---|---|---|---|---|
| adu-benchmark | bill | ALL * | 10,571 -> 10,571 | 73,488 -> 73,488 | 90 -> 64 |
| adu-benchmark | bill | duplex * | 964 -> 964 | 38,175 -> 38,175 | 57 -> 31 |
| adu-benchmark | today | ALL * | 10,571 -> 10,571 | 72,689 -> 72,689 | 474 -> 448 |
| adu-benchmark | today | duplex * | 964 -> 964 | 38,175 -> 38,175 | 57 -> 31 |
| missing-middle-benchmark | bill | ALL * | 11,148 -> 11,148 | 77,740 -> 77,740 | 474 -> 448 |
| missing-middle-benchmark | bill | duplex * | 3,199 -> 3,199 | 76,427 -> 76,427 | 57 -> 31 |
| missing-middle-benchmark | today | ALL * | 10,571 -> 10,571 | 72,689 -> 72,689 | 474 -> 448 |
| missing-middle-benchmark | today | duplex * | 964 -> 964 | 38,175 -> 38,175 | 57 -> 31 |
| parking-benchmark | bill | ALL * | 10,571 -> 10,571 | 72,689 -> 72,689 | 609 -> 605 |
| parking-benchmark | bill | duplex * | 964 -> 964 | 38,175 -> 38,175 | 21 -> 17 |
| parking-benchmark | today | ALL * | 10,571 -> 10,571 | 72,689 -> 72,689 | 438 -> 434 |
| parking-benchmark | today | duplex * | 964 -> 964 | 38,175 -> 38,175 | 21 -> 17 |
| transit-benchmark | bill | ALL * | 11,214 -> 11,214 | 77,740 -> 77,740 | 474 -> 448 |
| transit-benchmark | bill | duplex * | 964 -> 964 | 38,175 -> 38,175 | 57 -> 31 |
| transit-benchmark | today | ALL * | 10,571 -> 10,571 | 72,689 -> 72,689 | 474 -> 448 |
| transit-benchmark | today | duplex * | 964 -> 964 | 38,175 -> 38,175 | 57 -> 31 |

Eligible and missing_inputs are unchanged (the code rows change no zoning answer: all 9 codes stay `per_lot_cap: none` and by right, like U9). Every change is units or feasibility on the 9 codes (`worktrees/V11d-scratch/wp4_trace.txt`):
- Lower own density (U4 20, MU-1 30, OR 20, U8 60): duplex units 2 -> 0 (below minimum) on 28 U4 and 2 MU-1 lots; small_apartments, triplex_fourplex and townhouse units fall (for example U4 small_apartments 2,229 -> 252 units).
- Higher own density (DT 150): small_apartments 108 -> 147 and townhouse 530 -> 1,021 units on DT lots.
- Own parking: U5, U6, U7 cite "1 per 3 bedrooms (min, residential)" (Sec. 30-4.15 A) where U9 cites "none (no residential vehicle minimum)": parking spaces now priced on those lots, so duplex feasible U6 16 -> 2, U7 8 -> 1, U5 1 -> 1 (units unchanged at 2).
- Duplex feasible today 57 -> 31 (adu, missing-middle and transit bills 57 -> 31, parking bill 21 -> 17, fees bill 0 -> 0). ADU unchanged.

### Main 015efc7 -> WP4 (the WP3 table, rerun)
| benchmark | side | option | eligible before -> after | missing before -> after | feasible before -> after |
|---|---|---|---|---|---|
| adu-benchmark | bill | ALL * | 10,065 -> 10,571 | 81,266 -> 73,488 | 33 -> 64 |
| adu-benchmark | bill | adu | 10,065 -> 10,065 | 39,538 -> 39,538 | 33 -> 33 |
| adu-benchmark | bill | duplex * | 0 -> 964 | 79,626 -> 38,175 | 0 -> 31 |
| adu-benchmark | bill | small_apartments * | 0 -> 1,282 | 81,266 -> 39,341 | 0 -> 0 |
| adu-benchmark | bill | townhouse * | 0 -> 964 | 79,626 -> 38,175 | 0 -> 0 |
| adu-benchmark | bill | transit_multifamily * | 0 -> 1,282 | 81,266 -> 39,341 | 0 -> 0 |
| adu-benchmark | bill | triplex_fourplex * | 0 -> 964 | 79,626 -> 38,175 | 0 -> 0 |
| adu-benchmark | today | ALL * | 10,065 -> 10,571 | 81,266 -> 72,689 | 417 -> 448 |
| adu-benchmark | today | adu | 10,065 -> 10,065 | 38,739 -> 38,739 | 417 -> 417 |
| adu-benchmark | today | duplex * | 0 -> 964 | 79,626 -> 38,175 | 0 -> 31 |
| adu-benchmark | today | small_apartments * | 0 -> 1,282 | 81,266 -> 39,341 | 0 -> 0 |
| adu-benchmark | today | townhouse * | 0 -> 964 | 79,626 -> 38,175 | 0 -> 0 |
| adu-benchmark | today | transit_multifamily * | 0 -> 1,282 | 81,266 -> 39,341 | 0 -> 0 |
| adu-benchmark | today | triplex_fourplex * | 0 -> 964 | 79,626 -> 38,175 | 0 -> 0 |
| fees-benchmark | bill | ALL * | 10,065 -> 10,571 | 81,266 -> 72,689 | 93 -> 93 |
| fees-benchmark | bill | adu | 10,065 -> 10,065 | 38,739 -> 38,739 | 93 -> 93 |
| fees-benchmark | bill | duplex * | 0 -> 964 | 79,626 -> 38,175 | 0 -> 0 |
| fees-benchmark | bill | small_apartments * | 0 -> 1,282 | 81,266 -> 39,341 | 0 -> 0 |
| fees-benchmark | bill | townhouse * | 0 -> 964 | 79,626 -> 38,175 | 0 -> 0 |
| fees-benchmark | bill | transit_multifamily * | 0 -> 1,282 | 81,266 -> 39,341 | 0 -> 0 |
| fees-benchmark | bill | triplex_fourplex * | 0 -> 964 | 79,626 -> 38,175 | 0 -> 0 |
| fees-benchmark | today | ALL * | 10,065 -> 10,571 | 81,266 -> 72,689 | 2 -> 2 |
| fees-benchmark | today | adu | 10,065 -> 10,065 | 38,739 -> 38,739 | 2 -> 2 |
| fees-benchmark | today | duplex * | 0 -> 964 | 79,626 -> 38,175 | 0 -> 0 |
| fees-benchmark | today | small_apartments * | 0 -> 1,282 | 81,266 -> 39,341 | 0 -> 0 |
| fees-benchmark | today | townhouse * | 0 -> 964 | 79,626 -> 38,175 | 0 -> 0 |
| fees-benchmark | today | transit_multifamily * | 0 -> 1,282 | 81,266 -> 39,341 | 0 -> 0 |
| fees-benchmark | today | triplex_fourplex * | 0 -> 964 | 79,626 -> 38,175 | 0 -> 0 |
| missing-middle-benchmark | bill | ALL * | 10,642 -> 11,148 | 81,266 -> 77,740 | 417 -> 448 |
| missing-middle-benchmark | bill | adu | 10,065 -> 10,065 | 38,739 -> 38,739 | 417 -> 417 |
| missing-middle-benchmark | bill | duplex * | 2,235 -> 3,199 | 77,391 -> 76,427 | 0 -> 31 |
| missing-middle-benchmark | bill | small_apartments * | 2,244 -> 3,526 | 79,022 -> 77,740 | 0 -> 0 |
| missing-middle-benchmark | bill | townhouse * | 2,235 -> 3,199 | 77,391 -> 76,427 | 0 -> 0 |
| missing-middle-benchmark | bill | transit_multifamily * | 0 -> 1,282 | 81,266 -> 39,341 | 0 -> 0 |
| missing-middle-benchmark | bill | triplex_fourplex * | 2,235 -> 3,199 | 77,391 -> 76,427 | 0 -> 0 |
| missing-middle-benchmark | today | ALL * | 10,065 -> 10,571 | 81,266 -> 72,689 | 417 -> 448 |
| missing-middle-benchmark | today | adu | 10,065 -> 10,065 | 38,739 -> 38,739 | 417 -> 417 |
| missing-middle-benchmark | today | duplex * | 0 -> 964 | 79,626 -> 38,175 | 0 -> 31 |
| missing-middle-benchmark | today | small_apartments * | 0 -> 1,282 | 81,266 -> 39,341 | 0 -> 0 |
| missing-middle-benchmark | today | townhouse * | 0 -> 964 | 79,626 -> 38,175 | 0 -> 0 |
| missing-middle-benchmark | today | transit_multifamily * | 0 -> 1,282 | 81,266 -> 39,341 | 0 -> 0 |
| missing-middle-benchmark | today | triplex_fourplex * | 0 -> 964 | 79,626 -> 38,175 | 0 -> 0 |
| parking-benchmark | bill | ALL * | 10,065 -> 10,571 | 81,266 -> 72,689 | 588 -> 605 |
| parking-benchmark | bill | adu | 10,065 -> 10,065 | 38,739 -> 38,739 | 588 -> 588 |
| parking-benchmark | bill | duplex * | 0 -> 964 | 79,626 -> 38,175 | 0 -> 17 |
| parking-benchmark | bill | small_apartments * | 0 -> 1,282 | 81,266 -> 39,341 | 0 -> 0 |
| parking-benchmark | bill | townhouse * | 0 -> 964 | 79,626 -> 38,175 | 0 -> 0 |
| parking-benchmark | bill | transit_multifamily * | 0 -> 1,282 | 81,266 -> 39,341 | 0 -> 0 |
| parking-benchmark | bill | triplex_fourplex * | 0 -> 964 | 79,626 -> 38,175 | 0 -> 0 |
| parking-benchmark | today | ALL * | 10,065 -> 10,571 | 81,266 -> 72,689 | 417 -> 434 |
| parking-benchmark | today | adu | 10,065 -> 10,065 | 38,739 -> 38,739 | 417 -> 417 |
| parking-benchmark | today | duplex * | 0 -> 964 | 79,626 -> 38,175 | 0 -> 17 |
| parking-benchmark | today | small_apartments * | 0 -> 1,282 | 81,266 -> 39,341 | 0 -> 0 |
| parking-benchmark | today | townhouse * | 0 -> 964 | 79,626 -> 38,175 | 0 -> 0 |
| parking-benchmark | today | transit_multifamily * | 0 -> 1,282 | 81,266 -> 39,341 | 0 -> 0 |
| parking-benchmark | today | triplex_fourplex * | 0 -> 964 | 79,626 -> 38,175 | 0 -> 0 |
| transit-benchmark | bill | ALL * | 11,214 -> 11,214 | 81,266 -> 77,740 | 417 -> 448 |
| transit-benchmark | bill | adu | 10,065 -> 10,065 | 38,739 -> 38,739 | 417 -> 417 |
| transit-benchmark | bill | duplex * | 0 -> 964 | 79,626 -> 38,175 | 0 -> 31 |
| transit-benchmark | bill | small_apartments * | 0 -> 1,282 | 81,266 -> 39,341 | 0 -> 0 |
| transit-benchmark | bill | townhouse * | 0 -> 964 | 79,626 -> 38,175 | 0 -> 0 |
| transit-benchmark | bill | transit_multifamily | 3,592 -> 3,592 | 77,674 -> 77,674 | 0 -> 0 |
| transit-benchmark | bill | triplex_fourplex * | 0 -> 964 | 79,626 -> 38,175 | 0 -> 0 |
| transit-benchmark | today | ALL * | 10,065 -> 10,571 | 81,266 -> 72,689 | 417 -> 448 |
| transit-benchmark | today | adu | 10,065 -> 10,065 | 38,739 -> 38,739 | 417 -> 417 |
| transit-benchmark | today | duplex * | 0 -> 964 | 79,626 -> 38,175 | 0 -> 31 |
| transit-benchmark | today | small_apartments * | 0 -> 1,282 | 81,266 -> 39,341 | 0 -> 0 |
| transit-benchmark | today | townhouse * | 0 -> 964 | 79,626 -> 38,175 | 0 -> 0 |
| transit-benchmark | today | transit_multifamily * | 0 -> 1,282 | 81,266 -> 39,341 | 0 -> 0 |
| transit-benchmark | today | triplex_fourplex * | 0 -> 964 | 79,626 -> 38,175 | 0 -> 0 |

### Alachua atoms (`uv run python -I tools/atom_count.py <run>`, cap 256 MB)
| | before (015efc7) | WP3 | WP4 |
|---|---|---|---|
| atoms | 6,013 | 13,427 | 12,897 |
| ipc_bytes | 2,122,554 | 4,727,658 | 4,541,458 |
| over_cap | False | False | False |

WP4 BUILT

## WP4 BUILT (part 2): Gainesville RMF-5, RMF-6, RMF-7, U3, U2 own rows; class pick labelled PROXY (lead check PASS e90fa97)

### 1. Own rows (Municode read in Chrome 2026-11-15, no CAPTCHA or bot check)
- RMF-5, RMF-6, RMF-7: Sec. 30-4.17 Table V-5 "Residential density (units/acre) ... Max. by right ... 12 12 12 12 10 14 20" (SF RC MH RMF-5 RMF-6 RMF-7 RMF-8: RMF-5 12, RMF-6 10, RMF-7 14); Sec. 30-4.16 Table V-4 "Multi-family dwelling - - - P P" (RMF-5 and RMF-6 to 8 = P). `max_units_by_right` cited `per_lot_cap: none` (no dwelling-count-per-lot row), `approval_by_right` cited true; Sec. 30-4.8(D)(1) per-building note on each.
- U3 (also on the RMF-8 pick, not in the lead's list; same pattern): Table V-2 density 20, Table V-1 "Multi-family dwelling - - P ..." (U3 = P): `per_lot_cap: none`, by right.
- U2: the lead asked for its multi-unit options to be not_allowed. The use table does not support that. Table V-1 U2 column: "Attached dwelling (up to 6 attached units) - P ..." (U2 = P), "Multi-family, small-scale (2—4 units per building) - P ..." (U2 = P), "Multi-family dwelling - - P ..." (U2 = -), "Single-family dwelling P P ..." (U2 = P). So duplex, triplex and fourplex forms are permitted by right in U2; only the multi-family dwelling (5 or more per building) is not. The code counts units per building, not per lot, so (as Gainesville RC, STATUS answer 2) U2's per-lot cap is NOT FOUND with that quote, `approval_by_right` is cited true, and U2 gets its own code row: its parcels no longer take the RMF-8 pick (no cap); the cap stays NOT FOUND (the multifamily class PROXY for the cap is NOT FOUND too). See FOR THE TEAM LEAD 10.
- `baseline_build.code_rows()` now also emits a code row for a district that cites its own by-right answer (U2). The baseline has 14 code rows (DT, MU1, MU2, OR, RMF5, RMF6, RMF7, U2, U3, U4 to U8); picks, rows and PROXY unchanged.

### 2. Class pick labelled PROXY
- `engine/b2p/scenario.py`: `ParcelIndex.fallback` is True where a parcel's values come from the D-1.40 class pick: the cell's row lists its district's zone codes and the parcel's code is not one of them and has no code row (another district of the class, or no code). `TodaySources.kind` returns PROXY for such a parcel's cited values, and `label` reads "PROXY: class pick <district> row (<jurisdiction> <class>, D-1.40), not the parcel's own district". A row that lists no zone codes (planted or legacy tables) covers its whole cell and never makes a parcel PROXY.
- `pick_summary(table, index)`: per jurisdiction and class, parcels on their own district, on own code rows, and on the class pick (PROXY), naming the picked district. run.json carries it as `baseline_sources` with a note.
- Real Alachua run: 38 of 46 cells have class-pick parcels; 15,668 parcels take the class pick (PROXY), 83,652 their own district, 7,228 their own code row. Largest: County single_family on R-1a 6,396 (RE-1, R-1AA, R-1B, R-1C, RE ...), High Springs single_family on R-2 1,594, City of Alachua other on PD-R 1,574, Gainesville industrial on W 999, County multifamily on R-2 967, City of Alachua single_family on RSF-3 949.

### Evidence
- Full `uv run pytest -q -rs`: `5822 passed, 18 skipped` (501 s), exit 0; `make lint`: exit 0; `b2p data fetch zoning-rules --counties 11` (scratch) exit 0; `python -m b2p.baseline_build` exit 0.

### Tests (red first: 4 failed)
`test_real_rmf_and_u3_parcels_use_their_own_density` (12, 10, 14, 20, 20), `test_real_u2_cap_is_not_found_not_the_rmf8_pick`, `test_class_pick_values_are_labelled_proxy_with_the_picked_row` (own code and code row citation, other code and no code PROXY, label names U9, summary counts), `test_run_json_counts_parcels_on_the_class_pick`; `test_v11c_by_right_answers_and_the_rest_stay_not_found` cited count 53 -> 62 (4 caps + 5 by-right answers), U2 in the NOT FOUND set.

### Effect: WP4 -> WP4 part 2 (same scratch store)
- Funnel (eligible, missing_inputs, feasible) per benchmark, side and option: unchanged in every row. Atoms 12,897 and ipc_bytes 4,541,458: unchanged.
- Why: every Gainesville multifamily parcel (RMF-5 to RMF-8, U2, U3) is still missing_inputs on `lot_coverage_max` NOT FOUND (Table V-5 and V-2 print nonresidential coverage only; answer 4; multifamily PROXY NOT FOUND), or not_allowed by use code. The new densities are in place for the day coverage is cited (V11e).
- Output rows that change (corrected after the lead's check: 4,143 today rows differ in some column; recount over every column with `worktrees/V11d-scratch/wp_rowdiff.py`):
  - `missing_today` and `reason_today`, 1,845 rows: U2 parcels now name both `max_units_by_right NOT FOUND (multifamily)` and `lot_coverage_max NOT FOUND (multifamily)` (duplex, triplex_fourplex, townhouse 327 each; small_apartments, transit_multifamily 432 each).
  - `fit_limit_today`, 2,631 rows: the envelope's binding limit on parcels that stay missing_inputs or not_allowed, now from their own densities: RMF-5 1,934 (option_max or density -> below_min, option_max -> density), U2 440, RMF-7 137, RMF-6 120. No status, unit or feasibility count changes.
- Main 015efc7 -> WP4 part 2: the WP4 table above holds unchanged (`worktrees/V11d-scratch/wp4b_funnel.md`).
- Builder timing (NOT JUDGED): deterministic run total 2.543 s at load 2.8.

WP4 BUILT (part 2)

## FINAL FIXES (lead check PASS 4e965f8)

1. U2 per-building limit. `layers/zoning-rules/fetch.py` Rule and `BaselineValue` take `per_building_max` (max_units_by_right only, positive, with a quote in value, note or reason). U2's per-lot cap stays NOT FOUND with `per_building_max: 4.0` and the Table V-1 quote ("Multi-family, small-scale (2—4 units per building) - P ..."; "Multi-family dwelling - - P ..."). `b2p.scenario` carries it as today's `max_units_per_building`; `b2p.eligibility._zoning` makes a multi-unit building option (BPS class 2-units, 3-4 units or 5+ units) not_allowed where its minimum units exceed it, with the reason "zoning class multifamily allows at most 4 units per building today; small_apartments needs 5". Duplex and triplex_fourplex (2 to 4) stay missing_inputs (per-lot cap and coverage NOT FOUND); the townhouse (BPS 1-unit, attached dwellings up to 6) is not a multi-unit building and is unchanged.
2. `proxy_flag` (options.parquet, today.parquet, the parcel inspector and API) is now True also where the parcel's zoning values come from the D-1.40 class pick (`ParcelIndex.fallback`), not only for a PROXY zoning class: 133 -> 15,676 parcels (15,543 new; 125 of the 15,668 class-pick parcels already had a PROXY class). The county-level PROXY note in `b2p.aggregate` ("any proxy") reads the same column.
3. Report counts corrected (WP4 part 2 Effect).
- Tests (red first: 3 failed): `test_a_per_building_max_needs_a_quote_and_only_on_max_units_by_right`, `test_real_u2_five_plus_options_are_not_allowed_smaller_stay_missing`, `test_proxy_flag_carries_the_class_pick`.
- Effect, WP4 part 2 -> final (`worktrees/V11d-scratch/wp4c_vs_wp4b.md`, `wp4c_rowdiff.txt`): small_apartments and transit_multifamily missing_inputs -> not_allowed on 432 U2 parcels each, today and under every bill (for example adu-benchmark today small_apartments missing 39,341 -> 38,909; ALL missing 72,689 -> 72,584); eligible and feasible unchanged; `proxy_flag` on 93,258 rows (15,543 parcels x 6 options); atoms 12,897, ipc_bytes 4,541,458 (unchanged). Builder run total 2.461 s at load 2.6 (NOT JUDGED).

FINAL FIXES BUILT

## FOR THE TEAM LEAD
1. Setbacks (WP1 FIX item 4): rules.yaml cites them, but the engine never reads them, for any district. They are not a unit bound and do not shrink the buildable area. LEAD DECISION (STATUS "V11d WP1 checks"): unmodelled in V11d; label added (envelope `KNOWN_LIMITS`, zoning-rules manifest known_limits). FOLLOW-UP: a setback needs lot width and depth and the parcel table holds only lot area, so a footprint needs the parcel polygon (a later envelope session, owner to be named).
2. Parking (WP1 FIX item 4): cost only (spaces x cost per space in the pro forma), plus a NOT FOUND gate. Surface parking takes no lot area today. Recommendation: in the same later envelope session, subtract the surface-parking footprint (spaces x a cited sq ft per space) from the buildable area, so that dense, uncapped lots are not overcounted. No change in V11d.
3. PROXY (WP2, settled in WP2 FIX): County R-1a is now cited at 1 (Sec. 407.01), so the single_family PROXY 1.0 (median of County, City of Alachua and Gainesville) fills only the seven unread jurisdictions, labelled PROXY (answer 5). It makes about 6,150 of their single-family parcels (sum of the WP3 trace rows for jurisdictions 0102 and 0104 to 0109) not_allowed for unit options instead of missing_inputs (WP3 trace). No decision needed unless the lead wants those kept missing_inputs.
4. Not in scope, same question: agricultural districts (County A, Gainesville AGR, City A) give a density and a minimum lot but no dwelling count per lot, and stay NOT FOUND. If the lead wants density to govern there too, they need the same `per_lot_cap: none` quotes (a later rules pass).
5. LOW (lead check): `engine/b2p/envelope.py:132` epsilon at n >= 100 units noted, no change.
6. Gainesville Sec. 30-4.8(D)(1) (WP2 FIX 1): at most six units per building, and only single-family, attached or small-scale multi-family forms, within 100 ft of a single-family, U1 or historic district. The engine models no building count and no distance to a neighbouring district, so it is not applied; small_apartments (5 to 9 units) on such lots may be overcounted. Recommendation: a later envelope session adds a "within 100 ft of SF/U1/historic" parcel flag (the parcel polygons and the zoning layer are in the store) and caps those Gainesville lots at 6 units per building, one building per lot unless the code allows more. FOLLOW-UP, owner to be named.
7. Picked-row reach (WP3): FIXED in WP4 (lead decision "V11d WP3 decisions"). The 9 Gainesville mixed-class codes now take their own code rows; any other code without its own cited cap still takes the D-1.40 class pick.
8. Next unlock (WP3): the largest remaining missing_inputs groups are Gainesville multifamily lot coverage (2,347; nonresidential-only row), County multifamily coverage and height (646), City of Alachua commercial height (236) and agricultural caps (13,500). Each needs a cited value or a decision; a rules pass, not engine work.
9. Merge step (main checkout, after merge): `b2p data fetch zoning-rules --counties 11` (new rows and the `per_lot_cap` column), `b2p data verify`, `b2p data notice --check`, `uv run python -m b2p.baseline_build` (output must equal the committed yaml and json).
10. U2 (WP4 part 2, settled in FINAL FIXES 1: 5+ unit building options not_allowed by the cited 2-4 per building limit): the lead first asked for all of U2's multi-unit options to be not_allowed. Table V-1 permits small-scale multi-family (2 to 4 units per building) and attached dwellings (up to 6) by right in U2; only the multi-family dwelling is "-". Not_allowed would be wrong for duplex, triplex and fourplex. U2 is encoded like RC: own code row, per-lot cap NOT FOUND, by right true. Decide if U2 should instead take a per-building reading (for example 4 per lot), which needs a cited rule for buildings per lot.
11. Class-pick PROXY (WP4 part 2): 15,668 Alachua parcels take the D-1.40 class pick and are now labelled PROXY (run.json `baseline_sources`; `Resolved.sources`). FINAL FIXES 2: `proxy_flag` now carries it per parcel (options.parquet, today.parquet). Recommendation: the parcel API and the parcel page show `Resolved.sources.label` per value (a later API or UI session).

## DONE
- WP1 (8d73e23) and WP1 FIX (67251df): `per_lot_cap: none` encoding and the exact whole-unit floor. Files: `layers/zoning-rules/fetch.py`, `engine/b2p/scenario.py`, `engine/b2p/baseline_build.py`, `engine/tests/test_per_lot_cap.py`.
- WP2 (1f3f0c8) and WP2 FIX (15eeda5): Municode quotes, cited caps of 1, setbacks label. Files: `layers/zoning-rules/rules.yaml`, `layers/zoning-rules/manifest.yaml`, `assumptions/baseline-zoning.yaml`, `assumptions/baseline-zoning.json`, `engine/b2p/envelope.py`, `engine/b2p/pipeline.py`, `engine/tests/test_layer_zoning_rules.py`, `engine/tests/test_pipeline.py`, `engine/tests/test_per_lot_cap.py`.
- WP3 (510ac36): before/after deterministic runs, funnel table, trace, atom counts. File: this report.
- WP4 (e90fa97): own zoning-code rows. Files: `engine/b2p/scenario.py`, `engine/b2p/baseline_build.py`, `layers/zoning-rules/rules.yaml`, `layers/zoning-rules/manifest.yaml`, `assumptions/baseline-zoning.yaml`, `assumptions/baseline-zoning.json`, `engine/tests/test_per_lot_cap.py`, `engine/tests/test_layer_zoning_rules.py`.

- WP4 part 2 (this commit): RMF-5, RMF-6, RMF-7, U3, U2 own rows; class pick labelled PROXY; run.json `baseline_sources`. Files: `engine/b2p/scenario.py`, `engine/b2p/baseline_build.py`, `engine/b2p/pipeline.py`, `layers/zoning-rules/rules.yaml`, `layers/zoning-rules/manifest.yaml`, `assumptions/baseline-zoning.yaml`, `assumptions/baseline-zoning.json`, `engine/tests/test_per_lot_cap.py`, `engine/tests/test_layer_zoning_rules.py`, `engine/tests/test_pipeline.py`.

## NOT DONE
- Setbacks, the parking footprint, the Gainesville per-building limit and the remaining NOT FOUND groups: CARRYOVER -> V11e (see NEXT).
- Judged bench: the lead's quiet-window bench at the gate.
- Chrome spot check of the official pages at the gate (the lead's checker read a mirror).

## BUGS
- Exact floor (pre-existing): 4 dp round of 43,560 / density made 14 du/acre on 1 acre give 13 units -> full-precision quotient -> `test_density_times_lot_area_floors_exactly`, `test_min_lot_per_unit_is_the_exact_quotient_of_the_cited_density`.
- Blank quote accepted for `per_lot_cap: none` -> refused in `fetch.py` -> `test_a_blank_quote_is_refused_for_no_cap`.
- Class pick overstated units (pre-existing, D-1.40 one row per jurisdiction and class): Gainesville U4 to U8, DT, MU-1, MU-2, OR used U9's density 100 -> own zoning-code rows (WP4) -> `test_a_parcel_uses_its_own_code_row_and_others_the_class_pick`, `test_real_gainesville_u6_parcel_uses_density_50_not_100`.

## BENCH
Builder timings only, shared Mac, NOT JUDGED (see WP1 Bench and WP3). `make bench` A/B in WP1: sample_simulate total 0.231 s -> 0.228 s; alachua_simulate_1024 total 5.003 s -> 5.451 s at load 3.4 to 4.7 (exit 7 "not judged"). Deterministic Alachua run total 2.490 s -> 2.348 s at load 3.6 to 3.8 (WP3), 2.340 s (WP4). WP4 index plus resolve on 107,934 parcels: 7.08 ms -> 7.34 ms (median of 9). The lead's check reported the benchmarks sha-identical to 015efc7. Verdict: kept, judged bench pending at the gate.

## NUMBERS
All real Alachua (CO_NO 11) unless named synthetic: WP3 funnel table and atom table above; tests use synthetic districts.

## CHECKS
- WP1 CHECK PASS 8d73e23, WP1 FIX CHECK PASS 67251df, WP2 CHECK PASS 1f3f0c8, WP4 CHECK PASS e90fa97, WP4 part 2 CHECK PASS 4e965f8 (lead, independent). FINAL FIXES d87f843 and the merge: not yet checked.

### FINAL STEP 0 (2026-11-15)
- `git merge main` (main 831defd, brings V19 cd179cb): merge commit e68bbf9, no conflict (STATUS.md merge=union keeps both sides' rows). No rebase, no stash.
- `uv run python -m b2p.baseline_build` on the merged tree: yaml and json unchanged (`git status` clean).
- Merged-tree deterministic run equals the pre-merge final run: `wp_rowdiff.py` "rows differing (any column): 0"; atoms 12,897, ipc_bytes 4,541,458.
- First `make test` on the merged tree: `1 failed, 5952 passed, 18 skipped`. The failure was `engine/tests/test_livelocal_ops.py::test_non_live_local_outputs_equal_the_base_commit_byte_for_byte` (V19 golden: hashes of the benchmark outputs on the real baseline, pinned to pre-V19 cd27610). Cause: V11d's baseline changes the per-lot cap fields on purpose. Proof: the V11d engine with main's (pre-V11d) baseline files gives hashes EQUAL to the fixture (dropping only the new field `max_units_per_building`); with the V11d baseline only `max_units_by_right`, `mm_max_units` and `transit_max_units` differ, in the 4 resolve sides of the 5 benchmarks (20 keys), and every pro forma hash is equal. First fix (61f3558, withdrawn on the lead's review: it dropped the 4 fields from the guard): `V11D_CHANGED` left them out of the compare.
- Golden regenerated at the V11d base (lead decision 2026-11-15): the compare keeps the full field set. `engine/tests/fixtures/v19/base-v11d-outputs.json` holds the hashes from the V11d head with the real baseline; its `_meta` names the base (61f3558) and the command `uv run python -I tools/v11d_golden_proof.py --write 61f3558`. The test reads that fixture (all fields). The pre-V19 fixture `base-cd27610-outputs.json` stays for the proof.
- Proof (kept, reproducible): `uv run python -I tools/v11d_golden_proof.py` (exit 0) prints "pre-V11d baseline 015efc7, V11d engine: 90 keys, 10 sides carry the new field max_units_per_building (left out), differing keys vs base-cd27610-outputs.json: 0 []". So, on the pre-V11d baseline, the V11d engine gives the cd27610 hashes for every field that existed before V11d. Old vs new fixture: 20 keys differ, only in the fields `max_units_by_right`, `mm_max_units`, `transit_max_units` (the V11d baseline) and `max_units_per_building` (new); every pro forma hash is equal. Rerunning `--write` gives a byte-identical fixture.
- Final run, scratch exports set, Node v22.22.3 first on PATH, port 4393 free:
```
5953 passed, 18 skipped, 2 warnings in 508.07s (0:08:28)
 Test Files  57 passed (57)
      Tests  765 passed | 20 skipped (785)
  158 passed (53.9s)
make test exit 0
lint-hex: ok
make lint exit 0
```
- After the golden regeneration: `uv run pytest -q` on test_livelocal_ops, test_livelocal_run, test_livelocal_wp3, test_dated_rules, test_dated_rule_files, test_setaside, test_per_lot_cap, test_pipeline, test_baseline_jurisdiction, test_layer_zoning_rules: `261 passed`; `make lint` exit 0.

## NEXT
Lead checks WP2 FIX, WP3 and WP4 part 2, runs the judged bench and the Chrome spot check at the gate, then merges with the FOR THE TEAM LEAD 9 commands.
Later session V11e (CARRYOVER, lead decision "V11d WP3 decisions"):
- FOR THE TEAM LEAD 1: setbacks (needs lot width and depth, the parcel polygon).
- FOR THE TEAM LEAD 2: surface-parking footprint in the buildable area.
- FOR THE TEAM LEAD 4: agricultural districts (density with no dwelling count per lot).
- FOR THE TEAM LEAD 8: the remaining NOT FOUND groups (Gainesville multifamily coverage, County multifamily coverage and height, City of Alachua commercial height, agricultural caps, PD and other classes).
- Also open: FOR THE TEAM LEAD 6, the Gainesville Sec. 30-4.8(D)(1) per-building limit within 100 ft.

SKILLS USED: caveman, superpowers:test-driven-development, superpowers:verification-before-completion, efficient-web-research
READY: unblocks V20 (e0), V21 (gate pending: judged bench in quiet window)
