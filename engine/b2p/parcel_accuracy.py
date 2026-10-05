"""This module measures how often the zoning-proxy class matches the verified class.

proxy_accuracy reads one county of the parcel joins that b2p.parcels writes and
counts matches overall, over parcels whose verified class is not other, and by
class pair. Session 03 made it; b2p data proxy-accuracy prints it.
"""

from pathlib import Path
from typing import Any

import pyarrow.parquet as pq  # type: ignore[import-untyped]

from b2p.parcels import JOINS


def _share(pairs: list[tuple[str, str]]) -> dict[str, Any]:
    """Compared, matched and share (None when nothing is compared) for class pairs."""
    matches = sum(v == p for v, p in pairs)
    share = matches / len(pairs) if pairs else None
    return {"compared": len(pairs), "matches": matches, "share": share}


def _two_family_note(pairs: list[tuple[str, str]]) -> str | None:
    """Why verified two_family parcels never match, or None when there are none."""
    n = sum(v == "two_family" for v, _ in pairs)
    if not n:
        return None
    return (
        f"{n:,} parcel{'' if n == 1 else 's'} verified two_family never match: the "
        "proxy never predicts two_family because the DOR use codes have no duplex "
        "code (2026 NAL/SDF/NAP Users Guide, Field 8; duplexes fall under 008 "
        "Multi-family - fewer than 10 units)"
    )


def proxy_accuracy(data: Path, co_no: int) -> dict[str, Any]:
    """Share of parcels with both classes where proxy equals verified, with counts.

    excluding_other repeats the share over parcels whose verified class is not other.
    """
    path = data / JOINS / f"co_no={co_no:02d}" / "part.parquet"
    if not path.is_file():
        raise ValueError(
            f"no parcel joins for county {co_no}; run b2p data build-store"
        )
    rows = pq.read_table(path, columns=["zoning_verified_class", "zoning_proxy_class"])
    pairs = [(v, p) for v, p in zip(*rows.to_pydict().values(), strict=True) if v and p]
    confusion: dict[str, dict[str, int]] = {}
    for v, p in pairs:
        confusion.setdefault(v, {})[p] = confusion.get(v, {}).get(p, 0) + 1
    kept = [(v, p) for v, p in pairs if v != "other"]
    return (
        {"co_no": co_no}
        | _share(pairs)
        | {"excluding_other": _share(kept), "two_family_note": _two_family_note(pairs)}
        | {"confusion": confusion}
    )
