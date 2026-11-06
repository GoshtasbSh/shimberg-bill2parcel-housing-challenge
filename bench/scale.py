"""This module runs the scale bench (AMENDMENT-A1 A1-3a): b2p run simulate on replica
stores of 1, 10 or 67 counties, with one scenario or the default five.

Session V02b made it. Each run goes through /usr/bin/time -l so both macOS memory
numbers (peak memory footprint and maximum resident set size) are kept next to wall and
CPU time. Rows are informational: they are written to bench/results and, with
--record, under the "scale" key of bench/baseline.json; no gate reads them.
"""

import contextlib
import json
import os
import re
import shutil
import signal
import subprocess
import sys
import tempfile
import threading
import time
from collections.abc import Callable
from dataclasses import asdict, dataclass
from datetime import UTC, datetime
from pathlib import Path
from types import FrameType
from typing import Any

from b2p.runnames import DEFAULT_SCENARIOS

from bench.cases import _b2p, parse_run_log
from bench.lock import BenchLock, LockTimeout, StaleLock, lock_path
from bench.machine import git_state, load_avg, load_dict, machine_info
from bench.runner import scrub
from bench.scale_store import MAX_COUNTIES, Replica, ensure_replica
from bench.stats import summarize

REPO = Path(__file__).resolve().parents[1]
TIME = "/usr/bin/time"
ONE_SCENARIO = "adu-benchmark"  # the single-bill case: the ADU benchmark rules
DEFAULT_SIZES = "1"  # A3: x10 and x67 run only on the statewide server
DEFAULT_DRAWS = 1024
_REAL = re.compile(r"^\s*([\d.]+)\s+real\s+([\d.]+)\s+user\s+([\d.]+)\s+sys\s*$", re.M)
_RSS = re.compile(r"^\s*(\d+)\s+maximum resident set size\s*$", re.M)
_FOOT = re.compile(r"^\s*(\d+)\s+peak memory footprint\s*$", re.M)
METRIC_NAMES = (
    "wall_s",
    "cpu_s",
    "user_s",
    "sys_s",
    "cores_avg",
    "max_rss_bytes",
    "peak_footprint_bytes",
)


@dataclass
class TimeStats:
    """The numbers /usr/bin/time -l prints on macOS (memory in bytes)."""

    real_s: float
    user_s: float
    sys_s: float
    max_rss_bytes: int
    peak_footprint_bytes: int

    @property
    def cpu_s(self) -> float:
        return self.user_s + self.sys_s

    @property
    def cores_avg(self) -> float:
        return self.cpu_s / self.real_s if self.real_s > 0 else 0.0


def parse_time_l(text: str) -> TimeStats:
    """Parse /usr/bin/time -l output; raise ValueError when a number is missing.

    Peak memory footprint is the one that counts: maximum resident set size can read
    several times lower.
    """
    real, rss, foot = _REAL.search(text), _RSS.search(text), _FOOT.search(text)
    if real is None or rss is None or foot is None:
        raise ValueError("time -l output lacks real/user/sys, RSS or peak footprint")
    return TimeStats(
        real_s=float(real[1]),
        user_s=float(real[2]),
        sys_s=float(real[3]),
        max_rss_bytes=int(rss[1]),
        peak_footprint_bytes=int(foot[1]),
    )


def _numbers(text: str, low: int, high: int, what: str) -> list[int]:
    try:
        found = sorted({int(p) for p in text.split(",")})
    except ValueError:
        raise ValueError(f"{what} must be whole numbers, got {text!r}") from None
    if not all(low <= n <= high for n in found):
        raise ValueError(f"{what} must be {low} to {high}, got {text!r}")
    return found


def parse_sizes(text: str) -> list[int]:
    """Parse --sizes 1,10,67 into sorted county counts (each 1 to 67)."""
    return _numbers(text, 1, MAX_COUNTIES, "sizes")


def parse_scenarios(text: str) -> list[int]:
    """Parse --scenarios 1,5 into scenario counts: 1 (one bill) or 5 (default set)."""
    found = _numbers(text, 1, scenario_count_default(), "scenarios")
    if not set(found) <= {1, scenario_count_default()}:
        raise ValueError(f"scenarios must be 1 or {scenario_count_default()}")
    return found


def scenario_count_default() -> int:
    """Return how many scenarios b2p run simulate runs by default (5)."""
    return len(DEFAULT_SCENARIOS)


