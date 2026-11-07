"""This module defines the evidence library: the uptake studies and the limitations.

The library lives in evidence/studies.yaml so a housing reviewer can edit it without
code; the loader refuses an entry that breaks a rule (an implied rate with no eligible
base, an estimate tagged verified, a plain http link). Session 06 made it; WP2 added
derive_prior and priors_payload, which tie the take-up keys to the studies they cite.
Session V07 added the builder-response (beta) evidence row, its loader refusals and
screen_reforms, the D-1.4 reform screen (06-DESIGN D-1.4, D-1.33).
"""

import datetime as dt
from dataclasses import dataclass
from pathlib import Path
from typing import Annotated, Any, Literal

from pydantic import (
    BaseModel,
    BeforeValidator,
    ConfigDict,
    Field,
    StringConstraints,
    field_validator,
    model_validator,
)

from b2p.assumptions import AssumptionSet, LognormalBounds
from b2p.download import REPO
from b2p.draws import TAKE_UP_GROUPS, TAKE_UP_KEYS, percentile_value
from b2p.rules import HttpsUrl, Semver, read_yaml

EVIDENCE = REPO / "evidence" / "studies.yaml"
# A take-up key cites its studies as "evidence/studies.yaml: id, id, ..." in source.ref.
REF_PREFIX = "evidence/studies.yaml:"

_STRICT = ConfigDict(extra="forbid", allow_inf_nan=False, frozen=True)

# Study and limitation ids use underscores (ca_adu_2016_2025), the form the plan names.
EvidenceId = Annotated[str, StringConstraints(pattern=r"^[a-z][a-z0-9_]*$")]
Text = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1)]
ReformType = Literal[
    "adu",
    "gentle_density",
    "by_right_multifamily",
    "broad_upzoning",
    "lot_size",
    "process",
    "impact_fees",
]
Prior = Literal["adu", "missing_middle", "multifamily"]


def _year_as_text(value: object) -> object:
    """A reviewer may type years: 2024 (a YAML number); read it as the text "2024"."""
    if isinstance(value, int) and not isinstance(value, bool):
        return str(value)
    return value


Years = Annotated[
    str,
    BeforeValidator(_year_as_text),
    StringConstraints(pattern=r"^\d{4}(-\d{4})?$"),
]

# --- V07: builder-response (beta) evidence rows (06-DESIGN D-1.4) ---

NOT_FOUND = "NOT FOUND"
# Placeholder words compared on letters and digits only, so "N/A", "n.a.", "NOT_FOUND",
# "not-found", "-", "?" and empty text all match; each is read as NOT FOUND.
_PLACEHOLDERS = frozenset(
    {"", "notfound", "na", "none", "nil", "null", "nan", "unknown", "tbd", "tba"}
)


def _is_placeholder(text: str) -> bool:
    return "".join(ch for ch in text.lower() if ch.isalnum()) in _PLACEHOLDERS


NotFound = Literal["NOT FOUND"]
StrictPositive = Annotated[float, Field(strict=True, gt=0)]
StrictReal = Annotated[float, Field(strict=True)]
# D-1.33: the Florida Housing Middle Market certificates count units already built.
EXISTING_UNITS_LABEL = "existing units, not new supply"
# A row that is not a mixture candidate is a check, never counted (D-1.4(b)).
CHECK_ONLY = "check only (not a mixture candidate)"
CASE_ESTIMATE = "c: estimate sweep"
CASE_MIXTURE = "d: mixture"
# The horizon (years after the reform) the prior needs: years 1 to 5 (D-1.4(b)).
PRIOR_HORIZON_YEARS = 5.0


