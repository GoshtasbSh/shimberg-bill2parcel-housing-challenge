# Session V20-repro: options.parquet bytes are the same for the same run hash

This report covers the lead's priority request of 2026-11-22. V23 found that `make reproduce` failed on the real livelocal-sb1730 2.x run because deterministic/0/livelocal-sb1730-2025/options.parquet had different bytes in two runs with the same run hash, in the causing_rules column only. Branch v3/V20-repro from main 16013f6. Real data is Alachua only, read from the scratch store worktrees/V20-scratch/data; outputs went to the session scratchpad. bill2parcel/data was not written.

## Root cause

- pipeline._parcel_rules makes one text per distinct pattern of changed fields. Two patterns that the same rules explain join to the same text. Example: one rule changes two fields, so "a changed", "b changed" and "both changed" all read "r1". The causing_rules dictionary then held one text several times.
- pipeline._rules_column already records the effect: a dictionary holding a value twice makes pyarrow write uninitialized bytes into the dictionary page, so the file bytes vary between runs. The old fix there removed only a repeated "".
- On sb1730 the decoded tables were equal (762,566 rows). Only the raw bytes differed. Thread order and chunking were not the cause: the table's causing_rules column is one array, and the 6 chunks on read are the reader's batches.
- pipeline._missing_column had the same risk. Zoning class bits without a NOT FOUND bit name no input, so two bit patterns can give one text. It is fixed the same way.

## What changed

- `_distinct_texts` keeps each text once, in first-seen order, and returns the remap from pattern to text. `_parcel_rules` and `_missing_column` use it.
- `_codes` returns the inverse codes unchanged when no text repeats. That case is the identity: no gather pass and the same codes as before, so the bytes do not change. Otherwise it returns remap[inverse].

## Tests (written first, red on the old code)

- engine/tests/test_v20_repro.py has 3 tests. Each causing_rules text appears once. The options column dictionary has no repeated value and the same bytes on 20 writes. Two missing-input patterns that name the same inputs share one text.
- All 3 failed on 16013f6's pipeline.py (the file was put back in place for the check) and pass now.
- test_livelocal_ops (the V19 golden), test_pipeline and test_reproduce: 111 passed, 1 skipped. Ruff and import_lint are clean.
- Golden fixtures did not move. Their rule texts never repeated, so their bytes were stable and are unchanged.

## Real Alachua proof (sb1730, 2.x)

Command, run twice per version with B2P_DATA_DIR, B2P_DATA_LOCK and B2P_FGIO_GDB at the scratch store: `b2p run simulate --counties 11 --scenarios livelocal-sb1730-2025 --draws 1024 --seed 42 --assumptions assumptions/fl-2026q3-v2.yaml --fitted 12001=f3349e13...`.

| code | run hash | options.parquet sha256 |
|---|---|---|
| old (pipeline.py of 16013f6, from the V20-numbers2 worktree) | 434a6000 (both runs) | 05bcf37d... and 2ded0918... (differ) |
| new (this branch) | 2170429a (both runs) | 34c8ab66... and 34c8ab66... (equal) |

- The decoded tables of the old and new runs are equal on every column (762,566 rows). So no value changed, only the bytes.
- `make reproduce RUN=<new run>`: "run 2170429a... matches (16 output hashes compared)", data.lock verified.
- The old run 434a6000, reproduced with the new code: 3 of 16 differ (options.parquet, places_unit.json, run_hash). That is expected: its file held the repeated dictionary, and the code sha is part of the run hash.

## Timings (NOT JUDGED; load 20 to 58, `uptime`)

- Whole run: old 20.2 s and 14.9 s, new 8.0 s and 9.1 s (load noise). The new code adds no write work.
- Microbench, 108,938 parcels and 762,566 missing rows, 3 interleaved rounds, median of 25:
  - _parcel_rules with repeats: old 6.0, 9.2, 7.1 ms; new 6.6, 8.7, 7.5 ms.
  - _parcel_rules without repeats: old 6.6, 11.0, 6.7 ms; new 7.5, 6.8, 8.1 ms.
  - _missing_column: old 22.5, 23.5, 22.4 ms; new 26.0, 25.9, 23.0 ms.
- These are within the round-to-round noise. np.unique over the rows dominates both versions, and the new code loops over a handful of patterns only. The judged before/after is the lead's make bench.

## FOR THE TEAM LEAD

- Any published run whose rules include one rule that changes two fields may have a file whose bytes were never stable. Rerunning it with this code gives stable bytes and a new run hash (the code sha changes). The decoded values are unchanged.
- graphify: 1 query (pipeline causing_rules, dictionary column, threads), used to find pipeline.py and run_deterministic. The cause was found by reading _parcel_rules and _rules_column.

## NEXT

- The full make test lint under worktrees/.fulltest.lock before merge.

READY: unblocks V20-repro-merge
