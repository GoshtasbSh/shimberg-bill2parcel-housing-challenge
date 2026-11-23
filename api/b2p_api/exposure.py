"""This module holds the workbench exposure rules (ARCH-24, AM4', 06-DESIGN D-4.12).
Session V27 WP2a made it: the start check (a non-loopback bind needs a login credential
file, TLS and an https public origin; wildcard hosts are refused), password login with
argon2id hashes (TL12, lead decision 2026-11-16), a session cookie that is HttpOnly,
Secure and SameSite=Strict, sliding-window rate limits on login and live evaluate, and
the 403 on compile routes when the bind is not loopback.

The credential file is set by the team lead outside the repo; this code reads it once at
start and never logs it. The CrossSiteGuard in app.py stays as a second check.
"""

from __future__ import annotations

import collections
import contextlib
import contextvars
import hashlib
import ipaddress
import json
import re
import secrets
import stat
import threading
import time
from collections.abc import Callable, Iterator, Mapping, Sequence
from pathlib import Path
from typing import TYPE_CHECKING, Any

from argon2 import PasswordHasher, extract_parameters
from argon2.exceptions import InvalidHashError, VerificationError, VerifyMismatchError
from fastapi import Request
from fastapi.responses import Response
from pydantic import BaseModel, Field
from starlette.datastructures import Headers
from starlette.responses import JSONResponse
from starlette.types import ASGIApp, Receive, Scope, Send

if TYPE_CHECKING:
    from b2p_api.app import Settings

REPO = Path(__file__).resolve().parents[2]
COOKIE = "b2p_session"
LOOPBACK_NAMES = frozenset({"localhost"})
# Paths that answer without a login when a credential file is set.
OPEN_PATHS = frozenset({"/api/health", "/api/login"})
LOGIN_PATH = "/api/login"
# WP2b (ARCH-24 (e)): the logged-in user of the request being served, read by
# JobRunner.submit for the per-user job quota. None without login. AuthGuard sets it
# for the request and resets it after; the threadpool copies it into sync handlers.
CURRENT_USER: contextvars.ContextVar[str | None] = contextvars.ContextVar(
    "b2p_user", default=None
)
# ARCH-24 (f): on a non-loopback bind these routes answer 403. Compile reads statutes
# and runs the language model. A statewide job is refused by the job routes themselves
# (b2p_api.app.refuse_statewide, WP2b), since it depends on the counties asked for;
# V25 WP3's statewide amendment-job route is refused by path here as well.
EXPOSED_403 = (
    re.compile(r"^/api/projects/[^/]+/compile(/|$)"),
    re.compile(r"^/api/projects/[^/]+/amendments/statewide(/|$)"),
)
EVALUATE = re.compile(r"/evaluate$")
# R1 (lead checker 2026-11-16): the weakest argon2id cost a stored hash may have, the
# OWASP Password Storage Cheat Sheet minimum (m=19456 KiB, t=2, p=1;
# https://cheatsheetseries.owasp.org/cheatsheets/Password_Storage_Cheat_Sheet.html,
# read 2026-11-16).
ARGON2_MIN_MEMORY_KIB = 19456
ARGON2_MIN_TIME = 2
# Q3: on a loopback bind with no credential file, a request that came through a
# proxy, or names a host that is not a loopback name, is refused.
# Starlette Headers match names case-insensitively (ASGI names are lowercase bytes).
PROXY_HEADERS = (
    "x-forwarded-for",
    "forwarded",
    "x-real-ip",
    "via",
    "x-forwarded-host",
    "x-forwarded-proto",
    "true-client-ip",
    "x-original-forwarded-for",
)
LOOPBACK_HOSTS = frozenset({"127.0.0.1", "localhost", "::1"})
SESSIONS_MAX = 1000  # estimate: far above the named users a workbench serves
USERS_MAX = 100  # estimate: a credential file is a short list of named users


def is_loopback(host: str) -> bool:
    """Tell whether host is a loopback name or address."""
    if host in LOOPBACK_NAMES:
        return True
    try:
        return ipaddress.ip_address(host.strip("[]")).is_loopback
    except ValueError:
        return False


