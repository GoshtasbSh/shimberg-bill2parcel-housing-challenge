"""This script prints the D-4.8 (5) power and false-pass tables of the pooled pass rule.

It builds county x class cells from Census BPS buildings of the fit years 2015-2019
only (b2p.passrule_sim refuses 2020 on), then simulates six AR(1) origins through the
count predictive for the Alachua cells (the local read) and the 67-county state cells.
Session V26 (WP1) made it. Usage: uv run python -I tools/v26_passrule_sim.py <out.json>
[--sims N] [--rho R ...] [--alachua-r r1,r2,r3,r4]. --alachua-r sets the Alachua
cells' NegBin overdispersion r (V20 fitted, size 1/r) in class order. It reads
B2P_DATA_DIR and writes only out.json.
"""

import json
import sys
import time
from pathlib import Path

from b2p import passrule_sim as ps
from b2p.backtest import STRUCTURES
from b2p.registry import data_dir

FIT_YEARS = range(2015, 2020)
COVERAGES = [0.60, 0.72, 0.75, 0.80, 0.85, 0.88, 0.95]
SDS = [0.03, 0.06, 0.10]
MARGIN = (0.75, 0.85)
SEED = 20261116
ALACHUA = "12001"


def _fips(path: Path) -> list[str]:
    import duckdb

    rows = (
        duckdb.connect()
        .execute(
            "SELECT DISTINCT county_fips FROM read_parquet(?) WHERE year BETWEEN 2015 "
            "AND 2019 ORDER BY 1",
            [str(path)],
        )
        .fetchall()
    )
    return [r[0] for r in rows]


def main(argv: list[str]) -> int:
    """Write the tables to argv[0] and print them as markdown."""
    if not argv:
        print("usage: v26_passrule_sim.py <out.json> [--sims N] [--rho R ...]")
        return 64
    out = Path(argv[0])
    sims = int(argv[argv.index("--sims") + 1]) if "--sims" in argv else 20000
    rhos = [float(argv[i + 1]) for i, a in enumerate(argv) if a == "--rho"] or [
        0.0, 0.3, 0.5,
    ]  # fmt: skip
    path = data_dir() / "permits-bps" / "permits-bps.parquet"
    fips = _fips(path)
    cells = ps.fit_cells(path, fips, FIT_YEARS)
    if "--alachua-r" in argv:
        rs = [float(x) for x in argv[argv.index("--alachua-r") + 1].split(",")]
        for s, r in zip(STRUCTURES, rs, strict=True):
            c = cells[(ALACHUA, s)]
            cells[(ALACHUA, s)] = ps.Cell(c.mean_bldgs, ps.size_from_r(r))
    sets = {
        "alachua": [c for (f, _), c in cells.items() if f == ALACHUA],
        "state": list(cells.values()),
    }
    report: dict[str, object] = {
        "fit_years": [FIT_YEARS[0], FIT_YEARS[-1]], "counties": len(fips),
        "margin": list(MARGIN), "sims": sims, "seed": SEED,
        "k_by_class": {s: cells[(fips[0], s)].k for s in STRUCTURES},
        "alachua_k": {s: cells[(ALACHUA, s)].k for s in STRUCTURES},
        "alachua_mean_bldgs": {
            s: c.mean_bldgs for (f, s), c in cells.items() if f == ALACHUA
        },
    }  # fmt: skip
    for name, cs in sets.items():
        t = time.perf_counter()
        rows = ps.table(cs, COVERAGES, SDS, rhos, MARGIN, sims, SEED)
        verdicts = [ps.register_verdict(rows, r, s) for r in rhos for s in SDS]
        report[name] = {
            "cells": len(cs), "rows": rows, "verdicts": verdicts,
            "wall_s": round(time.perf_counter() - t, 1),
        }  # fmt: skip
        print(f"\n## {name}: {len(cs)} cells, {sims} sims")
        for rho in rhos:
            print(f"\nrho {rho}\n| SD | " + " | ".join(f"{c:.2f}" for c in COVERAGES))
            for sd in SDS:
                cell = [
                    f"{r['pass_rate']:.3f}"
                    for r in rows
                    if r["rho"] == rho and r["sd"] == sd
                ]
                print(f"| {sd} | " + " | ".join(cell))
    out.write_text(json.dumps(report, indent=1, sort_keys=True) + "\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
