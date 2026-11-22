"""These tests check the "no per-lot cap" encoding (STATUS V11c team-lead answers 1).

A zoning-rules row may cite `per_lot_cap: none` with a quote; density x lot area then
sets the units, bounded by every other cited limit, while NOT FOUND stays NOT FOUND.
Session V11d (WP1) made them; every district and number here is synthetic.
"""

import copy
import datetime as dt
from dataclasses import replace
from pathlib import Path
from types import ModuleType, SimpleNamespace
from typing import Any

import numpy as np
import pytest
from b2p.baseline_build import _cited_count, district_values
from b2p.eligibility import eligibility
from b2p.envelope import LIMITS, default_settings, fit
from b2p.scenario import BaselineRow, BaselineValue, resolve
from pydantic import ValidationError
from synth_script import load_script
from test_baseline_jurisdiction import CITE, cited, planted, row
from test_eligibility import parcels
from test_not_found_missing import params, switched

zr: ModuleType = load_script("zoning-rules")
URL = "https://example.org/synthetic-code"
QUOTE = "Max. density 20 units per acre (synthetic quote; no dwelling count per lot)"


def rule(**changes: Any) -> dict[str, Any]:
    body: dict[str, Any] = {
        "status": "cited",
        "value": QUOTE,
        "per_lot_cap": "none",
        "section": "Sec. 1 Table 1 (synthetic)",
        "url": URL,
        "access_date": dt.date(2026, 11, 15),
    }
    return body | changes


# rules.yaml schema -----------------------------------------------------------------


def test_a_cited_no_cap_row_with_a_quote_reads() -> None:
    got = zr.Rule.model_validate(rule())
    assert got.per_lot_cap == "none" and got.number is None and got.value == QUOTE


@pytest.mark.parametrize(
    "changes",
    [
        {"number": 4.0, "value": "4"},  # never a number beside "none"
        {"per_lot_cap": "unlimited"},  # the only word is none
        {"value": None},  # the quote is required
        {"section": None},
    ],
)
def test_a_no_cap_row_without_a_quote_or_with_a_number_is_refused(
    changes: dict[str, Any],
) -> None:
    with pytest.raises(ValidationError):
        zr.Rule.model_validate(rule(**changes))


def test_a_not_found_row_cannot_say_no_cap() -> None:
    body = {"status": "NOT FOUND", "reason": "silent", "per_lot_cap": "none"}
    with pytest.raises(ValidationError):
        zr.Rule.model_validate(body)


def _district(**fields: dict[str, Any]) -> dict[str, Any]:
    out = {n: {"status": "NOT FOUND", "reason": "synthetic"} for n in zr.FIELDS}
    out["adu_status"] = rule(value="allowed", per_lot_cap=None)
    out |= fields
    return {
        "jurisdiction": "0103",
        "district": "X",
        "name": "Synthetic",
        "zone_codes": ["X"],
        "code_version": "synthetic",
        "fields": out,
    }


def test_no_cap_is_refused_on_any_field_but_max_units_by_right() -> None:
    zr.District.model_validate(_district(max_units_by_right=rule()))
    with pytest.raises(ValidationError, match="per_lot_cap"):
        zr.District.model_validate(_district(lot_coverage_max=rule()))


def test_the_layer_table_carries_the_no_cap_column() -> None:
    d = zr.District.model_validate(_district(max_units_by_right=rule()))
    table = SimpleNamespace(districts=[d])
    rows = zr.rule_rows(table).to_pylist()
    got = {r["field"]: r["per_lot_cap"] for r in rows}
    assert got["max_units_by_right"] == "none"
    assert got["lot_coverage_max"] is None


# baseline_build ------------------------------------------------------------------


def _fields(cap: Any) -> dict[str, Any]:
    d = zr.District.model_validate(_district(max_units_by_right=cap))
    return d


