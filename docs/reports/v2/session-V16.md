# Session V16 — WP1 tolerance preregistration

## DONE

- Worktree: `worktrees/V16-oracle`; branch: `v3/V16`; date: 2026-11-02, America/New_York. Initial git status clean.
- Read requested Fable5, Python testing, SymPy skills; Caveman active. Fable5 Step 4 skipped. No plugin install, graphify, SymPy import, external source fetch, or subagent.
- V01 gate passed: STATUS latest V01 row MERGED, `10c8806` (report `95b3a41`). No V16 before-start decision required. Appended only V16 IN-PROGRESS row, merged pending.
- Added `oracle/tolerances.yaml` before any oracle implementation, fixture result, or oracle output. One independent entry per declared compared output; both atol and rtol, basis, permitted design references, reason. Comparison: `abs(a - b) <= atol + rtol * abs(b)`; b always independent oracle. Apply componentwise before aggregation.
- Coverage: margin; annual hazard; max-g index/class/units/component probabilities; five-year redevelopment and competing ADU units; bill minus today; vacancy and demand ceiling stages; settle corner bounds, threshold, option invariance, mask, total; six MNL outputs including outside option and ADU competition.
- Added `oracle/test_tolerances.py`: YAML loading/schema, exact coverage, valid finite nonnegative numbers, nonempty reasons/source allowlist, estimate labels, frozen budgets, missing/unknown entries, malformed policies, duplicate keys, Python tag rejection, inclusive boundary/reference convention, conservative settle-budget implication.
- No actual model evaluations performed. Synthetic comparison-boundary values only.

## NOT DONE

- Oracle calculations, hand-computed fixtures, MNL utility/refit implementation, integration with engine, conformance against engine, monotonicity, parameter recovery, statistical validation, and model benchmarks remain outside this WP1 task.
- Independent checker review remains pending. Builder's test results are execution evidence, not checker sign-off. No final readiness line or READY/CARRYOVER status row.
- No commit, staging, push, merge, or oracle output. Review diff requested before any commit. Original wording calls WP1 “commit 1”; explicit stop/no-commit instruction controls.

## BUGS

- Resolved setup mistake: first skills-read command used default ROOT cwd and appended four skill paths to ROOT/docs/reports/v2/V16-files-opened.log. Removed exactly that suffix; removed file if empty, otherwise preserved preceding contents. Copied skill paths into this worktree's log. No task implementation written outside worktree. Corrected log's path also recorded. Empty parent directories may remain from mkdir; no directory deletion attempted.
- Read-scope deviations disclosed: initial matching-line search printed cross-references outside requested paragraphs/rows. Five-step extraction continued through DESIGN lines 30–42 after requested steps 23–28 because next heading detection was too broad. Those extra contextual lines were not used to add model requirements. No restricted directory contents opened, searched, listed, or used.
- Initial `uv run --no-sync` created .venv but lacked pytest. Subsequent normal `uv run` installed 47 locked packages and built local editable b2p and b2p-api packages. No engine implementation file manually read/imported; tests disable conftest discovery. Automatic tool/config/package reads are not a system-call audit; log records explicit content access plus known project dependency/config inputs.
- Initial Ruff check: 30 S101/S506 findings. Resolved: documented file-level S101 exemption for pytest assertions; duplicate-key loader instantiated directly from SafeLoader, disposed in finally. Python object tags rejection explicitly tested. No global lint configuration changed.

## BENCH

- No engine change or simulation run; before/after engine benchmark not applicable. No performance claim.
- Final pytest: 30 passed in 0.58 seconds; execution timing only, not preregistered performance budget. Earlier green run: 29 passed in 0.31 seconds before unsafe-tag test added.

## NUMBERS

- 28 output entries: 5 exact discrete outputs; 23 numeric estimate budgets, including 6 MNL outputs.
- Ordinary numeric outputs: atol = 1e-12, rtol = 1e-12, explicitly `estimate`. Relative/absolute choices are preregistered judgments, not sourced or measured machine-error guarantees. Absolute allowance protects near-zero results/cancellation; relative allowance scales with result magnitude.
- Discrete outputs: atol = rtol = 0; exact selection, class, integer units, corner-invariance flag, settle mask.
- Settled total: atol = rtol = 5e-13, `estimate`. For x = abs(b), `(1+x)/2 <= max(1,x)`, so hybrid allowance cannot exceed D-1.2's `1e-12 * max(1, abs(b))` bound. Underlying model constants 37, 5, and 1e-13 attributed to D-1.2.
- D-1.1's five-year horizon and D-1.41's ADU rule are design assumptions. This file does not turn either into empirical validation. A2-M7/M10 gating remains pending until actual oracle/engine comparisons exist.

