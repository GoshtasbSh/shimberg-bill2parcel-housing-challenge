<!-- Explains what Bill2Parcel is, how to start it, and how it uses AI and outside services. -->

# Bill2Parcel

<img src="docs/brand/bill2parcel-logo-and-name.png" alt="Bill2Parcel logo: a bill page turning into a parcel with a house" width="420">

**Team:** Goshtasb Shahriari Mehr, Tiffany Steinke, Nasim Yeganeh.

**The tool is not hosted online.** It runs on your own machine from this repository in about two minutes (Start here, below). With no data and no key it opens a synthetic sample, labelled on screen, on which every step works; it shows no Florida result. The real results are in Results so far, and their run files are available from the team on request.

Bill2Parcel reads a Florida state housing bill, turns each clause into a development rule a person approves, and estimates the change in homes the bill would bring over five years, by county and place and summed to the state, with an uncertainty range. Florida is the state pack (`states/fl.yaml`); the engine runs per county and sums the counties to a state total, and so far it has run on an Alachua County pilot, a three-county test and a 13-county run (partial data; Results so far, below). Bills that tighten rules (permit caps, moratoria, down-zoning) are not modelled yet. The 67-county run is in progress, and no statewide result is claimed.

It implements the challenge's five benchmark scenarios (`rules/adu-benchmark.yaml`, `rules/fees-benchmark.yaml`, `rules/missing-middle-benchmark.yaml`, `rules/parking-benchmark.yaml`, `rules/transit-benchmark.yaml`) and the Florida Live Local Act (`rules/livelocal.yaml` and its session-law files). The 36 rules behind the Alachua pilot are in `rules/livelocal-sb1730-2025.yaml`; each rule carries the bill clause (`clause`), the quoted words (`evidence_quote`) and its approval (`status`, `reviewer`). On real Alachua data, Live Local rules r008, r095, r009, r011, r023 and r026 do not run yet: two parcel columns they need (`available_parking_dist_m`, `in_tod_area`) are not built, and the run lists them as missing.

<!-- make docs: scope begin (generated from code by tools/make_docs.py; run make docs, do not edit) -->
Bill2Parcel is an open-source tool that turns a state housing bill into development rules, each tied to a verbatim quote and clause of the bill, and tests those rules on Florida parcels. A person approves every rule before it is used.

Scope today:

- Alachua first; statewide run pending. The data.lock of this repository covers county FIPS 12001; the 67-county run is in progress and no statewide result is claimed.
- Results by county and place on the public pages; parcel view in the local workbench only, until counsel answers on republishing per-parcel values (AMENDMENT-A1 A1-d).
- Intended users: legislative and housing-finance staff; also local planning staff, to see how a state bill changes their jurisdiction's lots and to write a local ordinance's rules by hand (AMENDMENT-A2 A2-6).
- Non-uses: not a permitting, zoning-verification, plan-review or legal-conflict tool. Local values outside opened codes are PROXY.
- Docs from code: `make docs` writes the generated parts of `docs/method.md`, this scope block and `docs/method/ADDING-A-METHOD.md`; `make lint` fails when they are stale.
- `make figma-diff` is a maintainer check: it needs the private design pack (`docs/design/figma-v2/`) and skips with a notice in the public repo.
<!-- make docs: scope end -->

## Start here

1. `make setup-tool` installs the Python and app dependencies (Python 3.12 through uv, Node 22, pnpm).
2. `make quick-check` takes from about 30 seconds to 2 minutes, downloads no data and needs no key. It checks every data-layer manifest, then runs, calibrates and reproduces a small synthetic sample. The numbers it prints are synthetic, not results. It ends with a line that says the run matches its output hashes.
3. To use the tool: `make api` in one terminal and `pnpm -C app dev` in another, then open http://localhost:5173/workbench. With no data it opens a synthetic sample, labelled on screen: you can read its rules with the quoted bill text, approve or reject them and start a run. http://localhost:5173/ shows the public pages with a labelled fixture demo.
4. Read [docs/MODEL_AND_ASSUMPTIONS.md](docs/MODEL_AND_ASSUMPTIONS.md) for the model and its assumptions, and [docs/DISCLOSURES.md](docs/DISCLOSURES.md) for the use of AI and the open security findings.

A run on real data needs the Alachua data (`make fetch-sample`) and one manual download of about 10.5 GiB (the statewide parcel File Geodatabase, below). The Make targets table below lists every target.

## Results so far

No result for all 67 counties exists. The 67-county run was still in progress on 21 December 2026; the 13-county run below is partial data.

