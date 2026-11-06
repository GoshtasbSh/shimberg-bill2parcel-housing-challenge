"""A3 (team lead, 2026-11-06): the local API serves Alachua (county 11) only. Another
county in B2P_API_COUNTIES is refused at start unless B2P_STATEWIDE=1 is set, which
only the statewide server does. Session A3 made these tests."""

from pathlib import Path

import pytest
from b2p_api.app import load_settings


def test_api_refuses_other_counties_on_the_local_machine(tmp_path: Path) -> None:
    env = {"B2P_WORKSPACE": str(tmp_path), "B2P_API_COUNTIES": "11,12"}
    with pytest.raises(ValueError, match="Alachua only"):
        load_settings(env)


def test_api_default_is_alachua(tmp_path: Path) -> None:
    assert load_settings({"B2P_WORKSPACE": str(tmp_path)}).counties == (11,)


def test_api_statewide_switch_unlocks_other_counties(tmp_path: Path) -> None:
    env = {
        "B2P_WORKSPACE": str(tmp_path),
        "B2P_API_COUNTIES": "11,12",
        "B2P_STATEWIDE": "1",
    }
    assert load_settings(env).counties == (11, 12)
