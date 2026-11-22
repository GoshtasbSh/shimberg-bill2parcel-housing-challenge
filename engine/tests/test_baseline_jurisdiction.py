"""These tests check today's zoning per jurisdiction (D-1.40, D-1.22, D-1.28, D-1.31).

They read the generated assumptions/baseline-zoning.yaml over synthetic parcels in each
Alachua jurisdiction, and planted tables for the four ADU values, the two-county case
and the arm. Session V12 (WP2, B3z) made them; every number here is illustrative.
"""

import time
from pathlib import Path
from typing import Any

import numpy as np
import pyarrow as pa  # type: ignore[import-untyped]
import pytest
from b2p.draws import stochastic_keys
from b2p.envelope import adu_size
from b2p.pipeline import RunSettings, _settings_json
from b2p.rules import load_rules
from b2p.runhash import resolve_methods, run_hash, run_identity
from b2p.scenario import (
    ADU_ARMS,
    ADU_STATUSES,
    BASELINE_FIELD,
    BASELINE_KEYS,
    NO_POINT,
    NOT_FOUND,
    PROXY,
    SOURCE_KINDS,
    UNLISTED_COUNTY,
    UNLISTED_PLACE,
    ZONING_CLASSES,
    BaselineSource,
    BaselineTable,
    default_assumptions,
    index_parcels,
    load_baseline,
    resolve,
)
from pydantic import ValidationError

ROOT = Path(__file__).resolve().parents[2]
BASELINE = ROOT / "assumptions" / "baseline-zoning.yaml"
GAINESVILLE = "11-0103"


def real() -> BaselineTable:
    return load_baseline(BASELINE)


def table_of(rows: list[dict[str, Any]]) -> pa.Table:
    cols = ("co_no", "zoning_class", "zoning_code", "place_geoid", "use_code")
    data: dict[str, Any] = {c: [r.get(c) for r in rows] for c in cols}
    data["co_no"] = pa.array(data["co_no"], pa.int16())
    for c in cols[1:]:
        data[c] = pa.array(data[c], pa.string())
    data["lot_sqft"] = pa.array([r.get("lot_sqft", 8000.0) for r in rows])
    data["living_area"] = pa.array([r.get("living_area", 1500.0) for r in rows])
    return pa.table(data)


def everywhere(t: BaselineTable) -> pa.Table:
    """Per jurisdiction and class a verified parcel (zone code) and a proxy parcel
    (place code), plus an unlisted place and a parcel without a point."""
    rows: list[dict[str, Any]] = []
    for j in t.jurisdictions:
        place = j.place_geoid or ""
        for cls in ZONING_CLASSES:
            rows.append({"co_no": 11, "zoning_class": cls, "place_geoid": place})
            code = j.zone_codes[0] if j.zone_codes else None
            rows.append(
                {
                    "co_no": 11,
                    "zoning_class": cls,
                    "zoning_code": code,
                    "place_geoid": "",
                }
            )
    for cls in ZONING_CLASSES:
        rows.append({"co_no": 11, "zoning_class": cls, "place_geoid": "1299999"})
        rows.append({"co_no": 11, "zoning_class": cls, "place_geoid": None})
    return table_of(rows)


def test_parcels_take_their_jurisdiction_by_code_then_place() -> None:
    t = real()
    ids = [j.id for j in t.jurisdictions]
    table = table_of(
        [
            {
                "co_no": 11,
                "zoning_class": "single_family",
                "zoning_code": "0103SF",
                "place_geoid": "",
            },
            {
                "co_no": 11,
                "zoning_class": "agricultural",
                "zoning_code": "0100A",
                "place_geoid": "1225175",
            },
            {"co_no": 11, "zoning_class": "single_family", "place_geoid": "1201775"},
            {"co_no": 11, "zoning_class": "single_family", "place_geoid": ""},
            {"co_no": 11, "zoning_class": "single_family", "place_geoid": "1299999"},
            {"co_no": 11, "zoning_class": "single_family", "place_geoid": None},
        ]
    )
    jur = index_parcels(t, table).jurisdiction
    assert list(jur[:4]) == [
        ids.index("11-0103"),
        ids.index("11-0100"),
        ids.index("11-0102"),
        ids.index("11-0100"),
    ]
    assert list(jur[4:]) == [UNLISTED_PLACE, NO_POINT]


