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


# The lot's k rows of every side file, read once per lot and shared by lot_outlook,
# lot_facts and lot_changes (one read each, not three); the last 8 lots are kept.
_TAKEN: dict[tuple[str, int, str], dict[Path, Any]] = {}
# The columns lot_facts and lot_changes read beside side_columns (both sides' names).
_CARD_COLUMNS = frozenset(
    {
        *(f"{c}_today" for c in ("allowed", "units", "value", "cost_hard_soft",
                                 "cost_fees", "cost_parking", "cost_review",
                                 "cost_total", "residual", "missing")),
        "allowed_under_bill", "units_bill", "value", "cost_hard_soft", "cost_fees",
        "cost_parking", "cost_review", "cost_total", "residual", "missing",
        "proxy_flag", "fit_limit_today", "fit_limit_bill",
    }
)  # fmt: skip


def _lot_tables(det: Path, co_no: int, parcel_id: str) -> dict[Path, Any] | None:
    import json

    import pyarrow.parquet as pq  # type: ignore[import-untyped]

    from b2p.atoms import lot_rows, run_sides, side_columns

    key = (str(det), int(co_no), str(parcel_id))
    hit = _TAKEN.get(key)
    if hit is not None:
        return hit
    rows = lot_rows(det, int(co_no), str(parcel_id))
    if rows is None:
        return None
    run = json.loads((det / "run.json").read_text(encoding="utf-8"))
    out = {}
    for _, side, path in run_sides(det, run):
        schema = pq.read_schema(path).names
        want = set(side_columns(side, schema)) | (_CARD_COLUMNS & set(schema))
        cols = [c for c in schema if c in want]  # file order, one read
        out[path] = pq.read_table(path, columns=cols).take(rows)
    if len(_TAKEN) >= 8:
        _TAKEN.pop(next(iter(_TAKEN)))
    _TAKEN[key] = out
    return out


def lot_outlook(ctx: LotRun, co_no: int, parcel_id: str) -> LotOutlook | None:
    """Return the lot's outlook on the run's draws, or None when the lot (or its
    county) is not in the run."""
    fips = COUNTY_FIPS.get(int(co_no))
    if fips is None or fips not in ctx.fips:
        return None
    det = _det_of(ctx, co_no)
    if det is None:
        return None
    tables = _lot_tables(det, int(co_no), str(parcel_id))
    if tables is None:
        return None
    got = lot_atoms(det, int(co_no), str(parcel_id), taken=tables)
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


# The "What changed here and why" join (A2-8, project lead decision Q3 2026-11-22):
# resolved at read time from the run's own rules files and baseline (each checked
# against its input hash in the manifest), the run's default settings and the lot's
# one store row; measured 0.5 ms a lot after a per-run, per-county load (Alachua:
# baseline 0.64 s, county parcels 0.82 s, 21 MB).


@dataclass(frozen=True)
class RuleCite:
    """A rule that changed a field: its id, the clause it cites and its quote."""

    rule_id: str
    clause: str
    quote: str | None


@dataclass(frozen=True)
class Change:
    """One field the bill changes on this lot: today's value with its source kind
    (scenario.SOURCE_KINDS: citation, PROXY, NOT FOUND or user) and source text, the
    bill's value, the rules that changed it, and the direction (None until rules
    carry one, A1-1)."""

    field: str
    today: str
    today_kind: str | None
    today_source: str | None
    bill: str
    rules: list[RuleCite]
    direction: str | None = None


@dataclass(frozen=True)
class FitLimit:
    """The binding fit limit of one option today and under the bill (the det
    files' fit_limit_today and fit_limit_bill)."""

    option: str
    today: str | None
    bill: str | None


@dataclass(frozen=True)
class LotChanges:
    """One bill scenario's changes on the lot, its fit limits and its scope."""

    scenario: str
    in_scope: bool
    changes: list[Change]
    fit_limits: list[FitLimit]


@dataclass(frozen=True)
class _Resolver:
    rules: dict[str, Any]
    baseline: Any
    parcels: Any
    extra: tuple[str, ...]
    cfg: Any
    stamps: tuple[tuple[str, int, int, int, int] | None, ...]


_RESOLVERS: dict[tuple[str, int, str], _Resolver] = {}


