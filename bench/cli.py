"""This module is the bench command line: run (make bench), baseline
(make bench-baseline) and compare (two JSON records).

Session V02 made it. Exit codes: 0 pass, 1 confirmed regression, 2 baseline from another
machine, 3 stale lock, 4 lock wait timed out, 5 a case failed, 6 incomplete (a baseline
case or stage was not measured), 64 bad usage or a bad record file.
Session V02b added the load guard and baseline-only spread: exit 7 when the 1-minute
load average is above the cap (default 4.0, --max-load or B2P_BENCH_MAX_LOAD). Load is
checked before the cases run and again before the verdict; 7 wins over every verdict.
Session V02b also added `scale` (A1-3a): opt-in simulate runs on replica stores.
"""

import argparse
import json
import math
import os
import signal
import sys
import tempfile
import threading
import time
from datetime import UTC, datetime
from pathlib import Path
from types import FrameType
from typing import Any, NoReturn

from bench import scale
from bench.cases import default_cases
from bench.gate import compare, record_problem
from bench.lock import BenchLock, LockTimeout, StaleLock, lock_path
from bench.machine import load_avg, load_dict
from bench.runner import Case, build_record, check, measure

BENCH = Path(__file__).resolve().parent
BASELINE = BENCH / "baseline.json"
RESULTS = BENCH / "results"
# `estimate`: V02 baseline sat at 1-minute load 2.88-3.44 on the fixed 16 GB M2; runs at
# load 7-9 and 19.8 gave uniform false regressions. No official source sets it.
DEFAULT_MAX_LOAD = 4.0
MAX_LOAD_ENV = "B2P_BENCH_MAX_LOAD"
EPILOG = (
    "exit codes: 0 pass, 1 confirmed regression, 2 baseline from another machine, "
    "3 stale bench lock, 4 lock wait timed out, "
    "5 a case failed (first or confirm run), "
    "6 incomplete: a baseline case/stage was not measured "
    "(skipped, absent, no median), "
    "7 machine load above the cap (--max-load, B2P_BENCH_MAX_LOAD, default 4.0): "
    "not judged, baseline not written, "
    "64 bad usage or a bad baseline/record file"
)


class BadRecord(Exception):
    """A baseline or record file that is missing, not JSON or not a bench record."""


def _why(status: str, reason: str) -> str:
    """Return the first line of a reason without a repeated STATUS: prefix."""
    line = reason.strip().splitlines()[0] if reason.strip() else ""
    prefix = f"{status.upper()}: "
    return line[len(prefix) :] if line.upper().startswith(prefix) else line


class _Parser(argparse.ArgumentParser):
    def error(self, message: str) -> NoReturn:
        self.print_usage(sys.stderr)
        print(f"bench: {message}", file=sys.stderr)
        raise SystemExit(64)


def print_table(cases: dict[str, Any]) -> None:
    """Print case, stage, median seconds, spread and sample count."""
    print(f"{'case':<24} {'stage':<30} {'median s':>10} {'spread':>8} {'n':>3}")
    for name, c in cases.items():
        if c["status"] != "ok":
            why = _why(c["status"], c.get("reason", ""))
            print(f"{name:<24} {c['status'].upper()}: {why}")
            continue
        for st, s in c["stages"].items():
            print(
                f"{name:<24} {st:<30} {s['median']:>10.3f} "
                f"{s['spread_rel'] * 100:>7.1f}% {len(s['samples']):>3}"
            )
        for m, s in c["metrics"].items():
            print(f"{name:<24}   metric {m:<23} {s['median']:>10.4g}")


def print_report(report: dict[str, Any]) -> None:
    """Print the gate rows, missing stages and the verdict."""
    if report["machine_mismatch"]:
        print("bench: baseline was measured on another machine; not compared (exit 2)")
        return
    for r in report["rows"]:
        if "note" in r:
            why = _why(r["note"], r.get("reason", ""))
            print(f"MISSING {r['case']}: {r['note']} in candidate ({why})")
            continue
        flag = "REGRESSION" if r["regression"] else "ok"
        print(
            f"{r['case']:<24} {r['stage']:<30} {r['base_median']:>9.3f} -> "
            f"{r['cand_median']:>9.3f} ({r['change_rel'] * 100:+6.1f}%, "
            f"allowed +{r['threshold'] * 100:.1f}%) {flag}"
        )
    for i in report.get("incomplete", []):
        if i["stage"] != "*" and not i.get("confirm"):
            where = f"{i['case']}/{i['stage']}"
            print(f"MISSING stage {where} in candidate ({i['reason']})")


