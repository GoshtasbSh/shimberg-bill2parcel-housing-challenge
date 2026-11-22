# Session V20-check: model check of the demand ceiling and the ADU benchmark

This report covers the lead's model check of 2026-11-22 and the four fixes it led to. Branch v3/V20-check from main 5f36a99 (engine identical to e63a0f8). Real data is Alachua only, read from the scratch store worktrees/V20-scratch/data (the same data generation 208313ab as bill2parcel/data, which was not written).

## What was found

1. 2.x beta sweep of run 7b5b4f43: missing-middle and transit bill minus today had median 0 at every beta above 0. The cap arithmetic was right: each side is capped per draw, then differenced, and the bill is never below today in any of the 1,024 draws. The zero came from today itself hitting the ceiling in 60% to 64% of draws, because the five-year ceiling (5 x 1,389.2 = 6,946.1) sat below every observed five-year BPS total of the county (8,266 for 2015-2019 up to 11,648 for 2021-2025). D-1.14 says the ceiling is never below observed permits; no code applied that floor, although two comments said it did.
2. 1.x adu-benchmark median of -6.4 homes (run c095e093, diff below 0 in 92.8% of draws): neither the ceiling nor option substitution (only 2 parcels switched). The benchmark lifted the recorded ADU size caps, so the pro forma priced the ADU at 600 sq ft with an unchanged value: 425 parcels lost ADU feasibility (net cost +$54,300 each), 16 gained it.

## What changed (one commit each)

