# Session V20-implint: the two import_lint failures on main

This report covers the lead's request of 2026-11-23. It fixes the two tools/import_lint.py failures that came with the V28b merge, so `make lint` exits 0, with no behaviour change. Branch v3/V20-implint from main cedda57c.

## Table: the two failures

| failure | fix | proof |
|---|---|---|
| api/b2p_api/parcels.py:89 imports the private names `_STATE` and `_results` from b2p_api.runs | runs.py gets the public `read_state(folder)`, which is `_results(folder, "state.json", _STATE)` (cached; 409 run_unreadable when missing or damaged). parcels imports `read_state` and keeps it under the module name `_results`, because test_v28b_parcel_card plants `parcels._results` and the lead asked for unchanged tests | api/tests/test_v20_implint.py: read_state answers exactly as the private reader for an empty list, a missing file, bad JSON and a bad row (red before the fix); test_v28b_parcel_card unchanged and green |
| api/b2p_api/supervisor.py:235 `import b2p` | `import b2p.public` and the folder of `b2p.public.__file__` (the same package folder, as runs.engine_root already does) | test_v20_implint: supervisor.engine_root() equals the folder of the API's own b2p and runs.engine_root() |

## Tests

- engine/tests/test_import_lint.py::test_the_real_tree_has_no_violations was red on main and is green now; tools/import_lint.py exits 0.
- `make lint` exits 0 (run with B2P_DATA_DIR on the V20 scratch and B2P_DATA_LOCK on the tracked data.lock, since `data notice --check` reads the NOTICE beside the lock; the app packages were installed with `pnpm install --frozen-lockfile --offline` from the local store, no download).
- Unchanged and green: api test_parcels, test_parcels_neighbours, test_supervisor, test_v28b_parcel_card, test_v28b_run_fitted with test_v20_implint and test_import_lint (95 passed); api test_runs (84 passed). No existing test file changed.
- End to end: the parcel card's demand labels (test_v28b_parcel_card, through the real `_demand_labels`) and the run children that use engine_root (test_supervisor, test_v28b_run_fitted) pass.

## FOR THE TEAM LEAD

- NOT DONE: nothing in scope.
- The alias `_results = read_state` in parcels.py exists only so test_v28b_parcel_card stays unchanged. If V30 may edit that test, its one monkeypatch line can name `read_state` and the alias can go.
- runs.py still calls `_results(folder, "state.json", _STATE)` itself in five places. Those calls are inside one module and allowed; I left them as they are.
- graphify: 0 queries; both targets were exact lint lines, found by exact grep. graphify update . run after the commit.

## NEXT

- The full make test lint under worktrees/.fulltest.lock before merge.

READY: unblocks V20-implint-merge
