# Session V10 report (PX, WP2 + WP3)

This report records session V10 (WP1 done earlier at 397c1d1, WP2 and WP3 here). Caveman style. State: see the last line.

## WP2 BUILT

Builder entry card, grey-first view, `?study=1` sessionStorage log, status prompt, export button, Playwright scorer.

Recovery: a stopped thread left uncommitted WP2 work. Saved as backup/V10-wip-1114 (4243c0c), restored onto v3/V10, reviewed against ARCH-22 and D-3.3. Kept all of it. Fixes made this session:
- Makefile `test-study` now runs `pnpm -C app fixtures:design` first (like figma-diff). Without it the fixture had no bill and run alias, so "Open the answer" links were not drawn and the card link was missing.
- interaction.spec.ts set the theme in an init script before `documentElement` existed (3 page errors). Now `page.emulateMedia({ colorScheme })`.
- T5 marker moved from the "Check and run" pill to the locked "Preview and publish" pill (Check and run is runnable in the fixture, so the old marker never rendered).
- study-styles.css (renamed from study.css, see BUGS): at 767 px and below the panel is in page flow, no longer fixed. At 390 px the fixed panel covered the Why button (found by the click test, pointer events intercepted).

Files: app/src/study/{entry.ts,model.ts,Study.tsx,study-styles.css}, app/e2e/study/{score.ts,scoring.spec.ts,interaction.spec.ts,score-logs.ts}, app/playwright.study.config.ts, app/playwright.config.ts (ignore study/**), app/tsconfig.json, Makefile (test-study), data-study-answer markers in HomeBody, Desk, Phone, Why, ProjectPage, main.tsx (lazy, figma mode only; study code is not in the first route bundle).

Evidence (run 2026-11-14 under load about 20, `make test-study`):
- scoring.spec.ts: one success, one misread, one "don't know" scored as 3 separate outcomes, plus not_reached and not_attempted. Chance rate 1/m: T1 1/13, T2 1/4, T3 to T5 1/13. PASS.
- interaction.spec.ts: 6 tests (1280, 390, 320 px x light, dark). No study panel and no stored log without `?study=1`. Fixture banner visible and no data-figma-gate. Private query text and free text never reach the exported file. No ip, userAgent, href or url field. Export file bill2parcel-study.json. No horizontal scroll (scrollWidth = width). Console clean. PASS 6/6.
- `make lint` exit 0 (typecheck, lint-hex, guards).
- `make test`: 4 vitest failures in workbench/review-page.test.tsx and run-pages.test.tsx under load 20 (about 1 s timeouts). Same two files alone: 56 passed. FLAKY under load, not red. Written down.

## WP3 BUILT

Simulated click test T1 to T5 on the design fixture (figma mode build, no data-figma-gate, FIXTURE banner visible). LABEL: SIMULATED. n = 6 scripted personas (not people, no model reasoning): P1 House staffer, P2 housing agency analyst, P3 rural planning director, P4 small infill builder, P5 affordability advocate, P6 judge alone. P1, P2, P5 at 1280 px, P3, P4, P6 at 390 px. No win claim. Real people need a UF IRB determination (ARCH section 6 TEAM NOTE).

How a persona acts (app/e2e/study/clicktest.spec.ts): clicks Start task, follows links (home builder card, Why link; phone: Why button), waits for the answer, then reads: the status label printed on the answer, else one status label on the page, else "don't know". It gives up with "don't know" if it cannot find the answer. T5 is reached by address (no public link to the workbench exists in the fixture). The reading rule is a script, so these outcomes test the page text and the vocabulary options, not human skill.

Logs: docs/reports/v2/study-logs/sim-P1.json to sim-P6.json (fields: type, at, route, target, task, status, choice; no ip, user agent, url or free text; checked). Scores: docs/reports/v2/study-scores-simulated.json from `node app/e2e/study/score-logs.ts docs/reports/v2/study-logs/sim-P*.json`. Regenerate logs: `STUDY_EXPORT=1 make test-study`.

NUMBERS (simulated, n = 6, 5 tasks, 30 task attempts):
- Success (D-3.3: reached the stamped answer AND stated its status): 0 of 30.
- Reached the stamped answer (answer event logged): T1 6/6, T2 6/6, T3 3/6 (desktop only), T4 6/6, T5 6/6.
- Outcomes: misread 6 (P3, P4, P6 on T1 and T2), don't know 24.
- Chance rate 1/m, m = substantive options: T1 1/13, T2 1/4, T3 1/13, T4 1/13, T5 1/13.

Findings for the team lead (about the pages, not about people):
- T1, T3, T4, T5: the status to state is a source_status option (13 labels). The page face shows a stamp or a plain sentence, not that label (T1 face: "Builder response from studies, not backtested"; T4: "District numbers pending plan confirmation"; T5: "Cannot start yet"). A reader cannot map face text to the option list. Decide whether the prompt options or the face wording should change (D-3.12 owner).
- T3 on a phone: Why is a button that opens a sheet; the clause ledger page was not reached by phone personas.
- At 390 px the first study panel (fixed) covered the Why button. Fixed (panel in flow at 767 px and below).
- Not checked: the screen-reader part of ARCH-27, any real person.

## BUGS
- `make lint` exit 2 at guard: `case_lint: paths differ only by case: app/src/study/Study, app/src/study/study`. Cause: Study.tsx and study.css share a stem differing only in case. Fix: renamed to study-styles.css, import updated. Test: `make lint` exit 0 (2026-11-14). The earlier "make lint exit 0" line in this report was wrong: I ran lint before the case clash was visible to me and did not re-check the guard tail.
- LOW fixed: Desk.tsx T2 marker was not gated on FIGMA; now `FIGMA ? "T2:backtest_not_passed" : undefined`.

## CHECKS
- Independent check (UX Researcher, worktrees/V10-scratch/check-wp2-wp3.md, HEAD 3a3db72): WP2 PASS, WP3 PASS. Own scorer test: success, misread, don't know, not_reached, timed_out all scored right. Re-scored the committed logs: equals the committed scores file. n = 6 and "simulated" labels present. No personal data in logs.
- After the fix: `make lint` exit 0. `pnpm -C app exec playwright test --config playwright.study.config.ts` exit 0, 13 passed (load high). `make test-study` itself exited 2 here only because `fixtures:design` fails on Dropbox online-only placeholder files in docs/design (JSON.parse of an empty file, fixtures-design.mjs:144); the lead knows (31 files, team lead fixes Dropbox). The fixtures from the earlier run were used.
- `make test`: 4 vitest failures under load 20 (workbench review-page and run-pages); both files alone 56 passed. Flaky under load. Not re-run after the rename (css import only).
- NOT RUN: `FIGMA_REQUIRED=1 make figma-diff` (blocked by the same Dropbox placeholders, lead said skip), bench (none asked), `graphify update .` (not run this turn).
- Skills used: superpowers:test-driven-development, caveman, playwright-skill (via the specs).

## NOT DONE
- figma-diff per-frame table: blocked by Dropbox placeholders in docs/design (lead 2026-11-14). Owner: team lead, then project lead gate.
- graphify update: not run.

## FOR THE TEAM LEAD
- Fix Dropbox: 31 online-only files in docs/design make `fixtures:design` and figma-diff fail.
- Review the 6 simulated logs in docs/reports/v2/study-logs/ before they are kept.
- Scoring rule: expected status for T2 to T5 is a fixed marker on the fixture page; only T1 reads the Figure source_status.
- Open page findings: the 13 status options are not printed on the page face for T1, T3, T4, T5; T3 is not reachable by phone personas (Why opens a sheet).

## NEXT
Project lead merge gate (judged checks, figma-diff once Dropbox is fixed).

SKILLS USED: caveman, superpowers:test-driven-development, playwright-skill
READY: unblocks V30
