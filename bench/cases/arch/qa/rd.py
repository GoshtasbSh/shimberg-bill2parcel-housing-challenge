# Source: panel/run-2026-10-16/11-arch/bench/qa/rd.py (ARCH-2 first synthetic bench case).
# Copied verbatim in session V02 on 2026-11-02; only these three comment lines were added.
# Synthetic: every number it prints comes from seeded random data, not real records.
import sys,resource,numpy as np,pyarrow as pa,pyarrow.parquet as pq,pyarrow.ipc as ipc
d,mode=sys.argv[1],sys.argv[2]
if mode=="pq": t=pq.read_table(f"{d}/s.parquet")
else: t=ipc.open_file(pa.memory_map(f"{d}/s.arrow")).read_all()
s=sum(float(np.asarray(t.column(i).chunk(0)).sum()) for i in range(1))  # touch one column
print(mode,"maxrss MB",resource.getrusage(resource.RUSAGE_SELF).ru_maxrss/1e6)
