<!-- The challenge template's disclosures: AI coding tools, pretrained models, external services, dependency licences and copied code. -->
<!-- Session V34 drafted it for team lead review (TL-5, 2026-11-22); every value cites its source in this repo or reads NOT FOUND. -->

# Disclosures

AI-assisted development is welcome in the challenge (template docs/DISCLOSURES.md). This file lets reviewers check that Bill2Parcel's code, models, services and dependencies fit the challenge's open-source and downstream-use rules. Sources are repository files; a value not found in them reads NOT FOUND.

# AI-Assisted Code Generation

Several AI coding tools wrote code in this repository, all under human review; the team lead reviews, tests and answers for all submitted code. The build-session reports, `STATUS.md` and `CLAUDE.md` were taken out of the current tree on 2026-12-02, before the repository went public; they stay readable in the git history up to commit 65b90645 (for example `git show 65b90645:docs/reports/v2/STATUS.md`). `docs/reports/v2/STATUS.md` records the venue (tool) of each build session in its Decisions table (rows "<session> venue" and "Tool mix (correction)", 2026-11-10). Terms below are the pages already opened and cited in this repository; a tool whose terms page has not been opened reads NOT FOUND.

| Tool | Used for (STATUS.md) | Terms |
| --- | --- | --- |
| OpenAI Codex | builds most sessions and runs checkers and routine gates ("Tool mix (correction)", 2026-11-10); for example V16 ("v3-h", "V16 independent checks") and F4 ("F4 venue") | NOT FOUND (which Codex plan and terms page applies is not recorded). (not confirmed by the deadline) |
| Cline with OmniRoute and UF NaviGator models | additive work ("Tool mix (correction)"; the NAVIGATOR parts of the HYBRID venues, for example "V10 venue" and "V30 venue") | Cline terms: NOT FOUND. OmniRoute terms: NOT FOUND. UF NaviGator: UF Policy 12-002 Acceptable Use https://policy.ufl.edu/policy/acceptable-use-policy/ and UF Policy 1-006 Responsible Use of AI https://policy.ufl.edu/?p=11289 (opened 2026-11-14; standalone NaviGator API terms NOT FOUND) |
| Claude via the Anthropic API, in Cline | V05c and PA ("V05c venue", "PA venue": Cline with a Claude API key) | Anthropic Commercial Terms of Service https://www.anthropic.com/legal/commercial-terms (effective 2025-06-17; opened 2026-11-14) |
| Claude Code (Anthropic) | the lead and review sessions, the CLAUDE parts of the HYBRID venues ("V10 venue", "V30 venue"; each venue row: "Every gate stays Claude") and the short final reviews of critical engine and security sessions ("Tool mix (correction)") | NOT FOUND (which Claude Code plan and terms page applies is not recorded). (not confirmed by the deadline) |

- The language model in the product never computes a number: it only proposes rules with verbatim quotes from the bill, and a person approves each rule (README).

# Pretrained Models, Weights, and Embeddings

Bill2Parcel incorporates no model weights or embeddings. The rule compiler calls a hosted model only when the user chooses one; with provider `none` no model is called and rules are written by hand (`docs/hand-written-rules.md`).

| Model / asset | Source | License / terms | Restrictions |
| ------------- | ------ | --------------- | ------------ |
| `gemma-4-31b-it` on UF NaviGator (default; the committed recordings and `evidence/compiler-accuracy.json` come from it) | https://docs.ai.it.ufl.edu/docs/navigator_models/ (lists it as a LOCAL model deployed on HiPerGator; README, read 2026-11-14) | Gemma 4 model licence: NOT FOUND in the repository. Team note N8 (panel FULL-PROCESS-REPORT, G228) records that Google's Gemma page (https://ai.google.dev/gemma/docs/core, opened 2026-10-17) links "Gemma 4 license" to its Apache 2.0 page; not yet confirmed or quoted. Service terms: UF Policy 12-002 Acceptable Use https://policy.ufl.edu/policy/acceptable-use-policy/ and UF Policy 1-006 Responsible Use of AI https://policy.ufl.edu/?p=11289; standalone NaviGator API terms: NOT FOUND (README host table, opened 2026-11-14) | NOT FOUND (pending the licence quote). Access needs a UF NaviGator key (`B2P_LLM_API_KEY`) |
| Anthropic Claude models (user's choice, user's own key) | `api.anthropic.com` (`engine/b2p/compiler/llm_hosts.yaml`) | Commercial Terms of Service https://www.anthropic.com/legal/commercial-terms (effective 2025-06-17; README, opened 2026-11-14) | Paid API; the user supplies the key |
| OpenAI models (user's choice, user's own key) | `api.openai.com` (`engine/b2p/compiler/llm_hosts.yaml`) | OpenAI Services Agreement https://openai.com/policies/services-agreement/ (updated 2025-12-01, effective 2026-01-01; README, opened 2026-11-14) | Paid API; the user supplies the key |
| A local loopback model (local mode only, `B2P_LOCAL_MODE=1`) | the user's own machine | the terms of the model the user runs | none from Bill2Parcel |

