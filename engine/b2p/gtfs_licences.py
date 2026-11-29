"""This module holds the GTFS licence register of D-1.37 and the lock-only GTFS fetch of
D-2.3. Session V11a WP1 (DT-2) made it.

layers/transit-gtfs/licences.yaml lists every transit agency checked per county, read
only through b2p.rules.read_yaml into strict models: feed URL or NOT FOUND, licence URL,
verbatim licence quote or NOT FOUND, licence class, derived_use_allowed (true, false or
unknown), access date and the decisive clause. headway_allowed is True only for a feed
whose entry says derived_use_allowed: true, and the model accepts true only when the
quoted licence text classes (classify_licence) as a class that allows derived use. Every
other county runs on rail stations only and its figure carries rail_only_label (D-1.37).

A feed with a `lock` block is lock-only (D-2.3, unlicensed GTFS, never shipped):
lock_feed refuses it before any byte is downloaded while its lock licence text classes
as refused or unclassified (fail closed). Once a reviewer adds the text's hash to the
reviewed table in b2p.manifests, lock_feed downloads the zip through b2p.download
(b2p.transport Guard), counts the boarding stops inside the county's box, deletes the
zip and appends one data.lock row: sha256 of the zip, rows and distinct ids of the
county stops. No stop data is kept. measure_feed does the same download and count
without any lock write, so the known limits can quote measured numbers.
"""

from __future__ import annotations

import argparse
import csv
import datetime as dt
import functools
import io
import os
import sys
import zipfile
import zlib
from collections.abc import Iterator, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Literal, NamedTuple
from urllib.parse import urlsplit

from pydantic import BaseModel, ConfigDict, Field, StrictBool, model_validator

from b2p.datalock import LockRow, append_lock_only, refuse_licence
from b2p.download import (
    REPO,
    Downloaded,
    DownloadError,
    check_zip,
    data_dir,
    download,
    is_loopback_url,
    safe_child,
)
from b2p.manifests import CountyFips, LicenceClass, classify_licence
from b2p.rules import HttpsUrl, Slug, read_yaml

REGISTER = REPO / "layers" / "transit-gtfs" / "licences.yaml"
# Step 2 session C (team lead 2026-11-28): the other counties' entries, one file per
# county (counties/<fips>.yaml: schema_version and agencies), made from the data
# collector's transit-gtfs.csv by tools/gtfs_csv.py; merged into the default register.
COUNTY_REGISTERS = REGISTER.parent / "counties"
NOT_FOUND: Literal["NOT FOUND"] = "NOT FOUND"
# Classes whose terms allow a derived product (D-2.4): public-record and fetch-only are
# no licence, so they never allow bus headway; refused and unclassified never do.
DERIVED_CLASSES = frozenset({"permissive", "attribution", "share-alike"})
LOCK_PREFIX = "transit-gtfs-"
BASE_ENV = "B2P_TRANSIT_GTFS_BASE_URL"  # the test seam fetch.py also reads
# Chosen caps for one lock-only zip: under the 100 MB ask-first rule; the largest feed
# measured for Alachua (Megabus US, 9,948,068 bytes on 2026-11-07) is far below it.
MAX_ZIP_BYTES = 50_000_000
MAX_UNZIPPED_BYTES = 200_000_000
MAX_STOPS_BYTES = 50_000_000
MAX_STOPS = 500_000
MAX_COLUMNS = 100
# GTFS Schedule reference (https://gtfs.org/documentation/schedule/reference/, read
# 2026-10-04): location_type 0 or empty is a stop or platform (a boarding point).
STOP_TYPES = frozenset({"", "0"})
_STRICT = ConfigDict(extra="forbid", allow_inf_nan=False, frozen=True)
Found = HttpsUrl | Literal["NOT FOUND"]


class Box(NamedTuple):
    """A WGS84 box: west, south, east, north in decimal degrees."""

    west: float
    south: float
    east: float
    north: float

    def has(self, lon: float, lat: float) -> bool:
        return self.west <= lon <= self.east and self.south <= lat <= self.north


# County extents from TIGERweb State_County MapServer layer 1 (Counties), query
# where=GEOID='12001'&returnExtentOnly=true&outSR=4326, https://tigerweb.geo.census.gov/
# arcgis/rest/services/TIGERweb/State_County/MapServer/1/query, accessed 2026-11-07.
# The box holds all of the county and slivers of its neighbours, so a stop count is an
# upper bound of the stops inside the county polygon.
COUNTY_BOX: dict[str, Box] = {
    "12001": Box(
        -82.658554000105056, 29.417057000347551, -82.049051999902758, 29.945253999964663
    ),
}


