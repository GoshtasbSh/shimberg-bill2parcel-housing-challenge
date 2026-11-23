# These tests check the lever points and grids (B10, B10b, D-4.5, D-4.12; V25 WP1 and
# WP3): a lever point is the run's own from-atoms simulation at one lever level, the
# same bytes from the release tables and from the live store's mapped tables (so a
# slider and a job agree), the default point is the run's own Figures, each lever has
# 3 to 5 levels, and a grid cache entry records the run_hash and lock_sha it was built
# from and is rebuilt when they differ. Session V25 made them; numbers are planted.
import json
from pathlib import Path
from typing import Any

import pytest
from b2p import figure, levers, livestore, vocab
from test_v21_run_v2 import (  # noqa: F401 (pytest fixtures)
    _class_baseline,
    _fitted_paths,
    assumptions,
    data,
    parking_run,
    reg,
    run,
    sha,
)


def _answers(body: bytes) -> Any:
    return json.loads(body)["answers"]


def _results(body: bytes) -> Any:
    """What a point publishes: the Figures and the ADU rows (the planted sample has
    ADU options only, so a lever moves the ADU rows, the Figures stay 0)."""
    point = json.loads(body)
    return point["answers"], point["adu"]


def test_every_lever_has_3_to_5_levels_with_its_default_among_them() -> None:
    table = levers.load_levers()
    assert sorted(table) == sorted(levers.LEVER_IDS)
    assert len(table) == 5
    for lever in table.values():
        assert 3 <= len(lever.levels) <= 5, lever
        assert lever.default in lever.levels, lever
        assert list(lever.levels) == sorted(set(lever.levels)), lever
        assert lever.source, lever


def test_the_default_point_is_the_runs_own_figures(
    run: Path,  # noqa: F811
    data: Path,  # noqa: F811
) -> None:
    want = json.loads(figure.answers_from_run(run).model_dump_json())
    for fig in want["figures"]:  # a point adds the no-feedback line (D-3.2, G142)
        fig["cannot_say"].append(vocab.label("terms", "no_feedback"))
    adu = json.loads((run / "adu.json").read_text(encoding="utf-8"))
    for lever in levers.load_levers().values():
        if lever.id == "r_dev":
            continue  # the plain run has no developer parking terms
        body = levers.evaluate_point(run, lever.id, lever.default, data=data)
        assert _results(body) == (want, adu), lever.id


def test_a_point_is_byte_equal_from_release_and_live_tables(
    run: Path,  # noqa: F811
    data: Path,  # noqa: F811
) -> None:
    store = livestore.LiveStore()
    tables = store.open(run).tables
    for lever_id, level in (("cost_scale", 1.2), ("fee_multiplier", 2.0)):
        job = levers.evaluate_point(run, lever_id, level, data=data)
        live = levers.evaluate_point(run, lever_id, level, data=data, tables=tables)
        assert live == job


def test_a_cost_point_changes_the_bill_and_records_the_run(
    run: Path,  # noqa: F811
    data: Path,  # noqa: F811
) -> None:
    base = levers.evaluate_point(run, "cost_scale", 1.0, data=data)
    dear = levers.evaluate_point(run, "cost_scale", 1.2, data=data)
    assert _results(base) != _results(dear)
    point = json.loads(dear)
    m = json.loads((run / "manifest.json").read_text(encoding="utf-8"))
    assert (point["run_hash"], point["lock_sha"]) == (m["run_hash"], m["lock_sha"])
    assert (point["lever"], point["level"]) == ("cost_scale", 1.2)
    assert "synthetic" not in point


def test_a_level_outside_the_range_or_off_the_beta_sweep_is_refused(
    run: Path,  # noqa: F811
    data: Path,  # noqa: F811
) -> None:
    """V25 walk (2026-11-23): a continuous lever takes any level inside its range;
    beta_quantile only its registered sweep positions."""
    with pytest.raises(ValueError, match="not a level of cost_scale: from 0.8 to 1.2"):
        levers.evaluate_point(run, "cost_scale", 1.3, data=data)
    with pytest.raises(ValueError, match="not a level of beta_quantile: one of"):
        levers.evaluate_point(run, "beta_quantile", 0.1, data=data)
    table = levers.load_levers()
    assert levers.level_ok(table["cost_scale"], 1.17)
    assert levers.level_ok(table["r_dev"], 0.6)
    assert not levers.level_ok(table["beta_quantile"], 0.1)
    assert not levers.level_ok(table["fee_multiplier"], float("nan"))
    with pytest.raises(ValueError, match="unknown lever"):
        levers.evaluate_point(run, "height", 1.0, data=data)


