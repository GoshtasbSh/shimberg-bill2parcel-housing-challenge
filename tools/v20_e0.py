"""This script measures e0 on the real Alachua fit years with the team lead's
denominator (b2p.e0_area: residential living area in the treated 100 m cells, STATUS
"e0 denominator and beta"), its RQMC replicate SE, the labelled beta sweep and the
alpha per draw at the registered beta point, and with --register writes e0
(protocol.register_e0) once the lead has confirmed the input shas. Session V20 made it.

Usage, from the repo root, with B2P_DATA_DIR and B2P_DATA_LOCK set to the scratch copy:
uv run python -I tools/v20_e0.py --pairs <json {year: [base_run, plus_run, data]}>
[--register]. It prints one JSON object; without --register it writes nothing.
"""

import argparse
import json
import math
import time
from pathlib import Path
from typing import Any

import numpy as np
from b2p import e0_area as ea
from b2p import fit, hazard, protocol
from b2p import fit_write as fw
from b2p import fit_year as fy
from b2p import hazard_draws as hd
from b2p.assumptions import load_assumptions
from b2p.draws import simulation_settings
from b2p.pipeline import ASSUMPTIONS

FIPS = "12001"
YEARS = (2016, 2017, 2018, 2019)


# The fit-year helpers live in the engine (b2p.fit_write, V20-fit); this script keeps
# its old private names for its own body.
_targets = fw.targets
_year = fw.year_pair
_keep = fw.keep_live
_sub = fw.draws_subset
_shock = fw.pooled_shock


def measure(spec: dict[str, list[str]]) -> dict[str, Any]:
    t0 = time.perf_counter()
    s = load_assumptions(ASSUMPTIONS)
    seed = simulation_settings(s)[1]
    raw = next(a.value for a in s.assumptions if a.key == "unit_sqft_multi")
    if not isinstance(raw, int | float) or isinstance(raw, bool):
        raise ValueError("unit_sqft_multi must be a number")
    sqft = float(raw)
    rule = ea.cell_rule()
    brule = protocol.beta_rule()
    prior = protocol.e_prior()
    tg, _ = _targets()
    ys = [_year(spec[str(y)], rule) for y in YEARS]
    full = fy.stack([y["pair"] for y in ys])
    in_cell = np.concatenate([y["area"].in_cell for y in ys])
    full_k, live = _keep(full)
    mask = in_cell[live]
    h0 = float(np.mean([y["area"].h0_sqft for y in ys]))
    kw: dict[str, Any] = {"counties": [FIPS], "seed": seed,
          "e_ppf": protocol.e_ppf(prior),
          "beta": brule.point, "shares": (0.0, 0.0, 1.0)}  # fmt: skip
    u0 = hd.build(s, shock_sd=0.0, **kw).u
    sd, sd_by = _shock([_keep(y["pair"])[0] for y in ys], full_k, u0, tg)
    hz = hd.build(s, shock_sd=sd, **kw)
    u, rep = hz.u, hz.replicate
    fl = ea.floor(full_k, mask, u, tg.mean, sd, h0, sqft)
    reps = [ea.e_at(full_k, mask, _sub(u, rep == r), tg.mean, sd, h0, sqft, 0.0).e
            for r in range(hd.REPLICATES)]  # fmt: skip
    bcap = fit.beta_cap(full_k.base, u)
    grid = ea.beta_sweep(brule, bcap)
    sweep = [{"beta": float(b), "e": ea.e_at(full_k, mask, u, tg.mean, sd, h0, sqft,
                                             float(b)).e,
              "label": ea.beta_label(brule, float(b))} for b in grid]  # fmt: skip
    af = fit.fit_alpha(fit.picked(full_k.base, u), u.beta, tg.mean, sd)
    alpha = {}
    for k, name in enumerate(hazard.CLASSES):
        col = af.alpha[:, 0, k]
        fin = np.isfinite(col)
        means = [float(np.mean(col[(rep == r) & fin])) for r in range(hd.REPLICATES)
                 if ((rep == r) & fin).any()]  # fmt: skip
        alpha[name] = {"mean": float(np.mean(col[fin])) if fin.any() else math.nan,
                       "se": float(np.std(means, ddof=1) / 4.0) if len(means) == 16
                       else math.nan, "finite_draws": int(fin.sum())}  # fmt: skip
    return {
        "e0": fl.e0, "e0_se": float(np.std(reps, ddof=1) / 4.0),
        "capacity_bound": fl.capacity_bound, "option_switch": fl.option_switch,
        "u0_5yr": fl.u0, "u1_5yr": fl.u1, "h0_sqft": h0, "unit_sqft": sqft,
        "shock_sd": sd, "shock_sd_by_class": sd_by, "beta_cap": bcap,
        "beta_point": brule.point, "beta_note": brule.note, "sweep": sweep,
        "alpha_at_beta_point": alpha, "alpha_unfit_cells": int(af.unfit.sum()),
        "per_year": {y: {"treated_parcels": d["treated"], "cells": d["area"].cells,
                         "cell_parcels": d["area"].cell_parcels,
                         "h0_sqft": d["area"].h0_sqft,
                         "mean_cell_sqm": d["area"].mean_cell_sqm}
                     for y, d in zip(YEARS, ys, strict=True)},
        "draws": int(u.n), "seed": seed, "atoms_kept": int(full_k.base.size),
        "wall_s": round(time.perf_counter() - t0, 1), "_floor": fl,
    }  # fmt: skip


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--pairs", type=Path, required=True)
    ap.add_argument("--register", action="store_true")
    a = ap.parse_args()
    spec = json.loads(a.pairs.read_text(encoding="utf-8"))
    res = measure(spec)
    fl = res.pop("_floor")
    if a.register:
        res["protocol_sha"] = protocol.register_e0(
            fl, fit_years=list(YEARS),
            atoms="fit-year vintage atoms 2016-2019 (b2p.fit_year, rollback >= y-1), "
            "stacked 1/4; denominator e0_treated_area (residential living area of the "
            "treated 100 m cells)",
        )  # fmt: skip
    print(json.dumps(res, indent=1, default=str))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
