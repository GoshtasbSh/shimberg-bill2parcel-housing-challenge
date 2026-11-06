"""This module runs the bench protocol: per case one cold run discarded, then N warm.

Session V02 made it. It builds the JSON record (machine, versions, git, per-stage
medians and spreads) and checks a record against the baseline, re-measuring any
flagged case once before calling a regression confirmed. Session V02b added the load
readings (start and end) to the record.
"""

import shutil
import sys
import tempfile
import time
import traceback
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from bench.gate import NOISE_FLOOR, SCHEMA_VERSION, compare
from bench.machine import git_state, load_avg, load_dict, machine_info, versions
from bench.stats import summarize

REPO = Path(__file__).resolve().parents[1]
# Paths replaced in stored error text, longest first: the repo (resolved and as given),
# then the home folder, so a record never carries a user name or folder layout.
_SCRUB = sorted(
    {(str(REPO), "<repo>"), (str(REPO.resolve()), "<repo>"), (str(Path.home()), "~")},
    key=lambda pair: -len(pair[0]),
)


def scrub(text: str) -> str:
    """Return text with the repo path replaced by <repo> and the home path by ~."""
    for old, new in _SCRUB:
        if old and old != "/":
            text = text.replace(old, new)
    return text


@dataclass
class Sample:
    """One run of a case: seconds per stage, plus optional printed metrics."""

    stages: dict[str, float]
    metrics: dict[str, float] = field(default_factory=dict)


class Case:
    """A named bench case. Subclasses override run and, when needed, the other hooks."""

    name = "case"
    needs: tuple[str, ...] = ()  # cases that must run first (selected with this one)

    def skip_reason(self) -> str | None:
        """Return a SKIPPED message when the case cannot run here, else None."""
        return None

    def setup(self, work: Path) -> None:
        """Prepare untimed inputs in the case's scratch folder."""

    def run(self, work: Path) -> Sample:
        """Run the case once and return its timings."""
        raise NotImplementedError

    def teardown(self, work: Path) -> None:
        """Release anything setup made outside work (work itself is removed)."""


def _measure_one(case: Case, warm: int, root: Path) -> dict[str, Any]:
    """Run one case: cold run discarded, warm runs summarized per stage and metric."""
    reason = case.skip_reason()
    if reason is not None:
        return {"status": "skipped", "reason": reason}
    work = Path(tempfile.mkdtemp(prefix=f"{case.name}-", dir=root))
    start = time.perf_counter()
    try:
        case.setup(work)
        case.run(work)  # cold run, discarded
        samples = [case.run(work) for _ in range(warm)]
    except Exception as exc:  # a broken case is reported, the others still run
        tail = traceback.format_exc(limit=3)
        print(f"bench: case {case.name} failed: {exc}", file=sys.stderr)
        return {"status": "error", "reason": scrub(f"{exc}\n{tail}")[-2000:]}
    finally:
        case.teardown(work)
    stages = {
        st: summarize([s.stages[st] for s in samples])
        for st in samples[0].stages
        if all(st in s.stages for s in samples)
    }
    metrics = {
        m: summarize([s.metrics[m] for s in samples])
        for m in samples[0].metrics
        if all(m in s.metrics for s in samples)
    }
    return {
        "status": "ok",
        "stages": stages,
        "metrics": metrics,
        "case_wall_s": time.perf_counter() - start,
    }


def measure(cases: list[Case], warm: int, root: Path | None = None) -> dict[str, Any]:
    """Measure every case in order and return the cases section of a record.

    Scratch folders live under one temporary folder (or root), removed at the end; cases
    may share state (the reproduce case reuses the simulate case's last run).
    """
    own = root is None
    base = Path(tempfile.mkdtemp(prefix="b2p-bench-")) if root is None else root
    try:
        return {c.name: _measure_one(c, warm, base) for c in cases}
    finally:
        if own:
            shutil.rmtree(base, ignore_errors=True)


def build_record(
    cases: dict[str, Any],
    session: str,
    warm: int,
    load_start: tuple[float, float, float] | None = None,
) -> dict[str, Any]:
    """Wrap a cases section with schema, session, git, date, machine and versions.

    load_start is the load average read before measuring (read now when None); the end
    reading is taken now. Both are stored as record["load"] (1, 5, 15 minute values).
    """
    return {
        "schema_version": SCHEMA_VERSION,
        "session": session,
        **git_state(),
        "date_utc": datetime.now(UTC).isoformat(timespec="seconds"),
        "machine": machine_info(),
        "versions": versions(),
        "runs": {"cold_discarded": 1, "warm": warm},
        "noise_floor": NOISE_FLOOR,
        "load": {
            "start": load_dict(load_start or load_avg()),
            "end": load_dict(load_avg()),
        },
        "cases": cases,
    }


def check(
    cases: list[Case],
    record: dict[str, Any],
    baseline: dict[str, Any],
    warm: int,
    root: Path | None = None,
    only: set[str] | None = None,
) -> tuple[dict[str, Any], int]:
    """Compare with baseline; re-measure flagged cases once; return report, exit code.

    only limits the judged baseline cases (an explicit --cases subset); None judges
    every baseline case. Exit codes, first match wins: 2 baseline from another machine,
    1 confirmed regression, 5 a judged case errored (first run or confirm run), 6 a
    baseline case or stage was not measured (skipped, absent, no finite median), else 0.
    The confirm measurement is stored in record["confirm"].
    """
    report = compare(baseline, record, only=only)
    report["flagged"] = [f"{r['case']}/{r['stage']}" for r in report["regressions"]]
    report["confirmed"] = []
    if report["machine_mismatch"]:
        return report, 2
    if not report["regressions"]:
        return report, _incomplete_code(report)
    names = sorted({r["case"] for r in report["regressions"]})
    print(f"bench: flagged {', '.join(report['flagged'])}; re-measuring to confirm")
    again = measure([c for c in cases if c.name in names], warm, root)
    record["confirm"] = again
    second = compare(baseline, {**record, "cases": again}, only=set(names))
    report["confirm_rows"] = second["rows"]
    flagged = set(report["flagged"])
    report["confirmed"] = [
        f"{r['case']}/{r['stage']}"
        for r in second["regressions"]
        if f"{r['case']}/{r['stage']}" in flagged
    ]
    if report["confirmed"]:
        return report, 1
    # A flagged stage the confirm run could not measure is never cleared.
    for item in second["incomplete"]:
        key = f"{item['case']}/{item['stage']}"
        if item["stage"] == "*" or key in flagged:
            report["incomplete"].append({**item, "confirm": True})
    return report, _incomplete_code(report)


def _incomplete_code(report: dict[str, Any]) -> int:
    """Return 5 when a judged case errored, 6 when one was not measured, else 0."""
    items = report["incomplete"]
    if any(i["status"] == "error" for i in items):
        return 5
    return 6 if items else 0
