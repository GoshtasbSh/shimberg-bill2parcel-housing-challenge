# Bill2Parcel architecture (draft for team-lead review, TL-7)

This file maps the code as it stands at main e63a0f8 (2026-11-22): the modules, how a run moves from the engine to a run folder and on to the API and the static site, the job lanes, and which parts were written with AI help and how they were checked. Every statement points at a file and line in this repository; anything the repository does not record is marked NOT FOUND. Decision ids (D-x.y, ARCH-n) refer to the reviewed v2 design and architecture, which live outside this repository.

## 1. Top-level layout

| Folder | Role | Source |
| --- | --- | --- |
| `engine/b2p/` | The engine: rules, data layers, deterministic pipeline, hazard simulation, run folders, publish and release. 106 files. | `engine/b2p/__init__.py:1` |
| `api/b2p_api/` | FastAPI server over the engine, for the workbench. Reaches the engine only through `b2p.public`. | `api/b2p_api/__init__.py:1`, `engine/b2p/public.py:1` |
| `app/src/` | React app: public pages (static site) and the workbench. | `app/src/routes/app.ts:1-3` |
| `bench/` | Performance bench behind `make bench` (ARCH-2, D-1.35). | `bench/__init__.py:1` |
| `tools/` | Lint checks, code generators and one-off session scripts. | `tools/import_lint.py:1-7` |
| `tests/` | Shell guard scripts that `make test` runs first (target `guard-tests`). | `Makefile:33`, `:42-43` |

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
- `atoms.py`: hazard atoms and their size against `CAP_BYTES = 256_000_000` (`atoms.py:49`). `atomstore.py`: per-county atom tables with no parcel id or address (B9, D-4.4).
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
- `store.py`: project folders, atomic writes (`store.py:128`, `:132`), locks.
- `jobs.py`: long work as FIFO jobs on one thread (`JobRunner`, `jobs.py:228`).
- `supervisor.py`: starts and supervises child processes through posix_spawn (ARCH-16). No b2p import.
- `live.py`: the live lane worker (`LiveWorker`, `live.py:107`).
- Routes: `projects.py` (bill upload, compile job), `review.py` (draft, patches, commit), `layers.py`, `runs.py` (create, list, results, diff, publish, archive), `parcels.py` (search, inspector), `exports.py` (evidence routes, calibrate job; export is a 501 placeholder).

Boundary: `tools/import_lint.py` fails `make lint` when the API imports any b2p module other than `b2p.public` (`FACADE = "b2p.public"` at `tools/import_lint.py:19`; messages at `:165`, `:175`, `:181`) or any private first-party name or module (`:159`, `:163`). At e63a0f8 the only `b2p` import line in `api/b2p_api/` that is not `b2p.public` is a docstring (`api/b2p_api/app.py:659`).

### 2.3 App (`app/src/`)

| Folder | Role | Source |
| --- | --- | --- |
| `api/` | API base URL (`VITE_API_BASE`, else `/api`), generated types, figure validator, vocab | `app/src/api/base.ts:1-3` |
| `routes/` | Route registries; the workbench registry is dropped in static mode | `app/src/routes/app.ts:1-3`, `app/src/routes/public.tsx:1` |
| `pages/` | Home, compare, results, public pages | header NOT FOUND |
| `content/` | Static copy of the public pages, not data | `app/src/content/home.ts:1-4` |
| `gate/` | Render gate (ARCH-17): validate a figure, then render or refuse | `app/src/gate/FigureGate.tsx:1-3` |
| `charts/`, `map/`, `kit/`, `layout/` | Charts in a shared frame, inline SVG Florida map, UI kit, desktop and phone shells | `charts/ChartFrame.tsx:1`, `map/FloridaMap.tsx:1`, `kit/Card.tsx:1`, `layout/DesktopShell.tsx:1-3` |
| `data/`, `fixtures/` | DataSource context, fixture source as default; design and synthetic fixtures | `data/context.tsx:1-3`, `fixtures/source.ts:1-3` |
| `workbench/` | Workbench shell and pages (Check, Draft, Project, Results, Review) | `workbench/Shell.tsx:1-4` |
| `gallery/`, `figma/`, `study/` | Component gallery, Figma pixel-gate hooks, user study | `gallery/Gallery.tsx:1`, `figma/state.ts:1-3`; `study/` header NOT FOUND |

