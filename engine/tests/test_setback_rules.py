# These tests check how the cited front, side and rear setbacks of rules.yaml reach
# the engine (V11e): baseline_build reads a number, or the smallest number a
# conditional text states, keeps a curb-measured text NOT FOUND, and resolve gives a
# parcel its own district's setbacks only. Session V11e made them; districts are
# synthetic.
import copy
from typing import Any

import numpy as np
import pytest
from b2p.baseline_build import district_values, setback_value
from b2p.scenario import BaselineRow, resolve
from test_per_lot_cap import _code_table, _district, _u6, coded, rule, zr


def _rule(value: str, number: float | None = None) -> Any:
    body = rule(value=value, per_lot_cap=None, unit="ft")
    if number is not None:
        body["number"] = number
    return zr.Rule.model_validate(body)


@pytest.mark.parametrize(
    ("value", "number", "want", "kind"),
    [
        ("25", 25.0, 25.0, "citation"),
        ("5 each side", None, 5.0, "derived"),
        ("3 (alley) / 10 (no alley)", None, 3.0, "derived"),
        ("10 (lot under 1 acre) / 15 (lot 1 acre or more)", None, 10.0, "derived"),
        ("10 min, 100 max", None, 10.0, "derived"),
        ("none", None, 0.0, "derived"),
        ("15 (none where railroad spur abuts)", None, 0.0, "derived"),
        ("25 (75 on arterial)", None, 25.0, "derived"),
    ],
)
def test_a_setback_reads_its_number_or_the_smallest_stated(
    value: str, number: float | None, want: float, kind: str
) -> None:
    got = setback_value(_rule(value, number), "front", "0103 X")
    assert got["value"] == want
    assert got["source"]["kind"] == kind
    if kind == "derived":
        assert "smallest value stated" in got["source"]["note"]


def test_a_setback_from_the_curb_or_not_found_has_no_value() -> None:
    curb = setback_value(_rule("15 to 35 from curb (Local Street)"), "front", "X")
    assert curb["value"] is None and curb["source"]["kind"] == "citation"
    assert "curb" in curb["source"]["note"]
    silent = zr.Rule.model_validate({"status": "NOT FOUND", "reason": "silent"})
    got = setback_value(silent, "rear", "X")
    assert got["value"] is None and got["source"]["kind"] == "not_found"


def test_district_values_carry_the_three_setbacks_and_the_row_accepts_them() -> None:
    d = zr.District.model_validate(
        _district(
            front_setback=rule(value="25", number=25.0, per_lot_cap=None, unit="ft"),
            side_setback=rule(value="5 each side", per_lot_cap=None, unit="ft"),
        )
    )
    got = district_values(d, "multifamily")["setbacks"]
    assert got["front"]["value"] == 25.0 and got["side"]["value"] == 5.0
    assert got["rear"]["value"] is None
    BaselineRow.model_validate(_u6(setbacks=got))


def _setbacks(front: float | None, side: float | None, rear: float | None) -> Any:
    def one(v: float | None) -> dict[str, Any]:
        if v is None:
            return {"value": None, "source": {"kind": "not_found", "note": "NOT FOUND"}}
        return {
            "value": v,
            "source": {
                "kind": "citation",
                "url": "https://example.org/synthetic-code",
                "section": "Sec. 1 (synthetic)",
                "read_date": "2026-11-15",
                "district": "11-A U6",
            },
        }

    return {"front": one(front), "side": one(side), "rear": one(rear)}


def test_resolve_gives_setbacks_to_own_district_parcels_only() -> None:
    t = _code_table([_u6(setbacks=_setbacks(20.0, 5.0, None))])
    data = t.model_dump(mode="json")
    data["rows"][0]["setbacks"] = _setbacks(30.0, 10.0, 25.0)  # the U9 class pick
    t = type(t).model_validate(data)
    table = coded(
        *(
            {"zoning_class": "mixed", "place_geoid": "1200001", "zoning_code": c}
            for c in ("AU6", "AU9", "AX")
        )
    )
    r = resolve(None, t, table)
    front, side, rear = (
        r.today[k] for k in ("front_setback_ft", "side_setback_ft", "rear_setback_ft")
    )
    assert front[0] == 20.0 and side[0] == 5.0 and np.isnan(rear[0])  # own row
    assert (front[1], side[1], rear[1]) == (30.0, 10.0, 25.0)  # U9's own parcel
    assert np.isnan(front[2]) and np.isnan(side[2])  # AX takes the pick: not its own
    assert r.bill["front_setback_ft"] is r.today["front_setback_ft"]


def test_a_table_without_setbacks_resolves_them_as_nan() -> None:
    t = _code_table([copy.deepcopy(_u6())])
    table = coded(
        {"zoning_class": "mixed", "place_geoid": "1200001", "zoning_code": "AU6"}
    )
    r = resolve(None, t, table)
    assert np.isnan(r.today["side_setback_ft"]).all()
