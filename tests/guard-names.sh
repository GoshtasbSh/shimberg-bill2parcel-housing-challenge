#!/bin/sh
# Session 00 guard test: secret and data file names must be refused by the pre-commit hook and ignored by .gitignore.
# Added after the final review found names such as id_rsa and creds.json slipping through; runs in a temporary git repo.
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
for n in secret_scanning.md README.md; do
  f="$tmp/$n"; printf 'a\n' > "$f"
  if git check-ignore -q -- "$f"; then echo "FAIL: $n wrongly ignored"; fail=1; else echo "ok: $n not ignored"; fi
done
exit $fail
