# Session V05b: ARCH-6 provider + YAML, B2 DuckDB config

This report records session V05b. It moves the NaviGator call onto transport.Guard, makes one guarded YAML loader, and sets DuckDB memory and threads from config.

Branch v3/V05b. Base main 6ae44a8. Commits: cf33d09 (WP1), bb49d7a (WP2), bbbb174 (merge main 78fd408 = V03, per project lead note). Local commits only, not pushed.
Agent runs: 4 of 8 (WP1 Software Architect + Reality Checker; WP2 Spatial Data Scientist + Model QA Specialist). Review rounds: 0.
TEAM LEAD before start: S08 lead message sent? YES (STATUS Decisions TL3, 2026-11-07).

## DONE

WP1 (ARCH-6 provider + one YAML loader + V05a carry-ins):
- engine/b2p/compiler/provider.py: NaviGator POST goes through transport.open_url + Guard (watchdog, byte budget wire_budget(MAX_RESPONSE_BYTES), vet_peer). Own opener and _NoRedirect removed. Key only in first_hop_headers. Redirect -> RedirectRefused -> old message "provider at {host} redirected; redirects are refused".
- engine/b2p/transport.py: open_url gets keyword-only data=, method=, follow_redirects=. A body with follow_redirects=True raises ValueError. check_url runs on hop 0. Empty read after guard.fired raises DeadlinePassed. New is_loopback_url.
- tools/call_lint.py: dated exception `provider-navigator` removed (allow={}). Bans urlretrieve and shutil.move (b2p.io exempt).
- engine/b2p/rules.py: parse_yaml(text, name) shares _load_mapping with read_yaml. engine/b2p/compiler/assemble.py validate_draft_text and layers/zoning-proxy/fetch.py load_lookup use it. _LOADER removed.
- engine/b2p/io.py: atomic_write with mode=None keeps the old file mode.
- engine/b2p/cli.py export_schemas and engine/b2p/pipeline.py _write_funnel write through atomic_write.
- layers/{acsc-boundaries,bebr-projections,construction-cost-bps,counties-census,flood-nfhl,income-limits-fhfc,millage-dor,nal-dor,permits-bps,places-census,rents-hud,transit-gtfs,zoning-proxy,zoning-verified}/fetch.py: allow_local_http = is_loopback_url(base). engine/b2p/download.py re-exports it.
- api/tests/test_compile.py: waits for the pid2 job before the rglob (test-only flaky fix).
- New tests: engine/tests/test_transport_body.py, test_compiler_provider_transport.py, test_yaml_guarded_sites.py, test_atomic_callers.py, test_layer_local_http.py. Edited: test_call_lint.py, test_io.py (append), test_transport_hosts.py, test_yaml_libyaml.py.

WP2 (B2, D-2.5, ARCH-7 config part):
- engine/b2p/store.py: B2P_DUCKDB_MEMORY_LIMIT / B2P_DUCKDB_THREADS parsed by duckdb_config (ASCII fullmatch, bounds memory 256 MiB..physical RAM, threads 1..4 x cores). open_duckdb passes only parsed numbers through duckdb.connect(config=...). No SET, no raw text.
- Every engine/bench connect goes through open_duckdb: store._write_store, store.connect (and the API through connect_store), parcels.py in-memory, bench/scale_store.py, retention._store_pin (V03 connect, routed in the merge).
- New test: engine/tests/test_duckdb_config.py (28 cases).
- Merge bbbb174: V03 _write_store with the b2p_lock row and the pinned/gen_lock/move_file swap kept; pipeline import is `from b2p.io import atomic_write`; nal-dor imports both layer_dir and is_loopback_url.

## NOT DONE

- ARCH-7 neighbours (bbox + Hilbert order instead of STRtree, parcels.py:284-311). Not in this session's scope. The owning session is per RUNBOOK-v2. Not a carryover from V05b.
- Statewide memory sizing (chunk_parcels slope at 50k/100k/250k, Miami-Dade pilot): needs data beyond Alachua. Statewide awaits approval -> Phase S.

## BUGS

- None confirmed by either checker.
- During WP2, mypy flagged the config dict type at store.py. Cause: dict invariance against the duckdb stub type. Fix: the return annotation only, no runtime change. Caught by make lint.

