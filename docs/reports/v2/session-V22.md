# Session V22 report: B12 transit network distances

Session V22 (Lane D, B12; D-1.29, D-1.37, FI-9, FI-10) added a walking-network distance over TIGER roads to BTS NTAD stops, the statutory hub and benchmark 3 (TOD) major-stop classes, and the D-1.29 boundary-point sensitivity, while keeping every non-Live-Local output byte-identical. Branch v3/V22 from main 09f7a02; fix round on the lead's merge faae2ee. Caveman style (STATUS Decisions "Caveman style").

## DONE

- WP1 walk network + super-source (builder Spatial Data Scientist, checker Web GIS Developer; review round 1, fresh builder + same checker type).
  - New layer `roads-tiger`: TIGER/Line 2025 county roads, MTFCC S1100 and S1630 dropped (D-1.29). Alachua plus 8 neighbours (12007, 12019, 12023, 12041, 12075, 12083, 12107, 12125), neighbour segments kept only within 805 m of the Alachua line (FI-10). Licence class permissive (US gov public domain, 17 USC 105). Team lead Decisions "V22 roads (A3 exception)", 2026-11-08.
  - New layer `transit-ntad`: BTS NTAD National Transit Map Stops, ArcGIS item 959b4adc3ff94bc6a46f2c1d515d09aa, FeatureServer/0 envelope query, Alachua box plus 805 m. Licence class attribution (CC-BY-3.0 US); NOTICE carries the BTS acknowledgment. Decisions "V22 NTAD stops", 2026-11-08.
  - `engine/b2p/walknet.py`: walk graph from road lines (vertex nodes, metric segment lengths, undirected CSR), one virtual super-source joined to each stop's snap node at its snap distance (smallest per shared node, FI-9), one `scipy.sparse.csgraph.dijkstra(..., indices=super, limit=...)` per distinct stop set, total = node distance + snap legs, cutoff 1,609.344 m on the total. MultiLineString parts split, non-finite vertices dropped with their edges. Fix round: connected components once; stops snap into a component of >= MIN_COMPONENT_NODES = 10 nodes (`estimate`: Alachua has 38 components, the largest 139,961 nodes (99.1%), the 7 under 10 nodes hold 47 nodes; every stop snaps into the largest at any value 2 to 200); parcels snap to the nearest node of a component that holds a stop snap node (the largest component when there are no stops).
- WP2 hub and major-stop classes (builder Technical Consultant, checker judge-land-use-planner).
  - `engine/b2p/transit_classes.py`: QUARTER_MILE_M 402.336, HALF_MILE_M 804.672, ONE_MILE_M 1,609.344 (international foot 0.3048 m exact, 85 FR 62698 p.62699), statute cites s.166.04151(7)(f)1.a./1.b./3. and s.125.01055(7)(f)1.a./1.b./3.; NTAD stop_type_text parser (literal quotes stripped, ";" multi-values split); classes any, hub (rail, tram/light rail, subway), hub_listed (hub plus cited bus transfer stations), tod_major (rail modes plus monorail). `LIVE_LOCAL_DISTANCE_COLUMNS`: r005/r019 -> walk_dist_m, transit_stop_quarter_mi; r006/r020 -> hub_dist_m, hub_half_mi (listed sensitivity hub_listed_*). V27a must use it.
  - `layers/transit-ntad/hubs.yaml`: RTS Rosa Parks RTS Downtown Station (NTAD 40030_1/1) and Butler Plaza Transfer Station (40030_1/1493), source go-rts.com/summary-of-times-2-2-2/ (official RTS page, accessed 2026-11-08), matched by (feed_id, stop_id), never by name. Listed sensitivity only.
  - TOD (b) bus headway guard: no licensed feed -> tod_major_basis = `rail_only_label` ("major stops: rail only, bus headway not licensed"); a licensed feed -> visible "bus headway not built: CARRYOVER" label plus a warning log.