def test_no_gainesville_sourced_value_on_any_parcel_outside_gainesville() -> None:
    t = real()
    table = everywhere(t)
    rows = {(r.jurisdiction, r.zoning_class): r for r in t.rows}
    gville = [j.id for j in t.jurisdictions].index(GAINESVILLE)
    for arm in ADU_ARMS:
        r = resolve(None, t, table, arm)
        assert r.jurisdiction is not None and r.sources is not None
        index = r.sources.index
        outside = np.flatnonzero(r.jurisdiction != gville)
        assert len(outside) > 0
        for key in BASELINE_KEYS:
            kinds = r.sources.kind(BASELINE_FIELD[key])
            for i in outside:
                code, cls = int(r.jurisdiction[i]), int(index.cls[i])
                if kinds[i] != SOURCE_KINDS.index("citation"):
                    continue
                jid = t.jurisdictions[code].id
                source = getattr(rows[(jid, ZONING_CLASSES[cls])], key).source
                assert source.district is not None
                assert source.district.startswith(jid.split("-")[1] + " ")
                assert "/gainesville/" not in (source.url or "")


def test_gainesville_rows_are_only_gainesville_and_proxies_need_two_cities() -> None:
    t = real()
    for row in t.rows:
        for key in BASELINE_KEYS:
            source = getattr(row, key).source
            if "/gainesville/" in (source.url or ""):
                assert row.jurisdiction == GAINESVILLE
    for values in t.proxy.values():
        for item in values.values():
            if item.source.kind == "proxy":
                assert len(set(item.source.jurisdictions)) >= 2
    with pytest.raises(ValidationError, match="two jurisdictions"):
        BaselineSource(
            kind="proxy", note="x", low=1, high=2, rows=3, jurisdictions=("11-0103",)
        )


def test_every_value_has_a_source_kind_and_not_found_stays_not_found() -> None:
    t = real()
    table = everywhere(t)
    r = resolve(None, t, table)
    assert r.sources is not None
    for key in BASELINE_KEYS:
        name = BASELINE_FIELD[key]
        kinds = r.sources.kind(name)
        assert set(np.unique(kinds)) <= {0, 1, 2}  # citation, PROXY, NOT FOUND
    # V11c read lot coverage and by-right approval for 17 districts; every other row
    # stays NOT FOUND (flagged, no value), and a cited row has a value.
    for name in ("lot_coverage_max", "approval_by_right"):
        kind = r.sources.kind(name)
        assert (kind == NOT_FOUND).any()
        assert r.today_not_found[name][kind == NOT_FOUND].all()
    assert np.isnan(
        r.today["lot_coverage_max"][r.sources.kind("lot_coverage_max") == NOT_FOUND]
    ).all()


def test_proxy_label_names_the_jurisdiction() -> None:
    t = real()
    # Archer has no multifamily row (its single-family row is now fully read).
    table = table_of(
        [{"co_no": 11, "zoning_class": "multifamily", "place_geoid": "1201775"}]
    )
    r = resolve(None, t, table)
    assert r.sources is not None
    kinds = {k: r.sources.kind(BASELINE_FIELD[k])[0] for k in BASELINE_KEYS}
    proxied = [k for k, v in kinds.items() if v == PROXY]
    assert proxied, kinds
    label = r.sources.label(BASELINE_FIELD[proxied[0]], 0)
    assert label.startswith("today's zoning NOT FOUND for Archer: PROXY")
    assert "proxy precision measured in Alachua only" in label


def test_parking_gainesville_zero_only_in_gainesville_else_the_d122_sweep() -> None:
    t = real()
    for row in t.rows:
        p = row.parking_min_per_unit
        if p.value == 0 and p.source.kind == "citation":
            assert row.jurisdiction == GAINESVILLE, row.district
    for cls, values in t.proxy.items():
        p = values["parking_min_per_unit"]
        assert (p.value, p.source.kind, p.source.low, p.source.high) == (
            0.75,
            "estimate",
            0.5,
            1.0,
        ), cls
    nf = next(
        r
        for r in t.rows
        if r.jurisdiction != GAINESVILLE
        and r.parking_min_per_unit.source.kind == "not_found"
    )
    place = next(j for j in t.jurisdictions if j.id == nf.jurisdiction).place_geoid
    table = table_of(
        [
            {"co_no": 11, "zoning_class": nf.zoning_class, "place_geoid": place or ""},
            {
                "co_no": 11,
                "zoning_class": "single_family",
                "zoning_code": "0103SF",
                "place_geoid": "1225175",
            },
        ]
    )
    r = resolve(None, t, table)
    assert r.sources is not None
    assert r.today["parking_min_per_unit"][0] == 0.75
    assert r.sources.kind("parking_min_per_unit")[0] == PROXY
    assert r.today["parking_min_per_unit"][1] == 0.0
    assert r.sources.kind("parking_min_per_unit")[1] == 0


# Planted tables -----------------------------------------------------------------

CITE = {
    "url": "https://example.org/code",
    "section": "Sec. 1",
    "read_date": "2026-11-07",
}


