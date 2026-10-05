# These tests check that b2p compile-eval refuses mismatched inputs and that its
# error lines name files by their base name only. Session 07 made them; each test
# checks one behavior, offline with the fake provider replaying recordings.
import json
import os
from pathlib import Path

import pytest
from b2p.cli import main

FIXTURES = Path(__file__).parent / "fixtures" / "compiler"
GOLD = FIXTURES / "gold" / "synthetic-adu.gold.yaml"


def compile_adu(tmp_path: Path) -> tuple[Path, Path]:
    out, log = tmp_path / "adu.yaml", tmp_path / "adu.log.json"
    main(
        [
            "compile",
            str(FIXTURES / "bills" / "synthetic-adu.txt"),
            "--provider",
            "fake",
            "--recordings",
            str(FIXTURES / "recordings" / "synthetic-adu"),
            "--out",
            str(out),
            "--log",
            str(log),
        ]
    )
    return out, log


def failed_log(tmp_path: Path) -> tuple[Path, Path]:
    """A draft paired with a failed log of the same inputs (a later failed run)."""
    draft, log = compile_adu(tmp_path)
    data = json.loads(log.read_text(encoding="utf-8"))
    data |= {"status": "failed", "error": "unwritable: x"}
    log.write_text(json.dumps(data), encoding="utf-8")
    return draft, log


def test_compile_eval_refuses_a_failed_log_given_with_a_draft(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    draft, log = failed_log(tmp_path)
    capsys.readouterr()
    assert main(["compile-eval", str(GOLD), str(draft), "--log", str(log)]) == 1


def test_a_refused_failed_log_error_says_the_log_is_of_a_failed_job(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    draft, log = failed_log(tmp_path)
    capsys.readouterr()
    main(["compile-eval", str(GOLD), str(draft), "--log", str(log)])
    assert "ERROR log: adu.log.json is the log of a failed job" in (
        capsys.readouterr().err
    )


def test_a_missing_draft_error_names_only_the_base_name(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    main(["compile-eval", str(GOLD), str(tmp_path / "nope.yaml")])
    assert str(tmp_path) not in capsys.readouterr().err


def test_a_missing_gold_error_names_only_the_base_name(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    main(["compile-eval", str(tmp_path / "nope.gold.yaml"), str(GOLD)])
    assert str(tmp_path) not in capsys.readouterr().err


def unreadable_draft_error(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> str:
    draft, _ = compile_adu(tmp_path)
    capsys.readouterr()
    draft.chmod(0)
    try:
        main(["compile-eval", str(GOLD), str(draft)])
    finally:
        draft.chmod(0o644)
    return capsys.readouterr().err


ROOT = pytest.mark.skipif(os.geteuid() == 0, reason="root reads a mode 0 file")


@ROOT
def test_an_unreadable_draft_error_names_the_error_type(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert "PermissionError" in unreadable_draft_error(tmp_path, capsys)


@ROOT
def test_an_unreadable_draft_error_does_not_print_the_path(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert str(tmp_path) not in unreadable_draft_error(tmp_path, capsys)


def test_an_unexpected_compile_eval_exception_prints_only_its_type(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from b2p import cli

    def broken(*args: object, **kwargs: object) -> None:
        raise RecursionError("detail that must not print")

    draft, _ = compile_adu(tmp_path)
    capsys.readouterr()
    monkeypatch.setattr(cli, "evaluate", broken)
    assert main(["compile-eval", str(GOLD), str(draft)]) == 1
    assert capsys.readouterr().err.strip() == "ERROR internal: RecursionError"