The Gemma 4 licence and terms of use were not confirmed by the deadline (NOT FOUND).

# External APIs and Hosted Services

| Service | Needed for | Free? Could access lapse? | Terms |
| ------- | ---------- | ------------------------- | ----- |
| UF NaviGator (`api.ai.it.ufl.edu`) | compiling a new bill with the default model | Needs a UF account and NaviGator key, so access lapses for users outside UF. Free paths stay: provider `none` (hand-written rules) and a local model | see the model table |
| Anthropic API, OpenAI API | compiling with the user's own key, if chosen | paid, on the user's own account | see the model table |
| Public data sources (Census, FEMA, BTS, Federal Reserve, Florida DOR, FGIO, FDEP, OIR, Florida Housing, county and city open data, UF BEBR) | `b2p data fetch`, once per layer and refresh | public downloads, no account or key (OpenFEMA is a keyless public API); a publisher could move or retire a file; `data.lock` records the URL, date and sha256 of every fetched file | the licence text of each source is quoted verbatim in `NOTICE`; the per-dataset table is `docs/DATA_PROVENANCE.md` |
| GitHub Actions, Dependabot, CodeQL (CodeQL) | CI only, not needed to run the tool | free for public repositories | GitHub terms (not quoted here) |
| Photon geocoder (`photon.komoot.io`, run by komoot) | the parcel lookup's address box: suggestions for any US address while it is typed | free, no account or key; its terms ask for fair use, throttle extensive use and do not guarantee availability, so it could lapse; the box then suggests store parcels only | Photon "Terms of Use" on https://photon.komoot.io/ (read 2026-11-25); OpenStreetMap data under the ODbL (https://www.openstreetmap.org/copyright, read 2026-11-25) |

The parcel lookup's address box sends what is typed (three characters or more, not a parcel id) to photon.komoot.io, the Photon geocoder that komoot runs on OpenStreetMap data (ODbL; credit: © OpenStreetMap contributors), unless `B2P_GEOCODER=off`. The call goes through the engine's one HTTP guard to that host only, with no redirect and a 2 second limit, carries a generic User-Agent and no other data, and the typed text is never logged. A workbench bound to a non-loopback host never calls it. Store parcels are always matched locally first.

Every number the tool shows is computed locally from the fetched data; no service is needed to run a simulation, reproduce a run or view the static site. Fonts are bundled (`@fontsource-variable/inter`, `@fontsource/jetbrains-mono`), so no font request is made at runtime.

# Dependency Licenses

The SBOM is the source of truth: `make sbom` (CI, CycloneDX via `uv export` and cdxgen) and `make sbom-local` (offline; the source of this table): 264 components from `uv.lock` and `app/pnpm-lock.yaml`, every licence read from the package's own installed metadata and either permissive or flagged (`sbom/local/licences.md`, generated 2026-11-22). Exceptions:

