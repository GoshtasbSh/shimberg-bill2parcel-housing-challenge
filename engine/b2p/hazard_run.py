"""This module is the 2.x run path (D-4.10, D-1.1): the run's atoms regrouped to one row
per county, scenario and side, the expected five-year permitted units from the hazard
evaluator with the demand ceiling on the five-year sum, and the fitted parameters of
each county read per draw (D-1.3) into the hazard draws.

Session V21 made it (WP1, B7c). A 1.x set keeps the break-even and take-up path of
b2p.simulate, so old runs reproduce by their version. Under the hazard the outcome is
the five-year total of BPS permitted units (D-1.1); completions and stock have no
lag model under the hazard and are refused (STATUS "V21 W1 answers"), so their arrays
are NaN and never read. The five-year ceiling is 5 x the county's ceiling units per
year (D-1.14 applies the ceiling to the five-year sum), an `estimate` reading.
"""

from __future__ import annotations

import dataclasses
import math
import threading
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Literal

import numpy as np
from scipy.special import expit, logit, ndtri  # type: ignore[import-untyped]

from b2p import fit, hazard, hazard_draws, protocol, states
from b2p import methods as registry
from b2p.assumptions import AssumptionSet
from b2p.atoms import AtomSet, county_fips
from b2p.hazard import CLASSES, Atoms, Draws
from b2p.histograms import TODAY
from b2p.manifests import BuilderFloor
from b2p.methods import Resolved
from b2p.rules import parse_yaml
from b2p.simulate import Group, Simulated

PERIOD_YEARS = 5  # D-1.1: the outcome is the five-year total
NOT_DEFINED = "not defined under the hazard (D-1.1); 1.x path only"
JENSEN = "alpha at one beta (Jensen gap, D-1.3)"
TORNADO_LABEL = "sensitivity bars come from the group Sobol job (V26)"
# D-1.41 (lead decision "ADU alpha", 2026-11-16): alpha_ADU is calibrated per draw to
# the annual ADU rate per eligible lot pre-registered as protocol.yaml adu_rate. Until
# it is registered a real run fits no ADU and publishes no ADU number.
ADU_NOT_FITTED = "ADU alpha not fitted: 0 ADUs (adu_rate NOT FOUND)"
# V21 3b (team lead "e0 denominator and beta"): a planted protocol without a beta
# rule keeps the fitted file's e to beta map, labelled.
BETA_FROM_E_MAP = "planted beta: the e to beta map of the fitted file, never real"
# V21 3b (V20 schema): the rate is registered but its lot count is not yet.
ADU_NO_N = "ADU alpha not fitted: 0 ADUs (adu_rate n_lots NOT FOUND)"
# D-1.42 (lead decision "V21 ADU and new-plat answers"): the fitted file's
# new_plat_units_per_year, the fit-year mean BPS x (1 - s_exist) per class, held at
# that level; the five-year output adds 5 x it to both sides, shown as its own line.
NEW_PLAT_LABEL = (
    "new subdivisions and plats, not on existing parcels (D-1.42), estimate"
)
NEW_PLAT_PLANTED = "planted new-plat line: 0 per class, never real"
# Lead decision "V21 ADU and new-plat answers" (a): a county with no ADU-eligible lot
# today takes the pooled region (RPC), else state, alpha_ADU.
ADU_FROM_REGION = (
    "ADU alpha from region (no eligible lots today, D-1.3 zero-history rule)"
)
ADU_FROM_STATE = (
    "ADU alpha from state (no eligible lots today in the county or its region, D-1.3 "
    "zero-history rule)"
)
# A planted run without adu_rate draws this range so the ADU path runs end to end;
# the numbers are planted, chosen for the tests, and never real.
PLANTED_ADU_RATE: dict[str, Any] = {"kind": "uniform", "low": 0.002, "high": 0.02}
_EDGE = 1e-15  # uniforms kept inside (0, 1) for the quantile functions
_Z90 = 1.2815515655446004  # the standard normal 90th percentile


Pooled = Literal["region", "state"]


def pooled_of(labels: Sequence[str]) -> dict[str, Pooled]:
    """FIPS -> "region" or "state" for each county whose ADU alpha fit_alpha_adu
    pooled (its labels "<fips>: <ADU_FROM_REGION or ADU_FROM_STATE>"); the run's
    manifest records it as adu_pooled (V25 checker A4)."""
    kinds: dict[str, Pooled] = {ADU_FROM_REGION: "region", ADU_FROM_STATE: "state"}
    out: dict[str, Pooled] = {}
    for line in labels:
        fips, _, label = line.partition(": ")
        if label in kinds:
            out[fips] = kinds[label]
    return dict(sorted(out.items()))


Array = Any


def _take(a: Atoms, idx: Array, **over: Any) -> Atoms:
    """The atoms at idx; over replaces fields in the same step (row, n_rows)."""
    adu = a.adu
    if adu is not None:
        adu = hazard.Adu(*(np.asarray(x)[idx] for x in adu))
    fields: dict[str, Any] = {"row": a.row[idx], "county": a.county[idx]}
    if a.rdev is not None:
        fields["rdev"] = a.rdev.take(idx)
    fields.update(over)
    return dataclasses.replace(
        a, **fields, parcels=a.parcels[idx],
        millage=a.millage[idx], fin=a.fin[idx], carry=a.carry[idx], cap=a.cap[idx],
        units=a.units[idx], cls=a.cls[idx], group=a.group[idx],
        for_sale=a.for_sale[idx], valid=a.valid[idx], adu=adu,
    )  # fmt: skip


def take(a: Atoms, idx: Array, **over: Any) -> Atoms:
    """The atoms at idx, over replacing fields (V23: b2p.places regroups by place)."""
    return _take(a, idx, **over)


def five_year_limit(
    groups: Sequence[Group],
    annual: Mapping[str, float],
    run: Resolved,
    plat: Array | None = None,
) -> Array | None:
    """Return each group's five-year ceiling on its parcel part (D-1.14), None when
    the run has no demand ceiling: 5 x the county's ceiling units per year, less the
    group's five-year new-plat units plat (groups,) and never below 0 (lead decision
    "Ceiling covers new plats"). Raise ValueError when a county has no ceiling.
    V23: one definition for simulate and the place rollup (b2p.places)."""
    if run.demand_ceiling is registry.none:
        return None
    lacking = sorted({g.county_fips for g in groups} - set(annual))
    if lacking:
        raise ValueError(
            "the demand ceiling method needs ceiling_units_per_year for: "
            f"{', '.join(lacking)}"
        )
    limit = np.array(
        [PERIOD_YEARS * float(annual[g.county_fips]) for g in groups],
        dtype=np.float64,
    )
    if plat is not None:
        limit = np.maximum(limit - np.asarray(plat, dtype=np.float64), 0.0)
    return limit


def regroup(found: AtomSet) -> tuple[Atoms, list[Group]]:
    """Return the atoms with one row per (county, scenario, side) group, groups
    sorted, atoms stably sorted by group, and the groups. V23: atoms of rows that
    differ only in the transit class (an atom-table key evaluate never reads) and
    have the same numbers merge, so the transit key costs evaluate nothing."""
    a, groups, _ = _regrouped(found)
    return a, groups


