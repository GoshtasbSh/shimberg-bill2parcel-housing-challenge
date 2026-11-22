"""This helper hashes the resolve and pro forma outputs of the five benchmark rules
files on fixed synthetic parcels. Session V19 made it for the WP1 byte-identity test:
the stored hashes in fixtures/v19/base-cd27610-outputs.json were computed with this
same code on the base commit cd27610 (before V19), so a V19 change that moves any
non-Live-Local output fails the test."""

import dataclasses
import hashlib
from pathlib import Path
from typing import Any

import numpy as np
import pyarrow as pa
from b2p.proforma import PRO_FORMA_OPTIONS, proforma
from b2p.rules import load_rules
from b2p.scenario import ZONING_CLASSES, load_baseline, resolve
from test_proforma import default_params, design_fees
from test_proforma import table as pf_table

BENCHMARKS = (
    "adu-benchmark",
    "missing-middle-benchmark",
    "parking-benchmark",
    "transit-benchmark",
    "fees-benchmark",
)
# Registry fields V19 added: absent on the base, so left out of the compare.
V19_NEW = {
    "parking_reduction_share",
    "parking_cut_transit_m",
    "parking_reduction_available_parking_distance_ft",
    "parking_eliminated_tod_mixed_use",
    "tod_requires_mixed_use",
}


def _h(arr: Any) -> str:
    a = np.ascontiguousarray(arr)
    return hashlib.sha256(a.dtype.str.encode() + a.tobytes()).hexdigest()[:16]


def _parcels() -> pa.Table:
    classes = [*ZONING_CLASSES, None]
    n = len(classes) * 4
    return pa.table(
        {
            "parcel_id": [f"P{i}" for i in range(n)],
            "use_code": ["001", "003", "010", "027"] * len(classes),
            "zoning_class": pa.array(
                [c for c in classes for _ in range(4)], pa.string()
            ),
            "co_no": [11] * n,
            "place_geoid": pa.array(
                ["", "1225175", "1200375", None] * len(classes), pa.string()
            ),
            "lot_sqft": [5000.0 + 731 * i for i in range(n)],
            "living_area": [1200 + 13 * i for i in range(n)],
            "transit_dist_m": [100.0 * i for i in range(n)],
        }
    )


def outputs(root: Path) -> dict[str, Any]:
    """Return the hashes per benchmark: resolve sides, causing and lookup rules, and
    every pro forma array of each option on both sides."""
    base = load_baseline(root / "assumptions" / "baseline-zoning.yaml")
    params = default_params()
    parcels = _parcels()
    out: dict[str, Any] = {}
    for name in BENCHMARKS:
        rf = load_rules(root / "rules" / f"{name}.yaml")
        approved = [r.model_copy(update={"status": "approved"}) for r in rf.rules]
        rf = rf.model_copy(update={"rules": approved})
        r = resolve(rf, base, parcels)
        for side in ("today", "bill", "today_not_found", "bill_not_found"):
            d = getattr(r, side)
            out[f"{name}.{side}"] = {
                k: _h(v) for k, v in sorted(d.items()) if k not in V19_NEW
            }
        out[f"{name}.causing"] = r.causing_rules
        out[f"{name}.lookup"] = r.lookup_rules
        pf_parcels = pf_table(4)
        rp = resolve(rf, base, pf_parcels)
        for side in ("today", "bill"):
            fields = getattr(rp, side)
            for opt in PRO_FORMA_OPTIONS:
                kw = {} if opt == "adu" else {"hard_unit": np.full(4, 150_000.0)}
                pf = proforma(
                    opt, np.full(4, 4.0), fields, pf_parcels, params, side,
                    fee_ctx=design_fees(4), **kw,
                )  # fmt: skip
                out[f"{name}.pf.{side}.{opt}"] = {
                    f.name: _h(np.asarray(getattr(pf, f.name)))
                    for f in dataclasses.fields(pf)
                    if isinstance(getattr(pf, f.name), np.ndarray)
                }
    return out
