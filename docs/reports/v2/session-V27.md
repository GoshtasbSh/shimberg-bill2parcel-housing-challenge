This is the report of session V27 (static export of grids and clause levels; workbench exposure rules, ARCH-19 and ARCH-24).
It holds the read-only PREP plan written before GO; no code, test, rule or data changed in PREP.

## PREP plan

Written 2026-11-16 on branch v3/V27 at main fe636472. Sources read: RUNBOOK-v2 lines 655-676 (V27 fence), RUNBOOK-v2 section 4 items 23-24 (lines 996-997), RUNBOOK-v3 line 133 (W16 row) and line 556 (skills), AMENDMENT-A4 lines 12, 23, 42-43, 11-ARCHITECTURE ARCH-18, ARCH-19, ARCH-24 (lines 65, 66, 71) and section 6 items 9 and 11, STATUS rows 337 (V27 venue), 363 (V28 bills dashboard, WD-4).

### Fence (summary)
- Purpose: the judged site is static and read-only; any hosted workbench is locked down (D-2.3, D-4.12; gaps A32, C8, V22).
- WP1 ARCH-19 export: grids and clause levels only, no parcel geometry; 1 km grid in EPSG:5070 named by the state pack; cells with fewer than k residential parcels are suppressed into a total; complementary suppression (total only if >= k parcels and >= 2 cells, else the smallest other cell, deterministic); A13 county with < 2 publishable cells publishes the county total only; A05 two runs of one lock suppress identical cell ids; `synthetic: true` copied only from source entries that carry it.
- WP1 A2 part: methods map once per run, methods_ref on every Figure, "Variants run" ledger (none dropped), at most two method-delta Figures; tested on a fixture variant (real ones come from V25b). WD-4: `make publish` exports each project's `published_run_id` only, plus a static list of published bills.
- WP2 ARCH-24: refuse start on a non-loopback bind without login credential AND TLS; login per TL12; cookie HttpOnly + Secure + SameSite=Strict; CrossSiteGuard stays as a second check; rate limits on login and live evaluate; per-user job quotas; TRUSTED_HOSTS from config; on non-loopback: compile and statewide-job routes 403, wildcard hosts refused at start, CORS only the configured public origin.
- Gate: make test lint bench green; <= 25 MB per run; bench = `make publish` wall, static bytes, live-site first load. Venue: WP1 NAVIGATOR, WP2 CLAUDE (STATUS row 337). No checker spawned in this session (prompt rule).

### File:line map (worktree V27 at fe636472)
- api/b2p_api/app.py:79 `TRUSTED_HOSTS = ("127.0.0.1", "localhost")` (fence said :62; moved). :80 CLIENT_HEADER.
- app.py:144-163 Settings; :170-174 `_check_origins` (wildcard origin already refused); :204-250 load_settings (B2P_API_ORIGINS, A3 county rule :237-241).
- app.py:445-457 HostGuard (exact host list); :460-478 CrossSiteGuard (fence :343-363; moved).
- app.py:806-814 middleware order (BodyLimit, CORS, CrossSiteGuard, HostGuard); :869-873 bind probe on 127.0.0.1; :890-926 main, `uvicorn.run(host="127.0.0.1")` at :926 (fence :658-693; moved).
- api/b2p_api/projects.py:773 POST compile; :845 compile log. runs.py:865-880 POST publish sets `published_run_id` (:877); :378 publish state. jobs.py:224 JobRunner (one FIFO worker), :465 submit (quota hook point).
- engine/b2p/figure.py:244-265 AnswersFile (methods once, methods_ref checked per Figure); :422-440 `answers()`. runhash.py methods_ref. manifests.py:1122 methods_ref field.
- engine/b2p/states.py:183 `metric_crs`, :328 metric_crs(); states/fl.yaml:12 `metric_crs: EPSG:6439` (not 5070). engine/b2p/parcels_view.sql:18 parcel lon/lat (input to binning; never exported).
- Makefile: no `publish` target yet. No grid, cell or suppression code exists anywhere in engine/ or api/. No statewide-job route exists yet (V25 adds it).

### Failing tests to write first
WP1 (engine/tests/test_static_export.py, api/tests/test_publish.py):
1. cell id = floor(x/1000), floor(y/1000) in the pack's grid CRS; CRS read from the pack, not hard-coded.
2. planted one-parcel cell is absent from the export and counted in the suppressed total.
3. complementary: suppressed total published only at >= k parcels and >= 2 cells, else the smallest other cell (tie: lowest cell id) is suppressed.
4. differencing: published cells + suppressed total + county total cannot recover any single suppressed cell.
5. A13: county with < 2 publishable cells publishes the county total only. A05: two runs on one lock give identical suppressed ids.
6. k unset in config refuses the export (no default value in code).
7. no parcel id, lon, lat or geometry key anywhere in the output; `synthetic: true` present only when the source entry has it.
8. <= 25 MB per run; methods map once; every methods_ref resolves; fixture variant appears in the ledger; <= 2 method-delta Figures.
9. publish exports only `published_run_id` per project and writes the published-bills list (WD-4).
10. (after V25) grid point == job Figure byte-equal.
WP2 (api/tests/test_exposure.py): start refused on 0.0.0.0 without credential + TLS; 401 without login; cookie flags; 429 after the login and evaluate limits; N+1th job refused; non-loopback compile and statewide-job routes 403; wildcard TRUSTED_HOSTS refuses start; foreign-origin CORS preflight refused; CrossSiteGuard still refuses when exposed and logged in.

### Interfaces assumed from unmerged sessions
- V25 (worktree V25 at main, no commits yet): grid and cache entries as files with lever id, 3-5 clause levels, per-cell or per-county values, `lock_sha`, and `synthetic` only when built on a synthetic store; a job Figure for any grid point; the statewide amendment-job route path; the posix_spawn run lane with a submit point that can carry a user id. Assumed: grid values keyed by county FIPS plus residential parcel points, so V27 bins and suppresses at export time.
- V25b: real variant Figures in the AnswersFile format (figure.py:244); V27 tests only a fixture variant.
- V28: static DataSource adapter reads the ARCH-18 split (shell + per-county + per-grid files). Assumed layout: `publish/<run_hash>/shell.json`, `counties/<fips>.json`, `grids/<lever>.json`, plus `publish/bills.json`. V28 may rename; V27 keeps it one module constant.

### BUILDABLE NOW
- WP1a: pure suppression module (new engine/b2p/grid_export.py) and tests 1-8 on tiny synthetic fixtures; plus a `grid_crs` field in engine/b2p/states.py and states/fl.yaml (if Q2 = yes). No V25 input needed; none of V20, V11e, V21, V34 edits these files (checked with git diff main...HEAD in each worktree).
- WP2a: exposure rules in api/b2p_api/app.py (non-loopback refusal, TRUSTED_HOSTS from config, wildcard host refusal, CORS public origin, compile 403, login + cookie + rate limit) once TL12 is answered. app.py is not touched by any active session.
- Not now: test 9 and the `make publish` target (V34 edits Makefile; wait for its merge), test 10, statewide-job 403 and per-user quotas (need V25 routes and run lane).

### Risks
- V25 grid format differs from the assumption: binning moves to V25 output or V27 adapts; keep the suppression function input-agnostic (cell id, parcel count, value).
- k NOT FOUND until counsel answers: the export refuses without it; tests use a fixture k, labelled fixture.
- FL pack CRS is EPSG:6439, ARCH-19 says EPSG:5070: needs a separate grid CRS field (Q2).
- "Residential parcel" for the k count depends on the DOR land-use code list (RUNBOOK-v2 section 4 item 26, NOT FOUND, V29).
- Shared Mac load 19.6 at PREP: benches are builder timings, not judged.
- V25 also revises jobs.py and runs.py: WP2 quota work must land after V25 to avoid conflicts.

### TEAM LEAD questions (lead decides per A4 line 42), with recommendations
- Q1 TL12 judged site: static and read-only, built by `make publish`, no API on the judged host. Recommended: yes (D-4.12).
- Q2 Grid CRS: add pack field `grid_crs: EPSG:5070` beside `metric_crs: EPSG:6439`. Recommended: yes (ARCH-19, FA6).
- Q3 Login method: password login per named user, hashed with argon2id via argon2-cffi. PyPI page read 2026-11-16: licence "MIT", version 25.1.0 (2025-06-03). Hashes live in a credential file outside the repo, set by the team lead, never pasted into a session. Recommended: approve argon2-cffi 25.1.0. Alternative: no exposed workbench at all (WP2 builds only the refusal rules).
- Q4 Rate limits and quotas: in-process limiter, standard library, no new dependency; values in config, declared before launch. Suggested starting values, four limits, each `estimate` (no source): login 5 per minute per client, live evaluate 60 per minute per user, 1 concurrent job per user, session 8 hours. The 1 concurrent job matches the single FIFO worker, jobs.py:224.
- Q5 Export layout: as in "Interfaces" above, one module constant shared with V28. Recommended: yes.
- Q6 Order: build WP1a and WP2a now; `make publish`, grid == job test and quotas after V34 and V25 merge. Recommended: yes.

### OTHER-TEAM (listed, not decided)
- Set k with counsel (11-ARCH section 6 item 11, D-2.3). Not decided here.
- Login credential setup by the team lead (never pasted into the session).
- Hosting and any push of the judged site; repo public flip.
- Residential DOR land-use code list (V29, section 4 item 26) if counsel ties k to it.

## GO and STEP 0

GO V27 from the project lead, 2026-11-16 (LEAD DECISION, delegated; STATUS row "A-wave prep answers"): Q1-Q6 yes as recommended; build WP1a and WP2a only. Merged main 5488aaf9 into v3/V27.

STEP 0 `make test lint` under the full-test lock (lock 01:44 to 02:04 EST, load 41.95 at start): 5994 passed, 18 skipped, 1 failed. The failure is the timing test `engine/tests/test_simulate.py::test_one_thousand_draws_on_the_sample_take_under_two_seconds` ("1,000 draws took 2.290 s", limit 2.0 s), on unchanged main code. Re-run alone at load 8: passed 3 of 3 (3.53 s, 2.98 s, 2.85 s wall per pytest run). `make lint` rc 0. Read as a load flake, not a code failure; the end-of-session full run checks it again.

## WP1a BUILT (static grid export core, ARCH-19)

Tests first: engine/tests/test_grid_export.py (28 tests) failed at collection (no module), then passed after the build (28 passed).

