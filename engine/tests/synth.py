"""This module writes clearly synthetic test fixtures into a temporary folder.

No fixture is committed as a data file; every helper builds one when a test runs.
Session 02 made it for the registry tests and added zipped TIGER-like shapefiles, a
local HTTP server and a small FGIO-like parcels File Geodatabase for the layer tests.
Session V03 added layer_path (where a layer's data is read after a fetch) and made the
copied real manifests carry a synthetic licence when theirs would fail closed.
"""

import io
import shutil
import threading
import zipfile
from collections.abc import Collection, Iterator
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

import pyarrow as pa
import pyogrio
import shapely
import yaml
from b2p.datalock import layer_dir
from b2p.manifests import classify_licence

REPO = Path(__file__).resolve().parents[2]
REAL_LAYERS = REPO / "layers"
HEADER = "# Synthetic layer manifest written by engine/tests/synth.py.\n"
HEADER += "# Session 02 made it for tests; it describes no real data.\n"
# The licence text a copied real manifest gets when its own text classes as refused or
# unclassified, which data.lock refuses (fail closed); the fetch tests test the fetch.
# It is an exact licence identifier (review round 3: free prose classes unclassified);
# the copy is synthetic and the real text stays in layers/.
TEST_LICENCE = "Public Domain"


def layer_path(data: Path, layer_id: str) -> Path:
    """Return the folder a layer's data is read from: its object after a fetch, else
    the legacy data/<layer> folder."""
    return layer_dir(layer_id, data)


def layer_manifest(layer_id: str, **changes: Any) -> dict[str, Any]:
    """Return a valid synthetic layer manifest mapping, with any fields changed."""
    data: dict[str, Any] = {
        "id": layer_id,
        "name": f"Synthetic layer {layer_id}",
        "source_url": "https://example.org/synthetic",
        "license": "public domain",
        "fetch_command": f"b2p data fetch {layer_id}",
        "join_key": "parcel_id",
        "fields": ["parcel_id"],
        "consumer_steps": ["pro_forma"],
        "refresh_cadence": "yearly",
        "status": "stale",
        "coverage": "none",
        "snapshot": None,
        "known_limits": [],
    }
    return data | changes


def write_yaml(path: Path, data: object, header: str = "") -> Path:
    """Write data as YAML under an optional comment header and return the path."""
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(header + yaml.safe_dump(data, sort_keys=False), encoding="utf-8")
    return path


def add_layer_folder(layers: Path, manifest: dict[str, Any]) -> Path:
    """Write layers/<id>/manifest.yaml and add the layer to layers/index.yaml."""
    layer_id = manifest["id"]
    path = write_yaml(layers / layer_id / "manifest.yaml", manifest, HEADER)
    index_path = layers / "index.yaml"
    index: dict[str, Any] = {"layers": []}
    if index_path.exists():
        index = yaml.safe_load(index_path.read_text(encoding="utf-8"))
    index["layers"].append({k: manifest[k] for k in ("id", "name", "consumer_steps")})
    write_yaml(index_path, index, "# Synthetic layer index.\n")
    return path


def copy_real_layers(dest: Path) -> Path:
    """Copy the repo layers folder, without bytecode caches, into dest; return it.

    The committed manifests carry the real sample snapshots, so each copy is reset to
    never fetched (stale, no coverage, no snapshot) and tests start from one state.
    """
    shutil.copytree(REAL_LAYERS, dest, ignore=shutil.ignore_patterns("__pycache__"))
    for path in dest.glob("*/manifest.yaml"):
        data = yaml.safe_load(path.read_text(encoding="utf-8"))
        changed = False
        if data.get("snapshot") is not None:
            data |= {"status": "stale", "coverage": "none", "snapshot": None}
            changed = True
        if classify_licence(data["license"]) in ("refused", "unclassified"):
            data["license"] = TEST_LICENCE
            changed = True
        if changed:
            write_yaml(path, data, HEADER)
    return dest


def write_assumptions_citing(
    folder: Path, layer_id: str, keys: list[str], set_id: str = "syn-set"
) -> Path:
    """Write a synthetic assumption set whose given keys cite the layer as source."""
    items = [
        {
            "key": key,
            "value": 1.0,
            "unit": "USD per sqft per month",
            "step": "pro_forma",
            "source": {"kind": "layer", "ref": layer_id, "verified": False},
        }
        for key in keys
    ]
    items.append(
        {
            "key": "syn_estimate_only",
            "value": 0.5,
            "unit": "share",
            "step": "pro_forma",
            "source": {"kind": "estimate", "ref": None, "verified": False},
        }
    )
    data = {
        "id": set_id,
        "version": "1.0.0",
        "title": "Synthetic",
        "assumptions": items,
    }
    return write_yaml(folder / f"{set_id}.yaml", data, "# Synthetic assumption set.\n")


