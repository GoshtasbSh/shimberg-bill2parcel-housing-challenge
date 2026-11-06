#!/bin/sh
# Team lead guard test (2026-11-06): the V11a-prep cited research tables (docs/reports/v2/V11a-prep/*.csv,
# sources and section numbers, no data) are neither ignored nor refused; every other CSV still is.
# It runs in a temporary git repo (see guard-lib.sh) so the real working tree is never touched.
set -u
. "$(dirname "$0")/guard-lib.sh"
export SKIP_GITLEAKS=1
fail=0
mkdir -p docs/reports/v2/V11a-prep/sub docs/reports/v2/other data
for f in docs/reports/v2/V11a-prep/zoning-adu-parking.csv docs/reports/v2/V11a-prep/gtfs-licences.csv; do
  printf 'a\n' > "$f"
  if git check-ignore -q -- "$f"; then echo "FAIL: $f ignored"; fail=1; else echo "ok: $f not ignored"; fi
  git add -- "$f" 2>/dev/null
  if ! git diff --cached --name-only | grep -qx "$f"; then echo "FAIL: $f not staged"; fail=1
  elif sh .githooks/pre-commit >/dev/null 2>&1; then echo "ok: $f allowed"; else echo "FAIL: $f refused"; fail=1; fi
  git reset -q -- "$f"
done
for f in docs/reports/v2/V11a-prep/sub/x.csv docs/reports/v2/other/x.csv docs/reports/v2/x.csv data/V11a-prep/x.csv x.csv; do
  mkdir -p "$(dirname "$f")"
  printf 'a\n' > "$f"
  if git check-ignore -q -- "$f"; then :; else echo "FAIL: $f not ignored"; fail=1; fi
  git add -f -- "$f"
  if sh .githooks/pre-commit >/dev/null 2>&1; then echo "FAIL: $f not refused"; fail=1; else echo "ok: $f ignored and refused"; fi
  git reset -q -- "$f"
done
exit $fail