Built:
- engine/b2p/grid_export.py (new): `cell_index` (floor of metres / 1000), `bin_points` (EPSG:4326 to the grid CRS, pyproj), `index_cells` (one packed 1-D key per parcel, built once per data lock), `aggregate_indexed` and `aggregate` (np.bincount sums), `suppressed_mask` and `suppress` (cells under k hidden; then the smallest other cell, lowest (ix, iy) on a tie, until the hidden cells cover >= k parcels and >= 2 cells; a county with < 2 publishable cells publishes its county total only), `export_grid` (lever, level, lock_sha, grid_crs, cell_m, k, counties; `synthetic` copied only when the source carries it), `run_bundle` (each methods map once keyed by methods_ref, Figures must resolve, "Variants run" ledger of every variant in id order, at most two method-delta Figures each naming a ledger variant), `dumps` (compact sorted JSON, NaN refused), `load_config` and `PublishConfig.required_k`.
- assumptions/publish.yaml (new): `k: null`, labelled NOT FOUND, set by the team lead with counsel. Every export refuses while it is null; k below 2 is refused.
- engine/b2p/states.py: optional pack field `grid_crs` and `states.grid_crs(pack)` (projected-in-metres check, refuses a pack naming none); `_checked_crs` names the field in its message. states/fl.yaml: `grid_crs: EPSG:5070` (EPSG dataset https://epsg.org/crs_5070/, accessed 2026-11-16; pyproj names it "NAD83 / Conus Albers", projected, metres).

Fence tests covered: 1 cell index and grid CRS from the pack (5070 for fl, missing and geographic refused, lon/lat binning, per-cell sums); 2 planted one-parcel cell absent and inside the suppressed total; 3 complementary suppression incl. tie rule and two small cells pulling a third; 4 differencing (planted 1, 2 and 4 parcels: hidden sum spans >= 2 cells and equals no single hidden cell); 5 A13 county-total-only and A05 identical hidden ids across levels and input order; 6 k unset, 0, -1, 1 refused, committed config refuses, k read from a file; 7 no parcel id, lon, lat or geometry key, synthetic only from source; 8 methods once with refs resolving, unresolved ref refused, ledger keeps all 4 variants, 3 method-deltas refused, delta naming no ledger variant refused, 25 grids from 300,000 points in 4.7 MB (budget 25 MB).

Bench (builder timing, not judged; shared Mac, load 9.9 to 10.4): 25 lever grids from 300,000 fixture points, 5 runs. First build (2-D np.unique per grid): median 9.278 s. After packing the cell key into one int64 and building the index once per lock: median 0.575 s (min 0.457 s), 4,713,561 bytes. The 2-D path was replaced in the same WP; `test_index_cells_matches_a_2d_unique` proves the packed key gives the same cells and inverse. No existing engine stage changed (the state pack gains one optional field), so `make bench` stages are not touched.

Checks: targeted pytest (grid_export, states, geo, datalock) green; ruff, ruff format, mypy on the changed files clean; `make guard` rc 0.

Not in WP1a (waits as planned): `make publish` target and WD-4 publish list (V34 edits the Makefile), grid point == job Figure (V25).

## WP2a BUILT (workbench exposure rules, ARCH-24 a-d and f, without quotas)

Tests first: api/tests/test_exposure.py (22 tests) failed at collection (no module `b2p_api.exposure`), then passed after the build (22 passed).

Built:
- api/b2p_api/exposure.py (new): `check_exposure` (a non-loopback bind is refused without a credential file, without both TLS files, without an https public origin; wildcard trusted hosts refused always), `check_credential_path` and `load_users` (file outside the repo, mode 600 or tighter, JSON `{"users": {name: "$argon2id$..."}}`, 1 to 100 users), `Sessions` (argon2id verify; an unknown user is checked against a decoy hash so timing does not tell which names exist; token = 32 random bytes, only its sha256 is kept; expiry per session; at most 1000 live sessions), cookie `b2p_session` with `Path=/; HttpOnly; Secure; SameSite=Strict`, `SlidingWindow` limiter, middlewares `ExposureGuard` (403 `not_on_exposed_server` on `/api/projects/{id}/compile...` when the bind is not loopback), `AuthGuard` (401 `login_required` on every path but `/api/health` and `/api/login` once a credential file is set; user put in scope state), `RateLimit` (429 `rate_limited` with Retry-After: login per client address, live evaluate per user).
- api/b2p_api/app.py: Settings gains bind_host, trusted_hosts, credentials, tls_cert, tls_key, public_origin, login_per_min, evaluate_per_min, session_hours; load_settings reads B2P_API_HOST, B2P_API_TRUSTED_HOSTS (replaces the TRUSTED_HOSTS constant, which stays as the default), B2P_API_CREDENTIALS, B2P_API_TLS_CERT, B2P_API_TLS_KEY, B2P_API_PUBLIC_ORIGIN, B2P_API_LOGIN_PER_MIN, B2P_API_EVALUATE_PER_MIN, B2P_API_SESSION_HOURS (1 to 24). create_app runs check_exposure first; CORS and CrossSiteGuard use only the public origin when exposed; HostGuard uses the configured hosts; CrossSiteGuard stays as the second check (test: a logged-in write without the client header still gets 403 cross_site). Login and logout routes are kept out of the OpenAPI schema, so app/src/api/openapi.json and types.ts (edited by V11e and V21) do not change; V28 adds the login screen. `serve` binds B2P_API_HOST and passes the TLS files to uvicorn; the port probe uses the bind host.
- Values (lead decision Q4, four limits, all `estimate`, no source, declared before any launch): login 5 per minute per client, live evaluate 60 per minute per user, 1 concurrent job per user, session 8 hours. The job limit is enforced in WP2b (carryover).
- Dependency: argon2-cffi 25.1.0 added to api/pyproject.toml with `uv add` (licence MIT, PyPI page read 2026-11-16). It pulls argon2-cffi-bindings 26.2.0 (MIT), cffi 2.1.1 (MIT-0) and pycparser 3.12 (BSD-3-Clause), licences read from the installed package metadata; the licence lines are a comment beside the dependency. uv.lock and engine/b2p/uv_lock.sha256 (`make uv-lock-digest`) updated.

Fence tests covered: start refused on 0.0.0.0, a LAN address, :: and a host name without credential, without TLS, and without an https public origin; wildcard host refused at start and in load_settings; credential file readable by others or inside the repo refused; non-argon2id hash refused; 401 without login (health stays open); wrong password and unknown user 401; forged cookie 401; cookie flags; logout ends the session; 429 after the login limit and after the live evaluate limit (a stand-in evaluate route, V25 owns the real one); sliding window frees after 60 s; exposed compile and compile log 403, loopback compile not blocked; exposed CORS preflight: foreign origin and localhost:5173 get no allow header, the public origin does; exposed host not in config 400; `serve` passes host and TLS files to uvicorn.

Checks: api/tests (all files) plus test_treehash: 430 passed, 1 skipped, then 1 failure in `test_tool_check_exits_1_on_mismatch_and_write_fixes_it` at load 14.8; re-run alone 3 of 3 passed and the whole file 20 passed (a uv subprocess under load; the end-of-session full run checks it again). ruff, ruff format and mypy clean on api/.

Bench (builder timing, not judged; load 10.6): GET /api/health through the whole middleware stack, 2000 requests x 5 runs, median us per request, alternating before (ebdca3e2 app.py) and after: before 2271.8 and 1756.5, after 1697.1 and 1152.2. Load noise is larger than any difference; no slowdown seen. The two added middlewares do one dict lookup and one regex search per request when login is off.

Not in WP2a (waits as planned): per-user job quotas (ARCH-24 (e)) and the statewide-job 403 need V25's run lane and routes (WP2b).

## END (this GO: WP1a and WP2a only)

### DONE
- WP1a static grid export core (ebdca3e2): engine/b2p/grid_export.py, engine/tests/test_grid_export.py, assumptions/publish.yaml, engine/b2p/states.py, states/fl.yaml.
- WP2a workbench exposure rules (bd536b06): api/b2p_api/exposure.py, api/b2p_api/app.py, api/tests/test_exposure.py, api/pyproject.toml, uv.lock, engine/b2p/uv_lock.sha256.

### NOT DONE
- WP1b: the `make publish` target, writing each project's `published_run_id` export and the published-bills list (WD-4), the export file layout on disk, and the `make publish` wall, static bytes and first-load bench. Waits for V34 (it edits the Makefile). CARRYOVER -> V27 (resume).
- WP1c: grid point == job Figure byte-equal, and real grid input. Waits for V25. CARRYOVER -> V27 (resume).
- WP2b: per-user job quotas (ARCH-24 (e)) and the statewide-job 403. Waits for V25's run lane and routes. CARRYOVER -> V27 (resume).
- Q2 binding note for WP1b (lead round 1): `k: null` must block every publish path, not only `export_grid`. WP1b adds one test per path (CLI, API route if any, `make publish`) that refuses while `assumptions/publish.yaml` has `k: null`, and a test that no export file is written on refusal.
- Independent checkers (Spatial Data Scientist, AI-Generated Code Security Auditor) not run: this prompt says not to spawn one. The lead's gate runs them.

### BUGS
- None found in existing code. One slow first build of my own code (2-D np.unique per grid, 9.278 s for 25 grids) was replaced in WP1a by a packed 1-D key built once per lock (0.575 s). `test_index_cells_matches_a_2d_unique` covers it.

### BENCH
All are builder timings on the shared Mac and are not judged. Baseline parent: main 5488aaf9 merged at ebdca3e2's parent.
- Grid export, 25 grids from 300,000 synthetic points, 5 runs: first build 9.278 s median, then 0.575 s median. Kept the faster version.
- API request, GET /api/health through every middleware, median us per request: before 2271.8 and 1756.5, after 1697.1 and 1152.2 (load 10.6). Noise is larger than the difference and no slowdown was seen. Kept.
- No existing engine stage changed, so `make bench` was not run.

### NUMBERS
Every figure is from a synthetic fixture: 300,000 points, 25 grids, 4,713,561 bytes (budget 25 MB). k = 5 is a fixture value only. The real k is NOT FOUND (counsel). The four limit values (login 5 per minute, evaluate 60 per minute, 1 concurrent job per user, session 8 hours) are `estimate`s.

### CHECKS
- STEP 0 at load 42: 5994 passed and 1 timing flake (test_simulate, 2.29 s against a 2.0 s limit; passed 3 of 3 alone). Lint rc 0.
- Final `make test lint` under the lock (03:13 to 03:27 EST, load 11.3 at start): pytest 6045 passed, 18 skipped, 0 failed. Vitest: 762 passed, 20 skipped, 3 failed. The failures were findBy timeouts in src/workbench/review-page.test.tsx (2) and src/workbench/run-pages.test.tsx (1). No app file is in this diff. Both files re-run alone at load 27: 56 of 56 passed. `make lint` rc 0 after that. `make guard` rc 0 before each commit.
- Fence gate items for this GO: WP1a tests 1-8 pass; WP2a tests for (a) (b) (c) (d) (f) pass, except the statewide route; (e) quota is open (WP2b).

### FOR THE TEAM LEAD
- TEAM NOTE: set k with counsel (OTHER-TEAM). Until then `assumptions/publish.yaml` holds `k: null` and every export is refused.
- TEAM NOTE: credential file (OTHER-TEAM). To expose a workbench, the team lead writes a file outside the repo with mode 600 holding `{"users": {"<name>": "<argon2id hash>"}}` and sets B2P_API_CREDENTIALS, B2P_API_TLS_CERT, B2P_API_TLS_KEY, B2P_API_PUBLIC_ORIGIN (https), B2P_API_HOST and B2P_API_TRUSTED_HOSTS. Never paste them into a session. Declare the four `estimate` limits (login, evaluate, 1 concurrent job, session 8 hours) before any launch.
- Counts vs values: residential counts per cell can be rebuilt from the public parcel roll, so small-cell suppression mainly protects model values. A shown value bounded by a count could still narrow a hidden value. For counsel with k (OTHER-TEAM).
- Limit: an attacker who knows the hidden cell ids and replays the whole rule can still pin a count in rare tables (seed 37, k = 2). The audit follows the lead's spec attacker (published numbers and bounds only).
- A workbench behind a proxy must use the credential file; an open loopback server refuses proxied requests with 403 `proxied_without_login`.
- Login and logout are kept out of the OpenAPI schema, so V28 needs no regenerated types to add the login screen. V28 should know the route is POST /api/login {user, password}, answered with 204 and the cookie.

### NEXT
After V34 and V25 merge, start V27 (resume) for WP1b, WP1c and WP2b. Then the lead's gate with both checkers and the judged bench.


## Lead checker round 1 (2026-11-16): FAIL, fixed

Each item was fixed test first; the lead's re-check on f28fd8c1 and 17a80113 was PASS (brute-force attacker over 12,000 random tables: 0 pins; the /compile/log mutant fails).

- B1 non-finite coordinates (f28fd8c1). `cell_index` refused nothing and cast NaN or inf to a real cell. Now `cell_index` refuses NaN or inf with ExportRefused. `index_points` keeps such parcels out of every cell. They are counted in the county's `no_coordinates` ledger row and added to the suppressed and county totals, so the grid total still equals the all-parcel total and cannot be differenced against county Figures. The row withholds the count when it is 1 to k - 1 (`under_k: true`), and the audit treats a withheld count as an unknown part. Tests: NaN, inf and -inf refused in x and y; the lead's probe D gives one cell "500_300" with 5 parcels and 2 in the row, and no "0_" cell; all coordinates missing gives total-only; a withheld row joins the suppressed total.
- B2 complementary suppression undone by subtraction (f28fd8c1). New `pinned()` audit: the attacker knows k, every published number, and the rule's bounds: a hidden cell holds 0 to k - 1 parcels, or k up to the smallest shown cell, and at least one hidden part is under k. `_complete` hides the next smallest shown cell while any count under k is pinned. On the lead's fixture 1, 5, 5, 20 (k = 5), {1, 5}, {2, 4} and {3, 3} all fit the published numbers, so nothing is pinned and the output is unchanged. Tests: the fixture; a pinnable table (k = 2, hidden {1, 2}, smallest shown 2) is flagged; a table needing a third hidden cell gets it; 60 random tables plus 30 with a withheld row, each checked by a brute-force enumerator independent of `pinned()`.
- Limit (recorded, not fixed): an attacker who also knows the hidden cell ids and replays the whole algorithm on candidate tables can still pin a count. Example: seed 37 of my first test, k = 2, cells 3, 3, 1, 0, 5. The lead's spec defines the attacker from the published numbers and the bounds only, so the test follows that spec. Residential counts per cell can also be rebuilt from the public parcel roll, so the protected quantity is the model values, not the counts. See FOR THE TEAM LEAD.
- R3 one plan per lock (f28fd8c1). `plan_suppression` builds a `SuppressionPlan` once from the residential counts. `export_grid(source, counties, plan, crs)` applies it, and `SuppressionPlan.apply` refuses a level whose cells or counts differ from the plan. Tests: a refused level, and one plan giving identical ids over 5 levels.
- Q1 global ids and split cells (f28fd8c1). Cell ids are the EPSG:5070 index (origin fixed, not per county). A cell split by a county line is hidden in every county once any county hides it, repeated to a fixed point. Each county piece must itself hold >= k parcels, so the merged cell does too. Publishing a piece of 1 parcel because the merged cell reaches k would expose that parcel, so I applied the k check to every piece, which also covers the merged count. No merged cell is published (blocked until counsel). In the audit, jointly hidden cells are unbounded parts. Tests: the global id, joint hiding across two counties, a piece under k hidden though the merged cell reaches k, a county given twice refused.
- R1 weak argon2id parameters (17a80113). `load_users` reads `argon2.extract_parameters` and refuses memory below 19456 KiB or time cost below 2 (OWASP Password Storage Cheat Sheet minimum, read 2026-11-16). Tests: m=8192/t=1, m=8192/t=3 and m=19456/t=1 refused; m=19456/t=2 accepted.
- R2 every route 401 (17a80113). The test lists every (method, path) from `app.routes`, flattening FastAPI 0.141 included routers, and expects 401 without login for all but the exact OPEN_PATHS. 44 cases. The mutant that exempts `/compile/log` fails `[GET-/api/projects/x/compile/log]`.
- Q3 proxy in front of an open loopback server (17a80113, f2ed0809). With a loopback bind and no credential file, a request carrying a proxy header, or a Host that is not 127.0.0.1, localhost or ::1, gets 403 `proxied_without_login`. Headers checked: X-Forwarded-For, Forwarded, X-Real-IP, Via, X-Forwarded-Host, X-Forwarded-Proto, True-Client-IP and X-Original-Forwarded-For, matched case-insensitively. A proxy deployment must use the credential file; this is said in the error text and in the ExposureGuard docstring. Tests: each header, two in other letter case, a trusted non-loopback host, and a proxy header allowed once login is on.
- Q2 binding note for WP1b: see NOT DONE below.

## Lead checker round 2 (2026-11-16): follow-ups, fixed

- (a) Five more proxy headers (f2ed0809). Test first: 6 of the new cases failed, then all 83 exposure tests passed.
- (b) Pin-audit cost (10a3a032). The bounded cells' counts form one interval 0..most (primaries and complements meet at k), so the sums of n cells are an n-fold sumset of at most two intervals. `pinned()` now computes it with interval arithmetic and binary powering, O(k log n) per check, instead of a bitset per sum. I did not make the bitset DP incremental: "most" grows each time a shown cell is hidden, which changes every part's range, so a per-cell update would not be exact. Same answers: the first bitset version is kept in the tests as `_pinned_reference`. 4,000 random inputs agree, and 12 random two-county plans (with withheld rows and split cells) are identical under either audit. Mutant `bounded - 1 -> bounded` fails both tests.
  Builder timings, not judged, plan_suppression median:
  - Synthetic 4,000 cells, k = 25, geometric counts (115,806 counted): before 2.049 s (load 9.2), after 0.002 s (load 11.1).
  - Synthetic 3,000 cells, k = 50 (87,544 counted): before 13.725 s, after 0.001 s.
  - Real Alachua grid (scratch store, co_no 11, 107,934 parcel points, 0 without coordinates, 2,354 cells; project + index 0.193 s). Counted unit is every parcel point, a timing stand-in, not the engine's residential base. k = 10: 1,128 cells under k, 1,226 shown, plan 0.9 ms (old 0.028 s). k = 25: 1,662 under k, 692 shown, plan 1.0 ms (old 0.534 s). Hidden cells identical old and new. With DOR use codes 000-009 as the counted unit (proxy only, 90,707 parcels): k = 10 0.9 ms, k = 25 1.1 ms.

## Merge and final full run (2026-11-16)

- Merged main 27f36336 (V11e, V27a-FIX, V28) at 528a08b2, no conflicts. After the merge: grid and states tests 147 passed, exposure tests 83 passed, `make lint` rc 0.
- Full `make test lint` under the lock on 528a08b2 (lock taken 10:56 EST, run ended about 12:17 EST; the Claude app closed mid-run but the run and its lock wrapper kept going and released the lock). Load averages 33 to 64 on 8 cores.
  - pytest: 6342 passed, 18 skipped, 0 failed (1:19:32).
  - vitest: 903 passed, 20 skipped, 3 failed: findBy or 5 s timeouts in src/pages/public/pages.test.tsx, src/pages/results/why.test.tsx and src/workbench/review-page.test.tsx. No app file is in this branch's diff against main. Each file re-run alone at load 21 to 25: 8/8, 8/8 (1 skipped) and 32/32 passed. A whole-suite re-run at load 18 to 20 failed 3 different tests (review-page 2, run-pages 1), which also pass alone, so the failures follow load, not code.
  - `make test` stopped before lint, so `make lint` was run alone after: rc 0.
- Not green as one run. The lead decides whether to accept it or to re-run the full suite at lower load.

- Merged main ed85038b (V29) at c641dfff, no conflicts. `pnpm -C app e2e` alone (12:25 to 12:27 EST, port 4391 and 8000 free, load about 22): 157 passed, 44 skipped, 1 failed. The failure was results.spec.ts D2b (desktop-1440x900): the county table rows were not visible within 5 s. Re-run alone: 1 passed. No 403 and no `proxied_without_login` in the log. The vite proxy (`changeOrigin: false`, no `xfwd`) sends no X-Forwarded headers and keeps Host 127.0.0.1:4391, which the guard reads as loopback. So Q3 does not block the preview flow, and no change was needed.

## WP2b rate-limits carryover BUILT (2026-11-19, lead CONTINUE 20:25 EST)

Merged main 963d038f at c787a713 first. The fit_notes label in the export waits for V21's merge and is not in this commit.

- Per-user job quota (ARCH-24 (e), ARCH-16). With login on, a user holds at most `jobs_per_user` queued or running jobs. The next submit is refused 429 `job_quota` before anything is saved or queued. Default 1 (`estimate`, no source, matches the single FIFO worker), set by B2P_API_JOBS_PER_USER (at least 1). Without login there is no user and no quota, so the local single-user flow is unchanged.
- How: AuthGuard sets `exposure.CURRENT_USER` (a context variable) for the request and resets it after; the threadpool copies it into sync handlers. `JobRunner.submit` reads it and reserves a slot under the runner lock (`_reserve`), so two parallel submits cannot both pass. Slots live in memory only: a restart already ends every queued or running job. A failed save gives the slot back. One check covers every job route (run, compile, calibrate, layer refresh). The global layer refresh has no project and counts against the user who submitted it.
- Tests first (api/tests/test_job_quota.py, 8): the default is 1 and the config value is read, 0 refused; the second job of a user is refused 429 job_quota while another user still queues; an ended job frees the slot; a queued job counts and cancelling it frees the slot; a refused job is neither queued nor saved; a quota of 2 allows 2; no user, no quota (3 jobs queue); a logged-in HTTP request carries its user to the quota and nothing leaks after the request. Before the code: collection failed (no JOBS_PER_USER). Mutants: `>=` to `>` fails 5 tests; dropping the AuthGuard context fails the HTTP test.
- Not built: the statewide-job 403 (ARCH-24 (f)). No statewide-job route exists on main yet; it joins `EXPOSED_403` in exposure.py when V25's routes merge.
- Checks: test_job_quota, test_jobs, test_exposure, test_runs, test_layers, test_exports: 222 passed (load 25 to 63). `make lint` rc 0. No full suite (targeted only, per the lead).
- Bench: API only, off the simulate path, no engine stage touched. Without login a submit adds one context-variable read; with login, `_reserve` walks the live job map (at most the queued and running jobs) under the lock. Not timed.
- The four `estimate` limits are now all in config: login 5 per minute, live evaluate 60 per minute, 1 job per user, session 8 hours.

## WP1b core BUILT (2026-11-19, lead GO: Makefile-free part)

- `engine/b2p/publish.py` (new): `publish_site(workspace, out, config, run_files)` writes the static site: `bills.json` (the published-bills list, WD-4: project_id, title, label, run_id), `runs/<run_id>/` for each project's `published_run_id` only, and `publish.json` (site_version, k, runs) written last as the complete-site mark. Layout names are module constants (lead decision Q5) for V28's static adapter.
- Refusal order (Q2 binding): k first. While `assumptions/publish.yaml` has `k: null`, or k < 2, it refuses before the workspace is read and before anything is written. Then it refuses an out folder that is not a publish folder, a bad project or run id (path escape), a published run whose folder is missing, and a run id published twice. The site is built in a sibling temp folder and swapped in with `b2p.io.swap_dir`, so a refusal or crash never leaves half a site and never touches the previous one.
- `b2p publish --workspace --out [--config]` (engine/b2p/cli.py): refusals go to stderr with exit 1; the default config is the repo file.
- Q2 paths: CLI and module refuse (tested). No API route writes the site: runs.py POST publish only sets `published_run_id`, it exports nothing. `make publish` waits for V34; it must call this CLI so the same refusal holds, with its own refusal test then.
- Not in this core: the run payload (grids and Figures, WP1c, after V25). Until then each run folder holds only `source.json`. `run_files` is the hook WP1c fills. The `make publish` target and its bench (wall, static bytes, first load) wait for V34.
- Tests first (engine/tests/test_publish.py, 12): k null refuses with and without a workspace, out not created; CLI exit 1 with the reason; default repo config refuses; a refusal leaves the previous site byte-identical; k = 1 refused; only published runs go out; the bills list; missing run folder refused; path-escape run id refused; a foreign out folder never replaced; two publishes byte-identical with no temp leftovers; CLI success with a fixture k (5, fixture only). Before the code: collection failed (no b2p.publish). Mutant: k check moved after the selection fails 1 test.
- Checks: test_publish, test_cli, test_grid_export: 147 passed; all test_cli files plus these: 255 passed. `make lint` rc 0 (call_lint made me use b2p.io.swap_dir instead of raw renames). No full suite.
- Bench: new code, off the simulate path, no engine stage touched. Not timed; the `make publish` bench waits for V34.

## WP2b checker fix (2026-11-19, lead checker PASS on 83b3ce5d, 127 tests, one fix)

- Lockout at a small B2P_JOB_RECORDS_MAX: `_prune` dropped an ended job's record but left its `_owner` entry, and `_reserve` read the missing record as a job still being saved, so the user stayed at quota. `_prune` now pops `_owner` for each pruned id under the same lock. Test first: `test_a_pruned_record_never_locks_its_user_out` (records max 1, ana's job then ben's end with no submit between, ana's record is pruned, ana submits again) failed with 429 job_quota before the fix and passes after.

