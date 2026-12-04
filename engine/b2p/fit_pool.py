"""This module is the pooled fit step of Phase S (Step 2 session B, team lead
2026-11-28; protocol pool_rule 1.0.0): from the one-county fitted files of many
counties it measures one shock sd, the state, RPC and county shock variance shares by
ANOVA on the fit years (D-1.23) and one beta cap, so a refit of every county under
them gives files that hazard_run accepts in one run; it then shrinks each county's
alpha to its regional planning council and the RPC to the state (empirical Bayes, the
SAIPE form of b2p.sales, D-1.3). A one-county fit is left exactly as it was.

The server order: b2p fit write-fitted per county (stage 1), b2p fit pool, b2p fit
write-fitted --pool per county (stage 2), b2p fit shrink. Nothing here reads parcels.
"""

from __future__ import annotations

import dataclasses
import hashlib
import json
import math
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import numpy as np

from b2p import fitted, hazard, protocol
from b2p.sales import shrink

CLASSES = hazard.CLASSES
TWO = CLASSES.index("2-units")
THREE_FOUR = CLASSES.index("3-4 units")
STRUCTURE_CLASS = {"1-unit": 0, "2-units": 1, "3-4 units": 2, "5+ units": 3}
POOL_SCHEMA = 1

SHARES_LABEL = (
    "estimate: state, RPC and county variance shares by nested ANOVA (method of "
    "moments) on the fit-year log BPS units of the fit counties, negative components "
    "set to 0 (positive-part shrinkage); protocol pool_rule (D-1.23)"
)
SD_LABEL = (
    "estimate: one shock sd for the fit counties, the root of the fit-year units "
    "weighted mean of each county's own method-of-moments variance; protocol "
    "pool_rule (D-1.23)"
)
CAP_LABEL = (
    "estimate: one beta cap for the fit counties, the smallest county beta cap "
    "(10 / sd(g) per county), so every county's sweep stays inside its own cap; "
    "protocol pool_rule"
)
SHRINK_LABEL = (
    "estimate: alpha shrunk county to RPC to state per draw, class and sweep beta "
    "(empirical Bayes, the SAIPE weight of b2p.sales on the log-odds scale, between "
    "variance by DerSimonian-Laird moments; sampling variance (1/m + k)/T from the "
    "fit-year BPS buildings m, the NB k and T years); "
    "zero-history cells take the RPC value; unfit cells stay unfit; protocol "
    "pool_rule (D-1.3)"
)


@dataclass(frozen=True)
class Pool:
    """The shared settings of a pooled fit: the fit counties (sorted fips), the shock
    sd, the shares [s_state, s_rpc, s_county], the beta cap, the fit years, the draws
    seed and points, the e to beta map, the stage-1 file names and the ANOVA details."""

    counties: list[str]
    shock_sd: float
    shares: list[float]
    beta_cap: float
    years: list[int]
    draws_seed: int
    draws_points: int
    e_to_beta: list[list[float]]
    files: list[str]
    details: dict[str, Any]
    protocol_sha: str
    pool_rule: str
    # D3 (team lead 2026-12-03, pool_rule 1.1.0): per class some county could not
    # measure, the value of the counties that could (class_value); stage 2 reads it.
    nb_k_by_class: dict[str, float] = field(default_factory=dict)
    rho_y_by_class: dict[str, float] = field(default_factory=dict)


# --- BPS ------------------------------------------------------------------------------


def read_bps(
    path: Path, counties: Sequence[str], years: Sequence[int]
) -> dict[str, Any]:
    """Fit-year BPS units and buildings per county: fips -> {"units", "bldgs"} arrays
    (years, classes), one read of the permits-bps parquet."""
    import duckdb

    ys = [int(y) for y in years]
    t = (
        duckdb.connect()
        .execute(
            "SELECT year, county_fips, structure, sum(units) AS u, sum(bldgs) AS b "
            "FROM read_parquet(?) GROUP BY ALL",
            [str(path)],
        )
        .fetchnumpy()
    )
    out = {c: {"units": np.zeros((len(ys), len(CLASSES))),
               "bldgs": np.zeros((len(ys), len(CLASSES)))}
           for c in counties}  # fmt: skip
    for i in range(len(t["year"])):
        c, y = str(t["county_fips"][i]), int(t["year"][i])
        k = STRUCTURE_CLASS.get(str(t["structure"][i]), -1)
        if c not in out or y not in ys or k < 0:
            continue
        out[c]["units"][ys.index(y), k] += float(np.nan_to_num(t["u"][i]))
        out[c]["bldgs"][ys.index(y), k] += float(np.nan_to_num(t["b"][i]))
    return out


