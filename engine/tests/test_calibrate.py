# These tests check b2p calibrate: the calibration.json it writes next to a run (priors,
# backtest, proxy accuracy, limitations, studies, the compiler accuracy read from the
# committed compiler evaluation), its labels, its refusals of a bad run folder, and that
# reproduce ignores the file. Session 06 WP4 made them on the clearly synthetic store
# sample with a permits table added; every number is illustrative. The Session 07
# recheck added the compiler accuracy tests.
import json
import shutil
from pathlib import Path
from typing import Any

import duckdb
import pytest
from b2p.calibrate import CalibrateError, calibrate, run_label
from b2p.cli import main
from b2p.compiler.evaluation import ARTIFACT, FIXTURES
from b2p.draws import TAKE_UP_KEYS
from b2p.evidence import load_evidence
from b2p.runs import reproduce, run_simulation
from synth_store import build_sample, write_illustrative_assumptions

from conftest import AWAITS_RERECORD

SCENARIOS = ["fees-benchmark"]
DRAWS = 32
SECTIONS = {
    "run_id",
    "label",
    "evidence_version",
    "priors",
    "backtest",
    "proxy_accuracy",
    "compiler_accuracy",
    "compiler_accuracy_note",
    "limitations",
    "studies",
}
# Synthetic Census permits (year, county FIPS, structure, units): Alachua (12001) has
# 2015 (total 100) and 2016 (total 300), mean 200 a year; 12003 has no row.
PERMITS = [
    (2015, "12001", "1-unit", 60),
    (2015, "12001", "5+ units", 40),
    (2016, "12001", "1-unit", 100),
    (2016, "12001", "5+ units", 200),
]


@pytest.fixture(scope="module")
def data(tmp_path_factory: pytest.TempPathFactory) -> Path:
    folder = build_sample(tmp_path_factory.mktemp("calibrate") / "data")
    con = duckdb.connect(str(folder / "b2p.duckdb"))
    try:
        con.execute(
            "CREATE TABLE permits (year SMALLINT, county_fips VARCHAR, "
            "county_name VARCHAR, structure VARCHAR, units BIGINT)"
        )
        con.executemany(
            "INSERT INTO permits VALUES (?, ?, 'Synthetic', ?, ?)",
            [list(r) for r in PERMITS],
        )
    finally:
        con.close()
    return folder


@pytest.fixture(scope="module")
def assumptions(data: Path) -> Path:
    return write_illustrative_assumptions(data / "illustrative.yaml")


def simulate(
    out: Path,
    data: Path,
    assumptions: Path,
    counties: list[int],
    metric: str = "permits_authorized",
) -> Path:
    return run_simulation(
        counties,
        SCENARIOS,
        out,
        draws=DRAWS,
        seed=7,
        metric=metric,
        data=data,
        assumptions=assumptions,
    )


@pytest.fixture(scope="module")
def run(
    data: Path, assumptions: Path, tmp_path_factory: pytest.TempPathFactory
) -> Path:
    return simulate(tmp_path_factory.mktemp("runs"), data, assumptions, [11])


@pytest.fixture(scope="module")
def two_county_run(
    data: Path, assumptions: Path, tmp_path_factory: pytest.TempPathFactory
) -> Path:
    return simulate(tmp_path_factory.mktemp("runs2"), data, assumptions, [11, 12])


@pytest.fixture(scope="module")
def result(run: Path, data: Path) -> dict[str, Any]:
    path = calibrate(run, data)
    loaded: dict[str, Any] = json.loads(path.read_text(encoding="utf-8"))
    return loaded


def copy_run(run: Path, tmp_path: Path) -> Path:
    target = tmp_path / run.name
    shutil.copytree(run, target)
    return target


@AWAITS_RERECORD
def test_calibrate_writes_the_four_sections_and_the_compiler_accuracy(
    run: Path, result: dict[str, Any]
) -> None:
    assert (run / "calibration.json").is_file()
    assert set(result) == SECTIONS
    assert result["run_id"] == run.name
    assert result["evidence_version"] == load_evidence().version
    assert result["compiler_accuracy"] is not None
    for section in ("priors", "backtest", "proxy_accuracy", "limitations"):
        assert result[section], section


@AWAITS_RERECORD
def test_the_calibration_compiler_accuracy_equals_the_evaluation_output(
    result: dict[str, Any],
) -> None:
    assert result["compiler_accuracy"] == json.loads(ARTIFACT.read_bytes())
    note = result["compiler_accuracy_note"]
    assert note.startswith("fake provider replaying")
    assert "extract-v2" in note
    assert "UF NaviGator gemma-4-31b-it" in note
    assert "hashes match" in note


