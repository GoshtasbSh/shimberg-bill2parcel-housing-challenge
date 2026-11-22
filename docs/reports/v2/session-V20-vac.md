# Session V20-vac: the D-1.14 vacancy and group quarters inputs, and the V20-check checker notes

This report covers branch v3/V20-vac, rebased on main d557aac (V20-check merged). The team lead approved adding the D-1.14 vacancy and group quarters inputs as data (2026-11-22). Alachua only (CO_NO 11, FIPS 12001). Every fetch and run read and wrote the scratch store worktrees/V20-scratch/data; bill2parcel/data was not written.

## What changed (one commit each)

- 2f0f680: rents-acs also reads ACS 2020-2024 5-year B25002 (occupancy status), B25004 (vacancy status), B26001 (group quarters population) and B01003 (total population), the same keyless table-based summary files on www2.census.gov, county lines only by HTTP Range. The Census Data API was not used because it needs a key (07-team-notes N4) and no key is ever read. b2p.ceiling multiplies the BEBR identity by (1 - GQ share) / (1 - v) when the cells are present: v = (B25004_002 + 003 + 004 + 005) / (B25002_002 + that sum), GQ share = B26001_001 / B01003_001. The basis records v, the GQ share and the D-1.14 vacancy sensitivities; the NOT FOUND stamps go away when the cells are present.
- a49317b data: the Alachua rents-acs refetch (91 requests, 109,704 bytes), a data.lock row, snapshot sha f8ce600f, NOTICE regenerated, b2p data verify ok.
- ef59c0d checker item (1): the floor counts only complete permit years. permits-bps rows now carry period = 'annual' (every row comes from an annual county file co{YYYY}a.txt, a whole calendar year; the layer never reads the monthly files, which leave out counties that do not report). A year counts only when all its rows are annual, so a year-to-date row (the checker's 3 units of 2026) never shifts the origin or the window; a store without the column applies no floor and says so (NOT FOUND). Checker item (3): the test helper no longer calls executemany on an empty list.
- 0870bca checker item (2): no source sets a 0 sq ft ADU cap (the baseline's caps are 800 to 1,700 sq ft or a share of the living area); a share of a 0 sq ft living area computes to 0. A priced size at or below 0 is no ADU (adu_fits is False), and today's cap at or below 0 caps no bill. Real Alachua has no buildable ADU at 0 sq ft (every 0-cost ADU row has 0 units; the cheapest buildable one costs $39,600), so outputs are unchanged.
- 7bf060a data: the permits-bps refetch with the period column (11 annual files; counts unchanged), a data.lock row, b2p data verify ok.

## Alachua values (ACS 2020-2024 5-year, county line 0500000US12001)

B25002: total 127,731, occupied 116,786, vacant 10,945. B25004: for rent 5,071, rented not occupied 390, for sale only 1,071, sold not occupied 537, other vacant 3,251. B26001 group quarters population 19,154; B01003 total population 285,492.

| quantity | value |
|---|---|
| v (D-1.14, B25004_002 to 005) | 0.05707 |
| GQ share | 0.06709 |
| BEBR identity before (households per year) | 1,389.2 |
| BEBR identity after x (1 - GQ) / (1 - v) | 1,374.5 |
| observed floor (BPS 2021-2025 / 5) | 2,329.6 |
| ceiling used, before and after | 2,329.6 (observed side binds) |

## Sensitivities (D-1.14 v variants; 2.x beta 0 headline, exact from the per-draw uncapped units: the ceiling enters only the cap)

| v variant | v | BEBR identity | missing-middle with the floor | transit with the floor | missing-middle, BEBR alone (no floor) | transit, BEBR alone |
|---|---|---|---|---|---|---|
| B25004_002-005 (used) | 0.05707 | 1,374.5 | 4,345.7 (808.8 to 6,381.0) | 3,432.4 (792.5 to 5,087.7) | 172.4 (0 to 2,610.4) | 172.4 (0 to 2,168.3) |
| without _003 and _005 | 0.04996 | 1,364.2 | same | same | 120.9 (0 to 2,558.9) | 120.9 (0 to 2,149.8) |
| with _008 other vacant | 0.08119 | 1,410.5 | same | same | 352.7 (0 to 2,757.1) | 352.7 (0 to 2,274.2) |
| all vacant / all units (B25002_003 / 001) | 0.08569 | 1,417.5 | same | same | 387.5 (0 to 2,783.1) | 387.5 (0 to 2,298.1) |

The observed floor binds under every variant, so the headlines do not move with v or the GQ share in Alachua.

## Before and after (real Alachua, seed 42)

| run | before (7d1db41 runs) | after (this branch) |
|---|---|---|
| 1.x adu / fees / missing-middle / parking / transit | 4.8 / 1.8 / 0.2 / 3.6 / 0.0 | identical (run 01406e66) |
| 2.x beta 0 missing-middle | 4,345.7 (808.8 to 6,381.0) | identical (run 08d346a2) |
| 2.x beta 0 transit | 3,432.4 (792.5 to 5,087.7) | identical |
| 2.x sweep (5 betas, every scenario) | V20-check report | identical, every row |

Today's 1.x deterministic outputs are byte-identical (today.parquet and adu-benchmark options.parquet, cmp). Builder timings, not judged (load average 22 to 130): 1.x 15.7 s, 2.x 91.1 s.

## Fit

No refit. The fit reads the permits counts, which are unchanged (only the constant period column is new), and never the vacancy, group quarters or ceiling values. The protocol's atoms line names data.lock 208313ab, the lock of the fit; the lock of this branch has two more rows (rents-acs, permits-bps), which is a later vintage, not a change to the fit's inputs.

## TEAM LEAD REVIEW
| value | file:key | source | official / estimate / fitted | what changes if edited |
|---|---|---|---|---|
| v = 0.05707 (B25004_002 to 005 over B25002_002 plus them) | rents-acs b25002_e002, b25004_e002..e005; engine/b2p/ceiling.py vacancy_variants | ACS 2020-2024 5-year, acsdt5y2024-b25002.dat and -b25004.dat (Last-Modified 2026-01-29, read 2026-11-22); D-1.14 formula | official | the BEBR side of the ceiling by 1 / (1 - v) |
| GQ share = 0.06709 (B26001_001 / B01003_001) | rents-acs b26001_e001, b01003_e001; ceiling.gq_share | ACS 2020-2024 5-year, acsdt5y2024-b26001.dat and -b01003.dat (read 2026-11-22) | official | the BEBR side by (1 - GQ share); the decennial 2020 DHC P5 is the other official source, not used (the ACS vintage matches the rents) |
| D-1.14 v sensitivities: without _003/_005, with _008, all vacant over all units | ceiling.vacancy_variants | D-1.14 list; "the old v" read as all vacant units over all units (B25002_003 / 001), an estimate reading | estimate (reading of "old v") | none in Alachua (the floor binds) |
| complete year = every row from an annual BPS file | permits-bps period; ceiling PERIOD_COLUMN | Census BPS annual county files co{YYYY}a.txt; layout https://www2.census.gov/econ/bps/Documentation/cntyasc.pdf | official file kind | which years can enter the floor window |
| a priced ADU size <= 0 sq ft is no ADU | engine/b2p/envelope.py adu_fits, adu_cap | no source sets a 0 cap; design choice (checker LOW) | estimate (design choice) | none in Alachua today |

## Tests

Targeted: test_v20_ceiling_floor (16), test_layer_rents_acs (11), test_layer_permits (22), test_v20_adu_cap_floor (7), test_status_s03, test_licence_classes, test_source_dates, test_envelope, test_proforma, test_scenario, test_livelocal_ops, test_v21_adu, test_rdev, test_hazard, test_runs, test_v21_run_v2, test_parcels and the other layer tests: all pass (750 plus 581 plus 244 in three batches). Ruff clean. No full make test lint and no lock taken.

## FOR THE TEAM LEAD

- The vacancy and group quarters terms are now real for Alachua, and both stamps are gone. They lower the BEBR side from 1,389.2 to 1,374.5 a year; the observed floor (2,329.6) still binds, so no headline moves.
- Writing these two refetches into bill2parcel/data needs the lead's quiet moment: run `b2p data fetch rents-acs --counties 11` and `b2p data fetch permits-bps` there (the fetch rebuilds the store), then `b2p data verify` and `b2p data notice`. The data.lock rows on this branch were written against the scratch store.

## NEXT

- Checker on v3/V20-vac.
- The full make test lint under worktrees/.fulltest.lock before merge.

READY: unblocks V20-vac-checker
