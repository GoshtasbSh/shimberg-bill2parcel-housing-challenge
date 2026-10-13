# Session 07 report: compiler

Date 2026-10-03 to 2026-10-05. Lead: Claude Code session, orchestrate only. Branch `s07-compiler` (worktree `~/code/bill2parcel-s07`), 46 commits on top of main incl. merge of main (Session 02) `c839ee8`. Wave 2 (parallel with S02). Builders and checkers = fresh subagents in 4 workflows; lead wrote no product code (lead did the merge conflict resolution in `cli.py`, `pyproject.toml`, `uv.lock`).

## DONE

Bill -> draft rules file. Model proposes, verifier checks, human approves. Nothing auto-approved.

- `engine/b2p/compiler/ingest.py` (510 lines): pasted text, HTML (struck `<s>/<strike>/<del>` dropped, `<u>/<ins>` kept), URL ingest (https only; hosts `www.flsenate.gov`, `flsenate.gov`, `www.leg.state.fl.us`, `leg.state.fl.us`; no port, no userinfo; redirects re-checked), 20 MB cap, format detection, metadata (title, bill number, session year, status, version, effective and sunset dates, scope guess, amended sections). Errors `IngestError(code)`: unreadable, too_large, too_many_pages, ocr_unavailable, url_not_allowed, fetch_failed, empty; screen maps them to "Paste text instead".
- `engine/b2p/compiler/pdf.py` (204): pypdf text, 400-page cap, per-page and 60 s budgets, OCR fallback `pdftoppm` + `tesseract` via `subprocess.run([...], shell=False)` with timeouts, 50-page OCR cap, pixel cap; bill PDF that amends law -> warning `struck_text_undetectable`.
- `engine/b2p/compiler/split.py` (457): clause splitter for Florida Statutes pages and line-numbered bill text (House and Senate layouts, renumbered marker runs, created / amended / added-to sections); clause ids keep printed markers (`166.04151(7)(a)1.`, `Section 1, 163.9901(2)(a)`); statute fetch with cache (`B2P_DATA_DIR/statutes`), offline from cache in tests.
- `engine/b2p/compiler/provider.py` (356): OpenAI-compatible chat via `urllib.request`; config from `B2P_LLM_BASE_URL`, `B2P_LLM_API_KEY`, `B2P_LLM_MODEL`; key never in logs, repr, errors, recordings; no redirects, read deadline, size caps; fake provider replays recordings keyed by sha256 (prompt version + clause id + clause text); `--record` for real runs.
- `engine/b2p/compiler/extract.py` (317): versioned prompt `extract-v1` (drafted by voltagent prompt-engineer, pinned by hash test): extract only, verbatim quotes incl. curly quotes, never invent numbers, kinds parameter/exemption/principle/scope/date, threshold flag, registry fields with exact units; hostile answer parsing.
- `engine/b2p/compiler/verify.py` (432): quote must be substring of clause after whitespace collapse, else rejected `quote_not_found`; value not grounded in quote -> `value_not_in_quote`, confidence capped 0.5 (citation markers, section numbers, "one" pronoun ignored); unknown field kept + `not_consumed_by_engine`; wrong type / unit / NaN rejected; principle with null value needs `lookup_table`; gold loading and evaluation (per-field precision, recall, citation accuracy, rejected hallucinations).
- `engine/b2p/compiler/assemble.py` (496): `compile_bill`, draft `RulesFile` (scope + threshold rules first with REVIEW FIRST, exemptions as rules, all pending, rejected kept with `note: rejected: <codes>`), compile log in Compile-screen shape (split, resolve statute, extract, attach quotes, score, flag; counts, model, elapsed), `value_conflict` warnings, atomic write (temp + rename only on success).
- `engine/b2p/cli.py`: `b2p compile <input...> --provider fake|openai [--recordings DIR] [--record DIR] [--subsection N] [--dump-requests DIR] --out --log [--force]`; `b2p compile-eval <gold> <draft> --log`. Keeps S02 `b2p data ...` commands after merge (645 lines).
- `engine/b2p/rules.py`: ruling R3, one change: approved principle rule with null value + `lookup_table` does not block runnable.
- `engine/b2p/compiler/__init__.py`; dependency `pypdf>=6.19`.
- Fixtures `engine/tests/fixtures/compiler/`: statutes 166.04151 and 125.01055 (2026 flsenate HTML + text), bills HB 1389 (2026) enrolled PDF, SB 1730 (2025) enrolled PDF + HTML, SB 962 (2026) filed PDF, 7 synthetic bills (5 benchmarks, contradiction, hallucination), synthetic struck HTML, scanned, broken, empty; gold for 7 synthetic + Live Local (119 rules, independent labeler before any model output) + spot-check list; 108 recordings (104 Claude subagent recordings plus 4 hand-planted; corrected in the 2026-10-11 recheck, was "123"); `SOURCES.md` (URL, date, sha256, hand counts).
- Rules: `rules/livelocal.yaml` (draft 0.x, 102 rules all pending: 63 parameter, 16 exemption, 12 principle, 6 scope, 5 date; source "SB 102 (2023) as amended through HB 1389 (2026)", enacted, state ["12"]), `rules/livelocal-review.md` (review sheet, 7 questions), `rules/livelocal-max-density.yaml` (10 verified Alachua rows, coverage "10 of 478").
- Tests: 25 `engine/tests/test_compiler_*.py` + `test_livelocal.py` (5,387 lines).
- Local only (gitignored): decisions file, implementation plan with lead rulings R2 to R7.

