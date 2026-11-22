"""This file keeps the bench tests independent of the real machine load and of the
real repo's git state.

Session V02b made it. Every test sees a quiet 1-minute load of 1.0 unless it sets
its own. Session V27 (lead checker H4) added the throwaway repo: bench.machine and
bench.lock read a tiny git repo made once per test run, never the real worktree or
the shared .git, so a busy or slow shared repo cannot fail them.
"""

from pathlib import Path

import pytest
from b2p.io import spawn

from bench import cli, lock, machine


def _git(repo: Path, *args: str) -> None:
    spawn(["git", "-C", str(repo), *args], timeout=60, check=True)


@pytest.fixture(scope="session")
def throwaway_repo(tmp_path_factory: pytest.TempPathFactory) -> Path:
    """A clean git repo at <root>/bill2parcel with one engine file, committed."""
    repo = tmp_path_factory.mktemp("bench-root") / "bill2parcel"
    (repo / "engine").mkdir(parents=True)
    (repo / "engine" / "x.py").write_text("x = 1\n", encoding="utf-8")
    _git(repo, "init", "-q")
    _git(repo, "add", "-A")
    _git(repo, "-c", "user.name=t", "-c", "user.email=t@t", "commit", "-qm", "c")
    return repo


@pytest.fixture(autouse=True)
def _isolated_repo(throwaway_repo: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(machine, "REPO", throwaway_repo)
    monkeypatch.setattr(lock, "REPO", throwaway_repo)


@pytest.fixture(autouse=True)
def _quiet_load(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(cli, "load_avg", lambda: (1.0, 1.0, 1.0))
