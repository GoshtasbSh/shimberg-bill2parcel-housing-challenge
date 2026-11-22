# Session V19: Live Local engine side, dated rule files, livelocal.yaml D-1.27 edits

Branch v3/V19, base cd27610 (main with V18 merged 65df175). Worktree and scratch from the project lead's GO V19 (2026-11-15). Binding decisions: STATUS.md rows "TL8", "L0a" and "Lead decides team-lead questions".

## BENCH BUDGET (declared before any change, 2026-11-15)

- Non-Live-Local scenarios (every rules file without the new fields, and every benchmark): resolve and pro forma outputs byte-identical to the base; det wall within run-to-run noise (no stage slower by more than 1 %).
- Live Local scenarios (rules with an `op`, `jurisdiction_kind`, parking-cut fields or a set-aside): the new work is O(parcels) per rule in resolve plus one O(parcels) pass per option in the pro forma. Budget: at most +3 % det wall over the same scenario without those rules (`estimate`; builder timing on the shared Mac, not judged; the judged bench runs at the gate).

## STEP 0 (2026-11-15, 06:53-07:05 EST, base cd27610, scratch exports)

- `make test`: pytest `5776 passed, 18 skipped, 2 warnings in 561.30s`. The app step first failed with `sh: vitest: command not found` (the worktree had no app/node_modules); `pnpm -C app install --frozen-lockfile --offline` (pnpm store, no network) fixed it. Re-run: app vitest passed (no failure line), e2e `158 passed (53.5s)`, 44 skipped.
- `make lint`: `lint-hex: ok`, exit 0.
- Load during STEP 0: 3.5 to 4.7 (shared Mac).

## WP1 BUILT (engine side, B11a; D-1.21, D-1.26, D-1.27 fields, D-1.38)

Failing tests first: `engine/tests/test_livelocal_ops.py` (18 of 30 red before the resolve change), `test_setaside.py`, `test_dated_rules.py`; then the code.

What it does:
1. Rule fields (engine/b2p/rules.py, D-1.26): `op` (set, at_least, at_most, reference, scale_of_reference; default set), `reference` (rules/<id>.yaml table), `jurisdiction_kind` (municipality or county), `unincorporated` (county only), `distance_column` (parking_cut_transit_m only). A validator refuses every inconsistent combination (8 hostile cases in the test). `rules_hash` leaves the new fields out at their defaults: the hash of every committed rules file is byte-identical to the base (checked against cd27610 code: adu, fees, missing-middle, parking, transit benchmarks and livelocal.yaml all equal).
2. Resolve ops (engine/b2p/scenario.py): at_least keeps a higher current value, fills a NOT FOUND value with the bound and keeps "no limit" as no limit (the floors-as-caps fix: a 3-story floor never lowers a 6-story district); at_most the mirror. reference floors at the larger of the table's two vintages (current, 2023-07-01) and the rule value ("or three stories, whichever is higher"); scale_of_reference floors at value x reference (150 % FAR). A 2023 value missing uses the current one and flags "<code>: 2023 local maximum NOT FOUND"; a missing row flags "<code>: local maximum NOT FOUND" and leaves today, except that a rule value still applies as the floor ("whichever is higher"; checker L5) (`Resolved.reference_flags`). A reference rule whose table is not given is listed in `lookup_rules` and not applied (the old behaviour of scenario.py lookup rules). `jurisdiction_kind` limits a rule to municipal parcels or (with `unincorporated`) to unincorporated county parcels; a parcel with no point gets neither.
3. Reference tables (new engine/b2p/reftables.py): loader for rules/livelocal-max-*.yaml (refuses unverified and twice-listed rows), `references_for(rf)` loads the tables of applied reference rules. rules/livelocal-max-density.yaml 0.2.0: `field: max_density_du_per_acre` plus `value_2023_07_01: null` on all 10 rows (NOT FOUND: no code or plan in force on 2023-07-01 was opened; the current value is used and flagged, D-1.26).
4. Parking cut (D-1.27; registry fields after the plan list): `parking_reduction_share` ((7)(f)1., exactly the rule value, 0.15 in WP3, "upon request" read as always requested), `parking_cut_transit_m` with `distance_column` (walk_dist_m for the 1/4 mi stop, hub_dist_m for the 1/2 mi hub, V22 columns), `parking_reduction_available_parking_distance_ft` (reads parcel column `available_parking_dist_m`, 600 ft = 182.88 m), `parking_eliminated_tod_mixed_use` plus `tod_requires_mixed_use` (both needed; reads `in_tod_area`). Any condition gives the 15 % cut; the TOD elimination sets 0 and wins. A missing parcel column cuts nothing and lists the rule in `Resolved.missing_columns`. The fields are folded into `parking_min_per_unit` after every other rule, so the pro forma reads absolute values (D-1.26).
5. Set-aside rent cap (new engine/b2p/setaside.py, rules/livelocal-rent-cap.yaml; D-1.21 with TL8): FHFC "SHIP and HHRP - 2026 Combined Income and Rent Limits (Eff. 5-1-2026)" page 1, Alachua County (Gainesville HMFA) 120 % row, opened and read 2026-11-15 (PDF sha256 167b1615...e2dc5a): median 99,100; income 1-8 persons 83,280 / 95,160 / 107,040 / 118,920 / 128,520 / 138,000 / 147,480 / 157,080; rent 0-5 BR 2,082 / 2,230 / 2,676 / 3,093 / 3,450 / 3,807. A test re-derives all six rents as floor(0.30 x 120 % income at 1.5 persons per bedroom / 12) (PROXY label kept). Pro forma: where `affordability_share` s > 0 and the option is not the ADU, rent per unit = (1 - s) x market + s x min(market, cap - utility allowance); a NaN cap (county not listed) is not computed. The run builds the cap rents only when a bill side has a share (`pipeline.set_aside_of`), so every other run is bit for bit as before.
6. Version-date (new engine/b2p/dated_rules.py, D-1.38/D-4.11): `file_on(date)` and `files_for_year(year, sb102)` over the V15 segments of rules/livelocal-session-laws.yaml: baseline 2020-2022 to 2023-06-30, sb102 from 2023-07-01, sb328 from 2024-05-16, sb1730 from 2025-07-01, livelocal from 2026-07-01; 2023 weights SB 102 at a half year (full and none as sensitivities); other two-version years weight by days; segments must tile with no gap; a fit year never reads a later file.
7. Compiler prompt kept byte-identical: the extract-v2 system prompt lists the registry, so new fields would change its hash and break the committed NaviGator recordings (the full suite showed `no recording for clause 166.04151(7)(a)1. (prompt extract-v2)`). `FieldSpec.in_prompt` is False for the five V19 fields; the prompt and every recording are unchanged (clause ledger replay green).
8. Regenerated API types (`make types`): app/src/api/openapi.json, types.ts and docs/schemas/rules-file.schema.json gain the five Rule fields.

