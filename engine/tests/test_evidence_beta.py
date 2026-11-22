# These tests check the builder-response (beta) evidence rows and the reform screen.
# Session V07 made them (06-DESIGN D-1.4 and D-1.33): the loader refusals, the screen
# on the real library and on planted fixtures, and the existing-units label.
import copy
import json
from pathlib import Path
from typing import Any

import pytest
import yaml
from b2p.cli import main
from b2p.evidence import (
    CASE_ESTIMATE,
    CASE_MIXTURE,
    EVIDENCE,
    EXISTING_UNITS_LABEL,
    EvidenceLibrary,
    load_evidence,
    screen_reforms,
)
from pydantic import ValidationError

NOT_FOUND = "NOT FOUND"
CHECK_ONLY = "check only (not a mixture candidate)"


def library_data() -> dict[str, Any]:
    data = yaml.safe_load(EVIDENCE.read_text(encoding="utf-8"))
    assert isinstance(data, dict)
    return copy.deepcopy(data)


def refused(tmp_path: Path, data: dict[str, Any]) -> str:
    path = tmp_path / "studies.yaml"
    path.write_text(yaml.safe_dump(data, sort_keys=False), encoding="utf-8")
    with pytest.raises(ValidationError) as info:
        load_evidence(path)
    return str(info.value)


def beta_row(reform_id: str, **over: Any) -> dict[str, Any]:
    row: dict[str, Any] = {
        "reform_id": reform_id,
        "mixture_candidate": True,
        "role": "capacity",
        "design_tier": "rd_did",
        "numerator": "planted housing units in place",
        "numerator_type": "stock",
        "denominator": "planted +10% allowed floor area",
        "elasticity": 0.1,
        "se": 0.02,
        "horizon_years": 5.0,
        "time_path": False,
        "page": "planted p. 1",
        "journal_version_opened": "yes: planted fixture",
    }
    row.update(over)
    return row


def planted_study(study_id: str, row: dict[str, Any] | None) -> dict[str, Any]:
    item: dict[str, Any] = {
        "id": study_id,
        "title": f"planted study {study_id}",
        "place": "nowhere",
        "years": "2000-2005",
        "reform_type": "broad_upzoning",
        "measured_effect": "planted fixture, not a real study",
        "derived": False,
        "informs": [],
        "confidence": "high",
        "url": "https://example.org/planted",
        "opened": "2026-11-07",
        "tag": "verified",
        "research_ref": "planted",
    }
    if row is not None:
        item["beta_row"] = row
    return item


def planted_library(*studies: dict[str, Any]) -> EvidenceLibrary:
    data = library_data()
    return EvidenceLibrary.model_validate(
        {
            "version": "9.9.9",
            "studies": list(studies),
            "limitations": data["limitations"],
        }
    )


def candidate_data(**over: Any) -> dict[str, Any]:
    """The real library plus one planted mixture candidate with the given fields."""
    data = library_data()
    row = beta_row("planted_r")
    row.update(over)
    data["studies"].append(planted_study("planted_candidate", row))
    return data


# --- loader refusals ---


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("se", NOT_FOUND),
        ("reform_id", NOT_FOUND),
        ("denominator", NOT_FOUND),
        ("horizon_years", NOT_FOUND),
        ("numerator_type", NOT_FOUND),
    ],
)
def test_a_mixture_candidate_missing_a_required_field_is_refused(
    tmp_path: Path, field: str, value: str
) -> None:
    text = refused(tmp_path, candidate_data(**{field: value}))
    assert "planted_candidate" in text
    assert "mixture candidate lacks" in text
    assert field in text


def test_a_derived_row_as_mixture_candidate_is_refused(tmp_path: Path) -> None:
    data = candidate_data()
    item = data["studies"][-1]
    item.update(derived=True, tag="estimate", confidence="low")
    text = refused(tmp_path, data)
    assert "planted_candidate" in text
    assert "derived row cannot be a mixture candidate" in text


def test_a_cost_side_check_as_mixture_candidate_is_refused(tmp_path: Path) -> None:
    text = refused(tmp_path, candidate_data(role="cost_side_check"))
    assert "cost-side check study cannot be a mixture candidate" in text


def test_two_mixture_candidates_of_one_reform_are_refused(tmp_path: Path) -> None:
    data = candidate_data()
    data["studies"].append(planted_study("planted_twin", beta_row("planted_r")))
    text = refused(tmp_path, data)
    assert "reform planted_r counted twice" in text
    assert "planted_candidate" in text and "planted_twin" in text


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("se", 0.0),
        ("se", -0.1),
        ("se", "0.034"),
        ("horizon_years", 0.0),
        ("numerator_type", "units"),
        ("elasticity", "0.12"),
    ],
)
def test_a_badly_typed_beta_field_is_refused(
    tmp_path: Path, field: str, value: object
) -> None:
    data = candidate_data(**{field: value})
    data["studies"][-1]["beta_row"]["mixture_candidate"] = False
    assert field in refused(tmp_path, data)


