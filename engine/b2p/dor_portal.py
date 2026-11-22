"""This module lists folders of the Florida DOR property tax data portal (a SharePoint
site) and downloads its files through b2p.download, so through the transport Guard.
Session V11b made it for the vintage layers parcels-mapdata-dor and databook-dor; it
copies the listing checks of the nal-dor fetch (every entry must lie in its folder).
"""

import datetime as dt
import json
import os
from dataclasses import dataclass
from pathlib import Path, PurePosixPath
from typing import Any
from urllib.parse import quote

from b2p import download as dl
from b2p.download import DownloadError, data_dir, is_loopback_url, safe_child

DEFAULT_BASE = "https://floridarevenue.com"
ROOT = "/property/dataportal/Documents/PTO Data Portal"
API = "/property/dataportal/_api/web/GetFolderByServerRelativeUrl('{}')/{}"
JSON = "application/json;odata=nometadata"
MAX_LISTING_BYTES = 5_000_000
BASE_ENV = "B2P_DOR_PORTAL_URL"  # a loopback test portal; unset means the real one


@dataclass(frozen=True)
class Entry:
    """One listed file or folder; size and modified are as the portal lists them."""

    name: str
    url_path: str  # ServerRelativeUrl, checked to lie in the folder listed
    size: int | None
    modified: str


def base() -> str:
    """Return the portal base: B2P_DOR_PORTAL_URL (tests) or floridarevenue.com."""
    return os.environ.get(BASE_ENV, "").strip().rstrip("/") or DEFAULT_BASE


def public_url(url_path: str) -> str:
    """Return the real https URL of a portal path (what data.lock records)."""
    return DEFAULT_BASE + quote(url_path)


def listing_path(folder: str, kind: str) -> str:
    """Return the quoted API path that lists the Folders or Files of a portal folder."""
    return quote(API.format(folder, kind), safe="/'()")


def listing_url(folder: str, kind: str) -> str:
    """Return the real https URL of a folder listing (an as-of citation records it)."""
    return DEFAULT_BASE + listing_path(folder, kind)


def _get(
    url: str, dest: Path, cap: int, accept: str = "", sha: str | None = None
) -> dl.Downloaded:
    root = data_dir()
    dest.with_name(dest.name + ".part").unlink(missing_ok=True)  # no stale resume
    return dl.download(
        url,
        dest,
        root=root,
        max_bytes=cap,
        allow_local_http=is_loopback_url(url),
        accept=accept,
        expected_sha256=sha,
    )


def listing(folder: str, kind: str, tag: str) -> list[Entry]:
    """Return the Folders or Files entries of a portal folder, each checked to lie in
    it; an entry that does not is refused (left out, with a warning by the caller)."""
    api = listing_path(folder, kind)
    dest = safe_child(data_dir(), f"tmp/{tag}-{kind.lower()}.json")
    got = _get(base() + api, dest, MAX_LISTING_BYTES, JSON)
    try:
        values = json.loads(got.path.read_bytes())["value"]
    finally:
        got.path.unlink(missing_ok=True)
    found = []
    for raw in values:
        found.extend(_entry(raw, folder))
    return found


def _entry(raw: dict[str, Any], folder: str) -> list[Entry]:
    name, url = str(raw.get("Name", "")), str(raw.get("ServerRelativeUrl", ""))
    if "/" in name or ".." in PurePosixPath(url).parts or url != f"{folder}/{name}":
        return []
    text = str(raw.get("Length", "")).strip()
    size = int(text) if text.isdigit() else None
    return [Entry(name, url, size, str(raw.get("TimeLastModified", "")))]


def download(
    item: Entry, name: str, cap: int, expected_sha256: str | None = None
) -> dl.Downloaded:
    """Download a listed file to data/tmp/<name> within cap bytes (the Content-Length
    is checked before any body byte); a sha256 other than expected_sha256 raises."""
    if item.size is not None and item.size > cap:
        raise DownloadError(f"{item.url_path} is listed at {item.size:,} bytes")
    dest = safe_child(data_dir(), f"tmp/{name}")
    return _get(base() + quote(item.url_path), dest, cap, sha=expected_sha256)


def http_date(got: dl.Downloaded) -> str:
    """Return the Last-Modified date of a download as text, '' when none came."""
    value: dt.date | None = got.last_modified
    return "" if value is None else value.isoformat()
