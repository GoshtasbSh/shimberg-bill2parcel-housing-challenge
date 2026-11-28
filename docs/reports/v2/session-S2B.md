# Session S2B: the pooled fit step (Step 2, session B)

This report covers Step 2 session B, approved by the team lead on 2026-11-28 (plan:
`panel/run-2026-11-28-phaseS/PLAN-STEP2.md`, questions 2 and 3). It adds the pooled
fit of many counties for the statewide server: one shock sd, ANOVA shock shares, one
beta cap and county to RPC to state shrinkage of alpha. A one-county fit (Alachua on
this machine) gives the same file as before.

## Status

Built and tested with planted county files and synthetic panels. Nothing statewide
was fetched or fitted. The protocol was re-registered (pool_rule 1.0.0) and the
Alachua fitted file rebound (protocol_sha only), as approved.

## What was built

- `engine/b2p/fit_pool.py` (new), the server steps in order:
  1. `b2p fit write-fitted --county N` per county (stage 1, unchanged).
  2. `b2p fit pool --files <stage-1 files> --out pool.json`: one shock sd (the root
     of the units-weighted mean of each county's own variance), the state, RPC and
     county shock shares by nested ANOVA on fit-year log BPS units (method of
     moments; negative components set to 0), and one beta cap (the smallest county
     cap). Files with different fit years, draws or e to beta map are refused.
  3. `b2p fit write-fitted --county N --pool pool.json` per county (stage 2): alpha
     refitted at the shared shock sd and beta cap; the file carries the shares, the
     fit counties and the labels; the county's own sd is kept in notes.
  4. `b2p fit shrink --pool pool.json --files <stage-2 files>`: alpha shrunk county
     to RPC to state per draw, class and sweep beta, in alpha_draws and all three
     per-beta tables. Zero-history cells take the RPC value; unfit cells stay unfit;
     each shrunk file names its unshrunk file in notes.
- Each pooled file then has the same e to beta map, shock sd, shares and sweep betas,
  so `hazard_run.draws_for` accepts all counties in one run (test).
- Off this machine's rule: pool and shrink keep Alachua only unless B2P_STATEWIDE=1
  (A3), like every fetch and fit.
- `validation/protocol.yaml`: new `pool_rule` block (before beta_floor), read by
  `protocol.pool_rule()`. New registered sha 7a7a1398...; `passrule.APPROVED_SHA`
  and its test follow it. Alachua file 12001-f3349e13 rebound to 12001-a5826f0c
  (only protocol_sha differs).

## Flaw found and fixed while building

The sales between-variance (variance of the county values minus their mean sampling
variance) goes to 0 when even one county has little history (a large sampling
variance), and then every county, Miami-Dade included, would take the regional value.
A test caught it. The shrink weight is still the approved SAIPE form; the between
variance is now the precision-weighted DerSimonian-Laird moment, which equals the
sales value when the variances are equal (test). Written into pool_rule.

## Tests (written with the code)

- `test_fit_pool.py` (23): ANOVA recovers planted shares (0.4, 0.2, 0.4 within 0.06
  over 20 panels); county-only noise; one county or one year not identified; a county
  with a zero year left out; pooled sd; NB sampling variance; shrinkage (equal values
  stay, noisy county moves, precise county stays, SAIPE weight, zero history takes
  RPC, unfit stays, no history anywhere stays -inf, each draw shrunk on its own: chunk
  invariance); pool and shrink on 3 planted county files (valid files, small counties
  move more than Alachua); a one-county pool and shrink leave the file and its bytes
  unchanged; hazard_run's one-per-run check passes; CLI and the A3 gate.
- Updated: the protocol section lists (pool_rule), the approved sha test, the fit
  years test (file name glob).
- Full pytest: 9,274 passed, 21 skipped, 0 failed. make lint passes (after ruff format of the three new files).

## Alachua identity check

`make run2` (run 214c1785) against run 13f1cc51 (before Step 2): 26 of 27 outputs
identical; places_unit.json differs only in its run fields (identical without them).
The only input that differs is the fitted file name and sha (the rebind). Every
number is the same. Time: three fresh runs 12.42, 12.88 and 13.36 s (median 12.88 s)
against 12.14 s (13f1cc51) and 12.37 s (session A); no run-path code changed in this
session, so I read it as machine noise. Statewide cost of the new steps: shrink of 67
counties x 1,024 draws x 4 classes is 0.23 s per table and beta, about 3.5 s in all.

## Not done, moved

- The pool reads BPS gross units and buildings for the shares and the sampling
  variance, not BPS x s_exist (s_exist needs each county's parcels; the variance is
  a weight only).
- Stage 2 still measures each county's own shock sd (kept in notes); it costs a few
  alpha fits at beta 0 per county.

## FOR THE TEAM LEAD

Choices made inside the approved plan, to confirm or change:
1. Shares "shrunk" = positive-part moment estimate (negative components set to 0).
2. Shared beta cap = the smallest county cap.
3. Between variance by DerSimonian-Laird moments (the fix above).
4. Unfit alpha cells stay unfit (not given the RPC value); only zero-history cells
   take it.
5. Pooled 2-4 cell sampling variance uses the larger NB k of the two classes.
6. Commit this session locally? (No push.)

## NEXT

Session C: fee fallback (collector status column), fees_csv_to_yaml in the repo,
zoning and GTFS converters, NFIP/OIR per-parcel label.

READY: unblocks S2C
