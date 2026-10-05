# These tests check the Live Local draft rules file and its max-density lookup table.
# Session 07 made them; the draft is compiled from subsection (7) of ss. 166.04151 and
# 125.01055 (2026 text) and stays pending until the user reviews it by hand.
import re
from pathlib import Path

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


def lookup() -> dict[str, object]:
    return read_yaml(LOOKUP)


def lookup_rows() -> list[dict[str, object]]:
    rows = lookup()["rows"]
    assert isinstance(rows, list)
    return rows


def test_the_live_local_file_validates_as_a_rules_file() -> None:
    assert draft().id == "livelocal"


def test_every_rule_quote_is_a_whitespace_normalized_substring_of_its_clause() -> None:
    texts = clause_texts()
    missing = [
        r.id
        for r in draft().rules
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


def test_every_draft_rule_is_pending() -> None:
    assert {r.status for r in draft().rules} == {"pending"}


def test_principle_rules_with_a_lookup_keep_the_registry_field_name_and_carry_lookup_table() -> (  # noqa: E501
    None
):
    principles = [r for r in draft().rules if r.kind == "principle" and r.value is None]
    assert principles
    bad = [r.id for r in principles if r.field not in REGISTRY or not r.lookup_table]
    assert bad == []


def test_the_lookup_file_has_a_coverage_line_counting_its_rows() -> None:
    coverage = str(lookup()["coverage"])
    found = re.match(r"(\d+) of ", coverage)
    assert found is not None
    assert int(found.group(1)) == len(lookup_rows())


def test_the_lookup_coverage_denominator_names_its_census_sources() -> None:
    sources = " ".join(str(s) for s in lookup()["coverage_sources"])  # type: ignore[attr-defined]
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


def test_every_lookup_row_unit_is_du_per_acre() -> None:
    assert lookup()["unit"] == REGISTRY["max_density_du_per_acre"].unit
    assert all(
        isinstance(row["max_density_du_per_acre"], int | float) for row in lookup_rows()
    )


def test_the_principle_rule_for_maximum_density_points_to_the_lookup_file() -> None:
    density = [
        r
        for r in draft().rules
        if r.kind == "principle" and r.field == "max_density_du_per_acre"
    ]
    assert density
    assert {r.lookup_table for r in density} == {lookup()["id"]}
    assert LOOKUP.stem == lookup()["id"]
