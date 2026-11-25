"""Score the step 8 runs on every unseen bill against its adjudicated answer key and
pool the counts, with a one-sided 95% lower bound on recall (Clopper and Pearson).
The lead wrote it on 2026-11-24 for step 8 of the extraction proof plan.

Usage: uv run python -I tools/step8_score.py RUNS_DIR BILLS_DIR GOLD_DIR STEM [STEM ...]
Each STEM needs BILLS_DIR/STEM.html (or .pdf), RUNS_DIR/STEM.yaml and .log.json, and
GOLD_DIR/STEM.gold.yaml.
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from extraction_score import (  # type: ignore[import-not-found]  # noqa: E402
    lower_bound,
    main,
)


def run(runs: str, bills: str, gold: str, *stems: str) -> None:
    total = {
        "captured": 0,
        "model": 0,
        "model_n": 0,
        "side": 0,
        "side_n": 0,
        "wrong": 0,
        "flagged": 0,
    }
    for s in stems:
        print(f"== {s}")
        got = main(
            next(str(b) for b in Path(bills).glob(f"{s}.*")),
            f"{runs}/{s}.yaml",
            f"{runs}/{s}.log.json",
            f"{gold}/{s}.gold.yaml",
        )
        for k in total:
            total[k] += got[k]
    allf, alln = total["model"] + total["side"], total["model_n"] + total["side_n"]
    print("== pooled")
    for name, f, n in (
        ("model rules", total["model"], total["model_n"]),
        ("side conditions", total["side"], total["side_n"]),
        ("all key rules", allf, alln),
        ("side captured (quote)", total["captured"], total["side_n"]),
        ("all key rules, side by quote", total["model"] + total["captured"], alln),
    ):
        print(
            f"{name}: {f} of {n}; recall at least {lower_bound(f, n):.1%}"
            " (95% one-sided)"
        )
    print(
        f"wrong model rules: {total['wrong']} ({total['flagged']} flagged by "
        "readers, a conflict or a number not in the quote; "
        f"{total['wrong'] - total['flagged']} silent)"
    )


if __name__ == "__main__":
    run(*sys.argv[1:])
