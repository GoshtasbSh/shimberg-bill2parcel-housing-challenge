"""This file holds the review routes: the draft view, one-rule patches, bulk approve,
and the commit that turns a reviewed draft into a numbered rules version.

Session 08 made it. Every change is a read-modify-write under the project lock that
checks the caller's draft hash first, the draft is rewritten atomically, and a
committed version file is created once and never written over.
"""

from __future__ import annotations

import contextlib
import datetime as dt
import hashlib
import json
import re
import unicodedata
from collections import Counter
from collections.abc import Sequence
from pathlib import Path
from typing import Annotated, Literal

from b2p.public import (
    CLASS_GROUPS,
    MAX_YAML_BYTES,
    REFERENCE_TABLES,
    REGISTRY,
    ZONING_CLASSES,
    ChangelogEntry,
    Rule,
    RuleConflict,
    RulesFile,
    YamlError,
    field_ops,
    field_spec,
    read_yaml,
    rule_conflicts,
    rules_hash,
    runnable_problems,
    serialize_draft,
    unconsumed_fields,
    value_problems,
    write_once,
)
from fastapi import APIRouter, Depends
from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    ValidationError,
    field_validator,
    model_validator,
)

from b2p_api import store
from b2p_api.app import ApiError, Refusal, Settings, settings_of
from b2p_api.store import DraftInfo, Project, RulesVersion

# A copy of b2p.compiler.assemble._QUOTE_REASONS (a test keeps them equal), so the API
# does not import a private engine name at run time.
QUOTE_REASONS = frozenset({"empty_quote", "quote_not_found", "clause_not_found"})
STATUSES = ("pending", "approved", "edited", "rejected")
SEMVER_RE = re.compile(r"^\d+\.\d+\.\d+$")  # the engine's Semver pattern
# New versions take no leading zeros and at most 9 digits a part, so a version string
# names one number and one file.
STRICT_SEMVER = r"^(0|[1-9]\d{0,8})\.(0|[1-9]\d{0,8})\.(0|[1-9]\d{0,8})$"
RULE_ID_RE = re.compile(r"^[A-Za-z0-9_.-]{1,64}$")
DRAFT_CHANGED = "Someone changed the draft since you loaded it; reload and try again."

router = APIRouter(
    responses={
        400: {"model": ApiError},
        404: {"model": ApiError},
        409: {"model": ApiError},
        413: {"model": ApiError},
        422: {"model": ApiError},
    }
)
SettingsDep = Annotated[Settings, Depends(settings_of)]


def _plain(value: str, most: int) -> str:
    """Strip a one-line text field; refuse blank, too long or control characters."""
    text = value.strip()
    if not 1 <= len(text) <= most:
        raise ValueError(f"must be 1 to {most} characters")
    if any(unicodedata.category(c) in ("Cc", "Cs") for c in text):
        raise ValueError("may not hold control characters")
    return text


class RulePatch(BaseModel):
    """The body of PATCH /draft/rules/{rule_id}."""

    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)

    action: Literal["approve", "edit", "reject"]
    base_hash: str = Field(max_length=128)
    value: bool | int | float | Annotated[str, Field(max_length=500)] | None = None
    unit: str | None = Field(default=None, max_length=60)
    reason: str | None = None
    reviewer: str
    # Step 7 of the extraction proof plan (2026-11-24): an edit may also change what
    # the rule means. The reference table comes from the field (never typed); a
    # zoning class must be one the engine knows (GET /rules/options lists them).
    field: str | None = Field(
        default=None, pattern=r"^[a-z][a-z0-9_]*$", max_length=100
    )
    op: (
        Literal["set", "at_least", "at_most", "reference", "scale_of_reference"] | None
    ) = None
    zoning_classes: list[Annotated[str, Field(max_length=40)]] | None = Field(
        default=None, max_length=20
    )
    distance_column: (
        Literal["walk_dist_m", "hub_dist_m", "hub_listed_dist_m", "tod_major_dist_m"]
        | None
    ) = None

    @field_validator("reviewer")
    @classmethod
    def _reviewer(cls, value: str) -> str:
        return _plain(value, 80)

    @field_validator("reason", "unit")
    @classmethod
    def _text(cls, value: str | None) -> str | None:
        return None if value is None else _plain(value, 500)

    @model_validator(mode="after")
    def _reject_has_reason(self) -> RulePatch:
        if self.action == "reject" and self.reason is None:
            raise ValueError("a reject needs a reason of 1 to 500 characters")
        return self


