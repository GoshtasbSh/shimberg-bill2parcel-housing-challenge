# Session V20-rolling: the Alachua 2.x rolling-origin backtest, as a diagnostic

This report covers the lead's decision of 2026-11-22 on the PREP note (docs/reports/v2/prep-2x-backtest.md on v3/V20-numbers2). The build is the D-1.8 rolling-origin backtest for Alachua as a DIAGNOSTIC, not sealed and with no stamp; the sealed read stays for Phase S, statewide. It is code and tests on synthetic inputs only, with no refit on the real store. Branch v3/V20-rolling from v3/V20-repro 1df6489 (the reproduce fix). bill2parcel/data was not written.

## Status

- Team lead decision 2026-11-22, relayed by the lead: real scoring held for the Phase S sealed read (team lead 2026-11-22). No origin, 2020 included, is scored on real data until the statewide Phase S sealed read. The rolling code stays tested on synthetic inputs only.

## What was built

- engine/b2p/rolling.py (new):
  - `nb_size`: the fitted nb_k is k = 1 / r, with r the NegBin size (fit_inputs NB_NOTE; variance mu + k mu^2). The size passrule.nb_mixture_cdf takes is therefore 1 / k, and k <= 0 is Poisson. Passing nb_k as the size would give the 1-unit cell size 0.025 instead of 39.4.
  - `class_forecast`: expected annual units per draw and class at beta 0. It runs smooth.class_units on the origin's today atoms, with the 3-4 options on the pooled 2-4 intercept (as hazard_run._smooth_alpha does), plus the new-plat line. The two classes add to the pooled fit exactly (test).
  - `cap`: scales a draw down in proportion above the origin's annual ceiling (estimate: the engine caps totals only).
  - `score_cell`: the D-4.8 (0) mixture predictive on buildings, randomized PIT, coverage of the central 80%, and CRPS in units for the model and for the 5-year persistence ensemble. It uses the registered b2p.passrule functions, unchanged.
  - `read_counts`, `persistence`: BPS buildings per class. A missing class counts 0; a missing persistence year is refused, never filled.
  - `score_origin`: a class with no units per building is NOT FOUND and not scored.
  - `run`: origins in order, one generator seeded with the registered PIT seed 20261116, blocks {2020-21, 2022-25}. The registered pooled rule is applied and reported as `would_pass_registered_rule`, never as passed. The result always has `sealed: False`, `stamp: None` and the lead's label.
  - `window_label`: 2015-2020 is in-sample for 2.x (fit years 2016-2019).
  - The real hook, `origin_forecaster`, is not run on real data yet. Per origin it does:
    - builds the {t-1}F PIN store (fit_year.build) and runs its today atoms (fit_year.run_pair);
    - loads the origin's fitted file;
    - draws as a 2.x run does (hazard_run.params_of, e_prior_of, beta_of, draws_for);
    - calls `forecast_from`. That function refuses a fitted file whose labels name a fit year at or after t (D-1.8). An origin without its refit returns the reason "refit for fit years 2016-(t-1) not run yet (the lead schedules the refits in a quiet window)".
- tools/v20_rolling.py (new): runs the diagnostic on the store in B2P_DATA_DIR, with `--fitted origin=sha` pairs, and prints JSON. It reads the ceilings from runs.origin_ceiling_bases.
- docs/method.md section 29 (28 before the main merge): the method, labels and run line.

## Tests (written first)

- engine/tests/test_v20_rolling.py, 17 tests: nb size; the pooled split; the cap; covered and not covered cells; seed determinism; counts; persistence; a NOT FOUND cell; the run never seals or stamps, and a missing refit is reported; same inputs give the same result; a better forecast scores more skill; the in-sample window; the hook's fit-year guard and beta-0 forecast; the quiet-window reason.
- The 13 scoring tests failed first because the module did not exist.
- I wrote the 4 hook tests after a first draft of the hook. I then took the hook out, saw the 4 tests fail, and put it back, so they were red before the code they test was in place.
- Related files (passrule, passrule_sim, make_docs, smooth, fit_year, methods and the new file): 764 passed. Ruff, format, mypy, import_lint and call_lint are clean. make_docs --check exits 0.

## Real store (smoke only, no refit, no scoring)

