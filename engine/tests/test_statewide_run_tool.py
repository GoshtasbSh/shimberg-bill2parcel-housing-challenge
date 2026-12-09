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


# ---- 2026-12-08 final check of the notebook (fixes found by a read of every step)


def test_a_manual_steps_layer_and_a_failed_store_build_are_read(tmp_path: Path) -> None:
    """A "manual steps needed" layer is a failure step 2 retries and reports (it was
    not read, so step 2 said OK), and a failed store rebuild after a fetch is seen."""
    sw = _tool()
    log = tmp_path / "2-fetch.log"
    log.write_text(
        "nal-dor: manual steps needed: the DOR portal folder moved\n"
        "flood-nfhl: fetch failed: refused: licence (fail closed)\n"
        "b2p data build-store: no parcels\n"
    )
    got = sw.fetch_failures(log)
    assert got["nal-dor"].startswith("manual steps needed: ")
    assert "fail closed" in got["flood-nfhl"]
    s = sw.Settings(work=tmp_path / "w", data=tmp_path / "d")
    expected, retry = sw._sort_failures(s, got)
    assert set(expected) == {"flood-nfhl"} and set(retry) == {"nal-dor"}
    assert sw._store_failed(log)
    log.write_text("built x with views: parcels\n")
    assert not sw._store_failed(log)


