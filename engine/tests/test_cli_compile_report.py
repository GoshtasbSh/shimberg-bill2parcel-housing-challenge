# These tests check what b2p compile prints for a person: the reason for every
# rejected rule, clean errors for unreadable inputs, and no library noise.
# Session 07 made them after the WP4 fix checks; each test checks one behavior.
import json
from pathlib import Path

import pytest
from b2p.cli import main
from b2p.compiler.extract import build_request
from b2p.compiler.ingest import ingest
from b2p.compiler.provider import RECORDED_TARGET
from b2p.compiler.split import split

FIXTURES = Path(__file__).parent / "fixtures" / "compiler"
BILLS = FIXTURES / "bills"
HALLUCINATION = BILLS / "synthetic-hallucination.txt"
PLANTED = (
    "A local government shall allow accessory dwelling units of at least 500 "
    "square feet."
)


def planted_recordings(folder: Path) -> Path:
    """Answer clause (2) with a planted quote the bill never states; others empty."""
    folder.mkdir()
    for clause in split(ingest(HALLUCINATION)):
        request = build_request(clause, RECORDED_TARGET)
        rules = []
        if clause.id.endswith("(2)"):
            rules.append(
                {
                    "kind": "parameter",
                    "field": "adu_min_size_sqft",
                    "value": 500,
                    "unit": "sqft",
                    "evidence_quote": PLANTED,
                    "confidence": 0.9,
                }
            )
        data = request.model_dump(exclude={"system", "user", "key"})
        data["request_sha256"] = request.key
        data["key_version"] = "2"  # Session V09: recording key v2
        data |= {
            "produced_by": "test recording written by test_cli_compile_report",
            "recorded_on": "2026-10-04",
            "answer": {"rules": rules},
        }
        (folder / f"{request.key}.json").write_text(json.dumps(data), "utf-8")
    return folder


def test_a_rejected_rule_is_printed_with_its_clause_field_and_reason(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    recordings = planted_recordings(tmp_path / "recordings")
    argv = ["compile", str(HALLUCINATION), "--provider", "fake"]
    argv += ["--recordings", str(recordings), "--out", str(tmp_path / "h.yaml")]
    main(argv)
    out = capsys.readouterr().out
    expected = "rejected Section 1, 163.9907(2) adu_min_size_sqft: quote_not_found"
    assert expected in out


def test_a_broken_pdf_error_carries_no_pypdf_log_line(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    argv = ["compile", str(BILLS / "broken.pdf"), "--provider", "fake"]
    argv += ["--recordings", str(tmp_path), "--out", str(tmp_path / "b.yaml")]
    main(argv)
    assert not [r for r in caplog.records if r.name.startswith("pypdf")]


def test_an_input_name_over_the_file_name_limit_is_reported_as_unreadable(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    argv = ["compile", "a" * 1000, "--provider", "fake", "--id", "long"]
    argv += ["--recordings", str(tmp_path), "--out", str(tmp_path / "l.yaml")]
    main(argv)
    assert "ERROR unreadable:" in capsys.readouterr().err