Files: engine/b2p/{rules,fields,scenario,proforma,pipeline,reftables,setaside,dated_rules}.py, engine/b2p/compiler/extract.py; rules/livelocal-max-density.yaml, rules/livelocal-rent-cap.yaml; engine/tests/{test_livelocal_ops,test_setaside,test_dated_rules}.py (new), test_rules.py, test_fields.py, test_compiler_extract.py (each updated for the new fields only); app/src/api/openapi.json, app/src/api/types.ts, docs/schemas/rules-file.schema.json (generated).

Bench (builder timing on the shared Mac, not judged):
- `python -m bench run --cases alachua_simulate_1024,sample_simulate`: refused by the load guard, `bench: load 4.80 above cap 4.0: not judged (exit 7)` (07:28 EST). The judged bench runs at the gate.
- Resolve A/B microbench, 109,000 synthetic parcels, two plain rules, 25 runs, load 4.9-5.1: base cd27610 min 2.05 / 1.95 / 1.94 ms, V19 min 2.01 / 1.99 / 2.03 ms (median 1.99-2.21 vs 2.06-2.17): within noise, as budgeted.
- Same parcels, the plain rules plus four V19 rules (at_least with municipality scope, reference, parking share and stop distance): 12.6 ms first, 9.2 ms after vectorizing the unlisted-place lookup (`pc.index_in`). About 1.5-2 ms per V19 rule on 109k parcels, a small part of a scenario's det wall; the judged bench decides at the gate.

