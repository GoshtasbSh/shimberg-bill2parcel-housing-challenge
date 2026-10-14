# Session 07 report: compiler

Date 2026-10-03 to 2026-10-05. Lead: Claude Code session, orchestrate only. Branch `s07-compiler` (worktree `~/code/bill2parcel-s07`), 46 commits on top of main incl. merge of main (Session 02) `c839ee8`. Wave 2 (parallel with S02). Builders and checkers = fresh subagents in 4 workflows; lead wrote no product code (lead did the merge conflict resolution in `cli.py`, `pyproject.toml`, `uv.lock`).

## DONE

Bill -> draft rules file. Model proposes, verifier checks, human approves. Nothing auto-approved.

- `engine/b2p/compiler/ingest.py` (510 lines): pasted text, HTML (struck `<s>/<strike>/<del>` dropped, `<u>/<ins>` kept), URL ingest (https only; hosts `www.flsenate.gov`, `flsenate.gov`, `www.leg.state.fl.us`, `leg.state.fl.us`; no port, no userinfo; redirects re-checked), 20 MB cap, format detection, metadata (title, bill number, session year, status, version, effective and sunset dates, scope guess, amended sections). Errors `IngestError(code)`: unreadable, too_large, too_many_pages, ocr_unavailable, url_not_allowed, fetch_failed, empty; screen maps them to "Paste text instead".
- `engine/b2p/compiler/pdf.py` (204): pypdf text, 400-page cap, per-page and 60 s budgets, OCR fallback `pdftoppm` + `tesseract` via `subprocess.run([...], shell=False)` with timeouts, 50-page OCR cap, pixel cap; bill PDF that amends law -> warning `struck_text_undetectable`.
- `engine/b2p/compiler/split.py` (457): clause splitter for Florida Statutes pages and line-numbered bill text (House and Senate layouts, renumbered marker runs, created / amended / added-to sections); clause ids keep printed markers (`166.04151(7)(a)1.`, `Section 1, 163.9901(2)(a)`); statute fetch with cache (`B2P_DATA_DIR/statutes`), offline from cache in tests.
- `engine/b2p/compiler/provider.py` (356): OpenAI-compatible chat via `urllib.request` (since 2026-10-13 UF NaviGator only, see NAVIGATOR-ONLY); config from `B2P_LLM_BASE_URL`, `B2P_LLM_API_KEY`, `B2P_LLM_MODEL`; key never in logs, repr, errors, recordings; no redirects, read deadline, size caps; fake provider replays recordings keyed by sha256 (prompt version + clause id + clause text); `--record` for real runs.
- `engine/b2p/compiler/extract.py` (317): versioned prompt `extract-v1` (drafted by voltagent prompt-engineer, pinned by hash test): extract only, verbatim quotes incl. curly quotes, never invent numbers, kinds parameter/exemption/principle/scope/date, threshold flag, registry fields with exact units; hostile answer parsing.
- `engine/b2p/compiler/verify.py` (432): quote must be substring of clause after whitespace collapse, else rejected `quote_not_found`; value not grounded in quote -> `value_not_in_quote`, confidence capped 0.5 (citation markers, section numbers, "one" pronoun ignored); unknown field kept + `not_consumed_by_engine`; wrong type / unit / NaN rejected; principle with null value needs `lookup_table`; gold loading and evaluation (per-field precision, recall, citation accuracy, rejected hallucinations).
- `engine/b2p/compiler/assemble.py` (496): `compile_bill`, draft `RulesFile` (scope + threshold rules first with REVIEW FIRST, exemptions as rules, all pending, rejected kept with `note: rejected: <codes>`), compile log in Compile-screen shape (split, resolve statute, extract, attach quotes, score, flag; counts, model, elapsed), `value_conflict` warnings, atomic write (temp + rename only on success).
- `engine/b2p/cli.py`: `b2p compile <input...> --provider fake|openai (renamed `navigator` on 2026-10-13) [--recordings DIR] [--record DIR] [--subsection N] [--dump-requests DIR] --out --log [--force]`; `b2p compile-eval <gold> <draft> --log`. Keeps S02 `b2p data ...` commands after merge (645 lines).
- `engine/b2p/rules.py`: ruling R3, one change: approved principle rule with null value + `lookup_table` does not block runnable.
- `engine/b2p/compiler/__init__.py`; dependency `pypdf>=6.19`.
- Fixtures `engine/tests/fixtures/compiler/`: statutes 166.04151 and 125.01055 (2026 flsenate HTML + text), bills HB 1389 (2026) enrolled PDF, SB 1730 (2025) enrolled PDF + HTML, SB 962 (2026) filed PDF, 7 synthetic bills (5 benchmarks, contradiction, hallucination), synthetic struck HTML, scanned, broken, empty; gold for 7 synthetic + Live Local (119 rules, independent labeler before any model output) + spot-check list; 108 recordings (104 Claude subagent recordings plus 4 hand-planted; corrected in the 2026-10-11 recheck, was "123"); `SOURCES.md` (URL, date, sha256, hand counts).
- Rules: `rules/livelocal.yaml` (draft 0.x; 0.1.x had 102 rules all pending: 63 parameter, 16 exemption, 12 principle, 6 scope, 5 date; 0.2.0 of 2026-10-13 (UF NaviGator llama-3.3-70b-instruct, history) had 108 rules, 82 pending and 26 rejected; 0.3.0 of 2026-10-13 (UF NaviGator gemma-4-31b-it, committed) has 95 rules, 91 pending and 4 rejected by the verifier: 42 parameter, 20 scope, 19 exemption, 9 principle, 5 date; source "SB 102 (2023) as amended through HB 1389 (2026)", enacted, state ["12"]), `rules/livelocal-review.md` (review sheet, 9 questions; questions 8 and 9 added in the 2026-10-11 re-check), `rules/livelocal-max-density.yaml` (10 verified Alachua rows, coverage "10 of 478").
- Tests: 25 `engine/tests/test_compiler_*.py` + `test_livelocal.py` (5,387 lines).
- Local only (gitignored): decisions file, implementation plan with lead rulings R2 to R7.

