"""These tests check the registered study-elasticity prior e_prior in
validation/protocol.yaml and its loader b2p.protocol.e_prior / e_ppf (V20 WP3c FIX3;
STATUS "e_prior registered", LEAD DECISION delegated 2026-11-15; 06-DESIGN D-1.4 (c)).
Session V20 made them; the registered numbers are re-derived here from the opened
Buchler and Lutz working paper values (0.123, SE 0.034, mean zoning 2.50).
"""

import hashlib
import math
from pathlib import Path

import numpy as np
import pytest
from b2p import protocol
from scipy.special import ndtri

COEF, SE, MEAN_ZONING = 0.123, 0.034, 2.50  # WP Table 3 col (1) p.31; Table 1 p.18


def test_the_registered_e_prior_is_the_lead_decision() -> None:
    p = protocol.e_prior()
    assert p.kind == "uniform"
    assert (p.params["low"], p.params["high"]) == (0.0, 0.4741)
    assert p.point == 0.3075
    assert p.numerator_type == "stock" and p.horizon_years == 5
    assert "living space" in p.quantity
    assert "estimate" in p.label and "Freemark 2020" in p.label
    assert "Buchler" in p.source and "Freemark" in p.source
    assert "PDF p.31" in p.source and "PDF p.18" in p.source and "PDF p.38" in p.source


def test_the_registered_bounds_re_derive_from_the_opened_values() -> None:
    p = protocol.e_prior()
    assert round(COEF * MEAN_ZONING, 4) == p.point
    assert round((COEF + 1.96 * SE) * MEAN_ZONING, 4) == p.params["high"]
    assert p.params["low"] <= p.point <= p.params["high"]
    assert "0.4741" in p.derived and "0.3075" in p.derived


def test_e_prior_sits_before_beta_floor_which_stays_last() -> None:
    text = protocol.PROTOCOL.read_text(encoding="utf-8")
    assert text.index("\ne_prior:\n") < text.index("\nbeta_floor:\n")
    protocol.check()  # the sha is re-registered with the section


def test_the_uniform_quantile_function() -> None:
    f = protocol.e_ppf(protocol.e_prior())
    u = np.array([0.0, 0.25, 0.5, 1.0])
    assert np.allclose(f(u), 0.4741 * u, rtol=0, atol=1e-15)


def _write(tmp: Path, body: str) -> tuple[Path, Path]:
    path = tmp / "protocol.yaml"
    path.write_text(f"schema_version: 1\n{body}beta_floor: {{}}\n", encoding="utf-8")
    sha = tmp / "protocol.sha256"
    digest = hashlib.sha256(path.read_bytes()).hexdigest()
    sha.write_text(f"{digest}  protocol.yaml\n", encoding="utf-8")
    return path, sha


COMMON = ("  point: 0.3\n  numerator_type: stock\n  horizon_years: 5\n"
          "  quantity: q\n  source: s\n  derived: d\n  label: estimate\n")  # fmt: skip


def test_normal_and_lognormal_bounds_kinds(tmp_path: Path) -> None:
    p, s = _write(
        tmp_path, "e_prior:\n  kind: normal\n  mean: 0.3\n  sd: 0.1\n" + COMMON
    )
    f = protocol.e_ppf(protocol.e_prior(p, s))
    u = np.array([0.1, 0.5, 0.9])
    assert np.allclose(f(u), 0.3 + 0.1 * ndtri(u), rtol=1e-15)
    q = tmp_path / "b"
    q.mkdir()
    body = "e_prior:\n  kind: lognormal_bounds\n  p10: 0.1\n  p90: 0.4\n" + COMMON
    p, s = _write(q, body)
    g = protocol.e_ppf(protocol.e_prior(p, s))
    got = g(np.array([0.1, 0.9]))
    assert np.allclose(got, [0.1, 0.4], rtol=1e-12)
    assert math.isclose(float(g(np.array([0.5]))[0]), math.sqrt(0.04), rel_tol=1e-12)


