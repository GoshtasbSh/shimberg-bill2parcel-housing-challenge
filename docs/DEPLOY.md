# Deploying Bill2Parcel

This file says how to put Bill2Parcel online: the static judged site on any static host, and the API with the workbench on one Linux or macOS host, then the checks to run after. Session V23 wrote it on 2026-11-22 from a fresh clone of main d557aac, doing every step on macOS 15 (Apple silicon), and checked the static site again after rebasing on main 9bd3ace (static data reader merged). No secret, key or account is in this file; variables are named without values.

## 0. Before you start

You need:
- Node 22.22.2 or newer (`.nvmrc` says 22; `NODE_MIN` in the `Makefile` checks the minimum).
- pnpm 10.34.6. Run `corepack enable` under Node 22; `packageManager` in `app/package.json` pins it.
- uv. It installs Python 3.12 itself.
- `git`.
- Optional:
  - gitleaks, for the pre-commit hook.
  - poppler (`pdftoppm`) and tesseract, to OCR scanned bills; the OCR tests skip without them.

Then, from a clean checkout of the public repository (the URL the Reproduce page shows, `app/src/content/reproduce.ts` `REPO_URL`):

```sh
git clone https://github.com/GoshtasbSh/shimberg-bill2parcel-housing-challenge
cd shimberg-bill2parcel-housing-challenge
make setup   # uv sync, pnpm install --frozen-lockfile, Playwright Chromium
make test    # engine, api, app and end-to-end tests
```

| Step | macOS, warm caches (measured 2026-11-22) | Note |
| --- | --- | --- |
| `git clone` | 1.6 s, 112 MB | |
| `make setup` | 6.5 s | A first run on a new machine downloads the Python wheels, the npm packages and Chromium (about 150 MB, `estimate`). |
| `make test` | 1,894 s (31.6 min) | section 4 |

On Linux:
- `make setup` installs Chromium but not its system libraries. Only CI adds `--with-deps` (`PW_DEPS` in the `Makefile`). On a new Linux host, run `pnpm -C app exec playwright install --with-deps chromium` once (it uses sudo), or run `CI=1 make setup`.
- CI itself runs `make setup test lint` on ubuntu-latest with Node 22 and uv 0.12.23 (`.github/workflows/ci.yml`).

## 1. The static judged site

The judged site is the app's public pages built with no workbench and no API calls (ARCH-18, D-4.12): `vite build --mode static` drops the workbench routes, and a test checks that the build makes no `/api/` request (`app/src/static-build.test.ts`).

Build it:

```sh
pnpm -C app build:static        # writes app/dist-static/
```

- Measured: 4.0 s on the first build, under 1 s warm; 83 files, 1.4 MB (1,384 to 1,388 KB by `du -sk`, on main fda7f3c) (the largest JS file, `shared-*.js`, is 265 KB, 84 KB gzip).
- The static build reads no fixture: `app/src/data/staticSource.ts` loads `data/publish.json` under the site's base, then only the run files it lists, and checks each file against its sha256 before use. With no `data/` folder the site is empty.
- Upload the whole `app/dist-static/` folder after adding the publish output as `app/dist-static/data/` (section 1.2): `index.html`, `assets/` and `data/`.

### 1.1 Hosting and the base path

The site is a single-page app with real paths (for example `/fl/hb/r/rules`). The host must answer every unknown path with `index.html`:

| Host | Base path | Fallback to index.html |
| --- | --- | --- |
| Netlify, Cloudflare Pages, any host at a domain root | default `/` | Netlify: a `_redirects` file in the upload holding `/* /index.html 200`. Cloudflare Pages does it by default. |
| GitHub Pages project site (`https://<user>.github.io/<repo>/`) | build with the repository name as base: `pnpm -C app build:static --base /<repo>/` (no `--` before `--base`: with pnpm 10 it is passed to Vite as is and the build silently uses `/`) | copy `index.html` to `404.html` in the upload |
| GitHub Pages user site or a custom domain | default `/` | copy `index.html` to `404.html` |
| nginx or Caddy | the path you serve it under | nginx: `try_files $uri /index.html;`. Caddy: `try_files {path} /index.html` |

