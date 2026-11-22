"""This script bans calls that must go through one sanctioned module in production code.

Rule set io (ARCH-6): files and folders are put in place only by b2p.io, so os.replace,
os.rename, Path.replace, Path.rename and shutil.move are red anywhere else, bar the few
spots in the ALLOW table, each marked in the code by `# io-lint: allow <key>`.
Rule set spawn (V21, after V23 found a SIGSEGV): engine and API code starts a process
only through b2p.io.spawn (posix_spawn, never fork: on macOS a fork of a process that
ran the engine's native libraries can crash before exec), so subprocess.run, Popen,
call, check_call, check_output, getoutput, getstatusoutput and os.fork, forkpty,
system, popen, posix_spawn and the os.spawn family are red in engine/b2p and
api/b2p_api, bar b2p.io itself and the API supervisor (its own posix_spawn children).
Rule set http (ARCH-6): every HTTP exchange goes through b2p.transport (Guard and
open_url), so urllib openers, http.client connections, socket.create_connection and the
requests, httpx, urllib3 and aiohttp packages are red anywhere else, bar spots marked
`# http-lint: allow <key>`. Session V05a made it; V05b added urlretrieve and shutil.move
and removed the provider exception once the NaviGator call moved onto open_url. make
lint runs it, prints file:line per violation and exits 1.
"""

from __future__ import annotations

import ast
import re
import sys
from collections.abc import Callable, Iterator, Sequence
from pathlib import Path
from typing import NamedTuple

REPO = Path(__file__).resolve().parents[1]
# Production code folders under the repo; files in tests folders are skipped.
ROOTS = ("engine/b2p", "api/b2p_api", "layers", "tools", "bench")
# V21 (V23 checker finding, lead 2026-11-22): the test folders a rule set may also
# check (RuleSet.tests); only the spawn rules do.
TEST_ROOTS = ("engine/tests", "api/tests", "bench/tests")

Hit = tuple[int, int, str]  # first line, last line, message
Check = Callable[[ast.AST], Iterator[Hit]]


class RuleSet(NamedTuple):
    """Banned calls, the files that may make them freely, and the marked exceptions."""

    name: str  # the marker reads `# <name>-lint: allow <key>`
    check: Check
    exempt: frozenset[str]  # repo-relative files the rule set never checks
    allow: dict[str, tuple[str, str]]  # key: (file, why)
    # V21: the only folders the rule set checks (None: every production root)
    roots: tuple[str, ...] | None = None
    # V21: True when the rule set also checks the files of TEST_ROOTS
    tests: bool = False


def _module_aliases(tree: ast.AST, module: str) -> set[str]:
    """Return the names `import module [as x]` binds in a file."""
    return {
        alias.asname or alias.name
        for node in ast.walk(tree)
        if isinstance(node, ast.Import)
        for alias in node.names
        if alias.name == module
    }


_OS_MOVES = frozenset({"replace", "rename", "renames"})
_PATH_MOVES = frozenset({"replace", "rename"})
_SHUTIL_MOVES = frozenset({"move"})


def _span(node: ast.stmt | ast.expr) -> tuple[int, int]:
    """Return a node's first and last line."""
    return node.lineno, node.end_lineno or node.lineno


