"""This module defines the rules file model, its safe YAML loader and its content hash.

A rules file records what a bill, ordinance or synthetic scenario changes.
Session 01 made it so every later session reads rules through the same checked contract.
Session V09 added source.authoring and the provider host and model (D-4.11, A1-2), and
made the review gate binding: approved or edited needs reviewer and reviewed_at.
"""

import datetime as dt
import hashlib
import json
from pathlib import Path
from typing import Annotated, Literal

import yaml
from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    StringConstraints,
    ValidationInfo,
    field_validator,
    model_validator,
)

from b2p.fields import REGISTRY, ValueType, is_known_field
from b2p.options import BUILD_OPTIONS, R_DEV_CLASSES

MAX_YAML_BYTES = 1_048_576
MAX_YAML_DEPTH = 100

_STRICT = ConfigDict(extra="forbid", allow_inf_nan=False, frozen=True)

Hex64 = Annotated[str, StringConstraints(pattern=r"^[0-9a-f]{64}$")]
Semver = Annotated[str, StringConstraints(pattern=r"^\d+\.\d+\.\d+$")]
Slug = Annotated[str, StringConstraints(pattern=r"^[a-z0-9][a-z0-9-]*$")]
# Moved from b2p.manifests (which re-exports it) in session V06 WP2, so b2p.states
# does not load the manifest models on the light CLI import path.
HttpsUrl = Annotated[str, StringConstraints(pattern=r"^https://\S+$")]
Scalar = bool | int | float | str


class YamlError(ValueError):
    """Raised when a YAML file is refused before any model validation."""


def _refuse_duplicate_keys(
    loader: yaml.constructor.SafeConstructor, node: yaml.MappingNode, deep: bool
) -> None:
    keys = [loader.construct_object(k, deep=deep) for k, _ in node.value]
    for i, key in enumerate(keys):
        if key in keys[:i]:
            raise YamlError(f"duplicate key {key!r}")


class _PyNoAliasLoader(yaml.SafeLoader):
    """Pure-Python safe loader: no anchors, aliases, duplicate keys or deep nesting."""

    depth = 0

    def compose_node(self, parent: yaml.Node | None, index: int) -> yaml.Node | None:
        event: object = self.peek_event()  # type: ignore[no-untyped-call]
        if isinstance(event, yaml.AliasEvent) or getattr(event, "anchor", None):
            raise YamlError("YAML anchors and aliases are not allowed")
        if self.depth >= MAX_YAML_DEPTH:
            raise YamlError(f"YAML is nested too deeply (over {MAX_YAML_DEPTH} levels)")
        self.depth += 1
        try:
            return super().compose_node(parent, index)
        finally:
            self.depth -= 1

    def construct_mapping(self, node: yaml.MappingNode, deep: bool = False) -> dict:  # type: ignore[type-arg]
        _refuse_duplicate_keys(self, node, deep)
        return super().construct_mapping(node, deep=deep)


# libyaml parses about 5 to 9 times faster than pure Python (Session 07 recheck PERF-2).
# Its composer runs in C, so the anchor, alias and depth guards run as one scan of the
# C event stream before the load; the duplicate-key guard stays in the constructor.
_NODE_EVENTS = (yaml.ScalarEvent, yaml.MappingStartEvent, yaml.SequenceStartEvent)
_START_EVENTS = (yaml.MappingStartEvent, yaml.SequenceStartEvent)
_END_EVENTS = (yaml.MappingEndEvent, yaml.SequenceEndEvent)

if yaml.__with_libyaml__:

    class _CNoAliasLoader(yaml.CSafeLoader):
        """libyaml safe loader whose constructor refuses duplicate keys."""

        def construct_mapping(
            self, node: yaml.MappingNode, deep: bool = False
        ) -> dict[object, object]:
            _refuse_duplicate_keys(self, node, deep)
            return super().construct_mapping(node, deep=deep)

    def _scan_guards(text: str) -> None:
        """Refuse anchors, aliases and deep nesting as the pure-Python loader does."""
        parser = yaml.CSafeLoader(text)
        try:
            depth = 0
            documents = 0
            while True:
                event = parser.get_event()
                if isinstance(event, _NODE_EVENTS):
                    if event.anchor is not None:
                        raise YamlError("YAML anchors and aliases are not allowed")
                    if depth >= MAX_YAML_DEPTH:
                        raise YamlError(
                            f"YAML is nested too deeply (over {MAX_YAML_DEPTH} levels)"
                        )
                    if isinstance(event, _START_EVENTS):
                        depth += 1
                elif isinstance(event, _END_EVENTS):
                    depth -= 1
                elif isinstance(event, yaml.AliasEvent):
                    raise YamlError("YAML anchors and aliases are not allowed")
                elif isinstance(event, yaml.DocumentStartEvent):
                    documents += 1
                    if documents > 1:
                        return  # the load refuses a second document as invalid YAML
                elif isinstance(event, yaml.StreamEndEvent):
                    return
        finally:
            parser.dispose()

    _NoAliasLoader: type = _CNoAliasLoader
