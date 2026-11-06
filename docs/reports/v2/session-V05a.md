# Session V05a: one atomic writer, one HTTP guard (ARCH-6)

Branch v3/V05a from main edc1936. Worktree worktrees/V05a. Date 2026-11-05. Four agent runs (2 builders, 2 checkers), no review round.
Carried in: V01 LOW 1-3 (import-lint gaps).
Resumed 2026-11-05 evening to commit, rebase onto main 44b6c63 (V02b) and re-check: one more agent run (Reality Checker), five in total.

## DONE

WP1: atomic_write, writer migration and lint. Builder: Software Architect. Checker: Codebase Archaeologist, PASS.
- New `engine/b2p/io.py` (stdlib only):
  - `atomic_write(path, data, *, mode=None)`: temp file in the same folder, fsync the file, os.replace, fsync the folder.
  - `atomic_path` (context form), `move_file`, `move_dir`, `swap_dir` (the store old/new swap with rollback), `write_once` (hard link, FileExistsError if the file exists), `sync_file`, `sync_dir`.
  - Temp names are `.tmp-<name>.<hex>.tmp`, which the API's `.tmp-` skip rule honours.
  - A folder fsync is skipped only on EINVAL, ENOTSUP or EBADF (and on EACCES at open). EIO still raises.
  - The API reaches these helpers through `b2p.public` only. `import b2p.public` still loads no b2p.io.
- Every listed writer is migrated: pipeline.py:840, store.py:86-91 and :267, calibrate.py, registry.py, runs.py:487, compiler/assemble.py (write and folder rename), compiler/provider.py:386, compiler/split.py, layers/parcels-fgio/fetch.py, bench/cli.py, and in the API store.py (mode 0600 kept), app.py:188, projects.py:583-586 and review.py (write_once, 0444).
- download.py:274 still calls transient.replace, which now fsyncs the file and the folder.
- New `tools/call_lint.py`, run by `make lint`. It bans os.replace, os.rename, `from os import replace/rename` and one-argument `.replace()` / `.rename()` path calls outside b2p/io.py.
  - An allowlisted call carries the marker `# io-lint: allow <key>`.
  - A marker with an unknown key, in the wrong file, or a key no line uses, turns the lint red.
- `tools/import_lint.py` now catches the three V01 gaps:
  - LOW1: `b2p.x` reached through the name `import b2p.public` binds (API only).
  - LOW2: `name._x` or `getattr(name, "_x")` on a facade export (API only).
  - LOW3: `importlib.import_module`, `import_module` or `__import__` with a "b2p.x" string.

WP2: HTTP migration onto the Guard, plus lint. Builder: Workflow Architect. Checker: AI-Generated Code Security Auditor, PASS.
- `transport.open_url(..., *, policy=None, handlers=(), first_hop_headers=None)`:
  - `policy` (HostPolicy) runs on the first URL and on every redirect target, before any connect.
  - `handlers` replace only the socket layer (the test seam). Policy, redirect checks and peer vetting still run.
  - `_StopRedirect` forces every 30x back through the checked loop.
  - A new `BadRedirect` error covers a malformed Location.
- compiler/ingest.py no longer has its own opener (`_CheckedRedirect` and `build_opener` are removed). It now fetches through `open_url`:
  - `policy=check_url`: its host allowlist is now a Guard host policy.
  - One Guard per request (120 s deadline, `wire_budget(MAX_BYTES)`).
  - Peer vetting, which is new for ingest.
  - Error codes, size cap, retry and final-URL check are unchanged.
- Layer fetchers and arcgis already used `download`, which calls `open_url`. The sweep found no other HTTP client in engine, api, layers, tools or bench.
- call_lint has an HTTP rule set (marker `# http-lint: allow <key>`). It bans the following outside transport.py:
  - urlopen, build_opener and OpenerDirector, including aliased and `from` forms.
  - http.client connections and socket.create_connection.
  - imports of requests, httpx, urllib3 and aiohttp.
- The one allowlisted exception is dated: `provider-navigator` on compiler/provider.py (NaviGator `build_opener`). "added 2026-11-05, remove in V05b."

