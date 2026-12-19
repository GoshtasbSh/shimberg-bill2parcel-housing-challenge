"""These tests check b2p.fitted, the fitted-parameter handoff file of V20 for V21
(STATUS
"V21 prep answers"): validation/fitted/<county>-<sha>.json holds alpha (county x
class), the e to beta map, the shock sd, NB k, units per building, rho_y, the method
ids and labels, and the data.lock and code sha; the loader refuses a missing, edited
or unregistered file. Session V20 made them; every number is planted.
"""

import hashlib
import json
import math
from pathlib import Path
from typing import Any

import numpy as np
import pytest
from b2p import fitted
from b2p.hazard import CLASSES

METHOD = "max_g@1.0.0"
POINTS = 4  # 16 x 4 = 64 planted draws (16 x 2^k, k >= 2)


def alpha_rows(n: int = 16 * POINTS, classes: int = len(CLASSES)) -> list[Any]:
    """Planted alpha per draw, n rows of one value per class (CLASSES order): class 2
    has no target (-inf) and draw 5's class 0 is unfit (NaN)."""
    a = -4.0 - 0.01 * np.arange(n)[:, None] - np.arange(classes)[None, :]
    if classes > 2:
        a[:, 2] = -np.inf
    a[5, 0] = np.nan
    return a.tolist()


def alpha_draws(n: int = 16 * POINTS, classes: int = len(CLASSES)) -> dict[str, Any]:
    return {"12001": alpha_rows(n, classes)}


def planted(**over: Any) -> fitted.Fitted:
    base: dict[str, Any] = {
        "county_fips": "12001",
        "alpha": {
            "12001": dict(zip(CLASSES, [-4.1, -7.25, -math.inf, -3.5], strict=True))
        },  # fmt: skip
        "e_to_beta": [(0.05, 0.0), (0.2, 1.5), (0.4, 3.25)],
        "shock_sd": 0.165,
        "shock_sd_label": "estimate: pooled method of moments (D-1.23)",
        "shock_sd_by_class": [0.17, 0.2, math.nan, 0.16],
        "shock_sd_by_class_label": fitted.SHOCK_BY_CLASS_LABEL,
        "nb_k": dict(zip(CLASSES, [0.025, 0.7, 0.0, 0.37], strict=True)),
        "upb": dict(zip(CLASSES, [1.0, 2.0, 3.0, 43.5], strict=True)),
        "rho_y": {
            "pooled": 0.02,
            "by_class": dict(zip(CLASSES, [0.1, -0.2, 0.0, 0.3], strict=True)),
        },  # fmt: skip
        "methods": {METHOD: "fit-year zoning NOT FOUND, today's rules used"},
        "labels": ["planted fixture, never real"],
        "data_lock_sha": "a" * 64,
        "code_sha": "b" * 40,
        "planted": True,
        "alpha_draws": alpha_draws(),
        "draws_seed": 20261115,
        "draws_points": POINTS,
        "shock_shares": [0.0, 0.0, 1.0],
        "fit_counties": ["12001"],
        "new_plat_units_per_year": [99.82, 0.48, 0.0, 410.59],
        "new_plat_label": fitted.NEW_PLAT_LABEL,
        "shock_shares_label": fitted.SHARES_ONE_COUNTY,
    }
    base.update(over)
    return fitted.Fitted(**base)


def _protocol(tmp: Path, e0: float | None) -> tuple[Path, Path]:
    path = tmp / "protocol.yaml"
    e0_text = "null" if e0 is None else str(e0)
    path.write_text(f"version: 1\nbeta_floor:\n  {METHOD}:\n    e0: {e0_text}\n",
                    encoding="utf-8")  # fmt: skip
    sha_path = tmp / "protocol.sha256"
    digest = hashlib.sha256(path.read_bytes()).hexdigest()
    sha_path.write_text(f"{digest}  protocol.yaml\n", encoding="utf-8")
    return path, sha_path


@pytest.fixture
def reg(tmp_path: Path) -> dict[str, Path]:
    path, sha_path = _protocol(tmp_path, 0.12)
    return {"dir": tmp_path / "fitted", "protocol": path, "sha": sha_path}