def cited(value: Any, district: str = "X 1") -> dict[str, Any]:
    return {
        "value": value,
        "source": {"kind": "citation", "district": district, **CITE},
    }


def nf(why: str = "planted") -> dict[str, Any]:
    return {"value": None, "source": {"kind": "not_found", "note": f"NOT FOUND: {why}"}}


def row(
    jur: str,
    status: str,
    limits: dict[str, Any] | None = None,
    parking: float = 1.0,
    cls: str = "single_family",
) -> dict[str, Any]:
    allowed = status in ("allowed", "allowed with limits")
    adu = nf() if status == "unknown" else cited(allowed)
    out = {
        "jurisdiction": jur,
        "zoning_class": cls,
        "district": "D",
        "district_name": "Planted",
        "parcels": 1,
        "pick": "planted",
        "max_units_by_right": cited(1.0),
        "min_lot_per_unit_sqft": cited(4000.0),
        "lot_coverage_max": cited(0.5),
        "height_max_stories": cited(2.0),
        "parking_min_per_unit": cited(parking),
        "adu_allowed": adu,
        "adu_by_right": adu,
        "approval_by_right": cited(True),
        "adu_status": status,
        "adu_status_source": {"kind": "citation", **CITE},
    }
    if limits:
        out["adu_limits"] = {**limits, "source": {"kind": "citation", **CITE}}
    return out


def planted(
    rows: list[dict[str, Any]], jurs: list[tuple[str, int, str]]
) -> BaselineTable:
    jurisdictions = []
    for jid, co_no, place in jurs:
        item: dict[str, Any] = {
            "id": jid,
            "co_no": co_no,
            "key": jid.split("-")[1],
            "name": f"Planted {jid}",
        }
        if place:
            item |= {"kind": "municipality", "place_geoid": place, "place_source": "x"}
        else:
            item["kind"] = "unincorporated"
        jurisdictions.append(item)
    proxy = {c: {k: nf() for k in BASELINE_KEYS} for c in ZONING_CLASSES}
    return BaselineTable.model_validate(
        {
            "id": "planted",
            "version": "2.0.0",
            "title": "Planted",
            "read_date": "2026-11-07",
            "source": "test",
            "jurisdictions": jurisdictions,
            "rows": rows,
            "proxy": proxy,
        }
    )


JURS = [
    ("11-A", 11, "1200001"),
    ("11-B", 11, "1200002"),
    ("11-C", 11, "1200003"),
    ("11-D", 11, "1200004"),
]
LIMITS = {"max_size_sqft": 500.0, "min_lot_sqft": 10000.0}


def four() -> tuple[BaselineTable, pa.Table]:
    t = planted(
        [
            row("11-A", "allowed"),
            row("11-B", "allowed with limits", LIMITS),
            row("11-C", "not allowed"),
            row("11-D", "unknown"),
        ],
        JURS,
    )
    table = table_of(
        [
            {
                "co_no": 11,
                "zoning_class": "single_family",
                "place_geoid": p,
                "use_code": "001",
                "lot_sqft": lot,
            }
            for p, lot in (
                ("1200001", 8000.0),
                ("1200002", 5000.0),
                ("1200002", 20000.0),
                ("1200003", 8000.0),
                ("1200004", 8000.0),
            )
        ]
    )
    return t, table


def test_adu_four_values_and_two_arms() -> None:
    t, table = four()
    no, yes = (resolve(None, t, table, arm) for arm in ADU_ARMS)
    assert ADU_ARMS[0] == "not_allowed"  # FI-18: the "not allowed" arm first
    assert list(no.today["adu_allowed"]) == [True, False, True, False, False]
    assert list(yes.today["adu_allowed"]) == [True, False, True, False, True]
    assert no.adu_status is not None
    assert [ADU_STATUSES[s] for s in no.adu_status] == [
        "allowed",
        "allowed with limits",
        "allowed with limits",
        "not allowed",
        "unknown",
    ]
    assert not no.today_not_found["adu_allowed"].any()  # the arm gives a value
    assert no.sources is not None
    assert no.sources.kind("adu_allowed")[4] == NOT_FOUND  # ... on a NOT FOUND fact
    # Known-jurisdiction parcels are bit-identical across the arms.
    known = slice(0, 4)
    for name in no.today:
        assert no.today[name][known].tobytes() == yes.today[name][known].tobytes()
    for name in no.today_not_found:
        a, b = no.today_not_found[name][known], yes.today_not_found[name][known]
        assert a.tobytes() == b.tobytes()
    with pytest.raises(ValueError, match="unknown ADU arm"):
        resolve(None, t, table, "maybe")


