"""This script checks or rewrites engine/b2p/uv_lock.sha256, the uv.lock sha256 that the
engine tree hash covers (ARCH-4), so a wheel and a source checkout name the same
dependencies. Session V04 made it: make lint runs --check (exit 1 when stale) and
make uv-lock-digest runs --write.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from b2p.io import atomic_write
from b2p.treehash import (
    UV_LOCK_DIGEST,
    check_uv_lock_digest,
    render_uv_lock_digest,
    uv_lock_sha,
)

REPO = Path(__file__).resolve().parents[1]


def main(argv: list[str] | None = None) -> int:
    """Check (default) or write the digest file; return the exit code."""
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--check", action="store_true", help="fail when stale (default)")
    mode.add_argument("--write", action="store_true", help="rewrite the digest file")
    parser.add_argument("--lock", type=Path, default=REPO / "uv.lock")
    parser.add_argument(
        "--digest", type=Path, default=REPO / "engine" / "b2p" / UV_LOCK_DIGEST
    )
    args = parser.parse_args(argv)
    if args.write:
        atomic_write(args.digest, render_uv_lock_digest(uv_lock_sha(args.lock)))
        print(f"uv-lock-digest: wrote {args.digest}")
        return 0
    problem = check_uv_lock_digest(args.lock, args.digest)
    if problem is not None:
        print(f"uv-lock-digest: {problem}", file=sys.stderr)
        return 1
    print("uv-lock-digest: engine/b2p/uv_lock.sha256 matches uv.lock")
    return 0


if __name__ == "__main__":
    sys.exit(main())
