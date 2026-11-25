"""This file finds a typed US address with geopy's Photon geocoder (photon.komoot.io,
OpenStreetMap data under the ODbL) for the parcel lookup's address type-ahead.

The lead made it on 2026-11-25 at the team lead's request. Every call goes through the
engine's one HTTP guard (b2p.transport, ARCH-6) to https://photon.komoot.io only, with
no redirect, a 2 s deadline, a size cap and a generic User-Agent; the typed text is
never logged.
"""

from __future__ import annotations

import functools
import json
import logging
import math
import re
import threading
import time
import urllib.request
from collections import OrderedDict
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any
from urllib.parse import urlsplit

from b2p.public import Guard, open_url, wire_budget

PHOTON_HOST = "photon.komoot.io"
USER_AGENT = "Bill2Parcel parcel lookup"  # generic: no person, email or machine name
TIMEOUT_S = 2.0  # estimate: a type-ahead answer later than this is not waited for
RESPONSE_MAX = 256 * 1024  # estimate: a few Photon features are a few kB
FETCH_LIMIT = 6  # places asked of Photon; some are dropped by the filters below
PLACES_MAX = 5  # places kept after the filters
# estimate: a box around the 50 states, DC, Puerto Rico and the US Virgin Islands
# ((lat, lon) corners); Photon filters results to it and the country code check below
# drops the parts of Canada and Mexico inside it.
US_BOX = ((17.5, -180.0), (71.5, -64.5))
# Photon feature types too wide to stand for one address (they would land on whatever
# parcel lies at the centre of a city or county).
WIDE_TYPES = frozenset({"country", "state", "county", "city"})
LABEL_MAX = 200
CACHE_MAX = 256  # estimate: the distinct texts a few people type in ten minutes
CACHE_S = 600.0  # estimate: OpenStreetMap places seldom change within ten minutes
# Test-only urllib handlers for the Photon call (a fake answer); empty in use.
GEOCODER_HANDLERS: tuple[urllib.request.BaseHandler, ...] = ()

# geopy logs each request URL (which holds the typed text) at debug level and HTTP
# error bodies at info level; its logger is silenced so neither can reach a log.
logging.getLogger("geopy").setLevel(logging.CRITICAL + 1)


class GeocodeError(Exception):
    """The geocoder call failed; the message never holds the typed text."""


@dataclass(frozen=True)
class Place:
    """One US place the geocoder found: a display label and its WGS84 point."""

    label: str
    lat: float
    lon: float


def photon_policy(url: str) -> None:
    """Refuse any URL but https://photon.komoot.io (port 443, no user name); the
    transport runs it before any socket opens (b2p.transport.HostPolicy)."""
    parts = urlsplit(url)
    if (
        parts.scheme != "https"
        or (parts.hostname or "").rstrip(".").lower() != PHOTON_HOST
        or parts.port not in (None, 443)
        or parts.username is not None
        or parts.password is not None
    ):
        raise GeocodeError(f"the geocoder may call only https://{PHOTON_HOST}")


def fetch(url: str, headers: Mapping[str, str], timeout_s: float) -> bytes:
    """GET url through the HTTP guard: Photon's host only, no redirect, a deadline of
    timeout_s for the whole exchange and at most RESPONSE_MAX bytes of body."""
    deadline = time.monotonic() + timeout_s
    guard = Guard(url, deadline, wire_budget(RESPONSE_MAX))
    try:
        with open_url(
            url,
            dict(headers),
            False,
            timeout_s,
            guard,
            policy=photon_policy,
            handlers=GEOCODER_HANDLERS,
            follow_redirects=False,
        ) as resp:
            body = resp.read(RESPONSE_MAX + 1)
    finally:
        guard.close()
    if len(body) > RESPONSE_MAX:
        raise GeocodeError("the geocoder answer is over its size cap")
    return bytes(body)


