# Session V25b report: layer-variant runs (A1-4)

This report covers RUNBOOK-v2 session V25b, which lets a run change its layer set by creating a new variant run instead of editing a published run. It is written by the session that ran V21 and was assigned V25b by the project lead on 2026-11-22. This first part is PREP: the plan and the questions for the lead before any WP1 code.

## Sources read

- RUNBOOK-v2 "### V25b" (panel/run-2026-10-16/RUNBOOK-v2.md:625).
- AMENDMENT-A1 A1-4 (14-amendment-A1/AMENDMENT-A1.md:137-178). Its three tests: (1) a variant's run_hash differs from its parent's only by the layer set; (2) removing then re-adding a layer reproduces the parent byte for byte; (3) a layer with no fallback is refused.
- The A2 addendum in the same RUNBOOK block: the axis is layers | methods, exactly one axis per variant, and every variant is appended to runs/index.json with its parent run_hash.
- STATUS row "V25b venue": HYBRID, with WP1 on NAVIGATOR. The lead overrides WP1 to Claude, this session, on 2026-11-22.
- Code on main 5f36a99: engine/b2p/runhash.py, runs.py (`_layer_inputs`, the identity at about line 1049), parcels_view.py (`parcels_sql(views, ...)`), parcels.py (the joins), manifests.py (`is_active`).

## What the code already gives

