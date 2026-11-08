Session V09 report: one Figure schema for engine, API and app (ARCH-17), a runtime validator and refusal page, the free path for hand-written rules, a no-LLM CI job and recording key v2 (ARCH-23).
Session V09 wrote it on 2026-11-07 in Claude Code cloud (environment bill2parcel), branch claude/V09-figure-schema from main 21aff2b, private-docs 3938da4.

## DONE
Commits (author GoshtasbSh, pushed to origin/claude/V09-figure-schema only): ee52c87 WP1, 7574891 WP2, d8e1c2a WP3, 75898e4 report, 15877f8 em dash fix, 28c75d0 resume (team-lead decisions 2026-11-07), 1603fab, 2a563b7, db40f86 project-lead gate fix (2026-11-08), plus this report update. 210 files, +12344 / -547 (104 of them are rekeyed recordings).

WP1 schema + vocab + gate fields (ARCH-17; D-3.5, D-3.12, D-3.13, D-3.14; A1-1; A2-2, A2-4 vocab, A2-M2, A2-M12; V04 L1-L3).
- engine/b2p/figure.py (new): pydantic Figure = RootModel discriminated on `level` (state | county). schema_version "1.0.0", pattern `^1\.\d+\.\d+$`. Required on both: schema_version, level, scenario, stamp_scope, side, median/p10/p90 (null only with no_value_reason), n_draws, units_basis, band_basis, stamp, source_status, coverage_tier, cannot_say, run_hash, methods_ref. State: pooled_gate_passed (bool, required), estimated/excluded counties, excluded_parcel_share, tier_counts. County: county_fips, backtest_pass (key required, bool|null), coverage_tier, residential_parcels, proxy_zoning. AnswersFile = {schema_version, run_hash, methods (once), methods_ref, figures}; checks methods_ref = sha of the map and the same ref and run_hash on every Figure. answers_from_run builds difference Figures (V28 writes answers.json).
- engine/b2p/vocab.yaml (package data) + vocab.py; generated app/src/api/vocab.ts and docs/glossary.md (tools/vocab_gen.py). Every D-3.12 string with gloss, tiers, "change in homes", "simulated futures", A2-4 confidence gloss, the 4 A2-M12 strings (each contrasted with "data sensitivity"). Figma wording for statuses a frame names (DC-19). Figure Literals tested equal to vocab.yaml.
- Result rows: CountyResult backtest_pass, coverage_tier, residential_parcels; StateResult pooled_gate_passed. RunManifest methods_ref (validated against the map) and rules_simulated. run_hash inputs unchanged.
- A2-2 cannot_say: "k of n approved rules change the simulation; m is/are recorded but not simulated: id, field, clause", from unknown_fields and lookup_rules.
- `b2p schemas export` writes docs/schemas/figure.v1.json (8 schemas, byte gate). `make types`: openapi -> types.ts (API routes), figure.v1.json -> json-schema-to-typescript 16.0.0 (exact pin) -> app/src/api/figure.ts, vocab_gen. `make lint` staleness check covers figure.v1.json, figure.ts, vocab.ts, glossary.md, validateFigure.gen.*. API openapi carries the Figure $defs with an equality test (api/tests/test_openapi.py).
- Literal gate app/src/api/vocab-literals.test.ts: 0 hits; ChartFrame.tsx and Funnel.tsx read "simulated futures" from vocab.
- numprint.py: L1 a `today` block diff in a tied scenario fails; L2 scenario, county_fips, proxy_zoning compared exactly; L3 coverage rule documented and pinned.