def cell_keys(found: AtomSet) -> tuple[list[Any], Array]:
    """Return the geo-cell rows of found without the transit class (V23: the sub
    rows of hazard.evaluate, in found's row order) and each found row's cell."""
    index: dict[Any, int] = {}
    cid = [index.setdefault(dataclasses.replace(r, transit=0), len(index))
           for r in found.rows]  # fmt: skip
    return list(index), np.array(cid, dtype=np.int64)


def cell_rows(found: AtomSet) -> Array:
    """Return each regrouped atom's cell (cell_keys), in the atom order of
    regroup(found): the sub rows of hazard.evaluate (V23). A cell's atoms stay one
    contiguous run (regroup sorts stably by group; rows differ in transit last)."""
    return _regrouped(found)[2]


# V23 (performance): regroup and cell_rows of one atom set share one computation;
# the cache holds the last atom set only (the object itself, so its id is never
# reused while cached)
_LAST: list[tuple[AtomSet, tuple[Atoms, list[Group], Array]]] = []
_LAST_LOCK = threading.Lock()


def _regrouped(found: AtomSet) -> tuple[Atoms, list[Group], Array]:
    with _LAST_LOCK:
        if _LAST and _LAST[0][0] is found:
            return _LAST[0][1]
    out = _regroup_now(found)
    with _LAST_LOCK:
        _LAST[:] = [(found, out)]
    return out


def _regroup_now(found: AtomSet) -> tuple[Atoms, list[Group], Array]:
    keys = [(r.county_fips, r.scenario, r.side) for r in found.rows]
    order_keys = sorted(set(keys))
    index = {k: i for i, k in enumerate(order_keys)}
    of_row = np.array([index[k] for k in keys], dtype=np.int64)
    row = np.asarray(found.atoms.row, dtype=np.int64)
    g = of_row[row] if row.size else np.zeros(0, np.int64)
    order = np.argsort(g, kind="stable")
    cells, cid_row = cell_keys(found)
    if row.size:
        # Lead walk 2026-11-23: a compiled rule set can list a cell's transit rows
        # apart (cell A, cell B, cell A), which split the cell's atoms and failed
        # hazard.check_sub. Inside each group, atoms go in the order their cell first
        # appears, stably: the identity when every cell is already one run, so every
        # run that worked before keeps its atom order and bytes.
        pair = g[order] * max(len(cells), 1) + cid_row[row[order]]
        _, first, inv = np.unique(pair, return_index=True, return_inverse=True)
        order = order[np.argsort(first[inv], kind="stable")]
    a = _take(found.atoms, order, row=g[order], n_rows=len(order_keys))
    cid = cid_row[row[order]] if row.size else np.zeros(0, np.int64)
    if len(cells) < len(found.rows):  # some rows differ only in transit: merge
        a, keep = hazard.group_atoms_keep(a, cid[:, None])
        cid = cid[keep]
    groups = [Group(c, s, side) for c, s, side in order_keys]  # type: ignore[arg-type]
    return a, groups, cid


def merge(parts: Sequence[AtomSet], fips_order: Sequence[str]) -> AtomSet:
    """Return the chunk atom sets as one, rows appended in chunk order and each
    atom's county index read against fips_order (the draws' county axis)."""
    if not parts:
        raise ValueError("no atom set to merge")
    where = {f: i for i, f in enumerate(fips_order)}
    taus = {float(p.atoms.tau) for p in parts}
    if len(taus) != 1:
        raise ValueError(f"chunks with different loan taxes tau: {sorted(taus)}")
    if len({p.atoms.adu is None for p in parts}) != 1:
        raise ValueError("chunks disagree on the ADU option")
    rows: list[Any] = []
    pieces: list[Atoms] = []
    lots: dict[tuple[str, str], int] = {}
    missing: dict[tuple[str, str], int] = {}
    for p in parts:
        local = county_fips(p)
        unknown = sorted(set(local.values()) - set(where))
        if unknown:
            raise ValueError(f"atoms of counties outside the run: {unknown}")
        lut = np.zeros(max(local, default=-1) + 1, dtype=np.int64)
        for i, f in local.items():
            lut[i] = where[f]
        county = np.asarray(p.atoms.county, dtype=np.int64)
        pieces.append(
            dataclasses.replace(
                p.atoms, row=np.asarray(p.atoms.row, np.int64) + len(rows),
                n_rows=len(rows) + p.atoms.n_rows,
                county=lut[county] if county.size else county,
            )
        )  # fmt: skip
        rows += list(p.rows)
        for k, v in p.lots.items():
            lots[k] = lots.get(k, 0) + v
        for k, v in p.missing.items():
            missing[k] = missing.get(k, 0) + v

    def cat(name: str) -> Array:
        return np.concatenate([np.asarray(getattr(a, name)) for a in pieces])

    adu = None
    if pieces[0].adu is not None:
        adu = hazard.Adu(
            *(np.concatenate([np.asarray(a.adu[j]) for a in pieces])  # type: ignore[index]
              for j in range(len(pieces[0].adu)))
        )  # fmt: skip
    rdev = _merged_rdev(pieces)
    # V23: the atom table's split cost terms, kept only when every chunk has them
    have = all(p.split is not None and p.adu_split is not None for p in parts)
    split = np.concatenate([p.split for p in parts]) if have else None
    adu_split = np.concatenate([p.adu_split for p in parts]) if have else None
    atoms = Atoms(
        row=cat("row"), n_rows=len(rows), county=cat("county"),
        parcels=cat("parcels"), millage=cat("millage"), fin=cat("fin"),
        carry=cat("carry"), cap=cat("cap"), units=cat("units"), cls=cat("cls"),
        group=cat("group"), for_sale=cat("for_sale"), valid=cat("valid"),
        tau=pieces[0].tau, adu=adu, rdev=rdev,
    )  # fmt: skip
    return AtomSet(
        atoms=atoms, rows=rows, lots=lots, missing=missing, split=split,
        adu_split=adu_split,
    )  # fmt: skip


def _merged_rdev(pieces: Sequence[Atoms]) -> hazard.RDevTerms | None:
    """The chunks' r_dev terms appended (V21 WP2); chunks without them get no
    dependent slot. The per-slot constants must agree."""
    have = [p.rdev for p in pieces if p.rdev is not None]
    if not have:
        return None
    first = have[0]
    for r in have[1:]:
        if not (
            np.array_equal(r.cps, first.cps)
            and np.array_equal(r.rcls, first.rcls)
            and r.adu_cps == first.adu_cps
            and r.adu_rcls == first.adu_rcls
        ):
            raise ValueError("chunks disagree on the r_dev constants")
    parts = []
    for p in pieces:
        if p.rdev is not None:
            parts.append(p.rdev)
            continue
        n, k = np.asarray(p.valid).shape
        z2, z1 = np.zeros((n, k)), np.zeros(n)
        parts.append(first._replace(
            base=z2, fees=z2, review=z2, dep=np.zeros((n, k), bool), adu_base=z1,
            adu_fees=z1, adu_review=z1, adu_dep=np.zeros(n, bool),
            adu_units=None if first.adu_units is None else np.ones(n),
        ))  # fmt: skip

    def cat(name: str) -> Array:
        return np.concatenate([np.asarray(getattr(r, name)) for r in parts])

    return first._replace(
        base=cat("base"), fees=cat("fees"), review=cat("review"), dep=cat("dep"),
        adu_base=cat("adu_base"), adu_fees=cat("adu_fees"),
        adu_review=cat("adu_review"), adu_dep=cat("adu_dep"),
        adu_units=None if first.adu_units is None else cat("adu_units"),
    )  # fmt: skip


