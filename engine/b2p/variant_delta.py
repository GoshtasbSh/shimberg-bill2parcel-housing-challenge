"""This module builds the delta Figure of a variant run against its parent (AMENDMENT-A1
A1-4, AMENDMENT-A2 A2-M5): per scenario, for the state and each county, the median and
p10-p90 of the per-draw paired difference of the bill's change in homes (D-3.1, common
random numbers), with RQMC replicate SEs on a 2.x run (D-4.7). Session V25b made it
(WP2).

The variant and its parent must share the simulated futures (the frame hash), so each
draw pairs with the same draw. The difference is variant minus parent of the bill
minus today outcome, so a layer variant reads "effect of removing layer X on the
bill's change in homes". It is labelled data sensitivity (layers) or method
sensitivity (methods), never a policy effect. Nothing is written: both runs stay as
they were published.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Literal

import numpy as np
from pydantic import BaseModel, ConfigDict

from b2p import layerset, rqmc
from b2p import methods as registry
from b2p.manifests import RunManifest
from b2p.outcome_draws import STATE, paired_band, read_outcome_draws

SCHEMA_VERSION: Literal[1] = 1
TODAY = "today"  # the shared baseline scenario of outcome_draws
NO_SE = (
    "no standard error: a 1.x run's draws are not 16 RQMC replicates (D-4.7), so the "
    "replicate formula does not apply"
)
_STRICT = ConfigDict(extra="forbid", frozen=True)


class DeltaRow(BaseModel):
    """One scenario and area (county_fips "" is the state) of a delta Figure."""

    model_config = _STRICT

    scenario: str
    county_fips: str
    median: float
    p10: float
    p90: float
    mean: float
    se_mean: float | None
    se_median: float | None
    se_p10: float | None
    se_p90: float | None
    quantile_se_label: str | None


class VariantDelta(BaseModel):
    """The delta Figure of one variant run against its parent."""

    model_config = _STRICT

    schema_version: Literal[1] = SCHEMA_VERSION
    run_id: str
    parent: str
    variant_kind: Literal["layers", "methods"]
    title: str
    label: str
    labels: list[str]
    layers_off: list[str]
    layers_on: list[str]
    methods_changed: dict[str, str]
    n_draws: int
    frame_hash: str
    band: str = "median and p10-p90 of the per-draw paired difference (D-3.1)"
    se_rule: str = "SD across the 16 RQMC replicate estimates / sqrt(16) (D-4.7)"
    se_note: str | None
    rows: list[DeltaRow]


def _manifest(folder: Path) -> RunManifest:
    path = folder / "manifest.json"
    return RunManifest.model_validate(json.loads(path.read_text(encoding="utf-8")))


def _off(m: RunManifest) -> set[str]:
    return set(m.layer_variant.layers_off) if m.layer_variant else set()


def restored_label(layer_id: str) -> str:
    """The stamp of a layer the variant turns back on (off in its parent): its
    fallback no longer applies here (lead re-check 2026-11-22)."""
    return f"layer {layer_id} restored: on in this run, off in the parent"


def _title(on: list[str], off: list[str], changed: dict[str, str], base: Any) -> str:
    what = "the bill's change in homes"
    if changed:
        parts = ", ".join(f"{s}={m} in place of {base[s]}" for s, m in changed.items())
        return f"effect of {parts} on {what}"
    bits = []
    if off:
        bits.append(f"removing layer {', '.join(off)}")
    if on:
        bits.append(f"restoring layer {', '.join(on)}")
    return f"effect of {' and '.join(bits)} on {what}"


def variant_delta(variant: Path, parent: Path | None = None) -> VariantDelta:
    """Return the delta Figure of the variant run folder against its parent (the
    folder named by its manifest's variant record, next to it, when parent is None).

    Raise ValueError (starting "refused:") for a run that is not a variant, a parent
    that is not the recorded one, runs with no per-draw outcomes or other simulated
    futures, or a pair that differs on both axes or on neither."""
    vm = _manifest(variant)
    rec = vm.layer_variant or vm.method_variant
    if rec is None or rec.parent is None:
        raise ValueError(f"refused: run {vm.run_id} is not a variant of another run")
    folder = variant.parent / rec.parent if parent is None else parent
    pm = _manifest(folder)
    if pm.run_id != rec.parent:
        raise ValueError(
            f"refused: run {pm.run_id} is not the parent {rec.parent} of {vm.run_id}"
        )
    off = sorted(_off(vm) - _off(pm))
    on = sorted(_off(pm) - _off(vm))
    vmap, pmap = vm.methods or {}, pm.methods or {}
    changed = {s: vmap[s] for s in sorted(vmap) if vmap.get(s) != pmap.get(s)}
    if bool(off or on) == bool(changed):
        raise ValueError(
            f"refused: run {vm.run_id} must differ from {pm.run_id} on exactly one "
            "axis (layers or methods)"
        )
    va, pa_ = read_outcome_draws(variant), read_outcome_draws(folder)
    if va is None or pa_ is None:
        raise ValueError("refused: both runs need per-draw outcomes (outcome_draws)")
    if not va.frame_hash or va.frame_hash != pa_.frame_hash or vm.draws != pm.draws:
        raise ValueError(
            f"refused: runs {vm.run_id} and {pm.run_id} are not on common draws (the "
            "frame hash differs), so no per-draw difference is defined"
        )
    rqmc_draws = int(str(vm.assumptions.version).split(".")[0]) >= 2
    rep = (
        np.repeat(np.arange(rqmc.REPLICATES), vm.draws // rqmc.REPLICATES)
        if rqmc_draws and vm.draws % rqmc.REPLICATES == 0
        else None
    )
    keys = sorted(
        k for k in set(va.diff) & set(pa_.diff) if k[0] != TODAY
    )  # fmt: skip
    rows: list[DeltaRow] = []
    for k in keys:
        a, b = va.diff[k], pa_.diff[k]
        today = [x[k] for x in (va.today, pa_.today) if k in x]
        med, p10, p90 = paired_band(
            a, b, today=np.concatenate(today) if today else None
        )
        d = np.asarray(a, np.float64) - np.asarray(b, np.float64)
        s = rqmc.summary(d, rep) if rep is not None else None
        rows.append(
            DeltaRow(
                scenario=k[0],
                county_fips=k[1],
                median=med,
                p10=p10,
                p90=p90,
                mean=float(d.mean()),
                se_mean=s.se_mean if s else None,
                se_median=s.se_median if s else None,
                se_p10=s.se_p10 if s else None,
                se_p90=s.se_p90 if s else None,
                quantile_se_label=s.quantile_se_label if s else None,
            )
        )
    kind: Literal["layers", "methods"] = "methods" if changed else "layers"
    own = vm.method_variant if changed else vm.layer_variant  # the changed axis
    labels = list(own.labels) if own else []
    labels += [restored_label(x) for x in on if restored_label(x) not in labels]
    return VariantDelta(
        run_id=vm.run_id,
        parent=pm.run_id,
        variant_kind=kind,
        title=_title(on, off, changed, pmap),
        label=registry.METHOD_LABEL if changed else layerset.SENSITIVITY_LABEL,
        labels=labels,
        layers_off=off,
        layers_on=on,
        methods_changed=changed,
        n_draws=vm.draws,
        frame_hash=va.frame_hash,
        se_note=None if rep is not None else NO_SE,
        rows=rows,
    )


__all__ = ["STATE", "DeltaRow", "VariantDelta", "variant_delta"]
