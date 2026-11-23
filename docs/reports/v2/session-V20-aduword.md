# Session V20-aduword: a negative ADU line says so in plain words

This report covers the lead's request of 2026-11-22, after the ADU sign check showed no regression: when a scenario's ADU line (bill minus today, D-1.41) is below 0, the output says so and why. Branch v3/V20-aduword from main ecd17ed. No number changes.

## Where the ADU line prints (checked)

- Run summary, runs.summary_lines (`b2p run simulate` and run.log): the only place the ADU number is printed as text. It is changed here.
- adu.json (AduResult): the number and its fixed `units_basis` and `label` literals. It is unchanged, so its schema, bytes and hashes stay the same. The wording lives in the summary and the glossary, not in the stored result.
- Figure and county lines: the ADU result carries only the badge `adu_response_estimate` into a Figure, with no ADU number. Unchanged.
- App: app/src shows only that badge's vocab label, with no ADU number anywhere. Unchanged, apart from the new generated vocab.ts entry.
- Glossary: docs/glossary.md is generated from engine/b2p/vocab.yaml and gains the new term.

## What changed (53dbeb9)

- engine/b2p/vocab.yaml has a new term, terms.adu_fewer_than_today: label "fewer ADUs than today", gloss "the bill minus today is below 0: redevelopment the bill makes likelier takes lots that would have added an ADU (D-1.41 competing risk), or the bill lowers ADU margins".
- runs.summary_lines appends ", <label>: <gloss>" to an ADU line whose median is below 0. A zero or positive median, or a row with no estimate, prints exactly as before.
- app/src/api/vocab.ts and docs/glossary.md were regenerated (tools/vocab_gen.py).
- The wording names both causes. The summary cannot tell which one applies: a bill that tightens ADU rules can also give a negative line without any competing risk. The lead's draft named the competing risk alone. In the five Alachua benchmarks the negative lines are missing-middle (-8.5) and transit (-2.9), both bills that raise the redevelopment hazard.

## Tests

- engine/tests/test_v20_aduword.py, 3 tests, written first (the negative case failed before the change): a negative line carries the label, the gloss and D-1.41; zero and positive lines are byte-unchanged; the numbers of a negative line are unchanged.
- test_v30_cli_summary, test_vocab (including the generated-files check), test_proxy_gloss and test_runs: 46 passed. Ruff is clean.
- Not run: the app's vitest (no app/node_modules in this worktree; the only app change is one generated vocab.ts entry that no app code reads). No full make test lint was run.

## FOR THE TEAM LEAD

- Wording choice: both causes are named (see above). If you want the competing-risk sentence alone, it is a one-line vocab edit.

## NEXT

- The full make test lint, including vitest, under worktrees/.fulltest.lock before merge.

READY: unblocks V20-aduword-merge