- Fix round (project lead gate, 2026-11-08; builder Spatial Data Scientist, checker Web GIS Developer; review round 2).
  - 0 change on non-Live-Local scenarios: `transit_dist_m` and `transit_within_1mi` are the pre-V22 rule again (straight line to the nearest transit-gtfs stop, `_nearest_stop`, line for line the 09f7a02 code), so envelope.py transit_multifamily and eligibility read exactly what they read before. The network distance is in the new `walk_*` columns.
  - D-1.29 G86 boundary sensitivity: distance from the nearest boundary vertex of each parcel (vectorised WKB vertex parse with shapely fallback, distinct vertices snapped once, served by the same Dijkstra run as the points through `walknet.distance_sets`, `np.minimum.reduceat` per parcel); without roads, exact straight-line distance to the polygon. Per class and threshold switch counts go to `transit_classes.parquet` (threshold_m, switch_count) and the log. OPT-IN (team lead 2026-11-08 "Opt-in pass + optimize"): only when `B2P_TRANSIT_BOUNDARY=1` is set for a store build; a default build skips the polygon read and writes switch_count NULL. Store build setting, never a run input, changes no parcel column.
  - Bench case `alachua_walknet` (bench/cases/walknet.py, bench/cases/__init__.py, bench/README.md): stages walk graph build (805 m buffer included), snaps and class Dijkstra, default transit stage, opt-in boundary pass; metrics peak_rss_default_mb, peak_rss_mb, graph nodes, parcels, stops, boundary vertices. Skips when roads-tiger, transit-ntad or parcels-fgio is missing (main data until the merge step). baseline.json not written.
- Session lead edits: class labels for any ("proxy: every NTAD stop; municipal land development code definitions not read") and hub; FTA radial note and Cal. PRC 21064.3(a) precedent cite in transit_classes.py; PRC 21155(b) re-opened in the browser pane (text confirmed 2026-11-08); docs/data.md column contract; the opt-in gate (parcels.BOUNDARY_ENV, boundary_requested), its test and the bench reorder.
- Files: NEW engine/b2p/walknet.py, engine/b2p/transit_classes.py, layers/roads-tiger/{fetch.py,manifest.yaml}, layers/transit-ntad/{fetch.py,manifest.yaml,hubs.yaml}, bench/cases/walknet.py, engine/tests/test_walknet.py, test_layer_roads_tiger.py, test_layer_transit_ntad.py, test_parcels_walk.py, test_transit_classes.py, test_parcels_transit_classes.py, test_parcels_boundary.py, test_transit_zero_change.py, test_live_local_distance_guard.py, docs/reports/v2/session-V22.md. CHANGED engine/b2p/parcels.py, parcels_view.py, parcels_view.sql, arcgis.py (`filters=` on count and query_features; only geometry, geometryType, inSR, spatialRel allowed), manifests.py (`_V22_ROWS`), layers/index.yaml, layers/transit-gtfs/manifest.yaml (join_key text), data.lock (+2 rows), NOTICE, docs/data.md, bench/cases/__init__.py, bench/README.md, bench/tests/test_cases.py, engine/tests/test_store.py, test_status_s03.py, test_licence_classes.py, test_manifests.py. synth_parcels.py, test_parcels_rules.py, test_parcels_county_read.py are byte-identical to 09f7a02 again.

## COLUMN CONTRACT (for V27a and V23; parcel_joins and the parcels view)

| column | type | rule |
|---|---|---|
| transit_dist_m, transit_within_1mi | DOUBLE, BOOLEAN | pre-V22, unchanged: straight line to the nearest transit-gtfs stop, NULL past 1 mi. Non-Live-Local only |
| walk_dist_m | DOUBLE | walk m to nearest NTAD stop of any type (stop snap + network + parcel snap); NULL past 1 mi, unreachable, no stops, no point |
| walk_within_1mi | BOOLEAN | within 1 mi; NULL when no transit-ntad data or no point |
| walk_dist_basis | VARCHAR | network / straight-line: no roads-tiger data / no transit-ntad data / no parcel point |
| transit_stop_quarter_mi | BOOLEAN | walk_dist_m <= 402.336; NULL when no point or no data |
| hub_dist_m | DOUBLE | statutory hub, rail + tram/LR + subway ("none" bus-hub sensitivity); NULL past 1 mi or no hub |
| hub_listed_dist_m | DOUBLE | hub + hubs.yaml bus transfer stations; equals hub_dist_m when list empty |
| hub_half_mi, hub_listed_half_mi | BOOLEAN | <= 804.672; false when class empty; NULL when no point or no data |
| tod_major_dist_m, tod_major_half_mi | DOUBLE, BOOLEAN | benchmark 3 major stops, rail modes + monorail |
| tod_major_basis | VARCHAR | rail_only_label / "bus headway not built: CARRYOVER" / no transit-ntad data / no parcel point |
| transit_classes.parquet | per county | co_no, class, stop_count, label, threshold_m, switch_count (NULL unless the opt-in pass ran or when no stops) |