Files:
- New: engine/b2p/io.py, tools/call_lint.py, engine/tests/test_io.py (23), engine/tests/test_call_lint.py (18), engine/tests/test_transport_policy.py (11).
- Changed: Makefile, engine/b2p/{public,calibrate,pipeline,registry,runs,store,transient,transport}.py, engine/b2p/compiler/{assemble,ingest,provider,split}.py, layers/parcels-fgio/fetch.py, bench/cli.py, api/b2p_api/{app,jobs,projects,review,store}.py, tools/import_lint.py.
- Changed tests: engine/tests/test_import_lint.py (+6). In test_cli_compile.py and test_compiler_compile.py only the temp-name glob changed (`.b2p-*` to `.tmp-*`).
- Unchanged: the ingest and NaviGator replay tests (`git diff --stat` empty).

Resume 2026-11-05 (rebase onto main 44b6c63):
- The work is one local commit, ac59cf2 (author GoshtasbSh), rebased onto 44b6c63. Not pushed, not merged.
- Conflicts were import lines only: bench/cli.py (`from b2p.io import atomic_write` next to V02b's `from bench import scale`) and engine/b2p/pipeline.py (`move_dir` next to V02b's `county_parcels_sql`). Makefile, runs.py and STATUS.md merged on their own. V02b's load guard, `scale` subcommand, `_existing_scale`, county-first read and `run_deterministic_with_parcels` are unchanged; the diff against main in pipeline.py and runs.py is only the writer swap.
- bench/ io-lint moves (V02b code that call_lint flags):
  - bench/cli.py `_write` (baseline writer): `atomic_write`.
  - bench/scale.py `_write`: `atomic_write`.
  - bench/scale_store.py replica folder: `rmtree(final)` then `move_dir(scratch, final)`; the `finally` still removes a half-built scratch folder.
  - bench/scale_store.py meta.json: `atomic_write`, still written last with `"complete": true`, so `_hit` never reuses a folder without it.
  - No new allow key.
- STATUS.md: the two earlier V05a rows sat in the Decisions table; they now sit in the Sessions table after V02b MERGED.

- `make bench` and `make bench-baseline SESSION=V05a` did not run at the rebased head. The 1-minute load never fell to 4 in about two hours of polling (21:24 to 23:30), so V02b's guard refused to judge (exit 7, "not judged"). This is not a regression and not a reason to revert. CARRYOVER -> V05a merge step: on a quiet machine run `make bench`, then `make bench-baseline SESSION=V05a`, check the "scale" rows are kept, commit bench/baseline.json.
- The real Alachua fetch wall was not measured; a synthetic loopback fetch stands in. This session changed no Alachua fetch path (layers already used `open_url`), and a real fetch would add data.lock rows. CARRYOVER -> V05b (which next touches fetch config).
- The compiler/provider.py:261 move stays out of scope (V05b, S08 lead OK first).

## BUGS
- A temp-name clash found by the WP1 builder. Cause: the first b2p.io temp names did not start with `.tmp-`. projects.py:373 deletes every other entry in the bills folder, so it could delete an in-flight temp file. Fix: names are now `.tmp-<name>.<hex>.tmp`. Test: test_io temp-name test.
- No confirmed bug from either checker.

## BENCH
Resume 2026-11-05 (rebased head ac59cf2, parent 44b6c63, baseline bench/baseline.json from V02b on 3.12.15):
- `make bench` 21:55, uptime `6.44 6.36 7.43`: "bench: load 6.44 above cap 4.0: not judged (exit 7)".
- Polled every 45 s from 21:55 to 22:25 and from 22:31 to 23:30 for a 1-minute load of 3.9 or below: never reached. Last uptime 23:30: `37.83 64.20 66.75`.
- Load came from other work on the machine: V03 and another project's Python, two Cursor extension hosts at 100% CPU (one for 2 days), Dropbox sync, XprotectService. abm310 was paused for 120 minutes from 21:24.
- Verdict: not judged; no baseline written. The earlier interleaved A/B result below (KEPT) still stands for the V05a change itself. The rebase adds one folder fsync per scale replica build and per bench record write (bench tooling only, not engine stages).
- Single cold run by the checker (not a bench): Alachua simulate 1024 draws, worktree 5.32 s vs main 4.74 s in run.log, one run each under load 6 to 14. Noise level; `make bench` decides.

Earlier session (before the rebase):
- Machine: Apple M2 (8 cores, 16 GB), macOS 26.6.2, the fixed bench machine. Baseline bench/baseline.json, session V02, parent 843c807.
- Python: CPython 3.12.15 here; the baseline was measured on 3.12.13.
- `make bench` (full) exit 1: every stage was about 2x the baseline. That includes pure-compute scripts this session does not touch, such as arch_ar1_falsepass 0.078 -> 0.139 s.
  - uptime at the start, 16:02: 11.59 10.55 11.92.
  - uptime at the end, 16:06: 9.92 11.92 12.32.
  - Under the V02 load guard this is no revert: the load was above 4.