# --- shocks ---------------------------------------------------------------------------


def anova_shares(
    log_units: Mapping[str, Any], regions: Mapping[str, str]
) -> tuple[list[float], dict[str, Any]]:
    """Nested ANOVA variance shares [state, rpc, county] of the year offsets of log
    units (fips -> T values, every county the same T years). Each county is centred
    on its own mean over the years; the moments are those of a balanced-in-years
    nested design with n_r counties per RPC (unequal n_r):
      within RPC-year: E[SS_C / df_C] = s_c (T-1)/T
      between RPC in a year: E[SS_R] = (T-1) [(N - sum n_r^2 / N) s_r + (R-1) s_c]
      between years: E[var(a_y)] = s_s + s_r sum n_r^2 / N^2 + s_c / N.
    Negative components are set to 0. Fewer than two counties (or two years) cannot
    identify the shares: [0, 0, 1]."""
    keys = sorted(c for c, v in log_units.items() if np.isfinite(v).all())
    t_years = len(next(iter(log_units.values()))) if log_units else 0
    info: dict[str, Any] = {"counties_used": len(keys), "years": t_years,
                            "left_out": sorted(set(log_units) - set(keys))}  # fmt: skip
    if len(keys) < 2 or t_years < 2:
        info["reason"] = "fewer than two counties or two years: not identified"
        return [0.0, 0.0, 1.0], info
    d = np.stack([np.asarray(log_units[c], dtype=np.float64) for c in keys])
    d = d - d.mean(axis=1, keepdims=True)
    reg = np.asarray([regions.get(c, "") for c in keys], dtype=object)
    rids = sorted(set(reg))
    n_r = np.asarray([int((reg == r).sum()) for r in rids], dtype=np.float64)
    n, r_count, t = float(len(keys)), len(rids), float(t_years)
    a = d.mean(axis=0)  # (T,) state-year means
    m = np.stack([d[reg == r].mean(axis=0) for r in rids])  # (R, T)
    ss_c = sum(float(((d[reg == r] - m[i]) ** 2).sum()) for i, r in enumerate(rids))
    df_c = float((n_r - 1).sum()) * t
    s_c = ss_c / df_c * t / (t - 1) if df_c > 0 else math.nan
    ss_r = float((n_r[:, None] * (m - a) ** 2).sum())
    q = n - float((n_r**2).sum()) / n
    if r_count >= 2 and q > 0 and math.isfinite(s_c):
        s_r = max(0.0, (ss_r / (t - 1) - (r_count - 1) * s_c) / q)
    else:
        s_r = 0.0
    if not math.isfinite(s_c):
        s_c = 0.0
    v_a = float(np.var(a, ddof=1))
    s_s = max(0.0, v_a - s_r * float((n_r**2).sum()) / n**2 - s_c / n)
    s_c = max(0.0, s_c)
    tot = s_s + s_r + s_c
    info |= {"var_state": s_s, "var_rpc": s_r, "var_county": s_c, "rpcs": r_count}
    if not tot > 0:
        info["reason"] = "every component is 0: not identified"
        return [0.0, 0.0, 1.0], info
    sh = [s_s / tot, s_r / tot]
    # Rounding can leave the county share at -2e-16 when its component is 0, which
    # read_pool refuses (found by a three-county test, 2026-12-03): clamp at 0.
    return [sh[0], sh[1], max(0.0, 1.0 - sh[0] - sh[1])], info


def class_value(values: Sequence[float], weights: Sequence[float]) -> float | None:
    """D3: one class value from the counties that measured it (finite values), the
    mean weighted by their fit-year BPS buildings of the class (the plain mean when
    every weight is 0); None when no county measured it."""
    v = np.asarray(values, dtype=np.float64)
    w = np.asarray(weights, dtype=np.float64)
    ok = np.isfinite(v)
    if not ok.any():
        return None
    if (w[ok] > 0).any():
        return float((w[ok] * v[ok]).sum() / w[ok].sum())
    return float(v[ok].mean())