A `--base /<path>/` build puts assets, the font preload, router links, navigation links and the page links under that path, and reads `data/` under it. This was checked on a `--base /bill2parcel/` build holding a published synthetic run, with `vite preview` and headless Chromium: eight public routes (home, results, rules, compare, note, reproduce, why, how it works), loaded directly as deep links, with no link outside the base, no 4xx response and no `/api/` request.

### 1.2 The publish folder (run results for the site)

`make publish` writes the published runs of a workspace as files the static site reads:

```sh
make publish PUBLISH_WORKSPACE=<workspace> PUBLISH_OUT=<folder>
# a synthetic test site only, never the judged site:
make publish PUBLISH_WORKSPACE=<workspace> PUBLISH_OUT=<folder> PUBLISH_CONFIG=<test k file> PUBLISH_ALLOW_SYNTHETIC=1
```

The output:
- `bills.json` and `publish.json` at the top, plus `runs/<run_id>/` holding `run.json`, `source.json` and the run's own files such as `rules.json` (`engine/b2p/publish.py`, the `*_FILE` names).
- Measured on the synthetic sample: `b2p publish-run` 2.6 s, `make publish` 1.7 s; 5 files, 48 KB.
- `publish.json` names each run with its sha, so the site checks every file it loads.

Three conditions:
- **The 1 km grid needs k, and k is not yours to set.** While `k` is null in `assumptions/publish.yaml`, `make publish` writes every page of each run without the 1 km grid: `publish.json` says `"k": null` and `"grid": "not published: small-cell limit not set"`, no grid file is written, and the command prints that the grid is not published. A k below 2 is refused. k is the minimum number of residential parcels a published 1 km grid cell must hold; smaller cells are suppressed (ARCH-19, D-2.3). No official source gives it: the grid needs k from the team lead with counsel. Never pick k yourself. A test k through `PUBLISH_CONFIG` checks the pipeline only and is never used for a public site.
- **Only real runs go on the judged site.** A run is real only when its store was built from a `data.lock` (the manifest names the lock sha). `make publish` refuses any other run, the synthetic sample included, unless `PUBLISH_ALLOW_SYNTHETIC=1` (CLI `--allow-synthetic`). `publish.json`, `source.json` and `run.json` state each run's `data_kind`, and a site holding a run not stated as real shows "Synthetic data, not real." first on every page.
- **Mark a run published first.** CLI: `uv run b2p publish-run <run folder> --workspace <workspace> --title "<bill title>"`. API: `POST /api/projects/{id}/runs/{run_id}/publish`. Only marked runs are written. With none marked, `publish.json` lists no runs.

Copy the publish folder into the static build as `data/`: `cp -R <folder> app/dist-static/data` (README, "Publishing the judged site"). A rebuild empties `app/dist-static/`, so copy again after each build.

### 1.3 Check a run before you publish it

Reproduce the run you publish; `b2p reproduce` re-hashes its inputs and compares its outputs (Makefile `reproduce`, `reproduce-sample`).

```sh
make reproduce-sample            # no data: a synthetic store in a temporary folder, run, calibrate, reproduce
make reproduce RUN=<run id or run folder>   # a run under workspace/runs, or a run folder; without RUN, the newest run
```

On a match it prints:
- `data.lock <sha> verified` (a real run only; the synthetic sample has no data.lock, so the line is absent);
- `<n> simulated futures, seed <s>`;
- `outputs match published run_hash <hash>`;
- `reproduce: run <id> matches (<k> output hashes compared)`.

