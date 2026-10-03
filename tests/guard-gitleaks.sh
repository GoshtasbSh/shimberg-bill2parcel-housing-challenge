#!/bin/sh
# Session 00 guard test: the pre-commit hook fails closed without gitleaks, prints paths with spaces whole, and scans content.
# It runs in a temporary git repo (see guard-lib.sh); the content checks run only where gitleaks is installed.
set -u
. "$(dirname "$0")/guard-lib.sh"
fail=0
mkdir -p nogl
ln -s "$(command -v git)" nogl/git
nogl_path="$work/nogl:/usr/bin:/bin"
printf 'hello\n' > clean.txt
git add -- clean.txt

if PATH=$nogl_path command -v gitleaks >/dev/null 2>&1; then
  echo "skip: gitleaks is in /usr/bin or /bin, cannot simulate a machine without it"
else
  out=$(PATH=$nogl_path sh .githooks/pre-commit 2>&1); rc=$?
  if [ $rc -ne 0 ] && printf '%s' "$out" | grep -q 'guard: gitleaks is not installed; install it (brew install gitleaks) or set SKIP_GITLEAKS=1 to bypass'; then
    echo "ok: staged mode fails closed without gitleaks"
  else
    echo "FAIL: staged mode without gitleaks exited $rc: $out"; fail=1
  fi
  if PATH=$nogl_path SKIP_GITLEAKS=1 sh .githooks/pre-commit >/dev/null 2>&1; then echo "ok: SKIP_GITLEAKS=1 bypasses"; else echo "FAIL: SKIP_GITLEAKS=1 did not bypass"; fail=1; fi
  out=$(PATH=$nogl_path sh .githooks/pre-commit --tracked 2>&1); rc=$?
  if [ $rc -eq 0 ] && printf '%s' "$out" | grep -q "CI's gitleaks job"; then echo "ok: --tracked without gitleaks notes CI coverage"; else echo "FAIL: --tracked without gitleaks exited $rc: $out"; fail=1; fi
fi

mkdir -p data
printf 'a\n' > 'data/my file.csv'
git add -f -- 'data/my file.csv'
out=$(SKIP_GITLEAKS=1 sh .githooks/pre-commit 2>&1)
if printf '%s\n' "$out" | grep -qx '  "data/my file.csv"'; then echo "ok: path with a space printed on one line"; else echo "FAIL: path printout was: $out"; fail=1; fi
git rm -q --cached -- 'data/my file.csv'

if command -v gitleaks >/dev/null 2>&1; then
  # The token is split so this file itself never matches a gitleaks rule.
  head=ghp_; tail=Zx8Kq2Lm9Pw4Rt7Yu1Io3Ap6Sd5Fg0Hj2Kl8
  printf 'token = "%s%s"\n' "$head" "$tail" > leak.txt
  git add -- leak.txt
  if sh .githooks/pre-commit >/dev/null 2>&1; then echo "FAIL: staged secret not refused"; fail=1; else echo "ok: staged secret refused"; fi
  if sh .githooks/pre-commit --tracked >/dev/null 2>&1; then echo "FAIL: tracked secret not refused"; fail=1; else echo "ok: tracked secret refused"; fi
  git rm -q --cached -- leak.txt
  if sh .githooks/pre-commit --tracked >/dev/null 2>&1; then echo "ok: clean tracked tree passes"; else echo "FAIL: clean tracked tree refused"; fail=1; fi
else
  echo "skip: gitleaks not installed, content scan checks left to CI's gitleaks job"
fi
exit $fail