## CHECKS

- Tests written first, YAML absent: `uv run pytest --noconftest -o addopts='' oracle/test_tolerances.py -q` -> 2 passed, 55 setup errors, all missing tolerances.yaml. Red phase observed before file creation. Redundant per-output whole-contract checks subsequently removed; coverage remains exact set equality.
- YAML added; first green suite -> 29 passed. Formatting applied to test file. Lint failures fixed as above; unsafe-tag test added.
- `uv run pytest --noconftest -o addopts='' oracle/test_tolerances.py -q --tb=short` -> 30 passed, exit 0. `--noconftest` avoids unrelated project hooks/imports; addopts cleared to keep scope local. This is intentionally not whole-repository validation.
- `uv run ruff check oracle/` -> All checks passed, exit 0.
- `uv run ruff format --check oracle/` -> 1 file already formatted, exit 0.
- `git diff --check` -> clean before and after report creation. New files separately checked with `git diff --no-index --check`. Final review patch: `.venv/V16-WP1.diff` (ignored, reproducible review artifact; not a deliverable to commit). Git status: STATUS modified; four new source/report/log files; nothing staged.
- Independence: no reads/searches/listings under engine/b2p/ or docs/graph/, either checkout. No graphify. No empirical oracle output exists from this work. Explicit content-access paths recorded in `docs/reports/v2/V16-files-opened.log`; repeats retained.

## FOR THE TEAM LEAD

- Review proposed comparison names/budgets before accepting WP1. They describe preregistered output contract, not discovered engine interface. No engine interface inspected.
- MNL utility normalization, conditional option-weighted five-year expectation, and alpha refit must be specified/checked during later implementation using authorized sources. A1-5a row 3 and A2-M10 establish alternatives plus no-development and ADU restatement; they do not supply full implementation here. No model parameters guessed.
- Exact branching outputs deliberately allow no tolerance: equal-g fixed order, BPS class mapping, strict settle threshold, mixed-sign boxes, option switching need dedicated later fixtures.
- Literal per-system-call “every file opened” tracking would include installed tools/libraries; current log is explicit task-file access plus known project tool inputs. No full tracing undertaken.

## NEXT

- Resume by reading this report and access log, with each read logged. Keep original independence and permitted-source rules. Recheck branch/status without exploring forbidden directories.
- Current requested scope complete at WP1 review gate. Preserve uncommitted changes; show diff to user, stop. Do not start oracle outputs, WP2, commit, or readiness transition without new instruction.
- Checker should independently validate contract coverage, comparison policy, source scope deviations, MNL assumptions, and gate commands before any sign-off. Preserve builder report without terminal readiness line.

## CHECKS (WP1)

Review date: 2026-11-02. Role: Model QA Specialist. Verdict: FAIL — coverage criterion (1). No implementation changes, staging, commit, final-session readiness line, or status transition made.

Review provenance: this chat's same agent authored WP1 earlier. This is a fresh technical review pass, not an independent author/checker identity. The instruction “You did not write this” conflicts with recorded history; independent checker sign-off remains outstanding under AGENTS.md:8. Findings below are reproducible from permitted sources, current files, and rerun commands.

