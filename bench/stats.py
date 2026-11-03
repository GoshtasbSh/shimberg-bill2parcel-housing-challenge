"""This module summarizes the warm-run timings of one bench stage or metric.

Session V02 made it: median, min, max, the samples and the relative spread
(max - min) / median.
"""

from statistics import median
from typing import Any


def summarize(samples: list[float]) -> dict[str, Any]:
    """Return median, min, max, samples and spread_rel of the warm samples."""
    mid = median(samples)
    lo, hi = min(samples), max(samples)
    return {
        "median": mid,
        "min": lo,
        "max": hi,
        "samples": list(samples),
        "spread_rel": (hi - lo) / mid if mid > 0 else 0.0,
    }
