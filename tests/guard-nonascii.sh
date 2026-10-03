#!/bin/sh
# Session 00 guard test: forbidden extensions under non-ASCII names must be refused by the pre-commit guard.
# It runs in a temporary git repo (see guard-lib.sh) in both staged and --tracked modes.
set -u
. "$(dirname "$0")/guard-lib.sh"
export SKIP_GITLEAKS=1
fail=0
mkdir -p data
printf 'a\n' > 'data/é.csv'; printf 'a\n' > 'é.zip'; printf 'a\n' > 'docs-é.zip'
for f in 'data/é.csv' 'é.zip' 'docs-é.zip'; do
  git add -f -- "$f"
  if sh .githooks/pre-commit >/dev/null 2>&1; then echo "FAIL staged: $f not refused"; fail=1; else echo "ok staged: $f refused"; fi
  git reset -q -- "$f"
done
git add -f -- 'é.zip'
if sh .githooks/pre-commit --tracked >/dev/null 2>&1; then echo "FAIL tracked: é.zip not refused"; fail=1; else echo "ok tracked: é.zip refused"; fi
git reset -q -- 'é.zip'
exit $fail
