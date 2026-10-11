"""This module defines the evidence library: the uptake studies and the limitations.

The library lives in evidence/studies.yaml so a housing reviewer can edit it without
code; the loader refuses an entry that breaks a rule (an implied rate with no eligible
base, an estimate tagged verified, a plain http link). Session 06 made it.
"""

import datetime as dt
from pathlib import Path
from typing import Annotated, Literal

from pydantic import (
    BaseModel,
    BeforeValidator,
    ConfigDict,
    Field,
    StringConstraints,
    model_validator,
)

from b2p.download import REPO
from b2p.manifests import HttpsUrl
from b2p.rules import Semver, read_yaml

EVIDENCE = REPO / "evidence" / "studies.yaml"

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
        return self


def load_evidence(path: Path = EVIDENCE) -> EvidenceLibrary:
    """Read and validate the evidence library; raise YamlError or ValidationError."""
    return EvidenceLibrary.model_validate(read_yaml(path))
