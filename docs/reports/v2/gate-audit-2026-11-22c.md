# Competition gate audit, third pass on main 594ccd5 (2026-11-22)

This file re-checks every row that the second pass (`gate-audit-2026-11-22b.md`, main ecd17ed) left PARTIAL, or MET only on a branch, against main 594ccd5 (F7, V34-readme, V27-nogrid 5196420 and V26-sobol now merged). For each it says what is still missing and which session owns it. Session F7 wrote it at the project lead's request, read-only (no code changed), 2026-11-22 19:30 EST.

Method: `git show 594ccd5:<path>`, `git grep`, `git ls-tree` and `git log` only; nothing was built, run or downloaded. Rows of the second pass that were MET or TEAM LEAD on main and are not listed below are unchanged.

Branches still open that close a gate row (tip, and what is not on main yet):

| Branch | Tip | Not on main yet |
| --- | --- | --- |
| v3/V34-gates | ccf004e | b80c046: SBOM in the release folder (1.7) and NOTICE "redistributed" only for release assets (2.4) |
| v3/V27-nogrid | 951a7da | e372e4a publish personal-data gate (4.6); d4a6618 `scripts/static-first-load.mjs` and the real-site first-load measure (5.7) |
| v3/V23-label | 02831ad | publish stamps data_kind; the site shows "Synthetic data, not real." unless a run is stated real; synthetic runs refused without `PUBLISH_ALLOW_SYNTHETIC` (1.1, 5.2) |
| v3/V23-login | 612c5cf | `/workbench?login` page posting to the API's `/api/login` (5.8) |
| v3/V25 | e290e6b | `engine/b2p/levers.py` lever grid points (5.4) |
| v3/V27-wp1c | a6d247a | lever point export, only points `levers.saved_point` accepts (5.4, 5.6); merges v3/V25 |

## Rows re-checked

| # | Requirement | Status on 594ccd5 | Evidence on main | Still missing, owner |
| --- | --- | --- | --- | --- |
| 1.1 | Interactive tool, functional, not a mockup (R7a1) | PARTIAL | `make publish` now publishes with k null and no 1 km grid (`assumptions/publish.yaml:4-9`, merge 17f641d); `app/src/data/staticSource.ts` reads the output, sha-checked. V27 published real Alachua runs locally with k null (session-V27.md: sb1730, livelocal and benchmark dry runs; static e2e 15 passed, 1 skipped over a real site). No real run is deployed as the judged site. | Merge v3/V23-label (synthetic label, data_kind), then deploy a real Alachua run as the judged site (V23 deploy, V27 publish). Statewide run: TL-6 |
| 1.4 | Model and Assumptions Overview, at most 25 pages, 7 sections (R7a4) | PARTIAL | Unchanged: `docs/MODEL_AND_ASSUMPTIONS.md`, 7 headings, `engine/tests/test_model_overview.py`; line 5 says Alachua only, statewide pending TL-6. | Statewide numbers after TL-6 (the session that writes the statewide results). PDF page count not measured (whoever exports the PDF, TL track) |
| 1.7 | SBOM (R7d7) | MET on v3/V34-gates | Main: `make sbom` (CI artifact) and `make sbom-local`; no SBOM in a release yet. b80c046: `make release` runs `sbom-local` and ships `sbom/*.cdx.json` and `sbom/licences.md`, in `release.json` and `SHA256SUMS`; tests in `engine/tests/test_release.py`. | Merge v3/V34-gates. Flagged licences: TL-5 (row 2.6) |
| 1.9 | Disclosures document (R7c, T) | PARTIAL | Unchanged on main: `docs/DISCLOSURES.md:14-17` terms NOT FOUND for Codex, Cline, OmniRoute and the Claude Code plan; `:27` and `:32` Gemma 4 licence not quoted. | TEAM LEAD (TL-5): open and cite each terms page with the date; quote the Gemma 4 licence |
| 2.4 | Data licences carry no downstream risk (R7b-iii) | MET on v3/V34-gates | Main: `engine/b2p/release.py` ships the 13 SHIPPABLE_LAYERS only, but main's `NOTICE` still says "(redistributed)" for 58 sources. b80c046: 13 "(redistributed: a release asset)", the rest name why (45 lock-only, 17 counsel, 42 class); tests in `engine/tests/test_notice.py`. | Merge v3/V34-gates. Derived atom tables: TEAM LEAD with counsel (row 6.10) |
| 2.6 | Every dependency licence permissive or flagged and resolved (R7b-ii) | PARTIAL | Unchanged: `make sbom-local` 264 components, 228 permissive, 36 flagged. | TEAM LEAD (TL-5): approve or replace the 36 flagged, recorded in DISCLOSURES |
| 4.4 | SECURITY.md and private vulnerability reporting | PARTIAL | Unchanged: `SECURITY.md`; `make public-gates` turns reporting on. | After the public flip: TL-1 |
| 4.6 | No PII on the judged site (H) | PARTIAL | Main: county and place only on public pages; the static build drops the workbench (`app/src/static-build.test.ts`). No publish-time personal-data refusal on main. | Merge v3/V27-nogrid e372e4a (publish refuses email, phone, DOR parcel id, NAL street address, owner/parcel id/situs/mail keys; 0 hits on the real sb1730, livelocal and benchmark sites per its report). Re-run on the deployed real run (V27) |
| 5.2 | The static site serves the published run | PARTIAL | Main reads `publish.json`, `bills.json`, `runs/<id>/*` sha-checked, and k null now publishes. | Same as 1.1: V23-label merge, then the deployed real run (V23, V27) |
| 5.3 | Publish refuses while k is null; grid cells need k | MET | Now on main: with k null the site publishes without the grid and every grid export is refused (`assumptions/publish.yaml:4-9`). | The k value: TEAM LEAD with counsel |
| 5.4 | Exact sliders on pre-computed lever grids | PARTIAL | `git ls-tree 594ccd5` has no `levers.py`; grids are on v3/V25 and the export on v3/V27-wp1c (89be3b5). | Merge v3/V25, then v3/V27-wp1c (V25, V27 WP1c) |
| 5.6 | Exported Figures byte-equal to the job's | PARTIAL | Figures: `engine/tests/test_publish_run.py` (byte for byte) on main. Lever points: v3/V27-wp1c only. | v3/V27-wp1c merge (V27 WP1c) |
| 5.7 | First load at most 2 s | PARTIAL, at risk | Main: `app/perf-budget.json` firstLoadMs 2000, measured only as the `/gallery` LCP; first-route JS cap 92,160 B gz. v3/V27-nogrid d4a6618 measured the real sb1730 site (home, results, why, compare at 1440 and 390): it misses 2 s by 50 to 520 ms (request chain, TBT about 0). | A real fix, not only a measure: shorten the first-load request chain of the judged site and re-measure under the perf-budget profile (V28 perf, or V27 with V28); merge d4a6618 so the measure is on main |
| 5.8 | Workbench locked if hosted | PARTIAL | Now on main (`api/b2p_api/exposure.py:1-9`): password login with argon2id hashes (TL12 decided 2026-11-16, so no longer a TEAM LEAD item), HttpOnly Secure SameSite=Strict cookie, sliding-window rate limits on login and evaluate, compile routes 403 on a non-loopback bind (`EXPOSED_403`, `:54`); trusted hosts from config; other counties refused at start without `B2P_STATEWIDE=1` (`api/b2p_api/app.py:266`). No statewide-job route exists yet, so none is refused (`exposure.py:54`: "V25's statewide-job routes join this list"). | Statewide-job routes in `EXPOSED_403` once V25 adds them (V27 WP2b after V25); the login page (merge v3/V23-login) |
| 6.3 | Manual GDB step, pinned Node and uv, download sizes | MET | Now on main (V34-readme merged c5b5b39): README sizes of the large downloads (NAL 2023F 872,655,425 B; GDB download NOT FOUND with sources), fetch-sample 100 MB cap. | - |
| 6.6 | Fresh-clone gate: setup and `make test` exit 0 (TL-10) | PARTIAL | Now on main (F7 merged): session-F7.md fresh clone, `make setup` rc 0 (warm caches), `make reproduce-sample` rc 0, 42.35 s, 20 output hashes match. `make test` on a fresh clone not run; cold setup not measured. | Full TL-10 walk on the public repo: TEAM LEAD after TL-1 |
| 6.10 | Fresh-clone reproduce of a real run | TEAM LEAD | Now on main: D7 shows `make reproduce-sample` (synthetic) and `make reproduce RUN=` for data holders. | Licence of derived atom tables (release checklist item 5, team lead with counsel) |

