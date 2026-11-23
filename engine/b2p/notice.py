"""This module renders the repo's NOTICE file from data.lock (06-DESIGN D-4.9, D-3.15).

NOTICE lists every source's current rows (latest per source and county), grouped per
source, with its licence class and its licence text quoted verbatim from the lock row;
nothing is hard-coded. A source is labelled redistributed only when make release ships
it as an asset (b2p.release.withheld returns None); every other source is labelled not
redistributed with the release's reason. Session V03 made it, with b2p data notice;
V34 tied the label to the release decision (gate 2.4, 2026-11-22).
"""

from __future__ import annotations

from pathlib import Path

from b2p.datalock import DataLock, LockRow, current_rows

NOTICE = "NOTICE"
EMPTY_LINE = "No data sources are locked yet."
HEADER = """\
NOTICE

Bill2Parcel data sources.

This file is generated from data.lock by `b2p data notice`; do not edit it by hand.
Each source below lists its current data.lock rows (the latest per source and county).
Its licence text is quoted verbatim from the row. A source is redistributed only when
the release ships it as an asset: licence class permissive or attribution, a layer in
the reviewed release allowlist, and not held for counsel (06-DESIGN D-4.9). Every other
source is marked "not redistributed" with the reason and is fetched by each user from
its own URL.
"""


def notice_path(lock: Path) -> Path:
    """Return the NOTICE file that belongs to a data.lock (the file beside it)."""
    return lock.with_name(NOTICE)


def _quote(text: str) -> list[str]:
    return [">" if line == "" else f"> {line}" for line in text.split("\n")]


def _group_key(row: LockRow) -> tuple[str, str, str, str, str]:
    return (
        row.licence_class,
        row.licence_text,
        str(row.url),
        str(row.last_edit_date),
        row.fetched_at.date().isoformat(),
    )


def _county(row: LockRow) -> str:
    return row.county_fips or "statewide"


# The release's withheld reasons (b2p.release.withheld short words) as NOTICE prints
# them; a licence class that does not ship needs no reason beyond the class itself.
WHY: dict[str, str] = {
    "counsel": "held until counsel answers",
    "lock-only": "lock-only row, no layer",
    "not-allowlisted": "not in the reviewed release allowlist",
}


def shipped_label(row: LockRow) -> str:
    """Return the words after the licence class (redistributed: release assets only)."""
    from b2p.release import withheld  # release imports this module

    held = withheld(row)
    if held is None:
        return "redistributed: a release asset"
    why = WHY.get(held.short)
    return f"not redistributed: {why}" if why else "not redistributed"


def source_files(layers: Path | None = None) -> dict[str, list[str]]:
    """Each layer's source_files from its manifest (V20-vac), by layer id; a layer
    without them, or a manifest that does not load, is left out."""
    from b2p.manifests import load_layer
    from b2p.registry import layers_dir

    root = layers_dir() if layers is None else layers
    out: dict[str, list[str]] = {}
    for path in sorted(root.glob("*/manifest.yaml")):
        try:
            manifest = load_layer(path)
        except (OSError, ValueError):
            continue
        if manifest.source_files:
            out[manifest.id] = [str(u) for u in manifest.source_files]
    return out


def render_notice(lock: DataLock, layers: Path | None = None) -> bytes:
    """Return NOTICE's bytes for lock: deterministic, UTF-8, one final newline.
    layers is the layer folder whose manifests' source_files are listed under a
    source's URL (None: the repo's layers folder)."""
    lines = HEADER.split("\n")[:-1]
    files = source_files(layers)
    rows = list(current_rows(lock).values())
    if not rows:
        return ("\n".join([*lines, "", EMPTY_LINE]) + "\n").encode("utf-8")
    by_source: dict[str, dict[tuple[str, str, str, str, str], list[str]]] = {}
    by_row: dict[tuple[str, tuple[str, str, str, str, str]], LockRow] = {}
    for row in rows:
        groups = by_source.setdefault(row.source, {})
        key = _group_key(row)
        groups.setdefault(key, []).append(_county(row))
        by_row.setdefault((row.source, key), row)  # withheld reads source and class
    for source in sorted(by_source):
        for key in sorted(by_source[source]):
            cls, text, url, edited, fetched = key
            shipped = shipped_label(by_row[source, key])
            lines += [
                "",
                f"Source: {source}",
                f"Licence class: {cls} ({shipped})",
                f"URL: {url}",
                *(
                    ["Files:", *(f"- {u}" for u in files[source])]
                    if source in files
                    else []
                ),
                f"Last edit date: {edited}",
                f"Fetched: {fetched}",
                f"Counties: {', '.join(sorted(by_source[source][key]))}",
                "Licence text:",
                *_quote(text),
            ]
    return ("\n".join(lines) + "\n").encode("utf-8")
