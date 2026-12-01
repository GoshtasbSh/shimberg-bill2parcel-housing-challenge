"""Checks the methods catalogue the Data and methods page shows (team lead live check
2026-11-23): the model equations as the default option rule states them, and every
registered method with its slot, version, formula, plain gloss and its sources. Live
test 2026-11-30 BUG-28 added the plain-words checks (no internal ids, cited logit,
ceiling named a team estimate, verified Terner brief, ADU notes)."""

import json
import re
from pathlib import Path
from typing import Any

import pytest
from b2p.public import method_catalog


def test_the_catalogue_lists_every_registered_method_with_its_sources() -> None:
    from b2p import methods

    cat = method_catalog()
    rows = {(m["slot"], m["id"]) for m in cat["methods"]}
    assert rows == {(s, i) for s, d in methods.REGISTRY.items() for i in d}
    defaults = {m["slot"]: m["id"] for m in cat["methods"] if m["default"]}
    assert defaults == dict(methods.DEFAULTS)
    for m in cat["methods"]:
        assert m["formula"] and m["gloss"] and m["version"]
        assert m["sources"], m["id"]


def test_the_equations_follow_the_default_option_rule() -> None:
    cat = method_catalog()
    titles = [e["title"] for e in cat["equations"]]
    assert titles[0] == "Margin of each building option"
    assert titles[-1] == "The bill's effect"
    assert all(e["formula"] and e["source"] for e in cat["equations"])
    # the default option rule (smooth_max) states its own choice equation
    assert not any("argmax g" in e["formula"] for e in cat["equations"])


# Live test 2026-11-30 BUG-28: the Methods tab payload in plain words for a judge.
INTERNAL_ID = re.compile(
    r"\bD-\d+\.\d+|A1-5a|A2-M\d|AMENDMENT-A\d|protocol\.yaml|\bARCH-\d|"
    r"team lead, 2026|\bV\d\d[a-z]?\b"
)


def _shown(cat: dict[str, Any]) -> list[str]:
    """Every user-facing string of the payload (refs, the machine field, left out)."""
    out: list[str] = []
    for e in cat["equations"]:
        out += [e["title"], e["formula"], e["body"], e["source"]]
        out += e["source_lines"] + e["notes"]
    for m in cat["methods"]:
        out += [m["formula"], m["gloss"], *m["sources"], *m["notes"]]
    return out


def _eq(cat: dict[str, Any], word: str) -> dict[str, Any]:
    return next(e for e in cat["equations"] if word in e["title"])


def _row(cat: dict[str, Any], mid: str) -> dict[str, Any]:
    return next(m for m in cat["methods"] if m["id"] == mid)


def test_no_internal_id_reaches_a_user_facing_string_and_refs_keep_them() -> None:
    cat = method_catalog()
    bad = [s for s in _shown(cat) if INTERNAL_ID.search(s)]
    assert bad == []
    assert any(INTERNAL_ID.search(r) for e in cat["equations"] for r in [e["refs"]])
    assert all(isinstance(m["refs"], list) for m in cat["methods"])


def test_every_equation_lists_one_source_per_line() -> None:
    for e in method_catalog()["equations"]:
        assert e["source_lines"], e["title"]
        assert e["source"] == "; ".join(e["source_lines"])


def test_the_logit_steps_cite_train_and_state_the_iia_caveat() -> None:
    cat = method_catalog()
    weigh = _eq(cat, "weighs in")
    text = " ".join(weigh["source_lines"])
    assert "eq. 3.6 p.36" in text and "eq. 3.10 p.55" in text
    assert "design choice" not in text
    assert any("IIA" in n and "p.46" in n for n in weigh["notes"])
    row = " ".join(_row(cat, "smooth_max")["sources"])
    assert "eq. 3.6 p.36" in row and "eq. 3.10 p.55" in row
    assert any("IIA" in n for n in _row(cat, "smooth_max")["notes"])


def test_beta_zero_is_said_in_plain_words_with_the_sweep_pointer() -> None:
    notes = " ".join(_eq(method_catalog(), "Chance of a permit")["notes"])
    assert "beta is 0" in notes and "does not depend on the profit margin" in notes
    assert "Sensitivity tab" in notes


def test_the_ceiling_is_a_team_estimate_with_its_formula_and_floor() -> None:
    row = _row(method_catalog(), "bebr_identity")
    text = " ".join(row["sources"] + row["notes"])
    assert "team estimate" in text and "not a BEBR figure" in text
    assert "(314,600 - 298,485) / 5 / 2.32 = 1,389.2" in text
    assert "2021-2025" in text and "Census BPS permits" in text
    assert "11,648" not in text  # a typed count: the run's Results page shows it
    assert "ceiling_binds_share" in text


def test_the_margin_cites_the_verified_terner_brief_with_its_link() -> None:
    src = " ".join(_eq(method_catalog(), "Margin")["source_lines"])
    assert "Casey" in src and "p.12" in src and "endnote 24 p.22" in src
    assert (
        "https://ternercenter.berkeley.edu/wp-content/uploads/2022/10/"
        "Dashboard-Brief-Final.pdf" in src
    )


def test_the_five_year_step_states_the_adu_factor_no_shock_and_the_plat_floor() -> None:
    eq = _eq(method_catalog(), "five years")
    assert "(1 - (1 - P_adu)^5) x (1 - P)^5" in eq["formula"]
    notes = " ".join(eq["notes"])
    assert "no shock term" in notes
    assert "new plats" in notes and "below the observed" in notes
    assert "Gainesville" in notes and "no ADU class" in notes
    assert "spread across simulated futures not shown" in " ".join(
        _eq(method_catalog(), "Chance of a permit")["notes"]
    )


def test_the_alpha_note_matches_the_fitted_file() -> None:
    """The note says alpha is one value per class at beta 0: check the file."""
    files = sorted(
        (Path(__file__).resolve().parents[2] / "validation" / "fitted").glob(
            "12001-*.json"
        )
    )
    if not files:
        pytest.skip("no fitted file here")
    d = json.loads(files[0].read_bytes())
    draws = d["alpha_smooth_by_beta"]["0.0"]["12001"]
    for c in range(len(draws[0])):
        vals = {r[c] for r in draws}
        assert len(vals) == 1, c


# Fix round F2 round 2: the app gates (app/src/outcome-literals.test.ts, the count of
# homes or units; app/src/api/vocab-literals.test.ts, bare "draws") hold for the
# payload text too, as How it works ships the same lines.
COUNT_LITERAL = re.compile(
    r"(?<![\w.$])\d{1,3}(?:,\d{3})+\s+(?:extra\s+|more\s+|new\s+)?"
    r"(?:homes|units|lots|dwellings)\b",
    re.IGNORECASE,
)


def test_no_count_literal_and_no_bare_draws_in_the_payload() -> None:
    shown = _shown(method_catalog())
    assert [s for s in shown if COUNT_LITERAL.search(s)] == []
    assert [s for s in shown if re.search(r"\bdraws\b", s, re.IGNORECASE)] == []
