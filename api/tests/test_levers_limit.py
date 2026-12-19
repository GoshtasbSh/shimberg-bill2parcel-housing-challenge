# These tests check the wall limit of the "levers" job: 1,800 s unless the statewide
# run tool asks for more through B2P_LEVERS_TIME_S. Made 2026-12-19 for the statewide
# run, where one run bakes the points of every county.
import pytest
from b2p_api import evaluate


def test_the_default_limit_is_the_one_county_limit(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv(evaluate.LEVERS_TIME_ENV, raising=False)
    assert evaluate.levers_time_s() == evaluate.LEVERS_TIME_S == 1800.0


@pytest.mark.parametrize(
    ("text", "want"),
    [
        ("120600", 120600.0),
        ("60", 1800.0),
        ("nan", 1800.0),
        ("x", 1800.0),
        ("", 1800.0),
    ],
)
def test_the_limit_can_only_be_raised(
    monkeypatch: pytest.MonkeyPatch, text: str, want: float
) -> None:
    monkeypatch.setenv(evaluate.LEVERS_TIME_ENV, text)
    assert evaluate.levers_time_s() == want
