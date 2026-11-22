"""This script times API read latency idle, during a run job and while the live
worker computes, and reports each busy p95 against the idle p95 (N7: busy p95 at
most 1.25 times idle, an estimate threshold).

Session V25 made it (BN-3, B10 bench "API p95 during a run and during a statewide
evaluate"). It seeds the synthetic sample into a temp folder (never the data folder),
reads GET /api/jobs/<id> and GET /api/health in turn, and labels every number
synthetic and not judged (shared Mac; uptime load recorded). The live phase uses a
stub evaluate that spins one core (the real evaluate waits for V23). Run it by hand:
`uv run python -m bench.api_p95 [--reads N] [--draws D]` with B2P_DATA_DIR unset.
"""

from __future__ import annotations

import argparse
import json
import math
import os
import sys
import tempfile
import threading
import time
from collections.abc import Callable, Mapping, Sequence
from pathlib import Path
from typing import Any

RATIO_MAX = 1.25  # estimate (N7 design threshold: busy read p95 <= 1.25 x idle)
READS = 200
DRAWS = 256
RUNS = 8  # queued back-to-back so every timed read overlaps a working run
LIVE_NOTE = "stub evaluate spinning one core (real evaluate waits for V23)"
# The live phase's planted handler: a pure-Python spin for the given seconds.
SPIN = """
import time
def h_evaluate(args):
    end = time.perf_counter() + args["spin_s"]
    n = 0
    while time.perf_counter() < end:
        n += 1
    return {"n": n}
HANDLERS["evaluate"] = h_evaluate
"""


def pct(values: Sequence[float], q: float) -> float:
    """Nearest-rank percentile on the sorted values (as bench/api_jobs.py)."""
    ordered = sorted(values)
    return ordered[min(len(ordered) - 1, int(round(q * (len(ordered) - 1))))]


def summarize(phases: Mapping[str, Sequence[float]], load: float) -> dict[str, Any]:
    """Return p50/p95 per phase in ms and each busy phase's p95 ratio to idle.

    Raise ValueError when idle or any phase is missing, empty, or holds a value that
    is not a finite non-negative number of seconds."""
    if "idle" not in phases:
        raise ValueError("an idle phase is needed for the ratio")
    out: dict[str, dict[str, Any]] = {}
    for name, values in phases.items():
        if not values:
            raise ValueError(f"phase {name} has no reads")
        if any(not math.isfinite(v) or v < 0 for v in values):
            raise ValueError(f"phase {name} has a read that is not a valid time")
        out[name] = {
            "reads": len(values),
            "p50_ms": round(pct(values, 0.5) * 1000, 3),
            "p95_ms": round(pct(values, 0.95) * 1000, 3),
        }
    idle = pct(phases["idle"], 0.95)
    for name, values in phases.items():
        if name == "idle":
            continue
        ratio = pct(values, 0.95) / idle if idle > 0 else math.inf
        out[name]["ratio_to_idle"] = round(ratio, 4)
        out[name]["within"] = ratio <= RATIO_MAX
    return {
        "label": "synthetic",
        "judged": False,
        "load": load,
        "ratio_max": RATIO_MAX,
        "phases": out,
    }


def _timed(get: Callable[[str], Any], paths: Sequence[str], n: int) -> list[float]:
    times: list[float] = []
    for i in range(n):
        start = time.perf_counter()
        response = get(paths[i % len(paths)])
        times.append(time.perf_counter() - start)
        if response.status_code != 200:
            raise SystemExit(f"GET {paths[i % len(paths)]}: {response.status_code}")
    return times


def measure(reads: int = READS, draws: int = DRAWS) -> dict[str, Any]:
    """Seed a temp sample and time reads idle, during runs and during a live spin."""
    if os.environ.get("B2P_DATA_DIR"):
        raise SystemExit("unset B2P_DATA_DIR: this bench seeds its own temp sample")
    from b2p_api import live, supervisor
    from b2p_api.app import create_app, seed_sample
    from fastapi.testclient import TestClient

    from bench.api_jobs import _settings

    phases: dict[str, list[float]] = {}
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp).resolve()
        s = _settings(root)
        seed_sample(s, sample_root=root)  # type: ignore[arg-type]
        marker = json.loads((root / "state" / "seeded.json").read_text("utf-8"))
        pid = marker["project_id"]
        headers = {"X-B2P-Client": "app"}
        app = create_app(s)  # type: ignore[arg-type]
        with TestClient(app, base_url="http://127.0.0.1", headers=headers) as client:
            first = client.post(
                f"/api/projects/{pid}/runs", json={"draws": 8, "seed": 1}
            ).json()
            while client.get(f"/api/jobs/{first['id']}").json()["state"] in (
                "queued",
                "running",
            ):
                time.sleep(0.05)
            paths = [f"/api/jobs/{first['id']}", "/api/health"]
            phases["idle"] = _timed(client.get, paths, reads)
            for seed in range(100, 100 + RUNS):
                job = client.post(
                    f"/api/projects/{pid}/runs", json={"draws": draws, "seed": seed}
                ).json()
            busy: list[float] = []
            while len(busy) < reads:
                state = client.get(f"/api/jobs/{job['id']}").json()["state"]
                if state not in ("queued", "running"):
                    break
                busy += _timed(client.get, paths, 1)
            if len(busy) < reads // 2:
                raise SystemExit(f"runs ended after {len(busy)} timed reads")
            phases["run"] = busy
            while client.get(f"/api/jobs/{job['id']}").json()["state"] in (
                "queued",
                "running",
            ):
                time.sleep(0.05)
            worker = live.LiveWorker(
                supervisor.child_env(engine=True), handlers=SPIN, time_limit_s=60.0
            )
            try:
                worker.evaluate({"spin_s": 0.01})  # started before the timing
                spin = threading.Thread(
                    target=worker.evaluate, args=({"spin_s": 30.0},), daemon=True
                )
                spin.start()
                time.sleep(0.2)
                phases["live"] = _timed(client.get, paths, reads)
            finally:
                worker.close()
    out = summarize(phases, load=os.getloadavg()[0])
    out["draws"] = draws
    out["live_note"] = LIVE_NOTE
    out["python"] = sys.version.split()[0]
    return out


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--reads", type=int, default=READS)
    parser.add_argument("--draws", type=int, default=DRAWS)
    args = parser.parse_args(argv)
    if args.reads < 2 or args.draws < 1:
        parser.error("--reads must be at least 2 and --draws at least 1")
    print(json.dumps(measure(args.reads, args.draws), indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
