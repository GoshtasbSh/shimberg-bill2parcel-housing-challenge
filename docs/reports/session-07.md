# Session 07 report

This report covers the Session 07 compiler work. Session 07 made it; the WP6 fix builder wrote the gaps and the WP6 review record, and the lead adds the rest at session end. Numbers below are pasted from command output.

## DONE

## NOT DONE

- Session 06 calibration file not on this branch; compiler accuracy to fill: the WP5 numbers below (Task 6.5). `git ls-files | grep -i calib` and `git ls-tree -r main | grep -i calib` both print nothing.
- Lookup tables `livelocal-max-far` and `livelocal-max-height` do not exist. The draft `rules/livelocal.yaml` and the gold point principle rules at them; they were not invented (lead ruling). Review sheet question 3 asks the user what to do with those rules.
- Task 6.3 (the user's review of `rules/livelocal.yaml`) is open; every rule stays pending until then.

## BUGS

## NUMBERS

Compiler accuracy, fake provider replaying Claude subagent recordings, prompt extract-v1 (`b2p compile --provider fake` then `b2p compile-eval --log`, rerun 2026-10-04 on branch s07-compiler):

| Input | proposed | gold | matched | precision | recall | citation accuracy | rejected hallucinations |
|---|---|---|---|---|---|---|---|
| synthetic-adu | 6 | 3 | 2 | 0.333 | 0.667 | 1.000 | 0 |
| synthetic-missing-middle | 4 | 2 | 2 | 0.500 | 1.000 | 1.000 | 0 |
| synthetic-transit | 4 | 3 | 3 | 0.750 | 1.000 | 1.000 | 0 |
| synthetic-parking | 1 | 1 | 1 | 1.000 | 1.000 | 1.000 | 0 |
| synthetic-fees | 2 | 2 | 1 | 0.500 | 0.500 | 1.000 | 0 |
| synthetic-contradiction | 2 | 2 | 2 | 1.000 | 1.000 | 1.000 | 0 |
| synthetic-hallucination | 0 | 0 | 0 | n/a | n/a | n/a | 1 |
| Live Local (166.04151(7) and 125.01055(7)) | 102 | 119 | 32 | 0.314 | 0.269 | 1.000 | 0 |

Six synthetic bills summed (hallucination bill left out, it has no gold rules): 19 proposed, 13 gold, 11 matched, precision 11/19 = 0.579, recall 11/13 = 0.846. The 0.9 precision target on the synthetic bills is missed and recorded here, not fixed by editing recordings or gold.

## CHECKS

## REVIEWS

WP6 checker findings and their resolutions (commit "S07 WP6-fix"):

- test_livelocal.py `lookup()` returned `dict[str, object]` and needed a `type: ignore`. Fixed: returns `dict[str, Any]`, ignore removed.
- test_livelocal.py unit test checked two behaviors. Fixed: split into "the lookup file unit equals the registry unit of max density" and "every lookup row density is a number".
- test_livelocal.py principle test name was about 100 characters with a `noqa: E501`. Fixed: shortened, noqa removed.
- test_livelocal.py coverage test did not check the 478 denominator. Fixed: new test "the lookup coverage denominator is 411 places plus 67 counties".
- test_livelocal.py maximum density principle test checked three behaviors. Fixed: split into three tests.
- test_compiler_split_hostile.py linear-time test failed in long full-suite runs (growth 13.6 against 10.0) while passing alone. Root cause: garbage collector pauses and heap pressure in the timed region, not quadratic work (call counts are linear). Fixed: timing runs with the collector off after a collect, best of five per size, and the lowest ratio of up to three tries; a deliberately quadratic function still measures about 14.
- `rules/livelocal-max-density.yaml` Archer and High Springs quotes are flattened Municode table rows. Fixed: both rows carry `quote_form: flattened_table_row`, pinned by a test.
- `rules/livelocal.yaml` near-duplicate threshold keys (600 feet and 20 percent each under two names). Not changed in the draft; added as question 6 on the review sheet for the user.
- `rules/livelocal.yaml` lookup_table values renamed to the `livelocal-` prefix beyond the source and changelog hand edits. Documented deviation following the lead ruling on the lookup path; the missing tables are listed under NOT DONE.
- `make lint` fails at `pnpm -C app typecheck` because the worktree has no `app/node_modules`. Environment issue, not WP6; the Python gates pass. Run `pnpm -C app install` in the worktree or run the app typecheck on main after the merge.

## DECISIONS

## NEXT
