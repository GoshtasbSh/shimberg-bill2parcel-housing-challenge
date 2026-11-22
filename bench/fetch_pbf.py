"""This script benches the FGIO parcel fetch on Alachua (CO_NO 11): f=pbf against
quantized f=json at 1, 4 and 8 streams (wall, bytes on the wire, rows/s, failed pages,
RSS before and after), then checks the pbf and JSON files are byte-equal and measures
pbf against an unquantized JSON fetch. Session V11b made it (06-DESIGN D-2.2); it uses
the network, so it is not part of make bench. Run it under the bench lock:

    uv run python -m bench.fetch_pbf --out <scratch folder> --session V11b

Each fetch runs in a fresh process so its RSS is its own. The statewide time it
prints is the statewide feature count divided by the best measured pbf rate, an
`estimate`; no statewide fetch is made.
"""

import argparse
import json
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path
from typing import Any

from bench.lock import BenchLock, lock_path
from bench.machine import load_avg

LAYER = (
    "https://services9.arcgis.com/Gh9awoU677aKree0/arcgis/rest/services/"
    "Florida_Statewide_Cadastral/FeatureServer/0"
)
WHERE = "CO_NO=11"  # Alachua only (rule A3)
STREAMS = (1, 4, 8)
MAX_LOAD = 4.0  # over this 1-minute load the timings are "not judged" (V02b rule)


def one(fmt: str, streams: int, quantized: bool, out: Path) -> dict[str, Any]:
    """Run one fetch in this process and return its numbers."""
    import psutil  # type: ignore[import-untyped]
    import pyarrow as pa  # type: ignore[import-untyped]
    from b2p.arcgis_pbf import fetch_to_parquet

    proc = psutil.Process()
    before = int(proc.memory_info().rss)
    start = time.monotonic()
    got = fetch_to_parquet(
        LAYER,
        WHERE,
        {"CO_NO": pa.int16(), "PARCEL_ID": pa.string()},
        out,
        checkpoint=out.parent / "ckpt",
        fmt="pbf" if fmt == "pbf" else "json",
        streams=streams,
        quantized=quantized,
    )
    wall = time.monotonic() - start
    s = got.stats
    return {
        "fmt": fmt if quantized else "json-unquantized",
        "streams": streams,
        "rows": got.rows,
        "wall_s": round(wall, 2),
        "rows_per_s": round(got.rows / wall, 1),
        "wire_bytes": s.wire_bytes,
        "body_bytes": s.body_bytes,
        "requests": s.requests,
        "pages": s.pages,
        "retried": s.retried,
        "rate_limited": s.rate_limited,
        "failed_pages": s.failed_pages,
        "rss_before": before,
        "rss_after": int(proc.memory_info().rss),
        "file_bytes": out.stat().st_size,
        "last_edit_date": str(got.last_edit_date),
    }


def _child(fmt: str, streams: int, quantized: bool, out: Path) -> dict[str, Any]:
    args = [sys.executable, "-m", "bench.fetch_pbf", "--one", fmt, str(streams)]
    args += ["--quantized", str(int(quantized)), "--out", str(out)]
    done = subprocess.run(args, capture_output=True, text=True, check=False)  # noqa: S603
    if done.returncode:
        return {"fmt": fmt, "streams": streams, "error": done.stderr[-2000:]}
    result: dict[str, Any] = json.loads(done.stdout.strip().splitlines()[-1])
    return result


def run_all(folder: Path) -> dict[str, Any]:
    """Run every fetch, the byte-equal check and the quantization check."""
    from b2p.arcgis import count
    from b2p.arcgis_pbf import max_coordinate_difference

    folder.mkdir(parents=True, exist_ok=True)
    record: dict[str, Any] = {"load_before": load_avg(), "runs": []}
    files: dict[str, Path] = {}
    for streams in STREAMS:
        for fmt in ("pbf", "json"):
            out = folder / f"{fmt}-{streams}" / "part.parquet"
            out.parent.mkdir(parents=True, exist_ok=True)
            record["runs"].append(_child(fmt, streams, True, out))
            files[f"{fmt}-{streams}"] = out
            print(json.dumps(record["runs"][-1]), flush=True)
    raw = folder / "json-raw" / "part.parquet"
    raw.parent.mkdir(parents=True, exist_ok=True)
    record["runs"].append(_child("json", 1, False, raw))
    record["load_after"] = load_avg()
    present = {k: p for k, p in files.items() if p.exists()}
    first = next(iter(present.values()))
    record["byte_equal"] = {
        k: p.read_bytes() == first.read_bytes() for k, p in present.items()
    }
    if raw.exists():
        record["max_difference_m"] = max_coordinate_difference(files["pbf-1"], raw)
    statewide = count(LAYER, "1=1", root=folder)
    rates = [
        r["rows_per_s"] for r in record["runs"] if r.get("fmt") == "pbf" and "rows" in r
    ]
    best = max(rates)
    record["statewide_features"] = statewide
    record["statewide_hours_estimate"] = round(statewide / best / 3600, 2)
    loads = [x for x in (record["load_before"], record["load_after"]) if x]
    judged = all(x[0] <= MAX_LOAD for x in loads)
    record["verdict"] = "judged" if judged else "not judged (load over 4)"
    return record


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--session", default="V11b")
    parser.add_argument("--one", nargs=2, metavar=("FMT", "STREAMS"))
    parser.add_argument("--quantized", default="1")
    args = parser.parse_args()
    if args.one:
        fmt, streams = args.one[0], int(args.one[1])
        print(json.dumps(one(fmt, streams, args.quantized == "1", args.out)))
        return 0
    os.environ.setdefault("B2P_DATA_DIR", str(args.out))
    with BenchLock(lock_path(), args.session, command="bench.fetch_pbf"):
        record = run_all(args.out / "runs")
    shutil.rmtree(args.out / "runs", ignore_errors=True)
    print(json.dumps(record, indent=1, default=str))
    return 0


if __name__ == "__main__":
    sys.exit(main())
