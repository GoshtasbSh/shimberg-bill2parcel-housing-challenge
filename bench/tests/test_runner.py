"""These tests run the bench protocol on fake cases with planned stage times.

Session V02 made them: cold run discarded, warm runs summarized, a planted 50% slowdown
confirmed as a regression, 3% noise and a one-off transient passed, the record fields.
Plants sit well clear of the gate limits (10% floor, 25% cap, D-1.35) so a busy machine
cannot flip a result: one preempted sample can push spread past 12.5%, which raises the
allowed slowdown to the 25% cap, so a slowdown plant must be well above 1.25x.
The fakes report their planned duration instead of timing a busy wait: a wall-clock wait
overshoots by a scheduler quantum when preempted, which inflated baselines and flipped
verdicts on a loaded machine (8 of 30 runs). The gate is under test here, not the clock.
"""

import getpass
import json
import socket
from pathlib import Path
from typing import Any

from bench.runner import Case, Sample, build_record, check, measure


class SleepCase(Case):
    """A fake case whose one stage reports the next listed duration each run."""

    def __init__(self, name: str, durations: list[float]) -> None:
        self.name = name
        self.durations = durations
        self.calls = 0

    def run(self, work: Path) -> Sample:
        d = self.durations[min(self.calls, len(self.durations) - 1)]
        self.calls += 1
        return Sample({"sleep": d}, {"calls": float(self.calls)})


class SkipCase(Case):
    name = "skipped"

    def skip_reason(self) -> str | None:
        return "SKIPPED: no data store"


class BrokenCase(Case):
    name = "broken"

    def run(self, work: Path) -> Sample:
        raise RuntimeError("script exited 1")


BASE = 0.05
PLANT = 1.5  # 20 points above the 25% cap: flagged for any spread
NOISE = 1.03  # 7 points under the 10% floor


def baseline(warm: int = 5) -> dict[str, Any]:
    return build_record(measure([SleepCase("fake", [BASE])], warm), "TEST", warm)


def test_cold_run_discarded_and_warm_summarized() -> None:
    case = SleepCase("fake", [0.2, BASE])
    cases = measure([case], 5)
    assert case.calls == 6
    s = cases["fake"]["stages"]["sleep"]
    assert len(s["samples"]) == 5
    assert s["max"] < 0.15  # the 0.2 s cold run is not among the samples
    assert cases["fake"]["metrics"]["calls"]["median"] == 4.0


def test_skip_and_error_status() -> None:
    cases = measure([SkipCase(), BrokenCase()], 2)
    assert cases["skipped"] == {"status": "skipped", "reason": "SKIPPED: no data store"}
    assert cases["broken"]["status"] == "error"
    assert "script exited 1" in cases["broken"]["reason"]


def test_planted_slowdown_confirmed_exit_1() -> None:
    base = baseline()
    slow = [SleepCase("fake", [BASE * PLANT])]
    cand = build_record(measure(slow, 5), "TEST", 5)
    report, code = check(slow, cand, base, 5)
    assert code == 1
    assert report["confirmed"] == ["fake/sleep"]


def test_plant_confirmed_when_spread_hits_cap() -> None:
    # One slow warm sample gives spread 30%: the allowed slowdown is the 25% cap.
    base = build_record(
        measure([SleepCase("fake", [BASE] * 5 + [BASE * 1.3])], 5), "TEST", 5
    )
    assert base["cases"]["fake"]["stages"]["sleep"]["spread_rel"] >= 0.25
    slow = [SleepCase("fake", [BASE * PLANT])]
    cand = build_record(measure(slow, 5), "TEST", 5)
    report, code = check(slow, cand, base, 5)
    assert code == 1
    assert report["confirmed"] == ["fake/sleep"]


def test_small_noise_exit_0() -> None:
    base = baseline()
    cases = [SleepCase("fake", [BASE * NOISE])]
    cand = build_record(measure(cases, 5), "TEST", 5)
    _, code = check(cases, cand, base, 5)
    assert code == 0


def test_confirm_run_clears_transient() -> None:
    base = baseline()
    # Six slow calls (cold + 5 warm) then normal: the confirm run sees no slowdown.
    case = SleepCase("fake", [BASE * PLANT] * 6 + [BASE])
    cand = build_record(measure([case], 5), "TEST", 5)
    report, code = check([case], cand, base, 5)
    assert report["flagged"] == ["fake/sleep"]
    assert report["confirmed"] == []
    assert code == 0


def test_machine_mismatch_exit_2() -> None:
    base = baseline(2)
    base["machine"]["machine_id"] = "someone-else"
    cases = [SleepCase("fake", [BASE])]
    cand = build_record(measure(cases, 2), "TEST", 2)
    _, code = check(cases, cand, base, 2)
    assert code == 2


def test_record_schema_and_no_identity() -> None:
    rec = baseline(2)
    for key in ("schema_version", "session", "parent_sha", "dirty", "date_utc"):
        assert key in rec
    assert rec["runs"] == {"cold_discarded": 1, "warm": 2}
    for key in (
        "chip",
        "cores_perf",
        "cores_eff",
        "mem_bytes",
        "os",
        "arch",
        "machine_id",
    ):
        assert key in rec["machine"]
    for key in ("python", "numpy", "pyarrow", "duckdb"):
        assert key in rec["versions"]
    assert rec["noise_floor"]["label"] == "estimate"
    text = json.dumps(rec)
    assert socket.gethostname() not in text
    assert getpass.getuser() not in text
