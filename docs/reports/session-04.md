# Session 04 report: engine, deterministic pass

Branch `s04-engine` (from main 0838d2a). Not merged; user decides.

## DONE

Deterministic engine: rules file + assumption set + baseline lookup -> per parcel, per option: allowed today / under bill, units fit, cost lines, value, residual, threshold, feasible, break-even cost and rent multipliers, flags. Funnel per scenario (today + bill, all options + per option). Pipeline command over county list.

- `engine/b2p/scenario.py`: WP1. Resolve rules file into per-parcel field arrays today and under bill; narrowing by use code and zoning class; only approved/edited rules; unknown fields and classes listed; `pro_forma_params` fails loud naming every missing key.
- `engine/b2p/eligibility.py`: WP2+3. Scope (state, county FIPS, place code; outside scope keeps baseline), statuses `no_estimate` (ACSC exemption), `excluded` (flood zones listed in rules), `not_allowed`, `missing_inputs` (column list), `eligible`; proxy flag.
- `engine/b2p/envelope.py`: WP4. Units that fit per option from lot, coverage, stories, min lot per unit, rule max; ADU footprint within coverage; transit by stop distance.
- `engine/b2p/proforma.py`: WP5. Section 4 formulas, closed-form break-even, clip + flag, insurance 0 source `none`.
- `engine/b2p/funnel.py`, `engine/b2p/pipeline.py`, `engine/b2p/cli.py` (`b2p run deterministic --counties 11`): WP6. Parcels read once, scenarios in 4 threads, Arrow-native Parquet, `run.json` with input hashes and step timings.
- `assumptions/fl-2026q3.yaml` 1.0.0 -> 1.2.0: 53 keys; 38 new provisional defaults (all engine numbers now in YAML, none in code).
- `assumptions/baseline-zoning.yaml`: baseline local zoning, one row per class, each value with district, URL, quote, read date, or NOT FOUND (18 NOT FOUND).
- `docs/method.md`: formulas, every key with value and source, provisional defaults table, deviations from master plan section 4, performance.
- Tests: `test_scenario.py`, `test_eligibility.py`, `test_envelope.py`, `test_proforma.py`, `test_breakeven_property.py` (hypothesis), `test_funnel.py`, `test_pipeline.py`; golden fixture tests `test_design_fixture_gainesville_*`.
- Deps: numpy explicit; hypothesis dev.

Commits: e6dd25d WP1, a3f3c60 WP2-3, d959417 WP4, 3f7e88c WP5, 003ac4b WP6, 3d021c6 fix.

## NOT DONE

