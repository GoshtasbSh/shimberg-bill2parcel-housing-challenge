# These tests check the state pack loader (b2p.states, D-2.7, A2-3) and that the engine
# reads every state constant from the active pack. Session V06 WP2 made them; the
# synthetic pack fixtures/states/xx.yaml (state code 99, Testland) stands in for a
# non-Florida state.
import hashlib
import json
import os
import re
import sys
from pathlib import Path

import pyarrow as pa  # type: ignore[import-untyped]
import pyarrow.compute as pc  # type: ignore[import-untyped]
import pyarrow.parquet as pq  # type: ignore[import-untyped]
import pytest
from b2p import eligibility, geo, manifests, states, store
from b2p.compiler import extract, ingest
from b2p.compiler.assemble import assemble_draft
from b2p.compiler.extract import Proposal
from b2p.compiler.ingest import IngestError
from b2p.compiler.provider import RECORDED_TARGET
from b2p.compiler.split import Clause, split
from b2p.compiler.verify import verify_all
from b2p.io import spawn
from b2p.rules import RulesFile, Scope, YamlError
from pydantic import TypeAdapter, ValidationError

REPO = Path(__file__).resolve().parents[2]
FIXTURE_STATES = Path(__file__).parent / "fixtures" / "states"
TOPO = REPO / "app" / "src" / "map" / "geo" / "fl.topo.json"
MILLAGE = REPO / "layers" / "millage-dor" / "fetch.py"
CONTRADICTION = (
    Path(__file__).parent / "fixtures" / "compiler" / "bills"
) / "synthetic-contradiction.txt"


@pytest.fixture
def testland(monkeypatch: pytest.MonkeyPatch) -> states.StatePack:
    """Make the synthetic pack xx the active state pack."""
    monkeypatch.setattr(states, "STATES_DIR", FIXTURE_STATES)
    monkeypatch.setenv(states.STATE_ENV, "xx")
    return states.active()


