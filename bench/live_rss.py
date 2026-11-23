"""This script measures the memory of the live worker while it serves lever points of
one finished 2.x run, and counts its peak in the D-2.5 sum (run share + API + live
worker <= 8e9 bytes). It is the B10 bench "decoded RSS of the live worker" (FI-34).

Session V25 made it (lead item 2026-11-22). Memory is supervisor.process_rss, the
number the live worker's watchdog kills on (macOS phys_footprint, Linux resident
pages), sampled every --every seconds from before the first request (idle, after
the worker's ready line) until the last answer. The run share and API share are the
budget's own constants (b2p.budget), so the sum holds exactly when the peak is
within LIVE_BYTES (`estimate`, lead prep Q4). It writes nothing (no bake). Numbers
are builder readings on a shared Mac, labelled not judged, with the uptime load;
the lead judges in a quiet window. Run it by hand:
`uv run python -m bench.live_rss --run <run folder> [--data <dir>] [--repeats N]`.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import threading
import time
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any

from b2p.budget import API_BYTES, LIVE_BYTES, MEMORY_CAP_BYTES, RUN_SHARE_BYTES

EVERY_S = 0.02
REPEATS = 1
MB = 1 << 20


def summarize(samples: Sequence[int], idle: int, load: float) -> dict[str, Any]:
    """Return the peak and idle memory of the live worker, the peak against
    LIVE_BYTES, and the D-2.5 sum with the measured peak in place of the live share.
    Raise ValueError for no samples or a sample that is not a positive byte count."""
    if not samples:
        raise ValueError("no memory samples")
    if not all(isinstance(x, int) and x > 0 for x in samples) or idle < 0:
        raise ValueError("a memory sample is not a positive byte count")
    peak = max(samples)
    total = RUN_SHARE_BYTES + API_BYTES + peak
    return {
        "n_samples": len(samples),
        "idle_bytes": idle,
        "peak_bytes": peak,
        "idle_mb": round(idle / MB, 1),
        "peak_mb": round(peak / MB, 1),
        "live_cap_bytes": LIVE_BYTES,
        "within_live_cap": peak <= LIVE_BYTES,
        "d25_sum_bytes": total,
        "d25_cap_bytes": MEMORY_CAP_BYTES,
        "d25_within": total <= MEMORY_CAP_BYTES,
        "load_1m": round(load, 2),
        "judged": False,
        "label": "builder reading, shared Mac, not judged",
    }


def sample(
    worker: Any, requests: Sequence[tuple[str, Mapping[str, Any]]], every_s: float
) -> tuple[int, int, int]:
    """Start worker, read its idle memory, then serve requests one after another
    while a thread samples its memory every every_s; return (idle, peak, answered):
    bytes, bytes and the number of requests answered. A request the worker refuses
    (b2p_api.live.LiveError) is not counted; any other failure is raised after the
    sampler stops."""
    from b2p_api import live, supervisor

    pid = worker.pid  # starts it; returns after its ready line
    idle = supervisor.process_rss(pid)
    peak = [idle]
    done = threading.Event()

    def watch() -> None:
        while not done.is_set():
            peak[0] = max(peak[0], supervisor.process_rss(pid))
            done.wait(every_s)

    thread = threading.Thread(target=watch, daemon=True)
    thread.start()
    answered = 0
    try:
        for op, args in requests:
            try:
                worker.request(op, args)
            except live.LiveError:
                continue  # a point the run lacks
            answered += 1
    finally:
        done.set()
        thread.join()
    peak[0] = max(peak[0], supervisor.process_rss(pid))
    return idle, peak[0], answered


def measure(
    run: Path, data: Path | None, repeats: int, every_s: float
) -> dict[str, Any]:
    """Serve every registered lever point of run `repeats` times in a live worker
    (the API's own handler and cap) and summarize its memory."""
    from b2p.download import data_dir
    from b2p.public import load_levers
    from b2p_api import evaluate, live, supervisor

    folder = (data or data_dir()).resolve()
    points = [
        ("evaluate", {"run": str(run), "lever": lv.id, "level": level,
                      "data": str(folder), "synthetic": False})
        for lv in load_levers().values()
        for level in lv.levels
    ]  # fmt: skip
    worker = live.LiveWorker(
        supervisor.child_env(folder, engine=True),
        handlers=evaluate.LIVE_HANDLER,
        time_limit_s=evaluate.LEVERS_TIME_S,
        mem_cap_mb=live.LIVE_MEM_MB,
    )
    try:
        idle, peak, answered = sample(worker, points * repeats, every_s)
    finally:
        worker.close()
    if answered == 0:
        raise SystemExit("refused: the live worker answered no point of this run")
    out = summarize([peak], idle, os.getloadavg()[0])
    out["answered"] = answered
    out.update(run=run.name, points=len(points), repeats=repeats,
               python=sys.version.split()[0])  # fmt: skip
    return out


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--run", type=Path, required=True)
    parser.add_argument("--data", type=Path, default=None)
    parser.add_argument("--repeats", type=int, default=REPEATS)
    parser.add_argument("--every", type=float, default=EVERY_S)
    args = parser.parse_args(argv)
    if args.repeats < 1 or not args.every > 0:
        parser.error("--repeats must be at least 1 and --every above 0")
    if not (args.run / "manifest.json").is_file():
        parser.error(f"{args.run} has no manifest.json (not a finished run)")
    started = time.perf_counter()
    out = measure(args.run, args.data, args.repeats, args.every)
    out["wall_s"] = round(time.perf_counter() - started, 3)
    print(json.dumps(out, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
