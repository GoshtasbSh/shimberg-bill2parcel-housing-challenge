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

## WP1 BUILT: Settings, AI provider (A1-2, frame W8)

### What changed
- API: GET /api/llm/providers (api/b2p_api/projects.py list_providers): the allowlist rows of llm_hosts.yaml with the base url a compile sends (https://<host>/v1, each checked by check_base_url in the test), local mode, the default model (the env file's host and model, or the recorded replay; server_key says only whether a key is set) and the measured compiler score (V05d compiler_score, the recorded target only). No field ever holds a key. b2p.public exports llm_hosts and local_mode for it.
- Key holder app/src/workbench/keyStore.ts: one module variable holds the choice and the key; pages read keyState() (choice, hasKey, last four characters) and the compile reads compileAuth(). Nothing goes to localStorage, sessionStorage, IndexedDB, cookies, the URL or a service worker; a reload forgets it.
- Transport (app/src/api/workbench.ts): WbRequest.key is sent as X-B2P-LLM-Key by the live transport; only compile(id, auth) sets it. listProviders() added.
- Page /workbench/settings (SettingsPage.tsx, a React.lazy chunk, 3,129 B gzip): the five rows of W8 (default host, Anthropic, OpenAI-compatible hosts, local model, None), the key field (type password, autocomplete off; the value moves into keyStore and the field is cleared on Use this provider), Forget key now, the model id (and host or local address) fields when a choice needs them, the last draft's host, model and score in the current project (live only), and "Where your key goes" with the chosen host. The local row is disabled and says "needs local mode (B2P_LOCAL_MODE=1)" when the API is not in local mode.
- Shell: the Settings nav links to /workbench/settings; the live AI pill names the provider held in this tab and whether a key of the user's is held, and links to Settings (figma mode draws the frame's pill as before).
- DraftPage: the compile sends the held choice (the key in the header of that one POST); with None held no compile is sent and the page links to Settings; a refused or missing key links to Settings.
- Design fixture: workbench-fixtures.mjs builds W8's GET /llm/providers from the frame's own picker rows.

### Tests (failing first where the page did not exist)
- api/tests/test_v28b_providers.py: 6 (red, then green).
- app/src/workbench/keyStore.test.ts: 9 (red: module missing, then green): no storage, cookie or history writes; tail only; only POST /compile carries the header; never in a URL or body.
- app/src/workbench/settings-page.test.tsx: 7 (written with the page, not before it: an honest note): rows in frame order, score only for the measured target, key moved and cleared, refusals, Forget, server default, None, OpenAI-compatible base url.
- app/src/workbench/pages.test.tsx: +2 (held key on the compile POST only; None sends nothing and links to Settings).
- app/e2e/settings-key.spec.ts (production build, mocked API): after entry every browser store (localStorage, sessionStorage, cookies, IndexedDB names, Cache Storage, service workers, URL) is free of the key; the only request with the key is POST /api/projects/syn1/compile, as x-b2p-llm-key, not in its body; every request goes to the page's own origin; a reload forgets the key. Axe: zero violations at 1440 and 390 px, light and dark.
- Pixel gate W8: FIGMA_REQUIRED=1 B2P_SESSION=V28b make figma-diff -g w8: light 0.01 %, dark 0.06 %, geometry 0, coverage 98/98, all 7 checks green (1.4.10, 1.4.12, 1.4.4, keyboard at 320 px, 2.4.11).
- allowances.json: TW-w8-light and TW-w8-dark text-width records and tile baselines frame:w8/light 4.22, frame:w8/dark 2.69, measured by app/scripts/measure-text-widths.mjs under the approved method (team lead ruling 2, "F2/F5 text width" APPROVED 2026-11-08). TEAM NOTE: new entries for review.
- Two copy choices for the dist fixture-grep: the local row's line is joined from its parts (another frame tags "127.0.0.1 · no key · free" as a data value), and the phone layout uses width:100% (a layout value) instead of a flex basis of 100%.

### Perf
- First-route JS 92,107 B gzip after WP1, WP0 and the two fixes (V30-fix tip 1032448: 92,063; cap 92,160). The Settings route entry and the DataSource bill() seam cost 72 B; the workbench route table now builds each lazy page through one helper (routes/workbench.tsx), which won 28 B back. CSS 22,116 B unchanged (the Settings CSS sits in the workbench chunk). Headroom 53 B; WP3's route adds about 30 B with the helper. TEAM NOTE.
- API: GET /llm/providers reads the cached allowlist and compiler_score (one small JSON read); not on a run path.

