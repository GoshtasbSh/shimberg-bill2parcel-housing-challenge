# Session 01 report: contracts

Date 2026-10-03. Lead: Claude Code session, orchestrate only. Branch `s01-contracts` (worktree `~/code/bill2parcel-s01`), commits `ccb3324..cca29b1` plus this report (WP7 follow-up 2026-10-04). Wave 1: no `app/` file touched (`git diff main..HEAD -- app/` empty).

## DONE

Built pydantic contracts, loaders, hashes, 5 benchmark rules files, default assumption set, proposed insurance layer, CLI. Each WP: fresh builder (TDD), fresh python-reviewer checker; WP2 + WP6 also security-reviewer. All 6 PASS first check round. Then session evaluator + whole-branch review -> 1 Important -> 1 fix builder -> re-eval PASS.

- WP1 `engine/b2p/fields.py`: field registry. `FieldSpec(name, value_type, unit, step, description)`, `REGISTRY`, `is_known_field`, `field_spec`, `Step` literal. 25 fields: adu_allowed_by_right, adu_min_size_sqft, adu_parking_spaces, mm_max_units, mm_max_stories, min_lot_per_unit_sqft, transit_distance_m, transit_density_du_per_acre, transit_max_units, transit_max_stories, parking_min_per_unit, fee_per_unit_usd, fee_multiplier, affordability_share, income_cap_ami_pct, affordability_term_years, max_density_du_per_acre, lot_coverage_max, height_max_stories, exempt_critical_state_concern, exempt_historic, exempt_flood_zone, approval_by_right, effective_date, sunset_date.
- WP2 `engine/b2p/rules.py`: `read_yaml` (safe loader, refuses aliases/anchors, >1 MB, empty, non-mapping), `content_hash` (SHA-256 canonical JSON), `RulesFile` + Source/Scope/Rule/Citation/Narrowing/TranslationRow models, scope check (state = ["12"], county 5-digit 12xxx, municipality 7-digit 12xxxxx), unique rule ids, evidence quote required for bill/ordinance, `load_rules`, `rules_hash`, `unconsumed_fields`, `runnable_problems`, `is_runnable`. Final fix: known field value checked vs registry value_type + unit -> runnable problem.
- WP3 `engine/b2p/assumptions.py` + `assumptions/fl-2026q3.yaml`: distributions fixed / lognormal_pct / normal_abs / uniform (bounds ordered, spreads > 0, value inside bounds), source kinds layer/citation/estimate, `CORE_KEYS` (13), `load_assumptions`, `assumptions_hash`, `stochastic_keys` (file order = sim dimension order), `missing_core_keys`.
- WP4 `engine/b2p/manifests.py` + `layers/property-insurance/manifest.yaml`: `LayerManifest` (connected needs snapshot, proposed no fetch command), `is_active`, `RunManifest`, `footer_line`, results `CountyResult`, `StateResult`, `FunnelStage`, `YearBand`, `TornadoBar`, `ParcelResult`.
- WP5 `rules/adu-benchmark.yaml`, `rules/missing-middle-benchmark.yaml`, `rules/transit-benchmark.yaml`, `rules/parking-benchmark.yaml`, `rules/fees-benchmark.yaml`: state scope, jurisdiction "12", synthetic source, approved; quotes + citations added in WP7.
- WP7 follow-up (2026-10-04): `read_yaml` refuses duplicate keys (any depth) + deep nesting (YamlError, no traceback). Five benchmarks -> 1.0.1 with verbatim handbook quotes on all 11 rules; citation "Housing Challenge handbook, Benchmark Policy Scenarios, N. <heading>"; excerpt fixture `engine/tests/fixtures/handbook-benchmarks.txt` (source https://housingchallenge.turnout.rocks/handbook.html fetched 2026-10-04, HTML sha256 74f2df4b...0f7d); test proves every quote verbatim substring.
- WP6 `engine/b2p/cli.py`: `b2p validate <file>` (auto-detect kind, OK + hash + runnable, INVALID + dotted field per error, exit 1), `b2p schemas export <dir>`. Console script in `engine/pyproject.toml`. `docs/schemas/{rules-file,assumption-set,layer-manifest,run-manifest}.schema.json`.
- Tests: `engine/tests/test_fields.py`, `test_rules.py`, `test_assumptions.py`, `test_manifests.py`, `test_benchmarks.py`, `test_cli.py`, `fixtures/minimal-rules.yaml`.
- Deps: engine `pydantic`, `pyyaml`; dev `pytest-cov`, `types-PyYAML`; `uv.lock`.
- Local only (gitignored): implementation plan `docs/plans/2026-10-03-session-01-implementation.md`, graph mirror updated in both checkouts.

## NOT DONE

- Missing-middle "setbacks and coverage non-binding" (handbook: "Teams may assume that setback and lot coverage requirements do not constrain..."): not encoded (no registry field). Session 04 envelope applies it.
- Parked minors (not blocking, rulings in ledger): hash not semantic (600 vs 600.0, naive vs aware datetime, defaults inside hash); JSON Schemas structural only (cross-field rules only in `b2p validate`); `RunManifest.rules` single InputRef vs multi-file compare; `AssumptionSource.ref` free text for layer kind.
- `/graphify --update` for docs (LLM pass) not run; code graph updated via `graphify update .`.

## BUGS

- Rule values never checked vs registry -> `"false"` string for bool field validated + `runnable: yes`, `bool("false")` True downstream -> root cause: `Rule.value` plain scalar, `runnable_problems` never read REGISTRY -> runnable problem when value not of value_type or unit != registry unit, null value on known field flagged, unquoted YAML date refused with quote hint -> 12 new tests in `engine/tests/test_rules.py` (commit 105acd5).
- Dup YAML keys last-wins -> value 600 + 6000 loaded as 6000, runnable -> PyYAML SafeLoader allows repeats -> `construct_mapping` override raises YamlError -> `test_duplicate_top_level_key_is_refused`, `test_duplicate_nested_key_is_refused`.
- Deep nesting -> RecursionError traceback from `b2p validate` -> recursive composer, no depth cap -> depth guard -> YamlError -> `test_deeply_nested_yaml_is_refused_without_traceback`, `test_validate_exits_one_on_deeply_nested_yaml`. Security checker: 30 hostile files (dup keys, merge keys, 500/5000/50000 nesting) all YamlError, exit 1.
- Env: final reviewer shell ran Node v20 -> vitest refused (`>=22.22.2`) -> not code; lead re-run on Node v22.22.3 green.

## NUMBERS

All real; no sample data. Benchmark values are handbook values or labeled assumption (not measurements).

- `make test` (lead, Node v22.22.3, HEAD cca29b1): rc 0, 11.76 s wall. pytest 103 passed 2.51 s; vitest 1 passed; Playwright 2 passed (desktop-1440x900, phone-390x844) 879 ms; guard tests ok.
- `make lint`: rc 0, 2.62 s. ruff "All checks passed!", 20 files formatted, mypy "Success: no issues found in 7 source files", tsc clean.
- Coverage `--cov=b2p`: TOTAL 558 stmts, 18 miss, 97%. (105acd5: 545/18, `__init__` 100, fields 100, assumptions 99, manifests 98, rules 97, cli 91.)
- Lines: rules.py 312, fields.py 221, manifests.py 218, assumptions.py 162, cli.py 145. Engine py files 6 (budget 6 this session; project budget < 25).
- Tests: 103 pytest (2 smoke + 101 new).
- Branch diff: 26 files, +3794 / -2. Tracked files 64.
- Hashes 1.0.1 (first 12): adu e954414a8707, fees 25565f986928, missing-middle d43f599f6887, parking f1e24408c5e9, transit 5697bd8426dc, fl-2026q3 c948687fd928, property-insurance f12cec22b5f5. Hash change on edit + identical reload verified at 1.0.0 (0619b9ba584d -> 87487f6c4a31).
- Hostile parse timing (security checker): 1 MB 200k-item flow list ~7 s, no blowup; alias bomb refused.
- Graph: 558 nodes / 944 edges -> 741 / 1379, 36 communities.
- Agents: build workflow 18 agents, 1,588 s, 809k subagent tokens, 184 tool uses. WP7 workflow 3 agents, 285 s, 123k tokens.

## CHECKS

Master plan section 5:

- [x] All tests pass: `make test` rc 0 (above).
- [x] Lint + types clean: `make lint` rc 0.
- [x] Screens touched: none (no `app/` change).
- [x] No fixture number without label: benchmark numbers = handbook; 3 TOD values `basis: assumption` + note; fl-2026q3 all `kind: estimate`, `verified: false`, note "estimate, calibrate in Session 06".
- [x] No dataset committed (guard + only YAML contracts).
- [~] CI on pushed branch commit 105acd5: ci success https://github.com/GoshtasbSh/bill2parcel/actions/runs/37166310202 . sbom + codeql workflows run on main only -> after merge. CodeQL skipped while private (same as S00). Dependabot on.
- [x] Graph updated (`graphify update .`, mirrored to `docs/graph/` in both checkouts).
- [x] Report written.

Session evaluation script (independent evaluator, re-run after fix):

1. [x] Coverage 97% >= 90%.
2. [x] Hand-broken ADU copies all exit 1 naming field: `scope.applies_to: Input should be 'state', 'county' or 'municipality'`; `scope.jurisdictions: Field required`; `rules.0.confidence: Input should be less than or equal to 1`; `rules[0].evidence_quote must quote the source text`.
3. [x] Double load same hash; one value change -> new hash.
4. [x] `uvx check-jsonschema --schemafile docs/schemas/rules-file.schema.json rules/*.yaml` -> "ok -- validation done" all 5; broken (a)(b)(c) fail exit 1. Assumption set + layer manifest validate vs own schemas. Case (d) passes JSON Schema (cross-field rule only in pydantic, parked).
5. [x] Numbers in benchmarks: 600 sqft, 0 ADU parking, 6 units, 3 stories, 0 parking min, 50000 USD/unit, 0.5 multiplier; TOD 800 m, 6, 3 labeled assumption. Nothing else.

## DECISIONS

Assumptions accepted by user ("go"):
1. TOD: within 800 m of major transit stop, any residential parcel up to 6 units / 3 stories (missing-middle limits reused), all `basis: assumption`.
2. Major transit stop = text label, defined by Session 03 transit layer.
3. Benchmarks synthetic. Superseded 2026-10-04: user said "do the best" -> lead fetched public handbook, verbatim quotes added (WP7).
4. fl-2026q3 all estimates; take-up lognormal median 0.004/yr, spread_pct 60 (log sigma 0.6) + ramp 0.2/0.5/0.8/1.0/1.0 ref research note 03 priors.
5. Versions 1.0.0.
6. Worktree + branch, no `app/`.
7. Folders `rules/`, `assumptions/`, `layers/`, `docs/schemas/`; root config budget still 12/12.
8. Narrowing labels `single_family` (MM, ADU), `residential` (TOD).

Lead rulings:
- "Coverage of schemas folder" read as coverage of `engine/b2p` (no schemas Python folder). Cost if wrong: re-measure.
- Registry adds `transit_max_units`, `transit_max_stories` beside `transit_density_du_per_acre` (du/acre would be invented number). Cost: rename later.
- Final-fix strictness: int field rejects 2.0, units exact string match. Cost: compiler (S07) must emit registry units verbatim.
- Parked minors above, each with ruling in ledger.

- User 2026-10-04: "do the best and merge" -> WP7 fixes + quotes, fast-forward main, worktree removed.
- rules.py 312 lines (target ~300): accepted; Session 04+ puts new rule logic in its own stage file.

Questions for user:
1. Open from S00 still: CI secret test, registration before 2026-10-07 09:00 ET, public flip date.

## NEXT

Session 02 (layers and parcels). Main = this branch (fast-forwarded, worktree removed). Entry: `cd ~/code/bill2parcel && git pull && make setup && make test` green (Node 22: `nvm use 22`). `uv run b2p validate rules/adu-benchmark.yaml` prints `OK rules adu-benchmark 1.0.1 hash e954414a8707` + `runnable: yes`. Session 02 uses `b2p.manifests.LayerManifest`, `load_layer`, `is_active`, `b2p.fields.REGISTRY`, `b2p.rules.read_yaml`. `rules.py` 312 lines: no new logic there. Graph start condition met (FGIO parcels + NAL nodes present in `docs/graph/graph.json`). Read `docs/plans/03-SESSION-02-layers-and-parcels.md`, master plan 1, 3, 4, this report. Root config budget 12/12: add folders, not root files.

READY FOR SESSION 02