def simulate(
    found: AtomSet, u: Draws, annual: Mapping[str, float], run: Resolved,
    regrouped: tuple[Atoms, list[Group]] | None = None,
    new_plat: Mapping[str, Sequence[float]] | None = None,
    cells: bool = False,
    overrides: hazard.Overrides | None = None,
) -> Simulated:  # fmt: skip
    """Return the expected five-year permitted units per group and draw, shape
    (groups, draws, 1) with period_years 5, and the expected five-year ADUs per
    group and draw (adu, D-1.41), never part of permits. annual is each county's
    ceiling units per year; the ceiling method caps the five-year sum at 5 x that
    (D-1.14). regrouped is regroup(found) when the caller has it. new_plat maps a
    county to its new-plat units per year per class (D-1.42): 5 x that is added to
    every group of the county, today and bill alike (so its bill minus today is 0),
    and kept as Simulated.new_plat (groups, classes); the ceiling covers the total,
    so the parcel part is capped at max(0, ceiling - 5 x new_plat) (lead decision
    "Ceiling covers new plats"), Simulated.cap_binds (groups, draws) says where
    the cap bound and Simulated.uncapped (groups, draws) holds the units before it,
    new plats included (team lead decision 2026-11-22). cells (V23) also returns
    each geo-cell row of found per draw, before the ceiling (Simulated.cell_units,
    cell_adu), from the same evaluate pass; the group outputs are byte-identical
    either way. overrides (V25, the slider levers) reach hazard.evaluate; None is
    the run itself. Raise
    ValueError when the ceiling method runs and a county has no ceiling."""
    atoms, groups = regroup(found) if regrouped is None else regrouped
    limit, plat, over = _limits(groups, annual, run, new_plat)
    sub = cell_rows(found) if cells else None
    ev = hazard.evaluate(
        atoms, u, overrides, ceiling=limit, methods=run, sub=sub,
        n_sub=len(cell_keys(found)[0]) if cells else 0,
    )  # fmt: skip
    return _simulated(ev, groups, limit, plat, over)


def _limits(
    groups: Sequence[Group], annual: Mapping[str, float], run: Resolved,
    new_plat: Mapping[str, Sequence[float]] | None,
) -> tuple[Array | None, Array | None, Array | None]:  # fmt: skip
    """The five-year parcel ceiling per group (None: no ceiling method), the
    new-plat units per group and class and where they alone exceed the ceiling."""
    limit = five_year_limit(groups, annual, run)
    plat = None
    over = None
    if new_plat is not None:
        plat = np.array(
            [
                [PERIOD_YEARS * float(x) for x in new_plat[g.county_fips]]
                for g in groups
            ],
            dtype=np.float64,
        ).reshape(len(groups), len(CLASSES))
        if limit is not None:
            # lead decision "Ceiling covers new plats" (D-1.14 caps the total): the
            # parcel part gets what the new plats leave, never below 0; annual is
            # already floored at observed permits (b2p.ceiling, V20-check)
            over = plat.sum(axis=1) > limit
            limit = np.maximum(limit - plat.sum(axis=1), 0.0)
    return limit, plat, over


def _simulated(
    ev: hazard.Evaluated, groups: list[Group], limit: Array | None,
    plat: Array | None, over: Array | None,
) -> Simulated:  # fmt: skip
    total = np.ascontiguousarray(ev.units.sum(axis=1))
    binds = (
        np.zeros(total.shape, dtype=bool)
        if limit is None
        else np.asarray(ev.uncapped > limit[:, None])
    )
    if over is not None and over.any():
        # the new plats alone exceed the ceiling: it binds in every draw, also
        # where the uncapped parcel part is exactly 0 (lead, WP2 check)
        binds = binds | over[:, None]
    uncapped = ev.uncapped  # evaluate's own sum before the cap: no extra pass
    if plat is not None:
        total += plat.sum(axis=1)[:, None]
        uncapped = uncapped + plat.sum(axis=1)[:, None]
    n = total.shape[1]
    nan = np.full((len(groups), n, 1), np.nan)
    return Simulated(
        groups=groups,
        permits=total[:, :, None],
        completions=nan,
        stock=nan.copy(),
        feasible_units=np.full((len(groups), n), np.nan),
        feasible_parcels=np.full((len(groups), n), np.nan),
        period_years=PERIOD_YEARS,
        adu=np.ascontiguousarray(ev.adu, dtype=np.float64),
        new_plat=plat,
        cap_binds=binds,
        plat_over_ceiling=over,
        cell_units=ev.sub_units,
        cell_adu=ev.sub_adu,
        uncapped=np.ascontiguousarray(uncapped, dtype=np.float64),
    )


def simulate_variants(
    found: AtomSet, u: Draws, annual: Mapping[str, float], run: Resolved,
    variants: Sequence[tuple[Array, Array]],
    regrouped: tuple[Atoms, list[Group]] | None = None,
    new_plat: Mapping[str, Sequence[float]] | None = None,
) -> list[Simulated]:  # fmt: skip
    """simulate for each (alpha, beta) variant of u in one dense pass
    (hazard.evaluate_variants: g priced once; V21 3b, the beta sweep job). Each
    variant's permits are those of a dense simulate of it (within 1e-12 of a
    settled one); ADUs are not computed (zeros)."""
    atoms, groups = regroup(found) if regrouped is None else regrouped
    limit, plat, over = _limits(groups, annual, run, new_plat)
    evs = hazard.evaluate_variants(atoms, u, variants, ceiling=limit, methods=run)
    return [_simulated(ev, groups, limit, plat, over) for ev in evs]


# --- the ADU class (D-1.41; lead decision "ADU alpha", 2026-11-16) ----------------


def adu_rate_of(
    path: Any, sha_path: Any, *, planted: bool
) -> tuple[dict[str, Any] | None, list[str]]:
    """Return the annual ADU rate per eligible lot pre-registered in the registered
    protocol.yaml, read through V20's b2p.protocol.adu_rate (per_year counts over the
    registered lot count n_lots): {kind uniform, low, point, high} per lot and its
    label. An edited protocol or a bad section is refused (ValueError naming
    adu_rate). Without adu_rate, or while n_lots is NOT FOUND, a real run gets None
    and fits no ADU (ADU_NOT_FITTED, ADU_NO_N); a planted run gets the planted range,
    labelled."""
    protocol.check(path, sha_path)
    data: Any = parse_yaml(Path(path).read_text(encoding="utf-8"), Path(path).name)
    raw = (data or {}).get("adu_rate")
    lot: dict[str, float] | None = None
    label = ""
    if raw is not None and raw != "NOT FOUND":
        a = protocol.adu_rate(Path(path), Path(sha_path))
        lot, label = a.per_lot, a.label
    if lot is None:
        if not planted:
            return None, [ADU_NOT_FITTED if raw in (None, "NOT FOUND") else ADU_NO_N]
        lo, hi = PLANTED_ADU_RATE["low"], PLANTED_ADU_RATE["high"]
        return dict(PLANTED_ADU_RATE), [
            f"planted ADU rate: uniform {lo} to {hi} per eligible lot and year, "
            "never real"
        ]
    prior = {"kind": "uniform", "low": lot["low"], "point": lot["point"],
             "high": lot["high"], "label": label}  # fmt: skip
    return prior, [f"ADU rate: {label}"]


