"""Checks design decision D-1.7: the Florida Live Local Act is a prior only, never a
validation check. No backtest, pass-rule, rolling-origin or vintage input names a Live
Local source, and the one repository use of the Live Local study is the cited context of
a 1.x take-up prior. Session F7 made it (lead request 2026-11-23, worklist row 25)."""

import re
from pathlib import Path
from typing import Any, cast

import pytest
from b2p.rules import read_yaml

ROOT = Path(__file__).resolve().parents[2]
# Every file that defines or reads a validation input: the backtest, the pass rule and
# its power simulation, the rolling-origin diagnostic, the input vintages and the
# pre-registered protocol that holds the pass rule.
VALIDATION = [
    "engine/b2p/backtest.py",
    "engine/b2p/passrule.py",
    "engine/b2p/passrule_sim.py",
    "engine/b2p/rolling.py",
    "engine/b2p/vintage.py",
    "engine/b2p/vintage_build.py",
    "tools/v20_rolling.py",
    "validation/protocol.yaml",
]
# A Live Local source by name, rules file, statute subsection or study id.
LIVE_LOCAL = re.compile(
    r"live[ _-]?local|livelocal|125\.01055|166\.04151|ch\. ?2023-17", re.IGNORECASE
)
STUDY = "live_local_2023_2026"


def live_local_lines(text: str) -> list[str]:
    """Return the lines of text that name a Live Local source."""
    return [line for line in text.splitlines() if LIVE_LOCAL.search(line)]


@pytest.mark.parametrize("path", VALIDATION)
def test_no_validation_input_names_a_live_local_source(path: str) -> None:
    file = ROOT / path
    assert file.is_file(), path
    assert live_local_lines(file.read_text(encoding="utf-8")) == [], path


@pytest.mark.parametrize(
    "line",
    [
        "observed = load('rules/livelocal.yaml')",
        "    source: Live Local Act pipeline",
        "check: s.166.04151(7) units",
        "ref: evidence/studies.yaml: live_local_2023_2026",
    ],
)
def test_a_planted_live_local_input_is_caught(line: str) -> None:
    assert live_local_lines(f"x = 1\n{line}\n") == [line]


def test_the_live_local_study_is_cited_only_as_a_prior() -> None:
    """The study is referenced by one assumption only, and that key is a 1.x take-up
    prior labelled estimate, never a fitted or validated value."""
    hits = []
    for folder in ("engine/b2p", "api", "tools", "assumptions", "validation"):
        for file in sorted((ROOT / folder).rglob("*")):
            kinds = {".py", ".yaml", ".yml", ".json"}
            if (
                file.suffix in kinds
                and file.is_file()
                and STUDY in file.read_text(encoding="utf-8", errors="replace")
            ):
                hits.append(file.relative_to(ROOT).as_posix())
    assert hits == ["assumptions/fl-2026q3.yaml"]
    rows = cast(list[dict[str, Any]], read_yaml(ROOT / hits[0])["assumptions"])
    keys = [k for k in rows if STUDY in str(k.get("source", {}).get("ref"))]
    assert [k["key"] for k in keys] == ["take_up_rate_multifamily"]
    assert keys[0]["step"] == "take_up"
    assert keys[0]["source"]["kind"] == "estimate"
