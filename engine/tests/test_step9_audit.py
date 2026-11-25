"""Tests for step 9 of the extraction proof plan: the audit of pieces the AI gave no
rule (tools/step9_elusion.py) and the planted-rule test (tools/step9_plant.py). The
lead wrote them on 2026-11-24, before the code."""

from pathlib import Path

import pytest
from scipy.stats import beta

from tools.step9_elusion import Piece, elusion, risky, upper_bound


def test_upper_bound_is_the_exact_one_sided_95_bound() -> None:
    # 0 misses in 100 checked: the miss rate is at most about 3% (plan, step 9).
    assert upper_bound(0, 100) == pytest.approx(1 - 0.05 ** (1 / 100))
    assert upper_bound(0, 100) == pytest.approx(0.0295, abs=1e-4)
    assert upper_bound(0, 60) == pytest.approx(0.0487, abs=1e-4)
    assert upper_bound(3, 50) == pytest.approx(beta.ppf(0.95, 4, 47))
    assert upper_bound(0, 0) == 1.0


@pytest.mark.parametrize(
    ("text", "hit"),
    [
        ("A county shall approve the plan.", True),
        ("The county may not require a hearing.", True),
        ("except as provided in paragraph (b)", True),
        ("at least 40 percent of the units", True),
        ("within 600 feet of the site", True),
        ("3 stories, whichever is higher", True),
        ('As used in this section, the term "board" means the county board.', False),
        ("Section 4. Subsection (2) of section 553.80 is amended to read:", False),
    ],
)
def test_the_word_net_marks_pieces_that_can_hold_a_rule(text: str, hit: bool) -> None:
    assert risky(text) is hit


def _piece(pid: str, text: str = "The board shall act.") -> Piece:
    return Piece(id=pid, text=text)


def test_elusion_counts_key_rules_in_pieces_the_ai_left_without_a_rule() -> None:
    pieces = [
        _piece("Section 1, 125.01055(1)"),
        _piece("Section 1, 125.01055(2)"),
        _piece("Section 1, 125.01055(3)", "This paragraph is a heading only."),
        _piece("Section 2"),
    ]
    ai = {"Section 1, 125.01055(1)": 2}  # kept (not rejected) AI rules per piece
    key = [
        {"clause": "125.01055(1)", "field": "affordability_share"},
        {"clause": "125.01055(2)", "field": "fee_waiver_allowed"},
        {"clause": "125.01055(2)", "field": "fee_waiver_share"},
        {"clause": "Section 2", "field": "effective_date"},
    ]
    got = elusion(pieces, ai, key)
    assert got.no_rule == 3
    assert got.eluded_pieces == ["Section 1, 125.01055(2)", "Section 2"]
    assert got.eluded_rules == 3
    assert (got.no_rule_risky, got.eluded_risky) == (2, 2)


def test_a_key_rule_on_a_child_piece_is_not_charged_to_its_parent() -> None:
    pieces = [_piece("Section 1, 125.01055(7)"), _piece("Section 1, 125.01055(7)(a)")]
    key = [{"clause": "125.01055(7)(a)", "field": "approval_by_right"}]
    got = elusion(pieces, {"Section 1, 125.01055(7)(a)": 1}, key)
    assert got.no_rule == 1
    assert got.eluded_pieces == []


# Part 2: planted rules (plan step 9). A planted copy carries a marker and a compile
# refuses it unless the rules id says "planted-", so planted rules never enter a run.
BILL_HTML = (
    "<html><body><pre>\n"
    "    1         Section 1. Section 553.80, Florida Statutes, is amended to read:\n"
    "    2         553.80 Enforcement.\n"
    "    3         (7)(a) A local government may charge a fee for a permit.\n"
    "    4         (b) The fee must be reasonable.\n"
    "</pre></body></html>\n"
)


def test_a_plant_is_underlined_new_text_at_the_end_of_its_line() -> None:
    from b2p.compiler import pieces

    from tools.step9_plant import MARKER, plant

    plants = [
        {
            "line": 3,
            "text": "The fee may not exceed 2 percent of the building value.",
            "expect": {
                "field": "fee_cap_share_of_value",
                "op": "at_most",
                "value": 0.02,
            },
        }
    ]
    html, key = plant(BILL_HTML, plants)
    assert MARKER in html
    assert '<u class="Insert">The fee may not exceed 2 percent' in html
    ledger = pieces.build_pieces(pieces.html_marked_lines(html), source="html")
    (piece,) = [p for p in ledger.pieces if "2 percent" in p.after]
    assert piece.id.endswith("553.80(7)(a)")
    (rule,) = key
    assert rule["clause"] == "553.80(7)(a)"
    assert rule["evidence_quote"] == plants[0]["text"].rstrip(".")
    assert (rule["field"], rule["value"]) == ("fee_cap_share_of_value", 0.02)


def test_a_compile_refuses_a_planted_copy_unless_the_id_says_planted(
    tmp_path: Path,
) -> None:
    from b2p.compiler import assemble
    from b2p.compiler.provider import RECORDED_TARGET

    from tools.step9_plant import plant

    html, _ = plant(BILL_HTML, [{"line": 4, "text": "Planted.", "expect": {}}])
    bill = tmp_path / "planted.html"
    bill.write_text(html, "utf-8")
    log = assemble.compile_bill(
        [bill],
        lambda r: {"answers": []},
        provider="fake",
        model="fake",
        target=RECORDED_TARGET,
        rules_id="sb1080",
        title="x",
        out=tmp_path / "d.yaml",
        statute_cache=tmp_path,
        pieces=True,
    )
    assert log.status == "failed"
    assert (log.error or "").startswith("planted_copy")


def test_a_plant_is_found_by_field_and_value_and_a_trap_by_its_absence() -> None:
    from tools.step9_plant import score_plants

    key = [
        {
            "clause": "553.80(7)(a)",
            "field": "parking_reduction_share",
            "value": 0.25,
            "lookup_table": None,
            "evidence_quote": "parking is reduced by 25 percent",
        },
        {
            "clause": "553.80(7)(b)",
            "field": None,
            "forbid": "adu_allowed_by_right",
            "value": None,
            "lookup_table": None,
            "evidence_quote": "A county may adopt an ordinance to allow ADUs",
        },
    ]
    ai = [
        {
            "citation": {"clause": "Section 3, 553.80(7)(a)"},
            "field": "parking_reduction_share",
            "value": 0.25,
            "status": "pending",
            "evidence_quote": "parking is reduced by 25 percent",
        },
        {
            "citation": {"clause": "Section 3, 553.80(7)(b)"},
            "field": "adu_allowed_by_right_local_option",
            "value": True,
            "status": "pending",
            "evidence_quote": "A county may adopt an ordinance to allow ADUs",
        },
    ]
    assert [r["result"] for r in score_plants(ai, key)] == ["found", "trap held"]
    ai[1]["field"] = "adu_allowed_by_right"
    ai[0]["status"] = "rejected"
    assert [r["result"] for r in score_plants(ai, key)] == ["missed", "trap failed"]
