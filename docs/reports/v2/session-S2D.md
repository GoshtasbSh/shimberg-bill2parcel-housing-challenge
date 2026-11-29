# Session S2D: spatial validation folds, residual Moran's I, MASE and coverage test (Step 2, session D)

This report covers Step 2 session D, approved by the team lead on 2026-11-28 (plan:
`panel/run-2026-11-28-phaseS/PLAN-STEP2.md`). It adds the validation code of
06-DESIGN D-1.9 for the statewide server: leave-county-out and leave-region-out
folds, residual Moran's I with Holm, MASE in the rolling backtest and the binomial
coverage test, all registered in `validation/protocol.yaml` (validation_rule 1.0.0).
Alachua results are unchanged.

## Status

Built and tested on the Mac with synthetic backtests of the 67 counties and the
committed state map. Nothing was fetched or run on real data beyond the Alachua
identity check. Committed locally under the approved plan; not pushed.

## What was built

- **Folds, `engine/b2p/folds.py`.** `plan(kind, counties, regions, parcels)` makes
  one fold per county (leave-county-out, for the shared keys of the pool step: shock
  sd, shares, beta cap) or one per regional planning council (leave-region-out, for
  the tuned keys: the alpha shrinkage). Each fold holds its held-out and training
  counties and its parcel share. `check_cover` refuses folds that do not hold out
  every county exactly once. `pool_folds` runs `b2p.fit_pool.pool` on each fold's
  training files; `run_folds(folds, refit)` refits and backtests each fold, then
  `score` scores the held-out counties. New command `b2p fit folds --kind
  county|region --parcels <json> --out <plan>` (Alachua alone off the server: no
  fold, rule A3).
- **Held-out shrinkage, `b2p.fit_pool.shrink_cells(..., fit=mask)`.** Only the
  training counties estimate the RPC and state cells and both between variances; a
  held-out county is shrunk toward them with its own value. A held-out RPC takes the
  state cell. Without the mask the arrays are the same objects as before, so the
  pooled fit is unchanged (test: identical arrays).
- **Residual Moran's I, `engine/b2p/moran.py`.** Queen weights from the committed
  map `app/src/map/geo/fl.topo.json` (Census cb_2025 500k, shared arcs; neighbours
  share at least one quantised vertex), row-standardised; kNN-4 on county centroids
  as the check. Moran's I with 9,999 permutations, pseudo p (M + 1) / (R + 1),
  alternative greater. Holm step-down across the 4 classes x 2 blocks family. The
  residual per county, class and block is the mean normal score of the backtest
  PITs. All 67 counties have queen neighbours (symmetric).
- **MASE in `b2p.rolling`.** Each scored cell now carries the predictive median
  buildings and its MASE-scaled error. The scale is the mean absolute one-year
  change of the 5 BPS years before the origin; a constant window has no scale and
  is not counted. The run gets a `mase` block per class and pooled. Nothing else
  in the rolling output changed; the PIT draws are the same.
- **Binomial coverage, `b2p.analyses.binomial_coverage`.** Kupiec's
  proportion-of-failures LR against 80% coverage (chi-square 1 df), with the exact
  two-sided binomial p as a check. Registered as `binomial_coverage@1.0.0`;
  `residual_moran@1.0.0` registered too.
- **`tools/v20_rolling.py --county`** for a fold's held-out county (server only).
- **Protocol.** `validation_rule` 1.0.0 added; protocol re-registered (sha
  481e67de...), `passrule.APPROVED_SHA` follows; the Alachua fitted file was
  rebound (only protocol_sha changed): `validation/fitted/12001-8808ff0c....json`.

## Sources

Opened and quoted 2026-11-28 (rows in `b2p.methods.CITATIONS`):

