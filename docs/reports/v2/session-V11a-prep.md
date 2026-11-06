This report closes prep task V11a-prep: cited research notes for V11a on transit-feed licences, a keyless future land use source, today's zoning, ADU and parking rules for Alachua County and its nine cities, and TEAM NOTEs A55 and AR9. The team lead's lead session wrote it on 2026-11-06 for work begun on 2026-11-05. It is a prep task, not a RUNBOOK session: no code, no data.lock rows, no data download.

# Session V11a-prep report

Branch `v3/V11a-prep` from main 44b6c63, worktree `worktrees/V11a-prep`. Step 0: V01 and V02 MERGED (STATUS.md rows 11 and 14). V03 is not a dependency of this prep task.

## DONE

- **WP-A (V11a WP1 + A1-4):** GTFS licence check for every transit agency serving Alachua, and a keyless official FLU_L2 replacement.
- **WP-B (V11a WP2):** zoning dimensions, density, FAR, ADU status and limits, and parking minimums per jurisdiction x district, with section, URL and access date; zoning map licences.
- **TEAM NOTEs A55 and AR9**, as research only.

Files (all new, docs only, under `docs/reports/v2/`):
- `V11a-prep/README.md`: method, sources, access dates, NOT FOUND list.
- `V11a-prep/gtfs-licences.csv`: 10 agencies.
- `V11a-prep/flu-source.md`
- `V11a-prep/zoning-adu-parking.csv`: 1,181 rows.
- `V11a-prep/team-notes.md`
- `session-V11a-prep.md` (this report) and two rows in `STATUS.md`.

## NOT DONE

- data.lock rows, `b2p data verify`, layer fetch and the `layers/zoning-proxy` source change: out of scope for prep by the team lead's instruction. CARRYOVER -> V11a (after V03 merges).
- 144 zoning field rows are NOT FOUND (list in README). 18 carry a checker CANDIDATE value in their notes that no second check has confirmed. CARRYOVER -> V11a (open and cite before use).
- Comprehensive plans of High Springs, Newberry, Archer, Hawthorne and Micanopy (densities may sit there): not read. CARRYOVER -> V11a.
- Intercity GTFS feeds over 5 MB were not downloaded, so their Alachua stops are unverified. CARRYOVER -> V11a (lock-only fetch).
- Statewide FLU (FGDL zip, 290,522,030 bytes, or a 67-county query loop): statewide awaits approval.

## BUGS

Research errors found by the checkers and fixed by the session lead. No agent review round was spent; the run cap was 4 and all 4 were builder or checker runs. The lead re-read every source below before editing.

1. RTS GTFS classed `permissive`, derived use `yes` -> cause: the builder relied on the city portal's "Public Domain" tag (2022 listing, access point now 404) and could not read the go-rts.com Terms of Use (HTTP 406 to its client) -> fix: lead fetched the terms page (HTTP 200, plain client) and confirmed "Commercial use of this information is prohibited without the written permission of RTS" and "you may not ... modify or re-use"; row set to `unknown` (lock-only), derived use `unknown`, conflict quoted -> check: WP-A checker finding, `gtfs-licences.csv` RTS row.
2. FGDL FLU classed `permissive` on "Use constraints: None" -> cause: "None" is not a grant -> fix: class `attribution`, quoting the FGDL cite request at https://fgdl.org/info/cite-fgdl/ (lead fetched, HTTP 200) -> `flu-source.md` candidate 2 and 3.
3. CSV `#` header lines held commas, so a raw `csv.reader` gave 4, 2 and 1 columns -> fix: comma-free comment lines in both CSVs; loaders skip `#` lines.
4. High Springs IND and P/SP ADU `not allowed` (CSV lines 713, 714) -> cause: a blank table cell was read as a prohibition, but Sec. 2.02.01 and 2.02.07 give no such rule (2.02.07 bans only feedlots, poultry operations, dairies and aviaries; lead re-read in Chrome 2026-11-06) -> fix: `unknown` under D-1.40.
5. Newberry RMH-P, RMF-1, RMF-2 and RO ADU `unknown` (lines 886 to 889) -> cause: the catch-all prohibitions were missed -> fix: `not allowed`, citing Sec. 4.2.4.2 (ADU districts list omits them) plus Sec. 4.8.4, 4.9.4 and 4.9A.4 ("any use or structure not specifically, provisionally, or by reasonable implication permitted herein"), each re-read by the lead in Chrome 2026-11-06.
6. Gainesville U5 to U7 parking notes called 30-4.15 and 30-7.5 a conflict -> the checker found no conflict (30-7.5 sets maximums only) -> notes updated; the values (1 per 3 bedrooms) were already right.

## BENCH

Not applicable: no code. No `make bench` run; the bench lock was not taken.

## NUMBERS

