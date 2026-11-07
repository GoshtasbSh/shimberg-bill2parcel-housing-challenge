# Session V07: B13 district join + geo-cell key; B0b evidence rows

This report covers session V07 (RUNBOOK-v2 V07, A2-10, A1-6 place join and county_area). Session V07 wrote it on 2026-11-07, in caveman style (STATUS Decisions "Caveman style").

Branch v3/V07 from main 5524f3b; main 56d7074 merged in (STATUS rows only). Worktree worktrees/V07. Local commits only, not pushed.
Agent runs used 7 of 8:
- WP2: builder Research Synthesist; checker Statistician FAIL; round 1 builder Research Synthesist; checker Statistician FAIL, one LOW-grade slip logged, see BUGS.
- WP1: builder Web GIS Developer (stopped twice by the lead's CPU holds); checker Spatial Data Scientist (all gates PASS except mypy; mypy fixed by the session lead: 3 `# type: ignore[import-untyped]` lines in bench/b13.py).

## DONE

### WP1 B13 district point join + geo-cell atom key (D-3.7, D-4.4, ARCH-8 join, ARCH-10 key part)
- Fetch: tl_2025_12_sldl.zip and tl_2025_12_sldu.zip, through Guard (b2p.download), team lead approval (STATUS Decisions "V07 TIGER districts (A3 exception)", 56d7074).
  - 1 attempt each; raw zips deleted.
  - Kept: GEOID, district code, NAMELSAD, geometry (EPSG:4269, same CRS as the parcel lon/lat, no transform).
  - $B2P_DATA_DIR/geo/fl/tl_2025_sldl.parquet and tl_2025_sldu.parquet, point join only, never drawn.
- data.lock +2 rows, geo-tl-sldl (120) and geo-tl-sldu (40):
  - licence class permissive, text "public domain (US government work)", as the geo-cb rows;
  - sha equals the parquet source_sha256 metadata;
  - NOTICE regenerated.
- engine/b2p/districts.py (new): point join.
  - shapely STRtree covers query, so a point on a boundary counts as inside;
  - shared edge or vertex: lowest GEOID wins;
  - outside every district, or no point: NULL and counted;
  - one row per parcel id (first row, the parcel_place rule);
  - a county cross-check against tl_2025 county is counted, and points never move.
  - Writes store/parcel_districts/co_no=NN/part.parquet through a scratch folder and swap_in.
- Pipeline wiring:
  - states.py: SourceSpec.keep, join_file.
  - states/fl.yaml: point_join house/senate sources.
  - geo.py: build_point_join, join_path; CLI `b2p geo build --point-join`.
  - store.py: district lookup beside the place lookup; parcel_districts view.
  - parcels_view.py/.sql and pipeline.py PARCEL_COLUMNS: + sldl, sldu.
- histograms.py: GeoCell, atom_cell, cells, place_keyed.
  - The atom key gains the geo cell, county x House x Senate, plus place_geoid (route a, see A2-10).
  - Strata, bins, units, parcels and affected are unchanged; collapsing the cells gives exactly the old atoms.
- simulate.py: feasible_by_cell and _feasible_sums, exact per-draw sums per cell. runs.py: place_key=True.
- bench/b13.py (new): join wall, atom counts before and after, geo-cell cell and byte counts (A2-10).
- Tests: engine/tests/test_districts.py (12), engine/tests/test_geo_cells.py (8); test_store, test_geo updated.

### A2-10 (inside WP1): exact per-draw city / unincorporated total
- Byte measurement (formula from D-4.4: cells x 8 sides x 1,024 draws x 8 B; cap 268,435,456 B per run):

| route | Alachua cells | Alachua bytes | statewide cells (`estimate`) | statewide bytes (`estimate`) |
|---|---|---|---|---|
| (a) place_geoid in geo-cell key | 21 | 1,376,256 | 833 (591 place pieces + 242 unincorporated rests) | 54,591,488 |
| (b) geo cells only, place rollup for scoped runs only | 6 | 393,216 | 272 | 17,825,792 |

- The statewide counts are an `estimate`:
  - from a polygon overlay of TIGER 2025 FL places and districts with the county file;
  - pieces under 1 ha are dropped (`estimate` threshold);
  - boundary outlines only, no parcels or model data.
- Route chosen: (a).
  - The byte figures are the D-4.4 formula (cells x 8 sides x 1,024 draws x 8 B), not bytes measured on disk; the per-draw store is built in V23 (B9).
  - D-4.4 other parts, without the geo-cell outputs: 137 MB - 33 MB (the old ~500-cell assumption) ≈ 104 MB (`estimate`), so the cap leaves 256 - 104 ≈ 152 MB of room for geo-cell outputs.
  - Route (a) needs 54.6 MB of that room, so the store comes to ≈ 158 to 159 MB of 256 MB (`estimate`): it fits, with about 97 MB to spare.
  - So the V30 Municipality rollup for every bill fits (A2-10 light item; V30 decides).
- Gate: a city-scoped fixture's city total equals the per-draw sum of its parcels exactly; a NULL or '' place counts as unincorporated (test_geo_cells). Checker planted fixture: 3 cities, NULL and '' places, random districts; each city, the unincorporated total and each House rollup are exact per draw.

### A1-6 (V07 part): place join and county_area
- City membership: the existing parcel_place lookup (places-census, TIGER 2025 places, already local; no fetch).
- rules.py: Scope.county_area, unincorporated | whole_county | unset, allowed on a county scope only.
  - Default (effective_county_area): an ordinance means unincorporated; a bill or synthetic file means whole_county.
  - rules_hash leaves out an unset county_area, so every existing rules hash is unchanged (rules sha e954414 same on the real run).
- eligibility.py in_scope: a county scope that resolves to unincorporated now needs place '' or NULL. The old code included city parcels (A1-6.1 bug).
- compiler/assemble.py: COUNTY_AREA_REVIEW note flags the field for review in drafts.
- docs/schemas/rules-file.schema.json and app/src/api/types.ts regenerated (types.ts also carries the WP2 BetaRow types).
- Tests: test_eligibility, test_rules, test_compiler_assemble (city-scope bill changes no parcel outside the city; a county ordinance does not touch incorporated parcels unless whole_county).

### WP2 B0b evidence rows (D-1.4, D-1.33)
- engine/b2p/evidence.py: BetaRow, optional Study.beta_row, Study.label, ScreenRow, ReformScreen, screen_reforms.
  - BetaRow fields: numerator, numerator_type (stock/flow), denominator (allowed-capacity change %), elasticity, SE, horizon_years, page, journal_version_opened, reform_id, role (capacity / cost_side_check), design_tier, mixture_candidate, time_path, se_tag/se_formula.
  - Strict: SE and horizon are strict floats > 0 or exactly "NOT FOUND"; any spelling of NOT FOUND (case, whitespace) normalises to NOT FOUND.
  - Constants CASE_ESTIMATE, CASE_MIXTURE, EXISTING_UNITS_LABEL, CHECK_ONLY, NOT_FOUND; reform type impact_fees.
  - The derived flag comes from the study, so it is not stored twice.
- Loader refusals for a mixture candidate:
  - a candidate missing SE, reform_id, denominator, horizon or numerator_type (or with any of them NOT FOUND);
  - a derived row;
  - a cost-side check row;
  - two candidates of one reform_id (reform counted once).
- screen_reforms gives each study qualifies yes/no with its reasons, plus the count of independent qualifying reforms and the case: "c: estimate sweep" below 2, "d: mixture" at 2 or more. Only mixture candidates can qualify.
- evidence/studies.yaml 1.0.0 -> 1.1.0: header rules, changelog, new rows buchler_lutz_2024_zurich, freemark_2020_chicago, burge_ihlanfeldt_2006, beta_row on auckland_aup_jue_2023 and auckland_implied_rate.
- D-1.33: fl_missing_middle_certs labelled "existing units, not new supply".
- docs/schemas/evidence-studies.schema.json regenerated (`b2p schemas export`; the other schemas are byte-identical).
- Tests: engine/tests/test_evidence_beta.py (new; refusal, screen, label and schema tests); test_evidence.py GRAPH_TAGS +3 ids.
- Kept unchanged: derive_prior, priors_payload, existing derived rows, the test_evidence.py:188 test.

## NOT DONE
- Journal versions not opened for Büchler & Lutz (ScienceDirect 403; the ERES 2022 working paper was opened) and Burge & Ihlanfeldt 2006 (subscriber only). Library access needed (N8). Fields stay NOT FOUND. CARRYOVER -> V17 (beta prior; protocol.yaml before the sealed read).
- auckland_synthetic_2026 not reopened, so it has no beta_row. CARRYOVER -> V17.
- The B13 join bench at statewide size (D-3.7): Alachua only on this Mac (A3). CARRYOVER -> Phase S (V24-S).
- feasible_by_cell is not yet on the run path (tests and bench only); the per-draw geo-cell store is V23 (B9). Owner V23.
- The atom count on the full ARCH-10 key (pattern, valuation path, fee_stack_id) is measured once at B7a-1. Owner V17.

## BUGS
- WP2 qualifying count wrong, found by the checker.
  - Cause: the builder marked buchler_lutz_2024_zurich as a mixture candidate with elasticity 0.123. In the source that value is a semi-elasticity: log change of living space m2 per one-step change of an ordinal zoning code in stories (ERES 2022 WP p.26 eq. 20, Table 1 p.17, p.31 Table 3 col 1), from a changes-on-changes regression without fixed effects.
  - Fix (round 1): mixture_candidate false; elasticity, denominator, SE and design_tier NOT FOUND; 0.123 (SE 0.034) kept in the note as a semi-elasticity, not converted at the mean (that would be derived arithmetic). Count 1 -> 0; case c either way.
  - Tests: test_the_real_library_has_no_qualifying_reform_so_case_c, test_the_zurich_row_keeps_its_coefficient_as_a_semi_elasticity.
- WP2 screen counted non-candidates.
  - Cause: screen_reforms ignored mixture_candidate, so a complete non-candidate row counted (a planted row gave case d).
  - Fix: only mixture candidates can qualify; others get reason CHECK_ONLY.
  - Test: test_a_check_only_row_never_qualifies_even_when_complete.
- WP2 NOT FOUND spellings.
  - Cause: "not found" (any case or spacing) passed as a real denominator.
  - Fix: a before-validator normalises every spelling.
  - Tests: test_a_non_canonical_not_found_denominator_is_refused, test_any_not_found_spelling_is_read_as_not_found.
- WP2 round-1 re-check slip, fixed in the lead's fix round (2026-11-07, no agent run).
  - A candidate with denominator "NOTFOUND", "NOT_FOUND", "n/a", "none" or "unknown" still loads and qualifies, because the denominator is free text.
  - The real library has 0 candidates, so the output was unchanged.
  - Fix: the BetaRow before-validator reads every placeholder word as NOT FOUND, compared on letters and digits only (empty, -, ?, n/a, NA, none, nil, null, nan, unknown, tbd, tba, NOTFOUND, NOT_FOUND, not-found); so a candidate with one is refused ("lacks denominator"), and a placeholder reform_id is never a reform.
  - Tests (failing first, 26 red): test_a_placeholder_denominator_is_refused (18 spellings), test_two_candidates_with_a_placeholder_denominator_never_qualify, test_a_placeholder_reform_id_is_not_a_reform.
- WP1 mypy red (bench/b13.py: 4 import-untyped errors).
  - Fix: `# type: ignore[import-untyped]` on the pyarrow.compute, pyarrow.parquet and shapely imports. mypy: "Success: no issues found in 77 source files".

## BENCH
- WP1 budget, declared by the builder before measuring: join wall <= 5 s Alachua; every untouched stage no regression vs bench/baseline.json (10% per-stage gate); atom growth reported, not capped.
- Join wall (real Alachua, 107,934 parcels):
  - builder: median of 5 0.218 s (0.216 / 0.233 / 0.221 / 0.218 / 0.207), RSS 288 MB; build-store total 1.95 s;
  - checker: in memory, median 0.186 s, RSS 266 MB.
  - Budget PASS.
- Atoms (real Alachua deterministic run, 5 default scenarios, 6 sides): 6,556 -> 6,802 with the geo cell (+3.8%) -> 6,856 with geo cell + place (+4.6%). Strata 26, units 300,359, atom parcels 279,470 unchanged. Checker re-measured the same on the HEAD copy and the worktree.
- Paired A/B (checker, BenchLock, 8 alternating rounds, load 4.0 to 4.6, so indicative only):
  - simulate total HEAD 1.481 vs V07 1.625 s (+9.8%), median paired diff +54 ms (+3.6%), noisy;
  - histograms build 0.190 vs 0.207 s (+9.3%, +18 ms; V07 slower in 7 of 8 rounds), from the 4.6% atom growth;
  - feasible_units 6.6 vs 6.6 ms (0%).
- `make bench`: exit 7, not judged (load 4.61). Against baseline: total 1.498 vs 1.450 s (+3.3%). Machine: fixed bench Mac; baseline parent sha: main 5524f3b's bench/baseline.json.
- Verdict: kept. No confirmed regression. The histograms +9.3% is inside the 10% gate but close; the judged bench at the merge gate (lead, load <= 4) decides.
- WP2: load_evidence median of 20 warm:
  - HEAD code + HEAD yaml 1.67-1.74 ms;
  - new code + HEAD yaml 1.67-1.71 ms;
  - new code + new yaml 2.38-2.50 ms.
  - The code is not slower; the +0.7 ms is YAML growth (410 -> 608 lines). screen_reforms ≈ 0.03 ms. Kept.

## NUMBERS
- Real fetch, 2026-11-07, Last-Modified 2025-09-22:
  - tl_2025_12_sldl.zip 2,332,116 B, sha 6aac297f…2716;
  - tl_2025_12_sldu.zip 1,301,645 B, sha 2f9336bb…573b.
- Real Alachua join:
  - 107,934 parcels, 107,934 distinct ids, 0 with no point;
  - every id has exactly one sldl and one sldu;
  - House 4 districts, Senate 3; ties 0/0; outside 0/0; no invalid TIGER shapes (House 120, Senate 40, county 67);
  - checker brute force, 2,000-parcel random sample: 0 mismatches.
- Real: 4 county mismatches. The FGIO point lies just outside TIGER 12001 (data, not a join bug):
  - 05296-002-000, 165.5 m inside Union 12125, gets 010/006;
  - 02708-000-000, 8.2 m inside Levy 12075, gets 022/009;
  - 02701-002-000, 1.9 m inside Levy, gets 022/009;
  - 19054-003-000, 0.5 m inside Putnam 12107, gets 020/007: the one-parcel cell 11 x 020 x 007, correct under the D-3.7 point rule.
- Real geo cells: Alachua 6 (county x House x Senate); 21 with place.
- Real run `b2p run simulate --counties 11 --draws 1024` (checker), 17 files:
  - byte-identical: counties.json, funnel.json, state.json, today.parquet, every scenario options.parquet and funnel.json;
  - differ: run.json (adds county_area: null per rule, git_commit), manifest.json (that sha, timestamps), run.log (timings).
  - Real 1,024 draws: per-draw sum of cells == feasible_units exactly (max abs diff 0.0).
- Real A1-6 (checker):
  - county ordinance, county_area unset or unincorporated: 50,224 parcels, 0 incorporated;
  - whole_county: 107,934;
  - bill, county_area unset: 107,934;
  - Gainesville municipality scope: 39,021 parcels, 0 outside the city.
- Evidence (opened 2026-11-07):
  - Büchler & Lutz, ERES 2022 WP (https://eres.architexturez.net/system/files/P_20220506172947_8912.pdf): 0.123, SE 0.034, p<0.01, 99,929 obs, p.31 Table 3 col 1; semi-elasticity; code 0.75 to 7.25, mean 2.50, SD 0.92 (Table 1 p.17).
  - Freemark 2020 (SAGE OnlineFirst, pp.1-32): Table 5 p.23 parking-class DiD 1.252 (SE 6.747) and 18.434 (12.569) units per district-year; Table 1 p.7 FAR +17% / +33%, parking -50% / -100%; horizon about 2 years; issue pagination NOT FOUND.
  - Auckland JUE 136 (2023) 103555 (Cowles reprint): 21,808 = 45.53 x 479, flow, 5 years, p.13; capacity denominator and SE NOT FOUND.
  - Burge & Ihlanfeldt 2006: all fields NOT FOUND (journal not opened).

## CHECKS
- WP2 checker (run 2), FAIL on the count (bug above). PASS: tests (45 passed), every evidence/schema importer (57 + 5 passed), ruff, mypy; hostile inputs (missing SE / reform_id, derived, cost-side, SE 0 / -0.03 / NaN / inf / "0.03" / True, horizon 0 / inf, duplicate reform_id, case and whitespace id variants: all refused or excluded with a reason); every beta_row number matches the opened sources (no invented value); D-1.33 label tested (test_evidence_beta.py:269, :277); load_evidence timing.
- WP2 re-check (run 5): items 1 and 2 PASS (Zurich row; screen 1 candidate + 1 complete non-candidate gives 1 / case c; 2 candidates of 2 reforms give 2 / case d). Item 3 partial (the placeholder-word slip, logged LOW). Schema export equals the committed schema. Take-up prior tests green. Header says 0 qualifying reforms. 0 em dashes.
- WP1 checker (run 7), all PASS except mypy, which the lead fixed:
  - join wall; hostile synthetic inputs (shared edge, vertex, outside, NaN / None point, duplicate ids, multipolygon hole, None id): all correct;
  - atoms before / after, county outputs byte-identical, exact per-draw cell sums;
  - A2-10 and A1-6 tests, plus the checker's own city fixture;
  - full pytest 3,744 passed, 1 skipped, 1 failed (test_interrupt_kills_the_whole_time_child_tree, passes alone: load flake);
  - ruff check, ruff format (350 files), import_lint, call_lint, `notice --check`, test_states (A2-3) PASS;
  - pnpm typecheck exit 0, lint:hex ok;
  - data.lock rows PASS; paired bench, no confirmed regression.
- Final `make test lint` (session lead, after the main merge, at 03d41e0): EXIT 0.
  - pytest "3830 passed, 1 skipped, 1 warning in 317.32s";
  - vitest "Test Files 25 passed (25)", "Tests 354 passed | 9 skipped (363)";
  - playwright "31 passed (15.2s)";
  - ruff "All checks passed!", "351 files already formatted";
  - mypy "Success: no issues found in 77 source files";
  - "lint-hex: ok".
- Fix round `make test lint` (session lead, 2026-11-07, after the lead's "clear"): EXIT 0.
  - pytest "3856 passed, 1 skipped, 1 warning in 323.07s";
  - vitest "Tests 354 passed | 9 skipped (363)";
  - playwright "31 passed (19.1s)";
  - ruff "All checks passed!", "351 files already formatted";
  - mypy "Success: no issues found in 77 source files";
  - "lint-hex: ok".
- `make bench` not re-run at end (load above 4 all session); judged bench at the merge gate. `graphify update .` run (graphify-out, not committed).
- Skills: caveman, find-skills (registry spatial hits all < 100 installs; token-efficiency 2.6K installs not installed; none installed), data-quality-frameworks, citation-management, python-patterns, superpowers:test-driven-development, superpowers:systematic-debugging, superpowers:verification-before-completion, caveman:surgical-patch.
- LOW (WP1):
  - county mismatches are counted only, never flagged in an output;
  - with no place lookup, place_geoid is NULL everywhere, so a county ordinance silently covers city parcels (eligibility.py:229); refuse instead when the lookup is missing;
  - feasible_by_cell is not on the run path yet;
  - TDD order not kept (most code before its tests);
  - histograms +9.3% at load 4 to 4.6 (inside the gate).
- LOW (WP2):
  - SE with se_tag estimate still qualifies (warning only);
  - Freemark horizon_years 2.0 is the shorter of about 2 and about 2.75 years;
  - nothing outside tests reads elasticity or screen_reforms yet;
  - test_cli.py::test_console_script_b2p_validate_runs failed once under load, then passed twice.

## FOR THE TEAM LEAD
- READ: qualifying-reform count = 0 (case "c: estimate sweep").
  - The headline beta is not a study mixture; it is `estimate` with the pre-registered sweep (V17/V18).
  - The only shared-unit value (Büchler & Lutz, Zurich) is a semi-elasticity per zoning-code step, in living space, from a working paper.
  - Freemark 2020 is a cost-side check only.
- CONFIRMED (team lead 2026-11-07, see the DECIDED line below): the TIGER 2025 SLDL/SLDU districts (120 House, 40 Senate, Last-Modified 2025-09-22) are the 2022 plan in force (FINAL-REPORT §6 item 16, D-3.7 N6), so district numbers may render.
- TEAM NOTE: the A2-10 statewide cell count (833 / 272, `estimate`) came from an overlay of the TIGER FL places (existing places-census layer) and district outlines on this Mac. Boundary outlines only; no parcels or model data outside Alachua.
- TEAM NOTE: A1-6 default "a county ordinance covers unincorporated land" is coded from AMENDMENT-A1 A1-6.1. Fla. Const. art. VIII §1(f)-(g) is not opened or cited; V19 must open and quote it before relying on it.
- TEAM NOTE: 4 Alachua parcels have FGIO points 0.5 to 165.5 m outside the TIGER Alachua outline. They take the district at their point (D-3.7 rule); one forms its own cell (11 x 020 x 007, 1 parcel). k-suppression of small cells is ARCH-19 (V27).
- A2-10 result: route (a), place_geoid in the geo-cell key. Its 54.6 MB (formula, not measured on disk) fits the ≈ 152 MB left after D-4.4's other ≈ 104 MB, so the store is ≈ 158 MB of 256 MB (`estimate`), and the V30 Municipality rollup for every bill fits.
- DECIDED (team lead 2026-11-07): districts = the 2022 plan, via TIGER 2025 (D-3.7 N6); the row goes on main with the merge.
- Judged `make bench` owed at the merge gate (load was 4.0 to 4.6 all session).

## NEXT
- Lead: independent check, judged bench, merge.
- V17: full ARCH-10 key count at B7a-1, the beta sweep (case c), journal versions if access appears.
- V23: per-draw geo-cell store using feasible_by_cell.
- V24 / Phase S: statewide join bench.
- V30: Municipality rollup (fits).

SKILLS USED: caveman, find-skills, data-quality-frameworks, citation-management, python-patterns, superpowers:test-driven-development, superpowers:systematic-debugging, superpowers:verification-before-completion, caveman:surgical-patch
READY: unblocks V17, V20, V23, V24
