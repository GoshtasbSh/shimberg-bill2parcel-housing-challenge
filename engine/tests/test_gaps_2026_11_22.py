# These tests close engine coverage gaps on the run, reproduce, publish and live
# paths found by the 2026-11-22 coverage sweep (V23 test-gap task): run-folder
# reuse refusals, the live budget and map checks, the SE row rules and the publish
# rename without an exclusive rename call. Session V23 made them; numbers are planted.
import json
from pathlib import Path
from typing import Any

import pyarrow as pa
import pytest
from b2p import io as b2p_io
from b2p import livestore, reuse
from b2p.manifests import SeResult
from b2p.pipeline import run_deterministic_with_parcels
from synth_store import build_sample

SCENARIOS = ["fees-benchmark"]


# -- reuse: a deterministic run folder that does not prove itself is refused ------


@pytest.fixture(scope="module")
def data(tmp_path_factory: pytest.TempPathFactory) -> Path:
    return build_sample(tmp_path_factory.mktemp("gaps-sample") / "data")


@pytest.fixture(scope="module")
def det(data: Path, tmp_path_factory: pytest.TempPathFactory) -> Path:
    first, _ = run_deterministic_with_parcels(
        [11], SCENARIOS, tmp_path_factory.mktemp("gaps-det"), data
    )
    return first


def _edited(det: Path, tmp_path: Path, edit: Any) -> Path:
    import shutil

    final = tmp_path / det.name
    shutil.copytree(det, final)
    run = json.loads((final / "run.json").read_text())
    edit(run)
    (final / "run.json").write_text(json.dumps(run))
    return final


def test_the_untouched_deterministic_folder_verifies(det: Path, data: Path) -> None:
    run = json.loads((det / "run.json").read_text())
    reuse.verify_run_folder(det, run["run_hash"], data)


@pytest.mark.parametrize(
    ("edit", "why"),
    [
        (lambda r: r.update(kind="simulation"), "not a deterministic run"),
        (lambda r: r.update(run_hash="0" * 64), "run_hash is not"),
        (lambda r: r.update(run_id="0" * 64), "run_hash is not"),
        (lambda r: r.pop("parcels"), "no parcels hash"),
        (lambda r: r.update(parcels={"hash": 7}), "no parcels hash"),
    ],
)
def test_a_deterministic_run_json_that_lies_is_refused(
    det: Path, data: Path, tmp_path: Path, edit: Any, why: str
) -> None:
    run_id = json.loads((det / "run.json").read_text())["run_hash"]
    final = _edited(det, tmp_path, edit)
    with pytest.raises(reuse.ReuseError, match=why):
        reuse.verify_run_folder(final, run_id, data)


def test_a_store_that_moved_on_without_a_county_list_is_refused(
    det: Path, data: Path, tmp_path: Path
) -> None:
    """The fast store check fails (a foreign store fingerprint), so the parcels are
    hashed again from the run's counties; a run.json without a county list is
    refused, never hashed over every county."""
    run_id = json.loads((det / "run.json").read_text())["run_hash"]

    def edit(r: dict[str, Any]) -> None:
        r["store_fingerprint"] = "f" * 64
        r["counties"] = "11"

    final = _edited(det, tmp_path, edit)
    with pytest.raises(reuse.ReuseError, match="no county list"):
        reuse.verify_run_folder(final, run_id, data)


def test_a_store_that_moved_on_is_rehashed_and_still_verifies(
    det: Path, data: Path, tmp_path: Path
) -> None:
    """A foreign store fingerprint alone does not refuse a run: the parcels are
    hashed again and equal the recorded hash."""
    run_id = json.loads((det / "run.json").read_text())["run_hash"]
    final = _edited(det, tmp_path, lambda r: r.update(store_fingerprint="f" * 64))
    reuse.verify_run_folder(final, run_id, data)