- `tools/v20_rolling.py` on the scratch store (worktrees/V20-scratch) with no fitted files ran every origin as "not run" with its refit reason.
- Ceilings read: 2020 1,653.2, 2021 1,772.4, 2022 1,996.2, 2023 2,119.4, 2024 2,129.8, 2025 2,015.8 units a year.
- Origin 2020 could run now: the current fitted file f3349e13 fits 2016-2019, which is before 2020. It costs one store build and two deterministic runs plus scoring. I did not run it; it scores a sealed year, so that is the lead's call.

## Timings (NOT JUDGED; `uptime` load 30 to 72)

- Scoring six synthetic origins at 1,024 draws took 4.5 s (median of 5). No existing code path changed, so there is no regression to measure.

## nb_k audit (lead, 2026-11-22)

| consumer | reads nb_k as | right? |
|---|---|---|
| fit_inputs.nb_dispersion and NB_NOTE (writer) | k = 1 / r, r the NegBin size: the moment estimate sum((y - mu)^2 - y) / sum(mu^2) | yes; test_nb_dispersion_recovers_a_planted_k draws size 1 / k and recovers k |
| fit_write._wp3_inputs and assemble | writes nb.k (clipped at 0) into the fitted file | yes |
| fitted._check | at least 0 per class | yes |
| b2p.rolling (this branch) | size = 1 / nb_k (nb_size); it named the value r in 95e366d, renamed nb_k here to match NB_NOTE | yes |
| passrule_sim.size_from_r and tools/v26_passrule_sim.py --alachua-r | size = 1 / value | yes (its docstring calls the value r, the overdispersion; numbers unchanged) |
| passrule_sim.fit_cells | its own size m^2 / (s^2 - m), not nb_k | n/a |
| hazard, hazard_run, runs, hazard_draws, inspect, api, app | do not read nb_k | n/a |
| docs (method section 28) | now says size 1 / nb_k, NB_NOTE convention | fixed here |

- There is no wrong-output bug, so there is no red test. The rename is a naming change only: the 17 rolling tests pass unchanged in value.
- NB_NOTE is not shown in any output. Dispersion.note is printed only by tools/v20_fit_inputs.py, and it is not in the fitted file's labels. Its text is correct, so it is unchanged.
- My earlier message that NB_NOTE was a slip was wrong. The note uses r for the size, I had used r for its inverse.

## Fit-years parameter (lead, 2026-11-22; no real refit)

- `fit_write.build(spec, years=YEARS)`, `targets(years)` and `_wp3_inputs(cur, tg, fit_years)` take the fit years. The s_exist and target read is (first - 1, *years), as (2015, 2016-2019) was, and upb uses last_year = the last fit year.
- `build` refuses, before any work, a pairs file without a pair for every fit year.
- `fit_label(years)` writes the first label "real Alachua fit, fit years <first>-<last> (V20-fit)". b2p.rolling's guard reads it to refuse a fit that saw the origin year. The default is byte-identical to the committed file f3349e13 (test).
- `parse_years("first-last")`: consecutive years in 2016-2024 (2015 has no 2014F PIN roll). `b2p fit write-fitted --years 2016-2021` takes it; without --years the fit is 2016-2019 as before.
- The parser imports fit_write only when --years is given. fit_write costs about 2.5 s cumulative to import (`python -X importtime`), and `build_parser` still imports it 0 times.
- Tests first: engine/tests/test_v20_fit_years.py, 6 tests, all red before the change. With fit_write, fitted, cli, fit_inputs, e0 and rolling: 306 passed. make_docs --check 0; ruff, mypy, import_lint and call_lint clean.
- A refit for origin t is then two steps, in the lead's quiet window:
  - `uv run python -I tools/v20_fit_year.py --out <folder> --first 2016 --last <t-1>` for the fit-year stores and pairs (2020-2024 need the 2019F-2023F PIN rolls, already in the store);
  - `uv run b2p fit write-fitted --pairs <pairs.json> --years 2016-<t-1> --out <folder>`.
- graphify: 1 query (fit_write build, YEARS, targets, cli), which found fit_write.build; the callers were found by git grep.

## For the quiet window (the lead's schedule)

