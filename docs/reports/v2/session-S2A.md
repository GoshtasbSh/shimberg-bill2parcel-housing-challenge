# Session S2A: fit chain and fetchers take any Florida county (Step 2, session A)

This report covers Step 2 session A, approved by the team lead on 2026-11-28 (plan:
`panel/run-2026-11-28-phaseS/PLAN-STEP2.md`). The fit chain and seven of the eight
Alachua-locked fetchers now take any of the 67 Florida counties on the statewide server
(B2P_STATEWIDE=1). On this machine everything stays Alachua only (rule A3).

## Status

Built and tested on the Mac with Alachua real data plus 2-county synthetic fixtures.
Nothing statewide was fetched or run. Not committed until the team lead's OK.

## What was built

- `engine/b2p/fetch_scope.py` (new): the one county gate every generalized fetch uses.
  Off the server only `[11]`; with B2P_STATEWIDE exactly "1", any county of the state
  pack, and no list means all 67. It also holds the county FIPS and name lookups and
  one name-spelling rule (`name_key`: "St. Johns", "Saint Johns", "ST_JOHNS" match;
  Miami-Dade also matches the old name "Dade").
- Fit chain: `fit_year.build`, `vintage_build` (`build_origin`, `build_all`, `--county`),
  `vintage.read_catalogues`, `fit_write` (`targets`, `year_pair`, `build`, labels name
  the county) and `rolling.origin_forecaster` take a county argument, Alachua by
  default. `b2p fit write-fitted --county N` fits one county (Alachua only off the
  server). The fit-year cache key and protocol add `co_no` only for another county, so
  every Alachua key and protocol stays byte-identical.
- Fetchers, each reading every source file once for all the counties asked, writing one
  partition and one catalogue per county:
  - census-vintages: one ACS range read for all county lines; one BPS file download.
  - census-seq-vintages: one geography file, one pass per sequence file (no per-county
    rescan).
  - fit-vintages: the national H.15 package once, copied to each county; the NFIP
    window queried per county (the query names the county; rows of another county are
    refused, as before).
  - housing-units-pep: each workbook once; each county's ".<Name> County, Florida" line.
  - databook-dor: each workbook once; each county's row by name.
  - nal-prior-dor: the statewide zip once; each county's CSV member by its DOR number.
    Off the server only 2023F at its approved size; on the server
    B2P_NAL_PRIOR_VINTAGES adds final rolls, their listed size recorded, not pinned.
  - parcels-mapdata-dor: each county's PIN zip by name (any spelling); folder listings
    cached so 67 counties list each folder once. The 100 MB cap stays for every county:
    a larger zip is skipped with its size (TL10 part 1).

## Bug found and fixed while generalizing

The 2019 to 2021 BPS 11-month files list only 26 of 67 Florida counties, and the
parser refuses a partial file. For Alachua this never showed (it is not listed, so the
file was skipped). With two counties the fetch crashed. Fix: one rule for every county,
the team lead's 2026-11-09 rule for Alachua: origins 2020 to 2022 read the annual file;
a county the partial file does list is skipped with the reason "one rule statewide".

## Tests (written with the code)

- New: `test_fetch_scope.py` (10), `test_fit_year_county.py` (9: a county 12 fit-year
  folder beside an unchanged Alachua partition, its lock rows, cache key, reuse, labels,
  `--county`), and two-county tests in each fetcher test file (partitions, Alachua
  partition equal to an Alachua-only fetch, per-county lock rows, NOT FOUND skips).
- Updated with the approved rule: the mapdata "Alachua only even on the server" test
  (TL10) now refuses off the server and fetches on it; the nal-prior source test checks
  the shared gate instead of the absence of the word B2P_STATEWIDE.
- Full pytest: 9,241 passed, 21 skipped, 0 failed.

## Alachua identity check

`make run2` on today's code and lock, compared with run 13f1cc51 (made before the
change): 27 of 29 outputs identical; the other two are the run hash itself and
places_unit.json, which embeds the run hash. The run hash changes only because the
engine tree hash changed (manifest diff: tree_hash, run_hash, git_dirty, timings).
Every number is the same. Time 13.54 s against 13.32 s (noise; duration_s 12.37 against
12.14).

## Not done, moved

- zoning-rules: not unlocked. Its table, its ten Alachua jurisdiction keys and
  `baseline_build` are built on the Alachua zoning layer; other counties need the
  collector's zoning CSV and a converter. Moved to session C.
- Shock shares stay [0, 0, 1] per county file; pooling across counties is session B.
- PIN zips over 100 MB (likely the large counties) need the team lead's OK on the
  server before the cap is raised.

## FOR THE TEAM LEAD

1. Commit this session locally? (No push.)
2. On the server, PIN zips over 100 MB will be skipped until you approve a higher cap
   for the statewide run (TL10 part 1 is per file).

## NEXT

Session B: the pooled fit step (county to RPC to state shrinkage of alpha, ANOVA shock
shares, one shared shock sd across county files).

READY: unblocks S2B
