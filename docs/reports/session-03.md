# Session 03 report: remaining layers

Branch `s03-layers`, worktree `~/code/bill2parcel-s03`. Started 2026-10-04, paused 2026-10-05 (laptop restart), finished 2026-10-09. Main (with Session 07) merged in at 1e0cfb8. Data `~/code/b2p-data` (B2P_DATA_DIR), parcels from `~/Desktop/Parcels.gdb` (B2P_FGIO_GDB). All real figures are the Alachua sample (CO_NO 11, FIPS 12001).

## DONE

- 12 new layers, each `layers/<id>/manifest.yaml` + `fetch.py`, sources opened 2026-10-04/05 from official sites only:
  - `rents-hud`: HUD FY2027 county FMR + SAFMR (effective 2026-10-01). FL rows.
  - `income-limits-fhfc`: Florida Housing 2026 rental limits PDF (effective 2026-05-01). 67 counties, all categories. Local only, never committed.
  - `construction-cost-bps`, `permits-bps`: Census BPS annual county files 2015-2025. FL rows. Cost proxy labeled estimate; permits for calibration.
  - `flood-nfhl`: FEMA NFHL layer 28, `DFIRM_ID='12001C'`. Alachua.
  - `transit-gtfs`: Gainesville RTS Fall 2026 feed. Alachua.
  - `millage-dor`: DOR 2025 county millage table (67) + Alachua 2025 TACD PDF (per taxing-authority code).
  - `impact-fees`: hand table `fees.yaml`, 87 Alachua rows plus other counties, each row official source URL, page, quote, effective date; two independent fact checkers per row.
  - `zoning-verified`: Alachua ZoningCountyWide (all 10 jurisdictions) -> 8 classes via `classes.yaml` (each code with quoted official district text or 'other' with reason). Other six counties' endpoints documented, not fetched.
  - `zoning-proxy`: DOR use code (all 100 codes, 2026 Users Guide) + GeoPlan FLU_L2 2020 (23 codes, FGDL metadata) via `lookup.yaml` with confidence and reason per row.
  - `bebr-projections`: BEBR Bulletin 203 (medium series) + Bulletin 202 households -> demand ceiling, labeled estimate.
  - `acsc-boundaries`: FDEP Areas of Critical State Concern (5 areas, statewide).
- Engine: `arcgis.py` (paged ArcGIS queries with count, id, size, time and geometry checks), `parcels.py` + `parcels_view.py` + `parcels_view.sql` (parcel joins: ZIP rent with county fallback, flood zone by precedence, nearest stop within 1 mile, millage by TACD, zoning verified-else-proxy, ACSC, fees, ceiling, limits), `transport.py` (download deadline, byte budget, peer address check), `zip_guard.py`, `pdf_forms.py`, `xlsx_rows.py` (hostile-file guards; after the simplification pass `pdf_forms.py` also holds the decode guard and `xlsx_rows.py` the xlsx element caps). `manifests.py`: consumer step `calibration`.
- CLI: `b2p data proxy-accuracy --county N` (overall and excluding verified other).
- `layers/index.yaml`: 17 layers. `assumptions/fl-2026q3.yaml`: HUD FY2027 and FHFC 2026 cited with URLs, opened 2026-10-04, verified true (only those two). `docs/data.md`: one section per layer.
- 133 commits vs main; 128 files changed, +20,887 / -177.

## NOT DONE

- Statewide fetch of every map layer: statewide deferred by user decision (data rule). Code accepts all counties; only Alachua run.
- Verified zoning for Miami-Dade, Broward, Orange, Hillsborough, Pinellas, Leon: endpoints, counts and terms recorded, not fetched (data rule).
- `impact_fee_total_sf` NULL for all 107,934 Alachua parcels, each with a reason: Alachua school impact fee NOT FOUND; county fees per sq ft; Gainesville mobility fee adoption NOT FOUND; Archer, Micanopy, Waldo, La Crosse, City of Alachua own fees NOT FOUND.
- Monthly BPS series: Alachua absent from monthly files 2015-2021; annual series used.
- Plan text says fifteen layers; real count 17 (5 from S00-S02 + 12 new). Plan file not edited (private).
- Review loop: 6 adversarial rounds ran; round 6 still confirmed 2 findings (both fixed and checked). No fully clean round. Later rounds were hostile-server hardening (see DECISIONS 3).

