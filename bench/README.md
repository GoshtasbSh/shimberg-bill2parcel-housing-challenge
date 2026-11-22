# Bill2Parcel performance bench

This folder holds `make bench`, the speed check every engine change must pass (ARCH-2, D-1.35).
Session V02 built it; session V02b added the load guard (exit 7), the baseline-only spread rule
and the opt-in scale bench (`make bench-scale`, see Scale bench below).

## How to run

```sh
make bench                      # measure every case, compare with bench/baseline.json
make bench SESSION=V07          # same, with the session id in the record
make bench-baseline SESSION=V07 # measure and write bench/baseline.json (bench machine only)
# bench baseline keeps an existing "scale" key of the file as it is
uv run python -m bench compare old.json new.json   # compare two saved records, no measuring
uv run python -m bench run --cases sample_simulate,arch_qa_sig --warm 3   # a subset
```

Real Alachua cases read the store from `B2P_DATA_DIR` (else `data/`):

```sh
export B2P_DATA_DIR=".../Shimberg_Competition/bill2parcel/data"
```

Without `b2p.duckdb` there, they print `SKIPPED: no data store ...: set B2P_DATA_DIR`.
`alachua_walknet` needs no store but the county 11 partitions of roads-tiger, transit-ntad and
parcels-fgio; without one it prints `SKIPPED: no roads-tiger ... data for county 11 under
B2P_DATA_DIR` (main data gets the walk layers at the V22 merge step).
With no baseline that is fine; against a baseline that measured them it is exit 6
(incomplete), never a silent pass. `--cases a,b` limits the run and the gate to the named
cases (cases not named are not judged; a named case that skips still gives exit 6).
Selecting `alachua_reproduce` also runs `alachua_simulate_1024`, the run it reproduces.

## Cases

| Case | What runs | Stages |
|---|---|---|
| `alachua_simulate_1024` | `b2p run simulate --counties 11 --draws 1024` on real data | run.log timers (chunk stages summed) plus `process wall` |
| `alachua_reproduce` | `b2p reproduce` on the last run above | `process wall` |
| `sample_simulate` | the synthetic store of `make reproduce-sample`, simulated | run.log timers plus `process wall` |
| `alachua_walknet` | `cases/walknet.py` on real Alachua (V22): walk graph build (roads-tiger county 11 partition, 805 m buffer included), snaps and class Dijkstra, the default parcel-joins transit stage (`parcels._transit`, no boundary pass), then the same transit stage on the opt-in D-1.29 boundary path (`B2P_TRANSIT_BOUNDARY=1` in a store build: boundary points read, densified and measured in the one pass per class; its cost is that stage less the default one) | wall per stage timed inside one process per run; `peak_rss_default_mb` (after the default stage) and `peak_rss_mb` (after the opt-in pass), graph nodes, parcels, stops and distinct boundary points as metrics |
| `arch_store_bench` | `cases/arch/store_bench.py` build, pq, ipc | wall per step, printed MB, ms and RSS as metrics |
| `arch_fit_bench` | `cases/arch/fit_bench.py` | wall; ns/atom, us/cell, histogram errors as metrics |
| `arch_qa_sig` | `cases/arch/qa/sig.py` | wall; sigmoid ns/eval as a metric |
| `arch_qa_store` | `cases/arch/qa/mk.py` then `rd.py` pq and ipc | wall per step; max RSS as metrics |
| `arch_ar1_falsepass` | `cases/arch/qa/ar1_falsepass.py` (a statistics check) | wall; printed pass rates as metrics |

The `cases/arch` scripts are copies of the 11-ARCHITECTURE design benchmarks, kept as they
were (lint skips them). Every case runs in a subprocess with the repo's `.venv` Python inside
a temporary folder, so no `.parquet`, `.arrow` or run folder is left in the repo. Metrics are
recorded but never gated; only stage times are.

## Protocol

