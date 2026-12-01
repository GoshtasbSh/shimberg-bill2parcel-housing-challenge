"""Tests for a compile in pieces mode: the bill's own markup is read into pieces, every
piece is asked every question, and the draft keeps each rule's op and reference.

The log carries the coverage counts, every question not answered and every conflict
needing approval. Written first by the lead for step 4 of the extraction proof plan
(2026-11-23).
"""

import urllib.request
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest
from b2p.compiler import answer, assemble, questions
from b2p.compiler.ingest import ingest_text
from b2p.compiler.provider import RECORDED_TARGET, ChatRequest
from b2p.rules import load_rules

BILL = Path(__file__).parent / "fixtures/compiler/bills/sb1730-2025-er.html"
B = "Section 1, 125.01055(7)(b)"
D1 = "Section 1, 125.01055(7)(d)1."


class Blocked(urllib.request.BaseHandler):
    def https_open(self, req: urllib.request.Request) -> None:
        raise OSError("network blocked in tests")


@pytest.fixture(scope="module")
def ids() -> list[str]:
    return [q.id for q in questions.load().questions] + [answer.CATCH_ALL]


def _rule(quote: str, **over: Any) -> dict[str, Any]:
    rule: dict[str, Any] = {
        "kind": "parameter",
        "field": "height_max_stories",
        "op": "at_least",
        "value": 3,
        "unit": "stories",
        "reference": None,
        "threshold": False,
        "narrowing": None,
        "evidence_quote": quote,
        "confidence": 0.9,
        "note": None,
    }
    rule.update(over)
    return rule


def _asker(
    ids: list[str], by_piece: dict[str, tuple[str, list[dict[str, Any]]]]
) -> Any:
    def ask(req: ChatRequest) -> dict[str, object]:
        out = [{"question": q, "found": False, "rules": []} for q in ids]
        if req.clause_id in by_piece:
            qid, rules = by_piece[req.clause_id]
            for item in out:
                if item["question"] == qid:
                    item["found"], item["rules"] = True, rules
        return {"answers": out}

    return ask


def _compile(tmp_path: Path, ask: Any, inputs: list[Any] | None = None) -> Any:
    out = tmp_path / "draft.yaml"
    log = assemble.compile_bill(
        inputs or [BILL],
        ask,
        provider="fake",
        model="fake",
        target=RECORDED_TARGET,
        rules_id="sb1730-pieces",
        title="SB 1730 pieces",
        out=out,
        statute_cache=tmp_path / "cache",
        handlers=[Blocked()],
        pieces=True,
    )
    return log, out


def test_pieces_compile_keeps_op_and_reference(tmp_path: Path, ids: list[str]) -> None:
    density = _rule(
        "below the highest currently allowed",
        kind="principle",
        field="max_density_du_per_acre",
        op="reference",
        value=None,
        unit="du per acre",
        reference="livelocal-max-density",
    )
    log, out = _compile(tmp_path, _asker(ids, {B: ("density", [density])}))
    assert log.status == "ok", log.error
    assert log.prompt_version == answer.PROMPT_VERSION
    assert log.pieces == 88
    assert log.coverage == {"rules": 1, "none": 88 * len(ids) - 1, "not answered": 0}
    (rule,) = load_rules(out).rules
    assert (rule.op, rule.reference, rule.citation.clause) == (
        "reference",
        "livelocal-max-density",
        B,
    )


def test_different_values_are_logged_as_conflicts(
    tmp_path: Path, ids: list[str]
) -> None:
    ask = _asker(
        ids,
        {
            D1: ("height", [_rule("3 stories")]),
            B: ("height", [_rule("below the highest currently allowed", value=10)]),
        },
    )
    log, _ = _compile(tmp_path, ask)
    assert log.status == "ok", log.error
    (c,) = log.conflicts  # only rules whose quote passed are compared
    assert c["field"] == "height_max_stories"
    assert c["approved"] is False


