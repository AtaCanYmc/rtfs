# AGENTS.md

## What this repo is

`rtfs` ("Read The F\*\*\*ing Script"): an async Python 3.11+ **CLI + SDK + FastMCP server + optional FastAPI HTTP API** for finding and parsing movie/TV screenplays (PDF, Final Draft `.fdx`, Fountain, HTML, plain-text transcripts) into a canonical Pydantic v2 `ScriptDocument` AST. Distribution `pyrtfs`, import package `rtfs`, source `src/rtfs`; CLI entry point `rtfs = rtfs.cli.main:app`. AGPL-3.0-or-later.

Two shipped artifacts, versioned together by release-please:
- Python package (repo root, `src/rtfs`).
- npm package `rtfs-parser-wasm` in `packages/parser-wasm` (browser/WASM wrapper, see below).

## Setup

Python tooling runs from the repo-local virtualenv `.venv/bin/...`. There is **no Python lockfile**; install editable:

```bash
uv venv --python 3.11
uv pip install -e ".[dev]" --python .venv/bin/python   # or: make install
make install-all                                       # also installs mcp/api/redis/ocr/semantic/tui extras
```

Optional extras (`pyproject.toml`): `mcp`, `api`, `redis`, `ocr`, `semantic`, `tui`, `all`. MCP server needs `pyrtfs[mcp]`, HTTP API `pyrtfs[api]`, Redis cache `pyrtfs[redis]`, scanned-PDF OCR `pyrtfs[ocr]`. OCR additionally needs a **system `tesseract` binary** (not installed here); OCR unit tests mock it, no live tesseract needed to run tests.

WASM package uses npm (lockfile committed):

```bash
cd packages/parser-wasm && npm install && npm run build   # tsc -> dist/ (dist/ is gitignored)
npx playwright install chromium                           # required once for the smoke test
```

## Commands

```bash
make check                 # lint -> format-check -> typecheck -> test (exact order; CI runs the same)
.venv/bin/ruff check .     # lint (rules E,F,I,UP,B; line-length 100; target py311)
.venv/bin/ruff format --check .   # formatting IS a CI gate; tree is currently clean
.venv/bin/mypy src/rtfs    # typecheck (only src/rtfs; no per-module excludes)
.venv/bin/pytest -v        # full suite (~354 tests); `make test`
```

- Single test: `.venv/bin/pytest tests/unit/test_fountain.py::test_name` ; single file `.venv/bin/pytest tests/unit/test_fountain.py -v`. Stop on first failure `make test-fast` (`pytest -x -q`). Coverage `make cov`.
- Tests are split: `tests/unit/` (fast, offline) and `tests/e2e/` (`make test-unit` / `make test-e2e`). Shared CLI/e2e fixtures live only in `tests/e2e/conftest.py`.
- Format: `make format` = `ruff check --fix .` + `ruff format .`. `make format-check` is part of `make check` and CI.
- `make pyodide-test` (`tests/unit/test_pyodide_safe.py`): spawns a subprocess that blocks optional + core-heavy imports and asserts pure-Python parsers/exporters still import & run.
- `make skills-test` (`tests/unit/test_skills_parity.py`): agent-skill frontmatter + MCP-prompt/fixture parity. `make wheel-test` (`tests/unit/test_wheel_contents.py`): built wheel contains `py.typed` and MCP templates.
- `make wasm-build` / `make wasm-smoke`: build TS and run the Playwright WASM smoke test (see WASM section).
- `make wasm-live`: build the TS package, build a `pyrtfs` wheel from this checkout, and run `tests/pyodide.mjs` in real Pyodide (needs network). This is the only check that proves actual Fountain/FDX parsing in WASM.
- `make bench`: `scripts/benchmark.py`. `make bruno-test`: Bruno HTTP collection in `bruno/`, needs `rtfs serve` + `npx @usebruno/cli`. `make docker-up/down`: `docker compose` API + Redis. `make docs-serve`: static `docs/` on :8765. `make build`: `uv build`. `make clean`.
- Running locally (not part of checks): `make mcp-stdio`, `make mcp-sse`, `make serve`, `make doctor`, `make cache-clear`. `rtfs doctor` checks Python, cache, extras, `tesseract`.

## CI / releases

