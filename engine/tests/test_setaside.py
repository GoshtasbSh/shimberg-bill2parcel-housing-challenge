# These tests check the Live Local set-aside rent cap (D-1.21, TL8): the FHFC 120 %
# county table, the cap rent, the blended rent of a 40 % set-aside and its effect on
# the pro forma value. Session V19 (WP1) made them. The Alachua limits are the cited
# FHFC 2026 values; every parcel and rent here is a synthetic fixture.
import math

import numpy as np
import pytest
from b2p.proforma import proforma
from b2p.setaside import (
    BEDROOMS,
    RENT_CAP_FILE,
    blended_rent,
    cap_rent,
    load_rent_caps,
    per_parcel,
)
from test_proforma import default_params, design_fees, fields, table

ALACHUA = "12001"
RENT_FILE = RENT_CAP_FILE


def test_the_alachua_row_holds_the_tl8_values() -> None:
    t = load_rent_caps()
    row = t.by_county()[ALACHUA]
    assert row.rent_120 == (2082, 2230, 2676, 3093, 3450, 3807)
    assert row.income_120[0] == 83280 and row.income_120[2] == 107040
    assert row.median_income == 99100
    assert t.persons_per_bedroom == 1.5 and "PROXY" in t.persons_per_bedroom_label
    assert "estimate" in t.utility_allowance_label
    assert [r.county_fips for r in t.rows] == [ALACHUA]  # Alachua only (A3)


def test_rent_limits_are_30_percent_of_the_120_percent_income_at_1_5_persons() -> None:
    # TL8 arithmetic: 0 BR = 1 person, b BR = 1.5 b persons (a half person is the mean)
    row = load_rent_caps().by_county()[ALACHUA]
    inc = row.income_120
    persons = [1.5 * b if b else 1.0 for b in range(BEDROOMS)]
    for b, p in enumerate(persons):
        lo, hi = inc[math.floor(p) - 1], inc[math.ceil(p) - 1]
        income = lo + (hi - lo) * (p - math.floor(p))
        assert row.rent_120[b] == math.floor(0.30 * income / 12)


def test_cap_rent_subtracts_the_utility_allowance_and_never_goes_below_zero() -> None:
    row = load_rent_caps().by_county()[ALACHUA]
    assert cap_rent(row, 2) == 2676
    assert cap_rent(row, 2, 176.0) == 2500
    assert cap_rent(row, 0, 5000.0) == 0.0
    for bad in (-1, BEDROOMS):
        with pytest.raises(ValueError):
            cap_rent(row, bad)
    with pytest.raises(ValueError):
        cap_rent(row, 1, -1.0)


def test_per_parcel_caps_listed_counties_and_leaves_others_not_found() -> None:
    sa = per_parcel(load_rent_caps(), [ALACHUA, "12003", None])
    assert sa.cap[0].tolist() == [2082, 2230, 2676, 3093, 3450, 3807]
    assert np.isnan(sa.cap[1:]).all()


def test_blended_rent_caps_only_the_set_aside_share() -> None:
    market = np.array([3000.0, 2000.0, 3000.0, 3000.0])
    cap = np.array([2000.0, 2500.0, np.nan, 2000.0])
    share = np.array([0.4, 0.4, 0.4, np.nan])
    got = blended_rent(market, cap, share)
    np.testing.assert_allclose(
        got[[0, 1, 3]], [0.6 * 3000 + 0.4 * 2000, 2000.0, 3000.0]
    )
    assert got[2] == 3000.0  # no cap row: market rent (2026-12-03)
    none = np.full(4, np.nan)
    assert blended_rent(market, cap, none) is market


def _pf(option: str, share: float, set_aside: object, parcels: object = None) -> object:
    p = parcels or table()
    f = fields(parking_min_per_unit=0.0)
    f["affordability_share"] = np.full(p.num_rows, share)
    return proforma(
        option, np.array([10.0] * p.num_rows), f, p, default_params(), "bill",
        hard_unit=np.full(p.num_rows, 150_000.0), fee_ctx=design_fees(p.num_rows),
        set_aside=set_aside,
    )  # fmt: skip