def test_a_rule_the_rules_file_cannot_hold_is_listed_not_lost(
    tmp_path: Path, ids: list[str]
) -> None:
    """parking_cut_transit_m needs the distance column a person picks; the rule is
    listed in the log for review and the rest of the draft is kept."""
    quote = "below the highest currently allowed"
    cut = _rule(quote, field="parking_cut_transit_m", op="set", value=1, unit="m")
    keep = _rule(
        quote, field="tod_requires_mixed_use", op="set", value=True, unit="none"
    )
    log, out = _compile(tmp_path, _asker(ids, {B: ("parking", [cut, keep])}))
    assert log.status == "ok", log.error
    assert [r.field for r in load_rules(out).rules] == ["tod_requires_mixed_use"]
    held = [r for r in log.rejected if r.get("field") == "parking_cut_transit_m"]
    assert held and held[0]["codes"].startswith("needs_review")


def test_pieces_mode_needs_a_file_or_url(tmp_path: Path, ids: list[str]) -> None:
    log, _ = _compile(
        tmp_path,
        _asker(ids, {}),
        inputs=[lambda: ingest_text(BILL.read_text("utf-8"), "pasted")],
    )
    assert log.status == "failed"
    assert (log.error or "").startswith("pieces_input")


def test_reference_rule_without_a_number_passes_and_held_reason_is_plain(
    tmp_path: Path, ids: list[str]
) -> None:
    """A reference op reads its number from a local table, so a null value passes the
    verifier whatever kind the model chose; a held rule names its problem plainly."""
    quote = "below the highest currently allowed"
    density = _rule(
        quote,
        kind="parameter",
        field="max_density_du_per_acre",
        op="reference",
        value=None,
        unit="du per acre",
        reference="livelocal-max-density",
    )
    cut = _rule(quote, field="parking_cut_transit_m", op="set", value=1, unit="m")
    log, out = _compile(tmp_path, _asker(ids, {B: ("density", [density, cut])}))
    assert log.status == "ok", log.error
    (rule,) = load_rules(out).rules
    assert (rule.op, rule.status) == ("reference", "pending")
    (held,) = [r for r in log.rejected if r["field"] == "parking_cut_transit_m"]
    assert "distance_column" in held["codes"]
    assert "pydantic" not in held["codes"]


def test_a_reader_may_hand_over_the_bill_with_its_pieces(
    tmp_path: Path, ids: list[str]
) -> None:
    """The API reads markup in a child process and passes bill and pieces in."""
    reader = lambda: assemble.read_pieces(BILL.read_bytes(), str(BILL))  # noqa: E731
    log, _ = _compile(tmp_path, _asker(ids, {}), inputs=[reader])
    assert log.pieces == 88
    assert (log.error or "").startswith("no_rules")  # asked, nothing found


def test_parking_cut_with_its_distance_reaches_the_draft(
    tmp_path: Path, ids: list[str]
) -> None:
    """Step 5: the model names what the distance is measured to; code picks the
    distance column and converts the stated quarter mile to meters."""
    piece = "Section 1, 125.01055(7)(f)1.a."
    cut = _rule(
        "one-quarter mile",
        field="parking_cut_transit_m",
        op="set",
        value=0.25,
        unit="mi",
        distance_to="transit stop",
    )
    log, out = _compile(tmp_path, _asker(ids, {piece: ("parking", [cut])}))
    assert log.status == "ok", (log.error, log.rejected)
    (rule,) = load_rules(out).rules
    assert (rule.value, rule.unit, rule.distance_column, rule.status) == (
        402.336,
        "m",
        "walk_dist_m",
        "pending",
    )