Per case: one cold run, thrown away, then 5 warm runs (`--warm N` changes it). For every stage
the record keeps the median, min, max, the samples and `spread_rel = (max - min) / median`.
The record (`bench/results/<utc>.json`, not committed) also holds the session, the parent
commit and a dirty flag, the UTC date, library versions (Python included), the load averages (1, 5 and 15 minutes, read at the start and at the end) and the machine: chip, core counts,
memory, OS, architecture and `machine_id` (first 16 hex of a SHA-256 of the platform UUID).
No hostname, user name or serial number is stored.

The fixed bench machine is the team lead's 16 GB Apple M2 laptop (STATUS Decisions section 4,
item 5). Only `bench/baseline.json` is committed.

## The gate (D-1.35)

For each stage, `s` is the BASELINE `spread_rel` only (since V02b; the candidate spread no
longer counts, because a noisy candidate used to loosen the limit and hide a real slowdown):

- `s < 5%`: allowed slowdown is 10%
- otherwise: allowed slowdown is `2 x s`, capped at 25%

A stage is flagged when `candidate median > baseline median x (1 + allowed)`. Stages whose
baseline median is under 20 ms must also be more than 5 ms slower (noise floor; both numbers
are an `estimate` chosen in V02, recorded in the JSON). A flagged case is measured once more
(cold + 5 warm); if the same stage is still over, the regression is CONFIRMED and must be
reverted. A baseline case or stage the candidate did not measure (skipped, absent, errored,
or a median that is not a finite number above 0) fails the gate: exit 5 when a case errored,
else exit 6, with every such case/stage and its reason printed. A crash during the confirm
run is exit 5, never a pass. A baseline from another machine is not compared.

`bench baseline` never writes `baseline.json` when a case errored (exit 5) or skipped
(exit 6). Error text stored in a record has the repo path replaced by `<repo>` and the home
folder by `~`. Baseline and record files are checked on load (`schema_version`,
`machine.machine_id`, a `cases` object, a finite median above 0 and a finite `spread_rel`
of 0 or more per stage); a missing, non-JSON or malformed file is exit 64 with a one-line
message. An explicit `--baseline <path>` that does not exist or is not a file is exit 64;
only the default `bench/baseline.json` may be absent (`no baseline ...; gate skipped`,
exit 0, for a machine with no baseline yet).

## The load guard (V02b)

Timings taken on a busy machine give false regressions, so `bench run` and `bench baseline`
read the load averages (`os.getloadavg()`, 1, 5 and 15 minutes) and refuse to judge when the
1-minute value is above the cap: exit 7 and `load 9.31 above cap 4.0: not judged`. Load is
read three times in `bench run`: before the cases run (refuse early, nothing measured, lock
released), after the cases and before the verdict, and after the confirm run. Any reading
over the cap gives exit 7, and 7 beats every verdict, a confirmed regression (1) included;
the record is still written to `bench/results/` for information, without a gate section.
`bench baseline` also exits 7 above the cap and writes no baseline, so baselines are taken
only on a quiet machine. Every record (results and baseline) stores `load.start` and
`load.end` (`1m`, `5m`, `15m`) and the cap used.

Cap: 4.0, an `estimate` (no official source). Reason: the V02 baseline was measured at
1-minute load 2.88-3.44 (macOS background services on the fixed 16 GB M2, machine id
`47cb8b30a5dfd124`); a quiet check at load 2.5-4.4 passed; runs at load 7-9 and 19.8 gave
uniform false "confirmed" regressions. Team lead rule: no revert on a red bench unless the
load was 4 or less. Override with `--max-load X` or the environment variable
`B2P_BENCH_MAX_LOAD`; the flag wins. A value that is not a finite number above 0 is exit 64.
The old committed `baseline.json` has no `load` field and still loads.

## The bench lock

