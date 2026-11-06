"""This script checks the import boundaries of the engine and API production code.

No file may import another first-party module's private name or private module, and
the API may reach the engine only through b2p.public (ARCH-1). Session V01 made it and
V05a closed its gaps (b2p.x through a bound b2p, private names of facade modules,
import_module strings); make lint runs it, prints file:line and exits 1.
"""

from __future__ import annotations

import ast
import sys
from collections.abc import Iterator, Sequence
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
PACKAGES = ("engine/b2p", "api/b2p_api")  # production package folders under the repo
FIRST_PARTY = ("b2p", "b2p_api")
FACADE = "b2p.public"
VIA = f"the API reaches the engine through {FACADE}"


def is_private(name: str) -> bool:
    """Return True for a leading-underscore name that is not a dunder (__version__)."""
    return name.startswith("_") and not (name.startswith("__") and name.endswith("__"))


def module_name(rel: Path) -> tuple[str, bool]:
    """Return the dotted module a repo-relative file defines and if it is a package."""
    parts = list(rel.with_suffix("").parts[1:])  # drop "engine" or "api"
    package = parts[-1] == "__init__"
    if package:
        parts.pop()
    return ".".join(parts), package


def target_of(node: ast.ImportFrom, own: str, package: bool) -> str:
    """Return the absolute module a from-import names, resolving relative levels."""
    if node.level == 0:
        return node.module or ""
    base = own.split(".") if package else own.split(".")[:-1]
    base = base[: len(base) - (node.level - 1)]
    return ".".join([*base, node.module] if node.module else base)


def private_module(target: str) -> bool:
    """Return True for a first-party module path with a private part."""
    parts = target.split(".")
    return parts[0] in FIRST_PARTY and any(is_private(p) for p in parts)


def facade_ok(target: str, names: Sequence[str]) -> bool:
    """Return True when an API import of an engine name goes through b2p.public."""
    if target.split(".")[0] != "b2p":
        return True
    return target == FACADE or (target == "b2p" and all(n == "public" for n in names))


def _chain(node: ast.expr) -> list[str]:
    """Return the dotted names of an attribute chain from its root name, else []."""
    parts: list[str] = []
    while isinstance(node, ast.Attribute):
        parts.append(node.attr)
        node = node.value
    return [node.id, *reversed(parts)] if isinstance(node, ast.Name) else []


def _facade_names(tree: ast.AST) -> tuple[set[str], bool]:
    """Return the names an API file binds to b2p.public or to a name exported by it,
    and whether `import b2p.public` binds the bare name b2p."""
    names: set[str] = set()
    binds_b2p = False
    for node in ast.walk(tree):
        if (
            isinstance(node, ast.ImportFrom)
            and node.level == 0
            and node.module == FACADE
        ):
            names.update(a.asname or a.name for a in node.names)
        elif isinstance(node, ast.Import):
            for alias in node.names:
                if alias.name == FACADE and alias.asname:
                    names.add(alias.asname)
                elif alias.name == FACADE:
                    binds_b2p = True
    return names, binds_b2p


def _module_string(node: ast.Call) -> str | None:
    """Return the literal module of importlib.import_module("x") or __import__("x")."""
    func = node.func
    called = _chain(func) if isinstance(func, ast.Attribute) else []
    if isinstance(func, ast.Name):
        called = [func.id]
    if called not in (
        ["importlib", "import_module"],
        ["import_module"],
        ["__import__"],
    ):
        return None
    first = node.args[0] if node.args else None
    if isinstance(first, ast.Constant) and isinstance(first.value, str):
        return first.value
    return None


def _through(chain: list[str], names: set[str], binds_b2p: bool) -> bool:
    """Return True when a chain starts at the facade or at a name it exported."""
    if not chain:
        return False
    return chain[0] in names or (binds_b2p and chain[:2] == ["b2p", "public"])


