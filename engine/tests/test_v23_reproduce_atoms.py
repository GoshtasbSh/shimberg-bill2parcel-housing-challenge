# These tests check `b2p reproduce --from-atoms` (B15b, D-4.9, V23 WP3): a 2.x run is
# re-simulated from its per-county atom tables and replay file alone (no parcel,
# rule or store read), every hazard output hash and every Figure is byte-equal, and a
# changed atom table or replay file is refused. Session V23 made them; numbers are
# planted, never real. The Alachua case runs locally only (skipped in CI).
import json
import os
import shutil
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest
from b2p import atomstore, cli, figure, runs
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


def _no_parcels(monkeypatch: pytest.MonkeyPatch) -> None:
    """Any parcel, rule or store read fails the test (a third party has none)."""

    def boom(*_a: object, **_k: object) -> None:
        raise AssertionError("from-atoms read the parcels or the store")

    for name in ("run_atoms", "build", "read_ceilings", "read_parcels"):
        monkeypatch.setattr(runs, name, boom)


def test_reproduce_from_atoms_figures_byte_equal(
    run: Path,  # noqa: F811
    data: Path,  # noqa: F811
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _no_parcels(monkeypatch)
    out = tmp_path / "again"
    report = runs.reproduce_from_atoms(run, data, out=out)
    assert report.matches, report.mismatched
    for name in (
        "counties.json", "state.json", "funnel.json", "se.json", "adu.json",
        "new_plat.json", runs.OUTCOME_DRAWS_FILE, "places.parquet",
        "places_unit.json", "atoms/12001.parquet", atomstore.REPLAY_FILE,
    ):  # fmt: skip
        assert name in report.compared, name  # V30 F2: the app's place unit too
    assert (out / "counties.json").read_bytes() == (run / "counties.json").read_bytes()
    want = figure.answers_from_run(run).model_dump_json().encode()
    got = figure.answers_from_run(out).model_dump_json().encode()
    assert got == want


def _demand(folder: Path) -> list[list[Any]]:
    from b2p.aggregate import DEMAND_FIELDS

    rows = json.loads((folder / "state.json").read_text(encoding="utf-8"))
    assert rows and all(set(DEMAND_FIELDS) <= set(r) for r in rows)
    return [[r[k] for k in DEMAND_FIELDS] for r in rows]


def test_from_atoms_remakes_the_demand_limited_fields_byte_equal(
    run: Path,  # noqa: F811
    data: Path,  # noqa: F811
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """V21's demand-limited fields (team lead decision 2026-11-22: binding share,
    flag, label, uncapped supply potential) are in the run's state and SE rows and
    the from-atoms remake writes them byte-equal."""
    _no_parcels(monkeypatch)
    out = tmp_path / "again"
    assert runs.reproduce_from_atoms(run, data, out=out).matches
    want = _demand(run)
    assert any(v[3] is not None for v in want)  # uncapped_today is set
    assert _demand(out) == want
    for name in ("state.json", "se.json"):
        assert (out / name).read_bytes() == (run / name).read_bytes(), name


def test_from_atoms_uses_the_runs_demand_threshold_not_the_default(
    data: Path,  # noqa: F811
    assumptions: Path,  # noqa: F811
    sha: str,  # noqa: F811
    reg: dict[str, Path],  # noqa: F811
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A run whose set gives another demand-limited threshold (planted 0.3 here)
    is remade with that threshold: both paths hand it to the shared results helper.
    (The synthetic sample makes no unit, so no ceiling binds; the threshold is
    checked where it is used.)"""
    from test_v21_run_v2 import go

    monkeypatch.setattr(runs, "FITTED_DIR", reg["dir"])
    monkeypatch.setattr(runs, "FITTED_PROTOCOL", (reg["protocol"], reg["sha"]))
    monkeypatch.setattr(runs, "demand_limited_share", lambda s: (0.3, None))
    seen: list[float] = []
    real = runs._v2_results

    def spy(*a: Any, **k: Any) -> Any:
        seen.append(a[10] if len(a) > 10 else k["demand_threshold"])
        return real(*a, **k)

    monkeypatch.setattr(runs, "_v2_results", spy)
    low = go(tmp_path / "runs", data, assumptions, sha)
    _no_parcels(monkeypatch)
    report = runs.reproduce_from_atoms(low, data, out=tmp_path / "again")
    assert report.matches, report.mismatched
    assert seen == [0.3, 0.3]
    assert _demand(tmp_path / "again") == _demand(low)


@pytest.mark.parametrize("target", ["atoms/12001.parquet", atomstore.REPLAY_FILE])
def test_from_atoms_refuses_a_changed_sha(
    run: Path,  # noqa: F811
    data: Path,  # noqa: F811
    tmp_path: Path,
    target: str,
) -> None:
    cp = tmp_path / "cp" / run.name
    shutil.copytree(run, cp)
    path = cp / target
    path.write_bytes(path.read_bytes() + b" ")
    with pytest.raises(runs.ReproduceError, match="sha"):
        runs.reproduce_from_atoms(cp, data)


def test_from_atoms_skips_an_output_an_older_manifest_does_not_record(
    run: Path,  # noqa: F811
    data: Path,  # noqa: F811
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # V30 F3 (lead checker 2026-11-22): a run written before the place unit existed
    # records no places_unit.json sha, so that output is not compared (never a
    # mismatch); every output the manifest records still is.
    _no_parcels(monkeypatch)
    cp = tmp_path / "old" / run.name
    shutil.copytree(run, cp)
    m = json.loads((cp / "manifest.json").read_text(encoding="utf-8"))
    assert "places_unit.json" in m["outputs"]
    del m["outputs"]["places_unit.json"]
    (cp / "manifest.json").write_text(json.dumps(m), encoding="utf-8")
    report = runs.reproduce_from_atoms(cp, data)
    assert report.matches, report.mismatched
    assert "places_unit.json" not in report.compared
    assert sorted(report.compared) == sorted(m["outputs"].keys() & set(report.compared))
    assert {"places.parquet", runs.OUTCOME_DRAWS_FILE} <= set(report.compared)


def test_from_atoms_reports_a_dropped_sha_of_any_other_output(
    run: Path,  # noqa: F811
    data: Path,  # noqa: F811
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # V30 G1 (lead re-check 2026-11-22): only places_unit.json may be missing from an
    # older manifest; a manifest that drops the sha of any other output it makes
    # (here counties.json and state.json, with counties.json emptied) is a mismatch.
    _no_parcels(monkeypatch)
    cp = tmp_path / "dropped" / run.name
    shutil.copytree(run, cp)
    m = json.loads((cp / "manifest.json").read_text(encoding="utf-8"))
    for name in ("counties.json", "state.json"):
        del m["outputs"][name]
    (cp / "manifest.json").write_text(json.dumps(m), encoding="utf-8")
    (cp / "counties.json").write_text("[]", encoding="utf-8")
    report = runs.reproduce_from_atoms(cp, data)
    assert not report.matches
    assert {"counties.json", "state.json"} <= set(report.mismatched)
    assert {"counties.json", "state.json"} <= set(report.compared)


def test_from_atoms_refuses_a_run_without_atom_tables(
    run: Path,  # noqa: F811
    data: Path,  # noqa: F811
    tmp_path: Path,
) -> None:
    cp = tmp_path / "bare" / run.name
    shutil.copytree(run, cp)
    m = json.loads((cp / "manifest.json").read_text(encoding="utf-8"))
    m["outputs"] = {k: v for k, v in m["outputs"].items() if not k.startswith("atoms/")}
    (cp / "manifest.json").write_text(json.dumps(m), encoding="utf-8")
    with pytest.raises(runs.ReproduceError, match="atom"):
        runs.reproduce_from_atoms(cp, data)


def test_the_cli_reproduces_from_atoms(
    run: Path,  # noqa: F811
    data: Path,  # noqa: F811
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    monkeypatch.setenv("B2P_DATA_DIR", str(data))
    _no_parcels(monkeypatch)
    assert cli.main(["reproduce", "--from-atoms", str(run)]) == 0
    assert "from atoms" in capsys.readouterr().out


@pytest.mark.skipif(
    os.environ.get("CI") is not None or not os.environ.get("B2P_ALACHUA_ATOMS_RUN"),
    reason="local only (D-4.9): set B2P_ALACHUA_ATOMS_RUN to a real Alachua 2.x run",
)
def test_alachua_atoms_reproduce_byte_equal(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    run_dir = Path(os.environ["B2P_ALACHUA_ATOMS_RUN"])
    reg_dir = os.environ.get("B2P_ALACHUA_ATOMS_REG")  # a planted fit's folder
    if reg_dir:
        r = Path(reg_dir)
        monkeypatch.setattr(runs, "FITTED_DIR", r / "fitted")
        monkeypatch.setattr(
            runs, "FITTED_PROTOCOL", (r / "protocol.yaml", r / "protocol.sha256")
        )
    _no_parcels(monkeypatch)
    report = runs.reproduce_from_atoms(run_dir, out=tmp_path / "again")
    assert report.matches, report.mismatched
    want = figure.answers_from_run(run_dir).model_dump_json().encode()
    got = figure.answers_from_run(tmp_path / "again").model_dump_json().encode()
    assert got == want


def test_rebuild_puts_each_atom_back_at_its_place(
    run: Path,  # noqa: F811
) -> None:
    """Rows of an atom table in any order rebuild the same atom set, array for
    array (the atom column), and a table missing an atom is refused."""
    import numpy as np
    import pyarrow.parquet as pq

    replay = json.loads((run / atomstore.REPLAY_FILE).read_text(encoding="utf-8"))
    t = pq.read_table(run / "atoms/12001.parquet")
    want = atomstore.rebuild({"12001": t}, replay)
    perm = np.random.default_rng(3).permutation(t.num_rows)
    got = atomstore.rebuild({"12001": t.take(perm)}, replay)
    for name in ("row", "county", "parcels", "millage", "fin", "units", "cls",
                 "group", "valid", "carry", "cap"):  # fmt: skip
        a, b = getattr(want.atoms, name), getattr(got.atoms, name)
        assert a.dtype == b.dtype and a.tobytes() == b.tobytes(), name
    assert got.rows == want.rows and got.lots == want.lots
    with pytest.raises(ValueError, match="each atom"):
        atomstore.rebuild({"12001": t.slice(1)}, replay)


def test_a_parking_run_with_rdev_terms_reproduces_from_atoms(
    parking_run: Path,  # noqa: F811
    data: Path,  # noqa: F811
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Benchmark 4 (D-1.43): the r_dev terms ride in the atom table and replay."""
    replay = json.loads(
        (parking_run / atomstore.REPLAY_FILE).read_text(encoding="utf-8")
    )
    assert replay["atoms"]["rdev"] is not None and replay["run"]["r_ranges"]
    _no_parcels(monkeypatch)
    report = runs.reproduce_from_atoms(parking_run, data)
    assert report.matches, report.mismatched


def _copy_with(
    src: Path,
    dst: Path,
    edit_manifest: Callable[[dict], None],
    edit_replay: Callable[[dict], Any] | None = None,
) -> Path:
    import hashlib

    cp = dst / src.name
    shutil.copytree(src, cp)
    m = json.loads((cp / "manifest.json").read_text(encoding="utf-8"))
    if edit_replay is not None:
        rp = cp / atomstore.REPLAY_FILE
        body = json.loads(rp.read_text(encoding="utf-8"))
        new = edit_replay(body)
        body = body if new is None else new  # an edit may replace the whole body
        raw = json.dumps(body, sort_keys=True, separators=(",", ":")).encode()
        rp.write_bytes(raw)
        m["outputs"][atomstore.REPLAY_FILE] = hashlib.sha256(raw).hexdigest()
    edit_manifest(m)
    (cp / "manifest.json").write_text(json.dumps(m), encoding="utf-8")
    return cp


def test_from_atoms_refuses_a_changed_fitted_input(
    run: Path,  # noqa: F811
    data: Path,  # noqa: F811
    tmp_path: Path,
) -> None:
    def other_fit(m: dict) -> None:
        for i in m["inputs"]:
            if i["role"] == "fitted":
                i["sha256"] = "0" * 64

    cp = _copy_with(run, tmp_path, other_fit)
    with pytest.raises(runs.ReproduceError, match="inputs changed"):
        runs.reproduce_from_atoms(cp, data)


def test_from_atoms_refuses_replay_ceilings_that_are_not_the_runs(
    run: Path,  # noqa: F811
    data: Path,  # noqa: F811
    tmp_path: Path,
) -> None:
    def more(body: dict) -> None:
        c = body["run"]["ceilings"]
        k = sorted(c)[0]
        c[k] = float(c[k]) + 1.0

    cp = _copy_with(run, tmp_path, lambda m: None, more)
    with pytest.raises(runs.ReproduceError, match="ceiling"):
        runs.reproduce_from_atoms(cp, data)


def test_a_zero_atom_run_reproduces_from_atoms(
    data: Path,  # noqa: F811
    assumptions: Path,  # noqa: F811
    sha: str,  # noqa: F811
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A run whose lots give no atom writes no atom table, only the replay file;
    reproduce --from-atoms succeeds on it (an empty result), never refuses."""
    import dataclasses

    import numpy as np
    from b2p import hazard_run
    from test_v21_run_v2 import go

    real = runs.run_atoms

    def empty(*a: object, **k: object) -> object:
        f = real(*a, **k)
        none = np.zeros(0, np.int64)
        return dataclasses.replace(
            f,
            atoms=hazard_run.take(f.atoms, none),
            split=None if f.split is None else f.split[:0],
            adu_split=None if f.adu_split is None else f.adu_split[:0],
        )

    monkeypatch.setattr(runs, "run_atoms", empty)
    zero = go(tmp_path / "runs", data, assumptions, sha)
    outs = json.loads((zero / "manifest.json").read_text(encoding="utf-8"))["outputs"]
    assert atomstore.REPLAY_FILE in outs
    assert not [k for k in outs if k.startswith("atoms/") and k.endswith(".parquet")]
    _no_parcels(monkeypatch)
    report = runs.reproduce_from_atoms(zero, data)
    assert report.matches, report.mismatched
    assert atomstore.REPLAY_FILE in report.compared


def _cli_err(argv: list[str], capsys: pytest.CaptureFixture[str]) -> str:
    rc = cli.main(argv)
    err = capsys.readouterr().err
    assert rc == 1 and "Traceback" not in err, err
    return err


def test_the_cli_reports_a_failed_place_gate_cleanly(
    run: Path,  # noqa: F811
    data: Path,  # noqa: F811
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    from b2p import places

    def gate(*_a: object, **_k: object) -> float:
        raise ValueError("place rollup exactness gate: gap 1 above 1e-09")

    monkeypatch.setenv("B2P_DATA_DIR", str(data))
    monkeypatch.setattr(places, "check", gate)
    assert "exactness gate" in _cli_err(["reproduce", "--from-atoms", str(run)], capsys)


def test_the_cli_reports_a_missing_fitted_file_cleanly(
    run: Path,  # noqa: F811
    data: Path,  # noqa: F811
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    monkeypatch.setenv("B2P_DATA_DIR", str(data))
    monkeypatch.setattr(runs, "FITTED_DIR", tmp_path / "no-fit")
    assert "fitted" in _cli_err(["reproduce", "--from-atoms", str(run)], capsys)


def test_the_cli_reports_a_replay_file_without_a_key_cleanly(
    run: Path,  # noqa: F811
    data: Path,  # noqa: F811
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    cp = _copy_with(
        run, tmp_path, lambda m: None, lambda body: body["run"].pop("ceilings")
    )
    monkeypatch.setenv("B2P_DATA_DIR", str(data))
    assert "replay" in _cli_err(["reproduce", "--from-atoms", str(cp)], capsys)


@pytest.mark.parametrize(
    "bad",
    [
        lambda body: [body],  # the top level is a list, not an object
        lambda body: body.update(run=[body["run"]]),  # the run value is a list
        # a run value read with .items() given as a list (AttributeError)
        lambda body: body["run"].update(ceilings=list(body["run"]["ceilings"])),
        lambda body: body["run"].update(funnels=list(body["run"]["funnels"])),
    ],
    ids=["top-level-list", "run-value-list", "ceilings-list", "funnels-list"],
)
def test_from_atoms_refuses_a_replay_file_of_the_wrong_shape_by_name(
    run: Path,  # noqa: F811
    data: Path,  # noqa: F811
    tmp_path: Path,
    bad: Callable[[dict], Any],
) -> None:
    cp = _copy_with(run, tmp_path, lambda m: None, bad)
    with pytest.raises(runs.ReproduceError, match="replay file cannot be read"):
        runs.reproduce_from_atoms(cp, data)


def test_a_checkpoint_from_code_before_v23_is_never_read_the_chunk_is_rebuilt(
    run: Path,  # noqa: F811
    data: Path,  # noqa: F811
    assumptions: Path,  # noqa: F811
    sha: str,  # noqa: F811
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    """A chunk checkpoint carries the engine code id (the b2p tree hash); one made
    by code before V23 (atoms with no split terms or transit key) is ignored and
    the chunk recomputed, so the resumed run is byte-equal to a fresh one."""
    from b2p import checkpoint
    from test_v21_run_v2 import go

    out = tmp_path / "runs"
    ck = checkpoint.folder(out, run.name)
    ck.mkdir(parents=True)
    with monkeypatch.context() as mp:
        mp.setattr(checkpoint, "code_id", lambda: "tree-hash-before-v23")
        # a body that breaks the run if it were read: no atom set at all
        checkpoint.write(ck, run.name, ["12001"], {"det": "gone", "atoms": None})
    caplog.set_level("WARNING")
    again = go(out, data, assumptions, sha)
    assert "other engine code" in caplog.text
    want = json.loads((run / "manifest.json").read_text(encoding="utf-8"))["outputs"]
    got = json.loads((again / "manifest.json").read_text(encoding="utf-8"))["outputs"]
    assert got == want
