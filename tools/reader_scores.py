"""Score each AI reader alone on the answer-key bills and write the reader scores the
Settings AI roles rank models by.

For each bill and model it replays that model's recorded answers (no model call) as
the only reader, then counts the model-field rules of the answer key found exactly
and the model-field rules written that the key does not hold (paragraphs the bill
prints only). The lead wrote it for step 6 of the extraction proof plan (2026-11-24).

Usage:
  uv run python -I tools/reader_scores.py RECORDINGS_DIR MODEL [MODEL ...] [--write]
RECORDINGS_DIR holds rec-sb1730 and rec-hb1389 (b2p compile --pieces --record).
"""

import datetime as dt
import json
import sys
import tempfile
from pathlib import Path
from typing import Any

from b2p.compiler import assemble, pieces
from b2p.compiler.answer import READER_SCORES
from b2p.compiler.provider import (
    NAVIGATOR_HOST,
    NAVIGATOR_SAMPLING,
    Target,
    fake_provider,
)
from b2p.fields import REGISTRY
from b2p.rules import read_yaml

ROOT = Path(__file__).resolve().parents[1]
NOTE = (
    "Reader alone, pieces prompt; answer keys: SB 1730 hand-checked rules file "
    "(team), HB 1389 independent gold file. Both bills were seen while the format "
    "was built, so this ranks models; it is not a held-out accuracy."
)
FIX = ROOT / "engine/tests/fixtures/compiler"
# Each answer-key bill: its fixture, the recordings folder name, and its key: the
# team's hand-checked rules file (SB 1730) or the independent gold file (HB 1389).
BILLS = {
    "SB 1730 (2025)": (
        FIX / "bills/sb1730-2025-er.html",
        "rec-sb1730",
        ROOT / "rules/livelocal-sb1730-2025.yaml",
    ),
    "HB 1389 (2026)": (
        FIX / "bills/hb1389-2026-er.pdf",
        "rec-hb1389",
        FIX / "gold/livelocal.gold.yaml",
    ),
}


def unit(clause: str) -> str:
    return clause.split(", ", 1)[1] if ", " in clause else clause


def related(a: str, b: str) -> bool:
    return a.startswith(b) or b.startswith(a)


def same(a: object, b: object) -> bool:
    if isinstance(a, bool) or isinstance(b, bool):
        return a == b
    if isinstance(a, int | float) and isinstance(b, int | float):
        return abs(a - b) <= 0.01 * max(abs(a), abs(b), 1e-9)
    return str(a).strip().lower() == str(b).strip().lower()


def key_rules(path: Path) -> list[dict[str, object]]:
    rules: Any = read_yaml(path)["rules"]
    if rules and "citation" in rules[0]:
        return [
            {
                "clause": r["citation"]["clause"],
                "field": r["field"],
                "value": None if r.get("op") == "reference" else r.get("value"),
                "table": r.get("reference") or r.get("lookup_table"),
            }
            for r in rules
        ]
    return [{**r, "table": r.get("lookup_table")} for r in rules]


def matches(d: dict[str, Any], k: dict[str, Any]) -> bool:
    clause = unit(str(d["citation"]["clause"]))
    if d["field"] != k["field"] or not related(clause, str(k["clause"])):
        return False
    if k["value"] is None:
        return bool(k["table"]) and d.get("reference") == k["table"]
    return same(d.get("value"), k["value"])


def score(bill: Path, rec: Path, key: Path, model: str) -> tuple[int, int, int]:
    """(model rules in the key, found exactly, written wrong) for one bill."""
    data = bill.read_bytes()
    lines = (
        pieces.pdf_marked_lines(data)
        if data.startswith(b"%PDF-")
        else pieces.html_marked_lines(data.decode())
    )
    printed = [unit(p.id) for p in pieces.build_pieces(lines, source="x").pieces]
    keyed = [
        k
        for k in key_rules(key)
        if any(related(u, str(k["clause"])) and "(" in u for u in printed)
    ]
    model_keys = [k for k in keyed if k["field"] in REGISTRY]
    target = Target(host=NAVIGATOR_HOST, model=model, sampling=NAVIGATOR_SAMPLING)
    with tempfile.TemporaryDirectory() as tmp:
        out = Path(tmp) / "draft.yaml"
        log = assemble.compile_bill(
            [bill],
            fake_provider(rec),
            provider="fake",
            model=model,
            target=target,
            rules_id="score",
            title="score",
            out=out,
            pieces=True,
            handlers=[],
            statute_cache=Path(tmp) / "cache",
        )
        if log.status != "ok":
            raise SystemExit(f"{bill.name} {model}: {log.error}")
        kept = [
            r
            for r in read_yaml(out)["rules"]  # type: ignore[attr-defined]
            if r["status"] != "rejected"
        ]
    exact = sum(1 for k in model_keys if any(matches(d, k) for d in kept))
    clauses = {str(k["clause"]) for k in keyed}
    wrong = sum(
        1
        for d in kept
        if d["field"] in REGISTRY
        and any(related(unit(d["citation"]["clause"]), c) for c in clauses)
        and not any(matches(d, k) for k in keyed)
    )
    return len(model_keys), exact, wrong


def main(argv: list[str]) -> None:
    write = "--write" in argv
    args = [a for a in argv if a != "--write"]
    folder, models = Path(args[0]), args[1:]
    rows = []
    for model in models:
        total = [0, 0, 0]
        for name, (bill, rec, key) in BILLS.items():
            n, e, w = score(bill, folder / rec, key, model)
            print(f"{model} {name}: {e} of {n} exact, {w} wrong")
            total = [total[0] + n, total[1] + e, total[2] + w]
        rows.append(
            {
                "host": NAVIGATOR_HOST,
                "model": model,
                "bills": list(BILLS),
                "model_rules": total[0],
                "exact": total[1],
                "wrong": total[2],
                "measured_on": dt.date.today().isoformat(),
                "note": NOTE,
            }
        )
    if write:
        old = (
            json.loads(READER_SCORES.read_text("utf-8"))
            if READER_SCORES.is_file()
            else []
        )
        keep = [r for r in old if r["model"] not in models]
        READER_SCORES.write_text(
            json.dumps(keep + rows, indent=2) + "\n", encoding="utf-8"
        )
        print(f"wrote {READER_SCORES}")


if __name__ == "__main__":
    main(sys.argv[1:])