else:  # pragma: no cover - only without a libyaml build

    def _scan_guards(text: str) -> None:
        """The pure-Python loader runs the guards while it composes."""

    _NoAliasLoader = _PyNoAliasLoader


def read_yaml(path: Path) -> dict[str, object]:
    """Read one YAML mapping; refuse large, empty, aliased or non-mapping files."""
    size = path.stat().st_size
    if size > MAX_YAML_BYTES:
        raise YamlError(f"{path.name} is {size} bytes; files over 1 MB are refused")
    try:
        text = path.read_text(encoding="utf-8")
    except UnicodeDecodeError as exc:
        raise YamlError(f"{path.name} is not UTF-8 text: {exc}") from exc
    return _load_mapping(text, path.name)


def parse_yaml(text: str, name: str) -> dict[str, object]:
    """Parse YAML text with the same guards as read_yaml (name labels the errors):
    over 1 MB of UTF-8, empty, aliased, too deep, duplicate keys or not a mapping is
    refused. Session V05b added it for text that is not read from a file."""
    # A character is at most 4 UTF-8 bytes, so most text skips the encode.
    if len(text) * 4 > MAX_YAML_BYTES:
        size = len(text.encode("utf-8", "surrogatepass"))
        if size > MAX_YAML_BYTES:
            raise YamlError(f"{name} is {size} bytes; files over 1 MB are refused")
    return _load_mapping(text, name)


def _load_mapping(text: str, name: str) -> dict[str, object]:
    """The one guarded load: libyaml event scan, then the safe no-alias loader."""
    try:
        _scan_guards(text)
        data = yaml.load(text, Loader=_NoAliasLoader)  # noqa: S506 (SafeLoader subclass)
    except yaml.YAMLError as exc:
        raise YamlError(f"{name} is not valid YAML: {exc}") from exc
    if data is None:
        raise YamlError(f"{name} is empty")
    if not isinstance(data, dict):
        kind = type(data).__name__
        raise YamlError(f"{name} must hold a mapping at the top level, not {kind}")
    return data


def content_hash(data: object) -> str:
    """Return the SHA-256 hex digest of the data as canonical JSON."""
    text = json.dumps(
        data, sort_keys=True, separators=(",", ":"), ensure_ascii=False, default=str
    )
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


class Source(BaseModel):
    model_config = _STRICT

    # The document type; the evidence-quote check runs for bill and ordinance.
    kind: Literal["synthetic", "bill", "ordinance"]
    # D-4.11 G257 (Session V09): how the rules were written, kept apart from kind
    # so a hand-written bill file still has its quotes checked.
    authoring: Literal["compiled", "hand_written"] = "compiled"
    # A1-2 (Session V09): the provider host and model id a compiled draft's answers
    # came from; never a key. None for a hand-written file or an older draft.
    provider_host: str | None = None
    provider_model: str | None = None
    bill_number: str | None = None
    session_year: int | None = None
    status: Literal["filed", "passed", "enrolled", "enacted", "repealed", "synthetic"]
    effective_date: dt.date | None = None
    sunset_date: dt.date | None = None
    text_hash: Hex64 | None = None

    @model_validator(mode="after")
    def _hand_written_names_no_provider(self) -> "Source":
        if self.authoring == "hand_written" and (
            self.provider_host is not None or self.provider_model is not None
        ):
            raise ValueError(
                "a hand_written source names no provider_host or provider_model"
            )
        return self


