<!-- The challenge template's disclosures: AI coding tools, pretrained models, external services, dependency licences and copied code. -->
<!-- Session V34 drafted it for team lead review (TL-5, 2026-11-22); every value cites its source in this repo or reads NOT FOUND. -->

# Disclosures

AI-assisted development is welcome in the challenge (template docs/DISCLOSURES.md). This file lets reviewers check that Bill2Parcel's code, models, services and dependencies fit the challenge's open-source and downstream-use rules. Sources are repository files; a value not found in them reads NOT FOUND.

# AI-Assisted Code Generation

Several AI coding tools wrote code in this repository, all under human review; the team lead reviews, tests and answers for all submitted code. The build-session reports, `STATUS.md` and `CLAUDE.md` were taken out of the current tree on 2026-12-02, before the repository went public; they stay readable in the git history up to commit 65b90645 (for example `git show 65b90645:docs/reports/v2/STATUS.md`). `docs/reports/v2/STATUS.md` records the venue (tool) of each build session in its Decisions table (rows "<session> venue" and "Tool mix (correction)", 2026-11-10). Terms below are the pages already opened and cited in this repository; a tool whose terms page has not been opened reads NOT FOUND.

| Tool | Used for (STATUS.md) | Terms |
| --- | --- | --- |
| OpenAI Codex | builds most sessions and runs checkers and routine gates ("Tool mix (correction)", 2026-11-10); for example V16 ("v3-h", "V16 independent checks") and F4 ("F4 venue") | NOT FOUND (which Codex plan and terms page applies is not recorded). TEAM LEAD REVIEW: cite it with the date read |
| Cline with OmniRoute and UF NaviGator models | additive work ("Tool mix (correction)"; the NAVIGATOR parts of the HYBRID venues, for example "V10 venue" and "V30 venue") | Cline terms: NOT FOUND. OmniRoute terms: NOT FOUND. UF NaviGator: UF Policy 12-002 Acceptable Use https://policy.ufl.edu/policy/acceptable-use-policy/ and UF Policy 1-006 Responsible Use of AI https://policy.ufl.edu/?p=11289 (opened 2026-11-14; standalone NaviGator API terms NOT FOUND) |
| Claude via the Anthropic API, in Cline | V05c and PA ("V05c venue", "PA venue": Cline with a Claude API key) | Anthropic Commercial Terms of Service https://www.anthropic.com/legal/commercial-terms (effective 2025-06-17; opened 2026-11-14) |
| Claude Code (Anthropic) | the lead and review sessions, the CLAUDE parts of the HYBRID venues ("V10 venue", "V30 venue"; each venue row: "Every gate stays Claude") and the short final reviews of critical engine and security sessions ("Tool mix (correction)") | NOT FOUND (which Claude Code plan and terms page applies is not recorded). TEAM LEAD REVIEW: cite it with the date read |

- The language model in the product never computes a number: it only proposes rules with verbatim quotes from the bill, and a person approves each rule (README).

# Pretrained Models, Weights, and Embeddings

Bill2Parcel incorporates no model weights or embeddings. The rule compiler calls a hosted model only when the user chooses one; with provider `none` no model is called and rules are written by hand (`docs/hand-written-rules.md`).

| Model / asset | Source | License / terms | Restrictions |
| ------------- | ------ | --------------- | ------------ |
| `gemma-4-31b-it` on UF NaviGator (default; the committed recordings and `evidence/compiler-accuracy.json` come from it) | https://docs.ai.it.ufl.edu/docs/navigator_models/ (lists it as a LOCAL model deployed on HiPerGator; README, read 2026-11-14) | Gemma 4 model licence: NOT FOUND in the repository. Team note N8 (panel FULL-PROCESS-REPORT, G228) records that Google's Gemma page (https://ai.google.dev/gemma/docs/core, opened 2026-10-17) links "Gemma 4 license" to its Apache 2.0 page; not yet confirmed or quoted. Service terms: UF Policy 12-002 Acceptable Use https://policy.ufl.edu/policy/acceptable-use-policy/ and UF Policy 1-006 Responsible Use of AI https://policy.ufl.edu/?p=11289; standalone NaviGator API terms: NOT FOUND (README host table, opened 2026-11-14) | NOT FOUND (pending the licence quote). Access needs a UF NaviGator key (`B2P_LLM_API_KEY`) |
| Anthropic Claude models (user's choice, user's own key) | `api.anthropic.com` (`engine/b2p/compiler/llm_hosts.yaml`) | Commercial Terms of Service https://www.anthropic.com/legal/commercial-terms (effective 2025-06-17; README, opened 2026-11-14) | Paid API; the user supplies the key |
| OpenAI models (user's choice, user's own key) | `api.openai.com` (`engine/b2p/compiler/llm_hosts.yaml`) | OpenAI Services Agreement https://openai.com/policies/services-agreement/ (updated 2025-12-01, effective 2026-01-01; README, opened 2026-11-14) | Paid API; the user supplies the key |
| A local loopback model (local mode only, `B2P_LOCAL_MODE=1`) | the user's own machine | the terms of the model the user runs | none from Bill2Parcel |

TEAM LEAD REVIEW: quote the Gemma 4 licence and the Gemma terms of use from Google's page with the access date, and state any use restrictions (team note N8; RUNBOOK-v2 item 33).

# External APIs and Hosted Services

