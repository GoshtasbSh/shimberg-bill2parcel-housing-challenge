# Session 02 report: layer framework and parcel layers

Branch `s02-layers`, worktree `~/code/bill2parcel-s02`. Wave 2, built beside Session 07 and touching none of its files. Data dir `~/code/b2p-data` (`B2P_DATA_DIR`).

## DONE

- Registry `engine/b2p/registry.py` (300 lines): scans `layers/` against `layers/index.yaml`. States are connected, partial, proposed, stale, missing and invalid. It reports dependents (the steps from the manifest or the index, plus the assumption keys that cite the layer). It also adds a layer from a form with a license check, removes a layer (containment and symlink checks, data kept) and fetches.
- Fetch helper `engine/b2p/download.py` (299): urllib only. It resumes with Range, retries with backoff, caps size, checks sha256, checks schemes (https only; http only to localhost in tests) and re-checks each redirect. `safe_child` and `_inside` keep downloads in the data dir, `check_zip` refuses traversal and bombs, and `snapshot_of` hashes the Parquet output. Security reviewed.
- Store `engine/b2p/store.py` (300): `D/b2p.duckdb` holds views `counties`, `places`, `parcel_polygons`, `parcel_attributes`, `parcel_place` and `parcels`. `parcels` takes polygons LEFT JOIN NAL on co_no + parcel_id, plus the place found by point in polygon (shapely STRtree, boundary counts inside). `COUNTY_FIPS` maps 67 DOR numbers to FIPS. `join_report`.
- Layers, each a manifest plus `fetch.py`:
  - `counties-census`: TIGER 2025, Florida only.
  - `places-census`: TIGER 2025, incorporated places only.
  - `parcels-fgio`: reads the FGDB by county through `B2P_FGIO_GDB`. Area is in m2 in EPSG:6439. It takes an inside point as lon/lat (EPSG:4269), merges multi-row parcels into one row, and prints manual steps when the variable is unset.
  - `nal-dor`: DOR SharePoint REST, Final roll first, else Preliminary. A county missing from the portal is read from `incoming/nal-dor/`, else the fetch prints manual steps and the layer stays partial. Homestead = `EXMPT_01 > 0`. OWN_* and FIDU_* are never written.
- Contract: `consumer_steps` accepts `map`. `IndexEntry`, `LayerIndex` and `LayerForm` are in `manifests.py`, and the schema was re-exported.
- CLI: `b2p data status | validate | add --from | remove | fetch <id> [--counties] | fetch --all | build-store`.
- Makefile: `make fetch` and `make fetch-sample` (Alachua).
- `docs/data.md`: every layer with source, license, fetch, refresh, limits and the env vars.
- Tests: `test_registry`, `test_download`, `test_layers_boundaries`, `test_layer_parcels`, `test_layer_nal`, `test_store`, `test_sample_and_docs`. The synthetic fixtures are generated at test time (`synth.py`, `synth_nal.py`, `synth_store.py`); no data file is committed.
- Changed: `cli.py`, `manifests.py`, `assumptions.py` (`keys_citing`), `engine/pyproject.toml` (duckdb, pyogrio, pyarrow, shapely, pyproj), root `pyproject.toml` (`pythonpath`), `uv.lock`, `layers/*/manifest.yaml`.
- 12 commits, 2b093ff..9587e82.

## NOT DONE

- Evaluation step 4, the statewide parcel fetch: the user said to use as little storage as possible and fetch Alachua only (about 18 GB free disk). Wall time, disk and row count for statewide are not measured.
- 66 of 67 counties are not fetched (sample only), so parcels and NAL are partial by design.
- The parcels source is the user's local 2025 FGDB (`~/Desktop/Parcels.gdb`, snapshot 2025-12-30). The current FGIO 2026 FGDB was not downloaded (storage).

## BUGS

