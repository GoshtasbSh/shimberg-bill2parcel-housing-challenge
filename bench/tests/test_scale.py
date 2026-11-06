"""These tests cover the scale bench: the /usr/bin/time -l parser, the record rows, the
load guard, the baseline.json merge and the command line.

Session V02b made them. They use captured macOS output text and fake runs, never the
real engine, real data or a large store.
"""

import json
import math
from pathlib import Path
from typing import Any

import pytest

from bench import cli, scale
from bench.runner import Case, Sample

# Captured from /usr/bin/time -l on macOS 26 (units are bytes); the child's own stderr
# line comes first and must not confuse the parser.
SAMPLE_BIG = """\
b2p run simulate: warning: something on stderr
      271.43 real       612.70 user        38.91 sys
          3189768192  maximum resident set size
                   0  average shared memory size
                   0  average unshared data size
                   0  average unshared stack size
              998123  page reclaims
                  12  page faults
                   0  swaps
                   0  block input operations
                   0  block output operations
                   0  messages sent
                   0  messages received
                   0  signals received
                   4  voluntary context switches
              123456  involuntary context switches
       9876543210123  instructions retired
       1234567890123  cycles elapsed
          9021112064  peak memory footprint
"""
SAMPLE_SMALL = """\
        0.00 real         0.00 user         0.00 sys
             1163264  maximum resident set size
                 211  page reclaims
             9248215  instructions retired
              868568  peak memory footprint
"""


def test_parse_time_l_reads_both_memory_fields_in_bytes() -> None:
    t = scale.parse_time_l(SAMPLE_BIG)
    assert t.real_s == 271.43
    assert t.user_s == 612.70
    assert t.sys_s == 38.91
    assert t.max_rss_bytes == 3_189_768_192
    assert t.peak_footprint_bytes == 9_021_112_064  # footprint can exceed RSS a lot
    assert t.cpu_s == pytest.approx(651.61)
    assert t.cores_avg == pytest.approx(651.61 / 271.43)


def test_parse_time_l_small_sample_and_zero_wall() -> None:
    t = scale.parse_time_l(SAMPLE_SMALL)
    assert (t.max_rss_bytes, t.peak_footprint_bytes) == (1_163_264, 868_568)
    assert t.cores_avg == 0.0  # no divide by zero


@pytest.mark.parametrize(
    "text",
    [
        "",
        "no timing here",
        "  1.00 real  1.00 user  1.00 sys\n  5  maximum resident set size\n",
        "  1.00 real  1.00 user  1.00 sys\n  5  peak memory footprint\n",
        "  5  maximum resident set size\n  5  peak memory footprint\n",
    ],
)
def test_parse_time_l_refuses_incomplete_output(text: str) -> None:
    with pytest.raises(ValueError, match="time -l"):
        scale.parse_time_l(text)


def test_parse_sizes_and_scenarios() -> None:
    assert scale.parse_sizes("1,10,67") == [1, 10, 67]
    assert scale.parse_sizes(" 10, 1 ,10") == [1, 10]
    assert scale.parse_scenarios("1,5") == [1, 5]
    assert scale.parse_scenarios("5") == [5]
    for bad in ("0", "68", "x", "", "1,,2"):
        with pytest.raises(ValueError):
            scale.parse_sizes(bad)
    for bad in ("2", "0", "a", ""):
        with pytest.raises(ValueError):
            scale.parse_scenarios(bad)


def test_scenario_args_one_bill_and_default_set() -> None:
    assert scale.scenario_args(1) == ["--scenarios", "adu-benchmark"]
    assert scale.scenario_args(5) == []
    assert scale.scenario_count_default() == 5


def _sample(wall: float, rss: int = 100, foot: int = 300) -> scale.RunSample:
    return scale.RunSample(
        wall_s=wall,
        user_s=wall * 2,
        sys_s=wall * 0.5,
        cores_avg=2.5,
        max_rss_bytes=rss,
        peak_footprint_bytes=foot,
        stages={"deterministic and histograms": wall / 2, "process wall": wall},
    )


def fake_replica(tmp_path: Path, n: int) -> Any:
    from bench.scale_store import Replica

    return Replica(
        path=tmp_path / f"x{n}",
        key=f"x{n}-abc-b1",
        n=n,
        counties=list(range(11, 11 + n)),
        parcel_rows=n * 107_934,
        disk_bytes=n * 21_000_000,
        build_s=1.5,
        cache_hit=False,
    )