def test_baseline_build_writes_no_cap_as_cited_with_no_value_and_the_flag() -> None:
    d = _fields(rule())
    got = district_values(d, "multifamily")["max_units_by_right"]
    assert got["value"] is None
    assert got["per_lot_cap"] == "none"
    assert got["source"]["kind"] == "citation"
    assert QUOTE in got["source"]["note"]
    assert "NOT FOUND" not in got["source"]["note"]
    BaselineValue.model_validate(got)  # the table schema accepts it
    assert _cited_count(district_values(d, "multifamily")) >= 1


def test_baseline_build_keeps_a_numeric_cap_and_not_found() -> None:
    capped = rule(value="4", number=4.0, per_lot_cap=None)
    got = district_values(_fields(capped), "multifamily")["max_units_by_right"]
    assert got["value"] == 4.0 and "per_lot_cap" not in got
    silent = {"status": "NOT FOUND", "reason": "code silent"}
    got = district_values(_fields(silent), "multifamily")["max_units_by_right"]
    assert got["value"] is None and got["source"]["kind"] == "not_found"
    assert "per_lot_cap" not in got


# BaselineValue / BaselineRow schema -------------------------------------------------

NONE_CAP = {
    "value": None,
    "per_lot_cap": "none",
    "source": {"kind": "citation", "district": "X 1", "note": QUOTE, **CITE},
}


@pytest.mark.parametrize(
    "bad",
    [
        NONE_CAP | {"value": 4.0},
        NONE_CAP | {"source": {"kind": "not_found", "note": "NOT FOUND: x"}},
        NONE_CAP
        | {
            "source": {
                "kind": "proxy",
                "note": "p",
                "rows": 2,
                "jurisdictions": ["11-A", "11-B"],
            }
        },
    ],
)
def test_no_cap_needs_a_cited_source_and_no_value(bad: dict[str, Any]) -> None:
    with pytest.raises(ValidationError):
        BaselineValue.model_validate(bad)


def test_no_cap_only_on_the_per_lot_unit_cap_key() -> None:
    body = row("11-A", "allowed", cls="multifamily")
    BaselineRow.model_validate(body | {"max_units_by_right": NONE_CAP})
    with pytest.raises(ValidationError, match="per_lot_cap"):
        BaselineRow.model_validate(body | {"lot_coverage_max": NONE_CAP})


# engine: capped, uncapped, NOT FOUND; the other bounds still bind ------------------

JURS = [
    ("11-A", 11, "1200001"),  # numeric cap 6
    ("11-B", 11, "1200002"),  # no per-lot cap
    ("11-C", 11, "1200003"),  # cap NOT FOUND
    ("11-D", 11, "1200004"),  # no per-lot cap, coverage 0.1 binds
    ("11-E", 11, "1200005"),  # no per-lot cap, density NOT FOUND
]
NF = {"value": None, "source": {"kind": "not_found", "note": "NOT FOUND: planted"}}


def engine_table() -> Any:
    def r(jur: str, **keys: Any) -> dict[str, Any]:
        return row(jur, "not allowed", cls="multifamily") | keys

    rows = [
        r("11-A", max_units_by_right=cited(6.0)),
        r("11-B", max_units_by_right=copy.deepcopy(NONE_CAP)),
        r("11-C", max_units_by_right=copy.deepcopy(NF)),
        r(
            "11-D",
            max_units_by_right=copy.deepcopy(NONE_CAP),
            lot_coverage_max=cited(0.1),
        ),
        r(
            "11-E",
            max_units_by_right=copy.deepcopy(NONE_CAP),
            min_lot_per_unit_sqft=copy.deepcopy(NF),
        ),
    ]
    return planted(rows, JURS)


# Lot 40,000 sq ft at 4,000 sq ft per unit: density 10; coverage 0.5 x 2 stories at
# 1,000 sq ft per unit: volume 40; small_apartments needs 5 to 9 units.
LOTS = [
    ("1200001", 40000.0),  # cap 6 binds
    ("1200002", 32000.0),  # density 8 binds
    ("1200002", 80000.0),  # density 20, option max 9 binds
    ("1200003", 40000.0),  # NOT FOUND cap: missing input
    ("1200004", 32000.0),  # volume 32000 x 0.1 x 2 / 1000 = 6.4 -> 6 binds
    ("1200005", 40000.0),  # density NOT FOUND: missing input
]


