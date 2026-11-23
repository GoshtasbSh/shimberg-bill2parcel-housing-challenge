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

import dataclasses
import hashlib
import logging
import time
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Literal, cast

import numpy as np
import pydantic
from scipy.special import ndtri  # type: ignore[import-untyped]
from scipy.stats import t as student_t  # type: ignore[import-untyped]

from b2p import aggregate, analyses, hazard_draws, hazard_run, rqmc, runs
from b2p.manifests import load_run_manifest
from b2p.rules import parse_yaml
from b2p.runnames import Metric
from b2p.treehash import package_tree_hash

log = logging.getLogger(__name__)

Array = np.ndarray
ADDENDUM = (
    Path(__file__).resolve().parents[2] / "validation" / "sensitivity-addendum.yaml"
)
ANALYSIS = "sobol_saltelli_jansen"
SCHEMA = "sensitivity.v1"
LAST_DIMS = (
    hazard_draws.ADU_RATE_COLUMN
)  # dims columns 0..27 are in use (protocol dims)
_EDGE = 1e-15  # as b2p.hazard_draws: uniforms kept inside (0, 1) for the quantile
BETA0_LABEL = (
    "at the registered beta 0, cost and finance inputs do not enter the start rate; "
    "sensitivity at beta > 0 needs a refit per point and is not computed"
)  # the team lead's words (decision Q3, 2026-11-22)
BY_CONSTRUCTION_LABEL = (
    "at beta 0 the option's cost and finance inputs do not enter the outcome, so "
    "their indices are 0 by construction"
)  # the team lead's words (G1-G4 proof accepted, 2026-11-22); BETA0_LABEL stays
SHARES_LABEL = "variance shares at the registered beta 0; parameter uncertainty only"
DIAGNOSTIC_LABEL = "diagnostic only, never the gate (A2-M13: no new statistic)"
CI_LABEL = "interval: index +/- t(R - 1, 0.975) x replicate SE (D-4.7)"
PLANTED_LABEL = "planted fitted file: illustrative, never real"
NOT_CONVERGED = (
    "not converged: an index moved or its interval is wide (addendum limits)"
)
ZERO_VARIANCE = (
    "not computed: zero variance in a replicate (the output is constant there, so "
    "its variance has no shares)"
)
ROUNDING = (
    "not computed: the effect is 0 within rounding in every point (b2p.rqmc."
    "sign_tol of today's level, as the run's own results), so it has no shares"
)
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


# ---- the addendum (WP-C) ----------------------------------------------------------


class _Strict(pydantic.BaseModel):
    model_config = pydantic.ConfigDict(extra="forbid", frozen=True)


class Group(_Strict):
    """One registered input group (D-1.25: dependent inputs form one group)."""

    id: str = pydantic.Field(min_length=1)
    name: str = pydantic.Field(min_length=1)
    inputs: list[str] = pydantic.Field(min_length=1)
    columns: list[int] = pydantic.Field(min_length=1)
    county_z: bool = False
    note: str | None = None


class LeftOut(_Strict):
    """A dims column left out of the design, with its reason."""

    column: int
    input: str = pydantic.Field(min_length=1)
    reason: str = pydantic.Field(min_length=1)


class Convergence(_Strict):
    prefixes: list[int] = pydantic.Field(min_length=2)
    max_change: float = pydantic.Field(gt=0)
    max_half_width: float = pydantic.Field(gt=0)


class Addendum(_Strict):
    """validation/sensitivity-addendum.yaml (lead decisions Q2 to Q7, 2026-11-22)."""

    version: Literal[1]
    analysis: str
    seed: int = pydantic.Field(ge=0)
    replicates: int
    points: int
    convergence: Convergence
    outputs: dict[Literal["effect", "meaningful"], str]
    groups: list[Group] = pydantic.Field(min_length=1)
    left_out: list[LeftOut]


