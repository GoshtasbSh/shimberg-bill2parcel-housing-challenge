"""This test walks the whole statewide fit and validation chain on the clearly
synthetic three-county folder of synth_chain (Step 2 session E, team lead
2026-11-28: ready for any county as for Alachua, no statewide run). Counties 12 and
14 take their zoning through the zoning-map join from a data collector table; the
default switches run (not_found_as_missing_input true). 12001 and 12007 go through
fit years, stage 1, pool, stage 2, shrink, a 2.x run, the 2018 rolling backtest and
leave-county-out folds with held-out refits; 12003 (single-family permits only)
fits stage 1 with its 2-units NB k NOT FOUND (NaN, D3, team lead 2026-12-03) and
takes the pool's value at stage 2. B2P_STATEWIDE=1 is set by monkeypatch only.
"""

from __future__ import annotations

import json
import math
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import duckdb
import pytest

REPO = Path(__file__).resolve().parents[2]
PLACES = REPO / "data" / "current" / "places-census" / "places-census.parquet"
YEARS = (2016, 2017)
FIT = ("12001", "12007")
CO = {"12001": 11, "12003": 12, "12007": 14}

pytestmark = pytest.mark.skipif(
    not PLACES.is_file(),
    reason="Alachua's baseline needs the places-census layer (read only)",
)


@pytest.fixture(scope="module")
def chain(tmp_path_factory: pytest.TempPathFactory) -> Iterator[dict[str, Any]]:
    """Run the chain once; every test reads its results."""
    from b2p import (
        fit_pool,
        fit_write,
        fit_year,
        fitted,
        folds,
        moran,
        pipeline,
        rolling,
        runs,
        states,
    )
    from synth_chain import (
        COUNTIES,
        build_chain,
        make_layers,
        plant_baseline,
        write_assumptions,
    )  # fmt: skip

    root = tmp_path_factory.mktemp("chain")
    out: dict[str, Any] = {"root": root}
    with pytest.MonkeyPatch.context() as mp:
        mp.setenv("B2P_STATEWIDE", "1")
        layers = make_layers(root)
        mp.setenv("B2P_LAYERS_DIR", str(layers))
        data, lock = build_chain(root)
        mp.setenv("B2P_DATA_DIR", str(data))
        mp.setenv("B2P_DATA_LOCK", str(lock))
        out["baseline"] = plant_baseline(data, layers)
        a = write_assumptions(root / "a.yaml")
        mp.setattr(pipeline, "ASSUMPTIONS", a)
        mp.setattr(fit_write, "ASSUMPTIONS", a)
        folder = root / "fitted"
        load = fitted.load
        mp.setattr(fitted, "load",
                   lambda c, s, f=folder, *x, **k: load(c, s, f, *x, **k))  # fmt: skip
        mp.setattr(runs, "FITTED_DIR", folder)
        specs: dict[str, dict[str, list[str]]] = {}
        stores: dict[tuple[int, int], Any] = {}
        for co, fips in COUNTIES.items():
            specs[fips] = {}
            for y in YEARS:
                b = fit_year.build(y, data, lock, root / f"fy-{co}-{y}", co_no=co)
                rp = fit_year.run_pair(b, ["adu-benchmark"], root / f"runs-{co}-{y}")
                specs[fips][str(y)] = [str(rp.base_run), str(rp.plus_run), str(b.data)]
                stores[(co, y)] = rp
        out["stores"] = stores
        refused: dict[str, str] = {}
        s1: dict[str, Path] = {}
        for fips in COUNTIES.values():
            try:
                f, info = fit_write.build(specs[fips], YEARS, fips)
            except ValueError as err:
                refused[fips] = str(err)
                continue
            s1[fips] = fitted.write(f, folder / "stage1")
            out.setdefault("stage1", {})[fips] = (f, info)
        out["refused"] = refused
        bps = data / "current" / "permits-bps" / "permits-bps.parquet"
        regions = dict(states.active().county_region)
        # D3 (team lead 2026-12-03): a pool of all three gives 12003 its class value
        every = fit_pool.pool([s1[c] for c in sorted(s1)], bps, regions)
        out["pool_all"] = every
        out["small_s2"] = fit_write.build(specs["12003"], YEARS, "12003", every)[0]
        pool = fit_pool.pool([s1[c] for c in FIT], bps, regions)
        out["pool"] = pool
        s2 = [fit_write.build(specs[c], YEARS, c, pool)[0] for c in FIT]
        shrunk, out["shrink"] = fit_pool.shrink_files(
            s2, pool, bps, regions, [f"{c}-s2" for c in FIT])  # fmt: skip
        shas = {f.county_fips: fitted.write(f, folder).stem.split("-", 1)[1]
                for f in shrunk}  # fmt: skip
        out["shrunk"] = shrunk
        v2 = REPO / "assumptions" / "fl-2026q3-v2.yaml"
        run = runs.run_simulation([CO[c] for c in FIT], ["adu-benchmark"],
                                  root / "runs2x", data=data, assumptions=v2,
                                  fitted=shas)  # fmt: skip
        out["run2x"] = json.loads((run / "state.json").read_text(encoding="utf-8"))

        def backtest(c: str, sha: str, work: Path) -> dict[str, Any]:
            basis = runs.origin_ceiling_bases(data, [c], 2018, lock=lock).get(c)
            # the synthetic BEBR table has no bulletin layout: the store's ceiling
            ceil = basis.annual if basis else runs.read_ceilings(data, [c])[c]
            counts = rolling.read_counts(
                bps, c, range(2018 - rolling.PERSISTENCE_YEARS, 2019))  # fmt: skip
            fc = rolling.origin_forecaster(
                src=data, src_lock=lock, work=work, fitted_sha={2018: sha},
                ceilings={2018: ceil}, assumptions=v2, county=c)  # fmt: skip
            return rolling.run([2018], fc, counts)

        out["rolling"] = {c: backtest(c, shas[c], root / f"roll-{c}") for c in FIT}
        plan = folds.plan("county", list(FIT), regions, {c: 40 for c in FIT})
        folds.check_cover(plan, list(FIT))
        fold_pools = folds.pool_folds(plan, s1, bps, regions)
        held: dict[str, Any] = {}

        def refit(fold: Any) -> dict[str, Any]:
            p = fold_pools[fold.id]
            files = [fit_write.build(specs[c], YEARS, c, p)[0] for c in fold.train]
            files += [fit_write.build(specs[c], YEARS, c, p, held_out=True)[0]
                      for c in fold.held_out]  # fmt: skip
            names = [f"{f.county_fips}-fold" for f in
                     sorted(files, key=lambda f: f.county_fips)]  # fmt: skip
            got, _ = fit_pool.shrink_files(files, p, bps, regions, names,
                                           held_out=list(fold.held_out))  # fmt: skip
            res = {}
            for f in got:
                if f.county_fips in fold.held_out:
                    held[f.county_fips] = f
                    sha = fitted.write(f, folder).stem.split("-", 1)[1]
                    res[f.county_fips] = backtest(f.county_fips, sha,
                                                  root / f"fold-{fold.id}")  # fmt: skip
            return res

        cty = moran.read_counties()
        out["folds"] = folds.run_folds(plan, refit, queen=moran.queen(cty),
                                       knn=moran.knn(cty))  # fmt: skip
        out["held"] = held
        yield out


