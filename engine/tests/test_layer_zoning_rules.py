# These tests check the zoning-rules hand table (today's zoning, ADU and parking rules
# per Alachua jurisdiction x district, D-1.40, D-1.22, D-1.28) and its Parquet. Session
# V11a made them; refusal tests write a small synthetic rules.yaml into a copy of the
# layers folder, and the real-table tests read the committed table only.
import copy
import datetime as dt
from pathlib import Path
from types import ModuleType
from typing import Any

import pyarrow.parquet as pq
import pytest
import yaml
from b2p.registry import fetch_function, fetch_layer
from synth import copy_real_layers, layer_path
from synth_script import load_script

LAYER = "zoning-rules"
zr: ModuleType = load_script(LAYER)
URL = "https://example.org/synthetic-code"


@pytest.fixture(autouse=True)
def data(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    folder = tmp_path / "data"
    monkeypatch.setenv("B2P_DATA_DIR", str(folder))
    return folder


@pytest.fixture
def layers(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    folder = copy_real_layers(tmp_path / "layers")
    monkeypatch.setenv("B2P_LAYERS_DIR", str(folder))
    return folder


def cited(value: str = "12345", **changes: Any) -> dict[str, Any]:
    body: dict[str, Any] = {
        "status": "cited",
        "value": value,
        "section": "Sec. 1 (synthetic)",
        "url": URL,
        "access_date": dt.date(2026, 11, 7),
    }
    return body | changes


def missing(**changes: Any) -> dict[str, Any]:
    return {"status": "NOT FOUND", "reason": "synthetic: section not found"} | changes


def district(**changes: Any) -> dict[str, Any]:
    fields = {name: missing() for name in zr.FIELDS}
    fields["max_height"] = cited("35", unit="ft", number=35.0)
    fields["adu_status"] = cited("allowed with limits")
    body: dict[str, Any] = {
        "jurisdiction": "0103",
        "district": "SF",
        "name": "Synthetic single family",
        "zone_codes": ["SF"],
        "code_version": "synthetic code version",
        "fields": fields,
    }
    return body | changes


def table(districts: list[dict[str, Any]], **changes: Any) -> dict[str, Any]:
    body: dict[str, Any] = {
        "researched_on": dt.date(2026, 11, 5),
        "checked_on": dt.date(2026, 11, 7),
        "jurisdictions": [],
        "districts": districts,
    }
    return body | changes


def write(layers: Path, body: dict[str, Any]) -> Path:
    path = layers / LAYER / "rules.yaml"
    path.write_text(
        "# Synthetic rules table.\n" + yaml.safe_dump(body), encoding="utf-8"
    )
    return path


def read(layers: Path, body: dict[str, Any]) -> Any:
    return zr.read_table(
        write(layers, body), layers / "zoning-verified" / "classes.yaml"
    )


def with_field(name: str, value: dict[str, Any]) -> dict[str, Any]:
    d = district()
    d["fields"] = copy.deepcopy(d["fields"]) | {name: value}
    return d


def test_a_valid_synthetic_district_reads(layers: Path) -> None:
    got = read(layers, table([district()]))
    assert got.districts[0].fields["max_height"].number == 35.0


@pytest.mark.parametrize("drop", ["section", "url", "access_date", "value"])
def test_a_cited_value_without_section_url_or_date_is_refused(
    layers: Path, drop: str
) -> None:
    rule = cited()
    del rule[drop]
    with pytest.raises(ValueError, match="cited value needs"):
        read(layers, table([with_field("min_lot_size", rule)]))


def test_an_adu_status_outside_the_four_words_is_refused(layers: Path) -> None:
    with pytest.raises(ValueError, match="adu_status"):
        read(layers, table([with_field("adu_status", cited("permitted"))]))


def test_a_not_found_field_with_a_value_is_refused(layers: Path) -> None:
    with pytest.raises(ValueError, match="NOT FOUND field has no value"):
        read(layers, table([with_field("parking_sf", missing(value="2"))]))


def test_a_not_found_field_needs_a_reason(layers: Path) -> None:
    with pytest.raises(ValueError, match="needs a reason"):
        read(layers, table([with_field("parking_sf", {"status": "NOT FOUND"})]))


def test_a_number_that_differs_from_the_value_is_refused(layers: Path) -> None:
    with pytest.raises(ValueError, match="is not value"):
        read(layers, table([with_field("max_height", cited("35", number=40.0))]))


def test_an_unknown_jurisdiction_is_refused(layers: Path) -> None:
    with pytest.raises(ValueError, match="unknown jurisdiction"):
        read(layers, table([district(jurisdiction="0199")]))


def test_a_duplicate_district_is_refused(layers: Path) -> None:
    with pytest.raises(ValueError, match="appears twice"):
        read(layers, table([district(), district(zone_codes=[])]))


def test_a_zone_code_joined_by_two_districts_is_refused(layers: Path) -> None:
    with pytest.raises(ValueError, match="joined by two districts"):
        read(layers, table([district(), district(district="SF2")]))


def test_a_zone_code_missing_from_zoning_verified_is_refused(layers: Path) -> None:
    with pytest.raises(ValueError, match="not in zoning-verified"):
        read(layers, table([district(zone_codes=["NOPE"])]))


def test_a_missing_field_is_refused(layers: Path) -> None:
    d = district()
    del d["fields"]["parking_mf"]
    with pytest.raises(ValueError, match="missing"):
        read(layers, table([d]))


def test_an_unknown_field_is_refused(layers: Path) -> None:
    with pytest.raises(ValueError):
        read(layers, table([with_field("max_lot_coverage", cited())]))


def test_fetch_writes_one_row_per_zone_code_and_field(
    layers: Path, tmp_path: Path
) -> None:
    write(layers, table([district(), district(district="U1", zone_codes=[])]))
    out = tmp_path / "out"
    out.mkdir()
    snap = fetch_function(LAYER, layers)(out, [11])
    got = pq.read_table(out / "co_no=11" / "part.parquet")
    assert snap.date == dt.date(2026, 11, 7)
    assert got.num_rows == 2 * len(zr.FIELDS)
    codes = set(got["zone_code"].to_pylist())
    assert codes == {"0103SF", None}


def test_fetch_refuses_any_county_but_alachua(
    layers: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # Step 2 C: other counties only on the statewide server (rule A3)
    monkeypatch.delenv("B2P_STATEWIDE", raising=False)
    write(layers, table([district()]))
    with pytest.raises(ValueError, match="Alachua only"):
        fetch_function(LAYER, layers)(tmp_path, [11, 13])


def test_registry_fetch_writes_the_partition(layers: Path, data: Path) -> None:
    write(layers, table([district()]))
    fetch_layer(LAYER, [11], layers)
    part = layer_path(data, LAYER) / "co_no=11" / "part.parquet"
    assert pq.read_table(part).num_rows == len(zr.FIELDS)


# The committed table.
REAL = zr.read_table()


def _rules(jurisdiction: str, field: str) -> dict[str, Any]:
    return {
        d.district: d.fields[field]
        for d in REAL.districts
        if d.jurisdiction == jurisdiction
    }


def test_the_real_table_has_every_jurisdiction_and_sixteen_fields() -> None:
    assert {j.key for j in REAL.jurisdictions} == set(zr.JURISDICTIONS)
    assert len(REAL.districts) == 124
    # Sixteen required fields; V11e WP2b adds the optional sf_detached_by_right
    # (quoted where read: Gainesville U1 to U9 and DT, Table V-1).
    assert all(set(zr.FIELDS) <= set(d.fields) for d in REAL.districts)
    assert all(
        set(d.fields) - set(zr.FIELDS) <= set(zr.OPTIONAL_FIELDS)
        for d in REAL.districts
    )
    assert len(zr.FIELDS) == 16
    # V11e b1: the cited use-table option list, Newberry A only (Sec. 4.4.2, 4.4.4).
    listed = [(d.jurisdiction, d.district) for d in REAL.districts
              if "permitted_options" in d.fields]  # fmt: skip
    assert listed == [("0108", "A")]
    optional = sorted(
        d.district for d in REAL.districts if "sf_detached_by_right" in d.fields
    )
    # V11e WP3: Newberry A (Sec. 4.4.2 "Single-family dwellings.", helper H3c).
    assert optional == ["A", "DT", "U1", "U2", "U3", "U4", "U5", "U6", "U7", "U8", "U9"]


def test_the_real_table_joins_104_of_169_zoning_verified_codes() -> None:
    assert zr.join_coverage(REAL) == (104, 169)


def test_gainesville_u5_to_u7_keep_one_space_per_three_bedrooms() -> None:
    gnv = _rules("0103", "parking_sf")
    for transect in ("U5", "U6", "U7"):
        assert gnv[transect].value == "1 per 3 bedrooms (min, residential)"
        assert gnv[transect].section == "Sec. 30-4.15 A"
    assert gnv["SF"].value.startswith("0 minimum")


def test_a_zero_parking_minimum_appears_only_in_gainesville() -> None:
    for d in REAL.districts:
        for name in ("parking_sf", "parking_mf"):
            rule = d.fields[name]
            if rule.status == "cited" and (
                rule.value.startswith("0 ") or rule.value.startswith("none")
            ):
                assert d.jurisdiction == "0103", (d.jurisdiction, d.district)


def test_every_real_adu_status_is_one_of_the_four_words_or_not_found() -> None:
    for d in REAL.districts:
        rule = d.fields["adu_status"]
        assert rule.status == "NOT FOUND" or rule.value in zr.ADU_WORDS


def test_the_lead_corrected_rows_keep_their_corrected_status() -> None:
    assert _rules("0105", "adu_status")["IND"].value == "unknown"
    assert _rules("0105", "adu_status")["P/SP"].value == "unknown"
    newberry = _rules("0108", "adu_status")
    for name in ("RMH-P", "RMF-1", "RMF-2", "RO"):
        assert newberry[name].value == "not allowed"
        assert newberry[name].rechecked.startswith("not re-opened 2026-11-07")


def test_every_candidate_row_stays_not_found() -> None:
    rows = [
        r
        for d in REAL.districts
        for r in d.fields.values()
        if r.status == "NOT FOUND" and "CANDIDATE" in r.reason
    ]
    assert len(rows) == 18
    assert all(r.rechecked for r in rows)


# Session V11c: three keys read from the adopting codes on 2026-11-10; fix round on
# 2026-11-14 after the checker found values the sources do not give.
V11C_KEYS = ("max_units_by_right", "lot_coverage_max", "approval_by_right")
# Numeric per-lot caps the code states. V11d (STATUS V11c team-lead answers 2): one
# dwelling per lot where the code's definition of the only by-right dwelling use says
# one dwelling unit (Gainesville Sec. 30-2.1, City of Alachua Sec. 10.2).
V11C_UNIT_CAPS: dict[tuple[str, str], float] = {
    ("0103", "SF"): 1.0,
    ("0101", "RSF-3"): 1.0,
    ("0100", "R-1a"): 1.0,  # County Sec. 407.01 (V11d WP3 prep)
}
# Density-governed rows: cited quote, no number, per_lot_cap none (V11d, answers 1).
V11C_NO_CAP = {
    ("0103", "RMF-8"),
    ("0103", "U9"),
    ("0103", "OF"),
    ("0100", "R-2"),
    ("0101", "RMF-8"),
    ("0101", "CBD"),
    ("0101", "CI"),
}
# A use permission or a density on the minimum lot is not a dwelling count per lot.
V11C_UNIT_NOT_FOUND = {
    ("0103", "RC"),
    ("0103", "U2"),  # V11d WP4 part 2: units per building (Table V-1), as RC
    ("0103", "W"),
    ("0100", "RP"),
    ("0101", "A"),
    ("0101", "ILW"),
}
V11C_COVERAGE = {  # share of lot, from a row that covers residential buildings
    ("0103", "AGR"): 0.2,
    ("0100", "RP"): 0.2,
    ("0100", "A"): 0.2,
    ("0101", "RSF-3"): 0.4,
    ("0101", "RMF-8"): 0.75,
    ("0101", "CBD"): 1.0,
    ("0101", "CI"): 1.0,
    ("0101", "A"): 0.2,
    ("0101", "ILW"): 1.0,
}
V11C_BY_RIGHT = {
    ("0103", "SF"), ("0103", "RC"), ("0103", "RMF-8"), ("0103", "U9"),
    ("0103", "OF"), ("0103", "AGR"), ("0103", "W"), ("0100", "R-1a"), ("0100", "R-2"),
    ("0100", "RP"), ("0100", "A"), ("0101", "RSF-3"), ("0101", "RMF-8"),
    ("0101", "CBD"), ("0101", "CI"), ("0101", "A"),
}  # fmt: skip


def _by_key() -> dict[tuple[str, str], Any]:
    return {(d.jurisdiction, d.district): d for d in REAL.districts}


def test_v11c_unit_caps_are_cited_only_where_the_code_states_one() -> None:
    table = _by_key()
    for key, want in V11C_UNIT_CAPS.items():
        rule = table[key].fields["max_units_by_right"]
        assert rule.status == "cited" and rule.number == want, key
        assert rule.url and rule.section and rule.note, key
    for key in V11C_NO_CAP:
        rule = table[key].fields["max_units_by_right"]
        assert rule.status == "cited" and rule.number is None, key
        assert rule.per_lot_cap == "none", key
        assert "density" in (rule.note or "").lower(), key
    for key in V11C_UNIT_NOT_FOUND:
        rule = table[key].fields["max_units_by_right"]
        assert rule.status == "NOT FOUND" and rule.reason, key
    # V11e WP3 (quotes-helper.md H3a to H3e): agricultural districts quote a density
    # or a lot area per dwelling and no dwelling count per lot.
    for key in (("0100", "A"), ("0103", "AGR"), ("0105", "AG"), ("0108", "A"),
                ("0102", "A")):  # fmt: skip
        rule = table[key].fields["max_units_by_right"]
        assert rule.per_lot_cap == "none" and rule.number is None, key
        assert "density" in (rule.note or "").lower(), key


def test_v11c_coverage_is_never_a_nonresidential_row() -> None:
    table = _by_key()
    for key, want in V11C_COVERAGE.items():
        rule = table[key].fields["lot_coverage_max"]
        assert rule.status == "cited" and rule.number == want, key
        assert rule.access_date == dt.date(2026, 11, 10), key
    # Gainesville Table V-8 and V-5 print "Nonresidential building coverage" only, so
    # it is never read as a residential limit: V-8 rows stay NOT FOUND, and V11e WP3a
    # encodes the V-5 residential districts as a quoted "coverage: none".
    for dist in ("OF", "W", "U9"):
        assert table[("0103", dist)].fields["lot_coverage_max"].status == "NOT FOUND"
    for dist in ("SF", "RC", "RMF-8"):
        rule = table[("0103", dist)].fields["lot_coverage_max"]
        assert rule.coverage == "none" and rule.number is None, dist
        assert "Nonresidential building coverage" in str(rule.value), dist
    assert table[("0100", "R-1a")].fields["lot_coverage_max"].coverage == "none"
    # V11e WP3 (lead helper quote H2): Table 403.09.1 has no coverage row either.
    assert table[("0100", "R-2")].fields["lot_coverage_max"].coverage == "none"


def test_v11c_by_right_answers_and_the_rest_stay_not_found() -> None:
    table = _by_key()
    for key in V11C_BY_RIGHT:
        rule = table[key].fields["approval_by_right"]
        assert rule.status == "cited" and rule.value == "true", key
        assert rule.url and rule.section and rule.note, key
    for key in (("0100", "PD"), ("0103", "PD"), ("0101", "PD-R")):
        for name in V11C_KEYS:
            assert table[key].fields[name].status == "NOT FOUND", (key, name)
    other = table[("0100", "R-1b")].fields
    rest = [n for n in V11C_KEYS if n != "lot_coverage_max"]  # V11e WP3a: none
    assert all(other[n].status == "NOT FOUND" and other[n].reason for n in rest)
    cited = sum(
        d.fields[n].status == "cited" for d in REAL.districts for n in V11C_KEYS
    )
    # 7 density-only unit rows + 3 one-unit rows (V11d) + 9 coverage + 16 by-right,
    # plus V11d WP4: 9 Gainesville mixed districts with own cap and by-right answer,
    # and WP4 part 2: RMF-5, RMF-6, RMF-7, U3 (cap and by-right) and U2 (by-right)
    # V11e WP3a: 28 residential coverage rows, all NOT FOUND before: 20 quoted
    # "coverage: none" (Gainesville 7, County 6, High Springs 4, Archer 3) and 8
    # Newberry 40 percent rows (RSF 3, RSF/MH 3, RMF 2)
    # V11e WP3: County R-2, R-2a, R-3 coverage none (helper quote H2), 3 more.
    # V11e WP3 agricultural: 5 caps (per_lot_cap none), Newberry A coverage 0.2 and
    # by-right, Archer A coverage none: 8 more.
    assert cited == 7 + 3 + 9 + 16 + 9 + 9 + 4 + 5 + 28 + 3 + 8


def test_v11c_every_cited_note_quotes_the_code() -> None:
    for d in REAL.districts:
        for name in V11C_KEYS:
            rule = d.fields[name]
            if rule.status == "cited":
                note = rule.note or ""
                if "none" in (rule.per_lot_cap, rule.coverage):  # quote is the value
                    note = f"{rule.value} {note}"
                assert '"' in note or "derived" in note, (d.district, name)


def test_v11c_agr_sections_are_the_ones_that_hold_the_tables() -> None:
    agr = _by_key()[("0103", "AGR")].fields
    assert agr["lot_coverage_max"].section == "Sec. 30-4.24 Table V-10"
    assert agr["approval_by_right"].section == "Sec. 30-4.23 Table V-9"


def test_newberry_a_permits_an_adu_with_the_sec_4_2_4_2_quote() -> None:
    # V11e-fix item 3 (checker note): removing adu from the Newberry A use list must
    # fail a test. Sec. 4.2.4.2 lists district A among the ADU districts.
    (rule,) = [d.fields["permitted_options"] for d in REAL.districts
               if (d.jurisdiction, d.district) == ("0108", "A")]  # fmt: skip
    options = {o.strip() for o in str(rule.value).split(",")}
    assert options == {"single_family_detached", "adu"}
    assert "In the A, RSF, RSF/MH, RMH, PRRD, MU, PRD, and PD zoning districts" in (
        rule.note or ""
    )