def calibrate_with(
    run: Path, data: Path, tmp_path: Path, artifact: Path, fixtures: Path = FIXTURES
) -> dict[str, Any]:
    target = copy_run(run, tmp_path)
    path = calibrate(target, data, compiler_eval=artifact, fixtures=fixtures)
    loaded: dict[str, Any] = json.loads(path.read_text(encoding="utf-8"))
    return loaded


def test_a_stale_compiler_evaluation_leaves_compiler_accuracy_null_with_the_reason(
    run: Path, data: Path, tmp_path: Path
) -> None:
    fixtures = tmp_path / "compiler"
    shutil.copytree(FIXTURES, fixtures)
    gold = fixtures / "gold" / "synthetic-adu.gold.yaml"
    gold.write_text(gold.read_text(encoding="utf-8") + "\n", encoding="utf-8")
    got = calibrate_with(run, data, tmp_path, ARTIFACT, fixtures)
    assert got["compiler_accuracy"] is None
    assert "stale" in got["compiler_accuracy_note"]
    assert "gold" in got["compiler_accuracy_note"]
    assert "make compiler-eval" in got["compiler_accuracy_note"]


@AWAITS_RERECORD
def test_an_evaluation_from_another_prompt_version_is_stale(
    run: Path, data: Path, tmp_path: Path
) -> None:
    body = json.loads(ARTIFACT.read_bytes())
    body["prompt_version"] = "extract-v0"
    other = tmp_path / "compiler-accuracy.json"
    other.write_text(json.dumps(body), encoding="utf-8")
    got = calibrate_with(run, data, tmp_path, other)
    assert got["compiler_accuracy"] is None
    assert "prompt" in got["compiler_accuracy_note"]


def test_a_missing_compiler_evaluation_leaves_compiler_accuracy_null_with_the_reason(
    run: Path, data: Path, tmp_path: Path
) -> None:
    got = calibrate_with(run, data, tmp_path, tmp_path / "none.json")
    assert got["compiler_accuracy"] is None
    assert "no compiler evaluation" in got["compiler_accuracy_note"]


def test_an_unreadable_compiler_evaluation_leaves_compiler_accuracy_null(
    run: Path, data: Path, tmp_path: Path
) -> None:
    broken = tmp_path / "compiler-accuracy.json"
    broken.write_text("{not json", encoding="utf-8")
    got = calibrate_with(run, data, tmp_path, broken)
    assert got["compiler_accuracy"] is None
    assert "cannot read" in got["compiler_accuracy_note"]


def test_missing_compiler_fixtures_leave_compiler_accuracy_null_with_the_reason(
    run: Path, data: Path, tmp_path: Path
) -> None:
    got = calibrate_with(run, data, tmp_path, ARTIFACT, tmp_path / "no-fixtures")
    assert got["compiler_accuracy"] is None
    assert "fixtures" in got["compiler_accuracy_note"]


def test_numbers_are_labeled_sample_when_the_run_is_not_statewide(
    result: dict[str, Any],
) -> None:
    assert result["label"] == "Alachua sample"
    assert result["backtest"]["label"] == "Alachua sample"
    assert result["proxy_accuracy"]["label"] == "Alachua sample"
    assert run_label([11]) == "Alachua sample"
    assert run_label([11, 12]) == "sample (2 counties)"
    assert run_label(list(range(11, 78))) == "statewide"


def test_priors_section_lists_studies_behind_each_prior(
    result: dict[str, Any],
) -> None:
    assert [p["key"] for p in result["priors"]] == list(TAKE_UP_KEYS)
    listed = {s["id"] for s in result["studies"]}
    for prior in result["priors"]:
        assert prior["studies"], prior["key"]
        assert {s["id"] for s in prior["studies"]} <= listed
    lib = load_evidence()
    assert listed == {s.id for s in lib.studies}
    assert all(set(s) == {"id", "title", "tag", "url"} for s in result["studies"])


def test_limitations_come_from_the_library_and_name_what_they_affect(
    result: dict[str, Any],
) -> None:
    lib = load_evidence()
    assert [x["id"] for x in result["limitations"]] == [x.id for x in lib.limitations]
    assert all(x["text"] and x["affects"] for x in result["limitations"])


def test_backtest_section_compares_today_with_the_observed_permits(
    result: dict[str, Any],
) -> None:
    back = result["backtest"]
    assert back["years"] == [2015, 2025]
    assert back["scenario"] == SCENARIOS[0]
    (county,) = back["counties"]
    assert county["county_fips"] == "12001"
    assert county["observed_annual_mean"] == pytest.approx(200.0)
    assert county["years_observed"] == 2


def test_backtest_gives_a_reason_for_a_county_without_observed_permits(
    two_county_run: Path, data: Path
) -> None:
    got = json.loads(calibrate(two_county_run, data).read_text(encoding="utf-8"))
    row = next(c for c in got["backtest"]["counties"] if c["county_fips"] == "12003")
    assert row["error"] is None and row["pct_error"] is None
    assert row["reason"] in ("no estimate", "no observed permits")
    assert got["label"] == "sample (2 counties)"


