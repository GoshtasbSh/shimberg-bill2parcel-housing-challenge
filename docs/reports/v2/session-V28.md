# Session V28: One DataSource, routes and provenance panel

## PREP plan

Written 2026-11-16, read only, worktree worktrees/V28, branch v3/V28 at main fe636472. No code, test, rule or data changed; no make test, bench or pipeline run.

### Fence (RUNBOOK-v2 V28, RUNBOOK-v3 row V28, A4, bills dashboard, V11d follow-up)
- ARCH-18: one DataSource with a static and an API adapter behind the F2 interface (app/src/data/source.ts); run_hash checked before any fetch, then the V09 validator; unknown-run page, superseded banner, D-3.3 district-pending card (F1 components, no pixel gate).
- Per-route title "Question · County · Bill" and focus to the h1 on every F route; FIXTURE banner; index.html stays one default title.
- workbench.ts Figure-bearing GETs (/runs/{id}, /counties, /funnel) go through the API adapter check; mutations stay in workbench.ts; no /diff call (F5 test stays green).
- Static build excludes the workbench registry and the API adapter (build-time mode in App.tsx): static dist grep "/api/" = 0; no fixture numbers in dist.
- WP2: answers.json split into shell + per-county + per-grid files, grids lazy; adopt or replace app/perf-budget.json as the one ARCH-18 budget (<= 90 KB gz first-route JS incl. validator).
- WP3: provenance panel from the Figure's lock entries (NOTICE == data.lock == panel, one test), plus A2-M12 blocks Methods used, Variants run, Analyses computed in the F3 D9 layout; every row from run.json or the export.
- v3 extras: Download CSV and Download county CSV (client-side, validated rows only, run_hash header); unlock Preview as published and the top-bar place search; later-fields owner V28 moved to typed fields.
- Bills dashboard (Decisions 2026-11-14): WD-1 list at /workbench, WD-2 "See results" opens public pages via the API adapter with banner "Workbench run, not on the judged site".
- V11d follow-up (STATUS "V11d follow-ups"): per-value source label in the parcel API and page.
- Gate: make test lint green; 390 px and dark; `FIGMA_REQUIRED=1 make figma-diff` all built frames both themes (+1 run bound, then deferred mask).

### File:line map (old v2 anchor at c158a5f -> now)
- App.tsx:4,18-24 -> app/src/App.tsx:20-31 (routes compose publicRoutes + workbenchRoutes; static mode filter goes here).
- main.tsx:14 -> app/src/main.tsx:13-17 (figma install + study; static mode needs no change here unless the adapter provider mounts here).
- index.html:8 -> app/index.html:8 `<title>Bill2Parcel</title>` (kept as default; titles set per route).
- DataSource seam: app/src/data/source.ts:48-59 (interface), :78-84 (UnitLoader), :188-205 (read pipeline: ARCH-4 check, load, validate), :208 createSource.
- Provider/fallback: app/src/data/context.tsx:12-22 (DataSourceProvider, FixtureSource fallback), :33-54 lazyFixtureSource (pattern for lazy adapters), :57 useRouteRunHash.
- Default run: app/src/data/defaultRun.ts:9-12 (synthetic bill.json; V28 replaces with the real bill index).
- Focus hook: app/src/data/PageState.tsx:204-214 useFocusH1 (exported for V28); already used in app/src/pages/results/Results.tsx:13.
- Route groups: app/src/routes/public/static.tsx:25-28, results.tsx:23,31, compare.tsx:11-19; app/src/routes/workbench.tsx:20-27.
- Workbench API: app/src/api/workbench.ts:67 liveTransport, :98 workbenchApi, :130-133 getRun, runCheck, runCounties, runFunnel.
- Dashboard: app/src/workbench/Entry.tsx:1-2 (auto jump), Shell.tsx:36-61 (create form), :66 (switcher); ProjectPage.tsx:3 (Preview unlock).
- API side: api/b2p_api/runs.py:688-724 (RunDetail, counties, funnel: no Figure route exists), projects.py:183-193 ProjectSummary (published_run_id, run_count; no latest run status), app.py:826 router mount.
- Engine Figures: engine/b2p/figure.py:244 AnswersFile, :422 answers(), :443 answers_from_run(run_dir).
- Parcel API: api/b2p_api/parcels.py:166-178 ParcelPayload, :629 parcel_results; engine/b2p/manifests.py:1274-1292 ParcelResult (no per-value source field).
- Budget: app/perf-budget.json caps.firstRouteJsGzipBytes 92160, measured 91550 (610 B headroom).

