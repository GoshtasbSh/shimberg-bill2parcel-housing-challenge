# Session V11b report: DT-4 pbf fetch bench, DT-5 vintage inputs

Session V11b (Lane D, local, A3 Alachua only) built a resumable pbf parcel fetch and the Alachua vintage inputs, each pinned in data.lock with its licence. Branch v3/V11b, merged from local main b6987c4. Commits local only, never pushed.

## DONE

WP1 DT-4 pbf fetch through Guard (D-2.2). Builder Spatial Data Scientist, checker Reality Checker, 1 fix round. Checker PASS at 5f130e8.
- engine/b2p/arcgis_pbf.py: keyset pager, `OBJECTID > last AND <= page_last` ordered by OID, no resultOffset (tested). Pages planned from returnIdsOnly; each page must hold exactly its planned ids. Per page: 100 MB cap (wire and inflated), 120 s Guard deadline per attempt, 5 retries, exponential backoff + jitter; 429/503 Retry-After and error code 429 hold every stream (cap 300 s). One Parquet row group per page; spool as Arrow IPC named by sha; checkpoint keyed on query, ids sha and raw lastEditDate ms; free-disk check; outFields allowlist. All HTTP via transport.open_url + Guard; writes via b2p.io.
- engine/b2p/esri_pbf/: vendored Esri FeatureCollection.proto (arcgis-pbf 8d0df49, Apache-2.0), generated pb2 (grpcio-tools 1.80.1, libprotoc 31.1), LICENSE, NOTICE.
- layers/parcels-fgio-rest/ (manifest, fetch.py): new layer, consumer_steps empty, FGIO FeatureServer Florida_Statewide_Cadastral/0, CO_NO=11 only, fields OBJECTID, CO_NO, PARCEL_ID, outSR 6439. Licence text identical to parcels-fgio (public-record).
- bench/fetch_pbf.py: network bench under the bench lock (not in make bench).
- Tests: engine/tests/test_arcgis_pbf.py (27), test_layer_parcels_fgio_rest.py (6), synth_arcgis_pbf.py (fake server, hostile switches).
- engine/pyproject.toml protobuf>=7.36.2; uv.lock; engine/b2p/uv_lock.sha256; pyproject.toml ruff/mypy excludes for pb2; layers/index.yaml; docs/data.md; data.lock; NOTICE; pinned-list tests (test_manifests, test_status_s03, test_licence_classes).

WP2 DT-5 vintage inputs (D-1.38). Builder Spatial Data Scientist, checker Statistician. Checker PASS at 9cd8e7b, 0 bugs.
- engine/b2p/vintage.py: catalogue models, LaterVintage, MissingVintage, require_before, require_vintage, inputs_for_origin, later_inputs, sample_label, lock_rows, verify_rows. Origin t takes {t-1}F PIN and Data Book year t-1; as-of on or after Jan 1 of t refused; unknown as-of refused (fail closed); roll year > t-1 refused even with an early as-of.
- engine/b2p/dor_portal.py: DOR SharePoint listing and download through b2p.download (Guard).
- layers/parcels-mapdata-dor/ (2015F-2024F Alachua PIN zips, PARCELNO + 2D WKB, EPSG:2238 as stated by .prj) and layers/databook-dor/ (2014-2024 just_value, millage_taxes_levied, new_construction; Alachua rows only, key data_year + co_no + measure, source cell cited). Licence text = nal-dor reviewed text (public-record).
- engine/b2p/datalock.py commit_fetch(extra_rows=...) writes one row per vintage in the same lock write; verify_lock calls vintage.verify_rows. registry.py passes the rows.
- xlrd>=2.0.1 dependency (no .xls reader existed). Tests: test_vintage.py, test_layer_mapdata_dor.py, test_layer_databook_dor.py, synth_vintage.py; test_datalock, test_registry_fetch_stop, test_registry_fetch_second_stop adjusted for the extra_rows keyword.
- Raw zips and xls deleted after conversion.

## NOT DONE
- 2014F Alachua PIN zip: listed 678,994,212 bytes, over the 100 MB single-file rule. Not requested. Team lead 2026-11-09: skip. Origin 2015 stays MissingVintage, labelled. Note carried to V15.
- Judged bench of the pbf fetch: load 13 to 47 during the whole session. Not judged. Lead runs it at the gate.
- Statewide pbf fetch: never run (A3). CARRYOVER -> Phase S. Statewide time below is `estimate` only.
- Main data fetch of the three new layers: lead merge step (FOR THE TEAM LEAD 4).

