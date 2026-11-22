# These tests check a 2.x simulation run end to end on the clearly synthetic store
# sample (V21 WP1, D-4.10): the hazard path with a planted fitted-parameter file, its
# sha in the run inputs (role "fitted"), the five-year outcome only (completions and
# stock refused), the refusals of a missing or planted file, and reproduce. Session
# V21 made them; every number is planted and illustrative, never real.
import json
import math
import shutil
from pathlib import Path
from typing import Any

import numpy as np
import pytest
import yaml
from b2p import fitted, hazard_run, runs
from b2p.hazard import CLASSES
from b2p.manifests import load_run_manifest
from b2p.runs import reproduce, run_simulation
from synth_store import ILLUSTRATIVE_CHANGES, build_sample
from test_fitted import METHOD, _protocol

ROOT = Path(__file__).resolve().parents[2]
V2 = ROOT / "assumptions" / "fl-2026q3-v2.yaml"
SCENARIOS = ["fees-benchmark"]
DRAWS = 64  # 16 x 4


@pytest.fixture(scope="module", autouse=True)
def _class_baseline(class_baseline_module: Path) -> Path:
    return class_baseline_module


@pytest.fixture(scope="module")
def data(tmp_path_factory: pytest.TempPathFactory) -> Path:
    return build_sample(tmp_path_factory.mktemp("sample") / "data")


@pytest.fixture(scope="module")
def assumptions(data: Path) -> Path:
    content = yaml.safe_load(V2.read_text(encoding="utf-8"))
    for item in content["assumptions"]:
        change = ILLUSTRATIVE_CHANGES.get(item["key"])
        if isinstance(change, dict):
            item.update(change)
        elif change is not None:
            item["value"] = change
    path = data / "illustrative-v2.yaml"
    path.write_text(yaml.safe_dump(content, sort_keys=False), encoding="utf-8")
    return path


def planted(fips: str, alpha: float = -2.0) -> fitted.Fitted:
    return fitted.Fitted(
        county_fips=fips,
        alpha={fips: dict.fromkeys(CLASSES, alpha)},
        e_to_beta=[(0.0, 0.0), (0.5, 1.0), (1.0, 2.0)],
        shock_sd=dict.fromkeys(CLASSES, 0.2),
        nb_k=dict.fromkeys(CLASSES, 0.1),
        upb=dict.fromkeys(CLASSES, 1.0),
        rho_y={"pooled": 0.0, "by_class": dict.fromkeys(CLASSES, 0.0)},
        methods={METHOD: "planted"},
        labels=["planted fixture, never real"],
        data_lock_sha="a" * 64,
        code_sha="b" * 40,
        planted=True,
    )


@pytest.fixture(scope="module")
def reg(tmp_path_factory: pytest.TempPathFactory) -> dict[str, Path]:
    tmp = tmp_path_factory.mktemp("fitted")
    path, sha_path = _protocol(tmp, 0.12)
    return {"dir": tmp / "fitted", "protocol": path, "sha": sha_path}


