"""This module is the `b2p sensitivity` job of a 2.x run (V26 WP3, B14, D-1.25): the
model wrapper that evaluates the run's state five-year bill minus today total per
scenario on any uniform matrix in the dims layout, at the registered beta 0 with the
run's own fitted alpha, methods, atoms and ceilings. Session V26-sobol made it.

At beta 0 the fitted alpha does not depend on the draw (fitted 12001-f3349e13: SD 0
across all 1,024 draws), so new design points need no refit; an alpha that varies by
draw is refused, never refitted here. The ADU class is not evaluated: ADUs are never
part of permits, so the headline does not read them (as the beta sweep job).
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any, cast

import numpy as np

from b2p import aggregate, hazard_draws, hazard_run, runs
from b2p.runnames import Metric

Array = np.ndarray
BLOCK = 1024  # rows per evaluate call: one run's draws (memory bound, not the bytes)

# dims columns that never reach the 2.x headline (lead decision Q2, 2026-11-22)
LEFT_OUT: dict[int, str] = {
    9: "take_up_rate_adu: not consumed by the 2.x hazard (D-4.10)",
    10: "take_up_rate_missing_middle: not consumed by the 2.x hazard (D-4.10)",
    11: "take_up_rate_multifamily: not consumed by the 2.x hazard (D-4.10)",
    12: "local_veto_probability: not consumed by the 2.x hazard (D-4.10)",
    hazard_draws.E_COLUMN: (
        "e (the study elasticity): beta is the registered point 0, so e does not "
        "reach the headline"
    ),
}


def draw_free_alpha(alpha: Any) -> Array:
    """Return the one alpha (counties, classes) of a fit whose alpha (draws,
    counties, classes) is the same in every draw (NaN, an unfit cell, stays NaN).
    Refuse an alpha that varies by draw: new design points would then need a refit
    per point, which this job does not compute (lead decision Q3)."""
    a = np.asarray(alpha, dtype=np.float64)
    first = a[0]
    same = (a == first) | (np.isnan(a) & np.isnan(first))
    if not same.all():
        raise ValueError(
            "refused: the fitted alpha varies by draw (a beta > 0 fit); a Sobol "
            "design would need a refit per point, which is not computed"
        )
    return np.array(first)


@dataclass(frozen=True)
class Model:
    """A 2.x run's hazard, ready to evaluate on new uniform rows (b2p.runs.
    load_hazard_run): alpha is the draw-free fitted alpha (counties, classes)."""

    h: runs.HazardRun
    alpha: Array
    block: int = BLOCK

    @property
    def scenarios(self) -> list[str]:
        return list(self.h.manifest.scenarios)

    def run_inputs(self) -> tuple[Array, Array]:
        """The run's own uniforms (draws, 64) and county z (draws, counties)."""
        hd = self.h.hz.hd
        parts = hd.shock_parts
        cols = [parts.names.index(f"county:{c}") for c in self.h.fips]
        return np.array(hd.uniforms), np.array(parts.z[:, cols])

    def outcome(self, uniforms: Any, county_z: Any) -> dict[str, tuple[Array, Array]]:
        """Return per scenario the state five-year bill minus today total and
        today's level per row, as the run's outcome_draws state rows."""
        u = np.asarray(uniforms, dtype=np.float64)
        z = np.asarray(county_z, dtype=np.float64)
        if u.ndim != 2 or u.shape[1] != hazard_draws.D_MAX:
            raise ValueError(f"the uniform matrix needs {hazard_draws.D_MAX} columns")
        if z.shape != (u.shape[0], len(self.h.fips)):
            raise ValueError("county z needs one column per county and row")
        diff: dict[str, list[Array]] = {s: [] for s in self.scenarios}
        today: dict[str, list[Array]] = {s: [] for s in self.scenarios}
        for lo in range(0, u.shape[0], self.block):
            got = self._block(u[lo : lo + self.block], z[lo : lo + self.block])
            for s, (d, t) in got.items():
                diff[s].append(d)
                today[s].append(t)
        return {s: (np.concatenate(diff[s]), np.concatenate(today[s])) for s in diff}

    def _block(self, u: Array, z: Array) -> dict[str, tuple[Array, Array]]:
        h, hz = self.h, self.h.hz
        first = hz.params[h.fips[0]]
        hd = hazard_draws.build(
            h.s, counties=h.fips, seed=h.manifest.seed,
            e_ppf=hazard_run.e_ppf_of(hz.prior), beta=hz.beta,
            e_to_beta=None if hz.beta is not None else first.e_to_beta,
            shock_sd=first.shock_sd, shares=first.shares, r_dev=hz.r_ranges,
            uniforms=u, county_z=z,
        )  # fmt: skip
        alpha = np.broadcast_to(self.alpha, (u.shape[0], *self.alpha.shape))
        draws = hazard_draws.with_alpha(hd.u, alpha)
        sim = hazard_run.simulate(
            hz.found, draws, h.ceilings, h.methods, regrouped=hz.regrouped,
            new_plat=h.plat,
        )  # fmt: skip
        metric = cast(Metric, h.manifest.outcome_metric)
        per = aggregate.outcome_draws(sim, h.flags, metric, "")
        return {
            s: (per.diff[(s, "")], per.today[(s, "")])
            for s in self.scenarios
            if (s, "") in per.diff
        }


def model_of(run: Path, data: Path | None = None) -> Model:
    """Return the model of a published 2.x run folder; refuse a run whose fitted
    alpha varies by draw or whose beta is not the registered point."""
    h = runs.load_hazard_run(run, data)
    if h.hz.beta is None:
        raise ValueError(
            "refused: the run reads the e to beta map (a planted sweep run), not the "
            "registered point beta; the Sobol job runs at the registered beta only"
        )
    alpha = np.stack([h.hz.params[c].alpha for c in h.fips], axis=1)
    return Model(h, draw_free_alpha(alpha))
