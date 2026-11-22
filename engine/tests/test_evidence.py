# These tests check the evidence library: its studies, their tags and the limitations.
# Session 06 made them; each test checks one behavior of b2p.evidence.
# WP2 added the take-up priors derived from the library and their payload.
# Session V07 added its three new study ids to GRAPH_TAGS.
import copy
import datetime as dt
import json
from pathlib import Path
from typing import Any

import pytest
import yaml
from b2p.assumptions import LognormalBounds, load_assumptions
from b2p.cli import main
from b2p.evidence import EVIDENCE, derive_prior, load_evidence, priors_payload
from pydantic import ValidationError

# Tag of every study as the knowledge graph holds it: [V] -> verified, else estimate.
GRAPH_TAGS = {
    "ca_adu_2016_2025": "verified",
    "ca_sb9_2021_2025": "verified",
    "vancouver_laneway_2009": "verified",
    "edmonton_zbr_2024": "verified",
    "auckland_aup_jue_2023": "verified",
    "auckland_synthetic_2026": "verified",
    "auckland_implied_rate": "estimate",
    "seattle_adu_2019": "verified",
    "portland_rip_2021": "verified",
    "dong_2021_portland": "verified",
    "minneapolis_2040": "verified",
    "houston_lot_size_1998": "verified",
    "live_local_2023_2026": "verified",
    "fl_missing_middle_certs": "verified",
    "ca_sb35_sb423": "verified",
    # Session V07 rows: tagged from the source opened on 2026-11-07, not from the graph.
    "buchler_lutz_2024_zurich": "estimate",  # WP3c FIX3: elasticity derived
    "freemark_2020_chicago": "verified",
    "burge_ihlanfeldt_2006": "estimate",
}
SPEC_LIMITATIONS = {
    "feasible_not_realized",
    "permits_exclude_adus",
    "veto_endogenous",
    "proxy_zoning",
    "no_parcel_forecasts",
    "insurance_not_modeled",
    "macro_timing",
}
ADDED_LIMITATIONS = {"infill_only", "base_mismatch"}


def library_data() -> dict[str, Any]:
    data = yaml.safe_load(EVIDENCE.read_text(encoding="utf-8"))
    assert isinstance(data, dict)
    return copy.deepcopy(data)


def study(data: dict[str, Any], study_id: str) -> dict[str, Any]:
    return next(s for s in data["studies"] if s["id"] == study_id)


def refused(tmp_path: Path, data: dict[str, Any]) -> str:
    path = tmp_path / "studies.yaml"
    path.write_text(yaml.safe_dump(data, sort_keys=False), encoding="utf-8")
    with pytest.raises(ValidationError) as info:
        load_evidence(path)
    return str(info.value)


def test_the_library_loads_and_every_study_has_https_url_opened_date_and_tag() -> None:
    library = load_evidence()
    assert library.studies
    for item in library.studies:
        assert item.url.startswith("https://"), item.id
        assert isinstance(item.opened, dt.date), item.id
        assert item.tag in ("verified", "estimate"), item.id


def test_every_study_tag_matches_the_graph_tag() -> None:
    tags = {s.id: s.tag for s in load_evidence().studies}
    assert set(tags) == set(GRAPH_TAGS)
    for study_id, tag in GRAPH_TAGS.items():
        assert tags[study_id] == tag, f"{study_id}: file says {tags[study_id]}"


def test_an_estimate_tagged_verified_is_refused(tmp_path: Path) -> None:
    data = library_data()
    study(data, "auckland_implied_rate")["tag"] = "verified"
    assert "auckland_implied_rate" in refused(tmp_path, data)


def test_an_implied_rate_without_eligible_base_is_refused(tmp_path: Path) -> None:
    data = library_data()
    study(data, "seattle_adu_2019")["eligible_base"] = None
    text = refused(tmp_path, data)
    assert "seattle_adu_2019" in text
    assert "eligible_base" in text


def test_implied_low_above_high_is_refused(tmp_path: Path) -> None:
    data = library_data()
    item = study(data, "vancouver_laneway_2009")
    item["implied_pct_per_year_low"], item["implied_pct_per_year_high"] = 0.7, 0.5
    assert "vancouver_laneway_2009" in refused(tmp_path, data)


def test_an_implied_rate_with_only_one_bound_is_refused(tmp_path: Path) -> None:
    data = library_data()
    study(data, "minneapolis_2040")["implied_pct_per_year_high"] = None
    assert "minneapolis_2040" in refused(tmp_path, data)


def test_duplicate_study_ids_are_refused(tmp_path: Path) -> None:
    data = library_data()
    data["studies"].append(copy.deepcopy(data["studies"][0]))
    assert "duplicate study id" in refused(tmp_path, data)


def test_a_plain_http_url_is_refused(tmp_path: Path) -> None:
    data = library_data()
    item = study(data, "ca_sb35_sb423")
    item["url"] = item["url"].replace("https://", "http://", 1)
    assert "url" in refused(tmp_path, data)


def test_an_estimate_with_high_confidence_is_refused(tmp_path: Path) -> None:
    data = library_data()
    study(data, "auckland_implied_rate")["confidence"] = "high"
    assert "auckland_implied_rate" in refused(tmp_path, data)


def test_a_single_year_typed_as_a_number_reads_as_text(tmp_path: Path) -> None:
    data = library_data()
    study(data, "edmonton_zbr_2024")["years"] = 2024
    path = tmp_path / "studies.yaml"
    path.write_text(yaml.safe_dump(data, sort_keys=False), encoding="utf-8")
    loaded = {s.id: s for s in load_evidence(path).studies}
    assert loaded["edmonton_zbr_2024"].years == "2024"