- `.github/workflows/ci.yml`: matrix Python **3.11/3.12/3.13**, `uv` install `-e ".[dev]"`, then `ruff check .`, **`ruff format --check .`**, `mypy src/rtfs`, `pytest -v --cov=rtfs --cov-report=xml` + Codecov. Local venv here is Python 3.14; support floor is 3.11. Mypy pins `python_version = 3.11`.
- `.github/workflows/npm-wasm.yml` is **path-filtered** to `packages/parser-wasm/**` + parser/exporter sources (and the workflow file). It builds with Node 22, installs Chromium, runs the smoke test **and the live Pyodide test against a wheel built from the checkout**, and publishes to npm via OIDC trusted publisher on a GitHub `release` or `workflow_dispatch`. The publish job **upgrades npm to `^11.5.1`** because Node 22 bundles npm 10.x, which cannot do OIDC trusted publishing and fails with a misleading `404 Not Found - PUT`.
- Releases are automated with **release-please** (`.github/workflows/release-please.yml`, `release-please-config.json`, `.release-please-manifest.json`, package `pyrtfs`). **Do not hand-edit `CHANGELOG.md`, bump `version`, or edit release tags**; use Conventional Commits. release-please extra-files: `pyproject.toml`, `src/rtfs/__init__.py`, `docs/index.html`, `server.json` (`$.version` and `$.packages[0].version`), and `packages/parser-wasm/package.json`.
- `.pre-commit-config.yaml` runs trailing-whitespace/EOF/yaml/json/toml/large-file checks, `ruff` (`--fix`), `ruff-format`, and local `mypy src/rtfs`.
- `.editorconfig` (LF, final newline, trim trailing ws; 4-space Python, 2-space other; 100 col; tabs in Makefile); `.gitattributes` LF + `*.pdf binary`; `.markdownlint.json` for docs. `.gitignore` excludes `.venv`, `.env*`, caches, `.idea`, `.vscode`, `.DS_Store`, `brag-output/`, and `packages/*/dist/`. See `CONTRIBUTING.md`, `.github/PULL_REQUEST_TEMPLATE/`, `.github/CODEOWNERS` (`@AtaCanYmc`).
- `.github/copilot-instructions.md` is now a short pointer to this file; it holds no independent rules.

## Commit & PR conventions (CONTRIBUTING.md)

Conventional Commits `<type>(<scope>): summary`, types `feat|fix|refactor|test|docs|ci|chore`. Branch prefixes `feat/`, `fix/`, `test/`, `docs/`. PR checklist: `ruff check .` clean, `pytest -v` passes, **no live network calls in unit tests**, public models in `core/models.py` keep `ConfigDict(strict=True)`. Adding a provider: see below + docs/plugin-kit.md.

## Layout (`src/rtfs/` and root)

- `cli/`: Typer app `main.py`, `formatting.py`, `tui.py` (optional Textual). Commands `search/get/parse/batch/stats/diff/schema/serve/view/doctor/breakdown/export/patch/mcp` + `cache` sub-app (`cache info`, `cache clear`). `rtfs export <script> --pdf out.pdf` is the only PDF render path; `rtfs/__init__.py` re-exports via **lazy `__getattr__`** (no eager heavy imports); `py.typed`.
- `core/`: `models.py` (AST), `client.py` `RTFSClient` (high-level async SDK; `parse_local`, `get_document`, `stats`, `batch_export`) + module fn `render_document` (also `rtfs.render_document`) and `VALID_EXPORT_FORMATS`; `aggregator.py` `ScriptAggregator`, `http.py` `HttpClient`, `network.py`, `diff.py`, `semantic.py`, `cache/`.
- `parsers/`: `BaseParser`; `pdf_screenplay.py`->`parsers/pdf/`, `fdx.py`, `fountain.py`, `html_screenplay.py`, `transcript.py`. `parsers/base.py` shared scene-heading/transition/noise heuristics, `normalize_character_name`, `cluster_x_positions`.
- `providers/`: `BaseProvider`, built-ins `imsdb`, `scriptslug`, `tvwriting`, `subslikescript`; plugin entry-point group `rtfs.providers`. `SOURCE_PRIORITY_BONUS` in `aggregator.py`.
- `exporters/`: `json`, `jsonl`, `fountain`, `fdx`, `txt`, `stats`, `breakdown`, plus `pdf_exp.export_pdf` (PyMuPDF, used by `rtfs export --pdf`) and `parquet_exp.export_parquet` (library-only, lazy `pyarrow` import). `render_document` only handles `json,jsonl,fountain,txt,fdx`.
- `mcp/` `MCPService`+`create_mcp_server` (FastMCP, lazily imported `mcp.server.fastmcp`; tools + `rtfs://` resources; `MAX_SCENE_RANGE=10`; `read_only=True`/`--read-only` omits the four filesystem-touching tools). `api/` `create_app` (FastAPI lazily imported; `/health`,`/metrics`,`/search`,`/parse`,`/stats`; `RTFS_API_KEYS`/`API_KEYS`, `RTFS_RATE_LIMIT`, `hmac.compare_digest`, sliding-window limiter; `/health`+`/metrics` stay public).
- Root: `scripts/benchmark.py`, `skills/*/SKILL.md` (shipped agent skills), `docs/` (Pages site + `llms.txt`, `plugin-kit.md`, WASM playground), `bruno/`, `server.json`, `Dockerfile`, `docker-compose.yml`, `assets/`, `packages/parser-wasm/`.

