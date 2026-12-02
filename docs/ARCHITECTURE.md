# Bill2Parcel architecture (draft for team-lead review, TL-7)

This file maps the code as it stands at main bb3de28 (2026-11-22): the modules, how a run moves from the engine to a run folder and on to the API and the static site, the job lanes, and which parts were written with AI help and how they were checked. Every statement points at a file and a symbol or section in this repository (not a line, which moves); anything the repository does not record is marked NOT FOUND. Decision ids (D-x.y, ARCH-n) refer to the reviewed v2 design and architecture, which live outside this repository.

## 1. Top-level layout

| Folder | Role | Source |
| --- | --- | --- |
| `engine/b2p/` | The engine: rules, data layers, deterministic pipeline, hazard simulation, run folders, publish and release. 106 files. | `engine/b2p/__init__.py` |
| `api/b2p_api/` | FastAPI server over the engine, for the workbench. Reaches the engine only through `b2p.public`. | `api/b2p_api/__init__.py`, `engine/b2p/public.py` |
| `app/src/` | React app: public pages (static site) and the workbench. | `app/src/routes/app.ts` |
| `bench/` | Performance bench behind `make bench` (ARCH-2, D-1.35). | `bench/__init__.py` |
| `tools/` | Lint checks, code generators and one-off session scripts. | `tools/import_lint.py` |
| `tests/` | Shell guard scripts that `make test` runs first (target `guard-tests`). | `Makefile` |

## 2. Module map

### 2.1 Engine (`engine/b2p/`)

Grouped by job. One line per module; the file header at line 1 is the source unless a line is given.

Rules and assumptions
- `rules.py`: rules file model, safe YAML loader, hash.
- `fields.py`: registry of every rule field.
- `options.py`: the single registry of building options.
- `assumptions.py`: assumption set model, loader, hash.
- `dated_rules.py`: picks the dated Live Local rules file for a year.
- `reftables.py`, `setaside.py`: Live Local reference tables and the set-aside rent cap (D-1.21).
- `states.py`: state pack loader (`states/<id>.yaml`).
- `vocab.py`: loads vocab.yaml, renders the app vocab and `docs/glossary.md`.
- `compiler/`: bill to rules compiler (ingest, extract, split, verify, ledger, provider, `llm_hosts.yaml`). Headers not mapped in this draft.

Data layers
- `transport.py`: the one HTTP guard (ARCH-6). `download.py`: safe HTTPS download, resume, hash. `zip_guard.py`, `pdf_forms.py`, `xlsx_rows.py`: bounded readers for zip, PDF and xlsx.
- `arcgis.py`, `arcgis_pbf.py`, `esri_pbf/`: ArcGIS REST layers to Parquet (D-2.2); `esri_pbf/` is vendored with its own LICENSE and NOTICE.
- `acs_summary.py`, `dor_portal.py`, `gtfs_licences.py`, `insurance.py`, `hardcost.py`, `sales.py`: single-source readers.
- `registry.py`: finds, adds and removes data layers. `datalock.py`: `data.lock` and immutable data generations (ARCH-3). `retention.py`: frees old generations. `notice.py`: renders NOTICE from data.lock.
- `parcels.py`, `parcels_view.py` (+ `parcels_view.sql`), `store.py`: join layers to parcels and build the DuckDB store. `neighbours.py`, `walknet.py`, `transit_classes.py`, `districts.py`, `geo.py`: spatial helpers.
- `budget.py`: D-2.5 memory budget numbers.
- `io.py`: the one place that writes files, atomically (ARCH-6).

Deterministic pipeline
- `pipeline.py`: scope through pro forma and funnel.
- `scenario.py`, `eligibility.py`, `envelope.py`, `fees.py`, `proforma.py`, `rdev.py`, `funnel.py`: the steps.
- `histograms.py`: break-even histograms that the simulation reads.

