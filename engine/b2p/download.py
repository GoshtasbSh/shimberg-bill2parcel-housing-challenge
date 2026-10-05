"""This module downloads files over HTTPS into the data folder and fingerprints output.

It refuses unsafe URLs and destinations, resumes partial files, retries, and checks
sizes and hashes. Session 02 made it with the standard library urllib; no shell. It
also holds what the layer fetch.py files share: ManualStepsNeeded, data_dir, check_zip.
"""

import datetime as dt
import hashlib
import os
import re
import ssl
import time
import urllib.error
import urllib.request
import zipfile
from dataclasses import dataclass
from email.utils import parsedate_to_datetime
from http.client import HTTPException, HTTPResponse
from pathlib import Path, PurePosixPath, PureWindowsPath
from typing import cast
from urllib.parse import urljoin, urlsplit

import pyarrow.parquet as pq  # type: ignore[import-untyped]

from b2p.manifests import Snapshot

BACKOFF_S = 1.0  # wait before the first retry; it doubles each time; tests set it to 0
_MAX_WAIT_S = 30.0
# Chosen default deadline for a download whose caller gives none: a floor plus the size
# cap at the slowest rate allowed, so a server sending one byte a minute is stopped.
DEADLINE_FLOOR_S = 300.0
MIN_BYTES_PER_S = 100_000
_MAX_REDIRECTS = 5
_CHUNK = 1 << 16
_LOCAL_HOSTS = frozenset({"127.0.0.1", "localhost"})
_REDIRECT_CODES = frozenset({301, 302, 303, 307, 308})
_RETRY_CODES = frozenset({408, 429})
_CONTENT_RANGE = re.compile(r"bytes (\d+)-(\d+)/(\d+|\*)")
_HEADERS = {"User-Agent": "bill2parcel-b2p", "Accept-Encoding": "identity"}
Headers = dict[str, str]
REPO = Path(__file__).resolve().parents[2]


class DownloadError(Exception):
    """A download that failed for good: size limit, bad hash, client error, retries."""


class TooLarge(DownloadError):
    """A download refused because its body passed the byte limit it was given."""


class DeadlinePassed(DownloadError):
    """A download stopped because the deadline it was given passed."""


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


def _check_url(url: str, allow_local_http: bool) -> None:
    """Allow https, and http to 127.0.0.1 or localhost only with allow_local_http."""
    parts = urlsplit(url)
    scheme, host = parts.scheme.lower(), (parts.hostname or "").lower()
    plain_ok = scheme == "http" and allow_local_http and host in _LOCAL_HOSTS
    if "@" in parts.netloc or not host or not (scheme == "https" or plain_ok):
        raise ValueError(
            f"refusing {url!r}: only https, or http to 127.0.0.1 or localhost in tests,"
            " with no user name in the address"
        )


def _opener() -> urllib.request.OpenerDirector:
    """Return an opener for http and https only, with no automatic redirect or proxy."""
    opener = urllib.request.OpenerDirector()
    handlers: list[urllib.request.BaseHandler] = [
        urllib.request.HTTPHandler(),
        urllib.request.HTTPSHandler(context=ssl.create_default_context()),
        urllib.request.HTTPDefaultErrorHandler(),
        urllib.request.HTTPErrorProcessor(),
        urllib.request.UnknownHandler(),
    ]
    for handler in handlers:
        opener.add_handler(handler)
    return opener


def _open(
    url: str, headers: dict[str, str], allow_local: bool, timeout_s: float
) -> HTTPResponse:
    """Open url, following at most five redirects and checking each target first."""
    opener = _opener()
    for _ in range(_MAX_REDIRECTS + 1):
        request = urllib.request.Request(url, headers=headers)  # noqa: S310 (_check_url ran)
        try:
            return cast(HTTPResponse, opener.open(request, timeout=timeout_s))
        except urllib.error.HTTPError as err:
            location = (
                err.headers.get("Location") if err.code in _REDIRECT_CODES else None
            )
            if location is None:
                raise
            err.close()
            url = urljoin(url, location)
            _check_url(url, allow_local)
    raise DownloadError(f"more than {_MAX_REDIRECTS} redirects")