def _check(a: Addendum) -> None:
    reg = analyses.REGISTRY[ANALYSIS]
    if a.analysis != f"{reg.id}@{reg.version}":
        raise ValueError(
            f"refused: analysis {a.analysis} is not the registered "
            f"{reg.id}@{reg.version}"
        )
    if a.replicates < 2:
        raise ValueError("refused: replicate SEs need at least 2 replicates")
    if a.points < 4 or a.points & (a.points - 1):
        raise ValueError(f"refused: points must be 2^k with k >= 2, got {a.points}")
    pre = a.convergence.prefixes
    if any(b <= x for x, b in zip(pre, pre[1:], strict=False)) or pre[0] < 2:
        raise ValueError(f"refused: convergence prefixes must be rising: {pre}")
    if pre[-1] != a.points:
        raise ValueError("refused: the last prefix must be the design's points")
    ids = [g.id for g in a.groups]
    if len(set(ids)) != len(ids):
        raise ValueError(f"refused: group ids must be unique: {ids}")
    if sum(g.county_z for g in a.groups) != 1:
        raise ValueError("refused: the county z must be in exactly one group")
    left = {x.column for x in a.left_out}
    if left != set(LEFT_OUT):
        raise ValueError(
            f"refused: the left out columns {sorted(left)} are not the ones that "
            f"never reach the headline {sorted(LEFT_OUT)}"
        )
    seen: dict[int, str] = {}
    for g in a.groups:
        for c in g.columns:
            if not 0 <= c <= LAST_DIMS:
                raise ValueError(f"refused: {g.id} column {c} is not a dims column "
                                 f"0..{LAST_DIMS}")  # fmt: skip
            if c in left:
                raise ValueError(f"refused: {g.id} column {c} is left out")
            if c in seen:
                raise ValueError(
                    f"refused: column {c} is in more than one group ({seen[c]}, {g.id})"
                )
            seen[c] = g.id
    missing = sorted(set(range(LAST_DIMS + 1)) - set(seen) - left)
    if missing:
        raise ValueError(f"refused: dims columns in no group and not left out: "
                         f"{missing}")  # fmt: skip


def load_addendum(path: Path = ADDENDUM) -> tuple[Addendum, str]:
    """Return the checked addendum and the sha256 of the bytes it was parsed from."""
    body = Path(path).read_bytes()
    raw = parse_yaml(body.decode("utf-8"), Path(path).name)
    try:
        a = Addendum.model_validate(raw)
    except pydantic.ValidationError as exc:
        raise ValueError(f"refused: {Path(path).name}: {exc}") from exc
    _check(a)
    return a, hashlib.sha256(body).hexdigest()


# ---- the design map ---------------------------------------------------------------


@dataclass(frozen=True)
class DesignMap:
    """The Saltelli design columns: each is one dims column (dims[j]) or one
    county's z (county[j]); groups holds each group's design columns."""

    d: int
    groups: tuple[tuple[int, ...], ...]
    dims: tuple[int | None, ...]
    county: tuple[int | None, ...]


def design_map(a: Addendum, counties: int) -> DesignMap:
    """Return the design columns, group by group: its dims columns, then (for the
    county z group) one column per county in the run's county order."""
    dims: list[int | None] = []
    county: list[int | None] = []
    groups = []
    for g in a.groups:
        start = len(dims)
        for c in g.columns:
            dims.append(c)
            county.append(None)
        if g.county_z:
            for k in range(counties):
                dims.append(None)
                county.append(k)
        groups.append(tuple(range(start, len(dims))))
    return DesignMap(len(dims), tuple(groups), tuple(dims), tuple(county))


def normal_quantile(u: Any) -> Array:
    """The standard normal quantile of uniforms, kept inside (0, 1)."""
    return np.asarray(ndtri(np.clip(u, _EDGE, 1.0 - _EDGE)), dtype=np.float64)


def expand(points: Any, dm: DesignMap, counties: int) -> tuple[Array, Array]:
    """Return the uniforms (rows, 64) and county z (rows, counties) of design
    points: design columns where the map says, every other dims column at its
    median 0.5 (it does not reach the headline, or is not in use)."""
    p = np.asarray(points, dtype=np.float64)
    u = np.full((p.shape[0], hazard_draws.D_MAX), 0.5)
    z = np.zeros((p.shape[0], counties))
    for j, (col, k) in enumerate(zip(dm.dims, dm.county, strict=True)):
        if col is not None:
            u[:, col] = p[:, j]
        elif k is not None:
            z[:, k] = normal_quantile(p[:, j])
    return u, z


