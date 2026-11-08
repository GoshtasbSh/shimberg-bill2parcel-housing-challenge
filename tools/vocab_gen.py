"""This script renders the one vocabulary (engine/b2p/vocab.yaml) into the app's
app/src/api/vocab.ts and the plain glossary docs/glossary.md. Session V09 made it;
make types runs it, and make lint fails when either committed file differs.
"""

from __future__ import annotations

import sys
from pathlib import Path

from b2p import vocab
from b2p.io import atomic_write

REPO = Path(__file__).resolve().parents[1]
TS = REPO / "app" / "src" / "api" / "vocab.ts"
GLOSSARY = REPO / "docs" / "glossary.md"


def main() -> int:
    """Write both files from vocab.yaml; return the exit code."""
    v = vocab.load()
    atomic_write(TS, vocab.render_ts(v))
    atomic_write(GLOSSARY, vocab.render_glossary(v))
    print(f"vocab-gen: wrote {TS.relative_to(REPO)} and {GLOSSARY.relative_to(REPO)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
