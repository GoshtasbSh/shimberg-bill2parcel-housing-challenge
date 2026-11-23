# Session V20-keycheck: one key-in-name check in load_config

This report covers the lead's request of 2026-11-23, after V20-keyrule. It moves the "a model name or base url holds the key" refusal for the env config into `load_config`, so the CLI, the API compile route and the parcel summaries refuse it in one place, and it removes the copies that became duplicates. Branch v3/V20-keycheck from main e620b318; the planted key is the fake "sk-test-not-real".

## Table: callers of load_config

| caller | before | now | test |
|---|---|---|---|
| CLI `b2p compile --provider navigator` (cli._ask) | its own check | load_config refuses; the copy is removed | engine/tests/test_v20_key_check.py (exit not 0, the message on stderr, no key printed, no draft written) |
| API compile route, env path (projects.provider_for) | its own check (V20-keyrule) | load_config refuses; 409 model_config "cannot be used: ..."; the copy is removed | api/tests/test_v20_key_rule.py (env model and env base url) |
| parcel summaries (parcels.summary_ask, not edited) | **no check** | load_config refuses; the summary answers the fixed "cannot be used" refusal | **api/tests/test_v20_key_check.py, red before the fix** |
| API start (app.register_model_key) | registers the key | still registers the key: it also reads the process variable and the env file directly, so a refused config is still redacted | existing test_key_handling |
| request key (projects.chosen_provider) and CLI user key (user_provider) | own checks | unchanged: neither goes through load_config | test_v20_key_rule.py |

## What changed

- engine/b2p/compiler/provider.py: `load_config` raises ProviderError("B2P_LLM_MODEL or B2P_LLM_BASE_URL holds the API key") after the missing and length checks; the message never holds the key.
- engine/b2p/cli.py and api/b2p_api/projects.py: the duplicate env-path checks are removed (comments point to load_config).
- docs/reports/v2/NOTE-PROVIDER-V20-keycheck.md: the provider-change note (A1-2 rule) and a STATUS row.

## Tests

- New: engine/tests/test_v20_key_check.py (7) and api/tests/test_v20_key_check.py (2). All but the control ("a config without the key in a name still loads") failed red before the fix. The parcel red stops before any call: the request is unbuilt, so no request left the machine.
- Mutant: with the new raise replaced by `pass`, 10 tests fail (load_config 4, CLI 2, API env path 2, parcels 2); the control passes.
- Neighbours, after the duplicates were removed: api test_v20_key_check, test_v20_key_rule, test_key_handling, test_compile, test_parcels 106 passed; engine test_v20_key_check, test_v20_key_rule, test_cli_providers_v05d, test_compiler_provider, test_compiler_provider_hardening, test_cli_compile, test_cli_compile_notices, test_gate_lows_v05d, test_provider_adapters, test_llm_hosts 235 passed.
- ruff check and format, mypy engine api and call_lint are clean. import_lint fails on main e620b318 itself, in files this branch does not touch (see below).
- Speed: two substring checks per config load, nanoseconds; no engine stage changed.

## FOR THE TEAM LEAD

- The note is in the repo at docs/reports/v2/NOTE-PROVIDER-V20-keycheck.md; this session works only in its worktree, so copying it to panel/run-2026-10-29-v3/ and writing the Decisions row are yours.
- `make lint` fails on main e620b318: tools/import_lint.py reports api/b2p_api/parcels.py:89 (imports the private names _STATE and _results from b2p_api.runs) and api/b2p_api/supervisor.py:235 (imports b2p, not b2p.public). Both came with the V28b merge. I did not edit them (parcels.py is V30's).
- graphify: 0 new queries; I used the V20-keyrule query map (load_config callers found by git grep). graphify update . run after the commit.

## NEXT

- The full make test lint under worktrees/.fulltest.lock before merge, after the import_lint fix on main.

READY: unblocks V20-keycheck-merge
