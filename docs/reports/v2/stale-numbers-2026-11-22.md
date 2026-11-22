# Stale numbers after the 2026-11-21 outage (audit, 2026-11-22)

This file lists every numeric claim about Alachua results, fitted values, e0, beta, headline units and timings in docs/ and the app copy, checked against the current files. Session V21 made it on branch v3/V21-stale from main e63a0f8, at the project lead's request. Every "new" value below has its source; nothing is invented.

## Sources of the current values

- Fresh real run `7b5b4f4326e8...` (main e63a0f8, clean tree, 2026-11-22, builder machine, load 8 to 16, not judged): `b2p run simulate --counties 11 --draws 1024 --seed 42 --assumptions assumptions/fl-2026q3-v2.yaml --fitted 12001=f3349e13...`, with `B2P_DATA_DIR=bill2parcel/data` and the output folder in `worktrees/V21-scratch/stale-run`. The run wrote only `data/.run-roots` inside the data folder.
- `data/b2p.duckdb`, read-only queries (join counts, municipalities, lot areas, roll).
- `data.lock` (parcels-fgio last_edit_date 2026-11-16, 108,938 rows; nal-dor 2026-10-16, 109,374 rows).
- The run manifest's `layer_snapshots`, `builder_floor` and `demand_limited` fields.
- `b2p data proxy-accuracy --county 11` (1.6 s).
- `validation/fitted/12001-f3349e13...json` and `validation/protocol.yaml`.

Real 2.x numbers are DIAGNOSTIC until the gate.

## Changed or labelled

| # | File:line (after the fix) | Old claim | New value | Source | Action |
|---|---|---|---|---|---|
| 1 | docs/data.md:472-473 | parcels-fgio snapshot 2025-12-30, 107,934 rows; nal-dor 2026-07-27, 109,378 rows | parcels-fgio 2026-11-16, 108,938; nal-dor 2026-10-16, 109,374 | data.lock; run manifest layer_snapshots | kept as the dated 2026-10-03 record; current block added at data.md:495 |
| 2 | docs/data.md:480-485 | join report: polygons 107,934, attributes 109,378, joined 107,789, polygons without attributes 145, attributes without polygon 1,589, outside any place 50,224 | 108,938; 109,374; 108,923; 15; 451; 50,493 | b2p.duckdb (parcel_polygons, parcel_attributes, parcel_place) | current block at data.md:495 |
| 3 | docs/data.md:488 | 117,543 polygon rows; 7,906 parcels merged from 17,515 rows; 100,028 single-row | 118,535; 7,898 from 17,495 (at most 51); 101,040 | b2p.duckdb parcel_polygons.polygon_rows | current block |
| 4 | docs/data.md:489 | lot_area_m2 median 1,580.8, minimum 1.04, maximum 8,896,587.2 | median 1,560.6, minimum 2.3, maximum 8,896,587.2 | b2p.duckdb | current block |
| 5 | docs/data.md:490 | all NAL rows from the 2026 Preliminary roll (2026P) | all 109,374 from the 2026 Final roll | b2p.duckdb parcel_attributes.roll | current block |
| 6 | docs/data.md:491 | 57,710 in 9 municipalities (Gainesville 39,021, Alachua 6,240, Newberry 4,916, High Springs 4,147, Hawthorne 1,224, Archer 783, Waldo 646, Micanopy 470, La Crosse 263) | 58,445 (39,057; 6,653; 5,075; 4,262; 1,232; 785; 646; 472; 263) | b2p.duckdb parcel_place joined to places | current block |
| 7 | docs/data.md:33 | data folder 29 MB | NOT FOUND (not remeasured) | none | labelled "2026-10-03, pre-outage; not remeasured" |
| 8 | docs/method.md:457, 524, 615, 686, 749 (sections 11, 12, 14, 15, 16) | 1.x timings (make run about 3.0 s, 1.94 GB), 6,556 atoms, every median 0, the 107,934-parcel figures, all from 2026-10-11 | current 2.x run: 31.07 s wall, 2.64 GB peak, 28.37 s inside (deterministic 20.91 s, hazard 6.05 s), 62,880 atoms | fresh run log and /usr/bin/time -l | each section has a "Historical record, not current" banner; new section 24 at method.md:1088 |
| 9 | docs/method.md:961 (section 19, already marked historical) | proxy accuracy 63,268 of 107,801 (58.7%); not other 62,610 of 85,215 (73.5%); 1,000 two_family | 63,746 of 108,795 (58.6%); 63,034 of 85,879 (73.4%); 1,005 two_family | b2p data proxy-accuracy --county 11 | current value in section 24 |
| 10 | docs/method.md:1088 (new) | none: no current 2.x headline in the docs | missing-middle 246.2 (0.0 to 2,663.5); transit 246.2 (0.0 to 2,223.7); adu, fees, parking 0.0; ceiling binds 96.7% / 88.7% / 47.1%; e0 0.512592832849 against e_high 0.4741 | fresh run state output and manifest | added as DIAGNOSTIC |
| 11 | docs/defaults-review.md:17, 119, 805 | 107,934-parcel measurements; section 4 results; section 10 counts (169 to 21,704 and so on) | not rerun (1.x engine, retired take-up path) | none | banner at defaults-review.md:20 and "Historical" at line 119 |

