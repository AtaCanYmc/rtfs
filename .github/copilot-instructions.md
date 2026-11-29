# Copilot instructions for rtfs

## Project

`rtfs` is an async Python 3.11+ package and CLI for finding movie/TV screenplays, parsing PDF,
FDX, Fountain, HTML, and transcript sources into a canonical Pydantic `ScriptDocument`, and
exporting the result. The distribution name is `pyrtfs`; the import and source package is `rtfs`.
The CLI entry point is `rtfs = rtfs.cli.main:app`.

Use the repo-local environment under `.venv/bin`. There is no lockfile; development dependencies
are installed with `uv pip install -e ".[dev]" --python .venv/bin/python`.

```bash
# First-time setup
uv venv --python 3.11
uv pip install -e ".[dev]" --python .venv/bin/python

# Optional integration setup
make install-all
```

Optional extras are `mcp`, `api`, `redis`, `ocr`, `semantic`, `tui`, and `all`.
Scanned-PDF OCR additionally requires a system `tesseract` binary.

## Commands

```bash
# Full quality gate, in CI order
make check

# Individual quality gates
.venv/bin/ruff check .
.venv/bin/mypy src/rtfs
.venv/bin/pytest -v

# Fast failure run and targeted tests
make test-fast
.venv/bin/pytest tests/test_fountain.py -v
.venv/bin/pytest tests/test_fountain.py::test_name

# Formatting and focused optional checks
make format
make format-check
make pyodide-test
.venv/bin/pytest tests/test_security.py -v
make cov
make bench

# Build and local services
make build
make serve
make mcp-stdio
make mcp-sse
make docker-up
make docker-down
make doctor
```

CI runs Ruff, Mypy, and pytest under Python 3.11, 3.12, and 3.13. Mypy is configured only for
`src/rtfs`; tests are not typechecked. CI does not run Ruff formatting checks.

## Architecture

The normal retrieval pipeline is:

`CLI/SDK/MCP/API` -> `ScriptAggregator` -> `BaseProvider`/`HttpClient` -> `RawScript` ->
format-specific parser -> `ScriptDocument` -> exporters/MCP/API

- `src/rtfs/core/models.py` defines the strict Pydantic AST: `ScriptMetadata`, `SearchResult`,
  `RawScript`, `Scene`, `Action`, `Dialogue`, `Transition`, and `ScriptDocument`.
- `src/rtfs/core/aggregator.py` orchestrates providers, ranking, fallback fetching, parser
  dispatch, local file parsing, and candidate retries. It tries the top five fetch candidates.
- `src/rtfs/core/client.py` is the async SDK/CLI service layer. `RTFSClient` owns provider,
  filtering, cache, and export operations; `render_document()` is the export dispatch.
- `src/rtfs/providers/` implements search/fetch providers. `BaseProvider` supplies SSRF-safe URL
  resolution and cache helpers. Providers must send network traffic through `HttpClient`.
- `src/rtfs/parsers/` converts `RawScript` values into the canonical AST. Shared heading,
  character-cue, transition, noise, and coordinate helpers live in `parsers/base.py`.
- `src/rtfs/exporters/` produces JSON, JSONL, Fountain, plain text, FDX, statistics, and Mermaid
  breakdown output.
- `src/rtfs/mcp/` exposes bounded-context MCP tools and resources; `MAX_SCENE_RANGE` is 10 scenes.
- `src/rtfs/api/` provides the optional FastAPI server and lazy-loads FastAPI/uvicorn.

Keep public package imports lazy. `rtfs/__init__.py` re-exports symbols through `__getattr__` rather
than eagerly importing network, PDF, MCP, API, or cache dependencies.

## Repository invariants

- Public Pydantic models in `core/models.py` must retain `ConfigDict(strict=True)`. `SceneElement`
  is a discriminated union keyed by `type`.
- `Scene.scene_number` is 1-indexed. Scene ranges such as `N` or `start-end` are 1-indexed and
  inclusive. `filter_scenes()` ANDs character, location, and range filters.
- Character matching uses `normalize_character_name()`, including stripping modifiers such as
  `(V.O.)`, `(O.S.)`, and `CONT'D`.
- Local parsing is offline. Supported extensions are `.pdf`, `.fdx`, `.xml`, `.fountain`, `.html`,
  `.htm`, and `.txt`; `.txt` maps to transcript format.
- PDF parsing uses PyMuPDF coordinate spans and 8-point margin clustering. Preserve the page
  header/footer bounds, noise filtering, 500-page bound, dual-column dialogue handling, and
  `ScannedPdfError` behavior.
- FDX parsing is entity-safe: preserve DTD/entity-disabled expat parsing and XML 1.0 control
  character sanitization.
- Cache backends implement all six async protocol methods: `get`, `set`, `delete`, `clear`, `info`,
  and `close`, and operate on `bytes`. Provider cache keys are `search:<provider>` and
  `raw:<provider>`; cache serialization uses JSON plus base64 for byte content, never pickle.
- Cache URIs are `disk://`, `redis://`/`rediss://`, `memory://`, or `none://`. The default is
  `disk://~/.cache/rtfs` or `RTFS_CACHE_URL`; `--no-cache` maps to `none://`.
- All provider and redirected HTTP requests must go through `HttpClient`. It validates public URLs,
  blocks private/loopback/link-local/reserved hosts and metadata/internal domains, pins DNS,
  disables environment proxies, limits payload size, throttles per host, and retries 429/5xx.
- Optional dependencies must remain lazy where specified: MCP, FastAPI, OCR, Redis, FastEmbed,
  and Textual. Pure-Python parser/exporter modules must stay importable without core-heavy or
  optional dependencies; `tests/test_pyodide_safe.py` enforces this.
- Unit tests are offline. Use fake providers, memory/null caches, mocked HTTP, fake Redis, or
  mocked OCR; do not make live provider requests.
- The application does not load `.env` files. Only read `RTFS_CACHE_URL`, `RTFS_API_KEYS`,
  `API_KEYS`, and `RTFS_RATE_LIMIT` from the environment.

## Extension conventions

When adding a provider:

1. Subclass `BaseProvider` and implement `async search()` plus `async fetch_raw()`.
2. Set `name`, `format`, and `allowed_hosts`, and route all requests through `self.http`.
3. Use `resolve_allowed_url()`, `compute_title_similarity()`, and the provider cache helpers.
4. Register built-in providers in `ScriptAggregator.providers` and add a source weight to
   `SOURCE_PRIORITY_BONUS`, or expose it as a `rtfs.providers` entry point for plugins.
5. Add offline tests in `tests/test_aggregator.py` or the provider-focused test modules.

When adding an optional integration, import its dependency inside the function or server factory
and raise an actionable `ImportError` if the extra is missing. Preserve top-level pure-Python
imports.

## Testing conventions

pytest is configured with `asyncio_mode = "auto"` and function-scoped async loops, so async tests
normally do not need `@pytest.mark.asyncio`. Shared fixtures for CLI/e2e-style tests live in
`tests/e2e/conftest.py`.

Use branch prefixes `feat/`, `fix/`, `test/`, or `docs/` and Conventional Commit types
`feat`, `fix`, `refactor`, `test`, `docs`, `ci`, or `chore`.

Do not hand-edit release version fields, tags, or `CHANGELOG.md`; releases are managed by
release-please. Pull requests should preserve the repository template, verify Ruff and pytest,
and confirm that tests make no live network requests.