def _write(reg: dict[str, Path], f: fitted.Fitted | None = None) -> Path:
    return fitted.write(f or planted(), reg["dir"], reg["protocol"], reg["sha"])


def _load(reg: dict[str, Path], fips: str, sha: str, **kw: Any) -> fitted.Fitted:
    return fitted.load(fips, sha, reg["dir"], reg["protocol"], reg["sha"], **kw)


def test_the_file_is_named_county_and_content_sha(reg: dict[str, Path]) -> None:
    path = _write(reg)
    fips, sha = path.stem.split("-")
    assert fips == "12001" and path.parent == reg["dir"]
    assert sha == hashlib.sha256(path.read_bytes()).hexdigest()
    body = json.loads(path.read_text(encoding="utf-8"))
    assert body["protocol_sha"] == reg["sha"].read_text().split()[0]
    assert body["schema"] == fitted.SCHEMA


def test_a_written_file_loads_back_with_every_value(reg: dict[str, Path]) -> None:
    path = _write(reg)
    got = _load(reg, "12001", path.stem.split("-")[1], allow_planted=True)
    want = planted()
    assert got.alpha["12001"]["3-4 units"] == -math.inf
    assert got.shock_sd == 0.165
    assert math.isnan(got.shock_sd_by_class[CLASSES.index("3-4 units")])
    assert got.shock_shares == [0.0, 0.0, 1.0]
    assert got.shock_shares_label == fitted.SHARES_ONE_COUNTY
    assert got.e_to_beta == want.e_to_beta
    assert got.nb_k == want.nb_k and got.upb == want.upb and got.rho_y == want.rho_y
    assert got.methods == want.methods and got.labels == want.labels
    assert (got.data_lock_sha, got.code_sha) == ("a" * 64, "b" * 40)


def test_the_same_content_gives_the_same_file(reg: dict[str, Path]) -> None:
    assert _write(reg).read_bytes() == _write(reg).read_bytes()


def test_a_missing_file_is_refused(reg: dict[str, Path]) -> None:
    with pytest.raises(FileNotFoundError, match="refused: no fitted-parameter file"):
        _load(reg, "12001", "c" * 64, allow_planted=True)


def test_an_edited_file_is_refused(reg: dict[str, Path]) -> None:
    path = _write(reg)
    path.write_text(path.read_text().replace("43.5", "44.5"), encoding="utf-8")
    with pytest.raises(ValueError, match="refused.*sha"):
        _load(reg, "12001", path.stem.split("-")[1], allow_planted=True)


def test_a_file_of_another_protocol_is_unregistered(
    reg: dict[str, Path], tmp_path: Path
) -> None:
    path = _write(reg)
    other = tmp_path / "other"
    other.mkdir()
    p2, s2 = _protocol(other, 0.13)
    with pytest.raises(ValueError, match="unregistered"):
        fitted.load("12001", path.stem.split("-")[1], reg["dir"], p2, s2,
                    allow_planted=True)  # fmt: skip


def test_an_edited_protocol_is_refused(reg: dict[str, Path]) -> None:
    path = _write(reg)
    reg["protocol"].write_text(reg["protocol"].read_text() + "# edit\n")
    with pytest.raises(ValueError, match="refused"):
        _load(reg, "12001", path.stem.split("-")[1], allow_planted=True)


def test_a_method_without_a_measured_e0_is_unregistered(tmp_path: Path) -> None:
    path, sha_path = _protocol(tmp_path, None)
    with pytest.raises(ValueError, match="unregistered.*e0"):
        fitted.write(planted(), tmp_path / "fitted", path, sha_path)


def test_a_planted_file_loads_only_when_asked(reg: dict[str, Path]) -> None:
    path = _write(reg)
    with pytest.raises(ValueError, match="planted"):
        _load(reg, "12001", path.stem.split("-")[1])