def print_incomplete(report: dict[str, Any], code: int) -> None:
    """Print the verdict line naming every baseline case/stage not measured."""
    items = report.get("incomplete", [])
    if code not in (5, 6) or not items:
        return
    label = (
        "case failed" if code == 5 else "INCOMPLETE: baseline case/stage not measured"
    )
    parts = []
    for i in items:
        where = i["case"] if i["stage"] == "*" else f"{i['case']}/{i['stage']}"
        run = "confirm run " if i.get("confirm") else ""
        parts.append(f"{where} ({run}{i['status']}: {_why(i['status'], i['reason'])})")
    print(f"bench: {label} (exit {code}): " + "; ".join(parts), file=sys.stderr)


def _load(path: str) -> dict[str, Any]:
    """Read and validate a bench record; raise BadRecord with a plain message."""
    try:
        data = json.loads(Path(path).read_text(encoding="utf-8"))
    except OSError as exc:
        raise BadRecord(f"{path}: cannot read ({exc.strerror or exc})") from None
    except ValueError as exc:
        raise BadRecord(f"{path}: not valid JSON ({exc})") from None
    problem = record_problem(data)
    if problem is not None:
        raise BadRecord(f"{path} is not a bench record: {problem}")
    return dict(data)


def resolve_max_load(flag: str | None) -> float:
    """Return the load cap: the flag, else $B2P_BENCH_MAX_LOAD, else 4.0 (estimate).

    Raises BadRecord (exit 64) for text that is not a finite number above 0.
    """
    env = os.environ.get(MAX_LOAD_ENV)
    if flag is not None:
        text, where = flag, "--max-load"
    elif env is not None:
        text, where = env, MAX_LOAD_ENV
    else:
        return DEFAULT_MAX_LOAD
    try:
        cap = float(text)
    except ValueError:
        cap = math.nan
    if not math.isfinite(cap) or cap <= 0:
        raise BadRecord(f"{where} must be a finite number above 0, got {text!r}")
    return cap


def _over_cap(load: tuple[float, float, float] | None, cap: float) -> str | None:
    """Return the refusal message when the 1-minute load is above cap, else None."""
    if load is None or load[0] <= cap:
        return None
    return f"load {load[0]:.2f} above cap {cap}: not judged"


def _select(spec: str) -> list[Case]:
    cases = default_cases()
    if spec == "all":
        return cases
    if spec == "none":
        return []
    want = {s.strip() for s in spec.split(",") if s.strip()}
    known = {c.name: c for c in cases}
    unknown = sorted(w for w in want if w not in known)
    if unknown:
        print(
            f"bench: unknown case {', '.join(unknown)}; "
            f"known: {', '.join(sorted(known))}"
        )
        raise SystemExit(64)
    todo = list(want)
    while todo:  # a case's prerequisites run too (reproduce needs its simulate)
        for dep in known[todo.pop()].needs:
            if dep not in want:
                print(f"bench: adding {dep} (needed by a selected case)")
                want.add(dep)
                todo.append(dep)
    return [c for c in cases if c.name in want]


def _write(path: Path, record: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".json.tmp")
    tmp.write_text(
        json.dumps(record, indent=2, sort_keys=True) + "\n", encoding="utf-8"
    )
    os.replace(tmp, path)


def _existing_scale(path: Path) -> Any:
    """Return the "scale" value of an existing baseline file, else None (kept as is)."""
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return data.get("scale") if isinstance(data, dict) else None


def _refuse_late(
    record: dict[str, Any],
    refusal: str,
    baseline_mode: bool,
    args: argparse.Namespace,
    start: float,
) -> int:
    """Print the exit 7 refusal after measuring; keep the record, never a baseline."""
    print(f"bench: {refusal} (exit 7)", file=sys.stderr)
    record.pop("gate", None)
    if not baseline_mode:
        record["total_wall_s"] = time.perf_counter() - start
        stamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")
        out = Path(args.results_dir) / f"{stamp}.json"
        _write(out, record)
        print(f"bench: results written to {out} (for information, not judged)")
    return 7


