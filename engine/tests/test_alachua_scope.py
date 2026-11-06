"""A3 (team lead, 2026-11-06): on the local machine every command stays on Alachua
(DOR county 11). Only B2P_STATEWIDE=1, set on the statewide server, unlocks other
counties. These tests pin that guard for the engine CLI."""

from __future__ import annotations

import argparse

import pytest
from b2p import cli


@pytest.fixture(autouse=True)
def _local(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("B2P_STATEWIDE", raising=False)


@pytest.mark.parametrize("text", ["12", "11,12", "13,77"])
def test_county_list_refuses_other_counties_on_the_local_machine(text: str) -> None:
    with pytest.raises(argparse.ArgumentTypeError, match="Alachua only"):
        cli._county_list(text)


def test_county_list_accepts_alachua() -> None:
    assert cli._county_list("11") == [11]


def test_statewide_switch_unlocks_other_counties(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("B2P_STATEWIDE", "1")
    assert cli._county_list("11,12") == [11, 12]


@pytest.mark.parametrize("value", ["", "0", "yes", "true"])
def test_only_the_exact_value_1_unlocks(
    monkeypatch: pytest.MonkeyPatch, value: str
) -> None:
    monkeypatch.setenv("B2P_STATEWIDE", value)
    with pytest.raises(argparse.ArgumentTypeError, match="Alachua only"):
        cli._county_list("12")


def test_simulate_with_another_county_exits_before_any_work(
    capsys: pytest.CaptureFixture[str],
) -> None:
    with pytest.raises(SystemExit) as exc:
        cli.main(["run", "simulate", "--counties", "12"])
    assert exc.value.code == 2
    assert "Alachua only" in capsys.readouterr().err


def _capture_fetch_all(monkeypatch: pytest.MonkeyPatch) -> list[object]:
    import b2p.registry as registry

    seen: list[object] = []

    def fake_fetch_all(counties: list[int] | None = None, *a: object, **k: object):
        seen.append(counties)
        return []

    monkeypatch.setattr(registry, "fetch_all", fake_fetch_all)
    return seen


def test_fetch_all_without_counties_fetches_alachua_only(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    seen = _capture_fetch_all(monkeypatch)
    assert cli.main(["data", "fetch", "--all"]) == 0
    assert seen == [[11]]
    assert "Alachua only" in capsys.readouterr().err


def test_fetch_all_without_counties_is_every_county_only_on_the_server(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("B2P_STATEWIDE", "1")
    seen = _capture_fetch_all(monkeypatch)
    assert cli.main(["data", "fetch", "--all"]) == 0
    assert seen == [None]