@pytest.mark.parametrize(
    ("over", "match"),
    [
        ({"county_fips": "1200"}, "county"),
        ({"alpha": {"12001": {"1-unit": -1.0}}}, "class"),
        ({"alpha": {"12003": dict.fromkeys(CLASSES, -1.0)}}, "county"),
        ({"e_to_beta": [(0.2, 1.0), (0.1, 2.0)]}, "e_to_beta"),
        ({"e_to_beta": [(0.1, -1.0)]}, "e_to_beta"),
        ({"shock_sd": -0.1}, "shock_sd"),
        ({"shock_sd": math.nan}, "shock_sd"),
        ({"shock_sd": [0.1, 0.1, 0.1, 0.1]}, "shock_sd"),
        ({"shock_sd_label": "pooled"}, "shock_sd_label"),
        ({"shock_sd_by_class": [-0.1, 0.1, 0.1, 0.1]}, "shock_sd_by_class"),
        ({"shock_sd_by_class": [0.1, 0.1, 0.1]}, "shock_sd_by_class"),
        ({"shock_sd_by_class_label": "per class"}, "shock_sd_by_class_label"),
        ({"shock_shares": [0.5, 0.5, 0.5]}, "shock_shares"),
        ({"shock_shares": [0.0, 1.0]}, "shock_shares"),
        ({"shock_shares": [-0.5, 0.5, 1.0]}, "shock_shares"),
        ({"shock_shares_label": " "}, "shock_shares_label"),
        ({"methods": {"max_g": "x"}}, "method"),
        ({"data_lock_sha": "short"}, "sha"),
    ],
)
def test_bad_content_is_refused_on_write(
    reg: dict[str, Path], over: dict[str, Any], match: str
) -> None:
    with pytest.raises(ValueError, match=match):
        _write(reg, planted(**over))


# --- alpha per draw (lead, STATUS "V21 W1 answers"; D-1.3, DM4 vote) ---------------


def test_alpha_per_draw_round_trips_with_its_shape(reg: dict[str, Path]) -> None:
    path = _write(reg)
    got = _load(reg, "12001", path.stem.split("-")[1], allow_planted=True)
    a = got.alpha_array()
    want = np.array(alpha_rows())
    assert a.shape == (64, len(CLASSES)) == want.shape
    assert np.array_equal(a, want, equal_nan=True)
    assert np.isneginf(a[:, 2]).all() and np.isnan(a[5, 0])
    assert (got.draws_seed, got.draws_points) == (20261115, POINTS)


def test_the_summary_alpha_is_labelled_as_a_summary(reg: dict[str, Path]) -> None:
    body = json.loads(_write(reg).read_text(encoding="utf-8"))
    assert body["alpha_summary_label"] == fitted.ALPHA_SUMMARY_LABEL
    assert "summary" in fitted.ALPHA_SUMMARY_LABEL
    assert "alpha_draws" in fitted.ALPHA_SUMMARY_LABEL


def test_the_sha_covers_alpha_per_draw(reg: dict[str, Path]) -> None:
    path = _write(reg)
    body = json.loads(path.read_text(encoding="utf-8"))
    body["alpha_draws"]["12001"][7][1] = -1.0
    path.write_text(json.dumps(body, sort_keys=True, indent=1) + "\n", encoding="utf-8")
    with pytest.raises(ValueError, match="refused.*sha"):
        _load(reg, "12001", path.stem.split("-")[1], allow_planted=True)


@pytest.mark.parametrize(
    ("over", "match"),
    [
        ({"alpha_draws": alpha_draws(n=63)}, "alpha_draws"),
        ({"alpha_draws": alpha_draws(n=128)}, "alpha_draws"),
        ({"alpha_draws": alpha_draws(classes=3)}, "alpha_draws"),
        ({"alpha_draws": {"12003": alpha_rows()}}, "alpha_draws"),
        ({"draws_points": 6}, "draws_points"),
        ({"draws_points": 2}, "draws_points"),
        ({"draws_seed": -1}, "draws_seed"),
        ({"draws_seed": 1.5}, "draws_seed"),
    ],
)
def test_alpha_per_draw_must_follow_the_draw_count(
    reg: dict[str, Path], over: dict[str, Any], match: str
) -> None:
    with pytest.raises(ValueError, match=match):
        _write(reg, planted(**over))


