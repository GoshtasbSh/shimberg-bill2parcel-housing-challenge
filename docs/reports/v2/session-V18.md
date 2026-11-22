# Session V18 report: interval settle, pattern key, chunk contract, monotonicity tests

This report records Session V18 (RUNBOOK-v2 "### V18", ARCH-12 FA11', ARCH-12b), built early on v3/V18 stacked on v3/V17 at 7b8d13a (STATUS Decisions "V18 early start"). The project lead runs the checker of each WP; this file holds the builder's evidence. No V18 bench is judged until V17 is MERGED.

## BENCH BUDGET (declared before any change)

- Stage: `hazard_evaluate` (bench/cases/hazard.py, synthetic, 8,192 atoms x 6 slots x 1,024 draws). Before = `evaluate` without settle (now the stage `evaluate dense`); after = `evaluate` with settle, plus `settle` alone. AR2 gate: settle wall < dense wall saved, per shard.
- Every builder timing below is on the shared, loaded Mac and is NOT JUDGED.

## WP1 BUILT

WP1 interval settle + z* (ARCH-12 FA11', D-1.2 as amended 2026-11-15). Builder: this session (Software Architect role). Checker: project lead (Model QA Specialist).

### Where the settle lives

The settle is in the hazard evaluator `b2p.hazard.evaluate`, the one path where z = alpha + shock + beta g and P = logistic(z) exist (V17, ARCH-11). `simulate.py` (the run path's binary feasibility counts, `_SETTLE_MARGIN`, four-corner `_extremes`) is unchanged and byte-identical: it has no z, its settle is an exact integer count, and V17's team-lead answer (4) moves the run path onto the hazard evaluator in V21. See FOR THE TEAM LEAD item 1.

### What it does (engine/b2p/hazard.py)

- `bounds(atoms, U, overrides)`: per atom and option slot, the lowest and highest g over the box the draws span. Axes are the evaluator's inputs: cost of the slot's group, k = 1 + margin, rate, loan-to-cost, rent premium, wind multiplier, cap rate. Each is a monotone function of its registry keys in validation/protocol.yaml (cost = hard x (1 + soft) ratio, increasing in each of the three hard-cost keys and the soft share, draws.py:114). g = max(A, B) / acquisition, with A the loan-to-cost line and B the loan-to-value line of `financed_g`. For each line and axis the partial derivative is bounded by interval arithmetic over the whole box (outward widening 2^-50 per step), never sampled at the centre (TALLY-R2 A08, A13). A line the other dominates over the box (interval of A - B = phi (qE cap - l T)) is dropped. If every axis sign is certified, the corner taken per axis from the sign gives g's extremes in O(d) per option, evaluated with the same `financed_g` call and operation order as `_Block.g`. Else `sure` is False and the atom goes dense.
- `z_star(atoms, counties)`: z* = max(37, ln(5 U_c / 1e-13)), U_c = sum over the county's atoms of parcels x largest valid option's units.
- `settle(atoms, U, overrides, methods)` -> `Settled(p1, p0, skip, best, z_star, wall_s)`. An atom settles only if: every valid slot is `sure`; the max-g option is the same over the box (FI-3: lowest g of the best clears the highest g of every other option by 1e-12 x M, M = size of g's terms; else near tie, dense); and z_min > z* (P = 1) or z_max < -z* (P = 0) for that option's class, with alpha + shock bounded by its realised min/max per county and class and beta by its box. Mixed signs are evaluated. ONE settle criterion (z*); the 1e-12 x M guard lives only inside the option comparison.
- Run per county shard: `wall_s` holds the settle seconds per county. `lane(walls)` returns "job" when the touched shards' settle wall exceeds `LIVE_BUDGET_S` = 0.150 s (ARCH-12, ARCH-16), else "live".
- `evaluate(..., settle=True)`: P = 1 atoms add units x parcels of their best option to its class at every draw (at z > 37 the logistic is 1.0 in float64, so this is the dense value of that atom); P = 0 atoms add nothing (dropped mass <= 1e-13 units per county and draw); atoms with no valid slot and no ADU are skipped (dense adds exactly 0); the rest are evaluated in blocks of 4,096 over the dense positions. `settle=False` is the V17 path, byte-identical.
- Scope limits (WP1, stated, not silent): only the default option rule `max_g` is settled (any other rule, e.g. MNL, evaluates every atom, same bytes as `settle=False`); atoms with a valid ADU option go dense (their ADU hazard has its own z and is evaluated).

### Tests (engine/tests/test_settle.py, written first; red at "module 'b2p.hazard' has no attribute 'bounds'")

- `test_interval_bounds_equal_the_corner_oracle` (and `_with_overrides`): the 2^d corner oracle (all 2^10 corners of the box on the 9 g fields plus 3 cost groups, evaluated by `hazard.margins`) equals g_lo and g_hi at 1e-12 x M on every certified slot; every realised draw lies inside the bounds. Over 90% of valid slots certified.
- `test_z_star_is_max_of_37_and_the_county_unit_bound`.
- `test_z_star_boundary_settles_outside_and_evaluates_inside`: planted z = z* + 1e-9 settles at P = 1, z = -z* - 1e-9 at P = 0, z* - 1e-9 and -z* + 1e-9 and 0 are evaluated; settled vs dense units within 1e-13; a P = 1 atom gives exactly units x parcels.
- `test_mixed_signs_of_z_over_the_box_are_evaluated`.
- `test_planted_option_near_tie_is_evaluated_never_settled`: option gap 1e-14 relative (< 1e-12 x M) goes dense; a clear winner settles with the right slot.
- `test_a_sign_varying_partial_goes_dense_centre_differs_from_edge`: dg/d(cap rate) has sign -(1 - w); over w in [0.6, 1.5] the centre (w = 1.05) and one edge say one sign, the other edge the opposite; `sure` is False and the atom goes dense.
- `test_settled_evaluate_equals_dense_and_settles_on_both_sides`: within 1e-13 + 1e-12 x max units.
- `test_settle_false_and_the_unsettled_rule_give_the_dense_bytes`: MNL settles nothing, same bytes.
- `test_adu_atoms_are_never_settled_and_empty_atoms_are_skipped`.
- `test_settle_is_gated_per_county_shard_and_slow_sliders_go_to_the_job_lane`.
- `test_oracle_on_every_alachua_atom_of_a_run` (runs when B2P_SETTLE_RUN names a run folder; skipped in CI, no data there).

Mutation check (each mutant applied alone, then reverted): sign of the cap-rate partial flipped -> 1 failed; k partial sign flipped -> 1 failed; line B dropped -> 1 failed; line A dropped -> 1 failed; same-option guard 0 -> 1 failed; z* threshold lowered by 1e-6 -> 1 failed. One near-equivalent mutant (use B only when D.lo < 0 instead of not D.lo > 0; differs only at D.lo == 0 exactly) survived; noted, no test change.

Evidence (commands from ROOT/worktrees/V18):

```
uv run pytest -q engine/tests/test_settle.py engine/tests/test_hazard.py
47 passed, 1 skipped in 7.86s
uv run pytest -q engine/tests/test_hazard.py engine/tests/test_inspect.py engine/tests/test_atoms.py engine/tests/test_methods.py engine/tests/test_protocol.py bench/tests/test_cases.py
667 passed in 13.87s
uv run ruff check / ruff format --check / mypy on engine/b2p/hazard.py engine/tests/test_settle.py bench/cases/hazard.py: clean
B2P_SETTLE_RUN=<V18-scratch run c168406b> uv run pytest -q -s engine/tests/test_settle.py -k alachua
alachua atoms 500 valid_slots 0 p1 0 p0 0 skip 500
1 passed
```

The Alachua oracle passes on ALL 500 real atoms of the scratch run (atoms real, draws synthetic: the run's alpha and beta are planted until V20), but it is vacuous: every real atom has 0 valid option slots (missing_inputs_slots 3,602,511 in V17's atom count). This is the PA-17 symptom (funnel 0 at eligible). See FOR THE TEAM LEAD item 3.

### Builder bench (NOT JUDGED; uptime load averages 29.20 52.27 56.39)

`uv run python -I bench/cases/hazard.py`, one run:

| stage | seconds |
|---|---|
| evaluate (settle on; first stage, includes warm-up) | 2.325 |
| evaluate dense (settle off, the V17 path) | 1.473 |
| settle | 0.011 |
| evaluate far (alpha +60 / -60 per county) | 1.443 |
| evaluate far dense | 1.578 |
| settle far | 0.008 |

Metrics: settled_share 0.000 (bench's planted alpha N(-3, 1) never reaches |z| > z*), settled_share_far 0.034, dense_saved_far_s 0.144, units_max_diff 0. AR2: settle 0.008-0.011 s vs dense saved 0.144 s in the far case (settle cost < evaluation saved); in the planted case nothing settles and the settle costs about 0.7% of the dense wall. A separate 3-run min (load 43-60): far dense 3.519 s -> settled 2.263 s, settle 0.012 s; far without ADU: settled share 0.083. Diagnosis on the bench box: 100% of valid slots are certified monotone; the share is limited by the FI-3 same-option rule (15% of atoms have a single best option over the wide bench box) and by ADU atoms going dense.

WP1 BUILT (checker pending; bench not judged; gate pending V17 MERGED)

## WP1 CHECK (project lead, 2385951): FAIL

The checker found the code correct in every case tried but a test gap: mutants of the z interval (`_settle`, the alpha + shock box and the beta box) survived every WP1 test, and the beta-ends swap gave 32.0 units off from dense in the checker's oracle. Report: ROOT/worktrees/V18-scratch/check-WP1.md. Lead decisions on FOR THE TEAM LEAD: item 1 option (a); item 2 keep the ARCH-12 wording; items 3-5 noted (item 3 update below).

## WP1 FIX 1

Tests only, plus one cheap guard. No change to the settle rule or any output.

- `test_beta_spread_across_z_star_goes_dense_for_positive_and_negative_g`: beta over [0.5, 2.0] across the draws, z* inside the z range the beta box gives, for g = +1 and g = -1, on the P = 1 and the P = 0 side (4 cases): the atom is not settled and evaluate with settle equals it without, byte for byte. Two control cases (every beta clears z*, every beta stays below -z*) do settle.
- `test_one_draw_of_alpha_or_shock_across_z_star_goes_dense`: one draw of 64 has alpha (or the shock) 6 below z* while the rest sit 5 above (the mean stays above); the same on the P = 0 side with one draw 6 above -z*. All 4 go dense, settled bytes equal dense; the two controls without the outlier settle.
- `test_settle_refuses_atom_counties_outside_the_draws`: new guard in `_settle` (hazard.py, before z_star): atom counties must index the counties of alpha, the same check and message `evaluate` already makes (checker L3). It was red before the guard.
- Test helper fix during the round: `at_g` first broadcast a per-draw shock to (n, 1) wrongly (a test-side ValueError); fixed in the helper, not in the engine.

Mutants (each applied alone to engine/b2p/hazard.py in the worktree, test run, file restored from a copy and compared with `cmp`; none committed):

| mutant | result |
|---|---|
| M4 beta ends swapped in z_lo (`b1 * g_lo` for g_lo >= 0) | 1 failed, 13 passed |
| M4b beta ends swapped in z_hi | 2 failed, 12 passed |
| M6 shock dropped from alpha + shock | 1 failed, 13 passed |
| M7 mean of alpha + shock instead of min / max | 1 failed, 13 passed |
| M8 mean beta instead of the beta box | 1 failed, 13 passed |
| county guard removed | 1 failed, 13 passed |
| none (restored file) | 14 passed, 1 skipped |

LOW notes (checker, recorded):

- L1: the settled-vs-dense bound is 1e-13 units per county and draw for the dropped P = 0 mass, plus rounding from the changed summation order (up to 1 ulp of the row total; the checker saw 4.5e-13 at a row total of 2,865). A row over many counties can reach counties x 1e-13 plus rounding. The WP1 text "within 1e-13" reads: 1e-13 per county plus rounding.
- L2: WP1 settles on 7 evaluator-input axes and argues each of the 12 registry keys in validation/protocol.yaml is monotone in them; WP2 generates the 12 registry axes from protocol.yaml and asserts that mapping.
- L3: done (county guard above). `z_star` alone still takes counties as given (it is called after the guard).
- L4: the premium partial omits rho (rent_scale); the sign is the same because rho >= 0 (`_checked` refuses rho < 0). Wording only.
- L5: the WP1 mutation list missed the z side; the table above covers it.

Item 3 update (lead): on current scratch data (V11c rules) Alachua has 6,013 atoms and 4,948 valid ADU slots, not 0; the checker's Alachua run gave 1,247 settles, max 1 ulp settled vs dense. My WP1 run read the older run folder c168406b.

Evidence (from ROOT/worktrees/V18):

```
uv run pytest -q engine/tests/test_settle.py engine/tests/test_hazard.py
50 passed, 1 skipped in 1.51s
uv run ruff check / ruff format --check / mypy on engine/b2p/hazard.py engine/tests/test_settle.py: clean
```

After the fix commit 4d8cc2d: `git merge main` (main e143b73, V17 MERGED at efbb755) gave merge commit d4ef7f8, no conflict; only docs/reports/v2/STATUS.md came in. Targeted tests after the merge (load 3.57 3.60 4.16):

```
uv run pytest -q engine/tests/test_settle.py engine/tests/test_hazard.py engine/tests/test_inspect.py engine/tests/test_atoms.py engine/tests/test_methods.py engine/tests/test_protocol.py engine/tests/test_treehash.py bench/tests/test_cases.py
701 passed, 1 skipped in 4.14s
```

WP1 BUILT (fix 1) (checker pending; bench not judged)

## WP1 CHECK (project lead, 9440a26): PASS

All 5 z-interval mutants caught; settle == dense in 303 oracle cases and on Alachua (6,013 atoms, p1 436, p0 1); run byte-identical to 7b8d13a apart from run.json provenance and timings. The checker rebuilt the V18-scratch store views with `b2p data build-store` (they pointed at the deleted V17-scratch; no download, nothing in bill2parcel/data). GO WP2.

## WP2 BUILT

WP2 ARCH-12b monotonicity tests per registry axis, plus the A2 conformance suite (A2-M7, A2-M10). Builder: this session (Statistician role). Checker: project lead (judge-simulation-modeler).

### Engine (engine/b2p/hazard.py)

- `AXIS_FIELDS`: every registry axis of validation/protocol.yaml -> the evaluator input it moves and the cost groups it scales (hard_cost_per_sqft -> cost of adu; the two scales -> their group; soft_cost_share -> every group; builder_margin -> k; cap_rate, interest_rate -> rate, loan_to_cost -> ltc, rent_premium_new_build -> premium, wind -> wind; beta, shock -> z). The mapping follows b2p.draws (cost = hard x (1 + soft) over its set value per group, draws.py:114, options.py COST_GROUP_KEYS; premium = (1 + key) / (1 + value), draws.py:368; k = 1 + margin); each field is increasing in its key.
- `G_FIELDS` and `Bounds.signs` (A, K, 7): the certified sign of g along each evaluator field (1, -1, 0, 2 = varies), the same interval signs WP1 settles on.
- `registry_signs(atoms, U)`: per registry g axis, the atom's own certified sign (0 where a cost key does not enter the slot's group). The registry sign in protocol.yaml is never read by the engine (assertion only).
- `STEP_AXES = ("fee_presence",)`: the binary axis tested as a step (Overrides fee 0 or not). ARCH-12b also names a school switch: NOT FOUND among the evaluator's inputs (`grep -rn school engine/b2p` finds nothing), so there is no step for it.
- `MONOTONE_TESTS`: every axis and step -> the exact pytest node id that covers it. `settle_allowed(rule)`: the settle runs only for a registered option rule with `monotone_in_z`, whose settle is proven (the max_g form), and only when every axis and step has an entry. An untested axis, a method with monotone_in_z false, an unregistered callable, or a registered monotone rule without a proven settle all send every atom dense (A2-M7).
- `BENCH_BUDGET = 1.15` and `method_lane(wall, reference)`: a method slower than +15% of the reference runs in the job lane only (A2-M7 check 7; design choice of A2).

### Tests (written first; red at `AttributeError: module 'b2p.hazard' has no attribute 'AXIS_FIELDS'` and friends: 15 failed in test_monotone.py, 12 failed in test_conformance.py; 4 of those 12 were a test-helper bug (atoms re-ordered with unsorted rows, refused by Atoms), fixed in the test; check (4) then passed on the existing code, as row independence already held in one block)

engine/tests/test_monotone.py (axes generated from validation/protocol.yaml):
- `test_g_is_monotone_along_every_registry_axis[<axis>-synthetic|alachua]` (10 g axes x 2 sources): sweeps the axis over its protocol range (uniform ends, or value +/- 3 spreads of a normal_abs) at 33 points from each of 8 draws, maps it into the evaluator input as b2p.draws does, and checks every step of g against the atom's certified sign (1: never falls; -1: never rises; 0: flat) at 1e-12 x M. Then the registry sign is asserted: no certified sign contradicts it, except the cap rate on a rent slot whose insurance exceeds its gross value (the scope protocol.yaml states).
- `test_z_is_monotone_along_beta_and_shock[beta|shock]`: z moves with the sign of g along beta, and up along the shock.
- `test_fee_presence_is_a_binary_step_that_never_raises_g`.
- `test_every_axis_and_step_has_a_monotonicity_test_and_nothing_else`: MONOTONE_TESTS covers exactly the protocol axes plus the steps, and each id is a collected node id.
- `test_cost_axes_move_only_their_groups`, `test_registry_signs_follow_each_atoms_own_derivative`, `test_each_field_sign_is_its_own_with_carry_zero_and_a_sale_slot`.
- `test_an_untested_axis_blocks_the_settle`: each of the 13 entries removed in turn -> nothing settles and the settled bytes equal dense.

engine/tests/test_conformance.py, parametrised over every REGISTRY entry (option_rule max_g, max_units; demand_ceiling bebr_identity, none) plus the unregistered MNL candidate:
- (1) named test ids exist; hand-computed fixture at 1e-12 (one-lot logit for both option rules, min() for the ceilings); max_units has no hazard callable and is skipped with that reason.
- (2) settle only for a monotone, proven rule, else the declared dense fallback; `test_2_a_planted_non_monotone_method_is_never_settled` (max_g with monotone_in_z false, and an unregistered wrapper of max_g); `test_2_a_monotone_rule_without_a_proven_settle_is_never_settled` (MNL planted as monotone).
- (3) funnel never increases: units >= 0, uncapped <= capacity, capped <= uncapped, capped <= ceiling.
- (4) a county's rows equal the same county evaluated alone, byte for byte; state = sum of county rows exactly.
- (5) same inputs, same bytes; the run hash changes with the method id.
- (6) citation rows or the design-choice label.
- (7) bench row names a bench case or stage; method_lane at 1.15 is live, above is job.
- Check (8), planted-parameter recovery, is V20's (fence).

Mutants (each applied alone to engine/b2p/hazard.py, test run of test_monotone + test_conformance + test_settle, file restored from a copy and checked with `cmp`; none committed):

| mutant | result |
|---|---|
| soft_cost_share scales one group only | 1 failed |
| settle_allowed ignores monotone_in_z | 1 failed |
| settle_allowed ignores the axis tests | 1 failed |
| settle_allowed ignores the proven form (max_g) | 1 failed |
| registry_signs drops the cost-group mask | 1 failed |
| G_FIELDS k and rate swapped | 1 failed (survived before the carry-zero test was added) |
| G_FIELDS rate and ltc swapped | 1 failed |
| G_FIELDS premium and wind swapped | 3 failed |
| G_FIELDS premium and cap_rate swapped | 2 failed |
| STEP_AXES empty | 2 failed |
| job-lane budget 1.2 instead of 1.15 | 5 failed |

Real Alachua atoms (run chk-wp1-r1/df17a6df..., the checker's V11c run; B2P_SETTLE_RUN set; draws synthetic, alpha and beta planted until V20):

```
uv run pytest -q -s engine/tests/test_monotone.py engine/tests/test_settle.py -k alachua
alachua atoms 6013 valid_slots 1823 p1 436 p0 1 skip 507
11 passed, 31 deselected in 38.76s
```

Certified signs on those 1,823 valid slots (64 synthetic draws; all 1,823 certified, none varies):

| axis | +1 | -1 | 0 |
|---|---|---|---|
| hard_cost_per_sqft | 0 | 0 | 1823 (no valid ADU-group redevelopment slot) |
| hard_cost_scale_1_to_4_units | 0 | 755 | 1068 |
| hard_cost_scale_5_plus_units | 0 | 1068 | 755 |
| soft_cost_share | 0 | 1823 | 0 |
| builder_margin | 0 | 1823 | 0 |
| cap_rate | 0 | 1542 | 281 (for-sale) |
| interest_rate | 0 | 1823 | 0 |
| loan_to_cost | 0 | 1823 | 0 |
| rent_premium_new_build | 1542 | 0 | 281 (for-sale) |
| wind_insurance_multiplier | 0 | 1542 | 281 |

Every real sign agrees with the registry sign in protocol.yaml.

Evidence (from ROOT/worktrees/V18):

```
uv run pytest -q engine/tests/test_monotone.py engine/tests/test_conformance.py engine/tests/test_settle.py engine/tests/test_hazard.py engine/tests/test_inspect.py engine/tests/test_atoms.py engine/tests/test_methods.py engine/tests/test_protocol.py engine/tests/test_treehash.py engine/tests/test_how_sources.py bench/tests/test_cases.py
757 passed, 15 skipped in 4.33s   (the 15 skips: the alachua parametrisations without B2P_SETTLE_RUN, and max_units without a callable)
uv run ruff check .                     All checks passed!
uv run ruff format --check .            510 files already formatted
uv run mypy engine api tools bench      Success: no issues found in 114 source files
import_lint 0, call_lint 0
```

Builder bench (NOT JUDGED; load 3.16 2.88 3.45; one run of bench/cases/hazard.py): evaluate 1.178 s, evaluate dense 1.168 s, settle 0.007 s, evaluate far 1.123 s, evaluate far dense 1.171 s, settle far 0.007 s; settled_share_far 0.034, dense_saved_far_s 0.055. WP2 adds only a registry lookup per settle call to the hot path.

WP2 BUILT (checker pending; bench not judged)

## WP2 CHECK (project lead, 3eed204): PASS, with one test fix (LEAD DECISION)

Checker LOW-1: 4 AXIS_FIELDS mapping mutants (interest_rate, loan_to_cost, wind, builder_margin) survived, because the sweep reads AXIS_FIELDS itself and only the cost axes were pinned.

## WP2 FIX: pin AXIS_FIELDS against draw_frame

- `test_axis_fields_are_the_fields_draw_frame_moves` (engine/tests/test_monotone.py): for each of the 10 g axes, `frame_at` (the one-key form of `draw_frame`; both build the frame with the same `_frame` mapping, draws.py) at the two ends of the axis's protocol range, from the medians of assumptions/fl-2026q3.yaml, read by `Draws.from_frame`. Exactly the field AXIS_FIELDS names moves, by Draws attribute name (for a cost axis exactly its groups' columns), and it rises with the key. Tests only; no engine change.
- Mutants (applied alone, restored, `cmp`; none committed): interest_rate -> ltc 1 failed; loan_to_cost -> rate 1 failed; wind -> k 1 failed; builder_margin -> wind 1 failed; cap_rate -> premium 2 failed; premium -> cap_rate 2 failed. Clean file: 66 passed, 15 skipped (test_monotone + test_conformance + test_settle).

## WP2 FIX CHECK and GO WP3 (project lead)

V18 WP2 CHECK PASS 3eed204; WP2 fix committed as 38d265d (tests only).

## WP3 BUILT

WP3 B7a-3 pattern key + chunk contract (D-4.1, D-1.32, ARCH-11). Builder: this session (Software Architect role). Checker: project lead (Reality Checker: chunk-size byte identity).

### Chunk contract (engine/b2p/hazard.py, D-4.1)

- Blocks are fixed: ATOM_CHUNK = 4,096 atoms by global atom index (`block_count`). The atoms are already sorted by row with a stable key (atoms.py `keyed_atoms`, `argsort(kind="stable")`).
- `block_sums(atoms, U, overrides, methods=, settled=, blocks=range)`: the work of one chunk (whole blocks), one `BlockSum(block, rows, units, adu)` per block. Each block is summed per row in atom order the same way every time, and settled atoms stay in their block at their exact value: a P = 1 atom's units x parcels in its best option's class (the dense bytes, since the logistic is 1.0 past z = 37), a P = 0 or skip atom 0.
- The settle is computed once from the global draw frame and passed to every chunk, so no verdict depends on a chunk (D-4.1 item 4). z* depends on the county's units over all its atoms, so it must never be computed per chunk.
- `merge_blocks(parts, rows, n)`: adds the block sums from zeros in block order, whatever order the chunks arrive in. It refuses a missing or repeated block.
- `evaluate(..., chunk_blocks=k)`: chunks of k whole blocks (None = every block at once). The units are byte-identical at any k.
- `SETTLE_BLOCK_SHARE = 0.05` (speed setting): a block skips its settled atoms only when at least 5% of it settled, else it is evaluated whole. The choice reads only the run's settle, never the chunk size. See FOR THE TEAM LEAD item 8.
- `settle=False` is still the V17 path byte for byte: V17's hazard.py from 7b8d13a, loaded beside the new one, gives the same bytes for units, uncapped and adu on the bench atoms and on 9,000 synthetic atoms with ADU, for max_g with the ceiling and for MNL (4 cases, all equal).

### Pattern key (engine/b2p/atoms.py, D-1.32)

- The rule-pattern code was already part of the atom key and the row key (V17 WP2). WP3 adds the cap: `PATTERN_CAP = 2`, `PATTERN_OTHER = "other"`, `fold_patterns(found, cap)`. Per scenario, the 2 patterns with the most lots keep their rows. The rest fold into "other", and rows that differ only in a folded pattern merge. Atoms are re-sorted by row (stable) and identical atoms merge (`group_atoms`). `found` itself is returned when no scenario exceeds the cap. A real pattern named "other" is refused. Ranking is a design choice (FOR THE TEAM LEAD item 7).
- Additivity (D-1.32): each county total per draw is unchanged by the fold (within 1e-12; the order of the sum changes), each kept pattern's row is unchanged, and "other" equals the sum of the rows it replaces.
- On the Alachua run (chk-wp1-r1) every scenario has at most 2 patterns besides '' (adu-benchmark has 2, the rest 1), so `fold_patterns` returns the AtomSet unchanged.

### Tests (engine/tests/test_chunks.py, written first; red at `ImportError: cannot import name 'PATTERN_CAP' from 'b2p.atoms'`)

- `test_block_size_is_the_fixed_contract`.
- `test_chunk_sizes_one_seven_and_whole_give_identical_bytes`: 9 blocks (8 x 4,096 + 100 atoms); chunk sizes 1, 7 and 9 blocks vs one pass, byte for byte (units, uncapped, adu).
- `test_chunks_computed_in_any_order_merge_to_the_same_bytes`: chunks of 3 blocks computed last-first, merged.
- `test_merge_refuses_a_missing_or_repeated_block`.
- `test_settled_atoms_stay_in_their_block`: only P = 1 settles; settled and dense evaluate give the same bytes. On the WP1 code (38d265d hazard.py put back in place, then restored and checked with `cmp`), it fails: `At index 24 diff: b't' != b's'`.
- `test_a_block_sum_does_not_depend_on_the_other_blocks`.
- `test_chunked_evaluate_stays_within_1e_12_of_the_dense_one` (1e-13 per county plus rounding).
- `test_chunk_blocks_must_be_a_positive_whole_number`.
- `test_a_block_with_few_settled_atoms_is_evaluated_whole`: 2% P = 0 atoms in their own row give the dense bytes; 50% drop their tiny values (row 1 smaller, row 0 byte-equal, within 1e-13).
- `test_alachua_atoms_give_identical_bytes_at_every_chunk_size` (B2P_SETTLE_RUN): 6,013 atoms, 2 blocks, chunk sizes 1 and 2.
- `test_patterns_beyond_the_cap_fold_into_other_and_totals_do_not_change`, `test_fold_is_the_identity_within_the_cap_and_refuses_a_pattern_named_other`.

Mutants (each applied alone, test run of test_chunks + test_settle + test_conformance + test_hazard, file restored and checked with `cmp`; none committed):

| mutant | result |
|---|---|
| merge in arrival order (no sort by block) | 1 failed |
| merge without the block check | 1 failed |
| P = 1 settled value without parcels | 3 failed |
| P = 1 settled atoms dropped from the block | 6 failed |
| block size 2,048 | 1 failed |
| chunk_blocks guard dropped | 1 failed |
| fold ranks by text, not lots | 1 failed |
| fold counts '' as a rule pattern | 1 failed |
| fold accepts a pattern named "other" | 1 failed |
| fold never returns the identity | 1 failed |
| SETTLE_BLOCK_SHARE 0 | 1 failed |
| SETTLE_BLOCK_SHARE 1.01 | 1 failed |

Evidence (from ROOT/worktrees/V18):

```
uv run pytest -q engine/tests/test_chunks.py engine/tests/test_monotone.py engine/tests/test_conformance.py engine/tests/test_settle.py engine/tests/test_hazard.py engine/tests/test_inspect.py engine/tests/test_atoms.py engine/tests/test_methods.py engine/tests/test_protocol.py engine/tests/test_treehash.py engine/tests/test_how_sources.py engine/tests/test_simulate.py engine/tests/test_simulate_property.py bench/tests/test_cases.py
801 passed, 16 skipped in 9.71s
B2P_SETTLE_RUN=<chk-wp1-r1 run> uv run pytest -q -s engine/tests/test_chunks.py engine/tests/test_settle.py engine/tests/test_monotone.py -k alachua
alachua atoms 6013 blocks 2
alachua atoms 6013 valid_slots 1823 p1 436 p0 1 skip 507
12 passed, 44 deselected in 46.95s
uv run ruff check .                     All checks passed!
uv run ruff format --check .            511 files already formatted
uv run mypy engine api tools bench      Success: no issues found in 114 source files
import_lint 0, call_lint 0
```

### Builder bench (NOT JUDGED; load 4.6 to 5.0)

bench/cases/hazard.py, A/B with the 38d265d hazard.py put in place, then this one (3 runs each; seconds):

| stage | before (38d265d) | after (WP3) |
|---|---|---|
| evaluate | 1.224, 1.206, 1.222 | 1.195, 1.195, 1.343 |
| evaluate dense | 1.190, 1.177, 1.212 | 1.179, 1.180, 1.182 |
| settle | 0.007 | 0.007 |
| evaluate far | 1.140, 1.137, 1.145 | 1.189, 1.188, 1.188 |
| evaluate far dense | 1.182, 1.184, 1.265 | 1.188, 1.180, 1.193 |
| evaluate mnl | 2.041, 2.054, 2.083 | 2.052, 2.401, 2.069 |

At the committed SETTLE_BLOCK_SHARE 0.05 (load 3.48 4.21 4.00; 3 runs): evaluate 1.246, 1.193, 1.204; evaluate dense 1.217, 1.223, 1.185; settle 0.008, 0.009, 0.007; evaluate far 1.206, 1.457 (outlier under load), 1.193; evaluate far dense 1.194, 1.187, 1.179; evaluate mnl 2.052, 2.127, 2.081. (The table's "after" runs used SETTLE_BLOCK_SHARE 0.10. A first version without the share went to 1.216 / 1.227 on "far", slower than dense; that is why the share exists.) With 0.05, a synthetic sweep (8,192 atoms, one valid slot, 256 draws, best of 3, settled / dense) gives 1.050 at 0% settled (the settle step alone), 1.022 at 5.1%, 0.933 at 9.5%, 0.789 at 25%, 0.567 at 49%, 0.321 at 76% and 0.168 at 94%. The dense path did not change (settle=False is V17's bytes; its timing is unchanged within noise). "far" is about 4% slower than WP1, which broke D-4.1 (item 8). The judged bench at the gate decides.

WP3 BUILT (checker pending; bench not judged)

## WP3 CHECK (project lead, 606863a): PASS

Byte identity at chunk sizes 1 to 9 and threads 1 vs 8; the default Alachua run equals 3eed204 (run.json provenance and timings only). Lead decisions: item 7 ranking accepted as a labelled design choice; item 8 keep the D-4.1 block contract and SETTLE_BLOCK_SHARE 0.05 (the judged bench decides at the gate); item 9 Miami-Dade chunk test CARRYOVER -> V24 accepted. LOW: atoms.py fold tie (equal lots) changes only which row gets the credit.

## WP3 FIX (checker LOW-1)

- `test_merge_adds_in_block_order_whatever_the_arrival_order` (engine/tests/test_chunks.py): three block sums 1e16, 1, -1e16 on one row. In block order they add to 0; in the arrival order [2, 0, 1] float addition gives 1. merge_blocks must give the block-order bytes for 4 arrival orders. Tests only.
- The checker's 2-point mutant (merge in arrival order + a set-based block check, sorted(blocks) == range) now fails: `1 failed, 61 passed, 2 skipped` (test_chunks + test_settle + test_hazard); file restored and checked with `cmp`.
- Wiring of fold_patterns: the V18 fence asks for the B7a-3 pattern key (the key and its cap), not a run path. No run path reads hazard atoms before V21 (the switch to the evaluator), and the per-draw store that keeps outputs per county x pattern x side (D-1.32 data path, D-4.4) is V23 (B9 atom table and IPC store). So fold_patterns is not wired into a run in V18; see NEXT.

## GATE (project lead, gate/V18 cb046b8): items 1-5 PASS, judged bench FAIL on AR2

Judged bench 2026-11-15 06:14-06:28 at load 1.3-3.9: alachua_simulate_1024 within noise of main b027126. hazard_evaluate, 5 quiet runs: evaluate (settle on) 1.167-1.169 s vs evaluate dense 1.154-1.157 s (+1.0% in every run); far 1.162-1.166 vs 1.155 (+0.6%); settle 0.0068 s; dense_saved_s negative in 9 of 10 runs; settled_share 0.000 (far 0.034). AR2 not met; the settle-on path cost about 0.005 s more than settle + dense when nothing settled. LEAD DECISION: perf fix round, outputs byte-identical.

## PERF FIX: settle self-gates, no-settle path equals dense

- `hazard._can_settle` (one-draw gate, before the interval bounds): for a settled atom, g_lo <= g at draw 0 <= g_hi on its best option, and z_lo, z_hi rise with g. So P = 1 needs max over valid slots of az_lo[class] + f_lo(g0) > z*, and P = 0 needs min over valid slots of az_hi[class] + f_hi(g0) < -z* (f_lo, f_hi the beta-box ends used by z_lo and z_hi). Atoms that fail both are proven unable to settle and skip `_bounds_at`. `_GATE_SLACK = 1e-6` in z keeps rounding on the safe side (more atoms pass). Cost: one draw of g for the candidate atoms. Verdicts do not change: `settle(gate=False)` is the old full pass, kept for the tests.
- `evaluate`: when the settle marks no atom (no p1, p0 or skip), it passes no settle to the blocks, so every block runs the exact dense block code (no mask, no copy, no scatter).
- Tests first (engine/tests/test_settle.py, red at `TypeError: settle() got an unexpected keyword argument 'gate'` and the call count):
  - `test_a_run_where_no_atom_can_settle_skips_the_interval_bounds`: planted all-dense run (alpha 0, ADU on); `_bounds_at` is never called (spy count 0), every block gets st None (spy on `_block_sum`), and the bytes equal settle=False.
  - `test_the_gate_bounds_only_atoms_that_can_settle_and_keeps_every_verdict`: p1, p0, skip and best equal the ungated settle byte for byte; with alpha 0 in county 1 none of county 1's atoms is bounded.
  - `test_the_one_draw_gate_never_drops_an_atom_that_would_settle`: 9 alpha levels from -90 to +90 around +/- z*; gated == ungated atom for atom (p1, p0, best).
- Mutants (applied alone, restored, `cmp`; none committed): gate refuses every atom 12 failed; gate passes every atom 2 failed (call count); f_lo/f_hi swapped 2 failed; max -> min over slots 2 failed; P = 0 side of the gate dropped 7 failed; "nothing settled -> st None" dropped 1 failed (dispatch spy).
- settle=False stays byte-identical to V17 (7b8d13a hazard.py side by side, 4 cases equal). Alachua run (chk-wp1-r1): 6,013 atoms, settle p1 436, p0 1, skip 507 unchanged; 12 alachua tests passed.

Builder bench (NOT JUDGED; load 3.5 to 4.6):

- bench/cases/hazard.py, 5 runs (seconds): evaluate 1.200, 1.208, 1.223, 1.188, 1.189 vs evaluate dense 1.205, 1.208, 1.226, 1.179, 1.180 (on/dense -0.4%, -0.05%, -0.3%, +0.7%, +0.8%; noise at this load is about 1%); settle 0.0017-0.0018 s (was 0.0068); evaluate far 1.200, 1.183, 1.230, 1.185, 1.190 vs far dense 1.239, 1.173, 1.202, 1.178, 1.186; settle far 0.008 s. Note: the script times "evaluate" first in each process, so it also carries the first-call warm-up.
- One process, every case warmed up once, 9 rounds alternating the order, settled/dense: no-settle median 0.998, min 1.0036 (settle step 0.0017 s = 0.15% of 1.16 s); far (3.4% settled) median 1.014, min 1.007. Bytes equal for the no-settle case.
- Settled-share sweep (8,192 atoms, one valid slot, 256 draws, best of 3, settled/dense): 1.013 at 0%, 0.972 at 5.1%, 0.887 at 9.5%, 0.766 at 25%, 0.546 at 49%, 0.321 at 76%, 0.173 at 94%.
- Target check: settle-on <= dense + 0.3% when nothing settles: met within noise (min +0.36%, median -0.2%; the settle step alone is +0.15%). A gain at a share of about 10%: met (0.887 at 9.5%, 0.972 at 5.1%). Still open: the bench's "far" case settles 3.4% of atoms, all blocks below SETTLE_BLOCK_SHARE, so there it pays the settle step (about +0.7%) and saves nothing. AR2 holds where atoms settle at 5% or more; below that the settle is pure cost by construction. The lead's judged re-bench decides.
- Flaky under load: `engine/tests/test_treehash.py::test_tool_check_exits_1_on_mismatch_and_write_fixes_it` and `::test_wheel_tree_hash_equals_source_tree_hash` failed once in the targeted run with `returncode=-11` (a `uv` subprocess killed by SIGSEGV); alone: `20 passed` twice.

## DONE

- WP1 interval settle + z* (ARCH-12 FA11', D-1.2): `hazard.bounds`, `hazard.z_star`, `hazard.settle`, `hazard.lane`, settle wired into `hazard.evaluate` (checker PASS 9440a26).
- WP2 ARCH-12b monotonicity tests per protocol.yaml axis and the A2-M7 conformance suite: `AXIS_FIELDS`, `G_FIELDS`, `Bounds.signs`, `registry_signs`, `STEP_AXES`, `MONOTONE_TESTS`, `settle_allowed`, `BENCH_BUDGET`, `method_lane` (checker PASS 3eed204, fix 38d265d).
- WP3 B7a-3 pattern key + chunk contract (D-4.1, D-1.32): `block_count`, `block_sums`, `merge_blocks`, `BlockSum`, `evaluate(chunk_blocks=)`, `SETTLE_BLOCK_SHARE`; `atoms.fold_patterns`, `PATTERN_CAP`, `PATTERN_OTHER` (checker PASS 606863a, fix 1870587).
- Files: engine/b2p/hazard.py, engine/b2p/atoms.py, bench/cases/hazard.py; new tests engine/tests/test_settle.py, test_monotone.py, test_conformance.py, test_chunks.py; this report; one STATUS row.
- settle=False stays byte-identical to V17 (7b8d13a); simulate.py (run path) unchanged.

## NOT DONE

- Miami-Dade chunk-size identity test (D-4.1): CARRYOVER -> V24 (Alachua only here; lead accepted).
- School switch step test (ARCH-12b): owed by the session that builds the school switch into the evaluator (FOR THE TEAM LEAD item 6).
- fold_patterns wiring into the per-draw store: V23 (B9, D-4.4); see NEXT.
- Judged bench: the lead runs it at the gate in a quiet window.

## BUGS

- WP1 test gap (checker FAIL 2385951): z-interval mutants survived -> the tests never spread beta or alpha + shock across z* -> z-side tests added (WP1 fix 1) -> `test_beta_spread_across_z_star_goes_dense_for_positive_and_negative_g`, `test_one_draw_of_alpha_or_shock_across_z_star_goes_dense`.
- WP1 block layout broke D-4.1 item 3 (settled atoms taken out of their block, bytes depended on the settle) -> found by the WP3 test first -> fixed blocks by global index, settled atoms in place -> `test_settled_atoms_stay_in_their_block`.
- WP3 first version slower than dense at a low settled share -> scatter cost -> SETTLE_BLOCK_SHARE 0.05 -> `test_a_block_with_few_settled_atoms_is_evaluated_whole`.
- Two test gaps found by the checker (AXIS_FIELDS mapping, merge arrival order) -> pinned -> `test_axis_fields_are_the_fields_draw_frame_moves`, `test_merge_adds_in_block_order_whatever_the_arrival_order`.

## BENCH

Builder timings only, all NOT JUDGED (shared, loaded Mac; see each WP). Machine: this Mac (arm64). Baseline parent: main at the merge, 6bacc69. Verdict: pending the lead's judged `make bench` in a quiet window (AR2: settle wall < dense wall saved per shard; hazard_evaluate vs main). If it confirms a regression, the change is reverted.

## NUMBERS

- Real Alachua (run chk-wp1-r1/df17a6df, V11c rules; draws synthetic, alpha and beta planted until V20): 6,013 atoms, 2 blocks, 1,823 valid slots, all certified on every axis, none varying; 4,948 valid ADU slots (lead's count); settle p1 436, p0 1, skip 507 at the test draws.
- Older run c168406b: 500 atoms, 0 valid slots (PA-17 symptom, item 3).
- Synthetic settle sweep (8,192 atoms, 256 draws, best of 3, settled / dense): 1.050 at 0%, 1.022 at 5.1%, 0.933 at 9.5%, 0.789 at 25%, 0.567 at 49%, 0.321 at 76%, 0.168 at 94%.
- Bench case (synthetic): settle 0.007 s; "far" case settled share 0.034.

## FOR THE TEAM LEAD

1. DECIDED (lead, 2026-11-15, option a; was DECISION NEEDED): ARCH-12 and the V18 fence name `simulate.py:105-132` (four-corner box, `_SETTLE_MARGIN`) and `histograms.py:223-229` (`rule_sign`, bc == 1 goes dense). Those lines settle the run path's binary feasibility counts, which have no z, so z* cannot apply there. WP1 puts the z* settle in the hazard evaluator and leaves `simulate.py` byte-identical until V21 switches the run path to the evaluator (V17 team-lead answer 4). Choose: (a) keep this; `simulate.py`'s settle and its bc == 1 rule retire with the run path at V21 (I recommend a); (b) V18 also replaces the run path's four-corner box by the per-atom derivative-sign corner (same g-margin, more lines changed, outputs stay exact counts).
2. DECIDED (lead, 2026-11-15: keep the ARCH-12 wording). TEAM NOTE: the FI-3 same-option rule is applied to P = 0 settles too, as ARCH-12 says. Mathematically a P = 0 settle only needs z_max < -z* for every valid option (no class gets units whatever the pick). That relaxation would settle more atoms; not built, ARCH-12 wording kept.
3. TEAM NOTE (PA-17 evidence): on the scratch run c168406b all 500 real Alachua atoms have 0 valid option slots (863,472 lots; missing_inputs_slots 3,602,511), so the funnel is 0 at eligible before any cost or hazard stage. Cause not traced here (V18 does not own option inputs); the settle oracle on real atoms is vacuous until those inputs exist.
4. TEAM NOTE: atoms with a valid ADU option are never settled in WP1 (their ADU hazard alpha_ADU + beta g_ADU is a second z). An ADU interval settle is possible later; not in the fence.
5. TEAM NOTE: ARCH-5 near_ties for the settle step (z margin within 1e-9 relative of z*) are not written: `hazard.evaluate` takes no Ties collector yet (V17). The z* boundary test covers the switch point.
6. FOLLOW-UP (owed by another session): the school switch is designed (D-1.20) but not built in the evaluator (`grep -rn school engine/b2p` finds nothing). ARCH-12b asks for a binary step test on it. The session that builds the school switch into b2p.hazard owes that step test, an entry in hazard.STEP_AXES and hazard.MONOTONE_TESTS; until it exists, `settle_allowed` covers only the axes that exist.
7. TEAM NOTE (design choice, WP3): D-1.32 says "<= 2 rule patterns per scenario" but not which two. `fold_patterns` keeps, per scenario, the 2 patterns with the most lots (atom parcels over every side and county; ties by pattern text) and folds the rest into "other"; '' (no rule changed the lot) is not a rule pattern and keeps its own row. On the current Alachua run every scenario has at most 2 patterns, so the fold changes nothing there. Say if you want another ranking (units, or per side).
8. TEAM NOTE (performance, WP3): WP1 took settled atoms out of the blocks and re-blocked the rest. That was faster on the bench "far" case (about 1.14 s vs dense 1.18 s, not judged) but broke D-4.1 item 3 (settled atoms stay in their block): the bytes then depended on which atoms settled, and the WP3 test `test_settled_atoms_stay_in_their_block` fails on the WP1 code (shown below). WP3 keeps settled atoms in their block. A block skips its settled atoms only when at least SETTLE_BLOCK_SHARE = 5% of it settled; below that, the scatter into the block costs more than it saves, so the block is evaluated whole. On the "far" case (3.4% settled) WP3 runs at the dense speed plus the settle step (about 1.188 s vs dense 1.18-1.19 s), about 4% slower than WP1. The gain shows from 5% settled up (0.93x at 9.5%, 0.57x at 49%, 0.17x at 94%, synthetic sweep, not judged). The judged bench at the gate decides; a confirmed regression against the 7b8d13a dense path is reverted.
9. NOT DONE (CARRYOVER -> V24, the session that stages the Miami-Dade fetch after the team lead's statewide approval): D-4.1 also asks for the chunk-size identity test on the Miami-Dade pilot. Local data is Alachua only (A3), so it ran on Alachua (2 blocks) and on synthetic atoms (9 blocks: 1, 7 and every block).

## NEXT

- Checker (project lead): re-run the WP1 tests, the mutation list above and the Alachua oracle with B2P_SETTLE_RUN; hostile inputs: alpha +/-inf, beta 0, one draw, K = 0 slots, overrides at the edge.
- Checker (project lead, Reality Checker): chunk-size byte identity on synthetic (9 blocks) and Alachua; WP3 mutants; the A/B bench.
- V23 (B9 atom table + per-draw store, D-4.4): call `b2p.atoms.fold_patterns` on the run's AtomSet before the store keeps outputs per county x pattern x side, and add the D-1.32 additivity test there (sum of pattern rows = county per draw) on the stored outputs. V21 switches the run path to `hazard.evaluate`; from then on the evaluator's block contract (D-4.1) holds for every run.
- Gate (lead, quiet window): judged `make bench`, settle wall < dense wall saved per shard (AR2), hazard_evaluate vs the main baseline; a confirmed regression is reverted.

## CHECKS

- early STEP 0, run 1 (v3/V18 at 7b8d13a, load ~70 at start; log V18-scratch/logs/step0-early.log): pytest `3 failed, 5692 passed, 2 skipped, 2 warnings in 1193.85s (0:19:53)`, then `make: *** [test] Error 1`, so the app tests and lint did not run. The 3 failures:
  - `engine/tests/test_treehash.py::test_package_accessor_is_computed_once_and_matches_the_source` and `api/tests/test_runs.py::test_a_run_job_in_a_child_process_gives_the_same_run_and_steps_as_in_process`: caused by this session. I edited `engine/b2p/hazard.py` (WP1) while run 1 was still going, so the package tree hash changed under the running tests. My mistake: no tracked file is edited during a STEP 0 run from now on.
  - `engine/tests/test_compiler_ingest_limits.py::test_a_single_line_of_a_million_spaces_and_tabs_is_ingested_in_under_a_second` (2.56 s vs 1 s): timing test under load.
  - All 3 re-run alone in a clean detached worktree at 7b8d13a (load 5.36): `3 passed, 1 warning in 20.00s`. The timing test is flaky under load (passes alone). The temporary worktree was removed after this.
- early STEP 0, run 2 (`make -k test lint` in V18 with WP1 uncommitted, nothing edited during the run; load 4.54 15.07 34.39 at start; log step0-early-2.log): pytest `5706 passed, 3 skipped, 2 warnings in 720.16s (0:12:00)`; ruff `All checks passed!`, `508 files already formatted`, mypy `Success: no issues found in 114 source files`, import and call lint, uv.lock digest and NOTICE ok. The app steps failed with `sh: vitest: command not found` / `sh: openapi-typescript: command not found`: this worktree had no `app/node_modules`. Fixed with `pnpm -C app install --frozen-lockfile --prefer-offline` (the lockfile's packages, no new dependency).
- early STEP 0, run 3 (app part and lint, load 6.92 13.70 25.53; log step0-early-3.log): `pnpm -C app test` `Test Files  57 passed (57)`, `Tests  765 passed | 20 skipped (785)`; `pnpm -C app e2e` `158 passed (55.6s)`; `make lint` exit 0, last step `lint-hex: ok`. Known items on main (W5 hash test, D2b under load) passed here.
- early STEP 0 result: GREEN (runs 2 and 3 together; run 1's failures were mine or load, see above).
- final STEP 0 (V17 MERGED; `git merge main` 6bacc69 -> 148c8b8, no conflict, only STATUS.md; `make -k test lint` at 148c8b8, load 4.13 3.63 3.79 at start, nothing edited during the run; log V18-scratch/logs/step0-final.log): pytest `5773 passed, 18 skipped, 2 warnings in 515.50s (0:08:35)`; `pnpm -C app test` `Test Files  57 passed (57)`, `Tests  765 passed | 20 skipped (785)`; `pnpm -C app e2e` `158 passed (52.5s)`; ruff `All checks passed!`, `511 files already formatted`, mypy `Success: no issues found in 114 source files`, import and call lint, uv.lock digest and NOTICE ok, `lint-hex: ok`; `EXIT 0`. GREEN; the known items on main (W5 hash test, D2b, figma links-d1 and w6) did not fail here.
- Gate items: WP1, WP2, WP3 checker PASS (9440a26, 3eed204, 606863a; fixes 38d265d, 1870587); make test lint green; make bench: pending, run by the lead in a quiet window.
- after the perf fix (8a3619e; load 4.10 3.94 3.70 at start; nothing edited during the run; log V18-scratch/logs/step0-perf.log): pytest `1 failed, 5775 passed, 18 skipped, 2 warnings in 659.70s (0:10:59)`. The one failure is `engine/tests/test_layer_income_limits.py::test_failed_fetch_keeps_the_old_data`: `income-limits-fhfc.pdf: reading took longer than 30.0 seconds` (a time cap under load, nothing to do with V18). Alone: `1 passed in 1.49s`, so it is flaky under load. Lint in the same run: ruff `All checks passed!`, `511 files already formatted`, mypy `Success: no issues found in 114 source files`, import and call lint, NOTICE and `lint-hex: ok`. make stopped the test target after pytest, so the app part ran alone afterwards: `pnpm -C app test` `Test Files  57 passed (57)`, `Tests  765 passed | 20 skipped (785)`; `pnpm -C app e2e` `158 passed (54.8s)`. Result: GREEN apart from the one load-flaky time cap.
- Gate items after the perf fix: WP1-WP3 checker PASS; make test lint green (above); make bench: the lead's judged re-bench in a quiet window.

SKILLS USED: caveman, superpowers:test-driven-development, superpowers:verification-before-completion (evidence in each WP section)

READY: unblocks V19 (gate pending: judged bench in quiet window)
