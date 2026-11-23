# Session V20-keyrule: the A1-2 key rule, path by path

This report covers the lead's request of 2026-11-23. It lists every log, print and error-response path in the engine, the API and the app that could carry a user's model key or an Authorization header, and proves with planted-key tests that none does. Gaps got a red test, then a fix. Branch v3/V20-keyrule from main 6915cad8. The planted key is the fake value "sk-test-not-real" (16 characters, the registrable minimum MIN_KEY_CHARS); every upstream is a stub on 127.0.0.1.

## Table: key paths

| path | guard (file) | proof |
|---|---|---|
| provider call, Authorization header | the key goes only into the first-hop header map; redirects are refused (engine/b2p/compiler/provider.py, chat_provider.post) | existing test_compiler_provider_hardening (no exception context, traceback with locals); new tests: the stub sees `Bearer sk-test-not-real` and nothing else carries it |
| upstream 401 body echoing the key | `_failure` names host and HTTP code only; the body is never read | **new** api/tests/test_v20_key_rule.py (openai and anthropic) and engine/tests/test_v20_key_rule.py |
| upstream 400 body naming response_format and echoing the key (the retry path reads the body) | `_names_response_format` reads at most MAX_ERROR_BYTES, keeps a bool only | **new**, same two files |
| a 200 answer echoing the key | raw-bytes check and `_holds_key` raise AnswerError("answer echoes the credential") | **new**, same two files |
| compile job record, compile log, draft, job list | the job scrubs its error inside request_secret's scope (projects._compile_work) | **new**: workspace and recordings grepped after every planted run; existing canary test |
| log records (any logger, any handler, made before or after startup; caplog) | record factory redaction plus KeyRedactionFilter on handlers (api/b2p_api/app.py) | existing test_key_handling; **new**: caplog text and every record message free of the key |
| 422 body for a malformed compile body holding the key | the validation handler lists loc and msg only, never the input | **new** test (four malformed bodies) |
| 500 body for a route crash whose text holds the key | the internal handler answers a fixed sentence | **new** test (chosen_provider raising the key) |
| **API compile: key pasted into provider.model or provider.base_url** | **GAP, fixed: accepted (202), so the model name could carry the key into the job record and compile log. The CLI already refused it (user_provider). Now 409 model_config with a fixed sentence, before anything is queued (projects.chosen_provider, KEY_IN_NAME)** | **new test, red (202) before the fix** |
| **API compile, env path: B2P_LLM_MODEL or B2P_LLM_BASE_URL holding B2P_LLM_API_KEY** | **GAP, fixed: accepted (202). The CLI already refused it (cli._ask). Now 409 model_config (projects.provider_for)** | **new test with a test env file of fake values, red (202) before the fix** |
| CLI `b2p compile` stdout, stderr, compile log, draft | ProviderError and AnswerError texts carry no request or body | **new** engine/tests/test_v20_key_rule.py (capfd, caplog, every written file) |
| child process environments, run folders, run.log, run.json provider block | runs take no key; spawn env is scrubbed | existing canary test in test_key_handling (workspace grep covers run folders and run.log) |
| browser app and console | the app never sends X-B2P-LLM-Key (no source reference outside the generated API types) and app/src has no console call outside tests; localStorage and sessionStorage hold no key (existing review-page and login tests) | git grep |
| parcel summary (api/b2p_api/parcels.py, not edited) | env key only, registered for redaction; failures answer ProviderError and AnswerError text, which carry no key; the model name is not returned | read only, see FOR THE TEAM LEAD |

## What changed

- api/b2p_api/projects.py: `chosen_provider` refuses a model name or base url holding the request key (409 model_config, `KEY_IN_NAME`, no echo). `provider_for` refuses an env model or base url holding the env key (409 model_config). Both match the existing CLI refusals. The provider call and the way keys are held and redacted are unchanged.

## Tests

- New: api/tests/test_v20_key_rule.py (13) and engine/tests/test_v20_key_rule.py (3). The four key-in-name tests failed red (202) before the fix. The other planted-key tests passed from the start; each also asserts the stub received `Bearer sk-test-not-real`, so none passes without a real call.
- Neighbour suites: api test_key_handling, test_compile, test_statewide_exposed (77 passed with the new file); engine test_cli_providers_v05d, test_compiler_provider, test_compiler_provider_hardening, test_cli_compile (82 passed with the new file).
- ruff check and format are clean on the repo; mypy engine api is clean; import_lint and call_lint are clean.
- Speed: two substring checks per compile request, nanoseconds; no engine stage changed.

## FOR THE TEAM LEAD

- parcels.py (V30, not edited): `summary_ask` loads the env config and does not refuse a B2P_LLM_MODEL holding the key, as the compile route now does. The model name is not returned in a parcel response, so I found no leak there. For parity, V30 may add the same two-line check. One place covers all three paths: the same check inside `load_config` in engine/b2p/compiler/provider.py. I did not make it there because CLAUDE.md asks for a word before provider changes.
- No change to the provider call or to how keys are recorded, so no note file for provider changes is needed.
- graphify: 1 query ("LLM provider API key Authorization header redact log error response"), used to find redact, KeyRedactionFilter, request_secret, register_secret, ProviderError and _compile_work, the entry points of every path in the table.

## NEXT

- The full make test lint under worktrees/.fulltest.lock before merge.

READY: unblocks V20-keyrule-merge
