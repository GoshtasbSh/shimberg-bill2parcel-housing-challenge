# Provider change note: V20-keycheck (2026-11-23)

This note records a key-handling change under the A1-2 rule (the S08 lead rule was retired on 2026-11-14 and replaced by a note file plus a STATUS row). Session V20-keycheck wrote it at the lead's request of 2026-11-23. The provider list, the default (UF NaviGator, gemma-4-31b-it), the provider call and how keys are held and redacted do not change.

1. `load_config` (engine/b2p/compiler/provider.py) now refuses a `B2P_LLM_MODEL` or `B2P_LLM_BASE_URL` that holds `B2P_LLM_API_KEY`, with the fixed message "B2P_LLM_MODEL or B2P_LLM_BASE_URL holds the API key". The message never repeats the key.
2. Every caller of `load_config` refuses such a config in this one place: the CLI (`b2p compile --provider navigator`), the API compile route (409 model_config) and the parcel summaries (the "cannot be used" refusal). Before, only the CLI refused it, and the API compile route let the model name carry the key into job records and compile logs.
3. The two copies of this check in `cli._ask` and `projects.provider_for` were removed; the tests stay green without them.
4. The per-request key path (API header `X-B2P-LLM-Key`, `projects.chosen_provider`) and the CLI user-key path (`user_provider.build_user_ask`) keep their own checks, because neither goes through `load_config`.
