"""This module defines the layer manifest, the run manifest and the results models.

A layer manifest says where one data layer comes from and whether it is usable.
Session 01 made it; Session 02 added the layer index, the add-layer form and its checks;
Session 03 added the calibration consumer step; Session 05 added the input and output
hashes, counties and chunk size a run manifest needs for b2p reproduce.
"""

import datetime as dt
import re
from pathlib import Path
from typing import Annotated, Literal

import pydantic
from pydantic import BaseModel, ConfigDict, Field, StringConstraints, model_validator

from b2p.fields import Step
from b2p.rules import Hex64, Semver, Slug, read_yaml

_STRICT = ConfigDict(extra="forbid", allow_inf_nan=False, frozen=True)

CountyFips = Annotated[str, StringConstraints(pattern=r"^12\d{3}$")]
GitCommit = Annotated[str, StringConstraints(pattern=r"^[0-9a-f]{7,40}$")]
RunId = Annotated[str, StringConstraints(pattern=r"^[A-Za-z0-9_-]+$")]
HttpsUrl = Annotated[str, StringConstraints(pattern=r"^https://\S+$")]
ConsumerStep = Step | Literal["map", "calibration"]
_PERMISSIVE = re.compile(
    r"\b(public domain|u\.?s\.? government work|public records?|cc0|cc-by|odbl"
    r"|apache|mit|bsd|open government)\b",
    re.IGNORECASE,
)
_RESTRICTED = re.compile(
    r"\b(proprietary|all rights reserved|non-?commercial|cc-by-nc)", re.IGNORECASE
)


def _check_interval(p10: float, median: float, p90: float) -> None:
    if not p10 <= median <= p90:
        raise ValueError(f"need p10 <= median <= p90, got {p10}, {median}, {p90}")


class Snapshot(BaseModel):
    model_config = _STRICT

    date: dt.date
    sha256: Hex64
    rows: int = Field(ge=0)


class LayerManifest(BaseModel):
    model_config = _STRICT

    id: Slug
    name: str
    source_url: HttpsUrl | None
    license: str
    fetch_command: str | None
    join_key: str
    fields: list[str]
    consumer_steps: list[ConsumerStep]
    refresh_cadence: str
    status: Literal["connected", "partial", "proposed", "stale"]
    coverage: str
    snapshot: Snapshot | None
    known_limits: list[str]

    @model_validator(mode="after")
    def _status_fits(self) -> "LayerManifest":
        if self.status == "connected" and self.snapshot is None:
            raise ValueError("a connected layer needs a snapshot")
        if self.status == "proposed" and self.fetch_command is not None:
            raise ValueError("a proposed layer must have fetch_command null")
        return self


class IndexEntry(BaseModel):
    """One entry of layers/index.yaml, so a deleted layer folder shows as missing."""

    model_config = _STRICT

    id: Slug
    name: str
    consumer_steps: list[ConsumerStep]


class LayerIndex(BaseModel):
    model_config = _STRICT

    layers: list[IndexEntry]

    @model_validator(mode="after")
    def _ids_unique(self) -> "LayerIndex":
        ids = [entry.id for entry in self.layers]
        dupes = sorted({i for i in ids if ids.count(i) > 1})
        if dupes:
            raise ValueError(f"duplicate layer ids in index: {dupes}")
        return self


class LayerForm(BaseModel):
    """The form b2p data add reads; free_path says how anyone gets the data for free."""

    model_config = _STRICT

    name: str = Field(min_length=1, pattern=r"^[^\r\n]+$")
    id: Slug
    source_url: HttpsUrl | None
    license: str = Field(min_length=1)
    free_path: str | None = None
    fetch_command: str | None = None
    join_key: str
    fields: list[str]
    consumer_steps: list[ConsumerStep] = Field(min_length=1)
    refresh_cadence: str


def license_problem(license: str, free_path: str | None) -> str | None:
    """Return why a license is refused, or None if permissive or with a free path."""
    restricted = _RESTRICTED.search(license)
    if (free_path or "").strip() or (_PERMISSIVE.search(license) and not restricted):
        return None
    why = "restricted" if restricted else "not a known permissive license"
    return (
        f"refused: license {license!r} is {why} and the form has no free_path; "
        "add free_path with one sentence saying how anyone can get this data for free"
    )


def form_manifest(form: LayerForm) -> LayerManifest:
    """Return a new layer manifest: proposed without a fetch command, else stale."""
    free_path = (form.free_path or "").strip()
    return LayerManifest(
        **form.model_dump(exclude={"free_path"}),
        status="proposed" if form.fetch_command is None else "stale",
        coverage="none",
        snapshot=None,
        known_limits=[f"Free path: {free_path}"] if free_path else [],
    )


def error_lines(err: pydantic.ValidationError) -> list[str]:
    """Return one short line per validation error, led by its dotted location."""
    locs = [(".".join(map(str, e["loc"])), e["msg"]) for e in err.errors()]
    return [f"{loc}: {msg}" if loc else msg for loc, msg in locs]


def load_layer(path: Path) -> LayerManifest:
    """Read and validate one layer manifest; raise YamlError or ValidationError."""
    return LayerManifest.model_validate(read_yaml(path))


def read_index(layers: Path) -> list[IndexEntry]:
    """Return the entries of layers/index.yaml, or [] when the file does not exist."""
    path = layers / "index.yaml"
    return LayerIndex.model_validate(read_yaml(path)).layers if path.exists() else []