- Empty filter result replaced good data -> the counties/places fetch could write 0 rows (wrong state code, wrong zip) -> the counties fetch refuses anything but 67 FL rows, places refuses 0 incorporated rows, and `fetch_layer` refuses empty Parquet before the swap -> `test_layers_boundaries` refuse tests (530b953).
- Multi-row parcels -> the 2025 FGDB stores 7,906 Alachua parcels as 17,515 polygon rows (max 51) -> the parcels view had 117,543 rows for 107,934 parcels, so later sessions would count those parcels more than once -> group by (co_no, parcel_id), union the geometry, area of the union, inside point, `polygon_rows` -> `test_parcels_fetch_merges_rows_that_share_a_parcel_id_into_one_parcel`, `test_merged_parcel_area_is_the_area_of_the_union_not_the_sum_of_copies`, `test_merged_parcel_records_how_many_rows_were_merged`, `test_parcels_view_has_one_row_per_parcel_id` (39ef5c0).
- Seminole NAL misnumbered on the portal -> the file is named `Seminole 58 Preliminary NAL 2026.zip` (Seminole is 69, Orange is 58) -> the county comes from the name when name and number disagree; Broward (no number) and "Saint Licie" spelling are handled the same way -> `test_nal_maps_broward_file_without_number_to_county_16` and the name-mapping tests (29c0ffa).
- registry.py 422 lines -> fetch orchestration grew past the budget -> helpers moved to manifests/assumptions/store, now 300 -> same 231 engine tests green (b352221, 8295ab6, 9587e82).

## NUMBERS

Tests (real): `make test` rc 0 -> pytest 232 passed, vitest 1 passed, playwright 2 passed. Engine only: 231 passed (the 232nd is the api smoke test). S01 ended at 103.
Lint: `make lint` rc 0 -> ruff "All checks passed!", 38 files formatted, mypy "Success: no issues found in 10 source files", tsc clean.
Coverage `--cov=b2p`: TOTAL 1273 stmts, 62 miss, 95% (cli 84, download 96, registry 97, store 95, manifests 98, rules 98, assumptions 99, fields 100).
Files: 9 engine files in `engine/b2p` (3 new: registry, store, download). Budget under 25 OK. Lines: registry 300, store 300, download 299, manifests 306, cli 281, rules 312 (S01, untouched), nal-dor/fetch 300, parcels-fgio/fetch 219, counties 65, places 64.
Branch diff vs main: 31 files, +4657 / -25.

Real data, Alachua sample (`make fetch-sample`, B2P_FGIO_GDB = 2025 FGDB):
```
id                  status     snapshot    rows     coverage               used by
counties-census     connected  2025-09-23  67       statewide              map, scope, eligibility
places-census       connected  2025-09-22  411      statewide              scope, eligibility
parcels-fgio        partial    2025-12-30  107,934  1 of 67 counties (11)  map, scope, eligibility, envelope
nal-dor             partial    2026-07-27  109,378  1 of 67 counties (11)  eligibility, pro_forma
property-insurance  proposed   -           -        none                   pro_forma
```
- `make fetch-sample` wall time 131.20 s (real), before the merge fix. `build-store` takes about 4 s.
- Disk: `~/code/b2p-data` 29 MB. No zips or `.part` files left.
- Parcels: 117,543 polygon rows from the 2025 FGDB merged into 107,934 parcels (7,906 parcels from more than one row, max 51).
- Join report: polygons 107,934, attributes 109,378, joined 107,789, polygons_without_attributes 145, attributes_without_polygon 1,589, outside_any_place 50,224. 107,789 + 145 = 107,934, so no polygon was dropped.
- Places holding Alachua parcels: Gainesville 39,021, Alachua 6,240, Newberry 4,916, High Springs 4,147, Hawthorne 1,224, Archer 783, Waldo 646, Micanopy 470, La Crosse 263 (sum 57,710 = 107,934 - 50,224).
- Homestead (EXMPT_01 > 0): 54,567 of 107,934 parcels.
- Lot area (merged, m2): median 1,580.8, min 1.04, max 8,896,587.
- NAL roll: all Alachua rows from 2026 Preliminary (no 2026F for Alachua yet). Portal on 2026-10-03: 2026F 8 files, 2026P 59 files.
- County FIPS check: 67 TIGER counties vs COUNTY_FIPS, 0 mismatches; Miami-Dade 23 -> 12086.
- Live source facts (opened 2026-10-03): FGIO FeatureServer 10,950,718 features statewide, Alachua 118,535 (2026 vintage; the 2025 FGDB has 117,543 Alachua rows). These replace the prototype fixture "10,950,718 rows" only as a source count; the engine sample uses the 2025 FGDB.
- Agents: build workflow 19 agents, 6,230 s, 1.54M subagent tokens; follow-up workflow 10 agents, 3,956 s, 0.65M tokens.

