"""These tests pin the V02 review-round fixes: the gate never passes silently on a
baseline case or stage it did not measure, bad records are usage errors, a crashed
confirm run is never a pass, a baseline is never written from a broken run, and stored
error text carries no home or repo path.

Session V02 (review round) made them.
"""

import json
import math
from pathlib import Path
from typing import Any

import pytest

from bench import cli
from bench.gate import compare
from bench.lock import BenchLock, StaleLock
from bench.runner import Case, Sample, build_record, check, measure

REPO = Path(__file__).resolve().parents[2]


class Busy(Case):
    """A fake case whose one stage reports the next listed duration; None crashes.

    The planned duration is reported, not a timed busy wait, so a loaded machine cannot
    inflate a sample and flip a verdict (see test_runner.py).
    """

    def __init__(self, name: str, durations: list[float | None]) -> None:
        self.name = name
        self.durations = durations
        self.calls = 0

    def run(self, work: Path) -> Sample:
        d = self.durations[min(self.calls, len(self.durations) - 1)]
        self.calls += 1
        if d is None:
            raise RuntimeError(f"crashed in {REPO}/engine and {Path.home()}/x")
        return Sample({"s": d})


class Skip(Case):
    def __init__(self, name: str) -> None:
        self.name = name

    def skip_reason(self) -> str | None:
        return "SKIPPED: no data store: set B2P_DATA_DIR"


D = 0.03


def base_record(names: list[str]) -> dict[str, Any]:
    return build_record(measure([Busy(n, [D]) for n in names], 2), "TEST", 2)


def write(path: Path, rec: Any) -> str:
    path.write_text(rec if isinstance(rec, str) else json.dumps(rec), "utf-8")
    return str(path)