def fit_notes(params: Mapping[str, Params], counties: Sequence[str]) -> list[str]:
    """One note per county and class whose fitted alpha is unfit (NaN) or a zero
    target (-inf) in some draws, which add 0 units there (lead, V20-fit's real file:
    the 3-4 units class is unfit in 1,023 of 1,024 draws)."""
    out: list[str] = []
    for c in counties:
        a = np.asarray(params[c].alpha, dtype=np.float64)
        n = a.shape[0]
        for k, cls in enumerate(CLASSES):
            bad = int((~np.isfinite(a[:, k])).sum())
            if bad:
                out.append(
                    f"{c} {cls}: no fit-year starts, adds 0 units in {bad:,} of "
                    f"{n:,} draws"
                )
    return out


def beta_of(
    path: Any, sha_path: Any, *, planted: bool
) -> tuple[float | None, list[str]]:
    """Return each draw's beta from the registered beta rule (b2p.protocol.beta_rule:
    the point, 0, with the note "beta not identified by the study elasticity;
    sensitivity shown") and its label. A real run without the rule is refused; a
    planted run without it gets None (the fitted file's e to beta map), labelled."""
    protocol.check(path, sha_path)
    data: Any = parse_yaml(Path(path).read_text(encoding="utf-8"), Path(path).name)
    if (data or {}).get("beta_rule") is None:
        if not planted:
            raise ValueError(
                "refused: validation/protocol.yaml has no beta_rule (the registered "
                "point beta, team lead 'e0 denominator and beta'); no real number"
            )
        return None, [BETA_FROM_E_MAP]
    rule = protocol.beta_rule(Path(path), Path(sha_path))
    return rule.point, [rule.note]


def no_floor_note(path: Any, option_rule: str) -> str:
    """The run.log note of a 2.x run whose protocol measures no e0 for its option rule
    (V30 G3): no floor label can be decided, and the note says why."""
    return (
        f"no builder-floor label: {Path(path).name} beta_floor has no measured e0 for "
        f"{option_rule}"
    )


def floor_of(
    path: Any, sha_path: Any, option_rule: str, e_high: float
) -> tuple[BuilderFloor | None, str | None]:
    """The builder-response floor of a 2.x run (lead F1, 2026-11-22, D-1.39 (d)): the
    option rule's registered mechanical response e0 (protocol.yaml beta_floor) against
    e_high, the top of the fitted file's e range. Above it every study value is below
    the floor: return the floor with its label (b2p.fit.floor_label) and None. With e0
    at or below e_high (lead decision, strict: e0 equal to the study high is not
    below) return (None, None); with no measured e0, (None, the note saying why). An
    edited protocol is refused."""
    protocol.check(path, sha_path)
    data: Any = parse_yaml(Path(path).read_text(encoding="utf-8"), Path(path).name)
    row = ((data or {}).get("beta_floor") or {}).get(option_rule) or {}
    e0 = row.get("e0") if isinstance(row, Mapping) else None
    if not isinstance(e0, (int, float)) or isinstance(e0, bool):
        return None, no_floor_note(path, option_rule)
    if not float(e0) > e_high:
        return None, None
    floor = BuilderFloor(
        option_rule=option_rule, e0=float(e0), e_high=float(e_high),
        label=fit.floor_label(float(e_high), float(e0)),
    )  # fmt: skip
    return floor, None


def meaningful_of(
    path: Any, sha_path: Any
) -> tuple[tuple[float, float] | None, list[str]]:
    """The D-3.16 meaningful-effect threshold (share of today's five-year total per
    draw, minimum homes for a county) from the registered protocol.yaml
    (thresholds.meaningful_effect), or None and a label when it is not there."""
    protocol.check(path, sha_path)
    data: Any = parse_yaml(Path(path).read_text(encoding="utf-8"), Path(path).name)
    item = ((data or {}).get("thresholds") or {}).get("meaningful_effect")
    value = item.get("value") if isinstance(item, Mapping) else None
    if not isinstance(value, Mapping):
        return None, [
            "p_meaningful not computed: thresholds.meaningful_effect NOT FOUND in "
            "validation/protocol.yaml (D-3.16)"
        ]
    share = float(value["share_of_today_5yr_total_per_draw"])
    least = float(value["min_homes_county_or_district"])
    if not (share >= 0.0 and least >= 0.0):
        raise ValueError("refused: thresholds.meaningful_effect must be >= 0")
    return (share, least), []


def adu_rate_draws(uniforms: Array, prior: Mapping[str, Any]) -> Array:
    """The annual ADU rate per draw: the prior's quantile function at the dims
    column ADU_RATE_COLUMN (27) of the run's uniforms."""
    col = np.asarray(uniforms, dtype=np.float64)[:, hazard_draws.ADU_RATE_COLUMN]
    return np.asarray(e_ppf_of(prior)(col), dtype=np.float64)


def _adu_distinct(atoms: Atoms, idx: Array, w_all: Array) -> tuple[Array, Array]:
    """The first of each set of atoms in idx with the same g_ADU inputs (county,
    millage, the ADU's fin, carry and cap, and its r_dev terms) and their summed
    parcels: such atoms have the same g_ADU in every draw, so the root reads each
    once (V21 WP2, performance)."""
    d = atoms.adu
    assert d is not None  # noqa: S101
    cols = [
        np.asarray(atoms.county, np.float64)[idx, None],
        np.asarray(atoms.millage, np.float64)[idx, None],
        np.asarray(d.fin, np.float64)[idx],
        np.asarray(d.carry, np.float64)[idx, None],
        np.asarray(d.cap, np.float64)[idx, None],
    ]
    rd = atoms.rdev
    if rd is not None:
        cols += [
            np.asarray(x, np.float64)[idx, None]
            for x in (rd.adu_dep, rd.adu_base, rd.adu_fees, rd.adu_review)
        ]
        if rd.adu_units is not None:
            cols.append(np.asarray(rd.adu_units, np.float64)[idx, None])
    key = np.ascontiguousarray(np.concatenate(cols, axis=1) + 0.0)
    _, first, inverse = np.unique(key, axis=0, return_index=True, return_inverse=True)
    order = np.argsort(first, kind="stable")  # first appearance order
    rank = np.empty_like(order)
    rank[order] = np.arange(order.size)
    w = np.bincount(rank[inverse.reshape(-1)], weights=w_all[idx], minlength=order.size)
    return idx[first[order]], w


