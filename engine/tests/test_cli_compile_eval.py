# These tests check the b2p compile-eval command, which scores a draft against gold.
# Session 07 made them; each test checks one behavior, offline with the fake provider
# replaying the committed recordings.
import json
from pathlib import Path

import pytest
from b2p.cli import main

FIXTURES = Path(__file__).parent / "fixtures" / "compiler"
GOLD = FIXTURES / "gold"
SYNTHETIC = [
    "synthetic-adu",
    "synthetic-fees",
    "synthetic-missing-middle",
    "synthetic-parking",
    "synthetic-transit",
    "synthetic-contradiction",
]


def compile_fixture(stem: str, tmp_path: Path) -> tuple[Path, Path, int]:
    out, log = tmp_path / f"{stem}.yaml", tmp_path / f"{stem}.log.json"
    code = main(
        [
            "compile",
            str(FIXTURES / "bills" / f"{stem}.txt"),
            "--provider",
            "fake",
            "--recordings",
            str(FIXTURES / "recordings" / stem),
            "--out",
            str(out),
            "--log",
            str(log),
        ]
    )
    return out, log, code


def run_eval(gold: Path, draft: Path, *extra: str) -> int:
    return main(["compile-eval", str(gold), str(draft), *extra])


def test_b2p_compile_eval_prints_the_table_and_exits_zero(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    draft, _, _ = compile_fixture("synthetic-adu", tmp_path)
    capsys.readouterr()
    assert run_eval(GOLD / "synthetic-adu.gold.yaml", draft) == 0
    assert "TOTAL" in capsys.readouterr().out


def test_b2p_compile_eval_prints_the_citation_accuracy_line(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    draft, _, _ = compile_fixture("synthetic-adu", tmp_path)
    capsys.readouterr()
    run_eval(GOLD / "synthetic-adu.gold.yaml", draft)
    assert "citation accuracy" in capsys.readouterr().out


def test_b2p_compile_eval_on_a_missing_file_exits_one(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert run_eval(GOLD / "synthetic-adu.gold.yaml", tmp_path / "none.yaml") == 1
    assert "not found" in capsys.readouterr().err


def test_b2p_compile_eval_on_a_broken_gold_file_exits_one(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    draft, _, _ = compile_fixture("synthetic-adu", tmp_path)
    text = (GOLD / "synthetic-adu.gold.yaml").read_text(encoding="utf-8")
    broken = tmp_path / "broken.gold.yaml"
    broken.write_text(text.replace("600 square feet", "601 square feet"), "utf-8")
    broken_fixture = tmp_path / "bills"
    broken_fixture.mkdir()
    (broken_fixture / "synthetic-adu.txt").write_bytes(
        (FIXTURES / "bills" / "synthetic-adu.txt").read_bytes()
    )
    assert run_eval(broken, draft, "--fixtures", str(tmp_path)) == 1
    assert "ERROR gold" in capsys.readouterr().err


def test_b2p_compile_eval_with_log_adds_the_logs_rejected_hallucinations(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    draft, real_log, _ = compile_fixture("synthetic-adu", tmp_path)
    log = tmp_path / "planted.log.json"
    clause = "Section 1, 163.9901(1)"
    entry = {
        "clause": clause,
        "field": "f",
        "codes": "quote_not_found",
        "in_draft": "no",
    }
    planted = json.loads(real_log.read_text(encoding="utf-8")) | {"rejected": [entry]}
    log.write_text(json.dumps(planted))
    gold = GOLD / "synthetic-adu.gold.yaml"
    capsys.readouterr()
    run_eval(gold, draft)
    without = capsys.readouterr().out
    run_eval(gold, draft, "--log", str(log))
    with_log = capsys.readouterr().out
    assert "rejected hallucinations: 0" in without
    assert "rejected hallucinations: 1" in with_log


def test_compile_of_the_hallucination_bill_writes_no_draft(tmp_path: Path) -> None:
    draft, _, _ = compile_fixture("synthetic-hallucination", tmp_path)
    assert not draft.exists()


def test_compile_of_the_hallucination_bill_exits_one(tmp_path: Path) -> None:
    _, _, code = compile_fixture("synthetic-hallucination", tmp_path)
    assert code == 1


def test_compile_eval_scores_a_no_rules_job_from_its_log(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    draft, log, _ = compile_fixture("synthetic-hallucination", tmp_path)
    capsys.readouterr()
    gold = GOLD / "synthetic-hallucination.gold.yaml"
    assert run_eval(gold, draft, "--log", str(log)) == 0
    assert "rejected hallucinations: 1" in capsys.readouterr().out


def test_compile_eval_refuses_a_missing_draft_unless_the_log_says_no_rules(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    log = tmp_path / "ok.log.json"
    log.write_text(json.dumps({"status": "ok", "provider": "fake", "model": "m"}))
    gold = GOLD / "synthetic-adu.gold.yaml"
    assert run_eval(gold, tmp_path / "none.yaml", "--log", str(log)) == 1
    assert "not found" in capsys.readouterr().err


@pytest.mark.parametrize("stem", SYNTHETIC)
def test_compile_then_evaluate_on_each_synthetic_bill_runs_end_to_end_offline(
    stem: str, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    draft, log, code = compile_fixture(stem, tmp_path)
    assert code == 0
    capsys.readouterr()
    assert run_eval(GOLD / f"{stem}.gold.yaml", draft, "--log", str(log)) == 0
    assert "TOTAL" in capsys.readouterr().out


def test_compile_then_evaluate_on_the_hallucination_bill_runs_end_to_end_offline(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    draft, log, _ = compile_fixture("synthetic-hallucination", tmp_path)
    capsys.readouterr()
    gold = GOLD / "synthetic-hallucination.gold.yaml"
    assert run_eval(gold, draft, "--log", str(log)) == 0
    assert "rejected hallucinations: 1" in capsys.readouterr().out


def test_b2p_compile_eval_with_a_non_utf8_log_exits_one_without_a_traceback(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    draft, _, _ = compile_fixture("synthetic-adu", tmp_path)
    bad = tmp_path / "bad.log.json"
    bad.write_bytes(b"\xff\xfe\x00bad")
    gold = GOLD / "synthetic-adu.gold.yaml"
    assert run_eval(gold, draft, "--log", str(bad)) == 1
    assert "ERROR log: bad.log.json is not a compile log" in capsys.readouterr().err


def test_b2p_compile_eval_refuses_a_log_over_the_size_cap(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    draft, log, _ = compile_fixture("synthetic-adu", tmp_path)
    gold = GOLD / "synthetic-adu.gold.yaml"
    padded = gold.stat().st_size + draft.stat().st_size
    log.write_text(log.read_text(encoding="utf-8") + " " * padded, "utf-8")
    monkeypatch.setattr("b2p.cli.MAX_BYTES", padded)
    assert run_eval(gold, draft, "--log", str(log)) == 1
    assert "ERROR log: " in capsys.readouterr().err


def test_b2p_compile_eval_refuses_a_log_from_another_compile_job(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    draft, _, _ = compile_fixture("synthetic-adu", tmp_path)
    _, other_log, _ = compile_fixture("synthetic-hallucination", tmp_path)
    gold = GOLD / "synthetic-adu.gold.yaml"
    assert run_eval(gold, draft, "--log", str(other_log)) == 1
    assert "ERROR log: " in capsys.readouterr().err


def test_compile_then_evaluate_on_synthetic_adu_gives_the_recorded_total_precision(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    draft, log, _ = compile_fixture("synthetic-adu", tmp_path)
    capsys.readouterr()
    run_eval(GOLD / "synthetic-adu.gold.yaml", draft, "--log", str(log))
    total = next(
        line
        for line in capsys.readouterr().out.splitlines()
        if line.startswith("TOTAL")
    )
    assert total.split() == ["TOTAL", "6", "3", "2", "0.333", "0.667"]


def test_compile_eval_refuses_a_no_rules_log_from_another_bill(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    _, other_log, _ = compile_fixture("synthetic-hallucination", tmp_path)
    gold = GOLD / "synthetic-adu.gold.yaml"
    assert run_eval(gold, tmp_path / "none.yaml", "--log", str(other_log)) == 1
    assert "ERROR log: " in capsys.readouterr().err


def test_compile_eval_refuses_a_draft_compiled_from_another_bill(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    other, _, _ = compile_fixture("synthetic-contradiction", tmp_path)
    assert run_eval(GOLD / "synthetic-adu.gold.yaml", other) == 1
    assert "ERROR draft: " in capsys.readouterr().err


def test_compile_eval_refuses_a_draft_over_the_size_cap(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    draft, _, _ = compile_fixture("synthetic-adu", tmp_path)
    gold = GOLD / "synthetic-adu.gold.yaml"
    padded = gold.stat().st_size + draft.stat().st_size
    draft.write_text(draft.read_text(encoding="utf-8") + "#" * padded, "utf-8")
    monkeypatch.setattr("b2p.cli.MAX_BYTES", padded)
    assert run_eval(gold, draft) == 1
    assert "ERROR draft: " in capsys.readouterr().err


def test_compile_eval_refuses_a_gold_file_over_the_size_cap(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    gold = GOLD / "synthetic-adu.gold.yaml"
    monkeypatch.setattr("b2p.cli.MAX_BYTES", gold.stat().st_size - 1)
    assert run_eval(gold, tmp_path / "none.yaml") == 1
    assert "ERROR gold: " in capsys.readouterr().err


def empty_no_rules_log(tmp_path: Path) -> Path:
    """A no_rules log of the hallucination bill with its rejected list emptied."""
    _, log, _ = compile_fixture("synthetic-hallucination", tmp_path)
    data = json.loads(log.read_text(encoding="utf-8")) | {"rejected": []}
    log.write_text(json.dumps(data), encoding="utf-8")
    return log


def test_compile_eval_refuses_a_no_rules_log_with_no_rejected_entries_from_another_bill(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    log = empty_no_rules_log(tmp_path)
    gold = GOLD / "synthetic-adu.gold.yaml"
    assert run_eval(gold, tmp_path / "none.yaml", "--log", str(log)) == 1
    assert "ERROR log: not compiled from bills/synthetic-adu.txt" in (
        capsys.readouterr().err
    )


def test_a_refused_no_rules_log_prints_no_success_line(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    log = empty_no_rules_log(tmp_path)
    capsys.readouterr()
    gold = GOLD / "synthetic-adu.gold.yaml"
    run_eval(gold, tmp_path / "none.yaml", "--log", str(log))
    assert capsys.readouterr().out == ""


def test_an_oversized_log_error_names_the_byte_limit(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    draft, log, _ = compile_fixture("synthetic-adu", tmp_path)
    gold = GOLD / "synthetic-adu.gold.yaml"
    padded = gold.stat().st_size + draft.stat().st_size
    log.write_text(log.read_text(encoding="utf-8") + " " * padded, "utf-8")
    monkeypatch.setattr("b2p.cli.MAX_BYTES", padded)
    run_eval(gold, draft, "--log", str(log))
    assert "byte limit" in capsys.readouterr().err


def test_an_unreadable_draft_error_names_the_error_type_not_the_path(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    draft, _, _ = compile_fixture("synthetic-adu", tmp_path)
    capsys.readouterr()
    draft.chmod(0)
    try:
        run_eval(GOLD / "synthetic-adu.gold.yaml", draft)
    finally:
        draft.chmod(0o644)
    err = capsys.readouterr().err
    assert "PermissionError" in err and str(tmp_path) not in err
