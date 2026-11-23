"""Tests of the live slider bench by scope (bench/live_scope.py). Session V25 wrote
them before the code (B10 bench "live p95 Alachua / RPC / synthetic statewide", lead
item 2026-11-22): the scopes name the right counties, a planted run of the RPC scope
on the synthetic replica store is built and timed, and the output is stamped
synthetic and not judged. Every number is planted, never real.
"""

from pathlib import Path

import pytest
from b2p import states
from b2p.public import COUNTY_FIPS

from bench import live_scope


def test_the_scopes_name_alachua_its_region_and_the_state() -> None:
    assert live_scope.scope_counties("county") == [11]
    region = states.active().county_region
    rpc = live_scope.scope_counties("rpc")
    assert 11 in rpc and len(rpc) > 1
    assert {region[COUNTY_FIPS[c]] for c in rpc} == {region["12001"]}
    assert len(live_scope.scope_counties("state")) == 67
    with pytest.raises(ValueError, match="scope"):
        live_scope.scope_counties("nation")


def test_the_rpc_scope_is_built_and_timed_on_the_synthetic_store(
    tmp_path: Path,
) -> None:
    out = live_scope.measure_scope(tmp_path / "work", "rpc", repeats=1, reads=4)
    assert out["scope"] == "rpc" and out["counties"] == len(
        live_scope.scope_counties("rpc")
    )
    assert out["synthetic"] is True and out["judged"] is False
    assert "synthetic" in out["label"]
    assert out["live_evaluate"]["n"] > 0
    assert out["run_wall_s"] > 0