def test_every_limitation_names_at_least_one_affected_result() -> None:
    for item in load_evidence().limitations:
        assert item.affects, item.id
        assert all(name.strip() for name in item.affects), item.id
        assert item.text.strip(), item.id


def test_the_limitations_cover_the_seven_spec_items() -> None:
    ids = {item.id for item in load_evidence().limitations}
    assert ids >= SPEC_LIMITATIONS
    assert ids == SPEC_LIMITATIONS | ADDED_LIMITATIONS


def test_the_library_copy_has_no_em_dash() -> None:
    assert chr(0x2014) not in EVIDENCE.read_text(encoding="utf-8")


def test_schemas_export_writes_the_evidence_schema(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    out = tmp_path / "schemas"
    assert main(["schemas", "export", str(out)]) == 0
    capsys.readouterr()
    schema = json.loads((out / "evidence-studies.schema.json").read_text("utf-8"))
    assert {"version", "studies", "limitations"} <= set(schema["properties"])


# --- WP2: take-up priors from the library ---

DEFAULT = Path(__file__).resolve().parents[2] / "assumptions" / "fl-2026q3.yaml"


def bounds_of(key: str) -> LognormalBounds:
    item = next(a for a in load_assumptions(DEFAULT).assumptions if a.key == key)
    assert isinstance(item.distribution, LognormalBounds), key
    return item.distribution


def test_default_adu_take_up_bounds_equal_the_adu_prior_from_the_library() -> None:
    low, high = derive_prior(load_evidence(), "adu") or (0.0, 0.0)
    assert (low, high) == pytest.approx((0.0048, 0.0070), rel=1e-9)
    dist = bounds_of("take_up_rate_adu")
    assert (dist.p10, dist.p90) == pytest.approx((low, high), rel=1e-9)


def test_default_missing_middle_bounds_equal_the_missing_middle_prior() -> None:
    low, high = derive_prior(load_evidence(), "missing_middle") or (0.0, 0.0)
    assert (low, high) == pytest.approx((0.0002, 0.0015), rel=1e-9)
    dist = bounds_of("take_up_rate_missing_middle")
    assert (dist.p10, dist.p90) == pytest.approx((low, high), rel=1e-9)


def test_derive_prior_uses_only_verified_studies_with_a_rate() -> None:
    lib = load_evidence()
    data = lib.model_dump(mode="json")
    for study in data["studies"]:
        if study["id"] == "seattle_adu_2019":
            study.update(tag="estimate", derived=True, confidence="low")
            study["implied_pct_per_year_high"] = 9.0
    edited = type(lib).model_validate(data)
    assert derive_prior(edited, "adu") == pytest.approx((0.0048, 0.0070), rel=1e-9)


def test_multifamily_prior_is_an_estimate_citing_live_local_and_auckland() -> None:
    assert derive_prior(load_evidence(), "multifamily") is None
    s = load_assumptions(DEFAULT)
    item = next(a for a in s.assumptions if a.key == "take_up_rate_multifamily")
    assert item.source.kind == "estimate" and not item.source.verified
    ref = item.source.ref or ""
    assert "live_local_2023_2026" in ref and "auckland_implied_rate" in ref
    dist = bounds_of("take_up_rate_multifamily")
    assert (item.value, dist.p10, dist.p90) == (0.01, 0.0041, 0.0245)


def test_priors_payload_lists_the_studies_behind_each_prior() -> None:
    lib = load_evidence()
    payload = priors_payload(lib, load_assumptions(DEFAULT))
    assert [p["key"] for p in payload] == [
        "take_up_rate_adu",
        "take_up_rate_missing_middle",
        "take_up_rate_multifamily",
    ]
    assert [p["group"] for p in payload] == ["adu", "missing_middle", "multifamily"]
    ids = {p["group"]: [x["id"] for x in p["studies"]] for p in payload}
    assert ids["adu"] == [
        "ca_adu_2016_2025",
        "vancouver_laneway_2009",
        "seattle_adu_2019",
    ]
    assert ids["missing_middle"] == [
        "ca_sb9_2021_2025",
        "edmonton_zbr_2024",
        "portland_rip_2021",
        "minneapolis_2040",
        "houston_lot_size_1998",
    ]
    assert ids["multifamily"] == ["live_local_2023_2026", "auckland_implied_rate"]
    studies = {s.id: s for s in lib.studies}
    for p in payload:
        assert p["unit"] == "share of feasible units per year"
        assert p["source_tag"] == "estimate"
        assert p["p10"] < p["value"] < p["p90"]
        for x in p["studies"]:
            assert x == {
                "id": x["id"],
                "title": studies[x["id"]].title,
                "tag": studies[x["id"]].tag,
                "url": str(studies[x["id"]].url),
            }
    assert payload[0]["evidence_bounds"] == pytest.approx([0.0048, 0.0070])
    assert payload[2]["evidence_bounds"] is None
    json.dumps(payload)


def test_priors_payload_refuses_a_ref_naming_an_unknown_study() -> None:
    s = load_assumptions(DEFAULT)
    items = []
    for a in s.assumptions:
        if a.key == "take_up_rate_adu":
            src = a.source.model_copy(
                update={"ref": "evidence/studies.yaml: nowhere_1"}
            )
            a = a.model_copy(update={"source": src})
        items.append(a)
    with pytest.raises(ValueError, match="take_up_rate_adu.*nowhere_1"):
        priors_payload(load_evidence(), s.model_copy(update={"assumptions": items}))