def fit_alpha_adu(
    atoms: Atoms, groups: Sequence[Group], u: Draws, rate: Array,
    overrides: hazard.Overrides | None = None, *,
    regions: Mapping[str, str] | None = None,
    county_order: Sequence[str] | None = None,
) -> tuple[Array, list[str]]:  # fmt: skip
    """Solve alpha_ADU (n, counties) per draw and county so the mean annual ADU
    hazard over today's eligible lots (the lots with an ADU option on the today
    side, weighted by parcels) equals the drawn rate: sum w sigmoid(alpha + beta
    g_ADU) = rate x sum w, with g_ADU as evaluate computes it, by the safeguarded
    Newton root of the alpha fit (b2p.fit.newton_root) on an exact bracket (every z
    lies within max |beta g| of alpha). Only today's lots calibrate, never a bill's,
    and the county's alpha applies to the lots a bill newly makes eligible. A county
    with no eligible lot today takes the alpha pooled over its region's (RPC) eligible
    lots, else over the state's, labelled (lead decision "V21 ADU and new-plat
    answers" (a), D-1.3 zero-history rule); with none anywhere it gets -inf. A zero
    rate gives -inf. regions maps FIPS to RPC (default: the active state pack);
    county_order names u's county axis (default: read from the atoms). Raise
    ValueError for a rate outside [0, 1) or a root that does not converge."""
    rate = np.asarray(rate, dtype=np.float64)
    n, counties = u.n, np.asarray(u.alpha).shape[1]
    if rate.shape != (n,) or not np.isfinite(rate).all() or (rate < 0).any() or (
        rate >= 1
    ).any():  # fmt: skip
        raise ValueError("refused: the ADU rate must be one value in [0, 1) per draw")
    out = np.full((n, counties), -np.inf)
    county = np.asarray(atoms.county, dtype=np.int64)
    row = np.asarray(atoms.row, dtype=np.int64)
    names = _county_names(county, row, groups, counties, county_order)
    if atoms.adu is None:
        return out, []
    today = np.array(
        [g.scenario == TODAY and g.side == TODAY for g in groups], dtype=bool
    )
    w_all = np.asarray(atoms.parcels, dtype=np.float64)
    ok = today[row] & np.asarray(atoms.adu.valid, bool) & (w_all > 0)
    idx = np.flatnonzero(ok)
    w_c = np.bincount(county[idx], weights=w_all[idx], minlength=counties)
    has = [c for c in range(counties) if w_c[c] > 0]
    if not has:
        return out, [
            f"{names[c]}: no ADU-eligible lot today; ADU alpha -inf (0 ADUs)"
            for c in range(counties)
        ]
    idx, w = _adu_distinct(atoms, idx, w_all)
    g = hazard.adu_margins(_take(atoms, idx), u, overrides)
    bg = np.ascontiguousarray(np.asarray(u.beta, dtype=np.float64)[:, None] * g)
    cs = county[idx]
    # the pools: each county with lots; then a region or the state for the others
    pools: list[Array] = [np.flatnonzero(cs == c) for c in has]
    of: dict[int, int] = {c: i for i, c in enumerate(has)}
    labels: list[str] = []
    missing = [c for c in range(counties) if w_c[c] == 0]
    if missing:
        reg = dict(states.active().county_region if regions is None else regions)
        pooled: dict[str, int] = {}
        for c in missing:
            region = reg.get(names[c])
            peers = [
                k for k in has if region is not None and reg.get(names[k]) == region
            ]
            key, label = (
                (f"rpc:{region}", ADU_FROM_REGION)
                if peers
                else ("state", ADU_FROM_STATE)
            )
            if key not in pooled:
                pooled[key] = len(pools)
                pools.append(np.flatnonzero(np.isin(cs, peers or has)))
            of[c] = pooled[key]
            labels.append(f"{names[c]}: {label}")
    alpha = _adu_root(bg, w, pools, rate)
    for c, i in of.items():
        out[:, c] = alpha[:, i]
    return out, labels


def _county_names(
    county: Array, row: Array, groups: Sequence[Group], counties: int,
    order: Sequence[str] | None,
) -> list[str]:  # fmt: skip
    if order is not None:
        if len(order) != counties:
            raise ValueError(
                f"county_order names {len(order)} counties, u has {counties}"
            )
        return [str(x) for x in order]
    names = [str(c) for c in range(counties)]
    seen: set[int] = set()
    for c, r in zip(county.tolist(), row.tolist(), strict=True):
        if c not in seen:
            seen.add(c)
            names[c] = groups[r].county_fips
    return names


def _adu_root(bg: Array, w: Array, pools: Sequence[Array], rate: Array) -> Array:
    """alpha (n, pools) with sum over the pool's atoms of w sigmoid(alpha + bg) =
    rate x sum w; -inf at a zero rate. One BLAS product per pool and iteration (V21
    WP2, performance)."""
    from b2p.fit import newton_root  # fit imports the hazard stack; keep it lazy

    n = rate.size
    cols = [(np.ascontiguousarray(bg[:, on]), w[on]) for on in pools]
    wt = np.array([x.sum() for _, x in cols])
    t = rate[:, None] * wt[None, :]
    live = np.broadcast_to((rate > 0)[:, None], t.shape).copy()
    with np.errstate(divide="ignore"):
        mid = np.where(rate > 0, logit(np.where(rate > 0, rate, 0.5)), 0.0)
    reach = np.array([np.abs(b).max(axis=1) for b, _ in cols]).T + 1.0  # (n, pools)
    lo = mid[:, None] - reach
    hi = mid[:, None] + reach
    a0 = np.broadcast_to(mid[:, None], t.shape).copy()

    def evaluate(a: Array) -> tuple[Array, Array]:
        fs = np.zeros(t.shape)
        ds = np.zeros(t.shape)
        for j, (b, wc) in enumerate(cols):
            p = expit(b + a[:, j, None])
            fs[:, j] = p @ wc
            p *= 1.0 - p
            ds[:, j] = p @ wc
        return fs, ds

    a, done, _ = newton_root(evaluate, t, live, lo, hi, a0)
    if (live & ~done).any():
        raise ValueError("refused: the ADU alpha root did not converge")
    assert a.shape == (n, len(pools))  # noqa: S101
    return np.where(live, a, -np.inf)


# --- fitted parameters --------------------------------------------------------


@dataclass(frozen=True)
class Params:
    """One county's hazard inputs: alpha (n, C) per draw, the e to beta map, the
    pooled shock sd (D-1.23), the shock variance shares (state, rpc, county) and the
    labels the run must print."""

    alpha: Array
    e_to_beta: list[tuple[float, float]]
    shock_sd: float
    shares: tuple[float, float, float]
    labels: list[str]
    planted: bool
    # D-1.42: new-plat units per year per class (CLASSES order)
    new_plat: tuple[float, ...] = (0.0,) * len(CLASSES)
    # V21 3b (team lead "e0 denominator and beta"): (beta, alpha (n, C)) per sweep
    # beta, rising, from the fitted file's alpha_draws_by_beta; None without it.
    alpha_by_beta: tuple[tuple[float, Array], ...] | None = None


# V21 3b: a planted run without alpha_draws_by_beta sweeps these betas with its own
# alpha. The cap mirrors V20's computed beta_cap = 10 / sd(g) (0.082005, re-measured on
# the FGIO 2026-11-18 parcels, V20 to V21 2026-11-22; was 0.080924); the real betas are
# the keys of the fitted file.
PLANTED_SWEEP_CAP = 0.082005
SWEEP_NOTE = (
    "sweep betas other than the headline's: one dense pass, within 1e-12 of a "
    "settled pass (V18 bound); the headline beta's rows are the run's own bytes"
)
PLANTED_SWEEP_POINTS = 5  # beta_rule.sweep_points when a protocol has no rule
SWEEP_PLANTED = (
    "planted beta sweep: the run's alpha at evenly spaced betas on [0, 0.082005] "
    "(alpha not refitted), never real"
)


