"""This module defines the layer manifest, the run manifest and the results models.

A layer manifest says where one data layer comes from and whether it is usable.
Session 01 made it; Session 02 added the layer index, the add-layer form and its checks;
Session 03 added the calibration consumer step; Session 05 added the input and output
hashes, counties and chunk size a run manifest needs for b2p reproduce. Session V03
added the licence classes (classify_licence, ships), the state FIPS registry behind the
widened CountyFips and the run manifest's lock_sha, and in review round 2 the
fail-closed restriction rule of classify_licence.
"""

import datetime as dt
import re
import unicodedata
from pathlib import Path
from typing import Annotated, Literal

import pydantic
from pydantic import (
    AfterValidator,
    BaseModel,
    ConfigDict,
    Field,
    StringConstraints,
    model_validator,
)

from b2p.fields import Step
from b2p.rules import Hex64, Semver, Slug, read_yaml

_STRICT = ConfigDict(extra="forbid", allow_inf_nan=False, frozen=True)

# State FIPS codes in use, by two digit prefix. Source: U.S. Census Bureau, ANSI/FIPS
# state codes, https://www.census.gov/library/reference/code-lists/ansi.html, accessed
# 2026-11-05, "State" table (09 Connecticut, 12 Florida, 49 Utah).
STATE_FIPS: dict[str, str] = {"09": "Connecticut", "12": "Florida", "49": "Utah"}


def _registered_state(code: str) -> str:
    """Return a five digit county FIPS code whose state prefix is in STATE_FIPS."""
    if code[:2] not in STATE_FIPS:
        known = ", ".join(sorted(STATE_FIPS))
        raise ValueError(f"state prefix {code[:2]} of {code} is not one of {known}")
    return code


CountyFips = Annotated[
    str, StringConstraints(pattern=r"^[0-9]{5}$"), AfterValidator(_registered_state)
]
GitCommit = Annotated[str, StringConstraints(pattern=r"^[0-9a-f]{7,40}$")]
RunId = Annotated[str, StringConstraints(pattern=r"^[A-Za-z0-9_-]+$")]
HttpsUrl = Annotated[str, StringConstraints(pattern=r"^https://\S+$")]
ConsumerStep = Step | Literal["map", "calibration"]

