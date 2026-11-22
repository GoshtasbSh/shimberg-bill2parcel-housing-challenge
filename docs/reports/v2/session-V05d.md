# Session V05d report

Session V05d finish V05c WP3 (A1-2 CLI provider choice and honesty rows) and fix 5 gate security LOWs from gate 2026-11-14. Branch v3/V05d from local main 27e60c2. Caveman style (STATUS Decisions "Caveman style").

## DONE

WP1 CLI and honesty (builder voltagent-dev-exp:cli-developer, checker Reality Checker: PASS 8/8).
- `b2p compile --provider navigator|anthropic|openai-compatible|local|none|fake`.
  - navigator: old path unchanged (B2P_LLM_* env or .env in cwd, team's own NaviGator use).
  - anthropic: https://api.anthropic.com/v1, `--model` required.
  - openai-compatible: `--base-url` (default https://api.openai.com/v1), allowlist check, `--model` required.
  - local: B2P_LOCAL_MODE=1 + loopback `--base-url`, `--model` required, key optional.
  - User key for anthropic/openai-compatible/local: only env var B2P_USER_LLM_KEY or `--key-prompt` (getpass, no echo). Both named in --help. Never from .env or any file; load_config never called on these paths.
  - none: exit 3, one line pointing to docs/hand-written-rules.md. No provider built, no key read, no env file read, zero provider calls (mirrors API `no_model`).
  - `--record` for navigator/anthropic/openai-compatible/local; `--recordings` fake only. Record label = host label from llm_hosts.yaml, "local model" for loopback.
- Compiler test score per provider+model: `compiler_score(host, model)` (evaluation.py, exported in b2p.public). Totals only for the recorded target (api.ai.it.ufl.edu, gemma-4-31b-it); else "not measured for this model". Compile prints one score line. evidence/compiler-accuracy.json bytes unchanged.
- README "Disclosure of AI and external services" rewritten: provider choice, key handling (CLI env var/prompt; API header X-B2P-LLM-Key, memory only), one row per llm_hosts.yaml host with terms URL and opened date, plus local and none. Old claim "no Anthropic or other model endpoint" removed. Test: every allowlisted host needs a README row with terms URL or NOT FOUND.

WP2 security LOWs (builder voltagent-infra:security-engineer, checker AI-Generated Code Security Auditor: PASS 5/5). Each failing test first (27 red), then fix.
- (a) check_base_url: REFUSE, not normalise. Function already enforce one exact spelling (lower-case host, no trailing dot); url string passed on unchanged to urlopen and stored, so one canonical spelling keeps recording keys, logs and allowlist unambiguous. Scheme must be exactly lower-case; port absent or plain ASCII digits, no leading zero; allowlisted hosts only "" or ":443". Refused: `:0443`, `:00443`, `HTTPS://`, `Https://`, empty `:`, loopback `:08080`, `HTTP://`.
- (b) transport.vet_peer and check_url: allow_local now means peer IS loopback (`ok = ip.is_loopback if allow_local else _public(ip)`). Local-mode "localhost" resolving public refused, socket closed, 0 bytes sent. All callers checked (provider.py, download.py, arcgis.py, arcgis_pbf.py, acs_summary.py, geo.py, dor_portal.py, gtfs_licences.py, ingest.py): data callers set local only via is_loopback_url or test servers; none needed old rule.
- (c) Minimum key length: refuse with clear message (redacting 1-3 char strings would shred every log line). MIN_KEY_CHARS = 16 (`estimate`: hosted keys far longer) in provider.py, exported via b2p.public. Used by API header parse (400 `bad_key`, key never echoed), register_secret/request_secret, CLI read_key, and load_config (.env key too, so no short key ever passes unredacted).
- (d) Late loggers: `install_record_redaction` wraps logging.setLogRecordFactory once (chained, no double wrap), redacts msg, args, stack, traceback at record creation; handler filters kept as backup. Cost with no secret about 1.4-2.5 us per record (measured, same as before).
- (e) Record label: WP1 already uses host label; explicit test added (navigator path with B2P_LLM_BASE_URL=https://api.openai.com/v1 names OpenAI).

Files: README.md, api/b2p_api/app.py, api/b2p_api/projects.py, api/tests/test_key_handling.py, engine/b2p/cli.py, engine/b2p/compiler/evaluation.py, engine/b2p/compiler/provider.py, engine/b2p/compiler/user_provider.py (new), engine/b2p/public.py, engine/b2p/transport.py, engine/tests/test_cli_providers_v05d.py (new, 20 tests, 28 cases), engine/tests/test_gate_lows_v05d.py (new, 15 tests), docs/reports/v2/STATUS.md, docs/reports/v2/session-V05d.md. openapi.json/types.ts byte-identical (no regen).

## NOT DONE

- API wiring of compiler_score into Settings/compile response -> V28b (Settings screen session).
- Parcel summaries with chosen provider -> V28b (already CARRYOVER from V05c).
- e2e (`pnpm -C app e2e`) not run: load 23-37, no app/ change. Gate thread runs it.

## BUGS

- None found by either checker. No review round used.
- Pre-existing, not V05d: engine/tests/test_licence_classes.py linear-time tests (test_hostile_long_tokens_are_classified_in_linear_time, test_bug_k_patterns_run_in_linear_time_on_one_megabyte) fail at load 23-37. Same tests fail on a frozen main 27e60c2 copy (5 failed at load 30). Failing params change per run -> timing flake under load.

## BENCH

Budget, declared before any code change (2026-11-14 18:02 EST, load 15.55):
- Case: same as V05c. Two 5-clause gold bills synthetic-adu and synthetic-fees (10 clauses), each `b2p compile --provider fake` against committed recordings (replay, no network).
- Metric (a): process wall of the two `b2p compile` commands. Metric (b): in-process `compile_bill` wall over 200 repeats of both bills.
- Protocol: paired A/B, interleaved, 1 cold pair dropped, 7 warm pairs, median. A = main 27e60c2 (frozen copy by git archive), B = this branch.
- Regression: B median more than 5% slower than A (`estimate`, above expected noise of sub-second case on shared laptop). Regression reverted.
- Load: 1-minute load recorded start and end. Above 4.0 = "not judged, load X". Judged bench is project lead's.
- Expected cost: replay path unchanged; CLI adds argparse choices and one provider dispatch per compile. Redaction changes touch API logging only, not compile.

Result (2026-11-14 ~19:00 EST, Apple M2 laptop, parent 27e60c2; scratch scripts in session scratchpad, not committed; import path asserted per run):
- (b) in-process ms/pass, pairs A/B (first dropped): 6.798/6.524, 6.748/4.965, 5.562/7.155, 4.876/4.730, 4.946/5.945, 6.112/5.400, 4.585/5.138. Median A 5.562, B 5.400 (-2.9%). Load 11.70 start, 9.12 end.
- (a) process wall ms, pairs (first dropped): 564/436, 395/465, 375/326, 403/484, 437/291, 459/279, 376/269. Median A 403, B 326 (-19%, noise). Load 9.95 start, 10.12 end.
- Verdict: not judged, load 9-12 (above 4.0). Neither metric shows B slower. Kept. `make bench` has no compile case (gate note V05c item 6).

## NUMBERS

- All keys fake (canary "sk-canary-..." + uuid4). No live provider call. No .env read.
- Terms pages opened 2026-11-14 (EST) by session lead:
  - Anthropic Commercial Terms of Service, https://www.anthropic.com/legal/commercial-terms, effective 2025-06-17, covers API keys.
  - OpenAI Services Agreement, https://openai.com/policies/services-agreement/, updated 2025-12-01, effective 2026-01-01, covers APIs (opened in browser pane; WebFetch got 403).
  - UF Policy 12-002 Acceptable Use, https://policy.ufl.edu/policy/acceptable-use-policy/ (amended 2026-03-24, requires Policy 1-006 for AI).
  - UF Policy 1-006 Responsible Use of AI, https://policy.ufl.edu/?p=11289 (new 2026-03-24).
  - Standalone NaviGator API terms: NOT FOUND (https://navigator.ai.ufl.edu/ai-services/navigator-ai-chat/ links only the UF Acceptable Use Policy).
- `estimate`: MIN_KEY_CHARS 16; bench regression threshold 5%.
- Tests (real runs, this machine): full pytest `6 failed, 4939 passed, 2 skipped` in 1512 s (load 7-37; 6 = licence timing flakes above). vitest full `3 failed | 743 passed | 28 skipped`; the 2 failing files alone `56 passed`. WP1 checker targeted 875 passed; WP2 checker engine 1359 passed, api 398 passed 1 skipped.
- Record factory cost, no secret: 2.59 us before, 2.51 after (builder); about 1.4 us (checker).

## CHECKS

- STEP 0: V05c MERGED c01bd89; Decisions "V05c merge scope", "V05c A1-b allowlist", "V05c A1-c S08 note", "V05c S08 lead note | SENT" present. PASS.
- A1-2 tests green: canary 0 hits (CLI stdout, stderr, --log, --out, --record dir; API logs, run dirs, recordings, workspace), redirect refused, private IP refused, non-allowlisted host refused, provider none zero calls, 5 LOW tests. PASS.
- NaviGator replay byte for byte: `git diff --stat -- engine/tests/fixtures/compiler evidence` empty; provider/record/navigator/fake/accuracy tests green. PASS.
- `make lint`: exit 0, ends `lint-hex: ok` (after cloning app/node_modules and node_modules from main, as gate does). PASS.
- `make test`: pytest red only on pre-existing licence timing flakes (same on main copy at load); vitest red only on known load-flaky review-page/run-pages (pass alone). e2e not run. Not V05d. PASS with TEAM NOTE.
- Bench: not judged (load), no slowdown seen. PASS (not judged).
- No em dash; new files open with sentences naming V05d. PASS.
- graphify: `graphify update .` run (code graph updated).
- Skills: find-skills step skipped to save tokens (caveman, investigate by grep); used caveman, superpowers:test-driven-development (builders), cc-skill-security-review / api-security-best-practices / secrets-management practices via checker briefs, llm-structured-output not needed (no schema change).

## FOR THE TEAM LEAD

- TEAM NOTE (S08): WP2 (a)-(c) tighten provider validation and key length (provider.py, transport.py, projects.py). Within the V05c note already SENT (allowlist, key never stored or logged), but CLAUDE.md asks the S08 lead hear of any provider-call change. Suggest one line to S08 lead: "V05d: base url must be exact lower-case https and :443 or no port; local mode = loopback peer only; keys under 16 chars refused (CLI, API header, .env)."
- TEAM NOTE: load_config now refuses a B2P_LLM_API_KEY under 16 characters. If the team's own NaviGator key in .env is shorter, CLI and API compile stop with a clear error (key not printed). Session did not read .env, so cannot tell. Team lead checks length only.
- TEAM NOTE: test_licence_classes.py linear-time tests flaky above load ~20 on main too. Owner: whoever owns licence classes; maybe widen timing margin.
- Decision (made here, say if wrong): none exit code 3; key env var B2P_USER_LLM_KEY; refuse-not-normalise for (a); minimum length 16 for (c).
- No host added to llm_hosts.yaml.
- LOW: `extra={"k": key}` fields not redacted by the record factory (makeRecord applies extra after factory). No repo formatter prints extra fields. Hardening only.
- LOW: ::ffff:127.0.0.1 peer is refused in local mode (Python does not count it loopback). Fails closed.
- LOW: score line also printed when a compile fails; openai-compatible to the NaviGator host with gemma-4-31b-it prints the recorded score (same host, model, sampling, so correct).
- LOW: node_modules cloned into worktree (git-ignored) for lint; remove with worktree.
- Commit plan (needs OK): `git add README.md api/b2p_api/app.py api/b2p_api/projects.py api/tests/test_key_handling.py engine/b2p/cli.py engine/b2p/compiler/evaluation.py engine/b2p/compiler/provider.py engine/b2p/compiler/user_provider.py engine/b2p/public.py engine/b2p/transport.py engine/tests/test_cli_providers_v05d.py engine/tests/test_gate_lows_v05d.py docs/reports/v2/STATUS.md docs/reports/v2/session-V05d.md`, author GoshtasbSh, no attribution lines, local only.

## NEXT

- Project lead: gate V05d (e2e at quiet load, judged bench).
- V28b: Settings screen sends X-B2P-LLM-Key + provider; show compiler_score per provider+model; parcel summaries with chosen provider; Playwright no-storage test.
- V32 unblocked with V05c.

SKILLS USED: caveman, superpowers:test-driven-development, superpowers:verification-before-completion, cc-skill-security-review, api-security-best-practices, secrets-management, python-patterns
READY: unblocks V28b, V32
