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
    # V20's full schema (merged 76d96a70): alpha per draw at the run's seed 7 and
    # 64 draws (16 x 4), one pooled shock sd, the one-county shares, a zero
    # new-plat line; every value planted, never real.
    return fitted.Fitted(
        county_fips=fips,
        alpha={fips: dict.fromkeys(CLASSES, alpha)},
        e_to_beta=[(0.0, 0.0), (0.5, 1.0), (1.0, 2.0)],
        shock_sd=0.2,
        shock_sd_label="estimate: planted, never real",
        shock_sd_by_class=[0.2] * len(CLASSES),
        shock_sd_by_class_label=fitted.SHOCK_BY_CLASS_LABEL,
        nb_k=dict.fromkeys(CLASSES, 0.1),
        upb=dict.fromkeys(CLASSES, 1.0),
        rho_y={"pooled": 0.0, "by_class": dict.fromkeys(CLASSES, 0.0)},
        methods={METHOD: "planted"},
        labels=["planted fixture, never real"],
        data_lock_sha="a" * 64,
        code_sha="b" * 40,
        planted=True,
        alpha_draws={fips: [[alpha] * len(CLASSES)] * DRAWS},
        draws_seed=7,
        draws_points=DRAWS // 16,
        shock_shares=[0.0, 0.0, 1.0],
        shock_shares_label=fitted.SHARES_ONE_COUNTY,
        fit_counties=[fips],
        new_plat_units_per_year=[0.0] * len(CLASSES),
        new_plat_label=fitted.NEW_PLAT_LABEL,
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
    # V20's schema carries alpha per draw, so the Jensen stand-in label is gone; the
    # one-county shares label is printed (the fallbacks: test_v21_newplat, params_of)
    assert fitted.SHARES_ONE_COUNTY in log
    assert "sensitivity bars come from the group Sobol job (V26)" in log


def test_the_run_log_lists_the_atom_count_of_every_county(run: Path) -> None:
    """D-2.6 (V25 row 33, 2026-11-23): the atoms are counted per county and the
    count is published with the stage timers; each count is the rows of that
    county's atom table."""
    import pyarrow.parquet as pq

    log = (run / "run.log").read_text(encoding="utf-8")
    line = next(x for x in log.splitlines() if x.startswith("atoms by county: "))
    listed = dict(
        (k, int(v)) for k, v in
        (x.split("=") for x in line.removeprefix("atoms by county: ").split(", "))
    )  # fmt: skip
    tables = sorted((run / "atoms").glob("*.parquet"))
    assert tables, "a 2.x run publishes its atom tables"
    want = {p.stem: pq.read_metadata(p).num_rows for p in tables}
    assert listed == want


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
    (sim,) = seen  # the beta sweep is its own job (run_sweep): one pass per run
    assert sim.period_years == 5 and sim.permits.shape[1:] == (DRAWS, 1)
    assert np.isfinite(sim.permits).all()


def test_the_run_reads_the_parcels_once_per_chunk(
    data: Path, assumptions: Path, sha: str, tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:  # fmt: skip
    from b2p import atoms

    def refuse(*a: Any, **k: Any) -> Any:
        raise AssertionError("run_atoms read the parcels a second time")

    monkeypatch.setattr(atoms, "read_parcels", refuse)
    go(tmp_path, data, assumptions, sha)


def test_atoms_from_the_chunk_table_equal_atoms_read_again(
    run: Path, data: Path
) -> None:
    from b2p.atoms import atom_table, run_atoms
    from b2p.pipeline import read_parcels

    det = next((run / "deterministic").iterdir())
    table = read_parcels(data, [11])
    a = atom_table(run_atoms(det, data).atoms)
    b = atom_table(run_atoms(det, data, table=table).atoms)
    assert a.equals(b)


# --- WP2: r_dev on the hazard path (benchmark 4, D-1.43) -------------------------


@pytest.fixture(scope="module")
def parking_run(
    data: Path, assumptions: Path, sha: str, reg: dict[str, Path],
    tmp_path_factory: pytest.TempPathFactory,
) -> Path:  # fmt: skip
    mp = pytest.MonkeyPatch()
    mp.setattr(runs, "FITTED_DIR", reg["dir"])
    mp.setattr(runs, "FITTED_PROTOCOL", (reg["protocol"], reg["sha"]))
    try:
        return run_simulation(
            [11], ["parking-benchmark"], tmp_path_factory.mktemp("park"),
            draws=DRAWS, seed=7, data=data, assumptions=assumptions,
            fitted={"12001": sha}, allow_planted=True,
        )  # fmt: skip
    finally:
        mp.undo()


def test_benchmark_4_atoms_carry_r_dev_terms(parking_run: Path, data: Path) -> None:
    from b2p.atoms import run_atoms

    det = next((parking_run / "deterministic").iterdir())
    found = run_atoms(det, data)
    assert found.atoms.rdev is not None
    sides = {(r.scenario, r.side) for r in found.rows}
    assert ("parking-benchmark", "bill") in sides


def test_r_dev_at_the_deterministic_quantile_reproduces_g(
    parking_run: Path, data: Path
) -> None:
    import dataclasses

    from b2p import hazard
    from b2p.atoms import run_atoms
    from test_hazard import _draws

    det = next((parking_run / "deterministic").iterdir())
    found = run_atoms(det, data)
    a = found.atoms
    rd = a.rdev
    assert rd is not None
    meta = json.loads((det / "parking-benchmark" / "rdev.json").read_text())
    lo, hi = np.asarray(meta["low"]), np.asarray(meta["high"])
    r0 = lo + meta["deterministic_quantile"] * (hi - lo)
    u = _draws(3, 16, 1)
    one = dataclasses.replace(
        u,
        cost=np.ones_like(u.cost), premium=np.ones(u.n), k=np.full(u.n, meta["k"]),
        r_dev=np.tile(r0, (u.n, 1)),
    )  # fmt: skip
    with_r = hazard.margins(a, one)
    without = hazard.margins(dataclasses.replace(a, rdev=None), one)
    ok = np.isfinite(without)
    if not ok.any():
        pytest.skip("the synthetic sample has no valid benchmark-4 slot (12 atoms, 0 "
                    "valid); the unit test in test_v21_rdev.py and the Alachua check "
                    "in the V21 report cover it")  # fmt: skip
    rel = np.abs(with_r[ok] - without[ok]) / np.maximum(np.abs(without[ok]), 1e-300)
    assert rel.max() <= 1e-12


def test_a_benchmark_4_run_draws_r_dev_and_finishes(parking_run: Path) -> None:
    (state,) = json.loads((parking_run / "state.json").read_text(encoding="utf-8"))
    assert state["scenario"] == "parking-benchmark"
    assert math.isfinite(state["median"])


# --- WP2 item 2: the ADU class on the 2.x path (D-1.41) --------------------------


def test_a_planted_run_writes_the_adu_class_in_its_own_file(run: Path) -> None:
    rows = json.loads((run / runs.ADU_FILE).read_text(encoding="utf-8"))
    assert {(r["scenario"], r["county_fips"]) for r in rows} == {
        ("fees-benchmark", "12001")
    }
    (row,) = rows
    assert row["units_basis"] == "ADUs built (most are not counted in Census permits)"
    assert row["label"] == "ADU response: estimate, not backtested"
    assert row["badge"] == "adu_response_estimate"
    assert row["no_estimate_reason"] is None and row["today"]["median"] > 0
    m = load_run_manifest(run / "manifest.json")
    assert runs.ADU_FILE in m.outputs
    log = (run / "run.log").read_text(encoding="utf-8")
    assert "planted ADU rate: uniform 0.002 to 0.02" in log


def test_without_adu_rate_a_run_publishes_no_adu_number(
    data: Path, assumptions: Path, sha: str, tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:  # fmt: skip
    """The real-run branch of adu_rate_of (no adu_rate registered): alpha_ADU stays
    -inf, every ADU row has the reason, the permits are unchanged."""
    monkeypatch.setattr(
        hazard_run, "adu_rate_of",
        lambda *a, **k: (None, [hazard_run.ADU_NOT_FITTED]),
    )  # fmt: skip
    folder = go(tmp_path, data, assumptions, sha)
    rows = json.loads((folder / runs.ADU_FILE).read_text(encoding="utf-8"))
    for r in rows:
        assert r["no_estimate_reason"] == hazard_run.ADU_NOT_FITTED
        assert r["median"] is None and r["bill"] is None and r["today"] is None
    log = (folder / "run.log").read_text(encoding="utf-8")
    assert hazard_run.ADU_NOT_FITTED in log


def test_the_adu_class_never_moves_the_permits(
    run: Path, data: Path, assumptions: Path, sha: str, tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:  # fmt: skip
    monkeypatch.setattr(
        hazard_run, "adu_rate_of",
        lambda *a, **k: (None, [hazard_run.ADU_NOT_FITTED]),
    )  # fmt: skip
    folder = go(tmp_path, data, assumptions, sha)
    for name in ("state.json", "counties.json"):
        a = json.loads((run / name).read_text(encoding="utf-8"))
        b = json.loads((folder / name).read_text(encoding="utf-8"))
        assert a == b, name


# --- WP2 item 3: the new-plat line (D-1.42) ----------------------------------------


def test_a_planted_run_writes_the_new_plat_line_at_zero_labelled(run: Path) -> None:
    rows = json.loads((run / runs.NEW_PLAT_FILE).read_text(encoding="utf-8"))
    (row,) = rows
    assert row["units"] == 0.0 and row["bill_minus_today"] == 0.0
    assert set(row["units_by_class"]) == set(CLASSES)
    assert row["units_basis"].startswith("homes on newly platted land")
    assert runs.NEW_PLAT_FILE in load_run_manifest(run / "manifest.json").outputs
    log = (run / "run.log").read_text(encoding="utf-8")
    assert hazard_run.NEW_PLAT_LABEL in log  # the file's own line, here 0 per class


# --- WP2 item 4: RQMC standard errors (D-4.7, FI-26) -------------------------------


def test_a_2x_run_writes_its_rqmc_standard_errors(run: Path) -> None:
    rows = json.loads((run / runs.SE_FILE).read_text(encoding="utf-8"))
    assert [(r["level"], r["county_fips"]) for r in rows] == [
        ("county", "12001"), ("state", None)
    ]  # fmt: skip
    for r in rows:
        assert r["n_draws"] == DRAWS
        assert r["se_mean"] is not None and r["se_mean"] >= 0
        assert r["se_p_gt0"] is not None
        assert r["quantile_se_label"].startswith("approximate")
    assert runs.SE_FILE in load_run_manifest(run / "manifest.json").outputs


# --- V21 WP3: a resumed 2.x run equals a fresh one (ARCH-14) -------------------------


def test_a_resumed_2x_run_equals_a_fresh_one(
    data: Path, assumptions: Path, sha: str, run: Path, tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:  # fmt: skip
    from b2p import checkpoint
    from test_v21_checkpoint import Stop, _count_builds, _raise, same_run

    with monkeypatch.context() as mp:
        mp.setattr(runs, "ceiling_bases", _raise)
        with pytest.raises(Stop):
            go(tmp_path, data, assumptions, sha)
    ck = next(tmp_path.glob(f"{checkpoint.PREFIX}*"))
    saved = checkpoint.read(ck, run.name, ["12001"])
    assert saved is not None and saved["atoms"] is not None  # the 2.x atom set
    calls = _count_builds(monkeypatch)
    resumed = go(tmp_path, data, assumptions, sha)
    assert calls == [] and resumed.name == run.name
    same_run(run, resumed)


# --- V21 3b: the beta sweep job (lead decision (c) + (a), 2026-11-16) ----------------


def test_a_2x_run_writes_no_sweep_itself(run: Path) -> None:
    """The run pays nothing for the sweep: it is its own job (b2p run sweep)."""
    assert not (run / runs.BETA_SWEEP_FILE).exists()
    assert runs.BETA_SWEEP_FILE not in load_run_manifest(run / "manifest.json").outputs


@pytest.fixture(scope="module")
def swept(run: Path, data: Path, reg: dict[str, Path]) -> Path:
    mp = pytest.MonkeyPatch()
    mp.setattr(runs, "FITTED_DIR", reg["dir"])
    mp.setattr(runs, "FITTED_PROTOCOL", (reg["protocol"], reg["sha"]))
    try:
        return runs.run_sweep(run, data)
    finally:
        mp.undo()


def test_the_sweep_job_writes_each_betas_band_beside_the_run(
    run: Path, swept: Path
) -> None:
    assert swept == runs.sweep_folder(run) and swept.parent == run.parent
    assert swept.name == f"{run.name}{runs.SWEEP_SUFFIX}"
    rows = json.loads((swept / runs.BETA_SWEEP_FILE).read_text(encoding="utf-8"))
    betas = sorted({r["beta"] for r in rows})
    assert len(betas) == hazard_run.PLANTED_SWEEP_POINTS
    assert {r["label"] for r in rows} == {hazard_run.SWEEP_PLANTED}
    meta = json.loads((swept / runs.SWEEP_MANIFEST).read_text(encoding="utf-8"))
    assert meta["run_id"] == run.name and meta["betas"] == betas
    assert meta["headline_beta"] is None  # the planted protocol has no beta rule


def test_the_sweep_is_found_and_a_second_call_reuses_it(
    run: Path, data: Path, swept: Path, reg: dict[str, Path]
) -> None:
    assert runs.sweep_of(run) == swept
    before = (swept / runs.BETA_SWEEP_FILE).read_bytes()
    again = runs.run_sweep(run, data)
    assert again == swept and (swept / runs.BETA_SWEEP_FILE).read_bytes() == before


def test_a_1x_run_has_no_sweep(tmp_path: Path, data: Path) -> None:
    from synth_store import write_illustrative_assumptions

    (data / "test-inputs").mkdir(exist_ok=True)
    s1 = write_illustrative_assumptions(data / "test-inputs" / "one.yaml")
    one = runs.run_simulation([11], SCENARIOS, tmp_path, draws=8, seed=1, data=data,
                              assumptions=s1)  # fmt: skip
    with pytest.raises(ValueError, match="1.x"):
        runs.run_sweep(one, data)
    assert runs.sweep_of(one) is None


def test_the_sweeps_headline_beta_row_equals_the_headline_exactly(
    data: Path, assumptions: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """With a registered beta rule (point 0), the sweep's beta-0 rows are the run's
    own state and county medians, byte for byte (lead condition 4)."""
    import hashlib

    from b2p import protocol

    path, sha_path = _protocol(tmp_path, 0.12)
    text = path.read_text(encoding="utf-8") + (
        f'beta_rule:\n  point: 0.0\n  sweep_points: 5\n  note: "{protocol.BETA_NOTE}"\n'
    )
    path.write_text(text, encoding="utf-8")
    digest = hashlib.sha256(protocol.canonical(text).encode("utf-8")).hexdigest()
    sha_path.write_text(f"{digest}  protocol.yaml\n", encoding="utf-8")
    monkeypatch.setattr(runs, "FITTED_DIR", tmp_path / "fitted")
    monkeypatch.setattr(runs, "FITTED_PROTOCOL", (path, sha_path))
    sha = fitted.write(planted("12001"), tmp_path / "fitted", path, sha_path).stem
    one = go(tmp_path / "runs", data, assumptions, sha.split("-")[1])
    swept = runs.run_sweep(one, data)
    rows = json.loads((swept / runs.BETA_SWEEP_FILE).read_text(encoding="utf-8"))
    meta = json.loads((swept / runs.SWEEP_MANIFEST).read_text(encoding="utf-8"))
    assert meta["headline_beta"] == 0.0
    state = {r["scenario"]: r for r in json.loads((one / "state.json").read_text())}
    county = {(r["scenario"], r["county_fips"]): r
              for r in json.loads((one / "counties.json").read_text())}  # fmt: skip
    zero = [r for r in rows if r["beta"] == 0.0]
    assert zero
    for r in zero:
        want = (
            state[r["scenario"]] if r["level"] == "state"
            else county[(r["scenario"], r["county_fips"])]
        )  # fmt: skip
        assert (r["median"], r["p10"], r["p90"]) == (
            want["median"],
            want["p10"],
            want["p90"],
        ), r


def test_b2p_run_sweep_writes_the_sweep_of_a_run_folder(
    run: Path, data: Path, reg: dict[str, Path], monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:  # fmt: skip
    from b2p import cli

    monkeypatch.setenv("B2P_DATA_DIR", str(data))
    assert cli.main(["run", "sweep", str(run)]) == 0
    out = capsys.readouterr().out
    assert str(runs.sweep_folder(run)) in out and "beta" in out
    assert runs.sweep_of(run) is not None
    assert cli.main(["run", "sweep", str(run.parent / ("0" * 64))]) != 0


def test_require_sweep_refuses_a_2x_run_without_its_sweep(
    tmp_path: Path, swept: Path, run: Path
) -> None:
    """Lead condition 2: the guard export, publish and report call."""
    runs.require_sweep(run)  # it has its sweep (the module's swept fixture)
    other = tmp_path / run.name  # the same run where no sweep sits beside it
    shutil.copytree(run, other)
    with pytest.raises(ValueError, match="b2p run sweep"):
        runs.require_sweep(other)


def test_b2p_run_simulate_takes_fitted_files_and_allow_planted(
    run: Path, data: Path, assumptions: Path, sha: str, tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str],
) -> None:  # fmt: skip
    """V21 3b: the CLI can start a 2.x run (the bench cases need it): --fitted
    FIPS=SHA per county, --allow-planted for a planted file (refused without)."""
    from b2p import cli

    monkeypatch.setenv("B2P_DATA_DIR", str(data))
    args = ["run", "simulate", "--counties", "11", "--scenarios", SCENARIOS[0],
            "--draws", str(DRAWS), "--seed", "7", "--out", str(tmp_path),
            "--assumptions", str(assumptions), "--fitted", f"12001={sha}"]  # fmt: skip
    assert cli.main(args) != 0  # planted, not allowed
    assert "planted" in capsys.readouterr().err
    assert cli.main([*args, "--allow-planted"]) == 0
    assert str(tmp_path / run.name) in capsys.readouterr().out
    with pytest.raises(SystemExit):
        cli.main([*args[:-2], "--fitted", "12001"])  # not FIPS=SHA


def test_a_fitted_file_of_another_data_lock_is_a_warning_not_a_refusal(
    run: Path,
) -> None:
    """Lead (V20-fit's real file): a fitted file fitted on another data.lock is
    recorded as a warning in the manifest (and RunDetail), never refused (the fit
    inputs are fit only). The planted fixture names data lock 'a' x 64."""
    m = load_run_manifest(run / "manifest.json")
    run_on = m.lock_sha or "no data lock"  # the sample store has no data.lock
    want = f"12001: fitted on data lock {'a' * 64}, run on {run_on}"
    assert m.warnings == [want]
    assert f"warning: {want}" in (run / "run.log").read_text(encoding="utf-8")


def test_a_fitted_file_of_the_runs_data_lock_gives_no_warning() -> None:
    from types import SimpleNamespace

    same = {"12001": SimpleNamespace(data_lock_sha="b" * 64)}
    assert runs.fit_lock_warnings(same, "b" * 64) == []
    other = {"12001": SimpleNamespace(data_lock_sha="c" * 64),
             "12003": SimpleNamespace(data_lock_sha="b" * 64)}  # fmt: skip
    assert runs.fit_lock_warnings(other, "b" * 64) == [
        f"12001: fitted on data lock {'c' * 64}, run on {'b' * 64}"
    ]
    assert runs.fit_lock_warnings(same, None) == [
        f"12001: fitted on data lock {'b' * 64}, run on no data lock"
    ]


# --- unfit classes are labelled; no NaN reaches any output (lead, V20-fit) ----------


def _unfit_file() -> fitted.Fitted:
    """The planted file with the 3-4 units class unfit (NaN) in all draws but one."""
    import dataclasses as dc

    f = planted("12001")
    rows = [list(r) for r in f.alpha_draws["12001"]]
    k = list(CLASSES).index("3-4 units")
    for i, r in enumerate(rows):
        if i != 0:
            r[k] = math.nan
    return dc.replace(f, alpha_draws={"12001": rows})


@pytest.fixture(scope="module")
def unfit_run(
    data: Path, assumptions: Path, reg: dict[str, Path],
    tmp_path_factory: pytest.TempPathFactory,
) -> Path:  # fmt: skip
    mp = pytest.MonkeyPatch()
    mp.setattr(runs, "FITTED_DIR", reg["dir"])
    mp.setattr(runs, "FITTED_PROTOCOL", (reg["protocol"], reg["sha"]))
    try:
        sha = write(reg, _unfit_file())
        one = go(tmp_path_factory.mktemp("unfit"), data, assumptions, sha)
        runs.run_sweep(one, data)
        return one
    finally:
        mp.undo()


def test_an_unfit_class_is_labelled_in_the_manifest_log_and_se(unfit_run: Path) -> None:
    want = "12001 3-4 units: no fit-year starts, adds 0 units in 63 of 64 draws"
    m = load_run_manifest(unfit_run / "manifest.json")
    assert m.fit_notes == [want]
    assert f"note: {want}" in (unfit_run / "run.log").read_text(encoding="utf-8")
    rows = json.loads((unfit_run / runs.SE_FILE).read_text(encoding="utf-8"))
    assert rows and all(r["fit_notes"] == [want] for r in rows)


def test_a_fully_fit_file_gives_no_fit_note(run: Path) -> None:
    assert load_run_manifest(run / "manifest.json").fit_notes == []


def _strict_json(text: str) -> object:
    def refuse(token: str) -> object:
        raise AssertionError(f"non-finite number {token} in output")

    return json.loads(text, parse_constant=refuse)


def test_no_nan_in_any_run_output(unfit_run: Path, run: Path) -> None:
    """Lead: no NaN anywhere in run outputs (manifest, results, se, ADU, new-plat,
    the per-draw outcomes and the beta sweep), also with an unfit class."""
    import pyarrow.parquet as pq

    sweep = runs.sweep_folder(unfit_run)
    for folder in (run, unfit_run, sweep):
        for p in sorted(folder.glob("*.json")):
            if p.name == "manifest.json":
                text = p.read_text(encoding="utf-8")
                assert "NaN" not in text.replace('"NaN"', ""), p
                continue
            _strict_json(p.read_text(encoding="utf-8"))
        for p in sorted(folder.glob("*.parquet")):
            t = pq.read_table(p)
            for name in t.column_names:
                col = t.column(name).to_numpy(zero_copy_only=False)
                if col.dtype.kind == "f":
                    assert not np.isnan(col).any(), (p.name, name)


# --- team lead decision 2026-11-22: demand-limited 2.x headlines ---------------------


def test_a_2x_run_says_whether_its_headline_is_demand_limited(run: Path) -> None:
    from b2p import aggregate

    (state,) = _state(run)
    share = state["ceiling_binds_share"]
    assert 0.0 <= share <= 1.0
    limited = share >= aggregate.DEMAND_LIMITED_DEFAULT  # the set's threshold (V30)
    assert state["demand_limited"] is limited
    assert (state["demand_limited_label"] is not None) is limited
    for k in ("uncapped_today", "uncapped_bill", "uncapped_delta"):
        band = state[k]
        assert band["p10"] <= band["median"] <= band["p90"], k
    m = load_run_manifest(run / "manifest.json")
    assert m.demand_limited is not None
    summary = m.demand_limited[SCENARIOS[0]]
    assert summary.ceiling_binds_share == share
    assert summary.demand_limited is limited
    assert summary.threshold == aggregate.DEMAND_LIMITED_DEFAULT
    # V30 config: the shipped set holds demand_limited_binding_share, so the run
    # reads it and prints no planted label (the fallback: test_v30_config_keys).
    assert summary.threshold_label is None
    log = (run / "run.log").read_text(encoding="utf-8")
    assert aggregate.DEMAND_LIMITED_PLANTED not in log
    se = json.loads((run / runs.SE_FILE).read_text(encoding="utf-8"))
    (se_state,) = [r for r in se if r["level"] == "state"]
    for k in aggregate.DEMAND_FIELDS:
        assert se_state[k] == state[k], k


def test_the_sweep_rows_carry_the_demand_fields(swept: Path) -> None:
    from b2p import aggregate

    rows = json.loads((swept / runs.BETA_SWEEP_FILE).read_text(encoding="utf-8"))
    for r in rows:
        assert r["ceiling_binds_share"] is not None
        assert r["uncapped_delta"] is not None
        assert set(aggregate.DEMAND_FIELDS) <= set(r)


def test_a_1x_run_writes_no_demand_field(tmp_path: Path, data: Path) -> None:
    from b2p import aggregate
    from synth_store import write_illustrative_assumptions

    (data / "test-inputs").mkdir(exist_ok=True)
    s1 = write_illustrative_assumptions(data / "test-inputs" / "one-d.yaml")
    one = runs.run_simulation([11], SCENARIOS, tmp_path, draws=8, seed=1, data=data,
                              assumptions=s1)  # fmt: skip
    for row in _state(one):
        assert not set(aggregate.DEMAND_FIELDS) & set(row)
    manifest = json.loads((one / "manifest.json").read_text(encoding="utf-8"))
    assert "demand_limited" not in manifest
    assert "builder_floor" not in manifest  # V30 G2: 1.x manifest bytes unchanged
    assert aggregate.DEMAND_LIMITED_PLANTED not in (one / "run.log").read_text()


def test_the_state_figure_carries_the_demand_label_and_the_uncapped_band(
    run: Path,
) -> None:
    from b2p import figure

    (state,) = _state(run)
    got = figure.answers_from_run(run)
    (f,) = [x.root for x in got.figures
            if x.root.level == "state" and x.root.scenario == SCENARIOS[0]]  # fmt: skip
    assert f.ceiling_binding is state["demand_limited"]
    assert (state["demand_limited_label"] in f.labels) is state["demand_limited"]
    line = figure.uncapped_line(
        state["uncapped_delta"], state["uncapped_bill"], state["uncapped_today"],
        figure.metric_unit("permits_authorized", 5),  # V28b: the run's metric unit
    )  # fmt: skip
    assert line in f.cannot_say
    assert line.startswith("uncapped supply potential (before the demand ceiling): ")


# V27 (fit_notes label in the static export, after V21's merge): a published 2.x run
# carries its fit notes in run.json, and publish refuses a 2.x run without its beta
# sweep (V21 lead condition 2). Planted runs only, never real.


def _published(tmp: Path, run: Path, with_sweep: bool) -> tuple[Path, Path]:
    ws = tmp / "workspace"
    folder = ws / "projects" / "a-bill"
    shutil.copytree(run, folder / "runs" / run.name)
    if with_sweep:
        shutil.copytree(
            runs.sweep_folder(run), runs.sweep_folder(folder / "runs" / run.name)
        )
    project = {"id": "a-bill", "title": "Planted", "label": "planted, never real",
               "published_run_id": run.name, "archived_run_ids": []}  # fmt: skip
    (folder / "project.json").write_text(json.dumps(project), encoding="utf-8")
    cfg = tmp / "publish.yaml"
    cfg.write_text("k: 5\n", encoding="utf-8")  # fixture k only
    return ws, cfg


def test_a_published_2x_run_carries_its_fit_notes(
    unfit_run: Path, tmp_path: Path
) -> None:
    from b2p.publish import RUN_FILE, RUNS_DIR, publish_site

    ws, cfg = _published(tmp_path, unfit_run, with_sweep=True)
    out = tmp_path / "site"
    publish_site(ws, out, cfg, allow_synthetic=True)
    payload = json.loads((out / RUNS_DIR / unfit_run.name / RUN_FILE).read_bytes())
    want = "12001 3-4 units: no fit-year starts, adds 0 units in 63 of 64 draws"
    assert payload["fit_notes"] == [want]
    assert load_run_manifest(unfit_run / "manifest.json").fit_notes == [want]


def test_a_fully_fit_run_publishes_an_empty_fit_notes_list(
    swept: Path, run: Path, tmp_path: Path
) -> None:
    from b2p.publish import RUN_FILE, RUNS_DIR, publish_site

    del swept  # the fixture writes run's sweep beside it
    ws, cfg = _published(tmp_path, run, with_sweep=True)
    out = tmp_path / "site"
    publish_site(ws, out, cfg, allow_synthetic=True)
    payload = json.loads((out / RUNS_DIR / run.name / RUN_FILE).read_bytes())
    assert payload["fit_notes"] == []


def test_publish_refuses_a_2x_run_without_its_beta_sweep(
    unfit_run: Path, tmp_path: Path
) -> None:
    from b2p.grid_export import ExportRefused
    from b2p.publish import publish_site

    ws, cfg = _published(tmp_path, unfit_run, with_sweep=False)
    out = tmp_path / "site"
    with pytest.raises(ExportRefused, match="b2p run sweep"):
        publish_site(ws, out, cfg, allow_synthetic=True)
    assert not out.exists()


def test_a_published_2x_run_carries_its_beta_sweep_bytes_unchanged(
    unfit_run: Path, tmp_path: Path
) -> None:
    # Lead decision 2026-11-22: the static site carries the "Sensitivity to beta"
    # table as runs/<run_id>/beta_sweep.json, the run's bytes, sha checked.
    import hashlib

    from b2p.publish import RUNS_DIR, publish_site

    ws, cfg = _published(tmp_path, unfit_run, with_sweep=True)
    out = tmp_path / "site"
    publish_site(ws, out, cfg, allow_synthetic=True)
    sweep = runs.sweep_folder(unfit_run)
    want = (sweep / runs.BETA_SWEEP_FILE).read_bytes()
    got = (out / RUNS_DIR / unfit_run.name / runs.BETA_SWEEP_FILE).read_bytes()
    assert got == want
    meta = json.loads((sweep / runs.SWEEP_MANIFEST).read_text(encoding="utf-8"))
    assert hashlib.sha256(got).hexdigest() == meta["beta_sweep_sha256"]


def test_a_tampered_beta_sweep_is_refused(unfit_run: Path, tmp_path: Path) -> None:
    from b2p.grid_export import ExportRefused
    from b2p.publish import publish_site

    ws, cfg = _published(tmp_path, unfit_run, with_sweep=True)
    copy = runs.sweep_folder(ws / "projects" / "a-bill" / "runs" / unfit_run.name)
    body = copy / runs.BETA_SWEEP_FILE
    body.write_bytes(body.read_bytes().replace(b"0", b"1", 1))
    out = tmp_path / "site"
    with pytest.raises(ExportRefused, match="b2p run sweep"):
        publish_site(ws, out, cfg, allow_synthetic=True)
    assert not out.exists()


def test_sweep_bytes_changed_after_the_guard_are_refused(
    unfit_run: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # The body is read once and its sha checked again, so bytes that change after
    # runs.require_sweep passed never go out (planted: the guard passes, then the
    # body differs from sweep.json's sha).
    from b2p.grid_export import ExportRefused
    from b2p.publish import publish_site

    ws, cfg = _published(tmp_path, unfit_run, with_sweep=True)
    copy = runs.sweep_folder(ws / "projects" / "a-bill" / "runs" / unfit_run.name)
    body = copy / runs.BETA_SWEEP_FILE
    body.write_bytes(body.read_bytes().replace(b"0", b"1", 1))
    monkeypatch.setattr(runs, "require_sweep", lambda run: None)
    out = tmp_path / "site"
    with pytest.raises(ExportRefused, match="does not match its sha"):
        publish_site(ws, out, cfg, allow_synthetic=True)
    assert not out.exists()


# Lead checker H1 on 8027c02: the beta sweep file must be a plain file inside its
# sweep folder; a linked sweep folder (as the publish bench makes) still publishes.


def test_a_beta_sweep_that_is_a_link_out_of_its_folder_is_refused(
    unfit_run: Path, tmp_path: Path
) -> None:
    from b2p.grid_export import ExportRefused
    from b2p.publish import publish_site

    ws, cfg = _published(tmp_path, unfit_run, with_sweep=True)
    copy = runs.sweep_folder(ws / "projects" / "a-bill" / "runs" / unfit_run.name)
    body = copy / runs.BETA_SWEEP_FILE
    outside = tmp_path / "outside-sweep.json"
    outside.write_bytes(body.read_bytes())  # same bytes: only the link check refuses
    body.unlink()
    body.symlink_to(outside)
    out = tmp_path / "site"
    with pytest.raises(ExportRefused, match="link or leaves"):
        publish_site(ws, out, cfg, allow_synthetic=True)
    assert not out.exists()


def test_a_linked_run_and_sweep_folder_still_publish(
    unfit_run: Path, tmp_path: Path
) -> None:
    from b2p.publish import RUNS_DIR, publish_site

    ws, cfg = _published(tmp_path, unfit_run, with_sweep=False)
    runs_dir = ws / "projects" / "a-bill" / "runs"
    shutil.rmtree(runs_dir / unfit_run.name)
    (runs_dir / unfit_run.name).symlink_to(unfit_run, target_is_directory=True)
    sweep = runs.sweep_folder(unfit_run)
    (runs_dir / sweep.name).symlink_to(sweep, target_is_directory=True)
    out = tmp_path / "site"
    publish_site(ws, out, cfg, allow_synthetic=True)
    sent = out / RUNS_DIR / unfit_run.name / runs.BETA_SWEEP_FILE
    assert sent.read_bytes() == (sweep / runs.BETA_SWEEP_FILE).read_bytes()


# V27 after V30's merge (lead H3): every 2.x run writes places_unit.json; publish ships
# it unchanged and refuses a 2.x run whose manifest does not list one.


def test_a_published_2x_run_carries_its_place_unit(
    unfit_run: Path, tmp_path: Path
) -> None:
    from b2p.publish import PLACES_UNIT_FILE, RUNS_DIR, publish_site

    ws, cfg = _published(tmp_path, unfit_run, with_sweep=True)
    out = tmp_path / "site"
    publish_site(ws, out, cfg, allow_synthetic=True)
    sent = (out / RUNS_DIR / unfit_run.name / PLACES_UNIT_FILE).read_bytes()
    assert sent == (unfit_run / PLACES_UNIT_FILE).read_bytes()


def test_a_2x_run_without_its_place_unit_is_refused(
    unfit_run: Path, tmp_path: Path
) -> None:
    from b2p.grid_export import ExportRefused
    from b2p.publish import PLACES_UNIT_FILE, publish_site

    ws, cfg = _published(tmp_path, unfit_run, with_sweep=True)
    path = ws / "projects" / "a-bill" / "runs" / unfit_run.name / "manifest.json"
    manifest = json.loads(path.read_bytes())
    del manifest["outputs"][PLACES_UNIT_FILE]
    path.write_text(json.dumps(manifest), encoding="utf-8")
    out = tmp_path / "site"
    with pytest.raises(ExportRefused, match="no place unit"):
        publish_site(ws, out, cfg, allow_synthetic=True)
    assert not out.exists()


def test_a_2x_run_records_that_it_computed_no_analysis(run: Path) -> None:
    # Session F7 (Q2, lead decision 2026-11-22): the manifest lists the registered
    # analyses the run computed; a 2.x run computes none (no tornado, no Sobol yet).
    assert load_run_manifest(run / "manifest.json").analyses == []


def test_an_identical_2_x_run_is_reused_not_refused(
    run: Path, data: Path, tmp_path: Path
) -> None:
    """V21 found on main 594ccd5 (lead, 2026-11-22): a 2.x run lists the place table
    and the atom files (atoms/*) as outputs, each with its sha256, but by design keeps
    no numeric fingerprint record for them, so verify_run_folder refused the run
    published again ("its numeric fingerprint lists other outputs"). Those outputs
    are still checked by their sha256; any other output without a record is still
    refused, and so is a fingerprint missing a record it should have."""
    import hashlib

    from b2p import numprint, reuse

    m = load_run_manifest(run / "manifest.json")
    assert m.run_hash is not None
    unprinted = sorted(set(m.outputs) - set(m.fingerprint["outputs"]))
    assert "places.parquet" in unprinted and any(
        k.startswith("atoms/") for k in unprinted
    ), unprinted
    reuse.verify_run_folder(run, m.run_hash, data)  # an identical run is reused

    def tampered(edit: Any) -> Path:
        copy = tmp_path / f"copy{len(list(tmp_path.iterdir()))}" / run.name
        shutil.copytree(run, copy)
        raw = json.loads((copy / "manifest.json").read_text(encoding="utf-8"))
        edit(copy, raw)
        raw["fingerprint"]["sha256"] = numprint.digest(raw["fingerprint"]["outputs"])
        (copy / "manifest.json").write_text(json.dumps(raw), encoding="utf-8")
        return copy

    def extra(copy: Path, raw: dict[str, Any]) -> None:  # an output of no known kind
        (copy / "extra.parquet").write_bytes(b"x")
        raw["outputs"]["extra.parquet"] = hashlib.sha256(b"x").hexdigest()

    def dropped(copy: Path, raw: dict[str, Any]) -> None:  # a printed output's record
        del raw["fingerprint"]["outputs"]["places_unit.json"]

    for edit in (extra, dropped):
        with pytest.raises(ValueError, match="lists other outputs"):
            reuse.verify_run_folder(tampered(edit), m.run_hash, data)