## `packages/parser-wasm` (browser/WASM package)

- `src/index.ts` exports `createRTFSParser(pyodide)` → `parseFountain/parseFdx/parseTranscript/exportFountain/exportFdx`.
- It installs **`pyrtfs` from PyPI via micropip with `deps=False`** at runtime and imports `rtfs.*` from that install. **Local `src/rtfs` edits are not exercised by the WASM package** until a new PyPI release is out, and a bad release cannot be overwritten on PyPI — cut a patch release instead.
- `tests/smoke.mjs` loads `dist/index.js` in headless Chromium but injects a **fake Pyodide** object; it verifies JS wiring/results shape only, not real parsing. `tests/pyodide.mjs` (`npm run test:pyodide`, `make wasm-live`) runs real Pyodide and asserts Fountain parse, FDX round-trip, and Fountain export; set `RTFS_WHEEL=/path/to/pyrtfs.whl` to test the checkout instead of PyPI.
- `docs/playground-worker.js` pins CDN imports `rtfs-parser-wasm@<version>` and Pyodide `v0.27.2`. **Publish the npm version before deploying a worker pin that references it** (jsDelivr 404s unpublished versions), and keep the pin in sync with `packages/parser-wasm/package.json`. release-please rewrites this pin automatically; verify npm has the version before merging the release.
- Package constraints: `"type": "module"`, ESM only, `tsc` emit (`strict`), no bundler, `publishConfig.provenance = true`.

## Core invariants (easy to break)

