Session V15 report: vintage builder (VB) and Florida session laws (DT-6).
Session V15 wrote it on 2026-11-09. Caveman style per STATUS Decisions.

## BENCH BUDGET (declared before any change, 2026-11-09)
- New stage `vintage build` (b2p.vintage builder, Alachua only, one backtest origin): wall <= 30 s per origin (warm, 5 runs, median), peak RSS <= 2.0 GB. `estimate`: no earlier stage does this work; Alachua PIN set about 108k parcels, Data Book 3 workbooks, small ACS/BPS/H.15/NFIP tables.
- All six origins 2020-2025 in one call: wall <= 3 min, RSS <= 2.0 GB.
- Stages not touched (load, simulate, aggregate, proforma): per-stage gate vs bench/baseline.json, paired A/B vs main if any touched file is on their path.
- `inputs_for_origin` (catalogue read only): no slower than main by more than 10% (paired A/B).

## DONE
WP1 VB (builder Spatial Data Scientist, checker Statistician; 1 review round: fresh builder caveman:cavecrew-builder + Statistician re-check PASS).
- engine/b2p/vintage.py:
  - A1 lead fix: catalogue footer serialised with exclude_defaults (`catalogue_json`). New defaulted field never changes old layer bytes.
  - B1 team lead option (b): `inputs_with_label(origin, catalogues, extra, scope="read")` -> `OriginInputs(inputs, checked, later, label)`. As-of problems label, never raise. MissingVintage and roll-year (`require_roll_year`) still raise. `inputs_for_origin` stays strict (default scope "all").
  - B2 lead option (i): `SHEETS_READ` + `read_sheet_inputs`. Only read sheets checked. Read sheet missing from catalogue = NOT FOUND. No sheet borrows another sheet's date.
  - B3: Data Book rows read only for accepted workbooks, only from read sheets; row as_of must equal catalogue or build raises.
- engine/b2p/datalock.py: A2 lead fix, commit_fetch force path forces only the layer's own rows; extra rows keep `_same` dedupe.
- engine/b2p/vintage_build.py (new): `uv run python -m b2p.vintage_build --out DIR`. Per origin 2020-2025: PIN {t-1}F parcel set, id rule, join to current NAL by column allow-list (no owner/name fields), ACT_YR_BLT >= t rollback to LND_VAL (`estimate`), teardown flags, Data Book t-1 rescale and millage, ACS 5-yr ending t-2, BPS t-1. Output `origin=<t>/parcels.parquet` (zstd) + `protocol.json` (sorted keys, parquet sha). Byte-identical on repeat builds (checker verified).
- layers/census-vintages/ (new layer, manifest + fetch.py): ACS B25031/B25111 5-yr (range reads, Alachua line) and BPS county annual co<y>a.txt rows for 12001. Licence text = rents-acs text byte for byte, class permissive. manifests.py `_V15_SHARED` records the layer in the rents-acs reviewed entry (builder proposal, TEAM LEAD confirm).
- layers/index.yaml, docs/data.md (census-vintages section, 25 layers).
- Fix round 1 (c3b9a72): PIN placeholders "Null" (any case) and "1" are no id, Python and SQL from one list. Rule text updated (d7eb372).
WP2 DT-6 (builder Research Synthesist, checker Legal Compliance Checker; checker FAIL E1, fix by session lead after the run cap, test first, Legal re-check below).
- rules/livelocal-session-laws.yaml (new): 5 law entries (baseline-2022, sb102-2023, sb328-2024, sb1730-2025, ch2026-179 with ch. 2026-163 and ch. 2026-14), provisions with statute subsection, chapter page, section, short quote, status; year_table 21 provision rows 2020-2026 as dated segments (from, to, share_of_year, version, value, cite); provision_key_map to rules/livelocal.yaml names.
- rules/livelocal-session-laws.md (new): plain-English dated summary, same cite ids.
- engine/tests/test_livelocal_session_laws.py (new, 14 tests): official hosts, page + section or NOT FOUND/estimate with reason, ISO dates, unique ids, cites resolve, no em dash; segment tiling and share = days/year; every segment starts on a law or provision effective date; 2026 farm exclusion from 2026-06-25 incl. mixed use.
- Two lines `key: discretionary_approval_6` carry `# gitleaks:allow (clause id, not a secret)`: gitleaks generic-api-key false positive. Hook not bypassed.
Files changed (git diff 539c0de..HEAD): docs/data.md, docs/reports/v2/STATUS.md, docs/reports/v2/session-V15.md, engine/b2p/datalock.py, engine/b2p/manifests.py, engine/b2p/vintage.py, engine/b2p/vintage_build.py, engine/tests/test_datalock_force.py, engine/tests/test_layer_census_vintages.py, engine/tests/test_licence_classes.py, engine/tests/test_livelocal_session_laws.py, engine/tests/test_manifests.py, engine/tests/test_status_s03.py, engine/tests/test_vintage_build.py, engine/tests/test_vintage_v15.py, layers/census-vintages/{manifest.yaml,fetch.py}, layers/index.yaml, rules/livelocal-session-laws.{yaml,md}.

