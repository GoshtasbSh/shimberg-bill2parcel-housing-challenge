# Session S2E: statewide readiness check, zoning-map join (Step 2, session E)

This report covers the Step 2 readiness check the team lead asked for on 2026-11-28:
the code must be ready to run any Florida county, and Florida, as well as it runs
Alachua. No statewide run was planned or started. The check ran the whole fit and
validation chain on three clearly synthetic counties on this Mac (rule A3). It
found a blocker (other counties had no zoning of their own), which the team lead
chose to fix by option (a), the zoning-map join. Alachua results are unchanged.

## Status

Built and tested on the Mac with synthetic counties only. Nothing was fetched.
Committed locally; not pushed.

## What the check found and what was done

1. **Blocker: no county outside Alachua could be fitted (fixed).** Parcels outside
   Alachua's zoning layer took the class PROXY row, which has `approval_by_right`
   NOT FOUND for every class, so every option was a missing input and the fit
   stopped with an unclear error (`shock_sd must be finite and >= 0: nan`).
   Fixed by the zoning-map join (below).
2. **The collector's form has no `approval_by_right` field (fixed for collector
   tables).** Alachua cites it from the use table's "P" marks, which the collector
   records as `permitted_options` and `sf_detached_by_right`. For the collector's
   county tables only, by-right approval is derived true from those fields (never
   false), and the single-family permission is derived from the full by-right list.
   Applying the same rule to Alachua would change one district (Gainesville U1), so
   Alachua is untouched (question E1).
3. **Unclear crashes replaced by clear refusals.** A county with no live atom, or
   whose own shock sd cannot be measured at stage 1, is refused with the reason.
4. **e0 diagnostic division by zero (fixed).** With no treated floor-area stock
   and no units, e is reported undefined with the reason.
5. **Empty refusal reason (fixed).** With `not_found_as_missing_input` false, a
   NOT FOUND single-family permission now says so.
6. **A class with no BPS buildings refused the county (fixed).** The s_exist share
   of a class with no buildings in a year is 0 / 0; it counts 0 buildings exactly
   and is no longer refused. A NaN share where BPS counts buildings is still
   refused.
7. **Validation folds could not refit a held-out county (fixed; Session D gap).**
   `fit_write.build` refused any pool that did not hold the county, so no
   leave-county-out or leave-region-out refit could run. New `build(...,
   held_out=True)`: the held-out county takes the fold pool's shock sd, shares and
   beta cap, and its file says so (label and `held_out_of_pool` note).
   `fit_pool.shrink_files(..., held_out=...)` passes Session D's training-county
   mask, so only training counties estimate the RPC and state cells.

## The zoning-map join (option a)

- **Fetch, `layers/zoning-verified/fetch.py`, statewide server only (A3).** For
  each jurisdiction of a county's zoning-rules table
  (`layers/zoning-rules/counties/<fips>.yaml`, made by `tools/zoning_csv.py`), it
  pages the map the collector cited. The district-code field is the one layer field
  the collector's note names, and a note naming none or two is refused. Each polygon
  gets zone code = jurisdiction key + district code. A map that cannot be read is
  skipped with its reason, and a map code with no rules district gets no class
  (zoning-proxy). Off the server every request behaves as before.
- **Class of a collector district (`district_class`).** By the rules in
  `classes.yaml`:
  1. The most intensive class among the options its cited `permitted_options`
     names, by each option's BPS structure class (townhouse = 1-unit, as BPS
     counts it).
  2. Else single_family where `sf_detached_by_right` is cited true.
  3. Else the district name, for agriculture, commercial or industrial only
     (rule 5).
  4. Else other.

  Confidence is always NULL, with the reason (question E2).
- **Parcel join, `b2p.parcels`.** Each county reads its own class table: Alachua
  `classes.yaml`, any other county its zoning-rules table.
- **Baseline, `b2p.baseline_build`.** Adds the other counties' jurisdictions:
  - A name ending "(unincorporated)" is the county's unincorporated area.
  - A municipality is matched by name to one Census place (place names are unique
    statewide, 411 places; the layer is already on disk). An unmatched one is left
    out with the reason.

  Rows follow Alachua's pick rule. Every other collector district gets its own code
  row, because the collector read every district. The class PROXY stays Alachua's.
  With no county tables (this Mac) the output is byte-identical to the old code's.