def engine_parcels() -> Any:
    return parcels(
        *(
            {"zoning_class": "multifamily", "place_geoid": p, "lot_sqft": lot}
            for p, lot in LOTS
        )
    )


def test_resolve_marks_no_cap_known_and_not_found_not_found() -> None:
    r = resolve(None, engine_table(), engine_parcels())
    nf = r.today_not_found["max_units_by_right"]
    assert list(nf) == [False, False, False, True, False, False]
    cap = r.today["max_units_by_right"]
    assert cap[0] == 6.0 and np.isnan(cap[1]) and np.isnan(cap[3])


def test_no_cap_lets_density_govern_bounded_by_every_other_limit() -> None:
    table = engine_parcels()
    r = resolve(None, engine_table(), table)
    result = eligibility(r, table, "today", switched(True))["small_apartments"]
    assert list(result.status) == [
        "eligible",
        "eligible",
        "eligible",
        "missing_inputs",
        "eligible",
        "missing_inputs",
    ]
    assert "baseline max_units_by_right NOT FOUND" in result.missing[3][0]
    assert any("min_lot_per_unit_sqft NOT FOUND" in m for m in result.missing[5])
    got = fit("small_apartments", r.today, table, params())
    ok = [0, 1, 2, 4]
    assert [int(u) for u in got.units[ok]] == [6, 8, 9, 6]
    assert [LIMITS[i] for i in got.limit[ok]] == [
        "cap",
        "density",
        "option_max",
        "volume",
    ]


def test_duplex_on_a_no_cap_lot_is_allowed_not_refused() -> None:
    # A per-lot cap of 1 refuses the duplex; no cap allows it (density 8 here).
    table = engine_parcels()
    r = resolve(None, engine_table(), table)
    result = eligibility(r, table, "today", switched(True))["duplex"]
    assert result.status[1] == "eligible"


# WP1 fix (lead check 8d73e23): exact floor at whole units, blank quote refused -----


def test_a_blank_quote_is_refused_for_no_cap() -> None:
    with pytest.raises(ValidationError, match="quote"):
        zr.Rule.model_validate(rule(value="   "))


def _density_lot(du_per_acre: float, lot_sqft: float) -> int:
    """Units of small_apartments on one lot of a no-cap district whose cited max
    density is du_per_acre (min lot per unit from baseline_build, as the real table)."""
    density = rule(
        value=f"{du_per_acre:g}",
        number=du_per_acre,
        unit="units/acre",
        per_lot_cap=None,
    )
    d = zr.District.model_validate(
        _district(max_units_by_right=rule(), max_density=density)
    )
    per_unit = district_values(d, "multifamily")["min_lot_per_unit_sqft"]
    body = row("11-B", "not allowed", cls="multifamily") | {
        "max_units_by_right": copy.deepcopy(NONE_CAP),
        "min_lot_per_unit_sqft": per_unit,
        "lot_coverage_max": cited(1.0),
        "height_max_stories": cited(10.0),
    }
    t = planted([body], [("11-B", 11, "1200002")])
    table = parcels(
        {"zoning_class": "multifamily", "place_geoid": "1200002", "lot_sqft": lot_sqft}
    )
    r = resolve(None, t, table)
    base = default_settings()
    cfg = replace(base, max_units={o: float("inf") for o in base.max_units})
    got = fit("small_apartments", r.today, table, params(), cfg)
    return int(got.units[0])


def test_min_lot_per_unit_is_the_exact_quotient_of_the_cited_density() -> None:
    density = rule(value="14", number=14.0, unit="units/acre", per_lot_cap=None)
    d = zr.District.model_validate(_district(max_density=density))
    got = district_values(d, "multifamily")["min_lot_per_unit_sqft"]["value"]
    assert got == 43_560.0 / 14.0  # never rounded to 4 dp (3111.4286 floors 14 to 13)