## BUGS
- B1 (WP1 checker round 1): checkpoint key omitted lastEditDate, so a resume after a layer edit reused stale pages and the edit-refused run left its checkpoint. Cause: key = query + ids sha only; edit check compared dates by day. Fix 5f130e8: key holds raw lastEditDate ms, layer with no edit date never resumes across runs, edit check on raw ms, checkpoint removed before the edit FetchFailed. Tests: test_an_edited_layer_never_resumes_stale_pages, test_an_edit_during_the_fetch_drops_the_checkpoint, test_a_layer_without_an_edit_date_never_resumes.
- B2 (WP1 checker round 1, latent, 0 real hits): a hole went to the smallest outer covering its first point; a vertex shared by two touching outers picked the wrong one. Fix 5f130e8: outer must cover the whole hole ring (LineString). Test: test_a_hole_on_an_edge_shared_by_two_outers_goes_to_the_one_holding_it.

- B3 (lead gate, independent Reality Checker): Data Book workbook as-of was the latest "Data Extract" line of any sheet, so a sheet without its own line took that date and failed open into sealed origins (2024 millage Taxes Levied took 2024-11-30, portal modified 2025-09-22; 2022 just_value All/Real/Personal Property took Nov 2022, cells read "Data Extract: " blank). Cause: layers/databook-dor/fetch.py _extracts took the workbook max. Fix dcf6244 (lead rule): as-of per sheet; every tidy row carries as_of and as_of_source; own line -> "data extract line"; no line or unparsable month -> DOR portal listing TimeLastModified ("portal modified date", listing URL and access date cited, upper bound); no portal date -> NOT FOUND, refused; vintage.require_vintage checks every sheet (ids `<input>#<sheet>`); catalogues without per-sheet as-of refused; lock row as-of = max over sheets. Tests: test_origin_2025_refuses_only_the_2024_taxes_levied_sheet, test_a_sheet_with_its_own_line_passes_while_a_portal_dated_one_is_refused, test_a_not_found_sheet_is_refused_for_every_origin, test_a_databook_input_without_per_sheet_as_of_is_refused, test_the_workbook_as_of_must_be_the_max_over_its_sheets, test_each_sheet_has_its_own_as_of_and_origin_checks_are_per_sheet. Statistician re-check PASS (run 8). Real re-fetch: all 33 shas unchanged; 4 sheets portal-dated; data.lock 65 rows on scratch, verify ok.

## BENCH
- make bench (engine run stages): see CHECKS; V11b touches no simulate or reproduce stage (new fetch modules, datalock verify only).
- pbf vs JSON fetch, Alachua 118,535 rows, 60 pages, bench lock taken; load 17.6 to 36 so NOT JUDGED (network bound, noisy):

| fmt | streams | wall s | rows/s | wire B | body B | failed pages | RSS before -> after MB |
|---|---|---|---|---|---|---|---|
| pbf | 1 | 70.21 | 1,688 | 8,256,037 | 26,271,787 | 0 | 85 -> 264 |
| json | 1 | 64.44 | 1,840 | 9,850,304 | 66,923,063 | 0 | 85 -> 293 |
| pbf | 4 | 14.27 | 8,304 | 8,256,288 | 26,271,787 | 0 | 85 -> 319 |
| json | 4 | 25.12 | 4,719 | 9,850,881 | 66,923,063 | 0 | 85 -> 263 |
| pbf | 8 | 14.31 | 8,282 | 8,256,353 | 26,271,787 | 0 | 85 -> 362 |
| json | 8 | 7.47 | 15,872 | 9,851,072 | 66,923,063 | 0 | 85 -> 506 |
| json unquantized | 1 | 88.58 | 1,338 | 16,590,638 | 119,413,352 | 0 | 85 -> 133 |

- Checker real pair at 4 streams (load about 10): pbf 18.1 s / 8,256,041 B, json 52.4 s / 9,850,566 B, byte_equal True.
- With gzip, pbf saves 16% wire bytes and 2.5x decoded bytes vs JSON. json-8 faster than pbf-8 once: likely server cache or noise; re-run at load <= 4.
- Fix round decode micro-bench (real Alachua rings re-encoded): full decode median 0.3708 s -> 0.3615 s, within noise; worst-case synthetic multi-outer features slower (19.1 -> 21.9 ms at 50 points, 97.7 -> 156.2 ms at 5000) for 48 of 118,535 real features; kept (correctness fix).
- verify_lock on scratch, median 5: 0.104 s -> 0.112 to 0.147 s with vintage rows (+8 to 40 ms, verify command, not a run stage). Kept.

