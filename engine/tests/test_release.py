# These tests check the release builder (b2p release build, 06-DESIGN D-4.9, RUNBOOK-v2
# V34 WP1): only permissive and attribution layer rows become assets, one per source and
# county, each under 2 GiB, whose content fingerprint equals its data.lock sha256; the
# fetch-only layers (impact-fees, transit-gtfs), lock-only rows and the counsel-held
# parcel and atom-table sources never ship. Every data row here is synthetic. Session
# V34 made them.
import datetime as dt
import hashlib
import json
import os
import tarfile
from pathlib import Path
from typing import Any

import pyarrow as pa  # type: ignore[import-untyped]
import pyarrow.parquet as pq  # type: ignore[import-untyped]
import pytest
from b2p import release
from b2p.datalock import DataLock, LockRow, canonical_bytes, current_rows, read_lock
from b2p.download import snapshot_of
from b2p.notice import render_notice

REPO = Path(__file__).resolve().parents[2]
WHEN = dt.datetime(2026, 11, 22, 12, 0, tzinfo=dt.UTC)
PUBLIC_DOMAIN = "Public Domain"  # an exact ALLOW_LIST identifier: permissive


def _real(source: str) -> LockRow:
    """The committed data.lock's current 12001 row of a source (real licence text)."""
    rows = current_rows(read_lock(REPO / "data.lock"))
    return rows[(source, "12001")]


def _parquet(path: Path, n: int) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    pq.write_table(pa.table({"id": list(range(n))}), path)


def _layer(root: Path, source: str, co_no: int = 11, n: int = 3) -> Path:
    """Write a legacy data/<source>/co_no=NN/part.parquet (CO_NO 11 is Alachua, 12001);
    return the scope folder."""
    scope = root / source / f"co_no={co_no:02d}"
    _parquet(scope / "part.parquet", n)
    return scope


def _row(source: str, scope: Path | None, **changes: Any) -> LockRow:
    sha = snapshot_of(scope, WHEN.date()).sha256 if scope else "b" * 64
    data: dict[str, Any] = {
        "source": source,
        "county_fips": "12001",
        "url": "https://example.org/synthetic",
        "last_edit_date": dt.date(2026, 10, 1),
        "rows": 3,
        "distinct_ids": 3,
        "sha256": sha,
        "licence_text": PUBLIC_DOMAIN,
        "licence_class": "permissive",
        "fetched_at": WHEN,
    }
    return LockRow(**(data | changes))


def _lock(tmp: Path, rows: list[LockRow]) -> Path:
    path = tmp / "data.lock"
    path.write_bytes(canonical_bytes(DataLock(schema_version=1, entries=rows)))
    return path


def _plan(lock: Path, root: Path) -> dict[tuple[str, str | None], release.Decision]:
    return {(d.row.source, d.row.county_fips): d for d in release.plan(lock, root)}


@pytest.fixture
def env(tmp_path: Path) -> tuple[Path, Path]:
    root = tmp_path / "data"
    root.mkdir()
    return tmp_path, root


# Test 10: only redistributable layer rows become assets.
def test_only_permissive_and_attribution_layer_rows_become_assets(
    env: tuple[Path, Path],
) -> None:
    tmp, root = env
    perm = _row("rents-acs", _layer(root, "rents-acs"))
    attr = _real("transit-ntad").model_copy(
        update={"sha256": snapshot_of(_layer(root, "transit-ntad"), WHEN.date()).sha256}
    )
    pub = _real("zoning-verified").model_copy(
        update={
            "sha256": snapshot_of(_layer(root, "zoning-verified"), WHEN.date()).sha256
        }
    )
    lock = _lock(tmp, [perm, attr, pub])
    got = _plan(lock, root)
    assert got[("rents-acs", "12001")].action == "asset"
    assert got[("transit-ntad", "12001")].action == "asset"
    assert got[("zoning-verified", "12001")].action == "withheld"
    assert "public-record" in got[("zoning-verified", "12001")].reason