### 2.4 Bench and tools

- `bench/`: runner (1 cold run, then N warm; `bench/runner.py`), gate against `bench/baseline.json` (`bench/gate.py`), scale bench on replica stores (`bench/scale.py`), API p95 bench with a 1.25 busy-to-idle ratio (`bench/api_p95.py:1-4`), publish bench (`bench/publish_site.py:1-11`), bench lock (`bench/lock.py`).
- `tools/`: lint checks (`import_lint.py`, `call_lint.py` bans file moves outside `b2p.io`, `case_lint.py`, `uv_lock_digest.py`), generators (`vocab_gen.py`, `how_sources.py`, `make_docs.py`), and dated one-off session scripts (`v11d_*`, `v19_*`, `v20_*`, `v26_*`, `rekey_recordings_v2.py`, `atom_count.py`).

## 3. Data flow: run, run folder, API, static site

```
b2p run simulate (cli.py:1111)
  -> runs.run_simulation (runs.py:885)
       builds in .tmp-<run_id>-<nonce> (runs.py:958), publishes whole (reuse.py)
  -> <out>/<run_id>/
       manifest.json (runs.py:1406), run.log (runs.py:1411)
       state.json, counties.json, funnel.json  (RESULT_FILES, runs.py:139)
       adu.json, new_plat.json, se.json        (2.x only, runs.py:142-144)
       outcome_draws.parquet                   (runs.py:1308)
       atoms/<fips>.parquet, atoms/replay.json (atomstore.py:35-37; runs.py:1256, 1326-1330)
       live/ Arrow IPC twins, live.json        (livestore.py:8, :36)
  -> API reads:   api/b2p_api/runs.py run_dir (:461), read_manifest (:475), cache (:365, CACHE_MAX :81)
  -> static site: b2p publish (cli.py:1385, publish.py) -> bills.json, publish.json, source.json, run.json (publish.py:37-43)
                  app build:static (app/package.json:14) -> dist-static, no workbench (app/vite.config.ts:50-79)
```

- Reproduce: `b2p reproduce <manifest>` (`cli.py:1424`) calls `runs.reproduce` (`runs.py:1901`). With `--from-atoms` (`cli.py:1427`) it calls `runs.reproduce_from_atoms` (`runs.py:1512`), which re-simulates from `atoms/` and `atoms/replay.json` without parcels, store or rules.
- Calibrate: `b2p calibrate` (`cli.py:1450`) writes `calibration.json` next to a run (`calibrate.py:29`).
- Release: `b2p release build` (`cli.py:1432`, `Makefile:192`) builds data.lock, NOTICE, release.json, SHA256SUMS and one tar per source and county; it never uploads (`release.py:1-9`).
- Publish is refused while `k` is null in `assumptions/publish.yaml` (`publish.py:1-12`).
- The static build is checked to make no `/api` request (`app/src/static-build.test.ts:1-3`).
- NOT FOUND: app code that reads `publish.json` or `bills.json` by name.

## 4. Job lanes (D-4.2)