class LockOnly(BaseModel):
    """The data.lock source id and licence text of a lock-only feed (D-2.3)."""

    model_config = _STRICT

    source: Slug
    licence_text: str = Field(min_length=1)

    @model_validator(mode="after")
    def _prefixed(self) -> LockOnly:
        if not self.source.startswith(LOCK_PREFIX):
            raise ValueError(f"a lock-only source starts with {LOCK_PREFIX!r}")
        return self


class Agency(BaseModel):
    """One transit agency checked for one county."""

    model_config = _STRICT

    agency: str = Field(min_length=1)
    county_fips: CountyFips
    mode: str = Field(min_length=1)
    feed_id: Slug | None
    feed_url: Found
    licence_url: Found
    also_checked: tuple[HttpsUrl, ...] = ()
    licence_quote: str = Field(min_length=1)
    licence_class: LicenceClass
    derived_use_allowed: StrictBool | Literal["unknown"]
    access_date: dt.date
    decisive_clause: str = Field(min_length=1)
    notes: str = ""
    lock: LockOnly | None = None

    @model_validator(mode="after")
    def _consistent(self) -> Agency:
        if (self.feed_id is None) != (self.feed_url == NOT_FOUND):
            raise ValueError("feed_id is null exactly when feed_url is NOT FOUND")
        if self.lock is not None and self.feed_id is None:
            raise ValueError("a lock-only entry needs a feed")
        if self.derived_use_allowed is True:
            self._check_derived()
        return self

    def _check_derived(self) -> None:
        """derived_use_allowed: true needs a cited, quoted licence that classes as a
        class allowing derived use, and the same class in licence_class."""
        if self.feed_id is None:
            raise ValueError("derived_use_allowed true needs a feed")
        if NOT_FOUND in (self.licence_url, self.licence_quote):
            raise ValueError("derived_use_allowed true needs a licence URL and quote")
        found = classify_licence(self.licence_quote)
        if found not in DERIVED_CLASSES or found != self.licence_class:
            raise ValueError(
                f"derived_use_allowed true but the licence quote classes as {found} "
                f"(licence_class {self.licence_class}); only "
                f"{', '.join(sorted(DERIVED_CLASSES))} allow derived use"
            )


class Register(BaseModel):
    """layers/transit-gtfs/licences.yaml."""

    model_config = _STRICT

    schema_version: Literal[1]
    rail_only_label: str = Field(min_length=1)
    agencies: tuple[Agency, ...] = Field(min_length=1)

    @model_validator(mode="after")
    def _unique(self) -> Register:
        feeds = [(a.county_fips, a.feed_id) for a in self.agencies if a.feed_id]
        if len(feeds) != len(set(feeds)):
            raise ValueError("a county lists the same feed_id twice")
        locks = [a.lock.source for a in self.agencies if a.lock is not None]
        if len(locks) != len(set(locks)):
            raise ValueError("two entries share one lock source")
        return self


def parse_register(data: object) -> Register:
    return Register.model_validate(data)


class CountyRegister(BaseModel):
    """counties/<fips>.yaml: one county's agencies (Step 2 C)."""

    model_config = _STRICT

    schema_version: Literal[1]
    county_fips: CountyFips
    agencies: tuple[Agency, ...] = Field(min_length=1)

    @model_validator(mode="after")
    def _one_county(self) -> CountyRegister:
        if any(a.county_fips != self.county_fips for a in self.agencies):
            raise ValueError(f"an agency of another county in {self.county_fips}")
        return self


@functools.lru_cache(maxsize=8)
def _cached(path: str, mtime_ns: int, size: int,
            extra: tuple[tuple[str, int, int], ...] = ()) -> Register:  # fmt: skip
    reg = parse_register(read_yaml(Path(path)))
    if not extra:
        return reg
    agencies = list(reg.agencies)
    own = {a.county_fips for a in reg.agencies}
    for name, _, _ in extra:
        part = CountyRegister.model_validate(read_yaml(Path(name)))
        if Path(name).stem != part.county_fips or part.county_fips in own:
            raise ValueError(f"{Path(name).name}: a county file of {part.county_fips} "
                             "that is not its name or is already listed")  # fmt: skip
        own.add(part.county_fips)
        agencies += part.agencies
    return parse_register(reg.model_dump() | {"agencies": [a.model_dump() for a in
                                                            agencies]})  # fmt: skip