WP2 runtime validator + refusal page (ARCH-17).
- app/scripts/figure-validator.mjs: ajv 8.20.0 (exact pin) Ajv2020 strict, discriminator, standalone ESM -> app/src/api/validateFigure.gen.js (+ .d.ts). `pnpm -C app build` regenerates it. Mapping dropped in memory only (ajv does not support it); a test asserts mapping == oneOf refs.
- app/src/api/validate.ts: {ok, figure|answers} | {refused, schema_version, run_hash, reason}; ARCH-17 minimum checks by hand, then ajv, then run_hash/methods_ref per Figure. Echoes run_hash/schema_version only when well formed.
- app/src/gate/RefusalPage.tsx ("This run's data does not match this app version" + run_hash), FigureGate.tsx (AnswersGate, FigureGate, hooks; children never called on refusal). F1 tokens and kit only.
- app/scripts/ajv-bundle-gate.mjs: no unresolved ajv import in dist. Synthetic fixtures app/src/gate/fixtures/.

WP3 FP + no-LLM CI + key v2 + A2-4 (ARCH-23; D-4.3, D-4.11, A1-2, A2-4).
- Key v2 (engine/b2p/compiler/provider.py): sha256 of compact JSON ["2", host, model, canonical_json(sampling), prompt_version, clause_id, clause_text, sha(system), sha(user), sha(response_format)]. Navigator sends exactly the keyed sampling and refuses a request keyed for another host or model. Replay miss or a v1 recording raises before any open_url; replay also checks the body's host, model, sampling and key_version.
- Provenance: CompileLog host/model_id, Source provider_host/provider_model, run.json scenarios[].provider {authoring, host, model}. Never a key.
- tools/rekey_recordings_v2.py (one-off, D-4.3 rekey path, list in the PR): 104 migrated (produced_by "UF NaviGator gemma-4-31b-it (api.ai.it.ufl.edu)"), 4 refused (hand-planted synthetic-hallucination, no host/model). Sampling proof: all 12 provider.py versions 362e1e4..cf33d09 send only temperature 0; recordings from b9e19b8 (2026-10-13). Answers byte-identical (104/104).
- Free path (D-4.11): source.authoring compiled | hand_written (kind unchanged, G257); runnable_problems flags approved/edited rules without reviewer or reviewed_at (G252); empty-quote refusal; docs/hand-written-rules.md; app/src/kit/NoUfAccountCard.tsx.
- CI job `no-llm` (.github/workflows/ci.yml:52-81): no env, no secrets, fails if any B2P_LLM_ variable is set; replay, free-path and zero-call tests.
- A2-4: approve-high-confidence route, BULK_MIN_CONFIDENCE, BulkApprove, BulkApproveResult removed; seed approves listed SEED_APPROVE by PATCH (approved r002 r003 r004 r005, rejected r001 r006, reviewer seed-sample, same set as before); 2 bulk tests and the openapi row deleted; walkthrough.sh step 4 approves r001 by PATCH, 5 left; types.ts regenerated; api/tests/test_no_bulk_approval.py.

Resume (team-lead decisions 2026-11-07, relayed by the project lead; Decisions rows to be written by the project lead).
- app/src/fixtures/later-owners.json: run_id, fips, number, range -> F2 (F2 and F5 alias them to run_hash, county_fips, median, p10/p90); clause_text -> V30 (with V28 WP3); county, date -> V28. app/scripts/fixtures-design.mjs owner set gains F2 and F5.
- Tagging: a design text exactly equal to a vocab.ts label is copy (DC-19; stamp and badge components render it from vocab.ts), so the F1 dist fixture-grep stays clean (39 nodes moved data -> copy). A text that only contains a label stays data (checker plants).
- Later-field entries keep their node (data-figma-key); laterField.ts gains laterNodes(frame) (still the only reader); app/src/figma/SpecFocusStates.tsx falls back to it for its heading, which the split had moved out of the fixture data (spec-focus-states went red 4.53% light, 6.35% dark, coverage 16/17; green after the fix).
- tools/rekey_recordings_v2.py `--replant-hand-planted` (synthetic-hallucination folder only, hand-planted recordings only): 4 re-planted under key v2, produced_by and answers unchanged, host/model/sampling = RECORDED_TARGET. AWAITS_RERECORD skip machinery removed. evidence/compiler-accuracy.json refreshed: only hashes.recordings changed (ab44d402 -> 787474a3); scores unchanged (gold 132, proposed 109, matched 29, precision 0.2661, recall 0.2197, citation_accuracy 1.0, synthetic gold set). /api/evidence/compiler-accuracy answers 200 with the file body.

