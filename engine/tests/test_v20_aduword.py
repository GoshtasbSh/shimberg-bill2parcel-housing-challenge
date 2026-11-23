"""V20-aduword (lead, 2026-11-22): a scenario's ADU line that is below 0 says so in
plain words in the run summary (b2p run simulate and run.log), from the one vocab
term terms.adu_fewer_than_today, so no reader takes a negative line for a positive
one. No number changes. Synthetic rows.
"""

from __future__ import annotations

from typing import Any

from b2p import runs, vocab

BASIS = "ADUs built (most are not counted in Census permits)"
LABEL = "ADU response: estimate, not backtested"


def _adu(scenario: str, median: float, p10: float, p90: float) -> dict[str, Any]:
    return {
        "scenario": scenario, "county_fips": "12001", "median": median, "p10": p10,
        "p90": p90, "units_basis": BASIS, "label": LABEL, "no_estimate_reason": None,
    }  # fmt: skip


def _state(scenario: str) -> dict[str, Any]:
    return {"scenario": scenario, "median": 1.0, "p10": 0.0, "p90": 2.0}


def _adu_line(adu: dict[str, Any]) -> str:
    lines = runs.summary_lines([_state(adu["scenario"])], [adu], None, "permits")
    return next(x for x in lines if "ADUs built" in x)


def test_a_negative_adu_line_says_fewer_than_today_and_why() -> None:
    line = _adu_line(_adu("transit-benchmark", -2.9, -6.2, -1.1))
    term = vocab.load().groups["terms"].entries
    entry = next(e for e in term if e.id == "adu_fewer_than_today")
    assert "median -2.9 (80% interval -6.2 to -1.1)" in line
    assert entry.label in line and entry.gloss in line
    assert "D-1.41" in line and "redevelopment" in line


def test_a_positive_or_zero_adu_line_is_unchanged() -> None:
    for med, lo, hi in ((2.7, 1.9, 3.4), (0.0, 0.0, 0.0), (0.4, -0.2, 1.0)):
        line = _adu_line(_adu("adu-benchmark", med, lo, hi))
        assert line == (
            f"  county 12001 {BASIS}: median {med:,.1f} (80% interval {lo:,.1f} to "
            f"{hi:,.1f}); {LABEL}"
        )


def test_the_numbers_of_a_negative_line_are_not_changed() -> None:
    line = _adu_line(_adu("missing-middle-benchmark", -8.45106, -19.7608, -3.05692))
    assert "median -8.5 (80% interval -19.8 to -3.1)" in line