### Failing tests to write first (TDD, per WP)
1. data/staticSource.test.ts: malformed run_hash makes zero fetch; valid hash fetches one unit file; 404 -> unknown_run; superseded_by -> superseded; bad Figure -> refused.
2. data/apiSource.test.ts: same five cases through the Transport; GET only; no /diff path ever requested.
3. workbench run pages: getRun/runCounties/runFunnel results pass the run_hash check (planted wrong hash -> refused page, nothing rendered).
4. static build test: `vite build --mode static` dist grep "/api/" = 0, no workbench chunk, no route to /workbench, no fixture numbers (extend V34's dist.test.ts after V34 merges).
5. routes-title.test.tsx: each F route sets "Question · County · Bill"; focus lands on the h1 after navigation and after the result settles.
6. dashboard.test.tsx: lists every project; See results absent without a passed run; New bill -> W2; last-opened highlighted, no redirect.
7. wd2-banner.test.tsx: API-adapter results page shows the banner and Back to bills; static build never renders it.
8. csv.test.ts: CSV rows == validated Figure rows on the page, run_hash in header; button hidden in figma mode until unlocked.
9. split test: shell + county + grid files reassemble byte-equal to answers_from_run; grid not fetched until the slider panel opens; perf-budget.test.ts first route incl. validator <= cap.
10. provenance.test.tsx: NOTICE == data.lock == panel; Methods/Variants/Analyses rows from run.json; empty states "No variants run.".
11. parcel label: every numeric value in GET parcel detail carries a source label (own quote, PROXY, NOT FOUND, estimate) with its citation id.

### Interfaces needed from unmerged sessions (and assumptions)
- V27 WP1 (not started, worktree at main): static export layout per run. Assume one folder per run_hash holding run.json, shell, per-county and per-grid unit JSON as F2 UnitRequest names them, methods map once, ledger "Variants run", plus WD-4 published-bills list. V28 WP2 owns the split shape; V27 writes it. If V27 picks other names, only the static UnitLoader changes.
- V27 WP2: workbench lockdown (login, CrossSiteGuard). Assume all API adapter GETs stay same-origin with no extra auth header from the app.
- V25 / V25b (not started): variant Figures and method-delta Figures. Assume the ledger entries shape {kind, what_changed, median_delta, p10, p90, figure_ref}; empty state until V25b.
- V11e and V21 (active): both regenerate app/src/api/openapi.json and types.ts; V21 edits engine/b2p/manifests.py. Any V28 API change (Figure units route, ProjectSummary latest run, parcel labels) waits for their merge and regenerates after.
- V34 (active): edits app/src/fixtures/dist.test.ts (fixture-in-dist grep). V28 extends that test only after V34 merges.

### BUILDABLE NOW (no unmerged dependency, no file of V20, V11e, V21, V34)
- BN-1 per-route titles + focus to h1 on all F routes (new app/src/data/useRouteTitle.ts; route page files; uses FixtureSource shell places and bill name).
- BN-2 D-3.3 states: unknown-run page, superseded banner, district-pending card with F1 components (PageState.tsx and route pages).
- BN-3 static build mode: App.tsx filter + vite mode "static", dist grep "/api/" = 0 test (vite.config.ts, App.tsx).
- BN-4 WD-1 bills dashboard on existing GET /projects + GET /runs (Entry.tsx, Shell.tsx, new Dashboard.tsx), no API change.
- BN-5 client-side Download CSV / county CSV from validated rows (pure function + hidden buttons).
- Not now: static adapter and WP2 split (V27 format), API adapter route (openapi collision), WP3 methods/variants blocks (V27, V25b), parcel labels (openapi + manifests collision; parcel page is V28b WP3).

### Risks
- First-route budget: 610 B headroom. Adapters, title hook and CSV must be lazy chunks (lazyFixtureSource pattern); F5 rolldown common-chunk note (+1.5 KB on a third consumer).
- V27 still blocked on TEAM LEAD TL12, login method and k with counsel; V28 Phase 2 waits on it (A4 wave A3w).
- Dashboard N+1 GET /runs per project: slow with many projects; fix needs an API field (Q4).
- Generated openapi.json / types.ts conflicts with V11e and V21 if V28 regenerates before they merge.
- figma-diff: F5 W6 light/dark carryover mask to F6; V28 has +1 run pixel bound only.
- Full-test lock contention and vitest lazy-page timeouts under load (F2 gate note).

### TEAM LEAD questions (recommended answer first)
- Q1 API adapter source for WD-2: (rec) new GET /projects/{id}/runs/{run_id}/units/{unit} through public.py over answers_from_run and the same splitter as the static export (one format, byte-equal); alt: map RunDetail/CountyResult to Figures in the app (second format, rejected by ARCH-17).
- Q2 Static judged build: (rec) separate `vite build --mode static` that drops the workbench registry and API adapter at build time; alt: runtime flag (cannot prove grep "/api/" = 0).
- Q3 V11d per-value source label scope: (rec) V28 adds the typed label to the parcel API after V11e and V21 merge; the parcel page that shows it is V28b WP3 (parcel inspector owner); V28 renders it nowhere else.
- Q4 Dashboard latest run: (rec) add latest_run {run_id, run_hash, status, created_at, passed} to ProjectSummary in V28 after V11e/V21 merge (one call); interim BN-4 uses parallel GET /runs.
- Q5 Budget: (rec) keep the 92160 B cap and the one perf-budget.json; lazy-load every V28 addition; no cap raise.
- Q6 Start BN-1 to BN-5 before V27 merges: (rec) yes, on lead GO, each as its own WP commit.

### OTHER-TEAM items (lead does not act)
- V27 TL12 + login method + k with counsel (blocks V27, so V28 Phase 2 adapters).
- A1-d counsel answer for public parcel results (decides whether parcel source labels ever show on the public site).
- Any push.

V28 PREP DONE

## BN BUILT (Phase 2, BUILDABLE NOW items, 2026-11-16)

Built on the lead's GO (Q1 to Q6 as recommended, Q5 keeps the 92,160 B cap). Branch v3/V28, main merged first (3620a228). One commit per item, test first, first-route bytes measured on every item. Never pushed, never merged to main.

### Evidence per item
| Item | Commit | What it does | Tests |
|---|---|---|---|
| BN-1 | 4ee7319f | Per-route document.title "Question · County · Bill" (ARCH-18). Lazy RouteTitle; county name only from the validated place list of a valid run_hash; no bill means the brand is appended. Title strings live in the lazy content/titles.ts. | data/routeTitle.test.tsx (9) |
| BN-2 | 51c4de6c | D-3.3 district card on ?geo=district:<id>: the district name from the place list (or the sentence) and "District numbers pending plan confirmation.", no number. Unknown-run and superseded states go through PageState. | data/DistrictPending.test.tsx (5) |
| BN-3 | f23b5395 | Static judged build: `pnpm -C app build:static` (vite --mode static, out dist-static). A resolve plugin swaps the workbench registry for an empty list; NOT DONE sessions come from a build-time define, so no API path reaches the dist. | src/static-build.test.ts (4, on a fresh static build): no "/api/", no "/api" base, no workbench chunk or client header, the only "/workbench" text is the drawn M8 link target |
| BN-4 | 1c7b8b6a | Bills dashboard at /workbench (WD-1): one row per project, created date, latest run status, date and short id, five step states, Open, See results only with a passed run, New bill to the draft page, last-opened highlighted, no redirect. Runs are asked only when run_count > 0; a failed layers call does not hide the list. | workbench/dashboard.test.tsx (6), pages.test.tsx updated |
| BN-5 | 70ba850c | Download CSV (D2b county table) and Download county CSV (D3): client-side CSV of exactly the validated rows shown, "# run_hash,<hash>" first line, RFC 4180 quoting, formula cells prefixed with ', no request. Figma mode keeps the frame text. | pages/results/csv.test.tsx (6), county.test.tsx updated |
| fix | 3bc649a9 | Home h1 focus from its lazy body (inline effect, no PageState import). Reflow e2e checks h1 focus (ARCH-18) and reads Tab order from its first wrap. D3 e2e expects the CSV button. | e2e reflow, results |
| fix 2 | ce2c32c1 | h1 focus moved out of PageState into the D6, D7, D10 and district pages. PageState remounts inside the phone sheet's view switch and stole focus (D2b overflow e2e failed 2 of 8). | D2b overflow e2e 8 of 8 |

### First-route JS (gz, cap 92,160 B, bytes are machine-independent)
| After | Bytes |
|---|---|
| main c8467e40 | 92,057 |
| BN-1 | 92,122 |
| BN-2 | 92,124 |
| BN-3 | 92,123 |
| BN-4 | 91,908 |
| BN-5 | 91,913 |
| fix | 91,917 |
| fix 2 (final) | 91,912 |
Net -145 B against main. BN-2 to BN-5 each lazy-load; the +1 to +5 B moves are chunk-map noise (lead accepted). The BN-1 note in app/perf-budget.json credits "the PageState focus call" for part of the +65 B; fix 2 removed that call, so the +65 B is the lazy RouteTitle import and its Suspense only.

### Full test runs (fulltest lock, shared Mac, builder timings not judged)
- Run 1 (after BN-5): pytest 5995 passed, 18 skipped; vitest 794 passed, 20 skipped; e2e 151 passed, 7 failed (6 reflow Tab-order, 1 D3 CSV). Fixed in 3bc649a9 and ce2c32c1.
- Run 2 (04:39 to 04:53 EST, load up to 58): pytest 5995 passed, 18 skipped; vitest 791 passed, 3 failed, 20 skipped. The 3 failures are in files V28 did not touch (workbench/run-pages, review-page): findBy at the 1 s default timed out at about 1,050 ms under load. Rerun of both files: 56 of 56 passed.
- Run 3 (06:22 EST; vitest, e2e and lint only, because V28 changes no Python and pytest was green in runs 1 and 2): vitest 792 passed, 2 failed. Both failures are e2e/figma/lib/runner.test.ts: the background shell found /usr/local/bin/node v22.16, which cannot load run.ts (ERR_UNKNOWN_FILE_EXTENSION). Environment, not V28 code; the file passes on nvm node v22.22.3.
- Run 4 (06:41 to 06:43 EST, nvm node v22.22.3 first on PATH, load 4 to 9): GREEN. vitest 794 passed, 20 skipped (62 files); Playwright e2e 158 passed; ruff check all passed; ruff format 531 files formatted; mypy no issues in 120 files; import_lint and lint-hex ok.
- TEAM NOTE: /usr/local/bin/node is v22.16 and comes before nvm on some shells' PATH; runner.test.ts needs node 22.18 or later (type stripping on by default).
- Deviation: no STEP 0 full run before building, per the lead's "targeted tests while building".

### TEAM NOTE: new copy strings (lead to confirm)
- content/titles.ts TITLES: why "Why this result", compare "Compare runs", note "Policy note", utah "Utah capacity", workbench "Workbench".
- workbench/copy.ts DASH: title "Bills", listLabel "Bills in this workspace", stepsLabel "Workbench steps", newBill "New bill", open "Open", seeResults "See results", lastOpened "Last opened", created "Created", latestRun "Latest run", noRuns "No runs yet.".
- content/results.ts RESULTS.downloadCsv "Download CSV".

### Assumptions
- A passed run is a run that is neither stale nor archived (See results shows only then).
- The dashboard shows run_id.slice(0, 12) as the short id.
- See results opens the W6 run page until WD-2 builds the results view.

V28 BN BUILT

## BN CHECKER FIX (lead checker verdict FAIL on 1 bug, 2026-11-16)

Fixed test first, one commit. Never pushed, never merged to main.

### Bug and risks
| Item | Test first (red, then green) | Fix |
|---|---|---|
| BUG: since ce2c32c1 the home route's PageState states (unknown run, malformed run_hash) gave no h1 focus (ARCH-18, D-3.3) | data/routeFocus.test.tsx: 11 public routes (/, how-it-works, results, why, reproduce, compare, rules, note, Utah, ?geo=county, ?geo=district) x 5 settled states (ok, superseded, refused, unknown run, malformed run_hash) x desktop and phone = 110 cases; the 4 home unknown and malformed cases were red | HomeRoute calls useFocusH1(undefined, result.status) for every state; the ok body still focuses its lazy h1 when it mounts. Every other PageState route already called the hook (Results, County, Why, HowItWorks, Reproduce, Utah, Compare, Rules, Note, DistrictPending). Pending has no h1 (busy state). |
| RISK: useFocusH1 depended on the whole search, so ?view= Map or Table and the phone sheet snap moved focus to the h1 (D-3.2) | routeFocus.test.tsx: the Table toggle keeps focus on the pressed button; then ?geo=county moves focus to the h1 (red before) | useFocusH1 depends on pathname, the ?geo= param and the settle status only. |
| RISK: reflow.spec.ts accepted any Tab rotation | the spec now records the first focusable element after the h1 in document order and asserts seen[0] equals it | e2e/reflow.spec.ts |
| RISK: csv.ts revoked the blob URL synchronously (Safari can cancel the download) | csv.test.tsx: revoke is not called before the timer runs, then is called with the blob URL (red before) | setTimeout(() => URL.revokeObjectURL(url), 0) |

The D-3.3 sentence moved from DistrictPending.tsx into content/results.ts (re-exported, so imports do not change). Putting it in content/titles.ts instead made a shared chunk and cost 12 B on the first route, so it went to results.ts, which the same lazy route already loads.

### First-route JS (gz)
91,926 B (main c8467e40: 92,057; cap 92,160, 234 B left). The home focus hook is in the eager Home module, which already imports PageState. Noted in app/perf-budget.json measured.v28_bn_end, which also corrects the v28_bn1 note: the focus call has left PageState.

### TEAM LEAD REVIEW: check with others before use
LEAD DECISION 2026-11-16: accepted for now; the team lead reviews each string here. Each string lives once in a content or copy module and is edited there, never as a literal in a component. engine/b2p/vocab.yaml (which generates api/vocab.ts) is not edited by this session.

| String | file:key | Rule it follows | What it replaces |
|---|---|---|---|
| Why this result | app/src/content/titles.ts:TITLES.why | ARCH-18 title "Question · County · Bill"; plain words, no digits | the brand-only title on /fl/:bill/:run/why |
| Compare runs | app/src/content/titles.ts:TITLES.compare | same | brand-only title on /compare |
| Policy note | app/src/content/titles.ts:TITLES.note | same | brand-only title on /note |
| Utah capacity | app/src/content/titles.ts:TITLES.utah | same | brand-only title on /ut/:bill/:run |
| Workbench | app/src/content/titles.ts:TITLES.workbench | same; folded away in the static build | brand-only title on /workbench |
| District numbers pending plan confirmation | app/src/content/results.ts:DISTRICT_PENDING | 06-DESIGN D-3.3 quote, verbatim | nothing: ?geo=district had no page |
| Bills | app/src/workbench/copy.ts:DASH.title | WD-1 dashboard h1; sentence case | the redirect from /workbench to the last project |
| Every bill in this workspace, one row per project. | copy.ts:DASH.lead | plain one-sentence lead | nothing (new page) |
| Bills in this workspace | copy.ts:DASH.listLabel | accessible list name | nothing |
| Workbench steps | copy.ts:DASH.stepsLabel | accessible list name; step names reuse COPY | nothing |
| New bill | copy.ts:DASH.newBill | WD-1 action; opens the existing CreateForm | nothing |
| Open | copy.ts:DASH.open | WD-1 action, with the project title in its accessible name | nothing |
| See results | copy.ts:DASH.seeResults | WD-1 action, shown only for a passed run | nothing |
| Last opened | copy.ts:DASH.lastOpened | badge on the last-opened project | the automatic redirect |
| Created | copy.ts:DASH.created | row field label | nothing |
| Latest run | copy.ts:DASH.latestRun | row field label; status words from COPY.runStatus | nothing |
| No runs yet. | copy.ts:DASH.noRuns | empty state, plain words | nothing |
| Not started | copy.ts:DASH.notStarted (= NEW_COPY.notStarted) | reuses the F5 string | nothing |
| Download CSV | app/src/content/results.ts:RESULTS.downloadCsv | RUNBOOK-v3 section 5.0 Actions (D2b) | the frame text, shown only in the Vite mode figma before BN-5 |
| Download county CSV | app/src/content/results.ts:RESULTS_COUNTY.downloadCsv | F3 string (frame text), now live on D3 outside the Vite mode figma | no change to the string; BN-5 only made the button work |

### Tests
- Targeted: routeFocus.test.tsx 111 passed; csv.test.tsx 7 passed; data/ and pages/home 238 passed; DistrictPending and routeTitle 14 passed; tsc clean; focus e2e (reflow.spec.ts and results.spec.ts) 27 passed.
- Full make test lint under the fulltest lock (06:57 to 07:08 EST, load 39 to 9, nvm node v22.22.3 first on PATH, builder timings not judged): GREEN. pytest 5995 passed, 18 skipped; vitest 906 passed, 20 skipped (63 files); Playwright e2e 158 passed, 44 skipped; ruff check all passed; ruff format 531 files formatted; mypy no issues in 120 files; import_lint and lint-hex ok.

V28 BN CHECKER FIX DONE

## V28 FIX: D2b overflow e2e red on main, and e2e never tests a foreign build (lead requests, 2026-11-16)

Branch v3/V28-fix from main ed85038b. Never pushed, never merged to main.

### Verdict
- D2b on main was a foreign-build artefact. app/playwright.config.ts reused any server already on port 4391 (reuseExistingServer: !CI), so an e2e run could test another worktree's build. With the fix below, main's own D2b test (main's spec, no throttle) against main's own build on private ports passed 10 of 10 (12:34 EST, load 9 to 11). The race hunt is closed.
- One real test race was still found and is fixed (below). It needs a starved CPU (6x throttle). The app has no view race.

### Fix 1: e2e never tests a foreign build (test first)
- New app/e2e/ports.ts, the one place for the e2e ports: B2P_E2E_PORT (preview, default 4391), B2P_E2E_API_PORT (API, 8000), B2P_E2E_API2_PORT (W2b API, 8001), B2P_E2E_FIGMA_PORT (figma and study preview, 4393). A value that is not a port number throws.
- playwright.config.ts: the preview no longer reuses a server (reuseExistingServer false, as the API servers and the figma and study configs already were), so a busy port fails loudly. All three servers take their ports from ports.ts. make api takes API_PORT (Makefile, default 8000). The vite preview proxy follows B2P_E2E_API_PORT. e2e/api/workbench-flow.spec.ts reads both ports from ports.ts.
- Test: src/e2e-ports.test.ts (7): every web server of the three configs has reuseExistingServer false; default ports; each B2P_E2E_* variable reaches the URL and the command (make API_PORT, serve --port, preview --port, the proxy port); a bad value throws. 4 of 7 were red before the fix.
- Use: set the four variables in a worktree (this session ran 4511, 8511, 8512, 4513) to run e2e beside another session.

### Fix 2: the D2b test read the sheet before the run loaded (test-only)
- Under Emulation.setCPUThrottlingRate 6, a copy of the test failed 5 of 6 (chunk hashes matched this tree's own dist). The only history push was ?view=map from the sheet Handle click (PhonePage onSnap).
- The test goes to ?view=table and presses the handle when data-snap is not "full". While the run loads, PendingBody draws a peek sheet, so the test read "peek"; by the time handle.focus() and Enter ran, the loaded full sheet had replaced it and the locator resolved to its handle. Enter on a full sheet collapses it to the map by design (M9).
- No app race: PendingBody and the PageState body are different components, so the pending handle is a different DOM node (a queued tap or Enter cannot reach the loaded handle), and the settle moves focus to the h1. Only user actions write ?view. The ad1e0a2a focus hook deps are not in the failing stack.
- LEAD DECISION 2026-11-16: no app guard; M9 stays (the handle on a full table sheet collapses to the map, a deliberate user action).
- A user's queued tap cannot reach the loaded handle: PendingBody and the PageState body are different component types at the same slot, so React mounts a new handle button (a different DOM node). Evidence: in the throttled runs the only history push came from the loaded sheet's Handle onClick after the test's own Enter, and main's own build passed 10 of 10 without the test's early handle press.
- e2e/results.spec.ts D2b now runs at 6x CPU throttle and waits until no [aria-busy='true'] remains before it reads data-snap. Red before (throttle on, wait removed): 3 of 6 failed. Green after: 6 of 6 (load 62 to 121).
- No app source change: the first-route bytes do not move (vite.config.ts changes only the dev and preview proxy target).

### Tests
- Targeted: src/e2e-ports.test.ts 7 passed (with and without the B2P_E2E_* variables set); D2b overflow e2e 6 of 6 at 6x throttle.
- Full make test lint under the fulltest lock on private ports 4511, 8511, 8512, 4513, after merging main 1e1e872a (merge a077b2d8), 16:58 to 17:15 EST, load 27 to 67, builder timings not judged: GREEN. pytest 6356 passed, 18 skipped; vitest 997 passed, 20 skipped (69 files); Playwright e2e 161 passed, 47 skipped; ruff check all passed; ruff format 558 files formatted; mypy no issues in 122 files; import_lint and lint-hex ok.
- Earlier attempts on this branch: two vitest runs (load 37 to 46) failed 2 to 4 tests in workbench/run-pages and review-page (findBy at the 1 s default, about 1,050 ms). These files are not touched here; the same tests failed with this branch's new test excluded, and both files pass 56 of 56 alone. TEAM NOTE: those tests need a longer findBy timeout on a loaded Mac.

V28 FIX DONE

## V28 FLAKE: workbench test waits on a loaded Mac (lead GO, 2026-11-16)

Branch v3/V28-flake from main 042ee461. Never pushed, never merged to main.
- One shared constant: app/src/test-timeouts.ts (LOADED_FIND_MS 10,000 for findBy and waitFor; LOADED_TEST_MS 30,000 per test), applied by useLoadedMachineTimeouts() at module scope in workbench/run-pages.test.tsx and review-page.test.tsx. Vitest isolates files, so other files keep their defaults. The one explicit 4,000 ms wait now uses LOADED_FIND_MS.
- A second race found under load: W6 "reads GET /runs/{id}..." asserted the counties and funnel requests right after the headline rendered; they now wait for the requests.
- Proof under load (5 or 6 copies of both files at once): before, 5 of 5 runs failed 1 to 3 tests (load 107 to 129); after, 4 of 5 passed and the fifth hit the W6 race, fixed above; then 12 of 12 passed (load 112 to 229).
- Full vitest: 997 passed, 20 skipped (69 files) at load 220 to 265.

V28 FLAKE DONE
