This is the report of Pilot A, the app pilot of Bill2Parcel on Alachua with the old engine (before V17-V21), with no code changes. Session PA made it: Task 1 (Evidence Collector) wrote the EVIDENCE parts at the end, and Task 2 (UX Researcher, who did not do the walk) wrote the report sections and the friction log above them from that evidence and the screenshots.

# Pilot A

- pa_sha: 27e60c2a814271ab4b59b8c2275bcc70fa839e8c (branch v3/PA, worktrees/PA)
- Machine id: hw.model Mac14,2; CPU Apple M2; hw.memsize 17179869184 (16 GiB). Shared machine: the team lead runs other projects on it.
- Label (calibration.json of the pilot run): old engine (before V17-V21), not calibrated (no V20 alpha fit to Census permits): backtest on the pilot run = modeled median 0/yr (p90 0) vs observed mean 1,971 units a year, Alachua

## DONE

- STEP 0 gate passed: F3, F5 and V09 MERGED, Decisions row v3-f present, no V17 MERGED row, so the run is on the old engine.
- Flow steps 1 to 7 ran end to end on the API at 127.0.0.1:8000 and the app at localhost:5173:
  1. Project `pilot-a-alachua-s-166-04151-dfb7af` created.
  2. Bill: s. 166.04151, Florida Statutes (municipal), from https://www.leg.state.fl.us/statutes/index.cfm?App_mode=Display_Statute&URL=0100-0199/0166/Sections/0166.04151.html, accessed 2026-11-14 18:21 EST.
  3. Live compile with UF NaviGator (gemma-4-31b-it, prompt extract-v2): 56 clauses, 66 proposals, 3 quotes not found, mean confidence 0.90.
  4. Draft: 66 rules; 28 flagged not_consumed_by_engine (ids in EVIDENCE part 1). These 28 have no effect on this run.
  5. The team lead reviewed and committed rules version 1.0.0 in the UI, in this pilot project only (approved 58, edited 1, rejected 7). It does not count as L0a or L0b.
  6. Check, then the Alachua run (`{"counties":[11]}`, fl-2026q3 defaults: 1,000 draws, seed 42, 5 years). Run hash 0abd67cc73104d515bae60dee2dff9007387d79ad5ec70b229dec4765d041372. No 409 no_store, no_parcels or rules_pending.
  7. Results: W6 static renders; F3 pages walked (pilot run not shown before V28, as expected; fixture run shown).
- `uv run b2p calibrate` on the pilot run with PA-scratch data; calibration.json quoted under NUMBERS.
- Playwright walk of every F5 screen (W1, W2, W2b, W3, W3c, W3d, W3e, W5, W6 static, M8) and the F3 pages (map, table, ?geo=county:12001, /why), light and dark: 40 PNGs, 2 webm videos, 2 GIFs, 0 writes during the walk.
- Friction log (below) with 19 PA-n items routed to owners.

## NOT DONE

- Old-engine baseline timing at load <= 4 -> project lead re-runs before V17 merges. Every timing in BENCH was taken at 1-minute load 11 to 35 and is load-affected; none is a baseline. The last load check (19:01 EST) was 11.95, so the Alachua run timing was not repeated.
- W3d (Reject) and W3e (Edit) were not tested live: all 66 rules were already decided, so no Reject or Edit button was rendered, and undoing a decision was not allowed. Their screenshots show the page without the buttons.
- PA-9 (re-commit of an unchanged set as v1.1.0) was not tested to the end, because committing again was not allowed.
- No live check of the F3 pages with the pilot run: F3 reads the FixtureSource only before V28.
- Lighthouse was not run.

## Friction log (first-time policy analyst)

Persona: a state or county housing policy analyst who knows the statute but has never used Bill2Parcel and does not know the engine's field names. Severity: blocker = a normal user cannot finish the step; major = the user is misled or stuck for a long time; minor = slows or confuses but does not stop. Evidence files are under docs/reports/v2/pilot-A/.

