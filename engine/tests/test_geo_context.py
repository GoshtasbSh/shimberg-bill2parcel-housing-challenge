"""These tests check the out-of-state context build (`b2p geo context`, b2p.geo): it
keeps only the pack's context states, fits them with the county display transform,
clips them to the map viewBox, leaves no gap or overlap at the Florida border and
writes one data.lock row. Session F3 made them (run 9); unit tests use synthetic
polygons and a loopback server, never the network. Session FU1 added the same-bytes
rerun test and moved YAML loading to rules.read_yaml.
"""

import datetime as dt
import hashlib
import io
import json
import re
import types
import zipfile
from pathlib import Path
from typing import Any

import pyarrow as pa
import pyogrio
import pytest
import shapely
from b2p import geo
from b2p.datalock import read_lock
from b2p.rules import read_yaml
from synth import local_server

REPO = Path(__file__).resolve().parents[2]
PACK = REPO / "states" / "fl.yaml"
TOPO = REPO / "app" / "src" / "map" / "geo" / "fl.topo.json"
CONTEXT_TS = REPO / "app" / "src" / "map" / "flContextData.ts"
NAD83 = "EPSG:4269"
STATE_FILE = "cb_2025_us_state_500k"


def _zip(rows: list[dict[str, str]], polys: list[Any]) -> bytes:
    """A zipped synthetic state shapefile in NAD83 degrees, one polygon per row."""
    import tempfile

    with tempfile.TemporaryDirectory() as tmp:
        folder = Path(tmp)
        columns = {k: [r[k] for r in rows] for k in rows[0]}
        wkb = pa.array(shapely.to_wkb(polys), pa.binary())
        pyogrio.write_arrow(
            pa.table({**columns, "geometry": wkb}),
            folder / f"{STATE_FILE}.shp",
            geometry_name="geometry",
            geometry_type="Polygon",
            crs=NAD83,
            driver="ESRI Shapefile",
        )
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
            for p in sorted(folder.glob(f"{STATE_FILE}.*")):
                zf.write(p, p.name)
        return buf.getvalue()


def _routes() -> dict[str, bytes]:
    # Boxes that reach south over the real Florida panhandle (about 31.0 N), so the
    # build must cut them at the Florida county outline; South Carolina is dropped.
    rows = [
        {"STATEFP": "13", "NAME": "Georgia"},
        {"STATEFP": "01", "NAME": "Alabama"},
        {"STATEFP": "45", "NAME": "South Carolina"},
    ]
    polys = [
        shapely.box(-85.0, 30.4, -81.0, 32.5),
        shapely.box(-88.5, 30.2, -85.0, 32.5),
        shapely.box(-81.0, 32.5, -79.0, 34.0),
    ]
    return {f"/{STATE_FILE}.zip": _zip(rows, polys)}


def _paths(text: str) -> list[dict[str, str]]:
    body = text.split("export const context: ContextShape[] = [", 1)[1]
    return [
        json.loads(line.rstrip(",")) for line in body.splitlines() if line[:1] == "{"
    ]


def _shape(d: str) -> Any:
    rings = []
    for part in re.findall(r"M([^Z]+)Z", d):
        nums = [float(v) for v in re.findall(r"-?\d+(?:\.\d+)?", part)]
        rings.append(shapely.Polygon(list(zip(nums[::2], nums[1::2], strict=True))))
    return shapely.union_all([r.buffer(0) for r in rings])


def _florida_view() -> Any:
    pack = geo.load_pack(PACK)
    topo = json.loads(TOPO.read_text(encoding="utf-8"))
    return geo.county_view_union(pack, topo)


