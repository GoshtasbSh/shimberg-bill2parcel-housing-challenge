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
    publish_site(ws, out, cfg, allow_synthetic=True)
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
    publish_site(ws, out, cfg, allow_synthetic=True)
    folder = out / RUNS_DIR / baked.name
    published = json.loads((folder / RUN_FILE).read_bytes())["figures"]
    lever = levers.load_levers()["rent_scale"]
    point = json.loads(
        (folder / f"levers/rent_scale/{lever.default!r}.json").read_bytes()
    )
    # V25 (lead decision 2026-11-22, G142): a point's Figures add the no-feedback
    # line to cannot_say; otherwise they are the job's Figures byte for byte.
    from b2p import vocab

    line = vocab.label("terms", "no_feedback")
    want = [{**f, "cannot_say": [*f["cannot_say"], line]} for f in published]
    assert [dumps(f) for f in point["answers"]["figures"]] == [dumps(f) for f in want]


def test_a_run_without_baked_points_ships_no_lever_files(
    run: Path,  # noqa: F811
    swept: Path,  # noqa: F811
    tmp_path: Path,
) -> None:
    ws, cfg, _ = _site(tmp_path, run)
    out = tmp_path / "site"
    publish_site(ws, out, cfg, allow_synthetic=True)
    folder = out / RUNS_DIR / run.name
    assert not (folder / "levers.json").exists() and not (folder / "levers").exists()


@pytest.mark.parametrize(
    "damage",
    ["other-run", "unregistered", "link", "not-json", "level-vs-name",
     "lever-vs-folder", "lever-dir-link", "lever-dir-file", "level-dir",
     "answers-other-run"],
)  # fmt: skip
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
    elif damage == "not-json":
        path.write_text("{not json", encoding="utf-8")
    elif damage == "level-vs-name":  # checker P2: the body names another level
        body["level"] = lever.levels[1]
        path.write_bytes(dumps(body))
    elif damage == "lever-vs-folder":  # checker P3: the body names another lever
        body["lever"] = "fee_multiplier"
        path.write_bytes(dumps(body))
    elif damage == "lever-dir-link":  # checker P4: the lever folder is a link
        outside = tmp_path / "outside-lever"
        path.parent.rename(outside)
        path.parent.symlink_to(outside)
    elif damage == "lever-dir-file":  # checker P4: the lever "folder" is a file
        shutil.rmtree(path.parent)
        path.parent.write_text("x", encoding="utf-8")
    elif damage == "level-dir":  # a directory named <level>.json
        path.unlink()
        path.mkdir()
    else:  # the point's answers are another run's (exporter J10 twin)
        body["answers"]["run_hash"] = "f" * 64
        path.write_bytes(dumps(body))
    out = tmp_path / "site"
    with pytest.raises(ExportRefused, match="lever point"):
        publish_site(ws, out, cfg, allow_synthetic=True)
    assert not out.exists()


def _index(out: Path, run_id: str) -> dict[str, list[float]]:
    path = out / RUNS_DIR / run_id / "levers.json"
    if not path.exists():
        return {}
    return {x["lever"]: x["levels"] for x in json.loads(path.read_bytes())["levers"]}


def _listed(out: Path) -> set[str]:
    return set(json.loads((out / "publish.json").read_bytes())["runs"][0]["files"])


def test_a_partial_bake_lists_only_its_baked_levels(
    baked: Path, tmp_path: Path
) -> None:
    # checker P7: a level never baked (or lost) is not in the index, nor on the site
    ws, cfg, copy = _site(tmp_path, baked)
    lever = levers.load_levers()["rent_scale"]
    levers.point_file(copy, "rent_scale", lever.levels[0]).unlink()
    out = tmp_path / "site"
    publish_site(ws, out, cfg, allow_synthetic=True)
    assert _index(out, baked.name)["rent_scale"] == list(lever.levels[1:])
    gone = f"levers/rent_scale/{lever.levels[0]!r}.json"
    assert gone not in _listed(out)
    assert not (out / RUNS_DIR / baked.name / gone).exists()


