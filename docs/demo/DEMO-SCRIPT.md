# Bill2Parcel demo script and proof-points slide (draft)

This is the demo script of design decision D-3.11: the zero-pass branch first, the fallback path, and the text of the proof-points slide. Session F7 drafted it at the project lead's request on 2026-11-23 from main 3c9e3f79; the deck and the video stay team-lead items (TL-2, TL-3). Every number names the committed file it comes from; a number no file gives reads NOT STATED, and the script adds no number of its own.

## Rules for the whole demo

- The engine computes every number; the language model only drafts rules, and a person reviews each one (`README.md` scope block).
- The demo replays reviewed rules and recorded model answers. It never compiles live and needs no UF account (D-3.11; the no-LLM CI job, `.github/workflows/ci.yml`).
- The script never opens on compiler precision. Precision and recall always appear together, with their counts (D-3.11, FI-36).
- Every number shown is Alachua County only (county 11, FIPS 12001) and DIAGNOSTIC until the pre-registered backtest is read (`docs/MODEL_AND_ASSUMPTIONS.md` line 5).
- The site shows only published runs and names the run on every results page (run hash, seed, engine version).

## Which branch

The **zero-pass branch** is the one to rehearse. No county has a passed backtest: the 2.x backtest is held for the sealed statewide read (team lead 2026-11-22), so every results page shows "Baseline: backtest held for the sealed statewide read" (`app/src/api/vocab.ts`, `backtest_not_run`), and the map shows no pass colour (D-1.10). The passed branch is a variant for after the sealed read and is not written here.

## Zero-pass branch, beat by beat

1. **Open on the gate diagnosis.** On the results page of the published Alachua run, point to the stamp "Baseline: backtest held for the sealed statewide read" and say what it means: the model has not yet been checked against held-out years, so no number on the page is called accurate.
2. **The shift, as visible text in the first panel.** Read the chance line the page prints for the demo county: the share of the 1,024 simulated futures in which the bill adds more than the pre-registered threshold T. The value is read off the page on stage; this script does not state it (NOT STATED: no committed file records it for the published run).
3. **The headline, with its range and its label.** Reference run 08d346a2 (`docs/MODEL_AND_ASSUMPTIONS.md`, section 4 table): the missing-middle benchmark adds 4,345.7 permits over five years, bill minus today, 80% interval 808.8 to 6,381.0. Say the label with it: the demand ceiling caps today or the bill in 80.9% of draws, so this headline measures household demand, not what the parcels could supply. If the published run is not 08d346a2, read the numbers from the published run's page instead.
4. **Trace one number to its clause.** Open the "why" page. The Live Local clause ledger says 28 of 76 clauses are modelled (`docs/method.md` line 1208, `rules/livelocal-clause-ledger.md`). Click one modelled clause and show its verbatim quote and its rule.
5. **The reviewed-rule replay (the high point).** Show the review in `rules/livelocal.yaml`: 113 rules read `status: approved` and 15 `status: rejected` (count of `status:` lines in the file), then replay the compiler offline: `make compiler-eval` reads the committed recordings with a fake provider and calls no endpoint (`docs/method.md`, compiler evaluation paragraph).
6. **The compiler evaluation, with its counts.** Live Local: 91 proposed, 119 gold, 16 matched; precision 0.1758, recall 0.1345; citation accuracy 1.0 (`docs/method.md` lines 1004-1005). The 95% Wilson intervals of precision and recall: NOT STATED in a committed file. Say it plainly: the model drafts, a person reviews, and only reviewed rules run.
7. **What the tool cannot say.** Open the "what the tool cannot say" list on the same page and read two lines from it.
8. **Reproduce it yourself.** `make reproduce-sample` builds a synthetic store, runs, calibrates and reproduces it with no data download; `make judge-walk` repeats the whole judge path on a fresh clone (`README.md`).

## Fallback path

If `rules/livelocal.yaml` were not approved, the demo would run the ADU benchmark instead (D-1.28 rules, no Live Local and no compile step), with the same gate-diagnosis opening. Today `rules/livelocal.yaml` holds 113 approved and 15 rejected rules, so the fallback is not needed; keep it rehearsed.

## Proof-points slide (text)

Title: **What you can check yourself**

- Every rule quotes its clause, and a person reviewed it before it ran: in `rules/livelocal.yaml`, 113 approved and 15 rejected.
- Live Local: 28 of 76 clauses modelled, the rest named as not modelled (`rules/livelocal-clause-ledger.md`).
- The compiler drafts; its evaluation is published with counts: 16 of 91 proposals matched 119 gold rules, citation accuracy 1.0 (`evidence/compiler-accuracy.json`, `make compiler-eval`).
- Every data source is locked by sha256 and licence (`data.lock`, `b2p data verify`, `NOTICE`).
- Every run reproduces from its manifest (`make reproduce RUN=<id>`; `make reproduce-sample` with no data).
- The judged site checks every file against `publish.json` and refuses one that does not match.
- No result is called accurate before the pre-registered backtest is read; until then every page says so.

The slide names no other tool or team (D-3.11).
