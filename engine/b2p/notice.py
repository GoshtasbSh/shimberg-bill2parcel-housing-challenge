"""This module renders the repo's NOTICE file from data.lock (06-DESIGN D-4.9, D-3.15).

NOTICE lists every source's current rows (latest per source and county), grouped per
source, with its licence class and its licence text quoted verbatim from the lock row;
nothing is hard-coded. Only permissive and attribution sources are redistributed; the
rest are marked not redistributed. Session V03 made it, with b2p data notice.
"""

from __future__ import annotations

from pathlib import Path

from b2p.datalock import DataLock, LockRow, current_rows

NOTICE = "NOTICE"
EMPTY_LINE = "No data sources are locked yet."
REDISTRIBUTED: frozenset[str] = frozenset({"permissive", "attribution"})
HEADER = """\
NOTICE

Bill2Parcel data sources.

This file is generated from data.lock by `b2p data notice`; do not edit it by hand.
Each source below lists its current data.lock rows (the latest per source and county).
Its licence text is quoted verbatim from the row. Only sources of licence class
permissive or attribution are redistributed (06-DESIGN D-4.9); every other source is
marked "not redistributed" and is fetched by each user from its own URL.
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
    for row in rows:
        groups = by_source.setdefault(row.source, {})
        groups.setdefault(_group_key(row), []).append(_county(row))
    for source in sorted(by_source):
        for key in sorted(by_source[source]):
            cls, text, url, edited, fetched = key
            shipped = "redistributed" if cls in REDISTRIBUTED else "not redistributed"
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