# The licence classes of 06-DESIGN D-2.4 and D-4.9, plus fetch-only (used in runs,
# never shipped) and unclassified (anything else; the data.lock writer refuses it).
LicenceClass = Literal[
    "refused",
    "share-alike",
    "public-record",
    "attribution",
    "permissive",
    "fetch-only",
    "unclassified",
]
# classify_licence first NFKC-normalises the text, so fullwidth and other compatibility
# forms (fullwidth "CC BY-NC", U+FF23 and the like) read as their plain letters (review
# round 2, BUG-D). It then casefolds the text and keeps only its runs of a to z and of
# 0 to 9 as tokens, joined by one space with a space at each end, so "CC BY-NC 4.0",
# "CC_BY_NC", "CC.BY/NC", "(NC)" and "CC-BY-NC4.0" all read " cc by nc ... " (review
# round 1, BUG-A and BUG-C). Every pattern below starts at a token, which the compiled
# class pattern enforces with one leading literal space; that literal prefix lets the
# regex engine skip ahead to spaces, about ten times faster than a leading \b.
_TOKEN = re.compile(r"[a-z]+|[0-9]+")
_CC = r"(?:cc|creative ?commons)"
# A text that names a Creative Commons licence (any spelling, glued or a CC URL path).
# In such a text a lone "nc" or "nd" token is refused and a lone "sa" token is
# share-alike, wherever it stands ("CC BY 4.0 NC", "Creative Commons Attribution (NC)").
_NAMES_CC = re.compile(
    rf" (?:{_CC} ?(?:by|attribution|licen[cs]es?)|ccby[a-z]*|by ?(?:sa|nc|nd))\b"
)
_CC_TOKENS: dict[str, tuple[str, ...]] = {
    "refused": (" nc ", " nd "),
    "share-alike": (" sa ",),
}
# Checked in this order; the first class whose pattern matches wins. Refused comes
# first (NonCommercial, NoDerivatives, commercial-use limits, closed), then share-alike,
# so a bare "cc by" never classes CC-BY-SA, CC-BY-NC or CC-BY-ND (D-2.4 and ballot
# fold-in FI-2), and a refused phrase wins over any permissive word in the same text.
# Each entry starts at a token; the leading space is added when the class compiles.
_CLASS_SOURCES: tuple[tuple[LicenceClass, tuple[str, ...]], ...] = (
    (
        "refused",
        (
            # NonCommercial or NoDerivatives next to "by" ("cc by nc", "by nc nd",
            # "by sa nc", the URL path "licenses by nc 4 0") or glued ("ccbync").
            r"(?:cc ?)?by ?(?:sa ?)?n[cd]\b",
            r"ccby[a-z]*n[cd]\b",
            r"non ?commercial\b",
            r"no ?deriv(?:ative)?s?\b",
            r"derivative works? (?:are |is )?(?:not permitted|not allowed|prohibited"
            r"|forbidden)\b",
            r"(?:may|must|shall|can|do) ?not (?:[a-z0-9]+ ){0,15}?(?:create|make"
            r"|produce|prepare) derivative works?\b",
            # Commercial-use limits (review round 1, BUG-B).
            r"commercial use (?:is |are )?(?:prohibited|forbidden|not permitted"
            r"|not allowed)\b",
            r"no commercial\b",
            r"not for commercial\b",
            r"except (?:for )?commercial\b",
            r"personal use only\b",
            r"not for resale\b",
            r"educational use only\b",
            r"non ?profit use only\b",
            r"proprietary\b",
            r"all rights reserved\b",
            r"log ?in required\b",
            r"requires? (?:a )?(?:log ?in|sign ?in|paid account)\b",
            r"paid (?:access|subscription|licen[cs]e)\b",
            r"subscription required\b",
            r"(?:by|upon|on) request only\b",
        ),
    ),
    (
        "share-alike",
        (
            r"(?:cc ?)?by ?sa\b",
            r"ccby[a-z]*sa\b",
            r"share ?alike\b",
            r"odbl\b",
            r"open database licen[cs]e\b",
        ),
    ),
    (
        "fetch-only",
        (
            r"no redistribution\b",
            r"not for (?:re)?distribution\b",
            r"do not (?:re)?distribute\b",
            r"may not (?:be )?(?:re)?distribut",
            r"(?:re)?distribution (?:is )?(?:not permitted|not allowed|prohibited)\b",
            r"do not republish\b",
            r"copyright reserved\b",
        ),
    ),
    (
        "public-record",
        (
            r"public records?\b",
            r"(?:s|section|chapter|ch|statutes?) 119\b",
        ),
    ),
    (
        # Reached only when no refused or share-alike pattern matched, so any "cc by"
        # left here carries no nc, nd or sa token.
        "attribution",
        (
            rf"{_CC} ?by\b",
            r"creative ?commons attribution\b",
            r"creative ?commons org licenses by\b",
        ),
    ),
    (
        "permissive",
        (
            r"public domain\b",
            r"cc 0\b",
            r"cc zero\b",
            r"u ?s government work\b",
            r"united states government work\b",
            r"mit\b",
            r"apache\b",
            r"bsd\b",
            r"open government\b",
        ),
    ),
)
_CLASS_PATTERNS: tuple[tuple[LicenceClass, re.Pattern[str]], ...] = tuple(
    (name, re.compile(" (?:" + "|".join(parts) + ")")) for name, parts in _CLASS_SOURCES
)
# _classify runs the refused pattern on its own, then the other classes in order.
_REFUSED = dict(_CLASS_PATTERNS)["refused"]
_AFTER_REFUSED = tuple(item for item in _CLASS_PATTERNS if item[0] != "refused")
SHIPPED_CLASSES: frozenset[LicenceClass] = frozenset({"permissive", "attribution"})

