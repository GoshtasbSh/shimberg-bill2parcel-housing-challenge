# Session V20-alachua: the Alachua-only data rule and the 100 MB ask rule, path by path

This report covers the lead's request of 2026-11-22. It lists every CLI command, make target, API route and tool that can fetch, build or run data for a county other than 11, or start a single download over 100 MB, and proves that each refuses without the statewide unlock (B2P_STATEWIDE=1, rule A3) or asks first (CLAUDE.md). Gaps got a red test, then a fix. Branch v3/V20-alachua from main ba5ae042. The unlock is set only by monkeypatch inside tests; it was never set in a shell.

## Table: county paths

| path | guard (file:line) | test |
|---|---|---|
| `b2p run deterministic/simulate --counties` | `cli._county_list`, which refuses anything but [11] without the unlock (engine/b2p/cli.py:766-778) | engine/tests/test_alachua_scope.py (list refusal, unlock, exact value 1, simulate exits before any work) |
| `b2p data fetch [id] --counties` / `--all` | `_county_list`; with no --counties, county 11 without the unlock (cli.py:852-854) | test_alachua_scope.py (fetch_all Alachua only / every county only on the server) |
| `make fetch`, `make fetch-sample` | `b2p data fetch --all` [--counties 11 --sample], so the two guards above | engine/tests/test_sample_and_docs.py (fetch target Alachua only; every county only on the server) |
| `make run`, `make run2` | `--counties 11` | as simulate |
| **`b2p reproduce <run>`** | **GAP, fixed: `cli._other_county_run` reads the run manifest's counties and refuses anything but [11] without the unlock, exit 2 (cli.py:786-800)** | **test_v20_alachua_rule.py: refused for [1, 11] (folder and manifest.json forms); passes for [11] and with the unlock** |
| **`b2p run sweep <run>`** | **GAP, fixed: the same guard** | same |
| **`b2p run variant --parent <run>`** | **GAP, fixed: the same guard** | same |
| **`b2p sensitivity --run <run>`** | **GAP, fixed: the same guard** | same |
| `b2p calibrate` | reads the run and the store; it fetches and simulates nothing | n/a |
| `make reproduce`, `make reproduce-sample`, `make judge-walk` | reproduce is guarded above; the sample and judge-walk use the synthetic store only | above |
| `make bench-scale SIZES>1` | bench/cli.py:458-461, exit 64 without the unlock | bench/tests/test_scale.py:662 (refused locally), :674 (default Alachua only) |
| API start (the server's counties setting) | load_settings in the API app module refuses counties other than {11} without the unlock (app.py lines 289 to 292) | api/tests/test_alachua_scope.py |
| API `POST /runs` | body counties must be within the server's (runs.py:1106-1111); exposed binds 403 | api/tests/test_runs.py, test_statewide_exposed.py |
| API `POST /layers/{id}/refresh` | body counties within the server's (layers.py:355-357); exposed 403 | api/tests/test_layers.py, test_statewide_exposed.py |
| **API `POST /runs/{id}/variants`, `/sensitivity`, `POST /runs/{id}/calibrate`** | **GAP, fixed: these take the run's own counties, which the body check never saw. A local server only refused on an exposed bind. Now `app.refuse_other_counties`: 400 county_not_allowed when the run's counties are not all the server's counties, local servers included (app.py, runs.py variant and sensitivity, exports.py calibrate)** | **api/tests/test_v20_alachua_api.py: refused for [1, 11] and [1]; passes for [11]** |
| layers parcels-fgio-rest | its own A3 check (layers/parcels-fgio-rest/fetch.py:48-64) | engine/tests/test_layer_parcels_fgio_rest.py |
| layer parcels-mapdata-dor | Alachua only even with the unlock (TL10) | engine/tests/test_layer_mapdata_dor.py:159 |
| tools/v20_fit_year.py, b2p.vintage_build, tools/v20_rolling.py, fit_write | fixed to Alachua (ALACHUA / FIPS constants); v20_rolling also has the real-scoring hold | the existing module tests; test_v20_rolling (hold) |
| `b2p data proxy-accuracy --county N` | reads the local store only (no fetch, no run); with Alachua-only data nothing else is there | n/a (read only) |

## Table: downloads over 100 MB

| path | guard | test |
|---|---|---|
| **`b2p data fetch --all` without --sample (`make fetch`)** | **GAP, fixed: it pulled every layer, including nal-prior-dor (872,655,425 B listed), with no ask. --all is now capped at 100 MB unless --allow-large (cli.py:879-881); a skipped layer is named with its size and the command plus --allow-large (registry.skipped_problem)** | **test_v20_alachua_rule.py (the cap for --all, --all --sample and --allow-large; the skip message); test_sample_and_docs.py now expects the cap** |
| **`b2p data fetch <id>` for a layer listing over 100 MB** | **GAP, fixed: refused with exit 1, naming the size and --allow-large, before any fetch (cli.py:856-860, registry.listed_over)** | **test_v20_alachua_rule.py: nal-prior-dor refused, fetched only with --allow-large, a small layer not asked** |
| **API `POST /layers/{id}/refresh` for such a layer** | **GAP, fixed: 409 refresh_refused naming the size; before, it queued the 873 MB fetch (202)** | **test_v20_alachua_api.py** |
| `make fetch-sample` | --sample (cap) | engine/tests/test_registry_fetch_all.py:246 |
| per-layer caps | 100 MB in census-seq-vintages, housing-units-pep, parcels-mapdata-dor, sdf-dor and transit-gtfs (unzipped); nfip-policies and oir-premiums note sizes far below it | each layer's tests |
| `b2p geo build/context` | states/fl.yaml:158 max_bytes 100,000,000 per file (engine/b2p/geo.py:662, 713) | engine/tests/test_geo.py |
| bench-scale stores | synthetic copies of local files (no download) | n/a |

## What changed

- engine/b2p/cli.py: `_other_county_run` runs before reproduce, run sweep, run variant and sensitivity. `--allow-large` is added. --all is capped at 100 MB by default. A single over-cap layer is refused.
- engine/b2p/registry.py: public `listed_over` and `skipped_problem` (the command now ends in --allow-large).
- api/b2p_api/app.py: `refuse_other_counties` (400 county_not_allowed). It is applied in runs.py (variant, sensitivity) and exports.py (calibrate). layers.py refuses an over-cap refresh.
- README: the make fetch row says it skips and names a single download over 100 MB unless --allow-large.

## Tests

- New: engine/tests/test_v20_alachua_rule.py (6) and api/tests/test_v20_alachua_api.py (5). Each guard test failed red before its fix; the two pass-through controls passed throughout.
- Changed: test_sample_and_docs::test_fetch_target_fetches_alachua_only_on_the_local_machine. It pinned "make fetch is not capped", the behaviour this request replaces; it now expects the 100 MB cap.
- Neighbour suites (api: alachua_scope, exports, layers, runs, statewide_exposed, v25b_variants, v26_sensitivity_api; engine: alachua_scope, registry, cli, sample_and_docs, layer nal_prior, mapdata, fgio_rest, reproduce, sweep, variant, sensitivity): 522 passed and 1 failed before the expectation update, and that test passes after it.
- mypy is clean on the changed files; import_lint and call_lint are clean; make_docs --check exits 0.
- Ruff finds one E501 in api/tests/test_statewide_exposed.py:4, a file this branch does not touch, so it is already on main.
- Speed: the guards add one manifest.json read per run-folder command and one index and manifest read per fetch, microseconds against seconds of work. No engine stage changed.

## Checker lows (Sonnet PASS on 61796b32, 3 of 4 mutants killed; lead 2026-11-22), branch v3/V20-alachua2 from 32e71832

| low | fix | test (written first) |
|---|---|---|
| 1 a manifest with no counties key, or counties not a list, was let through | `cli._other_county_run` refuses unless counties is a non-empty list of ints that is exactly {11}; only an unreadable manifest is left to the command's own error | test_a_manifest_without_a_county_list_is_refused_not_allowed: 9 bodies ({}, None, "11", 11, [], an empty list, [[11]], ["11"], [true]) on all five run-folder commands, red then green |
| 2 the surviving mutant: listed_over without the size check | none needed (the code was right) | test_listed_over_tells_a_small_layer_from_an_over_cap_one: nal-prior-dor 872,655,425; counties-census None at 100 MB and 83,989,800 at 50 MB; a layer with no entry None; an unknown layer None. With the mutant applied (`_over` dropped) it fails; restored, it passes |
| 3 a layer with no download entry | the (3') form from my message to the lead. The literal form would refuse 27 of 30 layers, which have no listed size and none I could source. A structural test resolves every `download()` and `dor_portal.download()` byte cap in every layer's fetch.py, a cap passed as a parameter included, through the module's own constants. Each must be at most 100,000,000 bytes, unless the manifest lists a size over 100 MB (then the fetch refuses without --allow-large). Layers with no download() call must be a known capped reader (b2p.arcgis or arcgis_pbf, 100 MB per page; b2p.acs_summary Range reads) or a local committed-table layer with no network word in its source. A new unclassified layer fails | test_every_layer_download_is_capped_at_100_mb_or_listed |

Two real findings, fixed:

- layers/nal-dor/fetch.py `MAX_ZIP_BYTES` was 200,000,000, so a single county NAL zip of up to 200 MB downloaded with no ask. It is now 100,000,000. Alachua's zip is about 8.6 MB; on the statewide server a larger county zip is now refused (TooLarge) until asked.
- layers/counties-census/fetch.py `MAX_ZIP_BYTES` was 200,000,000; the listed national zip is 83,989,800 bytes. It is now 100,000,000.

The other caps above 100 MB (counties-census, places-census and roads-tiger MAX_UNZIPPED_BYTES; nal-dor and sdf-dor MAX_CSV_BYTES) limit an unzipped size, not a download.

Tests: test_v20_alachua_rule 17 passed. With the layer nal, counties, registry, sample_and_docs and alachua suites: 110 passed. Ruff is clean. The cap test fails on the old nal-dor cap.

## FOR THE TEAM LEAD

- The statewide server: `make fetch` there now also skips any layer listing a single download over 100 MB. A planned Phase S fetch of such a layer needs `--allow-large` with the team lead's word, so the ask is explicit on the server too.
- Statewide note (lows): nal-dor now refuses any single county zip over 100 MB, on the server too.
- The pre-existing ruff E501 at api/tests/test_statewide_exposed.py:4 will fail `make lint` on main.
- graphify: 1 query ("B2P_STATEWIDE statewide unlock Alachua only refuse county fetch run download 100 MB"). It returned no code nodes worth using; the guards were found by git grep (B2P_STATEWIDE, counties, max_bytes and the 100 MB constants) and by reading the CLI and API handlers.

## NEXT

- The full make test lint under worktrees/.fulltest.lock before merge.

READY: unblocks V20-alachua-merge