def test_r_dev_points_move_a_parking_run_and_are_refused_without_parking(
    run: Path,  # noqa: F811
    parking_run: Path,  # noqa: F811
    data: Path,  # noqa: F811
) -> None:
    lever = levers.load_levers()["r_dev"]
    low = levers.evaluate_point(parking_run, "r_dev", lever.levels[0], data=data)
    high = levers.evaluate_point(parking_run, "r_dev", lever.levels[-1], data=data)
    assert _results(low) != _results(high)
    with pytest.raises(ValueError, match="no developer parking"):
        levers.evaluate_point(run, "r_dev", lever.levels[0], data=data)


def test_beta_points_move_the_bill(
    run: Path,  # noqa: F811
    data: Path,  # noqa: F811
) -> None:
    lever = levers.load_levers()["beta_quantile"]
    low = levers.evaluate_point(run, "beta_quantile", lever.levels[0], data=data)
    high = levers.evaluate_point(run, "beta_quantile", lever.levels[-1], data=data)
    assert _results(low) != _results(high)


def test_a_synthetic_point_and_grid_are_stamped(
    run: Path,  # noqa: F811
    data: Path,  # noqa: F811
    tmp_path: Path,
) -> None:
    body = levers.evaluate_point(run, "cost_scale", 1.2, data=data, synthetic=True)
    assert json.loads(body)["synthetic"] is True
    path = levers.grid(run, "fee_multiplier", data=data, synthetic=True)
    entry = json.loads(path.read_text(encoding="utf-8"))
    assert entry["synthetic"] is True
    assert all(p["synthetic"] is True for p in entry["points"])


