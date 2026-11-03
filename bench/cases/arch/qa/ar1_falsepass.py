# Source: panel/run-2026-10-16/11-arch/bench/qa/ar1_falsepass.py (ARCH-2 first synthetic bench case).
# Copied verbatim in session V02 on 2026-11-02; only these three comment lines were added.
# Synthetic: every number it prints comes from seeded random data, not real records.
import numpy as np
r=np.random.default_rng(1);N=20000;t5=2.015
for sd in (0.03,0.06,0.10):
  out=[]
  for mu in (0.72,0.75,0.80,0.85,0.88):
    x=r.normal(mu,sd,(N,6));m=x.mean(1);h=t5*x.std(1,ddof=1)/6**.5
    out.append(f"{mu}:{np.mean((m-h>0.75)&(m+h<0.85)):.3f}")
  # AR(1) rho .5 between origins, at 0.75
  e=r.normal(0,1,(N,6));z=np.empty_like(e);z[:,0]=e[:,0]
  for k in range(1,6): z[:,k]=.5*z[:,k-1]+np.sqrt(.75)*e[:,k]
  x=0.75+sd*z;m=x.mean(1);h=t5*x.std(1,ddof=1)/6**.5
  print(sd,out,"AR.5@0.75:",round(np.mean((m-h>0.75)&(m+h<0.85)),3))