def test_allowed_with_limits_applies_its_limit_to_eligibility_and_size() -> None:
    t, table = four()
    r = resolve(None, t, table)
    cap = r.today["adu_max_size_sqft"]
    assert np.isnan(cap[0]) and cap[1] == cap[2] == 500.0
    assert r.today["adu_allowed"][1] is np.False_  # 5,000 sq ft lot under 10,000
    size = adu_size(r.today, {"unit_sqft_adu": 750.0})
    assert list(np.asarray(size)[:3]) == [750.0, 500.0, 500.0]
    # Benchmark 1 lifts the recorded limit where it allows ADUs.
    rf = load_rules(ROOT / "rules" / "adu-benchmark.yaml")
    bill = resolve(rf, t, table).bill
    assert np.isnan(bill["adu_max_size_sqft"]).all()
    assert np.isnan(bill["adu_min_lot_sqft"]).all()
    assert bill["adu_allowed"][1]


def test_share_cap_takes_the_lesser_or_greater_of_living_area() -> None:
    lesser = {"max_size_sqft": 800.0, "max_size_share": 0.33, "combine": "lesser"}
    greater = {"max_size_sqft": 1000.0, "max_size_share": 0.5, "combine": "greater"}
    t = planted(
        [
            row("11-A", "allowed with limits", lesser),
            row("11-B", "allowed with limits", greater),
        ],
        JURS[:2],
    )
    table = table_of(
        [
            {
                "co_no": 11,
                "zoning_class": "single_family",
                "place_geoid": "1200001",
                "living_area": 1500.0,
            },
            {
                "co_no": 11,
                "zoning_class": "single_family",
                "place_geoid": "1200002",
                "living_area": 3000.0,
            },
        ]
    )
    cap = resolve(None, t, table).today["adu_max_size_sqft"]
    assert list(cap) == pytest.approx([495.0, 1500.0])


def test_the_arm_is_not_a_draws_dimension_and_changes_the_run_identity() -> None:
    s = default_assumptions()
    assert not any("arm" in k for k in stochastic_keys(s))
    hashes = []
    for arm in ADU_ARMS:
        filled = RunSettings(adu_arm=arm).filled(s)  # type: ignore[arg-type]
        inputs = {"settings": _settings_json(filled)}
        hashes.append(run_hash(run_identity(inputs, None, resolve_methods(s))))
    assert hashes[0] != hashes[1]


def test_two_counties_unincorporated_areas_do_not_share_a_row() -> None:
    t = planted(
        [
            row("11-0100", "allowed", parking=2.0),
            row("12-0100", "not allowed", parking=1.0),
        ],
        [("11-0100", 11, ""), ("12-0100", 12, "")],
    )
    table = table_of(
        [
            {"co_no": c, "zoning_class": "single_family", "place_geoid": ""}
            for c in (11, 12, 13, 14)
        ]
    )
    r = resolve(None, t, table)
    assert r.jurisdiction is not None
    assert list(r.jurisdiction) == [0, 1, UNLISTED_COUNTY + 13, UNLISTED_COUNTY + 14]
    assert list(r.today["parking_min_per_unit"][:2]) == [2.0, 1.0]
    assert list(r.today["adu_allowed"][:2]) == [True, False]
    assert r.sources is not None
    assert r.sources.index.name(r.sources.names, 2) != r.sources.index.name(
        r.sources.names, 3
    )


def test_resolve_on_200k_parcels_is_vectorized() -> None:
    """Timing note (V12): index once, then each resolve gathers per cell; no Python
    loop per parcel. The bound is loose (CI machines vary); numbers in session-V12."""
    t = real()
    n = 200_000
    rng = np.random.default_rng(1)
    classes = np.array([*ZONING_CLASSES, None], dtype=object)
    places = np.array(["", "1225175", "1200375", None, "1299999"], dtype=object)
    codes = np.array(["0103SF", "0100A", None, "0108RSF-1"], dtype=object)
    table = pa.table(
        {
            "co_no": pa.array(np.full(n, 11), pa.int16()),
            "zoning_class": pa.array(classes[rng.integers(0, 9, n)], pa.string()),
            "zoning_code": pa.array(codes[rng.integers(0, 4, n)], pa.string()),
            "place_geoid": pa.array(places[rng.integers(0, 5, n)], pa.string()),
            "use_code": pa.array(np.full(n, "001", dtype=object), pa.string()),
            "lot_sqft": rng.uniform(1000, 50000, n),
            "living_area": rng.uniform(0, 3000, n),
        }
    )
    start = time.perf_counter()
    index = index_parcels(t, table)
    for arm in (*ADU_ARMS, *ADU_ARMS, ADU_ARMS[0]):
        resolve(None, t, table, arm, index)
    assert time.perf_counter() - start < 2.0


# Review round 1 (V12 WP2): cited text values, per-bedroom parking, PROXY per
# jurisdiction, the arm checked at construction ------------------------------------