1. **FAIL — missing preregistered aggregate comparison outputs (P2).** `oracle/tolerances.yaml:15` defines annual_hazard as a probability, not fitted county×class units. `ROOT/panel/run-2026-10-16/06-DESIGN.md:52` (D-1.1) explicitly compares unshrunk fit-year BPS units per county×class and parameter draw, with 1e-9 relative tolerance. No fit-unit aggregate entry exists. `oracle/tolerances.yaml:87` defines demand_capped_units per county/draw *before* state aggregation; it does not declare the exact state = sum(counties) comparison required by `ROOT/panel/run-2026-10-16/15-amendment-A2/AMENDMENT-A2.md:185` (A2-M7). None of the five zero-tolerance entries represents that aggregate equality. `oracle/test_tolerances.py:13` and `:85` pin only the builder's 28-name list, so tests stay green despite these omissions. Add explicit comparison entries (atol, rtol, reason, basis/source) and corresponding coverage checks before any oracle output. Respect D-1.1's 1e-9 relative fit criterion and A2-M7's exact aggregate identity; do not treat either as ordinary 1e-12 closed-form comparison. This is preregistration coverage only; implementing the later V18/V20 suites is not requested here.
   Existing coverage otherwise present: margin/max-g/annual hazard/five-year redevelopment/ADU/bill delta at `oracle/tolerances.yaml:9`; demand identity/variants/floor at `:63`; settle bounds/strict decisions/total budget at `:93`; six MNL comparisons, including no-development and retained-house ADUs, at `:141`. Every existing entry has atol, rtol, reason. Closed-form numeric budgets labelled estimate. D-1.13 option units/class covered at `:27` and `:33`.
2. **PASS — no output-tuning evidence.** `oracle/tolerances.yaml:1` explicitly preregisters budgets; `:135` derives settle budget from D-1.2, not observed errors. `oracle/test_tolerances.py:1`, `:191`, `:203` contain contract/synthetic arithmetic checks only. Current oracle/ inventory contains only tolerances.yaml and test_tolerances.py, excluding Python cache. No oracle implementation, fixtures, or model-output files found there. Builder report `session-V16.md:11` records no model evaluation; chat's observed red-before-YAML sequence supports ordering. Present files/log cannot prove historical nonexistence across every checkout; no broader forbidden-tree inspection performed.
3. **PASS — required gates rerun on branch v3/V16.** Exact command tails, exit codes:

   ```text
   $ uv run ruff check oracle/
   All checks passed!
   exit 0

   $ uv run ruff format --check oracle/
   1 file already formatted
   exit 0
   ```

   Additional scoped pytest rerun: `uv run pytest --noconftest -o addopts='' oracle/test_tolerances.py -q --tb=short` -> `30 passed in 0.91s`, exit 0. Green contract tests do not override missing source-derived coverage in (1).
4. **PASS — access log has no forbidden path.** `docs/reports/v2/V16-files-opened.log:1`: all 40 current entries checked as path components for engine/b2p and docs/graph, including descendants; zero matches. Log does contain engine/pyproject.toml at `:17`, which is outside forbidden subtree. Read only permitted source excerpts this pass: DESIGN lines 23–28 and exact five rows; A2-M7/A2-M10 paragraphs; A1-5a row 3. No graphify or restricted-tree access. This verifies log contents, not completeness of an operating-system read audit. Logging continues after this count as review report/diff is written.

LOW: No additional blocking findings. Synthetic boundary test at `oracle/test_tolerances.py:191` documents comparison arithmetic, not an actual future comparator implementation. Test that future comparator when it exists. Builder's documented broader read-scope deviations remain historical audit notes (`session-V16.md:22`), not evidence of forbidden-directory access.

Handoff: return to builder for the two aggregate policies and tests; rerun WP1 checker afterward. User retains commit decision and execution. Do not commit “V16 WP1: oracle tolerances (before any output)” on this FAIL.

## WP2 builder — prerequisite recovery

### DONE