def test_two_readers_log_votes_and_the_disputed_rule_ids(
    tmp_path: Path, ids: list[str]
) -> None:
    """Step 6: the second reader agrees on the density reference but not on the
    3-story floor; with no tie-breaker that floor is disputed, its rule id logged."""
    from b2p.compiler.provider import Target

    quote = "below the highest currently allowed"
    density = _rule(
        quote,
        kind="principle",
        field="max_density_du_per_acre",
        op="reference",
        value=None,
        unit="du per acre",
        reference=None,
    )
    floor = _rule(quote, value=3)
    first = _asker(ids, {B: ("density", [density])})
    both = _asker(ids, {B: ("density", [dict(density)])})
    first_with_floor = _asker(ids, {B: ("density", [density, floor])})
    target = Target(host="test.invalid", model="second", sampling={"temperature": 0})
    out = tmp_path / "draft.yaml"
    log = assemble.compile_bill(
        [BILL],
        first_with_floor,
        provider="fake",
        model="fake",
        target=RECORDED_TARGET,
        rules_id="sb1730-two",
        title="two readers",
        out=out,
        statute_cache=tmp_path / "cache",
        handlers=[Blocked()],
        pieces=True,
        second=answer.Reader("second", both, target),
    )
    assert log.status == "ok", (log.error, log.rejected)
    assert log.readers == {"agreed": 1, "tie-broken": 0, "disputed": 1}
    rules = {r.id: r for r in load_rules(out).rules}
    (rid,) = log.disputed
    assert rules[rid].field == "height_max_stories"
    assert "readers disagree" in (rules[rid].note or "")
    del first


def test_the_log_holds_the_full_coverage_table_for_the_review_grid(
    tmp_path: Path, ids: list[str]
) -> None:
    """Step 7: every piece by every question (rules, none, not answered) and the
    questions in order with their dimension, for the coverage panel."""
    quote = "below the highest currently allowed"
    log, _ = _compile(tmp_path, _asker(ids, {B: ("height", [_rule(quote)])}))
    assert [q.id for q in log.questions] == ids
    assert log.questions[0].dimension
    assert len(log.coverage_table) == 88
    assert log.coverage_table[B]["height"] == "rules"
    assert log.coverage_table[B]["density"] == "none"


# Audit 2026-11-24: plan steps 1 and 2 checks ran only in their own tests. A compile
# now checks each amended piece's before text against the statute in force before the
# bill, and an HTML and a PDF of one bill against each other.
STATUTES = Path(__file__).parent / "fixtures/v19/statutes"
PDF = BILL.with_suffix(".pdf")


def _none(ids: list[str]) -> Any:
    """One density rule, so the compile has a rule to keep."""
    density = _rule(
        "below the highest currently allowed",
        kind="principle",
        field="max_density_du_per_acre",
        op="reference",
        value=None,
        unit="du per acre",
        reference="livelocal-max-density",
    )
    return _asker(ids, {B: ("density", [density])})


def test_a_compile_checks_before_text_against_the_statute(
    tmp_path: Path, ids: list[str]
) -> None:
    cache = tmp_path / "cache"
    cache.mkdir()
    for s in ("125.01055", "166.04151"):
        (cache / f"{s}-2024.html").write_bytes(
            (STATUTES / f"{s}-2024.html").read_bytes()
        )
    log, _ = _compile(tmp_path, _none(ids))
    step = next(s for s in log.steps if s.step == "statute_check")
    assert step.count > 0
    assert log.statute["match"] > 0
    assert log.statute["checked"] == step.count
    assert all(not w.startswith("statute_check: 125.01055 not") for w in log.warnings)


def test_a_statute_that_cannot_be_read_is_a_warning_not_a_failure(
    tmp_path: Path, ids: list[str]
) -> None:
    log, _ = _compile(tmp_path, _none(ids))
    assert log.status == "ok"
    assert any(w.startswith("statute_check: 125.01055") for w in log.warnings)
    assert log.statute.get("statute not given", 0) > 0