WP1 notes for the lead (each with my recommendation; the lead decides):
- W1-1 TEAM NOTE (licence): D-1.21 says "FHFC terms bar derivative works -> fetch-only"; TL8 makes the FHFC 120 % row the primary value, so rules/livelocal-rent-cap.yaml ships FHFC numbers (Alachua row only). Recommend: keep per TL8 and add the FHFC terms review to the OTHER-TEAM counsel item O3; the HUD FY2026 Income Limits (public) are the fallback source TL8 already names.
- W1-2 TEAM NOTE: the HUD FY2026 Florida state median was NOT FOUND this session. The FHFC rows already apply a greater-of floor in low-median counties (page 2: median 67,100, 4-person 120 % limit 96,960, above 1.2 x 67,100 = 80,520); the Alachua 4-person limit 118,920 is exactly 1.2 x 99,100, so Alachua reads its own area median. Recommend: accept for Alachua; check the state median when statewide rows are added.
- W1-3 TEAM NOTE (utility allowance): no Alachua schedule found; the cap rent uses 0 (the gross limit, upper bound), labelled. A run setting and sweep for it are not built (CARRYOVER -> V27a, which wires today's law into runs). Recommend: V27a adds the setting once a cited schedule (a public housing authority or FHFC allowance) is opened.
- W1-4 TEAM NOTE (method): the draws' rent multiplier scales the whole rent line, capped part included; exactly, the cap does not move with market rent. Effect: in draws with higher rents the set-aside value is overstated, lower rents understated. Recommend: accept for B11a, owner V21 (run path on the evaluator) if the judged sensitivity shows it matters.
- W1-5 TEAM NOTE: the 30-year term is not discounted: the capped share is capitalized like a permanent cap (understates value, so fewer feasible lots: the conservative side). Recommend: accept, labelled.
- W1-6 TEAM NOTE: the registry has no mixed-use option, so the (7)(f)2. TOD elimination applies to every unit option, through (7)(h) ("must be mixed-use residential") as the rule that makes a TOD-area project mixed-use. The 600 ft available-parking column and the TOD-area column exist in no layer: those rules cut nothing and show in `missing_columns` (data NOT FOUND, like O6). Recommend: accept; V22/V27a or a data session adds the columns.
- W1-7 DESIGN CHOICE: the 3-story floors use `op: at_least` on height_max_stories (D-1.26 op design) instead of L0a Q8's new field height_min_stories. Same effect, no new field, the envelope reads one height. Recommend: accept; WP3 edits the rules that way.
- W1-8 TEAM NOTE: a county rule without `unincorporated` applies to municipal and county land; with it, to unincorporated land only (O7 open with counsel). WP3 sets `unincorporated: true` on every 125.01055 rule per L0a X1.
- W1-9 DECISION FOR THE LEAD: D-1.38 fixes only 2023 (SB 102 at a half year). For 2024 (sb102 to May 15, sb328 from May 16) and 2025 (sb328 to June 30, sb1730 from July 1) I weight by days (136/366 and 230/366; 181/365 and 184/365). Recommend: day weights (same rule as the 2023 half year, which is 184/365 by days).
- W1-10 DECISION FOR THE LEAD (conflict): L0a X5 says the 2024 and 2025 files use the 2026 (7)(n) text (ch. 2026-179 s. 3 retroactive to 2024-01-01); the team lead's 2026-11-09 ruling recorded in rules/livelocal-session-laws.yaml says the year table records law in force by date and does not back-date. The team lead's own ruling ranks above a lead decision, so WP2 follows it (no retroactive (n)); no engine field reads (n) either way. Recommend: keep the team lead's ruling.
- W1-11 TEAM NOTE: the compiler cannot propose the five new fields until a prompt version bump (extract-v3) and a NaviGator recompile; FieldSpec.in_prompt keeps extract-v2 and its recordings byte-identical. No provider call or recording key changed.
- W1-12 NOT IN THE FENCE: V15 NEXT carries "ACS 2018-2020, H.15, NFIP" fetches to V19; the V19 fence and the GO message do not name them. Not done. Recommend: route to V20 (fit inputs) after the V15 licence items 4, 5, 7.

## WP1 CHECKS (builder, 2026-11-15)
- `make test` (07:29-07:39 EST, load 4.8-5.6): pytest `5835 passed, 18 skipped, 2 warnings in 501.72s`; app `Test Files 57 passed (57)`, `Tests 765 passed | 20 skipped (785)`; e2e `158 passed (53.9s)`; EXIT 0.
- New tests: test_livelocal_ops.py 34, test_setaside.py 9, test_dated_rules.py 15 cases (all green); every committed rules file keeps its rules_hash (base code compare).
- `make lint` after commit fb5a891: one E501 in the new test (a long string), wrapped; then `make lint` EXIT 0 (`lint-hex: ok`), test_livelocal_ops.py 34 passed.

WP1 BUILT. Stopped for the lead's "GO WP2".

## WP1 CHECK (project lead, df91197): PASS, LOWs L1-L7; lead decisions on W1-1..W1-12 (STATUS "V19 WP1 lead decisions")

## WP1 FIX: checker LOWs (test first)

1. L2 byte identity: `test_non_live_local_outputs_equal_the_base_commit_byte_for_byte` compares 90 output groups (resolve today, bill and both not_found sides, causing and lookup rules, every pro forma array of every option on both sides) for the five benchmark files on fixed synthetic parcels with `engine/tests/fixtures/v19/base-cd27610-outputs.json`, which `engine/tests/v19_golden.py` computed on the base commit cd27610 code (git archive, run with the base package first on the path). V19 output equals it.
2. L4 second share rule: flagged in `Resolved.rule_conflicts` ("2 share rules (cut, cut2); only cut applies"), test `test_a_second_share_rule_is_flagged_never_silent`.
3. L3 crossing bounds: an at_least operand above an at_most operand on the same field and parcel is a named conflict ("at_least lo (8) above at_most hi (4) on 4 parcels; the later rule wins"), in both rule orders; bounds that do not cross raise none.
4. L1 boundaries: `test_distance_limits_are_inclusive_at_the_exact_boundary` pins 600 ft = 182.88 m and 1/4 mi = 402.336 m with `<=` (182.88 cut, 182.8801 not; 402.336 cut, 402.3361 not), so the FOOT_M 0.3 and `<` mutants now fail; `test_a_gap_or_overlap_in_the_segments_is_refused` covers the segment tiling check.
5. L6 flags in run.json: each scenario entry gets `rule_flags` (reference_not_found, missing_columns, rule_conflicts) only when one is set, so other run.json bytes are unchanged. `engine/tests/test_livelocal_run.py` runs a synthetic scenario on the sample store (bounds conflict, a reference rule with no table, the 600 ft rule without its column, a 40 % set-aside) and reads run.json; adu-benchmark has no `rule_flags` key. The run test found a real gap: `value_problems` refused an op `reference` rule with no value ("has no value"), so such a rule could never run; it is now runnable (the value comes from its table), with a test.
6. W1-1: rules/livelocal-rent-cap.yaml now cites HUD FY2026 Income Limits (opened 2026-11-15 in the browser: Gainesville, FL HUD Metro FMR Area, Median Family Income $99,100, Very Low (50%) limits 1-8 persons 34,700 / 39,650 / 44,600 / 49,550 / 53,550 / 57,500 / 61,450 / 65,450; Florida state Median Family Income $98,700, Very Low limits 34,550 / 39,500 / 44,450 / 49,350 / 53,300 / 57,250 / 61,200 / 65,150). 120 % = 2.4 x the greater of area and state 50 % limit (area wins for every family size, which also settles W1-2); rents = floor(0.30 x income at 1.5 persons per bedroom / 12). Values unchanged; b2p.setaside checks the derivation on load and refuses a tampered income, rent or 50 % limit or a higher state limit (4 cases). The FHFC chart and its sha are kept as the cross-check note.
7. L7 (a NaN distance in an existing column gets no cut and no flag) and L5 (wording) are logged; L5 wording fixed above, L7 kept LOW.

Checks (2026-11-15, 07:55-08:05 EST, load 5.0-10.4):
- `make lint` EXIT 0.
- `make test`: pytest `5850 passed, 18 skipped, 2 warnings in 495.12s`; app first run `1 failed | 764 passed` (src/workbench/pages.test.tsx "remembers the opened project ...", `expected null to be 'p1'`, at load 6.4; file not touched by V19); re-run alone `16 passed (16)`, full app re-run `Test Files 57 passed (57)`, `Tests 765 passed | 20 skipped (785)`; e2e `158 passed (51.7s)`.

## WP2 BUILT (dated rule files, D-1.38 / D-4.11)

Lead GO for WP2 with the WP1 fix (STATUS "V19 WP1 lead decisions"). Test first: `engine/tests/test_dated_rule_files.py` (16 tests) and four new resolve tests, then the files and the engine fixes they needed.

Sources (all opened 2026-11-15 unless named):
- Florida Statutes editions 2022, 2023, 2024 and 2025 of ss. 166.04151 and 125.01055, https://www.flsenate.gov/Laws/Statutes/<year>/<section> (8 pages, 47-73 KB each; read with curl, one 429 retried after a pause), parsed with the repo's own `b2p.compiler.split.fetch_statute(..., offline=True)` and kept as `engine/tests/fixtures/v19/statutes/<section>-<year>.html` and `.txt`. HTML sha256: 166.04151 2022 3c411e6a..., 2023 c2d9cc70..., 2024 c32f715d..., 2025 1811025a...; 125.01055 2022 f12367b4..., 2023 9f830e49..., 2024 f7eaf04f..., 2025 7db096e8... (full values: `shasum -a 256` of the fixtures). Each edition holds the law of its year: 2023 = ch. 2023-17, 2024 = ch. 2024-188, 2025 = ch. 2025-172; 2022 has no subsection (7).
- Session laws: every rule names its rules/livelocal-session-laws.yaml provision (V15, opened 2026-11-09: Laws of Fla. chapter, section, page, laws.flrules.org URL).

Files (all `pending`; source kind bill, authoring hand_written; city rules from s. 166.04151 with `jurisdiction_kind: municipality`, county twins from s. 125.01055 with `jurisdiction_kind: county, unincorporated: true`, per L0a X1):
- rules/livelocal-baseline-2020-2022.yaml (4 rules): subsection (6) discretionary approval and its 2022 10 percent sentence, both non-registry fields, so the engine runs today's zoning (test: every bill array is today's array). Effective date null; in force 2020-01-01 to 2023-06-30.
- rules/livelocal-sb102-2023.yaml (20 rules, effective 2023-07-01): 40 % set-aside, 30 years, density reference, 3-story floor (op at_least), height reference (table livelocal-max-height NOT FOUND: listed, not applied), administrative approval, (e) "consider reducing" parking (recorded, no cut), 20 % land rule, working waterfront, sunset 2033-10-01.
- rules/livelocal-sb328-2024.yaml (32 rules, effective 2024-05-16): the same plus FAR 150 % (non-registry field, table NOT FOUND), military buffer (no administrative approval only, not modelled), (f)2. cut of 20 % when both a. hub (804.672 m, hub_dist_m) and b. 600 ft available parking hold (`conditions: all`), (f)3. TOD elimination with (h), airport exemption.
- rules/livelocal-sb1730-2025.yaml (34 rules, effective 2025-07-01): two-vintage references, FAR, military, (f)1. exactly 15 % on request on any of a. stop 402.336 m (walk_dist_m), b. hub, c. 600 ft; (f)2. TOD with (h); airport; sunset. (7)(n) as in force by date (lead decision W1-10).
- tools/v19_dated_rules.py writes the four files; it checks every quote verbatim against the edition text and fails on any miss (a test re-runs it and requires byte-identical output).

