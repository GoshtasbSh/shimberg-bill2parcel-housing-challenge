#!/usr/bin/env bash
# The checker's walkthrough of the Bill2Parcel API: 19 numbered checks against a running
# sample server, each printing its step and HTTP status, stopping at the first surprise.
# Session 08 made it. Start the server first, isolated from the repo .env:
#   env -u B2P_LLM_BASE_URL -u B2P_LLM_API_KEY -u B2P_LLM_MODEL -u B2P_DATA_DIR \
#     -u B2P_LAYERS_DIR -u B2P_WORKSPACE B2P_API_ENV_FILE=/nonexistent make api
# then run: bash api/tests/walkthrough.sh [base_url]. Every response body is saved in a
# temp folder; step 17 starts its own short server on a temp workspace with a sentinel
# key, so no real key is ever needed. It uses only curl and uv run python.

set -u
BASE="${1:-http://127.0.0.1:8000}"
REPO="$(cd "$(dirname "$0")/../.." && pwd)"
cd "$REPO" || exit 1
unset VIRTUAL_ENV
WORK="$(mktemp -d "${TMPDIR:-/tmp}/b2p-walkthrough.XXXXXX")"
OUT="$WORK/responses"
mkdir -p "$OUT"
SAMPLE_LAYERS="$REPO/workspace/sample/layers"
BILL="$REPO/engine/tests/fixtures/compiler/bills/synthetic-adu.txt"
BENCHMARKS='["adu-benchmark","fees-benchmark","missing-middle-benchmark","parking-benchmark","transit-benchmark"]'
BENCHMARKS_2='["adu-benchmark","fees-benchmark","missing-middle-benchmark","parking-benchmark"]'
SENTINEL="sk-walkthrough-sentinel"
REVIEWER="Walkthrough checker"
N=0
STATUS=""
BODY=""
HASH=""
KEY_PID=""
STUB_PID=""
RESTORE_LAYER=""

cleanup() {
	[ -n "$KEY_PID" ] && kill "$KEY_PID" 2>/dev/null
	[ -n "$STUB_PID" ] && kill "$STUB_PID" 2>/dev/null
	if [ -n "$RESTORE_LAYER" ] && [ ! -d "$SAMPLE_LAYERS/$RESTORE_LAYER" ]; then
		cp -R "$REPO/layers/$RESTORE_LAYER" "$SAMPLE_LAYERS/$RESTORE_LAYER"
	fi
}
trap cleanup EXIT

fail() {
	echo "FAIL: $*" >&2
	echo "responses saved in $OUT" >&2
	exit 1
}

step() { echo; echo "== $*"; }

# call NAME METHOD PATH [curl args...]: saves the body as NN-NAME.json in $OUT and sets
# STATUS and BODY. Writes carry X-B2P-Client: app unless the caller sets NO_CLIENT=1.
call() {
	local name="$1" method="$2" path="$3"
	shift 3
	N=$((N + 1))
	BODY="$OUT/$(printf '%03d' "$N")-$name.json"
	local client=(-H "X-B2P-Client: app")
	if [ "$method" = GET ] || [ "${NO_CLIENT:-0}" = 1 ]; then client=(); fi
	STATUS=$(curl -sS --max-time 300 -o "$BODY" -w '%{http_code}' -X "$method" \
		${client[@]+"${client[@]}"} "$@" "$API$path") || STATUS="000"
	echo "   $method $path -> $STATUS"
}

expect() {
	[ "$STATUS" = "$1" ] || fail "expected HTTP $1, got $STATUS: $(head -c 600 "$BODY")"
}

# py EXPR FILE: evaluates EXPR with d = the JSON in FILE and prints the result. EXPR is
# always a literal written in this script, never server text, so eval is safe here.
py() {
	uv run --quiet python -c 'import json,sys; d=json.load(open(sys.argv[2])); r=eval(sys.argv[1]); print(r if isinstance(r,str) else json.dumps(r))' "$1" "$2"
}

# json_post NAME METHOD PATH JSON [curl args...]
json_post() {
	local name="$1" method="$2" path="$3" data="$4"
	shift 4
	call "$name" "$method" "$path" -H "Content-Type: application/json" --data "$data" "$@"
}