1. Refits for origins 2021-2025 on fit years 2016 to t-1, with the two steps above.
2. `uv run python tools/v20_rolling.py --out <folder> --fitted 2020=f3349e13... 2021=<sha> ...`, then the report row.

## FOR THE TEAM LEAD

- Label: the lead's text says "origins before 2024" are pseudo-out-of-sample. Origin 2025 also has no prior-year NAL (2024F was not fetched), and the BEBR and ACS inputs are dated 2026 for every origin. So each origin also carries its own sample label from its store's protocol. Expect every origin, 2024 included, to read pseudo-out-of-sample.
- nb_k audit (lead, 2026-11-22): no consumer misreads it, and NB_NOTE is right (k = 1 / r, r the size); see the audit section.
- On v3/V20-numbers2, the 1.x lines quoting 2015-2020 should also carry "in-sample for 2.x". I add that there as a separate commit, to keep this branch free of conflicts.
- graphify: 3 queries.
  - (1) pass rule, PIT, CRPS, persistence: it found test_protocol and assumptions, which led to validation/protocol.yaml pass_rule and b2p.passrule.
  - (2) method.md backtest section: it returned app pages only, so git grep was used instead.
  - (3) the repro graph was linked first. This worktree's own graph is built by the post-commit hook.
  - The fit and smooth seams (fit_write, smooth, hazard_run.draws_for, runs._hazard_setup) were found by reading those modules.

## Checker round 1 (Sonnet, on 2403c96; lead 2026-11-22)

The verdict was NEEDS WORK: no bug in the rolling windows, 4 mutants killed, renumber correct. Every item below was fixed with its test first; each new test failed before the fix.

| # | item | fix | test |
|---|---|---|---|
| 1 MEDIUM | tools/v20_rolling.py had no hold: by default it read the real BPS, sealed years included | refuses with exit 2 before any data read unless --real-ok or B2P_ROLLING_REAL=1; the message names the team-lead hold and Phase S | test_the_tool_refuses_without_the_real_opt_in_and_reads_nothing (data_dir and lock_path patched to raise); test_the_tool_reads_the_store_only_with_the_opt_in (both opt-ins) |
| 2 LOW | test_v20_fit_years read validation/fitted relative to the cwd | anchored on __file__ | passes from the repo root and from engine/ |
| 3 LOW | parse_years accepted one year (2016-2016) | refuses fewer than 2 years: the pooled shock sd and the NB dispersion are moments over the fit years (D-1.23) | "2016-2016" in the refused list |
| 4 LOW | empty years or origins gave a bare IndexError | read_counts and run refuse with a clear message; the tool refuses an empty --origins | test_empty_years_and_origins_are_clear_refusals; test_the_tool_refuses_an_empty_origin_list |
| 5 LOW | fit_years_of trusts the label text | not fixed, noted. fit_write writes the label from the fit years it used (fit_label), and fitted.load checks the file's sha256 against its name, so an edited label means a new file and a new sha. A hand-written file with a false label would still pass the guard. The guard checks the fit window; it does not prove it | none |

- Tests: test_v20_rolling 21 and test_v20_fit_years 6 pass, from the root and from engine/. Ruff and mypy are clean on the changed files.

## Main merge (lead, END QUIET 2026-11-22)

- Main 2595fe2 was merged in. Two conflicts were resolved by keeping both sides:
  - fit_write: main's wp3_checked together with this branch's fit_years signature of _wp3_inputs;
  - docs/method.md: main's 2.x and 1.x result bullets (with the 1.x caveat), then this branch's rolling section.
- Main has two "## 26." headings (V25b's "Variant runs" and the generated "Model equations"), so test_v20_method_headings fails on 2595fe2. Fixed here: 26 Variant runs, 27 Model equations (tools/make_docs.py heading and its two "section 27" lines), 28 The demand ceiling, 29 the rolling diagnostic.
- Every reference was repointed: equations 26 to 27 (4), ceiling 27 to 28 (MODEL 2, data.md 4, bebr manifest and the regenerated DATA_PROVENANCE, method 5).

## NEXT

- The quiet-window refits and run, as above. Then the full make test lint under worktrees/.fulltest.lock before merge.

READY: unblocks V20-rolling-refits
