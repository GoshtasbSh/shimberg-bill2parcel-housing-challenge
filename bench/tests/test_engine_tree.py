"""Tests for the engine tree label of bench records (Session V02b).

The label is the git tree hash of engine/ as it is on disk, uncommitted edits and new
files included, so a row measured before a commit can be matched to that commit later
with git rev-parse <commit>:engine.
"""

import subprocess
from pathlib import Path

import pytest

from bench import machine


def _git(repo: Path, *args: str) -> str:
    out = subprocess.run(  # noqa: S603
        ["git", "-C", str(repo), *args],  # noqa: S607
        capture_output=True,
        text=True,
        check=True,
    )
    return out.stdout.strip()


def _repo(tmp_path: Path) -> Path:
    repo = tmp_path / "r"
    (repo / "engine").mkdir(parents=True)
    (repo / "engine" / "a.py").write_text("x = 1\n", encoding="utf-8")
    (repo / "other.txt").write_text("o\n", encoding="utf-8")
    _git(repo, "init", "-q")
    _git(repo, "add", "-A")
    _git(repo, "-c", "user.name=t", "-c", "user.email=t@t", "commit", "-qm", "c")
    return repo


def test_clean_tree_equals_the_commit_tree(tmp_path: Path) -> None:
    repo = _repo(tmp_path)
    assert machine.engine_tree(repo) == _git(repo, "rev-parse", "HEAD:engine")


def test_dirty_tree_equals_the_tree_after_committing_it(tmp_path: Path) -> None:
    repo = _repo(tmp_path)
    before = _git(repo, "rev-parse", "HEAD:engine")
    (repo / "engine" / "a.py").write_text("x = 2\n", encoding="utf-8")
    (repo / "engine" / "new.py").write_text("y = 1\n", encoding="utf-8")
    (repo / "other.txt").write_text("changed\n", encoding="utf-8")  # not engine/
    status = _git(repo, "status", "--porcelain")
    got = machine.engine_tree(repo)
    assert got != before
    assert _git(repo, "status", "--porcelain") == status  # real index untouched
    _git(repo, "add", "-A", "--", "engine")
    _git(repo, "-c", "user.name=t", "-c", "user.email=t@t", "commit", "-qm", "d")
    assert got == _git(repo, "rev-parse", "HEAD:engine")


def test_ignored_files_are_left_out(tmp_path: Path) -> None:
    repo = _repo(tmp_path)
    (repo / ".gitignore").write_text("*.pyc\n", encoding="utf-8")
    (repo / "engine" / "a.pyc").write_bytes(b"\0")
    assert machine.engine_tree(repo) == _git(repo, "rev-parse", "HEAD:engine")


def test_not_a_repo_gives_none(tmp_path: Path) -> None:
    assert machine.engine_tree(tmp_path) is None


def test_git_state_carries_the_engine_tree() -> None:
    state = machine.git_state()
    assert "engine_tree" in state


def test_git_state_reads_the_bench_repo_whatever_the_cwd(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The label must describe this repo's engine/, not the caller's directory.

    The V02b independent check found that a run started from another folder got that
    folder's tree (or None), while parent_sha came from the bench repo.
    """
    here = machine.git_state()["engine_tree"]
    assert here is not None
    monkeypatch.chdir(tmp_path)
    assert machine.git_state()["engine_tree"] == here
    other = _repo(tmp_path)
    monkeypatch.chdir(other)
    assert machine.git_state()["engine_tree"] == here