def pooled_sd(sds: Sequence[float], weights: Sequence[float]) -> float:
    """One shock sd: sqrt(sum w sd^2 / sum w) over counties with a finite sd and w > 0;
    one county gives its own sd unchanged."""
    s = np.asarray(sds, dtype=np.float64)
    w = np.asarray(weights, dtype=np.float64)
    if s.size == 1:
        return float(s[0])
    ok = np.isfinite(s) & (w > 0)
    if not ok.any():
        raise ValueError("no county has a finite shock sd and fit-year units")
    return math.sqrt(float((w[ok] * s[ok] ** 2).sum() / w[ok].sum()))


def beta_cap_of(f: fitted.Fitted) -> float:
    """A file's beta cap: the top of its registered sweep (fit_write.sweep_betas)."""
    if not f.alpha_draws_by_beta:
        raise ValueError(f"{f.county_fips}: the file has no beta sweep")
    return max(float(k) for k in f.alpha_draws_by_beta)


def _years(f: fitted.Fitted) -> list[int]:
    from b2p.rolling import fit_years_of

    span = fit_years_of(f)
    if span is None:
        raise ValueError(f"{f.county_fips}: no label names the fit years")
    return list(range(span[0], span[1] + 1))


def _same(files: Sequence[fitted.Fitted], name: str, get: Any) -> Any:
    first = get(files[0])
    for f in files[1:]:
        if get(f) != first:
            raise ValueError(
                f"refused: {f.county_fips} and {files[0].county_fips} differ in {name}"
            )
    return first


def _sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def pool(
    paths: Sequence[Path],
    bps: Path,
    regions: Mapping[str, str],
    *,
    protocol_path: Path = protocol.PROTOCOL,
    sha_path: Path = protocol.SHA_FILE,
    allow_planted: bool = False,
) -> Pool:
    """Measure the shared settings from the stage-1 files at paths (one per county,
    the same fit years, draws and e to beta map)."""
    rule = protocol.pool_rule(protocol_path, sha_path)
    files = [_load(p, protocol_path, sha_path, allow_planted) for p in paths]
    if not files:
        raise ValueError("pool: no fitted file given")
    counties = [f.county_fips for f in files]
    if len(set(counties)) != len(counties):
        raise ValueError(f"pool: one file per county, got {sorted(counties)}")
    years = _same(files, "fit years", _years)
    seed = _same(files, "draws_seed", lambda f: f.draws_seed)
    points = _same(files, "draws_points", lambda f: f.draws_points)
    e2b = _same(files, "e_to_beta",
                lambda f: [list(map(float, p)) for p in f.e_to_beta])  # fmt: skip
    order = np.argsort(counties)
    files = [files[i] for i in order]
    names = [Path(paths[i]).name for i in order]
    counties = sorted(counties)
    data = read_bps(bps, counties, years)
    units = {c: data[c]["units"].sum(axis=1) for c in counties}
    with np.errstate(divide="ignore"):
        logs = {c: np.where(u > 0, np.log(u), np.nan) for c, u in units.items()}
    shares, info = anova_shares(logs, regions)
    weights = [float(units[c].mean()) for c in counties]
    # D4: a county whose own sd is NOT FOUND ran stage 1 at sd 0; it is left out.
    from b2p.fit_write import OWN_SD_NOT_FOUND

    sds = [math.nan if OWN_SD_NOT_FOUND in f.notes else f.shock_sd for f in files]
    if not any(math.isfinite(x) for x in sds):
        raise ValueError(
            "refused: no fit county has its own shock sd (every one has a fit year "
            "with no target), so the shared shock sd cannot be measured"
        )
    sd = pooled_sd(sds, weights) if len(sds) > 1 else float(sds[0])
    nb_by, rho_by = _class_values(files, data)
    cap = min(beta_cap_of(f) for f in files)
    info |= {"own_shock_sd": dict(zip(counties, [f.shock_sd for f in files],
                                      strict=True)),
             "weights": dict(zip(counties, weights, strict=True)),
             "own_beta_cap": {f.county_fips: beta_cap_of(f) for f in files},
             "file_sha": {n: _sha(Path(paths[i]))
                          for n, i in zip(names, order, strict=True)}}  # fmt: skip
    if len(counties) == 1:
        shares = [0.0, 0.0, 1.0]
    if nb_by or rho_by:
        info["class_values"] = {"nb_k": nb_by, "rho_y": rho_by}
    return Pool(counties=counties, shock_sd=sd, shares=[float(x) for x in shares],
                beta_cap=float(cap), years=years, draws_seed=int(seed),
                draws_points=int(points), e_to_beta=e2b, files=names, details=info,
                protocol_sha=protocol.check(protocol_path, sha_path),
                pool_rule=rule, nb_k_by_class=nb_by,
                rho_y_by_class=rho_by)  # fmt: skip


