"""Tests of the V20 pre-registration in validation/protocol.yaml (06-DESIGN D-1.39,
D.2 item 13; STATUS TL13; AMENDMENT-A2 A2-M1, A2-M4, A2-M6): the TL13 thresholds,
the beta_source label, the e0 slot per option-rule method id and the registered sha
that covers the whole file (dims and methods_default included). Session V20 made
this file (WP1).
"""

import dataclasses
import hashlib
import re
import shutil
from pathlib import Path
from typing import Any

import pytest
import yaml
from b2p import fit, hazard, protocol
from b2p.evidence import CASE_ESTIMATE, CASE_MIXTURE, load_evidence, screen_reforms

ROOT = Path(__file__).resolve().parents[2]
PROTOCOL = ROOT / "validation" / "protocol.yaml"
SHA = ROOT / "validation" / "protocol.sha256"


def data() -> dict[str, Any]:
    out: dict[str, Any] = yaml.safe_load(PROTOCOL.read_text(encoding="utf-8"))
    return out


# The default option rule id of the registered protocol (smooth_max@2.0.0 since the
# team lead's smooth-rule decision 2026-11-19); register_e0 writes under it.
SMOOTH = "smooth_max@2.0.0"


def floor_of() -> fit.Floor:
    return fit.Floor(
        e0=0.0123, capacity_bound=0.01, option_switch=0.0023,
        by_class={c: 0.01 for c in hazard.CLASSES}, u0=100.0, u1=101.2,
        method=SMOOTH, numerator="flow", change=0.1, shock_sd=0.0,
        unfit=[], emptied=[],
    )  # fmt: skip


UNMEASURED = (
    "beta_floor:\n  smooth_max@2.0.0:\n"
    '    status: "NOT FOUND: not measured (test copy)"\n'
    "    e0: null\n"
)


def copy(tmp_path: Path) -> tuple[Path, Path]:
    """A registered copy of the protocol with beta_floor back to NOT FOUND (the real
    file holds the measured e0 since V20's registration), for the writer tests."""
    p, s = tmp_path / "protocol.yaml", tmp_path / "protocol.sha256"
    head = PROTOCOL.read_text(encoding="utf-8").split("\nbeta_floor:\n")[0]
    p.write_text(head + "\n" + UNMEASURED, encoding="utf-8")
    s.write_text(f"{protocol.sha(p)}  protocol.yaml\n", encoding="utf-8")
    return p, s


def test_sections_in_order_with_beta_floor_last() -> None:
    assert list(data()) == [
        "schema_version", "axes", "dims", "methods_default",
        "thresholds", "beta_source", "e_prior", "adu_rate", "e0_treated_area",
        "beta_rule", "pass_rule", "option_class_rule", "pool_rule",
        "validation_rule", "beta_floor",
    ]  # fmt: skip  # e_prior V20 WP3c; pass_rule V26; option_class_rule V20-fit;
    # pool_rule Step 2 B; validation_rule Step 2 D


def test_every_threshold_is_an_estimate_citing_tl13_or_the_design_row() -> None:
    th = data()["thresholds"]
    for name, row in th.items():
        assert row["label"] == "estimate", name
        assert (
            "D.2 item 13" in row["source"]
            or "D-1.4" in row["source"]
            or ("TL13" in row["source"])
        ), name
        assert row["value"] is not None, name


def test_the_tl13_values_as_approved() -> None:
    th = data()["thresholds"]
    assert th["meaningful_effect"]["value"] == {
        "share_of_today_5yr_total_per_draw": 0.01,
        "min_homes_county_or_district": 10,
    }
    assert th["floor_share_phi"]["value"] == 0.5
    assert th["coverage_tier_cuts"]["value"] == [0.80, 0.20]
    assert th["r_dev_spaces_per_unit"]["value"] == {
        "per_class": [0.5, 1.0],
        "adu": [0.0, 1.0],
    }
    assert th["static_grid_cap_mb_per_run"]["value"] == 25
    assert th["recent_build_window_years"]["value"] == 2
    assert th["s_exist_lag"]["value"] == {"default": 1, "sensitivity": [2, 3]}
    assert th["adu_under_redevelopment"]["value"] == "(1 - P_r)^5"
    assert th["dm4_n7"]["value"] == {
        "min_sales_per_cell": 30, "partial_stamp_share": 0.05, "store_cap_mb": 256,
        "api_p95_vs_idle": 1.25, "loan_to_cost": [0.60, 0.80],
        "rate_cap_correlation": [0.0, 0.5, 0.8],
    }  # fmt: skip
    assert "drill only" in th["band_oa_1"]["value"]