class CommitRequest(BaseModel):
    """The body of POST /rules/commit."""

    model_config = ConfigDict(extra="forbid")

    version: str = Field(pattern=STRICT_SEMVER)
    note: str
    reviewer: str
    base_hash: str = Field(max_length=128)
    # Team lead 2026-11-23: approve every rule still pending at commit, each marked
    # "approved by default at commit (no reviewer action)"; the page asks first and
    # shows the counts. False keeps the old rule: a pending rule blocks the commit.
    approve_pending: bool = False

    @field_validator("note")
    @classmethod
    def _note(cls, value: str) -> str:
        return _plain(value, 500)

    @field_validator("reviewer")
    @classmethod
    def _reviewer(cls, value: str) -> str:
        return _plain(value, 80)


class DraftView(BaseModel):
    """The draft with its hash, whether it can run, why not, and counts by status."""

    rules_file: RulesFile
    hash: str
    runnable: bool
    problems: list[str]
    not_consumed: list[str]
    counts: dict[str, int]
    # Step 4 of the extraction proof plan (2026-11-23): in a pieces-mode draft, rules
    # of one section giving one field different values. One not resolved is never
    # approved by default and blocks the commit until a person keeps one or both.
    conflicts: list[RuleConflict] = []


def _now() -> dt.datetime:
    return dt.datetime.now(dt.UTC)


def _draft_info(project: Project) -> DraftInfo:
    if project.draft is None:
        raise Refusal(
            404, "no_draft", "This project has no draft yet; compile the bill first."
        )
    return project.draft


def _draft_path(s: Settings, project: Project) -> Path:
    file = _draft_info(project).file
    name = Path(file).name
    if file != f"drafts/{name}" or not name.endswith(".yaml"):
        raise Refusal(409, "draft_unreadable", "The draft record is not valid.")
    return store.project_dir(s, project.id) / "drafts" / name


def load_draft(s: Settings, project: Project) -> RulesFile:
    """Read and validate the project's draft; 404 no_draft when there is none."""
    path = _draft_path(s, project)
    try:
        return RulesFile.model_validate(read_yaml(path))
    except (OSError, YamlError, ValidationError):
        raise Refusal(
            409,
            "draft_unreadable",
            "The draft file cannot be read; compile the bill again.",
        ) from None


def save_draft(s: Settings, project: Project, rf: RulesFile) -> DraftInfo:
    """Validate rf again from its dumped dict, write it atomically, record its hash.

    The caller holds the project lock. The draft is refused when its YAML would be
    over the engine's 1 MB read limit, so a saved draft always loads again.
    """
    path = _draft_path(s, project)
    checked = RulesFile.model_validate(rf.model_dump(mode="json"))
    text = serialize_draft(checked)
    if len(text.encode("utf-8")) > MAX_YAML_BYTES:
        raise Refusal(413, "draft_too_large", "The draft would be larger than 1 MB.")
    store.write_text(path, text)
    info = _draft_info(project).model_copy(update={"hash": rules_hash(checked)})
    project.draft = info
    store.save_project(s, project)
    return info


def _semver(version: str) -> tuple[int, int, int]:
    major, minor, patch = (int(part) for part in version.split("."))
    return major, minor, patch


def committed_path(s: Settings, project: Project, version: str | None = None) -> Path:
    """Return a committed version's file (the highest version when None); 404 else.

    The path comes from the saved record, never from request text.
    """
    if version is None:
        record = max(
            project.rules_versions, key=lambda v: _semver(v.version), default=None
        )
    else:
        record = next((v for v in project.rules_versions if v.version == version), None)
    if record is None:
        shown = f"version {version}" if version else "committed version"
        raise Refusal(404, "no_version", f"This project has no {shown}.")
    name = Path(record.file).name
    if record.file != f"rules/{name}" or not name.endswith(".yaml"):
        raise Refusal(409, "rules_unreadable", "The rules version record is not valid.")
    return store.project_dir(s, project.id) / "rules" / name


PIECES_NOTE = "with prompt pieces-"


def conflicts_of(rf: RulesFile, disputed: Sequence[str] = ()) -> list[RuleConflict]:
    """The rule conflicts of a pieces-mode draft, with the rules the AI readers still
    dispute (step 6); none for any other rules file."""
    if not any(PIECES_NOTE in entry.note for entry in rf.changelog):
        return []
    return rule_conflicts(rf.rules, disputed)