## PARTIAL list by owner (on 594ccd5)

- **Project lead, merges:** v3/V34-gates (1.7, 2.4 to MET); v3/V27-nogrid 951a7da (4.6 gate, 5.7 measure); v3/V23-label (1.1, 5.2 label); v3/V23-login (5.8 login page); v3/V25 then v3/V27-wp1c (5.4, 5.6).
- **V23 with V27:** 1.1 and 5.2, deploy a real Alachua run as the judged site; then 4.6 re-checked on it.
- **V28 perf (or V27 with V28):** 5.7, the real site misses 2 s by 50 to 520 ms; a fix, then a re-measure.
- **V27 WP2b after V25:** 5.8 statewide-job routes refused on a hosted bind.
- **Session writing the statewide results, after TL-6:** 1.4 statewide numbers.
- **TEAM LEAD inside a PARTIAL:** 1.9 AI-tool terms and Gemma 4 licence, 2.6 flagged licences (TL-5); 4.4 after the flip (TL-1); 6.6 full fresh-clone walk (TL-10).

TEAM LEAD only, unchanged: 1.2 deck (TL-2), 1.3 video (TL-3), 1.6 Comparison (TL-4 after TL-6), 4.2, 4.3, 4.5 (TL-1), the k value (5.3, with counsel), 6.1 statewide approval (TL-6), 6.8 (TL-9), 6.9 Dockerfile, 6.10 atom licence.

Changed since the second pass: 5.3 and 6.3 MET on main; 5.8 login method no longer TEAM LEAD (decided 2026-11-16, built on main); 1.7 and 2.4 MET on v3/V34-gates; 4.6 and 5.7 have code and a measure on v3/V27-nogrid; 5.7 is now known to miss its target on the real site.

Biggest risks to being scored: 1.1 (no real run deployed as the judged site yet) with 6.1 (statewide waits for TL-6), and 5.7 (the real site is over 2 s).

READY: unblocks project lead (audit only)
