# Session V14a report: developer parking per class (B4c) and for-sale values (B4d)

Session V14a wrote this report. It covers D-1.43 (r_dev per class) and D-1.44 (for-sale value of 1-unit and townhouse options, unit_sqft_sf), plus the V13 carryovers D-1.16 sale/just ratio and the A1-5a row 5 ETR just/market factor.

## BENCH BUDGET (declared before any change, 2026-11-09)
Baseline: bench/baseline.json session V22, main b6987c4, Apple M2. Paired A/B vs main.
- WP1 B4c (r_dev per class): det wall +5% max; hist wall +5% max; atoms per county unchanged (no new atom axis); peak RSS +5% max.
- WP2 B4d (for-sale path, SDF ratio, ETR, unit_sqft_sf): model addition. det + hist wall +30% max; atoms per county at most 2x (new valuation-path key axis, ARCH-10); peak RSS +20% max. Store/build stage for the new SDF layer: one-off, not in the det path.
- Every stage not touched: per-stage gate unchanged (TL2).

## HISTORY
- STEP 0 green 2026-11-09: V13 MERGED (e4e5876), no TEAM LEAD items, main b6987c4 merged.
- Paused by project lead (machine load) after builder run 1 read code (no edits). Rulings "V14a r_dev draws" and "V14a r_dev scope" came in while paused (STATUS Decisions 2026-11-08).
- Resumed on "RESUME V14a": local main df80502 merged (4551680).
- Project lead order: V14a data work only in scratch clone "<ROOT>/worktrees/V14a-scratch" (APFS clone of main data + data.lock). Main data/current was pointed back to main's generation by the lead after the WP2 builder's fetch had moved it.

## DONE
Commits on v3/V14a (local, not pushed): 4ea2f2a (WP1), 74a509e (WP2), 7d98d03 (WP2 review round 1), 05486d8 (layer pins, docs, golden hashes).

WP1 B4c, D-1.43 r_dev per class (4ea2f2a):
- Optional `RulesFile.assumptions.developer_parking` block, only in rules/parking-benchmark.yaml (1.0.1 -> 1.1.0): 5 classes from options.R_DEV_CLASSES, 0.5-1.0 spaces per unit, ADU 0-1.0, label `estimate`, source NOT FOUND, cites D-1.43/G254, handbook.txt:116-118, D-1.22 range; both Figure lines in `figure_text`. Unset block popped from rules_hash, so other rules files keep their hashes.
- Parking per unit = max(local minimum, r_dev[class]); order: local minimum, ADU cap fmin(adu_parking_spaces), NaN -> parking_not_found, then the floor. `r_dev=None` is bit-identical to before.
- Scope (ruling 2): benchmark 4 only, both sides. Benchmark 4 gets its own today.parquet (benchmark-5 own-today path) so r_dev also applies today. An all-zero block counts as absent.
- Draws (ruling 1): one comonotone u, r = low + u(high - low) for every class; deterministic u = 0.5 (0.75, ADU 0.5). `draw_frame(..., r_dev=True)` adds `r_dev_u` as the last column of a (keys+1)-dim Sobol stream; every other key keeps its draws byte-identical. Set only when the histograms carry an r_dev path.
- Box corner check (ruling 1, D-1.2): parcels where some option's local minimum is below its class high leave the atoms into `Histograms.rdev`; bins still hold them at deterministic r (no new atom axis). Per draw, `rdev.box_status` sorts each such parcel: settled (always feasible, one option), dropped (never feasible) or evaluated (re-priced per draw with the same float operations as proforma, option re-chosen). Option check at the two u corners plus each option's kink; feasibility at the 8 corners of (cost, rent, r_dev) with an exact |g| scaling bound; clipped multipliers, tiny |R0| or a sign flip force evaluation.
- Outputs: `<scenario>/rdev.parquet`, `rdev.json` (hashed, ARCH-5 fingerprints), run.json scenario `developer_parking` entry.
- Files: engine/b2p/rdev.py (new), rules.py, proforma.py, pipeline.py, histograms.py, simulate.py, draws.py, runs.py; rules/parking-benchmark.yaml; docs/schemas/rules-file.schema.json, app/src/api/types.ts (make types); tests engine/tests/test_rdev.py (new, 23+ tests), test_benchmarks.py, test_rules.py, legacy_cost.py.

