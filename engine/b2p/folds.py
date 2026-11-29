"""This module holds the spatial validation folds of Phase S (06-DESIGN D-1.9; Step 2
session D, team lead 2026-11-28, protocol validation_rule): leave-county-out folds
for the shared keys (the pool step's shock sd, shares and beta cap), leave-region-out
folds for the tuned keys (the alpha shrinkage toward the regional planning council
and the state), each fold with its parcel share, and the scoring of the held-out
counties' rolling-origin backtests: pooled and parcel-weighted coverage, the Kupiec
coverage test, MASE and residual Moran's I with Holm across classes x blocks.

It runs on the statewide server: the per-fold refits are b2p fit pool / write-fitted
--pool / shrink on the fold's training counties (b2p.fit_pool), then b2p.rolling per
held-out county. On this Mac (rule A3) only synthetic counties and Alachua alone are
used. Every result is a diagnostic, never the gate or the sealed read.
"""

from __future__ import annotations

import dataclasses
import json
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import numpy as np
from scipy import stats  # type: ignore[import-untyped]

from b2p import analyses, hazard, moran, rolling

COUNTY, REGION = "county", "region"
KINDS = {COUNTY: "leave-county-out (shared keys)",
         REGION: "leave-region-out (tuned keys)"}  # fmt: skip
NOMINAL = 0.8  # the central 80% interval of passrule.covered80
ALPHA = 0.05  # protocol validation_rule moran.family_alpha (design choice)
MORAN_SEED = 20261128  # protocol validation_rule moran.seed
PIT_CLIP = 1e-12  # a randomized PIT is in (0, 1); clipped before the normal score
BLOCKS = rolling.BLOCKS  # the backtest blocks of the class x block family


@dataclass(frozen=True)
class Fold:
    """One fold: its kind and id, the held-out counties, the training counties (both
    sorted FIPS) and the held-out share of the parcels."""

    kind: str
    id: str
    held_out: tuple[str, ...]
    train: tuple[str, ...]
    parcel_share: float


def _shares(counties: Sequence[str], parcels: Mapping[str, int]) -> dict[str, float]:
    miss = [c for c in counties if c not in parcels]
    if miss:
        raise ValueError(f"folds: no parcel count for {miss}")
    if any(int(parcels[c]) < 0 for c in counties):
        raise ValueError("folds: a parcel count is negative")
    total = sum(int(parcels[c]) for c in counties)
    if total <= 0:
        raise ValueError("folds: the counties hold no parcels")
    return {c: int(parcels[c]) / total for c in counties}


def plan(
    kind: str, counties: Sequence[str], regions: Mapping[str, str],
    parcels: Mapping[str, int],
) -> list[Fold]:  # fmt: skip
    """The folds of kind over counties: one per county (COUNTY) or one per regional
    planning council with a county in the set (REGION, regions maps FIPS to RPC id).
    A fold needs a training county, so one county (or one region) gives no fold."""
    if kind not in KINDS:
        raise ValueError(f"folds: kind must be one of {sorted(KINDS)}")
    cs = sorted(set(counties))
    if len(cs) != len(counties):
        raise ValueError("folds: a county is listed twice")
    share = _shares(cs, parcels)
    groups: dict[str, tuple[str, ...]]
    if kind == COUNTY:
        groups = {c: (c,) for c in cs}
    else:
        miss = [c for c in cs if c not in regions]
        if miss:
            raise ValueError(f"folds: no region for {miss}")
        groups = {}
        for c in cs:
            groups.setdefault(regions[c], ())
            groups[regions[c]] += (c,)
    if len(groups) < 2:
        return []
    out = []
    for gid in sorted(groups):
        held = tuple(sorted(groups[gid]))
        out.append(Fold(kind, gid, held, tuple(c for c in cs if c not in held),
                        sum(share[c] for c in held)))  # fmt: skip
    return out


