"""This script writes a fitted-parameter file again under the registered protocol after
a re-registration that changed no fitted value (b2p.fitted.rebind), and prints the
keys that differ: only protocol_sha, and code_sha when --code-sha names the code the
fit ran on. Session V20 made it (V20-fit, 2026-11-22).

Usage, from the repo root: uv run python -I tools/v20_rebind_fitted.py --file
validation/fitted/<fips>-<sha>.json [--code-sha <40 hex>].
"""

import argparse
import json
from pathlib import Path

from b2p import fitted


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--file", type=Path, required=True)
    ap.add_argument("--code-sha", default=None)
    a = ap.parse_args()
    new, diff = fitted.rebind(a.file, a.file.parent, code_sha=a.code_sha)
    print(json.dumps({"from": a.file.name, "to": new.name, "differs_only_in": diff}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