| PA-n | Screen | Where the analyst gets stuck | Severity | Evidence | Owner |
|---|---|---|---|---|---|
| PA-1 | W3 review | Approve, Edit and Reject stay disabled until Reviewer name is filled AND that rule's Read box is ticked. The disabled buttons give no reason; the team lead thought they were broken. The only hint is small grey text under the name box. | major | team lead's session; W3-review-light.png (hint text) | V28 |
| PA-2 | W3 review | At about 800 to 1,070 px the rule card column squeezes to one word per line; at 1,280 px a large main column stays empty while scrolling. | major | team lead's session (lead checked in browser) | V28 |
| PA-3 | W3 review / W3c | "Commit rules v1.0.0" rendered at x about 2,934 px in a 1,071 px viewport. A normal user cannot reach it without scrolling sideways, so cannot commit. Not seen at 1,440 px, so it depends on viewport width. | blocker (for a normal user) | team lead's session; W3c-commit-light.png (1,440 px, button visible) | V28 |
| PA-4 | W1 project | Step "Commit rules version v0.1.0" shows the draft version, while v1.0.0 is committed and W3 offers v1.1.0. The analyst cannot tell which rules the run used. | minor | W1-project-light.png | V28 |
| PA-5 | W1 project | Step 5 "Preview and publish" says "Needs a finished run" and "Cannot start yet" although one finished, unpublished run exists. The analyst is told to wait for something already done. | major | W1-project-light.png (full page) | V28 |
| PA-6 | W1 project | "Recent runs" shows the raw 64-character run id cut at the card edge, with empty space around it; no date, status or headline to recognise the run. | minor | W1-project-light.png | V28 |
| PA-7 | W1, W3, W5 | Status strings not in app/src/api/vocab.ts: "Unpublished", "(unpublished)", "Done", "Ready: v1.0.0 committed", "Cannot start yet", "Approved", "Pending", "Edited", "Rejected" (from workbench/copy.ts). | minor | walk-results.json; W1-project-light.png; W5-check-light.png | V28 |
| PA-8 | W1, W2 | Plural with a count of 1: "1 runs" (side nav, W1), "56 clauses from 1 inputs" (W2). | minor | W1-project-light.png; W2-draft-light.png | V28 |
| PA-9 | W3, M8 | With no change since v1.0.0, "Commit rules v1.1.0" is still offered and the dialog would commit the same 58/1/7 set as a new version. | minor | W3-review-light.png; M8-review-phone-light.png | V28 |
| PA-10 | W3 review | With no rule focused, the clause panel says "Quote not checked yet", although the compile checked every quote (3 not found). | minor | W3-review-light.png | V28 |
| PA-11 | W6 results | TEAM NOTE. Headline reads as "0 homes": "About 0 more homes; in 8 of 10 futures between 0 and 0." next to "Baseline: backtest not passed (6 origins)", with a filled teal range dot. No outcome colour on the tier map, so no V29 note. | major | W6-results-light.png | V30 |
| PA-12 | F3 fixture pages | TEAM NOTE. Headline numbers ("median of about 4,800 over five years"; county "About 1,700 more homes") shown while the stamp reads "Baseline: backtest not passed (6 origins)". Map uses tier greys only, so no V29 note. | major | F3fx-map-light.png; F3fx-county-12001-light.png | V30 |
| PA-13 | W2, W3 | Every rule card starts "REVIEW FIRST:" and 28 show the raw flag "not_consumed_by_engine". The analyst is not told in plain words that these rules have no effect on the run, so they may approve them expecting an effect. | major | W3-review-light.png; W2-draft-light.png | V28 |
| PA-14 | W6 results | The county table shows "12001", not "Alachua"; the funnel shows engine names ("option base", "permits_authorized_median"); eligible 0 is shown with no reason, next to missing inputs 81,266. The analyst cannot tell why no parcel qualifies. | major | W6-results-light.png | V28 |
| PA-15 | W2 draft | "Fetch the amended statute text" shows a green done check with "0 amended sections fetched". It reads as success when nothing was fetched. | minor | W2-draft-light.png | V28 |
| PA-16 | W5 check | The 64-character run hash is the card heading and wraps over four lines, and is repeated twice more; "Start run" is offered while the card says "No input changed" (a rerun would repeat the same run). | minor | W5-check-light.png | V28 |
| PA-17 | W6 results / engine | TEAM NOTE. The funnel is 0 already at eligible (option base 81,121, eligible 0), one stage before the cost stages (fits, feasible). Cause not found from the evidence. | major | W6-results-light.png; EVIDENCE part 2 funnel | V17/V18 lane (engine chain) |
| PA-18 | W6 results / engine | TEAM NOTE. "missing inputs" 81,266 is larger than the option base 81,121; a count inside the funnel exceeds its parent stage. | minor | W6-results-light.png | V17 |
| PA-19 | Draft (API) | TEAM NOTE. The draft `not_consumed` field list (28 fields) counts fields of rejected r065 (exempt_potable_water_supply) and r066 (exempt_sewer_repair), whose notes carry no not_consumed_by_engine flag; the field list and the 28 flagged rules count different things. | minor | 04-draft.json | V19 lane (compiler draft) |

## BUGS (PA-n -> owner)

- PA-1 -> V28 (major). Decide buttons disabled with no reason; need Reviewer name plus the rule's Read tick.
- PA-2 -> V28 (major). Review layout squeezes to one word per line at 800 to 1,070 px; empty column at 1,280 px.
- PA-3 -> V28 (blocker for a normal user). Commit button at about x 2,934 px in a 1,071 px viewport, unreachable without sideways scroll.
- PA-4 -> V28 (minor). W1 shows draft version v0.1.0 as the commit step.
- PA-5 -> V28 (major). W1 publish step says "Cannot start yet" with a finished run present.
- PA-6 -> V28 (minor). W1 Recent runs cuts the raw run id.
- PA-7 -> V28 (minor). Status strings not in vocab.ts.
- PA-8 -> V28 (minor). "1 runs", "1 inputs".
- PA-9 -> V28 (minor). Re-commit of an unchanged set offered as v1.1.0.
- PA-10 -> V28 (minor). "Quote not checked yet" after the compile checked quotes.
- PA-11 TEAM NOTE -> V30. W6 "0 homes" headline next to a not-passed backtest stamp.
- PA-12 TEAM NOTE -> V30. F3 fixture headline numbers next to a not-passed backtest stamp.
- PA-13 -> V28 (major). Raw "not_consumed_by_engine" and "REVIEW FIRST" on rule cards; no plain "no effect on this run" text.
- PA-14 -> V28 (major). W6 shows FIPS code and engine field names; no reason for eligible 0.
- PA-15 -> V28 (minor). Green done check for "0 amended sections fetched".
- PA-16 -> V28 (minor). Run hash as W5 heading; Start run offered with no input changed.
- PA-17 TEAM NOTE -> V17/V18 lane (engine chain). Funnel zero starts at eligible, before costs.
- PA-18 TEAM NOTE -> V17. missing inputs 81,266 > option base 81,121.
- PA-19 TEAM NOTE -> V19 lane (compiler draft owner). not_consumed field list includes rejected r065/r066 fields without the flag.
- No bug stopped the flow (the team lead committed rules v1.0.0 despite PA-1 to PA-3), so PA is not BLOCKED.

