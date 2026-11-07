# These tests check the GTFS licence register and the lock-only GTFS fetch of
# b2p.gtfs_licences (D-1.37, D-2.3). Session V11a WP1 made them; feeds are synthetic
# zips served from 127.0.0.1, so no test touches the network.
import copy
import hashlib
import io
import zipfile
from pathlib import Path

import pytest
from b2p import manifests
from b2p.datalock import (
    LockError,
    _make_gen,
    _swap_current,
    current_lock_sha,
    lock_path,
    read_lock,
    verify_lock,
)
from b2p.gtfs_licences import (
    COUNTY_BOX,
    Box,
    Register,
    count_stops,
    headway_allowed,
    load_register,
    lock_entries,
    lock_feed,
    parse_register,
    rail_only_label,
)
from b2p.rules import read_yaml
from pydantic import ValidationError
from synth import local_server

LABEL = "major stops: rail only, bus headway not licensed"
HEAD = "stop_id,stop_name,stop_lat,stop_lon,location_type"
FEED = "/gtfs/synthetic-us.zip"


def agency(**over: object) -> dict[str, object]:
    row: dict[str, object] = {
        "agency": "Synthetic Transit",
        "county_fips": "12001",
        "mode": "bus",
        "feed_id": "syn-feed",
        "feed_url": "https://example.org" + FEED,
        "licence_url": "https://example.org/licence",
        "licence_quote": "NOT FOUND",
        "licence_class": "unclassified",
        "derived_use_allowed": "unknown",
        "access_date": "2026-11-07",
        "decisive_clause": "synthetic",
    }
    return row | over


def register(*rows: dict[str, object]) -> dict[str, object]:
    return {"schema_version": 1, "rail_only_label": LABEL, "agencies": list(rows)}


def gtfs(rows: list[str]) -> bytes:
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
        archive.writestr("stops.txt", "\n".join([HEAD, *rows]) + "\n")
    return buffer.getvalue()


# Two stops inside the Alachua box, one outside, one station inside (not a boarding
# point). Coordinates are synthetic.
SYN_ROWS = [
    "a1,Synthetic In 1,29.65,-82.32,0",
    "a2,Synthetic In 2,29.70,-82.40,",
    "o1,Synthetic Out,28.50,-81.40,0",
    "s1,Synthetic Station,29.66,-82.33,1",
]


def test_real_register_loads_and_rts_is_rail_only() -> None:
    reg = load_register()
    assert {a.county_fips for a in reg.agencies} == {"12001"}
    assert reg.rail_only_label == LABEL
    assert not headway_allowed(11, "rts-fall-2026", reg)
    assert not headway_allowed("12001", "rts-fall-2026", reg)
    assert rail_only_label(11, reg) == LABEL
    assert not any(a.derived_use_allowed is True for a in reg.agencies)


def test_real_register_is_read_through_read_yaml() -> None:
    from b2p.gtfs_licences import REGISTER

    assert parse_register(read_yaml(REGISTER)) == load_register()


def test_licensed_feed_gives_headway_and_no_label() -> None:
    reg = parse_register(
        register(
            agency(
                licence_quote="CC BY 4.0",
                licence_class="attribution",
                derived_use_allowed=True,
            )
        )
    )
    assert headway_allowed(11, "syn-feed", reg)
    assert not headway_allowed(11, "other-feed", reg)
    assert not headway_allowed(12, "syn-feed", reg)  # DOR 12 is not 12001
    with pytest.raises(ValueError, match="DOR county"):
        headway_allowed(1, "syn-feed", reg)
    assert rail_only_label(11, reg) is None


@pytest.mark.parametrize(
    "bad",
    [
        {"derived_use_allowed": True},  # quote NOT FOUND
        {"derived_use_allowed": True, "licence_quote": "see website"},  # unclassified
        {"derived_use_allowed": True, "licence_quote": "CC BY-NC 4.0"},  # refused
        {  # class field disagrees with the quote's class
            "derived_use_allowed": True,
            "licence_quote": "CC BY 4.0",
            "licence_class": "permissive",
        },
        {  # public domain listing without a licence URL
            "derived_use_allowed": True,
            "licence_quote": "Public Domain",
            "licence_class": "permissive",
            "licence_url": "NOT FOUND",
        },
        {"derived_use_allowed": "yes"},
        {"derived_use_allowed": "true"},
        {"feed_id": None},  # feed_url given
        {"feed_url": "NOT FOUND"},  # feed_id given
        {"feed_url": "http://example.org/feed.zip"},  # not https
        {"licence_class": "open"},
        {"licence_quote": ""},
        {"access_date": "07/11/2026"},
        {"county_fips": "99001"},
        {"extra": 1},
        {"lock": {"source": "flix-us", "licence_text": "x"}},  # prefix
        {"lock": {"source": "transit-gtfs-x", "licence_text": ""}},
    ],
)
def test_bad_rows_are_refused(bad: dict[str, object]) -> None:
    with pytest.raises(ValidationError):
        parse_register(register(agency(**bad)))