def _io_hits(tree: ast.AST) -> Iterator[Hit]:
    """Yield every rename-into-place outside b2p.io.

    os.replace / os.rename(s) and shutil.move are caught by name, called or not.
    Path.replace and Path.rename are caught by shape: a .replace or .rename call with
    exactly one positional argument and no keywords (str.replace takes two,
    DataFrame.rename and datetime.replace take keywords).
    """
    os_names = _module_aliases(tree, "os")
    shutil_names = _module_aliases(tree, "shutil")
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom) and node.module == "os" and node.level == 0:
            for alias in node.names:
                if alias.name in _OS_MOVES:
                    yield *_span(node), f"imports os.{alias.name}; use b2p.io"
        elif (
            isinstance(node, ast.ImportFrom)
            and node.module == "shutil"
            and node.level == 0
        ):
            for alias in node.names:
                if alias.name in _SHUTIL_MOVES:
                    yield *_span(node), f"imports shutil.{alias.name}; use b2p.io"
        elif isinstance(node, ast.Attribute) and node.attr in _OS_MOVES:
            if isinstance(node.value, ast.Name) and node.value.id in os_names:
                yield *_span(node), f"calls os.{node.attr}; use b2p.io"
        elif isinstance(node, ast.Attribute) and node.attr in _SHUTIL_MOVES:
            if isinstance(node.value, ast.Name) and node.value.id in shutil_names:
                yield *_span(node), f"calls shutil.{node.attr}; use b2p.io"
        elif (
            isinstance(node, ast.Call)
            and isinstance(node.func, ast.Attribute)
            and node.func.attr in _PATH_MOVES
            and not (
                isinstance(node.func.value, ast.Name) and node.func.value.id in os_names
            )
            and len(node.args) == 1
            and not isinstance(node.args[0], ast.Starred)
            and not node.keywords
        ):
            yield *_span(node), f"calls Path.{node.func.attr}; use b2p.io"


IO = RuleSet(
    name="io",
    check=_io_hits,
    exempt=frozenset({"engine/b2p/io.py"}),
    allow={
        "jobs-quarantine": (
            "api/b2p_api/jobs.py",
            "moves an unreadable job file aside; best effort, durability not needed",
        ),
        "transient-replace": (
            "engine/b2p/transient.py",
            "renames under the transient lock so a stopping fetch tracks the file",
        ),
    },
)
_OPENERS = frozenset({"urlopen", "urlretrieve", "build_opener", "OpenerDirector"})
_CONNECTIONS = frozenset({"HTTPConnection", "HTTPSConnection"})
_SOCKET_CONNECT = frozenset({"create_connection"})
_BANNED_MODULE = {
    "urllib.request": _OPENERS,
    "http.client": _CONNECTIONS,
    "socket": _SOCKET_CONNECT,
}
_HTTP_PACKAGES = frozenset({"requests", "httpx", "urllib3", "aiohttp"})
_USE = "use b2p.transport.open_url"


def _dotted(node: ast.expr) -> str | None:
    """Return a.b.c for a Name/Attribute chain, else None."""
    parts: list[str] = []
    while isinstance(node, ast.Attribute):
        parts.append(node.attr)
        node = node.value
    if not isinstance(node, ast.Name):
        return None
    parts.append(node.id)
    return ".".join(reversed(parts))


def _bound_modules(tree: ast.AST) -> dict[str, str]:
    """Return local dotted name -> banned module it names (urllib.request, ...)."""
    bound: dict[str, str] = {}
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                if alias.name in _BANNED_MODULE:
                    bound[alias.asname or alias.name] = alias.name
        elif isinstance(node, ast.ImportFrom) and node.module and node.level == 0:
            for alias in node.names:
                full = f"{node.module}.{alias.name}"
                if full in _BANNED_MODULE:
                    bound[alias.asname or alias.name] = full
    return bound


def _http_hits(tree: ast.AST) -> Iterator[Hit]:
    """Yield every HTTP client use outside b2p.transport.

    Caught: the openers (urlopen, urlretrieve, build_opener, OpenerDirector) of
    urllib.request, HTTPConnection and HTTPSConnection of http.client and
    socket.create_connection,
    by import or by attribute through any alias; and any import of requests, httpx,
    urllib3 or aiohttp. Types such as urllib.request.Request or http.client.
    HTTPResponse stay green.
    """
    bound = _bound_modules(tree)
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                if alias.name.split(".")[0] in _HTTP_PACKAGES:
                    yield *_span(node), f"imports {alias.name}; {_USE}"
        elif isinstance(node, ast.ImportFrom) and node.level == 0 and node.module:
            if node.module.split(".")[0] in _HTTP_PACKAGES:
                yield *_span(node), f"imports from {node.module}; {_USE}"
            for alias in node.names:
                if alias.name in _BANNED_MODULE.get(node.module, ()):
                    yield *_span(node), f"imports {node.module}.{alias.name}; {_USE}"
        elif isinstance(node, ast.Attribute):
            owner = _dotted(node.value)
            # A bound alias, or the full dotted name itself (import urllib, then
            # urllib.request.urlopen, works once anything loaded the submodule).
            module = None if owner is None else bound.get(owner)
            if module is None and owner in _BANNED_MODULE:
                module = owner
            if module is not None and node.attr in _BANNED_MODULE[module]:
                yield *_span(node), f"uses {module}.{node.attr}; {_USE}"


