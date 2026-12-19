"""This module downloads files over HTTPS into the data folder: it refuses unsafe URLs
and destinations, resumes partial files, retries, checks sizes and hashes, and
fingerprints output. Session 02 made it; Session 03 moved the exchange to transport.py
and the zip guard to zip_guard.py, and added source_date for the layer fetch.py files.
"""

import datetime as dt
import hashlib
import os
import re
import time
import urllib.error
from dataclasses import dataclass
from email.utils import parsedate_to_datetime
from http.client import HTTPException, HTTPResponse
from pathlib import Path, PurePosixPath

from b2p import transient
from b2p.fetch_scope import statewide
from b2p.manifests import Snapshot
from b2p.transport import DeadlinePassed as DeadlinePassed
from b2p.transport import DownloadError as DownloadError
from b2p.transport import Guard, check_url, open_url, redirect_policy, wire_budget
from b2p.transport import TooLarge as TooLarge
from b2p.transport import is_loopback_url as is_loopback_url
from b2p.zip_guard import check_zip as check_zip

BACKOFF_S = 1.0  # wait before the first retry; it doubles each time; tests set it to 0
RETRIES = 3  # retries of a caller that names none
SERVER_RETRIES = 8  # the same on the statewide server (B2P_STATEWIDE=1)
_MAX_WAIT_S = 30.0
# Chosen default deadline for a download whose caller gives none: a floor plus the size
# cap at the slowest rate allowed, so a server sending one byte a minute is stopped.
DEADLINE_FLOOR_S = 300.0
MIN_BYTES_PER_S = 100_000
_CHUNK = 1 << 16
_RETRY_CODES = frozenset({408, 429})
_CONTENT_RANGE = re.compile(r"bytes (\d+)-(\d+)/(\d+|\*)")
_HEADERS = {"User-Agent": "bill2parcel-b2p", "Accept-Encoding": "identity"}
Headers = dict[str, str]
REPO = Path(__file__).resolve().parents[2]


class ManualStepsNeeded(Exception):
    """Raised by a layer fetch when data must be placed by hand; the message says how.

    Session 02 made it so every layer fetch.py reports manual steps the same way.
    """


@dataclass(frozen=True)
class Downloaded:
    path: Path
    sha256: str
    bytes: int
    last_modified: dt.date | None = None


def source_date(got: Downloaded, name: str) -> dt.date:
    """Return the server Last-Modified date of a download, its layer's snapshot date;
    refuse a file sent without one, so the fetch date never stands in for it."""
    if got.last_modified is None:
        raise ValueError(
            f"{name} came without a Last-Modified date; the old data is kept"
        )
    return got.last_modified


def data_dir() -> Path:
    """Return the data folder: B2P_DATA_DIR with ~ expanded, else <repo>/data."""
    value = os.environ.get("B2P_DATA_DIR", "").strip()
    return Path(value).expanduser() if value else REPO / "data"


def safe_child(root: Path, name: str) -> Path:
    """Return root/name resolved; raise ValueError when name could leave root."""
    if not name or "\\" in name or any(ord(c) < 32 or ord(c) == 127 for c in name):
        raise ValueError(f"unsafe name {name!r}: empty, backslash or control character")
    rel = PurePosixPath(name)
    if rel.is_absolute() or ".." in rel.parts:
        raise ValueError(f"unsafe name {name!r}: absolute or has a .. part")
    return _inside(root, root / rel)


def _inside(root: Path, path: Path) -> Path:
    """Return path resolved (symlinks followed) when it lies strictly inside root."""
    base, full = root.resolve(), path.resolve()
    if full == base or not full.is_relative_to(base):
        raise ValueError(f"{path} is not inside {root}")
    return full


def _http_date(value: str | None) -> dt.date | None:
    """Return the UTC date of an HTTP date header, or None when absent or unreadable."""
    try:
        stamp = parsedate_to_datetime(value or "")
    except (TypeError, ValueError):
        return None
    return stamp.astimezone(dt.UTC).date() if stamp.tzinfo else stamp.date()


def _length(resp: HTTPResponse) -> int | None:
    """Return the Content-Length as a number, or None when it is not 1 to 18 digits."""
    value = (resp.headers.get("Content-Length") or "").strip()
    return int(value) if re.fullmatch(r"[0-9]{1,18}", value) else None