def test_row_schema_and_labels(tmp_path: Path) -> None:
    runs = iter([_sample(10.0)] + [_sample(w) for w in (8.0, 9.0, 8.5)])
    row = scale.measure_row(
        fake_replica(tmp_path, 10),
        scenarios=5,
        warm=3,
        draws=1024,
        run=lambda *a, **k: next(runs),
        load=lambda: (1.0, 2.0, 3.0),
    )
    assert row["status"] == "ok"
    assert row["name"] == "x10_s5"
    assert row["size"] == 10 and row["scenarios"] == 5 and row["draws"] == 1024
    assert row["store"]["parcel_rows"] == 1_079_340
    assert row["store"]["disk_bytes"] == 210_000_000
    assert row["store"]["build_s"] == 1.5
    # "key" next to a hex id trips the gitleaks generic-api-key rule (V02b).
    assert "key" not in row["store"]
    assert row["store"]["replica_id"] == "x10-abc-b1"
    assert row["cold"]["wall_s"] == 10.0
    assert row["warm_runs"] == 3
    wall = row["metrics"]["wall_s"]
    assert wall["median"] == 8.5 and wall["samples"] == [8.0, 9.0, 8.5]
    assert wall["spread_rel"] == pytest.approx((9.0 - 8.0) / 8.5)
    for key in (
        "cpu_s",
        "user_s",
        "sys_s",
        "cores_avg",
        "max_rss_bytes",
        "peak_footprint_bytes",
    ):
        assert key in row["metrics"]
    assert row["metrics"]["peak_footprint_bytes"]["median"] == 300
    assert "process wall" in row["stages"]
    assert row["load"]["start"] == {"1m": 1.0, "5m": 2.0, "15m": 3.0}
    assert row["load"]["end"] == {"1m": 1.0, "5m": 2.0, "15m": 3.0}


def test_row_records_an_error_not_a_crash(tmp_path: Path) -> None:
    def boom(*a: object, **k: object) -> scale.RunSample:
        raise RuntimeError("b2p exited 1: no parcels")

    row = scale.measure_row(
        fake_replica(tmp_path, 1),
        scenarios=1,
        warm=1,
        draws=1024,
        run=boom,
        load=lambda: None,
    )
    assert row["status"] == "error"
    assert "no parcels" in row["reason"]
    assert row["load"]["start"] is None


def labels() -> dict[str, Any]:
    return {
        "session": "V02b",
        "machine_id": "m1",
        "parent_sha": "abc",
        "python": "3.12.13",
        "engine_sha": "def",
        "dirty": False,
    }


def test_label_row_carries_session_machine_shas_python_dirty() -> None:
    row = scale.label_row({"name": "x1_s1", "status": "ok"}, labels())
    for k, v in labels().items():
        assert row[k] == v
    assert row["name"] == "x1_s1"


def test_run_labels_names_engine_sha_and_python() -> None:
    got = scale.run_labels("V02b")
    assert set(got) == {
        "session",
        "machine_id",
        "parent_sha",
        "python",
        "engine_sha",
        "engine_tree",
        "dirty",
    }
    assert got["session"] == "V02b"
    assert got["python"].startswith("3.")
    assert got["engine_sha"] is None or len(got["engine_sha"]) == 40
    assert got["engine_tree"] is None or len(got["engine_tree"]) == 40


