"""This module is the post-run analysis registry (AMENDMENT-A2 A2-M11; D-1.25).

Each analysis entry has an id, a semver version, citation rows (or the design-choice
label) and an input contract; results are cached by (run_hash, id@version). It holds
the Saltelli design and the Saltelli first-order / Jansen total-order Sobol estimators
with replicate standard errors (Puy, Lo Piano, Saltelli and Levin 2022, Tables 1-2;
AMENDMENT-A1 A1-5a row 8b) and MASE against the naive forecast (Hyndman and Koehler
2006, section 3; A1-5a row 10). Step 2 session D (team lead 2026-11-28) adds
binomial_coverage (Kupiec 1995 eq. (6), opened 2026-11-28) and residual_moran
(b2p.moran). PIT is not registered until its paper is opened, and Christoffersen
(1998) is not cited (not opened). No new statistic: any result is a diagnostic only,
never the gate. Session V26 (WP3) made it.
"""

import json
import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import numpy as np
from scipy import stats  # type: ignore[import-untyped]
from scipy.special import xlogy  # type: ignore[import-untyped]

from b2p import methods
from b2p.draws import sobol_uniforms
from b2p.io import atomic_write

Array = np.ndarray


@dataclass(frozen=True)
class Analysis:
    """One registered post-run analysis (A2-M11)."""

    id: str
    version: str
    citation_ids: tuple[str, ...] | str
    contract: str


REGISTRY: Mapping[str, Analysis] = {
    "tornado_oat": Analysis(
        "tornado_oat", "1.0.0", methods.DESIGN_CHOICE,
        "per-draw run outputs and their drawn inputs; one input at a time at its "
        "p10 and p90 (b2p.aggregate.tornado)",
    ),
    "sobol_saltelli_jansen": Analysis(
        "sobol_saltelli_jansen", "1.0.0", ("A1-5a-8b",),
        "outputs on the Saltelli design A, B, AB_g of R RQMC replicates (D-1.25, "
        "D-4.7); groups registered with the job",
    ),
    "mase_vs_naive": Analysis(
        "mase_vs_naive", "1.0.0", ("A1-5a-10",),
        "observed and forecast counts of the backtest origins and the fit-year "
        "series for the naive scale; diagnostic only, never the gate",
    ),
    # Step 2 session D (team lead 2026-11-28, protocol validation_rule)
    "binomial_coverage": Analysis(
        "binomial_coverage", "1.0.0", ("S2D-kupiec",),
        "covered and scored cell counts of the backtest (central 80% interval); "
        "Kupiec proportion-of-failures LR against the nominal rate; diagnostic only, "
        "never the gate (cells of one origin are not independent)",
    ),
    "residual_moran": Analysis(
        "residual_moran", "1.0.0", ("S2D-moran", "S2D-weights", "S2D-holm"),
        "per county, class and block the mean normal score of the backtest PIT; "
        "Moran's I on queen weights (row-standardised, 9,999 permutations), kNN-4 "
        "check, Holm across classes x blocks (D-1.9); diagnostic only",
    ),
}  # fmt: skip

_SEMVER = re.compile(r"\d+\.\d+\.\d+")
_HASH = re.compile(r"[0-9a-f]{64}")


def check(registry: Mapping[str, Analysis]) -> None:
    """Raise ValueError unless every entry has its id, a semver, citation rows that
    exist in b2p.methods.CITATIONS (or the design-choice label) and a contract."""
    for key, a in registry.items():
        if a.id != key or _SEMVER.fullmatch(a.version) is None:
            raise ValueError(f"refused: analysis {key} needs its id and a semver")
        c = a.citation_ids
        if c != methods.DESIGN_CHOICE and not (
            isinstance(c, tuple) and c and all(x in methods.CITATIONS for x in c)
        ):
            raise ValueError(f"refused: analysis {key} needs citation rows that exist")
        if not a.contract.strip():
            raise ValueError(f"refused: analysis {key} needs an input contract")


@dataclass(frozen=True)
class SaltelliDesign:
    """The Saltelli A, B, AB_g matrices of R RQMC replicates (n points each, d inputs).

    Replicate j uses scrambled Sobol points of dimension 2d seeded by
    SeedSequence([seed, j]): A is the first d columns, B the last d. AB_g is A with
    the columns of group g taken from B. Points are uniforms in [0, 1).
    """

    d: int
    n: int
    r: int
    groups: tuple[tuple[int, ...], ...]
    seed: int

    @property
    def model_runs(self) -> int:
        return self.n * self.r * (2 + len(self.groups))

    def points(self) -> dict[tuple[Any, ...], Array]:
        a, b = [], []
        for j in range(self.r):
            s = int(np.random.SeedSequence([self.seed, j]).generate_state(1)[0])
            u = sobol_uniforms(self.n, 2 * self.d, s)
            a.append(u[:, : self.d])
            b.append(u[:, self.d :])
        A, B = np.vstack(a), np.vstack(b)
        out: dict[tuple[Any, ...], Array] = {("A",): A, ("B",): B}
        for g, cols in enumerate(self.groups):
            ab = A.copy()
            ab[:, list(cols)] = B[:, list(cols)]
            out[("AB", g)] = ab
        return out


def saltelli_design(
    d: int, n: int, r: int, groups: Sequence[Sequence[int]], seed: int
) -> SaltelliDesign:
    """Return the design; refuse empty, repeated or out-of-range group columns."""
    seen = [c for g in groups for c in g]
    if not groups or any(not g for g in groups) or len(seen) != len(set(seen)):
        raise ValueError("groups must be non-empty and must not share a column")
    if any(c < 0 or c >= d for c in seen):
        raise ValueError(f"group columns must lie in 0..{d - 1}")
    if r < 2:
        raise ValueError("replicate SEs need at least 2 replicates")
    return SaltelliDesign(d, n, r, tuple(tuple(g) for g in groups), seed)


