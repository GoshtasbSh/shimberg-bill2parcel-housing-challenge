"""This file keeps the bench tests independent of the real machine load.

Session V02b made it. Every test sees a quiet 1-minute load of 1.0 unless it sets
its own.
"""

import pytest

from bench import cli


@pytest.fixture(autouse=True)
def _quiet_load(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(cli, "load_avg", lambda: (1.0, 1.0, 1.0))
