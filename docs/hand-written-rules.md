# Writing a rules file by hand (no UF account, no language model)

This page shows how to run a new bill without a UF account: write the rules file by hand, check it, have a person approve it, then run it. Session V09 wrote it for the free path of design row D-4.11.

Drafting rules from bill text uses UF NaviGator and needs a UF account. Everything else, including a new bill written by hand, runs without it. No language model is called anywhere on this path.

## 1. Write the file against the published schema

The rules file format is published as a JSON Schema. Export it with:

```
uv run b2p schemas export docs/schemas
```

and write your file against `docs/schemas/rules-file.schema.json`. A worked synthetic example is `engine/tests/fixtures/hand-written-bill.yaml`.

Every rule carries what a compiled rule carries: the clause it comes from (`citation.clause`), a word-for-word quote of the bill text (`evidence_quote`) and its value and unit.

- `source.kind` stays the document type: `bill`, `ordinance` or `synthetic`. For a bill or ordinance an empty `evidence_quote` is refused.
- Set `source.authoring: hand_written`. A hand-written file names no `provider_host` or `provider_model`.
- `confidence` is the model's own rating, not measured accuracy; it only orders the review queue. A hand-written rule has no model rating: set it to `1.0`.
- Every rule starts `status: pending`, with `reviewer` and `reviewed_at` empty.

## 2. Check it

```
uv run b2p validate my-bill.yaml
```

It prints `OK rules ...`, `authoring: hand_written` and `runnable: no` while any rule is pending, with one line per reason.

## 3. Review it (the same gate as a compiled draft)

A person reads each rule against the bill and sets `status: approved` (or `edited` after changing the value, or `rejected`), with their name in `reviewer` and the time in `reviewed_at`, for example `"2026-11-07T12:00:00Z"`. A rule that is approved or edited without both a reviewer and a review time still cannot run. There is no bulk approval.

## 4. Run it

```
uv run b2p run simulate --counties 11 --scenarios my-bill.yaml
```

The run refuses any rule that is not reviewed. The run folder's `run.json` records `authoring: hand_written` and no provider host or model for the file.
