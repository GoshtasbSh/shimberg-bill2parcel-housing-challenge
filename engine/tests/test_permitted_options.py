# These tests check two V11e lead decisions of 2026-11-16 (STATUS "V11e b1 c1"):
# b1, a district's cited permitted_options (from its quoted use table) makes every
# other option not_allowed on the district's own parcels, with the section in the
# reason; c1, the row proxy_flag is set wherever an option reads a field whose value
# is a class PROXY fill. Session V11e made them; districts and lots are synthetic.
import datetime as dt
from typing import Any

import pytest
from b2p.baseline_build import district_values
from b2p.eligibility import eligibility
from b2p.scenario import resolve
from test_not_found_missing import switched
from test_per_lot_cap import _code_table, _district, _u6, coded, zr

URL = "https://example.org/synthetic-code"
LISTED = {
    "status": "cited",
    "value": "single_family_detached, adu",
    "section": "Sec. 4.4.2 (synthetic)",
    "url": URL,
    "access_date": dt.date(2026, 11, 16),
    "note": 'Quote: "3. Single-family dwellings." (synthetic)',
}
SRC = {"kind": "citation", "url": URL, "section": "Sec. 4.4.2 (synthetic)",
       "read_date": "2026-11-16", "district": "11-A U6",
       "note": 'quote: "3. Single-family dwellings."'}  # fmt: skip
PERMIT = {"options": ["adu", "single_family_detached"], "source": SRC}


def test_rules_yaml_reads_a_cited_option_list() -> None:
    d = zr.District.model_validate(_district(permitted_options=LISTED))
    got = district_values(d, "agricultural")["permitted_options"]
    assert got["options"] == ["adu", "single_family_detached"]
    assert got["source"]["kind"] == "citation"
    assert got["source"]["section"] == "Sec. 4.4.2 (synthetic)"
    plain = district_values(zr.District.model_validate(_district()), "agricultural")
    assert "permitted_options" not in plain  # no list: the row keeps its bytes


@pytest.mark.parametrize("value", ["duplexes", "single_family_detached, keep", ""])
def test_an_unknown_option_name_is_refused(value: str) -> None:
    with pytest.raises(ValueError):
        zr.District.model_validate(
            _district(permitted_options=LISTED | {"value": value})
        )


def _run(use: str, code: str = "AU6", **row: Any) -> Any:
    t = _code_table([_u6(**row)])
    table = coded(
        {"zoning_class": "mixed", "place_geoid": "1200001", "zoning_code": code,
         "use_code": use, "living_area": 0 if use == "000" else 1200},
    )  # fmt: skip
    r = resolve(None, t, table)
    return eligibility(r, table, "today", switched(True))


def test_an_option_outside_the_list_is_not_allowed_with_the_section() -> None:
    e = _run("001", permitted_options=PERMIT)
    for option in ("duplex", "triplex_fourplex", "townhouse", "small_apartments"):
        assert e[option].status[0] == "not_allowed", option
        assert e[option].reason[0] == (
            "use not permitted in district (Sec. 4.4.2 (synthetic))"
        )
    assert e["adu"].status[0] != "not_allowed" or "permitted" not in e["adu"].reason[0]


def test_a_listed_option_is_unchanged() -> None:
    with_list = _run("000", permitted_options=PERMIT)["single_family_detached"]
    without = _run("000")["single_family_detached"]
    assert with_list.status.tolist() == without.status.tolist()


def test_no_list_changes_nothing() -> None:
    a, b = _run("001"), _run("001", permitted_options=None)
    for option in a:
        assert a[option].status.tolist() == b[option].status.tolist(), option


def test_a_parcel_on_another_districts_class_pick_takes_no_list() -> None:
    # Own district only (like the setbacks): AX falls back to the class pick.
    e = _run("001", code="AX", permitted_options=PERMIT)
    assert "use not permitted" not in e["duplex"].reason[0]


def test_proxy_flag_marks_options_that_read_a_proxy_filled_field() -> None:
    # U6's own density is NOT FOUND, so the class PROXY fills it: the duplex reads
    # density and carries the flag; the ADU does not read density.
    t = _code_table(
        [
            _u6(
                min_lot_per_unit_sqft={
                    "value": None,
                    "source": {"kind": "not_found", "note": "NOT FOUND: planted"},
                }
            )
        ]
    )
    data = t.model_dump(mode="json")
    data["proxy"]["mixed"]["min_lot_per_unit_sqft"] = {
        "value": 217_800.0,
        "source": {
            "kind": "proxy",
            "note": "PROXY: planted class median",
            "low": 217_800.0,
            "high": 217_800.0,
            "rows": 2,
            "jurisdictions": ["11-A", "11-B"],
        },
    }
    t = type(t).model_validate(data)
    table = coded(
        {"zoning_class": "mixed", "place_geoid": "1200001", "zoning_code": "AU6",
         "use_code": "001", "living_area": 1200},
    )  # fmt: skip
    r = resolve(None, t, table)
    assert r.today["min_lot_per_unit_sqft"][0] == 217_800.0
    e = eligibility(r, table, "today", switched(True))
    assert bool(e["duplex"].proxy_flag[0]) is True
    assert bool(e["adu"].proxy_flag[0]) is False
    bill = eligibility(r, table, "bill", switched(True))
    assert bool(bill["duplex"].proxy_flag[0]) is True  # no rule touched it
