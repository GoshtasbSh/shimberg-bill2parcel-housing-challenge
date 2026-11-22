"""This script times the V22 walk network stages on real Alachua (county 11) for the
alachua_walknet bench case: the walk graph build, the snaps and class Dijkstra passes,
the whole parcel-joins transit stage, and that stage again on the opt-in D-1.29
boundary sensitivity path.

Session V22 (fix round) made it. It reads B2P_DATA_DIR (argument 1) only and prints one
"stage <name> <seconds>" line per stage and "metric <name> <value>" lines, peak RSS
included; bench/cases/__init__.py runs it in a subprocess per warm run.
"""

import resource
import sys
import time
from pathlib import Path

import numpy as np
import pyarrow as pa  # type: ignore[import-untyped]
import pyarrow.parquet as pq  # type: ignore[import-untyped]
import shapely  # type: ignore[import-untyped]
from b2p import parcels, store, transit_classes, walknet
from b2p.datalock import layer_dir

CO_NO = 11


def main(data: Path) -> None:
    """Time each stage once and print the stage and metric lines."""
    path = store.partitions(layer_dir("parcels-fgio", data))[0]
    table = pq.read_table(path, columns=["parcel_id", "lon", "lat"])
    keep = store._first_rows(table["parcel_id"])
    lon = table["lon"].to_numpy(zero_copy_only=False)[keep].astype(float)
    lat = table["lat"].to_numpy(zero_copy_only=False)[keep].astype(float)
    files = store.partitions(layer_dir("transit-ntad", data))
    stops = pa.concat_tables(
        (parcels._stop_fields(f) for f in files), promote_options="default"
    )
    road_part = layer_dir("roads-tiger", data) / f"co_no={CO_NO:02d}" / "part.parquet"
    stages: dict[str, float] = {}

    t = time.perf_counter()
    roads = pq.read_table(road_part, columns=["geometry"])
    lines = shapely.from_wkb(roads["geometry"].to_numpy(zero_copy_only=False))
    graph = walknet.graph_from_lines(lines, walknet.tiger_to_metric().transform)
    stages["walk graph build"] = time.perf_counter() - t

    found = transit_classes.classify(
        CO_NO,
        stops["stop_type_text"].to_pylist(),
        stops["feed_id"].to_pylist(),
        stops["stop_id"].to_pylist(),
    )
    runs, _ = transit_classes.distinct(found.picks)
    sx, sy = parcels._METERS.transform(stops["lon"].to_numpy(), stops["lat"].to_numpy())
    has = np.isfinite(lon) & np.isfinite(lat)
    px, py = parcels._METERS.transform(lon[has], lat[has])
    t = time.perf_counter()
    walknet.distance_sets(graph, sx, sy, runs, [(px, py)], parcels.ONE_MILE_M)
    stages["snaps and class dijkstra"] = time.perf_counter() - t

    # The default transit stage first (no boundary pass: it is opt-in, see
    # parcels.BOUNDARY_ENV), so its peak RSS is read before the opt-in pass runs.
    t = time.perf_counter()
    parcels._transit(lon, lat, stops, roads, CO_NO)
    stages["transit stage"] = time.perf_counter() - t
    default_rss = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss

    # The opt-in product path (parcels.BOUNDARY_ENV=1): the same transit stage with
    # the boundary points read, snapped and measured in its one pass per class; the
    # boundary sensitivity cost is this stage less the default one.
    read: dict[str, parcels.Boundaries] = {}

    def boundary() -> parcels.Boundaries:
        read["bounds"] = parcels._boundaries(path, keep)
        return read["bounds"]

    t = time.perf_counter()
    parcels._transit(lon, lat, stops, roads, CO_NO, boundary)
    stages["transit stage with boundary"] = time.perf_counter() - t
    bounds = read["bounds"]

    for name, secs in stages.items():
        print(f"stage {name} {secs:.6f}")
    # macOS reports ru_maxrss in bytes, Linux in kibibytes.
    rss = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    unit = 2**20 if sys.platform == "darwin" else 2**10
    print(f"metric peak_rss_default_mb {default_rss / unit:.1f}")
    print(f"metric peak_rss_mb {rss / unit:.1f}")
    print(f"metric graph_nodes {graph.n_nodes}")
    print(f"metric parcels {len(lon)}")
    print(f"metric stops {stops.num_rows}")
    print(f"metric boundary_points {len(bounds.xy)}")


if __name__ == "__main__":
    main(Path(sys.argv[1]))