class Scope(BaseModel):
    model_config = _STRICT

    applies_to: Literal["state", "county", "municipality"]
    jurisdictions: list[str] = Field(min_length=1)
    thresholds: dict[str, Scalar] = Field(default_factory=dict)
    # A1-6 (Session V07): which land of a county scope the file covers. None means
    # the default of effective_county_area: unincorporated for an ordinance, the
    # whole county for a bill (a state bill naming counties) or a synthetic file.
    # The compiler flags it for review. Only a county scope may set it.
    county_area: Literal["unincorporated", "whole_county"] | None = None
    # V27a-FIX (lead decision 2026-11-16): the building options the file's rules
    # reach, an allow-list (b2p.options names, checked when a run loads the file).
    # Every other option keeps today's rules under the bill. None: every option
    # (every file before V27a-FIX). options_note quotes why. Both are left out of
    # dumps when None, so other files keep their bytes and hashes.
    # V27a-FIX (lead check): the names are the registry's build options, an enum in
    # the JSON Schema, so a misspelling is refused when the file is read.
    options: list[Literal[BUILD_OPTIONS]] | None = Field(  # type: ignore[valid-type]
        default=None, min_length=1, exclude_if=lambda v: v is None
    )
    options_note: str | None = Field(default=None, exclude_if=lambda v: v is None)

    @model_validator(mode="after")
    def _options_note_needs_options(self) -> "Scope":
        if self.options_note is not None and self.options is None:
            raise ValueError("scope.options_note needs scope.options")
        if self.options is not None and len(set(self.options)) != len(self.options):
            raise ValueError("scope.options lists an option twice")
        return self

    @model_validator(mode="after")
    def _county_area_only_for_counties(self) -> "Scope":
        if self.county_area is not None and self.applies_to != "county":
            raise ValueError(
                "scope.county_area applies to a county scope only, not "
                f"{self.applies_to}"
            )
        return self

    @field_validator("jurisdictions")
    @classmethod
    def _jurisdictions_match_level(
        cls, value: list[str], info: ValidationInfo
    ) -> list[str]:
        # The state code and code patterns come from the active state pack (A2-3);
        # imported here because b2p.states reads its pack through this module.
        from b2p import states

        pack = states.active()
        level = info.data.get("applies_to")
        if level == "state" and value != [pack.state_fips]:
            raise ValueError(
                f'scope.jurisdictions must be exactly ["{pack.state_fips}"] for a'
                " state scope"
            )
        pattern = pack.jurisdiction_patterns.get(str(level))
        if pattern is not None:
            bad = [code for code in value if not pattern.match(code)]
            if bad:
                raise ValueError(
                    f"scope.jurisdictions holds non-{pack.name} {level} codes: {bad}"
                )
        return value


class Narrowing(BaseModel):
    model_config = _STRICT

    use_codes: list[str] = Field(default_factory=list)
    zoning_classes: list[str] = Field(default_factory=list)