## CHECKS

Master plan section 5:
- [x] `make test` pass (above).
- [x] `make lint` clean.
- [x] Screens: none touched.
- [x] No unlabeled fixture numbers. The docs figures are the real Alachua sample, labeled sample, 2025 polygons and 2026 preliminary roll.
- [x] No dataset committed (`git ls-files` data-extension check empty; guard green).
- [x] CI on pushed commit: ci success https://github.com/GoshtasbSh/bill2parcel/actions/runs/37176760822 ; CodeQL off while the repo is private (same as S00 and S01); Dependabot on.
- [x] Graph updated (`graphify update .` -> 871 nodes, 2424 edges, 86 communities; mirrored to `docs/graph/`).
- [x] Report written.

Session evaluation script (independent evaluator, run twice):
1. [x] Tests + `make fetch-sample`; status lists 4 layers connected/partial with real snapshot dates and insurance proposed.
2. [x] counties-census folder deleted (temp copy through B2P_LAYERS_DIR): `counties-census missing - - - | map, scope, eligibility` + "restore it from git or remove it".
3. [x] Form license proprietary with no free_path: refused rc 1. With a free_path sentence: "added test-prop2 as proposed", visible in status.
4. [ ] Statewide fetch: skipped by user decision (storage).
5. [x] Security read: no subprocess, os.system or shell=; URLs percent-quoted; downloads only under the data dir; OWN_* and FIDU_* never read.

## DECISIONS

User (2026-10-03):
1. Parcels from FGDB only (as the plan says), path `B2P_FGIO_GDB`.
2. Use as little storage as possible: Alachua only, no statewide.
3. NAL: 2026 Final, else Preliminary.
4. Data dir `~/code/b2p-data`.

Lead rulings:
- Layer ids are hyphen slugs (`parcels-fgio`, `nal-dor`, `counties-census`, `places-census`) because the `Slug` contract forbids underscores.
- `layers/index.yaml` added so a layer folder deleted by hand shows `missing` with its dependents.
- Added layers start `proposed` (no fetch command) or `stale` (with a fetch command).
- Fetch status: connected when the layer is statewide or all 67 county partitions are present, else partial.
- Raw zips are deleted after conversion. Owner and fiduciary columns are dropped.
- Correction to the research note: DOR NAL is not browser-only any more. The SharePoint REST API lists and serves the files without login.
- Multi-row parcels are merged into one parcel (union geometry).
- Fixture deviation: the session file asks for a 3-county boundary fixture. The synthetic county file has the 67 Florida county codes (three named A to C, out of order) plus 2 out-of-state counties, because the counties fetch refuses any Florida count other than 67 (WP3 fix). The 3-county intent (filtering, ordering, naming) is still tested.
- Approved: S02 edits to `manifests.py` (306 lines) and `assumptions.py` (`keys_citing`). `rules.py` at 312 lines is carried over from S01. The registry waiver is no longer needed (300 lines).
- Known low items left: `cli.py` coverage 84%; `remove` prints a relative path; any https host is accepted when the base URL env vars are overridden (by design for operators); a slow server can hold a download open (timeout is per read).

Questions for user:
1. Merge `s02-layers` into main now? (Waiting for your word.)
2. For Session 05's full-state timing: download the FGIO 2026 FGDB (about 10 to 15 GB) or keep the 2025 Desktop FGDB? Disk is about 18 GB free.
3. Still open from S00: registration closes 2026-10-07 09:00 ET; CI secret test; public flip.

## NEXT

Session 03 (remaining layers) builds on this framework. Entry: `cd ~/code/bill2parcel && git pull` (after the merge), `make setup && make test`, then `B2P_DATA_DIR=~/code/b2p-data uv run b2p data status`, which shows 4 layers connected or partial. A new layer is a `layers/<id>/manifest.yaml` + `fetch.py` with `fetch(out_dir, counties=None) -> Snapshot`, plus an `index.yaml` entry (or `b2p data add --from form.yaml`). Use `b2p.download.download` and `safe_child` for every HTTP fetch. The parcels view lives in `b2p.store` (`connect()`, `parcels` view, `COUNTY_FIPS`). Read `docs/plans/04-SESSION-03-remaining-layers.md`, master plan 1, 3, 4, and this report.

READY FOR SESSION 03