## NOT DONE
1. ACS 5-yr ending 2018, 2019, 2020 (origins 2020-2022): table-based summary files answer HTTP 404 (checker confirmed 2019). Recorded skipped NOT FOUND; no stand-in. Sequence-based summary file or Census API not tried. CARRYOVER -> V19 (or a V15b if TEAM LEAD wants it before V19).
2. H.15 prime t-1: no reviewed licence; datalock fails closed. CARRYOVER -> V19 after TEAM LEAD licence review.
3. NFIP policies in force t-1: no reviewed licence (OpenFEMA terms page HTTP 403 to fetcher; FimaNfipPolicies countyCode 12001 probe HTTP 404, endpoint/filter to check). property-insurance stays "not chosen". CARRYOVER -> V19 after TEAM LEAD licence review.
4. Origin 2015: MissingVintage (2014F skipped by team lead). Outside sealed origins.
5. Prior-year NAL/SDF: NAL 2023F fetched in round 2 (team lead OK, Alachua rows only). Other years and SDF not downloaded (statewide, > 100 MB): CARRYOVER -> Phase S server (A3).
7. BPS 11-month 2019, 2020, 2021: no Alachua line, NOT FOUND (round 2). TEAM LEAD R2-1.
6. Statewide: none run (A3). Vintage build is Alachua only. CARRYOVER -> Phase S.

## BUGS
- B1 (WP1 checker): PIN placeholder "Null" (2024F, 6 rows) and literal "1" (2020F 10 rows, 2021F 1 row) became phantom parcels -> `_NO_ID` matched only "", "0", "<Null>" case-sensitive -> list now "", "0", "1", "<null>", "null" compared trimmed lower-case, SQL built from the same list -> tests test_parcel_id_placeholders_are_no_id, test_placeholder_pins_are_unusable_not_parcels, test_id_sql_matches_python_rule (parity guard). Effect: origins 2021, 2022, 2025 set_size and absent_from_current -1 each; unusable_ids 2021 5->15, 2022 5->6, 2025 0->6.
- E1 (WP2 checker): 2026 farm exclusion started 2026-07-01 (ch. 2026-179) and left out mixed use -> ch. 2026-163 (SB 962) in force on becoming law 2026-06-25 (s. 3, p. 3), excludes farms from commercial, industrial and mixed use (pp. 2-3) -> new segment 2026-06-25..06-30 (version sb962), mixed use in 2026 H2 value, `effective` fields on provisions -> tests test_the_2026_farm_exclusion_starts_june_25_and_covers_mixed_use, test_every_segment_starts_on_an_effective_date, test_segments_tile_the_year_and_share_matches_the_days.
- E2 (WP2 checker): baseline summary said (1)-(3) covered linkage fees before July 2020 -> ch. 2019-165 has inclusionary ordinances, incentives, critical-state-concern exception only; linkage fees from ch. 2020-27 -> wording fixed (value "none" unchanged).
- A2 (lead): commit_fetch force re-appended extra rows -> test_unchanged_extras_gen_lacking_the_layer_appends_exactly_one_row (red 4 rows, green 1 row, verify_lock == []).

## BENCH
- Machine: this Mac (fixed bench machine). Parent: main 539c0de.
- Builder judged run, load 3.71: build per origin median 0.27 s, RSS about 0.30 GB; all six 1.59 s, RSS 0.32 GB. Budget 30 s / 2.0 GB / 3 min: kept.
- inputs_for_origin paired A/B vs main 539c0de, 5 pairs, load 3.5-3.8: 9.04 ms vs 8.40 ms (+7.6%), within the 10% budget. (A first version reading 3 layers was +27%; scoped back to 2 layers.)
- Later runs not judged: builder load 27.35 (0.19-0.28 s per origin, all six 1.18 s, RSS <= 0.28 GB); checker load 9.02 (0.20-0.21 s, all six 1.54 s, RSS 263 MB); fix-round rebuild about 1.6-2.8 s all six.
- No load/simulate/aggregate/proforma path file touched; make bench not needed for those stages. Judged bench at the lead's merge gate.
- Verdict: kept.

