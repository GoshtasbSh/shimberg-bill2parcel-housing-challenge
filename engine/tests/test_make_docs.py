"""Tests of make docs (ARCH-26, D-4.9 docs side, AMENDMENT-A2 A2-1, A2-6, A2-M8):
tools/make_docs.py writes the generated parts of docs/method.md, README.md and the
whole of docs/method/ADDING-A-METHOD.md from code, so the docs cannot drift.

They check that the committed files equal the generator output, that the method
doc's versions, assumption keys, equations, methods registry and clause-ledger totals
come from code, that retired take-up and veto text is gone, that the registry gate
refuses a planted entry, and that the README scope lines hold. Session V34 made them.
"""

import dataclasses
import importlib.util
import re
import shutil
import subprocess
from pathlib import Path
from types import ModuleType

import pytest
import yaml
from b2p import hazard, methods

ROOT = Path(__file__).resolve().parents[2]
METHOD = ROOT / "docs" / "method.md"
ADDING = ROOT / "docs" / "method" / "ADDING-A-METHOD.md"
README = ROOT / "README.md"
ASSUMPTIONS = ROOT / "assumptions" / "fl-2026q3.yaml"
# An assumption-set version as hand text cites it: "assumptions 1.6.0" or
# "fl-2026q3 1.6.0".
re_versions = re.compile(r"(?:assumptions|fl-2026q3)\s+(\d+\.\d+\.\d+)")


def tool() -> ModuleType:
    spec = importlib.util.spec_from_file_location(
        "make_docs_tool", ROOT / "tools" / "make_docs.py"
    )
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _assumption_set() -> dict:
    return yaml.safe_load(ASSUMPTIONS.read_text(encoding="utf-8"))


# 1. idempotent and committed
def test_make_docs_has_a_target_and_the_committed_docs_are_current() -> None:
    makefile = (ROOT / "Makefile").read_text(encoding="utf-8")
    assert "\ndocs:" in makefile, "Makefile has no docs target"
    stale = tool().check(ROOT)
    assert stale == [], f"stale generated docs, run make docs: {stale}"


def test_check_mode_reports_a_hand_edit(tmp_path: Path) -> None:
    t = tool()
    rendered = t.render_all(ROOT)
    for rel, text in rendered.items():
        dest = tmp_path / rel
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_text(text, encoding="utf-8")
    assert t.check(tmp_path, source_root=ROOT) == []
    edited = tmp_path / "docs" / "method.md"
    edited.write_text(
        edited.read_text(encoding="utf-8").replace(
            f"version {_assumption_set()['version']})", "version 1.3.0)"
        ),
        "utf-8",
    )
    assert t.check(tmp_path, source_root=ROOT) == ["docs/method.md"]


def test_rendering_twice_gives_the_same_bytes() -> None:
    t = tool()
    assert t.render_all(ROOT) == t.render_all(ROOT)


def test_a_missing_marker_is_refused() -> None:
    t = tool()
    with pytest.raises(ValueError, match="marker"):
        t.splice("no markers here\n", "versions", "x\n")


# 2. versions come from the assumption set
def test_method_versions_match_the_assumption_set() -> None:
    version = _assumption_set()["version"]
    text = METHOD.read_text(encoding="utf-8")
    assert f"`assumptions/fl-2026q3.yaml` (version {version})" in text
    assert f"## 8. Every assumption key (fl-2026q3 {version})" in text
    assert "(version 1.3.0)" not in text
    assert "## 8. Every assumption key (fl-2026q3 1.6.0)" not in text


def test_an_older_assumption_version_appears_only_in_a_dated_historical_run() -> None:
    """Hand-written lines may cite an older set version only inside a paragraph that
    says it is a historical run (V34 WP2 fix 4)."""
    current = _assumption_set()["version"]
    text = METHOD.read_text(encoding="utf-8")
    for para in text.split("\n- "):
        for found in set(re_versions.findall(para)) - {current}:
            assert "Historical run" in para, (found, para[:120])


def test_an_entry_without_a_distribution_renders_as_fixed() -> None:
    """distribution is optional in b2p.assumptions (default Fixed); make docs must
    not need it (found after the 2026-11-21 restore, set 1.13.1)."""
    t = tool()
    assert t._value({"key": "k", "value": 0.2}) == "0.2"
    dist = {"kind": "uniform", "low": 0.1, "high": 0.3}
    assert t._value({"key": "k", "value": 0.2, "distribution": dist}) == (
        "0.2 (uniform low 0.1, high 0.3)"
    )


def test_every_assumption_key_has_one_row() -> None:
    text = METHOD.read_text(encoding="utf-8")
    for entry in _assumption_set()["assumptions"]:
        assert text.count(f"| `{entry['key']}` |") >= 1, entry["key"]


