"""This script computes the V20 WP3 fit inputs that need no atoms on the real Alachua
store: s_exist at L = 1, 2, 3 with match rates, the mean annual fit target and the
new-plat line, units per building, the NB dispersion, rho_y and H0 / F5 of the
check path. Session V20 made it.

Usage, from the repo root, with B2P_DATA_DIR set:
uv run python -I tools/v20_fit_inputs.py [--first 2015 --last 2019].
It prints one JSON object; it writes nothing.
"""

import argparse
import json
import math
import os
import time
from pathlib import Path
from typing import Any

import numpy as np
from b2p import fit_inputs as fi
from b2p import hazard, states

FIPS = "12001"


def _clean(x: Any) -> Any:
    if isinstance(x, np.ndarray):
        return _clean(x.tolist())
    if isinstance(x, list | tuple):
        return [_clean(v) for v in x]
    if isinstance(x, float) and not math.isfinite(x):
        return str(x)
    return x


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--first", type=int, default=2015)
    ap.add_argument("--last", type=int, default=2019)
    a = ap.parse_args()
    cur = Path(os.environ["B2P_DATA_DIR"]) / "current"
    years = tuple(range(a.first, a.last + 1))
    t0 = time.perf_counter()
    nal = cur / "nal-dor/co_no=11/part.parquet"
    pins = cur / "parcels-mapdata-dor/co_no=11/part.parquet"
    se = fi.read_s_exist(nal, pins, years=years)
    bps = fi.read_bps(cur / "permits-bps/permits-bps.parquet", FIPS, years=years)
    out: dict[str, Any] = {"years": years, "classes": hazard.CLASSES,
                           "vintages": se.vintages, "built_parcels": se.built_parcels,
                           "note": se.note, "bps_units": bps.units[:, 0],
                           "bps_bldgs": bps.bldgs[:, 0]}  # fmt: skip
    out["match"] = {f"{y} L{lag}": v for (y, lag), v in se.match.items()}
    rows = {}
    for r in se.rows:
        tg = fi.fit_target(bps.units, r.share, years=years, found=r.found)
        rows[f"L{r.lag}"] = {"share": r.share[:, 0], "numerator": r.numerator[:, 0],
                             "denominator": r.denominator[:, 0], "found": r.found,
                             "target_mean": tg.mean[0], "new_plat_mean": tg.new_plat[0],
                             "years_used": tg.years, "skipped": tg.skipped,
                             "no_built": tg.no_built}  # fmt: skip
        if r.lag == 1:
            target = tg
    out["s_exist"] = rows
    reg = states.active().county_region
    al = bps.all_rows
    cols = (al["year"], al["county_fips"], al["structure"], al["bldgs"], al["units"])
    up = fi.units_per_building(*cols, reg, last_year=a.last)
    i = up.counties.index(FIPS)
    out["upb"] = {"value": up.value[i], "level": up.level[i].tolist(),
                  "rpc": reg.get(FIPS), "last_year": up.last_year}  # fmt: skip
    use = [years.index(y) for y in target.years]
    share1 = np.nan_to_num(se.rows[0].share[use])
    obs = bps.bldgs[use] * share1  # buildings on existing parcels
    with np.errstate(divide="ignore", invalid="ignore"):
        mean_b = np.where(up.value[i] > 0, target.mean / up.value[i], np.nan)
    nb = fi.nb_dispersion(obs, mean_b)
    out["nb"] = {"k": nb.k, "poisson": nb.poisson, "cells": nb.cells, "note": nb.note}
    rho = fi.rho_y(target.per_year - target.mean[None])
    out["rho_y"] = {"pooled": rho.pooled, "by_class": rho.by_class, "note": rho.note}
    h = fi.read_h0(cur / "housing-units-pep/co_no=11/part.parquet", years=target.years)
    f5 = 5.0 * float(bps.units[use].sum(axis=(1, 2)).mean())  # 5 x mean annual BPS
    f5_parcel = 5.0 * float(target.mean.sum())  # 5 x mean annual BPS x s_exist
    out["h0"] = {"h0": h.h0, "by_year": h.by_year, "f5_bps": f5,
                 "f5_parcel_hazard": f5_parcel, "h0_over_f5": h.h0 / f5,
                 "h0_over_f5_parcel": h.h0 / f5_parcel, "note": h.note}  # fmt: skip
    out["wall_s"] = round(time.perf_counter() - t0, 3)
    print(json.dumps(_clean(out), indent=1, default=lambda v: _clean(np.asarray(v))))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
