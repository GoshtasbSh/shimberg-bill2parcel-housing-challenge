# Session V03b report: gc pin flake on main CI

Session V03b wrote this report on 2026-11-07, at the project lead's request after main CI on 42cfe1e failed one gc test.
Caveman style, per the team lead's STATUS Decisions row "Caveman style". Branch v3/V03b-gc-pin from 42cfe1e; fix commit 606073e.

## CAUSE
- Failing test: `test_gc_never_drops_the_pin_of_a_run_that_keeps_publishing` (test_retention.py:688). CI run 42399479395 (ubuntu) reported 1 of 255 passes dropped a live run's pin.
- The test's child publishes without the generation lock (models older code). Only gc's re-list belt (`_relist`, review round 5 BUG-1) guards such a publisher.
- `_relist` looked only for new published run ids. Race:
  1. gc lists runs/ while the child renames `.tmp-N` to `N`; readdir misses it under both names (BUG-1).
  2. Before the re-list, the child starts `.tmp-(N+1)` (draft pins same generation) and removes `N`.
  3. Re-list sees no new run id, only a new `.tmp` folder: no problem raised, gc lists the generation for deletion.
- Real engine hole, not a test bug. Locked publishers (all current engine code: `start_run`, `publish_run`, `publish_once`) were never exposed: gc's exclusive generation lock keeps them out.
- Run name form not a factor: `_RUN_ID` matches 64-hex run hashes and old timestamp names alike; both take the same list and read path.

## FIX
- `engine/b2p/retention.py`: new `_holds_pin(name)`, true for a run id or a `.tmp-` folder not being swept (`.tmp-swept-`).
- First listing records those names; `_relist` fails closed on any new one ("run folder ... appeared while gc read ...; run gc again").
- Cost: one prefix check per runs-folder entry. No bench run: gc is not in `make bench`.

## TEST
- New `test_a_missed_run_that_moved_on_to_a_new_draft_fails_gc_closed`: deterministic, monkeypatched `_list_dir` drops the published run from the first listing, then removes it and writes a new `.tmp` draft pinning the same generation. Failed first (no problem, generation listed), passes after fix.
- All 52 retention tests pass, incl. `test_locked_publishers_never_lose_a_pin_under_gc` (clean passes > 0 still).

## RESIDUAL RISK
- Unlocked publishers only: the re-list itself can miss a rename too. Needs two readdir misses in a row in one gc pass; gc then fails open for that pass. Locked publishers have no such window.
- Flake not reproduced locally: 19 loops of the old test (4 s each, load 4.3) on macOS APFS all passed; APFS readdir order differs from CI ext4. No Linux run (Docker daemon off). Mechanism shown by the deterministic test.
- Under steady run starts in a runs folder outside the gc data folder's lock, gc may fail closed more often (retry). Fail closed is the safe side.

## CHECKS
- `make test lint` on 606073e: pytest 3977 passed, 1 skipped (365 s); vitest 354 passed, 9 skipped (re-run with make's Node 22; fresh worktree needed `pnpm -C app install --frozen-lockfile`); e2e 31 passed; ruff, ruff format, mypy, import/call lint, uv-lock digest, NOTICE, lint-hex ok.
- Commits local only, author GoshtasbSh, no trailers. Not pushed.

SKILLS USED: caveman.
READY: unblocks main CI
