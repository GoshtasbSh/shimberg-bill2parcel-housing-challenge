# Session V28b: Settings and parcel search screens

This report is written by session V28b (Bill2Parcel, RUNBOOK-v2 lane U, v3 wave A4w under Amendment A4). It holds the read-only PREP plan made at GO (project lead, 2026-11-22: "GO V28b now on new branch v3/V28b from 1032448: PREP then WP1 and WP3; WP2 waits for V25b"), then one section per work package.

## PREP plan

### Fence (RUNBOOK-v2 "### V28b", v3 rows, A2, carryovers)
- WP1 Settings screen (A1-2, frame W8; v3-c chose W8, so W8b is never built): provider picker (UF NaviGator default, Anthropic Claude, an allowlisted OpenAI-compatible host, a local loopback model, none). The user's key lives only in a page-memory JS variable: never localStorage, sessionStorage, IndexedDB, cookies, the URL or a service worker; a reload forgets it. The screen shows which host and model each draft used and its measured compiler score or "not measured".
- WP3 Parcel search (A1-7, frame W7): search by situs address (NAL site-address fields, no external geocoder) or parcel ID; the card shows today and bill options, value, costs, margin, yearly chance, 5-year expected homes with p10 to p90, input labels, the in-scope flag and the line "This is the chance for a lot with these characteristics, not a prediction that this lot will be built." Workbench only; no owner fields. A2-8 adds "What changed here and why" (per changed field: today value and source kind, bill value, rule id, clause, quote, direction; binding fit limit today vs bill per option), PROXY shown prominently, the A1-d line stays.
- WP2 Data and methods variants (A1-4, A2-M12): waits for V25b (lead). Not in this branch.
- Carryovers into V28b: V05d "API wiring of compiler_score into Settings" (WP1) and V05c/V05d "parcel summaries with the chosen provider" (WP3, see question 2).
- Bench: page load and search latency on Alachua, before and after; a regression is reverted.
- Gate: storage test, search test, axe clean; Playwright 1280 and 390 px, light and dark; FIGMA_REQUIRED=1 make figma-diff green on W7 and W8 plus every built frame; make test lint green (one full run, under worktrees/.fulltest.lock, only when the lead says).
- Ports for this worktree: B2P_E2E_PORT=4492, B2P_E2E_API_PORT=8020, B2P_E2E_API2_PORT=8021, B2P_E2E_FIGMA_PORT=4494.
- Design pack restored fresh from origin/private-docs 8069db5c9b853677d739e564cb564d94d1969c17 (docs/design/figma-v2/INDEX.md present).