def test_a_lock_only_row_never_becomes_an_asset(env: tuple[Path, Path]) -> None:
    """A row whose source is not a layer (a vintage raw file, a geo build row, the Flix
    GTFS row) has no layer object to ship, even when its class is permissive."""
    tmp, root = env
    lock = _lock(tmp, [_row("census-vintages-acs5-b25031-2021", None)])
    got = _plan(lock, root)[("census-vintages-acs5-b25031-2021", "12001")]
    assert got.action == "withheld"
    assert "lock-only" in got.reason


@pytest.mark.parametrize("source", ["impact-fees", "transit-gtfs"])
def test_fetch_only_layers_are_left_out_of_every_asset(
    env: tuple[Path, Path], tmp_path: Path, source: str
) -> None:
    """Lead WP1 note (2026-11-22): impact-fees is fetch-only like transit-gtfs; its
    data is here and its sha matches, yet no asset, NOTICE line or manifest entry
    ships it as an asset."""
    tmp, root = env
    scope = _layer(root, source)
    fetch = _real(source).model_copy(
        update={"sha256": snapshot_of(scope, WHEN.date()).sha256}
    )
    perm = _row("rents-acs", _layer(root, "rents-acs"))
    lock = _lock(tmp, [fetch, perm])
    got = _plan(lock, root)[(source, "12001")]
    assert (got.action, got.reason) == ("withheld", "licence class fetch-only")
    out = tmp_path / "out"
    result = release.build(out, lock, root)
    assert result.problems == []
    assert sorted(p.name for p in (out / "assets").iterdir()) == ["rents-acs-12001.tar"]
    for tar in (out / "assets").iterdir():
        with tarfile.open(tar) as handle:
            assert all(source not in m.name for m in handle.getmembers())
    manifest = json.loads((out / "release.json").read_text())
    assert source not in {a["source"] for a in manifest["assets"]}
    assert {"source": source, "county_fips": "12001",
            "reason": "licence class fetch-only"} in manifest["withheld"]  # fmt: skip


def test_the_committed_lock_ships_no_fetch_only_public_record_or_counsel_row(
    env: tuple[Path, Path],
) -> None:
    _, root = env
    for d in release.plan(REPO / "data.lock", root):
        if d.action == "asset":  # needs data; the empty folder makes it missing
            raise AssertionError(f"{d.row.source} planned with no data")
        if d.row.licence_class not in ("permissive", "attribution"):
            assert d.action == "withheld"
        if d.row.source in ("impact-fees", "transit-gtfs", "transit-gtfs-flix-us"):
            assert d.action == "withheld"
        if d.row.source.startswith(("parcels-", "nal-", "sdf-")):
            assert d.reason == "counsel"


# Test 11: asset sha256 equals the lock sha256.
def test_asset_content_fingerprint_equals_the_lock_sha(
    env: tuple[Path, Path], tmp_path: Path
) -> None:
    tmp, root = env
    scope = _layer(root, "rents-acs", n=5)
    _parquet(scope / "extra" / "more.parquet", 2)
    row = _row("rents-acs", scope)
    out = tmp_path / "out"
    result = release.build(out, _lock(tmp, [row]), root)
    assert result.problems == []
    asset = json.loads((out / "release.json").read_text())["assets"][0]
    assert asset["lock_sha256"] == row.sha256
    body = (out / "assets" / "rents-acs-12001.tar").read_bytes()
    assert asset["file_sha256"] == hashlib.sha256(body).hexdigest()
    assert asset["bytes"] == len(body)
    unpacked = tmp_path / "unpacked"
    with tarfile.open(out / "assets" / "rents-acs-12001.tar") as handle:
        handle.extractall(unpacked, filter="data")
    assert snapshot_of(unpacked, WHEN.date()).sha256 == row.sha256


def test_a_byte_changed_layer_is_refused_and_nothing_is_published(
    env: tuple[Path, Path], tmp_path: Path
) -> None:
    tmp, root = env
    scope = _layer(root, "rents-acs")
    row = _row("rents-acs", scope)
    _parquet(scope / "part.parquet", 4)  # the planted change after the lock
    out = tmp_path / "out"
    result = release.build(out, _lock(tmp, [row]), root)
    assert any("sha256" in p and "rents-acs 12001" in p for p in result.problems)
    assert not out.exists()
    assert not [p for p in tmp_path.iterdir() if p.name.startswith(".out")]


