# These tests check the Live Local draft rules file and its max-density lookup table.
# Session 07 made them; the draft is compiled from subsection (7) of ss. 166.04151 and
# 125.01055 (2026 text) and stays pending until the user reviews it by hand. Since the
# NaviGator-only recompile (2026-10-13) the draft also keeps the verifier's rejections.
import re
from pathlib import Path
from typing import Any

from b2p.compiler.ingest import ingest
from b2p.compiler.split import split
from b2p.compiler.verify import quote_in_clause
from b2p.fields import REGISTRY
from b2p.rules import RulesFile, load_rules, read_yaml

ROOT = Path(__file__).resolve().parents[2]
LIVELOCAL = ROOT / "rules" / "livelocal.yaml"
LOOKUP = ROOT / "rules" / "livelocal-max-density.yaml"
STATUTES = Path(__file__).parent / "fixtures" / "compiler" / "statutes"
INPUTS = [STATUTES / "166.04151-2026.html", STATUTES / "125.01055-2026.html"]
CHAPTERS = ["2023-17", "2024-188", "2025-172", "2026-14", "2026-163", "2026-179"]


def draft() -> RulesFile:
    return load_rules(LIVELOCAL)


def clause_texts() -> dict[str, str]:
    return {
        c.id: c.text for path in INPUTS for c in split(ingest(path), subsection="7")
    }


def lookup() -> dict[str, Any]:
    return read_yaml(LOOKUP)


def lookup_rows() -> list[dict[str, object]]:
    rows = lookup()["rows"]
    assert isinstance(rows, list)
    return rows


def test_the_live_local_file_validates_as_a_rules_file() -> None:
    assert draft().id == "livelocal"


def kept() -> list[Any]:
    """The rules the verifier did not reject."""
    return [r for r in draft().rules if r.status != "rejected"]


def test_every_kept_rule_quote_is_a_whitespace_normalized_substring_of_its_clause() -> (
    None
):
    texts = clause_texts()
    missing = [
        r.id
        for r in kept()
        if not quote_in_clause(r.evidence_quote or "", texts.get(r.citation.clause, ""))
    ]
    assert missing == []


def test_every_rule_cites_a_clause_inside_subsection_7_of_either_statute() -> None:
    outside = [
        r.citation.clause
        for r in draft().rules
        if not r.citation.clause.startswith(("166.04151(7)", "125.01055(7)"))
    ]
    assert outside == []


def test_the_scope_is_state_with_jurisdictions_12() -> None:
    scope = draft().scope
    assert (scope.applies_to, scope.jurisdictions) == ("state", ["12"])


def test_the_source_names_sb_102_as_amended_through_hb_1389_with_status_enacted() -> (
    None
):
    source = draft().source
    assert source.kind == "bill"
    assert source.bill_number == "SB 102 (2023) as amended through HB 1389 (2026)"
    assert source.status == "enacted"


def test_the_changelog_note_names_all_six_chapters_of_law() -> None:
    note = " ".join(entry.note for entry in draft().changelog)
    assert [ch for ch in CHAPTERS if ch not in note] == []


def test_no_rule_cites_section_196_1978() -> None:
    assert [r.id for r in draft().rules if "196.1978" in r.citation.clause] == []


def test_every_rule_is_approved_or_rejected_after_l0b() -> None:
    # L0b (V19, lead decision c07c711): no rule is left pending or edited
    assert {r.status for r in draft().rules} == {"approved", "rejected"}


def test_every_rejected_rule_says_why_in_its_note() -> None:
    # The verifier's rejections start "rejected: "; a reviewer's (V19 WP3, L0a and
    # D-1.27) name their source and "reject:" with the reason.
    rejected = [r for r in draft().rules if r.status == "rejected"]
    assert rejected
    bad = [
        r.id
        for r in rejected
        if not ((r.note or "").startswith("rejected: ") or "reject: " in (r.note or ""))
    ]
    assert bad == []


def test_only_approved_rules_name_a_reviewer() -> None:
    # L0b (V19, lead decision c07c711): approved rules name the lead; no rejected
    # or pending rule names one
    assert [
        r.id
        for r in draft().rules
        if (r.reviewer is not None) != (r.status == "approved")
    ] == []


def test_principle_rules_with_a_lookup_keep_registry_field_and_carry_a_table() -> None:
    # V19 WP3 (L0a): the optional local height caps r037/r070 and r042/r075 are
    # recorded on non-registry fields; every principle on a registry field reads a
    # table, and every principle names one.
    principles = [r for r in kept() if r.kind == "principle" and r.value is None]
    assert principles
    assert [r.id for r in principles if not r.lookup_table] == []
    registry = [r for r in principles if r.field in REGISTRY]
    assert registry and all(r.op == "reference" and r.reference for r in registry)


def test_the_lookup_file_has_a_coverage_line_counting_its_rows() -> None:
    found = re.match(r"(\d+) of ", str(lookup()["coverage"]))
    assert found is not None and int(found.group(1)) == len(lookup_rows())


def test_the_lookup_coverage_denominator_is_411_places_plus_67_counties() -> None:
    assert re.match(r"\d+ of 478\b", str(lookup()["coverage"])) is not None


def test_the_lookup_coverage_denominator_names_its_census_sources() -> None:
    sources = " ".join(str(s) for s in lookup()["coverage_sources"])
    assert "2025_gaz_place_12.txt" in sources
    assert "st12_fl_cou2020.txt" in sources


def test_every_lookup_row_has_a_source_url_an_opened_date_and_a_quote() -> None:
    incomplete = [
        row["name"]
        for row in lookup_rows()
        if not (
            str(row.get("source_url", "")).startswith("https://")
            and re.fullmatch(r"\d{4}-\d{2}-\d{2}", str(row.get("fetched", "")))
            and str(row.get("quote", "")).strip()
        )
    ]
    assert incomplete == []


def test_the_lookup_file_unit_equals_the_registry_unit_of_max_density() -> None:
    assert lookup()["unit"] == REGISTRY["max_density_du_per_acre"].unit


def test_every_lookup_row_density_is_a_number() -> None:
    bad = [
        row["name"]
        for row in lookup_rows()
        if not isinstance(row["max_density_du_per_acre"], int | float)
        or isinstance(row["max_density_du_per_acre"], bool)
    ]
    assert bad == []


def density_principles() -> list[Any]:
    return [
        r
        for r in draft().rules
        if r.kind == "principle" and r.field == "max_density_du_per_acre"
    ]


def test_the_draft_holds_a_principle_rule_for_maximum_density() -> None:
    assert density_principles() != []


def test_every_maximum_density_principle_rule_names_the_lookup_id() -> None:
    assert {r.lookup_table for r in density_principles()} == {lookup()["id"]}


def test_the_lookup_file_name_equals_its_id() -> None:
    assert LOOKUP.stem == lookup()["id"]


def test_every_lookup_quote_holding_a_pipe_is_marked_a_flattened_table_row() -> None:
    unmarked = [
        row["name"]
        for row in lookup_rows()
        if "|" in str(row["quote"]) and row.get("quote_form") != "flattened_table_row"
    ]
    assert unmarked == []
