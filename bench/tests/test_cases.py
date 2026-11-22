"""These tests check the bench case list, the run.log parser and the metric parsers.

Session V02 made them; no case here runs the engine or a copied script.
"""

from pathlib import Path

import pytest

from bench.cases import (
    AlachuaSimulate,
    AlachuaWalknet,
    default_cases,
    parse_ar1,
    parse_metrics,
    parse_run_log,
    parse_walknet,
)

RUN_LOG = """run 20261102T000000Z-abcd1234: counties 11, scenarios a, b, seed 1
chunk 11: deterministic and histograms: 3.584 s
chunk 12: deterministic and histograms: 0.416 s
draws and simulation: 0.120 s
aggregation and tornado: 0.050 s
write results: 0.004 s
total: 4.200 s
engine 0.1 . rules x 1 (abc) . seed 1 . 1,024 draws . run 2026
"""


def test_parse_run_log_sums_chunks() -> None:
    stages = parse_run_log(RUN_LOG)
    assert stages == pytest.approx(
        {
            "deterministic and histograms": 4.0,
            "draws and simulation": 0.120,
            "aggregation and tornado": 0.050,
            "write results": 0.004,
            "total": 4.200,
        }
    )


def test_parse_metrics_by_pattern() -> None:
    out = "sigmoid ns/eval median 1.234 2.1.0\n"
    got = parse_metrics(
        out, {"sigmoid_ns_per_eval": r"sigmoid ns/eval median ([\d.eE+-]+)"}
    )
    assert got == {"sigmoid_ns_per_eval": 1.234}


def test_parse_metrics_missing_pattern_raises() -> None:
    with pytest.raises(ValueError, match="sigmoid"):
        parse_metrics("nothing\n", {"sigmoid": r"sigmoid ([\d.]+)"})


def test_parse_ar1_rates() -> None:
    out = "0.03 ['0.72:0.000', '0.75:0.012'] AR.5@0.75: 0.034\n"
    assert parse_ar1(out) == {
        "sd0.03_mu0.72": 0.0,
        "sd0.03_mu0.75": 0.012,
        "sd0.03_ar0.5_at0.75": 0.034,
    }


def test_default_case_names() -> None:
    names = [c.name for c in default_cases()]
    for n in (
        "alachua_simulate_1024",
        "alachua_reproduce",
        "sample_simulate",
        "alachua_walknet",
        "hazard_evaluate",
        "arch_store_bench",
        "arch_fit_bench",
        "arch_qa_sig",
        "arch_qa_store",
        "arch_ar1_falsepass",
    ):
        assert n in names


def test_real_case_skips_without_store(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("B2P_DATA_DIR", str(tmp_path))
    reason = AlachuaSimulate().skip_reason()
    assert reason is not None and reason.startswith("SKIPPED: no data store")


def test_walknet_case_skips_without_walk_layers(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("B2P_DATA_DIR", str(tmp_path))
    reason = AlachuaWalknet().skip_reason()
    assert reason is not None and reason.startswith("SKIPPED: no roads-tiger")
    (tmp_path / "roads-tiger" / "co_no=11").mkdir(parents=True)
    (tmp_path / "roads-tiger" / "co_no=11" / "part.parquet").write_bytes(b"x")
    reason = AlachuaWalknet().skip_reason()
    assert (
        reason is not None and "transit-ntad" in reason and "roads-tiger" not in reason
    )


def test_parse_walknet_reads_stages_and_metrics() -> None:
    out = "noise\nstage walk graph build 0.120000\nmetric peak_rss_mb 812.5\n"
    got = parse_walknet(out)
    assert got.stages == {"walk graph build": 0.12}
    assert got.metrics == {"peak_rss_mb": 812.5}
    with pytest.raises(ValueError, match="no stage line"):
        parse_walknet("metric x 1\n")


def test_the_v21_2x_cases_are_named_and_skip_without_a_real_fitted_file(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """V21 3b (lead condition 5): alachua_simulate_v2 (a normal 2.x run) and
    alachua_sweep_v2 (its beta sweep job) read only a real fitted file; until V20's
    writer makes one they skip and say so (no planted file in the bench)."""
    from bench.cases import AlachuaSimulateV2, AlachuaSweepV2, real_fitted_sha

    names = [c.name for c in default_cases()]
    assert names.index("alachua_simulate_v2") < names.index("alachua_sweep_v2")
    monkeypatch.setenv("B2P_DATA_DIR", str(tmp_path))
    (tmp_path / "b2p.duckdb").write_bytes(b"")
    empty = tmp_path / "fitted"
    empty.mkdir()
    assert real_fitted_sha("12001", empty) is None
    sim = AlachuaSimulateV2(fitted_dir=empty)
    reason = sim.skip_reason()
    assert reason is not None and "real fitted file" in reason
    assert AlachuaSweepV2(sim).skip_reason() == reason
