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
from b2p import figure, levers, livestore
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


def test_a_level_that_is_not_registered_is_refused(
    run: Path,  # noqa: F811
    data: Path,  # noqa: F811
) -> None:
    with pytest.raises(ValueError, match="not a registered level"):
        levers.evaluate_point(run, "cost_scale", 1.17, data=data)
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
