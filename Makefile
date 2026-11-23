# One entry point for setting up, testing, linting, guarding and SBOM output of the Bill2Parcel repo.
# Session 00 made it; targets for later sessions print the session that will provide them.
# CI runs `make setup test lint`, so a green local run means the same commands passed.

.PHONY: docs geo-context setup test guard-tests lint guard sbom figma-diff public-gates fetch fetch-sample run reproduce reproduce-sample calibrate compiler-eval release api api-sample types report up node-version bench bench-baseline bench-scale uv-lock-digest fingerprint-sample publish sbom-local run2 setup-tool quick-check judge-walk

NODE_MIN := 22.22.2
# NODE_AT_LEAST reads a version like v22.22.3 on stdin and succeeds when it is NODE_MIN or newer.
NODE_AT_LEAST = awk -F. -v min=$(NODE_MIN) '{sub(/^v/,""); split(min,m,"."); ok=1; for(i=1;i<=3;i++){if($$i+0>m[i]+0)break; if($$i+0<m[i]+0){ok=0;break}}} END{exit !ok}'
# If the node on PATH is older than NODE_MIN, recipes use the newest nvm v22 that meets it (NVM_DIR, else ~/.nvm).
# Only make's PATH changes; the shell and the nvm default stay as they are. CI's setup-node 22 already meets NODE_MIN.
NVM_NODES := $(or $(NVM_DIR),$(HOME)/.nvm)/versions/node
NODE22_BIN := $(shell node -v 2>/dev/null | $(NODE_AT_LEAST) || for v in $$(ls "$(NVM_NODES)" 2>/dev/null | grep '^v22\.' | sort -t. -k2,2nr -k3,3nr); do "$(NVM_NODES)/$$v/bin/node" -v 2>/dev/null | $(NODE_AT_LEAST) && { echo "$(NVM_NODES)/$$v/bin"; break; }; done)
# GNU Make 3.81 (macOS) runs a simple recipe line without a shell and finds it on the old PATH, so recipes go through env sh.
ifneq ($(NODE22_BIN),)
export PATH := $(NODE22_BIN):$(PATH)
SHELL := /usr/bin/env sh
endif
PW_DEPS := $(if $(CI),--with-deps,)

setup:
	@command -v node >/dev/null 2>&1 || { echo "setup: Node.js is not installed; install Node $(NODE_MIN) or newer (see .nvmrc)." >&2; exit 1; }
	@node -v | $(NODE_AT_LEAST) \
		|| { echo "setup: Node $(NODE_MIN) or newer is required, found $$(node -v); install Node 22 (for example 'nvm install 22'), and make will use it." >&2; exit 1; }
	@command -v uv >/dev/null 2>&1 || { echo "setup: uv is not installed; see https://docs.astral.sh/uv/ to install it." >&2; exit 1; }
	@command -v pnpm >/dev/null 2>&1 || { echo "setup: pnpm is not on PATH; run 'corepack enable' under Node 22." >&2; exit 1; }
	uv sync
	pnpm -C app install --frozen-lockfile
	pnpm -C app exec playwright install $(PW_DEPS) chromium
	@if git rev-parse --is-inside-work-tree >/dev/null 2>&1; then git config core.hooksPath .githooks && echo "setup: git hooks path set to .githooks"; fi
	@command -v gitleaks >/dev/null 2>&1 || echo "setup: WARNING gitleaks is not installed; the pre-commit hook will refuse commits until you install it (brew install gitleaks) or set SKIP_GITLEAKS=1." >&2

# Session V34 (fresh-e2e F7): install what running the tool needs, without the Playwright
# browser (make setup adds it for the end-to-end tests). OFFLINE=1 installs from the local
# uv and pnpm caches only. quick-check is the first-look check: every layer manifest valid,
# then the synthetic run, calibrate and reproduce of make reproduce-sample (no download).
setup-tool:
	@command -v uv >/dev/null 2>&1 || { echo "setup-tool: uv is not installed; see https://docs.astral.sh/uv/ to install it." >&2; exit 1; }
	@command -v pnpm >/dev/null 2>&1 || { echo "setup-tool: pnpm is not on PATH; run 'corepack enable' under Node 22." >&2; exit 1; }
	uv sync --frozen $(if $(OFFLINE),--offline,)
	pnpm -C app install --frozen-lockfile $(if $(OFFLINE),--offline,)