def test_lock_needs_a_feed_and_unique_ids() -> None:
    lock = {"source": "transit-gtfs-syn", "licence_text": "x"}
    with pytest.raises(ValidationError):
        parse_register(register(agency(feed_id=None, feed_url="NOT FOUND", lock=lock)))
    with pytest.raises(ValidationError):
        parse_register(register(agency(), agency()))
    with pytest.raises(ValidationError):
        parse_register(register(agency(lock=lock), agency(feed_id="syn-2", lock=lock)))


def test_count_stops_keeps_boarding_stops_in_the_box(tmp_path: Path) -> None:
    path = tmp_path / "f.zip"
    path.write_bytes(gtfs(SYN_ROWS))
    got = count_stops(path, COUNTY_BOX["12001"])
    assert (got.stops, got.inside, got.distinct_inside) == (3, 2, 2)
    assert count_stops(path, Box(0.0, 0.0, 1.0, 1.0)).inside == 0


def test_count_stops_refuses_bad_feeds(tmp_path: Path) -> None:
    path = tmp_path / "f.zip"
    path.write_bytes(gtfs(["a1,Bad,north,-82.3,0"]))
    with pytest.raises(ValueError, match="coordinates"):
        count_stops(path, COUNTY_BOX["12001"])
    path.write_bytes(b"not a zip")
    with pytest.raises(ValueError):
        count_stops(path, COUNTY_BOX["12001"])


LOCK_TEXT = "Synthetic GTFS feed: no licence text found (synthetic test text)."


def _lock_reg() -> Register:
    lock = {"source": "transit-gtfs-syn", "licence_text": LOCK_TEXT}
    return parse_register(register(agency(lock=lock)))


def _serve(monkeypatch: pytest.MonkeyPatch, tmp_path: Path, base: str) -> Path:
    root = tmp_path / "data"
    monkeypatch.setenv("B2P_DATA_DIR", str(root))
    monkeypatch.setenv("B2P_TRANSIT_GTFS_BASE_URL", base)
    return root


def test_unreviewed_lock_feed_is_refused_before_download(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    routes: dict[str, bytes] = {}  # nothing served: a download would fail differently
    with local_server(routes) as base:
        root = _serve(monkeypatch, tmp_path, base)
        (entry,) = lock_entries(11, _lock_reg())
        with pytest.raises(LockError, match="fail closed"):
            lock_feed(entry, root)
    assert read_lock(lock_path()).entries == []
    assert not (root / "tmp").exists()


def test_real_flix_lock_text_is_reviewed_and_a_changed_text_fails_closed() -> None:
    # Team lead STATUS Decisions row "V11a licence classes" (2026-11-07): fetch-only.
    (flix,) = [e for e in lock_entries(11) if e.feed_id == "flix-generic-us"]
    assert flix.lock is not None
    assert manifests.classify_licence(flix.lock.licence_text) == "fetch-only"
    text = flix.lock.licence_text.replace("Flix", "Flux", 1)
    lock = flix.lock.model_copy(update={"licence_text": text})
    with pytest.raises(LockError, match="unclassified"):
        lock_feed(flix.model_copy(update={"lock": lock}), Path("/nonexistent-b2p-root"))


def test_reviewed_lock_feed_writes_one_row(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    review = hashlib.sha256(manifests._normalise(LOCK_TEXT).encode()).hexdigest()
    monkeypatch.setitem(manifests._REVIEWED_CLASS, review, "fetch-only")
    body = gtfs(SYN_ROWS)
    with local_server({FEED: body}) as base:
        root = _serve(monkeypatch, tmp_path, base)
        (entry,) = lock_entries(11, _lock_reg())
        row = lock_feed(entry, root)
        again = lock_feed(entry, root)  # unchanged: no second row
    (only,) = read_lock(lock_path()).entries
    assert only == row and again.sha256 == row.sha256
    assert row.source == "transit-gtfs-syn" and row.county_fips == "12001"
    assert row.url == "https://example.org" + FEED
    assert (row.rows, row.distinct_ids) == (2, 2)
    assert row.sha256 == hashlib.sha256(body).hexdigest()
    assert row.licence_class == "fetch-only" and row.licence_text == LOCK_TEXT
    assert list((root / "tmp").iterdir()) == []  # the zip is deleted
    assert verify_lock(lock_path(), root) == []


def test_lock_only_row_moves_current_generation(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    review = hashlib.sha256(manifests._normalise(LOCK_TEXT).encode()).hexdigest()
    monkeypatch.setitem(manifests._REVIEWED_CLASS, review, "fetch-only")
    with local_server({FEED: gtfs(SYN_ROWS)}) as base:
        root = _serve(monkeypatch, tmp_path, base)
        root.mkdir(parents=True)
        old = current_lock_sha(lock_path())
        _make_gen(root, old, {})
        _swap_current(root, old)
        (entry,) = lock_entries(11, _lock_reg())
        lock_feed(entry, root)
    new = current_lock_sha(lock_path())
    assert new != old
    assert (root / "current").readlink() == Path(f"gen/{new}")
    assert verify_lock(lock_path(), root) == []


def test_register_models_are_frozen() -> None:
    reg = load_register()
    with pytest.raises(ValidationError):
        reg.agencies[0].derived_use_allowed = True
    assert copy.deepcopy(reg) == reg