def _class_values(
    files: Sequence[fitted.Fitted], bps: Mapping[str, Any]
) -> tuple[dict[str, float], dict[str, float]]:
    """D3: for each class some file left NaN (no fit-year cells), the class_value of
    the files that measured it; a class no file measured is left out (stage 2 then
    stores 0, labelled)."""
    tables = (
        [dict(f.nb_k) for f in files],
        [dict(f.rho_y.get("by_class", {})) for f in files],
    )
    out: list[dict[str, float]] = [{}, {}]
    for j, table in enumerate(tables):
        for i, cls in enumerate(CLASSES):
            values = [float(row.get(cls, math.nan)) for row in table]
            if all(math.isfinite(x) for x in values):
                continue
            w = [float(bps[f.county_fips]["bldgs"][:, i].sum()) for f in files]
            got = class_value(values, w)
            if got is not None:
                out[j][cls] = got
    return out[0], out[1]


def _load(path: Path, protocol_path: Path, sha_path: Path,
          allow_planted: bool) -> fitted.Fitted:  # fmt: skip
    """Load a fitted file by its path (name <fips>-<sha>.json)."""
    path = Path(path)
    fips, _, sha = path.stem.partition("-")
    return fitted.load(fips, sha, path.parent, protocol_path, sha_path,
                       allow_planted=allow_planted)  # fmt: skip


def write_pool(p: Pool, path: Path) -> Path:
    body = dataclasses.asdict(p) | {"schema": POOL_SCHEMA}
    path.write_text(json.dumps(body, indent=1, sort_keys=True, allow_nan=False) + "\n",
                    encoding="utf-8")  # fmt: skip
    return path


def read_pool(path: Path) -> Pool:
    raw = json.loads(Path(path).read_text(encoding="utf-8"))
    if raw.pop("schema", None) != POOL_SCHEMA:
        raise ValueError(f"{path}: not a pool file of schema {POOL_SCHEMA}")
    p = Pool(**raw)
    sh = p.shares
    if len(sh) != 3 or min(sh) < 0 or abs(sum(sh) - 1.0) > 1e-12:
        raise ValueError(f"{path}: shares must be 3 values >= 0 summing to 1")
    if not (math.isfinite(p.shock_sd) and p.shock_sd >= 0):
        raise ValueError(f"{path}: shock_sd must be finite and >= 0")
    if not (math.isfinite(p.beta_cap) and p.beta_cap > 0):
        raise ValueError(f"{path}: beta_cap must be finite and > 0")
    return p


# --- alpha shrinkage ------------------------------------------------------------------


def sampling_var(bldgs: Any, k: Any) -> Any:
    """The sampling variance of a cell's log rate over T fit years: (1/m + k) / T,
    m = mean annual buildings, k the NB overdispersion (var = m + k m^2; NaN: 0,
    Poisson); inf where m = 0 (no history). bldgs (T, ...), k broadcast to the rest."""
    b = np.asarray(bldgs, dtype=np.float64)
    t = b.shape[0]
    m = b.mean(axis=0)
    kk = np.where(np.isfinite(np.asarray(k, dtype=np.float64)), k, 0.0)
    with np.errstate(divide="ignore"):
        return np.where(m > 0, (1.0 / np.where(m > 0, m, 1.0) + kk) / t, np.inf)


