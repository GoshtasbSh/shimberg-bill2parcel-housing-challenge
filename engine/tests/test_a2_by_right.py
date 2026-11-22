"""A2 gate tests (AMENDMENT-A2, DESIGN-CHANGES-A2): every Figure of a scenario whose
approved rules switch parcels to by-right or administrative approval carries the line
"Time saved by by-right approval is not modelled; only the discretionary review fee
is."; a scenario without such a rule does not. Session V30 (A2 block) made them; the
rules file is a synthetic copy of the fees benchmark with one planted rule."""

import json
from pathlib import Path
from typing import Any

import pytest
import yaml
from b2p.figure import BY_RIGHT_LINE, AnswersFile, answers_from_run
from b2p.runs import run_simulation
from synth_store import build_sample, write_illustrative_assumptions

ROOT = Path(__file__).resolve().parents[2]
SCENARIO = "fees-benchmark-by-right"


def rules_with_a_by_right_rule(path: Path, value: bool) -> Path:
    data: dict[str, Any] = yaml.safe_load(
        (ROOT / "rules" / "fees-benchmark.yaml").read_text(encoding="utf-8")
    )
    data["id"] = SCENARIO if value else f"{SCENARIO}-off"
    extra = json.loads(json.dumps(data["rules"][0]))
    extra.update(
        id="synthetic-by-right",
        field="approval_by_right",
        value=value,
        unit="none",
        citation={
            "clause": "Synthetic Sec. 7(a)",
            "line_start": None,
            "line_end": None,
        },
        evidence_quote="Synthetic text for the V30 A2 gate test.",
    )
    data["rules"].append(extra)
    path.write_text(yaml.safe_dump(data, sort_keys=False), encoding="utf-8")
    return path


@pytest.fixture(scope="module")
def runs(tmp_path_factory: pytest.TempPathFactory) -> tuple[Path, Path]:
    base = tmp_path_factory.mktemp("a2-by-right")
    data = build_sample(base / "data")
    a = write_illustrative_assumptions(data / "illustrative.yaml")
    on = rules_with_a_by_right_rule(base / f"{SCENARIO}.yaml", True)
    off = rules_with_a_by_right_rule(base / f"{SCENARIO}-off.yaml", False)
    common: dict[str, Any] = {
        "draws": 16,
        "seed": 7,
        "metric": "permits_authorized",
        "data": data,
        "assumptions": a,
    }
    first = run_simulation([11], ["adu-benchmark", str(on)], base / "on", **common)
    second = run_simulation([11], [str(off)], base / "off", **common)
    return first, second


def figures(run: Path) -> AnswersFile:
    return answers_from_run(run)


def test_a_by_right_rule_puts_the_approval_time_line_on_every_figure_of_its_scenario(
    runs: tuple[Path, Path],
) -> None:
    on, _ = runs
    m = json.loads((on / "manifest.json").read_text(encoding="utf-8"))
    assert m["rules_simulated"][SCENARIO]["by_right"] is True
    mine = [f.root for f in figures(on).figures if f.root.scenario == SCENARIO]
    assert {f.level for f in mine} == {"state", "county"}
    for f in mine:
        assert BY_RIGHT_LINE in f.cannot_say


def test_a_scenario_without_a_by_right_rule_has_no_such_line(
    runs: tuple[Path, Path],
) -> None:
    on, off = runs
    m = json.loads((on / "manifest.json").read_text(encoding="utf-8"))
    assert m["rules_simulated"]["adu-benchmark"].get("by_right", False) is False
    for f in figures(on).figures:
        if f.root.scenario != SCENARIO:
            assert BY_RIGHT_LINE not in f.root.cannot_say
    # A planted approval_by_right rule set to false switches nothing.
    for f in figures(off).figures:
        assert BY_RIGHT_LINE not in f.root.cannot_say