def scenario_args(count: int) -> list[str]:
    """Return the --scenarios argument for a run: one bill, or none (engine default)."""
    return ["--scenarios", ONE_SCENARIO] if count == 1 else []


@dataclass
class RunSample:
    """One simulate run: wall, CPU, memory in bytes and the engine stage timers."""

    wall_s: float
    user_s: float
    sys_s: float
    cores_avg: float
    max_rss_bytes: int
    peak_footprint_bytes: int
    stages: dict[str, float]

    @property
    def cpu_s(self) -> float:
        return self.user_s + self.sys_s

    def values(self) -> dict[str, float]:
        """Return the metrics of METRIC_NAMES by name."""
        return {
            "wall_s": self.wall_s,
            "cpu_s": self.cpu_s,
            "user_s": self.user_s,
            "sys_s": self.sys_s,
            "cores_avg": self.cores_avg,
            "max_rss_bytes": float(self.max_rss_bytes),
            "peak_footprint_bytes": float(self.peak_footprint_bytes),
        }


def run_tree(cmd: list[str], cwd: Path, env: dict[str, str] | None) -> tuple[int, str]:
    """Run cmd in its own process group and return (exit code, stderr).

    /usr/bin/time starts b2p as its own child, so killing only the direct child
    would leave b2p running as an orphan that holds memory after the bench lock is
    freed. On any exception (a signal handler's SystemExit, KeyboardInterrupt) the
    whole group is killed and reaped before the exception goes on.
    """
    p = subprocess.Popen(  # noqa: S603
        cmd,
        cwd=cwd,
        env=env,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.PIPE,
        text=True,
        start_new_session=True,
    )
    try:
        _, err = p.communicate()
    except BaseException:
        with contextlib.suppress(ProcessLookupError):
            os.killpg(p.pid, signal.SIGKILL)
        p.wait()
        raise
    return p.returncode, err


def run_once(rep: Replica, scenarios: int, draws: int, work: Path) -> RunSample:
    """Run b2p run simulate on every county of the replica under /usr/bin/time -l."""
    out = Path(tempfile.mkdtemp(prefix="run-", dir=work))
    cmd = [
        TIME,
        "-l",
        _b2p(),
        "run",
        "simulate",
        "--counties",
        ",".join(str(c) for c in rep.counties),
        "--draws",
        str(draws),
        "--out",
        str(out),
        *scenario_args(scenarios),
    ]
    env = {**os.environ, "B2P_DATA_DIR": str(rep.path)}
    try:
        t = time.perf_counter()
        code, err = run_tree(cmd, cwd=REPO, env=env)
        wall = time.perf_counter() - t
        if code != 0:
            raise RuntimeError(f"b2p exited {code}: {err[-800:]}")
        stats = parse_time_l(err)
        runs = [d for d in out.iterdir() if d.is_dir() and not d.name.startswith(".")]
        if len(runs) != 1:
            raise RuntimeError(f"expected one run folder, found {len(runs)}")
        stages = parse_run_log((runs[0] / "run.log").read_text(encoding="utf-8"))
    finally:
        shutil.rmtree(out, ignore_errors=True)  # a 67 county run folder is large
    stages["process wall"] = wall
    cpu = stats.cpu_s
    return RunSample(
        wall_s=wall,
        user_s=stats.user_s,
        sys_s=stats.sys_s,
        cores_avg=cpu / wall if wall > 0 else 0.0,
        max_rss_bytes=stats.max_rss_bytes,
        peak_footprint_bytes=stats.peak_footprint_bytes,
        stages=stages,
    )


def _sample_dict(s: RunSample) -> dict[str, Any]:
    d = asdict(s)
    d["cpu_s"] = s.cpu_s
    return d