def disputed_of(s: Settings, project: Project) -> list[str]:
    """The draft rule ids the compile log lists as disputed by the AI readers; none
    when the log is missing or unreadable (an older draft)."""
    info = project.draft
    if info is None:
        return []
    name = Path(info.log_file).name
    if info.log_file != f"drafts/{name}":
        return []
    path = store.project_dir(s, project.id) / "drafts" / name
    try:
        data = json.loads(path.read_text("utf-8"))
    except (OSError, ValueError):
        return []
    ids = data.get("disputed", []) if isinstance(data, dict) else []
    return [i for i in ids if isinstance(i, str)]


def view(rf: RulesFile, disputed: Sequence[str] = ()) -> DraftView:
    """Build the DraftView of a rules file."""
    problems = runnable_problems(rf)
    counts: Counter[str] = Counter(rule.status for rule in rf.rules)
    return DraftView(
        rules_file=rf,
        hash=rules_hash(rf),
        runnable=not problems,
        problems=problems,
        not_consumed=unconsumed_fields(rf),
        counts={status: counts[status] for status in STATUSES},
        conflicts=conflicts_of(rf, disputed),
    )


def _checked(s: Settings, project_id: str, base_hash: str) -> tuple[Project, RulesFile]:
    """Read the project and draft (the lock is held) and refuse an old base hash."""
    project = store.read_project(s, project_id)
    rf = load_draft(s, project)
    if rules_hash(rf) != base_hash:
        raise Refusal(409, "draft_changed", DRAFT_CHANGED)
    return project, rf


def _replace(rf: RulesFile, rules: list[Rule]) -> RulesFile:
    data = rf.model_dump()
    data["rules"] = [rule.model_dump() for rule in rules]
    return RulesFile.model_validate(data)


def quote_missing(rule: Rule) -> bool:
    """True for a rule the compiler rejected because its quote was not found."""
    note = rule.note or ""
    if rule.status != "rejected" or not note.startswith("rejected:"):
        return False
    codes = note[len("rejected:") :].split(";", 1)[0].split(",")
    return any(code.strip() in QUOTE_REASONS for code in codes)


def _rule_name(rule_id: str) -> str:
    return rule_id if RULE_ID_RE.fullmatch(rule_id) else "with that id"


REF_OPS = ("reference", "scale_of_reference")


def _op(data: dict[str, object], field: str, op: str) -> None:
    """Set the op and the reference table its field reads, or refuse it."""
    if field in REGISTRY:
        allowed = field_ops(field, list(OPS))
    else:
        allowed = [o for o in OPS if o not in REF_OPS]
    if op in REF_OPS and field not in REFERENCE_TABLES:
        raise Refusal(
            422, "bad_request", f"Op {op}: no local reference table for {field}."
        )
    if op not in allowed:
        raise Refusal(
            422,
            "bad_request",
            f"Op {op} is not allowed for {field} ({', '.join(allowed)}).",
        )
    data["op"] = op
    data["reference"] = REFERENCE_TABLES[field] if op in REF_OPS else None
    if op not in REF_OPS:
        data["reference_vintage"] = "higher_of_both"


def _meaning(data: dict[str, object], body: RulePatch, rule: Rule) -> None:
    """Step 7: apply an edit of field, op, zoning limit and distance column; refuse a
    reference op without the field's table and a zoning class the engine does not
    know (422 bad_request, naming it)."""
    field = body.field or rule.field
    if body.field is not None and body.field != rule.field:
        data["field"] = field
        spec = REGISTRY.get(field)
        if body.unit is None and spec is not None:
            data["unit"] = spec.unit
        if body.distance_column is None:
            data["distance_column"] = None
    if body.op is not None or body.field is not None:
        _op(data, field, body.op or rule.op)
    if body.zoning_classes is not None:
        known = set(ZONING_CLASSES) | set(CLASS_GROUPS)
        bad = [z for z in body.zoning_classes if z not in known]
        if bad:
            raise Refusal(
                422,
                "bad_request",
                f"Unknown zoning class {', '.join(bad)}; one of "
                f"{', '.join(sorted(known))}.",
            )
        codes = rule.narrowing.use_codes if rule.narrowing else []
        zones = list(dict.fromkeys(body.zoning_classes))
        data["narrowing"] = (
            {"use_codes": codes, "zoning_classes": zones} if zones or codes else None
        )
    if body.distance_column is not None:
        data["distance_column"] = body.distance_column


OPS = ("set", "at_least", "at_most", "reference", "scale_of_reference")


