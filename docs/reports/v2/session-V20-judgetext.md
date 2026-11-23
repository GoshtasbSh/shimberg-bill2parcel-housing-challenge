# Session V20-judgetext: judge-facing text against the code

This report covers the lead's request of 2026-11-22. Part 1 adds the three method.md omissions left by V20-docaudit. Part 2 audits README.md, docs/DEPLOY.md, the app's How it works and Reproduce pages, and the glossary (engine/b2p/vocab.yaml) against the code and docs/method.md, fixing stale text with pin tests first. Branch v3/V20-judgetext from main 6fb04ee7. V23's label work (single-county wording, rounding, bill titles) was not touched.

## Part 1: three omissions added to method.md

| item | text added | code |
|---|---|---|
| manifest input role `state_pack` | the active state pack (loan taxes, deed stamps, county list), hashed from the parsed bytes | runs.py:873-880 |
| calibrate refusal | "the store's demand ceiling changed since the run, so its ceiling window is not known; make a new run first" | calibrate.py:129-138 (CalibrateError) |
| rounding-noise snap | values within rqmc.sign_tol of 0 (1e-9 x max(1, largest abs today)) are written as exactly 0.0 | aggregate.py:168-177, rqmc.py:68-73 |

The pin test is test_v20_docaudit::test_the_three_omissions_are_documented. It failed first and passes now.

## Part 2: audit

Three read-only Sonnet agents covered README with DEPLOY, the app pages, and the vocab; I then re-verified every mismatch at its source.

| text | claims | MATCH | MISMATCH | other |
|---|---|---|---|---|
| README.md and docs/DEPLOY.md | about 95 | about 84 | 4 | about 8 unverifiable (commit shas, test counts, timings, external URLs, absence claims) |
| app How it works and Reproduce (production text) | about 38 | 33 | 3 soft (overclaims) | 2 unverifiable (a scope claim; a report-gated feature) |
| vocab.yaml (69 entries) | 69 | about 38 | 3 | 12 schema-only (no code sets the id yet), 6 unused |

The generated vocab.ts and glossary.md were in sync with the yaml before the edit, and they are regenerated after it.

## Fixed (each pinned by engine/tests/test_v20_judgetext.py, written first, 5 tests red then green)

| # | place | old | code (truth) | new |
|---|---|---|---|---|
| 1 | README:60 | `uv run b2p data fetch parcels-fgio` works after unzipping | the layer refuses an empty B2P_FGIO_GDB (layers/parcels-fgio/fetch.py:72-74); only make sets it (Makefile:155) | `make fetch-sample`, or the direct command with B2P_FGIO_GDB set |
| 2 | README:92 | fetch-sample runs `b2p data fetch --all --counties 11` | Makefile:160 adds `--sample` (the over-100 MB skip) | quoted exactly, with what --sample does |
| 3 | README:152 | the API is "bound to 127.0.0.1 only" | 127.0.0.1 by default; B2P_API_HOST, with a non-loopback bind refused unless login, TLS and a public origin are set (app.py:323, exposure.py:147-171) | stated |
| 4 | DEPLOY:105 | "`--out` must be an absolute path" | only a `..` part, a symlink or a file there is refused (runs.py:296-305) | stated |
| 5 | app how-it-works registryNote | "No retired formula can be registered." | a text deny-list backed by review and oracle tests (methods.py:585-590) | "Known retired formulas are refused at registration (a text check backed by review and oracle tests)." |
| 6 | app reproduce sampleNote | "downloads nothing" | it downloads no data; uv may sync packages | "downloads no data" |
| 7 | vocab badge rail_only | "only rail and bus rapid transit stations count" | HUB_MODES = rail, tram/streetcar/light rail, subway/metro; BRT is not counted (transit_classes.py:70-74, D-1.37) | "only rail, light rail (tram, streetcar) and subway stations count ...; bus rapid transit and bus stop frequency could not be checked" |
| 8 | vocab map not_passed | "did not pass (or has not run)" | the pattern only for a backtest that ran and failed; not run has its own words (mapspec.ts:156-158, 209) | "ran and did not pass ... (a backtest not run yet has its own words)" |
| 9 | vocab stamp method_variant_not_backtested | "only the default is checked against past permits" | no method is backtested yet (hazard.py:610-612); the check is registered for the default | "only the default is the method the past-permits check is registered for" |

Generated: app/src/api/vocab.ts and docs/glossary.md via `uv run python tools/vocab_gen.py` from this worktree, without -I. b2p imports from this worktree, and main's git status stayed clean.

## Not fixed (for the lead)

- vocab map about_zero: the gloss says "the measured change rounds to zero homes". The label also names the whole "zero" outcome class, where the 80% interval crosses 0 (mapspec.ts:150, 208). This is rounding and outcome-class wording, part of V23's label work, so it is left to V23.
- Figma frame copy, pinned by app/e2e/figma/allowances.json, keeps the old wording. It shows only in the figma mode:
  - figmaHow.ts:51 "No retired formula can be registered.";
  - RulesSpecimen.tsx:25 "major transit stops (rail, bus rapid transit)", which repeats the BRT overclaim.
  - Changing them needs a Figma frame update and new allowances.
- 12 vocab ids are set by no code yet (tier_1 to tier_3, mostly_pooled, count_predictive, bill_direction, zoning_today_not_found and others). Their glosses follow the design (D-3.18, D-3.17). 6 ids are unused. Nothing is wrong with them, but they are listed in case any should be dropped.
- Unverifiable items: commit shas, test counts and timings in README and DEPLOY; external terms URLs; the Reproduce title's "every number on this site" scope claim.

## Tests

- test_v20_judgetext 5 and test_v20_docaudit 6, both red first.
- With test_vocab (the generated-files check), test_readme_targets, test_proxy_gloss, test_make_docs, transit_classes, cli_providers, test_states and api test_walkthrough: 161 passed.
- make_docs --check exits 0 and ruff is clean.
- Not run: the app's vitest, because this worktree has no app/node_modules. app/src/pages/public/pages.test.tsx reads REPRO.sampleNote by its constant and checks "synthetic" and "not this run's", both still present.

## FOR THE TEAM LEAD

- graphify: 1 query ("how it works page reproduce page content glossary vocab judge"). It found HowItWorks.tsx, Reproduce.tsx, figmaHow and figmaRepro, the vocab, and the results pages, and those were the audit scope. Everything else was found with git grep.

## NEXT

- The full make test lint, with vitest, under worktrees/.fulltest.lock before merge.

READY: unblocks V20-judgetext-merge
