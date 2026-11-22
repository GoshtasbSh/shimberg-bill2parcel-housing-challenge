# These tests check the Alachua fee rows the team lead decided on 2026-11-16 (V11e
# WP2c, STATUS "Alachua fees decided"): no school impact fee is levied countywide
# (inferred from the official list of county impact fees), Gainesville levies no
# mobility fee on a single-family home, and the City of Alachua's transportation,
# parks and other fees stay NOT FOUND. Session V11e made them from the real layer.
from synth import REAL_LAYERS
from test_layer_impact_fees import LAYER, fetch_module


def _group(jurisdiction: str, category: str) -> object:
    groups = fetch_module().read_table(REAL_LAYERS / LAYER / "fees.yaml")[1]
    found = [
        g for g in groups if g.jurisdiction == jurisdiction and g.category == category
    ]
    assert len(found) == 1, (jurisdiction, category)
    return found[0]


def test_the_school_fee_is_none_levied_from_the_county_list_of_fees() -> None:
    g = _group(
        "School Board of Alachua County (Alachua County Public Schools)", "school"
    )
    assert g.status == "none_levied" and g.applies_in == "countywide"
    assert set(g.amounts.values()) == {0}
    assert "the County imposes three impact fees" in g.quote
    assert "inferred from the official list of county impact fees" in g.note


def test_gainesville_levies_no_mobility_fee_on_a_single_family_home() -> None:
    g = _group("City of Gainesville", "mobility")
    assert g.status == "none_levied" and g.amounts == {"sf": 0}
    assert "does not require the payment of impact fees" in g.quote
    assert "negotiated per project (TMPA agreement)" in g.note


def test_city_of_alachua_transportation_parks_other_stay_not_found() -> None:
    g = _group("City of Alachua", "transportation_parks_other")
    assert g.status == "not_found"
    assert "no official schedule online" in g.null_reason