def _alpha_by_beta(
    fips: str, f: Any, n: int
) -> tuple[tuple[tuple[float, Array], ...] | None, list[str]]:
    """The fitted file's alpha_draws_by_beta (V20's field: repr(beta) -> fips -> n
    rows x C, the same seed and points as alpha_draws), rising by beta, and its
    label; None without the field."""
    raw = getattr(f, "alpha_draws_by_beta", None)
    if raw is None:
        return None, []
    out: list[tuple[float, Array]] = []
    for key, by_fips in dict(raw).items():
        try:
            b = float(key)
        except (TypeError, ValueError):
            b = float("nan")
        if not (np.isfinite(b) and b >= 0.0):
            raise ValueError(
                f"refused: {fips} alpha_draws_by_beta key {key!r} is not a finite "
                "beta >= 0"
            )
        if fips not in by_fips:
            raise ValueError(f"refused: {fips} alpha_draws_by_beta[{key}] lacks {fips}")
        a = np.asarray(by_fips[fips], dtype=np.float64)
        if a.shape != (n, len(CLASSES)):
            raise ValueError(
                f"refused: {fips} alpha_draws_by_beta[{key}] has shape {a.shape}, the "
                f"run needs {n} draws x {len(CLASSES)} classes"
            )
        out.append((b, a))
    out.sort(key=lambda x: x[0])
    label = str(getattr(f, "beta_sweep_label", "") or "")
    return tuple(out), [label] if label else []


# The column of a schema 4 file's alpha_smooth_by_beta that holds the pooled 2-4 alpha
# (b2p.fit_write.smooth_target writes the pooled target there; its 3-4 units column is
# -inf). Read by name, never by the order of option_class_rule (lead, 2026-11-22).
SMOOTH_POOLED_COLUMN = "2-units"


def _smooth_alpha(
    fips: str, f: Any, n: int, alpha: Array,
    by_beta: tuple[tuple[float, Array], ...] | None, planted: bool,
) -> tuple[Array, tuple[tuple[float, Array], ...] | None, list[str]]:  # fmt: skip
    """The smooth best-hazard alpha (V20-fit schema 4, protocol option_class_rule
    2.0.0): alpha_smooth_by_beta, beta -> fips -> n x C in CLASSES order, solved
    jointly so the smooth class units equal the BPS targets. The headline reads the
    point beta, the sweep each beta. Every BPS class whose hazard class is the
    pooled 2-4 class reads the file's pooled column (the first such class, 2-units);
    the file's 3-4 units column (-inf) is never read. A planted file without the
    field keeps its alpha; a real file without it is refused."""
    raw = getattr(f, "alpha_smooth_by_beta", None)
    name = "alpha_smooth_by_beta"
    if raw is None:
        if planted:
            return alpha, by_beta, []
        raise ValueError(
            f"refused: {fips} lacks {name} (the smooth_max@2.0.0 alpha, V20-fit "
            "schema 4)"
        )
    rows: dict[float, Array] = {}
    for key, by_fips in dict(raw).items():
        try:
            b = float(key)
        except (TypeError, ValueError):
            b = float("nan")
        if not (np.isfinite(b) and b >= 0.0):
            raise ValueError(f"refused: {fips} {name} key {key!r} is not a beta >= 0")
        if not isinstance(by_fips, Mapping) or fips not in by_fips:
            raise ValueError(f"refused: {fips} {name}[{key}] lacks {fips}")
        a = np.asarray(by_fips[fips], dtype=np.float64)
        if a.shape != (n, len(CLASSES)):
            raise ValueError(
                f"refused: {fips} {name}[{key}] has shape {a.shape}, the run needs "
                f"{n} draws x {len(CLASSES)} classes"
            )
        rows[b] = a
    want = sorted(rows)
    if by_beta is not None and want != [b for b, _ in by_beta]:
        raise ValueError(f"refused: {fips} {name} must hold the betas of the sweep")
    point = protocol.beta_rule().point
    if point not in rows:
        raise ValueError(f"refused: {fips} {name} lacks the point beta {point}")
    rule = protocol.option_class_rule()
    pooled = [CLASSES.index(k) for k, v in rule.items() if v == protocol.POOLED_2_4]
    src = CLASSES.index(SMOOTH_POOLED_COLUMN)
    if pooled and src not in pooled:
        raise ValueError(
            f"refused: the file's pooled column {SMOOTH_POOLED_COLUMN!r} is not a "
            "pooled class of option_class_rule"
        )

    def filled(a: Array) -> Array:
        out = np.array(a, dtype=np.float64)
        if pooled:
            out[:, pooled] = out[:, [src]]
        return out

    swept = tuple((b, filled(rows[b])) for b in want)
    label = str(getattr(f, "smooth_label", "") or "")
    return filled(rows[point]), swept, [label] if label else []


def _pool_2_4(
    fips: str, f: Any, n: int, alpha: Array,
    by_beta: tuple[tuple[float, Array], ...] | None,
) -> tuple[Array, tuple[tuple[float, Array], ...] | None, list[str]]:  # fmt: skip
    """Apply the registered option class rule (protocol option_class_rule, lead
    decision 2026-11-19, the team lead may override): every BPS class whose hazard
    class is the pooled 2-4 unit class (2-units, 3-4 units) reads the fitted file's
    alpha_pooled_2_4_by_beta (V20-fit schema 3), at the registered point beta for
    the headline and at each sweep beta for the sweep. The option rule is unchanged
    (D-1.1: the max-g option's class picks the alpha), and the units still go to the
    pick's own BPS class. A file without the field (planted) keeps its classes."""
    raw = getattr(f, "alpha_pooled_2_4_by_beta", None)
    if raw is None:
        return alpha, by_beta, []
    name = "alpha_pooled_2_4_by_beta"
    if by_beta is None:
        raise ValueError(f"refused: {fips} {name} needs alpha_draws_by_beta")
    pooled: dict[float, Array] = {}
    for key, by_fips in dict(raw).items():
        try:
            b = float(key)
        except (TypeError, ValueError):
            b = float("nan")
        if not (np.isfinite(b) and b >= 0.0):
            raise ValueError(f"refused: {fips} {name} key {key!r} is not a beta >= 0")
        if not isinstance(by_fips, Mapping) or fips not in by_fips:
            raise ValueError(f"refused: {fips} {name}[{key}] lacks {fips}")
        v = np.asarray(by_fips[fips], dtype=np.float64)
        if v.shape != (n,):
            raise ValueError(
                f"refused: {fips} {name}[{key}] has shape {v.shape}, the run needs "
                f"{n} draws"
            )
        pooled[b] = v
    if sorted(pooled) != [b for b, _ in by_beta]:
        raise ValueError(
            f"refused: {fips} {name} must hold the betas of alpha_draws_by_beta"
        )
    point = protocol.beta_rule().point
    if point not in pooled:
        raise ValueError(f"refused: {fips} {name} lacks the point beta {point}")
    cols = [
        CLASSES.index(k)
        for k, v in protocol.option_class_rule().items()
        if v == protocol.POOLED_2_4
    ]

    def with_pooled(a: Array, v: Array) -> Array:
        out = np.array(a, dtype=np.float64)
        out[:, cols] = v[:, None]
        return out

    swept = tuple((b, with_pooled(a, pooled[b])) for b, a in by_beta)
    label = str(getattr(f, "pooled_2_4_label", "") or "")
    return with_pooled(alpha, pooled[point]), swept, [label] if label else []


