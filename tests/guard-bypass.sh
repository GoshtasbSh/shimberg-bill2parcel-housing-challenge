#!/bin/sh
# Regression test: .env.example exemption must not leak, and extension rules must be case-insensitive.
set -u
root=$(git rev-parse --show-toplevel); cd "$root" || exit 1
fail=0
cleanup() { git reset -q -- docs/plans/.env.example data/.env.example A.CSV B.ZIP sub/.env.example .env.example 2>/dev/null; rm -rf docs/plans/.env.example data/.env.example A.CSV B.ZIP sub/.env.example; rmdir docs/plans docs 2>/dev/null; rmdir data sub 2>/dev/null; }
trap cleanup EXIT
mkdir -p docs/plans data sub
for f in docs/plans/.env.example data/.env.example A.CSV B.ZIP; do printf 'a\n' > "$f"; done
printf 'a\n' > sub/.env.example
for f in docs/plans/.env.example data/.env.example A.CSV B.ZIP; do
  git add -f -- "$f"
  if sh .githooks/pre-commit >/dev/null 2>&1; then echo "FAIL: $f not refused"; fail=1; else echo "ok: $f refused"; fi
  git reset -q -- "$f"
done
git add -f -- .env.example
if sh .githooks/pre-commit >/dev/null 2>&1; then echo "ok: root .env.example allowed"; else echo "FAIL: root .env.example refused"; fail=1; fi
git reset -q -- .env.example
git add -f -- sub/.env.example
if sh .githooks/pre-commit >/dev/null 2>&1; then echo "ok: sub/.env.example allowed"; else echo "FAIL: sub/.env.example refused"; fail=1; fi
git reset -q -- sub/.env.example
exit $fail
