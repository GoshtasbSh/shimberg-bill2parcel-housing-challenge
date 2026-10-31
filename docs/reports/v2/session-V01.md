# Session V01: pre-build merge, engine facade, clause ledger

Date 2026-10-30. Lane S. Implements ARCH-1 (§3 order 0); D-4.2, D-3.1 (cite fix A59); gaps A9, A10, A59, A60; drift NG3, NG6; AMENDMENT-A2 A2-1 (WP3). Agent runs used: 6 of 8 (3 builders, 3 checkers, no review round). Nothing is committed or pushed yet; that waits for the team lead's OK.

## DONE

WP1 merge (git, team lead OK given at each of the three steps)
- `git merge --ff-only s08-api` on main: c158a5f -> 5f56f3f (18 commits, fast-forward, no merge commit).
- `git cherry-pick 4e05e6b` -> 2e271d2, then `git cherry-pick 3c2183f` -> 496e136 (parent order). `git merge-tree --write-tree s08-api 3c2183f` was clean first (exit 0, tree 773354fd, no conflicts).
- A60: docs/reports/session-08.md:115 keeps the stale "READY FOR SESSION 09" line for history and gains a dated "Superseded" note pointing at RUNBOOK-v2.
- A59: the D-3.1 cite (s08-api runs.py:589-623 county, :627-645 state, `_minus`) holds unchanged on main: api/b2p_api/runs.py is identical to s08-api; `_minus` is defined at :555 and used at :607-609 (county) and :639-641 (state). The design file was not edited.
- `app/node_modules` was out of date for s08-api's new devDependency (openapi-typescript 7.13.0), so `make types` failed; `pnpm -C app install --frozen-lockfile` (lockfile only, the `make setup` step) fixed it.

WP2 facade and import lint (ARCH-1, A10, NG3)
- New engine/b2p/public.py: the one public door from the API into the engine. 80 names (79 lazy plus `__version__`), loaded on first use through PEP 562 `__getattr__`; `import b2p.public` loads no engine module and no duckdb, pyarrow, numpy or shapely. Types are visible to mypy through a `TYPE_CHECKING` block. A comment marks where `atomic_write` and `transport.open_url` join once ARCH-6 lands (V05a).
- Every engine import in api/b2p_api now goes through b2p.public, including the function-local ones (store.py:247, app.py:257) and the ingest child code string (projects.py:100).
- Private names imported across modules were renamed to public names, with byte-identical behavior: runs._resolve -> resolve_input; rules._fits -> value_fits; calibrate._compiler_accuracy -> read_compiler_accuracy; pipeline _counties, _git_commit, _load_scenarios, _rules_path, _shown, _table_hash -> checked_counties, git_commit, load_scenarios, rules_path, shown_path, table_hash (found by the new lint at runs.py:50); b2p_api parcels._read_small -> read_small; b2p_api runs._sentence, _cached, _project_run -> sentence, cached, project_run.
- New tools/import_lint.py (standard library `ast`), run by `make lint`: refuses `from X import _name` from another module (relative imports resolved, function-local imports included), private first-party module paths, and any API import of `b2p` other than `b2p.public`. Test folders are exempt (they test private helpers). 55 violations existed before the fix; 0 after.