@pytest.mark.parametrize(
    ("du", "lot", "units"),
    [
        (14.0, 43_560.0, 14),  # exact whole units: 14 du/acre on 1 acre
        (7.0, 43_560.0, 7),
        (12.0, 43_560.0, 12),
        (14.0, 43_000.0, 13),  # 13.82 floors down (kills 43,560 -> 43,000)
        (14.0, 43_559.0, 13),  # 13.9997 floors down, never rounds up
        (10.0, 37_026.0, 8),  # 8.5 floors to 8 (kills floor -> round)
        (10.0, 39_204.0, 9),  # exactly 9
    ],
)
def test_density_times_lot_area_floors_exactly(
    du: float, lot: float, units: int
) -> None:
    assert _density_lot(du, lot) == units


# WP2: the real rules table (Municode read 2026-11-15) ------------------------------

NO_CAP_DISTRICTS = [
    ("0103", "RMF-8"),
    ("0103", "U9"),
    ("0103", "OF"),
    ("0100", "R-2"),
    ("0101", "CBD"),
    ("0101", "CI"),
    ("0101", "RMF-8"),
]


def _real() -> dict[tuple[str, str], Any]:
    root = Path(__file__).resolve().parents[2] / "layers"
    table = zr.read_table(
        root / "zoning-rules" / "rules.yaml", root / "zoning-verified" / "classes.yaml"
    )
    return {(d.jurisdiction, d.district): d for d in table.districts}


def test_real_no_cap_districts_carry_a_quote_and_no_number() -> None:
    real = _real()
    for key in NO_CAP_DISTRICTS:
        r = real[key].fields["max_units_by_right"]
        assert r.per_lot_cap == "none", key
        assert r.number is None and r.status == "cited", key
        assert '"' in r.value and "density" in r.value.lower(), key
        assert real[key].fields["max_density"].status == "cited", key


def test_real_one_unit_only_where_the_definition_says_one_dwelling_unit() -> None:
    real = _real()
    for key, words in (
        (("0103", "SF"), "consisting of one dwelling unit"),
        (("0101", "RSF-3"), "not more than one dwelling unit"),
        (("0100", "R-1a"), "only one (1) dwelling unit shall be allowed on the lot"),
    ):
        r = real[key].fields["max_units_by_right"]
        assert r.number == 1.0 and r.per_lot_cap is None, key
        assert words in (r.note or ""), key
        sections = ("Sec. 30-2.1", "Sec. 10.2", "Sec. 407.01")
        assert any(s in r.section for s in sections), key


def test_real_silent_or_per_building_districts_stay_not_found() -> None:
    real = _real()
    for key in (("0100", "RP"), ("0103", "RC"), ("0103", "W")):
        r = real[key].fields["max_units_by_right"]
        assert r.status == "NOT FOUND" and r.per_lot_cap is None, key
    pd = [d for k, d in real.items() if k[1] in ("PD", "PUD")]
    assert pd and all(d.fields["max_units_by_right"].status == "NOT FOUND" for d in pd)


def test_real_baseline_rows_of_no_cap_districts_are_known_not_not_found() -> None:
    from b2p.scenario import load_baseline

    root = Path(__file__).resolve().parents[2]
    t = load_baseline(root / "assumptions" / "baseline-zoning.yaml")
    got = {(r.jurisdiction[3:], r.district): r.max_units_by_right for r in t.rows}
    picked = [k for k in NO_CAP_DISTRICTS if k in got]
    assert picked, "no picked no-cap district"
    for key in picked:
        v = got[key]
        assert v.per_lot_cap == "none" and v.value is None, key
        assert v.source.kind == "citation", key


SETBACK_LABEL = "setbacks bound the footprint only where"


