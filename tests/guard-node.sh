#!/bin/sh
# Session 03 guard test: when the node on PATH is older than NODE_MIN, make recipes use the newest nvm v22 that meets it.
# It runs a copy of the Makefile against fake node binaries in a temporary folder (see guard-lib.sh), so the real Node setup is never touched.
# With no fitting nvm v22 the setup target must still stop with its Node version error.
set -u
. "$(dirname "$0")/guard-lib.sh"
fail=0
cp "$src/Makefile" Makefile || exit 1

fake_node() { mkdir -p "$1" && printf '#!/bin/sh\necho %s\n' "$2" > "$1/node" && chmod +x "$1/node"; }

# A tools folder holding only what make needs, so no real node can leak in from the system PATH.
mkdir -p tools
for t in make sh awk ls grep sort; do ln -s "$(command -v "$t")" "tools/$t" || exit 1; done
fake_node old v20.19.2
fake_node new v24.14.0
fake_node nvm/versions/node/v22.22.3/bin v22.22.3
fake_node nvm/versions/node/v22.9.0/bin v22.9.0
fake_node nvm/versions/node/v22.22.1/bin v22.22.1
fake_node nvm/versions/node/v18.20.8/bin v18.20.8
fake_node low/versions/node/v22.9.0/bin v22.9.0
mkdir -p home && ln -s "$work/nvm" home/.nvm

check() { # name, expected output, then the env assignments for make
  name=$1 want=$2; shift 2
  got=$(env -i "$@" make -s node-version 2>&1)
  if [ "$got" = "$want" ]; then echo "ok: $name"; else echo "FAIL: $name (want $want, got $got)"; fail=1; fi
}
check "node 20 on PATH uses the newest nvm v22 from NVM_DIR" v22.22.3 HOME="$work/home" NVM_DIR="$work/nvm" PATH="$work/old:$work/tools"
check "without NVM_DIR the nvm folder under HOME is used" v22.22.3 HOME="$work/home" PATH="$work/old:$work/tools"
check "a node on PATH that meets NODE_MIN is kept" v24.14.0 HOME="$work/home" NVM_DIR="$work/nvm" PATH="$work/new:$work/tools"
check "an nvm v22 older than NODE_MIN is not used" v20.19.2 HOME="$work/home" NVM_DIR="$work/low" PATH="$work/old:$work/tools"

out=$(env -i HOME="$work/home" NVM_DIR="$work/low" PATH="$work/old:$work/tools" make -s setup 2>&1)
case $out in
  *"setup: Node 22.22.2 or newer is required, found v20.19.2"*) echo "ok: setup refuses node 20 when no nvm v22 fits" ;;
  *) echo "FAIL: setup did not refuse node 20 (got: $out)"; fail=1 ;;
esac
exit $fail