def _stamps(m: Any, root: Path) -> tuple[tuple[str, int, int, int, int] | None, ...]:
    """The stat stamp (path, mtime_ns, ctime_ns, size, inode) of each rules and
    baseline input (ctime: an edit that puts the old mtime back still moves it),
    None when it cannot be read: a cached resolver is used only while every stamp
    is the one its files were hashed at."""
    from b2p.runs import resolve_input

    out: list[tuple[str, int, int, int, int] | None] = []
    for i in m.inputs:
        if i.role in ("rules", "baseline"):
            path = resolve_input(i.path, root)
            try:
                st = path.stat()
            except OSError:
                out.append(None)
                continue
            out.append(
                (str(path), st.st_mtime_ns, st.st_ctime_ns, st.st_size, st.st_ino)
            )
    return tuple(out)


def _check_rules_and_baseline(m: Any, root: Path) -> None:
    """Refuse (ValueError) when a rules or baseline input differs from its hash in
    the manifest."""
    from b2p.runs import check_inputs

    kept = m.model_copy(
        update={"inputs": [i for i in m.inputs if i.role in ("rules", "baseline")]}
    )
    changed = [x for x in check_inputs(kept, root) if not x.startswith("added ")]
    if changed:
        raise ValueError(
            f"refused: run {m.run_id} rules or baseline changed: {changed}"
        )


def _resolver(ctx: LotRun, co_no: int, data: Path | None) -> _Resolver:
    """The run's rules files (by scenario id), baseline, default settings and the
    county's store rows (with every rule parcel column), loaded once per run and
    county; refuse (ValueError) when a rules or baseline input changed. Every call
    checks the inputs: a cache hit stats them (about 10 us a file) and hashes them
    again only when a stamp moved, so a file edited after the first card refuses
    the next one."""
    from b2p.assumptions import load_assumptions
    from b2p.download import data_dir
    from b2p.pipeline import RunSettings, read_parcels_and_lock
    from b2p.rules import load_rules
    from b2p.runs import resolve_input
    from b2p.scenario import load_baseline, rule_parcel_columns

    m = ctx.manifest
    root = (data or data_dir()).resolve()
    key = (str(m.run_id), int(co_no), str(root))
    hit = _RESOLVERS.get(key)
    if hit is not None:
        now = _stamps(m, root)
        if now == hit.stamps:
            return hit
        try:
            _check_rules_and_baseline(m, root)
        except ValueError:
            _RESOLVERS.pop(key, None)
            raise
        hit = dataclasses.replace(hit, stamps=now)
        _RESOLVERS[key] = hit
        return hit
    stamps = _stamps(m, root)
    _check_rules_and_baseline(m, root)
    rules = {}
    for i in m.inputs:
        if i.role == "rules":
            rf = load_rules(resolve_input(i.path, root))
            rules[str(rf.id)] = rf
    (base_in,) = [i for i in m.inputs if i.role == "baseline"]
    (aset_in,) = [i for i in m.inputs if i.role == "assumptions"]
    cfg = RunSettings().filled(load_assumptions(resolve_input(aset_in.path, root)))
    baseline = load_baseline(resolve_input(base_in.path, root))
    if cfg.baseline_overrides:
        baseline = baseline.with_overrides(cfg.baseline_overrides)
    extra = tuple(sorted({c for rf in rules.values() for c in rule_parcel_columns(rf)}))
    parcels, _ = read_parcels_and_lock(root, [int(co_no)], extra=extra)
    got = _Resolver(rules, baseline, parcels, extra, cfg, stamps)
    if len(_RESOLVERS) >= 4:
        _RESOLVERS.clear()
    _RESOLVERS[key] = got
    return got


def _fmt(value: Any, not_found: bool) -> str:
    """A resolved value as text: NOT FOUND, yes or no, or the number."""
    if not_found:
        return "NOT FOUND"
    v = value.item() if hasattr(value, "item") else value
    if isinstance(v, bool):
        return "yes" if v else "no"
    if isinstance(v, float):
        if np.isnan(v):
            return "no value"
        return f"{v:,.0f}" if float(v).is_integer() else f"{v:,.4g}"
    return str(v)


def _same(a: Any, b: Any) -> bool:
    x, y = np.asarray(a), np.asarray(b)
    if x.dtype.kind == "f" and y.dtype.kind == "f":
        return bool(np.array_equal(x, y, equal_nan=True))
    return bool(np.array_equal(x, y))