def layer_form(layer_id: str = "syn-rents", **changes: Any) -> dict[str, Any]:
    """Return a synthetic add-layer form mapping, with any fields changed."""
    data: dict[str, Any] = {
        "name": "Synthetic City A rents",
        "id": layer_id,
        "source_url": "https://example.org/synthetic-rents",
        "license": "public domain",
        "free_path": None,
        "fetch_command": None,
        "join_key": "county_fips",
        "fields": ["county_fips", "median_rent"],
        "consumer_steps": ["pro_forma"],
        "refresh_cadence": "yearly",
    }
    return data | changes


# The .prj text of the Census TIGER/Line shapefiles (ESRI WKT for NAD83 degrees).
TIGER_PRJ = (
    'GEOGCS["GCS_North_American_1983",DATUM["D_North_American_1983",'
    'SPHEROID["GRS_1980",6378137,298.257222101]],PRIMEM["Greenwich",0],'
    'UNIT["Degree",0.017453292519943295]]'
)
LAST_MODIFIED = "Tue, 23 Sep 2025 10:00:00 GMT"

# Synthetic counties: the 67 Florida county codes (STATEFP 12, the first three out of
# order and named A to C), with two counties of other states mixed in.
SYN_COUNTIES = [
    ("12", "003", "Synthetic County B"),
    ("13", "001", "Synthetic County Outside"),
    ("12", "001", "Synthetic County A"),
    ("01", "001", "Synthetic County Far"),
    ("12", "005", "Synthetic County C"),
] + [
    ("12", "086" if n == 23 else f"{2 * (n - 10) - 1:03d}", f"Synthetic County {n}")
    for n in range(14, 78)
]

# Synthetic places: class C1 and C8 are kept; U1, U2 (CDPs), C9 and M2 are dropped.
SYN_PLACES = [
    ("00003", "Synthetic CDP C", "U1", "S"),
    ("00001", "Synthetic City A", "C1", "A"),
    ("00004", "Synthetic CDP D", "U2", "S"),
    ("00002", "Synthetic City B balance", "C8", "F"),
    ("00005", "Synthetic Inactive Town E", "C9", "N"),
    ("00006", "Synthetic Base F", "M2", "E"),
]


def _write_geo(path: Path, table: pa.Table, kind: str, crs: str, **opts: Any) -> None:
    """Write a table whose geometry column holds WKB to path with pyogrio."""
    pyogrio.write_arrow(
        table, path, geometry_name="geometry", geometry_type=kind, crs=crs, **opts
    )


def _zipped_shapefile(folder: Path, name: str, columns: dict[str, list[str]]) -> bytes:
    """Write one square per row as a shapefile with the TIGER .prj; return it zipped."""
    count = len(next(iter(columns.values())))
    boxes = [shapely.box(-82.0 + i, 29.0, -81.5 + i, 29.5) for i in range(count)]
    wkb = pa.array(shapely.to_wkb(boxes), pa.binary())
    table = pa.table({**columns, "geometry": wkb})
    folder.mkdir(parents=True, exist_ok=True)
    shp = folder / f"{name}.shp"
    _write_geo(shp, table, "Polygon", "EPSG:4269", driver="ESRI Shapefile")
    shp.with_suffix(".prj").write_text(TIGER_PRJ, encoding="utf-8")
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
        for path in sorted(folder.glob(f"{name}.*")):
            archive.write(path, path.name)
    return buffer.getvalue()


def counties_zip(
    folder: Path, counties: list[tuple[str, str, str]] = SYN_COUNTIES
) -> bytes:
    """Return a zipped synthetic copy of the TIGER/Line national county shapefile."""
    columns = {
        "STATEFP": [c[0] for c in counties],
        "COUNTYFP": [c[1] for c in counties],
        "GEOID": [c[0] + c[1] for c in counties],
        "NAME": [c[2] for c in counties],
    }
    return _zipped_shapefile(folder, "tl_2025_us_county", columns)


