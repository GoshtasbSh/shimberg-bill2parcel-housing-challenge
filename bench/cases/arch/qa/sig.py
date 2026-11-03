# Source: panel/run-2026-10-16/11-arch/bench/qa/sig.py (ARCH-2 first synthetic bench case).
# Copied verbatim in session V02 on 2026-11-02; only these three comment lines were added.
# Synthetic: every number it prints comes from seeded random data, not real records.
import numpy as np,time
z=np.random.default_rng(1).normal(size=10_000_000);o=np.empty_like(z)
ts=[]
for _ in range(5):
    t=time.perf_counter(); np.negative(z,out=o); np.exp(o,out=o); o+=1; np.reciprocal(o,out=o); ts.append(time.perf_counter()-t)
print("sigmoid ns/eval median",sorted(ts)[2]/1e7*1e9, np.__version__)
