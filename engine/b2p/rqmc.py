"""This module computes the RQMC standard errors of the 2.x run (D-4.7, FI-26):
numbers pooled over all R x m draws, and their SEs as the SD across the R = 16
replicate estimates / sqrt(R). Session V21 made it (WP2 item 4).

The draws come in R contiguous blocks of m points, one block per scrambled Sobol
replicate (b2p.hazard_draws). The SE of the mean, of P(>0) and of P(effect > T)
(p_meaningful, D-3.16, FI-26) use the replicate formula; the median, p10 and p90 use
it too, but each m-point replicate quantile is biased, so those SEs are labelled
approximate (D-4.7, DM4 vote). A P(>0) SE of 0 shows "< 1 in N".
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

import numpy as np

REPLICATES = 16  # D-4.7, TL4
APPROXIMATE = "approximate (each replicate quantile of m points is biased; D-4.7)"

Array = Any


@dataclass(frozen=True)
class Summary:
    """Pooled numbers and their RQMC standard errors for one outcome."""

    n_draws: int
    mean: float
    se_mean: float
    p_gt0: float
    se_p_gt0: float
    p_gt0_note: str | None
    se_median: float
    se_p10: float
    se_p90: float
    quantile_se_label: str
    p_meaningful: float | None = None
    se_p_meaningful: float | None = None


def _blocks(replicate: Array, n: int) -> int:
    """m, the points per replicate; refuse anything but 16 equal contiguous blocks
    in replicate order."""
    rep = np.asarray(replicate)
    if rep.shape != (n,) or n % REPLICATES:
        raise ValueError(
            f"RQMC needs {REPLICATES} replicates of equal size: {rep.shape}"
        )
    m = n // REPLICATES
    if not np.array_equal(rep, np.repeat(np.arange(REPLICATES), m)):
        raise ValueError(
            f"the draws must come in {REPLICATES} contiguous replicate blocks of {m}"
        )
    return m


def _se(per: Array) -> float:
    """SD across the replicate estimates / sqrt(R) (ddof 1)."""
    return float(np.std(per, ddof=1) / np.sqrt(REPLICATES))


# Rounding noise is not a sign (lead, bug found by V23 on planted Alachua 2.x: up to
# 2.7e-12 homes of bill minus today in 101 and 186 of 1,024 draws, random sign): a
# per-draw delta within SIGN_TOL_REL x max(1, |today|) of 0 counts as 0, neither
# above nor below. One rule for every per-draw sign, P(>0) and P(x > T).
SIGN_TOL_REL = 1e-9


def sign_tol(today: Array | float) -> Array:
    """The per-draw tolerance: SIGN_TOL_REL x max(1, |today|)."""
    return SIGN_TOL_REL * np.maximum(1.0, np.abs(np.asarray(today, dtype=np.float64)))


def sign_of(delta: Array, today: Array | float) -> Array:
    """The per-draw sign (-1, 0, 1) of delta, 0 within sign_tol(today)."""
    d = np.asarray(delta, dtype=np.float64)
    tol = sign_tol(today)
    return np.where(d > tol, 1, np.where(d < -tol, -1, 0))


def summary(
    x: Array, replicate: Array, threshold: Array | None = None,
    today: Array | None = None,
) -> Summary:  # fmt: skip
    """Return the pooled mean, P(>0), and, with threshold (one T per draw),
    P(x > T), each with its replicate SE; and the replicate SEs of the median, p10
    and p90 (labelled approximate). today (one per draw; None: 0) sets the sign
    tolerance: a draw counts above 0 (or T) only past sign_tol(today)."""
    v = np.asarray(x, dtype=np.float64)
    n = v.size
    m = _blocks(replicate, n)
    if not np.isfinite(v).all():
        raise ValueError("RQMC summaries need finite draws")
    blocks = v.reshape(REPLICATES, m)
    tol = np.broadcast_to(sign_tol(0.0 if today is None else today), (n,))
    if tol.shape != (n,) or not np.isfinite(tol).all():
        raise ValueError("today needs one finite value per draw")
    tol_b = tol.reshape(REPLICATES, m)
    pos = blocks > tol_b
    se_p = _se(pos.mean(axis=1))
    q = np.percentile(blocks, [10.0, 50.0, 90.0], axis=1)
    out = Summary(
        n_draws=n,
        mean=float(v.mean()),
        se_mean=_se(blocks.mean(axis=1)),
        p_gt0=float(pos.mean()),
        se_p_gt0=se_p,
        p_gt0_note=f"< 1 in {n:,}" if se_p == 0.0 else None,
        se_median=_se(q[1]),
        se_p10=_se(q[0]),
        se_p90=_se(q[2]),
        quantile_se_label=APPROXIMATE,
    )
    if threshold is None:
        return out
    t = np.asarray(threshold, dtype=np.float64)
    if t.shape != (n,) or not np.isfinite(t).all():
        raise ValueError("the meaningful threshold needs one finite value per draw")
    hit = blocks - t.reshape(REPLICATES, m) > tol_b
    return Summary(
        **{
            **out.__dict__,
            "p_meaningful": float(hit.mean()),
            "se_p_meaningful": _se(hit.mean(axis=1)),
        }
    )


def meaningful_threshold(
    today: Array, *, share: float, min_homes: float | None
) -> Array:
    """T per draw (D-3.16, protocol.yaml thresholds.meaningful_effect): share x
    today's five-year total, at least min_homes for a county or district (None for
    the state)."""
    t = share * np.asarray(today, dtype=np.float64)
    return t if min_homes is None else np.maximum(t, float(min_homes))