@pytest.fixture
def env(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    monkeypatch.setenv("B2P_BENCH_LOCK", str(tmp_path / "b.lock"))
    return tmp_path


def run_cli(
    tmp: Path, monkeypatch: pytest.MonkeyPatch, cases: list[Case], *extra: str
) -> int:
    monkeypatch.setattr(cli, "default_cases", lambda: cases)
    return cli.main(
        ["run", "--warm", "2", "--results-dir", str(tmp / "res"), *extra],
    )


# B1: a baseline case or stage the candidate did not measure fails the gate.


def test_run_skipped_baseline_case_exit_6(
    env: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    base = write(env / "base.json", base_record(["fast", "real"]))
    code = run_cli(
        env, monkeypatch, [Busy("fast", [D]), Skip("real")], "--baseline", base
    )
    out = capsys.readouterr()
    assert code == 6
    text = out.out + out.err
    assert "real" in text and "set B2P_DATA_DIR" in text
    assert not (env / "b.lock").exists()


def test_run_explicit_subset_does_not_judge_unselected(
    env: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    base = write(env / "base.json", base_record(["fast", "real"]))
    cases: list[Case] = [Busy("fast", [D]), Skip("real")]
    assert run_cli(env, monkeypatch, cases, "--cases", "fast", "--baseline", base) == 0


def test_run_explicit_subset_selected_skip_exit_6(
    env: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    base = write(env / "base.json", base_record(["fast", "real"]))
    cases: list[Case] = [Busy("fast", [D]), Skip("real")]
    code = run_cli(env, monkeypatch, cases, "--cases", "fast,real", "--baseline", base)
    assert code == 6


def test_run_errored_baseline_case_exit_5(
    env: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    base = write(env / "base.json", base_record(["fast", "real"]))
    cases: list[Case] = [Busy("fast", [D]), Busy("real", [None])]
    assert run_cli(env, monkeypatch, cases, "--baseline", base) == 5


def test_compare_error_status_exit_5(tmp_path: Path) -> None:
    rec = base_record(["fast"])
    cand = json.loads(json.dumps(rec))
    cand["cases"]["fast"] = {"status": "error", "reason": "boom"}
    a, b = write(tmp_path / "a.json", rec), write(tmp_path / "b.json", cand)
    assert cli.main(["compare", a, b]) == 5


def test_compare_skipped_or_missing_stage_exit_6(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    rec = base_record(["fast"])
    skip = json.loads(json.dumps(rec))
    skip["cases"]["fast"] = {"status": "skipped", "reason": "SKIPPED: no data store"}
    nostage = json.loads(json.dumps(rec))
    nostage["cases"]["fast"]["stages"]["t"] = nostage["cases"]["fast"]["stages"]["s"]
    a = write(tmp_path / "a.json", nostage)
    assert cli.main(["compare", a, write(tmp_path / "b.json", skip)]) == 6
    assert "no data store" in capsys.readouterr().out
    assert cli.main(["compare", a, write(tmp_path / "c.json", rec)]) == 6


def test_compare_nan_candidate_median_not_a_pass() -> None:
    rec = base_record(["fast"])
    cand = json.loads(json.dumps(rec))
    cand["cases"]["fast"]["stages"]["s"]["median"] = math.nan
    report = compare(rec, cand)
    assert "fast/s" in report["missing"]


# B2: a bad baseline or record file is bad input (64), never a regression (1).


@pytest.mark.parametrize(
    "content",
    [
        "{bad",
        {"machine": {}, "cases": {}},
        {"schema_version": 1, "machine": {}, "cases": {}},
        {"schema_version": 1, "machine": {"machine_id": "m"}, "cases": []},
        {
            "schema_version": 1,
            "machine": {"machine_id": "m"},
            "cases": {"x": {"status": "ok", "stages": {"s": {"median": "NaN"}}}},
        },
        {
            "schema_version": 1,
            "machine": {"machine_id": "m"},
            "cases": {
                "x": {"status": "ok", "stages": {"s": {"median": 0, "spread_rel": 0}}}
            },
        },
    ],
)
def test_compare_bad_record_exit_64(
    tmp_path: Path, content: Any, capsys: pytest.CaptureFixture[str]
) -> None:
    good = write(tmp_path / "good.json", base_record(["fast"]))
    bad = write(tmp_path / "bad.json", content)
    assert cli.main(["compare", bad, good]) == 64
    assert cli.main(["compare", good, bad]) == 64
    assert "Traceback" not in capsys.readouterr().err


def test_compare_missing_file_exit_64(tmp_path: Path) -> None:
    good = write(tmp_path / "good.json", base_record(["fast"]))
    assert cli.main(["compare", good, str(tmp_path / "nope.json")]) == 64


def test_run_bad_baseline_exit_64(env: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    base = write(env / "base.json", "{bad")
    assert run_cli(env, monkeypatch, [Busy("fast", [D])], "--baseline", base) == 64
    assert not (env / "b.lock").exists()


def test_run_explicit_missing_baseline_exit_64(
    env: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    # An explicit --baseline that does not exist is a usage error, never a skipped gate.
    nope = str(env / "nope.json")
    assert run_cli(env, monkeypatch, [Busy("fast", [D])], "--baseline", nope) == 64
    assert "nope.json" in capsys.readouterr().err
    assert not (env / "b.lock").exists()
    assert not (env / "res").exists()  # nothing measured


def test_run_explicit_baseline_directory_exit_64(
    env: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    folder = env / "adir"
    folder.mkdir()
    code = run_cli(env, monkeypatch, [Busy("fast", [D])], "--baseline", str(folder))
    assert code == 64


def test_run_implicit_missing_baseline_skips_gate(
    env: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    # The default bench/baseline.json may be absent (new machine): gate skipped, exit 0.
    monkeypatch.setattr(cli, "BASELINE", env / "absent" / "baseline.json")
    assert run_cli(env, monkeypatch, [Busy("fast", [D])]) == 0
    assert "gate skipped" in capsys.readouterr().out


# B3: a crash during the confirm re-run is a case failure (5), never a pass.


def test_confirm_run_crash_exit_5() -> None:
    base = base_record(["fast"])
    case = Busy("fast", [D * 1.5] * 3 + [None])  # cold + 2 warm slow, then crashes
    cand = build_record(measure([case], 2), "TEST", 2)
    report, code = check([case], cand, base, 2)
    assert report["flagged"] == ["fast/s"]
    assert code == 5


# B4: no baseline from a broken run; no home or repo path in stored error text.


def test_baseline_not_written_when_case_errors(
    env: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    out = env / "baseline.json"
    monkeypatch.setattr(
        cli, "default_cases", lambda: [Busy("a", [D]), Busy("b", [None])]
    )
    code = cli.main(["baseline", "--warm", "2", "--session", "T", "--out", str(out)])
    assert code == 5
    assert not out.exists()


def test_baseline_not_written_when_case_skips(
    env: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    out = env / "baseline.json"
    monkeypatch.setattr(cli, "default_cases", lambda: [Busy("a", [D]), Skip("b")])
    code = cli.main(["baseline", "--warm", "2", "--session", "T", "--out", str(out)])
    assert code == 6
    assert not out.exists()


def test_error_reason_scrubbed_of_home_and_repo() -> None:
    reason = measure([Busy("b", [None])], 1)["b"]["reason"]
    assert str(Path.home()) not in reason
    assert str(REPO) not in reason
    assert "<repo>/engine" in reason and "~/x" in reason


# Small ones.


def test_lock_owner_pid_not_a_number_is_stale(tmp_path: Path) -> None:
    path = tmp_path / "b.lock"
    path.mkdir()
    (path / "owner").write_text(json.dumps({"session": "V9", "pid": "abc"}), "utf-8")
    with (
        pytest.raises(StaleLock, match="abc"),
        BenchLock(path, session="B", poll=0.05, timeout=1),
    ):
        pass
    assert path.exists()


def test_table_has_no_double_skipped_prefix(capsys: pytest.CaptureFixture[str]) -> None:
    cli.print_table({"real": {"status": "skipped", "reason": "SKIPPED: no data store"}})
    assert "SKIPPED: SKIPPED:" not in capsys.readouterr().out


def test_select_reproduce_pulls_in_its_simulate() -> None:
    names = [c.name for c in cli._select("sample_simulate,alachua_reproduce")]
    assert names.index("alachua_simulate_1024") < names.index("alachua_reproduce")