Measured 2026-11-22 on this Mac: `make reproduce-sample` 33.5 s wall (not judged), last lines `1,000 simulated futures, seed 42`, `outputs match published run_hash 99bf5516...`, `reproduce: run 99bf5516... matches (20 output hashes compared)`. A real run needs its run folder and the Alachua data it read; a layer from a live web service can change upstream, and then reproduce refuses and names each changed input. Reproduce checks one run; it is not a claim that one command reproduces every number on the site.

### 1.4 Release the judged site from a real run

The team lead runs these steps from `main`, on the real Alachua store (`B2P_DATA_DIR`, built from `data.lock`). They publish a real run, so no flag is needed and the site shows no synthetic label. Times are from a dry run of `main` 2595fe2 on 2026-11-22 on this Mac with a scratch copy of the store (not judged).

1. Make the run (25.3 s). `--out` may be relative or absolute; a path with a `..` part, a symbolic link or a file in its place is refused (`runs._check_out`). `FITTED` is the sha in `validation/fitted/12001-<sha>.json` (Makefile `run2`).

   ```sh
   uv run b2p run simulate --counties 11 --scenarios livelocal-sb1730-2025 \
     --assumptions assumptions/fl-2026q3-v2.yaml --fitted 12001=<FITTED> \
     --out "$PWD/workspace/runs/sb1730"
   ```

   The run's `manifest.json` must name `lock_sha` (the sha256 of `data.lock`) and `git_dirty: false`.
2. Run its beta sweep (24.1 s). `publish-run` refuses a 2.x run without one.

   ```sh
   uv run b2p run sweep <run folder>
   ```
3. Reproduce it (24.5 s). **It must print `reproduce: run <id> matches (<k> output hashes compared)`; do not publish until it does.** On the dry run it printed `data.lock <sha> verified`, `1,024 simulated futures, seed 42`, `outputs match published run_hash <hash>` and `reproduce: run <id> matches (16 output hashes compared)`.

   ```sh
   make reproduce RUN=<run folder>
   ```
4. Mark it the bill's published run (4.1 s). The title is the team lead's wording.

   ```sh
   uv run b2p publish-run <run folder> --workspace workspace --title "<bill title>"
   ```
5. Write the site (4.0 s), with no `PUBLISH_CONFIG` and no `PUBLISH_ALLOW_SYNTHETIC`. While k is null it prints `publish: 1 published runs, k null (grid not published: small-cell limit not set), to <folder>`.

   ```sh
   make publish
   ```

   Check: `publish.json` lists the run with `"data_kind": "real"`; its `source.json` and `run.json` say `real` too; no grid file. The dry run wrote 8 files, 87,883 B (`ledger.json` included), every sha matching `publish.json`.
6. Build the pages and add the data. Add `--base /<path>/` (no `--`) when the site is not at the host root.

   ```sh
   pnpm -C app build:static
   cp -R publish app/dist-static/data
   ```

   The dry run: `build:static` 4.3 s; `app/dist-static/` with the data is 93 files, 1.5 MB; first-route JS 90,942 B gzip.
7. Test that exact site, then host `app/dist-static/`. On the dry run: 31 passed, 3 skipped, no synthetic label on any page.

   ```sh
   B2P_STATIC_SITE="$PWD/publish" pnpm -C app e2e:static
   ```

## 2. The API and the workbench on one host

The workbench is the full app: the public pages plus the bill review, run and parcel screens. It talks to the FastAPI server under `/api`. Run both on one host, behind one origin.

### 2.1 Processes and ports

| Process | Command | Listens on |
| --- | --- | --- |
| API | `make api API_PORT=<port>` | `127.0.0.1:<port>` (default 8000). The bind host is `B2P_API_HOST`. |
| App (workbench build) | `pnpm -C app build`, then serve `app/dist/` | any static server, or `B2P_E2E_API_PORT=<api port> pnpm -C app preview --host 127.0.0.1 --port <port>`, which also proxies `/api` |

Keep both on loopback and put one reverse proxy in front: it serves `app/dist/` and passes `/api/` to the API.

