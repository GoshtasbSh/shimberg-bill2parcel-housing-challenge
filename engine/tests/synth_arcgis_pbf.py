"""This module serves a synthetic ArcGIS feature layer from 127.0.0.1 that answers
count, ids and OBJECTID keyset pages as f=json or f=pbf (Esri FeatureCollection),
quantized or not, with hostile answers a test can switch on. Session V11b made it
for the pbf pager tests; every parcel, id and coordinate in it is synthetic.
"""

import json
import re
import threading
import time
from collections.abc import Iterator
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any
from urllib.parse import parse_qs, urlsplit

from b2p.esri_pbf import FeatureCollection_pb2 as pb  # type: ignore[attr-defined]

LAYER = "/arcgis/rest/services/SynParcels/FeatureServer/0"
# 2026-10-22 UTC in epoch milliseconds, as ArcGIS writes lastEditDate (synthetic).
LAST_EDIT_MS = 1_792_627_200_000
TX, TY = -19_550_100.0, -7_526_400.0  # the translate a real EPSG:6439 layer answers
_BOUNDS = re.compile(r"^\((.*)\) AND OBJECTID > (\d+) AND OBJECTID <= (\d+)$")
FC = pb.FeatureCollectionPBuffer
Ring = list[tuple[float, float]]


def box(x: float, y: float, w: float, h: float, clockwise: bool = True) -> Ring:
    """Return a closed box ring; clockwise is an Esri outer ring, else a hole."""
    ring = [(x, y), (x, y + h), (x + w, y + h), (x + w, y), (x, y)]
    return ring if clockwise else ring[::-1]


def syn_parcels(n: int = 50, co_no: int = 11) -> list[dict[str, Any]]:
    """Return n synthetic parcels with OBJECTIDs that skip some numbers.

    Most are one box; every 7th has a hole, every 11th is two boxes, every 13th two
    boxes with a hole in the second (listed after both outer rings), every 17th has no
    shape. Coordinates are off the 0.0001 m grid, so quantizing moves them a little.
    """
    rows = []
    for i in range(n):
        x, y = 560_000.123456 + 37.31 * i, 640_000.654321 + 11.07 * (i % 5)
        rings: list[Ring] | None = [box(x, y, 20.5, 30.25)]
        if i % 7 == 3:
            rings = [box(x, y, 20.5, 30.25), box(x + 2, y + 2, 3.3, 4.4, False)]
        if i % 11 == 5:
            rings = [box(x, y, 10.0, 10.0), box(x + 15.0, y, 5.0, 5.0)]
        if i % 13 == 6:
            rings = [
                box(x, y, 10.0, 10.0),
                box(x + 15.0, y, 9.0, 9.0),
                box(x + 16.0, y + 1.0, 2.0, 2.0, False),
            ]
        if i % 17 == 9:
            rings = None
        oid = 1 + i + i // 10  # every 11th number is skipped
        rows.append(
            {
                "OBJECTID": oid,
                "CO_NO": float(co_no),
                "PARCEL_ID": f"{i:05d}-SYN",
                "OWN_NAME": "SYNTHETIC OWNER",
                "rings": rings,
            }  # fmt: skip
        )
    return rows


def quantize(rings: list[Ring], scale: float) -> list[list[tuple[int, int]]]:
    """Return rings as upperLeft grid integers, each ring's first point absolute and
    the others deltas, as ArcGIS answers a quantized query."""
    out = []
    for ring in rings:
        q = [(round((x - TX) / scale), round((TY - y) / scale)) for x, y in ring]
        steps = zip(q, q[1:], strict=False)
        out.append([q[0]] + [(b[0] - a[0], b[1] - a[1]) for a, b in steps])
    return out


def _value(v: Any) -> Any:
    value = FC.Value()
    if v is None:
        value.null_value = True
    elif isinstance(v, bool):
        value.bool_value = v
    elif isinstance(v, int):
        value.uint_value = v
    elif isinstance(v, float):
        value.double_value = v
    else:
        value.string_value = str(v)
    return value


