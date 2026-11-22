"""This module gives one lot's chance on its finished 2.x run's own draws, for the A1-7
parcel card: per side (today, each bill) the yearly chance of a permit and the
five-year expected homes per draw with their 80% bands, the ADU homes, and per
option slot its units and the share of draws whose margin g is at least 0.

Session V28b made it (WP3; project lead decision Q1, 2026-11-22). The units come from
b2p.hazard.evaluate (the one hazard path) on the lot's own atom per side
(b2p.atoms.lot_atoms) and the run's draws (b2p.runs.run_hazard); the yearly chance
from the run's own option rule (its manifest's methods map, never a default) as
1 - keep^(1/5). The county demand ceiling acts on the county total, not on one lot,
so every number here is before it (UNCAPPED_LABEL). It is the chance for a lot with
these characteristics, not a prediction that this lot will be built.
"""

from __future__ import annotations

import dataclasses
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import numpy as np

from b2p import hazard
from b2p.atoms import SLOTS, lot_atoms
from b2p.runs import RunHazard, run_hazard
from b2p.store import COUNTY_FIPS

UNCAPPED_LABEL = (
    "before the county demand ceiling: the ceiling caps the county total, not one "
    "lot, so a lot's numbers are its share of the uncapped supply"
)
A17_LINE = (
    "This is the chance for a lot with these characteristics, not a prediction that "
    "this lot will be built."
)

LotRun = RunHazard


@dataclass(frozen=True)
class Band:
    """The median and the 80% interval (p10 to p90) of one value over the draws."""

    median: float
    p10: float
    p90: float


@dataclass(frozen=True)
class OptionView:
    """One option slot of the lot on one side: its units, whether it is a valid
    choice, and the share of draws whose margin g (RLV / acquisition - 1) is >= 0."""

    option: str
    units: float
    valid: bool
    g_positive_share: float


@dataclass(frozen=True)
class LotSide:
    """One side of the lot: per draw the yearly chance p and the expected five-year
    homes units (both before the ceiling) and the ADU homes adu, their bands, the
    option slots, and the best option (the valid slot with the largest share of
    draws with g >= 0, then the most units; None when no valid slot has any)."""

    scenario: str
    side: str
    p: Any
    units: Any
    adu: Any
    p_band: Band
    units_band: Band
    adu_band: Band
    options: list[OptionView]
    best: str | None


@dataclass(frozen=True)
class LotOutlook:
    """Every side of one lot of a run, keyed (scenario, side), and the label every
    number carries."""

    co_no: int
    parcel_id: str
    sides: dict[tuple[str, str], LotSide]
    label: str = UNCAPPED_LABEL


def lot_run(run_dir: Path, data: Path | None = None) -> LotRun:
    """The run's draws for lot_outlook (b2p.runs.run_hazard); build once per run."""
    return run_hazard(run_dir, data)


def _band(x: Any) -> Band:
    q = np.percentile(np.asarray(x, dtype=np.float64), [50, 10, 90])
    return Band(float(q[0]), float(q[1]), float(q[2]))


def _county_draws(u: Any, c: int) -> Any:
    """The draws of one county (alpha, shock and the ADU alpha sliced to it)."""
    return dataclasses.replace(
        u,
        alpha=np.ascontiguousarray(u.alpha[:, c : c + 1, :]),
        shock=np.ascontiguousarray(u.shock[:, c : c + 1]),
        alpha_adu=np.ascontiguousarray(u.alpha_adu[:, c : c + 1]),
    )


def _det_of(ctx: LotRun, co_no: int) -> Path | None:
    import json

    for det in ctx.dets:
        run = json.loads((det / "run.json").read_text(encoding="utf-8"))
        if int(co_no) in {int(c) for c in run["counties"]}:
            return det
    return None


def lot_outlook(ctx: LotRun, co_no: int, parcel_id: str) -> LotOutlook | None:
    """Return the lot's outlook on the run's draws, or None when the lot (or its
    county) is not in the run."""
    fips = COUNTY_FIPS.get(int(co_no))
    if fips is None or fips not in ctx.fips:
        return None
    det = _det_of(ctx, co_no)
    if det is None:
        return None
    got = lot_atoms(det, int(co_no), str(parcel_id))
    if got is None:
        return None
    atoms, sides = got
    u = _county_draws(ctx.u, ctx.fips.index(fips))
    rows = atoms.n_rows
    ev = hazard.evaluate(atoms, u, methods=ctx.methods, ceiling=np.full(rows, np.inf))
    g = hazard.margins(atoms, u)  # (n, A, K), NaN in an invalid slot
    valid = np.asarray(atoms.valid, dtype=bool)
    units = (
        np.asarray(atoms.units, dtype=np.float64)
        * np.asarray(atoms.parcels, dtype=np.float64)[:, None]
    )
    with np.errstate(invalid="ignore"):
        g_rule = np.where(np.isnan(g), -np.inf, g)
    _, keep = ctx.methods.option_rule(
        g_rule, u.alpha, u.shock, u.beta, np.asarray(atoms.county, np.int64),
        units, np.asarray(atoms.cls, np.int64), valid,
    )  # fmt: skip
    p_all = np.clip(1.0 - np.power(np.clip(keep, 0.0, 1.0), 0.2), 0.0, 1.0)
    out: dict[tuple[str, str], LotSide] = {}
    row_of = np.asarray(atoms.row, dtype=np.int64)
    for a in range(atoms.size):
        key = sides[int(row_of[a])]
        with np.errstate(invalid="ignore"):
            share = np.where(valid[a], np.mean(g[:, a, :] >= 0.0, axis=0), 0.0)
        opts = [
            OptionView(SLOTS[j], float(units[a, j]), bool(valid[a, j]), float(share[j]))
            for j in range(valid.shape[1])
        ]
        best = None
        cands = [o for o in opts if o.valid and o.g_positive_share > 0.0]
        if cands:
            best = max(cands, key=lambda o: (o.g_positive_share, o.units)).option
        r = int(row_of[a])
        lot_units = np.asarray(ev.uncapped[r], dtype=np.float64)
        adu = np.asarray(ev.adu[r], dtype=np.float64)
        p = p_all[:, a]
        out[key] = LotSide(
            scenario=key[0], side=key[1], p=p, units=lot_units, adu=adu,
            p_band=_band(p), units_band=_band(lot_units), adu_band=_band(adu),
            options=opts, best=best,
        )  # fmt: skip
    return LotOutlook(int(co_no), str(parcel_id), out)