# Review round 2 (BUG-B2): the fail-closed restriction rule. A restriction word is any
# word containing "commerc" (commercial, commercially, noncommercial, ecommerce), the
# words "profit", "nonprofit" and "nonprofits" ("non-profit" and "for-profit" read
# "non profit" and "for profit"), or any word starting with "resal", "resell" or
# "deriv" (resale, reselling, derivative, derivatives, derivs, derived), or "resold".
# "profits" is not one: "loss of anticipated profits" in the acsc-boundaries liability
# disclaimer limits no use. A text with a restriction word outside every allow phrase
# is refused, whatever permissive, attribution, public-record or fetch-only words it
# also has. The tests in test_licence_classes.py pin the rule. A plain substring test
# finds "commerc" anywhere; one regex, anchored on the leading space every token has
# in the token form, finds the other words. Together they run faster than one regex
# or eight substring tests.
_RESTRICTION = re.compile(r" (?:profit |nonprofits? |res(?:old |al|ell)|deriv)")
# The only phrases that lift a restriction word. A phrase does not count right after a
# negation (no, not, non, nor, never, cannot, without, or the t of don't, can't) or
# right before a word that adds a condition (only, with, upon, if, subject, ...); the
# possessive ?+ stops "including commercial use only" from matching without its "use".
_ALLOW_PHRASES: tuple[str, ...] = (
    r"commercial use (?:is |are )?(?:permitted|allowed)",
    r"(?:for any purpose )?including commercial(?: uses?| purposes?)?+",
    r"derivative works? (?:are |is )?(?:permitted|allowed)",
    r"may create derivative works?",
)
# The lookbehinds sit after the phrase's leading literal space, so the regex engine
# can skip ahead to spaces; each one checks the word before that space.
_NEGATED = "".join(
    f"(?<! {word} )"
    for word in ("no", "not", "non", "nor", "never", "cannot", "without", "t")
)
_CONDITION = (
    r"(?! (?:only|with|upon|if|when|where|subject|provided|unless|except|after|by"
    r"|under|but|on|for|to|at|via|pending|following|per)\b)"
)
_ALLOWED = re.compile(
    " " + _NEGATED + "(?:" + "|".join(_ALLOW_PHRASES) + ")" + _CONDITION + r"\b"
)


def _normalise(text: str) -> str:
    """Return the token form classify_licence matches against (see _TOKEN)."""
    folded = unicodedata.normalize("NFKC", text).casefold()
    return " " + " ".join(_TOKEN.findall(folded)) + " "


def _has_restriction_word(normal: str) -> bool:
    return "commerc" in normal or _RESTRICTION.search(normal) is not None


def _classify(normal: str) -> LicenceClass:
    # The refused patterns run first, as before, so an already refused text skips the
    # allow-phrase pass. A restriction word outside every allow phrase is refused next.
    if _REFUSED.search(normal):
        return "refused"
    if _has_restriction_word(normal) and _has_restriction_word(
        _ALLOWED.sub(" ", normal)
    ):
        return "refused"
    names_cc = _NAMES_CC.search(normal) is not None
    if names_cc and any(tok in normal for tok in _CC_TOKENS["refused"]):
        return "refused"
    for name, pattern in _AFTER_REFUSED:
        if pattern.search(normal):
            return name
        if names_cc and any(tok in normal for tok in _CC_TOKENS.get(name, ())):
            return name
    return "unclassified"


def classify_licence(text: str) -> LicenceClass:
    """Return the licence class of a licence text: refused when a restriction word
    stands outside every allow phrase, else the first class, in the order of
    _CLASS_PATTERNS, with a pattern in the normalised text (or, in a text naming a
    Creative Commons licence, one of its _CC_TOKENS), else unclassified."""
    return _classify(_normalise(text))


def ships(licence_class: str) -> bool:
    """Return True when data of this class may ship as a release asset (D-4.9):
    permissive and attribution only; share-alike is a note, never a shipped asset."""
    return licence_class in SHIPPED_CLASSES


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
    """Return why a license is refused, or None when it may be added.

    A refused class (NonCommercial, NoDerivatives, a commercial, profit, resale or
    derivative-use limit, closed) is refused even with a free path (D-2.4), and so is
    an unclassified text with any restriction word, even inside an allow phrase; any
    other unclassified text needs a free_path sentence; every other class is
    accepted."""
    normal = _normalise(license)
    licence_class = _classify(normal)
    if licence_class == "refused" or (
        licence_class == "unclassified" and _has_restriction_word(normal)
    ):
        return (
            f"refused: license {license!r} is restricted (NonCommercial, "
            "NoDerivatives, a commercial, profit, resale or derivative-use limit, "
            "proprietary or closed access); a free_path does not lift this refusal"
        )
    if (free_path or "").strip() or licence_class != "unclassified":
        return None
    return (
        f"refused: license {license!r} is not a known licence class and the form has "
        "no free_path; add free_path with one sentence saying how anyone can get this "
        "data for free"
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
    # The data.lock sha the run's store was built from; None on legacy data.
    lock_sha: Hex64 | None = None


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