# wait_job JOB [any]: polls until the job ends; it must end done unless "any" is given.
wait_job() {
	local job="$1" state="" end=$((SECONDS + 300))
	while [ $SECONDS -lt $end ]; do
		call "job-$job" GET "/api/jobs/$job" >/dev/null
		state=$(py 'd["state"]' "$BODY")
		case "$state" in done | failed) break ;; esac
		sleep 0.5
	done
	echo "   job $job: $state"
	[ "$state" = "done" ] || [ "${2:-}" = any ] || fail "job $job ended $state: $(head -c 600 "$BODY")"
}

# load_draft PROJECT: reads the draft into BODY and its hash into HASH (no subshell, so
# the response counter and BODY stay right).
load_draft() {
	call draft GET "/api/projects/$1/draft"
	expect 200
	HASH=$(py 'd["hash"]' "$BODY")
}

API="$BASE"

step "0. health and the no-model check"
call health GET /api/health
[ "$STATUS" = 000 ] && fail "no server answers at $BASE; start it with make api (see the top of this script)"
expect 200
LABEL=$(py 'd["label"]' "$BODY")
echo "   label: $LABEL"
[ "$LABEL" = "synthetic sample (illustrative)" ] || fail "the walkthrough expects the synthetic sample server, got label $LABEL"
json_post check-project POST /api/projects '{"title":"Walkthrough no-model check"}'
expect 201
CHECK=$(py 'd["id"]' "$BODY")
json_post check-paste POST "/api/projects/$CHECK/bill/text" '{"text":"An act relating to a walkthrough check that no fixture holds.\nSection 1. Nothing."}'
expect 201
json_post check-compile POST "/api/projects/$CHECK/compile" '{}'
if [ "$STATUS" != 409 ] || [ "$(py 'd["code"]' "$BODY")" != no_model ]; then
	fail "the server is using a model; start it with B2P_API_ENV_FILE=/nonexistent"
fi
echo "   compile refused with no_model"

step "1. create a project"
json_post project POST /api/projects '{"title":"Walkthrough ADU"}'
expect 201
PID=$(py 'd["id"]' "$BODY")
echo "   project $PID"

step "2. upload synthetic-adu.txt"
call upload POST "/api/projects/$PID/bill" -F "file=@$BILL;type=text/plain"
expect 201

step "3. compile and wait"
json_post compile POST "/api/projects/$PID/compile" '{}'
expect 202
wait_job "$(py 'd["id"]' "$BODY")"

step "4. approve one rule by PATCH (no bulk approval exists, A2-4)"
load_draft "$PID"
FIRST=$(py '[r["id"] for r in d["rules_file"]["rules"] if r["status"] == "pending"][0]' "$BODY")
json_post approve PATCH "/api/projects/$PID/draft/rules/$FIRST" "{\"action\":\"approve\",\"base_hash\":\"$HASH\",\"reviewer\":\"$REVIEWER\"}"
expect 200
echo "   approved: $FIRST, left: $(py 'd["counts"].get("pending", 0)' "$BODY")"

step "5. commit while rules are pending"
load_draft "$PID"
PENDING=$(py '[r["id"] for r in d["rules_file"]["rules"] if r["status"] == "pending"]' "$BODY")
COUNT=$(echo "$PENDING" | uv run --quiet python -c 'import json,sys; print(len(json.load(sys.stdin)))')
[ "$COUNT" -gt 0 ] || fail "step 4 left no pending rule, so step 5 cannot be checked"
json_post commit-pending POST "/api/projects/$PID/rules/commit" "{\"version\":\"1.0.0\",\"note\":\"first\",\"reviewer\":\"$REVIEWER\",\"base_hash\":\"$HASH\"}"
expect 409
[ "$(py 'd["code"]' "$BODY")" = rules_pending ] || fail "expected rules_pending"
REASON=$(py 'd["reason"]' "$BODY")
echo "   reason: $REASON"
case "$REASON" in "$COUNT rules are still pending review.") ;; *) fail "the reason does not give the count $COUNT" ;; esac