| Dependency | License | Runtime or dev-only | Notes |
| ---------- | ------- | ------------------- | ----- |
| lightningcss 1.33.0 (and its darwin-arm64 binary) | MPL-2.0 | dev-only | build-time CSS tool of the Vite toolchain, outside the app's runtime dependency tree (pnpm-lock closure). Flagged |
| axe-core 4.14.0, @axe-core/playwright 4.14.0 | MPL-2.0 | dev-only | accessibility test gate only. Flagged |
| hypothesis 6.168.5 | MPL-2.0 | dev-only | property tests only. Flagged |
| pathspec 1.1.1 | MPL-2.0 | dev-only | tooling dependency. Flagged |
| certifi 2026.10.18 | MPL-2.0 | runtime | CA certificate bundle, a dependency of pyogrio (and of httpx in dev); used unmodified. Flagged |
| shapely 2.1.2 | BSD-3-Clause | runtime | the wheel bundles GEOS under LGPLv2.1 (`shapely-2.1.2.dist-info/licenses/LICENSE_GEOS`), dynamically linked. Flagged |
| numpy 2.5.3, scipy 1.18.1 | BSD-3-Clause (numpy: BSD-3-Clause AND 0BSD AND MIT AND Zlib AND CC0-1.0) | runtime | the wheels bundle the GCC runtime libraries (libgfortran, libgcc, libquadmath) under the GPL with the GCC Runtime Library Exception (their dist-info LICENSE files). Flagged |
| xlrd 2.0.2 | BSD (variant not stated) | runtime | the classifier says BSD; its licence text is not a plain 2- or 3-clause BSD. Flagged for reading |
| colorama 0.4.6 | NOT FOUND | dev-only | Windows-only, not installed on the machine that built this SBOM. Flagged |
| 24 other-platform binaries (14 `@rolldown/binding-*` 1.2.12, 10 `lightningcss-*` 1.33.0 for Linux, Windows, Android, FreeBSD, OpenHarmony and macOS x64) | NOT FOUND | dev-only | optional platform packages never installed on this Mac, so their licence was not read offline. Flagged |

Decision (team lead, 21 December 2026): the flagged rows are kept as listed. The runtime ones (certifi, shapely, numpy, scipy, xlrd) are used unmodified, installed from PyPI by the user and not redistributed; the others are development-only and are not shipped. Details are in `THIRD_PARTY_NOTICES.md`, section 4. Every other component is MIT, ISC, BSD-2-Clause, BSD-3-Clause, Apache-2.0, 0BSD, PSF-2.0, Python-2.0, CC0-1.0, BlueOak-1.0.0, MIT-0, Zlib, Unlicense, OFL-1.1 (the two bundled fonts) or CC-BY-4.0 (data files).

# Generated or Copied Code