def is_active(m: LayerManifest) -> bool:
    """Return True when the layer may feed a run, that is, it is not proposed."""
    return m.status != "proposed"


class InputRef(BaseModel):
    model_config = _STRICT

    id: Slug
    version: Semver
    hash: Hex64


class LayerSnapshotRef(BaseModel):
    model_config = _STRICT

    id: Slug
    date: dt.date
    sha256: Hex64


InputRole = Literal[
    "rules",
    "assumptions",
    "assumption_key",
    "baseline",
    "parcels",
    "ceilings",
    "layer_snapshot",
]


class InputHash(BaseModel):
    """One input of a run: a file (raw bytes hashed), one assumption key, the logical
    parcels of a county chunk, the demand ceilings or a layer snapshot."""

    model_config = _STRICT

    path: str = Field(min_length=1)
    role: InputRole
    key: str | None = None
    sha256: Hex64


class RunManifest(BaseModel):
    model_config = _STRICT

    run_id: RunId
    engine_version: str
    git_commit: GitCommit | None
    rules: InputRef
    assumptions: InputRef
    layer_snapshots: list[LayerSnapshotRef]
    data_snapshot_date: dt.date
    scenarios: list[str] = Field(min_length=1)
    geography: str
    horizon_years: Literal[5, 10]
    draws: int = Field(gt=0)
    seed: int = Field(ge=0)
    outcome_metric: str
    started_at: dt.datetime
    duration_s: float = Field(ge=0)
    status: Literal["unpublished", "published", "archived"]
    counties: list[Annotated[int, Field(ge=11, le=77)]] = Field(default_factory=list)
    counties_per_chunk: int | None = Field(default=None, gt=0)
    inputs: list[InputHash] = Field(default_factory=list)
    outputs: dict[str, Hex64] = Field(default_factory=dict)


def load_run_manifest(path: Path) -> RunManifest:
    """Read and validate one run manifest; raise YamlError or ValidationError."""
    return RunManifest.model_validate(read_yaml(path))


def footer_line(m: RunManifest) -> str:
    """Return the one-line provenance footer printed under every published result."""
    r, a = m.rules, m.assumptions
    return (
        f"engine {m.engine_version} · rules {r.id} {r.version} ({r.hash[:7]}) · "
        f"assumptions {a.id} {a.version} ({a.hash[:7]}) · "
        f"data {m.data_snapshot_date.isoformat()} · seed {m.seed} · "
        f"{m.draws:,} draws · run {m.run_id}"
    )


class Level(BaseModel):
    """The median and 80% interval of one side's level (bill or today) at the
    horizon end, kept beside the bill minus today outcome (lead ruling 9)."""

    model_config = _STRICT

    median: float
    p10: float
    p90: float

    @model_validator(mode="after")
    def _ordered(self) -> "Level":
        _check_interval(self.p10, self.median, self.p90)
        return self


class CountyResult(BaseModel):
    model_config = _STRICT

    scenario: str
    county_fips: CountyFips
    median: float | None
    p10: float | None
    p90: float | None
    bill: Level | None = None
    today: Level | None = None
    parcels_affected: int = Field(ge=0)
    newly_feasible: int = Field(ge=0)
    proxy_zoning: bool
    no_estimate_reason: str | None

    @model_validator(mode="after")
    def _numbers_fit_reason(self) -> "CountyResult":
        numbers = (self.median, self.p10, self.p90)
        if self.no_estimate_reason is not None:
            if any(n is not None for n in numbers):
                raise ValueError("with no_estimate_reason, median, p10, p90 are None")
            if self.bill is not None or self.today is not None:
                raise ValueError("with no_estimate_reason, bill and today are None")
            return self
        if self.median is None or self.p10 is None or self.p90 is None:
            raise ValueError("without no_estimate_reason, median, p10, p90 are set")
        _check_interval(self.p10, self.median, self.p90)
        return self


class FunnelStage(BaseModel):
    model_config = _STRICT

    name: str
    count: int = Field(ge=0)


class YearBand(BaseModel):
    model_config = _STRICT

    year: int = Field(ge=1)
    median: float
    p10: float
    p90: float

    @model_validator(mode="after")
    def _ordered(self) -> "YearBand":
        _check_interval(self.p10, self.median, self.p90)
        return self


class TornadoBar(BaseModel):
    model_config = _STRICT

    assumption_key: str
    low: float
    high: float


class StateResult(BaseModel):
    model_config = _STRICT

    scenario: str
    median: float
    p10: float
    p90: float
    bill: Level | None = None
    today: Level | None = None
    funnel: list[FunnelStage]
    buildout: list[YearBand]
    tornado: list[TornadoBar]
    top_driver: str | None

    @model_validator(mode="after")
    def _ordered(self) -> "StateResult":
        _check_interval(self.p10, self.median, self.p90)
        return self


class ParcelResult(BaseModel):
    model_config = _STRICT

    parcel_id: str
    option: Literal[
        "keep",
        "adu",
        "duplex",
        "triplex_fourplex",
        "small_apartments",
        "transit_multifamily",
    ]
    allowed_today: bool
    allowed_under_bill: bool
    feasible_today: bool
    feasible_under_bill: bool
    p_profit: float = Field(ge=0, le=1)
    breakeven_rent_multiplier: float = Field(gt=0)
    breakeven_cost_multiplier: float = Field(gt=0)
    causing_rules: list[str]
