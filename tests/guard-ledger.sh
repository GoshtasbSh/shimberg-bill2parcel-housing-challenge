#!/bin/sh
# Session V01 guard test: a clause ledger CSV at the top of rules/ is neither ignored nor refused, and every other CSV still is.
# It runs in a temporary git repo (see guard-lib.sh) so the real working tree is never touched.
set -u
. "$(dirname "$0")/guard-lib.sh"
export SKIP_GITLEAKS=1
fail=0
mkdir -p rules/sub data
for f in rules/livelocal-clause-ledger.csv; do
  printf 'a\n' > "$f"
  if git check-ignore -q -- "$f"; then echo "FAIL: $f ignored"; fail=1; else echo "ok: $f not ignored"; fi
  git add -- "$f"
  if sh .githooks/pre-commit >/dev/null 2>&1; then echo "ok: $f allowed"; else echo "FAIL: $f refused"; fail=1; fi
  git reset -q -- "$f"
done
for f in rules/other.csv rules/sub/x-clause-ledger.csv data/x-clause-ledger.csv x-clause-ledger.csv; do
  printf 'a\n' > "$f"
  if git check-ignore -q -- "$f"; then :; else echo "FAIL: $f not ignored"; fail=1; fi
  git add -f -- "$f"
  if sh .githooks/pre-commit >/dev/null 2>&1; then echo "FAIL: $f not refused"; fail=1; else echo "ok: $f ignored and refused"; fi
  git reset -q -- "$f"
done
exit $fail