Live Local chain verified on flsenate.gov and the 2026 chapter report: SB 102 ch. 2023-17; SB 328 ch. 2024-188; SB 1730 ch. 2025-172; SB 104 ch. 2026-14 (reviser); SB 962 ch. 2026-163; HB 1389 ch. 2026-179 (eff 2026-07-01). HB 1389 is real; master plan section 8 "fixture name" superseded.

## NOT DONE

- Task 6.3: user review of `rules/livelocal.yaml`. Since 2026-10-13: 95 rules (91 pending, 4 rejected by the verifier), `b2p validate` -> `OK rules livelocal 0.3.0 hash 5eac4d0c571f` (UF NaviGator gemma-4-31b-it recompile; 0.2.0 hash 7d82bf4f78c6 was the llama-3.3-70b-instruct draft; earlier 0.1.1 hash 4078d579f821 and 0.1.0 hash fd60e08ddc12 came from the Claude subagent recordings), `runnable: no`. By design (decision 7): no agent approves legal rules. 9 questions in `rules/livelocal-review.md`. After the user answers, a builder applies exactly the answers, version 1.0.0, runnable tests.
- Gold spot-check by user (`gold/livelocal-spotcheck.md`, 10 items) not done; gold labeled "agent-labeled", not yet "user spot-checked".
- Real provider never exercised in the 2026-10-05 session: no `.env` filled. Stub-server tests only. The NUMBERS table below = fake provider replaying Claude subagent recordings, not NaviGator (history; superseded on 2026-10-13 by NAVIGATOR-ONLY).
- 0.9 precision target on synthetic bills missed (0.579 summed). Causes below. Not tuned by editing recordings or gold.
- Lookup tables `livelocal-max-far`, `livelocal-max-height`, `adjacent-building-height`, `tallest-adjacent-building` do not exist; only `livelocal-max-density` (Alachua only, 10 of 478). Not invented.
- No real bill HTML with struck markup exists on flsenate.gov for HB 1389 (PDF only); strike handling tested on synthetic HTML + SB 1730 (2025) HTML.
- `/graphify --update` for docs (LLM pass) not run; code graph updated and merged into mirror.
- File sizes over the about-300 rule (R7 accepted). Superseded 2026-10-09 by the user rule "performance over simplicity": no size-driven trimming.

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

