# These tests check the NOTICE generator (D-4.9, D-3.15): NOTICE is rendered from
# data.lock's current rows only, in deterministic bytes, and lists fetch-only,
# share-alike and public-record sources as not redistributed. Every multi-row lock here
# is synthetic. Session V03 made them; the provenance panel test joins the NOTICE
# test below in V28 so the panel and NOTICE are proved from the same lock.
import datetime as dt
from pathlib import Path
from typing import Any

import pytest
from b2p.datalock import DataLock, LockRow, read_lock
from b2p.notice import EMPTY_LINE, notice_path, render_notice

REPO = Path(__file__).resolve().parents[2]
WHEN = dt.datetime(2026, 11, 5, 12, 0, tzinfo=dt.UTC)


def row(**changes: Any) -> LockRow:
    data: dict[str, Any] = {
        "source": "syn-a",
        "county_fips": "12001",
        "url": "https://example.org/synthetic-a",
        "last_edit_date": dt.date(2026, 10, 1),
        "rows": 3,
        "distinct_ids": 3,
        "sha256": "a" * 64,
        "licence_text": "Public domain. U.S. Government work.",
        "licence_class": "permissive",
        "fetched_at": WHEN,
    }
    return LockRow(**(data | changes))


def synthetic_lock() -> DataLock:
    return DataLock(
        schema_version=1,
        entries=[
            row(),
            row(county_fips="12003", sha256="b" * 64),
            row(sha256="c" * 64, fetched_at=WHEN + dt.timedelta(days=1)),  # newer
            row(
                source="syn-b",
                county_fips=None,
                url="https://example.org/synthetic-b",
                licence_text="CC BY 4.0. Attribution required:\nCredit the synthetic"
                " source.\n\n  Indented line kept.",
                licence_class="attribution",
                last_edit_date="NOT FOUND",
            ),
            row(
                source="syn-c",
                licence_text="Public record under Florida Statutes chapter 119.",
                licence_class="public-record",
            ),
            row(
                source="syn-d",
                licence_text="Creative Commons Attribution-ShareAlike 4.0",
                licence_class="share-alike",
            ),
            row(
                source="syn-e",
                licence_text="No redistribution; fetch from the source.",
                licence_class="fetch-only",
            ),
        ],
    )


def test_notice_equals_render_of_data_lock_committed_and_synthetic() -> None:
    # V28: the provenance panel joins this test (same lock, same rows).
    committed = render_notice(read_lock(REPO / "data.lock"))
    assert (REPO / "NOTICE").read_bytes() == committed
    if not read_lock(REPO / "data.lock").entries:
        assert committed.decode().rstrip("\n").endswith(EMPTY_LINE)
    text = render_notice(synthetic_lock()).decode()
    assert text == render_notice(synthetic_lock()).decode()  # deterministic
    # Latest row per source and county: syn-a 12001 shows the newer fetch date only.
    a = text[text.index("syn-a") : text.index("syn-b")]
    assert "2026-11-06" in a and "12001" in a and "12003" in a
    # Verbatim licence text, every line quoted.
    quoted = "> CC BY 4.0. Attribution required:\n> Credit the synthetic source.\n>\n"
    assert quoted in text
    assert ">   Indented line kept." in text
    assert "NOT FOUND" in text and "statewide" in text
    for source in ("syn-c", "syn-d", "syn-e"):
        part = text[text.index(f"Source: {source}") :].split("\n\n")[0]
        assert "not redistributed" in part, source
    # syn-a and syn-b are permissive and attribution but have no layers/ manifest:
    # lock-only rows never ship (release.withheld), so NOTICE never says they do.
    for source in ("syn-a", "syn-b"):
        part = text[text.index(f"Source: {source}") :].split("\n\n")[0]
        assert "(not redistributed: lock-only row" in part, source
    assert text.index("syn-a") < text.index("syn-b") < text.index("syn-e")
    assert "—" not in text


def test_notice_path_sits_beside_the_lock(tmp_path: Path) -> None:
    assert notice_path(tmp_path / "data.lock") == tmp_path / "NOTICE"