Live Local chain verified on flsenate.gov and the 2026 chapter report: SB 102 ch. 2023-17; SB 328 ch. 2024-188; SB 1730 ch. 2025-172; SB 104 ch. 2026-14 (reviser); SB 962 ch. 2026-163; HB 1389 ch. 2026-179 (eff 2026-07-01). HB 1389 is real; master plan section 8 "fixture name" superseded.

## NOT DONE

- Task 6.3: user review of `rules/livelocal.yaml`. All 102 rules pending, `b2p validate` -> `OK rules livelocal 0.1.1 hash 4078d579f821` (0.1.0 hash fd60e08ddc12 before the 2026-10-11 verifier fix C1 re-compile), `runnable: no`. By design (decision 7): no agent approves legal rules. 7 questions in `rules/livelocal-review.md`. After the user answers, a builder applies exactly the answers, version 1.0.0, runnable tests.
- Gold spot-check by user (`gold/livelocal-spotcheck.md`, 10 items) not done; gold labeled "agent-labeled", not yet "user spot-checked".
- Real provider never exercised: no `.env` filled. Stub-server tests only. Table below = fake provider replaying Claude subagent recordings, not NaviGator.
- 0.9 precision target on synthetic bills missed (0.579 summed). Causes below. Not tuned by editing recordings or gold.
- Session 06 calibration file not on main yet; compiler accuracy for it = NUMBERS table (Task 6.5).
- Lookup tables `livelocal-max-far`, `livelocal-max-height`, `adjacent-building-height`, `tallest-adjacent-building` do not exist; only `livelocal-max-density` (Alachua only, 10 of 478). Not invented.
- No real bill HTML with struck markup exists on flsenate.gov for HB 1389 (PDF only); strike handling tested on synthetic HTML + SB 1730 (2025) HTML.
- `/graphify --update` for docs (LLM pass) not run; code graph updated and merged into mirror.
- File sizes over the about-300 rule (R7 accepted, see DECISIONS). Simplification item for Session 13.

## BUGS

38 fix commits; every one came from an independent checker, failing test first. Main classes:

- Hostile input DoS: quadratic regexes (title, whitespace, section scan, trailing number, fences) -> backtracking on long lines -> linear patterns + bounded scans -> `test_compiler_ingest_hostile.py`, `test_compiler_split_hostile.py` linear-time tests (b4d0f28, 8791c6d, 131e8b2, 0eede12, feca004, c486307).
- PDF bombs: no per-page / time / form XObject / page-box limits; negative MediaBox bypassed pixel cap -> limits + abs box -> pdf limit tests (8791c6d, ba031e5).
- Corrupt PDF raised raw pypdf exceptions -> broad error mapping -> `unreadable` "Paste text instead" (b4d0f28).
- URL allowlist gaps: redirect order, scheme-only URLs, userinfo, ports -> handler checks every hop + final url -> URL hostile tests (ba031e5, 131e8b2, 0eede12).
- Key safety: key in exception context and locals, key echoed by model answer, key inside model or base URL -> clean context, refuse echo, refuse key-bearing config -> SENTINEL grep tests over stdout, stderr, log, draft (42ff6fc, 4ba0377, 8b75cc8, 812ecd3).
- Provider followed redirects, accepted non-HTTP replies, traversal recording keys, symlinked recordings -> refused (c4f1fc2).
- Senate bill layouts split to nothing (flush units, page headers, "are added to read") -> layouts added (2618f9a); renumbered PDF marker runs (`(o)(k)`) mis-split -> keep new number (85acfd8); wrapped "s. 420.0004" read as new clause -> joined (b87c10e).
- Over-long hallucinated quote dropped at parse -> never counted as rejected hallucination -> kept for verifier, rejected `quote_not_found`, counted (2588e3a).
- Number grounding fooled by citation markers `(7)`, section numbers, "no one" -> invented value could dodge `value_not_in_quote` -> markers ignored (60a2273, final branch review).
- Ratio 0.4 matched by bare "40" -> ratio grounding fixed (2bb18a3); NaN / inf accepted -> `wrong_type` (c01cc34).
- Failed job could leave stale draft / overwrite outputs -> atomic write, refuse existing without `--force`, log before draft (db8913f, 8b75cc8).
- compile-eval accepted draft or log from another bill, oversized or non UTF-8 files, printed tracebacks -> refused, type-only messages (87c9a3f, c607284, d4d16e9, ecd3211, 847a65c, 5c88cbf).
- Flaky linear-time test under full suite -> GC pauses in timed region -> GC off, best of five (e36da70).
- Merge: S02 moved `format_errors` to `registry.error_lines`; both added CLI commands -> rebuilt `cli.py` from S07 version plus S02 data block; 858 pytest green (c839ee8).

