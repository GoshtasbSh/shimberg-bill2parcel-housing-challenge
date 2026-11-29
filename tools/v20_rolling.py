"""This script runs the Alachua 2.x rolling-origin backtest DIAGNOSTIC (b2p.rolling) on
the store B2P_DATA_DIR and B2P_DATA_LOCK point at, and prints its JSON. It is never the
sealed read and sets no stamp. Session V20-rolling made it; the lead runs it in a quiet
window once the per-origin refits exist.

Usage, from the repo root: uv run python tools/v20_rolling.py --out <folder>
--real-ok [--fitted 2020=<sha> 2021=<sha> ...] [--origins 2020 2021 ...]
[--county <fips>] (Step 2 session D: a held-out county of a fold; Alachua unless
B2P_STATEWIDE=1, rule A3). Without
--real-ok (or B2P_ROLLING_REAL=1) it refuses before reading anything: real scoring is
held for the Phase S sealed read (team lead 2026-11-22). An origin without a fitted
file is reported "not run" with the refit reason. Writes only under --out.
"""

import argparse
import json
import os
import sys
import time
from pathlib import Path

from b2p import fetch_scope, rolling, runs
from b2p.datalock import lock_path
from b2p.download import data_dir
from b2p.vintage_build import SEALED

ASSUMPTIONS_2X = Path(__file__).resolve().parents[1] / "assumptions/fl-2026q3-v2.yaml"


HOLD = (
    "refused: real scoring of the rolling-origin backtest is held for the Phase S "
    "sealed read (team lead 2026-11-22); nothing was read. Run it only with the team "
    "lead's word, passing --real-ok or B2P_ROLLING_REAL=1"
)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--fitted", nargs="*", default=[], help="origin=sha pairs")
    ap.add_argument("--origins", type=int, nargs="*", default=list(SEALED))
    ap.add_argument(
        "--county",
        default=rolling.FIPS,
        help="county FIPS (default 12001; others on the server only)",
    )
    ap.add_argument("--real-ok", action="store_true",
                    help="the team lead lifted the hold (see HOLD)")  # fmt: skip
    a = ap.parse_args(argv)
    # The hold comes before any data read: the store, its lock and the BPS file hold
    # the sealed years 2020-2025 (lead checker round 1, 2026-11-22).
    if not (a.real_ok or os.environ.get("B2P_ROLLING_REAL") == "1"):
        print(HOLD, file=sys.stderr)
        return 2
    if a.county != rolling.FIPS and not fetch_scope.statewide():
        print("refused: Alachua only on this machine (rule A3); other counties need "
              "B2P_STATEWIDE=1 on the statewide server", file=sys.stderr)  # fmt: skip
        return 2
    if not a.origins:
        print("refused: no origins given (--origins needs at least one year)",
              file=sys.stderr)  # fmt: skip
        return 2
    src, lock = data_dir(), lock_path()
    shas = {int(k): v for k, v in (x.split("=", 1) for x in a.fitted)}
    ceilings = {
        t: runs.origin_ceiling_bases(src, [a.county], t, lock=lock)[a.county].annual
        for t in a.origins
    }
    bps = src / "current" / "permits-bps" / "permits-bps.parquet"
    counts = rolling.read_counts(
        bps, a.county, range(min(a.origins) - rolling.PERSISTENCE_YEARS,
                                 max(a.origins) + 1)
    )  # fmt: skip
    t0, load0 = time.perf_counter(), os.getloadavg()
    fc = rolling.origin_forecaster(
        src=src, src_lock=lock, work=a.out, fitted_sha=shas, ceilings=ceilings,
        assumptions=ASSUMPTIONS_2X, county=a.county,
    )  # fmt: skip
    out = rolling.run(a.origins, fc, counts)
    out["ceilings"] = ceilings
    out["seconds"] = round(time.perf_counter() - t0, 1)
    out["load"] = [load0, os.getloadavg()]
    print(json.dumps(out, indent=2, sort_keys=True, default=str))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
