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

## WP1 (GO V23, lead 2026-11-16): atom table plus the A2-10 rollup engine

Base: main 1e1e872a merged (53df50c5); the lead chose (a), so the v3/V21 tip 1f11cdb6 is merged too (c20ec045). V23 merges to main only after V21. Scratch store rebuilt with `b2p data build-store` (it pointed at V11d-scratch).

### STEP 0 (17:38-17:58 EST, under the full-test lock, load 11 then 9.6)
- pytest: `1 failed, 6850 passed, 19 skipped`. The red is `test_protocol.py::test_every_g_axis_is_a_drawn_key_and_its_range_is_the_assumption_set`: `'fl-2026q3.yaml 1.13.1' in 'assumptions/fl-2026q3.yaml 1.11.0 (estimate)'`.
- Cause: V21 tip vs main. Main relabels the protocol.yaml sources to 1.13.1, but V21's protocol sha is not version-proof yet (STATUS "Protocol sha version-proof", V21 fixes it at its main merge). Relabelling here breaks every 2.x run (`protocol.yaml sha ... differs from the registered sha`), so it is reverted. The red is not V23's.
- app and e2e did not run (make stopped at pytest). `make lint` parts all green: ruff, format (599 files), mypy (133 files), import_lint, call_lint.

### Part 1 BUILT (be25442e): A2-10 place rollup (STATUS "A2-10 rollup owner")
- `engine/b2p/places.py` (new). Per (county, scenario, side, place) and draw, it gives the five-year parcel units and ADUs.
  - A place sums its geo cells.
  - Each place's units get its group's demand-ceiling share per draw: capped over uncapped, with the same cap rule and limit as `hazard_run.simulate`.
  - New plats stay a county line, never spread over places.
  - Exactness gate `places.check`: places + unincorporated + new plats = county per draw, and place ADUs = county ADUs, within `GATE_REL` 1e-9 relative on max(|county|, 1) (design choice, `estimate`). The run refuses above it.
  - `places.parquet` holds the codes plus fixed-size lists of draws, and no parcel id. Its sha goes in the manifest outputs, so reproduce compares it. run.log prints rows, the gate gap and the IPC bytes.
- No extra evaluate pass. `hazard.evaluate(..., sub=, n_sub=)` (new, off by default) adds per-sub-row sums of the same per-atom values in the same block pass. Sub rows = the atom set's geo-cell rows, which `hazard_run.cell_rows` gives in regroup order (contiguous runs, so `np.add.reduceat`). Row outputs are byte-identical with or without sub (test).
- `runs.py`: the 2.x path now keys atoms by place (`run_atoms(..., place_key=place_key)`, A2-10 route a), calls `simulate(..., cells=True)`, then rollup and check.

V21 files touched (lead asked for the list):
- `hazard_run.py`: `take`, `five_year_limit` (simulate now calls it, same arithmetic), `cell_rows`, and the `cells` flag of `simulate`.
- `simulate.py`: two optional `Simulated` fields, `cell_units` and `cell_adu`.
- `runs.py`: `_hazard_sim` returns the rollup and gap; place-keyed atoms; output file.
- `hazard.py` (V17/V18/V21): `Evaluated` and `BlockSum` optional sub fields, `merge_sub`, `check_sub`, and the `sub` argument.

Tests first (red, then green), 23 tests:
- `test_v23_places.py`: rows, county sum with and without the ceiling, the ceiling share in every place, new plats, ADUs, gate refusals, rerun bytes, table columns, a county without places, no evaluate of its own, group outputs byte-identical with cells.
- `test_v23_cell_sums.py`: byte-identical row outputs, sub sums vs evaluating cell rows (1e-12), sub sums vs the uncapped row, chunk-size invariance, scattered or short sub refused.
- `test_v23_run_places.py`: the run writes places.parquet with its sha, the gate line, and reproduce compares and matches.
- Mutants: 7 of 7 killed (share dropped, plat dropped, regroup order, place grouping key, sub units of class 0 only, sub ADU dropped). Neighbour suites: 625 passed, 17 skipped, plus 1 load-flaky `test_reuse` concurrency test (passes alone, here and on base).

### BENCH (builder, planted Alachua 2.x, fees + parking, 1,024 draws; Mac shared, NOT judged)
- Atoms: 24,511 before and after; place keying adds no atom on Alachua.
- `hazard.evaluate` per call, alternating base c20ec045 and head:
  - before: 2.68 s, 2.97 s (an earlier run: 2.49 s);
  - after: 2.65 s, 2.74 s (load 9 to 13);
  - so the cell sums add no measurable time.
- The first design (a second evaluate on place rows) cost +3.77 s and was replaced.
- Whole run, after: 15.2 s, 15.2 s (load 15). Before: 17.8 s, 22.2 s (load 50, not comparable).
- Rollup: 50 rows, gate gap 5.713e-16, 822,994 IPC bytes, 0.02 s.
- Outputs vs base: counties.json, state.json, funnel.json, adu.json and new_plat.json are byte-identical. se.json differs (next item).

### FOR THE LEAD (part 1)
- FINDING (V21 aggregate, not fixed here): P(>0) counts rounding noise. On the planted Alachua run, |bill - today| <= 2.7e-12 in 101 (fees) and 186 (parking) of 1,024 draws, and their sign is random.
  - fees-benchmark P(>0) is 0.030 before and 0.026 after, all of it noise (0.0 beyond noise);
  - parking is 0.123 vs 0.118, of which 0.0625 is beyond noise.
  - Place keying only changed which noise draws flip; se.json moved for that reason.
  - Suggested owner V21 or V26: compare |delta| to a rounding tolerance before the sign. The A2 gate "identical variant gives delta 0" holds only for identical rows, not for rows that differ elsewhere.

