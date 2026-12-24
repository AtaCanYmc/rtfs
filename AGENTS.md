# AGENTS.md

## What this repo is

`rtfs` ("Read The F\*\*\*ing Script"): an async Python 3.11+ **CLI + SDK + FastMCP server + optional FastAPI HTTP API** for finding and parsing movie/TV screenplays (PDF, Final Draft `.fdx`, Fountain, HTML, plain-text transcripts) into strict Pydantic v2 models. The stable v1 contract is `ScriptDocument`. Native v2 parsing returns a `ParseResult` containing a `ScriptDocumentV2` and diagnostics. Distribution `pyrtfs`, import package `rtfs`, source `src/rtfs`; CLI entry point `rtfs = rtfs.cli.main:app`. AGPL-3.0-or-later.

Two shipped artifacts, versioned together by release-please:

- Python package (repo root, `src/rtfs`).
- npm package `rtfs-parser-wasm` in `packages/parser-wasm` (browser/WASM wrapper, see below).

## Setup

Python tooling runs from the repo-local virtualenv `.venv/bin/...`. There is **no Python lockfile** for development (`requirements-docker.txt` locks the Docker image only); install editable:

```bash
uv venv --python 3.11
uv pip install -e ".[dev]" --python .venv/bin/python   # or: make install
make install-all                                       # also installs mcp/api/redis/ocr/semantic/tui extras
```

Optional extras (`pyproject.toml`): `mcp`, `api`, `redis`, `ocr`, `semantic`, `tui`, `all`. MCP server needs `pyrtfs[mcp]`, HTTP API `pyrtfs[api]`, Redis cache `pyrtfs[redis]`, scanned-PDF OCR `pyrtfs[ocr]`. OCR additionally needs a **system `tesseract` binary**; OCR unit tests mock it, no live tesseract needed to run tests.

WASM package uses npm (lockfile committed):

```bash
cd packages/parser-wasm && npm ci && npm run build   # tsc -> dist/ (dist/ is gitignored)
npx playwright install chromium                           # required once for the smoke test
```

## Commands

```bash
make check                 # lint -> format-check -> typecheck -> test (exact order; CI runs the same)
.venv/bin/ruff check .     # lint (rules E,F,I,UP,B; line-length 100; target py311)
.venv/bin/ruff format --check .   # formatting check
.venv/bin/mypy src/rtfs    # typecheck (only src/rtfs; no per-module excludes)
.venv/bin/pytest -v        # full suite (make test)
```

