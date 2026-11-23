"""Tests of the live worker memory bench (bench/live_rss.py). Session V25 wrote them
before the code (B10 bench "decoded RSS of the live worker in the 8 GB sum", D-2.5,
FI-34): the peak is checked against the live cap and counted in the D-2.5 sum, the
sampler sees a planted handler's memory, and every number is labelled not judged.
"""

import pytest
from b2p.budget import API_BYTES, LIVE_BYTES, MEMORY_CAP_BYTES, RUN_SHARE_BYTES

from bench import live_rss

MB = 1 << 20


def test_the_summary_counts_the_peak_in_the_d25_sum() -> None:
    out = live_rss.summarize([100 * MB, 300 * MB, 200 * MB], idle=90 * MB, load=3.0)
    assert out["peak_bytes"] == 300 * MB and out["idle_bytes"] == 90 * MB
    assert out["peak_mb"] == 300.0
    assert out["within_live_cap"] is True
    assert out["d25_sum_bytes"] == RUN_SHARE_BYTES + API_BYTES + 300 * MB
    assert out["d25_within"] is True
    assert out["judged"] is False and out["load_1m"] == 3.0
    over = live_rss.summarize([LIVE_BYTES + 1], idle=0, load=0.0)
    assert over["within_live_cap"] is False
    assert over["d25_sum_bytes"] > MEMORY_CAP_BYTES and over["d25_within"] is False


@pytest.mark.parametrize("bad", [[], [-1], [0]])
def test_the_summary_refuses_samples_that_are_not_memory(bad: list[int]) -> None:
    with pytest.raises(ValueError):
        live_rss.summarize(bad, idle=0, load=0.0)


GROW = """
_kept = []
def h_grow(args):
    _kept.append(bytearray(args["mb"] << 20))
    for i in range(0, len(_kept[-1]), 4096):
        _kept[-1][i] = 1
    import time
    time.sleep(0.3)
    return "ok"
HANDLERS["grow"] = h_grow
"""


def test_the_sampler_sees_the_workers_memory_while_it_serves() -> None:
    from b2p_api import live, supervisor

    worker = live.LiveWorker(
        supervisor.child_env(), handlers=GROW, time_limit_s=30.0, mem_cap_mb=1024
    )
    try:
        idle, peak, answered = live_rss.sample(
            worker, [("grow", {"mb": 64}), ("nope", {})], every_s=0.01
        )
    finally:
        worker.close()
    assert idle > 0 and peak >= idle + 48 * MB, (idle, peak)
    assert answered == 1, "a refused request is not counted"
