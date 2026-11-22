# These tests check the OBJECTID keyset pager b2p.arcgis_pbf against a synthetic layer
# on 127.0.0.1: pbf and quantized JSON give byte-equal Parquet, pages never use
# resultOffset, rate limits and hostile answers are handled, and a killed fetch resumes
# from its checkpoint. Session V11b made them (06-DESIGN D-2.2); all data is synthetic.
import copy
import datetime as dt
import os
import signal
import subprocess
import sys
import time
from pathlib import Path
from typing import Any

import numpy as np
import pyarrow as pa
import pyarrow.parquet as pq
import pytest
import shapely
import synth_arcgis_pbf
from b2p import arcgis_pbf
from b2p.arcgis_pbf import FetchFailed, PageCaps, fetch_to_parquet
from synth_arcgis_pbf import (
    LAST_EDIT_MS,
    box,
    layer_info,
    page_requests,
    syn_layer,
    syn_parcels,
)

FIELDS = {"CO_NO": pa.int16(), "PARCEL_ID": pa.string()}
FAST = PageCaps(seconds=5.0, retries=5, backoff_s=0.0)
REPO = Path(__file__).resolve().parents[2]


def run(
    state: dict[str, Any], tmp: Path, name: str, **kw: Any
) -> tuple[Path, arcgis_pbf.Fetched]:
    out = tmp / name / "part.parquet"
    out.parent.mkdir(parents=True, exist_ok=True)
    args: dict[str, Any] = {
        "checkpoint": tmp / "ckpt",
        "allow_local_http": True,
        "caps": FAST,
    } | kw
    got = fetch_to_parquet(state["url"], "CO_NO=11", FIELDS, out, **args)
    return out, got


def test_pbf_and_quantized_json_give_byte_equal_parquet(tmp_path: Path) -> None:
    rows = syn_parcels(50)
    with syn_layer(rows) as state:
        a, got = run(state, tmp_path, "pbf", fmt="pbf")
        b, _ = run(state, tmp_path, "json", fmt="json", streams=3)
        c, _ = run(state, tmp_path, "pbf4", fmt="pbf", streams=4)
    assert a.read_bytes() == b.read_bytes() == c.read_bytes()
    table = pq.read_table(a)
    assert table.column_names == ["objectid", "co_no", "parcel_id", "geometry"]
    assert table["objectid"].to_pylist() == [r["OBJECTID"] for r in rows]
    assert table["co_no"].type == pa.int16()
    assert set(table["co_no"].to_pylist()) == {11}
    assert got.rows == 50 and got.count == 50
    assert got.last_edit_date == dt.date(2026, 10, 22)
    meta = pq.read_metadata(a)
    assert meta.num_row_groups == 8  # ceil(50 / 7): one row group per page
    assert b'"MultiPolygon"' in meta.metadata[b"geo"]
    assert b'"code": 6439' in meta.metadata[b"geo"]


def test_shapes_keep_rings_holes_and_parts(tmp_path: Path) -> None:
    rows = syn_parcels(50)
    with syn_layer(rows) as state:
        out, _ = run(state, tmp_path, "pbf")
    shapes = shapely.from_wkb(pq.read_table(out)["geometry"].to_pylist())
    for row, shape in zip(rows, shapes, strict=True):
        if row["rings"] is None:
            assert shape is None
            continue
        assert shape.geom_type == "MultiPolygon"
        want = shapely.MultiPolygon()
        outer = [r for r in row["rings"] if shapely.LinearRing(r).is_ccw is False]
        holes = [r for r in row["rings"] if shapely.LinearRing(r).is_ccw]
        polys = [shapely.Polygon(o, [h for h in holes if shapely.Polygon(o).covers(
            shapely.Point(h[0]))]) for o in outer]  # fmt: skip
        want = shapely.MultiPolygon(polys)
        assert len(shape.geoms) == len(want.geoms)
        assert [len(p.interiors) for p in shape.geoms] == [
            len(p.interiors) for p in want.geoms
        ]
        assert shape.area == pytest.approx(want.area, abs=0.01)


def test_pages_page_by_objectid_and_never_by_offset(tmp_path: Path) -> None:
    with syn_layer(syn_parcels(30)) as state:
        run(state, tmp_path, "pbf")
    pages = page_requests(state)
    assert len(pages) == 5
    for q in pages:
        assert "resultOffset" not in q
        assert q["orderByFields"] == "OBJECTID ASC"
        assert " AND OBJECTID > " in q["where"]
        assert q["outFields"] == "OBJECTID,CO_NO,PARCEL_ID"  # the allowlist only
        assert q["f"] == "pbf"
        assert q["outSR"] == "6439"