quick-check:
	uv run b2p data validate
	@$(MAKE) --no-print-directory reproduce-sample

test: guard-tests
	uv run pytest -q -rs
	pnpm -C app test
	pnpm -C app e2e
	# Session V27: the judged static site over a real make publish output (playwright.static.config.ts, port 4397).
	pnpm -C app e2e:static
	# Session V23: the workbench login against an API with a test-only credential file in a temp folder (playwright.login.config.ts).
	pnpm -C app e2e:login

# Prints the node version that make recipes run with (tests/guard-node.sh checks it).
node-version:
	@node -v

guard-tests:
	@for t in tests/guard-*.sh; do [ "$$t" = tests/guard-lib.sh ] && continue; echo "guard-tests: $$t"; sh "$$t" || exit 1; done

lint: guard
	uv run ruff check .
	uv run ruff format --check .
	uv run mypy engine api tools bench
	uv run python -I tools/import_lint.py
	uv run python -I tools/call_lint.py
	# engine/b2p/uv_lock.sha256 must hold uv.lock's sha256 (V04, ARCH-4 tree hash).
	uv run python -I tools/uv_lock_digest.py --check
	# NOTICE must equal its render from data.lock (V03; about 0.45 s warm).
	uv run b2p data notice --check
	@$(MAKE) --no-print-directory types
	@git diff --exit-code --stat app/src/api/types.ts app/src/api/openapi.json \
		|| { echo "types.ts or openapi.json is stale; run make types and commit them." >&2; exit 1; }
	# Session V09: the Figure schema, figure.ts, vocab.ts and the glossary are generated too.
	@git diff --exit-code --stat docs/schemas/figure.v1.json app/src/api/figure.ts \
		app/src/api/vocab.ts app/src/api/emptyValue.ts docs/glossary.md \
		app/src/api/validateFigure.gen.js app/src/api/validateFigure.gen.d.ts \
		|| { echo "figure or vocab files are stale; run make types and commit them." >&2; exit 1; }
	@untracked=$$(git ls-files --others --exclude-standard docs/schemas/figure.v1.json \
		app/src/api/figure.ts app/src/api/vocab.ts app/src/api/emptyValue.ts docs/glossary.md \
		app/src/api/validateFigure.gen.js app/src/api/validateFigure.gen.d.ts) && test -z "$$untracked" \
		|| { echo "figure or vocab files are not committed: $$untracked" >&2; exit 1; }
	# Session V34 (ARCH-26): the generated docs must equal make docs (git diff empty).
	@$(MAKE) --no-print-directory docs >/dev/null
	@git diff --exit-code --stat docs/method.md docs/method/ADDING-A-METHOD.md README.md \
		app/src/content/model-sources.ts docs/DATA_PROVENANCE.md \
		|| { echo "generated docs are stale; run make docs and commit them." >&2; exit 1; }
	@untracked=$$(git ls-files --others --exclude-standard docs/method/ADDING-A-METHOD.md docs/DATA_PROVENANCE.md) && test -z "$$untracked" \
		|| { echo "generated docs are not committed: $$untracked" >&2; exit 1; }
	pnpm -C app typecheck
	pnpm -C app lint:hex

# Session V34 (ARCH-26, A2-M8): write the docs that come from code: the marked blocks of
# docs/method.md and README.md, docs/method/ADDING-A-METHOD.md (tools/make_docs.py, which
# first runs the methods registry gate), app/src/content/model-sources.ts and
# docs/DATA_PROVENANCE.md (tools/data_provenance.py, from data.lock and the manifests; TL-5).
docs:
	uv run python -I tools/make_docs.py
	uv run python -I tools/how_sources.py
	uv run python -I tools/data_provenance.py

# Session V04: rewrite engine/b2p/uv_lock.sha256 after uv.lock changes (lint checks it).
uv-lock-digest:
	uv run python -I tools/uv_lock_digest.py --write