def test_an_html_and_a_pdf_of_one_bill_are_cross_checked(
    tmp_path: Path, ids: list[str]
) -> None:
    log, _ = _compile(tmp_path, _none(ids), [BILL, PDF])
    assert log.status == "ok", log.error
    step = next(s for s in log.steps if s.step == "cross_check")
    assert "html against pdf" in step.detail
    single, _ = _compile(tmp_path / "one", _none(ids), [BILL])
    assert log.pieces == single.pieces  # one bill, not two


def test_the_log_lists_no_rule_pieces_with_the_word_net_and_a_sample(
    tmp_path: Path, ids: list[str]
) -> None:
    """Plan steps 4 and 7 (audit 2026-11-24): every piece left with no rule is listed;
    one holding rule words ("shall", "may not", percent, feet, stories, also in its
    lead-in) is marked for a check first, and up to 10 others are a fixed random
    sample to glance at."""
    from b2p.compiler.ledger import NO_RULE_SAMPLE, word_net

    log, out = _compile(tmp_path, _none(ids))
    ruled = {r.citation.clause for r in load_rules(out).rules}
    listed = {n.piece for n in log.no_rule}
    assert B in ruled and B not in listed
    assert len(listed) == log.pieces - len(ruled)
    net = [n for n in log.no_rule if n.word_net]
    assert net and all(not n.sample for n in net)
    assert sum(n.sample for n in log.no_rule) == min(
        NO_RULE_SAMPLE, len(log.no_rule) - len(net)
    )
    again, _ = _compile(tmp_path / "again", _none(ids))
    assert [n.piece for n in again.no_rule if n.sample] == [
        n.piece for n in log.no_rule if n.sample
    ]
    assert word_net("", "The agency may not require any fee associated with:")
    assert not word_net('As used in this section, the term "board" means', "")


def test_the_same_value_from_two_pieces_of_one_section_is_linked_as_one_rule(
    tmp_path: Path, ids: list[str]
) -> None:
    """Plan step 4 (audit 2026-11-24): the same value stated in two pieces of one
    section is one rule; the later one names the first so the reviewer sees one fact
    (the rules file keeps one citation per rule)."""
    fact = _rule(
        "the proposed development",
        field="applies_to_proposed_development",
        op="set",
        value=True,
        unit="none",
    )
    other = "Section 1, 125.01055(7)(d)2."
    q = answer.CATCH_ALL
    ask = _asker(ids, {D1: (q, [fact]), other: (q, [fact])})
    log, out = _compile(tmp_path, ask)
    rules = {r.citation.clause: r for r in load_rules(out).rules}
    first, second = rules.get(D1), rules.get(other)
    assert first is not None and second is not None, log.rejected
    assert f"same rule as {first.id}" in (second.note or "")
    assert "same rule as" not in (first.note or "")


# Live test 2026-11-30 BUG-14, BUG-15, BUG-16: a long draft reports piece progress, the
# log names every reader with its host, model and request counts and who agreed on each
# piece, and each step's detail says what its numbers count.
def _three_readers(
    tmp_path: Path, ids: list[str], **extra: Any
) -> tuple[Any, list[tuple[str, int, int]]]:
    from b2p.compiler.provider import Target

    quote = "below the highest currently allowed"
    density = _rule(
        quote,
        kind="principle",
        field="max_density_du_per_acre",
        op="reference",
        value=None,
        unit="du per acre",
        reference=None,
    )
    floor = _rule(quote, value=3)
    first = _asker(ids, {B: ("density", [density, floor])})
    second = _asker(ids, {B: ("density", [dict(density)])})
    third = _asker(ids, {B: ("density", [dict(floor)])})
    seen: list[tuple[str, int, int]] = []
    log = assemble.compile_bill(
        [BILL],
        extra.pop("ask", first),
        provider="fake",
        model="first-model",
        target=RECORDED_TARGET,
        rules_id="sb1730-three",
        title="three readers",
        out=tmp_path / "draft.yaml",
        statute_cache=tmp_path / "cache",
        handlers=[Blocked()],
        pieces=True,
        second=answer.Reader(
            "second-model",
            second,
            Target(host="two.invalid", model="second-model", sampling={}),
        ),
        tiebreak=answer.Reader(
            "third-model",
            third,
            Target(host="three.invalid", model="third-model", sampling={}),
        ),
        progress=lambda stage, done, total: seen.append((stage, done, total)),
        **extra,
    )
    return log, seen


