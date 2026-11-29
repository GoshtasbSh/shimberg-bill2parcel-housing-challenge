# These tests check b2p.runs.add_analysis (lead conditions 2026-11-22, after F7): a
# finished run's manifest gains the "id@semver" of a registered analysis it computed,
# rewritten whole (temp file + os.replace) under an exclusive lock on the manifest,
# never in run_hash, with reproduce still matching. Session V26-sobol made them on
# the synthetic sample; every number is planted, never real.
# ruff: noqa: F811 (pytest fixtures imported from the sensitivity tests are parameters)
import json
import os
import shutil
import threading
from pathlib import Path

import pytest
from b2p import analyses, reuse, runs
from b2p.manifests import load_run_manifest
from test_v21_run_v2 import assumptions, data  # noqa: F401
from test_v26_sensitivity import paths0, reg0, run  # noqa: F401

SOBOL = "sobol_saltelli_jansen@1.0.0"


@pytest.fixture
def folder(run: Path, tmp_path: Path) -> Path:
    """A copy of the module's finished 2.x run, so each test starts clean."""
    dst = tmp_path / "runs" / run.name
    shutil.copytree(run, dst, symlinks=True)
    m = json.loads((dst / "manifest.json").read_bytes())
    if m.get("analyses"):  # another module's job may have listed one
        m["analyses"] = []
        (dst / "manifest.json").write_bytes(runs.canonical_bytes(m))
    return dst


def test_the_ref_is_added_once_and_nothing_else_changes(folder: Path) -> None:
    path = folder / "manifest.json"
    before = json.loads(path.read_bytes())
    assert before["analyses"] == []
    assert runs.add_analysis(folder, "sobol_saltelli_jansen") is True
    raw = path.read_bytes()
    after = json.loads(raw)
    assert after["analyses"] == [SOBOL]
    assert {**after, "analyses": []} == before  # only the list changed
    assert raw == runs.canonical_bytes(after)  # the run's own byte form
    assert runs.add_analysis(folder, "sobol_saltelli_jansen") is False  # idempotent
    assert path.read_bytes() == raw


def test_refs_keep_the_registry_order(folder: Path) -> None:
    runs.add_analysis(folder, "sobol_saltelli_jansen")
    runs.add_analysis(folder, "tornado_oat")
    got = load_run_manifest(folder / "manifest.json").analyses
    assert got == [analyses.ref("tornado_oat"), SOBOL]


def _verdict(folder: Path, run_hash: str, data: Path) -> str:
    try:
        reuse.verify_run_folder(folder, run_hash, data)
    except ValueError as exc:
        return str(exc)
    return "verified"


def test_the_ref_is_never_in_run_hash(folder: Path, data: Path) -> None:
    m0 = load_run_manifest(folder / "manifest.json")
    assert m0.run_hash is not None
    before = _verdict(folder, m0.run_hash, data)
    runs.add_analysis(folder, "sobol_saltelli_jansen")
    m1 = load_run_manifest(folder / "manifest.json")
    assert m1.run_hash == m0.run_hash and m1.run_id == m0.run_id
    assert m1.outputs == m0.outputs and m1.fingerprint == m0.fingerprint
    # the reuse check reads the same verdict (main 594ccd5 refuses this synthetic
    # 2.x run already: its fingerprint leaves out atoms/ and places.parquet)
    assert _verdict(folder, m0.run_hash, data) == before


def test_reproduce_still_matches_after_the_ref(folder: Path, data: Path) -> None:
    runs.add_analysis(folder, "sobol_saltelli_jansen")
    assert runs.reproduce(folder, data).matches


def test_concurrent_adds_keep_every_ref(folder: Path) -> None:
    ids = list(analyses.REGISTRY) * 4  # every registered analysis (Step 2 D adds two)
    errors: list[BaseException] = []

    def add(i: str) -> None:
        try:
            runs.add_analysis(folder, i)
        except BaseException as exc:  # noqa: BLE001 (reported below)
            errors.append(exc)

    threads = [threading.Thread(target=add, args=(i,)) for i in ids]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert not errors
    got = load_run_manifest(folder / "manifest.json").analyses
    assert got == [analyses.ref(i) for i in analyses.REGISTRY]
    assert not [p for p in folder.iterdir() if p.name.startswith(".")]  # no temp left


def test_the_file_mode_is_kept(folder: Path) -> None:
    path = folder / "manifest.json"
    os.chmod(path, 0o640)
    runs.add_analysis(folder, "sobol_saltelli_jansen")
    assert path.stat().st_mode & 0o777 == 0o640


def test_an_unregistered_analysis_is_refused_and_nothing_is_written(
    folder: Path,
) -> None:
    path = folder / "manifest.json"
    raw = path.read_bytes()
    with pytest.raises(KeyError):
        runs.add_analysis(folder, "not_an_analysis")
    assert path.read_bytes() == raw


def test_a_damaged_manifest_is_refused_and_left_as_it_was(folder: Path) -> None:
    path = folder / "manifest.json"
    path.write_bytes(b'{"run_id": ')
    with pytest.raises(ValueError, match="refused"):
        runs.add_analysis(folder, "sobol_saltelli_jansen")
    assert path.read_bytes() == b'{"run_id": '