step "6. reject each pending rule with a reason"
for RULE in $(echo "$PENDING" | uv run --quiet python -c 'import json,sys; print("\n".join(json.load(sys.stdin)))'); do
	load_draft "$PID"
	json_post reject PATCH "/api/projects/$PID/draft/rules/$RULE" "{\"action\":\"reject\",\"base_hash\":\"$HASH\",\"reason\":\"walkthrough: out of scope\",\"reviewer\":\"$REVIEWER\"}"
	expect 200
done

step "7. commit 1.0.0"
load_draft "$PID"
json_post commit POST "/api/projects/$PID/rules/commit" "{\"version\":\"1.0.0\",\"note\":\"first\",\"reviewer\":\"$REVIEWER\",\"base_hash\":\"$HASH\"}"
expect 201

RUN_BODY="{\"benchmarks\":$BENCHMARKS,\"draws\":16,\"seed\":3}"
step "8. create a run, see it queued, wait"
json_post run1 POST "/api/projects/$PID/runs" "$RUN_BODY"
expect 202
[ "$(py 'd["state"]' "$BODY")" = queued ] || fail "the new run is not queued"
J1=$(py 'd["id"]' "$BODY")
wait_job "$J1"
RUN1=$(py 'd["result"]["run_id"]' "$BODY")
echo "   run $RUN1"

step "9. run detail and counties"
call run1-detail GET "/api/projects/$PID/runs/$RUN1"
expect 200
call run1-counties GET "/api/projects/$PID/runs/$RUN1/counties?scenario=adu-benchmark"
expect 200

step "10. a second run, then its diff against the first"
# The diff pairs the runs draw by draw, so the second run keeps the first one's seed and draw
# count (the same simulated futures) and differs by its benchmark set (V30 fresh e2e F2).
json_post run2 POST "/api/projects/$PID/runs" "{\"benchmarks\":$BENCHMARKS_2,\"draws\":16,\"seed\":3}"
expect 202
wait_job "$(py 'd["id"]' "$BODY")"
RUN2=$(py 'd["result"]["run_id"]' "$BODY")
call diff GET "/api/projects/$PID/runs/$RUN2/diff?against=$RUN1"
expect 200

step "11. publish the first, then the second; the first is unpublished"
call publish1 POST "/api/projects/$PID/runs/$RUN1/publish"
expect 200
call publish2 POST "/api/projects/$PID/runs/$RUN2/publish"
expect 200
call run1-after GET "/api/projects/$PID/runs/$RUN1"
expect 200
[ "$(py 'd["status"]' "$BODY")" = unpublished ] || fail "the first run is still published"
echo "   first run: unpublished"

json_post uploads-project POST /api/projects '{"title":"Walkthrough uploads"}'
expect 201
UP=$(py 'd["id"]' "$BODY")

step "12. a 60 MB upload is refused"
mkdir -p "$WORK/files"
dd if=/dev/zero of="$WORK/files/big.pdf" bs=1048576 count=60 2>/dev/null
call too-large POST "/api/projects/$UP/bill" -F "file=@$WORK/files/big.pdf;type=application/pdf"
expect 413

step "13. a traversal file name gets a generated stored name"
printf 'An act relating to a small text bill uploaded under a hostile name.\nSection 1. Nothing.\n' > "$WORK/files/plain.txt"
call traversal POST "/api/projects/$UP/bill" -F "file=@$WORK/files/plain.txt;filename=../../evil.pdf;type=application/pdf"
expect 201
STORED=$(py 'd["stored_name"]' "$BODY")
echo "   stored_name: $STORED"
echo "$STORED" | grep -Eq '^bill-[0-9a-f]{16}\.(pdf|txt|html)$' || fail "stored_name is not generated"
FOUND=$(find "$REPO/workspace" "$REPO/api" -name 'evil.pdf' 2>/dev/null)
[ -z "$FOUND" ] || fail "a file named evil.pdf exists: $FOUND"

step "14. a PNG upload is refused"
printf '\211PNG\r\n\032\n\000\000\000\rIHDR' > "$WORK/files/image.png"
call png POST "/api/projects/$UP/bill" -F "file=@$WORK/files/image.png;type=image/png"
expect 415