@pytest.mark.parametrize("stale", ["levers-yaml", "synthetic", "lock"])
def test_a_point_saved_point_refuses_is_not_exported(
    baked: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, stale: str
) -> None:
    # lead (checker A1): only what levers.saved_point accepts goes out. A point baked
    # before a levers.yaml edit, from another store stamp or another data.lock is
    # stale: it is left out (and out of the index), never served.
    ws, cfg, copy = _site(tmp_path, baked)
    if stale == "levers-yaml":
        edited = tmp_path / "levers.yaml"
        edited.write_text(
            levers.LEVERS_FILE.read_text(encoding="utf-8") + "\n# edited\n",
            encoding="utf-8",
        )
        monkeypatch.setattr(levers, "LEVERS_FILE", edited)
    elif stale == "synthetic":  # a sample-store project: these points are not
        project = ws / "projects" / "a-bill" / "project.json"
        meta = json.loads(project.read_bytes())
        meta["label"] = "synthetic sample (illustrative)"
        project.write_text(json.dumps(meta), encoding="utf-8")
    else:  # one point made on another data.lock
        lever = levers.load_levers()["rent_scale"]
        path = levers.point_file(copy, "rent_scale", lever.levels[0])
        body = json.loads(path.read_bytes())
        body["lock_sha"] = "e" * 64
        path.write_bytes(dumps(body))
    out = tmp_path / "site"
    publish_site(ws, out, cfg, allow_synthetic=True)
    listed = _listed(out)
    if stale == "lock":
        lever = levers.load_levers()["rent_scale"]
        assert _index(out, baked.name)["rent_scale"] == list(lever.levels[1:])
        assert f"levers/rent_scale/{lever.levels[0]!r}.json" not in listed
    else:
        assert _index(out, baked.name) == {}
        assert not any(n.startswith("levers") for n in listed)


def test_temp_files_and_the_refusal_record_are_skipped(
    baked: Path, tmp_path: Path
) -> None:
    # an atomic write's .tmp- file in a lever folder and the points' refused.json
    # are not points: skipped, never refused and never published
    ws, cfg, copy = _site(tmp_path, baked)
    root = copy / levers.POINTS_DIR
    (root / "rent_scale" / ".tmp-1.0.json.abc123.tmp").write_text("{", "utf-8")
    (root / levers.REFUSED_FILE).write_text("{}", encoding="utf-8")
    out = tmp_path / "site"
    publish_site(ws, out, cfg, allow_synthetic=True)
    assert not any(".tmp-" in n or "refused" in n for n in _listed(out))
    assert set(_index(out, baked.name)) == set(BAKED)


# Clause levels (D-3.1, B10b): <run>/amendments/<rule>/<level>/ with amendment.json
# written last; figure.json goes out as clauses/<rule>/<level>.json.


def _band(v: float) -> clauses.Band:
    return clauses.Band(median=v, p10=v, p90=v, mean=v, p_gt0=None)


def _lock(base: Path) -> str | None:
    return json.loads((base / "manifest.json").read_bytes()).get("lock_sha")