guard:
	sh .githooks/pre-commit --tracked
	uv run python -I tools/case_lint.py

# Session F1: the FIGMA PIXEL GATE (RUNBOOK-v3 section 5.0) over every built frame of docs/design/figma-v2/FRAME-MAP.csv in both
# themes. Skips with a notice when the private design pack is absent; FIGMA_REQUIRED=1 makes that an error. B2P_SESSION=<id> or the
# branch name names the session; FIGMA_ALL=1 checks every frame once every builder has a MERGED row. F1 gate tightening: the design
# fixtures are regenerated from the pack first (a fresh clone had stale fixtures: spec-focus-states red at 4.19%); with no pack there
# is nothing to regenerate, and the runner prints its skip notice (or fails under FIGMA_REQUIRED=1).
test-study:
	@if [ -d "$${B2P_FIGMA_PACK:-docs/design/figma-v2}/strings" ]; then pnpm -C app fixtures:design; fi
	pnpm -C app exec playwright test --config playwright.study.config.ts $(STUDY_TEST_ARGS)

figma-diff:
	@if [ -d "$${B2P_FIGMA_PACK:-docs/design/figma-v2}/strings" ]; then pnpm -C app fixtures:design; fi
	pnpm -C app e2e:figma

sbom:
	mkdir -p sbom
	uv export --quiet --frozen --all-packages --format cyclonedx1.5 -o sbom/python.cdx.json
	npx -y @cdxgen/cdxgen@13.3.0 -t js --no-install-deps --spec-version 1.6 -o sbom/app.cdx.json app
	uv run python -c 'import json,sys; [sys.exit(f"sbom: {p} is not CycloneDX") for p in ("sbom/python.cdx.json","sbom/app.cdx.json") if json.load(open(p)).get("bomFormat")!="CycloneDX"]; print("sbom: python.cdx.json and app.cdx.json are CycloneDX")'

# Session V34 (TL-5): the same two SBOMs built offline (uv export --frozen --offline and
# app/pnpm-lock.yaml) in sbom/local/, every licence filled from the installed package
# metadata or flagged (NOT FOUND, copyleft, bundled GNU code), with sbom/local/licences.md.
# NODE_MODULES (default app/node_modules) is read only; nothing is fetched.
NODE_MODULES ?= app/node_modules
sbom-local:
	uv run --offline python -I tools/sbom_local.py --node-modules "$(NODE_MODULES)" --out "$(SBOM_DIR)"

public-gates:
	@vis=$$(gh repo view --json visibility -q .visibility) || exit 1; \
	if [ "$$vis" != "PUBLIC" ]; then echo "public-gates: repo is $$vis; secret scanning and push protection need it public (or paid Secret Protection). Refusing." >&2; exit 1; fi
	gh api -X PATCH 'repos/{owner}/{repo}' \
		-f 'security_and_analysis[secret_scanning][status]=enabled' \
		-f 'security_and_analysis[secret_scanning_push_protection][status]=enabled' \
		--jq '.security_and_analysis'
	# Session V34 (TL-5, template REPO_SETUP_GUIDE step 5): private vulnerability reporting (SECURITY.md).
	gh api -X PUT 'repos/{owner}/{repo}/private-vulnerability-reporting' --silent
	gh api 'repos/{owner}/{repo}/private-vulnerability-reporting' --jq '"private vulnerability reporting enabled: \(.enabled)"'

# Session 02: fetch every layer. A3 (team lead, 2026-11-06): b2p data fetch --all with no
# county list fetches Alachua (11) only; all counties only with B2P_STATEWIDE=1 (server only).
# Data goes to B2P_DATA_DIR (default data/); docs/data.md explains each layer.
# Parcels come from the local File Geodatabase B2P_FGIO_GDB (default data/Parcels.gdb when
# it exists); without one they come from the FGIO REST layer (A1-4, V25 row 18).
# Paths are quoted because the project folder name contains spaces.
fetch fetch-sample: export B2P_FGIO_GDB ?= $(wildcard $(CURDIR)/data/Parcels.gdb)
fetch:
	uv run b2p data fetch --all
