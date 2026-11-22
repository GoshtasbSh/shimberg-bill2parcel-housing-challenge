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

BLOCKED: waiting for the lead's answers to Q1 to Q6 before WP1 code