## WP1b core checker edges (2026-11-19, lead checker PASS on 37a20076, four edges)

Each one had a failing test first (7 cases red, then 19 of 19 in test_publish.py pass):
- (1) Out and workspace may not nest (the same folder, out inside the workspace, or the workspace inside out), because the swap replaces out whole and could remove the workspace. `_no_nesting` checks the resolved paths after k and before anything else.
- (2) Ids use `fullmatch`, so `run-f1` followed by a newline is refused as a bad run id (`match` with `$` accepted a trailing newline).
- (3) A malformed project.json (bad JSON, empty, a list, a string) is refused with ExportRefused naming the file, not a traceback.
- (4) The duplicate run id check uses casefold: Run-X and run-x are one folder on a case-insensitive disk (the macOS default).
Checks: test_publish, test_cli, test_grid_export 154 passed; `make lint` rc 0.

## Dropbox outage restore (2026-11-22)

The 2026-11-21 Dropbox outage wiped .git and the worktrees. The replay rebuilt this branch's four commits from Write calls only, so it brought back the new files in their first versions and the STATUS rows, but none of the edits to existing files: the quota code in app.py, exposure.py and jobs.py, the publish CLI in cli.py, swap_dir and the four edges in publish.py, the later test edits, and these report sections. I re-applied each edit from this session's transcript, in the original order, as one restore commit per lost commit. The prune test and the edge tests failed again before their fixes (429 job_quota; 7 red), as the first time. The missing commit c01e4057 (merge of main ed85038b and the e2e run) needs nothing: its report line is already in main's copy of this file.