# 3. retired model text is gone (D5, D-4.10)
def test_retired_veto_text_is_gone_from_the_generated_sections() -> None:
    keys = {e["key"] for e in _assumption_set()["assumptions"]}
    text = METHOD.read_text(encoding="utf-8")
    for retired in ("local_veto_probability", "veto_expected_value"):
        if retired not in keys:
            assert f"`{retired}`" not in text, retired


def test_take_up_keys_still_in_the_set_are_labelled_as_the_legacy_path() -> None:
    keys = [e["key"] for e in _assumption_set()["assumptions"]]
    take_up = [k for k in keys if k.startswith("take_up_rate")]
    text = METHOD.read_text(encoding="utf-8")
    if take_up:
        assert "legacy run path" in text
        assert "D-4.10" in text


# 4. equations and the methods registry from code
def test_every_equation_and_registry_entry_is_in_the_method_doc() -> None:
    text = METHOD.read_text(encoding="utf-8")
    for eq in hazard.equations():  # V30 F5: the default option rule's equations
        assert eq["formula"] in text, eq["title"]
    assert "## Methods registry" in text
    for slot, entries in methods.REGISTRY.items():
        for spec in entries.values():
            assert f"| {slot} | {spec.id} | {spec.version} |" in text, spec.id


def test_the_adding_guide_lists_only_built_slots() -> None:
    text = ADDING.read_text(encoding="utf-8")
    low = text.lower()
    for slot, entries in methods.REGISTRY.items():
        assert f"| {slot} |" in text
        for spec in entries.values():
            assert spec.id in text
    for step in (
        "open and quote the source",
        "monotone_in_z",
        "needs_refit",
        "revert",
        "Alachua",
        "never edit the defaults",
    ):
        assert step.lower() in low, step


# 5. registry gate
def _test_root(tmp_path: Path) -> Path:
    """A planted checkout: one test file with a function, a parametrized function and
    a test class, and one bench case named hazard_evaluate."""
    (tmp_path / "engine" / "tests").mkdir(parents=True)
    (tmp_path / "bench" / "cases").mkdir(parents=True)
    (tmp_path / "bench" / "cases" / "x.py").write_text('name = "hazard_evaluate"\n')
    (tmp_path / "engine" / "tests" / "test_x.py").write_text(
        "def test_f():\n    pass\n\n\n"
        "class TestA:\n    def test_m(self):\n        pass\n\n"
        "    async def test_n(self):\n        pass\n"
    )
    return tmp_path


@pytest.mark.parametrize(
    ("test_id", "ok"),
    [
        ("engine/tests/test_x.py::test_f", True),
        ("engine/tests/test_x.py::test_f[case-1]", True),
        ("engine/tests/test_x.py::TestA::test_m", True),
        ("engine/tests/test_x.py::TestA::test_n", True),
        ("engine/tests/test_x.py::TestA::test_missing", False),
        ("engine/tests/test_x.py::test_m", False),
        ("engine/tests/test_x.py::TestB::test_m", False),
        ("engine/tests/test_x.py::TestA", False),
        ("engine/tests/test_none.py::test_f", False),
    ],
)
def test_the_gate_resolves_function_and_class_method_tests(
    tmp_path: Path, test_id: str, ok: bool
) -> None:
    root = _test_root(tmp_path)
    problems = tool().registry_problems(_planted(test_ids=(test_id,)), root)
    assert (problems == []) is ok, problems


def test_the_shipped_registry_passes_the_gate() -> None:
    assert tool().registry_problems(methods.REGISTRY, ROOT) == []


def _planted(**changes: object) -> dict:
    base = methods.REGISTRY["demand_ceiling"]["bebr_identity"]
    spec = dataclasses.replace(base, **changes)
    return {"demand_ceiling": {spec.id: spec}}


@pytest.mark.parametrize(
    ("changes", "word"),
    [
        ({"citation_ids": ()}, "citation"),
        ({"citation_ids": ("NO-SUCH-ROW",)}, "citation"),
        ({"contract": ""}, "contract"),
        ({"test_ids": ()}, "test"),
        ({"test_ids": ("engine/tests/test_hazard.py::test_no_such_test",)}, "test"),
        ({"bench_row": ""}, "bench"),
        ({"bench_row": "no_such_case"}, "bench"),
        ({"id": "take_up_rate_adu"}, "refused"),
        ({"formula": "permits x (1 - local veto)"}, "refused"),
    ],
)
def test_a_planted_entry_fails_the_gate(changes: dict, word: str) -> None:
    problems = tool().registry_problems(_planted(**changes), ROOT)
    assert problems, changes
    assert any(word in p for p in problems), problems


