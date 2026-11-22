# Session V23 report: atom table, live store, reproduce from atoms

Session V23 (Lane E; B9, ARCH-15, B15b) builds the atom table, the parquet release store and the Arrow IPC live store, and `b2p reproduce --from-atoms`. This report holds the read-only PREP plan for now. Worktree ROOT/worktrees/V23, branch v3/V23, base main f2a70e6. Scratch ROOT/worktrees/V23-scratch.

## PREP plan

Written 2026-11-15 on the lead's "GO V23 PREP ONLY". Read only: no code, test, data or store change; no make test lint, bench or run.

### The fence (RUNBOOK-v2 "### V23", line 554) and the v3 row
- V23 = B9 + ARCH-15 + B15b. Depends on V21 (B8), V07 (B13), V17 (cap), V22 (B12 transit class as an atom field). Unblocks V24, V25, V30, V34 (RUNBOOK-v3 line 862).
- Atom table (about 15 fields): split cost terms (FI-13), five classes, geo cell, V22 transit distance class, exact millage, valuation path, shocks and parameter draws by reference.
- Release store parquet. Live store Arrow IPC mmap per run_hash with LRU evict. Both decode hash-equal.
- Per-county atom tables (no parcel ids, addresses or owners), sha in the run manifest; `b2p reproduce --from-atoms` gives byte-equal Figures.
- WP1 B9 table + parquet (cap <= 256 MB IPC bytes, per shard if sharded). WP2 IPC live store (summed RSS counts resident mapped pages; band == oracle on both stores). WP3 B15b (Figures byte-equal from atoms; Alachua REST test local-only, skipped in CI, never committed).
- Bench: store bytes and write wall; the synthetic estimates (parquet +170 MB, 75-150 ms; IPC +81 MB, 7-11 ms) are replaced by measured values.
- Gate `make test lint bench` green. Counsel item (b) stays open: Figures say "from shipped atom tables, Alachua only".
- v3: W14 runs V23, then V26. PB-1 runs right after V23 merges, and PB-2 after V23, V26 WP2 and V27a. PB-2 checks the CLI run against `reproduce --from-atoms`.
- A4: A1 = V25 on the real Alachua store this session builds (TL5 Alachua case). So the store format must be stable and versioned, with V25 reading it as-is.

### File:line map (main f2a70e6)
- `engine/b2p/atoms.py:403-428` `atom_table`: today 4 + 5 x (6 fin + units, valid, for_sale) + ADU columns. Changes:
  - add the split cost terms;
  - add the class per slot, the valuation path and the geo cell (sldl, sldu, place as dictionary columns);
  - add the transit class (int8), the millage and the schema version.
- `atoms.py:253-336` `_side_lots`: read the split terms and the V22 columns (`transit_stop_quarter_mi`, `hub_half_mi`, `hub_listed_half_mi`, `tod_major_half_mi`, `walk_within_1mi`, `walk_dist_basis`). Never read `transit_dist_m` for Live Local (V22 contract).
- `atoms.py:176-240` `keyed_atoms`: add the transit class as a key part.
- `atoms.py:316-322`: the STATUS LOW "atoms.py:247-250" moved here. `max(rules[:, i], key=len)` picks the first of two patterns with equal length. Make the tie deterministic.
- `atoms.py:431-506` `ipc_bytes`, `over_cap`, `cap_decision`: enforce the cap at write time; refuse the live lane for an over-cap shard.
- New `engine/b2p/atomstore.py`:
  - write the parquet (release) and the IPC (live) files per run_hash and county, each whole via `io.atomic_write` (io.py:63);
  - store the draw frame U with its hash, the realised shocks and the parameter draws (all from V21);
  - store the per-draw outputs per geo cell x side, county x class x side and county x pattern x side;
  - never store atoms x draws (D-4.4).
- `engine/b2p/runs.py:520-873` `_run_simulation`: write the store per county chunk.
- `manifests.py:1078` `RunManifest`: add an `atom_tables` list (fips, sha256, bytes). These are outputs, not run-hash fields (runhash FIELDS stays closed).
- `runs.py:982` `reproduce` and `cli.py:1144`, `1325`, `1361`: add `--from-atoms`. It re-runs `hazard.evaluate` on the stored atoms, U, shocks and parameters, then compares with `figure.answers_from_run` (figure.py:443) byte for byte.
- New `api/b2p_api/livestore.py`: `pa.memory_map` + `ipc.open_file` per run_hash, with an LRU keyed by run_hash and evicting by mapped bytes. Wired like `runs.cached` (api/b2p_api/runs.py:232).
- `bench/`: new cases for store bytes, write wall, IPC open + first band, parquet open + first band, and summed RSS.
- Tests: `engine/tests/test_atomstore.py`, `engine/tests/test_reproduce_atoms.py`, `api/tests/test_livestore.py`. The REST test uses the existing `pytest.mark.skipif` pattern (as in engine/tests/test_geo_context.py), keyed on CI.