Note added 2026-11-22 (V20-numbers): row 10's headline values are superseded. After the V20-check fixes (the D-1.14 floor never below observed permits, the ADU size cap as a maximum) and V20-vac (vacancy and group quarters), run 08d346a2 gives missing-middle 4,345.7 (808.8 to 6,381.0) and transit 3,432.4 (792.5 to 5,087.7); the ceiling caps today or the bill in 80.9% / 58.3% / 6.7% of draws. docs/method.md sections 24 and 25 and docs/reports/v2/session-V20-numbers.md hold the current values.

## Checked, still current (no change)

- docs/method.md section 20 (builder response prior): 0.123, SE 0.034, point 0.3075, high 0.4741. These match validation/protocol.yaml:202-209.
- docs/method.md sections 8, 9 and the equations, registry and ADDING-A-METHOD blocks are generated by `make docs`; `make_docs --check` passes after the edit.
- Fitted values (alpha, nb_k, shock_sd 0.787397, new_plat) and beta_cap 0.082005 are not quoted in docs/ or app/src.
- README.md has no result, fit or timing number. Its only number is the 50 MB upload limit, a code constant.
- App copy (app/src) has no Alachua result, fit value or timing. The 80% interval, tier thresholds, 999,999,999 caps and 1,609.344 m are definitions, not measurements.

## For the team lead (not changed)

1. **Proxy zoning gloss "single-family zoning correct for 56-82% of parcels checked (Alachua only)".** It appears at docs/glossary.md:100, engine/b2p/vocab.yaml:147 and app/src/api/vocab.ts:58. The wording is approved design copy (06-DESIGN D-3.13, FI-17), and the repo does not record where 56-82% comes from (NOT FOUND). The current measurement from the proxy-accuracy confusion matrix is: proxy single_family precision 39,202 of 70,432 (55.7%), verified single_family recall 39,202 of 43,086 (91.0%), overall 58.6%. A wording change needs your OK, then vocab.yaml and the generated vocab.ts.
2. **FGIO date.** The lead's note says "FGIO parcels 2026-11-18". data.lock and the run manifest give parcels-fgio snapshot 2026-11-16 (last_edit_date), fetched 2026-11-22T04:43:14Z. The docs use 2026-11-16.
3. **Layer manifests outside docs/.** layers/parcels-fgio/manifest.yaml:40,43 and layers/nal-dor/manifest.yaml:41,44 keep the dated 2026-10-03 read notes (107,934; 2025-12-30; 109,378). Their snapshot rows are already current (108,938; 109,374). They are not changed here.

## Lead decisions 2026-11-22 (after e4854be)

- Item 1 (the gloss) is done. The unsourced "56-82%" is gone from engine/b2p/vocab.yaml:148, app/src/api/vocab.ts:58 and docs/glossary.md:100, which are regenerated by `uv run python -I tools/vocab_gen.py`, the vocab step of `make types`. The counts are recorded in evidence/proxy-accuracy-alachua.yaml. engine/tests/test_proxy_gloss.py was written first and failed. It checks that the gloss numbers equal the recorded counts, rounded per 100, and that "56-82" is in none of the three files.
- Item 2: the FGIO vintage is 2026-11-16 per data.lock. The lead fixes its own notes.
- Item 3: OK as is.

### TEAM LEAD REVIEW

| Value | Old | New | Source | Check with |
|---|---|---|---|---|
| proxy_zoning gloss (D-3.13 chip copy) | "single-family zoning correct for 56-82% of parcels checked (Alachua only)", no source | "of parcels the model calls single-family, 56 in 100 are; it finds 91 in 100 of them (Alachua only, checked 2026-11-22)" | precision 39,202 of 70,432 (55.7%), recall 39,202 of 43,086 (91.0%); `b2p data proxy-accuracy --county 11` on the data of run 7b5b4f43; evidence/proxy-accuracy-alachua.yaml; docs/method.md section 24 | team lead, then a planner reader for the wording |