- 29fb1a7 fix 1, ceiling floor (new module engine/b2p/ceiling.py): annual ceiling = max(BEBR identity, observed BPS permits of the L full years before the origin / L). L is read from the BEBR columns (est_YYYY to the first medium_YYYY), never hard-coded; the forward origin is the year after the county's latest permit year in the store; a backtest passes its origin t and reads years <= t - 1 only. A missing year in the window or no projection columns applies no floor and says why (NOT FOUND). runs.read_ceilings returns the floored value, so the 2.x path (hazard_run five-year limit) and the 1.x path (simulate.py yearly cap) both use it, and the manifest's ceilings input (the D-1.38 vintage input) hashes it. run.log carries one line per county with the binding side, the window and the totals. The two misleading comments (hazard_run._limits, methods.bebr_identity) now say where the floor is. The tests that stopped a run at the ceiling stage now patch runs.ceiling_bases (the stage the run calls).
- 354907b fix 2, ADU size cap (lead decision option (a) and reading (1)): a cap is a maximum. The scenario keeps today's cap in a new field adu_size_cap_today_sqft that no bill lifts; envelope.adu_size and the pro forma price the ADU at min(unit_sqft_adu, the side's cap, today's cap), the best allowed size while value is not size-scaled. adu_min_size_sqft is a floor on the cap (the field spec already said so): a bill cap below it rises to it, and adu_fits tests the priced size, never 600. Today's outputs are byte-identical (1.x today.parquet compared; the V19 golden fixture changed only by the new field's hashes and the adu-benchmark bill cap, every pro forma hash equal). The rules file is unchanged: its field adu_min_size_sqft already carries the cap-floor meaning.
- d6ae1b2 fix 3, D-1.14 terms: the ceiling is multiplied by (1 - GQ share) / (1 - v) when the sources are in the store; v from ACS B25002/B25004 columns of any store view. Neither source is in the Alachua store (rents-acs holds B25031/B25111 only; no group quarters layer), so both terms are 1 with a NOT FOUND stamp in the basis and run.log. No download.
- 2a4bd38 fix 4, D-3.5 binding: ceiling_binds_share counts a draw when the ceiling caps the bill group or the scenario's today group (its own, else the shared one). Tested.

## Before and after (real Alachua, seed 42; builder timings with load average 22 to 88, not judged)

| run | scenario | before | after |
|---|---|---|---|
| 1.x (1,000 draws) | adu-benchmark | -6.4 (-15.4 to -0.9) | 4.8 (2.2 to 7.5) |
| 1.x | fees / missing-middle / parking / transit | 1.8 / 0.2 / 3.6 / 0.0 | unchanged |
| 2.x headline beta 0 (1,024 draws) | missing-middle | 246.2 (0 to 2,663.5) | 4,345.7 (808.8 to 6,381.0), demand-limited, binds 80.9% |
| 2.x | transit | 246.2 (0 to 2,223.7) | 3,432.4 (792.5 to 5,087.7), demand-limited, binds 58.3% |
| 2.x | adu / fees / parking | 0 / 0 / 0 | 0 / 0 / 0, binds 6.7% (not demand-limited) |
| 2.x sweep beta 0.0205 to 0.0820 | missing-middle | 0 | 3,697.8 down to 3,352.2 (p90 6,356 to 6,476) |
| 2.x sweep | transit | 0 | 2,833.7 down to 2,484.5 (p90 4,959 to 4,814) |
| 2.x sweep | fees | 30.4 up to 60.8 | 129.2 up to 291.5 |
| 2.x sweep | parking | 0 | 19.4 up to 48.7 |
| 2.x ADU line (D-1.41) | adu-benchmark bill minus today | 2.674 (1.934 to 3.412) | 2.695 (1.949 to 3.438) |

Runs: before 1.x worktrees/V20-scratch/runs-1x/c095e093..., after worktrees/V20-scratch/runs-1x-tip; before 2.x worktrees/V21-scratch/stale-run/7b5b4f43... (main e63a0f8), after worktrees/V20-scratch/runs-2x-tip/d778c046... with its sweep. Builder timings, not judged: 1.x 10.9 s before, 10.2 s after; 2.x 28.4 s before (V21's run), 34.0 s after (load 22 to 28).

Alachua ceiling now: 2,329.6 units per year, binding side observed (BPS 2021-2025 11,648 over L = 5; BEBR identity 1,389.2).

## Does the fit use either?

No refit is needed. The fit, the protocol and the fitted file f3349e13 never read the demand ceiling (fit.py, fit_write.py, fit_inputs.py, fit_year.py, smooth.py, e0_area.py and backtest.py have no ceiling read). The class alphas are fitted on BPS classes only; ADUs are a separate line (hazard.Adu, alpha_adu, D-1.41), and today's ADU pricing is byte-identical, so alpha_adu (fitted at run time on today's lots) is unchanged too.

## TEAM LEAD REVIEW
| value | file:key | source | official / estimate / fitted | what changes if edited |
|---|---|---|---|---|
| ceiling floor = observed BPS permits of the L full years before the origin | engine/b2p/ceiling.py bases | D-1.14 ("never below observed permits"), lead decision 2026-11-22 (the spec); Census BPS county permits in the store | official counts, estimate rule | the five-year ceiling; Alachua 2,329.6 per year instead of 1,389.2 |
| L = BEBR projection step, est_2025 to medium_2030 = 5 | layers/bebr-projections columns | BEBR Bulletin 203 (Feb 2026) p.3 | official | the window length and the floor per year |
| forward origin = latest permit year in the store + 1 (2026) | engine/b2p/ceiling.py _basis | estimate: the run has no origin field; the data vintage sets it | estimate | the window (2021-2025 for Alachua) |
| vacancy term (1 - v) = 1 | engine/b2p/ceiling.py NO_VACANCY | NOT FOUND: ACS B25002/B25004 not in the store (07-team-notes N4 names them) | NOT FOUND | the ceiling rises by 1 / (1 - v) once the layer has them; open row |
| group quarters term (1 - GQ share) = 1 | engine/b2p/ceiling.py NO_GQ | NOT FOUND: no cited group quarters source in the store | NOT FOUND | the ceiling falls by the GQ share once a source exists; open row |
| "ADUs of at least 600 square feet are allowed" = a floor on the cap, not a forced size | engine/b2p/scenario.py _cap_floor; envelope.adu_fits | competition handbook, Benchmark Policy Scenarios 1 (quoted in rules/adu-benchmark.yaml; page not numbered in the HTML handbook); lead decision 2026-11-22 option (1) | official quote, reading by the lead | the adu-benchmark bill side; 1.x adu median 4.8 instead of -6.4 |
| ADU priced at the best allowed size = today's size while value is not size-scaled | engine/b2p/envelope.py ADU_SIZE_CAPS; proforma.py | lead decision 2026-11-22 option (a) | estimate (design choice) | the ADU residual on lifted-cap parcels |
| ADU value scaled with size (option b) | none yet | no cited source | open row | would let a larger ADU earn more rent; not built |
| ceiling_binds_share counts today OR bill | engine/b2p/aggregate.py demand_fields | D-3.5 | design rule | the demand-limited flag where only today binds |

## Tests

Targeted only (no full make test lint; the full-test lock was not taken): test_v20_ceiling_floor (10), test_v20_adu_cap_floor (5, one a hypothesis property: relaxing any ADU limit never lowers eligibility or residual), test_v20_adu_cap_lift (1), test_v21_demand_limited (13), and test_runs, test_v21_run_v2, test_v21_checkpoint, test_v23_reproduce_atoms, test_simulate, test_pipeline, test_reuse, test_reuse_fingerprint, test_envelope, test_proforma, test_scenario, test_baseline_jurisdiction, test_rdev, test_v21_adu, test_v21_rdev, test_hazard, test_adu_rate, test_states, test_livelocal_ops, test_aggregate, test_v21_newplat, test_figure_run: all pass. Ruff clean on every touched file.

## FOR THE TEAM LEAD

- Headlines change a lot: missing-middle and transit go from about 246 homes to 4,346 and 3,432 at beta 0, and both stay demand-limited (the bill side binds in 81% and 58% of draws). The cannot_say line already explains a demand-limited row.
- Two NOT FOUND terms (vacancy, group quarters) are 1 until their sources are added; adding ACS B25002/B25004 is a layer change and needs your OK.
- The sensitivities D-1.14 lists (v with and without B25004_003/_005, B25004_008, the old v) are not built.

## NEXT

- Checker on v3/V20-check at 2a4bd38 plus this report's commit.
- The full make test lint under worktrees/.fulltest.lock before merge.
- Headlines stay held until this merges.

READY: unblocks V20-check-checker