## BENCH

Machine Mac14,2, Apple M2, 16 GiB; pa_sha 27e60c2. Every number is **load-affected** (1-minute load 11 to 35, shared machine) and is **not** the old-engine baseline. Load = `sysctl -n vm.loadavg` 1-minute value before the step.

| Step | Wall | CPU | Memory | Load (1 min) | Label |
|---|---|---|---|---|---|
| 1 Create project (POST /api/projects) | 0.135 s | 0.04 s (API) | footprint 124 -> 124 MB | 34.03 | load-affected |
| 2 Upload bill (POST /bill/url) | 0.352 s | 0.05 s (API) | 124 -> 126 MB | 33.24 | load-affected |
| 3 Compile, queue (POST /compile) | 0.092 s | | | 35.25 | load-affected |
| 3 Compile, job (NaviGator) | 27.38 s (log 27.344 s; extract 27.259 s) | 0.93 s (API) | 126 -> 137 MB | 35.25 | load-affected |
| 4 Get draft | 0.040 s | 0.03 s (API) | 137 -> 138 MB | 32.10 | load-affected |
| 6 Check (GET rules / layers / layers/removed / runs) | 0.058 / 0.257 / 0.019 / 0.011 s | | | 12.31 | load-affected |
| 6 Run, POST (202) | 0.725 s | | | 11.65 | load-affected |
| 6 Alachua run, job | 15.72 s (engine stages 7.131 s; chunk 11 deterministic and histograms 6.727 s) | run child at least 5.81 s; API 0.88 s | run child peak footprint at least 1,039 MB; max RSS sampled 744.5 MB; API peak 170 -> 291 MB | 11.65 | load-affected |
| Calibrate (`/usr/bin/time -l`) | 1.99 s real | 1.10 s user, 0.22 s sys | max RSS 218,152,960 bytes | 12.85 | load-affected |

The PA API process phys_footprint_peak stayed 170 MB through steps 1 to 4. CPU and peak memory of the run child are lower bounds (sampled; see EVIDENCE part 2).

## NUMBERS

- old engine (before V17-V21), not calibrated (no V20 alpha fit to Census permits): backtest on the pilot run = modeled median 0/yr (p90 0) vs observed mean 1,971 units a year, Alachua
- calibration.json (Alachua 12001, permits_authorized, 2015 to 2025, 11 years): modeled median 0.0/yr, p10 0.0, p90 0.0; observed mean 1,971.0 units a year; error -1,971.0; pct_error -100.0. Observed by structure (annual means): 1-unit 779.7; 2-units 4.9; 3-4 units 1.6; 5+ units 1,184.7.
- Funnel of the pilot run: all parcels 107,934; in scope 107,934; option base 81,121; eligible 0; fits 0; feasible 0; missing inputs 81,266; no estimate 0; permits_authorized_median 0. counties.json: residential_parcels 81,121, parcels_affected 0, newly_feasible 0, coverage_tier not_computed, proxy_zoning true.
- Feasible-parcel count: **0**.
- Draft: 66 rules (pending 61, rejected 5 at compile); 28 flagged not_consumed_by_engine. Committed 1.0.0: approved 58, edited 1, rejected 7.
- Causes of the gap between modeled 0 and observed 1,971:
  1. Coverage: the Census BPS counts every new privately owned unit and leaves out ADUs that are not a separate structure (docs/method.md, limitation permits_exclude_adus). The old engine counts only units the bill options make feasible.
  2. Costs: the feasible-parcel count is 0, so the cost cause applies (the default costs made no Alachua parcel feasible at the last measured run, docs/method.md and docs/defaults-review.md section 4). It is not the only cause: in this run the funnel is already 0 at eligible, one stage before the cost stages. That zero is routed as PA-17 (TEAM NOTE -> V17/V18 lane); its cause is not stated here because the evidence does not show it.
