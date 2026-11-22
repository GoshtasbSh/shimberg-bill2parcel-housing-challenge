"""These tests check the registered ADU rate adu_rate in validation/protocol.yaml and
its loader b2p.protocol.adu_rate (V20 WP3c FIX5; STATUS "ADU rate registered", LEAD
DECISION delegated 2026-11-16; 06-DESIGN D-1.41). Session V20 made them; the per-year
rates are re-derived here from the Gainesville AHAC counts (44 and 23 COs, 83
applications) and the month counts; the lot count N is NOT FOUND until the e0
registration after V11e, and the per-lot rate is refused until then.
"""

import hashlib
from pathlib import Path

import pytest
from b2p import protocol

CO_2025, CO_2023, APPS_2025 = 44, 23, 83  # AHAC IRR 2025 p.9; IRR 2023 p.9
MONTHS_2021_2025, MONTHS_2023_2025 = 52, 27  # Jun 2021-Oct 2025; Jul 2023-Oct 2025


def test_the_registered_rate_is_the_lead_decision() -> None:
    a = protocol.adu_rate()
    assert a.kind == "uniform"
    assert a.per_year == {"low": 9.333, "point": 10.154, "high": 19.154}
    # N set at the V20 e0 registration (store run after V11e, lead confirmed)
    assert a.n_lots == 20_924
    assert a.per_lot == pytest.approx(
        {k: v / 20_924 for k, v in a.per_year.items()}, rel=1e-12
    )
    assert "V11e" in a.denominator
    assert "1225175" in a.denominator
    assert a.label == (
        "estimate; Gainesville AHAC cumulative counts, CO-based; applied countywide "
        "as PROXY (other jurisdictions NOT FOUND); not backtested (D-1.41)"
    )
    assert "IRR 2025" in a.source and "IRR 2023" in a.source and "p.9" in a.source
    assert "whole calendar months" in a.derived


def test_the_per_year_rates_re_derive_from_the_counts() -> None:
    a = protocol.adu_rate()
    low = (CO_2025 - CO_2023) / (MONTHS_2023_2025 / 12)
    point = CO_2025 / (MONTHS_2021_2025 / 12)
    high = APPS_2025 / (MONTHS_2021_2025 / 12)
    assert a.per_year == {"low": round(low, 3), "point": round(point, 3),
                          "high": round(high, 3)}  # fmt: skip
    for text in ("21 / (27 / 12) = 9.333", "44 / (52 / 12) = 10.154",
                 "83 / (52 / 12) = 19.154"):  # fmt: skip
        assert text in a.derived


def test_the_per_lot_rate_is_refused_while_n_is_not_found(tmp_path: Path) -> None:
    p, s = _write(tmp_path, _body())
    with pytest.raises(ValueError, match="refused.*NOT FOUND"):
        protocol.adu_rate_per_lot(p, s)
    run = "b9159afb9e3cd8af6502383fecb85a746e7d3da6b3215c86cb0450b85ca43dc4"
    assert f"n_lots_run: {run}" in protocol.PROTOCOL.read_text(encoding="utf-8")


def test_adu_rate_sits_before_beta_floor() -> None:
    text = protocol.PROTOCOL.read_text(encoding="utf-8")
    assert text.index("\nadu_rate:\n") < text.index("\nbeta_floor:\n")
    protocol.check()


def _write(tmp: Path, body: str) -> tuple[Path, Path]:
    path = tmp / "protocol.yaml"
    path.write_text(f"schema_version: 1\n{body}beta_floor: {{}}\n", encoding="utf-8")
    sha = tmp / "protocol.sha256"
    digest = hashlib.sha256(path.read_bytes()).hexdigest()
    sha.write_text(f"{digest}  protocol.yaml\n", encoding="utf-8")
    return path, sha


TEXT = "  denominator: d\n  derived: x\n  source: s\n  label: estimate\n"


def _body(per_year: str = "{low: 9.0, point: 10.0, high: 19.0}",
          n: str = "NOT FOUND", per_lot: str = "NOT FOUND") -> str:  # fmt: skip
    return (f"adu_rate:\n  kind: uniform\n  u_column: 27\n  per_year: {per_year}\n"
            f"  n_lots: {n}\n"
            f"  per_lot: {per_lot}\n" + TEXT)  # fmt: skip


