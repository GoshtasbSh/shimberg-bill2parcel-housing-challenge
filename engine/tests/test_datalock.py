# These tests check data.lock (06-DESIGN D-2.3, ARCH-3): one row per source and
# county, canonical bytes, append only, and a writer that fails closed on refused or
# unclassified licences. Every row here is synthetic. Session V03 made them; V06 let
# the committed data.lock hold the state geo build rows (b2p geo build) and no others.
import datetime as dt
import hashlib
import json
import re
from pathlib import Path
from typing import Any

import pytest
from b2p.datalock import (
    DataLock,
    LockError,
    LockRow,
    append_rows,
    canonical_bytes,
    check_append_only,
    current_rows,
    lock_path,
    read_lock,
    write_lock,
)
from pydantic import ValidationError

REPO = Path(__file__).resolve().parents[2]
SHA = "a" * 64
WHEN = dt.datetime(2026, 11, 5, 12, 0, tzinfo=dt.UTC)


def row(**changes: Any) -> LockRow:
    data: dict[str, Any] = {
        "source": "syn-layer",
        "county_fips": "12001",
        "url": "https://example.org/synthetic",
        "last_edit_date": dt.date(2026, 10, 1),
        "rows": 3,
        "distinct_ids": 3,
        "sha256": SHA,
        # An exact licence identifier: since review round 3 only exact identifiers
        # and reviewed real texts class as usable, so no synthetic note is appended.
        "licence_text": "Public Domain",
        "licence_class": "permissive",
        "fetched_at": WHEN,
    }
    return LockRow(**(data | changes))


def test_committed_data_lock_rows_are_geo_build_rows_and_canonical() -> None:
    from b2p.datalock import row_problems
    from b2p.geo import load_pack

    path = REPO / "data.lock"
    lock = read_lock(path)
    geo_sources = {
        spec.source
        for pack in sorted((REPO / "states").glob("*.yaml"))
        for group in (
            load_pack(pack).geo.display.layers,
            load_pack(pack).geo.point_join,
        )
        for spec in group.values()
    }
    # Session F3 (run 9): the context state file of each pack (geo.display.context).
    geo_sources |= {
        ctx.source
        for pack in sorted((REPO / "states").glob("*.yaml"))
        if (ctx := load_pack(pack).geo.display.context) is not None
    }
    # The V06 geo build wrote the first committed rows. Session V11a WP1 adds the real
    # Alachua layer fetch rows (D-2.3 ships data.lock) and the lock-only GTFS sources
    # of layers/transit-gtfs/licences.yaml; any other source is refused here.
    from b2p.gtfs_licences import load_register

    layer_ids = {p.parent.name for p in (REPO / "layers").glob("*/manifest.yaml")}
    lock_only = {a.lock.source for a in load_register().agencies if a.lock}
    allowed = geo_sources | layer_ids | lock_only
    # Session V11b: one row per vintage object of the D-1.38 vintage layers.
    # Session V15: census-vintages ACS and BPS objects and the nal-prior-dor roll.
    from b2p.vintage import CENSUS, DATABOOK, PARCELS, PRIOR_NAL

    # Session V20: the fit-only layers (census-seq-vintages ACS5 seq objects 2018-2020,
    # housing-units-pep county estimate files, fit-vintages H.15 and NFIP years).
    vintages = re.compile(
        rf"({PARCELS}-20\d\dF|{DATABOOK}-20\d\d-[a-z-]+|{CENSUS}-[a-z0-9-]+-20\d\d"
        rf"|{PRIOR_NAL}-20\d\dF"
        r"|census-seq-vintages-[a-z0-9-]+-20\d\d|housing-units-pep-co-est20\d\d-[a-z]+-\d\d"
        r"|fit-vintages-[a-z0-9-]+-20\d\d)".lower()
    )
    sources = {r.source for r in lock.entries if not vintages.fullmatch(r.source)}
    assert sources <= allowed
    assert all(r.county_fips in (None, "12001") for r in lock.entries)  # Alachua only
    assert all(row_problems(r) == [] for r in lock.entries)
    assert canonical_bytes(lock) == path.read_bytes()


