"""This script checks the import boundaries of the engine and API production code.

No file may import another first-party module's private name or private module, and
the API may reach the engine only through b2p.public (ARCH-1). Session V01 made it;
make lint runs it, and it prints file:line per violation and exits 1.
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


def check_source(source: str, rel: Path) -> list[str]:
    """Return one file:line message per boundary violation in one file's source.

    Private names are refused from any other module; private modules only from first
    party ones (a third-party private module is a pinning risk, not a boundary).
    """
    own, package = module_name(rel)
    in_api = own.split(".")[0] == "b2p_api"
    shown = rel.as_posix()
    problems: list[str] = []
    for node in ast.walk(ast.parse(source, filename=shown)):
        at = f"{shown}:{getattr(node, 'lineno', 0)}:"
        if isinstance(node, ast.ImportFrom):
            target = target_of(node, own, package)
            names = [a.name for a in node.names]
            if private_module(target):
                problems.append(f"{at} imports the private module {target}")
            if target != own:
                problems += [
                    f"{at} imports the private name {n} from {target}"
                    for n in names
                    if is_private(n)
                ]
            if in_api and not facade_ok(target, names):
                problems.append(f"{at} imports {target}; {VIA}")
        elif isinstance(node, ast.Import):
            for alias in node.names:
                if private_module(alias.name):
                    problems.append(f"{at} imports the private module {alias.name}")
                if (
                    in_api
                    and alias.name.split(".")[0] == "b2p"
                    and alias.name != FACADE
                ):
                    problems.append(f"{at} imports {alias.name}; {VIA}")
    return problems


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