def test_a_grid_is_cached_by_run_hash_and_rebuilt_on_a_lock_change(
    run: Path,  # noqa: F811
    data: Path,  # noqa: F811
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    path = levers.grid(run, "rent_scale", data=data)
    entry = json.loads(path.read_text(encoding="utf-8"))
    m = json.loads((run / "manifest.json").read_text(encoding="utf-8"))
    assert (entry["run_hash"], entry["lock_sha"]) == (m["run_hash"], m["lock_sha"])
    lever = levers.load_levers()["rent_scale"]
    assert [p["level"] for p in entry["points"]] == list(lever.levels)
    for p in entry["points"]:  # each grid point is the point a job makes
        job = levers.evaluate_point(run, "rent_scale", p["level"], data=data)
        assert json.loads(job) == p
    calls: list[float] = []
    real = levers.evaluate_point

    def counted(*a: Any, **k: Any) -> bytes:
        calls.append(a[2])
        return real(*a, **k)

    monkeypatch.setattr(levers, "evaluate_point", counted)
    assert levers.grid(run, "rent_scale", data=data) == path
    assert calls == [], "a matching cache entry is read, not rebuilt"
    entry["lock_sha"] = "0" * 64
    path.write_text(json.dumps(entry), encoding="utf-8")
    levers.grid(run, "rent_scale", data=data)
    assert calls == list(lever.levels), "another lock's entry is purged and rebuilt"
    again = json.loads(path.read_text(encoding="utf-8"))
    assert again["lock_sha"] == m["lock_sha"]


def test_bake_saves_each_point_with_the_bytes_evaluate_point_gives(
    run: Path,  # noqa: F811
    data: Path,  # noqa: F811
) -> None:
    """The pre-bake (lead decision 2026-11-22): one atoms load, every registered
    point saved under <run>/levers/points/, each the bytes a slider or a job gives; a
    lever the run lacks is refused and named; a second bake keeps every saved point."""
    report = levers.bake(run, data=data, lever_ids=("rent_scale", "r_dev"))
    lever = levers.load_levers()["rent_scale"]
    assert report["made"] == len(lever.levels) + 1  # and the r_dev default
    assert report["kept"] == 0
    assert "no developer parking" in report["refused"]["r_dev"]
    for level in lever.levels:
        path = levers.point_file(run, "rent_scale", level)
        assert path.read_bytes() == levers.evaluate_point(
            run, "rent_scale", level, data=data
        )
    r_dev = levers.load_levers()["r_dev"]
    saved = sorted(p.name for p in (run / levers.POINTS_DIR / "r_dev").iterdir())
    assert saved == [f"{r_dev.default!r}.json"], "only the run itself is saved"
    again = levers.bake(run, data=data, lever_ids=("rent_scale",))
    assert (again["made"], again["kept"]) == (0, len(lever.levels))


def test_bake_of_every_lever_names_each_point_by_its_level(
    run: Path,  # noqa: F811
) -> None:
    path = levers.point_file(run, "fee_multiplier", 2.0)
    assert path == run / "levers" / "points" / "fee_multiplier" / "2.0.json"
    with pytest.raises(ValueError, match="unknown lever"):
        levers.bake(run, lever_ids=("height",))


def _copy(run: Path, tmp: Path) -> Path:  # noqa: F811
    import shutil

    out = tmp / run.name
    shutil.copytree(run, out)
    shutil.rmtree(out / levers.GRID_DIR, ignore_errors=True)
    return out


def test_a_saved_point_of_another_levers_file_is_made_again(
    run: Path,  # noqa: F811
    data: Path,  # noqa: F811
    tmp_path: Path,
) -> None:
    """Checker A1 (2026-11-22): a saved point is keyed on the run, its data.lock and
    the levers file sha; after an edit of levers.yaml a re-bake makes every point
    again, so a saved point always equals evaluate_point."""
    import yaml

    mine = _copy(run, tmp_path)
    first = levers.bake(mine, data=data, lever_ids=("rent_scale",))
    n = len(levers.load_levers()["rent_scale"].levels)
    assert (first["made"], first["kept"]) == (n, 0)
    raw = yaml.safe_load(levers.LEVERS_FILE.read_text(encoding="utf-8"))
    raw["levers"]["rent_scale"]["default"] = raw["levers"]["rent_scale"]["levels"][0]
    edited = tmp_path / "levers.yaml"
    edited.write_text(yaml.safe_dump(raw, sort_keys=False), encoding="utf-8")
    again = levers.bake(mine, data=data, lever_ids=("rent_scale",), levers_file=edited)
    assert (again["made"], again["kept"]) == (n, 0), "stale points are made again"
    for level in levers.load_levers(edited)["rent_scale"].levels:
        saved = levers.saved_point(mine, "rent_scale", level, levers_file=edited)
        assert saved == levers.evaluate_point(
            mine, "rent_scale", level, data=data, levers_file=edited
        )
    assert levers.saved_point(mine, "rent_scale", 1.0) is None, "other file: stale"
    assert levers.saved_point(mine, "rent_scale", 1.0, synthetic=True,
                              levers_file=edited) is None  # fmt: skip


def test_a_rebake_loads_no_atoms_and_keeps_the_recorded_refusals(
    run: Path,  # noqa: F811
    data: Path,  # noqa: F811
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Checker A3, M15 (2026-11-22): the atoms are loaded once per bake and only for
    a missing point; a lever the run lacks is recorded, so a re-bake neither retries
    its points nor loads the atoms, and still names it."""
    from b2p import runs

    mine = _copy(run, tmp_path)
    loads: list[Any] = []
    real = runs.load_atoms_run

    def counted(*a: Any, **k: Any) -> Any:
        loads.append(a)
        return real(*a, **k)

    monkeypatch.setattr(runs, "load_atoms_run", counted)
    first = levers.bake(mine, data=data, lever_ids=("rent_scale", "r_dev"))
    assert len(loads) == 1, "one atoms load for every missing point"
    assert "no developer parking" in first["refused"]["r_dev"]
    again = levers.bake(mine, data=data, lever_ids=("rent_scale", "r_dev"))
    assert len(loads) == 1, "nothing missing: no atoms load"
    assert again["made"] == 0 and again["kept"] == first["made"]
    assert again["refused"] == first["refused"]


def test_the_r_dev_level_is_its_quantile_of_each_class_range() -> None:
    """Checker M16 (2026-11-22): level q puts every draw at lo + q (hi - lo) of each
    class's registered r_dev range, so 0 is the low end and 1 the high end."""
    import dataclasses
    from types import SimpleNamespace

    import numpy as np
    from b2p import runs
    from test_hazard import _draws

    u = _draws(3, 16, 1)
    lo, hi = [0.5, 0.5, 0.6, 0.7, 0.0], [1.0, 1.0, 0.9, 0.8, 1.0]
    u = dataclasses.replace(u, r_dev=np.zeros((u.n, len(lo))))
    hz = SimpleNamespace(hd=SimpleNamespace(u=u))
    for q in (0.0, 0.25, 1.0):
        got = runs._point_draws(hz, ["12001"], (lo, hi), runs.LeverPoint(r_dev_q=q))
        want = np.asarray(lo) + q * (np.asarray(hi) - np.asarray(lo))
        assert np.array_equal(got.r_dev, np.tile(want, (u.n, 1))), q


def test_minus_zero_names_the_zero_point_with_the_same_bytes(
    run: Path,  # noqa: F811
    data: Path,  # noqa: F811
) -> None:
    """Checker re-check (2026-11-22): -0.0 and 0.0 are one level: one file, one body."""
    assert levers.point_file(run, "beta_quantile", -0.0) == levers.point_file(
        run, "beta_quantile", 0.0
    )
    assert levers.evaluate_point(run, "beta_quantile", -0.0, data=data) == (
        levers.evaluate_point(run, "beta_quantile", 0.0, data=data)
    )


def test_a_saved_point_of_another_data_lock_is_stale(
    run: Path,  # noqa: F811
    data: Path,  # noqa: F811
    tmp_path: Path,
) -> None:
    """Checker re-check M (2026-11-22): a saved point records the run's lock_sha; a
    run whose data.lock changed reads it as stale."""
    mine = _copy(run, tmp_path)
    levers.bake(mine, data=data, lever_ids=("rent_scale",))
    assert levers.saved_point(mine, "rent_scale", 1.0) is not None
    manifest = json.loads((mine / "manifest.json").read_text(encoding="utf-8"))
    manifest["lock_sha"] = "d" * 64
    (mine / "manifest.json").write_text(json.dumps(manifest), encoding="utf-8")
    assert levers.saved_point(mine, "rent_scale", 1.0) is None


NO_FEEDBACK = (
    "holds rents, land prices and the permit trend fixed: no price or demand feedback"
)


def test_every_point_figure_says_it_has_no_price_or_demand_feedback(
    run: Path,  # noqa: F811
    data: Path,  # noqa: F811
    tmp_path: Path,
) -> None:
    """Lead decision (2026-11-22, D-3.2, G142): a lever point moves one input and
    re-runs the model with rents, land prices and the permit trend held, so every
    Figure of a point, made now or read back saved, says so in its cannot_say. The
    words are the engine's vocab term, so they travel with the numbers into saved
    points and the static export."""
    assert vocab.label("terms", "no_feedback") == NO_FEEDBACK
    mine = _copy(run, tmp_path)
    made = json.loads(levers.evaluate_point(mine, "cost_scale", 1.2, data=data))
    figs = made["answers"]["figures"]
    assert figs and all(NO_FEEDBACK in f["cannot_say"] for f in figs)
    levers.bake(mine, data=data, lever_ids=("cost_scale",))
    for level in levers.load_levers()["cost_scale"].levels:
        saved = levers.saved_point(mine, "cost_scale", level)
        assert saved is not None, level
        figs = json.loads(saved)["answers"]["figures"]
        assert figs and all(f["cannot_say"].count(NO_FEEDBACK) == 1 for f in figs)


def test_a_saved_point_of_an_older_point_schema_is_made_again(
    run: Path,  # noqa: F811
    data: Path,  # noqa: F811
    tmp_path: Path,
) -> None:
    """Lead (2026-11-22): the no-feedback line changed what a point holds, so a point
    saved under the older schema (b2p.lever_point/2, same run, data.lock and levers
    file) is stale: it is never served and the bake makes it again."""
    mine = _copy(run, tmp_path)
    levers.bake(mine, data=data, lever_ids=("cost_scale",))
    path = levers.point_file(mine, "cost_scale", 1.2)
    old = json.loads(path.read_text(encoding="utf-8"))
    old["schema"] = "b2p.lever_point/2"
    path.write_text(json.dumps(old), encoding="utf-8")
    assert levers.saved_point(mine, "cost_scale", 1.2) is None
    report = levers.bake(mine, data=data, lever_ids=("cost_scale",))
    assert report["made"] == 1
    assert (
        json.loads(levers.saved_point(mine, "cost_scale", 1.2) or b"{}")["schema"]
        == levers.POINT_SCHEMA
    )
