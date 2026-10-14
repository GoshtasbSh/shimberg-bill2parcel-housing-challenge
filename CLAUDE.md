# Bill2Parcel working rules

This file tells every Claude Code session how to work in this repo. Session 00 made it from the master plan section 1. Read it before touching anything.

## Core rules
- The engine computes every number. The language model only extracts rules and writes labeled summaries.
- The kit at `docs/design/KIT.md` is the only source of colors, type, radii and shadows. Light theme first, dark must still look right. One primary button per screen.
- No unverified figures (design rule 5). Never show a number that is not engine output or labeled "illustrative", and never write a figure in docs that was not verified from an opened source.

## Graph protocol and token use
- For context, query the graph with `/graphify query` against `docs/graph/graph.json` instead of opening files.
- Never open research notes or data files with the Read tool. Use `head`, or a DuckDB query with `LIMIT`.
- Read only the files the session names.

## Sessions
- Each session starts by reading the previous report in `docs/reports/` and ends with `docs/reports/session-NN.md`, written from `docs/reports/TEMPLATE.md` with pasted command output.
- The session gate (master plan section 5) must pass before the report says `READY FOR SESSION NN+1`.
- Roles: the lead orchestrates and never writes product code. Builders write the failing test first, then the code, and commit with a message naming the work package. Checkers never review their own work; a fail goes to a new builder.

## Simplicity rules and file budgets
- Fewest files that work. Whole project: engine under 25 Python files, API under 10, app under 60 TypeScript files including screens and tests. Each session states a file budget and the checker counts.
- At most 12 root-level config and workflow files.
- One file per engine stage, one file per screen, one file per layer fetcher. No abstraction until two callers need it.
- Plain functions over classes except pydantic models. Standard library first. Keep files under about 300 lines.
- Flat folders: nothing deeper than three levels inside `engine`, `api` or `app/src`.
- Every file starts with two or three plain sentences saying what it does and which session made it.
- Tests read like sentences, one behavior per test.
- No em dashes anywhere.

## Private repo rule
- Never commit or force-add `docs/plans/`, `docs/graph/`, `docs/design/`, `docs/DESIGN_RULES.md`, `graphify-out/`, `.superpowers/`, env files, keys, or data files. `.githooks/pre-commit` and `make guard` enforce this; never bypass them with `--no-verify`.
- The model endpoint is set only through `B2P_LLM_BASE_URL`, `B2P_LLM_API_KEY` and `B2P_LLM_MODEL` in a local `.env`. Every language model call goes to UF NaviGator (`https://api.ai.it.ufl.edu/v1`, user decision 2026-10-13); the provider refuses any other host, and no Anthropic or other model endpoint is used.

## graphify

The knowledge graph is a private local mirror at `docs/graph/` (never committed).

Rules:
- Before answering architecture or codebase questions, read `docs/graph/GRAPH_REPORT.md` for god nodes and community structure, or run `/graphify query` against `docs/graph/graph.json`.
- After modifying code files in this session, run `graphify update .` to keep the graph current (AST-only, no API cost). The tracked `.githooks/post-commit` does this when graphify is installed and exits 0 otherwise.