def test_a_positive_infinite_alpha_is_refused(reg: dict[str, Path]) -> None:
    a = alpha_draws()
    a["12001"][0][0] = math.inf
    with pytest.raises(ValueError, match="alpha_draws"):
        _write(reg, planted(alpha_draws=a))


def test_load_checks_the_shape_again(reg: dict[str, Path]) -> None:
    """A file written with a short alpha_draws (and a sha to match) is refused."""
    path = _write(reg)
    body = json.loads(path.read_text(encoding="utf-8"))
    body["alpha_draws"]["12001"] = body["alpha_draws"]["12001"][:-1]
    raw = (json.dumps(body, sort_keys=True, indent=1) + "\n").encode("utf-8")
    sha = hashlib.sha256(raw).hexdigest()
    (reg["dir"] / f"12001-{sha}.json").write_bytes(raw)
    with pytest.raises(ValueError, match="alpha_draws"):
        _load(reg, "12001", sha, allow_planted=True)


def test_the_shape_follows_another_draw_count(reg: dict[str, Path]) -> None:
    f = planted(alpha_draws=alpha_draws(n=128), draws_seed=3, draws_points=8)
    path = _write(reg, f)
    got = _load(reg, "12001", path.stem.split("-")[1], allow_planted=True)
    assert got.alpha_array().shape == (128, len(CLASSES))


# --- agreed field names with V21 (lead, STATUS "V21 W1-5 answers") --------------------


def test_the_field_names_are_the_ones_v21_reads(reg: dict[str, Path]) -> None:
    body = json.loads(_write(reg).read_text(encoding="utf-8"))
    for name in ("alpha_draws", "shock_sd", "shock_sd_label", "shock_sd_by_class",
                 "shock_sd_by_class_label", "shock_shares", "shock_shares_label",
                 "draws_seed", "draws_points"):  # fmt: skip
        assert name in body
    assert "e_prior" not in body  # e_prior lives in validation/protocol.yaml
    assert list(body["alpha_draws"]) == ["12001"]
    assert len(body["alpha_draws"]["12001"]) == 64
    assert all(len(row) == len(CLASSES) for row in body["alpha_draws"]["12001"])
    assert isinstance(body["shock_sd"], float)
    assert len(body["shock_sd_by_class"]) == len(CLASSES)


def test_the_per_class_shock_sd_is_labelled_a_diagnostic() -> None:
    assert fitted.SHOCK_BY_CLASS_LABEL == (
        "diagnostic, not used (D-1.23 shares the shock across classes)"
    )


def test_one_county_shares_are_labelled_not_identified() -> None:
    assert fitted.SHARES_ONE_COUNTY == (
        "not identified on 1 county (A3); Phase S fits ANOVA, shrunk (D-1.23)"
    )


@pytest.mark.parametrize(
    "name",
    ["alpha_draws", "shock_sd", "shock_sd_label", "shock_sd_by_class",
     "shock_sd_by_class_label", "shock_shares", "shock_shares_label", "fit_counties",
     "new_plat_units_per_year", "new_plat_label",
     "draws_seed",
     "draws_points"],
)  # fmt: skip
def test_a_file_missing_a_field_is_refused(reg: dict[str, Path], name: str) -> None:
    path = _write(reg)
    body = json.loads(path.read_text(encoding="utf-8"))
    del body[name]
    raw = (json.dumps(body, sort_keys=True, indent=1) + "\n").encode("utf-8")
    sha = hashlib.sha256(raw).hexdigest()
    (reg["dir"] / f"12001-{sha}.json").write_bytes(raw)
    with pytest.raises(ValueError, match=f"refused.*lacks.*{name}"):
        _load(reg, "12001", sha, allow_planted=True)


def test_a_file_with_an_unknown_field_is_refused(reg: dict[str, Path]) -> None:
    path = _write(reg)
    body = json.loads(path.read_text(encoding="utf-8"))
    body["e_prior"] = {"kind": "uniform"}  # e_prior lives in protocol.yaml
    raw = (json.dumps(body, sort_keys=True, indent=1) + "\n").encode("utf-8")
    sha = hashlib.sha256(raw).hexdigest()
    (reg["dir"] / f"12001-{sha}.json").write_bytes(raw)
    with pytest.raises(ValueError, match="refused.*unknown.*e_prior"):
        _load(reg, "12001", sha, allow_planted=True)


