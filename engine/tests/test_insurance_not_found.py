"""These tests check the per-county NOT FOUND insurance label (Step 2 session C, the
V14b follow-up in STATUS): b2p.insurance.not_found_parts names each wired source a
county lacks (an NFIP group, the OIR row), run.json's insurance block carries it only
when a county has one, and those parcels stay not computed (V20-overlap). Every
number is synthetic.
"""

import datetime as dt

import numpy as np
from b2p import insurance as ins
from b2p import pipeline

FULL = {"single_family": ins.GroupStat(3, 900.0, 3.0),
        "multi_unit": ins.GroupStat(2, 400.0, 2.0)}  # fmt: skip


def _inputs() -> ins.InsuranceInputs:
    nfip = {"12001": FULL, "12003": {"single_family": FULL["single_family"]}}
    return ins.InsuranceInputs(nfip=nfip, as_of=dt.date(2026, 11, 1),
                               wind={"12001": 2500.0, "12003": 2100.0})  # fmt: skip


def test_a_county_with_every_part_found_is_left_out() -> None:
    assert ins.not_found_parts(_inputs(), ["12001"]) == {}
    assert ins.not_found_parts(None, ["12001"]) == {}


def test_each_missing_part_is_named_per_county() -> None:
    got = ins.not_found_parts(_inputs(), ["12001", "12003", "12005"])
    assert sorted(got) == ["12003", "12005"]
    assert got["12003"] == [
        "flood insurance NOT FOUND: no NFIP policy for multi_unit options in this "
        "county; those options are not computed"
    ]
    assert len(got["12005"]) == 3 and "no OIR premium row" in got["12005"][2]


def test_the_missing_parcels_are_not_computed() -> None:
    terms = ins.per_parcel(_inputs(), np.array(["12001", "12003", "12005"]),
                           ["single_family_detached", "duplex"])  # fmt: skip
    assert terms is not None
    assert terms["duplex"].found.tolist() == [True, False, False]
    assert terms["single_family_detached"].found.tolist() == [True, True, False]


def test_run_json_carries_the_label_only_when_needed() -> None:
    params = {"wind_insurance_multiplier": 1.0}
    alone = pipeline.insurance_report(_inputs(), params, None, ["12001"])
    assert "not_found" not in alone
    assert alone == pipeline.insurance_report(_inputs(), params, None)
    both = pipeline.insurance_report(_inputs(), params, None, ["12001", "12003"])
    assert list(both["not_found"]) == ["12003"]
