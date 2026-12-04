"""This module reads a few GEO_ID lines of an ACS table-based summary file with HTTP
Range requests only, so a nationwide file is never downloaded whole (team lead rule A3).
It checks the header row, binary searches the file (sorted by GEO_ID) and turns Census
jam values into NULL with a reason. Session V12 made it for the rents-acs layer.

Every exchange goes through b2p.transport (open_url under a Guard whose byte budget is
the asked range plus header room), so a server that ignores Range and answers HTTP 200
is refused on its status before any body byte is read, and could not stream the nation
past the Guard either. A short reply, a reply for another range, a header with other
column names, a line with the wrong field count and lines out of GEO_ID order are all
refused (RangeError); an absent GEO_ID comes back as None, never as a guessed row.
"""

import datetime as dt
import re
import time
from collections.abc import Sequence
from dataclasses import dataclass, field
from email.utils import parsedate_to_datetime
from urllib.parse import urlsplit

from b2p.transport import Guard, open_url, wire_budget

# The meaning of each Census jam value, from "Notes on ACS Estimate and Annotation
# Values", https://www.census.gov/data/developers/data-sets/acs-1year/
# notes-on-acs-estimate-and-annotation-values.html (read 2026-11-07). A jam value is
# never a number: the cell becomes NULL and the reason names the value.
JAM_VALUES: dict[int, str] = {
    -666666666: "estimate could not be computed (insufficient sample observations, or "
    "for a 5-year median the margin of error was larger than the median)",
    -999999999: "estimate or margin of error cannot be displayed (insufficient sample "
    "cases in the area)",
    -888888888: "estimate or margin of error is not applicable or not available",
    -222222222: "margin of error could not be computed (insufficient sample "
    "observations)",
    -333333333: "margin of error could not be computed because the median falls in "
    "the lowest or highest interval of an open-ended distribution",
    -555555555: "margin of error not appropriate (estimate controlled to an "
    "independent estimate)",
}
OPEN_ENDED = -333333333  # its estimate is an interval bound, not a median
USER_AGENT = "bill2parcel-b2p (ACS summary file range reader)"
# Chosen sizes, not Census figures: a probe reads CHUNK bytes (more only for a longer
# line); the search stops once the candidate span is WINDOW bytes and reads it at once;
# no line may pass MAX_LINE bytes. Real lines are a few hundred bytes (checked by the
# V12 fetch), so one probe almost always holds a whole line.
CHUNK = 1024
WINDOW = 4096
MAX_LINE = 16384
TIMEOUT_S = 60.0
MAX_REQUESTS = 200  # per read_lines call; a sorted 60 MB file needs about 40
GEO_BATCH = 10  # geos per reader in read_lines (2026-12-03)
_RANGE = re.compile(r"bytes (\d+)-(\d+)/(\d+)")
_WHOLE = re.compile(r"-?\d+")


class RangeError(ValueError):
    """A reply or file this reader refuses: the old data is kept, no lock row."""


@dataclass
class RangeStats:
    """Requests sent and body bytes read, summed over every exchange."""

    requests: int = 0
    bytes: int = 0


@dataclass(frozen=True)
class Found:
    """The fields of each wanted GEO_ID (None when absent), the file size and its
    Last-Modified date (None when the server sent none)."""

    lines: dict[str, list[str] | None]
    size: int
    modified: dt.date | None


def cell(text: str) -> tuple[int | None, str | None]:
    """Return (value, None) for a median, or (None, reason) for a jam or negative cell;
    refuse a cell that is not a whole number."""
    if not _WHOLE.fullmatch(text):
        raise RangeError(f"cell {text!r} is not a whole number; the old data is kept")
    value = int(text)
    if value >= 0:
        return value, None
    if value in JAM_VALUES:
        return None, f"{value}: {JAM_VALUES[value]}"
    return None, f"{value}: negative value, not a Census median"


def _date(value: str | None) -> dt.date | None:
    try:
        stamp = parsedate_to_datetime(value or "")
    except (TypeError, ValueError):
        return None
    return stamp.astimezone(dt.UTC).date() if stamp.tzinfo else stamp.date()


