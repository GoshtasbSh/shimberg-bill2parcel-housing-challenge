# Session F7: full pixel and wiring audit

This is the report of session F7 (RUNBOOK-v3 "### F7"): the final design audit before the video, WP1 first. The lead asked for WP1 as an audit only on 2026-11-22, run by the V34 session in worktree `worktrees/F7` on branch v3/F7.

## PREP (2026-11-22)

- Base: main 5f36a99. Design pack restored fresh per RUNBOOK-v3 §2 (`rm -rf docs/design && git fetch origin private-docs && git archive origin/private-docs bill2parcel/docs/design | tar -x --strip-components=1`); `docs/design/figma-v2/INDEX.md` present; `git rev-parse origin/private-docs` = 8069db5c9b853677d739e564cb564d94d1969c17. The pack is gitignored and never committed.
- STEP 0: Decisions row v3-k-date is missing on main. Lead ruling (2026-11-22): v3-k-date is a team lead decision the lead is asking for now; run WP1 as an audit only (findings plus test-first fixes on v3/F7), with no UI freeze and no "pixel final" claim until v3-k-date is recorded. Decisions row v3-k (Report a correction channel) is also not recorded, so that control stays NOT DONE.
- Dependencies (STATUS.md on main): F2, F3, F4, F5, V28, V29, V30, V31 MERGED. F6 and V28b have no MERGED row, so W6 and W6-rerunning are out of this pass (re-run after F6 merges) and the V28b frames (W4, W4b, W7, W8) are audited as they render now, with every red listed against V28b.
- Frame list: FRAME-MAP.csv has 47 frames. v3-c (Decisions, 2026-10-30) chose W8, so W8b is out of scope and not counted. v3-F0b pixel-gated: M9, M10, M12, M13, M15, M16, D11, M17, D2d; reflow-only: M11, M14 (V31 390/320 px reflow check only).
- Masks on main (`app/e2e/figma/masks.json`): 330 entries (pixel 314, build-condition 8, build-note 6, colour 2); none has approved_by PENDING or missing.
- Machine: shared Mac, load average about 60 to 150 during this session; targeted runs only, one heavy build at a time; timings here are not benches.
- v3-k-date: team lead decides later, F7 not gated, 2026-11-22 (team lead decision relayed by the lead: the video date, deck and deployment are the team lead's own; F7 runs in full now; the wiring part re-runs after V27-static, V30-fix, V28b and F6 merge).
- Venue: Claude (STATUS "F7 venue"). Builder role: Evidence Collector; the checker (UI Finish-Gate Reviewer) is the lead's.

## WP1 plan (RUNBOOK-v3 F7 bullets)
1. Pixel gate on main: `B2P_SESSION=F7 FIGMA_REQUIRED=1 make figma-diff` (built-frame filter; FIGMA_ALL=1 only after every builder merged).
2. Link walker: every links.json destination through routes.json; pending-<session> links walked.
3. Routes on current real data (Alachua) with no console error and no FIXTURE banner outside figma mode.
4. No-frame states: planted API 500, empty project list, missing static file, unknown and superseded run_hash; no string outside vocab.ts.
5. Dead-control walk outside figma mode, with each drawn action's owner and state.
6. D6 and D7 in real mode: every rendered command runs and is in `b2p --help`.
7. later-fields.json and masks.json rules.
8. Real-data overflow pass at 1440 and 390 px (720 px for D2-zoom200), light and dark, plus the length-stress fixture.
9. Mask list (frame, theme, area_pct, large_area, reason, approver, date).

## WP1 results so far (2026-11-22)

### Pixel gate (item 1)
- Run 1 on main 5f36a99 (`B2P_SESSION=F7 FIGMA_REQUIRED=1 make figma-diff`, macOS, load about 72): 465 passed, 18 failed, 10 skipped (319 s). Log: `worktrees/F7-evidence/run1-before-fixes.log`.
- Run 2 on v3/F7 with the fixes below (load about 23): 481 passed, 2 failed, 10 skipped (374 s). The 2 red are w6 light (3.94 %) and w6 dark (4.33 %), the F6 carryover; they are re-run after F6 merges. Log: `worktrees/F7-evidence/run2-after-fixes.log`.
- Not claimed final: v3-k-date is not recorded (lead ruling), so no frame is called pixel final.

### Findings and fixes (each fix test first: the red gate or a new failing unit test, then the change, then green)
| # | Finding | Evidence | Cause (file:line on main) | Fix on v3/F7 | Proof |
| --- | --- | --- | --- | --- | --- |
| F7-1 | d2, d2b, d2-zoom200 red in light and dark (6 cases): check 3 geometry (Status box 226.6 px wide, frame 312) and text "Baseline: backtest not run yet" instead of the frame's "Baseline: backtest not passed (6 origins)" | `worktrees/F7-evidence/run1-before-fixes.log` (failures 4 to 9) | `app/src/pages/results/Desk.tsx:216`: in figma mode only the passed frame used the frame words; the design fixture has no backtest fields, so the V30 rule (`app/src/data/backtest.ts:17`) gives "not run" | figma mode uses the frame's not-passed status, as `HomeBody.tsx:153` and `Phone.tsx:162` already do; real mode unchanged (`backtestText`) | the 6 cases green (`worktrees/F7-evidence/F7-rerun1.log`, run 2) |
| F7-2 | d1, d6, d7, d10, m1, m12, m15 red in dark only: check 1b per-tile miss (coverage diff 38 to 39 px) | crops `worktrees/F7-evidence/d1-expected.png`, `worktrees/F7-evidence/d1-actual.png`, `worktrees/F7-evidence/d1-diff.png`, `worktrees/F7-evidence/d1-wide.png`, `worktrees/F7-evidence/m1-wide.png`: a white ring round the page h1 | `app/src/data/PageState.tsx:208-216` (useFocusH1) focuses the route h1 (tabindex -1) by script; Chromium matches `:focus-visible` and draws the FA4 ring with its #FFFFFF halo (`app/src/kit/tokens.css:59`); results and county pages suppress it per page (`results-page.css:27`, `county-page.css:97`), these pages did not | one rule in tokens.css: `h1[tabindex="-1"]:focus,h1[tabindex="-1"]:focus-visible{outline:none;box-shadow:none}`; every Tab-reachable control keeps the ring | new test in `app/src/kit/tokens.test.ts` failed first, then passed; `kit.test.tsx` ring-rule list extended by exactly this selector; 7 frames green |
| F7-3 | d10 and m15 red: a11y 1.4.10 "controls reachable at the wide width but not by keyboard at 320 px" (top bar links, Find a place, theme toggle) | `worktrees/F7-evidence/run1-before-fixes.log` (failures 1, 2) | harness, `app/e2e/figma/a11y.spec.ts:112`: the Tab walk starts at the route-focused h1 and stopped at the first page body, so controls before the h1 (top bar) were never walked at 320 px, where bottom tabs follow the h1; a keyboard user does wrap to them (probe: 320 px stops Questions, Results, Rules, More, body, Bill2Parcel, Menu, Find a place) | the walk passes the body once and stops at the second body or a repeated control (reset when a menu opens) | all 38 1.4.10 control tests green (`worktrees/F7-evidence/F7-rerun2.log`) |
| F7-4 | m1 link test red (known since F4: "M1 to M3 link harness (F7)"): destination m3 ready key never attached | `worktrees/F7-evidence/run1-before-fixes.log` (failure 18) | harness, `app/e2e/figma/links-d1.spec.ts:42-43`: the walker opened the destination URL only; m3 is the sheet-half state reached by its routes.json action (click m2 Sheet (peek)), as the F7 rule "route + state_id + actions" requires | run `runActions(dest)` (`app/e2e/figma/lib/render.ts:65`) before the ready-key check | links-d1 and links-wp2: 7 passed (`worktrees/F7-evidence/F7-rerun3.log`) |
| F7-5 | D6/D7 feature claims compiled out (item 6): 7 NOT DONE, of which 3 name a MERGED owner: `how_data_used` and `repro_download` (V28: `app/src/data/staticSource.ts` absent; V28's report lists the static adapter under "Not now"), `repro_run` and `repro_one_command` (V23: `make reproduce` takes no RUN), `repro_analyses` (V26: `validation/protocol.yaml` has no `sobol_saltelli_jansen`) | `node` over `app/scripts/features-check.mjs` builtMap | `app/src/content/features.ts:26-34` | none here (no unbuilt feature is shown, so no false claim): the owners of the static adapter, `make reproduce RUN=` and the Sobol protocol key are lead decisions | NOT DONE correct; owner labels to update |
| F7-6 | later-fields.json (item 7) is not empty: 1,151 entries, owners F2 (974), V30 (108), V28 (69), all MERGED; the rule allows only owners listed NOT DONE | `app/src/fixtures/design-v2/later-fields.json` (generated by `pnpm fixtures:design`, not committed) | `app/scripts/fixtures-design.mjs:7`, owners from later-owners.json | open: needs the lead (either the owners' data now replaces these fields, or later-owners.json names the real remaining owner) | |

## WP1 items 3, 4, 5, 8 (2026-11-22, lead GO)

Setup: a real Alachua 2.x run (`make run2`, run 500f9017..., run_hash 500f9017...) in a scratch workspace `worktrees/F7-ws` (outside the repo), served by the API on 127.0.0.1:8795 (`B2P_WORKSPACE`, main's `data/`, `B2P_ASSUMPTIONS=assumptions/fl-2026q3-v2.yaml`, no model variables) and the normal app build (`pnpm build`, `vite preview` on 4795, `/api` proxied to 8795). Probe scripts and outputs: `worktrees/F7-evidence/.f7-walk.mjs`, `worktrees/F7-evidence/walk-real.json`, `worktrees/F7-evidence/.f7-probe2.mjs`, `worktrees/F7-evidence/.f7-overflow.mjs`, `worktrees/F7-evidence/overflow.json`.

| # | Finding | Evidence | Cause (file:line) | Action |
| --- | --- | --- | --- | --- |
| F7-7 | The workbench cannot start the headline 2.x run: the API run job passes no fitted file | `api/b2p_api/runs.py:834-860` (`simulate(... "assumptions": s.assumptions ...)`, no `fitted`); RunRequest has no fitted field (`runs.py:250-260`) | the V21 `--fitted FIPS=SHA` plumbing exists only in the CLI (`engine/b2p/cli.py:1131-1134`) | owner decision (V21 or V28b); `make run2` is the only path today |
| F7-8 | Every public data route (D2 to D10, M2 to M15) shows "This run is not in this workspace" for a real run, in a normal build | `worktrees/F7-evidence/walk-real.json`: 11 desktop and 10 phone routes, h1 "This run is not in this workspace" | no API or static DataSource on main: `useDataSource` falls back to FixtureSource (`app/src/data/context.tsx:17-21`) | wired by V27-static (`app/src/data/staticSource.ts`, lead: merging soon); re-run this walk then |
| F7-9 | `/workbench/projects/:id/data`, `/parcels` and `/workbench/settings` (W4, W4b, W7, W8) render an empty body: no shell, no heading, no message | `worktrees/F7-evidence/walk-real.json`, `worktrees/F7-evidence/.f7-probe2.mjs` | no route for them (`app/src/routes/workbench.tsx:21-26`) and no catch-all route (`app/src/App.tsx:29-37`), so any unbuilt or mistyped path is blank | V28b builds the four routes; a catch-all not-found page needs new copy: TEAM NOTE below |
| F7-10 | `/` and `/how-it-works` (D1, D6, M1) show the FIXTURE banner in a normal build | `worktrees/F7-evidence/walk-real.json` (banner true) | same cause as F7-8 (FixtureSource fallback) | resolves with V27-static; re-check then |
| F7-11 | Workbench draft, review and results-of-unknown-run pages log a browser console error "Failed to load resource: 404" (a project with no draft yet; an unknown run) | `worktrees/F7-evidence/walk-real.json` | the 404 is the API's honest answer and the page renders its state; the browser logs any 4xx | not a defect in the page; the "no console error" rule needs the lead's reading (count browser resource 404s or not) |

Not findings (checked): the 390 px "Menu" button is 1x1 px until keyboard focus by design (`app/src/layout/public-shell.css:49`; touch users have the bottom tabs), and the workbench review h1 is visually hidden by design; both show as "clipped" in the overflow probe only.

### Item 3 (routes on real data)
- Workbench routes on the real run (W1, W2, W3, W5, W6 results of run 500f9017..., project list): render, no app error; only the F7-11 404 resource logs.
- Public routes: blocked by F7-8 (no real DataSource yet).

### Item 4 (no-frame states)
- Covered by existing tests: planted API 500 and empty project list (`app/e2e/workbench.spec.ts`, `workbench-run.spec.ts`, `app/src/workbench/*.test.tsx`); unknown and superseded run_hash (`app/src/data/PageState.test.tsx`, `routes-variants.test.tsx`, V28 D-3.3 route test).
- Missing static file on a public route: not testable until V27-static adds the static adapter.

### Item 5 (dead controls)
- Every visible link has an href and every enabled button changes the page, the URL, the focus or makes a request on all 33 route and width cases (`worktrees/F7-evidence/walk-real.json`), except: gallery "Projects" link with no href (`/gallery` is the maintainer spec page, not a judged route).
- Drawn actions and owners: Download CSV and Download county CSV (V28: hidden until the static adapter), Copy sentence, Cite this, Share (F3: client-side, built), Reproduce this run (F2: built), Get the data (V34: hidden until release assets and counsel), Preview as published (F5: locked until V28 static adapter), Report a correction (v3-k not recorded: not rendered, NOT DONE).

### Item 8 (overflow)
- 9 routes x 1440/390 x light/dark (36 cases): no page-level horizontal scroll, no clipped text, no ellipsis, no unbalanced "(" (`worktrees/F7-evidence/overflow.json`); hits are only the two visually hidden elements above.
- Real-data public routes and the length-stress fixture: after V27-static (no public route renders real data before it).

### F7-5 and F7-6 (lead decisions of 2026-11-22)
- F7-5 V26 Sobol: the analysis is registered in `engine/b2p/analyses.py:45` (`sobol_saltelli_jansen`), but no run records which analyses it computed (run manifest and RunUnit have no analyses field), and `Reproduce.tsx:132-134,234` renders the list only from the figma frame. Turning the feature on now would show the frame's list as if this run computed it. Not done; question to the lead below.
- F7-5 V23 `make reproduce RUN=`: adding RUN turns on D7's output block (`app/src/content/reproduce.ts:26-31`, `Reproduce.tsx:22-25`): "data.lock <sha> verified", "<n> simulated futures, seed <s>", "answers.json matches published run_hash <hash>". `b2p reproduce` prints only "reproduce: run <id> matches (<n> output hashes compared)" (`engine/b2p/cli.py:1217-1222`) and a run folder has no answers.json. Not done; question to the lead below.
- F7-5 V28 staticSource: tracked; wire to V27-static's `app/src/data/staticSource.ts` after it lands.
- F7-6 later-fields.json, 1,151 entries by owner: F2 974 (number 861, run_id 56, range 56, fips 1; 47 frames), V30 108 (clause_text 96, note_caveat 12; 21 frames), V28 69 (county 45, date 22, note_citation 2; 21 frames). Every one is a value the public pages read through the DataSource (Figures, ledger, note, run units). Outside figma mode no real DataSource exists yet (F7-8), so none is produced today, and the pages show the unknown-run state, never a fixture value (except F7-10). The per-field produced or not-produced check runs against V27-static's static files once it lands.

### TEAM NOTE (needs approval before any code)
- F7-9 catch-all page: proposed vocab string "This page does not exist" with gloss "the address names no page of Bill2Parcel; use the links above". Built from F1 components (PageState error card), with a Playwright test that an unknown path and each unbuilt V28b path show it.

### Questions to the lead
1. F7-5 V23: change D7's output lines to what `b2p reproduce` prints (copy change, needs approval), or extend `b2p reproduce` to print the three facts it verifies (data.lock sha, draws and seed, run_hash; but "answers.json" does not exist in a run)?
2. F7-5 V26: record the analyses a run computed in its manifest (engine change, V26 owner) before D7 lists them, or keep NOT DONE?

### TEAM LEAD REVIEW (lead decisions on d3b548f, 2026-11-22)
| Item | Decision | Done in |
|---|---|---|
| F7-9 TEAM NOTE | approved: catch-all "This page does not exist" with the gloss as written, F1 PageState-style error card, Playwright test of an unknown path and each unbuilt V28b path | catch-all commit below |
| F7-11 | a browser resource 404 that is the API's honest answer is NOT a console-error failure, provided the page renders its stated state; the test asserts the state text. Any JS error or uncaught rejection still fails | `app/e2e/f7-states.spec.ts` |
| Q1 (F7-5 V23) | (b): extend `b2p reproduce` to print the three facts it verifies (data.lock sha verified, n draws and seed, outputs match published run_hash). D7 copy "answers.json matches" becomes "outputs match published run_hash" (copy change approved). Add `make reproduce RUN=<id>` | Q1 commit |
| Q2 (F7-5 V26) | (a): the run manifest records the analyses the run computed (registered analysis ids, empty if none); D7 lists from the run only, never from the frame. After Q1, tests first, engine perf before/after (should be nil) | Q2 commit |
| F7-7 | goes to V28b (V30 session) | not F7 |
| F7-8, F7-10, F7-6 per-field check | re-run after V27-static merges; the lead says when | pending |

### F7-9 and F7-11 (2026-11-22)
- F7-9: `app/src/data/NotFound.tsx` (lazy chunk) is the `*` route in `app/src/App.tsx`: links to the home page and How it works (shell labels), then a Card with the h1 and gloss from vocab `terms.page_not_found` (`engine/b2p/vocab.yaml`, regenerated `vocab.ts` and `docs/glossary.md`). Tests first: `app/src/routes/routes.test.tsx` (4 new, red before the route), `app/e2e/f7-states.spec.ts` (unknown path, a deep unknown path, W4, W4b, W7/W8 settings; both projects). The ARCH-17 validator bundle bundles the whole VOCAB: 14287 B gz on HEAD, 14335 with the entry (+48); `app/perf-budget.json` re-measured with a note. The first route does not carry it.
- F7-11: `app/e2e/f7-states.spec.ts` mocks the API's 404 for a missing draft on W2 and M8 review, asserts the no-draft state text, and fails on any console error except the browser's own "status of 404" resource line, and on any page error. Run: 14 passed on ports 4791, 8791, 8792 (`worktrees/F7-evidence/f7-states.log`).

### Q1: b2p reproduce facts and make reproduce RUN= (2026-11-22)
- Tests first (red, then green): `engine/tests/test_cli_run.py` (the three printed lines; lock_sha is compared and named on a mismatch) and `engine/tests/test_make_reproduce.py` (RUN=<folder> reproduces and prints the lines; an unknown RUN fails naming it).
- `engine/b2p/runs.py`: `ReproduceReport` gains draws, seed, lock_sha, run_hash; `reproduce` also compares the re-run's lock_sha with the run's (when the run recorded one). `reproduce_from_atoms` opens no store and remakes no run_hash, so it reports neither as verified. `engine/b2p/cli.py`: on a match prints `data.lock <sha> verified` (only when compared), `<n> simulated futures, seed <s>` (vocab term, never "draws"), `outputs match published run_hash <hash>`, then the old summary line. A fact not checked is not printed.
- `Makefile`: `make reproduce RUN=<run id under workspace/runs or a run folder>`; no RUN keeps the newest run. D7 copy: "outputs match published run_hash" (`app/src/content/reproduce.ts`).
- Feature gate: `repro_run` and `repro_one_command` check `make reproduce` with `$(RUN)`, so both are now built: D7/M12 show the RUN command, the three output lines and "Same answer"; D1 shows "Run every number yourself, with no AI model and no account." `app/src/pages/public/pages.test.tsx` updated to the built state. The figma build already showed every feature, so the pixel gate is not affected.
- Perf: the only engine cost is one string compare per reproduce; no simulation stage changed, so no bench delta to measure (bench not run).
- F7-12 (new, needs a lead decision before this merges): on a fresh clone the D7 command list (clone, cd, `make setup`, `make reproduce RUN=<id>`) cannot succeed. `make setup` fetches no data (`Makefile:21-31`), the run folder lives in `workspace/runs` (never in the repo), and reproduce refuses missing inputs. So "with one command" (D7 title) and the D1 line are not yet true for a judge. Options: (a) D7 adds `make fetch-sample` and a published run folder (V27-static or a release asset) before the reproduce line; (b) keep repro_run built but `repro_one_command` off until (a) exists (needs a stricter check in `features.ts`); (c) accept as is.

### Q2: the run records its analyses; D7 lists them from the run (2026-11-22)
- Tests first (red, then green): `engine/tests/test_analyses.py` (`analyses.ref` id@version, KeyError for an unregistered id; the manifest field defaults to [] and refuses a value that is not id@semver), `engine/tests/test_cli_run.py` (a 1.x run lists `tornado_oat@1.0.0`), `engine/tests/test_v21_run_v2.py` (a 2.x run lists none), `app/src/data/source.test.ts` (run.json analyses parsed, absent reads as [], malformed refused), `app/src/pages/public/pages.test.tsx` (no analyses: repro_analyses stays under NOT DONE; a run's own list shows "tornado_oat v1.0.0" and none of the frame's rows).
- Engine: `engine/b2p/manifests.py` `AnalysisRef` and `RunManifest.analyses` (default [], metadata, not in run_hash; `docs/schemas/run-manifest.schema.json` regenerated); `engine/b2p/analyses.py` `ref()`; `engine/b2p/runs.py` writes `[]` for a 2.x run and `["tornado_oat@1.0.0"]` for a 1.x run (the one-at-a-time tornado is the only registered analysis any run computes today; Sobol and MASE run in no run yet).
- App: `RunUnit.analyses` (`app/src/data/source.ts`); `Reproduce.tsx` lists the run's own analyses outside figma mode (figma mode keeps the frame for the pixel gate). `features.ts` repro_analyses now checks the manifest field (was: protocol.yaml contains sobol_saltelli_jansen, which never matched), so the feature is built; a run with none keeps it under NOT DONE.
- Tests run: the 13 engine and API test files that read run manifests or the schema, 276 passed, 1 skipped (`worktrees/F7-evidence/q2-tests.log`); openapi.json and types.ts regenerated (the one new field).
- Perf: the added work per run is one `ref()` and one pydantic string check, 2.17 us (timeit, 200,000 calls); `b2p.analyses` imports only modules runs.py already loads. No stage changed, so no bench run (nil by construction).
- Open: the real public DataSource (V27-static) must carry `analyses` from the manifest into run.json; until then the field is [] in every fixture, so D7 shows none.

### F7-12 (b) (lead decision 2026-11-22: never show a claim that is not true)
- `app/src/content/features.ts`: repro_one_command now checks the recorded fresh-clone walk (`docs/reports/v2/fresh-clone-reproduce.md` holding "fresh clone reproduce: matches"), so the D7 "one command" title and the D1 "Run every number yourself" line are off until (a) is proven. repro_run stays built (the RUN command, the three output lines, "Same answer"). `app/src/pages/public/pages.test.tsx` asserts both are off.
- (a) is the next item: `make fetch-sample` from data.lock URLs with sha checks, `make reproduce RUN=` taking the published run folder, a timed fresh-clone walk under worktrees/, then the record file turns the claim on.

### F7-12 (a): blocked before any download (2026-11-22, facts only, nothing fetched)
- The real Alachua 2.x run (500f9017..., 26 outputs, 29 MB folder) pins 30 layer snapshots, the parcels table and a store ceiling sha. A fresh `b2p data fetch` must give those same bytes, or `b2p reproduce` refuses ("inputs changed").
- Statewide downloads in the chain: parcels-fgio reads the FGIO statewide Parcels.gdb (10 GB in the data folder); nal-prior-dor is the statewide 2023F zip (872,655,425 bytes, a one-time written OK of 2026-11-09, `layers/nal-prior-dor/manifest.yaml:37`). Both are over 100 MB and statewide.
- Live services re-served on each fetch (parcels-fgio-rest, zoning-verified, flood-nfhl, transit-ntad, zoning-proxy, NFIP API): their bytes change with every edit upstream, so a later fetch is not expected to match the run's shas.
- No published run folder exists: V27-static `make publish` ships runs/<id>/run.json (Figures and bundle, not the run folder or atoms) and is refused while k is null in `assumptions/publish.yaml`; the V34 release withholds parcel, NAL, SDF and "atom" layers (`engine/b2p/release.py` withheld prefixes, SHIPPABLE_LAYERS has 13 layers, no parcels).
- So "clone, cd, make setup, make fetch-sample, make reproduce RUN=" cannot match a real run on a fresh clone without a lead decision on data. Question sent to the lead; repro_one_command stays off.

### F7-12 (C) (lead decision 2026-11-22, copy approved)
- D7/M12 (production copy): the terminal lists clone, cd, `make setup`, `make reproduce-sample` (new feature repro_sample, check: the Makefile target), then `make reproduce RUN=<id>` with its three output lines. Under it two lines: the sample works on a fresh clone, downloads nothing and its numbers are synthetic, not this run's; the RUN command needs the run folder and the Alachua data, fetched first, and a live-service layer can change upstream, so the command then refuses and names each changed input. repro_one_command stays off. Test first: `app/src/pages/public/pages.test.tsx` (red, then green).
- TEAM LEAD (open, licence): (A) shipping a published run's derived atom tables, replay file and manifest (about 29 MB for the Alachua 2.x run) as a release asset, so `b2p reproduce --from-atoms` works on a fresh clone. The atoms derive from parcel and NAL data that the V34 release withholds; the call is the team lead's with counsel. Also on the release checklist.

### F7-12 (C) fresh-clone proof (2026-11-22 18:14 EST)
- `git clone --branch v3/F7` of the local repository into `worktrees/F7-fresh` at 736be12 (no data folder, B2P_DATA_DIR and B2P_WORKSPACE unset), then `make setup` and `make reproduce-sample`: both exit 0. reproduce-sample printed "1,000 simulated futures, seed 42", "outputs match published run_hash 9102e499...e50f5" and "reproduce: run 9102e499... matches (20 output hashes compared)"; no data.lock line, since the synthetic store records none. After the walk the clone still had no `data/` folder.
- Wall times (`/usr/bin/time -p`, load average 34 falling to 27 on 8 cores): clone 1.14 s, `make setup` 5.65 s, `make reproduce-sample` 42.35 s. Setup was warm: the uv cache, the pnpm store and Playwright chromium 1243 were already on this Mac, so nothing large was downloaded. A first setup on a new machine downloads those and takes longer (not measured). Log: `worktrees/F7-evidence/fresh-clone.log`.
- Main issues seen after the rebase on main 9bd3ace, not from F7 and not fixed here: `app/src/api/vocab-literals.test.ts` fails on `app/src/pages/compare/exports.ts:26,29,34` (vocab labels typed outside vocab.ts, V27-static 10ee19b); `docs/schemas/layer-manifest.schema.json` is stale against `engine/b2p/manifests.py` (source_files, V20-vac a8cc12e).

### Checker fixes on beb1c94 (2026-11-22)
- REAL: the first-route JS was 92,847 B gz against the 92,160 cap (base 9bd3ace 92,103). Cause, bisected with production builds and `scripts/perf-bytes.mjs` measureDist: the lazy catch-all chunk shared PageState and kit/Card with the entry, so the bundler split Card, Panel, refusalTitle and laterField into chunks of their own (the entry shrank 705 B, the split chunks added 1,449 B). Without the route F7 was 92,095 B (-8 B). Importing content/shell from NotFound still split laterField (+121 B); passing SHELL in from App.tsx split context (+551 B). Fix: NotFound imports no first-route-only module and copies its three link labels (a routes test checks them against SHELL); first route 92,146 B, +43 B over base, cap not raised. `app/perf-budget.json` note corrected (it said the first route was not affected).
- LOW: `pages.test.tsx` now asserts the sample note says "not this run's".
- LOW: the D7 terminal shows the CLI's fourth line "reproduce: run <id> matches", and a note says the page shortens hashes and leaves out the count of output hashes compared.

### Masks (item 9)
masks.json on main: 330 entries, 155 large_area; none PENDING. Every entry has an approver and date (team lead 2026-11-02, -06, -08, -09, -14; project lead 2026-11-08, -09 rulings). Per frame: d1 14, d2 76, d2-loading 41, d2-zoom200 2, d2b 6, d2c 54, d3 2, d5 2, d8 12, m2 2, m3 16, m8 1, m10 12, m12 10, m13 14, m16 11, spec-focus-states 4, w2 1, w3 8, w3c 2, w3d 2, w3e 2, w6 2, components 34. The full table (frame, theme, area_pct, large_area, reason, approver, date) is below.

| Frame | Theme | area_pct | large_area | Kind | Reason | Approved by | Date |
| --- | --- | --- | --- | --- | --- | --- | --- |
| d2b | light | None | False | build-note | D2b change column: 12 px right padding in code; change-cell text boxes exempt from the +-1 px x check only (y, w, h, type and colour still checked). | team lead 2026-11-09 | 2026-11-09 |
| d2b | light | None | False | build-note | D2b Monroe row: add bottom divider + 12 px gap before the footer; the footer region is checked with the measured y offset. | team lead 2026-11-09 | 2026-11-09 |
| d3 | light | None | False | build-note | D3 "What we could not check": 12 px stack gap; paragraph text nodes exempt from string equality (text comes from Figure.cannot_say); font, size, weight, line height and letter spacing still checked. | project lead 2026-11-09 (RUNBOOK §5.0 BN-3 pre-approved; F3 lead rulings) | 2026-11-09 |
| d2b | dark | None | False | build-note | D2b change column: 12 px right padding in code; change-cell text boxes exempt from the +-1 px x check only (y, w, h, type and colour still checked). | team lead 2026-11-09 | 2026-11-09 |
| d2b | dark | None | False | build-note | D2b Monroe row: add bottom divider + 12 px gap before the footer; the footer region is checked with the measured y offset. | team lead 2026-11-09 | 2026-11-09 |
| d3 | dark | None | False | build-note | D3 "What we could not check": 12 px stack gap; paragraph text nodes exempt from string equality (text comes from Figure.cannot_say); font, size, weight, line height and letter spacing still checked. | project lead 2026-11-09 (RUNBOOK §5.0 BN-3 pre-approved; F3 lead rulings) | 2026-11-09 |
| spec-focus-states | light | None | False | colour | ARCH-21 FA4: accent ring fails 1.4.11 (11-ARCHITECTURE:68, --accent on ramp-5 1.35:1 light / 1.02:1 dark) | team lead | 2026-11-02 |
| spec-focus-states | dark | None | False | colour | ARCH-21 FA4: accent ring fails 1.4.11 (11-ARCHITECTURE:68, --accent on ramp-5 1.35:1 light / 1.02:1 dark) | team lead | 2026-11-02 |
| component:stamp--kind-passed | dark | 2.72 | False | pixel | Figma export half-row: the 30.5 px stamp ends on a half pixel; the REST PNG writes the last row at partial alpha, Chromium's half row differs in coverage (team lead ruling 3b, 2026-11-06) | team lead | 2026-11-06 |
| component:stamp--kind-estimate | dark | 2.98 | False | pixel | Figma export half-row: the 30.5 px stamp ends on a half pixel; the REST PNG writes the last row at partial alpha, Chromium's half row differs in coverage (team lead ruling 3b, 2026-11-06) | team lead | 2026-11-06 |
| component:stamp--kind-proxy | light | 7.84 | True | pixel | Figma dash raster: Figma steps the dashes of a dashed stamp in 3 px groups along the top and bottom rows; the build's dasharray (stampDash.ts) is continuous, so the dash ends fall on other pixels (team lead ruling 3c, 20 | team lead | 2026-11-06 |
| component:stamp--kind-illustrative | light | 10.19 | True | pixel | Figma dash raster: Figma steps the dashes of a dashed stamp in 3 px groups along the top and bottom rows; the build's dasharray (stampDash.ts) is continuous, so the dash ends fall on other pixels (team lead ruling 3c, 20 | team lead | 2026-11-06 |
| component:stamp--kind-illustrative | dark | 7.91 | True | pixel | Figma dash raster: Figma steps the dashes of a dashed stamp in 3 px groups along the top and bottom rows; the build's dasharray (stampDash.ts) is continuous, so the dash ends fall on other pixels (team lead ruling 3c, 20 | team lead | 2026-11-06 |
| component:stamp--kind-not-backtested | light | 7.88 | True | pixel | Figma dash raster: Figma steps the dashes of a dashed stamp in 3 px groups along the top and bottom rows; the build's dasharray (stampDash.ts) is continuous, so the dash ends fall on other pixels (team lead ruling 3c, 20 | team lead | 2026-11-06 |
| component:stamp--kind-not-backtested | dark | 4.4 | False | pixel | Figma dash raster: Figma steps the dashes of a dashed stamp in 3 px groups along the top and bottom rows; the build's dasharray (stampDash.ts) is continuous, so the dash ends fall on other pixels (team lead ruling 3c, 20 | team lead | 2026-11-06 |
| component:stamp | light | 1.94 | False | pixel | Figma dash raster: Figma steps the dashes of a dashed stamp in 3 px groups along the top and bottom rows; the build's dasharray (stampDash.ts) is continuous, so the dash ends fall on other pixels (team lead ruling 3c, 20 | team lead | 2026-11-06 |
| component:icon-chart | dark | 3.11 | False | pixel | icon-chart dark: stroke anti-aliasing at 7 pixels over the 2% icon cap (3.11%); the guard holds on every other pixel (team lead ruling 3d, 2026-11-06) | team lead | 2026-11-06 |
| spec-focus-states | light | 0.4 | False | pixel | Figma export half-row: the Spec frame is 246.5 px tall; the REST PNG writes row 246 at partial alpha over the canvas, the 247 px capture renders it whole (team lead ruling 3b, 2026-11-06) | team lead | 2026-11-06 |
| spec-focus-states | dark | 0.4 | False | pixel | Figma export half-row: the Spec frame is 246.5 px tall; the REST PNG writes row 246 at partial alpha over the canvas, the 247 px capture renders it whole (team lead ruling 3b, 2026-11-06) | team lead | 2026-11-06 |
| component:stamp | light | 1.31 | False | pixel | Figma export half-row: the solid 30.5 px Passed (y 58.5) and Estimate (y 143.5) stamps of the light set sheet start and end on half pixels; the REST PNG writes those rows at partial alpha, Chromium's half rows differ in  | team lead | 2026-11-06 |
| component:source-marker | light | 0.62 | False | pixel | Source marker light: anti-aliasing at 2 pixels of the circle edge (team lead ruling 2c, 2026-11-06) | team lead | 2026-11-06 |
| d1 | light | None | False | build-condition | build condition final-approval.md:105 | team lead 2026-11-08 | 2026-11-08 |
| d1 | light | None | False | build-condition | build condition final-approval.md:105 | team lead 2026-11-08 | 2026-11-08 |
| d1 | dark | None | False | build-condition | build condition final-approval.md:105 | team lead 2026-11-08 | 2026-11-08 |
| d1 | dark | None | False | build-condition | build condition final-approval.md:105 | team lead 2026-11-08 | 2026-11-08 |
| d1 | light | None | False | pixel | D1 Counties map context (out-of-state outlines): the Figma vector has no geometry in the repo (V06 flMapData context is empty), so the build draws no shape there; the keyed box keeps its geometry check (Session F2, TEAM  | team lead 2026-11-08 | 2026-11-08 |
| d1 | dark | None | False | pixel | D1 Counties map context (out-of-state outlines): the Figma vector has no geometry in the repo (V06 flMapData context is empty), so the build draws no shape there; the keyed box keeps its geometry check (Session F2, TEAM  | team lead 2026-11-08 | 2026-11-08 |
| d1 | light | None | False | pixel | V06 county geometry, Figma vector simplified | project lead 2026-11-08 (STATUS F2r pixel items) | 2026-11-08 |
| d1 | light | None | False | pixel | V06 county geometry, Figma vector simplified | project lead 2026-11-08 (STATUS F2r pixel items) | 2026-11-08 |
| d1 | light | None | False | pixel | V06 county geometry, Figma vector simplified | project lead 2026-11-08 (STATUS F2r pixel items) | 2026-11-08 |
| m12 | light | None | False | pixel | Figma frame slip (F2 item 17) | project lead 2026-11-08 (STATUS F2r pixel items) | 2026-11-08 |
| m12 | light | None | False | pixel | Figma frame slip (F2 item 17) | project lead 2026-11-08 (STATUS F2r pixel items) | 2026-11-08 |
| m12 | light | None | False | pixel | D5 icon | project lead 2026-11-08 (STATUS F2r pixel items) | 2026-11-08 |
| m12 | light | None | False | pixel | D5 icon | project lead 2026-11-08 (STATUS F2r pixel items) | 2026-11-08 |
| m12 | light | None | False | pixel | D5 icon | project lead 2026-11-08 (STATUS F2r pixel items) | 2026-11-08 |
| d1 | dark | None | False | pixel | V06 county geometry, Figma vector simplified | project lead 2026-11-08 (STATUS F2r pixel items) | 2026-11-08 |
| d1 | dark | None | False | pixel | V06 county geometry, Figma vector simplified | project lead 2026-11-08 (STATUS F2r pixel items) | 2026-11-08 |
| d1 | dark | None | False | pixel | V06 county geometry, Figma vector simplified | project lead 2026-11-08 (STATUS F2r pixel items) | 2026-11-08 |
| m12 | dark | None | False | pixel | Figma frame slip (F2 item 17) | project lead 2026-11-08 (STATUS F2r pixel items) | 2026-11-08 |
| m12 | dark | None | False | pixel | Figma frame slip (F2 item 17) | project lead 2026-11-08 (STATUS F2r pixel items) | 2026-11-08 |
| m12 | dark | None | False | pixel | D5 icon | project lead 2026-11-08 (STATUS F2r pixel items) | 2026-11-08 |
| m12 | dark | None | False | pixel | D5 icon | project lead 2026-11-08 (STATUS F2r pixel items) | 2026-11-08 |
| m12 | dark | None | False | pixel | D5 icon | project lead 2026-11-08 (STATUS F2r pixel items) | 2026-11-08 |
| d1 | light | None | False | pixel | V06 county geometry, Figma vector simplified | project lead 2026-11-08 (STATUS F2r pixel items 2) | 2026-11-08 |
| d1 | dark | None | False | pixel | V06 county geometry, Figma vector simplified | project lead 2026-11-08 (STATUS F2r pixel items 2) | 2026-11-08 |
| w3 | light | None | False | pixel | design gap: no frame draws a reviewer input (lead decision 2026-11-08) | team lead 2026-11-08 | 2026-11-08 |
| w3 | dark | None | False | pixel | design gap: no frame draws a reviewer input (lead decision 2026-11-08) | team lead 2026-11-08 | 2026-11-08 |
| w3c | light | None | False | pixel | design gap: no frame draws a reviewer input (lead decision 2026-11-08) | team lead 2026-11-08 | 2026-11-08 |
| w3c | dark | None | False | pixel | design gap: no frame draws a reviewer input (lead decision 2026-11-08) | team lead 2026-11-08 | 2026-11-08 |
| w3d | light | None | False | pixel | design gap: no frame draws a reviewer input (lead decision 2026-11-08) | team lead 2026-11-08 | 2026-11-08 |
| w3d | dark | None | False | pixel | design gap: no frame draws a reviewer input (lead decision 2026-11-08) | team lead 2026-11-08 | 2026-11-08 |
| w3e | light | None | False | pixel | design gap: no frame draws a reviewer input (lead decision 2026-11-08) | team lead 2026-11-08 | 2026-11-08 |
| w3e | dark | None | False | pixel | design gap: no frame draws a reviewer input (lead decision 2026-11-08) | team lead 2026-11-08 | 2026-11-08 |
| w6 | light | None | False | pixel | build condition (final-approval.md:35 and :105): the W6 strip is drawn from W6's own run values (state[] p10, median, p90) with value ticks, never D2's strip, so it cannot match the drawn 20-dot strip | team lead 2026-11-08 | 2026-11-08 |
| w6 | dark | None | False | pixel | build condition (final-approval.md:35 and :105): the W6 strip is drawn from W6's own run values (state[] p10, median, p90) with value ticks, never D2's strip, so it cannot match the drawn 20-dot strip | team lead 2026-11-08 | 2026-11-08 |
| w2 | light | None | False | pixel | text-driven layout shift: job-tray clock icon dx -0.8 (TW-w2-light tray geometry) | team lead 2026-11-08 | 2026-11-08 |
| w3 | light | None | False | pixel | pill follows text-driven Review bar, +2 px (lead decision "F5r w3 pill mask", 2026-11-08) | team lead 2026-11-08 | 2026-11-08 |
| w3 | dark | None | False | pixel | sub-pixel snap: R-15 chip at y 216.5 | team lead 2026-11-08 | 2026-11-08 |
| m8 | light | None | False | pixel | sub-pixel snap: Workbench tag at y 17.5 | team lead 2026-11-08 | 2026-11-08 |
| w3 | light | None | False | pixel | sub-pixel snap: Approve A top edge at y 565.5 | team lead 2026-11-08 | 2026-11-08 |
| w3 | light | None | False | pixel | sub-pixel snap: R-15 chip at y 216.5 | team lead 2026-11-08 | 2026-11-08 |
| w3 | light | None | False | pixel | sub-pixel snap: Read checkbox tick at 895.5,538.5 | team lead 2026-11-08 | 2026-11-08 |
| w3 | light | None | False | pixel | text-driven Pending pill right end (Frame[1] dw -4.3) | team lead 2026-11-08 | 2026-11-08 |
| d2 | light | None | True | pixel | V06 county geometry (cb_2025 display build) differs from the Figma county vector | team lead 2026-11-09 | 2026-11-09 |
| d2 | light | None | True | pixel | V06 county geometry (cb_2025 display build) differs from the Figma county vector | team lead 2026-11-09 | 2026-11-09 |
| d2 | light | None | True | pixel | V06 county geometry (cb_2025 display build) differs from the Figma county vector | team lead 2026-11-09 | 2026-11-09 |
| d2 | light | None | True | pixel | V06 county geometry (cb_2025 display build) differs from the Figma county vector | team lead 2026-11-09 | 2026-11-09 |
| d2 | light | None | True | pixel | V06 county geometry (cb_2025 display build) differs from the Figma county vector | team lead 2026-11-09 | 2026-11-09 |
| d2 | light | None | True | pixel | V06 county geometry (cb_2025 display build) differs from the Figma county vector | team lead 2026-11-09 | 2026-11-09 |
| d2 | light | None | True | pixel | V06 county geometry (cb_2025 display build) differs from the Figma county vector | team lead 2026-11-09 | 2026-11-09 |
| d2 | light | None | True | pixel | V06 county geometry (cb_2025 display build) differs from the Figma county vector | team lead 2026-11-09 | 2026-11-09 |
| d2 | light | None | True | pixel | V06 county geometry (cb_2025 display build) differs from the Figma county vector | team lead 2026-11-09 | 2026-11-09 |
| d2 | light | None | True | pixel | V06 county geometry (cb_2025 display build) differs from the Figma county vector | team lead 2026-11-09 | 2026-11-09 |
| d2 | light | None | True | pixel | V06 county geometry (cb_2025 display build) differs from the Figma county vector | team lead 2026-11-09 | 2026-11-09 |
| d2 | light | None | True | pixel | V06 county geometry (cb_2025 display build) differs from the Figma county vector | team lead 2026-11-09 | 2026-11-09 |
| d2 | light | None | True | pixel | V06 county geometry (cb_2025 display build) differs from the Figma county vector | team lead 2026-11-09 | 2026-11-09 |
| d2 | light | None | True | pixel | V06 county geometry (cb_2025 display build) differs from the Figma county vector | team lead 2026-11-09 | 2026-11-09 |
| d2 | light | None | True | pixel | V06 county geometry (cb_2025 display build) differs from the Figma county vector | team lead 2026-11-09 | 2026-11-09 |
| d2 | light | None | True | pixel | V06 county geometry (cb_2025 display build) differs from the Figma county vector | team lead 2026-11-09 | 2026-11-09 |
| d2 | dark | None | True | pixel | V06 county geometry (cb_2025 display build) differs from the Figma county vector | team lead 2026-11-09 | 2026-11-09 |
| d2 | dark | None | True | pixel | V06 county geometry (cb_2025 display build) differs from the Figma county vector | team lead 2026-11-09 | 2026-11-09 |
| d2 | dark | None | True | pixel | V06 county geometry (cb_2025 display build) differs from the Figma county vector | team lead 2026-11-09 | 2026-11-09 |
| d2 | dark | None | True | pixel | V06 county geometry (cb_2025 display build) differs from the Figma county vector | team lead 2026-11-09 | 2026-11-09 |
| d2 | dark | None | True | pixel | V06 county geometry (cb_2025 display build) differs from the Figma county vector | team lead 2026-11-09 | 2026-11-09 |
| d2 | dark | None | True | pixel | V06 county geometry (cb_2025 display build) differs from the Figma county vector | team lead 2026-11-09 | 2026-11-09 |
| d2 | dark | None | True | pixel | V06 county geometry (cb_2025 display build) differs from the Figma county vector | team lead 2026-11-09 | 2026-11-09 |
| d2 | dark | None | True | pixel | V06 county geometry (cb_2025 display build) differs from the Figma county vector | team lead 2026-11-09 | 2026-11-09 |
| d2 | dark | None | True | pixel | V06 county geometry (cb_2025 display build) differs from the Figma county vector | team lead 2026-11-09 | 2026-11-09 |
| d2 | dark | None | True | pixel | V06 county geometry (cb_2025 display build) differs from the Figma county vector | team lead 2026-11-09 | 2026-11-09 |
| d2 | dark | None | True | pixel | V06 county geometry (cb_2025 display build) differs from the Figma county vector | team lead 2026-11-09 | 2026-11-09 |
| d2 | dark | None | True | pixel | V06 county geometry (cb_2025 display build) differs from the Figma county vector | team lead 2026-11-09 | 2026-11-09 |
| d2 | dark | None | True | pixel | V06 county geometry (cb_2025 display build) differs from the Figma county vector | team lead 2026-11-09 | 2026-11-09 |
| d2 | dark | None | True | pixel | V06 county geometry (cb_2025 display build) differs from the Figma county vector | team lead 2026-11-09 | 2026-11-09 |
| d2 | dark | None | True | pixel | V06 county geometry (cb_2025 display build) differs from the Figma county vector | team lead 2026-11-09 | 2026-11-09 |
| d2 | dark | None | True | pixel | V06 county geometry (cb_2025 display build) differs from the Figma county vector | team lead 2026-11-09 | 2026-11-09 |
| d2c | light | None | True | pixel | V06 county geometry (cb_2025 display build) differs from the Figma county vector | team lead 2026-11-09 | 2026-11-09 |
| d2c | light | None | True | pixel | V06 county geometry (cb_2025 display build) differs from the Figma county vector | team lead 2026-11-09 | 2026-11-09 |
| d2c | light | None | True | pixel | V06 county geometry (cb_2025 display build) differs from the Figma county vector | team lead 2026-11-09 | 2026-11-09 |
| d2c | light | None | True | pixel | V06 county geometry (cb_2025 display build) differs from the Figma county vector | team lead 2026-11-09 | 2026-11-09 |
| d2c | light | None | True | pixel | V06 county geometry (cb_2025 display build) differs from the Figma county vector | team lead 2026-11-09 | 2026-11-09 |
| d2c | light | None | True | pixel | V06 county geometry (cb_2025 display build) differs from the Figma county vector | team lead 2026-11-09 | 2026-11-09 |
| d2c | light | None | True | pixel | V06 county geometry (cb_2025 display build) differs from the Figma county vector | team lead 2026-11-09 | 2026-11-09 |
| d2c | light | None | True | pixel | V06 county geometry (cb_2025 display build) differs from the Figma county vector | team lead 2026-11-09 | 2026-11-09 |
| d2c | light | None | True | pixel | V06 county geometry (cb_2025 display build) differs from the Figma county vector | team lead 2026-11-09 | 2026-11-09 |
| d2c | light | None | True | pixel | V06 county geometry (cb_2025 display build) differs from the Figma county vector | team lead 2026-11-09 | 2026-11-09 |
| d2c | light | None | True | pixel | V06 county geometry (cb_2025 display build) differs from the Figma county vector | team lead 2026-11-09 | 2026-11-09 |
| d2c | light | None | True | pixel | V06 county geometry (cb_2025 display build) differs from the Figma county vector | team lead 2026-11-09 | 2026-11-09 |
| d2c | light | None | True | pixel | V06 county geometry (cb_2025 display build) differs from the Figma county vector | team lead 2026-11-09 | 2026-11-09 |
| d2c | light | None | True | pixel | V06 county geometry (cb_2025 display build) differs from the Figma county vector | team lead 2026-11-09 | 2026-11-09 |
| d2c | light | None | True | pixel | V06 county geometry (cb_2025 display build) differs from the Figma county vector | team lead 2026-11-09 | 2026-11-09 |
| d2c | light | None | True | pixel | V06 county geometry (cb_2025 display build) differs from the Figma county vector | team lead 2026-11-09 | 2026-11-09 |
| d2c | dark | None | True | pixel | V06 county geometry (cb_2025 display build) differs from the Figma county vector | team lead 2026-11-09 | 2026-11-09 |
| d2c | dark | None | True | pixel | V06 county geometry (cb_2025 display build) differs from the Figma county vector | team lead 2026-11-09 | 2026-11-09 |
| d2c | dark | None | True | pixel | V06 county geometry (cb_2025 display build) differs from the Figma county vector | team lead 2026-11-09 | 2026-11-09 |
| d2c | dark | None | True | pixel | V06 county geometry (cb_2025 display build) differs from the Figma county vector | team lead 2026-11-09 | 2026-11-09 |
| d2c | dark | None | True | pixel | V06 county geometry (cb_2025 display build) differs from the Figma county vector | team lead 2026-11-09 | 2026-11-09 |
| d2c | dark | None | True | pixel | V06 county geometry (cb_2025 display build) differs from the Figma county vector | team lead 2026-11-09 | 2026-11-09 |
| d2c | dark | None | True | pixel | V06 county geometry (cb_2025 display build) differs from the Figma county vector | team lead 2026-11-09 | 2026-11-09 |
| d2c | dark | None | True | pixel | V06 county geometry (cb_2025 display build) differs from the Figma county vector | team lead 2026-11-09 | 2026-11-09 |
| d2c | dark | None | True | pixel | V06 county geometry (cb_2025 display build) differs from the Figma county vector | team lead 2026-11-09 | 2026-11-09 |
| d2c | dark | None | True | pixel | V06 county geometry (cb_2025 display build) differs from the Figma county vector | team lead 2026-11-09 | 2026-11-09 |
| d2c | dark | None | True | pixel | V06 county geometry (cb_2025 display build) differs from the Figma county vector | team lead 2026-11-09 | 2026-11-09 |
| d2c | dark | None | True | pixel | V06 county geometry (cb_2025 display build) differs from the Figma county vector | team lead 2026-11-09 | 2026-11-09 |
| d2c | dark | None | True | pixel | V06 county geometry (cb_2025 display build) differs from the Figma county vector | team lead 2026-11-09 | 2026-11-09 |
| d2c | dark | None | True | pixel | V06 county geometry (cb_2025 display build) differs from the Figma county vector | team lead 2026-11-09 | 2026-11-09 |
| d2c | dark | None | True | pixel | V06 county geometry (cb_2025 display build) differs from the Figma county vector | team lead 2026-11-09 | 2026-11-09 |
| d2c | dark | None | True | pixel | V06 county geometry (cb_2025 display build) differs from the Figma county vector | team lead 2026-11-09 | 2026-11-09 |
| d2-loading | light | None | True | pixel | V06 county geometry (cb_2025 display build) differs from the Figma county vector | team lead 2026-11-09 | 2026-11-09 |
| d2-loading | light | None | True | pixel | V06 county geometry (cb_2025 display build) differs from the Figma county vector | team lead 2026-11-09 | 2026-11-09 |
| d2-loading | light | None | True | pixel | V06 county geometry (cb_2025 display build) differs from the Figma county vector | team lead 2026-11-09 | 2026-11-09 |
| d2-loading | light | None | True | pixel | V06 county geometry (cb_2025 display build) differs from the Figma county vector | team lead 2026-11-09 | 2026-11-09 |
| d2-loading | light | None | True | pixel | V06 county geometry (cb_2025 display build) differs from the Figma county vector | team lead 2026-11-09 | 2026-11-09 |
| d2-loading | light | None | True | pixel | V06 county geometry (cb_2025 display build) differs from the Figma county vector | team lead 2026-11-09 | 2026-11-09 |
| d2-loading | light | None | True | pixel | V06 county geometry (cb_2025 display build) differs from the Figma county vector | team lead 2026-11-09 | 2026-11-09 |
| d2-loading | light | None | True | pixel | V06 county geometry (cb_2025 display build) differs from the Figma county vector | team lead 2026-11-09 | 2026-11-09 |
| d2-loading | light | None | True | pixel | V06 county geometry (cb_2025 display build) differs from the Figma county vector | team lead 2026-11-09 | 2026-11-09 |
| d2-loading | light | None | True | pixel | V06 county geometry (cb_2025 display build) differs from the Figma county vector | team lead 2026-11-09 | 2026-11-09 |
| d2-loading | light | None | True | pixel | V06 county geometry (cb_2025 display build) differs from the Figma county vector | team lead 2026-11-09 | 2026-11-09 |
| d2-loading | light | None | True | pixel | V06 county geometry (cb_2025 display build) differs from the Figma county vector | team lead 2026-11-09 | 2026-11-09 |
| d2-loading | light | None | True | pixel | V06 county geometry (cb_2025 display build) differs from the Figma county vector | team lead 2026-11-09 | 2026-11-09 |
| d2-loading | light | None | True | pixel | V06 county geometry (cb_2025 display build) differs from the Figma county vector | team lead 2026-11-09 | 2026-11-09 |
| d2-loading | light | None | True | pixel | V06 county geometry (cb_2025 display build) differs from the Figma county vector | team lead 2026-11-09 | 2026-11-09 |
| d2-loading | light | None | True | pixel | V06 county geometry (cb_2025 display build) differs from the Figma county vector | team lead 2026-11-09 | 2026-11-09 |
| d2-loading | dark | None | True | pixel | V06 county geometry (cb_2025 display build) differs from the Figma county vector | team lead 2026-11-09 | 2026-11-09 |
| d2-loading | dark | None | True | pixel | V06 county geometry (cb_2025 display build) differs from the Figma county vector | team lead 2026-11-09 | 2026-11-09 |
| d2-loading | dark | None | True | pixel | V06 county geometry (cb_2025 display build) differs from the Figma county vector | team lead 2026-11-09 | 2026-11-09 |
| d2-loading | dark | None | True | pixel | V06 county geometry (cb_2025 display build) differs from the Figma county vector | team lead 2026-11-09 | 2026-11-09 |
| d2-loading | dark | None | True | pixel | V06 county geometry (cb_2025 display build) differs from the Figma county vector | team lead 2026-11-09 | 2026-11-09 |
| d2-loading | dark | None | True | pixel | V06 county geometry (cb_2025 display build) differs from the Figma county vector | team lead 2026-11-09 | 2026-11-09 |
| d2-loading | dark | None | True | pixel | V06 county geometry (cb_2025 display build) differs from the Figma county vector | team lead 2026-11-09 | 2026-11-09 |
| d2-loading | dark | None | True | pixel | V06 county geometry (cb_2025 display build) differs from the Figma county vector | team lead 2026-11-09 | 2026-11-09 |
| d2-loading | dark | None | True | pixel | V06 county geometry (cb_2025 display build) differs from the Figma county vector | team lead 2026-11-09 | 2026-11-09 |
| d2-loading | dark | None | True | pixel | V06 county geometry (cb_2025 display build) differs from the Figma county vector | team lead 2026-11-09 | 2026-11-09 |
| d2-loading | dark | None | True | pixel | V06 county geometry (cb_2025 display build) differs from the Figma county vector | team lead 2026-11-09 | 2026-11-09 |
| d2-loading | dark | None | True | pixel | V06 county geometry (cb_2025 display build) differs from the Figma county vector | team lead 2026-11-09 | 2026-11-09 |
| d2-loading | dark | None | True | pixel | V06 county geometry (cb_2025 display build) differs from the Figma county vector | team lead 2026-11-09 | 2026-11-09 |
| d2-loading | dark | None | True | pixel | V06 county geometry (cb_2025 display build) differs from the Figma county vector | team lead 2026-11-09 | 2026-11-09 |
| d2-loading | dark | None | True | pixel | V06 county geometry (cb_2025 display build) differs from the Figma county vector | team lead 2026-11-09 | 2026-11-09 |
| d2-loading | dark | None | True | pixel | V06 county geometry (cb_2025 display build) differs from the Figma county vector | team lead 2026-11-09 | 2026-11-09 |
| m3 | light | None | True | pixel | V06 county geometry (cb_2025 display build) differs from the Figma county vector | team lead 2026-11-09 | 2026-11-09 |
| m3 | light | None | True | pixel | V06 county geometry (cb_2025 display build) differs from the Figma county vector | team lead 2026-11-09 | 2026-11-09 |
| m3 | light | None | True | pixel | V06 county geometry (cb_2025 display build) differs from the Figma county vector | team lead 2026-11-09 | 2026-11-09 |
| m3 | light | None | True | pixel | V06 county geometry (cb_2025 display build) differs from the Figma county vector | team lead 2026-11-09 | 2026-11-09 |
| m3 | light | None | True | pixel | V06 county geometry (cb_2025 display build) differs from the Figma county vector | team lead 2026-11-09 | 2026-11-09 |
| m3 | dark | None | True | pixel | V06 county geometry (cb_2025 display build) differs from the Figma county vector | team lead 2026-11-09 | 2026-11-09 |
| m3 | dark | None | True | pixel | V06 county geometry (cb_2025 display build) differs from the Figma county vector | team lead 2026-11-09 | 2026-11-09 |
| m3 | dark | None | True | pixel | V06 county geometry (cb_2025 display build) differs from the Figma county vector | team lead 2026-11-09 | 2026-11-09 |
| m3 | dark | None | True | pixel | V06 county geometry (cb_2025 display build) differs from the Figma county vector | team lead 2026-11-09 | 2026-11-09 |
| m3 | dark | None | True | pixel | V06 county geometry (cb_2025 display build) differs from the Figma county vector | team lead 2026-11-09 | 2026-11-09 |
| m10 | light | None | True | pixel | V06 county geometry (cb_2025 display build) differs from the Figma county vector | team lead 2026-11-09 | 2026-11-09 |
| m10 | light | None | True | pixel | V06 county geometry (cb_2025 display build) differs from the Figma county vector | team lead 2026-11-09 | 2026-11-09 |
| m10 | light | None | True | pixel | V06 county geometry (cb_2025 display build) differs from the Figma county vector | team lead 2026-11-09 | 2026-11-09 |
| m10 | light | None | True | pixel | V06 county geometry (cb_2025 display build) differs from the Figma county vector | team lead 2026-11-09 | 2026-11-09 |
| m10 | light | None | True | pixel | V06 county geometry (cb_2025 display build) differs from the Figma county vector | team lead 2026-11-09 | 2026-11-09 |
| m10 | dark | None | True | pixel | V06 county geometry (cb_2025 display build) differs from the Figma county vector | team lead 2026-11-09 | 2026-11-09 |
| m10 | dark | None | True | pixel | V06 county geometry (cb_2025 display build) differs from the Figma county vector | team lead 2026-11-09 | 2026-11-09 |
| m10 | dark | None | True | pixel | V06 county geometry (cb_2025 display build) differs from the Figma county vector | team lead 2026-11-09 | 2026-11-09 |
| m10 | dark | None | True | pixel | V06 county geometry (cb_2025 display build) differs from the Figma county vector | team lead 2026-11-09 | 2026-11-09 |
| m10 | dark | None | True | pixel | V06 county geometry (cb_2025 display build) differs from the Figma county vector | team lead 2026-11-09 | 2026-11-09 |
| m16 | light | None | True | pixel | V06 county geometry (cb_2025 display build) differs from the Figma county vector | team lead 2026-11-09 | 2026-11-09 |
| m16 | light | None | True | pixel | V06 county geometry (cb_2025 display build) differs from the Figma county vector | team lead 2026-11-09 | 2026-11-09 |
| m16 | light | None | True | pixel | V06 county geometry (cb_2025 display build) differs from the Figma county vector | team lead 2026-11-09 | 2026-11-09 |
| m16 | light | None | True | pixel | V06 county geometry (cb_2025 display build) differs from the Figma county vector | team lead 2026-11-09 | 2026-11-09 |
| m16 | light | None | True | pixel | V06 county geometry (cb_2025 display build) differs from the Figma county vector | team lead 2026-11-09 | 2026-11-09 |
| m16 | dark | None | True | pixel | V06 county geometry (cb_2025 display build) differs from the Figma county vector | team lead 2026-11-09 | 2026-11-09 |
| m16 | dark | None | True | pixel | V06 county geometry (cb_2025 display build) differs from the Figma county vector | team lead 2026-11-09 | 2026-11-09 |
| m16 | dark | None | True | pixel | V06 county geometry (cb_2025 display build) differs from the Figma county vector | team lead 2026-11-09 | 2026-11-09 |
| m16 | dark | None | True | pixel | V06 county geometry (cb_2025 display build) differs from the Figma county vector | team lead 2026-11-09 | 2026-11-09 |
| m16 | dark | None | True | pixel | V06 county geometry (cb_2025 display build) differs from the Figma county vector | team lead 2026-11-09 | 2026-11-09 |
| m2 | light | None | True | build-condition | M2 build condition: the map fits the 390 px frame (final-approval.md:105) | team lead 2026-11-09 | 2026-11-09 |
| m2 | dark | None | True | build-condition | M2 build condition: the map fits the 390 px frame (final-approval.md:105) | team lead 2026-11-09 | 2026-11-09 |
| d2 | light | None | False | pixel | Fractional Figma frame height: the PNG's last row is half transparent (alpha 128), which a screenshot cannot draw | project lead 2026-11-09 (F3 lead rulings: half-pixel row masks) | 2026-11-09 |
| d2 | dark | None | False | pixel | Fractional Figma frame height: the PNG's last row is half transparent (alpha 128), which a screenshot cannot draw | project lead 2026-11-09 (F3 lead rulings: half-pixel row masks) | 2026-11-09 |
| d2b | light | None | False | pixel | Fractional Figma frame height: the PNG's last row is half transparent (alpha 128), which a screenshot cannot draw | project lead 2026-11-09 (F3 lead rulings: half-pixel row masks) | 2026-11-09 |
| d2b | dark | None | False | pixel | Fractional Figma frame height: the PNG's last row is half transparent (alpha 128), which a screenshot cannot draw | project lead 2026-11-09 (F3 lead rulings: half-pixel row masks) | 2026-11-09 |
| d2c | light | None | False | pixel | Fractional Figma frame height: the PNG's last row is half transparent (alpha 128), which a screenshot cannot draw | project lead 2026-11-09 (F3 lead rulings: half-pixel row masks) | 2026-11-09 |
| d2c | dark | None | False | pixel | Fractional Figma frame height: the PNG's last row is half transparent (alpha 128), which a screenshot cannot draw | project lead 2026-11-09 (F3 lead rulings: half-pixel row masks) | 2026-11-09 |
| d2-zoom200 | light | None | False | pixel | Fractional Figma frame height: the PNG's last row is half transparent (alpha 128), which a screenshot cannot draw | project lead 2026-11-09 (F3 lead rulings: half-pixel row masks) | 2026-11-09 |
| d2-zoom200 | dark | None | False | pixel | Fractional Figma frame height: the PNG's last row is half transparent (alpha 128), which a screenshot cannot draw | project lead 2026-11-09 (F3 lead rulings: half-pixel row masks) | 2026-11-09 |
| m10 | light | None | False | pixel | Fractional Figma frame height: the PNG's last row is half transparent (alpha 128), which a screenshot cannot draw | project lead 2026-11-09 (F3 lead rulings: half-pixel row masks) | 2026-11-09 |
| m10 | dark | None | False | pixel | Fractional Figma frame height: the PNG's last row is half transparent (alpha 128), which a screenshot cannot draw | project lead 2026-11-09 (F3 lead rulings: half-pixel row masks) | 2026-11-09 |
| d2 | dark | None | False | pixel | 8 x 8 tile check: map county edges (V06 outline vs Figma vector) at the Florida north border, plus one Georgia county line the Figma context draws and the build does not (team lead: state outlines only) (lead ruling STAT | project lead 2026-11-09 (inside team lead F3 masks) | 2026-11-09 |
| d2 | light | None | False | pixel | 8 x 8 tile check: map county edges (V06 outline vs Figma vector) at the Florida north border, plus one Georgia county line the Figma context draws and the build does not (team lead: state outlines only) (lead ruling STAT | project lead 2026-11-09 (inside team lead F3 masks) | 2026-11-09 |
| m3 | light | None | False | pixel | 8 x 8 tile check: map county edges (V06 coast vs Figma vector) at Charlotte Harbor (lead ruling STATUS 'F3 masks round 2': kept as a mask, no Georgia/Alabama county lines drawn) | project lead 2026-11-09 (inside team lead F3 masks) | 2026-11-09 |
| d2 | light | None | False | pixel | 8 x 8 tile check: map county edges (V06 outline vs Figma vector) at the Florida north border, plus one Georgia county line the Figma context draws and the build does not (team lead: state outlines only) (lead ruling STAT | project lead 2026-11-09 (inside team lead F3 masks) | 2026-11-09 |
| d2 | light | None | False | pixel | 8 x 8 tile check: map county edge of c12071 Lee (V06 cb_2025 coast or county line vs the Figma vector) | project lead 2026-11-09 (inside team lead F3 masks; STATUS F3 masks round 3) | 2026-11-09 |
| d2 | light | None | False | pixel | 8 x 8 tile check: map county edge of c12071 Lee (V06 cb_2025 coast or county line vs the Figma vector) | project lead 2026-11-09 (inside team lead F3 masks; STATUS F3 masks round 3) | 2026-11-09 |
| d2 | light | None | False | pixel | 8 x 8 tile check: map county edge of c12071 Lee (V06 cb_2025 coast or county line vs the Figma vector) | project lead 2026-11-09 (inside team lead F3 masks; STATUS F3 masks round 3) | 2026-11-09 |
| d2 | light | None | False | pixel | 8 x 8 tile check: map county edge of c12071 Lee (V06 cb_2025 coast or county line vs the Figma vector) | project lead 2026-11-09 (inside team lead F3 masks; STATUS F3 masks round 3) | 2026-11-09 |
| d2 | light | None | False | pixel | 8 x 8 tile check: map county edge of c12071 Lee (V06 cb_2025 coast or county line vs the Figma vector) | project lead 2026-11-09 (inside team lead F3 masks; STATUS F3 masks round 3) | 2026-11-09 |
| d2 | light | None | False | pixel | 8 x 8 tile check: map county edge of c12045 Gulf (V06 cb_2025 coast or county line vs the Figma vector) | project lead 2026-11-09 (inside team lead F3 masks; STATUS F3 masks round 3) | 2026-11-09 |
| d2 | light | None | False | pixel | 8 x 8 tile check: map county edge of c12015 Charlotte (V06 cb_2025 coast or county line vs the Figma vector) | project lead 2026-11-09 (inside team lead F3 masks; STATUS F3 masks round 3) | 2026-11-09 |
| d2 | light | None | False | pixel | 8 x 8 tile check: map county edge of c12045 Gulf (V06 cb_2025 coast or county line vs the Figma vector) | project lead 2026-11-09 (inside team lead F3 masks; STATUS F3 masks round 3) | 2026-11-09 |
| d2 | light | None | False | pixel | 8 x 8 tile check: map county edge of c12037 Franklin (V06 cb_2025 coast or county line vs the Figma vector) | project lead 2026-11-09 (inside team lead F3 masks; STATUS F3 masks round 3) | 2026-11-09 |
| d2 | light | None | False | pixel | 8 x 8 tile check: map county edge of c12037 Franklin (V06 cb_2025 coast or county line vs the Figma vector) | project lead 2026-11-09 (inside team lead F3 masks; STATUS F3 masks round 3) | 2026-11-09 |
| d2 | light | None | False | pixel | 8 x 8 tile check: map county edge of c12045 Gulf (V06 cb_2025 coast or county line vs the Figma vector) | project lead 2026-11-09 (inside team lead F3 masks; STATUS F3 masks round 3) | 2026-11-09 |
| d2 | light | None | False | pixel | 8 x 8 tile check: map county edge of c12037 Franklin (V06 cb_2025 coast or county line vs the Figma vector) | project lead 2026-11-09 (inside team lead F3 masks; STATUS F3 masks round 3) | 2026-11-09 |
| d2 | light | None | False | pixel | 8 x 8 tile check: map county edge of c12007 Bradford (V06 cb_2025 coast or county line vs the Figma vector) | project lead 2026-11-09 (inside team lead F3 masks; STATUS F3 masks round 3) | 2026-11-09 |
| d2 | light | None | False | pixel | 8 x 8 tile check: map county edge of c12045 Gulf (V06 cb_2025 coast or county line vs the Figma vector) | project lead 2026-11-09 (inside team lead F3 masks; STATUS F3 masks round 3) | 2026-11-09 |
| d2 | light | None | False | pixel | 8 x 8 tile check: map county edge of c12001 Alachua (V06 cb_2025 coast or county line vs the Figma vector) | project lead 2026-11-09 (inside team lead F3 masks; STATUS F3 masks round 3) | 2026-11-09 |
| d2 | light | None | False | pixel | 8 x 8 tile check: map county edge of c12073 Leon (V06 cb_2025 coast or county line vs the Figma vector) | project lead 2026-11-09 (inside team lead F3 masks; STATUS F3 masks round 3) | 2026-11-09 |
| d2 | light | None | False | pixel | 8 x 8 tile check: toggle icon half-pixel SVG raster (sub-pixel snap, precedent F5r) | project lead 2026-11-09 (inside team lead F3 masks; STATUS F3 masks round 3) | 2026-11-09 |
| d2 | light | None | False | pixel | 8 x 8 tile check: map county edge of c12095 Orange (V06 cb_2025 coast or county line vs the Figma vector) | project lead 2026-11-09 (inside team lead F3 masks; STATUS F3 masks round 3) | 2026-11-09 |
| d2 | light | None | False | pixel | 8 x 8 tile check: toggle icon half-pixel SVG raster (sub-pixel snap, precedent F5r) | project lead 2026-11-09 (inside team lead F3 masks; STATUS F3 masks round 3) | 2026-11-09 |
| d2 | dark | None | False | pixel | 8 x 8 tile check: map county edge of c12071 Lee (V06 cb_2025 coast or county line vs the Figma vector) | project lead 2026-11-09 (inside team lead F3 masks; STATUS F3 masks round 3) | 2026-11-09 |
| d2 | dark | None | False | pixel | 8 x 8 tile check: map county edge of c12071 Lee (V06 cb_2025 coast or county line vs the Figma vector) | project lead 2026-11-09 (inside team lead F3 masks; STATUS F3 masks round 3) | 2026-11-09 |
| d2 | dark | None | False | pixel | 8 x 8 tile check: map county edge of c12071 Lee (V06 cb_2025 coast or county line vs the Figma vector) | project lead 2026-11-09 (inside team lead F3 masks; STATUS F3 masks round 3) | 2026-11-09 |
| d2 | dark | None | False | pixel | 8 x 8 tile check: map county edge of c12071 Lee (V06 cb_2025 coast or county line vs the Figma vector) | project lead 2026-11-09 (inside team lead F3 masks; STATUS F3 masks round 3) | 2026-11-09 |
| d2 | dark | None | False | pixel | 8 x 8 tile check: map county edge of c12071 Lee (V06 cb_2025 coast or county line vs the Figma vector) | project lead 2026-11-09 (inside team lead F3 masks; STATUS F3 masks round 3) | 2026-11-09 |
| d2 | dark | None | False | pixel | 8 x 8 tile check: map county edge of c12045 Gulf (V06 cb_2025 coast or county line vs the Figma vector) | project lead 2026-11-09 (inside team lead F3 masks; STATUS F3 masks round 3) | 2026-11-09 |
| d2 | dark | None | False | pixel | 8 x 8 tile check: map county edge of c12015 Charlotte (V06 cb_2025 coast or county line vs the Figma vector) | project lead 2026-11-09 (inside team lead F3 masks; STATUS F3 masks round 3) | 2026-11-09 |
| d2 | dark | None | False | pixel | 8 x 8 tile check: map county edge of c12045 Gulf (V06 cb_2025 coast or county line vs the Figma vector) | project lead 2026-11-09 (inside team lead F3 masks; STATUS F3 masks round 3) | 2026-11-09 |
| d2 | dark | None | False | pixel | 8 x 8 tile check: map county edge of c12037 Franklin (V06 cb_2025 coast or county line vs the Figma vector) | project lead 2026-11-09 (inside team lead F3 masks; STATUS F3 masks round 3) | 2026-11-09 |
| d2 | dark | None | False | pixel | 8 x 8 tile check: map county edge of c12037 Franklin (V06 cb_2025 coast or county line vs the Figma vector) | project lead 2026-11-09 (inside team lead F3 masks; STATUS F3 masks round 3) | 2026-11-09 |
| d2 | dark | None | False | pixel | 8 x 8 tile check: map county edge of c12037 Franklin (V06 cb_2025 coast or county line vs the Figma vector) | project lead 2026-11-09 (inside team lead F3 masks; STATUS F3 masks round 3) | 2026-11-09 |
| d2 | dark | None | False | pixel | 8 x 8 tile check: map county edge of c12007 Bradford (V06 cb_2025 coast or county line vs the Figma vector) | project lead 2026-11-09 (inside team lead F3 masks; STATUS F3 masks round 3) | 2026-11-09 |
| d2 | dark | None | False | pixel | 8 x 8 tile check: map county edge of c12045 Gulf (V06 cb_2025 coast or county line vs the Figma vector) | project lead 2026-11-09 (inside team lead F3 masks; STATUS F3 masks round 3) | 2026-11-09 |
| d2 | dark | None | False | pixel | 8 x 8 tile check: toggle icon half-pixel SVG raster (sub-pixel snap, precedent F5r) | project lead 2026-11-09 (inside team lead F3 masks; STATUS F3 masks round 3) | 2026-11-09 |
| d2 | dark | None | False | pixel | 8 x 8 tile check: map county edge of c12065 Jefferson (V06 cb_2025 coast or county line vs the Figma vector) | project lead 2026-11-09 (inside team lead F3 masks; STATUS F3 masks round 3) | 2026-11-09 |
| d2 | dark | None | False | pixel | 8 x 8 tile check: map county edge of c12095 Orange (V06 cb_2025 coast or county line vs the Figma vector) | project lead 2026-11-09 (inside team lead F3 masks; STATUS F3 masks round 3) | 2026-11-09 |
| d2 | dark | None | False | pixel | 8 x 8 tile check: map county edge of c12073 Leon (V06 cb_2025 coast or county line vs the Figma vector) | project lead 2026-11-09 (inside team lead F3 masks; STATUS F3 masks round 3) | 2026-11-09 |
| d2 | dark | None | False | pixel | 8 x 8 tile check: map county edge of c12001 Alachua (V06 cb_2025 coast or county line vs the Figma vector) | project lead 2026-11-09 (inside team lead F3 masks; STATUS F3 masks round 3) | 2026-11-09 |
| d2 | dark | None | False | pixel | 8 x 8 tile check: map county edge of c12045 Gulf (V06 cb_2025 coast or county line vs the Figma vector) | project lead 2026-11-09 (inside team lead F3 masks; STATUS F3 masks round 3) | 2026-11-09 |
| d2 | dark | None | False | pixel | 8 x 8 tile check: toggle icon half-pixel SVG raster (sub-pixel snap, precedent F5r) | project lead 2026-11-09 (inside team lead F3 masks; STATUS F3 masks round 3) | 2026-11-09 |
| d2c | light | None | False | pixel | 8 x 8 tile check: map county edge of c12095 Orange (V06 cb_2025 coast or county line vs the Figma vector) | project lead 2026-11-09 (inside team lead F3 masks; STATUS F3 masks round 3) | 2026-11-09 |
| d2c | light | None | False | pixel | 8 x 8 tile check: map county edge of c12125 Union (V06 cb_2025 coast or county line vs the Figma vector) | project lead 2026-11-09 (inside team lead F3 masks; STATUS F3 masks round 3) | 2026-11-09 |
| d2c | light | None | False | pixel | 8 x 8 tile check: map county edge of c12041 Gilchrist (V06 cb_2025 coast or county line vs the Figma vector) | project lead 2026-11-09 (inside team lead F3 masks; STATUS F3 masks round 3) | 2026-11-09 |
| d2c | light | None | False | pixel | 8 x 8 tile check: map county edge of c12117 Seminole (V06 cb_2025 coast or county line vs the Figma vector) | project lead 2026-11-09 (inside team lead F3 masks; STATUS F3 masks round 3) | 2026-11-09 |
| d2c | light | None | False | pixel | 8 x 8 tile check: toggle icon half-pixel SVG raster (sub-pixel snap, precedent F5r) | project lead 2026-11-09 (inside team lead F3 masks; STATUS F3 masks round 3) | 2026-11-09 |
| d2c | light | None | False | pixel | 8 x 8 tile check: map county edge of c12071 Lee (V06 cb_2025 coast or county line vs the Figma vector) | project lead 2026-11-09 (inside team lead F3 masks; STATUS F3 masks round 3) | 2026-11-09 |
| d2c | light | None | False | pixel | 8 x 8 tile check: toggle icon half-pixel SVG raster (sub-pixel snap, precedent F5r) | project lead 2026-11-09 (inside team lead F3 masks; STATUS F3 masks round 3) | 2026-11-09 |
| d2c | light | None | False | pixel | 8 x 8 tile check: map county edge of c12045 Gulf (V06 cb_2025 coast or county line vs the Figma vector) | project lead 2026-11-09 (inside team lead F3 masks; STATUS F3 masks round 3) | 2026-11-09 |
| d2c | light | None | False | pixel | 8 x 8 tile check: map county edge of c12037 Franklin (V06 cb_2025 coast or county line vs the Figma vector) | project lead 2026-11-09 (inside team lead F3 masks; STATUS F3 masks round 3) | 2026-11-09 |
| d2c | light | None | False | pixel | 8 x 8 tile check: map county edge of c12045 Gulf (V06 cb_2025 coast or county line vs the Figma vector) | project lead 2026-11-09 (inside team lead F3 masks; STATUS F3 masks round 3) | 2026-11-09 |
| d2c | light | None | False | pixel | 8 x 8 tile check: map county edge of c12037 Franklin (V06 cb_2025 coast or county line vs the Figma vector) | project lead 2026-11-09 (inside team lead F3 masks; STATUS F3 masks round 3) | 2026-11-09 |
| d2c | light | None | False | pixel | 8 x 8 tile check: map county edge of c12071 Lee (V06 cb_2025 coast or county line vs the Figma vector) | project lead 2026-11-09 (inside team lead F3 masks; STATUS F3 masks round 3) | 2026-11-09 |
| d2c | light | None | False | pixel | 8 x 8 tile check: map county edge of c12071 Lee (V06 cb_2025 coast or county line vs the Figma vector) | project lead 2026-11-09 (inside team lead F3 masks; STATUS F3 masks round 3) | 2026-11-09 |
| d2c | light | None | False | pixel | 8 x 8 tile check: map county edge of c12071 Lee (V06 cb_2025 coast or county line vs the Figma vector) | project lead 2026-11-09 (inside team lead F3 masks; STATUS F3 masks round 3) | 2026-11-09 |
| d2c | dark | None | False | pixel | 8 x 8 tile check: map county edge of c12095 Orange (V06 cb_2025 coast or county line vs the Figma vector) | project lead 2026-11-09 (inside team lead F3 masks; STATUS F3 masks round 3) | 2026-11-09 |
| d2c | dark | None | False | pixel | 8 x 8 tile check: map county edge of c12117 Seminole (V06 cb_2025 coast or county line vs the Figma vector) | project lead 2026-11-09 (inside team lead F3 masks; STATUS F3 masks round 3) | 2026-11-09 |
| d2c | dark | None | False | pixel | 8 x 8 tile check: map county edge of c12125 Union (V06 cb_2025 coast or county line vs the Figma vector) | project lead 2026-11-09 (inside team lead F3 masks; STATUS F3 masks round 3) | 2026-11-09 |
| d2c | dark | None | False | pixel | 8 x 8 tile check: map county edge of c12041 Gilchrist (V06 cb_2025 coast or county line vs the Figma vector) | project lead 2026-11-09 (inside team lead F3 masks; STATUS F3 masks round 3) | 2026-11-09 |
| d2c | dark | None | False | pixel | 8 x 8 tile check: toggle icon half-pixel SVG raster (sub-pixel snap, precedent F5r) | project lead 2026-11-09 (inside team lead F3 masks; STATUS F3 masks round 3) | 2026-11-09 |
| d2c | dark | None | False | pixel | 8 x 8 tile check: toggle icon half-pixel SVG raster (sub-pixel snap, precedent F5r) | project lead 2026-11-09 (inside team lead F3 masks; STATUS F3 masks round 3) | 2026-11-09 |
| d2-loading | light | None | False | pixel | 8 x 8 tile check: map county edge of c12071 Lee (V06 cb_2025 coast or county line vs the Figma vector) | project lead 2026-11-09 (inside team lead F3 masks; STATUS F3 masks round 3) | 2026-11-09 |
| d2-loading | light | None | False | pixel | 8 x 8 tile check: map county edge of c12071 Lee (V06 cb_2025 coast or county line vs the Figma vector) | project lead 2026-11-09 (inside team lead F3 masks; STATUS F3 masks round 3) | 2026-11-09 |
| d2-loading | light | None | False | pixel | 8 x 8 tile check: map county edge of c12071 Lee (V06 cb_2025 coast or county line vs the Figma vector) | project lead 2026-11-09 (inside team lead F3 masks; STATUS F3 masks round 3) | 2026-11-09 |
| d2-loading | light | None | False | pixel | 8 x 8 tile check: map county edge of c12071 Lee (V06 cb_2025 coast or county line vs the Figma vector) | project lead 2026-11-09 (inside team lead F3 masks; STATUS F3 masks round 3) | 2026-11-09 |
| d2-loading | light | None | False | pixel | 8 x 8 tile check: map county edge of c12071 Lee (V06 cb_2025 coast or county line vs the Figma vector) | project lead 2026-11-09 (inside team lead F3 masks; STATUS F3 masks round 3) | 2026-11-09 |
| d2-loading | dark | None | False | pixel | 8 x 8 tile check: map county edge of c12071 Lee (V06 cb_2025 coast or county line vs the Figma vector) | project lead 2026-11-09 (inside team lead F3 masks; STATUS F3 masks round 3) | 2026-11-09 |
| d2-loading | dark | None | False | pixel | 8 x 8 tile check: map county edge of c12071 Lee (V06 cb_2025 coast or county line vs the Figma vector) | project lead 2026-11-09 (inside team lead F3 masks; STATUS F3 masks round 3) | 2026-11-09 |
| d2-loading | dark | None | False | pixel | 8 x 8 tile check: map county edge of c12071 Lee (V06 cb_2025 coast or county line vs the Figma vector) | project lead 2026-11-09 (inside team lead F3 masks; STATUS F3 masks round 3) | 2026-11-09 |
| d2-loading | dark | None | False | pixel | 8 x 8 tile check: map county edge of c12071 Lee (V06 cb_2025 coast or county line vs the Figma vector) | project lead 2026-11-09 (inside team lead F3 masks; STATUS F3 masks round 3) | 2026-11-09 |
| m3 | light | None | False | pixel | 8 x 8 tile check: map county edge of c12015 Charlotte (V06 cb_2025 coast or county line vs the Figma vector) | project lead 2026-11-09 (inside team lead F3 masks; STATUS F3 masks round 3) | 2026-11-09 |
| m3 | light | None | False | pixel | 8 x 8 tile check: map county edge of c12045 Gulf (V06 cb_2025 coast or county line vs the Figma vector) | project lead 2026-11-09 (inside team lead F3 masks; STATUS F3 masks round 3) | 2026-11-09 |
| m3 | dark | None | False | pixel | 8 x 8 tile check: map county edge of c12015 Charlotte (V06 cb_2025 coast or county line vs the Figma vector) | project lead 2026-11-09 (inside team lead F3 masks; STATUS F3 masks round 3) | 2026-11-09 |
| m3 | dark | None | False | pixel | 8 x 8 tile check: map county edge of c12071 Lee (V06 cb_2025 coast or county line vs the Figma vector) | project lead 2026-11-09 (inside team lead F3 masks; STATUS F3 masks round 3) | 2026-11-09 |
| m3 | dark | None | False | pixel | 8 x 8 tile check: map county edge of c12045 Gulf (V06 cb_2025 coast or county line vs the Figma vector) | project lead 2026-11-09 (inside team lead F3 masks; STATUS F3 masks round 3) | 2026-11-09 |
| m16 | light | None | False | pixel | 8 x 8 tile check: map county edge of c12071 Lee (V06 cb_2025 coast or county line vs the Figma vector) | project lead 2026-11-09 (inside team lead F3 masks; STATUS F3 masks round 3) | 2026-11-09 |
| component:map-florida-counties | light | 10.98 | True | pixel | Figma context draws other-state county lines; A3 forbids that data (STATUS F3 masks round 2) | project lead 2026-11-09 (inside team lead F3 masks) | 2026-11-09 |
| component:map-florida-counties | light | 4.94 | True | pixel | V06 cb_2025 coast/county edges vs Figma vector (c12087 Monroe) | project lead 2026-11-09 (inside team lead F3 masks) | 2026-11-09 |
| component:map-florida-counties | light | 0.66 | True | pixel | V06 cb_2025 coast/county edges vs Figma vector (c12071 Lee) | project lead 2026-11-09 (inside team lead F3 masks) | 2026-11-09 |
| component:map-florida-counties | light | 0.83 | True | pixel | V06 cb_2025 coast/county edges vs Figma vector (c12057 Hillsborough) | project lead 2026-11-09 (inside team lead F3 masks) | 2026-11-09 |
| component:map-florida-counties | light | 0.72 | True | pixel | V06 cb_2025 coast/county edges vs Figma vector (c12037 Franklin) | project lead 2026-11-09 (inside team lead F3 masks) | 2026-11-09 |
| component:map-florida-counties | light | 0.44 | True | pixel | V06 cb_2025 coast/county edges vs Figma vector (c12015 Charlotte) | project lead 2026-11-09 (inside team lead F3 masks) | 2026-11-09 |
| component:map-florida-counties | light | 0.34 | True | pixel | V06 cb_2025 coast/county edges vs Figma vector (c12103 Pinellas) | project lead 2026-11-09 (inside team lead F3 masks) | 2026-11-09 |
| component:map-florida-counties | light | 0.42 | True | pixel | V06 cb_2025 coast/county edges vs Figma vector (c12045 Gulf) | project lead 2026-11-09 (inside team lead F3 masks) | 2026-11-09 |
| component:map-florida-counties | light | 1.28 | True | pixel | V06 cb_2025 coast/county edges vs Figma vector (c12086 Miami-Dade) | project lead 2026-11-09 (inside team lead F3 masks) | 2026-11-09 |
| component:map-florida-counties | light | 0.43 | True | pixel | V06 cb_2025 coast/county edges vs Figma vector (c12129 Wakulla) | project lead 2026-11-09 (inside team lead F3 masks) | 2026-11-09 |
| component:map-florida-counties | dark | 10.93 | True | pixel | Figma context draws other-state county lines; A3 forbids that data (STATUS F3 masks round 2) | project lead 2026-11-09 (inside team lead F3 masks) | 2026-11-09 |
| component:map-florida-counties | dark | 0.84 | True | pixel | V06 cb_2025 coast/county edges vs Figma vector (c12057 Hillsborough) | project lead 2026-11-09 (inside team lead F3 masks) | 2026-11-09 |
| component:map-florida-counties | dark | 0.35 | True | pixel | V06 cb_2025 coast/county edges vs Figma vector (c12103 Pinellas) | project lead 2026-11-09 (inside team lead F3 masks) | 2026-11-09 |
| component:map-florida-counties | dark | 1.3 | True | pixel | V06 cb_2025 coast/county edges vs Figma vector (c12086 Miami-Dade) | project lead 2026-11-09 (inside team lead F3 masks) | 2026-11-09 |
| component:map-florida-counties | dark | 0.68 | True | pixel | V06 cb_2025 coast/county edges vs Figma vector (c12071 Lee) | project lead 2026-11-09 (inside team lead F3 masks) | 2026-11-09 |
| component:map-florida-counties | dark | 0.44 | True | pixel | V06 cb_2025 coast/county edges vs Figma vector (c12045 Gulf) | project lead 2026-11-09 (inside team lead F3 masks) | 2026-11-09 |
| component:map-florida-counties | dark | 0.74 | True | pixel | V06 cb_2025 coast/county edges vs Figma vector (c12037 Franklin) | project lead 2026-11-09 (inside team lead F3 masks) | 2026-11-09 |
| component:map-florida-counties | dark | 0.47 | True | pixel | V06 cb_2025 coast/county edges vs Figma vector (c12015 Charlotte) | project lead 2026-11-09 (inside team lead F3 masks) | 2026-11-09 |
| component:map-florida-counties | dark | 0.62 | True | pixel | V06 cb_2025 coast/county edges vs Figma vector (c12001 Alachua) | project lead 2026-11-09 (inside team lead F3 masks) | 2026-11-09 |
| component:map-florida-counties | dark | 1.39 | True | pixel | V06 cb_2025 coast/county edges vs Figma vector (c12021 Collier) | project lead 2026-11-09 (inside team lead F3 masks) | 2026-11-09 |
| component:map-florida-counties | dark | 1.07 | True | pixel | V06 cb_2025 coast/county edges vs Figma vector (c12009 Brevard) | project lead 2026-11-09 (inside team lead F3 masks) | 2026-11-09 |
| component:map-florida-counties | dark | 0.12 | True | pixel | Figma export half pixel: the dark instance is 839.12 x 821.5 px, so the REST PNG writes its last column and row at partial alpha, which a screenshot cannot draw (as ruling 3b and the F3 half-row masks) | project lead 2026-11-09 (half-pixel edge, as F3-halfrow) | 2026-11-09 |
| component:map-florida-counties | dark | 0.12 | True | pixel | Figma export half pixel: the dark instance is 839.12 x 821.5 px, so the REST PNG writes its last column and row at partial alpha, which a screenshot cannot draw (as ruling 3b and the F3 half-row masks) | project lead 2026-11-09 (half-pixel edge, as F3-halfrow) | 2026-11-09 |
| d5 | light | None | False | build-condition | frame has no count; build condition final-approval.md:23,:105 | team lead (STATUS: F4 masks) | 2026-11-14 |
| d5 | dark | None | False | build-condition | frame has no count; build condition final-approval.md:23,:105 | team lead (STATUS: F4 masks) | 2026-11-14 |
| d8 | light | None | False | pixel | V06 cb_2025 coast and county boundary geometry differs from the Figma vector. Localized map edge cluster measured in the F4 Mac captures. Uses F3 tier classes and existing display geometry. | team lead (STATUS: F4 masks) | 2026-11-14 |
| d8 | light | None | False | pixel | V06 cb_2025 coast and county boundary geometry differs from the Figma vector. Localized map edge cluster measured in the F4 Mac captures. Uses F3 tier classes and existing display geometry. | team lead (STATUS: F4 masks) | 2026-11-14 |
| d8 | light | None | False | pixel | V06 cb_2025 coast and county boundary geometry differs from the Figma vector. Localized map edge cluster measured in the F4 Mac captures. Uses F3 tier classes and existing display geometry. | team lead (STATUS: F4 masks) | 2026-11-14 |
| d8 | light | None | False | pixel | V06 cb_2025 coast and county boundary geometry differs from the Figma vector. Localized map edge cluster measured in the F4 Mac captures. Uses F3 tier classes and existing display geometry. | team lead (STATUS: F4 masks) | 2026-11-14 |
| d8 | light | None | False | pixel | V06 cb_2025 coast and county boundary geometry differs from the Figma vector. Localized map edge cluster measured in the F4 Mac captures. Uses F3 tier classes and existing display geometry. | team lead (STATUS: F4 masks) | 2026-11-14 |
| d8 | light | None | False | pixel | V06 cb_2025 coast and county boundary geometry differs from the Figma vector. Localized map edge cluster measured in the F4 Mac captures. Uses F3 tier classes and existing display geometry. | team lead (STATUS: F4 masks) | 2026-11-14 |
| d8 | dark | None | False | pixel | V06 cb_2025 coast and county boundary geometry differs from the Figma vector. Localized map edge cluster measured in the F4 Mac captures. Uses F3 tier classes and existing display geometry. | team lead (STATUS: F4 masks) | 2026-11-14 |
| d8 | dark | None | False | pixel | V06 cb_2025 coast and county boundary geometry differs from the Figma vector. Localized map edge cluster measured in the F4 Mac captures. Uses F3 tier classes and existing display geometry. | team lead (STATUS: F4 masks) | 2026-11-14 |
| d8 | dark | None | False | pixel | V06 cb_2025 coast and county boundary geometry differs from the Figma vector. Localized map edge cluster measured in the F4 Mac captures. Uses F3 tier classes and existing display geometry. | team lead (STATUS: F4 masks) | 2026-11-14 |
| d8 | dark | None | False | pixel | V06 cb_2025 coast and county boundary geometry differs from the Figma vector. Localized map edge cluster measured in the F4 Mac captures. Uses F3 tier classes and existing display geometry. | team lead (STATUS: F4 masks) | 2026-11-14 |
| d8 | dark | None | False | pixel | V06 cb_2025 coast and county boundary geometry differs from the Figma vector. Localized map edge cluster measured in the F4 Mac captures. Uses F3 tier classes and existing display geometry. | team lead (STATUS: F4 masks) | 2026-11-14 |
| d8 | dark | None | False | pixel | V06 cb_2025 coast and county boundary geometry differs from the Figma vector. Localized map edge cluster measured in the F4 Mac captures. Uses F3 tier classes and existing display geometry. | team lead (STATUS: F4 masks) | 2026-11-14 |
| m13 | light | None | False | pixel | V06 cb_2025 coast and county boundary geometry differs from the Figma vector. Localized map edge cluster measured in the F4 Mac captures. Uses F3 tier classes and existing display geometry. | team lead (STATUS: F4 masks) | 2026-11-14 |
| m13 | light | None | False | pixel | V06 cb_2025 coast and county boundary geometry differs from the Figma vector. Localized map edge cluster measured in the F4 Mac captures. Uses F3 tier classes and existing display geometry. | team lead (STATUS: F4 masks) | 2026-11-14 |
| m13 | light | None | False | pixel | V06 cb_2025 coast and county boundary geometry differs from the Figma vector. Localized map edge cluster measured in the F4 Mac captures. Uses F3 tier classes and existing display geometry. | team lead (STATUS: F4 masks) | 2026-11-14 |
| m13 | light | None | False | pixel | V06 cb_2025 coast and county boundary geometry differs from the Figma vector. Localized map edge cluster measured in the F4 Mac captures. Uses F3 tier classes and existing display geometry. | team lead (STATUS: F4 masks) | 2026-11-14 |
| m13 | light | None | False | pixel | V06 cb_2025 coast and county boundary geometry differs from the Figma vector. Localized map edge cluster measured in the F4 Mac captures. Uses F3 tier classes and existing display geometry. | team lead (STATUS: F4 masks) | 2026-11-14 |
| m13 | light | None | False | pixel | V06 cb_2025 coast and county boundary geometry differs from the Figma vector. Localized map edge cluster measured in the F4 Mac captures. Uses F3 tier classes and existing display geometry. | team lead (STATUS: F4 masks) | 2026-11-14 |
| m13 | dark | None | False | pixel | V06 cb_2025 coast and county boundary geometry differs from the Figma vector. Localized map edge cluster measured in the F4 Mac captures. Uses F3 tier classes and existing display geometry. | team lead (STATUS: F4 masks) | 2026-11-14 |
| m13 | dark | None | False | pixel | V06 cb_2025 coast and county boundary geometry differs from the Figma vector. Localized map edge cluster measured in the F4 Mac captures. Uses F3 tier classes and existing display geometry. | team lead (STATUS: F4 masks) | 2026-11-14 |
| m13 | dark | None | False | pixel | V06 cb_2025 coast and county boundary geometry differs from the Figma vector. Localized map edge cluster measured in the F4 Mac captures. Uses F3 tier classes and existing display geometry. | team lead (STATUS: F4 masks) | 2026-11-14 |
| m13 | dark | None | False | pixel | V06 cb_2025 coast and county boundary geometry differs from the Figma vector. Localized map edge cluster measured in the F4 Mac captures. Uses F3 tier classes and existing display geometry. | team lead (STATUS: F4 masks) | 2026-11-14 |
| m13 | dark | None | False | pixel | V06 cb_2025 coast and county boundary geometry differs from the Figma vector. Localized map edge cluster measured in the F4 Mac captures. Uses F3 tier classes and existing display geometry. | team lead (STATUS: F4 masks) | 2026-11-14 |
| m13 | dark | None | False | pixel | V06 cb_2025 coast and county boundary geometry differs from the Figma vector. Localized map edge cluster measured in the F4 Mac captures. Uses F3 tier classes and existing display geometry. | team lead (STATUS: F4 masks) | 2026-11-14 |
| m13 | light | None | False | pixel | M13 export is 2926.5 px tall. Figma PNG last row is partial alpha, Chromium full-page capture last row is opaque. F3 half-pixel row precedent. | team lead (STATUS: F4 masks) | 2026-11-14 |
| m13 | dark | None | False | pixel | M13 export is 2926.5 px tall. Figma PNG last row is partial alpha, Chromium full-page capture last row is opaque. F3 half-pixel row precedent. | team lead (STATUS: F4 masks) | 2026-11-14 |