## WP0 BUILT: the workbench starts a 2.x run (lead F7-7)
- b2p.fitted.registered(fips): the shas of the county's files in validation/fitted that load (missing, edited, unregistered and, unless allowed, planted files are left out); each file's check is memoised on its stats (first call about 55 ms on the 1.25 MB Alachua file, then about 0.2 ms, measured 5 runs).
- runs.resolve_fitted(counties, given): the one registered file per county, or the given sha when it is in that set; none, several with no override, an unknown sha and a county outside the run are refused (ValueError). Exported in b2p.public.
- API: RunRequest.fitted ({fips: sha}, both patterns checked: a malformed one is a 422). POST /runs on a 2.x assumption set resolves the files at submit (planted files never accepted by the API) and the run child passes them to run_simulation; a refusal is a 409 fitted_refused with the engine's reason; a 1.x set refuses a fitted field.
- There is no `make run2` target in the repo (main 7e6fb67 checked); the default is the same file `b2p run simulate --fitted 12001=<sha>` names, and the test compares with that engine call.
- Tests (red first): engine/tests/test_v28b_fitted_default.py (5), api/tests/test_v28b_run_fitted.py (4: the API run of the synthetic sample with the registered Alachua file has the same run hash as run_simulation with that file; override refused; 422; 1.x refused). Regression: test_fitted, test_v21_run_v2, test_runs, test_openapi pass (228 passed, 1 skipped).
- Commit 56b1114.

## Lead additions (2026-11-22)
- Home links take the :bill alias from the active DataSource (DataSource.bill(), optional; FixtureSource answers with the fixture alias, a static or API source with its own, or none and those links are left out). Test: an injected source's alias is used, and with a source that names none no link carries the fixture alias hb9999. Commit 33a48d1.
- The uncapped supply line names the run's metric and horizon (b2p.figure.metric_unit: "homes permitted in five years" for permits_authorized), never a fixed "five-year homes"; the state Figure and the run summary pass it. Test: engine/tests/test_v28b_uncapped_unit.py (2). Commit e95b43c.
- Blank routes (F7-9): /workbench/settings (W8) is built here. /workbench/projects/:id/parcels (W7) is WP3. /workbench/projects/:id/data (W4, W4b) is WP2, which waits for V25b (variant jobs); see question 5.