def test_pbf_matches_unquantized_json_within_half_the_grid(tmp_path: Path) -> None:
    with syn_layer(syn_parcels(40)) as state:
        q, _ = run(state, tmp_path, "pbf")
        r, _ = run(state, tmp_path, "raw", fmt="json", quantized=False)
    diff = arcgis_pbf.max_coordinate_difference(q, r)
    assert 0 < diff <= 0.00005 + 1e-9  # metres: half the 0.0001 m grid


def test_a_429_with_retry_after_holds_every_stream(tmp_path: Path) -> None:
    rows = syn_parcels(60)
    first_hi = rows[6]["OBJECTID"]
    with syn_layer(rows, fail={first_hi: ["429"]}, retry_after="1") as state:
        out, got = run(state, tmp_path, "pbf", streams=4)
    assert got.stats.rate_limited == 1
    assert pq.read_metadata(out).num_rows == 60
    times = [t for t, q in state["log"] if "resultRecordCount" in q]
    hit = next(
        t for t, q in state["log"] if q.get("where", "").endswith(f"<= {first_hi}")
    )
    later = sorted(t for t in times if t > hit + 0.05)
    assert later and later[0] - hit >= 0.9  # no stream sent a page during the hold


@pytest.mark.parametrize("answer", ["503", "err429", "truncate", "short", "slow"])
def test_a_transient_bad_page_is_retried(tmp_path: Path, answer: str) -> None:
    rows = syn_parcels(20)
    hi = rows[13]["OBJECTID"]
    caps = PageCaps(seconds=0.5, retries=5, backoff_s=0.0)
    with syn_layer(rows, fail={hi: [answer, answer]}, retry_after="0") as state:
        out, got = run(state, tmp_path, "pbf", caps=caps)
    assert pq.read_table(out)["objectid"].to_pylist() == [r["OBJECTID"] for r in rows]
    assert got.stats.retried == 2


@pytest.mark.parametrize("answer", ["truncate", "slow", "503"])
def test_a_page_failing_past_its_retries_fails_the_fetch(
    tmp_path: Path, answer: str
) -> None:
    rows = syn_parcels(20)
    hi = rows[13]["OBJECTID"]
    caps = PageCaps(seconds=0.5, retries=2, backoff_s=0.0)
    with (
        syn_layer(rows, fail={hi: [answer] * 9}, retry_after="0") as state,
        pytest.raises(FetchFailed, match="after 3 attempts"),
    ):
        run(state, tmp_path, "pbf", caps=caps)
    assert not (tmp_path / "pbf" / "part.parquet").exists()
    assert (
        len([q for q in page_requests(state) if q["where"].endswith(f"<= {hi}")]) == 3
    )


@pytest.mark.parametrize(
    ("answer", "words"),
    [
        ("err400", "ArcGIS error 400"),
        ("extra", "did not ask for"),
        ("repeat", "repeated or out of order"),
        ("drop", "not the planned"),
        ("big", "byte"),
    ],
)
def test_a_hostile_page_is_refused_without_retry(
    tmp_path: Path, answer: str, words: str
) -> None:
    rows = syn_parcels(20)
    hi = rows[6]["OBJECTID"]
    caps = PageCaps(seconds=5.0, retries=5, backoff_s=0.0, max_bytes=100_000)
    with (
        syn_layer(rows, fail={hi: [answer] * 9}) as state,
        pytest.raises(FetchFailed, match=words),
    ):
        run(state, tmp_path, "pbf", caps=caps)
    assert (
        len([q for q in page_requests(state) if q["where"].endswith(f"<= {hi}")]) == 1
    )


def test_ids_that_disagree_with_the_count_are_refused(tmp_path: Path) -> None:
    with (
        syn_layer(syn_parcels(20), count=21) as state,
        pytest.raises(FetchFailed, match="21"),
    ):
        run(state, tmp_path, "pbf")
    with (
        syn_layer(syn_parcels(20), ids=[1, 2, 2]) as state,
        pytest.raises(FetchFailed, match="repeat"),
    ):
        run(state, tmp_path, "pbf")