### NEXT (WP1 part 2)
- Store the atom table: per-county parquet (release), decoded row key (scenario, side, county, sldl, sldu, place, pattern, fee area), the per-slot values, the transit bitmask, no parcel ids; sha in the outputs.
- Enforce the cap on IPC bytes (atoms + places).
- Split cost terms: they need an `Atoms` key field. Measure the atom count first.
- Then a full suite under the lock, judged bench at the gate.

### Merges after part 1
- v3/V21 73281c9b (V21's P(>0) sign fix, 3b sweep job) merged as 40984592, two conflicts resolved onto V21's `_limits` / `_simulated` split. `_limits` now calls `five_year_limit` (same arithmetic).
- V21's sweep (`run_sweep`) rebuilds the run's atoms, so it now reads them place-keyed too (`run_atoms(det, root, place_key=True)`); otherwise its head would differ from the run's.
- v3/V21 8fe21fab (summary snap of rounding noise to 0) merged clean after part 2.

### Part 2 BUILT (b5997a31): the atom table (B9, D-4.4 item 1, D-4.9)
- Transit class, an atom row-key part (prep answer 2):
  - `atoms.transit_bits` is one uint8 bitmask from the V22 columns: 1 = stop within 1/4 mi, 2 = hub within 1/2 mi, 4 = listed hub within 1/2 mi, 8 = TOD major stop within 1/2 mi, 16 = within 1 mi, 32 = no network data (`walk_dist_basis` is not "network").
  - Comparisons are inclusive. The thresholds are exact fractions of the international mile, 1,609.344 m (NIST SP 811 B.8).
  - The columns come from the run's parcel table when it has them; otherwise from one `parcel_joins` query matched on county and parcel id (0.03-0.04 s on Alachua). A lot with no joins row is refused.
  - `RowKey.transit` (default 0).
- Split cost terms, FI-13 (prep answer 3): fees, parking and review per slot and for the ADU, read from the options files, 0 in an empty slot.
  - They are extra grouping keys, so every lot of an atom carries the same exact values (`hazard.group_atoms_keep`).
  - Performance: the grouping first runs on the evaluate key. The wider sort runs only when the split terms differ inside a group, checked exactly; the result is identical either way.
  - `evaluate` still reads `other` only, so hazard outputs are unchanged by the split.
  - `AtomSet.split` and `adu_split`, merged across chunks. `fold_patterns` drops them (documented).
- `engine/b2p/atomstore.py` (new):
  - `county_tables` gives per county the decoded row key (scenario, side, county, sldl, sldu, place, pattern, fee area kind and id, transit), parcels, millage, and per slot value, hard, other, fees, parking, review, floor, ins_flood, ins_wind, units, class, for_sale and valid; plus the ADU's.
  - Schema metadata: version v23.1, the class, slot and split-term lists, and the transit bit meanings. No parcel id, address, owner, point or geometry.
  - `parquet_bytes` (release: deterministic, one row group, zstd, no stats), `ipc_file` (live format, cap basis), `decoded_sha` (Parquet and IPC decode to the same table and sha), `layout` (cap on atom IPC bytes plus the place table; per-county shards above it; a shard over the cap goes to the job lane).
- `runs.py`: each county's `atoms/<fips>.parquet` is written with its sha in the manifest outputs (D-4.9; reproduce compares it). run.log prints `atom store: N atoms, IPC bytes + place bytes, cap: layout`.
- `CAP_BYTES` (256,000,000) is reused from atoms.py.

Tests first:
- `test_v23_atom_store.py`, 9 tests, red then green: thresholds inclusive, the no-data bit, a table without columns, a split difference splits an atom, `group_atoms_keep(None)` byte-equal to `group_atoms`, run atoms carry transit (planted walking distances give 3 classes) and split terms, store columns and no id, Parquet = IPC decode and the same sha with byte-stable Parquet, the layout per shard.
- `test_v23_run_places.py`: the run writes each county's atom table with its sha and the log line.

Mutants: 4 of 4 killed, after one test was strengthened (<= to <, the extra key dropped, the no-data bit dropped, RowKey transit dropped).

Neighbour suites (34 files): 837 passed, 17 skipped, plus the same load-flaky `test_reuse` concurrency test.

### BENCH part 2 (builder; planted Alachua 2.x, fees + parking, 1,024 draws, seed 7; base 40984592 = V21 tip + part 1; alternating, load 8 to 13; NOT judged)
- Atoms: 24,511 to 25,216 (+705, +2.9%). All of it is the transit key; the split terms add 0 atoms on Alachua (14,699 per-side lot keys with or without them).
- Store: 16,726,578 atom IPC bytes + 822,994 place IPC bytes = 17.5 MB of the 256 MB cap, one file.
- Median of 3 pairs, before to after:
  - whole run: 10.38 to 10.75 s (+3.6%);
  - `keyed_atoms`: 2.26 to 2.48 s;
  - `run_atoms`: 3.62 to 3.94 s (split columns read, transit 0.04 s);
  - evaluate: 2.54 to 2.91 s (+2.9% atoms, mostly load noise);
  - `county_tables`: 0.03 s; rollup: 0.003 s.
- The first split design (18 more lexsort columns) cost +0.3 to 0.6 s in `keyed_atoms`; it was replaced by the exact two-step check.
- Outputs vs base: counties, state, funnel, adu and new_plat are byte-identical. se.json and places.parquet differ (transit rows change the summation order at rounding level only).

### Lint
- ruff, format (611 files) and mypy (137 files) all pass; import_lint 0.
- `call_lint` 1: `engine/b2p/runs.py` V21 `run_sweep` calls `os.rename` (`use b2p.io`). The same red is on base 40984592; it is V21's, not V23's.
- v3/V21 78e6ce7d (`run_sweep` publishes with `b2p.io.move_dir_new`, the call_lint fix) merged clean before the full suite. call_lint 0.

### CHECKS (WP1, full suite under the lock)
- Tree: v3/V23 at the 78e6ce7d merge, scratch exports.
- `make test` (18:44-18:59 EST, load 8 rising to 105):
  - pytest `7038 passed, 19 skipped, 2 warnings in 736.40s`. The STEP 0 protocol red cleared with V21's main merge.
  - app vitest `4 failed | 992 passed | 20 skipped`. The fails are W3 review-page and W5 run-pages (`Unable to find role=...`, the known load flakes). Re-run alone: `27 passed (27)` and `32 passed (32)`. V23 changes no app file (diff vs 78e6ce7d: none).
- e2e, run separately because make stopped at the app step (19:14 EST, load 14):
  - first run `1 failed, 160 passed`; the fail was D2b overflow (the known load flake);
  - D2b alone `2 passed`; the whole e2e re-run `161 passed, 47 skipped`, rc 0.
- `make lint` exit 0.

WP1 BUILT

### FOR THE LEAD (WP1)
- V21 files touched (all listed above): hazard.py, hazard_run.py, simulate.py, runs.py. Each change is additive, and the evaluate outputs are byte-identical without the new arguments.
- The atom count for the cap: Alachua 25,216 atoms (place and transit keyed), 17.5 MB IPC, one file. The lead's re-measure after V11e and V21 can use the `atom store:` line of any 2.x run.log.
- Transit thresholds: inclusive quarter, half and one mile on the international mile (NIST SP 811 B.8). They follow the V22 column contract.
- `places.GATE_REL` 1e-9 is a design choice (`estimate`). The measured gaps are 5.7e-16 to 6.5e-16.
- Counsel item (b) is still open: atom tables are written into run folders only, never shipped or committed.
- The judged bench is owed at the gate, in a quiet window: the whole run, `run_atoms`, `keyed_atoms`, evaluate, store bytes and write wall.

### NEXT
- Lead check of WP1, then GO WP2 (IPC live store, mmap per run_hash, LRU 1,024 MB mapped bytes, band = oracle on both stores).
- V23 merges to main only after V21.

## WP2 (GO WP2, lead 2026-11-16)

Items with the GO:
1. Main merge. Merging main 4e25b091 gives 7 conflicted files (engine runs.py x5, manifests.py, api runs.py x2, app ResultsPage, Desk, HomeBody, validateFigure.gen.js x9). All are V21 vs main, from V26 and V28 on main touching V21's files. The merge was aborted; resolving them belongs to V21's own main merge (lead told).
   - Taken instead: main's V28 flake fix 0e761134 (cherry-pick without its report, 22707051). `app/src/test-timeouts.ts` (LOADED_FIND_MS) is now used by the W3 review-page and W5 run-pages tests; 59 of 59 pass. The lines are identical, so the later merge is clean.
2. Perf (transit key, +2.9% atoms), commit after 22707051.
   - Rows that differ only in the transit class (an atom-table key evaluate never reads) now have their atoms merged before evaluate in `hazard_run.regroup`. The merge is exact (`group_atoms_keep` with a transit-free cell id) and skipped when no row has transit siblings, so V21 fixtures are unchanged.
   - The cell sums and the place rollup key on transit-free cells (`hazard_run.cell_keys`).
   - `_regrouped` is cached for the last atom set, since regroup and cell_rows share it.
   - Tests: transit siblings merge before evaluate (group units equal within 1e-12) and give the same rollup (1e-9).
   - Builder (load 10 to 19, not judged): evaluate is back to base (3.18 / 3.80 / 3.99 s vs 3.88 / 3.75 / 3.53 s). regroup with the merge: 0.08 s for two calls.
   - Still open: `run_atoms` is about +0.3 to 0.5 s from building the split terms per lot (np.where, gather and the exactness check over 539,670 lot-sides x 18 columns); per-part timings swing 2x at this load. Next: build the split per atom only, or decide at the judged A/B.
3. Perf, the split terms (lead CONTINUE 2026-11-19 18:05 EST).
   - `keyed_atoms_split` now checks the split terms in lot order: each lot against its evaluate group's first lot (one gather), masked by the lot's own valid flags (valid is in the evaluate key, so this is exact). The per-atom terms are built from the 25,216 first lots only.
   - The old path copied the terms of all 539,670 lot-sides into atom order (np.where), concatenated them with the ADU's (21 columns) and compared the copy with its gather. That path is still used, unchanged, only when a group's terms differ (`group_atoms_keep` takes the check as a function of the grouping).
   - Equality: on the captured Alachua inputs, the atoms and per-atom terms are byte-equal to the old path (25,216 atoms).
   - Tests (`test_v23_atom_store.py`, 5 new cases): equal terms, a differing slot, a term in an empty slot (no split), a differing ADU, interleaved row keys (lots out of atom order). Each is byte-equal to grouping on the wide key.
   - Mutants: 3 of 4 killed (the check forced on, the ADU check dropped, the position mapping dropped; the last needed the interleaved case). One survives and is output-equivalent: dropping the valid mask only sends the case to the wide path.

### Merges during WP2
- v3/V21 cd81e024 (V21 with main 4e25b091 merged), c3ac9f04. One runs.py conflict, kept both sides: V21's outcome_draws output and stochastic_keys import, and V23's place and atom outputs. Main 4e25b091 is now in v3/V23 through V21 (item 1 closed).
- v3/V21 6b67863d (RunManifest.warnings), clean, e493a7d8.

### WP2 BUILT: the live store (ARCH-15, D-4.4, D-2.5), 78f81879 and f95d4350
- `engine/b2p/livestore.py` (new), exported through `b2p.public` (LiveStore, budget_bytes, county_band).
- `LiveStore.open(run)`:
  - Every release file of the run (`atoms/<fips>.parquet`, `places.parquet`) is checked against its sha in the manifest outputs; a mismatch is refused.
  - Each gets an uncompressed Arrow IPC twin under `<run>/live/`, written whole (`b2p.io.atomic_write`) and recorded in `live/live.json` (run_hash, release sha, IPC sha, stats).
  - The twin is memory-mapped and read zero-copy (`pa.memory_map` + `ipc.open_file`).
  - One map per run_hash per store. An LRU closes the least recently used runs while the mapped bytes pass the budget: `B2P_LIVE_BUDGET_MB`, default 1,024 (prep answer 6, `estimate`).
- A twin that is missing, cut short, recorded for another run or another release sha, or whose bytes miss its sha is rebuilt from the checked release file, never read.
- Perf: a file is hashed again only when its (size, mtime_ns, inode) differs from the recorded stat. A warm map then costs no 17.5 MB hash.
- `county_band(table, fips, scenario)` rebuilds the county's bill minus today band from either store:
  - places plus the group's new-plat line per draw, the scenario's own today when it has one;
  - the run's percentiles (10, 50, 90, running maximum) and its rounding-noise snap (`rqmc.sign_tol`).
- The place table gains `new_plat` (the group's five-year new-plat line, repeated on each place row, counted once per group), so the county is rebuilt from the store alone.

Tests (`test_v23_livestore.py`, 9 at WP2: 8 functions, one in two cases; corrected at WP3):
- zero-copy map (allocated bytes stay below 1 MB) and one map per run_hash;
- release = live by decoded sha;
- the band from the live and the release store equals counties.json (p10, median, p90) for each scenario;
- the LRU evicts the oldest run by mapped bytes;
- a release file with another sha is refused;
- a cut-short twin and a foreign live.json are rebuilt;
- a valid but wrong twin (another table) is never read, with either a stale or a forged record;
- the band snaps 1e-13 noise to 0.

Mutants: 6 of 6 killed. Two needed added tests: the release-sha check, the IPC-sha check and the snap first survived and were fixed by the wrong-twin and snap tests; the stat skip was killed by the wrong-twin test.

### BENCH WP2 (builder; planted Alachua 2.x, fees + parking, 1,024 draws; load 12 to 16; NOT judged)

| measure | release Parquet | live IPC |
|---|---|---|
| open + county band, warm (median of 5) | 8.5 / 10.0 ms | 2.1 / 3.2 ms |
| first open (twins built, one time per run) | n/a | 37 / 52 ms |
| mapped bytes | n/a | 17,550,132 |
| RSS rise, cold build included | n/a | 37 MB |

- Before the stat skip, a warm open was 18.8 / 19.2 ms (the hash of every twin and release file).
- Design estimate (synthetic statewide, 11-ARCHITECTURE ARCH-15): parquet +170 MB, 75-150 ms vs IPC +81 MB, 7-11 ms. These are now replaced by the measured Alachua values above.
- Summed RSS counts resident mapped pages: macOS psutil has no memory_maps, so the RSS rise is the measure; the resident share of the mapped file is not split out (NOT MEASURED on macOS).

### FOR THE LEAD (WP2)
- Found (V21, pre-existing on its tip 6b67863d, sent to V21): after any 2.x run in a pytest process, a later subprocess `python -I -c "import b2p.public ..."` dies with SIGSEGV.
  - `make test` hides it, because test_public sorts before test_v21_* and test_v23_*.
  - No engine code writes os.environ. A fork after the run's worker threads (evaluate tiles, pyarrow, Accelerate) on macOS is the likely cause.
- The transit-key perf item: the evaluate share is recovered (WP2 item 2 above). `run_atoms` +0.3 to 0.5 s (split terms per lot) goes to the judged A/B at the gate, as the lead allowed.
- V21 files touched in WP2: hazard_run.py only (the regroup merge, cell_keys, the cache); additive.
- Counsel (b): live twins sit in run folders only, never committed.

### BENCH WP2 perf item (builder; load 14 to 41 throughout, NOT judged)
`make bench` (`alachua_simulate_1024`, 5 warm): not usable for this item.
- Before (f95d4350 files) total 11.5 s, after 31.4 s. The load rose from 7 to 41 during the second run, and the stage spreads are 28 to 118%.
- Both runs "regress" equally against `bench/baseline.json` (total 1.6 s, recorded on another setup). Neither is a measure of this change.

| measure | before f95d4350 | after | note |
|---|---|---|---|
| split check, CPU, pieces at Alachua shape (min of 7) | 0.25 s | 0.115 s | where+concat+gather+compare vs gather+compare |
| `keyed_atoms_split` split cost, CPU, captured inputs (min of 11) | 0.41 s | 0.08 s | minus the same call without split |
| same, median of 11 | 0.31 s | 0.30 s | load 14 to 23, inconclusive |
| planted 2.x whole run, wall, 5 alternating pairs (median) | 22.2 s | 20.7 s | load 21 to 24, pairs swing -5.8 to +4.3 s |

- What is left of the V23 cost: about 0.1 s in the split check and about 0.1 s reading the three split columns (`_side_lots`). That is about 2% of a 10.4 s quiet run. The transit-key share of evaluate was already recovered (item 2).
- The judged A/B (whole run, `run_atoms`, `keyed_atoms`, evaluate) is still owed in a quiet window at the gate.

### CHECKS (WP2)
- The lead asked for pytest only, no full `make test lint` (2026-11-19).
- `pytest tests/test_v23_*.py tests/test_atoms.py tests/test_hazard.py tests/test_v21_*.py`: `382 passed, 1 skipped in 85.57s` (18:30 EST).
- ruff check, ruff format --check and mypy on the changed files: clean.
- The full suite runs at the merge gate.
- The v3/V21 fit-notes tip is not merged here, per the lead ("do not merge"). Its `_hazard_sim` change (5 return values, notes last) will conflict with V23's 7. Resolve it at the V21-first merge.

WP2 BUILT

### NEXT
- Lead check of WP2, then GO WP3 (B15b reproduce --from-atoms, byte-equal Figures).
- The judged bench at the gate. V23 merges to main only after V21.

## WP3 (GO WP3, lead 2026-11-19): B15b `reproduce --from-atoms` (D-4.9)

### WP3 BUILT
What D-4.9 asks: a third party with no parcels re-runs the simulation from the per-county atom tables and gets every Figure byte-equal.

- Atom table schema v23.2 (`atomstore.py`). Each atom also carries the rest of its evaluate inputs:
  - per slot: carry, cap, cost group and the r_dev terms (base, fees, review, dep);
  - for the ADU: carry, cap and its r_dev terms (and its units when the run has them);
  - `atom`, its place in the run.
- New `atoms/replay.json`, with its sha in the run manifest outputs. It holds what reproduce needs besides the tables:
  - the row keys in order, lot and missing counts, tau, dtypes, and the per-slot r_dev cost per space and class;
  - the run's deterministic context: county flags, feasible and affected parcels per (county, scenario, side), funnels, r_dev ranges, ceilings, the partial share, scenario ids, the ADU refusal and the meaningful thresholds.
  - It holds no parcel id, address or owner. Floats are written exactly (repr).
- `atomstore.rebuild(tables, replay)` gives back the run's atom set array for array, with each atom at its place and its dtype restored. A table that misses an atom is refused.
- `runs.reproduce_from_atoms(run, data=None, out=None)`, in this order:
  1. Check every atom table and the replay file against its manifest sha (refused on a mismatch).
  2. Check the assumption set and fitted files against their input hashes, and the replay ceilings against the run's ceiling input.
  3. Rebuild the atoms, then run the run's own code from `_hazard_sim`: the draws, hazard, place rollup, county, state, ADU, new-plat and SE results and the outcome draws.
  4. Compare each output's sha: 10 files (state, counties, funnel, adu, new_plat, se, outcome_draws, places, atoms/12001.parquet, replay).
  - The 10 compared shas exclude the `deterministic/*` outputs (the per-chunk option tables and histogram inputs). Those are made from parcels and are not remade here; the Figures read none of them.
  - Nothing reads parcels, rules or the store. The tests replace `run_atoms`, `build`, `read_ceilings` and `read_parcels` with functions that fail.
  - `out` gets the remade files and the manifest, so `figure.answers_from_run` reads the Figures from it.
- CLI: `b2p reproduce --from-atoms <run>` (exit 0 when it matches; it prints "from atoms").
- Shared code, so the run and the replay cannot drift:
  - `runs._v2_results` (the county, state, ADU, new-plat and SE results) and `runs._content` (the result files) are called by both.
  - `aggregate.county_counts(h)` gives the counts `county_results` reads; `county_results(..., counts=)` takes them without the histograms.
- `livestore._store_names` reads `atoms/*.parquet` only, so the replay file is not taken as a table.

Tests (`test_v23_reproduce_atoms.py`, 10, red first then green):
- byte-equal: the 10 output shas match, `counties.json` is byte-equal, and the Figures (`answers_from_run` JSON) are byte-equal; this needs no parcel read;
- a changed atom table, or a changed replay file, is refused by sha;
- a run without atom tables is refused;
- the CLI `--from-atoms` exits 0;
- shuffled table rows rebuild the same atoms (bytes and dtypes), and a missing atom is refused;
- a benchmark-4 parking run (r_dev terms) reproduces;
- a changed fitted input is refused; replay ceilings that are not the run's are refused;
- `test_alachua_atoms_reproduce_byte_equal`: local only, skipped in CI and without `B2P_ALACHUA_ATOMS_RUN`.

Mutants: 7 of 7 killed:
- the atom order dropped (killed by the shuffle test);
- the class dtype forced;
- the r_dev terms dropped;
- the ADU units dropped;
- the affected counts emptied;
- the ceiling check dropped;
- the input check dropped.
The last two first survived; the refusal tests were added for them.

### Alachua local check (D-4.9 CI case, run here; never committed)
- Run: planted Alachua 2.x, fees + parking benchmarks, 1,024 draws, seed 7, scratch store (Parcels.gdb symlink; no new fetch; the parcels came from the earlier fgio REST layer of the scratch store).
- Output of the local test, `B2P_ALACHUA_ATOMS_RUN=<run> B2P_ALACHUA_ATOMS_REG=<planted fit> pytest -k alachua`:
  `tests/test_v23_reproduce_atoms.py::test_alachua_atoms_reproduce_byte_equal PASSED` (`1 passed, 9 deselected in 6.44s`).
- Probe: from-atoms `matches True`, 10 output shas compared, Figures byte-equal True, mismatched [] (3 of 3 repeats).

### BENCH WP3 (builder; load 5 to 8; NOT judged)
| measure | value |
|---|---|
| full run (planted Alachua 2.x) | 14.50 s |
| full `reproduce` | 11.89 s |
| `reproduce --from-atoms` (3 runs) | 4.58 / 5.23 / 4.53 s |
| rebuild of the atom set from the table | 0.081 s |
| added to the run: second merge + replay file | 0.012 + 0.0004 s |
| atom table, IPC bytes (v23.1 to v23.2) | 16,726,578 to 25,431,570 (cap 256,000,000) |
| atom table parquet + replay file | 412,038 + 26,021 B |

- From-atoms takes about 38% of the full reproduce's wall (no deterministic stage, no parcel read).
- The run itself gains about 13 ms. The wider table costs about 9 MB of the live store's mapped bytes for Alachua; the cap holds with about 10x room.

### FOR THE LEAD (WP3)
- Schema v23.2 changes every 2.x run's atom table bytes, adds `atoms/replay.json` to the outputs; only output shas change (the run_hash is input-based and stays). Runs made before this commit have no replay file; from-atoms refuses them by name ("no atom tables or replay file").
- V21 files touched: `runs.py` (`_v2_results`, `_content`, `_replay_context`, `reproduce_from_atoms`; the run's v2 aggregation now calls the helpers, same bytes) and `aggregate.py` (`county_counts`, the optional `counts` of `county_results`). Both changes are additive. `_hazard_sim` itself is unchanged, so the 5-vs-7 conflict at the V21 merge is the same as before; `reproduce_from_atoms` unpacks its 7 values and needs the same fix there.
- Counsel (b): the atom tables and the replay file stay in run folders only; nothing ships or is committed.
- D-4.9's "CI builds the Alachua table from a REST fetch at test time" is not wired into CI here: CI has no Alachua store and a fetch needs the team lead's data rules. The local-only test proves the path on real Alachua; CI uses the synthetic fixture.

### CHECKS (WP3; pytest and the Python lint only, no full `make test lint`, no lock taken)
- Engine pytest on 40 neighbour files (test_v23_*, test_v21_*, runs, aggregate, cli, reproduce, figure, atoms, hazard, outcome, manifest): `6407 passed, 19 skipped in 644.10s` (19:08 EST, load up to 79).
  - The first pass had 10 fails, all in `test_v23_livestore.py`: the live store took `atoms/replay.json` for a table. Fixed (`.parquet` only), then the rerun above.
- API pytest `-k "reproduce or manifest or output or supervisor or run"`: `132 passed, 358 deselected in 400.44s`.
- `test_v23_reproduce_atoms.py`: 9 passed, 1 skipped (the Alachua case without its env). With the env, the Alachua case passed.
- ruff check, ruff format --check (628 files), mypy (144 files), import_lint 0, call_lint 0.
- The app (vitest, e2e) is not run: WP3 changes no app file. The full suite runs at the merge gate.

WP3 BUILT

### NEXT
- Lead check of WP3; the judged A/B and `make bench` in the lead's quiet window at the gate.
- Merge order: V21 first, then V23. At the V21 merge, resolve `_hazard_sim` (V21 5 values, V23 7) in the run path, `run_sweep` and `reproduce_from_atoms`, then run the full suite under the lock.


### WP3 lead edges (lead after checker PASS on 0f4b338d, 2026-11-19)
Each item has its test first.
1. Zero-atom run.
   - Before: a run whose lots give no atom writes no atom table, only `atoms/replay.json`, and from-atoms refused it ("no atom tables").
   - Now: only the replay file is required. `atomstore.rebuild` gives an empty atom set when there is no table, and the run reproduces (an empty result, every sha equal).
   - Test: `test_a_zero_atom_run_reproduces_from_atoms` (red, then green).
2. Clean CLI errors.
   - A failed place gate (`places.check` ValueError) and a missing fitted file were already clean: exit 1, one line, no traceback. Both are now pinned by tests.
   - A replay file with a missing key raised `KeyError` with a traceback (red). Now the whole replay context is parsed up front, and a bad key or shape is refused as "the replay file cannot be read (...)".
3. Resume from a checkpoint written before V23: it is recomputed, never read.
   - A checkpoint is read only when its `code_id` (the b2p package tree hash) is the running code's, so a pre-V23 file is ignored ("other engine code") and the chunk built again.
   - Test: `test_a_checkpoint_from_code_before_v23_is_never_read_the_chunk_is_rebuilt` plants such a file, with a body that would break the run if read. The resumed run's outputs equal the fresh run's.
   - A mutant that drops the code_id check fails the test.
4. Live store.
   - Before: a run refused part way (the place table's sha differs after the atom table is mapped) left that map open.
   - Now: `_map_run` closes every map it opened before it raises.
   - Test: `test_a_run_refused_midway_closes_the_maps_it_opened` (red, then green).
5. Report: the note on `deterministic/*` is in the WP3 section above, and the live-store test count is corrected (9 at WP2, 10 now).

Checks (targeted pytest only, no lock, 19:27 EST, load 7):
- `tests/test_v23_*.py tests/test_v21_checkpoint.py tests/test_v21_run_v2.py tests/test_atoms.py`: `142 passed, 2 skipped`.
- The local Alachua test, with its env set: `1 passed`.
- ruff, format, mypy, call_lint and import_lint are clean.

Carryover: D-4.9's "CI builds the Alachua atom table from a REST fetch at test time" stays local-only (team-lead rule: no new CI runs). The local test `test_alachua_atoms_reproduce_byte_equal` covers real Alachua. The item stays open until the team lead allows a CI job for it.


## RECOVERY 2026-11-22 (after the 2026-11-21 Dropbox outage)
- The outage wiped `.git`, `data/` and `worktrees/`; every sha above is gone. The lead's replay rebuilt v3/V23 on main with 4 of the 13 commits, and those were partial: `pytest --co` gave 27 collection errors (24 `RDevTerms`, 3 `hazard_run`).
- Rebuild method: session V23's own transcript (bbb7fac7, 2026-11-15 to 2026-11-20) replayed in a sandbox.
  - Write and Edit calls are applied, and Bash runs with shims: git, uv, make and pytest are no-ops; `ruff format` runs for real.
  - Python edit scripts run with a permissive `open`, so an edit to a V21 file never aborts the V23 part of the same script.
  - The V23-owned files are taken at each original commit time and committed in the original order, with the original subjects.
  - The old replay branch is kept as `v3/V23-replay` (d6ceb2d).
- v3/V23 now: main 9bcf58b plus 13 commits, tip given in the reply to the lead. This report is the original final text, byte for byte.
- V23-owned files, all rebuilt complete (ruff check and format clean; each WP's markers present):
  - `engine/b2p/places.py`, `atomstore.py`, `livestore.py`;
  - `engine/tests/test_v23_places.py`, `test_v23_cell_sums.py`, `test_v23_run_places.py`, `test_v23_atom_store.py`, `test_v23_livestore.py`, `test_v23_reproduce_atoms.py`.
- Not rebuilt: V23's edits to V21- and main-owned engine files (hazard.py, hazard_run.py, simulate.py, runs.py, atoms.py, aggregate.py, cli.py, public.py).
  - They need V21's code: main has no `hazard_run.py`, `RDevTerms` or 2.x run path, and the V21 rebuild (v3/V21 2a40256) is partial (`hazard_run.py` 297 lines, `rqmc.py` empty).
  - All 114 edits, in time order, are kept as literal old/new pairs in `docs/reports/v2/V23-recovery/v23-shared-edits.json`, applied by `apply_kit.py <tree> [--write]`.
  - Dry runs: this tree, 52 apply, 44 miss, 18 have no file; v3/V21 2a40256, 57 apply, 57 miss.
  - Apply the kit after V21's rebuild is merged into v3/V23 (take V21's side of the shared files, then the kit). Every MISS left then is a V21 gap.
- Collection now (`uv run --offline pytest --co -q engine api`): 6,608 tests collected, 6 errors, all in the 6 V23 test files.
  - 3 fail on `b2p.hazard_run` (V21);
  - 3 fail on `b2p.atoms.SPLIT_TERMS` (V23's edit to V21's atoms.py, in the kit).
- `22707051` (the V28 flake fix) is an empty commit: main already holds it.
- Untracked replay leftovers were moved to `worktrees/V23-scratch/recovery/untracked/`: `engine/b2p/checkpoint.py` (V21's file) and three test files, now tracked here.
- Stale: every real-data number above (Alachua byte-equal shas, the 4.5 s vs 11.9 s reproduce, bench rows, atom counts, store bytes) was measured on the old FGIO vintage. Re-measure them on the 2026-11-18 vintage after V21 lands. Real-Alachua local tests cannot run until then.
- Carryover kept: the D-4.9 CI REST fetch stays local-only.

### RECOVERY step 2 (lead GO 2026-11-22: v3/V21 complete at f2c6123)
- Merge: v3/V21 f2c6123 into v3/V23 as `a067fd3`. No file overlap with the V23 commits, so there were no conflicts; V21's side holds every shared file.
- Kit: a dry run on a067fd3 gave 82 apply and 32 miss. The kit also lacks the edits that V23 made by slicing or index scripts (for example `keyed_atoms_split`, the `group_atoms_keep` return), so it was not used as is.
- Method instead: every V23 edit (Edit calls and edit scripts, 2026-11-15 to 2026-11-20) was replayed in time order on the merged tree, in a sandbox, with the shared files real. The replay stopped at each edit that no longer matched V21's code. Each one was applied by hand to its intent, then the replay went on. Scripts that failed in the original session are skipped as they were then.
- Edits fitted by hand to V21's code:
  - `hazard_run`: `five_year_limit` is called inside V21's `_limits` (V21 already split `simulate` into `_limits` and `_simulated`).
  - `hazard._block_sum`: the sub-row sums sit next to V21's `free` mask; `block_sums`, `evaluate` take `sub` and `n_sub`; `merge_sub` and `check_sub` added.
  - `atoms`: split terms and transit bits on V21's `RDevTerms` import.
  - `runs`: the place rollup, the atom tables, the replay file and the WP3 helpers on V21's run path; the `CAP_BYTES` import.
- `_hazard_sim` (the 5-vs-7 return): it now returns 8 values: V21's sim, labels, ADU refusal, meaningful thresholds and fit notes, plus V23's place rollup, gate gap and atom tables.
  - The run path and `reproduce_from_atoms` unpack all 8.
  - `_v2_results` takes the fit notes and passes them to `se_results`, so a from-atoms remake writes the same `se.json`. The notes come from the fitted params that both paths read, so the replay file needs no copy of them.
  - `run_sweep` calls `_hazard_setup` only and needs no change.
- Test fix: `test_the_county_ceiling_share_reaches_every_place_per_draw`. V21 pins `NO_CAP` to `max_g`, while `CEILING` uses the default `smooth_max`. The uncapped twin now keeps CEILING's option rule (`UNCAPPED`) and drops only the demand ceiling. The engine code is unchanged.
- Scratch store: `V23-scratch/data/Parcels.gdb` was a 10 GB copy (byte-identical, its own inodes). It is now a symlink to `bill2parcel/data/Parcels.gdb`. `V23-scratch/NOTICE` was missing after the outage and is written from the scratch `data.lock`.
- Commit `61aaa5b` (9 files, +840 -108).

### CHECKS (recovery step 2, 2026-11-22)
- Collection: `uv run --offline pytest --co -q engine api`: 7,169 tests collected, 0 errors.
- V23 tests (`engine/tests/test_v23_*.py`): 64 passed, 1 skipped (the Alachua case without its env).
- 43 neighbour files (test_v23, v21, runs, hazard, atoms, aggregate, reproduce, places, cli, public, checkpoint, sweep, reuse, simulate): 759 passed, 3 failed, 2 skipped at load 32 to 52.
  - The 3 fails are the CLI subprocess tests (`test_cli_imports` x2, `test_cli` validate): the child `python -c` died with SIGSEGV.
  - They pass alone, with the V23 files and in the full suite below. Read as a load effect, not a code fault.
- Real Alachua, the 2026-11-18 FGIO vintage (planted fit, fees + parking, 1,024 draws, seed 7; builder, NOT judged):
  - Run: 24,687 atoms; place rollup 50 rows, gate gap 7.255e-16 (<= 1e-09); atom store 24,753,730 IPC bytes + 823,554 place bytes, cap 256,000,000, one file; place rollup and atom store 0.054 s.
  - `reproduce --from-atoms` (3 runs): matches True, 10 output shas compared, Figures byte-equal True, mismatched [].
  - Local test with its env: `test_alachua_atoms_reproduce_byte_equal` 1 passed.
- Builder timings on the new vintage (load 32 to 52, NOT judged): run 13.92 s; from-atoms 5.73 / 5.21 / 5.05 s; full reproduce 13.18 s. The old-vintage numbers above are stale.
- Full `make test lint` under `worktrees/.fulltest.lock` (05:27 to 05:52 EST, lock released):
  - Python: 7,406 passed, 21 skipped. vitest: 78 files, 1,077 passed, 28 skipped. e2e: 516 passed.
  - lint: the first pass failed only on `b2p data notice --check` (no NOTICE beside the scratch data.lock). After writing it, `make lint` RC 0: ruff, format (650 files), mypy (151 files), import_lint, call_lint, uv lock digest, NOTICE, hex lint.
- Bench: not run. The judged bench waits for the lead's quiet window.

### NEXT
- Lead check of `61aaa5b` (a checker in a detached copy), then the judged bench in the quiet window.
- Carryover kept: the D-4.9 CI REST fetch stays local-only.

### Lead items after checker PASS on e73c709 (2026-11-22; each test first)
1. `atoms.__all__` listed 10 names twice (from the recovery replay). Each is now listed once. Test: `test_the_atoms_module_exports_each_name_once` (red, then green).
2. `reproduce_from_atoms` catches `AttributeError` too, so a replay file of the wrong shape is refused by name ("the replay file cannot be read (...)").
   - Test: `test_from_atoms_refuses_a_replay_file_of_the_wrong_shape_by_name`, 4 cases. Top-level list and run-value list were already refused (TypeError). `ceilings` and `funnels` as lists raised AttributeError (red), now refused.
3. `livestore._map_checked` closes the map it just opened on any other error, then raises. Test: `test_a_map_is_closed_on_any_error_while_its_table_is_read` (a planted RuntimeError in the IPC read; red, then green).
4. `transit_bits` against the V22 COLUMN CONTRACT (session-V22): "walk_dist_basis | VARCHAR | network / straight-line: no roads-tiger data / no transit-ntad data / no parcel point", and "transit_stop_quarter_mi | BOOLEAN | walk_dist_m <= 402.336; NULL when no point or no data".
   - V22 sets its own class flags from the distance on any basis, so the bits must not be 0 off the network. A straight-line row keeps its distance bits and adds TRANSIT_NO_DATA. A no-data or no-point row has NULL distances, so it gets TRANSIT_NO_DATA only. The code already did this, so no fix.
   - Pinned by `test_transit_bits_follow_the_v22_column_contract_per_basis` (5 bases; a mutant that zeroes bits off the network fails it). The atoms.py comments now quote the contract.
5. No second merge: `_hazard_sim` returns the merged atom set it read (8th value, in place of the atom tables). The run makes the atom tables and the replay file from it; `reproduce_from_atoms` makes its tables from it too.
   - Real Alachua (2026-11-18 vintage, planted fit, 1,024 draws, seed 7): all 19 manifest output shas are equal to the run before the change. from-atoms 3/3 matches, Figures byte-equal; local Alachua test 1 passed.
   - Removed work: `hazard_run.merge` on Alachua, 0.0103 s CPU (median of 9, builder, NOT judged).
- Checks: V23 tests plus test_v21_run_v2, v21_checkpoint, atoms, v21_sweep: 174 passed, 2 skipped. ruff, format (650 files), mypy (151 files), import_lint 0, call_lint 0. No full suite (targeted only).

### V21 demand-limited merge (lead GO 2026-11-22: v3/V21 e5bd15e, then f3d858c)
- `ccb9092` merges v3/V21 e5bd15e on a752e84. Conflicts were in simulate.py, hazard_run.py and runs.py, all resolved to keep both sides:
  - `Simulated` keeps V23's `cell_units` and `cell_adu` and V21's `uncapped`; `simulate` returns all three.
  - The run path's 2.x results go through `_v2_results`, which now takes V21's demand threshold and passes it to `state_results` and `se_results`. `_content` leaves the demand fields out of a 1.x `state.json`, as V21 does.
  - `reproduce_from_atoms` passes `demand_limited_share` of the run's assumption set (an input it checks by hash), so the replay file needs no copy of it.
  - The `_hazard_sim` 8-tuple is unchanged. `uncapped` rides on `Simulated`, which from-atoms remakes with the same code.
- `1599bee` merges v3/V21 f3d858c on top (test-only: the run-to-end tests start their processes with `b2p.io.spawn`).
- `736221d`, tests:
  - `test_from_atoms_remakes_the_demand_limited_fields_byte_equal`: the run's state rows carry every DEMAND_FIELDS key, and the remade `state.json` and `se.json` are byte-equal.
  - `test_from_atoms_uses_the_runs_demand_threshold_not_the_default`: a planted threshold of 0.3 reaches `_v2_results` in the run and in from-atoms. A mutant that passes the default in from-atoms fails it. The synthetic sample makes no unit, so no ceiling binds there; the threshold is checked where it is used.
- Checks (targeted, no full suite):
  - test_v23_*, test_v21_*, atoms, cli, cli_imports, call_lint, runs, aggregate, api test_runs and test_job_quota: 641 passed, 2 skipped.
  - Before f3d858c, the same set had 6 fails in test_v21_checkpoint (forked children under load; 25 passed alone). After f3d858c: 0.
  - ruff, mypy (151 files), import_lint, call_lint clean.
- Real Alachua (2026-11-18 vintage, planted fit, fees + parking, 1,024 draws, seed 7; builder, NOT judged):
  - The ceiling binds in 0.1914 (fees) and 0.2852 (parking) of draws; demand_limited False at the planted 0.5 threshold.
  - from-atoms 3/3: matches True, 10 shas, Figures byte-equal. `state.json` and `se.json` are byte-equal, with every demand field equal. Local Alachua test 1 passed.
  - Timings: run 11.07 s, from-atoms 4.57 / 4.46 / 4.46 s, full reproduce 10.59 s (load about 17).

### Lead check: ceiling-binds share, V23 against V21 run 93cc564d (2026-11-22)
- The 0.1914 / 0.2852 above come from the from-atoms probe: a planted fit (`planted("12001")`, alpha -2.0, planted protocol), seed 7, fees + parking. That is not V21's input.
- The V23 tip (34bf73b), run with V21's inputs (registered fit f3349e13, 1,024 draws, seed 42 from the set, the same data), gives missing-middle 0.9668 (True), transit 0.8867 (True), fees, parking and adu 0.4707 (False). This equals V21's 0.967, 0.887 and 0.471.
- Fees and parking alone give the same 0.4707, so the scenario set does not change the share. No bug on either side.

READY: unblocks V24, V25, V30, V34
