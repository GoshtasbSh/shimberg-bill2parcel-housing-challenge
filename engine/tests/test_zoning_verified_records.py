# These tests check the zoning-verified records: class table, manifest and docs agree.
# Session 03 made them; they read the real classes.yaml, manifest.yaml and docs/data.md.
import re
from typing import Any

import pytest
import yaml
from b2p.manifests import load_layer
from b2p.registry import fetch_function
from synth import REAL_LAYERS

CLASSES_YAML = REAL_LAYERS / "zoning-verified" / "classes.yaml"
MANIFEST = REAL_LAYERS / "zoning-verified" / "manifest.yaml"
DATA_MD = REAL_LAYERS.parent / "docs" / "data.md"
EIGHT = {
    "single_family",
    "two_family",
    "multifamily",
    "mixed",
    "commercial",
    "industrial",
    "agricultural",
    "other",
}
# The date each source was opened and read, as recorded in classes.yaml.
READ_ON = {
    "county": "2026-10-04",
    "alachua": "2026-10-04",
    "archer": "2026-10-04",
    "gainesville": "2026-10-04",
    "hawthorne": "2026-10-04",
    "high_springs": "2026-10-04",
    "lacrosse": "2026-10-04",
    "micanopy": "2026-10-04",
    "newberry": "2026-10-04",
    "waldo": "2026-10-04",
    "layer": "2026-10-04",
    "waldo_plan": "2026-10-05",
    "county_uses": "2026-10-05",
    "alachua_uses": "2026-10-05",
    "alachua_pd": "2026-10-09",
    "gainesville_pd": "2026-10-05",
    "gainesville_uses": "2026-10-05",
}


def class_table() -> dict[str, Any]:
    return dict(yaml.safe_load(CLASSES_YAML.read_text(encoding="utf-8")))


@pytest.mark.parametrize(
    ("code", "zclass"),
    [
        ("0109RESLOW", "single_family"),
        ("0109RESMED", "single_family"),
        ("0109CC", "mixed"),
        ("0100C-1", "single_family"),
        ("0103CON", "single_family"),
        ("0108PRD", "multifamily"),
        ("0108PRRD", "multifamily"),
    ],
)
def test_district_whose_official_text_permits_dwellings_takes_that_class(
    code: str, zclass: str
) -> None:
    table = class_table()
    got, ref = table["codes"][code]
    assert got == zclass
    assert table["evidence"][ref]["source"] != "layer"


@pytest.mark.parametrize(
    "code",
    [
        *("0100PD", "0103PD", "0101PD-R", "0101PD-COMM", "0101PUD"),
        *("0104PUD", "0105PD", "0108PD"),
    ],
)
def test_planned_development_stays_other_with_the_planned_development_reason(
    code: str,
) -> None:
    table = class_table()
    got, ref = table["codes"][code]
    assert got == "other"
    assert table["evidence"][ref]["why"].startswith(
        "planned development: uses set per approved PD ordinance"
    )


def test_waldo_sources_cite_the_comprehensive_plan_with_its_url_and_read_date() -> None:
    source = class_table()["sources"]["waldo_plan"]
    assert source["url"] == (
        "https://waldo-fl.com/wp-content/uploads/Waldo-Comprehensive-Plan-Final-2009.pdf"
    )
    assert source["read"] == "2026-10-05"


def test_class_table_uses_only_the_eight_classes() -> None:
    table = yaml.safe_load(CLASSES_YAML.read_text(encoding="utf-8"))
    assert set(table["classes"]) == EIGHT
    assert {entry[0] for entry in table["codes"].values()} <= EIGHT


def test_every_class_table_entry_cites_evidence_that_exists() -> None:
    table = yaml.safe_load(CLASSES_YAML.read_text(encoding="utf-8"))
    evidence = table["evidence"]
    missing = [c for c, entry in table["codes"].items() if entry[1] not in evidence]
    assert missing == []
    assert all(e["source"] in table["sources"] for e in evidence.values())


def test_every_cited_source_has_an_https_url() -> None:
    table = yaml.safe_load(CLASSES_YAML.read_text(encoding="utf-8"))
    assert all(s["url"].startswith("https://") for s in table["sources"].values())


def _confidence() -> dict[str, tuple[float | None, str | None]]:
    module = fetch_function("zoning-verified", REAL_LAYERS).__globals__
    return module["code_confidence"]()


def test_a_code_with_a_quoted_code_definition_has_confidence_one() -> None:
    assert _confidence()["0100R-1A"] == (1.0, None)