def check_hosts(hosts: Sequence[str]) -> None:
    """Refuse a wildcard trusted host (ARCH-24 (f)); every host is listed exactly."""
    if any("*" in h for h in hosts):
        raise ValueError(
            "B2P_API_TRUSTED_HOSTS may not hold a wildcard (*); list each host name."
        )


def check_credential_path(path: Path) -> Path:
    """Return path resolved; refuse one inside the repo or readable by others."""
    real = path.expanduser().resolve()
    if real == REPO or REPO in real.parents:
        raise ValueError("the login credential file must live outside the repo.")
    try:
        mode = real.stat().st_mode
    except OSError:
        raise ValueError("the login credential file does not exist.") from None
    if mode & (stat.S_IRWXG | stat.S_IRWXO):
        raise ValueError(
            "the login credential file is readable by other users; chmod 600 it."
        )
    return real


def load_users(path: Path) -> dict[str, str]:
    """Return {user: argon2id hash} from the credential file {"users": {...}}."""
    real = check_credential_path(path)
    try:
        data = json.loads(real.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        raise ValueError("the login credential file is not readable JSON.") from None
    users = data.get("users") if isinstance(data, dict) else None
    if not isinstance(users, dict) or not users or len(users) > USERS_MAX:
        raise ValueError("the login credential file needs a users map (1-100 users).")
    for name, hashed in users.items():
        if not isinstance(name, str) or not isinstance(hashed, str):
            raise ValueError("every user and hash in the credential file is text.")
        if not hashed.startswith("$argon2id$"):
            raise ValueError(f"user {name!r} has no argon2id hash.")
        try:
            params = extract_parameters(hashed)
        except InvalidHashError:
            raise ValueError(f"user {name!r} has a malformed argon2id hash.") from None
        if (
            params.memory_cost < ARGON2_MIN_MEMORY_KIB
            or params.time_cost < ARGON2_MIN_TIME
        ):
            raise ValueError(
                f"user {name!r} has an argon2id hash weaker than "
                f"m={ARGON2_MIN_MEMORY_KIB} KiB, t={ARGON2_MIN_TIME}; hash it again."
            )
    return dict(users)


def check_exposure(s: Settings) -> None:
    """Refuse settings that would expose the workbench unsafely (ARCH-24 (a), (f))."""
    check_hosts(s.trusted_hosts)
    if s.credentials is not None:
        load_users(s.credentials)
    if is_loopback(s.bind_host):
        return
    if s.credentials is None:
        raise ValueError(
            f"refused to bind {s.bind_host}: a non-loopback bind needs a login "
            "credential file (B2P_API_CREDENTIALS) and TLS."
        )
    if s.tls_cert is None or s.tls_key is None:
        raise ValueError(
            f"refused to bind {s.bind_host}: a non-loopback bind needs TLS "
            "(B2P_API_TLS_CERT and B2P_API_TLS_KEY)."
        )
    for p in (s.tls_cert, s.tls_key):
        if not p.is_file():
            raise ValueError(f"refused: the TLS file {p.name} does not exist.")
    if not s.public_origin:
        raise ValueError(
            "refused: a non-loopback bind needs the public origin "
            "(B2P_API_PUBLIC_ORIGIN)."
        )
    if not s.public_origin.startswith("https://") or "*" in s.public_origin:
        raise ValueError("refused: the public origin must be one https:// origin.")


def served_origins(s: Settings) -> tuple[str, ...]:
    """Return the CORS and CrossSiteGuard origins: only the public one when exposed."""
    if is_loopback(s.bind_host):
        return s.origins
    return (s.public_origin,) if s.public_origin else ()


def refusal(
    status: int, code: str, reason: str, headers: Mapping[str, str] | None = None
) -> JSONResponse:
    """Answer with the ApiError shape (code, reason, items) app.py uses."""
    return JSONResponse(
        {"code": code, "reason": reason, "items": []},
        status_code=status,
        headers=dict(headers or {}),
    )


class SlidingWindow:
    """At most limit hits per key in any window_s seconds (oldest hits expire)."""

    def __init__(self, limit: int, window_s: float = 60.0) -> None:
        self.limit = limit
        self.window_s = window_s
        self._hits: dict[str, collections.deque[float]] = {}
        self._lock = threading.Lock()

    def hit(self, key: str, now: float | None = None) -> bool:
        """Count one hit for key; return False (and count nothing) when over limit."""
        now = time.monotonic() if now is None else now
        with self._lock:
            hits = self._hits.setdefault(key, collections.deque())
            while hits and now - hits[0] >= self.window_s:
                hits.popleft()
            if len(hits) >= self.limit:
                return False
            hits.append(now)
            if len(self._hits) > SESSIONS_MAX:
                self._prune(now)
            return True

    def retry_after(self, key: str, now: float | None = None) -> int:
        now = time.monotonic() if now is None else now
        with self._lock:
            hits = self._hits.get(key)
            if not hits:
                return 1
            return max(1, int(self.window_s - (now - hits[0])) + 1)

    def _prune(self, now: float) -> None:
        stale = [
            k for k, h in self._hits.items() if not h or now - h[-1] >= self.window_s
        ]
        for key in stale:
            del self._hits[key]


class Sessions:
    """Logged-in sessions kept in memory: sha256(token) -> (user, expiry)."""

    def __init__(self, users: Mapping[str, str], hours: int) -> None:
        self._users = dict(users)
        self._ttl = hours * 3600.0
        self._hasher = PasswordHasher()
        # an unknown user is checked against this hash too, so timing does not tell
        # which user names exist
        self._decoy = self._hasher.hash(secrets.token_urlsafe(16))
        self._live: dict[str, tuple[str, float]] = {}
        self._lock = threading.Lock()

    def login(self, user: str, password: str) -> str | None:
        """Return a new session token for a right user and password, else None."""
        hashed = self._users.get(user, self._decoy)
        try:
            self._hasher.verify(hashed, password)
        except (VerifyMismatchError, VerificationError, InvalidHashError):
            return None
        if user not in self._users:
            return None
        token = secrets.token_urlsafe(32)
        now = time.monotonic()
        with self._lock:
            self._live = {k: v for k, v in self._live.items() if v[1] > now}
            if len(self._live) >= SESSIONS_MAX:
                oldest = min(self._live, key=lambda k: self._live[k][1])
                del self._live[oldest]
            self._live[_digest(token)] = (user, now + self._ttl)
        return token

    def user(self, token: str | None) -> str | None:
        """Return the user of a live session token, else None."""
        if not token:
            return None
        with self._lock:
            found = self._live.get(_digest(token))
            if found is None:
                return None
            if found[1] <= time.monotonic():
                del self._live[_digest(token)]
                return None
            return found[0]

    def logout(self, token: str | None) -> None:
        if token:
            with self._lock:
                self._live.pop(_digest(token), None)


def _digest(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def cookie_header(token: str, max_age_s: int) -> str:
    """Return the Set-Cookie value: HttpOnly, Secure, SameSite=Strict (ARCH-24 (c))."""
    return (
        f"{COOKIE}={token}; Max-Age={max_age_s}; Path=/; HttpOnly; Secure; "
        "SameSite=Strict"
    )


def clear_cookie_header() -> str:
    return f"{COOKIE}=; Max-Age=0; Path=/; HttpOnly; Secure; SameSite=Strict"


def _cookie(scope: Scope) -> str | None:
    raw = Headers(scope=scope).get("cookie") or ""
    for part in raw.split(";"):
        name, _, value = part.strip().partition("=")
        if name == COOKIE:
            return value or None
    return None


def _host(headers: Headers) -> str:
    """Return the host name of the Host header, without port or IPv6 brackets."""
    raw = headers.get("host") or ""
    if raw.startswith("["):
        return raw[1:].split("]", 1)[0]
    return raw.rsplit(":", 1)[0] if raw.count(":") == 1 else raw


def _client_key(scope: Scope) -> str:
    client = scope.get("client")
    return str(client[0]) if client else "unknown"


class ExposureGuard:
    """On a non-loopback bind, refuse compile routes with 403 (ARCH-24 (f)). On a
    loopback bind with no credential file (open), refuse with 403 any request that
    carries a proxy header or names a host that is not a loopback name (Q3): a
    reverse proxy in front of 127.0.0.1 would make the open API public, so a proxy
    deployment must set the credential file."""

    def __init__(
        self, app: ASGIApp, exposed: bool, open_loopback: bool = False
    ) -> None:
        self.app = app
        self.exposed = exposed
        self.open_loopback = open_loopback

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if self.open_loopback and scope["type"] in ("http", "websocket"):
            headers = Headers(scope=scope)
            if (
                any(h in headers for h in PROXY_HEADERS)
                or _host(headers) not in LOOPBACK_HOSTS
            ):
                await refusal(
                    403,
                    "proxied_without_login",
                    "This workbench has no login, so it answers only local requests; "
                    "a proxy deployment needs the credential file.",
                )(scope, receive, send)
                return
        if (
            self.exposed
            and scope["type"] == "http"
            and any(p.search(scope["path"]) for p in EXPOSED_403)
        ):
            await refusal(
                403,
                "not_on_exposed_server",
                "This action runs only on a local workbench, not on this server.",
            )(scope, receive, send)
            return
        await self.app(scope, receive, send)


class AuthGuard:
    """Refuse every API call without a live session (401) when login is on; the user
    is put in scope["state"]["b2p_user"] for the rate limits and job quotas."""

    def __init__(self, app: ASGIApp, sessions: Sessions | None) -> None:
        self.app = app
        self.sessions = sessions

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if (
            self.sessions is not None
            and scope["type"] in ("http", "websocket")
            and scope.get("method") != "OPTIONS"
            and scope["path"] not in OPEN_PATHS
        ):
            user = self.sessions.user(_cookie(scope))
            if user is None:
                await refusal(401, "login_required", "Log in to use this workbench.")(
                    scope, receive, send
                )
                return
            scope.setdefault("state", {})["b2p_user"] = user
            with acting_user(user):
                await self.app(scope, receive, send)
            return
        await self.app(scope, receive, send)


@contextlib.contextmanager
def acting_user(user: str | None) -> Iterator[None]:
    """Set CURRENT_USER for the block and restore the old value after."""
    token = CURRENT_USER.set(user)
    try:
        yield
    finally:
        CURRENT_USER.reset(token)


class RateLimit:
    """429 after the login limit (per client address) or the live evaluate limit (per
    user, else per address), each per minute (ARCH-24 (d))."""

    def __init__(
        self, app: ASGIApp, login: SlidingWindow, evaluate: SlidingWindow
    ) -> None:
        self.app = app
        self.login = login
        self.evaluate = evaluate

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] == "http" and scope["method"] != "OPTIONS":
            path = scope["path"]
            limiter: SlidingWindow | None = None
            key = _client_key(scope)
            if path == LOGIN_PATH:
                limiter = self.login
            elif EVALUATE.search(path):
                limiter = self.evaluate
                key = str(scope.get("state", {}).get("b2p_user") or key)
            if limiter is not None and not limiter.hit(key):
                await refusal(
                    429,
                    "rate_limited",
                    "Too many requests; wait a minute and try again.",
                    {"Retry-After": str(limiter.retry_after(key))},
                )(scope, receive, send)
                return
        await self.app(scope, receive, send)


class LoginBody(BaseModel):
    """The body of POST /api/login."""

    user: str = Field(min_length=1, max_length=128)
    password: str = Field(min_length=1, max_length=1024)


def login_handlers(
    sessions: Sessions, hours: int
) -> tuple[Callable[..., Any], Callable[..., Any]]:
    """Return the login and logout endpoints (kept out of the OpenAPI schema)."""

    async def login(body: LoginBody) -> Response:
        token = sessions.login(body.user, body.password)
        if token is None:
            return refusal(401, "bad_login", "The user name or password is wrong.")
        response = Response(status_code=204)
        response.headers["set-cookie"] = cookie_header(token, hours * 3600)
        return response

    async def logout(request: Request) -> Response:
        sessions.logout(request.cookies.get(COOKIE))
        response = Response(status_code=204)
        response.headers["set-cookie"] = clear_cookie_header()
        return response

    return login, logout
