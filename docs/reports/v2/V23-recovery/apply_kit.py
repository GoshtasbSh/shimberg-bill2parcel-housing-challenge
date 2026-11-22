"""Session V23 recovery (2026-11-22): apply V23's recorded edits to the V21- and
main-owned engine files after the 2026-11-21 Dropbox outage. Usage: apply_kit.py
<tree> [--write]. Each edit needs its old text exactly once; one already applied
(new text present, old absent) is skipped; the rest are listed as MISS. Dry run
unless --write."""

import json
import sys
from pathlib import Path


def main(tree: Path, write: bool) -> dict[str, int]:
    kit = Path(__file__).with_name("v23-shared-edits.json")
    items = json.loads(kit.read_text(encoding="utf-8"))
    cache: dict[str, str | None] = {}
    stat = {"ok": 0, "done": 0, "miss": 0, "nofile": 0}
    for it in items:
        name = it["file"]
        if name not in cache:
            path = tree / name
            cache[name] = path.read_text(encoding="utf-8") if path.is_file() else None
        text = cache[name]
        if text is None:
            stat["nofile"] += 1
            print("NOFILE", it["ts"], name)
            continue
        old, new = it["old"], it["new"]
        count = text.count(old)
        if count == 1:
            cache[name] = text.replace(old, new, 1)
            stat["ok"] += 1
        elif count == 0 and new in text:
            stat["done"] += 1
        else:
            stat["miss"] += 1
            print(f"MISS({count})", it["ts"], name, repr(old[:70]))
    print(stat)
    if write:
        for name, text in cache.items():
            if text is not None:
                (tree / name).write_text(text, encoding="utf-8")
    return stat


if __name__ == "__main__":
    main(Path(sys.argv[1]), "--write" in sys.argv)