# Session F7 for V34 (G1): --sample skips a layer that lists a single download over
# 100 MB (nal-prior-dor, the statewide 2023F zip) and prints the command to fetch it.
fetch-sample:
	uv run b2p data fetch --all --counties 11 --sample
# Session F3 (run 9): the Georgia/Alabama context band of the results maps. One Census
# file (cb_2025_us_state_500k.zip, 3,245,373 bytes, team lead STATUS row "F3 GA/AL
# context"); writes app/src/map/flContextData.ts and one lock-only data.lock row (the
# raw zip is deleted). Run on main after the merge, then b2p data notice.
geo-context:
	uv run b2p geo context --state fl
	uv run b2p data notice
# Session 05: a simulation run for Alachua (DOR county 11) into workspace/runs, then
# reproduce of the newest simulation run there (inputs re-hashed, outputs compared).
# reproduce-sample builds the clearly synthetic store in a temporary folder, runs the
# five benchmarks on it with an illustrative assumption copy (hard cost lowered so the
# ranges are not all 0) and reproduces the run; CI runs it. Nothing is downloaded. The
# assumption copy sits in the data folder, since reproduce reads inputs only under the
# repo root or the data root.
# Session 06: calibrate writes calibration.json (priors, backtest, proxy accuracy,
# limitations) next to the newest simulation run; reproduce-sample also calibrates the
# sample run before reproducing it, which shows reproduce ignores that file.
B2P_DATA ?= $${B2P_DATA_DIR:-$(CURDIR)/data}
run:
	B2P_DATA_DIR="$(B2P_DATA)" uv run b2p run simulate --counties 11
# Session F7 (Q1, lead decision 2026-11-22): make reproduce RUN=<id> reproduces the
# named run, a run id under workspace/runs or a run folder; without RUN, the newest run.
# b2p reproduce prints the data.lock sha, futures and seed, and run_hash it verified.
RUN ?=
reproduce:
	@run="$(RUN)"; \
	if [ -n "$$run" ]; then \
		if [ -f "$$run/manifest.json" ]; then latest="$$run/manifest.json"; \
		elif [ -f "workspace/runs/$$run/manifest.json" ]; then latest="workspace/runs/$$run/manifest.json"; \
		else echo "reproduce: no run $$run in workspace/runs (RUN takes a run id or a run folder)" >&2; exit 1; fi; \
	else latest=$$(ls -t workspace/runs/*/manifest.json 2>/dev/null | head -n 1); fi; \
	if [ -z "$$latest" ]; then echo "reproduce: no simulation run in workspace/runs; run make run first" >&2; exit 1; fi; \
	B2P_DATA_DIR="$(B2P_DATA)" uv run b2p reproduce "$$latest"
# Session V34 (fresh-e2e F3): a real Alachua 2.x run, the headline model: the 2.x assumption
# set and the county's fitted-parameter file (validation/fitted/12001-<sha>.json). FITTED
# defaults to the sha of the one such file; with none or several, set FITTED=<sha>.
FITTED ?= $(patsubst validation/fitted/12001-%.json,%,$(wildcard validation/fitted/12001-*.json))
run2:
	@test "$(words $(FITTED))" = 1 || { echo "run2: expected one validation/fitted/12001-<sha>.json, found $(words $(FITTED)); set FITTED=<sha>" >&2; exit 1; }
	B2P_DATA_DIR="$(B2P_DATA)" uv run b2p run simulate --counties 11 \
		--assumptions assumptions/fl-2026q3-v2.yaml --fitted 12001=$(FITTED)
calibrate:
	@latest=$$(ls -t workspace/runs/*/manifest.json 2>/dev/null | head -n 1); \
	if [ -z "$$latest" ]; then echo "calibrate: no simulation run in workspace/runs; run make run first" >&2; exit 1; fi; \
	B2P_DATA_DIR="$(B2P_DATA)" uv run b2p calibrate --run "$$(dirname "$$latest")"
