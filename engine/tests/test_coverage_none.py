# These tests check "coverage: none" (V11e WP3a, lead decision 2026-11-15): a cited
# quote showing a district sets no residential lot coverage maximum, encoded like
# per_lot_cap none (quote required, never a number). The engine then knows the
# footprint is bounded by the setbacks only, or by the whole lot where the setbacks
# are NOT FOUND, labelled. Session V11e made them; districts and lots are synthetic.
import datetime as dt
from typing import Any

import numpy as np
import pyarrow as pa
import pytest
from b2p.baseline_build import district_values
from b2p.envelope import LIMITS, SETBACK_BASIS, fit
from b2p.scenario import BaselineValue, resolve
from pydantic import ValidationError
from test_per_lot_cap import _code_table, _district, _u6, coded, zr

QUOTE = 'Table 1 (synthetic) lists only "Nonresidential building coverage 50%"'


def cov(**changes: Any) -> dict[str, Any]:
    body: dict[str, Any] = {
        "status": "cited",
        "value": QUOTE,
        "coverage": "none",
        "section": "Sec. 1 Table 1 (synthetic)",
        "url": "https://example.org/synthetic-code",
        "access_date": dt.date(2026, 11, 15),
    }
    return body | changes


def test_a_cited_coverage_none_with_a_quote_reads() -> None:
    got = zr.Rule.model_validate(cov())
    assert got.coverage == "none" and got.number is None


@pytest.mark.parametrize(
    "changes",
    [
        {"number": 0.5, "value": "0.5"},  # never a number beside "none"
        {"value": "  "},  # a blank quote
        {"coverage": "unlimited"},  # the only word is none
    ],
)
def test_a_coverage_none_without_a_quote_or_with_a_number_is_refused(
    changes: dict[str, Any],
) -> None:
    with pytest.raises(ValidationError):
        zr.Rule.model_validate(cov(**changes))


def test_a_not_found_row_cannot_say_coverage_none() -> None:
    with pytest.raises(ValidationError):
        zr.Rule.model_validate(
            {"status": "NOT FOUND", "reason": "silent", "coverage": "none"}
        )


def test_coverage_none_is_for_lot_coverage_max_only() -> None:
    with pytest.raises(ValidationError, match="lot_coverage_max only"):
        zr.District.model_validate(_district(max_height=cov()))


def test_baseline_build_writes_coverage_none_as_cited_with_no_value() -> None:
    d = zr.District.model_validate(_district(lot_coverage_max=cov()))
    got = district_values(d, "single_family")["lot_coverage_max"]
    assert got["value"] is None and got["coverage"] == "none"
    assert got["source"]["kind"] == "citation"
    assert QUOTE in got["source"]["note"]
    BaselineValue.model_validate(got)


def test_a_baseline_value_with_coverage_none_and_a_number_is_refused() -> None:
    src = {"kind": "citation", "url": "https://example.org/x", "section": "S",
           "read_date": "2026-11-15", "district": "X"}  # fmt: skip
    with pytest.raises(ValidationError):
        BaselineValue.model_validate({"value": 0.4, "coverage": "none", "source": src})


def _none_row() -> dict[str, Any]:
    src = {"kind": "citation", "url": "https://example.org/x", "section": "S",
           "read_date": "2026-11-15", "district": "11-A U6", "note": QUOTE}  # fmt: skip
    return _u6(lot_coverage_max={"value": None, "coverage": "none", "source": src})


def test_resolve_reads_coverage_none_as_known_whole_lot_coverage() -> None:
    t = _code_table([_none_row()])
    table = coded(
        {"zoning_class": "mixed", "place_geoid": "1200001", "zoning_code": "AU6"},
        {"zoning_class": "mixed", "place_geoid": "1200001", "zoning_code": "AU9"},
    )
    r = resolve(None, t, table)
    assert r.today["lot_coverage_max"][0] == 1.0
    assert not r.today_not_found["lot_coverage_max"][0]
    assert r.today["coverage_none"].tolist() == [True, False]


def _parcels(widths: list[float | None]) -> pa.Table:
    n = len(widths)
    return pa.table(
        {
            "use_code": pa.array(["001"] * n, pa.string()),
            "lot_sqft": pa.array([1e4] * n, pa.float64()),
            "living_area": pa.array([1480] * n, pa.int64()),
            "transit_dist_m": pa.array([480.0] * n, pa.float64()),
            "lot_width_ft": pa.array(widths, pa.float64()),
            "lot_depth_ft": pa.array([100.0] * n, pa.float64()),
        }
    )


def _fields(n: int, setbacks: bool) -> dict[str, Any]:
    nan = np.nan
    base = {
        "max_units_by_right": nan, "mm_max_units": nan, "transit_max_units": nan,
        "min_lot_per_unit_sqft": nan, "max_density_du_per_acre": nan,
        "transit_density_du_per_acre": nan, "lot_coverage_max": 1.0,
        "height_max_stories": 1.0, "mm_max_stories": 1.0, "transit_max_stories": 1.0,
        "transit_distance_m": 800.0, "adu_min_size_sqft": 600.0,
        "front_setback_ft": 25.0 if setbacks else nan, "side_setback_ft": 10.0,
        "rear_setback_ft": 25.0,
    }  # fmt: skip
    out = {k: np.full(n, v, dtype=np.float64) for k, v in base.items()}
    out["coverage_none"] = np.ones(n, dtype=bool)
    return out


PARAMS = {"unit_sqft_multi": 1000.0, "unit_sqft_adu": 600.0}


def test_coverage_none_with_setbacks_is_bound_by_the_setbacks() -> None:
    # 100 x 100 ft: inside 25/10/25 setbacks 80 x 50 = 4,000 sq ft, 1 story -> 4.
    out = fit("triplex_fourplex", _fields(1, True), _parcels([100.0]), PARAMS)
    assert out.units.tolist() == [4]
    assert LIMITS[out.limit[0]] == "setback"
    assert not out.whole_lot[0]


def test_coverage_none_without_setbacks_is_the_whole_lot_and_labelled() -> None:
    f = _fields(2, False)
    out = fit("transit_multifamily", f, _parcels([100.0, None]), PARAMS)
    assert out.units.tolist() == [10, 10]  # 10,000 sq ft x 1 story / 1,000
    assert [SETBACK_BASIS[b] for b in out.setback] == ["not_found", "not_found"]
    assert out.whole_lot.tolist() == [True, True]


def test_a_cited_coverage_is_never_labelled_whole_lot() -> None:
    f = _fields(1, False)
    f["coverage_none"][:] = False
    f["lot_coverage_max"][:] = 0.4
    out = fit("triplex_fourplex", f, _parcels([100.0]), PARAMS)
    assert out.units.tolist() == [4] and not out.whole_lot[0]
