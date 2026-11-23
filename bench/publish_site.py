"""This script is the V27 publish bench (RUNBOOK-v2 V27 Bench): the `b2p publish` wall,
the static bytes and the live-site first load, on the clearly synthetic sample.

Session V27 (WP1b, WP1c) made it. It seeds the synthetic sample into a temp folder
(never the data folder), runs one real run job through the API, publishes that run
(published_run_id), then times publish_site with a fixture k (the real k is NOT FOUND
until counsel) over warm repeats. First load is the data the static site fetches for
its first page: bills.json, publish.json and the first bill's run.json (the app bundle
is V28's and is not counted). Every number is stamped synthetic and not judged; the
lead judges it in a quiet window. Run by hand with B2P_DATA_DIR unset:
`uv run python -m bench.publish_site [--draws D] [--warm N]`.
"""

from __future__ import annotations

import argparse
import json
import math
import os
import statistics
import sys
import tempfile
import time
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any

DRAWS = 64
WARM = 5
FIXTURE_K = 5  # fixture value only, never the published k
FIRST_LOAD_NOTE = "bills.json + publish.json + first run.json; app bundle not counted"


def _checked(name: str, values: Sequence[float]) -> list[float]:
    if not values:
        raise ValueError(f"{name} has no samples")
    if any(not math.isfinite(v) or v < 0 for v in values):
        raise ValueError(f"{name} has a sample that is not a valid time")
    return list(values)


def summarize(
    walls: Sequence[float],
    first_loads: Sequence[float],
    sizes: Mapping[str, int],
    load: float,
) -> dict[str, Any]:
    """Return the bench row: median and min publish wall, median first-load parse
    time, the byte counts, and the synthetic, not-judged stamp."""
    w = _checked("publish wall", walls)
    f = _checked("first load", first_loads)
    return {
        "publish_wall_s": {"median": statistics.median(w), "min": min(w), "n": len(w)},
        "first_load_ms": {"median": statistics.median(f) * 1000.0, "n": len(f)},
        "static_bytes": sizes["static"],
        "run_bytes_max": sizes["run_max"],
        "first_load_bytes": sizes["first_load"],
        "first_load_note": FIRST_LOAD_NOTE,
        "k": "fixture",
        "label": "synthetic",
        "judged": False,
        "load": load,
    }


def site_sizes(out: Path) -> dict[str, int]:
    """Return the static bytes of a published site, its largest run folder and the
    first-load bytes (bills.json, publish.json and the first bill's run.json)."""
    from b2p.publish import BILLS_FILE, MANIFEST_FILE, RUN_FILE, RUNS_DIR

    static = sum(p.stat().st_size for p in out.rglob("*") if p.is_file())
    runs = [d for d in (out / RUNS_DIR).iterdir() if d.is_dir()]
    run_max = max(
        (sum(p.stat().st_size for p in d.rglob("*") if p.is_file()) for d in runs),
        default=0,
    )
    first = [out / BILLS_FILE, out / MANIFEST_FILE]
    bills = json.loads((out / BILLS_FILE).read_bytes())["bills"]
    if bills:
        first.append(out / RUNS_DIR / bills[0]["run_id"] / RUN_FILE)
    return {
        "static": static,
        "run_max": run_max,
        "first_load": sum(p.stat().st_size for p in first),
    }


def first_load(out: Path) -> float:
    """Return the seconds to read and parse the first-load files once."""
    from b2p.publish import BILLS_FILE, MANIFEST_FILE, RUN_FILE, RUNS_DIR

    start = time.perf_counter()
    bills = json.loads((out / BILLS_FILE).read_bytes())["bills"]
    json.loads((out / MANIFEST_FILE).read_bytes())
    if bills:
        json.loads((out / RUNS_DIR / bills[0]["run_id"] / RUN_FILE).read_bytes())
    return time.perf_counter() - start


def _published_workspace(root: Path, draws: int) -> Path:
    """Seed the sample under root, run one job and publish its run; return the
    workspace."""
    from b2p_api.app import create_app, seed_sample
    from fastapi.testclient import TestClient

    from bench.api_jobs import _settings

    s = _settings(root)
    seed_sample(s, sample_root=root)  # type: ignore[arg-type]
    pid = json.loads((root / "state" / "seeded.json").read_text("utf-8"))["project_id"]
    app = create_app(s)  # type: ignore[arg-type]
    headers = {"X-B2P-Client": "app"}
    with TestClient(app, base_url="http://127.0.0.1", headers=headers) as client:
        job = client.post(
            f"/api/projects/{pid}/runs", json={"draws": draws, "seed": 1}
        ).json()
        while (state := client.get(f"/api/jobs/{job['id']}").json()["state"]) in (
            "queued",
            "running",
        ):
            time.sleep(0.05)
        if state != "done":
            raise SystemExit(f"the run job ended {state}")
        runs = client.get(f"/api/projects/{pid}/runs").json()
        run_id = runs[0]["run_id"]
        r = client.post(f"/api/projects/{pid}/runs/{run_id}/publish")
        if r.status_code != 200:
            raise SystemExit(f"publish route: {r.status_code}")
    return root


def measure(draws: int = DRAWS, warm: int = WARM) -> dict[str, Any]:
    """Time publish_site and the first load over warm repeats on a temp sample."""
    if os.environ.get("B2P_DATA_DIR"):
        raise SystemExit("unset B2P_DATA_DIR: this bench seeds its own temp sample")
    from b2p.publish import publish_site

    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp).resolve()
        ws = _published_workspace(root / "ws", draws)
        cfg = root / "publish.yaml"
        cfg.write_text(f"k: {FIXTURE_K}\n", encoding="utf-8")
        out = root / "site"
        publish_site(ws, out, cfg, allow_synthetic=True)  # cold run, not timed
        walls: list[float] = []
        loads: list[float] = []
        for _ in range(warm):
            start = time.perf_counter()
            publish_site(ws, out, cfg, allow_synthetic=True)
            walls.append(time.perf_counter() - start)
            loads.append(first_load(out))
        row = summarize(walls, loads, site_sizes(out), load=os.getloadavg()[0])
    row["draws"] = draws
    row["python"] = sys.version.split()[0]
    return row


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--draws", type=int, default=DRAWS)
    parser.add_argument("--warm", type=int, default=WARM)
    args = parser.parse_args(argv)
    if args.draws < 1 or args.warm < 1:
        parser.error("--draws and --warm must be at least 1")
    print(json.dumps(measure(args.draws, args.warm), indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
