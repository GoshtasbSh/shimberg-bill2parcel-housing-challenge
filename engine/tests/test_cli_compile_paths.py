# These tests check that b2p compile refuses output paths and flags that would lose
# work: a draft over its log or its input, a folder as a file, and mismatched flags.
# Session 07 made them after the WP4 checks; each test checks one behavior.
import os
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


def test_recordings_with_the_navigator_provider_is_refused_as_bad_args(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    argv = ["compile", str(bill_copy(tmp_path)), "--provider", "navigator"]
    argv += ["--recordings", str(tmp_path)]
    code, err = run(argv, capsys)
    assert code == 1 and "ERROR bad_args:" in err


def test_an_existing_out_file_is_refused_and_kept(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    approved = tmp_path / "approved.yaml"
    approved.write_text("APPROVED WORK\n", encoding="utf-8")
    code, err = run(fake(tmp_path, "--out", str(approved)), capsys)
    assert code == 1 and "ERROR unwritable:" in err and "--force" in err
    assert approved.read_text(encoding="utf-8") == "APPROVED WORK\n"


def test_an_existing_log_file_is_refused_without_force(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    log = tmp_path / "log.json"
    log.write_text("{}\n", encoding="utf-8")
    code, err = run(fake(tmp_path, "--log", str(log)), capsys)
    assert code == 1 and "ERROR unwritable:" in err


def test_force_lets_compile_replace_an_existing_out_file(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    old = tmp_path / "old.yaml"
    old.write_text("old draft\n", encoding="utf-8")
    code, err = run(fake(tmp_path, "--out", str(old), "--force"), capsys)
    assert "ERROR unwritable:" not in err


def test_the_fake_provider_without_recordings_is_refused_as_bad_args(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    argv = ["compile", str(bill_copy(tmp_path)), "--provider", "fake"]
    code, err = run(argv, capsys)
    assert code == 1 and "ERROR bad_args:" in err


def test_dumping_two_inputs_that_share_a_clause_id_prints_duplicate_clause(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    copy = bill_copy(tmp_path)
    argv = ["compile", str(CONTRADICTION), str(copy), "--provider", "fake"]
    argv += ["--dump-requests", str(tmp_path / "requests")]
    code, err = run(argv, capsys)
    assert code == 1 and "ERROR duplicate_clause:" in err


@pytest.mark.skipif(os.geteuid() == 0, reason="root writes into a mode 555 folder")
def test_a_dump_into_a_read_only_folder_prints_unwritable(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    locked = tmp_path / "locked"
    locked.mkdir()
    locked.chmod(0o555)
    argv = ["compile", str(bill_copy(tmp_path)), "--provider", "fake"]
    argv += ["--dump-requests", str(locked / "requests")]
    try:
        code, err = run(argv, capsys)
    finally:
        locked.chmod(0o755)
    assert code == 1 and "ERROR unwritable:" in err
