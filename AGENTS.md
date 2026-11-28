# AGENTS.md

## What this repo is

`rtfs` ("Read The F\*\*\*ing Script"): an async Python 3.11+ **CLI + SDK + FastMCP server + optional FastAPI HTTP API** for finding and parsing movie/TV screenplays (PDF, Final Draft `.fdx`, Fountain, HTML, plain-text transcripts) into a canonical Pydantic v2 `ScriptDocument` AST. Single package `pyrtfs`, source layout `src/rtfs`, no monorepo. CLI entry point `rtfs = rtfs.cli.main:app`. AGPL-3.0-or-later.

## Setup

Tooling runs from the repo-local virtualenv `.venv/bin/...`. There is **no lockfile**; install editable:

```bash
uv venv --python 3.11
uv pip install -e ".[dev]" --python .venv/bin/python   # or: make install
make install-all                                       # also installs mcp/api/redis/ocr/semantic/tui extras
```

Optional extras (`pyproject.toml`): `mcp`, `api`, `redis`, `ocr`, `semantic`, `tui`, `all`. MCP server needs `pyrtfs[mcp]`, HTTP API `pyrtfs[api]`, Redis cache `pyrtfs[redis]`, scanned-PDF OCR `pyrtfs[ocr]`. OCR additionally needs a **system `tesseract` binary** (not installed here); OCR unit tests mock it, no live tesseract needed to run tests.

## Commands

```bash
make check                 # lint -> typecheck -> test (exact order; CI runs the same three)
.venv/bin/ruff check .     # lint (rules E,F,I,UP,B; line-length 100; target py311)
.venv/bin/mypy src/rtfs    # typecheck (only src/rtfs)
.venv/bin/pytest -v        # full test suite; `make test`
```

- Single test: `.venv/bin/pytest tests/test_fountain.py::test_name` ; single file `.venv/bin/pytest tests/test_fountain.py -v`. Stop on first failure `make test-fast` (`pytest -x -q`). Coverage `make cov`.
- Format: `make format` = `ruff check --fix .` + `ruff format .`. CI gates on `ruff check`, **not** `ruff format`; `make check`/CI do not run format-check, and the tree is not currently `ruff format`-clean. `make format-check` exists.
- `make pyodide-test`: `tests/test_pyodide_safe.py` verifies pure-Python parsers/exporters import & run with optional deps blocked.
- `make bench`: `scripts/benchmark.py`. `make bruno-test`: Bruno HTTP collection in `bruno/`, needs `rtfs serve` + `npx @usebruno/cli`. `make docker-up/down`: `docker compose` API + Redis. `make docs-serve`: static `docs/` on :8765. `make build`: `uv build`. `make clean`.
- Running locally (not part of checks): `make mcp-stdio`, `make mcp-sse`, `make serve`, `make doctor`, `make cache-clear`. `rtfs doctor` checks Python, cache, extras, `tesseract`.

## CI / releases

- `.github/workflows/ci.yml`: matrix Python **3.11/3.12/3.13**, `uv` install `-e ".[dev]"`, then `ruff check .`, `mypy src/rtfs`, `pytest -v --cov=rtfs --cov-report=xml` + Codecov. Local venv here is Python 3.14; support floor is 3.11. Note mypy pins `python_version = 3.11`.
- Releases are automated with **release-please** (`.github/workflows/release-please.yml`, `release-please-config.json`, `.release-please-manifest.json`, package `pyrtfs`). **Do not hand-edit `CHANGELOG.md`, bump `version`, or edit release tags**; use Conventional Commits. `server.json` (MCP registry manifest) is **not** release-please-managed and its `version` currently lags `pyproject.toml`. release-please extra-files: `pyproject.toml`, `src/rtfs/__init__.py`, `docs/index.html`.
- `.editorconfig` (LF, final newline, trim trailing ws; 4-space Python, 2-space other; 100 col; tabs in Makefile); `.gitattributes` LF + `*.pdf binary`; `.markdownlint.json` for docs; `.gitignore` excludes `.venv`, `.env*`, caches, `.idea`, `.vscode`, `.DS_Store`, `brag-output/`. See `CONTRIBUTING.md`, `.github/PULL_REQUEST_TEMPLATE/`, `.github/CODEOWNERS` (`@AtaCanYmc`).

## Commit & PR conventions (CONTRIBUTING.md)

Conventional Commits `<type>(<scope>): summary`, types `feat|fix|refactor|test|docs|ci|chore`. Branch prefixes `feat/`, `fix/`, `test/`, `docs/`. PR checklist: `ruff check .` clean, `pytest -v` passes, **no live network calls in unit tests**, public models in `core/models.py` keep `ConfigDict(strict=True)`. Adding a provider: see below + docs/plugin-kit.md.

