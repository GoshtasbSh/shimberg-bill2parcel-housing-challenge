"""This test runs the statewide runbook's fit commands (RUNBOOK-SHIMBERG-SERVER.md
section 6, team lead 2026-12-01) through their real entry points, with the same
arguments, on the clearly synthetic three-county folder of synth_chain: the fit-year
tool with --county, write-fitted stage 1, pool, stage 2, shrink, then a 2.x run of the
pooled counties by fitted sha. B2P_STATEWIDE=1 is set by monkeypatch only (rule A3).
"""

from __future__ import annotations

import importlib.util
import json
from pathlib import Path
from typing import Any

import pytest

REPO = Path(__file__).resolve().parents[2]
PLACES = REPO / "data" / "current" / "places-census" / "places-census.parquet"
TOOL = REPO / "tools" / "v20_fit_year.py"
YEARS = "2016-2017"

pytestmark = pytest.mark.skipif(
    not PLACES.is_file(),
    reason="Alachua's baseline needs the places-census layer (read only)",
)


def _tool() -> Any:
    spec = importlib.util.spec_from_file_location("v20_fit_year_runbook", TOOL)
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_runbook_fit_commands_run_on_three_synthetic_counties(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    from b2p import cli, fit_write, fitted, pipeline, runs
    from synth_chain import (
        COUNTIES,
        build_chain,
        make_layers,
        plant_baseline,
        write_assumptions,
    )  # fmt: skip

    monkeypatch.setenv("B2P_STATEWIDE", "1")
    layers = make_layers(tmp_path)
    monkeypatch.setenv("B2P_LAYERS_DIR", str(layers))
    data, lock = build_chain(tmp_path)
    monkeypatch.setenv("B2P_DATA_DIR", str(data))
    monkeypatch.setenv("B2P_DATA_LOCK", str(lock))
    plant_baseline(data, layers)
    a = write_assumptions(tmp_path / "a.yaml")
    monkeypatch.setattr(pipeline, "ASSUMPTIONS", a)
    monkeypatch.setattr(fit_write, "ASSUMPTIONS", a)
    final = tmp_path / "validation-fitted"  # stands for validation/fitted (6.5)
    load = fitted.load

    def load_final(c: Any, s: Any, f: Path = final, *x: Any, **k: Any) -> Any:
        return load(c, s, f, *x, **k)

    monkeypatch.setattr(fitted, "load", load_final)
    monkeypatch.setattr(runs, "FITTED_DIR", final)
    work = tmp_path / "work"

    # 6.1: the fit-year tool, one county at a time, writes <out>/pairs.json
    tool = _tool()
    for co in COUNTIES:
        assert tool.main(["--county", str(co), "--out", str(work / "pairs" / str(co)),
                          "--first", "2016", "--last", "2017"]) == 0  # fmt: skip
        log = json.loads(capsys.readouterr().out)
        assert log["county"] == co
        pairs = json.loads((work / "pairs" / str(co) / "pairs.json").read_text())
        assert sorted(pairs) == ["2016", "2017"]
        assert all(Path(p).exists() for v in pairs.values() for p in v)

    # 6.2: stage 1; every county fits. 12003 (single-family permits only) has no
    # fit-year cells for some classes: NaN there, filled by the pool (D3, 2026-12-03)
    passed = []
    for co in COUNTIES:
        argv = ["fit", "write-fitted", "--pairs", str(work / "pairs" / str(co) /
                "pairs.json"), "--county", str(co), "--years", YEARS,
                "--out", str(work / "stage1")]  # fmt: skip
        assert cli.main(argv) == 0
        passed.append(co)
    capsys.readouterr()
    stage1 = sorted((work / "stage1").glob("*.json"))
    assert [p.name[:5] for p in stage1] == ["12001", "12003", "12007"]

    # 6.3: pool
    assert cli.main(["fit", "pool", "--files", *map(str, stage1),
                     "--out", str(work / "pool.json")]) == 0  # fmt: skip
    pool = json.loads(capsys.readouterr().out)
    assert pool["counties"] == 3

    # 6.4: stage 2 with the pool, then shrink into the registered folder
    for co in passed:
        assert cli.main(["fit", "write-fitted", "--pairs", str(work / "pairs" /
                         str(co) / "pairs.json"), "--county", str(co), "--years",
                         YEARS, "--pool", str(work / "pool.json"),
                         "--out", str(work / "stage2")]) == 0  # fmt: skip
    stage2 = sorted((work / "stage2").glob("*.json"))
    assert len(stage2) == 3
    capsys.readouterr()
    assert cli.main(["fit", "shrink", "--pool", str(work / "pool.json"), "--files",
                     *map(str, stage2), "--out", str(final)]) == 0  # fmt: skip
    shrunk = json.loads(capsys.readouterr().out)
    assert shrunk["shrunk"] is True
    shas = {Path(f).stem.split("-", 1)[0]: Path(f).stem.split("-", 1)[1]
            for f in shrunk["files"]}  # fmt: skip
    assert sorted(shas) == ["12001", "12003", "12007"]

    # section 7: a 2.x run of the pooled counties takes the registered files
    v2 = REPO / "assumptions" / "fl-2026q3-v2.yaml"
    out = tmp_path / "runs2x"
    assert cli.main(["run", "simulate", "--counties", "11,12,14", "--scenarios",
                     "adu-benchmark", "--assumptions", str(v2), "--out", str(out),
                     "--fitted", f"12001={shas['12001']}",
                     "--fitted", f"12003={shas['12003']}",
                     "--fitted", f"12007={shas['12007']}"]) == 0  # fmt: skip
    (folder,) = [p for p in out.iterdir() if (p / "manifest.json").is_file()]
    manifest = json.loads((folder / "manifest.json").read_text())
    assert manifest["counties"] == [11, 12, 14]
    assert json.loads((folder / "state.json").read_text())