@pytest.mark.parametrize("kind", ["missing", "link", "file", "empty"])
def test_a_run_folder_that_is_no_run_folder_is_refused(
    det: Path, data: Path, tmp_path: Path, kind: str
) -> None:
    final = tmp_path / "run"
    if kind == "link":
        final.symlink_to(det, target_is_directory=True)
    elif kind == "file":
        final.write_text("x")
    elif kind == "empty":
        final.mkdir()
    why = {
        "missing": "does not exist",
        "link": "symbolic link",
        "file": "not a folder",
        "empty": "neither manifest.json nor run.json",
    }[kind]
    with pytest.raises(reuse.ReuseError, match=why):
        reuse.verify_run_folder(final, "0" * 64, data)


# -- livestore: the budget and the checked map -------------------------------------


@pytest.mark.parametrize(
    ("raw", "want"), [(None, 1024 * 10**6), ("1", 10**6), ("2048", 2048 * 10**6)]
)
def test_the_live_budget_is_whole_megabytes(
    monkeypatch: pytest.MonkeyPatch, raw: str | None, want: int
) -> None:
    if raw is None:
        monkeypatch.delenv("B2P_LIVE_BUDGET_MB", raising=False)
    else:
        monkeypatch.setenv("B2P_LIVE_BUDGET_MB", raw)
    assert livestore.budget_bytes() == want


@pytest.mark.parametrize("raw", ["0", "-5", "1.5", "abc", ""])
def test_a_live_budget_that_is_no_whole_number_is_refused_by_name(
    monkeypatch: pytest.MonkeyPatch, raw: str
) -> None:
    monkeypatch.setenv("B2P_LIVE_BUDGET_MB", raw)
    with pytest.raises(ValueError, match="B2P_LIVE_BUDGET_MB"):
        livestore.budget_bytes()


def _ipc(path: Path) -> str:
    import hashlib

    table = pa.table({"x": [1, 2, 3]})
    with pa.OSFile(str(path), "wb") as sink, pa.ipc.new_file(sink, table.schema) as w:
        w.write_table(table)
    return hashlib.sha256(path.read_bytes()).hexdigest()


def test_a_checked_map_reads_a_good_twin_and_keeps_its_map(tmp_path: Path) -> None:
    path = tmp_path / "t.arrow"
    sha = _ipc(path)
    mapped = livestore.Mapped(tmp_path, "h", {})
    table = livestore._map_checked(path, sha, mapped)
    assert table is not None and table.column("x").to_pylist() == [1, 2, 3]
    assert len(mapped.maps) == 1 and mapped.mapped_bytes == path.stat().st_size


def test_a_checked_map_of_a_missing_file_is_none(tmp_path: Path) -> None:
    mapped = livestore.Mapped(tmp_path, "h", {})
    assert livestore._map_checked(tmp_path / "gone.arrow", "0" * 64, mapped) is None
    assert mapped.maps == [] and mapped.mapped_bytes == 0


