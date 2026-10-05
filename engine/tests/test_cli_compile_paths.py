# These tests check that b2p compile refuses output paths and flags that would lose
# work: a draft over its log or its input, a folder as a file, and mismatched flags.
# Session 07 made them after the WP4 checks; each test checks one behavior.
import shutil
from pathlib import Path

import pytest
from b2p.cli import main

FIXTURES = Path(__file__).parent / "fixtures" / "compiler"
CONTRADICTION = FIXTURES / "bills" / "synthetic-contradiction.txt"


def run(argv: list[str], capsys: pytest.CaptureFixture[str]) -> tuple[int, str]:
    code = main(argv)
    return code, capsys.readouterr().err


def bill_copy(tmp_path: Path) -> Path:
    copy = tmp_path / "bill.txt"
    shutil.copy(CONTRADICTION, copy)
    return copy


def fake(tmp_path: Path, *extra: str) -> list[str]:
    recordings = tmp_path / "recordings"
    recordings.mkdir(exist_ok=True)
    provider = ["--provider", "fake", "--recordings", str(recordings)]
    return ["compile", str(bill_copy(tmp_path)), *provider, *extra]


def test_an_out_path_equal_to_the_log_path_is_refused(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    same = str(tmp_path / "x.yaml")
    code, err = run(fake(tmp_path, "--out", same, "--log", same), capsys)
    assert code == 1 and "ERROR unwritable:" in err
    assert not Path(same).exists()


def test_an_out_path_equal_to_an_input_file_is_refused_and_the_input_kept(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    argv = fake(tmp_path, "--out", str(tmp_path / "bill.txt"))
    code, err = run(argv, capsys)
    assert code == 1 and "ERROR unwritable:" in err
    assert (tmp_path / "bill.txt").read_bytes() == CONTRADICTION.read_bytes()


def test_a_log_path_equal_to_an_input_file_is_refused(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    argv = fake(tmp_path, "--log", str(tmp_path / "bill.txt"))
    code, err = run(argv, capsys)
    assert code == 1 and "ERROR unwritable:" in err


def test_a_log_path_that_is_an_existing_folder_is_refused(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    (tmp_path / "logs").mkdir()
    code, err = run(fake(tmp_path, "--log", str(tmp_path / "logs")), capsys)
    assert code == 1 and "ERROR unwritable:" in err


def test_an_out_path_that_is_an_existing_folder_is_refused(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    (tmp_path / "out").mkdir()
    code, err = run(fake(tmp_path, "--out", str(tmp_path / "out")), capsys)
    assert code == 1 and "ERROR unwritable:" in err


def test_an_id_with_a_trailing_newline_is_refused_as_bad_id(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    code, err = run(fake(tmp_path, "--id", "abc\n"), capsys)
    assert code == 1 and "ERROR bad_id:" in err


def test_record_with_the_fake_provider_is_refused_as_bad_args(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    code, err = run(fake(tmp_path, "--record", str(tmp_path / "rec")), capsys)
    assert code == 1 and "ERROR bad_args:" in err


def test_recordings_with_the_openai_provider_is_refused_as_bad_args(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    argv = ["compile", str(bill_copy(tmp_path)), "--provider", "openai"]
    argv += ["--recordings", str(tmp_path)]
    code, err = run(argv, capsys)
    assert code == 1 and "ERROR bad_args:" in err
