"""This helper calls the pro forma with a synthetic BPS hard cost per unit for tests.

Unit options need the BPS hard cost per unit since Session V13 (D-1.11); the formula
tests written before it pass unit_sqft_multi x hard_cost_per_sqft per unit (the old
cost, a synthetic fixture, never real), so their hand calculations still hold.
"""

from typing import Any

import numpy as np
from b2p.proforma import ProForma
from b2p.proforma import proforma as _proforma

_LEGACY = object()


def proforma(
    option: str, units: Any, fields: Any, parcels: Any, params: Any, side: str,
    settings: Any = None, living: Any = None, hard_unit: Any = _LEGACY,
    fee_ctx: Any = None, r_dev: Any = None,
) -> ProForma:  # fmt: skip
    """b2p.proforma.proforma with hard_unit defaulting to the old per-unit cost."""
    if hard_unit is _LEGACY:
        hard_unit = None
        if option != "adu":
            cost = float(params["unit_sqft_multi"]) * float(
                params["hard_cost_per_sqft"]
            )
            hard_unit = np.full(parcels.num_rows, cost)
    return _proforma(
        option,
        units,
        fields,
        parcels,
        params,
        side,
        settings,
        living,
        hard_unit,
        fee_ctx,
        r_dev=r_dev,
    )