# --- WP3c FIX4: a one-county fit cannot identify the shares ---------------------------


@pytest.mark.parametrize(
    ("over", "match"),
    [
        ({"shock_shares": [0.2, 0.2, 0.6]}, "one county"),
        ({"shock_shares_label": "ANOVA on 67 counties, shrunk"}, "one county"),
        ({"fit_counties": []}, "fit_counties"),
        ({"fit_counties": ["12003"]}, "fit_counties"),
        ({"fit_counties": ["12001", "12001"]}, "fit_counties"),
        ({"fit_counties": ["12001", "1200"]}, "fit_counties"),
    ],
)
def test_a_one_county_fit_has_shares_0_0_1_and_its_label(
    reg: dict[str, Path], over: dict[str, Any], match: str
) -> None:
    with pytest.raises(ValueError, match=match):
        _write(reg, planted(**over))


def test_a_many_county_fit_may_carry_fitted_shares(reg: dict[str, Path]) -> None:
    f = planted(fit_counties=["12001", "12003"], shock_shares=[0.2, 0.2, 0.6],
                shock_shares_label="ANOVA on fit years, shrunk (D-1.23)")  # fmt: skip
    path = _write(reg, f)
    got = _load(reg, "12001", path.stem.split("-")[1], allow_planted=True)
    assert got.fit_counties == ["12001", "12003"]


# --- the new-plat line (lead, STATUS "V21 ADU and new-plat answers"; D-1.42) ---------


def test_the_new_plat_line_is_carried_and_labelled(reg: dict[str, Path]) -> None:
    assert fitted.NEW_PLAT_LABEL == (
        "new subdivisions and plats, not on existing parcels (D-1.42), estimate"
    )
    path = _write(reg)
    got = _load(reg, "12001", path.stem.split("-")[1], allow_planted=True)
    assert got.new_plat_units_per_year == [99.82, 0.48, 0.0, 410.59]


@pytest.mark.parametrize(
    ("over", "match"),
    [
        ({"new_plat_units_per_year": [99.8, 0.5, 0.0]}, "new_plat_units_per_year"),
        (
            {"new_plat_units_per_year": [99.8, -0.5, 0.0, 1.0]},
            "new_plat_units_per_year",
        ),
        (
            {"new_plat_units_per_year": [99.8, math.nan, 0.0, 1.0]},
            "new_plat_units_per_year",
        ),
        ({"new_plat_label": "new plats"}, "new_plat_label"),
    ],
)
def test_a_bad_new_plat_line_is_refused(
    reg: dict[str, Path], over: dict[str, Any], match: str
) -> None:
    with pytest.raises(ValueError, match=match):
        _write(reg, planted(**over))


def test_the_e0_record_shas_are_provenance_only(tmp_path: Path) -> None:
    """The registered e0 row names its input shas (assumptions c8970a9c, 1.12.1) as
    text only: no run-time check compares them, so a later assumption-set key
    addition (1.13.0, V29) does not refuse the registration (lead question
    2026-11-16). The fitted file registers against the live protocol."""
    import yaml
    from b2p import protocol
    from b2p.pipeline import ASSUMPTIONS

    row = yaml.safe_load(protocol.PROTOCOL.read_text("utf-8"))["beta_floor"][METHOD]
    # the V20 record of the earlier parcel vintage, superseded 2026-11-22
    old = row["superseded"][0]["atoms"]
    assert "fl-2026q3.yaml c8970a9c" in " ".join(old.split())
    live = hashlib.sha256(ASSUMPTIONS.read_bytes()).hexdigest()
    assert not live.startswith("c8970a9c")  # the set changed since the record
    path = fitted.write(planted(), tmp_path / "fitted")  # live protocol, measured e0
    sha = path.stem.split("-")[1]
    assert fitted.load(
        "12001", sha, tmp_path / "fitted", allow_planted=True
    ).county_fips


# --- rebind after a protocol re-registration (V20-fit 2026-11-22, lead) ------------