# ---- indices, intervals and convergence (WP-D) ------------------------------------


def T_QUANTILE(r: int) -> float:  # noqa: N802 (the t quantile, named as in D-4.7)
    """t(R - 1, 0.975), the interval multiplier of R replicates."""
    return float(student_t.ppf(0.975, r - 1))


def indices(
    design: analyses.SaltelliDesign, f: Mapping[tuple[Any, ...], Array]
) -> list[dict[str, Any]]:
    """Return per group the first-order and total-order index, replicate SE and
    t(R - 1) interval (b2p.analyses.sobol_saltelli_jansen)."""
    res = analyses.sobol_saltelli_jansen(design, f)
    tq = T_QUANTILE(design.r)
    out = []
    for g in range(len(design.groups)):
        s, se = float(res.first[g]), float(res.first_se[g])
        t, te = float(res.total[g]), float(res.total_se[g])
        out.append({
            "group": g, "first": s, "first_se": se,
            "first_ci": [s - tq * se, s + tq * se],
            "total": t, "total_se": te, "total_ci": [t - tq * te, t + tq * te],
        })  # fmt: skip
    return out


def _prefix(
    design: analyses.SaltelliDesign, f: Mapping[tuple[Any, ...], Array], n: int
) -> tuple[analyses.SaltelliDesign, dict[tuple[Any, ...], Array]]:
    """The design's first n points of every replicate (Sobol prefixes are the same
    points at any larger n, b2p.draws.sobol_uniforms) and their outputs."""
    r, full = design.r, design.n
    cut = {k: np.asarray(v).reshape(r, full)[:, :n].reshape(-1) for k, v in f.items()}
    return dataclasses.replace(design, n=n), cut


def convergence(
    design: analyses.SaltelliDesign, f: Mapping[tuple[Any, ...], Array],
    prefixes: Sequence[int], max_change: float, max_half_width: float,
) -> dict[str, Any]:  # fmt: skip
    """Return the indices at each nested prefix, the largest S or T change between
    the last two prefixes, the largest interval half-width at the full design, and
    whether both are within the addendum's limits (else the NOT_CONVERGED stamp). A
    prefix whose output has zero variance in a replicate is None (not converged)."""
    by: dict[str, list[dict[str, Any]] | None] = {}
    for n in prefixes:
        try:
            by[str(n)] = indices(*_prefix(design, f, n))
        except ValueError:
            by[str(n)] = None
    last, before = by[str(prefixes[-1])], by[str(prefixes[-2])]
    change = width = None
    if last is not None and before is not None:
        change = max(
            max(abs(a["first"] - b["first"]), abs(a["total"] - b["total"]))
            for a, b in zip(last, before, strict=True)
        )
    if last is not None:
        width = max(
            max(r["first_ci"][1] - r["first"], r["total_ci"][1] - r["total"])
            for r in last
        )
    ok = (
        change is not None and width is not None
        and change <= max_change and width <= max_half_width
    )  # fmt: skip
    return {
        "prefixes": list(prefixes), "by_prefix": by, "max_change": change,
        "max_half_width": width, "converged": bool(ok),
        "stamp": None if ok else NOT_CONVERGED,
    }  # fmt: skip


def analyse(
    design: analyses.SaltelliDesign, f: Mapping[tuple[Any, ...], Array],
    prefixes: Sequence[int], max_change: float, max_half_width: float,
    tol: float = 0.0,
) -> dict[str, Any]:  # fmt: skip
    """Return one output's mean and variance (A and B pooled), its indices and the
    convergence check, or not_computed: ROUNDING when every point is within tol of
    0 (the run's own zero rule, bench finding 2026-11-22), ZERO_VARIANCE for an
    output constant in a replicate; never a crash."""
    ab = np.concatenate([np.asarray(f[("A",)]), np.asarray(f[("B",)])])
    base = {"mean": float(ab.mean()), "variance": float(ab.var())}
    every = np.concatenate([np.asarray(v) for v in f.values()])
    if tol > 0 and float(np.abs(every).max()) <= tol:
        return {**base, "indices": None, "convergence": None, "not_computed": ROUNDING}
    try:
        rows = indices(design, f)
    except ValueError as exc:
        if "zero variance" not in str(exc):
            raise
        return {**base, "indices": None, "convergence": None,
                "not_computed": ZERO_VARIANCE}  # fmt: skip
    c = convergence(design, f, prefixes, max_change, max_half_width)
    return {**base, "indices": rows, "convergence": c, "not_computed": None}