| Run | What it covers | Result |
| --- | --- | --- |
| Alachua County pilot | The Live Local Act as amended by SB 1730 (2025), against local zoning without the Act; 36 approved rules, 14 of which change the simulation; 1,024 simulated futures | About 878 extra homes in five years (run 37243b4b; 8 in 10 simulated futures fall between 254 and 1,498), with builder response held at 0; across the five tested settings of builder response the result runs from 878 down to 636 |
| Three-county test (Clay, Leon, Liberty), 20 December 2026 | The same pipeline outside Alachua, with the model fitted on these three counties only | A test of the pipeline, not a state result. Its SB 1730 run uses an AI-drafted demonstration rule set, so its numbers are not comparable with the 878 above |
| 13-county run (Alachua, Baker, Bradford, Broward, Calhoun, Clay, Collier, Dixie, Franklin, Gilchrist, Gulf, Hamilton, Hardee), 21 December 2026, runs 7636ceb2 and 0c353473 | Aggregated over 13 of Florida's 67 counties (partial data); the full 67-county run is in progress. 1,396,828 of 10,618,217 parcels (13.16%): large urban Broward, coastal Collier, university Alachua, suburban Clay and nine small rural counties; they are not a statistical sample. Its SB 1730 run uses an AI-drafted demonstration rule set, so Alachua inside this run does not equal the 878 above | Baseline 45,880 homes in five years (8 in 10 simulated futures between 40,317 and 51,990). Missing middle: +28,314 (21,992 to 33,934), demand-limited in most counties, so it measures the demand ceiling minus today. Transit: +3,091 (0 to 5,245), all from Alachua, the only county with a stop file. SB 1730: +4,035 (875 to 7,231), of which 3,188 is Alachua at its demand ceiling. ADU, fees, parking and HB 399: no change modelled, not a measured zero. A 13-county total, not a Florida total |
| 67 counties | The full run | In progress; no number yet |

The run files of these results are not in this repository (run folders and CSV files are not tracked); they are available from the team on request. Every real result of the 2.x model is labelled DIAGNOSTIC in [docs/MODEL_AND_ASSUMPTIONS.md](docs/MODEL_AND_ASSUMPTIONS.md).

## Limits

- Builder response is the largest assumption. It is held at 0, the lowest tested value, and at that value the Alachua result is the highest of the five tested settings, not a cautious figure.
- When a result reaches the county's demand ceiling, it measures the ceiling minus today's homes, not what the parcels could supply.
- Results are not checked against permits issued after the fit years. The older 1.x model fails its backtest (Command contract, Run (1.x)).
- Where no verified zoning map exists, zoning is estimated from parcel data (PROXY); its measured accuracy is in `evidence/proxy-accuracy-alachua.yaml`, for Alachua only.
- Six Live Local rules do not run on real data yet (named above). Bills that tighten rules are not modelled.
- The benchmark scenarios are hypothetical statewide rules from the challenge, not Florida law.

## Command contract

Run from a clean checkout. Each command is a Makefile target.