## Pixel gate scope note
- With B2P_SESSION=V28b the gate checks every V28b frame: W8 is green; W4, W4b and W7 time out (not built yet). W6 (builders F5, F6) is red at 3.94 % light and 4.33 % dark with coverage 71/109: the same numbers on a detached copy of the base 1032448, so it predates this branch (F6's lever panel is not built). Every other workbench frame (W1, W2, W2b, W3, W3c, W3d, W3e, W5, M8) is green.

## TEAM LEAD REVIEW
| Item | Decision (project lead, 2026-11-22) | Status |
| --- | --- | --- |
| Q1 per-lot chance | OK: a new engine function on the run's own draws, using the run's own default option rule from its manifest (never a hard-coded smooth_max), uncapped by the county ceiling and labelled so, cached per run, with the sum test (summed lots equal the county total per draw on a planted unconstrained run) | done d093e58 |
| Q2 parcel summaries with the chosen provider | OK, built last in WP3: the key only in the X-B2P-LLM-Key header; tests that the API access log, error responses and any cache key never hold the key, plus the V05c canary; a note file and a STATUS row | done 4a1f996, 9ed5598; note written; STATUS row text in the note for the lead |
| Q3 source kind of each changed field | OK: measure the one-lot resolve first, then choose (read time under 200 ms warm, else one compact column) | measured 0.5 ms a lot: read time, done 0537d7d |
| Q4 bench store | OK: a scratch Alachua 2.x store linked to bill2parcel/data, no parcel copies, removed at merge | worktrees/V28b-scratch (runs only, 14 MB); remove at merge |
| Order | WP0 and the defaultBill fix first, then WP1, then WP3. WP1 was already built when the order came; it was committed after WP0's tests went green | done |
| Text-width records | TW-w8-*, TW-w7-* and the frame:w8 and frame:w7 tile baselines in allowances.json, measured with the approved method; for review | open |

## WP3 BUILT: Parcel lookup and the A1-7 card (frame W7), with A2-8 and Q2

### Engine (b2p.lot, exported in b2p.public)
- lot_outlook (d093e58): one lot on its finished 2.x run's own draws. atoms.lot_atoms builds the lot's own atom per side from its k rows of each det file (it reads the needed columns of each file in full, then takes the k rows: see Perf); runs.run_hazard remakes the run's draws from its atom tables and replay file (each checked against the manifest's sha); the ADU alpha step is now runs._hazard_u, shared with _hazard_sim. Units from hazard.evaluate with no ceiling; the yearly chance from the run's own option rule (its manifest's methods map, never a default) as P = 1 - keep^(1/5); UNCAPPED_LABEL on every number (lead decision Q1).
- lot_changes (0537d7d, Q3 measured first): the lot's one store row resolved at read time with the run's own rules files and baseline (checked against their input hashes), default settings, references and scope; per changed field today's value, source kind and text, the bill's value and the rules that changed it (clause, quote); fit limit today and under the bill per option; direction None until rules carry one (A1-1).
- lot_facts (95623cf): priced options per side. lot_place (a2535b7): zoning class and source, zoning code, acres, DOR use code; never an owner field.
- Perf (79498af): a per-run (county, parcel id) -> place index and one read per side file per lot with only the needed columns. Each read is of whole columns, then .take(rows): the det files are one row group each (real Alachua 762,566 rows), so a row filter cannot skip data; measured on the real scratch run 45.5 ms (today.parquet, 22 columns) and 49.1 ms (the bill's options.parquet, 25 columns) per side file, median of 5 warm, once per lot (the last 8 lots kept). A row-group read measured slower on an Alachua-size file (169 ms vs 133 ms, 30 random columns). Reading only the lot's rows needs smaller row groups in the det files, which changes the run files' bytes; not done. TEAM NOTE.


### API
- ParcelPayload.card (2e1cf41, a7c41c2, b7823d9): the A1-7 line, the uncapped label, place, each side's yearly chance, five-year homes and ADU homes (the engine's Level), best option and option slots, priced options, What changed here and why. A 1.x run has no card. The run's draws are cached per run folder (2 kept).
- Q2 (4a1f996): the summary with the user's chosen provider: base_url and model in the query (both or neither, base_url checked), the key only in that request's X-B2P-LLM-Key header (refused without echo, redacted while the request runs, never stored); the summary cache key adds "host · model", never the key; the summary carries written_by. Note file panel/run-2026-10-29-v3/NOTE-S08-LEAD-V28b.md, with the STATUS row text for the Decisions table.

### Page (05a0c29, 9ed5598)
- /workbench/projects/:id/parcels: search the latest run by parcel ID or site address (no external geocoder), open a hit, read the card with the A1-7 line first; the lot's sketch shows as an image (no SVG markup runs in the page); Write a summary with AI uses the provider held on Settings. Figma mode draws the frame from the design fixture: the map's 132 parcel rectangles come from the pack's node boxes, each classed plain, grey (tier-3) or selected from the light PNG.
- Pixel gate W7: light 0.07 %, dark 0.13 %, geometry 0, coverage 239/239, all 7 checks green; text-width records and tile baselines (frame:w7/light 3.8, frame:w7/dark 5.76) measured with the approved method. W8 stays green.
- The map clips its grid with clip-path, not overflow, so the 1.4.12 and 1.4.4 checks see no clipped text. Glyphs (→, ▸) use GlyphText aligned text-top, so a line's Range has one top.