def test_make_docs_refuses_to_write_when_the_gate_fails(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    t = tool()
    monkeypatch.setattr(t, "registry_problems", lambda reg, root: ["planted"])
    with pytest.raises(SystemExit):
        t.main(["--check"])


# A1-5 (AMENDMENT-A1, worklist row 37): every equation the method doc prints cites its
# opened source; a planted equation without one fails the gate and nothing is written.
def test_every_shipped_equation_cites_a_source() -> None:
    assert tool().equation_problems(hazard.equations()) == []


@pytest.mark.parametrize("source", [None, "", "   "])
def test_a_planted_equation_without_a_source_fails_the_gate(
    monkeypatch: pytest.MonkeyPatch, source: str | None
) -> None:
    t = tool()
    planted = [dict(eq) for eq in hazard.equations()]
    if source is None:
        del planted[0]["source"]
    else:
        planted[0]["source"] = source
    problems = t.equation_problems(planted)
    assert problems == [f"equation {planted[0]['title']!r}: no source (A1-5)"]
    monkeypatch.setattr(t.hazard, "equations", lambda: planted)
    with pytest.raises(SystemExit):
        t.main(["--check"])
    with pytest.raises(ValueError, match="no source"):
        t.block_equations(t.Sources(ROOT))


# 6. clause-ledger totals per compiled bill
def test_every_clause_ledger_total_is_in_the_method_doc() -> None:
    text = METHOD.read_text(encoding="utf-8")
    ledgers = sorted((ROOT / "rules").glob("*-clause-ledger.md"))
    assert ledgers
    for md in ledgers:
        lines = md.read_text(encoding="utf-8").splitlines()
        first = next(
            line for line in lines if line.startswith("- ") and "clauses" in line
        )
        assert first[2:] in text, md.name
        assert md.name in text


# 7. compiler-eval confidence table
def test_wilson_interval_known_values() -> None:
    from b2p.compiler.evaluation import wilson

    lo, hi = wilson(0, 0)
    assert (lo, hi) == (None, None)
    lo, hi = wilson(5, 10)
    assert lo == pytest.approx(0.2366, abs=1e-4)
    assert hi == pytest.approx(0.7634, abs=1e-4)
    lo, hi = wilson(10, 10)
    assert lo == pytest.approx(0.7225, abs=1e-4)
    assert hi == 1.0


def test_confidence_outside_0_1_is_clamped_and_nan_is_refused() -> None:
    """A confidence below 0 goes to the lowest bin and above 1 to the highest (it
    once fell through to the top bin); NaN has no bin and is refused (checker LOW)."""
    from b2p.compiler.evaluation import confidence_bins

    rows = confidence_bins([(-0.2, False), (1.7, True)])
    assert (rows[0]["n"], rows[0]["unmatched"]) == (1, 1)
    assert (rows[-1]["n"], rows[-1]["matched"]) == (1, 1)
    with pytest.raises(ValueError, match="NaN"):
        confidence_bins([(float("nan"), True)])


def test_confidence_bins_count_matched_and_unmatched() -> None:
    from b2p.compiler.evaluation import CONFIDENCE_BINS, confidence_bins

    rows = confidence_bins([(0.95, True), (0.95, False), (0.55, True), (1.0, True)])
    assert [r["bin"] for r in rows] == [b[2] for b in CONFIDENCE_BINS]
    top = rows[-1]
    assert (top["n"], top["matched"], top["unmatched"]) == (3, 2, 1)
    low = next(r for r in rows if r["n"] == 1)
    assert low["matched"] == 1
    assert sum(r["n"] for r in rows) == 4


def test_the_committed_evaluation_has_the_confidence_table() -> None:
    import json

    data = json.loads(
        (ROOT / "evidence" / "compiler-accuracy.json").read_text(encoding="utf-8")
    )
    table = data["totals"]["all"]["confidence_vs_match"]
    assert sum(r["n"] for r in table) == data["totals"]["all"]["proposed"]
    assert "## Compiler confidence and match" in METHOD.read_text(encoding="utf-8")


# 9. README scope lines (A2-6, A4, A1-d; lead decision "V34 prep answers" 3)
def test_readme_scope_lines() -> None:
    text = README.read_text(encoding="utf-8")
    assert "Alachua first; statewide run pending" in text
    assert "parcel view in the local workbench only" in text
    assert "legislative and housing-finance staff" in text
    assert (
        "not a permitting, zoning-verification, plan-review or legal-conflict tool"
        in text
    )
    assert "A statewide view shows" not in text
    assert "make figma-diff" in text and "private design pack" in text


def test_make_docs_writes_nothing_outside_its_targets(tmp_path: Path) -> None:
    git = shutil.which("git")
    assert git is not None
    status = [git, "status", "--porcelain"]
    before = subprocess.run(  # noqa: S603 (fixed argument list)
        status, cwd=ROOT, capture_output=True, text=True
    ).stdout
    assert tool().main(["--check"]) == 0
    after = subprocess.run(  # noqa: S603 (fixed argument list)
        status, cwd=ROOT, capture_output=True, text=True
    ).stdout
    assert before == after