# ---- the record (WP-D, schema sensitivity.v1) -------------------------------------


class SensitivityIndex(_Strict):
    """One group's first-order (Saltelli) and total-order (Jansen) index, replicate
    SE and t(R - 1) interval."""

    group: str
    name: str
    first: float
    first_se: float
    first_ci: tuple[float, float]
    total: float
    total_se: float
    total_ci: tuple[float, float]


class SensitivityConvergence(_Strict):
    """The nested-prefix check (addendum limits are estimates, design choice)."""

    prefixes: list[int]
    by_prefix: dict[str, list[SensitivityIndex] | None]
    max_change: float | None
    max_half_width: float | None
    converged: bool
    stamp: str | None


class SensitivityOutput(_Strict):
    """One scenario's output: effect (per-draw state five-year bill minus today) or
    meaningful (1 when the effect is more than T); its mean and variance over the
    A and B points, the indices, or why none were computed."""

    scenario: str
    output: Literal["effect", "meaningful"]
    mean: float | None
    variance: float | None
    indices: list[SensitivityIndex] | None
    convergence: SensitivityConvergence | None
    not_computed: str | None


class SensitivityRecord(_Strict):
    """The sensitivity job's own record of one run (lead decision Q7: the run
    manifest lists it only when the job ran for that run); Figure-ready."""

    schema_version: Literal["sensitivity.v1"]
    analysis: str
    run_id: str
    run_hash: str
    addendum_sha256: str
    beta: float
    seed: int
    replicates: int
    points: int
    model_runs: int
    groups: list[Group]
    left_out: list[LeftOut]
    labels: list[str]
    outputs: list[SensitivityOutput]
    code_id: str
    wall_s: float


# ---- the job (WP-B) ---------------------------------------------------------------


def outputs_of(
    model: Model, a: Addendum, share: float | None
) -> dict[tuple[str, str], dict[str, Any]]:
    """Evaluate the model on the addendum's Saltelli design (all matrices in one
    pass) and return per (scenario, output) its analyse result. share is the
    meaningful-effect share of today (None: P(effect > T) is not computed)."""
    k = len(model.h.fips)
    dm = design_map(a, k)
    design = analyses.saltelli_design(dm.d, a.points, a.replicates, dm.groups, a.seed)
    pts = design.points()
    keys = list(pts)
    u, z = expand(np.vstack([pts[key] for key in keys]), dm, k)
    got = model.outcome(u, z)
    rows = a.points * a.replicates
    pre = a.convergence.prefixes
    lim = (a.convergence.max_change, a.convergence.max_half_width)
    out: dict[tuple[str, str], dict[str, Any]] = {}
    for s, (diff, today) in got.items():
        f = {key: diff[i * rows : (i + 1) * rows] for i, key in enumerate(keys)}
        # the run's zero rule: within rqmc.sign_tol of the largest |today|
        tol = float(rqmc.sign_tol(float(np.abs(today).max()) if today.size else 0.0))
        out[(s, "effect")] = analyse(design, f, pre, *lim, tol=tol)
        if share is None:
            out[(s, "meaningful")] = {
                "mean": None, "variance": None, "indices": None,
                "convergence": None,
                "not_computed": "not computed: thresholds.meaningful_effect NOT FOUND "
                "in validation/protocol.yaml (D-3.16)",
            }  # fmt: skip
            continue
        hit = (diff > share * today).astype(np.float64)  # the state: no min homes
        g = {key: hit[i * rows : (i + 1) * rows] for i, key in enumerate(keys)}
        out[(s, "meaningful")] = analyse(design, g, pre, *lim)
    return out


def _index_rows(rows: list[dict[str, Any]] | None, a: Addendum) -> Any:
    if rows is None:
        return None
    return [
        {**r, "group": a.groups[r["group"]].id, "name": a.groups[r["group"]].name}
        for r in rows
    ]