class BetaRow(BaseModel):
    """What one study says about the builder response (D-1.4(a)); a field the opened
    source does not show is the text NOT FOUND, never a guess."""

    model_config = _STRICT

    reform_id: EvidenceId | NotFound
    # True when the row is put forward for the beta prior; the loader then refuses
    # it unless every field the prior needs is present (D-1.4(b)).
    mixture_candidate: bool
    # capacity = an allowed-capacity (upzoning) study; cost_side_check = a fee or
    # parking study, a check on the cost channel only (D-1.4 identification limit).
    role: Literal["capacity", "cost_side_check"]
    # Tier for the case (d) weights: RD/DiD > PSM > descriptive.
    design_tier: Literal["rd_did", "psm", "descriptive"] | NotFound
    numerator: Text
    numerator_type: Literal["stock", "flow"] | NotFound
    denominator: Text
    elasticity: StrictReal | NotFound
    se: StrictPositive | NotFound
    se_tag: Literal["stated", "estimate"] = "stated"
    se_formula: Text | None = None
    horizon_years: StrictPositive | NotFound
    # True when the study reports a time path; elasticity then holds its years 1-5
    # cumulative value (D-1.4(b)).
    time_path: bool = False
    page: Text
    journal_version_opened: Text
    note: str | None = None

    @field_validator("*", mode="before")
    @classmethod
    def _canonical_not_found(cls, value: object) -> object:
        """Read any spelling of NOT FOUND (case, spaces, tabs) and any placeholder word
        (n/a, none, -, empty, unknown, tbd, ...) as the canonical text, so a placeholder
        can never pass as a real denominator, reform_id or value (V07 fix round)."""
        if isinstance(value, str) and _is_placeholder(value):
            return NOT_FOUND
        return value

    @model_validator(mode="after")
    def _se_estimate_has_formula(self) -> "BetaRow":
        if self.se_tag == "estimate" and self.se_formula is None:
            raise ValueError("an se tagged estimate needs its se_formula")
        return self

    def missing_for_prior(self) -> list[str]:
        """Names of the fields the prior needs that are NOT FOUND."""
        fields = {
            "se": self.se,
            "reform_id": self.reform_id,
            "denominator": self.denominator,
            "horizon_years": self.horizon_years,
            "numerator_type": self.numerator_type,
            "elasticity": self.elasticity,
            "design_tier": self.design_tier,
        }
        return [name for name, value in fields.items() if value == NOT_FOUND]


class Study(BaseModel):
    """One study; implied rates are in percent of the eligible base per year."""

    model_config = _STRICT

    id: EvidenceId
    title: Text
    place: Text
    years: Years
    reform_type: ReformType
    measured_effect: Text
    implied_pct_per_year_low: float | None = None
    implied_pct_per_year_high: float | None = None
    eligible_base: Text | None = None
    derived: bool
    informs: list[Prior] = Field(default_factory=list)
    confidence: Literal["high", "medium", "low"]
    url: HttpsUrl
    opened: dt.date
    tag: Literal["verified", "estimate"]
    research_ref: Text
    note: str | None = None
    # V07 (D-1.33): a plain label shown with the study (today only existing units).
    label: Literal["existing units, not new supply"] | None = None
    # V07 (D-1.4): the builder-response evidence row; None = not screened for beta.
    beta_row: BetaRow | None = None

    @model_validator(mode="after")
    def _study_is_honest(self) -> "Study":
        low, high = self.implied_pct_per_year_low, self.implied_pct_per_year_high
        if (low is None) != (high is None):
            raise ValueError(f"{self.id}: set both implied rate bounds or neither")
        if low is not None and high is not None:
            if not 0 < low <= high:
                raise ValueError(
                    f"{self.id}: implied rates must satisfy 0 < low <= high, "
                    f"got {low} and {high}"
                )
            if self.eligible_base is None:
                raise ValueError(f"{self.id}: an implied rate needs its eligible_base")
        if self.derived and self.tag != "estimate":
            raise ValueError(f"{self.id}: our own derived rate must be tagged estimate")
        if self.tag == "estimate" and self.confidence != "low":
            raise ValueError(f"{self.id}: an estimate must have confidence low")
        row = self.beta_row
        if row is not None and row.mixture_candidate:
            missing = row.missing_for_prior()
            if missing:
                raise ValueError(
                    f"{self.id}: a mixture candidate lacks {', '.join(missing)} "
                    "(D-1.4(b): set them from the opened source or set "
                    "mixture_candidate false)"
                )
            if self.derived:
                raise ValueError(
                    f"{self.id}: a derived row cannot be a mixture candidate "
                    "(our own arithmetic is a check only, D-1.4(b))"
                )
            if row.role == "cost_side_check":
                raise ValueError(
                    f"{self.id}: a cost-side check study cannot be a mixture "
                    "candidate (beta is identified from capacity studies, D-1.4)"
                )
        return self