class FieldOption(BaseModel):
    name: str
    value_type: str
    unit: str
    description: str
    ops: list[str]
    reference: str | None
    # Team lead 2026-11-29 (review by question): the model step that reads the field.
    step: str = ""


class DistanceOption(BaseModel):
    column: str
    meaning: str


class RuleOptions(BaseModel):
    """GET /rules/options: every choice the edit panel offers (step 7)."""

    fields: list[FieldOption]
    zoning_classes: list[str]
    distance_columns: list[DistanceOption]


DISTANCES = [
    DistanceOption(column="walk_dist_m", meaning="walking distance to a transit stop"),
    DistanceOption(
        column="hub_dist_m", meaning="walking distance to a major transportation hub"
    ),
    DistanceOption(
        column="hub_listed_dist_m",
        meaning="distance to a listed bus hub (sensitivity of the hub rule)",
    ),
    DistanceOption(
        column="tod_major_dist_m", meaning="distance to a major transit-oriented stop"
    ),
]


@router.get("/rules/options")
def rule_options() -> RuleOptions:
    """The fields the model reads with their type, unit, meaning, allowed ops and
    local table; the zoning classes and groups the engine knows; the parcel distance
    columns a parking cut may read."""
    return RuleOptions(
        fields=[
            FieldOption(
                name=n,
                value_type=spec.value_type,
                unit=spec.unit,
                description=spec.description,
                ops=field_ops(n, list(OPS)),
                reference=REFERENCE_TABLES.get(n),
                step=spec.step,
            )
            for n, spec in REGISTRY.items()
        ],
        zoning_classes=[*ZONING_CLASSES, *CLASS_GROUPS],
        distance_columns=DISTANCES,
    )


def _patched(rule: Rule, body: RulePatch) -> Rule:
    """Return the rule after one review action; refuse a value that does not fit."""
    if body.action != "reject" and quote_missing(rule):
        raise Refusal(
            409,
            "quote_missing",
            f"Rule {rule.id} was rejected because its quote was not found in the "
            "bill, so it cannot be approved or edited.",
        )
    data = rule.model_dump()
    # J10 round 2: a person's action replaces a default approval (approval None).
    data.update(reviewer=body.reviewer, reviewed_at=_now(), approval=None)
    if body.action == "approve":
        data["status"] = "approved"
    elif body.action == "reject":
        added = f"reviewer rejected: {body.reason}"
        data.update(
            status="rejected", note=f"{rule.note}; {added}" if rule.note else added
        )
    else:
        data["status"] = "edited"
        # Live test 2026-11-30 BUG-25: an edit's reason stays on the rule (with the
        # reviewer and time) and goes into the committed changelog.
        # J10 final round: an edit with no reason after an earlier reason marks
        # itself, so an older reason is never listed for this edit.
        why = body.reason
        if why is None and EDITED in (rule.note or ""):
            why = NO_REASON
        if why is not None:
            added = f"{EDITED} {why}"
            data["note"] = f"{rule.note}; {added}" if rule.note else added
        if "value" in body.model_fields_set:
            data["value"] = body.value
        if body.unit is not None:
            data["unit"] = body.unit
        _meaning(data, body, rule)
    try:
        new = Rule.model_validate(data)
    except ValidationError as exc:
        lines = [f"{'.'.join(map(str, e['loc']))}: {e['msg']}" for e in exc.errors()]
        raise Refusal(
            422, "bad_request", "The edited rule is not valid.", lines
        ) from None
    problems = value_problems(new) if body.action == "edit" else []
    if problems:
        spec = field_spec(new.field)  # value_problems reports known fields only
        takes = (
            f", which takes a {spec.value_type} in unit {spec.unit!r}" if spec else ""
        )
        raise Refusal(
            422,
            "wrong_type",
            f"Rule {new.id} does not fit field {new.field}{takes}.",
            problems,
        )
    return new


@router.get("/projects/{project_id}/draft")
def get_draft(project_id: str, s: SettingsDep) -> DraftView:
    """Return the draft with its hash, problems and counts by status."""
    project = store.read_project(s, project_id)
    return view(load_draft(s, project), disputed_of(s, project))


