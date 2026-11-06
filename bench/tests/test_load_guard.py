"""These tests pin the V02b load guard and the baseline-only spread rule of the gate.

Session V02b made them. Load is injected by replacing cli.load_avg, so no test depends
on the real machine load. Fake cases report planned durations, so verdicts are exact.
"""

import json
from pathlib import Path
from typing import Any

import pytest

from bench import cli
from bench.gate import is_regression, record_problem, threshold
from bench.machine import load_avg
from bench.runner import Case, Sample, build_record, check, measure

B = 0.05
CAP = 4.0


class Plan(Case):
    """A fake case whose one stage reports the next listed duration each run."""

    def __init__(self, name: str, durations: list[float]) -> None:
        self.name = name
        self.durations = durations
        self.calls = 0

    def run(self, work: Path) -> Sample:
        d = self.durations[min(self.calls, len(self.durations) - 1)]
        self.calls += 1
        return Sample({"s": d})


def fake_load(monkeypatch: pytest.MonkeyPatch, *ones: float) -> list[int]:
    """Make cli.load_avg return the listed 1-minute loads in turn (last repeats)."""
    calls = [0]

    def _load() -> tuple[float, float, float] | None:
        v = ones[min(calls[0], len(ones) - 1)]
        calls[0] += 1
        return (v, v, v)

    monkeypatch.setattr(cli, "load_avg", _load)
    return calls