HTTP = RuleSet(
    name="http",
    check=_http_hits,
    exempt=frozenset({"engine/b2p/transport.py"}),
    allow={},
)
_SUBPROCESS = frozenset({
    "run", "Popen", "call", "check_call", "check_output", "getoutput",
    "getstatusoutput",
})  # fmt: skip
_OS_SPAWN = frozenset({
    "fork", "forkpty", "system", "popen", "posix_spawn", "posix_spawnp", "spawnl",
    "spawnle", "spawnlp", "spawnlpe", "spawnv", "spawnve", "spawnvp", "spawnvpe",
})  # fmt: skip
_SPAWN_USE = "use b2p.io.spawn"


def _spawn_hits(tree: ast.AST) -> Iterator[Hit]:
    """Yield every process start outside b2p.io.spawn: the subprocess starters and
    os.fork, system, popen and the spawn family, by import or through any alias.
    The exception types (SubprocessError, TimeoutExpired, ...) stay green."""
    banned = {"subprocess": _SUBPROCESS, "os": _OS_SPAWN}
    aliases = {m: _module_aliases(tree, m) for m in banned}
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom) and node.level == 0 and node.module:
            for alias in node.names:
                if alias.name in banned.get(node.module, ()):
                    what = f"{node.module}.{alias.name}"
                    yield *_span(node), f"imports {what}; {_SPAWN_USE}"
        elif isinstance(node, ast.Attribute) and isinstance(node.value, ast.Name):
            for module, names in banned.items():
                if node.value.id in aliases[module] and node.attr in names:
                    yield *_span(node), f"calls {module}.{node.attr}; {_SPAWN_USE}"


# V21 (V23 checker finding, lead 2026-11-22): a test that forks after pyarrow,
# DuckDB or threads ran in the pytest process can crash on macOS (SIGSEGV), so the
# spawn rules cover the tests too. These test files still start processes another
# way, each for the reason given; a new raw start anywhere else in the tests fails.
_POSIX = (
    "starts its child with os.posix_spawn directly (no fork), to test the API "
    "supervisor"
)
_LIVE = (
    "keeps a live child (Popen) that it signals, kills or waits on; b2p.io.spawn "
    "runs a process to its end"
)
_CWD = "runs git or a tool in a folder (cwd); b2p.io.spawn takes no cwd"
_RUN = (
    "runs a process to its end with subprocess.run; to convert to b2p.io.spawn "
    "(follow-up of the V23 checker finding)"
)
SPAWN_TEST_EXEMPT: dict[str, str] = {
    "api/tests/test_key_handling.py": _POSIX,
    "api/tests/test_orphans.py": _POSIX,
    "api/tests/test_supervisor.py": _POSIX,
    "bench/tests/test_lock.py": _LIVE,
    "bench/tests/test_scale.py": _LIVE,
    "engine/tests/test_arcgis_pbf.py": _LIVE,
    "engine/tests/test_registry_fetch_ignored_signals.py": _LIVE,
    "engine/tests/test_registry_fetch_stop.py": _LIVE,
    "engine/tests/test_registry_fetch_stop_downloads.py": _LIVE,
    "engine/tests/test_retention.py": _LIVE,
    "engine/tests/test_reuse.py": _LIVE,
    "engine/tests/test_treehash.py": _LIVE,
    "bench/tests/test_engine_tree.py": _CWD,
    "engine/tests/test_make_docs.py": _CWD,
    "engine/tests/test_pipeline.py": _CWD,
    "engine/tests/test_v21_runjson.py": _CWD,
    "api/tests/test_openapi.py": _RUN,
    "engine/tests/test_compiler_ingest_pdf.py": _RUN,
    "engine/tests/test_dated_rule_files.py": _RUN,
    "engine/tests/test_download_tls.py": _RUN,
    "engine/tests/test_io.py": _RUN,
    "engine/tests/test_pdf_form_caps.py": _RUN,
    "engine/tests/test_public.py": _RUN,
    "engine/tests/test_states.py": _RUN,
    "engine/tests/test_v21_checkpoint.py": _RUN,
}
SPAWN = RuleSet(
    name="spawn",
    check=_spawn_hits,
    exempt=frozenset(
        {"engine/b2p/io.py", "api/b2p_api/supervisor.py", *SPAWN_TEST_EXEMPT}
    ),
    allow={},
    roots=("engine/b2p/", "api/b2p_api/", *(f"{t}/" for t in TEST_ROOTS)),
    tests=True,
)
RULES: tuple[RuleSet, ...] = (IO, HTTP, SPAWN)