def test_cli_check_and_write(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    from b2p.cli import main
    from b2p.datalock import canonical_bytes

    lock = tmp_path / "data.lock"
    lock.write_bytes(canonical_bytes(synthetic_lock()))
    monkeypatch.setenv("B2P_DATA_LOCK", str(lock))
    assert main(["data", "notice", "--check"]) == 1
    assert "stale" in capsys.readouterr().err
    assert main(["data", "notice"]) == 0
    assert (tmp_path / "NOTICE").read_bytes() == render_notice(synthetic_lock())
    assert main(["data", "notice", "--check"]) == 0


def test_a_layer_with_several_source_files_lists_them_all(tmp_path: Path) -> None:
    # V20-vac checker LOW: rents-acs reads six summary files; the lock row keeps the
    # manifest's one source_url, so NOTICE lists the manifest's source_files too
    layer = tmp_path / "syn-a"
    layer.mkdir()
    real = (REPO / "layers" / "rents-acs" / "manifest.yaml").read_text()
    real = real.split("\nsource_files:\n")[0] + "\n"  # the real list, replaced below
    files = ["https://example.org/synthetic-a", "https://example.org/synthetic-a2"]
    text = (
        real.replace("id: rents-acs", "id: syn-a", 1)
        + "source_files:\n"
        + "".join(f"- {u}\n" for u in files)
    )
    (layer / "manifest.yaml").write_text(text)
    out = render_notice(synthetic_lock(), layers=tmp_path).decode()
    part = out[out.index("Source: syn-a") :].split("\n\n")[0]
    assert (
        "Files:\n- https://example.org/synthetic-a\n- https://example.org/synthetic-a2"
        in part
    )
    other = out[out.index("Source: syn-e") :].split("\n\n")[0]
    assert "Files:" not in other


def test_the_committed_notice_lists_every_rents_acs_file() -> None:
    text = (REPO / "NOTICE").read_text()
    part = text[text.index("Source: rents-acs") :].split("\n\n")[0]
    for table in ("b25031", "b25111", "b25002", "b25004", "b26001", "b01003"):
        assert f"acsdt5y2024-{table}.dat" in part, table


# Gate 2.4 (release checklist item 2, 2026-11-22): NOTICE says "redistributed" only for
# a source make release ships as an asset; every other row names why it does not ship.
def test_notice_says_redistributed_only_for_release_assets() -> None:
    from b2p import release

    text = render_notice(
        DataLock(
            schema_version=1,
            entries=[
                row(source="rents-acs"),  # reviewed allowlist: ships
                row(source="syn-a"),  # permissive, lock-only
                row(source="flood-nfhl"),  # permissive layer, not allowlisted
                row(source="nal-dor"),  # counsel
                row(source="syn-e", licence_class="fetch-only"),
            ],
        )
    ).decode()

    def label(source: str) -> str:
        part = text[text.index(f"Source: {source}\n") :]
        return part.split("\n")[1]

    assert label("rents-acs") == (
        "Licence class: permissive (redistributed: a release asset)"
    )
    assert label("syn-a").endswith("(not redistributed: lock-only row, no layer)")
    assert label("flood-nfhl").endswith(
        "(not redistributed: not in the reviewed release allowlist)"
    )
    assert label("nal-dor").endswith("(not redistributed: held until counsel answers)")
    assert label("syn-e") == "Licence class: fetch-only (not redistributed)"
    assert "rents-acs" in release.SHIPPABLE_LAYERS


def test_every_committed_notice_label_matches_the_release_decision() -> None:
    from b2p import release
    from b2p.datalock import current_rows

    text = (REPO / "NOTICE").read_text()
    lock = read_lock(REPO / "data.lock")
    by_source = {r.source: r for r in current_rows(lock).values()}
    shipped = 0
    for block in text.split("\nSource: ")[1:]:
        source, cls_line = block.split("\n")[:2]
        held = release.withheld(by_source[source])
        if held is None:
            shipped += 1
            assert cls_line.endswith("(redistributed: a release asset)"), source
        else:
            assert "(not redistributed" in cls_line, source
    assert shipped == len(release.SHIPPABLE_LAYERS)