## NUMBERS
- parcels-fgio-rest (real, Alachua, 2026-11-09): 118,535 rows (= FeatureServer count, = manifest note 2026-10-03), 108,938 distinct PARCEL_ID, 0 null; all shapes valid; 1,820 multipart; 7,548 with a hole; lastEditDate 2026-10-23; sha 7fd1e029d835...; output 14,116,394 B; second fetch same sha.
- vs GDB parcels-fgio single-row parcels (99,868 matched): area |diff| median 7.0e-8 m2, p99 0.0040 m2.
- pbf vs unquantized JSON max coordinate difference 4.19e-9 m (layer pbf transform scale 0.0001 = asked grid, lossless).
- Statewide pbf time `estimate`: 10,950,670 features (count 2026-11-08) / 8,304 rows/s = 0.37 h at 4 streams; 1.8 h on one stream (D-2.2 note said 8.7 h). Not run.
- Map Data PIN (real, Alachua): 2015F 119,024 rows / 101,420 ids, as-of 2015-03-18 ... 2024F 117,513 / 107,855, as-of 2024-05-03 (as-of = dbf header date = zip entry date, all 10 agree). Total 1,146,263 rows. Valid geometry fraction 0.99887 to 0.99918. dbf fields: PARCELNO only.
- 2024F PARCELNO match: parcels-fgio-rest 107,119 of 107,855 (99.3%); NAL 2026P 107,126; parcels-fgio 107,240. 2015F ids use spaces (10864 031 000) and '0' (9,400 rows): kept as written, V15 rule.
- Data Book (real): 33 workbooks 2014-2024, 1,298 tidy Alachua rows, as-of from "Data Extract: Month Year" lines (2017 just value 2017-07-31; 2019 new construction 2019-11-30; 2023 millage 2024-03-31). Spot check 2023: Millage B5 7.6414, H5 15.5685; Taxes Levied B5 163,472,475, H5 355,428,403 (match source cells).
- data.lock on scratch: 17 -> 62 rows (parcels-fgio-rest 1, mapdata 1 + 10 vintage, databook 1 + 33 vintage). `b2p data verify`: "data.lock ok: 62 rows".
- Disk: about 238 MB scratch objects; raw files deleted.

## CHECKS
- WP1 gate (Reality Checker, round 1 re-check PASS): resume after SIGKILL byte-equal (96 kill trials total, FAILS 0); pbf == JSON bytes (fake server and real Alachua at 1/4/8 streams); planted sha mismatch, failed page, edit during fetch, other-county row: data.lock bytes unchanged; HTTP only via open_url + Guard; hostile inputs (gzip bomb, Retry-After garbage/huge, truncated pbf, owner field, repeated ids) refused or retried; Alachua only.
- WP2 gate (Statistician PASS): vintage dates re-derived from source (2023 millage re-fetched, sha equal); hook boundaries Dec 31 t-1 accepted, Jan 1 t refused, NOT FOUND refused; data.lock rows public-record; verify green; tamper caught; hostile zips/xls refused; 625 regression tests pass.
- Gate "every new source has a data.lock row with licence class; b2p data verify green": PASS on scratch (62 rows). On main data after the merge step.
- make test lint: green, exit 0 (final, after the B3 fix dcf6244): pytest `4614 passed, 2 skipped, 2 warnings in 468.54s`; vitest `Tests 560 passed | 12 skipped (572)`; e2e `47 passed (20.9s)`; ruff `All checks passed!`; mypy `Success: no issues found in 103 source files`; `lint-hex: ok`.
- make bench: not judged: `bench: load 4.67 above cap 4.0: not judged (exit 7)`. Judged bench owed at the lead gate (baseline parent b6987c4 lineage).
- graphify update .: run: `Code graph updated.` (CLI, AST only).