def test_the_envelope_and_the_layer_say_where_setbacks_are_modelled() -> None:
    # STATUS "V11d WP1 checks" labelled setbacks unmodelled; V11e models them where
    # the lot shape and the three setbacks are known, and both labels say so.
    from b2p import envelope

    assert any(t.startswith(SETBACK_LABEL) for t in envelope.KNOWN_LIMITS)
    root = Path(__file__).resolve().parents[2]
    import yaml

    manifest = yaml.safe_load(
        (root / "layers" / "zoning-rules" / "manifest.yaml").read_text()
    )
    assert any(SETBACK_LABEL in item for item in manifest["known_limits"])


def test_gainesville_no_cap_rows_note_the_per_building_limit_near_single_family() -> (
    None
):
    # Sec. 30-4.8(D)(1) caps units per building within 100 ft of SF, U1 or historic
    # districts: a per-building rule, so per_lot_cap stays none, with the note.
    real = _real()
    for dist in ("RMF-8", "U9", "OF"):
        r = real[("0103", dist)].fields["max_units_by_right"]
        assert r.per_lot_cap == "none", dist
        assert "Sec. 30-4.8(D)(1)" in (r.note or ""), dist
        assert "no more than six dwelling units per building" in (r.note or ""), dist


# WP4: a parcel's own zoning-code row wins over the D-1.40 class pick ---------------


def _code_table(code_rows: list[dict[str, Any]]) -> Any:
    from b2p.scenario import BaselineTable

    t = planted(
        [
            row("11-A", "not allowed", cls="mixed")
            | {"district": "U9", "zone_codes": ["AU9"]}
        ],
        [("11-A", 11, "1200001")],
    )
    data = t.model_dump(mode="json")
    data["jurisdictions"][0]["zone_codes"] = ["AU9", "AU6", "AX"]
    data["code_rows"] = code_rows
    return BaselineTable.model_validate(data)


def coded(*rows: dict[str, Any]) -> Any:
    """parcels() with a zoning_code column (parcels() keeps only its default keys)."""
    import pyarrow as pa

    table = parcels(*({k: v for k, v in r.items() if k != "zoning_code"} for r in rows))
    codes = pa.array([r.get("zoning_code") for r in rows], pa.string())
    return table.append_column("zoning_code", codes)


def _u6(**keys: Any) -> dict[str, Any]:
    return (
        row("11-A", "not allowed", cls="mixed")
        | {"district": "U6", "zone_codes": ["AU6"], "zone_code": "AU6"}
        | keys
    )


def test_a_parcel_uses_its_own_code_row_and_others_the_class_pick() -> None:
    # Class pick (U9 stand-in): 4,000 sq ft per unit; U6's own row: 43,560 / 50.
    t = _code_table([_u6(min_lot_per_unit_sqft=cited(43_560.0 / 50.0))])
    table = coded(
        *(
            {"zoning_class": "mixed", "place_geoid": "1200001", "zoning_code": c}
            for c in ("AU6", "AU9", "AX")
        ),
        {
            "zoning_class": "single_family",
            "place_geoid": "1200001",
            "zoning_code": "AU6",
        },
    )
    r = resolve(None, t, table)
    got = r.today["min_lot_per_unit_sqft"]
    assert got[0] == 43_560.0 / 50.0  # own row: density 50
    assert got[1] == 4000.0 and got[2] == 4000.0  # no own row: the class pick
    assert r.today_not_found["min_lot_per_unit_sqft"][3]  # class differs: no row
    dens = r.today["max_density_du_per_acre"]
    assert abs(dens[0] - 50.0) < 1e-9


def test_a_code_row_not_found_value_still_takes_the_class_proxy() -> None:
    # D-1.40 order holds inside a code row: own value, else class PROXY, else NOT FOUND.
    t = _code_table([_u6(lot_coverage_max=copy.deepcopy(NF))])
    table = coded(
        {"zoning_class": "mixed", "place_geoid": "1200001", "zoning_code": "AU6"}
    )
    r = resolve(None, t, table)
    assert r.today_not_found["lot_coverage_max"][0]  # planted proxy is NOT FOUND