def test_set_aside_lowers_the_value_by_the_capped_rent_exactly() -> None:
    # fixture rent 1,850 (2 BR) x 1.10 premium = 2,035 per month; a synthetic cap of
    # 1,035 on 40 % of units lowers the gross rent line by 0.4 x 1,000 per unit
    from b2p.setaside import SetAside

    sa = SetAside(cap=np.full((1, BEDROOMS), 1035.0))
    base = _pf("small_apartments", np.nan, sa)
    capped = _pf("small_apartments", 0.4, sa)
    params = default_params()
    rooms = int(params["bedrooms_multi"])
    assert rooms == 2
    assert capped.computed[0] and base.computed[0]
    ratio = (0.6 * 2035.0 + 0.4 * 1035.0) / 2035.0
    np.testing.assert_allclose(capped.value / base.value, ratio, rtol=1e-12)


def test_cap_above_market_and_no_share_change_nothing() -> None:
    from b2p.setaside import SetAside

    high = SetAside(cap=np.full((1, BEDROOMS), 9000.0))
    base = _pf("small_apartments", np.nan, None)
    for pf in (
        _pf("small_apartments", 0.4, high),
        _pf("small_apartments", np.nan, high),
    ):
        assert pf.value.tobytes() == base.value.tobytes()


def test_set_aside_with_cap_not_found_keeps_the_market_rent() -> None:
    # team lead 2026-12-03: no cap row, so the set-aside is not modelled
    from b2p.setaside import SetAside

    nf = SetAside(cap=np.full((1, BEDROOMS), np.nan))
    pf = _pf("small_apartments", 0.4, nf)
    base = _pf("small_apartments", np.nan, None)
    assert pf.computed[0]
    assert pf.value.tobytes() == base.value.tobytes()


def test_the_adu_is_never_set_aside() -> None:
    from b2p.setaside import SetAside

    sa = SetAside(cap=np.full((1, BEDROOMS), 10.0))
    p = table()
    f = fields(adu_parking_spaces=0.0, adu_allowed_by_right=True)
    f["affordability_share"] = np.full(1, 0.4)
    kw = {"fee_ctx": design_fees(1)}
    a = proforma(
        "adu", np.array([1.0]), f, p, default_params(), "bill", **kw, set_aside=sa
    )
    b = proforma("adu", np.array([1.0]), f, p, default_params(), "bill", **kw)
    assert a.value.tobytes() == b.value.tobytes()


def test_the_120_percent_row_is_derived_from_the_hud_50_percent_limits() -> None:
    # W1-1: HUD FY2026 Gainesville HMFA 50 % limits x 2.4 (120 / 50); the area
    # median 99,100 is above the Florida median 98,700, so the area limits win (W1-2)
    t = load_rent_caps()
    row = t.by_county()[ALACHUA]
    assert row.vlil_50 == (34700, 39650, 44600, 49550, 53550, 57500, 61450, 65450)
    assert t.state_median_income == 98700 and row.median_income > t.state_median_income
    assert row.income_120 == tuple(round(2.4 * v) for v in row.vlil_50)
    assert "huduser.gov" in t.url and "17 U.S.C. 105" in RENT_FILE.read_text()
    assert (
        "167b16157fbbc4c894bf332b873f2e22e31d372d6ba762f9182b1ad654e2dc5a"
        in t.cross_check
    )


@pytest.mark.parametrize(
    ("path", "value"),
    [
        (("rows", 0, "income_120", 3), 118921),
        (("rows", 0, "rent_120", 2), 2677),
        (("rows", 0, "vlil_50", 0), 34000),
        (("state_vlil_50", 0), 40000),  # a higher state limit must win
    ],
)
def test_a_row_that_does_not_follow_its_derivation_is_refused(
    tmp_path: object, path: tuple[object, ...], value: int
) -> None:
    from pathlib import Path

    import yaml
    from pydantic import ValidationError

    data = yaml.safe_load(RENT_FILE.read_text())
    node: object = data
    for key in path[:-1]:
        node = node[key]  # type: ignore[index]
    node[path[-1]] = value  # type: ignore[index]
    bad = Path(str(tmp_path)) / "cap.yaml"
    bad.write_text(yaml.safe_dump(data))
    with pytest.raises(ValidationError):
        load_rent_caps(bad)
