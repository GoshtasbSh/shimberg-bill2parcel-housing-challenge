# Source: panel/run-2026-10-16/11-arch/bench/fit_bench.py (ARCH-2 first synthetic bench case).
# Copied verbatim in session V02 on 2026-11-02; only these three comment lines were added.
# Synthetic: every number it prints comes from seeded random data, not real records.
import time, numpy as np
rng = np.random.default_rng(2)
N = 10_000_000
g = rng.normal(-0.2, 0.3, N); u = rng.integers(1, 6, N).astype(float)
out = np.empty(N)
def sig(x, o):
    np.negative(x, out=o); np.exp(o, out=o); o += 1.0; np.reciprocal(o, out=o); return o
x = -3.0 + 2.0*g
ts=[]
for _ in range(5):
    t=time.perf_counter(); sig(x, out); s=float(np.dot(out,u)); ts.append(time.perf_counter()-t)
print("dense sigmoid+dot ns/atom median", round(np.median(ts)/N*1e9,2))
# histogram with moments per bin
B=4096
lo,hi=g.min(),g.max(); idx=np.minimum(((g-lo)/(hi-lo)*B).astype(int),B-1)
W=np.bincount(idx,u,B); M1=np.bincount(idx,u*g,B); M2=np.bincount(idx,u*g*g,B)
k=W>0; gb=M1[k]/W[k]; var=M2[k]/W[k]-gb**2; W=W[k]
def exact(a,b): return float(np.dot(1/(1+np.exp(-(a+b*g))),u))
def hist0(a,b): z=a+b*gb; p=1/(1+np.exp(-z)); return float(np.dot(p,W))
def hist2(a,b): z=a+b*gb; p=1/(1+np.exp(-z)); d2=p*(1-p)*(1-2*p); return float(np.dot(p,W)+0.5*b*b*np.dot(d2,W*var))
for b in (0.5,2.0,10.0,33.0):
    e=exact(-3,b); h0=hist0(-3,b); h2=hist2(-3,b); bound=0.5*0.0962*b*b*float(np.dot(W,var))
    print(f"beta {b}: rel err mean-bin {abs(h0-e)/e:.2e}  2nd-order {abs(h2-e)/e:.2e}  bound(mean-bin) {bound/e:.2e}")
t=time.perf_counter()
for _ in range(100): hist2(-3,2.0)
print("hist2 eval us/cell", round((time.perf_counter()-t)/100*1e6,1), "bins used", int(k.sum()))