def test_an_se_marked_estimate_needs_its_formula(tmp_path: Path) -> None:
    text = refused(tmp_path, candidate_data(se_tag="estimate"))
    assert "se_formula" in text


# --- reform screen ---


def by_id(lib: EvidenceLibrary) -> dict[str, Any]:
    return {r.study_id: r for r in screen_reforms(lib).rows}


def test_the_real_library_has_no_qualifying_reform_so_case_c() -> None:
    lib = load_evidence()
    screen = screen_reforms(lib)
    assert screen.qualifying_reforms == 0
    assert screen.case == CASE_ESTIMATE
    rows = by_id(lib)
    assert set(rows) == {s.id for s in lib.studies}
    assert not any(r.qualifies for r in screen.rows)
    zurich = rows["buchler_lutz_2024_zurich"]
    assert zurich.reasons[0] == CHECK_ONLY
    assert "derived" in zurich.reasons  # 0.3075 is our own arithmetic (WP3c FIX3)
    assert any("journal version not opened" in w for w in zurich.warnings)
    assert "derived" in rows["auckland_implied_rate"].reasons
    jue = rows["auckland_aup_jue_2023"].reasons
    assert "no capacity denominator" in jue and "no SE" in jue
    assert "cost-side check only" in rows["freemark_2020_chicago"].reasons
    assert "horizon misses years 1-5" in rows["freemark_2020_chicago"].reasons
    assert "cost-side check only" in rows["burge_ihlanfeldt_2006"].reasons
    assert any("NOT FOUND" in r for r in rows["burge_ihlanfeldt_2006"].reasons)
    assert rows["ca_adu_2016_2025"].reasons == ("no evidence row",)


def test_the_zurich_row_keeps_its_coefficient_as_a_semi_elasticity() -> None:
    """Buchler and Lutz regress a log change of living space on the change in the
    LEVEL of an ordinal zoning code in stories (WP Table 3 col (1), printed p.31; Table
    1 p.18; Appendix A.1 p.38), so 0.123 (SE 0.034) is a semi-elasticity per one-step
    code change. The elasticity at the mean index 2.50 is 0.123 x 2.50 = 0.3075, our
    own arithmetic: the study row is derived, an estimate, a check only (WP3c FIX3;
    STATUS "e_prior registered")."""
    s = {x.id: x for x in load_evidence().studies}["buchler_lutz_2024_zurich"]
    assert s.derived is True and s.tag == "estimate" and s.confidence == "low"
    row = s.beta_row
    assert row is not None
    assert row.mixture_candidate is False
    assert row.elasticity == 0.3075
    assert row.numerator_type == "stock"
    assert "story" in row.denominator and "2.50" in row.denominator
    assert row.design_tier == NOT_FOUND
    assert row.note is not None
    note = " ".join(row.note.split())
    assert "semi-elasticity per one-step zoning-code change" in note
    assert "0.123" in note and "0.034" in note and "0.3075" in note
    assert "PDF p.31" in note and "PDF p.18" in note and "PDF p.38" in note
    assert "no fixed effects" in note


def test_a_check_only_row_never_qualifies_even_when_complete() -> None:
    lib = planted_library(
        planted_study("p_a", beta_row("r_a")),
        planted_study("p_b", beta_row("r_b", mixture_candidate=False)),
    )
    screen = screen_reforms(lib)
    assert (screen.qualifying_reforms, screen.case) == (1, CASE_ESTIMATE)
    rows = by_id(lib)
    assert rows["p_a"].qualifies
    assert not rows["p_b"].qualifies
    assert rows["p_b"].reasons == (CHECK_ONLY,)


@pytest.mark.parametrize(
    "spelling", ["not found", "Not Found", "  NOT FOUND ", "NOT  FOUND", "not\tfound"]
)
def test_a_non_canonical_not_found_denominator_is_refused(
    tmp_path: Path, spelling: str
) -> None:
    text = refused(tmp_path, candidate_data(denominator=spelling))
    assert "planted_candidate" in text
    assert "mixture candidate lacks" in text
    assert "denominator" in text


PLACEHOLDERS = [
    "n/a",
    "N/A",
    "NA",
    "none",
    "None",
    "-",
    "--",
    "",
    "  ",
    "unknown",
    "tbd",
    "TBD",
    "null",
    "nan",
    "NOTFOUND",
    "NOT_FOUND",
    "not-found",
    "?",
]


@pytest.mark.parametrize("spelling", PLACEHOLDERS)
def test_a_placeholder_denominator_is_refused(tmp_path: Path, spelling: str) -> None:
    """A placeholder word in place of the capacity denominator counts as NOT FOUND,
    so a mixture candidate with it is refused (V07 lead fix round, 2026-11-07)."""
    text = refused(tmp_path, candidate_data(denominator=spelling))
    assert "planted_candidate" in text
    assert "mixture candidate lacks" in text
    assert "denominator" in text