step "15. two runs back to back: the second is queued at position 2, never overlapping"
json_post run3 POST "/api/projects/$PID/runs" "{\"benchmarks\":$BENCHMARKS,\"draws\":16,\"seed\":5}"
expect 202
J3=$(py 'd["id"]' "$BODY")
json_post run4 POST "/api/projects/$PID/runs" "{\"benchmarks\":$BENCHMARKS,\"draws\":16,\"seed\":6}"
expect 202
J4=$(py 'd["id"]' "$BODY")
POSITION=$(py 'd["position"]' "$BODY")
echo "   second job position: $POSITION"
[ "$POSITION" = 2 ] || fail "the second run is not at position 2"
wait_job "$J3"
FIRST="$BODY"
wait_job "$J4"
uv run --quiet python -c '
import json, sys
a, b = (json.load(open(p)) for p in sys.argv[1:3])
print("   first ran", a["started_at"], "to", a["finished_at"])
print("   second ran", b["started_at"], "to", b["finished_at"])
sys.exit(0 if a["finished_at"] <= b["started_at"] else 1)' "$FIRST" "$BODY" || fail "the two runs overlapped"

step "16. a layer folder deleted by hand blocks a new run"
LAYER=flood-nfhl
[ -d "$SAMPLE_LAYERS/$LAYER" ] || fail "$SAMPLE_LAYERS/$LAYER is not there"
RESTORE_LAYER="$LAYER"
rm -rf "${SAMPLE_LAYERS:?}/${LAYER:?}"
json_post blocked POST "/api/projects/$PID/runs" "$RUN_BODY"
expect 409
[ "$(py 'd["code"]' "$BODY")" = run_blocked ] || fail "expected run_blocked"
LINE=$(py '"\n".join(i for i in d["items"] if "layer '"$LAYER"'" in i)' "$BODY")
echo "   $LINE"
case "$LINE" in *"steps that used it:"*) ;; *) fail "no dependents line for $LAYER" ;; esac
cp -R "$REPO/layers/$LAYER" "$SAMPLE_LAYERS/$LAYER"
RESTORE_LAYER=""
echo "   restored $LAYER from the repo layers/"

step "17. the model key never shows up (second server, own temp workspace, sentinel key)"
KEY="$WORK/key"
mkdir -p "$KEY/ws" "$KEY/data/test-inputs"
cp -R "$REPO/layers" "$KEY/layers"
B2P_DATA_DIR="$KEY/data" B2P_LAYERS_DIR="$KEY/layers" uv run --quiet python \
	engine/tests/synth_store.py "$KEY/data" "$KEY/data/test-inputs/illustrative.yaml" >/dev/null \
	|| fail "the synthetic store for the key check could not be built"
free_port() { uv run --quiet python -c 'import socket; s=socket.socket(); s.bind(("127.0.0.1",0)); print(s.getsockname()[1])'; }
STUB_PORT=$(free_port)
# The stub answers every call with an error and appends one line per call to STUB_HITS
# ("bearer" when the call carried the sentinel key, else "other"); the file is outside
# the grepped folders and never holds the key itself.
STUB_HITS="$WORK/stub-hits"
: >"$STUB_HITS"
uv run --quiet python -c '
import http.server, sys
port, hits, key = int(sys.argv[1]), sys.argv[2], sys.argv[3]
class Refuse(http.server.BaseHTTPRequestHandler):
    def do_POST(self):
        size = int(self.headers.get("Content-Length") or 0)
        self.rfile.read(size)
        seen = "bearer" if self.headers.get("Authorization") == "Bearer " + key else "other"
        with open(hits, "a") as f:
            f.write(seen + "\n")
        self.send_response(500); self.send_header("Content-Length", "2"); self.end_headers()
        self.wfile.write(b"{}")
    do_GET = do_POST
    def log_message(self, *args):
        pass