def lot_changes(
    ctx: LotRun, co_no: int, parcel_id: str, data: Path | None = None
) -> list[LotChanges] | None:
    """Return, per bill scenario of the run, the fields the bill changes on the lot
    (today's value and source kind, the bill's value, the rules that changed it),
    the binding fit limit today and under the bill per option, and the lot's scope;
    None when the lot is not in the run."""
    import pyarrow.compute as pc  # type: ignore[import-untyped]
    import pyarrow.parquet as pq

    from b2p.atoms import lot_rows, run_sides
    from b2p.eligibility import apply_scope, in_scope
    from b2p.pipeline import RUN_OPTIONS
    from b2p.reftables import references_for
    from b2p.scenario import SOURCE_KINDS, resolve

    det = _det_of(ctx, co_no)
    if det is None:
        return None
    rows = lot_rows(det, int(co_no), str(parcel_id))
    if rows is None:
        return None
    r = _resolver(ctx, int(co_no), data)
    hit = np.flatnonzero(
        pc.equal(
            pc.cast(r.parcels.column("parcel_id"), "string"), str(parcel_id)
        ).to_numpy(zero_copy_only=False)
    )
    if hit.size != 1:
        return None
    wide = r.parcels.slice(int(hit[0]), 1)
    plain = wide.drop_columns(list(r.extra)) if r.extra else wide
    import json

    run = json.loads((det / "run.json").read_text(encoding="utf-8"))
    sides = run_sides(det, run)
    tables = _lot_tables(det, int(co_no), str(parcel_id)) or {}
    today_t = tables.get(det / "today.parquet")
    t_fit = (
        today_t.column("fit_limit_today").to_pylist()
        if today_t is not None
        else pq.read_table(det / "today.parquet", columns=["fit_limit_today"])
        .take(rows)
        .column(0)
        .to_pylist()
    )
    out: list[LotChanges] = []
    for scenario, side, path in sides:
        if side != "bill":
            continue
        rf = r.rules.get(scenario)
        if rf is None:
            continue
        from b2p.scenario import rule_parcel_columns

        one = wide if rule_parcel_columns(rf) else plain
        res = resolve(
            rf, r.baseline, one, r.cfg.adu_arm, None, r.cfg.utility_arm,
            references=references_for(rf, arm=r.cfg.reference_arm),
        )  # fmt: skip
        scope = in_scope(rf, plain)
        res = apply_scope(res, scope)
        by_id = {x.id: x for x in rf.rules}
        changes = []
        for name in sorted(res.bill):
            t_nf = bool(np.asarray(res.today_not_found.get(name, [False]))[0])
            b_nf = bool(np.asarray(res.bill_not_found.get(name, [False]))[0])
            tv, bv = res.today[name], res.bill[name]
            if _same(tv, bv) and t_nf == b_nf:
                continue
            kind: str | None = None
            source: str | None = None
            if res.sources is not None:
                try:
                    kind = SOURCE_KINDS[int(res.sources.kind(name)[0])]
                    source = res.sources.label(name, 0)
                except (KeyError, IndexError):
                    kind, source = None, None
            cites = [
                RuleCite(rid, by_id[rid].citation.clause, by_id[rid].evidence_quote)
                for rid in res.causing_rules.get(name, [])
                if rid in by_id
            ]
            changes.append(
                Change(
                    name,
                    _fmt(np.asarray(tv)[0], t_nf),
                    kind,
                    source,
                    _fmt(np.asarray(bv)[0], b_nf),
                    cites,
                )  # fmt: skip
            )
        side_t = tables.get(path)
        b_fit = (
            side_t.column("fit_limit_bill").to_pylist()
            if side_t is not None
            else pq.read_table(path, columns=["fit_limit_bill"])
            .take(rows)
            .column(0)
            .to_pylist()
        )
        limits = [
            FitLimit(o, None if t is None else str(t), None if b is None else str(b))
            for o, t, b in zip(RUN_OPTIONS, t_fit, b_fit, strict=True)
        ]
        out.append(LotChanges(scenario, bool(np.asarray(scope)[0]), changes, limits))
    return out


@dataclass(frozen=True)
class OptionFacts:
    """One option of the lot on one side, as the deterministic run priced it (USD;
    None where the run has no number): allowed, units, the value, the cost lines and
    their total, the residual (value minus every cost, the margin the hazard reads
    as g x acquisition), the PROXY flag and the missing inputs."""

    scenario: str
    side: str
    option: str
    allowed: bool | None
    units: float | None
    value: float | None
    cost_hard_soft: float | None
    cost_fees: float | None
    cost_parking: float | None
    cost_review: float | None
    cost_total: float | None
    residual: float | None
    proxy: bool
    missing: str | None


_FACT_COLUMNS = (
    "allowed", "units", "value", "cost_hard_soft", "cost_fees", "cost_parking",
    "cost_review", "cost_total", "residual",
)  # fmt: skip