class Citation(BaseModel):
    model_config = _STRICT

    clause: str
    line_start: int | None = Field(default=None, ge=1)
    line_end: int | None = Field(default=None, ge=1)

    @field_validator("clause")
    @classmethod
    def _clause_not_blank(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("citation.clause must not be blank")
        return value

    @model_validator(mode="after")
    def _lines_in_order(self) -> "Citation":
        start, end = self.line_start, self.line_end
        if start is not None and end is not None and start > end:
            raise ValueError("citation.line_start must not be after citation.line_end")
        return self


# V25 checker B5 (2026-11-22): a rule id names a folder (amendments/<rule_id>/), so
# it is a slug: letters, digits, '.', '_' and '-', at most 64 characters, starting
# with a letter or digit and never holding '..' (so never '/' or a parent). Upper case
# is allowed (the workbench names rules S-1); RulesFile refuses two ids that differ
# only by case, which a case-insensitive disk would give one folder.
RuleId = Annotated[str, StringConstraints(pattern=r"^[A-Za-z0-9][A-Za-z0-9._-]{0,63}$")]


class Rule(BaseModel):
    model_config = _STRICT

    id: RuleId

    @field_validator("id")
    @classmethod
    def _no_parent_part(cls, value: str) -> str:
        if ".." in value:
            raise ValueError("a rule id never holds '..'")
        return value

    kind: Literal["parameter", "exemption", "principle", "scope", "date"]
    field: str
    value: Scalar | None
    unit: str
    narrowing: Narrowing | None = None
    citation: Citation
    evidence_quote: str | None = None
    confidence: float = Field(ge=0.0, le=1.0)
    status: Literal["pending", "approved", "edited", "rejected"]
    reviewer: str | None = None
    reviewed_at: dt.datetime | None = None
    # V27a (V19 LOW): a table name is a Slug, never a path (rules/<name>.yaml).
    lookup_table: Slug | None = None
    basis: Literal["source", "assumption"] = "source"
    note: str | None = None
    # D-1.26 (Session V19, B11a): how resolve combines the rule with today's value.
    # "set" writes the value (every file before V19). "at_least" and "at_most" keep
    # today's value when it is already above (below) the bound; "reference" floors at
    # the larger of the reference table's two vintages (current, 2023-07-01) and the
    # value when one is given ("or three stories, whichever is higher");
    # "scale_of_reference" floors at value x that reference (150 % FAR).
    op: Literal["set", "at_least", "at_most", "reference", "scale_of_reference"] = "set"
    reference: Slug | None = None  # rules/<id>.yaml lookup table of a reference op
    # D-1.26: s.166.04151 rules apply in municipalities, s.125.01055 rules in counties;
    # unincorporated (s.125.01055 (7)(b), (c) "on any unincorporated land") limits a
    # county rule to land outside every municipality. None: every parcel (old files).
    jurisdiction_kind: Literal["municipality", "county"] | None = None
    unincorporated: bool = False
    # D-1.27: the parcel walking-distance column a parking_cut_transit_m rule reads
    # (b2p.transit_classes.LIVE_LOCAL_DISTANCE_COLUMNS).
    distance_column: (
        Literal["walk_dist_m", "hub_dist_m", "hub_listed_dist_m", "tod_major_dist_m"]
        | None
    ) = None
    # V19 WP2 (dated rule files): on the parking_reduction_share rule, whether any
    # condition rule qualifies a parcel ((7)(f)1. of 2025, "or") or every one must
    # ((7)(f)2.a. and b. of 2024, county text "; and").
    conditions: Literal["any", "all"] = "any"
    # V19 WP2: which vintage a reference op reads. "higher_of_both": the larger of
    # the current and the 2023-07-01 value (2025 law, "highest currently allowed, or
    # allowed on July 1, 2023"); "as_of_2023_07_01": the 2023-07-01 value, read as the
    # local maximum in force when a 2023-2024 project was built (2023 and 2024 law say
    # "highest currently allowed" only); without it the current value, flagged.
    reference_vintage: Literal["higher_of_both", "as_of_2023_07_01"] = "higher_of_both"
    # Team lead 2026-11-29 (review by question): the id of the question that found
    # the rule (pieces mode; "no_question_fits" for the catch-all). Left out of the
    # dump when unset, so older files keep their bytes and their hash.
    question: str | None = Field(default=None, exclude_if=lambda v: v is None)
    # Live test 2026-11-30 BUG-26: "default" marks a rule approved by default at
    # commit (no person checked it); it then names no reviewer and no review time.
    # Left out of the dump when unset, so older files keep their bytes and hash.
    approval: Literal["default"] | None = Field(
        default=None, exclude_if=lambda v: v is None
    )

    @model_validator(mode="after")
    def _op_fields_agree(self) -> "Rule":
        if self.op in ("reference", "scale_of_reference") and not self.reference:
            raise ValueError(f"rule {self.id}: op {self.op} needs a reference table")
        if self.op == "scale_of_reference" and not isinstance(self.value, int | float):
            raise ValueError(f"rule {self.id}: scale_of_reference needs a number")
        if self.op in ("at_least", "at_most") and (
            isinstance(self.value, bool) or not isinstance(self.value, int | float)
        ):
            raise ValueError(f"rule {self.id}: op {self.op} needs a number value")
        if self.reference and self.op not in ("reference", "scale_of_reference"):
            raise ValueError(f"rule {self.id}: a reference table needs a reference op")
        if self.unincorporated and self.jurisdiction_kind != "county":
            raise ValueError(f"rule {self.id}: unincorporated applies to county rules")
        if self.conditions != "any" and self.field != "parking_reduction_share":
            raise ValueError(f"rule {self.id}: conditions goes with the share rule")
        if self.reference_vintage != "higher_of_both" and not self.reference:
            raise ValueError(f"rule {self.id}: reference_vintage needs a reference")
        if self.approval == "default" and self.status != "approved":
            raise ValueError(f"rule {self.id}: approval default needs status approved")
        if (self.distance_column is None) != (self.field != "parking_cut_transit_m"):
            raise ValueError(
                f"rule {self.id}: distance_column goes with parking_cut_transit_m only"
            )
        return self

    @field_validator("value", mode="before")
    @classmethod
    def _dates_are_quoted(cls, value: object) -> object:
        if isinstance(value, dt.date):
            raise ValueError(
                "a date value must be a quoted ISO string, e.g. '2026-07-01'"
            )
        return value


class ChangelogEntry(BaseModel):
    model_config = _STRICT

    version: Semver
    date: dt.date
    note: str


class TranslationRow(BaseModel):
    model_config = _STRICT

    local_term: str
    state_field: str
    note: str | None = None


class ParkingRange(BaseModel):
    """One r_dev class's swept range, spaces per unit (D-1.43)."""

    model_config = _STRICT

    low: float = Field(ge=0.0)
    high: float = Field(ge=0.0)

    @model_validator(mode="after")
    def _ordered(self) -> "ParkingRange":
        if self.low > self.high:
            raise ValueError(f"low {self.low} exceeds high {self.high}")
        return self


class DeveloperParking(BaseModel):
    """Session V14a (D-1.43): spaces per unit builders provide without a mandate,
    r_dev per class over b2p.options.R_DEV_CLASSES. No agency source gives it, so the
    block is labelled estimate with source NOT FOUND. One uniform u moves every class
    (comonotone): r = low + u x (high - low); the deterministic run takes u =
    deterministic_quantile. It applies on both sides of the scenario."""

    model_config = _STRICT

    label: Literal["estimate"]
    source: Literal["NOT FOUND"]
    citation: str = Field(min_length=1)
    unit: Literal["spaces per unit"]
    sides: Literal["both"]
    draw: Literal["comonotone_uniform"]
    deterministic_quantile: float = Field(ge=0.0, le=1.0)
    classes: dict[str, ParkingRange]
    figure_text: list[Annotated[str, StringConstraints(min_length=1)]] = Field(
        min_length=1
    )

    @model_validator(mode="after")
    def _every_class(self) -> "DeveloperParking":
        if set(self.classes) != set(R_DEV_CLASSES):
            raise ValueError(
                f"developer_parking classes must be exactly {list(R_DEV_CLASSES)}: "
                f"{sorted(self.classes)}"
            )
        return self


class ScenarioAssumptions(BaseModel):
    """A scenario's own labelled assumptions (Session V14a: benchmark 4 only)."""

    model_config = _STRICT

    developer_parking: DeveloperParking


class RulesFile(BaseModel):
    model_config = _STRICT

    id: Slug
    title: str
    version: Semver
    changelog: list[ChangelogEntry]
    source: Source
    scope: Scope
    scenario_type: Literal["benchmark", "bill", "hypothetical_mandate"]
    baseline: Literal["local_zoning"] = "local_zoning"
    translation_table: list[TranslationRow] | None = None
    # Session V14a (D-1.43): labelled scenario assumptions; None in every file but
    # benchmark 4, and then left out of rules_hash so older hashes hold.
    assumptions: ScenarioAssumptions | None = None
    rules: list[Rule] = Field(min_length=1)

    @model_validator(mode="after")
    def _rule_ids_unique(self) -> "RulesFile":
        seen: set[str] = set()
        for rule in self.rules:
            if rule.id.casefold() in seen:  # case-insensitive: one folder each
                raise ValueError(f"duplicate rule id: {rule.id}")
            seen.add(rule.id.casefold())
        return self

    @model_validator(mode="after")
    def _quotes_for_real_sources(self) -> "RulesFile":
        if self.source.kind in ("bill", "ordinance"):
            for i, rule in enumerate(self.rules):
                if not (rule.evidence_quote or "").strip():
                    raise ValueError(
                        f"rules[{i}].evidence_quote must quote the source text"
                    )
        return self


def load_rules(path: Path) -> RulesFile:
    """Read and validate one rules file; raise YamlError or ValidationError."""
    return RulesFile.model_validate(read_yaml(path))


def rules_hash(rf: RulesFile) -> str:
    """Return the hash of the validated rules, ignoring key order and comments.

    An unset scope.county_area (Session V07) is left out, so files without it keep
    the hash they had before the field existed; so are source.authoring "compiled"
    and unset provider fields (Session V09)."""
    data = rf.model_dump(mode="json")
    if data["scope"].get("county_area") is None:
        data["scope"].pop("county_area", None)
    # Session V09: the new source fields at their defaults are left out too.
    source = data["source"]
    if source.get("authoring") == "compiled":
        source.pop("authoring")
    for name in ("provider_host", "provider_model"):
        if source.get(name) is None:
            source.pop(name, None)
    # Session V14a: an unset assumption block is left out too.
    if data.get("assumptions") is None:
        data.pop("assumptions", None)
    # Session V19 (D-1.26): the new rule fields at their defaults are left out too.
    for rule in data["rules"]:
        for name, default in _V19_RULE_DEFAULTS.items():
            if rule.get(name, default) == default:
                rule.pop(name, None)
    return content_hash(data)


_V19_RULE_DEFAULTS: dict[str, object] = {
    "op": "set",
    "reference": None,
    "jurisdiction_kind": None,
    "unincorporated": False,
    "distance_column": None,
    "conditions": "any",
    "reference_vintage": "higher_of_both",
    "question": None,
    "approval": None,
}


def effective_county_area(rf: RulesFile) -> str:
    """Return the county land a county scope covers (A1-6): the file's
    scope.county_area, else unincorporated for an ordinance and whole_county for a
    bill or synthetic file. Fla. Const. art. VIII is not cited here: verifying it
    is Session V19's job (TEAM NOTE in the V07 report)."""
    if rf.scope.county_area is not None:
        return rf.scope.county_area
    return "unincorporated" if rf.source.kind == "ordinance" else "whole_county"


def unconsumed_fields(rf: RulesFile) -> list[str]:
    """Return the sorted field names of the not-rejected rules that the field
    registry does not know (V19, Pilot A PA-19: a rejected rule's field is not a
    field the draft asks the engine to read)."""
    return sorted(
        {
            rule.field
            for rule in rf.rules
            if rule.status != "rejected" and not is_known_field(rule.field)
        }
    )


def value_fits(value: Scalar, value_type: ValueType) -> bool:
    """Return True when the value has the Python type the registry asks for."""
    if value_type == "bool":
        return isinstance(value, bool)
    if value_type == "int":
        return isinstance(value, int) and not isinstance(value, bool)
    if value_type == "number":
        return isinstance(value, int | float) and not isinstance(value, bool)
    if value_type == "date" and isinstance(value, str):
        try:
            dt.date.fromisoformat(value)
        except ValueError:
            return False
        return True
    return value_type == "text" and isinstance(value, str)


def value_problems(rule: Rule) -> list[str]:
    """Return why a known field's value or unit does not match the registry."""
    spec = REGISTRY.get(rule.field)
    if spec is None or rule.status == "rejected":
        return []
    problems = []
    if rule.value is None:
        # A principle rule takes its value from a lookup table (Session 07 ruling);
        # so does an op "reference" rule from its reference table (V19, D-1.26).
        by_table = rule.kind == "principle" and rule.lookup_table
        if not (by_table or (rule.op == "reference" and rule.reference)):
            problems.append(f"rule {rule.id} has no value for {rule.field}")
    elif not value_fits(rule.value, spec.value_type):
        problems.append(
            f"rule {rule.id} value {rule.value!r} is not a {spec.value_type}"
            f" for {rule.field}"
        )
    if rule.unit != spec.unit:
        problems.append(
            f"rule {rule.id} unit {rule.unit!r} is not {spec.unit!r} for {rule.field}"
        )
    return problems


# The old private name stays for existing callers (Session 08 made it public).
_value_problems = value_problems


def _unsigned(rule: Rule) -> bool:
    """An approved or edited rule that names no reviewer or no review time; a rule
    approved by default at commit (approval default) names neither by design."""
    if rule.approval == "default":
        return False
    return rule.status in ("approved", "edited") and (
        not (rule.reviewer or "").strip() or rule.reviewed_at is None
    )


def runnable_problems(rf: RulesFile) -> list[str]:
    """Return one line per reason the rules file cannot run yet. The review gate is
    binding (D-4.11 G252, Session V09): a pending rule, and an approved or edited one
    without reviewer or reviewed_at, each give a problem, compiled or hand-written."""
    problems = [
        f"rule {r.id} is pending review" for r in rf.rules if r.status == "pending"
    ]
    problems += [
        f"rule {r.id} is {r.status} without a reviewer and reviewed_at"
        for r in rf.rules
        if _unsigned(r)
    ]
    for rule in rf.rules:
        problems.extend(value_problems(rule))
    if rf.scenario_type == "hypothetical_mandate" and not rf.translation_table:
        problems.append("hypothetical_mandate needs a non-empty translation_table")
    return problems


def is_runnable(rf: RulesFile) -> bool:
    """Return True when the rules file has no runnable problems."""
    return not runnable_problems(rf)