def _amendment(
    base: Path, rule: str, level: float, finished: bool = True, **over: object
) -> bytes:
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
        lock_sha=_lock(base), synthetic=False,
    )  # fmt: skip
    if over:
        fig = fig.model_copy(update=over)
    body = fig.model_dump_json(by_alias=True).encode()
    (folder / "figure.json").write_bytes(body)
    if finished:
        record = {
            "schema": "b2p.amendment/1", "base_run_id": base.name,
            "base_run_hash": base.name, "rule_id": rule, "level": level,
            "rules_hash": "c" * 64, "counties": [11], "affected": [11],
            "run_id": "d" * 64, "lock_sha": _lock(base), "synthetic": False,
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
    publish_site(ws, out, cfg, allow_synthetic=True)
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
    "damage",
    ["other-base", "level-mismatch", "bad-figure", "folder-name", "both-other-run",
     "rule-id", "record-schema"],
)  # fmt: skip
def test_a_clause_level_that_is_not_the_runs_is_refused(
    run: Path,  # noqa: F811
    swept: Path,  # noqa: F811
    tmp_path: Path,
    damage: str,
) -> None:
    ws, cfg, copy = _site(tmp_path, run)
    _amendment(copy, "fee-cut", 0.25)
    folder = copy / "amendments" / "fee-cut" / "0.25"
    rec = json.loads((folder / "amendment.json").read_bytes())
    fig = json.loads((folder / "figure.json").read_bytes())
    if damage == "both-other-run":  # checker P6: record and Figure agree, other run
        rec["base_run_hash"] = fig["base_run_hash"] = "e" * 64
        (folder / "amendment.json").write_text(json.dumps(rec), encoding="utf-8")
        (folder / "figure.json").write_text(json.dumps(fig), encoding="utf-8")
    elif damage == "rule-id":  # checker P9: not the app's slug (lowercase)
        rec["rule_id"] = fig["rule_id"] = "Fee-Cut"
        (folder / "amendment.json").write_text(json.dumps(rec), encoding="utf-8")
        (folder / "figure.json").write_text(json.dumps(fig), encoding="utf-8")
        folder.parent.rename(folder.parent.with_name("Fee-Cut"))
    elif damage == "record-schema":  # checker P10
        rec["schema"] = "b2p.amendment/2"
        (folder / "amendment.json").write_text(json.dumps(rec), encoding="utf-8")
    elif damage == "other-base":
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
    with pytest.raises(ExportRefused, match="clause (level|rule id)"):
        publish_site(ws, out, cfg, allow_synthetic=True)
    assert not out.exists()


@pytest.mark.parametrize("case", ["unnamed-small", "unnamed-big", "stale-lock"])
def test_a_clause_level_the_site_cannot_serve_is_left_out(
    run: Path,  # noqa: F811
    swept: Path,  # noqa: F811
    tmp_path: Path,
    case: str,
) -> None:
    # a level the app cannot name exactly (repr below 1e-4 or from 1e16, pyFloat) or
    # one made on another data.lock is not exported and not in clauses.json
    ws, cfg, copy = _site(tmp_path, run)
    _amendment(copy, "fee-cut", 0.25)
    if case == "stale-lock":
        _amendment(copy, "fee-cut", 0.75, lock_sha="e" * 64)
    else:
        _amendment(copy, "fee-cut", 5e-05 if case == "unnamed-small" else 1e16)
    out = tmp_path / "site"
    publish_site(ws, out, cfg, allow_synthetic=True)
    folder = out / RUNS_DIR / run.name
    index = json.loads((folder / "clauses.json").read_bytes())
    assert index["clauses"][0]["levels"] == [0.25]
    assert [n for n in _listed(out) if n.startswith("clauses/")] == [
        "clauses/fee-cut/0.25.json"
    ]


def test_a_lever_with_no_point_left_is_not_in_the_index(
    baked: Path, tmp_path: Path
) -> None:
    # every fee_multiplier point stale (another data.lock): the index names only
    # rent_scale, never a lever with no level to show
    ws, cfg, copy = _site(tmp_path, baked)
    for path in (copy / levers.POINTS_DIR / "fee_multiplier").glob("*.json"):
        body = json.loads(path.read_bytes())
        body["lock_sha"] = "e" * 64
        path.write_bytes(dumps(body))
    out = tmp_path / "site"
    publish_site(ws, out, cfg, allow_synthetic=True)
    assert list(_index(out, baked.name)) == ["rent_scale"]
    assert not any(n.startswith("levers/fee_multiplier/") for n in _listed(out))


@pytest.mark.parametrize("synthetic", [False, True])
def test_the_exporters_point_key_is_saved_points_key(
    baked: Path, synthetic: bool
) -> None:
    # publish builds saved_point's key once per run; it must be levers._key exactly,
    # so a field V25 adds to the key cannot be skipped by the exporter
    from b2p import publish

    got = publish._point_key(baked, levers.LEVERS_FILE.read_bytes(), synthetic)
    assert got == levers._key(baked, levers.LEVERS_FILE, synthetic)
