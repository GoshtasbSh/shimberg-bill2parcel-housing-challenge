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
- Graph: code and docs updated after the follow-up (`graphify update .`, 2026-10-11): 8,216 nodes, 19,758 edges; `docs/method.md`, `docs/defaults-review.md` and this report are in the graph section by section (structural); no LLM semantic edges added for them.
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
- Graph: 8,034 nodes, 19,429 edges after WP6 (was 7,440); 8,216 nodes, 19,758 edges after the follow-up; mirrored to docs/graph; query "adu fee per unit default" returns `docs/defaults-review.md` 5.2.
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

## FOLLOW-UP (2026-10-10)

User approved the lead recommendations for the four questions (DECISIONS): Q1 ADU fee stays 50,000 per unit (handbook, for comparability), question kept for experts; Q2 hard cost 200 per sqft and margin 0.15 stay until Session 06 calibration; Q3 NOT FOUND baseline values become missing inputs behind a switch; Q4 merge to main.

What changed:
- `assumptions/fl-2026q3.yaml` 1.2.0 -> 1.3.0: new key `not_found_as_missing_input` true (switch, eligibility, estimate, "lead recommendation approved by user 2026-10-10; set false to use the *_not_found fallbacks; provisional default, user to review (S04)"). 54 keys.
- `engine/b2p/eligibility.py`: with the switch true, a baseline value an option needs that is NOT FOUND, with no rule value on it or on a field read beside it, makes the option `missing_inputs` with entry `baseline <key> NOT FOUND (<class>)`; zoning's own NOT FOUND (ADU allowed, unit cap) is a missing input before `not_allowed`. Vectorized (uint32 bit masks: input columns bits 0-14, baseline keys 16-23, class 24-27; shared per side). Switch false: output byte-identical to d8c6f32. Missing switch key: `ValueError` naming it. `STORY_FIELDS` moved here from envelope (envelope imports it).
- `engine/b2p/pipeline.py`: `missing` column decoded by `eligibility.missing_names`.
- Perf: empty object text arrays built with `np.empty` + `fill` instead of `np.full` (about 5x faster per array), which pays for the new check.
- Tests: `engine/tests/test_not_found_missing.py` (10, each failed first), fixture `engine/tests/fixtures/eligibility-not-found-fallbacks.json` written by d8c6f32 (201 synthetic parcels x 6 options x today, missing middle, transit). Old test renamed `test_with_the_switch_off_a_not_found_allowance_is_not_allowed_with_its_reason`.
- Docs: new `docs/defaults-review.md` (every provisional default, estimate and NOT FOUND value for the housing-policy group: meaning, engine use, source, effect, question, where to change; decisions; answer sheet); `docs/method.md` sections 1, 3, 4, 5, 8, 9, 11.

Funnel, real Alachua, all options (all / in scope / option base / eligible / fits / feasible / missing inputs / no estimate), before (d8c6f32) -> after (switch true):

| scenario, side | before | after |
|---|---|---|
| today (every scenario) | 107,934 / 107,934 / 81,121 / 50,525 / 48,319 / 0 / 169 / 0 | 107,934 / 107,934 / 81,121 / 47,902 / 45,870 / 0 / 21,704 / 0 |
| adu-benchmark bill | 107,934 / 107,934 / 81,121 / 50,525 / 48,319 / 0 / 169 / 0 | 107,934 / 107,934 / 81,121 / 47,902 / 45,870 / 0 / 21,704 / 0 |
| fees-benchmark bill | same as adu-benchmark | same as adu-benchmark |
| parking-benchmark bill | same as adu-benchmark | same as adu-benchmark |
| missing-middle-benchmark bill | 107,934 / 107,934 / 81,121 / 55,329 / 52,081 / 0 / 194 / 0 | 107,934 / 107,934 / 81,121 / 52,706 / 49,632 / 0 / 21,729 / 0 |
| transit-benchmark bill | 107,934 / 107,934 / 81,121 / 55,358 / 48,807 / 0 / 194 / 0 | 107,934 / 107,934 / 81,121 / 52,735 / 46,358 / 0 / 21,729 / 0 |

Parcels moved to missing inputs today, by NOT FOUND value: class other (PD) 18,937 (unit cap, density, coverage, stories, approval; ADU allowed and ADU by right 17,122); mixed (U9) lot coverage 2,081; commercial (CI) stories 550; agricultural (A) stories 67; industrial none (cap 0 refuses first). Option rows that changed today: adu 17,097 not_allowed and 1,445 eligible -> missing_inputs; duplex and triplex_fourplex 18,522 and 2,277 each; small_apartments and transit_multifamily 18,913 and 2,623 each. No other status changed.

Switch false on real Alachua: SHA-256 of today.parquet and every options.parquet and funnel.json equal to d8c6f32 (3 of 3 runs).

Timing, real Alachua, 107,934 parcels, 5 benchmarks + today, in-process `run_deterministic`, 3 interleaved rounds of 5 runs each (15 per variant; machine under external load, load average 4 to 15, so pooled medians):
- pipeline total: before (d8c6f32 worktree) median 2.728 s, min 2.483; after, switch true, median 2.798 s, min 2.408; after, switch false, median 2.809 s, min 2.289. Within noise.
- eligibility alone (today + 5 bill sides, median of 15 per process, 3 processes each): single thread before 0.709 / 0.775 / 0.712 s (min 0.667 to 0.677), after 0.732 / 0.703 / 0.762 s (min 0.649 to 0.650); 5 threads before 0.520 / 0.666 / 0.648 s (min 0.468 to 0.495), after 0.610 / 0.556 / 0.625 s (min 0.437 to 0.459). Before the `np.empty` change the switch cost about 45 ms per 6 sides (min 0.75 s), so that change was kept.

Tests (2026-10-11): `uv run pytest -q` 2039 passed in 259.90s (2028 in the Session 04 report; 10 new tests here); `ruff check .` All checks passed; `ruff format --check .` 211 files already formatted; `mypy engine api` Success: no issues found in 33 source files. One flaky run of `test_console_script_b2p_validate_runs` (subprocess `uv run b2p` exit -11 while another `uv run` was running) passed 3 of 3 on rerun and in the full suite.

Lead verification after follow-up (2026-10-11): `make test`: pytest 2039 passed in 253.39s, vitest 7 files / 128 tests passed, playwright 32 passed (22 skipped by design); `make lint` rc 0. Merged to main by fast-forward (user approved 2026-10-10: "merge to the main"), main = fb33eda, CI success https://github.com/GoshtasbSh/bill2parcel/actions/runs/38112857960 (sbom success, codeql skipped while private). Known flake: one subprocess CLI test exited -11 once while another `uv run` ran in parallel; passed 3 of 3 reruns and in every full suite.
Expert questions for the housing-policy group: `docs/defaults-review.md` (answer sheet at the end). UI: Session 12 Run screen assumption editor must expose every provisional key and baseline-zoning row (note added to the private Session 12 and 14 plans).

READY FOR SESSION 05