## BUGS

- Repeated ArcGIS pages accepted -> count matched but ids repeated -> require distinct object ids -> `test_query_raises_when_the_server_ignores_the_offset_and_repeats_a_page`.
- flood_reason wrong on 107,930 zoned parcels -> view coalesced NULL reason to 'no flood-nfhl data' -> fallback only when zone NULL -> flood_reason tests in `test_parcels.py`.
- Zoning class and confidence from different polygons -> class from stored zclass, confidence from table -> both from `classes.yaml` by the chosen polygon -> `test_parcels_rules.py`.
- `_best` IndexError with no candidate shapes -> clamp hid empty case -> return -1 -> all-unclassed partition test.
- Utility water/sewer charges summed into impact fee total -> category not filtered -> view excludes water and sewer -> `test_parcels_fees.py`.
- Gainesville 0103RH1/RH2 and City of Alachua 0101PD-COMM classed without district text -> table rules not applied -> 'other' with reason (PD-COMM cites Sec. 3.6.3(D)) -> `test_zoning_verified_records.py`.
- Bus feed license 'Public Domain' taken from a 2022 listing of an older feed -> manifest now quotes the listing, its date and feed, and states the Fall 2026 zip carries no license text.
- Redirect to a host name resolving to an internal address passed the literal-IP check -> `vet_peer` checks the connected peer address -> `test_transport_peer.py`.
- Hostile files: PDF form/object-stream bombs (27 KB PDF took 70.4 s, 838 MB; now refused in 0.02 s), xlsx dimension/cell/attribute floods, zip member count and size lies, GTFS header width, dripped HTTP headers, unbounded geometry repair -> caps and deadlines with tests (`test_xlsx_attribute_caps.py`, `test_zoning_verified_hostile.py`, `test_layer_millage_refusals.py`, `test_download_tls.py`, others).
- Tests broke after a real fetch (asserted stale manifests) -> stale checks on copied layers dir -> `test_status_s03.py`; manifests now byte-identical after fetch -> byte-for-byte write_manifest test.
- construction-cost-bps left empty tmp folder -> cleaned on success and failure.
- `nohup b2p data fetch --all &` threw every running layer away on a hang-up (and a background job on Ctrl-C) -> each fetch process installed its own SIGHUP/SIGINT handler over the ignored one it inherited -> a stop signal inherited as ignored stays ignored, as with one worker -> `test_registry_fetch_ignored_signals.py` (SIGHUP and SIGINT, 3 and 1 workers); the Ctrl-C tests now set SIGINT themselves, so they also pass when pytest runs as a background job.
- A second Ctrl-C during `fetch --all` could leave a layer with new data beside its old manifest (old status, coverage and snapshot; or `data/<layer>` missing if the kill fell between the two renames of the swap) -> the parent's second-Ctrl-C SIGKILL reached a fetch process inside its swap and manifest write (`_COMMIT` is a lock within that process only) -> each fetch process also holds a lock shared with the parent around the commit, and the parent takes that lock before it kills the process, so a commit in progress finishes first -> `test_registry_fetch_second_stop.py` (failed before the fix: manifest stayed `status: stale`, `snapshot: null` beside the new Parquet). Normal path unchanged: `fetch_all` of 6 synthetic layers, 3 workers, median of 5, two rounds: before 0.589 / 0.581 s, after 0.583 / 0.587 s (noise). No data output changes, so the real fetch was not re-run.
- Session report gave stale simplicity figures (engine 24 files, cap met; arcgis.py 498) -> `fingerprint.py` and `transient.py` were added by review fixes after the simplification pass and the report was not updated -> NUMBERS, CHECKS, SIMPLIFICATION PASS and question 2 now give 26 files (18 + 8, cap NOT met) and arcgis.py 541 -> docs only, no test (checked with `ls engine/b2p/*.py engine/b2p/compiler/*.py | wc -l` = 26, mypy 27 source files).

## NUMBERS