WP2 B4d, D-1.44 for-sale value (74a509e, 7d98d03):
- New layer layers/sdf-dor (manifest + fetch through transport.open_url + Guard via registry.fetch_layer), data.lock row (sha256 0d6a4721..., public-record, same reviewed text as NAL), NOTICE regenerated, store view `sales`.
- engine/b2p/sales.py (new): qualified codes 01 and 02 only (DOR 2026 NAL/SDF/NAP Users Guide, field 55 code table, printed pp.17-18, accessed 2026-11-09), multi-parcel sales excluded. Sale/just ratio per county x DOR use, with the A1-5a row 12a empirical-Bayes weight on the prior v/(v+tau^2), v = (pi/2) s^2 / n of the log median (`estimate`), tau^2 by moments, county -> RPC -> state. Both ratio tables keep only sales before the roll's assessment date (sale_yr < ASMNT_YR, read per row from the NAL roll; `estimate` reading of the users guide notes: NAL field 4 p.3, SDF section 2 note p.32, codes 03/04 printed pp.17-18). `ratio_window` counts recorded in run.json.
- ETR (A1-5a row 5): rent value denominator = cap + millage/1000 x just/market (county all-use). Missing -> factor 1 = old.
- For-sale value = units x unit_sqft_sf x price per sq ft of recent 1-unit builds (DOR use 001, 0 <= sale_yr - ACT_YR_BLT <= 2, D-1.44). Never reads cap, millage or rent premium (D-1.44). Price has no draw (labelled; uncertainty from cost only).
- unit_sqft_sf replaces unit_sqft_multi for townhouse (envelope, fees). FI-15 hard cost per sq ft = 1-unit BPS value per unit / unit_sqft_sf.
- options.py: townhouse valuation `for_sale`; reads the 1-unit cell (townhouse use-code mapping NOT VERIFIED, `estimate`). Where the SDF cell is NOT FOUND the parcel keeps rent cap, labelled.
- ARCH-10: `atom_valuation` in the atom key; for-sale atoms take millage 0 and value multiplier 1 at every draw (simulate rent groups, rdev path, api p_profit).
- FI-31: run.json `option_switch` (scenario -> side -> county, valuation path, parcels with a choice, switched, share); "before" = same run with for-sale options valued by rent cap.
- New output columns: valuation / valuation_today, effective_millage. run.json `sales` block (cells with n, weight, level, data_level; ratio_window; recent_build_window; for_sale_price_draw).
- Files: layers/sdf-dor/{manifest.yaml,fetch.py}, layers/index.yaml, data.lock, NOTICE, engine/b2p/sales.py (new), proforma.py, options.py, envelope.py, pipeline.py, histograms.py, simulate.py, rdev.py, store.py, api/b2p_api/parcels.py; tests test_sales.py, test_for_sale.py, test_valuation_path.py, test_layer_sdf.py (new), test_options.py, test_licence_classes.py, test_rdev.py.

Pins (05486d8): engine/tests/test_manifests.py (21 layers), test_status_s03.py (sdf-dor in index order), docs/data.md (21 layers, sdf-dor section), golden-sample-2fd9ce8/parquet-sha256.json + README (new columns only; see CHECKS).

## NOT DONE
- Figure text for r_dev: lines are in the rules block, rdev.json and run.json, but the Figure builds only from RunManifest; wiring needs a manifest field. CARRYOVER -> V17.
- Tornado bar for r_dev and the "r_dev = 0 upper bound" sensitivity (D-1.43): frame_at reads r_dev at u = 0.5. CARRYOVER -> V17.
- Parcel page (api parcels.py:562 draw_frame without r_dev) and inspector p_profit read r_dev at u = 0.5 on benchmark 4. CARRYOVER -> V17 (inspector).
- ARCH-5 near ties for r_dev path parcels: not collected (counts do not depend on them). CARRYOVER -> V17.
- D-1.16 LOA +/-10% flag: `sales.loa_flag` written and tested, DOR 2026 LOA file not fetched, so no flag on real data. CARRYOVER -> V14b (needs the LOA fetch; TEAM LEAD may reassign).
- Cost of sale (D-1.44): NOT FOUND, 0 deducted, for-sale value overstated, flagged in run.json. CARRYOVER -> V14b (pro forma finish; TEAM LEAD may reassign).
- citations.yaml does not exist yet: equations for V34 to cite are EB weight (A1-5a row 12a, SAIPE), log-median variance (`estimate`), ETR (A1-5a row 5), for-sale value and FI-15 (D-1.44), r_dev floor (D-1.43), ratio window (`estimate`). Sources sit in code constants and the run.json `sales` / `developer_parking` blocks. CARRYOVER -> V34.
- FI-31 switch rows for benchmark-own today sides (benchmarks 4 and 5): only the shared today and every bill side get rows. CARRYOVER -> V17.
- Real Alachua option values: max_units_by_right etc. NOT FOUND until V11c, so townhouse values on real parcels are "pending V11c".
- SDF for other counties: statewide awaits approval (Phase S).