All comparisons inclusive (`<=`). A store built before V22 reads the walk and class columns as NULL. pipeline PARCEL_COLUMNS unchanged. The Live Local parking-cut path must read the walk and class columns (LIVE_LOCAL_DISTANCE_COLUMNS), never transit_dist_m; no engine consumer exists yet (only the bill compiler names livelocal), so a guard test trips if one maps Live Local to transit_dist_m.

## NOT DONE

- D-1.37 (b) bus stops with >= 2 routes at <= 15-min peak headway: no licensed GTFS in Alachua (Decisions "RTS GTFS licence"), A3 forbids other counties. Guard + CARRYOVER label built, calculator not. CARRYOVER -> Phase S.
- Per-municipality "transit stop, as defined in the land development code" lookup: not read; any class labelled proxy, so V27a runs the {any stop, none} sensitivity. CARRYOVER -> V27a.
- Benchmark 3 (transit-benchmark, envelope transit_multifamily) still reads the pre-V22 straight-line transit_dist_m, as the 0-change rule requires; moving it to tod_major_* network distance is a model change for the benchmark owner. CARRYOVER -> V27a (team lead to confirm owner).
- Largest-county scale test (D-1.29 bench): statewide awaits approval. CARRYOVER -> Phase S.
- Real main data has no roads-tiger or transit-ntad yet: merge step below.

## BUGS
- G86 boundary distance used polygon vertices only, so a long parcel edge passing near a road node was missed (boundary farther than point; switch counts undercounted) -> lead gate fix bc6da2e: cut points every BOUNDARY_STEP_M = 25 m (`estimate`, max error 12.5 m) on each ring edge, shared edges cut once, still one Dijkstra per class -> test with the planted case (boundary 300 m under point 700 m). Opt-in pass cost after fix about 0.83 s / 778 MB (Alachua, load 4.4); default stage unchanged; opt-in budget raised to 1.0 s / 850 MB (lead decision, STATUS).

- MultiLineString false edge: `get_coordinates(return_index=True)` indexes per geometry, so the last vertex of part k joined the first of part k+1 -> `shapely.get_parts` first -> test_a_multilinestring_does_not_join_the_end_of_one_part_to_the_next. 0 of 16,816 real Alachua rows are MultiLineString.
- NaN road vertex crashed cKDTree -> non-finite vertices dropped with their edges -> test_a_non_finite_road_vertex_is_dropped_with_its_edges, test_a_projection_to_non_finite_values_drops_those_vertices.
- Empty transit-ntad or roads-tiger partition gave basis "network" with NULL distance -> labelled -> test_an_empty_stop_partition_says_there_is_no_transit_data, test_an_empty_road_partition_falls_back_to_the_labelled_straight_line.
- Network distance replaced transit_dist_m read by the non-Live-Local transit benchmark (lead gate) -> pre-V22 column restored, network in walk_* -> test_transit_zero_change.py (2; fails on a 1e-6 relative mutation).
- Parcel nearest node on a disconnected road fragment gave NULL with a connected road metres away (lead gate) -> component-aware snap -> test_walknet.py fragment tests; Alachua 120 parcels re-snapped, 96 NULL -> measured, 0 stops re-snapped.
- First WP2 version 1.55 s parcel joins (per-parcel Python lists) -> numpy masks -> 0.884 s.

## BENCH

- Budget declared before WP1 (model addition, TL2): real Alachua parcel-joins build wall <= +25% vs main and peak RSS <= +150 MB; every `make bench` run stage untouched (runs read parcel_joins columns only). Fix-round budget for the new `alachua_walknet` case (declared before it is judged): default transit stage <= 0.35 s, walk graph build <= 0.25 s, snaps and class Dijkstra <= 0.12 s, peak_rss_default_mb <= 350; opt-in boundary pass <= 0.6 s and peak_rss_mb <= 750 (opt-in only, never in a default build).
- Paired A/B real Alachua parcel-joins build, 107,934 parcels, 5 pairs, this Mac, load 7.3 to 7.6 (NOT JUDGED), default build (no boundary pass), 2026-11-08: main 09f7a02 wall median 0.850 s -> V22 1.006 s (+18%); peak RSS 611 MB -> 692 MB (+81 MB). Inside the declared budget at measured load.
- Before the opt-in gate (boundary always on, load about 6): 1.16 s and 1,098 MB, over budget -> team lead chose opt-in (2026-11-08).
- `alachua_walknet` case run directly 5 times (load 9.0, not judged): walk graph build median 0.166 s; snaps and class Dijkstra 0.068 s; default transit stage 0.239 s; opt-in boundary pass 0.473 s; peak_rss_default_mb 263.6; peak_rss_mb 615.1. Graph 141,193 nodes, 146,449 edges; 605,790 distinct boundary vertices.
- Opt-in store build (B2P_TRANSIT_BOUNDARY=1) real Alachua: 1.334 s wall (load about 7).
- `make bench SESSION=V22` (first round): exit 7, "load 5.54 above cap 4.0: not judged". Judged bench owed at the merge gate.
- Verdict: kept.