## NUMBERS

Compiler accuracy, fake provider replaying Claude subagent (claude-opus-5-5) recordings, prompt `extract-v1`, no real endpoint (independent session evaluator re-ran 2026-10-05, same numbers):

| Input | proposed | gold | matched | precision | recall | citation accuracy | rejected hallucinations |
|---|---|---|---|---|---|---|---|
| synthetic-adu | 6 | 3 | 2 | 0.333 | 0.667 | 1.000 | 0 |
| synthetic-missing-middle | 4 | 2 | 2 | 0.500 | 1.000 | 1.000 | 0 |
| synthetic-transit | 4 | 3 | 3 | 0.750 | 1.000 | 1.000 | 0 |
| synthetic-parking | 1 | 1 | 1 | 1.000 | 1.000 | 1.000 | 0 |
| synthetic-fees | 2 | 2 | 1 | 0.500 | 0.500 | 1.000 | 0 |
| synthetic-contradiction | 2 | 2 | 2 | 1.000 | 1.000 | 1.000 | 0 |
| synthetic-hallucination | 0 | 0 | 0 | n/a | n/a | n/a | 1 |
| Live Local (166.04151(7) + 125.01055(7), 76 clauses) | 102 | 119 | 32 | 0.314 | 0.269 | 1.000 | 0 |

- Synthetic summed (6 bills with gold): 19 proposed, 13 gold, 11 matched, P 0.579, R 0.846. Target 0.9 missed.
- Why low (lead read of adu and fees drafts): (1) extra scope rules the gold did not label (`applies_to_parcel`, `jurisdiction_level`); (2) clause depth: `adu_allowed_by_right` cited at `(2)` not `(2)(a)`, matching is by field + clause; (3) unit form: "by 50%" -> `fee_reduction_pct 50 percent` vs registry `fee_multiplier 0.5 ratio`; Live Local: many new field names differ from gold names (77 rules `not_consumed_by_engine`). No hallucination survived: citation accuracy 1.000 everywhere, planted quote rejected.
- Live Local draft flags: review_first 31, value_not_in_quote 0 (was 8 before the 2026-10-11 verifier fix C1), short_quote 2, not_consumed_by_engine 77; value conflicts sunset_date (2030-07-01 vs 2033-10-01), height_max_stories, height_lookup_radius_miles.
- `make test` (Node v22.22.3, HEAD c839ee8): rc 0, 81.6 s wall. pytest 858 passed; vitest 128 passed (7 files); Playwright 32 passed, 22 skipped.
- `make lint`: rc 0, 8.0 s. ruff "All checks passed!", 85 files formatted, mypy "Success: no issues found in 18 source files", tsc clean.
- Coverage `b2p.compiler`: 1,567 stmts, 21 miss, 99% (assemble 98, extract 97, ingest 99, pdf 100, provider 98, split 99, verify 99).
- Files: compiler 8 py (`__init__` + 7 stages); engine `b2p` 14 py after S02 merge (budget < 25). Lines: ingest 510, pdf 204, split 457, provider 356, extract 317, verify 432, assemble 496, cli 645 (S02 + S07).
- Branch diff vs main before merge: 187 files, +18,532 / -4 (108 recordings, fixtures, tests; recording count corrected in the 2026-10-11 recheck, was "123").
- Gold: Live Local 119 rules (parameter 55, scope 30, exemption 18, date 10, principle 6); quotes 119/119 verbatim.
- Max density: 10 rows verified (Alachua County 24, Alachua 20, Archer 12, Gainesville 150, Hawthorne 20, High Springs 12, LaCrosse 2, Micanopy 12, Newberry 20, Waldo 4 du/ac); denominator 478 = 411 active places (Census 2025 Gazetteer) + 67 counties (Census 2020 codes).
- Dead endpoint: exit 1 "could not reach provider at 127.0.0.1 (ConnectionRefusedError)", no draft; unroutable https host times out at 60.01 s, no draft.
- Graph: docs mirror 852 -> 3,271 nodes, 9,305 edges (code graph 2,567 nodes merged with research graph).
- Agents: prep 7 (823k tokens, 18.6 min); build 1 44 results before stop; build 2 121 agents (102 done, 19 hit rate limit), 8.23M tokens, 4.7 h; finish 10 agents, 936k tokens, 42 min.

