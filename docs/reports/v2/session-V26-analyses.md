# Session V26-analyses report: the run lists its Sobol analysis (F7 analyses helper)

This report covers branch v3/V26-analyses (from main 594ccd5, after F7 and V26-sobol merged). Session V26-sobol wrote it at the lead's word (2026-11-22): build the analyses ref helper on a fresh branch from main, with the lead's four conditions, and add the beta-0 by-construction sentence to the sensitivity record.

## Built (tests first)
- `b2p.runs.add_analysis(run, analysis_id) -> bool`: lists "id@semver" (b2p.analyses.ref) in the finished run's manifest.json.
  - Lead condition 1, atomic rewrite under a lock: exclusive flock on manifest.json itself (no new file in the run folder), re-taken when another writer replaced the file while this one waited; written whole by b2p.io.atomic_write (temp file, fsync, os.replace, mode kept).
  - Only the analyses list changes, in registry order, deduplicated, in the run's own byte form (canonical_bytes). False and no write when listed already.
  - Refused and left as it is: an unregistered id (KeyError, nothing opened), a damaged manifest, a symbolic link.
- `run_sensitivity` calls it after the record is stored, and on a cache hit (a record made before the helper gets listed).
- Record label (lead's words): "at beta 0 the option's cost and finance inputs do not enter the outcome, so their indices are 0 by construction". BETA0_LABEL stays.
- API: the sensitivity job result carries `notice` (REPUBLISH: "This run is published. The site does not show the new analysis until you publish the run again.") when the run is the project's published run (lead condition 4). publish.py does not ship manifest.analyses or the record today, so the notice is about a later publish that does.

## Tests
- `engine/tests/test_v26_analyses_ref.py` (16): added once and nothing else changes (bytes = canonical form); registry order; run_hash, run_id, outputs and fingerprint unchanged and the reuse check reads the same verdict (condition 2); reproduce still matches after the append (condition 3); 12 concurrent adders keep every ref, no temp left; mode kept; unregistered, damaged, symlinked refused untouched; the job lists its analysis; lead extras: after a beta sweep, publish.run_payload (sweep and place-unit sha checks) gives the same bytes after the append; a refused job (bad addendum, model refusal, another addendum under the same version) leaves the manifest byte for byte (mutant: append moved to the job's start, 3 of 3 fail).
- Checker gaps (Sonnet checker of 095ca64+b8dd9fc, no real bug; lead 2026-11-22), tests only:
  - a record whose store() fails leaves the manifest byte for byte; mutant "add_analysis before analyses.store" fails it 5 of 5 runs;
  - a deterministic inode race: writer B opens the manifest and waits on its lock while writer A replaces the file (A's write starts B and waits until B reaches flock); B must re-lock the new file, so both refs stay; mutant "no inode re-check" fails it 5 of 5 runs (the old 12-thread test alone caught it 2 of 3).
- `test_v26_sensitivity.py`: the new label is in the record.
- `api/tests/test_v26_sensitivity_api.py`: a published run's job result has the notice; an unpublished run's result is unchanged.
- Runs: runs, v21_run_v2, analyses, publish, publish_run, reuse, reuse_fingerprint, the V26 engine and API tests, api test_runs: 334 passed, 1 skipped; ruff, format, mypy (engine, api) clean; `b2p schemas export` gives no change (no model changed).

## Found on main (not fixed here)
- `reuse.verify_run_folder` refuses the synthetic 2.x run of test_v26_sensitivity on main 594ccd5 with "its numeric fingerprint lists other outputs": the fingerprint has 8 files, the manifest outputs 15 (atoms/12001.parquet, atoms/replay.json, deterministic/..., places.parquet are not fingerprinted). So an identical 2.x run published twice is refused at reuse instead of reused. Owner: the lead decides (numprint or reuse).

- Fixed at the lead's go (2026-11-22, tests first): publish.run_payload's run.json `run` now carries `"analyses": list(manifest.analyses)` (one line). test_publish_run pins it; test_v26_analyses_ref checks the published run.json lists the Sobol ref after the append and nothing else in the payload changes. The app side was already tested (source.test.ts: parse, absent reads []; pages.test.tsx: the Reproduce page shows the run's list): 47 passed. Publish, publish_run, publish_rules, analyses_ref and all api tests: 681 passed, 1 skipped. Expect a small conflict with V27's publish.py PII work.

## NOT DONE
- Full make test lint (lock). Judged numbers: none (no hot path changed; add_analysis runs once per job).

### TEAM LEAD REVIEW
| Item | Value | Status |
|---|---|---|
| Lock | exclusive flock on manifest.json, inode re-check | design choice |
| Notice text | REPUBLISH sentence above | design choice, lead to confirm |
| BY_CONSTRUCTION label | lead's words 2026-11-22 | lead decision |

graphify: 5 queries. 5: callers of add_analysis and analyses.store (add_analysis node and its calls found; confirmed the job is its only caller). 4: readers of run_payload and run.json (3 nodes, thin; grep found the pinning test and the app parse test). 1: run manifest lock and publish state (schema nodes only, not useful; grep found the locks). 2: callers of run_sensitivity and _sensitivity_work (cli main, publish.run_payload, run_sweep: confirmed the append sits only on the job path). 3: readers of RunManifest.analyses (3 nodes, incomplete; grep then found the app's Reproduce page and the publish gap above).

READY: unblocks the lead's check of v3/V26-analyses (F7 analyses helper)