reproduce-sample:
	@tmp=$$(mktemp -d) && trap 'rm -rf "$$tmp"' EXIT && \
	uv run python engine/tests/synth_store.py "$$tmp/data" "$$tmp/data/illustrative.yaml" && \
	B2P_DATA_DIR="$$tmp/data" uv run b2p run simulate --counties 11 --out "$$tmp/runs" \
		--assumptions "$$tmp/data/illustrative.yaml" && \
	B2P_DATA_DIR="$$tmp/data" uv run b2p calibrate --run "$$(ls -d "$$tmp"/runs/*/ | head -n 1)" && \
	B2P_DATA_DIR="$$tmp/data" uv run b2p reproduce "$$(ls -d "$$tmp"/runs/*/ | head -n 1)"
# Session V04 (ARCH-5): the synthetic sample simulation that CI runs on ubuntu x86_64
# and macOS arm64, then compares with b2p fingerprint compare under the committed rule
# bench/cross_machine_rule.yaml. FP_OUT keeps the run folder. Nothing is downloaded.
FP_OUT ?= workspace/fingerprint-sample
fingerprint-sample:
	@tmp=$$(mktemp -d) && trap 'rm -rf "$$tmp"' EXIT && \
	uv run python engine/tests/synth_store.py "$$tmp/data" "$$tmp/data/illustrative.yaml" && \
	B2P_DATA_DIR="$$tmp/data" uv run b2p run simulate --counties 11 --out "$(FP_OUT)" \
		--assumptions "$$tmp/data/illustrative.yaml"
# Session V27 (WP1b, WD-4, ARCH-19): the static judged site. It calls the b2p publish CLI,
# so with k: null in assumptions/publish.yaml the site publishes without the 1 km grid
# (publish.json says so) and every grid export is refused (lead decision 2026-11-22).
# Only each project's published_run_id goes out (run.json with the job's Figures), plus
# bills.json and publish.json, swapped in whole. PUBLISH_WORKSPACE (default workspace),
# PUBLISH_OUT (default publish) and PUBLISH_CONFIG (default the repo publish.yaml).
PUBLISH_WORKSPACE ?= workspace
PUBLISH_OUT ?= publish
publish:
	uv run b2p publish --workspace "$(PUBLISH_WORKSPACE)" --out "$(PUBLISH_OUT)" $(if $(PUBLISH_CONFIG),--config "$(PUBLISH_CONFIG)",) $(if $(PUBLISH_ALLOW_SYNTHETIC),--allow-synthetic,)
# Session 07 recheck: compile every compiler gold fixture offline (fake provider replaying
# the committed recordings), score it and write evidence/compiler-accuracy.json, which
# calibrate reads after checking its gold, recordings and sources hashes. Rerun and
# commit the file after any change to the gold, the recordings or the compiler.
compiler-eval:
	uv run b2p compiler-accuracy
# Session V34 WP1 (D-4.9): the release folder (data.lock, NOTICE, release.json,
# SHA256SUMS, one tar per shippable source and county) in OUT, which must not exist.
# Nothing is uploaded; counsel-held, fetch-only and public-record rows never ship.
# Gate 1.7 (R7d7): it first builds the offline SBOM (make sbom-local) and ships it in
# OUT/sbom/, listed in release.json and SHA256SUMS.
OUT ?= workspace/release
SBOM_DIR ?= sbom/local
release: sbom-local
	B2P_DATA_DIR="$(B2P_DATA)" uv run b2p release build --out "$(OUT)" --sbom "$(SBOM_DIR)"
# Session F7 (lead, 2026-11-22): the fresh-clone judge walk of REF (default main) in a new
# folder under worktrees/: setup, reproduce-sample, both app builds, a synthetic published
# site on a free port, every public route curled and its h1 checked; times per step.
# No real data, no lock; see tools/judge_walk.sh.
REF ?= main
judge-walk:
	bash tools/judge_walk.sh "$(REF)"