def test_roads_and_transit_stops_cover_every_county_on_the_server(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """With no county list, roads-tiger and transit-ntad fetched Alachua only, so a
    statewide run had no walk network or stops outside Alachua; on the server (and
    only there, A3) None now means every county."""
    for layer in ("roads-tiger", "transit-ntad"):
        spec = importlib.util.spec_from_file_location(
            f"fetch_{layer.replace('-', '_')}", REPO / "layers" / layer / "fetch.py"
        )
        assert spec is not None and spec.loader is not None
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        monkeypatch.delenv("B2P_STATEWIDE", raising=False)
        assert mod._wanted(None) == [11]
        assert mod._wanted([11]) == [11]
        monkeypatch.setenv("B2P_STATEWIDE", "1")
        assert mod._wanted(None) == list(range(11, 78))
        assert mod._wanted([20, 16]) == [16, 20]


def test_step_7_never_says_complete_when_step_6_stopped(tmp_path: Path) -> None:
    sw = _tool()
    assert sw.problems(tmp_path) == [
        "step 6 did not run or did not finish (no runs.json)"
    ]
    ok = {"run_id": "r1", "benchmarks": ["b"], "jobs": []}
    (tmp_path / "runs.json").write_text(json.dumps({
        "projects": ["hb", "sb"], "counties": [16], "runs": {"hb": ok},
        "failed": {}, "finished": False}))  # fmt: skip
    found = sw.problems(tmp_path)
    assert any("stopped before every bill" in m for m in found)
    assert "sb was not run" in found


def test_a_busy_port_is_skipped() -> None:
    import socket

    sw = _tool()
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        sock.listen()
        busy = sock.getsockname()[1]
        assert sw._free_port(busy) != busy


def test_stage_one_files_of_older_code_are_not_reused(tmp_path: Path) -> None:
    sw = _tool()
    old = (
        tmp_path
        / "12019-0000000000000000000000000000000000000000000000000000000000000000.json"
    )
    old.write_text("{}")
    assert not sw._usable(old)


def test_each_county_note_reads_its_own_ceiling_share(tmp_path: Path) -> None:
    """On a run of many counties the state label means "binds in any county"; each
    county row and its places now read the county's own share from beta_sweep.json
    at the run's beta (2026-12-08)."""
    import csv

    from b2p import aggregate

    sw = _tool()
    pub, work = tmp_path / "publish", tmp_path / "work"
    run = pub / "runs" / "r1"
    run.mkdir(parents=True)
    work.mkdir()
    (pub / "bills.json").write_text(json.dumps({"bills": [
        {"title": "HB 1", "run_id": "r1", "project_id": "p"}]}))  # fmt: skip
    cap = aggregate.demand_label(0.99)
    (run / "run.json").write_text(json.dumps({"figures": [
        {"level": "state", "scenario": "mm", "labels": [cap], "badges": [],
         "median": 80.0}]}))  # fmt: skip
    own = aggregate.demand_label(0.97)
    sweep = [
        {"scenario": "mm", "level": "state", "beta": 0.0, "median": 80.0,
         "demand_limited": True, "demand_limited_label": cap},
        {"scenario": "mm", "level": "county", "beta": 0.0, "county_fips": "12019",
         "demand_limited": True, "demand_limited_label": own},
        {"scenario": "mm", "level": "county", "beta": 0.0, "county_fips": "12001",
         "demand_limited": False, "demand_limited_label": None},
        {"scenario": "mm", "level": "state", "beta": 0.5, "median": 10.0,
         "demand_limited": True, "demand_limited_label": cap},
    ]  # fmt: skip
    (run / "beta_sweep.json").write_text(json.dumps(sweep))
    up = {"median": 40.0, "p10": 30.0, "p90": 50.0}
    down = {"median": -5.0, "p10": -9.0, "p90": -1.0}
    zero = {"median": 0.0, "p10": 0.0, "p90": 0.0}
    (run / "places_unit.json").write_text(json.dumps({"counties": [
        {"county_fips": fips, "scenario": "mm", "county": up,
         "unincorporated": zero, "new_plat": zero,
         "places": [{"place": fips + "1", "name": "Down " + fips, **down}]}
        for fips in ("12019", "12001")]}))  # fmt: skip
    county, place, _ = sw.results_tables(pub, work, None, None)
    notes = {r["county_fips"]: r["note"] for r in csv.DictReader(county.open())}
    assert notes == {"12019": own, "12001": ""}
    places = {r["place"]: r["note"] for r in csv.DictReader(place.open())}
    assert places == {"Down 12019": sw.PLACE_BELOW_CEILING, "Down 12001": ""}


def test_the_fit_branch_moves_to_this_code_and_keeps_an_older_one(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    sw = _tool()
    repo = tmp_path / "repo"
    repo.mkdir()

    def g(*a: str) -> str:
        from b2p.io import spawn

        return spawn(
            ["git", "-C", str(repo), *a], timeout=60, check=True
        ).stdout.decode()

    g("init", "-q", "-b", "main")
    g("-c", "user.name=t", "-c", "user.email=t@t", "commit", "-q", "--allow-empty",
      "-m", "a")  # fmt: skip
    g("switch", "-q", "-c", sw.BRANCH)
    g("-c", "user.name=t", "-c", "user.email=t@t", "commit", "-q", "--allow-empty",
      "-m", "old fit")  # fmt: skip
    g("switch", "-q", "main")
    g("-c", "user.name=t", "-c", "user.email=t@t", "commit", "-q", "--allow-empty",
      "-m", "new code")  # fmt: skip
    monkeypatch.setattr(sw, "REPO", repo)
    sw._switch_branch(sw.BRANCH)
    assert g("branch", "--show-current").strip() == sw.BRANCH
    assert g("log", "-1", "--format=%s").strip() == "new code"
    kept = [b for b in g("branch", "--format=%(refname:short)").split()
            if b.startswith(sw.BRANCH + "-old-")]  # fmt: skip
    assert len(kept) == 1


def test_a_statewide_lever_point_goes_out_with_state_figures_only() -> None:
    from b2p import publish

    state = {"level": "state", "scenario": "b"}
    one = {"answers": {"figures": [state, {"level": "county", "county_fips": "1"}]}}
    body = b"unchanged bytes"
    assert publish._point_out(body, one) == body  # one county: byte-identical
    many = {"answers": {"figures": [
        state, {"level": "county", "county_fips": "1"},
        {"level": "county", "county_fips": "2"}]}}  # fmt: skip
    out = json.loads(publish._point_out(body, many))
    assert out["answers"]["figures"] == [state]


def test_one_county_without_transit_stops_never_fails_the_layer(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Review 2026-12-08: of several counties, one with no NTAD stop in its box is
    left without a part and named; the others are written."""
    spec = importlib.util.spec_from_file_location(
        "fetch_transit_ntad_skip", REPO / "layers" / "transit-ntad" / "fetch.py"
    )
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    import pyarrow as pa  # type: ignore[import-untyped]

    def stops(layer: str, co: int, local: bool) -> Any:
        if co == 49:
            raise ValueError("no NTAD stops in the county 49 box (1, 2); kept")
        return pa.table({"download_date": pa.array(["2026-01-01"])})

    monkeypatch.setattr(mod, "county_stops", stops)
    monkeypatch.setattr(mod, "layer_info", lambda *a, **k: {"lastEditDate": None})
    monkeypatch.setattr(mod, "snapshot_of", lambda out, date: (out, date))
    monkeypatch.setenv("B2P_STATEWIDE", "1")
    mod.fetch(tmp_path, [20, 49])
    assert (tmp_path / "co_no=20" / "part.parquet").is_file()
    assert not (tmp_path / "co_no=49").exists()
    with pytest.raises(ValueError, match="no NTAD stops"):
        mod.fetch(tmp_path / "one", [49])


def test_county_notes_use_the_runs_headline_beta() -> None:
    """A capped median can repeat across betas; the run's own beta decides."""
    sw = _tool()
    rows = [
        {"scenario": "s", "level": "state", "beta": b, "median": 5.0,
         "demand_limited": True} for b in (0.0, 0.5)
    ] + [
        {"scenario": "s", "level": "county", "beta": 0.5, "county_fips": "1",
         "demand_limited_label": "own"},
        {"scenario": "s", "level": "county", "beta": 0.0, "county_fips": "1",
         "demand_limited_label": "other"},
    ]  # fmt: skip
    state = {"scenario": "s", "median": 5.0}
    assert sw._county_demand(rows, state, "cap", 2) == {}  # ambiguous by median
    assert sw._county_demand(rows, state, "cap", 2, 0.5) == {"1": "own"}


@pytest.mark.skipif(
    not hasattr(os, "chflags"), reason="st_flags are a BSD/macOS feature"
)
def test_online_only_cloud_files_of_the_parcels_folder_are_named(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A Dropbox 'online-only' Parcels.gdb file reads as empty and GDAL stops with a
    bare filegdbtable.cpp error (live run 2026-12-08); step 1 names the files. The
    dataless bit cannot be set by a user, so the hidden bit stands in for it here."""
    sw = _tool()
    gdb = tmp_path / "Parcels.gdb"
    gdb.mkdir()
    (gdb / "a00000001.gdbtable").write_bytes(b"x")
    cloud = gdb / "a00000004.gdbtable"
    cloud.write_bytes(b"x")
    assert sw._online_only(gdb) == []
    os.chflags(cloud, 0x8000)  # UF_HIDDEN
    monkeypatch.setattr(sw, "SF_DATALESS", 0x8000)
    assert sw._online_only(gdb) == ["a00000004.gdbtable"]
    zpath = tmp_path / "hb.zip"
    zpath.write_bytes(b"x")
    s = sw.Settings(work=tmp_path / "work", data=tmp_path, projects=[zpath])
    with pytest.raises(sw.StepFailed, match="online-only cloud placeholders"):
        sw.check(s)
    s.download = False  # step 2 then reads nothing from the geodatabase
    assert sw.check(s)["parcels_layer"] == "not used"


def test_memory_check_stops_a_run_too_big_for_the_cap_and_names_its_chunk() -> None:
    """2026-12-09: the check before step 6 uses the engine's own county chunks and
    the measured memory slope: Clay, Leon and Liberty with the five benchmarks (7
    tables) need more than a 12,288 MB cap (the cap that stopped the live run) and
    fit the 14,336 MB cap of a 16 GB machine; the bill alone fits either."""
    tool = _tool()
    counts = {"20": 104875, "47": 110957, "49": 5918}  # the live run's parcel counts
    assert tool.run_cap_mb(16384) == 14336
    assert tool.run_cap_mb(4096) == tool.RUN_MEM_MIN_MB
    need = tool.run_memory_mb(counts, [20, 47, 49], 7)
    assert 13180 < need <= 14336  # above the measured 13,180 MB peak
    tables = {"hb": 7, "sb": 2}
    out = tool.memory_problems(counts, [49, 20, 47], tables, 4, 12288)
    assert len(out) == 1 and out[0].startswith("hb: the counties 20 ")
    assert "47 Leon" in out[0] and "12,288 MB" in out[0]
    assert tool.memory_problems(counts, [20, 47, 49], tables, 4, 14336) == []
    # chunks of one county: the largest county alone decides
    one = tool.memory_problems(counts, [20, 47, 49], {"hb": 7}, 1, 7000)
    assert len(one) == 1 and "47 Leon" in one[0] and "20 " not in one[0]
    assert tool.counties_per_chunk() >= 1