## NUMBERS (real Alachua unless marked)

- roads-tiger kept per file (dropped counts whole file): 12001 16,044 (S1100 2, S1630 83); 12007 146 (S1630 11); 12019 10; 12023 61 (S1100 4); 12041 68; 12075 68; 12083 276 (S1100 4, S1630 1); 12107 79; 12125 111. 47 neighbour rows repeat an Alachua LINEARID, kept once: 16,816 segments (772 neighbour). Snapshot 2025-09-22, lock sha256 a516ed7ef9e5d6187753ad8cda021e14ee8eb402ec09746eb30532543aa9a781.
- transit-ntad: 979 stops (stop_type_text "Bus" 975, blank 4; feed 40030_1 971, 40920_1 6, 40040_1 2), box lon -82.666873 to -82.040723, lat 29.409807 to 29.952479. Snapshot 2026-10-16, lock sha256 53f7289380f18128453376a86b4943da21c91258ac065be3d8e865bf948e0538. All 979 inside Alachua, so the county-line crossing is tested on synthetic data only.
- Stop snap legs: median 20.3 m, max 187.2 m.
- Stops per class: any 979, hub 0, hub_listed 2, tod_major 0.
- Parcels within 1/4, 1/2, 1 mi (after the fragment snap fix): any 21,874 / 38,977 / 52,676; hub 0 / 0 / 0; hub_listed 62 / 500 / 3,061; tod_major 0 (all rows carry the rail-only label). Before the fix: any 21,796 / 38,883 / 52,580.
- G86 boundary sensitivity, parcels that switch from the representative point to the nearest boundary point (opt-in run, 2026-11-08): any 1/4 mi 5,239; any 1 mi 1,099; hub 1/2 mi 0; hub_listed 1/2 mi 109; tod_major 1/2 mi 0. Independent recount by the checker matched. Refreshed at the lead merge step after bc6da2e (25 m edge points), opt-in store build on main data 2026-11-08: any 1/4 mi 5,273; any 1 mi 1,115; hub 1/2 mi 0; hub_listed 1/2 mi 110; tod_major 1/2 mi 0 (979 NTAD stops, 2 listed hubs).
- Network vs straight line (NTAD stops): 0 parcels with network < straight line; median ratio 1.59.
- Zero change: all 17 pre-V22 parcel_joins columns Table.equals 09f7a02 on real Alachua (107,934 rows); 5 default scenarios deterministic, 11 of 11 outputs equal (5 options.parquet incl transit-benchmark 539,670 rows, 5 funnel.json, today.parquet); synthetic sample equal; committed engine/tests/fixtures/golden-sample-2fd9ce8 unchanged. run_hash differs only through store_fingerprint (new columns) and tree_hash (code).
- NTAD stop_type_text, Florida box (holds GA/AL slivers), 2026-11-08: Bus 45,433; Rail 82; blank 64; Tram/LR 56; Ferry 10; Subway 7; Tram;Bus 3; Subway;Bus 1. Monorail 0.

## CHECKS

