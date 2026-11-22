# Session V32 report: security parity sweep

Session V32 (Lane S; ARCH-6, ARCH-16, ARCH-24, ARCH-3 verification; drift NG4) proves that every guard reaches every path: HTTP clients, PDF readers, child processes and the exposed workbench. This report holds the PREP plan for now. Worktree ROOT/worktrees/V32, branch v3/V32, base main 5f36a99.

## PREP plan

Written 2026-11-22 on the lead's queue message ("PREP in docs/reports/v2/session-V32.md first (plan + questions), then build"). Read only so far: no code, test or data change. No download, no lock, no full suite.

### The fence (RUNBOOK-v2 "### V32", line 760; §3 row line 874; STATUS "V32 venue" line 351)
- Purpose: every guard reaches every path.
- Scope: compiler/pdf.py, pdf_forms.py, layers/millage-dor/pdf_text.py, pdf_columns.py, layers/income-limits-fhfc/fetch.py; download.py, transport.py, ingest.py, provider.py; api app.py, projects.py, jobs.py.
- WP1, PDF and HTTP guard parity: one shared bound per guard, a planted hostile PDF per reader, and a planted redirect or size bomb per fetcher. Builder: AI-Generated Code Security Auditor (scan, fix, rescan). Checker: Codebase Archaeologist.
- WP2, workbench and supervisor hostile tests: non-loopback bind, env leak, orphan, and path traversal on run_hash. Builder: Software Architect. Checker: AI-Generated Code Security Auditor.
- Gate: every planted case refused; `make test lint` green. Venue: Claude, every gate (STATUS line 351). Skills (RUNBOOK-v3 line 562): security-audit, cc-skill-security-review, top-web-vulnerabilities, file-path-traversal.
- Depends on: V05b, V08, V27, V05c (MERGED) and V28b (no MERGED row; see Q1). Unblocks: TL-1, the public flip (RUNBOOK-v3 line 139).
- V05b WP1 CARRYOVER (provider.py onto Guard) is already done on main: `engine/b2p/compiler/provider.py:39` imports `Guard`, and `:544` builds it.

### File:line map (main 5f36a99; from grep and `git show`, since the graph hit nothing useful)

PDF readers: 5 sites open a PDF, under 3 different bound sets.

| Reader | Bounds now | Shared `pdf_forms` bound? |
| --- | --- | --- |
| `engine/b2p/compiler/pdf.py` (bill ingest; `ingest._pdf_bill`) | `MAX_PAGES` 400 (`:27`), 512 KiB content per page plus forms (`_forms_size`, `:83-103`, the SEC-1 fix of docs/reports/session-07.md:169), `PDF_BUDGET_S` 60 (`:36`), per-operator `_Timer` only when a page lists XObjects, text cap | no: no `guarded_decoding`, no `MAX_FILTERS`, no cumulative `MAX_DECODED`, no font charge, no form-call cap |
| `layers/millage-dor/pdf_text.py` `pages_of` (`:256`) | `guarded_decoding` + `page_cost`, pages 100, content 5M, fonts, form calls 1000, 30 s, per-operator deadline | yes |
| `layers/income-limits-fhfc/fetch.py` `page_texts` (`:92`) | `%PDF-` check, `guarded_decoding` + `page_cost`, pages 100, content 5M, form calls 1000, 30 s | yes |
| `layers/oir-premiums/fetch.py` `read_pdf` (`:126-134`) | only `guarded_decoding(deadline)`, `PDF_SECONDS` 120 | partly: no page cap, no `page_cost`, no per-operator check, no text cap, no `%PDF-` check; no test |
| `layers/millage-dor/pdf_columns.py` | opens no PDF (reads `pages_of` output) | n/a |

The API never opens a PDF in-process. `projects.py:296` `sniff` and `:343` `read_bill` send the bill to an ingest child with the base env, `PDF_INGEST_TIMEOUT_S` (`:124`) and `INGEST_MEM_MB`.