def _api_attribute(node: ast.Attribute, names: set[str], binds_b2p: bool) -> str | None:
    """Return why an API attribute chain breaks the facade boundary, else None.

    `import b2p.public` binds b2p, so b2p.runs.x would reach the engine directly; and a
    private attribute of a facade-exported module (download._x) is a private name.
    """
    chain = _chain(node)
    if not chain:
        return None
    if (
        binds_b2p
        and chain[0] == "b2p"
        and isinstance(node.value, ast.Name)
        and chain[1] != "public"
        and not chain[1].startswith("__")
    ):
        return f"reaches b2p.{chain[1]}; {VIA}"
    if _through(chain, names, binds_b2p) and is_private(node.attr):
        return f"reads the private name {node.attr} through {FACADE}"
    return None


def check_source(source: str, rel: Path) -> list[str]:
    """Return one file:line message per boundary violation in one file's source.

    Private names are refused from any other module; private modules only from first
    party ones (a third-party private module is a pinning risk, not a boundary).
    """
    own, package = module_name(rel)
    in_api = own.split(".")[0] == "b2p_api"
    shown = rel.as_posix()
    tree = ast.parse(source, filename=shown)
    names, binds_b2p = _facade_names(tree) if in_api else (set(), False)
    problems: list[tuple[int, str]] = []
    for node in ast.walk(tree):
        line = getattr(node, "lineno", 0)
        at = f"{shown}:{line}:"

        def add(message: str, line: int = line, at: str = at) -> None:
            problems.append((line, f"{at} {message}"))

        if isinstance(node, ast.ImportFrom):
            target = target_of(node, own, package)
            names_ = [a.name for a in node.names]
            if private_module(target):
                add(f"imports the private module {target}")
            if target != own:
                for n in names_:
                    if is_private(n):
                        add(f"imports the private name {n} from {target}")
            if in_api and not facade_ok(target, names_):
                add(f"imports {target}; {VIA}")
        elif isinstance(node, ast.Import):
            for alias in node.names:
                if private_module(alias.name):
                    add(f"imports the private module {alias.name}")
                if (
                    in_api
                    and alias.name.split(".")[0] == "b2p"
                    and alias.name != FACADE
                ):
                    add(f"imports {alias.name}; {VIA}")
        elif isinstance(node, ast.Call):
            if (module := _module_string(node)) is not None:
                if private_module(module):
                    add(f"imports the private module {module}")
                elif in_api and module.split(".")[0] == "b2p" and module != FACADE:
                    add(f"imports {module}; {VIA}")
            elif in_api and _chain(node.func) == ["getattr"] and len(node.args) >= 2:
                obj, attr = node.args[0], node.args[1]
                if (
                    isinstance(attr, ast.Constant)
                    and isinstance(attr.value, str)
                    and is_private(attr.value)
                    and _through(_chain(obj), names, binds_b2p)
                ):
                    add(f"reads the private name {attr.value} through {FACADE}")
        elif in_api and isinstance(node, ast.Attribute):
            if (why := _api_attribute(node, names, binds_b2p)) is not None:
                add(why)
    return [message for _, message in sorted(problems, key=lambda p: p[0])]


def production_files(root: Path) -> Iterator[Path]:
    """Yield every .py file of the production packages under root, relative to root.

    Files in tests folders are skipped: tests may import private names to test them.
    """
    for folder in PACKAGES:
        for path in sorted((root / folder).rglob("*.py")):
            rel = path.relative_to(root)
            if "tests" not in rel.parts:
                yield rel


def check_tree(root: Path) -> list[str]:
    """Return every boundary violation in the production code under root."""
    problems: list[str] = []
    for rel in production_files(root):
        problems += check_source((root / rel).read_text(encoding="utf-8"), rel)
    return problems


def main(argv: Sequence[str]) -> int:
    """Check the tree at argv[0] (default the repo); print violations, 1 if any."""
    problems = check_tree(Path(argv[0]) if argv else REPO)
    for line in problems:
        print(line, file=sys.stderr)
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