@router.patch("/projects/{project_id}/draft/rules/{rule_id}")
def patch_rule(
    project_id: str, rule_id: str, body: RulePatch, s: SettingsDep
) -> DraftView:
    """Approve, edit or reject one rule of the draft the caller loaded."""
    store.project_dir(s, project_id)
    with store.project_lock(project_id):
        project, rf = _checked(s, project_id, body.base_hash)
        index = next((i for i, r in enumerate(rf.rules) if r.id == rule_id), None)
        if index is None:
            raise Refusal(
                404, "no_rule", f"The draft has no rule {_rule_name(rule_id)}."
            )
        rules = list(rf.rules)
        rules[index] = _patched(rules[index], body)
        new = _replace(rf, rules)
        save_draft(s, project, new)
    return view(new, disputed_of(s, project))


def _create_once(path: Path, text: str) -> None:
    """Write text to a temp file and hard-link it to path; FileExistsError if taken.

    The link is atomic and never replaces an existing file, so a committed version
    is written once, whole, and never overwritten.
    """
    write_once(path, text, mode=0o444)


STATUSES = ("pending", "approved", "edited", "rejected")
DEFAULT_NOTE = "approved by default at commit (no reviewer action)"
EDITED = "reviewer edited:"
NO_REASON = "(no reason given)"
# BUG-26 (2026-11-30): a commit held by rules the compiler flagged NEEDS REVIEW.
REVIEW_HOLD = "approve, edit or reject each flagged rule"


def number_unquoted(rule: Rule) -> bool:
    """True for a rule whose number the code could not find in its quote (plan step
    5: it goes to the person); a number code converted from the stated unit is
    checked by code and does not count."""
    note = rule.note or ""
    return "value_not_in_quote" in note and "converted by code" not in note


def _approve_pending(
    rf: RulesFile, disputed: Sequence[str] = ()
) -> tuple[RulesFile, int]:
    """Approve each pending rule whose quote was found, marked DEFAULT_NOTE; a rule
    that cannot be approved (its quote is missing, its number is not in its quote,
    or it is in a conflict no person resolved) stays pending and blocks."""
    held = {i for c in conflicts_of(rf, disputed) if not c.resolved for i in c.rule_ids}
    rules, done = [], 0
    for rule in rf.rules:
        if (
            rule.status == "pending"
            and not quote_missing(rule)
            and not number_unquoted(rule)
            and rule.id not in held
        ):
            data = rule.model_dump()
            note = f"{rule.note}; {DEFAULT_NOTE}" if rule.note else DEFAULT_NOTE
            # BUG-26 (2026-11-30): no person checked it, so it names no reviewer and
            # no review time; the commit record names who committed.
            data.update(
                status="approved",
                approval="default",
                reviewer=None,
                reviewed_at=None,
                note=note,
            )
            rule = Rule.model_validate(data)
            done += 1
        rules.append(rule)
    return _replace(rf, rules), done