Engine changes the dated law needed (test first):
1. `conditions` (any or all) on the share rule: 2024 (7)(f)2. needs both a. and b. (county text "; and", V15 TEAM NOTE 13); a condition whose column is missing holds nowhere.
2. `reference_vintage`: the 2023 and 2024 editions say only "highest currently allowed" (no July 1, 2023 clause, which came with ch. 2025-172). For those files the reference reads the 2023-07-01 vintage as the local maximum in force when a 2023-2024 project was built, else the current value, flagged; 2025 keeps the larger of both.
3. BUG found by the dated files (fixed): city and county twin parking rules have disjoint land, but `_parking` used only the first share rule and the first TOD rule, so county parcels got no cut. Now each share rule covers its own land (an overlap on the same parcel is a named conflict), "all" reads only the conditions on the parcel's land, and the TOD elimination needs an elimination and an (h) rule covering the parcel. Tests: `test_city_and_county_twin_parking_rules_each_cover_their_own_land`, `test_all_conditions_read_only_the_conditions_on_the_parcels_land`.
4. The new rule fields stay out of rules_hash at their defaults (hash test updated).

What the tests prove: every rule pending and the run refuses each file (`rule dNNN is pending review` for every rule); every evidence_quote is on its cited line of the cited edition; every note names the statute URL and an existing session-law provision with a laws.flrules.org URL; twins pair one to one; text_hash is the sha256 of the two edition texts; effective dates equal the dated_rules segment starts; approved copies: baseline changes nothing, each Live Local version sets 40 % aside, floors height at 3 and grants administrative approval, SB 102 cuts no parking, SB 328 cuts 20 % only with hub and available parking, SB 1730 cuts 15 % on any condition, TOD elimination needs in_tod_area.

WP2 notes for the lead:
- W2-1 TEAM NOTE: 2024 (7)(f)2. says "at least 20 percent"; modelled as exactly 20 % (the guaranteed minimum, conservative).
- W2-2 TEAM NOTE: the county (g) rule is about multicounty special districts (L0a r025), not the city 20 % land test; both are recorded, neither consumed.
- W2-3 TEAM NOTE: the 1-mile (d)1. and 3/4-mile (d)3. radius of the height references is not modelled; the height table (L0a Q3) does not exist, so the height reference rules are listed, not applied; the 3-story floor applies.
- W2-4 DECISION FOR THE LEAD: the reading of "highest currently allowed" in 2023-2024 as the 2023-07-01 vintage (reference_vintage as_of_2023_07_01). Every 2023 vintage is NOT FOUND today, so the current value is used and flagged either way. Recommend: keep.
- W2-5 TEAM LEAD (D-4.11 gate): review and approve each of the four dated files; B7b fit years 2023+ (V20) wait on these approvals.

Checks: see "WP2 CHECKS" below.

## WP2 CHECKS (builder, 2026-11-15)
- `make test` at b622277 (08:37-08:47 EST, load 3.2-4.0): pytest `5875 passed, 18 skipped, 2 warnings in 500.96s`; app `Test Files 57 passed (57)`, `Tests 765 passed | 20 skipped (785)`; e2e `158 passed (53.4s)`; EXIT 0. A first run before the commit had one failure, `test_no_production_file_loads_yaml_outside_b2p_rules` (the tool used yaml.safe_load); fixed to `b2p.rules.read_yaml`.
- `make lint`: one mypy error in the tool (`read_yaml` result typed object); annotated; then EXIT 0. The tool re-run leaves all four rules files byte-identical.
- No bench judged (no run-path change beyond the parking scoping, which only runs for parking-cut rules; non-Live-Local outputs are pinned by the base-commit byte test, green).

WP2 BUILT. Stopped for the lead's "GO WP3".

## WP2 CHECK (project lead, b622277): FAIL, real bug: the SB 102, SB 328 and SB 1730 files had no land narrowing

## WP2 BUILT (fix 1): Live Local rules scoped to commercial, industrial and mixed-use land

1. Test first: `test_live_local_land_only_other_land_is_unchanged` (each dated file: single_family, agricultural, two_family, multifamily and other parcels keep every today value; commercial, industrial and mixed parcels get the 40 % set-aside and by-right approval) and `test_every_engine_rule_names_the_live_local_land`; 6 red before the fix.
2. Fix (tools/v19_dated_rules.py): every rule of the three Live Local files except sunset_date carries `narrowing.zoning_classes: [commercial, industrial, mixed]`, and each section's (7)(a) clause is quoted once as an `allowable_uses` scope rule ("as allowable uses in any area zoned for commercial, industrial, or mixed use", s. 166.04151(7)(a) and s. 125.01055(7)(a)). Rule counts now 22, 34 and 36 (baseline 4, no narrowing: it has no Live Local rule). Flexibly zoned areas (2025) and public or religious land (2026) are not engine classes: not modelled (TEAM NOTE in the rule note).
3. LOWs: L1 county twins now cite their own section (ch. 2023-17 s. 3, pp. 6-7; ch. 2024-188 s. 1, p. 2; ch. 2025-172 s. 1, page not recorded by V15); L2 the chapter is read from each provision's laws.flrules.org URL, so the baseline cites ch. 2020-27 s. 6 / county s. 1, pp. 4-5 and ch. 2022-176 s. 2 / county s. 1, p. 1; L5: the as_of_2023_07_01 reading was meant to be labelled PROXY in its notes, but the replacement did not apply (checker recheck: no file carried the word); added in "WP2 approved" below.
4. livelocal.yaml has the same unscoped-rule problem: fixed in WP3 with the D-1.27 and L0a edits (lead item 3).