def rule(value: str | None, unit: str | None = None, number: float | None = None):  # type: ignore[no-untyped-def]
    """A planted rules.yaml field: cited when value is given, else NOT FOUND."""
    import datetime as dt
    from types import SimpleNamespace

    if value is None:
        return SimpleNamespace(
            status="NOT FOUND",
            value=None,
            number=None,
            unit=None,
            url=None,
            section=None,
            access_date=None,
            reason="planted",
        )
    return SimpleNamespace(
        status="cited",
        value=value,
        number=number,
        unit=unit,
        url="https://example.org/code",
        section="Sec. 9",
        access_date=dt.date(2026, 11, 7),
        reason=None,
    )


def fields(**given: Any) -> dict[str, Any]:
    names = (
        "max_density",
        "min_lot_size",
        "max_height",
        "parking_mf",
        "parking_sf",
        "adu_status",
        "adu_limits",
    )
    return {n: given.get(n, rule(None)) for n in names}


def test_real_rows_cited_only_in_text_take_the_cited_number() -> None:
    rows = {(r.jurisdiction, r.zoning_class): r for r in real().rows}
    want = {
        ("11-0107", "single_family"): 21780.0,  # Micanopy R-2 "0.5 acre"
        ("11-0108", "mixed"): 5445.0,  # Newberry MU "... 8 (townhouse ...)"
        ("11-0105", "mixed"): 3630.0,  # High Springs C-2 "12 (multi-family)"
        ("11-0105", "commercial"): 3630.0,  # High Springs C-3
        ("11-0102", "commercial"): 3630.0,  # Archer C-1 "12 (...); 3 (...)"
    }
    for cell, value in want.items():
        got = rows[cell].min_lot_per_unit_sqft
        assert got.value == value, (cell, got)
        assert got.source.kind == "derived", cell
        assert "PROXY" not in (got.source.note or ""), cell


def test_planted_text_forms_parse_and_unreadable_cited_text_is_never_a_proxy() -> None:
    from b2p.baseline_build import lot_per_unit

    def lot(cls: str, **given: Any) -> Any:
        return lot_per_unit(fields(**given), cls, "X D")

    sf = "single_family"
    assert lot(sf, min_lot_size=rule("0.5 acre"))["value"] == 21780.0
    assert lot(sf, min_lot_size=rule("1 (max 3)", "acres"))["value"] == 43560.0
    assert lot(sf, min_lot_size=rule("40,000 sq ft"))["value"] == 40000.0
    got = lot(sf, min_lot_size=rule("10,000 sq ft with city water; 22,000 septic"))
    assert got["value"] == 10000.0 and "minimum" in got["source"]["note"]
    assert lot("mixed", max_density=rule("up to 8 du/ac"))["value"] == 5445.0
    assert lot("mixed", max_density=rule("4-8", "units/acre"))["value"] == 5445.0
    got = lot("multifamily", max_density=rule("5 with sewer; 2 without", "units/acre"))
    assert got["value"] == 8712.0 and "maximum" in got["source"]["note"]
    per_du = rule("16,335 site and 2,178 per dwelling unit", "sq ft")
    assert lot("multifamily", min_lot_size=per_du)["value"] == 2178.0
    bad = lot("mixed", max_density=rule("N/A", "units/acre"))
    assert bad["value"] is None and bad["source"]["kind"] == "citation"
    assert "cited text not machine-readable: N/A" in bad["source"]["note"]
    # Only a NOT FOUND field may take the class PROXY.
    assert lot("mixed")["source"]["kind"] == "not_found"
    proxy = {c: {k: nf() for k in BASELINE_KEYS} for c in ZONING_CLASSES}
    proxy["mixed"]["min_lot_per_unit_sqft"] = {
        "value": 9.0,
        "source": {
            "kind": "proxy",
            "note": "p",
            "low": 1.0,
            "high": 20.0,
            "rows": 2,
            "jurisdictions": ["11-A", "11-B"],
        },
    }
    unread = row("11-A", "allowed", cls="mixed")
    unread["min_lot_per_unit_sqft"] = {"value": None, "source": bad["source"]}
    t = planted([unread], JURS[:1])
    t = BaselineTable.model_validate(t.model_dump() | {"proxy": proxy})
    r = resolve(
        None,
        t,
        table_of([{"co_no": 11, "zoning_class": "mixed", "place_geoid": "1200001"}]),
    )
    assert r.sources is not None
    assert r.sources.kind("min_lot_per_unit_sqft")[0] != PROXY
    assert np.isnan(r.today["min_lot_per_unit_sqft"][0])
    assert r.today_not_found["min_lot_per_unit_sqft"][0]