def test_fit_constants_equal_the_registered_thresholds() -> None:
    th = data()["thresholds"]
    assert th["floor_share_phi"]["value"] == fit.PHI
    assert th["beta_max_factor"]["value"] == fit.BETA_MAX_FACTOR
    assert th["beta_cap"]["value"]["logodds_per_sd_g"] == fit.BETA_CAP_LOGODDS
    assert th["beta_grid"]["value"]["points"] == fit.GRID_POINTS
    assert th["capacity_change"]["value"] == fit.CHANGE


def test_beta_source_is_a_label_over_cases_c_and_d_and_matches_the_screen() -> None:
    bs = data()["beta_source"]
    assert bs["cases"] == [CASE_ESTIMATE, CASE_MIXTURE]
    assert bs["case"] == screen_reforms(load_evidence()).case


def test_beta_floor_is_keyed_by_the_default_option_rule_id() -> None:
    """One e0 per option-rule id (A2-M6): max_g@1.0.0 and smooth_max@2.0.0 (the default
    since 2026-11-19), both re-measured on the FGIO parcels 2026-11-18 vintage (team
    lead 2026-11-22); max_g's V20 value of the earlier vintage stays superseded."""
    bf = data()["beta_floor"]
    assert list(bf) == [fit.DEFAULT_RULE, SMOOTH]
    assert data()["methods_default"]["option_rule"] == SMOOTH
    row = bf[fit.DEFAULT_RULE]
    assert row["status"] == "measured" and row["e0"] == 0.28605669910642284
    assert row["numerator"] == "stock_floor_area"
    assert row["fit_years"] == [2016, 2017, 2018, 2019]
    assert row["remeasure"] == WHY and "208313ab" in row["atoms"]
    (old,) = row["superseded"]
    # V20 registration on the earlier vintage (lead confirmed its input shas 2026-11-16)
    assert old["e0"] == 0.28407194708753136 and old["date"] == ON
    assert old["label"] == OLD and old["reason"] == WHY
    assert "b4a2a451" in old["atoms"] and "8ba2a623" in old["atoms"]
    sm = bf[SMOOTH]
    assert sm["status"] == "measured" and sm["e0"] > 0.4741  # above the e prior high
    assert sm["option_switch"] > 0 and "208313ab" in sm["atoms"]


def test_no_beta_sweep_is_registered_before_e0() -> None:
    assert "beta_sweep" not in data()


def test_the_registered_sha_is_the_sha_of_the_canonical_file() -> None:
    """The sha covers the whole file with only the assumption-set version token
    (fl-2026q3.yaml X.Y.Z) normalised (lead decision 2026-11-16, option b)."""
    text = PROTOCOL.read_text(encoding="utf-8")
    want = hashlib.sha256(protocol.canonical(text).encode("utf-8")).hexdigest()
    assert protocol.registered(SHA) == want
    assert protocol.check(PROTOCOL, SHA) == want
    assert protocol.sha(PROTOCOL) == want


def _copy(tmp_path: Path) -> tuple[Path, Path]:
    p, s = tmp_path / "protocol.yaml", tmp_path / "protocol.sha256"
    shutil.copy(PROTOCOL, p)
    shutil.copy(SHA, s)
    return p, s


def test_an_assumption_version_relabel_keeps_the_registration(tmp_path: Path) -> None:
    p, s = _copy(tmp_path)
    text = p.read_text(encoding="utf-8")
    versions = set(re.findall(r"fl-2026q3\.yaml (\d+\.\d+\.\d+)", text))
    assert versions, "the axes cite the assumption set version"
    for v in versions:
        text = text.replace(f"fl-2026q3.yaml {v}", "fl-2026q3.yaml 1.13.0")
    p.write_text(text, encoding="utf-8")
    assert protocol.check(p, s) == protocol.registered(SHA)


@pytest.mark.parametrize(
    ("old", "new"),
    [
        ("range: {value: 200.0,", "range: {value: 201.0,"),  # a value
        ("(estimate)", "(estimate, edited)"),  # other source text
        ("fl-2026q3.yaml 1", "fl-2026q4.yaml 1"),  # the file name, not the version
        ("high: 0.4741", "high: 0.4742"),  # a registered prior bound
        ("kind: uniform", "kind: normal"),  # a distribution
    ],
)
def test_any_other_edit_is_refused(tmp_path: Path, old: str, new: str) -> None:
    p, s = _copy(tmp_path)
    text = p.read_text(encoding="utf-8")
    assert old in text
    p.write_text(text.replace(old, new, 1), encoding="utf-8")
    with pytest.raises(ValueError, match="refused"):
        protocol.check(p, s)