@dataclass
class _File:
    url: str
    allow_local: bool
    stats: RangeStats
    size: int = -1
    modified: dt.date | None = None
    sent: int = field(default=0)
    validators: tuple[str, str] | None = None  # (Last-Modified, ETag) of the 1st reply

    def _same_host(self, url: str) -> None:
        """Host policy: every hop stays on the configured host (a redirect never
        carries the Range request to another server; lead gate LOW 2026-11-07)."""
        if urlsplit(url).hostname != urlsplit(self.url).hostname:
            raise RangeError(f"{self.url} redirected to another host: {url}")

    def get(self, start: int, end: int) -> bytes:
        """Return bytes start..end (inclusive, clipped at the end of the file)."""
        if self.sent >= MAX_REQUESTS:
            raise RangeError(f"{self.url}: more than {MAX_REQUESTS} range requests")
        self.sent += 1
        want = end - start + 1
        headers = {
            "Range": f"bytes={start}-{end}",
            "User-Agent": USER_AGENT,
            "Accept-Encoding": "identity",
        }
        guard = Guard(
            self.url, time.monotonic() + TIMEOUT_S, wire_budget(want), self.allow_local
        )
        try:
            resp = open_url(
                self.url,
                headers,
                self.allow_local,
                TIMEOUT_S,
                guard,
                policy=self._same_host,
            )
            with resp:
                self.stats.requests += 1
                if resp.status != 206:
                    raise RangeError(
                        f"{self.url} ignored the Range request (HTTP {resp.status}); "
                        "the whole nationwide file is never read"
                    )
                got = _RANGE.fullmatch(resp.headers.get("Content-Range", "").strip())
                if got is None:
                    raise RangeError(f"{self.url}: no readable Content-Range")
                first, last, total = (int(g) for g in got.groups())
                if self.size >= 0 and total != self.size:
                    raise RangeError(f"{self.url} changed size during the read")
                seen = (
                    resp.headers.get("Last-Modified", ""),
                    resp.headers.get("ETag", ""),
                )
                if self.validators is not None and seen != self.validators:
                    raise RangeError(
                        f"{self.url} changed during the read (Last-Modified/ETag "
                        f"{self.validators} then {seen})"
                    )
                if first != start or last != min(end, total - 1):
                    raise RangeError(
                        f"{self.url} answered bytes {first}-{last} for {start}-{end}"
                    )
                body = resp.read(want + 1)
                self.stats.bytes += len(body)
                if len(body) != last - first + 1:
                    raise RangeError(
                        f"{self.url} sent a short or long reply: {len(body)} bytes "
                        f"for {first}-{last}"
                    )
                if self.size < 0:
                    self.size = total
                    self.validators = seen
                    self.modified = _date(resp.headers.get("Last-Modified"))
                return body
        finally:
            guard.close()


def _split(line: bytes, width: int, url: str) -> list[str]:
    fields = line.rstrip(b"\r").decode("ascii", errors="strict").split("|")
    if len(fields) != width:
        raise RangeError(
            f"{url}: a line has {len(fields)} fields, the header {width}; garbled"
        )
    return fields


def _header(f: _File, header: Sequence[str]) -> int:
    """Check the header row; return the offset of the first data line."""
    body = b""
    size = CHUNK
    while True:
        body = f.get(0, size - 1)
        cut = body.find(b"\n")
        if cut >= 0 or len(body) >= f.size:
            break
        if size >= MAX_LINE:
            raise RangeError(f"{f.url}: header row longer than {MAX_LINE} bytes")
        size *= 2
    names = (
        body[: cut if cut >= 0 else len(body)].rstrip(b"\r").decode("ascii", "replace")
    )
    if names.split("|") != list(header):
        raise RangeError(
            f"{f.url}: header columns differ from the expected {len(header)} "
            f"({header[0]}|{header[1]}|...); the old data is kept"
        )
    return cut + 1 if cut >= 0 else len(body)


def _line_from(f: _File, start: int) -> tuple[bytes, int]:
    """Return the line that starts at start and the offset after it."""
    size = CHUNK
    while True:
        end = min(f.size - 1, start + size - 1)
        body = f.get(start, end)
        cut = body.find(b"\n")
        if cut >= 0:
            return body[:cut], start + cut + 1
        if end == f.size - 1:
            return body, f.size
        if size >= MAX_LINE:
            raise RangeError(f"{f.url}: a line is longer than {MAX_LINE} bytes")
        size *= 2