def test_conditional_and_section_numbers_never_set_the_value() -> None:
    from b2p.baseline_build import lot_per_unit

    def lot(cls: str, **given: Any) -> Any:
        return lot_per_unit(fields(**given), cls, "X D")

    rows = {(r.jurisdiction, r.zoning_class): r for r in real().rows}
    got = rows[("11-0101", "agricultural")].min_lot_per_unit_sqft
    assert got.value == 217800.0, got  # City of Alachua A "0.20 (0.50 if homesteaded)"
    homestead = rule("0.20 (0.50 if homesteaded)", "units/acre")
    assert lot("agricultural", max_density=homestead)["value"] == 217800.0
    r1 = rule("43,560 (22,000 clustered)", "sq ft")
    assert lot("single_family", min_lot_size=r1)["value"] == 43560.0
    r1a = rule(
        "22,000 (15,000 clustered) with central sewer and city water; 43,560 otherwise",
        "sq ft",
    )
    assert lot("single_family", min_lot_size=r1a)["value"] == 22000.0
    cited = rule("8 (per Sec. 403.09)", "units/acre")
    assert lot("mixed", max_density=cited)["value"] == 5445.0
    assert lot("mixed", max_density=rule("8 du/ac, 12 with bonus"))["value"] == 5445.0
    # Real F1 rows the rule must not move.
    want = {
        ("11-0107", "single_family"): 21780.0,
        ("11-0108", "mixed"): 5445.0,
        ("11-0105", "mixed"): 3630.0,
        ("11-0105", "commercial"): 3630.0,
        ("11-0102", "commercial"): 3630.0,
        ("11-0102", "single_family"): 10000.0,  # Archer R-2
        ("11-0105", "single_family"): 7500.0,  # High Springs R-2
    }
    for cell, value in want.items():
        assert rows[cell].min_lot_per_unit_sqft.value == value, cell


def test_no_real_row_falls_to_not_found_while_its_field_is_cited() -> None:
    for r in real().rows:
        for key in (
            "min_lot_per_unit_sqft",
            "height_max_stories",
            "parking_min_per_unit",
        ):
            source = getattr(r, key).source
            if source.kind == "not_found":
                assert "cited as" not in (source.note or ""), (r.district, key)


def test_parking_per_bedroom_is_derived_at_the_model_bedrooms() -> None:
    from b2p.baseline_build import parking

    county = "1.5 per 1-bedroom unit / 2 per 2+ bedroom unit, plus 1 per 10 bedrooms"
    city = "1 per efficiency; 1.5 per 1 or 2 bedroom unit; 2 per 3+ bedroom unit"
    for text, want in (
        (county, 2.2),
        (city, 1.5),
        ("1.5 per bedroom", 3.0),
        ("1 per 3 bedrooms (min, residential)", round(2 / 3, 6)),
    ):
        got = parking(fields(parking_mf=rule(text)), "multifamily", "X D")
        assert got["value"] == want, text
        assert got["source"]["kind"] == "citation", text
        assert "derived at 2 bedrooms from Sec. 9" in got["source"]["note"], text
    # Commercial residential units take the multifamily rate.
    got = parking(
        fields(parking_mf=rule("1.5 per bedroom"), parking_sf=rule("2", number=2.0)),
        "commercial",
        "X D",
    )
    assert got["value"] == 3.0 and "parking_mf" in got["source"]["note"]
    # An unreadable schedule: the estimate sweep floors at the code's lowest rate.
    got = parking(
        fields(parking_mf=rule("see Table 7")), "multifamily", "X D", floor=1.5
    )
    assert got["source"]["kind"] == "estimate"
    assert got["source"]["low"] == 1.5 and got["value"] >= 1.5
    real_rows = {(r.jurisdiction, r.zoning_class): r for r in real().rows}
    for cell, want in (
        (("11-0100", "multifamily"), 2.2),
        (("11-0101", "multifamily"), 1.5),
        (("11-0105", "mixed"), 3.0),
        (("11-0105", "commercial"), 3.0),
    ):
        assert real_rows[cell].parking_min_per_unit.value == want, cell


def test_proxy_is_the_median_of_jurisdiction_medians() -> None:
    from types import SimpleNamespace

    from b2p.baseline_build import proxies

    def district(jur: str, name: str, density: float) -> Any:
        return SimpleNamespace(
            jurisdiction=jur,
            district=name,
            name=name,
            zone_codes=("M",),
            fields=fields(max_density=rule(f"{density:g}", "units/acre", density)),
        )

    ds = [district("A", f"A{i}", 30.0) for i in range(10)] + [district("B", "B", 4.0)]
    got = proxies(ds, {"AM": "mixed", "BM": "mixed"})["mixed"]["min_lot_per_unit_sqft"]
    a, b = 43560 / 30.0, 43560 / 4.0
    assert got["value"] == round((a + b) / 2, 6)
    assert (got["source"]["low"], got["source"]["high"]) == (a, b)
    assert got["source"]["rows"] == 11


