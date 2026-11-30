"""Tests of the How it works sources (D6; V17 WP3, lead decision "V17 app feature
gate" option (a)): app/src/content/model-sources.ts is generated from b2p.hazard
EQUATIONS and the b2p.methods registry and never edited by hand.

They check that the committed file equals the generator's output, that every
registry entry has one row with its own id, version, status and citation, and that
every equation cites a source or carries the design-choice label. Session V17 made them.
"""

import importlib.util
from pathlib import Path
from types import ModuleType

from b2p import hazard, methods

ROOT = Path(__file__).resolve().parents[2]
TARGET = ROOT / "app" / "src" / "content" / "model-sources.ts"


def tool() -> ModuleType:
    spec = importlib.util.spec_from_file_location(
        "how_sources_tool", ROOT / "tools" / "how_sources.py"
    )
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_the_committed_app_source_equals_the_generator_output() -> None:
    assert TARGET.read_text(encoding="utf-8") == tool().render(), (
        "app/src/content/model-sources.ts is stale: run "
        "`uv run python -I tools/how_sources.py`"
    )


def test_the_check_mode_fails_on_a_stale_file(tmp_path: Path) -> None:
    t = tool()
    stale = tmp_path / "model-sources.ts"
    stale.write_text("// stale\n", encoding="utf-8")
    assert t.main(["--check", str(stale)]) == 1
    assert t.main([str(stale)]) == 0
    assert t.main(["--check", str(stale)]) == 0


def test_one_row_per_registry_entry_with_its_own_numbers() -> None:
    rows = hazard.how_sources()["methods"]
    want = [(s, i) for s, d in methods.REGISTRY.items() for i in d]
    assert [(r["slot"], r["method"]) for r in rows] == want
    defaults = methods.default_methods()
    for r in rows:
        spec = methods.REGISTRY[r["slot"]][r["method"]]
        assert r["version"] == spec.version
        assert r["default"] == (defaults[r["slot"]] == f"{spec.id}@{spec.version}")
        assert r["formula"] == spec.formula and r["gloss"] == spec.gloss
        if spec.citation_ids == methods.DESIGN_CHOICE:
            assert r["status"] == methods.DESIGN_CHOICE and r["citation"] == ""
        else:
            assert r["status"] == "sourced"
            assert r["citation"] == "; ".join(
                methods.CITATIONS[c] for c in spec.citation_ids
            )
        assert r["backtested"] is False  # no pass_rule in protocol.yaml until V26


def test_every_equation_cites_a_source_or_the_design_choice_label() -> None:
    eqs = hazard.how_sources()["equations"]
    assert len(eqs) == len(hazard.EQUATIONS) == 5
    for e in eqs:
        assert e["title"] and e["formula"] and e["body"] and e["source"]
    text = " ".join(e["formula"] for e in eqs)
    # The model's own forms (D-1.1, team lead 2026-11-11), never the retired ones.
    assert "RLV / acquisition - 1" in text
    # V30 F5: the chance equation is the default option rule's (smooth_max@2.0.0:
    # logistic of the log-sum plus the shock; max_g: alpha + shock + beta x g).
    assert (
        "logistic(alpha[county, class] + shock + beta x g)" in text
        or "logistic(z + shock)" in text
    )
    assert "(1 - (1 - P)^5)" in text
    assert "(RLV - acq" not in text and "take_up" not in text


def test_no_em_dash_in_the_sources() -> None:
    blob = repr(hazard.how_sources())
    assert "\u2014" not in blob and "\u2013" not in blob


# Live test 2026-11-30 BUG-28 (fix round F2): the How it works page speaks in the same
# plain words as the Methods tab: the generated file carries no internal decision id,
# the logit steps cite Train, and the default option rule is not called a design choice.
_INTERNAL_ID = r"\bD-\d+\.\d+|A1-5a|A2-M\d|AMENDMENT-A\d|protocol\.yaml|team lead, 2026"


def test_the_generated_how_it_works_text_is_plain() -> None:
    import re

    text = tool().render()
    body = text.split("export const MODEL_EQUATIONS", 1)[1]
    assert re.findall(_INTERNAL_ID, body) == []
    eqs = tool().plain_sources()["equations"]
    weigh = next(e for e in eqs if "weighs in" in e["title"])
    assert "eq. 3.6 p.36" in weigh["source"] and "eq. 3.10 p.55" in weigh["source"]
    assert "design choice" not in weigh["source"].lower()
    margin = eqs[0]["source"]
    assert "Dashboard-Brief-Final.pdf" in margin and "endnote 24 p.22" in margin
    five = next(e for e in eqs if "five years" in e["title"])
    assert "(1 - (1 - P_adu)^5) x (1 - P)^5" in five["formula"]
    rows = {r["method"]: r for r in tool().plain_sources()["methods"]}
    assert rows["smooth_max"]["status"] == "sourced"
    assert "eq. 3.10 p.55" in rows["smooth_max"]["citation"]
    assert "team estimate" in rows["bebr_identity"]["citation"]
    assert rows["max_units"]["status"] == methods.DESIGN_CHOICE


def test_the_plain_text_has_one_source_with_the_methods_tab() -> None:
    from b2p.public import method_catalog

    cat = {e["title"]: e for e in method_catalog()["equations"]}
    for e in tool().plain_sources()["equations"]:
        assert e["source"] == cat[e["title"]]["source"], e["title"]
        assert e["formula"] == cat[e["title"]]["formula"], e["title"]
