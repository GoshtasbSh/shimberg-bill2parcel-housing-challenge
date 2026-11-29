# Session S2C: fee fallback, the collector converters and the insurance label (Step 2, session C)

This report covers Step 2 session C, approved by the team lead on 2026-11-28 (plan:
`panel/run-2026-11-28-phaseS/PLAN-STEP2.md`, questions 4 and 5). It adds the D-1.20
fee fallback, moves the fee converter into the repo, adds zoning and transit
converters for the data collector's tables, and names each county's missing
insurance part. Alachua results are unchanged.

## Status

Built and tested on the Mac with Alachua data and synthetic other-county tables.
Nothing was fetched. Committed locally under the approved plan; not pushed.

## What was built

- **Fee fallback (D-1.20, question 4 (b)), `engine/b2p/fees.py`.** A `not_found` fee
  part takes the state same-purpose median of the found rows of the state layer, per
  dwelling unit at the option's unit size, labelled `estimate` with "presence
  unknown"; its p10 and p90 are kept per parcel (`estimate_low`, `estimate_high`) for
  the Sobol range. It needs found rows from at least two counties (a design choice,
  `estimate`): with Alachua rows only, every not_found part stays missing, as before.
  Water and sewer charges never take it. The pro forma adds it to the fee; the part
  still counts as incomplete. The run reads the fee layer once (the state rows) and
  filters its own counties from them.
- **`tools/fees_csv.py`** (moved from data-collection-kit/fees_csv_to_yaml.py): CSV to
  fees.yaml and back, checked with the layer's validator; a refused file is removed.
  The committed 66 groups round trip unchanged, and the collector's 66-row template
  converts to exactly the committed groups.
- **`tools/zoning_csv.py`** and the zoning-rules layer: the collector's zoning rows
  of one county become `layers/zoning-rules/counties/<fips>.yaml` (keys
  `<fips>:NN`, the MAP rows as zoning maps, a district's zone code its district code,
  a rule she did not record NOT FOUND with that reason, V11a's rule that a value
  without its section, URL or date is NOT FOUND). Run on the 1,181 Alachua rows it
  reproduces all 1,169 fields rules.yaml took from them. The layer writes other
  counties' partitions on the statewide server only; a county without a table is
  skipped. Alachua keeps its curated rules.yaml; its 2,076 rows are identical.
- **`tools/gtfs_csv.py`** and the GTFS register: the collector's transit rows of one
  county become `layers/transit-gtfs/counties/<fips>.yaml`, merged into the default
  register. The licence class is `classify_licence` of her quoted text, never her
  column; bus headway is allowed only when she says yes and that class allows
  derived use. On the server the transit fetch takes another county's licensed feeds
  from the register; off it, Alachua only (A3).
- **Insurance label (V14b follow-up).** run.json's insurance block gets `not_found`:
  per county, each wired source it lacks (an NFIP group, the OIR row) and that those
  options are not computed. Added only when a county has one, so Alachua's block is
  the same. Those parcels were already not computed and null (V20-overlap).

## Tests (written with the code)

- New: `test_fee_fallback.py` (5), `test_fees_csv.py` (4), `test_zoning_csv.py` (5),
  `test_gtfs_csv.py` (4), `test_insurance_not_found.py` (4).
- Updated with the approved rule (A3): the zoning-rules and transit refusal tests now
  expect "Alachua only" off the server and the old message on it.
- Full pytest: 9,296 passed, 21 skipped (18 min 34 s). `make lint` clean (after a
  mypy type fix in `tools/fees_csv.py`, its 4 tests rerun).

## Alachua identity check

`make run2` (run 2b717fcc) against run 214c1785 (session B): 26 of 27 outputs
identical, places_unit.json differs only in its run fields, no input differs. Every
number is the same.

Time: these runs took 19.6 to 24.3 s against 12.4 s for session B. Other projects'
Python jobs had the load average at 19 during them (ps: two landinv runs, suggestd),
so the numbers are not comparable. The work added to the run path, measured alone
under that load: the state fee read about 33 ms (the per-run read is still one
query) and the fallback for 7 options 1.1 ms. **The full-run time needs a re-measure
on a quiet machine before this counts as done.**

## Not done, moved

- **Zoning for other counties does not reach their parcels yet.** A county's rules
  join parcels through its zoning map layer (Alachua: zoning-verified). Other counties
  have only the collector's map URLs (MAP rows); fetching those layers and joining
  parcels to district codes is new work. Until then their parcels keep the
  zoning-proxy fallback (PROXY, as today). This needs a session and the team lead's
  OK for the map downloads.
- **The fee fallback is not swept yet.** Its p10 to p90 range and the presence gate
  are not Sobol inputs: adding a draw axis changes every draw of every run, so it
  waits for the team lead's OK. The point value (the median) is used.
- The GTFS county box (`gtfs_licences.COUNTY_BOX`, for lock-only stop counts) has
  Alachua only.

## FOR THE TEAM LEAD

1. The two-county minimum for a state median: confirm or name another.
2. A session for the other counties' zoning maps (download and join)?
3. Fee fallback range and presence gate as Sobol inputs (changes every run's draws)?
4. Commit this session locally? (No push.)

## NEXT

Session D: leave-one-county-out and leave-one-region-out, Moran's I (queen, 9,999
permutations, kNN-4, Holm), MASE in rolling, binomial coverage.

READY: unblocks S2D