def check_cover(folds: Sequence[Fold], counties: Sequence[str]) -> None:
    """Refuse folds that do not hold out every county exactly once, train on a
    held-out county, or whose parcel shares do not add to 1."""
    held = [c for f in folds for c in f.held_out]
    if sorted(held) != sorted(set(counties)) or len(held) != len(set(held)):
        raise ValueError("folds: every county must be held out exactly once")
    for f in folds:
        if set(f.held_out) & set(f.train) or not f.train:
            raise ValueError(f"folds: fold {f.id} trains on its held-out county")
    if not np.isclose(sum(f.parcel_share for f in folds), 1.0, rtol=0, atol=1e-12):
        raise ValueError("folds: the parcel shares do not add to 1")


def train_mask(fold: Fold, counties: Sequence[str]) -> Any:
    """The fit mask of b2p.fit_pool.shrink_cells for fold over counties (in their
    order): True on the training counties."""
    return np.array([c in fold.train for c in counties], dtype=bool)


def pool_folds(
    folds: Sequence[Fold], paths: Mapping[str, Path], bps: Path,
    regions: Mapping[str, str], **kw: Any,
) -> dict[str, Any]:  # fmt: skip
    """The shared settings of each fold (b2p.fit_pool.pool on its training counties'
    stage-1 files): the held-out counties are then refitted under them (stage 2)."""
    from b2p import fit_pool

    return {f.id: fit_pool.pool([paths[c] for c in f.train], bps, regions, **kw)
            for f in folds}  # fmt: skip


# --- scoring --------------------------------------------------------------------------


def _cells(run: Mapping[str, Any]) -> list[tuple[int, dict[str, Any]]]:
    return [(int(r["origin"]), c) for r in run.get("origins", []) if r.get("run")
            for c in r["cells"] if c.get("scored")]  # fmt: skip


def residuals(
    runs: Mapping[str, Mapping[str, Any]],
) -> dict[tuple[str, str], dict[str, float]]:
    """Per (class, block) and county: the mean normal score Phi^-1(PIT) of the
    county's scored cells in the block (PIT clipped to [PIT_CLIP, 1 - PIT_CLIP]);
    under a calibrated predictive each score is standard normal."""
    out: dict[tuple[str, str], dict[str, float]] = {
        (c, b): {} for c in hazard.CLASSES for b in BLOCKS
    }
    for fips, run in runs.items():
        acc: dict[tuple[str, str], list[float]] = {}
        for origin, cell in _cells(run):
            for b, years in BLOCKS.items():
                if origin in years:
                    u = min(max(float(cell["pit"]), PIT_CLIP), 1.0 - PIT_CLIP)
                    acc.setdefault((cell["class"], b), []).append(
                        float(stats.norm.ppf(u))
                    )
        for key, zs in acc.items():
            out[key][fips] = float(np.mean(zs))
    return out


def moran_family(
    res: Mapping[tuple[str, str], Mapping[str, float]],
    nb: Mapping[str, Sequence[str]], *, seed: int = MORAN_SEED,
    permutations: int = moran.PERMUTATIONS, alpha: float = ALPHA,
) -> dict[str, Any]:  # fmt: skip
    """Moran's I of each class x block residual map over nb, Holm across the family;
    test k (in CLASSES x BLOCKS order) draws its permutations from
    SeedSequence([seed, k])."""
    tests: dict[str, moran.MoranTest | str] = {}
    for k, (key, vals) in enumerate(sorted(res.items(), key=_order)):
        s = int(np.random.SeedSequence([seed, k]).generate_state(1)[0])
        tests[f"{key[0]} {key[1]}"] = moran.moran_test(
            vals, nb, permutations=permutations, seed=s
        )
    return moran.family(tests, alpha)


def _order(item: tuple[tuple[str, str], Any]) -> tuple[int, int]:
    (c, b), _ = item
    return hazard.CLASSES.index(c), list(BLOCKS).index(b)