def test_free_disk_is_checked_before_any_page(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    class Usage:
        free = 1000

    monkeypatch.setattr(arcgis_pbf.shutil, "disk_usage", lambda p: Usage())
    with syn_layer(syn_parcels(20)) as state, pytest.raises(FetchFailed, match="free"):
        run(state, tmp_path, "pbf")
    assert page_requests(state) == []


CHILD = """
import sys
from pathlib import Path
import pyarrow as pa
from b2p.arcgis_pbf import PageCaps, fetch_to_parquet
url, out, ckpt = sys.argv[1], Path(sys.argv[2]), Path(sys.argv[3])
fetch_to_parquet(url, "CO_NO=11", {"CO_NO": pa.int16(), "PARCEL_ID": pa.string()},
    out, checkpoint=ckpt, allow_local_http=True, streams=2,
    caps=PageCaps(seconds=5.0, retries=5, backoff_s=0.0))
"""


def spooled(ckpt: Path) -> list[Path]:
    return sorted(ckpt.rglob("*.arrow"))


def test_a_killed_fetch_resumes_to_the_same_file(tmp_path: Path) -> None:
    rows = syn_parcels(70)  # 10 pages of 7
    with syn_layer(rows) as state:
        clean, _ = run(state, tmp_path, "clean", checkpoint=tmp_path / "ck0")
        state["delay"] = 0.15
        out, ckpt = tmp_path / "killed" / "part.parquet", tmp_path / "ck1"
        out.parent.mkdir()
        child = subprocess.Popen(  # noqa: S603 (our own interpreter and code)
            [sys.executable, "-c", CHILD, state["url"], str(out), str(ckpt)],
            cwd=REPO,
            env=os.environ | {"PYTHONPATH": str(REPO / "engine")},
        )
        end = time.monotonic() + 30
        while len(spooled(ckpt)) < 3 and time.monotonic() < end:
            time.sleep(0.01)
        child.send_signal(signal.SIGKILL)
        child.wait()
        kept = spooled(ckpt)
        assert 3 <= len(kept) < 10 and not out.exists()
        state["delay"] = 0
        before = len(page_requests(state))
        _, got = run(state, tmp_path, "killed", checkpoint=ckpt)
        again = page_requests(state)[before:]
    assert out.read_bytes() == clean.read_bytes()
    assert got.stats.resumed_pages == len(kept)
    assert len(again) == 10 - len(kept)  # spooled pages are not asked for again
    ids = pq.read_table(out)["objectid"].to_numpy()
    assert np.array_equal(ids, np.unique(ids)) and len(ids) == 70
    assert spooled(ckpt) == []  # the checkpoint goes once the file is written


def test_a_corrupt_checkpoint_page_is_never_used(tmp_path: Path) -> None:
    rows = syn_parcels(21)  # 3 pages
    with syn_layer(rows) as state:
        clean, _ = run(state, tmp_path, "clean", checkpoint=tmp_path / "ck0")
        state["fail"] = {rows[20]["OBJECTID"]: ["err400"]}
        with pytest.raises(FetchFailed):
            run(state, tmp_path, "x", checkpoint=tmp_path / "ck1")
        pages = spooled(tmp_path / "ck1")
        assert len(pages) == 2
        planted = pages[0]
        planted.write_bytes(planted.read_bytes()[:-8] + b"\0" * 8)  # sha mismatch
        # the page behind the planted file now fails: no cached copy stands in
        first_hi = rows[6]["OBJECTID"]
        state["fail"] = {first_hi: ["err400"]}
        with pytest.raises(FetchFailed, match="ArcGIS error 400"):
            run(state, tmp_path, "x", checkpoint=tmp_path / "ck1")
        assert not (tmp_path / "x" / "part.parquet").exists()
        out, got = run(state, tmp_path, "x", checkpoint=tmp_path / "ck1")
    assert out.read_bytes() == clean.read_bytes()
    assert got.stats.resumed_pages == 1  # the other good page only


def test_a_changed_layer_restarts_the_checkpoint(tmp_path: Path) -> None:
    rows = syn_parcels(21)
    with syn_layer(rows) as state:
        state["fail"] = {rows[20]["OBJECTID"]: ["err400"]}
        with pytest.raises(FetchFailed):
            run(state, tmp_path, "x")
        state["rows"] = rows[:-1]
        out, got = run(state, tmp_path, "x")
    assert got.stats.resumed_pages == 0
    assert pq.read_metadata(out).num_rows == 20


def edit(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Return rows with parcel 0 given a new shape and PARCEL_ID, ids unchanged."""
    edited = copy.deepcopy(rows)
    edited[0]["rings"] = [box(1.0e6, 7.0e5, 50, 50)]
    edited[0]["PARCEL_ID"] = "EDITED"
    return edited


def test_an_edited_layer_never_resumes_stale_pages(tmp_path: Path) -> None:
    rows = syn_parcels(21)  # 3 pages
    with syn_layer(rows) as state:
        state["fail"] = {rows[20]["OBJECTID"]: ["err400"]}
        with pytest.raises(FetchFailed):
            run(state, tmp_path, "x")
        assert len(spooled(tmp_path / "ckpt")) == 2
        state["rows"] = edit(rows)  # same ids, new lastEditDate
        state["info"] = layer_info(editingInfo={"lastEditDate": LAST_EDIT_MS + 1})
        out, got = run(state, tmp_path, "x")
        fresh, _ = run(state, tmp_path, "fresh", checkpoint=tmp_path / "ck2")
    assert got.stats.resumed_pages == 0
    assert pq.read_table(out)["parcel_id"][0].as_py() == "EDITED"
    assert out.read_bytes() == fresh.read_bytes()


def test_an_edit_during_the_fetch_drops_the_checkpoint(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    rows = syn_parcels(21)
    page = synth_arcgis_pbf.SynLayer._page
    last = f"<= {rows[20]['OBJECTID']}"

    def edited_after_last_page(self: Any, state: Any, r: Any, q: Any) -> None:
        page(self, state, r, q)
        if q["where"].endswith(last) and not state.get("edited"):
            state["edited"] = True
            state["rows"] = edit(rows)
            state["info"] = layer_info(editingInfo={"lastEditDate": LAST_EDIT_MS + 1})

    monkeypatch.setattr(synth_arcgis_pbf.SynLayer, "_page", edited_after_last_page)
    with syn_layer(rows) as state:
        with pytest.raises(FetchFailed, match="edited during the fetch"):
            run(state, tmp_path, "x")
        assert spooled(tmp_path / "ckpt") == []
        assert not (tmp_path / "x" / "part.parquet").exists()
        out, got = run(state, tmp_path, "x")
        fresh, _ = run(state, tmp_path, "fresh", checkpoint=tmp_path / "ck2")
    assert got.stats.resumed_pages == 0
    assert out.read_bytes() == fresh.read_bytes()


def test_a_layer_without_an_edit_date_never_resumes(tmp_path: Path) -> None:
    """With no lastEditDate an edit cannot be seen, so no page outlives its run."""
    rows = syn_parcels(21)
    with syn_layer(rows) as state:
        state["info"] = layer_info(editingInfo=None)
        state["fail"] = {rows[20]["OBJECTID"]: ["err400"]}
        with pytest.raises(FetchFailed):
            run(state, tmp_path, "x")
        state["rows"] = edit(rows)
        before = len(page_requests(state))
        out, got = run(state, tmp_path, "x")
        asked = len(page_requests(state)) - before
    assert got.stats.resumed_pages == 0 and asked == 3
    assert got.last_edit_date is None
    assert pq.read_table(out)["parcel_id"][0].as_py() == "EDITED"


def test_a_hole_on_an_edge_shared_by_two_outers_goes_to_the_one_holding_it(
    tmp_path: Path,
) -> None:
    def cw(pts: list[tuple[float, float]]) -> list[tuple[float, float]]:
        return pts if not shapely.LinearRing(pts).is_ccw else pts[::-1]

    def ccw(pts: list[tuple[float, float]]) -> list[tuple[float, float]]:
        return pts[::-1] if not shapely.LinearRing(pts).is_ccw else pts

    x, y = 560_000.0, 640_000.0
    rings = [  # small triangle and big box touch on x + 10; the hole starts there
        cw([(x, y + 2), (x, y + 10), (x + 10, y + 6), (x, y + 2)]),
        cw(box(x + 10, y, 30, 30)),
        ccw([(x + 10, y + 6), (x + 15, y + 9), (x + 15, y + 3), (x + 10, y + 6)]),
    ]
    rows = [{"OBJECTID": 1, "CO_NO": 11.0, "PARCEL_ID": "a", "OWN_NAME": "x",
             "rings": rings}]  # fmt: skip
    with syn_layer(rows) as state:
        a, _ = run(state, tmp_path, "pbf", fmt="pbf")
        b, _ = run(state, tmp_path, "json", fmt="json")
    assert a.read_bytes() == b.read_bytes()
    shape = shapely.from_wkb(pq.read_table(a)["geometry"][0].as_py())
    assert [len(p.interiors) for p in shape.geoms] == [0, 1]
    assert shape.is_valid