| Service | Needed for | Free? Could access lapse? | Terms |
| ------- | ---------- | ------------------------- | ----- |
| UF NaviGator (`api.ai.it.ufl.edu`) | compiling a new bill with the default model | Needs a UF account and NaviGator key, so access lapses for users outside UF. Free paths stay: provider `none` (hand-written rules) and a local model | see the model table |
| Anthropic API, OpenAI API | compiling with the user's own key, if chosen | paid, on the user's own account | see the model table |
| Public data sources (Census, FEMA, BTS, Federal Reserve, Florida DOR, FGIO, FDEP, OIR, Florida Housing, county and city open data, UF BEBR) | `b2p data fetch`, once per layer and refresh | public downloads, no account or key (OpenFEMA is a keyless public API); a publisher could move or retire a file; `data.lock` records the URL, date and sha256 of every fetched file | the licence text of each source is quoted verbatim in `NOTICE`; the per-dataset table is `docs/DATA_PROVENANCE.md` |
| GitHub Actions, Dependabot, CodeQL (CodeQL once the repository is public) | CI only, not needed to run the tool | free for public repositories | GitHub terms (not quoted here) |
| Photon geocoder (`photon.komoot.io`, run by komoot) | the parcel lookup's address box: suggestions for any US address while it is typed | free, no account or key; its terms ask for fair use, throttle extensive use and do not guarantee availability, so it could lapse; the box then suggests store parcels only | Photon "Terms of Use" on https://photon.komoot.io/ (read 2026-11-25); OpenStreetMap data under the ODbL (https://www.openstreetmap.org/copyright, read 2026-11-25) |

The parcel lookup's address box sends what is typed (three characters or more, not a parcel id) to photon.komoot.io, the Photon geocoder that komoot runs on OpenStreetMap data (ODbL; credit: © OpenStreetMap contributors), unless `B2P_GEOCODER=off`. The call goes through the engine's one HTTP guard to that host only, with no redirect and a 2 second limit, carries a generic User-Agent and no other data, and the typed text is never logged. A workbench bound to a non-loopback host never calls it. Store parcels are always matched locally first.

Every number the tool shows is computed locally from the fetched data; no service is needed to run a simulation, reproduce a run or view the static site. Fonts are bundled (`@fontsource-variable/inter`, `@fontsource/jetbrains-mono`), so no font request is made at runtime.

# Dependency Licenses

The SBOM is the source of truth: `make sbom` (CI, CycloneDX via `uv export` and cdxgen) and `make sbom-local` (offline, this draft): 264 components from `uv.lock` and `app/pnpm-lock.yaml`, every licence read from the package's own installed metadata and either permissive or flagged (`sbom/local/licences.md`, generated 2026-11-22). Exceptions:

| Dependency | License | Runtime or dev-only | Notes |
| ---------- | ------- | ------------------- | ----- |
| lightningcss 1.33.0 (and its darwin-arm64 binary) | MPL-2.0 | dev-only | build-time CSS tool of the Vite toolchain, outside the app's runtime dependency tree (pnpm-lock closure). Flagged |
| axe-core 4.14.0, @axe-core/playwright 4.14.0 | MPL-2.0 | dev-only | accessibility test gate only. Flagged |
| hypothesis 6.168.5 | MPL-2.0 | dev-only | property tests only. Flagged |
| pathspec 1.1.1 | MPL-2.0 | dev-only | tooling dependency. Flagged |
| certifi 2026.7.22 | MPL-2.0 | runtime | CA certificate bundle, a dependency of pyogrio (and of httpx in dev); used unmodified. Flagged |
| shapely 2.1.2 | BSD-3-Clause | runtime | the wheel bundles GEOS under LGPLv2.1 (`shapely-2.1.2.dist-info/licenses/LICENSE_GEOS`), dynamically linked. Flagged |
| numpy 2.5.3, scipy 1.18.1 | BSD-3-Clause (numpy: BSD-3-Clause AND 0BSD AND MIT AND Zlib AND CC0-1.0) | runtime | the wheels bundle the GCC runtime libraries (libgfortran, libgcc, libquadmath) under the GPL with the GCC Runtime Library Exception (their dist-info LICENSE files). Flagged |
| xlrd 2.0.2 | BSD (variant not stated) | runtime | the classifier says BSD; its licence text is not a plain 2- or 3-clause BSD. Flagged for reading |
| colorama 0.4.6 | NOT FOUND | dev-only | Windows-only, not installed on the machine that built this SBOM. Flagged |
| 24 other-platform binaries (14 `@rolldown/binding-*` 1.2.12, 10 `lightningcss-*` 1.33.0 for Linux, Windows, Android, FreeBSD, OpenHarmony and macOS x64) | NOT FOUND | dev-only | optional platform packages never installed on this Mac, so their licence was not read offline. Flagged |

TEAM LEAD REVIEW: approve each flagged row or replace the package (RUNBOOK-v2 V03 TEAM LEAD line on MPL-2.0 lightningcss). Every other component is MIT, ISC, BSD-2-Clause, BSD-3-Clause, Apache-2.0, 0BSD, PSF-2.0, Python-2.0, CC0-1.0, BlueOak-1.0.0, MIT-0, Zlib, Unlicense, OFL-1.1 (the two bundled fonts) or CC-BY-4.0 (data files).

# Generated or Copied Code

- `engine/b2p/esri_pbf/`: `FeatureCollection.proto` and the `FeatureCollection_pb2.py` generated from it, from Esri arcgis-pbf (https://github.com/Esri/arcgis-pbf, commit 8d0df49df4413e935dde6d1c62decb74cfb3f179, read 2026-11-08), Copyright 2021 Esri, Apache-2.0; the licence and attribution are in that folder's `LICENSE` and `NOTICE`.
- No other code was copied from external sources (repository search for "copied from", "adapted from" and "vendored", 2026-11-22). Data licences are in `NOTICE` and `docs/DATA_PROVENANCE.md`.