History (superseded 2026-10-13, see NAVIGATOR-ONLY for the current numbers): compiler accuracy, fake provider replaying Claude subagent (claude-opus-5-5) recordings, prompt `extract-v1`, no real endpoint (independent session evaluator re-ran 2026-10-05, same numbers):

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
- Live Local draft flags of the committed draft (0.3.0, UF NaviGator gemma-4-31b-it, 2026-10-13 compile log): review_first 28, value_not_in_quote 8, short_quote 17, not_consumed_by_engine 38, 4 rejected (wrong_unit 4, wrong_type 1), 0 quotes not found; value conflicts approval_by_right, sunset_date (2030-07-01, 2033-10-01), height_max_stories, transit_oriented_development, land_use; threshold conflict transit_distance_m. The 0.2.0 llama draft (history): review_first 42, value_not_in_quote 11, short_quote 13, not_consumed_by_engine 50, 26 rejected (quote_not_found 13, wrong_unit 9, wrong_type 7, a rule can carry two codes); value conflicts zoning_classes, sunset_date (2023-07-01, 2030-07-01, 2033-10-01), effective_date; threshold conflicts height_max_stories, transit_distance_m, distance_to_military_installation_m. Earlier Claude-recording draft (0.1.1, history): review_first 31, value_not_in_quote 0 (was 8 before the 2026-10-11 verifier fix C1), short_quote 2, not_consumed_by_engine 77.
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
- [x] No fixture number without label: synthetic bills say "SYNTHETIC TEST BILL (not a real Florida bill)"; 750 sqft in contradiction bill labeled invented; recordings labeled "Claude subagent ... recording, not a NaviGator answer" (since 2026-10-13 replaced by recordings labeled "UF NaviGator llama-3.3-70b-instruct (api.ai.it.ufl.edu), prompt extract-v2"); every lookup row has URL + quote.
- [x] No dataset committed (guard pass; largest file scanned-page.pdf 788 KB; `git ls-files .env` empty).
- [x] CI on main d250806: ci success https://github.com/GoshtasbSh/bill2parcel/actions/runs/37266282421 ; sbom success (run 37266282432); dependency graph updates success; CodeQL skipped while repo private (same as S00 to S02). Dependabot on.
- [x] Graph updated (`graphify update .`, merged into `docs/graph/graph.json` in both checkouts).
- [x] Report written.

Session How to evaluate (independent evaluator, clean shell, 2026-10-05):

1. [x] Compile fake provider on each synthetic bill + Live Local, compile-eval table recorded (above).
2. [x] Planted contradiction: r001 600 and r002 750 both pending, `value_conflict` warning, `runnable: no`, no code path writes approved.
3. [x] Dead endpoint: clear message, exit 1, only failed log, no draft, no temp file; SENTINEL key absent from all outputs.
4. [x] Security read: PDF size/page/time limits; URL only the 4 Florida hosts, redirects re-checked; subprocess list args, `shell=False`; no eval/exec/os.system. Probes `http://`, `evil.com`, `www.flsenate.gov.evil.com`, `:8443`, `user@`, `flsenate.gov@evil.com` all `url_not_allowed`. broken.pdf -> "Paste text instead"; OCR hidden -> `ocr_unavailable`.
5. [x] All 102 quotes verbatim in fixture; 5 random (r036, r070, r038, r052, r020, ids of the 0.1.x draft) found on live flsenate 2026 pages.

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
4. Sunset 2033-10-01 from (p); r032 and r065 (2030-07-01 subparagraph sunset; 0.3.0 ids; r031 and r059 in 0.2.0, r034 and r072 in 0.1.x) edit or reject.
5. Tick 10 gold spot-check items.
6. One field name per city/county twin pair (600 ft parking distance, 20 percent land share).
7. Rename `mixed_use_residential_sqft_min` -> `mixed_use_min_residential_share` 0.65 ratio; shares as ratios.
Also open from S00: CI fake-secret test, registration (closes 2026-10-07 09:00 ET), public flip. Real-model compile: done 2026-10-13 with UF NaviGator (`b2p compile ... --provider navigator --record ...`).

## RE-CHECK 2026-10-11 (after Sessions 00 to 06 merged)

Branch `s07-recheck` from main 4139e73. 6 parallel auditors (deliverables, integration, correctness, facts, performance, security), 2 independent refuters per candidate (real only if both reproduced), fix builders with failing tests first, 3 bounded re-review rounds (stop when no real bug confirmed; round 3 found only R3-1, fixed by a builder after the workflow hit the usage limit). 53 agents.

Verified unchanged and correct: every NUMBERS row reproduces exactly; live flsenate 2026 pages for 166.04151 and 125.01055 equal the fixtures; all 102 Live Local quotes found in live text; hand clause counts match (38 + 38 = 76); facts auditor found no wrong figure; no later session changed `fields.py`, `rules.py` R3 exception or compiler code.

