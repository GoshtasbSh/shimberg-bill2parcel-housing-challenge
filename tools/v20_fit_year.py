"""This script builds the V20 WP3b fit-year data folders (b2p.fit_year) for Alachua fit
years 2016 to 2019, runs each base and +10% capacity pair on its own store, the same
pair on today's store (the check row, "proxy atoms: today's parcels", never
registered), stacks the fit years and prints counts and timings as JSON. Session V20
made it. The team lead added --county and the pairs file on 2026-12-01 (statewide
runbook section 6.1): any Florida county on the statewide server, Alachua only here.

Usage, from the repo root, with B2P_DATA_DIR and B2P_DATA_LOCK set to the scratch copy:
uv run python -I tools/v20_fit_year.py --out <folder> [--first 2016 --last 2019]
[--county <DOR number>].
It writes only under --out (fit-year folders, runs, pairs.json); the source data is
only read. pairs.json is the {year: [base run, plus run, fit-year data]} file that
b2p fit write-fitted --pairs reads. --county takes one DOR county of the state pack
(default 11, Alachua); others only with B2P_STATEWIDE=1 (rule A3).
"""

import argparse
import json
import os
import time
from pathlib import Path
from typing import Any

import numpy as np
from b2p import fit_year as fy
from b2p import hazard
from b2p.datalock import lock_path, store_lock_sha
from b2p.download import data_dir
from b2p.fetch_scope import ALACHUA, fetch_counties
from b2p.io import atomic_write

SCENARIOS = ["adu-benchmark"]  # today atoms do not depend on the scenario
PAIRS_FILE = "pairs.json"


def county_arg(text: str) -> int:
    """Parse --county: one DOR county number of the state pack; Alachua (11) only
    off the statewide server, any county with B2P_STATEWIDE=1 (rule A3)."""
    try:
        co = int(text)
    except ValueError:
        raise argparse.ArgumentTypeError(
            f"not one DOR county number: {text!r}"
        ) from None
    try:
        return fetch_counties("fit-year", [co])[0]
    except ValueError as err:
        raise argparse.ArgumentTypeError(str(err)) from None


def fit_pairs(
    co: int, first: int, last: int, out: Path, src: Path, src_lock: Path
) -> tuple[dict[str, list[str]], list[Any], dict[int, dict[str, Any]]]:
    """Build each fit year of county co and run its base and +10% pair. Return the
    pairs spec ({year: [base run, plus run, fit-year data]}), the pairs in year
    order and each year's counts and timings."""
    spec: dict[str, list[str]] = {}
    pairs: list[Any] = []
    years: dict[int, dict[str, Any]] = {}
    for y in range(first, last + 1):
        t0 = time.perf_counter()
        b = fy.build(y, src, src_lock, out / f"fit-year-{y}", co_no=co)
        t1 = time.perf_counter()
        rp = fy.run_pair(b, SCENARIOS, out / "runs")
        pairs.append(rp.pair)
        spec[str(y)] = [str(rp.base_run), str(rp.plus_run), str(b.data)]
        years[y] = {"lock_sha": b.lock_sha, "cached": b.cached,
                    "build_s": round(t1 - t0, 3), "build_parts_s": b.seconds,
                    "pair_s": rp.seconds, "protocol": b.protocol,
                    "base_run": str(rp.base_run),
                    "plus_run": str(rp.plus_run)}  # fmt: skip
    return spec, pairs, years


def write_pairs(spec: dict[str, list[str]], out: Path) -> Path:
    """Write the pairs spec to out/pairs.json whole; return its path."""
    out.mkdir(parents=True, exist_ok=True)
    path = out / PAIRS_FILE
    atomic_write(path, json.dumps(spec, indent=1) + "\n")
    return path


def _summary(pair: Any) -> dict[str, Any]:
    a = pair.base
    valid = np.asarray(a.valid).any(axis=1)
    lots = float(np.asarray(a.parcels).sum())
    by = {}
    for k, name in enumerate(hazard.CLASSES):
        has = (np.asarray(a.cls) == k) & np.asarray(a.valid)
        by[name] = float((np.asarray(a.parcels)[:, None] * has).any(axis=1).sum())
    grew = np.asarray(pair.plus.units) > np.asarray(a.units)
    return {"atoms": int(a.size), "lots": lots, "rows": int(a.n_rows),
            "lots_with_an_option": float(np.asarray(a.parcels)[valid].sum()),
            "lots_with_a_class_option": by,
            "slots_whose_units_grow_at_plus": int((grew & np.asarray(a.valid)).sum()),
            "scale": pair.scale}  # fmt: skip


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--first", type=int, default=2016)
    ap.add_argument("--last", type=int, default=2019)
    ap.add_argument("--county", type=county_arg, default=ALACHUA,
                    help="DOR county number (default 11, Alachua; others only "
                    "with B2P_STATEWIDE=1)")  # fmt: skip
    a = ap.parse_args(argv)
    src, src_lock = data_dir(), lock_path()
    out: dict[str, Any] = {"load_start": os.getloadavg(), "county": a.county,
                           "years": {},
                           "source_lock_sha": store_lock_sha(src)}  # fmt: skip
    spec, pairs, years = fit_pairs(a.county, a.first, a.last, a.out, src, src_lock)
    for (y, info), pair in zip(years.items(), pairs, strict=True):
        out["years"][y] = {**info, "atoms": _summary(pair)}
    out["pairs_file"] = str(write_pairs(spec, a.out))
    stacked = fy.stack(pairs)
    out["stacked"] = _summary(stacked)
    t0 = time.perf_counter()
    import dataclasses

    from b2p.envelope import default_settings
    from b2p.fit import capacity_pair
    from b2p.pipeline import RunSettings, run_deterministic

    env = default_settings()
    runs = [run_deterministic([a.county], SCENARIOS, a.out / "runs-today", src,
                              RunSettings(envelope=dataclasses.replace(
                                  env, capacity_scale=s)))
            for s in (1.0, 1.1)]  # fmt: skip
    check = fy.today_only(capacity_pair(runs[0], runs[1], src))
    out["check_row"] = {"label": fy.CHECK_LABEL, "registered": False,
                        "pair_s": round(time.perf_counter() - t0, 3),
                        "atoms": _summary(check)}  # fmt: skip
    out["load_end"] = os.getloadavg()
    print(json.dumps(out, indent=1, default=str))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
