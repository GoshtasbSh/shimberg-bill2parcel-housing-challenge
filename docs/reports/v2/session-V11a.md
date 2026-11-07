This report closes Bill2Parcel session V11a (DT-2 GTFS licences, DT-3 today's zoning, ADU and parking rules, A1-4 FLU re-source) for the team lead and the project lead. It was written on 2026-11-07 in caveman style.

# Session V11a report

Branch `v3/V11a` from main 5524f3b, worktree `worktrees/V11a`. Commits: 5fe2689 (STATUS IN-PROGRESS), 26a85ab (WP1), c771857 (WP2), d16d109 (report), plus the project-lead round commit (below). Local only, not pushed, main not merged (project lead: wait).
Step 0: V03 MERGED 78fd408, V11a-prep MERGED a6443ce. Decisions used: "V03 reviewed layer licences", "V11a licence classes", "RTS GTFS licence" (main 56d7074, read via project lead message).
Data dir: `worktrees/V11a-data` (outside the repo, Dropbox-ignored). Main `bill2parcel/data` untouched.
Agent runs: 4 of 8. No review round.

## DONE

WP1 DT-2 GTFS licence check (builder Technical Consultant, checker Legal Compliance Checker: PASS).
- `layers/transit-gtfs/licences.yaml`: 10 agencies for county 12001, each with feed url or NOT FOUND, licence url, verbatim quote or NOT FOUND, class, derived_use_allowed, access date 2026-11-07 and decisive clause.
- `engine/b2p/gtfs_licences.py`:
  - strict register models, loaded through rules.read_yaml;
  - `headway_allowed` (true only when derived use is allowed), `licensed_feeds`, `rail_only_label`;
  - lock-only intercity measure and lock (`python -m b2p.gtfs_licences {measure,lock} --county 11`); an unreviewed text is refused before download.
- `engine/b2p/datalock.py`: `append_lock_only` (under gen_lock; licence refusal, append-only and canonical form kept).
- `layers/transit-gtfs/manifest.yaml`: known_limits only. The licence text is unchanged and still fetch-only.
- Tests: `engine/tests/test_gtfs_licences.py` (12 tests); `test_datalock.py` committed-rows test widened (geo, layer and register sources; Alachua FIPS only).

WP2 DT-3 zoning, ADU and parking, plus A1-4 (builder Research Synthesist, checker judge-land-use-planner: all code items PASS, item 2 red on main data, see CHECKS).
- New hand-table layer `layers/zoning-rules/{rules.yaml,fetch.py,manifest.yaml}`, listed in layers/index.yaml:
  - Alachua County and 9 cities; 124 districts x 13 fields;
  - each value has value, unit, ordinance section, url and access date, or is NOT FOUND with a reason;
  - ADU status uses 4 words only; the loader refuses bad rows;
  - Parquet for county 11 only.
- `layers/zoning-proxy`:
  - re-sourced to the keyless UF GeoPlan MapServer `https://cancer.at.geoplan.ufl.edu/arcgis/rest/services/est/Future_Land_Use/MapServer/0` (COUNTY='ALACHUA');
  - a 499 "Token Required" body is refused and nothing is stored;
  - the snapshot is dated by the FGDL release 2022-04-27 only while the statewide count is 322,596, otherwise refused.
- `engine/b2p/manifests.py`: 3 reviewed rows `_V11A_ROWS` (note cites Decisions "V11a licence classes"). The old zoning-proxy hash ef8d42e1 is removed because no layer quotes it now.
- Also changed: NOTICE regenerated; docs/data.md (18 layers); tests test_layer_zoning_rules (25), test_layer_zoning_proxy (+4), test_licence_classes, test_manifests, test_status_s03.

data.lock: +5 rows (append-only, the 4 old geo rows are a byte-identical prefix). The 5th row is zoning-rules again with the new source_url (project-lead round); the first zoning-rules row stays as history.

| source | county | class | rows | sha256 | last edit |
|---|---|---|---|---|---|
| transit-gtfs (RTS Fall 2026) | 12001 | fetch-only | 972 | b4653de3d01e...8c74 | 2026-08-24 |
| zoning-rules (url Municode page, superseded) | 12001 | public-record | 1,677 | 0091615b2c2b...1fc6 | 2026-11-07 |
| zoning-rules (url rules.yaml, current) | 12001 | public-record | 1,677 | 0091615b2c2b...1fc6 | 2026-11-07 |
| zoning-proxy (GeoPlan MapServer) | 12001 | attribution | 4,370 | b49e41df9037...22ab | 2022-04-27 |
| transit-gtfs-flix-us (lock-only) | 12001 | fetch-only | 3 stops | 8c37fe07f1dd...924b (zip) | 2026-11-04 |

Files (22 changed): NOTICE, data.lock, docs/data.md, docs/reports/v2/STATUS.md, engine/b2p/{datalock,gtfs_licences,manifests}.py, engine/tests/{test_datalock,test_gtfs_licences,test_layer_zoning_proxy,test_layer_zoning_rules,test_licence_classes,test_manifests,test_status_s03}.py, layers/index.yaml, layers/transit-gtfs/{licences.yaml,manifest.yaml}, layers/zoning-proxy/{fetch.py,manifest.yaml}, layers/zoning-rules/{fetch.py,manifest.yaml,rules.yaml}; this report.

## NOT DONE

- Municode answers scripts with HTTP 403, so it could not be re-opened by plain fetch (team lead rule, no Chrome). The prep citation is kept and each row is marked "not re-opened 2026-11-07". This covers:
  - the 6 rows the prep lead corrected (prep csv lines 713, 714, 886 to 889);
  - 17 of the 18 CANDIDATE rows (they stay NOT FOUND);
  - all 25 rows of the checker's seeded sample.
  Team lead ruling 2026-11-07: spot-check 20 random rows in his Chrome before any page shows tier z/p claims. CARRYOVER -> team lead, before V29 (ARCH-20, D-3.18 coverage tiers) shows tiers.
- Micanopy CivicPlus PDF (403) and Waldo municipalcodeonline (JS shell, 500): not re-opened. CARRYOVER -> V11b.
- Comprehensive plans of High Springs, Newberry, Archer, Hawthorne and Micanopy (density): not read. CARRYOVER -> V11b.
- Commercial, industrial and public districts have no rules rows: 65 of 169 zoning-verified codes are unjoined. 441 of the 586 NOT FOUND fields have no prep research row. These feed D-3.18 tiers z and p. CARRYOVER -> V11b.
- Amtrak GTFS (18.6 MB) is registered but not fetched: its Thruway stop in Alachua is unverified. CARRYOVER -> V11b.
- Megabus terms scope ruling: the site terms say "non-commercial"; whether they cover the feed is unclear. The feed has 0 Alachua stops, so it has no lock row. TEAM NOTE.
- Statewide FLU (FGDL zip, 290,522,030 bytes): not fetched (A3). CARRYOVER -> Phase S.
- Re-fetch into main data at merge (see FOR THE TEAM LEAD 1): project lead.

## BUGS

- WP1 builder: the first Flix lock text "no bus headway is derived" classed refused, because "deriv" is a restriction word. Cause: the restriction rule in manifests. Fix: reworded the text before hashing. Test: test_unreviewed_lock_feed_is_refused_before_download / test_real_flix_entry_fails_closed_without_network.
- WP1 builder: a full-suite failure on manifest byte form. Cause: transit-gtfs manifest hand-edited. Fix: rewritten through write_manifest. Test: test_manifests.
- No bug found by either checker.

## BENCH

- No engine hot path changed: gtfs_licences is a new module off the run path; manifests change = a dict built at import; datalock gains one new function; zoning-proxy fetch is a layer fetch.
- `make bench` not run. Project lead runs the judged bench at the merge gate.
- FLU fetch: 3.3 s wall for Alachua on the new endpoint. No before figure: the old endpoint is dead (499).

## NUMBERS

All real Alachua unless labelled.
- RTS Fall 2026 zip: 845,201 bytes; 972 stops, 972 distinct.
- Intercity feeds, measured, zip deleted after:

| feed | bytes | sha256 | stops | in Alachua bbox | Last-Modified |
|---|---|---|---|---|---|
| Flix generic US | 7,420,375 | 8c37fe07...924b | 1,026 | 3 | 2026-11-04 |
| Megabus | 9,948,068 | c2d36190...8e44 | 998 | 0 | 2026-10-29 |
| Groome | 1,391,504 | 27809958...75e7 | 173 | 0 | 2021-12-14 |

  The bbox count is an upper bound, not the county polygon.
- FLU MapServer: 322,596 features statewide (equals FGDL ptvctcnt), 4,370 Alachua; latest Alachua UPDATEDAY 2019-10-27. Old FeatureServer still 499.
- zoning-rules, cited / NOT FOUND fields per jurisdiction:

| jurisdiction | districts | cited | NOT FOUND |
|---|---|---|---|
| County | 15 | 130 | 65 |
| City of Alachua | 19 | 160 | 87 |
| Archer | 6 | 60 | 18 |
| Gainesville | 26 | 287 | 51 |
| Hawthorne | 15 | 108 | 87 |
| High Springs | 16 | 89 | 119 |
| La Crosse | 1 | 0 | 13 |
| Micanopy | 5 | 32 | 33 |
| Newberry | 19 | 152 | 95 |
| Waldo | 2 | 8 | 18 |
| **total** | **124** | **1,026** | **586** |

- Lock row rows 1,677 = (104 joined codes + 25 unjoined districts) x 13 Parquet rows; distinct_ids 1,352 = 104 x 13.
- Join: 104 of 169 zoning-verified ZONECODEs have a rules row (recomputed by the checker).
- ADU today (districts per answer):

| jurisdiction | allowed | allowed with limits | not allowed | unknown | NOT FOUND |
|---|---|---|---|---|---|
| Gainesville (Sec. 30-5.36, 850 sq ft) | 24 | | 1 | | 1 |
| County | | 7 | 6 | | 2 |
| City of Alachua | | 9 | 10 | | |
| Archer | | 4 | | 2 | |
| High Springs | | 13 | | 2 | 1 |
| Newberry | | 14 | 4 | 1 | |
| Waldo | | 1 | | | 1 |
| Hawthorne | | | | 15 | |
| Micanopy | | | | 5 | |
| La Crosse | | | | | all |

- Parking:
  - Gainesville 0 minimum with a maximum (Sec. 30-7.5 A) in SF, RC, MH, RMF, MU, OR, OF, CP, W, AGR, CON and U1 to U4.
  - Gainesville U5 to U7: 1 per 3 bedrooms (Sec. 30-4.15 A). U8, U9 and DT: no residential minimum.
  - No 0 minimum outside Gainesville.
- Checker citation fallback: all 1,026 cited rows equal their prep csv row on field, value, unit, section, url and date (0 mismatches).

## CHECKS

Gate: every new source has a data.lock row with licence class; `b2p data verify` green.
- New sources with a row: RTS, zoning-rules, zoning-proxy re-source, Flix. PASS.
- Classes match the Decisions rows; hashes recomputed by the checker from the committed texts:

| source | class | review sha256 |
|---|---|---|
| zoning-rules | public-record | 80320aace492a827b6927b5eaa0488ef87a556377069f5c704d21395058b3461 |
| zoning-proxy | attribution | 8507b1483cdf61b2da82089c3d63608ea34eca408af5f8164b2ebdadfc5835de |
| transit-gtfs-flix-us | fetch-only | b369f12f131395b1325a476c5348c44ae058dd01f38f56e40c208eebd8eeabed |

- `b2p data verify` on V11a-data: "data.lock ok: 8 rows". PASS.
- `b2p data verify` on main data dir: RED until the merge step. "zoning-proxy 12001: sha256 e5bd91891b78 on disk but data.lock says b49e41df9037" and "rows 4243 on disk but data.lock says 4370". Cause: main data/zoning-proxy holds the old FeatureServer fetch. Verify is correct; no code bug. Fixed by merge step 1 below.
- WP1 checker: PASS, 7 gate items. Hostile register and lock inputs refused; Flix refused before download while unreviewed; RTS quotes verbatim (re-opened 2026-11-07).
- WP2 checker: items 1, 3, 4 (checkable part), 5, 6, 7 and 8 PASS; item 2 red on main data only (above). Hostile loader inputs (16 kinds) refused.
- Final `make test lint` at the WP2 head, rc=0: pytest "3828 passed, 1 skipped, 1 warning in 347.88s"; vitest "Tests 354 passed | 9 skipped (363)"; e2e "31 passed (15.8s)" (1440 and 390); ruff "All checks passed!"; mypy "Success: no issues found in 76 source files"; import_lint, call_lint ok; "NOTICE ok"; typecheck and lint-hex ok. Load during the run 8.37 (other sessions).
- `b2p data verify` (V11a-data) after the run: "data.lock ok: 8 rows".
- Project-lead round (source_url, stale texts, quoted keys 0108 and 0109, Flix polygon check), 2026-11-07: targeted tests "571 passed in 10.91s"; `make test lint` rc=0 (pytest "3828 passed, 1 skipped, 1 warning in 325.72s"; vitest 354 passed; e2e "31 passed (15.7s)"; ruff "All checks passed!"; mypy "Success: no issues found in 76 source files"; "NOTICE ok"); `b2p data verify` "data.lock ok: 9 rows". This make run started at load 4.28 and overlapped the V04 judged bench (told the project lead). Quoting keys 0108 and 0109 left the zoning-rules Parquet sha unchanged (0091615b...1fc6).
- graphify: `graphify update .` run after the last code commit.
- Skills: caveman, find-skills (not run: run cap and context), superpowers:test-driven-development (builders; WP1 builder drafted the module before its tests, so those did not fail first), superpowers:verification-before-completion. deep-research, efficient-web-research, citation-management: not used by name; the builders used plain guarded fetches.

LOW (no round):
- WP1:
  - Flix stop count: the code counts by the county box, an upper bound. A one-off polygon check on 2026-11-07 (same zip sha256 8c37fe07...924b) against the TIGER 2025 Alachua polygon (geo/fl/tl_2025_county.parquet, GEOID 12001) found all 3 box stops inside (High Springs; Gainesville; Gainesville Bus Stop), so 3 is exact; noted in the transit-gtfs manifest. A polygon test in code is left for V22;
  - L1 a register entry for another FL county loads (lock fails closed via COUNTY_BOX);
  - L2 no host allowlist for register feed urls (transport vetting only);
  - L4 NaN lat/lon is counted, never in box;
  - L5 B2P_TRANSIT_GTFS_BASE_URL seam;
  - L6 a same-size, same-mtime register edit reads stale;
  - L7 the widened test allows any layer id.
- WP2:
  - unit not checked per field; access_date 2099 accepted;
  - Gainesville U1 to DT min_lot_size holds a lot width (labelled);
  - two U8 notes say "team should check which governs";
  - rules.yaml is 605 KB against the 1 MB YAML cap (one file will not scale past Alachua);
  - zoning-proxy distinct_ids 4,369 vs rows 4,370;
  - the FGDL-date-by-count rule misses an edit that keeps the count.

## FOR THE TEAM LEAD

1. MERGE STEP (project lead): after merging, put the new layer data into main data, or main `b2p data verify` stays red on zoning-proxy. Run these from the main checkout `bill2parcel/`, with B2P_DATA_DIR at main data, one at a time:
   ```
   uv run b2p data fetch zoning-proxy --counties 11
   uv run b2p data fetch zoning-rules --counties 11
   uv run b2p data fetch transit-gtfs --counties 11
   uv run python -m b2p.gtfs_licences lock --county 11
   uv run b2p data verify
   ```
   Each fetch appends a new lock row only when the data differs. The RTS row already matches main's legacy folder. If main has no data/current yet, run `uv run b2p data adopt` first so legacy layers get objects.
2. DONE (team lead ruling): zoning-rules source_url now names rules.yaml (GitHub path in the repo) and a known_limits line lists the ten jurisdictions 0100 to 0109 and their code hosts; licence text unchanged (same review hash); new lock row written.
3. RULED (team lead): Municode, CivicPlus (Micanopy) and municipalcodeonline (Waldo) block scripts, so no zoning value was re-opened in V11a; every cited value rests on the prep reading and matches it 1,026 of 1,026. The team lead spot-checks 20 random rows in his Chrome before V29 shows tier z/p claims (CARRYOVER).
4. TEAM NOTE: Megabus site terms ("informational, personal, non-commercial purposes") may or may not cover its GTFS. There are 0 Alachua stops, so no effect today.
5. TEAM NOTE: County and Newberry parking_adu "none required" rests on quoted "if provided" text. That is an interpretation, flagged in the row.
6. RULED (team lead): committed Alachua layer rows in data.lock are wanted; the widened V06 test stays.
7. TEAM NOTE A55 (Alachua mobility fee), research in docs/reports/v2/V11a-prep/team-notes.md:
   - ordinance and district definitions are cited;
   - fee rates (Appendix P) as text and a district GIS layer are NOT FOUND;
   - the only maps are Map A and Map B in the technical report PDF, licence unknown, lock-only.
   No lock row was made (not in V11a scope).
8. TEAM NOTE AR9 (FL DOR residential land-use codes 000 to 009, 2026 NAL/SDF/NAP Users Guide), same file:
   - 003 (Multi-family, 10 units or more) sits under the Commercial heading and in the commercial stratum;
   - 006 reads "Retirement Homes not eligible for exemption"; 008 reads "Multi-family - fewer than 10 units";
   - Rule 12D-8.008 F.A.C. on flrules.org gave 403, so it was not checked against the guide;
   - class public-record.
9. RTS: fetch-only kept (Decisions "RTS GTFS licence"). Alachua outputs: "major stops: rail only, bus headway not licensed". Stale "pending ruling" text fixed in layers/transit-gtfs/manifest.yaml known_limits and licences.yaml (header line 3, RTS decisive_clause).
10. TEAM NOTE (headway): the future headway session V22 (B12, D-1.29/D-1.37 major stops) must call b2p.gtfs_licences.headway_allowed(county, feed_id) before computing any bus headway from GTFS stop_times, and must print rail_only_label (licences.yaml) on the Figure when licensed_feeds(county) is empty. Nothing calls them yet.

## NEXT

- Project lead: independent check, merge main, `make test lint`, judged bench, CI, then merge step 1.
- V12 (critical path V06 -> V12) can use DT-3: zoning-rules is keyed by ZONECODE for the D-1.40 baseline.
- V11b takes the CARRYOVER items.

SKILLS USED: caveman, superpowers:test-driven-development (builders), superpowers:verification-before-completion
READY: unblocks V12