def between_variance(direct: Any, sampling_var: Any) -> float:
    """tau2 by precision-weighted moments (DerSimonian-Laird): max(0, (Q - (k - 1)) /
    (sum w - sum w^2 / sum w)), w = 1 / sampling variance, Q = sum w (d - weighted
    mean)^2, over cells with data; NaN with fewer than two. With equal variances it
    is the b2p.sales moment estimate; unlike it, one county with little history
    (a large variance) cannot hide the spread of the others."""
    d = np.asarray(direct, dtype=np.float64)
    v = np.asarray(sampling_var, dtype=np.float64)
    has = np.isfinite(d) & np.isfinite(v) & (v > 0)
    k = int(np.count_nonzero(has))
    if k < 2:
        return float("nan")
    w = 1.0 / v[has]
    x = d[has]
    sw = float(w.sum())
    mean = float((w * x).sum()) / sw
    q = float((w * (x - mean) ** 2).sum())
    den = sw - float((w**2).sum()) / sw
    return max(0.0, (q - (k - 1)) / den) if den > 0 else float("nan")


def _mean_var(x: Any) -> tuple[Any, Any, Any]:
    """Mean, sample variance (ddof 1) and count over axis 0 of the finite values of
    x; NaN where there are too few (no empty-slice warnings)."""
    fin = np.isfinite(x)
    n = fin.sum(axis=0)
    s = np.where(fin, x, 0.0).sum(axis=0)
    mean = np.divide(s, n, out=np.full(n.shape, np.nan), where=n > 0)
    dev = np.where(fin, x - np.where(n > 0, mean, 0.0), 0.0)
    var = np.divide((dev**2).sum(axis=0), n - 1, out=np.full(n.shape, np.nan),
                    where=n >= 2)  # fmt: skip
    return mean, var, n


def shrink_cells(
    alpha: Any, var: Any, county_rpc: Sequence[str], fit: Any = None
) -> tuple[Any, Any]:
    """Shrink alpha (counties, draws, classes) county to RPC to state, per draw and
    class; var (counties, classes) is each county cell's sampling variance (inf: no
    history). The RPC cell is the mean of its counties' alphas with history, its
    variance their spread / n (inf with fewer than two); the state cell is the mean
    over counties with history. A zero-history cell (alpha -inf or var inf) takes the
    RPC value, or keeps -inf when no level has history; an unfit cell (NaN) stays
    NaN and is left out of the means. Returns (alpha, weight on the prior).

    fit (counties,) bool, Step 2 session D (leave-county-out, leave-region-out;
    protocol validation_rule): only these counties estimate the RPC and state cells
    and both between variances; the others are shrunk toward them with their own
    direct value and variance, as a held-out county. A held-out RPC (no fit county)
    takes the state cell as its prior. None: every county (the pooled fit)."""
    a = np.asarray(alpha, dtype=np.float64)
    v = np.broadcast_to(np.asarray(var, dtype=np.float64)[:, None, :], a.shape)
    reg = np.asarray(county_rpc, dtype=object)
    has = np.isfinite(a) & np.isfinite(v)
    d = np.where(has, a, np.nan)
    vv = np.where(has, v, np.inf)
    if fit is None:
        de, ve = d, vv  # the pooled fit: unchanged arrays
    else:
        m = np.asarray(fit, dtype=bool).reshape((-1,) + (1,) * (a.ndim - 1))
        if m.shape[0] != a.shape[0] or not m.any():
            raise ValueError("shrink: fit must mark one or more of the counties")
        de, ve = np.where(m, d, np.nan), np.where(m, vv, np.inf)
    rids = sorted(set(reg))
    state = _mean_var(de)[0]  # (draws, classes)
    rpc_d = np.full((len(rids),) + a.shape[1:], np.nan)
    rpc_v = np.full_like(rpc_d, np.inf)
    for i, r in enumerate(rids):
        mean, spread, n = _mean_var(de[reg == r])
        rpc_d[i] = mean
        rpc_v[i] = np.where(n >= 2, spread / np.maximum(n, 1), np.inf)
    rpc_est = np.empty_like(rpc_d)
    for idx in np.ndindex(a.shape[1:]):
        sl = (slice(None),) + idx
        tau = between_variance(rpc_d[sl], rpc_v[sl])
        prior_s = np.full(len(rids), state[idx])
        rpc_est[sl] = shrink(rpc_d[sl], rpc_v[sl], prior_s, tau)[0]
    pos = np.asarray([rids.index(r) for r in reg])
    prior = rpc_est[pos]
    out = np.empty_like(a)
    w = np.empty_like(a)
    for idx in np.ndindex(a.shape[1:]):
        sl = (slice(None),) + idx
        tau = between_variance(de[sl], ve[sl])
        out[sl], w[sl] = shrink(d[sl], vv[sl], prior[sl], tau)
    # unfit stays unfit; a cell with no history and no prior keeps its value (-inf)
    out = np.where(np.isnan(a), np.nan, out)
    keep = ~has & ~np.isnan(a) & np.isnan(out)
    out = np.where(keep, a, out)
    w = np.where(np.isnan(a), 0.0, np.where(keep, 0.0, w))
    return out, w