Hazard model and simulation
- `hazard.py`: the hazard evaluator (ARCH-11, D-4.5), the one function behind jobs, sliders and the inspector.
- `methods.py`: closed method registry (A2-M1). `smooth.py`: smooth best-hazard option rule.
- `atoms.py`: hazard atoms and their size against `CAP_BYTES = 256_000_000` (`atoms.py`). `atomstore.py`: per-county atom tables with no parcel id or address (B9, D-4.4).
- `fit.py`, `fit_inputs.py`, `fit_write.py`, `fit_year.py`, `fitted.py`, `e0_area.py`: fitting and fitted-parameter files.
- `draws.py`, `hazard_draws.py`, `simulate.py`, `hazard_run.py`, `rqmc.py`, `outcome_draws.py`: draws, the 2.x run path and its standard errors.
- `aggregate.py`, `places.py`: county, state and place results.
- `analyses.py`: post-run analyses, Sobol estimators (A2-M11, D-1.25).

Runs, identity and outputs
- `runs.py`: `run_simulation` and `reproduce` into a run folder. `checkpoint.py`: resumable county checkpoints (D-2.6). `reuse.py`: same inputs give the same run, race-safe publish (ARCH-4).
- `runhash.py`, `treehash.py`, `fingerprint.py`, `numprint.py`, `runnames.py`: run identity, engine tree hash, numeric fingerprint.
- `manifests.py`: layer manifest, run manifest, result models.
- `calibrate.py`, `backtest.py`, `vintage.py`, `vintage_build.py`, `passrule.py`, `passrule_sim.py`, `protocol.py`, `evidence.py`: calibration, backtest and validation protocol.
- `livestore.py`: live store, run tables memory-mapped as Arrow IPC with an LRU (ARCH-15).
- `figure.py`: the Figure schema and answers file (ARCH-17). `publish.py`, `grid_export.py`: the static judged site (WD-4, ARCH-19). `release.py`: release folder, one tar per source and county (D-4.9).
- `cli.py`: the `b2p` command line. `public.py`: the one door from the API into the engine (ARCH-1), lazy (PEP 562).

### 2.2 API (`api/b2p_api/`)

- `app.py`: settings, error shape, request guards, `create_app`, routers under `/api`.
- `exposure.py`: exposure rules, argon2id login, session cookie (ARCH-24).
- `store.py`: project folders, atomic writes (`store.py`), locks.
- `jobs.py`: long work as FIFO jobs on one thread (`JobRunner`, `jobs.py`).
- `supervisor.py`: starts and supervises child processes through posix_spawn (ARCH-16). No b2p import.
- `live.py`: the live lane worker (`LiveWorker`, `live.py`).
- Routes: `projects.py` (bill upload, compile job), `review.py` (draft, patches, commit), `layers.py`, `runs.py` (create, list, results, diff, publish, archive), `parcels.py` (search, inspector), `exports.py` (evidence routes, calibrate job; export is a 501 placeholder).

