"""V20-check (lead model check, 2026-11-22, V30 fresh-e2e F12): lifting a recorded
ADU size cap never lowers the ADU's residual, since a builder can still build the
capped size.

Found on 1.x run c095e093 (Alachua, main e63a0f8, fl-2026q3, seed 42): the
adu-benchmark state median is -6.4 homes (diff < 0 in 92.8% of draws). The bill
lifts adu_max_size_sqft (scenario.ADU_LIMIT_FIELDS), so proforma prices the ADU at
unit_sqft_adu (600) instead of the capped size: hard cost rises (+$54,300 net on
the 425 parcels whose ADU turns infeasible) while the value, set by rent_1br, does
not move. 2 parcels switch duplex to ADU; the ceiling never binds (today median 8.9).
How to fix (keep the capped size when it pays more, or scale value with size) is
the team lead's call; this test only pins the monotone property.
"""

from __future__ import annotations

import numpy as np
from test_proforma import design_bill, one


def test_lifting_the_adu_size_cap_never_lowers_the_adu_residual() -> None:
    capped = design_bill() | {"adu_max_size_sqft": np.array([400.0])}
    # the scenario keeps today's cap in adu_size_cap_today_sqft (never lifted)
    lifted = design_bill() | {
        "adu_max_size_sqft": np.array([np.nan]),
        "adu_size_cap_today_sqft": np.array([400.0]),
    }
    pf_capped = one("adu", 1, capped)
    pf_lifted = one("adu", 1, lifted)
    assert pf_lifted.residual[0] >= pf_capped.residual[0], (
        f"ADU residual {pf_lifted.residual[0]:.0f} with the cap lifted is below "
        f"{pf_capped.residual[0]:.0f} at the 400 sq ft cap"
    )