@pytest.fixture
def env(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    monkeypatch.setenv("B2P_BENCH_LOCK", str(tmp_path / "b.lock"))
    monkeypatch.delenv("B2P_BENCH_MAX_LOAD", raising=False)
    return tmp_path


def base_file(tmp: Path) -> str:
    rec = build_record(measure([Plan("fake", [B])], 5), "TEST", 5)
    path = tmp / "base.json"
    path.write_text(json.dumps(rec), "utf-8")
    return str(path)


def run_cli(
    tmp: Path, monkeypatch: pytest.MonkeyPatch, cases: list[Case], *extra: str
) -> int:
    monkeypatch.setattr(cli, "default_cases", lambda: cases)
    return cli.main(["run", "--warm", "5", "--results-dir", str(tmp / "res"), *extra])


def results(tmp: Path) -> list[dict[str, Any]]:
    return [json.loads(p.read_text("utf-8")) for p in (tmp / "res").glob("*.json")]


# Load guard: run.


def test_load_just_below_cap_is_judged(
    env: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    base = base_file(env)
    fake_load(monkeypatch, 3.99)
    assert run_cli(env, monkeypatch, [Plan("fake", [B])], "--baseline", base) == 0


def test_load_just_above_cap_exit_7_before_running(
    env: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    base = base_file(env)
    fake_load(monkeypatch, 4.01)
    case = Plan("fake", [B])
    assert run_cli(env, monkeypatch, [case], "--baseline", base) == 7
    assert case.calls == 0  # refused early, nothing measured
    err = capsys.readouterr().err
    assert "load 4.01 above cap 4.0: not judged" in err
    assert not (env / "b.lock").exists()  # lock released


def test_load_at_cap_is_judged(env: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    base = base_file(env)
    fake_load(monkeypatch, 4.0)
    assert run_cli(env, monkeypatch, [Plan("fake", [B])], "--baseline", base) == 0


def test_load_rise_during_run_exit_7_not_1(
    env: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    base = base_file(env)
    fake_load(monkeypatch, 1.0, 9.31)  # quiet at start, busy when the run ends
    code = run_cli(env, monkeypatch, [Plan("fake", [B * 1.5])], "--baseline", base)
    assert code == 7  # a real 50% slowdown, but the machine was loaded: no judgment
    assert "load 9.31 above cap 4.0: not judged" in capsys.readouterr().err
    recs = results(env)
    assert len(recs) == 1  # record written for information
    assert recs[0]["load"]["start"]["1m"] == 1.0
    assert recs[0]["load"]["end"]["1m"] == 9.31
    assert "gate" not in recs[0]
    assert not (env / "b.lock").exists()


def test_load_rise_during_confirm_run_exit_7_not_1(
    env: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    base = base_file(env)
    fake_load(monkeypatch, 1.0, 1.0, 12.0)  # start, after first pass, after confirm
    code = run_cli(env, monkeypatch, [Plan("fake", [B * 1.5])], "--baseline", base)
    assert code == 7


def test_confirmed_regression_still_exit_1_under_cap(
    env: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    base = base_file(env)
    fake_load(monkeypatch, 2.5)
    assert run_cli(env, monkeypatch, [Plan("fake", [B * 1.5])], "--baseline", base) == 1


def test_record_has_load_start_end_and_cap(
    env: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    base = base_file(env)
    fake_load(monkeypatch, 2.0, 2.5, 3.0)
    assert run_cli(env, monkeypatch, [Plan("fake", [B])], "--baseline", base) == 0
    load = results(env)[0]["load"]
    assert load["start"] == {"1m": 2.0, "5m": 2.0, "15m": 2.0}
    assert load["end"] == {"1m": 3.0, "5m": 3.0, "15m": 3.0}
    assert load["cap"] == 4.0
    assert load["cap_label"] == "estimate"


# Load guard: baseline.


def test_baseline_refused_above_cap(
    env: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    out = env / "baseline.json"
    monkeypatch.setattr(cli, "default_cases", lambda: [Plan("fake", [B])])
    fake_load(monkeypatch, 7.5)
    argv = ["baseline", "--warm", "2", "--session", "T", "--out", str(out)]
    assert cli.main(argv) == 7
    assert "load 7.50 above cap 4.0: not judged" in capsys.readouterr().err
    assert not out.exists()
    assert not (env / "b.lock").exists()


def test_baseline_refused_when_load_rises_during_run(
    env: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    out = env / "baseline.json"
    monkeypatch.setattr(cli, "default_cases", lambda: [Plan("fake", [B])])
    fake_load(monkeypatch, 1.0, 8.0)
    argv = ["baseline", "--warm", "2", "--session", "T", "--out", str(out)]
    assert cli.main(argv) == 7
    assert not out.exists()


def test_baseline_written_under_cap_has_load_and_python(
    env: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    out = env / "baseline.json"
    monkeypatch.setattr(cli, "default_cases", lambda: [Plan("fake", [B])])
    fake_load(monkeypatch, 2.88, 3.44)
    argv = ["baseline", "--warm", "2", "--session", "T", "--out", str(out)]
    assert cli.main(argv) == 0
    rec = json.loads(out.read_text("utf-8"))
    assert rec["load"]["start"]["1m"] == 2.88
    assert rec["load"]["end"]["1m"] == 3.44
    assert rec["versions"]["python"]
    assert rec["machine"]["machine_id"]
    assert record_problem(rec) is None


# Cap override.


def test_flag_overrides_cap(env: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    base = base_file(env)
    fake_load(monkeypatch, 6.0)
    cases: list[Case] = [Plan("fake", [B])]
    assert run_cli(env, monkeypatch, cases, "--baseline", base) == 7
    assert run_cli(env, monkeypatch, cases, "--baseline", base, "--max-load", "8") == 0


def test_env_overrides_cap(env: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    base = base_file(env)
    fake_load(monkeypatch, 6.0)
    monkeypatch.setenv("B2P_BENCH_MAX_LOAD", "8")
    assert run_cli(env, monkeypatch, [Plan("fake", [B])], "--baseline", base) == 0


def test_flag_wins_over_env(env: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    base = base_file(env)
    fake_load(monkeypatch, 6.0)
    monkeypatch.setenv("B2P_BENCH_MAX_LOAD", "8")
    code = run_cli(
        env, monkeypatch, [Plan("fake", [B])], "--baseline", base, "--max-load", "5"
    )
    assert code == 7


@pytest.mark.parametrize("bad", ["abc", "nan", "inf", "0", "-1", ""])
def test_bad_cap_flag_exit_64(
    env: Path, monkeypatch: pytest.MonkeyPatch, bad: str
) -> None:
    base = base_file(env)
    fake_load(monkeypatch, 1.0)
    cases: list[Case] = [Plan("fake", [B])]
    code = run_cli(env, monkeypatch, cases, "--baseline", base, "--max-load", bad)
    assert code == 64
    assert not (env / "b.lock").exists()


def test_bad_cap_env_exit_64(
    env: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    base = base_file(env)
    fake_load(monkeypatch, 1.0)
    monkeypatch.setenv("B2P_BENCH_MAX_LOAD", "fast")
    assert run_cli(env, monkeypatch, [Plan("fake", [B])], "--baseline", base) == 64
    assert "B2P_BENCH_MAX_LOAD" in capsys.readouterr().err


def test_load_avg_reads_three_numbers() -> None:
    got = load_avg()
    assert got is None or (len(got) == 3 and all(x >= 0 for x in got))


def test_old_baseline_without_load_still_loads() -> None:
    path = Path(cli.__file__).resolve().parent / "baseline.json"
    data = json.loads(path.read_text("utf-8"))
    assert record_problem(data) is None


# Spread rule: baseline spread only.


def test_threshold_uses_baseline_spread_only() -> None:
    assert threshold(0.0) == pytest.approx(0.10)
    assert threshold(0.049) == pytest.approx(0.10)
    assert threshold(0.06) == pytest.approx(0.12)
    assert threshold(0.30) == pytest.approx(0.25)


def stage(median: float, spread: float) -> dict[str, Any]:
    return {"median": median, "spread_rel": spread}


def test_is_regression_ignores_candidate_spread() -> None:
    assert is_regression(stage(1.0, 0.01), stage(1.2, 0.30))
    assert not is_regression(stage(1.0, 0.01), stage(1.09, 0.30))


def noisy(median: float) -> list[float]:
    """Cold run, then 5 warm runs: median as given, spread 30% (one slow sample)."""
    return [median] * 5 + [median * 1.3]


def test_planted_20_percent_caught_with_noisy_candidate() -> None:
    # Baseline spread 0 (limit 10%); candidate spread 30% (old max rule: limit 25%).
    base = build_record(measure([Plan("fake", [B])], 5), "TEST", 5)
    slow = Plan("fake", noisy(B * 1.2) * 2)
    cand = build_record(measure([slow], 5), "TEST", 5)
    assert cand["cases"]["fake"]["stages"]["s"]["spread_rel"] >= 0.25
    report, code = check([slow], cand, base, 5)
    assert code == 1
    assert report["confirmed"] == ["fake/s"]


def test_planted_20_percent_caught_exit_1_through_cli(
    env: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    base = base_file(env)
    fake_load(monkeypatch, 2.0)
    case = Plan("fake", noisy(B * 1.2) * 2)
    assert run_cli(env, monkeypatch, [case], "--baseline", base) == 1


def test_unchanged_run_same_medians_exit_0(
    env: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    base = base_file(env)
    fake_load(monkeypatch, 2.0)
    assert run_cli(env, monkeypatch, [Plan("fake", [B])], "--baseline", base) == 0


def test_red_first_pass_green_rerun_exit_0() -> None:
    base = build_record(measure([Plan("fake", [B])], 5), "TEST", 5)
    case = Plan("fake", [B * 1.5] * 6 + [B])  # cold + 5 warm slow, confirm normal
    cand = build_record(measure([case], 5), "TEST", 5)
    report, code = check([case], cand, base, 5)
    assert report["flagged"] == ["fake/s"]
    assert report["confirmed"] == []
    assert code == 0


def test_red_first_pass_green_rerun_exit_0_through_cli(
    env: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    base = base_file(env)
    fake_load(monkeypatch, 2.0)
    case = Plan("fake", [B * 1.5] * 6 + [B])
    assert run_cli(env, monkeypatch, [case], "--baseline", base) == 0