@pytest.mark.parametrize(
    ("body", "match"),
    [
        ("e_prior:\n  kind: beta\n  a: 1\n" + COMMON, "kind"),
        ("e_prior:\n  kind: uniform\n  low: 0.5\n  high: 0.4\n" + COMMON, "low"),
        ("e_prior:\n  kind: uniform\n  low: 0.0\n" + COMMON, "high"),
        ("e_prior:\n  kind: normal\n  mean: 0.3\n  sd: 0\n" + COMMON, "sd"),
        (
            "e_prior:\n  kind: lognormal_bounds\n  p10: 0.4\n  p90: 0.1\n" + COMMON,
            "p10",
        ),
        ("e_prior:\n  kind: uniform\n  low: 0.0\n  high: 0.4\n  label: x\n", "point"),
        ("", "NOT FOUND"),
    ],
)
def test_a_bad_or_missing_e_prior_is_refused(
    tmp_path: Path, body: str, match: str
) -> None:
    p, s = _write(tmp_path, body)
    with pytest.raises(ValueError, match=match):
        protocol.e_prior(p, s)


def test_an_edited_protocol_is_refused(tmp_path: Path) -> None:
    p, s = _write(
        tmp_path, "e_prior:\n  kind: uniform\n  low: 0\n  high: 0.4\n" + COMMON
    )
    p.write_text(p.read_text() + "# edit\n", encoding="utf-8")
    with pytest.raises(ValueError, match="refused"):
        protocol.e_prior(p, s)


def test_a_uniform_with_a_nonzero_low(tmp_path: Path) -> None:
    p, s = _write(
        tmp_path, "e_prior:\n  kind: uniform\n  low: 0.1\n  high: 0.5\n" + COMMON
    )
    f = protocol.e_ppf(protocol.e_prior(p, s))
    assert np.allclose(
        f(np.array([0.0, 0.5, 1.0])), [0.1, 0.3, 0.5], rtol=0, atol=1e-15
    )


# --- WP3c FIX4 (lead after the checker PASS) ------------------------------------------


def _common(point: str = "0.3", ntype: str = "stock", horizon: str = "5") -> str:
    return (f"  point: {point}\n  numerator_type: {ntype}\n"
            f"  horizon_years: {horizon}\n"
            "  quantity: q\n  source: s\n  derived: d\n"
            "  label: estimate\n")  # fmt: skip


@pytest.mark.parametrize(
    ("extra", "match"),
    [
        (_common(point="0.5"), "point"),
        (_common(point="-0.1"), "point"),
        (_common(ntype="units"), "numerator_type"),
        (_common(horizon="0"), "horizon"),
        (_common(horizon="-5"), "horizon"),
    ],
)
def test_point_numerator_type_and_horizon_are_checked(
    tmp_path: Path, extra: str, match: str
) -> None:
    p, s = _write(
        tmp_path, "e_prior:\n  kind: uniform\n  low: 0.0\n  high: 0.4\n" + extra
    )
    with pytest.raises(ValueError, match=match):
        protocol.e_prior(p, s)


def test_a_flow_prior_is_accepted(tmp_path: Path) -> None:
    body = "e_prior:\n  kind: uniform\n  low: 0.0\n  high: 0.4\n" + _common(
        ntype="flow"
    )
    p, s = _write(tmp_path, body)
    assert protocol.e_prior(p, s).numerator_type == "flow"


def test_the_method_note_shows_our_derivation() -> None:
    """D-1.4: the derivation is written in method.md before use (the judges' question:
    why 0.3075 and not the authors' 10% -> 1.2% reading on p.30)."""
    text = (protocol.PROTOCOL.parents[1] / "docs" / "method.md").read_text("utf-8")
    i = text.index("## 20. Builder response prior (D-1.4 (c))")
    sec = " ".join(text[i:].split())
    for want in ("0.123", "0.034", "2.50", "0.123 x 2.50 = 0.3075",
                 "(0.123 + 1.96 x 0.034) x 2.50 = 0.4741",
                 "(0.123 - 1.96 x 0.034) x 2.50 = 0.1409", "our derivation",
                 "p.30", "p.31", "p.18", "p.38", "Freemark 2020", "stock",
                 "H0 / F5", "uniform", "estimate"):  # fmt: skip
        assert want in sec, want