@router.post("/projects/{project_id}/rules/commit", status_code=201)
def commit_rules(project_id: str, body: CommitRequest, s: SettingsDep) -> RulesVersion:
    """Commit the reviewed draft as rules/<rules_id>-<version>.yaml."""
    folder = store.project_dir(s, project_id)
    exists = f"Version {body.version} is already committed; pick a higher version."
    with store.project_lock(project_id):
        project, rf = _checked(s, project_id, body.base_hash)
        counts = {k: sum(1 for r in rf.rules if r.status == k) for k in STATUSES}
        defaulted = 0
        disputed = disputed_of(s, project)
        if body.approve_pending and counts["pending"]:
            rf, defaulted = _approve_pending(rf, disputed)
        open_conflicts = [c for c in conflicts_of(rf, disputed) if not c.resolved]
        if open_conflicts:
            held = sum(1 for c in open_conflicts if c.kind == "review")
            what = []
            if held < len(open_conflicts):
                what.append(
                    f"{len(open_conflicts) - held} conflicts need a reviewer: keep "
                    "one value (reject the others) or keep both (approve each)."
                )
            if held:
                what.append(f"{held} rules are flagged for review: {REVIEW_HOLD}.")
            raise Refusal(
                409,
                "rules_conflict",
                " ".join(what),
                [
                    f"{c.field} in {c.section or 'the bill'}: rules "
                    + ", ".join(c.rule_ids)
                    for c in open_conflicts
                ],
            )
        problems = runnable_problems(rf)
        if problems:
            pending = sum(1 for rule in rf.rules if rule.status == "pending")
            reason = (
                f"{pending} rules are still pending review."
                if pending
                else "The rules cannot run yet; see the list."
            )
            raise Refusal(409, "rules_pending", reason, problems)
        versions = [v.version for v in project.rules_versions]
        if body.version in versions:
            raise Refusal(409, "version_exists", exists)
        last = max(versions, key=_semver, default=None)
        if last is not None and _semver(body.version) <= _semver(last):
            raise Refusal(
                409,
                "version_not_higher",
                f"Version {body.version} is not higher than the last one, {last}.",
            )
        rules_id = _draft_info(project).rules_id
        if not store.ID_RE.fullmatch(rules_id):
            raise Refusal(409, "draft_unreadable", "The draft record is not valid.")
        data = rf.model_dump(mode="json")
        today = _now().date()
        note = body.note
        if body.approve_pending:
            note = (
                f"{note} (approved by the reviewer {counts['approved']}, approved by "
                f"default {defaulted}, edited {counts['edited']}, rejected "
                f"{counts['rejected']})"
            )
        since = max((v.committed_at for v in project.rules_versions), default=None)
        reasons = _reasons(rf, since)
        if reasons:
            note = f"{note}; reasons: {reasons}"
        entry = ChangelogEntry(version=body.version, date=today, note=note)
        data["version"] = body.version
        data["changelog"] = _lineage(s, project, data["changelog"])
        data["changelog"].append(entry.model_dump(mode="json"))
        committed = RulesFile.model_validate(data)
        name = f"{rules_id}-{body.version}.yaml"
        (folder / "rules").mkdir(exist_ok=True)
        path = folder / "rules" / name
        # BUG-26 item 5 (2026-11-30): the version is not recorded (checked above), so
        # a file of that name is what a commit that crashed before saving its record
        # left behind; it is replaced, never refused. The lock keeps this one commit.
        with contextlib.suppress(FileNotFoundError):
            path.unlink()
        text = serialize_draft(committed)
        try:
            _create_once(path, text)
        except FileExistsError:
            raise Refusal(409, "version_exists", exists) from None
        record = RulesVersion(
            version=body.version,
            hash=rules_hash(committed),
            file_sha256=hashlib.sha256(text.encode("utf-8")).hexdigest(),
            file=f"rules/{name}",
            note=body.note,
            committed_at=_now(),
            reviewer=body.reviewer,
        )
        project.rules_versions.append(record)
        # The record is saved before the draft: a crash between them leaves the
        # version committed and the draft as it was, never a draft ahead of it.
        store.save_project(s, project)
        if defaulted:  # the draft shows them approved too, only once the commit holds
            save_draft(s, project, rf)
    return record


def _reasons(rf: RulesFile, since: dt.datetime | None = None) -> str:
    """The reviewer's edit reasons of a draft for the committed changelog: rules
    edited after the last committed version (since) only, each reason whole (the
    edit reason ends the note, so a ";" inside it stays), joined by " | "."""
    out = []
    for rule in rf.rules:
        note = rule.note or ""
        if rule.status != "edited" or EDITED not in note:
            continue
        if since is not None and (
            rule.reviewed_at is None or rule.reviewed_at <= since
        ):
            continue
        why = note.rsplit(EDITED, 1)[1].strip()
        if why == NO_REASON:
            continue
        out.append(f"{rule.id} edited by {rule.reviewer}: {why}")
    return " | ".join(out)


def _lineage(
    s: Settings, project: Project, draft_log: list[dict[str, object]]
) -> list[dict[str, object]]:
    """BUG-26 item 4 (2026-11-30): the changelog of the last committed version, then
    the draft's entries it does not hold yet, so every version carries its history."""
    if not project.rules_versions:
        return draft_log
    try:
        last = RulesFile.model_validate(read_yaml(committed_path(s, project)))
    except (OSError, YamlError, ValidationError, Refusal):
        return draft_log  # an unreadable older file: the draft's own history
    before = [e.model_dump(mode="json") for e in last.changelog]
    return before + [e for e in draft_log if e not in before]


@router.get("/projects/{project_id}/rules")
def list_rules(project_id: str, s: SettingsDep) -> list[RulesVersion]:
    """List the committed versions, oldest first."""
    return store.read_project(s, project_id).rules_versions


@router.get("/projects/{project_id}/rules/{version}")
def get_rules(project_id: str, version: str, s: SettingsDep) -> RulesFile:
    """Return one committed version; the version must be a committed semver."""
    if not SEMVER_RE.fullmatch(version):
        raise Refusal(400, "bad_request", "A version looks like 1.0.0.")
    path = committed_path(s, store.read_project(s, project_id), version)
    try:
        return RulesFile.model_validate(read_yaml(path))
    except (OSError, YamlError, ValidationError):
        raise Refusal(
            409, "rules_unreadable", f"The file of version {version} cannot be read."
        ) from None