| Row | Source | What it gives |
|---|---|---|
| S2D-kupiec | Kupiec (1995), FEDS 95-24, printed p.19 eq. (6), FRASER copy | the proportion-of-failures LR, chi-square 1 df |
| S2D-moran | PySAL esda.Moran docs and source; esda significance.py; R spdep moran.mc source | I = n / S0 x z'Wz / z'z; pseudo p (M + 1) / (R + 1) |
| S2D-weights | libpysal API; spdep poly2nb, nb2listw, knearneigh | queen = one shared vertex; style W = row-standardised; kNN |
| S2D-holm | R stats p.adjust docs (cites Holm 1979) and its source | Holm adjusted p = min(1, cummax((n + 1 - i) p_(i))) |

Not opened, so not cited: Moran (1950), Holm (1979) and Christoffersen (1998).
The Christoffersen unconditional-coverage test was seen only in a secondary source
(Lopez 1998).

## Design choices (labelled, in the protocol)

- The residual is the mean normal score of the PITs, so counties of any size
  compare. The test is one-sided (clustered misfit). The family alpha is 0.05.
  A test needs 3 or more counties with a neighbour.
- The queen family decides. kNN-4 is reported as a check.
- The binomial test treats cells as independent; cells of one origin are not.
  So it is a diagnostic, never the gate. The registered pass rule is unchanged.

## Tests (written with the code)

- New: `test_moran.py` (9) and `test_validation_folds.py` (13).
  - The 67 counties map with queen neighbours both ways. Alachua's 7 and Monroe's 2 neighbours are checked.
  - The permutation mean and variance agree with the closed-form randomisation moments (40,000 permutations, 3%).
  - Holm is checked against the step-down rule worked by hand.
  - A planted lattice gradient is found (p <= 0.001). Noise is flagged in 2 to 20 of 200 seeds.
  - Leave-county-out gives 67 folds and leave-region-out 10, and both cover every county once.
  - A held-out county never moves the others, and a held-out region takes the state prior.
  - Kupiec LR is checked against a hand calculation.
  - The fold score finds a planted north-south miscalibration in all 8 tests (queen and kNN). It finds none on calibrated noise.
  - The CLI writes a plan on the server only.
- Updated: test_analyses (registry), test_v20_rolling (MASE block, tool county gate),
  section lists and the approved sha.
- Full pytest: 9,320 passed, 21 skipped (17 min 2 s). `make lint` clean. The first
  full run had 2 failures from this session (a private-name import, a registry test
  that listed three analyses), both fixed before this run.

## Alachua identity check

`make run2` (run fc584738) against run 2b717fcc (session C): 26 of 27 outputs
identical. `places_unit.json` differs only in its run fields, and the output
fingerprint differs only there. The one input that differs is the fitted file,
whose rebind changed only protocol_sha. Every number is the same. The run took
14.7 s at load average 9 (session B 12.4 s quiet; session C 19.6 to 24.3 s at
load 19). The quiet-machine re-measure is still owed (QUESTIONS.md C4).

## Speed

Scoring 67 counties, 16 Moran tests at 9,999 permutations: 0.6 s. The rolling cell
adds one median lookup on its cdf. The pooled fit is unchanged (the mask is off).

## Not done, moved

- The fold refits themselves run on the statewide server. They need 67 stage-1
  fits plus one pool, stage-2 and backtest per fold.
- The queen weights use the Census 500k cartographic file, which is clipped to the
  shoreline. Two counties that meet only across water are not neighbours.
  - Checking against the Census county adjacency file needs a small download (team lead question).
- The binomial test does not replace the registered pass-rule band. That would change the
  registered gate, which is the team lead's decision.

## FOR THE TEAM LEAD

1. Residual definition (mean PIT normal score), one-sided test, alpha 0.05, queen
   decides with kNN-4 as a check: confirm or change.
2. Download the Census county adjacency file (a few hundred KB) to cross-check the
   queen weights?
3. Should the Kupiec test replace the pass rule's coverage band (A1 row 10)? This
   changes the registered gate.

## NEXT

Goal (team lead 2026-11-28): the code is ready to run any Florida county, and
Florida, as well as it runs Alachua. No statewide run is planned or started. Next is
a readiness check on this Mac with Alachua and synthetic counties only.

READY: unblocks the readiness check