def _reregistered(reg: dict[str, Path], e0: float) -> None:
    """Change the protocol (another e0) and register it again."""
    path = reg["protocol"]
    path.write_text(
        f"version: 1\nbeta_floor:\n  {METHOD}:\n    e0: {e0}\n", encoding="utf-8"
    )
    digest = hashlib.sha256(path.read_bytes()).hexdigest()
    reg["sha"].write_text(f"{digest}  protocol.yaml\n", encoding="utf-8")


def test_a_rebind_changes_only_the_protocol_sha_and_the_named_code_sha(
    reg: dict[str, Path],
) -> None:
    out = _write(reg)
    before = json.loads(out.read_bytes())
    _reregistered(reg, 0.13)
    with pytest.raises(ValueError, match="unregistered"):
        _load(reg, "12001", out.stem.split("-")[1], allow_planted=True)
    code = "c" * 40
    new, diff = fitted.rebind(
        out, reg["dir"], reg["protocol"], reg["sha"], code_sha=code
    )
    after = json.loads(new.read_bytes())
    assert diff == ["code_sha", "protocol_sha"]
    assert after["code_sha"] == code and after["protocol_sha"] != before["protocol_sha"]
    for k in set(before) - {"code_sha", "protocol_sha"}:
        assert after[k] == before[k]
    f = _load(reg, "12001", new.stem.split("-")[1], allow_planted=True)
    assert f.code_sha == code
    assert not out.exists()  # the stale binding is removed


def test_a_rebind_without_a_code_sha_changes_only_the_protocol_sha(
    reg: dict[str, Path],
) -> None:
    out = _write(reg)
    _reregistered(reg, 0.14)
    _, diff = fitted.rebind(out, reg["dir"], reg["protocol"], reg["sha"])
    assert diff == ["protocol_sha"]


def test_a_rebind_refuses_bytes_that_are_not_the_names_sha(
    reg: dict[str, Path],
) -> None:
    out = _write(reg)
    out.write_bytes(out.read_bytes().replace(b'"planted": true', b'"planted": false'))
    with pytest.raises(ValueError, match="not its name's sha"):
        fitted.rebind(out, reg["dir"], reg["protocol"], reg["sha"])


def test_a_sweep_with_a_beta_under_one_ten_thousandth_loads_in_rising_order(
    reg: dict[str, Path],
) -> None:
    # 2026-12-19: the betas of the Clay County fit. The file's keys are sorted as
    # text, so "7.8...e-05" is read back last and the rising check refused the file.
    betas = [0.0, 7.804397777417167e-05, 0.00015608795554834334,
             0.00023413193332251503, 0.0003121759110966867]  # fmt: skip
    keys = [repr(b) for b in betas]
    assert sorted(keys) != keys
    rows = alpha_rows()
    pooled = [-5.0 - 0.01 * i for i in range(len(rows))]
    f = planted(
        alpha_draws_by_beta={k: {"12001": rows} for k in keys},
        beta_sweep_label=fitted.SWEEP_LABEL,
        alpha_pooled_2_4_by_beta={k: {"12001": pooled} for k in keys},
        pooled_2_4_label=fitted.POOLED_LABEL,
        alpha_smooth_by_beta={k: {"12001": rows} for k in keys},
        smooth_label=fitted.SMOOTH_LABEL,
    )
    path = _write(reg, f)
    back = _load(reg, "12001", path.stem.split("-", 1)[1], allow_planted=True)
    for table in (back.alpha_draws_by_beta, back.alpha_pooled_2_4_by_beta,
                  back.alpha_smooth_by_beta):  # fmt: skip
        assert table is not None
        assert list(table) == keys
    assert _write(reg, back) == path  # the same bytes, so the same name
    # a rebind reads the file without load(): the same order rule (review 2026-12-19)
    _reregistered(reg, 0.13)
    new, diff = fitted.rebind(path, reg["dir"], reg["protocol"], reg["sha"])
    assert diff == ["protocol_sha"]
    again = _load(reg, "12001", new.stem.split("-", 1)[1], allow_planted=True)
    assert again.alpha_draws_by_beta is not None
    assert list(again.alpha_draws_by_beta) == keys
