.DEFAULT_GOAL := help
SHELL := /bin/bash

PYTHON ?= .venv/bin/python
RUFF ?= .venv/bin/ruff
MYPY ?= .venv/bin/mypy
PYTEST ?= .venv/bin/pytest
RTFS ?= .venv/bin/rtfs
UV ?= uv
IDENTITY_REPORT_DIR ?= build/identity
SBOM_SOURCE ?= .
CYCLONEDX_BOM_VERSION ?= 9.0.2

CACHE_DIR ?= $(HOME)/.cache/rtfs
MCP_HOST ?= 127.0.0.1
MCP_PORT ?= 8000

.PHONY: help venv install install-redis install-mcp install-all \
        lint format format-check typecheck test test-unit test-e2e test-fast fuzz cov docs-check sbom \
        bench bench-json bench-v1 bench-v2 bench-v2-native bench-quality identity-quality \
        bruno-test pyodide-test skills-test wheel-test wasm-build wasm-smoke wasm-live check \
        mcp-stdio mcp-sse mcp-http serve docker-up docker-down docker-lock docs-reference docs-build docs-serve doctor doctor-json cache-clear build clean

help: ## Display available Make targets
	@awk 'BEGIN {FS = ":.*##"; printf "\nUsage:\n  make \033[36m<target>\033[0m\n"} /^##@/ { printf "\n\033[1m%s\033[0m\n", substr($$0, 5) } /^[a-zA-Z0-9_-]+:.*?##/ { printf "  \033[36m%-16s\033[0m %s\n", $$1, $$2 }' $(MAKEFILE_LIST)

##@ Setup
venv: ## Create local Python virtual environment (.venv)
	@test -d .venv || $(UV) venv

install: venv ## Install rtfs in editable mode with dev dependencies
	$(UV) pip install -e ".[dev]" --python $(PYTHON)

install-redis: venv ## Install rtfs with Redis cache extra and dev dependencies
	$(UV) pip install -e ".[redis,dev]" --python $(PYTHON)

install-mcp: venv ## Install rtfs with FastMCP server extra and dev dependencies
	$(UV) pip install -e ".[mcp,dev]" --python $(PYTHON)

install-all: venv ## Install rtfs with all optional extras (redis, mcp, dev)
	$(UV) pip install -e ".[all,dev]" --python $(PYTHON)

##@ Quality & Testing
lint: ## Run Ruff linter across the repository
	$(RUFF) check .

format: ## Auto-fix lint issues and format code with Ruff
	$(RUFF) check --fix .
	$(RUFF) format .

format-check: ## Check code formatting without modifying files
	$(RUFF) format --check .

typecheck: ## Run Mypy static type checker on src/rtfs
	$(MYPY) src/rtfs

test: ## Run full pytest suite with verbose output
	$(PYTEST) -v

test-unit: ## Run unit test suite (tests/unit)
	$(PYTEST) tests/unit -v

test-e2e: ## Run end-to-end test suite (tests/e2e)
	$(PYTEST) tests/e2e -v

test-fast: ## Run pytest suite stopping on first failure
	$(PYTEST) -x -q

fuzz: ## Fuzz every parser with the deep nightly profile (takes minutes)
	HYPOTHESIS_PROFILE=nightly $(PYTEST) tests/fuzz

docs-check: ## Check Markdown links/anchors and run markdownlint (needs npx)
	$(PYTHON) scripts/check_docs.py
	npx --yes markdownlint-cli2@0.25.0

cov: ## Run pytest with terminal coverage report
	$(PYTEST) --cov=rtfs --cov-report=term-missing -q

bench: ## Run parser and cache latency benchmarks
	$(PYTHON) scripts/benchmark.py

bench-json: ## Run benchmarks and emit JSON with peak memory
	$(PYTHON) scripts/benchmark.py --json

bench-v1: ## Run AST v1 screenplay quality benchmark (corpus v3)
	$(RTFS) benchmark run --ast-version 1 --output /tmp/rtfs-bench-v1.json
	$(RTFS) benchmark compare benchmarks/baselines/corpus-v4/ast-v1.json /tmp/rtfs-bench-v1.json --max-drop 0.02

bench-v2: ## Run AST v2 screenplay quality benchmark (corpus v3)
	$(RTFS) benchmark run --ast-version 2 --output /tmp/rtfs-bench-v2.json
	$(RTFS) benchmark compare benchmarks/baselines/corpus-v4/ast-v2.json /tmp/rtfs-bench-v2.json --max-drop 0.02

bench-v2-native: ## Run AST v2 native-only screenplay quality benchmark (corpus v3)
	$(RTFS) benchmark run --ast-version 2 --require-native --output /tmp/rtfs-bench-v2-native.json
	$(RTFS) benchmark compare benchmarks/baselines/corpus-v4/ast-v2-native-only.json /tmp/rtfs-bench-v2-native.json --max-drop 0.02

bench-quality: bench-v1 bench-v2 bench-v2-native ## Run all 3 screenplay benchmark quality gates (corpus v3)

identity-quality: ## Run the offline identity evaluation and compare its measured baseline
	mkdir -p "$(IDENTITY_REPORT_DIR)"
	$(RTFS) identity benchmark run --split evaluation --output "$(IDENTITY_REPORT_DIR)/evaluation.json" --markdown "$(IDENTITY_REPORT_DIR)/evaluation.md" --force >/dev/null
	$(RTFS) identity benchmark compare benchmarks/identity/baselines/evaluation-v1.json "$(IDENTITY_REPORT_DIR)/evaluation.json" >"$(IDENTITY_REPORT_DIR)/comparison.json"