def _var_of(f: fitted.Fitted, bldgs: Any) -> Any:
    """(classes,) sampling variances of a county's cells and of its pooled 2-4 cell
    (returned as (per-class, pooled 2-4, smooth columns))."""
    k = np.asarray([f.nb_k[c] for c in CLASSES], dtype=np.float64)
    per = sampling_var(bldgs, k)
    b24 = np.asarray(bldgs)[:, TWO] + np.asarray(bldgs)[:, THREE_FOUR]
    pair = k[[TWO, THREE_FOUR]]
    k24 = float(pair[np.isfinite(pair)].max()) if np.isfinite(pair).any() else 0.0
    v24 = float(sampling_var(b24[:, None], np.asarray([k24]))[0])
    sm = per.copy()
    sm[TWO] = v24
    sm[THREE_FOUR] = np.inf
    return per, v24, sm


def _sweeps(f: fitted.Fitted) -> tuple[dict[str, Any], dict[str, Any], dict[str, Any]]:
    """The three per-beta alpha tables of a real file (a planted file may lack them)."""
    a, p, s = f.alpha_draws_by_beta, f.alpha_pooled_2_4_by_beta, f.alpha_smooth_by_beta
    if a is None or p is None or s is None:
        raise ValueError(f"shrink: {f.county_fips} has no beta sweep tables")
    return a, p, s


def shrink_files(
    files: Sequence[fitted.Fitted],
    pool_: Pool,
    bps: Path,
    regions: Mapping[str, str],
    unshrunk_names: Sequence[str],
    held_out: Sequence[str] = (),
) -> tuple[list[fitted.Fitted], dict[str, Any]]:
    """The stage-2 files of every pooled county with alpha shrunk (SHRINK_LABEL) in
    alpha_draws and every beta of alpha_draws_by_beta, alpha_pooled_2_4_by_beta and
    alpha_smooth_by_beta. One county: returned unchanged.

    held_out (Step 2 E, a validation fold): those counties' files were refitted under
    the pool held out of it (fit_write.build held_out); only the pool's counties
    estimate the RPC and state cells (shrink_cells fit mask, session D)."""
    files = sorted(files, key=lambda f: f.county_fips)
    counties = [f.county_fips for f in files]
    out_ = sorted(held_out)
    if set(out_) & set(pool_.counties) or counties != sorted([*pool_.counties, *out_]):
        raise ValueError(f"shrink: the files {counties} are not the pool's counties "
                         f"{pool_.counties} and the held-out {out_}")  # fmt: skip
    for f in files:
        want = sorted({*pool_.counties, f.county_fips})
        fc = pool_.counties if f.county_fips not in out_ else want
        if (f.shock_sd, list(f.shock_shares), f.fit_counties) != (
            pool_.shock_sd,
            pool_.shares,
            fc,
        ):
            raise ValueError(f"shrink: {f.county_fips} was not refitted under the pool")
    fit = [c not in out_ for c in counties] if out_ else None
    if len(files) == 1:
        return list(files), {"shrunk": False, "reason": "one county"}
    keys = _same(files, "sweep betas", lambda f: list(f.alpha_draws_by_beta or {}))
    data = read_bps(bps, counties, pool_.years)
    rpc = [regions.get(c, "") for c in counties]
    vs = [_var_of(f, data[f.county_fips]["bldgs"]) for f in files]
    per = np.stack([v[0] for v in vs])
    v24 = np.asarray([v[1] for v in vs])[:, None]
    sm = np.stack([v[2] for v in vs])
    by: dict[str, Any] = {}
    pooled: dict[str, Any] = {}
    smooth: dict[str, Any] = {}
    w_mean: dict[str, Any] = {}
    sweeps = [_sweeps(f) for f in files]
    for k in keys:
        a = np.stack([np.asarray(w3[0][k][f.county_fips])
                      for f, w3 in zip(files, sweeps, strict=True)])  # fmt: skip
        by[k] = shrink_cells(a, per, rpc, fit)[0]
        p = np.stack(
            [
                np.asarray(w3[1][k][f.county_fips])
                for f, w3 in zip(files, sweeps, strict=True)
            ]
        )[:, :, None]
        pooled[k] = shrink_cells(p, v24, rpc, fit)[0][:, :, 0]
        s = np.stack([np.asarray(w3[2][k][f.county_fips])
                      for f, w3 in zip(files, sweeps, strict=True)])  # fmt: skip
        smooth[k], ws = shrink_cells(s, sm, rpc, fit)
        w_mean[k] = {c: [float(x) for x in ws[i].mean(axis=0)]
                     for i, c in enumerate(counties)}  # fmt: skip
    out = []
    zero = keys[0]
    for i, f in enumerate(files):
        c = f.county_fips
        rows = by[zero][i]
        mean0 = _mean_var(np.where(np.isfinite(rows), rows, np.nan))[0]
        notes = dict(f.notes) | {
            "alpha_shrink": SHRINK_LABEL,
            "unshrunk_file": unshrunk_names[i],
            "shrink_weight_smooth_beta0": json.dumps(w_mean[zero][c]),
        }
        out.append(dataclasses.replace(
            f,
            alpha={c: {k: float(mean0[j]) for j, k in enumerate(CLASSES)}},
            alpha_draws={c: by[zero][i].tolist()},
            alpha_draws_by_beta={k: {c: by[k][i].tolist()} for k in keys},
            alpha_pooled_2_4_by_beta={k: {c: pooled[k][i].tolist()} for k in keys},
            alpha_smooth_by_beta={k: {c: smooth[k][i].tolist()} for k in keys},
            labels=[*f.labels, "alpha shrunk county to RPC to state (pool_rule)"],
            notes=notes,
        ))  # fmt: skip
    return out, {"shrunk": True, "weights_smooth_beta0": w_mean[zero]}