| Step | Command | Notes |
| --- | --- | --- |
| Setup | `make setup` | Checks Node, uv and pnpm, then `uv sync`, `pnpm -C app install --frozen-lockfile` and Playwright Chromium; sets the git hooks path. 5.65 s wall on a fresh clone on the team's Mac with warm caches (the uv cache, the pnpm store and Playwright Chromium already present), 2026-11-22. A first setup on a new machine downloads the Python packages, the app packages and Playwright Chromium: NOT MEASURED |
| Setup (tool only) | `make setup-tool` (add `OFFLINE=1` to install from local caches) | Python and app dependencies without the Playwright browser download; enough to run the tool |
| First look | `make quick-check` | Manifests valid, then a synthetic run, calibrate and reproduce; no data download; 17.6 s, 18.2 s and 29.1 s wall in three runs on the team's Mac (8 cores, load average 70 to 84, dependencies installed), 2026-11-22 |
| Data | `make fetch-sample` | Fetches every layer for Alachua (county 11) into `data/`, plus the small statewide Census tables. It never pulls a single file over 100 MB: a layer whose manifest lists a larger download is skipped and named with its size and the command to fetch it on purpose. Today that is `nal-prior-dor`, the statewide DOR 2023F roll zip (listed 872,657,414 bytes; Alachua rows are kept and the zip is deleted), which the real 2.x run reads: `uv run b2p data fetch nal-prior-dor --counties 11`. The parcel File Geodatabase is a manual step (below). `uv run b2p data verify` then checks the data against `data.lock` |
| Run (headline, 2.x) | `make run2` | A real Alachua 2.x run: `uv run b2p run simulate --counties 11 --assumptions assumptions/fl-2026q3-v2.yaml --fitted 12001=<sha>`, where `<sha>` is the name of the county's fitted file `validation/fitted/12001-<sha>.json` (`ls validation/fitted/`) |
| Run (1.x) | `make run` | A 1.x simulation run of the five benchmarks for Alachua into `workspace/runs`. 1.x limit: the 1.x model does not reproduce past permits. Its backtest gives 1.8 homes a year against 1,672.2 observed in 2015-2020, an error of -99.9% (a 1.x comparison; for 2.x this window is in-sample, since its fit years are 2016-2019) (docs/method.md section 18), so 1.x numbers are not headlines |
| Run (no data) | `make reproduce-sample` | Builds a clearly synthetic store in a temporary folder, runs, calibrates and reproduces it; downloads no data (uv may still sync packages). 42.35 s wall on a fresh clone on the team's Mac (8 cores, load average about 30), 2026-11-22 |
| Reproduce | `make reproduce` or `make reproduce RUN=<run id or folder>` | Re-runs the newest run in `workspace/runs` (or the named one) and compares its hashes; on a match it prints the data.lock sha it verified, the simulated futures and seed, and that the outputs match the run_hash in the run's manifest. A real run needs its run folder and the Alachua data it read (Data step); a layer served by a live web service can change upstream, and then it refuses and names each changed input. On a fresh clone with no data, `make reproduce-sample` runs the same check on a synthetic store |
| Tool (local) | `make api` in one terminal, then `pnpm -C app dev` in another | The API on 127.0.0.1:8000 (synthetic sample unless `B2P_WORKSPACE` is set) and the app on http://localhost:5173; the app proxies `/api` to port 8000 (or `B2P_E2E_API_PORT`) |
| Tool (built) | `pnpm -C app build`, then `pnpm -C app preview` | The production build in `app/dist`, served by Vite preview (http://localhost:4173 by default) with the same `/api` proxy |
| Static site | `make publish` | Writes the judged static site to `publish/` (each project's published run, `bills.json`, `publish.json`); without the 1 km grid while `k` is null in `assumptions/publish.yaml`; a synthetic run only with `PUBLISH_ALLOW_SYNTHETIC=1` |
| Static app | `pnpm -C app build:static` | Builds the public pages without the workbench into `app/dist-static/`; serve the folder with a server that answers every unknown path with `index.html` (the pages use real paths), for example `pnpm -C app exec vite preview --outDir dist-static --host 127.0.0.1 --port 8080`; a plain `python3 -m http.server` shows the home page but answers 404 to a reloaded or pasted deep link (`docs/DEPLOY.md` lists each host's fallback). The static data adapter (`app/src/data/staticSource.ts`) reads the `make publish` output from `app/dist-static/data/` and checks each file against `publish.json`; see Publishing the judged site |
| Test (full suite) | `make test` | Guard tests, engine and API tests, app unit tests, then the Playwright end-to-end tests (needs `make setup` for Chromium; about 27 minutes in CI). Status on 21 December 2026, CI run 50905442197 on commit a0847a8: 9,571 passed, 4 failed, 37 skipped. The suite does not pass in full on a clean Linux checkout; the four failing tests are named, with what is known about each, in [docs/DISCLOSURES.md](docs/DISCLOSURES.md). Reproduce compares a re-run with the stored hashes on the same machine; two output-hash tests differ between macOS and Linux in CI and the cause is not found |
| Lint | `make lint` | ruff, mypy, import and call lints, NOTICE, generated types and docs |

### Environment (pinned)

- Node 22.22.2 or newer (`NODE_MIN` in the Makefile, `engines` in `app/package.json`, `.nvmrc` 22). If the shell's node is older, make uses the newest Node 22 installed with nvm.
- pnpm 10.34.6 (`packageManager` in `app/package.json`; `corepack enable` under Node 22).
- uv 0.12.23 (the version CI pins in `.github/workflows/ci.yml`) and Python 3.12 (`requires-python` in `pyproject.toml`; uv installs it).
- gitleaks for the pre-commit hook (`brew install gitleaks`), else commits are refused.
- macOS or Linux with `make`. No Dockerfile yet.
- On Linux, Chromium also needs its system libraries once: `pnpm -C app exec playwright install --with-deps chromium` (uses sudo; CI does this through `CI=1`).
- To put the judged static site or the workbench online, see `docs/DEPLOY.md`.

### Manual step: the parcel File Geodatabase

The FGIO statewide parcels come as a File Geodatabase downloaded by hand (docs/data.md, parcels-fgio):

1. Download the statewide parcels as a File Geodatabase from https://geodata.floridagio.gov/datasets/FGIO::florida-statewide-parcels/about.
2. Unzip it into the gitignored `data/` folder as `data/Parcels.gdb` (or set `B2P_FGIO_GDB` to another `.gdb` folder; set `B2P_FGIO_LAYER` when the layer is not `CADASTRAL_DOR`).
3. Run `make fetch-sample`, or `B2P_FGIO_GDB="$PWD/data/Parcels.gdb" uv run b2p data fetch parcels-fgio` (the layer reads the folder from `B2P_FGIO_GDB` and refuses when it is unset; the make targets set it to `data/Parcels.gdb`). Without the geodatabase the fetch prints these steps and the layer stays without data.

Sizes of the downloads the real Alachua 2.x run needs beyond `make fetch-sample` (from the layer files and this Mac, 2026-11-22):

| Download | Size | Source of the size |
| --- | --- | --- |
| FGIO statewide parcels File Geodatabase (`data/Parcels.gdb`, statewide; only Alachua rows are kept) | download size NOT FOUND; the unzipped folder is 11,252,477,952 bytes (about 10.5 GiB) on the team's Mac | `du -sk data/Parcels.gdb`, 2026-11-22. No official download size found (checked 2026-11-22, nothing downloaded): the FGIO item behind the source page (ArcGIS item efa909d6b1c841d298b0a649e7f71cf2, owner FloridaGIO, https://www.arcgis.com/sharing/rest/content/items/efa909d6b1c841d298b0a649e7f71cf2?f=json) lists `size` 29,324,288,000, the hosted feature service's storage, not a file; its download API (https://geodata.floridagio.gov/api/download/v1/items/efa909d6b1c841d298b0a649e7f71cf2/filegdb) answers "Supported file formats are shapefile", so no File Geodatabase file with a Content-Length is offered there today; the layer files record none |
| DOR 2023F NAL roll zip (`nal-prior-dor`, statewide) | 872,657,414 bytes (DOR re-post of 2026-11-14) | `layers/nal-prior-dor/manifest.yaml` (download, known_limits) |
| Total of the two | at least 872,657,414 bytes plus the geodatabase download, which is NOT FOUND (its unzipped folder alone is 11,252,477,952 bytes) | the rows above |

### No UF account?

The default model host, UF NaviGator, needs a UF account and key. Nothing else does:

- Simulation, reproduce, calibration, the static site and every number need no model and no account.
- The five benchmarks and the fixture bills compile offline with the recorded answers.
- To compile a new bill, choose `--provider none` and write the rules by hand (`docs/hand-written-rules.md`), or use your own key with `--provider anthropic`, `--provider openai-compatible` (an allowlisted host) or a local model (`--provider local` with `B2P_LOCAL_MODE=1`). Your key is read from `B2P_USER_LLM_KEY` or a hidden prompt and never stored (Disclosure section below).

## Make targets

Every target in the Makefile, grouped. `engine/tests/test_readme_targets.py` fails when a target is missing here or a row names no target.

| Target | What it does |
| --- | --- |
| `make setup` | Checks Node 22.22.2 or newer, uv and pnpm, installs Python and app dependencies and Playwright Chromium, and sets the git hooks path. If the shell's node is older, make uses the newest Node 22 installed with nvm |
| `make setup-tool` | Installs what running the tool needs (`uv sync --frozen`, `pnpm -C app install --frozen-lockfile`) without the Playwright browser; `OFFLINE=1` installs from the local caches only |
| `make quick-check` | First-look check, no download: every layer manifest valid, then `make reproduce-sample` |
| `make judge-walk` | The judge's path on a fresh clone of `REF` (default `main`) in a new folder under `worktrees/`: `make setup`, `make reproduce-sample`, both app builds, a synthetic published site on a free 127.0.0.1 port, every public route checked (HTTP 200, one non-empty h1), each step's time and PASS or FAIL; no real data (`tools/judge_walk.sh`) |
| `make test` | The full suite: guard tests, engine and API tests (pytest), app unit tests (vitest), then the Playwright end-to-end tests (needs Chromium) |
| `make lint` | ruff, ruff format, mypy, import and call lints, the uv.lock digest, NOTICE, generated types and figure files, generated docs, app typecheck and the hex-colour lint |
| `make guard` | Fails if a forbidden path (private plans, secrets, data files) is tracked |
| `make guard-tests` | The shell guard tests in `tests/guard-*.sh` (run first by `make test`) |
| `make fetch-sample` | `b2p data fetch --all --counties 11 --sample`: every layer for Alachua into `data/`, plus the small statewide tables; `--sample` skips a layer that lists a single download over 100 MB and prints its command |
| `make fetch` | `b2p data fetch --all`; on a local machine also Alachua only (team lead rule A3); like `make fetch-sample` it skips, and names, a layer that lists a single download over 100 MB unless `--allow-large` is given (ask the team lead first) |
| `make geo-context` | The Georgia and Alabama context band of the results maps (one Census file), then `b2p data notice` |
| `make run` | A 1.x simulation run of the five benchmarks for Alachua into `workspace/runs` (not backtested as a fit: 1.8 a year against 1,672.2 observed, docs/method.md section 18) |
| `make run2` | A 2.x run (the headline model) for Alachua: `assumptions/fl-2026q3-v2.yaml` and the fitted file `validation/fitted/12001-<sha>.json`; `FITTED=<sha>` picks another |
| `make reproduce` | Re-runs the newest run in `workspace/runs` and compares its hashes |
| `make reproduce-sample` | On a clearly synthetic store in a temporary folder: run, calibrate and reproduce; downloads no data (CI runs it) |
| `make calibrate` | Writes `calibration.json` (priors, backtest, proxy accuracy, limitations) next to the newest run |
| `make fingerprint-sample` | The synthetic sample run CI compares across machines with `b2p fingerprint compare` (`FP_OUT` keeps it) |
| `make compiler-eval` | Compiles every compiler gold fixture offline from the committed recordings and writes `evidence/compiler-accuracy.json` |
| `make api` | Serves the API on 127.0.0.1:8000; without `B2P_WORKSPACE` it first seeds the synthetic sample when `workspace/sample/projects` is absent |
| `make api-sample` | Builds the synthetic sample workspace in `workspace/sample` (refused when `B2P_WORKSPACE` or `B2P_DATA_DIR` is set) |
| `make types` | Regenerates `app/src/api/types.ts` from the API schema; `make lint` fails when the committed file is stale |
| `make docs` | Writes the parts of `docs/method.md`, this README and `docs/method/ADDING-A-METHOD.md` that come from code (after the methods registry gate), `app/src/content/model-sources.ts` and `docs/DATA_PROVENANCE.md`; `make lint` fails when they are stale |
| `make publish` | Writes the static judged site to `PUBLISH_OUT` (default `publish`) from `PUBLISH_WORKSPACE` (default `workspace`): each project's published run, `bills.json` and `publish.json`; without the 1 km grid while `k` is null in `assumptions/publish.yaml`; a synthetic run only with `PUBLISH_ALLOW_SYNTHETIC=1` |
| `make release` | Builds the release folder in `OUT` (default `workspace/release`, which must not exist): `data.lock`, `NOTICE`, `release.json`, `SHA256SUMS`, the offline SBOM in `sbom/` (it runs `make sbom-local` first; `b2p release build` refuses without `--sbom`) and one tar per shippable source and county. Nothing is uploaded; counsel-held, fetch-only, public-record and lock-only rows never ship |
| `make sbom` | CycloneDX SBOMs of the Python workspace and the app in `sbom/` (CI; cdxgen is fetched by npx) |
| `make sbom-local` | The same SBOMs built offline in `SBOM_DIR` (default `sbom/local/`), every licence filled from the installed package metadata or flagged, with `sbom/local/licences.md` |
| `make bench` | The benchmark protocol of `bench/README.md` (5 warm runs, median per stage) against `bench/baseline.json`; `SESSION=Vnn` names the session |
| `make bench-baseline` | Rewrites `bench/baseline.json` for `SESSION=Vnn` |
| `make bench-scale` | Opt-in scale bench on synthetic replica stores (`SIZES` above 1 only on the statewide server) |
| `make figma-diff` | Maintainer check: the Figma pixel gate over the built frames in both themes; needs the private design pack (`docs/design/figma-v2/`) and skips with a notice without it |
| `make test-study` | Maintainer check: the Playwright study tests in `app/e2e/study` (design fixtures regenerated first when the pack is present) |
| `make public-gates` | Turns on GitHub secret scanning, push protection and private vulnerability reporting after the repository is made public |
| `make uv-lock-digest` | Rewrites `engine/b2p/uv_lock.sha256` after a `uv.lock` change (`make lint` checks it) |
| `make node-version` | Prints the node version make recipes run with |
| `make report` | Stub: prints "make report is available from Session 12"; does nothing yet |
| `make up` | Stub: prints "make up is available from Session 14"; does nothing yet |

## Deliverables and documentation

| Document | What it holds |
| --- | --- |
| [docs/method.md](docs/method.md) | The model, equations, assumption keys and their sources (partly generated by `make docs`) |
| [docs/data.md](docs/data.md) | Every data layer: source, licence, fetch, refresh, output and limits |
| [docs/DATA_PROVENANCE.md](docs/DATA_PROVENANCE.md) | The challenge's dataset inventory, generated from `data.lock` and the layer manifests |
| [docs/DISCLOSURES.md](docs/DISCLOSURES.md) | AI tools, models, external services, dependency licence exceptions and copied code |
| [NOTICE](NOTICE) | The licence text of every data source, quoted verbatim from `data.lock` |
| [SECURITY.md](SECURITY.md) | How to report a vulnerability privately; secret handling |
| [docs/method/ADDING-A-METHOD.md](docs/method/ADDING-A-METHOD.md) | Steps to add a method to the engine's methods registry |
| [docs/hand-written-rules.md](docs/hand-written-rules.md) | Writing a bill's rules by hand (provider none) |
| [docs/defaults-review.md](docs/defaults-review.md), [docs/glossary.md](docs/glossary.md) | Provisional defaults for review; terms |
| `sbom/` (`make sbom`, `make sbom-local`) | CycloneDX SBOMs (not committed). GitHub exports the current one (Insights, Dependency graph, Export SBOM); `make sbom-local` builds one offline after `make setup`; `make release` ships the offline ones in the release folder |
| [docs/MODEL_AND_ASSUMPTIONS.md](docs/MODEL_AND_ASSUMPTIONS.md), [docs/demo/DEMO-SCRIPT.md](docs/demo/DEMO-SCRIPT.md) | The repository's page for the Model and Assumptions Overview, and the demo script. The submitted Model & Assumptions Overview (PDF), the Policy Scenario Comparison, the slide deck and the demo video are sent with the competition submission and are not files of this repository; where the page and the submitted PDF differ, the PDF is the later text |

## Publishing the judged site

The judged site is static and read-only (06-DESIGN D-4.12). It shows each project's published run only.

1. Make a run, for example `uv run b2p run simulate --counties 11 --out workspace/runs/cli`. In the workbench, a project's runs are made by the API.
2. Mark one run as a bill's published run:
   - CLI: `uv run b2p publish-run <run folder> --workspace workspace --title "<bill title>"`. This makes a new project. Use `--project <id>` to use an existing one. The run is checked as publish checks it. The run and its beta sweep folder are copied into `workspace/projects/<id>/runs/`, and `published_run_id` is set in `project.json`.
   - API: `POST /api/projects/{project_id}/runs/{run_id}/publish`. The project's previous published run is unpublished.
3. Write the site: `make publish` (`PUBLISH_WORKSPACE`, `PUBLISH_OUT`, `PUBLISH_CONFIG`, `PUBLISH_ALLOW_SYNTHETIC`).
   - While `k` in `assumptions/publish.yaml` is null, it writes every page without the 1 km grid, and `publish.json` says `"grid": "not published: small-cell limit not set"`. k is the minimum number of residential parcels a published 1 km grid cell must hold; smaller cells are suppressed (11-ARCHITECTURE ARCH-19, 06-DESIGN D-2.3). No official source gives it: the grid needs k from the team lead with counsel. A deployer never picks k. A k below 2 is refused. A test-only k through `PUBLISH_CONFIG` checks the pipeline and is never used for a public site.
   - It refuses a synthetic run, and writes nothing, unless `PUBLISH_ALLOW_SYNTHETIC=1` (CLI `--allow-synthetic`). A run is real only when its store was built from a `data.lock` (its manifest names the lock sha); every other run, the synthetic sample included, is synthetic. `publish.json`, `source.json` and `run.json` state each run's `data_kind`, and the static site shows "Synthetic data, not real." on every page when a run is not stated as real. The judged site publishes real runs only.
4. Build the pages with `pnpm -C app build:static` and put the `make publish` output under `app/dist-static/data/`. The static pages read only those files, and check each against the sha256 that `publish.json` lists.

## API

The API (Session 08) is a FastAPI server over the engine, bound to 127.0.0.1 by default (`B2P_API_HOST`; a non-loopback bind is refused unless login, TLS and a public origin are set, docs/DEPLOY.md), with one job worker that runs compiles and simulation runs one at a time.

- Start: `make api`. With no `B2P_WORKSPACE` it serves the synthetic sample in `workspace/sample` (its own data, layers, projects and jobs folders), seeded on first start with one project, "Benchmarks (synthetic sample, illustrative)", one committed rules version and one run of the five benchmarks. Everything it serves is labeled "synthetic sample (illustrative)"; none of it is real data. `make api-sample` rebuilds the seed only when it is missing, and `uv run python -m b2p_api.app seed-sample --force` rebuilds it from scratch.
- Real workspace: set `B2P_WORKSPACE` to a folder under the repo, for example `<repo>/workspace/alachua`, and the server serves it as is, with data from `B2P_DATA_DIR` or `<repo>/data`, labeled "Alachua sample". A workspace outside the repo and the data folder works for the API, but `b2p reproduce` cannot re-check its runs. One server per workspace: a second one is refused with "Another API server is already using this workspace.", and a second `make api` stops with "port 8000 is in use".
- Model settings: compiles of a new bill use UF NaviGator through `B2P_LLM_BASE_URL`, `B2P_LLM_API_KEY` and `B2P_LLM_MODEL`, read from `<repo>/.env` (or the absolute path in `B2P_API_ENV_FILE`). Without them only the fixture bills compile, with the fake provider. The key never appears in logs, responses or files the API writes.
- Uploads: a bill (PDF or plain text, upload or paste) may be at most 50 MB; anything larger is refused with HTTP 413. The engine's own bill limit is 50 MB too, so the CLI takes the same size.
- Browsers: CORS allows only `http://localhost:5173` unless `B2P_API_ORIGINS` (a comma list, no `*`) says otherwise. Writes need an allowed `Origin` or the header `X-B2P-Client: app`, and only the hosts `127.0.0.1` and `localhost` are answered.
- Data rule: the API never downloads in tests or in the sample. Layer refresh accepts only the counties in `B2P_API_COUNTIES` (default 11, Alachua) and refuses statewide.
- Checker walkthrough: start the server with `env -u B2P_LLM_BASE_URL -u B2P_LLM_API_KEY -u B2P_LLM_MODEL -u B2P_DATA_DIR -u B2P_LAYERS_DIR -u B2P_WORKSPACE B2P_API_ENV_FILE=/nonexistent make api`, then run `bash api/tests/walkthrough.sh`.
- Types: `app/src/api/types.ts` is generated by `make types`; Sessions 10 to 12 import it.

## Disclosure of AI and external services

The full disclosures, in the challenge template's format, are in [docs/DISCLOSURES.md](docs/DISCLOSURES.md).


- Provider choice (Amendment A1-2): the person running a compile chooses where the model call goes: UF NaviGator (the team's own default), Anthropic Claude, an OpenAI-compatible host on the allowlist (`engine/b2p/compiler/llm_hosts.yaml`, only the team lead adds a host), a local loopback model (only with `B2P_LOCAL_MODE=1`), or none. The compiler refuses any other base URL. With none, no model is called and no key is read; write the rules by hand (`docs/hand-written-rules.md`).
- Key handling: the CLI (`b2p compile --provider anthropic|openai-compatible|local`) reads your key only from the `B2P_USER_LLM_KEY` environment variable or, with `--key-prompt`, from a hidden prompt; it never reads a key from `.env` or any file for these providers, and never stores, prints or logs it. The API takes the key per request in the `X-B2P-LLM-Key` header and holds it in memory only for that job. The NaviGator path keeps the team's own `B2P_LLM_BASE_URL`, `B2P_LLM_API_KEY` and `B2P_LLM_MODEL` (real values in `.env`, never committed; `.env.example` lists the names only).
- Model hosts a call may reach (terms pages opened by the session lead on 2026-11-14):

| Host | Label | Request shape | Terms | Opened |
| --- | --- | --- | --- | --- |
| `api.ai.it.ufl.edu` | UF NaviGator (default) | openai_chat | UF Policy 12-002 Acceptable Use https://policy.ufl.edu/policy/acceptable-use-policy/ and UF Policy 1-006 Responsible Use of AI https://policy.ufl.edu/?p=11289; standalone NaviGator API terms: NOT FOUND | 2026-11-14 |
| `api.anthropic.com` | Anthropic Claude | anthropic_messages | Commercial Terms of Service https://www.anthropic.com/legal/commercial-terms (effective 2025-06-17) | 2026-11-14 |
| `api.openai.com` | OpenAI | openai_chat | OpenAI Services Agreement https://openai.com/policies/services-agreement/ (updated 2025-12-01, effective 2026-01-01) | 2026-11-14 |
| `api.groq.com` | Groq | openai_chat | Terms of service: NOT FOUND (not yet checked); API docs read for the base url: https://console.groq.com/docs/openai | 2026-11-29 |
| `openrouter.ai` | OpenRouter | openai_chat | Terms of service: NOT FOUND (not yet checked); API docs read for the base url: https://openrouter.ai/docs/quickstart | 2026-11-29 |
| `generativelanguage.googleapis.com` | Google Gemini | openai_chat | Terms of service: NOT FOUND (not yet checked); API docs read for the base url: https://ai.google.dev/gemini-api/docs/openai | 2026-11-29 |
| `api.mistral.ai` | Mistral AI | openai_chat | Terms of service: NOT FOUND (not yet checked); API docs read for the base url: https://docs.mistral.ai/api/endpoint/models | 2026-11-29 |
| `api.together.ai` | Together AI | openai_chat | Terms of service: NOT FOUND (not yet checked); API docs read for the base url: https://docs.together.ai/docs/openai-api-compatibility | 2026-11-29 |
| `api.cerebras.ai` | Cerebras | openai_chat | Terms of service: NOT FOUND (not yet checked); API docs read for the base url: https://inference-docs.cerebras.ai/resources/openai | 2026-11-29 |
| `api.fireworks.ai` | Fireworks AI | openai_chat | Terms of service: NOT FOUND (not yet checked); API docs read for the base url: https://docs.fireworks.ai/tools-sdks/openai-compatibility | 2026-11-29 |
| local loopback model (local mode only) | local model | openai_chat | none; runs on your own machine | 2026-11-14 |
| provider none | no model | none | no external call | 2026-11-14 |

- The recorded model: the committed recordings and `evidence/compiler-accuracy.json` come from `gemma-4-31b-it` on UF NaviGator, which the UF NaviGator models page (https://docs.ai.it.ufl.edu/docs/navigator_models/) lists as a LOCAL model deployed on HiPerGator, UF's supercomputer. A compiler test score is shown only for that host and model; any other model prints "not measured for this model".
- Role of the model: it only proposes rules together with verbatim quotes from the bill, and a human approves each rule. The model never computes a number or a result.
- Tests: tests use a fake provider replaying recorded UF NaviGator answers (plus 4 hand-planted test answers), so they need no key and make no network calls to a model.
- External services: GitHub Actions, Dependabot, CodeQL, the model hosts in the table above (only the one you choose is called), and the public data sources that `b2p data fetch` (`make fetch-sample`, `make fetch`) downloads from their own URLs (listed in `NOTICE` and `docs/data.md`).
- Fonts: Inter (variable) and JetBrains Mono are bundled with the app through the @fontsource packages (OFL-1.1), so no Google Fonts call or other font request is made at runtime.
- AI coding assistants: OpenAI Codex, Cline (with OmniRoute and UF NaviGator models, and with Claude through the Anthropic API) and Claude Code wrote code in this repository, under human review. The per-session build log was removed before the repository went public and stays in git history (`git show 65b90645:docs/reports/v2/STATUS.md`); `docs/DISCLOSURES.md` lists each tool with its terms.

## Security

Report a vulnerability privately as [SECURITY.md](SECURITY.md) says.


- The repository is public. GitHub secret scanning, push protection, private vulnerability reporting, Dependabot alerts and CodeQL are on.
- Open CodeQL and Dependabot findings are listed, each with its justification, in [docs/DISCLOSURES.md](docs/DISCLOSURES.md) (Security Alerts: Status and Justification).
- A pre-commit hook in `.githooks/` refuses staged private paths and data files and runs gitleaks on staged changes. Enable it with `git config core.hooksPath .githooks`.
- CodeQL runs as a GitHub workflow, and `make public-gates` is the command that turned on secret scanning, push protection and private vulnerability reporting.

## License

Apache-2.0, see `LICENSE`. We chose it because the challenge recommends it and because its express patent grant protects agencies and firms that later adopt or build on the tool; MIT and BSD lack that grant, and copyleft licences are not allowed for submissions. Data keep their own terms (`NOTICE`, `docs/DATA_PROVENANCE.md`), and every dependency licence is in the SBOM (`docs/DISCLOSURES.md`).
