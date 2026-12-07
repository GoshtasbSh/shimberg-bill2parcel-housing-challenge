"""These tests check b2p.rolling, the Alachua 2.x rolling-origin backtest DIAGNOSTIC
(lead decision 2026-11-22, 06-DESIGN D-1.8, D-4.8 (0), D-1.38): never the sealed read,
never a stamp. Session V20-rolling made them; every number is planted and synthetic.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import numpy as np
import pyarrow as pa
import pyarrow.parquet as pq
import pytest
from b2p import fit_write as fw
from b2p import passrule, rolling, smooth
from b2p.hazard import CLASSES
from test_fit_floor import atoms, neutral

C = len(CLASSES)
ONE, TWO, THREE_FOUR, FIVE = 0, 1, 2, 3


def _mixed(seed: int = 5, lots: int = 60) -> Any:
    rng = np.random.default_rng(seed)
    g = rng.uniform(-0.6, 0.4, (lots, 4))
    units = np.tile([1.0, 2.0, 3.0, 6.0], (lots, 1))
    valid = rng.uniform(size=(lots, 4)) < 0.7
    valid[:, 0] |= ~valid.any(axis=1)
    return atoms(g, units, valid)


# --- the dispersion and the forecast --------------------------------------------------


def test_the_fitted_nb_k_is_one_over_the_nb_size() -> None:
    # fit_inputs.nb_dispersion stores k = 1 / r, r the NegBin size (NB_NOTE): the
    # variance is mu + k mu^2, so passrule.nb_mixture_cdf takes 1 / k; k <= 0 or NaN
    # is Poisson.
    assert rolling.nb_size(0.25) == pytest.approx(4.0)
    assert rolling.nb_size(0.0) == rolling.POISSON_SIZE
    assert rolling.nb_size(float("nan")) == rolling.POISSON_SIZE


def test_the_class_forecast_splits_the_pooled_fit_without_changing_it() -> None:
    a, u, sd = _mixed(), neutral(4), 0.3
    alpha = np.tile([-2.0, -3.5, -np.inf, -2.5], (u.n, 1))  # pooled 2-4 in column 2
    prep = smooth.prepare(fw.pool_2_4(a), u)
    pooled = smooth.class_units(prep, alpha, 0.0, sd, five=True)[0] / 5.0  # 2026-12-07
    plat = np.array([10.0, 1.0, 0.0, 5.0])
    got = rolling.class_forecast(a, u, alpha, sd, plat)
    assert got.shape == (u.n, C)
    assert np.allclose(got[:, TWO] + got[:, THREE_FOUR] - 1.0, pooled[:, TWO])
    assert np.allclose(got[:, ONE] - 10.0, pooled[:, ONE])
    assert np.allclose(got[:, FIVE] - 5.0, pooled[:, FIVE])
    assert (got[:, THREE_FOUR] > 0).any()  # the 3-4 options keep their own units


def test_the_origin_ceiling_scales_the_classes_down_only_above_it() -> None:
    u = np.array([[100.0, 0.0, 0.0, 300.0], [10.0, 0.0, 0.0, 30.0]])
    got = rolling.cap(u, 200.0)
    assert np.allclose(got[0], [50.0, 0.0, 0.0, 150.0])
    assert np.allclose(got[1], u[1])
    assert rolling.cap(u, None) is u


# --- one cell -------------------------------------------------------------------------


def test_a_cell_inside_a_tight_predictive_is_covered_and_beats_a_far_persistence() -> (
    None
):
    rng = np.random.default_rng(passrule.PIT_SEED)
    draws = np.full(64, 40.0)  # units per draw; upb 2 gives 20 buildings
    cell = rolling.score_cell(draws, nb_k=0.0, upb=2.0, y=20,
                              members=[80, 81, 79, 80, 82], rng=rng)  # fmt: skip
    assert cell.covered
    assert 0.1 <= cell.pit <= 0.9
    assert cell.crps_model < cell.crps_persistence


def test_a_cell_far_from_the_predictive_is_not_covered() -> None:
    rng = np.random.default_rng(passrule.PIT_SEED)
    cell = rolling.score_cell(np.full(64, 40.0), nb_k=0.0, upb=2.0, y=60,
                              members=[20, 20, 20, 20, 20], rng=rng)  # fmt: skip
    assert not cell.covered
    assert cell.pit > 0.9


def test_a_cell_is_scored_the_same_way_for_the_same_seed() -> None:
    def one() -> Any:
        rng = np.random.default_rng(passrule.PIT_SEED)
        return rolling.score_cell(np.linspace(30, 50, 64), nb_k=0.3, upb=1.0, y=37,
                                  members=[30, 41, 35, 50, 44], rng=rng)  # fmt: skip

    assert one() == one()


# --- the BPS counts -------------------------------------------------------------------


def _bps(tmp: Path) -> Path:
    rows = []
    for year in range(2014, 2025):
        for s, b, n in (("1-unit", 700 + year % 7, 700 + year % 7),
                        ("2-units", 2, 4), ("5+ units", 20, 900)):  # fmt: skip
            rows.append({"county_fips": "12001", "year": year, "structure": s,
                         "bldgs": b, "units": n})  # fmt: skip
    rows.append({"county_fips": "12003", "year": 2020, "structure": "1-unit",
                 "bldgs": 5, "units": 5})  # fmt: skip
    path = tmp / "permits-bps.parquet"
    pq.write_table(pa.Table.from_pylist(rows), path)
    return path


def test_counts_read_buildings_per_class_and_a_missing_class_is_zero(
    tmp_path: Path,
) -> None:
    got = rolling.read_counts(_bps(tmp_path), "12001", range(2015, 2021))
    assert sorted(got) == list(range(2015, 2021))
    assert got[2020].tolist() == [700 + 2020 % 7, 2, 0, 20]
    assert got[2015][THREE_FOUR] == 0


def test_persistence_takes_the_five_years_before_the_origin(tmp_path: Path) -> None:
    counts = rolling.read_counts(_bps(tmp_path), "12001", range(2014, 2025))
    m = rolling.persistence(counts, 2021)
    assert m.shape == (5, C)
    assert m[:, ONE].tolist() == [700 + y % 7 for y in range(2016, 2021)]
    with pytest.raises(ValueError, match=r"\[2011, 2012, 2013\]"):
        rolling.persistence(counts, 2016)  # needs 2011-2015; the file starts in 2014


# --- an origin, the summary and the labels --------------------------------------------


def _forecast(scale: float = 1.0, label: str = "pseudo-out-of-sample (x)") -> Any:
    units = np.tile([700.0 * scale, 4.0, 0.0, 900.0 * scale], (64, 1))
    return rolling.Forecast(units=units, nb_k=np.array([0.01, 0.2, 0.0, 0.3]),
                            upb=np.array([1.0, 2.0, np.nan, 45.0]),
                            sample_label=label)  # fmt: skip


def test_an_origin_skips_a_cell_without_units_per_building(tmp_path: Path) -> None:
    counts = rolling.read_counts(_bps(tmp_path), "12001", range(2014, 2025))
    got = rolling.score_origin(2020, _forecast(), counts,
                               np.random.default_rng(1))  # fmt: skip
    cells = {c["class"]: c for c in got["cells"]}
    assert cells["3-4 units"]["scored"] is False
    assert "units per building NOT FOUND" in cells["3-4 units"]["reason"]
    assert got["cells_scored"] == 3
    assert 0.0 <= got["coverage"] <= 1.0
    assert got["sample_label"] == "pseudo-out-of-sample (x)"


def test_the_run_never_seals_and_never_stamps(tmp_path: Path) -> None:
    counts = rolling.read_counts(_bps(tmp_path), "12001", range(2014, 2025))

    def forecast(t: int) -> Any:
        if t == 2022:
            return "refit for fit years 2016-2021 not run yet (quiet window)"
        return _forecast()

    got = rolling.run([2020, 2021, 2022, 2023, 2024], forecast, counts)
    assert got["sealed"] is False and got["stamp"] is None
    assert got["label"] == rolling.DIAGNOSTIC_LABEL
    rows = {r["origin"]: r for r in got["origins"]}
    assert rows[2022]["run"] is False and "quiet window" in rows[2022]["reason"]
    assert rows[2020]["run"] is True
    assert set(got["blocks"]) == {"2020-21", "2022-25"}
    assert got["pooled"]["origins"] == 4
    assert "passed" not in got["pooled"]  # a diagnostic says "would pass", not passed
    assert isinstance(got["pooled"]["would_pass_registered_rule"], bool)


def test_the_run_is_the_same_for_the_same_inputs(tmp_path: Path) -> None:
    counts = rolling.read_counts(_bps(tmp_path), "12001", range(2014, 2025))
    a = rolling.run([2020, 2021], lambda t: _forecast(), counts)
    b = rolling.run([2020, 2021], lambda t: _forecast(), counts)
    assert a == b


def test_a_better_forecast_scores_more_skill(tmp_path: Path) -> None:
    counts = rolling.read_counts(_bps(tmp_path), "12001", range(2014, 2025))
    good = rolling.run([2020, 2021], lambda t: _forecast(1.0), counts)
    bad = rolling.run([2020, 2021], lambda t: _forecast(3.0), counts)
    assert good["pooled"]["skill_mean"] > bad["pooled"]["skill_mean"]


def test_the_2015_2020_window_is_in_sample_for_2x() -> None:
    assert rolling.window_label(2015, 2020) == rolling.IN_SAMPLE_2X
    assert rolling.window_label(2020, 2025) == "out of the 2.x fit years"
    assert "2016-2019" in rolling.IN_SAMPLE_2X


# --- the real origin hook's pure seam -------------------------------------------------


def _fitted(years: str = "2016-2019") -> Any:
    from types import SimpleNamespace

    alpha = [[-2.0, -3.5, float("-inf"), -2.5]] * 4
    return SimpleNamespace(
        labels=[f"real Alachua fit, fit years {years} (V20-fit)"],
        alpha_smooth_by_beta={"0.0": {"12001": alpha}}, shock_sd=0.3,
        new_plat_units_per_year=[10.0, 1.0, 0.0, 5.0],
        nb_k={"1-unit": 0.02, "2-units": 0.7, "3-4 units": 0.0, "5+ units": 0.36},
        upb={"1-unit": 1.0, "2-units": 2.0, "3-4 units": 3.0, "5+ units": 43.7},
    )  # fmt: skip


def test_the_hook_reads_the_fit_years_from_the_fitted_labels() -> None:
    assert rolling.fit_years_of(_fitted()) == (2016, 2019)
    assert rolling.fit_years_of(_fitted("2016-2023")) == (2016, 2023)


def test_the_hook_refuses_a_fit_that_saw_the_origin_year() -> None:
    got = rolling.forecast_from(2020, _mixed(), _fitted("2016-2020"), neutral(4),
                                None, "x")  # fmt: skip
    assert isinstance(got, str) and "not before origin 2020" in got


def test_the_hook_forecasts_from_the_fitted_file_at_beta_0() -> None:
    a, u = _mixed(), neutral(4)
    got = rolling.forecast_from(2020, a, _fitted(), u, None, "label")
    assert isinstance(got, rolling.Forecast)
    want = rolling.class_forecast(a, u, np.array(_fitted().alpha_smooth_by_beta[
        "0.0"]["12001"]), 0.3, np.array([10.0, 1.0, 0.0, 5.0]))  # fmt: skip
    assert np.allclose(got.units, want)
    assert got.nb_k.tolist() == [0.02, 0.7, 0.0, 0.36]
    assert got.upb.tolist() == [1.0, 2.0, 3.0, 43.7]
    assert got.sample_label == "label"


def test_an_origin_without_its_refit_returns_the_quiet_window_reason() -> None:
    fc = rolling.origin_forecaster(src=Path("."), src_lock=Path("."), work=Path("."),
                                   fitted_sha={}, ceilings={},
                                   assumptions=Path("."))  # fmt: skip
    got = fc(2023)
    assert got == rolling.refit_needed(2023)
    assert "2016-2022" in got and "quiet window" in got


# --- checker round 1 (lead, 2026-11-22) -----------------------------------------------

TOOL = Path(__file__).resolve().parents[2] / "tools" / "v20_rolling.py"


def _tool() -> Any:
    import importlib.util

    spec = importlib.util.spec_from_file_location("v20_rolling_tool", TOOL)
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


class _Read(Exception):
    """Raised by a patched data_dir: the tool tried to read the store."""


def _no_read() -> Path:
    raise _Read


def test_the_tool_refuses_without_the_real_opt_in_and_reads_nothing(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    tool = _tool()
    monkeypatch.delenv("B2P_ROLLING_REAL", raising=False)
    monkeypatch.setattr(tool, "data_dir", _no_read)
    monkeypatch.setattr(tool, "lock_path", _no_read)
    assert tool.main(["--out", str(tmp_path)]) == 2
    err = capsys.readouterr().err
    assert "team lead" in err and "Phase S" in err and "--real-ok" in err


def test_the_tool_reads_the_store_only_with_the_opt_in(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    tool = _tool()
    monkeypatch.setattr(tool, "data_dir", _no_read)
    with pytest.raises(_Read):
        tool.main(["--out", str(tmp_path), "--real-ok"])
    monkeypatch.setenv("B2P_ROLLING_REAL", "1")
    with pytest.raises(_Read):
        tool.main(["--out", str(tmp_path)])


def test_the_tool_refuses_an_empty_origin_list(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    tool = _tool()
    monkeypatch.setattr(tool, "data_dir", _no_read)
    assert tool.main(["--out", str(tmp_path), "--real-ok", "--origins"]) == 2
    assert "no origins" in capsys.readouterr().err


def test_the_tool_keeps_alachua_only_off_the_server(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    # Step 2 session D: a held-out county of a fold, read only on the server (A3)
    tool = _tool()
    monkeypatch.delenv("B2P_STATEWIDE", raising=False)
    monkeypatch.setattr(tool, "data_dir", _no_read)
    argv = ["--out", str(tmp_path), "--real-ok", "--county", "12003"]
    assert tool.main(argv) == 2
    assert "rule A3" in capsys.readouterr().err
    monkeypatch.setenv("B2P_STATEWIDE", "1")
    with pytest.raises(_Read):
        tool.main(argv)


def test_mase_block_counts_cells_with_and_without_a_scale() -> None:
    cells = [
        {"class": "1-unit", "scored": True, "scaled_error": 0.5},
        {"class": "1-unit", "scored": True, "scaled_error": None},
        {"class": "5+ units", "scored": True, "scaled_error": 1.5},
    ]
    got = rolling.mase_block([{"run": True, "cells": cells}])
    assert got["classes"]["1-unit"] == {"cells": 1, "no_scale": 1, "mase": 0.5}
    assert got["classes"]["2-units"]["mase"] is None
    assert got["pooled"] == {"cells": 2, "mase": 1.0}
    assert got["analysis"] == "mase_vs_naive@1.0.0"


def test_empty_years_and_origins_are_clear_refusals(tmp_path: Path) -> None:
    with pytest.raises(ValueError, match="no years"):
        rolling.read_counts(_bps(tmp_path), "12001", [])
    with pytest.raises(ValueError, match="no origins"):
        rolling.run([], lambda t: _forecast(), {})