## BENCH

Machine: Apple M2, 8 cores, 16 GB. Baseline bench/baseline.json is V02b's (engine_tree ba0709e). Not refreshed.

WP2 budget, written before the change: Alachua wall <= before +5% per scenario, peak RSS <= before, every stage within +5%.

WP2 `make bench-scale SIZES=1 SCENARIOS=1,5 WARM=5`:
- Before (cf33d09, load 2.67): s1 wall 1.40 s, rss 1.08 GB, det 0.662 s. s5 wall 1.97 s, rss 2.15 GB, det 1.213 s.
- First after run (load 3.46): s1 1.54 s, s5 2.13 s. Non-DuckDB stages slowed by the same amount, so the cause is load.
- Interleaved A/B (old/new/old/new, load 3.2-3.8):

| run | s1 wall | s1 det | s1 rss | s5 wall | s5 det | s5 rss |
|---|---|---|---|---|---|---|
| old | 1.51 s | 0.706 s | 1.07 GB | 2.15 s | 1.314 s | 2.16 GB |
| new | 1.51 s | 0.706 s | 1.07 GB | 2.13 s | 1.311 s | 2.10 GB |
| old | 1.51 s | 0.705 s | 1.07 GB | 2.12 s | 1.305 s | 2.15 GB |
| new | 1.51 s | 0.712 s | 1.08 GB | 2.13 s | 1.311 s | 2.15 GB |

- Verdict: within budget (wall within 1%, RSS equal). Kept.
- WP2 checker: not judged, load 4.19-8.93.

Final `make bench` on bbbb174: exit 7, "load 4.15 above cap 4.0: not judged".
- Results file: bench/results/20261107T063654Z.json (information only).
- Every stage was about +10% against the V02b baseline. That includes scripts no V05b code touches: arch_fit_bench +10.2%, arch_ar1_falsepass +10.0%.
- Reading: load, not code. The judged bench goes to the project lead at the merge gate (bench-when-quiet.sh).

WP1 micro-timings (min of 20 runs, ms):
- read_yaml rules/livelocal.yaml: 8.33 before, 8.29-8.39 after.
- compile draft re-check: 5.67 before, 8.44-8.59 after. +2.8 ms per compile from the guard event scan. Not a bench stage; a compile's model calls take seconds.
- zoning-proxy lookup load: 27.2 before, 4.3 after (C loader).
- _write_funnel: 0.131 before, 0.272 after (fsync, +0.14 ms per scenario).

## NUMBERS

- Synthetic: pytest 3699 passed, 1 warning, 315.02 s (final make test lint, merged tree). Before the merge: 3101 (WP1) and 3129 (WP2).
- Synthetic: vitest 128 passed (7 files). e2e 29 passed, 25 skipped.
- Real Alachua sample: bench-scale figures above. Parcel read (pipeline.read_parcels, x1 replica, 5 runs, median) about 0.17 s at the DuckDB default, 2 GiB, 1 GiB and 512 MiB alike.
- Defaults:
  - threads = os.cpu_count(). This is DuckDB's own default. Source: DuckDB configuration overview, https://duckdb.org/docs/stable/configuration/overview, accessed 2026-11-07.
  - memory_limit = 1 GiB, `estimate`. DuckDB's default is 80% of RAM (same source), 12.7 GiB on this machine, which alone breaks D-2.5's 8 GB summed cap. 1 GiB is 2x the measured Alachua need.
  - Floor 256 MiB, `estimate`: half the smallest limit measured to work.
  - Ceiling 4 threads per core, `estimate`: past that only contention grows.

## CHECKS

- ARCH-6 gate cell (Reality Checker, PASS):
  - NaviGator replay tests unchanged: git diff main is empty on test_compiler_navigator, provider*, recordings, fake_provider and fixtures/compiler.
  - Zero live calls: a socket spy saw 0 non-loopback connects.
  - Lint red on planted urlopen, build_opener, urlretrieve, shutil.move, Path.rename and os.replace in provider.py and ingest.py (no exemption). Forged allow markers also red.
  - jobs-quarantine is the only allowlisted key.
  - Lint exception `provider-navigator` gone; unused-key rule green.
  - Hostile YAML (alias bomb, >1 MB, 4-byte characters, list or scalar, empty, deep nesting, duplicate keys, !!python tag, non-UTF-8) refused at both sites.
  - Provider: redirect refused and the target got 0 hits; 12.5 MB body refused; slow server stopped at 1.00 s; a sentinel key appears in no message, traceback or log.
  - check_url refuses on hop 0. is_loopback_url refuses hostile spellings.
