# Session V20-complete: worklist rows 26, 32 and 19 (stopped at the scope freeze)

This report covers the lead's V20 queue of 2026-11-23 from COMPLETENESS-WORKLIST.md, up to the team lead's scope freeze (option A) of the same day. Three rows are done, each test first with its own commit; the rest of the queue is NOT DONE by decision. Branch v3/V20-complete from main cc81af38, with main af5f187f merged in.

## Table: rows done

| row | what changed | proof |
|---|---|---|
| 26 (D-1.34) | `b2p publish` (run_payload) refuses a real run whose manifest records `git_dirty: true`, naming the run and asking for a commit; a clean run and an unknown one (no git, or a run made before V21 WP2) still publish; allow_synthetic does not let a dirty real run through. RISK-REGISTER R10 set to mitigated with the test named. Commits 4d7cda36, 1dfd21de | engine/tests/test_v20_dirty_publish.py (5: refusal, clean and unknown controls, allow_synthetic, CLI exit 1 with the message); mutant (check off) fails 3 |
| 32 (D-2.1) | DOR_UC 093 (subsurface rights) and 098 (centrally assessed) are excluded from the parcels view (stored view and per-county read, one template); `parcels_view.universe_log` counts per county the polygons, the NAL parcels (the view's own one-row pick), the joined parcels, the polygons without NAL and the NAL parcels without a polygon by DOR_UC, and the excluded rows; every simulation run writes it as `parcel_universe.json` (sha in the manifest, fingerprinted), on the run's own store connection; reproduce from atoms remakes it; it is optional for runs made before. Commit 7c9d4328 | engine/tests/test_v20_parcel_universe.py (3, on the sample with a planted 093 polygon row, a 098 orphan and a 000 orphan); mutant (exclusion off) fails the view test |
| 19 (D-1.32) | the run folds rule patterns to at most PATTERN_CAP (2) per scenario on the merged hazard atoms (`_hazard_setup`, so the run, its beta sweep and a reproduce read the same atoms); `fold_once` leaves atom tables that already hold "other" as they are (refusing more than the cap). Two latent losses in `fold_patterns`, which had never run, fixed with it: it dropped the developer parking terms (rdev, V21 WP2) and the transit part of the row key (V23); it now also keeps the split cost terms (V23 B9) as grouping keys. Commits ac207b81, d620fd96 | engine/tests/test_v20_fold.py (5): split terms kept, fold once, a run with the cap at 0 folds every named pattern into "other" with state.json, counties.json and the per-draw table byte-equal to the unfolded run, the folded run reproduces from its atoms, rdev and transit kept (each with a mutant that fails) |

## Numbers and hashes

- No headline number moves. Row 19: a folded run's state, county and per-draw bytes equal the unfolded run's (test). Row 32: on the real Alachua store (read-only query) the 405 rows coded 093 (393) or 098 (12) are all NAL rows without a polygon, so none was in the parcels view; the exclusion removes no parcel there.
- run_hash changes for every run made with this code, because the engine tree hash covers every engine file (ARCH-4); the numbers do not.
- New outputs: `parcel_universe.json` in every simulation run's folder and manifest. Row 19: on a run with more than 2 rule patterns in a scenario, the atom tables and the replay file now hold an "other" row (the design's fold); the sample and the reproduce tests show the totals unchanged.

## Tests

- New: test_v20_dirty_publish.py (5), test_v20_parcel_universe.py (3), test_v20_fold.py (5).
- Changed: test_reuse.py::test_a_store_without_a_stamp_reads_on_fresh_connections now expects 5 store opens, not 4: without a stamp every store read opens its own connection (its design), and the universe log is one more read. With a stamp the run still opens the store once (test_simulation_opens_the_store_once unchanged and green).
- Neighbours: publish suites 161 passed; row 32 suites (atoms, reuse, runs, store, sweep, atom store, places, reproduce from atoms, variants, parcel chunks, publish run, make reproduce, livestore) 312 passed, 2 skipped; row 19 suites (fold, atoms, chunks, fit_write, levers, hazard_run, perf, run v2, sweep, atom store, cell sums, livestore, places, reproduce from atoms, run places, methods, variant, sensitivity, sensitivity job, density sensitivity, parcel universe) 417 passed, 3 skipped; after the merge of main 84 passed; after the last row 19 fix 131 passed.
- ruff check and format on the repo, mypy engine api and import_lint are clean.

## NOT DONE

- Scope freeze (team lead, option A, 2026-11-23): rows 5 (A1-1 / A2-8), 6 (D-3.16), 21 (D-1.22), 24 (D-1.6), 27 (D-1.11), 35 (D-4.8), 45 (D-1.20) are not started. Rows 22, 25, 37 and 44 moved to V34.
- Row 32: the deterministic run path (pipeline.run_deterministic) does not write parcel_universe.json; only simulation runs do. A layer-variant run's log counts the store as it is, not its layer set.
- Row 32: the real-Alachua id count (107,934 merged vs the design's 108,938 REST features) named in the worklist row was not recorded here.
- Row 19: binding gate, margin waterfall, distance-to-feasible, interaction term and rank-flip probability (the rest of the worklist row) are not built; only the fold is.

## FOR THE TEAM LEAD

- One existing test's pinned count changed (test_reuse, 4 to 5 opens without a stamp), for the reason above.
- graphify: 1 query ("git_dirty dirty tree run refuse publish"), used to find the run and publish entry points; the rest by exact grep. graphify update . run after the last commit.

## NEXT

- The full make test lint under worktrees/.fulltest.lock before merge.

READY: unblocks V20-complete-merge
