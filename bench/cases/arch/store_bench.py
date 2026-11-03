# Source: panel/run-2026-10-16/11-arch/bench/store_bench.py (ARCH-2 first synthetic bench case).
# Copied verbatim in session V02 on 2026-11-02; only these three comment lines were added.
# Synthetic: every number it prints comes from seeded random data, not real records.
import sys, os, time, resource, numpy as np, pyarrow as pa, pyarrow.parquet as pq, pyarrow.ipc as ipc
D = os.path.dirname(os.path.abspath(__file__))
N = 658_000
def build():
    rng = np.random.default_rng(1)
    cols = {}
    for i in range(10):  # continuous money-like fields, rounded to cents
        cols[f"c{i}"] = np.round(rng.lognormal(11, 1, N), 2)
    for i in range(5):   # low-card fields (class, millage, geo cell, path, units)
        cols[f"k{i}"] = rng.integers(0, 500, N).astype("float64")
    t = pa.table(cols)
    pq.write_table(t, f"{D}/a.parquet", compression="zstd")
    with ipc.new_file(f"{D}/a.arrow", t.schema) as w: w.write_table(t)
    print("parquet MB", os.path.getsize(f"{D}/a.parquet")/1e6, "ipc MB", os.path.getsize(f"{D}/a.arrow")/1e6, "raw MB", N*15*8/1e6)
def rss(): return resource.getrusage(resource.RUSAGE_SELF).ru_maxrss/1e6  # macOS bytes
def read(kind):
    import gc
    base = rss(); t0 = time.perf_counter()
    if kind == "pq": t = pq.read_table(f"{D}/a.parquet")
    else: t = ipc.open_file(pa.memory_map(f"{D}/a.arrow")).read_all()
    s = sum(float(np.asarray(c.chunks[0]).sum()) for c in t.columns)  # touch all
    dt = time.perf_counter()-t0
    print(kind, "read+touch ms", round(dt*1e3,1), "maxRSS delta MB", round(rss()-base,1))
if __name__ == "__main__":
    build() if sys.argv[1]=="build" else read(sys.argv[1])