def _body_start(resp: HTTPResponse, have: int, part: Path) -> tuple[int, int | None]:
    """Return (offset the body starts at, expected total size or None)."""
    if resp.status != 206:
        return 0, _length(resp)
    match = _CONTENT_RANGE.fullmatch((resp.headers.get("Content-Range") or "").strip())
    if not have or match is None or int(match[1]) != have:
        part.unlink(missing_ok=True)
        raise ConnectionError("unexpected partial answer; starting again")
    return have, int(match[2]) + 1 if match[3] == "*" else int(match[3])


def _hasher_for(part: Path, start: int) -> "hashlib._Hash":
    hasher = hashlib.sha256()
    if start:
        with part.open("rb") as existing:
            while chunk := existing.read(_CHUNK):
                hasher.update(chunk)
    return hasher


def _too_big(part: Path, url: str, max_bytes: int) -> DownloadError:
    part.unlink(missing_ok=True)
    return TooLarge(f"{url} is larger than the {max_bytes:,} byte limit")


def _attempt(
    url: str,
    part: Path,
    max_bytes: int,
    local: bool,
    timeout_s: float,
    extra: Headers,
    deadline: float | None = None,
) -> tuple[str, int, dt.date | None]:
    """Fetch once into part, resuming when possible; return (sha256, size, modified).

    A watchdog shuts the socket when the deadline (time.monotonic seconds) passes, even
    inside a header, chunk line or trailer read, so a slow drip cannot hold it open; and
    every byte read counts against the cap with room for headers (wire_budget).
    """
    guard = Guard(url, deadline, wire_budget(max_bytes), local)
    try:
        result = _exchange(
            url, part, max_bytes, local, timeout_s, extra, deadline, guard
        )
    except TooLarge:
        part.unlink(missing_ok=True)
        raise
    except (OSError, HTTPException) as err:
        # The socket timeout is the time left, so it may beat the watchdog to it.
        if guard.fired or (deadline is not None and time.monotonic() >= deadline):
            raise DeadlinePassed(f"{url} did not finish before its deadline") from err
        raise
    finally:
        guard.close()
    if guard.fired:
        raise DeadlinePassed(f"{url} did not finish before its deadline")
    return result


def _exchange(
    url: str,
    part: Path,
    max_bytes: int,
    local: bool,
    timeout_s: float,
    extra: Headers,
    deadline: float | None,
    guard: Guard,
) -> tuple[str, int, dt.date | None]:
    """Run one request and write the body into part; _attempt handles the deadline."""
    have = part.stat().st_size if part.exists() else 0
    headers = _HEADERS | extra | ({"Range": f"bytes={have}-"} if have else {})
    try:
        policy = redirect_policy(url)  # V32 F4: redirects stay on the allowed hosts
        resp = open_url(url, headers, local, timeout_s, guard, policy=policy)
    except urllib.error.HTTPError as err:
        if err.code == 416 and have:
            part.unlink()
            raise ConnectionError(
                "server refused the resume range; starting again"
            ) from err
        raise
    with resp:
        modified = _http_date(resp.headers.get("Last-Modified"))
        start, total = _body_start(resp, have, part)
        if total is not None and total > max_bytes:
            raise _too_big(part, url, max_bytes)
        hasher, size = _hasher_for(part, start), start
        read = resp.read if deadline is None else resp.read1
        with transient.open_new(part, "ab" if start else "wb") as out:
            while (chunk := read(_CHUNK)) and size + len(chunk) <= max_bytes:
                hasher.update(chunk)
                out.write(chunk)
                size += len(chunk)
                guard.time_left(timeout_s)
        if chunk:
            raise _too_big(part, url, max_bytes)
    if total is not None and size != total:
        raise ConnectionError(f"connection closed at {size:,} of {total:,} bytes")
    return hasher.hexdigest(), size, modified


def default_seconds(max_bytes: int) -> float:
    """Return the seconds a download of up to max_bytes may take with no deadline."""
    return DEADLINE_FLOOR_S + max_bytes / MIN_BYTES_PER_S