## Checker on 884331c (2026-11-22): two tests added

The lead's checker found the code complete with no real bugs, and two code paths untested. Both tests now exist; each passed on the current code and fails under a mutant:
- `test_a_failed_save_gives_the_slot_back` (api): `_save` raises OSError (full disk); the same user's next submit is not 429 and runs. Mutant: dropping the except-pop in `JobRunner.submit` fails it.
- `test_a_crash_mid_build_leaves_the_previous_site_and_no_temp_folder` (engine): `run_files` raises on the second run; the previous site is byte-identical, and no `.site.tmp-*` or `-old` sibling is left. Mutants: dropping the temp-folder cleanup fails it; building straight into out (no temp folder) fails it.
Checks: test_job_quota 10 + test_jobs 36 = 46 passed; test_publish 20 passed; ruff and mypy clean on both files. NOTICE stale is a main issue (the lead regenerates it on main).

## WP1b rest and WP1c (lead GO 2026-11-22, after V34 and V25 merged)

Merged main 4cad5d5 (fast-forward; main already held V27 at 5875cc0). Tests first.

What is built:
- `make publish` (Makefile, in .PHONY): one recipe line, `uv run b2p publish`, with PUBLISH_WORKSPACE (default workspace), PUBLISH_OUT (default publish, now in .gitignore) and PUBLISH_CONFIG (default the repo publish.yaml). So the k refusal of the CLI holds for make too (Q2 binding).
- WP1c run payload: `b2p.publish.run_payload` is the default `run_files`. Each published run gets `runs/<run_id>/run.json`, which is `grid_export.run_bundle` of the job's own Figures (`answers_from_run` of the run folder, `model_dump(mode="json")`, dumped unchanged), plus source.json.
  - A damaged run folder (manifest, state or counties) is refused as ExportRefused naming the run, not a traceback. The previous site is untouched.
  - A run over RUN_BYTES_MAX (25 MB, ARCH-19) is refused before anything is written.