def _markers(source: str, name: str) -> dict[int, str]:
    """Return line number -> key for every `# <name>-lint: allow <key>` comment."""
    pattern = re.compile(rf"#\s*{re.escape(name)}-lint:\s*allow\s+([a-z0-9][a-z0-9-]*)")
    found: dict[int, str] = {}
    for number, line in enumerate(source.splitlines(), start=1):
        if match := pattern.search(line):
            found[number] = match.group(1)
    return found


def _check(
    source: str, rel: Path, used: set[tuple[str, str]] | None = None
) -> list[str]:
    shown = rel.as_posix()
    tree: ast.AST | None = None
    problems: list[tuple[int, str]] = []
    in_tests = shown.startswith(tuple(f"{t}/" for t in TEST_ROOTS))
    for rules in RULES:
        if shown in rules.exempt or (in_tests and not rules.tests):
            continue
        if rules.roots is not None and not shown.startswith(rules.roots):
            continue
        tree = tree or ast.parse(source, filename=shown)
        markers = _markers(source, rules.name)
        for number, key in markers.items():
            if rules.allow.get(key, ("",))[0] != shown:
                problems.append(
                    (
                        number,
                        f"{shown}:{number}: {rules.name}-lint key {key!r} is not "
                        "allowlisted for this file",
                    )
                )
        for first, last, message in rules.check(tree):
            keys = [markers.get(n) for n in range(first, last + 1)]
            ok = [k for k in keys if k and rules.allow.get(k, ("",))[0] == shown]
            if ok:
                if used is not None:
                    used.add((rules.name, ok[0]))
                continue
            problems.append((first, f"{shown}:{first}: {message}"))
    return [message for _, message in sorted(problems, key=lambda p: p[0])]


def check_source(source: str, rel: Path) -> list[str]:
    """Return one file:line message per banned call in one file's source."""
    return _check(source, rel)


def production_files(root: Path) -> Iterator[Path]:
    """Yield every .py file under the production roots, relative to root."""
    for folder in ROOTS:
        for path in sorted((root / folder).rglob("*.py")):
            rel = path.relative_to(root)
            if "tests" not in rel.parts:
                yield rel


def test_files(root: Path) -> Iterator[Path]:
    """Yield every .py file under the test roots, relative to root (V21)."""
    for folder in TEST_ROOTS:
        for path in sorted((root / folder).rglob("*.py")):
            yield path.relative_to(root)


ALLOW_FILES = sorted({f for rules in RULES for f, _ in rules.allow.values()})


def check_tree(root: Path) -> list[str]:
    """Return every banned call under root, then every allowlist entry left unused."""
    used: set[tuple[str, str]] = set()
    problems: list[str] = []
    for rel in (*production_files(root), *test_files(root)):
        problems += _check((root / rel).read_text(encoding="utf-8"), rel, used)
    for rules in RULES:
        for key, (file, _) in rules.allow.items():
            if (rules.name, key) not in used:
                problems.append(
                    f"{file}: {rules.name}-lint allowlist key {key} is unused"
                )
    return problems


def main(argv: Sequence[str]) -> int:
    """Check the tree at argv[0] (default the repo); print violations, 1 if any."""
    problems = check_tree(Path(argv[0]) if argv else REPO)
    for line in problems:
        print(line, file=sys.stderr)
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