WP3 clause ledger (AMENDMENT-A2 A2-1)
- New engine/b2p/compiler/ledger.py. Every `b2p compile` now also writes `<draft stem>-clause-ledger.csv` and `.md` next to the draft: one row per statute clause the compiler split, with rules proposed, pending, rejected by the verifier, approved, edited, rejected by the reviewer, and a status of "modelled by rNNN", "not modelled: <reason>" or "no rule proposed: human check". Counts come from rule statuses, never raw LLM flags.
- New `b2p clause-ledger <rules.yaml> --log <compile log>` subcommand to regenerate a ledger (the path V19 WP3 uses). If the rule ids in the log and the rules file do not match, it falls back to the review sheet and says so in the header.
- `CompileLog.clauses` (assemble.py:274) records the split clauses; it defaults to empty so old logs still read, and it is hidden from the OpenAPI schema so types.ts is unchanged.
- compiler-eval reports gold rules that sat in clauses with no proposal (`gold_without_proposal`); evidence/compiler-accuracy.json regenerated (36 lines added, none changed).
- rules/livelocal-clause-ledger.csv and .md built by replaying the committed NaviGator recordings with `--provider fake` (zero live calls) and joining to rules/livelocal.yaml by rule id (the replayed ids equal the file's 95 ids). rules/livelocal.yaml is byte-unchanged (sha256 bbfa3796...7570 before and after).

Session files
- docs/reports/v2/STATUS.md (session table and Decisions table; your answers written as the first Decisions rows, marked "from team lead message").
- .gitattributes: `docs/reports/v2/STATUS.md merge=union`.
- Ledger CSV commit path (team lead decision 2026-10-30, "add narrow exception"): .gitignore gains `!rules/*-clause-ledger.csv` (after the `*.csv`/`*.CSV` rules) and .githooks/pre-commit skips exactly top-level `rules/*-clause-ledger.csv`; every other CSV, including nested or differently placed ledgers, is still ignored and refused. New guard test tests/guard-ledger.sh proves both directions; it runs in `make test` (guard-tests). Made by the lead, not a builder agent, after the run cap planning; checked by the guard test and the full guard suite.
- bill2parcel/CLAUDE.md rewritten (§4 item 3): names RUNBOOK-v2, 06-DESIGN, 11-ARCHITECTURE, A1, A2 and RUNBOOK-v3 as the plan; removes the master plan, S00-S14 and "READY FOR SESSION NN+1"; replaces the file and line budgets with the performance-first rule; updates the LLM rule to A1-2.

File list
- New: .gitattributes; tests/guard-ledger.sh; docs/reports/v2/STATUS.md; docs/reports/v2/session-V01.md; engine/b2p/public.py; engine/b2p/compiler/ledger.py; tools/import_lint.py; engine/tests/test_public.py; engine/tests/test_import_lint.py; engine/tests/test_clause_ledger.py; rules/livelocal-clause-ledger.csv; rules/livelocal-clause-ledger.md.
- Changed: CLAUDE.md; .gitignore; .githooks/pre-commit; Makefile (mypy covers tools; lint runs import_lint); api/b2p_api/{__init__,app,exports,layers,parcels,projects,review,runs,store}.py; engine/b2p/{calibrate,cli,pipeline,rules,runs}.py; engine/b2p/compiler/{assemble,evaluation,verify}.py; engine/tests/test_pipeline.py; evidence/compiler-accuracy.json; docs/reports/session-08.md.

## NOT DONE
- Nothing left open in V01 itself; the LOW lint gaps are CARRYOVER -> V05a.
- Import-lint gaps that no current code uses (LOW 1-3 below): CARRYOVER -> V05a (it next edits public.py).

## BUGS
- `make lint` failed at `make types` on merged main -> app/node_modules predated s08-api's openapi-typescript devDependency -> `pnpm -C app install --frozen-lockfile` -> covered by the existing types.ts staleness check in `make lint`.
- No code bug was found by any checker.
- First version of the pre-commit exception used `case` patterns without a leading parenthesis inside `$(...)`; macOS /bin/sh (bash 3.2) read the `)` as the end of the command substitution and the hook died with a syntax error (refusing every commit, including .env.example) -> patterns now start with `(` (POSIX) -> tests/guard-ledger.sh plus the existing guard tests (54 ok, 0 FAIL).

## BENCH
Machine: this Mac (Apple Silicon, the team lead's laptop). It is not yet the fixed bench machine; V02 names that and commits bench/baseline.json. Baseline parent sha 496e136 (merged main before WP2/WP3). The load average swung from 5 to 66 during the session, mostly from other jobs (another Claude session, Spotlight, other Python processes), so absolute times are noisy; interleaved A/B runs are the fair comparison. Bench lock `worktrees/.bench.lock` was taken for each of my runs.

| stage | before | after | method | verdict |
|---|---|---|---|---|
| API tests, per-test call p95 | 0.36 s (load low) | A/B under load 27-44: HEAD 1.46 s, new 0.79 s | 5 warm pytest api/tests runs, median; A/B alternated | kept, no regression |
| API tests, per-test call median | 0.02 s | A/B: HEAD 0.06 s, new 0.03 s | same | kept |
| cold `import b2p_api.app` | 0.139 s (my run); A/B HEAD 0.2711 s | A/B new 0.2588 s (14 pairs, builder) | median, first run dropped | kept, same module set |
| Live Local compile replay, CLI wall | 0.389 s | 0.198 s (checker, load 7.8); 0.446 s (builder, heavy load) | 6 runs, first dropped, median | kept; noise dominates |
| compile_bill in process, ledger added | 56.8 ms | 58.4 ms | 15 interleaved runs each | kept, +1.6 ms |
| ledger build + csv + md | n/a | 1.08 ms | 50 runs median | n/a |
| tools/import_lint.py | n/a | 0.25 s quiet / 0.75 s under load | wall incl. interpreter | target 0.5 s met when quiet |

## NUMBERS
- Commits: s08-api is 18 commits ahead of c158a5f; main now = s08-api + 2 cherry-picks (patch ids equal: 95da4e01..., 059ff48f...).
- Tests on the final tree: pytest 2715 passed (was 2679 before WP2/WP3), vitest 128, Playwright 32. Synthetic fixtures.
- Import lint: 55 violations before, 0 after. Facade: 80 exported names.
- Live Local ledger (real statute text, replayed recordings): 76 clauses; 0 of 76 modelled; 55 not modelled with rules (all pending review, some with verifier rejections); 21 with no rule proposed (human check). 95 rules (42 parameter, 9 principle, 19 exemption, 20 scope, 5 date): 91 pending, 0 approved, 0 edited, 4 rejected by the verifier (r092-r095), 0 rejected by the reviewer. Reconciles with rules/livelocal-review.md:7-8.
- compiler-eval: 17 Live Local gold rules sit in clauses with no proposal ((7)(n)1.-3. of both sections and 125.01055(7)(j)2.); 0 in the other gold sets.
- Dependabot: 17 remote branches (5 github_actions, 5 npm app, 7 uv), not 6.

## CHECKS
- WP1 (checker Codebase Onboarding Engineer): PASS. Linear first-parent graph, no new merge commit, `git rev-list s08-api ^main` empty, `git rev-list main ^s08-api` = 2, patch ids equal, merge-tree clean, make test lint exit 0, types.ts staleness check ran with empty diff.
- WP2 (checker Codebase Archaeologist): PASS. Renames pure; API imports only via b2p.public; facade lazy (only b2p and b2p.public load); all 79 lazy names are the same objects as the source; 158-thread first-access race x5 gave 0 errors; 10 hostile plants all refused, public import allowed; make test lint exit 0.
- WP3 (checker Reality Checker): PASS. Replay with sockets patched to raise: 0 network calls; committed ledger byte-identical to a fresh replay; independent count 76/95/91/4 with 0 row mismatches; planted no-rule clause, approved consumed and unconsumed fields, reviewer rejection and id-mismatch fallback all give the right status; livelocal.yaml sha unchanged; old logs read cleanly.
- Gate: make test lint green on merged main: PASS (my final run: exit 0, 4:49 wall). Lint red on the planted `from b2p.runs import _resolve`: PASS (my run: exit 1, two file:line messages; clean exit 0). WP3 every-clause test green: PASS (`test_every_clause_in_the_log_appears_exactly_once`). CI rerun on main green: PASS (push of 10c8806 to origin/main 2026-10-30 with your OK; GitHub Actions ci run 41152265956: reproduce, secrets, test all success; sbom run 41152265964 success; codeql skipped by its own path filter).
- Final tails (my run): `2715 passed, 1 warning in 255.36s`; `Tests  128 passed (128)`; `32 passed (9.5s)`; `All checks passed!`; `269 files already formatted`; `Success: no issues found in 55 source files`; import_lint silent; `git diff --stat app/src/api/types.ts` empty; `exit=0`.
- `graphify update .` run (CLI, AST only).
- Skills: caveman and find-skills invoked at START; builders followed superpowers:test-driven-development; I followed superpowers:verification-before-completion by re-running the gate myself. RUNBOOK-v3 §7 also lists git-advanced-workflows and codebase-design; both are installed but were not loaded (WP1 was three plain git commands, and the facade design was set by ARCH-1). No new skill was installed.

LOW notes (no review round)
1. Lint gap: in an API file, `import b2p.public` binds the name `b2p`, so a later `b2p.runs.x` attribute chain is not caught (tools/import_lint.py:95-101). -> V05a.
2. Lint gap: private attributes reached through a module the facade exports (`download._x`) are not caught; engine/b2p/parcels.py:246,266,276 already use `store._layer_files` and similar within the engine. -> V05a.
3. Lint cannot see `importlib.import_module` or code inside strings (the projects.py ingest child was fixed by hand). -> V05a.
4. import_lint walks every AST node; walking statements only would be faster.
5. Facade names are cached after first use, so a future test that monkeypatches `b2p.store.connect` after the first API call would miss api store.py:247-256. No current test does.
6. api/b2p_api/app.py:35 imports `starlette._utils.parse_host_header`, a private third-party module (version-pin risk).
7. One transient SIGSEGV in a test_public subprocess child under heavy load (builder run only); not seen in later runs (0 of 5 reruns, 0 in three full runs).
8. The ledger md header records the rules path as given; run it with a relative path (the committed file is clean).
9. API compiles write no ledger files (only the CLI does); the API compile log JSON now carries a `clauses` field that the schema hides.
10. One approved rule on a consumed field marks the whole clause "modelled" even if sibling rules are pending; the md says a modelled clause still needs a human check.

## FOR THE TEAM LEAD
1. Ledger CSV: decided 2026-10-30, narrow exception (done, see DONE).
2. Commit OK and push OK given 2026-10-30: main pushed (c158a5f..10c8806), CI green. This small report update (CI result) is uncommitted and waits for your OK.
3. Dependabot: there are 17 Dependabot branches, not 6; decided 2026-10-30 that all 17 stay for TL-1. None was touched.
4. After you merge, add the STATUS.md row for V01 with the merged commit and state MERGED.
5. TEAM NOTE: L0a can now use rules/livelocal-clause-ledger.md as an input (21 clauses with no rule proposed need a human check; 17 gold rules sit in them).
6. TEAM NOTE: `make setup` (or `pnpm -C app install --frozen-lockfile`) is needed in any checkout that predates s08-api, or `make lint` fails at `make types`.

## NEXT
V02 (bench harness; name the fixed bench machine first), V03, V05a (owns LOW 1-3), V08, V09 (removes the s08-api bulk approval, A2-4) and V16 (on Codex, v3-h) can start once V01 is MERGED.

SKILLS USED: caveman, find-skills, superpowers:test-driven-development (builders), superpowers:verification-before-completion
READY: unblocks V02, V03, V05a, V08, V09, V16
