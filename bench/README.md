# Bill2Parcel performance bench

This folder holds `make bench`, the speed check every engine change must pass (ARCH-2, D-1.35).
Session V02 built it.

## How to run

```sh
make bench                      # measure every case, compare with bench/baseline.json
make bench SESSION=V07          # same, with the session id in the record
make bench-baseline SESSION=V07 # measure and write bench/baseline.json (bench machine only)
uv run python -m bench compare old.json new.json   # compare two saved records, no measuring
uv run python -m bench run --cases sample_simulate,arch_qa_sig --warm 3   # a subset
```

Real Alachua cases read the store from `B2P_DATA_DIR` (else `data/`):

```sh
export B2P_DATA_DIR=".../Shimberg_Competition/bill2parcel/data"
```

Without `b2p.duckdb` there, they print `SKIPPED: no data store ...: set B2P_DATA_DIR`.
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
commit and a dirty flag, the UTC date, library versions and the machine: chip, core counts,
memory, OS, architecture and `machine_id` (first 16 hex of a SHA-256 of the platform UUID).
No hostname, user name or serial number is stored.

The fixed bench machine is the team lead's 16 GB Apple M2 laptop (STATUS Decisions section 4,
item 5). Only `bench/baseline.json` is committed.

## The gate (D-1.35)

For each stage, `s = max(baseline spread_rel, candidate spread_rel)`:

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
| 64 | bad usage, or a missing or malformed baseline/record file |

When several apply, the first in this order wins: 64, 3 or 4 (lock), 2, 1, 5, 6. Usage and
the baseline file are checked before the lock is taken or anything is measured, so a bad
or missing `--baseline` is 64 even while another session holds the lock.

These are the codes of `uv run python -m bench ...`. `make bench` and `make bench-baseline`
print the same message, but make itself exits 2 on any failed recipe (it shows the
script's code as `Error N`); scripts that need the exact code call `python -m bench`.