def _measure(args: argparse.Namespace, baseline_mode: bool) -> int:
    cases = _select(args.cases)
    session = args.session or os.environ.get("SESSION") or "unknown"
    if baseline_mode and session == "unknown":
        print("bench: bench-baseline needs SESSION=Vnn", file=sys.stderr)
        return 64
    try:
        cap = resolve_max_load(args.max_load)
    except BadRecord as exc:
        print(f"bench: {exc}", file=sys.stderr)
        return 64
    only = None if args.cases == "all" else {c.name for c in cases}
    baseline: dict[str, Any] | None = None
    explicit = not baseline_mode and args.baseline is not None
    if not baseline_mode and args.baseline is None:
        args.baseline = str(BASELINE)  # implicit default: may be absent (gate skipped)
    if explicit and not Path(args.baseline).is_file():
        print(f"bench: baseline {args.baseline} is not a file", file=sys.stderr)
        return 64
    if not baseline_mode and Path(args.baseline).is_file():
        try:  # checked before taking the lock or measuring anything
            baseline = _load(args.baseline)
        except BadRecord as exc:
            print(f"bench: {exc}", file=sys.stderr)
            return 64
    lock = BenchLock(
        lock_path(),
        session,
        poll=args.lock_poll,
        timeout=args.lock_timeout,
        command="bench baseline" if baseline_mode else "bench run",
    )
    old = None
    if threading.current_thread() is threading.main_thread():

        def _term(signum: int, frame: FrameType | None) -> None:
            raise SystemExit(128 + signum)

        old = signal.signal(signal.SIGTERM, _term)
    try:
        with lock, tempfile.TemporaryDirectory(prefix="b2p-bench-") as tmp:
            load_start = load_avg()
            refusal = _over_cap(load_start, cap)
            if refusal is not None:  # refuse early: nothing is measured
                print(f"bench: {refusal} (exit 7)", file=sys.stderr)
                return 7
            start = time.perf_counter()
            root = Path(tmp)
            record = build_record(
                measure(cases, args.warm, root), session, args.warm, load_start
            )
            load_mid = load_avg()
            record["load"] = {
                "start": load_dict(load_start),
                "end": load_dict(load_mid),
                "cap": cap,
                "cap_label": "estimate",
            }
            print_table(record["cases"])
            refusal = _over_cap(load_mid, cap)
            if refusal is not None:  # load rose during the run: no judgment at all
                return _refuse_late(record, refusal, baseline_mode, args, start)
            code = 0
            errors = [n for n, c in record["cases"].items() if c["status"] == "error"]
            if baseline_mode:
                record["total_wall_s"] = time.perf_counter() - start
                skipped = [
                    n for n, c in record["cases"].items() if c["status"] == "skipped"
                ]
                if errors or skipped:
                    bad = ", ".join(errors) if errors else ", ".join(skipped)
                    code = 5 if errors else 6
                    what = "case failed" if errors else "case skipped"
                    print(
                        f"bench: {what}: {bad}; baseline NOT written (exit {code})",
                        file=sys.stderr,
                    )
                    return code
                kept = _existing_scale(Path(args.out))
                if kept is not None:
                    record["scale"] = kept
                _write(Path(args.out), record)
                print(f"bench: baseline written to {args.out}")
            else:
                base_path = Path(args.baseline)
                if baseline is not None:
                    report, code = check(
                        cases, record, baseline, args.warm, root, only=only
                    )
                    record["gate"] = report
                    print_report(report)
                    if report.get("confirm_rows"):
                        print("confirm run:")
                        print_report(
                            {**report, "rows": report["confirm_rows"], "missing": []}
                        )
                    if report["confirmed"]:
                        print(
                            "bench: CONFIRMED regression "
                            + ", ".join(report["confirmed"])
                        )
                    print_incomplete(report, code)
                    load_end = load_avg()  # the confirm run took time too
                    record["load"]["end"] = load_dict(load_end)
                    refusal = _over_cap(load_end, cap)
                    if refusal is not None:
                        return _refuse_late(record, refusal, False, args, start)
                else:
                    print(f"bench: no baseline at {base_path.name}; gate skipped")
                record["total_wall_s"] = time.perf_counter() - start
                stamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")
                out = Path(args.results_dir) / f"{stamp}.json"
                _write(out, record)
                print(f"bench: results written to {out}")
            print(f"bench: total wall {record['total_wall_s']:.1f} s")
            if code in (0, 6) and errors:
                print(f"bench: case failed: {', '.join(errors)}", file=sys.stderr)
                return 5
            return code
    except StaleLock as exc:
        print(f"bench: {exc}", file=sys.stderr)
        return 3
    except LockTimeout as exc:
        print(f"bench: {exc}", file=sys.stderr)
        return 4
    finally:
        if old is not None:
            signal.signal(signal.SIGTERM, old)