## BUGS
- Vacant-residential sale/just ratio 4.18 (n 816) -> sales_stats paired post-assessment-date 2026 sales (lots built on or split after Jan 1) with the Jan 1 2026 just value -> both ratio tables keep only sale_yr < ASMNT_YR, window recorded in run.json -> test_post_assessment_date_sale_does_not_move_the_ratio, test_pre_assessment_date_sale_does_move_the_ratio, test_ratio_window_report_and_no_draw_note (found by WP2 checker, fixed in review round 1, 7d98d03; re-check PASS).
- `level` said "county" when the prior carried the weight -> level now names the level that carries the weight; data_level keeps the old meaning -> test_level_reports_where_the_weight_sits.
- Full-suite pins broken by the new layer and columns (layer count 20, docs/data.md, status list, golden parquet hashes) -> updated after an A/B check (CHECKS) -> test_manifests, test_sample_and_docs, test_status_s03, test_states.

## BENCH
- make bench: not judged (lead runs at gate). Budget above stands; judge det + hist wall, atoms per county, RSS against it with B2P data on the store that holds the `sales` view (else the for-sale path is not exercised).
- Expected (not measured): without a `sales` view the only added work is one view-list query; with SDF about 0.1 s for stats and lookup plus one extra townhouse pro forma per side for FI-31. Benchmark 4 bill side sends most parcels with units to the r_dev path; real speed depends on how many settle or drop per draw (draw tiling as in `_feasible_sums` is the fix if slow).
- BUG (process, mine): I took worktrees/.bench.lock by hand before bench-when-quiet, and `bench run` then waited on that same lock (deadlock, 56 min, 0% CPU, held up the F5 gate). Killed bench run 97094/97095; the chain exited 143, abm310 resumed, lock released 02:08:27. Rule now: never take the bench lock by hand; `bench run` takes it.

## NUMBERS
Real Alachua (SDF 2026F Alachua 11 Final SDF 2026.zip, 407,513 bytes, portal date 2026-10-16, joined to NAL 2026P; qualified codes 01/02, single-parcel; scratch store):
- SDF: 20,987 sales, 16,747 distinct parcels, sale years 2025 and 2026.
- Ratio window: joined 7,610, kept 4,254 (sale_yr 2025 < ASMNT_YR 2026), dropped after the date 3,356, missing year 0.
- Sale/just ratio, all uses: 1.1795 (n 4,254); just/market for ETR 0.8478. Before the fix: 1.1914 (n 7,610).
- By use: 000 vacant residential 1.190 (n 234; was 4.18, n 816); 001 single family 1.180 (n 3,153); 002 mobile home 1.273 (n 177); 004 condominium 1.174 (n 466); 008 multifamily < 10 units 1.168 (n 44). All Alachua cells: prior weight 0 (one county, one RPC: tau^2 not estimable), level county.
- 9,321 Alachua vacant parcels now take ratio 1.19 (was 4.18).
- Recent 1-unit builds (use 001, 0 <= sale_yr - ACT_YR_BLT <= 2): median $182.10 per sq ft, unit_sqft_sf 1,969 sq ft, n 856 (includes 2026 sales after the roll date; design question below).
- read_sales_stats wall on Alachua: about 0.1 s.
Synthetic:
- WP1 worst case (100k parcels, 1,000 draws, all near the line): box check 0.4 s, sums 9.8 s (builder, not judged).
- WP1 checker fuzz: 288 hostile cases + 160 cases x 1,500 draws x 400 parcels (9,667 settled, 7,689 dropped, 46,644 evaluated): 0 mismatches vs brute.
- Golden sample A/B (main df80502 vs V14a, 240 rows per file): every old column equal; only new columns differ.

