"""This script times the clause amendments of one bill on a real county store: the
base run (timed warm: a first, cold run is not counted), then one run per
non-default level of each clause lever (the full clause pre-bake, or only the first
lever's levels with --one), each over the run counties with the base run's seed,
draws and metric, as the amendment job runs them.

Session V25 made it (WP3 Q5, lead decision 2026-11-22). Targets, declared before
any measure (`estimate`): one clause level at most 1.25 x the base run wall, the full
pre-bake at most 4 x n_levers x the base run wall. It writes runs only under --work.
Numbers are builder timings unless the lead runs it in a quiet window; it prints the
uptime load and judged: false. Run it by hand:
`uv run python -m bench.amend_wall --bill livelocal --work <scratch folder>
[--data <dir>] [--counties 11] [--draws 1024] [--seed 42] [--one]`.
"""

from __future__ import annotations

import argparse
import json
import math
import os
import shutil
import statistics
import time
from collections.abc import Sequence
from pathlib import Path
from typing import Any

LEVEL_RATIO = 1.25  # estimate (lead Q5): one level vs the base run wall
PREBAKE_FACTOR = 4.0  # estimate (lead Q5): pre-bake vs n_levers x base run wall


def summarize(
    base_wall_s: float, level_walls_s: Sequence[float], n_levers: int, load: float
) -> dict[str, Any]:
    """Return the level walls against LEVEL_RATIO x base and their sum against
    PREBAKE_FACTOR x n_levers x base, n_levers the levers whose levels were run.
    Raise ValueError for a base wall that is not positive, no level walls, a level
    wall that is not a duration, or no lever."""
    if not (math.isfinite(base_wall_s) and base_wall_s > 0):
        raise ValueError("the base run wall must be a positive duration")
    if not level_walls_s:
        raise ValueError("no level walls")
    if not all(math.isfinite(w) and w >= 0 for w in level_walls_s):
        raise ValueError("a level wall is not a duration")
    if n_levers < 1:
        raise ValueError("no clause lever")
    ratios = [w / base_wall_s for w in level_walls_s]
    total = float(sum(level_walls_s))
    target = PREBAKE_FACTOR * n_levers * base_wall_s
    return {
        "base_wall_s": round(base_wall_s, 3),
        "level": {
            "n": len(ratios),
            "median_ratio": round(statistics.median(ratios), 3),
            "max_ratio": round(max(ratios), 3),
            "target_ratio": LEVEL_RATIO,
            "within_target": max(ratios) <= LEVEL_RATIO,
        },
        "prebake": {
            "wall_s": round(total, 3),
            "target_s": round(target, 3),
            "n_levers": n_levers,
            "within_target": total <= target,
        },
        "load_1m": round(load, 2),
        "judged": False,
        "label": "builder timing unless run by the lead in a quiet window",
    }


def levers_run(levers: Sequence[Any], one: bool) -> list[Any]:
    """Return the levers the bench runs: the first only with --one, else all."""
    return list(levers[:1] if one else levers)


def measure(
    bill: str, work: Path, data: Path | None, counties: Sequence[int], draws: int,
    seed: int, one: bool,
) -> dict[str, Any]:  # fmt: skip
    """Time the base run and the amendment runs of bill under work (emptied first)."""
    from b2p.compiler.assemble import serialize_draft
    from b2p.download import data_dir
    from b2p.public import COUNTY_FIPS, clause_levers, edited_rules, load_rules
    from b2p.runs import run_simulation

    from bench.cases import V2_SET, real_fitted_sha

    work = work.resolve()
    shutil.rmtree(work, ignore_errors=True)
    work.mkdir(parents=True)
    root = (data or data_dir()).resolve()
    rf = load_rules(Path("rules") / f"{bill}.yaml")
    fitted = {}
    for c in counties:
        sha = real_fitted_sha(COUNTY_FIPS[c])
        if sha is None:
            raise SystemExit(f"refused: no real fitted file for {COUNTY_FIPS[c]}")
        fitted[COUNTY_FIPS[c]] = sha

    def timed(name: str, rules: Any) -> float:
        out = work / name
        out.mkdir(parents=True)
        path = out / "bill.yaml"
        path.write_text(serialize_draft(rules), encoding="utf-8")
        t0 = time.perf_counter()
        run_simulation(
            list(counties), [str(path)], out / "run", draws=draws, seed=seed,
            metric="permits_authorized", data=root, assumptions=V2_SET,
            fitted=fitted,
        )  # fmt: skip
        return time.perf_counter() - t0

    levers = clause_levers(rf)
    if not levers:
        raise SystemExit(f"refused: {bill} has no clause lever")
    timed("base-cold", rf)  # the first run warms the caches; it is not counted
    base = timed("base", rf)
    walls: list[float] = []
    ran = levers_run(levers, one)
    for lever in ran:
        for level in lever.levels:
            if level != lever.default:
                walls.append(
                    timed(f"{lever.rule_id}-{level!r}",
                          edited_rules(rf, lever.rule_id, level))
                )  # fmt: skip
    out = summarize(base, walls, len(ran), os.getloadavg()[0])
    out.update(bill=bill, counties=list(counties), draws=draws, seed=seed, one=one,
               levers_of_bill=len(levers))  # fmt: skip
    return out


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--bill", required=True)
    parser.add_argument("--work", type=Path, required=True)
    parser.add_argument("--data", type=Path, default=None)
    parser.add_argument("--counties", default="11")
    parser.add_argument("--draws", type=int, default=1024)
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--one", action="store_true")
    args = parser.parse_args(argv)
    counties = [int(x) for x in args.counties.split(",") if x]
    out = measure(args.bill, args.work, args.data, counties, args.draws, args.seed,
                  args.one)  # fmt: skip
    print(json.dumps(out, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