def test_a_set_n_gives_the_per_lot_rate(tmp_path: Path) -> None:
    body = _body(n="1000", per_lot="{low: 0.009, point: 0.01, high: 0.019}")
    p, s = _write(tmp_path, body)
    got = protocol.adu_rate_per_lot(p, s)
    assert got == {"low": 0.009, "point": 0.01, "high": 0.019}


@pytest.mark.parametrize(
    ("body", "match"),
    [
        (_body(per_year="{low: 11.0, point: 10.0, high: 19.0}"), "low <= point"),
        (_body(per_year="{low: 0.0, point: 10.0, high: 19.0}"), "> 0"),
        (_body(per_year="{low: 9.0, point: 10.0}"), "high"),
        (_body(n="1000", per_lot="{low: 0.01, point: 0.01, high: 0.019}"), "per_lot"),
        (_body(n="0", per_lot="{low: 0.009, point: 0.01, high: 0.019}"), "n_lots"),
        (_body(n="1000"), "per_lot"),
        (_body(per_lot="{low: 0.009, point: 0.01, high: 0.019}"), "n_lots"),
        (_body().replace("kind: uniform", "kind: normal"), "kind"),
        (_body().replace("label: estimate", "label: measured"), "label"),
        ("", "NOT FOUND"),
    ],
)
def test_a_bad_or_missing_adu_rate_is_refused(
    tmp_path: Path, body: str, match: str
) -> None:
    p, s = _write(tmp_path, body)
    with pytest.raises(ValueError, match=match):
        protocol.adu_rate(p, s)


def test_the_adu_rate_uniform_has_its_dims_column_27() -> None:
    """V21 draws the ADU rate per draw from dims column 27 (adu_rate_u, lead STATUS
    "V21 ADU and new-plat answers"): after the state (16) and the 10 RPC shocks
    (17 to 26), before the reserved 48 to 63, and no drawn key uses it."""
    from b2p import hazard_draws as hd

    a = protocol.adu_rate()
    assert a.u_column == 27 == hd.ADU_RATE_COLUMN
    assert hd.SHOCK_COLUMN + 1 + 10 == a.u_column < 48
    assert 27 not in hd.registered_columns().values()


def test_an_adu_rate_column_on_a_used_column_is_refused(tmp_path: Path) -> None:
    p, s = _write(tmp_path, _body().replace("u_column: 27", "u_column: 16"))
    with pytest.raises(ValueError, match="u_column must be a dims column from 27"):
        protocol.adu_rate(p, s)


# --- setting N at the e0 registration (lead GO V20 step 5) ----------------------------


def _copy_registered(tmp_path: Path) -> tuple[Path, Path]:
    """A registered copy with adu_rate n_lots back to NOT FOUND (the real file holds
    N since the V20 registration), for the writer tests."""
    import re

    p, s = tmp_path / "protocol.yaml", tmp_path / "protocol.sha256"
    text = protocol.PROTOCOL.read_text(encoding="utf-8")
    text = re.sub(r"  n_lots: \d+\n  n_lots_run: [0-9a-f]{64}\n  per_lot: \{[^}]*\}\n",
                  "  n_lots: NOT FOUND\n  per_lot: NOT FOUND\n", text)  # fmt: skip
    p.write_text(text, encoding="utf-8")
    s.write_text(f"{protocol.sha(p)}  protocol.yaml\n", encoding="utf-8")
    return p, s


def test_set_adu_n_writes_n_and_the_per_lot_rates_once(tmp_path: Path) -> None:
    p, s = _copy_registered(tmp_path)
    run = "b" * 64
    sha = protocol.set_adu_n(20_924, run, path=p, sha_path=s)
    assert protocol.check(p, s) == sha
    a = protocol.adu_rate(p, s)
    assert a.n_lots == 20_924
    assert a.per_lot == pytest.approx(
        {k: v / 20_924 for k, v in a.per_year.items()}, rel=1e-9
    )
    assert protocol.adu_rate_per_lot(p, s) == a.per_lot
    assert f"n_lots_run: {run}" in p.read_text(encoding="utf-8")
    with pytest.raises(ValueError, match="already set"):
        protocol.set_adu_n(20_000, run, path=p, sha_path=s)


@pytest.mark.parametrize(("n", "run"), [(0, "b" * 64), (10, "short")])
def test_set_adu_n_refuses_bad_input(tmp_path: Path, n: int, run: str) -> None:
    p, s = _copy_registered(tmp_path)
    with pytest.raises(ValueError):
        protocol.set_adu_n(n, run, path=p, sha_path=s)
