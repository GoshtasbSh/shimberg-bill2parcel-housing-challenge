"""This file gives each pytest run its own base folder for tmp_path, then removes it.

Other pytest runs on the same machine clean up the shared pytest-of-<user> folder in
the system temp folder and could delete this run's folders mid-run. A base folder made
with mkdtemp is touched by no other run. A --basetemp given on the command line is kept.
Session 03 made it.
"""

import shutil
import tempfile

import pytest

_MADE: list[str] = []


@pytest.hookimpl(tryfirst=True)
def pytest_configure(config: pytest.Config) -> None:
    """Point basetemp at a fresh folder unless the command line gave one."""
    if config.option.basetemp is None:
        _MADE.append(tempfile.mkdtemp(prefix="b2p-pytest-"))
        config.option.basetemp = _MADE[-1]


def pytest_unconfigure(config: pytest.Config) -> None:
    """Remove the base folder this run made, with anything left in it."""
    while _MADE:
        shutil.rmtree(_MADE.pop(), ignore_errors=True)