Project-lead gate fix (2026-11-08, checker NEEDS WORK on e4e988c; done by the session lead inline, all 8 agent runs used; the gate's independent checker re-checks it).
- engine/tests/fixtures/figure-invalid-cases.json (new): 25 invalid Figures (base county or state + set/unset): difference stamped backtest_passed / backtest_not_passed, difference with side or new_plat, p10 > median, median > p90, numbers missing without reason, numbers with no_value_reason, level with no side, level with p_gt0 or p_meaningful, passed on a parameter_uncertainty_only band, baseline_status not a backtest stamp, p_meaningful without threshold, excluded county without reason, backtest_pass true / false / key missing, unregistered state FIPS (county and estimated_counties), n_draws "512" and true, pooled_gate_passed true, "false", 0. engine/tests/test_figure_cases.py (pydantic, python and json) and app/src/api/figure-cases.test.ts (parseFigure and parseAnswers) run the same table; both bases pass, every case is refused on both sides. Tests written first: 7 engine and 20 app cases failed before the fix.
- app/src/api/validate.ts: crossFieldProblem mirrors _Figure._consistent in the same order, plus the excluded-county rule; backtest_pass must be null and pooled_gate_passed false.
- engine/b2p/figure.py: pooled_gate_passed Literal[False] with a before-validator (JSON boolean only; schema const false), backtest_pass None (required key, schema type null) until V26 defines the rules; n_draws and residential_parcels StrictInt; county_figure / state_figure refuse a result row that claims a pass (test_a_result_row_claiming_a_pass_never_becomes_a_figure).
- engine/b2p/manifests.py: CountyFips pattern names the registered state prefixes (^(09|12|49)[0-9]{3}$, from STATE_FIPS), so figure.v1.json and ajv refuse what _registered_state refuses. docs/schemas county-result, state-result, figure.v1.json re-exported; figure.ts, types.ts, validateFigure.gen.js regenerated.
- app/src/gate/fixtures/answers.*.synthetic.json: backtest_pass true -> null (valid file and the 3 plants derived from it).
- Validator re-measured: 90714 B raw, 13239 B gz (+497 B gz), app/perf-budget.json updated.

## NOT DONE
- Level (today/bill) Figures not built (difference only); bill_direction None until V13; clause_ids empty. Owners: V28 (answers.json), V13.
- Validator not wired to a route (no consumer yet): F2 DataSource mounts AnswersGate. "No UF account?" card not mounted (no landing route): F2 or V28.
- No committed Playwright spec for the refusal page (gallery is pixel-baselined); ad-hoc run done (CHECKS).

## BUGS
- None confirmed by the three checkers. Found during build: test_runs no_estimate helper had to set coverage_tier "excluded" -> fixed in WP1 test; ajv emits require() in ESM -> generator rewrites to import and throws on any require left (validate.test.ts).

## BENCH
- None in the cloud (CLOUD.md). Run path adds pipeline._residential (one bincount, 4.05 ms per 1M synthetic parcels, cloud machine, not the bench machine; about 0.4 ms at Alachua scale) and _rules_simulated (O(rules)), run.json provider block O(1) per scenario. Judged `make bench` at the merge gate (project lead).

## NUMBERS
- Validator alone 90714 B raw, 13239 B gz after the gate fix (was 89435 / 12742; bytes machine-independent). First route 81203 B gz; first route + validator = 94442 B > 92160 B cap (ARCH-18 90 KB).
- pytest full: 4235 passed, 23 skipped, 6 failed (cloud). vitest 405 passed, 2 skipped. e2e 22 passed, 34 skipped. no-llm job command 86 passed, 6 skipped, 3 s (cloud).
- Rekey 104 migrated, 4 refused. Seed 6 rules: 4 approved, 2 rejected.
- All numbers in fixtures are synthetic.

## CHECKS
- STEP 0: V01, F1 (bc2b9ed), V04 (c03b0ce) MERGED; Decisions rows "V09 types target", "V09 recording key (D-4.3)", TL3, "V04 comparator scope" present.
- Setup script ran; MAIN_SHA 21aff2b == origin/main; private-docs 3938da4.
- Agents (8 of 8 runs; resume: builder Workflow Architect re-plant, checker Reality Checker): WP1 builder Software Architect (general-purpose + restored definition read as first step; named agents not loaded at that time), checker Codebase Onboarding Engineer PASS; WP2 builder Frontend Developer, checker Reality Checker PASS; WP3 builder Workflow Architect, checker AI-Generated Code Security Auditor PASS. No review round.
- ARCH-17 gate: byte gate PASS; figure.ts imported and stale-checked PASS; openapi Figure == figure.v1.json PASS; literal grep 0 incl. bare "draws" PASS (plants went red); refusal gate (2.0.0, no coverage_tier, no pooled_gate_passed, county no backtest_pass) refusal page and no number PASS (41 checker plants); no unresolved ajv import in dist PASS (trivial until a route imports it); validator bytes counted (over cap with first route, TEAM NOTE).
- ARCH-23 gate: replay miss fails PASS; zero provider calls PASS.
- A2 gate: cannot_say names an out-of-registry rule PASS; methods_ref == sha of run.json map PASS; confidence never shown beside the compiler score PASS; no-bulk test PASS; seed set unchanged PASS; walkthrough.sh passed (offline, `make api`); types.ts staleness PASS.
- `make lint`: exit 0 (tail "lint-hex: ok").
- Gate fix (db40f86): `make lint` exit 0 ("lint-hex: ok", after `pnpm -C app install --frozen-lockfile`); pytest "6 failed, 4291 passed, 9 skipped, 4 warnings in 607.62s" (same 6 cloud-only failures); `pnpm -C app test` "436 passed (436)"; e2e "22 passed", 34 skipped; shared table: engine 27 passed, app 28 passed. figma-diff not re-run (no frame or component code changed).
- `make test` (resume, 28c75d0): pytest "6 failed, 4263 passed, 9 skipped, 4 warnings in 557.25s" (14 re-record skips cleared); `pnpm -C app test` "408 passed (408)"; `pnpm -C app e2e -- --trace off` "22 passed", 34 skipped. Before the resume: pytest "6 failed, 4235 passed, 23 skipped, 4 warnings in 554.38s"; the 6 are cloud-only and also fail on base 21aff2b: 4 child-env tests see an extra LC_CTYPE (still with LANG=C.UTF-8 LC_ALL=C.UTF-8), test_broken_refs_fail_gc_closed[chmod] (root), test_a_run_child_ignoring_sigterm_is_sigkilled_and_its_scratch_removed. `pnpm -C app test` "405 passed | 2 skipped"; `pnpm -C app e2e -- --trace off` exit 0, "22 passed, 34 skipped".
- `FIGMA_REQUIRED=1 make figma-diff` (resume, Linux cloud; the macOS merge check decides): B2P_SESSION=V09 exit 0, 170 passed, empty table (V09 owns no frame). B2P_SESSION=F1 exit 0, 178 passed:
  frame              theme  diff %   worst region %            geometry misses  coverage  result
  spec-focus-states  dark     0.01%  0.06% Frame[74:8259]                    0     17/17  green
  spec-focus-states  light    0.01%  0.05% Frame[62:2878]                    0     17/17  green
  Same table on main 21aff2b (temp worktree). Before the SpecFocusStates fix: dark 6.35% / light 4.53%, 20 geometry misses, 16/17, RED.
- Resume checker Reality Checker (agent run 8 of 8): PASS (owners, vocab-copy plants, sole later-fields reader, dist grep plant red, re-plant bytes, 0 re-record skips, 200 route, make lint rc 0).
- Refusal page ad-hoc Playwright (builder, temp page deleted): 1280 and 390 px, light and dark, console clean, no horizontal scroll at 390, h1 focused.
- graphify update . run (graphify-out). find-skills: not run, restored skills only.

## FOR THE TEAM LEAD
1. DONE (decision 1): owners written as decided; F2 stored as the one owner of run_id, fips, number, range (one owner per key in the file format; F5 named in _about). Confirm F2 alone is fine, else F5 adds its own row.
2. DONE (decision 2): 4 recordings re-planted, compiler-accuracy refreshed, 14 skips cleared, no 409.
2b. TEAM NOTE: vocab labels from Figma frames are now tagged copy by fixtures:design (exact match only); the F1 B6 exemption rule itself is unchanged.
3. S08 lead message before merge (Decisions D-4.3 row): provider change = key v2, target check (host and model), sampling read from the request, 104 recordings rekeyed by tools/rekey_recordings_v2.py.
4. TEAM NOTE (budget, stays for F2): first route 81203 + validator 13239 = 94442 B gz > 92160 B. F2 must lazy-load the validator or trim.
4b. TEAM NOTE (V26): pooled_gate_passed is const false and backtest_pass const null in pydantic and figure.v1.json; V26 widens both (strict bool, bool|null) when it defines the rules, and bumps the schema minor.
5. TEAM NOTE (wording to check): "Proxy zoning" badge, "out-of-sample", "ADU response estimate", cannot_say lines BAND_LINE, NOT_BACKTESTED_LINE, NO_POOLED_GATE_LINE (engine/b2p/figure.py, vocab.yaml).
6. TEAM NOTE (honest gate values): backtest_pass is null everywhere (no pass rule until V26); pooled_gate_passed false (no pooled gate yet); coverage_tier "excluded" or "not_computed" (D-3.18 shares not computed). Pages must show these, never a pass.
7. TEAM NOTE: the openapi Figure is an inline copy of the figure.v1.json $defs with refs rewritten, kept equal by a test, not a literal external $ref.
8. LOW: gate fields not in numprint IDENTITY_KEYS (flips in a bill-tied row accepted as tie diffs); pydantic bool lax in engine (StrictBool would close; ajv strict); app does not recheck methods_ref == sha(methods); figures [] accepted; schema lacks the FIPS state-prefix rule; hand_written evidence quote never checked against source text (CWE-345) and a U+200B-only quote passes (CWE-20); navigator lets host=None model=None through (parcel summaries); temperature 0 vs 0.0 give different keys (loud miss); provider_model unredacted in draft YAML on the API path; rekey script uses Path.unlink; HAND_WRITTEN_DOCS points at the private repo blob URL; types.ts Source.authoring now required; WP3 commit message says 16 skips, real 14.
9. TEAM NOTE: push showed 39 Dependabot alerts on main (1 critical, 16 high); pre-existing, not V09.
10. Merge gate: local `make test lint`, `FIGMA_REQUIRED=1 make figma-diff` (macOS), judged bench, S08 lead note (project lead gates it).
11. LOW (gate fix, not done, not cheap): replay of the 4 hand-planted recordings still stamps provider_host/provider_model (gemma) on the draft source, because the provider returns answers only; marking such drafts hand_written needs the recording label carried from fake_provider through compile into assemble. Owner: V05c or the next compiler session. The shared table covers Figure rules only (answers-file rules stay in their own tests).
12. LOW (resume): no unit test for laterNodes() outside Vite mode figma; importing scripts/fixtures-design.mjs runs main() (older code); replant() exits 0 on a refusal, like the normal path.

## NEXT
F2 and F5 (re-run `pnpm fixtures:design`; F2 lazy-loads the validator, budget item 4; F2/F5 alias run_id, fips, number, range to Figure keys), V10, V28, V29, V05c, V27, PA.

SKILLS USED: caveman, graphify (CLI query and update), superpowers:test-driven-development (builders, tests first), superpowers:verification-before-completion (lead re-ran make lint, make test, vitest, e2e, figma-diff); pydantic-models-py, typescript-advanced-types, frontend-data-contracts, vitest-skill not loaded (builders worked from the code); find-skills not run
READY: unblocks V10, V28, V29, V05c, V27, F2, F5, PA