def test_the_baseline_holds_the_collector_counties(chain: dict[str, Any]) -> None:
    from b2p import scenario

    table = scenario.load_baseline(chain["baseline"])
    ids = {j.id for j in table.jurisdictions}
    assert {"12-12003:01", "14-12007:01", "11-0100"} <= ids
    rows = {(r.jurisdiction, r.district) for r in table.rows}
    assert ("14-12007:01", "RMF-12") in rows and ("14-12007:01", "RSF-1") in rows


def test_county_14_lots_take_their_own_districts(chain: dict[str, Any]) -> None:
    rp = chain["stores"][(14, 2016)]
    opts = Path(rp.base_run) / "adu-benchmark" / "options.parquet"
    con = duckdb.connect()
    got = dict(con.execute(
        "SELECT parcel_id, status_today FROM read_parquet(?) "
        "WHERE option = 'small_apartments' AND parcel_id IN "
        "('SYN-14007', 'SYN-14009', 'SYN-14010', 'SYN-14014', 'SYN-14019')",
        [str(opts)]).fetchall())  # fmt: skip
    # RSF-1 (7, 9, 10) does not permit apartments; RMF-12 (14 to 19) does
    assert got == {"SYN-14007": "not_allowed", "SYN-14009": "not_allowed",
                   "SYN-14010": "not_allowed", "SYN-14014": "eligible",
                   "SYN-14019": "eligible"}  # fmt: skip
    why = con.execute(
        "SELECT reason FROM read_parquet(?) WHERE option = "
        "'small_apartments' AND parcel_id = 'SYN-14007'",
        [str(opts)],
    ).fetchone()
    assert why is not None and "Sec. 9.9 (synthetic)" in why[0]


def test_stage_one_fits_every_county_and_marks_a_class_with_no_cells(
    chain: dict[str, Any],
) -> None:
    assert set(chain["stage1"]) == {*FIT, "12003"} and not chain["refused"]
    for _, info in chain["stage1"].values():
        assert math.isfinite(info["shock_sd"]) and info["atoms_kept"] > 0
    small, _ = chain["stage1"]["12003"]
    assert math.isnan(small.nb_k["2-units"])  # D3: NOT FOUND at stage 1
    assert any("stored NaN at stage 1" in x for x in small.labels)
    for c in FIT:
        assert all(math.isfinite(v) for v in chain["stage1"][c][0].nb_k.values())


def test_stage_two_gives_the_small_county_the_pools_class_value(
    chain: dict[str, Any],
) -> None:
    pool, f = chain["pool_all"], chain["small_s2"]
    assert pool.counties == ["12001", "12003", "12007"]
    assert "2-units" in pool.nb_k_by_class
    assert f.nb_k["2-units"] == pool.nb_k_by_class["2-units"]
    assert any("the pool's value" in x for x in f.labels)


def test_pool_stage_two_and_shrink_run(chain: dict[str, Any]) -> None:
    p = chain["pool"]
    assert p.counties == list(FIT) and math.isfinite(p.shock_sd)
    assert chain["shrink"]["shrunk"] is True
    assert all(f.fit_counties == list(FIT) for f in chain["shrunk"])


def test_the_two_county_run_and_backtests_complete(chain: dict[str, Any]) -> None:
    funnel = {s["name"]: s["count"] for s in chain["run2x"][0]["funnel"]}
    assert funnel["all parcels"] == 80
    for c in FIT:
        origin = chain["rolling"][c]["origins"][0]
        assert origin["origin"] == 2018 and origin["run"] is True


def test_folds_refit_each_held_out_county_and_score(chain: dict[str, Any]) -> None:
    res = chain["folds"]
    assert [f["id"] for f in res["folds"]] == list(FIT)
    assert res["coverage"]["cells"] == 8
    for c, f in chain["held"].items():
        assert f.fit_counties == list(FIT)
        assert json.loads(f.notes["held_out_of_pool"]) == [x for x in FIT if x != c]
        assert any(x.startswith("held out of the pool") for x in f.labels)