Only one session measures at a time. `make bench` makes the folder
`Shimberg_Competition/worktrees/.bench.lock` (found through the main `.git`; set
`B2P_BENCH_LOCK` to override) with an `owner` file (session, pid, start time) and holds it for
the whole measurement, confirm run included. A second session prints
`waiting for bench lock held by <session> pid <pid>` and polls every 2 s (`--lock-timeout N`
stops waiting). If the holder's process is gone, the bench stops with
`stale bench lock (pid N dead): ask the team lead before removing` and leaves the lock alone.
An owner file whose pid is not a number is
treated the same way (stale, exit 3). The lock is released on success, error, Ctrl-C and
SIGTERM. Known LOW gaps, left as they are: a dead holder's pid reused by a new process looks
alive (the bench waits instead of reporting stale), and a holder killed between `mkdir` and
writing `owner` is reported stale only after 10 s.

## Exit codes

| Code | Meaning |
|---|---|
| 0 | pass (or no baseline yet) |
| 1 | confirmed regression (`compare`: regression, no confirm run possible) |
| 2 | baseline from another machine, not compared |
| 3 | stale bench lock |
| 4 | gave up waiting for the lock (`--lock-timeout`) |
| 5 | a case failed to run (first run or confirm run) |
| 6 | incomplete: a baseline case or stage was not measured (skipped, absent, no median) |
| 7 | machine load above the cap: not judged (`bench run`), baseline not written (`bench baseline`) |
| 64 | bad usage, or a missing or malformed baseline/record file |

When several apply, the first in this order wins: 64, 3 or 4 (lock), 7 (load), 2, 1, 5, 6. Usage and
the baseline file are checked before the lock is taken or anything is measured, so a bad
or missing `--baseline` is 64 even while another session holds the lock.