HTTP clients: `tools/call_lint.py:81` bans every HTTP client outside `engine/b2p/transport.py`. Five sites call `transport.open_url`, and every one goes through `Guard`. The guard:
- allows https only, plus loopback http when allowed (`check_url`, `transport.py:68`);
- checks the peer IP before TLS (`vet_peer`, `:104`);
- runs a watchdog to the deadline;
- re-runs `check_url` and the caller's policy on every redirect hop (`open_url`, `:385`, `:438-446`), with at most 5 hops (`:36`).

| Fetcher | Redirect host policy | Size cap | Gzip |
| --- | --- | --- | --- |
| `compiler/ingest.py` `_download` (`:279`) | state pack `bill_hosts` on every hop | 50 MiB | not asked, not decoded |
| `compiler/provider.py` (`:544`) | no redirects | 10 MiB | not decoded |
| `download.py` `_exchange` (`:165`) | none: any public https host by redirect | caller's `max_bytes` | `identity` asked; a gzip reply is stored raw |
| `acs_summary.py` (`:126`) | same host (`_same_host`, `:102`) | `wire_budget` | identity |
| `arcgis_pbf.py` `_once` (`:227`) | none | `caps.max_bytes` | inflated with a cap both ways (`_read_body`, `:198`) |

Workbench (api):
- Bind: 127.0.0.1 default (`app.py:81`). `exposure.check_exposure` (`exposure.py:145`) refuses a non-loopback bind without credentials, TLS cert and key, and an https public origin.
- Host and Origin: `HostGuard` (`app.py:499`) and `CrossSiteGuard` (`app.py:513`, safe methods exempt).
- Child env: `supervisor.child_env` (`supervisor.py:172`) is an allowlist (base 6 plus `ENGINE_ENV`) with a deny filter `_secret_name` (`:57`: `B2P_LLM_*`, KEY, TOKEN, SECRET, PASSWORD, CREDENTIAL, AUTH).
- Orphans: own process group per child (`supervisor.py:320`), `kill_group` (`:443`), `stop_orphan` (`:634`).
- Ids: `RUN_ID_RE` uses `fullmatch` (`runs.py:77`, `:457`). The other ids use `^...$` with `.match`, which in Python accepts one trailing "\n":
  - `JOB_ID_RE` at `jobs.py:37` (used `:115`, `:299`, `:547`);
  - `LAYER_ID_RE` at `layers.py:38` (used `:109`, `:290`, `:311`, `:357`);
  - `store.ID_RE` at `store.py:28` (used `review.py:367`, `store.py:111`);
  - `STORED_RE` and `CODE_RE` at `projects.py:111-112`;
  - `RULE_ID_RE` and `SEMVER_RE` at `review.py:51-55`.

Existing tests already cover: the SEC-1 nested forms (`engine/tests/test_compiler_pdf_nested_forms.py`), the decode chain (`test_pdf_filter_chain.py`), form, font and XObject caps (`test_pdf_form_caps.py`, `test_pdf_xobject_walk.py`, `test_pdf_font_*.py`), the millage and FHFC readers, transport (`test_transport_*.py`), download (`test_download*.py`), the ingest URL path (`test_compiler_ingest_url.py`), the provider transport, arcgis guards, exposure (`api/tests/test_exposure.py`), the supervisor env and kill tests (`api/tests/test_supervisor.py`) and orphans (`api/tests/test_orphans.py`).