- Statewide run: statewide deferred by user decision (data rule). Alachua sample only.
- Feasible = 0 on real Alachua in every benchmark, today and bill. Not bug: provisional defaults ($50,000 fee per unit incl. ADU, $200/sqft hard cost, 15% margin, demolition 0). Checker hand-checked arithmetic. Needs user review of defaults (DECISIONS).
- Live Local scenario not run: `rules/livelocal.yaml` still has pending rules (awaits user's 7 answers from S07).
- `exempt_historic` not applied: no historic layer. Listed in method.md limits.
- `ParcelResult.p_profit` not filled: Session 05 (simulation).
- Hardening left (minor, not bugs): lot_sqft 0 or negative stays eligible with 0 units (never feasible); total_millage 0 accepted as real value (only NULL -> missing). Candidates for S13.
- Graph: code graph updated; semantic doc extraction of `docs/method.md` not run (needs LLM `/graphify --update` doc pass).
- Perf round 1 found one gain (libyaml loader, 0.085 -> 0.016 s, ~4%) under 5% gate; reverted since it rewrites YAML security guard.

## BUGS

- `run.json` `parcels.hash` differed between identical runs -> `_table_hash` hashed Arrow IPC bytes incl. uninitialised buffer padding from DuckDB -> hash logical column values -> `test_pipeline` rerun determinism test (3d021c6). Found by perf engineer + final checker r1.
- Real-data eligibility bugs found by WP2 builder on Alachua run (3 guard tests, each failed before fix; see task-2 report in `.superpowers`, private).
- Transit benchmark narrows to class `residential`, not in class list -> matched no parcel -> mapped to single_family, two_family, multifamily, mixed; any other unknown class listed in `Resolved.unknown_classes` -> `test_scenario.py`.
- Provisional defaults were dataclass defaults in `EnvelopeSettings`/`ProFormaSettings` (WP3/WP4 checker) -> violates user rule (editable in UI) -> 38 values moved to `fl-2026q3.yaml`, settings classes have no defaults, test fails loud on missing key (WP6).

## NUMBERS

Tests (real run by lead, 2026-10-10, `make test`, Node 22):
```
pytest: 2028 passed in 241.47s (0:04:01)
vitest: Test Files 7 passed (7), Tests 128 passed (128)
playwright: 32 passed (13.4s), 22 skipped (by design)
make lint: rc 0; 208 files already formatted; mypy: Success: no issues found in 33 source files; tsc clean
```
- Coverage new engine files (final checker): 99% total, 1192 statements, 11 missed; eligibility, envelope, funnel, proforma 100%, scenario 99%, pipeline 97%.
- Tests: 1815 at main -> 2028 (+213).
- Pipeline time, real Alachua, 107,934 parcels, 5 benchmarks + today (final checker r2, 3 runs): wall 2.31 / 2.11 / 2.09 s (median 2.11 s incl. interpreter); in-process 1.81 / 1.68 / 1.64 s. Limit 60 s.
- Step times (s): load inputs 0.084; read parcels 0.265 (once); today eligibility 0.34, envelope 0.056, pro forma 0.057; per scenario eligibility 0.33-0.38, envelope 0.04, pro forma 0.06, funnel+table 0.25-0.33, write 0.25; scenario phase 4 threads 0.52 wall. Thread scaling 1/4/8 workers: 2.03 / 1.98 / 1.80 s.
- Determinism: all Parquet + funnel.json byte-identical over 3 real runs.
- Funnel, real Alachua (bill side, all options; all / in scope / option base / eligible / fits / feasible / missing inputs / no estimate):

| scenario | all | scope | base | eligible | fits | feasible | missing | no est. |
|---|---|---|---|---|---|---|---|---|
| adu-benchmark | 107,934 | 107,934 | 81,121 | 50,525 | 48,319 | 0 | 169 | 0 |
| fees-benchmark | 107,934 | 107,934 | 81,121 | 50,525 | 48,319 | 0 | 169 | 0 |
| parking-benchmark | 107,934 | 107,934 | 81,121 | 50,525 | 48,319 | 0 | 169 | 0 |
| missing-middle-benchmark | 107,934 | 107,934 | 81,121 | 55,329 | 52,081 | 0 | 194 | 0 |
| transit-benchmark | 107,934 | 107,934 | 81,121 | 55,358 | 48,807 | 0 | 194 | 0 |

- Funnel, sample county, synthetic fixture parcels (40 parcels; adu and missing-middle benchmarks, bill and today identical): all 40, in scope 40, option base 39, eligible 37, fits 37, feasible 0, missing inputs 1, no estimate 0.
- Hand checks: 3 synthetic parcels (checker WP6, e.g. ADU rent_1br 1,500, millage 20: value = 1 x 1,500 x 12 x 1.1 x 0.95 x 0.7 / 0.075 = 175,560, matched code) and 3 real Alachua parcels (final checker; e.g. ADU 06661-044-000 value 151,865.43, cost 200,000, residual -78,134.57, matched).
- ADU sensitivity (WP5 builder, real Alachua): at the design-example fee 4,120, 8,359 of 46,300 ADU candidates feasible; at 50,000 none.
- Golden fixture (design fixture, illustrative inputs): ADU feasible under bill, not today; teardowns not feasible.
- Engine .py files: 26 at main -> 32 (+6 per budget). Lines: scenario 447, eligibility 523, envelope 246, proforma 314, funnel 93, pipeline 842.
- Graph: 8,034 nodes, 19,429 edges (was 7,440 nodes); mirrored to docs/graph.
- Agents: 1 workflow, 28 agents, ~641k subagent tokens, ~90 min.

## CHECKS

- [x] make test pass (above).
- [x] make lint clean.
- [x] Screens: none touched.
- [x] No unlabeled fixture numbers: golden parcel tests named `test_design_fixture_gainesville_*`, labeled illustrative; estimates labeled in YAML and method.md.
- [x] No dataset committed (git ls-files data-extension check empty).
- [x] CI on pushed commit 3d021c6: success, run 38104596112 https://github.com/GoshtasbSh/bill2parcel/actions/runs/38104596112 (CodeQL off while private, as S00-S03).
- [x] SBOM: `make sbom` rc 0 (python and app CycloneDX valid).
- [x] Graph updated.
- [x] Report written.
- [x] Simplicity: 6 engine files + 1 lookup YAML, as budgeted. Files over 300 lines (pipeline 842, eligibility 523, scenario 447, proforma 314): accepted under user rule performance first.

Session evaluation script:
1. [x] Tests pass; coverage 99% (>= 90%).
2. [x] Three parcels hand-checked (synthetic) plus three real.
3. [x] Empty rent and empty lot -> missing inputs, never feasible/infeasible.
4. [x] ADU and parking benchmarks: parking changes only parking cost line (`test_parking_benchmark_changes_only_the_parking_cost_line`).
5. [x] proforma.py read against master plan section 4; deviations in `docs/method.md` section 10.

## DECISIONS

User 2026-10-10: "use default for now"; every default in config (YAML), never code; must be editable in UI settings; listed in every report until final. Performance first (restated).

PROVISIONAL DEFAULTS, USER TO REVIEW (keep to final session; UI settings in Sessions 10-12 must expose them; all keys in `assumptions/fl-2026q3.yaml` 1.2.0 or `assumptions/baseline-zoning.yaml`):
- `operating_expense_share` 0.30, `vacancy_rate` 0.05: estimate, Terner simulator per research notes.
- `demolition_cost_per_sqft` 0: NOT FOUND for Alachua; teardown rows flagged "demolition cost not included". Candidates in note: Davie 2022 bids 10.50 and 4.27 USD/sqft.
- `parking_cost_surface_per_space` 6,600 (ADU, duplex, triplex/fourplex), `parking_cost_structured_per_space` 35,500 (apartments, transit): estimate, Terner.
- `review_cost_discretionary_usd` 6,942: estimate = Gainesville zoning map change fee 4,514.50 + rapid plan review 2,427.50 (cited fees, sum is ours); County alternative 5,900 in note.
- `unit_sqft_adu` 600 (handbook), `unit_sqft_multi` 1,000 (estimate, MBTA convention); `bedrooms_adu` 1, `bedrooms_multi` 2.
- `fee_per_unit_default_usd` 50,000 and `adu_fee_per_unit_usd` 50,000 (handbook: "Teams should assume development fees total $50,000 per unit across all major fee categories."). Biggest driver: 0 feasible ADUs. Question for user: apply $50k to ADUs or use a local ADU fee?
- `breakeven_multiplier_min` 0.1, `max` 10.
- Option bases by DOR use code: ADU [001]; duplex, triplex/fourplex [000, 001, 002]; apartments, transit [000, 001, 002, 008]; vacant [000].
- Units per option: duplex 2-2, triplex/fourplex 3-4, small apartments 5-9, transit 5-no max (0 = no max). Note: handbook missing middle is 2-6; apartments 5-9 is ours.
- Fallbacks when baseline value NOT FOUND: coverage 1.0, stories 1, parking 0 (permissive; review). Existing house 1 story; 1 ADU per lot.
- Structured parking switch: apartments and transit yes, others no.
- Baseline zoning: residential lot coverage NOT FOUND for SF, RC, RMF-8 -> 0.5 estimate (code's nonresidential figure); U9 coverage, CI and A stories, most PD values NOT FOUND (18 total).
- Transit benchmark class `residential` -> single_family, two_family, multifamily, mixed.

Lead rulings (ledger): rules field `fee_per_unit_usd` overrides assumption default; S04 writes own `run.json`, S05 writes RunManifest (no fake draws); today columns once in `today.parquet` (deviation, method.md 10); `interest_rate` not consumed (section 4 has no financing term); taxes as effective cap rate cap + millage/1000; cost multiplier scales hard+soft only; ADU threshold 0, teardown threshold just value + demolition, vacant just value.

Questions for user:
1. ADU fee: $50,000 handbook per unit for ADUs too (now), or a local ADU fee?
2. Hard cost $200/sqft and margin 15% (Session 01 estimates) + fee -> nothing feasible in Alachua. Keep until Session 06 calibration?
3. Fallbacks for NOT FOUND baseline values are permissive (coverage 1.0, parking 0). Prefer "not allowed today" instead?
4. Merge `s04-engine` to main after CI green?

## NEXT

Session 05 (engine stochastic). Entry point: `B2P_DATA_DIR=~/code/b2p-data uv run b2p run deterministic --counties 11` -> `workspace/runs/<run_id>/` with `today.parquet`, `<scenario>/options.parquet` (columns `breakeven_cost_multiplier`, `breakeven_rent_multiplier`, `clip_flag_*`, status, units), `<scenario>/funnel.json`, `run.json`. Read `docs/method.md` sections 5, 7, 10. Provisional defaults above stay open.

READY FOR SESSION 05