Tests (real, run by lead 2026-10-09, Node 22.22.3):
```
pytest: 1725 passed in 131.13s
vitest: Test Files 7 passed (7), Tests 128 passed (128)
playwright: 32 passed, 22 skipped (conditional by design)
make lint: rc 0 (ruff clean, 176 files formatted, mypy no issues in 26 source files, tsc clean)
```
Python checks re-run 2026-10-10 after the review fixes (engine 26 .py files): pytest 1814 passed in 157.25s; ruff check clean; ruff format 192 files formatted; mypy no issues in 27 source files.
After the second-Ctrl-C fix (2026-10-10): pytest 1815 passed in 160.17s; ruff check clean; ruff format 193 files formatted; mypy no issues in 27 source files.
Status (Alachua sample, real, `b2p data status`):
```
counties-census        connected  2025-09-23  67       statewide
places-census          connected  2025-09-22  411      statewide
parcels-fgio           partial    2025-12-30  107,934  1 of 67 counties (11)
nal-dor                partial    2026-07-27  109,378  1 of 67 counties (11)
property-insurance     proposed   -           -        none
rents-hud              connected  2026-08-31  1,619    statewide
income-limits-fhfc     connected  2026-05-21  1,329    statewide
construction-cost-bps  connected  2026-05-14  2,948    statewide
permits-bps            connected  2026-05-14  2,948    statewide
flood-nfhl             partial    2026-04-20  3,391    1 of 67 counties (11)
transit-gtfs           partial    2026-08-24  972      1 of 67 counties (11)
millage-dor            connected  2026-02-05  82       statewide
impact-fees            partial    2026-10-04  87       1 of 67 counties (11)
zoning-verified        partial    2026-08-26  7,948    1 of 67 counties (11)
zoning-proxy           partial    2021-04-01  4,243    1 of 67 counties (11)
bebr-projections       connected  2026-02-03  67       statewide
acsc-boundaries        connected  2010-04-19  5        statewide
```
(Statewide = all Florida rows of a Florida table.)
- Fetch from an empty data dir: 254.57 s, same figures as main data dir. Data dir 69 MB.
- ArcGIS fetch speedups, re-measured 2026-10-10 with bytecode parity (compileall in every venv, one untimed warm-up per tree, `fetch <layer> --counties 11` on the replay cache, median of 9 in rotating order, Parquet sha256 identical in all 144 timed runs; machine shared with other jobs, load average about 10 on 8 cores). 444c100 -> e89be35 (float-array rings) -> be0d04c (no geometry for date-only queries): flood-nfhl 5.637 -> 5.080 -> 4.670 s (-0.97 s, -17%); zoning-verified 1.867 -> 1.787 -> 1.823 s; zoning-proxy 1.037 -> 0.994 -> 0.995 s; acsc-boundaries 0.721 -> 0.665 -> 0.661 s. These replace the figures in the two commit messages (flood 9.350 -> 6.984 and 8.663 -> 6.663 s, verified 3.584 -> 2.578, proxy 2.338 -> 1.542, acsc 1.783 -> 0.967 s): their 'before' venv had no .pyc files and ran with PYTHONDONTWRITEBYTECODE=1, so every 'before' process recompiled its imports. Only flood-nfhl gains clearly; the other three gain under 0.1 s.
- Parcels view: 107,934 rows = distinct parcel ids = Session 02 count.
- Rent: zip 107,770, county FMR 164, NULL 0. Alachua FY27 FMR 0-4BR 1197/1241/1471/1806/1933.
- Zoning: verified 107,801, proxy 133, NULL 0. Verified classes: single_family 42,904; other 22,586; agricultural 22,134; multifamily 9,181; mixed 5,949; commercial 2,388; industrial 1,659; two_family 1,000.
- **Proxy accuracy (Alachua, real): 63,268 of 107,801 = 58.7%; excluding verified other 62,610 of 85,215 = 73.5%.** By basis (verified not other): use code 0.736 of 67,168; FLU 0.737 of 17,869. 1,000 verified two_family never match (no DOR duplex code).
- Flood: zone 107,930, outside every polygon 4. Transit within 1 mile 58,682, beyond 49,252.
- Millage: TACD 107,789, county fallback 145. Gainesville 3600 = 22.1474, 3700 = 22.2493.
- Ceiling: 1,389.224 units/yr = (314,600 - 298,485) / 5 / 2.32 (estimate).
- Limits: Alachua 120% 2BR rent 2,676; 80% 2BR 1,784.
- ACSC in Alachua: 0. Impact fee total filled: 0 of 107,934.
- Engine: 26 .py in engine/b2p (18 top level + 8 compiler from S07). The simplification pass took it from 25 to 24; review fixes then added `fingerprint.py` (733dde1, 2026-10-09) and `transient.py` (7286b84, 2026-10-10). 9 at session start, 17 at main.
- Graph: `graphify update .` -> 7,440 nodes, 16,817 edges; mirrored to docs/graph.
- Agents: 4 workflows, about 549 agents, about 50M subagent tokens.