@pytest.fixture(autouse=True)
def _fitted_paths(reg: dict[str, Path], monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(runs, "FITTED_DIR", reg["dir"])
    monkeypatch.setattr(runs, "FITTED_PROTOCOL", (reg["protocol"], reg["sha"]))


def write(reg: dict[str, Path], f: fitted.Fitted) -> str:
    path = fitted.write(f, reg["dir"], reg["protocol"], reg["sha"])
    return path.stem.split("-")[1]


def go(out: Path, data: Path, assumptions: Path, sha: str, **kw: Any) -> Path:
    return run_simulation(
        [11], SCENARIOS, out, draws=kw.pop("draws", DRAWS), seed=7,
        metric=kw.pop("metric", "permits_authorized"), data=data,
        assumptions=assumptions, fitted={"12001": sha},
        allow_planted=kw.pop("allow_planted", True), **kw,
    )  # fmt: skip


@pytest.fixture(scope="module")
def sha(reg: dict[str, Path]) -> str:
    return write(reg, planted("12001"))


@pytest.fixture(scope="module")
def run(
    data: Path, assumptions: Path, sha: str, reg: dict[str, Path],
    tmp_path_factory: pytest.TempPathFactory,
) -> Path:  # fmt: skip
    mp = pytest.MonkeyPatch()
    mp.setattr(runs, "FITTED_DIR", reg["dir"])
    mp.setattr(runs, "FITTED_PROTOCOL", (reg["protocol"], reg["sha"]))
    try:
        return go(tmp_path_factory.mktemp("runs"), data, assumptions, sha)
    finally:
        mp.undo()


def _state(run: Path) -> list[dict[str, Any]]:
    return json.loads((run / "state.json").read_text(encoding="utf-8"))


def test_the_run_is_version_2_with_the_fitted_sha_in_its_inputs(
    run: Path, sha: str
) -> None:
    m = load_run_manifest(run / "manifest.json")
    assert m.assumptions.version == "2.0.0"
    rows = [i for i in m.inputs if i.role == "fitted"]
    assert [(i.key, i.sha256) for i in rows] == [("12001", sha)]
    assert m.horizon_years == 5 and m.draws == DRAWS


def test_the_outcome_is_one_five_year_band(run: Path) -> None:
    (state,) = _state(run)
    assert [b["year"] for b in state["buildout"]] == [5]
    assert math.isfinite(state["median"])
    assert state["tornado"] == [] and state["top_driver"] is None


def test_the_run_log_prints_the_planted_labels(run: Path) -> None:
    log = (run / "run.log").read_text(encoding="utf-8")
    assert "planted fixture, never real" in log
    assert "alpha at one beta (Jensen gap, D-1.3)" in log


def test_the_same_inputs_give_the_same_bytes(
    run: Path, data: Path, assumptions: Path, sha: str, tmp_path: Path
) -> None:
    again = go(tmp_path, data, assumptions, sha)
    for name in ("state.json", "counties.json", "funnel.json"):
        assert (again / name).read_bytes() == (run / name).read_bytes()


def test_another_fitted_file_is_another_run(
    run: Path, data: Path, assumptions: Path, reg: dict[str, Path], tmp_path: Path
) -> None:
    other = write(reg, planted("12001", alpha=-1.0))
    folder = go(tmp_path, data, assumptions, other)
    assert folder.name != run.name
    more = _state(folder)[0]["bill"]["median"]
    assert more >= _state(run)[0]["bill"]["median"]


@pytest.mark.parametrize("metric", ["completions", "stock"])
def test_completions_and_stock_are_refused_before_anything_runs(
    data: Path, assumptions: Path, sha: str, tmp_path: Path, metric: str
) -> None:
    with pytest.raises(ValueError, match=r"not defined under the hazard \(D-1\.1\)"):
        go(tmp_path / "o", data, assumptions, sha, metric=metric)
    assert not (tmp_path / "o").exists()


def test_a_county_without_a_fitted_file_is_refused(
    data: Path, assumptions: Path, tmp_path: Path
) -> None:
    with pytest.raises(ValueError, match="fitted"):
        run_simulation(
            [11], SCENARIOS, tmp_path, draws=DRAWS, data=data,
            assumptions=assumptions,
        )  # fmt: skip


def test_a_missing_fitted_file_is_refused(
    data: Path, assumptions: Path, tmp_path: Path
) -> None:
    with pytest.raises(FileNotFoundError, match="no fitted-parameter file"):
        go(tmp_path, data, assumptions, "c" * 64)


def test_a_planted_file_is_refused_unless_asked(
    data: Path, assumptions: Path, sha: str, tmp_path: Path
) -> None:
    with pytest.raises(ValueError, match="planted"):
        go(tmp_path, data, assumptions, sha, allow_planted=False)


def test_a_draw_count_off_16_x_2_to_the_k_is_refused(
    data: Path, assumptions: Path, sha: str, tmp_path: Path
) -> None:
    with pytest.raises(ValueError, match="16 x 2"):
        go(tmp_path, data, assumptions, sha, draws=1000)


def test_reproduce_of_a_2_x_run_passes(run: Path, data: Path) -> None:
    reproduce(run / "manifest.json", data=data)


def test_reproduce_fails_when_the_fitted_file_is_gone(
    run: Path, data: Path, reg: dict[str, Path], sha: str, tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:  # fmt: skip
    empty = tmp_path / "none"
    empty.mkdir()
    monkeypatch.setattr(runs, "FITTED_DIR", empty)
    with pytest.raises(runs.ReproduceError, match="fitted"):
        reproduce(run / "manifest.json", data=data)


def test_permits_match_the_hazard_run_module(
    run: Path, data: Path, assumptions: Path, sha: str, tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:  # fmt: skip
    seen: list[Any] = []
    real = hazard_run.simulate

    def spy(*a: Any, **k: Any) -> Any:
        sim = real(*a, **k)
        seen.append(sim)
        return sim

    monkeypatch.setattr(hazard_run, "simulate", spy)
    shutil.rmtree(tmp_path, ignore_errors=True)
    go(tmp_path, data, assumptions, sha)
    (sim,) = seen
    assert sim.period_years == 5 and sim.permits.shape[1:] == (DRAWS, 1)
    assert np.isfinite(sim.permits).all()
