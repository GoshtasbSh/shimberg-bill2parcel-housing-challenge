"""This test checks tools/statewide_run.py, the step functions behind the statewide
notebook (team lead 2026-12-02): the fit step on the clearly synthetic three-county
folder of synth_chain (one county's fit-year pairs fail by a planted error and it is
listed, two fitted and shrunk; with D3, 2026-12-03, 12003 itself fits), the
project step on a zipped project, and the command line's Alachua-only switch.
B2P_STATEWIDE=1 is set by monkeypatch only (rule A3).
"""

from __future__ import annotations

import importlib.util
import json
import os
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


def _synthetic(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> tuple[Any, Any]:
    """The tool and Settings on the synthetic three-county chain (in process)."""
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
    return sw, s


needs_places = pytest.mark.skipif(
    not PLACES.is_file(),
    reason="Alachua's baseline needs the places-census layer (read only)",
)


@needs_places
def test_fit_step_fits_two_synthetic_counties_and_lists_the_refused_one(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from synth_chain import COUNTIES

    sw, s = _synthetic(tmp_path, monkeypatch)
    fips = {co: f for co, f in COUNTIES.items()}
    (refused,) = [co for co in COUNTIES if fips[co] == "12007"]
    real = sw.fit_year_tool

    def planted(s_: Any, args: list[str], log: str) -> bool:
        if args[:2] == ["--county", str(refused)]:
            print("ValueError: planted failure for the test")
            return False
        return bool(real(s_, args, log))

    monkeypatch.setattr(sw, "fit_year_tool", planted)

    result = sw.fit(s)

    assert result["fitted"] == [co for co in COUNTIES if co != refused]
    assert list(result["refused"]) == [str(refused)]
    listed = json.loads((s.work / "refused_counties.json").read_text())
    assert listed[str(refused)]["reason"].startswith("fit-year pairs: ")
    assert sorted(f[:5] for f in result["files"]) == ["12001", "12003"]
    assert all((s.work / "final" / f).is_file() for f in result["files"])

    # a second call skips the finished counties' pairs and stage 1
    before = {p: p.stat().st_mtime_ns for p in (s.work / "stage1").glob("*.json")}
    sw.fit(s)
    after = {p: p.stat().st_mtime_ns for p in (s.work / "stage1").glob("*.json")}
    assert before == after

    # 2026-12-19: a finished fit is kept whole; no command runs on the second call
    def never(*_: Any) -> bool:
        raise AssertionError("a finished fit must not be fitted again")

    monkeypatch.setattr(sw, "b2p", never)
    assert sw.fit(s)["files"] == result["files"]
    (s.work / "fit_result.json").unlink()  # the way to ask for a new fit
    with pytest.raises(AssertionError, match="must not be fitted again"):
        sw.fit(s)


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

    # 2026-12-19: a bill this work folder already ran and published is kept when the
    # step runs again, so a stop at a later bill does not run the first one again.
    (dest / "runs" / "new").mkdir(parents=True)
    got["published_run_id"] = "new"
    (dest / "project.json").write_text(json.dumps(got))
    record = {"counties": [11], "runs": {"hb-1-2026-abc123": {"run_id": "new"}}}
    (tmp_path / "work").mkdir(exist_ok=True)
    (tmp_path / "work" / "runs.json").write_text(json.dumps(record))
    assert sw.add_projects(s) == ["hb-1-2026-abc123"]
    assert json.loads((dest / "project.json").read_text())["published_run_id"] == "new"
    assert (dest / "runs" / "new").is_dir()
    # another work folder (the Alachua test before the full run) keeps nothing
    other = sw.Settings(
        work=tmp_path / "work2", projects=[zpath], workspace=s.workspace
    )
    assert sw.add_projects(other) == ["hb-1-2026-abc123"]
    assert json.loads((dest / "project.json").read_text())["published_run_id"] is None
    assert not (dest / "runs").exists()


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


def test_statewide_gives_duckdb_a_share_of_memory(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A Broward test ran out of DuckDB's 1 GiB engine cap; statewide, each county
    fitted at once gets half the memory over the workers, at least 1 GiB, and a
    value already set wins. Alachua alone keeps the engine's own cap."""
    sw = _tool()
    monkeypatch.delenv("B2P_DUCKDB_MEMORY_LIMIT", raising=False)
    ram = os.sysconf("SC_PAGE_SIZE") * os.sysconf("SC_PHYS_PAGES")
    one = sw.Settings(work=Path("/w"), workers=1).env()["B2P_DUCKDB_MEMORY_LIMIT"]
    assert one == f"{max(2**30, ram // 2)}B"
    many = sw.Settings(work=Path("/w"), workers=10_000).env()
    assert many["B2P_DUCKDB_MEMORY_LIMIT"] == f"{2**30}B"
    alachua = sw.Settings(work=Path("/w"), counties=[11], statewide=False)
    assert "B2P_DUCKDB_MEMORY_LIMIT" not in alachua.env()
    monkeypatch.setenv("B2P_DUCKDB_MEMORY_LIMIT", "3GiB")
    assert sw.Settings(work=Path("/w")).env()["B2P_DUCKDB_MEMORY_LIMIT"] == "3GiB"


def test_expected_misses_are_sorted_from_failures_to_retry(tmp_path: Path) -> None:
    sw = _tool()
    s = sw.Settings(work=tmp_path / "w", data=tmp_path / "d")
    failed = {
        "zoning-rules": "zoning-rules has no table for counties [49]; the old data "
        "is kept",
        "impact-fees": "b2p data fetch impact-fees: no impact fee rows for county 49 "
        "in fees.yaml (rows exist for 11, 47); the old data is kept",
        "rents-acs": "HTTP 503",
    }
    expected, retry = sw._sort_failures(s, failed)
    assert set(expected) == {"zoning-rules", "impact-fees"}
    assert "statewide zoning estimate" in expected["zoning-rules"]
    assert "flagged missing part" in expected["impact-fees"]
    assert retry == {"rents-acs": "HTTP 503"}


@needs_places
def test_a_county_failing_stage_two_is_left_out_and_the_rest_pooled_again(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # 2026-12-03: one county never stops the run (planted stage-2 failure of 12003)
    from synth_chain import COUNTIES

    sw, s = _synthetic(tmp_path, monkeypatch)
    (bad,) = [co for co, f in COUNTIES.items() if f == "12003"]
    real = sw.b2p
    pools: list[list[str]] = []

    def planted(s_: Any, args: list[str], log: str) -> bool:
        if args[:2] == ["fit", "pool"]:
            pools.append(sorted(Path(x).name[:5] for x in args[3:-2]))
        if (
            "--pool" in args
            and "--county" in args
            and args[args.index("--county") + 1] == str(bad)
        ):
            print("ValueError: planted stage 2 failure")
            return False
        return bool(real(s_, args, log))

    monkeypatch.setattr(sw, "b2p", planted)
    result = sw.fit(s)
    assert list(result["refused"]) == [str(bad)]
    assert result["refused"][str(bad)].startswith("stage 2: ")
    assert sorted(f[:5] for f in result["files"]) == ["12001", "12007"]
    assert pools == [["12001", "12003", "12007"], ["12001", "12007"]]


def test_fit_workers_follow_the_machine() -> None:
    sw = _tool()
    assert sw.Settings(work=Path("/w"), in_process=True).fit_workers() == 1
    assert sw.Settings(work=Path("/w"), workers=5).fit_workers() == 5
    assert sw.Settings(work=Path("/w")).fit_workers() >= 1


def test_results_tables_list_every_county_and_place(tmp_path: Path) -> None:
    # 2026-12-03: the spreadsheet tables of the zip, from planted publish files
    import csv

    sw = _tool()
    pub, work = tmp_path / "publish", tmp_path / "work"
    run = pub / "runs" / "r1"
    run.mkdir(parents=True)
    work.mkdir()
    band = {"median": 5.0, "p10": 1.0, "p90": 9.0}
    (pub / "bills.json").write_text(json.dumps({"bills": [
        {"title": "HB 1 (2026)", "run_id": "r1", "project_id": "p"}]}))  # fmt: skip
    (run / "places_unit.json").write_text(json.dumps({"counties": [{
        "county_fips": "12073", "scenario": "p", "county": band, "unincorporated": band,
        "new_plat": band, "places": [{"place": "1270600", "name": "Tallahassee",
                                      **band}]}]}))  # fmt: skip
    (work / "refused_counties.json").write_text(json.dumps(
        {"49": {"county": "Liberty", "reason": "stage 1: planted"}}))  # fmt: skip
    county, place, readme = sw.results_tables(pub, work)
    rows = list(csv.DictReader(county.open()))
    assert [(r["county"], r["status"]) for r in rows] == [
        ("Leon", "fitted"), ("Liberty", "left out")]  # fmt: skip
    assert rows[0]["extra_homes_5yr_median"] == "5.0" and rows[1]["reason"]
    assert rows[0]["scenario"] == "p"
    (p,) = list(csv.DictReader(place.open()))
    assert p["place"] == "Tallahassee" and p["extra_homes_5yr_p90"] == "9.0"
    assert "results_by_county.csv" in readme.read_text()


def test_a_failed_bill_or_missing_benchmarks_is_never_silent(tmp_path: Path) -> None:
    """2026-12-06 (a Broward test said "Step 6 OK" with HB 399 failed on memory):
    problems() names every failed bill and the missing benchmarks, and the tables
    carry a "run failed" row per county for the failed bill."""
    import csv

    sw = _tool()
    pub, work = tmp_path / "publish", tmp_path / "work"
    pub.mkdir()
    work.mkdir()
    (pub / "bills.json").write_text(json.dumps({"bills": []}))
    ok = {"run_id": "r2", "benchmarks": [], "jobs": []}
    why = "hb: run failed: The run used more than its 12,288 MB memory cap"
    (work / "runs.json").write_text(json.dumps(
        {"counties": [16], "runs": {"sb": ok}, "failed": {"hb": why}}))  # fmt: skip
    found = sw.problems(work)
    assert found[0] == f"hb failed: {why}"
    assert any("benchmarks were not made" in m for m in found)
    assert any("GB of memory" in m for m in found)
    county, _, _ = sw.results_tables(pub, work, {"hb": "HB 399 (2026)"})
    (row,) = list(csv.DictReader(county.open()))
    assert (row["bill"], row["county"], row["status"]) == (
        "HB 399 (2026)", "Broward", "run failed")  # fmt: skip
    assert row["reason"] == why and row["extra_homes_5yr_median"] == ""
    done = {"run_id": "r1", "benchmarks": ["b1"], "jobs": []}
    (work / "runs.json").write_text(json.dumps(
        {"counties": [16], "runs": {"hb": done, "sb": ok}, "failed": {}}))  # fmt: skip
    assert sw.problems(work) == []


def test_notes_say_when_a_zero_or_a_capped_number_is_not_an_effect(
    tmp_path: Path,
) -> None:
    """2026-12-06 (a Clay review): a 0 the model cannot produce otherwise, a headline
    that is the demand ceiling minus today, and a place below today only because of
    that ceiling each carry a note in the tables."""
    import csv

    sw = _tool()
    pub, work, ws = tmp_path / "publish", tmp_path / "work", tmp_path / "ws"
    run = pub / "runs" / "r1"
    run.mkdir(parents=True)
    work.mkdir()
    zero = {"median": 0.0, "p10": 0.0, "p90": 0.0}
    up = {"median": 50.0, "p10": 40.0, "p90": 60.0}
    (pub / "bills.json").write_text(json.dumps({"bills": [
        {"title": "HB 1", "run_id": "r1", "project_id": "p"}]}))  # fmt: skip
    from b2p import aggregate

    cap = aggregate.demand_label(0.999)
    floor = ["builder_response_at_floor"]
    (run / "run.json").write_text(json.dumps({"figures": [
        {"level": "state", "scenario": "today", "labels": [], "badges": []},
        {"level": "state", "scenario": "p", "labels": [], "badges": floor},
        {"level": "state", "scenario": "fees", "labels": [], "badges": floor},
        {"level": "state", "scenario": "mm", "labels": [cap], "badges": floor},
    ]}))  # fmt: skip
    row = {"county_fips": "12019", "unincorporated": zero, "new_plat": zero}
    (run / "places_unit.json").write_text(json.dumps({"counties": [
        {**row, "scenario": "p", "county": zero, "places": []},
        {**row, "scenario": "fees", "county": zero, "places": []},
        {**row, "scenario": "mm", "county": up, "places": [
            {"place": "1", "name": "Up", **up},
            {"place": "2", "name": "Down", "median": -5.0, "p10": -9.0,
             "p90": -1.0}]},
    ]}))  # fmt: skip
    m = ws / "projects" / "p" / "runs" / "r1"
    m.mkdir(parents=True)
    (m / "manifest.json").write_text(json.dumps({"rules_simulated": {
        "p": {"approved": ["r1", "r2"], "not_simulated": [
            {"id": "r1", "field": "f", "clause": "c"},
            {"id": "r2", "field": "f", "clause": "c"}]},
        "fees": {"approved": ["x"], "not_simulated": []}}}))  # fmt: skip
    county, place, _ = sw.results_tables(pub, work, None, ws)
    notes = {r["scenario"]: r["note"] for r in csv.DictReader(county.open())}
    assert notes["p"] == sw.NOT_MODELLED.format(n=2)
    assert notes["fees"] == sw.NO_RESPONSE_FLOOR
    assert notes["mm"] == cap
    places = {r["place"]: r["note"] for r in csv.DictReader(place.open())}
    assert places == {"Up": "", "Down": sw.PLACE_BELOW_CEILING}
    # without the manifest the bill's 0 still says it is not a measured zero
    county, _, _ = sw.results_tables(pub, work, None, None)
    first = next(csv.DictReader(county.open()))
    assert first["note"] == sw.NO_RESPONSE_FLOOR


def test_a_finished_fit_is_kept_until_its_record_or_its_settings_change(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # 2026-12-19, with no data: the record of a finished fit decides the skip.
    sw = _tool()
    s = sw.Settings(work=tmp_path / "work", counties=[11], years=(2021, 2025))
    (s.work / "final").mkdir(parents=True)
    (s.work / "final" / "12001-abc.json").write_text("{}")
    (s.work / "parcel_counts.json").write_text(json.dumps({"11": 5}))
    done = {
        "fitted": [11],
        "refused": {},
        "files": ["12001-abc.json"],
        "asked": [11],
        "years": [2021, 2025],
    }
    (s.work / "fit_result.json").write_text(json.dumps(done))

    def never(*_: Any) -> bool:
        raise AssertionError("fitted again")

    monkeypatch.setattr(sw, "b2p", never)
    monkeypatch.setattr(sw, "fit_year_tool", never)
    monkeypatch.setattr(sw, "fips_of", lambda co: "12001")
    monkeypatch.setattr(sw, "name_of", lambda co: "Alachua")
    assert sw.fit(s) == done
    for change in ({"years": [2016, 2019]}, {"asked": [11, 12]}, {"files": ["x.json"]}):
        (s.work / "fit_result.json").write_text(json.dumps(done | change))
        with pytest.raises(sw.StepFailed, match="No county passed stage 1"):
            sw.fit(s)  # not kept: the fit starts again (and fails here, by the plant)


def test_a_command_the_system_killed_says_so_in_its_log(tmp_path: Path) -> None:
    # 2026-12-19: a fit killed for memory left only a progress line as its reason.
    sw = _tool()
    s = sw.Settings(work=tmp_path / "work")
    assert sw.run(s, ["/bin/sh", "-c", "echo working; kill -9 $$"], "killed") is False
    assert sw._last_error(s.work / "logs" / "killed.log").startswith(sw.KILLED + " 9")
    assert sw.run(s, ["/bin/sh", "-c", "echo no; exit 3"], "failed") is False
    assert sw._last_error(s.work / "logs" / "failed.log") == "no"


def test_a_county_the_system_killed_is_fitted_once_more_alone(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # 2026-12-19: with other counties sharing the memory a big county can be killed;
    # it is tried again alone before it is left out.
    sw = _tool()
    s = sw.Settings(work=tmp_path / "work", counties=[11])
    s.work.mkdir()
    (s.work / "parcel_counts.json").write_text(json.dumps({"11": 5}))
    calls: list[str] = []

    def pairs_tool(_s: Any, args: list[str], log: str) -> bool:
        calls.append(log)
        if len(calls) == 1:
            (sw._logs(s) / f"{log}.log").write_text(f"reading\n{sw.KILLED} 9: x\n")
            return False
        out = Path(args[args.index("--out") + 1])
        out.mkdir(parents=True)
        (out / "pairs.json").write_text("{}")
        return True

    def b2p(_s: Any, args: list[str], log: str) -> bool:
        if list(args[:2]) != ["fit", "write-fitted"]:
            return False  # the pool: the test stops here
        out = Path(args[args.index("--out") + 1])
        out.mkdir(parents=True, exist_ok=True)
        (out / "12001-a.json").write_text("{}")
        return True

    monkeypatch.setattr(sw, "fit_year_tool", pairs_tool)
    monkeypatch.setattr(sw, "b2p", b2p)
    monkeypatch.setattr(sw, "fips_of", lambda co: "12001")
    monkeypatch.setattr(sw, "name_of", lambda co: "Alachua")
    with pytest.raises(sw.StepFailed, match="fit pool failed"):
        sw.fit(s)
    assert calls == ["3-pairs-11", "3-pairs-11"]
    assert json.loads((s.work / "refused_counties.json").read_text()) == {}

    # a county that only fails (not killed) is not tried again
    calls.clear()
    for name in ("pairs", "stage1"):
        __import__("shutil").rmtree(s.work / name)

    def refuses(_s: Any, args: list[str], log: str) -> bool:
        calls.append(log)
        (sw._logs(s) / f"{log}.log").write_text("ValueError: no permits\n")
        return False

    monkeypatch.setattr(sw, "fit_year_tool", refuses)
    with pytest.raises(sw.StepFailed, match="No county passed stage 1"):
        sw.fit(s)
    assert calls == ["3-pairs-11"]


def test_runs_json_is_written_after_every_bill(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # 2026-12-19: a run stopped during the second bill keeps the first one's record,
    # so the next try does not run the first bill again.
    sw = _tool()
    s = sw.Settings(work=tmp_path / "work", workspace=tmp_path / "ws", counties=[11])
    for pid in ("a-bill", "b-bill"):
        (s.workspace / "projects" / pid).mkdir(parents=True)
        (s.workspace / "projects" / pid / "project.json").write_text("{}")

    class Api:
        def terminate(self) -> None: ...
        def wait(self, _t: float) -> int:
            return 0

    def run_one(_s: Any, pid: str, counties: list[int], bench: list[str]) -> Any:
        if pid == "b-bill":
            raise KeyboardInterrupt  # the machine or the notebook is stopped
        return {"run_id": "r1", "minutes": 1.0, "benchmarks": bench, "jobs": []}

    monkeypatch.setattr(sw, "dirty_files", lambda: [])
    monkeypatch.setattr(sw, "fitted_counties", lambda: [11])
    monkeypatch.setattr(sw.subprocess, "Popen", lambda *a, **k: Api())
    monkeypatch.setattr(sw, "_wait_api", lambda *_: None)
    monkeypatch.setattr(sw, "_run_one", run_one)
    with pytest.raises(KeyboardInterrupt):
        sw.run_projects(s)
    kept = json.loads((s.work / "runs.json").read_text())
    assert kept["counties"] == [11] and kept["runs"]["a-bill"]["run_id"] == "r1"


@pytest.mark.parametrize("named", [None, "3"])
def test_the_runs_take_one_county_per_chunk_unless_the_person_set_a_size(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, named: str | None
) -> None:
    # 2026-12-19: a chunk's lots are all in memory at once; four large counties
    # together pass the run cap of a 64 GB server, one county alone does not.
    sw = _tool()
    s = sw.Settings(work=tmp_path / "work", workspace=tmp_path / "ws", counties=[11])
    (s.workspace / "projects" / "a-bill").mkdir(parents=True)
    (s.workspace / "projects" / "a-bill" / "project.json").write_text("{}")
    seen: dict[str, str] = {}

    class Api:
        def terminate(self) -> None: ...
        def wait(self, _t: float) -> int:
            return 0

    def popen(*_a: Any, **kw: Any) -> Api:
        seen.update(kw["env"])
        return Api()

    if named is None:
        monkeypatch.delenv("B2P_COUNTIES_PER_CHUNK", raising=False)
    else:
        monkeypatch.setenv("B2P_COUNTIES_PER_CHUNK", named)
    monkeypatch.setattr(sw, "dirty_files", lambda: [])
    monkeypatch.setattr(sw, "fitted_counties", lambda: [11])
    monkeypatch.setattr(sw.subprocess, "Popen", popen)
    monkeypatch.setattr(sw, "_wait_api", lambda *_: None)
    monkeypatch.setattr(
        sw, "_run_one",
        lambda _s, _pid, _counties, bench: {
            "run_id": "r1", "minutes": 1.0, "benchmarks": bench, "jobs": [],
        },
    )  # fmt: skip
    sw.run_projects(s)
    assert seen["B2P_COUNTIES_PER_CHUNK"] == (named or "1")


def _download_calls(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, report: Any, fails: set[str]
) -> tuple[Any, Any, list[list[str]]]:
    """The tool with b2p recorded: a fetch of a layer in fails fails, every other
    command succeeds; download stops before data verify (the test ends there)."""
    sw = _tool()
    s = sw.Settings(
        work=tmp_path / "work", workspace=tmp_path / "ws", data=tmp_path / "data"
    )
    if report is not None:
        sw._write_json(s.work / "download_report.json", report)
    calls: list[list[str]] = []

    def b2p(_s: Any, args: list[str], log: str) -> bool:
        calls.append(list(args))
        if args[:2] == ["data", "verify"]:
            raise KeyboardInterrupt  # the step goes past the fetches: stop here
        if args[:2] == ["data", "fetch"] and args[2] in fails:
            (sw._logs(s) / f"{log}.log").write_text(
                f"b2p data fetch {args[2]}: still broken\n"
            )
            return False
        return True

    monkeypatch.setattr(sw, "b2p", b2p)
    s.data.mkdir(parents=True, exist_ok=True)
    (s.data / sw.STORE).write_text("")  # the store the fetches built
    return sw, s, calls


def test_a_later_download_fetches_only_the_layers_that_failed(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # 2026-12-20: the statewide download took over four hours and stopped on four
    # layers; the next try must not fetch the whole state again.
    old = {  # written before 2026-12-20: no counties
        "expected_missing": {"flood-nfhl": "licence"},
        "failed": {"roads-tiger": "broken zip", "databook-dor": "0 Orange rows"},
    }
    sw, s, calls = _download_calls(tmp_path, monkeypatch, old, set())
    with pytest.raises(KeyboardInterrupt):
        sw.download(s)
    fetches = [c for c in calls if c[:2] == ["data", "fetch"]]
    assert [c[2] for c in fetches] == ["databook-dor", "roads-tiger"]
    assert all("--all" not in c for c in calls)
    report = json.loads((s.work / "download_report.json").read_text())
    assert report["failed"] == {} and report["counties"] == s.wanted()


def test_a_layer_failing_again_is_named_and_the_next_try_fetches_only_it(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    old = {"failed": {"roads-tiger": "broken zip", "databook-dor": "0 Orange rows"}}
    sw, s, calls = _download_calls(tmp_path, monkeypatch, old, {"roads-tiger"})
    with pytest.raises(sw.StepFailed, match="roads-tiger"):
        sw.download(s)
    report = json.loads((s.work / "download_report.json").read_text())
    assert list(report["failed"]) == ["roads-tiger"]
    calls.clear()
    with pytest.raises(sw.StepFailed, match="roads-tiger"):
        sw.download(s)
    assert [c[2] for c in calls if c[:2] == ["data", "fetch"]] == ["roads-tiger"]


@pytest.mark.parametrize(
    "report",
    [
        None,  # no earlier download
        {"counties": [11], "failed": {"roads-tiger": "x"}},  # other counties
        {"counties": None},  # not a finished report
        "not a dict",
    ],
)
def test_without_a_matching_report_the_whole_state_is_fetched(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, report: Any
) -> None:
    sw, s, calls = _download_calls(tmp_path, monkeypatch, report, set())
    with pytest.raises(KeyboardInterrupt):
        sw.download(s)
    assert calls[0][:4] == ["data", "fetch", "--all", "--allow-large"]


def test_an_old_report_without_counties_is_not_used_for_some_counties(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    sw, s, calls = _download_calls(
        tmp_path, monkeypatch, {"failed": {"roads-tiger": "x"}}, set()
    )
    some = sw.Settings(work=s.work, workspace=s.workspace, data=s.data, counties=[11])
    assert sw._earlier_failures(some) is None
    assert sw._earlier_failures(s) == {"roads-tiger": "x"}


def test_a_failed_verify_after_a_resumed_download_drops_the_report(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # review note 2026-12-20: an earlier report must not make every later try skip
    # the fetch when the data it trusted does not verify
    sw, s, calls = _download_calls(
        tmp_path, monkeypatch, {"failed": {"roads-tiger": "x"}}, set()
    )

    def b2p(_s: Any, args: list[str], log: str) -> bool:
        calls.append(list(args))
        return args[:2] != ["data", "verify"]

    monkeypatch.setattr(sw, "b2p", b2p)
    with pytest.raises(sw.StepFailed, match="data verify failed"):
        sw.download(s)
    assert not (s.work / "download_report.json").exists()
    calls.clear()
    with pytest.raises(sw.StepFailed, match="data verify failed"):
        sw.download(s)
    assert calls[0][:3] == ["data", "fetch", "--all"]


def test_heavy_fits_are_limited_by_memory_and_pairs_are_not(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # 2026-12-21: six stage 1 fits at once ran the 94 GB server out of memory
    import threading
    import time as _time

    sw = _tool()
    assert [sw.heavy_slots(g, 9) for g in (8, 94, 157, 288, 1000)] == [1, 1, 2, 6, 9]
    assert sw.heavy_slots(16, 1) == 1 and sw.heavy_slots(157, 6) == 3
    for ram, w in ((94, 9), (157, 9), (288, 9), (288, 6)):  # inside 95% of memory
        h = sw.heavy_slots(ram, w)
        assert h == 1 or h * sw.HEAVY_GB + (w - h) * sw.PAIRS_GB <= 0.95 * ram
    counties = [11, 12, 13, 14, 15, 16]
    s = sw.Settings(work=tmp_path / "work", counties=counties, workers=6)
    s.work.mkdir()
    (s.work / "parcel_counts.json").write_text(
        json.dumps({str(c): 5 for c in counties})
    )
    lock = threading.Lock()
    now = {"pairs": 0, "fit": 0}
    peak = {"pairs": 0, "fit": 0}

    def busy(kind: str) -> None:
        with lock:
            now[kind] += 1
            peak[kind] = max(peak[kind], now[kind])
        _time.sleep(0.05)
        with lock:
            now[kind] -= 1

    def pairs_tool(_s: Any, args: list[str], log: str) -> bool:
        busy("pairs")
        out = Path(args[args.index("--out") + 1])
        out.mkdir(parents=True)
        (out / "pairs.json").write_text("{}")
        return True

    def b2p(_s: Any, args: list[str], log: str) -> bool:
        if list(args[:2]) != ["fit", "write-fitted"]:
            return False  # the pool: the test stops here
        busy("fit")
        co = args[args.index("--county") + 1]
        out = Path(args[args.index("--out") + 1])
        out.mkdir(parents=True, exist_ok=True)
        (out / f"120{co}-a.json").write_text("{}")
        return True

    monkeypatch.setattr(sw, "fit_year_tool", pairs_tool)
    monkeypatch.setattr(sw, "b2p", b2p)
    monkeypatch.setattr(sw, "fips_of", lambda co: f"120{co}")
    monkeypatch.setattr(sw, "name_of", lambda co: f"C{co}")
    monkeypatch.setattr(sw, "heavy_slots", lambda ram_gb, workers=1: 2)
    with pytest.raises(sw.StepFailed, match="fit pool failed"):
        sw.fit(s)
    assert peak["pairs"] > 2 and peak["fit"] == 2
    assert len(list((s.work / "stage1").glob("*.json"))) == len(counties)
