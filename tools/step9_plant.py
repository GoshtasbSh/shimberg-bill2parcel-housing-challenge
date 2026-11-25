"""Step 9 of the extraction proof plan, part 2: plant made-up but realistic rules in a
copy of a bill and write the answer key for them.

Each plant is a sentence added, as underlined new text, at the end of one printed line
of the bill's HTML, so it lands in the piece that owns that line and no line number
moves. The copy carries the engine's planted marker: the compiler refuses it unless the
rules id starts with "planted-", so planted rules never enter a real run. The key holds
one rule per plant (the clause of the piece that owns the line, the expected field, op,
value and table, and the plant sentence as its quote), scored with
tools/extraction_score.py like any answer key. The lead wrote it on 2026-11-24.

Usage: uv run python -I tools/step9_plant.py BILL.html PLANTS.yaml OUT.html KEY.yaml
       uv run python -I tools/step9_plant.py score DRAFT.yaml KEY.yaml
PLANTS.yaml: a "plants" list of {line, text, expect: {field, op, value, unit, table}};
a trap's expect is {forbid: field}, the model field the plant must not produce.
"""

import html as html_lib
import re
import sys
from pathlib import Path
from typing import Any

import yaml
from b2p.compiler import pieces
from b2p.compiler.assemble import PLANTED_MARKER
from b2p.rules import read_yaml

sys.path.insert(0, str(Path(__file__).parent))
from extraction_score import (  # type: ignore[import-not-found]  # noqa: E402
    model_match,
    overlap,
    related,
)

MARKER = PLANTED_MARKER.decode()


def _unit(piece_id: str) -> str:
    return piece_id.split(", ", 1)[1] if ", " in piece_id else piece_id


def plant(text: str, plants: list[dict[str, Any]]) -> tuple[str, list[dict[str, Any]]]:
    """The bill with each plant added at the end of its line, and the key."""
    out = text
    for p in plants:
        line = int(p["line"])
        pattern = re.compile(rf"^(\s*{line}\s{{2}}.*?)(\s*)$", re.MULTILINE)
        found = pattern.search(out)
        if found is None:
            raise ValueError(f"line {line} is not a printed line of the bill")
        added = f' <u class="Insert">{html_lib.escape(str(p["text"]))}</u>'
        out = out[: found.end(1)] + added + out[found.end(1) :]
    out = MARKER + "\n" + out
    ledger = pieces.build_pieces(pieces.html_marked_lines(out), source="html")
    key: list[dict[str, Any]] = []
    for p in plants:
        line = int(p["line"])
        owner = next(q for q in ledger.pieces if q.line_start <= line <= q.line_end)
        expect = p.get("expect") or {}
        key.append(
            {
                "clause": _unit(owner.id),
                "kind": expect.get("kind", "parameter"),
                "field": expect.get("field"),
                "op": expect.get("op", "set"),
                "value": expect.get("value"),
                "unit": expect.get("unit", "none"),
                "lookup_table": expect.get("table"),
                "evidence_quote": str(p["text"]).strip().rstrip("."),
                **({"forbid": expect["forbid"]} if expect.get("forbid") else {}),
            }
        )
    return out, key


def score_plants(
    ai: list[dict[str, Any]], key: list[dict[str, Any]]
) -> list[dict[str, Any]]:
    """Per plant: "found" when a kept AI rule in its paragraph has the expected field
    and value (or table), else "missed"; a trap (a "forbid" field) is "trap held"
    when no kept rule writes that field from the plant's words, else "trap failed"."""
    kept = [d for d in ai if d.get("status") != "rejected"]
    out: list[dict[str, Any]] = []
    for k in key:
        near = [
            d
            for d in kept
            if related(_unit(str(d["citation"]["clause"])), str(k["clause"]))
        ]
        if k.get("forbid"):
            bad = any(
                d["field"] == k["forbid"]
                and overlap(str(k["evidence_quote"]), str(d.get("evidence_quote", "")))
                for d in near
            )
            result = "trap failed" if bad else "trap held"
        else:
            want = {**k, "table": k.get("lookup_table")}
            result = "found" if any(model_match(d, want) for d in near) else "missed"
        out.append({**k, "result": result})
    return out


def main(bill: str, plants: str, out_html: str, out_key: str) -> None:
    listed: list[dict[str, Any]] = read_yaml(Path(plants))["plants"]  # type: ignore[assignment]
    text, key = plant(Path(bill).read_text("utf-8"), listed)
    Path(out_html).write_text(text, "utf-8")
    Path(out_key).write_text(
        "# planted rules key (step 9)\n"
        + yaml.safe_dump({"rules": key}, sort_keys=False, allow_unicode=True),
        "utf-8",
    )
    print(f"planted {len(key)} rules in {out_html}; key {out_key}")


def report(draft: str, key: str) -> None:
    """Print each plant's result and the counts."""
    ai: list[dict[str, Any]] = read_yaml(Path(draft))["rules"]  # type: ignore[assignment]
    keyed: list[dict[str, Any]] = read_yaml(Path(key))["rules"]  # type: ignore[assignment]
    got = score_plants(ai, keyed)
    for r in got:
        what = r.get("forbid") or f"{r['field']} = {r['value']}"
        print(f"{r['result']}: {r['clause']} {what} | {r['evidence_quote'][:90]}")
    found = sum(r["result"] == "found" for r in got)
    real = sum(not r.get("forbid") for r in got)
    held = sum(r["result"] == "trap held" for r in got)
    print(f"plants found {found} of {real}; traps held {held} of {len(got) - real}")


if __name__ == "__main__":
    if sys.argv[1] == "score":
        report(*sys.argv[2:4])
    else:
        main(*sys.argv[1:5])