http.server.HTTPServer(("127.0.0.1", port), Refuse).serve_forever()' "$STUB_PORT" "$STUB_HITS" "$SENTINEL" &
STUB_PID=$!
KEY_PORT=$(free_port)
B2P_API_LOG="$KEY/server.log"
# The provider allows only https to the NaviGator host, so the key server gets that URL
# and a test-only urllib handler (the PROVIDER_HANDLERS seam the pytest key tests use)
# that sends each https call to the plain http stub on 127.0.0.1. No call leaves the host.
env -u B2P_LLM_BASE_URL -u B2P_LLM_API_KEY -u B2P_LLM_MODEL \
	B2P_WORKSPACE="$KEY/ws" B2P_DATA_DIR="$KEY/data" B2P_LAYERS_DIR="$KEY/layers" \
	B2P_API_ENV_FILE=/nonexistent B2P_LLM_MODEL=stub B2P_LLM_API_KEY="$SENTINEL" \
	B2P_LLM_BASE_URL="https://api.ai.it.ufl.edu/v1" \
	uv run --quiet python -c '
import http.client, sys, urllib.request
from b2p_api import app, projects
stub_port, port = int(sys.argv[1]), sys.argv[2]
class Loopback(urllib.request.HTTPSHandler):
    def https_open(self, req):
        def connect(host, **options):
            return http.client.HTTPConnection("127.0.0.1", stub_port, timeout=options.get("timeout"))
        return self.do_open(connect, req)
projects.PROVIDER_HANDLERS = (Loopback(),)
sys.exit(app.main(["serve", "--port", port]))' "$STUB_PORT" "$KEY_PORT" >"$B2P_API_LOG" 2>&1 &
KEY_PID=$!
API="http://127.0.0.1:$KEY_PORT"
for _ in $(seq 1 120); do
	curl -s -o /dev/null --max-time 2 "$API/api/health" && break
	sleep 0.5
done
call key-health GET /api/health
expect 200
json_post key-project POST /api/projects '{"title":"Walkthrough key check"}'
expect 201
KP=$(py 'd["id"]' "$BODY")
# A bill the parser splits into clauses, so the compile gets as far as the model call
# (with all three B2P_LLM_* set, NaviGator is used even for a fixture bill).
call key-upload POST "/api/projects/$KP/bill" -F "file=@$BILL;type=text/plain"
expect 201
json_post key-compile POST "/api/projects/$KP/compile" '{}'
# The compile must reach the stub and fail there; a refusal before any call (409) would
# leave the key unsent and the grep below proving nothing.
case "$STATUS" in
202) wait_job "$(py 'd["id"]' "$BODY")" any ;;
409) fail "the key-check compile was refused before any model call: $(py 'd["code"] + ": " + d["reason"]' "$BODY")" ;;
*) fail "unexpected compile answer $STATUS" ;;
esac
[ "$(py 'd["state"]' "$BODY")" = failed ] || fail "the key-check compile did not fail against the error stub"
BEARER=$(grep -c '^bearer$' "$STUB_HITS")
echo "   the stub got $(wc -l <"$STUB_HITS" | tr -d ' ') call(s), $BEARER carrying the sentinel key; the job failed"
[ "$BEARER" -ge 1 ] || fail "the stub never got a call carrying the sentinel key, so the grep would prove nothing"
call key-jobs GET "/api/jobs?project_id=$KP"
expect 200
kill "$KEY_PID" 2>/dev/null
wait "$KEY_PID" 2>/dev/null
KEY_PID=""
kill "$STUB_PID" 2>/dev/null
wait "$STUB_PID" 2>/dev/null
STUB_PID=""
printf 'control %s\n' "$SENTINEL" >"$WORK/control.txt"
grep -q "$SENTINEL" "$WORK/control.txt" || fail "grep cannot see the sentinel in a control file"
HITS=$(grep -rl "$SENTINEL" "$B2P_API_LOG" "$KEY/ws" "$OUT" 2>/dev/null)
[ -z "$HITS" ] || fail "the sentinel key appears in: $HITS"
echo "   no match in the server log, the temp workspace or $(find "$OUT" -type f | wc -l | tr -d ' ') saved responses"
API="$BASE"

step "18. cross-site write and a foreign Host are refused"
NO_CLIENT=1 json_post cross-site POST /api/projects '{"title":"From another site"}' -H "Origin: https://evil.test"
expect 403
[ "$(py 'd["code"]' "$BODY")" = cross_site ] || fail "expected cross_site"
call bad-host GET /api/health -H "Host: evil.test"
expect 400

echo
echo "walkthrough passed: every step gave the expected answer; responses in $OUT"