## FOR THE TEAM LEAD
1. ANSWERED (Decisions "V11b 2014F PIN zip", 2026-11-09): skip. Origin 2015 stays MissingVintage, labelled; carry note kept for V15. Was: 2014F Alachua PIN zip is 678,994,212 bytes (100 MB rule). Approve the download, or leave origin 2015 MissingVintage. Origin 2015 is outside the sealed origins 2020-2025.
2. ANSWERED (Decisions "V11b origin 2024 millage", 2026-11-09): option (b), read the 2023 workbook for origin 2024, labelled pseudo-out-of-sample; V15 builds the non-raising path. Was (D-1.38 vs D-1.8): the 2023 Data Book millage workbook says "Data Extract: March 2024", so as-of 2024-03-31 and inputs_for_origin(2024) raises LaterVintage, dropping sealed origin 2024. Options (Statistician): (a) refuse the file, run origin 2024 labelled pseudo-out-of-sample, millage NOT FOUND; (b) read it with the pseudo-out-of-sample label; (c) use Data Book 2022 millage as a labelled stand-in (code forbids stand-ins today). The 2023 rates were set by Sept 2023 TRIM and Nov 2023 bills; only the DOR compilation is March 2024. V15 needs a non-raising path that returns accepted inputs plus the label for (a) or (b). Recommend (a) or (b); V15 builds it.
3. DONE (Decisions "V11b licence tuples", 2026-11-09): manifests._V11B_SHARED adds the three layers to the reviewed entries of the parcels-fgio and nal-dor texts, note cites the row; test_v11b_layers_sit_in_the_reviewed_entry_of_their_shared_text plus REVIEWED_LAYERS. Was: add "parcels-fgio-rest" to manifests.REVIEWED_LICENCES tuple of the parcels-fgio text (and REVIEWED_LAYERS in test_licence_classes)? It classifies public-record by text sha already; the tuple records your review. Same question for parcels-mapdata-dor and databook-dor (nal-dor text).
4. MERGE STEP (project lead, main checkout, after merge, one at a time):
   cd "<ROOT>/bill2parcel"; uv sync
   uv run b2p data fetch parcels-fgio-rest --counties 11
   uv run b2p data fetch parcels-mapdata-dor --counties 11
   uv run b2p data fetch databook-dor --counties 11
   uv run b2p data verify
   uv run b2p data notice --check
   Same sha -> no new lock row. A changed DOR or FGIO file adds a row (FGIO) or stops the fetch (DOR vintage pin): then decide.
5. Judged bench owed: `uv run python -m bench.fetch_pbf --out <scratch> --session V11b` at load <= 4, plus make bench.
6. TEAM NOTE: new deps protobuf (BSD-3) and xlrd (BSD) in uv.lock and SBOM; Esri proto Apache-2.0 notice in engine/b2p/esri_pbf/NOTICE (root NOTICE is generated from data.lock only).
7. TEAM NOTE: parcels-fgio-rest keeps one row per FeatureServer feature (no PARCEL_ID merge, no make_valid repair; all Alachua shapes valid). pbf default streams 4 from a not-judged bench.
8. Scratch clone "<ROOT>/worktrees/V11b-scratch" (data + data.lock, about 238 MB APFS clone): delete after the merge step.
9. LOW (no round): orphan checkpoint folders when the key changes; string ArcGIS error code "429" refused not retried; malformed JSON raises AttributeError (still fails, lock untouched); multi-member gzip drops later members; B2P_FGIO_REST_URL / B2P_DOR_PORTAL_URL override keeps the official URL in the lock row; `bench.fetch_pbf --one` skips the bench lock; PIN zip without .prj accepted with empty CRS; locale-dependent month names; narrowed vintage fetch leaves orphan vintage rows; verify_rows reads every partition schema; datetime as-of raises TypeError; xlrd path has only file/row/column caps.

10. TEAM LEAD decision (after B3): under the per-sheet rule, origins on scratch: 2015 MissingVintage (2014F skipped); 2016-2022 accepted; 2023 LaterVintage (2022 just_value All/Real/Personal Property sheets, blank extract cells, portal date 2023-08-03 = bulk re-upload of all 18 files of 2022DataBookFiles); 2024 LaterVintage (2023 millage, March 2024 extract; option b -> V15); 2025 LaterVintage (only 2024 millage #Taxes Levied, portal 2025-09-22, file re-uploaded). 3 of 6 sealed origins now pseudo-out-of-sample. Options (Statistician): (i) V15 checks only the sheets it reads (keeps 2023 and 2025 if those sheets are unused); (ii) a blank extract cell may take its workbook's other lines; (iii) keep as is. Code follows the lead rule; no change made.

## NEXT
V15 (vintage builder) can start once V11b merges: read vintage.inputs_for_origin / sample_label; build the non-raising path that returns the accepted inputs plus the pseudo-out-of-sample label (team lead option (b): origin 2024 reads the 2023 millage workbook, labelled); origin 2015 stays MissingVintage (2014F skipped); PARCELNO 2015F format rule.

SKILLS USED: caveman, find-skills (no new skill installed), data-engineering-data-pipeline, python-performance-optimization, python-patterns, superpowers:test-driven-development, superpowers:systematic-debugging, superpowers:verification-before-completion
READY: unblocks V15