def places_zip(
    folder: Path, places: list[tuple[str, str, str, str]] = SYN_PLACES
) -> bytes:
    """Return a zipped synthetic copy of the TIGER/Line Florida place shapefile."""
    columns = {
        "STATEFP": ["12"] * len(places),
        "PLACEFP": [p[0] for p in places],
        "GEOID": ["12" + p[0] for p in places],
        "NAME": [p[1] for p in places],
        "CLASSFP": [p[2] for p in places],
        "FUNCSTAT": [p[3] for p in places],
    }
    return _zipped_shapefile(folder, "tl_2025_12_place", columns)


class Routes(BaseHTTPRequestHandler):
    """Answers GET with the bytes stored under the path, else 404; a path in the
    server's undated set is sent without a Last-Modified header."""

    def do_GET(self) -> None:
        routes: dict[str, bytes] = self.server.routes  # type: ignore[attr-defined]
        body = routes.get(self.path)
        if body is None:
            self.send_error(404, "no synthetic file here")
            return
        self.send_response(200)
        self.send_header("Content-Length", str(len(body)))
        if self.path not in getattr(self.server, "undated", ()):
            self.send_header("Last-Modified", LAST_MODIFIED)
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, format: str, *args: Any) -> None:
        return


@contextmanager
def local_server(
    routes: dict[str, bytes],
    handler: type[Routes] = Routes,
    undated: Collection[str] = (),
) -> Iterator[str]:
    """Serve routes on 127.0.0.1 while the block runs and yield the base URL.

    The dict is read on every request, so a test may change it between fetches.
    """
    httpd = ThreadingHTTPServer(("127.0.0.1", 0), handler)
    httpd.routes = routes  # type: ignore[attr-defined]
    httpd.undated = set(undated)  # type: ignore[attr-defined]
    threading.Thread(target=httpd.serve_forever, args=(0.05,), daemon=True).start()
    try:
        yield f"http://127.0.0.1:{httpd.server_address[1]}"
    finally:
        httpd.shutdown()
        httpd.server_close()


def _syn_parcels() -> list[tuple[int, str, shapely.Geometry | None]]:
    """Return 30 parcels in county 11 and 20 in county 12, in EPSG:6439 metres.

    Parcel i is a (20 + i) by 30 metre box; the first ids look numeric with leading
    zeros, and the last county 11 parcel is a U whose centroid falls in its notch.
    """
    odd_ids = {0: "00042", 1: "0000000001", 2: "12E3"}
    rows: list[tuple[int, str, shapely.Geometry | None]] = []
    for co_no, count, y in ((11, 30, 640_000.0), (12, 20, 700_000.0)):
        for i in range(count):
            x = 560_000.0 + 100 * i
            pid = f"SYN-{co_no}{i:03d}"
            pid = odd_ids.get(i, pid) if co_no == 11 else pid
            rows.append((co_no, pid, shapely.box(x, y, x + 20 + i, y + 30)))
    u = [(0, 0), (30, 0), (30, 30), (20, 30), (20, 10), (10, 10), (10, 30), (0, 30)]
    notch = shapely.Polygon([(565_000 + a, 640_000 + b) for a, b in u])
    rows[29] = (11, "SYN-U", notch)
    return rows


# Synthetic FGIO parcels: (CO_NO, PARCEL_ID, polygon in EPSG:6439 or None).
SYN_PARCELS = _syn_parcels()


def parcels_gdb(
    path: Path,
    parcels: list[tuple[int, Any, shapely.Geometry | None]] = SYN_PARCELS,
    layer: str = "CADASTRAL_DOR",
    crs: str = "EPSG:6439",
) -> Path:
    """Write a File Geodatabase shaped like the FGIO cadastral and return its path.

    As in the real file, CO_NO is a double and the shapes are MultiPolygon Z (z 5 m).
    """
    shapes = [
        None if g is None else shapely.force_3d(shapely.MultiPolygon([g]), 5.0)
        for _, _, g in parcels
    ]
    table = pa.table(
        {
            "CO_NO": pa.array([float(p[0]) for p in parcels], pa.float64()),
            "PARCEL_ID": pa.array([p[1] for p in parcels]),
            "geometry": pa.array(shapely.to_wkb(shapes), pa.binary()),
        }
    )
    _write_geo(path, table, "MultiPolygon Z", crs, layer=layer, driver="OpenFileGDB")
    return path