## CHECKS

- [x] make test pass (above).
- [x] make lint clean.
- [x] Screens: none touched (no app files changed by S03).
- [x] No unlabeled fixture numbers; docs figures match manifests and real store (sampled by independent gate).
- [x] No dataset committed (git ls-files data-extension check empty).
- [x] CI on pushed commit b242e66: success https://github.com/GoshtasbSh/bill2parcel/actions/runs/37949151914 (CodeQL off while private, as S00-S02).
- [x] SBOM: `make sbom` rc 0 (python CycloneDX 1.5, 35 components; app 1.6, 138).
- [x] Graph updated.
- [x] Report written.
- [ ] Simplicity budget: USER DECISION (question 2). File count NOT met: engine 26 files (cap under 25); the pass reached 24, then review fixes added `fingerprint.py` and `transient.py`. The rule of files under about 300 lines is also broken: arcgis.py 541, pdf_forms.py 343 (298 + pdf_decode.py 117 folded in), transport.py 309, millage-dor fetch 308, cli.py 676 (645 at main, Session 07, left alone). See SIMPLIFICATION PASS.

Session evaluation script (independent evaluator, real Alachua):
1. [x] fetch-sample from scratch + status: 17 layers, statuses honest.
2. [x] No empty rent; every parcel has zoning class and source flag; municipal parcels have place codes.
3. [x] Proxy accuracy recorded (58.7% / 73.5%).
4. [x] Every manifest names a license (verbatim terms or 'no license stated by publisher (checked ...)'); source URLs match fetch constants.
5. [x] Assumption set cites HUD FY2027 and FHFC 2026 with 2026-10-04 dates.

## SIMPLIFICATION PASS (2026-10-09)

Commits `S03 simplify: ...` (d839480 to the report commit). Only Session 03 files; Session 07 compiler files untouched.

- Engine .py files 25 -> 24: `pdf_decode.py` folded into `pdf_forms.py`. `check_cells` and its caps moved from `zip_guard.py` to `xlsx_rows.py` (the only xlsx module).
- Lines (wc -l, before -> after): arcgis.py 539 -> 498, zip_guard.py 393 -> 142, transport.py 332 -> 309, pdf_forms.py 298 + pdf_decode.py 117 -> 343, xlsx_rows.py 94 -> 297; the seven Session 03 engine files 2,189 -> 2,003. millage-dor fetch.py 314 -> 308, pdf_text.py 310 -> 287, xlsx_cells.py 120 -> 104; income-limits-fhfc fetch.py 305 -> 295. engine/tests .py 21,870 -> 21,709.
- How: shorter headers (two or three sentences), cap comments and docstrings (measured figures kept where they justify a cap), one message per refusal instead of copies, `TooManyForms` and `TooManyFonts` now subclass `Refused` so each PDF reader catches one class (new test: both readers name the file at the form cap), `pdf_columns.py` loaded once by millage-dor `fetch.py`, one shared test loader `engine/tests/synth_script.py` instead of fifteen copies, refusal tests moved next to their sibling refusal files. No protection removed; no test dropped (1,725 -> 1,728 tests: the new form-cap test runs for 2 readers, and the 3 transit license tests became 4 parametrized cases).
- Not split: arcgis.py (498 after the pass, 541 now after review fixes) and pdf_forms.py (343) stay single files, since a split would have brought the engine back to 25 files. After the pass, review fixes added `fingerprint.py` (140 lines) and `transient.py` (98 lines), so the engine is now 26 files and the cap is broken again (see question 2). Test files still over 300 (all within 11 lines): test_layers_boundaries 311 (303 at main), synth.py 305 and test_download.py 305 (Session 02 files), test_layer_acsc 306, test_layer_flood 306, test_layer_zoning_proxy 304, test_parcels 303. cli.py 675 (676 now) is mostly Session 07 (645 at main): left as is.
- Same outputs: before and after, sha256 of all 18 Parquet files under ~/code/b2p-data (after `b2p data build-store` with B2P_FGIO_GDB), `b2p data status`, `b2p data proxy-accuracy --county 11` and the build-store report are byte-identical (the store was also rebuilt once before the pass to show the build is deterministic). Layers were not fetched again.
- Checks after the pass (2026-10-09, make recipes on Node 22.22.3 from nvm; the nvm default stays 20): pytest 1728 passed; vitest 7 files, 128 tests passed; playwright 32 passed, 22 skipped; ruff check clean, ruff format 177 files formatted, mypy no issues in 25 source files, tsc clean.

