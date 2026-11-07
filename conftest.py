"""This file gives each pytest run its own base folder for tmp_path, then removes it.

Other pytest runs on the same machine clean up the shared pytest-of-<user> folder in
the system temp folder and could delete this run's folders mid-run. A base folder made
with mkdtemp is touched by no other run. A --basetemp given on the command line is kept.
Session 03 made it. Session V03 points B2P_DATA_LOCK at a temp file for every test, so
no test fetch ever appends to the repo's tracked data.lock.
"""

import os
import shutil
import tempfile
from collections.abc import Iterator

import pytest

_MADE: list[str] = []


@pytest.hookimpl(tryfirst=True)
def pytest_configure(config: pytest.Config) -> None:
    """Point basetemp at a fresh folder unless the command line gave one."""
    if config.option.basetemp is None:
        _MADE.append(tempfile.mkdtemp(prefix="b2p-pytest-"))
        config.option.basetemp = _MADE[-1]
    # A default for code that runs outside a test function (module fixtures).
    os.environ["B2P_DATA_LOCK"] = os.path.join(config.option.basetemp, "data.lock")


@pytest.fixture(autouse=True)
def own_data_lock(
    tmp_path_factory: pytest.TempPathFactory, monkeypatch: pytest.MonkeyPatch
) -> Iterator[None]:
    """Give each test its own empty data.lock path (the file starts absent)."""
    monkeypatch.setenv(
        "B2P_DATA_LOCK", str(tmp_path_factory.mktemp("lock") / "data.lock")
    )
    yield


def pytest_unconfigure(config: pytest.Config) -> None:
    """Remove the base folder this run made, with anything left in it."""
    while _MADE:
        shutil.rmtree(_MADE.pop(), ignore_errors=True)