def score(
    folds: Sequence[Fold], runs: Mapping[str, Mapping[str, Any]], *,
    queen: Mapping[str, Sequence[str]], knn: Mapping[str, Sequence[str]],
    seed: int = MORAN_SEED, permutations: int = moran.PERMUTATIONS,
) -> dict[str, Any]:  # fmt: skip
    """Score the held-out backtests: runs maps each county to the b2p.rolling run of
    its fold's refit. Per fold the coverage of its held-out cells; pooled the Kupiec
    coverage test over every held-out cell and the parcel-weighted coverage (each
    fold's coverage x its parcel share, over the folds with a scored cell, shares
    renormalised); MASE over the cells; residual Moran (queen, and kNN as a check)."""
    held = [c for f in folds for c in f.held_out]
    miss = sorted(set(held) - set(runs))
    if miss:
        raise ValueError(f"folds: no backtest for the held-out counties {miss}")
    per: list[dict[str, Any]] = []
    cov_all: list[bool] = []
    for f in folds:
        cells = [c for x in f.held_out for _, c in _cells(runs[x])]
        cov = [bool(c["covered"]) for c in cells]
        cov_all += cov
        per.append({"id": f.id, "held_out": list(f.held_out),
                    "parcel_share": f.parcel_share, "cells": len(cov),
                    "coverage": float(np.mean(cov)) if cov else None})  # fmt: skip
    use = [p for p in per if p["coverage"] is not None]
    w = sum(p["parcel_share"] for p in use)
    weighted = (sum(p["parcel_share"] * p["coverage"] for p in use) / w
                if use and w > 0 else None)  # fmt: skip
    rows = [r for c in held for r in runs[c].get("origins", [])]
    res = residuals({c: runs[c] for c in held})
    return {
        "kind": folds[0].kind if folds else None,
        "label": "diagnostic, not sealed and not the gate (D-1.9, protocol "
        "validation_rule)",
        "folds": per,
        "coverage": (
            analyses.binomial_coverage(sum(cov_all), len(cov_all), NOMINAL)
            if cov_all
            else None
        ),  # fmt: skip
        "coverage_parcel_weighted": weighted,
        "binomial_analysis": analyses.ref("binomial_coverage"),
        "mase": rolling.mase_block(rows),
        "moran": {
            "analysis": analyses.ref("residual_moran"),
            "queen": moran_family(res, queen, seed=seed, permutations=permutations),
            "knn_check": moran_family(
                res, knn, seed=seed, permutations=permutations
            ),  # fmt: skip
        },
    }


def run_folds(
    folds: Sequence[Fold],
    refit: Callable[[Fold], Mapping[str, Mapping[str, Any]]],
    **score_kw: Any,
) -> dict[str, Any]:
    """Refit each fold on its training counties and backtest its held-out counties
    (refit(fold) -> {held-out county: b2p.rolling run}), then score them all."""
    runs: dict[str, Mapping[str, Any]] = {}
    for f in folds:
        got = refit(f)
        if set(got) != set(f.held_out):
            raise ValueError(f"folds: fold {f.id} returned {sorted(got)}, not its "
                             f"held-out counties {list(f.held_out)}")  # fmt: skip
        runs.update(got)
    return score(folds, runs, **score_kw)


def cli_plan(args: Any) -> int:
    """b2p fit folds: the fold plan of the counties in --parcels (json {fips:
    parcels}), every county held out once, written to --out. Alachua alone off the
    statewide server (rule A3), which gives no fold."""
    from b2p import states
    from b2p.fit_pool import statewide_gate
    from b2p.io import atomic_write

    raw = json.loads(Path(args.parcels).read_text(encoding="utf-8"))
    if not isinstance(raw, dict) or not all(
        isinstance(v, int) and not isinstance(v, bool) for v in raw.values()
    ):
        raise ValueError("--parcels must be a json object of fips: parcel count")
    parcels = {str(k): int(v) for k, v in raw.items()}
    counties = sorted(parcels)
    statewide_gate(counties)
    fs = plan(args.kind, counties, dict(states.active().county_region), parcels)
    if not fs:
        print("no fold: a fold needs a training county (one county or one region)")
        return 2
    check_cover(fs, counties)
    body = {"kind": args.kind, "label": KINDS[args.kind],
            "rule": "validation_rule 1.0.0",
            "folds": [dataclasses.asdict(f) for f in fs]}  # fmt: skip
    atomic_write(Path(args.out), (json.dumps(body, indent=1, sort_keys=True)
                                  + "\n").encode())  # fmt: skip
    print(json.dumps({"plan": str(args.out), "folds": len(fs)}))
    return 0