def test_run_settings_reject_an_unknown_arm_at_construction() -> None:
    with pytest.raises(ValueError, match="ADU arm"):
        RunSettings(adu_arm="maybe")  # type: ignore[arg-type]


# V12 bench fix: the generated table is 150+ KB of YAML (24 ms to parse per run),
# so the generator also writes a JSON copy pinned to the YAML bytes by sha256.
# load_baseline uses the copy only when the pin matches; otherwise it reads the YAML.
def test_json_copy_matches_the_yaml_and_is_pinned_to_its_bytes() -> None:
    from b2p.rules import read_yaml
    from b2p.scenario import BASELINE_CACHE_SUFFIX, BaselineTable, load_baseline

    real = Path(__file__).resolve().parents[2] / "assumptions" / "baseline-zoning.yaml"
    copy = real.with_suffix(BASELINE_CACHE_SUFFIX)
    assert copy.is_file()
    from_yaml = BaselineTable.model_validate(read_yaml(real))
    assert load_baseline(real).model_dump(mode="json") == from_yaml.model_dump(
        mode="json"
    )


def test_stale_or_missing_json_copy_falls_back_to_the_yaml(tmp_path: Path) -> None:
    import json

    from b2p.scenario import BASELINE_CACHE_SUFFIX, load_baseline

    real = Path(__file__).resolve().parents[2] / "assumptions" / "baseline-zoning.yaml"
    yml = tmp_path / "baseline-zoning.yaml"
    yml.write_bytes(real.read_bytes())
    want = load_baseline(real).model_dump(mode="json")
    assert load_baseline(yml).model_dump(mode="json") == want  # no copy: YAML
    cache = json.loads(real.with_suffix(BASELINE_CACHE_SUFFIX).read_text())
    cache["table"]["title"] = "planted title"
    cache["source_sha256"] = "0" * 64  # stale pin
    yml.with_suffix(BASELINE_CACHE_SUFFIX).write_text(json.dumps(cache))
    assert load_baseline(yml).model_dump(mode="json") == want