```nginx
location /api/ { proxy_pass http://127.0.0.1:8000; proxy_set_header Host $host; }
location /     { root /srv/bill2parcel/app/dist; try_files $uri /index.html; }
```

### 2.2 Settings (environment variables; set values on the host, never in the repo)

| Variable | What it does | Default |
| --- | --- | --- |
| `B2P_WORKSPACE` | The workspace folder the API serves. Unset means the synthetic sample in `workspace/sample`. | unset |
| `B2P_DATA_DIR`, `B2P_LAYERS_DIR` | Data and layer folders for a real workspace | `<repo>/data` and `<workspace>/layers` (the sample keeps its own) |
| `B2P_API_HOST` | Bind host. A non-loopback bind is refused unless login, TLS and the public origin are all set (`check_exposure` in `api/b2p_api/exposure.py`). | `127.0.0.1` |
| `B2P_API_TRUSTED_HOSTS` | Host names the API answers. List the public name exactly; no `*`. | `127.0.0.1,localhost` |
| `B2P_API_ORIGINS` | Browser origins allowed for CORS and by CrossSiteGuard; a comma list, no `*` | `http://localhost:5173` |
| `B2P_API_PUBLIC_ORIGIN` | The one `https://` origin, needed for a non-loopback bind | unset |
| `B2P_API_CREDENTIALS` | Path to the login file `{"users": {"<name>": "<argon2id hash>"}}`, outside the repo and readable only by its owner | unset |
| `B2P_API_TLS_CERT`, `B2P_API_TLS_KEY` | TLS files, for a non-loopback bind | unset |
| `B2P_API_COUNTIES` | Counties a layer refresh may fetch | `11` (Alachua) |
| `B2P_API_ENV_FILE` | Path of the model settings file | `<repo>/.env` |
| `B2P_LLM_BASE_URL`, `B2P_LLM_API_KEY`, `B2P_LLM_MODEL` | The team's UF NaviGator settings, read from that file only | unset (fixture bills only) |

- Make a login hash without writing the password anywhere: `uv run python -c "import getpass; from argon2 import PasswordHasher; print(PasswordHasher().hash(getpass.getpass()))"`. The API refuses a hash weaker than OWASP's argon2id minimum (`ARGON2_MIN_MEMORY_KIB` and `ARGON2_MIN_TIME` in `exposure.py`: m=19456 KiB, t=2).
- A user's own model key (Anthropic or another allowlisted host) is never set on the server. The browser sends it per request in the `X-B2P-LLM-Key` header, and the API holds it in memory for that job only. It never writes or logs it, and no child process gets it.

### 2.3 Proxy, login and CrossSiteGuard

- **A proxy needs the login file.** On an open loopback API (no `B2P_API_CREDENTIALS`), any request carrying a proxy header such as `X-Forwarded-For` is refused with `proxied_without_login`, so a proxy cannot expose an open API by mistake. With the credential file set, a proxied request works after login.
- **The proxy must use TLS.** The session cookie is `HttpOnly; Secure; SameSite=Strict`, so it is sent only over https.
- **CrossSiteGuard.** A write needs an allowed Origin or the header `X-B2P-Client: app`, which the app sends. Since V32 F10, any request a browser marks `Sec-Fetch-Site: cross-site` is also refused unless its Origin is in `B2P_API_ORIGINS`. Serving the app and `/api` from one origin needs no setting. If the app is served from another origin, list that origin in `B2P_API_ORIGINS`.
- **The login page.** With `B2P_API_CREDENTIALS` set, a refused workbench page says "Log in to use this workbench." and links to `/workbench?login`. The page posts the user name and password to `POST /api/login` and then returns to the page that was refused; it follows only a `/workbench` path on the same site (`app/src/workbench/login.ts` `safeReturn`). A wrong login shows one message for every case. The password is read from the field once and cleared; the page stores nothing in the browser; the only thing kept is the API's HttpOnly session cookie. "Log out" on the same page calls `POST /api/logout`.
- **Login rate limit.** At most `B2P_API_LOGIN_PER_MIN` login attempts per minute (default 5, an `estimate`), counted per client address; over it the API answers 429 with Retry-After and the page shows that reason. There is no per-account lockout. Behind a reverse proxy every request comes from the proxy's address, so the limit counts all users together: one client can use up the minute for everyone.
- **Checked:** `pnpm -C app e2e:login` (`app/playwright.login.config.ts`) runs the login against the real API with a test-only credential file in a temp folder, at 1440 and 390 px with axe.