def test_a_redistributable_row_whose_data_is_missing_is_refused(
    env: tuple[Path, Path], tmp_path: Path
) -> None:
    tmp, root = env
    out = tmp_path / "out"
    result = release.build(out, _lock(tmp, [_row("rents-acs", None)]), root)
    assert any("rents-acs 12001" in p and "missing" in p for p in result.problems)
    assert not out.exists()


def test_the_tar_bytes_are_deterministic(
    env: tuple[Path, Path], tmp_path: Path
) -> None:
    tmp, root = env
    scope = _layer(root, "rents-acs")
    lock = _lock(tmp, [_row("rents-acs", scope)])
    release.build(tmp_path / "a", lock, root)
    os.utime(scope / "part.parquet", (1, 1))
    release.build(tmp_path / "b", lock, root)
    a = (tmp_path / "a" / "assets" / "rents-acs-12001.tar").read_bytes()
    b = (tmp_path / "b" / "assets" / "rents-acs-12001.tar").read_bytes()
    assert a == b


# Test 12: size cap and one asset per county.
def test_an_asset_at_or_over_2_gib_is_refused_before_any_read(
    env: tuple[Path, Path], tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    tmp, root = env
    scope = _layer(root, "rents-acs")
    row = _row("rents-acs", scope)
    big = scope / "big.parquet"
    with big.open("wb") as handle:  # sparse: no 2 GiB is written or read
        handle.truncate(release.SIZE_CAP)

    def no_read(*_: object, **__: object) -> None:
        raise AssertionError("the over-cap asset was read")

    monkeypatch.setattr(release, "_write_asset", no_read)
    out = tmp_path / "out"
    result = release.build(out, _lock(tmp, [row]), root)
    assert any("2 GiB" in p and "rents-acs 12001" in p for p in result.problems)
    assert not out.exists()


def test_the_size_estimate_equals_the_written_tar(
    env: tuple[Path, Path], tmp_path: Path
) -> None:
    tmp, root = env
    scope = _layer(root, "rents-acs", n=50)
    _parquet(scope / ("x" * 120) / "long.parquet", 7)  # a GNU long name member
    out = tmp_path / "out"
    release.build(out, _lock(tmp, [_row("rents-acs", scope)]), root)
    tar = out / "assets" / "rents-acs-12001.tar"
    assert release.tar_size(release.members(scope)) == tar.stat().st_size


def test_assets_are_one_per_source_and_county(
    env: tuple[Path, Path], tmp_path: Path
) -> None:
    tmp, root = env
    a = _row("rents-acs", _layer(root, "rents-acs", co_no=11))
    b = _row("rents-acs", _layer(root, "rents-acs", co_no=13), county_fips="12005")
    out = tmp_path / "out"
    result = release.build(out, _lock(tmp, [a, b]), root)
    assert result.problems == []
    names = sorted(p.name for p in (out / "assets").iterdir())
    assert names == ["rents-acs-12001.tar", "rents-acs-12005.tar"]
    with tarfile.open(out / "assets" / "rents-acs-12005.tar") as handle:
        assert handle.getnames() == ["part.parquet"]


# Test 13: NOTICE from the same rows.
def test_the_release_notice_and_lock_are_the_lock_s_own(
    env: tuple[Path, Path], tmp_path: Path
) -> None:
    tmp, root = env
    lock = _lock(tmp, [_row("rents-acs", _layer(root, "rents-acs")), _real("nal-dor")])
    out = tmp_path / "out"
    release.build(out, lock, root)
    assert (out / "NOTICE").read_bytes() == render_notice(read_lock(lock))
    assert (out / "data.lock").read_bytes() == lock.read_bytes()
    sums = (out / "SHA256SUMS").read_text().splitlines()
    for line in sums:
        digest, name = line.split("  ")
        assert hashlib.sha256((out / name).read_bytes()).hexdigest() == digest
    assert {line.split("  ")[1] for line in sums} == {
        "NOTICE", "data.lock", "release.json", "assets/rents-acs-12001.tar"
    }  # fmt: skip


# Test 14: counsel gate.
@pytest.mark.parametrize(
    "source", ["parcels-fgio", "parcels-mapdata-dor-2020f", "nal-dor", "sdf-dor",
               "atoms", "atom-tables", "income-limits-fhfc"],
)  # fmt: skip
def test_counsel_sources_are_withheld_even_with_a_shipped_class(
    env: tuple[Path, Path], source: str, capsys: pytest.CaptureFixture[str]
) -> None:
    """RUNBOOK-v2 section 4 item 30: no Florida parcel, atom-table or FHFC asset ships
    before counsel answers, whatever class its row carries."""
    tmp, root = env
    lock = _lock(tmp, [_row(source, _layer(root, source))])
    got = _plan(lock, root)[(source, "12001")]
    assert (got.action, got.reason) == ("withheld", "counsel")
    release.build(tmp / "out", lock, root)
    assert f"withheld: counsel {source} 12001" in capsys.readouterr().out


def test_a_run_folder_s_atom_tables_are_never_read(
    env: tuple[Path, Path], tmp_path: Path
) -> None:
    """Assets come only from data.lock rows; atom tables in runs/ are not lock rows."""
    tmp, root = env
    _parquet(root / "runs" / "r1" / "atoms" / "12001.parquet", 2)
    out = tmp_path / "out"
    release.build(out, _lock(tmp, [_row("rents-acs", _layer(root, "rents-acs"))]), root)
    assert [p.name for p in (out / "assets").iterdir()] == ["rents-acs-12001.tar"]


def test_the_out_folder_must_not_exist(env: tuple[Path, Path], tmp_path: Path) -> None:
    tmp, root = env
    out = tmp_path / "out"
    out.mkdir()
    (out / "keep.txt").write_text("mine")
    result = release.build(out, _lock(tmp, []), root)
    assert result.problems == [f"refused: {out} exists; give a new folder"]
    assert (out / "keep.txt").read_text() == "mine"


def test_a_current_link_naming_another_lock_is_refused(
    env: tuple[Path, Path], tmp_path: Path
) -> None:
    tmp, root = env
    (root / "gen" / ("c" * 64)).mkdir(parents=True)
    (root / "current").symlink_to(f"gen/{'c' * 64}")
    lock = _lock(tmp, [_row("rents-acs", _layer(root, "rents-acs"))])
    result = release.build(tmp_path / "out", lock, root)
    assert any("data/current" in p for p in result.problems)


def test_cli_release_build_writes_the_folder_and_never_uploads(
    env: tuple[Path, Path], tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:  # fmt: skip
    from b2p import cli

    tmp, root = env
    lock = _lock(tmp, [_row("rents-acs", _layer(root, "rents-acs"))])
    monkeypatch.setenv("B2P_DATA_LOCK", str(lock))
    monkeypatch.setenv("B2P_DATA_DIR", str(root))
    out = tmp_path / "rel"
    sbom = ["--sbom", str(_sbom(tmp))]
    assert cli.main(["release", "build", "--out", str(out), *sbom]) == 0
    text = capsys.readouterr().out
    assert "asset: rents-acs 12001" in text
    assert "not uploaded" in text
    assert (out / "assets" / "rents-acs-12001.tar").is_file()
    assert (out / "sbom" / "app.cdx.json").is_file()
    assert cli.main(["release", "build", "--out", str(out), *sbom]) == 1


# Gate 1.7 checker LOW (2026-11-22): the CLI never builds a release without its SBOM.
def test_cli_release_build_without_sbom_is_refused_and_writes_nothing(
    env: tuple[Path, Path], tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:  # fmt: skip
    from b2p import cli

    tmp, root = env
    lock = _lock(tmp, [_row("rents-acs", _layer(root, "rents-acs"))])
    monkeypatch.setenv("B2P_DATA_LOCK", str(lock))
    monkeypatch.setenv("B2P_DATA_DIR", str(root))
    out = tmp_path / "rel"
    with pytest.raises(SystemExit) as exc:
        cli.main(["release", "build", "--out", str(out)])
    assert exc.value.code == 2
    assert "--sbom" in capsys.readouterr().err
    assert not out.exists()
    assert release.cli(out, None) == 1
    assert "make sbom-local" in capsys.readouterr().err
    assert not out.exists()


def test_make_release_calls_the_builder() -> None:
    text = (REPO / "Makefile").read_text()
    head, recipe = text.split("\nrelease:", 1)[1].split("\n", 1)
    recipe = recipe.split("\n\n", 1)[0]
    assert "b2p release build --out" in recipe
    # Gate 1.7 (R7d7): make release builds the offline SBOM first and puts it in
    # the release folder.
    assert "sbom-local" in head.split()
    assert '--sbom "$(SBOM_DIR)"' in recipe
    assert "SBOM_DIR ?= sbom/local" in text
    assert "release" in text.split(".PHONY:", 1)[1].split("\n", 1)[0]


# WP1 FIX (checker items, 2026-11-22), written before the code.
SHIPPABLE_NOW = {
    "census-seq-vintages", "census-vintages", "construction-cost-bps",
    "counties-census", "fit-vintages", "housing-units-pep", "nfip-policies",
    "permits-bps", "places-census", "rents-acs", "roads-tiger", "transit-ntad",
    "zoning-proxy",
}  # fmt: skip


def test_the_shippable_allowlist_is_the_thirteen_reviewed_layers() -> None:
    assert set(release.SHIPPABLE_LAYERS) == SHIPPABLE_NOW


def test_a_permissive_layer_outside_the_allowlist_is_withheld(
    env: tuple[Path, Path],
) -> None:
    """Fail closed: a layer with a manifest and a shipped class still needs a reviewed
    allowlist entry (flood-nfhl has a layer manifest but is not reviewed to ship)."""
    tmp, root = env
    lock = _lock(tmp, [_row("flood-nfhl", _layer(root, "flood-nfhl"))])
    got = _plan(lock, root)[("flood-nfhl", "12001")]
    assert (got.action, got.short) == ("withheld", "not-allowlisted")
    assert "allowlist" in got.reason


@pytest.mark.parametrize(
    "column", ["OWN_NAME", "owner_addr", "parcel_id", "PARCELID", "situs_addr",
               "PHY_ADDR1", "mail_city", "MAILING_ZIP"],
)  # fmt: skip
def test_an_asset_with_a_personal_column_is_refused(
    env: tuple[Path, Path], tmp_path: Path, column: str
) -> None:
    tmp, root = env
    scope = root / "rents-acs" / "co_no=11"
    scope.mkdir(parents=True)
    pq.write_table(pa.table({"id": [1], column: ["x"]}), scope / "part.parquet")
    out = tmp_path / "out"
    result = release.build(out, _lock(tmp, [_row("rents-acs", scope)]), root)
    assert any(column in p and "rents-acs 12001" in p for p in result.problems)
    assert not out.exists()


def test_a_symlinked_parquet_is_never_read_or_packed(
    env: tuple[Path, Path], tmp_path: Path
) -> None:
    tmp, root = env
    scope = _layer(root, "rents-acs")
    row = _row("rents-acs", scope)
    outside = tmp_path / "elsewhere"
    _parquet(outside / "secret.parquet", 2)
    (scope / "linked.parquet").symlink_to(outside / "secret.parquet")
    (scope / "linkdir").symlink_to(outside, target_is_directory=True)
    assert [m[0] for m in release.members(scope)] == ["part.parquet"]
    out = tmp_path / "out"
    result = release.build(out, _lock(tmp, [row]), root)
    assert result.problems == []
    with tarfile.open(out / "assets" / "rents-acs-12001.tar") as handle:
        assert handle.getnames() == ["part.parquet"]


def test_the_lock_is_read_once(
    env: tuple[Path, Path], tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """data.lock changed while assets are written: the release keeps the bytes it
    decided on, and its NOTICE is of those rows."""
    tmp, root = env
    lock = _lock(tmp, [_row("rents-acs", _layer(root, "rents-acs"))])
    first = lock.read_bytes()
    real = release._write_asset

    def write_and_swap(*args: Any) -> tuple[str, str, int]:
        lock.write_bytes(canonical_bytes(DataLock(schema_version=1, entries=[])))
        return real(*args)

    monkeypatch.setattr(release, "_write_asset", write_and_swap)
    out = tmp_path / "out"
    assert release.build(out, lock, root).problems == []
    assert (out / "data.lock").read_bytes() == first
    assert (out / "NOTICE").read_bytes() == render_notice(
        DataLock.model_validate_json(first)
    )


def test_a_failed_build_leaves_no_new_parent_folder(
    env: tuple[Path, Path], tmp_path: Path
) -> None:
    tmp, root = env
    scope = _layer(root, "rents-acs")
    row = _row("rents-acs", scope)
    _parquet(scope / "part.parquet", 4)  # sha mismatch: fails inside the assembly
    out = tmp_path / "new" / "deeper" / "out"
    assert release.build(out, _lock(tmp, [row]), root).problems
    assert not (tmp_path / "new").exists()


@pytest.mark.parametrize("length", [99, 100, 101, 180])
def test_tar_size_at_the_100_byte_name_boundary(
    env: tuple[Path, Path], tmp_path: Path, length: int
) -> None:
    tmp, root = env
    scope = root / "rents-acs" / "co_no=11"
    rel = "d" * (length - len("/p.parquet")) + "/p.parquet"
    assert len(rel.encode()) == length
    _parquet(scope / rel, 3)
    out = tmp_path / "out"
    assert (
        release.build(out, _lock(tmp, [_row("rents-acs", scope)]), root).problems == []
    )
    tar = out / "assets" / "rents-acs-12001.tar"
    assert release.tar_size(release.members(scope)) == tar.stat().st_size
    with tarfile.open(tar) as handle:
        assert handle.getnames() == [rel]


# Gate 1.7 (R7d7, 2026-11-22): the SBOM is a release file, listed and summed.
def _sbom(tmp: Path, **override: bytes) -> Path:
    folder = tmp / "sbom"
    folder.mkdir()
    cdx = json.dumps({"bomFormat": "CycloneDX", "components": []}).encode()
    files = {"python.cdx.json": cdx, "app.cdx.json": cdx, "licences.md": b"# l\n"}
    for name, body in (files | override).items():
        if body:
            (folder / name).write_bytes(body)
    return folder


def test_the_sbom_ships_in_the_release_and_in_sha256sums(
    env: tuple[Path, Path], tmp_path: Path
) -> None:
    tmp, root = env
    lock = _lock(tmp, [_row("rents-acs", _layer(root, "rents-acs"))])
    sbom = _sbom(tmp)
    out = tmp_path / "out"
    assert release.build(out, lock, root, sbom=sbom).problems == []
    sums = (out / "SHA256SUMS").read_text().splitlines()
    names = {line.split("  ")[1] for line in sums}
    want = {f"sbom/{n}" for n in release.SBOM_FILES}
    assert want <= names
    for name in release.SBOM_FILES:
        assert (out / "sbom" / name).read_bytes() == (sbom / name).read_bytes()
    meta = json.loads((out / "release.json").read_text())
    assert [s["file"] for s in meta["sbom"]] == sorted(want)


@pytest.mark.parametrize(
    "override",
    [{"app.cdx.json": b""}, {"python.cdx.json": b'{"bomFormat": "SPDX"}'},
     {"app.cdx.json": b"not json"}],
)  # fmt: skip
def test_a_missing_or_wrong_sbom_refuses_the_release(
    env: tuple[Path, Path], tmp_path: Path, override: dict[str, bytes]
) -> None:
    tmp, root = env
    lock = _lock(tmp, [_row("rents-acs", _layer(root, "rents-acs"))])
    out = tmp_path / "out"
    result = release.build(out, lock, root, sbom=_sbom(tmp, **override))
    assert result.problems and "sbom" in result.problems[0]
    assert not out.exists()


@pytest.mark.parametrize(
    "column", ["owner_occupied", "ownership_share", "renter_vs_owner", "mailing",
               "gmail", "Owner-Occupied units"],
)  # fmt: skip
def test_a_tenure_column_is_not_a_personal_column(
    env: tuple[Path, Path], tmp_path: Path, column: str
) -> None:
    # lead decision 2026-11-22: one token rule for publish and release
    # (b2p.personal.personal_key), so a release never refuses ACS tenure columns
    tmp, root = env
    scope = root / "rents-acs" / "co_no=11"
    scope.mkdir(parents=True)
    pq.write_table(pa.table({"id": [1], column: [0.5]}), scope / "part.parquet")
    assert release.personal_columns(release.members(scope)) == []