def download(
    url: str,
    dest: Path,
    *,
    root: Path,
    max_bytes: int,
    retries: int | None = None,
    expected_sha256: str | None = None,
    allow_local_http: bool = False,
    timeout_s: float = 60,
    accept: str = "",
    user_agent: str = "",
    deadline: float | None = None,
) -> Downloaded:
    """Download url to dest in root via dest.part; raise ValueError or DownloadError.

    Network errors and 5xx, 408 or 429 answers are retried with backoff, resuming the
    part file with a Range request; a part file left by an earlier call is deleted
    first, never resumed, since the file may have changed upstream since then (no
    If-Range check is made). dest is replaced only after the whole body arrived
    and matched expected_sha256 when given, so a failure leaves any old dest untouched.
    accept and user_agent, when given, are sent as the Accept and User-Agent headers
    (the DOR portal listings need Accept; huduser.gov refuses a non-browser agent).
    deadline, a time.monotonic() value, ends the download with DeadlinePassed; without
    one, the deadline is default_seconds(max_bytes) from now. The part file, dest and
    the folders made for them are transient files (transient.py): a fetch process
    that is stopped deletes them.
    """
    check_url(url, allow_local_http)
    if retries is None:
        # 2026-12-19: the statewide download reads thousands of files over hours and
        # one failed file stops its whole layer, so there a host that is away for a
        # minute or two is waited for (1, 2, 4, 8, 16, 30, 30, 30 s). A caller that
        # names its own retries keeps them on every machine.
        retries = SERVER_RETRIES if statewide() else RETRIES
    if max_bytes <= 0 or retries < 0:
        raise ValueError("max_bytes must be positive and retries not negative")
    if deadline is None:
        deadline = time.monotonic() + default_seconds(max_bytes)
    final = _inside(root, dest)
    part = _inside(root, final.with_suffix(final.suffix + ".part"))
    transient.make_folder(final.parent, root.resolve())
    part.unlink(missing_ok=True)  # resume only within this call's own retries
    extra = {k: v for k, v in (("Accept", accept), ("User-Agent", user_agent)) if v}
    last: Exception | None = None
    for attempt in range(retries + 1):
        if attempt:
            time.sleep(min(BACKOFF_S * 2 ** (attempt - 1), _MAX_WAIT_S))
        try:
            digest, size, modified = _attempt(
                url, part, max_bytes, allow_local_http, timeout_s, extra, deadline
            )
            break
        except transient.Stopping:
            raise  # the process is ending; no retry
        except urllib.error.HTTPError as err:
            err.close()
            if err.code < 500 and err.code not in _RETRY_CODES:
                raise DownloadError(f"{url} answered HTTP {err.code}") from err
            last = err
        except (OSError, HTTPException) as err:
            last = err
    else:
        raise DownloadError(
            f"gave up on {url} after {retries + 1} attempts: {last}"
        ) from last
    if expected_sha256 is not None and digest != expected_sha256.lower():
        part.unlink(missing_ok=True)
        raise DownloadError(f"{url} has sha256 {digest}, expected {expected_sha256}")
    transient.replace(part, final)
    return Downloaded(path=final, sha256=digest, bytes=size, last_modified=modified)


def snapshot_of(out_dir: Path, date: dt.date) -> Snapshot:
    """Fingerprint every Parquet file under out_dir and sum rows from their metadata.

    Files are hashed in sorted relative path order; each adds its path, a zero byte,
    its size as eight bytes and its content, so a rename, edit or new file changes it.
    """
    import pyarrow.parquet as pq  # type: ignore[import-untyped]  # loaded when used

    hasher, rows = hashlib.sha256(), 0
    files = sorted(
        (p.relative_to(out_dir).as_posix(), p) for p in out_dir.rglob("*.parquet")
    )
    for rel, path in files:
        if not path.is_file():
            continue
        hasher.update(rel.encode("utf-8") + b"\0")
        hasher.update(path.stat().st_size.to_bytes(8, "big"))
        with path.open("rb") as handle:
            while chunk := handle.read(_CHUNK):
                hasher.update(chunk)
        rows += int(pq.read_metadata(path).num_rows)
    return Snapshot(date=date, sha256=hasher.hexdigest(), rows=rows)