- Applied requested Fable5/Python testing skills; SymPy guidance only, no import. No STEP 0 or STATUS change. Re-read AGENTS and the two exact permitted rows needed to repair WP1 coverage. File reads appended to V16-files-opened.log.
- Confirmed branch v3/V16. `git log -5 --oneline` starts at 843c807; `git log --oneline -- oracle/tolerances.yaml` returns no entries. Tolerance file still untracked. Therefore the requested tolerance-commit-before-oracle-work gate is not satisfied.
- Repaired earlier WP1 coverage findings before any oracle code/output: added fit_county_class_units (D-1.1's design criterion: atol 0, rtol 1e-9) and state_county_sum_units (A2-M7 exact identity: both zero). Fit comparison excludes ADUs/new plats; exact state identity applies per draw/measure/method, including MNL.
- Updated test whitelist/policy validation and added omission/relaxed-absolute-budget rejection tests for both aggregate entries. Existing 28 budgets unchanged. Current total: 30 entries; 6 exact, 1 sourced design criterion, 23 estimate budgets. Previous report counts describe earlier revision; this section supersedes those counts.

### CHECKS

- Tests changed before adding YAML entries: 5 failed, 29 passed in 1.91s. Missing names reproduced; no model values produced.
- Final scoped contract run: `uv run pytest --noconftest -o addopts='' oracle/test_tolerances.py -q --tb=short` -> 34 passed in 0.96s, exit 0.
- `uv run ruff check oracle/` -> `All checks passed!`, exit 0.
- `uv run ruff format --check oracle/` -> `1 file already formatted`, exit 0.
- `git diff --check` clean. Log audit: 53 entries at audit time, zero forbidden paths; report-read logging continues afterward.
- These are builder execution checks, not independent checker PASS. Earlier CHECKS (WP1) FAIL preserved; checker should rerun against repaired policies.

### NOT DONE / NEXT

- WP2 oracle package, model equations, MNL code, synthetic goldens, oracle/tests, pytest-config edits, Alachua local run, and WP2 gates intentionally not started: they would precede the required tolerance commit. No oracle output exists from this recovery.
- No pyproject edit, workspace change, mypy edit, staging, commit, graphify, forbidden-directory read, or additional checkout inspection. No final readiness line or STATUS transition.
- Next: independent WP1 checker rerun; team lead commits accepted tolerance preregistration as commit 1. Then resume WP2 and verify that commit in git history before writing oracle implementation/output. Do not infer commit permission from the WP2 request: AGENTS.md GIT rule requires team lead OK; user previously reserved WP1 commit for themselves following PASS and requires an approval stop before commit 2.

## CHECKS (WP1 recheck, independent)

Review date: 2026-11-02. Checker: the team lead's Claude Code lead session (did not write WP1). Verdict: PASS.

1. PASS: fit_county_class_units (atol 0, rtol 1e-9, basis design, D-1.1 and D-1.41) matches the D-1.1 test text "unshrunk today hazard reproduces fit-year BPS per county×class (tolerance 1e-9 relative), per parameter draw". Excluding ADUs follows D-1.41 (ADU is its own class, not in BPS).
2. PASS: state_county_sum_units (atol 0, rtol 0, basis exact, A2-M7) matches A2-M7 check (4) "state = Σ counties per draw, exactly", applied to every method including MNL.
3. PASS: the 28 earlier entries are unchanged; tests pin both new names and reject omission or a relaxed budget (test_tolerances.py:222, :230).
4. PASS: rerun on v3/V16: pytest oracle/test_tolerances.py 34 passed; ruff check and ruff format --check clean.
5. PASS: oracle/ holds only tolerances.yaml and test_tolerances.py (__pycache__ ignored by .gitignore:106). No oracle code or output. Access log (54 lines) has no engine/b2p, docs/graph or .env path.

Commit 1 scope: oracle/tolerances.yaml and oracle/test_tolerances.py only, after the team lead's OK. STATUS.md and this report stay uncommitted until the session ends.

## WP2 builder — independent scalar oracle

### DONE

- Resumed after team lead reported independent WP1 recheck PASS and commit 1. Verified `git log --oneline -- oracle/tolerances.yaml` prints `cdd127b V16 WP1: oracle tolerances (before any output)` before writing oracle implementation or goldens. Independent recheck section read. No STEP 0 repeated.
- Added importable oracle package: `oracle/__init__.py`, `oracle/model.py`. Production imports are standard library only (math, collections.abc, dataclasses, itertools). No b2p, SymPy, engine implementation, graph, network or registry access; no import-time file I/O.
- Implemented surplus ratio, for-sale value, net-income capitalization with supplied corrected cap factor, explicit-cost pro forma, BPS class mapping, stable sigmoid, fixed-order max-g rule, five-year at-most-once units, retained-house ADU competition, paired bill-minus-today, vacancy sensitivities, projection-step demand identity with vintage floor, generic box corners, logit bounds and strict settlement decisions, binary unshrunk calibration, and deterministic county-to-state aggregation.
- Independent MNL: option utilities plus normalized-zero no-development alternative; stable exponential shift; building probabilities and outside mass; five-year weighted units, retained-house probability and competing ADUs. Citation carried exactly from permitted A1-5a row 3: Train (2009) eq. 3.6 p.36; Waddell (2003) section 5.4 p.39, VERIFIED 2026-10-18. Original sources not opened. Method-specific input alphas required; MNL is evaluated densely.
- Added `oracle/fixtures/golden_synthetic.json` (24 expected names) and `golden_mnl.json` (6). Inputs labelled synthetic/estimate; expected values derived by hand algebra and rational fractions, not copied from oracle outputs. Fixtures together exercise all 30 committed tolerance policies. MNL example: probabilities [1/4, 1/2], outside 1/4, five-year redevelopment 3069/1024, retained-house probability 1/1024, ADU 31/32768.
- Added tests in `oracle/tests/test_model.py`. Moved committed preregistration tests from oracle/test_tolerances.py to oracle/tests/test_tolerances.py so normal testpaths collect them; verified contents differ only in YAML path resolution. Frozen tolerances unchanged byte-for-byte against cdd127b.
- Edited only two root pyproject settings: testpaths retains engine/tests and api/tests, adds oracle/tests; pythonpath retains engine/tests, adds dot. Verified complete file equals original with exactly those two replacements. UV workspace and mypy sections unchanged. No dependency or lockfile changes.
- Added `oracle/README.md`: sources, API contracts, derivations, model assumptions, numerical conventions, test commands, sparse/full-tree boundary, and local-only Alachua requirement.

### NOT DONE

- Real Alachua golden/benchmark: NOT FOUND in permitted inputs; no real parcel/data file was opened or downloaded. No real Alachua output produced, staged or committed. A later real-data golden must stay local; it needs an explicitly authorized input path.
- Full non-sparse `uv run pytest -q`: not run, as instructed. Optional team-lead pre-merge check remains available; approved V17 STEP 0 full make test lint after merge remains authoritative.
- No production engine comparison, method registration, monotonicity proof, MNL alpha refit, or empirical backtest claim. Those integration/fit gates are not replaced by synthetic oracle tests.
- No commit 2, staging, push, merge, final readiness line or status transition. Pre-existing STATUS modification preserved, not changed during WP2. Report and access log remain session artifacts pending team-lead scope choice.

### BUGS / ASSUMPTIONS

- Tests first: initial collection failed because oracle.model did not yet exist (1 error). After model implementation, 34 passed and 3 fixture tests failed because goldens did not yet exist. Hand-derived goldens then added; tests green.
- First lint found one long subprocess string. Split adjacent string literals without changing the requested fresh-process command. No lint exclusions added beyond preserved WP1 test-only assertion exemption.
- Fresh import test runs sys.executable from repository root, no -I, with exact requested assert expression; no in-process sys.modules assertion. This avoids false failures from full-tree engine test collection.
- Detailed fee/carry/insurance/millage formulas are outside permitted excerpts. They remain supplied, documented economic inputs; no unauthorized rows read or formula details invented. Insurance must already be deducted from annual NOI. Pro forma intermediates are synthetic helper calculations; engine comparison contract remains the frozen 30 named outputs.
- Normalization and aggregation conventions documented as design choices: MNL outside utility zero; demand floor is maximum supplied vintage-correct five-year total; state sum sorts county ids, then Python sum per draw. Caller supplies matching horizons, correct method/class alpha, full registry-derived box and correct corner pick identifiers. No silent default Florida parameter values.
- Binary fit excludes ADUs/new plats; zero/full-capacity targets yield extended intercepts. MNL uses separate method-specific alphas; binary fitter must not be reused as MNL refit. New-plat trend estimator is outside read scope, so only caller-supplied trend can enter later rollups.

### BENCH

- No existing engine code changed and no authorized real Alachua fixture available. No before/after engine wall comparison or +15% gate claim.
- Scoped execution only: final exact pytest gate completed in 1.32 seconds on this machine; this is not a simulation performance benchmark.

### NUMBERS

- 75 tests: 41 model/config/import/golden tests, 34 preserved preregistration tests.
- 30 frozen output policies exercised: 24 max-g/economics/demand/settlement/aggregate names plus 6 MNL names. No tolerance edits after commit 1.
- High-precision tests use standard-library Decimal (80–100 digits) independently of float formulas. Rational fixture derivations are included in each JSON provenance section. Precision choices are test design choices, not empirical guarantees.
- Settlement mask convention: -1 -> P=0, 0 -> dense, +1 -> P=1. Strict threshold equality and corner option switches force dense. Decimal check verifies D-1.2 1e-13-unit bound at county capacity 1e9 for saturated synthetic cases.

### CHECKS

Exact sparse-tree command results:

```text
$ uv run pytest oracle
collected 75 items
oracle/tests/test_model.py .........................................     [ 54%]
oracle/tests/test_tolerances.py ..................................       [100%]
75 passed in 1.32s
exit 0

$ uv run ruff check oracle/
All checks passed!
exit 0

$ uv run ruff format --check oracle/
5 files already formatted
exit 0
```

- Required `uv run python -c 'import tomllib; t=tomllib.load(open("pyproject.toml","rb"))["tool"]["pytest"]["ini_options"]["testpaths"]; assert "oracle/tests" in t and "engine/tests" in t and "api/tests" in t, t'` exits 0.
- Fresh interpreter import-isolation test passed as part of the exact gate. No -I or parent-process module assertion.
- `git diff --exit-code cdd127b -- oracle/tolerances.yaml` exits 0. Relocated contract-test content matches committed test after its single path substitution. Complete pyproject checked against exactly two approved text replacements; UV workspace/mypy unchanged.
- Access log audit at final test gate: 85 entries, zero forbidden path-component pairs; later report/diff reads appended. No reads, searches or listings inside engine/b2p/ or docs/graph/; no graphify. This remains task-level file logging, not a system-call audit.
- Final tracked and new-file whitespace checks passed; review patch generated successfully. Review artifact: `.venv/V16-WP2.diff`, local and ignored; contains WP2 code/config changes plus current session report/log, excluding inherited STATUS change.
- These are builder checks, not independent WP2 checker sign-off.

### FOR THE TEAM LEAD

- Review scalar model/API assumptions, rational fixtures and preserved tolerances; independent WP2 checker should verify them before accepting the session. All disclosed earlier report history remains intact; this section supersedes the previous WP2 prerequisite pause.
- Suggested commit 2 title: `V16 WP2: independent oracle and synthetic goldens`. Proposed implementation scope: oracle/ changes and the two pytest settings in pyproject.toml. Report/log and inherited STATUS inclusion remain the team lead's end-of-session decision. Never include a real Alachua golden or .venv review artifact.

### NEXT

- Stop at this review point. Request team-lead OK before commit 2; do not infer it from the continuation instruction. After review, optional full-tree pre-merge pytest belongs to team lead; V17 post-merge make test lint remains the approved gate.

## CHECKS (WP2, independent)

Review date: 2026-11-02. Checker: the team lead's Claude Code lead session (did not write WP2). Verdict: FAIL on one confirmed bug; everything else checked passes.

1. FAIL (bug): `pro_forma` multiplies carry by the margin factor k. D-1.17 says "Carry sits outside the margin multiplier k: k multiplies hard + fees + parking + review (D-1.19), and carry and loan closing taxes are added after it." Code: `total = fsum([hard, fees, parking, review, carry]) * (1 + builder_margin)` (oracle/model.py, pro_forma). The test pins the wrong value: the inputs at test_model.py:127 give 1.1 × (1100 + 100 + 50 + 20) + 30 = 1427 under D-1.17, not 1430. Loan closing taxes (D-1.17, s.201.08(1)(b) and s.199.133(1)) are also missing as a separate post-k input. Fix: total = (hard + fees + parking + review) × k + carry + loan_closing_taxes; add loan_closing_taxes as a supplied nonnegative input; change the test to 1427 (with taxes 0) and add a case with nonzero taxes proving neither carry nor taxes are scaled by k; update README.md line 42-44.
2. PASS: margin_g, sigmoid, five_year_probability, max-g pick (first index on ties = fixed option order), D-1.41 ADU formula (1 − (1 − P_a)^5) × (1 − P_r)^5, D-1.14 ceiling and vacancy (B25004_002..005 over B25002_002 + vacant), floor from years before origin only, D-1.2 threshold max(37, ln(5 × U_c ÷ 1e-13)) and strict same-option settle rule, A2-M7 state sum per draw.
3. PASS: MNL golden recomputed with exact fractions: probabilities [1/4, 1/2], outside 1/4, five-year units 3069/1024, retention 1/1024, ADU 31/32768.
4. PASS: rerun `uv run pytest oracle -q` 75 passed. tolerances.yaml unchanged against cdd127b.

Commit 2 waits for the fix and a recheck.

## WP2 builder — carry and loan-closing-tax correction

### DONE

- Addressed the single independent WP2 FAIL using the D-1.17 excerpt supplied by team lead. No additional design row/source was opened. Earlier report/README interpretation that k applies to the whole capital-cost total was wrong; this section supersedes that statement.
- Corrected `pro_forma`: `total = (hard + fees + parking + review) * (1 + builder_margin) + carry + loan_closing_taxes`. Hard still includes supplied soft-share/cost-multiplier transformation. Carry and loan closing taxes are outside k.
- Added required keyword input loan_closing_taxes, validated finite/nonnegative. Carry retains finite/nonnegative validation. D-1.17 statutory references s.201.08(1)(b) and s.199.133(1) are cited as supplied provenance only; no tax rates computed or legal source opened.
- Existing zero-tax regression now expects total 1427, residual 573 and g=373/1427. Added exact-arithmetic cases: margin-bearing base 160 × 1.25 = 200; carry/taxes (0,0) -> 200, (30,20) -> 250, (70,20) -> 290, (30,60) -> 290. Independent changes in either post-k input add dollar-for-dollar, proving neither is scaled by k. Added negative/NaN/infinite rejection for both carry and taxes.
- Updated oracle/README.md and function docstring. No changes to frozen tolerances, goldens, pytest config, workspace, dependencies or mypy targets during this correction.

### CHECKS

- Tests first: updated existing expected total and wrote new regression/validation cases before changing implementation. `uv run pytest oracle/tests/test_model.py -k 'cost_margin or carry_and_loan or post_margin' -q --tb=short` -> 11 failed, 40 deselected in 0.32s. Original total was 1430.0000000000002 versus required 1427; new tax calls failed because input was absent. Then implementation updated and explicit zero taxes supplied in original case.

```text
$ uv run pytest oracle
collected 85 items
oracle/tests/test_model.py: 51 passed
oracle/tests/test_tolerances.py: 34 passed
85 passed in 1.15s
exit 0

$ uv run ruff check oracle/
All checks passed!
exit 0

$ uv run ruff format --check oracle/
5 files already formatted
exit 0

$ git diff --exit-code cdd127b -- oracle/tolerances.yaml
(no output)
exit 0
```

- Formatting applied before gates. Builder checks only; independent WP2 FAIL remains historical evidence until checker records recheck. No readiness/state transition written.
- Access log updated for report/model/test/README reads. No prohibited directory access or graphify. Existing local ignored review patch regenerated with correction; no real Alachua output added.

### NEXT

- Stop for independent WP2 recheck. No staging, commit, push or merge; no commit approval inferred from fix request. Commit 2 still requires team-lead OK after recheck.

## CHECKS (WP2 recheck, independent)

Review date: 2026-11-02. Checker: the team lead's Claude Code lead session (did not write WP2). Verdict: PASS.

1. PASS: pro_forma now computes (hard + fees + parking + review) × (1 + builder_margin) + carry + loan_closing_taxes, as D-1.17 states. The test at test_model.py:127 expects 1427; the new parametrised test proves carry and taxes add one dollar each and are never scaled by k (carry 30, taxes 20 gives 250; scaling would give 262.5); negative, NaN and infinite carry or taxes are refused. README.md lines 42-48 match.
2. PASS: the rest of the WP2 review stands (CHECKS (WP2, independent) items 2 and 3).
3. PASS: rerun on v3/V16: `uv run pytest oracle -q` 85 passed; ruff check and ruff format --check clean; tolerances.yaml identical to cdd127b.
4. PASS (RUNBOOK-v2 V16 WP2 checker items): the access log (113 lines) has no engine/b2p, docs/graph, graphify or .env entry; the sparse checkout excludes /engine/b2p/ and /docs/graph/; oracle code imports only math, collections.abc, dataclasses and itertools and never names b2p; git log shows cdd127b (tolerances) as the first V16 commit, before any oracle output.

Merge note: pyproject.toml on main now has V02's testpaths and pythonpath lines; the merge takes the union (engine/tests, api/tests, bench/tests, oracle/tests; pythonpath engine/tests and ".").

READY: unblocks V17