def test_a_checked_map_with_another_sha_is_none_and_closed(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    path = tmp_path / "t.arrow"
    _ipc(path)
    opened: list[Any] = []
    real = pa.memory_map

    def spy(*a: Any, **k: Any) -> Any:
        m = real(*a, **k)
        opened.append(m)
        return m

    monkeypatch.setattr(livestore.pa, "memory_map", spy)
    mapped = livestore.Mapped(tmp_path, "h", {})
    assert livestore._map_checked(path, "0" * 64, mapped) is None
    assert opened and all(m.closed for m in opened) and mapped.maps == []


def test_a_trusted_map_of_bytes_that_are_no_ipc_is_none_and_closed(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """trusted skips the hash; bytes that are no IPC file are still never read."""
    path = tmp_path / "t.arrow"
    path.write_bytes(b"not an arrow file at all")
    opened: list[Any] = []
    real = pa.memory_map

    def spy(*a: Any, **k: Any) -> Any:
        m = real(*a, **k)
        opened.append(m)
        return m

    monkeypatch.setattr(livestore.pa, "memory_map", spy)
    mapped = livestore.Mapped(tmp_path, "h", {})
    assert livestore._map_checked(path, "ignored", mapped, trusted=True) is None
    assert opened and all(m.closed for m in opened) and mapped.maps == []


# -- SeResult: the row rules of se.json --------------------------------------------


def _se(**kw: Any) -> dict[str, Any]:
    row: dict[str, Any] = {
        "scenario": "fees-benchmark",
        "level": "county",
        "county_fips": "12001",
        "n_draws": 1024,
        "mean": 3.0,
        "se_mean": 0.5,
        "p_gt0": 0.9,
        "se_p_gt0": 0.01,
        "p_gt0_note": None,
        "se_median": 0.4,
        "se_p10": 0.3,
        "se_p90": 0.6,
        "quantile_se_label": "approximate",
        "threshold_rule": None,
        "p_meaningful": None,
        "se_p_meaningful": None,
        "no_estimate_reason": None,
    }
    row.update(kw)
    return row


def test_a_good_se_row_validates() -> None:
    assert SeResult.model_validate(_se()).mean == 3.0
    state = SeResult.model_validate(_se(level="state", county_fips=None))
    assert state.county_fips is None


@pytest.mark.parametrize(
    ("kw", "why"),
    [
        ({"county_fips": None}, "a county row names its county"),
        ({"level": "state"}, "a county row names its county"),
        ({"no_estimate_reason": "no parcels"}, "every SE number is None"),
        ({"mean": None}, "the mean and P\\(>0\\) are set"),
        ({"se_p_gt0": None}, "the mean and P\\(>0\\) are set"),
        ({"p_meaningful": 0.5}, "come together"),
        ({"se_p_meaningful": 0.01}, "come together"),
    ],
)
def test_an_se_row_that_breaks_a_rule_is_refused(kw: dict[str, Any], why: str) -> None:
    with pytest.raises(ValueError, match=why):
        SeResult.model_validate(_se(**kw))


def test_an_se_row_with_no_estimate_and_no_numbers_validates() -> None:
    row = _se(
        no_estimate_reason="no parcels",
        mean=None,
        se_mean=None,
        p_gt0=None,
        se_p_gt0=None,
    )
    assert SeResult.model_validate(row).no_estimate_reason == "no parcels"


# -- io: publishing a run folder where no exclusive rename exists ------------------


@pytest.mark.parametrize("kind", ["empty", "full", "file"])
def test_move_dir_new_without_an_exclusive_rename_never_takes_a_target(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, kind: str
) -> None:
    """With no renamex_np or renameat2 (here no libc), the check-then-replace
    fallback still refuses every existing target and leaves src whole."""
    monkeypatch.setattr(b2p_io, "_libc", lambda: None)
    src = tmp_path / ".tmp-run"
    src.mkdir()
    (src / "a").write_text("1")
    dst = tmp_path / "run"
    if kind == "file":
        dst.write_text("x")
    else:
        dst.mkdir()
        if kind == "full":
            (dst / "b").write_text("2")
    with pytest.raises(FileExistsError):
        b2p_io.move_dir_new(src, dst)
    assert (src / "a").read_text() == "1"


def test_move_dir_new_without_an_exclusive_rename_moves_to_a_free_name(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(b2p_io, "_libc", lambda: None)
    src = tmp_path / ".tmp-run"
    src.mkdir()
    (src / "a").write_text("1")
    b2p_io.move_dir_new(src, tmp_path / "run")
    assert not src.exists() and (tmp_path / "run" / "a").read_text() == "1"


def test_an_exclusive_rename_onto_an_existing_folder_raises_file_exists(
    tmp_path: Path,
) -> None:
    """On a system with the exclusive rename, a taken target is EEXIST, raised as an
    OSError the caller turns into reuse; src is untouched."""
    if b2p_io._libc() is None:
        pytest.skip("no libc exclusive rename on this system")
    src = tmp_path / "src"
    src.mkdir()
    dst = tmp_path / "dst"
    dst.mkdir()
    with pytest.raises(FileExistsError):
        b2p_io.move_dir_new(src, dst)
    assert src.is_dir()