def measure_row(
    rep: Replica,
    scenarios: int,
    warm: int,
    draws: int,
    run: Callable[[Replica, int, int, Path], RunSample] | None = None,
    load: Callable[[], tuple[float, float, float] | None] = load_avg,
) -> dict[str, Any]:
    """Measure one size and scenario set: 1 cold run kept apart, then warm runs.

    Returns the row (status ok, or error with the reason; a failed run never raises).
    The warm runs give median, min, max, samples and spread_rel per metric and stage.
    """
    runner = run if run is not None else run_once
    row: dict[str, Any] = {
        "name": f"x{rep.n}_s{scenarios}",
        "size": rep.n,
        "scenarios": scenarios,
        "scenario_ids": [ONE_SCENARIO] if scenarios == 1 else list(DEFAULT_SCENARIOS),
        "draws": draws,
        "warm_runs": warm,
        "store": {
            "counties": rep.n,
            "parcel_rows": rep.parcel_rows,
            "disk_bytes": rep.disk_bytes,
            "build_s": rep.build_s,
            "cache_hit": rep.cache_hit,
            "replica_id": rep.key,
        },
    }
    start = load_dict(load())
    began = time.perf_counter()
    try:
        with tempfile.TemporaryDirectory(prefix="b2p-scale-") as tmp:
            work = Path(tmp)
            cold = runner(rep, scenarios, draws, work)
            samples = [runner(rep, scenarios, draws, work) for _ in range(warm)]
    except Exception as exc:  # a broken run is reported, the other rows still run
        row |= {"status": "error", "reason": scrub(str(exc))[-2000:]}
        row["load"] = {"start": start, "end": load_dict(load())}
        return row
    row["status"] = "ok"
    row["cold"] = _sample_dict(cold)
    row["metrics"] = {
        m: summarize([s.values()[m] for s in samples]) for m in METRIC_NAMES
    }
    row["stages"] = {
        st: summarize([s.stages[st] for s in samples])
        for st in samples[0].stages
        if all(st in s.stages for s in samples)
    }
    row["row_wall_s"] = time.perf_counter() - began
    row["load"] = {"start": start, "end": load_dict(load())}
    return row


def _engine_sha() -> str | None:
    """Return the git sha of the tree the b2p package is imported from, if any."""
    import b2p

    here = Path(b2p.__file__).resolve().parent
    try:
        out = subprocess.run(  # noqa: S603
            ["git", "-C", str(here), "rev-parse", "HEAD"],  # noqa: S607
            capture_output=True,
            text=True,
            check=False,
            timeout=10,
        )
    except (OSError, subprocess.TimeoutExpired):
        return None
    return out.stdout.strip() or None if out.returncode == 0 else None


def run_labels(session: str) -> dict[str, Any]:
    """Return the labels of every recorded row: session, machine, shas, python."""
    git = git_state()
    return {
        "session": session,
        "machine_id": machine_info()["machine_id"],
        "parent_sha": git["parent_sha"],
        "python": sys.version.split()[0],
        "engine_sha": _engine_sha(),
        "engine_tree": git["engine_tree"],
        "dirty": git["dirty"],
    }


def label_row(row: dict[str, Any], labels: dict[str, Any]) -> dict[str, Any]:
    """Return the row with the labels added."""
    return {**row, **labels}


def _dump(data: object) -> str:
    return json.dumps(data, indent=2, sort_keys=True) + "\n"


def _write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".json.tmp")
    tmp.write_text(text, encoding="utf-8")
    os.replace(tmp, path)


def merge_scale(path: Path, rows: dict[str, dict[str, Any]]) -> None:
    """Add rows under the "scale" key of the baseline file, keyed by row name.

    A row with the same name is replaced; every other key (the cases included) keeps
    its exact text. Refuses a file that is not in the bench's own JSON layout, since
    rewriting it could change the existing cases.
    """
    text = path.read_text(encoding="utf-8")
    data = json.loads(text)
    if _dump(data) != text:
        raise ValueError(
            f"{path} is not in the canonical bench JSON layout; not merged"
        )
    data.setdefault("scale", {}).update(rows)
    _write(path, _dump(data))


def _load1(row: dict[str, Any]) -> str:
    start = row["load"]["start"]
    return f"{start['1m']:.2f}" if start else "n/a"


def _print_row(row: dict[str, Any]) -> None:
    if row["status"] != "ok":
        print(f"{row['name']:<8} ERROR: {row['reason'].splitlines()[0]}")
        return
    m, st = row["metrics"], row["store"]
    gb = 1e9
    print(
        f"{row['name']:<8} parcels {st['parcel_rows']:>9,}  "
        f"wall {m['wall_s']['median']:8.2f} s (spread "
        f"{m['wall_s']['spread_rel'] * 100:4.1f}%)  cpu {m['cpu_s']['median']:8.2f} s  "
        f"cores {m['cores_avg']['median']:4.2f}  "
        f"footprint {m['peak_footprint_bytes']['median'] / gb:6.2f} GB  "
        f"rss {m['max_rss_bytes']['median'] / gb:6.2f} GB  "
        f"load {_load1(row)}"
    )
    for name, s in row["stages"].items():
        print(f"           stage {name:<42} {s['median']:9.3f} s")