def test_progress_reports_each_piece_read_and_the_tie_break(
    tmp_path: Path, ids: list[str]
) -> None:
    log, seen = _three_readers(tmp_path, ids)
    assert log.status == "ok", log.error
    reading = [s for s in seen if s[0] == "reading"]
    assert reading[0] == ("reading", 0, 87)  # the front matter is not asked
    assert reading[-1] == ("reading", 87, 87)
    assert [d for _, d, _ in reading] == sorted(d for _, d, _ in reading)
    assert seen[-1] == ("tie-break", 1, 1)


def test_the_log_names_every_reader_with_host_model_and_request_counts(
    tmp_path: Path, ids: list[str]
) -> None:
    log, _ = _three_readers(tmp_path, ids)
    roles = {r.role: r for r in log.roles}
    assert list(roles) == ["reader 1", "reader 2", "tie-breaker"]
    assert (roles["reader 1"].host, roles["reader 1"].model) == (
        RECORDED_TARGET.host,
        RECORDED_TARGET.model,
    )
    assert (roles["reader 2"].host, roles["reader 2"].model) == (
        "two.invalid",
        "second-model",
    )
    assert (roles["tie-breaker"].host, roles["tie-breaker"].model) == (
        "three.invalid",
        "third-model",
    )
    # The floor's 3 is not in its quote, so each reader giving it is asked again.
    assert roles["reader 1"].calls == 87 + answer.REPAIR_TRIES
    assert roles["reader 2"].calls == 87
    assert roles["tie-breaker"].calls == 1 + answer.REPAIR_TRIES
    assert all(r.errors == r.retries == r.timeouts == 0 for r in log.roles)
    # The stub readers send no host usage, so no count is invented.
    assert all(r.tokens is None for r in log.roles)
    # Who agreed on each piece: the density both readers gave, the floor kept by the
    # tie-breaker's vote.
    votes = log.piece_votes[B]
    assert any(
        "agreed" in v and "first-model" in v and "second-model" in v for v in votes
    )
    assert any("tie-broken" in v and "third-model" in v for v in votes)