## CHECKS

Master plan section 5:

- [x] All tests pass: `make test` rc 0 (above).
- [x] Lint and types clean: `make lint` rc 0.
- [x] Screens touched: none (no `app/` change).
- [x] No fixture number without label: synthetic bills say "SYNTHETIC TEST BILL (not a real Florida bill)"; 750 sqft in contradiction bill labeled invented; recordings labeled "Claude subagent ... recording, not a NaviGator answer"; every lookup row has URL + quote.
- [x] No dataset committed (guard pass; largest file scanned-page.pdf 788 KB; `git ls-files .env` empty).
- [x] CI on main d250806: ci success https://github.com/GoshtasbSh/bill2parcel/actions/runs/37266282421 ; sbom success (run 37266282432); dependency graph updates success; CodeQL skipped while repo private (same as S00 to S02). Dependabot on.
- [x] Graph updated (`graphify update .`, merged into `docs/graph/graph.json` in both checkouts).
- [x] Report written.

Session How to evaluate (independent evaluator, clean shell, 2026-10-05):

1. [x] Compile fake provider on each synthetic bill + Live Local, compile-eval table recorded (above).
2. [x] Planted contradiction: r001 600 and r002 750 both pending, `value_conflict` warning, `runnable: no`, no code path writes approved.
3. [x] Dead endpoint: clear message, exit 1, only failed log, no draft, no temp file; SENTINEL key absent from all outputs.
4. [x] Security read: PDF size/page/time limits; URL only the 4 Florida hosts, redirects re-checked; subprocess list args, `shell=False`; no eval/exec/os.system. Probes `http://`, `evil.com`, `www.flsenate.gov.evil.com`, `:8443`, `user@`, `flsenate.gov@evil.com` all `url_not_allowed`. broken.pdf -> "Paste text instead"; OCR hidden -> `ocr_unavailable`.
5. [x] All 102 quotes verbatim in fixture; 5 random (r036, r070, r038, r052, r020) found on live flsenate 2026 pages.

Master plan section 7: item 1 pass, item 2 pass, item 7 pass (evaluator evidence above).

## REVIEWS

WP6 checker findings and their resolutions (commit "S07 WP6-fix"):

- test_livelocal.py `lookup()` returned `dict[str, object]` and needed a `type: ignore`. Fixed: returns `dict[str, Any]`, ignore removed.
- test_livelocal.py unit test checked two behaviors. Fixed: split into "the lookup file unit equals the registry unit of max density" and "every lookup row density is a number".
- test_livelocal.py principle test name was about 100 characters with a `noqa: E501`. Fixed: shortened, noqa removed.
- test_livelocal.py coverage test did not check the 478 denominator. Fixed: new test "the lookup coverage denominator is 411 places plus 67 counties".
- test_livelocal.py maximum density principle test checked three behaviors. Fixed: split into three tests.
- test_compiler_split_hostile.py linear-time test failed in long full-suite runs (growth 13.6 against 10.0) while passing alone. Root cause: garbage collector pauses and heap pressure in the timed region, not quadratic work (call counts are linear). Fixed: timing runs with the collector off after a collect, best of five per size, and the lowest ratio of up to three tries; a deliberately quadratic function still measures about 14.
- `rules/livelocal-max-density.yaml` Archer and High Springs quotes are flattened Municode table rows. Fixed: both rows carry `quote_form: flattened_table_row`, pinned by a test.
- `rules/livelocal.yaml` near-duplicate threshold keys (600 feet and 20 percent each under two names). Not changed in the draft; added as question 6 on the review sheet for the user.
- `rules/livelocal.yaml` lookup_table values renamed to the `livelocal-` prefix beyond the source and changelog hand edits. Documented deviation following the lead ruling on the lookup path; the missing tables are listed under NOT DONE.
- `make lint` fails at `pnpm -C app typecheck` because the worktree has no `app/node_modules`. Environment issue, not WP6; the Python gates pass. Run `pnpm -C app install` in the worktree or run the app typecheck on main after the merge.