def pbf_page(
    rows: list[dict[str, Any]], fields: list[str], scale: float, **extra: Any
) -> bytes:
    """Return rows as one Esri FeatureCollection pbf answer."""
    msg = FC()
    msg.version = "syn"
    fr = msg.queryResult.featureResult
    fr.objectIdFieldName = "OBJECTID"
    fr.geometryType = FC.esriGeometryTypePolygon
    fr.spatialReference.wkid = 102967
    fr.spatialReference.lastestWkid = 6439
    fr.exceededTransferLimit = bool(extra.get("exceeded", False))
    fr.transform.quantizeOriginPostion = FC.upperLeft
    fr.transform.scale.xScale = scale
    fr.transform.scale.yScale = scale
    fr.transform.translate.xTranslate = TX
    fr.transform.translate.yTranslate = TY
    for name in fields:
        fr.fields.add(name=name, fieldType=FC.esriFieldTypeString)
    for row in rows:
        feature = fr.features.add()
        for name in fields:
            feature.attributes.append(_value(row[name]))
        if row["rings"]:
            geom = feature.geometry
            geom.geometryType = FC.esriGeometryTypePolygon
            for ring in quantize(row["rings"], scale):
                geom.lengths.append(len(ring))
                for x, y in ring:
                    geom.coords.extend([x, y])
    return bytes(msg.SerializeToString())


def json_page(
    rows: list[dict[str, Any]], fields: list[str], scale: float | None
) -> dict[str, Any]:
    """Return rows as one Esri JSON answer, quantized when scale is given."""
    body: dict[str, Any] = {
        "objectIdFieldName": "OBJECTID",
        "geometryType": "esriGeometryPolygon",
        "spatialReference": {"wkid": 102967, "latestWkid": 6439},
        "fields": [{"name": f, "type": "esriFieldTypeString"} for f in fields],
        "features": [],
    }
    if scale is not None:
        body["transform"] = {
            "originPosition": "upperLeft",
            "scale": [scale, scale, 0, 0],
            "translate": [TX, TY, 0, 0],
        }
    for row in rows:
        feature: dict[str, Any] = {"attributes": {f: row[f] for f in fields}}
        if isinstance(feature["attributes"].get("CO_NO"), float):
            feature["attributes"]["CO_NO"] = int(row["CO_NO"])  # JSON prints 11
        if row["rings"]:
            rings: Any = row["rings"]
            if scale is not None:
                rings = quantize(row["rings"], scale)
            feature["geometry"] = {"rings": [[list(p) for p in r] for r in rings]}
        body["features"].append(feature)
    return body


def layer_info(**changes: Any) -> dict[str, Any]:
    info: dict[str, Any] = {
        "name": "SYN_CADASTRAL",
        "maxRecordCount": 7,
        "objectIdField": "OBJECTID",
        "supportedQueryFormats": "JSON, geoJSON, PBF",
        "fields": [
            {"name": n, "type": "esriFieldTypeString"}
            for n in ("OBJECTID", "CO_NO", "PARCEL_ID", "OWN_NAME")
        ],
        "extent": {"spatialReference": {"wkid": 102967, "latestWkid": 6439}},
        "editingInfo": {"lastEditDate": LAST_EDIT_MS},
        "advancedQueryCapabilities": {"supportsPagination": True},
    }
    return info | changes


