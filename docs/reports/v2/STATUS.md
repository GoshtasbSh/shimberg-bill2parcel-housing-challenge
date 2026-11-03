# Bill2Parcel v2 STATUS

Protocol (RUNBOOK-v2 §1, STATUS.md PROTOCOL). Both tables are append-only. A state change is a new row; the latest row for an id wins. States: IN-PROGRESS, READY, CARRYOVER, BLOCKED, MERGED. A session writes `merged: pending`; only the team lead fills in the merged commit and sets MERGED. Only the team lead writes the Decisions table; sessions read it and never edit it. `.gitattributes` sets `docs/reports/v2/STATUS.md merge=union` so parallel worktrees append without conflicts.

## Sessions

| id | state | report path | merged | date |
|---|---|---|---|---|
| V01 | IN-PROGRESS | docs/reports/v2/session-V01.md | pending | 2026-10-30 |
| V01 | READY | docs/reports/v2/session-V01.md | pending | 2026-10-30 |
| V01 | MERGED | docs/reports/v2/session-V01.md | 10c8806 (report 95b3a41) | 2026-10-30 |
| V02 | IN-PROGRESS | docs/reports/v2/session-V02.md | pending | 2026-11-02 |
| V02 | READY | docs/reports/v2/session-V02.md | pending | 2026-11-02 |

## Decisions

| §4 item | answer | date |
|---|---|---|
| §4 item 2 | APPROVED: fast-forward main to s08-api, then cherry-pick 4e05e6b, then 3c2183f. Still ask the team lead's OK at each git step. (from team lead message) | 2026-10-30 |
| §4 item 3 | Drop the old bill2parcel/CLAUDE.md file and line budgets, keep performance first; rewrite bill2parcel/CLAUDE.md to point at the v2 plan + v3 overlay. (from team lead message) | 2026-10-30 |
| A1-a | Amendment A1 approved, 2026-10-18. (from team lead message) | 2026-10-30 |
| A2-a | Amendment A2 approved, 2026-10-29. (from team lead message) | 2026-10-30 |
| A2-i | Confirm the integrator placements. (from team lead message) | 2026-10-30 |
| v3-a | v3 overlay approved (panel/run-2026-10-29-v3/RUNBOOK-v3.md, committee 17/17 APPROVE, private-docs 3a9af34). (from team lead message) | 2026-10-30 |
| v3-b | Yes (F0b draws the missing public phone frames); workbench on phone = option (i), reflow only. (from team lead message) | 2026-10-30 |
| v3-c | W8 (provider choice, user key never stored). (from team lead message) | 2026-10-30 |
| v3-d | Confirm D1-D6. (from team lead message) | 2026-10-30 |
| v3-e | Approve the pixel-gate values as `estimate`; the team lead reviews each mask when asked. (from team lead message) | 2026-10-30 |
| v3-h | V16 runs on Codex. (from team lead message) | 2026-10-30 |
| v3-F0 | done, private-docs 6a27429, INDEX.md sha256 916d3757da1aec33484a93f86823f68afb9b3ab1e3a639d3c8eee5f8bcb2f7c4 (team lead) | 2026-10-30 |
| §4 item 4 (TL2) | Approved: refactors are judged against the baseline; model additions against a budget written before the change. (team lead, recommended answer) | 2026-10-30 |
| §4 item 5 (bench machine) | This Mac: the team lead's 16 GB Apple M2 laptop (A1-g), the one fixed bench machine for every baseline.json. (team lead, recommended answer) | 2026-10-30 |