def load_register(path: Path | None = None) -> Register:
    """Read and check the register (cached until a file changes); the default one
    also merges the county files of COUNTY_REGISTERS."""
    extra: tuple[tuple[str, int, int], ...] = ()
    if path is None and COUNTY_REGISTERS.is_dir():
        extra = tuple((str(f), f.stat().st_mtime_ns, f.stat().st_size)
                      for f in sorted(COUNTY_REGISTERS.glob("12*.yaml")))  # fmt: skip
    path = path or REGISTER
    st = path.stat()
    return _cached(str(path), st.st_mtime_ns, st.st_size, extra)


def county_fips(county: int | str) -> str:
    """Return the 5-digit FIPS of a DOR county number (11) or a FIPS string."""
    if isinstance(county, str):
        return county
    from b2p.store import COUNTY_FIPS  # heavy module, loaded when used

    try:
        return COUNTY_FIPS[county]
    except KeyError:
        raise ValueError(f"{county} is not a DOR county number") from None


def headway_allowed(
    county: int | str, feed_id: str, register: Register | None = None
) -> bool:
    """True only when the county's entry for feed_id says derived_use_allowed: true;
    an unlisted feed, false and unknown are all False (D-1.37, fail closed)."""
    fips = county_fips(county)
    reg = register or load_register()
    return any(
        a.county_fips == fips and a.feed_id == feed_id and a.derived_use_allowed is True
        for a in reg.agencies
    )


def licensed_feeds(county: int | str, register: Register | None = None) -> list[str]:
    """Return the feed ids of the county whose licence allows bus headway."""
    fips = county_fips(county)
    reg = register or load_register()
    return [
        a.feed_id
        for a in reg.agencies
        if a.county_fips == fips and a.feed_id and a.derived_use_allowed is True
    ]


def rail_only_label(county: int | str, register: Register | None = None) -> str | None:
    """Return the D-1.37 figure label when no feed of the county may give bus headway,
    else None."""
    reg = register or load_register()
    return None if licensed_feeds(county, reg) else reg.rail_only_label


def lock_entries(county: int | str, register: Register | None = None) -> list[Agency]:
    fips = county_fips(county)
    reg = register or load_register()
    return [a for a in reg.agencies if a.county_fips == fips and a.lock is not None]


@dataclass(frozen=True)
class StopCount:
    stops: int  # boarding stops in the whole feed
    inside: int  # boarding stops inside the county box
    distinct_inside: int


def _rows(archive: zipfile.ZipFile, name: str) -> Iterator[dict[str, str]]:
    if (size := archive.getinfo(name).file_size) > MAX_STOPS_BYTES:
        raise ValueError(
            f"{name} unpacks to more than {MAX_STOPS_BYTES:,} bytes ({size:,})"
        )
    with archive.open(name) as raw:
        reader = csv.DictReader(io.TextIOWrapper(raw, encoding="utf-8-sig", newline=""))
        header = [f.strip() for f in reader.fieldnames or []]
        if len(header) > MAX_COLUMNS:
            raise ValueError(f"{name} has {len(header):,} columns, over {MAX_COLUMNS}")
        reader.fieldnames = header
        for r in reader:
            yield {k: (v or "").strip() for k, v in r.items() if k}


def count_stops(path: Path, box: Box) -> StopCount:
    """Count the boarding stops of a GTFS zip and those inside box; raise ValueError
    on a broken feed."""
    try:
        names = check_zip(path, MAX_UNZIPPED_BYTES)
    except DownloadError as exc:
        raise ValueError(str(exc)) from exc
    if "stops.txt" not in names:
        raise ValueError(f"{path.name} has no stops.txt")
    total, inside, ids = 0, 0, set()
    try:
        with zipfile.ZipFile(path) as archive:
            for n, row in enumerate(_rows(archive, "stops.txt")):
                if n >= MAX_STOPS:
                    raise ValueError(f"stops.txt has more than {MAX_STOPS:,} rows")
                if row.get("location_type", "") not in STOP_TYPES:
                    continue
                total += 1
                try:
                    lat, lon = float(row["stop_lat"]), float(row["stop_lon"])
                except (KeyError, ValueError):
                    raise ValueError(
                        f"stop {row.get('stop_id', '?')} has no valid coordinates"
                    ) from None
                if box.has(lon, lat):
                    inside += 1
                    ids.add(row.get("stop_id", ""))
    except (
        csv.Error,
        zipfile.BadZipFile,
        zlib.error,
        EOFError,
        UnicodeDecodeError,
    ) as exc:
        raise ValueError(f"cannot read {path.name}: {exc}") from exc
    return StopCount(total, inside, len(ids))