- Fair comparison: interleaved A/B/A, where A is main edc1936 in the main checkout and B is this worktree, both under the same load (uptime 8-13). B/meanA per stage:
  - sample_simulate: write results 1.00, total 1.00, process wall 1.00, deterministic and histograms 0.99.
  - alachua_simulate_1024: write results 0.67, total 0.93, process wall 1.00.
  - alachua_reproduce: process wall 1.07.
  - arch_store_bench: build 1.14 in the first pass. Rechecked with B1 A1 B2 A2 B3 A3 at 7 warm runs: build B 0.567/0.531 vs A 0.513/0.546/0.564; ipc B 0.104/0.100 vs A 0.098-0.111.
    - B1 (1.867 / 0.397 / 0.614 s) was a load spike: ipc and pq rose 4x too.
- Main itself reports "regression" under this load (A1 exit 1).
- Verdict: KEPT. Write wall per stage is at or below main within noise. No stage regressed beyond noise.
- Fetch wall: synthetic loopback, 20 runs, median, two passes (old / new):
  - ingest 5 MB: 22.36/21.18 and 16.50/17.22 ms.
  - ingest 50 KB: 9.93/9.24 and 8.29/8.87 ms.
  - The sign flips between passes, so this is noise. Verdict: kept.

## NUMBERS
- Tests (WP2 checker's full run): 2923 passed, 1 warning (394.9 s). My final run is in CHECKS.
- atomic_write micro-bench (synthetic: 1000 writes of 200 bytes, x5 runs, median):
  - old raw write + replace: 1137.6 µs
  - old API mkstemp + fsync: 1526.7 µs
  - atomic_write: 1265.5 µs
- SSRF probes (synthetic loopback): about 55 checks, 0 bypass. The checker's script is in the lead session scratchpad.
- write_once race (synthetic): 16 threads, exactly 1 winner.

## CHECKS
Resume 2026-11-05 (rebased head):
- Reality Checker on the rebase: PASS, no confirmed bug.
  - Conflict resolutions kept both sides (bench/cli.py, Makefile, pipeline.py, runs.py, STATUS.md, bench/scale.py, bench/scale_store.py): PASS.
  - `b2p run simulate --counties 11 --draws 1024` in this worktree and in the main checkout at 44b6c63: 17 files each; 14 equal by sha256; run.json, manifest.json and run.log differ only in run id, git commit, start time and timings (the per-file output hashes inside run.json match): PASS.
  - call_lint and import_lint exit 0; only the three named allow keys; planted `os.replace` in bench/scale.py and `urlopen` in bench/scale_store.py are red with file:line: PASS.
  - `pytest bench/tests`: 159 passed; test_io, test_call_lint, test_transport_policy, test_import_lint: 70 passed: PASS.
- My `uv run pytest bench/tests -q`: `159 passed in 54.18s`.
- My `make test lint` (rebased head) exit 0. Tails:
  - pytest: `3029 passed, 1 warning in 344.31s (0:05:44)`
  - app tests: `Tests  128 passed (128)`
  - e2e: `29 passed (10.0s)`
  - ruff: `All checks passed!` and `309 files already formatted`
  - mypy: `Success: no issues found in 68 source files`
  - import_lint and call_lint: silent; tsc typecheck clean.
- `make bench`: not judged (load), see BENCH.
- `graphify update .` run at the rebased head.

Earlier session:
- ARCH-6 writer gate:
  - grep shows os.replace/os.rename only in b2p/io.py plus the two allowlisted spots (jobs.py quarantine, transient.replace): PASS.
  - Lint is red with file:line on planted os.replace, os.rename, Path.rename, `p.replace(q)` and `from os import replace`: PASS.
  - A forged marker is red: PASS.
  - import_lint is red on all three V01 carry-in plants: PASS.
- ARCH-6 fetcher gate:
  - Lint is red on planted urlopen and build_opener, including inside ingest.py (no exemption): PASS.
  - Alias forms are red: PASS.
  - Ingest allowlist tests unchanged and green: PASS.
  - NaviGator replay tests unchanged and green: PASS.
  - SSRF: redirect to an off-list host, private, metadata or mapped IPv6 address, or file/ftp scheme is refused before any send. A DNS name that resolves to a private address is refused by vet_peer (0 bytes sent). Six redirects fail. The first-hop cookie does not reach the redirect. The size cap and drip deadline are enforced: PASS.
- `make test lint` (my run, 2026-11-05) exit 0. Tails:
  - pytest: `2923 passed, 1 warning in 238.91s`
  - app tests: `Tests  128 passed (128)`
  - e2e: `29 passed (7.3s)`
  - ruff: `All checks passed!` and `300 files already formatted`
  - mypy: `Success: no issues found in 66 source files`
  - import_lint and call_lint: silent
  - types.ts: no diff
- Allowlist (call_lint):

| rule | key | file | why |
|---|---|---|---|
| io | (whole file) | engine/b2p/io.py | the writer itself |
| io | jobs-quarantine | api/b2p_api/jobs.py | moves an unreadable job file aside (ARCH-6 FA8 note) |
| io | transient-replace | engine/b2p/transient.py | rename under the stop lock (named in the session prompt) |
| http | (whole file) | engine/b2p/transport.py | the guard itself |
| http | provider-navigator | engine/b2p/compiler/provider.py | TEMPORARY, added 2026-11-05, remove in V05b |

- Skills: caveman, find-skills (no new install; the RUNBOOK-v3 §7 row security-and-hardening and python-patterns was given to the builders), superpowers:test-driven-development (builders), superpowers:verification-before-completion (me).
- graphify CLI query was used before the wide reads. `graphify update .` was run.

LOW notes (no review round):
1. move_dir and swap_dir fsync only the parent folder, not the files inside. After a power loss a run or layer folder could hold torn files. Same as before; a full-tree fsync would slow every run.
2. swap_dir (moved verbatim from store.py) mishandles a stale `<new>-old` folder left by an earlier crash:
   - with a final folder present, every later swap fails with ENOTEMPTY;
   - with no final folder and a failed second rename, the stale folder is installed as final (reproduced).
   - This predates this session.
3. call_lint misses some evasions: `urllib.request.urlretrieve` (the natural one; add it to _OPENERS), keyword or unbound `Path.rename`, shutil.move, getattr/`__import__` forms. None appear in production code.
4. import_lint misses `from b2p import public` followed by `public._x`, and an aliased import_module.
5. One allowlist key covers any number of marked lines in its file.
6. Temp names add 22 characters, so a file name near 255 characters fails with ENAMETOOLONG.
7. calibration.json and the split outputs now follow the umask (0644) instead of mkstemp's 0600 (not secrets).
8. On macOS, fsync is not F_FULLFSYNC.
9. Ingest: the cookie retry gets a fresh 120 s Guard, so the worst case is about 240 s. There was no total cap before.
10. vet_peer's refusal message names the original URL, not the redirect hop.
11. A Guard deadline truncates read1 silently. Ingest checks for it; other open_url callers must check guard.fired.
12. call_lint does not scan oracle/ (no HTTP use there today) or the root conftest.py.
13. (Resume checker) call_lint io rule also misses unbound two-argument `Path.replace(a, b)`. None in production code.
14. (Resume checker) atomic_write temp names `.tmp-*.tmp` are not in .gitignore; after a hard crash one could show as untracked. The guard hook keeps it out of a commit.

## FOR THE TEAM LEAD
1. TEAM NOTE (behaviour change): bill-URL ingest no longer honours HTTPS_PROXY or other env proxies, because transport has no ProxyHandler.
2. TEAM NOTE (behaviour change): ingest now allows at most 5 redirects (urllib allowed 10) and no longer follows a `URI`-only redirect header.
3. Before merge: the branch is rebased onto 44b6c63, but `make bench` and `make bench-baseline SESSION=V05a` still need a quiet machine (load 4 or below); tonight the load stayed at 6 to 66. A Cursor extension host for Shimberg_Competition has used 100% CPU for 2 days; restarting it may help. The report and STATUS edits from the resume are not committed yet.
4. TEAM NOTE for V05b: remove the `provider-navigator` http-lint key when provider.py:261 moves. The unused-key rule turns the lint red if the call goes but the key stays. Consider LOW 3 (urlretrieve) at the same time.
5. Commit and merge wait for your OK.

## NEXT
V05b (provider move onto the Guard, after the S08 lead OK; the YAML loader; DuckDB config). V09, V10 and V12 can use the Guard.

SKILLS USED: caveman, find-skills, security-and-hardening, python-patterns, superpowers:test-driven-development, superpowers:verification-before-completion
READY: unblocks V05b, V11b, V12