Probe (the checker's /tmp/v19wp2chk/probe.py land-use part, re-run as /tmp/v19wp2fix/probe.py; parcels S0 single_family unincorporated, S1 agricultural in Gainesville, C0 commercial and I0 industrial unincorporated):

BEFORE (b622277):
```
livelocal-sb102-2023 classes ['single_family', 'agricultural', 'commercial', 'industrial']
   affordability_share today [nan, nan, nan, nan] bill [0.4, 0.4, 0.4, 0.4]
   height_max_stories today [3.0, nan, nan, 5.0] bill [3.0, 3.0, 3.0, 5.0]
   approval_by_right today [T, T, T, F] bill [T, T, T, T]
   parking_min_per_unit today [0.0, 2.0, 1.5, nan] bill [0.0, 2.0, 1.5, nan]
   max_density_du_per_acre today [12.0, 0.2, 15.0, nan] bill [24.0, 150.0, 24.0, 24.0]
livelocal-sb328-2024 classes ['single_family', 'agricultural', 'commercial', 'industrial']
   affordability_share today [nan, nan, nan, nan] bill [0.4, 0.4, 0.4, 0.4]
   height_max_stories today [3.0, nan, nan, 5.0] bill [3.0, 3.0, 3.0, 5.0]
   approval_by_right today [T, T, T, F] bill [T, T, T, T]
   parking_min_per_unit today [0.0, 2.0, 1.5, nan] bill [0.0, 1.6, 1.2000000000000002, nan]
   max_density_du_per_acre today [12.0, 0.2, 15.0, nan] bill [24.0, 150.0, 24.0, 24.0]
livelocal-sb1730-2025 classes ['single_family', 'agricultural', 'commercial', 'industrial']
   affordability_share today [nan, nan, nan, nan] bill [0.4, 0.4, 0.4, 0.4]
   height_max_stories today [3.0, nan, nan, 5.0] bill [3.0, 3.0, 3.0, 5.0]
   approval_by_right today [T, T, T, F] bill [T, T, T, T]
   parking_min_per_unit today [0.0, 2.0, 1.5, nan] bill [0.0, 1.7, 1.275, nan]
   max_density_du_per_acre today [12.0, 0.2, 15.0, nan] bill [24.0, 150.0, 24.0, 24.0]
```

AFTER (fix 1):
```
livelocal-sb102-2023 classes ['single_family', 'agricultural', 'commercial', 'industrial']
   affordability_share today [nan, nan, nan, nan] bill [nan, nan, 0.4, 0.4]
   height_max_stories today [3.0, nan, nan, 5.0] bill [3.0, nan, 3.0, 5.0]
   approval_by_right today [T, T, T, F] bill [T, T, T, T]
   parking_min_per_unit today [0.0, 2.0, 1.5, nan] bill [0.0, 2.0, 1.5, nan]
   max_density_du_per_acre today [12.0, 0.2, 15.0, nan] bill [12.0, 0.2, 24.0, 24.0]
livelocal-sb328-2024 classes ['single_family', 'agricultural', 'commercial', 'industrial']
   affordability_share today [nan, nan, nan, nan] bill [nan, nan, 0.4, 0.4]
   height_max_stories today [3.0, nan, nan, 5.0] bill [3.0, nan, 3.0, 5.0]
   approval_by_right today [T, T, T, F] bill [T, T, T, T]
   parking_min_per_unit today [0.0, 2.0, 1.5, nan] bill [0.0, 2.0, 1.2000000000000002, nan]
   max_density_du_per_acre today [12.0, 0.2, 15.0, nan] bill [12.0, 0.2, 24.0, 24.0]
livelocal-sb1730-2025 classes ['single_family', 'agricultural', 'commercial', 'industrial']
   affordability_share today [nan, nan, nan, nan] bill [nan, nan, 0.4, 0.4]
   height_max_stories today [3.0, nan, nan, 5.0] bill [3.0, nan, 3.0, 5.0]
   approval_by_right today [T, T, T, F] bill [T, T, T, T]
   parking_min_per_unit today [0.0, 2.0, 1.5, nan] bill [0.0, 2.0, 1.275, nan]
   max_density_du_per_acre today [12.0, 0.2, 15.0, nan] bill [12.0, 0.2, 24.0, 24.0]
```

Checks (2026-11-15, 08:51-09:00 EST, load 2.6-3.5): `make test` pytest `5882 passed, 18 skipped, 2 warnings in 497.84s`; app `Test Files 57 passed (57)`, `Tests 765 passed | 20 skipped (785)`; e2e `158 passed (53.3s)`; EXIT 0. `make lint` EXIT 0 (two long lines in the tool wrapped first; the four rules files stay byte-identical). test_dated_rule_files.py 23 passed.

WP2 BUILT (fix 1). Stopped for the lead's re-check.

## WP2 CHECK (project lead, f2041ec): PASS; dated files APPROVED (D-4.11 LEAD DECISION, STATUS row "V19 dated rule files (D-4.11)", main 1922e60)

## WP2 approved: status, PROXY label, SAIL note (test first)
1. tools/v19_dated_rules.py writes every rule of the four files `approved`, reviewer "project lead (delegated by team lead 2026-11-15)", reviewed_at 2026-11-15T09:04:10-05:00 (the commit time of the STATUS row in main 1922e60), version 0.2.0 with a changelog line naming the row. Tests: every rule approved with that reviewer and time, `runnable_problems` empty and each file runnable; a pending copy is still refused.
2. PROXY: every as_of_2023_07_01 rule note (density, height, FAR of SB 102 and SB 328) now says the 2023-07-01 reading is a PROXY (lead decision W2-4); the tool carries the word too (test).
3. SAIL (checker L3): the baseline 10 % notes add that the same sentence requires the developer "agrees not to apply for or receive funding under s. 420.5087" (SAIL), not modelled (test).
4. FOLLOW-UP (recorded in STATUS by the lead): PUD/flexible zoning (2025) and public or religious land (2026) eligibility not modelled (no engine zoning class); owner V27a or a data session.
Regenerated files: 4 / 22 / 34 / 36 rules. Checks (09:07-09:17 EST, load 2.3-3.4): `make test` pytest `5885 passed, 18 skipped`; app `765 passed | 20 skipped`; e2e `158 passed`; EXIT 0. `make lint` after commit 101f5e7: two E501 lines in the new test (the commit went in before lint finished); wrapped in the next commit, then `make lint` EXIT 0.

## WP3 BUILT (livelocal.yaml D-1.27 edits, L0a TEAM NOTEs, (7)(a) scope, A2 clause ledger)

GO WP3 from the lead with the WP2 approval. Inputs: D-1.27 (06-DESIGN), panel/run-2026-10-29-v3/L0a-LEAD-REVIEW-20261115.md (LEAD DECISION; X5 back-dating dropped per lead decision W1-10), the (7)(a) land scope (lead item 3 of the WP2 check), Pilot A PA-19.

Test first: `engine/tests/test_livelocal_wp3.py` (11 tests, 9 red before the edits), new ledger tests, then the edits.

Commits: cf3577b re-dumps rules/livelocal.yaml in canonical YAML with no content change (rules_hash 5eac4d0c... before and after), so the edit commit shows a readable diff for L0b; the edit commit applies `tools/v19_livelocal_edits.py` (refuses any version but 0.3.0; re-running it on cf3577b reproduces the committed file byte for byte).

livelocal.yaml 0.4.0 (122 rules: 95 compiled + 27 added; 107 pending, 15 rejected by the reviewer, 0 approved; still unapproved until L0b):
- D-1.27: the six 3-story rules (r036, r038, r043, r069, r071, r076) are floors (`op: at_least`), never caps; r004 military buffer moved off transit_distance_m to `exempt_admin_approval_military_distance_mi` 0.25 mi (with its county twin r078; administrative approval only, not modelled); r005/r019 write `parking_cut_transit_m` 402.336 m on walk_dist_m and r006/r020 804.672 m on hub_dist_m; r008 and its county twin r095 (revived from wrong_unit) are the 600 ft rule; r093/r094 (revived) are `parking_reduction_share` exactly 0.15; r009/r023 eliminate parking in a TOD area together with (h) r011/r026; r047/r081 (parking 0 on every Live Local parcel) and r049 (duplicate of r011) rejected; no rule writes transit_distance_m any more and no note carries the not_consumed_by_engine flag.
- L0a: 51 edits and 12 rejects as tabled (field names X2/X3/X4 and Q6/Q7, r003/r018 count, r010/r025 (g) conditions, r034/r067 FAR scale_of_reference, r035/r068 height reference, r037/r070 and r042/r075 optional caps on livelocal-max-height, r041/r074 and r046/r080 no longer exemptions, r044/r077 the only approval_by_right rules, r052-r057 and r084-r088 exemption names, r073/r092 tallest adjacent building, r032/r065 and r057 date fields, Q4 source.sunset_date 2033-10-01), X1 `jurisdiction_kind` on every rule (county rules unincorporated), X5 and Q9 additions (27 rules: far_includes_lot_coverage, public and religious land eligibility, the (n) definitions, the r016 city twin, the r012 county twin, the r057 county twin), each quote checked verbatim on its line of the 2026 text.
- (7)(a) scope: every rule except dates narrowed to zoning classes commercial, industrial and mixed (the working-waterfront exemptions keep industrial); the draft's narrowing words (not engine classes or DOR codes) are kept in each note.
- PA-19: `rules.unconsumed_fields` leaves out rejected rules (the draft API's not_consumed list no longer counts r065/r066-type rejected fields).
- A2-1: `b2p.compiler.ledger` joins rules a reviewer added on logged clauses by clause (a rule on an unlogged clause still falls back, test); rules/livelocal-clause-ledger.csv/.md regenerated from an offline replay (`b2p compile --provider fake --recordings`, zero live calls): 76 of 76 clauses appear; **0 of 76 clauses modelled** (no rule approved before L0b); 62 not modelled with rules (pending or rejected), 14 with no rule proposed (human check); the clauses of r008, r009 and r011 read "pending review"; totals 122 / 107 pending / 15 rejected by the reviewer match livelocal.yaml. The summary with reasons is in rules/livelocal-review.md "V19 WP3: decisions applied and clause ledger (A2-1), for L0b".
- Tests updated to the intended new state: test_live_local_distance_guard (fields now parking_cut_transit_m with the mapped distance_column), test_rdev (livelocal.yaml hash bef4368d...), test_livelocal (reviewer rejections name their reason; principle rules on registry fields read a reference table), test_clause_ledger (new totals).

Probe (approved copies, synthetic parcels; /tmp/v19wp3/probe.py):
```
== /tmp/v19wp3/ll030.yaml
classes ['single_family', 'agricultural', 'commercial', 'industrial', 'mixed']
  affordability_share: today [nan, nan, nan, nan, nan] bill [nan, nan, nan, nan, nan]
  height_max_stories: today [3.0, nan, nan, 5.0, 6.0] bill [3.0, 3.0, 3.0, 3.0, 3.0]
  approval_by_right: today [1.0, 1.0, 1.0, 0.0, 1.0] bill [1.0, 1.0, 1.0, 1.0, 1.0]
  parking_min_per_unit: today [0.0, 2.0, 1.5, nan, 0.0] bill [0.0, 0.0, 0.0, 0.0, 0.0]
  max_density_du_per_acre: today [12.0, 0.2, 15.0, nan, 100.0] bill [12.0, 0.2, 15.0, nan, 100.0]
== rules/livelocal.yaml
classes ['single_family', 'agricultural', 'commercial', 'industrial', 'mixed']
  affordability_share: today [nan, nan, nan, nan, nan] bill [nan, nan, 0.4, 0.4, 0.4]
  height_max_stories: today [3.0, nan, nan, 5.0, 6.0] bill [3.0, nan, 3.0, 5.0, 6.0]
  approval_by_right: today [1.0, 1.0, 1.0, 0.0, 1.0] bill [1.0, 1.0, 1.0, 1.0, 1.0]
  parking_min_per_unit: today [0.0, 2.0, 1.5, nan, 0.0] bill [0.0, 2.0, 1.275, nan, 0.0]
  max_density_du_per_acre: today [12.0, 0.2, 15.0, nan, 100.0] bill [12.0, 0.2, 24.0, 24.0, 150.0]
```
Before (0.3.0 approved as drafted): every parcel capped at 3 stories (industrial 5 -> 3, mixed 6 -> 3), parking 0 on every parcel, the set-aside never applied (its narrowing words matched no class). After (0.4.0): single-family and agricultural unchanged; mixed keeps 6 stories, industrial 5; commercial parking cut exactly 15 % (1.5 -> 1.275); 40 % set-aside on Live Local land only.

WP3 notes for the lead:
- W3-1 TEAM NOTE: L0a rejects are written `rejected` (not approval; L0b may reverse any); edits stay `pending`.
- W3-2 TEAM NOTE: 48 du/ac Alachua sensitivity (Q1) is not a run setting yet: CARRYOVER V27a.
- W3-3 TEAM NOTE: public, religious and PUD land (Q9, 2025-2026) recorded, not modelled (no engine zoning class); FOLLOW-UP owner V27a or a data session (as for the dated files).
- W3-4 L0b (lead): review the WP3 edits and approve livelocal.yaml; V27a waits on it.

WP3 CHECKS (builder, 2026-11-15, 09:27-09:37 EST, load 2.7-6.5): `make lint` EXIT 0; `make test` pytest `5898 passed, 18 skipped, 2 warnings in 501.55s`, app `Test Files 57 passed (57)`, `Tests 765 passed | 20 skipped (785)`, e2e `158 passed (53.7s)`, EXIT 0. The non-Live-Local byte test against base cd27610 stays green (engine 0 change on the benchmarks). No bench judged.

WP3 BUILT. Stopped for the lead's check; livelocal.yaml stays pending (L0b is the lead's).

## WP3 CHECK (project lead, a3d3cdf): PASS. L0b: EDIT then APPROVE (LEAD DECISION, STATUS row "L0b (livelocal.yaml)", main c07c711)

## L0b edits and approval (test first)
- Edits via tools/v19_livelocal_edits.py (`apply_l0b`, run on 0.3.0 after the WP3 stage; re-run from cf3577b reproduces the file): (1) r123/r124 `historic_district_listed_before_date` 2000-01-01, (7)(d)3., quote "listed in the National Register of Historic Places before January 1, 2000"; (2) r125/r126 `height_lookup_radius_mi` 1 ("within 1 mile of the proposed development", (d)1.) and r127/r128 `historic_height_lookup_radius_mi` 0.75 ("within three-fourths of a mile of the proposed development", (d)3.), each labelled: table livelocal-max-height NOT FOUND (W2-3), recorded, not applied; (3) r098-r103 public and religious land: no zoning narrowing, the clause reads "regardless of the underlying zoning", not modelled; (4) stale draft notes on r004 and r092-r095 replaced (r093 and r095 no longer start "rejected:" while pending).
- Approval: every rule not rejected (113) `approved`, reviewer "project lead (delegated by team lead 2026-11-15)", reviewed_at 2026-11-15T09:49:08-05:00 (commit time of c07c711); version 0.5.0 with a changelog line naming the row. `runnable_problems` is empty and the file is runnable (test). rules_hash 40ae6f79...
- Clause ledger regenerated from the offline replay: 28 of 76 clauses modelled, 34 not modelled with rules, 14 with no rule proposed; 128 rules, 113 approved, 15 rejected by the reviewer; summary with reasons in rules/livelocal-review.md.
- W3-2: the 48 du/ac sensitivity CARRYOVER -> V27a (accepted by the lead).
- Tests updated to the approved state: test_livelocal (approved or rejected only; only approved rules name a reviewer), test_rdev (hash 40ae6f79...), test_clause_ledger (new totals, 28 modelled), test_livelocal_wp3 (approval, L0b edits).

## Final STEP 0 (merge main, full checks)
- `git merge --no-edit main` at 754c7d3 (main c07c711: STATUS rows V11c answers 015efc7 and L0b c07c711; no rebase, no stash).
- First full run (09:52-10:01 EST): 1 failure, `test_cli_run_deterministic_refuses_a_scenario_with_pending_rules` (`assert 0 == 1`): the test ran `--scenarios livelocal` to prove the review gate, and L0b approved livelocal.yaml, so the run now succeeds (sample store: "livelocal (under the bill): all parcels 40, in scope 40, option base 39, eligible 37, fits 37, feasible 0"). Test changed to a copy with one rule pending again (same gate); passes.

## DONE
- WP1 engine side (fb5a891, df91197, fix c3c4917): rule ops (set, at_least, at_most, reference two vintages, scale_of_reference), jurisdiction_kind and unincorporated, parking-cut fields folded into parking_min_per_unit, set-aside rent cap (HUD FY2026 derived, FHFC cross-check), version-date choice (dated_rules), resolve flags in run.json, named rule conflicts. Files: engine/b2p/{rules,fields,scenario,proforma,pipeline,reftables,setaside,dated_rules}.py, compiler/extract.py, rules/livelocal-rent-cap.yaml, rules/livelocal-max-density.yaml.
- WP2 dated rule files (b622277, 04b9824, ca17069, f2041ec, 101f5e7, 9d14e0c): rules/livelocal-baseline-2020-2022.yaml, livelocal-sb102-2023.yaml, livelocal-sb328-2024.yaml, livelocal-sb1730-2025.yaml (approved, D-4.11 lead decision), tools/v19_dated_rules.py, statute fixtures engine/tests/fixtures/v19/statutes/.
- WP3 + L0b (cf3577b, a3d3cdf, 4dfe50d): rules/livelocal.yaml 0.5.0 (D-1.27, L0a, (7)(a) scope, X5/Q9, L0b edits; 113 approved, 15 rejected), tools/v19_livelocal_edits.py, ledger join by clause (compiler/ledger.py), rules/livelocal-clause-ledger.csv/.md, rules/livelocal-review.md, PA-19 (rules.unconsumed_fields).
- Tests: test_livelocal_ops, test_livelocal_run, test_setaside, test_dated_rules, test_dated_rule_files, test_livelocal_wp3, v19_golden with fixtures/v19/base-cd27610-outputs.json; updated test_rules, test_fields, test_compiler_extract, test_clause_ledger, test_live_local_distance_guard, test_rdev, test_livelocal, test_pipeline.

## NOT DONE
- Judged bench: the load guard refused it (load 4.80 > 4.0); runs at the gate in a quiet window (lead).
- Utility allowance run setting and sweep: CARRYOVER -> V27a (W1-3). 48 du/ac Alachua sensitivity: CARRYOVER -> V27a (W3-2).
- 600 ft available-parking and TOD-area parcel columns: data NOT FOUND, owner V27a or a data session (W1-6). Height table livelocal-max-height and FAR table: NOT FOUND (W2-3).
- PUD/flexible zoning (2025) and public/religious land (2026) eligibility: FOLLOW-UP, owner V27a or a data session (no engine zoning class).
- ACS 2018-2020, H.15, NFIP fit inputs carried from V15: routed to V20 (W1-12).
- Statewide rent-cap rows: Alachua only (A3); statewide awaits approval (V24 checks the state median).

## BUGS
- Compiler prompt changed by new registry fields -> committed NaviGator recordings no longer replayed (`no recording for clause 166.04151(7)(a)1. (prompt extract-v2)`) -> FieldSpec.in_prompt False for V19 fields -> clause ledger replay tests.
- value_problems refused an op reference rule with no value (never runnable) -> by_table rule extended -> test_a_reference_rule_without_a_value_is_runnable.
- Twin city/county parking rules: only the first share/TOD rule applied, county parcels got no cut -> per-parcel scope per rule -> test_city_and_county_twin_parking_rules_each_cover_their_own_land, test_all_conditions_read_only_the_conditions_on_the_parcels_land.
- Dated files had no land narrowing (checker FAIL b622277): single-family 12 -> 24 du/ac, agricultural 0.2 -> 150 -> (7)(a) narrowing -> test_live_local_land_only_other_land_is_unchanged.
- livelocal.yaml 0.3.0 approved as drafted would cap every parcel at 3 stories and set parking to 0 everywhere; its set-aside never applied (narrowing words matched no class) -> WP3 edits -> test_an_approved_copy_leaves_every_other_class_unchanged, test_an_approved_copy_floors_height_and_cuts_parking_by_exactly_15_percent.
- PA-19: unconsumed_fields counted rejected rules -> skip rejected -> test_rejected_rules_do_not_count_as_not_consumed_fields.

## BENCH
- Judged bench not run (load guard exit 7 at 07:28 EST; shared Mac). Builder timing (not judged): resolve on 109,000 synthetic parcels, plain rules: base cd27610 min 1.94-2.05 ms, V19 1.99-2.03 ms (within noise); with four V19 rules 9.2 ms after vectorizing. Non-Live-Local outputs are byte-identical to cd27610 (90 output groups, test). Verdict: kept, judged bench at the gate.

## NUMBERS
- Rent cap (real, HUD FY2026, Gainesville HMFA): MFI 99,100 (Florida 98,700); 120 % income 1-8 persons 83,280 / 95,160 / 107,040 / 118,920 / 128,520 / 138,000 / 147,480 / 157,080; rents 0-5 BR 2,082 / 2,230 / 2,676 / 3,093 / 3,450 / 3,807 (equal to the FHFC 2026 chart).
- Dated files (real law): 4 / 22 / 34 / 36 rules; livelocal.yaml: 128 rules, 113 approved, 15 rejected; clause ledger 28 of 76 clauses modelled, 34 not modelled with rules, 14 no rule proposed.
- Year weights (real dates): 2023 SB 102 0.5 (design); 2024 136/366 SB 102, 230/366 SB 328; 2025 181/365 SB 328, 184/365 SB 1730.
- Sample run (synthetic store) of approved livelocal: 40 parcels, 39 option base, 37 eligible, 37 fit, 0 feasible.

## CHECKS
- Final (2026-11-15, 10:01-10:12 EST, after `git merge main`, scratch exports): `make test lint` pytest `5902 passed, 18 skipped, 2 warnings in 547.97s`; app `Test Files 57 passed (57)`, `Tests 765 passed | 20 skipped (785)`; e2e `158 passed (53.0s)`; ruff `All checks passed!`; `lint-hex: ok`; EXIT 0.
- Gate items: WP1 CHECK PASS df91197; WP2 CHECK FAIL b622277 then PASS f2041ec; WP3 CHECK PASS a3d3cdf (project lead, independent). Judged bench: pending (quiet window).

## FOR THE TEAM LEAD
- Lead decisions you may override: STATUS rows "V19 WP1 lead decisions", "V19 dated rule files (D-4.11)", "L0b (livelocal.yaml)".
- OTHER-TEAM (counsel): O1 Alachua 48 du/ac; O2 ten-foot story; O3 gross rent and the FHFC terms; O4 open-space districts; O7 county clauses without "unincorporated"; SB 328 (7)(f)2. conjunction (city text has no "and").
- Gold spot-check ticks (O8) stay yours.

## NEXT
- Lead: judged bench in a quiet window, then merge.
- V20 (B7f + B7b): fit years 2023+ read dated_rules.files_for_year and the approved dated files; ACS 2018-2020, H.15, NFIP inputs (W1-12).
- V27a (B11b): wire today's law (livelocal.yaml approved) into runs: available-parking and TOD-area columns, the utility allowance setting, the 48 du/ac sensitivity, the transit distance columns of V22.

## L0b CHECK (project lead, 4dfe50d): PASS, one accuracy LOW (ledger labels)

## Ledger data labels (1fb7884, test first)
- `b2p.scenario.rule_data_gaps` names the input an approved rule lacks: a reference or lookup table with no file, a reference table whose 2023-07-01 vintage is NOT FOUND on every row, an unbuilt parcel column (`UNBUILT_COLUMNS`: available_parking_dist_m, in_tod_area; a test pins them against the b2p.parcels schema and the V22 distance columns as built), the set-aside utility allowance. The clause ledger writes "modelled by r0xx, data NOT FOUND: <table/column>" for such rules and counts the clauses in the totals.
- Regenerated: 28 of 76 clauses modelled, 12 of them with data NOT FOUND for at least one rule (r035/r068 table livelocal-max-height; r033/r066 2023-07-01 density vintage; r008/r095 column available_parking_dist_m; r009/r011/r023/r026 column in_tod_area; r002/r015 utility allowance); livelocal-review.md says the same. Tests: test_a_wired_rule_whose_data_does_not_exist_says_so, test_the_unbuilt_parcel_columns_are_not_in_the_parcel_schema.
- Final STEP 0 again: `git merge main` already up to date (c07c711). `make test lint` (10:16-10:26 EST, scratch exports): pytest `5904 passed, 18 skipped, 2 warnings in 512.06s`; app `Test Files 57 passed (57)`, `Tests 765 passed | 20 skipped (785)`; e2e `158 passed (53.4s)`; ruff `All checks passed!`; `lint-hex: ok`; EXIT 0.

READY: unblocks V20, V27a (gate pending: judged bench in quiet window)