- `engine/b2p/esri_pbf/`: `FeatureCollection.proto` and the `FeatureCollection_pb2.py` generated from it, from Esri arcgis-pbf (https://github.com/Esri/arcgis-pbf, commit 8d0df49df4413e935dde6d1c62decb74cfb3f179, read 2026-11-08), Copyright 2021 Esri, Apache-2.0; the licence and attribution are in that folder's `LICENSE` and `NOTICE`.
- No other code was copied from external sources (repository search for "copied from", "adapted from" and "vendored", 2026-11-22). Data licences are in `NOTICE` and `docs/DATA_PROVENANCE.md`.

# Security Alerts: Status and Justification

Record for Official Rules s.7d.4 ("No unaddressed critical or high-severity findings remain, or each is documented with a justification"), written 21 December 2026 from the GitHub alerts of this repository.

## Dependency alerts fixed on 21 December 2026 (merged into `main`, commit `14ccc730` and its three parents)

| Package | Scope | Fixed by | Now on `main` | Alerts closed |
| --- | --- | --- | --- | --- |
| pypdf | runtime (Python) | pull request #19 | 6.21.4 | 18 (10 high, 7 medium, 1 low) |
| certifi | runtime (Python) | pull request #18 | 2026.10.18 | 1 critical (GitHub may show it open until the dependency graph refreshes) |
| vite | development (web app build) | pull request #25 | 8.3.7 | 14 (2 critical, 2 high, 8 medium, 2 low) |
| react-router | runtime (web app) | pull request #24 | 8.5.1 | 4 high |

Open alerts before: 43. Open after the merges, read from the GitHub API at 14:25 EST: 6, all development-only (the certifi alert closed after the dependency graph refreshed).

## Dependency alerts still open, with justification

| Alert | Package | Severity | Scope | Fixed in | Justification |
| --- | --- | --- | --- | --- | --- |
| #25, #29, #30, #31 | undici | high | development, transitive (`app/pnpm-lock.yaml`) | 8.12.2 | undici is pulled in only by development tooling of the web app (test and build tools). It is not in the built site and not in the Python engine or API, so no user-facing code path uses it. The advisories concern undici as an HTTP client talking to untrusted servers (redirect cache poisoning, TLS option handling, denial of service); the development tools here only run locally. Planned fix: raise the transitive pin to 8.12.2 in the next lock-file update. |
| #28 | undici | medium | development, transitive | 8.12.2 | Same as above. |
| #47 | css-what | medium | development, transitive | 8.1.0 | Used only by development tooling (CSS selector parsing in tests). Not shipped. Planned fix: lock-file update to 8.1.0. |

## Code scanning (CodeQL)

GitHub Actions was disabled on the repository; it was enabled on 21 December 2026 and the `codeql` workflow was run once on `main` at commit `14ccc730` (run 50881746355, Python and JavaScript/TypeScript, both jobs succeeded). Open findings read from the GitHub API at 14:45 EST: 1 critical, 32 high, 3 medium (36 in all). No code was changed. Each finding is justified below from the flagged lines at commit `14ccc730`. Where a guard was not read, the row says so.

How the tool is deployed matters for every row: Bill2Parcel runs on the user's own machine (API on loopback, single user). The person sending input is the person who owns the machine and the files.

### Shipped code

| Alert | Severity, rule | Where | Justification | Follow-up |
| --- | --- | --- | --- | --- |
| #21 | critical, `py/full-ssrf` | `engine/b2p/transport.py:520` | Fetching an address the user supplies is the feature (a bill link, a data layer, the user's chosen model endpoint). Every request passes guards that CodeQL does not model: `check_url` (lines 68-93) allows https only, port 443 only, no user name in the address, and refuses an IP host that is not public; `vet_peer` (line 109) checks the address each socket really reached, so a name that resolves to a private address is refused; `redirect_policy` (lines 465-484) refuses any redirect outside the first address's domain; at most five redirects; a request body is never sent across a redirect. Plain http is allowed only to loopback and only when the caller asks for a local endpoint. | None. Dismiss as "won't fix: by design, guarded". |
| #6 | high, `py/path-injection` | `api/b2p_api/evaluate.py:213` | The path is `point_file(folder, lever, level)`. `lever` must be one of the registered lever ids, else the request is refused with 400 (`evaluate.py:120-121`); `level` is a number written as a float; `folder` comes from `_run_folder`, which answers 404 for an unknown project or run and requires a readable manifest (lines 133-145). The check on the run id inside `run_dir` was not read for this note. | Confirm `run_dir` refuses path separators in the run id; add a containment check if it does not. |
| #7 to #12 | high, `py/path-injection` | `engine/b2p/io.py:36, 76, 81, 93, 96` | These are the shared write helpers (`sync_dir`, `atomic_write`). They take a path their caller built; the flagged flow is the same one as alert #6. | Same as #6. |
| #13 | high, `py/path-injection` | `engine/b2p/levers.py:337` | Reads a saved point at `point_file(run, lever_id, level)`: same path and same checks as alert #6. The bytes are served only when their stored key matches this run. | Same as #6. |
| #32, #33 | high, `py/polynomial-redos` | `api/b2p_api/lookup.py:317, 660` | The pattern is `^\S*\d\S*$` on the search text. The endpoint refuses text outside 2 to 200 characters (`Q_MAX`, checked at line 723), so the worst case is a few thousand steps. | None. |
| #34 | high, `py/polynomial-redos` | `api/b2p_api/parcels.py:433` | Same pattern; search text limited to 2 to 100 characters (checked at line 474). | None. |
| #35 | high, `py/polynomial-redos` | `api/b2p_api/projects.py:365` | `HTML_START.match(text)` is anchored at the first character: one pass over leading white space, linear time. | None. |
| #25 | high, `py/polynomial-redos` | `engine/b2p/compiler/ingest.py:221` | Same anchored `HTML_START.match`: linear time. | None. |
| #28 | high, `py/polynomial-redos` | `ingest.py:689` | `_TITLE.match` runs on a window of at most 2,000 characters (`_TITLE_WINDOW`). | None. |
| #31 | high, `py/polynomial-redos` | `ingest.py:711` | `_SENATE_CS` runs on a slice of at most 64 characters (`_SENATE_CS_WINDOW`). | None. |
| #30 | high, `py/polynomial-redos` | `ingest.py:721` | `_SENATE_YEAR.search` starts with a fixed phrase and `_HOUSE_YEAR.match` is anchored at one position: no nested repetition over the whole text. | None. |
| #26, #27, #29 | high, `py/polynomial-redos` | `ingest.py:520, 543, 700` | Real worst case: the line-number test and `STATUTE_HEADER` can take time that grows with the square of one line's length. Limits in place: a bill file is refused over 50 MB (`MAX_BYTES`); a text bill over 1 MB and every PDF is read in a child process with a wall-clock limit (`api/b2p_api/projects.py:142-146`), so a slow read cannot stall the API. The input is a bill file the user chose. Accepted for this release. | Cap the line length before these two patterns run. |
| #36 | high, `py/redos` | `engine/b2p/reuse.py:38` | Real worst case in the pattern (`''` inside a quoted name can be read two ways). Its input is not request data: it is the SQL text of the views that the tool's own build wrote into the local store (`duckdb_views()`, lines 69-73). Accepted for this release. | Rewrite the pattern without the ambiguous repeat. |

### Test code and development scripts (not part of the running tool)

| Alert | Severity, rule | Where | Justification |
| --- | --- | --- | --- |
| #14 to #20 | high, `py/incomplete-url-substring-sanitization` | seven test files under `api/tests/` and `engine/tests/` | These are test assertions that a message or address contains a host name (for example `"www.flsenate.gov" in body["reason"]`). Nothing is sanitized here and no access decision depends on it. Line read for #14; the other six are the same rule in test files and were not read line by line. |
| #5 | high, `py/insecure-protocol` | `engine/tests/test_download_tls.py:59` | A throwaway TLS server on 127.0.0.1 inside a test, built with `ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)`. It exists only while the test runs. |
| #22, #23, #24 | medium, `py/http-response-splitting` | three test files under `engine/tests/` | A local test server sends a `Location` header taken from the test's own settings, to exercise the redirect guard. Line read for #23. |
| #1, #2 | high, `js/incomplete-sanitization` | `app/e2e/figma/links-d1.spec.ts:35`, `links-wp2.spec.ts:34` | Browser test files. Not read line by line; they are not built into the app. |
| #3, #4 | high, `js/incomplete-sanitization` | `app/scripts/measure-text-widths.mjs:333-334` | A development script that edits a baseline file. The escaped keys come from the project's own baseline list, not from a user. |

The alerts stay open on GitHub with this record as their justification; the three follow-ups above are planned fixes.

## Test run on `main` (21 December 2026)

CI run 50905442197 on commit a0847a8: the `reproduce` and `no-llm` jobs passed; the `test` job ended with 9,571 passed, 4 failed and 37 skipped. The suite does not pass in full on a clean Linux checkout. The four failing tests are open:

| Test | Where it fails | What is known |
| --- | --- | --- |
| `test_one_thousand_draws_on_the_sample_keep_their_speed` (`engine/tests/test_simulate.py`) | Linux CI runner | A speed check against a reference time measured on another machine |
| `test_sample_transit_distance_equals_the_pre_v22_values` (`engine/tests/test_transit_zero_change.py`) | Linux CI runner | The same kind of hash difference; passes on the team's Mac when run by itself |
| `test_walk_layers_change_no_benchmark_output` (`engine/tests/test_transit_zero_change.py`) | Linux CI runner | The same kind of hash difference; passes on the team's Mac when run by itself |
| `test_every_layer_download_is_capped_at_100_mb_or_listed` (`engine/tests/test_v20_alachua_rule.py`) | Everywhere | The test does not read the `file_cap(...)` form one layer's fetch script uses; the layer's download cap itself is unchanged |

`test_the_sales_and_benchmark_4_sample_run_equals_its_golden` (`engine/tests/test_states.py`) failed in the run on commit 6709fd8 (run 50888358898: 9,570 passed, 5 failed) and passed in this run; the cause of the change is not found. The cause of the hash differences between macOS and Linux is not found. The reference files were not regenerated, because a regenerated reference would hide the difference instead of explaining it.
