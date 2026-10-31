# Bill2Parcel working rules

This file tells every Claude Code session how to work in this repo. Session V01 rewrote it on 2026-10-30 at the team lead's request (RUNBOOK-v2 §4 item 3): the old master plan, sessions S00 to S14 and their file budgets are retired. Read it before touching anything.

## The plan (in this order)
1. The team lead's own words in the current session.
2. `panel/run-2026-10-16/06-DESIGN.md`: WHAT Bill2Parcel does (approved 2026-10-18).
3. `panel/run-2026-10-16/11-ARCHITECTURE.md`: HOW it is built (ARCH-1 to ARCH-27, adopted 2026-10-18).
4. `panel/run-2026-10-16/RUNBOOK-v2.md`: the build plan, sessions V01 to V35. Paste its common header plus one session prompt per session. Amended by `panel/run-2026-10-16/14-amendment-A1/AMENDMENT-A1.md` (approved 2026-10-18) and `panel/run-2026-10-16/15-amendment-A2/AMENDMENT-A2.md` (approved 2026-10-29); A2 wins over A1, and both win over the design files where they differ.
5. `panel/run-2026-10-29-v3/RUNBOOK-v3.md`: the v3 overlay (waves, venues, design-build sessions F0 to F7, the "v3:" lines; approved 2026-10-29). It never changes model logic.
6. `docs/reports/v2/STATUS.md`: session states and the team lead's Decisions table. Sessions append rows; only the team lead writes Decisions and sets MERGED.

Paths in 1 to 5 are relative to `Shimberg_Competition/`, the folder above this repo. The files under `plans/` and `docs/plans/` (old master plan, old RUNBOOK, S00 to S14) and `RESEARCH_BRIEF.md` are history only. Where they, the prototypes or graph nodes disagree with 06-DESIGN.md, 06-DESIGN.md wins. Prototypes and the design pack set visual style only.

## Core rules
- The engine computes every number. The language model only extracts rules and writes labeled summaries.
- Every value cites an official source (agency, statute, ordinance or dataset; URL; access date; page or table), or is labeled `estimate` with the reason, or NOT FOUND. Never invent a value. Fixture numbers are never real.
- Real data is Alachua only (CO_NO 11, FIPS 12001) in `data/`. No statewide or large download without the team lead's written approval; ask before any single download over 100 MB.

## Performance first (replaces the old file and line budgets)
- Best performance (speed, correctness, robustness) comes first, above simplicity, file counts and line counts. There are no file or line budgets.
- Every engine change names a before/after benchmark: `make bench` once V02 builds it (5 warm runs, median per stage, committed `bench/baseline.json`), the existing stage timers before that. A confirmed regression is reverted, never kept with an excuse.
- Prefer few files, plain functions and the standard library when they cost nothing in speed or correctness.
- The API reaches the engine only through `b2p.public`; no module imports another module's `_private` names. `make lint` enforces both.

## Sessions
- A session reads STATUS.md, its own session prompt, and the FOR THE TEAM LEAD and NEXT sections of the reports of the sessions it depends on.
- It ends with `docs/reports/v2/session-Vnn.md` (or `session-Fn.md`) in plain English with the sections the RUNBOOK-v2 header lists. The last line is exactly one of `READY: unblocks <ids>`, `CARRYOVER: <WP> -> <session id>` or `BLOCKED: <reason>`.
- Builders write the failing test first, then the code. Checkers never review their own work.
- Commit, merge or push only with the team lead's OK.
- No em dashes anywhere. Every file starts with two or three plain sentences saying what it does and which session made it.

## Language model (Amendment A1-2, 2026-10-18)
- UF NaviGator (`https://api.ai.it.ufl.edu/v1`, model `gemma-4-31b-it`) is the default. Users may choose another provider only as A1-2 defines it: an allowlisted host in `llm_hosts.yaml`, a local loopback model in local mode, or none.
- The local endpoint is set through `B2P_LLM_BASE_URL`, `B2P_LLM_API_KEY` and `B2P_LLM_MODEL` in a local `.env`. A user's own key is held in browser memory only and is never stored or logged.
- Never open, read or quote `.env` or any key, token or password. Before any change to the provider call or to how keys are recorded, stop and ask the team lead to message the S08 lead.

## Private repo rule
- Never commit or force-add `docs/plans/`, `docs/graph/`, `docs/design/`, `docs/DESIGN_RULES.md`, `graphify-out/`, `.superpowers/`, env files, keys, or data files. `.githooks/pre-commit` and `make guard` enforce this; never bypass them with `--no-verify`.
- UI sessions restore the design pack fresh from the private-docs branch at the start of every session (RUNBOOK-v3 §2).

## graphify
The knowledge graph is a private local mirror at `docs/graph/` (never committed). Its plan, spec and research nodes predate the v2 review; use it to locate code, never for decisions.
- Before a wide read, run `graphify query "<question>" --graph docs/graph/graph.json --budget 1500`. Then read narrowly: a line range, `head`, or a DuckDB query with `LIMIT`. Never open research notes or whole data files.
- After changing code, run `graphify update .` (CLI, AST only, no LLM). Do not use the `/graphify --update` skill form. The tracked `.githooks/post-commit` runs the update when graphify is installed and exits 0 otherwise.