def test_backtest_of_a_stock_run_names_its_metric_and_compares_nothing(
    data: Path, assumptions: Path, tmp_path: Path, result: dict[str, Any]
) -> None:
    run = simulate(tmp_path, data, assumptions, [11], metric="stock")
    got = json.loads(calibrate(run, data).read_text(encoding="utf-8"))
    back = got["backtest"]
    assert back["metric"] == "stock"
    (county,) = back["counties"]
    assert county["error"] is None and county["pct_error"] is None
    assert county["reason"] == (
        "run metric is stock; the backtest needs permits_authorized"
    )
    assert back["state"]["counties_compared"] == 0
    assert result["backtest"]["metric"] == "permits_authorized"
    assert result["backtest"]["counties"][0]["pct_error"] is not None


def test_proxy_accuracy_reports_a_county_without_verified_zoning_with_a_reason(
    two_county_run: Path, data: Path
) -> None:
    got = json.loads(calibrate(two_county_run, data).read_text(encoding="utf-8"))
    rows = {r["co_no"]: r for r in got["proxy_accuracy"]["counties"]}
    assert rows[12] == {"co_no": 12, "reason": "no verified zoning"}
    assert rows[11]["compared"] > 0 and 0 <= rows[11]["share"] <= 1


def test_calibrate_refuses_a_folder_without_manifest(
    tmp_path: Path, data: Path
) -> None:
    with pytest.raises(CalibrateError, match="manifest.json"):
        calibrate(tmp_path, data)
    assert list(tmp_path.iterdir()) == []


def test_calibrate_refuses_a_symlinked_run_folder(
    run: Path, data: Path, tmp_path: Path
) -> None:
    target = copy_run(run, tmp_path / "real")
    (target / "calibration.json").unlink(missing_ok=True)
    link = tmp_path / "link"
    link.symlink_to(target, target_is_directory=True)
    with pytest.raises(CalibrateError, match="symbolic link"):
        calibrate(link, data)
    assert not (target / "calibration.json").exists()


def test_calibrate_refuses_a_run_missing_counties_json_and_writes_nothing(
    run: Path, data: Path, tmp_path: Path
) -> None:
    target = copy_run(run, tmp_path)
    (target / "calibration.json").unlink(missing_ok=True)
    (target / "counties.json").unlink()
    before = sorted(p.name for p in target.iterdir())
    with pytest.raises(CalibrateError, match="counties.json"):
        calibrate(target, data)
    assert sorted(p.name for p in target.iterdir()) == before


def test_calibrate_refuses_counties_json_changed_since_the_run(
    run: Path, data: Path, tmp_path: Path
) -> None:
    target = copy_run(run, tmp_path)
    (target / "calibration.json").unlink(missing_ok=True)
    rows = json.loads((target / "counties.json").read_text(encoding="utf-8"))
    (target / "counties.json").write_text(json.dumps(rows[:0]), encoding="utf-8")
    with pytest.raises(CalibrateError, match="counties.json changed"):
        calibrate(target, data)
    assert not (target / "calibration.json").exists()


def test_calibrate_refuses_when_the_assumption_set_changed_since_the_run(
    run: Path, data: Path, assumptions: Path, tmp_path: Path
) -> None:
    saved = assumptions.read_bytes()
    try:
        write_illustrative_assumptions(assumptions, {"hard_cost_per_sqft": 101})
        with pytest.raises(CalibrateError, match="assumption set"):
            calibrate(copy_run(run, tmp_path), data)
    finally:
        assumptions.write_bytes(saved)


def test_reproduce_still_matches_after_calibrate(
    run: Path, data: Path, result: dict[str, Any]
) -> None:
    assert (run / "calibration.json").is_file()
    report = reproduce(run, data)
    assert report.matches, report.mismatched
    assert "calibration.json" not in report.compared


def test_calibrate_twice_gives_identical_bytes(
    run: Path, data: Path, result: dict[str, Any]
) -> None:
    first = (run / "calibration.json").read_bytes()
    assert calibrate(run, data).read_bytes() == first
    assert not [p for p in run.iterdir() if p.name.startswith(".calibration")]


def test_cli_calibrate_prints_the_path_and_exits_0(
    run: Path, data: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert main(["calibrate", "--run", str(run), "--data", str(data)]) == 0
    out = capsys.readouterr().out
    assert str(run / "calibration.json") in out


def test_cli_calibrate_on_a_bad_folder_exits_1_without_traceback(
    tmp_path: Path, data: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    code = main(["calibrate", "--run", str(tmp_path / "nope"), "--data", str(data)])
    assert code == 1
    err = capsys.readouterr().err
    assert err.startswith("b2p calibrate: ")
    assert "Traceback" not in err
    assert not (tmp_path / "nope").exists()