- Single test: `.venv/bin/pytest tests/unit/test_fountain.py -k dual`. Single file `.venv/bin/pytest tests/unit/test_fountain.py -v`. Stop on first failure `make test-fast` (`pytest -x -q`). Coverage `make cov`.
- Tests are split: `tests/unit/` (fast, offline) and `tests/e2e/` (`make test-unit` / `make test-e2e`). Shared CLI/e2e fixtures live only in `tests/e2e/conftest.py`.
- `tests/fuzz/` fuzzes every parser (v1 and v2) and the exporters with Hypothesis. `pytest` runs a short repeatable profile; `make fuzz` and the nightly `.github/workflows/fuzz.yml` run the deep random one (`HYPOTHESIS_PROFILE=nightly`). Contract: a parser returns a valid document or raises `ValueError` (`ParseError`, `ScannedPdfError`), never a pydantic `ValidationError`. The nightly workflow also runs `tests/fuzz/atheris_fuzz.py`, which drives the same tests with coverage-guided Atheris (Linux x86_64 only). Add a minimal case for each bug found to `tests/unit/test_fuzz_regressions.py`.
- Format: `make format` = `ruff check --fix .` + `ruff format .`. `make format-check` is part of `make check` and CI.
- `make pyodide-test` (`tests/unit/test_pyodide_safe.py`): spawns a subprocess that blocks optional + core-heavy imports and asserts pure-Python parsers/exporters still import & run.
- `tests/unit/test_documented_counts.py` derives MCP tool, resource and prompt counts, top-level CLI entries (commands plus command groups) and skill counts from the code, and fails on any mismatching number in tracked `.md`, `.txt` or `.html` docs. Update those docs when adding a tool or command. Never write a test count in docs.
- `make skills-test` (`tests/unit/test_skills_parity.py`): agent-skill frontmatter + MCP-prompt/fixture parity. `make wheel-test` (`tests/unit/test_wheel_contents.py`): built wheel contains `py.typed`, MCP templates, and the identity SDK and CLI modules.
- `make wasm-build` / `make wasm-smoke`: build TS and run the Playwright WASM smoke test (see WASM section).
- `make wasm-live`: build the TS package, build a `pyrtfs` wheel from this checkout, and run `tests/pyodide.mjs` in real Pyodide (needs network). This is the only check that proves actual Fountain/FDX parsing in WASM.
- `make bench` measures parser and cache latency via `scripts/benchmark.py`. `make bench-quality` runs the offline corpus in v1, v2, and native-only v2 modes against `benchmarks/baselines/corpus-v4/` with `--max-drop 0.02`. See [benchmark methodology](docs/benchmarks.md). `make docker-up/down`: `docker compose` API + Redis. `make docs-serve`: build the Pages site and serve it on :8765. `make build`: `uv build`. `make clean`.
- `make docs-reference` regenerates `docs/reference/cli.md` and `docs/reference/mcp.md` from the Typer tree and the live MCP server. Run it after changing a command, option, tool, resource, or prompt; `tests/unit/test_reference_docs.py` fails when a page is stale. Never edit those pages by hand.
- `tests/unit/test_documented_examples.py` checks every `rtfs` command and `rtfs` import in tracked Markdown against the code, and runs the offline Python examples of the README, the quick start, and the parser and exporter guides. A `text` block after a Python block is its expected output.
- `make docs-build` renders the Pages site into `build/site` with `scripts/build_site.py`: it copies `docs/` and turns each Markdown guide into a themed page, plus the search index and sitemap. `pages.yml` deploys that output, not `docs/` itself. A new file in `docs/**/*.md` must be added to `NAV` in that script. `tests/unit/test_build_site.py` checks every internal link and anchor on the built site.
- `make identity-quality` runs the offline evaluation split and compares it with `benchmarks/identity/baselines/evaluation-v1.json`. It writes `evaluation.json`, `evaluation.md`, and `comparison.json` under `build/identity/` by default. Override the directory with `IDENTITY_REPORT_DIR`.
- `make bruno-test` uses `npx @usebruno/cli` against a running local `rtfs serve`. It runs seven requests, including `/v2/parse` and `/v2/convert`, then the seven chained `bruno/revision/` requests (parse, identity init and advance, diff, compile, apply). The v2 and revision requests use inline Fountain and can run on their own without providers. The separate `bruno/auth/` suite requires two test keys, `RTFS_RATE_LIMIT=1`, and `RTFS_METRICS_PUBLIC=false`. It checks missing credentials, a shared quota across `X-API-Key` and Bearer, and a separate quota for the second key. See the [Bruno commands in the API guide](docs/guides/api.md#bruno-api-collection).
- Running locally (not part of checks): `make mcp-stdio`, `make mcp-sse`, `make mcp-http`, `make serve`, `make doctor`, `make cache-clear`. `rtfs doctor` checks Python, cache, extras, `tesseract`.

## CI / releases

- `.github/workflows/ci.yml`: matrix Python **3.11/3.12/3.13**, `uv` install `-e ".[dev]"`, then `ruff check .`, **`ruff format --check .`**, `mypy src/rtfs`, `pytest -v --cov=rtfs --cov-report=xml` + Codecov. The coverage run fails below `fail_under = 85` (`[tool.coverage.report]` in `pyproject.toml`); raise the floor as coverage grows, never lower it to land a change. Runs on Linux, macOS, and Windows. Python 3.12 runs only on Linux. The separate integration job installs `.[dev,api,mcp]` and tests API, MCP, and wheel behavior. The separate benchmark job runs all three corpus v4 quality gates with two repeats. The Linux `identity-quality` job runs `make identity-quality` and uploads the reports as `identity-benchmark-reports`. The `docs` job runs `scripts/check_docs.py` (offline relative link and anchor check of tracked Markdown) and `markdownlint-cli2` (files from `.markdownlint-cli2.yaml`, rules from `.markdownlint.json`); `make docs-check` runs both locally and needs `npx`.
- `.github/workflows/npm-wasm.yml` is **path-filtered** to `packages/parser-wasm/**`, `core/models.py`, parser and exporter sources, and the workflow file on pushes and pull requests. It builds with Node 22, installs Chromium, runs the smoke test **and the live Pyodide test against a wheel built from the checkout**, and publishes to npm via OIDC trusted publisher on a GitHub `release` or `workflow_dispatch`. The publish job uses **Node 24** because Node 24 bundles npm 11 (`>= 11.5.1`), which is required for OIDC trusted publishing without an unpinned `npm install -g`.
- Releases are automated with **release-please** (`.github/workflows/release-please.yml`, `release-please-config.json`, `.release-please-manifest.json`, package `pyrtfs`). **Do not hand-edit `CHANGELOG.md`, bump `version`, or edit release tags**; use Conventional Commits. release-please extra-files: `pyproject.toml`, `src/rtfs/__init__.py`, `docs/index.html`, `docs/playground-worker.js`, `server.json` (`$.version` and `$.packages[0].version`), and `packages/parser-wasm/package.json`.
- Workflow rules, enforced by `tests/unit/test_workflow_security.py`: pin every action by full commit SHA with a `# vX.Y.Z` comment (Dependabot updates both), set top-level `permissions` to `contents: read` only, and grant anything more per job. `mcp-publisher` in `release-please.yml` is pinned by version and checksum; bump both by hand. `.github/workflows/scorecard.yml` runs OpenSSF Scorecard on `main` and weekly; its job may only use allowlisted actions because it publishes results. CodeQL runs through GitHub default setup, not a workflow file.
- SBOMs: `make sbom` writes CycloneDX files for the Python and npm packages to `build/sbom/` (needs network, `uv` and `npm`); the CI `sbom` job runs it on every PR. On a release, `release-please.yml` attaches them to the GitHub release and dispatches `docker.yml` on the tag, which publishes the versioned image and attaches its SBOM. The image installs from `requirements-docker.txt` with `--require-hashes`; Dependabot does not touch that lock, so run `make docker-lock` to upgrade it: after changing a runtime dependency or the build backend, and when a dependency has a security fix. The CI `docker` job builds the image on every PR and runs `pip check`. `docker.yml` signs every image it pushes with `actions/attest`. Bump `CYCLONEDX_BOM_VERSION` in the `Makefile` by hand.
- `.pre-commit-config.yaml` runs trailing-whitespace/EOF/yaml/json/toml/large-file checks, `ruff` (`--fix`), `ruff-format`, and local `mypy src/rtfs`.
- `.editorconfig` (LF, final newline, trim trailing ws; 4-space Python, 2-space other; 100 col; tabs in Makefile); `.gitattributes` LF + `*.pdf binary`; `.markdownlint.json` for docs. `.gitignore` excludes `.venv`, `.env*`, caches, `.idea`, `.vscode`, `.DS_Store`, `brag-output/`, and `packages/*/dist/`. See `CONTRIBUTING.md`, `.github/PULL_REQUEST_TEMPLATE/`, `.github/CODEOWNERS` (`@AtaCanYmc`).
- `.github/copilot-instructions.md` is now a short pointer to this file; it holds no independent rules.

## Commit & PR conventions (CONTRIBUTING.md)

Conventional Commits `<type>(<scope>): summary`, types `feat|fix|refactor|test|docs|ci|chore`. Branch prefixes `feat/`, `fix/`, `test/`, `docs/`. PR checklist: `ruff check .` clean, `pytest -v` passes, **no live network calls in unit tests**, public models in `core/models.py` keep `ConfigDict(strict=True)`. Adding a provider: see below + docs/guides/plugin-kit.md.

## Layout (`src/rtfs/` and root)

- `cli/`: Typer app `main.py`, `formatting.py`, `tui.py` (optional Textual). Commands `search/get/parse/batch/stats/diff/schema/serve/view/doctor/breakdown/export/convert/patch/mcp/lint` and the `benchmark`, `identity`, `revise`, and `cache` sub-apps (`cache info`, `cache clear`). `rtfs export <script> --pdf out.pdf` is the CLI command for rendering PDFs; `rtfs/__init__.py` re-exports via **lazy `__getattr__`** (no eager heavy imports); `py.typed`.
- `core/`: `models.py` (v1 AST), `models_v2.py` (v2 AST and compatibility projections), `client.py` `RTFSClient` (high-level async SDK; `parse_local`, `get_document`, `stats`, `batch_export`) + module fn `render_document` (also `rtfs.render_document`) and `VALID_EXPORT_FORMATS`; `aggregator.py` `ScriptAggregator`, `http.py` `HttpClient`, `network.py`, `diff.py`, `semantic.py`, `cache/`.
- `parsers/`: `BaseParser`; `pdf_screenplay.py`->`parsers/pdf/`, `fdx.py`, `fountain.py`, `html_screenplay.py`, `transcript.py`. `parsers/base.py` shared scene-heading/transition/noise heuristics, `normalize_character_name`, `cluster_x_positions`.
- `providers/`: `BaseProvider`, built-ins `imsdb`, `scriptslug`, `tvwriting`, `subslikescript`; plugin entry-point group `rtfs.providers`. `SOURCE_PRIORITY_BONUS` in `aggregator.py`.
- `exporters/`: `json`, `jsonl`, `fountain`, `fdx`, `txt`, `stats`, `breakdown`, plus `pdf_exp.export_pdf` (PyMuPDF, used by `rtfs export --pdf`) and `parquet_exp.export_parquet` (library-only, lazy `pyarrow` import). `render_document` only handles `json,jsonl,fountain,txt,fdx`.
- `mcp/` `MCPService`+`create_mcp_server` (FastMCP, lazily imported `mcp.server.fastmcp`; tools + `rtfs://` resources; `MAX_SCENE_RANGE=10`; `--read-only` or a non-loopback bind host omits filesystem-capable tools. `--allowed-root` or `RTFS_MCP_ALLOWED_ROOTS` restricts resolved local paths). `api/` `create_app` (FastAPI lazily imported; `/health`, `/metrics`, `/search`, `/parse`, `/stats`, `/v2/parse`, `/v2/convert`, `/v2/diff`, `/v2/identity/init`, `/v2/identity/advance`, `/v2/patch`, `/v2/patch/apply`; `RTFS_API_KEYS`/`API_KEYS`, `RTFS_RATE_LIMIT`, `hmac.compare_digest`, sliding-window limiter per validated API key or per client IP when auth is disabled; `/health` stays public. `/metrics` is public by default and configurable via `RTFS_METRICS_PUBLIC`).
- Root: `scripts/benchmark.py`, `skills/*/SKILL.md` (shipped agent skills), `docs/` (Pages site + `llms.txt`, `plugin-kit.md`, WASM playground), `benchmarks/` (offline corpus and baselines, implemented in `src/rtfs/benchmark/`), `bruno/`, `server.json`, `Dockerfile`, `docker-compose.yml`, `assets/`, `packages/parser-wasm/`.

## `packages/parser-wasm` (browser/WASM package)

- `src/index.ts` exports `createRTFSParser(pyodide, options?)`. It provides the v1 parse/export methods plus `parseV2` and `exportV2`. The browser can parse Fountain, FDX, HTML, and transcript text in v2. PDF requires the Python runtime.
- Unless the caller has preinstalled `rtfs` into Pyodide, the wrapper installs `pyrtfs` from PyPI with `micropip` and `deps=False`. It can fall back to unpacking the wheel directly. Use `make wasm-live` to exercise local Python changes before release.
- `tests/smoke.mjs` loads `dist/index.js` in headless Chromium but injects a **fake Pyodide** object; it verifies JS wiring/results shape only, not real parsing. `tests/pyodide.mjs` (`npm run test:pyodide`, `make wasm-live`) runs real Pyodide and asserts Fountain parse, FDX round-trip, and Fountain export; set `RTFS_WHEEL=/path/to/pyrtfs.whl` to test the checkout instead of PyPI.
- `docs/playground-worker.js` pins CDN imports `rtfs-parser-wasm@<version>` and Pyodide `v0.27.2`. Keep the pin in sync with `packages/parser-wasm/package.json`. release-please updates both and dispatches the npm workflow on the release tag after PyPI publication. Pages deploys `docs/` on pushes to `main`, so confirm the pinned npm version is available when checking the deployed playground.
- Package constraints: `"type": "module"`, ESM only, `tsc` emit (`strict`), no bundler, `publishConfig.provenance = true`.

## AST v2 and compatibility

- Preserve the v1 contract in `core/models.py` and `docs/schema.v1.json`. The v2 schema lives in `docs/schema.v2.json`. See the [AST v2 ADR](docs/adr-ast-v2.md) and [parser capability matrix](docs/parser-capability-matrix.md).
- Use `parse_file_v2`, `ScriptAggregator.parse_raw_v2`, or `fetch_and_parse_v2` for native parsing. Built-in v2 parsers cover Fountain, FDX, PDF, HTML, and transcripts. Check `ParseResult.native_v2` before relying on source spans and other native semantics. `RTFSClient.get_parse_result` currently projects a v1 document with `v1_to_v2`.
- Use the explicit `v2_to_v1` projection when downgrading and handle the returned losses. Native exporters in `exporters/v2.py` return an `ExportResult` for JSON, Fountain, FDX, or TXT. Strict export rejects semantic losses. The CLI exposes this path through `rtfs convert --ast-version 2`, the HTTP API through the v2 endpoints, and MCP through `parse_content_v2` and `convert_content_v2`.
- Run `make bench-quality` for parser or exporter changes that may affect corpus quality. Keep WASM-compatible v2 parsers and exporters importable without PDF and network dependencies.

## Semantic identity (Milestone 18E)

- Use the public [`rtfs.identity` SDK](docs/guides/identity-sdk.md) with native `ScriptDocumentV2` inputs. It exposes versioned normalization and fingerprints, scene and element matching, correspondence, `IdentityEngine`, and snapshot load, dump, and validation helpers. Implementation lives in `core/identity/`. The v1 parse and diff contracts stay separate.
- Use `rtfs identity fingerprint`, `match`, `init`, `advance`, and `validate` for local files. Commands write JSON results to stdout and errors to stderr. Ambiguous inheritance requires explicit decisions. A pending advance exits with code `3` and leaves the snapshot output unwritten. Successful snapshot writes are atomic.
- Use `rtfs identity benchmark run --split development` for diagnosis and `make identity-quality` for the CI evaluation gate. The benchmark reads separately labeled ground truth from `benchmarks/identity/corpus/`. Keep development and evaluation separate. See the [identity benchmark guide](docs/identity-benchmark.md) for the metrics and baseline policy.

## Semantic revision (Milestone 19)

- `rtfs.core.revision` holds the semantic diff (19A), patch compiler (19B) and transactional `apply_semantic_patch` (19C). A patch applies only to its exact source revision; anything else raises `PatchApplyError` with structured `conflicts`.
- `core/revision/pipeline.py` is the single surface-neutral entry point (19D) for `rtfs revise diff|compile|apply`, the MCP `diff_v2`/`identity_init_v2`/`identity_advance_v2`/`compile_patch_v2`/`apply_patch_v2` tools, and the `/v2/diff`, `/v2/identity/*` and `/v2/patch` endpoints. Add revision behavior there, not in a surface. Its `error_payload` statuses map to CLI exit codes 2/4/6/7 and HTTP 422/409.
- Documents cross surfaces as AST v2 JSON. A snapshot binds one exact document, so never re-parse source text between identity, compile and apply steps.

## Core invariants

- **AST v1**: `ScriptDocument`, `Scene`, `Action`, `Dialogue`, `Transition`, `RawScript`, `SearchResult`, `ScriptMetadata` are Pydantic v2 `BaseModel` with `model_config = ConfigDict(strict=True)`. `SceneElement` = `Action|Dialogue|Transition` discriminated on `type`. `scene_number` is **1-indexed**; scene ranges are **1-indexed inclusive** (`parse_scene_range`: `N` or `start-end`, `end>=start`; `filter_scenes` ANDs `character` + `location` + `scene_range`; character match uses `normalize_character_name`, strips any trailing `(...)` + `^`, e.g. `(V.O.)`/`(O.S.)`/`CONT'D`). Raw bytes vs text: `RawScript.content: bytes|str`, `content_type in {html,pdf,text,fdx,fountain}`. Supported local exts `.pdf .fdx .fountain .xml(fdx) .html .htm .txt`; `.txt`=>`format="transcript"`. `parse_file` is **offline** (no provider lookup). `ScriptAggregator.get` tries top-5 candidates and, if none, retries with `allow_transcript=True`.
- **PDF parsing** (`PdfScreenplayParser`, PyMuPDF): reads `page.get_text("dict")` spans; header `y0<50`, footer `y1>740`, `cluster_tolerance=8.0`, `header_cutoff=50.0`, `max_pages=500`; strips page numbers / `CONTINUED` / `(MORE)` / revision stamps; dual-column simultaneous dialogue (`Dialogue.dual`, Fountain `^`, FDX `<DualDialogue>`); image-only pages raise `ScannedPdfError` unless `ocr_hook` or `ocr=True`/`--ocr`. PDF parsing is synchronous.
- **FDX**: `FdxParser` uses **DTD/entity-disabled `expat`** + XML 1.0 control-char sanitizer; `export_fdx` emits `<FinalDraft DocumentType="Script" Version="5">`. `.xml` is treated as FDX.
- **Cache**: `CacheBackend` is a `@runtime_checkable` `typing.Protocol` operating on **`bytes`**, with **six** async methods `get/set/delete/clear/info/close`. `make_cache_key`=`ns:sha256`. JSON + base64 at provider boundary, never pickle. `create_cache(url)` reads `RTFS_CACHE_URL`, default `disk://~/.cache/rtfs`; schemes `disk://`, `redis://`/`rediss://`, `memory://`, `none://`. `DiskCacheBackend` SQLite via `diskcache` + `asyncio.to_thread`; `MemoryCacheBackend` monotonic TTL; `NullCacheBackend`. **`--no-cache`** => `none://`. Provider cache keys `search:<name>` / `raw:<name>`. A custom backend instance can be injected; `RTFSClient`/`ScriptAggregator` accept `CacheBackend | str | None`. CLI `rtfs cache info` / `rtfs cache clear`.
- **HTTP**: all provider network goes through `HttpClient` (`request/get_text/get_bytes`), which validates every URL + redirect, **SSRF-blocks** non-http(s), private/loopback/link-local/reserved IPs, `localhost`, `.local/.internal/.localhost`, cloud metadata, **pins DNS** (`PinnedAsyncNetworkBackend`, TOCTOU-safe), `trust_env=False`, per-host `min_interval=0.25`, `max_retries=3` exp backoff on 429/500/502/503/504, `max_redirects=5`, `max_response_bytes=50MB`, UA spoof. `Host allowlist` per provider (`allowed_hosts`, `host_matches` subdomain match). `asyncio.gather(..., return_exceptions=True)`. Clients/caches are async context managers; `ScriptAggregator.close()`.
- **Providers**: subclass `BaseProvider`, implement `async search(query)->list[SearchResult]` and `async fetch_raw(result)->RawScript`, route network via `self.http`, reuse `_get_cached_*`/`_set_cached_*`, resolve links with `resolve_allowed_url`, score with `compute_title_similarity`. Register in `ScriptAggregator.providers`, add `SOURCE_PRIORITY_BONUS`, **or** publish `[project.entry-points."rtfs.providers"]` (loaded via `importlib.metadata.entry_points`, must return a `BaseProvider`). `allow_transcript=False` excludes `subslikescript`. `provider.name` strings `imsdb|scriptslug|tvwriting|subslikescript`.
- **Runtime configuration** uses process environment variables. RTFS does not load `.env` files. Cache configuration uses `RTFS_CACHE_URL`. API configuration uses `RTFS_API_KEYS` (with `API_KEYS` as fallback), `RTFS_RATE_LIMIT`, and `RTFS_METRICS_PUBLIC`. The MCP `sse` and `streamable-http` transports require the same keys (`mcp/auth.py`; the key rules live in `core/api_keys.py`), and `stdio` ignores them. MCP reads `RTFS_MCP_ALLOWED_ROOTS` when roots are not supplied explicitly.
- **Optional extras are lazy**: `mcp`, `fastapi`, `pytesseract`/`PIL`, `fastembed`, `textual`, `redis`, and `pyarrow` are imported inside functions / guarded; raise helpful `ImportError`. `httpx`/`pymupdf`/`diskcache` are core deps but only needed by the network/PDF/cache layers. Keep pure-Python modules (`core.models`, `core.diff`, `parsers.fountain`, `parsers.fdx`, `parsers.transcript`, `exporters.*`, `rtfs/__init__`) importable without them; `tests/unit/test_pyodide_safe.py` enforces this.
- **Mypy**: `warn_return_any`, `warn_unused_configs`, `ignore_missing_imports`; no module exclusions. Only `src/rtfs` is checked; tests are not typechecked. Ruff does not require `from __future__ import annotations` but the codebase uses it.

## Testing

- `pytest`, `asyncio_mode = "auto"` (no `@pytest.mark.asyncio` needed), `asyncio_default_fixture_loop_scope = "function"`, `testpaths=["tests"]`. No root `tests/conftest.py`. `tests/e2e/conftest.py` fixtures (tier1/tier2): `cli_runner`, `sample_metadata`, `make_pdf_bytes`, `make_dual_column_pdf_bytes`, `make_fdx_xml`, `make_fake_provider`, `make_mock_http_client`, `fake_redis_client_factory`, `patch_cli_aggregator`, `patch_offline_network`, `make_addrinfo_resolver`. Fixtures under `tests/fixtures/` (e.g. `sample_imsdb.html`, `skills_eval.json`).
- **Offline**: no live network in unit tests; fake providers + mocked `httpx`/anyio + fake redis. `tests/unit/test_ocr.py` mocks `pytesseract`/`PIL`. `tests/unit/test_security.py`/`test_api_security.py` assert SSRF/allowlist/auth. `tests/unit/test_character_norm.py`, `test_turkish_and_breakdown.py` (Turkish `İÇ.`/`DIŞ.` headings). Keep generated coverage and cache files out of diffs. Update fixtures or expected outputs only when the intended behavior changes.