## Layout (`src/rtfs/`)

- `cli/`: Typer app `main.py`, `formatting.py`, `tui.py` (optional Textual). Commands `search/get/parse/batch/stats/diff/schema/serve/view/doctor/breakdown/mcp` + `cache` sub-app (`cache info`, `cache clear`). `--cache-url`, `--no-cache`; env `RTFS_CACHE_URL`. `rtfs/__init__.py` re-exports via **lazy `__getattr__`** (no eager heavy imports); `py.typed`.
- `core/`: `models.py` (AST), `client.py` `RTFSClient` (high-level async SDK; `parse_local`, `get_document`, `stats`, `batch_export`) + module fn `render_document` (also `rtfs.render_document`), `aggregator.py` `ScriptAggregator`, `http.py` `HttpClient`, `network.py`, `diff.py`, `semantic.py`, `cache/`.
- `parsers/`: `BaseParser`; `pdf_screenplay.py`->`parsers/pdf/`, `fdx.py`, `fountain.py`, `html_screenplay.py`, `transcript.py`. `parsers/base.py` shared scene-heading/transition/noise heuristics, `normalize_character_name`, `cluster_x_positions`.
- `providers/`: `BaseProvider`, built-ins `imsdb`, `scriptslug`, `tvwriting`, `subslikescript`; plugin entry-point group `rtfs.providers`. `SOURCE_PRIORITY_BONUS` in `aggregator.py`.
- `exporters/`: `json`, `jsonl`, `fountain`, `fdx`, `txt`, `stats`, `breakdown`. `mcp/` `MCPService`+`create_mcp_server` (FastMCP, lazily imported `mcp.server.fastmcp`; tools + `rtfs://` resources; `MAX_SCENE_RANGE=10`). `api/` `create_app` (FastAPI lazily imported; `/health`,`/metrics`,`/search`,`/parse`,`/stats`; `RTFS_API_KEYS`/`API_KEYS`, `RTFS_RATE_LIMIT`, `hmac.compare_digest`, sliding-window limiter; `/health`+`/metrics` stay public).
- `scripts/benchmark.py`, `skills/rtfs/SKILL.md` (shipped agent skill), `docs/` (Pages site + `llms.txt`, `plugin-kit.md`, etc.), `bruno/`, `server.json`, `Dockerfile`, `docker-compose.yml`, `assets/`.

## Core invariants (easy to break)

