<!-- Explains what Bill2Parcel is, how to start it, and how it uses AI and outside services. -->
<!-- Session 00 made this file. It holds no product logic. -->

# Bill2Parcel

<!-- make docs: scope begin (generated from code by tools/make_docs.py; run make docs, do not edit) -->
Bill2Parcel is an open-source tool that turns a state housing bill into development rules, each tied to a verbatim quote and clause of the bill, and tests those rules on Florida parcels. A person approves every rule before it is used.

Scope today:

- Alachua first; statewide run pending. Real data covers county FIPS 12001 (from data.lock); the statewide run waits for the team lead's written approval.
- Results by county and place on the public pages; parcel view in the local workbench only, until counsel answers on republishing per-parcel values (AMENDMENT-A1 A1-d).
- Intended users: legislative and housing-finance staff; also local planning staff, to see how a state bill changes their jurisdiction's lots and to write a local ordinance's rules by hand (AMENDMENT-A2 A2-6).
- Non-uses: not a permitting, zoning-verification, plan-review or legal-conflict tool. Local values outside opened codes are PROXY.
- Docs from code: `make docs` writes the generated parts of `docs/method.md`, this scope block and `docs/method/ADDING-A-METHOD.md`; `make lint` fails when they are stale.
- `make figma-diff` is a maintainer check: it needs the private design pack (`docs/design/figma-v2/`) and skips with a notice in the public repo.
<!-- make docs: scope end -->

## Quick start

```sh
make setup   # installs Python and Node dependencies and the Chromium browser for tests
make test    # runs the engine, api, app and end-to-end tests
```

## Make targets

| Target | What it does |
| --- | --- |
| `make setup` | Checks Node 22, installs dependencies and Playwright Chromium. If the shell's node is older than 22.22.2, make uses the newest Node 22 installed with nvm by itself (no `nvm use 22` needed, the nvm default is left alone) |
| `make test` | Runs all smoke tests |
| `make guard` | Fails if a forbidden path (private plans, secrets, data files) is tracked |
| `make public-gates` | Turns on GitHub secret scanning and push protection after the repository is made public |
| `make api` | Serves the API on 127.0.0.1:8000; without `B2P_WORKSPACE` it first seeds the synthetic sample when `workspace/sample/projects` is absent |
| `make api-sample` | Builds the synthetic sample workspace in `workspace/sample` (refused when `B2P_WORKSPACE` or `B2P_DATA_DIR` is set) |
| `make types` | Regenerates `app/src/api/types.ts` from the API schema; `make lint` fails when the committed file is stale |
| `make docs` | Writes the parts of `docs/method.md`, this README and `docs/method/ADDING-A-METHOD.md` that come from code (after the methods registry gate) and `app/src/content/model-sources.ts`; `make lint` fails when they are stale |
| `make release` | Builds the release folder in `OUT` (default `workspace/release`, which must not exist): `data.lock`, `NOTICE`, `release.json`, `SHA256SUMS` and one tar per shippable source and county. Nothing is uploaded; counsel-held, fetch-only, public-record and lock-only rows never ship |
| `make publish` | Writes the static judged site to `PUBLISH_OUT` (default `publish`) from `PUBLISH_WORKSPACE` (default `workspace`): each project's published run, `bills.json` and `publish.json`; refused while `k` is null in `assumptions/publish.yaml` |

## Publishing the judged site

The judged site is static and read-only (06-DESIGN D-4.12). It shows each project's published run only.

1. Make a run, for example `uv run b2p run simulate --counties 11 --out workspace/runs/cli`. In the workbench, a project's runs are made by the API.
2. Mark one run as a bill's published run:
   - CLI: `uv run b2p publish-run <run folder> --workspace workspace --title "<bill title>"`. This makes a new project. Use `--project <id>` to use an existing one. The run is checked as publish checks it. The run and its beta sweep folder are copied into `workspace/projects/<id>/runs/`, and `published_run_id` is set in `project.json`.
   - API: `POST /api/projects/{project_id}/runs/{run_id}/publish`. The project's previous published run is unpublished.
3. Write the site: `make publish` (`PUBLISH_WORKSPACE`, `PUBLISH_OUT`, `PUBLISH_CONFIG`). It refuses, and writes nothing, while `k` in `assumptions/publish.yaml` is null. The team lead sets k with counsel. Tests use a test-only k through `PUBLISH_CONFIG`.
4. Build the pages with `pnpm -C app build:static` and put the `make publish` output under `app/dist-static/data/`. The static pages read only those files, and check each against the sha256 that `publish.json` lists.

## API

The API (Session 08) is a FastAPI server over the engine, bound to 127.0.0.1 only, with one job worker that runs compiles and simulation runs one at a time.

