"""Tests of the lever and clause export of the judged static site (V27 WP1c, D-4.12,
D-3.1; V25 WP3 part 6 file contract): a 2.x run's baked lever points and finished
clause levels go out unchanged beside run.json, with an index of the exact
pre-computed points, and a point or level that does not belong to the run is refused.
Session V27 made them, before the code; every number is planted (the V21 synthetic
2.x run), never real."""

from __future__ import annotations

import json
import shutil
from pathlib import Path

import pytest
from b2p import clauses, levers, runs
from b2p.grid_export import ExportRefused, dumps
from b2p.publish import RUN_FILE, RUNS_DIR, publish_site
from test_v21_run_v2 import (  # noqa: F401 (pytest fixtures)
    _class_baseline,
    _fitted_paths,
    _published,
    assumptions,
    data,
    reg,
    run,
    sha,
    swept,
)

BAKED = ("rent_scale", "fee_multiplier")


@pytest.fixture(scope="module")
def baked(
    run: Path,  # noqa: F811
    swept: Path,  # noqa: F811
    data: Path,  # noqa: F811
    reg: dict[str, Path],  # noqa: F811
    tmp_path_factory: pytest.TempPathFactory,
) -> Path:
    """A copy of the swept planted 2.x run with two levers baked (the module fixture
    patches the planted fitted paths itself, as the V21 fixtures do)."""
    base = tmp_path_factory.mktemp("baked")
    copy = base / run.name
    shutil.copytree(run, copy)
    shutil.copytree(swept, runs.sweep_folder(copy))
    mp = pytest.MonkeyPatch()
    mp.setattr(runs, "FITTED_DIR", reg["dir"])
    mp.setattr(runs, "FITTED_PROTOCOL", (reg["protocol"], reg["sha"]))
    try:
        levers.bake(copy, data=data, lever_ids=BAKED)
    finally:
        mp.undo()
    return copy


def _site(tmp: Path, src: Path) -> tuple[Path, Path, Path]:
    ws, cfg = _published(tmp, src, with_sweep=True)
    return ws, cfg, ws / "projects" / "a-bill" / "runs" / src.name


def _point_files(folder: Path) -> dict[str, bytes]:
    return {
        f"levers/{p.parent.name}/{p.name}": p.read_bytes()
        for p in sorted((folder / levers.POINTS_DIR).glob("*/*.json"))
    }


def test_baked_points_go_out_byte_for_byte_with_their_index(
    baked: Path, tmp_path: Path
) -> None:
    ws, cfg, _ = _site(tmp_path, baked)
    out = tmp_path / "site"
    publish_site(ws, out, cfg)
    folder = out / RUNS_DIR / baked.name
    want = _point_files(baked)
    assert want, "the fixture baked points"
    for name, body in want.items():
        assert (folder / name).read_bytes() == body
    index = json.loads((folder / "levers.json").read_bytes())
    table = levers.load_levers()
    assert index["run_hash"] == baked.name
    assert index["note"] == "exact pre-computed points; other values need the workbench"
    assert [x["lever"] for x in index["levers"]] == sorted(BAKED)
    for x in index["levers"]:
        assert x["levels"] == list(table[x["lever"]].levels)  # every level baked
        assert x["default"] == table[x["lever"]].default
    listed = json.loads((out / "publish.json").read_bytes())["runs"][0]["files"]
    assert set(want) | {"levers.json"} <= set(listed)


def test_the_default_point_holds_the_published_job_figures(
    baked: Path, tmp_path: Path
) -> None:
    # The V27 checker gate "grid point == job Figure byte-equal": at the run's own
    # level a point's Figures are the job's Figures as run.json publishes them.
    ws, cfg, _ = _site(tmp_path, baked)
    out = tmp_path / "site"
    publish_site(ws, out, cfg)
    folder = out / RUNS_DIR / baked.name
    published = json.loads((folder / RUN_FILE).read_bytes())["figures"]
    lever = levers.load_levers()["rent_scale"]
    point = json.loads(
        (folder / f"levers/rent_scale/{lever.default!r}.json").read_bytes()
    )
    assert [dumps(f) for f in point["answers"]["figures"]] == [
        dumps(f) for f in published
    ]


def test_a_run_without_baked_points_ships_no_lever_files(
    run: Path,  # noqa: F811
    swept: Path,  # noqa: F811
    tmp_path: Path,
) -> None:
    ws, cfg, _ = _site(tmp_path, run)
    out = tmp_path / "site"
    publish_site(ws, out, cfg)
    folder = out / RUNS_DIR / run.name
    assert not (folder / "levers.json").exists() and not (folder / "levers").exists()


