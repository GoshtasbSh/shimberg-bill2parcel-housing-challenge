"""Tests of the run summary a 2.x run prints and records (fresh e2e F4 and F13, lead
2026-11-22): beside each state headline, the demand-limited label and the uncapped
supply line when the ceiling binds, each county's ADU line, and once the
builder-response floor label; run.log records the same lines before its footer, and
`b2p run simulate` prints them. Session V30 made them; every number is planted test
data or the synthetic store's, never real."""

import contextlib
import io
from pathlib import Path
from typing import Any

from b2p import cli, runs
from test_v21_run_v2 import (  # noqa: F401 (pytest fixtures)
    _fitted_paths,
    assumptions,
    data,
    go,
    reg,
    run,
    sha,
)

BAND = {"median": 100.0, "p10": 50.0, "p90": 150.0}
FLOOR = (
    "builder response at floor: the study value (0.4741) is below the model's "
    "mechanical response (0.5126)"
)


def state_row(scenario: str, limited: bool) -> dict[str, Any]:
    return {
        "scenario": scenario, "median": 246.2, "p10": 0.0, "p90": 2663.5,
        "demand_limited": limited,
        "demand_limited_label": "demand-limited: planted label" if limited else None,
        "uncapped_delta": BAND, "uncapped_bill": BAND, "uncapped_today": BAND,
    }  # fmt: skip


def adu_row(scenario: str) -> dict[str, Any]:
    return {
        "scenario": scenario, "county_fips": "12001", "median": 2.67, "p10": 1.93,
        "p90": 3.41, "label": "ADU response: estimate, not backtested",
        "units_basis": "ADUs built (most are not counted in Census permits)",
    }  # fmt: skip


def test_the_summary_names_the_label_the_uncapped_line_the_adu_line_and_the_floor() -> (
    None
):
    lines = runs.summary_lines(
        [state_row("a", True), state_row("b", False)], [adu_row("b")], FLOOR,
        "permits_authorized",
    )  # fmt: skip
    text = "\n".join(lines)
    assert (
        lines[0] == "a: permits_authorized median 246.2 (80% interval 0.0 to 2,663.5)"
    )
    assert "  demand-limited: planted label" in lines
    assert any(x.startswith("  uncapped supply potential") for x in lines[:4])
    # b is not demand-limited: no label and no uncapped line under it
    at_b = lines.index(
        "b: permits_authorized median 246.2 (80% interval 0.0 to 2,663.5)"
    )
    assert not any("demand-limited" in x or "uncapped" in x for x in lines[at_b:])
    assert (
        "  county 12001 ADUs built (most are not counted in Census permits): "
        "median 2.7 (80% interval 1.9 to 3.4); ADU response: estimate, not backtested"
    ) in lines[at_b:]
    assert lines[-1] == f"every headline: {FLOOR}"
    assert text.count(FLOOR) == 1


def test_a_1x_row_gives_the_plain_line_only() -> None:
    row = {"scenario": "a", "median": 1.0, "p10": 0.0, "p90": 2.0}
    assert runs.summary_lines([row], None, None, "permits_authorized") == [
        "a: permits_authorized median 1.0 (80% interval 0.0 to 2.0)"
    ]


def test_a_2x_run_records_its_summary_and_the_cli_prints_the_same_lines(
    run: Path,  # noqa: F811
    data: Path,  # noqa: F811
    assumptions: Path,  # noqa: F811
    sha: str,  # noqa: F811
    tmp_path: Path,
    monkeypatch: Any,
) -> None:
    # The synthetic store's ceiling never binds, so its headline is not demand-limited
    # (the label and uncapped lines are covered by the planted-row test above); the run
    # still records its headline and ADU lines, and the CLI prints exactly those.
    log = (run / "run.log").read_text(encoding="utf-8").splitlines()
    recorded = [x[len("summary: ") :] for x in log if x.startswith("summary: ")]
    assert recorded[0].startswith("fees-benchmark: permits_authorized median ")
    assert any(x.startswith("  county 12001 ADUs built") for x in recorded)
    assert log[-1].startswith("engine ")  # the footer stays last
    monkeypatch.setenv("B2P_DATA_DIR", str(data))
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        code = cli.main([
            "run", "simulate", "--counties", "11", "--out", str(tmp_path / "cli"),
            "--scenarios", "fees-benchmark", "--draws", "64", "--seed", "7",
            "--assumptions", str(assumptions), "--fitted", f"12001={sha}",
            "--allow-planted",
        ])  # fmt: skip
    printed = buf.getvalue().splitlines()
    assert code == 0, printed
    assert printed[0].startswith("run written to ")
    assert printed[1:-1] == recorded
    assert printed[-1].startswith("engine ")