class SynLayer(BaseHTTPRequestHandler):
    """Answers from server.state: rows, info and the hostile switches below.

    state keys a test may set: "fail" maps a page's last OBJECTID to a list of
    answers used one per request before the real page ("429", "503", "err429",
    "err400", "truncate", "slow", "big", "repeat", "extra", "short", "drop"); "delay"
    sleeps that many seconds before every page; "retry_after" is the Retry-After text.
    """

    def log_message(self, format: str, *args: Any) -> None:
        return

    def _send(self, code: int, body: bytes, headers: dict[str, str]) -> None:
        self.send_response(code)
        for key, value in headers.items():
            self.send_header(key, value)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _json(self, body: Any) -> None:
        self._send(200, json.dumps(body).encode(), {"Content-Type": "application/json"})

    def do_GET(self) -> None:
        state: dict[str, Any] = self.server.state  # type: ignore[attr-defined]
        parts = urlsplit(self.path)
        q = {k: v[0] for k, v in parse_qs(parts.query).items()}
        with state["lock"]:
            state["log"].append((time.monotonic(), q))
        if parts.path == LAYER:
            self._json(state.get("info", layer_info()))
            return
        if parts.path != LAYER + "/query":
            self.send_error(404)
            return
        rows = state["rows"]
        if q.get("returnCountOnly") == "true":
            self._json({"count": state.get("count", len(rows))})
            return
        if q.get("returnIdsOnly") == "true":
            ids = state.get("ids", [r["OBJECTID"] for r in rows])
            if q.get("f") == "pbf":
                msg = FC()
                msg.queryResult.idsResult.objectIdFieldName = "OBJECTID"
                msg.queryResult.idsResult.objectIds.extend(ids)
                self._send(200, msg.SerializeToString(), {})
            else:
                self._json({"objectIdFieldName": "OBJECTID", "objectIds": ids})
            return
        self._page(state, rows, q)

    def _page(self, state: dict[str, Any], rows: Any, q: dict[str, str]) -> None:
        m = _BOUNDS.match(q["where"])
        assert m, q["where"]
        lo, hi = int(m[2]), int(m[3])
        page = [r for r in rows if lo < r["OBJECTID"] <= hi]
        page = page[: int(q["resultRecordCount"])]
        fields = q["outFields"].split(",")
        if delay := state.get("delay"):
            time.sleep(delay)
        with state["lock"]:
            queue = state.get("fail", {}).get(hi, [])
            mode = queue.pop(0) if queue else None
        scale = None
        if "quantizationParameters" in q:
            scale = float(json.loads(q["quantizationParameters"])["tolerance"])
        if mode in ("429", "503"):
            self._send(
                int(mode), b"busy", {"Retry-After": state.get("retry_after", "1")}
            )
            return
        if mode in ("err429", "err400"):
            code = int(mode[3:])
            self._json({"error": {"code": code, "message": "synthetic", "details": []}})
            return
        if mode == "slow":
            time.sleep(state.get("slow_s", 2.0))
        if mode == "repeat" and len(page) > 1:
            page = [page[0], page[0], *page[2:]]
        if mode == "drop" and page:
            page = page[1:]
        if mode == "extra":
            fields = [*fields, "OWN_NAME"]
        if mode == "short":
            page = page[:-1]
        if q["f"] == "pbf":
            body = pbf_page(page, fields, scale or 0.0001)
            if mode == "truncate":
                body = body[: len(body) // 2]
        else:
            body = json.dumps(json_page(page, fields, scale)).encode()
        if mode == "big":
            body += b" " * state.get("big_pad", 200_000)
        self._send(200, body, {})


@contextmanager
def syn_layer(rows: list[dict[str, Any]], **state: Any) -> Iterator[dict[str, Any]]:
    """Serve the rows while the block runs; yield the state with its layer "url"."""
    httpd = ThreadingHTTPServer(("127.0.0.1", 0), SynLayer)
    state = {"rows": rows, "log": [], "lock": threading.Lock(), **state}
    httpd.state = state  # type: ignore[attr-defined]
    threading.Thread(target=httpd.serve_forever, args=(0.05,), daemon=True).start()
    state["url"] = f"http://127.0.0.1:{httpd.server_address[1]}{LAYER}"
    try:
        yield state
    finally:
        httpd.shutdown()
        httpd.server_close()


def page_requests(state: dict[str, Any]) -> list[dict[str, str]]:
    """Return the page queries the server saw (not info, count or ids)."""
    return [q for _, q in state["log"] if "resultRecordCount" in q]
