# These tests check the per-1,000 denominator of the ARCH-20 map: a county's
# residential parcels are the parcels whose DOR use code is in the assumption set's
# residential_use_codes (the FDOR "Residential" heading, AR9), never the union of the
# housing options' base codes. Session V29 made them; every parcel is synthetic.
import numpy as np
import pyarrow as pa
import pytest
from b2p.assumptions import load_assumptions
from b2p.pipeline import residential_parcels
from b2p.scenario import setting_values
from test_engine_settings import DEFAULT_SET, with_value

AR9 = ("000", "001", "002", "004", "005", "006", "007", "008", "009")


def test_the_default_set_lists_the_fdor_residential_codes() -> None:
    values = setting_values(load_assumptions(DEFAULT_SET))
    assert values["residential_use_codes"] == AR9


def test_condo_and_common_element_parcels_count_as_residential() -> None:
    codes = ["001", "004", "009", "003", "010", None, "005", "006", "007"]
    parcels = pa.table({"use_code": pa.array(codes, pa.string())})
    co_no = np.array([11, 11, 11, 11, 11, 11, 54, 54, 54], dtype=np.int64)
    got = residential_parcels(parcels, co_no, [11, 54], AR9)
    # 003 (multi-family 10 units or more, under Commercial), 010 and a null are out.
    assert got == {"11": 3, "54": 3}


def test_a_county_with_no_parcels_counts_zero() -> None:
    parcels = pa.table({"use_code": pa.array(["001"], pa.string())})
    got = residential_parcels(parcels, np.array([11], dtype=np.int64), [11, 54], AR9)
    assert got == {"11": 1, "54": 0}


def test_the_residential_codes_are_editable_and_checked() -> None:
    values = setting_values(with_value("residential_use_codes", [1, 4]))
    assert values["residential_use_codes"] == ("001", "004")
    with pytest.raises(ValueError, match="residential_use_codes"):
        setting_values(with_value("residential_use_codes", [1.5]))
