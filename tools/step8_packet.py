"""Write the labeling packet for step 8 of the extraction proof plan (answer keys on
unseen bills): the question list with every model field and condition field, and each
bill cut into its numbered pieces (the text as it reads after the bill). The packet
holds no AI output, so a labeler who reads only the packet labels blind.

The lead wrote it on 2026-11-24 for step 8.

Usage: uv run python -I tools/step8_packet.py OUT_DIR BILL [BILL ...]
"""

import sys
from pathlib import Path

from b2p.compiler import pieces, questions
from b2p.fields import NOT_READ, REGISTRY


def question_text() -> str:
    book = questions.load()
    out = [
        "# Questions (step 8 labeling)",
        "",
        "Label every rule in the bill that answers one of these questions. Use the",
        "field names below when one fits; a condition field is a side condition the",
        "model does not read. A rule no field fits gets your own snake_case name.",
        "",
    ]
    for q in book.questions:
        out += [f"## {q.id}: {q.dimension}", "", q.ask, ""]
        for f in q.fields:
            spec = REGISTRY[f]
            note = " (not read by the model)" if f in NOT_READ else ""
            out.append(
                f"- field `{f}` ({spec.value_type}, unit {spec.unit}){note}: "
                f"{spec.description} Ops: {', '.join(q.ops)}."
            )
        for c in q.conditions:
            out.append(
                f"- condition `{c.name}` ({c.value_type}, unit {c.unit}): {c.meaning}"
            )
        out.append("")
    if book.catch_all:
        out += ["## any other rule", "", book.catch_all.ask, ""]
    return "\n".join(out)


def bill_text(path: Path) -> str:
    data = path.read_bytes()
    lines = (
        pieces.pdf_marked_lines(data)
        if data.startswith(b"%PDF-")
        else pieces.html_marked_lines(data.decode())
    )
    cut = pieces.build_pieces(lines, source=path.name).pieces
    out = [f"# {path.stem}: {len(cut)} pieces", ""]
    for p in cut:
        clause = p.id.split(", ", 1)[1] if ", " in p.id else p.id
        out += [
            f"## {clause}",
            f"(piece id: {p.id}; bill lines {p.line_start} to {p.line_end})",
            "",
        ]
        if p.parent_context:
            out += [f"Lead-in: {p.parent_context}", ""]
        out += [p.after or p.text, ""]
    return "\n".join(out)


def main(out_dir: str, *bills: str) -> None:
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    (out / "questions.md").write_text(question_text(), "utf-8")
    for b in bills:
        path = Path(b)
        (out / f"{path.stem}.md").write_text(bill_text(path), "utf-8")
        print(f"wrote {out / (path.stem + '.md')}")


if __name__ == "__main__":
    main(*sys.argv[1:])