- WP1 gate (Web GIS Developer): PASS. County-line buffer test, distances >= straight line (synthetic and real, 0 violations), hostile inputs, licence hashes fail closed, `b2p data verify` 15 rows ok. Review round 1: PASS.
- WP2 gate (judge-land-use-planner): PASS. 1/4 and 1/2 mile values and cites verified against the 2026 statute pages; FTA 76 FR 52046 p.52049 confirmed; PRC 21155(b) confirmed by the session lead on leginfo; classes match D-1.29/D-1.37; listed hubs only in the sensitivity; CARRYOVER guard visible.
- Fix round (Web GIS Developer): PASS on all 4 lead items. Hostile WKB (holes, MultiPolygon, NULL, empty, big endian, EWKB SRID, Z, truncated) match shapely or refuse to the fallback, never silently wrong; reduceat has no empty-segment case; 0-change re-proved independently (old `_county` from git archive, 11/11 scenario outputs equal, mutation trips the test); guard trips on a planted module; bench case runs and skips cleanly; fragment snap hostile cases pass; 121 targeted tests, ruff, mypy clean.
- `make test lint` (first round, main data): pytest 4429 passed, 2 skipped; vitest 427 passed; Playwright 31 passed; lint ok; exit 0. Fix round (2026-11-08, main data): pytest 4448 passed, 2 skipped (7:34); vitest 427 passed, 9 skipped; Playwright 31 passed; ruff, mypy, import_lint, call_lint, case_lint, lint-hex ok; exit 0.
- Agent runs: 8 of 8 (WP1 builder + checker, review 1 builder + checker, WP2 builder + checker, review 2 builder + checker). Review rounds: 2 of 2.
- Skills: caveman, networkx (checker recount), python-performance-optimization, python-patterns, superpowers:test-driven-development, superpowers:systematic-debugging, superpowers:verification-before-completion.

## FOR THE TEAM LEAD

- MERGE STEP (project lead, from the merged code in the main checkout, B2P_DATA_DIR = main data, counties-census present), one at a time:
  ```
  uv run b2p data fetch roads-tiger --counties 11
  uv run b2p data fetch transit-ntad --counties 11
  uv run b2p data verify
  ```
  Then rebuild the store (default build; add `B2P_TRANSIT_BOUNDARY=1` only to refresh the switch counts). Until then main parcels carry walk_dist_basis "no transit-ntad data". Then run the judged bench including `alachua_walknet`.
- DECIDED (team lead 2026-11-08, via lead): G86 boundary pass opt-in, default build inside the old budget, node distances reused (one Dijkstra run serves points and boundary vertices).
- TEAM NOTE: rules/livelocal.yaml r006 and r020 use 804.67 m; the exact half mile is 804.672 m. Owner V19/L0b (not edited here).
- TEAM NOTE: the FI-10 buffer is 805 m (approved). Every distance <= 805 m is exact near a county line; distances between 805 m and 1 mi near a line can miss or overstate a stop across it. Only the 1-mile sensitivity is affected.
- TEAM NOTE: Cal. PRC 21064.3(c) now reads two or more major bus routes at 20 minutes or less (AB 2553, Stats. 2024 ch. 275); D-1.37 (b) uses 15 minutes, so (b) is a team benchmark, not the California rule.
- TEAM NOTE: monorail counts as a TOD people mover but not a statutory hub; ferry, cable tram, funicular and aerial lift are excluded from both. Ferry against (f)3. "any transit station" is arguable (10 Florida ferry stops, 0 in Alachua). Team lead judgment.
- TEAM NOTE: the RTS page proves the two names are transfer stations at route ends; it does not prove "a mix of other transportation options". Kept only as the flagged listed sensitivity.
- TEAM NOTE: Florida BRT station list and statewide bus-hub list NOT FOUND.
- TEAM NOTE: NTAD accessInformation names CC-BY-3.0 only for "City of Lawndale; and Via Mobility Services" while licenseInfo says CC-BY-3.0 for the item. Both quoted in the manifest; the design and the Decisions row take the item licence.
- TEAM NOTE: benchmark 3 (transit-benchmark) keeps the straight-line transit_dist_m (0-change rule); switching it to tod_major network distance changes its outputs and needs an owner and a Decisions row.
- LOW: Parcels and stops snap to vertices, not onto segments (D-1.29 design). The Live Local guard test is a regex heuristic; V27a must assert on its consumer. A component is stop-eligible through any stop snap, including a stop whose snap leg passes the cutoff. hubs.yaml stop ids are not re-checked against NTAD names after a refresh. Listed hubs are read per parcel county only. transit-ntad fetch refuses a county box with 0 stops (Phase S rural counties need an empty partition). The roads-tiger lock row names only the 12001 zip URL. The transit_stops map view still reads transit-gtfs (fetch-only); switching it to transit-ntad is a later UI choice.

## NEXT

- Project lead: independent check, merge, merge step above, judged bench.
- V27a reads LIVE_LOCAL_DISTANCE_COLUMNS for r005/r006/r019/r020 and r009/r011; V23 adds the transit distance class atom field.

SKILLS USED: caveman, networkx, python-performance-optimization, python-patterns, superpowers:test-driven-development, superpowers:systematic-debugging, superpowers:verification-before-completion
READY: unblocks V23, V27a, V35