Real bugs fixed (each reproduced by 2 refuters):
- K1 Task 6.5 (never done): `make compiler-eval` -> `b2p compiler-accuracy` writes `evidence/compiler-accuracy.json` (8 gold sets, fake provider, hashes of gold, recordings, sources, prompt); `calibrate` fills `compiler_accuracy` from it, hash-checked, stale -> null with reason. Byte-reproducible (md5 b389ce47... before and after rebuild). Totals all inputs: gold 132, matched 43, citation accuracy 1.0 (043ead2).
- K2 run.json commit test failed inside a git worktree (`.git` is a file); test only (a5f454f).
- C1 verifier read fraction words and date parts as numbers: "within one-quarter mile" let a wrong value 1 pass while the correct 0.25 was flagged; dates and fractions now read whole (3505805).
- C2 splitter dropped wrapped "February 1." from SB 1730 (10)(b) as a marker (9272aa9).
- C3 Senate committee substitutes: bill number lost CS, version/status read filed, no session year (5d20683).
- SEC-1 nested form XObjects in a 422 KB one-page PDF ran 334 s past the 60 s budget; now refused at 60.3 s (4b8b5d0).
- PERF-1, PERF-2, PERF-3 compile/eval paid ~1 s importing scipy/pyarrow and used pure-Python YAML: lazy imports, libyaml with the same guards (8ec4213, b788e52, 67ee7df). Live Local compile 1.542 s -> 0.159 s best (CLI); compile-eval 1.653 s -> 0.138 s; outputs byte-identical.
- R1-1 (Session 04 code) `b2p reproduce` could report a false mismatch: duplicate empty string in the causing_rules dictionary made pyarrow write 4 uninitialized bytes (47c87da).
- R1-OCR-TMP OCR failed when TMPDIR unset on macOS (2b0a446).
- R1-REC-COUNT report said 123 recordings; real 108 (104 Claude subagent + 4 hand-planted) (da6f4ab).
- R2-2 flsenate.gov now serves a 376-byte JavaScript cookie check page; URL ingest honors its cookie once, else `fetch_failed` naming the check (f496dd8).
- R3-1 committed Live Local draft and review sheet stale after C1: 8 false `value_not_in_quote` flags (0.1.x ids r011, r026, r012, r027, r013, r028, r048, r083, all distances written as fractions); regenerated as fresh compile plus documented hand edits, still all pending, 0.1.1 hash 4078d579f821; 5 now-grounded distances join provisional scope thresholds (b3e6f10). Lead check: every rule field equals a fresh compile except lookup_table renames.

Refuted (not real per bounded-review rule): S07R-INT-1 height floor mapped to `height_max_stories` (rules are pending, so no output yet); added to the review sheet as question 8 because approving as drafted would lower heights (approved-copy Alachua run: mixed 6 -> 3 stories on 5,950 parcels, industrial 5 -> 3 on 1,663). Question 9 added for "more than 3 acres" (strict).

Integration finding K3 (for NEXT, not a Session 07 defect): only 7 of 66 Live Local fields are in the registry; the engine never reads `lookup_table` (density, FAR, height lookups ignored) nor `affordability_share`/`affordability_term_years`/rule-level `sunset_date`. An approved copy runs (3.5 s Alachua, 0 feasible) but is not yet Live Local.

Low notes (logged, no round triggered; 21): Senate PDF struck units can duplicate clause ids; catchline intro missing from parent context; noisy dropped_bill_lines warning on CS PDFs; OCR PNG at 300 dpi dominates pdftoppm time; a key placed inside B2P_LLM_BASE_URL host is echoed; no cap on clause or amended-section count (1.5 MB bill -> 10,000 fetches and calls); recording key and accuracy staleness hash do not cover the system prompt text or compiler code (prompt version only); default statute cache path is CWD-relative; synthetic bills lack sha256 in SOURCES.md; "one-third party" read as 1/3; accuracy label says Claude subagent although 4 of 108 recordings are hand-planted.

Gate (HEAD b3e6f10 plus review-sheet questions): `make test` rc 0, 4 m 22 s: pytest 2356 passed, vitest 128 passed, Playwright 32 passed 22 skipped. `make lint` rc 0: ruff clean, 238 files formatted, mypy 43 files no issues, tsc clean. CI on main 81e2f65: ci success (run 38476008785), sbom success (run 38476008797), CodeQL skipped while private. Graph mirror 10,065 -> 12,003 nodes.

Real NaviGator trial (2026-10-13, first real-provider run; endpoint host api.ai.it.ufl.edu, key never in any output: 0 of the output files contain it). Six synthetic bills with gold (13 gold rules), one run per model, sample (small n, synthetic bills only, not Live Local):

| Model | proposed | matched | precision | recall | wall time |
|---|---|---|---|---|---|
| llama-3.3-70b-instruct | 12 | 11 | 0.917 | 0.846 | 45 s |
| gemma-4-31b-it | 18 | 12 | 0.667 | 0.923 | 30 s |
| gpt-oss-120b | 14 | 7 | 0.500 | 0.538 | 87 s |
| nemotron-3-super-120b-a12b | 11 (2 bills no_rules) | 5 | 0.455 | 0.556 | 65 s |