### 2.4 Docker

Docker is installed on the build Mac but its daemon was not running on 2026-11-22, so no image was built or tested. No Dockerfile ships.

## 3. Smoke checks after a deploy

Static site:
- [ ] `https://<site>/` loads, and the browser console shows no 404 for `assets/` or `data/`.
- [ ] `https://<site>/data/publish.json` answers 200 and lists the runs you published.
- [ ] A deep link (for example `/<base>/fl/hb/r/rules`) loads directly, not as the host's 404 page.
- [ ] Every navigation link stays under the base path.
- [ ] No request goes to `/api/` (the browser network panel is empty for it).
- [ ] Each results page names its run (run hash, seed, engine version) and shows "Baseline: backtest held for the sealed statewide read" until the backtest has run (team lead 2026-11-22).
- [ ] No page shows "Synthetic data, not real." on the judged site; if one does, a synthetic run was published (`publish.json` `data_kind`).

API and workbench:
- [ ] `GET /api/health` answers 200 with `{"status":"ok","label":...}`, and the label is the expected workspace ("synthetic sample (illustrative)" or "Alachua sample").
- [ ] `GET /api/projects` without login answers 401 when `B2P_API_CREDENTIALS` is set, and 200 on loopback without it.
- [ ] `/workbench` without a session shows "Log in to use this workbench." and a Log in link; logging in on `/workbench?login` returns to the workbench and lists the projects.
- [ ] Login answers 204 and sets `b2p_session`. Over https, the cookie is then sent.
- [ ] A request with `Sec-Fetch-Site: cross-site` and no allowed Origin answers 403 `cross_site`.
- [ ] A request with `Host: other.example` answers 400 `bad_host`.
- [ ] The workbench lists the projects, and a run's results open.
- [ ] No key appears in the API log (`grep -i key` on the log shows only variable names).

## 4. Fresh-clone walk (2026-11-22, macOS)

To repeat the judge's path in one command: `make judge-walk` (or `make judge-walk REF=<ref>`, `tools/judge_walk.sh`). It clones the ref into a new folder under `worktrees/`, runs `make setup` and `make reproduce-sample`, builds both app builds, serves a synthetic published site on a free 127.0.0.1 port, checks every public route (HTTP 200, one non-empty h1) and prints each step's time and PASS or FAIL. It uses no real data. The walk below was done by hand before it existed.

The walk:
- **Clone:** `git clone` of the local repository at main d557aac into a new folder, with no data folder copied. Branch v3/V23-deploy.
- **Setup:** `make setup`.
- **Sample:** `make api-sample`, with every model and data variable unset, as the README's checker line does. It took 89.4 s and wrote 2.6 MB.
- **API and workbench:** `make api API_PORT=8731`, then the workbench build on 4731 proxied to it. The sample project, its committed rules and its run were listed in the browser.
- **Tests:** `make test` at d557aac, on ports 4731 and 8731 (`B2P_E2E_PORT`, `B2P_E2E_API_PORT`) under the shared full-test lock: exit 0 in 1,894 s wall. Engine and API pytest: 7,585 passed, 21 skipped (1,410 s). App unit tests: 1,100 passed, 28 skipped (77 s). Playwright: 516 passed, 340 skipped (6.3 min). The skips are local-data and Linux-only tests that name their reason.
- **After the rebase on 9bd3ace:** the static site with a published run, as in section 1.1. Not judged: these are builder timings on one Mac.
