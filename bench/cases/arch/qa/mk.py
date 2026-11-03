# Source: panel/run-2026-10-16/11-arch/bench/qa/mk.py (ARCH-2 first synthetic bench case).
# Copied verbatim in session V02 on 2026-11-02; only these three comment lines were added.
# Synthetic: every number it prints comes from seeded random data, not real records.
import numpy as np, pyarrow as pa, pyarrow.parquet as pq, pyarrow.ipc as ipc, sys
d=sys.argv[1]; n=2_000_000; rng=np.random.default_rng(0)
t=pa.table({f"f{i}":rng.normal(size=n) for i in range(15)})  # 15 float64 x 2M = 240 MB
pq.write_table(t,f"{d}/s.parquet",compression="zstd")
with ipc.new_file(f"{d}/s.arrow",t.schema) as w: w.write_table(t)
