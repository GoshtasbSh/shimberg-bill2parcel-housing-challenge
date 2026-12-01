"""These tests check tools/v20_fit_year.py's county option and pairs file (team lead
2026-12-01, statewide runbook section 6.1): --county takes one DOR county of the state
pack, Alachua only off the statewide server (rule A3), every fit-year build and the
today check row use that county, and the tool writes <out>/pairs.json in the form
b2p fit write-fitted --pairs reads ({year: [base run, plus run, fit-year data]}).
The fit-year build and the runs are replaced by fakes; nothing is read or run.
"""

import argparse
import json
from pathlib import Path
from typing import Any

import pytest
from b2p import fit_write as fw

TOOL = Path(__file__).resolve().parents[2] / "tools" / "v20_fit_year.py"


def _tool() -> Any:
    import importlib.util

    spec = importlib.util.spec_from_file_location("v20_fit_year_tool", TOOL)
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_county_is_alachua_only_off_the_server(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("B2P_STATEWIDE", raising=False)
    tool = _tool()
    assert tool.county_arg("11") == 11
    with pytest.raises(argparse.ArgumentTypeError, match="B2P_STATEWIDE=1"):
        tool.county_arg("12")


def test_county_takes_any_pack_county_on_the_server(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("B2P_STATEWIDE", "1")
    tool = _tool()
    assert tool.county_arg("12") == 12
    assert tool.county_arg("77") == 77
    for bad in ("99", "10", "x", "11,12"):
        with pytest.raises(argparse.ArgumentTypeError):
            tool.county_arg(bad)


def test_main_refuses_another_county_off_the_server(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.delenv("B2P_STATEWIDE", raising=False)
    tool = _tool()
    with pytest.raises(SystemExit) as exc:
        tool.main(["--out", str(tmp_path / "o"), "--county", "12"])
    assert exc.value.code == 2
    assert not (tmp_path / "o").exists()


class _FitYear:
    def __init__(self, year: int, data: Path) -> None:
        self.year, self.data = year, data
        self.lock_sha, self.cached = "s", False
        self.seconds: dict[str, float] = {}
        self.protocol: dict[str, Any] = {}


class _RunPair:
    def __init__(self, base: Path, plus: Path) -> None:
        self.base_run, self.plus_run, self.pair = base, plus, object()
        self.seconds = 0.0


def test_fit_pairs_builds_every_year_of_the_county(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    tool = _tool()
    built: list[tuple[int, int, Path]] = []
    ran: list[tuple[list[str], Path]] = []

    def build(y: int, src: Path, lock: Path, out: Path, co_no: int = 11) -> Any:
        assert (src, lock) == (tmp_path / "src", tmp_path / "src.lock")
        built.append((y, co_no, out))
        return _FitYear(y, out / "data")

    def run_pair(fy: Any, scenarios: list[str], out: Path) -> Any:
        ran.append((scenarios, out))
        return _RunPair(out / f"base-{fy.year}", out / f"plus-{fy.year}")

    monkeypatch.setattr(tool.fy, "build", build)
    monkeypatch.setattr(tool.fy, "run_pair", run_pair)
    out = tmp_path / "out"
    spec, pairs, _ = tool.fit_pairs(
        12, 2016, 2018, out, tmp_path / "src", tmp_path / "src.lock"
    )
    assert built == [(y, 12, out / f"fit-year-{y}") for y in (2016, 2017, 2018)]
    assert ran == [(["adu-benchmark"], out / "runs")] * 3
    assert spec == {
        str(y): [str(out / "runs" / f"base-{y}"), str(out / "runs" / f"plus-{y}"),
                 str(out / f"fit-year-{y}" / "data")]
        for y in (2016, 2017, 2018)
    }  # fmt: skip
    assert len(pairs) == 3


def test_pairs_file_is_the_write_fitted_form(tmp_path: Path) -> None:
    tool = _tool()
    spec = {str(y): [f"b{y}", f"p{y}", f"d{y}"] for y in fw.YEARS}
    path = tool.write_pairs(spec, tmp_path / "out")
    assert path == tmp_path / "out" / "pairs.json"
    read = json.loads(path.read_text(encoding="utf-8"))
    assert read == spec
    # the check write-fitted makes before any work: a pair for every fit year
    assert [y for y in fw.YEARS if str(y) not in read] == []