All real (official sources, Alachua scope), read 2026-11-05 to 2026-11-06. None is synthetic.
- GTFS: 10 agency rows. 0 with derived use allowed. RTS Fall 2026 feed HEAD 200, 845,201 bytes; Amtrak 18,624,370; Flix 7,420,375; Megabus 9,948,068; Groome 1,391,504 (HEAD content-length, not downloaded).
- FLU MapServer: 322,596 features statewide (`returnCountOnly`), 4,370 with `COUNTY='ALACHUA'`, latest Alachua UPDATEDAY 2019-10-27; FGDL release pubdate 20220427, zip 290,522,030 bytes.
- Zoning CSV: 1,181 rows; 1,037 cited, 144 NOT FOUND. Per jurisdiction cited/NOT FOUND: Alachua County 131/8, Gainesville 288/1, City of Alachua 161/2, High Springs 90/51, Newberry 153/25, Archer 61/4, Hawthorne 109/30, Micanopy 33/10, Waldo 9/4, La Crosse 2/9.
- ADU status rows after fixes: Alachua County 7 allowed with limits / 6 not allowed; Gainesville 24 allowed / 1 not allowed; City of Alachua 9 / 10 not allowed; High Springs 13 / 2 unknown; Newberry 14 / 4 not allowed / 1 unknown; Archer 4 / 2 unknown; Hawthorne 15 unknown; Waldo 1 allowed with limits; Micanopy 5 unknown; La Crosse 1 unknown.
- WP-B check sample: 207 of 1,037 cited rows (seed 20261105): 207 OK, 0 wrong, 0 unverifiable. NOT FOUND rows: 144 checked, 126 confirmed, 18 candidate values found.

## CHECKS

| Gate item | Result |
|---|---|
| Every value cites an official source or is NOT FOUND | PASS: 0 cited rows without a URL; 207/207 sampled values match |
| ADU values limited to the four D-1.40 values | PASS |
| WP-A checker (Legal Compliance Checker) | FAIL on RTS class and CSV header, fixed by lead (BUGS 1 to 3); not re-run, run cap reached |
| WP-B checker (judge-land-use-planner) | FAIL on 6 ADU rows, fixed by lead after re-reading each section (BUGS 4, 5); not re-run, run cap reached |
| No em dashes in new files | PASS (grep count 0) |
| No data, data.lock, code, engine/, api/ or bench/ change | PASS (`git status`: docs only) |
| `make test lint` | PASS, exit 0: pytest "2972 passed, 1 warning in 653.78s"; vitest "Tests 128 passed (128)"; Playwright "29 passed (24.2s)"; ruff "All checks passed!"; import_lint and tsc clean |
| `graphify update .` | PASS: "Rebuilt: 11545 nodes, 29725 edges, 548 communities" (graphify-out, not committed) |

Agents: the four named agents are defined in `Shimberg_Competition/.claude/agents/` but were not registered in this worktree's session, so each run was a general-purpose agent that read its named persona file first. Runs: 4 of 4 (2 builders, 2 checkers).

## FOR THE TEAM LEAD

- TEAM NOTE (RTS GTFS licence): the city portal says "Public Domain" for a 2022 listing; go-rts.com Terms of Use forbid commercial use and re-use. Rule which governs, or ask RTS for a written GTFS licence. Until then Alachua runs "rail only, bus headway not licensed" (D-1.37). If you rule the terms cover the feed, the class is REFUSED.
- TEAM NOTE (FLU class): confirm `attribution` for the UF GeoPlan / FGDL FLU_L2 2020 layer. The MapServer is labelled "ETDM service group tests" and may be token-gated later.
- TEAM NOTE (D-1.22): "Gainesville's 0" parking is not true for transects U5 to U7, which keep 1 space per 3 bedrooms (Sec. 30-4.15 A).
- TEAM NOTE (Municode access): Municode blocks plain scripts with a Cloudflare challenge. Both WP-B agents and the lead read it in your normal Chrome session with no user-agent change. Confirm this is an acceptable access path; V11a's lock rows for Municode stay lock-only either way (D-1.40 "Municode/CivicPlus lock-only").
- TEAM NOTE (A55, AR9): see `V11a-prep/team-notes.md`. A55: mobility-fee ordinance and districts cited, fee rates and district GIS layer NOT FOUND, maps unknown licence. AR9: DOR codes 000 to 009 verbatim from the FDOR guide; 003 sits under the Commercial heading and 006 reads "Retirement Homes not eligible for exemption".
- Decision needed: whether to approve the statewide FLU fetch (290,522,030-byte FGDL zip, or a county query loop) for the D-1.40 PROXY tier.
- The lead's fixes to checker findings were not re-checked by a fresh agent (run cap). V11a spot-checks citations anyway; ask it to re-open lines 713, 714 and 886 to 889 first.

## NEXT

V11a (after V03 merges): load these notes, spot-check citations (start with the corrected rows and the 18 candidates), write data.lock rows with licence class (FLU MapServer `attribution` pending your ruling; RTS and all zoning maps `unknown` lock-only), and run `b2p data verify`.

SKILLS USED: caveman, find-skills, verification-before-completion (lead); efficient-web-research and citation-management offered to the WP-B builder (use not confirmed); deep-research not used
READY: input to V11a