- Rules the pilot does not model: in the committed rules/livelocal.yaml, the Live Local parking-cut rule (r008, 600 ft) and the TOD rules (r009/r011) lose not_consumed_by_engine only in V19 WP3, and the engine first reads them in V27a. So this old-engine pilot models none of them. (These are livelocal.yaml ids, not ids of this pilot's draft.)
- No default was tuned.

## CHECKS

- Venue: PA ran in Claude Code (project-lead session subagents), not in Cline, at the team lead's request on 2026-11-14. The task text (PROMPTS-CLINE-V05c-PA.md 2c and 2d) and .clinerules were followed as written.
- STEP 0: F3 MERGED 37ad002, F5 MERGED fe2360c, V09 MERGED 04024f9, Decisions v3-f present; no V17 MERGED row, so no ancestor check was needed.
- No code changes: only docs/reports/v2/pilot-A.md, docs/reports/v2/pilot-A/ and the STATUS row were written. Nothing committed, nothing pushed.
- Data: PA-scratch data only (Alachua, CO_NO 11); ROOT/bill2parcel/data never used; B2P_STATEWIDE not set. The only download was the bill page through the API's /bill/url route.
- No .env, key or token was opened or seen; the API held the NaviGator settings.
- The walk aborted every non-GET /api request (0 writes). Console errors: 2 per theme, both deliberate 404s (W2b unknown project, F3 unknown run hash). No horizontal overflow at 1,440 px or 375 px (PA-3 shows overflow at 1,071 px in the team lead's browser).
- Rule approval was the team lead's, in the UI, in the pilot project only.
- Every timing carries its load and is labelled load-affected (shared-machine rule).

## FOR THE TEAM LEAD

- PA is READY: the full flow ran on the old engine, with no 409 blocker. The one owed item is the low-load timing repeat (NOT DONE), which the project lead runs before V17 merges.
- Before any normal user sees the review screen, V28 must fix PA-3 (Commit button unreachable at about 1,070 px), PA-1 (disabled decide buttons with no reason) and PA-2 (squeezed layout).
- The pilot backtest is modeled median 0/yr vs observed 1,971 units a year. Two causes: coverage (BPS counts more than the engine models) and costs (feasible 0). But the funnel is already 0 at eligible, before costs; that is routed to the engine chain (PA-17), with no cause guessed.
- W6 and F3 still show headline numbers ("About 0 more homes"; "about 4,800") next to "backtest not passed" (PA-11, PA-12 -> V30).
- No Decision is asked of you by this report.

## NEXT

- Project lead: when the 1-minute load is <= 4, repeat the Alachua run timing once on the old engine (same run body, same machine) and add it to BENCH as the old-engine baseline before V17 merges.
- Project lead: gate PA, then stop the API and app and delete worktrees/PA-workspace and worktrees/PA-scratch when no longer needed.
- V28: PA-1 to PA-10, PA-13 to PA-16. V30: PA-11, PA-12. V17/V18 lane: PA-17, PA-18. V19 lane: PA-19.
- W3d and W3e need a live test with an undecided rule in a fresh pilot project (V28 or its checker).

## EVIDENCE, part 1

### STEP 0

- STATUS read with `git -C "<ROOT>/bill2parcel" show main:docs/reports/v2/STATUS.md` on 2026-11-14.
- F3 MERGED (37ad002, row 2026-11-10). F5 MERGED (fe2360c, 2026-11-09). V09 MERGED (04024f9, 2026-11-08). Decisions row v3-f present (TEAM LEAD: yes, 2026-11-09). Gate passes.
- V17: no `| V17 | MERGED` row in Sessions (count 0). Decisions row "PA start" (2026-11-14): V17 does not merge until PA is READY or BLOCKED. So the run is on the old engine; the ancestor check is not needed (no V17 merge sha exists).
- pa_sha = 27e60c2a814271ab4b59b8c2275bcc70fa839e8c (branch v3/PA, worktrees/PA).
- Machine id: hw.model Mac14,2; CPU Apple M2; hw.memsize 17179869184 (16 GiB).
- API: http://127.0.0.1:8000 (pid 72826, started by the project lead, B2P_WORKSPACE = worktrees/PA-workspace, data = worktrees/PA-scratch). App: http://localhost:5173/.

### Measurement method (API steps)

- Wall: curl `%{time_total}` for the HTTP call; for the compile job, job `started_at` to `finished_at` from GET /api/jobs/{id}, and the compile log `elapsed_s`.
- CPU: API process (pid 72826) cumulative CPU time from `ps -o time=`, before and after the step. Jobs run inside this process (thread pool), so the delta covers the step. Other requests in the same window would also count; none were sent.
- Memory: `footprint -p 72826` phys_footprint before/after and phys_footprint_peak (process lifetime peak; it did not rise in part 1).
- Load: `sysctl -n vm.loadavg` before and after each step.
- Every timing below was taken at 1-minute load 30 to 36, far above 4, so every number is labelled **load-affected** and is not an old-engine baseline. The team lead's shared-machine rule applies: repeat under load 4 if the machine goes quiet.

### Flow steps 1-4

| Step | Call | Result | Wall | API CPU delta | Footprint before -> after (peak) | Load before / after (1, 5, 15 min) | Label |
|---|---|---|---|---|---|---|---|
| 1 Create project | POST /api/projects | 201, id `pilot-a-alachua-s-166-04151-dfb7af`, label "Alachua sample" | 0.135 s | 0.04 s | 124 -> 124 MB (170 MB) | 34.03 28.02 23.20 / 34.03 28.02 23.20 | load-affected, load 34.03 |
| 2 Upload bill | POST /api/projects/{id}/bill/url | 201, 51,713 bytes, sha256 b06eb530abf5d2b2639ed4b3c03b3840695e6f84036dc4a1f53139baed20a6d6, stored bill-b06eb530abf5d2b2.html | 0.352 s | 0.05 s | 124 -> 126 MB (170 MB) | 33.24 28.05 23.26 / 33.24 28.05 23.26 | load-affected, load 33.24 |
| 3 Compile (queue) | POST /api/projects/{id}/compile | 202, job 6ee40b8c0d9a905b89d95d7258522379 | 0.092 s | | | 35.25 28.65 23.53 | load-affected, load 35.25 |
| 3 Compile (job) | GET /api/jobs/{id} until done | done; started 23:21:28.933Z, finished 23:21:56.317Z | 27.38 s (log elapsed_s 27.344) | 0.93 s (0:04.84 -> 0:05.77) | 126 -> 137 MB (170 MB) | 35.25 28.65 23.53 / 32.83 28.58 23.65 | load-affected, load 35.25 |
| 4 Get draft | GET /api/projects/{id}/draft | 200 | 0.040 s | 0.03 s | 137 -> 138 MB (170 MB) | 32.10 28.57 23.70 / 32.10 28.57 23.70 | load-affected, load 32.10 |

A first POST /api/projects without an Origin header got 403 `cross_site` (CrossSiteGuard; by design, not a bug). Every write was then sent with `Origin: http://localhost:5173`.

### Bill used

- Statute: **s. 166.04151, Florida Statutes (municipal)**, "Affordable housing". Page title "F.S. 166.04151"; page heading "The 2026 Florida Statutes".
- URL: https://www.leg.state.fl.us/statutes/index.cfm?App_mode=Display_Statute&URL=0100-0199/0166/Sections/0166.04151.html
- Accessed: 2026-11-14, 18:21 EST (`TZ=America/New_York date`), fetched by the API's /bill/url route (the only download in this task).
- Ingest metadata: amended_sections ["166.04151"], sunset_date 2033-10-01, applies_to "state"; warning `sunset_applies_to_subsection`.

### Live compile

- Provider from the compile log: `navigator`, model `gemma-4-31b-it`, host `api.ai.it.ufl.edu`, prompt_version `extract-v2`, status ok. The API held the provider settings; no key was seen or sent by this session.
- Steps: split 56 clauses from 1 input (0.021 s); resolve_statute 0 sections fetched; extract 66 proposals from 56 clauses (27.259 s); attach_quotes "3 quotes not found in their clause"; score mean confidence 0.90; flag 43, "5 rejected".

### Draft (GET /api/projects/{id}/draft)

- 66 draft rules: pending 61, approved 0, edited 0, rejected 5 (r062, r063, r064, r065, r066). runnable false (every pending rule is a problem until reviewed).
- **28 rules flagged not_consumed_by_engine** (flag in the rule note, from compiler verify): r001, r005, r007, r008, r009, r012, r013, r014, r015, r016, r017, r022, r023, r026, r032, r041, r043, r044, r045, r046, r047, r048, r050, r054, r056, r057, r058, r059. All 28 are pending.
- The draft view's `not_consumed` list (field names the registry does not know) has 28 fields: adjacent_parcel_inclusion_allowed, adjacent_single_family_development, allowable_uses, attorney_fees_max_usd, building_moratorium_enforcement, commercial_industrial_land_area_share, exempt_airport_zone, exempt_conservation_easement, exempt_everglades_protection_area, exempt_farm_operations, exempt_military_installation_proximity, exempt_potable_water_supply, exempt_recreational_uses, exempt_sewer_repair, exempt_waterfront_industrial, floor_area_ratio_multiplier, land_use, mixed_use_residential, moratorium_max_duration, moratorium_period_window, municipality, nonresidential_sqft_share, parcel_separation_max_distance, parking_distance_max, residential_sqft_share, story_height_max, transit_oriented_development, transit_oriented_development_area.
- Observation (not a bug claim yet): rejected r065 (exempt_potable_water_supply) and r066 (exempt_sewer_repair) use unknown fields that appear in the `not_consumed` field list, but their notes carry no not_consumed_by_engine flag. The field list and the flagged-rule list therefore count different things. Recorded for Task 2 review.
- These 28 rules have **no effect on the pilot run**: the engine does not read their fields.
- In the committed rules/livelocal.yaml (0.3.0, 38 such flags), the Live Local parking-cut rule (r008, 600 ft) and the TOD rules (r009/r011) lose that flag only in V19 WP3, and the engine first reads them in V27a (after L0b, with the V22 network distances). So the old-engine pilot models none of them. (Those rule ids are livelocal.yaml ids, not this draft's ids.)
- 38 rules use registry fields (approval_by_right, affordability_share, transit_distance_m, max_density_du_per_acre, height_max_stories, parking_min_per_unit, exempt_*, sunset_date, effective_date, affordability_term_years).

### Raw files (docs/reports/v2/pilot-A/)

- 01-create.json (project), 02-bill.json (bill info), 03-compile-job.json (job with steps), 04-draft.json (full draft view).

### Blockers so far

- None. No 409 no_store, no_parcels or rules_pending was hit (no run sent yet).

### STOP before step 5

Rule review and commit are the team lead's, in the UI, in this pilot project only:
http://localhost:5173/workbench/projects/pilot-a-alachua-s-166-04151-dfb7af/review
(GET of that route: 200; app proxy GET /api/projects/{id}/draft: 200.)

### SKILLS USED

- playwright-skill (~/.claude/skills/playwright-skill/SKILL.md): the walk scripts were written outside the repo (scratchpad) and run headless with the app's own @playwright/test install. The skill's dev-server detection was skipped because the app URL was already known.
- performance-profiling (~/.claude/skills/performance-profiling/SKILL.md): measure, then analyse. No optimisation was done (PA makes no code changes). Lighthouse was not run.
- ux-audit (~/.claude/skills/ux-audit/SKILL.md): Nielsen heuristics 1 (visibility of system status) and 2 (match with real world) were used to judge the W1, W3 and W6 findings below. The full audit and friction log are Task 2's job.

## EVIDENCE, part 2

### Commit check (2026-11-14 18:27 EST)

- The coordinator relayed the team lead's "Done, approved". The API does not show it:
  - GET /api/projects/pilot-a-alachua-s-166-04151-dfb7af/rules returns `[]`.
  - The project's rules_versions is `[]`, and the project list shows latest_rules_version None and run_count 0.
  - GET /draft still shows pending 61, approved 0, edited 0, rejected 5, and runnable false. The draft hash is unchanged (1337a35b...).
  - api.log has no PATCH /draft/rules or POST /rules/commit request.
- So no committed rules version exists for this project on the API at 127.0.0.1:8000. Steps 6 and 7 were not started. Session PA is stopped and waits for the team lead.

## EVIDENCE, part 2 (resumed after the team lead's commit)

### Committed rules (re-check 2026-11-14 18:55 EST)

- GET /api/projects/pilot-a-alachua-s-166-04151-dfb7af/rules returns version **1.0.0**: hash 558b32e7933eac238f18ce08bdd31a478478424961832671ea50756e66d20084, committed_at 2026-11-14T23:54:38.462364Z, reviewer "goshtasb", note "test".
- GET /rules/1.0.0 (the committed file): 66 rules, **approved 58, edited 1, rejected 7**.
- The approval was the team lead's, in the UI, in this pilot project only. It does not count as L0a or L0b.

### Step 6: check, then run Alachua

- Check: these are the GETs W5 makes. GET /rules took 0.058 s, GET /layers 0.257 s, GET /layers/removed 0.019 s (returned `[]`) and GET /runs 0.011 s (no runs yet). Load was 12.31 21.40 32.43 before and after. No blocking reason was returned.
- Run: `POST /api/projects/{id}/runs` with body `{"counties":[11]}`. Draws, seed and benchmarks were left out. The W5 page also sends `{}` with no benchmarks, so the run has no benchmark scenarios. The assumptions/fl-2026q3.yaml defaults applied: 1,000 draws, seed 42, metric permits_authorized, horizon 5 years. The response was 202 in 0.725 s, job 22457520a51259c33a456d0c0cdd12f6, data pin 056bd39b...
- Run id (run_hash): **0abd67cc73104d515bae60dee2dff9007387d79ad5ec70b229dec4765d041372**. rules 1.0.0 (558b32e), assumptions fl-2026q3 1.9.0 (716aa15), data 2026-11-07, engine 0.0.0.
- No 409 no_store, no_parcels or rules_pending was returned. Not BLOCKED.

### Alachua run measurements (machine Mac14,2, Apple M2, 16 GiB)

| Measure | Value | How |
|---|---|---|
| Wall (job) | 15.72 s | job started_at 23:56:16.622Z to finished_at 23:56:32.345Z |
| Wall (engine stages) | 7.131 s total | run.log: chunk 11 deterministic and histograms 6.727 s; draws and simulation 0.114 s; aggregation and tornado 0.013 s; write results 0.003 s |
| Job steps | load inputs 0.078 s; read parcels 0.590 s; today table and write 2.598 s; scenarios (threads, wall) 0.383 s | GET /api/jobs/{id} steps |
| CPU, run child (pid 29323) | at least 5.81 s | `ps -o time=` sampled every 0.5 to 1 s; the last sample was about 1.4 s before the child ended, so this is a lower bound |
| Peak memory footprint, run child | at least 1,039 MB | `footprint -p` phys_footprint_peak at the last sample (the footprint was 722 MB at that moment) |
| Max RSS sampled, run child | 744.5 MB | `ps -o rss=` |
| API process (pid 72826) | CPU 0:12.35 -> 0:13.23 (0.88 s); phys_footprint_peak 170 -> 291 MB | snapshots before and after |
| Load before / after | 11.65 21.11 32.27 / 14.51 21.13 32.01 | `sysctl -n vm.loadavg` |

- Label: **load-affected, load 11.65**. This is not usable as the old-engine baseline.
- SHARED MACHINE repeat: the last load check was 11.95 15.90 26.32 at 19:01 EST, still above 4. So the Alachua timing was **not repeated**. Repeat it once the 1-minute load is under 4.

### Feasible parcels (funnel of the pilot run)

- all parcels 107,934; in scope 107,934; option base 81,121; **eligible 0; fits 0; feasible 0**; missing inputs 81,266; no estimate 0; permits_authorized_median 0. In counties.json, residential_parcels is 81,121, parcels_affected 0, newly_feasible 0, coverage_tier not_computed and proxy_zoning true.
- The feasible-parcel count is **0**. So the cost cause applies, as at the last measured run (2026-10-11): the default costs made no Alachua parcel feasible (docs/method.md:892-896; docs/defaults-review.md section 4). In this run the funnel is already 0 at **eligible**, one stage before the cost (fits/feasible) stages. The 0 does not only come from costs.
- Observation for Task 2 (not a bug claim): "missing inputs" is 81,266, which is more than the option base of 81,121.

### Calibration (`uv run b2p calibrate --run <run folder>`)

- Exports: B2P_WORKSPACE = PA-workspace; B2P_DATA_DIR = PA-scratch/data; B2P_DATA_LOCK = PA-scratch/data.lock; B2P_FGIO_GDB = PA-scratch/data/Parcels.gdb; B2P_LAYERS_DIR = PA-workspace/layers. ROOT/bill2parcel/data was never used.
- `/usr/bin/time -l`: 1.99 s real, 1.10 s user, 0.22 s sys; maximum resident set size 218,152,960 bytes. The peak memory footprint of 10,289,632 bytes is the uv wrapper process only. Load was 12.85 20.04 31.18 before and after: **load-affected, load 12.85**.
- calibration.json (backtest, Alachua 12001, metric permits_authorized, years 2015 to 2025, 11 years observed): **modeled median 0.0/yr, p10 0.0, p90 0.0** vs **observed mean 1,971.0 units a year**. Error -1,971.0, pct_error -100.0. Observed by structure (annual means): 1-unit 779.7; 2-units 4.9; 3-4 units 1.6; 5+ units 1,184.7. permits_layer present.
- Label: "old engine (before V17-V21), not calibrated (no V20 alpha fit to Census permits): backtest on the pilot run = modeled median 0/yr (p90 0) vs observed mean 1,971 units a year, Alachua".
- The gap has two causes:
  - (1) Coverage: the old engine counts only units the bill options make feasible. The Census BPS counts every new privately owned unit and leaves out ADUs that are not a separate structure (limitation permits_exclude_adus; docs/method.md:888-891).
  - (2) Costs: the feasible count is 0 (see above).
- The last measured value was median 0, p90 9.6 vs 1,971 (docs/method.md:892-895). This run gives p90 0.
- No default was tuned.

### Step 7 and screen walk (Playwright, headless Chromium 1440x900, light and dark)

- The scripts ran from the scratchpad with app/node_modules/@playwright/test. Every non-GET request to /api was aborted by a route guard, so no decision or commit could happen during the walk. 0 writes were attempted. The walk took 78.7 s.
- Screens walked: 15 workbench and F3 screens in 2 themes = 30 screenshots. A second pass covered 5 F3 pages with the fixture run hash in 2 themes = 10 more. 40 PNGs in total.
- Video: walk-workbench-light.webm and walk-f3-fixture-light.webm, plus GIFs from ffmpeg (walk-workbench-light.gif, walk-f3-fixture-light.gif). Caption: "old engine (before V17-V21), not calibrated (no V20 alpha fit to Census permits): backtest on the pilot run = modeled median 0/yr (p90 0) vs observed mean 1,971 units a year, Alachua". Video and GIF files are kept outside the repo in worktrees/PA-scratch/media (7 MB, project lead 2026-11-14), not committed.
- Console errors: 2 per theme, both "Failed to load resource: 404". They fit the two deliberate unknown-id requests (W2b unknown project, and the F3 pages with a run hash not in the workspace).
- No horizontal page overflow (scrollWidth minus innerWidth = 0) at 1440 px or at 375 px (M8).

| Frame | Route | Result | Files |
|---|---|---|---|
| W1 | /workbench/projects/{id} | renders; see PA-4, PA-5, PA-6, PA-7, PA-8 | W1-project-{light,dark}.png |
| W2 | /draft | renders the compile steps (56 clauses, 66 proposals, 27 s) | W2-draft-*.png |
| W2b | /workbench/projects/no-such-project-pa/draft | error state "The API refused this request. There is no project no-such-project-pa." | W2b-draft-error-*.png |
| W3 | /review | renders, 66 of 66 decided, Edited 1; see PA-9, PA-10 | W3-review-*.png |
| W3c | /review, Commit rules v1.1.0 | the dialog opens (58 approved, 1 edited, 7 rejected, 0 undecided). Closed with Cancel, not committed | W3c-commit-*.png |
| W3d | /review, Reject | **NOT TESTED**: all 66 rules are decided, so no Reject button is rendered. Reaching it would mean undoing a decision, which is not allowed | W3d-reject-*.png (shows the page with no button) |
| W3e | /review, Edit | **NOT TESTED**: same reason as W3d | W3e-edit-*.png |
| M8 | /review at 375x812 | renders "66 of 66, Every rule is decided", Reviewer name, Commit rules v1.1.0 | M8-review-phone-*.png |
| W5 | /check | renders: rules v1.0.0 (558b32e), 26 layers, compared with the pilot run "(unpublished)", "No input changed" | W5-check-*.png |
| W6 static | /runs/{run} | renders the headline, county table, funnel and tier map; see PA-11 | W6-results-*.png |
| F3 map, table, ?geo=county:12001, /why | /fl/hb/r?...&run_hash=<pilot run> | "This run is not in this workspace": the F3 pages read the FixtureSource only before V28, so the pilot run cannot be shown. This is expected, not a bug | F3-results-*.png, F3-county-12001-*.png, F3-why-*.png |
| F3 with the fixture run | /fl/hb/r?view=map / view=table / geo=county:12001 / why, run_hash cafe... | render the "Illustrative demo" FIXTURE banner and synthetic numbers; see PA-12 | F3fx-*.png |

### Bugs and team notes (PA-n)

Recorded from the team lead's approval session and checked by the lead in the browser. Severity for Task 2 is set by the team lead:
- **PA-1 -> V28 (major).** Approve, Edit and Reject stay disabled until Reviewer name is filled AND that rule's Read box is ticked. The disabled buttons show no reason, so the team lead thought they were broken.
- **PA-2 -> V28 (major).** At about 800 to 1070 px the review layout squeezes the rule card column to one word per line. At 1280 px a large main column stays empty while scrolling.
- **PA-3 -> V28 (blocker).** "Commit rules v1.0.0" rendered at x about 2,934 px in a 1,071 px viewport (the header overflows to the right). A normal user cannot reach it without scrolling sideways, so this blocks commit. The walk found no overflow at 1440 px, so the bug depends on viewport width.

Found in this walk:
- **PA-4 -> V28.** The W1 step "Commit rules version v0.1.0" shows the draft version (0.1.0), but v1.0.0 is committed and W3 offers v1.1.0 next. (W1-project-light.png)
- **PA-5 -> V28.** W1 step 5 "Preview and publish" says "Needs a finished run" and "Cannot start yet", but one finished, unpublished run exists. (W1-project-light.png, full page)
- **PA-6 -> V28.** The W1 "Recent runs" card cuts the 64-character run id at the card's right edge at 1440 px, and the rest of the card is empty space. (W1-project-light.png)
- **PA-7 -> V28.** Status strings shown that are not in app/src/api/vocab.ts: run status "Unpublished" (W1) and "(unpublished)" (W5); task states "Done", "Ready: v1.0.0 committed", "Cannot start yet"; rule statuses "Approved", "Pending", "Edited", "Rejected". They come from workbench/copy.ts (F5 listed them as vocab candidates). vocab.ts holds none of them.
- **PA-8 -> V28 (low).** "1 runs" in the W1 side nav and W1 results row (plural with a count of 1).
- **PA-9 -> V28 (low).** With no change since v1.0.0, W3 and M8 still offer "Commit rules v1.1.0", and the dialog lets the same 58/1/7 set be committed again as a new version. Not tested to the end, because committing is not allowed.
- **PA-10 -> V28 (low).** When no rule is focused, the W3 clause panel says "Quote not checked yet", although the compile checked every quote (only 3 were not found).
- **PA-11 TEAM NOTE -> V30.** W6 shows a headline that reads as "0 homes": "About 0 more homes; in 8 of 10 futures between 0 and 0.", next to "Baseline: backtest not passed (6 origins)". The range marker is a filled teal dot. The tier map has no outcome colour, so there is no V29 note. (W6-results-light.png)
- **PA-12 TEAM NOTE -> V30.** The F3 fixture pages (map, table, county 12001) show a headline number ("median of about 4,800 over five years"; county "About 1,700 more homes") while the stamp reads "Baseline: backtest not passed (6 origins)". The map uses tier greys only and says "Outcome colour appears only where a county passes its backtest", so there is no V29 note. (F3fx-map-light.png, F3fx-county-12001-light.png)
- No "passed" stamp appeared on any screen.

### Raw files added (docs/reports/v2/pilot-A/)

- 40 PNG screenshots, 2 webm videos, 2 GIFs.
- walk-results.json: per screen URL, h1, overflow, page text and console errors.
- walk-f3-fixture.json.

### Status after part 2

- Not BLOCKED. Open items:
  - The Alachua timing repeat under load 4 has not been done yet.
  - W3d and W3e were not tested live (no undecided rule is left).
  - The UX Researcher friction log is Task 2.
- Nothing committed.

SKILLS USED: ux-audit (~/.claude/skills/ux-audit/SKILL.md, Nielsen heuristics for the friction log), playwright-skill and performance-profiling (Task 1, see EVIDENCE part 1), caveman (terse notes).

READY: unblocks none
