# Session V21-rows report: completeness worklist rows 1 and 2 (D-1.27, D-3.18)

This report covers branch v3/V21-rows1 from main cc81af38, the lead's queue of 2026-11-23 (COMPLETENESS-WORKLIST rows for V21). Session V26-sobol wrote it; tests came first. Row 3 (D-3.17) is planned below, not built.

## Row 1, D-1.27 (lead decision B)
- available_parking_dist_m and in_tod_area stay NOT FOUND. `scenario.MISSING_COLUMN_REASONS` holds why: no official TOD map; no parking layer without mobile home parks, no on-street layer, OpenStreetMap blocked by the licence gate (D-2.4). No DOR 028 estimate.
- The run now names every rule a missing column blocks: d025 and d026 (available parking), d027 to d030 (TOD; before, only the first TOD rule was named). `ScenarioRules.missing_columns` carries them into run.json and the manifest (left out when empty, so other runs keep their bytes).
- Every Figure of the scenario prints one cannot_say line per column: "Rules d025 and d026 are not simulated: the parcel column available_parking_dist_m is NOT FOUND (...)" (`figure.missing_column_lines`). Checked on the real Alachua run: both lines on the state and county bill Figures, none on the baseline Figure.
- TOD research: in_tod_area stays null for every parcel, never False. Alachua County ULDC Sec. 403.02.5 and Sec. 407.65 (Municode, accessed 2026-11-23) recognize a TOD as an approved project of 15 acres or more next to a rapid or express transit corridor, with no map. The Gainesville Code of Ordinances has no hit for "transit oriented" or "transit-oriented" (Municode search, accessed 2026-11-23), but the Transportation Mobility Element Policy 10.1.16 credits TOD-form development, so no source shows that either government recognizes no TOD area. Recorded in COMPLETENESS-WORKLIST row 1.

## Row 2, D-3.18 and D-3.4
- Each county's tier is computed at run time from its residential parcels (residential_use_codes, the D-3.14 denominator):
  - z: every zoning dimension of today (max_units_by_right, min_lot_per_unit_sqft, lot_coverage_max, height_max_stories) is a citation of the jurisdiction's own code (not PROXY, not a class pick fallback, not NOT FOUND);
  - f: the 1-unit option's impact fee has no missing part (found or none_levied, D-1.20);
  - p: the parking minimum is a citation of the jurisdiction's own code.
- The cuts (0.80, 0.20) are read from protocol.yaml thresholds.coverage_tier_cuts; a file without them is refused. Ladder: tier 1 when z, f, p >= 0.80; tier 2 when not tier 1 and z >= 0.20 or f >= 0.80; else tier 3; excluded with no estimate; not_computed only on a run written before the shares.
- The deterministic run.json holds coverage_counts per county; counties.json carries coverage_shares {z, f, p} beside coverage_tier (left out when None, so older runs keep their bytes); the replay file carries the shares, so `--from-atoms` gives the same rows.
- Real Alachua run: z 0.2575, f 0.9130, p 0.6307, so tier 2 ("partly local"; FI-32 hatch since z < 0.80). Independent check from the parcels table and today.parquet (no engine code): 91,325 residential parcels and 83,380 with complete fees, both MATCH. Lead add 2026-11-23: run.json coverage_counts also holds, per county, the residential parcels by zoning kind pattern (one SOURCE_KINDS name per zoning field, zoning_fields order) and by parking kind, so z is recounted as the all-citation pattern and p as the parking citations. Real run: z 23,519 and p 57,603 recount exactly; both tables sum to 91,325.

## Tests
- `test_v21_missing_columns.py` (6) and `test_v21_coverage_tier.py` (13): ladder cases including FI-32 (z = 0, f >= 0.80 is tier 2), refused shares, the protocol cuts, the per-county counts on planted arrays, and a planted 2.x run whose counties.json tier equals the ladder on its run.json counts.
- Lead 2026-11-23 wording: "k of n approved rules change the simulation; m are recorded but not simulated: ...; b are blocked by missing data (see below)", blocked rules not in k (3 tests; unchanged words when nothing is blocked).
- Existing tests changed on purpose, each pinning the old behaviour: test_livelocal_ops and test_v27a_today_law (every TOD rule named: elim and mixed, r011 and r026); test_figure_run (tier is the ladder on the shares, not not_computed); test_states keeps its goldens and lists coverage_shares among the gate keys it leaves out.
- Regression, 51 files reading the changed fields: 1079 passed, 5 failed before the updates above (the 4 pinned tests, plus the api child-process test, which passes alone, as on the lows branch); after them the failing files and every Figure test file: 160 passed. ruff, format, mypy (113 files) clean; `make types` regenerated openapi.json, types.ts and the county-result and run-manifest schemas.

## Real run A/B (Alachua, 1,024 draws, seed 42, V23-scratch store, outputs in /private/tmp)
| Output | Changes? | Why |
|---|---|---|
| counties.json | yes | coverage_tier not_computed -> tier_2, coverage_shares added |
| atoms/replay.json | yes | the flags carry the shares |
| places_unit.json | yes | run_hash inside only |
| manifest rules_simulated | yes | missing_columns d025-d030 |
| state.json, se.json, adu.json, new_plat.json, outcome_draws.parquet, places.parquet, deterministic/* | no | same bytes |
No headline number changes.

## Row 3, D-3.17 (planned, not built)
The count-predictive level band needs, per draw, the expected units per class and year k (Sum units x P x (1 - P)^(k-1), FI-6). The 2.x simulation keeps only the five-year total per group (Simulated.permits, one step) and no per-atom P, so the hazard pass must return class-year means. That touches the hot path (bench needed). Then the band is the seeded negative-binomial predictive (nb_k, upb from the fitted file) summed over five years ("years assumed independent", rho_y printed, FI-7), and band_basis becomes count_predictive on level Figures only; difference Figures keep parameter uncertainty only. The FI-6 sum test is a pure function test.

## NOT DONE
- Row 3 (above). Row 2 app test (a real tier renders with its pattern): app side, owner V30/V31.
- The full make test lint (lock).

graphify: 2 queries on this branch, used to locate the missing-column code (resolve, Resolved, rule_data_gaps) and the CountyFlags builder (county_flags, run_simulation); the rest was found with grep.

READY: unblocks the lead's review of v3/V21-rows1 (rows 1 and 2)