def _source(url: str) -> tuple[str, bool]:
    base = os.environ.get(BASE_ENV, "").strip()
    if not base:
        return url, False
    return base.rstrip("/") + urlsplit(url).path, is_loopback_url(base)


def _box(entry: Agency) -> Box:
    try:
        return COUNTY_BOX[entry.county_fips]
    except KeyError:
        raise ValueError(f"no county box is listed for {entry.county_fips}") from None


def measure_feed(
    entry: Agency, root: Path | None = None
) -> tuple[Downloaded, StopCount]:
    """Download one feed zip, count its stops and delete the zip; no lock write."""
    if entry.feed_id is None or entry.feed_url == NOT_FOUND:
        raise ValueError(f"{entry.agency} has no feed")
    box, root = _box(entry), root or data_dir()
    src, local = _source(entry.feed_url)
    dest = safe_child(root, f"tmp/transit-gtfs-lock-{entry.feed_id}.zip")
    try:
        got = download(
            src, dest, root=root, max_bytes=MAX_ZIP_BYTES, allow_local_http=local
        )
        return got, count_stops(got.path, box)
    finally:
        dest.unlink(missing_ok=True)
        dest.with_suffix(".zip.part").unlink(missing_ok=True)


def lock_row(
    entry: Agency, got: Downloaded, count: StopCount, now: dt.datetime
) -> LockRow:
    if entry.lock is None or entry.feed_url == NOT_FOUND:
        raise ValueError(f"{entry.agency} is not a lock-only feed")
    text = entry.lock.licence_text
    return LockRow(
        source=entry.lock.source,
        county_fips=entry.county_fips,
        url=entry.feed_url,
        last_edit_date=got.last_modified or NOT_FOUND,
        rows=count.inside,
        distinct_ids=count.distinct_inside,
        sha256=got.sha256,
        licence_text=text,
        licence_class=classify_licence(text),
        fetched_at=now,
    )


def lock_feed(
    entry: Agency, root: Path | None = None, now: dt.datetime | None = None
) -> LockRow:
    """Lock one lock-only feed: refuse before any download while its licence text is
    refused or unclassified, else download, count, delete the zip and append the row."""
    if entry.lock is None:
        raise ValueError(f"{entry.agency} is not a lock-only feed")
    refuse_licence(entry.lock.source, entry.lock.licence_text)
    root = root or data_dir()
    got, count = measure_feed(entry, root)
    stamp = now or dt.datetime.now(dt.UTC).replace(microsecond=0)
    row = lock_row(entry, got, count, stamp)
    append_lock_only([row], root)
    return row


def _report(entry: Agency, got: Downloaded, count: StopCount) -> str:
    return (
        f"{entry.feed_id}: {got.bytes:,} bytes, sha256 {got.sha256}, last-modified "
        f"{got.last_modified or NOT_FOUND}, {count.stops:,} boarding stops, "
        f"{count.inside:,} inside the {entry.county_fips} box "
        f"({count.distinct_inside:,} distinct ids)"
    )


def main(argv: Sequence[str] | None = None) -> int:
    """python -m b2p.gtfs_licences {measure,lock} --county 11: one line per feed;
    a feed refused by the fail-closed licence check prints NOT DONE and exits 1."""
    parser = argparse.ArgumentParser(prog="python -m b2p.gtfs_licences")
    parser.add_argument("action", choices=("measure", "lock"))
    parser.add_argument("--county", type=int, default=11)
    args = parser.parse_args(argv)
    code = 0
    for entry in lock_entries(args.county):
        try:
            if args.action == "lock":
                row = lock_feed(entry)
                print(
                    f"{row.source} {row.county_fips}: locked, {row.rows} stops, "
                    f"sha256 {row.sha256}"
                )
            else:
                print(_report(entry, *measure_feed(entry)))
        except (DownloadError, ValueError, OSError) as exc:
            print(f"{entry.feed_id}: NOT DONE: {exc}", file=sys.stderr)
            code = 1
    return code


if __name__ == "__main__":
    raise SystemExit(main())
