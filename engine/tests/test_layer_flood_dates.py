# This test checks that the flood-nfhl fetch asks the zone layer for geometry and the
# FIRM panel and LOMR layers, read only for their dates, for none. Session 03 made it
# in the performance pass; it uses test_layer_flood.py's synthetic NFHL-like service.
from pathlib import Path
from typing import Any

from test_layer_flood import (
    LOMRS,
    PANELS,
    ZONES,
    data,
    layers,
    run_fetch,
    server,
    state,
)

__all__ = ["data", "layers", "server", "state"]  # pytest fixtures used by name below


def test_the_flood_fetch_asks_zones_with_geometry_and_dates_without(
    server: str, layers: Path, tmp_path: Path, state: dict[str, Any]
) -> None:
    run_fetch(layers, tmp_path, [11])
    asked: dict[str, set[str]] = {}
    for layer, query in state["requests"]:
        if "resultOffset" in query:
            asked.setdefault(layer, set()).add(query["returnGeometry"])
    assert asked == {ZONES: {"true"}, PANELS: {"false"}, LOMRS: {"false"}}
