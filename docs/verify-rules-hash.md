# Verify a committed rules version

This page tells a reviewer how to check that a committed rules file is the one the project recorded. Fix round 1 (live test 2026-11-30, BUG-26) wrote it.

A version record holds two hashes. `hash` checks the rules; `file_sha256` checks the file's bytes.

## What the project records

Each commit adds one entry to `rules_versions` in the project's `project.json` (also returned by `GET /api/projects/{id}/rules`):

- `hash`: the canonical content hash of the rules (`b2p.rules.rules_hash`). It is the SHA-256 of the validated rules as canonical JSON (keys sorted, no spaces, UTF-8), with fields at their old defaults left out so older files keep their hash. It ignores key order, comments and YAML layout, so two files that hold the same rules give the same `hash`.
- `file_sha256`: the SHA-256 of the exact bytes written to the file, set at commit. A version committed before this field existed has `null`.
- `file`: the committed file, `rules/<rules_id>-<version>.yaml`, written once (read only, mode 0444) and never rewritten once recorded. One exception: a file of a version that `rules_versions` does not list was left by a commit that stopped before it saved its record; the next commit of that version deletes it and writes the file again.

The `hash` is not the SHA-256 of the file's bytes. Run `shasum -a 256` on the file to get the byte hash. Use the byte hash to compare two copies of one file (for example a copy sent to a judge). Use the canonical hash to check the rules the project recorded.

## Check the canonical hash

From the `bill2parcel/` folder:

```sh
uv run python -c "import sys; from pathlib import Path; from b2p.public import load_rules, rules_hash; print(rules_hash(load_rules(Path(sys.argv[1]))))" workspace/<...>/projects/<id>/rules/<id>-1.0.0.yaml
```

The printed value must equal the version's `hash` in `project.json`. A different value means the rules in the file changed after the commit.

## Check the file bytes

```sh
shasum -a 256 workspace/<...>/projects/<id>/rules/<id>-1.0.0.yaml
```

The printed value must equal the version's `file_sha256` in `project.json`. A different value means the file's bytes changed after the commit (even a change that leaves the rules the same, such as a comment). Keep the value with any copy you hand out. For a version with `file_sha256: null`, check the canonical hash instead.

## Who approved what

- A rule a person approved, edited or rejected names that person in `reviewer` and the time in `reviewed_at`. An edit given with a reason adds `reviewer edited: <reason>` to the rule's `note`, and the commit's changelog entry lists each edit reason given since the version before it (joined by ` | `). A person's approve, edit or reject also clears `approval: default`.
- A rule approved by default at commit carries `approval: default`, no `reviewer` and no `reviewed_at`. Its note ends `approved by default at commit (no reviewer action)`. The version record's `reviewer` names who committed.
- A rule the compiler's code check rejected has `status: rejected`, no reviewer and a note that starts `rejected:` with the reason codes. The engine never reads a rejected rule.
- Each committed version carries the changelog of the version before it, then its own entry.
