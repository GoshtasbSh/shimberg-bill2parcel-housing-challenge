# These tests check COMPLETENESS-WORKLIST row 2 (D-3.18, D-3.4): each county's coverage
# tier is computed at run time from the shares z, f and p of its residential parcels
# (zoning dimensions, impact fees and parking from the jurisdiction's own code) with
# the 0.80 / 0.20 cuts registered in protocol.yaml. Session V26-sobol made them
# (tests first); every number is planted, never real.
# ruff: noqa: F811 (pytest fixtures imported from test_v21_run_v2 are parameters)
import json
import math
from pathlib import Path

import numpy as np
import pytest
from b2p import aggregate, pipeline
from b2p.aggregate import CountyFlags, Shares
from b2p.scenario import CITATION, NOT_FOUND, PROXY
from b2p.store import COUNTY_FIPS
from test_v21_run_v2 import (  # noqa: F401 (pytest fixtures)
    _class_baseline,
    _fitted_paths,
    assumptions,
    data,
    reg,
    run,
    sha,
)

CUTS = (0.80, 0.20)


@pytest.mark.parametrize(
    ("z", "f", "p", "tier"),
    [
        (0.80, 0.80, 0.80, "tier_1"),
        (1.0, 1.0, 0.79, "tier_2"),  # z >= 0.20
        (0.0, 0.80, 0.0, "tier_2"),  # fees alone (FI-32: z = 0, still tier 2)
        (0.20, 0.0, 0.0, "tier_2"),
        (0.19, 0.79, 1.0, "tier_3"),
        (0.0, 0.0, 0.0, "tier_3"),
    ],
)
def test_the_tier_ladder_follows_d_3_18(
    z: float, f: float, p: float, tier: str
) -> None:
    assert aggregate.tier_of(Shares(z=z, f=f, p=p), CUTS) == tier


@pytest.mark.parametrize("bad", [-0.01, 1.01, math.nan])
def test_a_share_outside_0_1_is_refused(bad: float) -> None:
    with pytest.raises(ValueError, match="share"):
        Shares(z=bad, f=0.5, p=0.5)


def test_the_cuts_come_from_protocol_yaml() -> None:
    assert aggregate.coverage_cuts() == CUTS


def test_a_county_tier_reads_its_shares() -> None:
    s = Shares(z=0.9, f=0.9, p=0.9)
    assert aggregate.coverage_tier(CountyFlags(None, True, 10, s), CUTS) == "tier_1"
    assert aggregate.coverage_tier(CountyFlags("none", True, 10, s), CUTS) == "excluded"
    # a run written before the shares existed: no tier is guessed
    assert aggregate.coverage_tier(CountyFlags(None, True, 10), CUTS) == "not_computed"


def test_coverage_counts_count_residential_parcels_per_county() -> None:
    c, px, nf = CITATION, PROXY, NOT_FOUND
    co_no = np.array([11, 11, 11, 11, 12, 12])
    resid = np.array([True, True, True, False, True, True])
    zoning = [
        np.array([c, c, px, c, c, nf], np.int8),  # parcel 2 PROXY, parcel 5 NOT FOUND
        np.array([c, c, c, c, c, c], np.int8),
    ]
    parking = np.array([c, nf, c, c, px, c], np.int8)
    fees = np.array([True, False, True, True, True, True])
    got = pipeline.coverage_counts(zoning, parking, fees, co_no, resid, [11, 12, 13])
    core = {
        k: {n: v[n] for n in ("residential", "z", "f", "p")} for k, v in got.items()
    }
    assert core == {
        "11": {"residential": 3, "z": 2, "f": 2, "p": 2},
        "12": {"residential": 2, "z": 1, "f": 2, "p": 1},
        "13": {"residential": 0, "z": 0, "f": 0, "p": 0},
    }
    # lead 2026-11-23: z and p auditable from the counts by source kind
    assert got["11"]["parking_kinds"] == {"citation": 2, "NOT FOUND": 1}
    assert got["12"]["parking_kinds"] == {"citation": 1, "PROXY": 1}
    assert got["11"]["zoning_patterns"] == {
        "citation|citation": 2,
        "PROXY|citation": 1,
    }
    assert got["12"]["zoning_patterns"] == {
        "citation|citation": 1,
        "NOT FOUND|citation": 1,
    }
    assert got["13"]["zoning_patterns"] == {} and got["13"]["parking_kinds"] == {}
    shares = aggregate.shares_of(got["11"])
    assert shares == Shares(z=2 / 3, f=2 / 3, p=2 / 3)
    assert aggregate.shares_of(got["13"]) is None  # no residential parcel: no share


def test_a_run_writes_each_county_tier_with_its_shares(run: Path) -> None:
    (det,) = (run / "deterministic").iterdir()
    counts = json.loads((det / "run.json").read_text(encoding="utf-8"))
    counts = counts["coverage_counts"]
    rows = json.loads((run / "counties.json").read_text(encoding="utf-8"))
    assert rows
    for r in rows:
        if r["no_estimate_reason"] is not None:
            assert r["coverage_tier"] == "excluded"
            continue
        co = {v: k for k, v in COUNTY_FIPS.items()}[r["county_fips"]]
        n = counts[str(co)]
        shares = aggregate.shares_of(n)
        assert shares is not None
        want = {"z": shares.z, "f": shares.f, "p": shares.p}
        assert r["coverage_shares"] == pytest.approx(want, rel=1e-11)  # 12 digits
        assert r["coverage_tier"] == aggregate.tier_of(shares, CUTS)
        assert r["coverage_tier"] != "not_computed"


def test_z_and_p_recount_from_the_kind_counts(run: Path) -> None:
    """An auditor recounts z from the all-citation patterns and p from the parking
    citations, and the marginals of the patterns match the residential count."""
    (det,) = (run / "deterministic").iterdir()
    counts = json.loads((det / "run.json").read_text(encoding="utf-8"))
    for c in counts["coverage_counts"].values():
        pats = c["zoning_patterns"]
        assert sum(pats.values()) == c["residential"]
        full = "|".join(["citation"] * len(pipeline.COVERAGE_ZONING_FIELDS))
        assert pats.get(full, 0) == c["z"]
        assert sum(c["parking_kinds"].values()) == c["residential"]
        assert c["parking_kinds"].get("citation", 0) == c["p"]
        assert c["zoning_fields"] == list(pipeline.COVERAGE_ZONING_FIELDS)