`.env` set to `llama-3.3-70b-instruct` (only model at or above the 0.9 precision target on this sample). This trial sent no response_format (replies came in a ```json fence). Live Local was then compiled with it: see NAVIGATOR-ONLY.

## NAVIGATOR-ONLY (2026-10-13)

User decision 2026-10-13: "only use the UF NaviGator; every thing that uses an LLM must completely use the UF NaviGator in the best way." Builder change on main, failing tests first (`engine/tests/test_compiler_navigator.py`, 35 tests).

What changed:
- Enforced endpoint: `provider.check_base_url` (used by `load_config` and the provider) refuses any base URL whose scheme is not https, whose host is not exactly `NAVIGATOR_HOST = "api.ai.it.ufl.edu"` or whose port is not the default, with `ProviderError` "base url refused for <host>: only UF NaviGator (https://api.ai.it.ufl.edu/v1) is allowed by project decision". Loopback http is no longer allowed; stub-server tests reach their local server through a test-only `Loopback` https handler (`engine/tests/conftest.py`) with the NaviGator url.
- Rename: `openai_provider` -> `navigator_provider`; CLI `--provider fake|navigator` (clean rename, no alias; `--provider openai` exits 2), `--record` needs `--provider navigator`; recordings say `produced_by` "UF NaviGator <model> (api.ai.it.ufl.edu), prompt extract-v2".
- Request: `response_format` json_schema `bill2parcel_rules` built in `extract.py` from the answer shape `parse_answer` reads (one object, key `rules`, rule objects with the 10 prompt keys all required in the prompt's order, kind enum of the five kinds, `field` free text so a new field is kept and flagged `not_consumed_by_engine`; extra keys not asked for, since the parser ignores them). Temperature 0. Fence-tolerant parser kept as fallback. If NaviGator answers a json_schema request with a 4xx whose body names response_format, the call is retried once with `{"type": "json_object"}` and later calls ask for json_object directly; each mode used is counted in the compile log (`json_modes`) and printed (`json mode: ...`), and each recording names its `json_mode`. No max_tokens: no answer was cut (0 of 104 recordings has `answer_error`). Timeouts, size caps and the key checks are unchanged.
- Recording key: sha256 of prompt version, clause id, clause text and the sha256 of the system prompt, the user message and the canonical response_format JSON (closes low note S07R-INT-2; the user message hash is included too because it holds the parent context the model saw). `PROMPT_VERSION = "extract-v2"`: prompt text unchanged (pinned hash equals extract-v1's), response format pinned by a second hash test. Request building for the 76 Live Local clauses: 0.32 ms before, 1.96 ms with the first version, 0.47 ms after caching the two fixed hashes and precomputing the canonical JSON (best of 50); the remaining 0.15 ms is the user message hash.
- Recordings: the 104 Claude subagent recordings were deleted; the 4 hand-planted hallucination recordings stay (label "hand-planted test recording (hallucination ...)", re-keyed to extract-v2, answers unchanged). 104 new recordings from UF NaviGator llama-3.3-70b-instruct, recorded_on 2026-10-13, all in json_schema mode, 0 contain the key; replaced the same day by gemma-4-31b-it recordings (see Model choice below).
- Gold labels: the answer keys in `gold/` were written by Claude subagents before any model output; they are reference labels for grading, not product LLM use, so they stay (using NaviGator to label its own answer key would grade NaviGator by itself).

History (llama-3.3-70b-instruct, draft 0.2.0, replaced the same day): compile wall times (2026-10-13, `--provider navigator --record`, json mode json_schema on every clause):

| Input | clauses | json mode | wall time |
|---|---|---|---|
| synthetic-adu | 5 | json_schema 5 | 12.7 s |
| synthetic-missing-middle | 5 | json_schema 5 | 9.3 s |
| synthetic-transit | 4 | json_schema 4 | 14.2 s |
| synthetic-parking | 4 | json_schema 4 | 8.5 s |
| synthetic-fees | 5 | json_schema 5 | 11.2 s |
| synthetic-contradiction | 5 | json_schema 5 | 9.8 s |
| Live Local (166.04151(7) + 125.01055(7)) | 76 | json_schema 76 | 370.1 s |

History (llama-3.3-70b-instruct): compiler accuracy, fake provider replaying UF NaviGator llama-3.3-70b-instruct recordings, prompt extract-v2:

| Input | proposed | gold | matched | precision | recall | citation accuracy | rejected hallucinations |
|---|---|---|---|---|---|---|---|
| synthetic-adu | 3 | 3 | 2 | 0.667 | 0.667 | 1.000 | 0 |
| synthetic-missing-middle | 2 | 2 | 2 | 1.000 | 1.000 | 1.000 | 0 |
| synthetic-transit | 3 | 3 | 3 | 1.000 | 1.000 | 1.000 | 0 |
| synthetic-parking | 1 | 1 | 1 | 1.000 | 1.000 | 1.000 | 0 |
| synthetic-fees | 1 | 2 | 1 | 1.000 | 0.500 | 1.000 | 1 |
| synthetic-contradiction | 2 | 2 | 2 | 1.000 | 1.000 | 1.000 | 0 |
| synthetic-hallucination (hand-planted) | 0 | 0 | 0 | n/a | n/a | n/a | 1 |
| Live Local (76 clauses) | 82 | 119 | 14 | 0.171 | 0.118 | 1.000 | 13 |

- Synthetic summed (7 inputs, 6 with gold rules): 12 proposed, 13 gold, 11 matched, P 0.917, R 0.846 (same as the first trial without response_format); 0.9 precision target met on this small synthetic sample. All inputs: 94 proposed, 132 gold, 25 matched, P 0.266, R 0.189, citation accuracy 1.0, 15 rejected hallucinations.
- Live Local: P 0.171, R 0.118 (Claude recordings, history: P 0.314, R 0.269). 108 proposals, 26 rejected by the verifier (quote_not_found 13, wrong_unit 9, wrong_type 7; a rule can carry two codes), 82 pending. Why low (read of the draft, not tuned): the model often shortens or paraphrases quotes ("the highest currently allowed density", not a passage of the clause), so both density principle rules, the four (d)1. and (d)3. height principle rules and the county FAR principle were rejected (`quote_not_found`); it converts miles to meters (`transit_distance_m` 1609.34 for "within 1 mile", flagged `value_not_in_quote`); field names differ from the gold more often. Every one of these is visible on the review sheet; nothing was approved.
- Draft `rules/livelocal.yaml` 0.2.0 (history, replaced by 0.3.0) = this compile plus the documented hand edits (header, source block bill_number "SB 102 (2023) as amended through HB 1389 (2026)", status enacted, sunset_date null; changelog keeps 0.1.0 and 0.1.1 and adds 0.2.0; lookup names `livelocal-max-density` (both density principle rules), `livelocal-max-height`, `livelocal-max-far`). `b2p validate` -> `OK rules livelocal 0.2.0 hash 7d82bf4f78c6`, `runnable: no`. No rule approved or edited, reviewer null on every rule; the 26 verifier rejections stay with `note: rejected: <codes>` (the Live Local tests now check quotes and principle fields on the kept rules and that every rejection names its codes).
- `rules/livelocal-review.md` regenerated from the draft and the compile log (all tables, warnings, counts); the 9 questions kept with every rule id re-mapped to the 0.2.0 ids (history; now 0.3.0 ids, below) (question 6: the old 600-foot and 20 percent pairs no longer apply as asked, said so in the question, and the new twin name pairs listed). `docs/defaults-review.md` section 17 ids updated.
- Gate of the llama change (commit 184f8f5): `uv run ruff check .` All checks passed; `uv run ruff format --check .` 239 files already formatted; `uv run mypy engine api` Success: no issues found in 43 source files; `make test` rc 0, 413 s wall: pytest 2395 passed, vitest 128 passed (7 files), Playwright 32 passed 22 skipped.

### Model choice: gemma-4-31b-it (2026-10-13)

Lead comparison, one run per model, 2026-10-13, all prompt extract-v2 with the json_schema response format, on Live Local subsection (7) of both sections (76 clauses) and the six synthetic bills with gold (13 gold rules):

| Model | Live Local P | Live Local R | Live Local rejected | Live Local wall time | synthetic P | synthetic R |
|---|---|---|---|---|---|---|
| gemma-4-31b-it | 0.176 | 0.135 | 4 (0 quote_not_found, 4 wrong_unit, 1 wrong_type) | 244 s | 0.722 (18/13/13) | 1.000 |
| llama-3.3-70b-instruct | 0.171 | 0.118 | 26 (13 quote_not_found) | 370 s | 0.917 | 0.846 |
| gpt-oss-120b | 0.112 | 0.135 | not reported | not reported | not run | not run |
| mistral-small-3.1 | 0.154 | 0.151 | 35 rejected hallucinations | not reported | not run | not run |
| nemotron-3-super-120b-a12b | timed out (60 s per call) halfway | | | | | |

Choice: gemma-4-31b-it (`.env` B2P_LLM_MODEL=gemma-4-31b-it). Quote fidelity and recall matter most because a human reviews every rule: gemma had no quote_not_found rejection on Live Local, Live Local recall 0.135 (tied with gpt-oss-120b, whose precision was 0.112; below mistral-small-3.1 at 0.151, which had 35 rejected hallucinations), synthetic recall 1.000, and it ran faster (244 s against 370 s). Its lower synthetic precision (extra rules) costs the reviewer a reject, not a missed rule. The llama recordings and draft above are kept as history.

Recordings: the 104 llama recordings were replaced by 104 gemma-4-31b-it recordings recorded live by the lead on 2026-10-13 (produced_by "UF NaviGator gemma-4-31b-it (api.ai.it.ufl.edu), prompt extract-v2", recorded_on 2026-10-13, json_mode json_schema on all 104, 0 answer_error). Before copying, every file was checked: its name and request_sha256 equal the current `recording_key` of its clause, prompt extract-v2, all required fields present, 0 contain the key. The 4 hand-planted hallucination recordings stay.

Gemma compile wall times (lead's live run, json mode json_schema on every clause): synthetic-adu 5.3 s, missing-middle 2.4 s, transit 3.2 s, parking 1.9 s, fees 6.5 s, contradiction 4.9 s; Live Local 243.1 s (76 clauses).

Compiler accuracy, fake provider replaying UF NaviGator gemma-4-31b-it recordings, prompt extract-v2 (`make compiler-eval`, `evidence/compiler-accuracy.json`):

| Input | proposed | gold | matched | precision | recall | citation accuracy | rejected hallucinations |
|---|---|---|---|---|---|---|---|
| synthetic-adu | 6 | 3 | 3 | 0.500 | 1.000 | 1.000 | 0 |
| synthetic-missing-middle | 4 | 2 | 2 | 0.500 | 1.000 | 1.000 | 0 |
| synthetic-transit | 3 | 3 | 3 | 1.000 | 1.000 | 1.000 | 0 |
| synthetic-parking | 1 | 1 | 1 | 1.000 | 1.000 | 1.000 | 0 |
| synthetic-fees | 2 | 2 | 2 | 1.000 | 1.000 | 1.000 | 0 |
| synthetic-contradiction | 2 | 2 | 2 | 1.000 | 1.000 | 1.000 | 0 |
| synthetic-hallucination (hand-planted) | 0 | 0 | 0 | n/a | n/a | n/a | 1 |
| Live Local (76 clauses) | 91 | 119 | 16 | 0.176 | 0.134 | 1.000 | 0 |

- Synthetic summed: 18 proposed, 13 gold, 13 matched, P 0.722, R 1.000, 1 rejected hallucination (the planted one). All inputs: 109 proposed, 132 gold, 29 matched, P 0.266, R 0.220, citation accuracy 1.0, 1 rejected hallucination.
- Live Local: P 0.1758, R 0.1345 (the lead's comparison rounds R to 0.135). 95 proposals, 0 quotes not found, 4 rejected (r092 wrong_type and wrong_unit, r093, r094, r095 wrong_unit), 91 pending. Still low against the gold mostly because field names differ from the gold labels (38 `not_consumed_by_engine`) and the model converts miles to meters (8 `value_not_in_quote`). Nothing was approved.
- Committed draft `rules/livelocal.yaml` 0.3.0 = this compile plus the documented hand edits (header, source block bill_number "SB 102 (2023) as amended through HB 1389 (2026)", status enacted, sunset_date null; changelog keeps 0.1.0, 0.1.1 and 0.2.0 and adds 0.3.0 "recompiled with UF NaviGator gemma-4-31b-it, chosen over llama-3.3-70b-instruct after a Live Local model comparison"; every lookup name gets the livelocal- prefix, so the density principle rules r033 and r066 name `livelocal-max-density`). The model also gave the city (d)2. height principle r037 `livelocal-max-density` (review question 3). `b2p validate` -> `OK rules livelocal 0.3.0 hash 5eac4d0c571f`, `runnable: no`. Reviewer null on every rule; the 4 verifier rejections stay with their codes.
- `rules/livelocal-review.md` regenerated (all tables, warnings, counts) with the 9 questions re-mapped to 0.3.0 ids: Q2 r040; Q3 r033, r066 (density), r034, r067 (FAR), r035, r042, r068, r075, r070 (height), r073, r092, and r037 (height rule naming the density table); Q4 r060, r091 ((p)), r032, r065 ((a)2.), r057 (2026 date stored as effective_date); Q6 r008/r095 (600 feet), r010/r025 (20 percent), r004/r078, r013/r027, r009 and r021 to r023, and `exempt_critical_state_concern` reused for (o)3. to (o)6. (r054 to r056, r058, r086 to r089); Q7 r030, r063 (the share-unit part no longer applies: every share is already a ratio); Q8 r036, r069, r038, r071, r043, r076 (3 stories), r039, r072 (10 stories); Q9 no longer applies (no rule stores "more than 3 acres"; the question asks whether to add one). `docs/defaults-review.md` section 17 ids updated and old ids labeled by version.
- Gate (gemma change): `uv run ruff check .` All checks passed; `uv run ruff format --check .` 239 files already formatted; `uv run mypy engine api` Success: no issues found in 43 source files; `make test` rc 0, 328 s wall: pytest 2395 passed, vitest 128 passed (7 files), Playwright 32 passed 22 skipped.

## QUESTIONS FOR HOUSING-POLICY EXPERTS

Added 2026-10-13. Full text with statute quotes, current values and effects: `docs/defaults-review.md` section 17 (answer lines `17.<n>: <answer> | source | name | date` in section 14). Answers become approve / edit / reject decisions in `rules/livelocal-review.md` or rows in `rules/livelocal-max-density.yaml`; no code change.

1. Unincorporated Alachua County highest density: 24 du/ac (High Density Residential, Policy 1.3.10) or 48 du/ac (TOD Village Center, Policy 1.7.5.2)? Is the Village Center maximum a base allowance or a bonus the statute excludes?
2. Should any Alachua density row use its July 1, 2023 value (not checked) because it was higher than today's?
3. Gainesville: is the adopted plan (Urban Core 150 du/ac) still in force, or the ImagineGNV plan (draft April 2026)?
4. Hawthorne: is 20 du/ac (RMF-2) the highest, given downtown commercial allows apartments with no stated density?
5. Floor area ratio (150 percent of the highest allowed): which code tables give each Alachua jurisdiction's highest FAR, and should the model apply FAR when density and height already bind?
6. Is "three stories, whichever is higher" in (d)1. a height floor (draft stores it as a cap, which would lower Alachua heights: mixed use 6 -> 3 stories on 5,950 parcels, industrial 5 -> 3 on 1,663)?
7. "Highest ... height ... within 1 mile": highest zoning allowance within 1 mile, or tallest building actually built? Which Alachua data source?
8. Optional city height limit next to 25+ contiguous single-family homes ((d)2., "may"): assume cities use it or not?
9. Does the 10-foot story rule apply to every story under (d)2. or only the case in the sentence before it (county section has no such sentence)?
10. Affordability (40 percent of units, 30 years, s. 420.0004): which income band for the pro forma, and use the FHFC Alachua rent limits layer for those units?
11. Religious land "more than 3 acres": confirm exactly 3 acres is not eligible.
12. Planned unit developments: how to decide which part is "permitted for commercial, industrial, or mixed use" when zoning only says PUD?
13. Dates: stop applying (a)2. after its July 1, 2030 expiry and treat the rest of subsection (7) (expires October 1, 2033) as in force for the whole 2026 to 2031 horizon?

Questions only for the project lead (software and data naming, not policy) stay in `rules/livelocal-review.md`: field names for city/county twin rules (Q6), residential share field and ratio units (Q7), placeholder lookup tables and the rejected principle rules (Q3), and the 10 gold spot-check ticks (Q5). Every rule id there is an id of the 0.3.0 NaviGator gemma-4-31b-it draft (ids of 0.1.x and 0.2.0 are labeled by version where cited).

## NEXT

Session 08 (API and jobs). Main = this branch merged. Entry: `cd ~/code/bill2parcel && git pull && make setup && make test` (Node 22: make picks an nvm-installed Node 22 itself since Session 03; `nvm use 22` is no longer needed). Offline: `uv run b2p compile engine/tests/fixtures/compiler/bills/synthetic-adu.txt --provider fake --recordings engine/tests/fixtures/compiler/recordings/synthetic-adu --out /tmp/adu.yaml --log /tmp/adu.json`. Session 08 wraps `b2p.compiler.assemble.compile_bill` in a job; the compile log already has the Compile-screen steps, counts, model and elapsed time; errors are `IngestError` / `ProviderError` / `JobError` codes. `rules/livelocal.yaml` is runnable only after the user review (Task 6.3); a builder applies the answers from `rules/livelocal-review.md`, bumps to 1.0.0, adds the runnable tests. Engine work for real Live Local output (K3): read `lookup_table` principle rules (density from `rules/livelocal-max-density.yaml`), add `height_min_stories` and affordability consumption. `make calibrate` now fills `compiler_accuracy` from `evidence/compiler-accuracy.json` (`make compiler-eval` rebuilds it).

BLOCKED: rules/livelocal.yaml (0.3.0, UF NaviGator gemma-4-31b-it) waits for user review (9 questions in rules/livelocal-review.md); compiler done, re-checked 2026-10-11, NaviGator only since 2026-10-13, Session 08 can start.