@pytest.mark.parametrize("code", ["0103RH1", "0103RH2"])
def test_a_residential_name_without_code_text_is_other_by_rule_five(code: str) -> None:
    table = class_table()
    got, ref = table["codes"][code]
    assert got == "other" and table["evidence"][ref]["source"] == "layer"
    value, reason = _confidence()[code]
    assert value is None and reason is not None
    assert reason.startswith("verified class other: RH1 and RH2 are not listed")


def test_a_class_from_a_source_that_is_not_an_adopting_code_has_no_confidence() -> None:
    value, reason = _confidence()["0109COMM"]
    assert value is None and reason is not None
    assert "comprehensive plan file whose adoption was not confirmed" in reason


def test_pd_comm_evidence_quotes_its_uses_and_master_plan_sentences() -> None:
    table = class_table()
    ev = table["evidence"][table["codes"]["0101PD-COMM"][1]]
    assert ev["at"] == "Sec. 3.6.3(D)(2)-(3)"
    assert (
        "The uses allowed in the PD-COMM district are identified in Table 4.1-1"
        in (ev["text"])
    )
    assert "shall be established in the PD Master Plan" in ev["text"]


def test_a_code_of_class_other_has_no_confidence_and_cites_its_text() -> None:
    value, reason = _confidence()["0100PD"]
    assert value is None and reason is not None
    assert reason.startswith(
        "verified class other: planned development: uses set per approved PD ordinance"
    )


def test_every_mapped_code_has_a_confidence_or_a_reason() -> None:
    assert all((v is None) != (r is None) for v, r in _confidence().values())


def test_manifest_states_that_a_null_confidence_is_not_a_low_one() -> None:
    manifest = load_layer(MANIFEST)
    assert any(
        "zoning_confidence" in k and "not a low one" in k for k in manifest.known_limits
    )


def test_manifest_says_confidence_one_means_a_quoted_code_not_a_verified_mapping() -> (
    None
):
    manifest = load_layer(MANIFEST)
    assert any(
        "1.0 means the district is quoted from the adopting code" in k
        and "not that the class mapping was verified" in k
        for k in manifest.known_limits
    )


def test_docs_say_confidence_one_means_a_quoted_code_not_a_verified_mapping() -> None:
    text = DATA_MD.read_text(encoding="utf-8")
    assert "1.0 means the district is quoted from the adopting code" in text
    assert "not that the class mapping was verified" in text


def test_every_source_has_the_read_date_pinned_for_it() -> None:
    sources = class_table()["sources"]
    assert {name: s["read"] for name, s in sources.items()} == READ_ON


def test_every_evidence_entry_quotes_a_non_empty_passage() -> None:
    evidence = class_table()["evidence"]
    assert [k for k, e in evidence.items() if not str(e.get("text", "")).strip()] == []


def test_gainesville_con_evidence_quotes_the_table_v9_single_family_row() -> None:
    table = class_table()
    ev = table["evidence"][table["codes"]["0103CON"][1]]
    assert ev["source"] == "gainesville_uses"
    assert "| AGR | AF | CON | ED | MD | PS*" in ev["text"]
    assert "Single-family dwelling | | P | - | P | - | - | -" in ev["text"]


def _manifest_limits() -> list[str]:
    return list(load_layer(MANIFEST).known_limits)


def test_manifest_planned_development_limit_names_no_code_outside_other() -> None:
    limit = next(k for k in _manifest_limits() if k.startswith("Planned development"))
    named = [
        code
        for code, (zclass, _) in class_table()["codes"].items()
        if zclass != "other"
        and re.search(rf"(?<![\w-]){re.escape(code[4:])}(?![\w-])", limit)
    ]
    assert named == []


def test_manifest_says_newberry_prd_and_prrd_are_multifamily_citing_sections() -> None:
    assert any(
        "PRD and PRRD are multifamily" in k
        and "Sec. 4.20.2" in k
        and "Sec. 4.18.2" in k
        for k in _manifest_limits()
    )


def _docs_section() -> str:
    text = DATA_MD.read_text(encoding="utf-8")
    start = text.index("\n## zoning-verified\n")
    return text[start : text.index("\n## ", start + 1)]


@pytest.mark.parametrize("index", range(len(_manifest_limits())))
def test_docs_section_carries_each_manifest_known_limit(index: int) -> None:
    assert f"  - {_manifest_limits()[index]}\n" in _docs_section() + "\n"


def test_docs_and_manifest_say_the_waldo_plan_currency_is_unconfirmed() -> None:
    caveat = "the currently adopted plan was not confirmed with the city"
    assert any(caveat in k for k in _manifest_limits())
    assert caveat in DATA_MD.read_text(encoding="utf-8")