- Start: `make api`. With no `B2P_WORKSPACE` it serves the synthetic sample in `workspace/sample` (its own data, layers, projects and jobs folders), seeded on first start with one project, "Benchmarks (synthetic sample, illustrative)", one committed rules version and one run of the five benchmarks. Everything it serves is labeled "synthetic sample (illustrative)"; none of it is real data. `make api-sample` rebuilds the seed only when it is missing, and `uv run python -m b2p_api.app seed-sample --force` rebuilds it from scratch.
- Real workspace: set `B2P_WORKSPACE` to a folder under the repo, for example `<repo>/workspace/alachua`, and the server serves it as is, with data from `B2P_DATA_DIR` or `<repo>/data`, labeled "Alachua sample". A workspace outside the repo and the data folder works for the API, but `b2p reproduce` cannot re-check its runs. One server per workspace: a second one is refused with "Another API server is already using this workspace.", and a second `make api` stops with "port 8000 is in use".
- Model settings: compiles of a new bill use UF NaviGator through `B2P_LLM_BASE_URL`, `B2P_LLM_API_KEY` and `B2P_LLM_MODEL`, read from `<repo>/.env` (or the absolute path in `B2P_API_ENV_FILE`). Without them only the fixture bills compile, with the fake provider. The key never appears in logs, responses or files the API writes.
- Uploads: a bill (PDF or plain text, upload or paste) may be at most 50 MB; anything larger is refused with HTTP 413. The engine's own bill limit is 50 MB too, so the CLI takes the same size.
- Browsers: CORS allows only `http://localhost:5173` unless `B2P_API_ORIGINS` (a comma list, no `*`) says otherwise. Writes need an allowed `Origin` or the header `X-B2P-Client: app`, and only the hosts `127.0.0.1` and `localhost` are answered.
- Data rule: the API never downloads in tests or in the sample. Layer refresh accepts only the counties in `B2P_API_COUNTIES` (default 11, Alachua) and refuses statewide.
- Checker walkthrough: start the server with `env -u B2P_LLM_BASE_URL -u B2P_LLM_API_KEY -u B2P_LLM_MODEL -u B2P_DATA_DIR -u B2P_LAYERS_DIR -u B2P_WORKSPACE B2P_API_ENV_FILE=/nonexistent make api`, then run `bash api/tests/walkthrough.sh`.
- Types: `app/src/api/types.ts` is generated by `make types`; Sessions 10 to 12 import it.

## Disclosure of AI and external services

- Provider choice (Amendment A1-2): the person running a compile chooses where the model call goes: UF NaviGator (the team's own default), Anthropic Claude, an OpenAI-compatible host on the allowlist (`engine/b2p/compiler/llm_hosts.yaml`, only the team lead adds a host), a local loopback model (only with `B2P_LOCAL_MODE=1`), or none. The compiler refuses any other base URL. With none, no model is called and no key is read; write the rules by hand (`docs/hand-written-rules.md`).
- Key handling: the CLI (`b2p compile --provider anthropic|openai-compatible|local`) reads your key only from the `B2P_USER_LLM_KEY` environment variable or, with `--key-prompt`, from a hidden prompt; it never reads a key from `.env` or any file for these providers, and never stores, prints or logs it. The API takes the key per request in the `X-B2P-LLM-Key` header and holds it in memory only for that job. The NaviGator path keeps the team's own `B2P_LLM_BASE_URL`, `B2P_LLM_API_KEY` and `B2P_LLM_MODEL` (real values in `.env`, never committed; `.env.example` lists the names only).
- Model hosts a call may reach (terms pages opened by the session lead on 2026-11-14):

| Host | Label | Request shape | Terms | Opened |
| --- | --- | --- | --- | --- |
| `api.ai.it.ufl.edu` | UF NaviGator (default) | openai_chat | UF Policy 12-002 Acceptable Use https://policy.ufl.edu/policy/acceptable-use-policy/ and UF Policy 1-006 Responsible Use of AI https://policy.ufl.edu/?p=11289; standalone NaviGator API terms: NOT FOUND | 2026-11-14 |
| `api.anthropic.com` | Anthropic Claude | anthropic_messages | Commercial Terms of Service https://www.anthropic.com/legal/commercial-terms (effective 2025-06-17) | 2026-11-14 |
| `api.openai.com` | OpenAI | openai_chat | OpenAI Services Agreement https://openai.com/policies/services-agreement/ (updated 2025-12-01, effective 2026-01-01) | 2026-11-14 |
| local loopback model (local mode only) | local model | openai_chat | none; runs on your own machine | 2026-11-14 |
| provider none | no model | none | no external call | 2026-11-14 |

- The recorded model: the committed recordings and `evidence/compiler-accuracy.json` come from `gemma-4-31b-it` on UF NaviGator, which the UF NaviGator models page (https://docs.ai.it.ufl.edu/docs/navigator_models/) lists as a LOCAL model deployed on HiPerGator, UF's supercomputer. A compiler test score is shown only for that host and model; any other model prints "not measured for this model".
- Role of the model: it only proposes rules together with verbatim quotes from the bill, and a human approves each rule. The model never computes a number or a result.
- Tests: tests use a fake provider replaying recorded UF NaviGator answers (plus 4 hand-planted test answers), so they need no key and make no network calls to a model.
- External services: GitHub Actions, Dependabot, CodeQL once the repository is public, the model hosts in the table above (only the one you choose is called), and the public data sources that `b2p data fetch` (`make fetch-sample`, `make fetch`) downloads from their own URLs (listed in `NOTICE` and `docs/data.md`).
- Fonts: Albert Sans and JetBrains Mono are bundled with the app through the @fontsource packages, so no Google Fonts call or other font request is made at runtime.
- AI coding assistants: Claude Code was used to write code in this repository, under human review.

## Security

- The repository is private for now.
- A pre-commit hook in `.githooks/` refuses staged private paths and data files and runs gitleaks on staged changes. Enable it with `git config core.hooksPath .githooks`.
- When the repository becomes public, CodeQL runs in CI, and `make public-gates` turns on GitHub secret scanning and push protection.

## License

Apache-2.0, see `LICENSE`.