# Session 08: the API on 127.0.0.1:8000. Without B2P_WORKSPACE, make api first seeds the
# synthetic sample workspace (workspace/sample, labeled "synthetic sample (illustrative)")
# when workspace/sample/projects is absent; with B2P_WORKSPACE set it serves that
# workspace as is, with data from B2P_DATA_DIR or data/. api-sample refuses
# B2P_WORKSPACE and B2P_DATA_DIR, so it never writes into a real workspace or data
# folder. types regenerates app/src/api/types.ts from the API schema with every API
# variable unset and no .env, so the schema never depends on this machine; lint fails
# when the committed types.ts differs from it. Session V09: types also writes
# docs/schemas (figure.v1.json from b2p.figure), app/src/api/figure.ts from it (the
# only TS Figure type), and app/src/api/vocab.ts plus docs/glossary.md from vocab.yaml.
# V09 WP2: and app/src/api/validateFigure.gen.js (+ .d.ts), the ajv standalone validator of figure.v1.json.
# Session V28 (fix branch): API_PORT (default 8000) lets each worktree's e2e run its own API.
API_PORT ?= 8000
api:
	@if [ -z "$${B2P_WORKSPACE:-}" ] && [ ! -d workspace/sample/projects ]; then \
		$(MAKE) --no-print-directory api-sample || exit 1; fi
	uv run python -m b2p_api.app serve --port $(API_PORT)
api-sample:
	@if [ -n "$${B2P_WORKSPACE:-}" ] || [ -n "$${B2P_DATA_DIR:-}" ]; then \
		echo "api-sample: builds only workspace/sample with its own data; unset B2P_WORKSPACE and B2P_DATA_DIR." >&2; \
		exit 1; fi
	env -u B2P_WORKSPACE -u B2P_DATA_DIR uv run python -m b2p_api.app seed-sample
types:
	@tmp=$$(mktemp -d) && trap 'rm -rf "$$tmp"' EXIT && \
	env -u B2P_WORKSPACE -u B2P_DATA_DIR -u B2P_LAYERS_DIR -u B2P_ASSUMPTIONS \
		-u B2P_API_ORIGINS -u B2P_API_COUNTIES B2P_API_ENV_FILE=/nonexistent \
		uv run python -m b2p_api.app openapi > "$$tmp/openapi.json" && \
	pnpm -C app types "$$tmp/openapi.json" && \
	cp "$$tmp/openapi.json" app/src/api/openapi.json
	uv run b2p schemas export docs/schemas >/dev/null
	pnpm -C app types:figure
	pnpm -C app types:validator
	uv run python -I tools/vocab_gen.py
# Session V02 (ARCH-2, D-1.35): make bench takes the bench lock in worktrees/.bench.lock,
# runs every case (1 cold run discarded, then 5 warm), writes bench/results/<utc>.json and,
# when bench/baseline.json exists, fails on a confirmed per-stage regression. Real Alachua
# cases need B2P_DATA_DIR (else data/) with b2p.duckdb and are skipped without it.
# make bench-baseline SESSION=Vnn writes bench/baseline.json on the fixed bench machine.
# bench/README.md explains the protocol, the gate and the exit codes.
bench:
	uv run python -m bench run $(if $(SESSION),--session "$(SESSION)",)
bench-baseline:
	@if [ -z "$(SESSION)" ]; then echo "bench-baseline: set SESSION=Vnn" >&2; exit 64; fi
	uv run python -m bench baseline --session "$(SESSION)"
report:
	@echo "make report is available from Session 12"
up:
	@echo "make up is available from Session 14"

# Session V02b (A1-3a): opt-in scale bench. Synthetic replica stores of 1, 10 and 67 counties are
# built once into worktrees/.scale-cache (B2P_SCALE_CACHE overrides) and b2p run simulate runs on
# them. Not part of make bench. Options: SIZES=1 SCENARIOS=1,5 WARM=5 RECORD=1 SESSION=Vnn.
# A3 (team lead, 2026-11-06): SIZES above 1 run only on the statewide server (B2P_STATEWIDE=1).
# RECORD=1 writes the rows under the scale key of bench/baseline.json (refused above the load cap).
bench-scale:
	uv run python -m bench scale $(if $(SIZES),--sizes "$(SIZES)",) $(if $(SCENARIOS),--scenarios "$(SCENARIOS)",) $(if $(WARM),--warm "$(WARM)",) $(if $(SESSION),--session "$(SESSION)",) $(if $(RECORD),--record,)