class Limitation(BaseModel):
    model_config = _STRICT

    id: EvidenceId
    text: Text
    affects: list[Text] = Field(min_length=1)


class EvidenceLibrary(BaseModel):
    model_config = _STRICT

    version: Semver
    studies: list[Study] = Field(min_length=1)
    limitations: list[Limitation] = Field(min_length=1)

    @model_validator(mode="after")
    def _ids_unique(self) -> "EvidenceLibrary":
        for kind, ids in (
            ("study", [s.id for s in self.studies]),
            ("limitation", [x.id for x in self.limitations]),
        ):
            seen: set[str] = set()
            for item_id in ids:
                if item_id in seen:
                    raise ValueError(f"duplicate {kind} id: {item_id}")
                seen.add(item_id)
        owner: dict[str, str] = {}
        for s in self.studies:
            row = s.beta_row
            if row is None or not row.mixture_candidate:
                continue
            if row.reform_id in owner:
                raise ValueError(
                    f"reform {row.reform_id} counted twice: mixture candidates "
                    f"{owner[row.reform_id]} and {s.id}; keep one row per reform_id "
                    "(D-1.4(b))"
                )
            owner[row.reform_id] = s.id
        return self


def load_evidence(path: Path = EVIDENCE) -> EvidenceLibrary:
    """Read and validate the evidence library; raise YamlError or ValidationError."""
    return EvidenceLibrary.model_validate(read_yaml(path))


def derive_prior(lib: EvidenceLibrary, group: str) -> tuple[float, float] | None:
    """Return (low, high) as fractions per year: the lowest low and highest high
    implied rate over the verified studies informing group (percent / 100); None when
    no verified study informing it carries a rate (multifamily today)."""
    rates = [
        (s.implied_pct_per_year_low, s.implied_pct_per_year_high)
        for s in lib.studies
        if s.tag == "verified" and group in s.informs
    ]
    lows = [lo for lo, _ in rates if lo is not None]
    highs = [hi for _, hi in rates if hi is not None]
    if not lows or not highs:
        return None
    return min(lows) / 100.0, max(highs) / 100.0


def _cited(lib: EvidenceLibrary, key: str, ref: str | None) -> list[dict[str, str]]:
    """Return id, title, tag and url of each study a key's ref names, in ref order."""
    text = (ref or "").strip()
    if not text.startswith(REF_PREFIX):
        raise ValueError(f"{key}: source ref must start with {REF_PREFIX!r}: {ref!r}")
    ids = [x.strip() for x in text[len(REF_PREFIX) :].split(",") if x.strip()]
    by_id = {s.id: s for s in lib.studies}
    unknown = [x for x in ids if x not in by_id]
    if unknown or not ids:
        raise ValueError(
            f"{key}: source ref names no study or unknown studies: "
            f"{', '.join(unknown) or 'none'}"
        )
    return [
        {
            "id": x,
            "title": by_id[x].title,
            "tag": by_id[x].tag,
            "url": str(by_id[x].url),
        }
        for x in ids
    ]