- Bench case `bench/publish_site.py` (by hand: `uv run python -m bench.publish_site`, B2P_DATA_DIR unset):
  - seeds the synthetic sample in a temp folder, runs one real run job through the API and publishes it with the publish route;
  - times publish_site with a fixture k over warm repeats;
  - reports static bytes, the largest run folder and first load (bills.json, publish.json and the first run.json; app bundle not counted, V28's).
  - Stamped synthetic, k fixture, judged false. Written, not judged: the lead judges it in the quiet window.
  - Builder smoke run (16 draws, 2 warm, load 15.5, not judged): wall median 7.2 ms, 5,328 static bytes, first load 5,264 bytes.

Tests (engine/tests/test_publish_run.py 9, bench/tests/test_publish_site.py 6, test_publish.py 20 kept):
- published Figures equal the job's Figures byte for byte on a real run of the synthetic sample store (run_simulation, 16 draws); run_hash, methods map once, empty Variants run ledger;
- payload deterministic; size cap refused with nothing written; 3 damaged-file cases refused;
- `make publish` target calls the CLI; `make publish` refuses while k is null (NOT FOUND, nothing written); `make publish` with a fixture k writes the site.
- test_publish.py now patches run_payload to a source-only stub (its run folders are stubs).
- The make tests use `close_fds=False` (posix_spawn): after the in-process run fixture a forked child segfaults before exec on macOS (seen: `make -v` exit -11).

Mutants (each failed the tests, then reverted): Figures reversed (1 failed), size cap removed (1), damaged-folder catch removed (3), make recipe without the CLI (3).

Checks: test_publish, test_publish_run, test_grid_export, test_cli 164 passed; bench/tests 178 passed; ruff and mypy clean; `make lint` rc 0 (NOTICE now current on main). No full suite or e2e (lock rule; the lead's A/B may hold it).

Bench (performance first): new code off the simulate path; no engine stage changed, so `make bench` stages are not touched. Before/after: none to compare (publish had no payload); the new case above is the baseline the lead judges.

FOR THE TEAM LEAD
- Not built: lever grid points. "grid point == job Figure" needs the lever grids and clause levels (V25 WP1 evaluate and WP3 `engine/b2p/levers.py`, `test_grid_point_equals_job_figure`). Main has only V25 BN-1 to BN-3 (live worker shell, standby run child, api_p95). So the grid point built now is the published run itself, and its Figures are byte-equal to the job's. Each lever grid point joins `run_files` when V25 WP3 (or V25b) lands.
- Statewide-job 403 (WP2b) still waits: no statewide-job route is on main (exposure.EXPOSED_403 holds compile only).
- k stays null (OTHER-TEAM, counsel). `make publish` on the real repo refuses until then.

## fit_notes label in the export (lead GO 2026-11-22, after V21 merged 9d49a68)

Merged main 9d49a68 at 2994fb9 first. Tests first.

What is built (engine/b2p/publish.py run_payload):
- run.json carries `fit_notes`: the run manifest's list, unchanged (V21: "<fips> <class>: no fit-year starts, adds 0 units in K of N draws"). The list is empty when every class fits; it is never dropped. The Figures stay byte-equal to the job's (the notes sit beside them, not inside, so the Figure schema is unchanged).
- Publish now calls V21's `runs.require_sweep` (V21 lead condition 2: static export and publish refuse a 2.x run without its whole beta sweep). The refusal names `b2p run sweep`, and nothing is written. The check runs after the run folder is read, so a damaged manifest is still refused as unreadable.

Tests (in engine/tests/test_v21_run_v2.py, beside V21's planted 2.x fixtures):
- a published unfit run carries its one fit note;
- a fully fit run publishes `fit_notes: []`;
- a 2.x run without its sweep is refused.
Mutants (each failed, then reverted): notes dropped; sweep guard removed.

Lint fix: `make lint` call_lint flagged `subprocess.run` in test_publish_run.py from d26dcb7. That lint run had passed only because the file was untracked then. The make tests now start make through `b2p.io.spawn` (posix_spawn, V21's one door), which also explains the -11 seen before.

Checks: test_v21_run_v2, test_publish_run, test_publish, test_grid_export, test_cli 208 passed, 1 skipped; bench test_publish_site 6 passed; ruff and mypy clean; `make lint` rc 0; `make guard` rc 0. No full suite.

Bench: off the simulate path; one manifest read per published run. Not timed.

FOR THE TEAM LEAD
- Question: should the static site also carry the run's beta sweep rows (beta_sweep.json, the "Sensitivity to beta" table the workbench shows)? Publish now requires the sweep but does not export it. Recommended: yes, as runs/<run_id>/beta_sweep.json copied unchanged. It is small and keeps the static site equal to the workbench.

## beta_sweep.json in the export (lead DECISION 2026-11-22: yes)

- run_payload adds runs/<run_id>/beta_sweep.json for a 2.x run: the sweep folder's bytes, unchanged, read once and checked against sweep.json's `beta_sweep_sha256` in publish itself. So the bytes that go out are the bytes whose sha was checked, with no gap after `runs.require_sweep`. A mismatch or unreadable sweep is refused and nothing is written. A 1.x run has no sweep file (its payload stays source.json + run.json). The file counts toward the 25 MB per-run cap.
- Tests first, in test_v21_run_v2.py:
  - the published bytes equal the run's sweep bytes and its sha;
  - a tampered sweep is refused by the guard;
  - bytes changed after the guard are refused by the second sha check (guard planted to pass).
- Mutants (each failed, then reverted): sweep file not written; second sha check removed.
- Checks: test_v21_run_v2, test_publish_run, test_publish, test_grid_export, test_cli 210 passed, 1 skipped, plus the new guard test; ruff and mypy clean; `make lint` rc 0. No full suite.
- Bench: one extra file read and one sha256 per published 2.x run; off the simulate path; not timed.

Per the lead: stop here. Merge after main's suite, with the V25 carryovers later.

## places_unit.json in the export (lead CONTINUE 2026-11-22 13:05 EST)

Main d981053 merged into v3/V27 (one conflict, the Makefile .PHONY line: main's `release` and V27's `publish` both kept). The public page has no API loader, so the V30 place unit (A2-10) now ships as runs/<run_id>/places_unit.json.

- Contract taken from v3/V30 392900c (not on main yet): every 2.x run writes places_unit.json in its run folder and lists its sha256 in manifest.outputs under that name.
- publish ships the file only when the run's manifest lists it, reads it once and checks it against that sha. A listed file that is missing or changed is refused, and nothing is written. A file the manifest does not list is never published.
- The name is the constant publish.PLACES_UNIT_FILE. A test pins it equal to b2p.places.PLACE_UNIT_FILE and skips until V30 is on the branch.
- Not yet enforced: "a 2.x run without its place unit is refused". On main today no 2.x run writes one, so that refusal would block every 2.x publish. It is added when V30 merges.
- Tests first (5 new, 4 failed before the code): listed unit goes out byte for byte, unlisted file not published, tampered or missing listed unit refused. Mutants killed: sha check removed, file write removed, unlisted file shipped.
- Targeted engine tests 197 passed, 2 skipped; bench tests 6 passed. No full suite (lock rule).
- Bench: publish adds one read and one sha256 of a small JSON per run; no engine path changes. The publish bench case is unchanged and waits for the lead's quiet window.

## Publish bench case on a real Alachua 2.x run (lead GO 2026-11-22)

Target declared before any measure of this case (lead rule). The lead runs the judged A/B in a quiet window; this session does not judge it.

- Case: `alachua_publish_v2` in bench/cases, after `alachua_sweep_v2`. It publishes the run that case just swept (real Alachua, county 11, the real fitted 12001 file, 1,024 draws). It runs `b2p publish` with a fixture k (5, never the published k) over a temp workspace that links the run folder and its sweep folder, with no copies.
- Recorded per sample: process wall (s); bytes of run.json, beta_sweep.json, places_unit.json (0 while the run's manifest does not list one, that is until V30 merges), the whole site, and the first load (bills.json, publish.json, run.json).
- Wall target (`estimate`, declared 2026-11-22): median warm process wall <= 2.0 s for one published run, CLI start included. Basis: the synthetic smoke publish took 7.2 ms in process for 5,328 bytes. The process wall adds the b2p CLI start plus one answers_from_run read and one sha256 of the sweep and place unit. NOT MEASURED on the real run before this line was written.
- Hard limit (ARCH-19): every run folder <= 25 MB; publish itself refuses above that.
- Regression rule: a later change that moves the judged median above the target, or by more than the case's noise band against the lead's baseline, is reverted.
- Tests first (3 new in bench/tests/test_cases.py, all failed before the code): order after the sweep case and shared skip; skip without a run or its sweep; the run and sweep are symlinks (no copy), project and fixture k written, wall and the five byte counts recorded, the run folder untouched.
- Smoke after the target was written (one sample each, in process, NOT judged, load 20.3, 2026-11-22): simulate_v2 15.7 s, sweep_v2 28.9 s, publish_v2 process wall 1.365 s; run.json 18,055 B, beta_sweep.json 48,131 B, places_unit.json 0 B (V30 not merged), site 66,520 B, first load 18,367 B. This is a smoke run to show the case works, not a result.

## Lead checker fixes on 8027c02 (H1 to H4, 2026-11-22)

Checker verdict PASS (8 of 9 mutants caught, no wrong output). Each fix has its failing test first.

- H1 (b73f898): publish reads the beta sweep and the place unit through one leaf check. A leaf that is a link, or that resolves outside its run or sweep folder, is refused even when its sha matches. Only the leaf is checked, so a linked run or sweep folder (the publish bench links them) still publishes. Tests cover a link out of the run (place unit and sweep), a link to a file inside the run, and linked run and sweep folders. One bug was found and fixed on the way: ExportRefused is a ValueError, so the sweep's unreadable catch hid the link refusal; it is now re-raised.
- H2 (b73f898): the run_files name guard is tested. A hook returning {"../x": b"1"} is refused, and no site, temp folder or x file is left.
- H3 (merge 0e9b8b8 of main bf48ae3 with V30, then 3a15713): a 2.x run whose manifest lists no places_unit.json is refused. A 2.x run ships the place unit its V30 writer made, unchanged. The PLACES_UNIT_FILE pin now runs with no skip.
- H4: no bench test reads worktrees/.fulltest.lock. Real-repo git state was read by test_engine_tree (git_state), test_lock (the default lock_path, `git rev-parse` with check=True) and test_scale (label_row and run_labels). A slow or busy shared .git makes those calls time out or fail; the objects were online-only in Dropbox at the time. bench/tests/conftest.py now points bench.machine.REPO and bench.lock.REPO at a throwaway git repo made once per test run. Two tests in test_isolation.py failed before the fixture. scale._engine_sha still asks the real tree, but a timeout there is None and is accepted.
- Mutants killed: 5 of 5 (leaf check removed; is_symlink part removed; run_files guard removed; 2.x-without-unit refusal removed, which failed before the code; isolation fixture removed).
- Counts: targeted engine tests 213 passed, 1 skipped; bench tests 184 passed; api publish tests 11 passed; make lint rc 0; make guard rc 0. No full suite (the lead holds the lock).

## Static adapter: the judged static build reads the published site (lead GO 2026-11-22, branch v3/V27-static from main e63a0f8)

The judged static build (`pnpm build:static`) now loads what `make publish` writes, through a static DataSource. FixtureSource stays for dev builds and tests only. Each step had failing tests first and is its own commit.

- Step 1 (9acb1ac, engine): run.json gains `schema_version`, `places` and `run`. `places` is the run's counties in FIPS order, named from states/fl.yaml (Census cb_2025 NAME plus "County"); a county the state pack does not list is refused. `run` holds run_id, lock_sha, seed and engine_version from the manifest. Each publish.json run entry gains `files`, the sha256 of every file written in its folder. 3 tests.
- Step 2 (8fa0985, app): `app/src/data/staticSource.ts` is a UnitLoader over data/:
  - publish.json is the root: a run is known only when it is listed there, and a run_id that is no run_hash is never used in a path.
  - A run file is fetched only when listed, and its sha256 is checked before JSON.parse; anything else is refused.
  - run.json is fetched once per run and gives the shell, county, run and methods units; places_unit.json gives the places unit.
  - Grids, rules and ledger are not published yet. They are refused, never made up: the why page shows "Clause ledger: not computed".
  - Every result has fixture false. The default run is the first published bill's run, read before the first render.
  - context.tsx and main.tsx fold per build mode. dist-static has no fixture chunk, fixture run hash or fixture name (static-build.test.ts, mutant caught). The adapter is a lazy chunk.
  - 16 unit tests.
- Step 3 (2b3804c): `playwright.static.config.ts` (port B2P_E2E_STATIC_PORT, default 4397, strictPort, never reused). It publishes a synthetic 2.x run with the real publish code (`app/e2e/static/make_site.py`: planted fitted file, beta sweep, fixture k 5), builds `--mode static`, puts the site under dist/data and serves it. `make test` now runs `pnpm -C app e2e:static`. The spec checks, at desktop and phone sizes:
  - home opens the latest published run from data/, with no FIXTURE banner and no /api request;
  - results shows the statewide Figure with its uncapped-supply (demand ceiling) line and the builder-response label;
  - the county page shows its Figure and the place table (from places_unit.json), and the county CSV downloads and names the county and run;
  - the why and compare pages render;
  - an unknown run fetches nothing under runs/;
  - a run.json changed after publish (still valid JSON) is refused with no number shown (mutant without the sha check caught);
  - /workbench has no write UI and no request leaves data/.
- Step 4 (local only, not committed): a real Alachua 2.x run (alachua_simulate_v2, fitted 12001, 1,024 draws, plus its sweep), published with fixture k 5 to the scratchpad. Site 78,366 B, run.json 19,730 B, beta_sweep.json 48,131 B, places_unit.json 9,831 B. The same e2e passes over it: `B2P_STATIC_SITE=<site> pnpm -C app e2e:static`, 15 passed, 1 skipped. Machine load about 88 (the lead's full suite), so no timing here is a measure.
- Bytes (first-route JS gzip, perf-bytes.mjs, same machine, base = main e63a0f8 app):
  - default build 92,090 -> 92,099 (+9 B; cap 92,160, 61 B left). Moving the setter into the static chunk made the static build worse, so it was reverted;
  - static build 92,130 -> 92,050 (-80 B, the fixture source gone).
  - The adapter itself is a lazy chunk in both builds.
- Not covered yet, needs owners:
  - the builder-response-at-floor label: neither run has floor_share set, and the label only shows for a floor run (vitest covers the component);
  - the compare ranking across builder response: it says "not computed (it needs the beta sweep of the run)", because beta_sweep.json is published but no DataSource unit reads it yet;
  - the comparison PDF: the compare page's PDF/CSV row shows only in the figma mode;
  - rules, ledger and lever grids are not published.
- Counts: app 252 vitest passed (2 skipped) in src/data plus the static-build and perf-budget files; static e2e 15 passed, 1 skipped (the CSV check runs on desktop only); engine publish tests 20 passed; make lint 0. No full suite (the lead holds the lock).

## Publish path for a judge or team (lead 2026-11-22, from the V30 fresh-clone e2e)

The V30 fresh e2e found two things. `make publish` refused while k was null, which is documented. With a test-only k it wrote "0 published runs": how a run gets `published_run_id` was not documented, and a CLI run could not be published at all.

- `b2p publish-run RUN --workspace W --title T` (or `--project ID`), commit 20cbbe7, `engine/b2p/publish.add_published_run`:
  - It checks the run exactly as publish checks it, and writes nothing on a refusal.
  - It copies the run and its beta sweep folder into `projects/<id>/runs/` with `b2p.io.move_dir_new`.
  - It sets `published_run_id` and replaces project.json in one step with `b2p.io.atomic_write`, keeping every field the API owns.
  - It refuses an archived run, a new project without a title, and a different run already under the same id.
- README "Publishing the judged site" documents the whole path: make a run, mark it (the CLI above, or the API's `POST /api/projects/{project_id}/runs/{run_id}/publish`), `make publish` (k null refuses; a test-only k through `PUBLISH_CONFIG`), then build:static with the output under `data/`.
- Tests first: 7 new, 6 failed before the code, and 4 mutants were killed (archive check, publish checks, overwrite guard, and the first run of the overwrite mutant before its test was added). The end-to-end test goes CLI run, `b2p publish-run`, `b2p publish` refused with k null, `b2p publish` with the test-only k (1 published run, bills.json, run.json). `app/e2e/static/make_site.py` now marks its run the same way, and the static e2e is still 15 passed, 1 skipped.
- k stays counsel-gated: the repo file holds `k: null` and every publish path refuses on it.

## WP1c lever grid and clause level export (lead queue 2026-11-22, branch v3/V27-wp1c)

Branch v3/V27-wp1c = v3/V27-static plus a merge of v3/V25 26a1917 (c6543a9, no conflicts), V25's file contract (session-V25.md WP3 part 6). It is rebased or merged on main once V25 lands.

- WP2b (statewide-job 403) is verified on 26a1917:
  - `api/b2p_api/exposure.EXPOSED_403` holds `^/api/projects/[^/]+/amendments/statewide`, and `api/tests/test_exposure.py` has the exposed 403 and the loopback pass tests.
  - A plain run request is held to the `B2P_API_COUNTIES` allowlist (`runs._queue_run`, default Alachua), so an exposed server cannot queue a statewide job unless its operator lists every county.
- Code (7bec8bc), `engine/b2p/publish.run_payload`:
  - Lever points: every baked point `<run>/levers/points/<lever>/<level>.json` (V25 `levers.bake`, the bytes `evaluate_point` gives) goes out unchanged as `runs/<run_id>/levers/<lever>/<level>.json`. `levers.json` lists, per lever, the registered levels that are baked (in levers.yaml order) and the default, with the note "exact pre-computed points; other values need the workbench" (D-4.12).
  - A point folder that is not a registered lever, a file that is not a registered level, a point of another run, lever or level, a link or a non-JSON file is refused.
  - Clause levels: every finished level `<run>/amendments/<rule>/<level>/` (amendment.json written last) ships its figure.json unchanged as `clauses/<rule>/<level>.json`. `clauses.json` lists, per clause, the field, the bill's own value, the finished levels and the affected counties. A level without amendment.json is unfinished and skipped.
  - A record of another base run, a figure whose level or rule differs from its record or folder, or a file that is not a `b2p.amended_figure/1` is refused.
  - Every file counts toward the 25 MB run cap and is listed with its sha256 in publish.json, so the static loader checks it like run.json.
  - No k is needed: points and amended Figures are state and county bands; no cell counts go out.
- Tests first (`engine/tests/test_publish_levers.py`, 12, on the V21 planted 2.x run with two levers baked; 11 failed or errored before the code):
  - baked points byte for byte, with their index;
  - the default point's Figures equal the published job Figures byte for byte (the checker gate "grid point == job Figure byte-equal");
  - a run without points ships no lever files;
  - 4 point refusals, finished clause levels with their index (an unfinished one skipped), and 4 clause refusals.
- Mutants killed, 5 of 5: point run_hash check, unregistered level check, base run hash check, level folder name check (killed after the folder-name case was added), clause export dropped.
- Counts: engine publish, levers, clauses and v21 128 passed, 1 skipped, plus 12 new; api publish, amend and evaluate 35 passed; bench 188; app src/data and static-build 245 passed, 2 skipped; make lint 0. No full suite.
- Not yet: the static DataSource does not read levers.json or clauses.json. The sliders that snap to these points are F6.

## Judged-site gaps (lead order 2026-11-22, branch v3/V27-static, tests first)
| Item | Commit | What |
|---|---|---|
| S1, S2 | add221c | The unit head's own schema_version is tested (missing, not major.minor.patch). A head of an unknown major (99.0.0, 2.0.0, 0.9.0) is refused even when every Figure passes; the major comes from the validator's SCHEMA_MAJOR, never a copy. |
| (a), (b) | 10ee19b | New DataSource unit `sweep`: the engine's beta_sweep.json rows become the chart's BetaSweep (state rows, point 0 first, one label as the rule, "planted" marks test data; a twice-given point, a text or negative number, two labels or no beta 0 refuse it). The static adapter reads the listed file, sha checked. Compare shows the ranking across builder response from it (D-3.16 e) and, outside figma mode, "Download the comparison (PDF)" and "(CSV)": the shown rows and ranks with the run_hash. The PDF is a plain PDF 1.4 written in the browser (no library); its xref offsets are tested. |
| (d) | 5d22c0d | Why floor_share was unset: it is a Figure field the engine declares but never writes. The floor source is the `builder_response_at_floor` badge plus the engine's label (b2p.figure, from manifest.builder_floor), and the app already shows it from the badge (data/demand.tsx). The real Alachua run carries it (smooth_max@2.0.0 e0 0.5126 above the e prior high 0.4741). The synthetic e2e run lacked it because its planted protocol had no e0 for smooth_max@2.0.0; make_site.py now plants one above the planted e range, and the static e2e checks the label shows. |
| S3 | 54d990d | The engine's synthetic sample gives zero permit bands (only the ADU file moves), so a planted consistent site (nonzero state and county bands, shas listed) is routed under data/ on the real static build: the shown numbers equal about(run.json value) on desktop and phone, and the county CSV holds the exact values. |
| (c) engine | 7418594 | make publish writes rules.json (every rule of each rules file the run simulated, the file checked against the manifest's sha, each rule with its rules_file and scenario) and ledger.json (the rows of `<stem>-clause-ledger.csv` beside the file). A changed, missing or linked rules file, a linked ledger, a wrong header or a row naming an unknown rule refuses the publish. Cost: +0.87 ms per run (median of 20, one rules file). |
| (c) app | 1b6d600 | The static adapter reads both files. The synthetic e2e run adds the livelocal scenario, so the judged site shows the bill's rule quotes and the 76-row ledger ("x of 76"); the real livelocal ledger passes the rule-id check. |

- First-route gz: default 92,099 to 92,118 B (+19, the `sweep` delegate), static 92,050 to 92,075 B (+25). Cap 92,160 B; 42 B left on default.
- Checks: vitest src/data, compare, charts, exports green; static e2e 25 passed, 3 skipped (phone-only skips); engine publish tests 64 passed; make lint rc 0. Full suite not run (the lead holds the lock).
- vitest e2e/figma/lib/runner.test.ts fails here with "Unknown file extension .ts" (node runs e2e/figma/run.ts without a loader): environment, not this change.
- The real Alachua republish (rules.json and ledger.json on the real run) was not re-checked: this session's tool policy blocked reading bill2parcel/data. If a rules file changed since that run, publish now refuses it by design. Lead to run: `B2P_DATA_DIR=<real data> uv run python -c ...` through bench case AlachuaPublishV2.
- Not done here: the static levers.json and clauses.json units (they live on v3/V27-wp1c with WP1c's files), grids (WP1c after V25).


## Static point units over the WP1c exports (lead order 2026-11-22, branch v3/V27-wp1c)
- f6ea287 merges v3/V27-static into v3/V27-wp1c (publish keeps the lever, clause, rules and ledger exports; engine publish tests 69 passed).
- 133c55e: `DataSource.points(run_hash, req)` with req levers, lever_point, clauses or clause_level. The static adapter fetches only listed files: levers.json, `levers/<lever>/<repr(level)>.json`, clauses.json, `clauses/<rule>/<repr(level)>.json`, sha checked. A lever point's answers go through the V09 validator; a point or level of another run, lever, rule, level or schema is refused. An id that is no slug, or a level whose Python repr name JS cannot match exactly (below 1e-4, from 1e16), fetches nothing. One method for the four keeps the lazy first-route delegate to one line: the four-method form cost +47 B and left 1 B under the cap.
- gz first route on this branch: default 92,112 to 92,125 B, static 92,111 B (cap 92,160). Tests first: 30 new in src/data/points.test.ts; src/data, compare and static-build 310 passed. make lint rc 0.
- No page reads them yet: the D2d slider card is F6 (Q3 (a)).
## Lead fixes after the 7c9c6ea merge (branch v3/V27-fix from main 7c9c6ea)
| Fix | Commit | What |
|---|---|---|
| 1 | 6a29daa | In static mode defaultBill is the first published bill's alias (its project_id, slug checked), set at boot with the latest run, never the fixture bill.json alias. Static e2e: every /fl/ link on home carries that alias and opens a page with one h1, no unknown-run and no refusal text; with the fixture alias the test fails (mutant killed). Bytes: main's static first route was already 92,180 B, over the 92,160 B cap after the V30-fix merge. context.tsx now drops the figma-only laterField import outside figma mode, which removes a split chunk: static 92,180 to 92,098 B, default 92,102 to 92,100 B. |
| 2 | ca7da20 | Checker note a. An unlisted unit file is absent (Refused.absent): the page says "not computed". A listed beta_sweep.json or ledger.json that fails its sha or parse is a plain refusal: compare says "the published beta sweep failed its check, so no ranking is shown", why says "Clause ledger: the published file failed its check, so no rows are shown". Unit tests and a static e2e (one byte added, sha refuses). gz default 92,104 B, static 92,089 B. |
| 3 | 3c081e7 | csvCell's leading-formula guard is tested per character (+, -, tab, CR, and a CR not at the start); the CR mutant is killed. |

- Checks: vitest src/data, compare, results, charts 435 passed; static e2e 29 passed, 3 skipped; make lint rc 0. Full suite not run (lead lock).


## Lead jobs 2026-11-22 evening (v3/V27-fix)

| Job | Commit | What |
|---|---|---|
| Static perf budget | df0f9da | src/perf-budget.test.ts also builds `--mode static` and holds its first-route JS gzip to the 92,160 B cap. A cap of 92,000 fails it (92,089 B then). |
| Headroom | 2e59f66, then (lead) the polyfill change reverted | Default / static first-route gz: base 92,104 / 92,089. (1) ENTRY_SHARED takes only react, react-dom, react-router and scheduler from node_modules, so the lazy validator's ajv runtime leaves the first route: 91,947 / 91,925. (2) Brand and FixtureBanner in their own kit files (Marks.tsx and Panel.tsx re-export them), so PublicBars and PageState no longer pull Seal, TierChip, SourceMarker, Headline and Callout into the first route: 91,114 / 91,107. Headroom 1,046 / 1,053 B. The modulepreload polyfill stays (lead: old Safari and Firefox must not fetch chunks serially; turning it off saved 265 B). A new test pins the marks and the ajv runtime out of both first routes (moving Brand back fails it). |
| Ledger sha (lead option 1) | 7ba4f24 | RunManifest.ledgers: {rules input path: sha256 of <stem>-clause-ledger.csv} recorded at run time, a recorded input not in run_hash (it changes no number). Publish ships ledger.json only when every ledger it finds has the recorded sha; a ledger with no sha, another sha, or gone since the run leaves ledger.json out, so the page says "not computed". A run with no ledger has no ledgers key (manifest bytes unchanged). Tests: engine/tests/test_publish_rules.py (15, including a real livelocal run and a mixed run that kills the all-or-nothing mutant). Bench (run_simulation, synthetic, adu-benchmark + livelocal, 16 draws, 5 timed each, load 26 to 50, not judged): 0.329 s before, 0.360 s after, noise; _ledger_shas alone 0.233 ms per run. |

- Vocab gate (lead, main red from 10ee19b): pages/compare/exports.ts takes "change in homes", "No value" and "not computed" from vocab.ts and emptyValue.ts; src/api/vocab-literals.test.ts passes.
- Checks: perf-budget 9 passed; vitest src/kit, src/data, gallery, App 436 passed; engine publish_rules 15, publish_run + manifests + runs + v23 reproduce 100 passed; static e2e 29 passed, 3 skipped; tsc clean.


## Publish with k null (lead decision 2026-11-22, item 3), v3/V27-nogrid

- f98d7ab: publish_site accepts k: null.
  - Every page of the run goes out. publish.json holds "k": null and "grid": "not published: small-cell limit not set", and no grid file is written.
  - k 0, 1 or negative still refuses before anything is read.
  - Any grid export keeps calling required_k or _checked_k, so no 1 km cell ships without k.
  - The CLI prints "k null (grid not published: small-cell limit not set)".
- Basis: ARCH-19's small-cell rule governs grid cells only. D-2.3's counsel gate covers a public parcel archive, which the site does not ship. D-4.12's judged pages do not include the 1 km grid.
- Tests (engine/tests):
  - test_publish.py: test_k_null_publishes_without_a_grid, test_a_set_k_publishes_no_grid_label, test_a_grid_export_still_refuses_with_k_null, test_k_below_two_refuses_before_reading_or_writing[0, 1, -1], test_cli_publishes_while_k_is_null, test_cli_default_config_is_the_repo_file_and_publishes_without_a_grid;
  - test_publish_run.py: test_make_publish_with_k_null_writes_the_site_without_a_grid;
  - the CLI step of test_publish_run_then_publish_ships_a_cli_run.
- No vocab entry yet: no page shows the grid state.
- Real Alachua dry run, `make publish` with the repo publish.yaml (k null) into the scratchpad:
  - Run: alachua_simulate_v2 on the V27 scratch store (real Alachua, fitted 12001, 1,024 draws) plus its sweep. Run 656c391f3ae1, wall 70 s plus 75 s, machine under load.
  - Result: rc 0. 7 files, 87,941 B: bills.json 180, publish.json 604, and in the run folder beta_sweep.json 48,131, run.json 19,726, places_unit.json 9,830, rules.json 9,448, source.json 22.
  - Sha checks: 5 of 5 match publish.json. No unlisted file, no listed file missing, no grid file.
  - No ledger.json: the five benchmark rules files have no clause ledger beside them.
- Static e2e over that real site (B2P_STATIC_SITE): 25 passed, 3 skipped, 4 failed. The failures are the two ledger tests (static-site.spec.ts:138 and :178, both projects), which assume a site with a ledger.json. This run has none, so the page says "Clause ledger: not computed", as designed.
- Default static e2e on the branch: 29 passed, 3 skipped.
- Engine publish, publish_run, publish_rules, grid_export and the publish-site bench tests: 190 passed.


## Real bill dry runs with k null, e2e ledger checks, comments (v3/V27-nogrid)

- 631898d: perf-budget test that both builds keep the modulepreload polyfill in the entry chunk (V27-fix checker LOW). With the polyfill off, it fails.
- 2622c14: comments in assumptions/publish.yaml and the Makefile publish block. With k null the site publishes without the 1 km grid and every grid export is refused. No value changed.
- static-site.spec.ts:
  - The ledger checks of the "rules and why" test and the tamper test run only when publish.json lists ledger.json for the run.
  - Without one, the why page must say "Clause ledger: not computed" and must not fetch ledger.json.
  - The synthetic site (no B2P_STATIC_SITE) must list a ledger, so nothing is skipped there.
- Which bills carry a clause ledger: only rules/livelocal.yaml (Live Local as in force, F.S. 2026) has one beside it (livelocal-clause-ledger.csv). The dated Live Local files (baseline-2020-2022, sb102-2023, sb328-2024, sb1730-2025), the max-density and rent-cap variants and the five benchmarks have none. A run of those ships no ledger.json, and the page says "not computed".
- No real workspace exists in the repo; the judged bills are the projects the team lead publishes. Lever and clause points need V25's bake, which is not on main, so none were exported.
- Real Alachua 2.x runs (V27 scratch store, fitted 12001, 1,024 draws, plus sweep), then `make publish` with the repo publish.yaml (k null) into the scratchpad. All rc 0, every listed sha matches, no unlisted or missing file, no grid file:

| Run | Scenarios | Files | Bytes | Sha checks | ledger.json |
|---|---|---|---|---|---|
| 656c391f3ae1 | 5 benchmarks | 7 | 87,941 | 5 of 5 | no (no ledger beside) |
| b6f367e200e2 | livelocal-sb1730-2025 | 7 | 66,459 (rules 45,987, beta_sweep 9,937, run 7,615, places 2,114) | 5 of 5 | no (no ledger beside) |
| d4e26040779c | livelocal | 8 | 181,570 (rules 128,160, ledger 25,125, run 15,671, beta_sweep 9,677, places 2,050) | 6 of 6 | yes (manifest ledgers sha 4a8ed9cf...) |

- Static e2e: 29 passed, 3 skipped on each of the synthetic site and the three real sites.


## Gate audit 4.6 (personal data) and 5.7 (first load), v3/V27-nogrid

- e372e4a, personal-data gate in publish_site. Every published run file, bills.json and publish.json is refused when it holds any of:
  - an email (the domain must end in letters, so smooth_max@2.0.0 is not one);
  - a phone number;
  - a DOR parcel id (00000-000-000);
  - a NAL-form street address (3609 NW 108TH BLVD);
  - a JSON key named like an owner, parcel id, situs, physical or mailing column (b2p.release.PERSONAL_COLUMN).
- The refusal names the kind and the byte offset, never the value.
- Tests: engine/tests/test_publish_pii.py, 20 tests (12 planted kinds, a bill title, ordinary site text that must pass, no value in the message).
- Cost: 10 to 25 ms per real site.
- Real sites (sb1730 b6f367e200e2, livelocal d4e26040779c, benchmarks 656c391f3ae1): 0 pattern hits. Exact check against the scratch store, 212,815 parcel ids (NAL, SDF, FGIO, Map Data) and 87,475 phy_addr1 values: 0 hits on all three.
- The store has no owner-name column (dropped at read, D-2.3).
- app/scripts/static-first-load.mjs (5.7) builds `vite build --mode static`, serves the site under /data with vite preview, and measures home, results, why and compare at 1440x900 and 390x844.
  - Profile: perf-budget.json's, CPU 4x, Fast 4G (165 ms latency, 1,012,500 B/s down), cache off, cold context, median of 5.
  - Measured: LCP, FCP, TBT (long tasks over 50 ms after FCP, until 3 s after load) and bytes over the wire (CDP encodedDataLength).
  - Target: D-4.12 first load <= 2 s (caps.firstLoadMs 2000, read as LCP).
- Real sb1730 site, machine load 57 to 85, so CPU-bound numbers are inflated:

| Page | Width | LCP ms | FCP ms | TBT ms | Bytes |
|---|---|---|---|---|---|
| home | 1440 | 2,128 | 1,352 | 19 | 224,067 |
| home | 390 | 2,052 | 1,340 | 0 | 201,915 |
| results | 1440 | 2,508 | 2,080 | 19 | 291,812 |
| results | 390 | 2,504 | 2,088 | 0 | 269,660 |
| why | 1440 | 2,488 | 2,064 | 0 | 268,353 |
| why | 390 | 2,476 | 2,052 | 0 | 268,353 |
| compare | 1440 | 2,496 | 1,920 | 0 | 222,130 |
| compare | 390 | 2,516 | 1,936 | 0 | 222,130 |

- Every page misses the 2 s target by 50 to 520 ms.
- TBT is about 0, so the cost is the request chain, not the main thread. The static build renders only after the published index is read (main.tsx boot), and results, why and compare then read run.json and the lazy validator before the first number. That is why their FCP is about 2.0 s against 1.35 s on home.
- The bytes are what goes over the wire from vite preview, which gzips text (its @polka/compression middleware), so they are close to a gzip static host. They include JS, CSS, the preloaded Inter font and the data files.
- Not built, lead to decide:
  - (a) render the shell before boot and let boot fill the default run;
  - (b) `<link rel=preload>` for data/publish.json and data/bills.json in index.html, plus modulepreload for the staticSource chunk;
  - (c) re-measure at low load and on the host's compression.


## Personal-data gate: lead checker fixes on e372e4a (v3/V27-nogrid, 19accd2)

- Keys are compared by token (split on _ - . space and camel case), not by substring. A key is refused when it is one of the personal columns (owner, parcel_id, parcelid, pin, folio, situs, phyaddr, ownaddr1, email, phone, address and the like) or an owner, own, phy, situs, mail or mailing token followed by a name, address, city, state, zip, street, phone or email token.
  - owner_occupied, ownership_share, renter_vs_owner, mailing and gmail pass, so an ACS tenure figure no longer blocks a publish.
- Keys of a CSV header and of JSON lines are checked too.
- New text forms: phones 1-352-555-0147, +1-352-555-0147, (352)555-0147 and a bare 3525550147 (area code and exchange 2-9, never inside a longer digit run or a hash); parcel ids with a letter suffix or after id_; an 11-digit id under a parcel key; mixed-case and full-word street addresses (3609 NW 108th Blvd, 100 MAIN STREET, 12 OAK DRIVE).
- A stoplist of measure and phrase words keeps "20 PERCENT OF THE AREA ST", "5 MILE WAY" and "4 lane road" out.
- Exact check inside the gate: when the parcel store is present at publish (data_dir()/current), no published file may hold one of its parcel ids (NAL, SDF, FGIO, FGIO REST, Map Data) or one of its NAL phy_addr1 values. With no store the check is skipped.
- Tests first: test_publish_pii.py 20 -> 56 (the 14 new forms, CSV and JSON lines keys, 7 tenure and ordinary keys, 9 ordinary texts, personal data in publish.json (mutant M3), store hit for a no-dash id and a suffix-less address, no store skips). 8 mutants of the new code, each killed (M3 manifest check, store check, CSV keys, exact keys, no-dash id, stoplist, letter suffix, head-field pairing).
- Real sites with the real scratch store (212,811 ids, 87,466 addresses): 0 hits on sb1730 cc337278, livelocal d4e26040 and benchmarks 656c391f. Cost: store read 2.41 s once per publish; scan 116, 150 and 20 ms per site (was 10 to 25 ms without the store check). The store read is the price of the exact check; it runs only when a store is present.
- test_publish*.py 123 passed; ruff and mypy clean.
- Not changed: b2p.release.PERSONAL_COLUMN still uses the substring rule, so a release drops owner_occupied-like columns; that is over-strict, never a leak.


## Personal-data rule: lead delta checker fixes (v3/V27-nogrid)

- fd7b9aa: the parcel store is read once per process while its files keep size and mtime (bench publish under the repo data folder no longer pays the read on each warm publish). Cold 0.87 s, warm 1 ms.
- The rule now lives in one module, engine/b2p/personal.py (personal_data, personal_key, store_values, store_hit); b2p.publish and b2p.release both use it. release.personal_columns uses the token rule, so a release no longer refuses tenure columns (owner_occupied and the like). On the real scratch store no column changes its verdict.
- Street addresses: the NAL upper-case form as before; the mixed-case form needs an upper-case direction (NW, SE...) or a house number of 3 or more digits, leaves out Court, Place, Way, Loop, Trail and Circle, and a number after a label word (Section, Table, Figure, Chapter, Policy, For, the...) is never a house number. "Section 5 Home Rule Way", "Table 12 Housing Court", "Chapter 163 Part II Place" and the other checker cases pass; "3609 NW 108th Blvd", "12 SE Oak Dr", "1200 Main Street" are still found.
- Store check: ids of 10 or fewer digits (15 such ids in the Alachua store) count only under a parcel key; a JSON number never counts outside one; no token followed by .digit; a store address must end in a word with 2 or more letters ("13450 NE 26", "7000 I 75" are left out).
- Phone wording, corrected: a comma-separated number list passes; a space-separated 352 555 0147 is a phone form and is refused (kept on purpose).
- Tests first: test_publish_pii.py 57 -> 90 (the 10 checker texts plus 6 that only one guard stops, 4 addresses still found, 8 store values out of context, 5 in context), test_release.py +6 tenure columns. 13 mutants of the new code, all killed. test_publish*.py and test_release*.py 205 passed; ruff, format, mypy, import and call lint clean.
- Real sites with the real store: 0 hits on sb1730 cc337278, livelocal d4e26040, benchmarks 656c391f. Store read 0.99 s cold; scan 31, 65 and 27 ms per site.

## Dated-bill clause ledgers (lead GO 2026-11-22, v3/V27-ledgers)

- `b2p clause-ledger <rules> --statutes <texts> --subsection 7` (instead of --log) builds a ledger from the split of the statute texts alone: provider none, no compile, zero model calls. The Source line names each text with its sha256, Input sha256 lists the text shas, and the Regenerate line gives the command. A rule citing a clause the split lacks is refused (names the clause, writes nothing).
- rules/livelocal-{sb102-2023,sb328-2024,sb1730-2025}-clause-ledger.csv and .md, from engine/tests/fixtures/v19/statutes/{166.04151,125.01055}-{year}.txt:

| Bill | Clauses | Modelled | Not modelled with rules | No rule (human check) |
|---|---|---|---|---|
| SB 102 (2023) | 18 | 10 | 6 | 2 |
| SB 328 (2024) | 42 | 20 | 6 | 16 |
| SB 1730 (2025) | 68 | 22 | 6 | 40 |

- Baseline 2020-2022 has no Live Local (7) clauses and keeps no ledger; its why page says "not computed". make docs adds the three totals to docs/method.md.
- Tests first: engine/tests/test_dated_ledgers.py, 11 cases (split holds every cited clause; committed ledger byte-identical to two rebuilds; rows are the split joined to the rules file, with the Source shas; a bad clause is refused; a run of livelocal-sb1730-2025 records the ledger sha and publish ships its rows).
- Real Alachua sb1730 dry run (scratch store, k null): rc 0, 8 files, 87,669 B, 6/6 sha checks, manifest ledgers recorded, ledger.json 21,129 B listed. The run_hash moved (b6f367e2 to cc337278) because tree_hash covers the engine code. Static e2e on that site: 29 passed, 3 skipped.
- A new run of each dated bill is needed for the judged site to ship its ledger (the sha is recorded at run time).

## First load, option (b) (lead decision 2026-11-22, v3/V27-ledgers)

- dist-static/index.html now has `<link rel="preload" as="fetch" crossorigin>` for data/publish.json and data/bills.json under the Vite base. When the build is given the site folder (B2P_PRELOAD_SITE), it also preloads the default run's run.json (the first bill whose run publish.json lists, as staticSource picks it). The build cannot know the default run otherwise: the data is copied in after the build.
- On a run page (/fl/...) the entry starts the lazy validator import with the index instead of after the run file.
- No modulepreload: perf-bytes counts those links as first-route JS. staticSource (1,426 B gz) would put the static first route at 92,533 B, over the 92,160 cap; the validator (10,995 B gz) far more.
- Default dist byte-identical (diff -r of two builds). Static first route 91,136 -> 91,179 B gz.
- Tests first: app/src/static-preload.test.ts, 4 cases (links under --base with the site; index only without it; the entry starts the validator and index.html does not link it; the default build preloads no data file). perf-budget, static-build: 21 passed; typecheck clean; static e2e on the synthetic site 29 passed, 3 skipped.
- Measure (app/scripts/static-first-load.mjs, now passing the site to the build), real sb1730 site, before and after back to back, machine load about 165:

| Page | Width | LCP before ms | LCP after ms | FCP before ms | FCP after ms |
|---|---|---|---|---|---|
| home | 1440 | 2,076 | 1,560 | 1,336 | 992 |
| home | 390 | 2,060 | 1,540 | 1,344 | 1,008 |
| results | 1440 | 2,524 | 1,844 | 2,088 | 1,744 |
| results | 390 | 2,496 | 1,800 | 2,076 | 1,744 |
| why | 1440 | 2,520 | 1,780 | 2,048 | 1,720 |
| why | 390 | 2,552 | 1,784 | 2,076 | 1,728 |
| compare | 1440 | 2,524 | 1,800 | 1,948 | 1,580 |
| compare | 390 | 2,528 | 1,812 | 1,940 | 1,588 |

- Every page is now under the 2 s target (D-4.12), with 156 to 460 ms to spare. TBT 0 to 7 ms; bytes over the wire unchanged within 130 B. The lead runs (c), the quiet-window measure.
## WP2b statewide-job 403 (lead GO 2026-11-22, v3/V27-wp2b from main 3c74419)

- ARCH-24 (f), gate 5.8: on a non-loopback bind, a job that would cover any county beyond Alachua (CO_NO 11, the A3 local scope) answers 403 `statewide_not_on_exposed_server` before anything is queued. A loopback statewide server (B2P_STATEWIDE=1) and an exposed Alachua job are not blocked.
- One helper, `b2p_api.app.refuse_statewide`, called first in each job route of main that takes a county scope:
  - POST /api/projects/{id}/runs (the body's counties, or the server's when none are given);
  - POST /api/layers/{id}/refresh (the body's counties);
  - POST /api/projects/{id}/runs/{run}/sensitivity and POST .../calibrate (the run's manifest counties, read only when the server is hosted, so a local submit reads nothing more).
- Needs V25's code, not built and not stubbed: POST /api/projects/{id}/amendments/statewide (V25's statewide amendment lane). It calls refuse_statewide (or joins EXPOSED_403) on V25's merge. V25's other new POST routes (amend.py, evaluate.py lever points) are per-run Alachua routes; check them on that merge too.
- The per-user job quota (ARCH-24 (e)) was built 2026-11-19 and is unchanged.
- Tests first: api/tests/test_statewide_exposed.py, 11 cases (run refused for [1], [1, 11] and the server default; exposed Alachua run not refused; loopback statewide not blocked; refresh [1] refused, [11] not; sensitivity and calibrate refused on a statewide run and not on an Alachua run; every refusal leaves no job). 6 mutants (each call dropped, the helper ignoring the bind, a multi-county-only rule) killed.
- Checks: test_statewide_exposed, test_exposure, test_job_quota, test_jobs, test_runs, test_layers, test_exports, test_alachua_scope: 268 passed. ruff, mypy api, import and call lint clean. No full suite.
- Bench: API only, no engine stage touched; a local submit adds one is_loopback call. Not timed.


## First load, quiet-window measure by the lead (main adb7a5b, 2026-11-22)

- The lead ran `app/scripts/static-first-load.mjs` on the real sb1730 site in the quiet window (CPU 4x, Fast 4G, cache off, cold context, median of 5). LCP at 1440 / 390 wide: home 1,520 / 1,496 ms, results 1,780 / 1,748, why 1,740 / 1,744, compare 936 / 936. TBT 0. Every page is under the 2,000 ms target (D-4.12, gate 5.7).


## wp1c and F6 before V25 merges (lead (a) 2026-11-22, v3/V27-wp1c-main from main 2595fe2)

- V25 (levers.py, the evaluate and points routes) is not on main 2595fe2, so wp1c (the lever point export) and the F6 wiring wait for its merge. v3/V25 is not merged into this branch.
- 64c4506, `app/src/workbench/liveLever.ts`: the W6 live-slider controller, with the evaluate, job-follow and point-read calls injected, so it needs no V25 code.
  - A move keeps the previous values shown, busy, with their run_hash and no "exact pre-computed point" chip, until the point settles (D-3.2).
  - The latest move wins: an overtaken answer, job state or read is dropped.
  - V25's POST evaluate answers 200 with the point or 202 with a job when live work would be too slow (D-4.6, decided by the server). The controller follows the job, shows its state and reads GET points when it is done.
  - A point that fails its check (run_hash, validator, cannot_say line) is never shown; a failed job or an evaluate error keeps the previous values and names the error.
  - Each settled point is announced once (median and range, polite).
  - Tests first: liveLever.test.ts, 9 cases; 7 mutants killed (one survived at first, so a stale-read test was added).
- F6 design after V25 merges: workbench.ts gets evaluate(project, run, lever, level), readPoint and the job follow from the V25 types. W6 (ResultsPage) renders one GridSlider per lever from the run's lever grid, busy and runHash from this controller, and the exact-point chip from state.chip. Then the masks.json W6 mask goes, the pixel and axe gates run (the design pack must be restored first), and slider == job byte-equal for 3 grid points (D-4.5).
- Gap for the lead: D-3.2 says every slider Figure carries the cannot_say line "holds rents, land prices and the permit trend fixed: no price or demand feedback" (G142). On v3/V25 the engine does not write it into a point's cannot_say; the line exists only as Figma-mode copy (app/src/workbench/copy.ts RUN_FIGMA.holds). It must come from the engine (V25) for the controller's check to pass on real points.


## F6 step 3 ready: design pack and W6 gate commands (lead 2026-11-22)

- Design pack restored with the RUNBOOK-v3 command from private-docs 8069db5 (docs/design/, 40 MB, gitignored, never committed); docs/design/figma-v2/INDEX.md is present.
- Scope check (lib/pack.ts loadScope, no browser): with B2P_SESSION=F6, w6 and w6-rerunning are both checked with no mask (39 frames in scope, 0 errors). Without an id, w6 carries the F6-pending mask and w6-rerunning is "not built yet (builder F6)". So the F5 mask goes away by the F6 id itself, with no masks.json edit; the two strip masks (final-approval build condition) stay.
- Commands, from worktrees/V27 after the F6 wiring:
  - W6 pixel, both themes, while building: `cd app && pnpm fixtures:design && B2P_SESSION=F6 FIGMA_REQUIRED=1 pnpm e2e:figma --grep "^w6"`
  - Full pixel gate (every built frame, RUNBOOK-v3 section 1 step 2): `B2P_SESSION=F6 FIGMA_REQUIRED=1 make figma-diff`
  - Axe, both themes: `cd app && B2P_SESSION=F6 FIGMA_REQUIRED=1 pnpm e2e:axe --grep "axe w6"`
  - V31 keyboard and slider script (on main): `cd app && pnpm exec playwright test e2e/a11y-gate.spec.ts`


## F6 step 3 decisions (lead 2026-11-22)

- (1) Sliders and the exact-point chip are built, never masked.
- (2) County tier-fill region on W6: APPROVED as a permanent mask by the project lead (same rule as the F3 county masks): masks.json F6-w6-map-tiers-light and -dark, the 69 tier-fill keys F5 named, kind pixel, approved_by "project lead", approved_date 2026-11-22, large_area true, reason "the design pack holds no per-county tier colour (F3 precedent)".
- (3) A w6 tile_baselines entry is added once the sliders are built (it is measured on the finished render).
- Open: with the tier mask, W6's masks cover 12.46% of the frame (two strip masks 2.86%, large_area false, plus the tier fills). The gate lifts the 5% cap only when every mask of the frame is large_area, so W6 needs a lead ruling: a w6 cap ceiling (MASK_CAP_CEILINGS plus an allowances mask_caps row, as d2b 7.1%) or large_area true on the strip masks.

## wp1c checker fix (8f51579 NEEDS WORK) on v3/V27-wp1c

- a44be3e merges v3/V25 cdb2cbd (lever_point/2 with levers_sha, saved_point). 72d07b2 merges v3/V27-fix 464afe6.
- d11fd05: the static reader reads lever_point/2. 89be3b5: the exporter (engine/b2p/publish.py _lever_files, _clause_files).
- A point goes out only when levers.saved_point accepts it. The key is the run_hash, lock_sha, levers file sha and store stamp; the stamp is true only when the project label is the sample label. The key is built once per run; a test pins it equal to levers._key.
- A stale point is left out and out of the index, and a lever with no point left leaves the index.
- Bench (baked fixture, 10 points, 20 alternated calls, load 40 to 80): _lever_files 2.8 ms before, 3.9 ms after. Without the once-per-run key it was 5.9 ms.

| Item | Test |
|---|---|
| saved_point only (levers.yaml edited after bake, other store stamp, other data.lock) | test_a_point_saved_point_refuses_is_not_exported[levers-yaml, synthetic, lock]; test_a_lever_with_no_point_left_is_not_in_the_index; test_the_exporters_point_key_is_saved_points_key |
| P2 point level vs file name | test_a_point_that_is_not_the_runs_is_refused[level-vs-name] |
| P3 lever vs folder | test_a_point_that_is_not_the_runs_is_refused[lever-vs-folder] |
| P4 lever folder link or file | test_a_point_that_is_not_the_runs_is_refused[lever-dir-link, lever-dir-file] |
| P6 record and Figure both another run | test_a_clause_level_that_is_not_the_runs_is_refused[both-other-run] |
| P7 partial bake | test_a_partial_bake_lists_only_its_baked_levels |
| P9 clause rule id (app slug rule) | test_a_clause_level_that_is_not_the_runs_is_refused[rule-id] |
| P10 amendment schema | test_a_clause_level_that_is_not_the_runs_is_refused[record-schema] |
| J10 answers.run_hash in the static reader | app src/data/points.test.ts "leverPoint refuses answers of another run (checker J10)" |
| Low: .tmp- files, refused.json | test_temp_files_and_the_refusal_record_are_skipped |
| Low: a directory named <level>.json | test_a_point_that_is_not_the_runs_is_refused[level-dir] |
| Low: exporter answers.run_hash | test_a_point_that_is_not_the_runs_is_refused[answers-other-run] |
| Low: clause levels the app cannot name; a clause level on another data.lock | test_a_clause_level_the_site_cannot_serve_is_left_out[unnamed-small, unnamed-big, stale-lock] |

- Mutation sweep over the 14 guards in publish.py: all killed. The only survivor at first, an index keeping a lever with no level, was killed by the no-point-left test. The J10 mutant was killed after its case was made consistent in itself, so the V09 validator no longer caught it first.
- Checks:
  - engine: publish_run, publish_rules, publish_levers and levers 90 passed; ruff, mypy and import lint clean;
  - vitest: src/data and perf 307 passed; static e2e 29 passed, 3 skipped;
  - first-route gz: default 90,866 B, static 90,904 B.


## F6 live sliders (W6), steps 1 to 5 (v3/V27-wp1c-main, scope freeze 2026-11-23)

- Step 1 (9b416c6b, 924ca807): GET runs/{run}/levers (levers.yaml levers, levels, default; [] for a 1.x run); workbench client listLevers, evaluate (200 point or 202 job), readPoint (404 no_point is null).
- Steps 2 and 3 (e73e06b5, 88e3055b, dfe206c7): W6 lever cards (native range over the exact levels, number field snapping to the nearest level, bars of the state median at each saved point) on the liveLever controller; D-3.2 busy line, no exact-point chip and a dashed stale figure while a point re-runs; job lane followed then read; a point without the no-feedback line is never shown. w6 and w6-rerunning pixel gate green in both themes (0 misses, 108/108), axe 0 violations, full figma gate 489+ passed (the map specimen plant test made robust). Approved masks and 12.5% ceilings recorded (STATUS rows).
- Step 4: slider == job byte for byte on a real Alachua 2.x run at cost_scale 1.2, fee_multiplier 0.5, rent_scale 0.9 (22,625 to 22,629 B each; medians include 246.16).
- Step 5 (c19dbadd): wp1c merged; lever export tests updated (allow_synthetic; a default point adds the no-feedback line); engine 206 and app 679 tests pass.
- First-route gz: production 91,477 B, static 91,124 B (cap 92,160).
- Step 5 real export check (scratch Alachua store, k null): a real 2.x run (f98beb3bd3b4), levers.bake made 25 points (none refused, 291 s), make publish rc 0, 33 files 658,648 B, 31 sha checks with 0 mismatches, levers.json lists all 5 levers with their levels, 25 points shipped. Static e2e on that site 71 passed, 41 skipped; on the synthetic site 34 passed, 78 skipped.
- 9e046f49 (lead 2026-11-23): on a run where every saved point of cost_scale, fee_multiplier or rent_scale has the run's own median (the headline builder response beta 0), that card says why it moves nothing and points to the builder-response slider; never on another lever, never when a median differs. Tests first, both cases; 2 mutants killed. No model change.
- Known limits:
  - the W6 number field snaps to the nearest registered level; the off-grid evaluate of V25-walk is not wired (it waits for that merge);
  - the bars read every saved point (5 levers x 5 levels per page load, each a full Figure body): correct, heavy statewide; a compact grid route is a follow-up;
  - the "Need a value between points?" card is figma only; there is no between-points job;
  - the static-site sliders (D2d, worklist row 7) are not built (scope freeze);
  - the a11y slider keyboard script ran on the W6 route over the 1.x API sample, which draws no slider, so it exercised none.

CARRYOVER: publish bench judged by the lead, sliders over the exported points (F6, D2d) -> V27 (resume)