def test_florida_is_the_default_active_pack(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv(states.STATE_ENV, raising=False)
    pack = states.active()
    assert (pack.id, pack.state_fips, pack.name) == ("fl", "12", "Florida")
    assert pack.metric_crs == "EPSG:6439"


def test_a_pack_is_read_once_per_process() -> None:
    assert states.load("fl") is states.load("fl")


def test_the_67_pack_fips_codes_equal_the_cb_2025_county_geoids() -> None:
    topo = json.loads(TOPO.read_text(encoding="utf-8"))
    rows = [g["properties"] for g in topo["objects"]["counties"]["geometries"]]
    census = {r["fips"]: r["name"] for r in rows}
    pack = states.load("fl")
    assert len(pack.counties) == 67
    assert {c.fips for c in pack.counties} == set(census)
    assert {c.fips: c.name for c in pack.counties} == census


def test_pack_county_numbers_follow_the_dor_name_order() -> None:
    # DOR county names in number order 11 to 77, as layers/millage-dor/fetch.py holds
    # them from the 2026 NAL users guide (Field 1); St. is spelled Saint there.
    block = re.search(
        r"_NAMES = \((.*?)\n\)", MILLAGE.read_text(encoding="utf-8"), re.S
    )
    assert block is not None
    dor = "".join(re.findall(r'"(.*?)"', block[1])).split(",")

    def norm(name: str) -> str:
        return re.sub(r"[ .-]", "", name.lower().replace("saint", "st"))

    pack = states.load("fl")
    assert [c.co_no for c in pack.counties] == list(range(11, 78))
    assert [norm(c.name) for c in pack.counties] == [norm(n) for n in dor]


def test_pack_fips_equal_the_old_store_rule() -> None:
    # The rule store.COUNTY_FIPS used before the pack: 12 + odd number, Dade 086.
    old = {
        n: "12086" if n == 23 else f"12{2 * (n - 10) - 1:03d}" for n in range(11, 78)
    }
    assert states.load("fl").county_fips == old
    assert old == store.COUNTY_FIPS


def test_the_florida_state_code_is_a_registered_state_fips() -> None:
    assert states.load("fl").state_fips in manifests.STATE_FIPS


def test_only_the_florida_pack_ships() -> None:
    assert states.pack_ids() == ["fl"]


def test_the_loader_is_strict(tmp_path: Path) -> None:
    text = (FIXTURE_STATES / "xx.yaml").read_text(encoding="utf-8")
    cases = {
        "extra": text + "surprise: 1\n",
        "outside": text.replace('fips: "99005"', 'fips: "12005"'),
        "repeat": text.replace('fips: "99005"', 'fips: "99003"'),
        "number": text.replace("co_no: 3,", "co_no: 2,"),
    }
    for name, body in cases.items():
        (tmp_path / f"{name}.yaml").write_text(body, encoding="utf-8")
        with pytest.raises(ValidationError):
            states.load(name, tmp_path)


def test_a_pack_id_must_be_a_slug() -> None:
    with pytest.raises(ValueError, match="not a slug"):
        states.load("../fl")


def test_an_aliased_pack_is_refused_by_read_yaml(tmp_path: Path) -> None:
    (tmp_path / "al.yaml").write_text("a: &x 1\nb: *x\n", encoding="utf-8")
    with pytest.raises(YamlError):
        states.load("al", tmp_path)


def test_the_validator_accepts_the_active_state_code_and_refuses_12(
    testland: states.StatePack,
) -> None:
    assert Scope(applies_to="state", jurisdictions=["99"]).jurisdictions == ["99"]
    with pytest.raises(ValidationError, match=r'exactly \["99"\]') as err:
        Scope(applies_to="state", jurisdictions=["12"])
    assert "Florida" not in str(err.value)
    assert Scope(applies_to="county", jurisdictions=["99001"])
    assert Scope(applies_to="municipality", jurisdictions=["9912345"])
    with pytest.raises(ValidationError, match="non-Testland county") as err:
        Scope(applies_to="county", jurisdictions=["12001"])
    assert "Florida" not in str(err.value)


def test_florida_scope_messages_are_unchanged(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv(states.STATE_ENV, raising=False)
    with pytest.raises(ValidationError, match=r'exactly \["12"\] for a state scope'):
        Scope(applies_to="state", jurisdictions=["99"])
    with pytest.raises(ValidationError, match="non-Florida county codes"):
        Scope(applies_to="county", jurisdictions=["99001"])


def test_a_draft_compiled_under_another_pack_scopes_that_state(
    testland: states.StatePack,
) -> None:
    bill = ingest.ingest(CONTRADICTION)
    clauses = split(bill)
    proposal = Proposal(
        clause_id="Section 1, 163.9906(2)",
        kind="parameter",
        field="adu_min_size_sqft",
        value=600,
        unit="sqft",
        evidence_quote="minimum floor area of at least 600 square feet",
        confidence=0.8,
    )
    verdicts = verify_all([proposal], clauses)
    rf = assemble_draft(
        verdicts,
        clauses,
        [bill],
        rules_id="t",
        title="T",
        model="m",
        target=RECORDED_TARGET,
    )
    assert rf.scope.applies_to == "state"
    assert rf.scope.jurisdictions == ["99"]
    assert RulesFile.model_validate(rf.model_dump(mode="json")) == rf


def test_a_state_scope_reaches_only_the_active_state_parcels(
    testland: states.StatePack,
) -> None:
    rf = RulesFile.model_construct(
        scope=Scope(applies_to="state", jurisdictions=["99"])
    )
    parcels = pa.table({"county_fips": pa.array(["99001", "12001", None], pa.string())})
    assert eligibility.in_scope(rf, parcels).tolist() == [True, False, False]


def test_the_bill_host_check_reads_the_pack(testland: states.StatePack) -> None:
    with pytest.raises(IngestError, match="allowed Testland URL"):
        ingest.check_url("https://www.flsenate.gov/Session/Bill/2025/1")


def test_florida_bill_hosts_are_the_old_list() -> None:
    assert (
        frozenset(
            {
                "www.flsenate.gov",
                "flsenate.gov",
                "www.leg.state.fl.us",
                "leg.state.fl.us",
            }
        )
        == ingest.ALLOWED_HOSTS
    )


def test_run_manifest_counties_follow_the_pack() -> None:
    check = TypeAdapter(list[manifests.CountyNumber])
    assert check.validate_python([11, 77]) == [11, 77]
    for bad, word in ((10, "greater than or equal to 11"), (78, "less than or equal")):
        with pytest.raises(ValidationError, match=word):
            check.validate_python([bad])
    # The exported schema keeps the 11 to 77 bounds it had before the pack.
    items = check.json_schema()["items"]
    assert (items["minimum"], items["maximum"]) == (11, 77)


def test_partitions_keep_only_pack_county_numbers(tmp_path: Path) -> None:
    for n in (10, 11, 77, 78):
        part = tmp_path / f"co_no={n}" / "part.parquet"
        part.parent.mkdir()
        part.write_bytes(b"")
    got = [p.parent.name for p in store.partitions(tmp_path)]
    assert got == ["co_no=11", "co_no=77"]


# extract-v2 prompt sha (test_compiler_extract.PINNED); the Florida render must keep it.
EXTRACT_V2_SHA = "8c92952b199b9dac2bbf80fa935f7b156893c0c265fd241e99603e367a4b35e9"


def _clause() -> Clause:
    return Clause(
        id="1(a)",
        text="A unit may be built.",
        line_start=None,
        line_end=None,
        parent_context="",
        section="1",
    )


def test_the_florida_extract_prompt_is_byte_identical(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv(states.STATE_ENV, raising=False)
    prompt = extract.build_system_prompt()
    assert prompt == extract.SYSTEM_PROMPT
    assert hashlib.sha256(prompt.encode("utf-8")).hexdigest() == EXTRACT_V2_SHA
    assert "one clause of a Florida statute or bill." in prompt
    assert "{{" not in prompt
    req = extract.build_request(_clause(), RECORDED_TARGET)
    assert req.system == extract.SYSTEM_PROMPT


def test_the_extract_prompt_names_the_active_state(
    testland: states.StatePack,
) -> None:
    prompt = extract.build_system_prompt()
    assert "one clause of a Testland statute or bill." in prompt
    assert "Florida" not in prompt
    assert "{{" not in prompt
    req = extract.build_request(_clause(), RECORDED_TARGET)
    assert req.system == prompt
    assert req.key != extract.recording_key(
        RECORDED_TARGET,
        extract.PROMPT_VERSION,
        "1(a)",
        _clause().text,
        extract.SYSTEM_PROMPT,
        req.user,
        extract.RESPONSE_FORMAT_JSON,
    )


@pytest.mark.parametrize(
    "crs", ["EPSG:4326", "EPSG:999999", "not a crs", "EPSG:2236", "EPSG:4979"]
)
def test_a_pack_metric_crs_must_be_projected_in_metres(
    tmp_path: Path, crs: str
) -> None:
    # 4326 and 4979 are geographic (degrees), 2236 is projected in US feet, 999999
    # and "not a crs" do not parse.
    text = (FIXTURE_STATES / "xx.yaml").read_text(encoding="utf-8")
    body = text.replace("metric_crs: EPSG:3857", f'metric_crs: "{crs}"')
    assert body != text
    (tmp_path / "bad.yaml").write_text(body, encoding="utf-8")
    # The check runs where the CRS is used (parcels, geo build), not on pack load, so
    # a simulate run never imports pyproj (V06 bench fix, project lead 2026-11-07).
    pack = states.load("bad", tmp_path)
    with pytest.raises(ValueError, match="metric_crs"):
        states.metric_crs(pack)
    with pytest.raises(geo.GeoBuildError, match="metric_crs"):
        geo.load_pack(tmp_path / "bad.yaml")


def test_the_florida_metric_crs_is_accepted() -> None:
    assert states.metric_crs(states.load("fl")) == "EPSG:6439"
    assert states.metric_crs() == "EPSG:6439"


def test_loading_the_state_pack_does_not_import_pyproj() -> None:
    # pyproj takes about 47 ms to import; the simulate path never needs it.
    code = (
        "import sys; from b2p import states; states.active(); "
        "assert 'pyproj' not in sys.modules, 'pyproj imported'"
    )
    spawn([sys.executable, "-c", code], timeout=120, check=True)  # V21: posix_spawn


# A2-3 gate (RUNBOOK-v2 V06 WP2, project lead 2026-11-07): the hardcode grep over
# engine/b2p, compiler/ included, finds no quoted or joined Florida state code "12";
# only the STATE_FIPS registry in manifests.py names it, with its Census citation.
_FL_CODE = re.compile(r"[\"'_/=]12[\"'_/]")
_ALLOWED = {("manifests.py", 'STATE_FIPS: dict[str, str] = {"09": "Connecticut", "12"')}


def test_the_hardcode_grep_finds_no_florida_state_code_in_the_engine() -> None:
    engine = Path(states.__file__).resolve().parent
    hits = [
        f"{p.relative_to(engine)}:{n}: {line.strip()}"
        for p in sorted(engine.rglob("*.py"))
        for n, line in enumerate(p.read_text(encoding="utf-8").splitlines(), 1)
        if _FL_CODE.search(line)
        and not any(p.name == f and line.startswith(s) for f, s in _ALLOWED)
    ]
    assert any(p.name == "assemble.py" for p in engine.joinpath("compiler").iterdir())
    assert hits == []


GOLDEN = Path(__file__).resolve().parent / "fixtures" / "golden-sample-2fd9ce8"
V09_KEYS = {
    "residential_parcels",
    "backtest_pass",
    "coverage_tier",
    "pooled_gate_passed",
    "excluded_counties",
    "excluded_parcel_share",
    # V21 WP3 part 2 (D-2.6): the partial stamp; the sample is never partial,
    # which _golden_check asserts on its own.
    "partial",
    "partial_label",
    # V26-sobol (worklist row 2, D-3.18): the shares the tier is computed from.
    "coverage_shares",
}


# V14b (V14a follow-up): a second golden covers the for-sale path (synthetic SDF
# sales view) and benchmark 4 (parking-benchmark, the r_dev path). Both goldens are
# re-made only through this test: B2P_WRITE_GOLDEN=1 writes the run's files into the
# fixture folders instead of comparing (see each folder's README.md).
GOLDEN_V14B = Path(__file__).resolve().parent / "fixtures" / "golden-sample-v14b"
_WRITE = os.environ.get("B2P_WRITE_GOLDEN") == "1"


def _golden_check(run: Path, folder: Path, scenarios: list[str]) -> None:
    """Compare a sample run to a golden folder (or write it under B2P_WRITE_GOLDEN)."""
    (det,) = (run / "deterministic").iterdir()
    names = ["today.parquet", *(f"{s}/options.parquet" for s in scenarios)]
    names += [
        f"{s}/today.parquet" for s in scenarios if (det / s / "today.parquet").is_file()
    ]
    if _WRITE:
        folder.mkdir(parents=True, exist_ok=True)
        (folder / "funnel.json").write_bytes((run / "funnel.json").read_bytes())
        for name in ("state.json", "counties.json"):  # the V09 gate keys stay out
            rows = json.loads((run / name).read_text(encoding="utf-8"))
            rows = [{k: v for k, v in r.items() if k not in V09_KEYS} for r in rows]
            (folder / name).write_text(
                json.dumps(rows, indent=2, sort_keys=True) + "\n", encoding="utf-8"
            )
        for s in scenarios:
            (folder / f"{s}.funnel.json").write_bytes(
                (det / s / "funnel.json").read_bytes()
            )
        sha = {p: hashlib.sha256((det / p).read_bytes()).hexdigest() for p in names}
        (folder / "parquet-sha256.json").write_text(
            json.dumps(sha, indent=2, sort_keys=True) + "\n", encoding="utf-8"
        )
        return
    assert (run / "funnel.json").read_bytes() == (folder / "funnel.json").read_bytes()
    for name in ("state.json", "counties.json"):
        got = json.loads((run / name).read_text(encoding="utf-8"))
        want = json.loads((folder / name).read_text(encoding="utf-8"))
        assert len(got) == len(want), name
        for g, w in zip(got, want, strict=True):
            assert set(g) - set(w) <= V09_KEYS, name
            if name == "state.json":  # V21: the sample run is not partial (D-2.6)
                assert g["partial"] is False and g["partial_label"] is None
            assert {k: v for k, v in g.items() if k not in V09_KEYS} == w, name
    for s in scenarios:
        got_f = (det / s / "funnel.json").read_bytes()
        assert got_f == (folder / f"{s}.funnel.json").read_bytes(), s
    want_sha = json.loads((folder / "parquet-sha256.json").read_text(encoding="utf-8"))
    got_sha = {p: hashlib.sha256((det / p).read_bytes()).hexdigest() for p in want_sha}
    assert got_sha == want_sha


@pytest.mark.usefixtures("class_baseline_file")
def test_the_sales_and_benchmark_4_sample_run_equals_its_golden(tmp_path: Path) -> None:
    # V14b: the synthetic sample with an SDF sales view (the townhouse takes the
    # for-sale path) and benchmark 4 (parking-benchmark, r_dev re-priced per draw).
    from b2p.runs import run_simulation
    from synth_store import (
        ILLUSTRATIVE_CHANGES,
        build_sample,
        write_illustrative_assumptions,
    )

    data = build_sample(tmp_path / "data", sales=True)
    # The sample's lots fit one townhouse unit; min_units_townhouse 1 (illustrative,
    # this fixture only) lets the townhouse be computed, so it reads the sales view.
    a = write_illustrative_assumptions(
        data / "illustrative.yaml", {**ILLUSTRATIVE_CHANGES, "min_units_townhouse": 1}
    )
    scenarios = ["missing-middle-benchmark", "parking-benchmark"]
    run = run_simulation(
        [11], scenarios, tmp_path / "runs", draws=64, seed=7,
        metric="permits_authorized", data=data, assumptions=a,
    )  # fmt: skip
    (det,) = (run / "deterministic").iterdir()
    meta = json.loads((det / "run.json").read_text(encoding="utf-8"))
    assert meta["sales"]["status"] == "sdf-dor"
    town = pq.read_table(det / "missing-middle-benchmark" / "options.parquet")
    vals = pc.cast(town.column("valuation"), pa.string()).to_pylist()
    assert "for_sale" in vals  # the sales view is exercised
    _golden_check(run, GOLDEN_V14B, scenarios)


@pytest.mark.usefixtures("class_baseline_file")
def test_the_sample_run_is_byte_equal_to_the_main_2fd9ce8_golden(
    tmp_path: Path,
) -> None:
    # WP2 is a pure refactor: the synthetic sample run (illustrative numbers) gives the
    # bytes main 2fd9ce8 gave; GOLDEN/README.md says how the golden was made.
    from b2p.runs import run_simulation
    from synth_store import build_sample, write_illustrative_assumptions

    data = build_sample(tmp_path / "data")
    a = write_illustrative_assumptions(data / "illustrative.yaml")
    run = run_simulation(
        [11],
        ["adu-benchmark", "fees-benchmark"],
        tmp_path / "runs",
        draws=64,
        seed=7,
        metric="permits_authorized",
        data=data,
        assumptions=a,
    )
    _golden_check(run, GOLDEN, ["adu-benchmark", "fees-benchmark"])