## NUMBERS (real Alachua, scratch clone, after fix round 1)
| origin | PIN | PIN rows | unusable ids | set | matched % | rolled back (%) | absent / multi-building | Data Book ratio | millage total (county-wide) | ACS 5-yr | BPS | label |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| 2020 | 2019F | 112,560 | 6 | 103,277 | 98.61 | 2,657 (2.61) | 1,431 / 114 | 0.60528 | 21.6007 (16.5994) | NOT FOUND (404) | 2019 | pseudo (bps 2019) |
| 2021 | 2020F | 113,543 | 15 | 104,148 | 98.76 | 2,446 (2.38) | 1,296 / 101 | 0.62501 | 21.3574 | NOT FOUND (404) | 2020 | pseudo (bps 2020) |
| 2022 | 2021F | 114,535 | 6 | 104,946 | 98.92 | 2,090 (2.01) | 1,140 / 84 | 0.67249 | 21.3055 | NOT FOUND (404) | 2021 | pseudo (bps 2021) |
| 2023 | 2022F | 115,790 | 5 | 106,159 | 99.08 | 2,081 (1.98) | 974 / 61 | 0.78341 | 20.7765 | 2017-2021 | 2022 | pseudo (bps 2022) |
| 2024 | 2023F | 116,795 | 6 | 107,150 | 99.23 | 1,681 (1.58) | 820 / 44 | 0.85920 | 21.0544 | 2018-2022 | 2023 | pseudo (Millage Rates 2024-03-31, bps 2023) |
| 2025 | 2024F | 117,513 | 6 | 107,854 | 99.33 | 975 (0.91) | 728 / 21 | 0.93698 | 20.8095 | 2019-2023 | 2024 | pseudo (bps 2024) |
- Matched % for 2021, 2022, 2025 after fix: matched unchanged, set -1 (checker: +0.01).
- Ratio = Data Book "{t-1} Real Property Just Value" (sheet "Just Value All Property Types", C5) / sum current NAL jv 43,081,914,705 (NAL 2026P). Real.
- BPS annual t-1 file Last-Modified (recorded evidence, checker HEAD-verified): 2020-05-01, 2021-05-03, 2022-04-27, 2024-04-25, 2024-04-25, 2025-05-01. Without BPS: 2020-2023 out-of-sample, 2024 pseudo (millage), 2025 out-of-sample.
- Rescaled set total sum(jv_t) / Data Book level: 0.897, 0.914, 0.930, 0.948, 0.967, 0.983 (2020-2025; checker). See FOR THE TEAM LEAD 3.
- data.lock (scratch): 101 -> 114 rows (census-vintages layer row + 6 ACS + 6 BPS vintage rows); `b2p data verify`: "data.lock ok: 114 rows".
- A1 one-time byte change: only parcels-mapdata-dor footer ("sheets": [] dropped per PIN vintage, 15,165 B -> 15,025 B): its partition sha and layer lock row change on next fetch; vintage rows (raw zip sha) unchanged. databook-dor and census-vintages footers byte-equal.
- Session laws (WP2): ch. 2023-17 approved 2023-03-29, effective 2023-07-01 (s. 49, p. 55); ch. 2024-188 approved and effective 2024-05-16 (s. 12, p. 16); ch. 2025-172 approved 2025-06-23, effective 2025-07-01 (s. 5, p. 15); ch. 2026-179 (CS/CS/HB 1389) approved 2026-06-26, effective 2026-07-01 (s. 13, p. 11); ch. 2026-163 (SB 962) effective 2026-06-25; ch. 2026-14 (SB 104 reviser's bill) effective 2026-05-12. Set-aside 40% for at least 30 years in every enacted text 2023-2026. 51/51 quotes found on the cited page (checker).

## CHECKS
- WP1 Statistician: FAIL (bug B1) -> fix round 1 -> re-check PASS. Refuse-later-vintage: strict raises, labelled names it, for planted later PIN, read sheet, BPS, ACS; later roll year and missing vintage raise on both paths; NOT FOUND read sheet refused; unread later sheet does not label; blank sheet never borrows. Rolled-back share recomputed independently, equal every origin. Determinism PASS. Lock rows PASS.
- WP2 Legal Compliance Checker: FAIL (E1, E2) -> session-lead fix d04122b -> re-check PASS (all 6 items; 2026 segments 175/6/184 days verified against ch. 2026-163 s. 3 p. 3, ch. 2026-179 s. 13 p. 11 and the 2026 statute editions; 9 planted errors in deep copies all caught by the new tests).
- make test lint (session lead, head d04122b + report, load high, worktree): exit=0. pytest `4717 passed, 2 skipped, 2 warnings in 520.24s (0:08:40)`; vitest `Tests  676 passed | 25 skipped (701)`; e2e `101 passed (36.9s)`; ruff `All checks passed!`; mypy `Success: no issues found in 106 source files`; `lint-hex: ok`.
- graphify update . (CLI, AST only): `Code graph updated.`
- Skills: caveman, find-skills (not run as a separate search: the RUNBOOK-v3 §7 list was used as given), data-engineering-data-pipeline, citation-management, deep-research, python-patterns, superpowers:test-driven-development, superpowers:systematic-debugging, superpowers:verification-before-completion, caveman:cavecrew-builder.
- Agent runs: 8 of 8 (WP1 builder, WP1 checker, fix builder, WP1 re-check, WP2 builder, WP2 checker, WP2 re-check; the WP2 fix was written by the session lead, test first, because a fresh builder would have passed the cap).

## ROUND 2 (lead gate round 1 + team lead rows, 2026-11-09)
Main merged: c47895c. Runs: 3 extra (builder Spatial Data Scientist, checker Statistician PASS; 1 spare unused). Session-lead edits: item 6 and the docs fix.
DONE
1. BUG (lead gate, Reality Checker): origin missing pre-registered inputs was labelled out-of-sample. Fix: `sample_label(..., missing=())`, `inputs_with_label(..., missing=())`, `OriginInputs.missing`, protocol key `missing_inputs`; label "pseudo-out-of-sample (later inputs: ...; missing inputs: ...)" (D-1.8). Test test_an_origin_missing_inputs_is_pseudo_and_names_them replaces the wrong assertion; revert of the rule turns 5 tests red (checker). Every origin is now pseudo (h15-prime, nfip-policies always missing).
2. Rescale (team lead "V15 rescale"): denominator = sum jv after rollback over the matched set (`vintage_build.rescale`). sum(jv_t)/Data Book level = 1 within rounding at every origin (checker recomputed: gaps +1,128 to -1,350 USD).
3. BPS (team lead "V15 BPS file"): co<yy>11y.txt of t-1, survey date checked, labelled 11-month; annual file never read by an origin. Catalogue keeps http_last_modified. co1911y, co2011y, co2111y list 26 FL counties, no Alachua line: NOT FOUND, no stand-in (checker downloaded and confirmed, shas 8e59d8c2/558a5b0f/e66a1b53).
4. NAL 2023F (team lead "V15 prior NAL", confirmed by the team lead in this session's chat 2026-11-09): new layer layers/nal-prior-dor (fetch.py, manifest), Alachua only. Downloaded once 872,655,425 B (listed size = approved size, cap 900,000,000 for this layer only) via dor_portal.download (transport.open_url + Guard), 4 min 19 s; Alachua member read inside the zip, zip deleted in finally; no *.zip/*.csv/*.part left (checker). Raw sha256 8b2501ee1498cd693acf466a2ad0959857dcfd3d749ce71d7f465d3a0b0e9bba; lock row nal-prior-dor-2023f (url .../~NAL-Temp/NAL/2023F.zip, public-record by nal-dor text hash). 106,744 rows and ids, ASMNT_YR 2023, sum JV 36,824,872,155; owner, fiduciary, legal, address columns never read. As-of: zip member 2026-10-29 (HTTP Last-Modified 2026-11-03, re-post); original DOR posting date NOT FOUND, so strict refuses origin 2024 (LaterVintage nal-prior-dor-2023f) and the labelled path names it. Use: origin 2024 labelled path takes 2023F attributes instead of the rollback (0 rolled back); `--no-prior-nal` keeps the rollback. Never B2P_STATEWIDE=1; no statewide exception needed.
5. LOW fixed: census as-of wording (Last-Modified can fall before or after first release; no "upper bound"); census_for_origin and prior_roll raise DuplicateVintage (test first).
6. Session laws (team lead "V15 retroactive farm", lead rulings (11)): rules/livelocal-session-laws.yaml `rule_file_versions` (pre2020, b2020, b2022, sb102, sb328, sb1730, sb962 2026-06-25..06-30, hb1389), sb328 and sb1730 carry `retroactive_farm_rule: noted, not applied` with ch. 2026-179 s. 3 cite; md section added. Tests test_rule_file_versions_cover_every_segment_version, test_2024_and_2025_versions_note_but_do_not_apply_the_retroactive_farm_rule (red then green). WP2 LOWs fixed: 2024 hub conditions now opened (county text "; and", s. 1 p. 4); ch. 2026-179 industrial examples struck (meat, citrus, produce packing); ch. 2026-163 county s. 1 pp. 1-2.
7. docs/data.md: census-vintages section rewritten for 11-month BPS and as-of wording (checker doc defect); nal-prior-dor Source/License/Refresh lines (test_docs_data_lists_every_layer_with_license_and_refresh red then green).
Files (round 2): engine/b2p/{vintage.py,vintage_build.py,manifests.py}, layers/census-vintages/{fetch.py,manifest.yaml}, layers/nal-prior-dor/{fetch.py,manifest.yaml}, layers/index.yaml (26 layers), docs/data.md, rules/livelocal-session-laws.{yaml,md}, tests test_vintage_build.py, test_vintage_v15.py, test_layer_census_vintages.py, test_layer_nal_prior.py (new), test_livelocal_session_laws.py, test_licence_classes.py, test_manifests.py, test_status_s03.py.
NUMBERS (real Alachua, scratch)
| origin | ratio | sum jv_t / level | BPS 11-month t-1 (Last-Modified) | label |
|---|---|---|---|---|
| 2020 | 0.675081 | 1.000000043 | co1911y NOT FOUND (2019-12-23) | pseudo (missing: acs5-b25031 2018, acs5-b25111 2018, bps-11month 2019, h15-prime, nfip-policies) |
| 2021 | 0.684045 | 0.99999995 | co2011y NOT FOUND (2020-12-23) | pseudo (missing: acs 2019 x2, bps-11month 2020, h15-prime, nfip-policies) |
| 2022 | 0.722916 | 0.999999973 | co2111y NOT FOUND (2021-12-21) | pseudo (missing: acs 2020 x2, bps-11month 2021, h15-prime, nfip-policies) |
| 2023 | 0.826453 | 1.000000014 | co2211y (2022-12-21) | pseudo (missing: h15-prime, nfip-policies) |
| 2024 | 1.006088 (2023F roll) | 1.000000026 | co2311y (2023-12-21) | pseudo (later: databook millage #Millage Rates, nal-prior-dor-2023f; missing: h15-prime, nfip-policies) |
| 2025 | 0.953213 | 0.999999983 | co2411y (2024-12-23) | pseudo (missing: h15-prime, nfip-policies) |
- Origin 2024 `--no-prior-nal`: ratio 0.888349, 1,681 rolled back. Matched jv (denominator) 2020-2025: 38,627,235,241; 39,363,772,019; 40,076,855,357; 40,838,371,630; 36,792,014,219 (2023F); 42,348,404,255.
- Rollback vs real 2023F (origin 2024 set; checker recomputed, all equal): compared 105,973; building presence agrees 103,696 (97.85%); rollback building / real none 1,839 (991 with act_yr_blt 2023); rollback none / real building 438; cutoff act_yr_blt < t-1 would agree 98.72%; act_yr_blt equal 84,557 of 84,884 (99.61%); median current/real jv 1.118564 unscaled, 0.993675 rescaled; corr jv_t vs real 0.992516 (log 0.950876); in 2023F not matched 292, matched not in 2023F 357.
- data.lock scratch 116 -> 120 rows (census-vintages layer + bps-11month 2022, 2023, 2024; plus nal-prior-dor layer and nal-prior-dor-2023f rows earlier in round 2); `b2p data verify`: "data.lock ok: 120 rows".
BENCH (not judged: load 4.1-8.1): per origin 0.12-0.69 s, origin 2024 0.28-0.85 s (two sets + agreement), all six 1.35-1.61 s, max RSS 0.40 GB. Budget 30 s / 2.0 GB / 3 min: kept.
CHECKS: round-2 Statistician PASS (items 1-7, no confirmed bug; one doc defect fixed). make test lint (scratch data env, code head 2422b67): test target `4739 passed, 2 skipped, 2 warnings in 460.13s`, vitest `Tests  676 passed | 25 skipped (701)`, e2e `101 passed (40.8s)`; lint first stopped on `b2p data notice --check` (scratch NOTICE stale after the new scratch lock rows), scratch NOTICE regenerated (`b2p data notice`, scratch file only; repo NOTICE untouched, the merge step regenerates main's), then `make lint` exit 0 (ruff, format, mypy 106 files, import_lint, call_lint, uv-lock-digest, notice --check, lint-hex ok). graphify update . run.
FOR THE TEAM LEAD (round 2)
- R2-1: BPS 11-month 2019-2021 have no Alachua line: origins 2020-2022 have no BPS input (NOT FOUND). Accept, or name another official source.
- R2-2 (checker LOW 1): origin 2024 with the 2023F roll shows Jan 1 2023 buildings; 991 parcels built in 2023 look vacant. V16 outcome step must not count them as 2024 builds or misses. Rule: should rollback origins use ACT_YR_BLT >= t-1 to match their {t-1}F pins and Data Book year (agreement 98.72% vs 97.85%)?
- R2-3: every origin is pseudo-out-of-sample until H.15 and NFIP are fetched (V19).
- R2-4 LOW: homestead from EXEMPTIONS code 01 (estimate) 53,439 vs 53,650 with jv_hmstd > 0; Data Book 2023 real JV 37.016B is 0.5% above NAL 2023F total 36.825B (unexplained); nal-prior-dor catalogue details.homestead_rule records the looser pattern (main refetch records the tightened one); 2023F original posting date NOT FOUND.

## ROUND 3 (lead gate round 2 green; STATUS "V15 BPS 2020-2022", "V15 rollback cutoff", 2026-11-09)
Merged local main 60d51f9 (`git merge --no-autostash main`, STATUS only).
1. R2-1 (team lead): origins 2020-2022 read the annual t-1 BPS file co<yyyy>a.txt (kind bps-annual, labelled annual, 67 counties, construction-cost-bps parser), named as a later input in the pseudo label (posted after Jan 1 of t); 2023-2025 keep the 11-month file. `vintage.ANNUAL_BPS_ORIGINS`, `vintage.census_files(origin)`; census-vintages fetch adds the 3 annual files, the 3 empty 11-month files stay skipped NOT FOUND (reason names the annual file). Tests first (red: `module 'b2p.vintage' has no attribute 'census_files'`): test_origins_2020_to_2022_use_the_annual_bps_file_of_t_minus_1, test_the_annual_bps_file_is_found_for_2021_and_labels_it_later, test_the_annual_file_gives_alachua_rows_for_2019_to_2021, test_origin_2024_reads_the_11_month_bps_file; fixture and lock-row counts updated (12 vintage rows).
2. R2-2 (lead): rollback cutoff ACT_YR_BLT >= t-1 (`_parcels(..., origin - 1, ...)`), protocol field `parcels.rollback_cutoff`; agreement keeps the old cutoff t as `building_agree_if_cutoff_t`. Tests first: test_the_rollback_cutoff_is_t_minus_1 (origin 2022, parcel built 2021 rolled back), test_agreement_reports_the_old_cutoff_t_as_the_alternative.
Files (round 3): engine/b2p/{vintage.py,vintage_build.py}, layers/census-vintages/{fetch.py,manifest.yaml}, docs/data.md, tests test_vintage_v15.py, test_vintage_build.py, test_layer_census_vintages.py.
NUMBERS (real Alachua, scratch; census-vintages re-fetched 2026-11-09)
| origin | cutoff | matched | rolled back (share of matched) | ratio | sum jv_t / level | BPS t-1 (Last-Modified) | label |
|---|---|---|---|---|---|---|---|
| 2020 | >= 2019 | 101,846 | 3,497 (3.43%) | 0.681752 | 1.00000001 | co2019a 4ea529be (2020-05-01) | pseudo (later: bps-annual-2019; missing: acs 2018 x2, h15-prime, nfip-policies) |
| 2021 | >= 2020 | 102,852 | 3,397 (3.30%) | 0.694233 | 0.999999951 | co2020a 04efba6d (2021-05-03) | pseudo (later: bps-annual-2020; missing: acs 2019 x2, h15-prime, nfip-policies) |
| 2022 | >= 2021 | 103,806 | 3,157 (3.04%) | 0.733909 | 0.999999981 | co2021a ce2c9aa7 (2022-04-27) | pseudo (later: bps-annual-2021; missing: acs 2020 x2, h15-prime, nfip-policies) |
| 2023 | >= 2022 | 105,185 | 3,162 (3.01%) | 0.839070 | 1.00000001 | co2211y (2022-12-21) | pseudo (missing: h15-prime, nfip-policies) |
| 2024 | 2023F roll used | 106,265 | 0 (prior roll); 2,782 (2.62%) with `--no-prior-nal` | 1.006088 (0.903453 no prior) | 1.000000026 | co2311y (2023-12-21) | pseudo (later: databook millage #Millage Rates, nal-prior-dor-2023f; missing: h15-prime, nfip-policies) |
| 2025 | >= 2024 | 107,126 | 2,078 (1.94%) | 0.966865 | 1.000000025 | co2411y (2024-12-23) | pseudo (missing: h15-prime, nfip-policies) |
- Agreement, rollback at t-1 vs real 2023F (origin 2024): compared 105,973; building presence agrees 104,613 (98.72%; old cutoff t 103,696, 97.85%); rollback building / real none 848 (was 1,839); rollback none / real building 512 (was 438); act_yr_blt equal 84,556 of 84,810 (99.70%); median current/real jv 1.116308 unscaled, 1.008532 rescaled; corr jv_t vs real 0.997276 (log 0.956779); in 2023F not matched 292, matched not in 2023F 357.
- data.lock scratch 120 -> 121 rows (census-vintages layer row replaced; bps-annual 2019, 2020, 2021 added); `b2p data verify`: "data.lock ok: 121 rows". Protocol byte-identical on rebuild (origin 2022).
BENCH (not judged, load 14.3): all six 1.59-2.21 s, median of 5 warm runs 1.81 s (round 2: 1.35-1.61 s at load 4.1-8.1; same SQL, one constant changed), max RSS 0.34 GB. Budget 30 s / 2.0 GB / 3 min: kept.
NOTE FOR V16 (R2-2): rollback origins clear buildings with ACT_YR_BLT >= t-1, so the outcome step never counts a parcel built in t-1 as an origin-t build or miss; outcomes start at ACT_YR_BLT >= t.
CHECKS (round 3): make test lint (scratch data env): test target `4745 passed, 2 skipped, 2 warnings in 505.54s`, vitest `Tests  676 passed | 25 skipped (701)`, e2e `101 passed (42.1s)`, lint exit 0 (mypy `Success: no issues found in 106 source files`, lint-hex ok). Earlier round-3 runs failed and were fixed: manifest name with an unquoted colon (YAML), index.yaml name mismatch, the loopback-guard text check on `, True)` in the fetch loop, ruff E501 x5 and SIM300. Scratch NOTICE regenerated (scratch file only). No checker agent run this round (the extra run is spent).

## FOR THE TEAM LEAD
1. Licence: confirm census-vintages under the rents-acs text (manifests `_V15_SHARED`, class permissive by text sha).
2. Millage sheet: builder reads Data Book "Millage Rates" (Total Millage Rate, Sub Total County Wide), not "Taxes Levied" (dollars, not a rate). Effect: origins 2023 and 2025 not refused on Data Book sheets; origin 2024 pseudo (Millage Rates sheet "Data Extract: March 2024"). Change = edit `vintage.SHEETS_READ`.
3. Rescale denominator (Statistician, method): ratio uses the whole current NAL (109k, buildings kept), so the rescaled set sums to 0.897-0.983 of the Data Book level, worst for old origins. Option: denominator = rolled-back matched set, hits the level by construction. Decide.
4. BPS: all six origins pseudo only because the annual t-1 file was posted after Jan 1 of t. Options: (a) keep annual t-1, labelled pseudo; (b) amend D-1.38 to the year-to-date-through-November file of t-1 (co1911y.txt Last-Modified 2019-12-23, co2311y.txt 2023-12-21, co2411y.txt 2024-12-23).
5. H.15 and NFIP licence texts: Fed disclaimer (https://www.federalreserve.gov/disclaimer.htm, read 2026-11-09) says Board website information is public domain unless otherwise indicated, cite the Board. OpenFEMA terms page not read (HTTP 403). Review both before those fetches.
6. N7 prior-year NAL/SDF (listing only, accessed 2026-11-09, nothing downloaded): Tax Roll Data Files hold only NAL 2026F (64 files, e.g. "Alachua 11 Final NAL 2026.zip" 8,700,932 B, modified 2026-10-16; our store holds 2026P), NAL 2026P, SDF 2026F (Alachua 407,513 B), NAP 2026F, NAV 2010-2025 (non-ad valorem, not NAL). Prior years exist only statewide under ~Public Records staging (modified 2026-11-02): NAL https://floridarevenue.com/property/dataportal/Documents/PTO%20Data%20Portal/~Public%20Records/~NAL-Temp/NAL/<YYYY>{F,P,S}.zip, 71 zips 2002F-2026S, 56,799,540,565 B total; 2019F 821,614,881; 2020F 827,983,950; 2021F 842,816,997; 2022F 865,445,222; 2023F 872,655,425; 2024F 880,088,008; 2025F 890,092,498. SDF .../~SDF-Temp/SDF/<YYYY>{F,P,S}.zip, 54 zips 2009F-2026S, 2,166,649,544 B; 2019F-2025F 50.7-64.2 MB each. Statewide + > 100 MB: needs written approval (A3 says Phase S server). A prior-year NAL would replace the rollback estimate and make same-id teardowns detectable. Decide.
7. ACS 2018-2020 vintages: read sequence-based summary files or Census API (small, Alachua only)? Decide; else origins 2020-2022 have no rent input.
8. NAL 2026F is out (2026-10-16); the store and the rescale use 2026P. Refetch would shift ratio and attributes.
9. TEAM NOTE: older codex R1 note says set-aside 15 years; every enacted text says at least 30 years. V18/V19 use 30.
10. TEAM NOTE: ch. 2026-179 s. 3 makes its (7)(n) farm sentences retroactive to 2024-01-01. Year table records law in force by date and does not back-date ((n) did not exist before 2025-07-01). Decide whether 2024 and 2025 rule files apply it.
11. TEAM NOTE: ch. 2026-163 and ch. 2026-14 have no law entry of their own (filed under ch2026-179). ch. 2026-163 now has its own 2026-06-25 segment (version sb962). Decide whether either needs a rule-file version.
12. TEAM NOTE: military (from 2024) blocks administrative approval only; historic (from 2025) is a height/design option, not an exclusion. Engine must not model either as an exclusion.
13. TEAM NOTE: 2024 (7)(f)2.a. and b. (ch. 2024-188) are conjunctive: county text p. 4 reads "; and" (Legal checker). YAML still marks it `estimate`: LOW, upgrade to opened in V19.
14. TEAM NOTE: year-table key names differ from rules/livelocal.yaml for max_density, height_max, parking_cut_transit_stop, parking_elimination_tod; `provision_key_map` maps them.
15. Scratch clone "<ROOT>/worktrees/V15-scratch" (data + data.lock, about 286 MB APFS clone, plus checker folders): delete after the merge step.
16. MERGE STEP (project lead, main checkout, after merge, one at a time; round 3 version):
    cd "<ROOT>/bill2parcel"; uv sync
    uv run b2p data fetch parcels-mapdata-dor --counties 11   # A1 footer byte change: new layer row, vintage rows unchanged
    uv run b2p data fetch census-vintages --counties 11       # 6 ACS + 3 bps-11month + 3 bps-annual vintage rows + layer row
    nal-prior-dor: the statewide 872,655,425 B download repeats on main ONLY with a new written OK from the team lead:
      uv run b2p data fetch nal-prior-dor --counties 11       # same sha enforced by locked_sha
    or copy the scratch Alachua layer object "<ROOT>/worktrees/V15-scratch/data/objects/nal-prior-dor" and its two data.lock rows (nal-prior-dor, nal-prior-dor-2023f) into main, then verify.
    uv run b2p data verify
    uv run b2p data notice; uv run b2p data notice --check
    optional: uv run python -m b2p.vintage_build --out <backtest out dir>   (--no-prior-nal keeps the rollback at 2024)
    databook-dor needs no re-fetch. The census-vintages manifest in the branch carries the scratch snapshot (2024-12-23, sha d3d11169..., 204 rows); the main fetch rewrites it.
LOW (no round): census as-of = HTTP Last-Modified (upper bound, Census first-release dates not read; BPS 2022 file re-posted 2024-04-25); `http_last_modified` field empty on census inputs (date only in asof_evidence); ACS lock sha256 is of header + Alachua line, not the raw file; rolled-back parcels get dor_uc null (vacant code at t-1 NOT FOUND); one-building teardown+rebuild under same id not detectable without prior NAL (protocol says so); census fetch records the official URL under a test override base (as V11b); NOTICE stale on scratch until merge step regenerates it; `inputs_for_origin` default scope "all" still refuses 2023/2025 on unread sheets for strict callers; Python strip() vs DuckDB trim() differ on tabs/newlines (0 real rows affected); parity test test_id_sql_matches_python_rule is a guard, not a regression test; WP2: residential_sqft_share 2025-2026 cites sb1730 affordability_share (add own provision, p. 8); story_height_max 10-ft story reading of ch. 2025-172 p. 9 should be tagged estimate or noted; WP2 re-check: ch. 2026-179 also strikes meat packing, citrus and produce processing facilities from the industrial-use examples (p. 4 county, p. 7 city; covered by s. 3 retroactivity), not mentioned in the YAML value; ch2026-163.definitions county cite should read s. 1, pp. 1-2; vintages 2015F/2017F/2018F hold other placeholders ("0" x9400, "5", "1") not used by any origin.

## NEXT
- Lead: independent check, merge, merge step above, judged bench.
- V16: rollback cutoff is ACT_YR_BLT >= t-1 (STATUS "V15 rollback cutoff"); count origin-t builds and misses from ACT_YR_BLT >= t only, never a parcel built in t-1.
- V19, V20, V26 read the origin sets (`b2p.vintage_build`, `vintage.inputs_with_label`) and rules/livelocal-session-laws.yaml (dated rule files from its year_table). Carried to V19: ACS 2018-2020, H.15, NFIP (after licence and TEAM LEAD items 4, 5, 7).

SKILLS USED: caveman, data-engineering-data-pipeline, citation-management, deep-research, python-patterns, superpowers:test-driven-development, superpowers:systematic-debugging, superpowers:verification-before-completion, caveman:cavecrew-builder
READY: unblocks V19, V20, V26