@pytest.mark.parametrize(
    "bad",
    [
        lambda: _u6(zone_code=None),  # a code row needs its code
        lambda: _u6(zone_code="AZZ"),  # not a code of its jurisdiction
        lambda: _u6(jurisdiction="11-B"),  # unknown jurisdiction
    ],
)
def test_a_code_row_must_name_a_listed_code_of_its_jurisdiction(bad: Any) -> None:
    with pytest.raises(ValidationError):
        _code_table([bad()])


def test_two_code_rows_for_one_code_are_refused() -> None:
    with pytest.raises(ValidationError, match="code"):
        _code_table([_u6(), _u6()])


def test_a_table_without_code_rows_dumps_as_before() -> None:
    t = planted([row("11-A", "allowed")], [("11-A", 11, "1200001")])
    dumped = t.model_dump(mode="json")
    assert "code_rows" not in dumped
    assert all("zone_code" not in r for r in dumped["rows"])


def test_real_gainesville_u6_parcel_uses_density_50_not_100() -> None:
    from b2p.scenario import load_baseline

    root = Path(__file__).resolve().parents[2]
    t = load_baseline(root / "assumptions" / "baseline-zoning.yaml")
    table = coded(
        *(
            {"zoning_class": "mixed", "place_geoid": "1225175", "zoning_code": c}
            for c in ("0103U6", "0103U9", "0103U4", "0103DT", "0103MU1", "0103OR")
        ),
        {
            "zoning_class": "commercial",
            "place_geoid": "1225175",
            "zoning_code": "0103CP",
        },
    )
    r = resolve(None, t, table)
    dens = [round(float(x), 6) for x in r.today["max_density_du_per_acre"]]
    assert dens[:6] == [50.0, 100.0, 20.0, 150.0, 30.0, 20.0]
    assert dens[6] == 20.0  # CP has no own row: the commercial pick (OF, 20)
    nf = r.today_not_found["max_units_by_right"]
    assert not nf[:6].any()


def test_a_class_or_row_override_also_sets_the_code_rows() -> None:
    t = _code_table([_u6(min_lot_per_unit_sqft=cited(43_560.0 / 50.0))])
    table = coded(
        {"zoning_class": "mixed", "place_geoid": "1200001", "zoning_code": "AU6"},
        {"zoning_class": "mixed", "place_geoid": "1200001", "zoning_code": "AU9"},
    )
    for key in ("mixed", "11-A:mixed"):
        o = t.with_overrides({key: {"lot_coverage_max": 0.3}})
        got = resolve(None, o, table).today["lot_coverage_max"]
        assert list(got) == [0.3, 0.3], key


# WP4 part 2: Gainesville RMF-5/6/7, U3, U2 own rows; the class pick labelled PROXY --


def _gainesville(*codes: tuple[str, str]) -> Any:
    from b2p.scenario import load_baseline

    root = Path(__file__).resolve().parents[2]
    t = load_baseline(root / "assumptions" / "baseline-zoning.yaml")
    table = coded(
        *(
            {"zoning_class": cls, "place_geoid": "1225175", "zoning_code": code}
            for code, cls in codes
        )
    )
    return t, table, resolve(None, t, table)


def test_real_rmf_and_u3_parcels_use_their_own_density() -> None:
    codes = ("0103RMF5", "0103RMF6", "0103RMF7", "0103RMF8", "0103U3")
    _, _, r = _gainesville(*((c, "multifamily") for c in codes))
    dens = [round(float(x), 6) for x in r.today["max_density_du_per_acre"]]
    assert dens == [12.0, 10.0, 14.0, 20.0, 20.0]
    assert not r.today_not_found["max_units_by_right"].any()