- **Absent layers are already safe.** `parcels_sql(views, counties)` replaces an absent layer view with a typed empty stand-in, so the layer's columns are NULL and the row count never changes. Disabling a view-level layer can therefore reuse this path: the variant passes the view set minus the disabled layer's views. The store is not rebuilt and no file in the data folder is written.
- **What the identity holds today.** It holds "files" (each active layer's snapshot sha, role `layer_snapshot`, among the other inputs) and "settings". There is no layer-set field, no variant code, and no runs/index.json in engine/, cli.py or api/.
- **The joined layers are not view-level.** zoning-verified, zoning-proxy, flood-nfhl, transit, ACSC and the other spatial layers are merged at store build into store/parcel_joins (parcels.py). Disabling one of them needs a read-time rule on the joined columns, not just a view swap. Example: zoning_source "verified" falls back to the parcel's proxy class.
- **Some layers are read outside the parcels view.** fees.py and insurance.py open their own views (impact_fees, nfip_policies, oir_premiums). The variant view set must reach them too.

## Plan

**WP1 (engine and CLI, this branch v3/V25b, Alachua only).**

1. **Tests first** (engine/tests/test_v25b_variant.py), covering the three A1-4 tests, the mirrored A2 tests and the refusals:
   - The variant identity equals the parent's except one added `settings.layers_off` list. A parent with no disabled layer keeps its present run_hash, so no existing run moves.
   - Disable then re-enable gives the parent's run_hash and reuses the parent folder; a fresh run with the same layer set is byte-identical.
   - A layer whose manifest declares no fallback is refused, with the reason.
   - An unknown id, a proposed layer, and a variant that changes two axes at once are refused.
   - For the methods axis: the hash differs only by the methods map; switching back reproduces the parent; an unregistered or uncited method id is refused.
2. **Manifest field.** Each layer manifest gets `fallback: {kind, label}` or `fallback: none` with a reason. The schema is layer-manifest.schema.json.
3. **The variant run.** `b2p run variant --parent <run> (--layers -<id>[,+<id>] | --method <slot>=<id>)` reads the parent's run.json (rules, assumptions, seed, draws, counties, fitted files). It refuses a parent whose inputs changed since it ran, then runs the same pipeline with the disabled layers' fallbacks applied:
   - view-level layers by the view set;
   - joined layers by a read-time column rule.
   The variant is written as its own run folder, and a row is appended to <runs>/index.json (run_id, parent run_hash, variant_kind, axis change). The append is atomic, under a lock.
4. **`b2p data add|remove|disable <id>`.** See Q1.
5. **User layers.** `b2p data add <manifest>` validates source URL, access date, licence and the assumption key it feeds. The V03 licence gate keeps redistribution-forbidden layers out of exports, unchanged.
6. **Bench.** Variant wall time on Alachua against a full run of the same parent. The variant should cost about one run. Any regression of the normal run path is reverted.

**WP2** (API route and delta Figure) follows after the lead's answers. It is kernel (Claude) by the venue row.

## Questions for the lead (TEAM LEAD)

1. **Q1. What `b2p data remove|disable` do.** A1-4 says a layer change never edits a published run. Proposal:
   - `disable <id>` and `remove <id>` write nothing in data/. `remove` is `disable` for runs; the data files are kept, and deleting files stays a manual `b2p data` cleanup.
   - Both only print the `b2p run variant` command to run.
   - `add <manifest>` validates the manifest and copies it into layers/user/<id>/ in the repo checkout.
   - Is that right, or should `disable` keep a persistent layer set in the workspace for the Data screen (V28b)?
2. **Q2. The fallback table.** It is a design choice, labelled estimate. Proposed:

| Layer | Fallback when disabled | Stamp on the variant |
|---|---|---|
| zoning-verified | proxy class (zoning_source proxy) | "zoning-verified disabled: proxy zoning" |
| flood-nfhl | no flood exclusion; flood cost NULL as today without the layer | "flood layer disabled: no flood exclusion" |
| transit-gtfs, transit-ntad | no stops, so no transit bonus or TOD class | "transit disabled: no transit options" |
| impact-fees | fees missing, so fee_complete false (D-1.20, never filled) | "fees layer disabled: fees not included" |
| acsc-boundaries | not in an ACSC | "ACSC layer disabled" |
| nfip-policies, oir-premiums | insurance NULL, flagged | "insurance layer disabled" |
| parcels-fgio, nal-dor, counties-census, places-census, permits-bps, construction-cost-bps, bebr-projections, rents-acs, millage-dor | none: refused | none |

   The reason for the last row is that these define the parcels, the fit, the cost or the ceiling.
3. **Q3. The fitted file.** A variant reuses the parent's fitted file, with the alphas fit on the full layer set, and does not refit. It is a data sensitivity of the bill's change only. Confirm that.
4. **Q4. The hash shape.** The layer set enters the identity as `settings.layers_off` (sorted ids), present only when non-empty. The parent's `files` list stays the same, so the hashes differ by that one field and the existing run hashes do not move. Do you prefer instead that the disabled layers' `layer_snapshot` entries are dropped from `files`?
5. **Q5. The methods axis in WP1.** Should WP1 also take `--method <slot>=<id>`, with the mirrored tests, or only the layers axis now? A2 says that methods with monotone_in_z false run only in the job lane, so smooth_max@2.0.0 (the default) would put every methods variant in the job lane.
6. **Q6. The checker.** The RUNBOOK names Model QA Specialist. Will the lead run it after WP1, in a detached copy and on Sonnet as usual?

No download, no full suite, no lock. Real data is Alachua only.


## Lead answers (2026-11-22)

- Q1 approved, with one finding: see "Open question" below.
- Q2: the table is approved as listed, and every fallback is stamped.
- Q3: no refit. The variant carries the label "data sensitivity of the bill's change, fit held at the parent's data".
- Q4: the layer set goes in `settings.layers_off`, only when the set is not empty.
- Q5: WP1 covers layers only; the `--method` axis moves to WP2.
- Q6: the lead runs a Sonnet checker in a detached copy.

## WP1: built (layers axis)

What changed:
- **engine/b2p/layerset.py (new).** It holds the layer set (`check`, `changed`), the fallbacks read from the manifests, the column fallbacks (`apply`), the hidden views and the stamps.
  - A layer turned off reads as if the store had been built without it, so no store is rebuilt and nothing is written in data/.
  - zoning-verified falls back to each parcel's `zoning_proxy_class` from parcel_joins, matched by (co_no, parcel_id). zoning_source becomes "proxy" or NULL and zoning_code NULL, as `parcels._zoning` writes with no verified polygon.
  - flood-nfhl, transit-gtfs, transit-ntad and acsc-boundaries read their joined columns as NULL. The transit-ntad basis columns read "no transit-ntad data", as the build writes.
  - impact-fees, nfip-policies and oir-premiums hide their views from `read_fee_rows` and `read_insurance`.
- **Manifests.**
  - A `fallback: {kind, text}` field on LayerManifest. It is declared on the 8 fallback layers and the 9 refused layers, exactly the lead's Q2 table; text is the stamp or the refusal reason.
  - A layer with no field is refused with "declares no fallback".
  - `write_manifest` omits an absent fallback, so the other 14 manifests keep their bytes.
  - layer-manifest.schema.json and run-manifest.schema.json were re-exported.
- **pipeline.RunSettings.layers_off.**
  - It is checked at construction and hashed into the deterministic settings only when not empty, the same pattern as reference_arm.
  - The chunk computes on the fallback table, but hashes and returns the table as read. So the parcels input hash and the reuse check of a variant stay valid.
- **runs.run_simulation(layers_off=, variant_of=).**
  - `settings.layers_off` enters the run identity only when not empty.
  - Every stamp is a `label:` line in run.log. On a 2.x run the stamps are also in the notes shown beside every headline (state rows `fit_notes`, the publish bundle).
  - `manifest.layer_variant` = {parent, layers_off, labels} is written only on a variant.
  - reproduce re-runs a variant with its own layer set.
- **runs.run_variant(parent, change).**
  - Same rules, assumptions, seed, draws, counties, chunk and fitted files as the parent, with no refit.
  - It refuses a parent whose inputs changed since it ran.
  - It writes next to the parent and appends {run_id, parent_run_hash, variant_kind "layers", change, layers_off} to <runs>/index.json, under a lock, by atomic write. An equal row is not added twice.
  - A change back to the parent's set returns the parent's folder (same run_hash, reused, never edited).
- **CLI.**
  - `b2p run variant --parent <run> --layers=-<id>[,+<id>]`. Write `--layers=`, so argparse does not read the leading minus as an option.
  - `b2p data disable <id>`: stateless; it prints the fallback and the variant command, or refuses with the reason.
  - `b2p data add --user --from <form>`: validates source URL (required), access date, the assumption key it feeds (it must be a key of the active set) and the V03 licence gate. It copies the manifest plus the form to layers/user/<id>/.

### Tests (written first, seen failing: ImportError on b2p.layerset, then 8 CLI failures)

engine/tests/test_v25b_variant.py has 30 tests, all passing:
- the three A1-4 tests:
  - the variant identity equals the parent's except `settings.layers_off`, captured at run_hash;
  - `+zoning-verified` returns the parent folder, and every parent file is byte-identical before and after;
  - a no-fallback layer is refused with its reason and writes nothing;
- a fresh run with the same layer set gives the same run id and byte-identical output files (manifest.json, run.json and run.log hold timings);
- the variant changes outputs on the synthetic store;
- manifest, run.log and index.json records;
- the fallback columns, typed NULLs and the proxy rule;
- the refusals: unknown, undeclared, no sign, already in that state;
- the CLI and the user-layer refusals: no URL, no date, unknown key, NonCommercial licence.

Neighbour files run: test_registry, test_manifests, test_runhash, test_reuse, test_reuse_fingerprint, test_insurance, test_fees, test_cli, test_cli_run, test_cli_imports, test_call_lint, test_notice, test_datalock, all test_layer_*, and api test_openapi. 831 passed and 1 failed. The failure was the committed manifest bytes; it was fixed and those files rerun (83 passed). The final subset after formatting: 201 passed. mypy engine: clean. ruff on the changed files: clean. No full suite, no lock.

### Real Alachua (DIAGNOSTIC, builder machine, not judged)

- Parent `5f3449b6` (2.x, fitted f3349e13, 1,024 draws, seed 42): missing-middle and transit both 246.2, 80% interval 0.0 to 2,663.5 and 0.0 to 2,223.7.
- Variant `e0c693a0` (`--layers=-zoning-verified`, proxy zoning everywhere): missing-middle and transit both 110.9, 0.0 to 2,717.2 and 0.0 to 2,207.2. adu, fees and parking 0.0 on both.
- The data sensitivity of verified zoning on the headline is therefore -135.2 homes. This is the median of each run, not the paired difference; the paired-difference delta Figure is WP2.

### Bench (builder, NOT judged; load 14 to 70)

- Variant wall 28.48 s (inside 26.34 s) against its parent's full run 28.78 s. A variant costs about one run plus one parcels read for the zoning proxy class.
- Normal path, 3 alternating pairs of branch against main (the same engine as main 5f36a99, run in the V21-stale tree): total 25.7 vs 23.2 s, 41.8 vs 34.3 s and 26.9 vs 23.7 s.
- The difference is spread evenly over every deterministic stage (today, funnel and table, write: about 1.5x), including stages this change does not touch, while the hazard stage was faster on the branch in pair 1.
- The normal path adds only `layerset.check(())`, an empty `hidden_views` and `if off` branches. I read it as load noise, but it is not proven.
- The lead's quiet judged A/B decides. If it confirms a regression, I bisect and revert.

### Open question for the lead (Q7)

**Q7. `b2p data remove` already exists.** It is the Session 02 registry command: it deletes layers/<id>/ and its index entry (data stays), and engine/tests/test_registry.py tests it. The Q1 answer ("remove = disable for runs") assumed a new command. I left `remove` unchanged and added `disable` for the variant behaviour. Options:
- (a) keep both: remove stays the registry delete, disable is the variant command;
- (b) make remove print the disable message and move the registry delete to a new name.

Recommendation: (a).

### Limits (honest)

- A user layer added with `--user` is validated and registered in layers/user/, but no engine step reads it yet. The layer index scans layers/*/ only, so it does not reach runs. Feeding its assumption key into a run is later work: WP2, or V28b with the Data screen.
- The stamps reach the Figures through the existing 2.x notes channel and the run.log labels. A dedicated Figure field and the delta Figure are WP2.
- docs/method.md has no variant section yet; it is added with WP2.

### TEAM LEAD REVIEW

| Item | Value | Status | Source |
|---|---|---|---|
| Fallback table (8 layers with a fallback, 9 refused) | as in each layers/<id>/manifest.yaml `fallback` | estimate, design choice | lead decision Q2, 2026-11-22; A1-4 |
| No refit in a variant | the parent's fitted file | estimate, design choice | lead decision Q3 |
| Variant label | "data sensitivity of the bill's change, not a policy effect; fit held at the parent's data" | wording | lead Q3, A1-4 |
| Hash shape | settings.layers_off only when not empty | design choice | lead decision Q4 |
| CLI stateless | disable and remove write nothing in data/ | design choice | lead decision Q1 (see Q7) |

## After 9a8ce68 (lead, 2026-11-22)

**Q7 decided: option (b), to match A1-4.** `b2p data remove <id>` now acts as disable: stateless, writes nothing, prints the fallback and the variant command, and refuses a no-fallback layer. The Session 02 registry delete is renamed `b2p data unregister <id>`. Its CLI test moved in test_registry, and docs/data.md and the layers/index.yaml comment were updated.
- The function `registry.remove_layer` keeps its name: the API route DELETE /api/layers/{id} (api/b2p_api/layers.py) calls it, and the API is WP2 and V28b's.
- The new test was written first and runs on a copy of layers/.
- **Incident:** its first red run used the repo layers/ with the old remove, which deleted the worktree's layers/flood-nfhl. It was restored from HEAD at once (git checkout), and nothing was committed in that state.

**Perf check (lead: cProfile, main against branch, back to back, one Alachua 2.x run each):**

| Run | total (run.log) | function calls | load |
|---|---|---|---|
| main 1 | 42.9 s | 4,654,718 | 30 |
| branch 1 | 37.3 s | 4,706,828 | 50 |
| main 2 | 33.7 s | 4,660,482 | 55 |
| branch 2 | 26.2 s | 4,709,386 | 41 |
| branch after fix | 27.9 s | 4,668,824 | 20 |

- Finding: `layerset.check(())` loaded all 31 layer manifests even with no layer off. That is 31 extra `load_layer` calls per run, 0.03 to 0.06 s, and about 50,000 calls.
- Fix: check returns at once on an empty set. Test `test_an_empty_layer_set_reads_no_manifest` was written first and failed. After the fix, load_layer is back to 31 (the same as main) and the calls are within about 10,000 of main.
- Nothing else in layerset runs per chunk (check, labels and hidden_views are called once per run, and apply only when a layer is off).
- Import time of b2p.runs, main against branch, 3 pairs: 1.25/1.72, 1.89/2.40 and 2.74/2.87 s, at a load where the same command varies by 1.5 s. That is noise.
- Under cProfile the branch was faster in both pairs, so the earlier uniform 1.5x is load, not code. The lead's quiet A/B is still the judge.

Tests after this part: test_v25b_variant 32, plus test_registry, test_cli and test_manifests: 103 passed. ruff and mypy engine clean.

BLOCKED: waiting for the lead's Sonnet checker on WP1 (layers axis) before WP2