## End-to-end test (synthetic, `test_statewide_readiness_chain.py`)

`synth_chain.py` sets up three counties:
- **12001:** Alachua's real rules and synthetic polygons.
- **12007 (Bradford):** a 40-parcel copy with a collector table and map. Its RSF-1
  and RMF-12 districts carry every field of the collector's form.
- **12003 (Baker):** single-family permits only.

The default switches run. Results:

- The baseline holds the collector counties' jurisdictions and districts.
- In 12007, apartments are not allowed on RSF-1 lots, with the cited section, and
  are eligible on RMF-12 lots. 78 live atoms.
- Stage 1 fits 12001 and 12007. 12003 is refused: `nb_k is NOT FOUND for class
  2-units, 3-4 units, 5+ units` (question E3).
- The pool, stage 2 and shrink run. The 2.x run of 12001 and 12007 completes (80
  parcels in the funnel). The 2018 rolling backtest runs for both.
- Leave-county-out folds refit each held-out county under the other's pool, then
  backtest and score it (8 cells, Kupiec test).
- The chain takes 34 s.

Synthetic BEBR has no bulletin layout, so the rolling ceiling falls back to the
store's ceiling, as noted in the test. The real bulletin has the layout.

## Tests (written with the code)

- New: `test_zoning_join_counties.py` (19) and `test_statewide_readiness_chain.py`
  (6).
  - Class rule; map field; county rows with a skipped map; partition write.
  - The off-server refusal.
  - Jurisdictions and the place match; derived approval and the single-family
    permission.
  - Alachua's U1 never derived; own code rows.
  - The baseline with another county keeps Alachua's rows and PROXY.
  - A parcel takes its own district's row.
  - The empty-reason fix.
- Full pytest: 9,344 passed, 21 skipped (23 min 28 s, under the full-test lock).
  `make lint` clean.

## Alachua identity check

`make run2` (run b79c60ff) against run fc584738 (session D): 26 of 27 outputs
identical. `places_unit.json` differs only in `run_hash` (the code changed). Every
number is the same. The baseline builder gives byte-identical Alachua output to the
old code (YAML and JSON compared).

## FOR THE TEAM LEAD (also in QUESTIONS.md, E1 to E7)

1. **E1.** Collector tables derive by-right approval and the single-family
   permission from the cited use-table fields. Confirm? Apply the same rule to
   Alachua (it changes 0103 U1)?
2. **E2.** The class rule for collector districts (BPS class of permitted options,
   then the name rule, confidence NULL). Confirm or change.
3. **E3 (statewide blocker for small counties).** A class with no BPS buildings in
   the fit years has no NB dispersion, so the county is refused at stage 1 (12003).
   Many rural counties have years without multifamily permits. Two options:
   - (a) pool that class's nb_k and rho_y from the counties that have it (a new
     pool_rule version);
   - (b) a labelled Poisson 0 for a class with no target.
4. **E4.** A county with a zero-target fit year cannot measure its own shock sd,
   so stage 1 refuses it and it cannot enter the pool. Two options:
   - (a) stage 1 at sd 0, with the pool skipping its sd (pooled_sd already skips a
     NaN);
   - (b) leave the county out.
5. **E5.** Where the collector gives height in feet only, stories are NOT FOUND, so
   height-reading options are missing inputs. Two options:
   - (a) apply Alachua's labelled 10 ft per story estimate statewide;
   - (b) keep it NOT FOUND.
6. **E6.** `max_units_by_right` is optional on the collector's form. Without it, a
   multifamily option is a missing input, as in Alachua's unresearched districts.
   Ask the collector to record it?
7. **E7 (found in passing).** Rebuilt on today's parcel data, Alachua's baseline
   would change one pick (City of Alachua commercial, CI to CP), and parcel counts
   change from the newer parcel vintage. The committed file is unchanged. Regenerate
   it in a later session with an identity review?

## NEXT

The code path for any county is in place and tested on synthetic counties. What is
left before the statewide server run:
- the team lead's answers to E3 and E4 (they decide whether small counties fit);
- the collector's county tables and map rows;
- the server fetch of the zoning maps.

No statewide run is planned.

READY: unblocks the team lead's E1 to E7 decisions