def sweep_inputs(
    params: Mapping[str, Params], counties: Sequence[str], *, points: int
) -> tuple[list[tuple[float, Array]], list[str]]:
    """Return the beta sweep as (beta, alpha (n, counties, C)) rising, and its
    labels: the fitted files' betas (the same in every county, exactly points of
    them, beta_rule.sweep_points); a planted run without them sweeps points betas
    on [0, PLANTED_SWEEP_CAP] with its own alpha, labelled; a real one is refused."""
    have = [params[c].alpha_by_beta for c in counties]
    if all(h is not None for h in have):
        betas = [b for b, _ in have[0] or ()]
        for c, h in zip(counties, have, strict=True):
            if [b for b, _ in h or ()] != betas:
                raise ValueError(
                    f"refused: {c} and {counties[0]} sweep other betas "
                    "(alpha_draws_by_beta)"
                )
        if len(betas) != points:
            raise ValueError(
                f"refused: the fitted files sweep {len(betas)} betas; beta_rule "
                f"sweep_points is {points}"
            )
        rows = [
            (
                b,
                np.stack(
                    [dict(params[c].alpha_by_beta or ())[b] for c in counties], axis=1
                ),
            )  # fmt: skip
            for b in betas
        ]
        return rows, []
    if not all(params[c].planted for c in counties):
        raise ValueError(
            "refused: a real fitted file has no alpha_draws_by_beta (alpha refitted "
            "per draw at each sweep beta, V20's writer); no sweep, no real headline"
        )
    if points < 2:
        raise ValueError(f"beta_rule sweep_points must be >= 2: {points}")
    alpha = np.stack([params[c].alpha for c in counties], axis=1)
    grid = np.linspace(0.0, PLANTED_SWEEP_CAP, points)
    return [(float(b), alpha) for b in grid], [SWEEP_PLANTED]


def beta_sweep(
    found: AtomSet, u: Draws, annual: Mapping[str, float], run: Resolved,
    inputs: Sequence[tuple[float, Array]], headline: Simulated, *, beta: float,
    regrouped: tuple[Atoms, list[Group]] | None = None,
    new_plat: Mapping[str, Sequence[float]] | None = None,
) -> list[tuple[float, Simulated]]:  # fmt: skip
    """Return (beta, Simulated) per sweep beta: the run's draws with every draw at
    that beta and its alpha (NaN read as -inf, as hazard_draws.with_alpha does), all
    in one dense simulate_variants pass. The headline's own beta with the headline's
    alpha reuses the headline simulation, never runs it again (its bytes)."""
    reuse: list[bool] = []
    todo: list[tuple[Array, Array]] = []
    for b, alpha in inputs:
        a = np.where(np.isnan(alpha), -np.inf, alpha)
        same = b == beta and np.array_equal(a, np.asarray(u.alpha))
        reuse.append(bool(same))
        if not same:
            todo.append((a, np.full(u.n, float(b))))
    sims = iter(
        simulate_variants(
            found, u, annual, run, todo, regrouped=regrouped, new_plat=new_plat
        )  # fmt: skip
        if todo
        else []
    )
    out: list[tuple[float, Simulated]] = []
    for (b, _), same in zip(inputs, reuse, strict=True):
        sim = headline if same else dataclasses.replace(
            next(sims), replicate=headline.replicate
        )  # fmt: skip
        out.append((b, sim))
    return out


def e_ppf_of(prior: Mapping[str, Any]) -> Callable[[Array], Array]:
    """Return the quantile function of the e prior: uniform (low, high), normal
    (mean, sd) or lognormal_bounds (p10, p90)."""
    kind = prior.get("kind")
    if kind == "uniform":
        lo, hi = float(prior["low"]), float(prior["high"])
        return lambda u: lo + np.clip(np.asarray(u, np.float64), 0.0, 1.0) * (hi - lo)
    if kind == "normal":
        mu, sd = float(prior["mean"]), float(prior["sd"])
        return lambda u: mu + sd * ndtri(np.clip(np.asarray(u), _EDGE, 1 - _EDGE))
    if kind == "lognormal_bounds":
        a, b = np.log(float(prior["p10"])), np.log(float(prior["p90"]))
        mu, sigma = (a + b) / 2.0, (b - a) / (2.0 * _Z90)
        return lambda u: np.exp(
            mu + sigma * ndtri(np.clip(np.asarray(u), _EDGE, 1 - _EDGE))
        )
    raise ValueError(
        f"e_prior kind must be uniform, normal or lognormal_bounds, got {kind!r}"
    )


def e_prior_of(
    path: Any, sha_path: Any, *, planted: bool, e_range: tuple[float, float]
) -> tuple[dict[str, Any], list[str]]:
    """Return the e prior pre-registered in the registered protocol.yaml (D-1.4(c),
    STATUS "V21 W1-5 answers") and its label. An edited protocol is refused; so is a
    real run when the protocol holds no e_prior. A planted run without one gets a
    uniform prior over e_range, labelled."""
    protocol.check(path, sha_path)
    data: Any = parse_yaml(Path(path).read_text(encoding="utf-8"), Path(path).name)
    prior = (data or {}).get("e_prior")
    if prior is None or prior == "NOT FOUND":
        if not planted:
            raise ValueError(
                "refused: validation/protocol.yaml has no e_prior or it is NOT FOUND "
                "(the e prior is pre-registered before the sealed read, D-1.4(c)); "
                "no real number is computed without it"
            )
        lo, hi = float(e_range[0]), float(e_range[1])
        return (
            {"kind": "uniform", "low": lo, "high": hi},
            ["planted e prior: uniform over the map's e range"],
        )
    if not isinstance(prior, Mapping):
        raise ValueError(
            f"refused: validation/protocol.yaml e_prior is {prior!r}; it must be a "
            "mapping {kind, params, source, label}, or NOT FOUND (then no real run)"
        )
    prior = dict(prior)
    e_ppf_of(prior)  # refuse an unknown kind here, not at the run
    label = prior.get("label")
    return prior, [f"e prior: {label}"] if label else []


def _pooled_sd(fips: str, value: Any, planted: bool) -> tuple[float, list[str]]:
    """One pooled shock sd (D-1.23 shares the shock across classes; STATUS "Shock
    sd pooled"). A per-class mapping or list (the earlier file schema) is read only
    when its finite values are all equal; a None in it is refused, and the NaN
    classes it drops are named in a label (V21 WP2, checker on WP1 FIX item 4)."""
    labels: list[str] = []
    if isinstance(value, Mapping | list | tuple):
        names = (
            [str(k) for k in value]
            if isinstance(value, Mapping)
            else [str(i) for i in range(len(value))]
        )
        values = list(value.values()) if isinstance(value, Mapping) else list(value)
        empty = [n for n, v in zip(names, values, strict=True) if v is None]
        if empty:
            raise ValueError(
                f"refused: {fips} shock_sd per class holds None for {empty}; give "
                "one pooled shock sd (D-1.23, STATUS 'Shock sd pooled')"
            )
        nums = [float(v) for v in values]
        finite = {v for v in nums if np.isfinite(v)}
        if len(finite) > 1:
            raise ValueError(
                f"refused: {fips} shock_sd differs by class {values}; the shock "
                "sd is one pooled value (D-1.23)"
            )
        dropped = [n for n, v in zip(names, nums, strict=True) if math.isnan(v)]
        if dropped and finite:
            labels.append(
                f"{fips} shock_sd: NaN classes dropped from the pooled value: {dropped}"
            )
        value = finite.pop() if finite else float("nan")
    sd = float(value)
    if np.isfinite(sd) and sd >= 0.0:
        return sd, labels
    if not planted:
        raise ValueError(f"refused: {fips} shock_sd must be finite and >= 0: {sd}")
    return 0.0, ["planted shock sd: 0"]