def priors_payload(lib: EvidenceLibrary, s: AssumptionSet) -> list[dict[str, Any]]:
    """Return one entry per take-up key (TAKE_UP_GROUPS order) for the Evidence screen:
    key, group, value, p10, p90, unit, source_tag, evidence_bounds (derive_prior as
    [low, high] or None) and the studies its source ref cites. Raise ValueError when
    a key is missing or its ref names an unknown study."""
    by_key = {a.key: a for a in s.assumptions}
    out: list[dict[str, Any]] = []
    for group, key in zip(TAKE_UP_GROUPS, TAKE_UP_KEYS, strict=True):
        a = by_key.get(key)
        if a is None:
            raise ValueError(f"assumption set {s.id} {s.version} lacks {key}")
        dist = a.distribution
        if isinstance(dist, LognormalBounds):
            p10, p90 = dist.p10, dist.p90
        else:
            p10, p90 = percentile_value(a, 0.1), percentile_value(a, 0.9)
        prior = derive_prior(lib, group)
        out.append(
            {
                "key": key,
                "group": group,
                "value": a.value,
                "p10": p10,
                "p90": p90,
                "unit": a.unit,
                "source_tag": "verified" if a.source.verified else "estimate",
                "evidence_bounds": None if prior is None else list(prior),
                "studies": _cited(lib, key, a.source.ref),
            }
        )
    return out


@dataclass(frozen=True, slots=True)
class ScreenRow:
    """One study's D-1.4(b) screen result: qualifies, and every reason it does not."""

    study_id: str
    reform_id: str | None
    qualifies: bool
    reasons: tuple[str, ...]
    warnings: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class ReformScreen:
    rows: tuple[ScreenRow, ...]
    qualifying_reforms: int
    # CASE_ESTIMATE (fewer than 2 reforms, D-1.4(c)) or CASE_MIXTURE (D-1.4(d)).
    case: str


def _row_reasons(s: Study, row: BetaRow) -> list[str]:
    """Every D-1.4(b) reason a row cannot enter the prior, in a fixed order."""
    reasons: list[str] = []
    if not row.mixture_candidate:
        reasons.append(CHECK_ONLY)
    if s.derived:
        reasons.append("derived")
    if row.role == "cost_side_check":
        reasons.append("cost-side check only")
    if row.denominator == NOT_FOUND:
        reasons.append("no capacity denominator")
    if row.se == NOT_FOUND:
        reasons.append("no SE")
    h = row.horizon_years
    if isinstance(h, str):
        reasons.append("horizon NOT FOUND")
    elif h < PRIOR_HORIZON_YEARS:
        reasons.append("horizon misses years 1-5")
    elif h > PRIOR_HORIZON_YEARS and not row.time_path:
        reasons.append("horizon longer than 5 years with no years 1-5 value")
    other = [
        name
        for name in row.missing_for_prior()
        if name not in ("se", "denominator", "horizon_years")
    ]
    if other:
        reasons.append(f"NOT FOUND fields: {', '.join(other)}")
    return reasons


def screen_reforms(lib: EvidenceLibrary) -> ReformScreen:
    """Screen every study against D-1.4(b) and count independent qualifying reforms.

    Only a mixture candidate can qualify: a row qualifies when it has no reason against
    it and its reform is not already counted by an earlier qualifying row (library
    order). Pure: reads lib only."""
    rows: list[ScreenRow] = []
    counted: dict[str, str] = {}
    for s in lib.studies:
        row = s.beta_row
        if row is None:
            rows.append(ScreenRow(s.id, None, False, ("no evidence row",), ()))
            continue
        reasons = _row_reasons(s, row)
        reform = None if row.reform_id == NOT_FOUND else row.reform_id
        if not reasons and reform is not None and reform in counted:
            reasons.append(f"duplicate reform ({reform} counted by {counted[reform]})")
        warnings: list[str] = []
        if row.journal_version_opened.lower().startswith(("no", NOT_FOUND.lower())):
            warnings.append(f"journal version not opened: {row.journal_version_opened}")
        if row.se_tag == "estimate":
            warnings.append(f"SE is an estimate: {row.se_formula}")
        qualifies = False
        if not reasons and reform is not None:
            qualifies = True
            counted[reform] = s.id
        rows.append(ScreenRow(s.id, reform, qualifies, tuple(reasons), tuple(warnings)))
    n = len(counted)
    return ReformScreen(tuple(rows), n, CASE_MIXTURE if n >= 2 else CASE_ESTIMATE)
