"""These tests check b2p.fetch_scope, the county gate every generalized layer fetch
shares (Step 2 session A, team lead 2026-11-28): Alachua only off the statewide server
(rule A3), any of the 67 Florida counties with B2P_STATEWIDE=1, and one rule for county
name spellings. Nothing is fetched.
"""

import pytest
from b2p import fetch_scope as fs


@pytest.fixture(autouse=True)
def _local(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("B2P_STATEWIDE", raising=False)


def test_off_the_server_only_alachua_is_accepted() -> None:
    assert fs.fetch_counties("x", [11]) == [11]
    assert fs.fetch_counties("x", [11, 11]) == [11]
    for asked in (None, [12], [11, 12]):
        with pytest.raises(ValueError, match="Alachua only"):
            fs.fetch_counties("x", asked)


def test_on_the_server_any_county_and_none_means_all_67(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("B2P_STATEWIDE", "1")
    assert fs.fetch_counties("x", [12, 11]) == [11, 12]
    every = fs.fetch_counties("x", None)
    assert len(every) == 67 and every[0] == 11 and every[-1] == 77


def test_only_exactly_1_unlocks(monkeypatch: pytest.MonkeyPatch) -> None:
    for value in ("true", "yes", "0", " 1"):
        monkeypatch.setenv("B2P_STATEWIDE", value)
        assert not fs.statewide()
        with pytest.raises(ValueError, match="Alachua only"):
            fs.fetch_counties("x", [12])


@pytest.mark.parametrize("bad", [[10], [78], [0], ["11"], [11.0], []])
def test_numbers_outside_the_pack_are_refused(
    bad: list[object], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("B2P_STATEWIDE", "1")
    with pytest.raises(ValueError):
        fs.fetch_counties("x", bad)  # type: ignore[arg-type]


def test_names_and_fips_come_from_the_state_pack() -> None:
    assert fs.county_fips(23) == "12086"
    assert fs.county_name(23) == "Miami-Dade"
    assert fs.county_name(12, full=True) == "Baker County"
    assert fs.county_keys(23) == ("miamidade", "dade")
    assert fs.county_keys(65) == ("stjohns",)
    with pytest.raises(ValueError):
        fs.county_name(99)