### Tests
- Engine: test_v28b_lot_outlook.py 9 (the sum test: summed lot units equal the county total per draw on a planted synthetic run; the A2-8 gate: every changed field has a clause or a PROXY / NOT FOUND label; the option rule is the manifest's).
- API: test_v28b_parcel_card.py 3 (card shape, card refusals, no owner field in any search or card response), test_parcels.py +2 Q2 tests (the stub saw the key as the Bearer header; no response, log record, cache file or file name holds it; another model is another cache entry; refusals), test_parcels.py 39 pass with the additive written_by field.
- App: parcel-page.test.tsx 5 (search, card order, 1.x, a refused card, no run, the summary request alone carries the key), parcel-lookup.spec.ts (axe clean at 1440 and 390 px, light and dark; no horizontal scroll).

### Bench (real Alachua scratch run, worktrees/V28b-scratch linked to bill2parcel/data, no parcel copies; removed at merge)
- Search (GET /parcels?q=, code unchanged): median 60 ms over 18 queries.
- Card: once per run and county 0.4 to 1.7 s (draws, index, baseline 0.64 s, county parcels 0.82 s); then the full card (outlook, changes, facts, place) median 205 ms on 10 distinct lots, 167 ms on a repeat (481 ms before the read sharing).
- The real run's outputs with this branch's engine are content-identical to the base (det tables equal; places_unit.json differs only by its run_hash); hazard stage 2.57 s base (cold) vs 1.98 s.
- First-route JS 92,146 B gzip (cap 92,160; V30-fix tip 92,063): +83 B in all (two lazy routes, the bill() seam), after the route-table helper won 28 B back. TEAM NOTE: 14 B headroom.

### Delta checker PASS on 6ab59a9 (lead, 3 mutants killed); lows and merges after it
- 4c896b7 W7 drawer focus (V31): focus to the drawer heading on open, back to the result on Close; vitest +1, e2e +2; mutants (no heading focus, no return focus) killed.
- d170b13 F7-9 e2e: V28b built /workbench/settings, /parcels and /data, so the catch-all list keeps only unknown paths (it failed on 6ab59a9 for parcels and settings; I had not run the e2e suite on the earlier tips).
- a466826 lows: the chosen provider's refusal is its own fixed sentence (MODEL_CONFIG_REFUSED); a failed summary call gives a fixed sentence with the error type (CALL_FAILED, ANSWER_UNREADABLE; TIMED_OUT for our deadline and the provider's own "timed out" wording), never the upstream text, and logs the detail. Tests: a ProviderError and an AnswerError holding a key-like string, a path and a value reach the client as the fixed sentence only; the symlinked recording test now expects the fixed sentence.
- a117999 low: child_code inserts the engine folder only for a source tree, never for an installed (site-packages) engine (test_supervisor +1).
- Merges: 6ab59a9 (main 2595fe2), 0d8d748 (main 6fb04ee).
- Full e2e on the merged tree (default config, after 0d8d748): 598 passed, 385 skipped, 11 failed, all from main's own merges, none in a file this branch changes: 10 login specs run under the default config because its ignore list lacks login/** (under their own playwright.login.config.ts: 12 passed), and the gallery 44 px check at 390 measures V31's 1 px skip link. TEAM NOTE for the lead.

### Checker fixes on 0a44225 (lead 2026-11-22, tests first)
- REAL 1, stale card: lot._stamps now holds st_ctime_ns beside mtime, size and inode. Test: a one-byte in-place edit of the same size, with os.utime putting the old mtime back, refuses the next card (red before the change: that is the mutant).
- REAL 2, test_v28b_run_fitted hash mismatch: not reproduced. It passes in this tree (file and single test), in a fresh detached copy at 0a44225 with its own venv (single test, 4 runs), and in that copy with V28b's venv; main has not moved since 594ccd5. A likely cause covered anyway: every API child (run, sweep, seed, live, ingest, sensitivity) runs python -I, which ignores PYTHONPATH, so it imported b2p from the venv's editable path, not the API's own tree (2b6b03a fixed only the sensitivity child). supervisor.child_code now puts supervisor.engine_root() first on sys.path for every child. Test: a planted engine at that folder makes the run child fail with the planted message (red before the change). Asked the lead for the checker's exact command and environment.
- REAL 3, hosted-mode text leak: the card's 409 reason and card_note never carry the exception's text. The engine's changed-input refusal is a fixed sentence (CARD_CHANGED), any other names only the error type (CARD_UNREADABLE). Test: KeyError, ArrowKeyError, OSError, ValueError (path and value in the text) and the changed-input refusal: no path, no value and no "/srv" in the response (red before the change).
- LOW, done: any other exception in the card (RuntimeError, AttributeError, ZeroDivisionError tested) is card_refused with its type name, and its traceback goes to the server log: the card is optional, and a bug in it must not hide the option results. _lot_ctx keys on the manifest's mtime, ctime and inode (the same cheap stamp as the resolver).

### Demand-limited label on the card (plan Q1, after 0a44225)
- LotSideOut.demand_limited_label: the bill side carries the run's demand-limited label of its scenario when the run covers only the lot's county (the state row is that county's; county rows carry no demand fields, aggregate.py county rows leave them None). A run of several counties, or an unreadable state.json, gives none (never a wrong county's label). W7 shows it under the uncapped label. Tests: the card's label equals the state row's on the bill side, none on today; a planted labelled state row reaches the card; a two-county run gives {} (test_v28b_parcel_card); parcel-page.test +1. The "bill side only" guard is an equivalent mutant (state rows exist only for bill scenarios).
- TEAM NOTE: on a multi-county (statewide) run the card shows no demand label until county rows carry demand fields (aggregate.py county rows); Phase S follow-up.