## DECISIONS

User answered "go" to all 8 clarifying defaults (2026-10-03):
1. Env names `B2P_LLM_BASE_URL`, `B2P_LLM_API_KEY`, `B2P_LLM_MODEL`; build with fake provider; real compile after `.env` filled.
2. Live Local = 2026 text of subsection (7) of 166.04151 + 125.01055, one rules file, state scope; 196.1978 (tax) excluded.
3. HB 1389 enrolled = real-bill fixture.
4. Two formats: line-numbered bill text; Florida Statutes section text.
5. pypdf + `pdftoppm`/`tesseract` binaries, no shell, else "Paste text instead".
6. Gold by independent agent before model output; user spot-checks 10.
7. User reviews `rules/livelocal.yaml`; builder prepares draft + sheet; nothing approved by an agent.
8. Worktree + branch; merge after user confirms (user 2026-10-04: "finish session 7 completely and merge"). Max-density table Alachua only.

Lead rulings (plan LEAD RULINGS block):
- R2 clause ids keep printed markers incl. trailing periods (gold form).
- R3 principle rules keep registry field names; one-line `rules.py` exception for null value + `lookup_table` (cost if wrong: Session 04 must read lookup tables for those fields).
- R4 no real HB 1389 HTML; strike handling on synthetic HTML (+ SB 1730 HTML later added).
- R5 OCR limits (50 pages, 60 s per page, 600 s total, 300 dpi) = design limits, not sourced figures.
- R6 PDF and OCR moved to `pdf.py`: 7 stage files, over the plan's 6.
- R7 accepted sizes over about 300 lines (ingest 510, assemble 496, verify 432, split 457, provider 356, extract 317) after hostile-input hardening; cap about 520 per file; trim in Session 13. `cli.py` 645 after S02 merge (both command sets).
- Lookup path `rules/livelocal-max-density.yaml`; missing tables reported, not invented.
- Gold vs recordings: no tuning; numbers recorded as measured.
- Final branch reviewer had no shell; its "tests not run" finding is a tool gap, covered by the evaluator's clean-shell run.
- Session 03 worktrees (14, active) not touched; they merge main themselves.

Questions for user (all in `rules/livelocal-review.md`):
1. Alachua County 24 or 48 du/ac (Policy 1.7.5.2 Village Center).
2. 166.04151(7)(d)2. 10-foot story: only in area of critical state concern, or every story.
3. Missing lookup tables: approve principle rules as placeholders or reject.
4. Sunset 2033-10-01 from (p); r034 and r072 (2030-07-01 subparagraph sunset) edit or reject.
5. Tick 10 gold spot-check items.
6. One field name per city/county twin pair (600 ft parking distance, 20 percent land share).
7. Rename `mixed_use_residential_sqft_min` -> `mixed_use_min_residential_share` 0.65 ratio; shares as ratios.
Also open from S00: CI fake-secret test, registration (closes 2026-10-07 09:00 ET), public flip. Fill `.env` for a real-model compile (`b2p compile ... --provider openai --record ...`).

## NEXT

Session 08 (API and jobs). Main = this branch merged. Entry: `cd ~/code/bill2parcel && git pull && make setup && make test` (Node 22: make picks an nvm-installed Node 22 itself since Session 03; `nvm use 22` is no longer needed). Offline: `uv run b2p compile engine/tests/fixtures/compiler/bills/synthetic-adu.txt --provider fake --recordings engine/tests/fixtures/compiler/recordings/synthetic-adu --out /tmp/adu.yaml --log /tmp/adu.json`. Session 08 wraps `b2p.compiler.assemble.compile_bill` in a job; the compile log already has the Compile-screen steps, counts, model and elapsed time; errors are `IngestError` / `ProviderError` / `JobError` codes. `rules/livelocal.yaml` is runnable only after the user review (Task 6.3); a builder applies the answers from `rules/livelocal-review.md`, bumps to 1.0.0, adds the runnable tests.

BLOCKED: rules/livelocal.yaml waits for user review (7 questions in rules/livelocal-review.md); compiler done and merged, Session 08 can start.