def record_path(run: Path) -> Path:
    """The record path of a run folder: <runs>/analyses/<run_hash>/<id>@<version>
    .json (b2p.analyses cache key); refused for a run with no run_hash."""
    m = load_run_manifest(run / "manifest.json")
    if m.run_hash is None:
        raise ValueError("refused: the run has no run_hash to key its record")
    key = analyses.cache_key(m.run_hash, ANALYSIS)
    return run.parent / "analyses" / key[0] / f"{key[1]}.json"


def read_record(run: Path) -> SensitivityRecord | None:
    """The run's sensitivity record, or None while the job has not written one."""
    path = record_path(run)
    if not path.is_file():
        return None
    return SensitivityRecord.model_validate_json(path.read_bytes())


def run_sensitivity(
    run: Path, data: Path | None = None, addendum: Path = ADDENDUM
) -> Path:
    """Run the Sobol job of a published 2.x run and return its record's path,
    <runs>/analyses/<run_hash>/sobol_saltelli_jansen@<version>.json (b2p.analyses
    cache by run_hash and id@version). A record made with the same addendum is
    returned as it is; one made with another addendum is refused (a changed
    addendum needs a new analysis version)."""
    started = time.perf_counter()
    m = load_run_manifest(run / "manifest.json")
    if not runs.is_2x_run(run):
        raise ValueError("refused: the Sobol job reads a 2.x run's fitted hazard")
    if m.run_hash is None:
        raise ValueError("refused: the run has no run_hash to key its record")
    a, sha = load_addendum(addendum)
    key = analyses.cache_key(m.run_hash, ANALYSIS)
    root = run.parent
    have = analyses.cached(root, key)
    path = record_path(run)
    if have is not None:
        if have.get("addendum_sha256") != sha:
            raise ValueError(
                f"refused: {path} was made with another addendum "
                f"({have.get('addendum_sha256')}); a changed addendum needs a new "
                f"{ANALYSIS} version"
            )
        runs.add_analysis(run, ANALYSIS)  # a record made before the list was kept
        return path
    model = model_of(run, data)
    beta = model.h.hz.beta
    if beta is None:  # model_of refuses it; kept for the type
        raise ValueError("refused: the run has no registered point beta")
    meaningful, _ = hazard_run.meaningful_of(*runs.FITTED_PROTOCOL)
    got = outputs_of(model, a, None if meaningful is None else meaningful[0])
    planted = any(bool(getattr(f, "planted", False)) for f in model.h.loaded.values())
    labels = [SHARES_LABEL, BETA0_LABEL, BY_CONSTRUCTION_LABEL, CI_LABEL]
    labels += [DIAGNOSTIC_LABEL]
    labels += [PLANTED_LABEL] if planted else []
    outputs = [
        {
            "scenario": s, "output": o, "mean": r["mean"], "variance": r["variance"],
            "indices": _index_rows(r["indices"], a),
            "convergence": None if r["convergence"] is None else {
                **r["convergence"],
                "by_prefix": {
                    n: _index_rows(v, a)
                    for n, v in r["convergence"]["by_prefix"].items()
                },
            },
            "not_computed": r["not_computed"],
        }
        for (s, o), r in sorted(got.items())
    ]  # fmt: skip
    record = SensitivityRecord.model_validate({
        "schema_version": SCHEMA, "analysis": key[1], "run_id": m.run_id,
        "run_hash": m.run_hash, "addendum_sha256": sha,
        "beta": beta, "seed": a.seed, "replicates": a.replicates,
        "points": a.points,
        "model_runs": a.points * a.replicates * (2 + len(a.groups)),
        "groups": [g.model_dump() for g in a.groups],
        "left_out": [x.model_dump() for x in a.left_out],
        "labels": labels, "outputs": outputs, "code_id": package_tree_hash(),
        "wall_s": round(time.perf_counter() - started, 3),
    })  # fmt: skip
    out = analyses.store(root, key, record.model_dump(mode="json"))
    runs.add_analysis(run, ANALYSIS)  # F7: the run lists the analysis it computed
    log.info("sensitivity of %s written to %s", m.run_id, out)
    return out