bruno-test: ## Run Bruno API collection tests against local rtfs serve
	cd bruno && npx @usebruno/cli run health.bru metrics.bru search.bru parse.bru stats.bru v2-parse.bru v2-convert.bru --env local
	cd bruno && npx @usebruno/cli run revision --env local

pyodide-test: ## Verify pure-Python Pyodide-safe imports without optional deps
	$(PYTEST) tests/unit/test_pyodide_safe.py -v

skills-test: ## Verify agent skills frontmatter and MCP prompt parity
	$(PYTEST) tests/unit/test_skills_parity.py -v

wheel-test: ## Verify built wheel includes py.typed and MCP templates
	$(PYTEST) tests/unit/test_wheel_contents.py -v

wasm-build: ## Build rtfs-parser-wasm TypeScript package
	cd packages/parser-wasm && npm install && npm run build

wasm-smoke: ## Run Playwright browser WASM smoke test for rtfs-parser-wasm
	cd packages/parser-wasm && npm run test:smoke

wasm-live: ## Real Pyodide parse test against a wheel built from this checkout (needs network)
	rm -rf /tmp/rtfs-whl && uv build --wheel -o /tmp/rtfs-whl
	cd packages/parser-wasm && npm run build && RTFS_WHEEL="$$(ls /tmp/rtfs-whl/pyrtfs-*.whl)" npm run test:pyodide

check: lint format-check typecheck test ## Run all quality gates (ruff + format-check + mypy + pytest)

##@ Servers & Docker
mcp-stdio: ## Run the FastMCP server over stdio transport
	$(RTFS) mcp --transport stdio

mcp-sse: ## Run the FastMCP server over SSE transport (MCP_HOST, MCP_PORT)
	$(RTFS) mcp --transport sse --host $(MCP_HOST) --port $(MCP_PORT)

mcp-http: ## Run the FastMCP server over streamable-http transport
	$(RTFS) mcp --transport streamable-http --host $(MCP_HOST) --port $(MCP_PORT)

serve: ## Run the optional FastAPI HTTP server (pyrtfs[api])
	$(RTFS) serve --host $(MCP_HOST) --port $(MCP_PORT)

docker-up: ## Start rtfs-api + Redis in background via Docker Compose
	docker compose up -d

docker-down: ## Stop Docker Compose services
	docker compose down

docker-lock: ## Upgrade and rewrite requirements-docker.txt, the Docker image lock (needs network)
	echo hatchling | $(UV) pip compile pyproject.toml - --extra api --extra mcp --extra redis --extra ocr \
		--universal --python-version 3.15 --upgrade --generate-hashes --quiet \
		--custom-compile-command "make docker-lock" --output-file requirements-docker.txt

docs-reference: ## Regenerate the CLI and MCP reference pages from the code (needs the mcp extra)
	$(PYTHON) scripts/gen_reference.py

docs-build: ## Render the Pages site (landing page, playground, guides) into build/site
	$(PYTHON) scripts/build_site.py build/site

docs-serve: docs-build ## Build and serve the Pages site locally on port 8765
	$(PYTHON) -m http.server 8765 --directory build/site

##@ Utilities
doctor: ## Check Python, cache config, optional extras, and tesseract binary
	$(RTFS) doctor

doctor-json: ## Emit doctor diagnostics as machine-readable JSON
	$(RTFS) doctor --json

cache-clear: ## Clear the local SQLite disk cache (~/.cache/rtfs)
	rm -rf $(CACHE_DIR)
	@echo "Cleared disk cache at $(CACHE_DIR)"

build: ## Build wheel and sdist packages into dist/
	$(UV) build

# The Python SBOM lists what `pip install pyrtfs` resolves in a clean environment, without extras.
# npm names the root component after its folder, so the manifests are staged under the package name.
sbom: ## Write CycloneDX SBOMs for the Python and npm packages to build/sbom/
	mkdir -p build/sbom
	set -euo pipefail; work="$$(mktemp -d)"; out="$(CURDIR)/build/sbom"; \
	$(UV) venv -q "$$work/venv"; \
	$(UV) pip install -q --python "$$work/venv" "$(SBOM_SOURCE)"; \
	$(UV) tool run --from "cyclonedx-bom==$(CYCLONEDX_BOM_VERSION)" cyclonedx-py environment --validate \
		--pyproject pyproject.toml --of JSON \
		-o "$$out/pyrtfs-$$($(UV) version --short).cdx.json" "$$work/venv"; \
	mkdir "$$work/rtfs-parser-wasm"; \
	cp packages/parser-wasm/package.json packages/parser-wasm/package-lock.json "$$work/rtfs-parser-wasm/"; \
	cd "$$work/rtfs-parser-wasm"; \
	npm sbom --package-lock-only --omit dev --sbom-format cyclonedx \
		> "$$out/rtfs-parser-wasm-$$(node -p 'require("./package.json").version').cdx.json"

clean: ## Remove build artifacts, pytest/ruff caches, and bytecode
	rm -rf build/ dist/ *.egg-info src/*.egg-info .pytest_cache/ .ruff_cache/ .mypy_cache/ .coverage htmlcov/
	find . -type d -name "__pycache__" -prune -exec rm -rf {} +
	find . -type f -name "*.py[co]" -delete