### Failing tests first
WP1:
1. `test_atom_table_has_the_d44_fields`: the column set and types, with the schema version.
2. `test_split_costs_sum_to_other_bit_exact`: every evaluate output keeps the pre-V23 sha.
3. `test_atom_table_carries_no_parcel_identifiers`: allowlist (no parcel_id, address, owner, lon, lat or geometry).
4. `test_transit_class_reads_the_v22_columns`: NULL gives "no data"; the class splits atoms.
5. `test_pattern_tie_is_order_independent`: equal-length causing_rules in either order give one row key.
6. `test_store_over_cap_goes_per_county_then_job_lane`: synthetic table above the cap.
7. `test_parquet_and_ipc_decode_hash_equal`.
8. `test_cell_band_equals_brute_per_draw_sum`: county, House and Senate bands equal sums of cells.

WP2:
1. `test_live_store_is_zero_copy_mmap`: buffers lie inside the map.
2. `test_lru_evicts_by_mapped_bytes`.
3. `test_band_equals_oracle_on_both_stores`.
4. `test_partial_or_foreign_store_is_never_read`: wrong run_hash, truncated file, bad sha.

WP3:
1. `test_reproduce_from_atoms_figures_byte_equal`: synthetic run.
2. `test_from_atoms_refuses_a_changed_sha`.
3. `test_alachua_atoms_from_rest`: local only, skipped in CI. Output pasted in the report.

### What V23 needs from V21 (unbuilt; from the V21 fence and V20 outputs)
- The draw frame. 1,024 = 16 scrambles x 64 Sobol draws, read by key through protocol.yaml `dims` (d_max 64), plus a draw-frame hash (sha256 of U and draw order). V23 stores it and does not regenerate it.
- The realised shock matrix, draws x [state + 10 RPC + counties] (D-1.23). For Alachua: 1 + 10 + 1 columns.
- Parameter draws:
  - beta per draw (V20 `beta_of_draws`);
  - alpha per county x class per draw, rows keyed by method id `max_g@1.0.0` (V20 `method_rows`);
  - `alpha_adu` per county per draw (V17 note 4);
  - the shock sd per class (`estimate`).
  - NB dispersion and rho_y are backtest inputs (V26), not store fields.
- Per-draw per-row sums from `hazard.evaluate` and `block_sums` (hazard.py:1147-1192), on the same 4,096-atom blocks and a fixed thread count.
- The county checkpoint key (run_hash, fips) and `atomic_write`. The atom shards reuse the same key, so a resumed run never reads a partial or foreign shard.
- The new assumption-set major version and the method slots (`option_choice_max_surplus`, `demand_ceiling_enabled`).
- If V21 lands with other names, I map them at the full GO and list them under BUGS or NOTES.

### Risks
- Cap. The V17 count of 500 atoms (185,426 B) is a floor: every option was missing_inputs. The upper bound for Alachua alone is 303,412,218 B, over the cap.
  - The new fields and the transit key raise bytes per atom, so a real count can exceed 256 MB.
  - The lead re-measures on 2026-11-16 (STATUS "V17 team-lead answers" WP2 A). WP1 waits for that number before it sets the layout.
- Byte equality. `reproduce --from-atoms` and the live lane must match the full run exactly. That holds only with the same atom order, blocks, thread count and summation order.
  - The split cost terms must re-sum to `other` in proforma's order, or every hash changes.
- RSS on macOS. Mapped pages count only once touched. Measure summed RSS and phys_footprint after one band read (A1-3a); builder timings carry `uptime` load and are not judged.
- V21 interface drift (unmerged). Planned against its fence, so names may change.
- A4. V25 reads this store on real Alachua data:
  - the schema version goes in the file metadata and the manifest;
  - the store lives under the run folder (B2P_DATA_DIR), never in git (`*.parquet` is ignored; add `*.arrow`);
  - parcel drill-down in V25 reads the parcels store, not the atoms (atoms hold no ids).
- Counsel (b) open. No atom table ships; Figures carry the Alachua-only replication line.

### TEAM LEAD questions (recommended answer first)
1. If the 2026-11-16 count is over 256 MB IPC bytes: (a, rec.) keep float64 and per-county shards, with an over-cap shard going to the job lane (D-4.4, byte equality kept); (b) float32 cost columns (breaks byte equality with evaluate, so no); (c) raise the cap (needs your numbers).
2. Transit class encoding: (a, rec.) one int8 bitmask:
   - quarter-mi stop;
   - hub half-mi;
   - listed hub half-mi;
   - TOD major half-mi;
   - within 1 mi.
   A separate "no data" code covers the walk_dist_basis rows. Distances are not stored, so the key stays small. (b) Store the distances: the atoms would not merge.
3. Split cost terms (FI-13): (a, rec.) store fees, parking and review separately and re-sum them to `other` in the proforma order, so hazard outputs stay byte-identical (test 2); (b) keep `other` lumped (sliders could not move one term exactly).
4. Pattern tie (STATUS LOW, now atoms.py:316-322): (a, rec.) tie-break by (length, then text). This changes row keys only; recheck once V11c options are real.
5. Layout: (a, rec.) release parquet always per county (D-4.9); live IPC one file under the cap, per-county shards over it; (b) always per county for both.
6. LRU budget for the live worker: (a, rec.) 1,024 MB of mapped bytes (4 runs at the cap, `estimate`), set in config and editable; (b) a fixed run count.
7. WP3 venue: (a, rec.) here in Claude, because byte-equal reproduce touches the engine core and the run manifest; (b) a NaviGator thread.

PREP DONE (waiting for the full GO after V21 merges)