@pytest.mark.parametrize("spelling", ["n/a", "none", "-", ""])
def test_two_candidates_with_a_placeholder_denominator_never_qualify(
    spelling: str,
) -> None:
    """Two planted candidates of two reforms, each with a placeholder denominator:
    the loader refuses them, so they can never make a case d mixture."""
    with pytest.raises(ValidationError) as info:
        planted_library(
            planted_study("p_a", beta_row("r_a", denominator=spelling)),
            planted_study("p_b", beta_row("r_b", denominator=spelling)),
        )
    assert "lacks denominator" in str(info.value)


@pytest.mark.parametrize("spelling", ["n/a", "none", "unknown", "-"])
def test_a_placeholder_reform_id_is_not_a_reform(spelling: str) -> None:
    """A placeholder reform_id on a check-only row is read as NOT FOUND, never as
    a real reform."""
    row = beta_row(spelling, mixture_candidate=False)
    beta = planted_library(planted_study("p_a", row)).studies[0].beta_row
    assert beta is not None
    assert beta.reform_id == NOT_FOUND


@pytest.mark.parametrize(
    "field",
    [
        "reform_id",
        "design_tier",
        "numerator",
        "numerator_type",
        "denominator",
        "elasticity",
        "se",
        "horizon_years",
    ],
)
def test_any_not_found_spelling_is_read_as_not_found(field: str) -> None:
    row = beta_row("r_a", mixture_candidate=False)
    row[field] = " not  Found "
    lib = planted_library(planted_study("p_a", row))
    beta = lib.studies[0].beta_row
    assert beta is not None
    assert getattr(beta, field) == NOT_FOUND


def test_screen_with_no_qualifying_reform_is_case_c() -> None:
    lib = planted_library(
        planted_study("p_a", beta_row("r_a", se=NOT_FOUND, mixture_candidate=False))
    )
    screen = screen_reforms(lib)
    assert screen.qualifying_reforms == 0
    assert screen.case == CASE_ESTIMATE
    assert screen.rows[0].reasons == (CHECK_ONLY, "no SE")


def test_screen_with_one_qualifying_reform_is_case_c() -> None:
    screen = screen_reforms(planted_library(planted_study("p_a", beta_row("r_a"))))
    assert (screen.qualifying_reforms, screen.case) == (1, CASE_ESTIMATE)
    assert screen.rows[0].qualifies


def test_screen_with_two_qualifying_reforms_is_case_d() -> None:
    lib = planted_library(
        planted_study("p_a", beta_row("r_a")),
        planted_study("p_b", beta_row("r_b", numerator_type="flow")),
    )
    screen = screen_reforms(lib)
    assert (screen.qualifying_reforms, screen.case) == (2, CASE_MIXTURE)


def test_two_qualifying_rows_of_one_reform_count_once() -> None:
    lib = planted_library(
        planted_study("p_a", beta_row("r_a")),
        planted_study("p_b", beta_row("r_a", mixture_candidate=False)),
    )
    screen = screen_reforms(lib)
    assert screen.qualifying_reforms == 1
    assert screen.case == CASE_ESTIMATE
    rows = by_id(lib)
    assert rows["p_a"].qualifies
    assert not rows["p_b"].qualifies
    assert rows["p_b"].reasons == (CHECK_ONLY,)


def test_screen_horizon_rules() -> None:
    lib = planted_library(
        planted_study("p_short", beta_row("r_1", horizon_years=3.0)),
        planted_study("p_long", beta_row("r_2", horizon_years=10.0)),
        planted_study("p_path", beta_row("r_3", horizon_years=10.0, time_path=True)),
    )
    rows = by_id(lib)
    assert rows["p_short"].reasons == ("horizon misses years 1-5",)
    assert rows["p_long"].reasons == (
        "horizon longer than 5 years with no years 1-5 value",
    )
    assert rows["p_path"].qualifies


def test_screen_refuses_nothing_and_changes_nothing() -> None:
    lib = load_evidence()
    before = lib.model_dump(mode="json")
    screen_reforms(lib)
    assert lib.model_dump(mode="json") == before


# --- D-1.33 and the schema ---


def test_missing_middle_certificates_are_labelled_existing_units() -> None:
    studies = {s.id: s for s in load_evidence().studies}
    item = studies["fl_missing_middle_certs"]
    assert item.label == EXISTING_UNITS_LABEL == "existing units, not new supply"
    assert item.informs == []
    assert item.beta_row is None


def test_the_label_is_refused_when_misspelled(tmp_path: Path) -> None:
    data = library_data()
    item = next(s for s in data["studies"] if s["id"] == "fl_missing_middle_certs")
    item["label"] = "new supply"
    assert "label" in refused(tmp_path, data)


def test_schemas_export_carries_the_beta_row(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    out = tmp_path / "schemas"
    assert main(["schemas", "export", str(out)]) == 0
    capsys.readouterr()
    text = (out / "evidence-studies.schema.json").read_text("utf-8")
    schema = json.loads(text)
    assert "BetaRow" in schema["$defs"]
    assert {"numerator_type", "se", "reform_id"} <= set(
        schema["$defs"]["BetaRow"]["properties"]
    )
    committed = Path(__file__).resolve().parents[2] / "docs" / "schemas"
    assert (committed / "evidence-studies.schema.json").read_text("utf-8") == text
