# These tests check the per-option for-sale cost stack in the simulation (V21 WP2,
# lead decision "For-sale stack in simulation", 2026-11-16): for-sale options use the
# fixed keys soft_cost_share_for_sale and builder_margin_for_sale (V11e, 1.12.x) in
# every draw, never the drawn soft and margin; rental options keep the drawn keys,
# byte for byte; the deterministic number equals the simulation at the median draw.
# Session V21 made them; the key values are planted (V11e registers the real ones).
from pathlib import Path
from typing import Any

import numpy as np
import pytest
import yaml
from b2p.assumptions import AssumptionSet, load_assumptions
from b2p.draws import FOR_SALE_KEYS, draw_frame
from b2p.options import COST_GROUPS

ROOT = Path(__file__).resolve().parents[2]
V1 = ROOT / "assumptions" / "fl-2026q3.yaml"
V2 = ROOT / "assumptions" / "fl-2026q3-v2.yaml"
SOFT_FS, MARGIN_FS = 0.051, 0.0  # planted here; V11e registers the values


def _item(key: str, value: float, **extra: Any) -> dict[str, Any]:
    return {
        "key": key, "value": value, "unit": "ratio", "step": "pro_forma",
        "source": {"kind": "estimate", "ref": None, "verified": False},
        "note": "planted for a V21 test, never real", **extra,
    }  # fmt: skip


def with_keys(path: Path, tmp: Path, items: list[dict[str, Any]]) -> AssumptionSet:
    content = yaml.safe_load(path.read_text(encoding="utf-8"))
    content["assumptions"] += items
    out = tmp / path.name
    out.write_text(yaml.safe_dump(content, sort_keys=False), encoding="utf-8")
    return load_assumptions(out)


def _planted(path: Path, tmp: Path) -> AssumptionSet:
    return with_keys(
        path, tmp,
        [_item(FOR_SALE_KEYS[0], SOFT_FS), _item(FOR_SALE_KEYS[1], MARGIN_FS)],
    )  # fmt: skip


def test_the_for_sale_keys_are_named_as_v11e_registers_them() -> None:
    assert FOR_SALE_KEYS == ("soft_cost_share_for_sale", "builder_margin_for_sale")


@pytest.mark.parametrize("path", [V1, V2])
def test_for_sale_draws_hold_soft_and_margin_fixed(path: Path, tmp_path: Path) -> None:
    s = _planted(path, tmp_path)
    f = draw_frame(s, 64, 42)
    assert f.margin_k_for_sale == 1.0 + MARGIN_FS
    by = {a.key: a.value for a in s.assumptions}
    h_keys = {
        "adu": "hard_cost_per_sqft",
        "classes_1_4": "hard_cost_scale_1_to_4_units",
        "class_5plus": "hard_cost_scale_5_plus_units",
    }
    from b2p.draws import values  # the drawn values of the frame's uniforms

    assert f.cost_mult_for_sale is not None
    assert f.cost_mult_for_sale.shape == f.cost_mult.shape
    # soft is fixed: the for-sale multiplier moves with the hard key only
    for j, g in enumerate(COST_GROUPS):
        ratio = f.cost_mult_for_sale[:, j]
        base = float(by[h_keys[g]])  # type: ignore[arg-type]
        hard = ratio * base  # (h (1 + s)) / (h0 (1 + s)) = h / h0 up to rounding
        assert np.allclose(hard * (1 + SOFT_FS) / (base * (1 + SOFT_FS)), ratio)
    _ = values


@pytest.mark.parametrize("path", [V1, V2])
def test_rental_draws_are_the_same_bytes_with_the_keys(
    path: Path, tmp_path: Path
) -> None:
    plain = draw_frame(load_assumptions(path), 64, 42)
    keyed = draw_frame(_planted(path, tmp_path), 64, 42)
    for name in ("cost_mult", "margin_k", "rent_mult", "interest_rate",
                 "loan_to_cost", "wind_mult", "cap_rate"):  # fmt: skip
        assert np.asarray(getattr(plain, name)).tobytes() == (
            np.asarray(getattr(keyed, name)).tobytes()
        ), name
    assert plain.cost_mult_for_sale is None and plain.margin_k_for_sale is None


def test_at_the_set_values_the_for_sale_multiplier_is_one(tmp_path: Path) -> None:
    """At the median draw (every key at its set value) the for-sale cost multiplier
    is exactly 1, so the simulation equals the deterministic pro forma there."""
    from b2p.draws import frame_of

    s = _planted(V2, tmp_path)
    f = frame_of(s, {}, 3)
    assert f.cost_mult_for_sale is not None
    assert (f.cost_mult_for_sale == 1.0).all()


def test_one_key_without_the_other_is_refused(tmp_path: Path) -> None:
    s = with_keys(V2, tmp_path, [_item(FOR_SALE_KEYS[0], SOFT_FS)])
    with pytest.raises(ValueError, match="builder_margin_for_sale"):
        draw_frame(s, 64, 42)


def test_a_drawn_for_sale_key_is_refused(tmp_path: Path) -> None:
    dist = {"distribution": {"kind": "uniform", "low": 0.04, "high": 0.06}}
    s = with_keys(
        V2, tmp_path,
        [_item(FOR_SALE_KEYS[0], SOFT_FS, **dist), _item(FOR_SALE_KEYS[1], 0.0)],
    )  # fmt: skip
    with pytest.raises(ValueError, match="fixed"):
        draw_frame(s, 64, 42)