def _fail(message: str, code: int = 64) -> int:
    print(f"bench: {message}", file=sys.stderr)
    return code


def run_command(args: Any, cap: float) -> int:
    """Run `bench scale`: build replicas, measure each size and scenario set, record.

    Exit codes: 0 done, 5 a row failed (nothing is recorded), 7 load above the cap at
    the start (nothing built or measured), 64 bad usage, 3 and 4 the bench lock.
    """
    try:
        sizes, sets = parse_sizes(args.sizes), parse_scenarios(args.scenarios)
    except ValueError as exc:
        return _fail(str(exc))
    if args.warm < 1 or args.draws < 1:
        return _fail("--warm and --draws must be at least 1")
    guard = not args.no_load_guard
    if args.record and not guard:
        return _fail("--record cannot be used with --no-load-guard")
    session = args.session or os.environ.get("SESSION") or "unknown"
    if args.record and session == "unknown":
        return _fail("--record needs --session or SESSION=Vnn")
    baseline = Path(args.baseline)
    if args.record and not baseline.is_file():
        return _fail(f"baseline {baseline} is not a file")
    data = Path(os.environ.get("B2P_DATA_DIR") or REPO / "data")
    if not (data / "parcels-fgio" / "co_no=11" / "part.parquet").is_file():
        return _fail(f"no source store under {data}: set B2P_DATA_DIR")
    lock = BenchLock(
        lock_path(),
        session,
        poll=args.lock_poll,
        timeout=args.lock_timeout,
        command="bench scale",
    )
    old: dict[int, Any] = {}
    if threading.current_thread() is threading.main_thread():

        def _term(signum: int, frame: FrameType | None) -> None:
            raise SystemExit(128 + signum)

        # SystemExit unwinds through the lock and the temp folders, which clean up.
        old = {s: signal.signal(s, _term) for s in (signal.SIGTERM, signal.SIGINT)}
    try:
        with lock:
            load_start = load_avg()
            if guard and load_start is not None and load_start[0] > cap:
                return _fail(f"load {load_start[0]:.2f} above cap {cap}: not judged", 7)
            if not guard:
                print(
                    "bench: LOAD GUARD OFF: smoke run on a busy machine, "
                    "NOT recordable (--record refused)"
                )
            began = time.perf_counter()
            rows: dict[str, dict[str, Any]] = {}
            labels = run_labels(session)
            for n in sizes:
                rep = ensure_replica(data, n)
                how = "cached" if rep.cache_hit else f"built in {rep.build_s:.1f} s"
                print(
                    f"bench: replica x{n} {how}, {rep.parcel_rows:,} parcels, "
                    f"{rep.disk_bytes / 1e9:.2f} GB on disk ({rep.path})"
                )
                for sc in sets:
                    row = label_row(measure_row(rep, sc, args.warm, args.draws), labels)
                    rows[row["name"]] = row
                    _print_row(row)
            record = {
                "kind": "scale",
                **labels,
                "date_utc": datetime.now(UTC).isoformat(timespec="seconds"),
                "machine": machine_info(),
                "load_guard": "on" if guard else "off",
                "load": {
                    "start": load_dict(load_start),
                    "end": load_dict(load_avg()),
                    "cap": cap,
                    "cap_label": "estimate",
                },
                "warm": args.warm,
                "total_wall_s": time.perf_counter() - began,
                "rows": rows,
            }
            stamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")
            out = Path(args.results_dir) / f"{stamp}-scale.json"
            _write(out, _dump(record))
            print(f"bench: scale results written to {out}")
            bad = [n for n, r in rows.items() if r["status"] != "ok"]
            if bad:
                return _fail(f"scale row failed: {', '.join(bad)}; not recorded", 5)
            if args.record:
                merge_scale(baseline, rows)
                print(f"bench: scale rows recorded in {baseline}")
            return 0
    except StaleLock as exc:
        return _fail(str(exc), 3)
    except LockTimeout as exc:
        return _fail(str(exc), 4)
    finally:
        for sig, handler in old.items():
            signal.signal(sig, handler)