def _http_date(value: str | None) -> dt.date | None:
    """Return the UTC date of an HTTP date header, or None when absent or unreadable."""
    try:
        stamp = parsedate_to_datetime(value or "")
    except (TypeError, ValueError):
        return None
    return stamp.astimezone(dt.UTC).date() if stamp.tzinfo else stamp.date()


def _length(resp: HTTPResponse) -> int | None:
    value = (resp.headers.get("Content-Length") or "").strip()
    return int(value) if value.isdigit() else None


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


def _time_left(url: str, timeout_s: float, deadline: float | None) -> float:
    """Return the socket timeout to use; raise DeadlinePassed once deadline passed."""
    if deadline is None:
        return timeout_s
    left = deadline - time.monotonic()
    if left <= 0:
        raise DeadlinePassed(f"{url} did not finish before its deadline")
    return min(timeout_s, left)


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

    With a deadline (time.monotonic seconds) each read returns what has arrived, and
    the deadline is checked between reads, so a slow drip cannot hold it open.
    """
    timeout_s = _time_left(url, timeout_s, deadline)
    have = part.stat().st_size if part.exists() else 0
    headers = _HEADERS | extra | ({"Range": f"bytes={have}-"} if have else {})
    try:
        resp = _open(url, headers, local, timeout_s)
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
        with part.open("ab" if start else "wb") as out:
            while (chunk := read(_CHUNK)) and size + len(chunk) <= max_bytes:
                hasher.update(chunk)
                out.write(chunk)
                size += len(chunk)
                _time_left(url, timeout_s, deadline)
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
    retries: int = 3,
    expected_sha256: str | None = None,
    allow_local_http: bool = False,
    timeout_s: float = 60,
    accept: str = "",
    user_agent: str = "",
    deadline: float | None = None,
) -> Downloaded:
    """Download url to dest in root via dest.part; raise ValueError or DownloadError.

    Network errors and 5xx, 408 or 429 answers are retried with backoff, resuming the
    part file with a Range request. dest is replaced only after the whole body arrived
    and matched expected_sha256 when given, so a failure leaves any old dest untouched.
    accept and user_agent, when given, are sent as the Accept and User-Agent headers
    (the DOR portal listings need Accept; huduser.gov refuses a non-browser agent).
    deadline, a time.monotonic() value, ends the download with DeadlinePassed; without
    one, the deadline is default_seconds(max_bytes) from now.
    """
    _check_url(url, allow_local_http)
    if max_bytes <= 0 or retries < 0:
        raise ValueError("max_bytes must be positive and retries not negative")
    if deadline is None:
        deadline = time.monotonic() + default_seconds(max_bytes)
    final = _inside(root, dest)
    part = _inside(root, final.with_suffix(final.suffix + ".part"))
    final.parent.mkdir(parents=True, exist_ok=True)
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
    os.replace(part, final)
    return Downloaded(path=final, sha256=digest, bytes=size, last_modified=modified)


def check_zip(path: Path, max_unzipped: int) -> list[str]:
    """Return the member names of a zip; raise DownloadError when it is not a safe zip.

    It is refused when unreadable, when a member name is absolute or has a drive or ..
    or the members would unpack to more than max_unzipped bytes (a zip bomb guard).
    """
    try:
        with zipfile.ZipFile(path) as archive:
            members = archive.infolist()
    except (zipfile.BadZipFile, OSError) as exc:
        raise DownloadError(f"{path.name} is not a readable zip: {exc}") from exc
    names = [m.filename for m in members]
    for name in names:
        rel = PurePosixPath(name.replace("\\", "/"))
        if rel.is_absolute() or ".." in rel.parts or PureWindowsPath(name).drive:
            raise DownloadError(f"{path.name} has an unsafe member name {name!r}")
    total = sum(m.file_size for m in members)
    if total > max_unzipped:
        raise DownloadError(
            f"{path.name} unpacks to {total:,} bytes, over the {max_unzipped:,} limit"
        )
    return names


def snapshot_of(out_dir: Path, date: dt.date) -> Snapshot:
    """Fingerprint every Parquet file under out_dir and sum rows from their metadata.

    Files are hashed in sorted relative path order; each adds its path, a zero byte,
    its size as eight bytes and its content, so a rename, edit or new file changes it.
    """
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