## DECISIONS

User (2026-10-04): no assumptions, every value from an opened official source, NOT FOUND over guesses; FHFC limits used locally only, never committed or republished; Florida tables keep 67 county rows, map layers Alachua only; proxy uses GeoPlan FLU 2020 statewide; impact fees and licenses from official government/publisher sites only.

Lead rulings: 17 layers, not 15; HUD FY2027 is 'current fiscal year' (effective 2026-10-01); BEBR medium (BEBR's own recommendation) with BEBR 2025 household size 2.32; permits from annual files; flood snapshot = newest FIRM/LOMR change; impact fee NULL never 0, 'none levied' only with a quote; water/sewer not in impact fee total; verified zoning confidence 1.0 only with quoted district text.

Questions for user:
1. FHFC terms forbid republishing: email Florida Housing for written consent before any public display (Session 14).
2. Simplicity: the simplification pass (2026-10-09) brought the engine to 24 .py files, but review fixes since then added `fingerprint.py` (140 lines, 733dde1) and `transient.py` (98 lines, 7286b84), so the engine now holds 26 files (18 top level + 8 compiler) and the cap under 25 is NOT met. Files over about 300 lines: arcgis.py 541, pdf_forms.py 343 (made by folding pdf_decode.py in), transport.py 309, millage-dor fetch.py 308, and cli.py 676 (Session 07). Options: (a) accept 26 files and these lengths; (b) fold the two new modules into existing files to get back to 24 (fingerprint.py is used only by layers/parcels-fgio/fetch.py; transient.py by registry.py, download.py and that fetch.py), which makes those files longer; (c) ask for splits, which raise the file count further. Which?
3. Review stopped after 6 rounds without a clean round; remaining findings were defense against a compromised government source. Accept?
4. Waldo zoning mapped from a plan file whose currency the city has not confirmed.
5. Proxy accuracy 58.7% (73.5% excluding other) vs the prototype's 84% fixture: the prototype figure must not be shown.
6. Merge `s03-layers` into main now?
7. Per-layer worktrees `~/code/b2p-s03-*` (12) can be removed after merge.

## NEXT

Session 04 (engine, deterministic pass). Entry: after merge, `cd ~/code/bill2parcel && git pull && make setup && make test` (Node 22: when the shell's node is older than 22.22.2, make puts the newest nvm v22 first on PATH for its recipes only, so the nvm default can stay 20; checked by `tests/guard-node.sh`). `B2P_DATA_DIR=~/code/b2p-data uv run b2p data status` lists 17 layers. Engine reads `b2p.store.connect()` -> `parcels` view: rent_0br..4br + rent_source, flood_zone/sfha/flood_reason, transit_dist_m/transit_within_1mi, tax_auth_cd/total_millage/millage_source, impact_fee_total_sf + reason, zoning_class/zoning_source/zoning_confidence/zoning_reason, ceiling_units_per_year, in_acsc/acsc_name, income and rent limits at 80% and 120%. Read `docs/data.md`, master plan 1, 3, 4, this report.

READY FOR SESSION 04