### A1-2 log blocker (lead 2026-11-22, after 9d3e97a)
- 2ccf773: the summary call, the chosen provider's refusal and the card failure log the error type only (the card adds its failing file:line), never the exception's text, so a key or path in an upstream error reaches no log. Tests: the fixed-sentence test plants a key-like string, a path and a value: none is in the response or caplog; the refused-provider test asserts the canary key and the refused host are not in caplog; the card refusal test asserts no path or value in caplog. Every log call this branch added was checked (summary cache, card refused, card failed, summary call, provider refused): all name types only.

### Checker fixes on a7c41c2 (lead 2026-11-22, tests first, each mutant killed)
- lot._resolver: the rules and baseline input hashes are checked on every call, not only on a cache miss. A hit compares each input's stat stamp (path, mtime_ns, size, inode); a moved stamp hashes the files again; a changed file refuses and leaves the cache. Test: a run copy whose rules input is a tmp file serves a card, the file is edited in place, the next card refuses (mutant "return the hit unchecked" fails it).
- api lot_card: every engine refusal (OSError, ValueError, LookupError with pyarrow's ArrowKeyError, TypeError, ArrowException, duckdb.Error) is card_refused; the inspector keeps its option results, not computed list and sketch, sets card None and says why in the new ParcelPayload.card_note (a sentence; a KeyError-type error names only its type). W7 shows "The parcel card is not shown: <why>". Tests: KeyError, ArrowKeyError and OSError give 200 with the same results (mutant "no LookupError" fails it); parcel-page.test.tsx +1.
- p = 1 - keep^(1/5): the option rule is wrapped to hand back a known keep per draw and slot; p, 1 - (1 - p)^5 = 1 - keep and the units pass-through are checked (mutant p = 1 - keep/5 fails it). The engine fixture's lots have no valid option (p = 0), so the units alone cannot pin it there.
- Two runs on one app: two runs of one project (the registered fit pins seed 42 and 1024 draws, so they differ by benchmarks) get their own lot cache entry, draws and det folders; a repeat reuses the entry (mutant "key without the folder" fails it).
- fitted.registered(): a listed file edited in place drops out, and every file drops out once the protocol is edited (mutant "no stat in the memo key" fails it).
- Allowances TW-w8-light, TW-w8-dark and the w8 tile baselines (4.22, 2.69): lead 2026-11-22 reviewed.

## WP2a PREP: Layers-only Data page (frame W4), lead Q5 (V25b not on main)
What exists (graphify query 4 gave engine layer-test noise; read narrowly instead):
- GET /api/layers (LayerOut: id, name, status, coverage, snapshot {date, sha256, rows}, has_data, steps, problem, known_limits); GET /api/layers/removed, POST /api/layers (LayerForm), DELETE /api/layers/{id}, POST /api/layers/removed/{id}/accept, POST /api/layers/{id}/refresh (sample county only). The app client has listLayers and listRemovedLayers; no layer form or refresh in the app yet.
- Layer statuses (registry.py:85): connected, partial, proposed, stale, missing, invalid. LayerManifest has source_url and license, no publisher name and no found / PROXY / estimate label.
- Frame W4 (/workbench/projects/:id/data?tab=layers, 1440x960): title, the variant line, Layers | Methods tabs, Add a layer, a table (switch, Layer, Source, Version, Used by, Status), a Pending variant card with Create variant run, a Licence check card.

Plan (failing test first each; lazy chunk, no first-route bytes):
1. API (additive): LayerOut gains source_url and license from the layer manifest (None when none). Test: every listed layer's source_url equals its layer.yaml.
2. Page /workbench/projects/:id/data (Layers tab): the table from GET /api/layers. Source: the source_url's host (never an invented publisher); Version: the snapshot date, or "not fetched"; Used by: steps; Status: the registry status word with its problem and known limits as detail. The switch shows state only (on when the layer is active with data), read-only, with the line that turning a layer off makes a variant run, which comes with V25b. No Create variant run button and no Pending variant card in live mode. The Licence check card as in the frame. The Methods tab says it comes with V25b.
3. Figma mode draws the frame's texts, rows and the Pending variant card from the design fixture (that code only in figma mode; measured).
4. Pixel gate W4, axe light and dark at 1440 and 390 px, vitest and e2e.

Questions W4-1 to W4-4: lead approved all as recommended (2026-11-22): source_url host and licence through an additive LayerOut, the registry status word with detail, read-only switches with one V25b line, no Add a layer or Refresh in live mode.

## WP2a BUILT: Layers-only Data page (frame W4), lead Q5 and W4-1 to W4-4
- API: LayerOut.source_url and LayerOut.license from the layer manifest (None without one); test_layers.py +1 (each listed layer's values equal its manifest.yaml).
- Page app/src/workbench/DataPage.tsx (React.lazy route /workbench/projects/:id/data; the sidebar's Data and methods entry now links to it): the Layers table (switch as state only, Layer with Known limits, Source host or "no source recorded", Version "fetched <date>" or "not fetched", Used by, the registry status in a Stamp with its problem), the variant line (lead 2026-11-22: V25b is on main, so it says variant runs are started from b2p run variant or POST …/runs/{run}/variants and this page lists layers only), the Licence check card; tabs Layers and Methods (tablist, arrow keys, ?tab= deep link). Figma mode draws the frame's texts, rows, stamps, Add a layer and the pending variant card from the design fixture. Phone width: the table scrolls in a focusable region.
- Tests written: data-page.test.tsx (4), e2e data-layers.spec.ts (axe light and dark at 1440 and 390, no horizontal scroll, Methods by arrow key).
- Figma mode: DATA_FIGMA holds the frame's sample rows, Add a layer and the pending variant card (texts that are literals in the app are copy, so the design fixture does not carry them); every text is keyed from its literal. app/scripts/workbench-fixtures.mjs gains a w4 builder (the project shell responses), and the fixture transport matches a frame route on its path only (W4's route carries ?tab=layers).
- Pixel gate W4 (FIGMA_REQUIRED=1 B2P_SESSION=V28b): PASS, light 0.058 %, dark 0.105 %, coverage 158/158, geometry, type, text and tiles clean; all five a11y checks green (1.4.10 at 320 px, 1.4.12, 1.4.4, keyboard reach at 320 px, 2.4.11). W7 and W8 stay green (21 passed with W4).
- Gate rules (lead W4-5, tests first, small hunks in e2e/figma/lib/checks.ts and gate.spec.ts): an empty Figma TEXT (characters "") is checked for its box only, not its line count (FigmaNode.characters from strings/); a text-run size compares at float32 precision (Math.fround both sides: 9.295 equals Figma's 9.295000076293945). checks.test +3: an empty TEXT passes in place and still fails moved 3 px; a TEXT with characters still needs its line count; 9.3 against 9.295 still fails.
- Two W4 defects the full vitest run found (I had run only subsets before): DATA_FIGMA carried design-fixture data values (versions, two sources, the variant sentence) into the production bundle (dist fixture-grep), and typed the vocabulary labels PROXY and not computed outside vocab.ts. Fixed: those cells are null in DATA_FIGMA and figma mode reads them from the fixture in node order; the labels come from vocabLabel. routes.test's F7-9 list drops the three routes V28b built (as the e2e did). Full vitest 94 files, 1295 passed.
- allowances.json: TW-w4-light and TW-w4-dark text-width records and tile baselines frame:w4/light 5.5, frame:w4/dark 3.87, measured by app/scripts/measure-text-widths.mjs under the approved method. TEAM NOTE: new entries for review.
- First-route JS 91,414 B gzip (static 90,970; cap 92,160); CSS 22,197 B. W4 is a lazy chunk; the first route gains only its route entry.
- W7 drawer focus (V31, WCAG 2.4.3 and 4.1.3): opening a result moves focus to the drawer heading (tabindex -1), Close returns it to the result that opened it (the result list stays), else to the search box; the refused status sits after the heading. parcel-page.test +1, parcel-lookup.spec +2.


### Not done
- WP2 (Data and methods variants, W4 and W4b) waits for V25b (the variant jobs); lead Q5 2026-11-22: wait for V25b; if V25b is not on main when WP3 is done, build the Layers-only Data page (no variant button, state shown).
- Load flakes seen once each under parallel load and green alone twice: pages.test "remembers the opened project", run-pages "slow input check" (no code of this session).

CARRYOVER: WP2 (variant runs, W4 variant button and W4b Methods) -> V28b (after V25b)