## CHECKS
- WP1 gate, checker judge-land-use-planner: PASS (4ea2f2a). r_dev = 0 byte-identical to the parent commit on the synthetic fixture (today.parquet, options.parquet, funnel.json, cmp); other rules hashes recomputed with parent code identical; draw streams identical with r_dev=False; max(min, r_dev) order incl. ADU and NaN; comonotone u; citation handbook.txt:116-118 verified; both sides of benchmark 4; corner check brute vs path exact (array_equal) under hostile fuzz; 189 targeted tests pass.
- WP2 gate, checker judge-housing-economist: FAIL (74a509e, vacant ratio bug), then review round 1 re-check PASS (7d98d03): independent DuckDB repro equals engine to the last digit; hostile inputs (post-date sale at 100x, missing ASMNT_YR, mixed years, all sales post-date) give no crash and the documented fallback; brute vs atom <= 1e-12 on the for-sale path (exact); valuation column consumed (flip changes atoms); rent-cap options bit-identical; ETR with just/market 1 exact old; 167 engine + 36 API targeted tests pass.
- Golden sample: re-made parquet hashes only after running main df80502 and V14a on the same sample: all old columns equal, funnel.json, scenario funnels, state.json, counties.json byte equal.
- `make test` (05486d8, B2P data env on the scratch clone): engine 4588 passed, 2 skipped; app vitest 560 passed, 12 skipped; e2e 47 passed.
- `make lint` (05486d8): exit 0 (ruff, format, mypy 100 files, import/call lint, uv-lock digest, NOTICE ok against repo data.lock, types, lint-hex). With B2P_DATA_LOCK on the scratch clone the NOTICE check first read the clone's stale NOTICE; regenerated there, now equal to the repo NOTICE.
- `make bench`: not judged (lead runs at gate).
- Re-gate after merging local main 1143f19 (V11b) at 0c130b8: conflicts in data.lock (main's 100 entries unchanged and in order, sdf-dor row appended), docs/data.md and two layer-pin tests (both sides kept, 24 layers). Scratch clone re-made from main data + merged data.lock, `b2p data fetch sdf-dor --counties 11`, `b2p data verify` (101 rows ok), `b2p data build-store` (`sales` view). `make test lint` on the clone: engine 4665 passed, 2 skipped; vitest 560 passed, 12 skipped; e2e 47 passed; lint exit 0 (mypy 105 files, NOTICE ok).
- graphify update . run (no topology change reported after the last commit).
- Agent runs used: 7 of 8 (WP1 builder x2 incl. paused run 1, WP1 checker, WP2 builder, WP2 checker, WP2 r1 builder, WP2 r1 checker). Review rounds: 1.

## FOR THE TEAM LEAD
1. Merge gate data steps (project lead, on main), exact commands:
   - `b2p data fetch sdf-dor --counties 11`
   - `b2p data verify`
   - `b2p data build-store`
   - `b2p data notice --check`
2. Scratch clone "<ROOT>/worktrees/V14a-scratch" (APFS clone of main data + data.lock, sdf-dor fetched, store built, test and bench logs): delete after the merge step. V14a's earlier generation gen/2a646a88... and its SDF object remain in the main data dir (lead kept them).
3. Licence: sdf-dor uses the reviewed NAL licence text, class public-record. Decide whether to add "sdf-dor" to the nal-dor REVIEWED_LICENCES layers tuple (not changed here).
4. Decision needed: recent-build $/sqft set keeps 2026 sales after the roll date (disclosed in run.json RECENT_WINDOW_NOTE). Keep, or restrict to pre-date sales?
5. LOW (economist): ratio window has no lower bound; with a multi-year SDF old sales would pair with the current roll. DOR convention is the prior year (sale_yr == ASMNT_YR - 1) or time-adjusted. Real Alachua unaffected (years 2025 and 2026 only). Kept 2025 sales are not time-adjusted to Jan 1 2026.
6. LOW: r_dev Sobol column is a separate (d+1)-dim stream, not jointly low-discrepancy with the other keys (chosen so other runs keep byte-identical draws). Say if you want it joint.
7. LOW: rdev.py `_RATIO_SLACK` and `_R0_FLOOR` are guards without a written proof (fuzz found no failure). `feasible_units(h, one, one)` at defaults reads path parcels by the raw rule without the 1e-9 nudge (exact ties only).
8. LOW: FI-15 ratio is 1 by construction for the detached case (ref_sqft = unit_sqft_sf). FI-31 "before" reuses envelope units fitted at unit_sqft_sf, so the switch share isolates the valuation change only. Manifest snapshot sha (folder hash) differs from the data.lock sha (content hash), as other layers.
9. Pre-existing, not V14a: tests/test_cli_imports.py and tests/test_public.py segfault in a subprocess when run after test_pipeline in one session (main 16fab0d same; they pass alone and in `make test`). rules/livelocal-max-density.yaml fails validation at HEAD (builder note).
10. Ask: cost of sale source (D-1.44); townhouse DOR use-code mapping (NOT VERIFIED); DOR LOA file fetch for D-1.16.

## NEXT
- V14b (B5 + B6): carry, loan cap, insurance; also takes cost of sale and the LOA flag unless reassigned.
- V17: r_dev Figure text, tornado r_dev bar and r_dev = 0 upper bound, parcel page/inspector r_dev, near ties, FI-31 own-today sides.
- V34: citations rows for the V14a equations.

SKILLS USED: caveman, find-skills, python-testing-patterns, citation-management, statsmodels, python-patterns, superpowers:test-driven-development, superpowers:systematic-debugging, superpowers:verification-before-completion, graphify (CLI)
READY: unblocks V14b