@pytest.mark.parametrize("damage", ["other-run", "unregistered", "link", "not-json"])
def test_a_point_that_is_not_the_runs_is_refused(
    baked: Path, tmp_path: Path, damage: str
) -> None:
    ws, cfg, copy = _site(tmp_path, baked)
    lever = levers.load_levers()["rent_scale"]
    path = levers.point_file(copy, "rent_scale", lever.levels[0])
    body = json.loads(path.read_bytes())
    if damage == "other-run":
        body["run_hash"] = "f" * 64
        path.write_bytes(dumps(body))
    elif damage == "unregistered":
        shutil.copy(path, path.with_name("0.123.json"))
    elif damage == "link":
        outside = tmp_path / "outside.json"
        outside.write_bytes(path.read_bytes())
        path.unlink()
        path.symlink_to(outside)
    else:
        path.write_text("{not json", encoding="utf-8")
    out = tmp_path / "site"
    with pytest.raises(ExportRefused, match="lever point"):
        publish_site(ws, out, cfg)
    assert not out.exists()


# Clause levels (D-3.1, B10b): <run>/amendments/<rule>/<level>/ with amendment.json
# written last; figure.json goes out as clauses/<rule>/<level>.json.


def _band(v: float) -> clauses.Band:
    return clauses.Band(median=v, p10=v, p90=v, mean=v, p_gt0=None)


def _amendment(base: Path, rule: str, level: float, finished: bool = True) -> bytes:
    folder = base / "amendments" / rule / f"{float(level)!r}"
    folder.mkdir(parents=True)
    fig = clauses.AmendedFigure(
        base_run_id=base.name, base_run_hash=base.name, scenario="fees-benchmark",
        rule_id=rule, field="fee_share", level=level, default=0.5,
        rules_hash="c" * 64, affected=["12001"], reran=["12001"], n_draws=64,
        units_basis="planted", change_basis="planted", labels=["planted, never real"],
        rows=[clauses.AmendedRow(county_fips="12001", **{k: _band(0.0) for k in (
            "today", "bill", "amended", "bill_change", "amended_change",
            "amended_vs_bill")})],
    )  # fmt: skip
    body = fig.model_dump_json(by_alias=True).encode()
    (folder / "figure.json").write_bytes(body)
    if finished:
        record = {
            "schema": "b2p.amendment/1", "base_run_id": base.name,
            "base_run_hash": base.name, "rule_id": rule, "level": level,
            "rules_hash": "c" * 64, "counties": [11], "affected": [11],
            "run_id": "d" * 64,
        }  # fmt: skip
        (folder / "amendment.json").write_text(json.dumps(record), encoding="utf-8")
    return body


def test_finished_clause_levels_go_out_with_their_index(
    run: Path,  # noqa: F811
    swept: Path,  # noqa: F811
    tmp_path: Path,
) -> None:
    ws, cfg, copy = _site(tmp_path, run)
    a = _amendment(copy, "fee-cut", 0.25)
    b = _amendment(copy, "fee-cut", 0.75)
    _amendment(copy, "fee-cut", 1.0, finished=False)  # no amendment.json: skipped
    out = tmp_path / "site"
    publish_site(ws, out, cfg)
    folder = out / RUNS_DIR / run.name
    assert (folder / "clauses/fee-cut/0.25.json").read_bytes() == a
    assert (folder / "clauses/fee-cut/0.75.json").read_bytes() == b
    assert not (folder / "clauses/fee-cut/1.0.json").exists()
    index = json.loads((folder / "clauses.json").read_bytes())
    assert index["run_hash"] == run.name
    assert index["clauses"] == [
        {"rule_id": "fee-cut", "field": "fee_share", "default": 0.5,
         "levels": [0.25, 0.75], "affected": ["12001"]},
    ]  # fmt: skip


@pytest.mark.parametrize(
    "damage", ["other-base", "level-mismatch", "bad-figure", "folder-name"]
)
def test_a_clause_level_that_is_not_the_runs_is_refused(
    run: Path,  # noqa: F811
    swept: Path,  # noqa: F811
    tmp_path: Path,
    damage: str,
) -> None:
    ws, cfg, copy = _site(tmp_path, run)
    _amendment(copy, "fee-cut", 0.25)
    folder = copy / "amendments" / "fee-cut" / "0.25"
    if damage == "other-base":
        rec = json.loads((folder / "amendment.json").read_bytes())
        rec["base_run_hash"] = "e" * 64
        (folder / "amendment.json").write_text(json.dumps(rec), encoding="utf-8")
    elif damage == "level-mismatch":
        fig = json.loads((folder / "figure.json").read_bytes())
        fig["level"] = 0.5
        (folder / "figure.json").write_text(json.dumps(fig), encoding="utf-8")
    elif (
        damage == "folder-name"
    ):  # record and Figure agree, the folder says another level
        folder.rename(folder.with_name("0.250"))
    else:
        (folder / "figure.json").write_text('{"schema": "x"}', encoding="utf-8")
    out = tmp_path / "site"
    with pytest.raises(ExportRefused, match="clause level"):
        publish_site(ws, out, cfg)
    assert not out.exists()
