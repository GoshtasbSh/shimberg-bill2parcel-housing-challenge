# F5 partial blocker note (2026-11-08)

Session F5 (workbench core, Claude Code cloud) wrote this note at the project lead's request. It states what blocks part of F5 and where the session stands. The full report will be docs/reports/v2/session-F5.md at END.

## State
- STEP 0 green: CLOUD.md setup ok, main 09f7a02, private-docs 8069db5, docs/graph/MAIN_SHA = main, F1 (bc2b9ed) and V09 (04024f9) MERGED, Decisions rows named in the prompt present.
- WP1 (W1, W2, W2b, M8 shell, /workbench entry and switcher, transport and fixture infra): builder run 1 of 6 in progress, not committed yet.
- WP2 (W3, W3c, W3d, W3e): BLOCKED, awaiting three TEAM LEAD decisions below.
- WP3 (W5, W6 static, e2e flow): not started; does not depend on the decisions.
- This cloud session cannot message the lead session (send refused: 401 / untrusted device). Answers reach it only through the team lead in this session or a lead message.

## Blocker: TEAM LEAD decisions needed before WP2
1. Reviewer name (design gap). PATCH /draft/rules/{rule_id} and POST /rules/commit both require `reviewer`. No frame (W3, W3c, W3d, W3e) draws a reviewer-name input; W3c shows only the text "Reviewer: reviewer A (named on every rule)". The prompt forbids inventing UI. Options: (a) draw a reviewer field in Figma later, F5 ships review actions disabled until then; (b) allow one F1 TextField "Reviewer name" in the W3 review bar, no pixel gate (masked, reason "design gap"), page memory only; (c) other.
2. W3e edit field. W3e draws a field change (height_max_stories to height_min_floor_stories) and a "Why you changed it" note. API RulePatch edit takes only value and unit (no field key) and drops `reason` on edit. Proposal: field input read-only, note marked not sent, TEAM NOTE that a later session owns the API change.
3. Commit version. W3c draws "Commit rules v1.3.0" with no version input; the API needs strict semver above the last committed. Proposal: F5 proposes the next minor of the last committed (1.0.0 when none), shown in the title; 409 version_exists keeps the dialog open.

Status when written: BLOCKED (WP2 only), awaiting the three decisions above.

## Resolved (2026-11-09)
The lead answered all three on 2026-11-08 (reviewer option b; W3e field read-only and note not sent; commit next minor). WP2 was built with them. See docs/reports/v2/session-F5.md.