def _num(x: Any) -> float | None:
    if x is None:
        return None
    v = float(x)
    return v if np.isfinite(v) else None


def lot_facts(ctx: LotRun, co_no: int, parcel_id: str) -> list[OptionFacts] | None:
    """Return the lot's priced options per side (today, then each scenario's bill
    side and its own today), or None when the lot is not in the run."""
    import json

    import pyarrow.parquet as pq

    from b2p.atoms import lot_rows, run_sides
    from b2p.pipeline import RUN_OPTIONS

    det = _det_of(ctx, co_no)
    if det is None:
        return None
    rows = lot_rows(det, int(co_no), str(parcel_id))
    if rows is None:
        return None
    run = json.loads((det / "run.json").read_text(encoding="utf-8"))
    out: list[OptionFacts] = []
    for scenario, side, path in run_sides(det, run):
        schema = set(pq.read_schema(path).names)
        today_file = path.name == "today.parquet"
        names = {}
        for c in _FACT_COLUMNS:
            if today_file:
                names[c] = f"{c}_today"
            elif c == "allowed":
                names[c] = "allowed_under_bill"
            elif c == "units":
                names[c] = "units_bill"
            else:
                names[c] = c
        names["missing"] = "missing_today" if today_file else "missing"
        names["proxy"] = "proxy_flag"
        cols = [v for v in names.values() if v in schema]
        shared = _lot_tables(det, int(co_no), str(parcel_id)) or {}
        got = shared.get(path)
        t = (
            got.select(cols).to_pydict()
            if got is not None
            else pq.read_table(path, columns=cols).take(rows).to_pydict()
        )

        def val(
            key: str, i: int, t: dict[str, list[Any]] = t, names: dict[str, str] = names
        ) -> Any:
            col = names[key]
            return t[col][i] if col in t else None

        for i, option in enumerate(RUN_OPTIONS):
            allowed = val("allowed", i)
            out.append(
                OptionFacts(
                    scenario=scenario,
                    side=side,
                    option=option,
                    allowed=None if allowed is None else bool(allowed),
                    units=_num(val("units", i)),
                    value=_num(val("value", i)),
                    cost_hard_soft=_num(val("cost_hard_soft", i)),
                    cost_fees=_num(val("cost_fees", i)),
                    cost_parking=_num(val("cost_parking", i)),
                    cost_review=_num(val("cost_review", i)),
                    cost_total=_num(val("cost_total", i)),
                    residual=_num(val("residual", i)),
                    proxy=bool(val("proxy", i) or False),
                    missing=(str(val("missing", i)) or None)
                    if val("missing", i) is not None
                    else None,
                )  # fmt: skip
            )
    return out


SQFT_PER_ACRE = 43560.0  # 1 acre = 43,560 square feet (U.S. survey definition)


@dataclass(frozen=True)
class LotPlace:
    """The lot's store facts the card shows: county FIPS, zoning class with its
    source (the store's zoning_source: the jurisdiction's own code or a PROXY) and
    code, lot size in acres, and the DOR use code (NAL DOR_UC). No owner field."""

    county_fips: str
    zoning_class: str | None
    zoning_source: str | None
    zoning_code: str | None
    acres: float | None
    use_code: str | None


def lot_place(
    ctx: LotRun, co_no: int, parcel_id: str, data: Path | None = None
) -> LotPlace | None:
    """Return the lot's store facts from the run's county rows, or None when the lot
    is not in the store's rows of that county."""
    import pyarrow.compute as pc

    fips = COUNTY_FIPS.get(int(co_no))
    if fips is None or fips not in ctx.fips:
        return None
    r = _resolver(ctx, int(co_no), data)
    hit = np.flatnonzero(
        pc.equal(
            pc.cast(r.parcels.column("parcel_id"), "string"), str(parcel_id)
        ).to_numpy(zero_copy_only=False)
    )
    if hit.size != 1:
        return None
    row = r.parcels.slice(int(hit[0]), 1).to_pylist()[0]

    def text(name: str) -> str | None:
        v = row.get(name)
        return None if v is None or str(v).strip() == "" else str(v)

    sqft = _num(row.get("lot_sqft"))
    return LotPlace(
        county_fips=fips,
        zoning_class=text("zoning_class"),
        zoning_source=text("zoning_source"),
        zoning_code=text("zoning_code"),
        acres=None if sqft is None else sqft / SQFT_PER_ACRE,
        use_code=text("use_code"),
    )
