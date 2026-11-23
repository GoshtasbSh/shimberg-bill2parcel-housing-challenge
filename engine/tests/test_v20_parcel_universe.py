"""D-2.1 (lead queue, 2026-11-23): the parcel universe is the FGIO polygons joined to
the NAL by parcel id per county; the two-way anti-join (polygons with no NAL row, NAL
rows with no polygon by DOR_UC) is counted, DOR_UC 093 (subsurface rights) and 098
(centrally assessed) rows are excluded from the parcels view and counted, and every
run writes the log as parcel_universe.json, listed with its sha in the manifest.
Session V20-complete made these tests; the store is the synthetic sample, planted.
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

import pyarrow as pa
import pytest
from b2p import parcels_view, store
from b2p.manifests import load_run_manifest
from b2p.runs import PARCEL_UNIVERSE_FILE, run_simulation
from synth_store import (
    NO_NAL,
    ORPHAN,
    build_sample,
    nal_columns,
    parcels,
    write_illustrative_assumptions,
    write_part,
)

CODED = "SYN-11003"  # a sample polygon whose NAL row is planted as 093
assert (11, CODED) not in NO_NAL


@pytest.fixture(scope="module")
def planted(tmp_path_factory: pytest.TempPathFactory) -> Path:
    """The sample, with county 11's NAL rows recoded: one polygon's row 093, the
    orphan 098, and one more orphan (no polygon) coded 000."""
    data = build_sample(tmp_path_factory.mktemp("universe") / "data")
    ids = [p for co, _, p in parcels() if co == 11 and (co, p) not in NO_NAL]
    ids += [ORPHAN[1], "ORPHAN-000"]
    cols = nal_columns(11, ids)
    codes = ["001"] * len(ids)
    codes[ids.index(CODED)] = "093"
    codes[ids.index(ORPHAN[1])] = "098"
    codes[ids.index("ORPHAN-000")] = "000"
    cols["dor_uc"] = pa.array(codes, pa.string())
    write_part(data, "nal-dor", 11, cols)
    store.build_store(data)
    return data


def test_the_log_counts_both_sides_of_the_anti_join_and_the_excluded_codes(
    planted: Path,
) -> None:
    log = parcels_view.universe_log(planted, [11])
    assert log["excluded_use_codes"] == ["093", "098"]
    (c,) = log["counties"]
    n_poly = sum(1 for co, _, _ in parcels() if co == 11)
    assert c["co_no"] == 11 and c["polygons"] == n_poly
    assert c["nal_parcels"] == n_poly - 1 + 2  # one polygon has no NAL row; 2 orphans
    assert c["polygons_without_nal"] == 1  # SYN-11005
    # the 098 orphan is excluded, not an anti-join row; the 000 orphan is one
    assert c["nal_without_polygon"] == {"total": 1, "by_dor_uc": {"000": 1}}
    assert c["excluded"] == {"093": 1, "098": 1}
    assert c["joined"] == n_poly - 1 - 1  # less the no-NAL polygon and the 093 one


def test_a_093_parcel_is_not_in_the_parcels_view(planted: Path) -> None:
    con = store.connect(planted)
    try:
        ids = {r[0] for r in con.sql("SELECT parcel_id FROM parcels").fetchall()}
    finally:
        con.close()
    assert CODED not in ids
    assert "SYN-11004" in ids  # its neighbour, coded 001, stays


def test_every_run_writes_the_log_hashed_in_its_manifest(
    planted: Path, tmp_path: Path
) -> None:
    a = write_illustrative_assumptions(planted / "illustrative.yaml")
    run = run_simulation(
        [11],
        ["adu-benchmark"],
        tmp_path / "runs",
        draws=4,
        seed=3,
        metric="permits_authorized",
        data=planted,
        assumptions=a,
    )
    body = (run / PARCEL_UNIVERSE_FILE).read_bytes()
    m = load_run_manifest(run / "manifest.json")
    assert m.outputs[PARCEL_UNIVERSE_FILE] == hashlib.sha256(body).hexdigest()
    assert json.loads(body) == parcels_view.universe_log(planted, [11])