@dataclass(frozen=True)
class SobolResult:
    """Group first-order and total-order indices with replicate SEs."""

    first: Array
    total: Array
    first_se: Array
    total_se: Array


def sobol_saltelli_jansen(
    design: SaltelliDesign, f: Mapping[tuple[Any, ...], Array]
) -> SobolResult:
    """Return Saltelli first-order S_g = mean(f_B (f_ABg - f_A)) / V and Jansen
    total-order T_g = mean((f_A - f_ABg)^2) / (2 V) per replicate, V the variance of
    f_A and f_B pooled; the index is the replicate mean, its SE the replicate SD /
    sqrt(R) (D-4.7). Refuse an output with zero variance in a replicate."""
    n, r, g = design.n, design.r, len(design.groups)
    fa = np.asarray(f[("A",)], float).reshape(r, n)
    fb = np.asarray(f[("B",)], float).reshape(r, n)
    v = np.concatenate([fa, fb], axis=1).var(axis=1)
    if (v <= 0).any():
        raise ValueError("refused: the output has zero variance in a replicate")
    s = np.empty((r, g))
    t = np.empty((r, g))
    for k in range(g):
        fab = np.asarray(f[("AB", k)], float).reshape(r, n)
        s[:, k] = (fb * (fab - fa)).mean(axis=1) / v
        t[:, k] = 0.5 * ((fa - fab) ** 2).mean(axis=1) / v
    root = np.sqrt(r)
    return SobolResult(
        s.mean(axis=0), t.mean(axis=0),
        s.std(axis=0, ddof=1) / root, t.std(axis=0, ddof=1) / root,
    )  # fmt: skip


def mase(actual: Array, forecast: Array, train: Array) -> float:
    """Return mean |actual - forecast| over the in-sample mean absolute one-step naive
    error of train (Hyndman and Koehler 2006, section 3). Refuse a zero naive scale."""
    scale = float(np.abs(np.diff(np.asarray(train, float))).mean())
    if scale <= 0:
        raise ValueError("refused: the naive in-sample scale is 0 (constant series)")
    err = np.abs(np.asarray(actual, float) - np.asarray(forecast, float))
    return float(err.mean()) / scale


def binomial_coverage(covered: int, n: int, nominal: float) -> dict[str, Any]:
    """Coverage test of n scored cells, covered of them inside the central interval
    of nominal coverage: Kupiec's proportion-of-failures likelihood ratio LR =
    -2 ln[(1 - p*)^(n - x) p*^x] + 2 ln[(1 - x/n)^(n - x) (x/n)^x], x = n - covered
    failures, p* = 1 - nominal, chi-square 1 df (Kupiec 1995 eq. (6)); 0 ln 0 = 0.
    The exact two-sided binomial p (scipy.stats.binomtest) is given as a check (a
    design choice, no opened source). Refuse n < 1 or covered outside 0..n."""
    if n < 1 or not 0 <= covered <= n:
        raise ValueError(f"refused: covered {covered} of n {n}")
    if not 0.0 < nominal < 1.0:
        raise ValueError(f"refused: nominal coverage {nominal}")
    x = n - covered
    ps = 1.0 - nominal
    ph = x / n
    lr = float(-2.0 * (xlogy(n - x, 1.0 - ps) + xlogy(x, ps))
               + 2.0 * (xlogy(n - x, 1.0 - ph) + xlogy(x, ph)))  # fmt: skip
    lr = max(lr, 0.0)  # rounding below 0 at x / n = p*
    return {
        "cells": int(n),
        "covered": int(covered),
        "coverage": covered / n,
        "nominal": float(nominal),
        "kupiec_lr": lr,
        "kupiec_p": float(stats.chi2.sf(lr, 1)),
        "exact_p": float(stats.binomtest(int(covered), int(n), nominal).pvalue),
    }


def ref(analysis_id: str) -> str:
    """Return "id@version" of a registered analysis, as a run manifest's analyses list
    holds it (Session F7, Q2); KeyError for an unregistered one."""
    a = REGISTRY[analysis_id]
    return f"{a.id}@{a.version}"


def cache_key(run_hash: str, analysis_id: str) -> tuple[str, str]:
    """Return (run_hash, id@version); KeyError for an unregistered analysis."""
    if _HASH.fullmatch(run_hash) is None:
        raise ValueError(f"run_hash must be 64 hex characters, got {run_hash!r}")
    a = REGISTRY[analysis_id]
    return run_hash, f"{a.id}@{a.version}"


def _path(root: Path, key: tuple[str, str]) -> Path:
    return Path(root) / "analyses" / key[0] / f"{key[1]}.json"


def cached(root: Path, key: tuple[str, str]) -> dict[str, Any] | None:
    """Return the cached result of key under root, or None."""
    p = _path(root, key)
    if not p.is_file():
        return None
    out: dict[str, Any] = json.loads(p.read_text(encoding="utf-8"))
    return out


def store(root: Path, key: tuple[str, str], result: Mapping[str, Any]) -> Path:
    """Write the result of key under root (sorted JSON, atomic); return its path."""
    p = _path(root, key)
    p.parent.mkdir(parents=True, exist_ok=True)
    atomic_write(p, (json.dumps(dict(result), sort_keys=True) + "\n").encode())
    return p
