# These tests check assumption set 2.0.0 (V21 WP1, D-4.10, TL7): the take-up, ramp and
# veto keys and the two method booleans are refused in 2.x, 1.11.0 stays byte-unchanged
# so old runs reproduce, 2.x draws are 16 x 2^k (TL4) and 2.x methods are the
# pre-registered defaults (A2-M1). Session V21 made them; no number here is real.
import hashlib
from pathlib import Path

import pytest
import yaml
from b2p.assumptions import (
    RETIRED_IN_2,
    AssumptionSet,
    derive_v2,
    load_assumptions,
    major,
    missing_core_keys,
)
from b2p.draws import check_draws, simulation_settings
from b2p.methods import default_methods, resolve_methods
from pydantic import ValidationError

ROOT = Path(__file__).resolve().parents[2]
V1 = ROOT / "assumptions" / "fl-2026q3.yaml"
V2 = ROOT / "assumptions" / "fl-2026q3-v2.yaml"
# The 1.11.0 file as merged before V21; reproduce checks it by path and sha.
V1_SHA = "46b9359a72f60a621718ba75327d1e0051f63358383c008a818d782810c723db"

RETIRED = (
    "take_up_rate_adu",
    "take_up_rate_missing_middle",
    "take_up_rate_multifamily",
    "take_up_ramp",
    "local_veto_probability",
    "veto_expected_value",
    "option_choice_max_surplus",
    "demand_ceiling_enabled",
)


def _v1_items() -> dict[str, dict[str, object]]:
    raw = yaml.safe_load(V1.read_text(encoding="utf-8"))
    return {item["key"]: item for item in raw["assumptions"]}


def test_v21_leaves_the_1_11_0_file_byte_unchanged() -> None:
    # A later 1.x (V11e: 1.12.0) changes the file on purpose; v2 then follows it
    # through derive_v2 (the drift test below).
    if load_assumptions(V1).version == "1.11.0":
        assert hashlib.sha256(V1.read_bytes()).hexdigest() == V1_SHA


def test_v2_is_derived_from_the_latest_1_x_and_cannot_drift() -> None:
    assert V2.read_text(encoding="utf-8") == derive_v2(V1.read_text(encoding="utf-8"))


def test_derive_v2_drops_only_the_retired_keys_and_sets_1024_draws() -> None:
    v1 = load_assumptions(V1)
    raw = yaml.safe_load(derive_v2(V1.read_text(encoding="utf-8")))
    got = AssumptionSet.model_validate(raw)
    assert got.version == "2.0.0" and got.id == v1.id
    want = [a for a in v1.assumptions if a.key not in RETIRED]
    assert [a.key for a in got.assumptions] == [a.key for a in want]
    for a, b in zip(got.assumptions, want, strict=True):
        if a.key == "simulation_draws":
            assert a.value == 1024
        else:
            assert a == b, a.key


def test_retired_keys_are_the_take_up_veto_and_method_switches() -> None:
    assert set(RETIRED_IN_2) == set(RETIRED)


def test_v2_file_is_2_0_0_of_the_same_set_without_retired_keys() -> None:
    s = load_assumptions(V2)
    assert (s.id, s.version, major(s)) == ("fl-2026q3", "2.0.0", 2)
    keys = {a.key for a in s.assumptions}
    assert not keys & set(RETIRED)
    assert major(load_assumptions(V1)) == 1


@pytest.mark.parametrize("key", RETIRED)
def test_a_2_x_set_carrying_a_retired_key_is_refused_naming_it(key: str) -> None:
    raw = yaml.safe_load(V2.read_text(encoding="utf-8"))
    raw["assumptions"].append(_v1_items()[key])
    with pytest.raises(ValidationError, match=key):
        AssumptionSet.model_validate(raw)


def test_v2_lacks_no_core_key_of_its_major_version() -> None:
    assert missing_core_keys(load_assumptions(V2)) == []


def test_a_1_x_set_still_carries_the_retired_keys() -> None:
    s = load_assumptions(V1)
    assert set(RETIRED) <= {a.key for a in s.assumptions}


def test_v2_draws_and_seed() -> None:
    s = load_assumptions(V2)
    assert simulation_settings(s) == (1024, 42)


@pytest.mark.parametrize("draws", [64, 128, 1024, 2048])
def test_v2_takes_16_x_2_to_the_k_draws(draws: int) -> None:
    assert check_draws(load_assumptions(V2), draws) == draws


@pytest.mark.parametrize("draws", [1, 16, 32, 63, 1000, 1023, 1040, 3072])
def test_v2_refuses_other_draw_counts(draws: int) -> None:
    with pytest.raises(ValueError, match="16 x 2\\^k"):
        check_draws(load_assumptions(V2), draws)


def test_v1_still_takes_any_draw_count_up_to_the_max() -> None:
    assert check_draws(load_assumptions(V1), 1000) == 1000


def test_v2_methods_are_the_pre_registered_defaults() -> None:
    assert resolve_methods(load_assumptions(V2)) == default_methods()


def test_v1_methods_still_come_from_the_switches() -> None:
    s = load_assumptions(V1)
    assert resolve_methods(s) == {
        "demand_ceiling": "bebr_identity@1.0.0",
        "option_rule": "max_g@1.0.0",
    }


# --- the 2.x draw frame: take-up and veto columns 9-12 are not drawn (TL7) ------


def test_a_2_x_frame_has_no_take_up_or_veto() -> None:
    import numpy as np
    from b2p.draws import frame_of

    frame = frame_of(load_assumptions(V2), {}, 8)
    assert np.isnan(frame.take_up).all() and np.isnan(frame.veto).all()


def test_2_x_hazard_draws_read_no_retired_column_and_keep_the_others() -> None:
    import numpy as np
    from b2p import hazard_draws

    kw = dict(
        counties=["12001"],
        seed=42,
        e_ppf=lambda u: np.asarray(u),
        e_to_beta=[(0.0, 0.0), (1.0, 1.0)],
        shock_sd=0.0,
        shares=(1.0, 0.0, 0.0),
        points=4,
    )
    one = hazard_draws.build(load_assumptions(V1), **kw)  # type: ignore[arg-type]
    two = hazard_draws.build(load_assumptions(V2), **kw)  # type: ignore[arg-type]
    assert np.array_equal(one.uniforms, two.uniforms)
    for name in ("cost", "premium", "cap_rate", "k", "rate", "ltc", "wind", "beta"):
        assert np.array_equal(getattr(one.u, name), getattr(two.u, name)), name


# --- derived_from (checker item 2): a v2 built from another 1.x is distinguishable --

V1_HASH_1_11_0 = "187679d076443baf344546e6aa34bd7de01470b2a8e50c90c1df2569ce0ce00b"


def test_v2_names_the_1_x_version_and_sha_it_was_derived_from() -> None:
    want = f"fl-2026q3 {load_assumptions(V1).version} sha256 " + (
        hashlib.sha256(V1.read_bytes()).hexdigest()
    )
    assert load_assumptions(V2).derived_from == want


def test_another_1_x_text_gives_another_derived_from() -> None:
    a = yaml.safe_load(derive_v2(V1.read_text(encoding="utf-8")))
    b = yaml.safe_load(derive_v2(V1.read_text(encoding="utf-8") + "\n# edit\n"))
    assert a["derived_from"] != b["derived_from"]


def test_a_1_x_hash_is_unchanged_by_the_new_field() -> None:
    from b2p.assumptions import assumptions_hash

    s = load_assumptions(V1)
    assert s.derived_from is None
    if s.version == "1.11.0":
        assert assumptions_hash(s) == V1_HASH_1_11_0