def test_a_server_error_retry_and_a_timeout_are_counted_per_reader(
    tmp_path: Path, ids: list[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    from b2p.compiler.provider import ProviderError

    monkeypatch.setattr(answer, "RETRY_WAIT_S", (0.0, 0.0))
    good = _none(ids)
    failed: set[str] = set()

    def flaky(req: ChatRequest) -> dict[str, object]:
        if req.clause_id == D1 and D1 not in failed:
            failed.add(D1)
            raise ProviderError("provider at x timed out after 1 s")
        return good(req)

    log, _ = _compile(tmp_path, flaky)
    assert log.status == "ok", log.error
    (one,) = log.roles
    assert (one.role, one.calls, one.retries, one.errors, one.timeouts) == (
        "reader 1",
        88,
        1,
        1,
        1,
    )


def test_step_details_say_what_each_number_counts(
    tmp_path: Path, ids: list[str]
) -> None:
    log, _ = _compile(tmp_path, _none(ids))
    steps = {s.step: s for s in log.steps}
    statute = steps["statute_check"].detail
    units = log.statute["checked"]
    other = 88 - units
    assert statute.startswith(f"88 pieces: {units} statute units checked")
    assert f"{other} pieces are not a statute unit" in statute
    before = {
        k: v
        for k, v in log.statute.items()
        if k not in ("checked", "not a statute unit")
    }
    assert sum(before.values()) == units
    extract = steps["extract"].detail
    assert "87 asked (front matter not asked)" in extract
    no_rule = sum(
        1 for row in log.coverage_table.values() if "rules" not in row.values()
    )
    assert f"{no_rule} pieces gave no rule" in extract
    flag = steps["flag"].detail
    assert "a flag is a note for the reviewer, not a rejection" in flag
    assert flag.endswith("rejected")


def test_reader_tokens_sum_the_host_usage_per_reader_and_stay_none_without_it() -> None:
    import threading

    from b2p.compiler import provider
    from b2p.compiler.assemble import ReaderLog, _tallied

    request = ChatRequest(
        key="k",
        prompt_version="v",
        system="s",
        user="u",
        clause_id="c",
        clause_sha256="x",
    )

    def host(usage: object) -> Callable[[ChatRequest], dict[str, object]]:
        def ask(req: ChatRequest) -> dict[str, object]:
            provider._usage_seen.value = usage
            return {}

        return ask

    lock = threading.Lock()
    row = ReaderLog(role="reader 1", label="m", host="h", model="m")
    counted = _tallied(host((5, 2, 7)), row, lock)
    counted(request)
    counted(request)
    assert (row.prompt_tokens, row.completion_tokens, row.tokens) == (10, 4, 14)
    bare = ReaderLog(role="reader 2", label="n", host="h", model="n")
    _tallied(host(None), bare, lock)(request)
    assert (bare.prompt_tokens, bare.completion_tokens, bare.tokens) == (None,) * 3


# J10 round 2 (2026-11-30): a non-chat model is refused before any request (BUG-3),
# and a piece asked in parts counts once in the progress (BUG-14).
def test_a_non_chat_model_is_refused_before_any_request(tmp_path: Path) -> None:
    from b2p.compiler.provider import Target

    asked: list[str] = []

    def ask(req: ChatRequest) -> dict[str, object]:
        asked.append(req.clause_id)
        return {"answers": []}

    log = assemble.compile_bill(
        [BILL],
        ask,
        provider="navigator",
        model="text-embedding-3-small",
        target=Target(host="x.invalid", model="text-embedding-3-small", sampling={}),
        rules_id="sb1730-embed",
        title="embed",
        out=tmp_path / "draft.yaml",
        statute_cache=tmp_path / "cache",
        handlers=[Blocked()],
        pieces=True,
    )
    assert log.status == "failed"
    assert (log.error or "").startswith("model_not_chat: ")
    assert "text-embedding-3-small" in (log.error or "")
    assert asked == []


def test_progress_counts_pieces_not_parts(
    tmp_path: Path, ids: list[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(answer, "LONG_PIECE_WORDS", 40)
    monkeypatch.setattr(answer, "PART_WORDS", 20)
    seen: list[tuple[str, int, int]] = []
    whole = _none(ids)

    def by_owner(req: ChatRequest) -> dict[str, object]:
        """Answer every part of B as B (its parts carry " (part k of n)")."""
        owner = req.clause_id.split(" (part ", 1)[0]
        return whole(req.model_copy(update={"clause_id": owner}))  # type: ignore[no-any-return]

    log = assemble.compile_bill(
        [BILL],
        by_owner,
        provider="fake",
        model="fake",
        target=RECORDED_TARGET,
        rules_id="sb1730-parts",
        title="parts",
        out=tmp_path / "draft.yaml",
        statute_cache=tmp_path / "cache",
        handlers=[Blocked()],
        pieces=True,
        progress=lambda stage, done, total: seen.append((stage, done, total)),
    )
    assert log.status == "ok", log.error
    reading = [s for s in seen if s[0] == "reading"]
    assert reading[0] == ("reading", 0, 87)
    assert reading[-1] == ("reading", 87, 87)
    assert len(reading) == 88  # one call per piece, never per part
