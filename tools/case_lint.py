"""Fails when two tracked paths differ only by letter case.

The team lead's F1 merge check (2026-11-02) added it, so the repo also builds on macOS
and Windows: app/src/kit/Icons.tsx next to app/src/kit/icons/ and
app/src/gallery/Page04.tsx next to page04.ts built on Linux but not on case-insensitive
file systems. It compares every directory path and every file path without its last
extension, the way an import resolves.
"""

import shutil
import subprocess
import sys
from collections import defaultdict
from pathlib import PurePosixPath


def collisions(paths: list[str]) -> list[list[str]]:
    """Return groups of distinct names that are equal when lowercased."""
    seen: dict[str, set[str]] = defaultdict(set)
    for path in paths:
        p = PurePosixPath(path)
        for parent in p.parents:
            if str(parent) != ".":
                seen[str(parent).lower()].add(str(parent))
        seen[str(p).lower()].add(str(p))
        stem = str(p.with_suffix("")) if p.suffix else str(p)
        seen[stem.lower()].add(stem)
    return sorted(sorted(names) for names in seen.values() if len(names) > 1)


def main() -> int:
    git = shutil.which("git")
    if git is None:
        print("case_lint: git not found", file=sys.stderr)
        return 2
    out = subprocess.run(  # noqa: S603 (fixed argument list, no shell)
        [git, "ls-files", "-z"], check=True, capture_output=True, text=True
    ).stdout
    groups = collisions([p for p in out.split("\0") if p])
    for group in groups:
        names = ", ".join(group)
        print(f"case_lint: paths differ only by case: {names}", file=sys.stderr)
    return 1 if groups else 0


if __name__ == "__main__":
    sys.exit(main())