def _compare(args: argparse.Namespace) -> int:
    try:
        base, new = _load(args.base), _load(args.new)
    except BadRecord as exc:
        print(f"bench: {exc}", file=sys.stderr)
        return 64
    report = compare(base, new)
    print_report(report)
    if report["machine_mismatch"]:
        return 2
    if report["regressions"]:
        names = ", ".join(f"{r['case']}/{r['stage']}" for r in report["regressions"])
        print(f"bench: regression {names} (compare only: no confirm run)")
        return 1
    items = report["incomplete"]
    code = 5 if any(i["status"] == "error" for i in items) else 6 if items else 0
    print_incomplete(report, code)
    return code


def build_parser() -> argparse.ArgumentParser:
    """Return the bench command line parser (run, baseline, compare, scale)."""
    p = _Parser(
        prog="python -m bench",
        description="Bill2Parcel performance bench",
        epilog=EPILOG,
    )
    sub = p.add_subparsers(dest="cmd", required=True)
    for name in ("run", "baseline"):
        s = sub.add_parser(name, epilog=EPILOG)
        s.add_argument(
            "--cases", default="all", help="all, none or a comma list of names"
        )
        s.add_argument(
            "--warm", type=int, default=5, help="warm runs per case (default 5)"
        )
        s.add_argument("--session", help="session id, default $SESSION")
        s.add_argument("--lock-timeout", type=float, help="give up waiting after N s")
        s.add_argument("--lock-poll", type=float, default=2.0, help=argparse.SUPPRESS)
        s.add_argument(
            "--max-load",
            default=None,
            help=f"refuse to judge (exit 7) above this 1-minute load average "
            f"(default {DEFAULT_MAX_LOAD:g}, estimate; env {MAX_LOAD_ENV}; flag wins)",
        )
        if name == "run":
            s.add_argument(
                "--baseline",
                default=None,
                help="baseline record (default bench/baseline.json; an explicit "
                "path that is not a file is exit 64)",
            )
            s.add_argument("--results-dir", default=str(RESULTS))
        else:
            s.add_argument("--out", default=str(BASELINE))
    c = sub.add_parser("compare", epilog=EPILOG)
    c.add_argument("base")
    c.add_argument("new")
    _scale_parser(sub)
    return p


def _scale_parser(sub: Any) -> None:
    """Add `bench scale` (V02b, A1-3a): opt-in runs on 1, 10 and 67 county replicas."""
    s = sub.add_parser(
        "scale",
        epilog=EPILOG,
        help="simulate on synthetic 1, 10 and 67 county replica stores (opt-in)",
    )
    s.add_argument(
        "--sizes",
        default=scale.DEFAULT_SIZES,
        help="counties (default 1; above 1 needs B2P_STATEWIDE=1, A3)",
    )
    s.add_argument("--scenarios", default="1,5", help="1 (one bill), 5 (default set)")
    s.add_argument("--warm", type=int, default=5, help="warm runs per row (default 5)")
    s.add_argument("--draws", type=int, default=scale.DEFAULT_DRAWS)
    s.add_argument(
        "--record",
        action="store_true",
        help="write the rows under the scale key of bench/baseline.json",
    )
    s.add_argument(
        "--no-load-guard",
        action="store_true",
        help="skip the load guard for an unrecorded smoke run (refused with --record)",
    )
    s.add_argument("--session", help="session id, default $SESSION")
    s.add_argument("--lock-timeout", type=float, help="give up waiting after N s")
    s.add_argument("--lock-poll", type=float, default=2.0, help=argparse.SUPPRESS)
    s.add_argument("--max-load", default=None, help="load cap (as for run)")
    s.add_argument("--baseline", default=str(BASELINE))
    s.add_argument("--results-dir", default=str(RESULTS))


def _scale(args: argparse.Namespace) -> int:
    try:
        sizes = scale.parse_sizes(args.sizes)
    except ValueError:
        sizes = []  # run_command reports the bad value
    if max(sizes, default=1) > 1 and os.environ.get("B2P_STATEWIDE") != "1":
        print(
            "bench: Alachua only on this machine (team lead rule A3, 2026-11-06): "
            "sizes above 1 run only on the statewide server with B2P_STATEWIDE=1",
            file=sys.stderr,
        )
        return 64
    try:
        cap = resolve_max_load(args.max_load)
    except BadRecord as exc:
        print(f"bench: {exc}", file=sys.stderr)
        return 64
    return scale.run_command(args, cap)


def main(argv: list[str] | None = None) -> int:
    """Parse the command line and run it; return the exit code."""
    p = build_parser()
    args = p.parse_args(argv)
    if args.cmd == "compare":
        return _compare(args)
    if args.cmd == "scale":
        return _scale(args)
    if args.warm < 1:
        p.error("--warm must be at least 1")
    return _measure(args, baseline_mode=args.cmd == "baseline")