def test_merge_keeps_existing_cases_byte_identical(tmp_path: Path) -> None:
    base = tmp_path / "baseline.json"
    cases = {"a": {"status": "ok", "stages": {"x": {"median": 1.5, "spread_rel": 0.0}}}}
    data = {"schema_version": 1, "cases": cases, "session": "V02", "dirty": True}
    base.write_text(json.dumps(data, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    before = base.read_text(encoding="utf-8")
    rows = {"x1_s1": {"name": "x1_s1", "status": "ok"}}
    scale.merge_scale(base, rows)
    after = base.read_text(encoding="utf-8")
    parsed = json.loads(after)
    assert parsed["scale"] == rows
    # Everything but the new key is byte-for-byte what it was.
    again = {k: v for k, v in parsed.items() if k != "scale"}
    assert json.dumps(again, indent=2, sort_keys=True) + "\n" == before
    old_cases = json.dumps(cases, indent=2, sort_keys=True)
    new_cases = json.dumps(parsed["cases"], indent=2, sort_keys=True)
    assert old_cases == new_cases
    # A second merge replaces a row of the same name and keeps the others.
    scale.merge_scale(base, {"x1_s1": {"name": "x1_s1", "status": "error"}})
    scale.merge_scale(base, {"x10_s1": {"name": "x10_s1", "status": "ok"}})
    final = json.loads(base.read_text(encoding="utf-8"))
    assert final["scale"]["x1_s1"]["status"] == "error"
    assert set(final["scale"]) == {"x1_s1", "x10_s1"}
    assert final["cases"] == cases


def test_merge_on_the_real_baseline_leaves_cases_alone(tmp_path: Path) -> None:
    real = Path(__file__).resolve().parents[1] / "baseline.json"
    text = real.read_text(encoding="utf-8")
    copy = tmp_path / "baseline.json"
    copy.write_text(text, encoding="utf-8")
    scale.merge_scale(copy, {"x1_s1": {"name": "x1_s1", "status": "ok"}})
    old, new = json.loads(text), json.loads(copy.read_text(encoding="utf-8"))
    assert new["cases"] == old["cases"]
    assert json.dumps(new["cases"], indent=2, sort_keys=True) == json.dumps(
        old["cases"], indent=2, sort_keys=True
    )

    def rest(d: dict[str, Any]) -> dict[str, Any]:
        return {k: v for k, v in d.items() if k != "scale"}

    assert rest(new) == rest(old)
    # Rows already recorded (the committed baseline carries some) are kept.
    for name, row in old.get("scale", {}).items():
        if name != "x1_s1":
            assert new["scale"][name] == row
    assert new["scale"]["x1_s1"] == {"name": "x1_s1", "status": "ok"}


def test_baseline_with_scale_still_passes_the_record_check(tmp_path: Path) -> None:
    from bench.gate import record_problem

    real = Path(__file__).resolve().parents[1] / "baseline.json"
    copy = tmp_path / "baseline.json"
    copy.write_text(real.read_text(encoding="utf-8"), encoding="utf-8")
    scale.merge_scale(copy, {"x1_s1": {"name": "x1_s1", "status": "ok"}})
    assert record_problem(json.loads(copy.read_text(encoding="utf-8"))) is None


# ---- the command: guard, refusals, wiring -------------------------------------------


@pytest.fixture
def fake_env(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> dict[str, Any]:
    """Point the command at a fake replica builder and a fake run; count the calls."""
    calls: dict[str, Any] = {"built": [], "ran": []}
    src = tmp_path / "data"
    (src / "parcels-fgio" / "co_no=11").mkdir(parents=True)
    (src / "parcels-fgio" / "co_no=11" / "part.parquet").write_bytes(b"x")

    def build(source: Path, n: int, cache: Path | None = None) -> Any:
        calls["built"].append(n)
        return fake_replica(tmp_path, n)

    def run(rep: Any, scenarios: int, draws: int, work: Path) -> scale.RunSample:
        calls["ran"].append((rep.n, scenarios, draws))
        return _sample(5.0)

    monkeypatch.setattr(scale, "ensure_replica", build)
    monkeypatch.setattr(scale, "run_once", run)
    monkeypatch.setattr(scale, "load_avg", lambda: (1.0, 1.0, 1.0))
    monkeypatch.setenv("B2P_BENCH_LOCK", str(tmp_path / "lock"))
    monkeypatch.setenv("B2P_DATA_DIR", str(src))
    calls["results"] = tmp_path / "results"
    calls["baseline"] = tmp_path / "baseline.json"
    calls["baseline"].write_text(
        json.dumps({"schema_version": 1, "cases": {}}, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    return calls


def argv(env: dict[str, Any], *extra: str) -> list[str]:
    return [
        "scale",
        "--results-dir",
        str(env["results"]),
        "--baseline",
        str(env["baseline"]),
        "--session",
        "V02b",
        *extra,
    ]


def test_guard_refuses_above_cap_with_exit_7(
    fake_env: dict[str, Any],
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    monkeypatch.setattr(scale, "load_avg", lambda: (9.31, 8.0, 7.0))
    code = cli.main(argv(fake_env, "--sizes", "1", "--scenarios", "1", "--record"))
    assert code == 7
    assert "load 9.31 above cap 4.0" in capsys.readouterr().err
    assert fake_env["built"] == [] and fake_env["ran"] == []  # nothing was measured
    assert not fake_env["results"].exists()
    assert "scale" not in json.loads(fake_env["baseline"].read_text(encoding="utf-8"))


def test_guard_also_stops_an_unrecorded_run(
    fake_env: dict[str, Any], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(scale, "load_avg", lambda: (9.31, 8.0, 7.0))
    assert cli.main(argv(fake_env, "--sizes", "1", "--scenarios", "1")) == 7
    assert fake_env["ran"] == []


def test_max_load_flag_raises_the_cap(
    fake_env: dict[str, Any], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(scale, "load_avg", lambda: (9.31, 8.0, 7.0))
    args = argv(fake_env, "--sizes", "1", "--scenarios", "1", "--warm", "1")
    assert cli.main([*args, "--max-load", "10"]) == 0


def test_no_load_guard_runs_but_is_marked_and_cannot_record(
    fake_env: dict[str, Any],
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    monkeypatch.setattr(scale, "load_avg", lambda: (30.0, 20.0, 15.0))
    base = argv(fake_env, "--sizes", "1", "--scenarios", "1", "--warm", "1")
    assert cli.main([*base, "--no-load-guard", "--record"]) == 64
    assert fake_env["ran"] == []
    assert cli.main([*base, "--no-load-guard"]) == 0
    out = capsys.readouterr().out
    assert "LOAD GUARD OFF" in out and "NOT recordable" in out
    saved = list(fake_env["results"].glob("*-scale.json"))
    assert len(saved) == 1
    rec = json.loads(saved[0].read_text(encoding="utf-8"))
    assert rec["load_guard"] == "off"
    assert "scale" not in json.loads(fake_env["baseline"].read_text(encoding="utf-8"))


def test_record_writes_scale_rows_with_labels_and_results(
    fake_env: dict[str, Any], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("B2P_STATEWIDE", "1")  # sizes above 1 only on the server (A3)
    args = argv(
        fake_env, "--sizes", "1,3", "--scenarios", "1,5", "--warm", "2", "--record"
    )
    assert cli.main(args) == 0
    assert fake_env["built"] == [1, 1, 3, 3] or fake_env["built"] == [1, 3]
    assert fake_env["ran"].count((3, 5, 1024)) == 3  # 1 cold + 2 warm
    base = json.loads(fake_env["baseline"].read_text(encoding="utf-8"))
    assert set(base["scale"]) == {"x1_s1", "x1_s5", "x3_s1", "x3_s5"}
    row = base["scale"]["x3_s5"]
    for k in ("session", "machine_id", "parent_sha", "python", "engine_sha", "dirty"):
        assert k in row
    assert row["session"] == "V02b"
    assert row["warm_runs"] == 2
    assert base["cases"] == {}
    saved = list(fake_env["results"].glob("*-scale.json"))
    assert len(saved) == 1
    rec = json.loads(saved[0].read_text(encoding="utf-8"))
    assert set(rec["rows"]) == set(base["scale"])
    assert rec["load_guard"] == "on" and rec["load"]["cap"] == 4.0


def test_a_failed_row_is_exit_5_and_not_recorded(
    fake_env: dict[str, Any], monkeypatch: pytest.MonkeyPatch
) -> None:
    def boom(*a: object, **k: object) -> scale.RunSample:
        raise RuntimeError("b2p exited 1")

    monkeypatch.setattr(scale, "run_once", boom)
    args = argv(fake_env, "--sizes", "1", "--scenarios", "1", "--warm", "1", "--record")
    assert cli.main(args) == 5
    assert "scale" not in json.loads(fake_env["baseline"].read_text(encoding="utf-8"))


@pytest.mark.parametrize(
    "bad",
    [
        ["--sizes", "0"],
        ["--sizes", "68"],
        ["--scenarios", "2"],
        ["--warm", "0"],
        ["--max-load", "nan"],
        ["--draws", "0"],
    ],
)
def test_bad_usage_is_64(fake_env: dict[str, Any], bad: list[str]) -> None:
    assert cli.main(argv(fake_env, *bad)) == 64
    assert fake_env["ran"] == []


def test_record_needs_a_session(
    fake_env: dict[str, Any], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.delenv("SESSION", raising=False)
    args = [a for a in argv(fake_env) if a not in ("--session", "V02b")]
    assert cli.main([*args, "--record"]) == 64


def test_missing_source_store_is_64(
    fake_env: dict[str, Any], monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.setenv("B2P_DATA_DIR", str(tmp_path / "nope"))
    assert cli.main(argv(fake_env, "--sizes", "1", "--scenarios", "1")) == 64


def test_defaults_are_size_1_and_both_scenario_sets(
    fake_env: dict[str, Any],
) -> None:
    args = cli.build_parser().parse_args(["scale"])
    assert args.sizes == "1" and args.scenarios == "1,5"  # A3: Alachua-size only
    assert args.warm == 5 and args.record is False
    assert args.draws == 1024 and math.isclose(args.lock_poll, 2.0)


# ---- review round: SIGTERM cleanup, baseline keeps scale rows ----

SLOW_SCRIPT = """
import sys, time
from pathlib import Path
from bench import scale
from bench.scale_store import Replica

def build(source, n, cache=None):
    return Replica(Path("x"), "k", n, [11], 1, 1, 0.0, False)

def run(rep, scenarios, draws, work):
    (work / "marker").write_text("x")
    print("READY", flush=True)
    time.sleep(60)

scale.ensure_replica = build
scale.run_once = run
scale.load_avg = lambda: (1.0, 1.0, 1.0)
from bench import cli
sys.exit(cli.main(sys.argv[1:]))
"""


@pytest.mark.parametrize("sig", ["SIGTERM", "SIGINT"])
def test_signal_releases_lock_and_removes_temp_dir(tmp_path: Path, sig: str) -> None:
    import os
    import signal
    import subprocess
    import sys

    data = tmp_path / "data" / "parcels-fgio" / "co_no=11"
    data.mkdir(parents=True)
    (data / "part.parquet").write_bytes(b"x")
    tmpdir = tmp_path / "tmp"
    tmpdir.mkdir()
    lock = tmp_path / "scale.lock"
    base = tmp_path / "baseline.json"
    base.write_text('{"cases": {}, "schema_version": 1}\n', encoding="utf-8")
    env = {
        **os.environ,
        "B2P_BENCH_LOCK": str(lock),
        "B2P_DATA_DIR": str(tmp_path / "data"),
        "TMPDIR": str(tmpdir),
    }
    repo = Path(__file__).resolve().parents[2]
    p = subprocess.Popen(  # noqa: S603
        [
            sys.executable,
            "-c",
            SLOW_SCRIPT,
            "scale",
            "--sizes",
            "1",
            "--scenarios",
            "1",
            "--warm",
            "1",
            "--results-dir",
            str(tmp_path / "res"),
            "--baseline",
            str(base),
        ],
        cwd=repo,
        env=env,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
    )
    try:
        assert p.stdout is not None
        for line in p.stdout:  # wait until the fake engine is mid-run
            if "READY" in line:
                break
        assert lock.exists() and list(tmpdir.glob("b2p-scale-*"))
        p.send_signal(getattr(signal, sig))
        code = p.wait(timeout=30)
    finally:
        if p.poll() is None:
            p.kill()
            p.wait()
    assert code != 0
    assert not lock.exists()
    assert not list(tmpdir.glob("b2p-scale-*"))


def _baseline_cases(monkeypatch: pytest.MonkeyPatch) -> None:
    class Fast(Case):
        name = "fast"

        def skip_reason(self) -> str | None:
            return None

        def run(self, root: Path) -> Any:
            return Sample({"s": 0.001})

    monkeypatch.setattr(cli, "default_cases", lambda: [Fast()])


def test_baseline_keeps_scale_key_byte_identical(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("B2P_BENCH_LOCK", str(tmp_path / "b.lock"))
    _baseline_cases(monkeypatch)
    out = tmp_path / "baseline.json"
    scale_block = {"x1_s1": {"name": "x1_s1", "status": "ok", "metrics": {"a": [1, 2]}}}
    out.write_text(
        json.dumps({"cases": {"old": {}}, "scale": scale_block}, sort_keys=True),
        encoding="utf-8",
    )
    code = cli.main(["baseline", "--warm", "2", "--session", "T", "--out", str(out)])
    assert code == 0
    data = json.loads(out.read_text(encoding="utf-8"))
    assert "fast" in data["cases"] and "old" not in data["cases"]
    assert json.dumps(data["scale"], indent=2, sort_keys=True) == json.dumps(
        scale_block, indent=2, sort_keys=True
    )
    assert (
        out.read_text(encoding="utf-8")
        == json.dumps(data, indent=2, sort_keys=True) + "\n"
    )


def test_baseline_without_scale_key_adds_none(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("B2P_BENCH_LOCK", str(tmp_path / "b.lock"))
    _baseline_cases(monkeypatch)
    out = tmp_path / "baseline.json"
    out.write_text('{"cases": {}}\n', encoding="utf-8")
    assert (
        cli.main(["baseline", "--warm", "2", "--session", "T", "--out", str(out)]) == 0
    )
    assert "scale" not in json.loads(out.read_text(encoding="utf-8"))
    fresh = tmp_path / "fresh.json"  # no file at all
    assert (
        cli.main(["baseline", "--warm", "2", "--session", "T", "--out", str(fresh)])
        == 0
    )
    assert "scale" not in json.loads(fresh.read_text(encoding="utf-8"))


GRANDCHILD = (
    "import os, sys, time; open(sys.argv[1], 'w').write(str(os.getpid())); "
    "time.sleep(60)"
)
# A parent that starts the grandchild and waits, like /usr/bin/time does with b2p.
# Plain Python, so the test runs the same on macOS and on the Linux CI runner
# (GNU time there has no -l flag).
PARENT = (
    "import subprocess, sys; "
    "subprocess.Popen([sys.executable, '-c', sys.argv[1], sys.argv[2]]).wait()"
)


def _alive(pid: int) -> bool:
    import os

    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    return True


def test_interrupt_kills_the_whole_time_child_tree(tmp_path: Path) -> None:
    """A signal mid-run must kill the grandchild of the direct child too.

    The V02b review check found that subprocess.run killed only /usr/bin/time, so
    the b2p grandchild ran on as an orphan holding memory after the lock was freed.
    """
    import os
    import signal
    import sys
    import threading
    import time as clock

    pidfile = tmp_path / "pid"
    cmd = [sys.executable, "-c", PARENT, GRANDCHILD, str(pidfile)]
    started = threading.Event()

    def interrupt_when_started() -> None:
        for _ in range(400):
            if pidfile.exists() and pidfile.read_text():
                started.set()
                os.kill(os.getpid(), signal.SIGINT)  # a real signal breaks the wait
                return
            clock.sleep(0.05)
        # Never signal the test process when the grandchild did not start: a late
        # SIGINT would land in some other test.

    threading.Thread(target=interrupt_when_started, daemon=True).start()
    with pytest.raises(KeyboardInterrupt):
        scale.run_tree(cmd, cwd=tmp_path, env=None)
    assert started.is_set()
    pid = int(pidfile.read_text())
    for _ in range(100):
        if not _alive(pid):
            break
        clock.sleep(0.05)
    assert not _alive(pid), f"grandchild {pid} survived the interrupt"


def test_run_tree_returns_exit_code_and_stderr(tmp_path: Path) -> None:
    import sys

    cmd = [sys.executable, "-c", "import sys; sys.stderr.write('e'); sys.exit(3)"]
    code, err = scale.run_tree(cmd, cwd=tmp_path, env=None)
    assert code == 3
    assert err == "e"


def test_sizes_above_one_are_refused_on_the_local_machine(
    fake_env: dict[str, Any],
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """A3 (team lead, 2026-11-06): this machine runs only the x1 (Alachua) store."""
    monkeypatch.delenv("B2P_STATEWIDE", raising=False)
    assert cli.main(argv(fake_env, "--sizes", "1,10", "--scenarios", "1")) == 64
    assert fake_env["built"] == [] and fake_env["ran"] == []
    assert "Alachua only" in capsys.readouterr().err


def test_default_sizes_are_alachua_only() -> None:
    assert scale.DEFAULT_SIZES == "1"