- **AST**: `ScriptDocument`, `Scene`, `Action`, `Dialogue`, `Transition`, `RawScript`, `SearchResult`, `ScriptMetadata` are Pydantic v2 `BaseModel` with `model_config = ConfigDict(strict=True)`. `SceneElement` = `Action|Dialogue|Transition` discriminated on `type`. `scene_number` is **1-indexed**; scene ranges are **1-indexed inclusive** (`parse_scene_range`: `N` or `start-end`, `end>=start`; `filter_scenes` ANDs `character` + `location` + `scene_range`; character match uses `normalize_character_name`, strips any trailing `(...)` + `^`, e.g. `(V.O.)`/`(O.S.)`/`CONT'D`). Raw bytes vs text: `RawScript.content: bytes|str`, `content_type in {html,pdf,text,fdx,fountain}`. Supported local exts `.pdf .fdx .fountain .xml(fdx) .html .htm .txt`; `.txt`=>`format="transcript"`. `parse_file` is **offline** (no provider lookup). Export formats `json,jsonl,fountain,txt,fdx`; `render_document`. `ScriptAggregator.get` tries top-5 candidates and, if none, retries with `allow_transcript=True`.
- **PDF parsing** (`PdfScreenplayParser`, PyMuPDF): reads `page.get_text("dict")` spans; header `y0<50`, footer `y1>740`, `cluster_tolerance=8.0`, `header_cutoff=50.0`, `max_pages=500`; strips page numbers / `CONTINUED` / `(MORE)` / revision stamps; dual-column simultaneous dialogue (`Dialogue.dual`, Fountain `^`, FDX `<DualDialogue>`); image-only pages raise `ScannedPdfError` unless `ocr_hook` or `ocr=True`/`--ocr`. PDF parsing is synchronous.
- **FDX**: `FdxParser` uses **DTD/entity-disabled `expat`** + XML 1.0 control-char sanitizer; `export_fdx` emits `<FinalDraft DocumentType="Script" Version="5">`. `.xml` is treated as FDX.
- **Cache**: `CacheBackend` is a `@runtime_checkable` `typing.Protocol` operating on **`bytes`**, with **six** async methods `get/set/delete/clear/info/close`. (CONTRIBUTING/README say "four"; code wins.) `make_cache_key`=`ns:sha256`. JSON + base64 at provider boundary, never pickle. `create_cache(url)` reads `RTFS_CACHE_URL`, default `disk://~/.cache/rtfs`; schemes `disk://`, `redis://`/`rediss://`, `memory://`, `none://`. `DiskCacheBackend` SQLite via `diskcache` + `asyncio.to_thread`; `MemoryCacheBackend` monotonic TTL; `NullCacheBackend`. **`--no-cache`** => `none://`. Provider cache keys `search:<name>` / `raw:<name>`. A custom backend instance can be injected; `RTFSClient`/`ScriptAggregator` accept `CacheBackend | str | None`. CLI `rtfs cache info` / `rtfs cache clear`.
- **HTTP**: all provider network goes through `HttpClient` (`request/get_text/get_bytes`), which validates every URL + redirect, **SSRF-blocks** non-http(s), private/loopback/link-local/reserved IPs, `localhost`, `.local/.internal/.localhost`, cloud metadata, **pins DNS** (`PinnedAsyncNetworkBackend`, TOCTOU-safe), `trust_env=False`, per-host `min_interval=0.25`, `max_retries=3` exp backoff on 429/500/502/503/504, `max_redirects=5`, `max_response_bytes=50MB`, UA spoof. `Host allowlist` per provider (`allowed_hosts`, `host_matches` subdomain match). `asyncio.gather(..., return_exceptions=True)`. Clients/caches are async context managers; `ScriptAggregator.close()`.
- **Providers**: subclass `BaseProvider`, implement `async search(query)->list[SearchResult]` and `async fetch_raw(result)->RawScript`, route network via `self.http`, reuse `_get_cached_*`/`_set_cached_*`, resolve links with `resolve_allowed_url`, score with `compute_title_similarity`. Register in `ScriptAggregator.providers`, add `SOURCE_PRIORITY_BONUS`, **or** publish `[project.entry-points."rtfs.providers"]` (loaded via `importlib.metadata.entry_points`, must return a `BaseProvider`). `allow_transcript=False` excludes `subslikescript`. `provider.name` strings `imsdb|scriptslug|tvwriting|subslikescript`.
- **No `.env` loading**; only env vars read are `RTFS_CACHE_URL`, `RTFS_API_KEYS`, `API_KEYS`, `RTFS_RATE_LIMIT`.
- **Optional extras are lazy**: `mcp`, `fastapi`, `pytesseract`/`PIL`, `fastembed`, `textual`, `redis` are imported inside functions / guarded; raise helpful `ImportError`. `httpx`/`pymupdf`/`diskcache` are core deps but only needed by the network/PDF/cache layers. Keep pure-Python modules (`core.models`, `core.diff`, `parsers.fountain`, `parsers.fdx`, `parsers.transcript`, `exporters.*`, `rtfs/__init__`) importable without them; `tests/test_pyodide_safe.py` blocks optional + core-heavy deps and asserts this.
- **Mypy**: `warn_return_any`, `warn_unused_configs`, `ignore_missing_imports`; **4 excluded modules**: `exporters/fdx_exp.py`, `core/cache/base.py`, `parsers/pdf/extract.py`, `core/http.py`. `tests` are not typechecked. Ruff does not require `from __future__ import annotations` but the codebase uses it.

## Testing

- `pytest`, `asyncio_mode = "auto"` (no `@pytest.mark.asyncio` needed), `asyncio_default_fixture_loop_scope = "function"`, `testpaths=["tests"]`. No root `tests/conftest.py`. `tests/e2e/conftest.py` fixtures (tier1/tier2): `cli_runner`, `sample_metadata`, `make_pdf_bytes`, `make_dual_column_pdf_bytes`, `make_fdx_xml`, `make_fake_provider`, `make_mock_http_client`, `fake_redis_client_factory`, `patch_cli_aggregator`, `patch_offline_network`, `make_addrinfo_resolver`. `tests/fixtures/sample_imsdb.html`.
- **Offline**: no live network in unit tests; fake providers + mocked `httpx`/anyio + fake redis. `tests/test_ocr.py` mocks `pytesseract`/`PIL`. `tests/test_security.py`/`test_api_security.py` assert SSRF/allowlist/auth. `tests/test_pyodide_safe.py` spawns a subprocess. `tests/test_character_norm.py`, `tests/test_turkish_and_breakdown.py` (Turkish `İÇ.`/`DIŞ.` headings). Don't leave the repo's `tests/`, fixtures, snapshots, `.coverage`, or caches modified.