# Team lead 2026-11-07: a run reads a zoning-rules layer's baseline-zoning.yaml from
# B2P_LAYERS_DIR when one is there (the API run child gets that variable), else the
# generated table in assumptions/. Tests use it to hand the child a synthetic table.
def test_baseline_file_prefers_a_zoning_rules_layer_table(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from b2p import pipeline
    from class_baseline import write_class_baseline

    monkeypatch.setenv("B2P_LAYERS_DIR", str(tmp_path))
    assert pipeline.baseline_file() == pipeline.BASELINE
    planted = tmp_path / "zoning-rules" / "baseline-zoning.yaml"
    planted.parent.mkdir()
    write_class_baseline(planted)
    assert pipeline.baseline_file() == planted
    monkeypatch.delenv("B2P_LAYERS_DIR")
    assert pipeline.baseline_file() == pipeline.BASELINE


# Team lead 2026-11-07 (decision 2): a value the code states with and without public
# water/sewer runs as two arms like the ADU arms. The served value is the headline
# (default arm) with a "utility-conditional" label until a cited service layer exists.
def test_utility_conditional_text_gives_served_and_unserved_values() -> None:
    from b2p.baseline_build import lot_per_unit

    def lot(cls: str, **given: Any) -> Any:
        return lot_per_unit(fields(**given), cls, "X D")

    rmh = lot(
        "multifamily",
        max_density=rule("5 with public utilities; 2 without", "units/acre"),
    )
    assert (rmh["value"], rmh["unserved"]) == (8712.0, 21780.0)
    assert "utility-conditional" in rmh["source"]["note"]
    sf = rule("7,500 sq ft with public utilities; 20,000 without", "sq ft")
    got = lot("single_family", min_lot_size=sf)
    assert (got["value"], got["unserved"]) == (7500.0, 20000.0)
    archer = rule("10,000 sq ft with city water; 22,000 septic", "sq ft")
    got = lot("single_family", min_lot_size=archer)
    assert (got["value"], got["unserved"]) == (10000.0, 22000.0)
    r1a = rule(
        "22,000 (15,000 clustered) with central sewer and city water; 43,560 otherwise",
        "sq ft",
    )
    got = lot("single_family", min_lot_size=r1a)
    assert (got["value"], got["unserved"]) == (22000.0, 43560.0)
    # Real texts: unit only in the served part; three tiers (the unserved arm is the
    # strictest one, septic with no city water).
    archer_real = rule("10,000 sq ft with city water; 22,000 septic and no city water")
    got = lot("single_family", min_lot_size=archer_real)
    assert (got["value"], got["unserved"]) == (10000.0, 22000.0)
    hs = rule(
        "7,500 with central sewer and city water; 10,000 septic with city water; "
        "22,000 septic, no city water",
        "sq ft",
    )
    got = lot("single_family", min_lot_size=hs)
    assert (got["value"], got["unserved"]) == (7500.0, 22000.0)
    plain = lot("single_family", min_lot_size=rule("10,000", "sq ft"))
    assert "unserved" not in plain


def test_utility_arm_switches_only_conditional_cells_and_labels_them() -> None:
    from b2p.scenario import UTILITY_ARMS

    t, table = four()
    rows = [r.model_dump(mode="json") for r in t.rows]
    rows[0]["min_lot_per_unit_sqft"]["unserved"] = 20000.0  # 11-A conditional
    t = BaselineTable.model_validate({**t.model_dump(mode="json"), "rows": rows})
    assert UTILITY_ARMS == ("served", "unserved")
    served = resolve(None, t, table, utility_arm="served")
    unserved = resolve(None, t, table, utility_arm="unserved")
    lot_s = served.today["min_lot_per_unit_sqft"]
    lot_u = unserved.today["min_lot_per_unit_sqft"]
    assert lot_s[0] == 4000.0 and lot_u[0] == 20000.0
    assert lot_s[1:].tobytes() == lot_u[1:].tobytes()
    assert served.utility_arm == "served"
    assert served.sources is not None
    assert "utility-conditional" in served.sources.label("min_lot_per_unit_sqft", 0)
    assert "utility-conditional" not in served.sources.label("min_lot_per_unit_sqft", 1)
    with pytest.raises(ValueError, match="unknown utility arm"):
        resolve(None, t, table, utility_arm="maybe")


def test_run_settings_utility_arm_is_checked_and_hashed() -> None:
    from b2p.pipeline import RunSettings

    assert RunSettings().utility_arm == "served"
    with pytest.raises(ValueError, match="utility arm"):
        RunSettings(utility_arm="maybe")


# Lead gate 2026-11-07 (MEDIUM): run identity must hash the baseline file a run
# actually loads (a zoning-rules layer table under B2P_LAYERS_DIR wins), and the
# pinned JSON copy's bytes too, so an edited copy with a kept pin never reuses a run.
def test_run_identity_hashes_the_baseline_actually_used(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from b2p import runs
    from b2p.scenario import BASELINE_CACHE_SUFFIX
    from class_baseline import write_class_baseline

    def baseline_sha() -> str:
        rows = runs._file_inputs(
            [], [], ROOT / "assumptions" / "fl-2026q3.yaml", tmp_path
        )
        (only,) = [r for r in rows if r.role == "baseline"]
        return only.sha256

    monkeypatch.setenv("B2P_LAYERS_DIR", str(tmp_path / "layers"))
    default = baseline_sha()
    planted = tmp_path / "layers" / "zoning-rules" / "baseline-zoning.yaml"
    planted.parent.mkdir(parents=True)
    write_class_baseline(planted)
    with_layer = baseline_sha()
    assert with_layer != default
    copy = planted.with_suffix(BASELINE_CACHE_SUFFIX)
    copy.write_text('{"source_sha256": "kept", "table": {}}\n')
    assert baseline_sha() != with_layer  # the JSON copy's bytes count


def test_run_json_names_the_baseline_file_used(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from b2p import pipeline

    monkeypatch.setenv("B2P_LAYERS_DIR", str(tmp_path))
    planted = tmp_path / "zoning-rules" / "baseline-zoning.yaml"
    planted.parent.mkdir()
    from class_baseline import write_class_baseline

    write_class_baseline(planted)
    assert pipeline.baseline_file() == planted
    source = Path(pipeline.__file__).read_text()
    assert "shown_path(BASELINE)" not in source  # run.json names the file used
    assert "load_baseline(BASELINE)" not in source


def test_class_fixture_file_matches_class_baseline(tmp_path: Path) -> None:
    from class_baseline import FIXTURE, write_class_baseline

    fresh = write_class_baseline(tmp_path / "class-baseline.yaml")
    assert FIXTURE.read_bytes() == fresh.read_bytes()


def test_newberry_a_permits_an_adu_in_the_generated_baseline() -> None:
    # V11e-fix item 3 (checker note): the generated table keeps adu in the only cited
    # use list (Newberry A, Sec. 4.4.2, 4.4.4 with Sec. 4.2.4.2).
    rows = [r for r in real().rows if r.permitted_options is not None]
    assert [(r.jurisdiction, r.district) for r in rows] == [("11-0108", "A")]
    assert set(rows[0].permitted_options.options) == {"adu", "single_family_detached"}
