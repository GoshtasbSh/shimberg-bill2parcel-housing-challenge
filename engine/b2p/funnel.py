"""This module counts the funnel: parcels reaching each stage, all parcels to feasible.

A parcel reaches a stage when any non-keep option reaches it and every stage before it
for that same option; missing inputs and no estimate are counted apart, never as
feasible or infeasible. Session 04 made it.
"""

from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any

import numpy as np
import numpy.typing as npt

from b2p.eligibility import Eligibility
from b2p.manifests import FunnelStage

Array = npt.NDArray[Any]

STAGES: tuple[str, ...] = (
    "all parcels",
    "in scope",
    "option base",
    "eligible",
    "fits",
    "feasible",
    "missing inputs",
    "no estimate",
)


@dataclass(frozen=True)
class OptionStages:
    """One option's per-parcel stage flags, in parcel order (bool arrays)."""

    base: Array
    eligible: Array
    fits: Array
    feasible: Array
    missing: Array
    no_estimate: Array


def stages_of(elig: Eligibility, units: Array, feasible: Array) -> OptionStages:
    """Return the stage flags of one option from eligibility, units and feasibility."""
    return OptionStages(
        base=np.asarray(elig.base, dtype=bool),
        eligible=np.asarray(elig.eligible, dtype=bool),
        fits=np.asarray(units) > 0,
        feasible=np.asarray(feasible, dtype=bool),
        missing=elig.status == "missing_inputs",
        no_estimate=elig.status == "no_estimate",
    )


def funnel(
    status_by_option: Mapping[str, OptionStages], in_scope: Array
) -> list[FunnelStage]:
    """Return the parcel count at each of STAGES, over every option given.

    Counts are non-increasing from all parcels to feasible: a stage needs the parcel
    in scope and every earlier stage for the same option. Missing inputs and no
    estimate count in-scope parcels where any option has that status.
    """
    scope = np.asarray(in_scope, dtype=bool)
    n = len(scope)
    reached = np.zeros((4, n), dtype=bool)
    missing = np.zeros(n, dtype=bool)
    no_estimate = np.zeros(n, dtype=bool)
    for option, s in status_by_option.items():
        flags = (s.base, s.eligible, s.fits, s.feasible, s.missing, s.no_estimate)
        if any(len(f) != n for f in flags):
            raise ValueError(f"{option}: stage arrays and scope differ in length")
        chain = scope.copy()
        for i, flag in enumerate(flags[:4]):
            chain &= flag
            reached[i] |= chain
        missing |= scope & s.missing
        no_estimate |= scope & s.no_estimate
    numbers = [n, int(scope.sum()), *(int(r.sum()) for r in reached)]
    numbers += [int(missing.sum()), int(no_estimate.sum())]
    return [
        FunnelStage(name=name, count=c) for name, c in zip(STAGES, numbers, strict=True)
    ]


def funnel_by_option(
    status_by_option: Mapping[str, OptionStages], in_scope: Array
) -> dict[str, list[FunnelStage]]:
    """Return one funnel per option, each counted on its own."""
    return {
        option: funnel({option: s}, in_scope) for option, s in status_by_option.items()
    }
