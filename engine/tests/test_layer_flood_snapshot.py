# These tests check the snapshot date of the FEMA flood zone layer flood-nfhl: the
# latest of the county's FIRM panel dates and its effective LOMR dates, and the partial
# coverage it records. Session 03 made them; they were moved out of test_layer_flood.py
# to keep that file near 300 lines, and use its synthetic NFHL-like service.
import datetime as dt
from pathlib import Path
from typing import Any

import pytest
from b2p.manifests import load_layer
from b2p.registry import fetch_layer, scan
from test_layer_flood import (
    LOMRS,
    NULL_DATE_MS,
    PANELS,
    data,
    epoch_ms,
    feature,
    layers,
    run_fetch,
    server,
    state,
)

__all__ = ["data", "layers", "server", "state"]  # pytest fixtures used by name below


def test_snapshot_date_is_the_latest_firm_panel_effective_date_of_the_county(
    server: str, layers: Path, tmp_path: Path
) -> None:
    _, snap = run_fetch(layers, tmp_path, [11])
    assert snap.date == dt.date(2021, 9, 24)


def test_snapshot_date_is_a_later_effective_lomr_date_of_the_county(
    server: str, state: dict[str, Any], layers: Path, tmp_path: Path
) -> None:
    props = {"DFIRM_ID": "12001C", "EFF_DATE": epoch_ms(dt.date(2026, 4, 20))}
    state["layers"][LOMRS]["features"].append(
        feature(950, props | {"STATUS": "Effective"}, 0.6)
    )
    _, snap = run_fetch(layers, tmp_path, [11])
    assert snap.date == dt.date(2026, 4, 20)


def test_snapshot_date_ignores_superseded_lomrs_and_lomrs_of_other_counties(
    server: str, state: dict[str, Any], layers: Path, tmp_path: Path
) -> None:
    state["layers"][LOMRS]["ignore_where"] = True  # the server sends every county
    _, snap = run_fetch(layers, tmp_path, [11])
    assert snap.date == dt.date(2021, 9, 24)


def test_fetch_asks_the_lomr_layer_for_effective_lomrs_of_the_county(
    server: str, state: dict[str, Any], layers: Path, tmp_path: Path
) -> None:
    run_fetch(layers, tmp_path, [11])
    wheres = {q.get("where", "") for layer, q in state["requests"] if layer == LOMRS}
    assert any("12001C" in w and "STATUS='Effective'" in w for w in wheres)


def test_snapshot_date_skips_the_fema_null_date_9999_09_09(
    server: str, state: dict[str, Any], layers: Path, tmp_path: Path
) -> None:
    state["layers"][PANELS]["features"].append(
        feature(900, {"DFIRM_ID": "12001C", "EFF_DATE": NULL_DATE_MS}, 0.5)
    )
    _, snap = run_fetch(layers, tmp_path, [11])
    assert snap.date == dt.date(2021, 9, 24)


def test_fetch_raises_when_no_panel_of_the_county_has_an_effective_date(
    server: str, state: dict[str, Any], layers: Path, tmp_path: Path
) -> None:
    for f in state["layers"][PANELS]["features"]:
        f["properties"]["EFF_DATE"] = None
    with pytest.raises(ValueError, match="effective date"):
        run_fetch(layers, tmp_path, [11])


def test_fetch_layer_records_partial_coverage_for_alachua_only(
    server: str, layers: Path
) -> None:
    assert {s.id: s.status for s in scan(layers)}["flood-nfhl"] == "stale"
    fetch_layer("flood-nfhl", [11], layers)
    saved = load_layer(layers / "flood-nfhl" / "manifest.yaml")
    assert (saved.status, saved.coverage) == ("partial", "1 of 67 counties (11)")
    assert saved.snapshot is not None
    assert (saved.snapshot.date, saved.snapshot.rows) == (dt.date(2021, 9, 24), 12)