def test_canonical_normalises_only_the_version_token() -> None:
    line = 'source: "assumptions/fl-2026q3.yaml 1.12.1 (estimate) 1.12.1"'
    got = protocol.canonical(line)
    assert got == 'source: "assumptions/fl-2026q3.yaml <version> (estimate) 1.12.1"'


@pytest.mark.parametrize(
    ("old", "new"),
    [("d_max: 64", "d_max: 65"), ("smooth_max@2.0.0\n", "mnl@1.0.0\n"),
     ("value: 0.5\n", "value: 0.6\n")],
)  # fmt: skip
def test_any_edit_breaks_the_sha(tmp_path: Path, old: str, new: str) -> None:
    """The sha covers dims, methods_default and the thresholds (A2-M4 (a))."""
    p, s = copy(tmp_path)
    text = p.read_text(encoding="utf-8")
    assert old in text
    p.write_text(text.replace(old, new, 1), encoding="utf-8")
    with pytest.raises(ValueError, match="sha"):
        protocol.check(p, s)


def test_register_e0_writes_e0_inside_the_sha(tmp_path: Path) -> None:
    p, s = copy(tmp_path)
    sha = protocol.register_e0(
        floor_of(), fit_years=[2015, 2019], atoms="synthetic", path=p, sha_path=s
    )
    row = yaml.safe_load(p.read_text(encoding="utf-8"))["beta_floor"][SMOOTH]
    assert row["e0"] == 0.0123
    assert row["capacity_bound"] == 0.01 and row["option_switch"] == 0.0023
    assert row["numerator"] == "flow" and row["change"] == 0.1
    assert row["fit_years"] == [2015, 2019] and row["status"] == "measured"
    assert row["emptied_classes"] == []
    canon = protocol.canonical(p.read_text(encoding="utf-8")).encode("utf-8")
    assert sha == hashlib.sha256(canon).hexdigest() == protocol.registered(s)
    assert protocol.check(p, s) == sha
    # every section above beta_floor is byte-identical
    head = PROTOCOL.read_text(encoding="utf-8").split("\nbeta_floor:\n")[0]
    assert p.read_text(encoding="utf-8").startswith(head + "\nbeta_floor:\n")


def test_e0_is_never_changed_once_measured(tmp_path: Path) -> None:
    p, s = copy(tmp_path)
    protocol.register_e0(
        floor_of(), fit_years=[2015, 2019], atoms="x", path=p, sha_path=s
    )
    with pytest.raises(ValueError, match="already measured"):
        protocol.register_e0(
            floor_of(), fit_years=[2015, 2019], atoms="x", path=p, sha_path=s
        )


def test_register_refuses_an_edited_file_or_an_unregistered_method(
    tmp_path: Path,
) -> None:
    p, s = copy(tmp_path)
    other = dataclasses.replace(floor_of(), method="mnl@1.0.0")
    with pytest.raises(ValueError, match="methods_default"):
        protocol.register_e0(other, fit_years=[2015], atoms="x", path=p, sha_path=s)
    p.write_text(p.read_text(encoding="utf-8") + "\n", encoding="utf-8")
    with pytest.raises(ValueError, match="sha"):
        protocol.register_e0(
            floor_of(), fit_years=[2015], atoms="x", path=p, sha_path=s
        )


def test_an_emptied_class_is_written_by_name(tmp_path: Path) -> None:
    p, s = copy(tmp_path)
    by = {c: 0.01 for c in hazard.CLASSES}
    by["3-4 units"] = float("-inf")
    by["1-unit"] = float("nan")
    f = dataclasses.replace(floor_of(), by_class=by, emptied=["3-4 units"])
    protocol.register_e0(f, fit_years=[2015], atoms="x", path=p, sha_path=s)
    row = yaml.safe_load(p.read_text(encoding="utf-8"))["beta_floor"][SMOOTH]
    assert row["by_class"]["3-4 units"] == "class emptied"
    assert row["by_class"]["1-unit"] is None
    assert row["emptied_classes"] == ["3-4 units"]


# --- re-measure after a data change (team lead decision 2026-11-22: every e0 is
# re-measured on the FGIO parcels 2026-11-18 vintage after the Dropbox outage) -------

WHY = (
    "re-measured on FGIO parcels 2026-11-18 after the Dropbox outage, team lead "
    "decision 2026-11-22"
)


