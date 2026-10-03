#!/bin/sh
# Session 00 guard test: the .env.example exemption must not leak, and extension rules must be case-insensitive.
# It runs the pre-commit hook inside a temporary git repo (see guard-lib.sh), never the real working tree.
set -u
. "$(dirname "$0")/guard-lib.sh"
export SKIP_GITLEAKS=1
fail=0
mkdir -p docs/plans data sub
for f in docs/plans/.env.example data/.env.example A.CSV B.ZIP .env.example sub/.env.example; do printf 'a\n' > "$f"; done
for f in docs/plans/.env.example data/.env.example A.CSV B.ZIP; do
  git add -f -- "$f"
  if sh .githooks/pre-commit >/dev/null 2>&1; then echo "FAIL: $f not refused"; fail=1; else echo "ok: $f refused"; fi
  git reset -q -- "$f"
done
for f in .env.example sub/.env.example; do
  git add -f -- "$f"
  if sh .githooks/pre-commit >/dev/null 2>&1; then echo "ok: $f allowed"; else echo "FAIL: $f refused"; fail=1; fi
  git reset -q -- "$f"
done
exit $fail