# --- command line ---------------------------------------------------------------------


def _bps_default() -> Path:
    from b2p.download import data_dir

    return data_dir() / "current" / "permits-bps" / "permits-bps.parquet"


def _regions() -> dict[str, str]:
    from b2p import states

    return dict(states.active().county_region)


def statewide_gate(counties: Sequence[str]) -> None:
    """Alachua only off the statewide server (rule A3), as every fetch and fit."""
    from b2p import fetch_scope

    if set(counties) != {"12001"} and not fetch_scope.statewide():
        raise ValueError(
            "the pooled fit keeps Alachua only on this machine (rule A3); other "
            "counties need B2P_STATEWIDE=1 on the statewide server"
        )


def cli_pool(args: Any) -> int:
    """b2p fit pool: the shared settings of the stage-1 files, written to --out."""
    paths = [Path(p) for p in args.files]
    statewide_gate([p.stem.partition("-")[0] for p in paths])
    p = pool(paths, Path(args.bps) if args.bps else _bps_default(), _regions())
    out = write_pool(p, Path(args.out))
    print(json.dumps({"pool": str(out), "counties": len(p.counties),
                      "shock_sd": p.shock_sd, "shares": p.shares,
                      "beta_cap": p.beta_cap}, indent=1))  # fmt: skip
    return 0


def cli_shrink(args: Any) -> int:
    """b2p fit shrink: the stage-2 files with alpha shrunk, written to --out."""
    p = read_pool(Path(args.pool))
    statewide_gate(p.counties)
    paths = [Path(x) for x in args.files]
    files = [_load(x, protocol.PROTOCOL, protocol.SHA_FILE, False) for x in paths]
    names = {f.county_fips: x.name for f, x in zip(files, paths, strict=True)}
    shrunk, info = shrink_files(files, p, Path(args.bps) if args.bps else
                                _bps_default(), _regions(),
                                [names[c] for c in sorted(names)])  # fmt: skip
    folder = Path(args.out) if args.out else fitted.FITTED
    written = [str(fitted.write(f, folder)) for f in shrunk]
    print(json.dumps({"files": written, "shrunk": info["shrunk"]}, indent=1))
    return 0