These are the codes of `uv run python -m bench ...`. `make bench` and `make bench-baseline`
print the same message, but make itself exits 2 on any failed recipe (it shows the
script's code as `Error N`); scripts that need the exact code call `python -m bench`.

## Scale bench (V02b, AMENDMENT-A1 A1-3a)

Opt-in, never part of `make bench` (which stays about a minute). It times
`b2p run simulate` (1,024 draws, the assumption set's counties per chunk) on synthetic
replica stores that copy Alachua into 1, 10 or 67 fake counties.

```sh
export B2P_DATA_DIR=".../Shimberg_Competition/bill2parcel/data"   # source store, read only
uv run python -m bench scale --sizes 1 --scenarios 1,5 --warm 5 --record --session Vnn
make bench-scale SIZES=1 SCENARIOS=1,5 WARM=5 RECORD=1 SESSION=Vnn   # same
# statewide server only (A3): B2P_STATEWIDE=1 make bench-scale SIZES=1,10,67 ...
uv run python -m bench scale --sizes 1 --scenarios 1 --warm 1 --no-load-guard   # smoke run
```

Options: `--sizes` (county counts 1 to 67, default `1`; team lead rule A3 of 2026-11-06: sizes above 1 are refused with exit 64 unless `B2P_STATEWIDE=1`, set only on the statewide server; the x10 and x67 rows in baseline.json were measured by V02b before A3), `--scenarios` (`1` = one bill,
`adu-benchmark`; `5` = the engine's default set; default `1,5`), `--warm N` (default 5; an
x67 run takes about 4 to 5 minutes on the old engine, so use `--warm 1` or `2` for a first
look), `--draws` (default 1,024), `--record`, `--no-load-guard`, `--max-load`,
`--lock-timeout`, `--session`, `--baseline`, `--results-dir`.

**Replica.** Fake county k (DOR number 11 to 10 + N, FIPS from `b2p.store.COUNTY_FIPS`) is
Alachua's parcel polygons, NAL attributes, impact fees, `parcel_place` and `parcel_joins`
with `co_no` (and `county_fips`) relabelled. County 11 is Alachua itself, byte for byte.
The statewide layers (rents, income limits, millage, BEBR, construction cost, permits)
keep each county's own rows; a county with none gets Alachua's rows relabelled (in the
real store all 67 counties have rows, so nothing is added). Counties, places and ACSC are
copied as they are. Flood, transit and zoning layers are not copied: the simulation never
reads them (the parcel joins hold their result) and they would add about 40 MB per county.
The Parquet files copy the source's compression, row group size and statistics setting.
The store file is made with the engine's own `store._create_views`, so the engine reads a
replica as a normal store (`co_no=NN` folders, same view names). The source is only read.

**Cache.** `worktrees/.scale-cache/` (outside the repo and outside Dropbox sync; override
with `B2P_SCALE_CACHE`; also listed in `.gitignore`). A replica folder is named
`x<N>-<fingerprint>-b<builder version>`; the fingerprint is a SHA-256 of path, size and
mtime of every source file the builder reads plus `b2p.duckdb`, and of the content of
`engine/b2p/parcels_view.sql`, `parcels_view.py` and `store.py` (found through `b2p.__file__`;
the replica's `b2p.duckdb` embeds that view SQL). The same key is a hit and
nothing is rebuilt; a changed source file or a new `BUILDER_VERSION` (in
`bench/scale_store.py`) is a miss, and the older replica of that size is deleted.
`meta.json` is written last and atomically with `"complete": true`; a folder without it
is rebuilt. Measured here (real
Alachua store, load 15 on a shared machine): x10 builds in 1.4 s and takes 227 MB; x67 builds
in 7.9 s, holds 7,231,578 parcel rows and takes 1.46 GB (apparent size). Keep about 1.5 GB
free for x67 plus the cache of the smaller sizes (about 0.25 GB).

**Protocol.** Per row (size x scenario set): 1 cold run kept apart, then `--warm` warm runs.
Each run is `/usr/bin/time -l b2p run simulate ...`; the run folder is deleted after the
run is read. Recorded per row:

| Field | Meaning |
|---|---|
| `metrics.wall_s`, `cpu_s`, `user_s`, `sys_s` | process wall (perf counter) and CPU seconds |
| `metrics.cores_avg` | `cpu_s / wall_s` |
| `metrics.peak_footprint_bytes` | macOS "peak memory footprint" (the number that matters) |
| `metrics.max_rss_bytes` | macOS "maximum resident set size" (can read up to 4x lower) |
| `stages` | engine run.log timers (chunk stages summed) plus `process wall` |
| `store` | counties, parcel rows, disk bytes, build seconds, cache hit, `replica_id` (the cache folder name; not called `key`, which trips the gitleaks generic-api-key rule) |
| `cold`, `warm_runs` | the cold sample, the warm count |
| `load.start`, `load.end` | 1, 5 and 15 minute load averages around the row |
| `session`, `machine_id`, `parent_sha`, `python`, `engine_sha`, `engine_tree`, `dirty` | labels |

Each metric and stage has median, min, max, samples and `spread_rel` over the warm runs.
`engine_sha` is the git sha of the tree `b2p` is imported from (the repo's `.venv` points
at the worktree's own `engine/`). `engine_tree` is the git tree hash of `engine/` exactly as
it was on disk, uncommitted edits included (also stored in every `bench run` and `bench baseline`
record): after a commit, `git rev-parse <commit>:engine` gives the same hash when the measured
code is the committed code, so a row measured on a dirty tree stays traceable.

**Recording and the guard.** Results always go to `bench/results/<utc>-scale.json`. With
`--record` the rows are merged under the `"scale"` key of `bench/baseline.json`, keyed
`x<N>_s<scenarios>` (a row of the same name is replaced); `cases` and every other key keep
their exact text. A row that failed gives exit 5 and nothing is recorded. The scale bench
takes the same bench lock and the same load guard as `bench run`: the 1-minute load is read
once at the start (a run's own load would trip a check after the run), above the cap it is
exit 7 with nothing built or measured. SIGTERM and SIGINT kill the whole engine process group (b2p runs under /usr/bin/time in its own session, so no orphan is left), release the lock and delete the temp folder (exit 143 and
130), as for `bench run`. `bench baseline` keeps the `"scale"` key of the file it rewrites. `--no-load-guard` is for smoke runs only: output says
`LOAD GUARD OFF ... NOT recordable`, the result file has `"load_guard": "off"`, and
`--record` with it is exit 64. Scale rows are informational: no gate reads them, because a
per-stage gate needs a quiet-machine history of several rows first.