@functools.cache
def _photon() -> Any:
    """Build the one geopy Photon geocoder on first use (geopy loads only then), its
    requests sent by an adapter on the HTTP guard (geopy's own adapters never run)."""
    from geopy.adapters import BaseSyncAdapter  # type: ignore[import-untyped]
    from geopy.geocoders import Photon  # type: ignore[import-untyped]

    class GuardedAdapter(BaseSyncAdapter):  # type: ignore[misc]
        """geopy's sync adapter interface, answered by fetch (proxies unused)."""

        def get_text(self, url: str, *, timeout: float, headers: Any) -> str:
            return fetch(url, headers, float(timeout)).decode("utf-8")

        def get_json(self, url: str, *, timeout: float, headers: Any) -> Any:
            return json.loads(self.get_text(url, timeout=timeout, headers=headers))

    return Photon(
        scheme="https",
        domain=PHOTON_HOST,
        user_agent=USER_AGENT,
        timeout=TIMEOUT_S,
        adapter_factory=GuardedAdapter,
    )


def _text(value: object) -> str | None:
    if not isinstance(value, str):
        return None
    text = " ".join(value.split())
    return text or None


def label_of(props: Mapping[str, Any]) -> str | None:
    """Return "name, number street, place, state postcode" from Photon properties."""
    street = " ".join(
        t for t in (_text(props.get("housenumber")), _text(props.get("street"))) if t
    )
    name = _text(props.get("name"))
    place = next(
        (
            t
            for k in ("city", "town", "village", "locality", "district", "county")
            if (t := _text(props.get(k)))
        ),
        None,
    )
    tail = " ".join(
        t for t in (_text(props.get("state")), _text(props.get("postcode"))) if t
    )
    parts = [name if name != street else None, street or None, place, tail or None]
    label = ", ".join(p for p in parts if p)
    return label[:LABEL_MAX] or None


def search(query: str, bias: tuple[float, float] | None) -> list[Place]:
    """Ask Photon for US places matching query, nearest bias (lat, lon) first when
    given; raise GeocodeError (with no query text) when the call fails."""
    try:
        found = _photon().geocode(
            query,
            exactly_one=False,
            timeout=TIMEOUT_S,
            location_bias=bias,
            language="en",
            limit=FETCH_LIMIT,
            bbox=US_BOX,
        )
    except Exception as exc:  # any failure is one plain error, the URL left out
        raise GeocodeError(f"the geocoder call failed ({type(exc).__name__})") from None
    places: list[Place] = []
    for location in found or []:
        raw = location.raw if isinstance(location.raw, dict) else {}
        props = raw.get("properties")
        if not isinstance(props, dict):
            continue
        if str(props.get("countrycode", "")).upper() != "US":
            continue
        if props.get("type") in WIDE_TYPES:
            continue
        lat, lon = float(location.latitude), float(location.longitude)
        if not (math.isfinite(lat) and math.isfinite(lon)):
            continue
        if not (-90 <= lat <= 90 and -180 <= lon <= 180):
            continue
        label = label_of(props)
        if label is None or any(p.label == label for p in places):
            continue
        places.append(Place(label, lat, lon))
        if len(places) == PLACES_MAX:
            break
    return places


_CACHE: OrderedDict[tuple[str, tuple[float, float] | None], tuple[float, list[Place]]]
_CACHE = OrderedDict()
_CACHE_LOCK = threading.Lock()
_SPACES = re.compile(r"\s+")


def cached_search(query: str, bias: tuple[float, float] | None) -> list[Place]:
    """search, answered from memory for the same folded text and bias within CACHE_S
    seconds (a type-ahead asks the same text again on every edit back); a failure is
    raised and never kept."""
    key = (_SPACES.sub(" ", query).strip().casefold(), bias)
    now = time.monotonic()
    with _CACHE_LOCK:
        hit = _CACHE.get(key)
        if hit is not None and now - hit[0] < CACHE_S:
            _CACHE.move_to_end(key)
            return list(hit[1])
    places = search(query, bias)
    with _CACHE_LOCK:
        _CACHE[key] = (now, places)
        _CACHE.move_to_end(key)
        while len(_CACHE) > CACHE_MAX:
            _CACHE.popitem(last=False)
    return list(places)