def test_real_u2_cap_is_not_found_not_the_rmf8_pick() -> None:
    # Table V-1: small-scale multi-family (2 to 4 per building) and attached dwellings
    # are P in U2, the multi-family dwelling is not: a per-building count, so the
    # per-lot cap is NOT FOUND (as RC), never the RMF-8 pick (no per-lot cap).
    _, _, r = _gainesville(("0103U2", "multifamily"), ("0103RMF8", "multifamily"))
    assert list(r.today_not_found["max_units_by_right"]) == [True, False]
    assert bool(r.today["approval_by_right"][0])
    assert abs(float(r.today["max_density_du_per_acre"][0]) - 15.0) < 1e-9


def test_class_pick_values_are_labelled_proxy_with_the_picked_row() -> None:
    from b2p.scenario import CITATION, PROXY

    t = _code_table([_u6(min_lot_per_unit_sqft=cited(43_560.0 / 50.0))])
    table = coded(
        *(
            {"zoning_class": "mixed", "place_geoid": "1200001", "zoning_code": c}
            for c in ("AU9", "AU6", "AX", None)
        )
    )
    r = resolve(None, t, table)
    assert r.sources is not None
    kinds = list(r.sources.kind("min_lot_per_unit_sqft"))
    # The picked district's own code and a code row are citations; another code of
    # the class, or no code, takes the pick: PROXY.
    assert kinds == [CITATION, CITATION, PROXY, PROXY]
    label = r.sources.label("min_lot_per_unit_sqft", 2)
    assert "PROXY" in label and "U9" in label and "class pick" in label
    assert r.sources.label("min_lot_per_unit_sqft", 0) == "citation"
    summary = r.sources.pick_summary()
    assert summary == [
        {
            "jurisdiction": "11-A",
            "zoning_class": "mixed",
            "picked_district": "U9",
            "own_district": 1,
            "own_code_rows": 1,
            "class_pick_proxy": 2,
        }
    ]


# Final fixes: U2 per-building maximum; proxy_flag carries the class pick -------------


def test_a_per_building_max_needs_a_quote_and_only_on_max_units_by_right() -> None:
    nf_rule = {"status": "NOT FOUND", "reason": 'Table: "2-4 units per building"'}
    got = zr.Rule.model_validate(nf_rule | {"per_building_max": 4.0})
    assert got.per_building_max == 4.0
    with pytest.raises(ValidationError, match="quote"):
        zr.Rule.model_validate(
            {"status": "NOT FOUND", "reason": "no quote", "per_building_max": 4.0}
        )
    with pytest.raises(ValidationError):
        zr.Rule.model_validate(nf_rule | {"per_building_max": 0.0})
    with pytest.raises(ValidationError, match="per_building_max"):
        zr.District.model_validate(
            _district(lot_coverage_max=nf_rule | {"per_building_max": 4.0})
        )


def test_real_u2_five_plus_options_are_not_allowed_smaller_stay_missing() -> None:
    t, table, r = _gainesville(("0103U2", "multifamily"), ("0103RMF8", "multifamily"))
    assert float(r.today["max_units_per_building"][0]) == 4.0
    assert np.isnan(r.today["max_units_per_building"][1])
    res = eligibility(r, table, "today", switched(True))
    for option in ("small_apartments", "transit_multifamily"):
        assert res[option].status[0] == "not_allowed", option
        assert "at most 4 units per building" in res[option].reason[0], option
    for option in ("duplex", "triplex_fourplex"):  # 2 to 4 per building: P
        assert res[option].status[0] == "missing_inputs", option
    assert res["townhouse"].status[0] == "missing_inputs"  # attached: own limit 6


def test_proxy_flag_carries_the_class_pick() -> None:
    t = _code_table([_u6(min_lot_per_unit_sqft=cited(43_560.0 / 50.0))])
    table = coded(
        *(
            {"zoning_class": "mixed", "place_geoid": "1200001", "zoning_code": c}
            for c in ("AU9", "AU6", "AX")
        )
    )
    res = eligibility(resolve(None, t, table), table, "today", switched(True))
    assert list(res["duplex"].proxy_flag) == [False, False, True]