| Lane | What runs there | Limits | Source |
| --- | --- | --- | --- |
| Job lane | Runs, compiles, layer refresh, calibrate: one FIFO worker thread, one job at a time, each run in a supervised child process | states queued, running, done, failed, cancelled (`jobs.py:92`); `CANCEL_WAIT_S = 30.0` (`jobs.py:45`); `JOBS_PER_USER = 1` (`app.py:90`); run child memory `RUN_MEM_MB` (`app.py:120`) | `api/b2p_api/jobs.py:1-5`, `:228` |
| Live lane | Slider evaluations: one persistent worker process, never queued behind the job lane | `LIVE_TIME_LIMIT_S = 1.0` (`live.py:33`), `LIVE_MEM_MB = 1024 + 256` (`live.py:40`), `LIVE_REPLY_MAX = 64 << 20` (`live.py:43`); `EVALUATE_PER_MIN = 60` (`app.py:89`) | `api/b2p_api/live.py:1-2`, `:30`, `:107` |

- Lane choice: `hazard.lane()` (`engine/b2p/hazard.py:1157`) returns "live" or "job" against `LIVE_BUDGET_S = 0.150` (`hazard.py:898`). A shard over `CAP_BYTES` goes to the job lane (`atoms.py:789`).
- Fallback: a live timeout, over-memory or bad reply raises `LiveFallback` (`live.py:81`), meaning the request runs as a job instead.
- Child processes: `supervisor.py` enforces memory (`MEM_EXIT = 86`, `:76`; sampling every `MEM_SAMPLE_S = 0.05`, `:94`) and kill grace (`KILL_GRACE_S = 5.0`, `:98`).
- Memory sum rule (D-2.5): the run child, the API and the live worker share an 8 GB budget (`app.py:102-111`).
- The default live evaluate handler is still a placeholder (`live.py:61`).

## 5. AI-assisted code and how it was checked

What the repository records
- `README.md:70`: "Claude Code was used to write code in this repository, under human review."
- `README.md:51-69`: the model used inside the product (bill compiler) only proposes rules with verbatim quotes, a human approves each, and it never computes a number or a result. Tests replay recorded answers with a fake provider and make no model call.
- `CLAUDE.md:3`: the file that instructs every Claude Code session in this repository.
- NOT FOUND: a per-file or per-module record of which lines were AI-written. The session reports in `docs/reports/v2/` (61 `session-*.md` files plus `STATUS.md`) name the files each build session changed and how it was checked; they are the nearest record of which code came from which AI-assisted session.

How it was checked

| Check | What | Source |
| --- | --- | --- |
| Tests written first | engine 324, api 22, bench 12 pytest files; app 78 unit test files; 39 Playwright e2e specs; 8 shell guards | `engine/tests/`, `api/tests/`, `bench/tests/`, `app/src/**/*.test.ts(x)`, `app/e2e/`, `tests/guard-*.sh` |
| Lint and types | ruff, ruff format, mypy, import boundary, file-move ban, uv.lock digest, NOTICE render | `Makefile:45-54` |
| Independent checkers | a separate checker session reruns tests and reviews each session at its sha; named in 54 report files | for example `docs/reports/v2/STATUS.md:499`, `:503`, `docs/reports/v2/F4-checkpoint.md:77` |
| Mutation checks | planted mutants must be caught by the tests; recorded in 12 report files | for example `docs/reports/v2/STATUS.md:499`, `:507` |
| Byte identity | reproduce and reproduce --from-atoms must give byte-equal result files | `engine/b2p/runs.py:1512`, `:1901` |
| Performance gate | bench stages against a baseline, regressions reverted | `bench/gate.py`, `bench/baseline.json` |
| Secrets guard | pre-commit hook refuses private paths and data files and runs gitleaks | `README.md` "Security" section, `.githooks/` |

History: 707 commits from def243c (2026-10-03) to e63a0f8 (2026-11-22) (`git log`).

## TEAM LEAD REVIEW

| Item | Question |
| --- | --- |
| 5, per-module AI map | The repository has no per-file AI record. Is "all modules written in Claude Code sessions under human review, see session reports" enough for the rules, or should a table per session be added? |
| 4, live handler | `live.py:61` default evaluate handler is a placeholder. Say so in the judged docs, or leave it out? |
| 3, static reads | No app code reads `publish.json` by name. Confirm the public pages read the published files another way before this doc claims a link. |