### Candidate findings (each gets a failing test first; a finding not reproduced is dropped and listed)
- F1 (WP1, likely real): `oir-premiums.read_pdf` lacks the shared page bound. Plant: a small PDF whose one page draws one form 100,000 times, or 10,000 empty pages. Expect it to run far past the cap, because only stream decodes check the deadline. Fix: route it through the same `pdf_forms.page_cost` and visitor as FHFC, add a page cap and a `%PDF-` check, and keep its text byte-identical on the real OIR PDF shape (a synthetic fixture only; no download).
- F2 (WP1, likely real): `compiler/pdf.py` lacks `guarded_decoding`. Plant: a page whose content stream runs a long filter chain (more than `MAX_FILTERS`), or a decoded size past `MAX_DECODED`. Fix: wrap the reader in `pdf_forms.guarded_decoding(deadline)`, keeping `_forms_size` and `_Timer`. That gives one shared decode bound for all four readers.
- F3 (WP1, to test): font building in `compiler/pdf.py` runs before any operator check. Plant: a page with thousands of /Font entries. If it overruns `PDF_BUDGET_S`, charge fonts with `page_cost`.
- F4 (WP1, to decide, see Q2): `download.py` and `arcgis_pbf.py` follow a redirect to any public https host. Size, time and public-IP checks still hold. Plant: a loopback test server that redirects to another host. Fix options are in Q2.
- F5 (WP2, likely real, low): id regexes accept a trailing newline. Plant: a job, layer or project id of "abc\n" through the route (`%0A`). Fix: `fullmatch` everywhere, as `runs.py` does, plus one test per id.
- F6 (WP2, to test): env leak. Plant B2P_LLM_API_KEY, B2P_USER_LLM_KEY, AWS_SECRET_ACCESS_KEY, GITHUB_TOKEN and a proxy variable in the API env. Every child (run, seed, live, ingest, standby) must get none of them, including the OCR tools in `compiler/pdf.py` (`b2p.io.spawn` env not yet read).
- F7 (WP2, to test): non-loopback bind without TLS or credentials, `0.0.0.0`, `::`, an IPv4-mapped address and "localhost." must each be refused.
- F8 (WP2, to test): orphan. Kill the API mid-run; the run group must be gone at the next start (`stop_orphan`).
- F9 (WP2, to test): path traversal on run_hash, layer id and project id (`..`, encoded `%2e%2e`, a symlink run folder, an over-long id) must be refused before any file is opened.
- F10 (WP2, to audit): no state-changing route answers GET (CrossSiteGuard exempts safe methods). Check the route table.
- Gzip: a server that ignores `identity` gets its bytes stored raw. That is no decompression bomb, so it is listed only.

### Failing tests first (planned files)
- `engine/tests/test_v32_pdf_parity.py`: one planted hostile PDF per reader (bill ingest, millage, FHFC, OIR), each a repeated form, a deep filter chain and many fonts. Each must be refused within its budget with the shared error. These are built in memory with pypdf writer objects, never downloaded.
- `engine/tests/test_v32_http_parity.py`: a loopback server per fetcher (download, arcgis_pbf, acs_summary, ingest, provider) planting a cross-host redirect, an over-size body, a slow drip and a gzip bomb. Each must be refused.
- `api/tests/test_v32_workbench.py`: bind, env leak, orphan, traversal, newline ids and the GET audit.

### BENCH plan
- Builder timings, not judged: the bill ingest wall on the committed synthetic bill PDFs, before and after F2, and the OIR read wall on a synthetic fixture, before and after F1. Judged bench only in the lead's quiet window.

### TEAM LEAD questions (recommended answer first)
- Q1. V28b (a dependency in §3, line 874) has no MERGED row. Build V32 now, with WP2 covering the API as it is on main and the Settings key-in-memory part of V28b WP1 left as a NOT DONE line for V28b? Recommended: yes. The V32 scope files do not include the app.
- Q2. F4, redirects on layer fetches. (a) Per-layer host allowlist taken from each layer manifest's source host, with a redirect allowed only within it. (b) Keep it as is (public https only) and record it. Recommended: (a). It is one policy argument on `download`, and a hostile redirect then fails closed.
- Q3. F1 OIR: use the FHFC caps (pages 100, content 5M, form calls 1000) and keep `PDF_SECONDS` 120, all labelled `estimate`? Recommended: yes.
- Q4. F2: wrapping bill ingest in `guarded_decoding` may refuse a real bill that today passes (a filter chain over 4). Accept refusal with the existing `too_large` error code? Recommended: yes. The committed recordings and bill fixtures are rerun to prove nothing real is refused.

## READ
- STATUS rows: V32 venue (351), tool mix (365), A4 order (421), V05b, V05c, V08, V27 MERGED rows, V28b venue (347).
- FOR THE TEAM LEAD and NEXT of V05b (unblocks V32) and V08 (unblocks V32). The V27 report has no V32 line.
- RUNBOOK-v2 "### V32" (760) and §3 (874), RUNBOOK-v3 lines 99-139 and 562.

BLOCKED: PREP only; waiting for the lead's answers to Q1-Q4 before the build