OLD = (
    "superseded (FGIO parcels 2025 vintage, no longer served; Dropbox outage "
    "2026-11-21)"
)
ON = "2026-11-22"
REM = {"remeasure": WHY, "superseded": OLD, "on": ON}


def _measured(tmp_path: Path) -> tuple[Path, Path]:
    p, s = copy(tmp_path)
    protocol.register_e0(
        floor_of(), fit_years=[2015, 2019], atoms="old", path=p, sha_path=s
    )
    return p, s


def test_a_remeasure_keeps_the_old_value_as_superseded(tmp_path: Path) -> None:
    import dataclasses

    p, s = _measured(tmp_path)
    new = dataclasses.replace(
        floor_of(), e0=0.0456, capacity_bound=0.02, option_switch=0.0256
    )
    sha = protocol.register_e0(new, fit_years=[2016, 2019], atoms="new", path=p,
                               sha_path=s, **REM)  # fmt: skip
    row = yaml.safe_load(p.read_text(encoding="utf-8"))["beta_floor"][SMOOTH]
    assert row["e0"] == 0.0456 and row["atoms"] == "new" and row["remeasure"] == WHY
    old = row["superseded"]
    assert old == [{"label": OLD, "date": ON, "reason": WHY, "e0": 0.0123,
                    "capacity_bound": 0.01, "option_switch": 0.0023,
                    "fit_years": [2015, 2019], "atoms": "old"}]  # fmt: skip
    assert protocol.check(p, s) == sha


def test_a_remeasure_needs_a_reason(tmp_path: Path) -> None:
    p, s = _measured(tmp_path)
    for why in (None, "", "  "):
        with pytest.raises(ValueError, match="already measured"):
            protocol.register_e0(floor_of(), fit_years=[2015, 2019], atoms="x", path=p,
                                 sha_path=s, remeasure=why)  # fmt: skip


def test_a_remeasure_needs_a_measured_row(tmp_path: Path) -> None:
    p, s = copy(tmp_path)
    with pytest.raises(ValueError, match="nothing to re-measure"):
        protocol.register_e0(floor_of(), fit_years=[2015, 2019], atoms="x", path=p,
                             sha_path=s, **REM)  # fmt: skip


def test_a_former_default_with_a_row_can_be_remeasured(tmp_path: Path) -> None:
    """max_g@1.0.0 left methods_default (smooth_max@2.0.0 since 2026-11-19) but keeps
    its beta_floor row (A2-M6); it may be re-measured, never newly added."""
    import dataclasses

    p, s = _measured(tmp_path)
    text = p.read_text(encoding="utf-8").replace(
        "beta_floor:\n", f"beta_floor:\n  {fit.DEFAULT_RULE}:\n    status: measured\n"
        "    e0: 0.28\n    atoms: old max-g\n", 1)  # fmt: skip
    p.write_text(text, encoding="utf-8")
    s.write_text(f"{protocol.sha(p)}  protocol.yaml\n", encoding="utf-8")
    mg = dataclasses.replace(floor_of(), method=fit.DEFAULT_RULE, e0=0.3)
    protocol.register_e0(mg, fit_years=[2016, 2019], atoms="new max-g", path=p,
                         sha_path=s, **REM)  # fmt: skip
    bf = yaml.safe_load(p.read_text(encoding="utf-8"))["beta_floor"]
    assert bf[fit.DEFAULT_RULE]["e0"] == 0.3
    assert bf[fit.DEFAULT_RULE]["superseded"][0]["e0"] == 0.28
    assert bf[SMOOTH]["e0"] == 0.0123  # the other row untouched
    other = dataclasses.replace(floor_of(), method="mnl@1.0.0")
    with pytest.raises(ValueError, match="methods_default"):
        protocol.register_e0(other, fit_years=[2016, 2019], atoms="x", path=p,
                             sha_path=s, **REM)  # fmt: skip


def test_a_remeasure_needs_a_superseded_label_and_an_iso_date(tmp_path: Path) -> None:
    p, s = _measured(tmp_path)
    for kw in ({"superseded": "", "on": ON}, {"superseded": OLD, "on": ""},
               {"superseded": OLD, "on": "22 Nov"}, {}):  # fmt: skip
        with pytest.raises(ValueError, match="superseded label and an ISO date"):
            protocol.register_e0(floor_of(), fit_years=[2015, 2019], atoms="x", path=p,
                                 sha_path=s, remeasure=WHY, **kw)  # fmt: skip
