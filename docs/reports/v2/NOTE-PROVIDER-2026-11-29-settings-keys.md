# Provider note 2026-11-29: Settings keys per host, key check, local models

This note records a change to how the app holds and checks model keys (A1-2), made at the team lead's request on 2026-11-29 22:24 EST.
It follows NOTE-PROVIDER-2026-11-29-readers.md. The provider list, the default model, the model call and its Bearer auth are unchanged.

## What changed
- Settings (live) is now two steps. Step 1 has one card per allowlisted host (UF NaviGator, Anthropic Claude, OpenAI). Each card has a key field and Check key. The key is tried at once against the host's model list (GET /api/llm/models). Only a key the host accepts is held, in page memory only (keyStore). The input is cleared and only the last four characters are shown. The server's own NaviGator key is checked on open with no key from the user.
- Step 2 picks a host and one of its live models for each of the three readers. Only connected hosts can be picked. A reader on the server default shows its NaviGator model in the same list.
- keyStore holds one key per host (by host name; a local server by its base url) instead of one main key plus one per reader. Each reader sends the key of its own host only, in the same headers as before (X-B2P-LLM-Key, X-B2P-LLM-Key-Second, X-B2P-LLM-Key-Tiebreak). A key held for a host no reader uses is never sent.
- Local models: GET /api/llm/models also takes `base_url` for a loopback model server (Ollama, LM Studio, llama.cpp, vLLM). It works in local mode only (B2P_LOCAL_MODE=1, check_base_url). Any other host by base url is refused with 409. Settings has a "Local models" card with presets and a check. Without local mode the card shows how to turn it on.
- The local dev launch config (`.claude/launch.json`, b2p-api-fresh, outside the repo) now starts the API with B2P_LOCAL_MODE=1.

## Allowlist: seven more hosts (team lead 2026-11-29, "add a fixed host list")
- llm_hosts.yaml adds Groq (`api.groq.com`, path /openai/v1), OpenRouter (`openrouter.ai`, /api/v1), Google Gemini (`generativelanguage.googleapis.com`, /v1beta/openai), Mistral AI (`api.mistral.ai`, /v1), Together AI (`api.together.ai`, /v1), Cerebras (`api.cerebras.ai`, /v1) and Fireworks AI (`api.fireworks.ai`, /inference/v1). All use the openai_chat adapter, https, port 443.
- Each base url comes from the host's own docs page, read on 2026-11-29 (the docs url is in the yaml entry and the README disclosure row). Terms of service for these seven are NOT FOUND (not yet checked) in the README rows.
- Left out: DeepSeek (its docs page did not load) and xAI (its docs page shows /v1/responses, not chat completions).
- LlmHost gains `path` (default /v1, lower-case segments, no trailing slash, no "..") and `base_url`. GET /llm/providers and GET /llm/models use it. check_base_url still checks host, scheme and port only, as before.
- Settings shows the seven under a "More AI hosts" fold that opens once one of them is used.

## Not changed
- check_base_url's rules: no host outside the allowlist or loopback can be reached. Arbitrary hosts typed by a user stay refused.
- The figma frame w8 still renders as designed in figma mode (the design check).

## Tests
- api: test_llm_models 7 passed (2 new: local model by base url in local mode only; base url never reaches another host). With test_v28b_providers and test_compile_pieces: 21 passed.
- engine: allowlist, provider, hardening, V05d gate and CLI provider tests 301 passed (new: every host keeps its path and base url; a bad path refuses the entry).
- app unit: ai-setup 13, settings-page 5, keyStore 10. Full unit run: 1,492 passed, 2 skipped.
- e2e: settings-key, a11y-gate, workbench specs: 468 passed (axe on Settings, light and dark).