def test_a_symlinked_manifest_is_refused(folder: Path, tmp_path: Path) -> None:
    path = folder / "manifest.json"
    elsewhere = tmp_path / "elsewhere.json"
    elsewhere.write_bytes(path.read_bytes())
    path.unlink()
    path.symlink_to(elsewhere)
    with pytest.raises(ValueError, match="refused"):
        runs.add_analysis(folder, "sobol_saltelli_jansen")
    assert json.loads(elsewhere.read_bytes())["analyses"] == []


def test_the_sensitivity_job_lists_its_analysis(
    folder: Path, data: Path, tmp_path: Path
) -> None:
    from b2p import sensitivity
    from test_v26_sensitivity import _small

    sensitivity.run_sensitivity(folder, data, addendum=_small(tmp_path))
    assert load_run_manifest(folder / "manifest.json").analyses == [SOBOL]


def _payload(folder: Path) -> str | dict[str, bytes]:
    from b2p import publish

    try:
        return dict(publish.run_payload("p", folder, None))
    except ValueError as exc:
        return str(exc)


def test_the_publish_sha_checks_read_the_same_after_the_ref(
    folder: Path, data: Path
) -> None:
    """Lead (2026-11-22): run_hash and the sha checks of publish and reproduce all
    still pass after an append; publish (sweep and place unit sha checks) reads the
    same payload, byte for byte, except run.json's run.analyses, which lists it."""
    runs.run_sweep(folder, data)  # a 2.x run publishes only with its beta sweep
    before = _payload(folder)
    assert isinstance(before, dict), before
    runs.add_analysis(folder, "sobol_saltelli_jansen")
    after = _payload(folder)
    assert isinstance(after, dict), after
    run_json = {k: v for k, v in after.items() if k.endswith("run.json")}
    assert run_json, sorted(after)
    for k, body in run_json.items():  # the site lists the new analysis (the app's
        new = json.loads(body)  # Reproduce page reads run.analyses)
        assert new["run"]["analyses"] == [SOBOL]
        old = json.loads(before[k])
        assert old["run"]["analyses"] == []
        assert {**new, "run": {**new["run"], "analyses": []}} == old  # only that
    others = {k: v for k, v in after.items() if k not in run_json}
    assert others == {k: v for k, v in before.items() if k not in run_json}


@pytest.mark.parametrize("how", ["bad addendum", "model refused", "other addendum"])
def test_a_refused_job_never_lists_its_analysis(
    folder: Path, data: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
    how: str,
) -> None:  # fmt: skip
    from b2p import sensitivity
    from test_v26_sensitivity import _small

    path = folder / "manifest.json"
    raw = path.read_bytes()
    add = _small(tmp_path)
    if how == "bad addendum":
        add.write_text("points: 7\n", encoding="utf-8")
    elif how == "model refused":

        def refuse(*a: object, **k: object) -> None:
            raise ValueError("refused: planted model refusal")

        monkeypatch.setattr(sensitivity, "model_of", refuse)
    else:  # a record of another addendum under the same version is there already
        sensitivity.run_sensitivity(folder, data, addendum=add)
        path.write_bytes(raw)  # the record stays; the list is cleared again
        (tmp_path / "x").mkdir()
        add = _small(tmp_path / "x", seed=7)
    with pytest.raises(ValueError, match="refused|must|points"):
        sensitivity.run_sensitivity(folder, data, addendum=add)
    assert path.read_bytes() == raw


def test_a_record_that_cannot_be_stored_never_lists_its_analysis(
    folder: Path, data: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Checker gap 1 (lead 2026-11-22): the manifest lists the analysis only after
    its record is stored; a store that fails leaves the manifest byte for byte."""
    from b2p import sensitivity
    from test_v26_sensitivity import _small

    path = folder / "manifest.json"
    raw = path.read_bytes()

    def broken(*a: object, **k: object) -> Path:
        raise OSError("planted: the record cannot be written")

    monkeypatch.setattr(sensitivity.analyses, "store", broken)
    with pytest.raises(OSError, match="planted"):
        sensitivity.run_sensitivity(folder, data, addendum=_small(tmp_path))
    assert path.read_bytes() == raw


def test_a_writer_that_waited_on_a_replaced_manifest_rereads_it(
    folder: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Checker gap 2 (lead 2026-11-22), deterministic: writer B opens the manifest
    and waits on its lock while writer A replaces the file. B must lock and read the
    new file (inode re-check), so A's ref survives; without the re-check B rewrites
    the old content and drops it, in every run."""
    import fcntl
    import types

    opened = threading.Event()
    real_flock = fcntl.flock

    def flock(fd: int, op: int) -> None:
        if threading.current_thread().name == "B":
            opened.set()  # B holds an fd of the file A is about to replace
        real_flock(fd, op)

    monkeypatch.setattr(
        runs, "fcntl", types.SimpleNamespace(flock=flock, LOCK_EX=fcntl.LOCK_EX)
    )
    real_write = runs.b2p_io.atomic_write
    b = threading.Thread(
        target=runs.add_analysis, args=(folder, "tornado_oat"), name="B"
    )
    first = [True]

    def write(path: Path, body: bytes) -> None:
        if first[0] and threading.current_thread().name != "B":
            first[0] = False
            b.start()  # A holds the lock: B opens the old file and blocks
            assert opened.wait(30)
        real_write(path, body)

    monkeypatch.setattr(runs.b2p_io, "atomic_write", write)
    runs.add_analysis(folder, "sobol_saltelli_jansen")
    b.join(30)
    assert not b.is_alive()
    got = load_run_manifest(folder / "manifest.json").analyses
    assert got == [analyses.ref("tornado_oat"), SOBOL]
