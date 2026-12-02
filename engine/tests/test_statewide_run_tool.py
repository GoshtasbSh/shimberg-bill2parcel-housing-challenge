"""This test checks tools/statewide_run.py, the step functions behind the statewide
notebook (team lead 2026-12-02): the fit step on the clearly synthetic three-county
folder of synth_chain (one county refused and listed, two fitted and shrunk), the
project step on a zipped project, and the command line's Alachua-only switch.
B2P_STATEWIDE=1 is set by monkeypatch only (rule A3).
"""

from __future__ import annotations

import importlib.util
import json
import sys
import zipfile
from pathlib import Path
from typing import Any

import pytest

REPO = Path(__file__).resolve().parents[2]
PLACES = REPO / "data" / "current" / "places-census" / "places-census.parquet"
TOOL = REPO / "tools" / "statewide_run.py"


def _tool() -> Any:
    spec = importlib.util.spec_from_file_location("statewide_run_test", TOOL)
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = mod  # dataclasses look the module up by name
    spec.loader.exec_module(mod)
    return mod


@pytest.mark.skipif(
    not PLACES.is_file(),
    reason="Alachua's baseline needs the places-census layer (read only)",
)
def test_fit_step_fits_two_synthetic_counties_and_lists_the_refused_one(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from b2p import fit_write, pipeline
    from synth_chain import (
        COUNTIES,
        build_chain,
        make_layers,
        plant_baseline,
        write_assumptions,
    )  # fmt: skip

    monkeypatch.setenv("B2P_STATEWIDE", "1")
    layers = make_layers(tmp_path)
    data, lock = build_chain(tmp_path)
    monkeypatch.setenv("B2P_DATA_LOCK", str(lock))
    plant_baseline(data, layers)
    a = write_assumptions(tmp_path / "a.yaml")
    monkeypatch.setattr(pipeline, "ASSUMPTIONS", a)
    monkeypatch.setattr(fit_write, "ASSUMPTIONS", a)
    sw = _tool()
    s = sw.Settings(
        work=tmp_path / "work",
        data=data,
        counties=list(COUNTIES),
        years=(2016, 2017),
        in_process=True,
    )
    # the step's commands read these from the environment the run sets
    for key, value in s.env().items():
        if key.startswith("B2P_"):
            monkeypatch.setenv(key, value)
    monkeypatch.setenv("B2P_LAYERS_DIR", str(layers))
    sw._write_json(s.work / "parcel_counts.json", {str(co): 5 for co in COUNTIES})

    result = sw.fit(s)

    fips = {co: f for co, f in COUNTIES.items()}
    assert result["fitted"] == [co for co in COUNTIES if fips[co] != "12003"]
    (refused,) = [co for co in COUNTIES if fips[co] == "12003"]
    assert list(result["refused"]) == [str(refused)]
    listed = json.loads((s.work / "refused_counties.json").read_text())
    assert listed[str(refused)]["reason"].startswith("stage 1: ")
    assert sorted(f[:5] for f in result["files"]) == ["12001", "12007"]
    assert all((s.work / "final" / f).is_file() for f in result["files"])

    # a second call skips the finished counties' pairs and stage 1
    before = {p: p.stat().st_mtime_ns for p in (s.work / "stage1").glob("*.json")}
    sw.fit(s)
    after = {p: p.stat().st_mtime_ns for p in (s.work / "stage1").glob("*.json")}
    assert before == after


def test_add_projects_unzips_drops_runs_and_sets_the_title(tmp_path: Path) -> None:
    sw = _tool()
    src = tmp_path / "src" / "hb-1-2026-abc123"
    (src / "rules").mkdir(parents=True)
    (src / "runs" / "old").mkdir(parents=True)
    (src / "runs" / "old" / "x.json").write_text("{}")
    (src / "rules" / "r-1.0.0.yaml").write_text("rules: []\n")
    meta = {
        "id": "hb-1-2026-abc123",
        "title": "HB 1 (2026), my test run",
        "label": "Alachua sample",
        "published_run_id": "old",
        "archived_run_ids": ["older"],
        "rules_versions": [{"version": "1.0.0", "file": "rules/r-1.0.0.yaml"}],
    }
    (src / "project.json").write_text(json.dumps(meta))
    zpath = tmp_path / "hb-1.zip"
    with zipfile.ZipFile(zpath, "w") as z:
        for p in src.rglob("*"):
            z.write(p, p.relative_to(src.parent))
    s = sw.Settings(
        work=tmp_path / "work",
        projects=[zpath],
        titles={"hb-1-2026-abc123": "HB 1 (2026)"},
        workspace=tmp_path / "ws",
    )

    assert sw.add_projects(s) == ["hb-1-2026-abc123"]

    dest = tmp_path / "ws" / "projects" / "hb-1-2026-abc123"
    got = json.loads((dest / "project.json").read_text())
    assert got["title"] == "HB 1 (2026)"
    assert got["label"] == "Florida statewide"
    assert got["published_run_id"] is None and got["archived_run_ids"] == []
    assert not (dest / "runs").exists()
    assert (dest / "rules" / "r-1.0.0.yaml").is_file()


def test_add_projects_refuses_a_project_without_committed_rules(
    tmp_path: Path,
) -> None:
    sw = _tool()
    src = tmp_path / "p"
    src.mkdir()
    (src / "project.json").write_text(json.dumps({"id": "p", "rules_versions": []}))
    s = sw.Settings(work=tmp_path / "w", projects=[src], workspace=tmp_path / "ws")
    with pytest.raises(sw.StepFailed, match="no committed rules"):
        sw.add_projects(s)


def test_alachua_alone_never_sets_the_statewide_switch(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    sw = _tool()
    monkeypatch.delenv("B2P_STATEWIDE", raising=False)
    alachua = sw.Settings(work=Path("/w"), counties=[11], statewide=False)
    assert "B2P_STATEWIDE" not in alachua.env()
    assert sw.Settings(work=Path("/w")).env()["B2P_STATEWIDE"] == "1"
    assert sw.Settings(work=Path("/w")).wanted() == list(range(11, 78))