def test_lock_path_follows_the_variable(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("B2P_DATA_LOCK", str(tmp_path / "x.lock"))
    assert lock_path() == tmp_path / "x.lock"
    monkeypatch.delenv("B2P_DATA_LOCK")
    assert lock_path() == REPO / "data.lock"


def test_canonical_bytes_are_stable_sorted_and_end_with_a_newline(
    tmp_path: Path,
) -> None:
    lock = DataLock(schema_version=1, entries=[row(), row(county_fips="09001")])
    body = canonical_bytes(lock)
    assert body == canonical_bytes(DataLock.model_validate_json(body))
    assert body.endswith(b"}\n")
    parsed = json.loads(body)
    assert list(parsed) == sorted(parsed)
    assert list(parsed["entries"][0]) == sorted(parsed["entries"][0])
    assert parsed["entries"][0]["fetched_at"] == "2026-11-05T12:00:00Z"
    path = tmp_path / "data.lock"
    sha = write_lock(path, lock)
    assert path.read_bytes() == body
    assert sha == hashlib.sha256(body).hexdigest()


def test_writer_refuses_an_unclassified_licence(tmp_path: Path) -> None:
    bad = row(
        licence_text="no license stated by publisher", licence_class="unclassified"
    )
    with pytest.raises(LockError, match="unclassified"):
        append_rows(tmp_path / "data.lock", [bad])
    assert not (tmp_path / "data.lock").exists()


def test_writer_refuses_a_refused_licence(tmp_path: Path) -> None:
    bad = row(licence_text="CC BY-NC 4.0", licence_class="refused")
    with pytest.raises(LockError, match="refused"):
        append_rows(tmp_path / "data.lock", [bad])


def test_writer_refuses_a_class_that_does_not_match_the_text(tmp_path: Path) -> None:
    bad = row(licence_text="CC-BY-SA 4.0", licence_class="permissive")
    with pytest.raises(LockError, match="share-alike"):
        append_rows(tmp_path / "data.lock", [bad])


def test_licence_text_must_not_be_empty() -> None:
    with pytest.raises(ValidationError):
        row(licence_text="")


def test_fetched_at_must_be_utc() -> None:
    with pytest.raises(ValidationError):
        row(fetched_at=dt.datetime(2026, 11, 5, 12, 0))
    other = dt.timezone(dt.timedelta(hours=-5))
    with pytest.raises(ValidationError):
        row(fetched_at=dt.datetime(2026, 11, 5, 7, 0, tzinfo=other))


def test_last_edit_date_may_be_labelled_not_found() -> None:
    assert row(last_edit_date="NOT FOUND").last_edit_date == "NOT FOUND"
    with pytest.raises(ValidationError):
        row(last_edit_date=None)


def test_county_fips_outside_the_registry_is_refused_and_none_means_statewide() -> None:
    with pytest.raises(ValidationError):
        row(county_fips="99001")
    assert row(county_fips=None).county_fips is None


def test_append_only_refuses_an_edited_or_removed_row(tmp_path: Path) -> None:
    path = tmp_path / "data.lock"
    append_rows(path, [row(), row(county_fips="12003")])
    old = read_lock(path)
    edited = DataLock(schema_version=1, entries=[row(rows=4), row(county_fips="12003")])
    with pytest.raises(LockError, match="edited or removed"):
        write_lock(path, edited)
    removed = DataLock(schema_version=1, entries=[row(county_fips="12003")])
    with pytest.raises(LockError, match="edited or removed"):
        write_lock(path, removed)
    with pytest.raises(LockError):
        check_append_only(old, removed)
    assert read_lock(path) == old


def test_an_updated_source_gets_a_new_row_and_the_latest_is_current(
    tmp_path: Path,
) -> None:
    path = tmp_path / "data.lock"
    append_rows(path, [row()])
    later = WHEN + dt.timedelta(days=1)
    append_rows(path, [row(sha256="b" * 64, rows=4, distinct_ids=4, fetched_at=later)])
    lock = read_lock(path)
    assert [r.sha256 for r in lock.entries] == [SHA, "b" * 64]
    assert current_rows(lock)[("syn-layer", "12001")].sha256 == "b" * 64


def test_an_unchanged_source_adds_no_row(tmp_path: Path) -> None:
    path = tmp_path / "data.lock"
    first = append_rows(path, [row()])
    again = append_rows(path, [row(fetched_at=WHEN + dt.timedelta(hours=1))])
    assert first == again
    assert len(read_lock(path).entries) == 1


def test_the_write_leaves_no_temp_file(tmp_path: Path) -> None:
    append_rows(tmp_path / "data.lock", [row()])
    assert sorted(p.name for p in tmp_path.iterdir()) == ["data.lock"]


def test_pinned_survives_a_concurrent_swap_of_current(tmp_path: Path) -> None:
    # Review round 5, BUG-3: os.readlink(data/current) can fail with EINVAL on APFS
    # while _swap_current renames a new link over it; pinned() turned that into a
    # LockError, so a store build or begin_run could crash during a fetch.
    import threading

    from b2p.datalock import _swap_current, pinned

    a, b = "a" * 64, "b" * 64
    (tmp_path / "gen" / a).mkdir(parents=True)
    (tmp_path / "gen" / b).mkdir(parents=True)
    _swap_current(tmp_path, a)
    stop = threading.Event()

    def swapper() -> None:
        i = 0
        while not stop.is_set():
            _swap_current(tmp_path, (a, b)[i % 2])
            i += 1

    t = threading.Thread(target=swapper)
    t.start()
    bad: list[str] = []
    try:
        for _ in range(100_000):
            try:
                got = pinned(tmp_path).lock_sha
            except LockError as exc:
                bad.append(str(exc))
                continue
            if got not in (a, b):
                bad.append(repr(got))
    finally:
        stop.set()
        t.join()
    assert bad == [], f"{len(bad)} reads failed, first {bad[:1]}"


def test_pinned_still_refuses_a_current_that_is_not_a_link(tmp_path: Path) -> None:
    from b2p.datalock import pinned

    (tmp_path / "current").mkdir()
    with pytest.raises(LockError, match="not a symbolic link"):
        pinned(tmp_path)
