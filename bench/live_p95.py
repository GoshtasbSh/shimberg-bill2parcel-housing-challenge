"""This script times the lever slider of one finished 2.x run: the pre-bake wall (all
registered points from one atoms load), the live evaluate of a point over the live
store's mapped tables (p50, p95) and the saved-point read a baked slider does (p95).

Session V25 made it (WP2, B10 bench "live p95"; lead decision 2026-11-22). Targets:
D-4.6 live p95 150 ms (a saved-point read must meet it; a live evaluate is reported
against it), and the pre-bake wall under 3 min for Alachua (`estimate`, declared
before any measure). It writes points only under the given run's levers/points/
(the bake's own output) and nothing else. Numbers are builder timings on a shared
Mac, labelled not judged, with the uptime load; the lead judges in a quiet window.
Run it by hand: `uv run python -m bench.live_p95 --run <run folder> [--data <dir>]
[--repeats N] [--bake]`.
"""

from __future__ import annotations

import argparse
import json
import math
import os
import sys
import time
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any

LIVE_P95_MS = 150.0  # D-4.6
BAKE_WALL_S = 180.0  # estimate (lead, 2026-11-22): Alachua pre-bake under 3 min
REPEATS = 3
READS = 200


def pct(values: Sequence[float], q: float) -> float:
    """Nearest-rank percentile on the sorted values (as bench/api_p95.py)."""
    ordered = sorted(values)
    return ordered[min(len(ordered) - 1, int(round(q * (len(ordered) - 1))))]


def summarize(
    phases: Mapping[str, Sequence[float]],
    bake_wall_s: float | None,
    load: float,
) -> dict[str, Any]:
    """Return p50/p95 in ms per phase, each p95 against LIVE_P95_MS, and the bake wall
    against BAKE_WALL_S. Raise ValueError for an empty phase or a value that is not a
    finite non-negative number of seconds."""
    out: dict[str, Any] = {}
    for name, values in phases.items():
        if not values:
            raise ValueError(f"phase {name} has no timings")
        if not all(math.isfinite(v) and v >= 0 for v in values):
            raise ValueError(f"phase {name} holds a timing that is not a duration")
        p95 = pct(values, 0.95) * 1000
        out[name] = {
            "n": len(values),
            "p50_ms": round(pct(values, 0.5) * 1000, 3),
            "p95_ms": round(p95, 3),
            "within_150ms": p95 <= LIVE_P95_MS,
        }
    if bake_wall_s is not None:
        if not (math.isfinite(bake_wall_s) and bake_wall_s >= 0):
            raise ValueError("the bake wall is not a duration")
        out["bake"] = {
            "wall_s": round(bake_wall_s, 3),
            "within_target": bake_wall_s <= BAKE_WALL_S,
        }
    out["load_1m"] = round(load, 2)
    out["judged"] = False
    out["label"] = "builder timing, shared Mac, not judged"
    return out


def measure(
    run: Path, data: Path | None, repeats: int, reads: int, bake: bool
) -> dict[str, Any]:
    """Bake (when asked), then time live evaluates and saved-point reads of run."""
    from b2p.public import LiveStore, evaluate_point, load_levers, point_file
    from b2p.public import bake as bake_points

    table = load_levers()
    wall: float | None = None
    report: dict[str, Any] | None = None
    if bake:
        report = bake_points(run, data=data)
        wall = float(report["wall_s"])
    store = LiveStore()
    tables = store.open(run).tables
    points = [
        (lever.id, level)
        for lever in table.values()
        for level in lever.levels
        if not (lever.id == "r_dev" and level != lever.default)
    ]
    evaluate_point(run, *points[0], data=data, tables=tables)  # warm
    live: list[float] = []
    for _ in range(repeats):
        for lever_id, level in points:
            t0 = time.perf_counter()
            try:
                evaluate_point(run, lever_id, level, data=data, tables=tables)
            except ValueError:
                continue  # a lever the run lacks
            live.append(time.perf_counter() - t0)
    saved = [point_file(run, i, v) for i, v in points]
    saved = [p for p in saved if p.is_file()]
    phases: dict[str, list[float]] = {"live_evaluate": live}
    if saved:
        reads_s: list[float] = []
        for k in range(reads):
            t0 = time.perf_counter()
            saved[k % len(saved)].read_bytes()
            reads_s.append(time.perf_counter() - t0)
        phases["saved_read"] = reads_s
    out = summarize(phases, wall, os.getloadavg()[0])
    if report is not None:
        out["bake"]["report"] = report
    out["run"] = run.name
    out["python"] = sys.version.split()[0]
    return out


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--run", type=Path, required=True)
    parser.add_argument("--data", type=Path, default=None)
    parser.add_argument("--repeats", type=int, default=REPEATS)
    parser.add_argument("--reads", type=int, default=READS)
    parser.add_argument("--bake", action="store_true")
    args = parser.parse_args(argv)
    if args.repeats < 1 or args.reads < 2:
        parser.error("--repeats must be at least 1 and --reads at least 2")
    if not (args.run / "manifest.json").is_file():
        parser.error(f"{args.run} has no manifest.json (not a finished run)")
    print(json.dumps(measure(args.run, args.data, args.repeats, args.reads, args.bake),
                     indent=2))  # fmt: skip
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