def params_of(
    f: Any, *, n: int, seed: int, points: int, option_rule: str | None = None
) -> Params:
    """Return the hazard inputs of a fitted file (b2p.fitted.Fitted) for a run of n
    draws, seed and points per replicate. A real file must hold alpha per draw
    (alpha_draws, fitted on the same seed and points), a finite shock sd >= 0 per
    class and the shock shares; a planted file may lack alpha_draws and the shares,
    and the stand-ins are labelled."""
    fips = str(f.county_fips)
    planted = bool(getattr(f, "planted", False))
    labels = list(getattr(f, "labels", []))
    sd, more = _pooled_sd(fips, f.shock_sd, planted)
    labels += more
    rows = getattr(f, "alpha_draws", None)
    if rows is None:
        if not planted:
            raise ValueError(
                f"refused: {fips} lacks alpha_draws (alpha per draw, D-1.3)"
            )
        one = [float(f.alpha[fips][c]) for c in CLASSES]
        alpha = np.tile(np.array(one, np.float64), (n, 1))
        labels.append(JENSEN)
    else:
        if int(getattr(f, "draws_seed", -1)) != seed:
            raise ValueError(
                f"refused: {fips} alpha_draws fitted at seed "
                f"{getattr(f, 'draws_seed', None)}, the run's seed is {seed}"
            )
        if int(getattr(f, "draws_points", -1)) != points:
            raise ValueError(
                f"refused: {fips} alpha_draws fitted at "
                f"{getattr(f, 'draws_points', None)} points per replicate, the run "
                f"draws {points}"
            )
        alpha = np.asarray(rows[fips], dtype=np.float64)
        if alpha.shape != (n, len(CLASSES)):
            raise ValueError(
                f"refused: {fips} alpha_draws has shape {alpha.shape}, the run needs "
                f"{n} draws x {len(CLASSES)} classes"
            )
    shares = getattr(f, "shock_shares", None)
    if shares is None:
        if not planted:
            raise ValueError(f"refused: {fips} lacks shock_shares (D-1.23)")
        shares = (1.0, 0.0, 0.0)
        labels.append("planted shock shares: all state")
    else:
        label = getattr(f, "shock_shares_label", None)
        if label:
            labels.append(str(label))
    new_plat, more = _new_plat_of(fips, f, planted)
    labels += more
    by_beta, more = _alpha_by_beta(fips, f, n)
    labels += more
    alpha, by_beta, more = _pool_2_4(fips, f, n, alpha, by_beta)
    labels += more
    # V21: the run's option rule picks the alpha (A2-M6: alpha per method id); the
    # registry default is smooth_max@2.0.0, which reads the schema 4 smooth alpha
    rule = option_rule or registry.default_methods()["option_rule"]
    if rule.split("@")[0] == "smooth_max":
        alpha, by_beta, more = _smooth_alpha(fips, f, n, alpha, by_beta, planted)
        labels += more
    return Params(
        alpha_by_beta=by_beta,
        alpha=alpha,
        e_to_beta=[(float(e), float(b)) for e, b in f.e_to_beta],
        shock_sd=sd,
        shares=tuple(float(x) for x in shares),  # type: ignore[arg-type]
        labels=labels,
        planted=planted,
        new_plat=new_plat,
    )


def _new_plat_of(
    fips: str, f: Any, planted: bool
) -> tuple[tuple[float, ...], list[str]]:
    """The fitted file's new_plat_units_per_year (D-1.42), one float >= 0 per class
    in CLASSES order, and its label; a real file without it is refused, a planted one
    gets 0 per class, labelled."""
    value = getattr(f, "new_plat_units_per_year", None)
    if value is None:
        if not planted:
            raise ValueError(
                f"refused: {fips} fitted file has no new_plat_units_per_year (the "
                "D-1.42 new-plat line, fit-year BPS x (1 - s_exist) per class)"
            )
        return (0.0,) * len(CLASSES), [NEW_PLAT_PLANTED]
    try:
        line = tuple(float(x) for x in value)
    except (TypeError, ValueError):
        line = ()
    if len(line) != len(CLASSES) or not all(np.isfinite(x) and x >= 0 for x in line):
        raise ValueError(
            f"refused: {fips} new_plat_units_per_year must be {len(CLASSES)} finite "
            f"values >= 0 in the order {list(CLASSES)}, got {value!r}"
        )
    label = getattr(f, "new_plat_label", None) or NEW_PLAT_LABEL
    return line, [str(label)]


def planted_run(params: Mapping[str, Params]) -> bool:
    """True when every county's file is planted, False when none is; a mix of
    planted and real files is refused (a planted stand-in never enters a real run)."""
    kinds = {p.planted for p in params.values()}
    if len(kinds) != 1:
        raise ValueError(
            "refused: the run mixes planted and real fitted-parameter files "
            f"({', '.join(sorted(c for c, p in params.items() if p.planted))} planted)"
        )
    return kinds.pop()


def draws_for(
    s: AssumptionSet,
    counties: Sequence[str],
    params: Mapping[str, Params],
    e_prior: Mapping[str, Any],
    *,
    seed: int,
    points: int,
    r_dev: tuple[Sequence[float], Sequence[float]] | None = None,
    beta: float | None = None,
) -> hazard_draws.HazardDraws:
    """Return the hazard draws of the run's counties (the atoms' county axis) with
    each county's alpha per draw. The e to beta map, the shock sd and the shares are
    one per run (beta is one per draw, D-1.4): differing files are refused. beta
    (V21 3b, beta_of) is the registered point every draw reads; None reads the e
    to beta map (planted runs only)."""
    first = params[counties[0]]
    for c in counties:
        p = params[c]
        if (p.e_to_beta, p.shares, p.shock_sd) != (
            first.e_to_beta, first.shares, first.shock_sd,
        ):  # fmt: skip
            raise ValueError(
                f"refused: {c} and {counties[0]} disagree on the e to beta map, the "
                "shock sd or the shares (one per run)"
            )
    hd = hazard_draws.build(
        s, counties=list(counties), seed=seed, e_ppf=e_ppf_of(e_prior),
        e_to_beta=None if beta is not None else first.e_to_beta, beta=beta,
        shock_sd=first.shock_sd, shares=first.shares,
        points=points, r_dev=r_dev,
    )  # fmt: skip
    alpha = np.stack([params[c].alpha for c in counties], axis=1)
    return dataclasses.replace(hd, u=hazard_draws.with_alpha(hd.u, alpha))