def _probe(f: _File, pos: int) -> tuple[int, bytes, int] | None:
    """Return (start, line, after) of the first line starting at or after pos."""
    body = f.get(pos - 1, min(f.size - 1, pos - 1 + CHUNK - 1))
    cut = body.find(b"\n")
    if cut < 0:
        if pos - 1 + len(body) >= f.size:
            return None
        line, after = _line_from(f, pos - 1)  # one line spans the whole probe
        return _probe(f, after) if after < f.size else None
    start = pos + cut
    if start >= f.size:
        return None
    rest = body[cut + 1 :]
    end = rest.find(b"\n")
    if end >= 0:
        return start, rest[:end], start + end + 1
    line, after = _line_from(f, start)
    return start, line, after


def _key(line: bytes) -> bytes:
    return line.split(b"|", 1)[0]


def _search(f: _File, data: int, target: bytes, width: int) -> list[str] | None:
    """Binary search the sorted lines from offset data for GEO_ID target."""
    return _search_at(f, data, target, width)[0]


def _search_at(
    f: _File, data: int, target: bytes, width: int
) -> tuple[list[str] | None, int | None]:
    """_search, also returning the offset after the found line (None if absent)."""
    lo, hi = data, f.size
    below: bytes | None = None  # the largest key seen under target
    above: bytes | None = None  # the smallest key seen over target
    while hi - lo > WINDOW:
        mid = (lo + hi) // 2
        got = _probe(f, mid)
        if got is None or got[0] >= hi:
            hi = mid
            continue
        _, line, after = got
        key = _key(line)
        if key == target:
            return _split(line, width, f.url), after
        if (below is not None and key <= below) or (above is not None and key >= above):
            raise RangeError(f"{f.url}: lines are not sorted by GEO_ID")
        if key < target:
            lo, below = after, key
        else:
            hi, above = mid, key
    if lo >= f.size:
        return None, None
    body = f.get(lo, min(f.size - 1, hi - 1 + CHUNK))
    at, last = 0, below
    while lo + at < hi and at < len(body):
        cut = body.find(b"\n", at)
        if cut < 0 and lo + len(body) < f.size:
            line, after = _line_from(f, lo + at)  # the window cut this line short
            at = after - lo
        else:
            line = body[at : cut if cut >= 0 else len(body)]
            at = cut + 1 if cut >= 0 else len(body)
        if not line:
            continue
        key = _key(line)
        if (last is not None and key <= last) or (above is not None and key >= above):
            raise RangeError(f"{f.url}: lines are not sorted by GEO_ID")
        last = key
        if key == target:
            return _split(line, width, f.url), lo + at
        if key > target:
            return None, None
    return None, None


def read_lines(
    url: str,
    header: Sequence[str],
    geo_ids: Sequence[str],
    *,
    allow_local: bool,
    stats: RangeStats,
) -> Found:
    """Return the fields of each GEO_ID in geo_ids from the summary file at url.

    The header row must equal header exactly; each found line has len(header) fields.
    Only Range requests are sent: one for the header, a few KB per search step.
    """
    lines: dict[str, list[str] | None] = {}
    geos = sorted(set(geo_ids))
    f = None
    # 2026-12-03: at most GEO_BATCH geos per reader, each reader with its own
    # MAX_REQUESTS guard, so a whole state's counties (67 for Florida) never hit it.
    for i in range(0, max(len(geos), 1), GEO_BATCH):
        f = _File(url, allow_local, stats)
        data = _header(f, header)
        after: int | None = None
        for geo in geos[i : i + GEO_BATCH]:
            target = geo.encode("ascii")
            # the geos are asked in sorted order and a state's counties are adjacent
            # lines: the line after the last one found is tried first (one request)
            if after is not None and after < f.size:
                line, nxt = _line_from(f, after)
                if _key(line) == target:
                    lines[geo], after = _split(line, len(header), f.url), nxt
                    continue
            lines[geo], found_after = _search_at(f, data, target, len(header))
            after = found_after if found_after is not None else after
    if f is None:  # never: the loop runs at least once
        raise RangeError(f"{url}: no reader was opened")
    return Found(lines=lines, size=f.size, modified=f.modified)