def test_context_build_keeps_only_the_pack_states_and_writes_one_lock_row(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    routes = _routes()
    ts = tmp_path / "out" / "xxContextData.ts"
    with local_server(routes) as base:
        monkeypatch.setenv(geo.BASE_URL_ENV, base)
        rep = geo.build_context(PACK, topo_path=TOPO, ts_path=ts, data=tmp_path / "d")
    lock = read_lock(geo.lock_path())
    assert len(lock.entries) == 1
    row = lock.entries[0]
    assert row.source == "geo-cb-state-500k"
    assert row.sha256 == hashlib.sha256(routes[f"/{STATE_FILE}.zip"]).hexdigest()
    assert row.rows == 2 and row.distinct_ids == 2
    assert row.licence_class == "permissive"
    text = ts.read_text(encoding="utf-8")
    assert row.sha256 in text and "South Carolina" not in text
    shapes = _paths(text)
    assert [s["name"] for s in shapes] == ["Alabama", "Georgia"]
    assert not list((tmp_path / "d" / "tmp").rglob("*.zip"))  # raw zip deleted
    assert rep.ts_bytes == len(text.encode("utf-8"))


def test_context_meets_florida_without_gap_or_overlap_inside_the_frame(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    ts = tmp_path / "ctx.ts"
    with local_server(_routes()) as base:
        monkeypatch.setenv(geo.BASE_URL_ENV, base)
        geo.build_context(PACK, topo_path=TOPO, ts_path=ts, data=tmp_path / "d")
    fl = _florida_view()
    ctx = shapely.union_all([_shape(s["d"]) for s in _paths(ts.read_text("utf-8"))])
    x0, y0, x1, y1 = ctx.bounds
    pad = geo.CONTEXT_PAD
    assert x0 >= -pad and y0 >= -pad
    assert x1 <= geo.VIEW_W + pad and y1 <= geo.VIEW_H + pad
    # No overlap with Florida (the 0.1 unit rounding of the path text aside) ...
    assert ctx.buffer(-0.1).intersection(fl).area < 0.5
    # ... and no gap: the synthetic boxes reach over Florida's north border, so the
    # context must touch Florida along it (a gap would leave water between them).
    border = fl.boundary.intersection(shapely.box(100, 0, 700, 140))
    assert border.length > 300
    assert ctx.buffer(0.2).intersection(border).length > 0.95 * border.length


def test_context_rerun_on_another_day_keeps_the_ts_bytes_and_one_lock_row(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Session FU1 (F3 follow-up 4): unchanged Census bytes rebuilt on a later day
    leave the module byte-identical (its header cites the kept row's fetched_at) and
    data.lock with one row; the module is written before the lock row is appended."""
    days = iter(
        [
            dt.datetime(2026, 11, 9, 12, 0, tzinfo=dt.UTC),
            dt.datetime(2026, 11, 14, 8, 30, tzinfo=dt.UTC),
        ]
    )
    at = {"now": next(days)}

    class _Clock(dt.datetime):
        @classmethod
        def now(cls, tz: dt.tzinfo | None = None) -> dt.datetime:  # type: ignore[override]
            return at["now"]

    # Only geo sees the fake clock (its own `dt` name); datetime itself is untouched.
    monkeypatch.setattr(geo, "dt", types.SimpleNamespace(datetime=_Clock, UTC=dt.UTC))
    ts = tmp_path / "out" / "xxContextData.ts"
    real_append = geo.append_lock_only
    seen: list[bool] = []

    def append(rows: Any, data: Path | None = None) -> str:
        seen.append(ts.exists() and str(rows[0].sha256) in ts.read_text("utf-8"))
        return real_append(rows, data=data)

    monkeypatch.setattr(geo, "append_lock_only", append)
    with local_server(_routes()) as base:
        monkeypatch.setenv(geo.BASE_URL_ENV, base)
        geo.build_context(PACK, topo_path=TOPO, ts_path=ts, data=tmp_path / "d")
        first = ts.read_bytes()
        at["now"] = next(days)
        geo.build_context(PACK, topo_path=TOPO, ts_path=ts, data=tmp_path / "d")
    assert ts.read_bytes() == first
    assert b"fetched 2026-11-09" in first
    lock = read_lock(geo.lock_path())
    assert len(lock.entries) == 1
    assert lock.entries[0].fetched_at == dt.datetime(2026, 11, 9, 12, 0, tzinfo=dt.UTC)
    assert seen == [True, True]


@pytest.mark.skipif(not CONTEXT_TS.exists(), reason="committed context not built")
def test_committed_context_cites_its_lock_row_and_draws_georgia_and_alabama() -> None:
    text = CONTEXT_TS.read_text(encoding="utf-8")
    rows = [r for r in read_lock(REPO / "data.lock").entries if r.sha256 in text]
    assert [r.source for r in rows] == ["geo-cb-state-500k"]
    assert str(rows[0].url) in text
    shapes = _paths(text)
    assert {s["fips"] for s in shapes} == {"01", "13"}
    fl = _florida_view()
    ctx = shapely.union_all([_shape(s["d"]) for s in shapes])
    assert ctx.buffer(-0.1).intersection(fl).area < 0.5
    pack: Any = read_yaml(PACK)
    assert pack["geo"]["display"]["context"]["states"] == ["01", "13"]


def test_this_file_loads_yaml_only_through_the_rules_loader() -> None:
    """Session FU1 (F3 follow-up 7): rules.read_yaml / parse_yaml is the only YAML
    loader (main owns it); this file never imports a YAML library itself."""
    own = Path(__file__).read_text(encoding="utf-8")
    banned = [
        "import " + "yaml",
        "from " + "yaml",
        "yaml." + "safe_load",
        "yaml." + "load(",
    ]
    assert [b for b in banned if b in own] == []
    assert "read_yaml(PACK)" in own
