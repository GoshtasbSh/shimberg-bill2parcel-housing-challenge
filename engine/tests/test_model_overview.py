"""Checks docs/MODEL_AND_ASSUMPTIONS.md, the Model & Assumptions Overview the Official
Rules section 7a item 4 require: the seven required topics are its numbered headings in
the rules' order, it stays inside the 25-page limit, and results are labelled Alachua.
Session V21 made it (TL-4 draft, lead request 2026-11-22)."""

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
DOC = ROOT / "docs/MODEL_AND_ASSUMPTIONS.md"

# Official Rules section 7a item 4, word for word (the bullet text before each ";").
HEADINGS = (
    "Purpose and scope",
    "Core assumptions and their rationale",
    "Data sources and data cleaning steps",
    "Methodological approach (equations, logic flows, scenario definitions)",
    "Limitations and known edge cases",
    "Sensitivity notes (what changes when input changes)",
    "Intended users and appropriate use cases",
)
# 25 single-spaced pages at about 500 words a page, with room for tables: a word
# budget well under the limit (estimate, design choice).
MAX_WORDS = 11_000


def _text() -> str:
    return DOC.read_text(encoding="utf-8")


def test_the_seven_required_headings_are_numbered_in_the_rules_order() -> None:
    found = re.findall(r"^## (\d+)\. (.+)$", _text(), flags=re.M)
    assert found == [(str(i), h) for i, h in enumerate(HEADINGS, 1)]


def test_the_overview_stays_inside_the_page_limit() -> None:
    assert len(_text().split()) <= MAX_WORDS


def test_results_are_labelled_alachua_and_statewide_is_pending() -> None:
    t = _text()
    assert "Alachua" in t and "statewide" in t.lower()
    assert "TL-6" in t
    assert "—" not in t  # no em dashes
