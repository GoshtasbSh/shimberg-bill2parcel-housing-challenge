"""This module holds the plain names the run commands share: metrics, scenarios.

It imports nothing heavy, so the b2p command line can build its argument parser without
loading numpy, pyarrow or scipy; aggregate.py and pipeline.py re-export these names.
The Session 07 recheck made it (finding PERF-1) from names Sessions 04 and 05 defined.
"""

from typing import Literal, get_args

Metric = Literal["permits_authorized", "completions", "stock"]
METRICS: tuple[str, ...] = get_args(Metric)
DEFAULT_SCENARIOS: tuple[str, ...] = (
    "adu-benchmark",
    "fees-benchmark",
    "missing-middle-benchmark",
    "parking-benchmark",
    "transit-benchmark",
)