Boundary: `tools/import_lint.py` fails `make lint` when the API imports any b2p module other than `b2p.public` (`FACADE = "b2p.public"` and `check_source` in `tools/import_lint.py`) or any private first-party name or module (the same file's `is_private` and `private_module`). At bb3de28 the only `b2p` import line in `api/b2p_api/` that is not `b2p.public` is a docstring in `api/b2p_api/app.py`.

### 2.3 App (`app/src/`)

| Folder | Role | Source |
| --- | --- | --- |
| `api/` | API base URL (`VITE_API_BASE`, else `/api`), generated types, figure validator, vocab | `app/src/api/base.ts` |
| `routes/` | Route registries; the workbench registry is dropped in static mode | `app/src/routes/app.ts`, `app/src/routes/public.tsx` |
| `pages/` | Home, compare, results, public pages | header NOT FOUND |
| `content/` | Static copy of the public pages, not data | `app/src/content/home.ts` |
| `gate/` | Render gate (ARCH-17): validate a figure, then render or refuse | `app/src/gate/FigureGate.tsx` |
| `charts/`, `map/`, `kit/`, `layout/` | Charts in a shared frame, inline SVG Florida map, UI kit, desktop and phone shells | `charts/ChartFrame.tsx`, `map/FloridaMap.tsx`, `kit/Card.tsx`, `layout/DesktopShell.tsx` |
| `data/`, `fixtures/` | DataSource context: the fixture source in dev and workbench builds, the static adapter in `--mode static` (the choice folds at build time); design and synthetic fixtures | `data/context.tsx`, `data/staticSource.ts`, `fixtures/source.ts` |
| `workbench/` | Workbench shell and pages (Check, Draft, Project, Results, Review) | `workbench/Shell.tsx` |
| `gallery/`, `figma/`, `study/` | Component gallery, Figma pixel-gate hooks, user study | `gallery/Gallery.tsx`, `figma/state.ts`; `study/` header NOT FOUND |

### 2.4 Bench and tools

- `bench/`: runner (1 cold run, then N warm; `bench/runner.py`), gate against `bench/baseline.json` (`bench/gate.py`), scale bench on replica stores (`bench/scale.py`), API p95 bench with a 1.25 busy-to-idle ratio (`bench/api_p95.py`), publish bench (`bench/publish_site.py`), bench lock (`bench/lock.py`).
- `tools/`: lint checks (`import_lint.py`, `call_lint.py` bans file moves outside `b2p.io`, `case_lint.py`, `uv_lock_digest.py`), generators (`vocab_gen.py`, `how_sources.py`, `make_docs.py`), and dated one-off session scripts (`v11d_*`, `v19_*`, `v20_*`, `v26_*`, `rekey_recordings_v2.py`, `atom_count.py`).

## 3. Data flow: run, run folder, API, static site

```
b2p run simulate (cli.py)
  -> runs.run_simulation (runs.py)
       builds in .tmp-<run_id>-<nonce> (runs.py), publishes whole (reuse.py)
  -> <out>/<run_id>/
       manifest.json (runs.py), run.log (runs.py)
       state.json, counties.json, funnel.json  (RESULT_FILES, runs.py)
       adu.json, new_plat.json, se.json        (2.x only, runs.py)
       outcome_draws.parquet                   (runs.py; 2.x adds uncapped_bill/today)
       atoms/<fips>.parquet, atoms/replay.json (atomstore.py; runs.py)
       live/ Arrow IPC twins, live.json        (livestore.py LIVE_META)
  -> API reads:   api/b2p_api/runs.py run_dir, read_manifest, cached (CACHE_MAX)
  -> static site: b2p publish (cli.py, publish.py) -> bills.json, publish.json, source.json, run.json (publish.py)
                  app build:static (app/package.json) -> dist-static, no workbench (app/vite.config.ts)
                  dist-static/data/ <- the publish output; staticSource.ts reads it (siteFetcher: BASE_URL + data/)
```

- Reproduce: `b2p reproduce <manifest>` (`cli.py`) calls `runs.reproduce` (`runs.py`). With `--from-atoms` (`cli.py`) it calls `runs.reproduce_from_atoms` (`runs.py`), which re-simulates from `atoms/` and `atoms/replay.json` without parcels, store or rules.
- Calibrate: `b2p calibrate` (`cli.py`) writes `calibration.json` next to a run (`calibrate.py`).
- Release: `b2p release build` (`cli.py`, `Makefile`) builds data.lock, NOTICE, release.json, SHA256SUMS and one tar per source and county; it never uploads (`release.py`).
- Publish is refused while `k` is null in `assumptions/publish.yaml` (`publish.py`).
- The static build is checked to make no `/api` request (`app/src/static-build.test.ts`).
- Static reader: `app/src/data/staticSource.ts` reads `publish.json` first, fetches only the files it lists, and checks each file's bytes against its sha256 before parsing; `createSource` (`app/src/data/source.ts`) then checks run_hash, schema and the figure validator. A missing or malformed `publish.json` is an empty site. `main.tsx` calls `staticSource.boot` before the first render to find the default published run (`app/src/data/defaultRun.ts`).

## 4. Job lanes (D-4.2)

| Lane | What runs there | Limits | Source |
| --- | --- | --- | --- |
| Job lane | Runs, compiles, layer refresh, calibrate: one FIFO worker thread, one job at a time, each run in a supervised child process | states queued, running, done, failed, cancelled (`jobs.py`); `CANCEL_WAIT_S = 30.0` (`jobs.py`); `JOBS_PER_USER = 1` (`app.py`); run child memory `RUN_MEM_MB` (`app.py`) | `api/b2p_api/jobs.py` |
| Live lane | Slider evaluations: one persistent worker process, never queued behind the job lane | `LIVE_TIME_LIMIT_S = 1.0` (`live.py`), `LIVE_MEM_MB = 1024 + 256` (`live.py`), `LIVE_REPLY_MAX = 64 << 20` (`live.py`); `EVALUATE_PER_MIN = 60` (`app.py`) | `api/b2p_api/live.py` |

- Lane choice: `hazard.lane()` (`engine/b2p/hazard.py`) returns "live" or "job" against `LIVE_BUDGET_S = 0.150` (`hazard.py`). A shard over `CAP_BYTES` goes to the job lane (`atoms.py`).
- Fallback: a live timeout, over-memory or bad reply raises `LiveFallback` (`live.py`), meaning the request runs as a job instead.
- Child processes: `supervisor.py` enforces memory (`MEM_EXIT = 86`; sampling every `MEM_SAMPLE_S = 0.05`) and kill grace (`KILL_GRACE_S = 5.0`).
- Memory sum rule (D-2.5): the run child, the API and the live worker share an 8 GB budget (`app.py`).

## 5. AI-assisted code and how it was checked

### 5.0 What the repository records
- `README.md`, section "Disclosure of AI and external services", bullet "AI coding assistants": OpenAI Codex, Cline (with OmniRoute and UF NaviGator models, and with Claude through the Anthropic API) and Claude Code wrote code in this repository, under human review.
- `docs/DISCLOSURES.md`, section "AI-Assisted Code Generation": the same four tools, each with what STATUS.md says it was used for and its terms page or NOT FOUND.
- `README.md`, same section: the model used inside the product (bill compiler) only proposes rules with verbatim quotes, a human approves each, and it never computes a number or a result. Tests replay recorded answers with a fake provider and make no model call.
- `CLAUDE.md`: the file that instructs every Claude Code session in this repository.
- NOT FOUND: a per-file or per-module record of which lines were AI-written. The session reports in `docs/reports/v2/` (53 `session-*.md` files plus `STATUS.md`) name the files each build session changed and how it was checked; they are the nearest record of which code came from which AI-assisted session.

### 5.1 Per-session map (merged build sessions)

The session reports, `STATUS.md` and `CLAUDE.md` cited in this section were taken out of the current tree on 2026-12-02, before the repository went public. Read them in the git history up to commit 65b90645, for example `git show 65b90645:docs/reports/v2/session-V25.md`.

One row per merged build session, from the MERGED rows of `docs/reports/v2/STATUS.md` (line in the last column; STATUS.md is append-only) and the session reports.
- Venues: sessions ran in more than one AI coding tool, each under human review. The tools are the four that `docs/DISCLOSURES.md` lists: OpenAI Codex (for example F4), Cline with OmniRoute and UF NaviGator models, Claude via the Anthropic API in Cline (for example V05c), and Claude Code (STATUS rows "Tool mix (correction)" and "<id> venue"). The Venue column gives the planned venue from those rows, dated 2026-11-10 or later. NOT FOUND means no venue row exists. A planned venue is not a record of the tool that wrote each line.
- Modules: the top paths of the merge diff where the merge sha resolves, else the paths the session report names most.
- Checker: the STATUS wording ("Sonnet checker", "lead checker") or the agent role the report names.
- Mutation: "yes" when STATUS or the report records a mutation check.
- Merge shas from before the 2026-11-21 outage are as STATUS records them. Many no longer resolve in this rebuilt history (for example `5aac0053`, `85178b08`). The V01 to V12 shas and the post-outage shas (`61055e7`, `9d49a68`, `129fbc6`, `6e4efed`, `bf48ae3`) do resolve.

| Session | Modules it built (top paths) | Checker | Mutation | Merge | Report | STATUS | Venue (planned) |
| --- | --- | --- | --- | --- | --- | --- | --- |
| V01 | `engine/b2p/compiler/ledger.py`, `engine/b2p/public.py`, `tools/import_lint.py` | Reality Checker, Codebase Archaeologist, Codebase Onboarding Engineer | no | 10c8806 | session-V01.md | :11 | NOT FOUND |
| V02 | `bench/cli.py`, `bench/runner.py`, `bench/lock.py` | Model QA Specialist, Statistician, Reality Checker | no | de64292 | session-V02.md | :14 | NOT FOUND |
| V16 | `oracle/model.py`, `oracle/tolerances.yaml` | independent checker PASS | no | 0c0297d | session-V16.md | :17 | NOT FOUND |
| V02b | `bench/scale.py`, `bench/scale_store.py` | Reality Checker, Statistician, Model QA Specialist | no | cd70e72 | session-V02b.md | :20 | NOT FOUND |
| V11a-prep | `.githooks/pre-commit`, `.gitignore` | Legal Compliance Checker | no | a6443ce | session-V11a-prep.md | :23 | NOT FOUND |
| V05a | `engine/b2p/io.py`, `engine/b2p/transport.py`, `tools/call_lint.py` | Reality Checker, Codebase Archaeologist, AI-Generated Code Security Auditor | no | 4555415 | session-V05a.md | :29 | NOT FOUND |
| V03 | `engine/b2p/retention.py`, `engine/b2p/datalock.py`, `engine/b2p/manifests.py` | Reality Checker | no | 78fd408 | session-V03.md | :30 | NOT FOUND |
| F1 | `app/e2e/figma/lib/checks.ts`, `app/src/kit/tokens.gen.css` | checker run 14 PASS | no | bc2b9ed | session-F1.md | :31 | NOT FOUND |
| V05b | `engine/b2p/store.py`, `engine/b2p/transport.py`, `engine/b2p/compiler/provider.py` | Reality Checker | no | dc3c8f2 | session-V05b.md | :32 | NOT FOUND |
| V04 | `engine/b2p/reuse.py`, `engine/b2p/numprint.py`, `engine/b2p/runs.py` | Reality Checker | no | c03b0ce | session-V04.md | :56 | NOT FOUND |
| V06 | `engine/b2p/geo.py`, `engine/b2p/states.py`, `layers/parcels-fgio/fetch.py` | Codebase Archaeologist, Cartography Designer, Model QA Specialist | no | 3e1c2fd | session-V06.md | :60 | NOT FOUND |
| V11a | `engine/b2p/gtfs_licences.py`, `layers/zoning-rules/rules.yaml` | Legal Compliance Checker | no | 7ad08dd | session-V11a.md | :66 | NOT FOUND |
| V08 | `api/b2p_api/supervisor.py`, `api/b2p_api/jobs.py`, `bench/api_jobs.py` | Reality Checker, Workflow Architect, AI-Generated Code Security Auditor | no | 4842b31 | session-V08.md | :70 | NOT FOUND |
| V03b | `engine/b2p/retention.py` | NOT FOUND | no | 4722971 | session-V03b.md | :72 | NOT FOUND |
| V07, V07b | `engine/b2p/districts.py`, `engine/b2p/evidence.py`, `bench/b13.py` | Statistician, Spatial Data Scientist | no | 807200b, 2e2952e | session-V07.md | :73-74 | NOT FOUND |
| V09 | `engine/b2p/figure.py`, `app/src/api/validateFigure.gen.js` | Reality Checker, Codebase Onboarding Engineer | no | 04024f9 | session-V09.md | :79 | NOT FOUND |
| V12 | `engine/b2p/baseline_build.py`, `engine/b2p/scenario.py`, `engine/b2p/acs_summary.py` | Financial Analyst, judge-land-use-planner | no | dab7517 | session-V12.md | :85 | NOT FOUND |
| F2 | `app/src/kit/PublicBars.tsx`, `app/src/data/source.ts` | Reality Checker | no | 5aa33bd | session-F2.md | :95 | NOT FOUND |
| V11b | `engine/b2p/vintage.py`, `engine/b2p/dor_portal.py` | Reality Checker | no | 70ec743 | session-V11b.md | :99 | NOT FOUND |
| F5 | `app/src/workbench/fixtureTransport.ts`, `app/src/workbench/copy.ts` | Reality Checker | no | fe2360c | session-F5.md | :100 | NOT FOUND |
| V14a | `engine/b2p/sales.py`, `engine/b2p/rdev.py` | Reality Checker | no | 30d0319 | session-V14a.md | :101 | NOT FOUND |
| V15 | `engine/b2p/vintage_build.py`, `rules/livelocal-session-laws.yaml` | Reality Checker | no | 0daf28c | session-V15.md | :105 | NOT FOUND |
| V22 | `engine/b2p/walknet.py`, `engine/b2p/transit_classes.py`, `engine/b2p/parcels.py` | Web GIS Developer, judge-land-use-planner | yes | 6a99586 | session-V22.md | :113 | NOT FOUND |
| F3 | `app/src/charts/DifferenceFigure.tsx`, `app/src/map/flContextData.ts` | Reality Checker | no | 37ad002 | session-F3.md | :115 | NOT FOUND |
| V13 | `engine/b2p/options.py`, `engine/b2p/hardcost.py`, `rules/fees-benchmark.yaml` | 3 checkers | no | e4e5876 | session-V13.md | :118 | NOT FOUND |
| V14b | `engine/b2p/insurance.py`, `api/b2p_api/parcels.py` | Reality Checker | no | 311aac7 | session-V14b.md | :122 | Claude (:328) |
| F4 | `app/src/pages/compare/Compare.tsx` | NOT FOUND | no | 4a27ac8 | session-F4.md | :129 | Codex (:329) |
| V05c | `engine/b2p/compiler/provider.py`, `engine/b2p/compiler/llm_hosts.yaml` | NOT FOUND (security review recorded) | no | c01bd89 | session-V05c.md | :130 | Cline (:322, :330) |
| V10 | NOT FOUND | UX Researcher | no | 3e4ed92 | session-V10.md | :131 | Claude, escalated from NaviGator (:332, :363) |
| FU1 | `engine/b2p/geo.py`, `app/src/data/context.tsx` | checkers (role NOT FOUND) | no | fed787b | session-FU1.md | :134 | NOT FOUND |
| V05d | `engine/b2p/transport.py`, `engine/b2p/compiler/user_provider.py` | Reality Checker | no | c80bcba | session-V05d.md | :137 | NOT FOUND |
| V11c | `engine/b2p/baseline_build.py`, `layers/zoning-rules/rules.yaml` | gate checks 1 to 3 | no | 5d67440 | session-V11c.md | :142 | Claude + NaviGator (:333) |
| V17 | `engine/b2p/methods.py`, `engine/b2p/hazard.py`, `tools/atom_count.py` | Reality Checker | yes | efbb755 | session-V17.md | :143 | Claude + NaviGator (:334) |
| V18 | `engine/b2p/hazard.py`, `engine/b2p/atoms.py` | Reality Checker | yes | 65df175 | session-V18.md | :146 | Claude (:335) |
| V19 | `rules/livelocal-rent-cap.yaml`, `tools/v19_dated_rules.py` | checker (role NOT FOUND) | no | cd179cb | session-V19.md | :153 | Claude (:336) |
| V11d | `engine/b2p/baseline_build.py`, `engine/b2p/scenario.py` | lead checker | no | 6ad7928 | session-V11d.md | :155 | NOT FOUND |
| V27a | `engine/b2p/scenario.py`, `rules/livelocal-max-density.yaml` | judge-land-use-planner, lead checker | yes (FIX) | c45064c6 | session-V27a.md | :442, :480 | Claude (:344) |
| V11e | `engine/b2p/pipeline.py`, `engine/b2p/envelope.py` | lead checker | yes | a04946c7 | session-V11e.md | :482 | NOT FOUND |
| V28 | `app/src/content/titles.ts`, `engine/b2p/manifests.py` | lead checker | no | 92732380 | session-V28.md | :486 | Claude + NaviGator (:346) |
| V29 | `app/src/map/mapspec.ts`, `tools/vocab_gen.py` | lead checker | yes | 4b114140, e24d671e | session-V29.md | :490, :495 | NaviGator (:348) |
| V11e-fix | `assumptions/fl-2026q3.yaml` | Sonnet checker | yes | 5aac0053 | session-V11e-fix.md | :499 | NOT FOUND |
| V20 | `engine/b2p/fit.py`, `engine/b2p/protocol.py` | lead checker | builder only | e44d6c4c | session-V20.md | :501 | Claude (:337) |
| V30 | `engine/b2p/figure.py`, `engine/b2p/outcome_draws.py`, `engine/b2p/places.py` | Sonnet checker, lead re-check | yes | 85178b08, bf48ae3 | session-V30.md | :503, :542 | Claude + NaviGator (:349) |
| V26 | `engine/b2p/passrule.py`, `engine/b2p/passrule_sim.py` | Sonnet checker | yes | 4e25b091 | session-V26.md | :507 | Claude (:343) |
| V31 | `app/src/pages/results/Phone.tsx`, `app/src/kit/Controls.tsx` | Sonnet checker | no | e439ef3d | session-V31.md | :513 | Claude + NaviGator (:350) |
| V27 | `engine/b2p/publish.py`, `engine/b2p/grid_export.py`, `api/b2p_api/exposure.py` | lead checker, Sonnet checker | no | 466b4062, d4e32c2, 6e4efed | session-V27.md | :493, :525, :544 | Claude + NaviGator (:345) |
| V34 | `tools/make_docs.py`, `engine/b2p/release.py`, `engine/b2p/compiler/evaluation.py` | Sonnet checker | yes | 129fbc6, 72682be | session-V34.md | :526, :539 | NaviGator (:353) |
| V25 | `api/b2p_api/live.py`, `api/b2p_api/supervisor.py`, `bench/api_p95.py` | Sonnet checker | no | 61055e7 | session-V25.md | :527 | Claude (:341) |
| V20-fit, V21, V23 | `engine/b2p/simulate.py`, `engine/b2p/hazard_run.py`, `engine/b2p/runs.py`, `engine/b2p/livestore.py` | Sonnet checker | yes (V21) | 9d49a68 | session-V20.md, session-V21.md, session-V23.md | :511, :538 | Claude: V20, V21 (:337, :338); V23 Claude + NaviGator (:339) |

Merged rows with no session report of their own: V28-fix (STATUS row "V28-fix") and the V08 race fix (STATUS row "V08 race fix"). The pilot PA report is `docs/reports/v2/pilot-A.md` (STATUS row "PA").

### 5.2 How it was checked

| Check | What | Source |
| --- | --- | --- |
| Tests written first | at bb3de28 (`git ls-tree`, test_*.py, *.test.ts(x), *.spec.ts): engine 334, api 25, bench 12 pytest files; app 80 unit test files; 42 Playwright e2e specs; 8 shell guards; this branch adds 1 engine and 1 api test file | `engine/tests/`, `api/tests/`, `bench/tests/`, `app/src/**/*.test.ts(x)`, `app/e2e/`, `tests/guard-*.sh` |
| Lint and types | ruff, ruff format, mypy, import boundary, file-move ban, uv.lock digest, NOTICE render | `Makefile` target `lint` |
| Independent checkers | a separate checker session reruns tests and reviews each session at its sha; named in 57 report files (grep -il checker, at bb3de28) | for example the STATUS rows "V11e-fix MERGED" and "V26 MERGED", `docs/reports/v2/F4-checkpoint.md` |
| Mutation checks | planted mutants must be caught by the tests; recorded in 12 report files (grep -il mutat, at bb3de28) | for example the STATUS rows "V11e-fix MERGED" and "V26 MERGED" |
| Byte identity | reproduce and reproduce --from-atoms must give byte-equal result files | `engine/b2p/runs.py` `reproduce_from_atoms`, `reproduce` |
| Performance gate | bench stages against a baseline, regressions reverted | `bench/gate.py`, `bench/baseline.json` |
| Secrets guard | pre-commit hook refuses private paths and data files and runs gitleaks | `README.md` "Security" section, `.githooks/` |

History: 758 commits from def243c (2026-10-03) to bb3de28 (2026-11-22) (`git rev-list --count`).
