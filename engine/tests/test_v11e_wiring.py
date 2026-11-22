# These tests check two pipeline wirings V11e added (checker item a, WP2c/WP3 check):
# the envelope's surface-parking footprint takes the same space count the pro forma
# charges (r_dev per option), and _sales_inputs gives the for-sale pro forma the
# county's mean new-build living area as the FI-15 reference sq ft. Session V11e
# made them; every number is a synthetic fixture.
from pathlib import Path
from typing import Any

import numpy as np
import pyarrow as pa
import pytest
from b2p import pipeline
from b2p.sales import CellTable, SalesStats
from test_valuation_path import sold  # noqa: F401  (module fixture: synthetic store)


def _cells(rows: dict[tuple[str, str], float]) -> CellTable:
    keys = tuple(rows)
    n = len(keys)
    return CellTable(
        keys=keys,
        value=np.array([rows[k] for k in keys], dtype=np.float64),
        n=np.full(n, 10.0),
        weight=np.zeros(n),
        level=("county",) * n,
    )


def _stats(new_build: dict[tuple[str, int], tuple[float, int]]) -> SalesStats:
    both = {("12001", "1-unit"): 1.0, ("12003", "1-unit"): 1.0}
    return SalesStats(
        ratio=_cells({("12001", "001"): 0.9, ("12003", "001"): 0.9}),
        county_ratio=_cells({("12001", "all"): 0.95, ("12003", "all"): 0.95}),
        price_sqft=_cells({k: 180.0 for k in both}),
        sqft_sf=_cells({("12001", "1-unit"): 1_900.0, ("12003", "1-unit"): 1_700.0}),
        sale_years=(2025,),
        new_build_sqft=new_build,
    )


PARCELS = pa.table(
    {
        "county_fips": pa.array(["12001", "12003", "12001"], pa.string()),
        "use_code": pa.array(["001", "001", "000"], pa.string()),
        "total_millage": pa.array([20.0, 18.0, 20.0], pa.float64()),
    }
)


def test_sales_inputs_pass_the_county_new_build_mean_as_the_reference() -> None:
    stats = _stats({("12001", 2025): (2_206.26, 912), ("12001", 2024): (2_185.33, 926)})
    got = pipeline._sales_inputs(stats, PARCELS, 2025)
    assert got is not None
    ref = np.asarray(got.for_sale.ref_sqft)
    # 12001 takes its 2025 mean; 12003 has none, so its own unit sq ft (factor 1).
    assert ref.tolist() == [2_206.26, 1_700.0, 2_206.26]
    assert np.asarray(got.for_sale.sqft_sf).tolist() == [1_900.0, 1_700.0, 1_900.0]
    year = pipeline._sales_inputs(stats, PARCELS, 2024)
    assert year is not None and np.asarray(year.for_sale.ref_sqft)[0] == 2_185.33
    plain = pipeline._sales_inputs(stats, PARCELS, None)  # no BPS year: factor 1
    assert plain is not None
    assert np.asarray(plain.for_sale.ref_sqft).tolist() == [1_900.0, 1_700.0, 1_900.0]


def test_the_footprint_and_the_pro_forma_read_one_space_count(
    sold: Path,  # noqa: F811
    tmp_path: Path,
    class_baseline_module: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    fits: list[tuple[str, Any]] = []
    charged: list[tuple[str, Any]] = []
    real_fit, real_pf = vars(pipeline)["fit"], vars(pipeline)["proforma"]

    def fit(option: str, *a: Any, **kw: Any) -> Any:
        fits.append((option, kw.get("spaces_per_unit")))
        return real_fit(option, *a, **kw)

    def proforma(option: str, *a: Any, **kw: Any) -> Any:
        charged.append((option, kw.get("r_dev")))
        return real_pf(option, *a, **kw)

    monkeypatch.setattr(pipeline, "fit", fit)
    monkeypatch.setattr(pipeline, "proforma", proforma)
    pipeline.run_deterministic([11], ["parking-benchmark"], tmp_path, sold)
    # The pro forma is also called outside _run_side (other passes), so compare the
    # values: each option's footprint floor is the floor its pro forma charges.
    fit_floor = {(o, float(s)) for o, s in fits if s is not None}
    pf_floor = {(o, float(r)) for o, r in charged if r is not None}
    assert fit_floor  # benchmark 4 passes a developer parking floor (D-1.43)
    assert fit_floor == pf_floor
    assert {o for o, s in fits if s is None} == {o for o, r in charged if r is None}
