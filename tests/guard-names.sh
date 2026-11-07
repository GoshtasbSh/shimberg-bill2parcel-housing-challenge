#!/bin/sh
# Session 00 guard test: secret and data file names must be refused by the pre-commit hook and ignored by .gitignore.
# Added after the final review found names such as id_rsa and creds.json slipping through; runs in a temporary git repo.
# Session F1 added the root-anchored design-fixture and pixel-gate report paths, checked in staged and --tracked modes.
set -u
. "$(dirname "$0")/guard-lib.sh"
export SKIP_GITLEAKS=1
names="id_rsa id_ed25519 creds.json credentials secrets.yaml k.p12 k.pfx k.jks x.env .envrc .netrc a.sqlite a.sqlite3 a.db d.xls d.xlsx f.feather m.pkl a.npy p.kml s.tfstate s.tfstate.backup E.XLSX sub/ID_RSA"
fail=0
tmp=tests/guard-names
for n in $names; do
  f="$tmp/$n"; mkdir -p "$(dirname "$f")"; printf 'a\n' > "$f"
  if git check-ignore -q -- "$f"; then :; else echo "FAIL: $n not ignored"; fail=1; fi
  git add -f -- "$f"
  if sh .githooks/pre-commit >/dev/null 2>&1; then echo "FAIL: $n not refused"; fail=1; else echo "ok: $n ignored and refused"; fi
  git reset -q -- "$f"
done
# Session F1: repo-root paths (the hook anchors them at the root), RUNBOOK-v3 section 5.0 fixture privacy.
rooted="app/src/fixtures/design-v2/x.json app/e2e/figma/report/x.html"
for f in $rooted; do
  mkdir -p "$(dirname "$f")"; printf 'a\n' > "$f"
  if git check-ignore -q -- "$f"; then :; else echo "FAIL: $f not ignored"; fail=1; fi
  git add -f -- "$f"
  if sh .githooks/pre-commit >/dev/null 2>&1; then echo "FAIL: $f not refused"; fail=1; else echo "ok: $f ignored and refused"; fi
  git reset -q -- "$f"
  git add -f -- "$f" && git commit -q -m tracked >/dev/null 2>&1
  if sh .githooks/pre-commit --tracked >/dev/null 2>&1; then echo "FAIL: $f not refused in --tracked mode"; fail=1; else echo "ok: $f refused in --tracked mode"; fi
  git rm -q --cached -- "$f" && git commit -q -m untrack >/dev/null 2>&1
done
for n in secret_scanning.md README.md; do
  f="$tmp/$n"; printf 'a\n' > "$f"
  if git check-ignore -q -- "$f"; then echo "FAIL: $n wrongly ignored"; fail=1; else echo "ok: $n not ignored"; fi
done
exit $fail
