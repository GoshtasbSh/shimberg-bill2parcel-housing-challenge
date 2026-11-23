#!/usr/bin/env bash
# This script walks the judge's path on a fresh clone, end to end: clone a ref, make setup, make reproduce-sample, both app builds,
# a synthetic published site served on a free port, curl of every public route and a Playwright check of each route's h1. It prints
# the time and PASS or FAIL of each step. Session F7 made it at the project lead's request (2026-11-22); run it as
# `make judge-walk [REF=main]` or `bash tools/judge_walk.sh [ref]`.
#
# No real data: every B2P_ variable is unset, the site is the synthetic `make publish` output of app/e2e/static/make_site.py, and
# nothing is fetched beyond what make setup installs from the uv and pnpm caches. It works in a new folder under worktrees/, takes
# no lock, binds 127.0.0.1 on a port nobody holds, and removes the folder after a pass (JUDGE_WALK_KEEP=1 keeps it; a failure keeps
# it with its logs).
set -uo pipefail

REF="${1:-main}"
HERE="$(cd "$(dirname "$0")" && pwd)"
COMMON="$(git -C "$HERE" rev-parse --path-format=absolute --git-common-dir)"
SRC="$(dirname "$COMMON")"
ROOT="${JUDGE_WALK_ROOT:-$(dirname "$SRC")/worktrees}"
SHA="$(git -C "$SRC" rev-parse --verify --quiet "$REF^{commit}")" || { echo "judge-walk: unknown ref $REF" >&2; exit 2; }
mkdir -p "$ROOT"
DIR="$(mktemp -d "$ROOT/.judge-walk.XXXXXX")"
REPO="$DIR/repo"
LOGS="$DIR/logs"
mkdir -p "$LOGS"
for v in $(env | sed -n 's/^\(B2P_[A-Za-z0-9_]*\)=.*/\1/p'); do unset "$v"; done

now() { perl -MTime::HiRes=time -e 'printf "%.2f", time'; }
SERVER=""
FAILED=0
ROWS=()
cleanup() {
  [ -n "$SERVER" ] && kill "$SERVER" 2>/dev/null
  if [ "$FAILED" -eq 0 ] && [ "${JUDGE_WALK_KEEP:-0}" != "1" ]; then rm -rf "$DIR"; else echo "judge-walk: kept $DIR (logs in $LOGS)"; fi
}
trap cleanup EXIT

# step NAME CMD...: runs CMD in the clone with its output in logs/NAME.log; a step after a failure is skipped.
step() {
  local name="$1"; shift
  if [ "$FAILED" -ne 0 ]; then ROWS+=("$(printf '%-16s %8s  SKIP' "$name" '-')"); return; fi
  local t0 t1 rc
  t0="$(now)"
  cd "$REPO" 2>/dev/null || cd "$DIR"
  "$@" >"$LOGS/$name.log" 2>&1  # in this shell, so serve keeps its server pid
  rc=$?
  cd "$DIR"
  t1="$(now)"
  local secs; secs="$(awk -v a="$t0" -v b="$t1" 'BEGIN{printf "%.2f", b-a}')"
  if [ "$rc" -eq 0 ]; then ROWS+=("$(printf '%-16s %7ss  PASS' "$name" "$secs")")
  else ROWS+=("$(printf '%-16s %7ss  FAIL rc=%s (logs/%s.log)' "$name" "$secs" "$rc" "$name")"); FAILED=1; tail -20 "$LOGS/$name.log" >&2; fi
  echo "${ROWS[${#ROWS[@]}-1]}"
}

free_port() { python3 -c 'import socket; s=socket.socket(); s.bind(("127.0.0.1",0)); print(s.getsockname()[1]); s.close()'; }

serve() {
  local port; port="$(free_port)"
  node app/node_modules/vite/bin/vite.js preview --outDir "$DIR/dist-static" --host 127.0.0.1 --port "$port" --strictPort \
    >"$LOGS/serve-server.log" 2>&1 &
  SERVER=$!
  BASE="http://127.0.0.1:$port"
  echo "$BASE" >"$DIR/base"
  for _ in $(seq 1 120); do
    [ "$(curl -s -o /dev/null -w '%{http_code}' "$BASE/data/publish.json")" = "200" ] && { echo "serving $BASE"; return 0; }
    kill -0 "$SERVER" 2>/dev/null || return 1
    sleep 0.5
  done
  return 1
}

routes() {  # the same list as tools/judge_walk/routes.spec.ts
  python3 - "$DIR/site" <<'PY'
import json, sys
site = sys.argv[1]
run = json.load(open(f"{site}/bills.json"))["bills"][0]["run_id"]
fips = json.load(open(f"{site}/runs/{run}/run.json"))["places"][0]["fips"]
q, b = f"run_hash={run}", f"/fl/published/{run[:8]}"
for r in ["/", "/how-it-works", f"{b}?{q}", f"{b}?geo=county:{fips}&{q}", f"{b}/why?{q}", f"{b}/compare?{q}",
          f"{b}/rules?{q}", f"{b}/note?{q}", f"{b}/reproduce?{q}", f"/ut/published/{run[:8]}?{q}", "/no-such-page"]:
    print(r)
PY
}

curl_routes() {
  local base; base="$(cat "$DIR/base")"
  local bad=0 r code bytes
  while read -r r; do
    read -r code bytes < <(curl -s -o /dev/null -w '%{http_code} %{size_download}\n' "$base$r")
    echo "$code ${bytes}B $r"
    [ "$code" = "200" ] && [ "$bytes" -gt 0 ] || bad=1
  done < <(routes)
  return "$bad"
}

h1_routes() {
  mkdir -p app/e2e-walk
  cp "$HERE/judge_walk/routes.spec.ts" "$HERE/judge_walk/playwright.config.ts" app/e2e-walk/
  JUDGE_WALK_SITE="$DIR/site" JUDGE_WALK_BASE="$(cat "$DIR/base")" \
    pnpm -C app exec playwright test -c e2e-walk/playwright.config.ts
}

echo "judge-walk: $REF = $SHA, in $DIR, node $(node -v 2>/dev/null || echo missing), $(TZ=America/New_York date '+%Y-%m-%d %H:%M %Z')"
step clone          git clone --quiet "$SRC" "$REPO"
step checkout       git -C "$REPO" checkout --quiet --detach "$SHA"
step setup          make setup
step reproduce      make reproduce-sample
step build-default  bash -c "pnpm -C app build && mv app/dist '$DIR/dist-default' && test -s '$DIR/dist-default/index.html'"
step publish-site   uv run python app/e2e/static/make_site.py "$DIR/site"
step build-static   bash -c "pnpm -C app run build:static --outDir '$DIR/dist-static' --emptyOutDir && cp -R '$DIR/site' '$DIR/dist-static/data'"
step serve          serve
step curl-routes    curl_routes
step h1-routes      h1_routes

echo
for f in curl-routes h1-routes; do [ -s "$LOGS/$f.log" ] && { echo "== $f"; grep -E '^[0-9]{3} |walk route|passed|failed' "$LOGS/$f.log"; }; done
echo
echo "judge-walk summary ($REF $SHA)"
printf '%s\n' "${ROWS[@]}"
if [ "$FAILED" -eq 0 ]; then echo "judge-walk: PASS"; else echo "judge-walk: FAIL"; fi
exit "$FAILED"