### What exists today (main 1032448)
- Key path, API side (V05c, V05d): POST /api/projects/{id}/compile takes body.provider {base_url, model} and the key in the X-B2P-LLM-Key header (api/b2p_api/projects.py:255 ProviderChoice, :606 chosen_provider, :625 request_key, :773 compile_project); the key is redacted per request and never written. CORS already allows the header (app.py:884).
- Allowlist: engine/b2p/compiler/llm_hosts.yaml (navigator api.ai.it.ufl.edu, anthropic api.anthropic.com, openai api.openai.com), loaded by provider.llm_hosts() (:270); loopback only with B2P_LOCAL_MODE=1 (provider.local_mode() :275, check_base_url :280). Base urls the CLI uses: user_provider.py:34-35 (https://api.anthropic.com/v1, https://api.openai.com/v1).
- Compiler score: evaluation.compiler_score(host, model) (:355, exported in b2p.public): totals for the recorded target (api.ai.it.ufl.edu, gemma-4-31b-it) only, else "not measured for this model".
- Per-draft host and model: CompileLog has provider, host, model, model_id (openapi.json); DraftPage shows provider and model (DraftPage.tsx:141).
- Client: app/src/api/workbench.ts liveTransport (one fetch per request, CLIENT_HEADER on writes); compile(id) sends no body (DraftPage.tsx:149). Shell.tsx:21-31 reserves the parcel and settings nav slots (to: null); the AI pill is figma-only (Shell.tsx:216).
- Parcel API (Session 08, 1.x view): GET /runs/{id}/parcels?q= (parcels.py:267, search by parcel id or address, 2 to 100 characters) and GET /runs/{id}/parcels/{co_no}/{parcel_id} (parcels.py:1114) with ParcelResult (p_profit, breakeven multipliers, causing_rules, insurance), an SVG sketch and a checked summary (NaviGator from the env file or recordings, parcels.py:979).

### WP1 plan (Claude builds; security boundary)
1. API: GET /api/llm/providers (new, read only, no key ever in or out): the allowlist rows (id, label, host, base_url, adapter), local_mode, the server default (env host and model, or the fixture replay; never the key) and per row the compiler_score of (host, default model) or "not measured for this model". Failing tests first: shape; no field holds a key or the env key's length; the base_url of every row passes check_base_url; local row present only in local mode.
2. Client key holder app/src/workbench/keyStore.ts: one module-level variable (key + provider choice), get/set/forget, no other copy; React state holds only "has key" and the last 4 characters. The key input is type=password, autocomplete=off, spellcheck=false, never a form submit (no URL), the value is moved to the holder and the input cleared on Use this provider.
3. Transport: workbench.compile(id, choice) sends {provider} in the body and the key in X-B2P-LLM-Key on that one POST only; no other request carries the header (test: every other call's headers lack it).
4. Settings page /workbench/settings (frame W8; global, not per project): provider radio list from step 1, key field, Use this provider, Forget key now, the "Where your key goes" panel; the host shown in "Sent only to <host>" is the chosen row's host. DraftPage compile uses the held choice; with None it does not offer a compile.
5. Shell: settings nav goes live; the AI pill shows the held provider and "key in this tab only" live, not only in figma mode.
6. Tests first: vitest (holder, transport header scope, page states); Playwright storage test (after entering a key: localStorage, sessionStorage, IndexedDB database names, document.cookie, location, caches and service worker registrations hold no key; reload forgets it; every request with the header goes to the local API origin only); figma-diff W8 light and dark.

### WP3 plan
What the engine has (code map, 2026-11-22):
- No one-lot 2.x evaluator. hazard.inspect_lot (hazard.py:697) gives only the share of draws with g >= 0 (the 1.x p_profit); lot_atoms (:638) builds one atom per option, so smooth_max cannot combine a lot's options the way the run does.
- The run's chance: smooth_max@2.0.0 (methods.py:223): v = alpha[cls] + beta g, z = lse(v) + shock, P = expit(z), units_5 = five_year(P) x sum share_k units_k; ADU P_adu = expit(alpha_adu + beta g_ADU) x (1 - P)^5 (hazard.py:1572-1577). Draws: runs._hazard_setup (runs.py:616) gives alpha (n, C, 4), shock (n, C), beta (n,), alpha_adu.
- The demand ceiling acts per county x scenario x side row (hazard.py:1693, 1774-1779), never per lot; the atoms/*.parquet tables are grouped and carry no parcel id (atomstore.py:63).
- options.parquet (pipeline.py:178-232) holds in_scope, status, units_today/_bill, fit_limit_bill, the cost lines, value, residual, threshold, proxy_flag, missing, causing_rules (one string); today.parquet (:234-257) holds fit_limit_today and the today numbers. The API reads neither in_scope nor fit_limit_* (parcels.py:452). Per-field today and bill values and their source kinds (TodaySources, scenario.py:1091) live in memory only.
- parcel_attributes holds phy_addr1, phy_city, phy_zipcd and no owner field (OWN_* and FIDU_* are never read, layers/nal-dor/fetch.py:68); search_parcels returns id and site address only.

Build (failing test first each):
1. Engine b2p.lot (new, exported in b2p.public): lot_outlook(run folder, county, parcel id) builds the lot's own K-slot atom per side from the det files (atoms.run_atoms with group=False, or the _side_lots rows), slices the run's draws to its county and evaluates smooth_max with no ceiling: per side the yearly chance P (median, p10, p90 over draws), 5-year expected homes (median, p10, p90), the best option and the share of draws with g >= 0 per option. The run setup (draws, alpha, shock, beta, alpha_adu) is cached per run_hash. Test: summed over every lot of a planted run with no binding ceiling, lot_outlook's per-draw units equal the run's county total exactly (paired draws); a planted lot with no allowed option gives P 0 and "nothing worth building".
2. API: the parcel payload (GET /runs/{id}/parcels/{co_no}/{parcel_id}) adds an outlook block for a 2.x run (runs._is_2x), plus in_scope, value, cost lines, margin (residual), proxy and missing labels per option and fit_limit_today / fit_limit_bill; a 1.x run keeps today's payload. Search stays GET /runs/{id}/parcels?q= (parcel id or site address); a test pins that no owner-like key is in any response.
3. A2-8 "What changed here and why": read-time join of causing_rules and fit_limit_today/_bill to the run's rules file (rule id, field, clause, evidence quote, direction); the today value's source kind per field (citation / PROXY / NOT FOUND) needs the one-lot resolve (question 3).
4. Page /workbench/projects/:id/parcels (frame W7), a React.lazy chunk: search box, result list, the parcel card with the A1-7 line first, county and in-scope rows, best option today vs bill, "What changed here and why", the workbench-only line. axe clean; 1280 and 390 px, light and dark; figma-diff W7.
5. Bench: search latency and card latency (cold and warm) on the real Alachua 2.x store, before and after; page load of the chunk.

### Failing tests first (order)
1. api/tests/test_v28b_providers.py (written: 6 red, then green).
2. app vitest: keyStore holds the key in one variable and nowhere else; only the compile POST carries X-B2P-LLM-Key; Settings page states (default, Claude chosen without a key, key held, forgotten, None).
3. app/e2e settings-key.spec.ts: storage areas, URL, caches, service workers and IndexedDB empty of the key after entry; reload forgets it; header only on the compile POST to the local API.
4. engine/tests/test_v28b_lot_outlook.py, api/tests/test_v28b_parcel_card.py, app vitest and e2e for the W7 page.

### TEAM LEAD questions (lead decides, A4)
1. Per-lot chance (WP3 build step 1): a new engine function that evaluates one lot on the run's own draws, uncapped by the county demand ceiling, cached per run. Recommend yes, labelled "before the county demand ceiling"; when the lot's county row is demand-limited in that run, the card adds the run's demand-limited label. Bench: card latency cold and warm.
2. Parcel summaries with the chosen provider (V05c/V05d carryover): this changes a provider call path (the summary ask takes the user's key and model per request). The repo rule says stop before any change to the provider call; the S08-lead step was retired on 2026-11-14 (record as a note file plus a STATUS row). Recommend: build it last in WP3 (key only in the X-B2P-LLM-Key header of that GET, summary cache keyed by host and model, the same canary test as V05c), after your OK.
3. Source kind of each changed field (A2-8): the per-field today values and their kinds are not written by the run. Recommend: resolve the one lot at read time if that costs under 200 ms warm; else write one compact per-lot source-kind column in today.parquet (engine bytes and det bench before/after). I measure first and report the number before choosing.
4. Bench store: which Alachua 2.x run is the WP3 latency bench run on (the real store from V25 A1, or a scratch run I make on the Alachua data with the default assumptions)? Recommend a scratch run in worktrees/V28b-scratch linked to bill2parcel/data (no parcel copies), removed at merge.

### OTHER-TEAM (lead does not act)
- A1-d: no parcel-level result on the public site until counsel answers; W7 stays workbench only.
- No push.

### Risks
- First-route bytes: Settings and Parcel lookup are new React.lazy chunks; the public first route must not grow (cap 92,160 B gzip; perf-budget test).
- The W8 frame copy "Compiler score on Live Local" is fixture text; live text says what compiler_score returns (the totals over 8 gold inputs), never the fixture number.
- Pixel gate: the Settings chunk and its CSS must match W8 at 1440x960 in both themes.