- **AST**: `ScriptDocument`, `Scene`, `Action`, `Dialogue`, `Transition`, `RawScript`, `SearchResult`, `ScriptMetadata` are Pydantic v2 `BaseModel` with `model_config = ConfigDict(strict=True)`. `SceneElement` = `Action|Dialogue|Transition` discriminated on `type`. `scene_number` is **1-indexed**; scene ranges are **1-indexed inclusive** (`parse_scene_range`: `N` or `start-end`, `end>=start`; `filter_scenes` ANDs `character` + `location` + `scene_range`; character match uses `normalize_character_name`, strips any trailing `(...)` + `^`, e.g. `(V.O.)`/`(O.S.)`/`CONT'D`). Raw bytes vs text: `RawScript.content: bytes|str`, `content_type in {html,pdf,text,fdx,fountain}`. Supported local exts `.pdf .fdx .fountain .xml(fdx) .html .htm .txt`; `.txt`=>`format="transcript"`. `parse_file` is **offline** (no provider lookup). `ScriptAggregator.get` tries top-5 candidates and, if none, retries with `allow_transcript=True`.
- **PDF parsing** (`PdfScreenplayParser`, PyMuPDF): reads `page.get_text("dict")` spans; header `y0<50`, footer `y1>740`, `cluster_tolerance=8.0`, `header_cutoff=50.0`, `max_pages=500`; strips page numbers / `CONTINUED` / `(MORE)` / revision stamps; dual-column simultaneous dialogue (`Dialogue.dual`, Fountain `^`, FDX `<DualDialogue>`); image-only pages raise `ScannedPdfError` unless `ocr_hook` or `ocr=True`/`--ocr`. PDF parsing is synchronous.
- **FDX**: `FdxParser` uses **DTD/entity-disabled `expat`** + XML 1.0 control-char sanitizer; `export_fdx` emits `<FinalDraft DocumentType="Script" Version="5">`. `.xml` is treated as FDX.
- **Cache**: `CacheBackend` is a `@runtime_checkable` `typing.Protocol` operating on **`bytes`**, with **six** async methods `get/set/delete/clear/info/close`. (CONTRIBUTING/README say "four"; code wins.) `make_cache_key`=`ns:sha256`. JSON + base64 at provider boundary, never pickle. `create_cache(url)` reads `RTFS_CACHE_URL`, default `disk://~/.cache/rtfs`; schemes `disk://`, `redis://`/`rediss://`, `memory://`, `none://`. `DiskCacheBackend` SQLite via `diskcache` + `asyncio.to_thread`; `MemoryCacheBackend` monotonic TTL; `NullCacheBackend`. **`--no-cache`** => `none://`. Provider cache keys `search:<name>` / `raw:<name>`. A custom backend instance can be injected; `RTFSClient`/`ScriptAggregator` accept `CacheBackend | str | None`. CLI `rtfs cache info` / `rtfs cache clear`.
- **HTTP**: all provider network goes through `HttpClient` (`request/get_text/get_bytes`), which validates every URL + redirect, **SSRF-blocks** non-http(s), private/loopback/link-local/reserved IPs, `localhost`, `.local/.internal/.localhost`, cloud metadata, **pins DNS** (`PinnedAsyncNetworkBackend`, TOCTOU-safe), `trust_env=False`, per-host `min_interval=0.25`, `max_retries=3` exp backoff on 429/500/502/503/504, `max_redirects=5`, `max_response_bytes=50MB`, UA spoof. `Host allowlist` per provider (`allowed_hosts`, `host_matches` subdomain match). `asyncio.gather(..., return_exceptions=True)`. Clients/caches are async context managers; `ScriptAggregator.close()`.
- **Providers**: subclass `BaseProvider`, implement `async search(query)->list[SearchResult]` and `async fetch_raw(result)->RawScript`, route network via `self.http`, reuse `_get_cached_*`/`_set_cached_*`, resolve links with `resolve_allowed_url`, score with `compute_title_similarity`. Register in `ScriptAggregator.providers`, add `SOURCE_PRIORITY_BONUS`, **or** publish `[project.entry-points."rtfs.providers"]` (loaded via `importlib.metadata.entry_points`, must return a `BaseProvider`). `allow_transcript=False` excludes `subslikescript`. `provider.name` strings `imsdb|scriptslug|tvwriting|subslikescript`.
- **No `.env` loading**; only env vars read are `RTFS_CACHE_URL`, `RTFS_API_KEYS`, `API_KEYS`, `RTFS_RATE_LIMIT`.
- **Optional extras are lazy**: `mcp`, `fastapi`, `pytesseract`/`PIL`, `fastembed`, `textual`, `redis`, and `pyarrow` are imported inside functions / guarded; raise helpful `ImportError`. `httpx`/`pymupdf`/`diskcache` are core deps but only needed by the network/PDF/cache layers. Keep pure-Python modules (`core.models`, `core.diff`, `parsers.fountain`, `parsers.fdx`, `parsers.transcript`, `exporters.*`, `rtfs/__init__`) importable without them; `tests/unit/test_pyodide_safe.py` enforces this.
- **Mypy**: `warn_return_any`, `warn_unused_configs`, `ignore_missing_imports`; no module exclusions. Only `src/rtfs` is checked; tests are not typechecked. Ruff does not require `from __future__ import annotations` but the codebase uses it.

## Testing

- `pytest`, `asyncio_mode = "auto"` (no `@pytest.mark.asyncio` needed), `asyncio_default_fixture_loop_scope = "function"`, `testpaths=["tests"]`. No root `tests/conftest.py`. `tests/e2e/conftest.py` fixtures (tier1/tier2): `cli_runner`, `sample_metadata`, `make_pdf_bytes`, `make_dual_column_pdf_bytes`, `make_fdx_xml`, `make_fake_provider`, `make_mock_http_client`, `fake_redis_client_factory`, `patch_cli_aggregator`, `patch_offline_network`, `make_addrinfo_resolver`. Fixtures under `tests/fixtures/` (e.g. `sample_imsdb.html`, `skills_eval.json`).
- **Offline**: no live network in unit tests; fake providers + mocked `httpx`/anyio + fake redis. `tests/unit/test_ocr.py` mocks `pytesseract`/`PIL`. `tests/unit/test_security.py`/`test_api_security.py` assert SSRF/allowlist/auth. `tests/unit/test_character_norm.py`, `test_turkish_and_breakdown.py` (Turkish `İÇ.`/`DIŞ.` headings). Don't leave `tests/`, fixtures, snapshots, `.coverage`, or caches modified.