- B2 (Model QA Specialist, PASS):
  - Settings reach every connection: ('1.0 GiB', 8) by default, the env value when set.
  - 22 hostile values refused before any connect.
  - V03 b2p_lock row and swap intact; 108 targeted tests pass.
  - The only duckdb.connect is store.py:149.
- write wall per stage <= baseline (ARCH-2): not judged (load). Lead runs the judged bench.
- Final `make test lint` on bbbb174: EXIT 0.
  - pytest: 3699 passed, 1 warning in 315.02 s.
  - vitest: Tests 128 passed (128).
  - e2e: 29 passed.
  - ruff check: All checks passed!
  - ruff format: 333 files already formatted.
  - mypy: Success: no issues found in 71 source files.
  - import_lint, call_lint OK. NOTICE ok. types: no diff. tsc --noEmit OK.
- `graphify update .`: "No code-graph topology changes detected".
- Skills: security-and-hardening, python-performance-optimization, python-patterns, superpowers:test-driven-development, superpowers:systematic-debugging, superpowers:verification-before-completion, caveman.

LOW (no round started):
- L1: a huge digit memory string (e.g. "1"+"0"*400+"GB") raises OverflowError, not ValueError (store.py:~111). It does not name the variable. retention _Pins.guard does not catch it, so prune crashes with a traceback. Only an operator-set env value reaches this path. Fix: catch OverflowError and re-raise as ValueError.
- L2: build_store reads the env at _write_store, after the long source build. Could validate duckdb_config() once at the start.
- L3: is_loopback_url("http://evil.com\\@127.0.0.1") returns True. Not exploitable, because check_url refuses any `@` (transport.py:70). Make is_loopback_url refuse `@` and `\` on its own.
- L4: parse_yaml raises UnicodeEncodeError on a lone surrogate. Not reachable through compile.
- L5: test_yaml_guarded_sites is a text grep; it misses `from yaml import safe_load`, unsafe_load and compose. The http lint misses star imports.
- L6: no autouse socket-blocking fixture; the zero-live-call result rests on the Loopback seam.
- L7: the open_url traceback frame holds the key in first_hop_headers. The provider converts every expected error, so no leak was seen.
- L8: a read-only connection that spills writes `<store>.tmp` next to b2p.duckdb (DuckDB temp_directory default).

## FOR THE TEAM LEAD

- Project lead: run the judged `make bench` at the merge gate (load was 4.15). If green, refresh bench/baseline.json for V05b.
- Decision: accept +2.8 ms per compile for the guarded YAML re-check of drafts (security over a tiny non-bench cost)?
- TEAM NOTE: the production NaviGator path now has vet_peer. If api.ai.it.ufl.edu resolves to a non-global address (for example a campus IP on UF VPN), the call is refused. One live call off VPN and on VPN should confirm this before demo.
- TEAM NOTE: the statewide server must set B2P_DUCKDB_MEMORY_LIMIT. The 1 GiB default is sized for Alachua and for the D-2.5 8 GB summed cap on a 16 GB machine.
- TEAM NOTE: provider total time is now hard-capped at timeout_s by the watchdog (before: per socket read plus a body deadline).
- The thread default equals the core count and is not tuned against SCENARIO_THREADS=4 (D-2.5). That is a later decision.

## NEXT

- Project lead: judged bench at quiet load, then merge.
- V05c: A1-2 allowlist, adapters and local loopback mode build on open_url(data=, follow_redirects=False).
- The LOW list is open for any later hardening session.

SKILLS USED: caveman, security-and-hardening, python-performance-optimization, python-patterns, superpowers:test-driven-development, superpowers:systematic-debugging, superpowers:verification-before-completion
READY: unblocks V06, V32, V05c
